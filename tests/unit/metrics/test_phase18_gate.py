"""Phase 18 gate unit tests (pure config / frozen-rule checks)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
GATE = ROOT / "configs" / "gate_p18.yaml"


def _gate():
    return yaml.safe_load(GATE.read_text(encoding="utf-8"))


def test_gate_thresholds_frozen():
    g = _gate()
    assert g["F4"]["closeout_paper_tier_rule"] == (
        "F1(1) obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65")
    assert g["guardrail"]["two_state_baseline"]["obj_at_25_full"] == \
        0.34444444444444444
    assert abs(g["guardrail"]["two_state_baseline"]["delivered_arm_dinov3"]
               - 0.661369156758015) < 1e-15
    assert g["guardrail"]["absolute_floor_dinov3"] == 0.6584620916108925
    assert g["geometry_observation_gates"]["visible_surface_reprojection_iou_min"] == 0.90
    assert g["geometry_observation_gates"]["area_growth_max"] == 1.5
    assert g["geometry_observation_gates"]["completion_fraction_max_per_object"] == 0.35


def test_f1_f2_f3_prereg_numbers():
    g = _gate()
    pos = g["F1"]["gates"]["positive_gates"]
    assert pos["coverage_a"]["min"] == 0.70
    assert pos["coverage_b"]["min"] == 0.60
    assert pos["reprojection_depth_residual_median_m"]["max"] == 0.05
    assert pos["completion_fraction_per_object"]["max"] == 0.35
    assert g["camera_self_consistency_spec"]["rotation_bound_deg"] == 1.0
    assert g["camera_self_consistency_spec"]["translation_bound_m"] == 0.015
    assert g["F2"]["prereg"]["delivery_chain_conditional_repair"]["triggered"] is True
    assert g["F3"]["prereg"]["parity"]["bbox_delta_m_max"] == 0.005
    assert g["F3"]["prereg"]["parity"]["silhouette_iou_min"] == 0.97


def test_archive_checklist_32_items():
    g = _gate()
    ids = [i["id"] for i in g["F4"]["archive_checklist"]]
    assert len(ids) == 32
    assert len(set(ids)) == 32
    for required in ("mechanism_results_final_table", "bridge_table_prereg",
                     "extent_attribution", "prototype_gate_cp0b",
                     "ceiling4_maintained", "p16_rejected_not_reopened",
                     "budget_receipts", "phase19_dual_recommendation",
                     "user_approval_and_merge"):
        assert required in ids


def test_required_delta_fields_six():
    g = _gate()
    assert g["guardrail"]["required_delta_fields"] == [
        "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
        "closed_coverage_fixed_denominator_percent", "delivered_arm_dinov3",
        "measurement_residual_share"]
