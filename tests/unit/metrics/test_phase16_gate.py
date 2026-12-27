"""Phase 16 P0: gate configuration, freeze manifest and mechanism-gate logic."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p16.yaml").read_text(
        encoding="utf-8"))


# ---------------------------------------------------------------------------
# frozen gate configuration
# ---------------------------------------------------------------------------

def test_gate_config_frozen_thresholds_and_prereg():
    cfg = _cfg()
    assert cfg["version"] == "phase16_gate_v1"
    assert cfg["protocol_version"] == "phase16_protocol_v1"
    assert cfg["plan_sha256"] == (
        "6bf5583e9bd9338927fde9b9b3c0cc1269f8bf853dc40e421e7ae4e3fabfb5a1")
    assert cfg["baseline_source_commit"] == "0f17c34"
    assert cfg["baseline"]["obj_at_25_full"] == pytest.approx(0.34444444444444444)
    assert cfg["baseline"]["pair_at_10cm_full"] == pytest.approx(0.05759123805100816)
    assert cfg["baseline"]["ocd_cm_full"] == pytest.approx(79.29250922750487)
    assert cfg["baseline"]["closed_coverage_fixed_denominator_percent"] == pytest.approx(
        47.912415341920315)
    assert cfg["baseline"]["delivered_arm_dinov3"] == pytest.approx(0.6584620916108925)
    assert cfg["baseline"]["material_delta_e_real"] == pytest.approx(37.62726844777205)
    assert cfg["baseline"]["ycb_c5_passed"] == 4
    assert cfg["guardrail"]["off_arm_fresh_retest_required"] is True
    assert cfg["guardrail"]["off_arm_reproduction_tolerance"] == 1.0e-3
    assert cfg["guardrail"]["off_arm_reproduction_dinov3_baseline"] == pytest.approx(
        0.6584620916108925)
    assert cfg["guardrail"]["absolute_floor_dinov3"] == pytest.approx(
        0.6584620916108925)
    assert cfg["guardrail"]["two_state_baseline"]["delivered_arm_dinov3"] == pytest.approx(
        0.661369156758015)
    assert cfg["guardrail"]["two_state_baseline"]["obj_at_25_full"] == pytest.approx(
        0.34444444444444444)
    assert cfg["guardrail"]["five_metrics"] == [
        "obj_at_25_full", "pair_at_10cm_full",
        "closed_coverage_fixed_denominator_percent", "ocd_cm_full",
        "delivered_arm_dinov3"]
    assert cfg["F1"]["prereg"]["camera_rotation_deg_max"] == 2.0
    assert cfg["F1"]["prereg"]["camera_translation_m_per_axis_max"] == 0.03
    assert cfg["F1"]["prereg"]["upper_bound_obj_gain"] == 0.0444
    assert cfg["F1"]["prereg"]["camera_corrections_pass_parsimony"] is True
    assert cfg["F2"]["prereg"]["upper_bound_obj_gain"] == 0.022
    assert cfg["F2"]["prereg"]["widening"]["end_band_fraction"] == 0.02
    assert cfg["F2"]["prereg"]["widening"]["max_rounds"] == 3
    assert cfg["F2"]["prereg"]["widening"]["never_cross_zero"] is True
    hinge = cfg["F2"]["prereg"]["hinge_admission"]
    assert hinge["hinge_weight"] == 1.0
    assert hinge["weights_frozen_at_p0"] is True
    assert hinge["clauses"]["mean_iou_gain"]["threshold"] == 0.002
    assert hinge["clauses"]["worst_view_drop"]["threshold"] == 0.02
    assert hinge["clauses"]["any_view_drop"]["threshold"] == 0.05
    assert hinge["clauses"]["edge_growth_ratio"]["threshold"] == 2.0
    assert cfg["F3"]["prereg"]["upper_bound_obj_gain"] == 0.022
    assert cfg["F3"]["prereg"]["shape_discovery_critic"]["calls_total_max"] == 45
    assert cfg["F3"]["prereg"]["shape_discovery_critic"]["new_object_author_model"] == (
        "mimo-v2.6-pro")
    assert cfg["F3"]["prereg"]["shape_discovery_critic"][
        "fallback_only_on_failure_or_budget_fuse"] is True
    assert cfg["F3"]["prereg"]["camera_check"]["untrusted_excluded_from"] == [
        "copy_fit", "frame_check"]
    assert cfg["F3"]["prereg"]["escapes"]["depth_agreement_m"] == 0.10
    assert cfg["F3"]["prereg"]["escapes"]["issue_ledger_owner"] == "room"
    assert cfg["F3"]["prereg"]["measure_modes"]["enum"] == [
        "object", "horizontal_top", "repeated_kind"]
    assert cfg["F3"]["prereg"]["measure_modes"]["legacy_perceived_alias"] == "object"
    assert cfg["F4"]["closeout_paper_tier_rule"] == (
        "F1(1) obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65")
    assert cfg["F4"]["real_domain_non_regression"]["ycb_c5_hard_min"] == 4
    assert cfg["F4"]["real_domain_non_regression"][
        "material_delta_e_real_hard_max"] == 37.63
    assert cfg["budget"]["table"]["total"]["typical"] == 485
    assert cfg["budget"]["table"]["total"]["worst_case_max"] == 1000
    items = cfg["F4"]["archive_checklist"]
    assert len(items) == 20
    ids = {item["id"] for item in items}
    assert {"off_arm_repro_check", "hinge_weight_table_frozen",
            "camera_correction_eval_rules", "critic_gt_free_verified",
            "untrusted_view_wiring", "guardrail_adoption_log"} <= ids
    for item in items:
        assert item.get("id")
        assert isinstance(item.get("check"), dict)


def test_freeze_manifest_has_nine_categories():
    manifest = json.loads(
        (ROOT / "docs" / "phase16" / "p0_freeze.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 9
    cats = set(manifest["frozen_categories"].values())
    assert cats == {"gate", "protocol", "final_gate", "collect_gate_inputs",
                    "verify_freeze", "audit", "unit_test", "plan_snapshot",
                    "instrument_hash"}
    assert manifest["plan_sha256"] == (
        "6bf5583e9bd9338927fde9b9b3c0cc1269f8bf853dc40e421e7ae4e3fabfb5a1")
    attached = manifest.get("attached_files") or {}
    assert "docs/phase16/bridge_table.md" in attached
    assert "docs/phase16/specs.md" in attached
    from tools.phase16.verify_freeze import main as verify_main
    assert verify_main() == 0


# ---------------------------------------------------------------------------
# final gate logic
# ---------------------------------------------------------------------------

BASE_METRICS = {
    "obj_at_25_full": 0.34444444444444444,
    "pair_at_10cm_full": 0.05759123805100816,
    "closed_coverage_fixed_denominator_percent": 47.912415341920315,
    "ocd_cm_full": 79.29250922750487,
    "delivered_arm_dinov3": 0.661369156758015,
}


def _mechanism_summary(task_flags, *, on_metrics=None, calls=0,
                       bound=0.0444, off_metrics=None):
    on = dict(BASE_METRICS)
    if on_metrics:
        on.update(on_metrics)
    off = dict(BASE_METRICS)
    if off_metrics:
        off.update(off_metrics)
    out = {
        "adopted": True,
        "two_state_table_recorded": True,
        "upper_bound_obj_gain_preregistered": bound,
        "upper_bound_statement_recorded": True,
        "deltas_vs_baseline": {k: 0.0 for k in (
            "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
            "measurement_residual_share",
            "closed_coverage_fixed_denominator_percent")},
        "two_state_arms": {
            "off": {"metrics": off, "model_calls": 0, "scenes_evaluated": 9},
            "on": {"metrics": on, "model_calls": calls, "scenes_evaluated": 9},
        },
    }
    out.update({flag: True for flag in task_flags})
    return out


F1_FLAGS = ["per_frame_camera_correction",
            "joint_twin_search_cameras_constants_pose",
            "camera_correction_bounds_preregistered"]
F2_FLAGS = ["per_repair_round_harness_refit",
            "fitted_facts_override_next_build", "search_range_widening",
            "admission_hinge_in_cem_objective"]
F3_FLAGS = ["shape_discovery_critic", "escapes_check",
            "camera_check_untrusted_exclusion", "horizontal_top_measurement",
            "repeated_kind_inventory"]


def _full_summary(tmp_path: Path):
    f1 = _mechanism_summary(F1_FLAGS, bound=0.0444,
                            on_metrics={"obj_at_25_full": 0.35})
    f2 = _mechanism_summary(F2_FLAGS, bound=0.022)
    p3 = _mechanism_summary(
        ["shape_discovery_critic", "escapes_check",
         "camera_check_untrusted_exclusion"], calls=45, bound=0.022)
    p4 = _mechanism_summary(
        ["horizontal_top_measurement", "repeated_kind_inventory"], bound=0.022)
    f3 = _mechanism_summary(F3_FLAGS, calls=45, bound=0.022)
    f3.update({
        "shape_discovery_critic": True, "escapes_check": True,
        "camera_check_untrusted_exclusion": True,
        "horizontal_top_measurement": True, "repeated_kind_inventory": True,
        "mechanisms": {"p3_issue_discovery": p3,
                       "p4_measurement_modes": p4},
    })
    return {"F1": f1, "F2": f2, "F3": f3, "F4": {
        "archive_checklist_all_passed": True, "frozen_files_checked": 9}}


def test_gate_pass_branch(tmp_path: Path):
    from tools.phase16.final_gate import evaluate_f1, evaluate_f2, evaluate_f3
    summary = _full_summary(tmp_path)
    cfg = _cfg()
    for key, fn in (("F1", evaluate_f1), ("F2", evaluate_f2),
                    ("F3", evaluate_f3)):
        res = fn(summary[key], cfg)
        assert res["passed"] is True, (key, res["reasons"])
        assert res["values"]["guardrail"]["passed"] is True


def test_gate_guardrail_degradation_fails_closed():
    from tools.phase16.final_gate import evaluate_f1, evaluate_f2, evaluate_f3
    cfg = _cfg()
    summary = _full_summary(Path("/tmp"))
    # OCD worse than baseline -> rollback -> unmet honest
    bad = _mechanism_summary(F1_FLAGS, bound=0.0444,
                             on_metrics={"ocd_cm_full": 80.1})
    bad["adopted"] = False
    bad["realized_not_adopted_disclosed"] = True
    res = evaluate_f1(bad, cfg)
    assert res["passed"] is False
    assert any("guardrail" in r for r in res["reasons"])
    assert any("not adopted" in r for r in res["reasons"])
    # missing ON arm metric fails closed
    bad2 = _mechanism_summary(F2_FLAGS, bound=0.022)
    bad2["two_state_arms"]["on"]["metrics"].pop("delivered_arm_dinov3")
    res2 = evaluate_f2(bad2, cfg)
    assert res2["passed"] is False
    # F3 model-call cap exceeded
    bad3 = _full_summary(Path("/tmp"))
    bad3["F3"]["two_state_arms"]["on"]["model_calls"] = 46
    res3 = evaluate_f3(bad3["F3"], cfg)
    assert res3["passed"] is False
    assert any("cap 45" in r for r in res3["reasons"])


def test_gate_on_arm_dino_between_floor_and_two_state_baseline_fails():
    from tools.phase16.final_gate import evaluate_f1
    cfg = _cfg()
    m = _mechanism_summary(F1_FLAGS, bound=0.0444,
                           on_metrics={"delivered_arm_dinov3": 0.6590})
    res = evaluate_f1(m, cfg)
    assert res["passed"] is False
    assert any("guardrail" in r for r in res["reasons"])
    # below absolute floor also fails even if geometry is fine
    m2 = _mechanism_summary(F1_FLAGS, bound=0.0444,
                            on_metrics={"delivered_arm_dinov3": 0.65})
    res2 = evaluate_f1(m2, cfg)
    assert any("absolute DINOv3 floor" in r for r in res2["reasons"])


def test_gate_requires_implementation_and_upper_bound():
    from tools.phase16.final_gate import evaluate_f1, evaluate_f2
    cfg = _cfg()
    m = _mechanism_summary(F1_FLAGS, bound=0.0444)
    m.pop("joint_twin_search_cameras_constants_pose")
    res = evaluate_f1(m, cfg)
    assert res["passed"] is False
    assert any("implementation flag" in r for r in res["reasons"])
    m2 = _mechanism_summary(F2_FLAGS, bound=0.022)
    m2["upper_bound_obj_gain_preregistered"] = 0.5
    res2 = evaluate_f2(m2, cfg)
    assert res2["passed"] is False
    assert any("upper bound" in r for r in res2["reasons"])


def test_gate_f4_real_domain_and_checklist(tmp_path: Path):
    from tools.phase16.final_gate import evaluate_f4
    cfg = _cfg()
    m = {
        "final_d1_run1_run2_compare_ok": True,
        "frozen_files_checked": 9,
        "closeout_paper_tier": "not_achieved",
        "delivery_arm_guardrail_passed": True,
        "delivered_arm": "p16_combination",
        "rejected_mechanisms_disclosed": True,
        "real_domain_non_regression": {
            "ycb_c5_passed": 4, "lighting_boundary_all_scenes_passed": True,
            "material_delta_e_real": 37.62726844777205},
        "closeout_v6_records": {
            "tier_formula_and_verdict": True,
            "five_ceiling_lineage": True,
            "mechanism_fill_in_results": True,
            "phase17_dual_recommendations_with_trigger_and_resources": True},
        "merge_required": False,
    }
    res = evaluate_f4(m, cfg, repo_root=tmp_path)
    # fails on archive checklist in tmp repo -> fail closed
    assert res["passed"] is False
    assert any("archive_checklist" in r for r in res["reasons"])
    # real-domain C5 regression fails
    m2 = dict(m)
    m2["real_domain_non_regression"] = {
        "ycb_c5_passed": 3, "lighting_boundary_all_scenes_passed": True,
        "material_delta_e_real": 37.62726844777205}
    res2 = evaluate_f4(m2, cfg, repo_root=tmp_path)
    assert any("real-domain C5" in r for r in res2["reasons"])
    # delta-E worse than 37.63 fails
    m3 = dict(m)
    m3["real_domain_non_regression"] = {
        "ycb_c5_passed": 4, "lighting_boundary_all_scenes_passed": True,
        "material_delta_e_real": 38.0}
    res3 = evaluate_f4(m3, cfg, repo_root=tmp_path)
    assert any("material delta E" in r for r in res3["reasons"])
