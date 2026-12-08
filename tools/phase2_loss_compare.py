#!/usr/bin/env python3
"""Compare the loss at truth and at the fitted state for B5 programs.

Reads the latest `runs/phase2/dev_gt/<program>/seed<N>.json`, evaluates the
three loss components at search and score resolution, and prints both states.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
import yaml

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram, run_program
from p2s.optimizer.fit import _make_scene, _unit_initial, _unit_tensor
from p2s.optimizer.loss import compute_losses
from p2s.optimizer.params import all_bounds, pose_to_unit
from p2s.optimizer.score import framed_iou
from p2s.optimizer.targets import load_targets, resize_targets


def evaluate(program, bounds, unit, pose, cameras, targets, resolution,
             config):
    scene = _make_scene(program, bounds, unit, pose)
    out = rasterize([scene], cameras, resolution, device="cuda")
    tb = resize_targets(targets, resolution, resolution, batch=1,
                        device="cuda")
    losses = compute_losses(out, tb, config)
    pred = [(out.alpha[0, i, :, :, 0] > 0.5).cpu().numpy()
            for i in range(len(cameras))]
    truth = [(tb["object_mask"][0, i] > 0.5).cpu().numpy()
             for i in range(len(cameras))]
    framed, mean = framed_iou(pred, truth)
    return ({k: float(v.mean().detach()) for k, v in losses.items()},
            framed, mean)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2/dev")
    parser.add_argument("--programs", nargs="*", required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--config", default="configs/optimizer.yaml")
    args = parser.parse_args()
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    root = Path(args.root)
    for name in args.programs:
        directory = root / name
        program = TwinProgram(directory / "program.py")
        spec = run_program(directory / "program.py", None)
        bounds = all_bounds(program, 0.25, 0.025)
        cameras = json.loads((directory / "cameras.json").read_text(
            encoding="utf-8"))["views"]
        targets = load_targets(directory, cameras,
                               [link.name for link in spec.links], "cpu")
        truth_unit = _unit_initial(bounds).to("cuda")
        truth_pose = torch.full((5,), 0.5, device="cuda")
        fit = json.loads((Path("runs/phase2/dev_gt") / name
                          / f"seed{args.seed}.json").read_text(encoding="utf-8"))
        fit_unit = _unit_tensor(bounds, fit["parameters"]).to("cuda")
        fit_pose = pose_to_unit(fit["pose"]["rpy"], fit["pose"]["xyz"]).to("cuda")
        for res in (256, 512):
            for label, unit, pose in (("truth", truth_unit, truth_pose),
                                      ("fit", fit_unit, fit_pose)):
                losses, framed, mean = evaluate(
                    program, bounds, unit, pose, cameras, targets, res, config)
                print(json.dumps({"program": name, "res": res, "state": label,
                                  "total": round(losses["total"], 4),
                                  "silhouette": round(losses["silhouette"], 4),
                                  "depth": round(losses["depth"], 4),
                                  "part": round(losses["part_boundary"], 4),
                                  "framed": round(framed, 4),
                                  "mean_iou": round(mean, 4)}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
