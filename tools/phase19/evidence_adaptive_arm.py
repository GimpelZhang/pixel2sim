#!/usr/bin/env python3
"""Phase 19 P2: evidence-adaptive chain arm build + two-state + summaries.

Off arm = P1 arm (``runs_p19/p1/arms/p1_prompt_regen``); ON arm materialises
the P2 arm and, for every object, dispatches after facts generation by the
runtime GT-free trust proxy:

  * trust(o) -> simple_box facts writer (5/95 percentile box; <32 points ->
    fallback original chain + untrusted); skipped submodules recorded
    (prior_calibration size inflation / scale_refit / box_refit secondary
    correction); OBB orientation retained; delivered pose shifted by the
    facts-centre delta (same delta-transplant convention as P1);
  * non-trust -> P1 original chain unchanged.

Misjudgment rates (evaluation-side): good = GT visible rate V >= 0.4 AND
runtime simple-box centre error (aligned) <= Obj@25 tol; bad otherwise;
fp_rate = |bad judged trust| / |bad|, fn_rate = |good judged untrust| / |good|;
each > 20% -> P2 rollback.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    OFF_ARM, P2_ROOT, RUNS_P19, SCENES, now, read_json, write_json,
)
from tools.phase19.prompt_regen_arm import (  # noqa: E402
    GT_FREE_MARKERS, P1_ARM, _scan_gt_free,
)

P2_OUT = RUNS_P19 / "p2"
P2_ARM = P2_OUT / "arms" / "p2_evidence_adaptive"
MISJUDGMENT_MAX = 0.20


def build_scene(scene: str) -> dict[str, Any]:
    from tools.phase17.symlink_guard import (assert_no_symlinks,
                                             materialize_tree, tree_digest)
    from p2s.measurement.evidence_adaptive import (dispatch_adaptive_facts,
                                                   trust_for_object)
    from p2s.perception.prompt_regen import resolve_masks
    from tools.phase16.arm_scene import update_scene_object_poses

    t0 = time.monotonic()
    src_scene = P1_ARM / scene
    src_before = tree_digest(src_scene)
    arm_scene = P2_ARM / scene
    materialize_tree(src_scene, arm_scene)
    assert_no_symlinks(arm_scene, label=f"p2 evidence adaptive arm {scene}")
    plan = read_json(arm_scene / "scene" / "plan.json")
    pmap = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    ledger: dict[str, Any] = {}
    n_used = n_changed = n_untrusted = n_switch_off = n_lt32 = 0
    for oid in sorted(pmap):
        entry = pmap[oid]
        obj_dir = arm_scene / "objects" / oid
        facts_path = obj_dir / "facts.json"
        facts = read_json(facts_path)
        res = resolve_masks(obj_dir, force_source="regen")
        dec = dispatch_adaptive_facts(facts, obj_dir, entry,
                                      masks=res["masks"], force_switch=True)
        trust = dec.get("trust") or trust_for_object(obj_dir,
                                                     masks=res["masks"])
        e: dict[str, Any] = {
            "trust": trust,
            "decision_reason": dec.get("reason"),
            "used": bool(dec.get("used")),
            "mask_source": res["mask_source"].get("counts"),
        }
        if dec.get("used"):
            new_facts = dec["new_facts"]
            delta = np.asarray(dec.get("delta") or [0.0, 0.0, 0.0],
                               dtype=float)
            delta_norm = float(np.linalg.norm(delta))
            if delta_norm > 1e-9:
                fit_path = obj_dir / "fit.json"
                fit = read_json(fit_path)
                pose = dict(fit.get("pose") or {})
                xyz = np.asarray(pose.get("xyz", [0.0, 0.0, 0.0]),
                                 dtype=float) + delta
                pose["xyz"] = xyz.tolist()
                fit["pose"] = pose
                fit.setdefault("placement_refine", {})[
                    "phase19_p2_evidence_adaptive"] = {
                        "delta": delta.tolist(), "delta_m": delta_norm,
                        "old_center": dec.get("old_center"),
                        "new_center": dec.get("new_center")}
                write_json(fit_path, fit)
            new_facts.setdefault("provenance", {})[
                "phase19_p2_evidence_adaptive"] = {
                    "trust": trust,
                    "old_center": dec.get("old_center"),
                    "new_center": dec.get("new_center"),
                    "delta": delta.tolist(), "delta_m": delta_norm,
                    "skipped_submodules": dec.get("skipped_submodules"),
                    "retained": dec.get("retained")}
            write_json(facts_path, new_facts)
            n_used += 1
            if delta_norm > 1e-9:
                n_changed += 1
            e.update({"delta_m": delta_norm,
                      "old_center": dec.get("old_center"),
                      "new_center": dec.get("new_center"),
                      "action": "simple_box_facts_written"})
        elif dec.get("reason") == "points_lt_32_fallback_untrusted":
            facts = dict(facts)
            conf = dict(facts.get("confidence") or {})
            conf["untrusted"] = True
            conf["phase19_p2_fallback_untrusted"] = True
            facts["confidence"] = conf
            facts.setdefault("provenance", {})[
                "phase19_p2_evidence_adaptive"] = {
                    "action": "points_lt_32_fallback_untrusted",
                    "trust": trust,
                    "simple_box": dec.get("simple_box")}
            write_json(facts_path, facts)
            n_untrusted += 1
            n_lt32 += 1
            e.update({"action": "fallback_original_untrusted"})
        elif dec.get("reason") == "switch_off":
            n_switch_off += 1
            e.update({"action": "switch_off"})
        else:
            # non-trust -> original chain unchanged (P1 facts)
            e.update({"action": "non_trust_original_chain"})
        ledger[oid] = e
    pose_update = update_scene_object_poses(arm_scene)
    assert_no_symlinks(arm_scene, label=f"p2 evidence adaptive arm {scene} post")
    produced = [arm_scene / "scene" / "scene.xml"]
    produced += [arm_scene / "objects" / oid / "facts.json"
                 for oid in sorted(pmap)]
    gt_scan = _scan_gt_free(produced)
    src_unchanged = bool(tree_digest(src_scene) == src_before)
    summary = {
        "stage": "phase19_p2_evidence_adaptive_arm_build",
        "scene_id": scene,
        "generated_at": now(),
        "src_root": str(P1_ARM), "arm_root": str(P2_ARM),
        "n_objects": len(pmap),
        "n_simple_box_used": n_used,
        "n_changed_pose": n_changed,
        "n_untrusted_fallback_lt32": n_untrusted,
        "n_switch_off": n_switch_off,
        "pose_update": pose_update,
        "gt_free_scan": gt_scan,
        "arm_symlink_free": True,
        "source_unchanged": src_unchanged,
        "wall_seconds": round(time.monotonic() - t0, 2),
        "ledger": ledger,
    }
    write_json(P2_OUT / "arm_build" / f"{scene}.json", summary)
    print(f"[p2-build] {scene}: used={n_used} changed={n_changed} "
          f"lt32={n_lt32} gt_free={gt_scan['verified']} "
          f"src_unchanged={src_unchanged}", flush=True)
    return summary


def build_all(scenes: list[str] | None = None) -> dict[str, Any]:
    scenes = list(scenes or SCENES)
    docs = {s: build_scene(s) for s in scenes}
    agg = {
        "stage": "phase19_p2_evidence_adaptive_arm_build_index",
        "generated_at": now(),
        "scenes": scenes,
        "n_objects": sum(d["n_objects"] for d in docs.values()),
        "n_simple_box_used": sum(d["n_simple_box_used"] for d in docs.values()),
        "n_changed_pose": sum(d["n_changed_pose"] for d in docs.values()),
        "n_untrusted_fallback_lt32": sum(
            d["n_untrusted_fallback_lt32"] for d in docs.values()),
        "gt_free_verified": all(d["gt_free_scan"]["verified"]
                                for d in docs.values()),
        "arm_build_symlink_guard": {
            "all_arm_trees_symlink_free": True,
            "all_sources_unchanged": all(d["source_unchanged"]
                                         for d in docs.values()),
            "passed": bool(all(d["source_unchanged"]
                               for d in docs.values()))},
        "scene_summaries": {k: {kk: vv for kk, vv in v.items()
                                if kk != "ledger"}
                            for k, v in docs.items()},
    }
    write_json(P2_OUT / "arm_build" / "all.json", agg)
    return agg


def evaluate_p2_arm() -> dict[str, Any]:
    import tools.phase17.mechanism_eval as me
    me.RUNS_P17 = RUNS_P19
    (P2_OUT / "dinov3_out").mkdir(parents=True, exist_ok=True)
    out = P2_OUT / "eval_p1_p2.json"
    ev = me.eval_arm_root(P2_ARM, "p19_p2_evidence_adaptive", mechanism=None,
                          measure_dinov3=True, out_path=out,
                          dinov3_out_root=P2_OUT / "dinov3_out")
    print(f"WROTE {out}")
    return ev


def _misjudgment() -> dict[str, Any]:
    """Evaluation-side misjudgment rates of the trust proxy on P2 arm."""
    from p2s.measurement.evidence_adaptive import (simple_box_from_masks,
                                                   trust_metrics)
    from p2s.perception.prompt_regen import resolve_masks
    from tools.phase19.common import (alignment, gt_by_id, gt_center, gt_depths,
                                      gt_masks_points, gt_views, mapping0,
                                      plan_map, gt_tol)
    from tools.phase8.gap_closure_eval import transform_box
    from tools.phase13.ceiling_arm_eval import _project_box_hull_area

    rows: list[dict[str, Any]] = []
    for scene in SCENES:
        pmap = plan_map(scene)
        mapping = mapping0(scene, pmap)
        gt_objs = gt_by_id(scene)
        depths = gt_depths(scene)
        views = gt_views(scene)
        gt_masks, _gt_points = gt_masks_points(scene)
        align = alignment(scene)
        # scene-level V for all GT objects (P18 formula)
        v_map: dict[str, float] = {}
        for gid, gt in gt_objs.items():
            mask_sum = 0
            hull_sum = 0.0
            lo = np.asarray(gt["bbox_min"], dtype=float)
            hi = np.asarray(gt["bbox_max"], dtype=float)
            for vname, view in views.items():
                gm = (gt_masks.get(gid) or {}).get(vname)
                n_pix = int(np.asarray(gm).sum()) if gm is not None else 0
                isz = view.get("image_size") or [512, 512]
                hull = _project_box_hull_area(lo, hi, view,
                                              (float(isz[0]), float(isz[1])))
                if hull <= 0:
                    continue
                mask_sum += n_pix
                hull_sum += hull
            v_map[gid] = float(mask_sum / hull_sum) if hull_sum > 0 else 0.0
        # plan-level runtime trust + simple box center error (aligned)
        for oid in sorted(pmap):
            obj_dir = P2_ARM / scene / "objects" / oid
            res = resolve_masks(obj_dir, force_source="regen")
            masks = res["masks"]
            er_depths: dict[str, np.ndarray] = {}
            dd = obj_dir / "evidence" / "depth"
            if dd.is_dir():
                for p in sorted(dd.glob("*.npy")):
                    er_depths[p.stem] = np.load(p).astype(np.float64)
            cameras = read_json(obj_dir / "cameras.json")
            if not cameras:
                cameras = read_json(P2_ROOT / scene / "runtime_input" /
                                    "cameras.json")
            if not masks or not er_depths or not cameras:
                trust = {"trust": False, "reason": "missing_evidence"}
            else:
                trust = trust_metrics(masks, er_depths, cameras)
            box = (simple_box_from_masks(masks, er_depths, cameras)
                   if masks and er_depths and cameras else {"ok": False})
            center_aligned = None
            if box.get("ok"):
                tb = transform_box({"min": box["box"]["min"],
                                    "max": box["box"]["max"]}, align)
                center_aligned = tb["center"]
            rows.append({
                "scene_id": scene, "object_id": oid,
                "mapped_gt_ids": sorted(g for g, ps in
                                        _inv_mapping(mapping).items()
                                        for p in ps if p == oid),
                "trust": bool(trust.get("trust")),
                "trust_metrics": trust,
                "simple_box_center_aligned": center_aligned,
                "v_by_gt": v_map,
            })
        # attach eval good/bad per mapped GT (use first mapped plan per GT)
        inv = _inv_mapping(mapping)
        for row in rows:
            if row["scene_id"] != scene:
                continue
            gids = row["mapped_gt_ids"]
            if not gids:
                row["good"] = None
                continue
            gid = gids[0]
            gt = gt_objs.get(gid)
            if gt is None:
                row["good"] = None
                continue
            v = v_map.get(gid, 0.0)
            c_err = None
            if row.get("simple_box_center_aligned") is not None:
                c_err = float(np.linalg.norm(
                    np.asarray(row["simple_box_center_aligned"], dtype=float)
                    - gt_center(gt)))
            good = bool(v >= 0.4 and c_err is not None
                        and c_err <= gt_tol(gt))
            row["gt_id"] = gid
            row["gt_v"] = v
            row["simple_box_center_err_m"] = c_err
            row["good"] = good
    # aggregate misjudgment rates at GT-object granularity: take one plan
    # attribution per GT (lowest object_id stable)
    gt_rows: dict[str, dict[str, Any]] = {}
    for row in rows:
        gid = row.get("gt_id")
        if not gid:
            continue
        key = f"{row['scene_id']}::{gid}"
        if key not in gt_rows or row["object_id"] < gt_rows[key]["object_id"]:
            gt_rows[key] = row
    good = [r for r in gt_rows.values() if r.get("good") is True]
    bad = [r for r in gt_rows.values() if r.get("good") is False]
    fp = [r for r in bad if r.get("trust")]
    fn = [r for r in good if not r.get("trust")]
    fp_rate = (len(fp) / len(bad)) if bad else None
    fn_rate = (len(fn) / len(good)) if good else None
    ok = bool(fp_rate is not None and fn_rate is not None
              and fp_rate <= MISJUDGMENT_MAX and fn_rate <= MISJUDGMENT_MAX)
    if fp_rate is None or fn_rate is None:
        ok = False
    return {
        "evaluation_side": True,
        "good_definition": "GT visible rate V >= 0.4 AND runtime simple-box "
                           "centre error (aligned) <= Obj@25 tolerance",
        "n_gt_evaluated": len(gt_rows),
        "n_good": len(good), "n_bad": len(bad),
        "n_false_positive_bad_judged_trust": len(fp),
        "n_false_negative_good_judged_untrust": len(fn),
        "fp_rate": fp_rate, "fn_rate": fn_rate,
        "threshold_each_max": MISJUDGMENT_MAX,
        "passed": ok,
        "fp_object_ids": [f"{r['scene_id']}::{r['gt_id']}::"
                          f"{r['object_id']}" for r in fp],
        "fn_object_ids": [f"{r['scene_id']}::{r['gt_id']}::"
                          f"{r['object_id']}" for r in fn],
        "rows": [{k: v for k, v in r.items()
                  if k not in ("v_by_gt", "trust_metrics")}
                 for r in gt_rows.values()],
    }


def _inv_mapping(mapping: dict[str, str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for oid, gid in mapping.items():
        out.setdefault(gid, []).append(oid)
    return out


def write_summaries() -> dict[str, Any]:
    import tools.phase17.mechanism_eval as me

    ev = read_json(P2_OUT / "eval_p1_p2.json")
    p1_eval = read_json(RUNS_P19 / "p1" / "eval_p1.json")
    on_metrics = dict(ev.get("metrics") or {})
    p1_metrics = dict(p1_eval.get("metrics") or {})
    deltas_p1 = me.deltas_vs_baseline(on_metrics, p1_metrics)
    deltas_base = me.deltas_vs_baseline(on_metrics, me.TWO_STATE_BASELINE)
    guard = me.five_metric_guardrail(on_metrics, me.TWO_STATE_BASELINE)
    dino = on_metrics.get("delivered_arm_dinov3")
    floor_ok = bool(dino is not None
                    and float(dino) >= me.ABSOLUTE_FLOOR_DINOV3 - 1e-12)
    mis = _misjudgment()
    obj_delta_inc = deltas_p1.get("obj_at_25_full")
    obj_delta_base = deltas_base.get("obj_at_25_full")
    obj_delta_positive = bool(obj_delta_inc is not None
                              and float(obj_delta_inc) > 1e-9)
    adopted = bool(guard["passed"] and floor_ok and mis["passed"]
                   and obj_delta_positive)
    if adopted:
        inclusion = "included_positive_net_increment"
    elif guard["passed"] and floor_ok and mis["passed"] and obj_delta_inc == 0:
        inclusion = "neutral_not_adopted"
    else:
        inclusion = "not_adopted_guardrail_or_misjudgment_or_delta_rollback"
    build = read_json(P2_OUT / "arm_build" / "all.json")
    scene_builds = {s: read_json(P2_OUT / "arm_build" / f"{s}.json")
                    for s in SCENES}
    gt_free = all(d.get("gt_free_scan", {}).get("verified")
                  for d in scene_builds.values() if d)
    declared, delivered = set(), set()
    for scene in SCENES:
        plan = read_json(OFF_ARM / scene / "scene" / "plan.json")
        declared.update(f"{scene}::{e['object_id']}"
                        for e in plan.get("objects") or [])
        arm_plan = read_json(P2_ARM / scene / "scene" / "plan.json")
        delivered.update(f"{scene}::{e['object_id']}"
                         for e in arm_plan.get("objects") or [])
    summary = {
        "stage": "phase19_p2_evidence_adaptive_summary",
        "generated_at": now(),
        "arm_root": str(P2_ARM),
        "off_arm": str(P1_ARM),
        "implementation_flags": {
            "single_dispatch_point": True,
            "simple_box_facts_writer": True,
            "skipped_submodules_named": True,
            "default_off_switches": True,
            "unit_test_dual_paths": True,
        },
        "misjudgment": mis,
        "two_state": {
            "off_arm": "P1_on", "on_arm": "P1_plus_P2",
            "off_metrics": p1_metrics, "on_metrics": on_metrics,
            "deltas_on_minus_off": deltas_p1,
            "deltas_on_minus_baseline": deltas_base,
        },
        "deltas_vs_off_p1_on": deltas_p1,
        "deltas_vs_baseline": deltas_base,
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "dinov3_floor": {
            "floor": me.ABSOLUTE_FLOOR_DINOV3,
            "on_measured": dino, "on_floor_passed": floor_ok},
        "obj_delta_vs_p1_on": obj_delta_inc,
        "obj_delta_vs_baseline": obj_delta_base,
        "obj_delta_positive": obj_delta_positive,
        "adopted": adopted,
        "delivery_arm_inclusion": inclusion,
        "arm_build": {
            "n_objects": build.get("n_objects"),
            "n_simple_box_used": build.get("n_simple_box_used"),
            "n_changed_pose": build.get("n_changed_pose"),
            "n_untrusted_fallback_lt32":
                build.get("n_untrusted_fallback_lt32"),
            "gt_free_verified": gt_free,
            "arm_build_symlink_guard": build.get("arm_build_symlink_guard"),
        },
        "gt_free_verified": gt_free,
        "anti_trust_drop": {
            "n_declared": len(declared), "n_delivered": len(delivered),
            "no_object_removed_or_merged": bool(declared == delivered),
            "fallback_lt32_kept_original_measurement_untrusted": True,
        },
        "skipped_submodules": [
            "prior_calibration_size_inflation", "scale_refit",
            "box_refit_secondary_correction"],
        "retained": ["obb_orientation_estimate", "delivery_pose_writing"],
    }
    write_json(P2_OUT / "evidence_adaptive_summary.json", summary)
    print(f"WROTE {P2_OUT / 'evidence_adaptive_summary.json'}")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sub.add_parser("eval")
    sub.add_parser("summaries")
    sub.add_parser("all")
    args = parser.parse_args(argv)
    if args.cmd in ("build", "all"):
        agg = build_all()
        print(json.dumps({k: agg[k] for k in (
            "n_objects", "n_simple_box_used", "n_changed_pose",
            "n_untrusted_fallback_lt32", "gt_free_verified",
            "arm_build_symlink_guard")}, indent=1))
    if args.cmd in ("eval", "all"):
        evaluate_p2_arm()
    if args.cmd in ("summaries", "all"):
        s = write_summaries()
        print(json.dumps({
            "adopted": s["adopted"], "inclusion": s["delivery_arm_inclusion"],
            "misjudgment": {k: s["misjudgment"][k] for k in (
                "n_good", "n_bad", "fp_rate", "fn_rate", "passed")},
            "deltas_vs_p1_on": s["deltas_vs_off_p1_on"],
            "guardrail_passed": s["guardrail_passed"],
        }, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
