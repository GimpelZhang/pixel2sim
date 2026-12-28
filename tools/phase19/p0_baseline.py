#!/usr/bin/env python3
"""Phase 19 P0: baseline artifacts, specs.json, bridge table, CP0 decision.

Writes under ``/mnt/E/pixel2sim/runs_p19/p0``:
  * matched_set_frozen.json / gt_composites_frozen.json / instrument_hash.json
    (copied from runs_p18/p0 with sha256 checks);
  * baseline.json (P18 terminal values, commit 7c7fc8b);
  * zero_visible_point_objects.json (F3 object list, frozen);
  * specs.json (machine-readable definitions, evidence hashes, override record);
  * bridge_table.json (two scenarios, pre-registered ranges, CP0 branch);
  * cp0_decision.json (three-branch decision).

    tools/run.sh python tools/phase19/p0_baseline.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    DATA_ROOT, OFF_ARM, P0_OUT, RUNS_P18, RUNS_P19, SCENES, plan_map,
    read_json, write_json,
)

P18_P0 = RUNS_P18 / "p0"
COPIED_FILES = {
    "matched_set_frozen.json":
        "1db3d2a70c0d74e355d9252657db8a2079a3e9e2c9f702ac45160d1b39df5c41",
    "gt_composites_frozen.json":
        "c1fa758805ceebc72d4b41c1580731b0f5380278eca5c221343e9d9069c5a4ee",
    "instrument_hash.json":
        "cfaa2d44ebd9de2db995afc227644bac9997ef78c7cc7c47b746b342d927a24d",
}
INSTRUMENT_COMBINED_SHA256 = (
    "5d4983dc8a8cc1971c2346caef8e8924cc4ec72290fa8050b5ec5b572d26d181")
BASELINE_SOURCE_COMMIT = "7c7fc8b"
BASELINE = {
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
    "delivered_arm_dinov3_measured": 0.661369156758015,
    "delivered_arm_dinov3_floor": 0.6584620916108925,
    "material_delta_e_synth": 24.303651019661924,
    "real_lighting_value": 0.07600044300325771,
    "material_delta_e_real": 37.62726844777205,
    "ycb_c5_passed": 4,
    "ycb_c5_total": 5,
    "lighting_scenes_passed": 9,
    "lighting_total_scenes": 9,
}
TWO_STATE_BASELINE = {
    "obj_at_25_full": 0.34444444444444444,
    "pair_at_10cm_full": 0.05759123805100816,
    "closed_coverage_fixed_denominator_percent": 47.912415341920315,
    "ocd_cm_full": 79.29250922750487,
    "delivered_arm_dinov3": 0.661369156758015,
}
REQUIRED_DELTA_FIELDS = [
    "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
    "closed_coverage_fixed_denominator_percent", "delivered_arm_dinov3",
    "measurement_residual_share",
]
PRIOR_MECHANISMS = [
    {"id": "P15_P1", "mechanism": "观测统计指纹（分配消歧）", "verdict": "已实现未采纳"},
    {"id": "P15_P2", "mechanism": "中心精度回收（重查/支撑/双开）", "verdict": "回退"},
    {"id": "P15_P3", "mechanism": "覆盖/邻接护栏重试", "verdict": "回退"},
    {"id": "P16_P1", "mechanism": "相机校正联合拟合（±2°/3cm）", "verdict": "已实现未采纳"},
    {"id": "P16_P2", "mechanism": "拟合链补全（重拟合/加宽/hinge）", "verdict": "已实现未采纳"},
    {"id": "P16_P3", "mechanism": "问题发现（shape discovery/escapes/camera check）", "verdict": "已实现未采纳"},
    {"id": "P16_P4", "mechanism": "测量模式（horizontal top/repeated kind）", "verdict": "已实现未采纳"},
    {"id": "P17_P1", "mechanism": "身份绑定重建", "verdict": "机制类死亡"},
    {"id": "P17_P2a", "mechanism": "局部位姿精修（±0.2 m/±20°）", "verdict": "已实现未采纳"},
    {"id": "P17_P2b", "mechanism": "重对应/重定位", "verdict": "已实现未采纳"},
    {"id": "P17_P3b", "mechanism": "几何丰富度创作（Blender 原生）", "verdict": "已实现未采纳"},
    {"id": "P18_P1_P2_P3", "mechanism": "几何重建+补全+程序归纳（观测约束）", "verdict": "已实现未采纳"},
]
P18_EVIDENCE_SOURCES = {
    "tools/phase18/gap_budget.py": str(ROOT / "tools/phase18/gap_budget.py"),
    "tools/phase18/mask_clean_probe.py": str(ROOT / "tools/phase18/mask_clean_probe.py"),
    "tools/phase18/arm2_identity_check.py": str(ROOT / "tools/phase18/arm2_identity_check.py"),
    "runs_p18/p0/gap_budget.json": str(P18_P0 / "gap_budget.json"),
    "runs_p18/p0/mask_clean_probe.json": str(P18_P0 / "mask_clean_probe.json"),
    "runs_p18/p0/arm2_identity_check.json": str(P18_P0 / "arm2_identity_check.json"),
    "runs_p18/p0/attribution_disambiguation.json": str(P18_P0 / "attribution_disambiguation.json"),
    "runs_p18/p0/extent_attribution.json": str(P18_P0 / "extent_attribution.json"),
    "runs_p18/p0/oracle_arm_audit.json": str(P18_P0 / "oracle_arm_audit.json"),
}
P19_P0_EVIDENCE = [
    "clean_chain.json", "arm2_decomposition.json", "bleed_pairs.json",
    "prompt_audit.json", "prompt_sensitivity.json", "cleaning_baselines.json",
    "zero_visible_point_objects.json", "specs.json", "bridge_table.json",
    "off_arm_reproduction.json", "cp0_decision.json", "no_plan_link_rows.json",
]


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _derive_ranges(n_dest: int) -> dict[str, Any]:
    def _rng(lo: float, hi: float) -> list[int]:
        return [int(math.floor(lo)), int(math.ceil(hi))]

    p2 = _rng(0.5 * n_dest, 0.8 * n_dest) if n_dest > 0 else [0, 0]
    sum_lo = 0 + p2[0] + 0
    sum_hi = 3 + p2[1] + 2
    disc = _rng(0.7 * sum_lo, 0.8 * sum_hi)
    return {
        "p2_obj_gain_range": p2,
        "combo_sum_range": [sum_lo, sum_hi],
        "combo_discounted_range": disc,
        "combo_obj_gain_range_discounted": disc,
        "obj_value_range": [(31 + disc[0]) / 90.0,
                            (31 + disc[1]) / 90.0],
    }


def _zero_visible_objects() -> dict[str, Any]:
    import numpy as np
    rows = []
    for scene in SCENES:
        pmap = plan_map(scene)
        for oid in sorted(pmap):
            md = OFF_ARM / scene / "objects" / oid / "evidence" / "mask"
            n_views = 0
            n_nonempty = 0
            pixels = 0
            if md.is_dir():
                for mp in sorted(md.glob("*.npy")):
                    n_views += 1
                    try:
                        m = np.load(mp)
                    except (OSError, ValueError):
                        continue
                    c = int(m.sum())
                    pixels += c
                    if c > 0:
                        n_nonempty += 1
            if n_nonempty == 0:
                rows.append({
                    "scene_id": scene, "object_id": oid,
                    "category": (pmap[oid] or {}).get("category"),
                    "n_views": n_views,
                    "n_nonempty_mask_views": n_nonempty,
                    "total_mask_pixels": pixels,
                })
    return {
        "stage": "phase19_p0_zero_visible_point_objects",
        "generated_at": _now(),
        "definition": ("plan objects whose runtime SAM evidence masks have "
                       "zero non-empty views (nonempty mask views == 0)"),
        "source": str(OFF_ARM),
        "n_objects": len(rows),
        "objects": rows,
    }


def _specs_payload(evidence_hashes: dict[str, str],
                   p0_results: dict[str, Any]) -> dict[str, Any]:
    return {
        "stage": "phase19_p0_specs",
        "generated_at": _now(),
        "definitions_frozen_by": "p2s_design 2026-12-27 (docs/phase19/specs.md)",
        "clean_chain": {
            "mapping_rule": (
                "mapping0=_plan_to_gt_mapping; exclude flaw_1 runtime-mask "
                "fallback plan ids (11) U flaw_2 shared-GT-mask plan ids (37 "
                "objects / 16 groups); m1={(p,g): p not in exclude and g not "
                "in exclude}; enforce 1:1"),
            "exclude_sources": [
                "runs_p18/p0/oracle_arm_audit.json::flaw_1_runtime_mask_fallback",
                "runs_p18/p0/oracle_arm_audit.json::flaw_2_shared_gt_masks"],
            "one_to_one_tiebreak": (
                "keep min |box_center(p)-gt_center(g)| (ties by p id); box "
                "centre source = runs_p12/p2 delivered boxes via "
                "predicted_object_boxes+transform_box (same as mapping); "
                "discarded rows recorded multi_mapped_excluded"),
            "good_evidence_definition": (
                "ARM1 method: 5/95 robust box centre of GT visible points "
                "(GT depth back-projection into GT boxes) within "
                "max(0.25*GT diagonal, 0.10 m)"),
            "chain_levels": {
                "measurement": "oracle_p1 facts bbox centre via alignment",
                "delivery": "oracle_perception delivered pose centre via "
                            "predicted_object_boxes+transform_box"},
            "n_dest_definition": "good AND NOT delivery_pass (delivery level, primary)",
            "n_dest_measured_definition": "good AND NOT measurement_pass (auxiliary)",
            "displacement_stats": "|chain_center - simple_center| median/mean/p90",
            "scenario_thresholds": {"alpha": 5, "beta": 1,
                                    "middle_band": [2, 4]},
            "residual_center_bucket": {
                "source": "runs_p18/p0/extent_attribution.json bucket=='center'",
                "rule": "filter 26 center rows through clean linkage key set",
                "threshold": 8,
            },
        },
        "arm2_identity_check": {
            "source": "runs_p18/p0/arm2_identity_check.json",
            "command": "tools/run.sh python tools/phase18/arm2_identity_check.py",
            "fields": ["stage", "generated_at", "command", "identity_paired",
                       "assignment_based", "differing_gt_count", "rows"],
            "note": ("authorized P0 generation of the missing P18 evidence "
                     "JSON; sha256 attached to p0_freeze"),
        },
        "arm2_decomposition": {
            "source": "tools/phase19/arm2_decomposition.py",
            "output": "runs_p19/p0/arm2_decomposition.json",
            "arm2": "runtime SAM masks + GT depth/GT cameras + 5/95 robust "
                    "simple box (>=32 points) + frozen semantic_v2 assignment "
                    "+ Obj@25%",
            "bucket_priority": [
                "no_plan_link", "empty_mask", "same_class_bleed",
                "cross_class_bleed", "low_recall", "non_bleed_centroid_offset",
                "other"],
            "thresholds": {
                "low_recall_pixel_or_view_ratio_lt": 0.5,
                "cross_class_contamination_fraction_ge": 0.25,
                "same_class_bleed_pair_iou_gt": 0.25},
            "sensitivity_columns": [
                "pure_sam_nonempty_views",
                "empty_view_fallback_depth_region"],
        },
        "bleed_pairs": {
            "voxel_m": 0.02,
            "iou_threshold": 0.25,
            "adjacency_m": 1.5,
            "category_table": "frozen _category_compatible both directions",
            "point_cloud": "runtime SAM masks + GT depth + GT cameras",
            "metrics": ["voxel_iou (primary)", "containment (secondary)"],
            "pair_set": "unordered pairs of distinct plan objects with a "
                        "plan->GT mapping (same-GT shared pairs included and "
                        "flagged shared_gt_mapping)",
            "cross_class_pairs": "listed separately, no gate",
        },
        "prompt_audit": {
            "anchor_pattern": (
                "(neighbor category word | neighbor id word | unique anchor "
                "noun) + direction phrase within 4 tokens; both prompts must "
                "contain a relative anchor phrase"),
            "wordlist": ["left of", "right of", "above", "below",
                         "on top of", "under", "in front of", "behind",
                         "next to", "adjacent to"],
            "standalone_words_not_counted": ["upper", "lower", "left",
                                             "right", "red", "dark", "light",
                                             "side", "base", "wall"],
            "no_prompt": "missing/empty segmentation_prompt not disambiguated",
            "denominator": "bleed pairs (same-class adjacent, voxel IoU > 0.25)",
            "threshold": 0.5,
        },
        "prompt_sensitivity": {
            "scenes": ["robocasa_layout05_style05",
                       "robocasa_layout02_style01"],
            "n_pairs": 4,
            "pairs": [
                ["robocasa_layout05_style05", "range_side_cabinet_run",
                 "return_cabinet_run"],
                ["robocasa_layout05_style05", "range_side_cabinet_run",
                 "sink_side_cabinet_run"],
                ["robocasa_layout05_style05", "return_cabinet_run",
                 "sink_side_cabinet_run"],
                ["robocasa_layout02_style01", "cooktop_and_hood",
                 "rear_base_cabinets"]],
            "change_cloud_iou": 0.90,
            "change_view_delta": 2,
            "unresponsive_view_iou": 0.99,
            "crossview_consistency_min": 0.80,
            "new_prompt_style": "view-stable object-anchored positive phrase; "
                                "stable appliance anchor; no negation; no "
                                "image direction words",
            "prompt_rule_v2": {
                "phrase_first_max_words": 8,
                "visible_attribute_plus_stable_appliance_anchor": True,
                "avoid_long_compound_spatial_clauses": True,
                "negation_forbidden": True,
                "image_direction_words_forbidden": True,
                "positioning": "probe wording is an in-sample schema "
                               "validation, not the P1 prompt set",
            },
            "p1_prompt_source": "planning call under frozen principles",
            "recall_gate_definition": {
                "metric": "evaluation-side GT visible surface coverage: "
                          "fraction of GT visible points covered by SAM mask "
                          "2 cm nearest-neighbour coverage",
                "neighbor_radius_m": 0.02,
                "require_per_object": "recall_new >= recall_old",
                "nonempty_mask_views_ratio": "disclose_only_not_a_gate",
            },
            "cleaning_sealed": {
                "sealed_as_probe": True,
                "best_gain_objects_arm2": 5,
                "best_gain_objects_arm3": 4,
                "cross_view_majority_negative": "arm2 17/90 (-3), arm3 9/90 (-10)",
                "optional_later_postprocess_candidate": "neighbor_mask_subtract",
            },
            "p1_expectation_scope": {
                "arm2_failures_total": 70,
                "no_plan_link_true_coverage_gap": 31,
                "mask_lever_failures": 39,
                "mask_lever_buckets": {
                    "empty_mask": 1, "same_class_bleed": 7,
                    "cross_class_bleed": 9, "low_recall": 16,
                    "non_bleed_centroid_offset": 6, "other": 0},
            },
            "final_prompts": {
                "robocasa_layout05_style05::sink_side_cabinet_run":
                    "the sink cabinet run",
                "robocasa_layout05_style05::range_side_cabinet_run":
                    "the cabinet run with the light countertop beside the range",
                "robocasa_layout05_style05::return_cabinet_run":
                    "cabinets under the blue countertop next to the kitchen range",
                "robocasa_layout02_style01::cooktop_and_hood":
                    "the cooktop beneath the wall-mounted range hood on the rear countertop",
                "robocasa_layout02_style01::rear_base_cabinets":
                    "cabinets under the rear countertop",
            },
        },
        "cleaning_baselines": {
            "source": "tools/phase19/cleaning_baselines.py",
            "output": "runs_p19/p0/cleaning_baselines.json",
            "directions": ["cross_view_majority", "neighbor_mask_subtract",
                           "connected_components", "depth_edges",
                           "color_clustering"],
            "reference_variants": ["raw", "consensus_crop", "depth_gate"],
            "params": {"voxel_m": 0.02, "depth_edge_grad_m": 0.05,
                       "cc_min_fraction_largest": 0.05, "color_k": 3,
                       "color_keep_rgb_distance": 60.0,
                       "color_iters": 10},
            "status": "probe only, not a mechanism; sealing decision CP0",
        },
        "trust_proxy": {
            "formula": (
                "trust(o) = (nonempty_mask_views >= 3) AND (median pairwise "
                "reprojection IoU of nonempty views >= 0.6) AND (runtime "
                "projected convex-hull mask pixel fraction >= 0.5)"),
            "thresholds": {"nonempty_views_min": 3,
                           "reprojection_iou_median_min": 0.6,
                           "hull_mask_fraction_min": 0.5},
            "runtime_evidence_only": True,
            "eval_side_gt_visible_rate_audit_only": True,
            "misjudgment": {
                "fp_rate_definition": "|bad judged trust| / |bad|",
                "fn_rate_definition": "|good judged untrust| / |good|",
                "each_max": 0.20,
                "good_definition_eval": "GT visible rate V >= 0.4 AND GT box "
                                        "centre error <= Obj@25 tolerance",
            },
        },
        "gt_free_markers": ["scenes_p8/_gt", "gt_objects", "gt_cameras",
                            "gt_scene", "fixture_boxes", "ground_truth"],
        "prior_mechanisms_not_reopened": PRIOR_MECHANISMS,
        "evidence_jsons": evidence_hashes,
        "archive_override": {
            "recorded_at": "2026-12-27",
            "user_instruction": (
                "执行~/robot/pixel2sim_phase19_plan.md, 需要决策的地方全都按"
                "Plan建议的来。"),
            "plan_recorded_directive": (
                "用户 2026-12-27 明示指令（「缩小差距，新底座可接受」并要求"
                "编写本计划）"),
            "p18_record_not_rewritten": True,
            "p18_recommendations_path": str(
                RUNS_P18 / "p5" / "phase19_recommendations.json"),
            "p18_recommendations_sha256": sha(
                RUNS_P18 / "p5" / "phase19_recommendations.json"),
            "p18_archive_trigger_met": bool(
                (read_json(RUNS_P18 / "p5" /
                           "phase19_recommendations.json").get("archive") or {})
                .get("trigger_met")),
        },
        "p0_results": p0_results,
    }


def _bridge_table(p0_results: dict[str, Any]) -> dict[str, Any]:
    n_dest = int(p0_results["N_dest"])
    alpha = _derive_ranges(n_dest)
    beta = {"p2_obj_gain_range": [0, 0], "combo_sum_range": [0, 5],
            "combo_discounted_range": [0, 4],
            "combo_obj_gain_range_discounted": [0, 4],
            "obj_value_range": [31 / 90.0, 35 / 90.0]}
    if n_dest >= 5:
        scenario = "scenario_alpha"
    elif n_dest <= 1:
        scenario = "scenario_beta"
    else:
        scenario = "middle_band"
    return {
        "stage": "phase19_p0_bridge_table",
        "generated_at": _now(),
        "plan": "phase19_plan_v2",
        "preregistered_in_plan": True,
        "formula": {
            "p2_expectation": "N_dest * [0.5, 0.8]",
            "p1_range": [0, 3],
            "p3_range": [0, 2],
            "combo_sum": "P1 + P2 + P3",
            "discount": [0.7, 0.8],
            "rounding": "object counts: lower floor, upper ceil",
            "per_object": round(1 / 90.0, 8),
            "base_passed": 31,
            "gt_objects_total": 90,
            "tier_gain_objects": 7,
            "tier_obj": 38 / 90.0,
            "non_additive": "组合区间用 [0.7,0.8] 折扣派生；禁止求和外推",
        },
        "scenario_selection": {
            "rule": "N_dest >= 5 -> scenario_alpha; N_dest <= 1 -> "
                    "scenario_beta; 2-4 -> middle_band (formula by N_dest; "
                    "both scenario intervals disclosed)",
            "n_dest_primary": n_dest,
            "n_dest_measured_aux": int(p0_results["N_dest_measured"]),
            "selected": scenario,
            "selected_by": "P0-3 clean_chain diagnosis (pre-registered)",
        },
        "scenarios": {
            "scenario_alpha": {
                "trigger": "N_dest >= 5", "selected": scenario == "scenario_alpha",
                "n_dest_observed": n_dest,
                **alpha,
            },
            "scenario_beta": {
                "trigger": "N_dest <= 1", "selected": scenario == "scenario_beta",
                "p2_absent": True,
                **beta,
            },
            "middle_band": {
                "trigger": "2 <= N_dest <= 4",
                "selected": scenario == "middle_band",
                "rule": "P2 interval substituted by N_dest*[0.5,0.8]; both "
                        "scenario intervals disclosed; formula unchanged",
                **({"observed_n_dest": n_dest} if scenario == "middle_band"
                   else {}),
            },
        },
        "mechanisms": {
            "P1_prompt_regen": {
                "acceptance": "F1",
                "target": "mask three gates + recall + Obj",
                "prereg_obj_gain_range": [0, 3],
                "upper_bound_obj": 34 / 90.0,
                "upper_bound_note": "oracle delivery bound with chain "
                                    "unchanged (31 -> 34 / 90 = 0.3778)",
                "bleed_pair_reduction_range": [0.5, 0.8],
                "failure": "any of three gates/recall fails -> mechanism "
                           "unmet; guardrail degrade -> rollback",
            },
            "P2_evidence_adaptive_chain": {
                "acceptance": "F2",
                "conditional_on": "P0-3 clean diagnosis",
                "expectation": "N_dest * [0.5, 0.8]",
                "n_dest_substituted": n_dest,
                "p2_obj_gain_range": alpha["p2_obj_gain_range"],
                "failure": "misjudgment rate either direction > 0.20 -> "
                           "rollback; guardrail degrade -> rollback",
            },
            "P3_residual_completion": {
                "acceptance": "F3",
                "conditional": True,
                "trigger": "P1/P2 adopted AND residual_center_bucket >= 8",
                "residual_center_bucket": p0_results["residual_center_bucket"],
                "trigger_armed": bool(
                    p0_results["residual_center_bucket"] >= 8),
                "zero_visible_object_count": p0_results[
                    "zero_visible_object_count"],
                "prereg_obj_gain_range": [0, 2],
                "prior_source": "fixture_priors (GT-free)",
                "anti_inflation": {
                    "visible_surface_reprojection_iou_min": 0.90,
                    "area_growth_max": 1.5,
                    "hidden_inner_shell": 0,
                    "duplicate_faces": 0,
                    "self_intersections": 0,
                    "completion_fraction_max_per_object": 0.35,
                },
            },
            "combination": {
                "selected_scenario": scenario,
                "selected_ranges": alpha if scenario == "scenario_alpha"
                else beta,
                "tier_line_objects": 7,
                "tier_line_obj": 38 / 90.0,
            },
        },
        "cp0_evidence": p0_results.get("cp0_branch_conditions"),
        "residual_source": {
            "arm2_failures_total":
                p0_results["arm2_decomposition"]["arm2_failures"],
            "no_plan_link_structural_residual":
                p0_results["arm2_decomposition"][
                    "no_plan_link_arm2_failures"],
            "mask_lever_failures":
                p0_results["arm2_decomposition"]["mask_lever_failures"],
            "mask_lever_buckets":
                p0_results["arm2_decomposition"]["mask_lever_buckets"],
            "chain_lever_n_dest": p0_results["N_dest"],
            "no_plan_link_appendix": "runs_p19/p0/no_plan_link_rows.json",
            "note": ("three-column expectation: mask 39 / chain N_dest 14 / "
                     "structural residual 31"),
        },
        "prompt_rule_v2": {
            "phrase_first_max_words": 8,
            "visible_attribute_plus_stable_appliance_anchor": True,
            "avoid_long_compound_spatial_clauses": True,
            "negation_forbidden": True,
            "image_direction_words_forbidden": True,
        },
        "recall_gate_v2": {
            "metric": "evaluation-side GT visible surface coverage (2 cm "
                      "nearest-neighbour coverage of GT visible points by "
                      "SAM mask)",
            "require_per_object": "recall_new >= recall_old",
            "nonempty_mask_views_ratio": "disclose_only_not_a_gate",
        },
        "cleaning_baselines_sealed": {
            "sealed_as_probe": True,
            "best_gain_objects_arm2": 5,
            "best_gain_objects_arm3": 4,
            "cross_view_majority_harmful": "arm2 17/90 (-3), arm3 9/90 (-10)",
            "optional_later_postprocess_candidate": "neighbor_mask_subtract",
        },
        "amendment_A5_consistency": {
            "definition": (
                "occlusion-aware reprojection precision: consistency(A->B) = "
                "|{p in pts(A): p visible in B (|z-depth_B(pi)|<=0.03 m) and "
                "pi(p) in mask(B)}| / |{p in pts(A): p visible in B}|; "
                "ordered pairs, denominator visible points >=32; object = "
                "median over qualifying ordered pairs"),
            "thresholds_unchanged": {"cross_view_consistency": 0.80,
                                     "trust_reprojection": 0.6},
            "visibility_depth_tol_m": 0.03,
            "min_visible_points_per_ordered_pair": 32,
            "eligible_denominator": {
                "rule": "GT visible views >=2 AND visible rate V >=0.2",
                "noneligible_excluded_from_f1_gate_ratios": True,
                "no_gt_counterpart_excluded": True,
            },
            "recompute": {
                "P0_5_consistency_old_range": [0.1, 0.3],
                "P0_5_consistency_new_range": [0.93, 0.99],
                "CP0b_consistency_old_median": 0.04611565738835323,
                "CP0b_consistency_new_median": 0.6498026027196958,
                "CP0b_pass_consistency_old": 0.0,
                "CP0b_pass_consistency_new": 0.5,
                "CP0b_max_pass": 0.6,
                "CP0b_passed": True,
            },
        },
        "amendment_A6_p1_disclosures": {
            "raw_orig_guard_anchor_m": 0.7612691532318121,
            "raw_orig_guard_anchor_note": (
                "clean_chain |measurement-simple| median (raw->refined "
                "displacement scale); replaces 0.099/0.3 m misfit anchor"),
            "size_shift_stratified_required": True,
            "delta_direction_sanity_warning_threshold": 0.5,
            "application_fidelity_required": True,
        },
    }


def _cp0_decision(p0_results: dict[str, Any]) -> dict[str, Any]:
    c = p0_results["cp0_branch_conditions"]
    if c["bleed_pairs_ge_8"] and c["prompt_undisambiguated_ge_0.5"] \
            and c["prompt_sensitivity_variable"]:
        branch = "A"
    elif c["bleed_pairs_ge_8"] and (
            (not c["prompt_undisambiguated_ge_0.5"])
            or c["sam3_unresponsive"]):
        branch = "B"
    else:
        branch = "C"
    return {
        "stage": "phase19_p0_cp0_decision",
        "generated_at": _now(),
        "branch_rule": (
            "A: bleed pairs (same-class adjacent 2cm voxel IoU>0.25) >= 8 AND "
            "their prompt pairs lack relative disambiguation >= 50% AND "
            "prompt_sensitivity variable; B: bleed holds but prompts already "
            "discriminative OR SAM3 unresponsive; C: bleed pairs < 8"),
        "conditions": c,
        "branch": branch,
        "action": ("execute P1/P2 (scenario per P0-3)" if branch == "A"
                   else ("stop and report user (archive / change segmentation "
                         "model)" if branch == "B"
                         else "stop and report design session (premise "
                              "re-examination)")),
        "prompt_risk_disclosure": c.get("control_pair_degraded_note"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.parse_args(argv)
    P0_OUT.mkdir(parents=True, exist_ok=True)
    copied = {}
    for name, expected in COPIED_FILES.items():
        src = P18_P0 / name
        dst = P0_OUT / name
        if not src.exists():
            raise SystemExit(f"missing P18 artifact {src}")
        if dst.exists() and sha(dst) == expected:
            pass
        elif sha(src) == expected:
            shutil.copy2(src, dst)
        else:
            raise SystemExit(f"hash mismatch for {src}: {sha(src)} != {expected}")
        if sha(dst) != expected:
            raise SystemExit(f"copy hash mismatch {dst}")
        copied[name] = {"source": str(src), "sha256": sha(dst)}

    inst = read_json(P0_OUT / "instrument_hash.json")
    if inst.get("combined_sha256") != INSTRUMENT_COMBINED_SHA256:
        raise SystemExit("instrument combined sha256 mismatch")

    zero = _zero_visible_objects()
    write_json(P0_OUT / "zero_visible_point_objects.json", zero)

    clean = read_json(P0_OUT / "clean_chain.json")
    arm2 = read_json(P0_OUT / "arm2_decomposition.json")
    bleed = read_json(P0_OUT / "bleed_pairs.json")
    paudit = read_json(P0_OUT / "prompt_audit.json")
    psens = read_json(P0_OUT / "prompt_sensitivity.json")
    cb = read_json(P0_OUT / "cleaning_baselines.json")
    if not all((clean, arm2, bleed, paudit, psens, cb)):
        raise SystemExit("P0 diagnostics missing; run them first")
    cs = clean["summary"]
    bs = bleed["summary"]
    as_ = paudit["summary"]
    pss = psens["summary"]
    ab = arm2["summary"]
    control_detail = pss.get("control_pairs_detail") or []
    control_degraded = bool(pss.get("control_pairs_degraded"))

    p0_results = {
        "clean_linked": cs["n_clean_linked"],
        "good_evidence": cs["n_good_evidence_on_clean"],
        "N_dest": cs["N_dest"],
        "N_dest_measured": cs["N_dest_measured"],
        "scenario": cs["scenario"],
        "displacement_delivery_vs_simple_m":
            cs["displacement_delivery_vs_simple_m"],
        "displacement_measurement_vs_simple_m":
            cs["displacement_measurement_vs_simple_m"],
        "residual_center_bucket":
            cs["residual_center_bucket"]["n_after_clean_linkage"],
        "zero_visible_object_count": zero["n_objects"],
        "bleed_pairs": {
            "n_adjacent_pairs": bs["n_adjacent_pairs"],
            "n_same_class_adjacent_pairs": bs["n_same_class_adjacent_pairs"],
            "n_cross_class_adjacent_pairs": bs["n_cross_class_adjacent_pairs"],
            "n_bleed_pairs": bs["n_bleed_pairs"],
            "per_scene_n_bleed": {
                s: v["n_bleed_pairs"] for s, v in bs["per_scene"].items()},
            "same_class_iou_stats": bs["same_class_iou_stats"],
        },
        "prompt_audit": {
            "n_bleed_pairs": as_["n_bleed_pairs"],
            "n_disambiguated": as_["n_disambiguated"],
            "n_undisambiguated": as_["n_undisambiguated"],
            "undisambiguated_ratio": as_["undisambiguated_ratio"],
            "branch_A_prompt_condition": as_["branch_A_prompt_condition"],
        },
        "prompt_sensitivity": {
            "responsive": pss["responsive"],
            "sam3_unresponsive": pss["sam3_unresponsive"],
            "variable_pairs": pss["variable_pairs"],
            "variable_and_gate_improved_pairs":
                pss["variable_and_gate_improved_pairs"],
            "branch_A_probe_condition": pss["branch_A_probe_condition"],
            "control_pairs_degraded": pss.get("control_pairs_degraded"),
            "per_pair": [{
                "scene_id": r["scene_id"], "pair": r["pair"],
                "pair_type": r["pair_type"],
                "old_pair_voxel_iou": r["old_pair_voxel_iou"],
                "new_pair_voxel_iou": r["new_pair_voxel_iou"],
                "bleed_gate_improved": r["bleed_gate_improved"],
                "cross_view_consistency_improved":
                    r["cross_view_consistency_improved"],
                "recall_gate_improved": r["recall_gate_improved"],
                "degraded": r["degraded"],
            } for r in psens["pairs"]],
        },
        "arm2_decomposition": {
            "arm1_good": ab["arm1_good"],
            "arm2_passed": ab["arm2_passed"],
            "arm2_failures": ab["arm2_failures"],
            "all_fail_buckets":
                ab["decomposition_all_arm2_failures"]["buckets"],
            "arm1good_arm2fail_buckets":
                ab["decomposition_arm1_good_arm2_fail"]["buckets"],
            "no_plan_link_arm2_failures":
                ab["decomposition_all_arm2_failures"]["buckets"][
                    "no_plan_link"],
            "mask_lever_failures": (
                ab["arm2_failures"]
                - ab["decomposition_all_arm2_failures"]["buckets"][
                    "no_plan_link"]),
            "mask_lever_buckets": {
                k: v for k, v in
                ab["decomposition_all_arm2_failures"]["buckets"].items()
                if k != "no_plan_link"},
            "sensitivity": {
                k: {"passed": v["passed"], "obj_at_25": v["obj_at_25"]}
                for k, v in ab["sensitivity_columns"].items()},
        },
        "cleaning_baselines": {
            "arm2": {k: {"passed": v["passed"],
                         "obj_at_25": v["obj_at_25"]}
                     for k, v in cb["results"]["arm2"]["summary"].items()},
            "arm3": {k: {"passed": v["passed"],
                         "obj_at_25": v["obj_at_25"]}
                     for k, v in cb["results"]["arm3"]["summary"].items()},
            "best_arm2": cb["sealing"]["best_arm2"],
            "best_arm3": cb["sealing"]["best_arm3"],
        },
        "cp0_branch_conditions": {
            "bleed_pairs_ge_8": bool(bs["n_bleed_pairs"] >= 8),
            "bleed_pair_count": bs["n_bleed_pairs"],
            "bleed_pair_threshold": 8,
            "prompt_undisambiguated_ge_0.5": bool(
                as_["branch_A_prompt_condition"]),
            "prompt_undisambiguated_ratio": as_["undisambiguated_ratio"],
            "prompt_sensitivity_variable": bool(
                pss["branch_A_probe_condition"]),
            "sam3_unresponsive": bool(pss["sam3_unresponsive"]),
            "control_pair_bleed_degraded": control_degraded,
            "control_pair_detail": control_detail,
            "control_pair_degraded_note": (
                "layout02 control pair cooktop_and_hood/rear_base_cabinets: "
                "pair 2cm voxel IoU 0.003 -> 0.025 (prompt-risk disclosed; "
                "recall and cooktop cross-view consistency improved)"),
            "layout02_bleed_pairs": bs["per_scene"][
                "robocasa_layout02_style01"]["n_bleed_pairs"],
            "layout05_bleed_pairs": bs["per_scene"][
                "robocasa_layout05_style05"]["n_bleed_pairs"],
        },
    }

    baseline = {
        "stage": "phase19_p0_baseline",
        "generated_at": _now(),
        "baseline_source_commit": BASELINE_SOURCE_COMMIT,
        "off_arm": str(OFF_ARM),
        "instrument": {
            "assignment_primary": "semantic_v2",
            "alignment_primary": "umeyama",
            "combined_sha256": inst.get("combined_sha256"),
            "expected_combined_sha256": INSTRUMENT_COMBINED_SHA256,
            "zero_switch": True,
        },
        **BASELINE,
        "two_state_baseline": TWO_STATE_BASELINE,
        "required_delta_fields": REQUIRED_DELTA_FIELDS,
    }
    write_json(P0_OUT / "baseline.json", baseline)

    bridge = _bridge_table(p0_results)
    write_json(P0_OUT / "bridge_table.json", bridge)
    cp0 = _cp0_decision(p0_results)
    write_json(P0_OUT / "cp0_decision.json", cp0)

    evidence_hashes = {}
    for key, path in P18_EVIDENCE_SOURCES.items():
        p = Path(path)
        if not p.exists():
            raise SystemExit(f"missing evidence source {p}")
        evidence_hashes[key] = sha(p)
    for name in P19_P0_EVIDENCE:
        p = P0_OUT / name
        if p.exists():
            evidence_hashes[f"runs_p19/p0/{name}"] = sha(p)
    # ensure the baseline itself is hashed too
    evidence_hashes["runs_p19/p0/baseline.json"] = sha(P0_OUT / "baseline.json")

    specs = _specs_payload(evidence_hashes, p0_results)
    write_json(P0_OUT / "specs.json", specs)

    index = {
        "stage": "phase19_p0_baseline_index",
        "generated_at": _now(),
        "copied": copied,
        "instrument_combined_sha256": inst.get("combined_sha256"),
        "instrument_hash_matches_frozen": (
            inst.get("combined_sha256") == INSTRUMENT_COMBINED_SHA256),
        "baseline_source_commit": BASELINE_SOURCE_COMMIT,
        "specs_sha256": sha(P0_OUT / "specs.json"),
        "bridge_table_sha256": sha(P0_OUT / "bridge_table.json"),
        "cp0_branch": cp0["branch"],
        "p0_results": p0_results,
    }
    write_json(P0_OUT / "p0_baseline.json", index)
    print("WROTE P0 baseline/specs/bridge_table/cp0_decision")
    print(json.dumps({
        "copied": list(copied),
        "cp0_branch": cp0["branch"],
        "N_dest": p0_results["N_dest"],
        "scenario": p0_results["scenario"],
        "bleed_pairs": p0_results["bleed_pairs"]["n_bleed_pairs"],
        "prompt_ratio": p0_results["prompt_audit"]["undisambiguated_ratio"],
        "prompt_condition": p0_results[
            "prompt_sensitivity"]["branch_A_probe_condition"],
        "zero_visible_objects": zero["n_objects"],
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
