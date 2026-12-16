#!/usr/bin/env python3
"""Phase 5 P3/E4 fixture size fidelity (CP2 definition).

GT fixture instances are split by physical root body (``fixture_boxes.json``
``instances``), restricted to groups named in the scene plan.  Each predicted
fixture (non-free object world AABB from the integrated scene) is matched to
all GT instances of that scene by bbox IoU; one-to-one greedy matching accepts
pairs with IoU >= 0.3.  The size error of a matched pair is the maximum of the
three side relative errors; the reported statistic is the median over matched
pairs.  Unmatched predictions / GT instances are recorded (coverage).

    tools/run.sh python tools/phase5/fixture_fidelity_eval.py \
        --run-set hybrid_final \
        --out /mnt/E/pixel2sim/runs_p5/fixture_baseline_hybrid_final_v2.json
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
MATCH_IOU_MIN = 0.3
RUN_SETS = {
    "hybrid_final": {
        scene: DATA_ROOT / "runs_p4" / "hybrid" / "hybrid_final" / scene
        for scene in [
            "robocasa_layout02_style01", "robocasa_layout04_style03",
            "robocasa_layout05_style05", "robocasa_layout07_style07",
            "robocasa_layout09_style09",
        ]
    },
    "phase3_delivered": {
        "robocasa_layout02_style01": DATA_ROOT / "runs_p3" / "p8_scene_relax" / "robocasa_layout02_style01",
        "robocasa_layout04_style03": DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout04_style03",
        "robocasa_layout05_style05": DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout05_style05",
        "robocasa_layout07_style07": DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout07_style07",
        "robocasa_layout09_style09": DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout09_style09",
    },
}


def box_iou_3d(a_min: np.ndarray, a_max: np.ndarray,
               b_min: np.ndarray, b_max: np.ndarray) -> float:
    lo = np.maximum(a_min, b_min)
    hi = np.minimum(a_max, b_max)
    inter = float(np.prod(np.maximum(0.0, hi - lo)))
    va = float(np.prod(np.maximum(0.0, a_max - a_min)))
    vb = float(np.prod(np.maximum(0.0, b_max - b_min)))
    union = va + vb - inter
    return inter / union if union > 1e-12 else 0.0


def match_scene(predicted: dict[str, np.ndarray],
                gt_instances: list[dict[str, Any]],
                *, iou_min: float = MATCH_IOU_MIN) -> dict[str, Any]:
    pairs = []
    for pred_id, pred_box in predicted.items():
        pred_min = box_min(pred_box)
        pred_max = box_max(pred_box)
        for inst in gt_instances:
            gt_min = np.asarray(inst["min"], dtype=float)
            gt_max = np.asarray(inst["max"], dtype=float)
            iou = box_iou_3d(pred_min, pred_max, gt_min, gt_max)
            if iou >= iou_min:
                pairs.append((iou, pred_id, inst["instance_id"]))
    pairs.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_pred = set()
    used_gt = set()
    matches = []
    for iou, pred_id, gt_id in pairs:
        if pred_id in used_pred or gt_id in used_gt:
            continue
        used_pred.add(pred_id)
        used_gt.add(gt_id)
        matches.append({"pred_id": pred_id, "gt_instance_id": gt_id, "iou": iou})
    return {"matches": matches,
            "unmatched_pred": sorted(set(predicted) - used_pred),
            "unmatched_gt": sorted({inst["instance_id"] for inst in gt_instances}
                                   - used_gt)}


def box_min(box: Any) -> np.ndarray:
    if isinstance(box, dict):
        return np.asarray(box["min"], dtype=float)
    return np.asarray(box, dtype=float)[:3]


def box_max(box: Any) -> np.ndarray:
    if isinstance(box, dict):
        return np.asarray(box["max"], dtype=float)
    return np.asarray(box, dtype=float)[3:]


def evaluate_scene(scene_dir: Path, scene_id: str) -> dict[str, Any]:
    from p2s.scene_loop.inventory import built_entities

    plan = json.loads((SCENE_ROOT / scene_id / "plan.json").read_text(encoding="utf-8"))
    free = {entry["object_id"] for entry in plan.get("objects") or []
            if entry.get("free")}
    planned_groups = {entry["object_id"] for entry in plan.get("objects") or []
                      if not entry.get("free")}
    gt_payload = json.loads((SCENE_ROOT / "_gt" / scene_id / "fixture_boxes.json")
                            .read_text(encoding="utf-8"))
    gt_instances = [inst for inst in gt_payload.get("instances") or []
                    if inst.get("group") in planned_groups]
    built = built_entities(scene_dir)
    predicted: dict[str, dict[str, Any]] = {}
    for object_id in built:
        if object_id in free:
            continue
        predicted[object_id] = query_world_box(scene_dir, object_id)
    matched = match_scene(
        {key: value for key, value in predicted.items() if value is not None},
        gt_instances)
    gt_by_id = {inst["instance_id"]: inst for inst in gt_instances}
    pred_by_id = predicted
    rows = []
    errors = []
    for match in matched["matches"]:
        gt = gt_by_id[match["gt_instance_id"]]
        pred_box = pred_by_id[match["pred_id"]]
        pred_size = np.asarray(pred_box["max"]) - np.asarray(pred_box["min"])
        gt_size = np.asarray(gt["size"], dtype=float)
        side_errors = [abs(float(pred_size[i]) - float(gt_size[i])) /
                       max(float(gt_size[i]), 1e-6) for i in range(3)]
        error = max(side_errors)
        errors.append(error)
        rows.append({
            "scene_id": scene_id, "pred_id": match["pred_id"],
            "gt_instance_id": match["gt_instance_id"], "iou": match["iou"],
            "pred_size": pred_size.tolist(), "gt_size": gt_size.tolist(),
            "side_errors": side_errors, "max_side_relative_error": error,
        })
    # Diagnostic column (CP2 approved, not part of E4 decision): match each
    # predicted fixture to the nearest GT instance center with compatible
    # category text, ignoring the IoU gate.
    plan_categories = {entry["object_id"]: str(entry.get("category") or "").lower()
                       for entry in plan.get("objects") or []}

    def compatible(first: str, second: str) -> bool:
        tokens_a = {token for token in first.replace("_", " ").split()
                    if len(token) >= 3}
        tokens_b = {token for token in second.replace("_", " ").split()
                    if len(token) >= 3}
        return not tokens_a or not tokens_b or bool(tokens_a & tokens_b)

    diagnostic_errors = []
    diagnostic_rows = []
    for object_id, pred_box in sorted(predicted.items()):
        if pred_box is None:
            continue
        pred_center = 0.5 * (np.asarray(pred_box["min"]) +
                             np.asarray(pred_box["max"]))
        pred_size = np.asarray(pred_box["max"]) - np.asarray(pred_box["min"])
        pred_category = plan_categories.get(object_id, "")
        candidates = [inst for inst in gt_instances
                      if compatible(pred_category,
                                    plan_categories.get(inst.get("group"), ""))]
        if not candidates:
            candidates = gt_instances
        if not candidates:
            continue
        nearest = min(candidates, key=lambda inst: float(np.linalg.norm(
            np.asarray(inst["center"], dtype=float) - pred_center)))
        gt_size = np.asarray(nearest["size"], dtype=float)
        error = max(abs(float(pred_size[i]) - float(gt_size[i])) /
                    max(float(gt_size[i]), 1e-6) for i in range(3))
        diagnostic_errors.append(error)
        diagnostic_rows.append({
            "pred_id": object_id, "gt_instance_id": nearest["instance_id"],
            "center_distance_m": float(np.linalg.norm(
                np.asarray(nearest["center"], dtype=float) - pred_center)),
            "pred_size": pred_size.tolist(), "gt_size": gt_size.tolist(),
            "max_side_relative_error": error,
        })
    return {"scene_id": scene_id, "gt_instances": len(gt_instances),
            "predicted_fixtures": len(predicted),
            "matched_pairs": len(rows),
            "unmatched_pred": matched["unmatched_pred"],
            "unmatched_gt": matched["unmatched_gt"],
            "rows": rows,
            "median_size_error": median(errors) if errors else None,
            "diagnostic_center_match": {
                "note": "diagnostic only, nearest GT instance center + category "
                        "token compatibility, not used for E4 decision",
                "pairs": diagnostic_rows,
                "median_size_error": (median(diagnostic_errors)
                                      if diagnostic_errors else None)},
            }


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-set", default="hybrid_final", choices=sorted(RUN_SETS))
    parser.add_argument("--out", required=True)
    parser.add_argument("--run-root", default=None,
                        help="optional new run root with <scene>/scene/scene.xml")
    args = parser.parse_args(argv)
    if args.run_root:
        run_dirs = {scene: Path(args.run_root) / scene
                    for scene in RUN_SETS["hybrid_final"]}
        run_set = args.run_root
    else:
        run_dirs = RUN_SETS[args.run_set]
        run_set = args.run_set
    scenes = []
    all_errors = []
    all_rows = []
    for scene_id, run_dir in sorted(run_dirs.items()):
        if not (run_dir / "scene" / "scene.xml").exists():
            scenes.append({"scene_id": scene_id, "error": "missing scene.xml"})
            continue
        result = evaluate_scene(run_dir, scene_id)
        scenes.append({key: value for key, value in result.items() if key != "rows"})
        all_rows.extend(result["rows"])
        all_errors.extend(row["max_side_relative_error"] for row in result["rows"])
        print(f"[fixture] {scene_id}: matched {result['matched_pairs']}/"
              f"{result['predicted_fixtures']} pred, "
              f"{result['gt_instances']} gt, median="
              f"{result['median_size_error']}", flush=True)
    diag_errors = []
    for scene in scenes:
        pairs = ((scene.get("diagnostic_center_match") or {}).get("pairs") or [])
        diag_errors.extend(pair["max_side_relative_error"] for pair in pairs)
    payload = {
        "schema_version": 2, "run_set": run_set,
        "match_definition": "bbox IoU nearest GT instance, IoU>=0.3, greedy one-to-one",
        "iou_min": MATCH_IOU_MIN,
        "small_sample_note": ("matched pairs < 5: median is annotated only and "
                              "not used for before/after verdict"),
        "diagnostic_center_match_median": (median(diag_errors)
                                           if diag_errors else None),
        "diagnostic_center_match_pairs": len(diag_errors),
        "scenes": scenes,
        "total_predicted_fixtures": sum(s.get("predicted_fixtures", 0) for s in scenes),
        "total_gt_instances": sum(s.get("gt_instances", 0) for s in scenes),
        "total_matched_pairs": sum(s.get("matched_pairs", 0) for s in scenes),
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
        "total_matched_pairs", "median_size_error", "mean_size_error")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
