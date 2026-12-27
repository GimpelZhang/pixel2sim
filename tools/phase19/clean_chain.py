#!/usr/bin/env python3
"""Phase 19 P0-3: clean GT<->plan chain-damage diagnostic.

Definition frozen by p2s_design (2026-12-27, see docs/phase19/specs.md §1):

  mapping0 = _plan_to_gt_mapping(...)              (same source as P13)
  exclude  = flaw_1 runtime-mask fallback plan ids (11, oracle_arm_audit)
           U flaw_2 shared-GT-mask plan ids (37 objects / 16 groups)
  m1       = {(p,g) in mapping0 : p not in exclude and g not in exclude}
  one-to-one: when several p map to one g keep min |box_center(p)-gt_center(g)|
              (ties by p id); discarded rows recorded multi_mapped_excluded.

  good evidence (ARM1 method): 5/95 robust box centre of GT visible points
      (from GT depth back-projection inside GT boxes) within Obj@25 tolerance.
  measurement chain: oracle_p1/<scene>/objects/<plan_id>/facts.json bbox
      centre transformed to GT frame via the frozen Umeyama alignment.
  delivery chain:    oracle_perception delivered pose centre
      (predicted_object_boxes + transform_box).
  N_dest (primary)          = good AND NOT delivery_pass   (delivery level)
  N_dest_measured (aux)     = good AND NOT measurement_pass
  displacement distributions = |chain_center - simple_center| (median/mean/p90)
  scenario: N_dest >= 5 -> scenario_alpha; N_dest <= 1 -> scenario_beta;
            2..4 -> middle_band (P2 expectation = N_dest*[0.5,0.8] by formula)
  F3 residual_center_bucket: extent_attribution rows with bucket=='center'
      filtered through the clean linkage (count + row ids).

Evaluation-side only, zero model calls.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    DATA_ROOT, OFF_ARM, ORACLE_ARM, ORACLE_P1, P0_OUT, RUNS_P18,
    SCENES, flaw_sets, now, read_json, write_json,
    alignment, delivered_boxes, facts_box_center, gt_by_id, gt_center,
    gt_masks_points, gt_tol, mapping0, plan_map, pred_boxes_mapping_source,
    robust_box_center,
)

ORACLE_P2 = DATA_ROOT / "runs_p13" / "p4" / "oracle_p2"
EXTENT_ATTR = RUNS_P18 / "p0" / "extent_attribution.json"
ALPHA_MIN = 5
BETA_MAX = 1
P1_RANGE = (0, 3)
P3_RANGE = (0, 2)
DISCOUNT = (0.7, 0.8)
BASE_PASSED = 31
GT_TOTAL = 90


def _scenario_ranges(n_dest: int) -> dict[str, Any]:
    import math

    def _rng(lo_f: float, hi_f: float) -> list[int]:
        return [int(math.floor(lo_f)), int(math.ceil(hi_f))]

    p2 = _rng(0.5 * n_dest, 0.8 * n_dest) if n_dest > 0 else [0, 0]
    sum_lo = P1_RANGE[0] + p2[0] + P3_RANGE[0]
    sum_hi = P1_RANGE[1] + p2[1] + P3_RANGE[1]
    disc = _rng(DISCOUNT[0] * sum_lo, DISCOUNT[1] * sum_hi)
    # scenario beta (chain-damage hypothesis falsified): P2 not admitted
    beta_sum_lo = P1_RANGE[0] + P3_RANGE[0]
    beta_sum_hi = P1_RANGE[1] + P3_RANGE[1]
    beta_disc = _rng(DISCOUNT[0] * beta_sum_lo,
                     DISCOUNT[1] * beta_sum_hi)
    return {
        "p2_obj_gain_formula": f"N_dest*[0.5,0.8] with N_dest={n_dest}",
        "p2_obj_gain_range": p2,
        "combo_sum_range": [sum_lo, sum_hi],
        "combo_discounted_range": disc,
        "combo_obj_value_range": [(BASE_PASSED + disc[0]) / GT_TOTAL,
                                  (BASE_PASSED + disc[1]) / GT_TOTAL],
        "scenario_alpha_ranges_with_n_dest": {
            "p2_obj_gain_range": p2,
            "combo_sum_range": [sum_lo, sum_hi],
            "combo_discounted_range": disc,
            "obj_value_range": [(BASE_PASSED + disc[0]) / GT_TOTAL,
                                (BASE_PASSED + disc[1]) / GT_TOTAL],
        },
        "scenario_beta_ranges": {
            "p2_absent": True,
            "combo_sum_range": [beta_sum_lo, beta_sum_hi],
            "combo_discounted_range": beta_disc,
            "obj_value_range": [(BASE_PASSED + beta_disc[0]) / GT_TOTAL,
                                (BASE_PASSED + beta_disc[1]) / GT_TOTAL],
        },
    }


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "median_m": None, "mean_m": None, "p90_m": None}
    arr = np.asarray(values, dtype=float)
    return {"n": int(len(arr)),
            "median_m": float(np.median(arr)),
            "mean_m": float(np.mean(arr)),
            "p90_m": float(np.percentile(arr, 90))}


def compute(out_path: Path | None = None) -> dict[str, Any]:
    fallback, shared = flaw_sets()
    excluded_all = fallback | shared
    multi_excluded: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    per_scene: dict[str, Any] = {}
    clean_keys: set[tuple[str, str]] = set()

    for scene in SCENES:
        pmap = plan_map(scene)
        mapping = mapping0(scene, pmap)
        gt_objs = gt_by_id(scene)
        excluded_plan = {oid for (sc, oid) in excluded_all if sc == scene}
        m1 = {p: g for p, g in mapping.items()
              if p not in excluded_plan and g not in excluded_plan}
        box_centers = pred_boxes_mapping_source(scene)
        # enforce 1:1 on the GT side
        by_gt: dict[str, list[str]] = {}
        for p, g in m1.items():
            by_gt.setdefault(g, []).append(p)
        selected: dict[str, str] = {}
        for gid, ps in sorted(by_gt.items()):
            gt = gt_objs.get(gid)
            gc = gt_center(gt) if gt else None

            def key(oid: str) -> tuple[float, str]:
                box = box_centers.get(oid) or {}
                c = box.get("center")
                if c is None or gc is None:
                    return (float("inf"), oid)
                return (float(np.linalg.norm(np.asarray(c, float) - gc)), oid)

            ordered = sorted(ps, key=key)
            selected[gid] = ordered[0]
            for other in ordered[1:]:
                multi_excluded.append({
                    "scene_id": scene, "gt_id": gid,
                    "kept_oid": ordered[0], "discarded_oid": other,
                    "distance_m": key(other)[0],
                })
        # GT visible masks/points for the good-evidence definition
        _gt_masks, gt_points = gt_masks_points(scene)
        p1_centers = _facts_centers(ORACLE_P1, scene)
        p2_centers = _facts_centers(ORACLE_P2, scene)
        del_boxes = delivered_boxes(ORACLE_ARM, scene)
        scene_rows = []
        for gid, gt in sorted(gt_objs.items()):
            gc = gt_center(gt)
            tol = gt_tol(gt)
            mapped0_oids = sorted(p for p, g in mapping.items() if g == gid)
            excluded_oids = sorted(p for p in mapped0_oids
                                   if p in excluded_plan)
            exclusions = []
            for p in excluded_oids:
                if (scene, p) in fallback:
                    exclusions.append({"object_id": p,
                                       "reason": "flaw_1_runtime_mask_fallback"})
                if (scene, p) in shared:
                    exclusions.append({"object_id": p,
                                       "reason": "flaw_2_shared_gt_mask"})
            for m in multi_excluded:
                if m["scene_id"] == scene and m["gt_id"] == gid:
                    exclusions.append({"object_id": m["discarded_oid"],
                                       "reason": "multi_mapped_excluded"})
            oid = selected.get(gid)
            pts_list = [p for p in (gt_points.get(gid) or {}).values() if len(p)]
            vis_pts = (np.concatenate(pts_list, axis=0) if pts_list
                       else np.zeros((0, 3)))
            simple_center = robust_box_center(vis_pts)
            good = bool(simple_center is not None
                        and float(np.linalg.norm(simple_center - gc)) <= tol)

            def _chain(center: np.ndarray | None
                       ) -> tuple[bool | None, float | None, float | None]:
                if center is None:
                    return None, None, None
                err = float(np.linalg.norm(center - gc))
                disp = (float(np.linalg.norm(center - simple_center))
                        if simple_center is not None else None)
                return bool(err <= tol), err, disp

            m_center = p1_centers.get(oid) if oid else None
            d_box = del_boxes.get(oid) if oid else None
            d_center = (np.asarray(d_box["center"], dtype=float)
                        if d_box and d_box.get("center") is not None else None)
            m_pass, m_err, m_disp = _chain(m_center)
            d_pass, d_err, d_disp = _chain(d_center)
            # p2 facts recorded as auxiliary only
            p2_center = p2_centers.get(oid) if oid else None
            p2_pass, p2_err, _p2_disp = _chain(p2_center)
            row = {
                "scene_id": scene, "gt_id": gid,
                "category": gt.get("category"),
                "free": bool(gt.get("free")),
                "tol_m": float(tol),
                "clean_linked": oid is not None,
                "plan_oid": oid,
                "mapping0_oids": mapped0_oids,
                "exclusions": exclusions,
                "multi_mapped_excluded": any(
                    m["scene_id"] == scene and m["gt_id"] == gid
                    for m in multi_excluded),
                "n_visible_points": int(len(vis_pts)),
                "simple_center": (simple_center.tolist()
                                  if simple_center is not None else None),
                "simple_err_m": (float(np.linalg.norm(simple_center - gc))
                                 if simple_center is not None else None),
                "good": good,
                "measurement_chain": {
                    "center": (m_center.tolist() if m_center is not None
                               else None),
                    "pass": m_pass, "err_m": m_err,
                    "displacement_vs_simple_m": m_disp,
                },
                "delivery_chain": {
                    "center": (d_center.tolist() if d_center is not None
                               else None),
                    "pass": d_pass, "err_m": d_err,
                    "displacement_vs_simple_m": d_disp,
                },
                "oracle_p2_facts_aux": {
                    "center": (p2_center.tolist() if p2_center is not None
                               else None),
                    "pass": p2_pass, "err_m": p2_err,
                },
            }
            rows.append(row)
            scene_rows.append(row)
            if oid is not None:
                clean_keys.add((scene, gid))
        per_scene[scene] = {
            "n_gt": len(gt_objs),
            "n_clean_linked": sum(1 for r in scene_rows if r["clean_linked"]),
            "n_plan_objects": len(pmap),
            "n_excluded_plan_objects": len(excluded_plan),
            "n_mapping0": len(mapping),
            "n_m1": len(m1),
            "n_multi_mapped_excluded": sum(
                1 for m in multi_excluded if m["scene_id"] == scene),
        }

    clean = [r for r in rows if r["clean_linked"]]
    good = [r for r in clean if r["good"]]
    n_dest_rows = [r for r in good
                   if r["delivery_chain"]["pass"] is False]
    n_dest_meas_rows = [r for r in good
                        if r["measurement_chain"]["pass"] is False]
    n_dest = len(n_dest_rows)
    if n_dest >= ALPHA_MIN:
        scenario = "scenario_alpha"
    elif n_dest <= BETA_MAX:
        scenario = "scenario_beta"
    else:
        scenario = "middle_band"
    meas_disp = [r["measurement_chain"]["displacement_vs_simple_m"]
                 for r in clean
                 if r["measurement_chain"]["displacement_vs_simple_m"] is not None]
    del_disp = [r["delivery_chain"]["displacement_vs_simple_m"]
                for r in clean
                if r["delivery_chain"]["displacement_vs_simple_m"] is not None]

    # F3 conditional residual center bucket (extent_attribution center rows
    # filtered through the clean linkage)
    ext = read_json(EXTENT_ATTR)
    ext_rows = ext.get("rows") or []
    center_rows = [r for r in ext_rows if str(r.get("bucket")) == "center"]
    center_clean = [r for r in center_rows
                    if (str(r["scene_id"]), str(r["gt_id"])) in clean_keys]
    center_ids = [f"{r['scene_id']}::{r['gt_id']}" for r in center_clean]
    residual_center_bucket = len(center_clean)

    summary = {
        "n_gt_total": len(rows),
        "n_clean_linked": len(clean),
        "n_good_evidence_on_clean": len(good),
        "n_excluded_flaw1_plan_objects": len(fallback),
        "n_excluded_flaw2_plan_objects": len(shared),
        "n_excluded_union_plan_objects": len(excluded_all),
        "n_multi_mapped_excluded_plan_objects": len(multi_excluded),
        "n_delivery_pass_on_clean": sum(
            1 for r in clean if r["delivery_chain"]["pass"] is True),
        "n_measurement_pass_on_clean": sum(
            1 for r in clean if r["measurement_chain"]["pass"] is True),
        "n_delivery_chain_missing_on_clean": sum(
            1 for r in clean if r["delivery_chain"]["pass"] is None),
        "n_measurement_chain_missing_on_clean": sum(
            1 for r in clean if r["measurement_chain"]["pass"] is None),
        "N_dest": n_dest,
        "N_dest_definition": "good AND NOT delivery_pass (delivery level, primary)",
        "N_dest_measured": len(n_dest_meas_rows),
        "N_dest_measured_definition": (
            "good AND NOT measurement_pass (oracle_p1 facts, auxiliary)"),
        "N_dest_object_ids": [f"{r['scene_id']}::{r['gt_id']}::{r['plan_oid']}"
                              for r in n_dest_rows],
        "N_dest_measured_object_ids": [
            f"{r['scene_id']}::{r['gt_id']}::{r['plan_oid']}"
            for r in n_dest_meas_rows],
        "displacement_delivery_vs_simple_m": _stats(del_disp),
        "displacement_measurement_vs_simple_m": _stats(meas_disp),
        "scenario": scenario,
        "scenario_thresholds": {"scenario_alpha_min": ALPHA_MIN,
                                "scenario_beta_max": BETA_MAX,
                                "middle_band": [BETA_MAX + 1, ALPHA_MIN - 1]},
        "scenario_ranges": _scenario_ranges(n_dest),
        "residual_center_bucket": {
            "source": str(EXTENT_ATTR),
            "n_extent_rows_total": len(ext_rows),
            "n_center_bucket_rows": len(center_rows),
            "n_after_clean_linkage": residual_center_bucket,
            "threshold": 8,
            "condition_met": bool(residual_center_bucket >= 8),
            "note": ("F3 trigger additionally requires P1/P2 adopted; "
                     "evaluation-side only"),
            "row_ids": center_ids,
        },
    }
    payload = {
        "stage": "phase19_p0_clean_chain",
        "generated_at": now(),
        "diagnostic_note": (
            "Evaluation-side only: GT masks/depth/boxes/visible points are "
            "read here to test the chain-damage hypothesis; never fed to "
            "runtime artifacts. P13 verdict and 0.3778 are read-only and "
            "recorded in parallel, not re-judged."),
        "inputs": {
            "off_arm": str(OFF_ARM),
            "oracle_p1_facts": str(ORACLE_P1),
            "oracle_p2_facts_aux": str(ORACLE_P2),
            "oracle_perception_delivered": str(ORACLE_ARM),
            "oracle_arm_audit": str(RUNS_P18 / "p0" / "oracle_arm_audit.json"),
            "extent_attribution": str(EXTENT_ATTR),
            "mapping_source_run": "/mnt/E/pixel2sim/runs_p12/p2",
        },
        "definitions": {
            "clean_linkage": (
                "mapping0=_plan_to_gt_mapping; exclude flaw_1 (11 runtime-"
                "mask fallback plan ids) and flaw_2 (37 shared-GT-mask plan "
                "ids); enforce 1:1 keeping min |box_center(p)-gt_center(g)| "
                "(tie by p id); discarded rows recorded multi_mapped_excluded"),
            "tiebreak_box_source": (
                "REPRO_RUN (runs_p12/p2) delivered boxes via "
                "predicted_object_boxes + transform_box (same as mapping)"),
            "good_evidence": (
                "ARM1 method: 5/95 robust box centre of GT visible points "
                "(GT depth back-projection into GT boxes) within "
                "max(0.25*GT diagonal, 0.10 m)"),
            "measurement_chain": (
                "oracle_p1 facts bbox centre transformed to GT frame via "
                "frozen Umeyama alignment"),
            "delivery_chain": (
                "oracle_perception delivered pose centre via "
                "predicted_object_boxes + transform_box"),
            "N_dest": "good AND NOT delivery_pass (primary)",
            "N_dest_measured": "good AND NOT measurement_pass (auxiliary)",
            "displacement": "|chain_center - simple_center| (median/mean/p90)",
            "scenario": "N_dest >= 5 alpha; <= 1 beta; 2-4 middle_band",
            "residual_center_bucket": (
                "extent_attribution bucket=='center' rows filtered by the "
                "clean linkage key set (scene_id, gt_id)"),
        },
        "summary": summary,
        "per_scene": per_scene,
        "multi_mapped_excluded": multi_excluded,
        "rows": rows,
    }
    if out_path:
        write_json(out_path, payload)
    return payload


def _facts_centers(root: Path, scene: str) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    od = Path(root) / scene / "objects"
    if not od.is_dir():
        return out
    for obj in sorted(p for p in od.iterdir() if p.is_dir()):
        got = facts_box_center(root, scene, obj.name)
        if got is not None:
            out[obj.name] = got[0]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(P0_OUT / "clean_chain.json"))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out))
    print(f"WROTE {args.out}")
    s = payload["summary"]
    print(f"clean_linked={s['n_clean_linked']} good={s['n_good_evidence_on_clean']} "
          f"N_dest={s['N_dest']} N_dest_measured={s['N_dest_measured']} "
          f"scenario={s['scenario']} residual_center_bucket="
          f"{s['residual_center_bucket']['n_after_clean_linkage']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
