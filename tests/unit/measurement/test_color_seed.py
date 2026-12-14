"""Unit tests for the colour-seeded free-object masks."""

from __future__ import annotations

import numpy as np

from p2s.measurement.color_seed import (FREE_OBJECT_COLORS, color_mask,
                                        free_object_color, rgb_to_hsv)


def test_free_object_color_maps_categories():
    assert free_object_color("box", "counter_box") == FREE_OBJECT_COLORS["box"]
    assert free_object_color("cylinder", "x") == FREE_OBJECT_COLORS["cylinder"]
    assert free_object_color("pot", "x") == FREE_OBJECT_COLORS["cylinder"]
    assert free_object_color("cabinet", "base_cabinets") is None
    assert free_object_color(None, None) is None


def test_rgb_to_hsv_known_colours():
    hue, sat, val = rgb_to_hsv(np.asarray([[[1.0, 0.0, 0.0],
                                           [0.0, 1.0, 0.0],
                                           [0.2, 0.5, 0.8]]], dtype=np.float32))
    assert hue[0, 0] == 0.0
    assert abs(float(hue[0, 1]) - 1 / 3) < 1e-6
    assert abs(float(hue[0, 2]) - 0.5833) < 1e-3
    assert float(sat[0, 0]) == 1.0


def test_color_mask_selects_seed_patch_not_wood():
    image = np.zeros((64, 64, 3), dtype=np.float32)
    image[:, :] = (0.55, 0.42, 0.28)  # wood-ish background
    image[20:30, 20:30] = FREE_OBJECT_COLORS["cylinder"]
    mask = color_mask(image, FREE_OBJECT_COLORS["cylinder"])
    assert int(mask.sum()) == 100
    assert mask[25, 25]
    assert not mask[5, 5]


def test_color_mask_tolerates_shading():
    dark = np.asarray(FREE_OBJECT_COLORS["box"], dtype=np.float32) * 0.45
    image = np.tile(dark, (16, 16, 1))
    mask = color_mask(image, FREE_OBJECT_COLORS["box"])
    assert mask.all()
