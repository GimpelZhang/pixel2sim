"""Voxel-vote depth carving of object bounds (new in Phase 3, P1).

For every view, mask pixels with a valid metric depth are back-projected to world
space using the OpenCV camera (K, T_world_to_cam).  Points are binned on a 2 cm
voxel grid; a voxel is occupied when at least ``min_support`` distinct views and
``min_hits`` points land in it.  The object box is the tight box of occupied
voxel centres.  The raw (unvoted) point box is reported alongside for diagnosis.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence

import numpy as np

DEFAULT_VOXEL_M = 0.02


def _view_lookup(cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    views = cameras["views"] if isinstance(cameras, Mapping) else cameras
    return {str(view["name"]): dict(view) for view in views}


def backproject_view(mask: np.ndarray, depth: np.ndarray,
                     view: Mapping[str, Any]) -> np.ndarray:
    """Masked pixels -> world points (N, 3); OpenCV K / world-to-camera T."""
    depth = np.asarray(depth, dtype=np.float64)
    mask = np.asarray(mask, dtype=bool)
    if depth.shape != mask.shape:
        raise ValueError(f"mask {mask.shape} and depth {depth.shape} differ for view "
                         f"{view.get('name')!r}")
    ys, xs = np.nonzero(mask & np.isfinite(depth) & (depth > 1e-6))
    if len(xs) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    k = np.asarray(view["K"], dtype=np.float64)
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    z = depth[ys, xs]
    x = (xs + 0.5 - k[0, 2]) * z / k[0, 0]
    y = (ys + 0.5 - k[1, 2]) * z / k[1, 1]
    cam = np.stack([x, y, z], axis=1)
    # world = R^T (p_cam - t), matching p2s.perception.align
    return (cam - t[:3, 3]) @ t[:3, :3]


def carve_points(masks: Mapping[str, np.ndarray], depths: Mapping[str, np.ndarray],
                 cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
                 ) -> dict[str, np.ndarray]:
    """Back-project every view; returns per-view world points."""
    lookup = _view_lookup(cameras)
    out: dict[str, np.ndarray] = {}
    for name, mask in masks.items():
        if name not in lookup:
            continue
        if name not in depths:
            continue
        out[name] = backproject_view(mask, depths[name], lookup[name])
    return out


def _box(points: np.ndarray) -> dict[str, list[float]]:
    lo = points.min(axis=0)
    hi = points.max(axis=0)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "size": (hi - lo).tolist(), "center": ((lo + hi) / 2.0).tolist()}


def carve_bbox(masks: Mapping[str, np.ndarray], depths: Mapping[str, np.ndarray],
               cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
               *, voxel_m: float = DEFAULT_VOXEL_M,
               min_support: int | None = None,
               min_hits: int = 2) -> dict[str, Any]:
    """Return a JSON-serializable carved bounding box and its statistics."""
    per_view = carve_points(masks, depths, cameras)
    per_view = {name: points for name, points in per_view.items() if len(points)}
    if not per_view:
        raise ValueError("no valid masked depth points in any view")

    names = sorted(per_view)
    n_views = len(names)
    if min_support is None:
        # Two views are required whenever three or more are available; a
        # single-view crop falls back to one so the measurement still works.
        min_support = 2 if n_views >= 3 else 1

    all_points = np.concatenate([per_view[name] for name in names], axis=0)
    raw = _box(all_points)

    origin = all_points.min(axis=0) - voxel_m
    support: Counter[tuple[int, int, int]] = Counter()
    hits: Counter[tuple[int, int, int]] = Counter()
    for name in names:
        idx = np.floor((per_view[name] - origin) / voxel_m).astype(np.int64)
        uniq, counts = np.unique(idx, axis=0, return_counts=True)
        for voxel in map(tuple, uniq.tolist()):
            support[voxel] += 1
        for voxel, count in zip(map(tuple, uniq.tolist()), counts.tolist()):
            hits[voxel] += int(count)

    occupied = [voxel for voxel in support
                if support[voxel] >= min_support and hits[voxel] >= min_hits]
    fallback = False
    if not occupied:
        # Too little cross-view agreement (small or single-view crops): fall back
        # to all points, and say so instead of silently returning an empty box.
        fallback = True
        occupied_box = raw
    else:
        vox = np.asarray(occupied, dtype=np.float64)
        centres = origin + (vox + 0.5) * voxel_m
        occupied_box = _box(centres)

    return {
        "bbox": occupied_box,
        "raw_bbox": raw,
        "voxel_m": voxel_m,
        "views_used": names,
        "n_views": n_views,
        "min_support": min_support,
        "min_hits": min_hits,
        "n_occupied_voxels": len(occupied),
        "n_points": int(len(all_points)),
        "fallback_to_raw": fallback,
        "source": {"kind": "observed", "method": "depth_carving_voxel_vote"},
    }
