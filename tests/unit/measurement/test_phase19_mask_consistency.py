"""Phase 19 instrument correction A5: occlusion-aware reprojection tests."""

from __future__ import annotations

import numpy as np


def _views(names):
    out = {}
    for name in names:
        out[name] = {
            "name": name,
            "K": [[50.0, 0.0, 16.0], [0.0, 50.0, 16.0], [0.0, 0.0, 1.0]],
            "T_world_to_cam": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]],
            "image_size": [32, 32],
        }
    return out


def _square(x0, x1, y0=8, y1=24):
    m = np.zeros((32, 32), dtype=bool)
    m[y0:y1, x0:x1] = True
    return m


def test_misaligned_masks_consistency_zero():
    from tools.phase19.mask_gates import _reprojection_consistency

    views = _views(["v0", "v1"])
    masks = {"v0": _square(2, 12), "v1": _square(20, 30)}
    depths = {v: np.full((32, 32), 2.0, dtype=np.float32) for v in masks}
    res = _reprojection_consistency(masks, depths, views)
    assert res["median"] == 0.0


def test_same_mask_cross_view_consistency_high():
    from tools.phase19.mask_gates import _reprojection_consistency

    views = _views(["v0", "v1"])
    m = _square(10, 22)
    masks = {"v0": m.copy(), "v1": m.copy()}
    depths = {v: np.full((32, 32), 2.0, dtype=np.float32) for v in masks}
    res = _reprojection_consistency(masks, depths, views)
    assert res["median"] >= 0.95


def test_occlusion_not_penalized():
    from tools.phase19.mask_gates import _reprojection_consistency

    views = _views(["v0", "v1"])
    # view A sees the full back object; view B has an occluder on the left
    # half (depth 1.0) and only the right half of the object is visible/masked
    mask_a = _square(8, 24)
    mask_b = _square(16, 24)  # right half only
    masks = {"v0": mask_a, "v1": mask_b}
    depth_a = np.full((32, 32), 2.0, dtype=np.float32)
    depth_b = np.full((32, 32), 2.0, dtype=np.float32)
    depth_b[:, :16] = 1.0  # occluder in front of left half
    depths = {"v0": depth_a, "v1": depth_b}
    res = _reprojection_consistency(masks, depths, views)
    # A->B: left half invisible (z=2 vs depth=1), right half visible & in mask
    assert res["per_pair"]["v0->v1"] >= 0.95
    # B->A: all B points project into mask A
    assert res["per_pair"]["v1->v0"] >= 0.95
    assert res["median"] >= 0.95
