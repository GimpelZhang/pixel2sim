#!/usr/bin/env python3
"""Compare final / text-only / text+box masks against the GT in one evidence dir."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def _load(path: Path) -> np.ndarray | None:
    if not path.exists():
        return None
    return np.load(path).astype(bool)


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    union = np.logical_or(a, b).sum()
    return 1.0 if union == 0 else float(np.logical_and(a, b).sum()) / float(union)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim")
    parser.add_argument("--evidence-root", required=True)
    parser.add_argument("--subdir", default="",
                        help="e.g. 'evidence' for the official evidence layout")
    parser.add_argument("--objects", nargs="*", required=True)
    parser.add_argument("--out", default="runs/phase2/b4_variants.json")
    args = parser.parse_args()
    root = Path(args.root) / "benchmark_p2"
    rows = []
    for object_id in args.objects:
        gt_dir = root / object_id / "gt" / "mask"
        ev = Path(args.evidence_root) / object_id
        if args.subdir:
            ev = ev / args.subdir
        values = {"final": [], "text": [], "combined": [], "union": []}
        for path in sorted(gt_dir.glob("*.png")):
            view = path.stem
            target = np.asarray(Image.open(path).convert("L")) > 127
            for key, sub in (("final", "mask"), ("text", "mask_text"),
                             ("combined", "mask_combined"),
                             ("union", "mask_union")):
                mask = _load(ev / sub / f"{view}.npy")
                if mask is not None:
                    values[key].append(_iou(mask, target))
        row = {"object": object_id}
        for key, vals in values.items():
            row[key] = round(float(np.mean(vals)), 4) if vals else None
        rows.append(row)
        print(json.dumps(row), flush=True)
    out = Path(args.out)
    out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
