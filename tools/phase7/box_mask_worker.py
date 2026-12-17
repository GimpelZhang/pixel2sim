#!/usr/bin/env python3
"""Phase 7 P1: box-prompted SAM-HQ mask worker for delivery-run evidence.

Loads the SAM-HQ model once, sets the image once per scene view and predicts
one mask per object from its projected measured box (normalised
``[cx, cy, w, h]``).  No language prompt is used, so the mask follows the
measured instance geometry instead of a generic category phrase.

Request JSON::

    {"checkpoint": "...", "device": "cuda", "out": "<dir>",
     "views": [{"name": "orbit00", "image": "<png>",
                "boxes": {"<object_id>": [cx, cy, w, h], ...}}, ...]}

Writes ``<out>/<view>/<object_id>.npy`` masks and ``<out>/result.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np


def _model_type(checkpoint: str) -> str:
    name = Path(checkpoint).name.lower()
    if "tiny" in name:
        return "vit_tiny"
    if "vit_b" in name or "_b." in name or "_b_" in name:
        return "vit_b"
    if "vit_l" in name or "_l." in name or "_l_" in name:
        return "vit_l"
    return "vit_h"


def _to_xyxy(box, width: int, height: int):
    if box is None:
        return None
    cx, cy, w, h = (float(v) for v in box)
    x0 = max(0.0, (cx - w / 2.0) * width)
    y0 = max(0.0, (cy - h / 2.0) * height)
    x1 = min(float(width), (cx + w / 2.0) * width)
    y1 = min(float(height), (cy + h / 2.0) * height)
    if x1 - x0 < 1.0 or y1 - y0 < 1.0:
        return None
    return np.array([x0, y0, x1, y1], dtype=np.float32)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    args = parser.parse_args(argv)
    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    out = Path(request["out"])
    out.mkdir(parents=True, exist_ok=True)
    import torch
    from PIL import Image
    from segment_anything_hq import SamPredictor, sam_model_registry

    device = request.get("device", "cuda" if torch.cuda.is_available() else "cpu")
    checkpoint = request["checkpoint"]
    model_type = request.get("model_type") or _model_type(checkpoint)
    model = sam_model_registry[model_type](checkpoint=checkpoint)
    model.to(device)
    model.eval()
    predictor = SamPredictor(model)
    diagnostics: dict[str, dict] = {}
    for view in request["views"]:
        name = str(view["name"])
        image = Image.open(view["image"]).convert("RGB")
        width, height = image.size
        pixels = np.asarray(image)
        with torch.inference_mode():
            predictor.set_image(pixels)
        diagnostics[name] = {}
        for object_id, box in (view.get("boxes") or {}).items():
            xyxy = _to_xyxy(box, width, height)
            if xyxy is None:
                diagnostics[name][str(object_id)] = {"ok": False,
                                                     "reason": "degenerate box"}
                continue
            with torch.inference_mode():
                masks, scores, _logits = predictor.predict(
                    point_coords=None, point_labels=None, box=xyxy,
                    multimask_output=True)
            scores_np = np.asarray(scores, dtype=float)
            best = int(np.argmax(scores_np))
            mask = np.asarray(masks[best], dtype=bool)
            target = out / name / f"{object_id}.npy"
            target.parent.mkdir(parents=True, exist_ok=True)
            np.save(target, mask)
            diagnostics[name][str(object_id)] = {
                "ok": True, "pixels": int(mask.sum()),
                "score": float(scores_np[best])}
    (out / "result.json").write_text(json.dumps({
        "ok": True, "model_type": model_type, "views": diagnostics,
    }, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
