#!/usr/bin/env python3
"""Phase 6 P1: fixture position/size fidelity (CP2 definition).

Uses the CP2 approval口径 unchanged: each non-free predicted fixture in a run
scene.xml is matched one-to-one (greedy by bbox IoU) to GT fixture instances of
the planned groups (``scenes_p3/_gt/<scene>/fixture_boxes.json``); IoU >= 0.3.
Matched-pair size error = max relative error over the three sides; the
reported statistic is the median over matched pairs (pairs < 5 annotated only).
Coverage = matched pairs / predicted fixtures, with absolute matched count.

    tools/run.sh python tools/phase6/fixture_fidelity_eval.py \
        --run-root /mnt/E/pixel2sim/runs_p6/p1_fixed \
        --out /mnt/E/pixel2sim/runs_p6/p1_fixed/eval.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENE_ROOT = DATA_ROOT / "scenes_p3"
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]
MATCH_IOU_MIN = 0.3


def box_min(box: Any) -> np.ndarray:
    if isinstance(box, dict):
        return np.asarray(box["min"], dtype=float)
    return np.asarray(box, dtype=float)[:3]


def box_max(box: Any) -> np.ndarray:
    if isinstance(box, dict):
        return np.asarray(box["max"], dtype=float)
    return np.asarray(box, dtype=float)[3:]


def box_iou_3d(a_min: np.ndarray, a_max: np.ndarray,
               b_min: np.ndarray, b_max: np.ndarray) -> float:
    lo = np.maximum(a_min, b_min)
    hi = np.minimum(a_max, b_max)
    inter = float(np.prod(np.maximum(0.0, hi - lo)))
    va = float(np.prod(np.maximum(0.0, a_max - a_min)))
    vb = float(np.prod(np.maximum(0.0, b_max - b_min)))
    union = va + vb - inter
    return inter / union if union > 1e-12 else 0.0


def query_world_box(scene_dir: Path, object_id: str) -> dict[str, Any] | None:
    import mujoco

    xml = scene_dir / "scene" / "scene.xml"
    model = mujoco.MjModel.from_xml_path(str(xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    lo = np.full(3, float("inf"))
    hi = np.full(3, float("-inf"))
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if "__" not in name or name.split("__", 1)[0] != object_id:
            continue
        aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
        local_lo = aabb[:3] - aabb[3:]
        local_hi = aabb[:3] + aabb[3:]
        corners = np.asarray([[x, y, z] for x in (local_lo[0], local_hi[0])
                              for y in (local_lo[1], local_hi[1])
                              for z in (local_lo[2], local_hi[2])])
        rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id])
        lo = np.minimum(lo, world.min(axis=0))
        hi = np.maximum(hi, world.max(axis=0))
    if not np.isfinite(lo).all():
        return None
    return {"min": lo.tolist(), "max": hi.tolist()}


def built_entities(run_dir: Path) -> dict[str, Any]:
    import mujoco

    xml = run_dir / "scene" / "scene.xml"
    model = mujoco.MjModel.from_xml_path(str(xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    out: dict[str, Any] = {}
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if "__" not in name:
            continue
        object_id = name.split("__", 1)[0]
        aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
        local_lo = aabb[:3] - aabb[3:]
        local_hi = aabb[:3] + aabb[3:]
        corners = np.asarray([[x, y, z] for x in (local_lo[0], local_hi[0])
                              for y in (local_lo[1], local_hi[1])
                              for z in (local_lo[2], local_hi[2])])
        rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id])
        if object_id not in out:
            out[object_id] = {"min": world.min(axis=0), "max": world.max(axis=0)}
        else:
            out[object_id]["min"] = np.minimum(out[object_id]["min"], world.min(axis=0))
            out[object_id]["max"] = np.maximum(out[object_id]["max"], world.max(axis=0))
    return out


def evaluate_scene(run_dir: Path, scene_id: str) -> dict[str, Any]:
    plan = json.loads((SCENE_ROOT / scene_id / "plan.json").read_text(encoding="utf-8"))
    free = {str(entry["object_id"]) for entry in plan.get("objects") or []
            if entry.get("free")}
    planned_groups = {str(entry["object_id"]) for entry in plan.get("objects") or []
                      if not entry.get("free")}
    gt_payload = json.loads((SCENE_ROOT / "_gt" / scene_id / "fixture_boxes.json")
                            .read_text(encoding="utf-8"))
    gt_instances = [inst for inst in gt_payload.get("instances") or []
                    if inst.get("group") in planned_groups]
    built = built_entities(run_dir)
    predicted = {object_id: box for object_id, box in built.items()
                 if object_id not in free}
    pairs = []
    for pred_id, pred_box in predicted.items():
        for inst in gt_instances:
            iou = box_iou_3d(box_min(pred_box), box_max(pred_box),
                             np.asarray(inst["min"], dtype=float),
                             np.asarray(inst["max"], dtype=float))
            if iou >= MATCH_IOU_MIN:
                pairs.append((iou, pred_id, inst["instance_id"]))
    pairs.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_pred = set()
    used_gt = set()
    rows = []
    errors = []
    gt_by_id = {inst["instance_id"]: inst for inst in gt_instances}
    for iou, pred_id, gt_id in pairs:
        if pred_id in used_pred or gt_id in used_gt:
            continue
        used_pred.add(pred_id)
        used_gt.add(gt_id)
        pred_size = (box_max(predicted[pred_id]) - box_min(predicted[pred_id]))
        gt_size = np.asarray(gt_by_id[gt_id]["size"], dtype=float)
        side_errors = [abs(float(pred_size[i]) - float(gt_size[i])) /
                       max(float(gt_size[i]), 1e-6) for i in range(3)]
        error = max(side_errors)
        errors.append(error)
        rows.append({"scene_id": scene_id, "pred_id": pred_id,
                     "gt_instance_id": gt_id, "iou": iou,
                     "pred_size": pred_size.tolist(), "gt_size": gt_size.tolist(),
                     "side_errors": side_errors,
                     "max_side_relative_error": error})
    return {
        "scene_id": scene_id,
        "predicted_fixtures": len(predicted),
        "gt_instances": len(gt_instances),
        "matched_pairs": len(rows),
        "coverage": (len(rows) / len(predicted)) if predicted else 0.0,
        "unmatched_pred": sorted(set(predicted) - used_pred),
        "unmatched_gt": sorted(set(gt_by_id) - used_gt),
        "rows": rows,
        "median_size_error": median(errors) if errors else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True,
                        help="directory containing <scene>/scene/scene.xml")
    parser.add_argument("--out", required=True)
    parser.add_argument("--scenes", default=",".join(SCENES))
    args = parser.parse_args(argv)
    run_root = Path(args.run_root)
    scenes = []
    all_rows = []
    all_errors = []
    for scene_id in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        run_dir = run_root / scene_id
        if not (run_dir / "scene" / "scene.xml").exists():
            scenes.append({"scene_id": scene_id, "error": "missing scene.xml"})
            continue
        result = evaluate_scene(run_dir, scene_id)
        scenes.append({key: value for key, value in result.items() if key != "rows"})
        all_rows.extend(result["rows"])
        all_errors.extend(row["max_side_relative_error"] for row in result["rows"])
        print(f"[fixture] {scene_id}: matched {result['matched_pairs']}/"
              f"{result['predicted_fixtures']} pred, {result['gt_instances']} gt, "
              f"coverage={result['coverage']:.3f}, median="
              f"{result['median_size_error']}", flush=True)
    total_pred = sum(scene.get("predicted_fixtures", 0) for scene in scenes)
    total_gt = sum(scene.get("gt_instances", 0) for scene in scenes)
    total_matched = sum(scene.get("matched_pairs", 0) for scene in scenes)
    payload = {
        "schema_version": 1,
        "run_root": str(run_root),
        "match_definition": ("bbox IoU greedy one-to-one, segment-group planned "
                             "instances, IoU >= 0.3 (CP2 approved definition)"),
        "iou_min": MATCH_IOU_MIN,
        "small_sample_note": ("matched pairs < 5: median is annotated only and "
                              "not used for before/after verdict"),
        "scenes": scenes,
        "total_predicted_fixtures": total_pred,
        "total_gt_instances": total_gt,
        "total_matched_pairs": total_matched,
        "coverage": (total_matched / total_pred) if total_pred else None,
        "median_size_error": median(all_errors) if all_errors else None,
        "mean_size_error": (sum(all_errors) / len(all_errors)) if all_errors else None,
        "rows": all_rows,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps({key: payload[key] for key in (
        "total_predicted_fixtures", "total_gt_instances",
        "total_matched_pairs", "coverage", "median_size_error",
        "mean_size_error")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
