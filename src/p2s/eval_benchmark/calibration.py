"""Threshold calibration report for the reference corpus (T9 step 4)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from p2s.physics_export.gates import load_gates
from p2s.physics_export.validate import FAIL_CATEGORIES


def summarize(runs_dir: str | Path) -> dict[str, Any]:
    runs_dir = Path(runs_dir)
    reports = []
    for path in sorted(runs_dir.glob("*/report.json")):
        try:
            reports.append(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            continue
    failures = []
    category_counts: Counter[str] = Counter()
    for report in reports:
        cats = sorted({f.get("category") for f in report.get("findings", [])
                       if f.get("category") in FAIL_CATEGORIES})
        if cats:
            failures.append({"asset_id": report.get("asset_id"),
                             "categories": cats,
                             "findings": [f for f in report.get("findings", [])
                                          if f.get("category") in FAIL_CATEGORIES]})
            category_counts.update(cats)
    penetration = []
    gaps = []
    for item in failures:
        for finding in item["findings"]:
            if finding.get("category") == "rest_overlap":
                penetration.append(float(finding.get("penetration_m") or 0))
            if finding.get("category") == "closure_gap":
                gaps.append(float(finding.get("gap_m") or 0))
    return {
        "assets": len(reports),
        "passed": len(reports) - len(failures),
        "failed": len(failures),
        "category_counts": dict(sorted(category_counts.items())),
        "failures": failures,
        "max_rest_penetration_m": max(penetration) if penetration else 0.0,
        "max_closure_gap_m": max(gaps) if gaps else 0.0,
        "gates": load_gates(),
    }


def write_markdown(path: str | Path, summary: dict[str, Any],
                   previous: dict[str, Any] | None = None) -> Path:
    lines = ["# T9 门禁阈值校准（80 个参考资产）", "",
             f"- 参考资产：{summary['assets']}，通过 {summary['passed']}，"
             f"失败 {summary['failed']}",
             "", "## 当前阈值", "",
             "| gate | value |", "| :--- | ---: |"]
    for key, value in sorted(summary["gates"].items()):
        lines.append(f"| {key} | {value} |")
    lines += ["", "## 失败类别分布", "",
              "| category | assets |", "| :--- | ---: |"]
    for category, count in summary["category_counts"].items():
        lines.append(f"| {category} | {count} |")
    lines += ["", f"静止穿透最大值：{summary['max_rest_penetration_m']:.6f} m；"
              f"闭合间隙最大值：{summary['max_closure_gap_m']:.6f} m。", ""]
    if previous:
        lines += ["## 调整前后", "",
                  "| 项 | 调整前 | 调整后 |", "| :--- | ---: | ---: |",
                  f"| 通过 | {previous['passed']} | {summary['passed']} |",
                  f"| 失败 | {previous['failed']} | {summary['failed']} |", ""]
    lines += ["## 失败明细（前 40 条）", "",
              "| asset | categories |", "| :--- | :--- |"]
    for item in summary["failures"][:40]:
        lines.append(f"| {item['asset_id']} | {', '.join(item['categories'])} |")
    max_pen = summary["max_rest_penetration_m"]
    lines += ["", "## 结论", "",
              f"最大静止穿透为 {max_pen:.6f} m，远大于 `penetration_tol_m` 的 "
              f"{summary['gates']['penetration_tol_m']} m；把容差提高到能放过它"
              f"（>{max_pen:.3f} m）会同时放过负向样本 n1（10 mm 故意重叠），因此这 "
              f"{summary['failed']} 个失败判定为数据集"
              "碰撞体的装配级重叠/近似，而非阈值过严。参考资产只记录通过率，不调整门禁。",
              "闭合/稳态类失败逐条见 `runs/phase1_reference/*/report.json`；"
              "非阈值原因的失败不做修改。", ""]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
