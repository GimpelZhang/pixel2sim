"""Phase 12 P0: gate configuration (plan v2), fail-closed, criterion semantics."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p12.yaml").read_text(encoding="utf-8"))


def test_gate_config_frozen_thresholds_and_cp0_budget():
    cfg = _cfg()
    assert cfg["version"] == "phase12_gate_v1"
    assert cfg["protocol_version"] == "phase12_protocol_v1"
    assert cfg["F1"]["gates"]["measurement_residual_share"]["hard_max"] == 0.65
    assert cfg["F1"]["gates"]["obj_at_25"]["hard_min"] == 0.42
    assert cfg["F1"]["gates"]["obj_at_25"]["soft_min"] == 0.50
    assert cfg["F1"]["gates"]["ocd_cm"]["hard_max"] == 55.0
    assert cfg["F1"]["gates"]["ocd_cm"]["soft_max"] == 25.0
    assert cfg["F1"]["gates"]["obb_fit"]["hard"] is True
    assert cfg["F2"]["gates"]["scene_dinov3"]["hard_min"] == 0.65
    assert cfg["F2"]["gates"]["material_delta_e_synth"]["hard_max"] == 20.0
    assert cfg["F2"]["gates"]["parts_scenes_with_rsi"]["hard_min_scenes"] == 8
    assert cfg["F2"]["gates"]["closed_coverage_fixed_denominator_percent"]["hard_min"] == 60.0
    assert cfg["F2"]["gates"]["clean_render_audit"]["required_pass_scenes"] == 9
    assert cfg["F3"]["gates"]["pair_at_10cm"]["hard_min"] == 0.12
    assert cfg["F3"]["gates"]["adjacency_pair_offset_median_m"]["hard_max"] == 0.08
    assert cfg["F3"]["gates"]["adjacency_pair_offset_median_m"]["hard_drop_fraction_min"] == 0.50
    assert cfg["F4"]["ycb_c5"]["hard_min"] == 3
    assert cfg["F4"]["lighting_boundary"]["per_scene_all_pass"] is True
    assert cfg["F4"]["material_delta_e"]["hard_max"] == 28.0
    assert cfg["F4"]["plan_stability"]["jaccard_hard_min"] == 0.90
    assert cfg["F5"]["partnet_77"]["sample_min_objects"] == 10
    assert cfg["F5"]["partnet_77"]["hard"] is True
    assert cfg["F5"]["range_oven"]["hard"] is True
    assert cfg["F6"]["closeout_paper_tier_rule"].startswith("F1(2) obj_at_25 >= 0.42")
    assert cfg["F6"]["completion_checks"]["user_approval_before_merge"] is True
    assert cfg["budget"]["table"]["total"]["typical"] == 532
    assert cfg["budget"]["table"]["total"]["worst_case_max"] == 1500
    assert cfg["budget"]["counting_unit"] == "receipts"
    assert cfg["matched_set"]["objects_count"] == 57
    assert cfg["matched_set"]["pairs_count"] == 58
    assert cfg["matched_set"]["gt_objects_full"] == 90
    assert cfg["matched_set"]["gt_pairs_full"] == 134
    assert cfg["baseline"]["obj_at_25"] == pytest.approx(0.3333333333)
    assert cfg["baseline"]["measurement_residual_share"] == pytest.approx(0.8396141980)
    assert cfg["baseline"]["adjacency_pair_offset_median_m"] == pytest.approx(1.3714480416)
    assert cfg["baseline"]["scene_dinov3_clean"] == pytest.approx(0.5848428683)
    assert cfg["baseline"]["material_delta_e_synth"] == pytest.approx(29.5457605972)


def _full_summary():
    return {
        "F1": {"obj_at_25": 0.43, "pair_at_10cm": 0.11, "ocd_cm": 50.0,
               "measurement_residual_share": 0.6,
               "residual_before_after_recorded": True,
               "prior_purity_recorded": True,
               "causal_ablation_recorded": True,
               "causal_ablation": {"prior_only": {}, "scale_only": {}, "both": {}},
               "obb_fit_unit_test_passed": True,
               "obb_fit_contribution_table_recorded": True,
               "obb_fit_docstring_consistent": True},
        "F2": {"scene_dinov3": 0.66, "material_delta_e_synth": 18.0,
               "closed_coverage_fixed_denominator_percent": 61.0,
               "parts_scenes_with_rsi": 8,
               "clean_render_audit": {
                   "geometry_clean": True, "texture_clean": True,
                   "pass_scenes": 9,
                   "texture_source_assertions": {
                       "no_image_file_assets": True,
                       "no_observation_hashes": True,
                       "procedural_param_source_recorded": True}},
               "attribution": {"structure_materials": {}, "object_parts": {},
                               "lighting": {}},
               "coverage_rule_disclosure_recorded": True},
        "F3": {"pair_at_10cm": 0.13, "adjacency_pair_offset_median_m": 0.07,
               "obj_at_25": 0.43, "ocd_cm": 50.0, "f1_obj_at_25": 0.43,
               "f1_ocd_cm": 50.0,
               "copypose_rules_unit_test_passed": True,
               "copypose_per_scene_placement_log_recorded": True,
               "copypose_integrated_with_layout_v2": True,
               "independent_attribution_recorded": True},
        "F4": {"ycb_c5_passed": 3,
               "lighting_boundary_all_scenes_passed": True,
               "material_delta_e_real": 27.0,
               "plan_stability_jaccard": 0.95,
               "plan_stability_two_runs_recorded": True,
               "planning_duplicate_or_stacking_new": 0,
               "bare_llm_jaccard_disclosure_recorded": True},
        "F5": {"instrument_archive_recorded": True,
               "partnet_77_manifest_file_recorded": True,
               "partnet_77_manifest_sha256_recorded": True,
               "partnet_77_request_response_recorded": True,
               "partnet_77_dataset_available": True,
               "partnet_77_objects_sampled": 10,
               "partnet_77_measurement_recorded": True,
               "partnet_77_footnote_recorded": True,
               "range_oven_root_cause_recorded": True,
               "range_oven_repro_script_recorded": True,
               "range_oven_impact_assessment_recorded": True,
               "range_oven_fix_or_qualitative_archive_recorded": True,
               "range_oven_qualitative_metric_credible_stated": True},
        "F6": {"triple_column_table_recorded": True,
               "debt_reconciliation_table_recorded": True,
               "closeout_assessment_recorded": True,
               "phase13_recommendation_recorded": True,
               "acceptance_report_recorded": True,
               "phase13_handoff_recorded": True,
               "final_d1_run1_run2_compare_ok": True,
               "final_clean_render_audit": True,
               "frozen_scripts_hash_verified": True,
               "user_approval_before_merge": True,
               "merge_required": True, "merged_to_main": True},
    }


def test_gate_fails_closed_on_empty_summary():
    from tools.phase12.final_gate import build_gate

    gate = build_gate({}, _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6"):
        assert gate[key]["passed"] is False, key
        assert gate[key]["reasons"]


def test_gate_passes_synthetic_full_summary():
    from tools.phase12.final_gate import build_gate

    gate = build_gate(_full_summary(), _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6"):
        assert gate[key]["passed"] is True, (key, gate[key]["reasons"])


def test_f1_obb_acceptance_required():
    from tools.phase12.final_gate import build_gate

    cfg = _cfg()
    for field in ("obb_fit_unit_test_passed", "obb_fit_contribution_table_recorded",
                  "obb_fit_docstring_consistent"):
        s = _full_summary()
        s["F1"][field] = False
        out = build_gate(s, cfg)["F1"]
        assert out["passed"] is False, field


def test_f1_causal_ablation_arms_required():
    from tools.phase12.final_gate import build_gate

    cfg = _cfg()
    s = _full_summary()
    s["F1"]["causal_ablation"] = {"prior_only": {}, "both": {}}
    out = build_gate(s, cfg)["F1"]
    assert out["passed"] is False
    assert any("ablation" in r for r in out["reasons"])


def test_f2_texture_source_assertions_required():
    from tools.phase12.final_gate import build_gate

    cfg = _cfg()
    for field in ("no_image_file_assets", "no_observation_hashes",
                  "procedural_param_source_recorded"):
        s = _full_summary()
        s["F2"]["clean_render_audit"]["texture_source_assertions"][field] = False
        out = build_gate(s, cfg)["F2"]
        assert out["passed"] is False, field


def test_f3_guardrail_blocks_tradeoff():
    from tools.phase12.final_gate import build_gate

    cfg = _cfg()
    base = _full_summary()
    base["F3"]["obj_at_25"] = 0.40
    base["F3"]["f1_obj_at_25"] = 0.43
    out = build_gate(base, cfg)["F3"]
    assert out["passed"] is False
    assert any("guardrail" in r for r in out["reasons"])


def test_f3_adjacency_drop_condition():
    from tools.phase12.final_gate import build_gate

    cfg = _cfg()
    s = _full_summary()
    s["F3"]["adjacency_pair_offset_median_m"] = 0.07  # passes abs and drop
    assert build_gate(s, cfg)["F3"]["passed"] is True
    s["F3"]["adjacency_pair_offset_median_m"] = 0.069  # drop 95% ok
    assert build_gate(s, cfg)["F3"]["passed"] is True
    # a hypothetical high baseline drop failure keeps the dual condition
    cfg2 = _cfg()
    cfg2["F3"]["gates"]["adjacency_pair_offset_median_m"]["hard_max"] = 1.0
    cfg2["F3"]["gates"]["adjacency_pair_offset_median_m"]["hard_drop_fraction_min"] = 0.99
    s["F3"]["adjacency_pair_offset_median_m"] = 0.5
    out = build_gate(s, cfg2)["F3"]
    assert out["passed"] is False
    assert any("drop" in r for r in out["reasons"])


def test_f4_lighting_all_scene_and_stability_required():
    from tools.phase12.final_gate import build_gate

    cfg = _cfg()
    s = _full_summary()
    s["F4"]["lighting_boundary_all_scenes_passed"] = False
    out = build_gate(s, cfg)["F4"]
    assert out["passed"] is False
    s = _full_summary()
    s["F4"]["plan_stability_jaccard"] = 0.8
    s["F4"]["planning_duplicate_or_stacking_new"] = 1
    out = build_gate(s, cfg)["F4"]
    assert out["passed"] is False
    assert any("duplicate" in r for r in out["reasons"])


def test_f5_partnet_unavailable_honest_fail():
    from tools.phase12.final_gate import build_gate

    cfg = _cfg()
    s = _full_summary()
    s["F5"]["partnet_77_dataset_available"] = False
    s["F5"]["partnet_77_objects_sampled"] = 0
    out = build_gate(s, cfg)["F5"]
    assert out["passed"] is False
    assert any("PartNet-77" in r for r in out["reasons"])
