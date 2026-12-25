#!/usr/bin/env python3
"""Phase 11 P4: real-photo domain closure v7 + planning stability (F4).

Stages (CP2 confirmed by p2s_design 2026-12-25):
  * ``run``        - YCB 5-scene tabletop pipeline (Phase 5 runner) with
                     Phase 11 planning stability (temperature=0 + deterministic
                     input-digest plan cache + duplicate/stacking merge) ->
                     ``runs_p11/p4_work/ycb_v7``;
  * ``layout``     - P3 migration: conservative global layout relaxation
                     (delta_scale 0.2, measurement+adjacency terms; no
                     structure terms on tabletop) applied post-run, then
                     penetration repair / scan / interaction / C5 rescored;
  * ``appearance`` - P2 migration: fit_materials_v2 + calibrated lighting
                     (``apply_materials.fit_scene`` fit_lighting only) ->
                     ``runs_p11/p4/appearance_v7``;
  * ``boundary``   - real-domain boundary four dimensions on appearance runs;
  * ``summary``    - F4 summary incl. dual-column planning stability (pipeline
                     Jaccard with cache = gate column; raw LLM two-call
                     Jaccard disclosed), HB contrast carried from Phase 10.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase11/real_photos_v7_run.py --stage all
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


def _run_phase5(run_root_parent: Path, run_id: str, scenes: list[str],
                scene_root: Path | None, workers: int,
                plan_cache: Path) -> int:
    import tools.phase5.run_real_photos as rp

    os.environ["P2S_PLAN_CACHE_DIR"] = str(plan_cache)
    argv = ["--out", str(run_root_parent), "--run-id", run_id,
            "--workers", str(workers), "--no-doc", "--scenes", ",".join(scenes)]
    if scene_root is not None:
        argv += ["--scene-root", str(scene_root)]
    t0 = time.monotonic()
    rc = rp.main(argv)
    print(f"[p4] phase5 real runner {run_id} rc={rc} wall={time.monotonic()-t0:.0f}s",
          flush=True)
    return rc


def _apply_layout(run_root: Path, scenes: list[str],
                  layout_out: Path) -> dict[str, Any]:
    from p2s.scene.layout_optimize import optimize_scene
    from p2s.agents.real_runner import score_scene_artifacts

    flags = {"measurement": 1.0, "adjacency": 0.35,
             "floor": 0.0, "counter": 0.0, "wall": 0.0}
    report: dict[str, Any] = {"stage": "phase11_p4_layout_migration",
                              "delta_scale": 0.2, "weights": flags,
                              "scenes": {}}
    for scene in scenes:
        run_dir = run_root / scene
        if not (run_dir / "scene" / "scene.xml").exists():
            report["scenes"][scene] = {"error": "missing scene.xml"}
            continue
        before = _read(run_dir / "real_summary.json")
        layout = optimize_scene(run_dir, structure_manifest=None,
                                weights=flags, delta_scale=0.2, apply=True)
        # archive pre-layout scene report, then rescore via the recovery scorer
        scene_report = run_dir / "scene" / "scene_report.json"
        if scene_report.exists():
            scene_report.replace(run_dir / "scene" / "scene_report.pre_layout.json")
        scene_input = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted") / scene
        truth_path = scene_input.parent / f"{scene}_gt" / "truth.json"
        after = score_scene_artifacts(scene, run_dir, scene_input, truth_path)
        model_calls = after.get("total_calls")
        if model_calls is None:
            model_calls = before.get("total_calls")
        after["total_calls"] = model_calls
        _write(run_dir / "real_summary.json", after)
        report["scenes"][scene] = {
            "delta_norms": layout.get("delta_norms"),
            "n_adjacency_pairs": len(layout.get("adjacency_pairs") or []),
            "before": {k: before.get(k) for k in (
                "ppen_percent", "max_penetration_m", "checked_pairs",
                "c5_ok", "interaction_ok")},
            "after": {k: after.get(k) for k in (
                "ppen_percent", "max_penetration_m", "checked_pairs",
                "c5_ok", "interaction_ok")},
        }
        print(f"[p4-layout] {scene}: before c5={before.get('c5_ok')} "
              f"ppen={before.get('ppen_percent')} -> after c5={after.get('c5_ok')} "
              f"ppen={after.get('ppen_percent')}", flush=True)
    # refresh aggregate work summary records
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
    _write(layout_out, report)
    return report


def _appearance(run_root: Path, adapted: Path, scenes: list[str],
                out_root: Path) -> None:
    from p2s.appearance.fit_materials_v2 import fit_run_v2
    from p2s.appearance.apply_materials import fit_scene

    raw_root = out_root.parent / f"{out_root.name}_raw_materials"
    for scene in scenes:
        src = run_root / scene
        if not (src / "scene" / "scene.xml").exists():
            print(f"[p4] appearance {scene}: missing run, skip", flush=True)
            continue
        cameras = adapted / scene / "cameras.json"
        started = time.monotonic()
        fit_run_v2(src, cameras, adapted / scene, raw_root / scene)
        params = fit_scene(raw_root / scene, cameras, adapted / scene,
                           out_root / scene, fit_structure=False,
                           fit_objects=False, fit_lighting=True,
                           lighting_iterations=3)
        print(f"[p4] appearance_v7 {scene}: materials="
              f"{len(params['materials'])} lighting_gain="
              f"{[h.get('gain') for h in params['fitting_history'] if h.get('phase')=='lighting']} "
              f"wall={round(time.monotonic()-started,1)}s", flush=True)


def _boundary(appearance_root: Path, out_path: Path, scenes: list[str]) -> dict:
    import tools.phase7.sim2real_boundary_eval as sbe

    try:
        sbe.main(["--ycb-run-root", str(appearance_root),
                  "--scenes", "ycbv:" + ",".join(scenes), "--out", str(out_path)])
    except SystemExit as exc:
        print(f"[p4] boundary eval exited {exc}", flush=True)
    return _read(out_path)


def _c5_summary(run_root: Path) -> dict[str, Any]:
    payload = _read(run_root / "real_photos_summary.json")
    records = payload.get("scenes") or []
    planned = sum(int(r.get("planned_count") or 0) for r in records if not r.get("error"))
    exported = sum(len(r.get("exported_objects") or []) for r in records if not r.get("error"))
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
                        choices=["run", "layout", "appearance", "boundary", "summary", "all"])
    parser.add_argument("--work-root", default="/mnt/E/pixel2sim/runs_p11/p4_work")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p11/p4")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--run-id", default="ycb_v7")
    parser.add_argument("--plan-cache", default="/mnt/E/pixel2sim/runs_p11/p4/plan_cache")
    parser.add_argument("--layout-out", default="/mnt/E/pixel2sim/runs_p11/p4/layout_migration.json")
    args = parser.parse_args(argv)
    work_root, out_root = Path(args.work_root), Path(args.out_root)
    run_root = work_root / args.run_id
    adapted_ycb = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted")
    appearance_root = out_root / "appearance_v7"
    boundary_path = out_root / "sim2real_boundary_v7.json"
    if args.stage in ("run", "all"):
        _run_phase5(work_root, args.run_id, YCB_SCENES, None, args.workers,
                    Path(args.plan_cache))
    if args.stage in ("layout", "all"):
        _apply_layout(run_root, YCB_SCENES, Path(args.layout_out))
    if args.stage in ("appearance", "all"):
        _appearance(run_root, adapted_ycb, YCB_SCENES, appearance_root)
    if args.stage in ("boundary", "all"):
        _boundary(appearance_root, boundary_path, YCB_SCENES)
    if args.stage in ("summary", "all"):
        ycb = _c5_summary(run_root)
        boundary = _read(boundary_path)
        dims = boundary.get("dimensions") or {}
        lighting = dims.get("lighting") or {}
        material = dims.get("material") or {}
        layout = _read(Path(args.layout_out))
        plan_stab = _read(out_root / "plan_stability.json")
        plan_raw = _read(out_root / "plan_stability_raw.json")
        raw_id_vals = [((v or {}).get("jaccard") or {}).get("ids_jaccard")
                       for v in (plan_raw.get("scenes") or {}).values()
                       if isinstance(v, dict)]
        raw_id_vals = [float(x) for x in raw_id_vals if x is not None]
        hb_v1 = _read(Path("/mnt/E/pixel2sim/runs_p10/p5/real_photos_summary.json")).get(
            "hb_contrast") or {}
        summary = {
            "stage": "phase11_p4_real_photos_v7",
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
            "layout_migration": {
                "applied": bool(layout),
                "path": args.layout_out if layout else None,
                "delta_scale": layout.get("delta_scale"),
                "weights": layout.get("weights"),
                "c5_flags": [((layout.get("scenes") or {}).get(s) or {}).get(
                    "after", {}).get("c5_ok") for s in YCB_SCENES],
            },
            "p1_migration": {
                "migrated": False,
                "reason": "CP2 2026-12-25: P1 precision refinement was flat/negative on synthetic eval; skipped to avoid risk",
            },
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
                "per_scene": {k: (v.get("jaccard") if isinstance(v, dict) else None)
                              for k, v in (plan_raw.get("scenes") or {}).items()},
                "disclosure": ("raw two-call LLM planning variability (temperature=0, "
                               "no cache) is disclosed; the F4② gate uses the "
                               "pipeline-level deterministic cache column"),
            },
            "plan_stability_pipeline": {
                "per_scene": {k: (v.get("jaccard") if isinstance(v, dict) else None)
                              for k, v in (plan_stab.get("scenes") or {}).items()},
                "ids_min": plan_stab.get("min_ids_jaccard"),
                "categories_min": plan_stab.get("min_categories_jaccard"),
                "cache_enabled": plan_stab.get("cache_enabled"),
            },
            "plan_stability_two_runs_recorded": bool(
                plan_stab.get("plan_stability_two_runs_recorded")),
            "planning_duplicate_or_stacking_new": int(
                plan_stab.get("duplicate_or_stacking_new_total") or 0),
            "model_calls": {
                "phase5_ycb": ycb.get("total_calls"),
                "plan_stability": plan_stab.get("model_calls"),
            },
        }
        _write(out_root / "real_photos_v7_summary.json", summary)
        print(f"[p4] summary WROTE {out_root / 'real_photos_v7_summary.json'}")
        print(json.dumps({k: summary[k] for k in (
            "ycb_c5_passed", "executability_percent", "material_delta_e_real",
            "lighting_boundary_passed", "plan_stability_jaccard",
            "plan_stability_two_runs_recorded",
            "planning_duplicate_or_stacking_new")}, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
