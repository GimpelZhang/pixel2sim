import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram
from p2s.optimizer.fit import _make_scene, _unit_initial
from p2s.optimizer.params import all_bounds

name = "laptop"
d = Path("/mnt/E/pixel2sim/benchmark_p2/dev") / name
cams = json.loads((d / "cameras.json").read_text())
program = TwinProgram(d / "program.py")
bounds = all_bounds(program)
unit = _unit_initial(bounds).to("cuda")
pose = torch.full((5,), 0.5, device="cuda")
scene = _make_scene(program, bounds, unit, pose, device="cuda")
print("bbox", scene.bbox())
for view in cams["views"]:
    out = rasterize([scene], [view], 768, device="cuda")
    pred = (out.alpha[0, 0, :, :, 0] > 0.5).detach().cpu().numpy()
    gt = np.asarray(Image.open(d / "gt" / "mask" / f"{view['name']}.png").convert("L")) > 127
    ys, xs = np.nonzero(pred)
    yg, xg = np.nonzero(gt)
    inter = np.logical_and(pred, gt).sum()
    union = np.logical_or(pred, gt).sum()
    iou = inter / union if union else 1.0
    print(view["name"], "pred", pred.sum(), "gt", gt.sum(), "iou", round(float(iou), 4),
          "pred_bbox", [xs.min(), ys.min(), xs.max(), ys.max()] if len(xs) else None,
          "gt_bbox", [xg.min(), yg.min(), xg.max(), yg.max()] if len(xg) else None)
