"""Phase 6 P1: scene camera calibration regression tests.

The Phase 3 scene renderer had two calibration defects:

* ``_look_at_quat`` built the MuJoCo camera rotation as ``r_cv @ diag(1,-1,-1)``
  instead of ``r_cv.T @ diag(1,-1,-1)``, so non-symmetric views were rendered
  with a transposed orientation while ``cameras.json`` stored the intended one;
* ``_camera_matrices`` converted ``cam_fovy`` (already degrees) with
  ``np.degrees`` (giving ~458.9 px instead of ~618.0 px for 45 deg).

These tests pin the convention with a synthetic look-at pose for every azimuth.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]


def _render_tool():
    path = ROOT / "tools" / "phase3_render_scenes.py"
    spec = importlib.util.spec_from_file_location("phase3_render_scenes", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _rotation_from_quat_wxyz(quat) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    w, x, y, z = (float(v) for v in quat)
    return Rotation.from_quat([x, y, z, w]).as_matrix()


@pytest.mark.parametrize("az_deg", range(0, 360, 30))
def test_look_at_quat_camera_forward_points_at_lookat(az_deg):
    tool = _render_tool()
    lookat = np.array([2.15, -2.5, 0.9])
    pos, quat = tool._look_at_quat(az_deg, 25.0, 1.8, lookat)
    r_mj = _rotation_from_quat_wxyz(quat)
    forward = r_mj @ np.array([0.0, 0.0, -1.0])
    want = lookat - np.asarray(pos)
    want = want / np.linalg.norm(want)
    assert np.allclose(forward, want, atol=1e-9)
    # Camera up (local +y) must have a positive world-z component.
    up = r_mj @ np.array([0.0, 1.0, 0.0])
    assert up[2] > 0.0


@pytest.mark.parametrize("az_deg", [0, 30, 60, 120, 210, 300])
def test_cv_camera_matrix_matches_rendered_convention(az_deg):
    tool = _render_tool()
    lookat = np.array([2.15, -2.5, 0.9])
    pos, quat = tool._look_at_quat(az_deg, 25.0, 1.8, lookat)
    cam = tool._cv_camera_from_pose(pos, quat, 45.0, resolution=512)
    r_mj = _rotation_from_quat_wxyz(quat)
    r_cv = np.asarray(cam["T_world_to_cam"])[:3, :3]
    t = np.asarray(cam["T_world_to_cam"])[:3, 3]
    # OpenCV rotation is diag(1,-1,-1) @ r_mj.T and the translation preserves
    # the camera centre.
    assert np.allclose(r_cv, np.diag([1.0, -1.0, -1.0]) @ r_mj.T, atol=1e-9)
    assert np.allclose(-r_cv.T @ t, pos, atol=1e-9)
    k = np.asarray(cam["K"])
    assert k[0, 0] == pytest.approx(512.0 / (2.0 * np.tan(np.radians(22.5))), rel=1e-12)
    # The look-at point projects onto the principal point.
    p_cv = r_cv @ (lookat - np.asarray(pos))
    u = k[0, 0] * p_cv[0] / p_cv[2] + k[0, 2]
    v = k[1, 1] * p_cv[1] / p_cv[2] + k[1, 2]
    assert u == pytest.approx(256.0, abs=1e-6)
    assert v == pytest.approx(256.0, abs=1e-6)
    assert p_cv[2] > 0.0


def test_focal_length_is_not_double_converted_from_degrees():
    tool = _render_tool()
    pos, quat = tool._look_at_quat(90.0, 25.0, 1.8, [2.15, -2.5, 0.9])
    cam = tool._cv_camera_from_pose(pos, quat, 45.0, resolution=512)
    focal = float(np.asarray(cam["K"])[0, 0])
    assert focal == pytest.approx(618.0386719675123, rel=1e-9)
    assert abs(focal - 458.9033) > 100.0
