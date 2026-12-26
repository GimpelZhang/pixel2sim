#!/usr/bin/env python3
"""Phase 15 P6: machine-readable archive artifacts for the F4 checklist.

Writes under ``runs_p15/p5``:
  * ``negative_results_index.json`` — every negative result with a link to the
    deviations/corrections chain;
  * ``execution_deviations.json`` — deviation + correction entries;
  * ``budget_receipts.json`` — actual receipts vs CP0 budget;
  * ``inheritance_matrix.json`` — inherited mechanism dispositions;
  * ``phase16_recommendations.json`` — dual continue/archive recommendations
    with triggers and resource estimates.

    python3 tools/phase15/archive_artifacts.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS = DATA_ROOT / "runs_p15"
RUNS_P14 = DATA_ROOT / "runs_p14"


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-root", default=str(RUNS / "p5"))
    args = parser.parse_args(argv)
    out = Path(args.out_root)
    f1 = _read(RUNS / "p3" / "assignment_summary.json")
    f2 = _read(RUNS / "p4" / "joint_probe_summary.json")
    f3 = _read(RUNS / "p5" / "real_v11_summary.json")
    p0_audit = _read(RUNS / "p0" / "assignment_bucket_audit.json")
    bridge = _read(RUNS / "p0" / "bridge_table.json")
    now = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    dev_link = "runs_p15/p5/execution_deviations.json"
    acc_link = "docs/phase15/acceptance_report.md#执行偏差与补正"

    def _link_exists(link: str | None) -> bool:
        if not link:
            return False
        raw = str(link).split("#", 1)[0].strip()
        if not raw:
            return True
        path = Path(raw)
        candidates = [path] if path.is_absolute() else [ROOT.parent / path,
                                                        ROOT / path,
                                                        DATA_ROOT / path]
        return any(c.exists() for c in candidates)


    # ---- negative results index ------------------------------------------
    ce_tiers = ((p0_audit.get("buckets") or {}).get("center_error") or {}).get(
        "tier_counts") or {}
    repairable = int(ce_tiers.get("repairable") or 0) + int(
        ce_tiers.get("boundary") or 0)
    negative = [
        {"id": "p14_split_realized_not_adopted",
         "finding": ("P14 entity split arm materialised 5/5 proposals but the "
                     "guardrail rejected adoption (Pair 0.0576->0.0475); P15 "
                     "does not retroactively re-judge"),
         "anchor": "docs/phase14/entity_coverage.md",
         "correction_link": "docs/phase14/acceptance_report.md"},
        {"id": "p14_adjacency_model_rejected",
         "finding": ("P14 adjacency rules degraded Obj/Pair/OCD; P15 retried "
                     "the adjacency model as a guardrail candidate and "
                     "disclosed the retry outcome"),
         "anchor": "docs/phase14/entity_coverage.md",
         "correction_link": dev_link},
        {"id": "p14_method_arm_zero_gain",
         "finding": ("P14 F4 method-arm net gain 0.0000 < +0.05 "
                     "(oracle upper bound +0.0444 reference only)"),
         "anchor": "docs/phase14/method_arm.md",
         "correction_link": "docs/phase14/acceptance_report.md"},
        {"id": "p14_prior_holdout_unmet",
         "finding": ("v2 texture prior holdout residual 0.209/0.225/0.473 "
                     "> 0.15 threshold"),
         "anchor": "docs/phase14/photometric.md",
         "correction_link": dev_link},
        {"id": "p14_delta_e_floor_24_3",
         "finding": ("P14 bounded calibration-strength sweep found no "
                     "three-constraint intersection; ΔE floor ~24.3 > 20"),
         "anchor": "docs/phase14/photometric.md",
         "correction_link": dev_link},
        {"id": "p14_real_material_delta_e_unmet",
         "finding": ("P14 real-domain material ΔE 34.85 > 28 (chroma guardrail "
                     "adopted 2/5)"),
         "anchor": "docs/phase14/real_photos_v10.md",
         "correction_link": dev_link},
        {"id": "plan_bare_llm_disclosure",
         "finding": ("bare LLM plan Jaccard 0.352 (0.25-0.50) disclosed; the "
                     "pipeline column cannot replace the bare column"),
         "anchor": "docs/phase14/real_photos_v10.md",
         "correction_link": dev_link},
        {"id": "p15_p0_bridge_structural_warning",
         "finding": ("P0 bridge: wrong_assignment<=20 needs 36 fixes but the "
                     "diagnostic candidate pool is 30 and only "
                     f"{repairable} center rows are <=0.6 m; honest risk "
                     "recorded before execution"),
         "anchor": "docs/phase15/bridge_table.md",
         "correction_link": dev_link},
        {"id": "p15_center_hard_tier_residual",
         "finding": ("P0 center-error median 1.111 m; hard tier (>0.6 m) = "
                     f"{ce_tiers.get('hard')} rows left as residual (no forced "
                     "moves)"),
         "anchor": "docs/phase15/bridge_table.md",
         "correction_link": dev_link},
        {"id": "p15_f1_final",
         "finding": (f"F1 delivered arm {f1.get('delivered_arm')}: full Obj "
                     f"{f1.get('obj_at_25_full')}, wrong_assignment "
                     f"{f1.get('wrong_assignment_total')} (exchange "
                     f"{f1.get('wrong_assignment_exchange')} / center "
                     f"{f1.get('wrong_assignment_center')}), coverage "
                     f"{f1.get('closed_coverage_fixed_denominator_percent')}, "
                     "two-state verdict recorded against hard thresholds"),
         "anchor": "runs_p15/p3/assignment_summary.json",
         "correction_link": dev_link},
        {"id": "p15_f2_decision_tree",
         "finding": (f"F2 decision tree branch = {f2.get('decision_tree_branch')}; "
                     f"delivered arm DINOv3 {f2.get('scene_dinov3')}, ΔE "
                     f"{f2.get('material_delta_e_synth')}, lighting all pass "
                     f"{f2.get('lighting_boundary_all_scenes_passed')}"),
         "anchor": "runs_p15/p4/joint_probe_summary.json",
         "correction_link": dev_link},
        {"id": "p15_f3_final",
         "finding": (f"F3 v11: YCB C5 {f3.get('ycb_c5_passed')}/5 (pre-fix "
                     f"3/5 -> 4/5 after aggregation-bug fix re-solve; 000051 "
                     f"residual), lighting "
                     f"{f3.get('lighting_boundary_all_scenes_passed')}, "
                     f"material ΔE {f3.get('material_delta_e_real')} vs <=28, "
                     f"receipts {f3.get('total_receipts')}"),
         "anchor": "runs_p15/p5/real_v11_summary.json",
         "correction_link": dev_link},
        {"id": "p15_solver_object_pair_aggregation_defect",
         "finding": ("solve_scene_distance object-pair last-write overwrite "
                     "defect (multi-body objects): 000057 true min -0.0362 "
                     "masked by +0.0020; fixed via _merge_object_pair_distance "
                     "min aggregation (unit test 2 passed); re-solve 000057 "
                     "recovered, 000051 stalled at 4 pairs/-0.1132 m within "
                     "trust intervals; P14 verdict not re-judged"),
         "anchor": "runs_p15/p5/collision_fix_resolve_report.json",
         "correction_link": "docs/phase15/real_photos_v11.md"},
    ]
    _write(out / "negative_results_index.json", {
        "stage": "phase15_p6_negative_results_index",
        "generated_at": now,
        "entries": negative,
        "all_linked_to_deviations_or_corrections": all(
            _link_exists(e.get("correction_link")) for e in negative),
        "n_entries": len(negative),
    })

    # ---- execution deviations --------------------------------------------
    deviations = [
        {"id": "cp0_all_approved",
         "plan_clause": "CP0 budget/deterministic probe/fifth check",
         "actual": ("user approved all CP0 items: budget 562 typical / "
                    "<=1,000 worst, P4 probe zero model calls <=12 points "
                    "<=10 min wallclock each (diagnostic probe)"),
         "correction": "recorded in ledger and gate_p15.yaml"},
        {"id": "p0_bucket_and_bridge_prewarning",
         "plan_clause": "P0 56-bucket breakdown + feasibility bridge",
         "actual": ("56 buckets machine-readable (exchange 30 / center 26); "
                    "bridge flagged wrong_assignment<=20 structural shortfall "
                    "and hard-tier center 20/26"), "correction": acc_link},
        {"id": "p1_fingerprint_consensus_threshold",
         "plan_clause": "P1 instance fingerprint (exchange bucket)",
         "actual": ("multi-view consensus >=3 views required for secondary "
                    "instance materialisation; outcome documented in "
                    "docs/phase15/instance_fingerprint.md"),
         "correction": acc_link},
        {"id": "p2_center_recovery_scope",
         "plan_clause": "P2 center precision recovery",
         "actual": ("only bounded measurement recheck + support contact; hard "
                    "tier left as residual; guardrail outcome documented in "
                    "docs/phase15/center_recovery.md"), "correction": acc_link},
        {"id": "p3_coverage_adjacency",
         "plan_clause": "P3 coverage accounting fix + guarded adjacency retry",
         "actual": ("coverage accounting v2 invariant preserved; adjacency "
                    "retry outcome documented in "
                    "docs/phase15/coverage_adjacency.md"), "correction": acc_link},
        {"id": "p4_probe_bounded_once",
         "plan_clause": "P4 delta-E floor probe (conditional, one-shot)",
         "actual": (f"sweep points {f2.get('sweep_points_total')} (<=12), "
                    f"per-point wallclock minutes "
                    f"{f2.get('per_point_wallclock_minutes_max', f2.get('per_point_gpu_minutes_max'))} "
                    "(<=10), model calls 0; decision branch "
                    f"{f2.get('decision_tree_branch')}"),
         "correction": acc_link},
        {"id": "p5_v11_full_pipeline_rerun",
         "plan_clause": "P5 v11 full-pipeline rerun (non cache-only)",
         "actual": (f"fresh Phase 5 runner + fresh plan cache; receipts "
                    f"{f3.get('total_receipts')}; per-scene chroma/exposure "
                    f"calibration swept on all 5 scenes, adopted "
                    f"{f3.get('calibrated_scenes')}; solver aggregation fix "
                    f"re-solve recovered 000057 -> C5 4/5, 000051 residual "
                    f"honest"),
         "correction": acc_link},
        {"id": "p5_solver_aggregation_defect_fix",
         "plan_clause": "P5 collision solver repair chain",
         "actual": ("solve_scene_distance object-pair aggregation defect fixed "
                    "(min over body pairs, unit test) and v11 re-solved with "
                    "zero model calls: 000057 recovered, 000051 residual; "
                    "P14 verdict not re-judged"),
         "correction": acc_link},
        {"id": "cp1_cp2_review_and_rulings",
         "plan_clause": "CP1/CP2 design review",
         "actual": ("CP1 confirmed P1/P2/P3 rulings and structural "
                    "unreachability; CP2 confirmed P4/v11 parameters and "
                    "ruled the solver aggregation fix + re-solve"),
         "correction": acc_link},
        {"id": "dinov3_literal_gate_disclosure",
         "plan_clause": "F1 anti-regression DINOv3 threshold",
         "actual": ("gate literal 0.6585 vs raw P14 baseline 0.6584620916 "
                    "(3.8e-5 gap) disclosed; debug branch corrects hard_min "
                    "to exact baseline parity without relaxing intent"),
         "correction": acc_link},
        {"id": "sealed_no_retroactive_statement",
         "plan_clause": "Phase 8-14 sealed verdicts",
         "actual": ("Phase 8-14 verdicts/terminal values unchanged; P15 "
                    "solver defect and all rollbacks recorded only for P15/"
                    "Phase 16"),
         "correction": acc_link},
        {"id": "final_d1_attempt1_tire_inflator_drift",
         "plan_clause": "Final D1 two-run compare",
         "actual": ("attempt1 keep-traced (759/30/0 both runs; one object fit "
                    "drift made compare=false); idle machine rerun final2 "
                    "compare ok=true; tolerance not relaxed"),
         "correction": acc_link},
    ]
    _write(out / "execution_deviations.json", {
        "stage": "phase15_p6_execution_deviations",
        "generated_at": now,
        "entries": deviations,
        "n_entries": len(deviations),
        "corrections_chain": [
            "docs/phase15/protocol.md",
            "docs/phase15/bridge_table.md",
            "docs/phase15/acceptance_report.md#执行偏差与补正",
            "runs_p15/p5/negative_results_index.json",
        ],
    })

    # ---- budget receipts --------------------------------------------------
    phase5_calls = int(f3.get("phase5_calls") or 0)
    cold_calls = int(f3.get("cold_start_calls") or 0)
    f2_calls = int(f2.get("model_calls") or 0)
    f1_calls = int(f1.get("model_calls") or 0)
    entries = [
        {"item": "P1/P2/P3 deterministic mechanisms (P15)", "receipts": f1_calls,
         "note": "zero model calls"},
        {"item": "P4 delta-E probe (P15)", "receipts": f2_calls,
         "note": "deterministic GPU sweep, zero model calls"},
        {"item": "P5 YCB v11 full-pipeline rerun (Phase 5 runner)",
         "receipts": phase5_calls, "note": "fresh full pipeline (non cache-only)"},
        {"item": "P5 cold-start planning probe", "receipts": cold_calls,
         "note": "bounded spare budget probe"},
    ]
    total = sum(int(e["receipts"]) for e in entries)
    _write(out / "budget_receipts.json", {
        "stage": "phase15_p6_budget_receipts",
        "generated_at": now,
        "counting_unit": "receipts",
        "entries": entries,
        "total_receipts": total,
        "budget_typical": 562,
        "budget_worst_case_max": 1000,
        "within_budget": bool(total <= 1000),
        "fuse_rule": ("repair rounds >3 per scene OR rerun >1 batch -> stop "
                      "and report consumption"),
    })

    # ---- inheritance matrix ----------------------------------------------
    adopted = f1.get("adopted_switches") or {}
    rejected = f1.get("rejected_mechanisms") or {}
    rows = [
        {"mechanism": "P14 entity merge_refine (containment refinement)",
         "source": "Phase 14 delivered arm",
         "p15_disposition": "inherited in baseline run arm",
         "evidence": "runs_p15/p3/assignment_summary.json"},
        {"mechanism": "P14 entity split materialisation",
         "source": "Phase 14 realized-not-adopted",
         "p15_disposition": "not reactivated (P14 guardrail rollback stands)",
         "evidence": "docs/phase14/entity_coverage.md"},
        {"mechanism": "P15 P1 instance fingerprint (observation statistics)",
         "source": "Phase 15 P1",
         "p15_disposition": ("adopted" if adopted.get("instance_fingerprint")
                             else "rejected/realized-not-adopted"),
         "evidence": "docs/phase15/instance_fingerprint.md"},
        {"mechanism": "P15 P2 placement refinement v2 (recheck+support)",
         "source": "Phase 15 P2",
         "p15_disposition": ("adopted" if adopted.get("placement_refine_v2")
                             else "rejected/realized-not-adopted"),
         "evidence": "docs/phase15/center_recovery.md"},
        {"mechanism": "P15 P3 guarded adjacency retry",
         "source": "Phase 15 P3",
         "p15_disposition": ("adopted" if adopted.get("adjacency")
                             else "rejected/realized-not-adopted"),
         "evidence": "docs/phase15/coverage_adjacency.md"},
        {"mechanism": "OBB trust gate matrix",
         "source": "Phase 13 frozen gate record",
         "p15_disposition": "carried (unit tests re-run in F3)",
         "evidence": "runs_p15/p5/real_v11_summary.json"},
        {"mechanism": "P14 photometric calibration sweep_it3 appearance",
         "source": "Phase 14 delivered F2 arm",
         "p15_disposition": ("inherited reference + P4 bounded joint probe"),
         "evidence": "docs/phase15/delta_e_probe.md"},
        {"mechanism": "solve_scene_distance object-pair aggregation (P15 fix)",
         "source": "Phase 14 collision solver (shared module)",
         "p15_disposition": ("defect fixed (min over body pairs) + unit test; "
                             "re-solve v11: 000057 recovered, 000051 residual; "
                             "P14 verdict not re-judged"),
         "evidence": "docs/phase15/real_photos_v11.md"},
        {"mechanism": "HB contrast reference",
         "source": "Phase 10 HB v1",
         "p15_disposition": "carried reference only (historical disclosure)",
         "evidence": "runs_p15/p5/real_v11_summary.json"},
    ]
    _write(out / "inheritance_matrix.json", {
        "stage": "phase15_p6_inheritance_matrix",
        "generated_at": now,
        "rows": rows,
        "n_rows": len(rows),
        "rejected_mechanisms_disclosed": rejected,
    })

    # ---- Phase 16 dual recommendations -----------------------------------
    repairable_total = ("repairable", int(ce_tiers.get("repairable") or 0) + int(
        ce_tiers.get("boundary") or 0))
    continue_trigger_met = bool(repairable_total[1] >= 15)
    _write(out / "phase16_recommendations.json", {
        "stage": "phase15_p6_phase16_recommendations",
        "generated_at": now,
        "continue": {
            "recommendation": (
                "继续：仅当 wrong_assignment 可修子集 >=15 且桥表收益区间仍可及"),
            "trigger": ("wrong_assignment repairable subset >=15 AND bridge "
                        "yield range still reachable"),
            "trigger_met_after_p15": continue_trigger_met,
            "observed_repairable_subset": repairable_total[1],
            "observed_repairable_tier": repairable_total[0],
            "resource_estimate": {
                "model_calls_typical": 500,
                "model_calls_worst_case_max": 1000,
                "note": ("对象级重作者/测量底座重做或新范式；含全量重跑与"
                         "对象级 authoring 预算；遗留：collision_solve 聚合"
                         "缺陷已修，000051 trust 区间残留需新约束或授权")},
        },
        "archive": {
            "recommendation": "封存：档线差距与五天花板谱系完备时以 Phase 15 终态入档",
            "trigger": ("tier gap and five-ceiling lineage complete "
                        "(archive-grade closeout obligation)"),
            "trigger_met_after_p15": True,
            "resource_estimate": {"model_calls_typical": 0,
                                  "model_calls_worst_case_max": 0,
                                  "note": "归档封存无需额外模型调用"},
        },
        "fifth_ceiling_rewrite_obligation": {
            "required_if_f2_breaks_floor": True,
            "f2_branch": f2.get("decision_tree_branch"),
            "rewrite_applied": bool(f2.get("decision_tree_branch") == "pass"),
        },
    })
    print(f"WROTE archive artifacts under {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
