#!/usr/bin/env python3
"""B5 recovery under the current rule vs the sensitivity-based proposal.

The proposal (p2s_design, CP2): a constant counts as identifiable only if a
10% perturbation changes the mean IoU by at least `--iou-threshold` or the
depth loss by at least `--depth-threshold`.  This script recomputes the
per-seed recovery with that denominator from the existing B5 fits.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", default="runs/phase2/dev_gt/summary.json")
    parser.add_argument("--sensitivity", default="runs/phase2/sensitivity.json")
    parser.add_argument("--iou-threshold", type=float, default=0.01)
    parser.add_argument("--depth-threshold", type=float, default=0.01)
    parser.add_argument("--tolerance", type=float, default=0.10)
    parser.add_argument("--out", default="runs/phase2/b5_sensitivity_report.json")
    args = parser.parse_args()
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    root = Path("/mnt/E/pixel2sim/benchmark_p2")

    def truth_values(name: str) -> dict[str, float]:
        if summary.get("set") == "dev":
            from p2s.dsl.twin.scene import run_program
            spec = run_program(root / "dev" / name / "program.py", None)
            return {k: float(v["value"]) for k, v in spec.params.items()}
        theta = json.loads((root / name / "theta_star.json").read_text(
            encoding="utf-8"))
        return {k: float(v) for k, v in theta["parameters"].items()}
    sensitivity = {row["program"]: row["sensitivity"]
                   for row in json.loads(
                       Path(args.sensitivity).read_text(encoding="utf-8"))["rows"]}
    rows = []
    for program in summary["programs"]:
        name = program["program"]
        sens = sensitivity.get(name, {})
        strong = {param for param, values in sens.items()
                  if abs(values["delta_mean_iou"]) >= args.iou_threshold
                  or abs(values["delta_depth_loss"]) >= args.depth_threshold}
        current, proposed = [], []
        for seed in program["seeds"]:
            recovery = seed["param_recovery"]
            searched = recovery["searched"]
            errors = {item["param"]: item["relative_error"]
                      for item in recovery["unrecovered"]}
            current.append(all(errors.get(p, 0.0) <= args.tolerance
                               for p in searched))
            # Truth-based denominator: every constant the sensitivity table
            # finds strong at the true parameters must be recovered, whether
            # or not the fit happened to search it (p2s_design, CP2).
            fit = json.loads(Path(seed["fit"]).read_text(encoding="utf-8"))
            truth = truth_values(program["program"])
            proposed.append(all(
                abs(float(fit["parameters"][p]) - truth[p])
                / max(abs(truth[p]), 1e-9) <= args.tolerance
                for p in strong if p in truth))
        rows.append({"program": name,
                     "current_seeds_recovered": sum(current),
                     "proposed_seeds_recovered": sum(proposed),
                     "proposed_constants": sorted(strong),
                     "weak_constants": sorted(set(sensitivity.get(name, {}))
                                              - strong)})
        print(json.dumps(rows[-1]), flush=True)
    current_pass = sum(1 for row in rows if row["current_seeds_recovered"] >= 4)
    proposed_pass = sum(1 for row in rows if row["proposed_seeds_recovered"] >= 4)
    result = {"current_param_passed": current_pass,
              "proposed_param_passed": proposed_pass,
              "programs": rows}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"current_param_passed": current_pass,
                      "proposed_param_passed": proposed_pass}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
