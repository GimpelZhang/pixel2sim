#!/usr/bin/env python3
"""Diagnose why dev-set constants are not recovered.

1. Loss at the correct parameters vs the fitted parameters (same evidence and
   score resolution), with every loss component.
2. Refit with 5x gradient steps and a 300 s budget.

Writes runs/phase2/fit_diagnostics.json.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import numpy as np
import torch
import yaml

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram, run_program
from p2s.eval_benchmark.p2.perturb import perturb
from p2s.optimizer.fit import (
    _make_scene,
    _unit_initial,
    _unit_tensor,
    fit_program,
)
from p2s.optimizer.loss import compute_losses
from p2s.optimizer.params import all_bounds, pose_to_unit
from p2s.optimizer.score import framed_iou
from p2s.optimizer.targets import load_targets, resize_targets


def evaluate_state(program, bounds, unit, pose, cameras, targets, resolution,
                   config, device="cuda"):
    scene = _make_scene(program, bounds, unit, pose, device=device)
    out = rasterize([scene], cameras, resolution, device=device)
    target_batch = resize_targets(targets, resolution, resolution, batch=1,
                                  device=device)
    losses = compute_losses(out, target_batch, config)
    pred = [(out.alpha[0, i, :, :, 0] > 0.5).detach().cpu().numpy()
            for i in range(len(cameras))]
    truth = [(target_batch["object_mask"][0, i] > 0.5).cpu().numpy()
             for i in range(len(cameras))]
    framed, mean = framed_iou(pred, truth)
    return {"losses": {k: float(v.mean().detach()) for k, v in losses.items()},
            "framed_iou": framed, "mean_iou": mean}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2/dev")
    parser.add_argument("--programs", nargs="*", default=[
        "bottle_cylinder", "bowl_revolve", "clasped_lid_box",
        "double_door_cabinet", "drawer_cabinet"])
    parser.add_argument("--resolution", type=int, default=512)
    parser.add_argument("--config", default="configs/optimizer.yaml")
    parser.add_argument("--out", default="runs/phase2/fit_diagnostics.json")
    args = parser.parse_args()
    root = Path(args.root)
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    results = {"programs": []}
    for name in args.programs:
        directory = root / name
        program = TwinProgram(directory / "program.py")
        spec = run_program(directory / "program.py", None)
        bounds = all_bounds(program)
        cameras = json.loads((directory / "cameras.json").read_text(
            encoding="utf-8"))["views"]
        targets = load_targets(directory, cameras,
                               [link.name for link in spec.links], "cpu")
        correct_unit = _unit_initial(bounds).to("cuda")
        correct_pose = torch.full((5,), 0.5, device="cuda")
        correct = evaluate_state(program, bounds, correct_unit, correct_pose,
                                 cameras, targets, args.resolution, config)
        fit_path = Path("runs/phase2/dev_gt") / name / "seed0.json"
        fit = json.loads(fit_path.read_text(encoding="utf-8"))
        fitted_unit = _unit_tensor(bounds, fit["parameters"]).to("cuda")
        fitted_pose = pose_to_unit(fit["pose"]["rpy"], fit["pose"]["xyz"]).to("cuda")
        fitted = evaluate_state(program, bounds, fitted_unit, fitted_pose,
                                cameras, targets, args.resolution, config)
        entry = {"program": name, "correct": correct, "fitted": fitted,
                 "fit_parameters": fit["parameters"]}
        print(json.dumps({"program": name,
                          "correct_loss": correct["losses"]["total"],
                          "fitted_loss": fitted["losses"]["total"],
                          "correct_iou": correct["mean_iou"],
                          "fitted_iou": fitted["mean_iou"]}), flush=True)

        relaxed = json.loads(json.dumps(config))
        relaxed["gradient"]["steps"] = int(config["gradient"]["steps"]) * 5
        relaxed_path = Path("runs/phase2/optimizer_relaxed.yaml")
        relaxed_path.write_text(yaml.safe_dump(relaxed), encoding="utf-8")
        perturbed = perturb(directory / "program.py", 0)
        out_path = Path("runs/phase2/diagnostics") / name / "relaxed.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        relaxed_result = fit_program(
            directory / "program.py", directory, out_path, max_seconds=300.0,
            seed=0, config_path=relaxed_path, device="cuda",
            cameras_path=directory / "cameras.json",
            initial_values=perturbed["parameters"],
            initial_pose=perturbed["pose"])
        recovered = {}
        for param, meta in spec.params.items():
            truth = float(meta["value"])
            got = float(relaxed_result["parameters"][param])
            recovered[param] = {"truth": truth, "fit": got,
                                "relative_error": abs(got - truth)
                                / max(abs(truth), 1e-9)}
        entry["relaxed"] = {"framed_iou": relaxed_result["framed_iou"],
                            "mean_iou": relaxed_result["mean_iou"],
                            "duration_s": relaxed_result["duration_s"],
                            "admitted": relaxed_result["admitted"],
                            "parameters": recovered}
        print(json.dumps({"program": name, "relaxed_framed":
                          relaxed_result["framed_iou"],
                          "relaxed_errors": {k: round(v["relative_error"], 4)
                                             for k, v in recovered.items()}}),
              flush=True)
        results["programs"].append(entry)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
