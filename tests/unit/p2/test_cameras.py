"""P2/P3 camera and silhouette math (CPU only)."""

from __future__ import annotations

import math

import numpy as np

from p2s.eval_benchmark.p2.cameras import (
    cameras_for_bbox,
    iou,
    project,
    silhouette,
)


def test_four_views_project_center_to_principal_point():
    lo, hi = (-0.1, -0.2, 0.0), (0.1, 0.2, 0.3)
    center = 0.5 * (np.asarray(lo) + np.asarray(hi))
    cameras = cameras_for_bbox(lo, hi, resolution=256)
    assert len(cameras["views"]) == 4
    for view in cameras["views"]:
        uv, z = project(center[None], view)
        k = np.asarray(view["K"])
        assert z[0] > 0
        assert abs(uv[0, 0] - k[0, 2]) < 1e-6
        assert abs(uv[0, 1] - k[1, 2]) < 1e-6


def test_silhouette_area_of_a_box():
    width = 256
    focal = 500.0
    view = {
        "name": "ortho",
        "K": [[focal, 0, width / 2], [0, focal, width / 2], [0, 0, 1]],
        "T_world_to_cam": [[1, 0, 0, 0], [0, 1, 0, 0],
                           [0, 0, 1, 1.0], [0, 0, 0, 1]],
        "projection": "orthographic",
    }
    hx, hy = 0.1, 0.05
    verts = np.array([[-hx, -hy, 0], [hx, -hy, 0], [hx, hy, 0], [-hx, hy, 0]])
    faces = np.array([[0, 1, 2], [0, 2, 3]])
    mask = silhouette(verts, faces, view, width)
    expected = (2 * hx * focal) * (2 * hy * focal)
    assert abs(mask.sum() - expected) / expected < 0.02


def test_iou_basics():
    a = np.zeros((4, 4), dtype=bool)
    a[:2, :2] = True
    assert iou(a, a) == 1.0
    assert iou(a, np.zeros((4, 4), dtype=bool)) == 0.0
