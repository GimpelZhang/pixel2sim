"""Phase 19 gate unit tests (pure config / frozen-rule checks)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
GATE = ROOT / "configs" / "gate_p19.yaml"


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
    assert g["guardrail"]["adoption_semantics"]["formula"] == \
        "adopted = guardrail_all5_pass AND obj_delta > 0"
    assert g["budget"]["table"]["total"]["worst_case_max"] == 747
    assert g["budget"]["table"]["total"]["hard_ceiling"] == 1000


def test_mask_quality_gates_frozen():
    g = _gate()
    mg = g["F1"]["prereg"]["mask_quality_gates"]
    assert mg["same_class_adjacent_pair"]["iou_mean_max"] == 0.25
    assert mg["same_class_adjacent_pair"]["iou_p90_max"] == 0.35
    assert mg["same_class_adjacent_pair"]["adjacency_m"] == 1.5
    assert mg["cross_view_consistency"]["min"] == 0.80
    rg = mg["recall_gate"]
    assert rg["neighbor_radius_m"] == 0.02
    assert rg["require_per_object"] == "recall_new >= recall_old"
    assert rg["nonempty_mask_views_ratio"] == "disclose_only_not_a_gate"
    assert rg["visible_points"] == "disclose_only_not_a_gate"
    assert "nearest-neighbour" in rg["metric"]
    assert g["F1"]["prereg"]["two_state"]["model_calls_max"] == 27


def test_p2_trust_proxy_and_misjudgment_frozen():
    g = _gate()
    tp = g["F2"]["prereg"]["trust_proxy"]
    assert tp["nonempty_mask_views_min"] == 3
    assert tp["reprojection_iou_median_min"] == 0.6
    assert tp["projected_convex_hull_mask_pixel_fraction_min"] == 0.5
    assert tp["runtime_evidence_only"] is True
    assert tp["gt_visible_rate_audit_only"] is True
    mij = g["F2"]["prereg"]["misjudgment_rate"]
    assert mij["fp_max"] == 0.20
    assert mij["fn_max"] == 0.20
    assert g["F2"]["prereg"]["skipped_submodules"] == [
        "prior_calibration_size_inflation", "scale_refit",
        "box_refit_secondary_correction"]


def test_p3_anti_inflation_and_condition_frozen():
    g = _gate()
    ai = g["F3"]["prereg"]["anti_inflation"]
    assert ai["visible_surface_reprojection_iou_min"] == 0.90
    assert ai["area_growth_max"] == 1.5
    assert ai["hidden_inner_shell_count"] == 0
    assert ai["duplicate_faces"] == 0
    assert ai["self_intersections"] == 0
    assert ai["completion_fraction_max"] == 0.35
    assert g["F3"]["prereg"]["residual_center_bucket_threshold"] == 8
    assert g["F3"]["prereg"]["prereg_obj_gain_range"] == [0, 2]


def test_archive_checklist_34_items():
    g = _gate()
    items = g["F4"]["archive_checklist"]
    ids = [i["id"] for i in items]
    assert len(ids) == 34
    assert len(set(ids)) == 34
    for required in (
            "mechanism_results_final_table", "bridge_table_prereg",
            "clean_chain_diagnostic", "arm2_decomposition",
            "bleed_pairs_audit", "prompt_audit",
            "prompt_sensitivity_probe_recorded",
            "cleaning_baselines_extended", "prompt_regen_gt_free",
            "mask_quality_gates", "evidence_adaptive_criteria",
            "gt_free_scans", "off_arm_repro_check",
            "arm_build_symlink_guard", "incremental_two_state_table",
            "guardrail_adoption_log", "neutral_not_adopted_list",
            "anti_inflation_assertions", "anti_trust_drop_assertions",
            "negative_results_index", "tier_rule_formula_frozen",
            "budget_receipts", "migration_matrix_updated",
            "consistency_checklist_recorded", "clean_sixth_check",
            "prior_mechanisms_not_reopened",
            "method_layer_distinction_disclosed",
            "foundation_provenance_frozen", "oracle_arm_flaws_disclosed",
            "p13_verdict_readonly_and_parallel", "archive_override_recorded",
            "real_domain_non_regression", "d1_final_freeze_verify",
            "phase20_dual_recommendation_and_merge"):
        assert required in ids


def test_required_delta_fields_six():
    g = _gate()
    assert g["guardrail"]["required_delta_fields"] == [
        "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
        "closed_coverage_fixed_denominator_percent", "delivered_arm_dinov3",
        "measurement_residual_share"]


def test_p0_definitions_and_cp0_frozen():
    g = _gate()
    p0 = g["P0_definitions"]
    assert p0["clean_chain"]["alpha_n_dest_min"] == 5
    assert p0["clean_chain"]["beta_n_dest_max"] == 1
    assert p0["clean_chain"]["middle_band"] == [2, 4]
    assert p0["bleed_pairs"]["voxel_m"] == 0.02
    assert p0["bleed_pairs"]["iou_threshold"] == 0.25
    assert p0["bleed_pairs"]["adjacency_m"] == 1.5
    assert p0["bleed_pairs"]["bleed_pairs_min_branch_a"] == 8
    assert p0["prompt_audit"]["undisambiguated_ratio_threshold"] == 0.5
    ps = p0["prompt_sensitivity"]
    assert ps["n_pairs"] == 4
    assert ps["change_cloud_iou"] == 0.90
    assert ps["unresponsive_view_iou"] == 0.99
    assert ps["prompt_rule_v2"]["phrase_first_max_words"] == 8
    assert ps["prompt_rule_v2"]["avoid_long_compound_spatial_clauses"] is True
    assert p0["cleaning_baselines"]["sealed_as_probe"] is True
    assert p0["cleaning_baselines"]["best_gain_objects_arm2"] == 5
    assert p0["cleaning_baselines"]["best_gain_objects_arm3"] == 4
    assert g["CP0"]["cp0b"]["wall_seconds_max_per_scene"] == 900
