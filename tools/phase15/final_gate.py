#!/usr/bin/env python3
"""Phase 15 frozen final gate (protocol v1, P0).

Reads ``configs/gate_p15.yaml`` and the per-task Phase 15 summary artifacts
under ``runs_p15`` (or an explicit ``--summary`` JSON) and emits
``final_gate.json`` with two-state pass/fail for F1-F4.  Missing/failed
measurements fail closed and are reported as ``passed=false`` with a reason
(never silently passed).

The F4 archive checklist is machine-readable: each item carries
``check: {path, assert, ...}`` and is resolved here (``contains``,
``json_truthy``, ``json_equals``, ``json_le``, ``json_gte``,
``all_files_exist``).

    python3 tools/phase15/final_gate.py --dry-run
    python3 tools/phase15/final_gate.py --out /mnt/E/pixel2sim/runs_p15/final_gate.json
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
DATA_ROOT = Path("/mnt/E/pixel2sim")
DEFAULT_CONFIG = ROOT / "configs" / "gate_p15.yaml"
DEFAULT_SUMMARY = DATA_ROOT / "runs_p15" / "final_gate_inputs.json"
DEFAULT_OUT = DATA_ROOT / "runs_p15" / "final_gate.json"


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


def _dotted(doc: Any, dotted_path: str) -> Any:
    cur = doc
    for key in (dotted_path or "").split("."):
        if not key:
            continue
        if isinstance(cur, dict):
            if key not in cur:
                return None
            cur = cur[key]
        elif isinstance(cur, list):
            try:
                cur = cur[int(key)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


def _load_doc(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except ValueError:
        return yaml.safe_load(text)


def _dotted_has(doc: Any, dotted_path: str) -> bool:
    cur = doc
    for key in (dotted_path or "").split("."):
        if not key:
            continue
        if isinstance(cur, dict):
            if key not in cur:
                return False
            cur = cur[key]
        elif isinstance(cur, list):
            try:
                cur = cur[int(key)]
            except (ValueError, IndexError):
                return False
        else:
            return False
    return True


def _resolve_path(raw: str, repo_root: Path | None = None,
                  data_root: Path | None = None) -> Path:
    repo_root = Path(repo_root or ROOT)
    data_root = Path(data_root or DATA_ROOT)
    raw_path = Path(str(raw)).expanduser()
    if raw_path.is_absolute():
        return raw_path
    for base in (repo_root, data_root):
        candidate = base / raw_path
        if candidate.exists():
            return candidate
    return repo_root / raw_path


def resolve_check(item: dict[str, Any], *, repo_root: Path | None = None,
                  data_root: Path | None = None) -> tuple[bool, str]:
    """Resolve one archive_checklist item's machine-readable ``check``."""
    check = item.get("check") or {}
    assertion = str(check.get("assert") or "")
    try:
        if assertion == "all_files_exist":
            missing = [str(v) for v in (check.get("values") or [])
                       if not _resolve_path(str(v), repo_root, data_root).exists()]
            return (not missing), ("" if not missing else f"missing files: {missing}")
        raw_path = check.get("path")
        if raw_path is None:
            return False, "check has no path"
        path = _resolve_path(str(raw_path), repo_root, data_root)
        if assertion == "exists":
            return path.exists(), ("" if path.exists() else f"missing {path}")
        if not path.exists():
            return False, f"missing {path}"
        if assertion == "contains":
            text = path.read_text(encoding="utf-8", errors="ignore")
            needle = str(check.get("value") or "")
            ok = needle in text
            return ok, ("" if ok else f"{path} does not contain {needle!r}")
        doc = _load_doc(path)
        value = _dotted(doc, str(check.get("value") or ""))
        if assertion == "json_truthy":
            ok = bool(value)
            return ok, ("" if ok else f"{path}::{check.get('value')} is falsy ({value!r})")
        if assertion == "json_has_key":
            ok = _dotted_has(doc, str(check.get("value") or ""))
            return ok, ("" if ok else f"{path}::{check.get('value')} key missing")
        if assertion == "json_equals":
            expected = check.get("equals")
            ok = value == expected
            return ok, ("" if ok else f"{path}::{check.get('value')} = {value!r} != {expected!r}")
        if assertion == "json_le":
            num = _num(value)
            limit = _num(check.get("limit"))
            ok = num is not None and limit is not None and num <= limit
            return ok, ("" if ok else f"{path}::{check.get('value')} {value} > {check.get('limit')}")
        if assertion == "json_gte":
            num = _num(value)
            limit = _num(check.get("limit"))
            ok = num is not None and limit is not None and num >= limit
            return ok, ("" if ok else f"{path}::{check.get('value')} {value} < {check.get('limit')}")
        return False, f"unknown assert {assertion!r}"
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return False, f"{type(exc).__name__}: {exc}"


def evaluate_archive_checklist(cfg: dict[str, Any], *, repo_root: Path | None = None,
                               data_root: Path | None = None
                               ) -> dict[str, Any]:
    items = ((cfg.get("F4") or {}).get("archive_checklist") or [])
    results = []
    failed = []
    for item in items:
        ok, detail = resolve_check(item, repo_root=repo_root,
                                   data_root=data_root)
        results.append({"id": item.get("id"), "ok": bool(ok),
                        "detail": detail})
        if not ok:
            failed.append({"id": item.get("id"), "detail": detail})
    return {"passed": bool(items) and not failed, "items": results,
            "failed": failed, "n_items": len(items)}


def evaluate_f1(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F1"]["gates"]
    reasons: list[str] = []
    obj = _num(m.get("obj_at_25_full"))
    pair = _num(m.get("pair_at_10cm_full"))
    adj = _num(m.get("adjacency_pair_offset_median_m"))
    cov = _num(m.get("closed_coverage_fixed_denominator_percent"))
    ocd = _num(m.get("ocd_cm_full"))
    dino = _num(m.get("delivered_arm_dinov3"))
    wa_total = m.get("wrong_assignment_total")
    wa_exchange = m.get("wrong_assignment_exchange")
    wa_center = m.get("wrong_assignment_center")

    for name, value in (("obj_at_25_full", obj), ("pair_at_10cm_full", pair),
                        ("adjacency_pair_offset_median_m", adj),
                        ("closed_coverage_fixed_denominator_percent", cov),
                        ("ocd_cm_full", ocd), ("delivered_arm_dinov3", dino),
                        ("wrong_assignment_total", wa_total),
                        ("wrong_assignment_exchange", wa_exchange),
                        ("wrong_assignment_center", wa_center)):
        if value is None:
            reasons.append(f"missing {name}")

    gate = g["obj_at_25"]
    if obj is None or obj < gate["hard_min"]:
        reasons.append(f"obj_at_25_full {obj} < hard min {gate['hard_min']}")
    if cov is None or cov < g["closed_coverage_fixed_denominator_percent"]["hard_min"]:
        reasons.append(f"closed_coverage {cov} < hard min "
                       f"{g['closed_coverage_fixed_denominator_percent']['hard_min']}")
    wa = g["wrong_assignment"]
    if wa_total is None or int(wa_total) > int(wa["hard_max_total"]):
        reasons.append(f"wrong_assignment total {wa_total} > hard max "
                       f"{wa['hard_max_total']}")
    if wa_exchange is None or int(wa_exchange) > int(wa["exchange_bucket"]["hard_max"]):
        reasons.append(f"wrong_assignment exchange {wa_exchange} > hard max "
                       f"{wa['exchange_bucket']['hard_max']}")
    if wa_center is None or int(wa_center) > int(wa["center_bucket"]["hard_max"]):
        reasons.append(f"wrong_assignment center {wa_center} > hard max "
                       f"{wa['center_bucket']['hard_max']}")
    if wa.get("breakdown_required"):
        if m.get("wrong_assignment_breakdown_recorded") is not True:
            reasons.append("wrong assignment 56-bucket breakdown not recorded")
        if m.get("wrong_assignment_breakdown_fields_ok") is not True:
            reasons.append("wrong assignment breakdown required fields missing")
        if m.get("wrong_assignment_migration_matrix_recorded") is not True:
            reasons.append("wrong assignment migration matrix link not recorded")

    pa = g["pair_and_adjacency"]
    if pair is None or pair < pa["pair_at_10cm"]["hard_min"]:
        reasons.append(f"pair_at_10cm_full {pair} < hard min "
                       f"{pa['pair_at_10cm']['hard_min']}")
    adj_gate = pa["adjacency_pair_offset_median_m"]
    if adj is None or adj > adj_gate["hard_max"]:
        reasons.append(f"adjacency_pair_offset_median_m {adj} > hard max "
                       f"{adj_gate['hard_max']}")
    drop = None
    if adj is not None and adj_gate.get("baseline"):
        drop = (float(adj_gate["baseline"]) - adj) / float(adj_gate["baseline"])
        if drop < float(adj_gate["hard_drop_fraction_min"]):
            reasons.append(f"adjacency_pair_offset_median_m drop {drop:.4f} < "
                           f"hard min {adj_gate['hard_drop_fraction_min']}")

    ar = g["anti_regression"]
    if ocd is None or ocd > ar["ocd_cm_full"]["hard_max"]:
        reasons.append(f"ocd_cm_full {ocd} > hard max {ar['ocd_cm_full']['hard_max']}")
    if dino is None or dino < ar["delivered_arm_dinov3"]["hard_min"]:
        reasons.append(f"delivered_arm_dinov3 {dino} < hard min "
                       f"{ar['delivered_arm_dinov3']['hard_min']}")

    decom = g["gt_unmatched_decomposition"]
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
        reasons.append("GT unmatched migration matrix not recorded")

    guard = g["delivery_arm_guardrail"]
    if m.get("delivery_arm_guardrail_passed") is not True:
        reasons.append("delivery arm combination guardrail not passed")
    if not m.get("delivered_arm"):
        reasons.append("delivered arm not recorded")
    if m.get("rejected_mechanisms_disclosed") is not True:
        reasons.append("rejected mechanisms (guardrail rollback) not disclosed")

    fp = g["fingerprint_boundary"]
    if m.get("fingerprint_fifth_check_passed") is not True:
        reasons.append("clean render fifth check (fingerprint boundary) not passed")
    n_fp = m.get("clean_five_check_pass_scenes")
    if n_fp is None or int(n_fp) < int(fp["fifth_check_pass_scenes"]):
        reasons.append(f"clean five-check pass scenes {n_fp} < "
                       f"{fp['fifth_check_pass_scenes']}")
    assertions = m.get("fingerprint_boundary_assertions") or {}
    for key in fp["required_assertions"]:
        if assertions.get(key) is not True:
            reasons.append(f"fingerprint boundary assertion missing/false: {key}")

    if m.get("bridge_table_recorded") is not True:
        reasons.append("feasibility bridge table not recorded")
    if m.get("dual_column_recorded") is not True:
        reasons.append("same-set + full dual column not recorded")

    soft = {"obj_at_25_ge_0.50": obj is not None and obj >= gate["soft_min"]}
    detail = {
        "obj_at_25_full": obj,
        "obj_at_25_same_set": _same_set_value(m, "obj_at_25"),
        "wrong_assignment_total": wa_total,
        "wrong_assignment_exchange": wa_exchange,
        "wrong_assignment_center": wa_center,
        "pair_at_10cm_full": pair,
        "pair_at_10cm_same_set": _same_set_value(m, "pair_at_10cm"),
        "adjacency_pair_offset_median_m": adj,
        "adjacency_pair_offset_drop_fraction": drop,
        "closed_coverage_fixed_denominator_percent": cov,
        "ocd_cm_full": ocd,
        "delivered_arm_dinov3": dino,
        "delivered_arm": m.get("delivered_arm"),
        "delivery_arm_components": m.get("delivery_arm_components"),
        "delivered_arm_guardrail_passed": m.get("delivery_arm_guardrail_passed"),
    }
    return gate_state(m | detail, not reasons, reasons, soft)


def evaluate_f2(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F2"]["gates"]
    prereg = cfg["F2"]["prereg"]
    reasons: list[str] = []
    dino = _num(m.get("scene_dinov3"))
    de = _num(m.get("material_delta_e_synth"))
    lighting = m.get("lighting_boundary_all_scenes_passed")

    if m.get("probe_completed") is not True:
        reasons.append("bounded joint semantic-photometric probe not completed")
    points = m.get("sweep_points_total")
    if points is None or int(points) > int(prereg["sweep_max_points"]):
        reasons.append(f"sweep points {points} > cap {prereg['sweep_max_points']}")
    per_point = _num(m.get("per_point_gpu_minutes_max"))
    if per_point is None or per_point > float(prereg["per_point_gpu_minutes_max"]):
        reasons.append(f"per-point GPU minutes {per_point} > cap "
                       f"{prereg['per_point_gpu_minutes_max']}")
    calls = m.get("model_calls")
    if calls is None or int(calls) > int(prereg["model_calls_max"]):
        reasons.append(f"probe model calls {calls} > cap {prereg['model_calls_max']}")
    if m.get("after_probe_further_tuning") is not False:
        reasons.append("after-probe tuning flag must be recorded false "
                       "(probe is one-shot)")
    branch = m.get("decision_tree_branch")
    if branch not in ("pass", "floor_established", "new_paradigm"):
        reasons.append(f"decision tree branch not recorded: {branch!r}")
    if m.get("same_arm_rule_satisfied") is not True:
        reasons.append("three photometric constraints not from the same delivered arm")
    if not m.get("delivered_arm"):
        reasons.append("delivered arm not recorded")

    pass_ok = bool(
        branch == "pass"
        and same_arm_ok(m)
        and dino is not None and dino >= g["scene_dinov3"]["hard_min"]
        and de is not None and de <= g["material_delta_e_synth"]["hard_max"]
        and lighting is True)
    if branch == "floor_established":
        reasons.append(f"delta-E floor finalised at ~{cfg['F2']['gates']['delta_e_floor_m']} m "
                       "(fifth ceiling solidified); F2 unmet honest")
        floor = _num(m.get("delta_e_floor_finalized_m"))
        if floor is None or abs(floor - float(g["delta_e_floor_m"])) > 0.2:
            reasons.append(f"delta_e_floor_finalized_m {floor} not ~"
                           f"{g['delta_e_floor_m']}")
        if m.get("fifth_ceiling_solidified") is not True:
            reasons.append("fifth ceiling not solidified")
    elif branch == "new_paradigm":
        reasons.append("probe found floor breakable only under a new paradigm; "
                       "recorded for Phase 16 and judged unmet")
        if m.get("phase16_recommendation_recorded") is not True:
            reasons.append("new-paradigm finding not recorded in Phase 16 recommendation")
    elif branch == "pass" and not pass_ok:
        reasons.append("decision tree pass branch not supported by same-arm values")
    elif branch not in ("pass", "floor_established", "new_paradigm"):
        pass_ok = False

    audit = m.get("clean_render_audit") or {}
    checks = g["clean_render_audit_five_check"]
    if audit.get("geometry_clean") is not True or audit.get("texture_clean") is not True:
        reasons.append("clean render audit geometry/texture check failed")
    src = audit.get("fingerprint_boundary_assertions") or {}
    for key in ("fingerprint_features_absent_from_scene_xml",
                "fingerprint_features_absent_from_texture_assets",
                "fingerprint_features_absent_from_material_params",
                "no_fingerprint_hashes_in_render",
                "fifth_check_passed"):
        if src.get(key) is not True:
            reasons.append(f"clean audit fifth check field missing/false: {key}")
    if audit.get("five_check_passed") is not True:
        reasons.append("clean audit five-check not passed")
    if int(audit.get("pass_scenes") or 0) < int(checks["required_pass_scenes"]):
        reasons.append(f"clean audit pass_scenes {audit.get('pass_scenes')} < "
                       f"{checks['required_pass_scenes']}")
    rsi = m.get("rsi_parts_non_regression") or {}
    rg = g["rsi_parts_non_regression"]
    if int(rsi.get("parts_scenes_with_rsi") or 0) < int(rg["required_pass_scenes"]):
        reasons.append(f"RSI parts scenes {rsi.get('parts_scenes_with_rsi')} < "
                       f"{rg['required_pass_scenes']}")
    rcov = _num(rsi.get("coverage_percent"))
    if rcov is None or rcov < float(rg["baseline_coverage_percent"]) - 1e-9:
        reasons.append(f"RSI coverage non-regression failed: {rcov} < "
                       f"{rg['baseline_coverage_percent']}")

    # F2 passes only through the pass branch with all discipline intact.
    passed = bool(pass_ok and not reasons)
    return gate_state(m | {
        "scene_dinov3": dino,
        "material_delta_e_synth": de,
        "lighting_boundary_all_scenes_passed": lighting,
        "decision_tree_branch": branch,
        "pass_branch_supported": pass_ok,
    }, passed, reasons)


def same_arm_ok(m: dict[str, Any]) -> bool:
    return m.get("same_arm_rule_satisfied") is True and bool(m.get("delivered_arm"))


def evaluate_f3(m: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = cfg["F3"]
    reasons: list[str] = []
    c5 = m.get("ycb_c5_passed")
    if c5 is None or int(c5) < int(g["ycb_c5"]["hard_min"]):
        reasons.append(f"YCB C5 {c5} < {g['ycb_c5']['hard_min']}/5")
    if m.get("c5_collision_solver_repair_chain_rerun_recorded") is not True:
        reasons.append("C5 collision solver repair chain rerun not recorded")
    if m.get("c5_attribution_to_frozen_baseline_recorded") is not True:
        reasons.append("C5 attribution to frozen baseline not recorded")
    if m.get("lighting_boundary_all_scenes_passed") is not True:
        reasons.append("real-domain lighting not all-scene pass")
    de = _num(m.get("material_delta_e_real"))
    if de is None or de > g["material_delta_e"]["hard_max"]:
        reasons.append(f"material_delta_e_real {de} > hard max "
                       f"{g['material_delta_e']['hard_max']}")
    if g["material_delta_e"].get("per_scene_chroma_exposure_calibration"):
        if m.get("per_scene_chroma_exposure_calibration_recorded") is not True:
            reasons.append("per-scene chroma/exposure calibration not recorded")
        if int(m.get("material_calibration_scenes_swept") or 0) != int(
                g["material_delta_e"]["all_scenes_swept"]):
            reasons.append(f"material calibration swept "
                           f"{m.get('material_calibration_scenes_swept')} != 5 scenes")
        if m.get("material_calibration_adoption_guardrail_recorded") is not True:
            reasons.append("material calibration adoption guardrail not recorded")
    if g["full_pipeline_rerun"].get("hard"):
        if m.get("full_pipeline_rerun_recorded") is not True:
            reasons.append("real-domain v11 full-pipeline rerun not recorded")
        if m.get("cache_only_rerun_used") is not False:
            reasons.append("v11 must be a full-pipeline rerun (cache-only forbidden)")
        if m.get("measurement_rerun_recorded") is not True:
            reasons.append("v11 measurement rerun not recorded")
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
        reasons.append("entity/placement improvement migration to real domain not recorded")
    obb = g["obb_trust_gate"]
    if m.get("obb_trust_gate_matrix_recorded") is not True:
        reasons.append("OBB trust gate matrix not recorded")
    if m.get("obb_trust_gate_unit_tests_passed") is not True:
        reasons.append("OBB trust gate unit tests not passed")
    if int(m.get("obb_positive_examples") or 0) < int(obb["min_positive_examples"]):
        reasons.append("OBB gate positive examples < 2")
    if int(m.get("obb_negative_examples") or 0) < int(obb["min_negative_examples"]):
        reasons.append("OBB gate negative examples < 2")
    obb_cov = _num(m.get("obb_gate_log_coverage_fraction"))
    if obb_cov is None or obb_cov < float(obb["log_coverage_fraction"]):
        reasons.append(f"OBB gate log coverage {obb_cov} < {obb['log_coverage_fraction']}")
    if m.get("hb_carried_reference_disclosed") is not True:
        reasons.append("HB carried-reference disclosure not recorded")
    return gate_state(m | {
        "ycb_c5_passed": c5,
        "material_delta_e_real": de,
        "plan_stability_jaccard": jac,
    }, not reasons, reasons)


def evaluate_f4(m: dict[str, Any], cfg: dict[str, Any], *,
                repo_root: Path | None = None, data_root: Path | None = None,
                full_summary: dict[str, Any] | None = None
                ) -> dict[str, Any]:
    g = cfg["F4"]
    reasons: list[str] = []
    checklist = evaluate_archive_checklist(cfg, repo_root=repo_root,
                                           data_root=data_root)
    for item in checklist["failed"]:
        reasons.append(f"archive_checklist {item['id']}: {item['detail']}")
    for key, required in (g.get("completion_checks") or {}).items():
        if required is True and m.get(key) is not True:
            reasons.append(f"completion check {key} not satisfied")
    if m.get("frozen_files_checked") != g["freeze_required"]["file_level_count"]:
        reasons.append(f"frozen files checked {m.get('frozen_files_checked')} != 9")
    tier = m.get("closeout_paper_tier")
    if tier not in ("achieved", "not_achieved"):
        reasons.append("closeout paper tier verdict not recorded")
    # Tier consistency: no second standard.  Recompute from the frozen gate
    # inputs when available and require the recorded verdict to match.
    if full_summary is not None and tier in ("achieved", "not_achieved"):
        f1m = full_summary.get("F1") or {}
        obj = _num(f1m.get("obj_at_25_full"))
        dino = _num(f1m.get("delivered_arm_dinov3"))
        if obj is not None and dino is not None:
            expected = "achieved" if (obj >= 0.42 and dino >= 0.65) else "not_achieved"
            if tier != expected:
                reasons.append(f"closeout_paper_tier {tier} inconsistent with "
                               f"frozen tier rule ({expected})")
    if m.get("merge_required", True) and m.get("merged_to_main") is not True:
        reasons.append("merge to main not completed")
    # Independent evidence checks (do not trust self-attested booleans alone)
    repo_root = Path(repo_root or ROOT)
    data_root = Path(data_root or DATA_ROOT)
    required_docs = {
        "closeout_assessment_v5_recorded": repo_root / "docs" / "phase15" / "closeout_assessment.md",
        "acceptance_report_recorded": repo_root / "docs" / "phase15" / "acceptance_report.md",
        "phase16_handoff_recorded": repo_root / "docs" / "phase15" / "phase16_handoff.md",
        "consistency_checklist_recorded": repo_root / "docs" / "phase15" / "plan_conformance_checklist.md",
    }
    for field, path in required_docs.items():
        if m.get(field) is True and not path.exists():
            reasons.append(f"{field} claims true but {path} is missing")
    d1_path = data_root / "regression_p15" / "final" / "comparison.json"
    if m.get("final_d1_run1_run2_compare_ok") is True:
        try:
            d1_doc = json.loads(d1_path.read_text(encoding="utf-8"))
            if d1_doc.get("ok") is not True:
                reasons.append("final D1 comparison.json is not ok=true")
        except (OSError, ValueError):
            reasons.append(f"final D1 comparison missing/unreadable: {d1_path}")
    freeze_path = repo_root / "docs" / "phase15" / "p0_freeze.json"
    try:
        freeze_doc = json.loads(freeze_path.read_text(encoding="utf-8"))
        n_frozen = len(freeze_doc.get("files") or {})
    except (OSError, ValueError):
        n_frozen = None
    if n_frozen is not None and m.get("frozen_files_checked") != n_frozen:
        reasons.append(f"frozen_files_checked {m.get('frozen_files_checked')} != "
                       f"manifest count {n_frozen}")
    if m.get("archive_checklist_all_passed") is True and not checklist["passed"]:
        reasons.append("archive_checklist_all_passed true but checklist failed")
    values = dict(m)
    values["archive_checklist_passed"] = checklist["passed"]
    values["archive_checklist_failed"] = checklist["failed"]
    values["archive_checklist_n_items"] = checklist["n_items"]
    values["frozen_files_checked"] = m.get("frozen_files_checked")
    return gate_state(values, not reasons, reasons)


def build_gate(summary: dict[str, Any], cfg: dict[str, Any], *,
               repo_root: Path | None = None, data_root: Path | None = None
               ) -> dict[str, Any]:
    return {
        "config_version": cfg.get("version"),
        "protocol_version": cfg.get("protocol_version"),
        "matched_set": cfg.get("matched_set"),
        "baseline_source_commit": cfg.get("baseline_source_commit"),
        "F1": evaluate_f1(summary.get("F1") or {}, cfg),
        "F2": evaluate_f2(summary.get("F2") or {}, cfg),
        "F3": evaluate_f3(summary.get("F3") or {}, cfg),
        "F4": evaluate_f4(summary.get("F4") or {}, cfg,
                          repo_root=repo_root, data_root=data_root,
                          full_summary=summary),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--summary", default=str(DEFAULT_SUMMARY))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--repo-root", default=str(ROOT))
    parser.add_argument("--data-root", default=str(DATA_ROOT))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    summary_path = Path(args.summary)
    summary = _json(summary_path) if summary_path.exists() else {}
    gate = build_gate(summary, cfg, repo_root=Path(args.repo_root),
                      data_root=Path(args.data_root))
    if not args.dry_run:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(gate, indent=2, ensure_ascii=False,
                                  default=float) + "\n", encoding="utf-8")
        print(f"WROTE {out}")
    for key in ("F1", "F2", "F3", "F4"):
        st = gate[key]
        print(f"{key}: {'PASS' if st['passed'] else 'FAIL'}"
              + (f" ({'; '.join(st['reasons'])})" if st["reasons"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
