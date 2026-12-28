"""Phase 19 P2: evidence-adaptive chain dispatch + simple-box facts writer.

Frozen interface (Phase 19 plan §6 / docs/phase19/specs.md):

  * switch: ``P2S_EVIDENCE_ADAPTIVE_CHAIN`` (default off);
  * dispatch happens AFTER facts generation:
      - trust(o) -> ``simple_box`` facts writer: 5/95 percentile box of the
        runtime visible points; fewer than 32 points -> fall back to the
        original chain and mark untrusted;
      - non-trust -> original chain unchanged;
  * skipped submodules on the trust path: prior_calibration size inflation,
    scale_refit, box_refit secondary correction; retained: OBB orientation
    estimate (kept from existing facts) and delivery pose writing (caller);
  * runtime GT-free trust proxy (frozen):
        trust(o) = (nonempty_mask_views >= 3)
               AND (median pairwise reprojection IoU of nonempty views >= 0.6)
               AND (runtime projected convex-hull mask pixel fraction >= 0.5)

All quantities here are runtime-only (masks/depth/cameras); no GT reads.
"""

from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from p2s.perception.prompt_regen import load_evidence_masks

MIN_SIMPLE_POINTS = 32
LOW_PERCENTILE = 5.0
HIGH_PERCENTILE = 95.0
TRUST_MIN_NONEMPTY_VIEWS = 3
TRUST_MIN_REPROJECTION_IOU = 0.6
TRUST_MIN_HULL_FRACTION = 0.5
MAX_PROJ_POINTS = 20000
SKIPPED_SUBMODULES = (
    "prior_calibration_size_inflation",
    "scale_refit",
    "box_refit_secondary_correction",
)
RETAINED = ("obb_orientation_estimate", "delivery_pose_writing")


def evidence_adaptive_enabled() -> bool:
    return str(os.environ.get("P2S_EVIDENCE_ADAPTIVE_CHAIN", "")
               ).strip().lower() in ("1", "true", "yes", "on")


def _load_runtime_evidence(object_dir: str | Path,
                           masks: Mapping[str, np.ndarray] | None = None
                           ) -> tuple[dict[str, np.ndarray],
                                      dict[str, np.ndarray],
                                      dict[str, Any]]:
    object_dir = Path(object_dir)
    if masks is None:
        masks = load_evidence_masks(object_dir)
    depths: dict[str, np.ndarray] = {}
    dd = object_dir / "evidence" / "depth"
    if dd.is_dir():
        for p in sorted(dd.glob("*.npy")):
            try:
                depths[p.stem] = np.load(p).astype(np.float64)
            except (OSError, ValueError):
                continue
    cameras: dict[str, Any] = {}
    for p in (object_dir / "cameras.json",
              object_dir / "evidence" / "cameras.json"):
        if p.exists():
            try:
                cameras = json.loads(p.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                cameras = {}
            if cameras:
                break
    return (dict(masks or {}), depths, cameras)


def _views_lookup(cameras: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(v["name"]): v for v in cameras.get("views") or []}


def _backproject_view_local(mask: np.ndarray, depth: np.ndarray,
                            view: Mapping[str, Any]) -> np.ndarray:
    from p2s.measurement.carving import backproject_view
    valid = np.asarray(mask, dtype=bool) & np.isfinite(depth) & (depth > 1e-6)
    if not valid.any():
        return np.zeros((0, 3), dtype=float)
    pts = backproject_view(valid, depth, view)
    return pts[np.isfinite(pts).all(axis=1)]


def _view_points(masks: Mapping[str, np.ndarray],
                 depths: Mapping[str, np.ndarray],
                 views: Mapping[str, dict[str, Any]]
                 ) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    for name in sorted(masks):
        depth = depths.get(name)
        view = views.get(name)
        if depth is None or view is None:
            continue
        m = np.asarray(masks[name], dtype=bool)
        if m.shape != np.asarray(depth).shape:
            continue
        pts = _backproject_view_local(m, depth, view)
        if len(pts):
            out[name] = pts
    return out


def simple_box_from_masks(masks: Mapping[str, np.ndarray],
                          depths: Mapping[str, np.ndarray],
                          cameras: Mapping[str, Any]
                          ) -> dict[str, Any]:
    """5/95 percentile simple box over runtime visible masked depth points."""
    views = _views_lookup(cameras)
    per_view = _view_points(masks, depths, views)
    pts = (np.concatenate(list(per_view.values()), axis=0)
           if per_view else np.zeros((0, 3)))
    n = int(len(pts))
    if n < MIN_SIMPLE_POINTS:
        return {"ok": False, "reason": "points_lt_32", "n_points": n,
                "views": sorted(per_view)}
    lo = np.percentile(pts, LOW_PERCENTILE, axis=0)
    hi = np.percentile(pts, HIGH_PERCENTILE, axis=0)
    return {
        "ok": True,
        "n_points": n,
        "views": sorted(per_view),
        "box": {
            "min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "size": (hi - lo).tolist(),
        },
    }


def _reprojection_consistency(per_view_pts: Mapping[str, np.ndarray],
                              masks: Mapping[str, np.ndarray],
                              depths: Mapping[str, np.ndarray],
                              views: Mapping[str, dict[str, Any]]
                              ) -> dict[str, Any]:
    """Occlusion-aware reprojection precision (instrument correction A5).

    consistency(A->B) = visible projected points (|z - depth_B| <= 0.03 m)
    landing inside mask(B) / visible projected points; median over ordered
    pairs with denominator >= 32.  Threshold (0.6) unchanged.
    """
    names = sorted(per_view_pts)
    vals: list[float] = []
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
            vals.append(float(int(hit.sum()) / denom))
    if not vals:
        return {"median": None, "n_view_pairs": 0}
    return {"median": float(np.median(vals)), "n_view_pairs": len(vals),
            "min": float(min(vals)), "max": float(max(vals))}


def _convex_hull_2d(points_2d: np.ndarray) -> np.ndarray:
    pts = np.unique(np.asarray(points_2d, dtype=float), axis=0)
    if len(pts) < 3:
        return np.zeros((0, 2))
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[np.ndarray] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[np.ndarray] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.asarray(lower[:-1] + upper[:-1], dtype=float)


def _points_in_convex_polygon(points_2d: np.ndarray,
                              poly: np.ndarray) -> np.ndarray:
    if len(poly) < 3 or len(points_2d) == 0:
        return np.zeros(len(points_2d), dtype=bool)
    inside = np.ones(len(points_2d), dtype=bool)
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        edge = b - a
        rel = points_2d - a
        cross = edge[0] * rel[:, 1] - edge[1] * rel[:, 0]
        inside &= cross >= -1e-9
    return inside


def _hull_mask_pixel_fraction(masks: Mapping[str, np.ndarray],
                              per_view_pts: Mapping[str, np.ndarray],
                              views: Mapping[str, dict[str, Any]]
                              ) -> dict[str, Any]:
    all_pts = [p for p in per_view_pts.values() if len(p)]
    if not all_pts:
        return {"median": None, "per_view": {}}
    cloud = np.concatenate(all_pts, axis=0)
    if len(cloud) > 5000:
        stride = int(np.ceil(len(cloud) / 5000))
        cloud = cloud[::stride]
    try:
        from scipy.spatial import ConvexHull
        hull = ConvexHull(cloud)
        verts = cloud[hull.vertices]
    except Exception:
        verts = cloud
    fractions: dict[str, float] = {}
    for name in sorted(per_view_pts):
        view = views.get(name)
        mask = masks.get(name)
        if view is None or mask is None:
            continue
        k = np.asarray(view["K"], dtype=float)
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        cam = verts @ t[:3, :3].T + t[:3, 3]
        ok = cam[:, 2] > 1e-6
        if not ok.any():
            fractions[name] = 0.0
            continue
        u = k[0, 0] * cam[ok, 0] / cam[ok, 2] + k[0, 2]
        v = k[1, 1] * cam[ok, 1] / cam[ok, 2] + k[1, 2]
        poly = _convex_hull_2d(np.stack([u, v], axis=1))
        ys, xs = np.nonzero(np.asarray(mask, dtype=bool))
        if len(xs) == 0:
            fractions[name] = 0.0
            continue
        centres = np.stack([xs + 0.5, ys + 0.5], axis=1)
        inside = _points_in_convex_polygon(centres, poly)
        fractions[name] = float(inside.mean())
    if not fractions:
        return {"median": None, "per_view": {}}
    return {"median": float(np.median(list(fractions.values()))),
            "per_view": fractions}


def trust_metrics(masks: Mapping[str, np.ndarray],
                  depths: Mapping[str, np.ndarray],
                  cameras: Mapping[str, Any]) -> dict[str, Any]:
    """Frozen runtime GT-free trust proxy metrics."""
    views = _views_lookup(cameras)
    per_view_pts = _view_points(masks, depths, views)
    nonempty_views = sum(1 for m in masks.values()
                         if m is not None and bool(np.asarray(m).any()))
    consistency = _reprojection_consistency(per_view_pts, masks, depths,
                                            views)
    hull = _hull_mask_pixel_fraction(masks, per_view_pts, views)
    reproj = consistency.get("median")
    hull_med = hull.get("median")
    cond_views = bool(nonempty_views >= TRUST_MIN_NONEMPTY_VIEWS)
    cond_reproj = bool(reproj is not None
                       and reproj >= TRUST_MIN_REPROJECTION_IOU)
    cond_hull = bool(hull_med is not None
                     and hull_med >= TRUST_MIN_HULL_FRACTION)
    return {
        "trust": bool(cond_views and cond_reproj and cond_hull),
        "nonempty_mask_views": int(nonempty_views),
        "reprojection_iou_median": reproj,
        "hull_mask_pixel_fraction_median": hull_med,
        "conditions": {
            "nonempty_views_ge_3": cond_views,
            "reprojection_iou_median_ge_0.6": cond_reproj,
            "hull_mask_pixel_fraction_ge_0.5": cond_hull,
        },
        "thresholds": {
            "nonempty_mask_views_min": TRUST_MIN_NONEMPTY_VIEWS,
            "reprojection_iou_median_min": TRUST_MIN_REPROJECTION_IOU,
            "hull_mask_pixel_fraction_min": TRUST_MIN_HULL_FRACTION,
        },
        "hull_per_view": hull.get("per_view"),
    }


def trust_for_object(object_dir: str | Path, *,
                     masks: Mapping[str, np.ndarray] | None = None
                     ) -> dict[str, Any]:
    m, d, c = _load_runtime_evidence(object_dir, masks=masks)
    if not m or not d or not c:
        return {"trust": False, "reason": "missing_runtime_evidence",
                "nonempty_mask_views": 0,
                "reprojection_iou_median": None,
                "hull_mask_pixel_fraction_median": None}
    return trust_metrics(m, d, c)


def _shift_box(box: Mapping[str, Any], delta: np.ndarray) -> dict[str, Any]:
    lo = np.asarray(box["min"], dtype=float) + delta
    hi = np.asarray(box["max"], dtype=float) + delta
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "size": (hi - lo).tolist()}


def dispatch_adaptive_facts(current_facts: Mapping[str, Any],
                            object_dir: str | Path, entry: Mapping[str, Any],
                            *, masks: Mapping[str, np.ndarray] | None = None,
                            force_switch: bool | None = None
                            ) -> dict[str, Any]:
    """Single P2 dispatch point operating on facts after generation.

    Returns a decision dict; when ``used`` is true ``new_facts`` holds the
    simple_box facts (5/95 percentile box) and ``delta`` is the centre shift
    to apply to the delivered pose.  When ``used`` is false the original
    chain facts are kept unchanged (untrusted or switch off).
    """
    enabled = (evidence_adaptive_enabled() if force_switch is None
               else bool(force_switch))
    if not enabled:
        return {"used": False, "reason": "switch_off", "trust": None,
                "new_facts": None, "delta": None,
                "skipped_submodules": list(SKIPPED_SUBMODULES),
                "retained": list(RETAINED)}
    masks_use, depths, cameras = _load_runtime_evidence(object_dir,
                                                        masks=masks)
    if not masks_use or not depths or not cameras:
        return {"used": False, "reason": "missing_runtime_evidence",
                "trust": None, "new_facts": None, "delta": None,
                "skipped_submodules": list(SKIPPED_SUBMODULES),
                "retained": list(RETAINED)}
    trust = trust_metrics(masks_use, depths, cameras)
    if not trust["trust"]:
        return {"used": False, "reason": "untrusted_evidence",
                "trust": trust, "new_facts": None, "delta": None,
                "skipped_submodules": list(SKIPPED_SUBMODULES),
                "retained": list(RETAINED)}
    simple = simple_box_from_masks(masks_use, depths, cameras)
    if not simple.get("ok"):
        return {"used": False,
                "reason": "points_lt_32_fallback_untrusted",
                "fallback_untrusted": True,
                "trust": trust, "simple_box": simple, "new_facts": None,
                "delta": None,
                "skipped_submodules": list(SKIPPED_SUBMODULES),
                "retained": list(RETAINED)}
    new_facts = json.loads(json.dumps(dict(current_facts)))
    old_bbox = dict(current_facts.get("bbox") or {})
    old_center = old_bbox.get("center")
    new_box = simple["box"]
    new_facts["bbox"] = new_box
    new_facts["source"] = {
        "kind": (current_facts.get("source") or {}).get("kind", "inferred"),
        "method": "simple_box_5_95_percentile",
        "mask": "perceived:sam3",
        "depth": "perceived:moge",
    }
    new_facts["views"] = list(simple["views"])
    conf = dict(current_facts.get("confidence") or {})
    # retain OBB orientation estimate fields (yaw_rad / obb_size / etc.)
    conf.update({
        "kind": "high", "untrusted": False,
        "method": "simple_box_5_95_percentile",
        "n_views": len(simple["views"]),
        "phase19_p2_evidence_adaptive": True,
    })
    new_facts["confidence"] = conf
    new_facts["evidence_adaptive"] = {
        "trust": trust,
        "simple_box": {"n_points": simple["n_points"],
                       "views": simple["views"]},
        "skipped_submodules": list(SKIPPED_SUBMODULES),
        "retained": list(RETAINED),
    }
    delta = None
    if old_center is not None:
        delta = (np.asarray(new_box["center"], dtype=float)
                 - np.asarray(old_center, dtype=float)).tolist()
    return {"used": True, "reason": "trusted_simple_box",
            "trust": trust, "simple_box": simple, "new_facts": new_facts,
            "old_center": old_center, "new_center": new_box["center"],
            "delta": delta, "skipped_submodules": list(SKIPPED_SUBMODULES),
            "retained": list(RETAINED)}
