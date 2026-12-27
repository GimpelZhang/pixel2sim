#!/usr/bin/env python3
"""Phase 18 P3 arm: program fitted to reconstructed geometry (P1+P2+P3).

Copies the P2 arm (materialized), fits each reconstructed object's program
parameters to the geometry (``p2s.dsl.program_from_geometry``), materializes
via the frozen Blender-native chain (parity + anti-inflation guards), then
re-integrates the scene and re-injects the appearance layer.  Evaluates the
incremental two-state (off=P1+P2, on=P1+P2+P3) and writes the F3 summary.

    tools/run.sh python tools/phase18/program_arm.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P17 = DATA_ROOT / "runs_p17"
RUNS_P18 = DATA_ROOT / "runs_p18"
OFF_ARM = RUNS_P17 / "p0" / "off_arm_repaired"
P2_ARM = RUNS_P18 / "p2" / "arms" / "p2_facts_from_geometry"
P3_ARM = RUNS_P18 / "p3" / "arms" / "p3_program_from_geometry"
MECH = "p1_geometry"
CENSUS = RUNS_P18 / "p0" / "depth_consistency_census.json"
SCENES_ALL = [
    "robocasa_layout02_style01", "robocasa_layout03_style01",
    "robocasa_layout04_style03", "robocasa_layout05_style05",
    "robocasa_layout06_style01", "robocasa_layout07_style07",
    "robocasa_layout08_style01", "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-objects-per-scene", type=int, default=None)
    args = parser.parse_args(argv)
    from tools.phase17.symlink_guard import (assert_no_symlinks, materialize_tree,
                                             tree_digest)
    from tools.phase17.identity_arm import scan_gt_free
    from p2s.dsl.program_from_geometry import (fit_program_to_geometry,
                                               materialize_and_audit)
    from p2s.scene.assembly import integrate
    from tools.phase16.arm_scene import reapply_appearance

    feasible = set((_read(CENSUS).get("summary") or {})
                   .get("feasible_scenes") or [])
    build: dict[str, Any] = {
        "stage": "phase18_p3_program_from_geometry_arm_build",
        "generated_at": _now(), "src_root": str(P2_ARM),
        "dst_root": str(P3_ARM), "scenes": {}, "model_calls": 0,
    }
    for scene in SCENES_ALL:
        print(f"[p3-build] {scene}: start", flush=True)
        src_scene = P2_ARM / scene
        if not src_scene.exists():
            continue
        src_before = tree_digest(src_scene)
        dst_scene = P3_ARM / scene
        materialize_tree(src_scene, dst_scene)
        assert_no_symlinks(dst_scene, label=f"p3 arm {scene}")
        ledger: dict[str, Any] = {}
        if scene in feasible:
            plan = _read(dst_scene / "scene" / "plan.json")
            oids = [str(e.get("object_id"))
                    for e in plan.get("objects") or []]
            if args.max_objects_per_scene:
                oids = oids[:int(args.max_objects_per_scene)]
            for oid in oids:
                obj_dir = dst_scene / "objects" / oid
                rec = _read(obj_dir / "reconstruction.json")
                if not rec.get("ok"):
                    ledger[oid] = {"applied": False,
                                   "reason": "no_reconstruction"}
                    continue
                fit_res = fit_program_to_geometry(obj_dir)
                if not fit_res.get("ok"):
                    ledger[oid] = {"applied": False,
                                   "reason": fit_res.get("reason")}
                    continue
                mat = materialize_and_audit(obj_dir)
                ledger[oid] = {
                    "applied": bool(mat.get("ok")),
                    "fit": {k: fit_res.get(k) for k in (
                        "loss_before", "loss_after", "fit_evals")},
                    "parity": mat.get("parity"),
                    "anti_inflation": mat.get("anti_inflation"),
                    "program_sha256_unchanged":
                        mat.get("program_sha256_unchanged"),
                }
                print(f"[p3-build] {oid}: fit {fit_res.get('loss_before'):.4f}"
                      f"->{fit_res.get('loss_after'):.4f} "
                      f"mat={mat.get('ok')} "
                      f"parity={mat.get('parity', {}).get('passed')} "
                      f"anti={mat.get('anti_inflation', {}).get('passed')}",
                      flush=True)
            integrate(dst_scene)
            reapply = reapply_appearance(dst_scene, scene)
            produced = [dst_scene / "scene" / "scene.xml"]
            produced += [dst_scene / "objects" / oid / "fit.json"
                         for oid in oids]
            produced += [dst_scene / "objects" / oid / "blender_native.json"
                         for oid in oids]
            scan = scan_gt_free(produced)
        else:
            reapply = {"skipped": "infeasible_layer_fallback_original"}
            scan = {"scanned_files": 0, "hits": [], "verified": True}
        assert_no_symlinks(dst_scene, label=f"p3 arm {scene} post")
        src_unchanged = bool(tree_digest(src_scene) == src_before)
        build["scenes"][scene] = {
            "layer": ("feasible" if scene in feasible else
                      "infeasible_fallback"),
            "n_applied": sum(1 for v in ledger.values() if v.get("applied")),
            "n_tried": sum(1 for v in ledger.values()
                           if "parity" in v),
            "objects": ledger,
            "reapply_appearance": reapply,
            "gt_free_scan": scan,
            "source_unchanged": src_unchanged,
        }
    assert_no_symlinks(P3_ARM, label="p3 arm root")
    all_src = all(v["source_unchanged"] for v in build["scenes"].values())
    all_scan = all(v["gt_free_scan"]["verified"]
                   for v in build["scenes"].values())
    build["arm_build_symlink_guard"] = {
        "all_arm_trees_symlink_free": True,
        "all_sources_unchanged": bool(all_src),
        "passed": bool(all_src)}
    build["gt_free_verified"] = bool(all_scan)
    _write(RUNS_P18 / "p3" / "program_from_geometry_arm_build.json", build)

    # evaluation (off = P2 on metrics, on = P3 eval)
    import tools.phase17.mechanism_eval as me
    me.RUNS_P17 = RUNS_P18
    ev = me.eval_arm_root(P3_ARM, "p18_p1_p2_p3", mechanism=MECH,
                          measure_dinov3=True,
                          out_path=RUNS_P18 / "p3" / "eval_p1_p2_p3.json",
                          dinov3_out_root=RUNS_P18 / "p3" / "dinov3_out")
    on_metrics = dict(ev.get("metrics") or {})
    off_metrics = dict(_read(RUNS_P18 / "p2" / "eval_p1_p2.json")
                       .get("metrics") or {})
    from tools.phase17.mechanism_eval import (
        ABSOLUTE_FLOOR_DINOV3, TWO_STATE_BASELINE, deltas_vs_baseline,
        five_metric_guardrail)
    guard = five_metric_guardrail(on_metrics, TWO_STATE_BASELINE)
    deltas = deltas_vs_baseline(on_metrics, TWO_STATE_BASELINE)
    deltas_vs_p2 = {
        k: (float(on_metrics[k]) - float(off_metrics[k])
            if on_metrics.get(k) is not None
            and off_metrics.get(k) is not None else None)
        for k in ("obj_at_25_full", "pair_at_10cm_full", "ocd_cm_full",
                  "measurement_residual_share",
                  "closed_coverage_fixed_denominator_percent",
                  "delivered_arm_dinov3")}
    floor_ok = bool(on_metrics.get("delivered_arm_dinov3") is not None
                    and float(on_metrics["delivered_arm_dinov3"])
                    >= ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    adopted = bool(guard["passed"] and floor_ok)
    obj_delta = deltas.get("obj_at_25_full")
    net_positive = bool(obj_delta is not None and float(obj_delta) > 1e-9)
    if adopted:
        inclusion = ("included_positive_net_increment" if net_positive
                     else "neutral_not_adopted")
    else:
        inclusion = "not_adopted_guardrail_rollback"
    # parity / anti-inflation aggregates
    tried = []
    for info in build["scenes"].values():
        for oid, rec in (info.get("objects") or {}).items():
            if "parity" in rec:
                tried.append((oid, rec))
    parity_ok = sum(1 for _, r in tried
                    if (r.get("parity") or {}).get("passed"))
    anti_ok = sum(1 for _, r in tried
                  if (r.get("anti_inflation") or {}).get("passed"))
    both_ok = sum(1 for _, r in tried
                  if (r.get("parity") or {}).get("passed")
                  and (r.get("anti_inflation") or {}).get("passed"))
    parity_rate = (parity_ok / len(tried)) if tried else 0.0
    summary = {
        "stage": "phase18_p3_program_from_geometry_summary",
        "generated_at": _now(),
        "implementation_flags": {
            "program_fit_to_geometry": bool(tried),
            "blender_parity": True,
            "anti_inflation_four_assertions": True,
        },
        "n_objects_fitted": len(tried),
        "parity": {
            "passed": bool(tried and parity_rate >= 0.60),
            "pass_rate": parity_rate,
            "n_pass": parity_ok,
            "n_tried": len(tried),
            "bbox_delta_m_max": 0.005,
            "silhouette_iou_min": 0.97,
        },
        "anti_inflation_audit": {
            "passed": bool(tried and anti_ok == len(tried)),
            "n_pass": anti_ok,
            "n_tried": len(tried),
            "n_both_parity_and_anti_pass": both_ok,
            "assertions": {
                "visible_surface_reprojection_iou_min": 0.90,
                "area_growth_max": 1.5,
                "hidden_inner_shell_duplicate_self_intersection": 0,
                "completion_fraction_max": 0.35,
            },
            "details": {oid: {"parity": r.get("parity"),
                              "anti_inflation": r.get("anti_inflation")}
                        for oid, r in tried},
        },
        "two_state": {
            "arms": ["off", "on"],
            "incremental": {"off": "P1+P2_on", "on": "P1+P2+P3"},
            "off": {"metrics": off_metrics, "arm_root": str(P2_ARM)},
            "on": {"metrics": on_metrics, "arm_root": str(P3_ARM),
                   "eval": str(RUNS_P18 / "p3" / "eval_p1_p2_p3.json")},
        },
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "floor_passed_on_arm": floor_ok,
        "deltas_vs_baseline": deltas,
        "deltas_vs_off_p2": deltas_vs_p2,
        "adopted": adopted,
        "delivery_arm_inclusion": inclusion,
        "gt_free_verified": bool(all_scan),
        "arm_build_symlink_guard": build["arm_build_symlink_guard"],
        "model_calls": 0,
    }
    _write(RUNS_P18 / "p3" / "program_from_geometry_summary.json", summary)
    print(json.dumps({
        "n_tried": len(tried), "parity_rate": parity_rate,
        "anti_passed_all": summary["anti_inflation_audit"]["passed"],
        "guardrail_failed": guard["failed_metrics"],
        "deltas": deltas, "deltas_vs_p2": deltas_vs_p2,
        "adopted": adopted}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
