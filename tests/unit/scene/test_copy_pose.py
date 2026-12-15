"""Phase 4 P4: same-type copy posing on synthetic 3-copy scenes."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from p2s.measurement.carving import backproject_view
from p2s.scene.copy_pose import (Pose, normalize_row_entry, row_initial_poses,
                                 search_pose)
from tests.unit.measurement.test_measurement import (_box_surface, _look_at,
                                                     _render_points)

SIZE = np.array([0.12, 0.08, 0.10])
HALF = SIZE / 2.0


def _template_points(n: int = 12) -> np.ndarray:
    return _box_surface(-HALF, HALF, n=n)


def _transform(points: np.ndarray, pose: Pose) -> np.ndarray:
    from p2s.scene.copy_pose import rotation_y

    return points @ rotation_y(pose.yaw_deg).T + np.asarray(pose.xyz)


def _views_for_copy(template: np.ndarray, pose: Pose,
                    cameras: list[dict], occlude: dict | None = None) -> list[dict]:
    target_points = _transform(template, pose)
    views = []
    for camera in cameras:
        mask, depth = _render_points(target_points, camera)
        if occlude and camera["name"] in occlude:
            x0, x1 = occlude[camera["name"]]
            mask = mask.copy()
            depth = depth.copy()
            mask[:, x0:x1] = False
            depth[:, x0:x1] = 0.0
        views.append({
            "name": camera["name"], "K": camera["K"],
            "T_world_to_cam": camera["T_world_to_cam"],
            "mask": mask,
            "target_points": backproject_view(mask, depth, camera),
        })
    return views


def _cameras(center) -> list[dict]:
    views = []
    for index, offset in enumerate([(1.2, 0.25, 0.45), (-1.1, 0.35, 0.45),
                                    (0.2, 1.2, 0.55)]):
        view = _look_at(np.asarray(center) + np.asarray(offset))
        view["name"] = f"v{index}"
        views.append(view)
    return views


def _poses(kind: str) -> list[Pose]:
    if kind == "row":
        return [Pose((0.0, 0.0, 0.40), 7.3), Pose((0.25, 0.0, 0.40), 7.3),
                Pose((0.50, 0.0, 0.40), 7.3)]
    if kind == "staggered":
        return [Pose((0.0, 0.0, 0.40), 7.3), Pose((0.22, 0.09, 0.40), 7.3),
                Pose((0.45, -0.07, 0.40), 7.3)]
    return [Pose((0.0, 0.0, 0.40), 7.3), Pose((0.27, 0.0, 0.40), 7.3),
            Pose((0.54, 0.0, 0.40), 7.3)]


@pytest.mark.parametrize("kind", ["row", "staggered", "occluded"])
def test_copy_pose_recovers_yaw_and_position(kind):
    template = _template_points()
    true_poses = _poses(kind)
    cameras = _cameras((0.25, 0.0, 0.40))
    occlude = {"v0": (80, 160)} if kind == "occluded" else None
    recovered = []
    for index, true_pose in enumerate(true_poses):
        views = _views_for_copy(template, true_pose, cameras, occlude=occlude)
        # A deliberately off-grid initial guess: 12 cm / 8 cm and -10 degrees.
        initial = Pose((true_pose.xyz[0] + 0.12, true_pose.xyz[1] - 0.08,
                        true_pose.xyz[2]), true_pose.yaw_deg - 10.0)
        best = search_pose(template, views, initial)
        pose = best["pose"]
        position_error = math.dist(pose.xyz, true_pose.xyz)
        yaw_error = abs(((pose.yaw_deg - true_pose.yaw_deg + 180.0) % 360.0) - 180.0)
        assert position_error <= 0.03, (kind, index, position_error, pose, true_pose)
        assert yaw_error <= 5.0, (kind, index, yaw_error)
        recovered.append(pose)
    _assert_no_penetration(recovered)


def _assert_no_penetration(poses: list[Pose]) -> None:
    import mujoco

    from p2s.scene.scan import scene_scan

    bodies = []
    for index, pose in enumerate(poses):
        bodies.append(
            f'<body name="copy{index}__body" pos="{pose.xyz[0]} {pose.xyz[1]} '
            f'{pose.xyz[2]}">'
            f'<freejoint name="copy{index}__j"/>'
            f'<geom type="box" size="{HALF[0]} {HALF[1]} {HALF[2]}"/>'
            '</body>')
    xml = ("<mujoco><compiler angle=\"radian\"/><worldbody>"
           + "".join(bodies) + "</worldbody></mujoco>")
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "scene.xml"
        path.write_text(xml, encoding="utf-8")
        scan = scene_scan(path, free_objects={f"copy{i}" for i in range(len(poses))})
    assert scan["ppen_percent"] == 0.0


def test_normalize_row_entry_validates_annotation():
    assert normalize_row_entry({}) is None
    row = normalize_row_entry({"kind_row": {"count": 3, "spacing_m": 0.25,
                                            "facing_deg": 90}})
    assert row == {"count": 3, "spacing_m": 0.25, "facing_deg": 90.0}
    with pytest.raises(ValueError):
        normalize_row_entry({"kind_row": {"count": 1, "spacing_m": 0.25}})
    with pytest.raises(ValueError):
        normalize_row_entry({"kind_row": {"count": 3, "spacing_m": 0.0}})


def test_row_initial_poses_follow_spacing_and_facing():
    poses = row_initial_poses(Pose((1.0, 2.0, 0.5), 0.0),
                              {"count": 3, "spacing_m": 0.3,
                               "facing_deg": 90.0})
    assert [tuple(round(v, 6) for v in pose.xyz) for pose in poses] == [
        (1.0, 2.0, 0.5), (1.3, 2.0, 0.5), (1.6, 2.0, 0.5)]
