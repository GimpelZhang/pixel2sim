"""SAM 3 worker: run in a fresh process so its GPU memory is released (P5).

    python -m p2s.perception.sam3_worker --request request.json

Request::

    {"checkpoint": "/mnt/E/.../sam3.pt", "device": "cuda",
     "confidence": 0.5, "out": "<dir>/tmp_sam3",
     "views": [{"name": "front", "image": "rgb/front.png",
                "object_prompt": "Acoustic guitar",
                "part_prompts": {"body": "the body"},
                "box_prompt": [cx, cy, w, h] | null,
                "part_boxes": {"body": [cx, cy, w, h] | null}}]}

Writes ``<out>/<view>/object.npy``, ``<out>/<view>/parts/<link>.npy`` and
``result.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np


def _best_mask(state) -> tuple[np.ndarray | None, float]:
    masks = state.get("masks")
    scores = state.get("scores")
    if masks is None or len(masks) == 0:
        return None, 0.0
    scores_np = scores.detach().float().cpu().numpy().astype(float)
    best = int(scores_np.argmax())
    mask = masks[best][0].detach().cpu().numpy().astype(bool)
    return mask, float(scores_np[best])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    args = parser.parse_args()
    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    out = Path(request["out"])
    out.mkdir(parents=True, exist_ok=True)

    import torch
    from PIL import Image
    from sam3.model_builder import build_sam3_image_model
    from sam3.model.sam3_image_processor import Sam3Processor

    device = request.get("device", "cuda" if torch.cuda.is_available() else "cpu")
    model = build_sam3_image_model(
        checkpoint_path=request["checkpoint"], load_from_HF=False, device=device,
        eval_mode=True, enable_segmentation=True, enable_inst_interactivity=False)
    processor = Sam3Processor(model, device=device,
                              confidence_threshold=float(request.get("confidence", 0.5)))

    diagnostics = {}
    for view in request["views"]:
        name = view["name"]
        image = Image.open(view["image"]).convert("RGB")
        # SAM 3's fused MLP emits bf16, matching the video predictor's autocast.
        with torch.autocast(device_type="cuda", dtype=torch.bfloat16,
                            enabled=device == "cuda"):
            state = processor.set_image(image)
        diagnostics[name] = {}

        combined = bool(view.get("combined"))
        views_out = out / name

        def run(prompt: str | None, box: list[float] | None, key: str,
                text_path: Path | None = None) -> np.ndarray | None:
            processor.reset_all_prompts(state)
            if prompt:
                with torch.autocast(device_type="cuda", dtype=torch.bfloat16,
                                    enabled=device == "cuda"):
                    state_out = processor.set_text_prompt(prompt=prompt, state=state)
                mask, score = _best_mask(state_out)
                if text_path is not None:
                    # Keep the text-only result for the B4 text-vs-box report
                    # even when the box fallback wins (p2s_design).
                    text_path.parent.mkdir(parents=True, exist_ok=True)
                    np.save(text_path, mask if mask is not None
                            else np.zeros((image.height, image.width), dtype=bool))
                if mask is not None:
                    diagnostics[name][key] = {"method": "text", "score": score}
                    return mask
            if box is not None:
                with torch.autocast(device_type="cuda", dtype=torch.bfloat16,
                                    enabled=device == "cuda"):
                    state_out = processor.add_geometric_prompt(box=box, label=True,
                                                               state=state)
                mask, score = _best_mask(state_out)
                if mask is not None:
                    diagnostics[name][key] = {"method": "box", "score": score}
                    return mask
            if combined and prompt and box is not None:
                processor.reset_all_prompts(state)
                with torch.autocast(device_type="cuda", dtype=torch.bfloat16,
                                    enabled=device == "cuda"):
                    processor.set_text_prompt(prompt=prompt, state=state)
                    state_out = processor.add_geometric_prompt(
                        box=box, label=True, state=state)
                mask, score = _best_mask(state_out)
                if mask is not None:
                    diagnostics[name][key] = {"method": "text+box",
                                              "score": score}
                    return mask
            diagnostics[name][key] = {"method": None, "score": 0.0}
            return None

        def save(mask: np.ndarray | None, path: Path) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            if mask is None:
                mask = np.zeros((image.height, image.width), dtype=bool)
            np.save(path, mask)

        def save_combined(prompt: str | None, box: list[float] | None,
                          path: Path) -> None:
            if not (combined and prompt and box is not None):
                return
            processor.reset_all_prompts(state)
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16,
                                enabled=device == "cuda"):
                processor.set_text_prompt(prompt=prompt, state=state)
                state_out = processor.add_geometric_prompt(
                    box=box, label=True, state=state)
            mask, score = _best_mask(state_out)
            diagnostics[name]["object_combined"] = {
                "method": "text+box" if mask is not None else None,
                "score": score}
            save(mask, path)

        save(run(view.get("object_prompt"), view.get("box_prompt"), "object",
                 text_path=out / name / "object_text.npy"),
             out / name / "object.npy")
        save_combined(view.get("object_prompt"), view.get("box_prompt"),
                      out / name / "object_combined.npy")

        union_prompts = view.get("union_prompts") or []
        if union_prompts:
            processor.reset_all_prompts(state)
            union_masks = []
            for prompt in union_prompts:
                processor.reset_all_prompts(state)
                with torch.autocast(device_type="cuda", dtype=torch.bfloat16,
                                    enabled=device == "cuda"):
                    state_out = processor.set_text_prompt(prompt=prompt, state=state)
                mask, _score = _best_mask(state_out)
                if mask is not None:
                    union_masks.append(mask)
            if union_masks:
                union = np.logical_or.reduce(union_masks)
                diagnostics[name]["object_union"] = {
                    "prompts": list(union_prompts), "n_masks": len(union_masks)}
                save(union, out / name / "object_union.npy")
            else:
                save(None, out / name / "object_union.npy")
        for link, prompt in (view.get("part_prompts") or {}).items():
            box = (view.get("part_boxes") or {}).get(link)
            save(run(prompt, box, f"part:{link}",
                     text_path=out / name / "parts" / f"{link}_text.npy"),
                 out / name / "parts" / f"{link}.npy")

    (out / "result.json").write_text(
        json.dumps({"ok": True, "diagnostics": diagnostics}, indent=2) + "\n",
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
