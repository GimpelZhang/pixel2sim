#!/usr/bin/env python3
"""P3 step 4: render the benchmark objects and the dev programs.

Run inside the Phase 2 container:

    tools/run.sh python tools/phase2_render_all.py --set all
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from p2s.eval_benchmark.p2.render import render_benchmark, render_dev


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", choices=["benchmark", "dev", "all"], default="all")
    parser.add_argument("--selection", default=None)
    parser.add_argument("--dataset-root", default=None)
    parser.add_argument("--out-root", default=None)
    parser.add_argument("--samples", type=int, default=32)
    parser.add_argument("--timeout", type=float, default=1800.0)
    args = parser.parse_args()

    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    selection = Path(args.selection) if args.selection else data_root / "benchmark_p2/selection.jsonl"
    dataset = Path(args.dataset_root) if args.dataset_root else data_root / "datasets/NeoWorld-10K/objects"
    out_root = Path(args.out_root) if args.out_root else data_root / "benchmark_p2"

    if args.set in ("benchmark", "all"):
        rows = [json.loads(line) for line in selection.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        for row in rows:
            source = dataset / row["object_id"]
            out = out_root / row["object_id"]
            print(f"[render] {row['object_id']}", flush=True)
            result = render_benchmark(source, out, samples=args.samples,
                                      timeout=args.timeout)
            print(f"[render] done {result['object_id']}", flush=True)

    if args.set in ("dev", "all"):
        dev_root = data_root / "tests/fixtures/positive"
        if not dev_root.exists():
            dev_root = Path("tests/fixtures/positive")
        for source in sorted(dev_root.iterdir()):
            if not (source / "program.py").exists():
                continue
            out = out_root / "dev" / source.name
            print(f"[render] dev {source.name}", flush=True)
            result = render_dev(source / "program.py", out, timeout=args.timeout)
            print(f"[render] done {result['object_id']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
