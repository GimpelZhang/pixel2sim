#!/usr/bin/env python3
"""Phase 11 frozen final gate (protocol v1, P0).

Reads ``configs/gate_p11.yaml`` and the per-task Phase 11 summary artifacts
under ``runs_p11`` (or an explicit ``--summary`` JSON) and emits
``final_gate.json`` with two-state pass/fail for F1-F6.  Missing/failed
measurements fail closed and are reported as ``passed=false`` with a reason
(never silently passed).

    python3 tools/phase11/final_gate.py --dry-run
    python3 tools/phase11/final_gate.py --out /mnt/E/pixel2sim/runs_p11/final_gate.json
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
DEFAULT_CONFIG = ROOT / "configs" / "gate_p11.yaml"
DEFAULT_SUMMARY = Path("/mnt/E/pixel2sim/runs_p11/final_gate_inputs.json")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p11/final_gate.json")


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
    pair = _num(m.get("pair_at_10cm"))
    ocd = _num(m.get("ocd_cm"))
    share = _num(m.get("measurement_residual_share"))
    for name, value in (("obj_at_25", obj), ("pair_at_10cm", pair),
                        ("ocd_cm", ocd),
                        ("measurement_residual_share", share)):
        if value is None:
            reasons.append(f"missing {name}")
    if obj is None or obj < g["obj_at_25"]["hard_min"]:
        reasons.append(f"obj_at_25 {obj} < hard min")
    if pair is None or pair < g["pair_at_10cm"]["hard_min"]:
        reasons.append(f"pair_at_10cm {pair} < hard min")
    if ocd is None or ocd > g["ocd_cm"]["hard_max"]:
        reasons.append(f"ocd_cm {ocd} > hard max")
    if share is None or share > g["measurement_residual_share"]["hard_max"]:
        reasons.append(f"measurement_residual_share {share} > hard max")
    if m.get("residual_before_after_recorded") is not True:
        reasons.append("residual before/after comparison not recorded")
    if m.get("independent_attribution_recorded") is not True:
        reasons.append("independent attribution not recorded")
    soft = {
        "obj_at_25_ge_0.50": obj is not None and obj >= g["obj_at_25"]["soft_min"],
        "pair_at_10cm_ge_0.18": pair is not None and pair >= g["pair_at_10cm"]["soft_min"],
        "ocd_cm_le_25": ocd is not None and ocd <= g["ocd_cm"]["soft_max"],
    }
    return gate_state(m | {"obj_at_25": obj, "pair_at_10cm": pair,
                            "ocd_cm": ocd,
                            "measurement_residual_share": share},
                      not reasons, reasons, soft)


def evaluate_f2(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F2"]["gates"]
    reasons: list[str] = []
    dino = _num(m.get("scene_dinov3"))
    de = _num(m.get("material_delta_e_synth"))
    cov = _num(m.get("closed_coverage_fixed_denominator_percent"))
    audit = m.get("clean_render_audit") or {}
    if dino is None or dino < g["scene_dinov3"]["hard_min"]:
        reasons.append(f"scene_dinov3 {dino} < hard min")
    if de is None or de > g["material_delta_e_synth"]["hard_max"]:
        reasons.append(f"material_delta_e_synth {de} > hard max")
    if cov is None or cov < g["closed_coverage_fixed_denominator_percent"]["hard_min"]:
        reasons.append(f"closed_coverage_fixed_denominator_percent {cov} < hard min")
    if audit.get("geometry_clean") is not True or audit.get("texture_clean") is not True:
        reasons.append("clean render audit failed or missing")
    attr = m.get("attribution") or {}
    for factor in cfg["F2"].get("attribution_factors") or []:
        if factor not in attr:
            reasons.append(f"three-factor attribution missing {factor}")
    return gate_state(m | {"scene_dinov3": dino,
                            "material_delta_e_synth": de,
                            "closed_coverage_fixed_denominator_percent": cov},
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
    guard = g["guardrail_no_tradeoff"]
    if guard.get("required"):
        f1 = m.get("f1_obj_at_25"), m.get("f1_ocd_cm")
        opt_obj = _num(m.get("obj_at_25"))
        opt_ocd = _num(m.get("ocd_cm"))
        f1_obj = _num(f1[0])
        f1_ocd = _num(f1[1])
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
    if c5 is None or int(c5) < g["ycb_c5"]["hard_min"]:
        reasons.append(f"YCB C5 {c5} < 3/5")
    jac = _num(m.get("plan_stability_jaccard"))
    if jac is None or jac < g["plan_stability"]["jaccard_hard_min"]:
        reasons.append(f"plan_stability_jaccard {jac} < hard min")
    if m.get("plan_stability_two_runs_recorded") is not True:
        reasons.append("same-input two-plan stability check not recorded")
    dup = m.get("planning_duplicate_or_stacking_new")
    if dup is None or int(dup) > int(g["plan_stability"]["duplicate_or_stacking_new_max"]):
        reasons.append(f"planning duplicate/stacking new {dup} > 0")
    exe = _num(m.get("executability_percent"))
    if exe is None or exe < g["executability"]["hard_min_percent"]:
        reasons.append(f"executability {exe} < 85%")
    de = _num(m.get("material_delta_e_real"))
    if de is None or de > g["material_delta_e"]["hard_max"]:
        reasons.append(f"material_delta_e_real {de} > hard max")
    if m.get("lighting_boundary_passed") is not True:
        reasons.append("real-domain lighting boundary not passed")
    if m.get("boundary_four_dimensions_retest_recorded") is not True:
        reasons.append("boundary four-dimension retest not recorded")
    if m.get("hb_contrast_recorded") is not True:
        reasons.append("HB contrast (carried from Phase 10) not recorded")
    return gate_state(m | {"ycb_c5_passed": c5,
                            "plan_stability_jaccard": jac,
                            "executability_percent": exe,
                            "material_delta_e_real": de},
                      not reasons, reasons)


def evaluate_f5(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F5"]
    reasons: list[str] = []
    sampled = m.get("partnet_mobility_objects_sampled")
    if sampled is None or int(sampled) < int(g["partnet_mobility_77"]["sample_min_objects"]):
        reasons.append(f"PartNet-Mobility-77 sampled {sampled} < 10")
    if m.get("partnet_mobility_dataset_available") is not True:
        reasons.append("PartNet-Mobility-77 dataset not available")
    if m.get("partnet_measurement_recorded") is not True:
        reasons.append("PartNet sampling measurement (E.6 caliber) not recorded")
    if m.get("range_iou_all_narrowed_evaluated") is not True:
        reasons.append("range IoU not extended to all range-narrowed objects")
    soft = {"astra_obtained": bool(m.get("astra_obtained"))}
    return gate_state(m | {"partnet_mobility_objects_sampled": sampled},
                      not reasons, reasons, soft)


def evaluate_f6(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F6"]
    reasons: list[str] = []
    checks = g.get("completion_checks") or {}
    if m.get("triple_column_table_recorded") is not True:
        reasons.append("triple-column final table missing")
    if m.get("closeout_assessment_recorded") is not True:
        reasons.append("closeout assessment report missing")
    if m.get("acceptance_report_recorded") is not True:
        reasons.append("acceptance report missing")
    if m.get("phase12_handoff_recorded") is not True:
        reasons.append("Phase 12 handoff missing")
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
