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
    GT_FREE_MARKERS, _per_arm_scene_details, _scan_gt_free,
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
    src_scene = OFF_ARM / scene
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
        res = resolve_masks(obj_dir, force_source="original")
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
        "src_root": str(OFF_ARM), "arm_root": str(P2_ARM),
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
    from tools.phase18.extent_attribution import _project_box_hull_area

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
            res = resolve_masks(obj_dir, force_source="original")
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


def _p2_stratified(trust_map: dict[tuple[str, str], bool],
                   bleed_objects: set[tuple[str, str]]) -> dict[str, Any]:
    """Two-state deltas split by trust path and bleed-pair membership."""
    from tools.phase19.common import mapping0

    groups = ("trust_bleed", "trust_clean", "untrusted", "mixed", "unscoped")
    acc: dict[str, dict[str, Any]] = {
        g: {"obj_n": 0, "obj_off": 0, "obj_on": 0,
            "pair_n": 0, "pair_off": 0, "pair_on": 0,
            "ocd_off": [], "ocd_on": [],
            "cov_denom": 0.0, "cov_off": 0.0, "cov_on": 0.0}
        for g in groups
    }
    gt_counts = {g: 0 for g in groups}
    plan_counts = {"trust_bleed": 0, "trust_clean": 0, "untrusted": 0}
    for scene in SCENES:
        pmap = read_json(OFF_ARM / scene / "scene" / "plan.json").get(
            "objects") or []
        for entry in pmap:
            oid = str(entry.get("object_id"))
            t = bool(trust_map.get((scene, oid)))
            b = (scene, oid) in bleed_objects
            plan_counts["trust_bleed" if (t and b) else
                        "trust_clean" if t else "untrusted"] += 1
        on = _per_arm_scene_details(scene, P2_ARM,
                                    "p19_p2_evidence_adaptive")
        off = _per_arm_scene_details(scene, OFF_ARM, "p19_off_arm_repro")
        mapping = mapping0(scene, on["pmap"])
        inv: dict[str, list[str]] = {}
        for oid, gid in mapping.items():
            inv.setdefault(gid, []).append(oid)
        gt_group: dict[str, str] = {}
        for gt in on["gt_objects"]:
            gid = str(gt["id"])
            oids = inv.get(gid) or []
            flags = set()
            for o in oids:
                t = bool(trust_map.get((scene, o)))
                b = (scene, o) in bleed_objects
                flags.add("trust_bleed" if (t and b) else
                          "trust_clean" if t else "untrusted")
            if not oids:
                grp = "unscoped"
            elif len(flags) == 1:
                grp = next(iter(flags))
            else:
                grp = "mixed"
            gt_group[gid] = grp
            gt_counts[grp] += 1
        on_obj = {str(d["object_id"]): d
                  for d in on["placement"]["obj_at_25_details"]}
        off_obj = {str(d["object_id"]): d
                   for d in off["placement"]["obj_at_25_details"]}
        on_ocd = {str(d["object_id"]): d
                  for d in on["placement"]["ocd_details"]}
        off_ocd = {str(d["object_id"]): d
                   for d in off["placement"]["ocd_details"]}
        on_pair = {tuple(sorted(d["pair"])): d
                   for d in on["placement"]["pair_at_10cm_details"]}
        off_pair = {tuple(sorted(d["pair"])): d
                    for d in off["placement"]["pair_at_10cm_details"]}
        cov_on = {str(r["gt_id"]): r for r in on["coverage"]["per_gt"]}
        cov_off = {str(r["gt_id"]): r for r in off["coverage"]["per_gt"]}
        for gid, grp in gt_group.items():
            a = acc[grp]
            a["obj_n"] += 1
            a["obj_off"] += int(bool((off_obj.get(gid) or {}).get("passed")))
            a["obj_on"] += int(bool((on_obj.get(gid) or {}).get("passed")))
            oc = (off_ocd.get(gid) or {}).get("distance_cm")
            nc = (on_ocd.get(gid) or {}).get("distance_cm")
            if oc is not None:
                a["ocd_off"].append(float(oc))
            if nc is not None:
                a["ocd_on"].append(float(nc))
            a["cov_denom"] += float((cov_on.get(gid) or {}).get(
                "gt_demand", 0.0))
            a["cov_off"] += float((cov_off.get(gid) or {}).get(
                "covered", 0.0))
            a["cov_on"] += float((cov_on.get(gid) or {}).get(
                "covered", 0.0))
        for key in set(on_pair) | set(off_pair):
            ga, gb = key
            if gt_group.get(ga) != gt_group.get(gb):
                continue
            grp = gt_group.get(ga)
            if grp not in ("trust_bleed", "trust_clean", "untrusted"):
                continue
            a = acc[grp]
            a["pair_n"] += 1
            a["pair_off"] += int(bool((off_pair.get(key) or {}).get(
                "passed")))
            a["pair_on"] += int(bool((on_pair.get(key) or {}).get(
                "passed")))
    out = {}
    for g in groups:
        a = acc[g]

        def _rate(n, d):
            return (n / d) if d else None
        out[g] = {
            "n_gt_objects": a["obj_n"],
            "obj_off": _rate(a["obj_off"], a["obj_n"]),
            "obj_on": _rate(a["obj_on"], a["obj_n"]),
            "obj_delta": (_rate(a["obj_on"], a["obj_n"])
                          - _rate(a["obj_off"], a["obj_n"])
                          if a["obj_n"] else None),
            "n_pairs": a["pair_n"],
            "pair_off": _rate(a["pair_off"], a["pair_n"]),
            "pair_on": _rate(a["pair_on"], a["pair_n"]),
            "pair_delta": (_rate(a["pair_on"], a["pair_n"])
                           - _rate(a["pair_off"], a["pair_n"])
                           if a["pair_n"] else None),
            "ocd_cm_off": (float(np.mean(a["ocd_off"]))
                           if a["ocd_off"] else None),
            "ocd_cm_on": (float(np.mean(a["ocd_on"]))
                          if a["ocd_on"] else None),
            "coverage_percent_off": (
                100.0 * a["cov_off"] / a["cov_denom"]
                if a["cov_denom"] else None),
            "coverage_percent_on": (
                100.0 * a["cov_on"] / a["cov_denom"]
                if a["cov_denom"] else None),
        }
        if out[g]["ocd_cm_on"] is not None and out[g]["ocd_cm_off"] is not None:
            out[g]["ocd_cm_delta"] = (out[g]["ocd_cm_on"]
                                      - out[g]["ocd_cm_off"])
        else:
            out[g]["ocd_cm_delta"] = None
        if (out[g]["coverage_percent_on"] is not None
                and out[g]["coverage_percent_off"] is not None):
            out[g]["coverage_delta_pp"] = (
                out[g]["coverage_percent_on"]
                - out[g]["coverage_percent_off"])
        else:
            out[g]["coverage_delta_pp"] = None
    return {
        "group_definition": (
            "GT group by mapped plan objects: trust_bleed = trust proxy true "
            "AND object is a member of any same-class bleed pair (P0 "
            "bleed_pairs IoU>0.25); trust_clean = trust true and not bleed "
            "member; untrusted = trust false; mixed/unscoped separate"),
        "plan_object_counts": plan_counts,
        "gt_group_counts": gt_counts,
        "metrics": out,
    }


def write_summaries() -> dict[str, Any]:
    import tools.phase17.mechanism_eval as me

    ev = read_json(P2_OUT / "eval_p1_p2.json")
    off_repro = read_json(RUNS_P19 / "p0" / "off_arm_reproduction.json")
    on_metrics = dict(ev.get("metrics") or {})
    off_metrics = dict(off_repro.get("metrics") or me.TWO_STATE_BASELINE)
    deltas_p1 = me.deltas_vs_baseline(on_metrics, off_metrics)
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
    trust_map: dict[tuple[str, str], bool] = {}
    trust_per_scene: dict[str, int] = {}
    for scene, doc in scene_builds.items():
        n_t = 0
        for oid, e in (doc.get("ledger") or {}).items():
            t = bool((e.get("trust") or {}).get("trust"))
            trust_map[(scene, oid)] = t
            n_t += int(t)
        trust_per_scene[scene] = n_t
    trust_scope = {
        "n_objects": len(trust_map),
        "n_trust": sum(1 for v in trust_map.values() if v),
        "n_untrust": sum(1 for v in trust_map.values() if not v),
        "trust_fraction": (sum(1 for v in trust_map.values() if v)
                           / len(trust_map) if trust_map else None),
        "per_scene_trust": trust_per_scene,
        "design_prediction_n_trust": 47,
        "design_prediction_note": (
            "design independent zero-call prediction on base masks: 47/91 "
            "trust hits; trust != bleed-free (consistent-but-bleeding masks "
            "can be trusted)"),
    }
    bleed_objs: set[tuple[str, str]] = set()
    for row in read_json(RUNS_P19 / "p0" / "bleed_pairs.json").get(
            "rows") or []:
        if row.get("bleed_pair"):
            bleed_objs.add((row["scene_id"], row["object_a"]))
            bleed_objs.add((row["scene_id"], row["object_b"]))
    p2_stratified = _p2_stratified(trust_map, bleed_objs)

    summary = {
        "stage": "phase19_p2_evidence_adaptive_summary",
        "generated_at": now(),
        "arm_root": str(P2_ARM),
        "off_arm": str(OFF_ARM),
        "off_arm_note": "P1 rejected -> rollback combination: P2 off=base (design ruling 2026-12-28)",
        "implementation_flags": {
            "single_dispatch_point": True,
            "simple_box_facts_writer": True,
            "skipped_submodules_named": True,
            "default_off_switches": True,
            "unit_test_dual_paths": True,
        },
        "misjudgment": mis,
        "trust_scope": trust_scope,
        "trust_bleed_stratified": p2_stratified,
        "expectation_note": (
            "clean_chain N_dest=14 is the GT-mask (good evidence) caliber; "
            "under base SAM masks the good-evidence set differs; design "
            "revised conservative expectation +0~+7 objects (original "
            "+7~+12 retained as GT-world upper bound). Risk: trust proxy is "
            "blind to consistent bleeding; trust_bleed subset delta reported."),
        "two_state": {
            "off_arm": "base", "on_arm": "base_plus_P2",
            "off_metrics": off_metrics, "on_metrics": on_metrics,
            "deltas_on_minus_off": deltas_p1,
            "deltas_on_minus_baseline": deltas_base,
        },
        "deltas_vs_off_base": deltas_p1,
        "deltas_vs_off": deltas_p1,
        "deltas_vs_off_p1_on": None,
        "deltas_vs_baseline": deltas_base,
        "guardrail": guard,
        "guardrail_passed": bool(guard["passed"]),
        "dinov3_floor": {
            "floor": me.ABSOLUTE_FLOOR_DINOV3,
            "on_measured": dino, "on_floor_passed": floor_ok},
        "obj_delta_vs_off_base": obj_delta_inc,
        "obj_delta_vs_p1_on": None,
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
            "deltas_vs_off_base": s["deltas_vs_off_base"],
            "guardrail_passed": s["guardrail_passed"],
        }, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
