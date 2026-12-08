#!/usr/bin/env python3
"""CP2 diagnostic: flat-valley vs not-converged for unrecovered constants.

For every benchmark program and seed whose fit left a constant more than 10%
away from theta_star, compare the fit's IoU with the IoU at theta_star:

- flat valley:   |IoU(fit) - IoU(theta*)| < 0.01  -> the evidence cannot tell the
                 parameters apart (identifiability, not optimization).
- not converged: IoU(fit) clearly below IoU(theta*) (difference > 0.03).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram, run_program
from p2s.optimizer.fit import _make_scene, _unit_tensor
from p2s.optimizer.params import all_bounds, pose_to_unit
from p2s.optimizer.score import framed_iou
from p2s.optimizer.targets import load_targets, resize_targets


def _score(program, bounds, unit, pose, cameras, targets, resolution=512):
    scene = _make_scene(program, bounds, unit, pose)
    out = rasterize([scene], cameras, resolution, device="cuda")
    tb = resize_targets(targets, resolution, resolution, batch=1, device="cuda")
    pred = [(out.alpha[0, i, :, :, 0] > 0.5).cpu().numpy()
            for i in range(len(cameras))]
    truth = [(tb["object_mask"][0, i] > 0.5).cpu().numpy()
             for i in range(len(cameras))]
    framed, mean = framed_iou(pred, truth)
    return framed, mean


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", default="runs/phase2/test_gt/summary.json")
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--out", default="runs/phase2/cp2_diagnostic.json")
    args = parser.parse_args()
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    root = Path(args.root)
    rows = []
    for program in summary["programs"]:
        directory = root / program["program"]
        theta_path = directory / "theta_star.json"
        if not theta_path.exists():
            print(f"{program['program']}: no theta_star")
            continue
        theta = json.loads(theta_path.read_text(encoding="utf-8"))
        twin = TwinProgram(directory / "program.py")
        spec = run_program(directory / "program.py", None)
        bounds = all_bounds(twin, 0.25, 0.025)
        cameras = json.loads((directory / "cameras.json").read_text(
            encoding="utf-8"))["views"]
        cameras = [{**v, "image_size": v.get("image_size", [768, 768])}
                   for v in cameras]
        targets = load_targets(directory, cameras,
                               [link.name for link in spec.links], "cpu")
        unit = _unit_tensor(bounds, theta["parameters"]).to("cuda")
        pose = pose_to_unit(theta["pose"]["rpy"], theta["pose"]["xyz"]).to("cuda")
        theta_framed, theta_mean = _score(twin, bounds, unit, pose, cameras,
                                          targets)
        entries = []
        for seed in program["seeds"]:
            recovery = seed["param_recovery"]
            unrecovered = recovery["unrecovered"]
            if not unrecovered:
                continue
            fit = json.loads(Path(seed["fit"]).read_text(encoding="utf-8"))
            diff = float(fit["framed_iou"]) - theta_framed
            if abs(diff) < 0.01:
                klass = "flat_valley"
            elif diff < -0.03:
                klass = "not_converged"
            else:
                klass = "mixed"
            entries.append({"seed": seed["seed"], "kind": klass,
                            "fit_framed": fit["framed_iou"],
                            "fit_mean": fit["mean_iou"],
                            "delta_framed": diff,
                            "unrecovered": [u["param"] for u in unrecovered]})
        row = {"program": program["program"],
               "theta_framed": theta_framed, "theta_mean": theta_mean,
               "seeds": entries}
        rows.append(row)
        counts = {}
        for entry in entries:
            counts[entry["kind"]] = counts.get(entry["kind"], 0) + 1
        print(json.dumps({"program": program["program"],
                          "theta_framed": round(theta_framed, 4),
                          "kinds": counts}))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
