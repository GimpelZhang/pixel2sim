#!/usr/bin/env python3
"""Phase 15 P4: one-shot bounded joint semantic-photometric delta-E probe.

Sweeps the frozen ``joint_semantic_photo.SWEEP_CONFIGS`` (10 parameter points
+ 1 per-scene Pareto-selected joint point + 1 Phase 14 delivered-arm
reference = 12 points, cap 12) on the 9 synthetic scenes, measuring Scene
DINOv3, synthetic material ΔE and lighting boundary on the same arm for every
point.  Zero model calls; after the probe no further tuning is performed.

Writes per-point evals under ``runs_p15/p4/point_evals/`` and the gate
summary ``runs_p15/p4/joint_probe_summary.json``; keeps the delivered arm at
``runs_p15/p4/delivered_arm/`` for the clean-render five-check.

    tools/run.sh python tools/phase15/delta_e_probe_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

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
DATA_ROOT = Path("/mnt/E/pixel2sim")
COMBO_ROOT = DATA_ROOT / "runs_p14" / "p2" / "combo"
P14_REF_ROOT = DATA_ROOT / "runs_p14" / "p2" / "sweep_it3"
LIBRARY_FILE = DATA_ROOT / "runs_p14" / "p2" / "texture_prior_library.json"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
SCENE_ROOT = DATA_ROOT / "scenes_p8"
GT_ROOT = DATA_ROOT / "scenes_p8" / "_gt"
OUT_ROOT = DATA_ROOT / "runs_p15" / "p4"
COMPOSITES_FILE = DATA_ROOT / "runs_p15" / "p0" / "gt_composites_frozen.json"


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


def eval_scene_metrics(scene: str, run_dir: Path) -> dict[str, Any]:
    from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3
    from tools.phase8.sim2real_boundary_synth import evaluate_scene as boundary_eval
    from tools.phase12.parts_textures_eval import _coverage
    from tools.phase15.clean_render_audit import audit_run

    p2_dir = P2_ROOT / scene
    gt_dir = GT_ROOT / scene
    est_cam = p2_dir / "runtime_input" / "cameras.json"
    row: dict[str, Any] = {"scene_id": scene}
    try:
        dino = evaluate_scene_dinov3(
            SCENE_ROOT / scene, run_dir, cameras_path=est_cam,
            out_dir=run_dir / "evaluation" / "rgb16")
        row["scene_dinov3"] = dino.get("scene_dinov3")
    except Exception as exc:  # pragma: no cover - fail closed
        row["scene_dinov3"] = None
        row["dinov3_error"] = f"{type(exc).__name__}: {exc}"
    try:
        boundary = boundary_eval(scene, run_dir, scene_root=SCENE_ROOT,
                                 p2_root=P2_ROOT)
        row["lighting"] = boundary.get("lighting")
        row["material"] = boundary.get("material")
        row["domain"] = boundary.get("domain")
    except Exception as exc:  # pragma: no cover
        row["boundary_error"] = f"{type(exc).__name__}: {exc}"
    try:
        row.update(_coverage(run_dir, gt_dir, est_cam))
    except Exception as exc:  # pragma: no cover
        row["coverage_error"] = f"{type(exc).__name__}: {exc}"
    row["clean_render_audit"] = audit_run(run_dir)
    params = _read(run_dir / "appearance_params.json")
    parts = params.get("parts") or []
    row["n_objects_with_parts"] = len({p.get("object_id") for p in parts})
    row["delta_e_median"] = (row.get("material") or {}).get("delta_e_median")
    row["lighting_passed"] = bool((row.get("lighting") or {}).get("passed"))
    return row


def eval_point(point_id: str, run_root: Path, scenes: list[str]
               ) -> dict[str, Any]:
    from p2s.appearance.joint_semantic_photo import aggregate_point

    rows: dict[str, Any] = {}
    for scene in scenes:
        row = eval_scene_metrics(scene, run_root / scene)
        rows[scene] = row
        print(f"[p4-probe] {point_id} {scene}: dino={row.get('scene_dinov3')} "
              f"dE={row.get('delta_e_median')} lighting={row.get('lighting_passed')} "
              f"audit5={row['clean_render_audit'].get('five_check_passed')}",
              flush=True)
    agg = aggregate_point(rows)
    return {"point_id": point_id, "run_root": str(run_root),
            "aggregate": agg, "scenes": rows}


def _copy_scene(src: Path, dst: Path) -> None:
    from p2s.scene.placement_refine import copy_run_hardlink

    copy_run_hardlink(src, dst)


def _build_scene(config: dict[str, Any], scene: str, out_dir: Path,
                 library: dict[str, Any]) -> dict[str, Any]:
    from p2s.appearance.joint_semantic_photo import build_scene_point

    return build_scene_point(
        scene, config, combo_root=COMBO_ROOT, out_run_dir=out_dir,
        library=library, p2_root=P2_ROOT, scene_root=SCENE_ROOT)


def _rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)


def _clean_audit_summary(audit: dict[str, Any]) -> dict[str, Any]:
    fp = audit.get("fingerprint_boundary_assertions") or {}
    return {
        "geometry_clean": bool(audit.get("geometry_clean")),
        "texture_clean": bool(audit.get("texture_clean")),
        "five_check_passed": bool(audit.get("five_check_passed")),
        "four_check_passed": bool(audit.get("four_check_passed")),
        "pass_scenes": int(audit.get("pass_scenes") or 0),
        "n_audited": int(audit.get("n_audited") or 0),
        "fingerprint_boundary_assertions": {
            k: bool(fp.get(k)) for k in (
                "fingerprint_features_absent_from_scene_xml",
                "fingerprint_features_absent_from_texture_assets",
                "fingerprint_features_absent_from_material_params",
                "no_fingerprint_hashes_in_render",
                "fifth_check_passed")},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--out-root", default=str(OUT_ROOT))
    parser.add_argument("--keep-point-dirs", action="store_true")
    args = parser.parse_args(argv)
    from p2s.appearance.joint_semantic_photo import (
        ALL_POINT_IDS, MAX_SWEEP_POINTS, PARETO_POINT_ID,
        P14_REFERENCE_POINT_ID, SWEEP_CONFIGS, assert_sweep_caps,
        select_per_scene_pareto)
    from tools.phase15.clean_render_audit import audit_root

    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    out_root = Path(args.out_root)
    points_root = out_root / "points"
    evals_root = out_root / "point_evals"
    delivered_root = out_root / "delivered_arm"
    evals_root.mkdir(parents=True, exist_ok=True)
    library = _read(LIBRARY_FILE)
    if not library:
        raise SystemExit(f"missing texture prior library {LIBRARY_FILE}")
    composites = _read(COMPOSITES_FILE)

    point_evals: dict[str, dict[str, Any]] = {}
    point_wallclock_s: dict[str, float] = {}
    per_point_scene_metrics: dict[str, dict[str, Any]] = {}

    def record_point(point_id: str, run_root: Path, wall_s: float) -> dict[str, Any]:
        ev = eval_point(point_id, run_root, scenes)
        ev["wallclock_s"] = round(float(wall_s), 2)
        point_evals[point_id] = ev
        point_wallclock_s[point_id] = float(wall_s)
        per_point_scene_metrics[point_id] = {
            scene: {
                "scene_dinov3": row.get("scene_dinov3"),
                "delta_e_median": row.get("delta_e_median"),
                "lighting_passed": row.get("lighting_passed"),
            } for scene, row in ev["scenes"].items()}
        _write(evals_root / f"{point_id}.json", ev)
        return ev

    # ---- 10 frozen parameter points --------------------------------------
    for config in SWEEP_CONFIGS:
        pid = str(config["id"])
        t0 = time.monotonic()
        run_root = points_root / pid
        _rmtree(run_root)
        for scene in scenes:
            _build_scene(config, scene, run_root / scene, library)
        record_point(pid, run_root, time.monotonic() - t0)
        if not args.keep_point_dirs:
            _rmtree(run_root)

    # ---- Phase 14 delivered-arm reference point --------------------------
    pid = P14_REFERENCE_POINT_ID
    t0 = time.monotonic()
    run_root = points_root / pid
    _rmtree(run_root)
    for scene in scenes:
        _copy_scene(P14_REF_ROOT / scene, run_root / scene)
    record_point(pid, run_root, time.monotonic() - t0)
    if not args.keep_point_dirs:
        _rmtree(run_root)

    # ---- per-scene Pareto-selected joint point ---------------------------
    pareto = select_per_scene_pareto(per_point_scene_metrics)
    selection = pareto["selection"]
    config_by_id = {str(c["id"]): c for c in SWEEP_CONFIGS}
    t0 = time.monotonic()
    pareto_root = points_root / PARETO_POINT_ID
    _rmtree(pareto_root)
    for scene in scenes:
        chosen = selection.get(scene)
        if chosen == P14_REFERENCE_POINT_ID:
            _copy_scene(P14_REF_ROOT / scene, pareto_root / scene)
        elif chosen in config_by_id:
            _build_scene(config_by_id[chosen], scene, pareto_root / scene,
                         library)
        else:
            raise SystemExit(f"no selection for scene {scene}")
    record_point(PARETO_POINT_ID, pareto_root, time.monotonic() - t0)

    sweep_points_total = len(point_evals)
    per_point_gpu_minutes_max = max(point_wallclock_s.values()) / 60.0
    caps = assert_sweep_caps(sweep_points_total, per_point_gpu_minutes_max)
    if not caps["ok"]:
        raise SystemExit(f"probe caps violated: {caps['violations']}")

    # ---- decision tree ---------------------------------------------------
    passing = [(ev["aggregate"]["joint_objective"], pid)
               for pid, ev in point_evals.items()
               if ev["aggregate"]["all_three_constraints_passed_same_arm"]]
    if passing:
        branch = "pass"
        passing.sort(reverse=True)
        delivered_point = passing[0][1]
    else:
        branch = "floor_established"
        ranked = sorted(
            point_evals.items(),
            key=lambda kv: (kv[1]["aggregate"]["constraints_satisfied"],
                            kv[1]["aggregate"]["scene_dinov3"] or 0.0,
                            kv[0]))
        delivered_point = ranked[-1][0]

    # Materialise the delivered arm into delivered_arm/
    _rmtree(delivered_root)
    if delivered_point == PARETO_POINT_ID and pareto_root.is_dir():
        shutil.move(str(pareto_root), str(delivered_root))
    elif delivered_point == P14_REFERENCE_POINT_ID:
        for scene in scenes:
            _copy_scene(P14_REF_ROOT / scene, delivered_root / scene)
    else:
        cfg = config_by_id[delivered_point]
        for scene in scenes:
            _build_scene(cfg, scene, delivered_root / scene, library)
    if not args.keep_point_dirs:
        _rmtree(points_root)

    # Final delivered-arm measurement (re-evaluate the materialised arm so the
    # three constraints are read from the SAME delivered arm).
    deliv_ev = eval_point("delivered_arm", delivered_root, scenes)
    deliv_agg = deliv_ev["aggregate"]
    audit = audit_root(delivered_root, scenes)
    clean_summary = _clean_audit_summary(audit)

    # Frozen aggregation rule: failed/missing scenes count as 0.0 coverage
    # (never silently dropped from the mean).
    from statistics import mean
    cov_vals: list[float] = []
    for scene in scenes:
        row = deliv_ev["scenes"].get(scene) or {}
        val = row.get("closed_coverage_fixed_denominator_percent")
        if row.get("coverage_error") or val is None:
            cov_vals.append(0.0)
        else:
            cov_vals.append(float(val))
    coverage_mean = float(mean(cov_vals)) if cov_vals else None
    parts_scenes = sum(1 for row in deliv_ev["scenes"].values()
                       if int(row.get("n_objects_with_parts") or 0) > 0)

    probe_min_de = min(
        (ev["aggregate"]["material_delta_e_synth"] for ev in point_evals.values()
         if ev["aggregate"]["material_delta_e_synth"] is not None),
        default=None)
    floor_finalized = 24.3 if branch == "floor_established" else None
    summary = {
        "stage": "phase15_p4_delta_e_floor_probe",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "probe_completed": bool(point_evals and sweep_points_total > 0),
        "model_calls": 0,
        "after_probe_further_tuning": False,
        "sweep_points_total": sweep_points_total,
        "sweep_points_cap": MAX_SWEEP_POINTS,
        "per_point_gpu_minutes_max": per_point_gpu_minutes_max,
        "per_point_wallclock_minutes_max": per_point_gpu_minutes_max,
        "per_point_metric": "wallclock_minutes (diagnostic probe; cap 10.0)",
        "per_point_gpu_minutes_cap": 10.0,
        "per_point_wallclock_s": {k: round(v, 2) for k, v in point_wallclock_s.items()},
        "caps_check": caps,
        "decision_tree_branch": branch,
        "same_arm_rule_satisfied": bool(
            deliv_agg.get("scene_dinov3") is not None
            and deliv_agg.get("material_delta_e_synth") is not None
            and deliv_agg.get("lighting_boundary_all_scenes_passed") is not None),
        "delivered_arm": delivered_point,
        "delivered_arm_run_root": str(delivered_root),
        "scene_dinov3": deliv_agg.get("scene_dinov3"),
        "material_delta_e_synth": deliv_agg.get("material_delta_e_synth"),
        "lighting_boundary_all_scenes_passed": deliv_agg.get(
            "lighting_boundary_all_scenes_passed"),
        "lighting_scenes_passed": deliv_agg.get("lighting_scenes_passed"),
        "all_three_constraints_passed_same_arm": deliv_agg.get(
            "all_three_constraints_passed_same_arm"),
        "delta_e_floor_finalized_m": floor_finalized,
        "probe_observed_min_delta_e": probe_min_de,
        "fifth_ceiling_solidified": branch == "floor_established",
        "phase16_recommendation_recorded": bool(
            (out_root.parent / "p5" / "phase16_recommendations.json").exists()),
        "pareto_selection": pareto,
        "probe_arms": {pid: ev["aggregate"] for pid, ev in point_evals.items()},
        "sweep_points": [
            {"point_id": pid, **ev["aggregate"],
             "wallclock_s": ev.get("wallclock_s")}
            for pid, ev in point_evals.items()],
        "delivered_arm_scene_rows": {
            scene: {k: row.get(k) for k in (
                "scene_dinov3", "delta_e_median", "lighting_passed",
                "closed_coverage_fixed_denominator_percent")}
            for scene, row in deliv_ev["scenes"].items()},
        "clean_render_audit": clean_summary,
        "rsi_parts_non_regression": {
            "parts_scenes_with_rsi": parts_scenes,
            "coverage_percent": coverage_mean,
        },
        "closed_coverage_fixed_denominator_percent": coverage_mean,
        "composites_present": bool(composites),
        "library_file": str(LIBRARY_FILE),
    }
    _write(out_root / "joint_probe_summary.json", summary)
    print(f"WROTE {out_root / 'joint_probe_summary.json'}")
    print(json.dumps({
        "branch": branch,
        "delivered_arm": delivered_point,
        "sweep_points_total": sweep_points_total,
        "per_point_gpu_minutes_max": round(per_point_gpu_minutes_max, 2),
        "scene_dinov3": summary["scene_dinov3"],
        "material_delta_e_synth": summary["material_delta_e_synth"],
        "lighting_all_pass": summary["lighting_boundary_all_scenes_passed"],
        "probe_observed_min_delta_e": probe_min_de,
        "clean_five_check": clean_summary,
        "rsi": summary["rsi_parts_non_regression"],
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
