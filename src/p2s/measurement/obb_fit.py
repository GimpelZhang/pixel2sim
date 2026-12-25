"""Phase 12 P2: oriented bounding box (OBB) fit for measured objects.

Replaces the axis-aligned percentile box (AABB) as the measurement box fit:

1. **Yaw orientation** by rotating calipers: the points' 2-D convex hull is
   projected at candidate yaw angles (0.5 degree steps over a quarter turn) and
   the angle minimising the horizontal projection area wins.
2. **Extents** by robust 2-98 percentile projections along the chosen yaw axes
   and the vertical world axis (fixtures stand upright, so roll/pitch stay 0).
3. **Prior constraint**: the oriented dimensions are constrained by the
   category prior (``fixture_priors.constrain_box``) — extent/height upper
   bounds clip around the bottom face; low-confidence skipping is handled by
   the caller (``prior_calibration`` / ``precision``).
4. The OBB is returned as center / size / rotation (3x3, columns = local axes)
   plus its world AABB equivalent so callers can keep writing ``bbox`` JSON.

Deterministic, zero model calls, GT-free (runtime points / category priors
only).  ``fit_obb_from_evidence`` reuses ``precision.filtered_view_cloud``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

YAW_STEP_DEG = 0.5
DEFAULT_LO_PCT = 2.0
DEFAULT_HI_PCT = 98.0
MIN_POINTS = 10


def _rotation_from_yaw(yaw: float) -> np.ndarray:
    c, s = math.cos(yaw), math.sin(yaw)
    return np.asarray([[c, -s, 0.0],
                       [s, c, 0.0],
                       [0.0, 0.0, 1.0]], dtype=float)


def _xy_area(pts_xy: np.ndarray, yaw: float) -> tuple[float, np.ndarray, np.ndarray]:
    c, s = math.cos(yaw), math.sin(yaw)
    u = pts_xy[:, 0] * c + pts_xy[:, 1] * s
    v = -pts_xy[:, 0] * s + pts_xy[:, 1] * c
    lo = np.percentile(np.stack([u, v], axis=1), DEFAULT_LO_PCT, axis=0)
    hi = np.percentile(np.stack([u, v], axis=1), DEFAULT_HI_PCT, axis=0)
    return float(max(hi[0] - lo[0], 1e-9) * max(hi[1] - lo[1], 1e-9)), lo, hi


def yaw_from_rotating_calipers(points: np.ndarray,
                               step_deg: float = YAW_STEP_DEG) -> float:
    """Yaw (radians) minimising the robust horizontal projection area."""
    xy = np.asarray(points, dtype=float)[:, :2]
    step = math.radians(float(step_deg))
    best_yaw = 0.0
    best_area = float("inf")
    for k in range(int(round((math.pi / 2.0) / step)) + 1):
        yaw = k * step
        area, _, _ = _xy_area(xy, yaw)
        if area < best_area - 1e-12:
            best_area = area
            best_yaw = yaw
    return float(best_yaw)


def _world_axes(yaw: float) -> np.ndarray:
    """Local axes as columns: x' = (cos,sin,0), y' = (-sin,cos,0), z' = z."""
    c, s = math.cos(yaw), math.sin(yaw)
    return np.asarray([[c, -s, 0.0],
                       [s, c, 0.0],
                       [0.0, 0.0, 1.0]], dtype=float)


def _obb_from_points(points: np.ndarray, yaw: float,
                     lo_pct: float = DEFAULT_LO_PCT,
                     hi_pct: float = DEFAULT_HI_PCT) -> dict[str, Any]:
    axes = _world_axes(yaw)
    local = np.asarray(points, dtype=float) @ axes  # project onto local axes
    lo = np.percentile(local, lo_pct, axis=0)
    hi = np.percentile(local, hi_pct, axis=0)
    size_local = np.maximum(hi - lo, 1e-6)
    center_local = (lo + hi) / 2.0
    center = axes @ center_local
    corners = []
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                corners.append(center + axes @ (np.asarray([sx, sy, sz]) * size_local / 2.0))
    corners_arr = np.stack(corners, axis=0)
    aabb_lo = corners_arr.min(axis=0)
    aabb_hi = corners_arr.max(axis=0)
    return {
        "center": center.tolist(),
        "size": size_local.tolist(),
        "rotation": axes.tolist(),
        "yaw_rad": float(yaw),
        "min": aabb_lo.tolist(),
        "max": aabb_hi.tolist(),
        "aabb_center": ((aabb_lo + aabb_hi) / 2.0).tolist(),
        "aabb_size": (aabb_hi - aabb_lo).tolist(),
        "volume": float(np.prod(size_local)),
        "n_points": int(len(points)),
    }


def fit_obb(points: np.ndarray, *, category: str | None = None,
            priors: Mapping[str, Any] | None = None,
            lo_pct: float = DEFAULT_LO_PCT, hi_pct: float = DEFAULT_HI_PCT,
            constrain: bool = True) -> dict[str, Any] | None:
    """Robust oriented bounding box fit (rotating calipers + prior constraint).

    Returns ``None`` when fewer than ``MIN_POINTS`` finite points are given.
    When ``constrain`` is true the oriented dimensions are passed through the
    category prior (``fixture_priors.constrain_box``) and the clipped box is
    recomputed around the (bottom-anchored) constrained height.
    """
    pts = np.asarray(points, dtype=float)
    if pts.ndim != 2 or pts.shape[1] != 3:
        return None
    finite = np.isfinite(pts).all(axis=1)
    pts = pts[finite]
    if len(pts) < MIN_POINTS:
        return None
    yaw = yaw_from_rotating_calipers(pts)
    obb = _obb_from_points(pts, yaw, lo_pct=lo_pct, hi_pct=hi_pct)
    obb["prior_matched"] = False
    obb["clipped"] = False
    obb["untrusted"] = False
    obb["reasons"] = []
    if constrain and priors is not None:
        from p2s.measurement.fixture_priors import constrain_box

        box_in = {"center": obb["center"], "size": obb["size"],
                  "min": [obb["center"][i] - obb["size"][i] / 2.0 for i in range(3)],
                  "max": [obb["center"][i] + obb["size"][i] / 2.0 for i in range(3)]}
        constrained = constrain_box(category, box_in, priors=priors)
        new_size = [float(v) for v in constrained["bbox"]["size"]]
        new_center = [float(v) for v in constrained["bbox"]["center"]]
        axes = np.asarray(obb["rotation"], dtype=float)
        local_half = np.asarray(new_size, dtype=float) / 2.0
        corners = []
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                for sz in (-1.0, 1.0):
                    corners.append(np.asarray(new_center)
                                   + axes @ (np.asarray([sx, sy, sz]) * local_half))
        corners_arr = np.stack(corners, axis=0)
        aabb_lo, aabb_hi = corners_arr.min(axis=0), corners_arr.max(axis=0)
        obb.update({
            "center": new_center,
            "size": new_size,
            "min": aabb_lo.tolist(), "max": aabb_hi.tolist(),
            "aabb_center": ((aabb_lo + aabb_hi) / 2.0).tolist(),
            "aabb_size": (aabb_hi - aabb_lo).tolist(),
            "volume": float(np.prod(new_size)),
            "prior_matched": bool((constrained.get("prior") or {}).get("matched")),
            "clipped": bool(constrained.get("clipped")),
            "untrusted": bool(constrained.get("untrusted")),
            "reasons": list(constrained.get("reasons") or []),
        })
    return obb


def fit_obb_from_evidence(object_dir: str | Path, *,
                          category: str | None = None,
                          priors: Mapping[str, Any] | None = None,
                          cluster_radius_m: float = 0.25,
                          depth_tol_m: float = 0.05,
                          constrain: bool = True) -> dict[str, Any] | None:
    """OBB fit from an object's runtime mask+depth evidence (GT-free)."""
    from p2s.measurement.precision import (filtered_view_cloud, _cluster_views)

    object_dir = Path(object_dir)
    try:
        cameras = json.loads((object_dir / "cameras.json").read_text(
            encoding="utf-8")) or {}
    except (OSError, ValueError):
        return None
    if not cameras:
        return None
    facts = {}
    try:
        facts = json.loads((object_dir / "facts.json").read_text(
            encoding="utf-8")) or {}
    except (OSError, ValueError):
        facts = {}
    if category is None:
        category = facts.get("category")
        if not category:
            try:
                category = json.loads((object_dir / "object.json").read_text(
                    encoding="utf-8")).get("category_name")
            except (OSError, ValueError):
                category = None
    reference_center = (facts.get("bbox") or {}).get("center")
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    items: list[dict[str, Any]] = []
    for name, view in sorted(views.items()):
        mp = object_dir / "evidence" / "mask" / f"{name}.npy"
        dp = object_dir / "evidence" / "depth" / f"{name}.npy"
        if not mp.exists() or not dp.exists():
            continue
        try:
            mask = np.asarray(np.load(mp), dtype=bool)
            depth = np.asarray(np.load(dp), dtype=float)
        except (OSError, ValueError):
            continue
        if mask.shape != depth.shape:
            continue
        cloud = filtered_view_cloud(mask, depth, view, depth_tol_m=depth_tol_m)
        if cloud is not None:
            cloud["view"] = name
            items.append(cloud)
    if not items:
        return None
    clusters = _cluster_views(items, cluster_radius_m,
                              reference_center=reference_center)
    if not clusters:
        return None
    cluster = clusters[0]
    chunks = [items[i]["points"] for i in cluster["views"]
              if len(items[i]["points"]) > 0]
    points = np.concatenate(chunks, axis=0)
    obb = fit_obb(points, category=category, priors=priors,
                  constrain=constrain)
    if obb is None:
        return None
    obb["object_id"] = object_dir.name
    obb["category"] = category
    obb["n_views"] = int(cluster.get("n_views", 0))
    obb["views"] = list(cluster.get("view_names") or [])
    obb["center_dispersion_m"] = float(cluster.get("center_dispersion_m", 0.0))
    obb["size_dispersion_m"] = float(cluster.get("size_dispersion_m", 0.0))
    obb["method"] = "phase12_obb_rotating_calipers_prior"
    obb["model_calls"] = 0
    return obb


def aabb_from_obb(obb: Mapping[str, Any]) -> dict[str, Any]:
    """World AABB dict (min/max/center/size) equivalent of an OBB."""
    return {
        "min": [float(v) for v in obb["min"]],
        "max": [float(v) for v in obb["max"]],
        "center": [float(v) for v in obb["aabb_center"]],
        "size": [float(v) for v in obb["aabb_size"]],
    }
