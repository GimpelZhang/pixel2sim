#!/usr/bin/env python3
"""Phase 9 frozen final gate (protocol v3, P0).

Reads ``configs/gate_p9.yaml`` and the per-task Phase 9 summary artifacts under
``runs_p9`` (or an explicit ``--summary`` JSON) and emits ``final_gate.json``
with two-state pass/fail for F1-F7.  Missing/failed measurements fail closed
and are reported as ``passed=false`` with a reason (never silently passed).

v1 delta sign convention (LOCKED, protocol v3):
    ``delta = full - w/o_both``
matching paper v1 Table 5 (0.67 - 45.41 = -44.74 pp).  Phase 8's old field
``v1_arm_w_o_both_to_full_delta_pp`` used the opposite sign and is forbidden.

    python3 tools/phase9/final_gate.py --dry-run
    python3 tools/phase9/final_gate.py --out /mnt/E/pixel2sim/runs_p9/final_gate.json
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "gate_p9.yaml"
DEFAULT_SUMMARY = Path("/mnt/E/pixel2sim/runs_p9/final_gate_inputs.json")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p9/final_gate.json")


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def v1_delta_pp(full_mean: float | None, w_o_both_mean: float | None) -> float | None:
    """Locked v1 delta convention: ``full - w/o_both`` (percentage points).

    Paper v1 Table 5: 0.67 - 45.41 = -44.74 pp (negative means full has less
    self-intersection).  Phase 8 baseline: 48.89 - 47.78 = +1.11 pp.
    """
    full, both = _num(full_mean), _num(w_o_both_mean)
    if full is None or both is None:
        return None
    return float(full - both)


def gate_state(values: dict[str, Any], hard: bool, passed: bool,
               reasons: list[str]) -> dict[str, Any]:
    return {
        "values": values,
        "hard": bool(hard),
        "passed": bool(passed),
        "reasons": list(reasons),
    }


# --------------------------------------------------------------------------
# per-criterion evaluators (pure functions; unit-testable)
# --------------------------------------------------------------------------

def evaluate_f1(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F1"]["gates"]
    reasons: list[str] = []
    fallback = _num(m.get("fallback_fraction"))
    obj = _num(m.get("obj_at_25"))
    pair = _num(m.get("pair_at_10cm"))
    ocd = _num(m.get("ocd_cm"))
    for name, value in (("fallback_fraction", fallback), ("obj_at_25", obj),
                        ("pair_at_10cm", pair), ("ocd_cm", ocd)):
        if value is None:
            reasons.append(f"missing {name}")
    if fallback is None or fallback > g["fallback_fraction"]["hard_max"]:
        reasons.append(f"fallback_fraction {fallback} > hard max")
    if obj is None or obj < g["obj_at_25"]["hard_min"]:
        reasons.append(f"obj_at_25 {obj} < hard min")
    if pair is None or pair < g["pair_at_10cm"]["hard_min"]:
        reasons.append(f"pair_at_10cm {pair} < hard min")
    if ocd is None or ocd > g["ocd_cm"]["hard_max"]:
        reasons.append(f"ocd_cm {ocd} > hard max")
    if not m.get("remeasure_unit_and_injection_passed"):
        reasons.append("remeasure unit/injection evidence missing or failed")
    soft = {
        "fallback_le_0.10": fallback is not None and fallback <= g["fallback_fraction"]["soft_max"],
        "obj_at_25_ge_0.42": obj is not None and obj >= g["obj_at_25"]["soft_min"],
        "pair_at_10cm_ge_0.15": pair is not None and pair >= g["pair_at_10cm"]["soft_min"],
    }
    return gate_state(m, True, not reasons, reasons) | {"soft": soft}


def evaluate_f2(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    if not cfg["F2"]["enabled"]:
        return gate_state(m, True, False, ["F2 not approved (CP0)"])
    g = cfg["F2"]["gates"]
    obj = _num(m.get("obj_at_25"))
    pair = _num(m.get("pair_at_10cm"))
    ocd = _num(m.get("ocd_cm"))
    calls = _num(m.get("calls_per_scene_max"))
    for name, value in (("obj_at_25", obj), ("pair_at_10cm", pair),
                        ("ocd_cm", ocd), ("calls_per_scene_max", calls)):
        if value is None:
            reasons.append(f"missing {name}")
    if obj is None or obj < g["obj_at_25"]["hard_min"]:
        reasons.append(f"obj_at_25 {obj} < hard min")
    if pair is None or pair < g["pair_at_10cm"]["hard_min"]:
        reasons.append(f"pair_at_10cm {pair} < hard min")
    if ocd is None or ocd > g["ocd_cm"]["hard_max"]:
        reasons.append(f"ocd_cm {ocd} > hard max")
    if calls is None or calls > cfg["F2"]["max_calls_per_scene"]:
        reasons.append(f"calls_per_scene_max {calls} > cap")
    soft = {"obj_at_25_ge_0.58": obj is not None and obj >= g["obj_at_25"]["soft_min"]}
    return gate_state(m, True, not reasons, reasons) | {"soft": soft}


def evaluate_f3(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F3"]["gates"]
    reasons: list[str] = []
    scenes_le1 = m.get("scenes_with_union_penetrating_objects_le_1")
    zero_intra = m.get("scenes_with_zero_intra_object_self_intersection")
    ocd_ok = m.get("ocd_not_rise_after_repair")
    ppen_rest = _num(m.get("ppen_rest_median_percent"))
    ppen_union = _num(m.get("ppen_union_pair_count_percent"))
    false_repair = m.get("negative_sample_false_repair")
    if scenes_le1 is None or int(scenes_le1) < g["scenes_with_union_penetrating_objects_le_1"]["hard_min"]:
        reasons.append(f"scenes_with_union_penetrating_objects_le_1 {scenes_le1} < min")
    if ocd_ok is not True:
        reasons.append("OCD rose after repair (or missing) under GT-free constraint")
    if zero_intra is None or int(zero_intra) < g["scenes_with_zero_intra_object_self_intersection"]["hard_min"]:
        reasons.append(f"scenes_with_zero_intra_object_self_intersection {zero_intra} < min")
    if ppen_rest is None or ppen_rest > g["ppen_rest_median_percent"]["hard_max"]:
        reasons.append(f"ppen_rest_median_percent {ppen_rest} > max")
    if ppen_union is None or ppen_union > g["ppen_union_pair_count_percent"]["hard_max"]:
        reasons.append(f"ppen_union_pair_count_percent {ppen_union} > max")
    if false_repair is None or int(false_repair) > 0:
        reasons.append(f"negative_sample_false_repair {false_repair}")
    return gate_state(m, True, not reasons, reasons)


def evaluate_f4(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F4"]["gates"]
    reasons: list[str] = []
    dino = _num(m.get("scene_dinov3"))
    base = float(g["scene_dinov3"]["baseline"])
    delta_e = _num(m.get("material_delta_e"))
    lighting_ok = m.get("lighting_boundary_passed")
    clean_ok = m.get("clean_render_asserted")
    if dino is None or dino < g["scene_dinov3"]["hard_min"]:
        reasons.append(f"scene_dinov3 {dino} < hard min")
    if dino is None or (dino - base) < g["scene_dinov3"]["hard_gain_min"]:
        reasons.append(f"scene_dinov3 gain {(dino - base) if dino is not None else None} < hard min")
    if delta_e is None or delta_e > g["material_delta_e"]["hard_max"]:
        reasons.append(f"material_delta_e {delta_e} > hard max")
    if lighting_ok is not True:
        reasons.append("lighting boundary gate not passed")
    if clean_ok is not True:
        reasons.append("clean render assertion not passed")
    mllm = m.get("mllm_clean") or {}
    soft = {
        "mllm_complete_ge_2.0": _num(mllm.get("complete")) is not None and _num(mllm.get("complete")) >= 2.0,
        "mllm_layout_ge_2.0": _num(mllm.get("layout")) is not None and _num(mllm.get("layout")) >= 2.0,
        "mllm_function_ge_2.0": _num(mllm.get("function")) is not None and _num(mllm.get("function")) >= 2.0,
    }
    return gate_state(m, True, not reasons, reasons) | {"soft": soft}


def evaluate_f5(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F5"]["gates"]
    reasons: list[str] = []
    full = _num(m.get("full_obj_at_25"))
    wo_fit = _num(m.get("w_o_fitting_obj_at_25"))
    if full is None or wo_fit is None or (full - wo_fit) < g["full_minus_wo_fitting_obj_at_25"]["hard_min"]:
        reasons.append("full - w/o fitting Obj@25% < 0.03")
    closed_diff = _num(m.get("full_minus_wo_repair_closed_pp"))
    pen_diff = _num(m.get("full_minus_wo_repair_penetrating_objects_per_scene"))
    if not ((closed_diff is not None and closed_diff >= 2.0)
            or (pen_diff is not None and pen_diff >= 1.0)):
        reasons.append("w/o repair not measurably worse than full")
    delta = v1_delta_pp(m.get("v1_full_mean_percent"), m.get("v1_w_o_both_mean_percent"))
    if delta is None or not (delta < 0.0):
        reasons.append(f"v1 delta {delta} is not negative (locked convention full - w/o_both)")
    soft = {"v1_delta_abs_ge_20pp": delta is not None and abs(delta) >= 20.0}
    return gate_state({"locked_v1_delta_pp": delta, **m}, True, not reasons,
                      reasons) | {"soft": soft}


def evaluate_f6(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F6"]
    reasons: list[str] = []
    c5 = m.get("ycb_c5_passed")
    if c5 is None or int(c5) < g["ycb_c5"]["hard_min"]:
        reasons.append(f"YCB C5 {c5} < 3/5")
    if m.get("lighting_boundary_passed") is not True:
        reasons.append("real-domain lighting boundary not passed")
    exe = _num(m.get("executability_percent"))
    if exe is None or exe < g["executability"]["hard_min_percent"]:
        reasons.append(f"executability {exe} < 85%")
    return gate_state(m, True, not reasons, reasons)


def evaluate_f7(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    judge_cfg = cfg["F7"]["official_judge"]
    equivalent_ok = bool(m.get("official_judge_equivalent_completed") is True)
    override_ok = bool(judge_cfg.get(
        "user_accepts_gpt6luna_as_official_equivalent") is True
        and m.get("official_judge_completed") is True)
    if not (equivalent_ok or override_ok):
        reasons.append("official judge (GPT-6 Astra or equivalent) not obtained; "
                       "only same-source gpt-6-luna self-judge re-eval "
                       "(F7① judged not met honestly)")
    if m.get("dinov3_weight_consistency_verified") is not True:
        reasons.append("DINOv3 weight consistency not verified")
    if m.get("v1_community_check_recorded") is not True:
        reasons.append("v1 P-Pen community check not recorded")
    audit = m.get("clean_render_audit") or {}
    if audit.get("geometry_clean") is not True or audit.get("texture_clean") is not True:
        reasons.append("clean render audit failed or missing")
    return gate_state(m, True, not reasons, reasons)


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
