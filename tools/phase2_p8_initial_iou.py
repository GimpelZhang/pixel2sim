#!/usr/bin/env python3
"""Initial (pre-fit) mean IoU of every selected benchmark program (CPU only)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.phase2_p8_check import initial_iou  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--out", default="runs/phase2/p8_initial_iou.json")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2"
    rows = [json.loads(line) for line in (root / "selection.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    results = []
    for row in rows:
        directory = root / row["object_id"]
        try:
            value = initial_iou(directory / "program.py",
                                directory / "cameras.json",
                                directory / "gt" / "mask", size=args.size)
            results.append({"object_id": row["object_id"], **value})
            print(f"{value['mean_iou']:.4f} {row['object_id']}", flush=True)
        except Exception as exc:  # noqa: BLE001 - report and continue
            results.append({"object_id": row["object_id"], "error": str(exc)})
            print(f"ERR {row['object_id']}: {exc}", flush=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
