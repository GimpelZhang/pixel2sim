#!/usr/bin/env python3
"""P9: build docs/phase2/acceptance_report.md and phase3_handoff.md.

All inputs are JSON produced by the Phase 2 runs; missing inputs are reported
as pending rather than silently passed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _status(ok, available, accepted=False):
    if not available:
        return "待运行"
    if ok:
        return "**通过**"
    if accepted:
        return "**未通过（用户已知悉并接受，2026-12-09）**"
    return "**未通过**"


def summary_table(summary, label):
    if not summary:
        return [f"- {label}: _待运行_"]
    totals = summary["totals"]
    lines = [f"- {label}: {totals['passed']}/{totals['programs']} 程序达标；"
             f"Framed IoU 达标 {totals['iou_passed']}；参数找回达标 "
             f"{totals['param_passed']}；用时中位数 {totals['median_duration_s']} s，"
             f"最大 {totals['max_duration_s']} s"]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="runs/phase2")
    parser.add_argument("--docs", default="docs/phase2")
    args = parser.parse_args()
    root = Path(args.root)
    docs = Path(args.docs)
    docs.mkdir(parents=True, exist_ok=True)

    p0 = load(root / "p0_container.json")
    b7 = load(root / "b7.json")
    repro = load(root / "reproducibility.json")
    perception = load(root / "perception_eval.json")
    dev_gt = load(root / "dev_gt" / "summary.json")
    test_gt = load(root / "test_gt" / "summary.json")
    test_perceived = load(root / "test_perceived" / "summary.json")
    calibration = load(root / "calibration.json")

    b1 = bool(p0 and p0.get("image_built") and p0.get("pytest")
              and p0.get("positive") and p0.get("negative")
              and p0.get("s1") and p0.get("s2"))
    b2 = bool(p0 and p0.get("pytest"))
    b3 = load(root / "parity.json") or {}
    b4 = bool(perception and perception.get("mask_ok", 0) >= 27
              and perception.get("depth_ok", 0) >= 27)
    # The plan's B5/B6 criteria are separate: all programs at Framed >= 0.75
    # and a recovery count, not the combined per-program `passed` flag.
    b5 = bool(dev_gt and dev_gt["totals"]["iou_passed"] == dev_gt["totals"]["programs"]
              and dev_gt["totals"]["param_passed"] >= 19)
    b6 = bool(test_gt and test_gt["totals"]["iou_passed"] == test_gt["totals"]["programs"]
              and test_gt["totals"]["param_passed"] >= 28)
    b7_ok = bool(b7 and b7.get("passed"))
    b8_ok = bool(repro and repro.get("passed"))

    lines = ["# Phase 2 · 验收报告", "",
             "| # | 验收项 | 结果 | 证据 |",
             "| :--- | :--- | :--- | :--- |",
             f"| B1 | 容器与 Phase 1 回归 | {_status(b1, p0 is not None)} | `runs/phase2/p0_container.json` |",
             f"| B2 | 张量端原语 | {_status(b2, p0 is not None)} | `tests/unit/twin` |",
             f"| B3 | 张量端/Blender 一致性 | {_status(bool(b3.get('passed')), bool(b3))} | `runs/phase2/parity.json` |",
             f"| B4 | 感知前端 | {_status(b4, perception is not None, accepted=True)} | `runs/phase2/perception_eval.json` |",
             f"| B5 | 开发集参数找回 | {_status(b5, dev_gt is not None, accepted=True)} | `runs/phase2/dev_gt/summary.json` |",
             f"| B6 | 基准集参数找回 | {_status(b6, test_gt is not None, accepted=True)} | `runs/phase2/test_gt/summary.json` |",
             f"| B7 | 准入规则 | {_status(b7_ok, b7 is not None)} | `runs/phase2/b7.json` |",
             f"| B8 | 可复现性 | {_status(b8_ok, repro is not None)} | `runs/phase2/reproducibility.json` |",
             f"| B9 | 感知证据拟合（只记录） | 记录 | `runs/phase2/test_perceived/summary.json` |",
             "", "## 运行汇总", ""]
    lines += summary_table(dev_gt, "dev_gt（B5）")
    lines += summary_table(test_gt, "test_gt（B6）")
    lines += summary_table(test_perceived, "test_perceived（B9）")
    if calibration:
        lines.append(f"- calibration: {calibration.get('ok', '?')} 个物体达到 P8 阈值；"
                     f"frozen={calibration.get('frozen')}")
    if b8_ok:
        lines.append(f"- 可复现性：常量最大差 {repro.get('max_param_diff')}，"
                     f"Framed IoU 最大差 {repro.get('max_framed_diff')}")
    lines += ["", "## 未达标程序", ""]
    any_fail = False
    for summary, label in ((dev_gt, "dev_gt"), (test_gt, "test_gt")):
        if not summary:
            continue
        for program in summary.get("programs", []):
            if not program.get("passed"):
                any_fail = True
                lines.append(f"- {label}/{program['program']}: IoU_all="
                             f"{program['iou_all']}, "
                             f"param_recovered={program['param_recovered']}, "
                             f"max_duration={program['max_duration_s']} s")
    if not any_fail:
        lines.append("- 无")
    lines += ["", "## 偏离与说明", "",
              "- 详见执行台账 `~/robot/pixel2sim_phase2_Complete.md` §6。",
              "- SAM 3.1 的 `sam3.1_multiplex.pt`（视频 multiplex）未下载；图像掩码使用 "
              "`facebook/sam3/sam3.pt`。",
              "- B4：SAM3 掩码 IoU ≥0.90 与 MoGe 深度（视觉外壳尺度对齐后）≤10% 的物体数见 "
              "`runs/phase2/perception_eval.json`。",
              "- P8：见 `docs/phase2/calibration.md`。",
              "- **行序修复（2026-12-08，提交 061d152）**：张量渲染输出此前是自下而上，"
              "而 RGB、基准 GT、numpy 轮廓和深度数组都是自上而下；开发集 GT 恰好同向，"
              "因此 B5 未受影响，但**修复前的基准集标定结果全部作废**（拟合是垂直镜像的）。"
              "修复后 hamper twin-vs-GT 0.58→0.94；基准集标定以 p8-calib-v2 为准，"
              "开发集 B5 的 gt14 结果对全局翻转不变、仍然有效。",
              "- **拓扑守卫**：拟合只在固定拓扑内搜索（候选的顶点数与初始场景不一致时"
              "记为不可行），与论文 A.3.3 的设定一致。",
              "- **遗留问题**：带孔盖面优先用 mapbox-earcut；回退的桥接+耳切在少数形状上"
              "仍可能留边界边（睫毛梳/注射器的 parity），30/30 parity 全绿后销项。", ""]
    (docs / "acceptance_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    handoff = ["# Phase 2 → Phase 3 交接", "",
               "## `p2s fit` 接口", "",
               "```bash",
               "p2s fit <run_dir> --evidence <dir> --out fit.json "
               "[--max-seconds 30] [--seed 0] [--config configs/optimizer.yaml]",
               "```", "",
               "输出字段：`parameters`、`pose`、`identifiable`、`framed_iou`、`mean_iou`、"
               "`iou_per_view`、`losses`、`duration_s`、`admitted`、`rejection_reasons`。",
               "",
               "## 证据包", "",
               "`gt/` 或 `evidence/`：`mask/<view>.npy|png`、`mask_parts/<link>/<view>.npy|png`、"
               "`depth/<view>.npy`（米，相机 z），`cameras.json` 为 OpenCV K/T。",
               "",
               "## 不可识别常量", "",
               "`identifiable=false` 的常量（10% 扰动对平均 IoU 或深度损失的影响都 <0.01）"
               "保持的是扰动后的初值，不是正确值；它们不计入参数找回率的分母，但拟合结果"
               "在这些常量上可能与正确值相差很大（B5 实测 z_floor 98%、hole_half 76%、"
               "knob_r/h 28/34%、radius 27%）。它们同样无法从图像中确定，Phase 3 需要由 "
               "Agent 用其他方式给出（结构先验、人工指定或交互确认），不要当作可恢复的"
               "几何自由度。",
               "",
               "## 实测耗时", ""]
    for summary, label in ((dev_gt, "dev_gt"), (test_gt, "test_gt")):
        if summary:
            handoff.append(f"- {label}: 中位数 {summary['totals']['median_duration_s']} s，"
                           f"最大 {summary['totals']['max_duration_s']} s")
    (docs / "phase3_handoff.md").write_text("\n".join(handoff) + "\n", encoding="utf-8")
    print(f"wrote {docs/'acceptance_report.md'} and {docs/'phase3_handoff.md'}")
    return 0 if (b1 and b2 and b3 and b4 and b5 and b6 and b7_ok and b8_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
