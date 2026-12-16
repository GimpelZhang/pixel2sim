"""Phase 6 P2: desktop colour-seed + SAM-HQ mask combination tests."""

from __future__ import annotations

import numpy as np

from p2s.perception.desktop_objects import (_srgb_to_lab, color_seed_mask,
                                            refine_masks_with_color_seed)


def test_lab_white_black_ordering():
    white = _srgb_to_lab(np.array([[[255.0, 255.0, 255.0]]]))
    black = _srgb_to_lab(np.array([[[0.0, 0.0, 0.0]]]))
    assert white[0, 0, 0] > 95.0
    assert abs(float(black[0, 0, 0])) < 1e-6


def test_color_seed_mask_keeps_object_component_only():
    image = np.full((32, 32, 3), 100, dtype=np.uint8)
    image[10:18, 10:18] = (250, 250, 20)
    mask, diag = color_seed_mask(image, lab_tolerance=20.0,
                                 min_area_px=10)
    assert mask[12, 12]
    assert mask.sum() == 64
    assert diag["area"] == 64


def test_refine_keeps_good_sam_mask_for_large_object():
    image = np.full((64, 64, 3), 100, dtype=np.uint8)
    image[10:50, 10:50] = (30, 30, 220)
    sam = np.zeros((64, 64), dtype=bool)
    sam[10:50, 10:50] = True
    refined = refine_masks_with_color_seed({"v": sam}, {"v": image}, {},
                                           small_area_px=400)
    assert refined["diagnostics"]["v"]["rule"] == "sam_hq"
    assert refined["masks"]["v"][20, 20]
