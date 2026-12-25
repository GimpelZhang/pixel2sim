#!/usr/bin/env python3
"""Phase 12 P5: re-assemble the F4 real-domain summary (evaluator entry).

Reads the existing runs produced by ``tools/phase12/real_v8_run.py``
(``runs_p12/p5_work/ycb_v8``, ``runs_p12/p5/appearance_v8``,
``sim2real_boundary_v8.json``, ``plan_stability*.json`,
``measure_migration.json``) and rewrites ``real_photos_v8_summary.json``
without re-running any stage or model call.

    python3 tools/phase12/real_v8_eval.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-root", default="/mnt/E/pixel2sim/runs_p12/p5_work")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p12/p5")
    parser.add_argument("--run-id", default="ycb_v8")
    args = parser.parse_args(argv)
    from tools.phase12.real_v8_run import main as run_main

    return run_main(["--stage", "summary", "--work-root", args.work_root,
                     "--out-root", args.out_root, "--run-id", args.run_id])


if __name__ == "__main__":
    raise SystemExit(main())
