#!/usr/bin/env python3
"""Phase 11 P6: assemble final_gate input values from task summaries.

Reads per-task summary artifacts under ``runs_p11`` and writes
``runs_p11/final_gate_inputs.json``; then evaluates the frozen gate config
via ``tools/phase11/final_gate.py`` to produce ``runs_p11/final_gate.json``.

    python3 tools/phase11/collect_gate_inputs.py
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

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p11")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def collect(runs_root: Path = DEFAULT_RUNS,
            repo_root: Path = ROOT) -> dict[str, Any]:
    p0 = _read(runs_root / "p0" / "measure_precision.json")
    p1 = _read(runs_root / "p1" / "precision_fix_summary.json")
    p2 = _read(runs_root / "p2" / "appearance_closure_summary.json")
    p3 = _read(runs_root / "p3" / "layout_optimize_summary.json")
    p4 = _read(runs_root / "p4" / "real_photos_v7_summary.json")
    p5 = _read(runs_root / "p5" / "partnet_artic_summary.json")
    p6 = _read(runs_root / "p6" / "closeout_summary.json")
    residual_doc = repo_root / "docs" / "phase11" / "measure_precision_fix.md"
    f1 = {
        "obj_at_25": p1.get("obj_at_25"),
        "pair_at_10cm": p1.get("pair_at_10cm"),
        "ocd_cm": p1.get("ocd_cm"),
        "measurement_residual_share": p1.get("measurement_residual_share"),
        "measurement_residual_share_formula": p1.get(
            "measurement_residual_share_formula"),
        "measurement_residual_share_legacy_mean_norm": p1.get(
            "measurement_residual_share_legacy_mean_norm"),
        "residual_before_after_recorded": bool(
            p1.get("residual_before_after") and residual_doc.exists()),
        "independent_attribution_recorded": bool(p1.get("independent_attribution")),
    } if p1 else {}
    f2 = {
        "scene_dinov3": p2.get("scene_dinov3"),
        "material_delta_e_synth": p2.get("material_delta_e_synth"),
        "closed_coverage_fixed_denominator_percent": p2.get(
            "closed_coverage_fixed_denominator_percent"),
        "clean_render_audit": p2.get("clean_render_audit") or {},
        "attribution": p2.get("attribution") or {},
        "structure_area_ratio": p2.get("structure_area_ratio"),
    } if p2 else {}
    f3 = {
        "pair_at_10cm": p3.get("pair_at_10cm"),
        "adjacency_pair_offset_median_m": p3.get("adjacency_pair_offset_median_m"),
        "obj_at_25": p3.get("obj_at_25"),
        "ocd_cm": p3.get("ocd_cm"),
        "f1_obj_at_25": p1.get("obj_at_25"),
        "f1_ocd_cm": p1.get("ocd_cm"),
        "independent_attribution_recorded": bool(p3.get("independent_attribution")),
    } if p3 else {}
    f4 = {
        "ycb_c5_passed": p4.get("ycb_c5_passed"),
        "plan_stability_jaccard": p4.get("plan_stability_jaccard"),
        "plan_stability_two_runs_recorded": bool(
            p4.get("plan_stability_two_runs_recorded")),
        "planning_duplicate_or_stacking_new": p4.get(
            "planning_duplicate_or_stacking_new"),
        "executability_percent": p4.get("executability_percent"),
        "material_delta_e_real": p4.get("material_delta_e_real"),
        "lighting_boundary_passed": bool(p4.get("lighting_boundary_passed")),
        "boundary_four_dimensions_retest_recorded": bool(
            p4.get("boundary_four_dimensions_retest_recorded")),
        "hb_contrast_recorded": bool(p4.get("hb_contrast_recorded")),
    } if p4 else {}
    f5 = {
        "partnet_mobility_objects_sampled": p5.get("partnet_mobility_objects_sampled"),
        "partnet_mobility_dataset_available": bool(
            p5.get("partnet_mobility_dataset_available")),
        "partnet_measurement_recorded": bool(p5.get("partnet_measurement_recorded")),
        "range_iou_all_narrowed_evaluated": bool(
            p5.get("range_iou_all_narrowed_evaluated")),
        "astra_obtained": bool(p5.get("astra_obtained")),
    } if p5 else {}
    f6 = dict(p6) if p6 else {}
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
    from tools.phase11.final_gate import main as gate_main
    return gate_main(["--summary", str(out),
                      "--out", str(runs_root / "final_gate.json")])


if __name__ == "__main__":
    raise SystemExit(main())
