"""MoGe-3 worker: metric depth in a fresh process (P5).

    python -m p2s.perception.moge_worker --request request.json

Request::

    {"checkpoint": "/mnt/E/.../moge-3-vitl/model.pt", "device": "cuda",
     "out": "<dir>", "views": [{"name": "front", "image": "...png",
                                "fov_x_deg": 40.0}]}

Writes ``<out>/depth/<view>.npy`` (metres) and ``<out>/valid/<view>.npy``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    args = parser.parse_args()
    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    out = Path(request["out"])
    (out / "depth").mkdir(parents=True, exist_ok=True)
    (out / "valid").mkdir(parents=True, exist_ok=True)

    import cv2
    import torch
    from moge.model.v3 import MoGeModel

    device = request.get("device", "cuda" if torch.cuda.is_available() else "cpu")
    model = MoGeModel.from_pretrained(request["checkpoint"]).to(device).eval()
    diagnostics = {}
    for view in request["views"]:
        name = view["name"]
        bgr = cv2.imread(view["image"], cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(view["image"])
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        tensor = torch.tensor(rgb / 255.0, dtype=torch.float32,
                              device=device).permute(2, 0, 1)
        with torch.inference_mode():
            output = model.infer(tensor, fov_x=float(view["fov_x_deg"]),
                                 use_fp16=bool(request.get("fp16", True)))
        depth = output["depth"].detach().cpu().float().numpy().squeeze()
        valid = output["mask"].detach().cpu().numpy().squeeze().astype(bool) \
            if "mask" in output else np.ones_like(depth, dtype=bool)
        np.save(out / "depth" / f"{name}.npy", depth.astype(np.float32))
        np.save(out / "valid" / f"{name}.npy", valid)
        diagnostics[name] = {"shape": list(depth.shape),
                             "depth_min": float(depth.min()),
                             "depth_max": float(depth.max())}
    (out / "result.json").write_text(
        json.dumps({"ok": True, "diagnostics": diagnostics}, indent=2) + "\n",
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
