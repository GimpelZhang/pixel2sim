#!/usr/bin/env python3
"""Run fit_program on selected dev programs/seeds with a given config.

Used for loss-weight and optimizer experiments before a full B5 rerun.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from p2s.eval_benchmark.p2.perturb import perturb
from p2s.eval_benchmark.p2.run_benchmark import _declared_values, _recovery
from p2s.optimizer.fit import fit_program


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2/dev")
    parser.add_argument("--programs", nargs="*", required=True)
    parser.add_argument("--seeds", default="0")
    parser.add_argument("--config", default="configs/optimizer.yaml")
    parser.add_argument("--out", default="runs/phase2/experiments")
    parser.add_argument("--tag", default="exp")
    parser.add_argument("--magnitude", type=float, default=0.2)
    parser.add_argument("--pose-deg", type=float, default=10.0)
    args = parser.parse_args()
    root = Path(args.root)
    out = Path(args.out) / args.tag
    out.mkdir(parents=True, exist_ok=True)
    seeds = [int(s) for s in args.seeds.split(",")]
    rows = []
    for name in args.programs:
        directory = root / name
        program = directory / "program.py"
        declared = _declared_values(program)
        for seed in seeds:
            p = perturb(program, seed, base_values=declared,
                        base_pose={"rpy": [0, 0, 0], "xyz": [0, 0, 0]},
                        magnitude=args.magnitude, pose_deg=args.pose_deg)
            result = fit_program(
                program, directory, out / f"{name}_seed{seed}.json",
                max_seconds=30.0, seed=seed, config_path=args.config,
                cameras_path=directory / "cameras.json",
                initial_values=p["parameters"], initial_pose=p["pose"])
            rec = _recovery(result, declared,
                            {"rpy": [0, 0, 0], "xyz": [0, 0, 0]})
            row = {"program": name, "seed": seed,
                   "framed": round(result["framed_iou"], 4),
                   "candidate": round(result["candidate_framed_iou"], 4),
                   "mean": round(result["mean_iou"], 4),
                   "admitted": result["admitted"],
                   "kept_initial": result["kept_initial"],
                   "recovered": rec["recovered"],
                   "fraction": round(rec["fraction"], 3),
                   "unrecovered": [u["param"] for u in rec["unrecovered"]],
                   "duration": result["duration_s"],
                   "timings": result.get("timings"),
                   "search_loss": round(result["search_loss"], 4),
                   "losses": {k: round(v, 4)
                              for k, v in result["losses"].items()}}
            rows.append(row)
            print(json.dumps(row), flush=True)
    (out / "summary.json").write_text(json.dumps(rows, indent=2) + "\n",
                                      encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
