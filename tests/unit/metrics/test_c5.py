"""Phase 7 P1: unified C5 predicate tests (including deep-penetration example)."""

from __future__ import annotations

from p2s.metrics.c5 import c5_details, c5_from_scan, c5_passed


def test_c5_normal_pass():
    assert c5_passed(ppen_percent=0.0, checked_pairs=21,
                     max_penetration_m=0.0, interaction_ok=True) is True
    assert c5_passed(ppen_percent=2.999, checked_pairs=1,
                     max_penetration_m=-0.05, interaction_ok=True) is True


def test_c5_ppen_over_threshold_fails():
    assert c5_passed(ppen_percent=3.0, checked_pairs=21,
                     max_penetration_m=0.0, interaction_ok=True) is False
    assert c5_passed(ppen_percent=10.714, checked_pairs=28,
                     max_penetration_m=-0.002, interaction_ok=True) is False


def test_c5_deep_penetration_minus_061_fails():
    # Phase 6 real-photo 000049 example: max_penetration_m = -0.061 must fail
    # the absolute-value check (the old `<= 0.05` direction bug accepted it).
    assert c5_passed(ppen_percent=0.0, checked_pairs=10,
                     max_penetration_m=-0.061, interaction_ok=True) is False
    assert c5_from_scan(
        {"ppen_percent": 0.0, "checked_pairs": 10,
         "max_penetration_m": -0.061}, {"ok": True}) is False


def test_c5_empty_gate_checked_zero_fails():
    assert c5_passed(ppen_percent=0.0, checked_pairs=0,
                     max_penetration_m=0.0, interaction_ok=True) is False
    assert c5_from_scan(
        {"ppen_percent": 0.0, "checked_pairs": 0,
         "max_penetration_m": 0.0}, {"ok": True}) is False


def test_c5_interaction_failure_and_missing_values_fail():
    assert c5_passed(ppen_percent=0.0, checked_pairs=5,
                     max_penetration_m=0.0, interaction_ok=False) is False
    assert c5_passed(ppen_percent=None, checked_pairs=5,
                     max_penetration_m=0.0, interaction_ok=True) is False
    assert c5_passed(ppen_percent=0.0, checked_pairs=5,
                     max_penetration_m=None, interaction_ok=True) is False
    details = c5_details({"ppen_percent": 1.0, "checked_pairs": 5,
                          "max_penetration_m": -0.01}, {"ok": True})
    assert details["ok"] is True
    assert "abs(max_penetration_m)" in details["predicate"]
