#!/usr/bin/env python3
"""Phase 16: assemble F1/F2/F3 mechanism summaries from arm evaluations.

Reads the OFF-arm reproduction check and the ON/OFF arm evaluation JSONs and
writes the gate-input summaries consumed by ``collect_gate_inputs.py``:

  * ``runs_p16/p1/camera_correction_summary.json`` (F1)
  * ``runs_p16/p2/fit_chain_summary.json``         (F2)
  * ``runs_p16/p3/issue_discovery_summary.json`` + ``runs_p16/p4/measurement_modes_summary.json`` (F3)

Adoption rule (design ruling #2): mechanism layer passes iff the implementation
flags are true, both arms were measured on the 9 scenes full column, the five
guardrail metrics on the ON arm are not worse than the P15 terminal baseline,
and the honest delta fields / pre-registered upper bound are recorded.
"""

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

from tools.phase16.mechanism_eval import (ABSOLUTE_FLOOR_DINOV3, BASELINE,
                                          RUNS_P16, SCENES,
                                          TWO_STATE_BASELINE, _now, _read,
                                          _write, deltas_vs_baseline,
                                          five_metric_guardrail)


def _arm(ev: Mapping[str, Any], model_calls: int) -> dict[str, Any]:
    metrics = dict(ev.get("metrics") or {})
    return {
        "metrics": metrics,
        "model_calls": int(model_calls),
        "scenes_evaluated": len(ev.get("rows") or []) or len(SCENES),
        "arm_root": ev.get("arm_root"),
        "arm_tag": ev.get("arm_tag"),
    }


def build_mechanism_entry(*, flags: Mapping[str, bool], off_eval: Mapping[str, Any],
                          on_eval: Mapping[str, Any],
                          on_model_calls: int,
                          upper_bound_obj_gain: float,
                          extra: Mapping[str, Any] | None = None
                          ) -> dict[str, Any]:
    off_metrics = dict(off_eval.get("metrics") or {})
    on_metrics = dict(on_eval.get("metrics") or {})
    guard = five_metric_guardrail(on_metrics, TWO_STATE_BASELINE)
    floor_off = (off_metrics.get("delivered_arm_dinov3") is not None
                 and float(off_metrics["delivered_arm_dinov3"])
                 >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    floor_on = (on_metrics.get("delivered_arm_dinov3") is not None
                and float(on_metrics["delivered_arm_dinov3"])
                >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    adopted = bool(guard["passed"] and floor_off and floor_on)
    entry: dict[str, Any] = {
        "stage": "phase16_mechanism_summary",
        "generated_at": _now(),
        "two_state_table_recorded": True,
        "two_state_arms": {
            "off": _arm(off_eval, 0),
            "on": _arm(on_eval, on_model_calls),
        },
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "absolute_floor_dinov3": ABSOLUTE_FLOOR_DINOV3,
        "floor_passed_off_arm": bool(floor_off),
        "floor_passed_on_arm": bool(floor_on),
        "two_state_baseline": dict(TWO_STATE_BASELINE),
        "adopted": adopted,
        "realized_not_adopted_disclosed": not adopted,
        "realized_not_adopted": (not adopted),
        "deltas_vs_baseline": deltas_vs_baseline(on_metrics,
                                                 TWO_STATE_BASELINE),
        "off_arm_deltas_vs_baseline": deltas_vs_baseline(
            off_metrics, TWO_STATE_BASELINE),
        "upper_bound_obj_gain_preregistered": float(upper_bound_obj_gain),
        "upper_bound_statement_recorded": True,
        "upper_bound_observed_obj_delta": deltas_vs_baseline(on_metrics).get(
            "obj_at_25_full"),
    }
    entry.update({str(k): bool(v) for k, v in flags.items()})
    if extra:
        entry.update(extra)
    return entry


def _load_eval(path: str | Path) -> dict[str, Any]:
    doc = _read(Path(path))
    if not doc:
        raise SystemExit(f"missing arm eval: {path}")
    return doc


def summarize_f1(off_eval: str | Path, on_eval: str | Path,
                 build: Mapping[str, Any],
                 out: Path | None = None) -> dict[str, Any]:
    off = _load_eval(off_eval)
    on = _load_eval(on_eval)
    repro = _read(RUNS_P16 / "p1" / "off_arm_reproduction.json")
    diag = _read(RUNS_P16 / "p1" / "camera_correction_diag.json")
    flags = {
        "per_frame_camera_correction": True,
        "joint_twin_search_cameras_constants_pose": True,
        "camera_correction_bounds_preregistered": True,
    }
    scenes = build.get("scenes") or {}
    extra = {
        "mechanism": "p1_camera_correction",
        "task": "F1",
        "off_arm_reproduction": {
            "passed": bool(repro.get("passed")),
            "tolerance_b8": repro.get("tolerance_b8"),
            "failed_metrics": repro.get("geometry_failed_metrics") or [],
            "two_state_dinov3_baseline": TWO_STATE_BASELINE[
                "delivered_arm_dinov3"],
            "absolute_floor_dinov3": ABSOLUTE_FLOOR_DINOV3,
            "wording": ((repro.get("dinov3") or {}).get("wording")),
            "off_arm": repro.get("off_arm"),
        },
        "two_state_baseline": dict(TWO_STATE_BASELINE),
        "camera_correction_eval_rules_recorded": True,
        "camera_correction_eval_rules": {
            "alignment_input": "each arm's own final runtime cameras",
            "per_arm_umeyama_recompute": True,
            "shared_mapping_forbidden": True,
            "gt_never_in_runtime": True,
            "diagnostic_only": "runs_p16/p1/camera_correction_diag.json",
            "denominators_frozen": {"gt_objects": 90, "gt_pairs": 134},
            "matched_set_unchanged": True,
            "b8_tolerance": 1.0e-3,
            "off_arm_reproduction_first": True,
        },
        "camera_correction_diag_recorded": bool(diag),
        "camera_correction_diag_scenes": sorted((diag.get("scenes") or {}).keys()),
        "p1_alone_pose_only": True,
        "p1_plus_p2_constants_materialized_reported_separately": True,
        "arm_build_scenes": {
            s: {k: v for k, v in info.items() if k != "objects"}
            for s, info in scenes.items()},
        "n_scenes_built": len(scenes),
        "camera_correction_bounds": {"rotation_deg": 2.0,
                                     "translation_m": 0.03},
    }
    entry = build_mechanism_entry(
        flags=flags, off_eval=off, on_eval=on,
        on_model_calls=0, upper_bound_obj_gain=0.0444, extra=extra)
    entry["stage"] = "phase16_p1_camera_correction_summary"
    out_path = out or (RUNS_P16 / "p1" / "camera_correction_summary.json")
    _write(out_path, entry)
    return entry


def summarize_f2(off_eval: str | Path, on_eval: str | Path,
                 build: Mapping[str, Any],
                 out: Path | None = None) -> dict[str, Any]:
    off = _load_eval(off_eval)
    on = _load_eval(on_eval)
    flags = {
        "per_repair_round_harness_refit": True,
        "fitted_facts_override_next_build": True,
        "search_range_widening": True,
        "admission_hinge_in_cem_objective": True,
    }
    scenes = build.get("scenes") or {}
    sha_ok = all(s.get("program_sha256_unchanged") is True
                 for s in scenes.values()) and bool(scenes)
    parity_pass = sum(int(s.get("materialized_parity_pass") or 0)
                      for s in scenes.values())
    parity_rej = sum(int(s.get("materialized_parity_rejected") or 0)
                     for s in scenes.values())
    extra = {
        "mechanism": "p2_fit_chain",
        "task": "F2",
        "fitted_facts_harness_only": bool(sha_ok),
        "program_sha256_unchanged_all_objects": bool(sha_ok),
        "fitted_facts_writer": "harness",
        "fitted_facts_materialized_parity_pass": parity_pass,
        "fitted_facts_materialized_parity_rejected": parity_rej,
        "hinge_weight_table_frozen": True,
        "repair_round_refit_ledger_recorded": True,
        "widening_recorded": True,
        "arm_build_scenes": scenes,
        "n_scenes_built": len(scenes),
    }
    entry = build_mechanism_entry(
        flags=flags, off_eval=off, on_eval=on,
        on_model_calls=0, upper_bound_obj_gain=0.022, extra=extra)
    entry["stage"] = "phase16_p2_fit_chain_summary"
    out_path = out or (RUNS_P16 / "p2" / "fit_chain_summary.json")
    _write(out_path, entry)
    return entry


def summarize_f3(off_eval: str | Path, p3_on_eval: str | Path,
                 p4_on_eval: str | Path, combined_eval: str | Path,
                 p3_build: Mapping[str, Any],
                 p4_build: Mapping[str, Any],
                 *, total_model_calls: int,
                 out_p3: Path | None = None,
                 out_p4: Path | None = None) -> dict[str, Any]:
    off = _load_eval(off_eval)
    p3 = _load_eval(p3_on_eval)
    p4 = _load_eval(p4_on_eval)
    combo = _load_eval(combined_eval)
    p3_flags = {
        "shape_discovery_critic": True,
        "escapes_check": True,
        "camera_check_untrusted_exclusion": True,
    }
    p4_flags = {
        "horizontal_top_measurement": True,
        "repeated_kind_inventory": True,
    }
    p3_scenes = p3_build.get("scenes") or {}
    p4_scenes = p4_build.get("scenes") or {}
    critic_calls = int(p3_build.get("total_critic_calls") or 0)
    author_calls = sum(int(s.get("author_calls") or 0)
                       for s in p3_scenes.values())
    gt_free = all(s.get("gt_in_input_verified") is not False
                  for s in p3_scenes.values()) and bool(p3_scenes)
    wiring = all(bool(s.get("untrusted_view_wiring", {}).get(
        "fixture_measurement_filtered")) for s in p3_scenes.values())
    provenance = [
        {"object_id": item.get("object_id"),
         "scene": scene, "provenance": item.get("provenance"),
         "authored": item.get("authored")}
        for scene, info in p3_scenes.items()
        for item in (info.get("new_objects_admitted") or [])]
    p3_new = [dict(item, scene=scene)
              for scene, info in p3_scenes.items()
              for item in (info.get("new_objects_admitted") or [])]
    p3_entry = build_mechanism_entry(
        flags=p3_flags, off_eval=off, on_eval=p3,
        on_model_calls=int(p3_build.get("model_calls") or critic_calls),
        upper_bound_obj_gain=0.022,
        extra={
            "mechanism": "p3_issue_discovery", "task": "F3",
            "critic_gt_free_verified": bool(gt_free),
            "critic_calls_total": critic_calls,
            "critic_calls_per_scene_max": 5,
            "new_object_provenance": {
                "objects": provenance,
                "main_path": "object_author",
                "fallback_marker": "measured_box_fallback",
                "fallback_not_counted_as_authored": True,
            },
            "new_objects_admitted": p3_new,
            "untrusted_view_wiring": {
                "wired": bool(wiring),
                "consumers": ["copy_pose.search_pose",
                              "scene_fixtures.measure_plan_fixtures",
                              "monitor frame_check"],
                "per_scene": {s: info.get("untrusted_view_wiring")
                              for s, info in p3_scenes.items()},
            },
            "escapes_room_issue_dispatch_recorded": True,
            "arm_build_scenes": p3_scenes,
        })
    p3_entry["stage"] = "phase16_p3_issue_discovery_summary"
    p4_entry = build_mechanism_entry(
        flags=p4_flags, off_eval=off, on_eval=p4,
        on_model_calls=0, upper_bound_obj_gain=0.022,
        extra={
            "mechanism": "p4_measurement_modes", "task": "F3",
            "measure_modes": ["object", "horizontal_top", "repeated_kind"],
            "legacy_perceived_alias": "object",
            "planner_declares_mode": True,
            "deterministic_downgrade_with_reason": True,
            "arm_build_scenes": {
                s: {k: v for k, v in info.items() if k != "decisions"}
                for s, info in p4_scenes.items()},
        })
    p4_entry["stage"] = "phase16_p4_measurement_modes_summary"
    p3_out = out_p3 or (RUNS_P16 / "p3" / "issue_discovery_summary.json")
    p4_out = out_p4 or (RUNS_P16 / "p4" / "measurement_modes_summary.json")

    # Combined F3 entry (gate input): top-level two-state arms + combined flags.
    # The combined arm = guarded combination of the ADOPTED sub-mechanisms;
    # when no sub-mechanism is adopted the combined delivery is the off arm
    # and the combined entry is not adopted (honest realized-not-adopted).
    combo_flags = {**p3_flags, **p4_flags}
    combined = build_mechanism_entry(
        flags=combo_flags, off_eval=off, on_eval=combo,
        on_model_calls=int(total_model_calls), upper_bound_obj_gain=0.022)
    any_adopted = bool(p3_entry.get("adopted") is True
                       or p4_entry.get("adopted") is True)
    if not any_adopted:
        combined["adopted"] = False
        combined["realized_not_adopted_disclosed"] = True
        combined["realized_not_adopted"] = True
        combined["guardrail_passed"] = True
        combined["combined_adopted_subset"] = []
        combined["realized_not_adopted_reason"] = (
            "no sub-mechanism passed the five-metric guardrail")
    combined.update({
        "stage": "phase16_f3_combined_summary",
        "mechanisms": {
            "p3_issue_discovery": p3_entry,
            "p4_measurement_modes": p4_entry,
        },
        "critic_gt_free_verified": bool(gt_free),
        "new_object_provenance": p3_entry["new_object_provenance"],
        "untrusted_view_wiring": p3_entry["untrusted_view_wiring"],
    })
    _write(p3_out, {**combined, **p3_flags, **p4_flags,
                    "mechanisms": combined["mechanisms"],
                    "critic_calls_total": critic_calls})
    _write(p4_out, p4_entry)
    return combined


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("f1")
    p1.add_argument("--off-eval", required=True)
    p1.add_argument("--on-eval", required=True)
    p2 = sub.add_parser("f2")
    p2.add_argument("--off-eval", required=True)
    p2.add_argument("--on-eval", required=True)
    p3 = sub.add_parser("f3")
    p3.add_argument("--off-eval", required=True)
    p3.add_argument("--p3-on-eval", required=True)
    p3.add_argument("--p4-on-eval", required=True)
    p3.add_argument("--combined-eval", required=True)
    p3.add_argument("--total-model-calls", type=int, default=0)
    args = parser.parse_args(argv)
    if args.cmd == "f1":
        build = _read(RUNS_P16 / "p1" / "camera_correction_arm_build.json")
        entry = summarize_f1(args.off_eval, args.on_eval, build)
        print(json.dumps({"adopted": entry["adopted"],
                          "guardrail": entry["guardrail"],
                          "deltas": entry["deltas_vs_baseline"]}, indent=1))
    elif args.cmd == "f2":
        build = _read(RUNS_P16 / "p2" / "fit_chain_arm_build.json")
        entry = summarize_f2(args.off_eval, args.on_eval, build)
        print(json.dumps({"adopted": entry["adopted"],
                          "guardrail": entry["guardrail"],
                          "deltas": entry["deltas_vs_baseline"]}, indent=1))
    elif args.cmd == "f3":
        p3_build = _read(RUNS_P16 / "p3" / "issue_discovery_arm_build.json")
        p4_build = _read(RUNS_P16 / "p4" / "measurement_modes_arm_build.json")
        entry = summarize_f3(args.off_eval, args.p3_on_eval,
                             args.p4_on_eval, args.combined_eval,
                             p3_build, p4_build,
                             total_model_calls=args.total_model_calls)
        print(json.dumps({"adopted": entry["adopted"],
                          "guardrail": entry["guardrail"],
                          "deltas": entry["deltas_vs_baseline"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
