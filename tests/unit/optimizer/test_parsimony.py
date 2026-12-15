"""Phase 4 P1: parsimony decision and per-direction gating rules."""

from __future__ import annotations

from p2s.optimizer.fit import direction_active, select_parsimony_reverts


def test_parsimony_reverts_low_cost_constants():
    losses = {"W": 0.0019, "D": 0.0020, "H": 0.0001}
    assert select_parsimony_reverts(losses, 0.002) == ["W", "H"]


def test_parsimony_keeps_effective_constants():
    losses = {"W": 0.05, "D": 0.0021}
    assert select_parsimony_reverts(losses, 0.002) == []


def test_parsimony_threshold_is_strict():
    assert select_parsimony_reverts({"W": 0.002}, 0.002) == []


def test_direction_gate_is_per_view_any_view_passes():
    # No single view reaches 20 pixels even though the total does.
    assert direction_active([5, 5, 5, 4], 20, total=19) is False
    # One view at the threshold is enough.
    assert direction_active([0, 20, 0, 0], 20, total=20) is True


def test_direction_gate_summed_mode_preserves_phase3_rule():
    assert direction_active([5, 5, 5, 5], 20, total=20, mode="summed") is True
    assert direction_active([5, 5, 5, 5], 20, total=19, mode="summed") is False
