#!/usr/bin/env python3
"""Phase 19 P0-4: same-class adjacency bleed pairs (evaluation-side only).

Definition frozen by p2s_design (2026-12-27, docs/phase19/specs.md §2.1):

  * point cloud per plan object = runtime SAM masks (off arm evidence/mask)
    + GT depth (runs_p13/p4/cache/gt_depth) + GT cameras; back-projected
    3-D points -> 2 cm voxel occupancy set;
  * pair metrics: voxel occupancy IoU (primary) and containment
    min(|A n B|)/min(|A|,|B|) (secondary);
  * pairs = plan objects with mapped distinct GT objects; adjacency =
    horizontal (x,y) distance of the mapped GT box centres <= 1.5 m;
  * same-class = _category_compatible both directions (frozen table);
    cross-class adjacent pairs are listed separately (no gate);
  * bleed pair = same-class adjacent pair with voxel IoU > 0.25.

Zero model calls.
"""

from __future__ import annotations

import argparse
import itertools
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
    gt_center, gt_depths, gt_views, load_sam_masks, mapping0, now,
    plan_map, voxel_keys, voxel_overlap,
)

IOU_THRESHOLD = 0.25
ADJACENCY_M = 1.5


def _sam_cloud(oid: str, scene: str, depths: dict[str, np.ndarray],
               views: dict[str, dict[str, Any]]) -> dict[str, Any]:
    masks = load_sam_masks(scene, oid, OFF_ARM)
    per_view = backproject_masks(masks, depths, views)
    pts = (np.concatenate(list(per_view.values()), axis=0)
           if per_view else np.zeros((0, 3)))
    vox = voxel_keys(pts, VOXEL_M)
    return {
        "oid": oid,
        "masks": masks,
        "points_by_view": per_view,
        "n_views": len(masks),
        "n_nonempty_views": sum(1 for m in masks.values() if bool(m.any())),
        "n_pixels": int(sum(int(m.sum()) for m in masks.values())),
        "n_points": int(len(pts)),
        "voxels": vox,
    }


def compute(out_path: Path | None = None) -> dict[str, Any]:
    from tools.phase8.gap_closure_eval import _category_compatible

    pairs: list[dict[str, Any]] = []
    per_scene: dict[str, Any] = {}
    scene_objects: dict[str, Any] = {}
    for scene in SCENES:
        pmap = plan_map(scene)
        gt_objs = gt_by_id(scene)
        mapping = mapping0(scene, pmap)
        depths = gt_depths(scene)
        views = gt_views(scene)
        clouds = {oid: _sam_cloud(oid, scene, depths, views)
                  for oid in sorted(pmap)}
        for oid, c in clouds.items():
            scene_objects[f"{scene}::{oid}"] = {
                "scene_id": scene, "object_id": oid,
                "category": (pmap[oid] or {}).get("category"),
                "mapped_gt_id": mapping.get(oid),
                "n_views": c["n_views"],
                "n_nonempty_views": c["n_nonempty_views"],
                "n_pixels": c["n_pixels"],
                "n_points": c["n_points"],
                "n_voxels": int(len(c["voxels"])),
            }
        oids = sorted(pmap)
        n_adj = 0
        n_same = 0
        n_cross = 0
        n_bleed = 0
        for a, b in itertools.combinations(oids, 2):
            ga, gb = mapping.get(a), mapping.get(b)
            if ga is None or gb is None:
                continue
            gta, gtb = gt_objs.get(ga), gt_objs.get(gb)
            if gta is None or gtb is None:
                continue
            ca = gt_center(gta)
            cb = gt_center(gtb)
            horiz = float(np.linalg.norm(ca[:2] - cb[:2]))
            if horiz > ADJACENCY_M:
                continue
            n_adj += 1
            compat_ab = bool(_category_compatible(pmap[a], a, gtb))
            compat_ba = bool(_category_compatible(pmap[b], b, gta))
            same = bool(compat_ab and compat_ba)
            if same:
                n_same += 1
            else:
                n_cross += 1
            ov = voxel_overlap(clouds[a]["voxels"], clouds[b]["voxels"])
            bleed = bool(same and ov["iou"] > IOU_THRESHOLD)
            if bleed:
                n_bleed += 1
            pairs.append({
                "scene_id": scene,
                "object_a": a, "object_b": b,
                "gt_a": ga, "gt_b": gb,
                "shared_gt_mapping": bool(ga == gb),
                "category_a": (pmap[a] or {}).get("category"),
                "category_b": (pmap[b] or {}).get("category"),
                "gt_category_a": gta.get("category"),
                "gt_category_b": gtb.get("category"),
                "horizontal_distance_m": horiz,
                "same_class": same,
                "compat_a_to_gt_b": compat_ab,
                "compat_b_to_gt_a": compat_ba,
                "pair_class": "same_class" if same else "cross_class",
                "voxel_iou": ov["iou"],
                "containment": ov["containment"],
                "n_voxels_a": ov["n_voxels_a"],
                "n_voxels_b": ov["n_voxels_b"],
                "inter_voxels": ov["inter"],
                "bleed_pair": bleed,
                "prompt_a": (pmap[a] or {}).get("segmentation_prompt"),
                "prompt_b": (pmap[b] or {}).get("segmentation_prompt"),
            })
        per_scene[scene] = {
            "n_plan_objects": len(pmap),
            "n_mapped_plan_objects": len(mapping),
            "n_adjacent_pairs": n_adj,
            "n_same_class_adjacent_pairs": n_same,
            "n_cross_class_adjacent_pairs": n_cross,
            "n_bleed_pairs": n_bleed,
        }

    same_pairs = [p for p in pairs if p["same_class"]]
    cross_pairs = [p for p in pairs if not p["same_class"]]
    bleed_pairs = [p for p in pairs if p["bleed_pair"]]
    ious_same = [p["voxel_iou"] for p in same_pairs]
    ious_all = [p["voxel_iou"] for p in pairs]

    def _stats(vals: list[float]) -> dict[str, Any]:
        if not vals:
            return {"n": 0, "mean": None, "median": None, "p90": None, "max": None}
        arr = np.asarray(vals, dtype=float)
        return {"n": int(len(arr)), "mean": float(arr.mean()),
                "median": float(np.median(arr)),
                "p90": float(np.percentile(arr, 90)),
                "max": float(arr.max())}

    bleed_summary = [
        {"scene_id": p["scene_id"], "object_a": p["object_a"],
         "object_b": p["object_b"], "voxel_iou": p["voxel_iou"],
         "containment": p["containment"],
         "prompt_a": p["prompt_a"], "prompt_b": p["prompt_b"]}
        for p in sorted(bleed_pairs, key=lambda r: (-r["voxel_iou"], r["object_a"]))
    ]
    payload = {
        "stage": "phase19_p0_bleed_pairs",
        "generated_at": now(),
        "diagnostic_note": (
            "Evaluation-side only: GT depth/cameras/boxes read to isolate "
            "SAM mask content; never fed back to runtime artifacts."),
        "params": {"voxel_m": VOXEL_M, "iou_threshold": IOU_THRESHOLD,
                   "adjacency_horizontal_m": ADJACENCY_M,
                   "category_table": "frozen _category_compatible both directions"},
        "definitions": {
            "point_cloud": (
                "runtime SAM masks (off arm evidence/mask) back-projected with "
                "GT depth (runs_p13/p4/cache/gt_depth) + GT cameras"),
            "voxel_iou": "|A n B| / |A u B| over 2 cm occupied voxels",
            "containment": "min(|A n B|) / min(|A|, |B|) (secondary)",
            "adjacency": "mapped distinct GT box centres horizontal dist <= 1.5 m",
            "same_class": "_category_compatible both directions",
            "bleed_pair": "same_class AND voxel_iou > 0.25",
            "pair_set": (
                "unordered pairs of distinct plan objects with a plan->GT "
                "mapping; pairs whose two plan objects map to the same GT "
                "(shared mapping) have GT centre distance 0 and are included "
                "and flagged shared_gt_mapping"),
        },
        "summary": {
            "n_plan_objects": len(scene_objects),
            "n_adjacent_pairs": len(pairs),
            "n_same_class_adjacent_pairs": len(same_pairs),
            "n_cross_class_adjacent_pairs": len(cross_pairs),
            "n_bleed_pairs": len(bleed_pairs),
            "bleed_pairs": bleed_summary,
            "cross_class_adjacent_pairs": [
                {"scene_id": p["scene_id"], "object_a": p["object_a"],
                 "object_b": p["object_b"], "voxel_iou": p["voxel_iou"],
                 "containment": p["containment"]}
                for p in sorted(cross_pairs,
                                key=lambda r: (-r["voxel_iou"], r["object_a"]))],
            "same_class_iou_stats": _stats(ious_same),
            "all_adjacent_iou_stats": _stats(ious_all),
            "branch_A_bleed_count_condition": bool(len(bleed_pairs) >= 8),
            "bleed_count_threshold": 8,
            "per_scene": per_scene,
        },
        "objects": scene_objects,
        "rows": pairs,
    }
    if out_path:
        from tools.phase19.common import write_json
        write_json(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(P0_OUT / "bleed_pairs.json"))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out))
    print(f"WROTE {args.out}")
    s = payload["summary"]
    print(f"adjacent={s['n_adjacent_pairs']} same={s['n_same_class_adjacent_pairs']} "
          f"cross={s['n_cross_class_adjacent_pairs']} bleed={s['n_bleed_pairs']} "
          f"(>=8: {s['branch_A_bleed_count_condition']})")
    for p in s["bleed_pairs"]:
        print(f"  {p['scene_id']} {p['object_a']}/{p['object_b']} "
              f"iou={p['voxel_iou']:.3f} cont={p['containment']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
