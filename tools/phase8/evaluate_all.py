#!/usr/bin/env python3
"""Phase 8 P3/P5/P6/P7: evaluate runs with the paper metric stack (one process).

Modes (all data read from the Phase 8 run roots; outputs live under each run
directory's ``evaluation/``):

  p3-arms : four-arm metrics for every P3 scene (``arms_summary.json``)
  p5      : P5-independent metrics (P3 full + P5 refine only)
  p6      : P6-independent metrics (P3 full + appearance/backdrop only)
  final   : P7 final combined (P3 + P5 + P6) with state_mode=all for F6 ②

    tools/run.sh python tools/phase8/evaluate_all.py --mode p3-arms
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.gap_closure_eval import (  # noqa: E402
    evaluate_arms, evaluate_run)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True,
                        choices=["p3-arms", "p5", "p6", "final"])
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--p3-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--p5-root", default="/mnt/E/pixel2sim/runs_p8/p5")
    parser.add_argument("--p6-root", default="/mnt/E/pixel2sim/runs_p8/p6_independent")
    parser.add_argument("--final-root", default="/mnt/E/pixel2sim/runs_p8/p7/final")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    args = parser.parse_args(argv)
    from tools.phase8.paper_compare import SCENES

    scenes = args.scenes.split(",") if args.scenes else list(SCENES)
    p3 = Path(args.p3_root)
    p5 = Path(args.p5_root)
    p6 = Path(args.p6_root)
    final = Path(args.final_root)
    scene_root = Path(args.scene_root)
    p2_root = Path(args.p2_root)
    rc = 0
    for scene in scenes:
        scene_dir = scene_root / scene
        p2_dir = p2_root / scene
        gt_dir = scene_root / "_gt" / scene
        try:
            if args.mode == "p3-arms":
                full_run = p3 / scene
                if not (full_run / "scene" / "scene.xml").exists():
                    print(f"[eval] {scene}: missing P3 run", flush=True)
                    continue
                summary = evaluate_arms(
                    full_run, scene_id=scene, scene_dir=scene_dir,
                    p2_dir=p2_dir, gt_dir=gt_dir, state_mode="rest")
                print(f"[eval] p3-arms {scene}: "
                      f"full_obj={(summary['arms'].get('full') or {}).get('placement', {}).get('obj_at_25')} "
                      f"full_dino={(summary['arms'].get('full') or {}).get('scene_dinov3')} "
                      f"full_ppen={(summary['arms'].get('full') or {}).get('ppen_paper_percent')}",
                      flush=True)
            else:
                if args.mode == "p5":
                    run_dir, arm, state_mode = p5 / scene, "p5", "rest"
                elif args.mode == "p6":
                    run_dir, arm, state_mode = p6 / scene, "p6", "rest"
                else:
                    run_dir, arm, state_mode = final / scene, "final", "all"
                if not (run_dir / "scene" / "scene.xml").exists():
                    print(f"[eval] {scene}: missing {arm} run {run_dir}",
                          flush=True)
                    continue
                result = evaluate_run(
                    run_dir, scene_id=scene, scene_dir=scene_dir,
                    p2_dir=p2_dir, gt_dir=gt_dir, arm=arm,
                    state_mode=state_mode)
                print(f"[eval] {args.mode} {scene}: "
                      f"obj={result['placement'].get('obj_at_25')} "
                      f"ocd={result['placement'].get('ocd_cm')} "
                      f"ppen={((result.get('ppen_paper') or {}).get('ppen_percent'))} "
                      f"v1={((result.get('ppen_v1') or {}).get('ppen_v1_percent'))} "
                      f"closed={((result.get('closed') or {}).get('primary_percent'))} "
                      f"dino={((result.get('scene_dinov3') or {}).get('value'))} "
                      f"errors={result.get('errors')}", flush=True)
        except Exception as exc:
            rc = 1
            print(f"[eval] {args.mode} {scene}: FAILED "
                  f"{type(exc).__name__}: {exc}", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
