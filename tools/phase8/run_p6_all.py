#!/usr/bin/env python3
"""Phase 8 P6: deterministic appearance export + visual backdrop for all scenes.

Produces:
  * P6-independent runs: P3 full + P6 only  -> runs_p8/p6_independent/<scene>
  * P7 final runs:       P3 full + P5 + P6  -> runs_p8/p7/final/<scene>

For each scene the F6 guard re-runs the manifold3d penetration scan and the
legacy scene scan before/after the P6 additions and records equality (the
backdrop is visual-only, non-colliding, and excluded from link/object counts).

    tools/run.sh python tools/phase8/run_p6_all.py --mode all
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.add_visual_backdrop import add_backdrop  # noqa: E402
from tools.phase8.export_appearance import bake_run  # noqa: E402
from tools.phase8.paper_compare import SCENES  # noqa: E402


def _guard(xml_path: Path) -> dict:
    from p2s.metrics.ppen_paper import evaluate_scene
    from p2s.scene.scan import scene_scan

    paper = evaluate_scene(xml_path, state_mode="rest")
    legacy = scene_scan(xml_path)
    return {
        "ppen_percent": paper.get("ppen_percent"),
        "object_pair_percent": paper.get("object_pair_percent"),
        "penetrating_objects": paper.get("penetrating_objects_rest"),
        "legacy_ppen_percent": legacy.get("ppen_percent"),
        "legacy_penetrating_pairs": legacy.get("penetrating_pairs"),
    }


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def convert_scene(source_run: Path, out_run: Path, *, stage_dir: Path,
                  cameras: Path, scene_input: Path, depth_dir: Path,
                  rgb_dir: Path) -> dict:
    if out_run.exists():
        shutil.rmtree(out_run)
    stage = stage_dir / out_run.name
    if stage.exists():
        shutil.rmtree(stage)
    # 1) appearance materials/textures/lights.
    bake_run(source_run, cameras, scene_input, stage)
    # 2) visual backdrop + guard before/after.
    before = _guard(stage / "scene" / "scene.xml")
    manifest = add_backdrop(stage, out_run, cameras_path=cameras,
                            depth_dir=depth_dir, rgb_dir=rgb_dir)
    after = _guard(out_run / "scene" / "scene.xml")
    guard = {
        "source_run": str(source_run),
        "out_run": str(out_run),
        "stage": str(stage),
        "before": before,
        "after": after,
        "equal": before == after,
        "p6_backdrop_views": manifest["n_views"],
        "note": ("backdrop is visual-only non-colliding and excluded from "
                 "link/object counts; geometry/penetration unchanged"),
    }
    _write_json(out_run / "evaluation" / "p6_guard.json", guard)
    return guard


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", default="all",
                        choices=["independent", "final", "all"])
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--p3-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--p5-root", default="/mnt/E/pixel2sim/runs_p8/p5")
    parser.add_argument("--p6-root", default="/mnt/E/pixel2sim/runs_p8/p6_independent")
    parser.add_argument("--final-root", default="/mnt/E/pixel2sim/runs_p8/p7/final")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--stage-root", default="/mnt/E/pixel2sim/runs_p8/p6_stage")
    args = parser.parse_args(argv)
    scenes = args.scenes.split(",") if args.scenes else SCENES
    scene_root = Path(args.scene_root)
    p2_root = Path(args.p2_root)
    stage_root = Path(args.stage_root)
    rc = 0
    for scene in scenes:
        cameras = p2_root / scene / "runtime_input" / "cameras.json"
        depth_dir = p2_root / scene / "runtime_input" / "depth"
        rgb_dir = scene_root / scene / "rgb"
        if not cameras.exists():
            print(f"[p6] {scene}: missing cameras {cameras}", flush=True)
            rc = 1
            continue
        if args.mode in ("independent", "all"):
            src = Path(args.p3_root) / scene
            out = Path(args.p6_root) / scene
            if not (src / "scene" / "scene.xml").exists():
                print(f"[p6] {scene}: missing P3 run", flush=True)
                rc = 1
            else:
                guard = convert_scene(
                    src, out, stage_dir=stage_root / "independent",
                    cameras=cameras, scene_input=scene_root / scene,
                    depth_dir=depth_dir, rgb_dir=rgb_dir)
                print(f"[p6] independent {scene}: views={guard['p6_backdrop_views']} "
                      f"guard_equal={guard['equal']} ppen={guard['after']['ppen_percent']}",
                      flush=True)
        if args.mode in ("final", "all"):
            src = Path(args.p5_root) / scene
            out = Path(args.final_root) / scene
            if not (src / "scene" / "scene.xml").exists():
                print(f"[p6] {scene}: missing P5 run", flush=True)
                rc = 1
            else:
                guard = convert_scene(
                    src, out, stage_dir=stage_root / "final",
                    cameras=cameras, scene_input=scene_root / scene,
                    depth_dir=depth_dir, rgb_dir=rgb_dir)
                print(f"[p6] final {scene}: views={guard['p6_backdrop_views']} "
                      f"guard_equal={guard['equal']} ppen={guard['after']['ppen_percent']}",
                      flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
