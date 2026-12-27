#!/usr/bin/env python3
"""Phase 19 P0-4: extended mask-cleaning baselines (zero model calls).

Extends the P18 mask_clean_probe (consensus_crop / depth_gate) with five new
deterministic mask-cleaning directions, evaluated under the frozen assignment
(semantic_v2) + Obj@25% criterion in two settings:

  * arm2 (gtframe):      runtime SAM masks + GT depth + GT cameras
  * arm3 (runtimeframe): runtime SAM masks + runtime depth + runtime cameras
                         + frozen Umeyama alignment

New cleaning directions (per object, per view, deterministic):
  1 cross_view_majority    keep 2 cm voxels observed in a strict majority of
                           contributing views (count > n_active/2)
  2 neighbor_mask_subtract subtract the union of all other plan objects'
                           masks in the same scene/view
  3 connected_components   keep 8-connected components >= 5% of the largest
                           component area per view
  4 depth_edges            drop pixels on depth discontinuities
                           (max |depth gradient| > 0.05 m / px)
  5 color_clustering       deterministic 3-means on masked RGB pixels; keep
                           clusters within RGB distance 60 of the dominant
                           cluster centroid

Reference variants from P18 (raw / consensus_crop / depth_gate) are re-
evaluated on the same collection for side-by-side comparison.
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
    OFF_ARM, P0_OUT, P2_ROOT, SCENES, VOXEL_M, gt_views, now, plan_map,
    read_json, voxel_keys, write_json,
)
from tools.phase19.common import GT_DEPTH_CACHE  # noqa: E402

DEPTH_EDGE_GRAD_M = 0.05
CC_MIN_FRACTION = 0.05
COLOR_K = 3
COLOR_KEEP_DIST = 60.0
COLOR_ITERS = 10


def _mode_data(scene: str, oid: str, mode: str,
               gt_views_: dict[str, Any], rt_views: dict[str, Any]
               ) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray],
                          dict[str, dict[str, Any]], dict[str, Any]]:
    """masks, depths, views for one object in the requested frame mode."""
    obj_dir = OFF_ARM / scene / "objects" / oid
    md = obj_dir / "evidence" / "mask"
    masks: dict[str, np.ndarray] = {}
    if md.is_dir():
        for mp in sorted(md.glob("*.npy")):
            try:
                masks[mp.stem] = np.load(mp).astype(bool)
            except (OSError, ValueError):
                pass
    if mode == "gtframe":
        depths = {p.stem: np.load(p).astype(np.float64)
                  for p in sorted((GT_DEPTH_CACHE / scene).glob("*.npy"))}
        views = gt_views_
    else:
        dd = obj_dir / "evidence" / "depth"
        depths = {p.stem: np.load(p).astype(np.float64)
                  for p in sorted(dd.glob("*.npy"))} if dd.is_dir() else {}
        views = rt_views
    alignment = {}
    if mode != "gtframe":
        alignment = read_json(P2_ROOT / scene / "runtime_input" /
                              "cameras.json")
    return masks, depths, views, alignment


def _points_for_masks(masks: dict[str, np.ndarray],
                      depths: dict[str, np.ndarray],
                      views: dict[str, dict[str, Any]]
                      ) -> dict[str, np.ndarray]:
    from p2s.measurement.carving import backproject_view
    out: dict[str, np.ndarray] = {}
    for vname, mask in sorted(masks.items()):
        depth = depths.get(vname)
        view = views.get(vname)
        if depth is None or view is None:
            continue
        m = np.asarray(mask, dtype=bool)
        if m.shape != depth.shape:
            continue
        valid = m & np.isfinite(depth) & (depth > 1e-6)
        if not valid.any():
            continue
        pts = backproject_view(valid, depth, view)
        pts = pts[np.isfinite(pts).all(axis=1)]
        if len(pts):
            out[vname] = pts
    return out


def _cross_view_majority(per_view: dict[str, np.ndarray]
                         ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    from tools.phase19.common import voxel_keys_raw
    active = {v: p for v, p in per_view.items() if len(p)}
    if not active:
        return {}, {"wiped": True}
    n = len(active)
    counts: dict[int, int] = {}
    point_keys: dict[str, np.ndarray] = {}
    for v, p in active.items():
        raw = voxel_keys_raw(p, VOXEL_M)
        # p was filtered to finite points inside voxel_keys_raw; keep
        # alignment with finite-only points
        finite = np.isfinite(np.asarray(p, dtype=float)).all(axis=1)
        point_keys[v] = (raw, finite)
        for k in np.unique(raw).tolist():
            counts[k] = counts.get(k, 0) + 1
    min_count = 1 if n == 1 else max(2, int(np.floor(n / 2.0)) + 1)
    keep_keys = np.asarray([k for k, c in counts.items() if c >= min_count],
                           dtype=np.int64)
    out: dict[str, np.ndarray] = {}
    n_before = 0
    n_after = 0
    for v, p in active.items():
        n_before += len(p)
        if len(keep_keys) == 0:
            continue
        raw, finite = point_keys[v]
        # raw corresponds to the finite subset; map back
        p_fin = np.asarray(p, dtype=float)[finite]
        mask_keep = np.isin(raw, keep_keys)
        if mask_keep.any():
            out[v] = p_fin[mask_keep]
            n_after += int(mask_keep.sum())
    return out, {"n_views_active": n, "min_vote_count": min_count,
                 "n_voxels_kept": int(len(keep_keys)),
                 "points_before": int(n_before),
                 "points_after": int(n_after),
                 "wiped": not out}


def _neighbor_mask_subtraction(scene: str, oid: str,
                               masks: dict[str, np.ndarray]
                               ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    objs_dir = OFF_ARM / scene / "objects"
    other_masks: dict[str, np.ndarray] = {}
    for other in sorted(p for p in objs_dir.iterdir() if p.is_dir()):
        if other.name == oid:
            continue
        md = other / "evidence" / "mask"
        if not md.is_dir():
            continue
        for mp in sorted(md.glob("*.npy")):
            try:
                m = np.load(mp).astype(bool)
            except (OSError, ValueError):
                continue
            prev = other_masks.get(mp.stem)
            other_masks[mp.stem] = m if prev is None else (prev | m)
    cleaned = {}
    removed = 0
    total = 0
    for v, m in masks.items():
        total += int(m.sum())
        om = other_masks.get(v)
        if om is not None and om.shape == m.shape:
            c = m & ~om
            removed += int((m & om).sum())
        else:
            c = m
        if c.any():
            cleaned[v] = c
    return cleaned, {"pixels_before": int(total),
                     "pixels_removed_overlap": int(removed),
                     "wiped": not cleaned}


def _connected_components(masks: dict[str, np.ndarray]
                          ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    from scipy import ndimage
    cleaned: dict[str, np.ndarray] = {}
    n_comp_total = 0
    dropped = 0
    total = 0
    for v, m in masks.items():
        m = np.asarray(m, dtype=bool)
        total += int(m.sum())
        if not m.any():
            continue
        lab, n = ndimage.label(m, structure=np.ones((3, 3), dtype=int))
        if n == 0:
            continue
        areas = ndimage.sum(m, lab, index=range(1, n + 1))
        areas = np.asarray(areas, dtype=float)
        largest = float(areas.max())
        keep_ids = [i + 1 for i, a in enumerate(areas)
                    if a >= CC_MIN_FRACTION * largest]
        n_comp_total += int(n)
        kept = np.isin(lab, keep_ids)
        dropped += int((m & ~kept).sum())
        if kept.any():
            cleaned[v] = kept
    return cleaned, {"components_total": int(n_comp_total),
                     "pixels_dropped": int(dropped),
                     "pixels_before": int(total),
                     "wiped": not cleaned}


def _depth_edges(masks: dict[str, np.ndarray],
                 depths: dict[str, np.ndarray]
                 ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    cleaned: dict[str, np.ndarray] = {}
    dropped = 0
    total = 0
    for v, m in masks.items():
        depth = depths.get(v)
        m = np.asarray(m, dtype=bool)
        if depth is None or m.shape != depth.shape:
            continue
        total += int(m.sum())
        d = np.asarray(depth, dtype=np.float64)
        gx = np.abs(np.diff(d, axis=1, prepend=d[:, :1]))
        gy = np.abs(np.diff(d, axis=0, prepend=d[:1, :]))
        grad = np.maximum(gx, gy)
        keep = m & np.isfinite(d) & (d > 1e-6) & (grad <= DEPTH_EDGE_GRAD_M)
        dropped += int((m & ~keep).sum())
        if keep.any():
            cleaned[v] = keep
    return cleaned, {"pixels_before": int(total),
                     "pixels_dropped": int(dropped),
                     "wiped": not cleaned}


def _color_clustering(scene: str, oid: str, masks: dict[str, np.ndarray]
                      ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    from PIL import Image
    rgb_dir = P2_ROOT / scene / "runtime_input" / "rgb"
    cleaned: dict[str, np.ndarray] = {}
    total = 0
    kept_total = 0
    for v, m in masks.items():
        m = np.asarray(m, dtype=bool)
        total += int(m.sum())
        if not m.any():
            continue
        img_path = rgb_dir / f"{v}.png"
        if not img_path.exists():
            continue
        img = np.asarray(Image.open(img_path).convert("RGB"), dtype=np.float64)
        if img.shape[:2] != m.shape:
            continue
        ys, xs = np.nonzero(m)
        pixels = img[ys, xs]
        if len(pixels) == 0:
            continue
        # deterministic k-means: init at luminance 10/50/90 percentile pixels
        lum = pixels.mean(axis=1)
        order = np.argsort(lum)
        qs = [0.10, 0.50, 0.90]
        centers = np.stack([pixels[order[min(int(q * (len(order) - 1)),
                                             len(order) - 1)]]
                            for q in qs])
        labels = np.zeros(len(pixels), dtype=int)
        for _ in range(COLOR_ITERS):
            dist = ((pixels[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
            labels = np.argmin(dist, axis=1)
            new_centers = centers.copy()
            for k in range(COLOR_K):
                sel = labels == k
                if sel.any():
                    new_centers[k] = pixels[sel].mean(axis=0)
            if np.allclose(new_centers, centers):
                centers = new_centers
                break
            centers = new_centers
        counts = np.bincount(labels, minlength=COLOR_K)
        dominant = int(np.argmax(counts))
        keep_clusters = [k for k in range(COLOR_K)
                         if np.linalg.norm(centers[k] - centers[dominant])
                         <= COLOR_KEEP_DIST]
        keep = np.isin(labels, keep_clusters)
        kept = np.zeros_like(m, dtype=bool)
        kept[ys[keep], xs[keep]] = True
        kept_total += int(kept.sum())
        if kept.any():
            cleaned[v] = kept
    return cleaned, {"pixels_before": int(total),
                     "pixels_kept": int(kept_total),
                     "wiped": not cleaned}


def compute(out_path: Path | None = None) -> dict[str, Any]:
    from tools.phase18.mask_clean_probe import (
        _box_pred, _collect_points, _consensus_clean, _depth_gate, _evaluate,
    )

    variants = ["raw", "consensus_crop", "depth_gate", "cross_view_majority",
                "neighbor_mask_subtract", "connected_components",
                "depth_edges", "color_clustering"]
    results: dict[str, Any] = {}
    for mode, tag in (("gtframe", "arm2"), ("runtimeframe", "arm3")):
        per_variant = {v: {"passed": 0, "gt_total": 0} for v in variants}
        object_rows: list[dict[str, Any]] = []
        for scene in SCENES:
            from tools.phase14.entity_eval import _alignment as _scene_align
            scene_alignment = _scene_align(scene)
            gt_views_ = gt_views(scene)
            rt_cams = read_json(P2_ROOT / scene / "runtime_input" /
                                "cameras.json")
            rt_views = {str(v["name"]): v
                        for v in rt_cams.get("views") or []}
            pmap = plan_map(scene)
            preds = {v: {} for v in variants}
            for oid in sorted(pmap):
                obj_dir = OFF_ARM / scene / "objects" / oid
                if not obj_dir.is_dir():
                    continue
                masks, depths, views, _ = _mode_data(
                    scene, oid, mode, gt_views_, rt_views)
                # per-view raw points (same collection as P18 probe)
                raw_pts = _points_for_masks(masks, depths, views)
                if not raw_pts:
                    continue
                # P18 reference variants
                cc_pts, cc_stats = _consensus_clean(raw_pts)
                dg_pts, dg_stats = _depth_gate(raw_pts)
                fb_pts, _ = _depth_gate(cc_pts)
                # new baselines
                cvm_pts, cvm_stats = _cross_view_majority(raw_pts)
                nms_masks, nms_stats = _neighbor_mask_subtraction(
                    scene, oid, masks)
                nms_pts = _points_for_masks(nms_masks, depths, views)
                cc2_masks, cc2_stats = _connected_components(masks)
                cc2_pts = _points_for_masks(cc2_masks, depths, views)
                de_masks, de_stats = _depth_edges(masks, depths)
                de_pts = _points_for_masks(de_masks, depths, views)
                col_masks, col_stats = _color_clustering(scene, oid, masks)
                col_pts = _points_for_masks(col_masks, depths, views)
                variant_pts = {
                    "raw": raw_pts,
                    "consensus_crop": cc_pts,
                    "depth_gate": dg_pts,
                    "cross_view_majority": cvm_pts,
                    "neighbor_mask_subtract": nms_pts,
                    "connected_components": cc2_pts,
                    "depth_edges": de_pts,
                    "color_clustering": col_pts,
                }
                for name, pts in variant_pts.items():
                    box = _box_pred(pts, scene_alignment, mode)
                    if box is not None:
                        preds[name][oid] = box
                object_rows.append({
                    "scene_id": scene, "object_id": oid,
                    "raw_views": len(raw_pts),
                    "raw_points": int(sum(len(p) for p in raw_pts.values())),
                    "stats": {
                        "consensus_crop": cc_stats,
                        "depth_gate": dg_stats,
                        "cross_view_majority": cvm_stats,
                        "neighbor_mask_subtract": nms_stats,
                        "connected_components": cc2_stats,
                        "depth_edges": de_stats,
                        "color_clustering": col_stats,
                    },
                })
            for name in variants:
                r = _evaluate(scene, preds[name], pmap)
                per_variant[name]["passed"] += int(r["passed"])
                per_variant[name]["gt_total"] += int(r["gt_total"])
        summary = {}
        raw_pass = per_variant["raw"]["passed"]
        for name, agg in per_variant.items():
            t = agg["gt_total"] or 1
            summary[name] = {
                "passed": agg["passed"], "gt_total": agg["gt_total"],
                "obj_at_25": agg["passed"] / t,
                "delta_vs_raw_objects": int(agg["passed"] - raw_pass),
                "delta_vs_raw_obj_at_25": (agg["passed"] - raw_pass) / t,
            }
        results[tag] = {"mode": mode, "summary": summary,
                        "n_objects": len(object_rows),
                        "objects": object_rows}

    # decision support for sealing (no numeric gate is frozen; report only)
    def _best(tag: str) -> dict[str, Any]:
        s = results[tag]["summary"]
        name = max(s, key=lambda k: s[k]["obj_at_25"] if k != "raw" else -1)
        return {"variant": name, "obj_at_25": s[name]["obj_at_25"],
                "delta_objects_vs_raw": s[name]["delta_vs_raw_objects"]}

    payload = {
        "stage": "phase19_p0_cleaning_baselines",
        "generated_at": now(),
        "diagnostic_note": (
            "Zero model calls; deterministic mask cleaning; frozen assignment "
            "+ Obj@25%; evaluation-side only; probe not a mechanism."),
        "params": {
            "voxel_m": VOXEL_M,
            "depth_edge_grad_m": DEPTH_EDGE_GRAD_M,
            "cc_min_fraction_largest": CC_MIN_FRACTION,
            "color_k": COLOR_K,
            "color_keep_rgb_distance": COLOR_KEEP_DIST,
            "color_iters": COLOR_ITERS,
        },
        "definitions": {
            "cross_view_majority": (
                "keep 2 cm voxels observed in a strict majority of "
                "contributing views (count > n_active/2, min 1)"),
            "neighbor_mask_subtract": (
                "per view subtract union of all other plan objects' SAM masks "
                "in the same scene"),
            "connected_components": (
                "per view keep 8-connected components with area >= 5% of the "
                "largest component"),
            "depth_edges": (
                "per view drop mask pixels with max |depth gradient| > 0.05 m"),
            "color_clustering": (
                "per view deterministic 3-means on masked RGB pixels (init at "
                "luminance 10/50/90 percentile); keep clusters within RGB "
                "distance 60 of the dominant cluster centroid"),
            "reference_variants": "P18 consensus_crop / depth_gate",
        },
        "results": results,
        "sealing": {
            "best_arm2": _best("arm2"),
            "best_arm3": _best("arm3"),
            "note": ("pixel-level cleaning is a probe only (not a mechanism); "
                     "sealing decision goes to CP0 design review"),
        },
    }
    if out_path:
        write_json(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(P0_OUT / "cleaning_baselines.json"))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out))
    print(f"WROTE {args.out}")
    for tag, res in payload["results"].items():
        print(tag, {k: (v["passed"], round(v["obj_at_25"], 4))
                    for k, v in res["summary"].items()})
    print("best:", payload["sealing"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
