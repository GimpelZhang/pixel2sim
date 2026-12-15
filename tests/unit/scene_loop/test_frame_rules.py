"""Phase 4 P3: frame-check and attribution rules (synthetic arrays)."""

from __future__ import annotations

import numpy as np

from p2s.scene_loop.attribution import (choose_rollbacks, degradation_count,
                                       regression_scores)
from p2s.scene_loop.monitor import degraded_views, view_residuals
from p2s.scene_loop.render import regression_summary


def test_view_residuals_ignore_background():
    rendered = {"v": np.array([[1.0, 0.0], [2.0, np.nan]], dtype=np.float32)}
    observed = {"v": np.array([[1.01, 3.0], [2.02, 9.0]], dtype=np.float32)}
    residual = view_residuals(rendered, observed)["v"]
    assert abs(residual - 0.015) < 1e-6


def test_degraded_view_needs_both_2cm_and_8_percent():
    assert degraded_views({"v": 0.121}, {"v": 0.10}) == ["v"]
    # 2.5 cm but only 5% worse than a 0.5 m accepted residual: not degraded.
    assert degraded_views({"v": 0.525}, {"v": 0.50}) == []
    # 9% worse but only 0.5 cm: not degraded.
    assert degraded_views({"v": 0.0545}, {"v": 0.05}) == []


def test_regression_summary_implicates_moved_object():
    accepted = {"depth": {"v": np.ones((4, 4), dtype=np.float32)}}
    current = {"depth": {"v": np.ones((4, 4), dtype=np.float32)}}
    masks = {"v": {"moved": np.zeros((4, 4), dtype=bool),
                   "still": np.zeros((4, 4), dtype=bool)}}
    masks["v"]["moved"][:2, :] = True
    masks["v"]["still"][2:, :] = True
    current["depth"]["v"][:2, :] = 1.05
    summary = regression_summary(current, accepted, masks, threshold_m=0.02)
    assert "moved" in summary["implicated"]
    assert "still" not in summary["implicated"]


def test_regression_scores_and_rollback_choice():
    implicated = {"a": {"v1": 0.05, "v2": 0.0},
                  "b": {"v1": 0.0, "v2": 0.0}}
    scores = regression_scores(implicated, threshold_m=0.02)
    assert scores["a"] == 0.5 and scores["b"] == 0.0
    assert degradation_count(implicated) == 1

    calls = []

    def evaluate(object_id):
        calls.append(object_id)
        return ({"degradation": 0, "new_views": 0} if object_id == "a"
                else {"degradation": 2, "new_views": 1})

    result = choose_rollbacks(["a", "b"], scores, before_degradation=2,
                              evaluate_after_rollback=evaluate)
    assert result["accepted"] == ["a"]
    assert result["rejected"] == ["b"]
    assert calls[0] == "a"
