"""Synthetic-camera tests for depth carving and plane fitting (P1, new code)."""

from __future__ import annotations

import numpy as np
import pytest

from p2s.measurement.carving import carve_bbox
from p2s.measurement.planes import fit_planes

W = H = 160
FX = FY = 180.0
CX = CY = 80.0


def _normalize(v):
    return v / np.linalg.norm(v)


def _look_at(eye, target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0)) -> dict:
    eye = np.asarray(eye, dtype=float)
    forward = _normalize(np.asarray(target, dtype=float) - eye)
    right = _normalize(np.cross(forward, np.asarray(up, dtype=float)))
    down = np.cross(forward, right)
    rotation = np.stack([right, down, forward])
    translation = -rotation @ eye
    t = np.eye(4)
    t[:3, :3] = rotation
    t[:3, 3] = translation
    k = np.array([[FX, 0.0, CX], [0.0, FY, CY], [0.0, 0.0, 1.0]])
    return {"name": None, "K": k.tolist(), "T_world_to_cam": t.tolist(),
            "image_size": [W, H]}


def _render_points(points: np.ndarray, view: dict) -> tuple[np.ndarray, np.ndarray]:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = points @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    valid = z > 1e-3
    u = k[0, 0] * cam[:, 0] / z + k[0, 2]
    v = k[1, 1] * cam[:, 1] / z + k[1, 2]
    ui = np.rint(u).astype(int)
    vi = np.rint(v).astype(int)
    ok = valid & (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
    depth = np.full((H, W), np.inf)
    np.minimum.at(depth, (vi[ok], ui[ok]), z[ok])
    mask = np.isfinite(depth)
    depth[~mask] = 0.0
    return mask, depth


def _box_surface(lo, hi, n=24) -> np.ndarray:
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    points = []
    for axis in range(3):
        a, b = [i for i in range(3) if i != axis]
        for side in (lo[axis], hi[axis]):
            for u in np.linspace(lo[a], hi[a], n):
                for v in np.linspace(lo[b], hi[b], n):
                    p = np.empty(3)
                    p[axis] = side
                    p[a] = u
                    p[b] = v
                    points.append(p)
    return np.asarray(points)


def test_carve_recovers_box_bbox():
    lo = np.array([0.0, 0.0, 0.0])
    hi = np.array([0.10, 0.10, 0.08])
    center = (lo + hi) / 2.0
    points = _box_surface(lo, hi)
    views = []
    for offset in [(0.5, 0.05, 0.15), (-0.5, 0.05, 0.15),
                   (0.05, 0.5, 0.15), (0.05, -0.5, 0.15)]:
        view = _look_at(center + np.asarray(offset))
        view["name"] = f"v{len(views)}"
        views.append(view)
    masks, depths = {}, {}
    for view in views:
        mask, depth = _render_points(points, view)
        masks[view["name"]] = mask
        depths[view["name"]] = depth
    result = carve_bbox(masks, depths, {"views": views}, voxel_m=0.01,
                        min_support=2, min_hits=2)
    box = result["bbox"]
    assert not result["fallback_to_raw"]
    assert np.allclose(box["min"], lo, atol=0.02), (box["min"], lo)
    assert np.allclose(box["max"], hi, atol=0.02), (box["max"], hi)
    assert result["n_views"] == 4


def test_carve_rejects_mismatched_shapes():
    mask = np.zeros((4, 4), dtype=bool)
    depth = np.zeros((5, 5), dtype=np.float32)
    view = _look_at((1, 0, 0))
    view["name"] = "v"
    with pytest.raises(ValueError):
        carve_bbox({"v": mask}, {"v": depth}, {"views": [view]})


def test_fit_planes_recovers_floor():
    grid = np.linspace(-0.3, 0.3, 50)
    xx, yy = np.meshgrid(grid, grid)
    points = np.stack([xx.ravel(), yy.ravel(), np.zeros(xx.size)], axis=1)
    views = []
    for i, eye in enumerate([(0.6, 0.0, 0.5), (-0.6, 0.0, 0.5), (0.0, 0.6, 0.5)]):
        view = _look_at(eye)
        view["name"] = f"v{i}"
        views.append(view)
    depths = {}
    masks = {}
    for view in views:
        mask, depth = _render_points(points, view)
        masks[view["name"]] = mask
        depths[view["name"]] = depth
    result = fit_planes(depths, {"views": views}, masks=masks, tol_m=0.01,
                        max_planes=3, iterations=200, min_inliers=100)
    assert result["planes"], result
    plane = result["planes"][0]
    assert abs(plane["normal"][2]) > 0.99
    assert abs(plane["offset"]) < 0.01
    assert plane["inlier_fraction"] > 0.9
