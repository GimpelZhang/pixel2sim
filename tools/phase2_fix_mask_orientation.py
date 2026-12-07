#!/usr/bin/env python3
"""Flip existing GT mask PNGs to the top-down orientation (one-off repair).

`render_entry._save_mask` previously wrote the bottom-up EXR index without a
flip, so every generated GT mask was vertically mirrored.  Depth was already
saved top-down, which is why depth checks passed while silhouette checks did
not.  This flips `gt/mask` and `gt/mask_parts` in place for the benchmark and
dev directories.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def flip(path: Path) -> None:
    image = Image.open(path).convert("L")
    flipped = np.flipud(np.asarray(image))
    Image.fromarray(flipped.astype(np.uint8)).save(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    args = parser.parse_args()
    root = Path(args.root)
    count = 0
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        gt = directory / "gt"
        if not gt.is_dir():
            continue
        for path in list((gt / "mask").glob("*.png")) + list(
                (gt / "mask_parts").glob("*/*.png")):
            flip(path)
            count += 1
    dev = root / "dev"
    if dev.is_dir():
        for directory in sorted(p for p in dev.iterdir() if p.is_dir()):
            gt = directory / "gt"
            if not gt.is_dir():
                continue
            for path in list((gt / "mask").glob("*.png")) + list(
                    (gt / "mask_parts").glob("*/*.png")):
                flip(path)
                count += 1
    print(f"flipped {count} mask images under {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
