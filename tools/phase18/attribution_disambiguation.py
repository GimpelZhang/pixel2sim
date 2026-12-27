#!/usr/bin/env python3
"""Phase 18 P0 attribution disambiguation (design ruling 2026-12-27).

Decomposes the SAM mask-point-centroid vs GT-visible-point-centroid error
(0.86-1.87 m in CP0b) into two subsets over all 90 GT objects (off arm):

  * correctly matched: semantic_v2 assignment exists AND (predicted centre
    within Obj@25 tolerance OR per-view mask IoU > 0.5 in any GT-visible view);
  * mismatched: assigned but neither criterion holds, or unassigned.

If the error is large only in the mismatched subset -> assignment/mapping
problem (P17 falsified region); if also large in the matched subset -> SAM
mask quality / perception layer.

    tools/run.sh python tools/phase18/attribution_disambiguation.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P17 = DATA_ROOT / "runs_p17"
RUNS_P18 = DATA_ROOT / "runs_p18"
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
GT_ROOT = DATA_ROOT / "scenes_p8" / "_gt"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
DEFAULT_OUT = RUNS_P18 / "p0" / "attribution_disambiguation.json"
SCENES = [
    "robocasa_layout02_style01", "robocasa_layout03_style01",
    "robocasa_layout04_style03", "robocasa_layout05_style05",
    "robocasa_layout06_style01", "robocasa_layout07_style07",
    "robocasa_layout08_style01", "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from tools.phase17.identity_binding_audit import _gt_masks_for_scene
    from tools.phase8.gap_closure_eval import (assign_predictions_to_gt,
                                               predicted_object_boxes,
                                               scene_similarity_alignment,
                                               transform_box)

    rows: list[dict[str, Any]] = []
    for scene in SCENES:
        arm_scene = OFF_ARM / scene
        alignment = scene_similarity_alignment(
            P2_ROOT / scene / "runtime_input" / "cameras.json",
            GT_ROOT / scene / "cameras.json")
        R_rot = np.asarray(alignment["rotation"], dtype=float)
        scale = float(alignment["scale"])
        trans = np.asarray(alignment["translation"], dtype=float)

        def to_gt(p: np.ndarray) -> np.ndarray:
            return scale * (p @ R_rot.T) + trans

        gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get(
            "objects") or []
        gt_masks, gt_points = _gt_masks_for_scene(scene)
        plan = _read(arm_scene / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e
                    for e in plan.get("objects") or []}
        raw_boxes = predicted_object_boxes(arm_scene / "scene" / "scene.xml")
        predicted = {oid: transform_box(box, alignment)
                     for oid, box in raw_boxes.items()}
        assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                              version="semantic_v2")
        mapping = {str(g): [str(c) for c in comps]
                   for g, comps in (assignment.get("assignments") or {})
                   .items()}
        # load predicted masks lazily
        def pred_masks(oid: str) -> dict[str, np.ndarray]:
            d = arm_scene / "objects" / oid / "evidence" / "mask"
            out = {}
            if d.is_dir():
                for p in sorted(d.glob("*.npy")):
                    try:
                        out[p.stem] = np.asarray(np.load(p), dtype=bool)
                    except (OSError, ValueError):
                        pass
            return out

        for obj in gt_objects:
            gid = str(obj["id"])
            comps = mapping.get(gid) or []
            oid = comps[0] if comps else None
            # GT visible points centroid
            gt_pts_list = [p for p in (gt_points.get(gid) or {}).values()
                           if len(p)]
            gt_centroid = (np.concatenate(gt_pts_list, axis=0).mean(axis=0)
                           if gt_pts_list else None)
            # runtime observed points centroid (aligned to GT frame)
            sam_centroid_gt = None
            if oid:
                ev_masks = pred_masks(oid)
                cams_doc = _read(arm_scene / "objects" / oid / "cameras.json")
                views = {str(v["name"]): v
                         for v in cams_doc.get("views") or []}
                depth_dir = arm_scene / "objects" / oid / "evidence" / "depth"
                chunks = []
                for vn, mk in ev_masks.items():
                    if int(mk.sum()) < 64 or vn not in views:
                        continue
                    dp = depth_dir / f"{vn}.npy"
                    if not dp.exists():
                        continue
                    dm = np.asarray(np.load(dp), dtype=np.float64)
                    ys, xs = np.nonzero(mk & np.isfinite(dm) & (dm > 1e-6))
                    if len(xs) == 0:
                        continue
                    view = views[vn]
                    k = np.asarray(view["K"], dtype=float)
                    t = np.asarray(view["T_world_to_cam"], dtype=float)
                    z = dm[ys, xs]
                    px = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
                    py = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
                    cam = np.stack([px, py, z], axis=1)
                    world = (cam - t[:3, 3]) @ t[:3, :3]
                    chunks.append(world)
                if chunks:
                    sam_raw = np.concatenate(chunks, axis=0).mean(axis=0)
                    sam_centroid_gt = to_gt(sam_raw.reshape(1, 3))[0]
            # match criterion
            center_ok = False
            mask_iou_ok = False
            if oid and oid in predicted:
                gt_c = np.asarray(obj.get("center")
                                  if obj.get("center") is not None else
                                  ((np.asarray(obj["bbox_min"])
                                    + np.asarray(obj["bbox_max"])) / 2.0),
                                  dtype=float)
                pred_c = np.asarray(predicted[oid]["center"], dtype=float)
                tol = max(0.25 * float(obj.get("diagonal")
                                       or np.linalg.norm(
                                           np.asarray(obj["bbox_max"])
                                           - np.asarray(obj["bbox_min"]))),
                          0.10)
                center_ok = bool(np.linalg.norm(pred_c - gt_c) <= tol)
                pm = pred_masks(oid)
                gt_m = gt_masks.get(gid) or {}
                best_iou = 0.0
                for vn, gmask in gt_m.items():
                    if not np.asarray(gmask).any():
                        continue
                    p = pm.get(vn)
                    if p is None:
                        continue
                    inter = int(np.count_nonzero(p & gmask))
                    union = int(np.count_nonzero(p | gmask))
                    if union:
                        best_iou = max(best_iou, inter / union)
                mask_iou_ok = bool(best_iou > 0.5)
            correctly_matched = bool(oid and (center_ok or mask_iou_ok))
            centroid_err = None
            if sam_centroid_gt is not None and gt_centroid is not None:
                centroid_err = float(np.linalg.norm(
                    sam_centroid_gt - gt_centroid))
            rows.append({
                "scene_id": scene, "gt_id": gid,
                "mapped_object": oid,
                "correctly_matched": correctly_matched,
                "center_within_tolerance": bool(center_ok),
                "mask_iou_gt_0p5": bool(mask_iou_ok),
                "sam_mask_point_centroid_minus_gt_visible_points_m":
                    centroid_err,
            })
    matched = [r for r in rows if r["correctly_matched"]
               and r["sam_mask_point_centroid_minus_gt_visible_points_m"]
               is not None]
    mismatched = [r for r in rows if not r["correctly_matched"]
                  and r["sam_mask_point_centroid_minus_gt_visible_points_m"]
                  is not None]

    def _stats(vals: list[dict[str, Any]]) -> dict[str, Any]:
        errs = [float(r["sam_mask_point_centroid_minus_gt_visible_points_m"])
                for r in vals]
        return {
            "n": len(errs),
            "median_m": float(np.median(errs)) if errs else None,
            "mean_m": float(np.mean(errs)) if errs else None,
            "p90_m": float(np.percentile(errs, 90)) if errs else None,
        }

    ms = _stats(matched)
    xs = _stats(mismatched)
    if ms["median_m"] is None or xs["median_m"] is None:
        verdict = "insufficient_data"
    elif ms["median_m"] < 0.5 and xs["median_m"] >= 0.5:
        verdict = "assignment_or_mapping_problem"
    elif ms["median_m"] >= 0.5:
        verdict = "sam_mask_quality_or_perception_problem"
    else:
        verdict = "mixed"
    payload = {
        "stage": "phase18_p0_attribution_disambiguation",
        "generated_at": _now(),
        "definition": (
            "SAM mask point centroid (runtime masked depth points, aligned) "
            "vs GT visible points centroid (GT depth back-projection into GT "
            "boxes); matched subset = semantic_v2 assignment exists AND "
            "(centre within Obj@25 tolerance OR any-view mask IoU > 0.5)"),
        "rows_total": len(rows),
        "n_correctly_matched": len(matched),
        "n_mismatched": len(mismatched),
        "correctly_matched_subset": ms,
        "mismatched_subset": xs,
        "verdict": verdict,
        "rows": rows,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in (
        "rows_total", "n_correctly_matched", "n_mismatched",
        "correctly_matched_subset", "mismatched_subset", "verdict")},
        indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
