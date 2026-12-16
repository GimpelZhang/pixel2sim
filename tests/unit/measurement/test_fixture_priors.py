"""Phase 5 P2: fixture size/pose priors and batch measurement helpers."""

from __future__ import annotations

from pathlib import Path

from p2s.measurement.fixture_priors import (category_prior, constrain_box,
                                            load_fixture_priors)


def _box(size, center=(0.0, 0.0, 0.0)):
    return {"size": list(size), "center": list(center),
            "min": [center[i] - size[i] / 2 for i in range(3)],
            "max": [center[i] + size[i] / 2 for i in range(3)]}


def test_fixture_priors_are_authoritative_and_loaded():
    priors = load_fixture_priors()
    assert priors["schema_version"] == 1
    cabinet = category_prior("kitchen cabinet", priors)
    assert cabinet["matched"]
    assert cabinet["height_m"][1] == 1.2
    flat = category_prior("kitchen counter", priors)
    assert flat["thickness_m"][1] == 0.10


def test_constrain_box_clips_oversized_height_and_preserves_bottom():
    priors = load_fixture_priors()
    box = _box([0.8, 0.5, 2.0], center=[1.0, 2.0, 1.0])
    result = constrain_box("kitchen cabinet", box, priors=priors)
    assert result["clipped"] is True
    assert result["bbox"]["size"][2] <= 1.2 + 1e-9
    bottom = result["bbox"]["center"][2] - result["bbox"]["size"][2] / 2
    assert abs(bottom - 0.0) < 1e-9
    assert any("height" in reason or "extent" in reason
               for reason in result["reasons"])


def test_constrain_box_flags_tiny_box_untrusted():
    priors = load_fixture_priors()
    tiny = _box([0.02, 0.02, 0.01])
    result = constrain_box("kitchen cabinet", tiny, priors=priors)
    assert result["untrusted"] is True
    assert any("below minimum" in reason for reason in result["reasons"])


def test_constrain_box_counter_thickness_clipped():
    priors = load_fixture_priors()
    counter = _box([2.0, 0.8, 0.5], center=[0.0, 0.0, 0.25])
    result = constrain_box("kitchen counter", counter, priors=priors)
    assert result["clipped"] is True
    assert min(result["bbox"]["size"]) <= 0.10 + 1e-9


def test_constrain_box_normal_fixture_is_not_flagged():
    priors = load_fixture_priors()
    normal = _box([0.6, 0.6, 0.85], center=[0.0, 0.0, 0.425])
    result = constrain_box("kitchen cabinet", normal, priors=priors)
    assert result["untrusted"] is False
    assert result["clipped"] is False
