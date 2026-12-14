"""Unit tests for local depth-region clustering."""

from __future__ import annotations

import numpy as np

from p2s.measurement.regions import (cluster_box, cluster_region_points,
                                     order_clusters)


def _cloud(center, extent=0.06, n=200):
    rng = np.random.default_rng(0)
    return np.asarray(center, dtype=float) + rng.uniform(
        -extent / 2, extent / 2, size=(n, 3))


def test_clusters_separate_distant_objects():
    points = np.concatenate([_cloud((0, 0, 1.0)), _cloud((2.0, 0, 1.0))])
    clusters = cluster_region_points(points)
    assert len(clusters) == 2
    sizes = sorted(max(cluster_box(c)["size"]) for c in clusters)
    assert sizes[0] < 0.2 and sizes[1] < 0.2


def test_single_quadrant_blob_is_one_cluster():
    rng = np.random.default_rng(1)
    points = rng.uniform(-1.0, 1.0, size=(2000, 3)) + np.asarray([2.0, -3.0, 1.0])
    clusters = cluster_region_points(points, voxel_m=0.1)
    assert len(clusters) == 1
    assert max(cluster_box(clusters[0])["size"]) > 1.5


def test_order_clusters_prefers_the_crop_centre():
    centre = _cloud((0, 0, 1.0))
    edge = _cloud((1.0, 0, 1.0))
    cameras = {"resolution": [512, 512], "views": [{
        "name": "cam",
        "K": [[500.0, 0.0, 256.0], [0.0, 500.0, 270.0], [0.0, 0.0, 1.0]],
        "T_world_to_cam": np.eye(4).tolist(),
    }]}
    ordered = order_clusters([edge, centre], cameras, cameras["resolution"])
    assert np.allclose(ordered[0].mean(axis=0), centre.mean(axis=0), atol=0.05)
