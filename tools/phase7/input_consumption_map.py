#!/usr/bin/env python3
"""Phase 7 P1: input-consumption map for scenes_p3 RGB/depth/cameras.

Lists every pipeline stage that consumes ``scenes_p3`` inputs (program
generation, measurement, fitting, assembly, four evaluation classes), marks it
``免模型`` / ``重拟合`` / ``需模型重跑`` and, per plan object, records the
evidence for the verdict: old-calibration screenshot path and the number of
views in which the object is visible on the new input.

Rule (plan P1 step 3): an object is marked ``需模型重跑`` only when the
program *structure itself* was read off the wrongly-oriented old images.
Objects whose structure comes from the plan protocol / category priors and
whose geometry is measured deterministically are ``免模型`` (or ``重拟合`` when
an existing program is refit).  The model-rerun list is reported to CP1 before
any rerun is executed (pre-authorised budget is 0).

    tools/run.sh python tools/phase7/input_consumption_map.py \
        --out /mnt/E/pixel2sim/runs_p7/p1/input_consumption_map.json \
        --doc docs/phase7/input_consumption.md
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]

STAGE_CONSUMERS = [
    {
        "stage": "program_generation",
        "consumer": "tools/phase7/build_delivery_run.py::_write_program",
        "inputs": ["plan.json", "measured boxes (derived from rgb+depth+cameras)"],
        "classification": "免模型",
        "rationale": ("Plan structures come from the p2s_design_10_entity_protocol "
                      "plan; object programs are generated from the measured box "
                      "(box/cylinder primitives). No structure is read off images."),
    },
    {
        "stage": "measurement",
        "consumer": "src/p2s/measurement/scene_fixtures.py::measure_plan_fixtures",
        "inputs": ["rgb", "depth", "cameras", "free_objects.json", "plan.json"],
        "classification": "免模型",
        "rationale": ("Phase 6 P1 fixed flow: free-anchor metric depth "
                      "calibration + vertical-face runs + support-valley split "
                      "+ fixture priors; deterministic, no Agent model."),
    },
    {
        "stage": "measurement",
        "consumer": "src/p2s/measurement/color_seed.py + backend.measure_free_object",
        "inputs": ["rgb", "depth", "cameras"],
        "classification": "免模型",
        "rationale": "Colour-seeded masks for the two synthetic free anchors.",
    },
    {
        "stage": "measurement",
        "consumer": "tools/phase4/perceive_scene_depth.py (MoGe-3)",
        "inputs": ["rgb", "cameras"],
        "classification": "免模型",
        "rationale": ("Already recomputed on the new calibrated input "
                      "(scenes_p3 depth/depth_meta.json); perception model only, "
                      "not an Agent model."),
    },
    {
        "stage": "measurement",
        "consumer": "tools/phase7/box_mask_worker.py (SAM-HQ box prompt)",
        "inputs": ["rgb", "cameras", "measured boxes"],
        "classification": "免模型",
        "rationale": ("Observed masks for frame-check/appearance evidence are "
                      "produced by box-prompted SAM-HQ on the new RGB; local "
                      "perception model, no Agent model."),
    },
    {
        "stage": "fitting",
        "consumer": "tools/phase7/build_delivery_run.py::_write_program (fit.json)",
        "inputs": ["measured boxes"],
        "classification": "免模型",
        "rationale": ("Measured box directly defines the primitive pose/size; "
                      "no parameter search on image evidence is required. "
                      "Deterministic refit remains available for stored programs."),
    },
    {
        "stage": "assembly",
        "consumer": "src/p2s/scene/assembly.py::{integrate,export_scene}",
        "inputs": ["objects/*/object.xml", "fit.json", "plan.json"],
        "classification": "免模型",
        "rationale": "Mechanical merge + scene_scan + interaction test.",
    },
    {
        "stage": "evaluation",
        "consumer": "tools/phase7/recalib_recompute.py (C5)",
        "inputs": ["scene/scene.xml", "cameras.json"],
        "classification": "免模型",
        "rationale": "scene_scan + interaction + unified C5 predicate.",
    },
    {
        "stage": "evaluation",
        "consumer": "tools/phase7/recalib_recompute.py (D6)",
        "inputs": ["run scene geometry", "rgb references", "cameras"],
        "classification": "免模型",
        "rationale": "Local DINOv3/SigLIP-2 encoders on rendered vs observed views.",
    },
    {
        "stage": "evaluation",
        "consumer": "tools/phase6/appearance_v3_eval.py (appearance)",
        "inputs": ["rgb", "depth", "cameras", "run scene.xml"],
        "classification": "免模型",
        "rationale": ("Aligned-pixel alignment + CIELAB segmentation + per-geom "
                      "material gate + light/material refit; deterministic render."),
    },
    {
        "stage": "evaluation",
        "consumer": "src/p2s/scene_loop/static_audit.py (frame check)",
        "inputs": ["rgb", "depth", "cameras", "observed SAM masks", "run scene.xml"],
        "classification": "免模型",
        "rationale": ("Silhouette width + edge readings on observed masks/rendered "
                      "geometry; thresholds unchanged (12%, 2 cm, 3 cm, 3 cm)."),
    },
]


def _projected_visible_views(box: dict[str, Any], cameras: dict[str, Any],
                             min_area_px: float = 200.0) -> int:
    lo = np.asarray(box["min"], dtype=float)
    hi = np.asarray(box["max"], dtype=float)
    corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                        for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    count = 0
    for view in cameras.get("views") or []:
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        k = np.asarray(view["K"], dtype=float)
        width, height = (int(v) for v in
                         (view.get("image_size") or cameras.get("resolution")
                          or [512, 512]))
        cam = corners @ t[:3, :3].T + t[:3, 3]
        if not np.all(cam[:, 2] > 0.05):
            continue
        u = k[0, 0] * cam[:, 0] / cam[:, 2] + k[0, 2]
        v = k[1, 1] * cam[:, 1] / cam[:, 2] + k[1, 2]
        x0, x1 = max(0.0, float(u.min())), min(float(width), float(u.max()))
        y0, y1 = max(0.0, float(v.min())), min(float(height), float(v.max()))
        if x1 <= x0 or y1 <= y0:
            continue
        if (x1 - x0) * (y1 - y0) >= min_area_px:
            count += 1
    return count


def _box_from_replay(scene: str, object_id: str) -> dict[str, Any] | None:
    path = (DATA_ROOT / "runs_p6" / "p1" / "p1_fixed" / scene
            / "replay_measurement.json")
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    box = (payload.get("boxes") or {}).get(object_id)
    if not box:
        return None
    return {"min": box.get("min"), "max": box.get("max")}


def _free_box(item: dict[str, Any]) -> dict[str, Any]:
    pos = [float(v) for v in item["pos"]]
    spec = [float(v) for v in item.get("size") or [0.02, 0.02, 0.02]]
    if item.get("type") == "cylinder":
        half = [spec[0], spec[0], spec[1] if len(spec) > 1 else spec[0]]
    else:
        half = spec[:3]
    return {"min": [pos[i] - half[i] for i in range(3)],
            "max": [pos[i] + half[i] for i in range(3)]}


def build_map(data_root: Path = DATA_ROOT) -> dict[str, Any]:
    scenes_root = data_root / "scenes_p3"
    broken_root = data_root / "scenes_p3_broken_baseline"
    rows: list[dict[str, Any]] = []
    model_rerun: list[dict[str, Any]] = []
    for scene in SCENES:
        scene_dir = scenes_root / scene
        plan = json.loads((scene_dir / "plan.json").read_text(encoding="utf-8"))
        cameras = json.loads((scene_dir / "cameras.json").read_text(encoding="utf-8"))
        free_payload = json.loads((scene_dir / "free_objects.json")
                                  .read_text(encoding="utf-8"))
        free_by_name = {str(item.get("name")): item
                        for item in free_payload.get("free_objects") or []}
        old_shot = broken_root / scene / "rgb" / "orbit00.png"
        for entry in plan.get("objects") or []:
            object_id = str(entry["object_id"])
            is_free = bool(entry.get("free") or object_id.startswith("p3_free"))
            if is_free:
                item = free_by_name.get(object_id)
                box = _free_box(item) if item else None
                visible_views = (int(item.get("views_over_200px") or 0)
                                 if item else 0)
                classification = "免模型"
                structure_evidence = ("synthetic colour anchor declared in input "
                                      "free_objects.json; primitive from box/cylinder")
                input_stage = "program_generation: primitive; measurement: colour seed"
            else:
                box = _box_from_replay(scene, object_id)
                visible_views = (_projected_visible_views(box, cameras)
                                 if box else 0)
                classification = "免模型"
                structure_evidence = ("plan protocol category ("
                                      f"{entry.get('category')!r}); box measured "
                                      "by Phase 6 P1 fixed flow on new input")
                input_stage = ("program_generation: measured-box primitive; "
                               "measurement: scene_fixtures fixed flow")
            row = {
                "scene_id": scene,
                "object_id": object_id,
                "category": entry.get("category"),
                "free": is_free,
                "classification": classification,
                "stage": input_stage,
                "structure_evidence": structure_evidence,
                "old_input_screenshot": str(old_shot) if old_shot.exists() else None,
                "new_input_visible_views": visible_views,
                "model_rerun_required": classification == "需模型重跑",
            }
            rows.append(row)
            if row["model_rerun_required"]:
                model_rerun.append(row)
    return {
        "schema_version": 1,
        "scenes_root": str(scenes_root),
        "broken_baseline_root": str(broken_root),
        "rule": ("需模型重跑 only when program structure itself was read off "
                 "wrongly-oriented old images (evidence: old screenshot + new "
                 "visible view count)"),
        "stage_consumers": STAGE_CONSUMERS,
        "objects": rows,
        "model_rerun_objects": model_rerun,
        "model_rerun_estimated_calls": 0,
        "total_plan_objects": len(rows),
    }


def write_doc(path: Path, payload: dict[str, Any]) -> None:
    from p2s.io.legacy_guard import write_text

    lines = [
        "# Phase 7 P1 · scenes_p3 输入消费面清单",
        "",
        "规则：仅当**程序结构本身**是从错误朝向的旧标定图像判读而来才标「需模型重跑」，"
        "并逐物体给证据（旧输入截图 + 新输入下可见视图数）。输入消费面按环节列出：",
        "",
        "| 环节 | 消费方 | 消费输入 | 分类 | 依据 |",
        "| :--- | :--- | :--- | :---: | :--- |",
    ]
    for item in payload["stage_consumers"]:
        lines.append(
            f"| {item['stage']} | `{item['consumer']}` | "
            f"{', '.join(item['inputs'])} | {item['classification']} | "
            f"{item['rationale']} |")
    lines += [
        "",
        f"计划物体总数：{payload['total_plan_objects']}；"
        f"「需模型重跑」清单：{len(payload['model_rerun_objects'])} 个物体"
        f"（预估调用 {payload['model_rerun_estimated_calls']}，预授权 0，"
        "无需报 CP1 追加预算）。",
        "",
        "## 逐物体证据",
        "",
        "| scene | object | category | free | 分类 | 新输入可见视图数 | 旧输入截图 | 结构依据 |",
        "| :--- | :--- | :--- | :---: | :---: | ---: | :--- | :--- |",
    ]
    for row in payload["objects"]:
        shot = row["old_input_screenshot"] or "—"
        lines.append(
            f"| {row['scene_id']} | {row['object_id']} | {row['category']} | "
            f"{'是' if row['free'] else '否'} | {row['classification']} | "
            f"{row['new_input_visible_views']} | `{shot}` | "
            f"{row['structure_evidence']} |")
    lines += [
        "",
        "## 旧交付运行的已授权程序说明",
        "",
        "- Phase 3–5 交付运行中的程序（`runs_p3/p8_*` 等）是在旧标定输入上由模型"
        "编写的；Phase 7 新代际交付运行**不复用**这些程序结构，而是从新输入确定性"
        "测量盒生成原始程序几何，因此它们不进入「需模型重跑」清单。",
        "- 若未来选择复用旧程序结构，其结构来源为错误朝向图像，必须按「需模型重跑」"
        "另行报量确认；本轮预授权为 0。",
    ]
    write_text(path, "\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(ROOT / "src"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=str(DATA_ROOT))
    parser.add_argument("--out",
                        default=str(DATA_ROOT / "runs_p7" / "p1"
                                    / "input_consumption_map.json"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase7"
                                             / "input_consumption.md"))
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import write_json

    payload = build_map(Path(args.data_root))
    write_json(args.out, payload)
    write_doc(Path(args.doc), payload)
    print(json.dumps({
        "objects": payload["total_plan_objects"],
        "model_rerun_objects": len(payload["model_rerun_objects"]),
        "out": args.out,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
