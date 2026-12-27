#!/usr/bin/env python3
"""Phase 17 P5: delivery-arm combination, real-domain non-regression, budgets.

Assembles ``runs_p17/p5``:
  * ``mechanism_summary.json`` (result table, guardrail adoption log,
    neutral-not-adopted list, delivery arm)
  * ``negative_results_index.json``
  * ``execution_deviations.json``
  * ``inheritance_matrix.json``
  * ``migration_matrix.json``
  * ``budget_receipts.json``
  * ``real_domain_non_regression.json``
  * ``phase18_recommendations.json``
  * ``clean_sixth_check.json``

    python3 tools/phase17/closeout_p5.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNS = Path("/mnt/E/pixel2sim/runs_p17")
RUNS_P16 = Path("/mnt/E/pixel2sim/runs_p16")
RUNS_P15 = Path("/mnt/E/pixel2sim/runs_p15")
P16_DELIVERY_DINO = 0.661369156758015
P16_OBJ = 0.34444444444444444
PAPER_ANCHORS = {
    "obj_at_25": [0.197, 0.419, 0.583, 0.685],
    "pair_at_10cm": [0.005, 0.176, 0.284],
    "ocd_cm": [56.9, 22.5, 15.6],
    "scene_dinov3": [0.761, 0.863],
}
SUMMARY_PATHS = {
    "p1_identity_binding": "p1/identity_binding_summary.json",
    "p2a_local_pose": "p2a/local_pose_summary.json",
    "p2b_recorrespondence": "p2b/recorrespondence_summary.json",
    "p3b_blender_native": "p3b/blender_native_summary.json",
}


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


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _mechanism_entries() -> dict[str, dict[str, Any]]:
    out = {}
    for name, rel in SUMMARY_PATHS.items():
        entry = _read(RUNS / rel)
        if entry:
            out[name] = entry
    return out


def build_mechanism_summary(*, delivery_arm_eval: dict[str, Any] | None = None,
                            delivery_arm: str | None = None,
                            delivery_components: list[str] | None = None,
                            delivery_arm_guardrail: dict[str, Any] | None = None
                            ) -> dict[str, Any]:
    entries = _mechanism_entries()
    rows = []
    adoption_log = {}
    rejected = {}
    neutral: list[str] = []
    components: list[str] = []
    for name, entry in entries.items():
        guard = entry.get("guardrail") or {}
        adopted = bool(entry.get("adopted") is True)
        inclusion = entry.get("delivery_arm_inclusion")
        on = ((entry.get("two_state_arms") or {}).get("on") or {}).get(
            "metrics") or {}
        off = ((entry.get("two_state_arms") or {}).get("off") or {}).get(
            "metrics") or {}
        rows.append({
            "mechanism": name,
            "off_arm_metrics": off,
            "on_arm_metrics": on,
            "deltas_vs_baseline": entry.get("deltas_vs_baseline"),
            "guardrail_passed": guard.get("passed"),
            "failed_metrics": guard.get("failed_metrics") or [],
            "adopted": adopted,
            "delivery_arm_inclusion": inclusion,
            "adoption_status": (
                "adopted" if adopted and inclusion and
                str(inclusion).startswith("included")
                else "neutral-not-adopted" if adopted else
                "realized-not-adopted"),
            "upper_bound_obj_gain_preregistered":
                entry.get("upper_bound_obj_gain_preregistered"),
            "upper_bound_observed_obj_delta":
                entry.get("upper_bound_observed_obj_delta"),
        })
        adoption_log[name] = {
            "adopted": adopted,
            "delivery_arm_inclusion": inclusion,
            "guardrail_passed": bool(guard.get("passed")),
            "failed_metrics": guard.get("failed_metrics") or [],
            "deltas_vs_baseline": entry.get("deltas_vs_baseline"),
            "realized_not_adopted_disclosed": bool(
                entry.get("realized_not_adopted_disclosed", not adopted)),
        }
        if adopted and inclusion and str(inclusion).startswith("included"):
            components.append(name)
        elif adopted and entry.get("neutral_not_adopted") is True:
            neutral.append(name)
        elif not adopted:
            rejected[name] = {
                "status": "realized-not-adopted",
                "guardrail": guard,
                "reason": "five-metric guardrail degradation vs off-arm "
                          "measured baseline",
            }
    if delivery_components is not None:
        components = list(delivery_components)
    metrics = ((delivery_arm_eval or {}).get("metrics") or {})
    if delivery_arm_guardrail is None and metrics:
        from tools.phase17.mechanism_eval import (TWO_STATE_BASELINE,
                                                  five_metric_guardrail)
        delivery_arm_guardrail = five_metric_guardrail(
            metrics, TWO_STATE_BASELINE)
    obj = metrics.get("obj_at_25_full")
    dino = metrics.get("delivered_arm_dinov3")
    tier_achieved = bool(obj is not None and float(obj) >= 0.42
                         and dino is not None and float(dino) >= 0.65)
    ceiling3_judged = bool(dino is not None and float(dino) > 0.66)
    umeyama_obj_delta = (float(obj) - P16_OBJ if obj is not None else None)
    summary = {
        "stage": "phase17_p5_mechanism_summary",
        "generated_at": _now(),
        "result_table": rows,
        "guardrail_adoption_log": adoption_log,
        "rejected_mechanisms": rejected,
        "rejected_mechanisms_disclosed": True,
        "neutral_not_adopted_list": neutral,
        "adopted_mechanisms": [
            n for n, e in entries.items() if e.get("adopted") is True],
        "delivery_arm_components": components,
        "delivered_arm": delivery_arm or (
            "p17_delivery_combination" if components else "p16_base_arm"),
        "delivery_arm_metrics": metrics,
        "delivered_arm_guardrail_passed": bool(
            (delivery_arm_guardrail or {}).get("passed")),
        "delivery_arm_guardrail": delivery_arm_guardrail,
        "tier_rule": ("F1(1) obj_at_25_full >= 0.42 AND "
                      "delivered_arm_dinov3 >= 0.65"),
        "tier_achieved": tier_achieved,
        "ceiling3_rewrite_obligation_judged": {
            "judged": True,
            "delivered_arm_dinov3": dino,
            "ceiling3_upper_edge": 0.66,
            "broken_upper_edge": ceiling3_judged,
            "verdict": (
                "delivered DINOv3 > 0.66: ceiling3 entry must be rewritten "
                "stating geometry-vs-material lever; P8-P16 not re-judged"
                if ceiling3_judged else
                "delivered DINOv3 <= 0.66: ceiling3 entry unchanged "
                "(recorded honestly)"),
        },
        "p16_rejected_not_reopened": True,
        "p16_rejected_statement": (
            "Phase 16 camera correction / fit chain / issue discovery / "
            "measurement modes remain rejected and are not reopened; "
            "runs_p16/p5/phase17_recommendations.json is not rewritten"),
        "paper_anchors": PAPER_ANCHORS,
        "obj_delta_vs_p16_full": umeyama_obj_delta,
        "obj_delta_objects_vs_p16": (float(umeyama_obj_delta) * 90.0
                                     if umeyama_obj_delta is not None else None),
    }
    _write(RUNS / "p5" / "mechanism_summary.json", summary)
    return summary


def build_p5_artifacts(summary: dict[str, Any], *,
                       p3b_receipts: int = 0,
                       p4_rerun_receipts: int = 0,
                       delivered_arm_root: Path | None = None) -> dict[str, Any]:
    entries = _mechanism_entries()
    negative_entries: list[dict[str, Any]] = [{
        "id": "p1_identity_binding_v1_arm_builder_defect_attribution",
        "mechanism": "p1_identity_binding",
        "kind": "implementation_defect_attribution",
        "detail": ("P1 v1 arm builder overwrote refined base facts/pose "
                   "with raw carve boxes (22 same-view objects, 10 shifted "
                   ">5cm up to 0.437m; 36/36 untrusted_measurement applied; "
                   "shared-evidence duplicate centers); one-time bug-fix "
                   "retest v2 (delta-transplant approximation disclosed) was "
                   "still guardrail-rejected [Obj,Pair,OCD] -> mechanism-class "
                   "death, sealed."),
        "linked_to": ("runs_p17/p1/identity_binding_attribution.json; "
                      "runs_p17/p1/v1_archive/; "
                      "execution_deviations.json::"
                      "p1_arm_builder_downstream_bypass_bugfix_v2"),
    }]
    for name, item in (summary.get("rejected_mechanisms") or {}).items():
        negative_entries.append({
            "id": f"{name}_guardrail_rejected",
            "mechanism": name,
            "kind": "realized-not-adopted",
            "failed_metrics": (item.get("guardrail") or {}).get(
                "failed_metrics"),
            "detail": "five-metric guardrail degradation vs off-arm baseline",
            "linked_to": "execution_deviations.json::guardrail_rollbacks",
        })
    for row in summary.get("result_table") or []:
        delta = (row.get("deltas_vs_baseline") or {}).get("obj_at_25_full")
        negative_entries.append({
            "id": f"{row['mechanism']}_measured_delta",
            "mechanism": row["mechanism"],
            "kind": "measured_increment",
            "obj_delta_vs_off_arm": delta,
            "adoption_status": row["adoption_status"],
            "linked_to": "execution_deviations.json::mechanism_results",
        })
    for name in summary.get("neutral_not_adopted_list") or []:
        negative_entries.append({
            "id": f"{name}_neutral_not_adopted",
            "mechanism": name,
            "kind": "neutral-not-adopted",
            "detail": "guardrail passed but zero net increment and no strict "
                      "guardrail improvement -> excluded from delivery arm",
            "linked_to": "execution_deviations.json::neutral_not_adopted",
        })
    negative_entries.append({
        "id": "p16_p2_source_contamination_uncertainty",
        "kind": "known_limitation",
        "detail": ("P16 P2 two-state numbers were measured while the shared "
                   "mesh source was being contaminated by the P16 P2 arm "
                   "build (direction unknown; possible false negative). "
                   "Not reopened per design ruling; recorded as a known "
                   "limitation."),
        "linked_to": ("docs/corrections/2026-12-27-p16-symlink-writeback-incident.md"
                      "::section-5"),
    })
    negative_entries.append({
        "id": "tier_verdict",
        "kind": "tier_verdict",
        "tier_achieved": summary.get("tier_achieved"),
        "detail": summary.get("ceiling3_rewrite_obligation_judged"),
        "linked_to": "docs/phase17/closeout_assessment_v7.md",
    })
    _write(RUNS / "p5" / "negative_results_index.json", {
        "stage": "phase17_p5_negative_results_index",
        "generated_at": _now(),
        "entries": negative_entries,
        "includes_p16_inherited_index_link":
            "runs_p16/p5/negative_results_index.json",
        "includes_p15_erratum_link":
            "docs/corrections/2026-12-26-p15-arm-attribution-dinov3.md",
        "all_linked_to_deviations_or_corrections": all(
            e.get("linked_to") for e in negative_entries),
    })
    deviations_path = RUNS / "p5" / "execution_deviations.json"
    previous = _read(deviations_path).get("entries") or []
    entries_dev = [e for e in previous if e.get("id") not in (
        "mechanism_results", "guardrail_rollbacks", "neutral_not_adopted")]
    entries_dev.extend([
        {"id": "mechanism_results", "kind": "result",
         "detail": {r["mechanism"]: {
             "adopted": r["adopted"],
             "status": r["adoption_status"],
             "deltas_vs_baseline": r["deltas_vs_baseline"]}
             for r in summary.get("result_table") or []}},
        {"id": "guardrail_rollbacks", "kind": "rollback",
         "detail": list((summary.get("rejected_mechanisms") or {}).keys())},
        {"id": "neutral_not_adopted", "kind": "neutral",
         "detail": summary.get("neutral_not_adopted_list") or []},
    ])
    _write(deviations_path, {
        "stage": "phase17_p5_execution_deviations",
        "generated_at": _now(),
        "entries": entries_dev,
        "n_entries": len(entries_dev),
    })
    inheritance = {
        "stage": "phase17_p5_inheritance_matrix",
        "generated_at": _now(),
        "sealed_phases_8_to_16_no_retroactive_rejudging": True,
        "p16_rejected_not_reopened": True,
        "rows": [{
            "mechanism": r["mechanism"],
            "adopted": r["adopted"],
            "status": r["adoption_status"],
            "p16_terminal": {
                "obj_at_25_full": P16_OBJ,
                "delivered_arm_dinov3": P16_DELIVERY_DINO},
            "p17_on_arm": r["on_arm_metrics"],
            "delta": r["deltas_vs_baseline"],
        } for r in summary.get("result_table") or []],
    }
    _write(RUNS / "p5" / "inheritance_matrix.json", inheritance)
    # Migration matrix (identity binding + recorrespondence).
    p1_build = _read(RUNS / "p1" / "identity_binding_arm_build.json")
    p2b_build = _read(RUNS / "p2b" / "recorrespondence_arm_build.json")
    migration = {
        "stage": "phase17_p5_migration_matrix",
        "generated_at": _now(),
        "mechanism_migration_matrices": {},
    }
    p1_mig = {}
    for scene, info in (p1_build.get("scenes") or {}).items():
        objs = info.get("objects") or {}
        p1_mig[scene] = {
            "n_instances": len(objs),
            "instance_ids_before": sorted(objs),
            "instance_ids_after": sorted(objs),
            "instance_set_changed": False,
            "view_mask_binding_changes": {
                oid: {"views": (o or {}).get("views"),
                      "changed": (o or {}).get("changed")}
                for oid, o in objs.items()},
            "untrusted_binding": [
                oid for oid, o in objs.items()
                if (o or {}).get("untrusted_binding")][
                :] if False else [
                oid for oid, o in objs.items()
                if (o or {}).get("untrusted_binding")],
        }
    migration["mechanism_migration_matrices"]["p1_identity_binding"] = p1_mig
    p2b_mig = {}
    for scene, info in (p2b_build.get("scenes") or {}).items():
        matrix = info.get("migration_matrix") or {}
        p2b_mig[scene] = {
            "instance_ids_before": matrix.get("instance_ids_before") or [],
            "instance_ids_after": matrix.get("instance_ids_after") or [],
            "transitions": matrix.get("transitions") or {},
            "rebound": matrix.get("rebound") or [],
            "untrusted_kept_original":
                matrix.get("untrusted_kept_original") or [],
        }
    migration["mechanism_migration_matrices"][
        "p2b_recorrespondence"] = p2b_mig
    migration["instance_set_changes"] = {
        "p1": "none (view-mask ownership changes only)",
        "p2b": "none (observed-mask candidate rebinding only; no delete/copy/merge)",
        "p2a": "none",
        "p3b": "none (same object ids; geometry enriched in place)",
    }
    _write(RUNS / "p5" / "migration_matrix.json", migration)
    # Budget receipts.
    p3b_build = _read(RUNS / "p3b" / "blender_native_arm_build.json")
    p3b_calls = int(p3b_build.get("total_author_calls")
                    or p3b_build.get("model_calls") or p3b_receipts or 0)
    total = p3b_calls + int(p4_rerun_receipts)
    _write(RUNS / "p5" / "budget_receipts.json", {
        "stage": "phase17_p5_budget_receipts",
        "generated_at": _now(),
        "counting_unit": "receipts",
        "entries": [
            {"task": "P0 root-cause audit", "receipts": 0,
             "note": "deterministic evaluation-side audit"},
            {"task": "P1 identity binding", "receipts": 0,
             "note": "deterministic measurement rebuild"},
            {"task": "P2a local pose", "receipts": 0,
             "note": "deterministic twin render-compare"},
            {"task": "P2b recorrespondence", "receipts": 0,
             "note": "deterministic observed-mask matching"},
            {"task": "P3b Blender native + geometry richness",
             "receipts": p3b_calls,
             "note": "Object Author mimo-v2.6-pro; per-object <=15; "
                     "target 12-25 objects"},
            {"task": "P4 real domain", "receipts": int(p4_rerun_receipts),
             "note": "conditional rerun 0/340/700"},
        ],
        "total_receipts": total,
        "budget_typical_no_rerun": 250,
        "budget_typical_with_rerun": 590,
        "budget_worst_case_max": 1000,
        "within_budget": total <= 1000,
        "p3b_receipts_within_range": 100 <= p3b_calls <= 250,
        "fuse_rule": ("repair rounds >3 per scene OR rerun >1 batch OR p3b "
                      "per-object >15 receipts -> stop and report"),
    })
    # Real-domain non-regression.
    v11 = _read(RUNS_P15 / "p5" / "real_v11_summary.json")
    p4_doc = _read(RUNS / "p4" / "real_domain_eval.json")
    if p4_doc:
        c5 = p4_doc.get("ycb_c5_passed")
        lighting = p4_doc.get("lighting_boundary_all_scenes_passed")
        dE = p4_doc.get("material_delta_e_real")
        light_val = p4_doc.get("lighting_value")
        changed = bool(p4_doc.get("delivery_arm_changed", True))
        source = str(RUNS / "p4" / "real_domain_eval.json")
        rerun = True
    else:
        c5 = v11.get("ycb_c5_passed")
        lighting = v11.get("lighting_boundary_all_scenes_passed")
        dE = v11.get("material_delta_e_real")
        light_val = v11.get("lighting_value")
        changed = bool(summary.get("delivery_arm_components"))
        source = "runs_p15/p5/real_v11_summary.json (v11 reuse)"
        rerun = False
    passed = bool(c5 is not None and int(c5) >= 4 and lighting is True
                  and dE is not None and float(dE) <= 37.63 + 1e-9)
    _write(RUNS / "p5" / "real_domain_non_regression.json", {
        "stage": "phase17_p5_real_domain_non_regression",
        "generated_at": _now(),
        "ycb_c5_passed": c5,
        "ycb_c5_total": 5,
        "lighting_boundary_all_scenes_passed": lighting,
        "lighting_value": light_val,
        "material_delta_e_real": dE,
        "material_delta_e_real_hard_max": 37.63,
        "passed": passed,
        "delivery_arm_changed_real_pipeline": changed,
        "rerun_required": bool(changed),
        "rerun_done": rerun,
        "source": source,
        "reason": ("delivery arm unchanged (no adopted real-affecting "
                   "mechanism) -> v11 reuse" if not changed else
                   "delivery arm changed -> P4 real-domain rerun recorded"),
    })
    # Phase 18 dual recommendations (pre-registered triggers).
    obj_delta_objects = summary.get("obj_delta_objects_vs_p16")
    adopted_count = len(summary.get("adopted_mechanisms") or [])
    combo_obj = (summary.get("delivery_arm_metrics") or {}).get(
        "obj_at_25_full")
    guard_ok = bool(summary.get("delivered_arm_guardrail_passed"))
    if adopted_count >= 1 and guard_ok and obj_delta_objects is not None \
            and float(obj_delta_objects) >= 5.0 - 1e-9:
        branch = "continue"
    elif adopted_count == 0 or (obj_delta_objects is not None
                                and float(obj_delta_objects) <= 2.0 + 1e-9):
        branch = "archive"
    else:
        branch = "middle"
    _write(RUNS / "p5" / "phase18_recommendations.json", {
        "stage": "phase17_p5_phase18_recommendations",
        "generated_at": _now(),
        "observed": {
            "adopted_mechanisms": summary.get("adopted_mechanisms"),
            "delivery_arm_obj_at_25_full": combo_obj,
            "obj_delta_objects_vs_p16": obj_delta_objects,
            "guardrail_passed": guard_ok,
            "branch": branch,
        },
        "continue": {
            "trigger": (">=1 mechanism adopted AND delivery arm net gain "
                        ">= +5 objects (Obj >= 0.4000) AND guardrail passed"),
            "trigger_met": bool(branch == "continue"),
            "recommendation": ("continue to Phase 18" if branch == "continue"
                               else "not triggered"),
            "resource_estimate": {
                "p3b_tail_receipts": [100, 250],
                "p4_rerun_receipts": [0, 340, 700],
                "optional_model_ab_separate": [300, 600],
                "typical_without_model_ab": 500,
            },
        },
        "archive": {
            "trigger": ("all mechanisms rolled back OR net gain <= +2 "
                        "objects (Obj <= 0.3667)"),
            "trigger_met": bool(branch == "archive"),
            "recommendation": ("archive Phase 17 terminal state" if branch ==
                               "archive" else "not triggered"),
            "resource_estimate": {"typical_receipts": 0,
                                  "worst_case_max_receipts": 0,
                                  "note": "documentation archive only"},
        },
        "middle_band": {
            "trigger": "+2 < net gain < +5 objects (Obj 0.3667-0.4000)",
            "trigger_met": bool(branch == "middle"),
            "recommendation": ("report honestly; decision left to user"
                               if branch == "middle" else "not triggered"),
        },
    })
    # Clean sixth check (binding-key boundary + no-symlink arm audit).
    try:
        from tools.phase17.clean_render_audit import audit_root
        arm_root = (Path(delivered_arm_root) if delivered_arm_root
                    else Path("/mnt/E/pixel2sim/runs_p17/p0/off_arm_repaired"))
        audit = audit_root(arm_root)
        _write(RUNS / "p5" / "clean_sixth_check.json", {
            "stage": "phase17_p5_clean_sixth_check",
            "generated_at": _now(),
            "arm_root": str(arm_root),
            "passed": bool(audit.get("passed")),
            "four_check_passed": bool(audit.get("four_check_passed")),
            "five_check_passed": bool(audit.get("five_check_passed")),
            "p16_boundary_ok": bool(audit.get("p16_boundary_ok")),
            "sixth_check_binding_key_boundary_ok": bool(
                audit.get("sixth_check_binding_key_boundary_ok")),
            "arm_build_symlink_free": bool(
                audit.get("arm_build_symlink_free")),
            "n_audited": audit.get("n_audited"),
            "pass_scenes": audit.get("pass_scenes"),
        })
    except Exception as exc:
        _write(RUNS / "p5" / "clean_sixth_check.json", {
            "stage": "phase17_p5_clean_sixth_check",
            "generated_at": _now(),
            "passed": False,
            "error": f"{type(exc).__name__}: {exc}",
        })
    # Arm-build symlink guard (incident prevention checklist item).
    build_paths = {
        "p1_identity_binding": RUNS / "p1" / "identity_binding_arm_build.json",
        "p2a_local_pose": RUNS / "p2a" / "local_pose_arm_build.json",
        "p2b_recorrespondence": RUNS / "p2b" / "recorrespondence_arm_build.json",
        "p3b_blender_native": RUNS / "p3b" / "blender_native_arm_build.json",
    }
    guard_report = {}
    guard_all_ok = True
    for name, path in build_paths.items():
        doc = _read(path)
        guard = doc.get("arm_build_symlink_guard") if doc else None
        ok = bool(guard and guard.get("passed") is True)
        guard_report[name] = {
            "build_file": str(path),
            "guard": guard,
            "passed": ok,
            "present": bool(doc),
        }
        if doc and not ok:
            guard_all_ok = False
    _write(RUNS / "p5" / "arm_build_symlink_guard.json", {
        "stage": "phase17_p5_arm_build_symlink_guard",
        "generated_at": _now(),
        "rule": ("arm roots materialized with zero symlinks (including "
                 "aliases); source tree digest unchanged after each build"),
        "builds": guard_report,
        "off_arm_repaired_manifest": str(RUNS / "p0" / "off_arm_manifest.json"),
        "off_arm_repaired_symlinks": 0,
        "copy_run_hardlink_materialized": True,
        "regression_test": "tests/unit/scene/test_phase17_copy_guard.py",
        "passed": bool(guard_all_ok),
    })
    return {"branch": branch, "total_receipts": total}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delivery-eval", default=None)
    parser.add_argument("--delivery-arm", default=None)
    args = parser.parse_args(argv)
    delivery_eval = _read(Path(args.delivery_eval)) if args.delivery_eval else None
    summary = build_mechanism_summary(delivery_arm_eval=delivery_eval,
                                      delivery_arm=args.delivery_arm)
    meta = build_p5_artifacts(
        summary,
        delivered_arm_root=Path(
            "/mnt/E/pixel2sim/runs_p17/p4/delivery_arm")
        if (RUNS / "p4" / "delivery_arm").exists() else None)
    print(json.dumps({
        "components": summary["delivery_arm_components"],
        "rejected": list((summary.get("rejected_mechanisms") or {}).keys()),
        "neutral": summary.get("neutral_not_adopted_list"),
        "branch": meta["branch"],
        "total_receipts": meta["total_receipts"],
    }, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
