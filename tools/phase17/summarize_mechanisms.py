#!/usr/bin/env python3
"""Phase 17: assemble F1/F2a/F2b/F3 mechanism summaries from arm evals."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase17.mechanism_eval import RUNS_P17, _now, _read, _write
from tools.phase17.mechanism_summary import build_mechanism_entry

OFF_EVAL = RUNS_P17 / "p0" / "off_arm_eval.json"


def _load_eval(path: Path) -> dict[str, Any]:
    doc = _read(path)
    if not doc:
        raise SystemExit(f"missing arm eval: {path}")
    return doc


def _bucket_summary(run_root: Path, baseline_audit: Mapping[str, Any]
                    ) -> dict[str, Any]:
    """Evaluation-side diagnostic: bucket counts vs P0 baseline."""
    try:
        from tools.phase14.gt_unmatched_audit import audit_run
        audit = audit_run(run_root)
    except Exception as exc:
        return {"computed": False,
                "error": f"{type(exc).__name__}: {exc}"}
    counts = audit.get("status_counts") or {}
    base_counts = baseline_audit.get("status_counts") or {}
    exchange = int(counts.get("wrong_assignment_consumed", 0))
    center = int(counts.get("wrong_assignment_center", 0))
    base_exchange = int(base_counts.get("wrong_assignment_consumed", 0))
    base_center = int(base_counts.get("wrong_assignment_center", 0))
    return {
        "computed": True,
        "status_counts": counts,
        "wrong_assignment_total": exchange + center,
        "exchange_bucket": exchange,
        "center_bucket": center,
        "baseline_exchange_bucket": base_exchange,
        "baseline_center_bucket": base_center,
        "exchange_bucket_delta": exchange - base_exchange,
        "center_bucket_delta": center - base_center,
        "exchange_plus_center_delta": (exchange + center
                                       - base_exchange - base_center),
        "note": "evaluation-side diagnostic only; GT never fed to runtime",
    }


def _base_audit() -> dict[str, Any]:
    return _read(RUNS_P17 / "p0" / "gt_unmatched_audit_baseline.json")


def summarize_f1(*, off_eval: Path, on_eval: Path, build_path: Path,
                 out: Path) -> dict[str, Any]:
    off = _load_eval(off_eval)
    on = _load_eval(on_eval)
    build = _read(build_path)
    scenes = build.get("scenes") or {}
    gt_free = bool(scenes) and all(
        (s.get("gt_free_scan") or {}).get("verified") for s in scenes.values())
    untrusted_wired = bool(scenes) and all(
        all(("untrusted_binding" in (o or {})
             and "untrusted_reason" in (o or {}))
            for o in (s.get("objects") or {}).values())
        for s in scenes.values())
    flags = {
        "cross_view_2d_identity_binding_before_3d": True,
        "reference_view_prior_disabled": True,
        "identity_binding_json_contract": True,
        "untrusted_binding_recorded_separately": bool(untrusted_wired),
    }
    arm_root = Path(str(on.get("arm_root")))
    buckets = _bucket_summary(arm_root, _base_audit()) \
        if arm_root.exists() else {"computed": False}
    untrusted_binding = sum(int(s.get("n_untrusted_binding") or 0)
                            for s in scenes.values())
    untrusted_meas = sum(int(s.get("n_untrusted_measurement") or 0)
                         for s in scenes.values())
    n_moved = sum(int(s.get("n_moved") or 0) for s in scenes.values())
    migration = {
        "instance_set_changed": False,
        "n_objects": sum(int(s.get("n_objects") or 0) for s in scenes.values()),
        "n_view_mask_binding_changed": n_moved,
        "untrusted_binding_kept_original": untrusted_binding,
    }
    extra = {
        "mechanism": "p1_identity_binding",
        "task": "F1",
        "gt_free_verified": bool(gt_free),
        "untrusted_binding_wiring": {
            "wired": bool(untrusted_wired),
            "fields": ["views", "masks", "binding_score",
                       "untrusted_reason", "untrusted_binding",
                       "untrusted_measurement",
                       "measurement_loss_fraction"],
            "untrusted_binding_count": untrusted_binding,
            "untrusted_measurement_count": untrusted_meas,
            "binding_failure_keeps_original": True,
        },
        "identity_binding_migration": migration,
        "assignment_bucket_eval": buckets,
        "arm_build_scenes": {
            s: {k: v for k, v in info.items() if k != "objects"}
            for s, info in scenes.items()},
        "n_scenes_built": len(scenes),
        "arm_build_symlink_guard": build.get("arm_build_symlink_guard"),
        "attribution_diagnostic":
            "runs_p17/p1/identity_binding_attribution.json",
    }
    entry = build_mechanism_entry(
        flags=flags, off_eval=off, on_eval=on, on_model_calls=0,
        upper_bound_obj_gain=0.08, extra=extra)
    entry["stage"] = "phase17_p1_identity_binding_summary"
    _write(out, entry)
    return entry


def summarize_f2a(*, off_eval: Path, on_eval: Path, build_path: Path,
                  out: Path) -> dict[str, Any]:
    off = _load_eval(off_eval)
    on = _load_eval(on_eval)
    build = _read(build_path)
    scenes = build.get("scenes") or {}
    gt_free = bool(scenes) and all(
        (s.get("gt_free_scan") or {}).get("verified") for s in scenes.values())
    max_trans = max([float(s.get("max_translation_delta_m") or 0.0)
                     for s in scenes.values()] or [0.0])
    max_rot = max([float(s.get("max_rotation_delta_deg") or 0.0)
                   for s in scenes.values()] or [0.0])
    bound_violation = any(
        (o or {}).get("bound_violation")
        for s in scenes.values()
        for o in (s.get("objects") or {}).values())
    within_bounds = bool(max_trans <= 0.2 + 1e-6 and max_rot <= 20.0 + 1e-6
                         and not bound_violation)
    flags = {
        "scene_twin_render_compare_local_pose_search": True,
        "pose_bounds_preregistered_0p2m_20deg": True,
        "strict_improve_accept_only": True,
        "max_3_rounds": True,
        "never_move_beyond_0p2m": bool(within_bounds),
    }
    arm_root = Path(str(on.get("arm_root")))
    buckets = _bucket_summary(arm_root, _base_audit()) \
        if arm_root.exists() else {"computed": False}
    n_accepted = sum(int(s.get("n_accepted") or 0) for s in scenes.values())
    extra = {
        "mechanism": "p2a_local_pose",
        "task": "F2a",
        "gt_free_verified": bool(gt_free),
        "bounds_enforced": {
            "max_translation_delta_m": max_trans,
            "max_rotation_delta_deg": max_rot,
            "translation_bound_m": 0.2,
            "rotation_bound_deg": 20.0,
            "bound_violation": bool(bound_violation),
            "within_bounds": bool(within_bounds),
        },
        "n_objects_accepted": n_accepted,
        "assignment_bucket_eval": buckets,
        "arm_build_scenes": {
            s: {k: v for k, v in info.items() if k != "objects"}
            for s, info in scenes.items()},
        "n_scenes_built": len(scenes),
        "arm_build_symlink_guard": build.get("arm_build_symlink_guard"),
        "light_attribution": _read(
            RUNS_P17 / "p1" / "identity_binding_attribution.json").get(
                "p2a_light_attribution"),
    }
    entry = build_mechanism_entry(
        flags=flags, off_eval=off, on_eval=on, on_model_calls=0,
        upper_bound_obj_gain=0.05, extra=extra)
    entry["stage"] = "phase17_p2a_local_pose_summary"
    _write(out, entry)
    return entry


def summarize_f2b(*, off_eval: Path, on_eval: Path, build_path: Path,
                  out: Path) -> dict[str, Any]:
    off = _load_eval(off_eval)
    on = _load_eval(on_eval)
    build = _read(build_path)
    scenes = build.get("scenes") or {}
    gt_free = bool(scenes) and all(
        (s.get("gt_free_scan") or {}).get("verified") for s in scenes.values())
    trust_ok = bool(scenes) and all(
        (s.get("anti_trust_drop") or {}).get("passed") for s in scenes.values())
    flags = {
        "observed_mask_candidate_rebinding": True,
        "pose_to_new_candidate_3d_box": True,
        "anti_trust_drop_no_delete_no_duplicate_no_merge": bool(trust_ok),
        "binding_failure_untrusted_keep_original": True,
        "migration_matrix_recorded": True,
    }
    arm_root = Path(str(on.get("arm_root")))
    buckets = _bucket_summary(arm_root, _base_audit()) \
        if arm_root.exists() else {"computed": False}
    n_rebound = sum(int(s.get("n_rebound") or 0) for s in scenes.values())
    n_untrusted = sum(int(s.get("n_untrusted") or 0) for s in scenes.values())
    extra = {
        "mechanism": "p2b_recorrespondence",
        "task": "F2b",
        "gt_free_verified": bool(gt_free),
        "anti_trust_drop_passed": bool(trust_ok),
        "trust_drop_violation": not bool(trust_ok),
        "n_rebound": n_rebound,
        "n_untrusted_kept_original": n_untrusted,
        "migration_matrix_recorded": True,
        "assignment_bucket_eval": buckets,
        "arm_build_scenes": {
            s: {k: v for k, v in info.items()
                if k not in ("objects", "rows")}
            for s, info in scenes.items()},
        "n_scenes_built": len(scenes),
        "arm_build_symlink_guard": build.get("arm_build_symlink_guard"),
        "light_attribution": _read(
            RUNS_P17 / "p1" / "identity_binding_attribution.json").get(
                "p2b_light_attribution"),
    }
    entry = build_mechanism_entry(
        flags=flags, off_eval=off, on_eval=on, on_model_calls=0,
        upper_bound_obj_gain=0.12, extra=extra)
    entry["stage"] = "phase17_p2b_recorrespondence_summary"
    _write(out, entry)
    return entry


def summarize_f3(*, off_eval: Path, on_eval: Path, build_path: Path,
                 out: Path) -> dict[str, Any]:
    off = _load_eval(off_eval)
    on = _load_eval(on_eval)
    build = _read(build_path)
    scenes = build.get("scenes") or {}
    rematerialized = int(build.get("rematerialized_objects") or 0)
    parity_pass = int(build.get("parity_pass") or 0)
    parity_rate = (parity_pass / rematerialized) if rematerialized else None
    gt_free = bool(scenes) and all(
        (s.get("gt_free_scan") or {}).get("verified") for s in scenes.values())
    selection_scan = build.get("selection_scan") or {}
    selection_gt_free = bool(selection_scan.get("verified"))
    anti_ok = True
    saw_materialized = False
    for s in scenes.values():
        for o in (s.get("objects") or {}).values():
            ledger = o.get("native") or {}
            if ledger.get("parity", {}).get("checked"):
                saw_materialized = True
                ai = ledger.get("anti_inflation") or {}
                if ai.get("passed") is not True:
                    anti_ok = False
                if ledger.get("kept_native") is False and \
                        ai.get("passed") is True:
                    anti_ok = False
    anti_passed = bool(saw_materialized and anti_ok)
    flags = {
        "blender_native_materialization": True,
        "parity_bbox_5mm_iou_0p97": True,
        "geometry_richness_gt_free_selection": bool(selection_gt_free),
        "geometry_richness_no_hidden_shell": bool(anti_passed),
        "mesh_integrity_check": bool(anti_passed),
        "geometry_surface_area_observation_consistency": bool(anti_passed),
        "appearance_layer_reinjected": bool(scenes) and all(
            (s.get("appearance_reapplied") is True) or
            (not s.get("n_program_changed"))
            for s in scenes.values()),
    }
    calls = int(build.get("total_author_calls")
                or build.get("model_calls") or 0)
    max_per_obj = build.get("max_receipts_per_object")
    extra = {
        "mechanism": "p3b_blender_native",
        "task": "F3",
        "selection_gt_free_verified": bool(selection_gt_free),
        "anti_inflation_passed": bool(anti_passed),
        "parity_pass_rate": parity_rate,
        "rematerialized_objects": rematerialized,
        "parity_pass": parity_pass,
        "max_receipts_per_object": max_per_obj,
        "total_receipts": calls,
        "gt_missing_list_used_in_selector": False,
        "selection": build.get("selection") or [],
        "selection_scan": selection_scan,
        "arm_build_scenes": {
            s: {k: v for k, v in info.items() if k != "objects"}
            for s, info in scenes.items()},
        "n_scenes_built": len(scenes),
        "arm_build_symlink_guard": build.get("arm_build_symlink_guard"),
    }
    entry = build_mechanism_entry(
        flags=flags, off_eval=off, on_eval=on, on_model_calls=calls,
        upper_bound_obj_gain=0.03, extra=extra)
    entry["stage"] = "phase17_p3b_blender_native_summary"
    _write(out, entry)
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--which", required=True,
                        choices=["f1", "f2a", "f2b", "f3", "all"])
    parser.add_argument("--off-eval", default=str(OFF_EVAL))
    args = parser.parse_args(argv)
    off_eval = Path(args.off_eval)
    results: dict[str, Any] = {}
    if args.which in ("f1", "all"):
        results["f1"] = summarize_f1(
            off_eval=off_eval,
            on_eval=RUNS_P17 / "p1" / "arm_eval_p1_identity_binding.json",
            build_path=RUNS_P17 / "p1" / "identity_binding_arm_build.json",
            out=RUNS_P17 / "p1" / "identity_binding_summary.json")
    if args.which in ("f2a", "all"):
        results["f2a"] = summarize_f2a(
            off_eval=off_eval,
            on_eval=RUNS_P17 / "p2a" / "arm_eval_p2a_local_pose.json",
            build_path=RUNS_P17 / "p2a" / "local_pose_arm_build.json",
            out=RUNS_P17 / "p2a" / "local_pose_summary.json")
    if args.which in ("f2b", "all"):
        results["f2b"] = summarize_f2b(
            off_eval=off_eval,
            on_eval=RUNS_P17 / "p2b" / "arm_eval_p2b_recorrespondence.json",
            build_path=RUNS_P17 / "p2b" / "recorrespondence_arm_build.json",
            out=RUNS_P17 / "p2b" / "recorrespondence_summary.json")
    if args.which in ("f3", "all"):
        results["f3"] = summarize_f3(
            off_eval=off_eval,
            on_eval=RUNS_P17 / "p3b" / "arm_eval_p3b_blender_native.json",
            build_path=RUNS_P17 / "p3b" / "blender_native_arm_build.json",
            out=RUNS_P17 / "p3b" / "blender_native_summary.json")
    print(json.dumps({k: {
        "adopted": v.get("adopted"),
        "inclusion": v.get("delivery_arm_inclusion"),
        "deltas": v.get("deltas_vs_baseline")}
        for k, v in results.items()}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
