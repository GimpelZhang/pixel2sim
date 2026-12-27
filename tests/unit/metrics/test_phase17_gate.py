"""Phase 17 P0: gate configuration, freeze manifest and mechanism-gate logic."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p17.yaml").read_text(
        encoding="utf-8"))


# ---------------------------------------------------------------------------
# frozen gate configuration
# ---------------------------------------------------------------------------

def test_gate_config_frozen_thresholds_and_prereg():
    cfg = _cfg()
    assert cfg["version"] == "phase17_gate_v1"
    assert cfg["protocol_version"] == "phase17_protocol_v1"
    assert cfg["plan_sha256"] == (
        "16bbd12645cdad20848b462c49d19aea07249bf616dfc5995de81b756b56f56e")
    assert cfg["baseline_source_commit"] == "17cf7de"
    assert cfg["baseline"]["obj_at_25_full"] == pytest.approx(0.34444444444444444)
    assert cfg["baseline"]["pair_at_10cm_full"] == pytest.approx(0.05759123805100816)
    assert cfg["baseline"]["ocd_cm_full"] == pytest.approx(79.29250922750487)
    assert cfg["baseline"]["closed_coverage_fixed_denominator_percent"] == pytest.approx(
        47.912415341920315)
    assert cfg["baseline"]["delivered_arm_dinov3"] == pytest.approx(0.6584620916108925)
    assert cfg["baseline"]["delivered_arm_dinov3_measured"] == pytest.approx(
        0.661369156758015)
    assert cfg["baseline"]["wrong_assignment_total"] == 55
    assert cfg["baseline"]["wrong_assignment_exchange"] == 29
    assert cfg["baseline"]["wrong_assignment_center"] == 26
    assert cfg["baseline"]["material_delta_e_real"] == pytest.approx(37.62726844777205)
    assert cfg["baseline"]["ycb_c5_passed"] == 4
    assert cfg["guardrail"]["off_arm_fresh_retest_required"] is True
    assert cfg["guardrail"]["off_arm_reproduction_tolerance"] == 1.0e-3
    assert cfg["guardrail"]["off_arm_reproduction_dinov3_baseline"] == pytest.approx(
        0.661369156758015)
    assert cfg["guardrail"]["absolute_floor_dinov3"] == pytest.approx(
        0.6584620916108925)
    tsb = cfg["guardrail"]["two_state_baseline"]
    assert tsb["delivered_arm_dinov3"] == pytest.approx(0.661369156758015)
    assert tsb["obj_at_25_full"] == pytest.approx(0.34444444444444444)
    assert tsb["pair_at_10cm_full"] == pytest.approx(0.05759123805100816)
    assert tsb["closed_coverage_fixed_denominator_percent"] == pytest.approx(
        47.912415341920315)
    assert tsb["ocd_cm_full"] == pytest.approx(79.29250922750487)
    assert cfg["guardrail"]["five_metrics"] == [
        "obj_at_25_full", "pair_at_10cm_full",
        "closed_coverage_fixed_denominator_percent", "ocd_cm_full",
        "delivered_arm_dinov3"]
    # P1
    assert cfg["F1"]["prereg"]["exchange_bucket_delta_range"] == [-10, -3]
    assert cfg["F1"]["prereg"]["obj_gain_range"] == [0.02, 0.08]
    assert cfg["F1"]["prereg"]["untrusted_measurement_loss_fraction"] == 0.40
    assert cfg["F1"]["gates"]["honest_reporting"]["required_delta_fields"] == [
        "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
        "measurement_residual_share",
        "closed_coverage_fixed_denominator_percent",
        "delivered_arm_dinov3"]
    # P2a (pose bounds) vs P2b (separate mechanism)
    assert cfg["F2a"]["prereg"]["pose_translation_bound_m"] == 0.2
    assert cfg["F2a"]["prereg"]["pose_rotation_bound_deg"] == 20.0
    assert cfg["F2a"]["prereg"]["max_rounds"] == 3
    assert cfg["F2a"]["prereg"]["ocd_math_upper_bound_cm"] == -20.0
    assert cfg["F2a"]["prereg"]["center_bucket_delta_range"] == [-5, -2]
    assert cfg["F2a"]["prereg"]["ocd_cm_delta_range"] == [-18, -5]
    assert cfg["F2b"]["prereg"]["candidates_observed_masks_only"] is True
    assert cfg["F2b"]["prereg"]["anti_trust_drop"]["no_delete_instances"] is True
    assert cfg["F2b"]["prereg"]["anti_trust_drop"]["no_duplicate_instances"] is True
    assert cfg["F2b"]["prereg"]["anti_trust_drop"]["no_merge_distinct_identities"] is True
    assert cfg["F2b"]["prereg"]["exchange_plus_center_bucket_delta_range"] == [-15, -5]
    assert cfg["F2b"]["prereg"]["obj_gain_range"] == [0.04, 0.12]
    # P3b
    p3 = cfg["F3"]["prereg"]
    assert p3["parity"]["bbox_delta_m_max"] == 0.005
    assert p3["parity"]["silhouette_iou_min"] == 0.97
    assert p3["parity"]["pass_rate_min"] == 0.60
    assert p3["geometry_richness"]["gt_missing_list_forbidden"] is True
    assert p3["geometry_richness"]["per_object_budget_receipts_max"] == 15
    assert p3["geometry_richness"]["target_objects_range"] == [12, 25]
    assert p3["anti_inflation"]["geometry_richness_no_hidden_shell"] is True
    assert p3["coverage_pp_range"] == [10, 25]
    assert p3["dinov3_gain_range"] == [0.05, 0.10]
    # F4
    assert cfg["F4"]["closeout_paper_tier_rule"] == (
        "F1(1) obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65")
    assert cfg["F4"]["real_domain_non_regression"]["ycb_c5_hard_min"] == 4
    assert cfg["F4"]["real_domain_non_regression"][
        "material_delta_e_real_hard_max"] == 37.63
    assert cfg["F4"]["freeze_required"]["file_level_count"] == 9
    items = cfg["F4"]["archive_checklist"]
    assert len(items) == 25
    ids = {item["id"] for item in items}
    assert {"mechanism_results_final_table", "bridge_table_prereg",
            "identity_audit_root_cause", "off_arm_repro_check",
            "identity_binding_gt_free", "global_opt_gt_free",
            "p3b_gt_free_selection", "p3b_geometry_anti_inflation",
            "untrusted_binding_wiring", "guardrail_adoption_log",
            "neutral_not_adopted_list", "negative_results_index",
            "tier_rule_formula_frozen", "five_ceiling_lineage",
            "ceiling3_rewrite_obligation_judged", "budget_receipts",
            "migration_matrix_updated", "consistency_checklist_recorded",
            "clean_sixth_check", "p16_rejected_not_reopened",
            "d1_final_compare_ok", "freeze_verify_ok",
            "phase18_dual_recommendation", "user_approval_and_merge",
            "arm_build_symlink_guard"} <= ids
    assert cfg["budget"]["table"]["total"]["typical_typical_no_rerun"] == 250
    assert cfg["budget"]["table"]["total"]["typical_with_rerun"] == 590
    assert cfg["budget"]["table"]["total"]["worst_case_max"] == 1000
    assert cfg["discipline"]["pose_mechanism_split"][
        "constante_trust_interval_not_pose_bound"] is True


def test_freeze_manifest_has_nine_categories():
    manifest = json.loads(
        (ROOT / "docs" / "phase17" / "p0_freeze.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 9
    cats = set(manifest["frozen_categories"].values())
    assert cats == {"gate", "protocol", "final_gate", "collect_gate_inputs",
                    "verify_freeze", "audit", "unit_test", "plan_snapshot",
                    "instrument_hash"}
    assert manifest["plan_sha256"] == (
        "16bbd12645cdad20848b462c49d19aea07249bf616dfc5995de81b756b56f56e")
    attached = manifest.get("attached_files") or {}
    assert "docs/phase17/bridge_table.md" in attached
    assert "docs/phase17/specs.md" in attached
    from tools.phase17.verify_freeze import main as verify_main
    assert verify_main() == 0


# ---------------------------------------------------------------------------
# final gate logic
# ---------------------------------------------------------------------------

BASE_METRICS = {
    "obj_at_25_full": 0.34444444444444444,
    "pair_at_10cm_full": 0.05759123805100816,
    "ocd_cm_full": 79.29250922750487,
    "closed_coverage_fixed_denominator_percent": 47.912415341920315,
    "delivered_arm_dinov3": 0.661369156758015,
    "measurement_residual_share": 0.8192703268828632,
}


def _entry(flags, on_metrics=None, adopted=True, bound=0.08):
    from tools.phase17.mechanism_summary import build_mechanism_entry
    offer = {"metrics": dict(BASE_METRICS), "rows": [1] * 9}
    on = {"metrics": dict(on_metrics or BASE_METRICS), "rows": [1] * 9}
    return build_mechanism_entry(flags=flags, off_eval=offer, on_eval=on,
                                 on_model_calls=0,
                                 upper_bound_obj_gain=bound)


def test_gate_mechanism_pass_and_guardrail_fail(tmp_path):
    from tools.phase17.final_gate import build_gate
    cfg = _cfg()
    flags = {f: True for f in
             cfg["F1"]["gates"]["implementation"]["flags"]}
    good = _entry(flags)
    summary = {"F1": good}
    gate = build_gate(summary, cfg, data_root=tmp_path)
    # audit missing under tmp data_root -> fail closed
    assert gate["F1"]["passed"] is False
    assert any("P0 audit missing" in r for r in gate["F1"]["reasons"])
    # real data root: audit passes go -> pass
    gate_real = build_gate(summary, cfg)
    assert gate_real["F1"]["passed"] is True
    # guardrail degradation
    degraded = dict(BASE_METRICS)
    degraded["obj_at_25_full"] = 0.30
    bad = _entry(flags, degraded, adopted=False)
    gate_bad = build_gate({"F1": bad}, cfg)
    assert gate_bad["F1"]["passed"] is False
    assert any("guardrail" in r for r in gate_bad["F1"]["reasons"])


def test_gate_f2a_go_no_go_negative(tmp_path):
    from tools.phase17.final_gate import build_gate
    cfg = _cfg()
    audit_dir = tmp_path / "runs_p17" / "p0"
    audit_dir.mkdir(parents=True)
    (audit_dir / "identity_binding_audit.json").write_text(json.dumps(
        {"go_no_go": {"p1_identity_binding": {"go": True},
                      "p2a_local_pose": {"go": False}},
         "rates": {"binding_error_rate": 0.8, "placement_error_rate": 0.01}}),
        encoding="utf-8")
    flags = {f: True for f in
             cfg["F2a"]["gates"]["implementation"]["flags"]}
    on = dict(BASE_METRICS)
    on["ocd_cm_full"] = 70.0
    entry = _entry(flags, on, bound=0.05)
    gate = build_gate({"F2a": entry}, cfg, data_root=tmp_path)
    assert gate["F2a"]["passed"] is False
    assert any("go/no-go negative" in r for r in gate["F2a"]["reasons"])


def test_gate_f3_anti_inflation_and_parity():
    from tools.phase17.final_gate import build_gate
    cfg = _cfg()
    flags = {f: True for f in
             cfg["F3"]["gates"]["implementation"]["flags"]}
    on = dict(BASE_METRICS)
    on["closed_coverage_fixed_denominator_percent"] = 60.0
    on["delivered_arm_dinov3"] = 0.70
    entry = _entry(flags, on, bound=0.03)
    entry["anti_inflation_passed"] = True
    entry["selection_gt_free_verified"] = True
    entry["parity_pass_rate"] = 0.85
    entry["max_receipts_per_object"] = 10
    gate = build_gate({"F3": entry}, cfg)
    assert gate["F3"]["passed"] is True
    entry_bad = dict(entry)
    entry_bad["anti_inflation_passed"] = False
    gate_bad = build_gate({"F3": entry_bad}, cfg)
    assert gate_bad["F3"]["passed"] is False
    entry_parity = dict(entry)
    entry_parity["parity_pass_rate"] = 0.5
    gate_parity = build_gate({"F3": entry_parity}, cfg)
    assert gate_parity["F3"]["passed"] is False


def test_gate_archive_checklist_count():
    from tools.phase17.final_gate import evaluate_archive_checklist
    cfg = _cfg()
    result = evaluate_archive_checklist(cfg)
    assert result["n_items"] == 25
    assert len(result["items"]) == 25
