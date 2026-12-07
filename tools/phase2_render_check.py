#!/usr/bin/env python3
"""P3: overlay GT masks on the RGB renders for five benchmark objects."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

COLORS = [(230, 40, 40), (40, 200, 40), (60, 120, 255), (240, 180, 30),
          (200, 60, 220), (30, 210, 200)]


def overlay(rgb: np.ndarray, masks: list[np.ndarray]) -> np.ndarray:
    out = rgb.astype(float).copy()
    for index, mask in enumerate(masks):
        color = np.asarray(COLORS[index % len(COLORS)], dtype=float)
        out[mask] = 0.45 * out[mask] + 0.55 * color
    return np.clip(out, 0, 255).astype(np.uint8)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--docs", default="docs/phase2/render_check")
    parser.add_argument("--count", type=int, default=5)
    args = parser.parse_args()
    root = Path(args.root)
    docs = Path(args.docs)
    docs.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(line) for line in (root / "selection.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()][:args.count]
    for row in rows:
        directory = root / row["object_id"]
        views = sorted(p.stem for p in (directory / "gt" / "mask").glob("*.png"))
        if not views:
            continue
        view = "isometric" if "isometric" in views else views[0]
        rgb = np.asarray(Image.open(directory / "rgb" / f"{view}.png").convert("RGB"))
        masks = [np.asarray(Image.open(directory / "gt" / "mask" / f"{view}.png")
                            .convert("L")) > 127]
        parts_dir = directory / "gt" / "mask_parts"
        for link_dir in sorted(parts_dir.iterdir()):
            path = link_dir / f"{view}.png"
            if path.exists():
                masks.append(np.asarray(Image.open(path).convert("L")) > 127)
        out = docs / f"{row['object_id']}_{view}.png"
        Image.fromarray(overlay(rgb, masks)).save(out)
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
