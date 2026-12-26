"""Phase 15 P0: gate configuration, freeze manifest, 56-bucket audit and the
fingerprint fifth clean-render check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]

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


def _cfg():
    return yaml.safe_load((ROOT / "configs" / "gate_p15.yaml").read_text(encoding="utf-8"))


def _write_run(tmp_path: Path) -> Path:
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


# ---------------------------------------------------------------------------
# frozen gate configuration
# ---------------------------------------------------------------------------

def test_gate_config_frozen_thresholds_and_cp0_budget():
    cfg = _cfg()
    assert cfg["version"] == "phase15_gate_v1"
    assert cfg["protocol_version"] == "phase15_protocol_v1"
    assert cfg["plan_sha256"] == (
        "18043265a232c8c95837812b928d3f2b668cad56812ddede9a589d78c3f54a2b")
    assert cfg["baseline_source_commit"] == "ec265c0"
    f1 = cfg["F1"]["gates"]
    assert f1["obj_at_25"]["hard_min"] == 0.42
    assert f1["obj_at_25"]["soft_min"] == 0.50
    assert f1["wrong_assignment"]["hard_max_total"] == 20
    assert f1["wrong_assignment"]["exchange_bucket"]["hard_max"] == 10
    assert f1["wrong_assignment"]["center_bucket"]["hard_max"] == 10
    assert f1["closed_coverage_fixed_denominator_percent"]["hard_min"] == 60.0
    assert f1["pair_and_adjacency"]["pair_at_10cm"]["hard_min"] == 0.12
    assert f1["pair_and_adjacency"]["adjacency_pair_offset_median_m"]["hard_max"] == 0.08
    assert f1["pair_and_adjacency"]["adjacency_pair_offset_median_m"]["unit"] == "m"
    assert f1["anti_regression"]["ocd_cm_full"]["hard_max"] == 79.95
    assert f1["anti_regression"]["delivered_arm_dinov3"]["hard_min"] == pytest.approx(0.6584620916108925)
    assert f1["anti_regression"]["delivered_arm_dinov3"]["same_set_applicable"] is False
    assert f1["delivery_arm_guardrail"]["components"] == [
        "instance_fingerprint", "placement_refine_v2", "coverage_adjacency_v2"]
    assert f1["fingerprint_boundary"]["fifth_check_required"] is True
    assert f1["feasibility_bridge"]["obj_net_gain_needed_objects"] == 8
    f2 = cfg["F2"]
    assert f2["prereg"]["sweep_max_points"] == 12
    assert f2["prereg"]["per_point_gpu_minutes_max"] == 10.0
    assert f2["prereg"]["model_calls_max"] == 0
    assert f2["gates"]["material_delta_e_synth"]["hard_max"] == 20.0
    assert f2["gates"]["scene_dinov3"]["hard_min"] == 0.65
    assert f2["gates"]["delta_e_floor_m"] == 24.3
    f3 = cfg["F3"]
    assert f3["ycb_c5"]["hard_min"] == 5
    assert f3["material_delta_e"]["hard_max"] == 28.0
    assert f3["material_delta_e"]["all_scenes_swept"] == 5
    assert f3["full_pipeline_rerun"]["cache_only_rerun_forbidden"] is True
    assert f3["full_pipeline_rerun"]["budget_starts_at_receipts"] == 332
    assert cfg["F4"]["closeout_paper_tier_rule"] == (
        "F1(1) obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65")
    assert cfg["F2"]["prereg"]["per_point_metric"] == "wallclock_minutes"
    assert cfg["budget"]["table"]["total"]["typical"] == 562
    assert cfg["budget"]["table"]["total"]["worst_case_max"] == 1000
    assert cfg["baseline"]["wrong_assignment_total"] == 56
    assert cfg["baseline"]["scene_dinov3_delivered_arm"] == pytest.approx(0.6584620916)
    assert cfg["baseline"]["material_delta_e_synth"] == pytest.approx(24.3036510197)
    assert cfg["baseline"]["material_delta_e_real"] == pytest.approx(34.8503798331)
    # archive checklist is machine-readable item by item
    items = cfg["F4"]["archive_checklist"]
    assert len(items) >= 15
    for item in items:
        assert item.get("id")
        assert isinstance(item.get("check"), dict)


def test_freeze_manifest_has_nine_categories():
    manifest = json.loads(
        (ROOT / "docs" / "phase15" / "p0_freeze.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 9
    cats = set(manifest["frozen_categories"].values())
    assert cats == {"gate", "protocol", "final_gate", "collect_gate_inputs",
                    "verify_freeze", "audit", "unit_test", "plan_snapshot",
                    "instrument_hash"}
    assert manifest["plan_sha256"] == (
        "18043265a232c8c95837812b928d3f2b668cad56812ddede9a589d78c3f54a2b")
    from tools.phase15.verify_freeze import main as verify_main
    assert verify_main() == 0


# ---------------------------------------------------------------------------
# final gate logic
# ---------------------------------------------------------------------------

def _full_summary():
    return {
        "F1": {
            "obj_at_25_full": 0.43, "obj_at_25_same_set": 0.60,
            "wrong_assignment_total": 18, "wrong_assignment_exchange": 9,
            "wrong_assignment_center": 9,
            "wrong_assignment_breakdown_recorded": True,
            "wrong_assignment_breakdown_fields_ok": True,
            "wrong_assignment_migration_matrix_recorded": True,
            "closed_coverage_fixed_denominator_percent": 61.0,
            "pair_at_10cm_full": 0.13, "pair_at_10cm_same_set": 0.16,
            "adjacency_pair_offset_median_m": 0.07,
            "ocd_cm_full": 70.0, "ocd_cm_same_set": 72.0,
            "measurement_residual_share": 0.6,
            "delivered_arm_dinov3": 0.6590,
            "delivered_arm": "combo_p15",
            "delivery_arm_components": ["instance_fingerprint"],
            "delivery_arm_guardrail_passed": True,
            "rejected_mechanisms_disclosed": True,
            "fingerprint_fifth_check_passed": True,
            "clean_five_check_pass_scenes": 9,
            "fingerprint_boundary_assertions": {
                "fingerprint_features_absent_from_scene_xml": True,
                "fingerprint_features_absent_from_texture_assets": True,
                "fingerprint_features_absent_from_material_params": True,
                "no_fingerprint_hashes_in_render": True,
                "fifth_check_passed": True},
            "gt_unmatched_decomposition_recorded": True,
            "gt_unmatched_gt_objects_total": 90,
            "gt_unmatched_causes_covered": [
                "unplanned", "unmeasured", "unassigned", "wrong_assignment"],
            "gt_unmatched_migration_matrix_recorded": True,
            "bridge_table_recorded": True,
            "dual_column_recorded": True,
        },
        "F2": {
            "probe_completed": True, "sweep_points_total": 12,
            "per_point_gpu_minutes_max": 8.5, "model_calls": 0,
            "after_probe_further_tuning": False,
            "decision_tree_branch": "pass",
            "same_arm_rule_satisfied": True,
            "delivered_arm": "joint_probe_best",
            "scene_dinov3": 0.655, "material_delta_e_synth": 19.0,
            "lighting_boundary_all_scenes_passed": True,
            "lighting_scenes_passed": 9,
            "clean_render_audit": {
                "geometry_clean": True, "texture_clean": True,
                "five_check_passed": True, "pass_scenes": 9,
                "fingerprint_boundary_assertions": {
                    "fingerprint_features_absent_from_scene_xml": True,
                    "fingerprint_features_absent_from_texture_assets": True,
                    "fingerprint_features_absent_from_material_params": True,
                    "no_fingerprint_hashes_in_render": True,
                    "fifth_check_passed": True},
            },
            "rsi_parts_non_regression": {
                "parts_scenes_with_rsi": 9, "coverage_percent": 48.0},
        },
        "F3": {
            "ycb_c5_passed": 5, "ycb_c5_total": 5,
            "c5_collision_solver_repair_chain_rerun_recorded": True,
            "c5_attribution_to_frozen_baseline_recorded": True,
            "lighting_boundary_all_scenes_passed": True,
            "material_delta_e_real": 27.0,
            "per_scene_chroma_exposure_calibration_recorded": True,
            "material_calibration_scenes_swept": 5,
            "material_calibration_adoption_guardrail_recorded": True,
            "full_pipeline_rerun_recorded": True,
            "cache_only_rerun_used": False,
            "measurement_rerun_recorded": True,
            "plan_stability_jaccard": 0.95,
            "plan_stability_two_runs_recorded": True,
            "planning_duplicate_or_stacking_new": 0,
            "cold_start_rerun_recorded": True,
            "plan_cache_hit_rate": 1.0,
            "bare_llm_jaccard_disclosure_recorded": True,
            "bare_llm_jaccard_mean": 0.352,
            "entity_improvement_migration_recorded": True,
            "obb_trust_gate_matrix_recorded": True,
            "obb_trust_gate_unit_tests_passed": True,
            "obb_positive_examples": 15, "obb_negative_examples": 12,
            "obb_gate_log_coverage_fraction": 1.0,
            "hb_carried_reference_disclosed": True,
        },
        "F4": {
            "closeout_assessment_v5_recorded": True,
            "acceptance_report_recorded": True,
            "phase16_handoff_recorded": True,
            "final_d1_run1_run2_compare_ok": True,
            "frozen_files_hash_verified": True,
            "frozen_files_checked": 9,
            "consistency_checklist_recorded": True,
            "user_approval_before_merge": True,
            "merged_to_main": True,
            "archive_checklist_all_passed": True,
            "closeout_paper_tier": "achieved",
        },
    }


def _make_checklist_tree(tmp_path: Path) -> tuple[Path, Path]:
    """Fake repo/data roots satisfying every archive_checklist item."""
    repo = tmp_path / "repo"
    data = tmp_path / "data"
    (repo / "configs").mkdir(parents=True)
    (repo / "configs" / "gate_p15.yaml").write_text(
        (ROOT / "configs" / "gate_p15.yaml").read_text(encoding="utf-8"),
        encoding="utf-8")
    for rel in ("docs/phase15/acceptance_report.md",
                "docs/phase15/closeout_assessment.md",
                "docs/phase15/phase16_handoff.md",
                "docs/phase15/plan_conformance_checklist.md"):
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("三列终表；执行偏差与补正；Phase 8–14 封存判定不追溯改判；"
                     "负结果；Phase 16；继续；封存；24.3；第五；改写\n",
                     encoding="utf-8")
    anchors = _cfg()["F4"]["archive_checklist"][3]["check"]["values"]
    for rel in anchors:
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# anchor\n", encoding="utf-8")
    files = {
        "runs_p15/p5/same_set_columns.json": {"p15_terminal": {"ok": True}},
        "runs_p15/p0/assignment_bucket_audit.json": {
            "buckets": {"exchange_consumed": {"rows": [{"bucket": "exchange"}]}}},
        "runs_p15/p5/negative_results_index.json": {
            "all_linked_to_deviations_or_corrections": True, "entries": [1]},
        "runs_p15/p5/execution_deviations.json": {
            "entries": [1] * 12, "n_entries": 12},
        "runs_p15/p5/budget_receipts.json": {
            "total_receipts": 12, "entries": [1]},
        "runs_p15/p5/inheritance_matrix.json": {"rows": [1]},
        "runs_p15/p4/joint_probe_summary.json": {
            "clean_render_audit": {"five_check_passed": True, "pass_scenes": 9}},
        "regression_p15/final/comparison.json": {"ok": True},
        "runs_p15/p5/phase16_recommendations.json": {
            "continue": {"trigger": "repairable>=15",
                         "resource_estimate": "x",
                         "trigger_met_after_p15": False},
            "archive": {"trigger": "tier gap", "resource_estimate": "y",
                        "trigger_met_after_p15": True}},
        "runs_p15/p5/closeout_summary.json": {
            "fifth_ceiling_entry_consistent": True,
            "user_approval_before_merge": True, "merged_to_main": True},
    }
    for rel, payload in files.items():
        p = data / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload), encoding="utf-8")
    return repo, data


def test_empty_summary_fails_closed():
    from tools.phase15.final_gate import build_gate
    gate = build_gate({}, _cfg())
    for key in ("F1", "F2", "F3", "F4"):
        assert gate[key]["passed"] is False


def test_full_summary_passes_all_gates(tmp_path):
    from tools.phase15.final_gate import build_gate
    repo, data = _make_checklist_tree(tmp_path)
    gate = build_gate(_full_summary(), _cfg(), repo_root=repo, data_root=data)
    for key in ("F1", "F2", "F3", "F4"):
        assert gate[key]["passed"] is True, gate[key]["reasons"]


def test_f1_decision_uses_full_column_and_bucket_limits():
    from tools.phase15.final_gate import build_gate
    s = _full_summary()
    s["F1"]["obj_at_25_same_set"] = 0.70
    s["F1"]["obj_at_25_full"] = 0.40
    out = build_gate(s, _cfg())["F1"]
    assert out["passed"] is False
    assert any("obj_at_25" in r for r in out["reasons"])
    s = _full_summary()
    s["F1"]["wrong_assignment_total"] = 21
    assert build_gate(s, _cfg())["F1"]["passed"] is False
    s = _full_summary()
    s["F1"]["wrong_assignment_exchange"] = 11
    assert build_gate(s, _cfg())["F1"]["passed"] is False
    s = _full_summary()
    s["F1"]["wrong_assignment_center"] = 11
    assert build_gate(s, _cfg())["F1"]["passed"] is False
    s = _full_summary()
    s["F1"]["wrong_assignment_breakdown_recorded"] = False
    assert build_gate(s, _cfg())["F1"]["passed"] is False


def test_f1_guardrail_fifth_check_and_anti_regression_required():
    from tools.phase15.final_gate import build_gate
    s = _full_summary()
    s["F1"]["delivery_arm_guardrail_passed"] = False
    out = build_gate(s, _cfg())["F1"]
    assert out["passed"] is False
    assert any("guardrail" in r for r in out["reasons"])
    s = _full_summary()
    s["F1"]["fingerprint_fifth_check_passed"] = False
    assert build_gate(s, _cfg())["F1"]["passed"] is False
    s = _full_summary()
    s["F1"]["fingerprint_boundary_assertions"]["no_fingerprint_hashes_in_render"] = False
    assert build_gate(s, _cfg())["F1"]["passed"] is False
    s = _full_summary()
    s["F1"]["ocd_cm_full"] = 79.96
    assert build_gate(s, _cfg())["F1"]["passed"] is False
    s = _full_summary()
    s["F1"]["delivered_arm_dinov3"] = 0.6580
    assert build_gate(s, _cfg())["F1"]["passed"] is False
    s = _full_summary()
    s["F1"]["adjacency_pair_offset_median_m"] = 0.60
    assert build_gate(s, _cfg())["F1"]["passed"] is False


def test_f2_decision_tree_branches_and_caps():
    from tools.phase15.final_gate import build_gate
    # floor branch -> F2 unmet honest even with all documentation
    s = _full_summary()
    s["F2"]["decision_tree_branch"] = "floor_established"
    s["F2"]["delta_e_floor_finalized_m"] = 24.3
    s["F2"]["fifth_ceiling_solidified"] = True
    out = build_gate(s, _cfg())["F2"]
    assert out["passed"] is False
    assert any("floor" in r for r in out["reasons"])
    # caps
    s = _full_summary()
    s["F2"]["sweep_points_total"] = 13
    assert build_gate(s, _cfg())["F2"]["passed"] is False
    s = _full_summary()
    s["F2"]["per_point_gpu_minutes_max"] = 11.0
    assert build_gate(s, _cfg())["F2"]["passed"] is False
    s = _full_summary()
    s["F2"]["model_calls"] = 1
    assert build_gate(s, _cfg())["F2"]["passed"] is False
    s = _full_summary()
    s["F2"]["after_probe_further_tuning"] = True
    assert build_gate(s, _cfg())["F2"]["passed"] is False
    # pass branch requires all three constraints same-arm
    s = _full_summary()
    s["F2"]["material_delta_e_synth"] = 20.1
    assert build_gate(s, _cfg())["F2"]["passed"] is False
    s = _full_summary()
    s["F2"]["scene_dinov3"] = 0.64
    assert build_gate(s, _cfg())["F2"]["passed"] is False
    s = _full_summary()
    s["F2"]["clean_render_audit"]["fingerprint_boundary_assertions"][
        "fifth_check_passed"] = False
    assert build_gate(s, _cfg())["F2"]["passed"] is False


def test_f3_c5_full_pipeline_and_material_calibration_required():
    from tools.phase15.final_gate import build_gate
    s = _full_summary()
    s["F3"]["ycb_c5_passed"] = 4
    out = build_gate(s, _cfg())["F3"]
    assert out["passed"] is False
    assert any("C5" in r for r in out["reasons"])
    s = _full_summary()
    s["F3"]["material_delta_e_real"] = 28.1
    assert build_gate(s, _cfg())["F3"]["passed"] is False
    s = _full_summary()
    s["F3"]["per_scene_chroma_exposure_calibration_recorded"] = False
    assert build_gate(s, _cfg())["F3"]["passed"] is False
    s = _full_summary()
    s["F3"]["material_calibration_scenes_swept"] = 2
    assert build_gate(s, _cfg())["F3"]["passed"] is False
    s = _full_summary()
    s["F3"]["full_pipeline_rerun_recorded"] = False
    assert build_gate(s, _cfg())["F3"]["passed"] is False
    s = _full_summary()
    s["F3"]["cache_only_rerun_used"] = True
    out = build_gate(s, _cfg())["F3"]
    assert out["passed"] is False
    assert any("cache-only" in r for r in out["reasons"])
    s = _full_summary()
    s["F3"]["c5_collision_solver_repair_chain_rerun_recorded"] = False
    assert build_gate(s, _cfg())["F3"]["passed"] is False


def test_f4_archive_checklist_machine_readable_and_tier_consistency(tmp_path):
    from tools.phase15.final_gate import build_gate
    repo, data = _make_checklist_tree(tmp_path)
    cfg = _cfg()
    s = _full_summary()
    s["F4"]["merged_to_main"] = False
    assert build_gate(s, cfg, repo_root=repo, data_root=data)["F4"]["passed"] is False
    # tier inconsistency (second standard forbidden)
    s = _full_summary()
    s["F1"]["obj_at_25_full"] = 0.40
    out = build_gate(s, cfg, repo_root=repo, data_root=data)["F4"]
    assert out["passed"] is False
    assert any("tier" in r for r in out["reasons"])
    # missing archive artifact breaks the checklist
    (data / "runs_p15/p5/budget_receipts.json").unlink()
    s = _full_summary()
    out = build_gate(s, cfg, repo_root=repo, data_root=data)["F4"]
    assert out["passed"] is False
    assert any("budget_receipts" in r for r in out["reasons"])


def test_guardrail_dino_requires_candidate_measurement():
    from tools.phase15 import assignment_eval as ae
    base = dict(ae.BASELINE_METRICS)
    cand = {"full_obj_at_25": 0.34, "full_pair_at_10cm": 0.06,
            "closed_coverage_fixed_denominator_percent": 48.0,
            "full_ocd_cm": 79.0}
    assert ae._guardrail(cand, base)["passed"] is False
    cand_ok = dict(cand, delivered_arm_dinov3=base["delivered_arm_dinov3"])
    assert ae._guardrail(cand_ok, base)["passed"] is True
    cand_bad = dict(cand, delivered_arm_dinov3=base["delivered_arm_dinov3"] - 0.01)
    assert "delivered_arm_dinov3" in ae._guardrail(cand_bad, base)["failed_metrics"]


def test_collect_does_not_fabricate_missing_f1_fields(tmp_path):
    from tools.phase15.collect_gate_inputs import collect
    runs = tmp_path / "runs"
    (runs / "p0").mkdir(parents=True)
    (runs / "p0" / "assignment_bucket_audit.json").write_text(json.dumps({
        "wrong_assignment_total": 56,
        "buckets": {"exchange_consumed": {"count": 30},
                    "center_error": {"count": 26}}}))
    (runs / "p0" / "baseline.json").write_text(json.dumps({"obj_at_25_full": 0.33}))
    inputs = collect(runs)
    assert inputs["F1"] == {}


def test_archive_checklist_resolver_assertions(tmp_path):
    from tools.phase15.final_gate import resolve_check
    root = tmp_path
    (root / "a.txt").write_text("三列终表 ok", encoding="utf-8")
    (root / "b.json").write_text(json.dumps(
        {"x": {"y": True}, "n": 5, "s": "v", "l": [1]}), encoding="utf-8")
    (root / "c.bin").write_text("x", encoding="utf-8")
    cases = [
        ({"check": {"path": "a.txt", "assert": "contains", "value": "三列终表"}}, True),
        ({"check": {"path": "a.txt", "assert": "contains", "value": "missing"}}, False),
        ({"check": {"path": "b.json", "assert": "json_truthy", "value": "x.y"}}, True),
        ({"check": {"path": "b.json", "assert": "json_truthy", "value": "x.z"}}, False),
        ({"check": {"path": "b.json", "assert": "json_has_key", "value": "x.y"}}, True),
        ({"check": {"path": "b.json", "assert": "json_has_key", "value": "x.z"}}, False),
        ({"check": {"path": "b.json", "assert": "json_equals", "value": "s", "equals": "v"}}, True),
        ({"check": {"path": "b.json", "assert": "json_equals", "value": "s", "equals": "w"}}, False),
        ({"check": {"path": "b.json", "assert": "json_le", "value": "n", "limit": 5}}, True),
        ({"check": {"path": "b.json", "assert": "json_le", "value": "n", "limit": 4}}, False),
        ({"check": {"path": "b.json", "assert": "json_gte", "value": "n", "limit": 5}}, True),
        ({"check": {"assert": "all_files_exist", "values": ["a.txt", "c.bin"]}}, True),
        ({"check": {"assert": "all_files_exist", "values": ["a.txt", "nope"]}}, False),
        ({"check": {"path": "nope", "assert": "exists"}}, False),
    ]
    for item, expected in cases:
        ok, _ = resolve_check(item, repo_root=root, data_root=root)
        assert ok is expected, item


# ---------------------------------------------------------------------------
# 56-bucket audit helpers
# ---------------------------------------------------------------------------

def test_bucket_audit_tiers_and_counts_machine_readable():
    from tools.phase15.assignment_bucket_audit import (
        _repairable_tier, build_bucket_audit)
    assert _repairable_tier(0.49) == "repairable"
    assert _repairable_tier(0.5) == "boundary"
    assert _repairable_tier(0.6) == "boundary"
    assert _repairable_tier(0.61) == "hard"
    payload = build_bucket_audit()
    assert payload["wrong_assignment_total"] == 56
    ex = payload["buckets"]["exchange_consumed"]
    ce = payload["buckets"]["center_error"]
    assert ex["count"] == 30 and ce["count"] == 26
    assert len(ex["rows"]) == 30 and len(ce["rows"]) == 26
    for row in ex["rows"]:
        for key in ex["schema_fields"]:
            assert key in row
        assert row["evidence"]["p14_migration_matrix"]
        assert row["migration_link"]["migration_matrix_file"]
    for row in ce["rows"]:
        for key in ce["schema_fields"]:
            assert key in row
        assert row["repairable_subset"] is (row["center_error_m"] < 0.5)
        assert row["evidence"]["scene_xml"]
    dist = ce["center_error_distribution_m"]
    assert dist["n"] == 26
    assert 1.0 < dist["median"] < 1.25


# ---------------------------------------------------------------------------
# clean render audit fifth check (fingerprint boundary)
# ---------------------------------------------------------------------------

def test_clean_audit_fifth_check_passes_clean_run(tmp_path):
    from tools.phase15.clean_render_audit import audit_run
    run = _write_run(tmp_path)
    audit = audit_run(run)
    assert audit["five_check_passed"] is True
    assert audit["passed"] is True
    fp = audit["fingerprint_boundary_assertions"]
    assert fp == {
        "fingerprint_features_absent_from_scene_xml": True,
        "fingerprint_features_absent_from_texture_assets": True,
        "fingerprint_features_absent_from_material_params": True,
        "no_fingerprint_hashes_in_render": True,
        "fifth_check_passed": True}


def test_clean_audit_fifth_check_rejects_fingerprint_leak_into_render(tmp_path):
    from tools.phase15.clean_render_audit import audit_run
    # fingerprint feature vector wrongly written into appearance parameters
    run = _write_run(tmp_path / "params")
    params = json.loads((run / "appearance_params.json").read_text())
    params["materials"]["o1__v_body"]["instance_fingerprint"] = {
        "color_histogram": [0.1] * 8, "texture_stats": [0.2, 0.3]}
    (run / "appearance_params.json").write_text(json.dumps(params))
    audit = audit_run(run)
    assert audit["five_check_passed"] is False
    assert audit["passed"] is False
    assert audit["fingerprint_boundary_assertions"][
        "fingerprint_features_absent_from_material_params"] is False
    assert audit["texture_source_assertions"]["four_check_passed"] is True

    # fingerprint hash leaked into scene.xml (render asset)
    run2 = _write_run(tmp_path / "xml")
    xml = run2 / "scene" / "scene.xml"
    xml.write_text(xml.read_text().replace(
        "<asset>", '<asset><texture name="fp_color_hist" type="2d" builtin="flat" '
                   'rgb1=".5 .5 .5" rgb2=".5 .5 .5" width="4" height="4"/>'),
        encoding="utf-8")
    audit2 = audit_run(run2)
    assert audit2["five_check_passed"] is False
    assert audit2["fingerprint_boundary_assertions"][
        "fingerprint_features_absent_from_scene_xml"] is False
    assert audit2["fingerprint_boundary_assertions"][
        "fingerprint_features_absent_from_texture_assets"] is False

    # fingerprint report in an allowed diagnostic location does not fail
    run3 = _write_run(tmp_path / "diag")
    (run3 / "scene" / "instance_fingerprint_report.json").write_text(
        json.dumps({"fingerprint": [0.1, 0.2, 0.3]}), encoding="utf-8")
    audit3 = audit_run(run3)
    assert audit3["five_check_passed"] is True


def test_fifth_check_fails_when_appearance_params_missing_or_broken(tmp_path):
    from tools.phase15.clean_render_audit import audit_run
    run = _write_run(tmp_path / "a")
    (run / "appearance_params.json").unlink()
    audit = audit_run(run)
    assert audit["five_check_passed"] is False
    assert audit["fingerprint_boundary_assertions"][
        "fingerprint_features_absent_from_material_params"] is False
    run2 = _write_run(tmp_path / "b")
    (run2 / "appearance_params.json").write_text("{not json", encoding="utf-8")
    audit2 = audit_run(run2)
    assert audit2["five_check_passed"] is False
