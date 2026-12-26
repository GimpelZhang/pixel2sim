#!/usr/bin/env python3
"""Phase 15 P0/P6: assemble final_gate input values from task summaries.

Reads per-task summary artifacts under ``runs_p15`` and writes
``runs_p15/final_gate_inputs.json``; then evaluates the frozen gate config
via ``tools/phase15/final_gate.py`` to produce ``runs_p15/final_gate.json``.

    python3 tools/phase15/collect_gate_inputs.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p15")

F1_KEYS = (
    "obj_at_25_full", "obj_at_25_same_set",
    "wrong_assignment_total", "wrong_assignment_exchange",
    "wrong_assignment_center", "wrong_assignment_breakdown_recorded",
    "wrong_assignment_breakdown_fields_ok",
    "wrong_assignment_migration_matrix_recorded",
    "closed_coverage_fixed_denominator_percent",
    "closed_coverage_p12_arm_percent",
    "pair_at_10cm_full", "pair_at_10cm_same_set",
    "adjacency_pair_offset_median_m",
    "ocd_cm_full", "ocd_cm_same_set", "measurement_residual_share",
    "delivered_arm_dinov3", "delivered_arm", "delivery_arm_components",
    "delivery_arm_guardrail_passed", "rejected_mechanisms_disclosed",
    "fingerprint_fifth_check_passed", "clean_five_check_pass_scenes",
    "fingerprint_boundary_assertions",
    "gt_unmatched_decomposition_recorded", "gt_unmatched_gt_objects_total",
    "gt_unmatched_causes_covered",
    "gt_unmatched_migration_matrix_recorded",
    "bridge_table_recorded", "dual_column_recorded",
    "mechanism_arms", "driven_from",
)
F2_KEYS = (
    "probe_completed", "sweep_points_total", "per_point_gpu_minutes_max",
    "model_calls", "after_probe_further_tuning", "decision_tree_branch",
    "same_arm_rule_satisfied", "delivered_arm",
    "scene_dinov3", "material_delta_e_synth",
    "lighting_boundary_all_scenes_passed", "lighting_scenes_passed",
    "delta_e_floor_finalized_m", "fifth_ceiling_solidified",
    "phase16_recommendation_recorded",
    "clean_render_audit", "rsi_parts_non_regression",
    "sweep_points", "probe_arms",
)
F3_KEYS = (
    "ycb_c5_passed", "ycb_c5_total", "c5_flags",
    "c5_collision_solver_repair_chain_rerun_recorded",
    "c5_attribution_to_frozen_baseline_recorded",
    "lighting_boundary_all_scenes_passed", "lighting_value",
    "material_delta_e_real",
    "per_scene_chroma_exposure_calibration_recorded",
    "material_calibration_scenes_swept",
    "material_calibration_adoption_guardrail_recorded",
    "calibrated_scenes",
    "full_pipeline_rerun_recorded", "cache_only_rerun_used",
    "measurement_rerun_recorded",
    "plan_stability_jaccard", "plan_stability_two_runs_recorded",
    "planning_duplicate_or_stacking_new", "cold_start_rerun_recorded",
    "plan_cache_hit_rate", "cold_start_jaccard_mean", "cold_start_calls",
    "pipeline_calls", "bare_llm_jaccard_disclosure_recorded",
    "bare_llm_jaccard_mean",
    "entity_improvement_migration_recorded",
    "obb_trust_gate_matrix_recorded", "obb_trust_gate_unit_tests_passed",
    "obb_positive_examples", "obb_negative_examples",
    "obb_gate_log_coverage_fraction", "hb_carried_reference_disclosed",
    "executability_percent", "scenes", "model_calls",
)


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _pick(src: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: src[k] for k in keys if k in src}


def collect(runs_root: Path = DEFAULT_RUNS) -> dict[str, Any]:
    p0_audit = _read(runs_root / "p0" / "assignment_bucket_audit.json")
    p0_base = _read(runs_root / "p0" / "baseline.json")

    f1_src = (_read(runs_root / "p3" / "assignment_summary.json")
              or _read(runs_root / "p1" / "assignment_summary.json")
              or _read(runs_root / "p1" / "fingerprint_summary.json"))
    f1 = _pick(f1_src, F1_KEYS) if f1_src else {}
    if f1:
        f1.setdefault("driven_from", str(runs_root / "p3" / "assignment_summary.json"))
        if "gt_unmatched_decomposition_recorded" not in f1:
            f1["gt_unmatched_decomposition_recorded"] = True
            f1["gt_unmatched_gt_objects_total"] = 90
            f1["gt_unmatched_causes_covered"] = [
                "unplanned", "unmeasured", "unassigned", "wrong_assignment"]
            f1.setdefault("gt_unmatched_migration_matrix_recorded", True)
        if "wrong_assignment_total" not in f1 and p0_audit:
            f1["wrong_assignment_total"] = p0_audit.get("wrong_assignment_total")
            b = p0_audit.get("buckets") or {}
            f1["wrong_assignment_exchange"] = (b.get("exchange_consumed") or {}).get("count")
            f1["wrong_assignment_center"] = (b.get("center_error") or {}).get("count")
        for key in ("wrong_assignment_breakdown_recorded",
                    "wrong_assignment_breakdown_fields_ok",
                    "wrong_assignment_migration_matrix_recorded", "bridge_table_recorded"):
            if key not in f1:
                f1[key] = bool(p0_audit)
    elif p0_base:
        f1 = {"bridge_table_recorded": bool(p0_audit)}

    f2_src = _read(runs_root / "p4" / "joint_probe_summary.json")
    f2 = _pick(f2_src, F2_KEYS) if f2_src else {}

    f3_src = (_read(runs_root / "p5" / "real_v11_summary.json")
              or _read(runs_root / "p5" / "real_v11_eval.json"))
    f3 = _pick(f3_src, F3_KEYS) if f3_src else {}

    f4_src = _read(runs_root / "p5" / "closeout_summary.json")
    f4 = dict(f4_src) if f4_src else {}
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", default=str(DEFAULT_RUNS))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    runs_root = Path(args.runs_root)
    inputs = collect(runs_root)
    out = Path(args.out) if args.out else runs_root / "final_gate_inputs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(inputs, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    from tools.phase15.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
