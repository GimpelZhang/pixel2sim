#!/usr/bin/env python3
"""Phase 12 frozen final gate (protocol v1, P0).

Reads ``configs/gate_p12.yaml`` and the per-task Phase 12 summary artifacts
under ``runs_p12`` (or an explicit ``--summary`` JSON) and emits
``final_gate.json`` with two-state pass/fail for F1-F6.  Missing/failed
measurements fail closed and are reported as ``passed=false`` with a reason
(never silently passed).

    python3 tools/phase12/final_gate.py --dry-run
    python3 tools/phase12/final_gate.py --out /mnt/E/pixel2sim/runs_p12/final_gate.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "gate_p12.yaml"
DEFAULT_SUMMARY = Path("/mnt/E/pixel2sim/runs_p12/final_gate_inputs.json")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p12/final_gate.json")


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def gate_state(values: dict[str, Any], passed: bool,
               reasons: list[str], soft: dict[str, bool] | None = None
               ) -> dict[str, Any]:
    out = {"values": values, "hard": True, "passed": bool(passed),
           "reasons": list(reasons)}
    if soft is not None:
        out["soft"] = soft
    return out


def evaluate_f1(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F1"]["gates"]
    reasons: list[str] = []
    obj = _num(m.get("obj_at_25"))
    share = _num(m.get("measurement_residual_share"))
    ocd = _num(m.get("ocd_cm"))
    for name, value in (("obj_at_25", obj), ("measurement_residual_share", share),
                        ("ocd_cm", ocd)):
        if value is None:
            reasons.append(f"missing {name}")
    if share is None or share > g["measurement_residual_share"]["hard_max"]:
        reasons.append(f"measurement_residual_share {share} > hard max")
    if obj is None or obj < g["obj_at_25"]["hard_min"]:
        reasons.append(f"obj_at_25 {obj} < hard min")
    if ocd is None or ocd > g["ocd_cm"]["hard_max"]:
        reasons.append(f"ocd_cm {ocd} > hard max")
    if m.get("residual_before_after_recorded") is not True:
        reasons.append("residual before/after comparison not recorded")
    if m.get("prior_purity_recorded") is not True:
        reasons.append("prior purity source disclosure not recorded")
    arms = cfg["F1"].get("causal_ablation_arms") or []
    abl = m.get("causal_ablation") or {}
    if m.get("causal_ablation_recorded") is not True or not all(
            arm in abl for arm in arms):
        reasons.append("causal ablation arms (prior_only/scale_only/both) not recorded")
    obb = g["obb_fit"]
    if m.get("obb_fit_unit_test_passed") is not True:
        reasons.append("OBB fit unit test not passed")
    if m.get("obb_fit_contribution_table_recorded") is not True:
        reasons.append("OBB fit contribution table not recorded")
    if m.get("obb_fit_docstring_consistent") is not True:
        reasons.append("OBB fit docstring not consistent with implementation")
    soft = {
        "obj_at_25_ge_0.50": obj is not None and obj >= g["obj_at_25"]["soft_min"],
        "ocd_cm_le_25": ocd is not None and ocd <= g["ocd_cm"]["soft_max"],
    }
    return gate_state(m | {"obj_at_25": obj, "measurement_residual_share": share,
                            "ocd_cm": ocd},
                      not reasons, reasons, soft)


def evaluate_f2(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F2"]["gates"]
    reasons: list[str] = []
    dino = _num(m.get("scene_dinov3"))
    de = _num(m.get("material_delta_e_synth"))
    cov = _num(m.get("closed_coverage_fixed_denominator_percent"))
    parts = m.get("parts_scenes_with_rsi")
    audit = m.get("clean_render_audit") or {}
    if dino is None or dino < g["scene_dinov3"]["hard_min"]:
        reasons.append(f"scene_dinov3 {dino} < hard min")
    if de is None or de > g["material_delta_e_synth"]["hard_max"]:
        reasons.append(f"material_delta_e_synth {de} > hard max")
    if cov is None or cov < g["closed_coverage_fixed_denominator_percent"]["hard_min"]:
        reasons.append(f"closed_coverage_fixed_denominator_percent {cov} < hard min")
    parts_min = int(g["parts_scenes_with_rsi"]["hard_min_scenes"])
    if parts is None or int(parts) < parts_min:
        reasons.append(f"parts_scenes_with_rsi {parts} < {parts_min}")
    if audit.get("geometry_clean") is not True or audit.get("texture_clean") is not True:
        reasons.append("clean render audit failed or missing")
    assertions = g["clean_render_audit"].get("texture_source_assertions") or {}
    src = audit.get("texture_source_assertions") or {}
    for key in assertions:
        if src.get(key) is not True:
            reasons.append(f"clean render texture source assertion missing: {key}")
    if audit.get("pass_scenes") is None:
        reasons.append("clean render audit pass_scenes missing")
    attr = m.get("attribution") or {}
    for factor in cfg["F2"].get("attribution_factors") or []:
        if factor not in attr:
            reasons.append(f"three-factor attribution missing {factor}")
    if m.get("coverage_rule_disclosure_recorded") is not True:
        reasons.append("coverage rule disclosure (P3 step 4) not recorded")
    return gate_state(m | {"scene_dinov3": dino,
                            "material_delta_e_synth": de,
                            "closed_coverage_fixed_denominator_percent": cov,
                            "parts_scenes_with_rsi": parts},
                      not reasons, reasons)


def evaluate_f3(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F3"]["gates"]
    reasons: list[str] = []
    pair = _num(m.get("pair_at_10cm"))
    adj = _num(m.get("adjacency_pair_offset_median_m"))
    if pair is None or pair < g["pair_at_10cm"]["hard_min"]:
        reasons.append(f"pair_at_10cm {pair} < hard min")
    adj_gate = g["adjacency_pair_offset_median_m"]
    if adj is None or adj > adj_gate["hard_max"]:
        reasons.append(f"adjacency_pair_offset_median_m {adj} > hard max")
    drop_fraction = None
    adj_baseline = _num(adj_gate.get("baseline"))
    drop_min = _num(adj_gate.get("hard_drop_fraction_min"))
    if drop_min is not None:
        if adj_baseline is None or adj is None or adj_baseline <= 0:
            reasons.append("adjacency_pair_offset_median_m drop condition missing baseline/value")
        else:
            drop_fraction = (adj_baseline - adj) / adj_baseline
            if drop_fraction < drop_min:
                reasons.append(
                    f"adjacency_pair_offset_median_m drop {drop_fraction:.4f} "
                    f"< hard min {drop_min}")
    cp = g["copypose_rules"]
    if m.get("copypose_rules_unit_test_passed") is not True:
        reasons.append("copypose rules unit test not passed")
    if m.get("copypose_per_scene_placement_log_recorded") is not True:
        reasons.append("copypose per-scene placement log not recorded")
    if m.get("copypose_integrated_with_layout_v2") is not True:
        reasons.append("copypose not integrated with P4 layout v2")
    guard = g["guardrail_no_tradeoff"]
    if guard.get("required"):
        opt_obj = _num(m.get("obj_at_25"))
        opt_ocd = _num(m.get("ocd_cm"))
        f1_obj = _num(m.get("f1_obj_at_25"))
        f1_ocd = _num(m.get("f1_ocd_cm"))
        if f1_obj is None or opt_obj is None or opt_obj < f1_obj:
            reasons.append(f"guardrail: obj {opt_obj} < F1 final {f1_obj}")
        if f1_ocd is None or opt_ocd is None or opt_ocd > f1_ocd:
            reasons.append(f"guardrail: ocd {opt_ocd} > F1 final {f1_ocd}")
    if m.get("independent_attribution_recorded") is not True:
        reasons.append("independent attribution not recorded")
    return gate_state(m | {"pair_at_10cm": pair,
                            "adjacency_pair_offset_median_m": adj,
                            "adjacency_pair_offset_drop_fraction": drop_fraction},
                      not reasons, reasons)


def evaluate_f4(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F4"]
    reasons: list[str] = []
    c5 = m.get("ycb_c5_passed")
    if c5 is None or int(c5) < int(g["ycb_c5"]["hard_min"]):
        reasons.append(f"YCB C5 {c5} < 3/5")
    if m.get("lighting_boundary_all_scenes_passed") is not True:
        reasons.append("real-domain lighting boundary not all-scene pass")
    de = _num(m.get("material_delta_e_real"))
    if de is None or de > g["material_delta_e"]["hard_max"]:
        reasons.append(f"material_delta_e_real {de} > hard max")
    jac = _num(m.get("plan_stability_jaccard"))
    if jac is None or jac < g["plan_stability"]["jaccard_hard_min"]:
        reasons.append(f"plan_stability_jaccard (pipeline) {jac} < hard min")
    if m.get("plan_stability_two_runs_recorded") is not True:
        reasons.append("same-input two-plan stability check not recorded")
    dup = m.get("planning_duplicate_or_stacking_new")
    if dup is None or int(dup) > int(g["plan_stability"]["duplicate_or_stacking_new_max"]):
        reasons.append(f"planning duplicate/stacking new {dup} > 0")
    if m.get("bare_llm_jaccard_disclosure_recorded") is not True:
        reasons.append("bare LLM plan Jaccard disclosure not recorded")
    return gate_state(m | {"ycb_c5_passed": c5,
                            "material_delta_e_real": de,
                            "plan_stability_jaccard": jac},
                      not reasons, reasons)


def evaluate_f5(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F5"]
    reasons: list[str] = []
    if m.get("instrument_archive_recorded") is not True:
        reasons.append("instrument comparison evidence archive not recorded")
    p = g["partnet_77"]
    if m.get("partnet_77_manifest_file_recorded") is not True:
        reasons.append("PartNet-77 manifest file not recorded")
    if m.get("partnet_77_manifest_sha256_recorded") is not True:
        reasons.append("PartNet-77 manifest sha256 not recorded")
    if m.get("partnet_77_request_response_recorded") is not True:
        reasons.append("PartNet-77 request/response record not recorded")
    if m.get("partnet_77_dataset_available") is not True:
        reasons.append("PartNet-77 official dataset not available")
    sampled = m.get("partnet_77_objects_sampled")
    if sampled is None or int(sampled) < int(p["sample_min_objects"]):
        reasons.append(f"PartNet-77 sampled {sampled} < {p['sample_min_objects']}")
    if m.get("partnet_77_measurement_recorded") is not True:
        reasons.append("PartNet-77 E.6 measurement not recorded")
    if m.get("partnet_77_footnote_recorded") is not True:
        reasons.append("PartNet asset/reconstruction limitation + pilot-500 sha256 footnote not recorded")
    r = g["range_oven"]
    if m.get("range_oven_root_cause_recorded") is not True:
        reasons.append("range_oven root cause not recorded")
    if m.get("range_oven_repro_script_recorded") is not True:
        reasons.append("range_oven repro script not recorded")
    if m.get("range_oven_impact_assessment_recorded") is not True:
        reasons.append("range_oven impact assessment not recorded")
    if m.get("range_oven_fix_or_qualitative_archive_recorded") is not True:
        reasons.append("range_oven fix or qualitative archive not recorded")
    if m.get("range_oven_qualitative_metric_credible_stated") is False:
        reasons.append("range_oven qualitative archive lacks metric credibility statement")
    return gate_state(m | {"partnet_77_objects_sampled": sampled},
                      not reasons, reasons)


def evaluate_f6(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F6"]
    reasons: list[str] = []
    checks = g.get("completion_checks") or {}
    if m.get("triple_column_table_recorded") is not True:
        reasons.append("triple-column final table missing")
    if m.get("debt_reconciliation_table_recorded") is not True:
        reasons.append("deviation-debt reconciliation table missing")
    if m.get("closeout_assessment_recorded") is not True:
        reasons.append("closeout assessment v2 missing")
    if m.get("phase13_recommendation_recorded") is not True:
        reasons.append("Phase 13 recommendation missing")
    if m.get("acceptance_report_recorded") is not True:
        reasons.append("acceptance report missing")
    if m.get("phase13_handoff_recorded") is not True:
        reasons.append("Phase 13 handoff missing")
    for key in checks:
        if m.get(key) is not True:
            reasons.append(f"completion check {key} not satisfied")
    if m.get("merge_required") and m.get("merged_to_main") is not True:
        reasons.append("merge to main not completed")
    return gate_state(m, not reasons, reasons)


def build_gate(summary: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "config_version": cfg.get("version"),
        "protocol_version": cfg.get("protocol_version"),
        "matched_set": cfg.get("matched_set"),
        "F1": evaluate_f1(summary.get("F1") or {}, cfg),
        "F2": evaluate_f2(summary.get("F2") or {}, cfg),
        "F3": evaluate_f3(summary.get("F3") or {}, cfg),
        "F4": evaluate_f4(summary.get("F4") or {}, cfg),
        "F5": evaluate_f5(summary.get("F5") or {}, cfg),
        "F6": evaluate_f6(summary.get("F6") or {}, cfg),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--summary", default=str(DEFAULT_SUMMARY))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    summary_path = Path(args.summary)
    summary = _json(summary_path) if summary_path.exists() else {}
    gate = build_gate(summary, cfg)
    if not args.dry_run:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(gate, indent=2, ensure_ascii=False,
                                  default=float) + "\n", encoding="utf-8")
        print(f"WROTE {out}")
    for key in ("F1", "F2", "F3", "F4", "F5", "F6"):
        st = gate[key]
        print(f"{key}: {'PASS' if st['passed'] else 'FAIL'}"
              + (f" ({'; '.join(st['reasons'])})" if st["reasons"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
