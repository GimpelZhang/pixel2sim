"""Threshold calibration report for the reference corpus (T9 / CP2).

The first version of this report judged the reference failures from the single
largest penetration.  The design review showed that most rest overlaps are
parent-child pairs whose dataset collision hulls deliberately fill cavities,
so this version reports the relation and depth distributions, the two CP2
experiments, and leaves the policy decision explicitly pending.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from p2s.dsl import AssetSpec
from p2s.physics_export.gates import load_gates
from p2s.physics_export.validate import FAIL_CATEGORIES

BUCKETS = ((0.002, "≤2 mm"), (0.005, "≤5 mm"), (0.010, "≤10 mm"),
           (0.020, "≤20 mm"), (0.050, "≤50 mm"), (float("inf"), ">50 mm"))


def _bucket(value: float) -> str:
    for limit, label in BUCKETS:
        if value <= limit:
            return label
    return ">50 mm"


def _relations(run_dir: Path):
    """(direct parent-child pairs, ancestor-descendant predicate)."""
    try:
        spec = AssetSpec.from_json(run_dir / "spec.json")
    except (OSError, ValueError, KeyError):
        return set(), lambda a, b: False
    parent = {j.child: j.parent for j in spec.joints}
    direct = {frozenset((j.parent, j.child)) for j in spec.joints}

    def is_ancestor(child: str, ancestor: str) -> bool:
        seen = set()
        current = child
        while current in parent:
            current = parent[current]
            if current == ancestor:
                return True
            if current in seen:
                break
            seen.add(current)
        return False

    def kin(a, b) -> bool:
        return (frozenset((a, b)) in direct
                or is_ancestor(str(a), str(b)) or is_ancestor(str(b), str(a)))

    return direct, kin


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
    rest_total = rest_direct = rest_ancestor = rest_other = 0
    depth_buckets: Counter[str] = Counter()
    pc_depth_buckets: Counter[str] = Counter()
    steady_checks: Counter[str] = Counter()
    rows = []
    for report in reports:
        asset = report.get("asset_id")
        cats = sorted({f.get("category") for f in report.get("findings", [])
                       if f.get("category") in FAIL_CATEGORIES})
        if cats:
            failures.append({"asset_id": asset, "categories": cats})
            category_counts.update(cats)
        direct, kin = _relations(runs_dir / str(asset))
        max_all = max_pc = 0.0
        for finding in report.get("findings", []):
            if finding.get("category") != "rest_overlap":
                continue
            depth = float(finding.get("penetration_m") or 0.0)
            rest_total += 1
            max_all = max(max_all, depth)
            pair = frozenset((finding.get("link_a"), finding.get("link_b")))
            if pair in direct:
                rest_direct += 1
                max_pc = max(max_pc, depth)
            elif kin(finding.get("link_a"), finding.get("link_b")):
                rest_ancestor += 1
                max_pc = max(max_pc, depth)
            else:
                rest_other += 1
        depth_buckets[_bucket(max_all)] += 1
        pc_depth_buckets[_bucket(max_pc)] += 1
        for finding in report.get("findings", []):
            if finding.get("category") not in ("steady_state_failed",
                                                "steady_state_motion"):
                continue
            for failure in finding.get("failures", []):
                steady_checks[str(failure.get("check"))] += 1
        rows.append({"asset_id": asset, "max_rest_all": max_all,
                     "max_rest_parent_child": max_pc,
                     "categories": cats})

    def _solimp_details() -> dict[str, Any] | None:
        root = Path("runs/solimp_exp")
        if not root.is_dir():
            return None
        fixed, remaining = [], []
        checks: Counter[str] = Counter()
        for path in sorted(root.glob("*/report.json")):
            report = json.loads(path.read_text(encoding="utf-8"))
            failing = [f for f in report.get("findings", [])
                       if f.get("category") == "steady_state_failed"]
            if not failing:
                fixed.append(path.parent.name)
                continue
            kinds = sorted({str(x.get("check")) for f in failing
                            for x in f.get("failures", [])})
            remaining.append({"asset_id": path.parent.name, "checks": kinds})
            checks.update(kinds)
        return {"fixed": fixed, "remaining": remaining,
                "check_counts": dict(sorted(checks.items()))}

    def _experiment(name: str) -> dict[str, Any] | None:
        path = Path("runs") / name / "result.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return None

    return {
        "assets": len(reports),
        "passed": len(reports) - len(failures),
        "failed": len(failures),
        "category_counts": dict(sorted(category_counts.items())),
        "failures": failures,
        "rest_overlap": {"total": rest_total, "direct_parent_child": rest_direct,
                         "ancestor_descendant": rest_ancestor,
                         "kin": rest_direct + rest_ancestor,
                         "unrelated": rest_other},
        "depth_buckets_all": {label: depth_buckets.get(label, 0)
                              for _, label in BUCKETS},
        "depth_buckets_parent_child": {label: pc_depth_buckets.get(label, 0)
                                       for _, label in BUCKETS},
        "steady_checks": dict(sorted(steady_checks.items())),
        "worst": sorted(rows, key=lambda r: -r["max_rest_all"])[:12],
        "collider_experiment": _experiment("collider_exp"),
        "collider_light_experiment": _experiment("collider_exp_light"),
        "solimp_experiment": _experiment("solimp_exp"),
        "solimp_details": _solimp_details(),
        "gates": load_gates(),
    }


def _experiment_tables(lines: list[str], summary: dict[str, Any]) -> None:
    collider = summary.get("collider_experiment")
    light = summary.get("collider_light_experiment")
    lines += ["", "## 实验 1：导入资产重新生成碰撞体（T6）", ""]
    if not collider and not light:
        lines.append("尚未运行（`tools/analysis/experiments.py collider-exp 25`）。")
    else:
        rows = []
        seen = set()
        for experiment in (collider, light):
            if not experiment:
                continue
            for row in experiment.get("rows", []):
                if row["object_id"] in seen:
                    continue
                seen.add(row["object_id"])
                rows.append(row)
        rows = [r for r in rows if "error" in r or "max_parent_child" in r]
        pc_ok = sum(1 for r in rows if r.get("max_parent_child", 9e9) <= 0.002)
        full_pass = sum(1 for r in rows if r.get("passed"))
        with_fallback = sum(1 for r in rows if r.get("fallbacks", 0))
        total_fallback = sum(int(r.get("fallbacks", 0)) for r in rows)
        lines += [f"- 资产数：{len(rows)}（主批次 + 小网格批次，按 object_id 去重）；"
                  f"重生成后全门禁通过 **{full_pass}/{len(rows)}**；"
                  f"同链最大穿透 ≤2 mm 的资产：**{pc_ok}/{len(rows)}**。",
                  f"- 其中 {with_fallback}/{len(rows)} 个资产至少有一个 Link 因 CoACD "
                  f"失败/超时回退为整壳凸包（共 {total_fallback} 个 Link）；"
                  "整壳凸包会填满内腔并放大穿透，因此这些资产的结果不能作为"
                  "「CoACD 重生成本身是否可行」的证据。",
                  "- 小网格批次（`collider_exp_light`）用于在有限时间内补足样本，"
                  "选择最小的视觉网格；主批次按字母序。",
                  "", "| 资产 | 通过 | 最大穿透(全部) | 最大穿透(同链) | 回退 Link |",
                  "| :--- | :--- | ---: | ---: | ---: |"]
        for row in rows:
            lines.append(f"| {row['object_id']} | {'是' if row.get('passed') else '否'} | "
                         f"{row.get('max_all', 0):.4f} | "
                         f"{row.get('max_parent_child', 0):.4f} | "
                         f"{row.get('fallbacks', 0)} |")

    solimp = summary.get("solimp_experiment")
    details = summary.get("solimp_details")
    lines += ["", "## 实验 2：写入数据集 mjc_friction_solimp 后的稳态结果", ""]
    if not solimp:
        lines.append("尚未运行（`tools/analysis/experiments.py solimp-exp`）。")
    else:
        before = len(solimp.get("rows", []))
        if details:
            lines += [f"- 原稳态失败资产：{before}；写入 solimp 后稳态通过 "
                      f"**{len(details['fixed'])}/{before}**"
                      f"（全门禁通过仍为 {solimp.get('passed')}/{solimp.get('assets')}，"
                      "因为其他门禁也失败）。",
                      f"- 剩余稳态失败的检查项分布：`{details['check_counts']}`。",
                      "", "| 资产 | 剩余检查项 |", "| :--- | :--- |"]
            for row in details["remaining"]:
                lines.append(f"| {row['asset_id']} | {', '.join(row['checks']) or '—'} |")
        else:
            lines += [f"- 原稳态失败资产：{before}；重导出+重校验后通过 "
                      f"**{solimp.get('passed')}/{solimp.get('assets')}**。"]


def write_markdown(path: str | Path, summary: dict[str, Any]) -> Path:
    lines = ["# T9 门禁阈值校准（80 个参考资产）", "",
             f"- 参考资产：{summary['assets']}，通过 {summary['passed']}，"
             f"失败 {summary['failed']}",
             "", "## 当前阈值", "",
             "| gate | value |", "| :--- | ---: |"]
    for key, value in sorted(summary["gates"].items()):
        lines.append(f"| {key} | {value} |")

    rest = summary["rest_overlap"]
    lines += ["", "## 静止穿透的关系与深度分布", "",
              f"- rest_overlap 共 {rest['total']} 条：直接父子 "
              f"**{rest['direct_parent_child']}** 条，同链祖先/后代 "
              f"**{rest['ancestor_descendant']}** 条，合计同链 "
              f"**{rest['kin']}** 条，无关 **{rest['unrelated']}** 条。",
              "- 每资产最大静止穿透（全部对 / 同链对）分布：", "",
              "| 深度 | 资产数（全部对） | 资产数（同链对） |",
              "| :--- | ---: | ---: |"]
    for _, label in BUCKETS:
        lines.append(f"| {label} | {summary['depth_buckets_all'][label]} | "
                     f"{summary['depth_buckets_parent_child'][label]} |")

    lines += ["", "## 最严重资产（前 12）", "",
              "| 资产 | 最大穿透(全部) | 最大穿透(父子) | 失败类别 |",
              "| :--- | ---: | ---: | :--- |"]
    for row in summary["worst"]:
        lines.append(f"| {row['asset_id']} | {row['max_rest_all']:.4f} | "
                     f"{row['max_rest_parent_child']:.4f} | "
                     f"{', '.join(row['categories'])} |")

    lines += ["", "## 失败类别分布（按资产）", "",
              "| category | assets |", "| :--- | ---: |"]
    for category, count in summary["category_counts"].items():
        lines.append(f"| {category} | {count} |")
    lines += ["", f"稳态失败按检查项统计（次数）：`{summary['steady_checks']}`。"]

    _experiment_tables(lines, summary)

    lines += ["", "## 结论与 CP2 决策（用户已确认，2026-12-07）", "",
              "1. 参考集的静止穿透绝大多数是**同链 Link 对**（数据集碰撞体为粗凸包并填满内腔，"
              "且数据集自身禁用同物体自碰撞）。实验 1 显示重新生成碰撞体**没有改善**"
              "（见上表；多次运行会因 CoACD 超时/回退在约 1–3/20 全通过、3–4/20 同链 ≤2 mm "
              "之间波动，部分资产更差），因此**导入资产保留数据集碰撞体**，不默认重新生成；"
              "`--regenerate-colliders` 保留为显式选项。",
              "2. 参考资产稳态：根 Link 名称以 `fixed` 开头的视为 anchored，稳态检查跳过整体"
              "漂移/速度项（仍检查 NaN/警告/关节漂移）；其余资产若仅整体漂移/速度失败，"
              "记为只报告 finding `steady_state_motion`；关节漂移/警告仍按失败处理。"
              "`mjc_friction_solimp` 已写入，25 个原稳态失败中 8 个修复。",
              "3. DSL 测试程序（source.kind 非 neoworld）仍使用严格自由基座稳态检查。",
              "4. 用户确认：完成上述补做与决策后，Phase 1 可以结项。",
              ""]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
