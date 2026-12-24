"""Phase 11 P1: cross-view precision box helpers (synthetic camera views)."""

from __future__ import annotations

import numpy as np

from p2s.measurement.precision import (
    _weighted_percentile, _cluster_views, filtered_view_cloud)


def _view(name: str, offset=(0.0, 0.0, 0.0)):
    # simple pinhole camera looking along +z, identity rotation
    T = np.eye(4)
    T[0, 3] = offset[0]
    T[1, 3] = offset[1]
    T[2, 3] = offset[2]
    return {"name": name, "K": [[100.0, 0.0, 32.0], [0.0, 100.0, 32.0], [0.0, 0.0, 1.0]],
            "T_world_to_cam": T.tolist()}


def test_weighted_percentile_basic():
    vals = np.array([0.0, 1.0, 2.0, 3.0])
    weights = np.ones(4)
    assert _weighted_percentile(vals, weights, 50.0) == 1.0
    assert _weighted_percentile(vals, weights, 0.0) == 0.0


def test_filtered_view_cloud_and_consensus_box():
    # 64x64 mask with a 10x10 block at depth 2.0 -> ~0.2 m square patch
    mask = np.zeros((64, 64), dtype=bool)
    mask[27:37, 27:37] = True
    depth = np.full((64, 64), 2.0, dtype=float)
    view = _view("orbit00")
    cloud = filtered_view_cloud(mask, depth, view)
    assert cloud is not None
    assert cloud["n_pixels"] == 100
    assert cloud["weight"] > 0
    size = np.asarray(cloud["box"]["size"])
    assert np.all(size <= 0.35)
    # implausible extent (points 5 m apart along x) is rejected
    mask2 = np.zeros((64, 64), dtype=bool)
    mask2[:, 0:4] = True
    mask2[:, 60:64] = True
    depth2 = np.full((64, 64), 15.0, dtype=float)
    assert filtered_view_cloud(mask2, depth2, view) is None


def test_cluster_views_prefers_more_views_and_continuity():
    items = []
    for i in range(3):
        items.append({"view": f"v{i}", "weight": 0.8,
                      "box": {"center": [0.0 + i * 0.02, 0.0, 0.0],
                              "size": [0.2, 0.2, 0.2]}})
    items.append({"view": "far", "weight": 1.0,
                  "box": {"center": [1.0, 0.0, 0.0],
                          "size": [0.5, 0.5, 0.5]}})
    clusters = _cluster_views(items, radius=0.25, reference_center=[1.0, 0.0, 0.0])
    # more views beats reference proximity; on ties the reference breaks order
    assert clusters[0]["n_views"] == 3
    clusters_tie = _cluster_views(items[:1] + items[3:], radius=0.25,
                                  reference_center=[1.0, 0.0, 0.0])
    assert clusters_tie[0]["n_views"] == 1
    assert np.allclose(clusters_tie[0]["median_center"], [1.0, 0.0, 0.0])


def test_refit_object_precise_returns_none_without_evidence(tmp_path):
    from p2s.measurement.precision import refit_object_precise

    obj = tmp_path / "obj"
    obj.mkdir()
    (obj / "facts.json").write_text("{}", encoding="utf-8")
    (obj / "cameras.json").write_text("{}", encoding="utf-8")
    assert refit_object_precise(obj) is None
