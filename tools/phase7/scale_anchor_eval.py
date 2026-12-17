#!/usr/bin/env python3
"""Phase 7 P2: absolute-scale anchor evaluation (F2).

For the five YCB-Video scenes:

* **engineering column** - leave-one-view-out scale error
  ``|s_est / s_ref - 1|`` (fit on training views, score on held-out view),
  per-view median then scene median; threshold hard <=5%, soft <=2%;
* **paper-faithful column** - pure MoGe cross-view alignment scale dispersion
  (IQR / median), reported without comparing numerically to the engineering
  column;
* **fallback column** - table plane RANSAC + fixture priors on input with the
  sensor depth withheld from the anchor (scored against the withheld sensor
  ratio), pass line <=10% on >=1 scene.

    tools/run.sh python tools/phase7/scale_anchor_eval.py \
        --out /mnt/E/pixel2sim/runs_p7/p2/scale_anchor \
        --doc docs/phase7/scale_anchor.md
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENES = ["000050", "000055", "000049", "000057", "000051"]


def _fmt(value: Any, digits: int = 4, percent: bool = False) -> str:
    if value is None:
        return "—"
    if percent:
        return f"{100.0 * float(value):.2f}%"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapted-root",
                        default=str(DATA_ROOT / "datasets" / "ycbv_adapted"))
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p2" / "scale_anchor"))
    parser.add_argument("--doc",
                        default=str(ROOT / "docs" / "phase7" / "scale_anchor.md"))
    args = parser.parse_args(argv)
    import numpy as np
    from p2s.io.legacy_guard import assert_writable, write_json, write_text
    from p2s.perception.scale_anchor import (leave_one_view_out_fallback,
                                             leave_one_view_out_sensor,
                                             paper_faithful_dispersion)

    out_root = assert_writable(Path(args.out))
    out_root.mkdir(parents=True, exist_ok=True)
    adapted_root = Path(args.adapted_root)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    results = []
    for scene in scenes:
        scene_dir = adapted_root / scene
        if not (scene_dir / "sensor_depth_meta.json").exists():
            results.append({"scene_id": scene,
                            "error": "sensor_depth channel missing; run prepare_sensor_depth.py"})
            print(f"[scale] {scene}: missing sensor depth", flush=True)
            continue
        print(f"[scale] {scene}: sensor anchor + fallback + paper-faithful", flush=True)
        sensor = leave_one_view_out_sensor(scene_dir)
        fallback = leave_one_view_out_fallback(scene_dir)
        paper = paper_faithful_dispersion(scene_dir)
        results.append({
            "scene_id": scene,
            "sensor_anchor": sensor,
            "fallback_anchor": fallback,
            "paper_faithful": paper,
        })
        print(f"[scale] {scene}: sensor_median={sensor['median_rel_error']} "
              f"fallback_median={fallback['median_rel_error']} "
              f"paper_iqr_over_median={paper.get('iqr_over_median')}",
              flush=True)
    sensor_medians = [(item["scene_id"], item["sensor_anchor"]["median_rel_error"])
                      for item in results if "sensor_anchor" in item
                      and item["sensor_anchor"].get("median_rel_error") is not None]
    fallback_medians = [(item["scene_id"],
                         item["fallback_anchor"]["median_rel_error"])
                        for item in results if "fallback_anchor" in item
                        and item["fallback_anchor"].get("median_rel_error") is not None]
    scene_median = (float(np.median([v for _, v in sensor_medians]))
                    if sensor_medians else None)
    sensor_scene_median = scene_median
    hard_ok = sensor_scene_median is not None and sensor_scene_median <= 0.05
    soft_ok = sensor_scene_median is not None and sensor_scene_median <= 0.02
    fallback_pass = [(scene, value) for scene, value in fallback_medians
                     if value is not None and value <= 0.10]
    payload = {
        "schema_version": 1,
        "adapted_root": str(adapted_root),
        "output_root": str(out_root),
        "scenes": results,
        "summary": {
            "sensor_scene_median_rel_error": sensor_scene_median,
            "hard_threshold": 0.05,
            "hard_ok": bool(hard_ok),
            "soft_threshold": 0.02,
            "soft_ok": bool(soft_ok),
            "fallback_pass_threshold": 0.10,
            "fallback_pass_scenes": fallback_pass,
            "fallback_ok": bool(fallback_pass),
        },
    }
    write_json(out_root / "scale_anchor.json", payload)
    write_json(out_root / "sensor_anchor.json",
               {item["scene_id"]: item.get("sensor_anchor")
                for item in results})
    write_json(out_root / "fallback_anchor.json",
               {item["scene_id"]: item.get("fallback_anchor")
                for item in results})
    write_json(out_root / "paper_faithful.json",
               {item["scene_id"]: item.get("paper_faithful")
                for item in results})
    _write_doc(Path(args.doc), payload, write_text)
    print(json.dumps(payload["summary"], indent=2, ensure_ascii=False))
    return 0 if hard_ok and payload["summary"]["fallback_ok"] else 1


def _write_doc(path: Path, payload: dict[str, Any], write_text) -> None:
    lines = [
        "# Phase 7 P2 · 真实域绝对尺度锚点（F2）",
        "",
        "口径：拟合与评分互斥帧（按 view 留一交叉验证）；每视角 "
        "`|s_est/s_ref − 1|`，逐视角取中位，再对 YCB 5 组取场景级中位。"
        "工程列 = BOP 传感器深度鲁棒对齐（中位数比值 + 迭代 MAD 剔除）；"
        "paper-faithful 列 = 纯 MoGe 跨视角最优对齐的尺度离散度（IQR/中位），"
        "**不与工程列直接比大小**；回退列 = 桌面平面 RANSAC + fixture priors "
        "（输入隐藏传感器深度，仅 RGB+MoGe），达标线 ≤10%。",
        "",
        "## 1. 工程锚点（传感器深度对齐，留一视角）",
        "",
        "| scene | 视角数 | 逐视角中位误差 | 最大误差 | 证据 |",
        "| :--- | ---: | ---: | ---: | :--- |",
    ]
    for item in payload["scenes"]:
        sensor = item.get("sensor_anchor") or {}
        lines.append(
            f"| {item['scene_id']} | {sensor.get('n_views', '—')} | "
            f"{_fmt(sensor.get('median_rel_error'), percent=True)} | "
            f"{_fmt(sensor.get('max_rel_error'), percent=True)} | "
            f"`{payload['output_root']}/sensor_anchor.json` |")
    lines += [
        "",
        f"场景级中位（YCB 5 组）：**{_fmt(payload['summary']['sensor_scene_median_rel_error'], percent=True)}**；"
        f"硬门禁 ≤5%：**{'通过' if payload['summary']['hard_ok'] else '未达'}**；"
        f"软目标 ≤2%：**{'通过' if payload['summary']['soft_ok'] else '未达'}**。",
        "",
        "## 2. paper-faithful 列（纯 MoGe 无锚点，跨视角尺度离散度）",
        "",
        "| scene | 跨视角尺度中位 | IQR | IQR/中位 | 证据 |",
        "| :--- | ---: | ---: | ---: | :--- |",
    ]
    for item in payload["scenes"]:
        paper = item.get("paper_faithful") or {}
        lines.append(
            f"| {item['scene_id']} | {_fmt(paper.get('median'))} | "
            f"{_fmt(paper.get('iqr'))} | "
            f"{_fmt(paper.get('iqr_over_median'), percent=True)} | "
            f"`{payload['output_root']}/paper_faithful.json` |")
    lines += [
        "",
        "paper-faithful 列仅报告相对尺度离散度，无绝对公制锚点，不与上表工程列比较。",
        "",
        "## 3. 无传感器回退锚点（桌面平面 RANSAC + fixture 先验）",
        "",
        "评测方法：从锚点输入隐藏传感器深度通道（仅保留 RGB + MoGe），"
        "用训练视角的桌面平面分割前景物体并按 `configs/fixture_priors.yaml` "
        "40 类目（tabletop 子集）求可行尺度区间，取几何中点作 `s_est`；"
        "`s_ref` 用被隐藏的传感器深度在留出视角上计算（仅评分）。",
        "",
        "| scene | 前景部件/视角 | 逐视角中位误差 | 最大误差 | ≤10% 达标线 |",
        "| :--- | ---: | ---: | ---: | :---: |",
    ]
    for item in payload["scenes"]:
        fallback = item.get("fallback_anchor") or {}
        if not fallback:
            continue
        median_err = fallback.get("median_rel_error")
        passed = median_err is not None and median_err <= 0.10
        lines.append(
            f"| {item['scene_id']} | {fallback.get('n_views', '—')} | "
            f"{_fmt(median_err, percent=True)} | "
            f"{_fmt(fallback.get('max_rel_error'), percent=True)} | "
            f"{'达标' if passed else '未达'} |")
    pass_scenes = payload["summary"].get("fallback_pass_scenes") or []
    lines += [
        "",
        f"达标场景：{[(scene, round(value, 4)) for scene, value in pass_scenes] or '无'}；"
        f"回退锚点判据（≥1 组 ≤10%）：**{'达标' if payload['summary']['fallback_ok'] else '未达'}**"
        "（未达场景如实记录，不改阈值）。",
        "",
        "## 4. 一致性校验与测控链接入",
        "",
        "- 传感器深度输入经 `tools/phase7/prepare_sensor_depth.py` 写入独立 "
        "`sensor_depth/` + `sensor_depth_meta.json`（`sensor_depth=true`、"
        "`depth_scale`、单位 m）；MoGe `depth/` 列保持不变；分辨率/对齐/有效像素率"
        "一致性见 `runs_p7/p2/sensor_depth_prepare.json`。",
        "- 测控链接入：`src/p2s/perception/scale_anchor.py::anchored_depth_maps` 供 "
        "`desktop_measure.py` 与 `real_runner.py` 深度入口使用（P3/P5/P6 消费）。",
    ]
    write_text(path, "\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
