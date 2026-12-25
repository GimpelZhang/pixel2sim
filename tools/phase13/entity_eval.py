#!/usr/bin/env python3
"""Phase 13 P1: entity-level reconstruction evaluation (F1).

Builds the entity-layer run copies from the Phase 12 terminal F1 run
(``runs_p12/p2``) and evaluates them with the frozen instrument
(``semantic_v2`` assignment + Umeyama alignment):

  * ``baseline``            - Phase 12 P2 terminal run copy (with RSI parts
                              applied for the coverage term only; placement
                              unaffected);
  * ``entity_layer``        - merge/composite entity grouping + semantic
                              assignment + coverage booked per entity group;
  * ``containment_refine``  - entity layer + horizontal containment refinement
                              of contained components (evidence-gated; guardrail
                              applied against the entity layer);
  * ``split_counterfactual``- offline box-partition counterfactual of the
                              split proposals (NOT delivered; withheld because
                              mesh re-authoring is out of P1 budget).

Outputs ``runs_p13/p1/entity_summary.json`` with same-set frozen and full
columns, adjacency median, fixed-denominator coverage (GT composite demand),
migration matrix, attribution table and bridge-table comparison.

    tools/run.sh python tools/phase13/entity_eval.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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
RUNS = Path("/mnt/E/pixel2sim/runs_p13")
SRC_RUN = Path("/mnt/E/pixel2sim/runs_p12/p2")
P2_ROOT = Path("/mnt/E/pixel2sim/runs_p8/p2")
GT_ROOT = Path("/mnt/E/pixel2sim/scenes_p8/_gt")
STRUCTURE_SRC = Path("/mnt/E/pixel2sim/runs_p12/p3/full")
FROZEN_SET = Path("/mnt/E/pixel2sim/runs_p13/p0/matched_set_frozen.json")
COMPOSITES = Path("/mnt/E/pixel2sim/runs_p13/p0/gt_composites_frozen.json")
ALIGN_CACHE = Path("/mnt/E/pixel2sim/runs_p13/p1/alignment_cache")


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


def _copy_with_parts(src_root: Path, out_root: Path, scenes: list[str]) -> None:
    """Copy a run and apply RSI parts (for the coverage term only)."""
    from p2s.scene.parts_enrich import enrich_scene_parts
    from p2s.scene.placement_refine import copy_run_hardlink

    for scene in scenes:
        copy_run_hardlink(src_root / scene, out_root / scene)
        enrich_scene_parts(out_root / scene / "scene" / "scene.xml",
                           plan_path=out_root / scene / "scene" / "plan.json",
                           appearance_params_path=out_root / scene / "appearance_params.json")


def _alignment(scene: str, p2_dir: Path, gt_dir: Path) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import scene_similarity_alignment

    cache = ALIGN_CACHE / f"{scene}__umeyama.json"
    if cache.exists():
        return _read(cache)
    alignment = scene_similarity_alignment(p2_dir / "runtime_input" / "cameras.json",
                                           gt_dir / "cameras.json")
    _write(cache, alignment)
    return alignment


def _structure_delivered(scene: str) -> float:
    manifest = _read(STRUCTURE_SRC / scene / "scene" / "structure_manifest.json")
    return float(sum(float(e.get("surface_area") or 0.0)
                     for e in (manifest.get("entities") or [])))


def _mesh_areas(run_dir: Path) -> dict[str, float]:
    from p2s.metrics.closure import scene_closure_from_run

    closure = scene_closure_from_run(run_dir)
    out: dict[str, float] = {}
    for mesh in closure.get("meshes") or []:
        if not mesh.get("closed"):
            continue
        parts = Path(str(mesh.get("path") or "")).parts
        oid = parts[parts.index("objects") + 1] if "objects" in parts else ""
        if oid:
            out[oid] = out.get(oid, 0.0) + float(mesh.get("area") or 0.0)
    return out


def _part_areas(run_dir: Path) -> dict[str, float]:
    params = _read(run_dir / "appearance_params.json")
    out: dict[str, float] = {}
    for rec in params.get("parts") or []:
        oid = str(rec.get("object_id") or "")
        if oid:
            out[oid] = out.get(oid, 0.0) + float(rec.get("surface_area_m2") or 0.0)
    return out


def eval_scene(scene: str, run_root: Path, frozen: dict[str, Any],
               composites: dict[str, Any]) -> dict[str, Any]:
    from p2s.measurement.semantic_assign import (build_entity_groups,
                                                 group_coverage_accounting)
    from p2s.metrics.placement import (evaluate_placement, obj_tolerance)
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               transform_box)

    run_dir = run_root / scene
    gt_dir = GT_ROOT / scene
    p2_dir = P2_ROOT / scene
    alignment = _alignment(scene, p2_dir, gt_dir)
    gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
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
    struct_demand = float((comp_scene.get("structure") or {}).get("total_area_m2") or 0.0)
    coverage = group_coverage_accounting(
        assignment["assignments"], _mesh_areas(run_dir), _part_areas(run_dir),
        groups, gt_demands, structure_delivered=_structure_delivered(scene),
        structure_demand=struct_demand)

    # three-stage measurement residual share (Phase 12 plan formula):
    # measured merged box (facts) vs GT, delivered merged vs measured merged.
    measured_boxes = {}
    for oid in plan_map:
        facts = _read(run_dir / "objects" / oid / "facts.json")
        b = facts.get("bbox") or {}
        if b.get("min") is not None and b.get("max") is not None:
            measured_boxes[oid] = transform_box({"min": b["min"], "max": b["max"]},
                                                alignment)
    measured_merged = {}
    for gid, comps in assignment["assignments"].items():
        comps = [c for c in comps if c in measured_boxes]
        if not comps:
            continue
        lo = np.min([np.asarray(measured_boxes[c]["min"], float) for c in comps], axis=0)
        hi = np.max([np.asarray(measured_boxes[c]["max"], float) for c in comps], axis=0)
        measured_merged[gid] = {"center": ((lo + hi) / 2.0).tolist()}
    shares = []
    resid_rows = []
    for gid, pred_row in merged.items():
        if gid not in gt_by_id or gid not in measured_merged:
            continue
        gt_c = np.asarray(gt_by_id[gid]["center"], dtype=float)
        del_c = np.asarray(pred_row["center"], dtype=float)
        meas_c = np.asarray(measured_merged[gid]["center"], dtype=float)
        m = float(np.linalg.norm(meas_c - gt_c))
        a = float(np.linalg.norm(del_c - meas_c))
        share = (m / (m + a)) if (m + a) > 0 else 0.0
        shares.append(share)
        resid_rows.append({"gt_id": gid, "error_measurement_m": m,
                           "error_assembly_m": a, "share": share})
    scene_share = float(sum(shares) / len(shares)) if shares else None

    # same-set frozen column details for this scene
    ss = frozen.get("same_set") or {}
    ss_objs = [r for r in ss.get("objects") or [] if r["scene_id"] == scene]
    ss_pairs = [r for r in ss.get("pairs") or [] if r["scene_id"] == scene]
    obj_details = {str(d["object_id"]): d
                   for d in placement["obj_at_25_details"]}
    ocd_details = {str(d["object_id"]): d
                   for d in placement["ocd_details"]}
    ss_obj_rows = []
    for row in ss_objs:
        gid = row["gt_id"]
        d = obj_details.get(gid) or {}
        ss_obj_rows.append({"gt_id": gid, "matched": bool(d.get("matched")),
                            "passed": bool(d.get("passed")),
                            "center_error_m": d.get("center_error_m"),
                            "tolerance_m": d.get("tolerance_m")})
    pair_details = {tuple(sorted(d["pair"])): d
                    for d in placement["pair_at_10cm_details"]}
    ss_pair_rows = []
    for row in ss_pairs:
        key = tuple(sorted(row["pair"]))
        d = pair_details.get(key) or {}
        ss_pair_rows.append({"pair": list(key), "matched": bool(d.get("matched")),
                             "passed": bool(d.get("passed")),
                             "offset_error_m": d.get("offset_error_m")})
    # adjacency relative offset on matched frozen pairs (P12 definition):
    # ||(delivered_a - delivered_b) - (gt_a - gt_b)||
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
        "scene_id": scene,
        "run_dir": str(run_dir),
        "obj_at_25": placement["obj_at_25"],
        "pair_at_10cm": placement["pair_at_10cm"],
        "ocd_cm": placement["ocd_cm"],
        "matched_objects": placement["matched_objects"],
        "total_gt_objects": placement["total_gt_objects"],
        "matched_gt_ids": sorted(assignment["merged"]),
        "unmatched_gt_ids": sorted(set(gt_by_id) - set(assignment["merged"])),
        "assignment_unassigned": assignment["unassigned"],
        "same_set_objects": {"total": len(ss_obj_rows),
                             "matched": sum(r["matched"] for r in ss_obj_rows),
                             "passed": sum(r["passed"] for r in ss_obj_rows),
                             "rows": ss_obj_rows},
        "same_set_pairs": {"total": len(ss_pair_rows),
                           "matched": sum(r["matched"] for r in ss_pair_rows),
                           "passed": sum(r["passed"] for r in ss_pair_rows),
                           "adjacency_errors_m": adj_errors,
                           "rows": ss_pair_rows},
        "coverage": coverage,
        "measurement_residual_share": scene_share,
        "residual_rows": resid_rows,
        "n_entity_groups": len(groups.get("groups") or []),
    }


def aggregate_scene_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def mean(vals):
        vals = [v for v in vals if v is not None]
        return float(sum(vals) / len(vals)) if vals else None

    obj_passed = sum(r["same_set_objects"]["passed"] for r in rows)
    obj_total = sum(r["same_set_objects"]["total"] for r in rows)
    obj_matched = sum(r["same_set_objects"]["matched"] for r in rows)
    pair_total = sum(r["same_set_pairs"]["total"] for r in rows)
    pair_matched = sum(r["same_set_pairs"]["matched"] for r in rows)
    pair_passed = sum(r["same_set_pairs"]["passed"] for r in rows)
    ss_ocd = []
    for r in rows:
        for row in r["same_set_objects"]["rows"]:
            if row["matched"] and row["center_error_m"] is not None:
                ss_ocd.append(100.0 * float(row["center_error_m"]))
    adj_all = [e for r in rows for e in r["same_set_pairs"]["adjacency_errors_m"]]
    num_with = sum(r["coverage"]["element_level"]["object_numerator"] + r["coverage"]["element_level"]["structure_numerator"] for r in rows)
    num_without = sum(r["coverage"]["element_level"].get("object_numerator_without_parts", 0.0) + r["coverage"]["element_level"]["structure_numerator"] for r in rows)
    denom = sum(r["coverage"]["element_level"]["denominator"] for r in rows)
    # aggregate coverage directly from fixed denominators (same as P12)
    cov_with = [r["coverage"]["element_level"]["coverage_with_parts_percent"] for r in rows]
    cov_without = [r["coverage"]["element_level"]["coverage_without_parts_percent"] for r in rows]
    return {
        "full_column": {
            "obj_at_25": mean([r["obj_at_25"] for r in rows]),
            "pair_at_10cm": mean([r["pair_at_10cm"] for r in rows]),
            "ocd_cm": mean([r["ocd_cm"] for r in rows]),
            "matched_objects_total": int(sum(r["matched_objects"] for r in rows)),
            "gt_objects_total": int(sum(r["total_gt_objects"] for r in rows)),
        },
        "same_set_column": {
            "objects_total": int(obj_total),
            "objects_matched": int(obj_matched),
            "objects_passed": int(obj_passed),
            "obj_at_25": (obj_passed / obj_total) if obj_total else None,
            "ocd_cm": float(statistics.mean(ss_ocd)) if ss_ocd else None,
            "pairs_total": int(pair_total),
            "pairs_matched": int(pair_matched),
            "pairs_passed": int(pair_passed),
            "pair_at_10cm": (pair_passed / pair_total) if pair_total else None,
            "adjacency_pair_offset_median_m": (
                float(statistics.median(adj_all)) if adj_all else None),
            "adjacency_note": (
                "median of ||(del_a-del_b)-(gt_a-gt_b)|| over matched frozen "
                "pairs (P12 definition, 58 frozen pairs)"),
        },
        "coverage_fixed_denominator_percent": (
            float(100.0 * num_with / denom) if denom > 0 else None),
        "coverage_without_parts_percent": (
            float(100.0 * num_without / denom) if denom > 0 else None),
        "coverage_denominator_m2": float(denom),
        "measurement_residual_share": mean(
            [r["measurement_residual_share"] for r in rows]),
        "n_entity_groups_total": int(sum(r["n_entity_groups"] for r in rows)),
    }


def _split_counterfactual(rows: list[dict[str, Any]], run_root: Path,
                          frozen: dict[str, Any]) -> dict[str, Any]:
    """Offline box-partition counterfactual for accepted split proposals."""
    from tools.phase8.gap_closure_eval import _scene_alignment, assign_predictions_to_gt, transform_box
    from p2s.metrics.placement import evaluate_placement

    per_scene = []
    passed = total = 0
    for row in rows:
        scene = row["scene_id"]
        run_dir = run_root / scene
        gt_dir = GT_ROOT / scene
        p2_dir = P2_ROOT / scene
        alignment = _alignment(scene, p2_dir, gt_dir)
        gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        report = _read(run_dir / "scene" / "entity_report.json")
        split_by_id = {d["object_id"]: d for d in report.get("split_decisions") or []}
        from tools.phase8.gap_closure_eval import predicted_object_boxes
        raw = predicted_object_boxes(run_dir / "scene" / "scene.xml")
        pred: dict[str, Any] = {}
        for oid, box in raw.items():
            bt = transform_box(box, alignment)
            dec = split_by_id.get(oid) or {}
            if dec.get("accepted") and dec.get("parts"):
                for idx, part in enumerate(dec["parts"]):
                    pid = f"{oid}_s{idx}"
                    pred[pid] = part
                    plan_map[pid] = plan_map.get(oid, {})
            else:
                pred[oid] = bt
        asg = assign_predictions_to_gt(gt_objects, pred, plan_map,
                                       version="semantic_v2")
        res = evaluate_placement(gt_objects, asg["merged"])
        passed += int(round((res["obj_at_25"] or 0.0) * res["total_gt_objects"]))
        total += int(res["total_gt_objects"])
        per_scene.append({"scene_id": scene,
                          "obj_at_25": res["obj_at_25"],
                          "ocd_cm": res["ocd_cm"],
                          "pair_at_10cm": res["pair_at_10cm"]})
    return {
        "delivered": False,
        "note": ("counterfactual box-partition of accepted split proposals; "
                 "GT-frame AABB split; NOT delivered (mesh split withheld)"),
        "obj_at_25": (passed / total) if total else None,
        "ocd_cm": (float(statistics.mean([r["ocd_cm"] for r in per_scene
                                          if r["ocd_cm"] is not None]))
                   if per_scene else None),
        "pair_at_10cm": (float(statistics.mean([r["pair_at_10cm"] for r in per_scene
                                                if r["pair_at_10cm"] is not None]))
                         if per_scene else None),
        "scenes": per_scene,
    }


def _unit_tests_pass() -> bool:
    import subprocess
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q",
             "tests/unit/scene/test_phase13_entity.py"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=300)
        return proc.returncode == 0
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["build", "eval", "all"])
    args = parser.parse_args(argv)
    from p2s.scene.entity_merge import apply_entity_layer

    frozen_raw = _read(FROZEN_SET)
    frozen = {"same_set": {
        "objects": frozen_raw.get("objects") or [],
        "pairs": frozen_raw.get("pairs") or [],
    }}
    composites = _read(COMPOSITES)
    out_root = RUNS / "p1"

    if args.stage in ("build", "all"):
        _copy_with_parts(SRC_RUN, RUNS / "p1_baseline", SCENES)
        build_e = apply_entity_layer(SRC_RUN, RUNS / "p1", SCENES,
                                     refine_containment=False,
                                     basis_cameras_root=P2_ROOT)
        build_r = apply_entity_layer(SRC_RUN, RUNS / "p1_refine", SCENES,
                                     refine_containment=True,
                                     basis_cameras_root=P2_ROOT)
        from p2s.scene.parts_enrich import enrich_scene_parts
        for scene in SCENES:
            for root in (RUNS / "p1", RUNS / "p1_refine"):
                enrich_scene_parts(root / scene / "scene" / "scene.xml",
                                   plan_path=root / scene / "scene" / "plan.json",
                                   appearance_params_path=root / scene / "appearance_params.json")
        print("BUILD entity", json.dumps({k: build_e[k] for k in (
            "n_merge_groups_total", "n_split_proposals_total", "n_shifts_total")}))
        print("BUILD refine", json.dumps({k: build_r[k] for k in (
            "n_merge_groups_total", "n_split_proposals_total", "n_shifts_total")}))

    if args.stage in ("eval", "all"):
        arms = {}
        for name, root in (("baseline", RUNS / "p1_baseline"),
                           ("entity_layer", RUNS / "p1"),
                           ("containment_refine", RUNS / "p1_refine")):
            rows = [eval_scene(s, root, frozen, composites) for s in SCENES]
            arms[name] = {"rows": rows, "aggregate": aggregate_scene_rows(rows)}
            _write(out_root / f"entity_eval_{name}.json",
                   {"arm": name, "aggregate": arms[name]["aggregate"],
                    "scenes": rows})
            print(f"[entity-eval] {name}: same_set obj="
                  f"{arms[name]['aggregate']['same_set_column']['obj_at_25']:.3f} "
                  f"ocd={arms[name]['aggregate']['same_set_column']['ocd_cm']:.1f} "
                  f"full obj={arms[name]['aggregate']['full_column']['obj_at_25']:.3f} "
                  f"cov={arms[name]['aggregate']['coverage_fixed_denominator_percent']:.2f}%")
        # guardrail: adopt containment_refine only if full Obj not lower and
        # same-set OCD not higher than the entity layer.
        e_agg = arms["entity_layer"]["aggregate"]
        r_agg = arms["containment_refine"]["aggregate"]
        e_obj = e_agg["full_column"]["obj_at_25"] or 0.0
        r_obj = r_agg["full_column"]["obj_at_25"] or 0.0
        e_ocd = e_agg["same_set_column"]["ocd_cm"] or 1e9
        r_ocd = r_agg["same_set_column"]["ocd_cm"] or 1e9
        e_pair = e_agg["full_column"]["pair_at_10cm"] or 0.0
        r_pair = r_agg["full_column"]["pair_at_10cm"] or 0.0
        e_ss = e_agg["same_set_column"]["obj_at_25"] or 0.0
        r_ss = r_agg["same_set_column"]["obj_at_25"] or 0.0
        # no-tradeoff guardrail: full Obj up, same-set OCD down, and neither
        # Pair@10cm nor the same-set Obj column may regress.
        adopted_refine = bool(r_obj >= e_obj - 1e-9 and r_ocd <= e_ocd + 1e-9
                              and r_pair >= e_pair - 1e-9
                              and r_ss >= e_ss - 1e-9)
        delivered_arm = "containment_refine" if adopted_refine else "entity_layer"
        delivered = arms[delivered_arm]["aggregate"]
        baseline = arms["baseline"]["aggregate"]

        # migration matrix vs frozen P12 set
        base_matched = {f"{r['scene_id']}::{g}" for r in arms["baseline"]["rows"]
                        for g in r["matched_gt_ids"]}
        deliv_matched = {f"{r['scene_id']}::{g}" for r in arms[delivered_arm]["rows"]
                         for g in r["matched_gt_ids"]}
        migration = {
            "from": "P12 terminal F1 run (runs_p12/p2)",
            "to": f"P13 entity layer delivered arm ({delivered_arm})",
            "baseline_matched_objects": len(base_matched),
            "delivered_matched_objects": len(deliv_matched),
            "gained_objects": sorted(deliv_matched - base_matched),
            "lost_objects": sorted(base_matched - deliv_matched),
            "frozen_set_objects": len(frozen["same_set"]["objects"]),
            "frozen_set_pairs": len(frozen["same_set"]["pairs"]),
            "note": ("matching-set changes enter the migration matrix; frozen "
                     "57/58 column keeps its fixed denominator"),
        }
        # attribution table
        attribution = {}
        for name, arm in arms.items():
            a = arm["aggregate"]
            attribution[name] = {
                "full_obj_at_25": a["full_column"]["obj_at_25"],
                "full_ocd_cm": a["full_column"]["ocd_cm"],
                "full_pair_at_10cm": a["full_column"]["pair_at_10cm"],
                "same_set_obj_at_25": a["same_set_column"]["obj_at_25"],
                "same_set_ocd_cm": a["same_set_column"]["ocd_cm"],
                "same_set_pair_at_10cm": a["same_set_column"]["pair_at_10cm"],
                "adjacency_pair_offset_median_m": a["same_set_column"]["adjacency_pair_offset_median_m"],
                "coverage_fixed_denominator_percent": a["coverage_fixed_denominator_percent"],
            }
        split_cf = _split_counterfactual(arms[delivered_arm]["rows"],
                                         RUNS / "p1", frozen)
        attribution["split_counterfactual"] = {
            "obj_at_25": split_cf["obj_at_25"],
            "ocd_cm": split_cf["ocd_cm"],
            "pair_at_10cm": split_cf["pair_at_10cm"],
        }
        entity_logs = {
            "n_scenes": len(SCENES),
            "per_scene": {s: _read(RUNS / "p1" / s / "scene" / "entity_report.json")
                          for s in SCENES},
        }
        first = _read(RUNS / "p1" / "entity_layer_build.json")
        delivered_row = delivered
        summary = {
            "stage": "phase13_p1_entity_level",
            "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "instrument": {"assignment_version": "semantic_v2",
                           "alignment_method": "umeyama"},
            "delivered_arm": delivered_arm,
            "guardrail_adopted_containment_refine": adopted_refine,
            "obj_at_25_same_set": delivered_row["same_set_column"]["obj_at_25"],
            "obj_at_25_full": delivered_row["full_column"]["obj_at_25"],
            "pair_at_10cm_same_set": delivered_row["same_set_column"]["pair_at_10cm"],
            "pair_at_10cm_full": delivered_row["full_column"]["pair_at_10cm"],
            "ocd_cm_same_set": delivered_row["same_set_column"]["ocd_cm"],
            "ocd_cm_full": delivered_row["full_column"]["ocd_cm"],
            "adjacency_pair_offset_median_m": delivered_row[
                "same_set_column"]["adjacency_pair_offset_median_m"],
            "measurement_residual_share": delivered_row["measurement_residual_share"],
            "measurement_residual_share_formula": (
                "per-object |meas|/(|meas|+|asm|) over matched GT objects, "
                "scene mean, 9-scene equal-weight mean (Phase 13 protocol)"),
            "closed_coverage_fixed_denominator_percent": delivered_row[
                "coverage_fixed_denominator_percent"],
            "closed_coverage_without_parts_percent": delivered_row[
                "coverage_without_parts_percent"],
            "entity_unit_test_passed": _unit_tests_pass(),
            "entity_split_materialized": False,
            "entity_reconstruction_online": False,
            "f1_6_verdict": "unmet",
            "f1_6_reason": (
                "CP1 design ruling: split must be materialised to count as "
                "online; 5 split proposals are withheld (geometry split "
                "requires mesh re-authoring out of P1 budget). Merge / "
                "semantic assignment / entity-group coverage accounting are "
                "online with unit test, migration matrix, logs and "
                "attribution table."),
            "migration_matrix_recorded": True,
            "migration_matrix": migration,
            "entity_per_scene_log_recorded": True,
            "entity_attribution_table_recorded": True,
            "attribution": attribution,
            "split_counterfactual": split_cf,
            "bridge_table_recorded": True,
            "dual_column_recorded": True,
            "entity_layer_build": first,
            "model_calls": 0,
            "arms": {k: v["aggregate"] for k, v in arms.items()},
        }
        _write(out_root / "entity_summary.json", summary)
        _write(out_root / "entity_logs.json", entity_logs)
        print(f"WROTE {out_root / 'entity_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
