#!/usr/bin/env python3
"""Part-loss sanity and per-constant 10% sensitivity (p2s_design, CP2 input).

For every dev program:
* evaluate the part-boundary loss at the correct parameters (must be small);
* for each fitted constant, scale it by 1.10 (clamped to its search interval)
  and record the change in mean IoU and depth loss over the four views.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import torch
import yaml

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram, run_program
from p2s.optimizer.fit import _make_scene, _unit_initial
from p2s.optimizer.loss import compute_losses
from p2s.optimizer.params import all_bounds
from p2s.optimizer.score import framed_iou
from p2s.optimizer.targets import load_targets, resize_targets


def evaluate(program, bounds, unit, cameras, targets, resolution, config,
             device="cuda"):
    scene = _make_scene(program, bounds, unit,
                        torch.full((5,), 0.5, device=device), device=device)
    out = rasterize([scene], cameras, resolution, device=device)
    target_batch = resize_targets(targets, resolution, resolution, batch=1,
                                  device=device)
    losses = compute_losses(out, target_batch, config)
    pred = [(out.alpha[0, i, :, :, 0] > 0.5).detach().cpu().numpy()
            for i in range(len(cameras))]
    truth = [(target_batch["object_mask"][0, i] > 0.5).cpu().numpy()
             for i in range(len(cameras))]
    _framed, mean = framed_iou(pred, truth)
    return {k: float(v.mean().detach()) for k, v in losses.items()}, mean


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--resolution", type=int, default=256)
    parser.add_argument("--config", default="configs/optimizer.yaml")
    parser.add_argument("--out", default="runs/phase2/sensitivity.json")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2/dev"
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    results = []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        program_path = directory / "program.py"
        if not program_path.exists():
            continue
        program = TwinProgram(program_path)
        spec = run_program(program_path, None)
        bounds = all_bounds(program)
        cameras = json.loads((directory / "cameras.json").read_text(
            encoding="utf-8"))["views"]
        targets = load_targets(directory, cameras,
                               [link.name for link in spec.links], "cpu")
        unit = _unit_initial(bounds).to("cuda")
        base_losses, base_iou = evaluate(program, bounds, unit, cameras, targets,
                                         args.resolution, config)
        per_param = {}
        for index, (name, b) in enumerate(bounds.items()):
            value = float(b.initial) * 1.10
            value = min(max(value, b.lo), b.hi)
            perturbed = unit.clone()
            perturbed[index] = ((value - b.lo) / b.width
                                if b.width > 1e-12 else 0.0)
            losses, mean_iou = evaluate(program, bounds, perturbed, cameras,
                                        targets, args.resolution, config)
            per_param[name] = {
                "relative_step": (value - float(b.initial))
                / max(abs(float(b.initial)), 1e-9),
                "delta_mean_iou": mean_iou - base_iou,
                "delta_depth_loss": losses["depth"] - base_losses["depth"],
            }
        row = {"program": directory.name,
               "part_boundary_at_truth": base_losses["part_boundary"],
               "mean_iou_at_truth": base_iou,
               "sensitivity": per_param}
        results.append(row)
        print(json.dumps(row), flush=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"rows": results}, indent=2) + "\n", encoding="utf-8")
    worst = max((r["part_boundary_at_truth"] for r in results), default=0.0)
    print(f"max part_boundary_at_truth {worst:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
