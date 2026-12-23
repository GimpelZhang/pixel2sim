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


def test_range_narrowing_requires_cp1_evidence():
    from p2s.scene.joint_repair import apply_range_narrowing, validate_range_evidence

    text = (
        'p.joint("door_hinge", parent="body", child="door",\n'
        '        type="revolute", axis=(1, 0, 0), origin=(0, -0.3, 0.1),\n'
        '        limits=(-1.5, 0.0), q0=0.0)\n'
        'p.build()\n')
    declared = (-1.5, 0.0)
    feasible = (-0.6, 0.0)
    # No evidence / bare shrink / bad evidence must be refused (no silent change).
    new_text, ok, why = apply_range_narrowing(text, "door_hinge", declared,
                                              feasible, None)
    assert ok is False and why == "missing_evidence" and new_text == text
    bad = {"kind": "geometric_collision_sweep", "joint": "door_hinge",
           "declared_range": list(declared), "feasible_interval_around_q0": list(feasible),
           "collision_intervals": [[-1.5, -0.6]], "infeasible_fraction": 0.5,
           "samples_per_joint": 9, "method": "manifold3d_E6_sweep",
           "source": "geometry"}
    ok2, reason2 = validate_range_evidence(bad, "door_hinge", declared, feasible)
    assert ok2 is False and reason2 == "insufficient_sweep_samples"
    new_text2, ok3, why3 = apply_range_narrowing(text, "door_hinge", declared,
                                                 feasible, bad)
    assert ok3 is False and new_text2 == text
    good = dict(bad, samples_per_joint=65)
    assert validate_range_evidence(good, "door_hinge", declared, feasible)[0] is True
    new_text3, ok4, why4 = apply_range_narrowing(text, "door_hinge", declared,
                                                 feasible, good)
    assert ok4 is True and why4 == "ok_geometric_proof"
    assert "limits=(-0.600000, 0.000000)" in new_text3
    # Observed-motion evidence is also accepted.
    obs = {"kind": "observed_motion", "joint": "door_hinge",
           "declared_range": list(declared), "observed_range": list(feasible),
           "source": "observed joint motion"}
    assert apply_range_narrowing(text, "door_hinge", declared, feasible, obs)[1] is True
