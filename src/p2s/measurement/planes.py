"""RANSAC plane fitting over scene depth (new in Phase 3, P1).

Consumes the same OpenCV camera convention as the carving module.  Each scene
view's depth map is back-projected through the object mask (or the full valid
depth when no mask is given); planes are extracted iteratively, largest support
first, until too few inliers remain.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.carving import _view_lookup, backproject_view

MAX_POINTS = 200_000


def _gather(depths: Mapping[str, np.ndarray],
            cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
            masks: Mapping[str, np.ndarray] | None,
            rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    lookup = _view_lookup(cameras)
    points: list[np.ndarray] = []
    view_ids: list[np.ndarray] = []
    for index, name in enumerate(sorted(depths)):
        if name not in lookup:
            continue
        depth = np.asarray(depths[name], dtype=np.float64)
        mask = np.asarray(masks[name], dtype=bool) if masks and name in masks \
            else np.isfinite(depth) & (depth > 1e-6)
        pts = backproject_view(mask, depth, lookup[name])
        if len(pts):
            points.append(pts)
            view_ids.append(np.full(len(pts), index, dtype=np.int32))
    if not points:
        return np.zeros((0, 3)), np.zeros((0,), dtype=np.int32)
    pts = np.concatenate(points, axis=0)
    ids = np.concatenate(view_ids, axis=0)
    if len(pts) > MAX_POINTS:
        pick = rng.choice(len(pts), size=MAX_POINTS, replace=False)
        pts, ids = pts[pick], ids[pick]
    return pts, ids


def fit_planes(depths: Mapping[str, np.ndarray],
               cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
               *, masks: Mapping[str, np.ndarray] | None = None,
               tol_m: float = 0.008, max_planes: int = 5,
               iterations: int = 300, min_inliers: int = 200,
               seed: int = 0) -> dict[str, Any]:
    """Return ``{"planes": [...], "points": N, "views": [...]}``."""
    rng = np.random.default_rng(seed)
    pts, ids = _gather(depths, cameras, masks, rng)
    if len(pts) < 3:
        raise ValueError("not enough valid depth points to fit planes")

    remaining = np.arange(len(pts))
    planes: list[dict[str, Any]] = []
    for _ in range(max_planes):
        if len(remaining) < max(3, min_inliers):
            break
        best_inliers: np.ndarray | None = None
        best_normal: np.ndarray | None = None
        best_d = 0.0
        for _ in range(iterations):
            sample = rng.choice(remaining, size=3, replace=False)
            p0, p1, p2 = pts[sample]
            normal = np.cross(p1 - p0, p2 - p0)
            norm = float(np.linalg.norm(normal))
            if norm < 1e-9:
                continue
            normal = normal / norm
            d = -float(normal @ p0)
            dist = np.abs(pts[remaining] @ normal + d)
            inliers = remaining[dist <= tol_m]
            if best_inliers is None or len(inliers) > len(best_inliers):
                best_inliers, best_normal, best_d = inliers, normal, d
        if best_inliers is None or len(best_inliers) < min_inliers:
            break
        inlier_ids = ids[best_inliers]
        support = int(len(np.unique(inlier_ids)))
        planes.append({
            "normal": best_normal.tolist(),
            "offset": best_d,
            "inlier_count": int(len(best_inliers)),
            "inlier_fraction": float(len(best_inliers) / len(pts)),
            "support_views": support,
            "tol_m": tol_m,
        })
        remaining = np.setdiff1d(remaining, best_inliers, assume_unique=False)

    lookup = _view_lookup(cameras)
    return {
        "planes": planes,
        "n_points": int(len(pts)),
        "views": sorted(name for name in depths if name in lookup),
        "residual_points": int(len(remaining)),
        "source": {"kind": "observed", "method": "ransac_planes"},
    }
