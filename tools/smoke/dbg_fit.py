import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram
from p2s.optimizer.fit import _make_scene, _unit_initial
from p2s.optimizer.params import all_bounds

d = Path("/mnt/E/pixel2sim/benchmark_p2/dev/rigid_box")
cams = json.loads((d / "cameras.json").read_text())
print("resolution", cams["resolution"], "views", [v["name"] for v in cams["views"]])
from p2s.eval_benchmark.p2.cameras import project
v0=cams["views"][0]
print("K", v0["K"], "T", v0["T_world_to_cam"], "image_size", v0.get("image_size"))
center=torch.tensor([[0.0,0.0,0.06]])
print("project center", project(center.numpy(), v0))
for view in cams["views"]:
    gt = np.asarray(Image.open(d / "gt" / "mask" / f"{view['name']}.png").convert("L")) > 127
    print(view["name"], "gt", int(gt.sum()))
program = TwinProgram(d / "program.py")
bounds = all_bounds(program)
print("bounds", {k: (v.initial, v.lo, v.hi) for k, v in bounds.items()})
unit = _unit_initial(bounds).to("cuda")
pose = torch.full((5,), 0.5, device="cuda")
sc = _make_scene(program, bounds, unit, pose, device="cuda")
print("scene bbox", sc.bbox())
out = rasterize([sc], cams["views"], 512, device="cuda")
print("alpha sum", float(out.alpha.sum()), "max", float(out.alpha.max()))
print("depth min/max", float(out.depth.min()), float(out.depth.max()))
for i, view in enumerate(cams["views"]):
    gt = np.asarray(Image.open(d / "gt" / "mask" / f"{view['name']}.png").convert("L")) > 127
    pred = (out.alpha[0, i, :, :, 0] > 0.5).detach().cpu().numpy()
    # gt is 768, pred is 512; report normalized coverage
    print(view["name"], "pred px", int(pred.sum()), "gt normalized", float(gt.mean()))
