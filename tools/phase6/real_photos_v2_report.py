#!/usr/bin/env python3
"""Phase 6 P3: compile the three-column real-photo re-evaluation report.

Columns: YCB-Video Phase 5 first run, YCB-Video Phase 6 re-evaluation, and
HomebrewedDB Phase 6 extension.  Every scene reports the record plus the
C4/C5 gate columns (dual criteria convention from docs/phase6/regression.md).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
PHASE5_YCB = (DATA_ROOT / "runs_p5" / "real_photos" / "real_20261216"
              / "real_photos_summary.json")
DEFAULT_YCB = DATA_ROOT / "runs_p6" / "p3" / "ycb"
DEFAULT_HB = DATA_ROOT / "runs_p6" / "p3" / "homebrewed"


def _latest_summary(root: Path) -> Path | None:
    if root.is_file():
        return root
    if not root.is_dir():
        return None
    candidates = sorted(root.glob("*/real_photos_summary.json"))
    return candidates[-1] if candidates else None


def _load(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _aggregate(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not payload:
        return {"available": False}
    scenes = [row for row in payload.get("scenes") or [] if not row.get("error")]
    planned = sum(int(row.get("planned_count") or 0) for row in scenes)
    exported = sum(len(row.get("exported_objects") or []) for row in scenes)
    calls_values = [int(row["total_calls"]) for row in scenes
                    if row.get("total_calls") is not None]
    wall_values = [float((row.get("time") or {}).get("elapsed_s"))
                   for row in scenes
                   if (row.get("time") or {}).get("elapsed_s") is not None]
    return {
        "available": True,
        "run_id": payload.get("run_id"),
        "scenes": len(scenes),
        "planned": planned,
        "exported": exported,
        "executable_rate": (exported / planned) if planned else 0.0,
        "c5_pass": sum(1 for row in scenes if row.get("c5_ok")),
        "scene_gate_pass": sum(1 for row in scenes
                               if row.get("scene_passed")),
        "interaction_pass": sum(1 for row in scenes
                                if row.get("interaction_ok")),
        "recovered": sum(1 for row in scenes
                         if row.get("recovered_from_scene_xml")),
        "calls_total": sum(calls_values) if calls_values else None,
        "calls_scenes": len(calls_values),
        "wall_total_s": sum(wall_values) if wall_values else None,
        "wall_scenes": len(wall_values),
    }


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "✓" if value else "✗"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def compile_report(ycb_p5: dict[str, Any] | None,
                   ycb_v2: dict[str, Any] | None,
                   hb_v2: dict[str, Any] | None) -> str:
    columns = [
        ("YCB 复评 v2", _aggregate(ycb_v2)),
        ("HomebrewedDB v2", _aggregate(hb_v2)),
        ("YCB 首轮（Phase5）", _aggregate(ycb_p5)),
    ]
    lines = ["# Phase 6 P3 · 真实照片复评（YCB-Video + HomebrewedDB）", "",
             "口径：输入包仅 RGB + 相机 + MoGe 深度（无传感器深度、无真值）；真值仅在输入外用于",
             "评分。每场景同时记录**记录口径**（规划/导出物体数、调用、墙钟、修复轮/预算停止）",
             "与 **C4/C5 门禁口径**（可执行率、P-Pen%、checked 对、最大穿透、交互、C5 通过）；",
             "不达标如实报告，阈值不变。", "",
             "## 三列汇总对照", "",
             "| 数据列 | 场景数 | 规划物体 | 导出物体 | 可执行率 | C5/场景门禁通过 | 交互通过 |",
             "| :--- | ---: | ---: | ---: | ---: | :---: | ---: |"]
    for name, agg in columns:
        if not agg.get("available"):
            lines.append(f"| {name} | — | — | — | — | — | — |")
            continue
        lines.append(
            f"| {name} | {agg['scenes']} | {agg['planned']} | {agg['exported']} | "
            f"{agg['executable_rate']:.3f} | {agg['c5_pass']}/{agg['scenes']} "
            f"({agg['scene_gate_pass']}/{agg['scenes']} scene) | "
            f"{agg['interaction_pass']}/{agg['scenes']} |")
    lines += ["", "| 数据列 | 调用合计（有记录场景） | 墙钟合计 s（有记录场景） | 崩溃恢复场景 |",
              "| :--- | :---: | ---: | ---: |"]
    for name, agg in columns:
        if not agg.get("available"):
            continue
        lines.append(
            f"| {name} | {_fmt(agg.get('calls_total'))} "
            f"({agg.get('calls_scenes')} 场) | {_fmt(agg.get('wall_total_s'), 1)} "
            f"({agg.get('wall_scenes')} 场) | {agg.get('recovered')} |")

    for title, payload in [("YCB-Video Phase 6 复评 v2", ycb_v2),
                           ("HomebrewedDB Phase 6 扩展", hb_v2),
                           ("YCB-Video Phase 5 首轮", ycb_p5)]:
        lines += ["", f"## {title}", ""]
        if not payload:
            lines.append("（未找到结果，待运行后补齐。）")
            continue
        lines += ["| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | 交互 | 场景门禁 | C5 | 恢复 | 修复轮 | 备注/预算停止 |",
                  "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: | :--- |"]
        for row in payload.get("scenes") or []:
            if row.get("error"):
                lines.append(f"| {row.get('scene_id')} | — | — | — | — | — | — | — | — | — | — | — | — | — | 错误：{row['error']} |")
                continue
            elapsed = (row.get("time") or {}).get("elapsed_s")
            notes = []
            if row.get("note"):
                notes.append(str(row["note"]))
            if row.get("budget_stops"):
                notes.append("stops=" + ",".join(row["budget_stops"]))
            if row.get("recovery_reason"):
                notes.append(str(row["recovery_reason"]))
            lines.append(
                f"| {row.get('scene_id')} | {row.get('planned_count')} | "
                f"{len(row.get('exported_objects') or [])} | "
                f"{_fmt(row.get('executable_rate'))} | "
                f"{_fmt(row.get('total_calls'))} | {_fmt(elapsed, 0)} | "
                f"{_fmt(row.get('ppen_percent'))} | {_fmt(row.get('checked_pairs'))} | "
                f"{_fmt(row.get('max_penetration_m'))} | "
                f"{_fmt(row.get('interaction_ok'))} | {_fmt(row.get('scene_passed'))} | "
                f"{_fmt(row.get('c5_ok'))} | "
                f"{_fmt(bool(row.get('recovered_from_scene_xml')))} | "
                f"{_fmt(row.get('rounds'))} | {'; '.join(notes) or '—'} |")
    ycb_agg = _aggregate(ycb_v2)
    lines += ["", "## F2 判定（YCB 5 组复评，双口径）", ""]
    if ycb_agg.get("available"):
        lines.append(
            f"- 可执行率（硬 ≥0.85）：{ycb_agg['executable_rate']:.3f} "
            f"-> {'通过' if ycb_agg['executable_rate'] >= 0.85 else '未达（如实记录）'}")
        lines.append(
            f"- 场景门禁 C5（硬 ≥3/5）：{ycb_agg['c5_pass']}/{ycb_agg['scenes']} "
            f"-> {'通过' if ycb_agg['c5_pass'] >= 3 else '未达（如实记录）'}")
        lines.append(
            f"- 场景循环 scene_passed：{ycb_agg['scene_gate_pass']}/{ycb_agg['scenes']}；"
            f"软目标 5/5 {'达成' if ycb_agg['c5_pass'] == ycb_agg['scenes'] else '未达'}")
    else:
        lines.append("- YCB v2 结果尚未生成。")
    lines += ["", "## 域差距分析", "",
              "- YCB-Video：物体为 21 类家用 YCB 道具，桌面摆放在单一工作台，MoGe 深度无传感器绝对尺度，",
              "  真实光照与反光/遮挡强；Phase 6 增加桌面分割（颜色种子+SAM-HQ）、固定场景物体尺度先验、",
              "  修复轮预算（≤3 轮/1200s）与崩溃恢复（从 scene.xml 恢复评分），避免 Phase 5 的 OOM/原生崩溃丢数据。",
              "- HomebrewedDB：BOP 验证集真实桌面序列，物体为 33 类玩具/家居/工业件，材质反光与杂乱背景更重；",
              "  采用相同输入适配（BOP 帧位姿配准世界系、MoGe 深度、无传感器深度）与相同预算/门禁口径，",
              "  用于观察跨数据集域差距；结果不设门槛、与 YCB 三列对照。",
              "- 局限：两数据集真值物体名称/位姿仅用于外部评分；场景内自由物体无关节，交互口径只推拉自由件；",
              "  调用预算按 CP2 确认（每 5 场景批次典型 300–600、最坏 ≤1040 calls；两批合计典型 600–1200、最坏 ≤2080）。",
              ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ycb-p5", default=str(PHASE5_YCB))
    parser.add_argument("--ycb-v2", default=str(DEFAULT_YCB))
    parser.add_argument("--hb-v2", default=str(DEFAULT_HB))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase6"
                                             / "real_photos_v2.md"))
    args = parser.parse_args(argv)
    ycb_p5_path = Path(args.ycb_p5) if Path(args.ycb_p5).is_file() else None
    ycb_v2_path = _latest_summary(Path(args.ycb_v2))
    hb_v2_path = _latest_summary(Path(args.hb_v2))
    text = compile_report(_load(ycb_p5_path), _load(ycb_v2_path),
                          _load(hb_v2_path))
    doc = Path(args.doc)
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"doc": str(doc),
                      "ycb_v2": str(ycb_v2_path) if ycb_v2_path else None,
                      "hb_v2": str(hb_v2_path) if hb_v2_path else None}, indent=2))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
