"""Phase 4 P2: paper A.2.1 carving rules (abstain, slices, untrusted)."""

from __future__ import annotations

import numpy as np

from p2s.measurement.carving import (_slice_survival, _vote_view, carve_bbox)
from tests.unit.measurement.test_measurement import (_box_surface, _look_at,
                                                     _render_points)

W = H = 160


def _box_views(n_views: int = 4):
    lo = np.array([0.0, 0.0, 0.0])
    hi = np.array([0.10, 0.10, 0.08])
    center = (lo + hi) / 2.0
    points = _box_surface(lo, hi)
    views = []
    offsets = [(0.5, 0.05, 0.15), (-0.5, 0.05, 0.15),
               (0.05, 0.5, 0.15), (0.05, -0.5, 0.15),
               (0.35, 0.35, 0.4), (-0.35, -0.35, 0.4)][:n_views]
    for offset in offsets:
        view = _look_at(center + np.asarray(offset))
        view["name"] = f"v{len(views)}"
        views.append(view)
    masks, depths = {}, {}
    for view in views:
        mask, depth = _render_points(points, view)
        masks[view["name"]] = mask
        depths[view["name"]] = depth
    return lo, hi, views, masks, depths


def test_occlusion_abstains_instead_of_voting_against():
    grid = np.array([[0.05, 0.05, 0.04]])
    view = _look_at((0.0, -1.0, 0.04))
    # Empty object mask, and the observed surface is much nearer (an occluder).
    mask = np.zeros((H, W), dtype=bool)
    depth = np.full((H, W), 0.2, dtype=np.float32)
    _vf, against, abstain = _vote_view(grid, view, mask, depth, 0.02,
                                       abstain_on_occlusion=True)
    assert not against[0] and abstain[0]
    _vf, against, abstain = _vote_view(grid, view, mask, depth, 0.02,
                                       abstain_on_occlusion=False)
    assert against[0] and not abstain[0]


def test_far_surface_outside_mask_votes_against():
    grid = np.array([[0.05, 0.05, 0.04]])
    view = _look_at((0.0, -1.0, 0.04))
    mask = np.zeros((H, W), dtype=bool)
    depth = np.full((H, W), 5.0, dtype=np.float32)  # background beyond the box
    _vf, against, abstain = _vote_view(grid, view, mask, depth, 0.02)
    assert against[0] and not abstain[0]


def test_carve_recovers_box_with_abstention():
    lo, hi, views, masks, depths = _box_views()
    result = carve_bbox(masks, depths, {"views": views}, voxel_m=0.01,
                        config={"occlusion_abstain": True,
                                "min_slice_survival": 0.35,
                                "untrusted_loss_fraction": 0.40})
    assert not result["fallback_to_raw"], result
    assert not result["untrusted"], result
    assert np.allclose(result["bbox"]["min"], lo, atol=0.03), result["bbox"]
    assert np.allclose(result["bbox"]["max"], hi, atol=0.03), result["bbox"]
    assert result["abstentions"] >= 0
    assert result["measurement_loss_fraction"] == 0.0


def test_untrusted_when_majority_of_box_is_contradicted():
    lo, hi, views, masks, depths = _box_views()
    # Six extra views see empty masks with a far background: every grid point
    # outside those masks gets an against vote, and with 6 > 4 the majority is
    # against, so most of the box is removed.
    for index in range(6):
        view = _look_at((0.05 + 0.1 * index, 1.5, 0.1))
        view["name"] = f"bad{index}"
        views.append(view)
        masks[view["name"]] = np.zeros((H, W), dtype=bool)
        depths[view["name"]] = np.full((H, W), 5.0, dtype=np.float32)
    result = carve_bbox(masks, depths, {"views": views}, voxel_m=0.02,
                        config={"occlusion_abstain": True,
                                "min_slice_survival": 0.35,
                                "untrusted_loss_fraction": 0.40})
    assert result["untrusted"], result
    assert result["removed_fraction"] > 0.4
    assert result["untrusted_reason"] in ("measurement_loss", "fallback_to_raw")


def test_slice_survival_drops_sparse_extremes():
    shape = np.array([10, 10, 10])
    survivors = []
    for x in range(10):
        for y in range(10):
            for z in range(4):
                survivors.append(np.ravel_multi_index((x, y, z), tuple(shape)))
    survivors.append(np.ravel_multi_index((9, 9, 9), tuple(shape)))
    info = _slice_survival(np.asarray(survivors), shape, 0.35)
    assert info["ok"]
    # z slices 0..3 are dense, slice 9 is sparse and must be trimmed.
    assert info["axes"]["z"]["max_surviving_slice"] < 9
    assert info["cell_hi"][2] <= 5
