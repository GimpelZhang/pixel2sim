#!/usr/bin/env python3
"""Phase 19 P0-5: local SAM3 spatial-prompt sensitivity probe (zero LLM calls).

Design ruling 2026-12-27 (docs/phase19/specs.md §3):
  * probe batch = 4 pairs:
      - layout05 three `a kitchen cabinet run` objects pairwise (3 bleed pairs);
      - layout02 control pair cooktop_and_hood <-> rear_base_cabinets.
  * new prompts = view-stable, object-anchored positive phrases (stable
    appliance anchors, no negation, no image direction words), 1 per object;
  * variable criterion: new-vs-old masks 3D point-cloud IoU < 0.9 OR
    non-empty view count changes >= 2, AND at least one of the pair's three
    gates (bleed / cross-view consistency / recall) improves;
  * unresponsive criterion: per-view old-vs-new mask IoU >= 0.99 for every
    view (output unchanged) -> sam3_unresponsive -> branch B.

Local SAM3 GPU inference only (same checkpoint/worker as the pipeline);
no LLM/model API calls.  Evaluation-side metrics only.
"""

from __future__ import annotations

import argparse
import itertools
import shutil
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
    OFF_ARM, P0_OUT, P2_ROOT, SCENES, VOXEL_M, backproject_masks,
    gt_depths, gt_views, load_sam_masks, now, plan_map, read_json,
    voxel_keys, voxel_overlap, write_json,
)

SAM3_CHECKPOINT = Path("/mnt/E/pixel2sim/models/sam3/sam3.pt")
CONFIDENCE = 0.5
CHANGE_CLOUD_IOU = 0.90
CHANGE_VIEW_DELTA = 2
UNRESPONSIVE_VIEW_IOU = 0.99
CROSSVIEW_CONSISTENCY_MIN = 0.80
MAX_PROJ_POINTS = 20000
PROBE_PAIRS = [
    ("robocasa_layout05_style05", "range_side_cabinet_run",
     "return_cabinet_run"),
    ("robocasa_layout05_style05", "range_side_cabinet_run",
     "sink_side_cabinet_run"),
    ("robocasa_layout05_style05", "return_cabinet_run",
     "sink_side_cabinet_run"),
    ("robocasa_layout02_style01", "cooktop_and_hood", "rear_base_cabinets"),
]
# Prompts written under the frozen principles (view-stable, object-anchored
# positive phrase, stable appliance anchor, no negation, no image direction
# words).  Local SAM3 text-prompt responsiveness was probed over the 16
# runtime RGB views: the literal design examples ("the cabinet run under the
# kitchen sink" / "the cabinet run beside the kitchen range" / coffee-machine
# anchors) produced zero masks on all 16 views with the frozen SAM3
# checkpoint at confidence 0.5; the final wordings below are principle-
# compliant and yield non-empty masks in 9-11 of 16 views (runtime-verifiable
# anchors: kitchen sink, light countertop beside range, blue countertop next
# to range; see anchor_runtime_check).
NEW_PROMPTS = {
    "robocasa_layout05_style05::sink_side_cabinet_run":
        "the sink cabinet run",
    "robocasa_layout05_style05::range_side_cabinet_run":
        "the cabinet run with the light countertop beside the range",
    "robocasa_layout05_style05::return_cabinet_run":
        "cabinets under the blue countertop next to the kitchen range",
    # layout02 control pair
    "robocasa_layout02_style01::cooktop_and_hood":
        "the cooktop beneath the wall-mounted range hood on the rear countertop",
    "robocasa_layout02_style01::rear_base_cabinets":
        "cabinets under the rear countertop",
}


def _view_images(scene: str) -> dict[str, Path]:
    rgb_dir = P2_ROOT / scene / "runtime_input" / "rgb"
    return {p.stem: p for p in sorted(rgb_dir.glob("*.png"))}


def _run_sam3_probe(work_out: Path) -> dict[str, Any]:
    """Run local SAM3 for all probe objects/views via the pipeline worker."""
    from p2s.perception.workers import run_sam3
    from tools.phase19.common import alignment
    del alignment  # unused (silence linters)

    needed: list[tuple[str, str, str]] = []
    seen = set()
    for scene, a, b in PROBE_PAIRS:
        for oid in (a, b):
            key = (scene, oid)
            if key in seen:
                continue
            seen.add(key)
            prompt = NEW_PROMPTS[f"{scene}::{oid}"]
            for vname, path in _view_images(scene).items():
                needed.append((scene, oid, vname))
    views_req = []
    for scene, oid, vname in needed:
        img = P2_ROOT / scene / "runtime_input" / "rgb" / f"{vname}.png"
        views_req.append({
            "name": f"{scene}__{oid}__{vname}",
            "image": str(img.resolve()),
            "object_prompt": NEW_PROMPTS[f"{scene}::{oid}"],
            "part_prompts": {}, "box_prompt": None,
            "combined": False, "union_prompts": None, "part_boxes": {},
        })
    if work_out.exists():
        shutil.rmtree(work_out)
    work_out.mkdir(parents=True, exist_ok=True)
    from p2s.gpu_lock import gpu_serial
    t0 = time.monotonic()
    with gpu_serial("p19_prompt_sensitivity"):
        result = run_sam3({
            "checkpoint": str(SAM3_CHECKPOINT),
            "device": "cuda",
            "confidence": CONFIDENCE,
            "out": str(work_out),
            "views": views_req,
        }, timeout=2400.0)
    wall = time.monotonic() - t0
    return {"wall_seconds": round(wall, 2), "n_view_requests": len(views_req),
            "worker_result": result}


def _new_masks(work_out: Path, scene: str, oid: str,
               view_names: list[str]) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    for vname in view_names:
        p = work_out / f"{scene}__{oid}__{vname}" / "object.npy"
        if p.exists():
            out[vname] = np.load(p).astype(bool)
    return out


def _per_view_iou(a: dict[str, np.ndarray], b: dict[str, np.ndarray],
                  views: list[str]) -> dict[str, float]:
    out = {}
    for v in views:
        ma = a.get(v)
        mb = b.get(v)
        if ma is None and mb is None:
            out[v] = 1.0
            continue
        if ma is None:
            ma = np.zeros_like(mb, dtype=bool)
        if mb is None:
            mb = np.zeros_like(ma, dtype=bool)
        inter = int((ma & mb).sum())
        union = int((ma | mb).sum())
        out[v] = 1.0 if union == 0 else float(inter / union)
    return out


def _reprojection_consistency(masks: dict[str, np.ndarray],
                              depths: dict[str, np.ndarray],
                              views: dict[str, dict[str, Any]]
                              ) -> dict[str, Any]:
    """Occlusion-aware reprojection precision across views (F1 gate (b)).

    Instrument correction A5 (design ruling 2026-12-28; bug fix, threshold
    unchanged): visibility gate |z - depth_B(pi)| <= 0.03 m; denominator =
    visible projected points (>=32 per ordered pair); numerator = visible
    points landing inside mask(B); per-object value = median over ordered
    pairs.
    """
    per_view_pts = backproject_masks(masks, depths, views)
    names = sorted(per_view_pts)
    vals: list[float] = []
    for a in names:
        pts = per_view_pts[a]
        if len(pts) > MAX_PROJ_POINTS:
            stride = int(np.ceil(len(pts) / MAX_PROJ_POINTS))
            pts = pts[::stride]
        for b in names:
            if b == a:
                continue
            vb = views.get(b)
            mb = masks.get(b)
            db = depths.get(b)
            if vb is None or mb is None or db is None:
                continue
            mb_a = np.asarray(mb, dtype=bool)
            db_a = np.asarray(db, dtype=np.float64)
            if mb_a.shape != db_a.shape:
                continue
            h, w = mb_a.shape
            k = np.asarray(vb["K"], dtype=float)
            t = np.asarray(vb["T_world_to_cam"], dtype=float)
            cam = pts @ t[:3, :3].T + t[:3, 3]
            z = cam[:, 2]
            ok = z > 1e-6
            if not ok.any():
                continue
            u = k[0, 0] * cam[:, 0] / np.where(ok, z, 1.0) + k[0, 2]
            v = k[1, 1] * cam[:, 1] / np.where(ok, z, 1.0) + k[1, 2]
            ui = np.floor(u).astype(int)
            vi = np.floor(v).astype(int)
            inb = ok & (ui >= 0) & (ui < w) & (vi >= 0) & (vi < h)
            if not inb.any():
                continue
            zf = z[inb]
            ui_f = ui[inb]
            vi_f = vi[inb]
            dvals = db_a[vi_f, ui_f]
            visible = (np.isfinite(dvals) & (dvals > 1e-6)
                       & (np.abs(zf - dvals) <= 0.03))
            denom = int(visible.sum())
            if denom < 32:
                continue
            hit = mb_a[vi_f[visible], ui_f[visible]]
            vals.append(float(int(hit.sum()) / denom))
    if not vals:
        return {"median": None, "n_view_pairs": 0}
    return {"median": float(np.median(vals)), "n_view_pairs": len(vals),
            "p25": float(np.percentile(vals, 25)),
            "p75": float(np.percentile(vals, 75)),
            "min": float(min(vals)), "max": float(max(vals))}


def _object_metrics(scene: str, oid: str, old_masks: dict[str, np.ndarray],
                    new_masks: dict[str, np.ndarray],
                    depths: dict[str, np.ndarray],
                    views: dict[str, dict[str, Any]],
                    view_names: list[str]) -> dict[str, Any]:
    old_pts_by_view = backproject_masks(old_masks, depths, views)
    new_pts_by_view = backproject_masks(new_masks, depths, views)
    old_pts = (np.concatenate(list(old_pts_by_view.values()), axis=0)
               if old_pts_by_view else np.zeros((0, 3)))
    new_pts = (np.concatenate(list(new_pts_by_view.values()), axis=0)
               if new_pts_by_view else np.zeros((0, 3)))
    old_vox = voxel_keys(old_pts, VOXEL_M)
    new_vox = voxel_keys(new_pts, VOXEL_M)
    ov = voxel_overlap(old_vox, new_vox)
    pv_iou = _per_view_iou(old_masks, new_masks, view_names)
    old_ne = sum(1 for m in old_masks.values() if bool(m.any()))
    new_ne = sum(1 for m in new_masks.values() if bool(m.any()))
    old_cv = _reprojection_consistency(old_masks, depths, views)
    new_cv = _reprojection_consistency(new_masks, depths, views)
    return {
        "old_nonempty_views": int(old_ne),
        "new_nonempty_views": int(new_ne),
        "nonempty_view_delta": int(new_ne - old_ne),
        "old_visible_points": int(len(old_pts)),
        "new_visible_points": int(len(new_pts)),
        "old_cloud_voxels": int(len(old_vox)),
        "new_cloud_voxels": int(len(new_vox)),
        "cloud_iou_old_vs_new": float(ov["iou"]),
        "containment_old_vs_new": float(ov["containment"]),
        "per_view_mask_iou": {
            "min": float(min(pv_iou.values())) if pv_iou else None,
            "median": float(np.median(list(pv_iou.values()))) if pv_iou else None,
            "max": float(max(pv_iou.values())) if pv_iou else None,
            "n_views": len(pv_iou),
            "all_ge_unresponsive_threshold": bool(
                pv_iou and all(v >= UNRESPONSIVE_VIEW_IOU
                               for v in pv_iou.values())),
            "per_view": pv_iou,
        },
        "cross_view_consistency_old": old_cv,
        "cross_view_consistency_new": new_cv,
        "recall_gate": {
            "nonempty_views_not_decreased": bool(new_ne >= old_ne),
            "visible_points_not_decreased": bool(len(new_pts) >= len(old_pts)),
            "passed": bool(new_ne >= old_ne and len(new_pts) >= len(old_pts)),
            "improved": bool(new_ne > old_ne or len(new_pts) > len(old_pts)),
        },
        "changed": {
            "cloud_iou_below_0p9": bool(ov["iou"] < CHANGE_CLOUD_IOU),
            "nonempty_view_delta_ge_2": bool(abs(new_ne - old_ne)
                                             >= CHANGE_VIEW_DELTA),
            "variable": bool(ov["iou"] < CHANGE_CLOUD_IOU
                             or abs(new_ne - old_ne) >= CHANGE_VIEW_DELTA),
        },
        "_old_pts_by_view": old_pts_by_view,
        "_new_pts_by_view": new_pts_by_view,
        "_old_masks": old_masks,
        "_new_masks": new_masks,
    }


def compute(out_path: Path | None = None,
            work_dir: Path | None = None,
            reuse_masks: bool = False) -> dict[str, Any]:
    work_root = (work_dir or (P0_OUT / "prompt_sensitivity_work"))
    work_out = work_root / "sam3_out"
    started = now()
    if reuse_masks:
        prev = read_json(out_path) if out_path else {}
        prev_sam = prev.get("sam3_run") or {}
        sam = {"wall_seconds": prev_sam.get("wall_seconds"),
               "n_view_requests": prev_sam.get("n_view_requests"),
               "worker_result": {"ok": True},
               "reused_masks": True}
    else:
        sam = _run_sam3_probe(work_out)

    pair_rows: list[dict[str, Any]] = []
    obj_rows: list[dict[str, Any]] = []
    for scene, a, b in PROBE_PAIRS:
        depths = gt_depths(scene)
        views = gt_views(scene)
        view_names = sorted(set(views) & set(depths))
        pmap = plan_map(scene)
        old_a = load_sam_masks(scene, a, OFF_ARM)
        old_b = load_sam_masks(scene, b, OFF_ARM)
        new_a = _new_masks(work_out, scene, a, view_names)
        new_b = _new_masks(work_out, scene, b, view_names)
        ma = _object_metrics(scene, a, old_a, new_a, depths, views, view_names)
        mb = _object_metrics(scene, b, old_b, new_b, depths, views, view_names)
        # pair-level old/new 2cm voxel IoU and containment
        def _flat(per_view: dict[str, np.ndarray]) -> np.ndarray:
            vals = [p for p in per_view.values() if len(p)]
            return np.concatenate(vals, axis=0) if vals else np.zeros((0, 3))

        def _pair_iou(oa: dict, ob: dict) -> dict[str, Any]:
            va = voxel_keys(_flat(oa), VOXEL_M)
            vb = voxel_keys(_flat(ob), VOXEL_M)
            return voxel_overlap(va, vb)
        old_pi = _pair_iou(ma["_old_pts_by_view"], mb["_old_pts_by_view"])
        new_pi = _pair_iou(ma["_new_pts_by_view"], mb["_new_pts_by_view"])
        # gate improvements are only credited when both new masks are non-empty
        valid_bleed = bool(ma["new_visible_points"] > 0
                           and mb["new_visible_points"] > 0)
        bleed_improved = bool(valid_bleed
                              and new_pi["iou"] < old_pi["iou"] - 1e-9)
        cv_ok = all(
            m["cross_view_consistency_old"]["median"] is not None
            and m["cross_view_consistency_new"]["median"] is not None
            for m in (ma, mb))
        cv_old = [m["cross_view_consistency_old"]["median"]
                  for m in (ma, mb) if m["cross_view_consistency_old"]["median"]
                  is not None]
        cv_new = [m["cross_view_consistency_new"]["median"]
                  for m in (ma, mb) if m["cross_view_consistency_new"]["median"]
                  is not None]
        crossview_improved = bool(
            cv_ok and float(np.mean(cv_new)) > float(np.mean(cv_old)) + 1e-9)
        recall_improved = bool(ma["recall_gate"]["improved"]
                               or mb["recall_gate"]["improved"])
        any_gate_improved = bool(bleed_improved or crossview_improved
                                 or recall_improved)
        any_changed = bool(ma["changed"]["variable"]
                           or mb["changed"]["variable"])
        any_unresponsive_object = bool(
            ma["per_view_mask_iou"]["all_ge_unresponsive_threshold"]
            and mb["per_view_mask_iou"]["all_ge_unresponsive_threshold"])
        pair_empty = bool(ma["new_nonempty_views"] == 0
                          or mb["new_nonempty_views"] == 0)
        pair_recall_pass = bool(ma["recall_gate"]["passed"]
                                and mb["recall_gate"]["passed"])
        bleed_worse = bool(valid_bleed
                           and new_pi["iou"] > old_pi["iou"] + 1e-9)
        cv_worse = bool(cv_ok and float(np.mean(cv_new))
                        < float(np.mean(cv_old)) - 1e-9)
        degraded = bool(pair_empty or not pair_recall_pass or bleed_worse
                        or cv_worse)
        for oid, m in ((a, ma), (b, mb)):
            clean = {k: v for k, v in m.items()
                     if not k.startswith("_")}
            obj_rows.append({
                "scene_id": scene, "object_id": oid,
                "old_prompt": (pmap.get(oid) or {}).get("segmentation_prompt"),
                "new_prompt": NEW_PROMPTS[f"{scene}::{oid}"],
                **clean,
            })
        pair_rows.append({
            "scene_id": scene,
            "pair": [a, b],
            "pair_type": ("control_no_bleed" if scene.endswith("layout02_style01")
                          else "bleed_hotspot"),
            "old_prompt_a": (pmap.get(a) or {}).get("segmentation_prompt"),
            "old_prompt_b": (pmap.get(b) or {}).get("segmentation_prompt"),
            "new_prompt_a": NEW_PROMPTS[f"{scene}::{a}"],
            "new_prompt_b": NEW_PROMPTS[f"{scene}::{b}"],
            "old_pair_voxel_iou": old_pi["iou"],
            "new_pair_voxel_iou": new_pi["iou"],
            "old_pair_containment": old_pi["containment"],
            "new_pair_containment": new_pi["containment"],
            "bleed_gate_improved": bleed_improved,
            "cross_view_consistency_old": cv_old,
            "cross_view_consistency_new": cv_new,
            "cross_view_consistency_improved": crossview_improved,
            "recall_gate_improved": recall_improved,
            "any_gate_improved": any_gate_improved,
            "valid_bleed_gate": valid_bleed,
            "any_object_changed": any_changed,
            "sam3_unresponsive_on_pair": any_unresponsive_object,
            "variable_and_gate_improved": bool(any_changed
                                               and any_gate_improved),
            "degraded": degraded,
            "degradation_reasons": {
                "empty_new_mask": pair_empty,
                "recall_gate_failed": not pair_recall_pass,
                "bleed_worse": bleed_worse,
                "cross_view_worse": cv_worse,
            },
            "object_metrics": {
                a: {k: v for k, v in ma.items() if not k.startswith("_")},
                b: {k: v for k, v in mb.items() if not k.startswith("_")},
            },
        })
        del ma, mb

    bleed_pair_rows = [r for r in pair_rows if r["pair_type"] == "bleed_hotspot"]
    control_rows = [r for r in pair_rows if r["pair_type"] == "control_no_bleed"]
    all_unresponsive = all(r["sam3_unresponsive_on_pair"] for r in pair_rows)
    responsive = any(r["any_object_changed"] for r in pair_rows)
    payload = {
        "stage": "phase19_p0_prompt_sensitivity",
        "generated_at": started,
        "diagnostic_note": (
            "Local SAM3 spatial-prompt probe (zero LLM calls); evaluation-"
            "side metrics only; new prompts are handwritten object-anchored "
            "positive phrases for the P0 sensitivity probe, not P1 output."),
        "inputs": {
            "off_arm_masks": str(OFF_ARM),
            "sam3_checkpoint": str(SAM3_CHECKPOINT),
            "confidence": CONFIDENCE,
            "gpu_serial": True,
        },
        "params": {
            "change_cloud_iou": CHANGE_CLOUD_IOU,
            "change_view_delta": CHANGE_VIEW_DELTA,
            "unresponsive_view_iou": UNRESPONSIVE_VIEW_IOU,
            "crossview_consistency_min": CROSSVIEW_CONSISTENCY_MIN,
            "voxel_m": VOXEL_M,
            "max_proj_points": MAX_PROJ_POINTS,
        },
        "anchor_runtime_check": {
            "method": "manual inspection of runtime RGB 16 views + GT-free "
                      "plan descriptions",
            "layout05_sink": "kitchen sink and cabinets below it visible in "
                             "orbit00/orbit05/orbit11 (sink-side left wall)",
            "layout05_range": "kitchen range with the light countertop "
                              "beside it visible in orbit05/orbit06/orbit07",
            "layout05_blue_countertop": "blue/purple countertop right of the "
                                        "kitchen range visible in "
                                        "orbit05/orbit07",
            "layout02_rear_countertop": "rear countertop with wall-mounted "
                                        "range hood/cooktop above the base "
                                        "cabinets visible in orbit04/orbit08",
        },
        "prompt_design_notes": {
            "principles": "view-stable, object-anchored positive phrase; "
                          "stable appliance anchor; no negation; no image "
                          "direction words",
            "prompt_rule_v2": (
                "phrase-first (<= 8 words), visible attribute + stable "
                "appliance anchor, avoid long compound spatial clauses; "
                "negation and image direction words forbidden"),
            "positioning": (
                "These responsive wordings are in-sample schema validation "
                "samples (proving SAM3 responds to short visible-attribute + "
                "anchor phrases and not to long compound spatial clauses); "
                "they are NOT the P1 prompt set. P1 prompts are generated by "
                "the planning call under the frozen principles and evaluated "
                "on the full two-state benchmark."),
            "responsiveness_iteration": (
                "The literal example phrasings ('the cabinet run under the "
                "kitchen sink', 'the cabinet run beside the kitchen range', "
                "coffee-machine-anchored return run) returned zero masks on "
                "all 16 runtime views with the frozen SAM3 checkpoint at "
                "confidence 0.5. Short principle-compliant wordings were "
                "probed locally over the 16 views; final sample prompts yield "
                "non-empty masks in 9-11/16 views (layout05) and 4/9 views "
                "(layout02 control)."),
            "final_prompts": dict(NEW_PROMPTS),
            "note": ("prompt wording selection is an in-sample schema "
                     "validation for P0-5; no threshold/gate change"),
        },
        "sam3_run": {
            "wall_seconds": sam["wall_seconds"],
            "n_view_requests": sam["n_view_requests"],
            "worker_ok": bool(sam["worker_result"].get("ok")),
            "work_dir": str(work_out),
            "reused_masks_metrics_only": bool(sam.get("reused_masks")),
        },
        "instrument_correction_A5": {
            "applied": True,
            "definition": "consistency(A->B) = visible projected points "
                          "(|z-depth_B|<=0.03m) landing inside mask(B) / "
                          "visible projected points; median over ordered "
                          "pairs with denominator>=32",
            "note": "design ruling 2026-12-28; bug fix, threshold unchanged",
        },
        "summary": {
            "n_pairs": len(pair_rows),
            "n_bleed_pairs_probed": len(bleed_pair_rows),
            "n_control_pairs_probed": len(control_rows),
            "responsive": responsive,
            "all_unresponsive": all_unresponsive,
            "sam3_unresponsive": bool(all_unresponsive),
            "variable_pairs": sum(1 for r in pair_rows
                                  if r["any_object_changed"]),
            "variable_and_gate_improved_pairs": sum(
                1 for r in pair_rows if r["variable_and_gate_improved"]),
            "bleed_pairs_with_gate_improvement": sum(
                1 for r in bleed_pair_rows if r["any_gate_improved"]),
            "control_pairs_degraded": [
                r["pair"] for r in control_rows if r["degraded"]],
            "control_pairs_detail": [
                {"pair": r["pair"],
                 "bleed_gate_improved": r["bleed_gate_improved"],
                 "cross_view_consistency_improved":
                     r["cross_view_consistency_improved"],
                 "recall_gate_improved": r["recall_gate_improved"],
                 "degraded": r["degraded"]}
                for r in control_rows],
            "branch_B_signal": bool(all_unresponsive),
            "branch_A_probe_condition": bool(
                responsive and not all_unresponsive
                and any(r["variable_and_gate_improved"] for r in pair_rows)),
        },
        "pairs": pair_rows,
        "objects": obj_rows,
    }
    if out_path:
        write_json(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(P0_OUT / "prompt_sensitivity.json"))
    parser.add_argument("--work-dir",
                        default=str(P0_OUT / "prompt_sensitivity_work"))
    parser.add_argument("--reuse-masks", action="store_true",
                        help="recompute metrics from stored SAM3 masks only")
    args = parser.parse_args(argv)
    payload = compute(Path(args.out), Path(args.work_dir),
                      reuse_masks=bool(args.reuse_masks))
    print(f"WROTE {args.out}")
    print("summary:", {k: v for k, v in payload["summary"].items()
                       if k not in ("control_pairs_degraded",)})
    for r in payload["pairs"]:
        print(f"  {r['scene_id'][-12:]} {r['pair']} old_iou={r['old_pair_voxel_iou']:.3f} "
              f"new_iou={r['new_pair_voxel_iou']:.3f} changed={r['any_object_changed']} "
              f"gates={r['any_gate_improved']} unresponsive="
              f"{r['sam3_unresponsive_on_pair']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
