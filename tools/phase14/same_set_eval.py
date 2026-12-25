#!/usr/bin/env python3
"""Phase 14 P5: same-set frozen column + full column three-column table.

Assembles the P13 -> P14 -> paper anchor table on the frozen 57-object /
58-pair comparison set AND the full 90/134 denominator from the task
summaries, and writes ``runs_p14/p5/same_set_columns.json``.

    python3 tools/phase14/same_set_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNS_P13 = Path("/mnt/E/pixel2sim/runs_p13")
RUNS_P14 = Path("/mnt/E/pixel2sim/runs_p14")
OUT = RUNS_P14 / "p5"

PAPER_ANCHORS = {
    "obj_at_25": [0.197, 0.419, 0.583, 0.685],
    "pair_at_10cm": [0.005, 0.176, 0.284],
    "ocd_cm": [56.9, 22.5, 15.6],
    "scene_dinov3": [0.761, 0.863],
}


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(OUT / "same_set_columns.json"))
    args = parser.parse_args(argv)
    p13_fg = _read(RUNS_P13 / "final_gate.json")
    p13_same = _read(RUNS_P13 / "p7" / "same_set_columns.json")
    p13_p1 = _read(RUNS_P13 / "p1" / "entity_summary.json")
    p13_p2 = _read(RUNS_P13 / "p2" / "texture_prior_summary.json")
    p13_p3 = _read(RUNS_P13 / "p3" / "real_v9_summary.json")
    p14_p1 = _read(RUNS_P14 / "p1" / "entity_summary.json")
    p14_p2 = _read(RUNS_P14 / "p2" / "texture_prior_summary.json")
    p14_p3 = _read(RUNS_P14 / "p3" / "real_v10_summary.json")
    p14_p4 = _read(RUNS_P14 / "p4" / "method_arm_summary.json")
    p13_term = (p13_same.get("p13") or {})
    payload = {
        "stage": "phase14_p5_same_set_columns",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "same_set_frozen": {
            "objects_total": 57, "pairs_total": 58,
            "source": "/mnt/E/pixel2sim/runs_p14/p0/matched_set_frozen.json",
        },
        "full_gt": {"objects_total": 90, "pairs_total": 134},
        "p13_terminal": {
            "f1_entity": p13_term.get("f1_entity"),
            "f2_texture": p13_term.get("f2_texture"),
            "f3_real": p13_term.get("f3_real"),
            "f4_ceiling": p13_term.get("f4_ceiling"),
            "full_gt": {
                "obj_at_25": (((p13_fg.get("F1") or {}).get("values") or {}).get(
                    "obj_at_25_full", p13_p1.get("obj_at_25_full"))),
                "pair_at_10cm": (((p13_fg.get("F1") or {}).get("values") or {}).get(
                    "pair_at_10cm_full", p13_p1.get("pair_at_10cm_full"))),
                "ocd_cm": (((p13_fg.get("F1") or {}).get("values") or {}).get(
                    "ocd_cm_full", p13_p1.get("ocd_cm_full"))),
                "measurement_residual_share": (((p13_fg.get("F1") or {}).get("values") or {}).get(
                    "measurement_residual_share",
                    p13_p1.get("measurement_residual_share"))),
                "adjacency_pair_offset_median_m": p13_p1.get(
                    "adjacency_pair_offset_median_m"),
                "closed_coverage_fixed_denominator_percent": (
                    p13_p1.get("closed_coverage_fixed_denominator_percent")),
            },
        },
        "p14_terminal": {
            "f1_entity": {
                "same_set": {
                    "objects_total": 57,
                    "obj_at_25": p14_p1.get("obj_at_25_same_set"),
                    "ocd_cm": p14_p1.get("ocd_cm_same_set"),
                    "pairs_total": 58,
                    "pair_at_10cm": p14_p1.get("pair_at_10cm_same_set"),
                    "adjacency_pair_offset_median_m": p14_p1.get(
                        "adjacency_pair_offset_median_m"),
                },
                "full_gt": {
                    "obj_at_25": p14_p1.get("obj_at_25_full"),
                    "pair_at_10cm": p14_p1.get("pair_at_10cm_full"),
                    "ocd_cm": p14_p1.get("ocd_cm_full"),
                    "measurement_residual_share": p14_p1.get(
                        "measurement_residual_share"),
                    "closed_coverage_fixed_denominator_percent": p14_p1.get(
                        "closed_coverage_fixed_denominator_percent"),
                    "adjacency_pair_offset_median_m": p14_p1.get(
                        "adjacency_pair_offset_median_m"),
                },
                "delivered_arm": p14_p1.get("delivered_arm"),
                "split_materialized_count": p14_p1.get(
                    "entity_split_materialized_count"),
                "gt_unmatched_status_counts": p14_p1.get(
                    "gt_unmatched_status_counts"),
            },
            "f2_texture": {
                "scene_dinov3": p14_p2.get("scene_dinov3"),
                "material_delta_e_synth": p14_p2.get("material_delta_e_synth"),
                "lighting_boundary_all_scenes_passed": p14_p2.get(
                    "lighting_boundary_all_scenes_passed"),
                "lighting_scenes_passed": p14_p2.get("lighting_scenes_passed"),
                "delivered_arm": p14_p2.get("delivered_arm"),
                "same_arm_rule_satisfied": p14_p2.get("same_arm_rule_satisfied"),
                "library_holdout": {
                    c: ((e.get("holdout") or {}).get("residual_median"))
                    for c, e in (((p14_p2.get("texture_prior_library") or {})
                                  .get("categories")) or {}).items()},
            },
            "f3_real": {
                "ycb_c5_passed": p14_p3.get("ycb_c5_passed"),
                "ycb_c5_total": p14_p3.get("ycb_c5_total"),
                "lighting_boundary_all_scenes_passed": p14_p3.get(
                    "lighting_boundary_all_scenes_passed"),
                "material_delta_e_real": p14_p3.get("material_delta_e_real"),
                "plan_stability_jaccard": p14_p3.get("plan_stability_jaccard"),
                "cold_start_jaccard_mean": p14_p3.get("cold_start_jaccard_mean"),
                "plan_cache_hit_rate": p14_p3.get("plan_cache_hit_rate"),
                "bare_llm_jaccard_mean": p14_p3.get("bare_llm_jaccard_mean"),
                "executability_percent": p14_p3.get("executability_percent"),
            },
            "f4_method_arm": {
                "reproduction": p14_p4.get("reproduction_arm_metrics"),
                "combination": p14_p4.get("combination_arm_metrics"),
                "net_gain_full_obj_at_25": p14_p4.get("net_gain_full_obj_at_25"),
                "verdict": p14_p4.get("verdict"),
            },
        },
        "paper_anchors": PAPER_ANCHORS,
        "notes": {
            "decision_column_rule": (
                "absolute hard thresholds decided on the full column; same-set "
                "frozen column used for before/after comparison and no-regression; "
                "both disclosed"),
            "columns": "P13 terminal -> P14 terminal -> paper anchors",
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({
        "p13_full_obj": payload["p13_terminal"]["full_gt"]["obj_at_25"],
        "p14_full_obj": payload["p14_terminal"]["f1_entity"]["full_gt"]["obj_at_25"],
        "p13_dino": (p13_term.get("f2_texture") or {}).get("scene_dinov3"),
        "p14_dino": p14_p2.get("scene_dinov3"),
        "p13_c5": (p13_term.get("f3_real") or {}).get("ycb_c5_passed"),
        "p14_c5": p14_p3.get("ycb_c5_passed"),
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
