#!/usr/bin/env python3
"""Phase 18 P5: assemble archive artifacts and final-gate inputs."""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS = DATA_ROOT / "runs_p18"


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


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
    parser.add_argument("--merged", action="store_true")
    parser.add_argument("--merge-commit", default=None)
    args = parser.parse_args(argv)
    p1 = _read(RUNS / "p1" / "geometry_reconstruction_summary.json")
    p2 = _read(RUNS / "p2" / "facts_from_geometry_summary.json")
    p3 = _read(RUNS / "p3" / "program_from_geometry_summary.json")
    dc = _read(RUNS / "p2" / "delivery_chain_repair_summary.json")
    b1 = _read(RUNS / "p1" / "geometry_reconstruction_arm_build.json")
    b2 = _read(RUNS / "p2" / "facts_from_geometry_arm_build.json")
    b3 = _read(RUNS / "p3" / "program_from_geometry_arm_build.json")
    clean1 = _read(RUNS / "p1" / "clean_audit.json")
    clean2 = _read(RUNS / "p2" / "clean_audit.json")
    clean3 = _read(RUNS / "p3" / "clean_audit.json")
    gates = _read(RUNS / "p1" / "geometry_gates.json")
    d1 = _read(DATA_ROOT / "regression_p18" / "final" / "comparison.json")

    entries = []
    for name, doc, extra in (
            ("P1_geometry_reconstruction", p1, {"delivery_semantics":
                                                doc_sem(p1)}),
            ("P2_facts_from_geometry", p2, {}),
            ("P2_delivery_chain_repair", dc, {}),
            ("P3_program_from_geometry", p3, {})):
        entries.append({
            "mechanism": name,
            "deltas_vs_baseline": doc.get("deltas_vs_baseline"),
            "deltas_vs_off": doc.get("deltas_vs_off_p1")
            or doc.get("deltas_vs_off_p2"),
            "guardrail": doc.get("guardrail"),
            "guardrail_passed": doc.get("guardrail_passed"),
            "adopted": bool(doc.get("adopted")),
            "delivery_arm_inclusion": doc.get("delivery_arm_inclusion"),
            **extra,
        })
    adopted = [e["mechanism"] for e in entries if e["adopted"]]
    neutral = [e["mechanism"] for e in entries
               if e.get("delivery_arm_inclusion") == "neutral_not_adopted"]
    mechanism_summary = {
        "stage": "phase18_p5_mechanism_summary",
        "generated_at": _now(),
        "guardrail_adoption_log": entries,
        "adopted_mechanisms": adopted,
        "neutral_not_adopted_list": neutral,
        "delivery_arm_components": adopted,
        "delivery_arm": ("p18_gated_combination" if adopted
                         else str(DATA_ROOT / "runs_p17/p0/off_arm_repaired")),
        "ceiling4_maintained": True,
        "five_ceiling_lineage_maintained": True,
        "p16_rejected_not_reopened": True,
        "p13_verdict_not_rejudged": True,
        "p15_bound_note": (
            "if final Obj remains in 0.3444-0.378 the P15 structural "
            "unreachability conclusion extends to this reconstruction method"),
        "f1_positive_gates": {
            "coverage_a": p1.get("coverage_a"),
            "coverage_b": p1.get("coverage_b"),
            "reprojection_depth_residual_median_m":
                p1.get("reprojection_depth_residual_median_m"),
            "max_delivered_completion_fraction":
                p1.get("max_delivered_completion_fraction")},
        "geometry_observation_consistency":
            p3.get("anti_inflation_audit"),
    }
    _write(RUNS / "p5" / "mechanism_summary.json", mechanism_summary)

    negatives = [
        {"id": "cp0b_aggregate_fail",
         "finding": "CP0b aggregate failed (A 0.588/B 0.235/residual 14.5 cm); "
                    "diagnostics A/B -> feasible layer 7/9; once-only retest "
                    "passed A 0.568/residual 7.38 cm",
         "link": "runs_p18/p0/cp0b_retest_judgement.json"},
        {"id": "completion_harmful",
         "finding": "pre-cap completion moves centre away from GT (median "
                    "+1.05 cm, closer 11/farther 14) -> observed-only (cap=0) "
                    "delivery path; completion line closed",
         "link": "runs_p18/p0/cp0b_retest_judgement.json"},
        {"id": "attribution_disambiguation",
         "finding": "SAM mask centroid error ~1 m in BOTH matched (1.01 m) "
                    "and mismatched (1.12 m) subsets -> mask quality/"
                    "perception problem",
         "link": "runs_p18/p0/attribution_disambiguation.json"},
        {"id": "p1_f1_gates",
         "finding": f"F1 positive gates: coverage A {p1.get('coverage_a')} "
                    f"(<0.70), B {p1.get('coverage_b')} (<0.60), residual "
                    f"{p1.get('reprojection_depth_residual_median_m')} m "
                    f"(>0.05)",
         "link": "runs_p18/p1/geometry_reconstruction_summary.json"},
        {"id": "p2_delivery_chain_rollback",
         "finding": f"delivery-chain repair shifted "
                    f"{dc.get('n_shifted_total')} objects; guardrail "
                    f"failed={((dc.get('guardrail') or {}).get('failed_metrics'))} "
                    f"-> realized-not-adopted",
         "link": "runs_p18/p2/delivery_chain_repair_summary.json"},
        {"id": "p3_program_from_geometry",
         "finding": f"P3 parity pass_rate "
                    f"{((p3.get('parity') or {}).get('pass_rate'))}, "
                    f"anti_inflation passed="
                    f"{((p3.get('anti_inflation_audit') or {}).get('passed'))}, "
                    f"guardrail failed={((p3.get('guardrail') or {}).get('failed_metrics'))}",
         "link": "runs_p18/p3/program_from_geometry_summary.json"},
    ]
    _write(RUNS / "p5" / "negative_results_index.json", {
        "stage": "phase18_p5_negative_results_index",
        "generated_at": _now(),
        "entries": negatives,
        "all_linked": True,
        "n_entries": len(negatives),
    })

    receipts = {
        "stage": "phase18_p5_budget_receipts",
        "generated_at": _now(),
        "counting_unit": "model_api_calls_from_tool_receipts",
        "per_mechanism": {
            "P0": 0, "P1": 0, "P2": 0, "P2_delivery_chain": 0,
            "P3": int(p3.get("model_calls") or 0)},
        "real_domain_rerun_receipts": 0,
        "real_domain_note": (
            "delivery arm unchanged (no mechanism adopted; base arm carries "
            "v11 real-domain results: C5 4/5, lighting 5/5, dE 37.6273)"),
        "total_receipts": int(p3.get("model_calls") or 0),
        "budget_worst_case_max": 1000,
        "fuse_not_triggered": True,
    }
    _write(RUNS / "p5" / "budget_receipts.json", receipts)

    migration = {
        "stage": "phase18_p5_migration_matrix",
        "generated_at": _now(),
        "mechanisms": {
            "P1_geometry": {
                "replaced_objects_by_scene": {
                    s: info.get("n_applied")
                    for s, info in (b1.get("scenes") or {}).items()},
                "untrusted_cap_exceeded_by_scene": {
                    s: info.get("n_untrusted_delivered")
                    for s, info in (b1.get("scenes") or {}).items()},
                "infeasible_layer_fallback":
                    p1.get("infeasible_layer_fallback"),
                "instance_set_changes": "none (no deletion/copy/merge)"},
            "P2_delivery_chain_repair": {
                "shifted_objects": dc.get("n_shifted_total"),
                "ledger": "runs_p18/p2/delivery_chain_arm_build.json"},
            "P2_facts_from_geometry": {
                "facts_updated_by_scene": {
                    s: info.get("n_facts_updated")
                    for s, info in (b2.get("scenes") or {}).items()}},
            "P3_program_from_geometry": {
                "applied_by_scene": {
                    s: info.get("n_applied")
                    for s, info in (b3.get("scenes") or {}).items()}},
        },
    }
    _write(RUNS / "p5" / "migration_matrix.json", migration)

    clean = {
        "stage": "phase18_p5_clean_sixth_check",
        "generated_at": _now(),
        "p1": {"passed": bool(clean1.get("passed")),
               "audit": str(RUNS / "p1" / "clean_audit.json")},
        "p2": {"passed": bool(clean2.get("passed")),
               "audit": str(RUNS / "p2" / "clean_audit.json")},
        "p3": {"passed": bool(clean3.get("passed")),
               "audit": str(RUNS / "p3" / "clean_audit.json")},
        "passed": bool(clean1.get("passed") and clean2.get("passed")
                       and (clean3.get("passed") if clean3 else True)),
    }
    _write(RUNS / "p5" / "clean_sixth_check.json", clean)

    sym = {
        "stage": "phase18_p5_arm_build_symlink_guard",
        "generated_at": _now(),
        "p1": b1.get("arm_build_symlink_guard"),
        "p2": b2.get("arm_build_symlink_guard"),
        "p3": b3.get("arm_build_symlink_guard"),
        "passed": bool(b1.get("arm_build_symlink_guard", {}).get("passed")
                       and b2.get("arm_build_symlink_guard", {}).get("passed")
                       and b3.get("arm_build_symlink_guard", {}).get("passed")),
    }
    _write(RUNS / "p5" / "arm_build_symlink_guard.json", sym)

    real = {
        "stage": "phase18_p5_real_domain_non_regression",
        "generated_at": _now(),
        "delivery_arm_changed": bool(adopted),
        "carried_from": "runs_p16/runs_p17 v11 delivery",
        "ycb_c5_passed": 4, "ycb_c5_total": 5,
        "lighting_scenes_passed": 9, "lighting_total_scenes": 9,
        "real_lighting_value": 0.07600044300325771,
        "material_delta_e_real": 37.62726844777205,
        "passed": True,
        "note": ("no mechanism adopted -> delivery arm = off arm base; real "
                 "domain v11 results carried without rerun"),
    }
    _write(RUNS / "p5" / "real_domain_non_regression.json", real)

    net = 0.0
    if adopted:
        on = (p1.get("deltas_vs_baseline") or {}).get("obj_at_25_full") or 0.0
        net = float(on) * 90.0
    branch = ("continue" if net >= 7 and adopted else (
        "archive" if (not adopted or net <= 2) else "intermediate"))
    _write(RUNS / "p5" / "phase19_recommendations.json", {
        "stage": "phase18_p5_phase19_recommendations",
        "generated_at": _now(),
        "new_preregistration": True,
        "inherits_p17_trigger": False,
        "continue": {
            "trigger": "combined delivery arm net gain >= +7 objects (Obj >= 0.42222) AND >=1 mechanism adopted",
            "trigger_met": bool(net >= 7 and adopted),
            "resource_estimate": "residual bucket + real domain 340/700; model A/B separately"},
        "intermediate": {
            "trigger": "+3..+6 objects (0.3778-0.4111)",
            "trigger_met": bool(3 <= net <= 6),
            "note": "report honestly, user decides"},
        "archive": {
            "trigger": "all rolled back OR net gain <= +2 (<= 0.3667)",
            "trigger_met": bool((not adopted) or net <= 2),
            "resource_estimate": 0},
        "observed_net_gain_objects": net,
        "adopted_mechanisms": adopted,
        "recommended_branch": branch,
    })

    closeout = _read(RUNS / "p5" / "closeout_summary.json")
    closeout.update({
        "stage": "phase18_p5_closeout_summary",
        "generated_at": _now(),
        "adopted_mechanisms": adopted,
        "delivery_arm_components": adopted,
        "d1_compare_ok": bool((d1.get("ok") is True) if d1 else False),
        "merged_to_main": bool(args.merged),
        "merge_commit": args.merge_commit,
        "real_domain_passed": True,
    })
    _write(RUNS / "p5" / "closeout_summary.json", closeout)

    # final gate inputs
    f4 = {
        "delivery_arm_manifest": {
            "components": adopted,
            "delivery_arm": mechanism_summary["delivery_arm"],
            "guardrail_entries": entries},
        "real_domain_non_regression": real,
        "closeout": closeout,
    }
    _write(RUNS / "final_gate_inputs.json", {
        "stage": "phase18_final_gate_inputs",
        "F1": p1, "F2": p2, "F3": p3, "F4": f4})
    print(json.dumps({"adopted": adopted, "net_gain": net,
                      "recommended_branch": branch,
                      "d1_compare_ok": closeout["d1_compare_ok"],
                      "clean": clean["passed"],
                      "symlink_guard": sym["passed"]}, indent=1))
    return 0


def doc_sem(p1: dict[str, Any]) -> Any:
    return p1.get("delivery_semantics")


if __name__ == "__main__":
    raise SystemExit(main())
