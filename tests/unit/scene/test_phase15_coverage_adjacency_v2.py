"""Phase 15 P3: composite coverage accounting v2 + five-metric guardrail."""

from __future__ import annotations

import pytest


def _example():
    assignments = {"g1": ["a", "b"], "g2": ["c"], "g3": []}
    mesh = {"a": 3.0, "b": 2.0, "c": 4.0, "d": 1.5}
    parts = {"a": 1.0, "p_only": 0.5}
    groups = {"groups": [
        {"entity_id": "entity::a", "root": "a", "members": ["a", "b"]},
        {"entity_id": "entity::c", "root": "c", "members": ["c"]},
        {"entity_id": "entity::d", "root": "d", "members": ["d"]},
        {"entity_id": "entity::p_only", "root": "p_only",
         "members": ["p_only"]},
    ], "member_to_group": {"a": "entity::a", "b": "entity::a",
                           "c": "entity::c", "d": "entity::d",
                           "p_only": "entity::p_only"}}
    demands = {"g1": 6.0, "g2": 3.0, "g3": 2.0}
    return assignments, mesh, parts, groups, demands


def test_coverage_v2_dedups_mesh_and_parts_per_object():
    from p2s.scene.coverage_adjacency_v2 import coverage_accounting_v2
    assignments, mesh, parts, groups, demands = _example()
    v2 = coverage_accounting_v2(
        assignments, mesh, parts, groups, demands,
        structure_delivered=2.0, structure_demand=5.0)["element_level"]
    assert v2["object_numerator_without_parts"] == pytest.approx(8.0)
    # dedup per oid: a max(3,1)=3, b 2 -> g1 5; g2 max(4,0)=4 capped 3;
    # g3 0 -> total 8 (old mesh+parts would double-count a's part -> 9)
    assert v2["object_numerator"] == pytest.approx(8.0)
    assert v2["structure_numerator"] == pytest.approx(2.0)
    assert v2["denominator"] == pytest.approx(16.0)


def test_coverage_v2_books_parts_only_object_and_discloses_pooled():
    from p2s.scene.coverage_adjacency_v2 import coverage_accounting_v2
    assignments, mesh, parts, groups, demands = _example()
    out = coverage_accounting_v2(
        assignments, mesh, parts, groups, demands,
        structure_delivered=2.0, structure_demand=5.0)
    diag = out["diagnostics"]
    assert "p_only" in diag["parts_only_objects_booked"]
    grp = out["composite_group_level_corrected"]
    parts_only = [g for g in grp["groups"]
                  if g["entity_id"] == "entity::p_only"][0]
    assert parts_only["delivered_parts_area_m2"] == pytest.approx(0.5)
    # no double-booking of parts in the entity group
    g_a = [g for g in grp["groups"] if g["entity_id"] == "entity::a"][0]
    assert g_a["delivered_mesh_area_m2"] == pytest.approx(5.0)
    assert g_a["delivered_parts_area_m2"] == pytest.approx(1.0)
    assert g_a["delivered_area_m2"] == pytest.approx(5.0)
    assert g_a["pooled_covered_m2"] == pytest.approx(5.0)
    # pooled diagnostic is report-only and present
    assert grp["pooled_group_coverage_percent_report_only"] is not None
    # unbooked: d mesh 1.5 (not assigned) + p_only parts 0.5
    assert diag["unbooked_delivered_mesh_area_m2"] == pytest.approx(1.5)
    assert diag["unbooked_delivered_parts_area_m2"] == pytest.approx(0.5)


def test_five_metric_guardrail():
    from p2s.scene.coverage_adjacency_v2 import five_metric_guardrail
    base = {"obj_at_25_full": 0.3333, "pair_at_10cm_full": 0.0576,
            "closed_coverage_fixed_denominator_percent": 47.83,
            "ocd_cm_full": 79.95, "delivered_arm_dinov3": 0.6585}
    same = five_metric_guardrail(dict(base), base)
    assert same["passed"] is True
    better = dict(base, obj_at_25_full=0.36, pair_at_10cm_full=0.06,
                  closed_coverage_fixed_denominator_percent=48.0,
                  ocd_cm_full=79.0, delivered_arm_dinov3=0.66)
    assert five_metric_guardrail(better, base)["passed"] is True
    for key, bad in (("obj_at_25_full", 0.32),
                     ("pair_at_10cm_full", 0.05),
                     ("closed_coverage_fixed_denominator_percent", 47.0),
                     ("delivered_arm_dinov3", 0.65)):
        cand = dict(base)
        cand[key] = bad
        res = five_metric_guardrail(cand, base)
        assert res["passed"] is False and key in res["failed_metrics"]
    worse_ocd = dict(base, ocd_cm_full=80.1)
    assert five_metric_guardrail(worse_ocd, base)["passed"] is False
    lower_ocd = dict(base, ocd_cm_full=79.9)
    assert five_metric_guardrail(lower_ocd, base)["passed"] is True


def test_pooled_group_demand_allocated_without_cross_group_double_count():
    from p2s.scene.coverage_adjacency_v2 import coverage_accounting_v2
    assignments = {"g1": ["a", "b"]}  # g1 components span two entity groups
    mesh = {"a": 3.0, "b": 1.0}
    parts = {}
    groups = {"groups": [
        {"entity_id": "entity::a", "root": "a", "members": ["a"]},
        {"entity_id": "entity::b", "root": "b", "members": ["b"]},
    ], "member_to_group": {"a": "entity::a", "b": "entity::b"}}
    demands = {"g1": 10.0}
    out = coverage_accounting_v2(
        assignments, mesh, parts, groups, demands,
        structure_delivered=0.0, structure_demand=0.0)
    grp = out["composite_group_level_corrected"]
    total_alloc = sum(g["group_gt_demand_m2"] for g in grp["groups"])
    assert total_alloc == pytest.approx(10.0)
    by_id = {g["entity_id"]: g for g in grp["groups"]}
    assert by_id["entity::a"]["group_gt_demand_m2"] == pytest.approx(7.5)
    assert by_id["entity::b"]["group_gt_demand_m2"] == pytest.approx(2.5)
    # pooled group coverage uses the unchanged denominator
    assert grp["pooled_group_coverage_percent_report_only"] == pytest.approx(40.0)
