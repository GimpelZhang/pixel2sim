#!/usr/bin/env python3
"""S4: SAM 3 text prompt -> object mask (timing, mask size)."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True,
                        help="facebook/sam3 image checkpoint (sam3.pt)")
    parser.add_argument("--image", required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    from sam3.model_builder import build_sam3_image_model
    from sam3.model.sam3_image_processor import Sam3Processor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    load_start = time.monotonic()
    model = build_sam3_image_model(checkpoint_path=args.checkpoint,
                                   load_from_HF=False, device=device,
                                   eval_mode=True, enable_segmentation=True,
                                   enable_inst_interactivity=False)
    # The released checkpoint mixes bf16 and fp32 weights; use one dtype.
    model = model.float()
    processor = Sam3Processor(model, device=device, confidence_threshold=0.5)
    load_s = time.monotonic() - load_start
    image = Image.open(args.image).convert("RGB")
    start = time.monotonic()
    # SAM 3's fused MLP emits bf16, matching the video predictor's autocast.
    with torch.autocast(device_type="cuda", dtype=torch.bfloat16,
                        enabled=device == "cuda"):
        state = processor.set_image(image)
        out = processor.set_text_prompt(prompt=args.prompt, state=state)
    elapsed = time.monotonic() - start
    masks, scores = out.get("masks"), out.get("scores")
    count = 0 if masks is None else len(masks)
    report = {"ok": count > 0, "load_seconds": round(load_s, 3),
              "infer_seconds": round(elapsed, 3), "masks": int(count)}
    if count:
        best = int(scores.detach().float().cpu().numpy().argmax())
        mask = masks[best][0].detach().cpu().numpy().astype(bool)
        report["best_score"] = float(scores[best])
        report["mask_pixels"] = int(mask.sum())
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            np.save(args.out, mask)
            report["mask_path"] = args.out
    print(json.dumps(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
