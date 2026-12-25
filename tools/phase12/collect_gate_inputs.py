#!/usr/bin/env python3
"""Phase 12 P0/P7: assemble final_gate input values from task summaries.

Reads per-task summary artifacts under ``runs_p12`` and writes
``runs_p12/final_gate_inputs.json``; then evaluates the frozen gate config via
``tools/phase12/final_gate.py`` to produce ``runs_p12/final_gate.json``.

    python3 tools/phase12/collect_gate_inputs.py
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

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p12")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def collect(runs_root: Path = DEFAULT_RUNS,
            repo_root: Path = ROOT) -> dict[str, Any]:
    p1 = _read(runs_root / "p1" / "prior_scale_summary.json")
    p2 = _read(runs_root / "p2" / "obb_summary.json")
    p3 = _read(runs_root / "p3" / "parts_textures_summary.json")
    p4 = _read(runs_root / "p4" / "layout_v2_summary.json")
    p5 = _read(runs_root / "p5" / "real_photos_v8_summary.json")
    p6_partnet = _read(runs_root / "p6" / "partnet77_summary.json")
    p6_range = _read(runs_root / "p6" / "range_oven_summary.json")
    p6_instr = _read(runs_root / "p6" / "instrument_archive.json")
    p7 = _read(runs_root / "p7" / "closeout_summary.json")

    # F1 terminal numbers: P2 OBB-augmented run when present (F1(iv) requires
    # OBB online), otherwise the P1 prior/scale run.
    f1_src = p2 if p2.get("obj_at_25") is not None else p1
    f1 = {
        "obj_at_25": f1_src.get("obj_at_25"),
        "pair_at_10cm": f1_src.get("pair_at_10cm"),
        "ocd_cm": f1_src.get("ocd_cm"),
        "measurement_residual_share": f1_src.get("measurement_residual_share"),
        "measurement_residual_share_formula": f1_src.get(
            "measurement_residual_share_formula"),
        "measurement_residual_share_legacy_mean_norm": f1_src.get(
            "measurement_residual_share_legacy_mean_norm"),
        "residual_before_after_recorded": bool(
            f1_src.get("residual_before_after")),
        "prior_purity_recorded": bool(
            p1.get("prior_purity_recorded") and p1.get("prior_purity_sources")),
        "causal_ablation_recorded": bool(p1.get("causal_ablation")),
        "causal_ablation": p1.get("causal_ablation") or {},
        "obb_fit_unit_test_passed": bool(p2.get("unit_test_passed")),
        "obb_fit_contribution_table_recorded": bool(
            p2.get("contribution_table") is not None
            and p2.get("contribution_table_recorded") is not False),
        "obb_fit_docstring_consistent": bool(
            p2.get("docstring_consistent_with_implementation")),
        "f1_source": ("p2_obb" if f1_src is p2 else "p1_prior_scale"),
    } if (p1 or p2) else {}

    f2 = {
        "scene_dinov3": p3.get("scene_dinov3"),
        "material_delta_e_synth": p3.get("material_delta_e_synth"),
        "closed_coverage_fixed_denominator_percent": p3.get(
            "closed_coverage_fixed_denominator_percent"),
        "parts_scenes_with_rsi": p3.get("parts_scenes_with_rsi"),
        "clean_render_audit": p3.get("clean_render_audit") or {},
        "attribution": p3.get("attribution") or {},
        "coverage_rule_disclosure_recorded": bool(
            p3.get("coverage_rule_disclosure_recorded")),
        "structure_area_ratio": p3.get("structure_area_ratio"),
    } if p3 else {}

    f3 = {
        "pair_at_10cm": p4.get("pair_at_10cm"),
        "adjacency_pair_offset_median_m": p4.get(
            "adjacency_pair_offset_median_m"),
        "obj_at_25": p4.get("obj_at_25"),
        "ocd_cm": p4.get("ocd_cm"),
        "f1_obj_at_25": f1.get("obj_at_25"),
        "f1_ocd_cm": f1.get("ocd_cm"),
        "copypose_rules_unit_test_passed": bool(
            p4.get("copypose_rules_unit_test_passed")),
        "copypose_per_scene_placement_log_recorded": bool(
            p4.get("copypose_per_scene_placement_log_recorded")),
        "copypose_integrated_with_layout_v2": bool(
            p4.get("copypose_integrated_with_layout_v2")),
        "independent_attribution_recorded": bool(
            p4.get("independent_attribution_recorded")),
    } if p4 else {}

    f4 = {
        "ycb_c5_passed": p5.get("ycb_c5_passed"),
        "lighting_boundary_all_scenes_passed": bool(
            p5.get("lighting_boundary_all_scenes_passed")),
        "material_delta_e_real": p5.get("material_delta_e_real"),
        "plan_stability_jaccard": p5.get("plan_stability_jaccard"),
        "plan_stability_two_runs_recorded": bool(
            p5.get("plan_stability_two_runs_recorded")),
        "planning_duplicate_or_stacking_new": p5.get(
            "planning_duplicate_or_stacking_new"),
        "bare_llm_jaccard_disclosure_recorded": bool(
            p5.get("bare_llm_jaccard_disclosure_recorded")),
        "executability_percent": p5.get("executability_percent"),
        "hb_contrast_recorded": bool(p5.get("hb_contrast_recorded")),
        "boundary_four_dimensions_retest_recorded": bool(
            p5.get("boundary_four_dimensions_retest_recorded")),
    } if p5 else {}

    f5 = {
        "instrument_archive_recorded": bool(p6_instr.get("recorded")),
        "partnet_77_manifest_file_recorded": bool(
            p6_partnet.get("manifest_file_recorded")),
        "partnet_77_manifest_sha256_recorded": bool(
            p6_partnet.get("manifest_sha256_recorded")),
        "partnet_77_request_response_recorded": bool(
            p6_partnet.get("request_response_recorded")),
        "partnet_77_dataset_available": bool(
            p6_partnet.get("dataset_available")),
        "partnet_77_objects_sampled": p6_partnet.get("objects_sampled"),
        "partnet_77_measurement_recorded": bool(
            p6_partnet.get("measurement_recorded")),
        "partnet_77_footnote_recorded": bool(
            p6_partnet.get("footnote_recorded")),
        "range_oven_root_cause_recorded": bool(
            p6_range.get("root_cause_recorded")),
        "range_oven_repro_script_recorded": bool(
            p6_range.get("repro_script_recorded")),
        "range_oven_impact_assessment_recorded": bool(
            p6_range.get("impact_assessment_recorded")),
        "range_oven_fix_or_qualitative_archive_recorded": bool(
            p6_range.get("fix_or_qualitative_archive_recorded")),
        "range_oven_qualitative_metric_credible_stated": p6_range.get(
            "qualitative_metric_credible_stated"),
    } if (p6_partnet or p6_range or p6_instr) else {}

    f6 = dict(p7) if p7 else {}
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4, "F5": f5, "F6": f6}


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
    from tools.phase12.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
