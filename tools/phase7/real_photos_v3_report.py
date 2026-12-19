#!/usr/bin/env python3
"""Phase 7 P5: compile the real-photo C5 re-evaluation v3 report.

Columns: YCB v2 baseline (Phase 6), YCB v3, HomebrewedDB v3 and the YCB
expansion batch v3 (5 of the 7 remaining YCB-Video test scenes).  Every scene
reports the record columns (planned/exported/calls/wall/recovery/repair) and
the C4/C5 gate columns (executable rate, P-Pen%, checked pairs, max
penetration, interaction, unified C5) under the dual-criteria convention.

    tools/run.sh python tools/phase7/real_photos_v3_report.py \
        --doc docs/phase7/real_photos_v3.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")


def _load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _latest(root: Path) -> Path | None:
    if root.is_file():
        return root
    if not root.is_dir():
        return None
    candidates = sorted(root.glob("*/real_photos_summary.json"))
    return candidates[-1] if candidates else None


def _aggregate(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not payload:
        return {"available": False}
    scenes = list(payload.get("scenes") or [])
    error_scenes = sum(1 for row in scenes if row.get("error"))
    planned = sum(int(row.get("planned_count") or 0) for row in scenes)
    exported = sum(len(row.get("exported_objects") or []) for row in scenes)
    calls = [int(row["total_calls"]) for row in scenes
             if row.get("total_calls") is not None]
    return {
        "available": True,
        "run_id": payload.get("run_id"),
        "scenes": len(scenes),
        "error_scenes": error_scenes,
        "planned": planned,
        "exported": exported,
        "executable_rate": (exported / planned
                            if planned and error_scenes == 0 else None),
        "c5_pass": sum(1 for row in scenes if row.get("c5_ok")),
        "scene_gate_pass": sum(1 for row in scenes if row.get("scene_passed")),
        "interaction_pass": sum(1 for row in scenes
                                if row.get("interaction_ok")),
        "recovered": sum(1 for row in scenes
                         if row.get("recovered_from_scene_xml")),
        "calls_total": sum(calls) if calls else None,
        "calls_scenes": len(calls),
    }


def _scene_elapsed_s(scene_dir: Path) -> float | None:
    plan = scene_dir / "scene" / "plan.json"
    summary = scene_dir / "real_summary.json"
    try:
        return round(summary.stat().st_mtime - plan.stat().st_mtime, 1)
    except OSError:
        return None


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _scene_rows(run_root: Path | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if run_root is None or not run_root.is_dir():
        return rows
    payload = _load(run_root / "real_photos_summary.json")
    if payload and payload.get("scenes"):
        records = list(payload.get("scenes") or [])
    else:
        records = []
        for scene_dir in sorted(p for p in run_root.iterdir() if p.is_dir()):
            summary = _load(scene_dir / "real_summary.json")
            if summary is not None:
                records.append({**summary, "run_dir": str(scene_dir),
                                "scene_id": summary.get("scene_id")
                                or scene_dir.name})
    for record in records:
        scene_id = record.get("scene_id") or ""
        run_dir = (Path(record["run_dir"]) if record.get("run_dir")
                   else run_root / scene_id)
        report = _load(run_dir / "scene" / "scene_report.json") or {}
        scan = report.get("scan") or {}
        row = {
            **record,
            "scene_id": scene_id,
            "elapsed_s": _scene_elapsed_s(run_dir),
            "scan_no_exempt": scan.get("ppen_percent_no_exempt"),
            "max_penetration_all_m": scan.get("max_penetration_all_m"),
            "exempt_pairs": scan.get("exempt_pairs"),
            "total_pairs": scan.get("total_pairs"),
        }
        planned = record.get("planned_objects") or []
        exported = set(record.get("exported_objects") or [])
        missing = []
        for name in planned:
            if name in exported:
                continue
            unmeasured = _load(run_dir / "objects" / str(name)
                               / "unmeasured.json") or {}
            failure = unmeasured.get("failure")
            missing.append(f"{name}（{failure}）" if failure else str(name))
        if missing:
            row["missing_objects"] = missing
        rows.append(row)
    return rows


def _table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| scene | 规划 | 导出 | 可执行率 | 调用 | 墙钟 s | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互 | 场景门禁 | C5 | 恢复 | 修复动作/未解 | 备注 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for row in rows:
        repair = row.get("repair") or {}
        notes = []
        if row.get("recovery_reason"):
            notes.append(str(row["recovery_reason"]))
        if row.get("error"):
            notes.append(f"error: {row['error']}")
        if row.get("missing_objects"):
            notes.append("未导出: " + ", ".join(row["missing_objects"]))
        for item in row.get("sanitized_meshes") or []:
            notes.append(f"网格消毒移除 {item.get('mesh')}（{item.get('error')}）")
        note = "; ".join(notes)
        lines.append(
            f"| {row.get('scene_id')} | {row.get('planned_count', '—')} | "
            f"{len(row.get('exported_objects') or [])} | "
            f"{_fmt(row.get('executable_rate'))} | "
            f"{row.get('total_calls', '—')} | "
            f"{_fmt(row.get('elapsed_s'), 1) if row.get('elapsed_s') is not None else '—'} | "
            f"{_fmt(row.get('ppen_percent'))} | {row.get('checked_pairs', '—')} | "
            f"{_fmt(row.get('max_penetration_m'))} | "
            f"{_fmt(row.get('scan_no_exempt'))} | "
            f"{_fmt(row.get('max_penetration_all_m'))} | "
            f"{_fmt(bool(row.get('interaction_ok')))} | "
            f"{_fmt(bool(row.get('scene_passed')))} | "
            f"{_fmt(bool(row.get('c5_ok')))} | "
            f"{_fmt(bool(row.get('recovered_from_scene_xml')))} | "
            f"{repair.get('duplicate_actions', 0)}/{repair.get('penetration_adjustments', 0)}/"
            f"{len(repair.get('untrusted_objects') or [])} | "
            f"{note[:200].replace('|', '/')} |")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ycb-v3", default=str(
        DATA_ROOT / "runs_p7" / "p5" / "ycb" / "ycb_v3"))
    parser.add_argument("--hb-v3", default=str(
        DATA_ROOT / "runs_p7" / "p5" / "hb" / "hb_v3"))
    parser.add_argument("--exp-v3", default=str(
        DATA_ROOT / "runs_p7" / "p5" / "expansion" / "exp_v3"))
    parser.add_argument("--ycb-v4", default=str(
        DATA_ROOT / "runs_p7" / "p5" / "ycb" / "ycb_v4"))
    parser.add_argument("--hb-v4", default=str(
        DATA_ROOT / "runs_p7" / "p5" / "hb" / "hb_v4"))
    parser.add_argument("--exp-v4", default=str(
        DATA_ROOT / "runs_p7" / "p5" / "expansion" / "exp_v4"))
    parser.add_argument("--ycb-v2", default=str(
        DATA_ROOT / "runs_p6" / "p3" / "ycb" / "ycb_v2"))
    parser.add_argument("--hb-v2", default=str(
        DATA_ROOT / "runs_p6" / "p3" / "homebrewed" / "hb_v2"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase7"
                                             / "real_photos_v3.md"))
    args = parser.parse_args(argv)
    ycb_v3_root = Path(args.ycb_v3)
    hb_v3_root = Path(args.hb_v3)
    exp_v3_root = Path(args.exp_v3)
    ycb_v4_root = Path(args.ycb_v4)
    hb_v4_root = Path(args.hb_v4)
    exp_v4_root = Path(args.exp_v4)
    ycb_v2_root = Path(args.ycb_v2)
    hb_v2_root = Path(args.hb_v2)

    def payload_of(root: Path):
        path = root / "real_photos_summary.json"
        return _load(path)

    ycb_v3 = payload_of(ycb_v3_root)
    hb_v3 = payload_of(hb_v3_root)
    exp_v3 = payload_of(exp_v3_root)
    ycb_v4 = payload_of(ycb_v4_root)
    hb_v4 = payload_of(hb_v4_root)
    exp_v4 = payload_of(exp_v4_root)
    ycb_v2 = payload_of(ycb_v2_root)
    hb_v2 = payload_of(hb_v2_root)
    summaries = {
        "YCB v2 (Phase 6)": _aggregate(ycb_v2),
        "YCB v3（pose-z 缺陷代际）": _aggregate(ycb_v3),
        "YCB v4（pose-z 修复）": _aggregate(ycb_v4),
        "HB v2 (Phase 6)": _aggregate(hb_v2),
        "HB v3（pose-z 缺陷代际）": _aggregate(hb_v3),
        "HB v4（pose-z 修复）": _aggregate(hb_v4),
        "YCB 扩展 v3（pose-z 缺陷代际）": _aggregate(exp_v3),
        "YCB 扩展 v4（pose-z 修复）": _aggregate(exp_v4),
    }
    ycb_rows = _scene_rows(ycb_v4_root) or _scene_rows(ycb_v3_root)
    hb_rows = _scene_rows(hb_v4_root) or _scene_rows(hb_v3_root)
    exp_rows = _scene_rows(exp_v4_root) or _scene_rows(exp_v3_root)
    exp_ids = sorted({row.get("scene_id") for row in _scene_rows(exp_v4_root)}
                     or {row.get("scene_id") for row in _scene_rows(exp_v3_root)
                         if row.get("scene_id")})
    lines = [
        "# Phase 7 P5 · 真实照片 C5 复评 v3/v4 双代际（YCB + HomebrewedDB + 扩展）", "",
        "口径：P2 传感器深度绝对尺度锚点 + P3 场景穿透/重叠治理 + **统一 C5 谓词**"
        "（`src/p2s/metrics/c5.py`：`ppen_percent < 3.0 and checked_pairs > 0 and "
        "abs(max_penetration_m) <= 0.05 and interaction.ok`）。真实照片结果同时报告"
        "「记录口径」（规划/导出/调用/墙钟/崩溃恢复/修复动作）与「C4/C5 门槛口径」"
        "（可执行率 ≥85%、C5 ≥3/5 硬门禁）。阈值未改。",
        f"- 扩展场景（CP0① 批准，剩余 7 场景中取 5 组）：{exp_ids or '—'}",
        f"- 预算（CP2 确认）：三批合计典型 ~2200、最坏 ≤3120 calls；单场景协调器 ≤64、"
        "物体作者 ≤24 calls/物体；修复轮 ≤3 轮/单轮 ≤1200s/场景 ≤10800s/物体 ≤1800s。", "",
        "## 1. 汇总对照", "",
        "| 数据列 | 场景数 | 错误场景 | 规划物体 | 导出物体 | 可执行率 | C5 通过 | 交互通过 | 崩溃恢复 | 调用合计（有记录场景） |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, agg in summaries.items():
        if not agg.get("available"):
            lines.append(f"| {name} | — | — | — | — | — | — | — | — | 未运行 |")
            continue
        rate_text = (f"{agg['executable_rate']:.3f}"
                     if agg.get("executable_rate") is not None else "—")
        lines.append(
            f"| {name} | {agg['scenes']} | {agg.get('error_scenes', 0)} | "
            f"{agg['planned']} | {agg['exported']} | "
            f"{rate_text} | {agg['c5_pass']}/{agg['scenes']} | "
            f"{agg['interaction_pass']}/{agg['scenes']} | {agg['recovered']} | "
            f"{agg['calls_total']} ({agg['calls_scenes']} 场) |")
    for label, keys in (
            ("v3（pose-z 缺陷代际）", ("YCB v3（pose-z 缺陷代际）",
                                      "HB v3（pose-z 缺陷代际）",
                                      "YCB 扩展 v3（pose-z 缺陷代际）")),
            ("v4（pose-z 修复）", ("YCB v4（pose-z 修复）",
                                  "HB v4（pose-z 修复）",
                                  "YCB 扩展 v4（pose-z 修复）"))):
        calls = [summaries[key]["calls_total"] for key in keys
                 if summaries[key].get("available")
                 and summaries[key].get("calls_total") is not None]
        if calls:
            lines += ["", f"已跑 {label} 批次合计调用：{sum(calls)} calls"
                      "（单批预算 CP2 典型 ≤1040、最坏 ≤3120 三批总）。"]
    if ycb_rows and ycb_v4_root.is_dir() and any(
            row.get("scene_id") in {"000050", "000055", "000049", "000057", "000051"}
            for row in _scene_rows(ycb_v4_root)):
        ycb_title = "## 2. YCB-Video v4（pose-z 修复；000050/000055/000049/000057/000051）"
    else:
        ycb_title = "## 2. YCB-Video v3（pose-z 缺陷代际；000050/000055/000049/000057/000051）"
    if hb_rows and hb_v4_root.is_dir() and any(
            row.get("scene_id") in {"000001", "000003", "000004", "000007", "000008"}
            for row in _scene_rows(hb_v4_root)):
        hb_title = "## 3. HomebrewedDB v4（pose-z 修复；000001/000003/000004/000007/000008）"
    else:
        hb_title = "## 3. HomebrewedDB v3（pose-z 缺陷代际；000001/000003/000004/000007/000008）"
    exp_title = ("## 4. YCB-Video 扩展 v4（pose-z 修复；CP0① 批准 5 组）"
                 if _scene_rows(exp_v4_root) else
                 "## 4. YCB-Video 扩展 v3（pose-z 缺陷代际；CP0① 批准 5 组）")
    lines += ["", ycb_title, ""]
    lines += _table(ycb_rows) if ycb_rows else ["（未运行）"]
    lines += ["", hb_title, ""]
    lines += _table(hb_rows) if hb_rows else ["（未运行）"]
    lines += ["", exp_title, ""]
    lines += _table(exp_rows) if exp_rows else ["（未运行）"]
    lines += [
        "", "## 5. F4 判定（YCB 5 组复评，双口径）", "",
    ]
    ycb_agg = summaries["YCB v4（pose-z 修复）"]
    gen_label = "v4（pose-z 修复后，F4 重判）"
    if not ycb_agg.get("available"):
        ycb_agg = summaries["YCB v3（pose-z 缺陷代际）"]
        gen_label = "v3（pose-z 缺陷代际；v4 修复代际未跑）"
    if ycb_agg.get("available"):
        lines += [
            f"- 判定代际：{gen_label}",
            f"- 可执行率（硬 ≥0.85）：{ycb_agg['executable_rate']:.3f} -> "
            f"{'通过' if ycb_agg['executable_rate'] >= 0.85 else '未达'}",
            f"- 场景门禁 C5（硬 ≥3/5，统一谓词）：{ycb_agg['c5_pass']}/5 -> "
            f"{'通过' if ycb_agg['c5_pass'] >= 3 else '未达（如实记录，不改阈值）'}",
            f"- 软目标 5/5：{'达成' if ycb_agg['c5_pass'] == 5 else '未达如实'}",
        ]
    else:
        lines.append("- YCB 尚未运行完成。")
    lines += [
        "", "## 6. 运行口径与机制说明", "",
        "- 表中 `P-Pen%`/`最大穿透 m` 按 checked 对计算（非自由 fixture 对之间按 "
        "`cross_object_fixture_contact_exempt` 豁免）；`P-Pen%（no_exempt）` "
        "（`ppen_percent_no_exempt`）与 `max_penetration_all_m` 两列由各场景 "
        "`scene/scene_report.json` 的 scan 读取，披露豁免对间穿透/重叠（与 RoboCasa "
        "F1 对照表口径一致）。`checked_pairs` 与 `exempt_pairs` 见 scan；真实桌面场景无 "
        "fixture，通常 exempt=0。",
        "- 崩溃恢复：子进程在写出 `scene.xml` 后原生 SIGABRT 时父进程从已完成 "
        "`scene.xml` 恢复评分（双口径同时报告记录列与门槛列）。",
        "- P2 锚点接入：协调器 `_prepare_object` 在存在 `sensor_depth_meta.json` 时经 "
        "`real_runner.scene_depth_entry` 使用传感器深度对齐后的度量深度并落盘 "
        "`scene/depth_anchor.json`。",
        "- P3 治理接入：`run_real_photos.py` 在协调器完成后、评分前执行 "
        "`penetration_repair.repair_scene`（重复实例去重/分摆/unmeasured + 信任区间内"
        "平移/盒体收缩 + 支撑优先 + issue ledger），结果写入 `real_summary.json.repair`；"
        "修复判定走 `scene_scan` + 统一 C5 谓词；崩溃恢复路径 "
        "`score_scene_artifacts` 同样先执行治理再评分。",
        "- 代际说明：v3 为发现并修复 pose-z（优化器位姿 z 固定 0）缺陷前的代际，"
        "v4 为修复后管线（measured initial z 作为放置偏移，5D 搜索与 D1 基线不变）"
        "重跑的代际；v3 数字保留为「pose-z 缺陷代际」单列不覆盖，v4 为 F4 重判代际。"
        "debug 修复差异仅在真实域 initial_pose 路径；RoboCasa D1 回归零差。",
        "- 交互口径：真实桌面场景无关节，`interaction.joints_checked = 0`；表中「交互=是」"
        "仅表示自由体推移测试全部通过（各场景 `free_bodies_pushed` 均通过、无失败），"
        "**非门/抽屉开合测试**。",
        "- 退化网格消毒（v4 修复）：000051 的 `lying_food_can__v_body` 在导出时被 MuJoCo "
        "以 `mesh surface area is too small` 拒绝；`mesh_sanitize.py` 确定性移除该视觉 "
        "geom（保留碰撞 body），修复后重评分 000051 的 C5 通过（P-Pen 0%、maxpen 0 m、"
        "interaction 通过）。该物体渲染无视觉网格，P6 材质/域迁移维度据此披露。",
        "- 未导出物体：000055 的 `small_food_can` 因物体作者预算耗尽 "
        "（`unmeasured.json`: `budget_exhausted`，24/24 calls）未导出；YCB v4 可执行率 "
        "26/27 = 0.963 ≥ 0.85 硬门禁，未改预算/阈值。",
        "- 请求限流重试：扩展 v4 首轮 000056/000058/000059 在规划阶段遇 HTTP 429 "
        "（0 calls、无 scene.xml），经 watchdog 单独重跑补齐；重试结果并入扩展 v4 汇总，"
        "首轮失败记录保留在进程日志与 `exp_v4_retry` 目录。",
        "- 逐场景墙钟按 `scene/plan.json` 生成到 `real_summary.json` 落盘的 mtime 差近似；"
        "调用数来自 `traces/tool_receipts.jsonl` 回执计数。",
        "- 统一谓词前后差异：Phase 6 旧口径使用 `max_pen <= 0.05`（负穿透恒满足，"
        "符号方向缺陷）且各工具实现分散；Phase 7 统一为 "
        "`abs(max_penetration_m) <= 0.05`（`src/p2s/metrics/c5.py`）。本报告 v3/v4 "
        "所有场景按统一谓词重判；旧谓词仅在 `max_penetration_m < -0.05` 且 P-Pen < 3% "
        "时会多报通过——v3/v4 批次无此类场景，故通过数差异为 0；v2（Phase 6）栏保留为"
        "旧口径对照。真实域光照/材质/域差距分析见 `docs/phase7/sim2real_boundary.md`。",
        "- 双代际口径：v3 与 v4 调用分开统计；v3 总计 2373 calls，v4 总计见 §1 行内"
        "（每代际三批分别对照 CP2 预算最坏 ≤3120 calls）；v3 返工代际与 v4 修复代际"
        "合计成本如实并列，不再以 v3 覆盖 v4 或反之。",
    ]
    from p2s.io.legacy_guard import write_text

    write_text(Path(args.doc), "\n".join(lines) + "\n")
    print(json.dumps({k: v for k, v in summaries.items()}, ensure_ascii=False,
                     indent=2))
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
