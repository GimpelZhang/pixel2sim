#!/usr/bin/env python3
"""Phase 19 P1 evaluation-side mask gates (three gates + recall gate v2).

All GT reads are evaluation-side only (never fed to runtime).

Gates (frozen; docs/phase19/specs.md + gate_p19.yaml):
  (a) same-class adjacent pairs (GT box centre horizontal dist <= 1.5 m,
      _category_compatible both directions): 2 cm voxel occupancy IoU of the
      arm's resolved masks + GT depth/GT cameras; mean <= 0.25, P90 <= 0.35;
      cross-class adjacent pairs listed separately (no gate).
  (b) cross-view consistency: per object median pairwise reprojection IoU of
      non-empty views; gate threshold >= 0.80 (aggregate median reported).
  (c) recall gate v2 (design amendment A1): evaluation-side GT visible
      surface coverage recall(o) = |GT visible points covered by SAM mask
      2 cm nearest neighbour| / |GT visible points|; require per object
      recall_new >= recall_old (off arm original masks); non-empty view count
      and visible point count reported as disclosure only.
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    OFF_ARM, P0_OUT, SCENES, VOXEL_M, backproject_masks, gt_by_id,
    gt_center, gt_depths, gt_masks_points, gt_views, mapping0, plan_map,
    voxel_keys, voxel_overlap, write_json,
)
from p2s.perception.prompt_regen import resolve_masks  # noqa: E402

IOU_THRESHOLD = 0.25
IOU_MEAN_MAX = 0.25
IOU_P90_MAX = 0.35
ADJACENCY_M = 1.5
CONSISTENCY_MIN = 0.80
RECALL_RADIUS_M = 0.02
MAX_PROJ_POINTS = 20000


def _resolved_masks(arm_root: Path, scene: str, oid: str
                    ) -> dict[str, Any]:
    obj_dir = Path(arm_root) / scene / "objects" / oid
    return resolve_masks(obj_dir, force_source="regen")


def _cloud(masks: dict[str, np.ndarray], depths: dict[str, np.ndarray],
           views: dict[str, dict[str, Any]]) -> dict[str, Any]:
    per_view = backproject_masks(masks, depths, views)
    pts = (np.concatenate(list(per_view.values()), axis=0)
           if per_view else np.zeros((0, 3)))
    return {"per_view": per_view, "points": pts,
            "voxels": voxel_keys(pts, VOXEL_M)}


def _pair_iou(va: np.ndarray, vb: np.ndarray) -> dict[str, Any]:
    ov = voxel_overlap(va, vb)
    return {"voxel_iou": ov["iou"], "containment": ov["containment"]}


def _reprojection_consistency(masks: dict[str, np.ndarray],
                              depths: dict[str, np.ndarray],
                              views: dict[str, dict[str, Any]]
                              ) -> dict[str, Any]:
    """Occlusion-aware reprojection precision of masks across views.

    Instrument correction A5 (design ruling 2026-12-28; bug fix, threshold
    unchanged):
      consistency(A->B) = |{p in pts(A): p visible in B AND pi(p) in mask(B)}|
                        / |{p in pts(A): p visible in B}|
      visible: |z_p - depth_B(pi(p))| <= 0.03 m (invalid depth = not visible)
      ordered pairs (A,B), A != B, denominator >= 32 visible points;
      object-level = median over qualifying ordered pairs.
    """
    per_view_pts = backproject_masks(masks, depths, views)
    names = sorted(per_view_pts)
    vals: list[float] = []
    per_pair: dict[str, float] = {}
    for a in names:
        pts = per_view_pts[a]
        if len(pts) > MAX_PROJ_POINTS:
            stride = int(np.ceil(len(pts) / MAX_PROJ_POINTS))
            pts = pts[::stride]
        for b in names:
            if b == a:
                continue
            vb = views.get(b)
            mb = masks.get(b)
            db = depths.get(b)
            if vb is None or mb is None or db is None:
                continue
            mb_a = np.asarray(mb, dtype=bool)
            db_a = np.asarray(db, dtype=np.float64)
            if mb_a.shape != db_a.shape:
                continue
            h, w = mb_a.shape
            k = np.asarray(vb["K"], dtype=float)
            t = np.asarray(vb["T_world_to_cam"], dtype=float)
            cam = pts @ t[:3, :3].T + t[:3, 3]
            z = cam[:, 2]
            ok = z > 1e-6
            if not ok.any():
                continue
            u = k[0, 0] * cam[:, 0] / np.where(ok, z, 1.0) + k[0, 2]
            v = k[1, 1] * cam[:, 1] / np.where(ok, z, 1.0) + k[1, 2]
            ui = np.floor(u).astype(int)
            vi = np.floor(v).astype(int)
            inb = ok & (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
            if not inb.any():
                continue
            zf = z[inb]
            ui_f = ui[inb]
            vi_f = vi[inb]
            dvals = db_a[vi_f, ui_f]
            visible = (np.isfinite(dvals) & (dvals > 1e-6)
                       & (np.abs(zf - dvals) <= 0.03))
            denom = int(visible.sum())
            if denom < 32:
                continue
            hit = mb_a[vi_f[visible], ui_f[visible]]
            val = float(int(hit.sum()) / denom)
            vals.append(val)
            per_pair[f"{a}->{b}"] = val
    if not vals:
        return {"median": None, "n_view_pairs": 0, "per_pair": {}}
    return {"median": float(np.median(vals)), "n_view_pairs": len(vals),
            "p25": float(np.percentile(vals, 25)),
            "p75": float(np.percentile(vals, 75)),
            "min": float(min(vals)), "max": float(max(vals)),
            "per_pair": per_pair}


def _covered_fraction(gt_points: np.ndarray, mask_points: np.ndarray,
                      radius: float = RECALL_RADIUS_M) -> float | None:
    if len(gt_points) == 0:
        return None
    if len(mask_points) == 0:
        return 0.0
    from scipy.spatial import cKDTree
    # deduplicate mask points at 1 mm to bound KD-tree size
    q = np.round(mask_points, 3)
    uniq = np.unique(q, axis=0)
    tree = cKDTree(uniq)
    dists, _ = tree.query(gt_points, k=1, distance_upper_bound=radius,
                          workers=-1)
    return float(np.mean(np.isfinite(dists)))


def evaluate_scene(arm_root: Path, scene: str) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import _category_compatible

    pmap = plan_map(scene)
    gt_objs = gt_by_id(scene)
    mapping = mapping0(scene, pmap)
    depths = gt_depths(scene)
    views = gt_views(scene)
    gt_masks, gt_points = gt_masks_points(scene)
    # GT eligibility (specs §5 / P18 formula): eligible instance = GT visible
    # views >= 2 AND visible rate V >= 0.2; non-eligible instances must not
    # enter the F1 gate denominators.
    from tools.phase18.extent_attribution import _project_box_hull_area
    eligibility: dict[str, dict[str, Any]] = {}
    for gid, gt in gt_objs.items():
        gm = gt_masks.get(gid) or {}
        vis_views = sum(1 for m in gm.values() if bool(np.asarray(m).any()))
        lo = np.asarray(gt["bbox_min"], dtype=float)
        hi = np.asarray(gt["bbox_max"], dtype=float)
        mask_sum = 0
        hull_sum = 0.0
        for vname, view in views.items():
            m = gm.get(vname)
            n_pix = int(np.asarray(m).sum()) if m is not None else 0
            isz = view.get("image_size") or [512, 512]
            hull = _project_box_hull_area(lo, hi, view,
                                          (float(isz[0]), float(isz[1])))
            if hull <= 0:
                continue
            mask_sum += n_pix
            hull_sum += hull
        v_rate = float(mask_sum / hull_sum) if hull_sum > 0 else 0.0
        eligibility[gid] = {
            "gt_visible_views": int(vis_views),
            "visible_rate_V": v_rate,
            "eligible": bool(vis_views >= 2 and v_rate >= 0.2),
        }
    clouds: dict[str, dict[str, Any]] = {}
    resolutions: dict[str, dict[str, Any]] = {}
    for oid in sorted(pmap):
        res = _resolved_masks(arm_root, scene, oid)
        resolutions[oid] = res["mask_source"]
        clouds[oid] = _cloud(res["masks"], depths, views)
        clouds[oid]["masks"] = res["masks"]
    pairs: list[dict[str, Any]] = []
    if True:
        oids = sorted(pmap)
        for a, b in itertools.combinations(oids, 2):
            ga, gb = mapping.get(a), mapping.get(b)
            if ga is None or gb is None:
                continue
            gta, gtb = gt_objs.get(ga), gt_objs.get(gb)
            if gta is None or gtb is None:
                continue
            ca, cb = gt_center(gta), gt_center(gtb)
            horiz = float(np.linalg.norm(ca[:2] - cb[:2]))
            if horiz > ADJACENCY_M:
                continue
            same = bool(_category_compatible(pmap[a], a, gtb)
                        and _category_compatible(pmap[b], b, gta))
            ov = _pair_iou(clouds[a]["voxels"], clouds[b]["voxels"])
            pairs.append({
                "scene_id": scene, "object_a": a, "object_b": b,
                "gt_a": ga, "gt_b": gb, "same_class": same,
                "pair_class": "same_class" if same else "cross_class",
                "shared_gt_mapping": bool(ga == gb),
                "horizontal_distance_m": horiz,
                "voxel_iou": ov["voxel_iou"],
                "containment": ov["containment"],
            })
    # object-level consistency + recall gate v2
    objects: list[dict[str, Any]] = []
    old_cache: dict[str, np.ndarray] = {}
    for gid, gt in sorted(gt_objs.items()):
        pts_list = [p for p in (gt_points.get(gid) or {}).values() if len(p)]
        gt_pts = (np.concatenate(pts_list, axis=0) if pts_list
                  else np.zeros((0, 3)))
        mapped = sorted(p for p, g in mapping.items() if g == gid)
        elig = eligibility.get(gid) or {}
        if not mapped:
            objects.append({
                "scene_id": scene, "gt_id": gid, "mapped_oids": [],
                "included": False, "reason": "no_plan_link",
                "eligible": bool(elig.get("eligible")),
                "gt_visible_views": elig.get("gt_visible_views"),
                "visible_rate_V": elig.get("visible_rate_V"),
            })
            continue
        oid = mapped[0]
        masks = clouds[oid]["masks"]
        consistency = _reprojection_consistency(masks, depths, views)
        nonempty_views = sum(1 for m in masks.values() if bool(m.any()))
        visible_points = int(len(clouds[oid]["points"]))
        # recall v2 old vs new
        old_res = resolve_masks(Path(arm_root) / scene / "objects" / oid,
                                force_source="original")
        old_masks = old_res["masks"]
        old_cloud = _cloud(old_masks, depths, views)
        new_recall = _covered_fraction(gt_pts, clouds[oid]["points"])
        old_recall = _covered_fraction(gt_pts, old_cloud["points"])
        old_ne = sum(1 for m in old_masks.values() if bool(m.any()))
        old_vp = int(len(old_cloud["points"]))
        recall_pass = (True if new_recall is None else
                       bool(old_recall is not None
                            and new_recall >= old_recall - 1e-12))
        ms = resolutions[oid]
        has_new_mask = bool(ms["counts"].get("mask_regen", 0) > 0)
        objects.append({
            "scene_id": scene, "gt_id": gid, "mapped_oids": mapped,
            "attributed_oid": oid, "included": True,
            "eligible": bool(elig.get("eligible")),
            "gt_visible_views": elig.get("gt_visible_views"),
            "visible_rate_V": elig.get("visible_rate_V"),
            "has_new_mask": has_new_mask,
            "mask_source_counts": ms["counts"],
            "n_nonempty_views_new": nonempty_views,
            "n_nonempty_views_old": old_ne,
            "visible_points_new": visible_points,
            "visible_points_old": old_vp,
            "consistency_median": consistency["median"],
            "consistency_ge_0.8": bool(
                consistency["median"] is not None
                and consistency["median"] >= CONSISTENCY_MIN),
            "recall_new": new_recall, "recall_old": old_recall,
            "recall_delta": (new_recall - old_recall
                             if new_recall is not None
                             and old_recall is not None else None),
            "recall_gate_pass": bool(recall_pass),
            "n_gt_visible_points": int(len(gt_pts)),
        })
    # plan-object-level rows (CP0b denominators per specs: N = objects with
    # at least one nonempty new mask view)
    plan_objects: list[dict[str, Any]] = []
    for oid in sorted(pmap):
        res = _resolved_masks(arm_root, scene, oid)
        masks = res["masks"]
        has_new = bool(res["mask_source"].get("counts", {}).get(
            "mask_regen", 0) > 0)
        consistency = _reprojection_consistency(masks, depths, views)
        cloud = clouds.get(oid) or _cloud(masks, depths, views)
        gid = mapping.get(oid)
        recall_new = recall_old = None
        recall_pass = False
        recall_reason = None
        if gid is None or gid not in gt_objs:
            recall_reason = "no_gt_counterpart"
        else:
            pts_list = [p for p in (gt_points.get(gid) or {}).values()
                        if len(p)]
            gt_pts = (np.concatenate(pts_list, axis=0) if pts_list
                      else np.zeros((0, 3)))
            old_res = resolve_masks(Path(arm_root) / scene / "objects" / oid,
                                    force_source="original")
            old_cloud = _cloud(old_res["masks"], depths, views)
            recall_new = _covered_fraction(gt_pts, cloud["points"])
            recall_old = _covered_fraction(gt_pts, old_cloud["points"])
            if recall_new is None:
                recall_pass = True
            elif recall_old is None:
                recall_pass = False
                recall_reason = "no_old_recall"
            else:
                recall_pass = bool(recall_new >= recall_old - 1e-12)
                if not recall_pass:
                    recall_reason = "recall_regressed"
        plan_objects.append({
            "scene_id": scene, "object_id": oid, "gt_id": gid,
            "gt_eligible": bool((eligibility.get(gid) or {}).get("eligible"))
            if gid is not None else False,
            "has_new_mask": has_new,
            "mask_source_counts": res["mask_source"].get("counts"),
            "n_nonempty_views_new": sum(
                1 for m in masks.values() if bool(np.asarray(m).any())),
            "consistency_median": consistency["median"],
            "consistency_ge_0.8": bool(
                consistency["median"] is not None
                and consistency["median"] >= CONSISTENCY_MIN),
            "recall_new": recall_new, "recall_old": recall_old,
            "recall_gate_pass": bool(recall_pass),
            "recall_reason": recall_reason,
        })
    same_pairs = [p for p in pairs if p["same_class"]]
    cross_pairs = [p for p in pairs if not p["same_class"]]
    included = [o for o in objects if o.get("included")]
    return {
        "scene_id": scene,
        "pairs": pairs,
        "objects": objects,
        "plan_objects": plan_objects,
        "summary": {
            "n_plan_objects_with_new_mask": sum(
                1 for o in plan_objects if o["has_new_mask"]),
            "n_same_class_adjacent_pairs": len(same_pairs),
            "n_cross_class_adjacent_pairs": len(cross_pairs),
            "same_class_iou_mean": (
                float(np.mean([p["voxel_iou"] for p in same_pairs]))
                if same_pairs else None),
            "same_class_iou_p90": (
                float(np.percentile([p["voxel_iou"] for p in same_pairs], 90))
                if same_pairs else None),
            "n_bleed_pairs_gt_0_25": sum(
                1 for p in same_pairs if p["voxel_iou"] > IOU_THRESHOLD),
            "n_objects_included": len(included),
            "n_objects_with_new_mask": sum(
                1 for o in included if o.get("has_new_mask")),
            "consistency_medians": {
                o["scene_id"] + "::" + o["gt_id"]: o["consistency_median"]
                for o in included},
            "recall": {
                o["scene_id"] + "::" + o["gt_id"]: {
                    "new": o["recall_new"], "old": o["recall_old"],
                    "pass": o["recall_gate_pass"]}
                for o in included},
        },
    }


def evaluate_arm(arm_root: str | Path, scenes: list[str] | None = None
                 ) -> dict[str, Any]:
    arm_root = Path(arm_root)
    scenes = list(scenes or SCENES)
    per_scene = {}
    all_pairs: list[dict[str, Any]] = []
    all_objects: list[dict[str, Any]] = []
    all_plan_objects: list[dict[str, Any]] = []
    for scene in scenes:
        res = evaluate_scene(arm_root, scene)
        per_scene[scene] = res["summary"]
        all_pairs.extend(res["pairs"])
        all_objects.extend(res["objects"])
        all_plan_objects.extend(res["plan_objects"])
    same_pairs = [p for p in all_pairs if p["pair_class"] == "same_class"]
    cross_pairs = [p for p in all_pairs if p["pair_class"] == "cross_class"]
    included = [o for o in all_objects if o.get("included")]
    eligible_included = [o for o in included if o.get("eligible")]
    noneligible_included = [o for o in included if not o.get("eligible")]
    cons = [o["consistency_median"] for o in eligible_included
            if o["consistency_median"] is not None]
    recalls_delta = [o for o in eligible_included
                     if o["recall_delta"] is not None]
    regressed = [o for o in eligible_included
                 if not o["recall_gate_pass"]]
    new_mask_objects = [o for o in included if o.get("has_new_mask")]
    # CP0b per-scene fractions (single scene usage)
    summary: dict[str, Any] = {
        "n_scenes": len(scenes),
        "n_same_class_adjacent_pairs": len(same_pairs),
        "n_cross_class_adjacent_pairs": len(cross_pairs),
        "bleed_iou_mean": (
            float(np.mean([p["voxel_iou"] for p in same_pairs]))
            if same_pairs else None),
        "bleed_iou_p90": (
            float(np.percentile([p["voxel_iou"] for p in same_pairs], 90))
            if same_pairs else None),
        "n_bleed_pairs_gt_0_25": sum(
            1 for p in same_pairs if p["voxel_iou"] > IOU_THRESHOLD),
        "cross_view_consistency_median": (
            float(np.median(cons)) if cons else None),
        "n_objects_consistency_ge_0.8": sum(
            1 for v in cons if v >= CONSISTENCY_MIN),
        "n_objects_with_consistency": len(cons),
        "eligible_denominator": {
            "n_included_gt": len(included),
            "n_eligible_included": len(eligible_included),
            "n_noneligible_excluded": len(noneligible_included),
            "noneligible_excluded_ids": [
                f"{o['scene_id']}::{o['gt_id']}" for o in noneligible_included],
            "rule": "eligible = GT visible views >=2 AND visible rate V >=0.2",
        },
        "recall_gate": {
            "n_objects_evaluated": len(eligible_included),
            "n_with_recall_delta": len(recalls_delta),
            "median_recall_new": (
                float(np.median([o["recall_new"] for o in recalls_delta]))
                if recalls_delta else None),
            "median_recall_old": (
                float(np.median([o["recall_old"] for o in recalls_delta]))
                if recalls_delta else None),
            "median_recall_delta": (
                float(np.median([o["recall_delta"] for o in recalls_delta]))
                if recalls_delta else None),
            "regressed_object_count": len(regressed),
            "regressed_object_ids": [
                f"{o['scene_id']}::{o['gt_id']}::{o['attributed_oid']}"
                for o in regressed],
            "pass": bool(len(regressed) == 0),
        },
        "disclosure": {
            "nonempty_mask_views_ratio_new": (
                sum(o["n_nonempty_views_new"] for o in included)
                / max(1, sum(o["n_nonempty_views_old"] for o in included))
            ),
            "visible_points_ratio_new": (
                sum(o["visible_points_new"] for o in included)
                / max(1, sum(o["visible_points_old"] for o in included))),
            "note": "non-empty view / visible point ratios are disclosure only",
        },
        "gates": {
            "bleed_iou_mean_le_0.25": bool(
                same_pairs and float(np.mean(
                    [p["voxel_iou"] for p in same_pairs])) <= IOU_MEAN_MAX),
            "bleed_iou_p90_le_0.35": bool(
                same_pairs and float(np.percentile(
                    [p["voxel_iou"] for p in same_pairs], 90)) <= IOU_P90_MAX),
            "cross_view_consistency_median_ge_0.80": bool(
                cons and float(np.median(cons)) >= CONSISTENCY_MIN),
            "recall_gate_v2_pass": bool(len(regressed) == 0),
        },
        "cross_class_pairs": cross_pairs,
    }
    summary["passed"] = all(summary["gates"].values())
    # CP0b formula values (fractions; single scene for CP0b precheck).
    # Per specs: N = number of objects with >=1 nonempty new mask view
    # (plan objects); P = same-class adjacent pairs.
    pass_bleed = (
        sum(1 for p in same_pairs if p["voxel_iou"] <= IOU_THRESHOLD)
        / len(same_pairs) if same_pairs else 0.0)
    new_objects = [o for o in all_plan_objects if o["has_new_mask"]]
    n_new = len(new_objects)
    pass_consistency = (
        sum(1 for o in new_objects if o["consistency_ge_0.8"]) / n_new
        if n_new else 0.0)
    pass_recall = (
        sum(1 for o in new_objects if o["recall_gate_pass"]) / n_new
        if n_new else 0.0)
    eligible_new_objects = [o for o in all_plan_objects
                            if o["has_new_mask"] and o.get("gt_eligible")]
    n_elig_new = len(eligible_new_objects)
    summary["cp0b_formula"] = {
        "denominator_P_same_class_adjacent_pairs": len(same_pairs),
        "denominator_N_objects_with_nonempty_new_mask": n_new,
        "new_mask_object_ids": [
            f"{o['scene_id']}::{o['object_id']}" for o in new_objects],
        "pass_bleed": pass_bleed,
        "pass_consistency": pass_consistency,
        "pass_recall": pass_recall,
        "consistency_ge_0.8_count": sum(
            1 for o in new_objects if o["consistency_ge_0.8"]),
        "recall_pass_count": sum(
            1 for o in new_objects if o["recall_gate_pass"]),
        "eligible_gt_subset": {
            "denominator": n_elig_new,
            "pass_consistency": (
                sum(1 for o in eligible_new_objects
                    if o["consistency_ge_0.8"]) / n_elig_new
                if n_elig_new else None),
            "pass_recall": (
                sum(1 for o in eligible_new_objects if o["recall_gate_pass"])
                / n_elig_new if n_elig_new else None),
            "note": "eligible GT instances only (visible views>=2 & V>=0.2)",
        },
        "max_pass": max(pass_bleed, pass_consistency, pass_recall),
        "winning_gate": max(
            (("bleed", pass_bleed), ("consistency", pass_consistency),
             ("recall", pass_recall)), key=lambda kv: kv[1])[0],
        "formula": (
            "CP0b <=> max(pass_bleed, pass_consistency, pass_recall) > 0.5 "
            "AND wall <= 900 s"),
    }
    return {"summary": summary, "pairs": all_pairs, "objects": all_objects,
            "plan_objects": all_plan_objects,
            "per_scene": per_scene, "scenes": scenes}


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm-root", required=True)
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    scenes = ([s.strip() for s in args.scenes.split(",") if s.strip()]
              if args.scenes else None)
    res = evaluate_arm(Path(args.arm_root), scenes)
    if args.out:
        write_json(args.out, res)
    print(json.dumps(res["summary"], indent=1)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
