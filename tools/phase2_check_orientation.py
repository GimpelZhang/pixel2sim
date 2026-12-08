#!/usr/bin/env python3
"""Regression check: both render paths keep masks in the same orientation.

The benchmark (glTF) path must align the GT masks with the RGB render; the dev
(npz) path has no RGB, so its masks must align with the GT depth validity
region.  A vertical flip anywhere shows up as a centroid mismatch.

    tools/run.sh python tools/phase2_check_orientation.py
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

TOLERANCE_PX = 8.0


def _centroid(mask: np.ndarray) -> tuple[float, float]:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return float("nan"), float("nan")
    return float(xs.mean()), float(ys.mean())


def check_benchmark(directory: Path) -> list[dict]:
    """Benchmark masks must agree with the GT depth validity region.

    The RGB is not a reliable reference: the neutral material renders almost
    the same gray as the background (measured 2026-12-08).
    """
    rows = []
    for mask_path in sorted((directory / "gt" / "mask").glob("*.png")):
        view = mask_path.stem
        depth_path = directory / "gt" / "depth" / f"{view}.npy"
        if not depth_path.exists():
            continue
        mask = np.asarray(Image.open(mask_path).convert("L")) > 127
        depth = np.load(depth_path)
        valid = np.isfinite(depth) & (depth > 0)
        mx, my = _centroid(mask)
        dx, dy = _centroid(valid)
        rows.append({"object_id": directory.name, "view": view,
                     "kind": "benchmark",
                     "mask_centroid": [mx, my], "reference_centroid": [dx, dy],
                     "distance": float(np.hypot(mx - dx, my - dy))})
    return rows


def check_dev(directory: Path) -> list[dict]:
    rows = []
    for mask_path in sorted((directory / "gt" / "mask").glob("*.png")):
        view = mask_path.stem
        depth_path = directory / "gt" / "depth" / f"{view}.npy"
        if not depth_path.exists():
            continue
        mask = np.asarray(Image.open(mask_path).convert("L")) > 127
        depth = np.load(depth_path)
        valid = np.isfinite(depth) & (depth > 0)
        mx, my = _centroid(mask)
        dx, dy = _centroid(valid)
        rows.append({"object_id": directory.name, "view": view, "kind": "dev",
                     "mask_centroid": [mx, my], "reference_centroid": [dx, dy],
                     "distance": float(np.hypot(mx - dx, my - dy))})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--out", default="runs/phase2/orientation_check.json")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2"
    rows = []
    benchmark_dirs = [p for p in root.iterdir()
                      if p.is_dir() and (p / "program.py").exists()
                      and (p / "gt" / "mask").is_dir() and p.name != "dev"]
    for directory in benchmark_dirs:
        rows.extend(check_benchmark(directory))
    for directory in sorted((root / "dev").iterdir()):
        if (directory / "gt" / "mask").is_dir():
            rows.extend(check_dev(directory))
    bad = [row for row in rows if row["distance"] > TOLERANCE_PX]
    for row in rows:
        if row["distance"] > TOLERANCE_PX:
            print(json.dumps(row))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"tolerance_px": TOLERANCE_PX,
                               "views_checked": len(rows),
                               "mismatches": len(bad), "rows": rows},
                              indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"views_checked": len(rows), "mismatches": len(bad),
                      "out": str(out)}))
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
