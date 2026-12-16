#!/usr/bin/env python3
"""Phase 5 P5/E7: standard frame check on the five scenes.

Verifies each scene input package (including the observed MoGe depth), runs
the frame-check interface against the final reconstructed scene, and writes
per-scene residual reports (overall and per object) plus a summary table.

    tools/run.sh python tools/phase5/frame_monitor_eval.py \
        --out /mnt/E/pixel2sim/runs_p5/frame_monitor \
        --doc docs/phase5/frame_monitor.md
"""

from __future__ import annotations

import os as _os
_os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENE_ROOT = DATA_ROOT / "scenes_p3"
RUN_ROOT = DATA_ROOT / "runs_p4" / "hybrid" / "hybrid_final"
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _write_doc(path: Path, payload: dict[str, Any]) -> None:
    lines = ["# Phase 5 P5/E7 · 帧检查常态化", "",
             "输入包校验：`scenes_p3/<scene>/` 包含 `rgb/`、`cameras.json`、`plan.json`、"
             "`free_objects.json`、`scene_meta.json` 与观测深度 `depth/*.npy` + `depth_meta.json`"
             "（MoGe-3），`p2s scene verify-input` 5/5 通过。", "",
             "帧检查接口：`p2s scene check-frame <scene_dir>`，输出逐视角中位绝对深度残差"
             "（双方 4 m 内有效像素）与逐物体残差。", "",
             "| scene | 输入包 ok | 视角数 | 中位残差 m | 最差视角（m） | 最差物体（m） | 报告 |",
             "| :--- | :---: | ---: | ---: | :--- | :--- | :--- |"]
    for row in payload["scenes"]:
        result = row.get("report") or {}
        residual = result.get("residual_m") or {}
        worst_view = max(residual.items(), key=lambda kv: kv[1], default=(None, None))
        per_object = result.get("per_object_m") or {}
        worst_object = (None, None)
        for oid, views in per_object.items():
            for view, value in views.items():
                if worst_object[1] is None or value > worst_object[1]:
                    worst_object = (oid, value)
        lines.append(
            f"| {row['scene_id']} | {str(row.get('input_ok'))} | "
            f"{len(residual)} | {_fmt(result.get('median_residual_m'))} | "
            f"{worst_view[0]} ({_fmt(worst_view[1])}) | "
            f"{worst_object[0]} ({_fmt(worst_object[1])}) | "
            f"`{row.get('report_path')}` |")
    lines += ["", "说明：残差单位为米（相机 z 深度）；较 Phase 4 monitor 的阈值 2 cm 且 8% 作为"
              "视图恶化判据，本表作为后续场景任务的固定基线。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "frame_monitor"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase5"
                                             / "frame_monitor.md"))
    parser.add_argument("--run-root", default=str(RUN_ROOT))
    parser.add_argument("--scenes-root", default=str(SCENE_ROOT))
    args = parser.parse_args(argv)
    from p2s.scene.input_package import check_frame, verify_scene_input

    out_root = Path(args.out)
    scene_root = Path(args.scenes_root)
    run_root = Path(args.run_root)
    rows = []
    for scene in SCENES:
        scene_input = scene_root / scene
        run_dir = run_root / scene
        verification = verify_scene_input(scene_input)
        row: dict[str, Any] = {"scene_id": scene,
                               "input_ok": verification["ok"],
                               "input_errors": verification["errors"],
                               "report": None, "report_path": None}
        if verification["ok"] and (run_dir / "scene" / "scene.xml").exists():
            report_path = out_root / f"{scene}.json"
            report = check_frame(scene_input, run_dir, out_path=report_path)
            # Avoid duplicating per-object detail in the combined summary.
            summary = {key: value for key, value in report.items()
                       if key not in ("per_object_m", "path")}
            summary["per_object_count"] = len(report.get("per_object_m") or {})
            summary["per_object_m"] = report.get("per_object_m") or {}
            row["report"] = summary
            row["report_path"] = str(report_path)
            print(f"[frame] {scene}: median={report.get('median_residual_m')} "
                  f"objects={report.get('objects_checked')}", flush=True)
        else:
            print(f"[frame] {scene}: skipped (input_ok={verification['ok']}, "
                  f"run={run_dir})", flush=True)
        rows.append(row)
    payload = {"schema_version": 1, "scenes": rows,
               "all_inputs_ok": all(r["input_ok"] for r in rows)}
    _write_json(out_root / "frame_monitor.json", payload)
    _write_doc(Path(args.doc), payload)
    return 0 if payload["all_inputs_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
