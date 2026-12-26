"""Phase 15 P4: bounded joint semantic-photometric sweep helpers."""

from __future__ import annotations

import pytest


def test_sweep_points_and_caps_frozen():
    from p2s.appearance.joint_semantic_photo import (
        ALL_POINT_IDS, MAX_SWEEP_POINTS, PER_POINT_GPU_MINUTES_MAX,
        SWEEP_CONFIGS, assert_sweep_caps)
    assert MAX_SWEEP_POINTS == 12
    assert PER_POINT_GPU_MINUTES_MAX == 10.0
    assert len(SWEEP_CONFIGS) == 10
    assert len(ALL_POINT_IDS) == 12 == len(set(ALL_POINT_IDS))
    assert assert_sweep_caps(12, 10.0)["ok"] is True
    assert assert_sweep_caps(13, 10.0)["ok"] is False
    assert assert_sweep_caps(12, 10.1)["ok"] is False
    for cfg in SWEEP_CONFIGS:
        assert cfg["id"] and isinstance(cfg["iterations"], int)
        assert 0.0 < cfg["strength"] <= 2.0


def test_joint_objective_and_decision_tree_constraints():
    from p2s.appearance.joint_semantic_photo import (
        constraint_count, joint_objective, passes_three_constraints)
    a = joint_objective(0.66, 24.0, True)
    b = joint_objective(0.65, 24.0, True)
    assert a > b  # higher DINOv3 better
    c = joint_objective(0.66, 20.0, True)
    assert c > a  # lower delta-E better
    d = joint_objective(0.66, 24.0, False)
    assert a > d  # lighting pass bonus
    assert joint_objective(None, 20.0, True) == float("-inf")
    assert constraint_count(0.66, 19.0, True) == 3
    assert constraint_count(0.66, 24.0, True) == 2
    assert constraint_count(0.60, 24.0, False) == 0
    assert passes_three_constraints(0.65, 20.0, True) is True
    assert passes_three_constraints(0.65, 20.1, True) is False


def test_aggregate_point_and_pareto_selection_deterministic():
    from p2s.appearance.joint_semantic_photo import (
        aggregate_point, select_per_scene_pareto)
    rows = {
        "s1": {"scene_dinov3": 0.66, "delta_e_median": 22.0,
               "lighting_passed": True},
        "s2": {"scene_dinov3": 0.66, "delta_e_median": 23.0,
               "lighting_passed": True},
    }
    agg = aggregate_point(rows)
    assert agg["scene_dinov3"] == pytest.approx(0.66)
    assert agg["material_delta_e_synth"] == pytest.approx(22.5)
    assert agg["lighting_boundary_all_scenes_passed"] is True
    assert agg["constraints_satisfied"] == 2
    assert agg["all_three_constraints_passed_same_arm"] is False
    points = {
        "joint_it4": {
            "s1": {"scene_dinov3": 0.66, "delta_e_median": 23.0,
                   "lighting_passed": True},
            "s2": {"scene_dinov3": 0.66, "delta_e_median": 24.0,
                   "lighting_passed": True}},
        "joint_geom_tight_it3": {
            "s1": {"scene_dinov3": 0.66, "delta_e_median": 21.0,
                   "lighting_passed": True},
            "s2": {"scene_dinov3": 0.64, "delta_e_median": 22.0,
                   "lighting_passed": True}},
    }
    sel = select_per_scene_pareto(points)
    assert sel["selection"]["s1"] == "joint_geom_tight_it3"
    assert sel["selection"]["s2"] == "joint_it4"
    assert sel["detail"]["s1"]["constraints_satisfied"] == 2
