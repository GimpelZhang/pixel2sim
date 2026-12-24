"""Phase 10 P0: gate configuration (plan v2), fail-closed, criterion semantics."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p10.yaml").read_text(encoding="utf-8"))


def test_gate_config_frozen_thresholds_and_cp0_budget():
    cfg = _cfg()
    assert cfg["version"].startswith("phase10_gate")
    assert cfg["protocol_version"] == "phase10_protocol_v4"
    assert cfg["plan_version"] == "phase10_plan_v2"
    assert cfg["F1"]["gates"]["obj_at_25"] == {"hard_min": 0.35, "soft_min": 0.42}
    assert cfg["F1"]["gates"]["pair_at_10cm"] == {"hard_min": 0.08, "soft_min": 0.18}
    assert cfg["F1"]["gates"]["ocd_cm"] == {"hard_max": 55.0, "soft_max": 25.0}
    assert cfg["F1"]["anti_idle_disclosure_required"] is True
    assert cfg["F2"]["gates"]["scene_dinov3"]["hard_min"] == pytest.approx(0.6508257688)
    assert cfg["F2"]["gates"]["scene_dinov3"]["hard_gain_min"] == 0.07
    assert cfg["F2"]["gates"]["closed_coverage_fixed_denominator_percent"]["hard_min"] == 65.0
    assert cfg["F2"]["gates"]["structure_geometry_scenes"]["hard_min"] == 8
    assert cfg["F3"]["gates"]["low_untrusted_fraction"]["hard_max"] == 0.02
    assert cfg["F3"]["gates"]["fixture_priors_hit_rate"]["hard_min"] == 0.90
    assert cfg["F3"]["gates"]["fixture_priors_missing_categories_filled"]["hard_min"] == 5
    assert cfg["F3"]["gates"]["recheck_success_rate"]["hard_min"] == 0.95
    assert cfg["F4"]["pilot"]["calls_max"] == 5
    assert cfg["F4"]["pilot"]["scene"] == "robocasa_layout08_style01"
    assert cfg["F4"]["conditional_expansion"]["obj_delta_threshold"] == 0.02
    assert cfg["F5"]["ycb_c5"]["hard_min"] == 3
    assert cfg["F5"]["boundary_four_dimensions"]["material"]["delta_e_max"] == 30.0
    assert cfg["F5"]["hb_contrast"]["required_by_cp0"] is True
    assert cfg["F6"]["official_judge"]["model"] == "gpt-6-luna"
    assert cfg["F6"]["official_judge"]["judge_mode"] == "gpt6luna_self_eval_with_bias_dual_column"
    assert cfg["F6"]["range_iou_eval"]["hard"] is True
    assert cfg["F6"]["partnet_mobility_77"]["sample_min_objects"] == 10
    assert cfg["F7"]["completion_checks"]["user_approval_before_merge"] is True
    assert cfg["budget"]["grand_total"]["worst_case_max"] == 2200
    assert cfg["budget"]["hb_contrast"] == "required"
    assert cfg["instrument"]["assignment_primary"] == "semantic_v2"
    assert cfg["baseline"]["historical"]["obj_at_25"] == pytest.approx(0.2222222222)
    assert cfg["baseline"]["obj_at_25"] == pytest.approx(0.2333333333)


def test_gate_fails_closed_on_empty_summary():
    from tools.phase10.final_gate import build_gate

    gate = build_gate({}, _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6", "F7"):
        assert gate[key]["passed"] is False, key
        assert gate[key]["reasons"]


def _passing_summary():
    return {
        "F1": {"obj_at_25": 0.40, "pair_at_10cm": 0.12, "ocd_cm": 40.0,
               "residual_decomposition_recorded": True},
        "F2": {"scene_dinov3": 0.70,
               "closed_coverage_fixed_denominator_percent": 70.0,
               "structure_geometry_scenes": 9,
               "structure_area_ratio": 0.35,
               "clean_render_audit": {"geometry_clean": True, "texture_clean": True}},
        "F3": {"low_untrusted_fraction": 0.01, "fixture_priors_hit_rate": 0.97,
               "fixture_priors_missing_categories_filled": 5,
               "recheck_success_rate": 0.98, "negative_sample_false_deletion": 0},
        "F4": {"pilot_completed": True, "pilot_calls": 4,
               "pilot_comparison_recorded": True, "pilot_obj_delta": 0.01,
               "gt_in_input_verified": True},
        "F5": {"ycb_c5_passed": 3, "lighting_boundary_passed": True,
               "executability_percent": 90.0, "material_delta_e": 25.0,
               "hb_contrast_completed": True},
        "F6": {"official_judge_completed": True,
               "bias_disclosure_dual_column_recorded": True,
               "range_iou_eval_completed": True, "sweep_stats_recorded": True,
               "partnet_mobility_77_objects": 10},
        "F7": {"triple_column_table_recorded": True,
               "acceptance_report_recorded": True,
               "phase11_handoff_recorded": True,
               "final_d1_run1_run2_compare_ok": True,
               "final_clean_render_audit": True,
               "frozen_scripts_hash_verified": True,
               "user_approval_before_merge": True,
               "merged_to_main": True},
    }


def test_gate_passes_with_all_measured_values():
    from tools.phase10.final_gate import build_gate

    gate = build_gate(_passing_summary(), _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6", "F7"):
        assert gate[key]["passed"] is True, (key, gate[key]["reasons"])


def test_f4_conditional_expansion_requires_cp1_when_delta_high():
    from tools.phase10.final_gate import build_gate

    summary = _passing_summary()
    summary["F4"]["pilot_obj_delta"] = 0.03
    gate = build_gate(summary, _cfg())
    assert gate["F4"]["passed"] is False
    assert any("CP1" in r for r in gate["F4"]["reasons"])
    summary["F4"].update({"expansion_decided_by_cp1": True,
                          "expansion_triggered": True,
                          "expansion_completed": True})
    assert build_gate(summary, _cfg())["F4"]["passed"] is True


def test_f6_gpt6luna_with_bias_disclosure_passes_and_astra_is_soft():
    from tools.phase10.final_gate import build_gate

    summary = _passing_summary()
    summary["F6"]["official_judge_equivalent_completed"] = False
    summary["F6"]["astra_exploration_recorded"] = False
    gate = build_gate(summary, _cfg())
    assert gate["F6"]["passed"] is True
    assert gate["F6"]["soft"]["astra_equivalent_explored"] is False
    # Missing bias disclosure fails.
    summary["F6"]["bias_disclosure_dual_column_recorded"] = False
    gate = build_gate(summary, _cfg())
    assert gate["F6"]["passed"] is False
    assert any("bias dual-column" in r for r in gate["F6"]["reasons"])


def test_f1_requires_residual_decomposition_recorded():
    from tools.phase10.final_gate import build_gate

    summary = _passing_summary()
    summary["F1"]["residual_decomposition_recorded"] = False
    gate = build_gate(summary, _cfg())
    assert gate["F1"]["passed"] is False
    assert any("residual decomposition" in r for r in gate["F1"]["reasons"])


def test_f2_gain_and_fixed_denominator_and_area_ratio():
    from tools.phase10.final_gate import build_gate

    summary = _passing_summary()
    summary["F2"]["scene_dinov3"] = 0.64
    gate = build_gate(summary, _cfg())
    assert gate["F2"]["passed"] is False
    assert any("scene_dinov3" in r for r in gate["F2"]["reasons"])
    summary = _passing_summary()
    summary["F2"]["closed_coverage_fixed_denominator_percent"] = 60.0
    gate = build_gate(summary, _cfg())
    assert gate["F2"]["passed"] is False
    assert any("fixed_denominator" in r for r in gate["F2"]["reasons"])
    summary = _passing_summary()
    summary["F2"]["structure_area_ratio"] = None
    gate = build_gate(summary, _cfg())
    assert gate["F2"]["passed"] is False
    assert any("structure area ratio" in r for r in gate["F2"]["reasons"])


def test_f3_requires_hit_gain_or_missing_category_fill():
    from tools.phase10.final_gate import build_gate

    summary = _passing_summary()
    summary["F3"]["fixture_priors_hit_rate"] = 0.80
    gate = build_gate(summary, _cfg())
    assert gate["F3"]["passed"] is False
    assert any("fixture_priors_hit_rate" in r for r in gate["F3"]["reasons"])
    summary = _passing_summary()
    summary["F3"]["fixture_priors_missing_categories_filled"] = 3
    gate = build_gate(summary, _cfg())
    assert gate["F3"]["passed"] is False
    assert any("filled" in r for r in gate["F3"]["reasons"])


def test_f5_requires_hb_contrast_and_material_gate():
    from tools.phase10.final_gate import build_gate

    summary = _passing_summary()
    summary["F5"]["material_delta_e"] = 35.0
    summary["F5"]["hb_contrast_completed"] = False
    gate = build_gate(summary, _cfg())
    assert gate["F5"]["passed"] is False
    reasons = " ".join(gate["F5"]["reasons"])
    assert "material_delta_e" in reasons and "HB contrast" in reasons


def test_f7_requires_completion_checks():
    from tools.phase10.final_gate import build_gate

    summary = _passing_summary()
    summary["F7"]["final_d1_run1_run2_compare_ok"] = False
    gate = build_gate(summary, _cfg())
    assert gate["F7"]["passed"] is False
    assert any("final D1" in r for r in gate["F7"]["reasons"])
    summary = _passing_summary()
    summary["F7"]["frozen_scripts_unchanged"] = False
    gate = build_gate(summary, _cfg())
    assert gate["F7"]["passed"] is False


def test_v1_delta_convention():
    from tools.phase10.final_gate import v1_delta_pp

    assert v1_delta_pp(0.67, 45.41) == pytest.approx(-44.74)
    assert v1_delta_pp(None, 1.0) is None
