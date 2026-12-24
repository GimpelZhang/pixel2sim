#!/usr/bin/env python3
"""Phase 11 P2: visual appearance closure (structure + object-part materials).

Base geometry: Phase 10 P2 clean appearance run with parametric room structure
(``runs_p10/p2``; 8/9 scenes with floor/walls/counters).  For each attribution
arm the scene is cloned and parametric per-geom materials / calibrated lighting
are fitted (``p2s.appearance.apply_materials.fit_scene``), then evaluated for
clean Scene DINOv3, synthetic-domain material ΔE / lighting boundary, fixed
denominator coverage and clean-render audit.

Arms (three-factor attribution):
  * ``baseline``       - incoming Phase 10 P2 run (no new fit);
  * ``full``           - structure + object parts + lighting;
  * ``structure_only`` - structure materials only;
  * ``object_only``    - object part materials only;
  * ``lighting_only``  - calibrated lighting only.

    tools/run.sh python tools/phase11/run_appearance_closure.py --stage all
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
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
ARM_FLAGS = {
    "baseline": None,
    "full": {"fit_structure": True, "fit_objects": True, "fit_lighting": True},
    "structure_only": {"fit_structure": True, "fit_objects": False, "fit_lighting": False},
    "object_only": {"fit_structure": False, "fit_objects": True, "fit_lighting": False},
    "lighting_only": {"fit_structure": False, "fit_objects": False, "fit_lighting": True},
}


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


def fit_arm(arm: str, *, src_root: Path, p2_root: Path, scene_root: Path,
            out_root: Path, scenes: list[str], fit_iterations: int,
            lab_iterations: int, lighting_iterations: int) -> None:
    from p2s.appearance.apply_materials import fit_scene
    from p2s.scene.placement_refine import copy_run_hardlink

    arm_root = out_root / arm
    flags = ARM_FLAGS[arm]
    for scene in scenes:
        out = arm_root / scene
        if flags is None:
            copy_run_hardlink(src_root / scene, out)
            print(f"[p2-fit] {arm} {scene}: baseline clone", flush=True)
            continue
        started = time.monotonic()
        params = fit_scene(
            src_root / scene, p2_root / scene / "runtime_input" / "cameras.json",
            scene_root / scene, out, **flags,
            fit_iterations=fit_iterations, lab_iterations=lab_iterations,
            lighting_iterations=lighting_iterations)
        print(f"[p2-fit] {arm} {scene}: {len(params['materials'])} geoms "
              f"iters={len(params['fitting_history'])} "
              f"wall={time.monotonic()-started:.0f}s", flush=True)


def eval_arm(arm: str, *, out_root: Path, p2_root: Path, gt_root: Path,
             scene_root: Path, scenes: list[str]) -> dict[str, Any]:
    from tools.phase10.room_structure_eval import evaluate as rs_evaluate
    from tools.phase8.sim2real_boundary_synth import evaluate_scene as boundary_eval

    arm_root = out_root / arm
    rs = rs_evaluate(arm_root, p2_root, gt_root, scene_root,
                     compute_dinov3=True)
    boundary_rows = []
    for scene in scenes:
        try:
            b = boundary_eval(scene, arm_root / scene, scene_root=scene_root,
                              p2_root=p2_root)
            boundary_rows.append({
                "scene_id": scene,
                "lighting": b.get("lighting"),
                "material": b.get("material"),
                "domain": b.get("domain"),
            })
            print(f"[p2-eval] {arm} {scene}: dino="
                  f"{next((r['scene_dinov3'] for r in rs['scenes'] if r['scene_id']==scene), None)} "
                  f"dE={(b.get('material') or {}).get('delta_e_median')} "
                  f"lighting={(b.get('lighting') or {}).get('passed')}", flush=True)
        except Exception as exc:
            boundary_rows.append({"scene_id": scene,
                                  "error": f"{type(exc).__name__}: {exc}"})
    dino = rs.get("scene_dinov3")
    de_vals = [((r.get("material") or {}).get("delta_e_median"))
               for r in boundary_rows
               if (r.get("material") or {}).get("delta_e_median") is not None]
    de_med = float(statistics.median(de_vals)) if de_vals else None
    lighting_vals = [((r.get("lighting") or {}).get("passed")) for r in boundary_rows]
    lighting_all = bool(lighting_vals) and all(bool(v) for v in lighting_vals)
    audit = rs.get("clean_render_audit") or {}
    summary = {
        "stage": f"phase11_p2_eval_{arm}",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "arm": arm,
        "run_root": str(arm_root),
        "flags": ARM_FLAGS[arm],
        "scene_dinov3": dino,
        "scene_dinov3_valid_scenes": rs.get("scene_dinov3_valid_scenes"),
        "material_delta_e_synth": de_med,
        "material_delta_e_median": de_med,
        "lighting_boundary_passed": lighting_all,
        "closed_coverage_fixed_denominator_percent": rs.get(
            "closed_coverage_fixed_denominator_percent"),
        "object_coverage_fixed_percent": rs.get("object_coverage_fixed_percent"),
        "structure_geometry_scenes": rs.get("structure_geometry_scenes"),
        "structure_area_ratio": rs.get("structure_area_ratio"),
        "clean_render_audit": audit,
        "room_structure_eval": rs,
        "boundary": boundary_rows,
    }
    _write(out_root / arm / "appearance_arm_eval.json", summary)
    print(f"[p2-eval] {arm}: dino={dino} dE={de_med} lighting={lighting_all} "
          f"cov={summary.get('closed_coverage_fixed_denominator_percent')}", flush=True)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="all", choices=["fit", "eval", "all"])
    parser.add_argument("--arms", default="baseline,full,structure_only,object_only,lighting_only")
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p10/p2")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p11/p2")
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--fit-iterations", type=int, default=6)
    parser.add_argument("--lab-iterations", type=int, default=2)
    parser.add_argument("--lighting-iterations", type=int, default=3)
    args = parser.parse_args(argv)
    src_root, p2_root, gt_root, scene_root, out_root = (
        Path(args.src_root), Path(args.p2_root), Path(args.gt_root),
        Path(args.scene_root), Path(args.out_root))
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    for arm in arms:
        if ARM_FLAGS.get(arm) is None and arm != "baseline":
            print(f"[p2] unknown arm {arm}, skip", flush=True)
            continue
        if args.stage in ("fit", "all"):
            fit_arm(arm, src_root=src_root, p2_root=p2_root,
                    scene_root=scene_root, out_root=out_root, scenes=scenes,
                    fit_iterations=args.fit_iterations,
                    lab_iterations=args.lab_iterations,
                    lighting_iterations=args.lighting_iterations)
        if args.stage in ("eval", "all"):
            eval_arm(arm, out_root=out_root, p2_root=p2_root,
                     gt_root=gt_root, scene_root=scene_root, scenes=scenes)
    if args.stage in ("eval", "all"):
        arm_summaries = {}
        for arm in arms:
            d = _read(out_root / arm / "appearance_arm_eval.json")
            if d:
                arm_summaries[arm] = {
                    "scene_dinov3": d.get("scene_dinov3"),
                    "material_delta_e_synth": d.get("material_delta_e_synth"),
                    "lighting_boundary_passed": d.get("lighting_boundary_passed"),
                    "closed_coverage_fixed_denominator_percent": d.get(
                        "closed_coverage_fixed_denominator_percent"),
                    "clean_render_audit": d.get("clean_render_audit"),
                }
        full = _read(out_root / "full" / "appearance_arm_eval.json")
        baseline = _read(out_root / "baseline" / "appearance_arm_eval.json")
        attribution = {
            "structure_materials": {
                "scene_dinov3": (arm_summaries.get("structure_only") or {}).get("scene_dinov3"),
                "material_delta_e_synth": (arm_summaries.get("structure_only") or {}).get(
                    "material_delta_e_synth"),
            },
            "object_parts": {
                "scene_dinov3": (arm_summaries.get("object_only") or {}).get("scene_dinov3"),
                "material_delta_e_synth": (arm_summaries.get("object_only") or {}).get(
                    "material_delta_e_synth"),
            },
            "lighting": {
                "scene_dinov3": (arm_summaries.get("lighting_only") or {}).get("scene_dinov3"),
                "material_delta_e_synth": (arm_summaries.get("lighting_only") or {}).get(
                    "material_delta_e_synth"),
                "lighting_boundary_passed": (arm_summaries.get("lighting_only") or {}).get(
                    "lighting_boundary_passed"),
            },
            "full_minus_baseline": {
                "scene_dinov3": ((full.get("scene_dinov3") or 0.0)
                                 - (baseline.get("scene_dinov3") or 0.0))
                if full and baseline else None,
            },
            "arms": arm_summaries,
        }
        closure = {
            "stage": "phase11_p2_appearance_closure",
            "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "run_root": str(out_root),
            "scene_dinov3": full.get("scene_dinov3"),
            "material_delta_e_synth": full.get("material_delta_e_synth"),
            "closed_coverage_fixed_denominator_percent": full.get(
                "closed_coverage_fixed_denominator_percent"),
            "structure_area_ratio": full.get("structure_area_ratio"),
            "clean_render_audit": full.get("clean_render_audit") or {},
            "attribution": attribution,
            "arms": arm_summaries,
        }
        _write(out_root / "appearance_closure_summary.json", closure)
        print(f"[p2] WROTE {out_root / 'appearance_closure_summary.json'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
