#!/usr/bin/env python3
"""Phase 8 P2: aggregate camera estimation quality + plan-call stats into a doc.

Reads runs_p8/p2/<scene>/camera_quality.json, summary.json and
scene/plan_call.json for all 9 scenes and writes docs/phase8/camera_quality.md
(and a JSON summary).  Evaluation-side metrics only; never used by runtime.

    python3 tools/phase8/camera_quality_report.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--out-doc",
                        default=str(ROOT / "docs" / "phase8" / "camera_quality.md"))
    parser.add_argument("--out-json",
                        default="/mnt/E/pixel2sim/runs_p8/p2/camera_quality_summary.json")
    args = parser.parse_args(argv)
    runs = Path(args.runs)
    rows = []
    for scene in SCENES:
        quality_path = runs / scene / "camera_quality.json"
        summary_path = runs / scene / "summary.json"
        plan_path = runs / scene / "scene" / "plan_call.json"
        quality = (json.loads(quality_path.read_text(encoding="utf-8"))
                   if quality_path.exists() else {})
        summary = (json.loads(summary_path.read_text(encoding="utf-8"))
                   if summary_path.exists() else {})
        plan = (json.loads(plan_path.read_text(encoding="utf-8"))
                if plan_path.exists() else {})
        stats = quality.get("summary") or {}
        rows.append({
            "scene_id": scene,
            "metric_scale": (summary.get("metric_scale") or {}).get("global_scale"),
            "alignment_scale": stats.get("alignment_scale"),
            "alignment_rms_m": stats.get("alignment_rms_m"),
            "rotation_median_deg": (stats.get("rotation_error_deg") or {}).get("median"),
            "rotation_p90_deg": (stats.get("rotation_error_deg") or {}).get("p90"),
            "translation_median_m": (stats.get("translation_error_m") or {}).get("median"),
            "translation_p90_m": (stats.get("translation_error_m") or {}).get("p90"),
            "reproj_median_px": (stats.get("reprojection_error_px") or {}).get("median"),
            "reproj_p90_px": (stats.get("reprojection_error_px") or {}).get("p90"),
            "plan_calls": plan.get("calls"),
            "plan_objects": plan.get("n_objects"),
            "plan_ok": plan.get("ok"),
        })
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    lines = [
        "# Phase 8 P2：VGGT-Ω 相机估计质量与模型规划调用（F3②③）",
        "",
        "- 运行链：`scenes_p8/<scene>/` RGB-only 包 → VGGT-Ω (`vggt_omega_1b_512.pt`) 估相机",
        "  → MoGe-3 RGB 预测深度 + A.5 尺度对齐（global scale 中位 MoGe/VGGT，per-view 尺度",
        "  用既有 `align_scales`，gauge=median s=1）→ `runtime_input/`（估计相机+预测深度，无 GT）。",
        "- 相机质量指标为**评测侧**（估计 vs 渲染器真值，GT 仅评测读取，不回喂运行）：",
        "  Umeyama 相似对齐 16 相机中心后，逐视图旋转误差（°）、平移误差（m）、",
        "  GT 深度反投影像素重投影误差（px，stride=16）。",
        "- 规划调用：单次 `gpt-6-luna`（16 图，768 px 长边，10 实体计划，~1 call/场景）。",
        "",
        "| 场景 | 全局尺度 | 对齐尺度 | 对齐 RMS m | 旋转中位° | 旋转 P90° | 平移中位 m | 平移 P90 m | 重投影中位 px | 重投影 P90 px | 规划 calls | 规划对象数 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append("| {scene_id} | {metric_scale} | {alignment_scale} | "
                     "{alignment_rms_m} | {rotation_median_deg} | "
                     "{rotation_p90_deg} | {translation_median_m} | "
                     "{translation_p90_m} | {reproj_median_px} | "
                     "{reproj_p90_px} | {plan_calls} | {plan_objects} |".format(
                         scene_id=row["scene_id"],
                         metric_scale=_fmt(row["metric_scale"]),
                         alignment_scale=_fmt(row["alignment_scale"]),
                         alignment_rms_m=_fmt(row["alignment_rms_m"], 4),
                         rotation_median_deg=_fmt(row["rotation_median_deg"]),
                         rotation_p90_deg=_fmt(row["rotation_p90_deg"]),
                         translation_median_m=_fmt(row["translation_median_m"], 4),
                         translation_p90_m=_fmt(row["translation_p90_m"], 4),
                         reproj_median_px=_fmt(row["reproj_median_px"]),
                         reproj_p90_px=_fmt(row["reproj_p90_px"]),
                         plan_calls=row["plan_calls"],
                         plan_objects=row["plan_objects"]))
    valid = [r for r in rows if r["reproj_median_px"] is not None]
    lines += [
        "",
        "## 汇总",
        "",
        f"- 估计完成：{len(valid)}/9 场景；规划调用：{sum(int(r['plan_calls'] or 0) for r in rows)} calls"
        f"（每场景 ≤1，全部 {sum(1 for r in rows if r['plan_ok'])}/9 ok，10 对象）。",
        "- 原始数据：`/mnt/E/pixel2sim/runs_p8/p2/<scene>/camera_quality.json`、"
        "`summary.json`、`scene/plan_call.json`；汇总 JSON：`runs_p8/p2/camera_quality_summary.json`。",
        "- 用途：仅作 F3② 质量报告与 F5 残余偏离影响节引用（估计相机 vs GT 误差量级）；",
        "  运行时链只消费 RGB → 估计相机/MoGe 深度，GT 相机从未进入运行。",
    ]
    out_doc = Path(args.out_doc)
    out_doc.parent.mkdir(parents=True, exist_ok=True)
    out_doc.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"WROTE {out_json} and {out_doc} ({len(valid)}/9 scenes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
