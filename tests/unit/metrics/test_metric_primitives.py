"""Phase 4 P5: metric primitives with known synthetic values."""

from __future__ import annotations

import math

import numpy as np
import pytest

from p2s.metrics.articulation import (aor, as_giou, axis_angle_error_rad,
                                      line_distance, match_joints, match_parts,
                                      rotation_geodesic_rad)
from p2s.metrics.closed import mesh_closure
from p2s.metrics.similarity import (MetricUnavailable, cosine_matrix,
                                    encode_images, hungarian_match,
                                    mean_matched_similarity)


def test_hungarian_matching_recovers_permutation():
    rendered = np.array([[1.0, 0.0], [0.0, 1.0]])
    reference = np.array([[0.0, 1.0], [1.0, 0.0]])
    result = mean_matched_similarity(rendered, reference)
    assert result["mean"] == pytest.approx(1.0)
    assert sorted(result["pairs"]) == [(0, 1), (1, 0)]


def test_hungarian_mean_is_best_assignment():
    matrix = np.array([[0.9, 0.1], [0.8, 0.2]])
    result = hungarian_match(matrix)
    assert result["pairs"] == [(0, 0), (1, 1)]
    assert result["mean"] == pytest.approx(0.55)


def test_axis_error_ignores_sign():
    assert axis_angle_error_rad([1, 0, 0], [-2, 0, 0]) == pytest.approx(0.0)
    assert axis_angle_error_rad([0, 1, 0], [1, 0, 0]) == pytest.approx(math.pi / 2)


def test_geodesic_and_aor():
    identity = np.eye(3)
    rotated = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]], dtype=float)
    assert rotation_geodesic_rad(identity, identity) == pytest.approx(0.0)
    assert rotation_geodesic_rad(identity, rotated) == pytest.approx(math.pi / 2)
    assert aor([identity], [rotated]) == pytest.approx(math.pi / 2)


def test_line_distance_parallel_and_skew():
    assert line_distance([0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 0, 0]) == pytest.approx(1.0)
    assert line_distance([0, 0, 0], [1, 0, 0], [0, 0, 1], [0, 1, 0]) == pytest.approx(1.0)


def test_match_parts_and_as_giou():
    a = np.zeros((10, 10), dtype=bool)
    b = np.zeros((10, 10), dtype=bool)
    a[:5, :5] = True
    b[:5, :5] = True
    assert match_parts({"a": a}, {"b": b})["mean_iou"] == 1.0
    result = as_giou([{"a": a}], [{"b": b}])
    assert result["as_giou"] == pytest.approx(1.0)
    assert result["states"] == 1


def test_match_joints_uses_axis_and_pivot():
    recon = [{"axis": [0, 0, 1], "origin": [0, 0, 0]}]
    gt = [{"axis": [0, 0, 1], "origin": [0, 0, 0]}]
    result = match_joints(recon, gt)
    assert result["axis_error"] == pytest.approx(0.0)
    assert result["pivot_error"] == pytest.approx(0.0)


def test_encode_rejects_unavailable_encoder(tmp_path):
    with pytest.raises(MetricUnavailable):
        encode_images([tmp_path / "missing.png"], encoder="uni3d")


def test_closed_percent_on_box_and_open_sheet(tmp_path):
    import trimesh

    mesh_dir = tmp_path / "object" / "meshes" / "visual"
    mesh_dir.mkdir(parents=True)
    trimesh.creation.box(extents=(1, 1, 1)).export(mesh_dir / "closed.obj")
    open_mesh = trimesh.Trimesh(
        vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]], faces=[[0, 1, 2]])
    open_mesh.export(mesh_dir / "open.obj")
    result = mesh_closure(tmp_path / "object")
    assert result["total"] == 2
    assert result["closed"] == 1
    assert result["closed_percent"] == pytest.approx(50.0)
