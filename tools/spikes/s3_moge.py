#!/usr/bin/env python3
"""S3: MoGe-3 inference on one image (fields, timing, GPU memory)."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from moge.model.v3 import MoGeModel


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--fov-x", type=float, default=40.0)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = MoGeModel.from_pretrained(args.checkpoint).to(device).eval()
    bgr = cv2.imread(args.image, cv2.IMREAD_COLOR)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    tensor = torch.tensor(rgb / 255.0, dtype=torch.float32,
                          device=device).permute(2, 0, 1)
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    start = time.monotonic()
    with torch.inference_mode():
        out = model.infer(tensor, fov_x=args.fov_x, use_fp16=True)
    elapsed = time.monotonic() - start
    depth = out["depth"].detach().cpu().numpy().squeeze()
    report = {"ok": True, "seconds": round(elapsed, 3),
              "fields": sorted(out.keys()), "shape": list(depth.shape),
              "depth_min": float(depth.min()), "depth_max": float(depth.max()),
              "peak_memory_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1)
              if device == "cuda" else None}
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        np.save(args.out, depth.astype(np.float32))
        report["depth_path"] = args.out
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
