#!/usr/bin/env python3
"""Phase 17 P0: freeze the Phase 16 terminal baseline and P0 artifacts.

Writes ``/mnt/E/pixel2sim/runs_p17/p0``:

* ``matched_set_frozen.json`` — Phase 12..16 same-set comparison column
  (57 objects / 58 pairs), reused verbatim with hash checks;
* ``gt_composites_frozen.json`` — GT composite-entity coverage demand,
  reused verbatim (payload sha256 ``95a845db...``; 2041.21 m^2);
* ``instrument_hash.json`` — frozen instrument implementation hash, required
  to remain ``5d4983dc...`` (zero switch; semantic_v2 evaluator frozen);
* ``baseline.json`` — Phase 16 terminal values (commit ``17cf7de``);
* ``gt_unmatched_audit_baseline.json`` — 90-object GT unmatched decomposition
  of the Phase 16 terminal arm (``runs_p16/base_arm``);
* ``bridge_table.json`` / ``specs.json`` — pre-registered P0 bridge table and
  spec appendix (machine-readable; attached to ``docs/phase17/p0_freeze.json``);
* ``p0_baseline.json`` — summary index.

    tools/run.sh python tools/phase17/p0_baseline.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_P16 = Path("/mnt/E/pixel2sim/runs_p16")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p17/p0")
BASE_ARM = Path("/mnt/E/pixel2sim/runs_p16/base_arm")
P12_MATCHED_FILE_SHA256 = "1db3d2a70c0d74e355d9252657db8a2079a3e9e2c9f702ac45160d1b39df5c41"
P12_OBJECTS_SHA256 = "b7041019d60161670e98d33c0d9ce0eb88106fad4a8b5dbadbc94fb7827b99ff"
P12_PAIRS_SHA256 = "88494ff4452871a1afc08d47b1e0bb9f9281ea0f6930cdccc280c6f3561886e5"
GT_COMPOSITES_PAYLOAD_SHA256 = "95a845dbae27427478fd2c2d140293616e96cc465a3ae9caa8f91aa8e558fa72"
INSTRUMENT_COMBINED_SHA256 = "5d4983dc8a8cc1971c2346caef8e8924cc4ec72290fa8050b5ec5b572d26d181"
BASELINE_SOURCE_COMMIT = "17cf7de"

MECHANISMS = [
    {
        "mechanism": "p1_identity_binding",
        "task": "P1",
        "acceptance": "F1",
        "paper_clause": "§3.1 / A.2.1",
        "paper_requirement": (
            "Each object is segmented in every view, lifted to 3D using "
            "depth and carved using free space visible in other views; "
            "identity binding across views precedes 3D lifting/carving."),
        "current_state_evidence": (
            "measurement/association.py picks a reference view, lifts it to a "
            "coarse box first, then projects the box to other views (IoU + "
            "colour gate); reference-view prior is active."),
        "target_metrics": ["obj_at_25_full", "measurement_residual_share"],
        "expected_gain_range_objects": [2, 7],
        "expected_gain_range_other": {
            "exchange_bucket_delta_range": [-10, -3],
            "obj_gain_range": [0.02, 0.08],
            "upper_bound_obj_gain": 0.08,
        },
        "failure_criterion": (
            "any degradation on the five guardrail metrics -> rollback "
            "realized-not-adopted; P0 audit binding error rate <5% -> negative "
            "result and mechanism removed; untrusted/measurement-loss "
            "semantics separated"),
        "guardrail_rule": "five_metric_not_worse_than_two_state_baseline",
        "adopt_status": None,
        "realized_delta": None,
    },
    {
        "mechanism": "p2a_local_pose",
        "task": "P2a",
        "acceptance": "F2a",
        "paper_clause": "A.2.2 / A.3.3",
        "paper_requirement": (
            "Local pose refinement by scene-twin render-compare within the "
            "A.3.3 pose bounds +-0.2 m / +-20 deg; strict improvement only; "
            "<=3 rounds."),
        "current_state_evidence": (
            "delivered pose comes from optimizer fit; no post-fit local "
            "render-compare refinement stage (bounds +-0.2 m / +-20 deg)."),
        "target_metrics": ["obj_at_25_full", "ocd_cm_full"],
        "expected_gain_range_objects": [2, 5],
        "expected_gain_range_other": {
            "center_bucket_delta_range": [-5, -2],
            "ocd_cm_delta_range": [-18, -5],
            "ocd_math_upper_bound_cm": -20.0,
            "obj_gain_range": [0.02, 0.05],
            "upper_bound_obj_gain": 0.05,
        },
        "failure_criterion": (
            "any degradation on five guardrail metrics -> rollback; center "
            "bucket decrease <2 within +-0.2 m -> range_not_achieved; P0 "
            "audit placement error rate <5% -> negative result removed"),
        "guardrail_rule": "five_metric_not_worse_than_two_state_baseline",
        "adopt_status": None,
        "realized_delta": None,
    },
    {
        "mechanism": "p2b_recorrespondence",
        "task": "P2b",
        "acceptance": "F2b",
        "paper_clause": "§3.1 / A.2.1",
        "paper_requirement": (
            "Rebind instance to observed mask candidates (no arbitrary "
            "drift); pose falls on the new candidate's 3-D box center "
            "(scene-scale displacement allowed); anti trust-drop hard rule."),
        "current_state_evidence": (
            "no re-correspondence / relocalization stage; delivered instances "
            "keep their original measurement binding."),
        "target_metrics": ["obj_at_25_full", "ocd_cm_full"],
        "expected_gain_range_objects": [3, 12],
        "expected_gain_range_other": {
            "exchange_plus_center_bucket_delta_range": [-15, -5],
            "obj_gain_range": [0.04, 0.12],
            "upper_bound_obj_gain": 0.12,
        },
        "failure_criterion": (
            "any degradation on five guardrail metrics -> rollback; any "
            "instance delete/copy/silent merge or trust-drop violation -> "
            "immediate rollback + violation record"),
        "guardrail_rule": "five_metric_not_worse_than_two_state_baseline",
        "adopt_status": None,
        "realized_delta": None,
    },
    {
        "mechanism": "p3b_blender_native",
        "task": "P3b",
        "acceptance": "F3",
        "paper_clause": "A.2.1 / A.2.2",
        "paper_requirement": (
            "Blender native materialization with parity (bbox <=5 mm / "
            "silhouette IoU >=0.97); geometry richness authored with GT-free "
            "runtime evidence selection and anti-inflation assertions."),
        "current_state_evidence": (
            "no Blender native geometry richness stage; current geometry "
            "from authored programs; no anti-inflation audit."),
        "target_metrics": ["closed_coverage_fixed_denominator_percent",
                           "delivered_arm_dinov3", "obj_at_25_full"],
        "expected_gain_range_objects": [0, 3],
        "expected_gain_range_other": {
            "coverage_pp_range": [10, 25],
            "dinov3_gain_range": [0.05, 0.10],
            "obj_gain_range": [0.0, 0.03],
            "upper_bound_obj_gain": 0.03,
        },
        "failure_criterion": (
            "any degradation on five guardrail metrics -> rollback; parity "
            "pass rate <60% (denominator = rematerialized objects) -> "
            "rollback; any anti-inflation assertion failure -> rollback"),
        "guardrail_rule": "five_metric_not_worse_than_two_state_baseline",
        "adopt_status": None,
        "realized_delta": None,
    },
]


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p16-root", default=str(DEFAULT_P16))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from tools.phase13.p0_baseline import instrument_hash

    p16 = Path(args.p16_root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. same-set frozen list (reused verbatim from P16/P15/P14/P13/P12).
    src_matched = p16 / "p0" / "matched_set_frozen.json"
    if not src_matched.exists():
        raise SystemExit(f"missing P16 matched set: {src_matched}")
    sha = _sha_file(src_matched)
    if sha != P12_MATCHED_FILE_SHA256:
        raise SystemExit(f"matched set hash mismatch: {sha}")
    matched = _read(src_matched)
    frozen = matched.get("frozen_set") or {}
    if frozen.get("objects_sha256") != P12_OBJECTS_SHA256 or \
            frozen.get("pairs_sha256") != P12_PAIRS_SHA256:
        raise SystemExit("matched set canonical object/pair hash mismatch")
    dst_matched = out / "matched_set_frozen.json"
    shutil.copyfile(src_matched, dst_matched)

    # 2. GT composite coverage demand (reused verbatim, payload hash checked).
    src_comp = p16 / "p0" / "gt_composites_frozen.json"
    if not src_comp.exists():
        raise SystemExit(f"missing P16 GT composites: {src_comp}")
    composites = _read(src_comp)
    if composites.get("payload_sha256") != GT_COMPOSITES_PAYLOAD_SHA256:
        raise SystemExit("GT composites payload hash mismatch")
    dst_comp = out / "gt_composites_frozen.json"
    shutil.copyfile(src_comp, dst_comp)
    if _sha_file(dst_comp) != _sha_file(src_comp):
        raise SystemExit("GT composite copy hash mismatch")

    # 3. instrument implementation hash (zero switch).
    instrument = instrument_hash()
    instrument["stage"] = "phase17_p0_instrument_hash"
    if instrument["combined_sha256"] != INSTRUMENT_COMBINED_SHA256:
        raise SystemExit(
            "instrument hash changed vs frozen P15/P16 instrument: "
            f"{instrument['combined_sha256']}")
    _write(out / "instrument_hash.json", instrument)

    # 4. Phase 16 terminal baseline record (single frozen baseline).
    baseline = {
        "stage": "phase17_p0_baseline_frozen",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "baseline_source_commit": BASELINE_SOURCE_COMMIT,
        "baseline_runs_root": str(p16),
        "off_arm": str(BASE_ARM),
        "instrument": {"assignment_primary": "semantic_v2",
                       "alignment_primary": "umeyama"},
        "obj_at_25_full": 0.34444444444444444,
        "obj_at_25_same_set": 0.5263157894736842,
        "obj_at_25_passed_full": 31,
        "gt_objects_total": 90,
        "pair_at_10cm_full": 0.05759123805100816,
        "pair_at_10cm_same_set": 0.10344827586206896,
        "ocd_cm_full": 79.29250922750487,
        "ocd_cm_same_set": 81.7817580348386,
        "adjacency_pair_offset_median_m": 1.2898217212280234,
        "measurement_residual_share": 0.8192703268828632,
        "closed_coverage_fixed_denominator_percent": 47.912415341920315,
        "wrong_assignment_total": 55,
        "wrong_assignment_exchange": 29,
        "wrong_assignment_center": 26,
        "wrong_assignment_center_median_m": 1.1109,
        "delivered_arm": "p16_base_arm",
        "delivered_arm_root": str(BASE_ARM),
        "delivered_arm_components": [],
        "delivered_arm_dinov3_floor": 0.6584620916108925,
        "delivered_arm_dinov3_measured": 0.661369156758015,
        "material_delta_e_synth": 24.303651019661924,
        "lighting_scenes_passed": 9,
        "lighting_total_scenes": 9,
        "ycb_c5_passed": 4,
        "ycb_c5_total": 5,
        "real_lighting_value": 0.07600044300325771,
        "material_delta_e_real": 37.62726844777205,
        "plan_stability_pipeline_jaccard": 1.0,
        "plan_stability_cold_start_jaccard": 0.5416666666666666,
        "plan_stability_bare_llm_jaccard_mean": 0.352,
        "executability_percent": 100.0,
        "method_arm_net_gain_full_obj_at_25": 0.0,
        "oracle_perception_obj_upper_bound_gain": 0.0444,
        "delta_e_floor_m": 24.3,
        "p16_final_verdicts": {"F1": False, "F2": False, "F3": False, "F4": True},
        "same_set_frozen_column": {
            "objects_total": len(matched.get("objects") or []),
            "pairs_total": len(matched.get("pairs") or []),
        },
        "full_gt_column": {"gt_objects_full": 90, "gt_pairs_full": 134},
    }
    _write(out / "baseline.json", baseline)

    # 5. GT unmatched decomposition baseline of the P16 terminal arm (90 GT).
    from tools.phase14.gt_unmatched_audit import audit_run
    audit = audit_run(BASE_ARM,
                      out=out / "gt_unmatched_audit_baseline.json")
    if audit.get("n_gt_objects") != 90:
        raise SystemExit(f"GT audit covers {audit.get('n_gt_objects')} != 90")

    # 6. Pre-registered mechanism bridge table (machine-readable minimal set).
    bridge = {
        "stage": "phase17_p0_mechanism_bridge_table",
        "doc": "docs/phase17/bridge_table.md",
        "preregistered_at": "2026-12-27",
        "drafted_by": "p2s_design",
        "baseline_commit": BASELINE_SOURCE_COMMIT,
        "plan_sha256": "16bbd12645cdad20848b462c49d19aea07249bf616dfc5995de81b756b56f56e",
        "tier_rule": "F1(1) obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65",
        "baseline": {
            "obj_at_25_full": 0.34444444444444444,
            "obj_at_25_passed_full": 31,
            "gt_objects_total": 90,
            "pair_at_10cm_full": 0.05759123805100816,
            "closed_coverage_fixed_denominator_percent": 47.912415341920315,
            "ocd_cm_full": 79.29250922750487,
            "measurement_residual_share": 0.8192703268828632,
            "delivered_arm_dinov3": 0.661369156758015,
            "delivered_arm": "p16_base_arm",
            "wrong_assignment_total": 55,
            "wrong_assignment_exchange": 29,
            "wrong_assignment_center": 26,
        },
        "obj_gap_objects_needed": 7,
        "per_object_contribution": 1.0 / 90.0,
        "two_layer_verdict": {
            "mechanism_layer": (
                "implementation complete + two-state full-column measurement + "
                "five guardrail metrics not worse than off-arm measured "
                "baseline -> pass/adopted; any degradation -> rollback + "
                "realized-not-adopted; zero-increment neutral -> "
                "neutral_not_adopted (not in delivery arm)"),
            "tier_layer": (
                "F4.closeout_paper_tier_rule unchanged: obj_at_25_full >= 0.42 "
                "AND delivered_arm_dinov3 >= 0.65; no tier promise; unmet "
                "recorded honestly"),
        },
        "off_arm_repro_check": {
            "off_arm": str(BASE_ARM),
            "on_arm_origin": "copy + deterministic mechanism rerun",
            "geometry_exact_zero": True,
            "geometry_metrics": [
                "obj_at_25_full", "obj_at_25_same_set", "pair_at_10cm_full",
                "pair_at_10cm_same_set", "ocd_cm_full", "ocd_cm_same_set",
                "adjacency_pair_offset_median_m",
                "measurement_residual_share",
                "closed_coverage_fixed_denominator_percent"],
            "tolerance_b8": 1.0e-3,
            "dinov3_baseline": 0.661369156758015,
            "dinov3_measured_on_candidate_arm": True,
            "dinov3_missing_fail_closed": True,
            "on_failure": ("stop and report design session; det_guard "
                           "diagnosis path; never silently swap the baseline"),
            "five_metric_baseline": {
                "obj_at_25_full": 0.34444444444444444,
                "pair_at_10cm_full": 0.05759123805100816,
                "closed_coverage_fixed_denominator_percent":
                    47.912415341920315,
                "ocd_cm_full": 79.29250922750487,
                "delivered_arm_dinov3": 0.661369156758015,
            },
        },
        "guardrail_rule": {
            "independent_switches": True,
            "two_state": True,
            "five_metrics": ["obj_at_25_full", "pair_at_10cm_full",
                             "closed_coverage_fixed_denominator_percent",
                             "ocd_cm_full", "delivered_arm_dinov3"],
            "adopt_if": "all five not worse than off-arm measured baseline "
                        "(higher better: obj/pair/coverage/dinov3; lower "
                        "better: ocd) AND both arms DINO >= 0.6584620916108925",
            "rollback_and_disclose": "realized-not-adopted",
            "neutral_not_adopted": "zero net increment and no strict "
                                   "guardrail improvement",
            "mechanism_deltas_reported_separately": [
                "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
                "measurement_residual_share",
                "closed_coverage_fixed_denominator_percent",
                "delivered_arm_dinov3"],
        },
        "p0_root_cause_audit": {
            "tool": "tools/phase17/identity_binding_audit.py",
            "output": "runs_p17/p0/identity_binding_audit.json",
            "join_key": ["scene_id", "gt_id"],
            "n_rows": 55,
            "causes": ["binding_error", "lift_3d_obb_error",
                       "placement_error", "other_below_threshold"],
            "go_no_go": "binding rate <5% -> P1 negative removed; placement "
                        "rate <5% -> P2a negative removed",
            "gt_eval_side_only": True,
        },
        "pose_mechanism_split": {
            "p2a_local_pose_bounds": {"translation_m": 0.2,
                                      "rotation_deg": 20.0},
            "constant_trust_interval_not_pose_bound": True,
            "p2b_recorrespondence_independent": True,
            "p2b_scene_scale_displacement_allowed": True,
            "p2b_not_counted_as_a33_pose_reuse": True,
        },
        "combination_range_rule": {
            "per_mechanism_object_gains": {
                "p1_identity_binding": [2, 7],
                "p2a_local_pose": [2, 5],
                "p2b_recorrespondence": [3, 12],
                "p3b_blender_native": [0, 3],
            },
            "rule": "[sum(lower)*0.6, sum(upper)*0.7]",
            "combined_objects": [4, 19],
            "combined_obj_range": [0.3889, 0.5556],
            "tier_plus7_in_range": True,
            "additive_sum_forbidden": True,
        },
        "anti_trust_drop": {
            "no_delete_instances": True,
            "no_duplicate_instances": True,
            "no_merge_distinct_identities": True,
            "failure_untrusted_keep_original": True,
        },
        "anti_inflation": {
            "selection_gt_free": True,
            "gt_missing_list_forbidden": True,
            "geometry_richness_no_hidden_shell": True,
            "mesh_integrity_check": True,
            "surface_area_increase_observation_consistency": True,
        },
        "mechanisms": MECHANISMS,
        "early_stop_rules": {
            "p1": "guardrail degradation or P0 audit binding rate <5% -> "
                  "rollback/remove",
            "p2a": "guardrail degradation or P0 audit placement rate <5% -> "
                   "rollback/remove; never move beyond 0.2 m",
            "p2b": "trust-drop violation -> immediate rollback; guardrail "
                   "degradation -> rollback",
            "p3b": "anti-inflation violation or parity <60% or guardrail "
                   "degradation -> rollback",
            "tier": "if adopted mechanisms still leave Obj < 0.42 -> F4 "
                    "unmet honest; no extra tuning rounds",
        },
        "budget": {
            "deterministic_p0_p1_p2a_p2b_calls": 0,
            "p3b_geometry_richness_typical": 200,
            "p3b_geometry_richness_worst": 250,
            "p4_real_domain_typical_if_rerun": 340,
            "p4_real_domain_worst": 700,
            "spare_typical": 50,
            "spare_worst": 50,
            "total_typical_no_rerun": 250,
            "total_typical_with_rerun": 590,
            "total_worst_case_max": 1000,
        },
    }
    _write(out / "bridge_table.json", bridge)

    # 6b. P0 spec appendix (attached; machine copy).
    specs_doc = ROOT / "docs" / "phase17" / "specs.md"
    specs = {
        "stage": "phase17_p0_specs",
        "doc": "docs/phase17/specs.md",
        "doc_sha256": _sha_file(specs_doc) if specs_doc.exists() else None,
        "drafted_by": "p2s_design",
        "preregistered_at": "2026-12-27",
        "gt_free_runtime": {
            "all_mechanisms": True,
            "runtime_input_whitelist": ["runtime_rgb", "runtime_depth",
                                        "evidence_masks", "estimated_cameras",
                                        "runtime_plan", "existing_runtime_artifacts"],
            "forbidden": ["scenes_p8/_gt", "gt_cameras", "gt_depth", "gt_layout",
                          "gt_entities", "evaluation_artifacts",
                          "assignment_bucket_audit", "gt_unmatched_audit*",
                          "identity_binding_audit"],
            "gt_never_into": ["plan", "facts", "program", "scene", "appearance"],
            "payload_scan_markers": ["scenes_p8/_gt", "gt_objects",
                                     "gt_cameras", "gt_scene",
                                     "fixture_boxes", "ground_truth"],
        },
        "p1_identity_binding_contract": {
            "module": "src/p2s/measurement/identity_binding.py",
            "switch": "P2S_IDENTITY_BINDING",
            "output": "scene/identity_binding.json",
            "schema_fields": ["instance_id", "views", "masks", "binding_score",
                              "untrusted_reason"],
            "untrusted_binding_vs_measurement_loss_separated": True,
            "measurement_loss_untrusted_fraction": 0.40,
            "reference_view_prior_disabled": True,
            "migration_matrix_required": True,
        },
        "p2a_local_pose_contract": {
            "module": "src/p2s/scene/global_pose_local.py",
            "switch": "P2S_LOCAL_POSE_REFINE",
            "bounds": {"translation_m": 0.2, "rotation_deg": 20.0},
            "max_rounds": 3,
            "strict_improvement_required": True,
            "objective": "silhouette_iou_and_depth_residual",
            "out_of_bounds_rejected": True,
        },
        "p2b_recorrespondence_contract": {
            "module": "src/p2s/scene/recorrespondence.py",
            "switch": "P2S_RECORRESPONDENCE",
            "candidates": "observed_masks_only",
            "pose_target": "new_candidate_3d_box_center",
            "anti_trust_drop": {
                "no_delete": True, "no_duplicate": True, "no_merge": True,
                "failure_untrusted_keep_original": True},
            "migration_matrix_required": True,
        },
        "p3b_blender_native_contract": {
            "module": "src/p2s/physics_export/blender_native.py",
            "switch": "P2S_BLENDER_NATIVE",
            "parity": {"bbox_delta_m_max": 0.005,
                       "silhouette_iou_min": 0.97,
                       "pass_rate_min": 0.60},
            "richness": {"per_object_receipts_max": 15,
                         "target_objects_range": [12, 25],
                         "total_receipts_range": [100, 250],
                         "gt_missing_list_forbidden": True},
            "anti_inflation": {
                "geometry_richness_no_hidden_shell": True,
                "mesh_integrity_check": True,
                "surface_area_increase_observation_consistency": True},
            "appearance_reinjected": True,
        },
        "clean_sixth_check": {
            "name": "binding_key_boundary",
            "forbidden_tokens_in_render_assets": [
                "identity_binding", "binding_score", "per_view_binding",
                "recorrespondence"],
        },
        "f4_archive_checklist_ids": [
            "mechanism_results_final_table", "bridge_table_prereg",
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
            "phase18_dual_recommendation", "user_approval_and_merge"],
        "conformance_checklist_obligation": (
            "per task row: plan clause -> implementation file -> verdict "
            "(done / realized-not-adopted / unmet honest / deviation+fix); "
            "deviation chain in runs_p17/p5/execution_deviations.json + "
            "acceptance_report.md"),
    }
    _write(out / "specs.json", specs)

    payload = {
        "stage": "phase17_p0_baseline",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "matched_set_file": str(dst_matched),
        "matched_set_file_sha256": _sha_file(dst_matched),
        "matched_set_objects_count": len(matched.get("objects") or []),
        "matched_set_pairs_count": len(matched.get("pairs") or []),
        "gt_composites_file": str(dst_comp),
        "gt_composites_sha256": _sha_file(dst_comp),
        "gt_composites_payload_sha256": composites.get("payload_sha256"),
        "coverage_denominator_m2": composites["totals"]["coverage_denominator_m2"],
        "instrument_hash_file": str(out / "instrument_hash.json"),
        "instrument_combined_sha256": instrument["combined_sha256"],
        "gt_unmatched_audit_baseline_file": str(
            out / "gt_unmatched_audit_baseline.json"),
        "gt_unmatched_audit_status_counts": audit.get("status_counts"),
        "gt_unmatched_audit_cause_counts": audit.get("cause_counts"),
        "bridge_table_file": str(out / "bridge_table.json"),
        "specs_file": str(out / "specs.json"),
        "ycb_scenes": ["000050", "000055", "000049", "000057", "000051"],
        "scenes": [
            "robocasa_layout02_style01", "robocasa_layout03_style01",
            "robocasa_layout04_style03", "robocasa_layout05_style05",
            "robocasa_layout06_style01", "robocasa_layout07_style07",
            "robocasa_layout08_style01", "robocasa_layout09_style09",
            "robocasa_layout10_style01"],
        "baseline_file": str(out / "baseline.json"),
    }
    _write(out / "p0_baseline.json", payload)
    print(json.dumps(payload, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
