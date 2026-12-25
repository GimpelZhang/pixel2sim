"""Phase 9 P0: gate configuration, v1 delta sign convention, clean-render audit."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p9.yaml").read_text(encoding="utf-8"))


def test_v1_delta_locked_convention_matches_paper_and_phase8():
    from tools.phase9.final_gate import v1_delta_pp

    # Paper v1 Table 5: full 0.67, w/o both 45.41 -> -44.74 pp.
    assert v1_delta_pp(0.67, 45.41) == pytest.approx(-44.74)
    # Phase 8 baseline: full 48.89, w/o both 47.78 -> +1.11 pp (positive).
    assert v1_delta_pp(48.888888888888886, 47.77777777777778) == pytest.approx(1.1111111111111072)
    assert v1_delta_pp(None, 1.0) is None


def test_gate_config_frozen_thresholds_and_cp0_budget():
    cfg = _cfg()
    assert cfg["version"].startswith("phase9_gate")
    assert cfg["F1"]["gates"]["fallback_fraction"]["hard_max"] == 0.20
    assert cfg["F1"]["gates"]["obj_at_25"]["hard_min"] == 0.30
    assert cfg["F1"]["gates"]["pair_at_10cm"]["hard_min"] == 0.05
    assert cfg["F1"]["gates"]["ocd_cm"]["hard_max"] == 50.0
    assert cfg["F2"]["enabled"] is True
    assert cfg["F2"]["max_calls_per_scene"] == 500
    assert cfg["F3"]["gates"]["ppen_rest_median_percent"]["hard_max"] == 10.0
    assert cfg["F3"]["gates"]["ppen_union_pair_count_percent"]["hard_max"] == 3.81
    assert cfg["F4"]["gates"]["material_delta_e"]["hard_max"] == 20.0
    assert cfg["F5"]["v1_delta_definition"].startswith("delta = full - w/o_both")
    assert cfg["F6"]["ycb_c5"]["hard_min"] == 3
    assert cfg["F7"]["official_judge"]["model"] == "gpt-6-luna"
    assert cfg["F7"]["dinov3_weight_pin"]["weights_sha256"] == (
        "1f9ed8a2378d65e24bb710ba522ac9fa7be4e036d7aefb4384ce022833926332")
    assert cfg["budget"]["grand_total"]["worst_case_max"] == 7500


def test_gate_fails_closed_on_empty_summary():
    from tools.phase9.final_gate import build_gate

    gate = build_gate({}, _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6", "F7"):
        assert gate[key]["passed"] is False, key
        assert gate[key]["reasons"]


def test_gate_passes_with_all_measured_values():
    from tools.phase9.final_gate import build_gate

    summary = {
        "F1": {"fallback_fraction": 0.15, "obj_at_25": 0.35,
               "pair_at_10cm": 0.07, "ocd_cm": 45.0,
               "remeasure_unit_and_injection_passed": True},
        "F2": {"obj_at_25": 0.50, "pair_at_10cm": 0.14, "ocd_cm": 30.0,
               "calls_per_scene_max": 420},
        "F3": {"scenes_with_union_penetrating_objects_le_1": 8,
               "ocd_not_rise_after_repair": True,
               "scenes_with_zero_intra_object_self_intersection": 9,
               "ppen_rest_median_percent": 0.0,
               "ppen_union_pair_count_percent": 1.0,
               "negative_sample_false_repair": 0},
        "F4": {"scene_dinov3": 0.70, "material_delta_e": 15.0,
               "lighting_boundary_passed": True, "clean_render_asserted": True,
               "mllm_clean": {"complete": 2.5, "layout": 2.5, "function": 2.5}},
        "F5": {"full_obj_at_25": 0.35, "w_o_fitting_obj_at_25": 0.30,
               "full_minus_wo_repair_closed_pp": 3.0,
               "v1_full_mean_percent": 10.0, "v1_w_o_both_mean_percent": 45.0},
        "F6": {"ycb_c5_passed": 3, "lighting_boundary_passed": True,
               "executability_percent": 90.0},
        "F7": {"official_judge_completed": True,
               "official_judge_equivalent_completed": True,
               "dinov3_weight_consistency_verified": True,
               "v1_community_check_recorded": True,
               "clean_render_audit": {"geometry_clean": True, "texture_clean": True}},
    }
    gate = build_gate(summary, _cfg())
    for key in ("F1", "F2", "F3", "F4", "F5", "F6", "F7"):
        assert gate[key]["passed"] is True, (key, gate[key]["reasons"])
    assert gate["F5"]["values"]["locked_v1_delta_pp"] == pytest.approx(-35.0)


def test_f5_v1_delta_must_be_negative_and_positive_value_fails():
    from tools.phase9.final_gate import build_gate

    summary = {"F5": {"full_obj_at_25": 0.35, "w_o_fitting_obj_at_25": 0.30,
                      "full_minus_wo_repair_closed_pp": 3.0,
                      "v1_full_mean_percent": 48.89,
                      "v1_w_o_both_mean_percent": 47.78}}
    gate = build_gate(summary, _cfg())
    assert gate["F5"]["passed"] is False
    assert any("v1 delta" in r for r in gate["F5"]["reasons"])


def test_clean_render_audit_flags_backdrop_and_baked_texture(tmp_path):
    from tools.phase9.clean_render_audit import audit_run

    clean = tmp_path / "clean"
    (clean / "scene").mkdir(parents=True)
    (clean / "scene" / "scene.xml").write_text(
        "<mujoco><asset></asset><worldbody/></mujoco>", encoding="utf-8")
    assert audit_run(clean)["passed"] is True

    dirty = tmp_path / "dirty"
    (dirty / "scene").mkdir(parents=True)
    (dirty / "scene" / "scene.xml").write_text(
        '<mujoco><asset><texture name="t" type="2d" file="baked.png"/></asset>'
        '<worldbody><body name="p8_backdrop__body"/></worldbody></mujoco>',
        encoding="utf-8")
    result = audit_run(dirty)
    assert result["geometry_clean"] is False
    assert result["texture_clean"] is False


def test_clean_render_audit_allows_declared_procedural_texture(tmp_path):
    # Phase 12 P3 upgrade: a file-based texture asset is no longer clean even
    # when declared procedural (texture-source assertion no_image_file_assets);
    # the old Phase 9 allowance is superseded by the three texture assertions.
    from tools.phase9.clean_render_audit import audit_run

    run = tmp_path / "procedural"
    (run / "scene").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(
        '<mujoco><asset><texture name="palette" type="2d" file="palette.png"/>'
        '</asset><worldbody/></mujoco>', encoding="utf-8")
    (run / "appearance_params.json").write_text(json.dumps(
        {"procedural_textures": ["palette.png"]}), encoding="utf-8")
    audit = audit_run(run)
    assert audit["texture_clean"] is False
    assert audit["texture_source_assertions"]["no_image_file_assets"] is False


def test_f7_self_judge_gpt6luna_does_not_pass_official_gate():
    from tools.phase9.final_gate import build_gate

    summary = {"F7": {"official_judge_completed": True,
                      "official_judge_equivalent_completed": False,
                      "dinov3_weight_consistency_verified": True,
                      "v1_community_check_recorded": True,
                      "clean_render_audit": {"geometry_clean": True,
                                             "texture_clean": True}}}
    gate = build_gate(summary, _cfg())
    assert gate["F7"]["passed"] is False
    assert any("Astra or equivalent" in r for r in gate["F7"]["reasons"])


def test_dinov3_pin_config_consistency():
    src = (ROOT / "src" / "p2s" / "metrics" / "similarity.py").read_text(encoding="utf-8")
    assert 'vit_base_patch16_dinov3.lvd1689m' in src
