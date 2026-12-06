"""Reference-corpus sweep summary (T8 step 6)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

SWEEP_CATEGORIES = ("rest_overlap", "collision", "combined_collision",
                    "closure_gap", "travel_leaves_parent", "decomposition_poor")


def summarize(runs_dir: str | Path) -> dict[str, Any]:
    runs = Path(runs_dir)
    reports = []
    for path in sorted(runs.glob("*/report.json")):
        try:
            reports.append(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            continue
    counts: Counter[str] = Counter()
    assets_with: Counter[str] = Counter()
    depths: list[float] = []
    for report in reports:
        categories = set()
        for finding in report.get("findings", []):
            category = finding.get("category")
            if category in SWEEP_CATEGORIES:
                counts[category] += 1
                categories.add(category)
                if finding.get("penetration_m") is not None:
                    depths.append(float(finding["penetration_m"]))
        assets_with.update(categories)
    return {"assets": len(reports), "finding_counts": dict(sorted(counts.items())),
            "assets_with": dict(sorted(assets_with.items())),
            "max_penetration_m": max(depths) if depths else 0.0}


def write_markdown(path: str | Path, summary: dict[str, Any]) -> Path:
    lines = ["# T8 参考资产全行程扫描统计", "",
             f"参考资产：{summary['assets']} 个。统计来自 `runs/phase1_reference/*/report.json`。",
             "", "| finding | 条数 | 涉及资产 |", "| :--- | ---: | ---: |"]
    for category in SWEEP_CATEGORIES:
        lines.append(f"| {category} | {summary['finding_counts'].get(category, 0)} | "
                     f"{summary['assets_with'].get(category, 0)} |")
    lines += ["", f"最大穿透深度：{summary['max_penetration_m']:.6f} m。", "",
              "参考资产自带碰撞体之间存在装配级重叠（见 `gate_calibration.md`），"
              "因此这些 finding 用于记录参考集的真实通过率，不作为 DSL 测试的门禁依据。", ""]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
