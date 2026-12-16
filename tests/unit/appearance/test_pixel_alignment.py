"""Phase 6 P4: observed pixel <-> rendered geom alignment unit tests."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from p2s.appearance.pixel_alignment import (
    align_observed_pixels_to_geoms, geom_region_assignments,
    observed_medians_by_geom_view, segment_aligned_pixels)


def _cameras():
    k = [[100.0, 0.0, 32.0], [0.0, 100.0, 32.0], [0.0, 0.0, 1.0]]
    return {"resolution": [64, 64],
            "views": [{"name": "v0", "K": k, "T_world_to_cam": np.eye(4).tolist(),
                       "image_size": [64, 64]}]}


def test_alignment_maps_observed_pixels_to_geom(tmp_path):
    scene = tmp_path / "scene"
    (scene / "depth").mkdir(parents=True)
    cameras = _cameras()
    (scene / "cameras.json").write_text(json.dumps(cameras), encoding="utf-8")
    depth = np.full((64, 64), 1.0, dtype=np.float32)
    np.save(scene / "depth" / "v0.npy", depth)
    observed = {"v0": np.full((64, 64, 3), 120, dtype=np.uint8)}
    rendered_seg = np.zeros((64, 64), dtype=np.int32)
    rendered_seg[25:40, 25:40] = 5
    rendered_depth = np.ones((64, 64), dtype=np.float32)
    rendered = {"segmentation": {"v0": rendered_seg},
                "depth": {"v0": rendered_depth}}
    result = align_observed_pixels_to_geoms(
        observed, scene, cameras, rendered, geom_ids_allowed=[5], stride=1)
    assert "5" in result["observed_pixels"]
    pixels = result["observed_pixels"]["5"]["v0"]
    assert len(pixels) > 50
    assert result["diagnostics"]["views"]["v0"]["aligned"] > 50


def test_alignment_rejects_inconsistent_depth(tmp_path):
    scene = tmp_path / "scene"
    (scene / "depth").mkdir(parents=True)
    cameras = _cameras()
    (scene / "cameras.json").write_text(json.dumps(cameras), encoding="utf-8")
    np.save(scene / "depth" / "v0.npy", np.ones((64, 64), dtype=np.float32))
    observed = {"v0": np.full((64, 64, 3), 120, dtype=np.uint8)}
    rendered_seg = np.full((64, 64), 5, dtype=np.int32)
    rendered_depth = np.full((64, 64), 3.0, dtype=np.float32)  # 2 m inconsistent
    rendered = {"segmentation": {"v0": rendered_seg},
                "depth": {"v0": rendered_depth}}
    result = align_observed_pixels_to_geoms(
        observed, scene, cameras, rendered, geom_ids_allowed=[5],
        stride=2, depth_tolerance_m=0.05)
    assert result["observed_pixels"] == {}


def test_alignment_region_assignment_and_medians(tmp_path):
    pixels = {"5": {"v0": np.full((100, 3), [200.0, 30.0, 30.0])}}
    segmented = segment_aligned_pixels(pixels, k=2, seed=0)
    assigned = geom_region_assignments(pixels, segmented["centers"])
    assert "5" in assigned["assignments"]
    medians = observed_medians_by_geom_view(pixels)
    assert medians["v0"]["5"] == [200.0, 30.0, 30.0]
