#!/usr/bin/env python3
"""Phase 17 frozen final gate (protocol v1, P0).

Reads ``configs/gate_p17.yaml`` and the per-task Phase 17 summary artifacts
under ``runs_p17`` (or an explicit ``--summary`` JSON) and emits
``final_gate.json`` with two-state pass/fail for F1, F2a, F2b, F3, F4.
Missing/failed measurements fail closed and are reported as ``passed=false``
with a reason (never silently passed).

    python3 tools/phase17/final_gate.py --dry-run
    python3 tools/phase17/final_gate.py --out /mnt/E/pixel2sim/runs_p17/final_gate.json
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
DEFAULT_CONFIG = ROOT / "configs" / "gate_p17.yaml"
DEFAULT_SUMMARY = DATA_ROOT / "runs_p17" / "final_gate_inputs.json"
DEFAULT_OUT = DATA_ROOT / "runs_p17" / "final_gate.json"

GUARDRAIL_METRICS = (
    "obj_at_25_full",
    "pair_at_10cm_full",
    "closed_coverage_fixed_denominator_percent",
    "ocd_cm_full",
    "delivered_arm_dinov3",
)
HIGHER_IS_BETTER = {
    "obj_at_25_full",
    "pair_at_10cm_full",
    "closed_coverage_fixed_denominator_percent",
    "delivered_arm_dinov3",
}
MECHANISM_KEYS = ("F1", "F2a", "F2b", "F3")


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


def _load_doc(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except ValueError:
        return yaml.safe_load(text)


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


def five_metric_guardrail(candidate: dict[str, Any],
                          baseline: dict[str, Any],
                          *, eps: float = 1e-9) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    for key in GUARDRAIL_METRICS:
        c, b = candidate.get(key), baseline.get(key)
        higher = key in HIGHER_IS_BETTER
        if c is not None and b is not None:
            ok = (float(c) >= float(b) - eps) if higher else (
                float(c) <= float(b) + eps)
        else:
            ok = False
        checks[key] = {"candidate": c, "baseline": b,
                       "higher_is_better": higher, "ok": bool(ok)}
    failed = [k for k, v in checks.items() if not v["ok"]]
    return {"passed": not failed, "failed_metrics": failed, "checks": checks,
            "rule": ("all five guardrail metrics not worse than off-arm "
                     "measured baseline; any degradation -> rollback and "
                     "disclose realized-not-adopted")}


def _arm_metrics(mechanism: dict[str, Any]) -> dict[str, dict[str, Any]]:
    arms = mechanism.get("two_state_arms") or {}
    out: dict[str, dict[str, Any]] = {}
    for arm in ("off", "on"):
        metrics = ((arms.get(arm) or {}).get("metrics") or {})
        out[arm] = metrics
    return out


def _check_go_no_go(m: dict[str, Any], spec: dict[str, Any],
                    data_root: Path | None) -> list[str]:
    reasons: list[str] = []
    check = spec.get("gravitation_prereg_checks") or {}
    audit_rel = check.get("audit_file")
    if not audit_rel:
        return reasons
    path = _resolve_path(str(audit_rel), ROOT, data_root)
    if not path.exists():
        reasons.append(f"P0 audit missing: {path}")
        return reasons
    try:
        audit_doc = _json(path)
    except (OSError, ValueError) as exc:
        reasons.append(f"P0 audit unreadable: {exc}")
        return reasons
    go = _dotted(audit_doc, str(check.get("go_field")))
    if go is not True:
        rate_field = ("binding_error_rate"
                      if str(check.get("go_field", "")).find("p1_") >= 0
                      else "placement_error_rate")
        reasons.append(f"P0 audit go/no-go negative for this mechanism: "
                       f"{check.get('go_field')}={go!r} "
                       f"({rate_field}={_dotted(audit_doc, 'rates.' + rate_field)})")
    if m.get("p0_audit_go") is False:
        reasons.append("mechanism self-reports P0 audit negative")
    return reasons


def evaluate_mechanism(m: dict[str, Any], cfg: dict[str, Any],
                       task_key: str, *,
                       required_flags: list[str] | None = None,
                       two_state_override: dict[str, Any] | None = None,
                       data_root: Path | None = None) -> dict[str, Any]:
    """Evaluate one mechanism item (F1 / F2a / F2b / F3)."""
    spec = cfg[task_key]
    gates = spec["gates"]
    baseline = cfg["baseline"]
    reasons: list[str] = []
    impl = gates.get("implementation") or {}
    flags = list(required_flags if required_flags is not None
                 else (impl.get("flags") or []))
    for flag in flags:
        if m.get(flag) is not True:
            reasons.append(f"implementation flag not true: {flag}")

    two_state = dict(two_state_override or gates.get("two_state") or {})
    arms = m.get("two_state_arms") or {}
    off_m = _arm_metrics(m)["off"]
    on_m = _arm_metrics(m)["on"]
    for arm_name, metrics in (("off", off_m), ("on", on_m)):
        if not metrics:
            reasons.append(f"two-state arm '{arm_name}' metrics missing")
        for key in GUARDRAIL_METRICS:
            if key not in metrics:
                reasons.append(f"two-state arm '{arm_name}' missing metric {key}")
    if m.get("two_state_table_recorded") is not True:
        reasons.append("two-state (off/on) table not recorded")

    on_meta = arms.get("on") or {}
    calls = on_meta.get("model_calls")
    cap = two_state.get("model_calls_max")
    if calls is None:
        reasons.append("on-arm model calls not recorded")
    elif cap is not None and int(calls) > int(cap):
        reasons.append(f"on-arm model calls {calls} > cap {cap}")
    scenes_n = on_meta.get("scenes_evaluated")
    if scenes_n is None or int(scenes_n) != int(two_state.get("scenes_total", 9)):
        reasons.append(f"on-arm scenes evaluated {scenes_n} != "
                       f"{two_state.get('scenes_total', 9)}")
    off_scenes = (arms.get("off") or {}).get("scenes_evaluated")
    if off_scenes is None or int(off_scenes) != int(two_state.get("scenes_total", 9)):
        reasons.append(f"off-arm scenes evaluated {off_scenes} != "
                       f"{two_state.get('scenes_total', 9)}")

    guard_baseline = dict(baseline)
    guard_baseline.update(
        (cfg.get("guardrail") or {}).get("two_state_baseline") or {})
    guard = five_metric_guardrail(on_m, guard_baseline,
                                  eps=float(cfg["guardrail"]["eps"]))
    if on_m and not guard["passed"]:
        reasons.append("five-metric guardrail degraded on ON arm: "
                       f"{guard['failed_metrics']} -> rollback "
                       "(realized-not-adopted)")
    floor = _num((cfg.get("guardrail") or {}).get("absolute_floor_dinov3")
                 or baseline.get("delivered_arm_dinov3"))
    if floor is not None:
        for arm_name, metrics in (("off", off_m), ("on", on_m)):
            dino_val = _num(metrics.get("delivered_arm_dinov3"))
            if dino_val is not None and dino_val < floor - 1e-9:
                reasons.append(f"absolute DINOv3 floor failed on {arm_name} arm: "
                               f"{dino_val} < {floor}")

    adopted = m.get("adopted")
    if adopted is not True:
        reasons.append("mechanism not adopted (guardrail rollback / "
                       "realized-not-adopted)")
    if adopted is not True and m.get("realized_not_adopted_disclosed") is not True:
        reasons.append("realized-not-adopted disclosure missing after rollback")

    # Honest delta reporting + pre-registered upper bound.
    deltas = m.get("deltas_vs_baseline") or {}
    honest = gates.get("honest_reporting") or {}
    for field in honest.get("required_delta_fields") or []:
        if _num(deltas.get(field)) is None:
            reasons.append(f"delta vs baseline not reported: {field}")
    bound_cfg = honest.get("upper_bound_obj_gain_required")
    bound_rec = _num(m.get("upper_bound_obj_gain_preregistered"))
    if bound_cfg is not None:
        if bound_rec is None or abs(bound_rec - float(bound_cfg)) > 1e-12:
            reasons.append(f"pre-registered upper bound "
                           f"{m.get('upper_bound_obj_gain_preregistered')} != "
                           f"{bound_cfg}")
    if m.get("upper_bound_statement_recorded") is not True:
        reasons.append("upper-bound statement not recorded")

    reasons.extend(_check_go_no_go(m, spec, data_root))

    values = dict(m)
    values["guardrail"] = guard
    values["guardrail_baseline_used"] = guard_baseline
    values["absolute_floor_dinov3"] = floor
    values["off_arm_metrics"] = off_m
    values["on_arm_metrics"] = on_m
    values["off_arm_deltas"] = {
        k: (_num(off_m.get(k)) - float(baseline[k]))
        if _num(off_m.get(k)) is not None and k in baseline else None
        for k in GUARDRAIL_METRICS}
    values["on_arm_deltas"] = {
        k: (_num(on_m.get(k)) - float(baseline[k]))
        if _num(on_m.get(k)) is not None and k in baseline else None
        for k in GUARDRAIL_METRICS}
    values["observed_obj_delta_vs_baseline"] = _num(
        deltas.get("obj_at_25_full"))
    values["model_calls"] = calls
    passed = not reasons
    return gate_state(values, passed, reasons)


def evaluate_f1(m: dict[str, Any], cfg: dict[str, Any],
                data_root: Path | None = None) -> dict[str, Any]:
    return evaluate_mechanism(m, cfg, "F1", data_root=data_root)


def evaluate_f2a(m: dict[str, Any], cfg: dict[str, Any],
                 data_root: Path | None = None) -> dict[str, Any]:
    return evaluate_mechanism(m, cfg, "F2a", data_root=data_root)


def evaluate_f2b(m: dict[str, Any], cfg: dict[str, Any],
                 data_root: Path | None = None) -> dict[str, Any]:
    return evaluate_mechanism(m, cfg, "F2b", data_root=data_root)


def evaluate_f3(m: dict[str, Any], cfg: dict[str, Any],
                data_root: Path | None = None) -> dict[str, Any]:
    spec = cfg["F3"]
    base = evaluate_mechanism(m, cfg, "F3", data_root=data_root)
    reasons = list(base["reasons"])
    prereg = spec.get("prereg") or {}
    # Anti-inflation + parity + GT-free selection hard checks.
    if m.get("anti_inflation_passed") is not True:
        reasons.append("P3b anti-inflation assertions failed/not recorded")
    if m.get("selection_gt_free_verified") is not True:
        reasons.append("P3b GT-free selection not verified")
    parity = prereg.get("parity") or {}
    pass_rate = _num(m.get("parity_pass_rate"))
    min_rate = _num(parity.get("pass_rate_min"))
    if pass_rate is None or min_rate is None or pass_rate < min_rate - 1e-9:
        reasons.append(f"P3b parity pass rate {pass_rate} < {min_rate}")
    if m.get("gt_missing_list_used_in_selector") is True:
        reasons.append("P3b anti-inflation violation: GT missing list in selector")
    if m.get("trust_drop_violation") is True:
        reasons.append("P3b trust-drop violation")
    collapse = prereg.get("geometry_richness") or {}
    per_obj = m.get("max_receipts_per_object")
    if per_obj is not None and _num(per_obj) is not None and \
            float(per_obj) > float(collapse.get("per_object_budget_receipts_max", 15)):
        reasons.append(f"P3b per-object receipts {per_obj} exceeds budget")
    values = dict(base["values"])
    values["anti_inflation_passed"] = m.get("anti_inflation_passed")
    values["selection_gt_free_verified"] = m.get("selection_gt_free_verified")
    values["parity_pass_rate"] = pass_rate
    return gate_state(values, not reasons, reasons)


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
        reasons.append(f"frozen files checked {m.get('frozen_files_checked')} != "
                       f"{g['freeze_required']['file_level_count']}")
    tier = m.get("closeout_paper_tier")
    if tier not in ("achieved", "not_achieved"):
        reasons.append("closeout paper tier verdict not recorded")

    rd = g["real_domain_non_regression"]
    rd_m = m.get("real_domain_non_regression") or {}
    if not isinstance(rd_m, dict) or not rd_m:
        rd_m = {k: m.get(k) for k in (
            "ycb_c5_passed", "ycb_c5_total",
            "lighting_boundary_all_scenes_passed",
            "material_delta_e_real", "delivery_arm_changed")}
    c5 = rd_m.get("ycb_c5_passed")
    if c5 is None or int(c5) < int(rd["ycb_c5_hard_min"]):
        reasons.append(f"real-domain C5 {c5} < {rd['ycb_c5_hard_min']}/5")
    if rd_m.get("lighting_boundary_all_scenes_passed") is not True:
        reasons.append("real-domain lighting not all-scene pass")
    de = _num(rd_m.get("material_delta_e_real"))
    if de is None or de > float(rd["material_delta_e_real_hard_max"]) + 1e-9:
        reasons.append(f"real-domain material delta E {de} > "
                       f"{rd['material_delta_e_real_hard_max']}")

    combo = g["delivery_arm_combination"]
    if combo.get("hard"):
        if m.get("delivery_arm_guardrail_passed") is not True:
            reasons.append("delivery arm combination guardrail not passed")
        if not m.get("delivered_arm"):
            reasons.append("delivered arm not recorded")
        if m.get("rejected_mechanisms_disclosed") is not True:
            reasons.append("rejected mechanisms (guardrail rollback) not disclosed")

    for rec in (g.get("closeout_v7") or {}).get("required_records") or []:
        rec_doc = m.get("closeout_v7_records") or {}
        if rec_doc.get(rec) is not True:
            reasons.append(f"closeout v7 required record missing: {rec}")

    if full_summary is not None and tier in ("achieved", "not_achieved"):
        obj = _num(((full_summary.get("F3") or {}).get("two_state_arms") or {})
                   .get("on", {}).get("metrics", {}).get("obj_at_25_full"))
        dino = _num(((full_summary.get("F3") or {}).get("two_state_arms") or {})
                    .get("on", {}).get("metrics", {}).get("delivered_arm_dinov3"))
        if obj is not None and dino is not None:
            expected = "achieved" if (obj >= 0.42 and dino >= 0.65) else "not_achieved"
            if tier != expected:
                reasons.append(f"closeout_paper_tier {tier} inconsistent with "
                               f"frozen tier rule ({expected})")
    if m.get("merge_required", True) and m.get("merged_to_main") is not True:
        reasons.append("merge to main not completed")

    repo_root = Path(repo_root or ROOT)
    data_root = Path(data_root or DATA_ROOT)
    required_docs = {
        "closeout_assessment_v7_recorded":
            repo_root / "docs" / "phase17" / "closeout_assessment_v7.md",
        "acceptance_report_recorded":
            repo_root / "docs" / "phase17" / "acceptance_report.md",
        "phase18_handoff_recorded":
            repo_root / "docs" / "phase17" / "phase18_handoff.md",
        "consistency_checklist_recorded":
            repo_root / "docs" / "phase17" / "plan_conformance_checklist.md",
    }
    for field, path in required_docs.items():
        if m.get(field) is True and not path.exists():
            reasons.append(f"{field} claims true but {path} is missing")
    d1_path = Path(g.get("d1_final", {}).get(
        "path", "regression_p17/final/comparison.json"))
    if not d1_path.is_absolute():
        d1_path = _resolve_path(str(d1_path), repo_root, data_root)
    if m.get("final_d1_run1_run2_compare_ok") is True:
        try:
            d1_doc = json.loads(d1_path.read_text(encoding="utf-8"))
            if d1_doc.get("ok") is not True:
                reasons.append("final D1 comparison.json is not ok=true")
        except (OSError, ValueError):
            reasons.append(f"final D1 comparison missing/unreadable: {d1_path}")
    freeze_path = repo_root / "docs" / "phase17" / "p0_freeze.json"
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
        "F1": evaluate_f1(summary.get("F1") or {}, cfg, data_root=data_root),
        "F2a": evaluate_f2a(summary.get("F2a") or {}, cfg, data_root=data_root),
        "F2b": evaluate_f2b(summary.get("F2b") or {}, cfg, data_root=data_root),
        "F3": evaluate_f3(summary.get("F3") or {}, cfg, data_root=data_root),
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
    for key in ("F1", "F2a", "F2b", "F3", "F4"):
        st = gate[key]
        print(f"{key}: {'PASS' if st['passed'] else 'FAIL'}"
              + (f" ({'; '.join(st['reasons'])})" if st["reasons"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
