"""Phase 11 P0: gate configuration (plan v1), fail-closed, criterion semantics."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p11.yaml").read_text(encoding="utf-8"))


def test_gate_config_frozen_thresholds_and_cp0_budget():
    cfg = _cfg()
    assert cfg["version"] == "phase11_gate_v1"
    assert cfg["protocol_version"] == "phase11_protocol_v1"
    assert cfg["F1"]["gates"]["obj_at_25"]["hard_min"] == 0.42
    assert cfg["F1"]["gates"]["obj_at_25"]["soft_min"] == 0.50
    assert cfg["F1"]["gates"]["pair_at_10cm"]["hard_min"] == 0.10
    assert cfg["F1"]["gates"]["ocd_cm"]["hard_max"] == 55.0
    assert cfg["F1"]["gates"]["measurement_residual_share"]["hard_max"] == 0.65
    assert cfg["F1"]["gates"]["measurement_residual_share"]["baseline"] == pytest.approx(0.8403878382593548)
    assert cfg["baseline"]["measurement_residual_share_legacy_mean_norm"] == pytest.approx(0.7866583810191614)
    assert cfg["F2"]["gates"]["scene_dinov3"]["hard_min"] == 0.65
    assert cfg["F2"]["gates"]["material_delta_e_synth"]["hard_max"] == 20.0
    assert cfg["F2"]["gates"]["closed_coverage_fixed_denominator_percent"]["hard_min"] == 60.0
    assert cfg["F3"]["gates"]["pair_at_10cm"]["hard_min"] == 0.12
    assert cfg["F3"]["gates"]["adjacency_pair_offset_median_m"]["hard_max"] == 0.08
    assert cfg["F3"]["gates"]["adjacency_pair_offset_median_m"]["hard_drop_fraction_min"] == 0.50
    assert cfg["F4"]["ycb_c5"]["hard_min"] == 3
    assert cfg["F4"]["plan_stability"]["jaccard_hard_min"] == 0.90
    assert cfg["F4"]["material_delta_e"]["hard_max"] == 28.0
    assert cfg["F5"]["partnet_mobility_77"]["sample_min_objects"] == 10
    assert cfg["F5"]["partnet_mobility_77"]["hard"] is True
    assert cfg["F5"]["range_iou"]["extend_to_all_narrowed"] is True
    assert cfg["F6"]["completion_checks"]["final_d1_run1_run2_compare_ok"] is True
    assert cfg["F6"]["completion_checks"]["user_approval_before_merge"] is True
    assert cfg["budget"]["grand_total"]["worst_case_max"] == 1800
    assert cfg["budget"]["judge_selection"] == "gpt-6-luna"
    assert cfg["baseline"]["obj_at_25"] == pytest.approx(0.3333333333)
    assert cfg["baseline"]["adjacency_pair_offset_median_m"] == pytest.approx(1.3714480416)


def test_gate_fails_closed_on_empty_summary():
    from tools.phase11.final_gate import build_gate

    gate = build_gate({}, _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6"):
        assert gate[key]["passed"] is False, key
        assert gate[key]["reasons"]


def test_gate_passes_synthetic_full_summary():
    from tools.phase11.final_gate import build_gate

    summary = {
        "F1": {"obj_at_25": 0.43, "pair_at_10cm": 0.11, "ocd_cm": 50.0,
               "measurement_residual_share": 0.6,
               "residual_before_after_recorded": True,
               "independent_attribution_recorded": True},
        "F2": {"scene_dinov3": 0.66, "material_delta_e_synth": 18.0,
               "closed_coverage_fixed_denominator_percent": 61.0,
               "clean_render_audit": {"geometry_clean": True,
                                      "texture_clean": True},
               "attribution": {"structure_materials": {}, "object_parts": {},
                               "lighting": {}}},
        "F3": {"pair_at_10cm": 0.13, "adjacency_pair_offset_median_m": 0.07,
               "obj_at_25": 0.43, "ocd_cm": 50.0, "f1_obj_at_25": 0.43,
               "f1_ocd_cm": 50.0, "independent_attribution_recorded": True},
        "F4": {"ycb_c5_passed": 3, "plan_stability_jaccard": 0.95,
               "plan_stability_two_runs_recorded": True,
               "planning_duplicate_or_stacking_new": 0,
               "executability_percent": 100.0, "material_delta_e_real": 27.0,
               "lighting_boundary_passed": True,
               "boundary_four_dimensions_retest_recorded": True,
               "hb_contrast_recorded": True},
        "F5": {"partnet_mobility_objects_sampled": 10,
               "partnet_mobility_dataset_available": True,
               "partnet_measurement_recorded": True,
               "range_iou_all_narrowed_evaluated": True},
        "F6": {"triple_column_table_recorded": True,
               "closeout_assessment_recorded": True,
               "acceptance_report_recorded": True,
               "phase12_handoff_recorded": True,
               "final_d1_run1_run2_compare_ok": True,
               "final_clean_render_audit": True,
               "frozen_scripts_hash_verified": True,
               "user_approval_before_merge": True,
               "merge_required": True, "merged_to_main": True},
    }
    gate = build_gate(summary, _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6"):
        assert gate[key]["passed"] is True, (key, gate[key]["reasons"])


def test_f3_guardrail_blocks_tradeoff():
    from tools.phase11.final_gate import build_gate

    cfg = _cfg()
    base = {"F3": {"pair_at_10cm": 0.15,
                   "adjacency_pair_offset_median_m": 0.05,
                   "obj_at_25": 0.40, "ocd_cm": 60.0,
                   "f1_obj_at_25": 0.43, "f1_ocd_cm": 50.0,
                   "independent_attribution_recorded": True}}
    out = build_gate(base, cfg)["F3"]
    assert out["passed"] is False
    assert any("guardrail" in r for r in out["reasons"])


def test_f4_stability_blocks_duplicate_or_low_jaccard():
    from tools.phase11.final_gate import build_gate

    cfg = _cfg()
    f4 = {"ycb_c5_passed": 3, "plan_stability_jaccard": 0.8,
          "plan_stability_two_runs_recorded": True,
          "planning_duplicate_or_stacking_new": 1,
          "executability_percent": 100.0, "material_delta_e_real": 27.0,
          "lighting_boundary_passed": True,
          "boundary_four_dimensions_retest_recorded": True,
          "hb_contrast_recorded": True}
    out = build_gate({"F4": f4}, cfg)["F4"]
    assert out["passed"] is False
    assert sum(1 for r in out["reasons"] if "plan_stability" in r or "duplicate" in r) >= 2


def test_f3_drop_condition_blocks_insufficient_reduction():
    from tools.phase11.final_gate import build_gate
    import copy

    cfg = copy.deepcopy(_cfg())
    cfg["F3"]["gates"]["adjacency_pair_offset_median_m"]["baseline"] = 0.15
    f3 = {"pair_at_10cm": 0.15, "adjacency_pair_offset_median_m": 0.079,
          "obj_at_25": 0.43, "ocd_cm": 50.0, "f1_obj_at_25": 0.43,
          "f1_ocd_cm": 50.0, "independent_attribution_recorded": True}
    out = build_gate({"F3": f3}, cfg)["F3"]
    assert out["passed"] is False
    assert any("drop" in r for r in out["reasons"])
    assert out["values"]["adjacency_pair_offset_drop_fraction"] < 0.5
