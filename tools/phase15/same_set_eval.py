#!/usr/bin/env python3
"""Phase 15 P6: same-set frozen column + full column three-column table.

Assembles the P14 -> P15 -> paper anchor table on the frozen 57-object /
58-pair comparison set AND the full 90/134 denominator from the task
summaries, and writes ``runs_p15/p5/same_set_columns.json``.

    python3 tools/phase15/same_set_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P14 = DATA_ROOT / "runs_p14"
RUNS_P15 = DATA_ROOT / "runs_p15"
OUT = RUNS_P15 / "p5"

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
    p14_fg = _read(RUNS_P14 / "final_gate.json")
    p14_p1 = _read(RUNS_P14 / "p1" / "entity_summary.json")
    p14_p2 = _read(RUNS_P14 / "p2" / "texture_prior_summary.json")
    p14_p3 = _read(RUNS_P14 / "p3" / "real_v10_summary.json")
    p14_p4 = _read(RUNS_P14 / "p4" / "method_arm_summary.json")

    p15_p3 = _read(RUNS_P15 / "p3" / "assignment_summary.json")
    p15_p4 = _read(RUNS_P15 / "p4" / "joint_probe_summary.json")
    p15_p5 = _read(RUNS_P15 / "p5" / "real_v11_summary.json")
    p15_fg = _read(RUNS_P15 / "final_gate.json")

    def _v(doc: dict[str, Any], gate: str, key: str, default: Any = None
           ) -> Any:
        return ((doc.get(gate) or {}).get("values") or {}).get(key, default)

    payload = {
        "stage": "phase15_p6_same_set_columns",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "same_set_frozen": {
            "objects_total": 57, "pairs_total": 58,
            "source": "/mnt/E/pixel2sim/runs_p15/p0/matched_set_frozen.json",
        },
        "full_gt": {"objects_total": 90, "pairs_total": 134},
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
                "wrong_assignment_status_counts": p14_p1.get(
                    "gt_unmatched_status_counts"),
            },
            "f2_texture": {
                "scene_dinov3": p14_p2.get("scene_dinov3"),
                "material_delta_e_synth": p14_p2.get("material_delta_e_synth"),
                "lighting_scenes_passed": p14_p2.get("lighting_scenes_passed"),
                "delivered_arm": p14_p2.get("delivered_arm"),
                "coverage_percent": p14_p2.get(
                    "closed_coverage_fixed_denominator_percent"),
            },
            "f3_real": {
                "ycb_c5_passed": p14_p3.get("ycb_c5_passed"),
                "lighting_boundary_all_scenes_passed": p14_p3.get(
                    "lighting_boundary_all_scenes_passed"),
                "material_delta_e_real": p14_p3.get("material_delta_e_real"),
                "plan_stability_jaccard": p14_p3.get("plan_stability_jaccard"),
                "cold_start_jaccard_mean": p14_p3.get("cold_start_jaccard_mean"),
                "bare_llm_jaccard_mean": p14_p3.get("bare_llm_jaccard_mean"),
                "executability_percent": p14_p3.get("executability_percent"),
            },
            "f4_method_arm": {
                "reproduction": p14_p4.get("reproduction_arm_metrics"),
                "combination": p14_p4.get("combination_arm_metrics"),
                "net_gain_full_obj_at_25": p14_p4.get(
                    "net_gain_full_obj_at_25"),
                "verdict": p14_p4.get("verdict"),
            },
            "verdicts": {
                k: bool((p14_fg.get(k) or {}).get("passed"))
                for k in ("F1", "F2", "F3", "F4", "F5")},
        },
        "p15_terminal": {
            "f1_assignment": {
                "same_set": {
                    "objects_total": 57,
                    "pairs_total": 58,
                    "obj_at_25": p15_p3.get("obj_at_25_same_set"),
                    "ocd_cm": p15_p3.get("ocd_cm_same_set"),
                    "pair_at_10cm": p15_p3.get("pair_at_10cm_same_set"),
                },
                "full_gt": {
                    "obj_at_25": p15_p3.get("obj_at_25_full"),
                    "pair_at_10cm": p15_p3.get("pair_at_10cm_full"),
                    "ocd_cm": p15_p3.get("ocd_cm_full"),
                    "measurement_residual_share": p15_p3.get(
                        "measurement_residual_share"),
                    "closed_coverage_fixed_denominator_percent": p15_p3.get(
                        "closed_coverage_fixed_denominator_percent"),
                    "adjacency_pair_offset_median_m": p15_p3.get(
                        "adjacency_pair_offset_median_m"),
                },
                "delivered_arm": p15_p3.get("delivered_arm"),
                "delivery_arm_components": p15_p3.get("delivery_arm_components"),
                "wrong_assignment_total": p15_p3.get("wrong_assignment_total"),
                "wrong_assignment_exchange": p15_p3.get("wrong_assignment_exchange"),
                "wrong_assignment_center": p15_p3.get("wrong_assignment_center"),
                "delivered_arm_dinov3": p15_p3.get("delivered_arm_dinov3"),
            },
            "f2_probe": {
                "decision_tree_branch": p15_p4.get("decision_tree_branch"),
                "delivered_arm": p15_p4.get("delivered_arm"),
                "scene_dinov3": p15_p4.get("scene_dinov3"),
                "material_delta_e_synth": p15_p4.get("material_delta_e_synth"),
                "lighting_scenes_passed": p15_p4.get("lighting_scenes_passed"),
                "delta_e_floor_finalized_m": p15_p4.get(
                    "delta_e_floor_finalized_m"),
                "sweep_points_total": p15_p4.get("sweep_points_total"),
            },
            "f3_real": {
                "ycb_c5_passed": p15_p5.get("ycb_c5_passed"),
                "lighting_boundary_all_scenes_passed": p15_p5.get(
                    "lighting_boundary_all_scenes_passed"),
                "material_delta_e_real": p15_p5.get("material_delta_e_real"),
                "calibrated_scenes": p15_p5.get("calibrated_scenes"),
                "plan_stability_jaccard": p15_p5.get("plan_stability_jaccard"),
                "cold_start_jaccard_mean": p15_p5.get("cold_start_jaccard_mean"),
                "bare_llm_jaccard_mean": p15_p5.get("bare_llm_jaccard_mean"),
                "executability_percent": p15_p5.get("executability_percent"),
                "total_receipts": p15_p5.get("total_receipts"),
            },
            "verdicts": {
                k: bool((p15_fg.get(k) or {}).get("passed"))
                for k in ("F1", "F2", "F3", "F4")},
        },
        "paper_anchors": PAPER_ANCHORS,
        "notes": {
            "decision_column_rule": (
                "absolute hard thresholds decided on the full column; same-set "
                "frozen column used for before/after comparison and "
                "no-regression; both disclosed"),
            "columns": "P14 terminal -> P15 terminal -> paper anchors",
            "dinov3_same_set": "not applicable (full delivered-arm column only)",
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({
        "p14_full_obj": payload["p14_terminal"]["f1_entity"]["full_gt"]["obj_at_25"],
        "p15_full_obj": payload["p15_terminal"]["f1_assignment"]["full_gt"]["obj_at_25"],
        "p14_dino": payload["p14_terminal"]["f2_texture"]["scene_dinov3"],
        "p15_dino": payload["p15_terminal"]["f2_probe"]["scene_dinov3"],
        "p14_dE_real": payload["p14_terminal"]["f3_real"]["material_delta_e_real"],
        "p15_dE_real": payload["p15_terminal"]["f3_real"]["material_delta_e_real"],
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
