#!/usr/bin/env python3
"""Phase 15 P5: real-domain maintenance v11 (YCB 5 scenes, F3).

**Full-pipeline rerun discipline** (``gate_p15.yaml::F3.full_pipeline_rerun``):
the five YCB scenes are re-run end-to-end through the Phase 5 runner with a
fresh plan cache (no reuse of the Phase 12/13/14 cache) — planning, authoring,
measurement and export are all re-executed.  Budget starts at 332 receipts.

Stages
  * ``run``        - fresh Phase 5 runner -> ``runs_p15/p5_work/ycb_v11``;
  * ``migrate``    - migrate P1 instance fingerprint (free objects: no-op
                     disclosed) + P2 bounded placement refinement v2 onto the
                     v11 runs (re-measurement on real evidence);
  * ``repair``     - collision solver repair chain rerun on all scenes
                     (``collision_solve.solve_scene_distance``, <=3 rounds);
  * ``score``      - re-score every scene from scene.xml
                     (``score_scene_artifacts``: C5 / P-Pen / interaction);
  * ``appearance`` - fresh material fit v2 + balanced lighting, then per-scene
                     chroma/exposure calibration **on all five scenes** with
                     the adoption guardrail (lighting keeps passing AND ΔE
                     strictly improves; otherwise roll back to raw v11);
  * ``boundary``   - four-dimension sim2real boundary on the delivered
                     appearance run (lighting / material ΔE / scale / domain);
  * ``stability``  - pipeline (cache replay of the fresh v11 cache) +
                     cold-start (cache disabled, bounded LLM probe) planning;
  * ``summary``    - delegates to ``tools/phase15/real_v11_eval.py``.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase15/real_v11_run.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = ["000050", "000055", "000049", "000057", "000051"]
DATA_ROOT = Path("/mnt/E/pixel2sim")
ADAPTED = DATA_ROOT / "datasets" / "ycbv_adapted"
WORK_ROOT = DATA_ROOT / "runs_p15" / "p5_work"
RUN_ID = "ycb_v11"
RUN_ROOT = WORK_ROOT / RUN_ID
PLAN_CACHE_V11 = WORK_ROOT / "plan_cache_v11"
P5_OUT = DATA_ROOT / "runs_p15" / "p5"
APPEARANCE_RAW = P5_OUT / "appearance_v11_raw"
APPEARANCE_V11 = P5_OUT / "appearance_v11"
P14_SUMMARY = DATA_ROOT / "runs_p14" / "p3" / "real_v10_summary.json"
P13_OBB_SUMMARY = DATA_ROOT / "runs_p13" / "p3" / "obb_gate_summary.json"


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


def stage_run(scenes: list[str], *, workers: int = 1) -> int:
    import tools.phase5.run_real_photos as rp

    PLAN_CACHE_V11.mkdir(parents=True, exist_ok=True)
    os.environ["P2S_PLAN_CACHE_DIR"] = str(PLAN_CACHE_V11)
    argv = ["--out", str(WORK_ROOT), "--run-id", RUN_ID,
            "--workers", str(workers), "--no-doc",
            "--scenes", ",".join(scenes)]
    t0 = time.monotonic()
    rc = rp.main(argv)
    print(f"[p5] phase5 real runner {RUN_ID} rc={rc} "
          f"wall={time.monotonic() - t0:.0f}s", flush=True)
    return rc


def stage_migrate(scenes: list[str]) -> dict[str, Any]:
    """Migrate P1 (free: no-op) + P2 bounded placement refinement to v11."""
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine_v2 import refine_scene

    report: dict[str, Any] = {
        "stage": "phase15_p5_improvement_migration",
        "p1_instance_fingerprint": (
            "real-domain objects are free probes (tabletop); instance "
            "fingerprint skips free objects by rule -> no-op disclosed"),
        "p2_placement_refine_v2": {},
        "scenes": {},
        "model_calls": 0,
    }
    for scene in scenes:
        run_dir = RUN_ROOT / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing run"}
            continue
        res = refine_scene(
            run_dir, None,
            cameras_path=ADAPTED / scene / "cameras.json",
            enable_recheck=True, enable_support=True, apply=True)
        # also run P1 skip-logged disambiguation (free objects -> no-op)
        from p2s.measurement.instance_fingerprint import disambiguate_scene

        fp = disambiguate_scene(run_dir, None, apply=True, enable=True)
        report["scenes"][scene] = {
            "placement_refine_v2": {
                "n_adopted": res.get("n_adopted"),
                "applied": res.get("applied"),
                "adopted_objects": sorted(
                    oid for oid, ds in (res.get("objects") or {}).items()
                    if any(d.get("adopted") for d in ds)),
            },
            "instance_fingerprint": {
                "n_extra_instances": fp.get("n_extra_instances"),
                "enabled": fp.get("enabled"),
                "note": "free objects skipped by rule (GT-free runtime)",
            },
        }
        print(f"[v11-migrate] {scene}: p2_adopted="
              f"{report['scenes'][scene]['placement_refine_v2']['n_adopted']} "
              f"p1_extra={fp.get('n_extra_instances')}", flush=True)
    _write(P5_OUT / "entity_improvement_migration.json", report)
    return report


def stage_repair(scenes: list[str]) -> dict[str, Any]:
    from p2s.scene.collision_solve import solve_scene_distance

    report: dict[str, Any] = {
        "stage": "phase15_p5_collision_solver_repair_chain",
        "repair_rounds_max": 3, "scenes": {}, "model_calls": 0}
    for scene in scenes:
        run_dir = RUN_ROOT / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing run"}
            continue
        before = _read(run_dir / "real_summary.json")
        res = solve_scene_distance(run_dir, apply=True, max_iters=40,
                                   tol_m=0.002)
        report["scenes"][scene] = {
            "rounds": 1,
            "initial_violations": res.get("initial_violations"),
            "final_violations": res.get("final_violations"),
            "initial_min_distance_m": res.get("initial_min_distance_m"),
            "final_min_distance_m": res.get("final_min_distance_m"),
            "n_steps": res.get("n_steps"),
            "steps": res.get("steps"),
            "deltas": res.get("deltas"),
            "before_summary": {k: before.get(k) for k in (
                "ppen_percent", "max_penetration_m", "c5_ok")},
        }
        print(f"[v11-repair] {scene}: violations "
              f"{res.get('initial_violations')} -> {res.get('final_violations')} "
              f"steps={res.get('n_steps')}", flush=True)
    _write(P5_OUT / "repair_report.json", report)
    return report


def stage_score(scenes: list[str], out_name: str = "score_report.json"
                ) -> dict[str, Any]:
    from p2s.agents.real_runner import score_scene_artifacts

    report: dict[str, Any] = {"stage": "phase15_p5_score", "scenes": {}}
    for scene in scenes:
        run_dir = RUN_ROOT / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing run"}
            continue
        before = _read(run_dir / "real_summary.json")
        sr = run_dir / "scene" / "scene_report.json"
        if sr.exists():
            archive = run_dir / "scene" / (
                "scene_report.before_" + out_name.replace(".json", "") + ".json")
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
        print(f"[v11-score] {scene}: ppen {before.get('ppen_percent')} -> "
              f"{after.get('ppen_percent')} c5 {before.get('c5_ok')} -> "
              f"{after.get('c5_ok')}", flush=True)
    _write(P5_OUT / out_name, report)
    return report


def stage_appearance(scenes: list[str]) -> dict[str, Any]:
    """Fresh appearance v11 + per-scene chroma/exposure sweeps (all 5)."""
    from p2s.appearance.apply_materials import fit_scene
    from p2s.appearance.fit_materials_v2 import fit_run_v2
    from p2s.appearance.photometric_calib import calibrate_scene

    report: dict[str, Any] = {
        "stage": "phase15_p5_appearance_v11",
        "method": ("fresh fit_materials_v2 + balanced lighting, then per-"
                   "scene chroma/exposure calibration swept on ALL five "
                   "scenes with adoption guardrail"),
        "guardrail": ("adopt calibrated scene only if lighting rule keeps "
                      "passing (rel<=0.35 or hist>=0.60) and delta-E median "
                      "strictly improves; else roll back to raw v11"),
        "scenes_swept": 0,
        "scenes": {},
        "model_calls": 0,
    }
    for scene in scenes:
        src = RUN_ROOT / scene
        cameras = ADAPTED / scene / "cameras.json"
        if not (src / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"adopted": False, "error": "missing run"}
            continue
        fit_run_v2(src, cameras, ADAPTED / scene, APPEARANCE_RAW / scene)
        fit_scene(APPEARANCE_RAW / scene, cameras, ADAPTED / scene,
                  APPEARANCE_RAW / scene, fit_structure=False,
                  fit_objects=False, fit_lighting=True,
                  lighting_iterations=4, lighting_gain_mode="balanced")
        # raw copy = delivered fallback before chroma calibration
        raw_scene = P5_OUT / "_appearance_v11_raw_scene" / scene
        _copy_run(APPEARANCE_RAW / scene, raw_scene)
        cand = P5_OUT / "_appearance_v11_candidate" / scene
        _copy_run(APPEARANCE_RAW / scene, cand)
        try:
            res = calibrate_scene(
                cand, cameras, ADAPTED / scene / "rgb",
                iterations=4, light_gain_bounds=(1.0, 1.0),
                geom_gain_bounds=(0.3, 3.0))
        except Exception as exc:
            res = {}
            init = final = {}
            err = f"{type(exc).__name__}: {exc}"
        else:
            err = None
            init = res.get("initial_metrics") or {}
            final = res.get("final_metrics") or {}
        report["scenes_swept"] += 1
        lighting_ok = bool(
            (final.get("rel_median_diff") is not None
             and final["rel_median_diff"] <= 0.35)
            or (final.get("hist_intersection") is not None
                and final["hist_intersection"] >= 0.60))
        de_before = init.get("delta_e_median")
        de_after = final.get("delta_e_median")
        improved = bool(de_before is not None and de_after is not None
                        and de_after < de_before - 1e-6)
        adopted = bool(lighting_ok and improved and err is None)
        final_dir = APPEARANCE_V11 / scene
        if final_dir.exists():
            shutil.rmtree(final_dir)
        final_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(cand if adopted else raw_scene, final_dir,
                        symlinks=True)
        for sub in ("_boundary_eval_renders", "evaluation"):
            target = final_dir / sub
            if target.exists():
                shutil.rmtree(target)
        report["scenes"][scene] = {
            "adopted": adopted,
            "error": err,
            "lighting_ok": lighting_ok,
            "delta_e_before": de_before,
            "delta_e_after": de_after,
            "lighting_before": init.get("rel_median_diff"),
            "lighting_after": final.get("rel_median_diff"),
            "reason": ("adopted: lighting kept passing and delta-E improved"
                       if adopted else
                       "rolled back to raw v11 appearance (guardrail)"),
        }
        print(f"[v11-appearance] {scene}: adopt={adopted} dE "
              f"{de_before} -> {de_after} light_ok={lighting_ok}", flush=True)
    for tmp in (P5_OUT / "_appearance_v11_raw_scene",
                P5_OUT / "_appearance_v11_candidate"):
        if tmp.exists():
            shutil.rmtree(tmp)
    _write(P5_OUT / "appearance_v11_report.json", report)
    return report


def stage_boundary(scenes: list[str]) -> dict[str, Any]:
    import tools.phase7.sim2real_boundary_eval as sbe

    out_path = P5_OUT / "sim2real_boundary_v11.json"
    try:
        sbe.main(["--ycb-run-root", str(APPEARANCE_V11),
                  "--scenes", "ycbv:" + ",".join(scenes),
                  "--out", str(out_path)])
    except SystemExit as exc:
        print(f"[v11-boundary] eval exited {exc}", flush=True)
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

    report: dict[str, Any] = {"stage": "phase15_p5_stability"}

    def _run_with_retry(name: str, extra: list[str], attempts: int = 4) -> None:
        out_path = P5_OUT / name
        for attempt in range(1, attempts + 1):
            ps.main(["--scenes", ",".join(scenes), "--out", str(out_path),
                     "--out-name", name] + extra)
            payload = _read(out_path)
            rows = payload.get("scenes") or {}
            bad = [k for k, v in rows.items()
                   if not isinstance(v, dict) or v.get("status") != "ok"]
            if not bad:
                return
            print(f"[v11-stability] {name} attempt {attempt}/{attempts} "
                  f"failed scenes={bad}", flush=True)
            time.sleep(45 * attempt)

    _run_with_retry("plan_stability.json",
                    ["--cache-dir", str(PLAN_CACHE_V11)])
    pipeline = _read(P5_OUT / "plan_stability.json")
    hits = [bool((((v or {}).get("cache") or {}).get("a_hit"))
                 and (((v or {}).get("cache") or {}).get("b_hit")))
            for v in (pipeline.get("scenes") or {}).values()
            if isinstance(v, dict)]
    report["pipeline_cache_hit_rate"] = (sum(hits) / len(hits)) if hits else None
    report["pipeline_jaccard_mean"] = _mean_jaccard(pipeline)
    report["pipeline_calls"] = _sum_calls(pipeline)
    _run_with_retry("plan_stability_cold_start.json", ["--no-cache"])
    cold = _read(P5_OUT / "plan_stability_cold_start.json")
    report["cold_start_jaccard_mean"] = _mean_jaccard(cold)
    report["cold_start_calls"] = _sum_calls(cold) or int(
        cold.get("model_calls") or 0)
    report["cold_start_scenes"] = {
        k: ((v or {}).get("jaccard") or {}) for k, v in
        (cold.get("scenes") or {}).items() if isinstance(v, dict)}
    _write(P5_OUT / "stability_report.json", report)
    print(f"[v11-stability] pipeline={report['pipeline_jaccard_mean']} "
          f"hit_rate={report['pipeline_cache_hit_rate']} "
          f"cold_start={report['cold_start_jaccard_mean']} "
          f"calls={report['pipeline_calls']}+{report['cold_start_calls']}",
          flush=True)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["run", "migrate", "repair", "score",
                                 "appearance", "boundary", "stability",
                                 "summary", "all"])
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    P5_OUT.mkdir(parents=True, exist_ok=True)
    if args.stage in ("run", "all"):
        rc = stage_run(scenes, workers=args.workers)
        if rc != 0:
            return rc
    if args.stage in ("migrate", "all"):
        stage_migrate(scenes)
    if args.stage in ("repair", "all"):
        stage_repair(scenes)
    if args.stage in ("score", "all") or args.stage == "repair":
        stage_score(scenes, "score_report.json")
    if args.stage in ("appearance", "all"):
        stage_appearance(scenes)
    if args.stage in ("boundary", "all"):
        stage_boundary(scenes)
    if args.stage in ("stability", "all"):
        stage_stability(scenes)
    if args.stage in ("summary", "all"):
        from tools.phase15.real_v11_eval import main as eval_main
        return eval_main([])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
