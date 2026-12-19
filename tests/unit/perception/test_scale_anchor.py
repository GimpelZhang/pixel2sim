"""Phase 7 P2: scale anchor robust ratio, fallback interval and depth entry."""

from __future__ import annotations

import numpy as np
import pytest

from p2s.perception.scale_anchor import (anchored_depth_maps,
                                         feasible_scale_interval,
                                         robust_ratio)


def test_robust_ratio_recovers_scale_and_removes_outliers():
    rng = np.random.default_rng(0)
    moge = rng.uniform(0.5, 3.0, size=(80, 80)).astype(np.float32)
    true_scale = 0.73
    sensor = moge * true_scale
    sensor[:5, :5] *= 4.0  # heavy outliers
    result = robust_ratio(moge, sensor)
    assert result["scale"] == pytest.approx(true_scale, rel=1e-3)
    assert result["inlier_fraction"] < 1.0
    assert result["inliers"] >= 200


def test_robust_ratio_too_few_pixels_returns_none():
    moge = np.ones((4, 4), dtype=np.float32)
    sensor = np.ones((4, 4), dtype=np.float32)
    result = robust_ratio(moge, sensor)
    assert result["scale"] is None


def test_feasible_scale_interval_accepts_matching_scale():
    # dims in MoGe units; true scale 0.75 gives a 0.15 m object (fits box priors)
    dims = [[0.20 / 0.75, 0.12 / 0.75, 0.08 / 0.75]]
    low, high = feasible_scale_interval(dims)
    assert low <= 0.75 <= high


def test_anchored_depth_maps_sensor_channel(tmp_path):
    cameras = {"resolution": [16, 16], "views": [
        {"name": "v0", "K": [[100, 0, 8], [0, 100, 8], [0, 0, 1]],
         "T_world_to_cam": np.eye(4).tolist()}]}
    (tmp_path / "depth").mkdir()
    (tmp_path / "sensor_depth").mkdir()
    moge = np.full((16, 16), 2.0, dtype=np.float32)
    sensor = np.full((16, 16), 1.4, dtype=np.float32)
    np.save(tmp_path / "depth" / "v0.npy", moge)
    np.save(tmp_path / "sensor_depth" / "v0.npy", sensor)
    result = anchored_depth_maps(tmp_path, cameras)
    assert result["method"] == "sensor_depth_alignment"
    assert result["scales"]["v0"] == pytest.approx(0.7, rel=1e-3)
    assert np.allclose(result["depths"]["v0"], 1.4)
