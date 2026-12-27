#!/usr/bin/env python3
"""Phase 19 P0-2: ARM2 decomposition (mask-term failure attribution).

Zero model calls, evaluation-side only.

ARM2 arm (same construction as gap_budget arm2): runtime SAM masks (off arm
evidence/mask) + GT depth/GT cameras + 5/95 robust simple box + frozen
semantic_v2 assignment + Obj@25%.  Expected 20/90 (P18 evidence anchor).

Four-item decomposition of the ARM2 failures (mutually exclusive, priority
order shown; every raw condition is also reported non-exclusively):

  1 no_plan_link          no _plan_to_gt_mapping plan object for this GT
  2 empty_mask            attributed SAM masks have zero pixels / no non-empty view
  3 same_class_bleed      attributed object is in a same-class adjacent bleed
                          pair (2 cm voxel IoU > 0.25; see bleed_pairs.py)
  4 cross_class_bleed     attributed object is in a cross-class adjacent bleed
                          pair (IoU > 0.25) OR >= 0.25 of its SAM cloud points
                          fall inside a different-class GT box
  5 low_recall            pixel recall vs GT visible mask < 0.5 OR non-empty
                          SAM views < 0.5 x GT visible views
  6 non_bleed_centroid_offset  SAM cloud centroid vs GT visible centroid error
                          > Obj@25 tolerance
  7 other                 remaining failures

Two sensitivity columns (same assignment / criterion):
  * pure_sam_nonempty_views : baseline ARM2 (only non-empty SAM mask views)
  * empty_view_fallback_depth_region : empty/missing SAM mask views replaced by
    the per-view depth_region mask (recheck convention, 80th percentile).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    OFF_ARM, P0_OUT, SCENES, VOXEL_M, backproject_masks,
    depth_region_mask, gt_by_id, gt_center, gt_depths, gt_diag, gt_masks_points,
    gt_tol, gt_views, load_sam_masks, mapping0, now, plan_map, read_json,
    robust_box, robust_box_center, voxel_keys, write_json,
)

IOU_THRESHOLD = 0.25
RECALL_MIN = 0.5
CROSS_CONTAMINATION_MIN = 0.25
MIN_BOX_POINTS = 32


def _box_from_points(points: np.ndarray) -> dict[str, Any] | None:
    rb = robust_box(points, min_points=MIN_BOX_POINTS)
    if rb is None:
        return None
    lo, hi = rb
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist()}


def _evaluate_arm2(scene: str, pmap: dict[str, Any],
                   gt_objs: list[dict[str, Any]],
                   preds: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import assign_predictions_to_gt
    if not preds:
        return {"passed": {}, "merged": {}}
    assignment = assign_predictions_to_gt(gt_objs, preds, pmap,
                                          version="semantic_v2")
    merged = assignment["merged"]
    passed = {}
    for gt in gt_objs:
        gid = str(gt["id"])
        row = merged.get(gid)
        ok = False
        if row and row.get("center") is not None:
            ok = float(np.linalg.norm(
                np.asarray(row["center"], float) - gt_center(gt))) <= gt_tol(gt)
        passed[gid] = bool(ok)
    return {"passed": passed, "merged": merged}


def _cloud_points(oid: str, scene: str, depths: dict[str, np.ndarray],
                  views: dict[str, dict[str, Any]]
                  ) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    masks = load_sam_masks(scene, oid, OFF_ARM)
    per_view = backproject_masks(masks, depths, views)
    pts = (np.concatenate(list(per_view.values()), axis=0)
           if per_view else np.zeros((0, 3)))
    return masks, pts


def compute(out_path: Path | None = None) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import _category_compatible

    bleed_doc = read_json(P0_OUT / "bleed_pairs.json")
    bleed_rows = bleed_doc.get("rows") or []
    same_bleed_map: dict[tuple[str, str], float] = {}
    cross_bleed_map: dict[tuple[str, str], float] = {}
    for pair in bleed_rows:
        sc = pair["scene_id"]
        oa, ob = pair["object_a"], pair["object_b"]
        iou = float(pair.get("voxel_iou") or 0.0)
        if pair.get("pair_class") == "same_class":
            if iou > IOU_THRESHOLD:
                for oid in (oa, ob):
                    same_bleed_map[(sc, oid)] = max(
                        same_bleed_map.get((sc, oid), 0.0), iou)
        else:
            if iou > IOU_THRESHOLD:
                for oid in (oa, ob):
                    cross_bleed_map[(sc, oid)] = max(
                        cross_bleed_map.get((sc, oid), 0.0), iou)

    rows: list[dict[str, Any]] = []
    per_scene: dict[str, Any] = {}
    all_arm2_passed: dict[str, bool] = {}
    pure_sam_total = 0
    fallback_total = 0
    for scene in SCENES:
        pmap = plan_map(scene)
        gt_objs = gt_by_id(scene)
        mapping = mapping0(scene, pmap)
        depths = gt_depths(scene)
        views = gt_views(scene)
        gt_masks, gt_points = gt_masks_points(scene)

        clouds: dict[str, np.ndarray] = {}
        clouds_fallback: dict[str, np.ndarray] = {}
        masks_by_oid: dict[str, dict[str, np.ndarray]] = {}
        mask_stats: dict[str, dict[str, Any]] = {}
        preds: dict[str, dict[str, Any]] = {}
        preds_fallback: dict[str, dict[str, Any]] = {}
        for oid in sorted(pmap):
            masks, pts = _cloud_points(oid, scene, depths, views)
            masks_by_oid[oid] = masks
            clouds[oid] = pts
            ne = sum(1 for m in masks.values() if bool(m.any()))
            pix = int(sum(int(m.sum()) for m in masks.values()))
            mask_stats[oid] = {"n_views": len(masks), "n_nonempty_views": ne,
                               "n_pixels": pix}
            box = _box_from_points(pts)
            if box is not None:
                preds[oid] = box
            # sensitivity: replace empty/missing mask views by depth_region
            per_view_fb: list[np.ndarray] = []
            from p2s.measurement.carving import backproject_view
            for vname in sorted(depths):
                view = views.get(vname)
                if view is None:
                    continue
                depth = depths[vname]
                m = masks.get(vname)
                if m is not None and bool(m.any()):
                    use = m
                else:
                    use = depth_region_mask(depth, percentile=80.0)
                valid = np.asarray(use, dtype=bool) & np.isfinite(depth) & (depth > 1e-6)
                if not valid.any():
                    continue
                p = backproject_view(valid, depth, view)
                p = p[np.isfinite(p).all(axis=1)]
                if len(p):
                    per_view_fb.append(p)
            pts_fb = (np.concatenate(per_view_fb, axis=0)
                      if per_view_fb else np.zeros((0, 3)))
            clouds_fallback[oid] = pts_fb
            box_fb = _box_from_points(pts_fb)
            if box_fb is not None:
                preds_fallback[oid] = box_fb

        ev_pure = _evaluate_arm2(scene, pmap, list(gt_objs.values()), preds)
        ev_fb = _evaluate_arm2(scene, pmap, list(gt_objs.values()),
                               preds_fallback)
        pure_scene_pass = sum(1 for v in ev_pure["passed"].values() if v)
        fb_scene_pass = sum(1 for v in ev_fb["passed"].values() if v)
        pure_sam_total += pure_scene_pass
        fallback_total += fb_scene_pass
        all_arm2_passed.update({f"{scene}::{g}": v
                                for g, v in ev_pure["passed"].items()})

        # per-GT attribution
        for gid, gt in sorted(gt_objs.items()):
            gc = gt_center(gt)
            tol = gt_tol(gt)
            # GT visible mask / points / visible views
            gt_m = gt_masks.get(gid) or {}
            gt_vis_views = sum(1 for m in gt_m.values() if bool(np.asarray(m).any()))
            pts_list = [p for p in (gt_points.get(gid) or {}).values() if len(p)]
            gt_vis_pts = (np.concatenate(pts_list, axis=0) if pts_list
                          else np.zeros((0, 3)))
            gt_centroid = (gt_vis_pts.mean(axis=0)
                           if len(gt_vis_pts) else None)
            simple_center = robust_box_center(gt_vis_pts)
            arm1_good = bool(simple_center is not None
                             and float(np.linalg.norm(simple_center - gc)) <= tol)
            arm2_pass = bool(ev_pure["passed"].get(gid, False))
            arm2_fb_pass = bool(ev_fb["passed"].get(gid, False))
            mapped_oids = sorted(p for p, g in mapping.items() if g == gid)
            # attributed object: mapped object with nearest cloud centroid;
            # ties by id.  None if no mapping.
            oid = None
            if mapped_oids:
                def _attrib_key(p: str) -> tuple[float, str]:
                    pts = clouds.get(p)
                    if pts is None or len(pts) == 0:
                        return (float("inf"), p)
                    c = pts.mean(axis=0)
                    return (float(np.linalg.norm(c - gc)), p)
                oid = sorted(mapped_oids, key=_attrib_key)[0]

            masks = masks_by_oid.get(oid, {}) if oid else {}
            cloud = clouds.get(oid, np.zeros((0, 3))) if oid else np.zeros((0, 3))
            ms = mask_stats.get(oid, {}) if oid else {}
            # pixel recall vs GT visible mask
            inter_pix = 0
            gt_pix = 0
            for vname, gm in gt_m.items():
                gm_b = np.asarray(gm, dtype=bool)
                if not gm_b.any():
                    continue
                gt_pix += int(gm_b.sum())
                sm = masks.get(vname)
                if sm is not None and sm.shape == gm_b.shape:
                    inter_pix += int((sm & gm_b).sum())
            pixel_recall = (float(inter_pix / gt_pix) if gt_pix else None)
            ne_views = int(ms.get("n_nonempty_views") or 0)
            view_ratio = (float(ne_views / gt_vis_views)
                          if gt_vis_views else None)
            # cloud centroid error
            sam_centroid = cloud.mean(axis=0) if len(cloud) else None
            centroid_err = (
                float(np.linalg.norm(sam_centroid - gt_centroid))
                if sam_centroid is not None and gt_centroid is not None
                else None)
            # cross-class contamination fraction: max fraction of the cloud
            # inside another GT box of a different (incompatible) class
            cross_contam = 0.0
            same_contam = 0.0
            if oid and len(cloud):
                own_gt = gt
                for other_gid, other_gt in gt_objs.items():
                    if other_gid == gid:
                        continue
                    lo = np.asarray(other_gt["bbox_min"], dtype=float)
                    hi = np.asarray(other_gt["bbox_max"], dtype=float)
                    inside = np.all((cloud >= lo) & (cloud <= hi), axis=1)
                    frac = float(inside.mean()) if len(inside) else 0.0
                    if frac == 0.0:
                        continue
                    same = bool(
                        _category_compatible(pmap.get(oid), oid, other_gt)
                        and _category_compatible(
                            {"category": other_gt.get("category")},
                            other_gid, own_gt))
                    if same:
                        same_contam = max(same_contam, frac)
                    else:
                        cross_contam = max(cross_contam, frac)
            same_bleed = (scene, oid) in same_bleed_map if oid else False
            cross_bleed = ((scene, oid) in cross_bleed_map if oid else False)
            low_recall = bool(
                oid is not None and (
                    ne_views == 0
                    or (pixel_recall is not None and pixel_recall < RECALL_MIN)
                    or (view_ratio is not None and view_ratio < RECALL_MIN)))
            if oid is None:
                bucket = "no_plan_link"
            elif ne_views == 0 or int(ms.get("n_pixels") or 0) == 0:
                bucket = "empty_mask"
            elif same_bleed:
                bucket = "same_class_bleed"
            elif cross_bleed or cross_contam >= CROSS_CONTAMINATION_MIN:
                bucket = "cross_class_bleed"
            elif low_recall:
                bucket = "low_recall"
            elif centroid_err is not None and centroid_err > tol:
                bucket = "non_bleed_centroid_offset"
            else:
                bucket = "other"
            rows.append({
                "scene_id": scene, "gt_id": gid,
                "category": gt.get("category"),
                "free": bool(gt.get("free")),
                "tol_m": float(tol),
                "attributed_oid": oid,
                "mapped_oids": mapped_oids,
                "arm1_good": arm1_good,
                "arm2_pass": arm2_pass,
                "arm2_fallback_pass": arm2_fb_pass,
                "sam_n_views": ms.get("n_views"),
                "sam_n_nonempty_views": ms.get("n_nonempty_views"),
                "sam_n_pixels": ms.get("n_pixels"),
                "gt_visible_views": gt_vis_views,
                "nonempty_view_ratio": view_ratio,
                "pixel_recall_vs_gt_visible": pixel_recall,
                "sam_centroid_err_m": centroid_err,
                "same_class_bleed": bool(same_bleed),
                "same_class_bleed_iou": same_bleed_map.get((scene, oid))
                if oid else None,
                "cross_class_bleed_pair": bool(cross_bleed),
                "cross_class_contamination_fraction": cross_contam,
                "same_class_contamination_fraction": same_contam,
                "n_cloud_points": int(len(cloud)),
                "conditions": {
                    "empty_mask": bool(oid is not None and (
                        ne_views == 0 or int(ms.get("n_pixels") or 0) == 0)),
                    "low_recall": low_recall,
                    "same_class_bleed": bool(same_bleed),
                    "cross_class_bleed": bool(
                        cross_bleed or cross_contam >= CROSS_CONTAMINATION_MIN),
                    "non_bleed_centroid_offset": bool(
                        centroid_err is not None and centroid_err > tol),
                },
                "primary_bucket": bucket,
            })
        per_scene[scene] = {
            "n_gt": len(gt_objs),
            "arm2_passed": pure_scene_pass,
            "arm2_fallback_passed": fb_scene_pass,
            "arm1_good": sum(1 for r in rows
                             if r["scene_id"] == scene and r["arm1_good"]),
        }

    fails = [r for r in rows if not r["arm2_pass"]]
    fail_good = [r for r in fails if r["arm1_good"]]
    bucket_order = ["no_plan_link", "empty_mask", "same_class_bleed",
                    "cross_class_bleed", "low_recall",
                    "non_bleed_centroid_offset", "other"]
    from collections import Counter

    def _counts(rs: list[dict[str, Any]]) -> dict[str, Any]:
        c = Counter(r["primary_bucket"] for r in rs)
        cond = {
            "empty_mask": sum(1 for r in rs if r["conditions"]["empty_mask"]),
            "low_recall": sum(1 for r in rs if r["conditions"]["low_recall"]),
            "same_class_bleed": sum(1 for r in rs
                                    if r["conditions"]["same_class_bleed"]),
            "cross_class_bleed": sum(1 for r in rs
                                     if r["conditions"]["cross_class_bleed"]),
            "non_bleed_centroid_offset": sum(
                1 for r in rs
                if r["conditions"]["non_bleed_centroid_offset"]),
            "no_plan_link": sum(1 for r in rs
                                if r["primary_bucket"] == "no_plan_link"),
        }
        return {"n": len(rs),
                "buckets": {b: int(c.get(b, 0)) for b in bucket_order},
                "conditions_nonexclusive": cond}

    n_gt = len(rows)
    summary = {
        "n_gt_total": n_gt,
        "arm1_good": sum(1 for r in rows if r["arm1_good"]),
        "arm2_passed": sum(1 for r in rows if r["arm2_pass"]),
        "arm2_obj_at_25": (sum(1 for r in rows if r["arm2_pass"]) / n_gt
                           if n_gt else None),
        "arm2_failures": len(fails),
        "arm1_good_and_arm2_fail": len(fail_good),
        "decomposition_all_arm2_failures": _counts(fails),
        "decomposition_arm1_good_arm2_fail": _counts(fail_good),
        "sensitivity_columns": {
            "pure_sam_nonempty_views": {
                "passed": pure_sam_total, "total": n_gt,
                "obj_at_25": pure_sam_total / n_gt if n_gt else None,
                "note": "baseline ARM2: only non-empty SAM mask views contribute",
            },
            "empty_view_fallback_depth_region": {
                "passed": fallback_total, "total": n_gt,
                "obj_at_25": fallback_total / n_gt if n_gt else None,
                "note": ("empty/missing SAM mask views replaced by per-view "
                         "depth_region mask (80th percentile near surface)"),
            },
        },
        "per_scene": per_scene,
    }
    payload = {
        "stage": "phase19_p0_arm2_decomposition",
        "generated_at": now(),
        "diagnostic_note": (
            "Evaluation-side only: GT depth/cameras/boxes/visible masks read "
            "to decompose the ARM2 mask term; never fed to runtime."),
        "inputs": {
            "off_arm": str(OFF_ARM),
            "bleed_pairs": str(P0_OUT / "bleed_pairs.json"),
        },
        "definitions": {
            "arm2": ("runtime SAM masks + GT depth/GT cameras + 5/95 robust "
                     "simple box (>=32 points) + frozen semantic_v2 assignment "
                     "+ Obj@25%"),
            "arm1_good": ("GT visible points 5/95 robust box centre within "
                          "max(0.25*GT diagonal, 0.10 m)"),
            "attributed_oid": (
                "mapped plan object (_plan_to_gt_mapping) with nearest SAM "
                "cloud centroid to GT centre; ties by object id"),
            "bucket_priority": bucket_order,
            "empty_mask": "attributed SAM masks have zero pixels / no non-empty view",
            "low_recall": (
                f"attributed object non-empty views == 0 OR pixel recall vs GT "
                f"visible mask < {RECALL_MIN} OR non-empty views / GT visible "
                f"views < {RECALL_MIN}"),
            "same_class_bleed": (
                f"attributed object in same-class adjacent pair with 2cm voxel "
                f"IoU > {IOU_THRESHOLD} (bleed_pairs.json)"),
            "cross_class_bleed": (
                f"attributed object in cross-class adjacent pair IoU > "
                f"{IOU_THRESHOLD} OR >= {CROSS_CONTAMINATION_MIN} of its SAM "
                f"cloud points inside a different-class GT box"),
            "non_bleed_centroid_offset": (
                "not earlier buckets AND SAM cloud centroid vs GT visible "
                "centroid error > Obj@25 tolerance"),
            "sensitivity_note": (
                "pure SAM non-empty views = baseline ARM2; fallback column "
                "replaces empty/missing mask views with depth_region mask"),
        },
        "summary": summary,
        "rows": rows,
    }
    if out_path:
        write_json(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(P0_OUT / "arm2_decomposition.json"))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out))
    print(f"WROTE {args.out}")
    s = payload["summary"]
    print(f"arm1_good={s['arm1_good']} arm2={s['arm2_passed']}/{s['n_gt_total']} "
          f"fails={s['arm2_failures']} arm1good_arm2fail="
          f"{s['arm1_good_and_arm2_fail']}")
    print("all fails buckets:", s["decomposition_all_arm2_failures"]["buckets"])
    print("arm1good-arm2fail buckets:",
          s["decomposition_arm1_good_arm2_fail"]["buckets"])
    print("sensitivity:", {k: (v["passed"], v["obj_at_25"])
                           for k, v in s["sensitivity_columns"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
