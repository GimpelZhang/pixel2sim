#!/usr/bin/env python3
"""B8: the same seed fitted twice must give the same constants and verdict."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import torch

from p2s.eval_benchmark.p2.perturb import perturb
from p2s.optimizer.fit import fit_program


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--evidence", choices=["gt", "perceived"], default="gt")
    parser.add_argument("--programs", type=int, default=5)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--config", default="configs/optimizer.frozen.yaml")
    parser.add_argument("--max-seconds", type=float, default=30.0)
    parser.add_argument("--out", default="runs/phase2/reproducibility.json")
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args()

    deterministic = True
    try:
        torch.use_deterministic_algorithms(True, warn_only=True)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False
    except Exception:
        deterministic = False

    root = Path(args.root)
    dirs = sorted(p for p in root.iterdir()
                  if p.is_dir() and (p / "program.py").exists()
                  and (p / "gt" / "mask").is_dir())
    dirs = dirs[:args.programs]
    rows = []
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="p2s_repro_") as tmp:
        for directory in dirs:
            program = directory / "program.py"
            perturbed = perturb(program, args.seed)
            evidence = directory if args.evidence == "gt" else directory / "evidence"
            runs = []
            for attempt in range(2):
                out = Path(tmp) / f"{directory.name}_run{attempt}.json"
                runs.append(fit_program(
                    program, evidence, out, max_seconds=args.max_seconds,
                    seed=args.seed, config_path=args.config, device=args.device,
                    cameras_path=directory / "cameras.json",
                    initial_values=perturbed["parameters"],
                    initial_pose=perturbed["pose"]))
            a, b = runs
            max_param = 0.0
            for name, bounds in a["bounds"].items():
                width = max(1e-9, bounds[1] - bounds[0])
                max_param = max(max_param,
                                abs(a["parameters"][name] - b["parameters"][name]) / width)
            framed_diff = abs(a["framed_iou"] - b["framed_iou"])
            ok = max_param <= 1e-3 and framed_diff <= 1e-3 and a["admitted"] == b["admitted"]
            all_ok &= ok
            rows.append({"program": directory.name,
                         "max_param_diff_fraction": max_param,
                         "framed_iou_diff": framed_diff,
                         "admitted_same": a["admitted"] == b["admitted"],
                         "ok": ok})
            print(json.dumps(rows[-1]), flush=True)
    result = {"passed": all_ok, "deterministic_algorithms": deterministic,
              "seed": args.seed, "programs": rows}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
