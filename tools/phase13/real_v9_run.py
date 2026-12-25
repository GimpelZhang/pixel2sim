#!/usr/bin/env python3
"""Phase 13 P3: real-domain combination v9 (YCB 5 scenes, F3).

Starts from the frozen Phase 12 v8 work run (``runs_p12/p5_work/ycb_v8``,
post-OBB terminal) and applies the P3 combination deterministically:

  * ``restore``    - undo the P12 OBB migration (`phase12_prior_obb_migration`
                     deltas in facts/fit) to recover the **pre-OBB** state;
  * ``gate``       - re-adopt OBB candidates through the frozen trust-gate
                     matrix (`p2s.scene.obb_gate`, domain ``real_ycb``) with a
                     100% candidate log; rejected candidates keep pre-OBB;
  * ``spacing``    - planning spacing / stacking taboo governance
                     (`p2s.agents.plan_spacing`) on the plan (idempotent on the
                     already-governed v8 plans; per-scene report);
  * ``collision``  - global collision-constrained pose solve
                     (`p2s.scene.collision_solve`) within trust intervals;
  * ``score``      - re-score each scene from scene.xml (fresh scan) through
                     `score_scene_artifacts` (C5 / P-Pen / interaction);
  * ``appearance`` - real-domain photometric calibration
                     (`p2s.appearance.real_photometric.calibrate_scene`);
  * ``boundary``   - four-dimension sim2real boundary on the appearance run;
  * ``stability``  - pipeline (cache replay) + cold-start (cache disabled)
                     planning evidence;
  * ``summary``    - delegates to ``tools/phase13/real_v9_eval.py``.

Zero model calls except the cold-start planning probe (bounded spare budget).

    tools/run.sh python tools/phase13/real_v9_run.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = ["000050", "000055", "000049", "000057", "000051"]
V8_WORK = Path("/mnt/E/pixel2sim/runs_p12/p5_work")
V8_OUT = Path("/mnt/E/pixel2sim/runs_p12/p5")
V9_WORK = Path("/mnt/E/pixel2sim/runs_p13/p3_work")
V9_OUT = Path("/mnt/E/pixel2sim/runs_p13/p3")
ADAPTED = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted")
RUN_ID = "ycb_v9"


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


def stage_restore(run_root: Path, scenes: list[str]) -> dict[str, Any]:
    from p2s.scene.assembly import integrate

    report: dict[str, Any] = {"stage": "phase13_p3_restore_pre_obb",
                              "scenes": {}}
    for scene in scenes:
        run_dir = run_root / scene
        n_reverted = 0
        for obj_dir in sorted(p for p in (run_dir / "objects").iterdir()
                              if p.is_dir()):
            facts_path = obj_dir / "facts.json"
            facts = _read(facts_path)
            rec = (facts.get("placement_refine") or {}).get(
                "phase12_prior_obb_migration")
            if not rec:
                continue
            delta = np.asarray(rec.get("delta") or [0, 0, 0], dtype=float)
            bbox = facts.get("bbox") or {}
            if bbox.get("min") is not None:
                lo = np.asarray(bbox["min"], dtype=float) - delta
                hi = np.asarray(bbox["max"], dtype=float) - delta
                facts["bbox"] = {"min": lo.tolist(), "max": hi.tolist(),
                                 "center": ((lo + hi) / 2.0).tolist(),
                                 "size": (hi - lo).tolist()}
            facts.setdefault("placement_refine", {})[
                "phase13_restore_pre_obb"] = {"reverted_delta": (-delta).tolist()}
            _write(facts_path, facts)
            fit_path = obj_dir / "fit.json"
            fit = _read(fit_path)
            pose = dict(fit.get("pose") or {"xyz": [0, 0, 0], "rpy": [0, 0, 0]})
            xyz = np.asarray(pose.get("xyz", [0, 0, 0]), dtype=float) - delta
            pose["xyz"] = xyz.tolist()
            fit["pose"] = pose
            fit.setdefault("placement_refine", {})[
                "phase13_restore_pre_obb"] = {"reverted_delta": (-delta).tolist()}
            _write(fit_path, fit)
            n_reverted += 1
        if n_reverted:
            integrate(run_dir)
        sr = run_dir / "scene" / "scene_report.json"
        if sr.exists():
            sr.replace(run_dir / "scene" / "scene_report.pre_v9.json")
        report["scenes"][scene] = {"objects_reverted": n_reverted}
        print(f"[v9-restore] {scene}: reverted {n_reverted} OBB migrations",
              flush=True)
    _write(V9_OUT / "restore_report.json", report)
    return report


def _evidence_union_box(obj_dir: Path) -> dict[str, Any] | None:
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
    return {"box": box, "n_cluster_views": int(cluster.get("n_views") or 0),
            "n_available_views": len(views),
            "center_dispersion_m": cluster.get("center_dispersion_m")}


def stage_gate(run_root: Path, scenes: list[str]) -> dict[str, Any]:
    from p2s.measurement.obb_fit import aabb_from_obb, fit_obb_from_evidence
    from p2s.measurement.prior_calibration import is_high_confidence
    from p2s.scene.assembly import integrate
    from p2s.scene.obb_gate import (build_gate_log, gate_summary,
                                    write_gate_log)
    from p2s.scene.placement_refine import _shift_facts_and_pose

    calibrated = _read(V8_OUT / "prior_calibration.json").get("priors") or {}
    logs = []
    report: dict[str, Any] = {"stage": "phase13_p3_obb_gate",
                              "scenes": {}}
    for scene in scenes:
        run_dir = run_root / scene
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        objects_out = []
        adopted = 0
        for obj_dir in sorted(p for p in (run_dir / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            facts = _read(obj_dir / "facts.json")
            box = facts.get("bbox") or {}
            if box.get("center") is None:
                continue
            conf = facts.get("confidence") or {}
            high_conf = is_high_confidence(conf, min_views=2)
            cat = ((plan_map.get(oid) or {}).get("category")
                   or facts.get("category") or "")
            obb = fit_obb_from_evidence(obj_dir, category=cat or None,
                                        priors=calibrated, constrain=high_conf)
            candidates = []
            applied_record = None
            if obb:
                ub = _evidence_union_box(obj_dir)
                n_views = int(obb.get("n_views") or 0)
                n_avail = int((ub or {}).get("n_available_views") or n_views)
                view_fraction = (float(n_views) / float(n_avail)
                                 if n_avail > 0 else 0.0)
                delta = (np.asarray(obb["aabb_center"], dtype=float)
                         - np.asarray(box["center"], dtype=float))
                shift = float(np.linalg.norm(delta))
                candidates.append({
                    "candidate": "accept",
                    "replacement": "obb_box_fit",
                    "n_views": n_views,
                    "view_fraction": view_fraction,
                    "center_shift_m": shift,
                    "center_dispersion_m": float(
                        (ub or {}).get("center_dispersion_m")
                        or obb.get("center_dispersion_m") or 0.0),
                    "obb_size": obb.get("size"),
                    "facts_size": box.get("size"),
                    "delta": delta.tolist(),
                    "obb": obb,
                })
            else:
                candidates.append({
                    "candidate": "not_applicable",
                    "replacement": "obb_box_fit",
                    "n_views": 0,
                })
            objects_out.append({"object_id": oid, "candidates": candidates,
                                "_obb": obb, "_delta": (
                                    candidates[0].get("delta")
                                    if candidates else None)})
        log = build_gate_log(scene, "real_ycb", [
            {"object_id": o["object_id"],
             "candidates": [{k: v for k, v in c.items()
                             if k not in ("delta", "obb")}
                            for c in o["candidates"]]}
            for o in objects_out])
        # map accepted decisions back to the candidate geometry
        for obj, logged in zip(objects_out, log["objects"]):
            for cand, dec in zip(obj["candidates"], logged["candidates"]):
                if dec["decision"] == "accept" and obj.get("_obb") and \
                        obj.get("_delta") is not None:
                    oid = obj["object_id"]
                    obj_dir = run_dir / "objects" / oid
                    delta = np.asarray(obj["_delta"], dtype=float)
                    new_bbox = aabb_from_obb(obj["_obb"])
                    _shift_facts_and_pose(
                        obj_dir, new_bbox=new_bbox, delta=delta,
                        method="phase13_obb_gate_adopt",
                        extra={"n_views": cand.get("n_views"),
                               "view_fraction": cand.get("view_fraction"),
                               "center_shift_m": cand.get("center_shift_m")})
                    applied_record = {"object_id": oid, **dec}
                    adopted += 1
        if adopted:
            integrate(run_dir)
        write_gate_log(run_dir, log)
        logs.append(log)
        report["scenes"][scene] = {
            "n_candidates": log["summary"]["n_candidates"],
            "n_accepted": log["summary"]["n_accepted"],
            "n_rejected": log["summary"]["n_rejected"],
            "log_coverage_fraction": log["summary"]["log_coverage_fraction"],
        }
        print(f"[v9-gate] {scene}: candidates={log['summary']['n_candidates']} "
              f"accepted={log['summary']['n_accepted']}", flush=True)
    summary = gate_summary(logs)
    report["gate_summary"] = summary
    _write(V9_OUT / "obb_gate_summary.json", report)
    return report


def stage_spacing(run_root: Path, scenes: list[str]) -> dict[str, Any]:
    from p2s.agents.plan_spacing import enforce_plan_spacing

    report: dict[str, Any] = {"stage": "phase13_p3_plan_spacing", "scenes": {}}
    for scene in scenes:
        plan_path = run_root / scene / "scene" / "plan.json"
        plan = _read(plan_path)
        clean, rep = enforce_plan_spacing(plan)
        _write(plan_path, clean)
        _write(run_root / scene / "scene" / "plan_spacing_report.json", rep)
        report["scenes"][scene] = rep
        print(f"[v9-spacing] {scene}: input={rep['n_input']} kept={rep['n_kept']} "
              f"merged={rep['n_merged']} residual_dup={rep['duplicate_or_stacking_new']}",
              flush=True)
    report["duplicate_or_stacking_new_total"] = int(sum(
        v.get("duplicate_or_stacking_new") or 0 for v in report["scenes"].values()))
    _write(V9_OUT / "plan_spacing_summary.json", report)
    return report


def stage_collision(run_root: Path, scenes: list[str]) -> dict[str, Any]:
    from p2s.scene.collision_solve import solve_scene

    report: dict[str, Any] = {"stage": "phase13_p3_collision_solve",
                              "scenes": {}}
    for scene in scenes:
        run_dir = run_root / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing scene"}
            continue
        res = solve_scene(run_dir, apply=True)
        report["scenes"][scene] = {
            "before": res.get("before"), "after": res.get("after"),
            "yaw_changes_deg": res.get("yaw_changes_deg"),
            "translations_m": res.get("translations_m"),
        }
        before = res.get("before") or {}
        after = res.get("after") or {}
        print(f"[v9-collision] {scene}: pairs {before.get('n_pairs')} -> "
              f"{after.get('n_pairs')} score {before.get('score')} -> "
              f"{after.get('score')}", flush=True)
    _write(V9_OUT / "collision_solve_summary.json", report)
    return report


def stage_score(run_root: Path, scenes: list[str],
                out_name: str = "score_report.json") -> dict[str, Any]:
    from p2s.agents.real_runner import score_scene_artifacts

    report: dict[str, Any] = {"stage": "phase13_p3_score",
                              "output": out_name, "scenes": {}}
    for scene in scenes:
        run_dir = run_root / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing scene.xml"}
            continue
        before = _read(run_dir / "real_summary.json")
        sr = run_dir / "scene" / "scene_report.json"
        if sr.exists():
            archive = run_dir / "scene" / f"scene_report.before_{out_name.replace('.json', '')}.json"
            if not archive.exists():
                sr.replace(archive)
        scene_input = ADAPTED / scene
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
        print(f"[v9-score] {scene}: ppen {before.get('ppen_percent')} -> "
              f"{after.get('ppen_percent')} maxpen "
              f"{after.get('max_penetration_m')} c5 {before.get('c5_ok')} -> "
              f"{after.get('c5_ok')}", flush=True)
    _write(V9_OUT / out_name, report)
    return report


def stage_appearance(run_root: Path, scenes: list[str]) -> dict[str, Any]:
    from p2s.appearance.real_photometric import calibrate_scene

    library = _read(Path("/mnt/E/pixel2sim/runs_p13/p2/texture_prior_library.json"))
    raw_root = V9_OUT / "appearance_v9_raw_materials"
    out_root = V9_OUT / "appearance_v9"
    report: dict[str, Any] = {"stage": "phase13_p3_appearance", "scenes": {}}
    for scene in scenes:
        src = run_root / scene
        if not (src / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing run"}
            continue
        cameras = ADAPTED / scene / "cameras.json"
        scene_dir = ADAPTED / scene
        try:
            res = calibrate_scene(src, cameras, scene_dir,
                                  raw_root / scene, out_root / scene,
                                  prior_library=library or None,
                                  prior_weight=0.0,
                                  lighting_iterations=6)
        except Exception as exc:
            report["scenes"][scene] = {"error": f"{type(exc).__name__}: {exc}"}
            print(f"[v9-appearance] {scene}: ERROR {exc}", flush=True)
            continue
        report["scenes"][scene] = res
        print(f"[v9-appearance] {scene}: materials={res.get('n_materials')} "
              f"lighting_gains={res.get('lighting_gains')}", flush=True)
    _write(V9_OUT / "appearance_v9_report.json", report)
    return report


def stage_boundary(scenes: list[str]) -> dict[str, Any]:
    import tools.phase7.sim2real_boundary_eval as sbe

    out_path = V9_OUT / "sim2real_boundary_v9.json"
    try:
        sbe.main(["--ycb-run-root", str(V9_OUT / "appearance_v9"),
                  "--scenes", "ycbv:" + ",".join(scenes),
                  "--out", str(out_path)])
    except SystemExit as exc:
        print(f"[v9-boundary] eval exited {exc}", flush=True)
    return _read(out_path)


def stage_stability(scenes: list[str]) -> dict[str, Any]:
    import tools.phase11.plan_stability as ps

    cache_dir = V9_OUT / "plan_cache"
    src_cache = V8_OUT / "plan_cache"
    if src_cache.is_dir() and not cache_dir.exists():
        shutil.copytree(src_cache, cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"stage": "phase13_p3_stability"}

    # pipeline column (cache replay; zero model calls when cache is warm)
    ps.main(["--scenes", ",".join(scenes),
             "--out", str(V9_OUT / "plan_stability.json"),
             "--out-name", "plan_stability.json",
             "--cache-dir", str(cache_dir)])
    pipeline = _read(V9_OUT / "plan_stability.json")
    hits = [bool((((v or {}).get("cache") or {}).get("a_hit"))
                 and (((v or {}).get("cache") or {}).get("b_hit")))
            for v in (pipeline.get("scenes") or {}).values() if isinstance(v, dict)]
    report["pipeline_cache_hit_rate"] = (sum(hits) / len(hits)) if hits else None
    report["pipeline_jaccard_mean"] = _mean_jaccard(pipeline)
    report["pipeline_calls"] = _sum_calls(pipeline)

    # cold-start column (cache disabled, fresh LLM calls; bounded spare budget)
    cold_path = V9_OUT / "plan_stability_cold_start.json"
    try:
        ps.main(["--scenes", ",".join(scenes),
                 "--out", str(cold_path),
                 "--out-name", "plan_stability_cold_start.json",
                 "--no-cache"])
    except SystemExit as exc:
        print(f"[v9-stability] cold-start exited {exc}", flush=True)
    cold = _read(cold_path)
    report["cold_start_jaccard_mean"] = _mean_jaccard(cold)
    report["cold_start_calls"] = _sum_calls(cold) or int(cold.get("model_calls") or 0)
    report["cold_start_scenes"] = {
        k: ((v or {}).get("jaccard") or {}) for k, v in
        (cold.get("scenes") or {}).items() if isinstance(v, dict)}
    _write(V9_OUT / "stability_report.json", report)
    print(f"[v9-stability] pipeline={report['pipeline_jaccard_mean']} "
          f"hit_rate={report['pipeline_cache_hit_rate']} "
          f"cold_start={report['cold_start_jaccard_mean']} "
          f"calls={report['pipeline_calls']}+{report['cold_start_calls']}",
          flush=True)
    return report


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all",
                        choices=["restore", "gate", "spacing", "collision",
                                 "score", "appearance", "boundary",
                                 "stability", "summary", "all"])
    parser.add_argument("--scenes", default=",".join(SCENES))
    args = parser.parse_args(argv)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    run_root = V9_WORK / RUN_ID
    V9_OUT.mkdir(parents=True, exist_ok=True)
    if args.stage in ("restore", "all"):
        for scene in scenes:
            _copy_run(V8_WORK / "ycb_v8" / scene, run_root / scene)
        stage_restore(run_root, scenes)
        stage_score(run_root, scenes, "pre_obb_score.json")
    if args.stage in ("gate", "all"):
        stage_gate(run_root, scenes)
        stage_score(run_root, scenes, "gate_score.json")
    if args.stage in ("spacing", "all"):
        stage_spacing(run_root, scenes)
    if args.stage in ("collision", "all"):
        stage_collision(run_root, scenes)
    if args.stage in ("score", "all") or args.stage == "collision":
        stage_score(run_root, scenes, "score_report.json")
    if args.stage in ("appearance", "all"):
        stage_appearance(run_root, scenes)
    if args.stage in ("boundary", "all"):
        stage_boundary(scenes)
    if args.stage in ("stability", "all"):
        stage_stability(scenes)
    if args.stage in ("summary", "all"):
        from tools.phase13.real_v9_eval import main as eval_main
        return eval_main([])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
