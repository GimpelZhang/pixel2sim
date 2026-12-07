#!/usr/bin/env python3
"""Score the exact dev-program geometry through the acceptance scoring path.

If the upper bound is not close to 1.0, the scoring chain (cameras, thresholds,
resizing, Framed IoU) has a defect, not the optimizer.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import torch

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram, run_program
from p2s.optimizer.fit import _make_scene, _unit_initial
from p2s.optimizer.params import all_bounds
from p2s.optimizer.score import framed_iou
from p2s.optimizer.targets import load_targets, resize_targets


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--resolution", type=int, default=512)
    parser.add_argument("--out", default="runs/phase2/upper_bound.json")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2/dev"
    rows = []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        program_path = directory / "program.py"
        cameras_path = directory / "cameras.json"
        if not program_path.exists() or not cameras_path.exists():
            continue
        cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
        program = TwinProgram(program_path)
        bounds = all_bounds(program)
        unit = _unit_initial(bounds).to("cuda")
        pose = torch.full((5,), 0.5, device="cuda")
        scene = _make_scene(program, bounds, unit, pose, device="cuda")
        out = rasterize([scene], cameras["views"], args.resolution, device="cuda")
        spec = run_program(program_path, None)
        targets = load_targets(directory, cameras["views"],
                               [link.name for link in spec.links], "cpu")
        score_targets = resize_targets(targets, args.resolution, args.resolution,
                                       batch=1, device="cpu")
        pred = [(out.alpha[0, i, :, :, 0] > 0.5).detach().cpu().numpy()
                for i in range(len(cameras["views"]))]
        truth = [(score_targets["object_mask"][0, i] > 0.5).numpy()
                 for i in range(len(cameras["views"]))]
        framed, mean = framed_iou(pred, truth)
        row = {"program": directory.name, "framed_iou": framed, "mean_iou": mean}
        rows.append(row)
        print(json.dumps(row), flush=True)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"rows": rows}, indent=2) + "\n", encoding="utf-8")
    bad = [r for r in rows if r["framed_iou"] < 0.95]
    print(f"below 0.95: {len(bad)}/{len(rows)}")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
