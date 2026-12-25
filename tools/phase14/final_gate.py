#!/usr/bin/env python3
"""Phase 14 frozen final gate (protocol v1, P0).

Reads ``configs/gate_p14.yaml`` and the per-task Phase 14 summary artifacts
under ``runs_p14`` (or an explicit ``--summary`` JSON) and emits
``final_gate.json`` with two-state pass/fail for F1-F5.  Missing/failed
measurements fail closed and are reported as ``passed=false`` with a reason
(never silently passed).

    python3 tools/phase14/final_gate.py --dry-run
    python3 tools/phase14/final_gate.py --out /mnt/E/pixel2sim/runs_p14/final_gate.json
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
DEFAULT_CONFIG = ROOT / "configs" / "gate_p14.yaml"
DEFAULT_SUMMARY = Path("/mnt/E/pixel2sim/runs_p14/final_gate_inputs.json")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p14/final_gate.json")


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


def decision_value(m: dict[str, Any], base: str) -> Any:
    """Full denominator column is the absolute-threshold decision column."""
    full = m.get(f"{base}_full")
    return full if full is not None else m.get(base)


def _same_set_value(m: dict[str, Any], base: str) -> Any:
    return m.get(f"{base}_same_set")


def evaluate_f1(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F1"]["gates"]
    reasons: list[str] = []
    obj = _num(decision_value(m, "obj_at_25"))
    pair = _num(decision_value(m, "pair_at_10cm"))
    adj = _num(decision_value(m, "adjacency_pair_offset_median_m"))
    share = _num(m.get("measurement_residual_share"))
    cov = _num(m.get("closed_coverage_fixed_denominator_percent"))

    for name, value in (("obj_at_25", obj), ("pair_at_10cm", pair),
                        ("adjacency_pair_offset_median_m", adj),
                        ("measurement_residual_share", share),
                        ("closed_coverage_fixed_denominator_percent", cov)):
        if value is None:
            reasons.append(f"missing {name}")
    if obj is None or obj < g["obj_at_25"]["hard_min"]:
        reasons.append(f"obj_at_25 {obj} < hard min {g['obj_at_25']['hard_min']}")
    if cov is None or cov < g["closed_coverage_fixed_denominator_percent"]["hard_min"]:
        reasons.append(f"closed_coverage {cov} < hard min "
                       f"{g['closed_coverage_fixed_denominator_percent']['hard_min']}")
    if share is None or share > g["measurement_residual_share"]["hard_max"]:
        reasons.append(f"measurement_residual_share {share} > hard max "
                       f"{g['measurement_residual_share']['hard_max']}")
    if pair is None or pair < g["pair_at_10cm"]["hard_min"]:
        reasons.append(f"pair_at_10cm {pair} < hard min "
                       f"{g['pair_at_10cm']['hard_min']}")
    adj_gate = g["adjacency_pair_offset_median_m"]
    if adj is None or adj > adj_gate["hard_max"]:
        reasons.append(f"adjacency_pair_offset_median_m {adj} > hard max "
                       f"{adj_gate['hard_max']}")
    drop = None
    if adj is not None and adj_gate.get("baseline"):
        drop = (float(adj_gate["baseline"]) - adj) / float(adj_gate["baseline"])
        if drop < float(adj_gate["hard_drop_fraction_min"]):
            reasons.append(f"adjacency_pair_offset_median_m drop {drop:.4f} "
                           f"< hard min {adj_gate['hard_drop_fraction_min']}")

    # F1-4: GT unmatched decomposition closed loop (eval side only)
    decom = g["gt_unmatched_decomposition"]
    if decom.get("hard"):
        if m.get("gt_unmatched_decomposition_recorded") is not True:
            reasons.append("GT unmatched decomposition not recorded")
        n_gt = m.get("gt_unmatched_gt_objects_total")
        if n_gt is None or int(n_gt) != int(decom["required_gt_objects"]):
            reasons.append(f"GT unmatched decomposition covers {n_gt} != "
                           f"{decom['required_gt_objects']} GT objects")
        causes = set(m.get("gt_unmatched_causes_covered") or [])
        missing = [c for c in decom["required_causes"] if c not in causes]
        if missing:
            reasons.append(f"GT unmatched decomposition missing causes: {missing}")
        if m.get("gt_unmatched_migration_matrix_recorded") is not True:
            reasons.append("GT unmatched post-repair migration matrix not recorded")

    # F1-5: split materialisation (>=3 of 5 proposals)
    split = g["entity_split_materialized"]
    if split.get("hard"):
        n_mat = m.get("entity_split_materialized_count")
        if n_mat is None or int(n_mat) < int(split["min_materialized"]):
            reasons.append(f"entity split materialised {n_mat} < "
                           f"{split['min_materialized']}")
        if m.get("entity_split_unit_test_passed") is not True:
            reasons.append("entity split unit test not passed")
        if m.get("entity_split_scene_integration_recorded") is not True:
            reasons.append("entity split scene integration not recorded")
        if m.get("entity_split_log_recorded") is not True:
            reasons.append("entity split per-scene log not recorded")

    # F1 online / discipline
    online = g["entity_reconstruction_online"]
    if online.get("hard"):
        for key, label in (
                ("entity_unit_test_passed", "entity reconstruction unit test not passed"),
                ("migration_matrix_recorded", "entity migration matrix not recorded"),
                ("entity_per_scene_log_recorded", "entity per-scene log not recorded"),
                ("entity_attribution_table_recorded", "entity attribution table not recorded"),
                ("entity_split_materialized", "entity split not materialised")):
            if m.get(key) is not True:
                reasons.append(label)
    if m.get("bridge_table_recorded") is not True:
        reasons.append("bridge table comparison not recorded")
    if m.get("dual_column_recorded") is not True:
        reasons.append("same-set + full dual column not recorded")
    soft = {
        "obj_at_25_ge_0.50": obj is not None and obj >= g["obj_at_25"]["soft_min"],
    }
    detail = {
        "obj_at_25_full": obj,
        "obj_at_25_same_set": _same_set_value(m, "obj_at_25"),
        "pair_at_10cm_full": pair,
        "pair_at_10cm_same_set": _same_set_value(m, "pair_at_10cm"),
        "adjacency_pair_offset_median_m": adj,
        "adjacency_pair_offset_drop_fraction": drop,
        "measurement_residual_share": share,
        "closed_coverage_fixed_denominator_percent": cov,
    }
    return gate_state(m | detail, not reasons, reasons, soft)


def evaluate_f2(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F2"]["gates"]
    reasons: list[str] = []
    dino = _num(m.get("scene_dinov3"))
    de = _num(m.get("material_delta_e_synth"))
    lighting = m.get("lighting_boundary_all_scenes_passed")
    if dino is None or dino < g["scene_dinov3"]["hard_min"]:
        reasons.append(f"scene_dinov3 {dino} < hard min "
                       f"{g['scene_dinov3']['hard_min']}")
    if de is None or de > g["material_delta_e_synth"]["hard_max"]:
        reasons.append(f"material_delta_e_synth {de} > hard max "
                       f"{g['material_delta_e_synth']['hard_max']}")
    if lighting is not True:
        reasons.append(f"synthetic-domain lighting not all-scene pass "
                       f"({m.get('lighting_scenes_passed')}/9)")
    if m.get("same_arm_rule_satisfied") is not True:
        reasons.append("three photometric constraints not from the same delivered arm")
    if m.get("delivered_arm") in (None, ""):
        reasons.append("delivered arm not recorded")
    lib = m.get("texture_prior_library") or {}
    lg = g["texture_prior_library"]
    if lib.get("categories_count") is None or int(lib["categories_count"]) < int(lg["min_categories"]):
        reasons.append(f"texture prior categories {lib.get('categories_count')} < {lg['min_categories']}")
    for cat, info in (lib.get("categories") or {}).items():
        n = (info or {}).get("n_samples")
        if n is None or int(n) < int(lg["min_samples_per_category"]):
            reasons.append(f"texture prior category {cat} samples {n} < {lg['min_samples_per_category']}")
        if (info or {}).get("param_hash") in (None, ""):
            reasons.append(f"texture prior category {cat} param_hash missing")
        hold = (info or {}).get("holdout") or {}
        res = _num(hold.get("residual_median"))
        if hold.get("passed") is not True or res is None or \
                res > float(lg["fit_sample_residual_median_max"]):
            reasons.append(f"texture prior category {cat} holdout validation not passed "
                           f"(residual {res})")
    if lib.get("usage_proof_recorded") is not True:
        reasons.append("texture prior delivery-arm usage proof not recorded")
    if lib.get("schema_recorded") is not True:
        reasons.append("texture prior schema not recorded")
    if lib.get("fit_quality_correction_recorded") is not True:
        reasons.append("texture prior fit-quality correction not recorded")
    audit = m.get("clean_render_audit") or {}
    if audit.get("geometry_clean") is not True or audit.get("texture_clean") is not True:
        reasons.append("clean render audit geometry/texture check failed")
    checks = g["clean_render_audit_four_check"]
    src = audit.get("texture_source_assertions") or {}
    for key in ("no_image_file_assets", "no_observation_hashes",
                "procedural_param_source_recorded",
                "generation_input_whitelist", "param_hash_provenance"):
        if src.get(key) is not True:
            reasons.append(f"clean audit four-check field missing/false: {key}")
    if audit.get("four_check_passed") is not True:
        reasons.append("clean audit four-check not passed")
    if int(audit.get("pass_scenes") or 0) < int(checks["required_pass_scenes"]):
        reasons.append(f"clean audit pass_scenes {audit.get('pass_scenes')} < "
                       f"{checks['required_pass_scenes']}")
    rsi = m.get("rsi_parts_non_regression") or {}
    rg = g["rsi_parts_non_regression"]
    if int(rsi.get("parts_scenes_with_rsi") or 0) < int(rg["required_pass_scenes"]):
        reasons.append(f"RSI parts scenes {rsi.get('parts_scenes_with_rsi')} < "
                       f"{rg['required_pass_scenes']}")
    cov = _num(rsi.get("coverage_percent"))
    if cov is None or cov < float(rg["baseline_coverage_percent"]) - 1e-9:
        reasons.append(f"coverage non-regression failed: {cov} < "
                       f"{rg['baseline_coverage_percent']}")
    attr = m.get("attribution") or {}
    for factor in ("baseline", "prior_only", "highfreq_only", "combo"):
        if factor not in attr:
            reasons.append(f"four-arm attribution missing {factor}")
    return gate_state(m | {"scene_dinov3": dino,
                            "material_delta_e_synth": de,
                            "lighting_boundary_all_scenes_passed": lighting},
                      not reasons, reasons)


def evaluate_f3(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F3"]
    reasons: list[str] = []
    c5 = m.get("ycb_c5_passed")
    if c5 is None or int(c5) < int(g["ycb_c5"]["hard_min"]):
        reasons.append(f"YCB C5 {c5} < {g['ycb_c5']['hard_min']}/5")
    if m.get("c5_attribution_to_frozen_baseline_recorded") is not True:
        reasons.append("C5 attribution to frozen baseline not recorded")
    if m.get("lighting_boundary_all_scenes_passed") is not True:
        reasons.append("real-domain lighting not all-scene pass")
    de = _num(m.get("material_delta_e_real"))
    if de is None or de > g["material_delta_e"]["hard_max"]:
        reasons.append(f"material_delta_e_real {de} > hard max "
                       f"{g['material_delta_e']['hard_max']}")
    ps = g["plan_stability"]
    jac = _num(m.get("plan_stability_jaccard"))
    if jac is None or jac < ps["pipeline_jaccard_hard_min"]:
        reasons.append(f"plan_stability_jaccard (pipeline) {jac} < "
                       f"{ps['pipeline_jaccard_hard_min']}")
    if m.get("plan_stability_two_runs_recorded") is not True:
        reasons.append("same-input two-plan stability check not recorded")
    dup = m.get("planning_duplicate_or_stacking_new")
    if dup is None or int(dup) > int(ps["duplicate_or_stacking_new_max"]):
        reasons.append(f"planning duplicate/stacking new {dup} > 0")
    if m.get("cold_start_rerun_recorded") is not True:
        reasons.append("cold-start (cache disabled) planning rerun not recorded")
    hit = _num(m.get("plan_cache_hit_rate"))
    if hit is None:
        reasons.append("plan cache hit rate not recorded")
    if m.get("bare_llm_jaccard_disclosure_recorded") is not True:
        reasons.append("bare LLM plan Jaccard disclosure not recorded")
    bare = _num(m.get("bare_llm_jaccard_mean"))
    if bare is None or bare > ps["bare_llm_disclosure"]["baseline_range"][1]:
        reasons.append(f"bare LLM Jaccard disclosure value invalid: {bare}")
    if m.get("entity_improvement_migration_recorded") is not True:
        reasons.append("P1 entity improvement migration to real domain not recorded")
    obb = g["obb_trust_gate"]
    if m.get("obb_trust_gate_matrix_recorded") is not True:
        reasons.append("OBB trust gate matrix not recorded")
    if m.get("obb_trust_gate_unit_tests_passed") is not True:
        reasons.append("OBB trust gate unit tests not passed")
    if int(m.get("obb_positive_examples") or 0) < int(obb["min_positive_examples"]):
        reasons.append("OBB gate positive examples < 2")
    if int(m.get("obb_negative_examples") or 0) < int(obb["min_negative_examples"]):
        reasons.append("OBB gate negative examples < 2")
    cov = _num(m.get("obb_gate_log_coverage_fraction"))
    if cov is None or cov < float(obb["log_coverage_fraction"]):
        reasons.append(f"OBB gate log coverage {cov} < {obb['log_coverage_fraction']}")
    if m.get("hb_carried_reference_disclosed") is not True:
        reasons.append("HB carried-reference disclosure not recorded")
    return gate_state(m | {"ycb_c5_passed": c5,
                            "material_delta_e_real": de,
                            "plan_stability_jaccard": jac},
                      not reasons, reasons)


def evaluate_f4(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F4"]
    reasons: list[str] = []
    if m.get("method_arm_experiment_completed") is not True:
        reasons.append("method-arm experiment not completed")
    if m.get("method_arm_documented") is not True:
        reasons.append("method-arm experiment not documented")
    if m.get("prereg_criteria_applied") is not True:
        reasons.append("preregistered method-arm criteria not applied")
    if m.get("prereg_criteria_file") != g["attribution_prereg"]["criteria_file"]:
        reasons.append("preregistered criteria file mismatch")
    if m.get("reproduction_arm_recorded") is not True:
        reasons.append("reproduction arm not recorded")
    if m.get("combination_arm_recorded") is not True:
        reasons.append("combination arm not recorded")
    if m.get("same_perception_same_input_same_instrument") is not True:
        reasons.append("combination arm not same perception/input/instrument")
    gain = _num(m.get("net_gain_full_obj_at_25"))
    if gain is None or gain < g["gates"]["net_gain_full_obj_at_25"]["hard_min"]:
        reasons.append(f"net_gain_full_obj_at_25 {gain} < hard min "
                       f"{g['gates']['net_gain_full_obj_at_25']['hard_min']}")
    if m.get("scenes_count") != 9:
        reasons.append(f"method-arm scenes {m.get('scenes_count')} != 9")
    return gate_state(m | {"net_gain_full_obj_at_25": gain},
                      not reasons, reasons)


def evaluate_f5(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F5"]
    reasons: list[str] = []
    for key, required in (g.get("completion_checks") or {}).items():
        if required is True and m.get(key) is not True:
            reasons.append(f"completion check {key} not satisfied")
    if m.get("frozen_files_checked") != g["freeze_required"]["file_level_count"]:
        reasons.append(f"frozen files checked {m.get('frozen_files_checked')} != 9")
    if m.get("closeout_paper_tier") not in ("achieved", "not_achieved"):
        reasons.append("closeout paper tier verdict not recorded")
    if m.get("merge_required", True) and m.get("merged_to_main") is not True:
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
    for key in ("F1", "F2", "F3", "F4", "F5"):
        st = gate[key]
        print(f"{key}: {'PASS' if st['passed'] else 'FAIL'}"
              + (f" ({'; '.join(st['reasons'])})" if st["reasons"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
