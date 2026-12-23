#!/usr/bin/env python3
"""Phase 8 P5: apply refinement (diagnostic trust audit + repair v2) to all P3 full runs.

    tools/run.sh python tools/phase8/run_p5_all.py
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

from tools.phase8.p5_refine import refine  # noqa: E402
from tools.phase8.paper_compare import SCENES  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p3-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p8/p5")
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--max-iterations", type=int, default=40)
    args = parser.parse_args(argv)
    scenes = args.scenes.split(",") if args.scenes else SCENES
    p3_root = Path(args.p3_root)
    out_root = Path(args.out_root)
    rc = 0
    for scene in scenes:
        src = p3_root / scene
        if not (src / "scene" / "scene.xml").exists():
            print(f"[p5] {scene}: missing P3 run, skipped", flush=True)
            rc = 1
            continue
        try:
            result = refine(src, out_root / scene,
                            max_iterations=args.max_iterations)
            print(f"[p5] {scene}: flagged={result['trust_audit']['n_flagged']} "
                  f"kept={result['trust_audit']['n_kept']} "
                  f"ppen {result['repair']['before']['ppen_percent']:.2f}"
                  f"->{result['repair']['after']['ppen_percent']:.2f} "
                  f"objects_left={len(result['repair']['after']['penetrating_objects'])} "
                  f"moves={len(result['repair']['moves'])}", flush=True)
        except Exception as exc:
            rc = 1
            print(f"[p5] {scene}: FAILED {type(exc).__name__}: {exc}",
                  flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
