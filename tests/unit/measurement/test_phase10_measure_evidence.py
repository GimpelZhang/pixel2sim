"""Phase 10 P3: fixture-prior coverage and collapsed-axis completion."""

from __future__ import annotations

import pytest


def _facts(size, center=(0.0, 0.0, 0.5), **conf):
    size = list(size)
    center = list(center)
    lo = [center[i] - size[i] / 2.0 for i in range(3)]
    hi = [center[i] + size[i] / 2.0 for i in range(3)]
    return {"object_id": "o", "bbox": {"min": lo, "max": hi,
                                       "size": size, "center": center},
            "confidence": dict(conf, kind="untrusted", untrusted=True), "notes": []}


def test_phase10_prior_categories_cover_baseline_missing():
    from p2s.measurement.fixture_priors import category_prior, load_fixture_priors

    priors = load_fixture_priors()
    for category in ("cylinder", "kitchen island", "range", "range hood",
                     "kitchen range"):
        prior = category_prior(category, priors)
        assert prior["matched"] is True, category
    # range hood must resolve to the hood entry, not generic range
    hood = category_prior("range hood", priors)
    assert hood["pose"] == ["wall"]
    assert hood["extent_m"] == [0.25, 1.30]


def test_complete_collapsed_axis_raises_to_prior_min_and_keeps_bottom():
    from p2s.measurement.recheck import complete_collapsed_axes

    facts = _facts([0.22, 0.75, 0.785], center=[0.37, 0.63, 1.103],
                   reasons=["axis 0 size 0.2196 m below minimum 0.300 m"])
    out = complete_collapsed_axes(facts, "dishwasher")
    assert out["bbox"]["size"][0] == pytest.approx(0.30)
    assert out["confidence"]["untrusted"] is False
    assert out["confidence"]["kind"] == "medium"
    assert out["confidence"]["prior_completed_axes"][0]["axis"] == 0
    bottom_in = facts["bbox"]["min"][2]
    assert out["bbox"]["min"][2] == pytest.approx(bottom_in)
    assert out["confidence"]["prior_matched"] is True


def test_prior_validation_promotes_already_satisfied_untrusted_box():
    from p2s.measurement.recheck import complete_collapsed_axes

    facts = _facts([0.65, 0.177, 0.10], center=[-0.08, 0.51, 0.002],
                   reasons=["height 0.0878 m below minimum 0.100 m"])
    out = complete_collapsed_axes(facts, "microwave")
    assert out["confidence"]["untrusted"] is False
    assert out["confidence"]["kind"] == "medium"
    assert out["confidence"]["prior_resolved_reasons"]


def test_completion_leaves_invalid_box_untrusted():
    from p2s.measurement.recheck import complete_collapsed_axes

    # bottom far below floor remains untrusted (cannot be resolved by prior)
    facts = _facts([0.22, 0.75, 0.785], center=[0.37, 0.63, -0.3],
                   reasons=["bottom below floor: -0.3 m"])
    out = complete_collapsed_axes(facts, "dishwasher")
    # axis 0 raised, but re-validation still sees the below-floor bottom
    assert out["confidence"]["untrusted"] is True
