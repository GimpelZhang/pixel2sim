#!/usr/bin/env python3
"""Phase 16: two-state mechanism arm builder + evaluator (F1-F3).

Design rulings (p2s_design, 2026-12-26):
  * OFF arm = ``runs_p15/p3/arms/combination_p15``; ON arm = a copy of it with
    the mechanism re-run deterministically from the stored program / evidence /
    facts artifacts (P1/P2/P4 zero model calls; P3 critic <=45 calls).
  * Before opening the two-state arms the OFF arm is freshly re-measured and
    must reproduce the P15 terminal values (B8 tolerance 1e-3; DINOv3 baseline
    0.6584620916108925).  A mismatch stops the run (det_guard path); the
    baseline is never swapped silently.
  * Evaluation alignment (Umeyama estimated->GT) is computed PER ARM from that
    arm's own final runtime cameras (on-arm sidecar
    ``runtime_input/estimated_cameras.<mechanism>.json``; off arm original
    ``cameras.json``).  Off and on never share a mapping matrix.  GT never
    enters the runtime.  Camera error vs GT is evaluation-side diagnostic only.
  * Five-metric guardrail: full Obj, full Pair, fixed-denominator coverage,
    OCD, delivered-arm DINOv3 (measured on the candidate arm, fail-closed).

    python3 tools/phase16/mechanism_eval.py off-repro
    python3 tools/phase16/mechanism_eval.py build --mechanism p1_camera_correction
    python3 tools/phase16/mechanism_eval.py eval --arm-tag p15_off --arm-root /mnt/E/pixel2sim/runs_p15/p3/arms/combination_p15
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
RUNS_P16 = DATA_ROOT / "runs_p16"
BASE_ARM = DATA_ROOT / "runs_p15" / "p3" / "arms" / "combination_p15"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
SCENE_ROOT = DATA_ROOT / "scenes_p8"
GT_ROOT = SCENE_ROOT / "_gt"
STRUCTURE_SRC = DATA_ROOT / "runs_p12" / "p3" / "full"
FROZEN_SET = RUNS_P16 / "p0" / "matched_set_frozen.json"
COMPOSITES = RUNS_P16 / "p0" / "gt_composites_frozen.json"
BASELINE = {
    "obj_at_25_full": 0.34444444444444444,
    "obj_at_25_same_set": 0.5263157894736842,
    "pair_at_10cm_full": 0.05759123805100816,
    "pair_at_10cm_same_set": 0.10344827586206896,
    "ocd_cm_full": 79.29250922750487,
    "ocd_cm_same_set": 81.7817580348386,
    "adjacency_pair_offset_median_m": 1.2898217212280234,
    "measurement_residual_share": 0.8192703268828632,
    "closed_coverage_fixed_denominator_percent": 47.912415341920315,
    "delivered_arm_dinov3": 0.6584620916108925,
}
GUARDRAIL_METRICS = (
    "obj_at_25_full", "pair_at_10cm_full",
    "closed_coverage_fixed_denominator_percent", "ocd_cm_full",
    "delivered_arm_dinov3",
)
# Design ruling option (i) 2026-12-26: dual baseline semantics.
# Absolute DINOv3 floor (frozen, unchanged): both arms must pass it.
ABSOLUTE_FLOOR_DINOV3 = 0.6584620916108925
# Two-state comparison baseline = off-arm fresh measurement on the
# materialised combined P15 terminal base arm (geometry delta=0 vs P15;
# DINO = new measurement 0.661369156758015, above the floor).
P16_BASE_ARM = RUNS_P16 / "base_arm"
TWO_STATE_BASELINE = dict(BASELINE)
TWO_STATE_BASELINE["delivered_arm_dinov3"] = 0.661369156758015
F2_SOURCE_DINOV3 = 0.6587149024144138
NON_DINO_METRICS = (
    "obj_at_25_full", "obj_at_25_same_set", "pair_at_10cm_full",
    "pair_at_10cm_same_set", "ocd_cm_full", "ocd_cm_same_set",
    "adjacency_pair_offset_median_m", "measurement_residual_share",
    "closed_coverage_fixed_denominator_percent",
)


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# per-arm runtime cameras + Umeyama alignment (spec §1)
# ---------------------------------------------------------------------------

def arm_cameras_path(arm_root: Path, scene: str,
                     mechanism: str | None = None) -> Path:
    """The arm's own final runtime estimated cameras (never shared)."""
    arm_root = Path(arm_root)
    for candidate in ([
        arm_root / scene / "runtime_input" /
        f"estimated_cameras.{mechanism}.json",
        arm_root / scene / "runtime_input" / "estimated_cameras.json",
        arm_root / scene / "runtime_input" / "cameras.json",
    ] if mechanism else [
        arm_root / scene / "runtime_input" / "estimated_cameras.json",
        arm_root / scene / "runtime_input" / "cameras.json",
    ]):
        if candidate.exists():
            return candidate
    return P2_ROOT / scene / "runtime_input" / "cameras.json"


def alignment_for_arm(scene: str, arm_root: Path, arm_tag: str,
                      mechanism: str | None = None,
                      *, cache_root: Path | None = None) -> dict[str, Any]:
    """Recompute Umeyama per arm from the arm's own runtime cameras."""
    cache_dir = (Path(cache_root) if cache_root
                 else RUNS_P16 / "alignment_cache") / arm_tag
    cache = cache_dir / f"{scene}__umeyama.json"
    if cache.exists():
        return _read(cache)
    from tools.phase8.gap_closure_eval import scene_similarity_alignment
    cameras_path = arm_cameras_path(Path(arm_root), scene, mechanism)
    alignment = scene_similarity_alignment(
        cameras_path, GT_ROOT / scene / "cameras.json")
    alignment["_cameras_source"] = str(cameras_path)
    alignment["_arm_tag"] = arm_tag
    _write(cache, alignment)
    return alignment


# ---------------------------------------------------------------------------
# scene evaluation (identical formulas to phase14.entity_eval, per-arm align)
# ---------------------------------------------------------------------------

def eval_scene_with_alignment(scene: str, run_root: Path,
                              frozen: dict[str, Any],
                              composites: dict[str, Any],
                              alignment: dict[str, Any]) -> dict[str, Any]:
    import statistics
    from p2s.measurement.semantic_assign import (build_entity_groups,
                                                 group_coverage_accounting)
    from p2s.metrics.placement import evaluate_placement
    from tools.phase14.entity_eval import (_mesh_areas, _part_areas,
                                           _structure_delivered)
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               transform_box)

    run_dir = Path(run_root) / scene
    gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
    gt_by_id = {str(r["id"]): r for r in gt_objects}
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    raw_boxes = predicted_object_boxes(run_dir / "scene" / "scene.xml")
    predicted = {oid: transform_box(box, alignment)
                 for oid, box in raw_boxes.items()}
    assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                          version="semantic_v2")
    placement = evaluate_placement(gt_objects, assignment["merged"])
    merged = assignment["merged"]
    report = _read(run_dir / "scene" / "entity_report.json")
    if report.get("groups"):
        groups = {"groups": report["groups"],
                  "member_to_group": report["member_to_group"]}
    else:
        groups = build_entity_groups(raw_boxes, plan_map)
    comp_scene = (composites.get("scenes") or {}).get(scene, {})
    gt_demands = {str(r["gt_id"]): float(r["box_surface_area_m2"])
                  for r in (comp_scene.get("objects") or [])}
    struct_demand = float((comp_scene.get("structure") or {}).get(
        "total_area_m2") or 0.0)
    coverage = group_coverage_accounting(
        assignment["assignments"], _mesh_areas(run_dir),
        _part_areas(run_dir), groups, gt_demands,
        structure_delivered=_structure_delivered(scene),
        structure_demand=struct_demand)
    measured_boxes = {}
    for oid in plan_map:
        facts = _read(run_dir / "objects" / oid / "facts.json")
        b = facts.get("bbox") or {}
        if b.get("min") is not None and b.get("max") is not None:
            measured_boxes[oid] = transform_box(
                {"min": b["min"], "max": b["max"]}, alignment)
    measured_merged = {}
    for gid, comps in assignment["assignments"].items():
        comps = [c for c in comps if c in measured_boxes]
        if not comps:
            continue
        lo = np.min([np.asarray(measured_boxes[c]["min"], float)
                     for c in comps], axis=0)
        hi = np.max([np.asarray(measured_boxes[c]["max"], float)
                     for c in comps], axis=0)
        measured_merged[gid] = {"center": ((lo + hi) / 2.0).tolist()}
    shares = []
    for gid, pred_row in merged.items():
        if gid not in gt_by_id or gid not in measured_merged:
            continue
        gt_c = np.asarray(gt_by_id[gid]["center"], dtype=float)
        del_c = np.asarray(pred_row["center"], dtype=float)
        meas_c = np.asarray(measured_merged[gid]["center"], dtype=float)
        m = float(np.linalg.norm(meas_c - gt_c))
        a = float(np.linalg.norm(del_c - meas_c))
        shares.append((m / (m + a)) if (m + a) > 0 else 0.0)
    scene_share = float(sum(shares) / len(shares)) if shares else None
    ss = frozen.get("same_set") or {}
    ss_objs = [r for r in ss.get("objects") or [] if r["scene_id"] == scene]
    ss_pairs = [r for r in ss.get("pairs") or [] if r["scene_id"] == scene]
    obj_details = {str(d["object_id"]): d
                   for d in placement["obj_at_25_details"]}
    ss_obj_rows = []
    for row in ss_objs:
        gid = row["gt_id"]
        d = obj_details.get(gid) or {}
        ss_obj_rows.append({"gt_id": gid, "matched": bool(d.get("matched")),
                            "passed": bool(d.get("passed")),
                            "center_error_m": d.get("center_error_m")})
    pair_details = {tuple(sorted(d["pair"])): d
                    for d in placement["pair_at_10cm_details"]}
    ss_pair_rows = []
    for row in ss_pairs:
        key = tuple(sorted(row["pair"]))
        d = pair_details.get(key) or {}
        ss_pair_rows.append({"pair": list(key),
                             "matched": bool(d.get("matched")),
                             "passed": bool(d.get("passed")),
                             "offset_error_m": d.get("offset_error_m")})
    adj_errors = []
    for row in ss_pairs:
        a, b = sorted(row["pair"])
        if a in merged and b in merged:
            pa = np.asarray(merged[a]["center"], dtype=float)
            pb = np.asarray(merged[b]["center"], dtype=float)
            ga = np.asarray(gt_by_id[a]["center"], dtype=float)
            gb = np.asarray(gt_by_id[b]["center"], dtype=float)
            adj_errors.append(float(np.linalg.norm((pa - pb) - (ga - gb))))
    return {
        "scene_id": scene, "run_dir": str(run_dir),
        "obj_at_25": placement["obj_at_25"],
        "pair_at_10cm": placement["pair_at_10cm"],
        "ocd_cm": placement["ocd_cm"],
        "matched_objects": placement["matched_objects"],
        "total_gt_objects": placement["total_gt_objects"],
        "same_set_objects": {
            "total": len(ss_obj_rows),
            "matched": sum(r["matched"] for r in ss_obj_rows),
            "passed": sum(r["passed"] for r in ss_obj_rows),
            "rows": ss_obj_rows},
        "same_set_pairs": {
            "total": len(ss_pair_rows),
            "matched": sum(r["matched"] for r in ss_pair_rows),
            "passed": sum(r["passed"] for r in ss_pair_rows),
            "rows": ss_pair_rows, "adjacency_errors_m": adj_errors},
        "coverage": coverage,
        "measurement_residual_share": scene_share,
        "n_objects_delivered": len(raw_boxes),
        "split_materialized_objects": 0, "split_children": 0,
    }


def measure_arm_dinov3(arm_root: Path, arm_tag: str,
                       mechanism: str | None = None,
                       *, reuse: bool = True) -> dict[str, Any]:
    """Measure Scene DINOv3 on the candidate arm with the arm's cameras."""
    arm_root = Path(arm_root)
    cache = arm_root / f"delivered_arm_dinov3.{arm_tag}.json"
    if reuse and cache.exists():
        cached = _read(cache)
        if cached.get("scene_dinov3") is not None:
            return cached
    from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3

    vals: list[float] = []
    rows: dict[str, Any] = {}
    errors: list[str] = []
    for scene in SCENES:
        cameras = arm_cameras_path(arm_root, scene, mechanism)
        print(f"[dinov3] {arm_tag} {scene}: measuring", flush=True)
        try:
            res = evaluate_scene_dinov3(
                SCENE_ROOT / scene, arm_root / scene,
                cameras_path=cameras,
                out_dir=arm_root / scene / "evaluation" / f"rgb16_{arm_tag}")
            val = res.get("scene_dinov3")
        except Exception as exc:
            val = None
            res = {"errors": [f"{type(exc).__name__}: {exc}"]}
        if val is None:
            errors.append(f"{scene}: {res.get('errors')}")
            rows[scene] = {"scene_dinov3": None,
                           "errors": res.get("errors")}
            continue
        vals.append(float(val))
        rows[scene] = {"scene_dinov3": float(val),
                       "cameras": str(cameras)}
        print(f"[dinov3] {arm_tag} {scene}: {float(val):.6f}", flush=True)
    mean = (sum(vals) / len(vals)) if len(vals) == len(SCENES) else None
    payload = {
        "stage": "phase16_delivered_arm_dinov3",
        "arm_tag": arm_tag, "arm_root": str(arm_root),
        "mechanism": mechanism,
        "scene_dinov3": mean,
        "per_scene": rows,
        "errors": errors,
        "note": ("measured on the candidate arm itself with the arm's own "
                 "runtime cameras; missing -> None (fail-closed)"),
    }
    _write(cache, payload)
    return payload


def _metrics_from_agg(agg: dict[str, Any]) -> dict[str, Any]:
    return {
        "obj_at_25_full": agg["full_column"]["obj_at_25"],
        "obj_at_25_same_set": agg["same_set_column"]["obj_at_25"],
        "pair_at_10cm_full": agg["full_column"]["pair_at_10cm"],
        "pair_at_10cm_same_set": agg["same_set_column"]["pair_at_10cm"],
        "ocd_cm_full": agg["full_column"]["ocd_cm"],
        "ocd_cm_same_set": agg["same_set_column"]["ocd_cm"],
        "adjacency_pair_offset_median_m":
            agg["same_set_column"]["adjacency_pair_offset_median_m"],
        "measurement_residual_share": agg["measurement_residual_share"],
        "closed_coverage_fixed_denominator_percent":
            agg["closed_coverage_fixed_denominator_percent"],
    }


def eval_arm_root(arm_root: Path, arm_tag: str, *,
                  mechanism: str | None = None,
                  measure_dinov3: bool = True,
                  out_path: Path | None = None,
                  scenes: Sequence[str] | None = None) -> dict[str, Any]:
    from tools.phase14.entity_eval import aggregate_rows

    frozen_raw = _read(FROZEN_SET)
    frozen = {"same_set": {"objects": frozen_raw.get("objects") or [],
                           "pairs": frozen_raw.get("pairs") or []}}
    composites = _read(COMPOSITES)
    scenes = list(scenes or SCENES)
    rows = []
    alignments = {}
    for scene in scenes:
        print(f"[eval] {arm_tag} {scene}: metrics", flush=True)
        alignment = alignment_for_arm(scene, Path(arm_root), arm_tag,
                                      mechanism)
        alignments[scene] = alignment.get("_cameras_source")
        rows.append(eval_scene_with_alignment(scene, Path(arm_root), frozen,
                                              composites, alignment))
    agg = aggregate_rows(rows)
    metrics = _metrics_from_agg(agg)
    dino_doc = None
    if measure_dinov3:
        dino_doc = measure_arm_dinov3(Path(arm_root), arm_tag, mechanism)
        metrics["delivered_arm_dinov3"] = dino_doc.get("scene_dinov3")
    payload = {
        "stage": "phase16_arm_eval",
        "arm_tag": arm_tag,
        "arm_root": str(arm_root),
        "mechanism": mechanism,
        "generated_at": _now(),
        "alignment_camera_sources": alignments,
        "aggregate": agg,
        "metrics": metrics,
        "dinov3": dino_doc,
        "rows": rows,
    }
    if out_path is not None:
        _write(out_path, payload)
    return payload


def five_metric_guardrail(candidate: Mapping[str, Any],
                          baseline: Mapping[str, Any] = TWO_STATE_BASELINE,
                          *, eps: float = 1e-9) -> dict[str, Any]:
    from tools.phase16.final_gate import five_metric_guardrail as _g
    return _g(dict(candidate), dict(baseline), eps=eps)


def deltas_vs_baseline(metrics: Mapping[str, Any],
                       baseline: Mapping[str, Any] | None = None
                       ) -> dict[str, Any]:
    baseline = dict(baseline or TWO_STATE_BASELINE)
    out = {}
    for key in ("obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
                "measurement_residual_share",
                "closed_coverage_fixed_denominator_percent",
                "delivered_arm_dinov3"):
        value = metrics.get(key)
        base = baseline.get(key)
        out[key] = (float(value) - float(base)
                    if value is not None and base is not None else None)
    return out


# ---------------------------------------------------------------------------
# OFF-arm reproduction check (design ruling #1, before P1)
# ---------------------------------------------------------------------------

def off_arm_reproduction(*, tolerance: float = 1.0e-3,
                         out_path: Path | None = None,
                         fresh: bool = True,
                         base_arm_root: Path | None = None
                         ) -> dict[str, Any]:
    """Freshly re-measure the P16 OFF arm (combined P15 terminal base arm).

    Design ruling option (i) 2026-12-26:
      * four geometry metrics reproduce the P15 terminal values with delta=0;
      * DINOv3 is a NEW measurement on the combined arm: hard floor
        >= 0.6584620916108925 (unchanged); deviation vs the F2 source value
        0.6587149024144138 disclosed and attributed (no "reproduce 0.658462"
        wording); combo_p15 old record 0.5654023 kept on file.
    """
    arm_root = Path(base_arm_root or P16_BASE_ARM)
    tag = "p16_base_arm_off_repro"
    if fresh:
        for path in ((RUNS_P16 / "alignment_cache" / tag).glob("*.json")):
            path.unlink()
        for cache_name in (f"delivered_arm_dinov3.{tag}.json",
                           "delivered_arm_dinov3.p16_base_arm.json"):
            cache = arm_root / cache_name
            if cache.exists():
                cache.unlink()
    # keep the legacy combo_p15 failure record for the historical file
    legacy_src = RUNS_P16 / "p1" / "off_arm_reproduction.json"
    legacy_dst = RUNS_P16 / "p1" / "off_arm_reproduction_combo_p15_failed.json"
    if legacy_src.exists() and not legacy_dst.exists():
        legacy_dst.write_bytes(legacy_src.read_bytes())
    ev = eval_arm_root(arm_root, tag, mechanism=None, measure_dinov3=True)
    metrics = ev["metrics"]
    geometry_checks = {}
    geometry_failed = []
    for key in NON_DINO_METRICS:
        got = metrics.get(key)
        want = BASELINE.get(key)
        delta = (float(got) - float(want) if got is not None
                 and want is not None else None)
        ok = bool(delta is not None and abs(delta) <= 1e-12)
        geometry_checks[key] = {"got": got, "p15_terminal": want,
                                "delta": delta, "exact_zero": ok}
        if not ok:
            geometry_failed.append(key)
    dino = metrics.get("delivered_arm_dinov3")
    floor_ok = bool(dino is not None
                    and float(dino) >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    deviation_source = (float(dino) - F2_SOURCE_DINOV3
                        if dino is not None else None)
    attribution = _read(RUNS_P16 / "p0" / "base_arm_dino_attribution.json")
    payload = {
        "stage": "phase16_off_arm_reproduction_check",
        "generated_at": _now(),
        "off_arm": str(arm_root),
        "off_arm_kind": ("materialised combined P15 terminal base arm "
                         "(combination_p15 geometry + F2 delivered_arm "
                         "room/appearance layer)"),
        "tolerance_b8": float(tolerance),
        "passed": bool(not geometry_failed and floor_ok),
        "geometry_all_exact_zero": not geometry_failed,
        "geometry_failed_metrics": geometry_failed,
        "geometry_checks": geometry_checks,
        "dinov3": {
            "combined_arm_new_measurement": dino,
            "hard_floor": ABSOLUTE_FLOOR_DINOV3,
            "floor_passed": floor_ok,
            "f2_source_value": F2_SOURCE_DINOV3,
            "deviation_vs_f2_source": deviation_source,
            "deviation_attributed": bool(attribution),
            "wording": ("四几何=P15 终值复现（delta=0）；DINO=组合臂新测值 "
                        f"{float(dino):.10f}（过地板；与 F2 源 "
                        f"{F2_SOURCE_DINOV3:.10f} 偏差 "
                        f"{deviation_source:+.6f} 已归因）；"
                        "不得写成复现 0.658462"),
        },
        "two_state_baseline": dict(TWO_STATE_BASELINE),
        "metrics": metrics,
        "per_scene_dinov3": (ev.get("dinov3") or {}).get("per_scene"),
        "legacy_combo_p15_record": str(legacy_dst),
        "eval": ev,
    }
    out = Path(out_path) if out_path else (
        RUNS_P16 / "p1" / "off_arm_reproduction.json")
    _write(out, payload)
    return payload


# ---------------------------------------------------------------------------
# P1 camera-correction arm builder
# ---------------------------------------------------------------------------

def _fit_one_object(object_dir: Path, *, camera_correction: bool,
                    max_seconds: float, search_widening: bool | None = None,
                    hinge_admission: bool | None = None) -> dict[str, Any]:
    from p2s.mcp_server.backend import RealBackend
    from p2s.optimizer.fit import fit_program

    program = object_dir / "program.py"
    evidence = object_dir / "evidence"
    if not program.exists() or not evidence.is_dir():
        return {"skipped": True, "reason": "no_program_or_evidence"}
    fit_path = object_dir / "fit.json"
    before = _read(fit_path)
    # Start the joint search from the object's current fitted pose (the base
    # arm state) so the mechanism is the only difference between arms; fall
    # back to the measured bbox placement when no pose exists yet.
    initial_pose = before.get("pose") or RealBackend._initial_pose(object_dir)
    try:
        result = fit_program(
            program, evidence, fit_path, max_seconds=max_seconds, seed=0,
            config_path="configs/optimizer.yaml", device="cuda",
            initial_pose=initial_pose,
            pose_base_xy=(tuple(initial_pose["xyz"][:2])
                          if initial_pose else None),
            camera_correction=camera_correction,
            search_widening=search_widening,
            hinge_admission=hinge_admission)
    except Exception as exc:
        return {"failed": True, "error": f"{type(exc).__name__}: {exc}",
                "pose_before": before.get("pose")}
    return {
        "failed": False,
        "admitted": bool(result.get("admitted")),
        "kept_initial": bool(result.get("kept_initial")),
        "rejection_reasons": result.get("rejection_reasons"),
        "pose_before": before.get("pose"),
        "pose_after": result.get("pose"),
        "parameters_before": before.get("parameters"),
        "parameters_after": result.get("parameters"),
        "camera_correction": result.get("camera_correction"),
        "search_widening": result.get("search_widening"),
        "hinge_objective": result.get("hinge_objective"),
        "duration_s": result.get("duration_s"),
        "framed_iou": result.get("framed_iou"),
    }


def build_p1_camera_correction_arm(src_root: Path | None = None,
                                   dst_root: Path | None = None,
                                   *, scenes: Sequence[str] | None = None,
                                   max_seconds: float = 30.0,
                                   max_objects_per_scene: int | None = None,
                                   ) -> dict[str, Any]:
    """P1 ON arm: per-object joint fit with camera corrections + revised cameras."""
    import statistics
    from p2s.measurement.measure_modes import _up_vector
    from p2s.optimizer.camera_correction import (
        apply_units_to_cameras, revised_camera_error_vs_gt,
        units_from_corrections)
    from p2s.scene.placement_refine import copy_run_hardlink
    from tools.phase16.arm_scene import update_scene_object_poses

    src_root = Path(src_root or P16_BASE_ARM)
    dst_root = Path(dst_root or (
        RUNS_P16 / "p1" / "arms" / "p1_camera_correction"))
    scenes = list(scenes or SCENES)
    build: dict[str, Any] = {
        "stage": "phase16_p1_camera_correction_arm_build",
        "src_root": str(src_root), "dst_root": str(dst_root),
        "mechanism": "p1_camera_correction",
        "max_seconds": float(max_seconds),
        "bounds": {"rotation_deg": 2.0, "translation_m": 0.03},
        "scenes": {}, "model_calls": 0,
    }
    diag_path = RUNS_P16 / "p1" / "camera_correction_diag.json"
    diag_all = _read(diag_path) or {
        "stage": "phase16_p1_camera_correction_diag",
        "note": "evaluation-side diagnostic only; GT never fed back",
        "scenes": {}}
    for scene in scenes:
        arm_scene = dst_root / scene
        copy_run_hardlink(src_root / scene, arm_scene)
        plan = _read(arm_scene / "scene" / "plan.json")
        object_ids = [str(e.get("object_id"))
                      for e in plan.get("objects") or []]
        if max_objects_per_scene:
            object_ids = object_ids[:int(max_objects_per_scene)]
        object_ledger: dict[str, Any] = {}
        view_corrections: dict[str, list[tuple[list[float], list[float]]]] = {}
        for oid in object_ids:
            object_dir = arm_scene / "objects" / oid
            if not object_dir.is_dir():
                continue
            pre_fit = object_dir / "fit.json"
            pre_copy = object_dir / "fit_pre_p16.json"
            if pre_fit.exists() and not pre_copy.exists():
                pre_copy.write_bytes(pre_fit.read_bytes())
            result = _fit_one_object(object_dir,
                                     camera_correction=True,
                                     max_seconds=max_seconds)
            print(f"[p1-build] {scene}/{oid}: admitted="
                  f"{result.get('admitted')} failed={result.get('failed')} "
                  f"dur={result.get('duration_s')}", flush=True)
            object_ledger[oid] = result
            cam = result.get("camera_correction") or {}
            if (cam.get("enabled") and result.get("admitted") is not True
                    and result.get("kept_initial") is not True):
                pass
            for view_name, info in (cam.get("per_view") or {}).items():
                if not info.get("identifiable"):
                    continue
                if info.get("parsimony_reverted"):
                    continue
                rpy = info.get("rpy_deg") or [0.0, 0.0, 0.0]
                trans = info.get("translation_m") or [0.0, 0.0, 0.0]
                if max(abs(v) for v in rpy) < 1e-9 and \
                        max(abs(v) for v in trans) < 1e-9:
                    continue
                view_corrections.setdefault(view_name, []).append(
                    (list(rpy), list(trans)))
        # Aggregate per-view correction as the component-wise median across
        # the objects that fitted a correction for that view.
        base_cameras = _read(P2_ROOT / scene / "runtime_input" / "cameras.json")
        units_by_view: dict[str, list[float]] = {}
        agg_views: dict[str, Any] = {}
        for view in base_cameras.get("views") or []:
            name = str(view.get("name"))
            samples = view_corrections.get(name) or []
            if not samples:
                units_by_view[name] = [0.5] * 6
                continue
            rpy_med = [float(statistics.median([s[0][i] for s in samples]))
                       for i in range(3)]
            trans_med = [float(statistics.median([s[1][i] for s in samples]))
                         for i in range(3)]
            unit = units_from_corrections(
                [np.radians(v) for v in rpy_med], trans_med)
            units_by_view[name] = unit
            agg_views[name] = {
                "n_objects": len(samples),
                "rpy_deg_median": rpy_med,
                "translation_m_median": trans_med,
                "unit": unit,
            }
        revised = apply_units_to_cameras(base_cameras, units_by_view)
        sidecar_dir = arm_scene / "runtime_input"
        sidecar_dir.mkdir(parents=True, exist_ok=True)
        sidecar = sidecar_dir / "estimated_cameras.p1_camera_correction.json"
        _write(sidecar, revised)
        gt_cameras = _read(GT_ROOT / scene / "cameras.json")
        diag = revised_camera_error_vs_gt(base_cameras, revised, gt_cameras)
        diag["aggregate_views"] = agg_views
        diag_all["scenes"][scene] = diag
        # Update only the object poses in scene.xml from the new fitted
        # poses (preserves the combined base arm's room structure and
        # transferred appearance/texture/lighting layer).
        pose_update = update_scene_object_poses(arm_scene)
        integrate_info = {"n_objects": pose_update.get("updated_bodies")}
        build["scenes"][scene] = {
            "n_objects_fitted": len(object_ledger),
            "n_objects_admitted": sum(
                1 for r in object_ledger.values() if r.get("admitted")),
            "n_objects_failed": sum(
                1 for r in object_ledger.values() if r.get("failed")),
            "aggregate_views": agg_views,
            "revised_cameras": str(sidecar),
            "n_scene_objects": integrate_info.get("n_objects"),
            "objects": object_ledger,
        }
    _write(diag_path, diag_all)
    _write(RUNS_P16 / "p1" / "camera_correction_arm_build.json", build)
    return build


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_repro = sub.add_parser("off-repro")
    p_repro.add_argument("--tolerance", type=float, default=1.0e-3)
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("--arm-root", required=True)
    p_eval.add_argument("--arm-tag", required=True)
    p_eval.add_argument("--mechanism", default=None)
    p_eval.add_argument("--no-dinov3", action="store_true")
    p_eval.add_argument("--out", default=None)
    p_build = sub.add_parser("build")
    p_build.add_argument("--mechanism", required=True,
                         choices=["p1_camera_correction", "p2_fit_chain",
                                  "p3_issue_discovery", "p4_measurement_modes"])
    p_build.add_argument("--scenes", default=None)
    p_build.add_argument("--max-seconds", type=float, default=30.0)
    p_build.add_argument("--max-objects-per-scene", type=int, default=None)
    args = parser.parse_args(argv)
    if args.cmd == "off-repro":
        payload = off_arm_reproduction(tolerance=args.tolerance)
        print(json.dumps({k: payload[k] for k in (
            "passed", "geometry_all_exact_zero",
            "geometry_failed_metrics", "dinov3")}, indent=1))
        return 0 if payload["passed"] else 1
    if args.cmd == "eval":
        ev = eval_arm_root(Path(args.arm_root), args.arm_tag,
                           mechanism=args.mechanism,
                           measure_dinov3=not args.no_dinov3,
                           out_path=Path(args.out) if args.out else None)
        print(json.dumps({"arm_tag": args.arm_tag,
                          "metrics": ev["metrics"],
                          "guardrail": five_metric_guardrail(ev["metrics"])},
                         indent=1))
        return 0
    if args.cmd == "build":
        scenes = args.scenes.split(",") if args.scenes else None
        if args.mechanism == "p1_camera_correction":
            build = build_p1_camera_correction_arm(
                scenes=scenes, max_seconds=args.max_seconds,
                max_objects_per_scene=args.max_objects_per_scene)
        elif args.mechanism == "p2_fit_chain":
            from tools.phase16.fit_chain_arm import build_p2_arm
            build = build_p2_arm(scenes=scenes,
                                 max_seconds=args.max_seconds)
        elif args.mechanism == "p3_issue_discovery":
            from tools.phase16.issue_arm import build_p3_arm
            build = build_p3_arm(scenes=scenes)
        else:
            from tools.phase16.measure_arm import build_p4_arm
            build = build_p4_arm(scenes=scenes)
        print(json.dumps({"mechanism": args.mechanism,
                          "dst_root": build.get("dst_root"),
                          "scenes": {k: {kk: vv for kk, vv in v.items()
                                         if kk != "objects"}
                                     for k, v in (build.get("scenes") or {}).items()}},
                         indent=1, default=str))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
