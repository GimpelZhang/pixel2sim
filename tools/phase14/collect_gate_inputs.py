#!/usr/bin/env python3
"""Phase 14 P0/P5: assemble final_gate input values from task summaries.

Reads per-task summary artifacts under ``runs_p14`` and writes
``runs_p14/final_gate_inputs.json``; then evaluates the frozen gate config via
``tools/phase14/final_gate.py`` to produce ``runs_p14/final_gate.json``.

    python3 tools/phase14/collect_gate_inputs.py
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

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p14")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def collect(runs_root: Path = DEFAULT_RUNS) -> dict[str, Any]:
    p0a = _read(runs_root / "p0" / "gt_unmatched_audit_baseline.json")
    p1 = _read(runs_root / "p1" / "entity_summary.json")
    p2 = _read(runs_root / "p2" / "texture_prior_summary.json")
    p3 = _read(runs_root / "p3" / "real_v10_summary.json")
    p4 = _read(runs_root / "p4" / "method_arm_summary.json")
    p5 = _read(runs_root / "p5" / "closeout_summary.json")

    f1 = {
        "obj_at_25_same_set": p1.get("obj_at_25_same_set"),
        "obj_at_25_full": p1.get("obj_at_25_full"),
        "pair_at_10cm_same_set": p1.get("pair_at_10cm_same_set"),
        "pair_at_10cm_full": p1.get("pair_at_10cm_full"),
        "measurement_residual_share": p1.get("measurement_residual_share"),
        "closed_coverage_fixed_denominator_percent": p1.get(
            "closed_coverage_fixed_denominator_percent"),
        "adjacency_pair_offset_median_m": p1.get(
            "adjacency_pair_offset_median_m"),
        "gt_unmatched_decomposition_recorded": bool(
            p1.get("gt_unmatched_decomposition_recorded")
            or p0a.get("decomposition_recorded")),
        "gt_unmatched_gt_objects_total": p1.get(
            "gt_unmatched_gt_objects_total", p0a.get("n_gt_objects")),
        "gt_unmatched_causes_covered": p1.get(
            "gt_unmatched_causes_covered", p0a.get("causes_covered")),
        "gt_unmatched_migration_matrix_recorded": bool(
            p1.get("gt_unmatched_migration_matrix_recorded")),
        "entity_split_materialized_count": p1.get(
            "entity_split_materialized_count"),
        "entity_split_unit_test_passed": bool(
            p1.get("entity_split_unit_test_passed")),
        "entity_split_scene_integration_recorded": bool(
            p1.get("entity_split_scene_integration_recorded")),
        "entity_split_log_recorded": bool(p1.get("entity_split_log_recorded")),
        "entity_unit_test_passed": bool(p1.get("entity_unit_test_passed")),
        "migration_matrix_recorded": bool(p1.get("migration_matrix_recorded")),
        "entity_per_scene_log_recorded": bool(
            p1.get("entity_per_scene_log_recorded")),
        "entity_attribution_table_recorded": bool(
            p1.get("entity_attribution_table_recorded")),
        "entity_split_materialized": bool(p1.get("entity_split_materialized")),
        "bridge_table_recorded": bool(p1.get("bridge_table_recorded")),
        "dual_column_recorded": bool(p1.get("dual_column_recorded")),
    } if p1 else {}

    f2 = {
        "scene_dinov3": p2.get("scene_dinov3"),
        "material_delta_e_synth": p2.get("material_delta_e_synth"),
        "lighting_boundary_all_scenes_passed": bool(
            p2.get("lighting_boundary_all_scenes_passed")),
        "lighting_scenes_passed": p2.get("lighting_scenes_passed"),
        "delivered_arm": p2.get("delivered_arm"),
        "same_arm_rule_satisfied": bool(p2.get("same_arm_rule_satisfied")),
        "texture_prior_library": p2.get("texture_prior_library") or {},
        "clean_render_audit": p2.get("clean_render_audit") or {},
        "rsi_parts_non_regression": p2.get("rsi_parts_non_regression") or {},
        "attribution": p2.get("attribution") or {},
    } if p2 else {}

    f3 = {
        "ycb_c5_passed": p3.get("ycb_c5_passed"),
        "c5_attribution_to_frozen_baseline_recorded": bool(
            p3.get("c5_attribution_to_frozen_baseline_recorded")),
        "lighting_boundary_all_scenes_passed": bool(
            p3.get("lighting_boundary_all_scenes_passed")),
        "material_delta_e_real": p3.get("material_delta_e_real"),
        "plan_stability_jaccard": p3.get("plan_stability_jaccard"),
        "plan_stability_two_runs_recorded": bool(
            p3.get("plan_stability_two_runs_recorded")),
        "planning_duplicate_or_stacking_new": p3.get(
            "planning_duplicate_or_stacking_new"),
        "cold_start_rerun_recorded": bool(p3.get("cold_start_rerun_recorded")),
        "plan_cache_hit_rate": p3.get("plan_cache_hit_rate"),
        "bare_llm_jaccard_disclosure_recorded": bool(
            p3.get("bare_llm_jaccard_disclosure_recorded")),
        "bare_llm_jaccard_mean": p3.get("bare_llm_jaccard_mean"),
        "entity_improvement_migration_recorded": bool(
            p3.get("entity_improvement_migration_recorded")),
        "obb_trust_gate_matrix_recorded": bool(
            p3.get("obb_trust_gate_matrix_recorded")),
        "obb_trust_gate_unit_tests_passed": bool(
            p3.get("obb_trust_gate_unit_tests_passed")),
        "obb_positive_examples": p3.get("obb_positive_examples"),
        "obb_negative_examples": p3.get("obb_negative_examples"),
        "obb_gate_log_coverage_fraction": p3.get("obb_gate_log_coverage_fraction"),
        "hb_carried_reference_disclosed": bool(
            p3.get("hb_carried_reference_disclosed")),
        "executability_percent": p3.get("executability_percent"),
    } if p3 else {}

    f4 = {
        "method_arm_experiment_completed": bool(
            p4.get("method_arm_experiment_completed")),
        "method_arm_documented": bool(p4.get("method_arm_documented")),
        "prereg_criteria_applied": bool(p4.get("prereg_criteria_applied")),
        "prereg_criteria_file": p4.get("prereg_criteria_file"),
        "reproduction_arm_recorded": bool(p4.get("reproduction_arm_recorded")),
        "combination_arm_recorded": bool(p4.get("combination_arm_recorded")),
        "same_perception_same_input_same_instrument": bool(
            p4.get("same_perception_same_input_same_instrument")),
        "net_gain_full_obj_at_25": p4.get("net_gain_full_obj_at_25"),
        "oracle_upper_bound_reference_gain": p4.get(
            "oracle_upper_bound_reference_gain"),
        "combination_arm_metrics": p4.get("combination_arm_metrics"),
        "reproduction_arm_metrics": p4.get("reproduction_arm_metrics"),
        "scenes_count": p4.get("scenes_count"),
    } if p4 else {}

    f5 = dict(p5) if p5 else {}
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4, "F5": f5}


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
    from tools.phase14.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
