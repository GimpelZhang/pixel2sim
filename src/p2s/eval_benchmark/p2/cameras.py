"""Camera generation and a minimal CPU silhouette rasterizer (P2/P3).

Camera JSON (OpenCV convention, metres, +Z up in world)::

    {"resolution": [W, H],
     "views": [{"name": "front",
                "K": [[fx, 0, cx], [0, fy, cy], [0, 0, 1]],
                "T_world_to_cam": [[... 4x4 ...]]}]}

The four views match the Phase 2 plan: front, side, top-front 30 degrees,
isometric.  `cameras_for_bbox` is the single authority for benchmark cameras.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np

DEFAULT_FOV_DEG = 40.0
DEFAULT_RESOLUTION = 768
DEFAULT_FILL = 0.8


def _look_at(position: np.ndarray, target: np.ndarray,
             up: np.ndarray = np.array([0.0, 0.0, 1.0])) -> tuple[np.ndarray, np.ndarray]:
    forward = target - position
    forward /= max(np.linalg.norm(forward), 1e-12)
    right = np.cross(forward, up)
    if np.linalg.norm(right) < 1e-9:  # looking straight up/down
        right = np.cross(forward, np.array([0.0, 1.0, 0.0]))
    right /= max(np.linalg.norm(right), 1e-12)
    down = np.cross(forward, right)  # +y in OpenCV is down
    rot = np.stack([right, down, forward])  # world -> camera rotation
    trans = -rot @ position
    t = np.eye(4)
    t[:3, :3] = rot
    t[:3, 3] = trans
    return t, forward


def cameras_for_bbox(bbox_min: Sequence[float], bbox_max: Sequence[float],
                     fov_deg: float = DEFAULT_FOV_DEG,
                     resolution: int = DEFAULT_RESOLUTION,
                     fill: float = DEFAULT_FILL) -> dict[str, Any]:
    lo = np.asarray(bbox_min, dtype=float)
    hi = np.asarray(bbox_max, dtype=float)
    center = 0.5 * (lo + hi)
    radius = max(0.5 * float(np.linalg.norm(hi - lo)), 1e-3)
    # Distance so that a sphere of `radius` fills `fill` of the image height.
    half_fov = math.radians(fov_deg) / 2.0
    distance = radius / max(fill * math.tan(half_fov), 1e-6) + radius

    up = np.array([0.0, 0.0, 1.0])
    front = center + np.array([0.0, -distance, 0.0])
    side = center + np.array([distance, 0.0, 0.0])
    top_front = center + np.array([0.0, -distance * math.cos(math.radians(30)),
                                   distance * math.sin(math.radians(30))])
    iso_dir = np.array([0.62, -0.62, 0.48])
    iso_dir /= np.linalg.norm(iso_dir)
    iso = center + iso_dir * distance
    positions = {"front": front, "side": side, "top_front_30": top_front,
                 "isometric": iso}

    focal = (resolution / 2.0) / math.tan(half_fov)
    k = np.array([[focal, 0.0, resolution / 2.0],
                  [0.0, focal, resolution / 2.0],
                  [0.0, 0.0, 1.0]])
    views = []
    for name, position in positions.items():
        transform, _ = _look_at(position, center, up)
        views.append({"name": name, "K": k.tolist(),
                      "T_world_to_cam": transform.tolist(),
                      "image_size": [resolution, resolution]})
    return {"resolution": [resolution, resolution], "views": views}


def root_inverse(articulation: dict[str, Any]) -> np.ndarray:
    """Inverse of the dataset root-link rest transform.

    Benchmark renders and programs use the root link frame as the object frame,
    so the dataset's (possibly translated) root transform must be removed.
    """
    links = articulation.get("links", [])
    root_name = articulation.get("root_link")
    if root_name is None:
        children = {j.get("child") for j in articulation.get("joints", [])}
        root_name = next((l.get("name") for l in links
                          if l.get("name") not in children), None)
    matrix = np.eye(4)
    for link in links:
        if link.get("name") == root_name and link.get("world_from_link_at_rest") is not None:
            matrix = np.asarray(link["world_from_link_at_rest"], dtype=float)
            break
    rot, trans = matrix[:3, :3], matrix[:3, 3]
    out = np.eye(4)
    out[:3, :3] = rot.T
    out[:3, 3] = -rot.T @ trans
    return out


def save_cameras(cameras: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cameras, indent=2) + "\n", encoding="utf-8")
    return path


def load_cameras(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    default = list(data.get("resolution", [DEFAULT_RESOLUTION, DEFAULT_RESOLUTION]))
    for view in data.get("views", []):
        view.setdefault("image_size", default)
    return data


def project(points_world: np.ndarray, view: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = points_world @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    safe = np.where(np.abs(z) < 1e-9, 1e-9, z)
    u = k[0, 0] * cam[:, 0] / safe + k[0, 2]
    v = k[1, 1] * cam[:, 1] / safe + k[1, 2]
    return np.stack([u, v], axis=1), z


def silhouette(vertices: np.ndarray, faces: np.ndarray,
               view: dict[str, Any], resolution: int) -> np.ndarray:
    """Rasterize a triangle mesh silhouette (no depth; union of triangles)."""
    uv, z = project(np.asarray(vertices, dtype=float), view)
    faces = np.asarray(faces, dtype=np.int64)
    mask = np.zeros((resolution, resolution), dtype=bool)
    visible = np.all(z[faces] > 1e-6, axis=1)
    for face in faces[visible]:
        tri = uv[face]
        x0 = max(int(math.floor(tri[:, 0].min())), 0)
        x1 = min(int(math.ceil(tri[:, 0].max())), resolution - 1)
        y0 = max(int(math.floor(tri[:, 1].min())), 0)
        y1 = min(int(math.ceil(tri[:, 1].max())), resolution - 1)
        if x1 < x0 or y1 < y0:
            continue
        xs = np.arange(x0, x1 + 1) + 0.5
        ys = np.arange(y0, y1 + 1) + 0.5
        gx, gy = np.meshgrid(xs, ys)
        a, b, c = tri[0], tri[1], tri[2]
        det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(det) < 1e-12:
            continue
        w1 = ((b[0] - gx) * (c[1] - gy) - (c[0] - gx) * (b[1] - gy)) / det
        w2 = ((c[0] - gx) * (a[1] - gy) - (a[0] - gx) * (c[1] - gy)) / det
        w3 = 1.0 - w1 - w2
        inside = (w1 >= -1e-9) & (w2 >= -1e-9) & (w3 >= -1e-9)
        mask[y0:y1 + 1, x0:x1 + 1] |= inside
    return mask


def iou(a: np.ndarray, b: np.ndarray) -> float:
    union = np.logical_or(a, b).sum()
    if union == 0:
        return 1.0
    return float(np.logical_and(a, b).sum()) / float(union)
