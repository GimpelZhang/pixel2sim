#!/usr/bin/env python3
"""Phase 13 P5: same-set frozen column + full column three-column table.

Assembles the P12 -> P13 -> paper anchor table on the frozen 57-object /
58-pair comparison set AND the full 90/134 denominator from the task
summaries, and writes ``runs_p13/p7/same_set_columns.json``.

    python3 tools/phase13/same_set_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNS_P12 = Path("/mnt/E/pixel2sim/runs_p12")
RUNS_P13 = Path("/mnt/E/pixel2sim/runs_p13")
OUT = RUNS_P13 / "p7"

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
    p12_same = _read(RUNS_P12 / "p7" / "same_set_columns.json")
    p12_fg = _read(RUNS_P12 / "final_gate.json")
    p13_p1 = _read(RUNS_P13 / "p1" / "entity_summary.json")
    p13_p2 = _read(RUNS_P13 / "p2" / "texture_prior_summary.json")
    p13_p3 = _read(RUNS_P13 / "p3" / "real_v9_summary.json")
    p13_p4 = _read(RUNS_P13 / "p4" / "ceiling_arm_summary.json")
    p12_term = (p12_same.get("p12_p2_f1_terminal") or {})
    p12_ss = p12_term.get("same_set") or {}
    p12_full = p12_term.get("full_gt") or {}
    f1v = ((p12_fg.get("F1") or {}).get("values") or {})
    f2v = ((p12_fg.get("F2") or {}).get("values") or {})
    payload = {
        "stage": "phase13_p5_same_set_columns",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "same_set_frozen": {
            "objects_total": 57, "pairs_total": 58,
            "source": "/mnt/E/pixel2sim/runs_p13/p0/matched_set_frozen.json",
        },
        "full_gt": {"objects_total": 90, "pairs_total": 134},
        "p12_terminal": {
            "same_set": {
                "objects_total": p12_ss.get("objects_total"),
                "objects_matched": p12_ss.get("objects_matched"),
                "objects_passed": p12_ss.get("objects_passed"),
                "obj_at_25": p12_ss.get("obj_at_25_frozen_set"),
                "ocd_cm": p12_ss.get("ocd_cm_frozen_set"),
                "pairs_total": p12_ss.get("pairs_total"),
                "pairs_matched": p12_ss.get("pairs_matched"),
                "pairs_passed": p12_ss.get("pairs_passed"),
                "pair_at_10cm": p12_ss.get("pair_at_10cm_frozen_set"),
                "adjacency_pair_offset_median_m": p12_ss.get(
                    "adjacency_pair_offset_median_m_frozen_set"),
            },
            "full_gt": {
                "obj_at_25": f1v.get("obj_at_25"),
                "pair_at_10cm": f1v.get("pair_at_10cm"),
                "ocd_cm": f1v.get("ocd_cm"),
                "measurement_residual_share": f1v.get("measurement_residual_share"),
                "adjacency_pair_offset_median_m": (
                    ((p12_fg.get("F3") or {}).get("values") or {}).get(
                        "adjacency_pair_offset_median_m")),
            },
            "f2": {
                "scene_dinov3": f2v.get("scene_dinov3"),
                "material_delta_e_synth": f2v.get("material_delta_e_synth"),
                "closed_coverage_fixed_denominator_percent": f2v.get(
                    "closed_coverage_fixed_denominator_percent"),
            },
        },
        "p13": {
            "f1_entity": {
                "same_set": {
                    "objects_total": 57,
                    "objects_matched": None,
                    "objects_passed": None,
                    "obj_at_25": p13_p1.get("obj_at_25_same_set"),
                    "ocd_cm": p13_p1.get("ocd_cm_same_set"),
                    "pairs_total": 58,
                    "pair_at_10cm": p13_p1.get("pair_at_10cm_same_set"),
                    "adjacency_pair_offset_median_m": p13_p1.get(
                        "adjacency_pair_offset_median_m"),
                },
                "full_gt": {
                    "obj_at_25": p13_p1.get("obj_at_25_full"),
                    "pair_at_10cm": p13_p1.get("pair_at_10cm_full"),
                    "ocd_cm": p13_p1.get("ocd_cm_full"),
                    "measurement_residual_share": p13_p1.get(
                        "measurement_residual_share"),
                    "closed_coverage_fixed_denominator_percent": p13_p1.get(
                        "closed_coverage_fixed_denominator_percent"),
                    "adjacency_pair_offset_median_m": p13_p1.get(
                        "adjacency_pair_offset_median_m"),
                },
                "delivered_arm": p13_p1.get("delivered_arm"),
                "f1_6_verdict": p13_p1.get("f1_6_verdict"),
            },
            "f2_texture": {
                "scene_dinov3": p13_p2.get("scene_dinov3"),
                "material_delta_e_synth": p13_p2.get("material_delta_e_synth"),
                "lighting_boundary_all_scenes_passed": p13_p2.get(
                    "lighting_boundary_all_scenes_passed"),
                "closed_coverage_fixed_denominator_percent": p13_p2.get(
                    "closed_coverage_fixed_denominator_percent"),
                "delivered_arm": p13_p2.get("delivered_arm"),
                "same_arm_rule_satisfied": p13_p2.get("same_arm_rule_satisfied"),
            },
            "f3_real": {
                "ycb_c5_passed": p13_p3.get("ycb_c5_passed"),
                "ycb_c5_total": p13_p3.get("ycb_c5_total"),
                "lighting_boundary_all_scenes_passed": p13_p3.get(
                    "lighting_boundary_all_scenes_passed"),
                "material_delta_e_real": p13_p3.get("material_delta_e_real"),
                "plan_stability_jaccard": p13_p3.get("plan_stability_jaccard"),
                "cold_start_jaccard_mean": p13_p3.get("cold_start_jaccard_mean"),
                "plan_cache_hit_rate": p13_p3.get("plan_cache_hit_rate"),
                "bare_llm_jaccard_mean": p13_p3.get("bare_llm_jaccard_mean"),
                "executability_percent": p13_p3.get("executability_percent"),
            },
            "f4_ceiling": {
                "verdict": p13_p4.get("attribution_verdict"),
                "reproduction": p13_p4.get("reproduction_arm_metrics"),
                "engineering_oracle": p13_p4.get("engineering_arm_metrics"),
            },
        },
        "paper_anchors": PAPER_ANCHORS,
        "notes": {
            "decision_column_rule": (
                "absolute hard thresholds decided on the full column; "
                "same-set frozen column used for before/after comparison and "
                "no-regression guards; both disclosed"),
            "columns": "P12 terminal -> P13 terminal -> paper anchors",
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({
        "p12_full_obj": f1v.get("obj_at_25"),
        "p13_full_obj": p13_p1.get("obj_at_25_full"),
        "p13_same_obj": p13_p1.get("obj_at_25_same_set"),
        "p12_dino": f2v.get("scene_dinov3"),
        "p13_dino": p13_p2.get("scene_dinov3"),
        "p13_c5": p13_p3.get("ycb_c5_passed"),
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
