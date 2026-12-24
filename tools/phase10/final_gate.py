#!/usr/bin/env python3
"""Phase 10 frozen final gate (protocol v4, P0).

Reads ``configs/gate_p10.yaml`` and the per-task Phase 10 summary artifacts
under ``runs_p10`` (or an explicit ``--summary`` JSON) and emits
``final_gate.json`` with two-state pass/fail for F1-F7.  Missing/failed
measurements fail closed and are reported as ``passed=false`` with a reason
(never silently passed).  The v1 delta sign convention stays LOCKED:
``delta = full - w/o_both``.

    python3 tools/phase10/final_gate.py --dry-run
    python3 tools/phase10/final_gate.py --out /mnt/E/pixel2sim/runs_p10/final_gate.json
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
DEFAULT_CONFIG = ROOT / "configs" / "gate_p10.yaml"
DEFAULT_SUMMARY = Path("/mnt/E/pixel2sim/runs_p10/final_gate_inputs.json")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p10/final_gate.json")


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def v1_delta_pp(full_mean: float | None, w_o_both_mean: float | None) -> float | None:
    """Locked v1 delta convention: ``full - w/o_both`` (percentage points)."""
    full, both = _num(full_mean), _num(w_o_both_mean)
    if full is None or both is None:
        return None
    return float(full - both)


def gate_state(values: dict[str, Any], passed: bool,
               reasons: list[str]) -> dict[str, Any]:
    return {"values": values, "hard": True, "passed": bool(passed),
            "reasons": list(reasons)}


def evaluate_f1(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F1"]["gates"]
    reasons: list[str] = []
    obj = _num(m.get("obj_at_25"))
    pair = _num(m.get("pair_at_10cm"))
    ocd = _num(m.get("ocd_cm"))
    for name, value in (("obj_at_25", obj), ("pair_at_10cm", pair),
                        ("ocd_cm", ocd)):
        if value is None:
            reasons.append(f"missing {name}")
    if obj is None or obj < g["obj_at_25"]["hard_min"]:
        reasons.append(f"obj_at_25 {obj} < hard min")
    if pair is None or pair < g["pair_at_10cm"]["hard_min"]:
        reasons.append(f"pair_at_10cm {pair} < hard min")
    if ocd is None or ocd > g["ocd_cm"]["hard_max"]:
        reasons.append(f"ocd_cm {ocd} > hard max")
    if not m.get("residual_decomposition_recorded"):
        reasons.append("placement residual decomposition (P0) not recorded")
    # Anti-idle disclosure: if the corrected-instrument baseline already meets
    # a hard threshold, the disclosure must carry the "instrument fix alone"
    # statement; gap-to-paper is the real progress measure.
    base = cfg.get("baseline") or {}
    idle = []
    if _num(base.get("obj_at_25")) is not None and base["obj_at_25"] >= g["obj_at_25"]["hard_min"]:
        idle.append("obj_at_25")
    if _num(base.get("pair_at_10cm")) is not None and base["pair_at_10cm"] >= g["pair_at_10cm"]["hard_min"]:
        idle.append("pair_at_10cm")
    if _num(base.get("ocd_cm")) is not None and base["ocd_cm"] <= g["ocd_cm"]["hard_max"]:
        idle.append("ocd_cm")
    if idle and not m.get("anti_idle_disclosure_recorded"):
        reasons.append("corrected-instrument baseline already meets " + ",".join(idle)
                       + " but anti-idle disclosure missing")
    soft = {
        "obj_at_25_ge_0.42": obj is not None and obj >= g["obj_at_25"]["soft_min"],
        "pair_at_10cm_ge_0.18": pair is not None and pair >= g["pair_at_10cm"]["soft_min"],
        "ocd_cm_le_25": ocd is not None and ocd <= g["ocd_cm"]["soft_max"],
    }
    return gate_state(m | {"obj_at_25": obj, "pair_at_10cm": pair, "ocd_cm": ocd},
                      not reasons, reasons) | {"soft": soft}


def evaluate_f2(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F2"]["gates"]
    reasons: list[str] = []
    dino = _num(m.get("scene_dinov3"))
    base = float(g["scene_dinov3"]["baseline"])
    cov = _num(m.get("closed_coverage_fixed_denominator_percent"))
    structures = m.get("structure_geometry_scenes")
    audit = m.get("clean_render_audit") or {}
    if dino is None or dino < g["scene_dinov3"]["hard_min"]:
        reasons.append(f"scene_dinov3 {dino} < hard min {g['scene_dinov3']['hard_min']}")
    if dino is None or (dino - base) < g["scene_dinov3"]["hard_gain_min"]:
        reasons.append(f"scene_dinov3 gain {(dino - base) if dino is not None else None} < hard min")
    if cov is None or cov < g["closed_coverage_fixed_denominator_percent"]["hard_min"]:
        reasons.append(f"closed_coverage_fixed_denominator_percent {cov} < hard min")
    if structures is None or int(structures) < g["structure_geometry_scenes"]["hard_min"]:
        reasons.append(f"structure_geometry_scenes {structures} < min")
    if audit.get("geometry_clean") is not True or audit.get("texture_clean") is not True:
        reasons.append("clean render audit failed or missing")
    if m.get("structure_area_ratio") is None:
        reasons.append("structure area ratio disclosure missing")
    return gate_state(m | {"scene_dinov3": dino,
                            "closed_coverage_fixed_denominator_percent": cov},
                      not reasons, reasons)


def evaluate_f3(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F3"]["gates"]
    reasons: list[str] = []
    low = _num(m.get("low_untrusted_fraction"))
    hit = _num(m.get("fixture_priors_hit_rate"))
    filled = m.get("fixture_priors_missing_categories_filled")
    succ = _num(m.get("recheck_success_rate"))
    false_del = m.get("negative_sample_false_deletion")
    if low is None or low > g["low_untrusted_fraction"]["hard_max"]:
        reasons.append(f"low_untrusted_fraction {low} > hard max")
    if hit is None or hit < g["fixture_priors_hit_rate"]["hard_min"]:
        reasons.append(f"fixture_priors_hit_rate {hit} < hard min")
    else:
        base_hit = _num(g["fixture_priors_hit_rate"].get("baseline"))
        if base_hit is not None and base_hit >= g["fixture_priors_hit_rate"]["hard_min"]:
            if filled is None or int(filled) < int(g["fixture_priors_missing_categories_filled"]["hard_min"]):
                reasons.append("baseline already >=0.90 but missing categories filled < 5")
        elif base_hit is not None and (hit - base_hit) * 100.0 < g["fixture_priors_hit_rate"]["hard_gain_min_pp"]:
            reasons.append(f"fixture_priors_hit_rate gain {(hit - base_hit) * 100.0:.2f}pp < hard min")
        if filled is None or int(filled) < int(g["fixture_priors_missing_categories_filled"]["hard_min"]):
            reasons.append("fixture_priors_missing_categories_filled < 5")
    if succ is None or succ < g["recheck_success_rate"]["hard_min"]:
        reasons.append(f"recheck_success_rate {succ} < hard min")
    if false_del is None or int(false_del) > int(g["negative_sample_false_deletion"]["hard_max"]):
        reasons.append(f"negative_sample_false_deletion {false_del}")
    return gate_state(m | {"low_untrusted_fraction": low,
                            "fixture_priors_hit_rate": hit,
                            "fixture_priors_missing_categories_filled": filled,
                            "recheck_success_rate": succ},
                      not reasons, reasons)


def evaluate_f4(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    p = cfg["F4"]["pilot"]
    c = cfg["F4"]["conditional_expansion"]
    reasons: list[str] = []
    if m.get("pilot_completed") is not True:
        reasons.append("model visual critic pilot not completed")
    calls = _num(m.get("pilot_calls"))
    if calls is None or calls > float(p["calls_max"]):
        reasons.append(f"pilot_calls {calls} > cap {p['calls_max']}")
    if m.get("pilot_comparison_recorded") is not True:
        reasons.append("pilot comparison with deterministic critic not recorded")
    if m.get("gt_in_input_verified") is not True:
        reasons.append("GT-free input whitelist verification not recorded")
    delta = _num(m.get("pilot_obj_delta"))
    if delta is not None and delta >= float(c["obj_delta_threshold"]):
        if m.get("expansion_decided_by_cp1") is not True:
            reasons.append(f"pilot obj delta {delta} >= {c['obj_delta_threshold']} "
                           "but CP1 expansion decision missing")
        elif m.get("expansion_triggered") is True and m.get("expansion_completed") is not True:
            reasons.append("expansion triggered by CP1 but not completed across 9 scenes")
    return gate_state(m | {"pilot_calls": calls, "pilot_obj_delta": delta},
                      not reasons, reasons)


def evaluate_f5(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F5"]
    reasons: list[str] = []
    c5 = m.get("ycb_c5_passed")
    if c5 is None or int(c5) < g["ycb_c5"]["hard_min"]:
        reasons.append(f"YCB C5 {c5} < 3/5")
    if m.get("lighting_boundary_passed") is not True:
        reasons.append("real-domain lighting boundary not passed")
    exe = _num(m.get("executability_percent"))
    if exe is None or exe < g["executability"]["hard_min_percent"]:
        reasons.append(f"executability {exe} < 85%")
    de = _num(m.get("material_delta_e"))
    if de is None or de > g["boundary_four_dimensions"]["material"]["delta_e_max"]:
        reasons.append(f"material_delta_e {de} > hard max")
    if m.get("hb_contrast_completed") is not True:
        reasons.append("HB contrast not run (CP0 requires it)")
    return gate_state(m | {"executability_percent": exe, "material_delta_e": de},
                      not reasons, reasons)


def evaluate_f6(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F6"]
    reasons: list[str] = []
    judge_cfg = g["official_judge"]
    # Plan v2 F6① (user CP0 designation): gpt-6-luna clean re-eval with
    # self-judge bias dual-column disclosure passes; Astra/equiv is a soft
    # exploratory item (no penalty if unavailable).
    judge_ok = (m.get("official_judge_completed") is True
                and m.get("bias_disclosure_dual_column_recorded") is True)
    equiv_ok = m.get("official_judge_equivalent_completed") is True
    if not (judge_ok or equiv_ok):
        reasons.append("gpt-6-luna clean re-eval + bias dual-column disclosure not completed")
    if m.get("range_iou_eval_completed") is not True:
        reasons.append("range IoU / motion capability evaluation not completed")
    if m.get("range_iou_eval_completed") is True and m.get("sweep_stats_recorded") is not True:
        reasons.append("sweep statistics missing for range IoU evaluation")
    pm = _num(m.get("partnet_mobility_77_objects"))
    soft = {"partnet_mobility_77_ge_10": pm is not None and pm >= g["partnet_mobility_77"]["sample_min_objects"],
            "astra_equivalent_explored": m.get("astra_exploration_recorded") is True}
    return gate_state(m, not reasons, reasons) | {"soft": soft}


def evaluate_f7(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    for key, label in (("triple_column_table_recorded", "triple-column table"),
                       ("acceptance_report_recorded", "acceptance report"),
                       ("phase11_handoff_recorded", "Phase 11 handoff"),
                       ("final_d1_run1_run2_compare_ok", "final D1 run1/run2/compare"),
                       ("final_clean_render_audit", "final clean render audit"),
                       ("frozen_scripts_hash_verified", "frozen script hash verification"),
                       ("user_approval_before_merge", "user approval before merge")):
        if m.get(key) is not True:
            reasons.append(f"{label} missing or failed")
    if m.get("merged_to_main") is not True:
        reasons.append("merge to main not completed")
    if m.get("frozen_scripts_unchanged") is False:
        reasons.append("frozen gate scripts/config changed after P0 freeze")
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
        "F7": evaluate_f7(summary.get("F7") or {}, cfg),
        "v1_delta_convention": "full - w/o_both",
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
    print(json.dumps({k: gate[k]["passed"] for k in ("F1", "F2", "F3", "F4", "F5", "F6", "F7")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
