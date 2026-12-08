#!/usr/bin/env python3
"""Per-program B5/B6 table: Framed IoU, recovery, excluded constants.

p2s_design (CP2): with the sensitivity-based identifiability rule, the
excluded constants keep their perturbed initial value and leave the recovery
denominator, so their own errors must be reported separately, together with
how large a share of the declared constants they are.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _truth_values(directory: Path, set_name: str) -> dict[str, float]:
    if set_name == "dev":
        from p2s.dsl.twin.scene import run_program
        spec = run_program(directory / "program.py", None)
        return {name: float(meta["value"]) for name, meta in spec.params.items()}
    theta = json.loads((directory / "theta_star.json").read_text(encoding="utf-8"))
    return {name: float(value) for name, value in theta["parameters"].items()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", default="runs/phase2/dev_gt/summary.json")
    parser.add_argument("--root", default="/mnt/E/pixel2sim/benchmark_p2")
    parser.add_argument("--set", dest="set_name", default="dev",
                        choices=["dev", "test"])
    parser.add_argument("--sensitivity", default="runs/phase2/sensitivity.json")
    parser.add_argument("--out", default="docs/phase2/b5_report.md")
    parser.add_argument("--label", default="B5")
    args = parser.parse_args()
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    root = Path(args.root)
    sensitivity = {}
    if args.set_name == "dev" and Path(args.sensitivity).exists():
        sensitivity = {row["program"]: row["sensitivity"] for row in json.loads(
            Path(args.sensitivity).read_text(encoding="utf-8"))["rows"]}
    lines = [f"# Phase 2 · {args.label} 逐程序结果", "",
             f"证据：{summary['evidence']}；种子：{summary['seeds']}；"
             f"程序数：{summary['totals']['programs']}", "",
             "| program | Framed (min/median/max) | IoU 全过 | 找回种子 "
             "| 未找回常量（相对误差，最差种子） | 被排除常量（相对误差，最差种子） "
             "| 排除占比 |",
             "| :--- | :--- | :--- | ---: | :--- | :--- | ---: |"]
    details = []
    for program in summary["programs"]:
        seeds = program["seeds"]
        framed = sorted(s["framed_iou"] for s in seeds)
        mid = framed[len(framed) // 2]
        recovered = sum(1 for s in seeds if s["param_recovery"]["recovered"])
        directory = root / ("dev" if args.set_name == "dev" else "") / program["program"]
        truth = _truth_values(directory, args.set_name)
        worst = {}
        excluded_worst = {}
        excluded_counts = []
        flipped = []
        for seed in seeds:
            fit = json.loads(Path(seed["fit"]).read_text(encoding="utf-8"))
            searched = set(seed["param_recovery"]["searched"])
            for item in seed["param_recovery"]["unrecovered"]:
                name = item["param"]
                if name not in worst or item["relative_error"] > worst[name]:
                    worst[name] = item["relative_error"]
            excluded = [name for name in truth if name not in searched]
            excluded_counts.append(len(excluded) / max(len(truth), 1))
            for name in excluded:
                got = float(fit["parameters"][name])
                rel = abs(got - truth[name]) / max(abs(truth[name]), 1e-9)
                if name not in excluded_worst or rel > excluded_worst[name]:
                    excluded_worst[name] = rel
                sens = sensitivity.get(program["program"], {}).get(name)
                if sens and (abs(sens["delta_mean_iou"]) >= 0.01
                             or abs(sens["delta_depth_loss"]) >= 0.01):
                    flipped.append(name)
        detail = ", ".join(f"{k} {v:.0%}" for k, v in sorted(worst.items())) or "—"
        excluded_detail = ", ".join(
            f"{k} {v:.0%}" for k, v in sorted(excluded_worst.items())) or "—"
        share = sum(excluded_counts) / max(len(excluded_counts), 1)
        lines.append(
            f"| {program['program']} | {framed[0]:.4f} / {mid:.4f} / {framed[-1]:.4f} "
            f"| {'yes' if program['iou_all'] else 'no'} | {recovered}/{len(seeds)} "
            f"| {detail} | {excluded_detail} | {share:.0%} |")
        details.append({"program": program["program"],
                        "excluded_share": share,
                        "weak_at_initial_strong_at_truth": sorted(set(flipped)),
                        "excluded_errors": excluded_worst})
    totals = summary["totals"]
    lines += ["", f"- Framed IoU 达标 {totals['iou_passed']}/{totals['programs']}；"
              f"参数找回达标 {totals['param_passed']}/{totals['programs']}；"
              f"用时中位数 {totals['median_duration_s']} s，最大 "
              f"{totals['max_duration_s']} s"]
    flipped_all = sorted({name for row in details
                          for name in row["weak_at_initial_strong_at_truth"]})
    lines += [f"- 初始处判弱、正确参数处可识别的常量（需人工复核）："
              f"{', '.join(flipped_all) if flipped_all else '无'}"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    Path(out.with_suffix(".json")).write_text(
        json.dumps({"totals": totals, "programs": details}, indent=2) + "\n",
        encoding="utf-8")
    print(f"wrote {out} and {out.with_suffix('.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
