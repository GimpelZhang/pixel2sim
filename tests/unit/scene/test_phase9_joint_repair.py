"""Phase 9 P2: joint repair GT-free objective + joint-origin program rewrite."""

from __future__ import annotations

import numpy as np

from p2s.scene.joint_repair import (joint_objective, rewrite_joint_origin,
                                    _measurement_cost)


def test_rewrite_joint_origin_updates_one_component():
    text = (
        'p.joint("microwave_door_hinge", parent="body", child="microwave_door",\n'
        '        type="revolute", axis=(1, 0, 0),\n'
        '        origin=(0, -D/2+t, H-0.45-t/2), limits=(-1.57, 0))\n'
        'p.build()\n')
    out, ok = rewrite_joint_origin(text, "microwave_door_hinge", 1, -0.022)
    assert ok is True
    assert "origin=(0, (-D/2+t) - 0.022000, H-0.45-t/2)" in out
    assert 'p.build()' in out
    out2, ok2 = rewrite_joint_origin(text, "microwave_door_hinge", 0, 0.01)
    assert ok2 is True
    assert "origin=((0) + 0.010000, -D/2+t, H-0.45-t/2)" in out2


def test_rewrite_joint_origin_unknown_joint_returns_false():
    text = 'p.joint("other", parent="a", child="b", origin=(0, 0, 0))\n'
    out, ok = rewrite_joint_origin(text, "missing", 0, 0.01)
    assert ok is False and out == text


def test_measurement_consistency_cost_and_joint_objective_gtfree():
    allowances = {"x": 0.025, "y": 0.05, "z": 0.04}
    assert _measurement_cost(np.array([0.0, 0.0, 0.0]), allowances) == 0.0
    cost = _measurement_cost(np.array([0.025, 0.025, 0.0]), allowances)
    assert cost == 1.25
    # Beyond the trust interval is infeasible -> objective infinite.
    assert not np.isfinite(_measurement_cost(np.array([0.05, 0.0, 0.0]), allowances))
    feasible = joint_objective(1, 0.05, np.array([0.0, 0.0, 0.0]), allowances)
    infeasible = joint_objective(0, 0.0, np.array([0.2, 0.0, 0.0]), allowances)
    assert feasible < np.inf and not np.isfinite(infeasible)
    worse_consistency = joint_objective(
        0, 0.0, np.array([0.024, 0.0, 0.0]), allowances, consistency_weight=1.0)
    assert worse_consistency > 0.0
