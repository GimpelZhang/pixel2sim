"""P5 cross-view scale alignment on a synthetic constant-depth pair."""

from __future__ import annotations

import numpy as np

from p2s.perception.align import align_scales


def _view(name, translation):
    return {
        "name": name,
        "K": [[100.0, 0.0, 32.0], [0.0, 100.0, 32.0], [0.0, 0.0, 1.0]],
        "T_world_to_cam": [[1, 0, 0, translation[0]],
                           [0, 1, 0, translation[1]],
                           [0, 0, 1, translation[2]],
                           [0, 0, 0, 1]],
    }


def test_recovers_a_known_relative_scale():
    views = [_view("a", (0, 0, 0)), _view("b", (0, 0, 0))]
    mask = np.ones((64, 64), dtype=bool)
    # Both cameras see a plane at z=1. Raw depth in view b is 0.8, so s_b=1.25.
    depths = {"a": np.ones((64, 64), dtype=np.float32),
              "b": np.full((64, 64), 0.8, dtype=np.float32)}
    result = align_scales(depths, views, {"a": mask, "b": mask})
    assert abs(result["scales"]["a"] - 1.0) < 1e-3
    assert abs(result["scales"]["b"] - 1.25) < 1e-3
    assert abs(result["scales"]["b"] * 0.8 - 1.0) < 1e-3


def test_no_overlap_leaves_unit_scales():
    views = [_view("a", (0, 0, 0)), _view("b", (0, 0, 0))]
    depths = {"a": np.ones((32, 32), dtype=np.float32),
              "b": np.ones((32, 32), dtype=np.float32)}
    masks = {"a": np.zeros((32, 32), dtype=bool), "b": np.zeros((32, 32), dtype=bool)}
    result = align_scales(depths, views, masks)
    assert result["scales"] == {"a": 1.0, "b": 1.0}
