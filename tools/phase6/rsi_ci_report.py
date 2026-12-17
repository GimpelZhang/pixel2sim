#!/usr/bin/env python3
"""Compile Phase 6 P5 RSI CI report from round decision records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")


def _load_rounds(root: Path) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(root.glob("round*/round_*_decision.json")):
        rows.append(json.loads(path.read_text(encoding="utf-8")))
    return rows


def compile_doc(decisions: list[dict[str, Any]],
                cp3: dict[str, Any] | None = None) -> str:
    lines = ["# Phase 6 P5 · RSI 深化与 CI 准入", "",
             "模板唯一来源：`configs/rsi_auto.yaml` 的 `generation.templates`（9 种模板：",
             "centered_below、midpoint、place_above、scaled_dim、inset_panel、offset_value、",
             "centered_clearance、half_plus_offset、inset_by_coeff；覆盖叠放/内缩/居中/比例/",
             "偏移/内径等几何概念；圆弧/成排/倒角/旋转阵列因纯算术 AST 模式与证据阈值未入选）。",
             "证据阈值：同一模式在 ≥3 个物体程序中出现 ≥3 次；双端门禁：native 标量 vs",
             "torch 张量值、输入不变性、梯度（与有限差分比对）；CI 一条命令：",
             "`tools/phase6/rsi_ci.py run --round N` 执行 生成 → 门禁 → D1 回归 → 决策记录。", "",
             "## 多轮迭代与门禁结果", ""]
    for decision in decisions:
        before = decision.get("candidates_before_gate") or {}
        gate = decision.get("gate") or {}
        regression = decision.get("regression") or {}
        admission = decision.get("admission") or {}
        lines += [f"### Round {decision.get('round')}（{decision.get('created_at')}）", "",
                  f"- 模板库大小：{decision.get('template_library_size')}；门禁前达阈值候选："
                  f"{before.get('count')}（{'满足' if before.get('threshold_ok') else '不满足'} ≥3）："
                  + "、".join(str(n) for n in (before.get('names') or [])),
                  f"- 门禁接受：{gate.get('accepted')}；拒绝：{gate.get('rejected')}",
                  f"- D1 回归：status={regression.get('status')} ok={regression.get('ok')} "
                  f"summary={regression.get('summary')}",
                  f"- 准入决策：{admission.get('decision')}；applied_to_helpers="
                  f"{decision.get('applied_to_helpers')}", ""]
    lines += ["## 候选证据与门禁（最近一轮）", ""]
    if decisions:
        latest = decisions[-1]
        lines += ["| candidate | objects | occurrences | gate | status |",
                  "| :--- | ---: | ---: | :---: | :--- |"]
        gate = latest.get("gate") or {}
        accepted = set(gate.get("accepted") or [])
        for item in (latest.get("candidates_before_gate") or {}).get("evidence") or []:
            name = item.get("name")
            lines.append(
                f"| {name} | {item.get('objects')} | {item.get('occurrences')} | "
                f"{'accepted' if name in accepted else 'rejected'} | "
                f"{'gate-and-hold (pending CP3)' if name in accepted else 'recorded'} |")
        lines.append("")
    lines += ["## CP3 终审状态", ""]
    if cp3:
        lines.append(f"- 用户终审选择：{cp3.get('approved')}")
        lines.append(f"- 说明：{cp3.get('note')}")
        lines.append(f"- 已合入 helpers.py：{cp3.get('merged')}")
    else:
        lines.append("- 待用户 CP3 终审；在终审前 `src/p2s/dsl/helpers.py` 未被修改，"
                     "全部通过门禁候选处于 gate-and-hold（`pending_cp3.json`）。")
    lines += ["", "## 说明", "",
              "- 两轮 CI 均按同一模板配置和证据阈值运行，用于验证一条命令 CI 的可重复性、",
              "  门禁与 D1 回归闭环；每轮门禁前达阈值候选均为 5（≥3）。",
              "- D1 回归使用 `configs/optimizer.det.yaml` 四层（unit/benchmark/scenes/objects）；",
              "  结果与最终回归见验收报告。"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(DATA_ROOT / "runs_p6" / "p5" / "rsi_ci"))
    parser.add_argument("--cp3", default=None)
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase6" / "rsi_ci.md"))
    args = parser.parse_args(argv)
    decisions = _load_rounds(Path(args.root))
    cp3 = None
    if args.cp3 and Path(args.cp3).exists():
        cp3 = json.loads(Path(args.cp3).read_text(encoding="utf-8"))
    Path(args.doc).write_text(compile_doc(decisions, cp3), encoding="utf-8")
    print(json.dumps({"rounds": len(decisions), "doc": args.doc}))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
