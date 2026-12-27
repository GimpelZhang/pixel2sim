#!/usr/bin/env python3
"""Phase 18 P0: freeze baseline artifacts, bridge table and specs.

Writes ``/mnt/E/pixel2sim/runs_p18/p0``:
  * matched_set_frozen.json / gt_composites_frozen.json (reused verbatim from
    runs_p17/p0 with sha256 checks);
  * instrument_hash.json (frozen instrument, zero switch);
  * baseline.json (Phase 17 terminal values, commit 635156c);
  * bridge_table.json (three sensitivity rows: loose union / strict cond2 /
    causal extent-limited & centre-biased; formulas frozen);
  * specs.json (machine-readable P1/P2/P3 contracts + gate numbers);
  * p0_baseline.json (index).

    tools/run.sh python tools/phase18/p0_baseline.py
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
DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P17 = DATA_ROOT / "runs_p17"
RUNS_P18 = DATA_ROOT / "runs_p18"
P0_OUT = RUNS_P18 / "p0"
P17_P0 = RUNS_P17 / "p0"

INSTRUMENT_COMBINED_SHA256 = (
    "5d4983dc8a8cc1971c2346caef8e8924cc4ec72290fa8050b5ec5b572d26d181")
BASELINE_SOURCE_COMMIT = "635156c"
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


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _derive(n_extent: int) -> dict[str, Any]:
    r_lo = math.floor(0.4 * n_extent)
    r_hi = math.ceil(0.6 * n_extent)
    combo_lo = r_lo + 0 - 2
    combo_hi = r_hi + 3 - 0
    return {
        "n_extent": int(n_extent),
        "r_extent_range": [r_lo, r_hi],
        "r_extent_obj_value_range": [
            round((31 + r_lo) / 90.0, 6), round((31 + r_hi) / 90.0, 6)],
        "combo_obj_gain_range": [combo_lo, combo_hi],
        "combo_obj_value_range": [
            round((31 + combo_lo) / 90.0, 6),
            round((31 + combo_hi) / 90.0, 6)],
        "branch": ("A" if n_extent >= 20 else ("B" if n_extent >= 11 else "S3")),
    }


def build_bridge_table() -> dict[str, Any]:
    ext = _read(P0_OUT / "extent_attribution.json")
    sens = ext.get("sensitivity_disclosure") or {}
    loose_n = int(ext.get("n_extent", 0))
    strict_n = int(sens.get("strict_cond2_only", {}).get("n_extent", 0))
    causal_n = int(sens.get("causal_extent_limited_and_center_biased", {})
                   .get("n_extent", 0))
    cond1 = sens.get("cond1_only_breakdown") or {}
    return {
        "stage": "phase18_p0_bridge_table",
        "generated_at": _now(),
        "plan": "phase18_plan_v2",
        "formula": {
            "p_extent": [0.4, 0.6],
            "p_assign": [0.2, 0.35],
            "r_p3": [0.0, 3.0],
            "overlap": [0.0, 2.0],
            "r_extent": "floor(0.4*N_extent) .. ceil(0.6*N_extent)",
            "combo_obj_gain": "R_extent + R_p3 - overlap",
            "rounding": "lower floor, upper ceil",
            "base_passed": 31,
            "gt_objects_total": 90,
            "tier_pass_objects": 7,
            "tier_obj": 0.422222,
        },
        "branch_selection": {
            "rule": "A: N_extent>=20; B: 11..19; S3: <11 (frozen formula = union ① or ②)",
            "selected_branch": ext.get("branch"),
            "selected_n_extent_frozen_union": loose_n,
            "cp0_go_no_go": ext.get("cp0_go_no_go"),
        },
        "sensitivity_rows": {
            "loose_union_frozen_formula": _derive(loose_n),
            "strict_cond2_unrecoverable_only": _derive(strict_n),
            "causal_extent_limited_and_visible_box_biased": _derive(causal_n),
            "causal_criterion1_only_visible_box_biased": (
                f"{cond1.get('n_center_error_exceeds_tolerance', 0)}/"
                f"{cond1.get('n', 0)}"),
            "n_assign": int(ext.get("n_assign", 0)),
            "n_cond_truncated": int(ext.get("n_cond_truncated", 0)),
            "n_cond_unrecoverable": int(ext.get("n_cond_unrecoverable", 0)),
        },
        "narrative": {
            "branch_selection": "frozen formula selects branch A (N_extent=43)",
            "expectation": (
                "strict/causal reading: criterion1-only visible-box bias = "
                "0/31 (<50%) -> expectation narrative follows branch-B / "
                "causal reading (Obj 0.3889-0.4333 / causal 0.3889-0.4111); "
                "headline must not cite only the loose 43 reading"),
            "P2_delivery_chain_conditional_trigger": (
                "enabled: three_way_error shows 22 objects with "
                "|measured-delivered|>0.2 m (>=10)"),
        },
        "mechanisms": {
            "P1_P2_extent_recovery": {
                "acceptance": "F1/F2",
                "task": "geometry reconstruction + facts from geometry",
                "target": "centre / exchange buckets + Obj",
                "prereg_obj_gain_range": [0.0, 0.36],
                "note": "derived by frozen formula; no summation extrapolation",
            },
            "P3_program_from_geometry": {
                "acceptance": "F3",
                "task": "program induction constrained by observations",
                "target": "coverage / DINO / Obj",
                "prereg_ranges": {
                    "coverage_pp": [8, 30],
                    "dinov3": [0.03, 0.12],
                    "obj": [0.0, 0.03],
                },
            },
        },
        "failure_criteria": {
            "guardrail": "any of five metrics worse than off-arm measured baseline -> rollback realized-not-adopted",
            "F1_positive_gates": "coverage A >= 0.70, coverage B >= 0.60, residual median <= 5 cm, completion <= 35%/object",
            "anti_inflation": "visible reprojection IoU >= 0.90, area growth <= 1.5x, hidden/duplicate/self-intersection = 0",
        },
        "attribution_disambiguation": {
            "source": str(P0_OUT / "attribution_disambiguation.json"),
            **(lambda d: {
                k: d.get(k) for k in (
                    "rows_total", "n_correctly_matched", "n_mismatched",
                    "correctly_matched_subset", "mismatched_subset",
                    "verdict")})(
                _read(P0_OUT / "attribution_disambiguation.json")),
            "note": ("sensitivity disclosure per p2s_design ruling: SAM mask "
                     "centroid error ~1 m in BOTH matched and mismatched "
                     "subsets -> mask quality/perception layer rather than "
                     "assignment-only; P1 expectation lowered; practical case "
                     "anchored on P2 delivery-chain repair (22 objects, "
                     "median |measured-delivered| 0.099 m)"),
        },
    }


def build_specs() -> dict[str, Any]:
    return {
        "stage": "phase18_p0_specs",
        "generated_at": _now(),
        "P1_instance_fusion": {
            "inputs": ["runtime SAM3 per-instance visible masks",
                       "MoGe depth (runtime)", "estimated cameras (runtime)"],
            "gt_free": True,
            "representation": {
                "type": "visibility_weighted_tsdf",
                "voxel_m": 0.02,
                "trunc_m": 0.05,
                "boundary_band_m": 0.5,
                "observed_depth_tol_m": 0.06,
                "smoothing_sigma_vox": 1.0,
                "interior_fill": "occluded interior behind visible surfaces negative; front free-space positive",
                "visibility_weight": "w_v = mask_pixel_area_v / sum(mask_pixel_area)",
            },
            "scale_alignment": {
                "method": "per-view cross-view median depth consistency correction",
                "limit": 0.02,
            },
            "camera_micro_correction": {
                "objective": "cross-view depth consistency only",
                "rotation_bound_deg": 1.0,
                "translation_bound_m": 0.015,
                "scale_fixed": True,
                "no_silhouette_term": True,
                "no_shape_term": True,
                "no_constant_term": True,
                "no_pose_term": True,
                "eval_side_camera_error_diagnostic": True,
                "rollback_on_degradation": True,
                "rollback_scope": "per view (centre or rotation error vs GT worsens -> revert view); fusion consistency worsens -> revert view",
            },
            "meshing": {
                "algorithm": "marching cubes (6-tetrahedra Kuhn decomposition isosurface)",
                "connected_component": "keep components >= 5% of largest component area (P18 CP0b bug-fix ruling 2026-12-27)",
                "completion_label": "face_completed (observed = face centroid reprojects onto valid masked depth within tolerance in >=1 view)",
                "completion_cap": {"max_completed_fraction": 0.30,
                                   "max_total_to_observed_area": 1.5,
                                   "gate_max_completion_fraction": 0.35},
            },
            "untrusted_wiring": (
                "empty masks / fusion failure / completion cap exceeded -> "
                "object marked untrusted and keeps original measurement; "
                "single-scene failure rate >30% -> segment unmet"),
            "gates": {
                "coverage_a_min": 0.70,
                "coverage_b_min": 0.60,
                "coverage_b_covered_threshold": 0.50,
                "reprojection_depth_residual_median_max_m": 0.05,
                "completion_fraction_max_per_object": 0.35,
                "area_growth_max": 1.5,
                "hidden_shell_count": 0,
                "duplicate_faces": 0,
                "self_intersections": 0,
                "visible_surface_reprojection_iou_min": 0.90,
            },
        },
        "P2_facts_from_geometry": {
            "source": "visibility-weighted AABB/OBB of reconstructed geometry",
            "fitted_facts": "harness-only fitted_facts chain (P16 infrastructure reused; P16 mechanism not reopened)",
            "conditional_delivery_chain_repair": {
                "trigger": "three_way_error delivery_damage_count>0.2m >= 10",
                "triggered": True,
                "rule": "off=base, on=base with existing facts correcting delivered pose",
                "independent_two_state": True,
            },
            "fact_source_consistency_audit": "no GT markers in runtime facts/reconstruction artifacts",
        },
        "P3_program_from_geometry": {
            "fit": "program S fitted to reconstructed geometry; CEM/Adam geometric loss "
                   "(Chamfer + multi-view silhouette IoU + depth residual; visibility weighted)",
            "materialization": "Blender materialization + twin parity (bbox <=5 mm, silhouette IoU >=0.97)",
            "anti_inflation": {
                "visible_surface_reprojection_iou_min": 0.90,
                "area_growth_max": 1.5,
                "hidden_inner_shell": 0,
                "duplicate_faces": 0,
                "self_intersections": 0,
                "completion_fraction_max": 0.35,
            },
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.parse_args(argv)
    P0_OUT.mkdir(parents=True, exist_ok=True)
    copied = {}
    for name in ("matched_set_frozen.json", "gt_composites_frozen.json",
                 "instrument_hash.json"):
        src = P17_P0 / name
        dst = P0_OUT / name
        if not dst.exists() or sha(dst) != sha(src):
            shutil.copy2(src, dst)
        copied[name] = {"source": str(src), "sha256": sha(dst),
                        "matches_phase17": sha(dst) == sha(src)}
    inst = _read(P0_OUT / "instrument_hash.json")
    baseline = {
        "stage": "phase18_p0_baseline",
        "generated_at": _now(),
        "baseline_source_commit": BASELINE_SOURCE_COMMIT,
        "off_arm": str(RUNS_P17 / "p0" / "off_arm_repaired"),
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
        "p17_verdicts": {"F1": False, "F2": False, "F3": False, "F4": True},
    }
    _write(P0_OUT / "baseline.json", baseline)
    table = build_bridge_table()
    _write(P0_OUT / "bridge_table.json", table)
    specs = build_specs()
    _write(P0_OUT / "specs.json", specs)
    index = {
        "stage": "phase18_p0_baseline_index",
        "generated_at": _now(),
        "copied": copied,
        "instrument_combined_sha256": inst.get("combined_sha256"),
        "instrument_hash_matches_frozen": (
            inst.get("combined_sha256") == INSTRUMENT_COMBINED_SHA256),
        "baseline_source_commit": BASELINE_SOURCE_COMMIT,
        "bridge_table_sha256": sha(P0_OUT / "bridge_table.json"),
        "specs_sha256": sha(P0_OUT / "specs.json"),
        "extent_attribution_present": (P0_OUT / "extent_attribution.json").exists(),
        "three_way_error_present": (P0_OUT / "three_way_error.json").exists(),
        "oracle_arm_audit_present": (P0_OUT / "oracle_arm_audit.json").exists(),
        "prototype_gate_present": (P0_OUT / "prototype_gate" /
                                   "prototype_gate.json").exists(),
    }
    _write(P0_OUT / "p0_baseline.json", index)
    print(json.dumps(index, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
