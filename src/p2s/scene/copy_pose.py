"""Same-type copy posing (Phase 4 P4, paper A.2.2).

A planner marks repeated objects as a ``kind_row`` (count, spacing, facing).
One built copy is the template; every further copy is placed by a 5-degree yaw
grid and a 4 cm translation grid (+-0.2 m).  The score is the paper's mixture

    normalized depth gap + (1 - silhouette agreement)

where the depth gap is the mean distance from template points to the observed
surface, truncated at 0.15 m and divided by that truncation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

DEFAULT_YAW_STEP_DEG = 5.0
DEFAULT_GRID_STEP_M = 0.04
DEFAULT_GRID_HALF_M = 0.2
DEFAULT_YAW_HALF_DEG = 30.0
DEFAULT_TRUNCATION_M = 0.15


@dataclass(frozen=True)
class Pose:
    xyz: tuple[float, float, float]
    yaw_deg: float


def rotation_y(yaw_deg: float) -> np.ndarray:
    angle = math.radians(float(yaw_deg))
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def normalize_row_entry(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """Validate/annotate a planner ``kind_row`` entry; None when absent."""
    row = entry.get("kind_row")
    if row is None:
        return None
    if not isinstance(row, Mapping):
        raise ValueError("kind_row must be an object")
    count = int(row.get("count") or 0)
    spacing = float(row.get("spacing_m") or 0.0)
    facing = float(row.get("facing_deg") or 0.0)
    if count < 2:
        raise ValueError("kind_row.count must be >= 2")
    if not (0.0 < spacing <= 2.0):
        raise ValueError("kind_row.spacing_m must be in (0, 2]")
    return {"count": count, "spacing_m": spacing, "facing_deg": facing}


def project(points: np.ndarray, view: Mapping[str, Any]
            ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = points @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    valid = z > 1e-6
    u = np.zeros(len(points))
    v = np.zeros(len(points))
    u[valid] = k[0, 0] * cam[valid, 0] / z[valid] + k[0, 2]
    v[valid] = k[1, 1] * cam[valid, 1] / z[valid] + k[1, 2]
    return u, v, z


def _target_tree(points: np.ndarray):
    from scipy.spatial import cKDTree

    return cKDTree(np.asarray(points, dtype=float)) if len(points) else None


def score_pose(template_points: np.ndarray, pose: Pose,
               views: Sequence[Mapping[str, Any]],
               *, truncation_m: float = DEFAULT_TRUNCATION_M) -> dict[str, Any]:
    """Depth gap plus 1 - silhouette agreement, averaged over views."""
    points = np.asarray(template_points, dtype=float)
    transformed = points @ rotation_y(pose.yaw_deg).T + np.asarray(pose.xyz)
    gaps: list[float] = []
    agreements: list[float] = []
    for view in views:
        tree = view.get("_tree")
        target = view.get("target_points")
        mask = np.asarray(view.get("mask"), dtype=bool) if view.get("mask") is not None else None
        if tree is None and target is not None:
            tree = _target_tree(target)
        if tree is not None and len(transformed):
            distances, _ = tree.query(transformed)
            gaps.append(float(np.mean(np.minimum(distances, truncation_m)
                                      / truncation_m)))
        if mask is not None:
            u, v, z = project(transformed, view)
            height, width = mask.shape
            valid = (z > 1e-6)
            ui = np.rint(u).astype(np.int64)
            vi = np.rint(v).astype(np.int64)
            inside = (valid & (ui >= 0) & (ui < width) & (vi >= 0) & (vi < height))
            hits = np.zeros(len(points), dtype=bool)
            hits[inside] = mask[vi[inside], ui[inside]]
            agreements.append(float(hits.mean()))
    gap = float(np.mean(gaps)) if gaps else 0.0
    agreement = float(np.mean(agreements)) if agreements else 0.0
    return {"score": gap + (1.0 - agreement), "depth_gap": gap,
            "silhouette_agreement": agreement}


def search_pose(template_points: np.ndarray,
                views: Sequence[Mapping[str, Any]],
                initial: Pose, *,
                yaw_step_deg: float = DEFAULT_YAW_STEP_DEG,
                grid_step_m: float = DEFAULT_GRID_STEP_M,
                grid_half_m: float = DEFAULT_GRID_HALF_M,
                yaw_half_deg: float = DEFAULT_YAW_HALF_DEG,
                truncation_m: float = DEFAULT_TRUNCATION_M,
                untrusted_views: Sequence[str] | None = None) -> dict[str, Any]:
    """5-degree yaw x 4 cm translation grid search around ``initial``.

    Phase 16 P3: views marked untrusted by the camera check are excluded
    from the copy fit (``untrusted_views``).
    """
    blocked = {str(v) for v in (untrusted_views or [])}
    prepared = []
    for view in views:
        if str(view.get("name") or "") in blocked:
            continue
        copy = dict(view)
        if copy.get("_tree") is None and copy.get("target_points") is not None:
            copy["_tree"] = _target_tree(np.asarray(copy["target_points"]))
        prepared.append(copy)
    xs = initial.xyz[0] + np.arange(-grid_half_m, grid_half_m + 1e-9, grid_step_m)
    ys = initial.xyz[1] + np.arange(-grid_half_m, grid_half_m + 1e-9, grid_step_m)
    yaws = initial.yaw_deg + np.arange(-yaw_half_deg, yaw_half_deg + 1e-9,
                                       yaw_step_deg)
    best = None
    for x in xs:
        for y in ys:
            for yaw in yaws:
                pose = Pose((float(x), float(y), float(initial.xyz[2])), float(yaw))
                scored = score_pose(template_points, pose, prepared,
                                    truncation_m=truncation_m)
                if best is None or scored["score"] < best["score"]:
                    best = {**scored, "pose": pose, "x": float(x), "y": float(y),
                            "yaw_deg": float(yaw)}
    return best or {"score": float("inf"), "pose": initial,
                    "depth_gap": None, "silhouette_agreement": None}


def row_initial_poses(anchor: Pose, row: Mapping[str, Any]) -> list[Pose]:
    """Initial copies along the row direction, anchored at ``anchor``."""
    count = int(row["count"])
    spacing = float(row["spacing_m"])
    facing = math.radians(float(row["facing_deg"]))
    direction = np.array([math.sin(facing), math.cos(facing), 0.0])
    return [Pose(tuple(np.asarray(anchor.xyz) + direction * spacing * index),
                 anchor.yaw_deg) for index in range(count)]


def pose_row(template_points: np.ndarray,
             views_per_copy: Sequence[Sequence[Mapping[str, Any]]],
             initial_poses: Sequence[Pose], **kwargs) -> list[dict[str, Any]]:
    return [search_pose(template_points, views, initial, **kwargs)
            for views, initial in zip(views_per_copy, initial_poses)]


def untrusted_views_for(scene_input: str | Path) -> list[str]:
    """Untrusted views recorded by the camera check for this scene input."""
    import json
    path = Path(scene_input) / "camera_check.json"
    if not path.exists():
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return []
    return [str(v) for v in (doc.get("untrusted_views") or [])]
