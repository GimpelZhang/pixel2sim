"""Local 3D clusters for the fixture depth-region fallback (Phase 3 C5 repair).

The old fallback fitted one box over every near-surface point in a quadrant,
which produced metre-wide boxes for a drawer or a dishwasher.  Points are now
grouped into 3D voxel components; a component is a candidate object, and the
component closest to the crop centre (where the planner expects the instance)
is measured.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np


def cluster_region_points(points: np.ndarray, *, voxel_m: float = 0.05,
                          min_points: int = 50) -> list[np.ndarray]:
    """Split world points into 26-connected voxel components."""
    from scipy import ndimage

    points = np.asarray(points, dtype=float)
    if len(points) < min_points:
        return []
    origin = points.min(axis=0) - voxel_m
    index = np.floor((points - origin) / voxel_m).astype(np.int64)
    shape = index.max(axis=0) + 1
    grid = np.zeros(tuple(int(v) for v in shape), dtype=bool)
    grid[index[:, 0], index[:, 1], index[:, 2]] = True
    labels, count = ndimage.label(grid, structure=np.ones((3, 3, 3), dtype=int))
    if count == 0:
        return []
    point_labels = labels[index[:, 0], index[:, 1], index[:, 2]]
    clusters = []
    for label in range(1, count + 1):
        mask = point_labels == label
        if int(mask.sum()) >= min_points:
            clusters.append(points[mask])
    return clusters


def _views(cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]]) -> list[dict]:
    views = cameras["views"] if isinstance(cameras, Mapping) else cameras
    return [dict(view) for view in views]


def cluster_image_distance(cluster: np.ndarray,
                           cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
                           resolution: Sequence[float] | None = None) -> float:
    """Mean normalised distance from the cluster's projection to the crop centre."""
    views = _views(cameras)
    centre = None
    if resolution and len(resolution) >= 2:
        centre = (float(resolution[0]) / 2.0, float(resolution[1]) / 2.0)
    centroid = np.asarray(cluster, dtype=float).mean(axis=0)
    distances = []
    for view in views:
        try:
            k = np.asarray(view["K"], dtype=float)
            t = np.asarray(view["T_world_to_cam"], dtype=float)
        except (KeyError, TypeError, ValueError):
            continue
        cam = t[:3, :3] @ centroid + t[:3, 3]
        if cam[2] <= 1e-6:
            continue
        uv = k @ cam
        u, v = uv[0] / uv[2], uv[1] / uv[2]
        width = 2.0 * k[0, 2]
        height = 2.0 * k[1, 2]
        cx, cy = centre if centre else (width / 2.0, height / 2.0)
        if not (0.0 <= u < width and 0.0 <= v < height):
            continue
        distances.append(float(np.hypot((u - cx) / width, (v - cy) / height)))
    return float(np.mean(distances)) if distances else float("inf")


def order_clusters(clusters: list[np.ndarray],
                   cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
                   resolution: Sequence[float] | None = None) -> list[np.ndarray]:
    """Sort clusters by closeness to the crop centre (nearest first)."""
    scored = []
    for order, cluster in enumerate(clusters):
        score = cluster_image_distance(cluster, cameras, resolution)
        scored.append((score, order, cluster))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [cluster for _, _, cluster in scored]


def cluster_box(cluster: np.ndarray, low: float = 2.0,
                high: float = 98.0) -> dict[str, list[float]]:
    lo = np.percentile(cluster, low, axis=0)
    hi = np.percentile(cluster, high, axis=0)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "size": (hi - lo).tolist(), "center": ((lo + hi) / 2.0).tolist()}
