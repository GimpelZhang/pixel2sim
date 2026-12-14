"""Unit tests for fallback size caps."""

from __future__ import annotations

from p2s.measurement.size_caps import DEFAULT_CAPS, check_size, load_size_caps


def test_caps_load_from_scene_gates():
    caps = load_size_caps()
    assert caps["classes"]["dishwasher"] == 1.2
    assert caps["default_max_extent_m"] == 2.5
    assert caps["flat_max_thickness_m"] == 0.1


def test_category_caps_reject_metre_scale_fixtures():
    assert check_size("dishwasher", [2.86, 2.55, 1.54])["ok"] is False
    assert check_size("dishwasher", [0.9, 0.7, 1.0])["ok"] is True
    assert check_size("drawer", [1.65, 1.41, 1.50])["ok"] is False
    assert check_size("cabinet doors", [2.2, 2.4, 1.3])["ok"] is False


def test_faucet_and_knob_caps():
    assert check_size("faucet", [0.6, 0.1, 0.2])["ok"] is False
    assert check_size("faucet", [0.3, 0.1, 0.2])["ok"] is True
    assert check_size("knob", [0.55, 0.05, 0.05])["ok"] is False


def test_flat_surfaces_may_be_wide_but_not_thick():
    assert check_size("countertop", [2.0, 1.0, 0.08])["ok"] is True
    assert check_size("countertop", [2.0, 1.0, 0.28])["ok"] is False
    assert check_size("wall", [4.0, 0.1, 2.5])["ok"] is True
    assert check_size("wall", [4.0, 0.5, 2.5])["ok"] is False


def test_unknown_category_uses_default_cap():
    assert check_size("gadget", [2.4, 0.2, 0.2])["ok"] is True
    assert check_size("gadget", [2.6, 0.2, 0.2])["ok"] is False
    assert DEFAULT_CAPS["default_max_extent_m"] == 2.5
