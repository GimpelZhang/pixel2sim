#!/usr/bin/env python3
"""Phase 19 frozen final gate (protocol v1, P0).

Reads ``configs/gate_p19.yaml`` plus the per-task Phase 19 summary artifacts
under ``runs_p19`` and emits ``final_gate.json`` with two-state pass/fail for
F1, F2, F3, F4.  Missing/failed measurements fail closed.

    python3 tools/phase19/final_gate.py --dry-run
    python3 tools/phase19/final_gate.py --out /mnt/E/pixel2sim/runs_p19/final_gate.json
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path("/mnt/E/pixel2sim")
DEFAULT_CONFIG = ROOT / "configs" / "gate_p19.yaml"
DEFAULT_SUMMARY = DATA_ROOT / "runs_p19" / "final_gate_inputs.json"
DEFAULT_OUT = DATA_ROOT / "runs_p19" / "final_gate.json"
REQUIRED_DELTA_FIELDS = [
    "obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
    "closed_coverage_fixed_denominator_percent", "delivered_arm_dinov3",
    "measurement_residual_share",
]


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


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


def _resolve_single(check: dict[str, Any], *,
                    repo_root: Path | None = None,
                    data_root: Path | None = None) -> tuple[bool, str]:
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
            ok = value == check.get("equals")
            return ok, ("" if ok else
                        f"{path}::{check.get('value')} = {value!r} != {check.get('equals')!r}")
        if assertion == "json_le":
            num = _num(value)
            limit = _num(check.get("limit"))
            ok = num is not None and limit is not None and num <= limit
            return ok, ("" if ok else
                        f"{path}::{check.get('value')} {value} > {check.get('limit')}")
        if assertion == "json_gte":
            num = _num(value)
            limit = _num(check.get("limit"))
            ok = num is not None and limit is not None and num >= limit
            return ok, ("" if ok else
                        f"{path}::{check.get('value')} {value} < {check.get('limit')}")
        return False, f"unknown assert {assertion!r}"
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return False, f"{type(exc).__name__}: {exc}"


def resolve_check(item: dict[str, Any], *, repo_root: Path | None = None,
                  data_root: Path | None = None) -> tuple[bool, str]:
    """Resolve one checklist item; supports a single ``check`` or ``checks``."""
    if item.get("checks"):
        details = []
        ok_all = True
        for sub in item["checks"]:
            ok, detail = _resolve_single(sub, repo_root=repo_root,
                                         data_root=data_root)
            if not ok:
                ok_all = False
                details.append(detail)
        return ok_all, "; ".join(d for d in details if d)
    return _resolve_single(item.get("check") or {}, repo_root=repo_root,
                           data_root=data_root)


def evaluate_archive_checklist(cfg: dict[str, Any]) -> dict[str, Any]:
    items = ((cfg.get("F4") or {}).get("archive_checklist") or [])
    results = []
    failed = []
    for item in items:
        ok, detail = resolve_check(item)
        results.append({"id": item.get("id"), "ok": bool(ok),
                        "detail": detail})
        if not ok:
            failed.append({"id": item.get("id"), "detail": detail})
    return {"passed": bool(items) and not failed, "items": results,
            "failed": failed, "n_items": len(items)}


def five_metric_guardrail(candidate: dict[str, Any],
                          baseline: dict[str, Any],
                          *, eps: float = 1e-9) -> dict[str, Any]:
    metrics = ("obj_at_25_full", "pair_at_10cm_full",
               "closed_coverage_fixed_denominator_percent", "ocd_cm_full",
               "delivered_arm_dinov3")
    higher = {"obj_at_25_full", "pair_at_10cm_full",
              "closed_coverage_fixed_denominator_percent",
              "delivered_arm_dinov3"}
    checks: dict[str, Any] = {}
    for key in metrics:
        c, b = candidate.get(key), baseline.get(key)
        if c is not None and b is not None:
            ok = (float(c) >= float(b) - eps) if key in higher else (
                float(c) <= float(b) + eps)
        else:
            ok = False
        checks[key] = {"candidate": c, "baseline": b,
                       "higher_is_better": key in higher, "ok": bool(ok)}
    failed = [k for k, v in checks.items() if not v["ok"]]
    return {"passed": not failed, "failed_metrics": failed, "checks": checks}


def _gate(values: dict[str, Any], passed: bool,
          reasons: list[str]) -> dict[str, Any]:
    return {"values": values, "hard": True, "passed": bool(passed),
            "reasons": list(reasons)}


def _delta_fields_ok(summary: dict[str, Any]) -> tuple[bool, list[str]]:
    deltas = summary.get("deltas_vs_baseline") or {}
    missing = [k for k in REQUIRED_DELTA_FIELDS if k not in deltas]
    return (not missing), missing


def _flags_ok(summary: dict[str, Any]) -> bool:
    flags = summary.get("implementation_flags")
    return bool(flags) and all(bool(v) for v in (
        flags.values() if isinstance(flags, dict) else flags))


def evaluate_f1(summary: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = ((cfg.get("F1") or {}).get("gates") or {})
    pos = g.get("positive_gates") or {}
    reasons: list[str] = []
    flags_ok = _flags_ok(summary)
    if not flags_ok:
        reasons.append("F1 implementation flags missing/false")
    mg = summary.get("mask_quality_gates") or {}
    bleed_mean = _num(mg.get("bleed_iou_mean"))
    bleed_p90 = _num(mg.get("bleed_iou_p90"))
    cv_med = _num(mg.get("cross_view_consistency_median"))
    recall_ok = bool(mg.get("recall_gate_passed"))
    if bleed_mean is None or bleed_mean > float(
            (pos.get("bleed_iou_mean") or {}).get("max", 0.25)):
        reasons.append(f"bleed_iou_mean {bleed_mean} > 0.25")
    if bleed_p90 is None or bleed_p90 > float(
            (pos.get("bleed_iou_p90") or {}).get("max", 0.35)):
        reasons.append(f"bleed_iou_p90 {bleed_p90} > 0.35")
    if cv_med is None or cv_med < float(
            (pos.get("cross_view_consistency_median") or {}).get("min", 0.80)):
        reasons.append(f"cross_view_consistency_median {cv_med} < 0.80")
    if not recall_ok:
        reasons.append("F1 recall gate not passed")
    if not summary.get("two_state"):
        reasons.append("F1 two-state table missing")
    if summary.get("guardrail_passed") is not True:
        reasons.append("F1 five-metric guardrail not passed")
    if summary.get("adopted") is not True:
        reasons.append("F1 not adopted (adopted = guardrail_all5 AND obj_delta > 0)")
    delta_ok, missing = _delta_fields_ok(summary)
    if not delta_ok:
        reasons.append(f"required delta fields missing: {missing}")
    values = {
        "bleed_iou_mean": bleed_mean, "bleed_iou_p90": bleed_p90,
        "cross_view_consistency_median": cv_med,
        "recall_gate_passed": recall_ok,
        "implementation_flags_ok": flags_ok,
        "two_state_present": bool(summary.get("two_state")),
        "guardrail_passed": bool(summary.get("guardrail_passed")),
        "adopted": bool(summary.get("adopted")),
        "delta_fields_complete": delta_ok,
    }
    return _gate(values, not reasons, reasons)


def evaluate_f2(summary: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    g = ((cfg.get("F2") or {}).get("gates") or {})
    pos = g.get("positive_gates") or {}
    reasons: list[str] = []
    flags_ok = _flags_ok(summary)
    if not flags_ok:
        reasons.append("F2 implementation flags missing/false")
    mis = summary.get("misjudgment") or {}
    fp = _num(mis.get("fp_rate"))
    fn = _num(mis.get("fn_rate"))
    if fp is None or fp > float(
            (pos.get("misjudgment_fp_rate") or {}).get("max", 0.20)):
        reasons.append(f"misjudgment fp_rate {fp} > 0.20")
    if fn is None or fn > float(
            (pos.get("misjudgment_fn_rate") or {}).get("max", 0.20)):
        reasons.append(f"misjudgment fn_rate {fn} > 0.20")
    if not summary.get("two_state"):
        reasons.append("F2 two-state table missing")
    if summary.get("guardrail_passed") is not True:
        reasons.append("F2 five-metric guardrail not passed")
    if summary.get("adopted") is not True:
        reasons.append("F2 not adopted (adopted = guardrail_all5 AND obj_delta > 0)")
    delta_ok, missing = _delta_fields_ok(summary)
    if not delta_ok:
        reasons.append(f"required delta fields missing: {missing}")
    values = {"misjudgment_fp_rate": fp, "misjudgment_fn_rate": fn,
              "implementation_flags_ok": flags_ok,
              "two_state_present": bool(summary.get("two_state")),
              "guardrail_passed": bool(summary.get("guardrail_passed")),
              "adopted": bool(summary.get("adopted")),
              "delta_fields_complete": delta_ok}
    return _gate(values, not reasons, reasons)


def evaluate_f3(summary: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    flags_ok = _flags_ok(summary)
    if not flags_ok:
        reasons.append("F3 implementation flags missing/false")
    if summary.get("triggered") is False:
        reasons.append("F3 conditional trigger not met (P1/P2 not adopted)")
    ai = summary.get("anti_inflation_audit") or {}
    ai_ok = bool(ai) and bool(ai.get("passed"))
    if not ai_ok:
        reasons.append("F3 anti-inflation four assertions failed/missing")
    parity = summary.get("parity") or {}
    if not parity.get("passed"):
        reasons.append("F3 parity/anti-inflation gate not passed")
    if not summary.get("two_state"):
        reasons.append("F3 two-state table missing")
    if summary.get("guardrail_passed") is not True:
        reasons.append("F3 five-metric guardrail not passed")
    if summary.get("adopted") is not True:
        reasons.append("F3 not adopted (adopted = guardrail_all5 AND obj_delta > 0)")
    delta_ok, missing = _delta_fields_ok(summary)
    if not delta_ok:
        reasons.append(f"required delta fields missing: {missing}")
    values = {"implementation_flags_ok": flags_ok,
              "triggered": summary.get("triggered"),
              "anti_inflation_passed": ai_ok,
              "parity_passed": bool(parity.get("passed")),
              "two_state_present": bool(summary.get("two_state")),
              "guardrail_passed": bool(summary.get("guardrail_passed")),
              "adopted": bool(summary.get("adopted")),
              "delta_fields_complete": delta_ok}
    return _gate(values, not reasons, reasons)


def evaluate_f4(cfg: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    checklist = evaluate_archive_checklist(cfg)
    if not checklist["passed"]:
        reasons.append(f"archive_checklist failed: "
                       f"{[f['id'] for f in checklist['failed']]}")
    d1_cfg = ((cfg.get("F4") or {}).get("d1_final") or {})
    d1_path = _resolve_path(str(d1_cfg.get("path",
                                           "regression_p19/final/comparison.json")))
    d1_ok = False
    if d1_path.exists():
        try:
            d1_ok = json.loads(d1_path.read_text(encoding="utf-8")).get("ok") is True
        except (OSError, ValueError):
            d1_ok = False
    if not d1_ok:
        reasons.append(f"final D1 comparison not ok: {d1_path}")
    real = summary.get("real_domain_non_regression") or {}
    if not real:
        real_path = DATA_ROOT / "runs_p19" / "p4" / "real_domain_non_regression.json"
        if real_path.exists():
            try:
                real = json.loads(real_path.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                real = {}
    real_ok = bool(real.get("passed"))
    if not real_ok:
        reasons.append("real-domain non-regression not passed")
    delivery = summary.get("delivery_arm_manifest") or {}
    if not delivery:
        reasons.append("delivery arm manifest missing")
    closeout_files = [
        "docs/phase19/acceptance_report.md",
        "docs/phase19/closeout_assessment_v9.md",
        "docs/phase19/phase20_handoff.md",
        "docs/phase19/plan_conformance_checklist.md",
    ]
    missing_docs = [f for f in closeout_files if not (ROOT / f).exists()]
    if missing_docs:
        reasons.append(f"closeout docs missing: {missing_docs}")
    merged = bool((summary.get("closeout") or {}).get("merged_to_main"))
    if not merged:
        reasons.append("user approval / merge not recorded")
    values = {
        "archive_checklist_passed": checklist["passed"],
        "archive_checklist_items": checklist["n_items"],
        "archive_checklist_failed": [f["id"] for f in checklist["failed"]],
        "d1_compare_ok": d1_ok,
        "real_domain_non_regression_passed": real_ok,
        "delivery_arm_manifest_present": bool(delivery),
        "docs_present": not missing_docs,
        "merged_to_main": merged,
    }
    out = _gate(values, not reasons, reasons)
    out["archive_checklist"] = checklist
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--summary", default=str(DEFAULT_SUMMARY))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    inputs_path = Path(args.summary)
    inputs = (json.loads(inputs_path.read_text(encoding="utf-8"))
              if inputs_path.exists() else {})
    f1_doc = inputs.get("F1") or {}
    f2_doc = inputs.get("F2") or {}
    f3_doc = inputs.get("F3") or {}
    f4_doc = inputs.get("F4") or {}
    payload = {
        "stage": "phase19_final_gate",
        "config": str(args.config),
        "summary": str(args.summary),
        "F1": evaluate_f1(f1_doc, cfg),
        "F2": evaluate_f2(f2_doc, cfg),
        "F3": evaluate_f3(f3_doc, cfg),
        "F4": evaluate_f4(cfg, f4_doc),
    }
    payload["verdicts"] = {k: bool(payload[k]["passed"])
                           for k in ("F1", "F2", "F3", "F4")}
    if args.dry_run:
        print(json.dumps({"verdicts": payload["verdicts"]}, indent=1))
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=str) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    print(json.dumps({"verdicts": payload["verdicts"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
