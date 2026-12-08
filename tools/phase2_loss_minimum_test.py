#!/usr/bin/env python3
"""Check that the true parameters are the loss minimum (p2s_design, CP2).

For every dev program, draw `--samples` perturbed states (constants within
+-`--magnitude`, pose within `--pose-deg`) and require

    loss(truth) <= min(loss(perturbed)) + tolerance.

Writes runs/phase2/loss_minimum_test.json and exits non-zero on failure.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
import yaml

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram, run_program
from p2s.optimizer.fit import _make_scene, _unit_initial
from p2s.optimizer.loss import compute_losses
from p2s.optimizer.params import all_bounds, pose_to_unit
from p2s.optimizer.targets import load_targets, resize_targets


def _random_pose(rng: np.random.Generator, degrees: float) -> torch.Tensor:
    axis = rng.normal(size=3)
    axis /= max(np.linalg.norm(axis), 1e-12)
    angle = np.radians(degrees)
    from scipy.spatial.transform import Rotation
    rpy = (Rotation.from_rotvec(axis * angle)
           * Rotation.from_euler("xyz", [0.0, 0.0, 0.0])).as_euler("xyz")
    return pose_to_unit([float(v) for v in rpy], [0.0, 0.0, 0.0])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2/dev")
    parser.add_argument("--programs", nargs="*")
    parser.add_argument("--samples", type=int, default=200)
    parser.add_argument("--magnitude", type=float, default=0.2)
    parser.add_argument("--pose-deg", type=float, default=10.0)
    parser.add_argument("--tolerance", type=float, default=1e-3)
    parser.add_argument("--resolution", type=int, default=256)
    parser.add_argument("--chunk", type=int, default=25)
    parser.add_argument("--config", default="configs/optimizer.yaml")
    parser.add_argument("--out", default="runs/phase2/loss_minimum_test.json")
    args = parser.parse_args()
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    root = Path(args.root)
    if args.programs:
        directories = [root / name for name in args.programs]
    else:
        directories = sorted(p for p in (root).iterdir()
                             if p.is_dir() and (p / "program.py").exists()
                             and (p / "gt" / "mask").is_dir())
    results = {"resolution": args.resolution, "samples": args.samples,
               "magnitude": args.magnitude, "pose_deg": args.pose_deg,
               "tolerance": args.tolerance, "programs": []}
    failed = 0
    for directory in directories:
        program = TwinProgram(directory / "program.py")
        spec = run_program(directory / "program.py", None)
        bounds = all_bounds(program, 0.25, 0.025)
        cameras = json.loads((directory / "cameras.json").read_text(
            encoding="utf-8"))["views"]
        targets = load_targets(directory, cameras,
                               [link.name for link in spec.links], "cpu")
        truth_unit = _unit_initial(bounds).to("cuda")
        truth_pose = torch.full((5,), 0.5, device="cuda")
        scene = _make_scene(program, bounds, truth_unit, truth_pose)
        out = rasterize([scene], cameras, args.resolution, device="cuda")
        tb = resize_targets(targets, args.resolution, args.resolution,
                            batch=1, device="cuda")
        truth_loss = float(compute_losses(out, tb, config)["total"].mean())

        rng = np.random.default_rng(0)
        best = float("inf")
        best_state = None
        done = 0
        while done < args.samples:
            n = min(args.chunk, args.samples - done)
            units, poses = [], []
            for _ in range(n):
                u = truth_unit.clone()
                for i, (name, b) in enumerate(bounds.items()):
                    value = b.initial * (1.0 + rng.uniform(
                        -args.magnitude, args.magnitude))
                    value = min(max(value, b.lo), b.hi)
                    u[i] = (value - b.lo) / b.width if b.width > 1e-12 else 0.0
                units.append(u)
                poses.append(_random_pose(rng, args.pose_deg))
            scenes = [_make_scene(program, bounds, u, p)
                      for u, p in zip(units, poses)]
            out = rasterize(scenes, cameras, args.resolution, device="cuda")
            tb = resize_targets(targets, args.resolution, args.resolution,
                                batch=n, device="cuda")
            losses = compute_losses(out, tb, config)["total"]
            values = losses.detach().cpu().tolist()
            j = int(np.argmin(values))
            if values[j] < best:
                best = values[j]
                best_state = {name: float(b.lo + b.width * float(units[j][i]))
                              for i, (name, b) in enumerate(bounds.items())}
            done += n
        ok = truth_loss <= best + args.tolerance
        failed += 0 if ok else 1
        entry = {"program": directory.name, "truth_loss": truth_loss,
                 "best_perturbed_loss": best, "ok": ok,
                 "best_perturbed": best_state}
        results["programs"].append(entry)
        print(json.dumps({k: v for k, v in entry.items()
                          if k != "best_perturbed"}), flush=True)
    results["failed"] = failed
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"failed": failed, "programs": len(directories)}))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
