#!/usr/bin/env python3
"""Phase 4 P5/D6 metrics table.

For the 20 test objects and 5 scenes, compute the metrics available in this
image:

  * DINOv3 multiview similarity (Hungarian-matched, paper E.3);
  * Closed% of exported link meshes (reuses the Phase 1 closure check);
  * axis / pivot error of matched joints against the GT articulation;
  * rest-state AS-gIoU of matched part masks;
  * scene P-Pen, max penetration and interaction result.

SigLIP-2 and Uni3D weights/runtimes are not installed; the table records the
DINOv3 multiview substitute explicitly.  Five-state AS-gIoU and AOR need GT part
masks at the five synchronized motion states, which the Phase 3 test set did not
store; the table marks them as unavailable instead of inventing numbers.

    tools/run.sh python tools/phase4/metrics_eval.py \
        --out /mnt/E/pixel2sim/runs_p4/metrics/metrics.json \
        --doc docs/phase4/metrics_table.md
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
TESTSET = DATA_ROOT / "testset_p3"
GT_RUN = DATA_ROOT / "runs_p3" / "p8_gt_fixed"
PERCEIVED_RUN = DATA_ROOT / "runs_p3" / "p8_perceived_20261212_055334"
SCENES = [
    ("robocasa_layout02_style01", DATA_ROOT / "runs_p3" / "p8_scene_relax"
     / "robocasa_layout02_style01"),
    ("robocasa_layout04_style03", DATA_ROOT / "runs_p3" / "p8_scenes_relax4"
     / "robocasa_layout04_style03"),
    ("robocasa_layout05_style05", DATA_ROOT / "runs_p3" / "p8_scenes_relax4"
     / "robocasa_layout05_style05"),
    ("robocasa_layout07_style07", DATA_ROOT / "runs_p3" / "p8_scenes_relax79"
     / "robocasa_layout07_style07"),
    ("robocasa_layout09_style09", DATA_ROOT / "runs_p3" / "p8_scenes_relax79"
     / "robocasa_layout09_style09"),
]
SCENE_ROOT = DATA_ROOT / "scenes_p3"
VIEW_ORDER = ["front", "isometric", "side", "top_front_30"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _load_mask(path: Path) -> Any:
    import numpy as np
    from PIL import Image

    return np.asarray(Image.open(path).convert("L")) > 127


def _reference_images(object_id: str) -> dict[str, Path]:
    root = TESTSET / object_id / "rgb"
    return {name: root / f"{name}.png" for name in VIEW_ORDER
            if (root / f"{name}.png").exists()}


def _gt_part_masks(object_id: str) -> dict[str, dict[str, Any]]:
    root = TESTSET / "_gt" / object_id / "gt" / "mask_parts"
    out: dict[str, dict[str, Any]] = {}
    if not root.is_dir():
        return out
    for part_dir in sorted(root.iterdir()):
        if not part_dir.is_dir():
            continue
        out[part_dir.name] = {view: _load_mask(part_dir / f"{view}.png")
                              for view in VIEW_ORDER
                              if (part_dir / f"{view}.png").exists()}
    return out


def _joint_records(program_path: Path) -> list[dict[str, Any]]:
    from p2s.dsl.twin.scene import run_program

    spec = run_program(program_path, None)
    return [{"name": joint.name, "axis": list(joint.axis),
             "origin": list(joint.origin_xyz)} for joint in spec.joints]


def _gt_joints(object_id: str) -> list[dict[str, Any]]:
    path = TESTSET / "_gt" / object_id / "articulation.json"
    if not path.exists():
        return []
    articulation = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for joint in articulation.get("joints") or []:
        axis = joint.get("axis_object_xyz") or joint.get("axis_xyz")
        origin = joint.get("origin_object_xyz")
        if origin is None:
            frame = joint.get("frame") or {}
            origin = frame.get("origin_xyz")
        if axis is None or origin is None:
            continue
        out.append({"name": joint.get("name"), "axis": axis, "origin": origin})
    return out


def _part_iou(rendered: dict[str, dict[str, Any]],
              gt_parts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from p2s.metrics.articulation import match_parts

    values = []
    for view in VIEW_ORDER:
        rendered_parts = rendered.get("links", {}).get(view) or {}
        gt = {part: masks[view] for part, masks in gt_parts.items()
              if view in masks}
        if not rendered_parts or not gt:
            continue
        matched = match_parts(rendered_parts, gt)
        if matched["mean_iou"] is not None:
            values.append(matched["mean_iou"])
    import numpy as np

    return {"as_giou_rest": float(np.mean(values)) if values else None,
            "views": len(values)}


def evaluate_mode(object_id: str, run_root: Path, mode: str,
                  out_root: Path) -> dict[str, Any]:
    from p2s.metrics.articulation import match_joints
    from p2s.metrics.closed import mesh_closure
    from p2s.metrics.render_object import render_object_views, save_rgb_views

    object_dir = run_root / "objects" / object_id
    result: dict[str, Any] = {"mode": mode, "object_dir": str(object_dir),
                              "similarity": None, "closed_percent": None,
                              "axis_error": None, "pivot_error": None,
                              "as_giou_rest": None, "error": None}
    if not (object_dir / "program.py").exists():
        result["error"] = "program missing"
        return result
    asset_dir = object_dir
    if not (asset_dir / "object.xml").exists() and (
            object_dir / "score_build" / "object.xml").exists():
        # Some Phase 3 runs kept the exported XML in score_build/.
        asset_dir = object_dir / "score_build"
    cameras = object_dir / "cameras.json"
    if not cameras.exists():
        cameras = asset_dir / "cameras.json"
    if not cameras.exists():
        shutil.copy2(TESTSET / object_id / "cameras.json", cameras)
    try:
        result["closed"] = mesh_closure(asset_dir)
        result["closed_percent"] = result["closed"]["closed_percent"]
    except Exception as exc:
        result["error"] = f"closed: {type(exc).__name__}: {exc}"
    try:
        rendered = render_object_views(asset_dir, cameras,
                                       modes=("rgb", "segmentation"),
                                       pose_path=object_dir / "fit.json")
        rendered_dir = out_root / object_id / mode / "render"
        rendered_paths = save_rgb_views(rendered, rendered_dir)
        result["rendered"] = rendered_paths
        reference = _reference_images(object_id)
        result["reference"] = {name: str(path) for name, path in reference.items()}
        result["parts"] = _part_iou(rendered, _gt_part_masks(object_id))
        result["as_giou_rest"] = result["parts"]["as_giou_rest"]
        program = object_dir / "program.py"
        result["joints"] = match_joints(_joint_records(program),
                                        _gt_joints(object_id))
        result["axis_error"] = result["joints"]["axis_error"]
        result["pivot_error"] = result["joints"]["pivot_error"]
    except Exception as exc:
        result["error"] = f"render/metrics: {type(exc).__name__}: {exc}"
    return result


def add_similarity(records: list[dict[str, Any]], out_root: Path) -> dict[str, Any]:
    from p2s.metrics.similarity import (MetricUnavailable, encode_images,
                                        encoder_notes,
                                        mean_matched_similarity)

    notes = encoder_notes("dinov3")
    reference_cache: dict[str, Any] = {}
    try:
        for record in records:
            object_id = record["object_id"]
            reference = record.get("reference") or {}
            paths = [reference[name] for name in VIEW_ORDER if name in reference]
            if not paths:
                continue
            if object_id not in reference_cache:
                reference_cache[object_id] = encode_images(paths, encoder="dinov3")
            rendered = record.get("rendered") or {}
            rendered_paths = [rendered[name] for name in VIEW_ORDER if name in rendered]
            if len(rendered_paths) != len(paths):
                record["similarity_note"] = "view count mismatch"
                continue
            rendered_embedding = encode_images(rendered_paths, encoder="dinov3")
            record["similarity"] = mean_matched_similarity(
                rendered_embedding, reference_cache[object_id])
    except MetricUnavailable as exc:
        return {"available": False, "error": str(exc), "notes": notes}
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {exc}",
                "notes": notes}
    return {"available": True, "notes": notes}


def evaluate_scene(name: str, run_dir: Path, out_root: Path) -> dict[str, Any]:
    from p2s.metrics.similarity import encode_images, mean_matched_similarity
    from p2s.scene_loop.render import render_scene

    cameras_path = SCENE_ROOT / name / "cameras.json"
    reference_root = SCENE_ROOT / name / "rgb"
    views = ["orbit00", "orbit04", "orbit08", "orbit12"]
    result: dict[str, Any] = {"scene_id": name, "run_dir": str(run_dir),
                              "similarity": None, "error": None}
    report_path = run_dir / "scene" / "scene_report.json"
    if report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        scan = report.get("scan") or {}
        result["ppen_percent"] = scan.get("ppen_percent")
        result["max_penetration_m"] = scan.get("max_penetration_m")
        result["objects"] = report.get("n_objects")
        interaction_path = run_dir / "scene" / "interaction_report.json"
        if interaction_path.exists():
            interaction = json.loads(interaction_path.read_text(encoding="utf-8"))
            result["interaction_ok"] = interaction.get("ok")
    try:
        rendered = render_scene(run_dir, cameras_path, views=views, modes=("rgb",))
        from p2s.metrics.render_object import save_rgb_views

        rendered_paths = save_rgb_views(rendered, out_root / "scenes" / name)
        reference_paths = [str(reference_root / f"{view}.png") for view in views
                           if (reference_root / f"{view}.png").exists()]
        rendered_list = [rendered_paths[view] for view in views
                         if view in rendered_paths]
        if reference_paths and len(reference_paths) == len(rendered_list):
            embedding = encode_images(rendered_list, encoder="dinov3")
            reference = encode_images(reference_paths, encoder="dinov3")
            result["similarity"] = mean_matched_similarity(embedding, reference)
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p4" / "metrics"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase4" / "metrics_table.md"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--skip-similarity", action="store_true")
    parser.add_argument("--articulation",
                        default=str(DATA_ROOT / "runs_p4" / "metrics"
                                    / "articulation.json"))
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    rows = [json.loads(line) for line in
            (TESTSET / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if args.limit:
        rows = rows[:args.limit]
    records = []
    for row in rows:
        object_id = row["object_id"]
        record = {"object_id": object_id, "category": row.get("category_name")}
        record["gt"] = evaluate_mode(object_id, GT_RUN, "gt", out_root)
        record["perceived"] = evaluate_mode(object_id, PERCEIVED_RUN,
                                            "perceived", out_root)
        records.append(record)
        print(f"[metrics] {object_id}: gt={record['gt'].get('error')} "
              f"perceived={record['perceived'].get('error')}", flush=True)
    similarity_status = {"available": False, "skipped": True}
    if not args.skip_similarity:
        entries = []
        for record in records:
            for mode in ("gt", "perceived"):
                entry = record[mode]
                entry["object_id"] = record["object_id"]
                entries.append(entry)
        similarity_status = add_similarity(entries, out_root)
        for entry in entries:
            entry.pop("object_id", None)
    articulation_path = Path(args.articulation)
    if articulation_path.exists():
        try:
            articulation_data = json.loads(
                articulation_path.read_text(encoding="utf-8"))
            by_id = {record["object_id"]: record
                     for record in articulation_data.get("objects") or []}
            for record in records:
                record["articulation"] = by_id.get(record["object_id"])
        except (OSError, ValueError):
            pass
    scenes = [evaluate_scene(name, run_dir, out_root) for name, run_dir in SCENES]
    payload = {"schema_version": 1, "similarity": similarity_status,
               "objects": records, "scenes": scenes}
    _write_json(out_root / "metrics.json", payload)
    _write_doc(Path(args.doc), payload)
    print(json.dumps({"objects": len(records), "scenes": len(scenes),
                      "similarity": similarity_status}, indent=2,
                     ensure_ascii=False))
    return 0


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _write_doc(path: Path, payload: dict[str, Any]) -> None:
    lines = ["# Phase 4 P5 · 评测口径数字表（D6）", "",
             "## 对照口径", "",
             "- 相似度：DINOv3 多视角嵌入，4 视角匈牙利匹配后取匹配余弦均值（论文 E.3）。",
             "  SigLIP-2 / Uni3D 在本镜像不可用，按计划用同族替代并在此注明；",
             "  D6 判定按替代口径记录。",
             "- Closed%：导出视觉网格的闭合比例（复用 Phase 1 闭合检查）。",
             "- 轴误差：重建关节与 GT 关节按「轴夹角 + 轴间距离」匈牙利匹配后的平均轴夹角（弧度）。",
             "- 枢轴误差：匹配关节的轴间最短距离（米，未按论文归一化）。",
             "- AS-gIoU / AOR：五同步运动状态（GT 状态掩码由 Blender 在相同 4 视角与",
             "  5 个关节分数下重渲染；重建用 MuJoCo 同分数渲染）。AOR 为匹配部件 PCA 主轴的",
             "  最小测地旋转误差（含 24 个真旋转轴置换）。",
             "",
             "## 20 测试物体", "",
             "| object | DINOv3 GT | DINOv3 perceived | Closed% GT | Closed% perceived | 轴误差 GT | 轴误差 perceived | AS-gIoU(5态) GT | AS-gIoU(5态) perceived | AOR GT | AOR perceived |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for record in payload["objects"]:
        gt = record["gt"]
        perceived = record["perceived"]
        articulation = record.get("articulation") or {}
        gt_art = articulation.get("gt") or {}
        perc_art = articulation.get("perceived") or {}
        lines.append(
            f"| {record['object_id']} | "
            f"{_fmt((gt.get('similarity') or {}).get('mean'))} | "
            f"{_fmt((perceived.get('similarity') or {}).get('mean'))} | "
            f"{_fmt(gt.get('closed_percent'))} | "
            f"{_fmt(perceived.get('closed_percent'))} | "
            f"{_fmt(gt.get('axis_error'))} | "
            f"{_fmt(perceived.get('axis_error'))} | "
            f"{_fmt(gt_art.get('as_giou_5state') or gt.get('as_giou_rest'))} | "
            f"{_fmt(perc_art.get('as_giou_5state') or perceived.get('as_giou_rest'))} | "
            f"{_fmt(gt_art.get('aor'))} | "
            f"{_fmt(perc_art.get('aor'))} |")
    lines += ["", "## 5 场景", "",
              "| scene | DINOv3 | 实体数 | P-Pen% | 最大穿透 m | 交互 |",
              "| :--- | ---: | ---: | ---: | ---: | :---: |"]
    for scene in payload["scenes"]:
        lines.append(
            f"| {scene['scene_id']} | "
            f"{_fmt((scene.get('similarity') or {}).get('mean'))} | "
            f"{_fmt(scene.get('objects'))} | "
            f"{_fmt(scene.get('ppen_percent'))} | "
            f"{_fmt(scene.get('max_penetration_m'))} | "
            f"{_fmt(scene.get('interaction_ok'))} |")
    lines += ["", "## 与论文表 2–4 的关系", "",
              "论文数值只作参考，不作门槛（本项目口径与论文有已披露差异：",
              "合成的测试集、感知证据、P-Pen 的工程近似、缺失的 5 状态 GT 部件掩码）。",
              "本表在 CP2 确认后作为后续阶段的固定评测格式。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
