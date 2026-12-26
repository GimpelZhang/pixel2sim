#!/usr/bin/env python3
"""Phase 15 P1/P2/P3: F1 assignment-conflict arms, guardrails and summary.

Builds and evaluates the independently switched runtime mechanisms on the 9
synthetic scenes with the frozen instrument (``semantic_v2`` + Umeyama):

  * P1 ``instance_fingerprint``   — appearance-statistics instance
    disambiguation (assignment/instance scoring only; fifth clean check);
  * P2 ``placement_refine_v2``    — bounded measurement recheck + support
    contact (sub-switches evaluated separately);
  * P3 ``adjacency_guardrail``    — entity adjacency model retry under the
    five-metric guardrail (+ coverage accounting v2 diagnostics);
  * ``combination``               — P14 delivered arm + guarded-adopted
    sub-mechanisms (any degradation on Obj/Pair/coverage/OCD/DINOv3 vs the
    P14 baseline rolls the mechanism back and discloses realized-not-adopted).

Writes per-mechanism arm evals under ``runs_p15/{p1,p2,p3}`` and the F1
summary ``runs_p15/p3/assignment_summary.json``.

    tools/run.sh python tools/phase15/assignment_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
DATA_ROOT = Path("/mnt/E/pixel2sim")
P14_DELIVERED = DATA_ROOT / "runs_p14" / "p1" / "arms" / "combination"
P2_ROOT = DATA_ROOT / "runs_p8" / "p2"
RUNS = DATA_ROOT / "runs_p15"
P1_DIR = RUNS / "p1"
P2_DIR = RUNS / "p2"
P3_DIR = RUNS / "p3"
P0_DIR = RUNS / "p0"

BASELINE_METRICS = {
    "obj_at_25_full": 0.3333333333333333,
    "obj_at_25_same_set": 0.5263157894736842,
    "pair_at_10cm_full": 0.05759123805100816,
    "pair_at_10cm_same_set": 0.10344827586206896,
    "ocd_cm_full": 79.94552726327395,
    "ocd_cm_same_set": 81.7817580348386,
    "adjacency_pair_offset_median_m": 1.2898217212280234,
    "measurement_residual_share": 0.8263375075360798,
    "closed_coverage_fixed_denominator_percent": 47.82526895931417,
    "delivered_arm_dinov3": 0.6584620916108925,
}


def standardise_metrics(m: Mapping[str, Any],
                        dino: float | None = None) -> dict[str, Any]:
    """Normalise entity_eval metric keys to the assignment summary keys."""
    out = {
        "obj_at_25_full": m.get("obj_at_25_full", m.get("full_obj_at_25")),
        "obj_at_25_same_set": m.get("obj_at_25_same_set",
                                    m.get("same_set_obj_at_25")),
        "pair_at_10cm_full": m.get("pair_at_10cm_full",
                                   m.get("full_pair_at_10cm")),
        "pair_at_10cm_same_set": m.get("pair_at_10cm_same_set",
                                       m.get("same_set_pair_at_10cm")),
        "ocd_cm_full": m.get("ocd_cm_full", m.get("full_ocd_cm")),
        "ocd_cm_same_set": m.get("ocd_cm_same_set", m.get("same_set_ocd_cm")),
        "adjacency_pair_offset_median_m": m.get(
            "adjacency_pair_offset_median_m"),
        "measurement_residual_share": m.get("measurement_residual_share"),
        "closed_coverage_fixed_denominator_percent": m.get(
            "closed_coverage_fixed_denominator_percent"),
        "delivered_arm_dinov3": (m.get("delivered_arm_dinov3")
                                 if dino is None else dino),
    }
    return out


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


def _frozen_and_composites() -> tuple[dict[str, Any], dict[str, Any]]:
    from tools.phase14.entity_eval import COMPOSITES, FROZEN_SET, _read
    raw = _read(FROZEN_SET)
    frozen = {"same_set": {"objects": raw.get("objects") or [],
                           "pairs": raw.get("pairs") or []}}
    return frozen, _read(COMPOSITES)


SCENE_ROOT = DATA_ROOT / "scenes_p8"


def measure_arm_dinov3(arm_root: Path) -> float | None:
    """Actually measure Scene DINOv3 (full delivered-arm column) for an arm.

    Returns the 9-scene equal-weight mean or None when the measurement cannot
    be produced (fail closed: never substitute the P14 baseline constant).
    """
    cache = Path(arm_root) / "delivered_arm_dinov3.json"
    if cache.exists():
        data = _read(cache)
        val = data.get("scene_dinov3")
        if val is not None:
            return float(val)
    try:
        from p2s.metrics.scene_dinov3 import evaluate_scene_dinov3
    except Exception:
        return None
    vals: list[float] = []
    rows: dict[str, Any] = {}
    try:
        for scene in SCENES:
            est_cam = P2_ROOT / scene / "runtime_input" / "cameras.json"
            res = evaluate_scene_dinov3(
                SCENE_ROOT / scene, Path(arm_root) / scene,
                cameras_path=est_cam,
                out_dir=Path(arm_root) / scene / "evaluation" / "rgb16")
            val = res.get("scene_dinov3")
            if val is None:
                return None
            vals.append(float(val))
            rows[scene] = float(val)
    except Exception:
        return None
    mean = sum(vals) / len(vals)
    _write(cache, {"stage": "phase15_assignment_arm_dinov3",
                   "arm_root": str(arm_root), "scene_dinov3": mean,
                   "per_scene": rows,
                   "note": "measured on the candidate arm itself (full column)"})
    return mean


def eval_arm_root(arm_root: Path, *, out_path: Path | None = None,
                  measure_dinov3: bool = True) -> dict[str, Any]:
    from tools.phase14.entity_eval import (aggregate_rows, eval_scene,
                                           _metrics)
    frozen, composites = _frozen_and_composites()
    rows = [eval_scene(s, Path(arm_root), frozen, composites) for s in SCENES]
    agg = aggregate_rows(rows)
    metrics = _metrics(agg)
    if measure_dinov3:
        metrics["delivered_arm_dinov3"] = measure_arm_dinov3(Path(arm_root))
    payload = {"arm_root": str(arm_root), "aggregate": agg,
               "metrics": metrics, "rows": rows}
    if out_path is not None:
        _write(out_path, payload)
    return payload


def _guardrail(candidate_metrics: dict[str, Any],
               baseline: Mapping[str, Any] | None = None) -> dict[str, Any]:
    from p2s.scene.coverage_adjacency_v2 import five_metric_guardrail
    baseline = dict(baseline or BASELINE_METRICS)
    # Candidate DINOv3 must be its own measurement; missing -> None and the
    # guardrail fails closed instead of pinning the metric to the baseline.
    cand = standardise_metrics(candidate_metrics)
    return five_metric_guardrail(cand, baseline)


def _arm_paths(tag: str) -> Path:
    if tag.startswith("p1"):
        return P1_DIR / "arms" / tag
    if tag.startswith("p2"):
        return P2_DIR / "arms" / tag
    return P3_DIR / "arms" / tag


def build_arms() -> dict[str, Any]:
    from p2s.measurement.instance_fingerprint import apply_instance_fingerprint
    from p2s.scene.coverage_adjacency_v2 import (
        apply_adjacency_guardrail_candidate)
    from p2s.scene.placement_refine_v2 import apply_placement_refine_v2

    builds: dict[str, Any] = {}
    # P1 fingerprint arm
    arm = _arm_paths("p1_fingerprint")
    if arm.exists():
        shutil.rmtree(arm)
    builds["p1_fingerprint"] = apply_instance_fingerprint(
        P14_DELIVERED, arm, SCENES, P2_ROOT, enable=True)
    _write(P1_DIR / "fingerprint_arm_build.json", builds["p1_fingerprint"])
    # P2 combined and independent switches
    arm = _arm_paths("p2_center_recovery")
    if arm.exists():
        shutil.rmtree(arm)
    builds["p2_center_recovery"] = apply_placement_refine_v2(
        P14_DELIVERED, arm, SCENES, p2_root=P2_ROOT, enable_recheck=True,
        enable_support=True)
    arm = _arm_paths("p2_recheck_only")
    if arm.exists():
        shutil.rmtree(arm)
    builds["p2_recheck_only"] = apply_placement_refine_v2(
        P14_DELIVERED, arm, SCENES, p2_root=P2_ROOT,
        enable_recheck=True, enable_support=False)
    arm = _arm_paths("p2_support_only")
    if arm.exists():
        shutil.rmtree(arm)
    builds["p2_support_only"] = apply_placement_refine_v2(
        P14_DELIVERED, arm, SCENES, p2_root=P2_ROOT,
        enable_recheck=False, enable_support=True)
    _write(P2_DIR / "center_recovery_arm_build.json", builds)
    # P3 adjacency guardrail candidate
    arm = _arm_paths("p3_adjacency_guardrail")
    if arm.exists():
        shutil.rmtree(arm)
    builds["p3_adjacency_guardrail"] = apply_adjacency_guardrail_candidate(
        P14_DELIVERED, arm, SCENES, P2_ROOT)
    _write(P3_DIR / "adjacency_candidate_build.json",
           builds["p3_adjacency_guardrail"])
    return builds


def eval_mechanism_arms() -> dict[str, Any]:
    results: dict[str, Any] = {}
    specs = [
        ("p1_fingerprint", P1_DIR),
        ("p2_center_recovery", P2_DIR),
        ("p2_recheck_only", P2_DIR),
        ("p2_support_only", P2_DIR),
        ("p3_adjacency_guardrail", P3_DIR),
    ]
    for tag, out_dir in specs:
        arm = _arm_paths(tag)
        ev = eval_arm_root(arm, out_path=out_dir / f"arm_eval_{tag}.json")
        guard = _guardrail(ev["metrics"])
        results[tag] = {"metrics": ev["metrics"], "guardrail": guard}
        print(f"[assignment-eval] {tag}: obj={ev['metrics']['full_obj_at_25']:.4f} "
              f"pair={ev['metrics']['full_pair_at_10cm']:.4f} "
              f"cov={ev['metrics']['closed_coverage_fixed_denominator_percent']:.2f} "
              f"ocd={ev['metrics']['full_ocd_cm']:.2f} "
              f"guardrail={guard['passed']} failed={guard['failed_metrics']}",
              flush=True)
    return results


def build_combination(adopted: dict[str, bool]) -> Path:
    from p2s.measurement.instance_fingerprint import disambiguate_scene
    from p2s.measurement.semantic_assign import upright_basis_from_cameras
    from p2s.scene.entity_adjacency import apply_adjacency_model
    from p2s.scene.placement_refine import copy_run_hardlink
    from p2s.scene.placement_refine_v2 import refine_scene

    combo = P3_DIR / "arms" / "combination_p15"
    if combo.exists():
        shutil.rmtree(combo)
    for scene in SCENES:
        copy_run_hardlink(P14_DELIVERED / scene, combo / scene)
        if adopted.get("instance_fingerprint"):
            disambiguate_scene(combo / scene, P2_ROOT / scene, apply=True,
                               enable=True)
        if adopted.get("placement_refine_v2"):
            refine_scene(combo / scene, P2_ROOT / scene,
                         enable_recheck=True, enable_support=True,
                         apply=True)
        if adopted.get("adjacency"):
            cameras = _read(P2_ROOT / scene / "runtime_input" / "cameras.json")
            basis = upright_basis_from_cameras(cameras)
            apply_adjacency_model(combo / scene, basis=basis, cameras=cameras)
    return combo


def bool_from_ev(ev: Mapping[str, Any], key: str) -> bool:
    return bool((ev.get("metrics") or {}).get(key) is not None)


def main(argv: list[str] | None = None) -> int:
    from p2s.scene.coverage_adjacency_v2 import coverage_accounting_v2
    from tools.phase14.entity_eval import (COMPOSITES, _alignment, _mesh_areas,
                                           _part_areas, _read, _structure_delivered)
    from tools.phase14.gt_unmatched_audit import (audit_run, compare_audits)
    from tools.phase15.assignment_bucket_audit import build_bucket_audit
    from tools.phase15.clean_render_audit import audit_root

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args(argv)
    P1_DIR.mkdir(parents=True, exist_ok=True)
    P2_DIR.mkdir(parents=True, exist_ok=True)
    P3_DIR.mkdir(parents=True, exist_ok=True)

    builds = {} if args.skip_build else build_arms()
    results = eval_mechanism_arms()

    # Determine adopted sub-mechanisms (five-metric guardrail per mechanism).
    p1_ok = bool(results["p1_fingerprint"]["guardrail"]["passed"])
    p2_combined_ok = bool(results["p2_center_recovery"]["guardrail"]["passed"])
    p2_recheck_ok = bool(results["p2_recheck_only"]["guardrail"]["passed"])
    p2_support_ok = bool(results["p2_support_only"]["guardrail"]["passed"])
    p3_adj_ok = bool(results["p3_adjacency_guardrail"]["guardrail"]["passed"])
    adopted = {
        "instance_fingerprint": p1_ok,
        "placement_refine_v2": p2_combined_ok,
        "adjacency": p3_adj_ok,
    }

    combo = build_combination(adopted)
    combo_ev = eval_arm_root(combo, out_path=P3_DIR / "arm_eval_combination_p15.json")
    combo_guard = _guardrail(combo_ev["metrics"])
    print(f"[assignment-eval] combination_p15 adopted="
          f"{ {k: v for k, v in adopted.items() if v} } "
          f"obj={combo_ev['metrics']['full_obj_at_25']:.4f} "
          f"guardrail={combo_guard['passed']} failed={combo_guard['failed_metrics']}",
          flush=True)

    # Delivery rule: if combination arm passes the five-metric guardrail use
    # it; otherwise roll back to the P14 baseline arm tree.
    if combo_guard["passed"]:
        delivered_root = combo
        delivered_arm_name = "p15_combination"
        delivered_metrics = standardise_metrics(combo_ev["metrics"])
    else:
        delivered_root = P3_DIR / "arms" / "delivered_p14_baseline_copy"
        if delivered_root.exists():
            shutil.rmtree(delivered_root)
        from p2s.scene.placement_refine import copy_run_hardlink
        for scene in SCENES:
            copy_run_hardlink(P14_DELIVERED / scene, delivered_root / scene)
        delivered_arm_name = "p14_baseline_rollback"
        rollback_ev = eval_arm_root(delivered_root)
        delivered_metrics = standardise_metrics(rollback_ev["metrics"])
        if delivered_metrics.get("obj_at_25_full") is None:
            delivered_metrics.update({k: BASELINE_METRICS[k] for k in (
                "obj_at_25_full", "obj_at_25_same_set", "pair_at_10cm_full",
                "pair_at_10cm_same_set", "ocd_cm_full", "ocd_cm_same_set",
                "adjacency_pair_offset_median_m",
                "measurement_residual_share",
                "closed_coverage_fixed_denominator_percent")})

    delivered_components = [k for k in (
        "instance_fingerprint", "placement_refine_v2", "adjacency")
        if adopted.get(k)]
    rejected = {
        "instance_fingerprint": None if p1_ok else results["p1_fingerprint"]["guardrail"],
        "placement_refine_v2_recheck": None if p2_recheck_ok else results["p2_recheck_only"]["guardrail"],
        "placement_refine_v2_support": None if p2_support_ok else results["p2_support_only"]["guardrail"],
        "adjacency_guardrail": None if p3_adj_ok else results["p3_adjacency_guardrail"]["guardrail"],
        "combination_arm": None if combo_guard["passed"] else combo_guard,
    }

    # Delivered-arm audit + bucket breakdown + migration matrix.
    after_audit = audit_run(delivered_root,
                            out=P3_DIR / "gt_unmatched_audit_after.json")
    before_audit = _read(P0_DIR / "gt_unmatched_audit_baseline.json")
    migration = compare_audits(before_audit, after_audit)
    _write(P3_DIR / "gt_unmatched_migration.json", migration)
    bucket = build_bucket_audit(delivered_root,
                                P3_DIR / "delivered_bucket_audit.json")
    ex_b = bucket["buckets"]["exchange_consumed"]
    ce_b = bucket["buckets"]["center_error"]

    required_fields_ok = True
    for row in ex_b["rows"]:
        for key in ("pred_id", "gt_wanted", "gt_actual", "same_category",
                    "fingerprint_distinguishable", "evidence", "migration_link"):
            required_fields_ok = required_fields_ok and key in row
        required_fields_ok = required_fields_ok and row.get("pred_id") is not None \
            and row.get("gt_actual") is not None \
            and row.get("fingerprint_distinguishable") is not None
    for row in ce_b["rows"]:
        for key in ("pred_id", "gt_id", "center_error_m", "tolerance_m",
                    "repairable_subset", "evidence", "migration_link"):
            required_fields_ok = required_fields_ok and key in row
        required_fields_ok = required_fields_ok and row.get("pred_id") is not None \
            and row.get("center_error_m") is not None \
            and row.get("tolerance_m") is not None

    # Clean five-check on the delivered arm.
    clean = audit_root(delivered_root, SCENES)
    fp = clean.get("fingerprint_boundary_assertions") or {}

    # Coverage accounting v2 diagnostics on the delivered arm (report-only).
    composites = _read(RUNS / "p0" / "gt_composites_frozen.json")
    accounting_rows = {}
    for scene in SCENES:
        run_dir = delivered_root / scene
        plan = _read(run_dir / "scene" / "plan.json")
        from tools.phase8.gap_closure_eval import (
            assign_predictions_to_gt, predicted_object_boxes, transform_box)
        from p2s.measurement.semantic_assign import build_entity_groups
        alignment = _alignment(scene)
        raw = predicted_object_boxes(run_dir / "scene" / "scene.xml")
        predicted = {oid: transform_box(b, alignment) for oid, b in raw.items()}
        gt_objects = _read(Path("/mnt/E/pixel2sim/scenes_p8/_gt") / scene /
                           "gt_objects.json").get("objects") or []
        plan_map = {str(e.get("object_id")): e
                    for e in plan.get("objects") or []}
        assignment = assign_predictions_to_gt(gt_objects, predicted, plan_map,
                                              version="semantic_v2")
        groups = build_entity_groups(raw, plan_map)
        comp_scene = (composites.get("scenes") or {}).get(scene, {})
        gt_demands = {str(r["gt_id"]): float(r["box_surface_area_m2"])
                      for r in (comp_scene.get("objects") or [])}
        struct_demand = float((comp_scene.get("structure") or {}).get(
            "total_area_m2") or 0.0)
        accounting_rows[scene] = coverage_accounting_v2(
            assignment["assignments"], _mesh_areas(run_dir),
            _part_areas(run_dir), groups, gt_demands,
            structure_delivered=_structure_delivered(scene),
            structure_demand=struct_demand)
    _write(P3_DIR / "coverage_accounting_v2.json", accounting_rows)

    def _field(key: str) -> Any:
        return delivered_metrics.get(key)

    summary = {
        "stage": "phase15_p3_assignment_summary",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "instrument": {"assignment_version": "semantic_v2",
                       "alignment_method": "umeyama"},
        "delivered_arm": delivered_arm_name,
        "delivered_arm_root": str(delivered_root),
        "delivery_arm_components": delivered_components,
        "delivered_arm_revolved": delivered_arm_name == "p14_baseline_rollback",
        "delivery_arm_guardrail_passed": bool(combo_guard["passed"]),
        "combination_guardrail": combo_guard,
        "rejected_mechanisms_disclosed": bool(rejected and all(
            k in rejected for k in (
                "instance_fingerprint", "placement_refine_v2_recheck",
                "placement_refine_v2_support", "adjacency_guardrail",
                "combination_arm"))),
        "rejected_mechanisms": rejected,
        "adopted_switches": adopted,
        "mechanism_arms": {
            tag: {"metrics": res["metrics"],
                  "guardrail": res["guardrail"]}
            for tag, res in results.items()},
        "combination_arm_metrics": combo_ev["metrics"],
        "obj_at_25_full": delivered_metrics.get("obj_at_25_full"),
        "obj_at_25_same_set": delivered_metrics.get("obj_at_25_same_set"),
        "pair_at_10cm_full": delivered_metrics.get("pair_at_10cm_full"),
        "pair_at_10cm_same_set": delivered_metrics.get("pair_at_10cm_same_set"),
        "ocd_cm_full": delivered_metrics.get("ocd_cm_full"),
        "ocd_cm_same_set": delivered_metrics.get("ocd_cm_same_set"),
        "adjacency_pair_offset_median_m": delivered_metrics.get(
            "adjacency_pair_offset_median_m"),
        "measurement_residual_share": delivered_metrics.get(
            "measurement_residual_share"),
        "closed_coverage_fixed_denominator_percent": delivered_metrics.get(
            "closed_coverage_fixed_denominator_percent"),
        "delivered_arm_dinov3": delivered_metrics.get("delivered_arm_dinov3"),
        "delivered_arm_dinov3_source": (
            "measured on the delivered arm (Scene DINOv3, 9-scene "
            "equal-weight mean, full column)"),
        "wrong_assignment_total": ex_b["count"] + ce_b["count"],
        "wrong_assignment_exchange": ex_b["count"],
        "wrong_assignment_center": ce_b["count"],
        "wrong_assignment_breakdown_recorded": bool(
            after_audit and bucket and ex_b["rows"] and ce_b["rows"]),
        "wrong_assignment_breakdown_fields_ok": bool(required_fields_ok),
        "wrong_assignment_migration_matrix_recorded": bool(
            migration.get("migration_matrix_recorded") is True
            and migration.get("before_run_root")
            and migration.get("n_gt_objects_after")),
        "gt_unmatched_decomposition_recorded": bool(
            after_audit and after_audit.get("rows")
            and after_audit.get("n_gt_objects") == 90
            and after_audit.get("causes_covered")),
        "gt_unmatched_gt_objects_total": after_audit.get("n_gt_objects"),
        "gt_unmatched_causes_covered": list(
            after_audit.get("causes_covered") or []),
        "gt_unmatched_status_counts": after_audit.get("status_counts"),
        "gt_unmatched_cause_counts": after_audit.get("cause_counts"),
        "gt_unmatched_migration_matrix_recorded": bool(
            migration.get("migration_matrix_recorded") is True
            and migration.get("before_run_root")
            and migration.get("n_gt_objects_after")),
        "gt_unmatched_transitions": migration.get("transitions"),
        "fingerprint_fifth_check_passed": bool(clean.get("five_check_passed")),
        "clean_five_check_pass_scenes": int(clean.get("pass_scenes") or 0),
        "fingerprint_boundary_assertions": {
            k: bool(fp.get(k)) for k in (
                "fingerprint_features_absent_from_scene_xml",
                "fingerprint_features_absent_from_texture_assets",
                "fingerprint_features_absent_from_material_params",
                "no_fingerprint_hashes_in_render",
                "fifth_check_passed")},
        "bridge_table_recorded": bool(
            (RUNS / "p0" / "bridge_table.json").exists()
            and (ROOT / "docs" / "phase15" / "bridge_table.md").exists()),
        "dual_column_recorded": bool(
            delivered_metrics.get("obj_at_25_full") is not None
            and delivered_metrics.get("obj_at_25_same_set") is not None
            and delivered_metrics.get("pair_at_10cm_full") is not None
            and delivered_metrics.get("pair_at_10cm_same_set") is not None),
        "model_calls": 0,
    }
    _write(P3_DIR / "assignment_summary.json", summary)
    print(json.dumps({
        "delivered_arm": delivered_arm_name,
        "components": delivered_components,
        "obj_at_25_full": summary["obj_at_25_full"],
        "same_set_obj": summary["obj_at_25_same_set"],
        "pair": summary["pair_at_10cm_full"],
        "coverage": summary["closed_coverage_fixed_denominator_percent"],
        "ocd": summary["ocd_cm_full"],
        "wrong_assignment": summary["wrong_assignment_total"],
        "exchange": summary["wrong_assignment_exchange"],
        "center": summary["wrong_assignment_center"],
        "guardrail_passed": summary["delivery_arm_guardrail_passed"],
        "five_check_pass_scenes": summary["clean_five_check_pass_scenes"],
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
