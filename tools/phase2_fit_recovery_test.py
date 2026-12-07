#!/usr/bin/env python3
"""P7 completion check: perturb one constant by 20% and recover it."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from p2s.optimizer.fit import fit_program


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    parser.add_argument("--program", default="rigid_box")
    parser.add_argument("--param", default="W")
    parser.add_argument("--factor", type=float, default=1.20)
    parser.add_argument("--tolerance", type=float, default=0.05)
    parser.add_argument("--max-seconds", type=float, default=30.0)
    parser.add_argument("--out", default="runs/phase2/p7_fit_test.json")
    args = parser.parse_args()
    data_root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    root = Path(args.root) if args.root else data_root / "benchmark_p2/dev"
    directory = root / args.program
    program = directory / "program.py"
    from p2s.dsl.twin.scene import run_program
    spec = run_program(program, None)
    truth = float(spec.params[args.param]["value"])
    initial = truth * args.factor
    result = fit_program(program, directory, Path(args.out).with_suffix(".fit.json"),
                         max_seconds=args.max_seconds, seed=0,
                         config_path="configs/optimizer.yaml", device="cuda",
                         cameras_path=directory / "cameras.json",
                         initial_values={args.param: initial})
    recovered = float(result["parameters"][args.param])
    relative = abs(recovered - truth) / abs(truth)
    ok = relative <= args.tolerance
    payload = {"program": args.program, "param": args.param,
               "truth": truth, "initial": initial, "recovered": recovered,
               "relative_error": relative, "tolerance": args.tolerance,
               "framed_iou": result["framed_iou"], "mean_iou": result["mean_iou"],
               "duration_s": result["duration_s"], "admitted": result["admitted"],
               "ok": ok}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
