"""Phase 5 P3: static audits (silhouette width + edge readings, paper A.2.3)."""

from __future__ import annotations

import math

import numpy as np

from p2s.scene_loop.static_audit import (edge_readings_audit,
                                          face_offset_issue, fit_line,
                                          intersect_rays, mask_width_pixels,
                                          nearest_wall_width_axis,
                                          silhouette_width_issue)


def test_silhouette_width_detects_known_bias_and_ignores_normal():
    observed = np.zeros((40, 60), dtype=bool)
    observed[10:30, 15:45] = True
    same = observed.copy()
    ok = silhouette_width_issue(same, observed, [1.0, 0.0])
    assert ok["issue"] is False
    assert ok["relative_error"] <= 1e-9

    biased = np.zeros((40, 60), dtype=bool)
    biased[10:30, 12:50] = True  # 38 px vs 30 px -> +26.7%
    bad = silhouette_width_issue(biased, observed, [1.0, 0.0])
    assert bad["issue"] is True
    assert bad["relative_error"] > 0.12


def test_mask_width_uses_projected_direction():
    mask = np.zeros((20, 20), dtype=bool)
    mask[5:15, 5:15] = True
    assert abs(mask_width_pixels(mask, [1.0, 0.0]) - 10.0) < 1e-9
    diagonal = mask_width_pixels(mask, [1.0, 1.0])
    assert diagonal > 10.0  # diagonal is longer than an axis


def test_nearest_wall_width_axis_is_horizontal_long_axis():
    assert nearest_wall_width_axis([0.8, 0.4, 0.9]) == [1.0, 0.0, 0.0]
    assert nearest_wall_width_axis([0.4, 0.8, 0.9]) == [0.0, 1.0, 0.0]


# --------------------------------------------------------------------------
# synthetic edge-reading scene: a flat rectangular face on plane z = 2
# --------------------------------------------------------------------------

def _look_at(position, target):
    pos = np.asarray(position, dtype=float)
    forward = np.asarray(target, dtype=float) - pos
    forward /= np.linalg.norm(forward)
    up = np.array([0.0, 1.0, 0.0])
    right = np.cross(forward, up)
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    rot = np.stack([right, down, forward])
    t = np.eye(4)
    t[:3, :3] = rot
    t[:3, 3] = -rot @ pos
    return t


def _synthetic_views():
    resolution = 64
    focal = 80.0
    k = [[focal, 0.0, resolution / 2.0], [0.0, focal, resolution / 2.0],
         [0.0, 0.0, 1.0]]
    target = np.array([0.0, 0.0, 2.0])
    positions = [(0.25, 0.0, 0.4), (0.75, 0.0, 0.4), (1.25, 0.0, 0.4)]
    views = []
    for index, position in enumerate(positions):
        views.append({"name": f"v{index}", "K": k,
                      "T_world_to_cam": _look_at(position, target).tolist(),
                      "image_size": [resolution, resolution]})
    return views, resolution


def _plane_face_masks_depths(views, resolution, *, offset_m=0.0):
    """Render a rectangular face on z=2 (optionally model-shifted) per view."""
    masks = {}
    depths = {}
    model_depths = {}
    for view in views:
        t = np.asarray(view["T_world_to_cam"], dtype=float)
        k = np.asarray(view["K"], dtype=float)
        rotation = t[:3, :3]
        translation = t[:3, 3]
        camera_pos = -rotation.T @ translation
        mask = np.zeros((resolution, resolution), dtype=bool)
        depth = np.zeros((resolution, resolution), dtype=np.float32)
        model_depth = np.zeros((resolution, resolution), dtype=np.float32)
        for row in range(resolution):
            for col in range(resolution):
                pixel_cam = np.array([
                    (col + 0.5 - k[0, 2]) / k[0, 0],
                    (row + 0.5 - k[1, 2]) / k[1, 1],
                    1.0,
                ])
                world_dir = rotation.T @ pixel_cam
                if abs(world_dir[2]) < 1e-9:
                    continue
                t_z = (2.0 - camera_pos[2]) / world_dir[2]
                if t_z <= 0:
                    continue
                point = camera_pos + t_z * world_dir
                if abs(point[0]) <= 0.35 and abs(point[1]) <= 0.30:
                    mask[row, col] = True
                    depth[row, col] = float(t_z)
                    # Model face shifted along world z by offset_m.
                    t_model = (2.0 + offset_m - camera_pos[2]) / world_dir[2]
                    model_depth[row, col] = float(t_model)
        masks[view["name"]] = mask
        depths[view["name"]] = depth
        model_depths[view["name"]] = model_depth
    return masks, depths, model_depths


def test_fit_line_and_intersection_report_geometry():
    line = np.array([0.0, 0.0, 0.0])
    direction = np.array([0.0, 1.0, 0.0])
    points = np.linspace(-1, 1, 20)[:, None] * direction + line
    fitted = fit_line(points)
    assert fitted["ok"] is True
    assert abs(abs(float(np.dot(fitted["direction"], direction))) - 1.0) < 1e-6

    ray_a = {"point": np.array([0.0, 0.0, 0.0]),
             "direction": np.array([0.0, 1.0, 0.0])}
    ray_b = {"point": np.array([0.2, 0.0, 0.0]),
             "direction": np.array([0.0, 1.0, 0.0])}
    two = intersect_rays([ray_a, ray_b],
                         [[1, 0, 0], [0, 0, 1]])
    assert two["checked"] is False
    assert two["flagged_unchecked"] is True
    three = intersect_rays(
        [ray_a, ray_b,
         {"point": np.array([0.0, 0.0, 0.0]),
          "direction": np.array([1.0, 0.0, 0.0])}],
        [[1, 0, 0], [0, 0, 1], [0, 1, 0]])
    assert three["checked"] is True


def test_edge_readings_normal_face_has_no_issue():
    views, resolution = _synthetic_views()
    camera_views = {view["name"]: view for view in views}
    masks, depths, model_depths = _plane_face_masks_depths(views, resolution)
    # Build a minimal run_dir with an object evidence mask dir.
    import json
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        object_dir = root / "run" / "objects" / "face"
        (object_dir / "evidence" / "mask").mkdir(parents=True)
        for view in views:
            np.save(object_dir / "evidence" / "mask" / f"{view['name']}.npy",
                    masks[view["name"]])
        result = edge_readings_audit(
            root / "run", root / "input",
            object_masks={view["name"]: {"face": masks[view["name"]]}
                          for view in views},
            observed_depths={view["name"]: depths[view["name"]] for view in views},
            model_depths={view["name"]: model_depths[view["name"]]
                          for view in views},
            camera_views=camera_views)
    assert result["issues"] == [], result["issues"]
    checked = [entry for entry in result["entries"] if "checked" in entry]
    assert checked and any(entry["checked"] for entry in checked)


def test_edge_readings_biased_face_is_detected():
    views, resolution = _synthetic_views()
    camera_views = {view["name"]: view for view in views}
    masks, depths, model_depths = _plane_face_masks_depths(
        views, resolution, offset_m=0.05)
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        object_dir = root / "run" / "objects" / "face"
        (object_dir / "evidence" / "mask").mkdir(parents=True)
        for view in views:
            np.save(object_dir / "evidence" / "mask" / f"{view['name']}.npy",
                    masks[view["name"]])
        result = edge_readings_audit(
            root / "run", root / "input",
            object_masks={view["name"]: {"face": masks[view["name"]]}
                          for view in views},
            observed_depths={view["name"]: depths[view["name"]] for view in views},
            model_depths={view["name"]: model_depths[view["name"]]
                          for view in views},
            camera_views=camera_views)
    assert result["issues"], result
    offsets = [entry["face_offset_m"] for entry in result["issues"]]
    assert max(offsets) > 0.03


def test_face_offset_issue_reports_offset():
    view = _synthetic_views()[0][0]
    model_depth = np.full((64, 64), 1.6, dtype=np.float32)
    # Point straight ahead in camera frame at depth 2.0 (z world=2).
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    camera_pos = -t[:3, :3].T @ t[:3, 3]
    forward = t[:3, :3].T @ np.array([0.0, 0.0, 1.0])
    point = camera_pos + 2.0 * forward
    check = face_offset_issue(point, view, model_depth, tolerance=0.03)
    assert check["issue"] is True
    assert abs(check["offset_m"] - 0.4) < 1e-3
