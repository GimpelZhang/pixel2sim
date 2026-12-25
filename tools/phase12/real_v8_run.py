#!/usr/bin/env python3
"""Phase 12 P5: real-photo domain closure v8 + planning stability (F4).

CP2 confirmed by p2s_design 2026-12-26:
  * migrate P1 ``prior_calibration`` + P2 ``obb_fit`` (NOT ``scale_refit``);
  * lighting repair via per-view exposure-aware (balanced) gain calibration
    with all-scene pass re-check;
  * P3 / P4 not migrated; HB contrast carried from Phase 10 HB v1;
  * planning dual column (pipeline cache = gate column; raw LLM disclosed);
  * budget: 332 single pass + reserve; fuse >3 fix rounds/scene or >1 rerun.

Stages:
  * ``run``       - YCB 5-scene tabletop pipeline (Phase 5 runner + Phase 11
                    planning stability: temperature=0 + digest plan cache +
                    dedup) -> ``runs_p12/p5_work/ycb_v8``;
  * ``measure``   - P1 prior calibration (unsupervised cross-object, no GT) +
                    P2 OBB fit on runtime evidence; confidence-weighted prior
                    constraint; adopt centre deltas; rescore via
                    ``score_scene_artifacts`` (C5 / P-Pen / interaction);
  * ``appearance``- P2 materials (fit_materials_v2) + balanced lighting
                    calibration (``fit_scene(..., lighting_gain_mode=
                    'balanced')``) -> ``runs_p12/p5/appearance_v8``;
  * ``boundary``  - real-domain boundary four dimensions on appearance runs;
  * ``stability`` - pipeline (cache) + raw (no cache) planning stability;
  * ``summary``   - F4 summary (dual-column planning, HB carried).

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase12/real_v8_run.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

YCB_SCENES = ["000050", "000055", "000049", "000057", "000051"]


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _run_phase5(work_root: Path, run_id: str, scenes: list[str],
                workers: int, plan_cache: Path) -> int:
    import tools.phase5.run_real_photos as rp

    os.environ["P2S_PLAN_CACHE_DIR"] = str(plan_cache)
    argv = ["--out", str(work_root), "--run-id", run_id,
            "--workers", str(workers), "--no-doc", "--scenes", ",".join(scenes)]
    t0 = time.monotonic()
    rc = rp.main(argv)
    print(f"[p5] phase5 real runner {run_id} rc={rc} "
          f"wall={time.monotonic()-t0:.0f}s", flush=True)
    return rc


def _evidence_union_box(obj_dir: Path) -> dict[str, Any] | None:
    """Raw (unconstrained) evidence union box + view count for one object."""
    import numpy as np

    from p2s.measurement.precision import (filtered_view_cloud, _cluster_views,
                                           _union_box)
    cameras = _read(obj_dir / "cameras.json")
    if not cameras:
        return None
    facts = _read(obj_dir / "facts.json")
    ref_center = (facts.get("bbox") or {}).get("center")
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    items = []
    for name, view in sorted(views.items()):
        mp = obj_dir / "evidence" / "mask" / f"{name}.npy"
        dp = obj_dir / "evidence" / "depth" / f"{name}.npy"
        if not mp.exists() or not dp.exists():
            continue
        try:
            mask = np.asarray(np.load(mp), dtype=bool)
            depth = np.asarray(np.load(dp), dtype=float)
        except (OSError, ValueError):
            continue
        if mask.shape != depth.shape:
            continue
        cloud = filtered_view_cloud(mask, depth, view)
        if cloud is not None:
            cloud["view"] = name
            items.append(cloud)
    if not items:
        return None
    clusters = _cluster_views(items, 0.25, reference_center=ref_center)
    if not clusters:
        return None
    cluster = clusters[0]
    try:
        box = _union_box(items, cluster)
    except ValueError:
        return None
    return {"box": box, "n_cluster_views": cluster.get("n_views"),
            "center_dispersion_m": cluster.get("center_dispersion_m"),
            "views": cluster.get("view_names")}


def _measure_scene(scene: str, run_root: Path, calibrated_priors: dict[str, Any],
                   *, min_views: int = 2, min_delta: float = 0.005
                   ) -> dict[str, Any]:
    from p2s.measurement.obb_fit import aabb_from_obb, fit_obb_from_evidence
    from p2s.measurement.prior_calibration import is_high_confidence
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import _shift_facts_and_pose

    run_dir = run_root / scene
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    decisions: dict[str, Any] = {}
    adopted = 0
    for obj_dir in sorted(p for p in (run_dir / "objects").iterdir() if p.is_dir()):
        oid = obj_dir.name
        facts = _read(obj_dir / "facts.json")
        box = facts.get("bbox") or {}
        if box.get("center") is None:
            continue
        confidence = facts.get("confidence") or {}
        high_conf = is_high_confidence(confidence, min_views=min_views)
        cat = ((plan_map.get(oid) or {}).get("category")
               or facts.get("category") or "")
        obb = fit_obb_from_evidence(obj_dir, category=cat or None,
                                    priors=calibrated_priors,
                                    constrain=high_conf)
        if not obb:
            continue
        n_views = int(obb.get("n_views") or 0)
        delta = (__import__("numpy").asarray(obb["aabb_center"], dtype=float)
                 - __import__("numpy").asarray(box["center"], dtype=float))
        delta_norm = float(__import__("numpy").linalg.norm(delta))
        adopt = bool(n_views >= min_views and delta_norm >= min_delta)
        rec = {
            "category": obb.get("category"),
            "n_views": n_views,
            "high_confidence": high_conf,
            "yaw_rad": obb.get("yaw_rad"),
            "obb_center": obb.get("center"),
            "obb_size": obb.get("size"),
            "aabb_center": obb.get("aabb_center"),
            "aabb_size": obb.get("aabb_size"),
            "prior_matched": obb.get("prior_matched"),
            "clipped": obb.get("clipped"),
            "reasons": obb.get("reasons"),
            "center_delta_m": delta.tolist(),
            "center_delta_norm_m": delta_norm,
            "adopted": adopt,
        }
        if adopt:
            new_bbox = aabb_from_obb(obb)
            adopted += 1
            rec["applied"] = _shift_facts_and_pose(
                obj_dir, new_bbox=new_bbox, delta=delta,
                method="phase12_prior_obb_migration",
                extra={"n_views": n_views, "yaw_rad": obb.get("yaw_rad"),
                       "prior_matched": obb.get("prior_matched"),
                       "clipped": obb.get("clipped")})
        decisions[oid] = rec
    if adopted:
        integrate(run_dir)
    return {"scene_id": scene, "adopted_objects": adopted,
            "objects": decisions}


def _stage_measure(run_root: Path, out_root: Path, adapted: Path,
                   scenes: list[str], *, reuse_prior_calibration: bool = False
                   ) -> dict[str, Any]:
    from p2s.agents.real_runner import score_scene_artifacts
    from p2s.measurement.fixture_priors import load_fixture_priors
    from p2s.measurement.prior_calibration import calibrate_priors

    base_priors = load_fixture_priors()
    existing_cal = _read(out_root / "prior_calibration.json")
    if reuse_prior_calibration and existing_cal.get("priors"):
        # keep one calibration across rerun batches (same unsupervised
        # first-pass observations; no GT) so already-measured scenes stay
        # consistent and re-measuring them is idempotent
        calibration = existing_cal
    else:
        observations: list[dict[str, Any]] = []
        for scene in scenes:
            run_dir = run_root / scene
            if not (run_dir / "objects").is_dir():
                continue
            plan = _read(run_dir / "scene" / "plan.json")
            plan_map = {str(e.get("object_id")): e
                        for e in plan.get("objects") or []}
            for obj_dir in sorted(p for p in (run_dir / "objects").iterdir()
                                  if p.is_dir()):
                facts = _read(obj_dir / "facts.json")
                cat = ((plan_map.get(obj_dir.name) or {}).get("category")
                       or facts.get("category") or "")
                if not cat:
                    obj = _read(obj_dir / "object.json")
                    cat = obj.get("category_name") or ""
                ub = _evidence_union_box(obj_dir)
                if not ub:
                    continue
                observations.append({"scene": scene,
                                     "object_id": obj_dir.name,
                                     "category": cat,
                                     "size": (ub["box"] or {}).get("size")})
        calibration = calibrate_priors(base_priors, observations,
                                       min_observations=3, q_hi=90.0)
        _write(out_root / "prior_calibration.json", calibration)
    calibrated_priors = calibration["priors"]
    report: dict[str, Any] = {
        "stage": "phase12_p5_measure_migration",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "cp2": ("P1 prior_calibration + P2 OBB migrated; scale_refit NOT "
                "migrated (CP2 negative ablation); P3/P4 not migrated"),
        "prior_calibration": calibration["report"],
        "scenes": {},
    }
    for scene in scenes:
        run_dir = run_root / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing run"}
            continue
        before = _read(run_dir / "real_summary.json")
        scene_rep = _measure_scene(scene, run_root, calibrated_priors)
        scene_input = adapted / scene
        truth_path = scene_input.parent / f"{scene}_gt" / "truth.json"
        # archive the pre-measure scene scan so the scorer re-scans the moved
        # scene.xml instead of reusing a stale scene_report.json
        scene_report = run_dir / "scene" / "scene_report.json"
        if scene_report.exists():
            scene_report.replace(run_dir / "scene" / "scene_report.pre_measure.json")
        try:
            after = score_scene_artifacts(scene, run_dir, scene_input, truth_path)
        except Exception as exc:
            after = dict(before)
            after["rescore_error"] = f"{type(exc).__name__}: {exc}"
        calls = after.get("total_calls")
        if calls is None:
            calls = before.get("total_calls")
        after["total_calls"] = calls
        _write(run_dir / "real_summary.json", after)
        report["scenes"][scene] = {
            **scene_rep,
            "before": {k: before.get(k) for k in (
                "ppen_percent", "max_penetration_m", "c5_ok", "interaction_ok")},
            "after": {k: after.get(k) for k in (
                "ppen_percent", "max_penetration_m", "c5_ok", "interaction_ok")},
        }
        print(f"[p5-measure] {scene}: adopted={scene_rep['adopted_objects']} "
              f"c5 {before.get('c5_ok')}->{after.get('c5_ok')} "
              f"ppen {before.get('ppen_percent')}->{after.get('ppen_percent')}",
              flush=True)
    summary_path = run_root / "real_photos_summary.json"
    if summary_path.exists():
        payload = _read(summary_path)
        by_scene = {r.get("scene_id"): r for r in payload.get("scenes") or []}
        for scene in scenes:
            new = _read(run_root / scene / "real_summary.json")
            if new and scene in by_scene:
                idx = payload["scenes"].index(by_scene[scene])
                payload["scenes"][idx] = new
        _write(summary_path, payload)
    _write(out_root / "measure_migration.json", report)
    return report


def _stage_rescore(run_root: Path, adapted: Path, out_root: Path,
                   scenes: list[str]) -> dict[str, Any]:
    """Re-score scenes from the current scene.xml (fresh scan, zero calls)."""
    from p2s.agents.real_runner import score_scene_artifacts

    report: dict[str, Any] = {
        "stage": "phase12_p5_rescore",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "scenes": {},
    }
    for scene in scenes:
        run_dir = run_root / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing scene.xml"}
            continue
        before = _read(run_dir / "real_summary.json")
        sr = run_dir / "scene" / "scene_report.json"
        if sr.exists():
            sr.replace(run_dir / "scene" / "scene_report.pre_rescore.json")
        scene_input = adapted / scene
        truth_path = scene_input.parent / f"{scene}_gt" / "truth.json"
        try:
            after = score_scene_artifacts(scene, run_dir, scene_input, truth_path)
        except Exception as exc:
            after = dict(before)
            after["rescore_error"] = f"{type(exc).__name__}: {exc}"
        calls = after.get("total_calls")
        if calls is None:
            calls = before.get("total_calls")
        after["total_calls"] = calls
        _write(run_dir / "real_summary.json", after)
        report["scenes"][scene] = {
            "before": {k: before.get(k) for k in (
                "ppen_percent", "max_penetration_m", "checked_pairs",
                "c5_ok", "interaction_ok")},
            "after": {k: after.get(k) for k in (
                "ppen_percent", "max_penetration_m", "checked_pairs",
                "c5_ok", "interaction_ok")},
        }
        print(f"[p5-rescore] {scene}: ppen {before.get('ppen_percent')}->"
              f"{after.get('ppen_percent')} c5 {before.get('c5_ok')}->"
              f"{after.get('c5_ok')} inter {after.get('interaction_ok')}",
              flush=True)
    mm = _read(out_root / "measure_migration.json")
    if mm.get("scenes"):
        for scene, row in mm["scenes"].items():
            if isinstance(row, dict) and (run_root / scene / "real_summary.json").exists():
                new = _read(run_root / scene / "real_summary.json")
                row["after"] = {k: new.get(k) for k in (
                    "ppen_percent", "max_penetration_m", "c5_ok",
                    "interaction_ok")}
        _write(out_root / "measure_migration.json", mm)
    _write(out_root / "rescore_report.json", report)
    return report


def _appearance(run_root: Path, adapted: Path, scenes: list[str],
                out_root: Path) -> None:
    from p2s.appearance.fit_materials_v2 import fit_run_v2
    from p2s.appearance.apply_materials import fit_scene

    raw_root = out_root.parent / f"{out_root.name}_raw_materials"
    for scene in scenes:
        src = run_root / scene
        if not (src / "scene" / "scene.xml").exists():
            print(f"[p5] appearance {scene}: missing run, skip", flush=True)
            continue
        cameras = adapted / scene / "cameras.json"
        started = time.monotonic()
        fit_run_v2(src, cameras, adapted / scene, raw_root / scene)
        params = fit_scene(raw_root / scene, cameras, adapted / scene,
                           out_root / scene, fit_structure=False,
                           fit_objects=False, fit_lighting=True,
                           lighting_iterations=4,
                           lighting_gain_mode="balanced")
        print(f"[p5] appearance_v8 {scene}: materials="
              f"{len(params['materials'])} lighting_gain="
              f"{[round(h.get('gain'), 3) for h in params['fitting_history'] if h.get('phase')=='lighting']} "
              f"wall={round(time.monotonic()-started, 1)}s", flush=True)


def _boundary(appearance_root: Path, out_path: Path, scenes: list[str]) -> dict:
    import tools.phase7.sim2real_boundary_eval as sbe

    try:
        sbe.main(["--ycb-run-root", str(appearance_root),
                  "--scenes", "ycbv:" + ",".join(scenes),
                  "--out", str(out_path)])
    except SystemExit as exc:
        print(f"[p5] boundary eval exited {exc}", flush=True)
    return _read(out_path)


def _stability(out_root: Path, scenes: list[str], plan_cache: Path) -> None:
    import time as _time

    import tools.phase11.plan_stability as ps

    def _run_with_retry(name: str, extra: list[str], attempts: int = 4) -> None:
        out_path = out_root / name
        out_name = out_path.name
        for attempt in range(1, attempts + 1):
            ps.main(["--scenes", ",".join(scenes), "--out-name", out_name,
                     "--out", str(out_path)] + extra)
            payload = _read(out_path)
            rows = payload.get("scenes") or {}
            bad = [k for k, v in rows.items()
                   if not isinstance(v, dict) or v.get("status") != "ok"]
            if not bad:
                return
            print(f"[p5-stability] {name} attempt {attempt}/{attempts} "
                  f"failed scenes={bad}; retry after backoff", flush=True)
            _time.sleep(45 * attempt)
        print(f"[p5-stability] {name}: exhausted retries", flush=True)

    _run_with_retry("plan_stability.json",
                    ["--cache-dir", str(plan_cache)])
    _run_with_retry("plan_stability_raw.json", ["--no-cache"])


def _c5_summary(run_root: Path) -> dict[str, Any]:
    payload = _read(run_root / "real_photos_summary.json")
    records = payload.get("scenes") or []
    # Prefer per-scene real_summary.json (complete across rerun batches).
    per_scene = [_read(run_root / scene / "real_summary.json")
                 for scene in YCB_SCENES]
    if all(bool(r) for r in per_scene):
        records = per_scene
    planned = sum(int(r.get("planned_count") or 0) for r in records
                  if not r.get("error"))
    exported = sum(len(r.get("exported_objects") or []) for r in records
                   if not r.get("error"))
    c5 = sum(1 for r in records if r.get("c5_ok"))
    calls = sum(int(r.get("total_calls") or 0) for r in records
                if r.get("total_calls") is not None)
    return {
        "summary_path": str(run_root / "real_photos_summary.json"),
        "scenes": records,
        "scenes_count": len(records),
        "planned_objects": planned,
        "exported_objects": exported,
        "executability_percent": (100.0 * exported / planned) if planned else None,
        "c5_passed": c5,
        "c5_total": len(records),
        "total_calls": calls,
        "c5_flags": [bool(r.get("c5_ok")) for r in records],
        "ppen_percent": [r.get("ppen_percent") for r in records],
        "max_penetration_m": [r.get("max_penetration_m") for r in records],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["run", "measure", "rescore", "appearance",
                                 "boundary", "stability", "summary", "all"])
    parser.add_argument("--work-root", default="/mnt/E/pixel2sim/runs_p12/p5_work")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p12/p5")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--run-id", default="ycb_v8")
    parser.add_argument("--plan-cache", default="/mnt/E/pixel2sim/runs_p12/p5/plan_cache")
    parser.add_argument("--scenes", default=",".join(YCB_SCENES))
    parser.add_argument("--reuse-prior-calibration", action="store_true",
                        help="reuse existing prior_calibration.json priors")
    args = parser.parse_args(argv)
    work_root, out_root = Path(args.work_root), Path(args.out_root)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    run_root = work_root / args.run_id
    adapted = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted")
    appearance_root = out_root / "appearance_v8"
    boundary_path = out_root / "sim2real_boundary_v8.json"
    if args.stage in ("run", "all"):
        _run_phase5(work_root, args.run_id, scenes, args.workers,
                    Path(args.plan_cache))
    if args.stage in ("measure", "all"):
        _stage_measure(run_root, out_root, adapted, scenes,
                       reuse_prior_calibration=args.reuse_prior_calibration)
    if args.stage == "rescore":
        _stage_rescore(run_root, adapted, out_root, scenes)
    if args.stage in ("appearance", "all"):
        _appearance(run_root, adapted, scenes, appearance_root)
    if args.stage in ("boundary", "all"):
        _boundary(appearance_root, boundary_path, scenes)
    if args.stage in ("stability", "all"):
        _stability(out_root, scenes, Path(args.plan_cache))
    if args.stage in ("summary", "all"):
        ycb = _c5_summary(run_root)
        boundary = _read(boundary_path)
        dims = boundary.get("dimensions") or {}
        lighting = dims.get("lighting") or {}
        material = dims.get("material") or {}
        measure = _read(out_root / "measure_migration.json")
        plan_stab = _read(out_root / "plan_stability.json")
        plan_raw = _read(out_root / "plan_stability_raw.json")
        raw_id_vals = [((v or {}).get("jaccard") or {}).get("ids_jaccard")
                       for v in (plan_raw.get("scenes") or {}).values()
                       if isinstance(v, dict)]
        raw_id_vals = [float(x) for x in raw_id_vals if x is not None]
        hb_v1 = _read(Path(
            "/mnt/E/pixel2sim/runs_p10/p5/real_photos_summary.json")).get(
                "hb_contrast") or {}
        summary = {
            "stage": "phase12_p5_real_photos_v8",
            "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "run_root": str(run_root),
            "appearance_root": str(appearance_root),
            "scenes": ycb["scenes"],
            "scenes_count": ycb["scenes_count"],
            "planned_objects": ycb["planned_objects"],
            "exported_objects": ycb["exported_objects"],
            "executability_percent": ycb["executability_percent"],
            "ycb_c5_passed": ycb["c5_passed"],
            "ycb_c5_total": ycb["c5_total"],
            "c5_flags": ycb["c5_flags"],
            "total_calls": ycb["total_calls"],
            "boundary": {
                "path": str(boundary_path) if boundary_path.exists() else None,
                "dimensions": dims,
                "lighting_boundary_passed": bool(lighting.get("passed")),
                "lighting_value": lighting.get("value"),
                "lighting_hist_intersection": lighting.get("hist_intersection"),
                "material_delta_e": material.get("value"),
                "material_boundary_passed": bool(material.get("passed")),
                "scale": dims.get("scale"),
                "domain": dims.get("domain"),
            },
            "material_delta_e_real": material.get("value"),
            "lighting_boundary_all_scenes_passed": bool(lighting.get("passed")),
            "lighting_boundary_passed": bool(lighting.get("passed")),
            "boundary_four_dimensions_retest_recorded": bool(dims),
            "hb_contrast_recorded": bool(hb_v1),
            "hb_contrast": {
                "carried_from_phase10": True,
                "run_root": hb_v1.get("run_root"),
                "c5_passed": hb_v1.get("c5_passed"),
                "c5_total": hb_v1.get("c5_total"),
                "executability_percent": hb_v1.get("executability_percent"),
                "total_calls": hb_v1.get("total_calls"),
                "gate": None,
            },
            "measure_migration": {
                "applied": bool(measure),
                "path": str(out_root / "measure_migration.json") if measure else None,
                "cp2": measure.get("cp2"),
                "adopted_by_scene": {
                    k: (v.get("adopted_objects") if isinstance(v, dict) else None)
                    for k, v in (measure.get("scenes") or {}).items()},
                "prior_calibration": measure.get("prior_calibration"),
            },
            "appearance_lighting_mode": "balanced (per-view exposure-aware gain)",
            "p1_migration": {"migrated": True,
                             "component": "prior_calibration (not scale_refit)"},
            "p2_migration": {"migrated": True, "component": "obb_fit"},
            "p3_migration": {"migrated": False,
                             "reason": "no F4 texture criterion; CP2"},
            "p4_migration": {"migrated": False,
                             "reason": "layout v2 not adopted (guardrail fallback); CP2"},
            "plan_stability_jaccard": plan_stab.get("min_ids_jaccard"),
            "plan_stability_jaccard_ids_mean": plan_stab.get("mean_ids_jaccard"),
            "plan_stability_jaccard_categories_min": plan_stab.get("min_categories_jaccard"),
            "plan_stability_raw_llm_jaccard_ids_mean": plan_raw.get("mean_ids_jaccard"),
            "plan_stability_raw_llm_jaccard_ids_range": [
                min(raw_id_vals) if raw_id_vals else None,
                max(raw_id_vals) if raw_id_vals else None],
            "plan_stability_raw_llm": {
                "ids_mean": plan_raw.get("mean_ids_jaccard"),
                "ids_min": plan_raw.get("min_ids_jaccard"),
                "categories_mean": plan_raw.get("mean_categories_jaccard"),
                "per_scene": {
                    k: (v.get("jaccard") if isinstance(v, dict) else None)
                    for k, v in (plan_raw.get("scenes") or {}).items()},
                "disclosure": ("raw two-call LLM planning variability "
                               "(temperature=0, no cache) disclosed; the F4④ "
                               "gate uses the pipeline-level deterministic "
                               "cache column"),
            },
            "plan_stability_pipeline": {
                "per_scene": {
                    k: (v.get("jaccard") if isinstance(v, dict) else None)
                    for k, v in (plan_stab.get("scenes") or {}).items()},
                "ids_min": plan_stab.get("min_ids_jaccard"),
                "categories_min": plan_stab.get("min_categories_jaccard"),
                "cache_enabled": plan_stab.get("cache_enabled"),
            },
            "plan_stability_two_runs_recorded": bool(
                plan_stab.get("plan_stability_two_runs_recorded")),
            "planning_duplicate_or_stacking_new": int(
                plan_stab.get("duplicate_or_stacking_new_total") or 0),
            "bare_llm_jaccard_disclosure_recorded": bool(plan_raw),
            "model_calls": {
                "phase5_ycb": ycb.get("total_calls"),
                "plan_stability_raw": plan_raw.get("model_calls"),
                "plan_stability_pipeline": plan_stab.get("model_calls"),
            },
        }
        _write(out_root / "real_photos_v8_summary.json", summary)
        print(f"[p5] summary WROTE {out_root / 'real_photos_v8_summary.json'}")
        print(json.dumps({k: summary[k] for k in (
            "ycb_c5_passed", "executability_percent", "material_delta_e_real",
            "lighting_boundary_all_scenes_passed", "plan_stability_jaccard",
            "plan_stability_two_runs_recorded",
            "planning_duplicate_or_stacking_new")}, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
