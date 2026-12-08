#!/usr/bin/env python3
"""P5 step 6: run `perceive` over every selected benchmark object."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from p2s.perception.pipeline import PerceptionError, perceive


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--confidence", type=float, default=0.5)
    parser.add_argument("--box-margin", type=float, default=1.0)
    parser.add_argument("--combined", action="store_true",
                        help="also save the text+box combined mask")
    parser.add_argument("--union", action="store_true",
                        help="also save the category+family+subfamily union mask")
    parser.add_argument("--out", default=None,
                        help="write evidence under this base dir instead of "
                             "the object's evidence/")
    parser.add_argument("--objects", nargs="*",
                        help="only these object ids (default: all selected)")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2"
    rows = [json.loads(line) for line in (root / "selection.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    if args.objects:
        wanted = set(args.objects)
        rows = [row for row in rows if row["object_id"] in wanted]
    failures = []
    for row in rows:
        directory = root / row["object_id"]
        print(f"[perceive] {row['object_id']}", flush=True)
        try:
            out_dir = (Path(args.out) / row["object_id"]
                       if args.out else None)
            result = perceive(directory, out_dir=out_dir, device=args.device,
                              confidence=args.confidence,
                              box_margin=args.box_margin,
                              combined=args.combined,
                              union_prompts=args.union)
            print(json.dumps({"object": row["object_id"],
                              "scales": result["scales"],
                              "missing": result["missing_part_masks"]}),
                  flush=True)
        except (PerceptionError, FileNotFoundError) as exc:
            failures.append(row["object_id"])
            print(f"[perceive] FAILED {row['object_id']}: {exc}", flush=True)
    print(f"[perceive] failures: {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
