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
    lines += ["", "## 结论", "",
              "阈值调整只针对由阈值过严造成的失败；非阈值原因（几何/物理数据本身）单独列出，"
              "不为通过而修改。详见台账与本文件上方统计。", ""]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
