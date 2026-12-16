"""SAM-HQ subprocess worker (Phase 5 P8, optional B4 refinement).

Runs in a fresh process (GPU memory released afterwards) and accepts the same
request schema as ``sam3_worker``: normalized ``box_prompt`` [cx, cy, w, h]
mapped to pixel xyxy; writes ``<out>/<view>/object.npy`` and part masks.

    python -m p2s.perception.samhq_worker --request request.json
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
    if "vit_l" in name:
        return "vit_l"
    return "vit_h"


def _to_xyxy(box: list[float] | None, width: int, height: int):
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    args = parser.parse_args()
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
        name = view["name"]
        image = Image.open(view["image"]).convert("RGB")
        width, height = image.size
        pixels = np.asarray(image)
        with torch.inference_mode():
            predictor.set_image(pixels)
        diagnostics[name] = {}

        def run(box_normalized: list[float] | None, key: str) -> np.ndarray | None:
            box = _to_xyxy(box_normalized, width, height)
            with torch.inference_mode():
                if box is not None:
                    masks, scores, _logits = predictor.predict(
                        point_coords=None, point_labels=None, box=box,
                        multimask_output=True)
                else:
                    # No box: use the full image as the box prompt.
                    full = np.array([0, 0, width - 1, height - 1], dtype=np.float32)
                    masks, scores, _logits = predictor.predict(
                        point_coords=None, point_labels=None, box=full,
                        multimask_output=True)
            scores_np = np.asarray(scores, dtype=float)
            best = int(np.argmax(scores_np))
            diagnostics[name][key] = {"method": "box", "score": float(scores_np[best])}
            return np.asarray(masks[best], dtype=bool)

        def save(mask: np.ndarray | None, path: Path) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            if mask is None:
                mask = np.zeros((height, width), dtype=bool)
            np.save(path, mask)

        save(run(view.get("box_prompt"), "object"), out / name / "object.npy")
        for link, box in (view.get("part_boxes") or {}).items():
            save(run(box, f"part:{link}"), out / name / "parts" / f"{link}.npy")
    (out / "result.json").write_text(
        json.dumps({"ok": True, "model_type": model_type,
                    "diagnostics": diagnostics}, indent=2) + "\n",
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
