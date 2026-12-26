#!/usr/bin/env python3
"""Phase 16 P0: freeze the Phase 15 terminal baseline and P0 artifacts.

Writes ``/mnt/E/pixel2sim/runs_p16/p0``:

* ``matched_set_frozen.json`` — Phase 12/13/14/15 same-set comparison column
  (57 objects / 58 pairs), reused verbatim with hash checks;
* ``gt_composites_frozen.json`` — GT composite-entity coverage demand,
  reused verbatim (payload sha256 ``95a845db...``; 2041.21 m^2);
* ``instrument_hash.json`` — frozen instrument implementation hash, required
  to remain ``5d4983dc...`` (zero switch; semantic_v2 evaluator frozen);
* ``gt_unmatched_audit_baseline.json`` — 90-object GT unmatched decomposition
  of the P15 terminal delivered arm (``runs_p15/p3/arms/combination_p15``);
* ``baseline.json`` — Phase 15 terminal values (commit ``0f17c34``), the
  single frozen baseline of this phase;
* ``bridge_table.json`` — pre-registered mechanism bridge table (plan §3.3:
  paper clause, current-state evidence, expected upper bound, failure criteria,
  guardrail adoption rule).

    tools/run.sh python tools/phase16/p0_baseline.py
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

DEFAULT_P15 = Path("/mnt/E/pixel2sim/runs_p15")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p16/p0")
P12_MATCHED_FILE_SHA256 = "1db3d2a70c0d74e355d9252657db8a2079a3e9e2c9f702ac45160d1b39df5c41"
P12_OBJECTS_SHA256 = "b7041019d60161670e98d33c0d9ce0eb88106fad4a8b5dbadbc94fb7827b99ff"
P12_PAIRS_SHA256 = "88494ff4452871a1afc08d47b1e0bb9f9281ea0f6930cdccc280c6f3561886e5"
GT_COMPOSITES_PAYLOAD_SHA256 = "95a845dbae27427478fd2c2d140293616e96cc465a3ae9caa8f91aa8e558fa72"
INSTRUMENT_COMBINED_SHA256 = "5d4983dc8a8cc1971c2346caef8e8924cc4ec72290fa8050b5ec5b572d26d181"
P15_DELIVERED_RUN = DEFAULT_P15 / "p3" / "arms" / "combination_p15"
BASELINE_SOURCE_COMMIT = "0f17c34"

MECHANISMS = [
    {
        "id": "p1_camera_correction",
        "task": "P1",
        "acceptance": "F1",
        "paper_clause": "A.3.3 scene lane",
        "paper_requirement": (
            "One twin search carries a label's constants, the x, y, and yaw of "
            "its declared rigid bodies and, on request, per-frame camera "
            "corrections (within +-2 deg and +-3 cm per axis), so shape, pose, "
            "and cameras are fitted jointly by the same search."),
        "current_state_evidence": (
            "optimizer/params.py has no camera parameters (grep camera = 0); "
            "fit.py searches only POSE_ROT (+-20 deg) / POSE_TRANS (+-0.2 m) "
            "plus constants."),
        "expected_upper_bound": {"obj_at_25_full": 0.0444,
                                 "note": "bounded by oracle perception upper bound (Phase 13)"},
        "failure_criteria": (
            "any degradation on the five guardrail metrics vs P15 baseline -> "
            "rollback and record realized-not-adopted"),
        "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
    },
    {
        "id": "p2_fit_chain",
        "task": "P2",
        "acceptance": "F2",
        "paper_clause": "A.2.3 / A.2.1 / A.3.3",
        "paper_requirement": (
            "Each repair round the harness fits each object's measured facts "
            "on the program twin; fitted facts go to a harness-only file that "
            "overrides facts in the next build; constants ending within 2% of "
            "a searched-range end get one widened interval (twice the span, "
            "centered on the bound, never changes sign, <=3 rounds, last round "
            "re-centered); admission clauses are priced as hinges in the CEM "
            "objective."),
        "current_state_evidence": (
            "scene_coordinator.py::_ensure_pose returns as soon as fit.json "
            "exists (no refit in repair rounds); fit.json carries parameters/"
            "pose but no facts override for builds; fit.py has no widening and "
            "no hinge (grep hinge = 0)."),
        "expected_upper_bound": {"obj_at_25_full": 0.022,
                                 "note": "fit contribution <= +0.022 (Phase 8 w/o fitting 0.122 vs full 0.144; paper ablation +0.045)"},
        "failure_criteria": (
            "any degradation on the five guardrail metrics vs P15 baseline -> "
            "rollback and record realized-not-adopted"),
        "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
    },
    {
        "id": "p3_issue_discovery",
        "task": "P3",
        "acceptance": "F3",
        "paper_clause": "A.2.3",
        "paper_requirement": (
            "Shape discovery critic: regions where scene and views' depth "
            "disagree go to a critic agent (<=5 calls/scene); a new object is "
            "measured with those views and admitted to the plan.  Escapes: a "
            "view looking out of the model where images see a surface raises "
            "a room issue; fixed only when model agrees with views' depth "
            "within 0.1 m.  Camera check: views with residual >=3x scene "
            "median in two consecutive rounds -> camera problem; per-view "
            "floor/wall comparison; untrusted views excluded from copy fit "
            "and frame check."),
        "current_state_evidence": (
            "no shape discovery; monitor.py only has 2 cm / 8% degrade check; "
            "no escape check; no untrusted view exclusion."),
        "expected_upper_bound": {"obj_at_25_full": 0.022,
                                 "note": "unplanned 2 objects (coffee_machine) -> <= +2/90; escapes/camera check mainly DINOv3/Layout"},
        "failure_criteria": (
            "any degradation on the five guardrail metrics vs P15 baseline -> "
            "rollback and record realized-not-adopted; report-only without "
            "consumer = realized-not-wired (not adopted)"),
        "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
    },
    {
        "id": "p4_measurement_modes",
        "task": "P4",
        "acceptance": "F3",
        "paper_clause": "A.2.1",
        "paper_requirement": (
            "A horizontal top gets its footprint from a sweep of masks.  A "
            "repeated kind is inventoried over all views and grouped into rows "
            "with count, spacing and facing; each copy gets a position and a "
            "yaw; yaw is measured where the row's front is seen, otherwise "
            "assumed toward the middle of the rows and marked inferred."),
        "current_state_evidence": (
            "measure_mode only 'perceived' (all 90 plan entries); kind_row is "
            "given by the planner (0 rows in current plans); no horizontal-"
            "top sweep or all-view repeated-kind inventory."),
        "expected_upper_bound": {"obj_at_25_full": 0.022,
                                 "note": "measurement accuracy, small to medium; shares the 0.022 unplanned bound"},
        "failure_criteria": (
            "any degradation on the five guardrail metrics vs P15 baseline -> "
            "rollback and record realized-not-adopted"),
        "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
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
    parser.add_argument("--p15-root", default=str(DEFAULT_P15))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    from tools.phase13.p0_baseline import instrument_hash

    p15 = Path(args.p15_root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 1. same-set frozen list (reused verbatim from P15/P14/P13/P12).
    src_matched = p15 / "p0" / "matched_set_frozen.json"
    if not src_matched.exists():
        raise SystemExit(f"missing P15 matched set: {src_matched}")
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
    src_comp = p15 / "p0" / "gt_composites_frozen.json"
    if not src_comp.exists():
        raise SystemExit(f"missing P15 GT composites: {src_comp}")
    composites = _read(src_comp)
    if composites.get("payload_sha256") != GT_COMPOSITES_PAYLOAD_SHA256:
        raise SystemExit("GT composites payload hash mismatch")
    dst_comp = out / "gt_composites_frozen.json"
    shutil.copyfile(src_comp, dst_comp)
    if _sha_file(dst_comp) != _sha_file(src_comp):
        raise SystemExit("GT composite copy hash mismatch")

    # 3. instrument implementation hash (zero switch).
    instrument = instrument_hash()
    instrument["stage"] = "phase16_p0_instrument_hash"
    if instrument["combined_sha256"] != INSTRUMENT_COMBINED_SHA256:
        raise SystemExit(
            "instrument hash changed vs frozen P15 instrument: "
            f"{instrument['combined_sha256']}")
    _write(out / "instrument_hash.json", instrument)

    # 4. P15 terminal baseline record (single frozen baseline).
    fg = _read(p15 / "final_gate.json")
    f1v = (fg.get("F1") or {}).get("values") or {}
    f2v = (fg.get("F2") or {}).get("values") or {}
    f3v = (fg.get("F3") or {}).get("values") or {}
    p3 = _read(p15 / "p3" / "assignment_summary.json")
    p4 = _read(p15 / "p4" / "joint_probe_summary.json")
    p5 = _read(p15 / "p5" / "real_v11_summary.json")
    baseline = {
        "stage": "phase16_p0_baseline_frozen",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "baseline_source_commit": BASELINE_SOURCE_COMMIT,
        "baseline_runs_root": str(p15),
        "instrument": {"assignment_primary": "semantic_v2",
                       "alignment_primary": "umeyama"},
        "obj_at_25_full": f1v.get("obj_at_25_full", p3.get("obj_at_25_full")),
        "obj_at_25_same_set": f1v.get("obj_at_25_same_set",
                                      p3.get("obj_at_25_same_set")),
        "obj_at_25_passed_full": 31,
        "gt_objects_total": 90,
        "pair_at_10cm_full": f1v.get("pair_at_10cm_full",
                                     p3.get("pair_at_10cm_full")),
        "pair_at_10cm_same_set": f1v.get("pair_at_10cm_same_set",
                                         p3.get("pair_at_10cm_same_set")),
        "ocd_cm_full": f1v.get("ocd_cm_full", p3.get("ocd_cm_full")),
        "ocd_cm_same_set": f1v.get("ocd_cm_same_set", p3.get("ocd_cm_same_set")),
        "measurement_residual_share": f1v.get(
            "measurement_residual_share", p3.get("measurement_residual_share")),
        "adjacency_pair_offset_median_m": f1v.get(
            "adjacency_pair_offset_median_m",
            p3.get("adjacency_pair_offset_median_m")),
        "wrong_assignment_total": int(p3.get("wrong_assignment_total", 55)),
        "wrong_assignment_exchange": int(p3.get("wrong_assignment_exchange", 29)),
        "wrong_assignment_center": int(p3.get("wrong_assignment_center", 26)),
        "gt_unmatched_status_counts": p3.get("gt_unmatched_status_counts"),
        "gt_unmatched_cause_counts": p3.get("gt_unmatched_cause_counts"),
        "closed_coverage_fixed_denominator_percent": f1v.get(
            "closed_coverage_fixed_denominator_percent",
            p3.get("closed_coverage_fixed_denominator_percent")),
        "delivered_arm": p3.get("delivered_arm", "p15_combination"),
        "delivered_arm_root": str(P15_DELIVERED_RUN),
        "delivered_arm_components": p3.get("delivery_arm_components"),
        "delivered_arm_dinov3": f1v.get(
            "delivered_arm_dinov3", p3.get("delivered_arm_dinov3")),
        "delivered_arm_f2": p4.get("delivered_arm", "joint_light_tight_it3"),
        "scene_dinov3_f2": f2v.get("scene_dinov3", p4.get("scene_dinov3")),
        "material_delta_e_synth": f2v.get(
            "material_delta_e_synth", p4.get("material_delta_e_synth")),
        "lighting_scenes_passed": f2v.get(
            "lighting_scenes_passed", p4.get("lighting_scenes_passed")),
        "lighting_total_scenes": 9,
        "ycb_c5_passed": f3v.get("ycb_c5_passed", p5.get("ycb_c5_passed")),
        "ycb_c5_total": 5,
        "real_lighting_value": f3v.get("lighting_value",
                                       p5.get("lighting_value")),
        "material_delta_e_real": f3v.get("material_delta_e_real",
                                         p5.get("material_delta_e_real")),
        "plan_stability_pipeline_jaccard": f3v.get(
            "plan_stability_jaccard", p5.get("plan_stability_jaccard")),
        "plan_stability_cold_start_jaccard": p5.get("cold_start_jaccard_mean"),
        "plan_stability_bare_llm_jaccard_mean": 0.352,
        "executability_percent": f3v.get("executability_percent",
                                         p5.get("executability_percent")),
        "method_arm_net_gain_full_obj_at_25": 0.0,
        "oracle_perception_obj_upper_bound_gain": 0.0444,
        "delta_e_floor_m": 24.3,
        "p15_final_verdicts": {
            k: bool((fg.get(k) or {}).get("passed"))
            for k in ("F1", "F2", "F3", "F4")},
        "same_set_frozen_column": {
            "objects_total": len(matched.get("objects") or []),
            "pairs_total": len(matched.get("pairs") or []),
        },
        "full_gt_column": {"gt_objects_full": 90, "gt_pairs_full": 134},
    }
    _write(out / "baseline.json", baseline)

    # 5. GT unmatched decomposition baseline of the P15 delivered arm (90 GT).
    from tools.phase14.gt_unmatched_audit import audit_run
    audit = audit_run(P15_DELIVERED_RUN,
                      out=out / "gt_unmatched_audit_baseline.json")
    if audit.get("n_gt_objects") != 90:
        raise SystemExit(f"GT audit covers {audit.get('n_gt_objects')} != 90")

    # 6. Pre-registered mechanism bridge table (design-session draft,
    #    ~/robot/pixel2sim_phase16_bridge_table.md; adopted verbatim into
    #    docs/phase16/bridge_table.md; machine-readable minimal set §7).
    bridge = {
        "stage": "phase16_p0_mechanism_bridge_table",
        "source_draft": "/home/junchuan/robot/pixel2sim_phase16_bridge_table.md",
        "doc": "docs/phase16/bridge_table.md",
        "preregistered_at": "2026-12-26",
        "drafted_by": "p2s_design",
        "baseline_commit": BASELINE_SOURCE_COMMIT,
        "tier_rule": "F1(1) obj_at_25_full >= 0.42 AND delivered_arm_dinov3 >= 0.65",
        "baseline": {
            "obj_at_25_full": baseline["obj_at_25_full"],
            "obj_at_25_passed_full": 31,
            "gt_objects_total": 90,
            "pair_at_10cm_full": baseline["pair_at_10cm_full"],
            "closed_coverage_fixed_denominator_percent":
                baseline["closed_coverage_fixed_denominator_percent"],
            "ocd_cm_full": baseline["ocd_cm_full"],
            "measurement_residual_share":
                baseline["measurement_residual_share"],
            "delivered_arm_dinov3": baseline["delivered_arm_dinov3"],
            "delivered_arm": "p15_combination",
            "wrong_assignment_total": 55,
            "wrong_assignment_exchange": 29,
            "wrong_assignment_center": 26,
            "unmeasured": 2,
            "unplanned": 2,
            "unassigned": 0,
        },
        "obj_gap_objects_needed": 7,
        "per_object_contribution": 1.0 / 90.0,
        "additive_warning": (
            "+4 +2 +2 +2 = +10 objects -> 41/90 = 0.4556 is an optimistic "
            "stack that is NOT additive (bounds from different experiments / "
            "same object double-counted); practical range 0.3444-0.42, tier "
            "0.42 only at the optimistic edge; Phase 15 structural "
            "unreachability conclusion stands; no tier promise"),
        "two_layer_verdict": {
            "mechanism_layer": (
                "implementation complete + two-state full-column measurement "
                "+ five guardrail metrics not worse than P15 baseline -> "
                "pass/adopted; any degradation -> rollback + realized-not-"
                "adopted -> unmet honest; implement+report alone is not pass"),
            "tier_layer": (
                "F4.closeout_paper_tier_rule unchanged: obj_at_25_full >= 0.42 "
                "AND delivered_arm_dinov3 >= 0.65; expected unmet (P15 proof "
                "not re-judged) recorded honestly; mechanism pass != tier achieved"),
        },
        "off_arm_repro_check": {
            "off_arm": "runs_p15/p3/arms/combination_p15",
            "on_arm_origin": "copy + deterministic mechanism rerun",
            "tolerance_b8": 1.0e-3,
            "dinov3_baseline": 0.6584620916108925,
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
                "delivered_arm_dinov3": 0.6584620916108925,
            },
        },
        "guardrail_rule": {
            "independent_switches": True,
            "two_state": True,
            "five_metrics": ["obj_at_25_full", "pair_at_10cm_full",
                             "closed_coverage_fixed_denominator_percent",
                             "ocd_cm_full", "delivered_arm_dinov3"],
            "adopt_if": "all five not worse than P15 terminal baseline",
            "rollback_and_disclose": "realized-not-adopted",
            "mechanism_deltas_reported_separately": [
                "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
                "measurement_residual_share",
                "closed_coverage_fixed_denominator_percent"],
        },
        "mechanisms": [
            {
                "mechanism": "p1_camera_correction",
                "task": "P1",
                "acceptance": "F1",
                "paper_clause": "A.3.3 scene lane",
                "current_evidence": MECHANISMS[0]["current_state_evidence"],
                "target_metrics": ["obj_at_25_full", "ocd_cm_full",
                                   "measurement_residual_share"],
                "expected_gain_range_objects": [0, 4],
                "expected_gain_range_other": {
                    "obj_at_25_full_upper_bound": 0.0444,
                    "ocd_cm_delta_expected": [-20.0, 0.0],
                    "residual_share_delta_expected": [-0.04, 0.0],
                    "note": "oracle arm -19.87 cm is the upper-bound reference"},
                "failure_criterion": (
                    "any degradation on the five guardrail metrics vs P15 "
                    "baseline -> rollback realized-not-adopted; or camera "
                    "corrections fully reverted by parsimony (delta 0) -> "
                    "recorded honestly"),
                "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
                "adopt_status": None,
                "realized_delta": None,
            },
            {
                "mechanism": "p2_fit_chain",
                "task": "P2",
                "acceptance": "F2",
                "paper_clause": "A.2.3 / A.2.1 / A.3.3",
                "current_evidence": MECHANISMS[1]["current_state_evidence"],
                "target_metrics": ["obj_at_25_full", "ocd_cm_full"],
                "expected_gain_range_objects": [0, 2],
                "expected_gain_range_other": {
                    "obj_at_25_full_upper_bound": 0.022,
                    "note": "paper fitting ablation +0.045 external reference"},
                "failure_criterion": (
                    "any degradation on the five guardrail metrics vs P15 "
                    "baseline -> rollback realized-not-adopted; or fitted-"
                    "facts materialization fails twin/Blender parity -> "
                    "reject materialization"),
                "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
                "adopt_status": None,
                "realized_delta": None,
            },
            {
                "mechanism": "p3_issue_discovery",
                "task": "P3",
                "acceptance": "F3",
                "paper_clause": "A.2.3",
                "current_evidence": MECHANISMS[2]["current_state_evidence"],
                "target_metrics": ["obj_at_25_full"],
                "expected_gain_range_objects": [0, 2],
                "expected_gain_range_other": {
                    "dinov3_layout_delta_expected": "0 to small (no numeric "
                                                    "prereg; reported honestly)",
                    "note": "unplanned 2 objects (coffee_machine) upper bound"},
                "failure_criterion": (
                    "any degradation on the five guardrail metrics vs P15 "
                    "baseline -> rollback realized-not-adopted; critic-found "
                    "new object unsupported by views after measurement -> not "
                    "admitted to plan, recorded negative"),
                "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
                "adopt_status": None,
                "realized_delta": None,
            },
            {
                "mechanism": "p4_measurement_modes",
                "task": "P4",
                "acceptance": "F3",
                "paper_clause": "A.2.1",
                "current_evidence": MECHANISMS[3]["current_state_evidence"],
                "target_metrics": ["obj_at_25_full", "pair_at_10cm_full",
                                   "closed_coverage_fixed_denominator_percent"],
                "expected_gain_range_objects": [0, 2],
                "expected_gain_range_other": {
                    "pair_coverage_delta_expected": "small",
                    "note": "design estimate, not a measured anchor"},
                "failure_criterion": (
                    "any degradation on the five guardrail metrics vs P15 "
                    "baseline -> rollback realized-not-adopted; mode "
                    "downgrade by deterministic validation is not failure "
                    "(reason recorded)"),
                "guardrail_rule": "five_metric_not_worse_than_p15_baseline",
                "adopt_status": None,
                "realized_delta": None,
            },
        ],
        "hinge_weight_table": {
            "hinge_weight": 1.0,
            "equal_weights": True,
            "frozen_at_p0": True,
            "no_weight_tuning_mid_run": True,
            "clauses": {
                "mean_iou_gain": 0.002,
                "worst_view_drop": 0.02,
                "any_view_drop": 0.05,
                "edge_growth_ratio": 2.0,
                "pose_bounds": {"rotation_deg": 20.0, "translation_m": 0.2},
                "param_bounds": "hinge per bounded constant",
            },
        },
        "new_object_main_path": "object_author",
        "new_object_author_model": "mimo-v2.6-pro",
        "new_objects_max": 2,
        "author_calls_budget": {"typical_range": [10, 20], "bucket": "spare"},
        "fallback_only_on_failure_or_budget_fuse": True,
        "fallback_source_marker": "measured_box_fallback",
        "untrusted_view_wiring_required": True,
        "escapes_issue_ledger_owner": "room",
        "measure_modes": ["object", "horizontal_top", "repeated_kind"],
        "legacy_measure_mode_alias": {"perceived": "object"},
        "planner_declares_mode": True,
        "early_stop_rules": {
            "p1": ("corrections fully reverted by parsimony or any guardrail "
                   "degraded -> rollback realized-not-adopted, no further "
                   "tuning of the same kind"),
            "p2": ("parity failure after fitted-facts materialization or any "
                   "guardrail degradation -> reject materialization/rollback"),
            "p3": ("critic-found object unsupported after measurement -> not "
                   "in plan (negative record); guardrail degradation -> rollback"),
            "p4": "mode downgrade is not failure; guardrail degradation -> rollback",
            "tier": ("if P1-P4 adopted and Obj still <0.42 -> F4 unmet honest "
                     "(expected), closeout v6 + Phase 17 dual recommendations; "
                     "no extra tuning rounds"),
        },
        "budget": {
            "deterministic_p1_p2_p4_calls": 0,
            "p3_critic_calls_max": 45,
            "p3_new_object_author_calls_typical": [10, 20],
            "p3_new_object_author_calls_budget_bucket": "spare",
            "p5_real_domain_calls_typical_if_rerun": 340,
            "p5_real_domain_calls_worst": 700,
            "spare_typical": 100,
            "spare_worst": 200,
            "total_typical": 485,
            "total_worst_case_max": 1000,
        },
    }
    _write(out / "bridge_table.json", bridge)

    # 6b. P0 spec appendix (design-session draft, same batch as the bridge
    #     table): verbatim markdown in docs/phase16/specs.md + machine copy.
    specs_doc = ROOT / "docs" / "phase16" / "specs.md"
    specs = {
        "stage": "phase16_p0_specs",
        "source_draft": "/home/junchuan/robot/pixel2sim_phase16_specs.md",
        "doc": "docs/phase16/specs.md",
        "doc_sha256": _sha_file(specs_doc) if specs_doc.exists() else None,
        "drafted_by": "p2s_design",
        "preregistered_at": "2026-12-26",
        "p1_camera_correction_eval_rules": {
            "alignment_input": "each arm's own final runtime cameras",
            "on_arm_sidecar": "runtime_input/estimated_cameras.p1_camera_correction.json",
            "off_arm": "runtime_input/estimated_cameras.json",
            "per_arm_umeyama_recompute": True,
            "shared_mapping_forbidden": True,
            "gt_never_in_runtime": True,
            "gt_diagnostic_only_output": "runs_p16/p1/camera_correction_diag.json",
            "denominators_frozen": {"gt_objects": 90, "gt_pairs": 134},
            "matched_set_unchanged": True,
            "b8_tolerance": 1.0e-3,
            "off_arm_reproduction_first": True,
        },
        "p2_fitted_facts_schema": {
            "file": "fitted_facts.json",
            "written_by": "harness",
            "outdir_roles": ["harness_write_only", "object_author_read_only"],
            "program_sha256_unchanged_before_after_build": True,
            "entry_fields": ["value", "previous", "source", "views_seen",
                             "admitted", "admission_reasons",
                             "parity_bbox_delta_m"],
            "sources": ["measured", "fitted", "assumed"],
            "parity": {"bbox_delta_m_max": 0.005,
                       "silhouette_iou_min": 0.97,
                       "on_failure": "reject_materialization_fallback_to_defaults"},
            "reentry_scope": "repair_round_only",
            "round_ledger_fields": ["object_id", "round", "params_before",
                                    "params_after", "admitted", "duration_s"],
            "widening_fields": ["name", "old_range", "new_range", "bound_hit"],
            "hinge_objective_weights": {
                "mean_iou_gain": 1.0, "worst_view_drop": 1.0,
                "any_view_drop": 1.0, "edge_growth": 1.0,
                "pose_bounds": 1.0, "param_bounds": 1.0},
        },
        "p3_critic_whitelist": {
            "allowed": ["runtime_rgb", "runtime_depth", "evidence_masks",
                        "rendered_images", "runtime_object_table",
                        "depth_disagreement_regions"],
            "forbidden": ["_gt/", "gt_cameras", "gt_depth", "gt_layout",
                          "gt_entities", "evaluation_artifacts",
                          "assignment_bucket_audit"],
            "calls_per_scene_max": 5,
            "calls_total_max": 45,
            "model": "gpt-6-luna",
            "role": "critic",
            "receipts_dedup_key": ["object_id", "round", "role", "call_seq"],
            "parse_failure_no_silent_retry": True,
            "new_object_main_path": "object_author",
            "fallback_marker": "measured_box_fallback",
            "payload_scan_markers": ["scenes_p8/_gt", "gt_objects",
                                     "gt_cameras", "gt_scene",
                                     "fixture_boxes", "ground_truth"],
            "gt_in_input_verified_method": "phase10_model_critic_pilot",
        },
        "f4_archive_checklist_ids": [
            "triple_column_final_table", "mechanism_two_state_table",
            "tier_formula_unchanged", "bridge_table_prereg",
            "off_arm_repro_check", "five_ceiling_lineage",
            "hinge_weight_table_frozen", "fitted_facts_harness_only",
            "camera_correction_eval_rules", "critic_gt_free_verified",
            "new_object_provenance", "untrusted_view_wiring",
            "guardrail_adoption_log", "negative_results_index",
            "budget_receipts", "d1_final_compare_ok", "freeze_verify_ok",
            "p8_p15_no_retro_verdict", "phase17_dual_recommendation",
            "user_approval_and_merge"],
        "conformance_checklist_obligation": (
            "per task row: plan clause -> implementation file -> verdict "
            "(done / realized-not-adopted / unmet honest / deviation+fix); "
            "deviation chain in runs_p16/p5/execution_deviations.json + "
            "acceptance_report §7"),
    }
    _write(out / "specs.json", specs)

    payload = {
        "stage": "phase16_p0_baseline",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "matched_set_file": str(dst_matched),
        "matched_set_file_sha256": _sha_file(dst_matched),
        "matched_set_objects_count": len(matched.get("objects") or []),
        "matched_set_pairs_count": len(matched.get("pairs") or []),
        "matched_set_objects_sha256": frozen.get("objects_sha256"),
        "matched_set_pairs_sha256": frozen.get("pairs_sha256"),
        "gt_composites_file": str(dst_comp),
        "gt_composites_sha256": _sha_file(dst_comp),
        "gt_composites_payload_sha256": composites.get("payload_sha256"),
        "coverage_denominator_m2": composites["totals"]["coverage_denominator_m2"],
        "instrument_hash_file": str(out / "instrument_hash.json"),
        "instrument_hash_file_sha256": _sha_file(out / "instrument_hash.json"),
        "instrument_combined_sha256": instrument["combined_sha256"],
        "gt_unmatched_audit_baseline_file": str(
            out / "gt_unmatched_audit_baseline.json"),
        "gt_unmatched_audit_status_counts": audit.get("status_counts"),
        "gt_unmatched_audit_cause_counts": audit.get("cause_counts"),
        "bridge_table_file": str(out / "bridge_table.json"),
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
