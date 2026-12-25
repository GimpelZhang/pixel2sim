"""Phase 13 P0: gate configuration, freeze manifest and four-check audit."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p13.yaml").read_text(encoding="utf-8"))


def test_gate_config_frozen_thresholds_and_cp0_budget():
    cfg = _cfg()
    assert cfg["version"] == "phase13_gate_v1"
    assert cfg["protocol_version"] == "phase13_protocol_v1"
    assert cfg["plan_sha256"] == (
        "0104468a2c70fecaeab1f8bf1103ae143fae1be502dd04d1b7ae5e517c652720")
    assert cfg["F1"]["gates"]["obj_at_25"]["hard_min"] == 0.42
    assert cfg["F1"]["gates"]["obj_at_25"]["soft_min"] == 0.50
    assert cfg["F1"]["gates"]["closed_coverage_fixed_denominator_percent"]["hard_min"] == 60.0
    assert cfg["F1"]["gates"]["measurement_residual_share"]["hard_max"] == 0.65
    assert cfg["F1"]["gates"]["pair_at_10cm"]["hard_min"] == 0.12
    assert cfg["F1"]["gates"]["adjacency_pair_offset_median_m"]["hard_max"] == 0.08
    assert cfg["F1"]["gates"]["adjacency_pair_offset_median_m"]["hard_drop_fraction_min"] == 0.50
    assert cfg["F1"]["gates"]["ocd_cm"]["hard_max"] == 55.0
    assert cfg["F1"]["gates"]["ocd_cm"]["same_set_no_regression_max"] == pytest.approx(80.25139, abs=1e-3)
    assert cfg["baseline"]["lighting_boundary_all_scenes_passed"] is False
    assert cfg["F2"]["gates"]["scene_dinov3"]["hard_min"] == 0.65
    assert cfg["F2"]["gates"]["material_delta_e_synth"]["hard_max"] == 20.0
    assert cfg["F2"]["gates"]["texture_prior_library"]["min_samples_per_category"] == 20
    assert cfg["F2"]["gates"]["texture_prior_library"]["min_categories"] == 3
    assert cfg["F2"]["gates"]["clean_render_audit_four_check"]["required_pass_scenes"] == 9
    assert cfg["F3"]["ycb_c5"]["hard_min"] == 3
    assert cfg["F3"]["ycb_c5"]["dual_baseline"]["frozen_baseline_obb"]["passed"] == 0
    assert cfg["F3"]["ycb_c5"]["dual_baseline"]["pre_obb_baseline"]["passed"] == 1
    assert cfg["F3"]["material_delta_e"]["hard_max"] == 28.0
    assert cfg["F3"]["plan_stability"]["pipeline_jaccard_hard_min"] == 0.90
    assert cfg["F3"]["obb_trust_gate"]["min_positive_examples"] == 2
    assert cfg["F4"]["cp0_approved"] is True
    assert cfg["F5"]["freeze_required"]["file_level_count"] == 9
    assert cfg["F5"]["closeout_paper_tier_rule"].startswith("F1(1) obj_at_25 >= 0.42")
    assert cfg["budget"]["table"]["total"]["typical"] == 832
    assert cfg["budget"]["table"]["total"]["worst_case_max"] == 1700
    assert cfg["budget"]["counting_unit"] == "receipts"
    assert cfg["matched_set"]["objects_count"] == 57
    assert cfg["matched_set"]["pairs_count"] == 58
    assert cfg["baseline"]["obj_at_25"] == pytest.approx(0.3333333333)
    assert cfg["baseline"]["scene_dinov3_clean"] == pytest.approx(0.6107965260)
    assert cfg["baseline"]["material_delta_e_synth"] == pytest.approx(30.2821085923)
    assert cfg["baseline"]["ycb_c5_passed"] == 0
    assert cfg["baseline"]["ycb_c5_pre_obb_passed"] == 1


def test_freeze_manifest_has_nine_categories():
    from tools.phase13.verify_freeze import main as verify_main

    content = (ROOT / "docs" / "phase13" / "p0_freeze.json").read_text(encoding="utf-8")
    manifest = json.loads(content)
    assert len(manifest["files"]) == 9
    cats = set(manifest["frozen_categories"].values())
    assert cats == {"gate", "protocol", "final_gate", "collect_gate_inputs",
                    "verify_freeze", "audit", "unit_test", "plan_snapshot",
                    "instrument_hash"}
    assert manifest["plan_sha256"] == (
        "0104468a2c70fecaeab1f8bf1103ae143fae1be502dd04d1b7ae5e517c652720")
    assert verify_main() == 0


def _full_summary():
    return {
        "F1": {
            "obj_at_25_same_set": 0.43, "obj_at_25_full": 0.43,
            "pair_at_10cm_same_set": 0.13, "pair_at_10cm_full": 0.13,
            "ocd_cm_same_set": 50.0, "ocd_cm_full": 50.0,
            "measurement_residual_share": 0.6,
            "closed_coverage_fixed_denominator_percent": 61.0,
            "adjacency_pair_offset_median_m": 0.07,
            "entity_unit_test_passed": True,
            "migration_matrix_recorded": True,
            "entity_per_scene_log_recorded": True,
            "entity_attribution_table_recorded": True,
            "entity_split_materialized": True,
            "bridge_table_recorded": True,
            "dual_column_recorded": True,
        },
        "F2": {
            "scene_dinov3": 0.66, "material_delta_e_synth": 18.0,
            "lighting_boundary_all_scenes_passed": True,
            "delivered_arm": "combo",
            "same_arm_rule_satisfied": True,
            "texture_prior_library": {
                "categories_count": 3,
                "schema_recorded": True, "usage_proof_recorded": True,
                "categories": {
                    "wood": {"n_samples": 24, "param_hash": "a" * 64,
                             "holdout": {"residual_median": 0.05, "passed": True}},
                    "stone": {"n_samples": 24, "param_hash": "b" * 64,
                              "holdout": {"residual_median": 0.05, "passed": True}},
                    "fabric": {"n_samples": 24, "param_hash": "c" * 64,
                               "holdout": {"residual_median": 0.05, "passed": True}},
                }},
            "clean_render_audit": {
                "geometry_clean": True, "texture_clean": True,
                "four_check_passed": True, "pass_scenes": 9,
                "texture_source_assertions": {
                    "no_image_file_assets": True,
                    "no_observation_hashes": True,
                    "procedural_param_source_recorded": True,
                    "generation_input_whitelist": True,
                    "param_hash_provenance": True},
            },
            "rsi_parts_non_regression": {
                "parts_scenes_with_rsi": 9, "coverage_percent": 50.0},
            "attribution": {"baseline": {}, "prior_only": {},
                            "highfreq_only": {}, "combo": {}},
        },
        "F3": {
            "ycb_c5_passed": 3,
            "dual_baseline_frozen_obb_passed": 0,
            "dual_baseline_pre_obb_passed": 1,
            "net_gain_attribution_recorded": True,
            "lighting_boundary_all_scenes_passed": True,
            "material_delta_e_real": 27.0,
            "plan_stability_jaccard": 0.95,
            "plan_stability_two_runs_recorded": True,
            "planning_duplicate_or_stacking_new": 0,
            "cold_start_rerun_recorded": True,
            "plan_cache_hit_rate": 0.9,
            "bare_llm_jaccard_disclosure_recorded": True,
            "bare_llm_jaccard_mean": 0.35,
            "obb_trust_gate_matrix_recorded": True,
            "obb_trust_gate_unit_tests_passed": True,
            "obb_positive_examples": 2,
            "obb_negative_examples": 2,
            "obb_gate_log_coverage_fraction": 1.0,
            "hb_carried_reference_disclosed": True,
        },
        "F4": {
            "diagnostic_completed": True, "documented": True,
            "reproduction_arm_recorded": True, "engineering_arm_recorded": True,
            "engineering_arm_separate_column": True,
            "fixed_perception_version_recorded": True,
            "prereg_criteria_applied": True,
            "prereg_criteria_file": "docs/phase13/f4_prereg.md",
            "scenes_count": 9,
        },
        "F5": {
            "triple_column_final_table_recorded": True,
            "closeout_assessment_v3_recorded": True,
            "acceptance_report_recorded": True,
            "phase14_handoff_recorded": True,
            "final_d1_run1_run2_compare_ok": True,
            "clean_render_audit_four_check_passed": True,
            "frozen_files_hash_verified": True,
            "frozen_files_checked": 9,
            "consistency_checklist_recorded": True,
            "user_approval_before_merge": True,
            "merged_to_main": True,
            "closeout_paper_tier": "achieved",
        },
    }


def test_empty_summary_fails_closed():
    from tools.phase13.final_gate import build_gate

    gate = build_gate({}, _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5"):
        assert gate[key]["passed"] is False


def test_full_summary_passes_all_gates():
    from tools.phase13.final_gate import build_gate

    gate = build_gate(_full_summary(), _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5"):
        assert gate[key]["passed"] is True, gate[key]["reasons"]


def test_f1_split_materialised_required_cp1_ruling():
    from tools.phase13.final_gate import build_gate

    s = _full_summary()
    s["F1"]["entity_split_materialized"] = False
    out = build_gate(s, _cfg())["F1"]
    assert out["passed"] is False
    assert any("split" in r for r in out["reasons"])


def test_f1_decision_uses_full_column_and_same_set_no_regression():
    from tools.phase13.final_gate import build_gate

    # absolute threshold decided on the full column
    s = _full_summary()
    s["F1"]["obj_at_25_same_set"] = 0.45
    s["F1"]["obj_at_25_full"] = 0.40  # below 0.42 -> fails
    out = build_gate(s, _cfg())["F1"]
    assert out["passed"] is False
    assert any("obj_at_25" in r for r in out["reasons"])
    # same-set column drives the OCD no-regression guard
    s = _full_summary()
    s["F1"]["ocd_cm_same_set"] = 85.0
    out = build_gate(s, _cfg())["F1"]
    assert out["passed"] is False
    assert any("same-set" in r for r in out["reasons"])
    s = _full_summary()
    s["F1"]["dual_column_recorded"] = False
    out = build_gate(s, _cfg())["F1"]
    assert out["passed"] is False


def test_f2_same_arm_and_four_check_required():
    from tools.phase13.final_gate import build_gate

    s = _full_summary()
    s["F2"]["same_arm_rule_satisfied"] = False
    out = build_gate(s, _cfg())["F2"]
    assert out["passed"] is False
    assert any("same delivered arm" in r for r in out["reasons"])
    s = _full_summary()
    s["F2"]["clean_render_audit"]["texture_source_assertions"][
        "generation_input_whitelist"] = False
    out = build_gate(s, _cfg())["F2"]
    assert out["passed"] is False
    s = _full_summary()
    s["F2"]["texture_prior_library"]["categories"]["wood"]["n_samples"] = 10
    out = build_gate(s, _cfg())["F2"]
    assert out["passed"] is False


def test_f3_dual_baseline_cold_start_and_obb_gate_required():
    from tools.phase13.final_gate import build_gate

    s = _full_summary()
    s["F3"]["dual_baseline_pre_obb_passed"] = 0
    assert build_gate(s, _cfg())["F3"]["passed"] is False
    s = _full_summary()
    s["F3"]["cold_start_rerun_recorded"] = False
    out = build_gate(s, _cfg())["F3"]
    assert out["passed"] is False
    assert any("cold-start" in r for r in out["reasons"])
    s = _full_summary()
    s["F3"]["obb_negative_examples"] = 1
    assert build_gate(s, _cfg())["F3"]["passed"] is False
    s = _full_summary()
    s["F3"]["obb_gate_log_coverage_fraction"] = 0.9
    assert build_gate(s, _cfg())["F3"]["passed"] is False


def test_f4_and_f5_completion_checks():
    from tools.phase13.final_gate import build_gate

    s = _full_summary()
    s["F4"]["engineering_arm_separate_column"] = False
    assert build_gate(s, _cfg())["F4"]["passed"] is False
    s = _full_summary()
    s["F5"]["frozen_files_checked"] = 8
    assert build_gate(s, _cfg())["F5"]["passed"] is False
    s = _full_summary()
    s["F5"]["merged_to_main"] = False
    assert build_gate(s, _cfg())["F5"]["passed"] is False


# --------------------------------------------------------------------------
# four-check texture audit unit tests (P0 frozen spec)
# --------------------------------------------------------------------------

SIMPLE_SCENE = """<mujoco model="t">
  <compiler angle="radian" autolimits="true"/>
  <asset>
    <material name="p9mat_o1__v_body" rgba="0.6 0.4 0.2 1" specular="0.1" shininess="0.1" reflectance="0"/>
  </asset>
  <worldbody>
    <body name="o1__body" pos="1 1 0">
      <geom name="o1__v_body" type="box" size="0.3 0.25 0.5" pos="0 0 0.5" group="2" contype="0" conaffinity="0" material="p9mat_o1__v_body"/>
    </body>
  </worldbody>
</mujoco>
"""


def _write_run(tmp_path: Path):
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(SIMPLE_SCENE, encoding="utf-8")
    (run / "scene" / "plan.json").write_text(json.dumps({
        "objects": [{"object_id": "o1", "category": "cabinet"}]}), encoding="utf-8")
    (run / "appearance_params.json").write_text(json.dumps({
        "version": "p11_appearance_params_v1",
        "materials": {"o1__v_body": {"rgba": [0.6, 0.4, 0.2, 1.0]}},
        "procedural_textures": [], "observation_pixels_baked": False}),
        encoding="utf-8")
    return run


def test_texture_audit_four_checks_pass_on_clean_procedural(tmp_path):
    from p2s.dsl.textures import apply_procedural_textures
    from tools.phase9.clean_render_audit import audit_run

    run = _write_run(tmp_path)
    apply_procedural_textures(run / "scene" / "scene.xml",
                              run / "appearance_params.json")
    audit = audit_run(run)
    src = audit["texture_source_assertions"]
    assert audit["passed"] is True
    assert src["generation_input_whitelist"] is True
    assert src["param_hash_provenance"] is True
    assert src["four_check_passed"] is True


def test_texture_audit_flags_non_whitelisted_generation_input(tmp_path):
    from p2s.dsl.textures import apply_procedural_textures
    from tools.phase9.clean_render_audit import audit_run

    run = _write_run(tmp_path)
    apply_procedural_textures(run / "scene" / "scene.xml",
                              run / "appearance_params.json")
    params = json.loads((run / "appearance_params.json").read_text())
    params["procedural_textures"][0]["inputs"] = {
        "category": "wood", "source_image": "obs/01.png"}
    (run / "appearance_params.json").write_text(json.dumps(params))
    audit = audit_run(run)
    assert audit["texture_source_assertions"]["generation_input_whitelist"] is False
    assert audit["passed"] is False


def test_texture_audit_flags_missing_param_hash_provenance(tmp_path):
    from p2s.dsl.textures import apply_procedural_textures
    from tools.phase9.clean_render_audit import audit_run

    run = _write_run(tmp_path)
    apply_procedural_textures(run / "scene" / "scene.xml",
                              run / "appearance_params.json")
    params = json.loads((run / "appearance_params.json").read_text())
    del params["procedural_textures"][0]["param_hash"]
    (run / "appearance_params.json").write_text(json.dumps(params))
    audit = audit_run(run)
    assert audit["texture_source_assertions"]["param_hash_provenance"] is False
    assert audit["passed"] is False


def test_texture_audit_still_flags_image_file_asset(tmp_path):
    from tools.phase9.clean_render_audit import audit_run

    run = _write_run(tmp_path)
    xml = run / "scene" / "scene.xml"
    xml.write_text(SIMPLE_SCENE.replace(
        "<asset>", '<asset><texture name="bad" type="2d" file="obs.png"/>'),
        encoding="utf-8")
    audit = audit_run(run)
    assert audit["texture_source_assertions"]["no_image_file_assets"] is False
    assert audit["texture_source_assertions"]["four_check_passed"] is False
    assert audit["passed"] is False


def test_texture_prior_schema_and_holdout_threshold():
    cfg = _cfg()
    lib = cfg["F2"]["gates"]["texture_prior_library"]
    assert lib["fit_sample_residual_median_max"] == 0.15
    assert lib["min_samples_per_category"] == 20


def test_gate_consistency_with_baseline_file():
    cfg = _cfg()
    base = json.loads(Path("/mnt/E/pixel2sim/runs_p13/p0/baseline.json")
                      .read_text(encoding="utf-8"))
    assert cfg["baseline"]["obj_at_25"] == pytest.approx(base["obj_at_25"])
    assert cfg["baseline"]["scene_dinov3_clean"] == pytest.approx(base["scene_dinov3"])
    assert cfg["baseline"]["material_delta_e_synth"] == pytest.approx(
        base["material_delta_e_synth"])
    assert cfg["matched_set"]["objects_count"] == 57
    assert cfg["matched_set"]["pairs_count"] == 58
