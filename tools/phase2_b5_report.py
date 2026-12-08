#!/usr/bin/env python3
"""Per-program B5/B6 table: Framed IoU, recovery, unrecovered constants."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", default="runs/phase2/dev_gt/summary.json")
    parser.add_argument("--out", default="docs/phase2/b5_report.md")
    parser.add_argument("--label", default="B5")
    args = parser.parse_args()
    summary = json.loads(Path(args.summary).read_text(encoding="utf-8"))
    lines = [f"# Phase 2 · {args.label} 逐程序结果", "",
             f"证据：{summary['evidence']}；种子：{summary['seeds']}；"
             f"程序数：{summary['totals']['programs']}", "",
             "| program | Framed (min/median/max) | IoU 全过 | 找回种子 | 未找回常量（相对误差，最差种子） |",
             "| :--- | :--- | :--- | ---: | :--- |"]
    for program in summary["programs"]:
        seeds = program["seeds"]
        framed = sorted(s["framed_iou"] for s in seeds)
        mid = framed[len(framed) // 2]
        recovered = sum(1 for s in seeds if s["param_recovery"]["recovered"])
        worst = {}
        for seed in seeds:
            for item in seed["param_recovery"]["unrecovered"]:
                name = item["param"]
                if name not in worst or item["relative_error"] > worst[name]:
                    worst[name] = item["relative_error"]
        detail = ", ".join(f"{k} {v:.0%}" for k, v in sorted(worst.items())) or "—"
        lines.append(
            f"| {program['program']} | {framed[0]:.4f} / {mid:.4f} / {framed[-1]:.4f} "
            f"| {'yes' if program['iou_all'] else 'no'} | {recovered}/{len(seeds)} "
            f"| {detail} |")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
