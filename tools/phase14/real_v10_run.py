#!/usr/bin/env python3
"""Phase 14 P3: real-domain consolidation v10 (YCB 5 scenes, F3).

Starts from the Phase 13 v9 terminal work run
(``runs_p13/p3_work/ycb_v9``, C5 3/5) and applies:

  * ``base``          - copy v9 work runs to ``runs_p14/p3_work/ycb_v10``;
  * ``migrate``       - migrate P1 entity improvements (entity containment
                        refinement on real boxes; evidence-gated; no-op
                        disclosed when no shift is supported);
  * ``repair``        - targeted repair of 000055 / 000057 with the exact
                        ``mj_geomDistance`` collision solver
                        (``collision_solve.solve_scene_distance``) within the
                        frozen trust intervals (<=3 repair rounds/scene);
  * ``score``         - re-score all scenes from ``scene.xml`` through
                        ``score_scene_artifacts`` (C5 / P-Pen / interaction);
  * ``appearance``    - per-scene chroma calibration attempt on
                        ``appearance_v9`` with a per-scene guardrail (lighting
                        rule must keep passing and delta-E must improve; else
                        roll back to v9 appearance);
  * ``boundary``      - four-dimension sim2real boundary on the delivered
                        appearance run;
  * ``stability``     - pipeline (cache replay) + cold-start (cache disabled)
                        planning evidence (fresh cold-start probe);
  * ``summary``       - delegates to ``tools/phase14/real_v10_eval.py``.

    tools/run.sh python tools/phase14/real_v10_run.py --stage all
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = ["000050", "000055", "000049", "000057", "000051"]
TARGET_SCENES = ["000055", "000057"]
V9_WORK = Path("/mnt/E/pixel2sim/runs_p13/p3_work/ycb_v9")
V10_WORK = Path("/mnt/E/pixel2sim/runs_p14/p3_work/ycb_v10")
V13_OUT = Path("/mnt/E/pixel2sim/runs_p13/p3")
V10_OUT = Path("/mnt/E/pixel2sim/runs_p14/p3")
ADAPTED = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted")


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


def _copy_run(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, symlinks=True)


def stage_base(scenes: list[str]) -> dict[str, Any]:
    report = {"stage": "phase14_p3_base", "scenes": {}}
    for scene in scenes:
        _copy_run(V9_WORK / scene, V10_WORK / scene)
        report["scenes"][scene] = {"copied_from": str(V9_WORK / scene)}
        print(f"[v10-base] {scene} copied", flush=True)
    for name in ("plan_spacing_summary.json",):
        src = V13_OUT / name
        if src.exists():
            shutil.copyfile(src, V10_OUT / name)
    _write(V10_OUT / "base_report.json", report)
    return report


def stage_migrate(scenes: list[str]) -> dict[str, Any]:
    """Migrate P1 entity improvements to the real-domain runs."""
    from p2s.measurement.semantic_assign import (build_entity_groups,
                                                 upright_basis_from_cameras)
    from p2s.scene.entity_merge import (containment_refinement,
                                        load_scene_boxes)
    from p2s.scene.placement_refine import _shift_facts_and_pose
    from p2s.scene.assembly import integrate

    report: dict[str, Any] = {"stage": "phase14_p3_entity_migration",
                              "p1_delivered_mechanisms": ["merge_refine"],
                              "p1_split_and_adjacency": (
                                  "not applicable to free-object real scenes "
                                  "(no composite fixture entity groups)"),
                              "scenes": {}, "n_shifts_total": 0}
    for scene in scenes:
        run_dir = V10_WORK / scene
        cameras = _read(ADAPTED / scene / "cameras.json")
        basis = upright_basis_from_cameras(cameras)
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        boxes = load_scene_boxes(run_dir)
        groups = build_entity_groups(boxes, plan_map, basis=basis)
        refinement = containment_refinement(boxes, groups, basis, margin_m=0.05)
        applied = 0
        for oid, delta in sorted(refinement["shifts"].items()):
            obj_dir = run_dir / "objects" / oid
            if obj_dir.is_dir():
                _shift_facts_and_pose(
                    obj_dir, new_bbox=None,
                    delta=__import__("numpy").asarray(delta, dtype=float),
                    method="phase14_entity_containment_refine",
                    extra={"source": "p1_entity_improvement_migration"})
                applied += 1
        if applied:
            integrate(run_dir)
        report["scenes"][scene] = {
            "n_entity_groups": groups["n_groups"],
            "n_shift_candidates": len(refinement["decisions"]),
            "n_applied_shifts": applied,
            "applied": applied > 0,
        }
        report["n_shifts_total"] += applied
        print(f"[v10-migrate] {scene}: groups={groups['n_groups']} "
              f"shifts={applied}", flush=True)
    _write(V10_OUT / "entity_migration_report.json", report)
    return report


def stage_repair(scenes: list[str]) -> dict[str, Any]:
    from p2s.scene.collision_solve import solve_scene_distance

    report: dict[str, Any] = {"stage": "phase14_p3_pre_repair",
                              "target_scenes": TARGET_SCENES,
                              "repair_rounds_max": 3, "scenes": {}}
    for scene in scenes:
        run_dir = V10_WORK / scene
        if scene not in TARGET_SCENES:
            sr = _read(run_dir / "real_summary.json")
            report["scenes"][scene] = {
                "target": False, "rounds": 0,
                "before": {k: sr.get(k) for k in (
                    "ppen_percent", "max_penetration_m", "c5_ok")}}
            continue
        res = solve_scene_distance(run_dir, apply=True, max_iters=40,
                                   tol_m=0.002)
        report["scenes"][scene] = {
            "target": True,
            "rounds": 1,
            "initial_violations": res.get("initial_violations"),
            "final_violations": res.get("final_violations"),
            "initial_min_distance_m": res.get("initial_min_distance_m"),
            "final_min_distance_m": res.get("final_min_distance_m"),
            "steps": res.get("steps"),
            "deltas": res.get("deltas"),
        }
        print(f"[v10-repair] {scene}: violations "
              f"{res.get('initial_violations')} -> {res.get('final_violations')}"
              f" steps={res.get('n_steps')}", flush=True)
    _write(V10_OUT / "repair_report.json", report)
    return report


def stage_score(scenes: list[str], out_name: str = "score_report.json"
                ) -> dict[str, Any]:
    from p2s.agents.real_runner import score_scene_artifacts

    report: dict[str, Any] = {"stage": "phase14_p3_score", "scenes": {}}
    for scene in scenes:
        run_dir = V10_WORK / scene
        before = _read(run_dir / "real_summary.json")
        sr = run_dir / "scene" / "scene_report.json"
        if sr.exists():
            archive = run_dir / "scene" / (
                "scene_report.before_" + out_name.replace(".json", "") + ".json")
            # always move the stale report away so score_scene_artifacts
            # re-derives the scan from the current scene.xml
            if archive.exists():
                archive.unlink()
            sr.replace(archive)
        scene_input = ADAPTED / scene
        truth_path = ADAPTED.parent / f"{scene}_gt" / "truth.json"
        after = score_scene_artifacts(scene, run_dir, scene_input,
                                      str(truth_path))
        if after.get("total_calls") is None:
            after["total_calls"] = before.get("total_calls")
        _write(run_dir / "real_summary.json", after)
        report["scenes"][scene] = {
            "before": {k: before.get(k) for k in (
                "ppen_percent", "max_penetration_m", "checked_pairs",
                "c5_ok", "interaction_ok")},
            "after": {k: after.get(k) for k in (
                "ppen_percent", "max_penetration_m", "checked_pairs",
                "c5_ok", "interaction_ok")},
        }
        print(f"[v10-score] {scene}: ppen {before.get('ppen_percent')} -> "
              f"{after.get('ppen_percent')} c5 {before.get('c5_ok')} -> "
              f"{after.get('c5_ok')}", flush=True)
    _write(V10_OUT / out_name, report)
    return report


def stage_appearance(scenes: list[str]) -> dict[str, Any]:
    """Per-scene chroma calibration attempt with a strict guardrail."""
    from p2s.appearance.photometric_calib import calibrate_scene

    src_root = V13_OUT / "appearance_v9"
    cand_root = V10_OUT / "appearance_v10_candidate"
    out_root = V10_OUT / "appearance_v10"
    report: dict[str, Any] = {"stage": "phase14_p3_appearance",
                              "guardrail": (
                                  "adopt calibrated scene only if lighting rule "
                                  "keeps passing (rel<=0.35 or hist>=0.60) and "
                                  "delta-E median strictly improves; else "
                                  "roll back to v9 appearance"),
                              "scenes": {}}
    for scene in scenes:
        src = src_root / scene
        cand = cand_root / scene
        dst = out_root / scene
        if dst.exists():
            shutil.rmtree(dst)
        if not src.exists():
            report["scenes"][scene] = {"error": "missing v9 appearance"}
            continue
        _copy_run(src, cand)
        # start from a clean copy for the delivered blend (no eval renders)
        _copy_run(src, dst)
        cameras = ADAPTED / scene / "cameras.json"
        observed = ADAPTED / scene / "rgb"
        try:
            res = calibrate_scene(
                cand, cameras, observed, iterations=4,
                light_gain_bounds=(1.0, 1.0), geom_gain_bounds=(0.3, 3.0))
        except Exception as exc:
            report["scenes"][scene] = {
                "adopted": False,
                "error": f"{type(exc).__name__}: {exc}"}
            continue
        init = res.get("initial_metrics") or {}
        final = res.get("final_metrics") or {}
        lighting_ok = bool(
            (final.get("rel_median_diff") is not None
             and final["rel_median_diff"] <= 0.35)
            or (final.get("hist_intersection") is not None
                and final["hist_intersection"] >= 0.60))
        de_before = init.get("delta_e_median")
        de_after = final.get("delta_e_median")
        improved = bool(de_before is not None and de_after is not None
                        and de_after < de_before - 1e-6)
        adopt = bool(lighting_ok and improved)
        if adopt:
            if dst.exists():
                shutil.rmtree(dst)
            _copy_run(cand, dst)
            # clean the calibration side-effect renders from the delivered run
            for sub in ("_boundary_eval_renders", "evaluation"):
                target = dst / sub
                if target.exists():
                    shutil.rmtree(target)
        report["scenes"][scene] = {
            "adopted": adopt,
            "lighting_ok": lighting_ok,
            "delta_e_before": de_before,
            "delta_e_after": de_after,
            "lighting_before": init.get("rel_median_diff"),
            "lighting_after": final.get("rel_median_diff"),
            "reason": ("adopted: lighting kept passing and delta-E improved"
                       if adopt else "rolled back to v9 appearance "
                       "(guardrail: lighting or delta-E)"),
        }
        print(f"[v10-appearance] {scene}: adopt={adopt} dE "
              f"{de_before} -> {de_after}", flush=True)
    _write(V10_OUT / "appearance_v10_report.json", report)
    return report


def stage_boundary(scenes: list[str]) -> dict[str, Any]:
    import tools.phase7.sim2real_boundary_eval as sbe

    out_path = V10_OUT / "sim2real_boundary_v10.json"
    try:
        sbe.main(["--ycb-run-root", str(V10_OUT / "appearance_v10"),
                  "--scenes", "ycbv:" + ",".join(scenes),
                  "--out", str(out_path)])
    except SystemExit as exc:
        print(f"[v10-boundary] eval exited {exc}", flush=True)
    return _read(out_path)


def _mean_jaccard(payload: dict[str, Any]) -> float | None:
    vals = [((v or {}).get("jaccard") or {}).get("ids_jaccard")
            for v in (payload.get("scenes") or {}).values()
            if isinstance(v, dict)]
    vals = [float(x) for x in vals if x is not None]
    return float(sum(vals) / len(vals)) if vals else None


def _sum_calls(payload: dict[str, Any]) -> int:
    total = 0
    for v in (payload.get("scenes") or {}).values():
        if not isinstance(v, dict):
            continue
        for side in ("a", "b"):
            usage = (v.get("usage") or {}).get(side) or {}
            total += int(usage.get("total_calls") or usage.get("calls") or 0)
    if total == 0:
        total = int(payload.get("model_calls") or 0)
    return total


def stage_stability(scenes: list[str]) -> dict[str, Any]:
    import tools.phase11.plan_stability as ps

    cache_dir = V10_OUT / "plan_cache"
    src_cache = V13_OUT / "plan_cache"
    if src_cache.is_dir() and not cache_dir.exists():
        shutil.copytree(src_cache, cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"stage": "phase14_p3_stability"}
    ps.main(["--scenes", ",".join(scenes),
             "--out", str(V10_OUT / "plan_stability.json"),
             "--out-name", "plan_stability.json",
             "--cache-dir", str(cache_dir)])
    pipeline = _read(V10_OUT / "plan_stability.json")
    hits = [bool((((v or {}).get("cache") or {}).get("a_hit"))
                 and (((v or {}).get("cache") or {}).get("b_hit")))
            for v in (pipeline.get("scenes") or {}).values()
            if isinstance(v, dict)]
    report["pipeline_cache_hit_rate"] = (sum(hits) / len(hits)) if hits else None
    report["pipeline_jaccard_mean"] = _mean_jaccard(pipeline)
    report["pipeline_calls"] = _sum_calls(pipeline)
    cold_path = V10_OUT / "plan_stability_cold_start.json"
    try:
        ps.main(["--scenes", ",".join(scenes),
                 "--out", str(cold_path),
                 "--out-name", "plan_stability_cold_start.json",
                 "--no-cache"])
    except SystemExit as exc:
        print(f"[v10-stability] cold-start exited {exc}", flush=True)
    cold = _read(cold_path)
    report["cold_start_jaccard_mean"] = _mean_jaccard(cold)
    report["cold_start_calls"] = _sum_calls(cold) or int(
        cold.get("model_calls") or 0)
    report["cold_start_scenes"] = {
        k: ((v or {}).get("jaccard") or {}) for k, v in
        (cold.get("scenes") or {}).items() if isinstance(v, dict)}
    _write(V10_OUT / "stability_report.json", report)
    print(f"[v10-stability] pipeline={report['pipeline_jaccard_mean']} "
          f"hit_rate={report['pipeline_cache_hit_rate']} "
          f"cold_start={report['cold_start_jaccard_mean']} "
          f"calls={report['pipeline_calls']}+{report['cold_start_calls']}",
          flush=True)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["base", "migrate", "repair", "score",
                                 "appearance", "boundary", "stability",
                                 "summary", "all"])
    parser.add_argument("--scenes", default=",".join(SCENES))
    args = parser.parse_args(argv)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    V10_OUT.mkdir(parents=True, exist_ok=True)
    if args.stage in ("base", "all"):
        stage_base(scenes)
    if args.stage in ("migrate", "all"):
        stage_migrate(scenes)
    if args.stage in ("repair", "all"):
        stage_repair(scenes)
    if args.stage in ("score", "all", "repair"):
        stage_score(scenes, "score_report.json")
    if args.stage in ("appearance", "all"):
        stage_appearance(scenes)
    if args.stage in ("boundary", "all"):
        stage_boundary(scenes)
    if args.stage in ("stability", "all"):
        stage_stability(scenes)
    if args.stage in ("summary", "all"):
        from tools.phase14.real_v10_eval import main as eval_main
        return eval_main([])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
