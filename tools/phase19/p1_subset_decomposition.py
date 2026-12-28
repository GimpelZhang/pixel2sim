#!/usr/bin/env python3
"""Phase 19 P1 closing subset decomposition (zero model calls).

Splits the 91 plan objects by mask-regeneration application fidelity:
  * all_regen (16/16 regen views, no fallback views)
  * zero_regen (0 regen views, full fallback + untrusted control)
  * mixed (some regen + some fallback views)
and reports per group: delta |raw_new - raw_orig| stats, raw-box direction
(nearest GT, raw frame), raw-box Obj pass (aligned to mapped GT, Obj@25 tol),
delivered-arm Obj pass off vs on (per mapped GT).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.phase19.common import (  # noqa: E402
    OFF_ARM, RUNS_P19, SCENES, alignment, gt_by_id, gt_center, gt_tol,
    mapping0, now, plan_map, read_json, write_json,
)
from tools.phase19.prompt_regen_arm import (  # noqa: E402
    P1_ARM, P1_OUT, _per_arm_scene_details,
)


def _stats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "median": None, "p90": None, "mean": None}
    return {"n": len(vals), "median": float(np.median(vals)),
            "p90": float(np.percentile(vals, 90)),
            "mean": float(np.mean(vals))}


def compute() -> dict[str, Any]:
    groups = ("all_regen", "zero_regen", "mixed")
    acc: dict[str, dict[str, Any]] = {
        g: {"objects": [], "delta": [], "dir_improved": 0, "dir_n": 0,
            "raw_obj_pass_off": 0, "raw_obj_pass_on": 0, "raw_obj_n": 0,
            "raw_err_off": [], "raw_err_on": [],
            "del_off_pass": 0, "del_on_pass": 0, "del_n": 0}
        for g in groups
    }
    object_rows = []
    for scene in SCENES:
        build = read_json(P1_OUT / "arm_build" / f"{scene}.json")
        pmap = plan_map(scene)
        gts = gt_by_id(scene)
        mapping = mapping0(scene, pmap)
        align = alignment(scene)
        R = np.asarray(align["rotation"], dtype=float)
        s = float(align["scale"])
        t = np.asarray(align["translation"], dtype=float)

        def to_gt(p):
            return s * (np.asarray(p, dtype=float) @ R.T) + t

        garr = np.stack([gt_center(g) for g in gts.values()])
        off = _per_arm_scene_details(scene, OFF_ARM, "p19_off_arm_repro")
        on = _per_arm_scene_details(scene, P1_ARM, "p19_p1_prompt_regen")
        off_obj = {str(d["object_id"]): d
                   for d in off["placement"]["obj_at_25_details"]}
        on_obj = {str(d["object_id"]): d
                  for d in on["placement"]["obj_at_25_details"]}
        for oid, e in (build.get("ledger") or {}).items():
            counts = ((e.get("mask_source") or {}).get("counts") or {})
            reg = int(counts.get("mask_regen", 0))
            fb = int(counts.get("mask_fallback_original", 0))
            if reg > 0 and fb == 0:
                grp = "all_regen"
            elif reg == 0:
                grp = "zero_regen"
            else:
                grp = "mixed"
            ro = (e.get("raw_orig") or {}).get("center")
            rn = (e.get("raw_new") or {}).get("center")
            row: dict[str, Any] = {
                "scene_id": scene, "object_id": oid, "group": grp,
                "regen_views": reg, "fallback_views": fb,
                "delta_m": e.get("delta_m"),
                "size_shift_untransplanted": bool(
                    e.get("size_shift_untransplanted")),
            }
            a = acc[grp]
            a["objects"].append(f"{scene}::{oid}")
            if e.get("delta_m") is not None:
                a["delta"].append(float(e["delta_m"]))
            if ro is not None and rn is not None:
                ro = np.asarray(ro, dtype=float)
                rn = np.asarray(rn, dtype=float)
                d0 = float(np.min(np.linalg.norm(garr - ro, axis=1)))
                d1 = float(np.min(np.linalg.norm(garr - rn, axis=1)))
                imp = bool(d1 < d0)
                a["dir_n"] += 1
                a["dir_improved"] += int(imp)
                row["direction_improved_nearest_gt"] = imp
                gid = mapping.get(oid)
                if gid is not None and gid in gts:
                    gt = gts[gid]
                    gc = gt_center(gt)
                    tol = gt_tol(gt)
                    ao = to_gt(ro)
                    an = to_gt(rn)
                    eo = float(np.linalg.norm(ao - gc))
                    en = float(np.linalg.norm(an - gc))
                    a["raw_obj_n"] += 1
                    a["raw_obj_pass_off"] += int(eo <= tol)
                    a["raw_obj_pass_on"] += int(en <= tol)
                    a["raw_err_off"].append(eo)
                    a["raw_err_on"].append(en)
                    a["del_n"] += 1
                    a["del_off_pass"] += int(
                        bool((off_obj.get(gid) or {}).get("passed")))
                    a["del_on_pass"] += int(
                        bool((on_obj.get(gid) or {}).get("passed")))
                    row.update({
                        "mapped_gt_id": gid,
                        "tol_m": tol,
                        "raw_orig_err_mapped_gt_m": eo,
                        "raw_new_err_mapped_gt_m": en,
                        "raw_orig_pass_mapped_gt": bool(eo <= tol),
                        "raw_new_pass_mapped_gt": bool(en <= tol),
                        "delivered_off_pass": bool(
                            (off_obj.get(gid) or {}).get("passed")),
                        "delivered_on_pass": bool(
                            (on_obj.get(gid) or {}).get("passed")),
                    })
            object_rows.append(row)
    summary = {}
    for g in groups:
        a = acc[g]
        summary[g] = {
            "n_objects": len(a["objects"]),
            "objects": a["objects"],
            "delta_m": _stats(a["delta"]),
            "direction_improved_nearest_gt": {
                "n": a["dir_n"], "improved": a["dir_improved"],
                "ratio": (a["dir_improved"] / a["dir_n"]
                          if a["dir_n"] else None)},
            "raw_box_obj_pass_mapped_gt": {
                "n": a["raw_obj_n"],
                "off_passed": a["raw_obj_pass_off"],
                "on_passed": a["raw_obj_pass_on"],
                "off_rate": (a["raw_obj_pass_off"] / a["raw_obj_n"]
                             if a["raw_obj_n"] else None),
                "on_rate": (a["raw_obj_pass_on"] / a["raw_obj_n"]
                            if a["raw_obj_n"] else None),
                "delta_objects": a["raw_obj_pass_on"] - a["raw_obj_pass_off"],
                "mean_err_off_m": (float(np.mean(a["raw_err_off"]))
                                   if a["raw_err_off"] else None),
                "mean_err_on_m": (float(np.mean(a["raw_err_on"]))
                                  if a["raw_err_on"] else None),
            },
            "delivered_obj_pass_mapped_gt": {
                "n": a["del_n"],
                "off_passed": a["del_off_pass"],
                "on_passed": a["del_on_pass"],
                "delta_objects": a["del_on_pass"] - a["del_off_pass"],
            },
        }
    payload = {
        "stage": "phase19_p1_subset_decomposition",
        "generated_at": now(),
        "group_definitions": {
            "all_regen": "16/16 views nonempty regen masks (no fallback)",
            "zero_regen": "0/16 regen views (full fallback + untrusted control)",
            "mixed": "1-15 regen views + fallback views",
        },
        "summary": summary,
        "rows": object_rows,
    }
    write_json(P1_OUT / "subset_decomposition.json", payload)
    print(f"WROTE {P1_OUT / 'subset_decomposition.json'}")
    print(json.dumps({g: {k: v for k, v in summary[g].items()
                          if k != "objects"} for g in groups}, indent=1))
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    compute()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
