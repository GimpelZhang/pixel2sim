"""P7/B7 admission-rule tests, including the four required rejections."""

from __future__ import annotations

import pytest

from p2s.optimizer.fit import _admit
from p2s.optimizer.params import ParamBounds

CONFIG = {"admission": {
    "min_mean_iou_gain": 0.002,
    "max_worst_view_drop": 0.02,
    "max_any_view_drop": 0.05,
    "max_edge_growth_ratio": 2.0,
}}
BOUNDS = {"W": ParamBounds("W", 0.20, 0.15, 0.25, False)}
GOOD_BEFORE = [0.80, 0.80, 0.80, 0.80]
GOOD_AFTER = [0.86, 0.86, 0.86, 0.86]


def admit(before, after, edge=1.0, values=None, rpy=(0, 0, 0), xyz=(0, 0, 0)):
    return _admit(before, after, edge, edge, values or {"W": 0.20}, BOUNDS, rpy,
                  xyz, CONFIG)


def test_admission_accepts_a_real_improvement():
    ok, reasons, _ = admit(GOOD_BEFORE, GOOD_AFTER)
    assert ok and not reasons


def test_rejects_when_target_equals_initial():
    ok, reasons, _ = admit(GOOD_BEFORE, GOOD_BEFORE)
    assert not ok and "mean_iou_gain" in reasons


def test_accepts_a_drop_in_a_non_worst_view():
    """The worst view before is view 1; a 0.03 drop in view 0 is allowed."""
    ok, reasons, _ = admit([0.90, 0.80, 0.90, 0.90],
                           [0.87, 0.82, 0.92, 0.92])
    assert ok and not reasons


def test_rejects_when_the_worst_view_before_drops():
    ok, reasons, _ = admit([0.90, 0.80, 0.90, 0.90],
                           [0.93, 0.77, 0.93, 0.93])
    assert not ok and "worst_view_drop" in reasons


def test_accepts_the_bottle_20_percent_case():
    """Real B5 numbers: view 2 drops 0.022, the worst view improves."""
    ok, reasons, _ = admit([0.82, 0.765, 0.839, 0.765],
                           [0.832, 0.821, 0.817, 0.811])
    assert ok and not reasons


def test_rejects_a_view_drop_over_five_points():
    ok, reasons, _ = admit(GOOD_BEFORE, [0.90, 0.90, 0.90, 0.70])
    assert not ok and "any_view_drop" in reasons


def test_rejects_threefold_edge_stretch():
    ok, reasons, _ = admit(GOOD_BEFORE, GOOD_AFTER, edge=3.0)
    assert not ok and "edge_growth" in reasons


def test_rejects_a_constant_outside_its_bounds():
    ok, reasons, _ = admit(GOOD_BEFORE, GOOD_AFTER, values={"W": 0.30})
    assert not ok and any("param_out_of_bounds" in r for r in reasons)


def test_rejects_pose_outside_the_search_box():
    ok, reasons, _ = admit(GOOD_BEFORE, GOOD_AFTER, rpy=(0.5, 0, 0))
    assert not ok and "pose_out_of_bounds" in reasons


def test_accepts_float32_rounding_at_bound_and_rejects_real_violation():
    # sand_art disc_r rounds to hi + 7.2e-9 from a float32 normalized coord.
    ok, reasons, _ = admit(GOOD_BEFORE, GOOD_AFTER, values={"W": 0.25 + 7.2e-9})
    assert ok and not reasons
    ok2, reasons2, _ = admit(GOOD_BEFORE, GOOD_AFTER, values={"W": 0.26})
    assert not ok2 and any("param_out_of_bounds" in r for r in reasons2)
