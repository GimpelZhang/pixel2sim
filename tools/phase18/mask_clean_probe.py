"""Mask-cleaning probe: how much of the SAM mask term is recoverable?

Zero model calls. Deterministic cleaning of per-instance SAM masks:
  A. consensus-box crop: lift all views' mask points -> robust box (5/95 pct),
     keep only pixels whose 3-D point lies inside the box + margin; iterate 2x.
  B. per-view median-depth gate: drop pixels whose depth diverges from the
     object's cross-view median surface depth (occluder bleed).
Evaluate both configurations under the frozen assignment (semantic_v2) and
Obj@25% criterion, in the ARM2 setting (SAM masks + GT depth/cameras) and the
ARM3 setting (SAM masks + runtime depth/cameras + Umeyama).

Usage:
  tools/run.sh python tools/phase18/mask_clean_probe.py \\
      --out /mnt/E/pixel2sim/runs_p18/p0/mask_clean_probe.json
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.phase18.gap_budget import (  # noqa: E402
    BASE, GT_ROOT, P2_ROOT, OFF_ARM, GT_DEPTH_CACHE,
    OBJ_MIN_TOL_M, SIZE_FRACTION, _backproject, _read, _robust_box,
    _tol, _gt_center, _views,
)
from tools.phase14.entity_eval import _alignment  # noqa: E402
from tools.phase8.gap_closure_eval import (  # noqa: E402
    assign_predictions_to_gt, transform_box,
)

SCENES = [
    "robocasa_layout02_style01", "robocasa_layout03_style01",
    "robocasa_layout04_style03", "robocasa_layout05_style05",
    "robocasa_layout06_style01", "robocasa_layout07_style07",
    "robocasa_layout08_style01", "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
CLEAN_MARGIN_M = 0.10
CLEAN_ITERS = 2
DEPTH_GATE_SIGMA = 3.0


def _collect_points(obj_dir: Path, scene: str, mode: str,
                    rt_views: dict, gt_views: dict
                    ) -> dict[str, np.ndarray]:
    """per-view 3-D points of the object's SAM mask pixels (frame per mode)."""
    out: dict[str, np.ndarray] = {}
    mask_dir = obj_dir / "evidence" / "mask"
    depth_dir = obj_dir / "evidence" / "depth"
    if not mask_dir.is_dir() or not depth_dir.is_dir():
        return out
    for mp in sorted(mask_dir.glob("*.npy")):
        vname = mp.stem
        dp = depth_dir / f"{vname}.npy"
        if not dp.exists():
            continue
        mask = np.load(mp)
        depth = np.load(dp)
        if mode == "gtframe":
            view = gt_views.get(vname)
            gdp = GT_DEPTH_CACHE / scene / f"{vname}.npy"
            if view is None or not gdp.exists():
                continue
            depth = np.load(gdp)
        else:
            view = rt_views.get(vname)
            if view is None:
                continue
        p = _backproject(mask, depth, view)
        if len(p):
            out[vname] = p
    return out


def _consensus_clean(per_view: dict[str, np.ndarray]
                     ) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Iterative consensus-box crop (variant A)."""
    stats = {"iters": CLEAN_ITERS, "wiped_views": 0, "kept_views": 0}
    pts = {k: v.copy() for k, v in per_view.items()}
    for _ in range(CLEAN_ITERS):
        allp = [p for p in pts.values() if len(p)]
        if not allp:
            return {}, {**stats, "wiped_all": True}
        box = _robust_box(np.concatenate(allp, axis=0))
        if box is None:
            break
        lo, hi = box
        lo = lo - CLEAN_MARGIN_M
        hi = hi + CLEAN_MARGIN_M
        new: dict[str, np.ndarray] = {}
        for v, p in pts.items():
            if not len(p):
                continue
            keep = np.all((p >= lo) & (p <= hi), axis=1)
            if keep.any():
                new[v] = p[keep]
            else:
                stats["wiped_views"] += 1
        pts = new
    stats["kept_views"] = sum(1 for p in pts.values() if len(p))
    return pts, stats


def _depth_gate(per_view: dict[str, np.ndarray]) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Cross-view median-distance gate (variant B): drop points whose distance
    to the pooled median radius diverges by > 3 sigma (occluder bleed)."""
    allp = [p for p in per_view.values() if len(p)]
    if not allp:
        return {}, {"wiped_all": True}
    pooled = np.concatenate(allp, axis=0)
    c = np.median(pooled, axis=0)
    r = np.linalg.norm(pooled - c, axis=1)
    med = float(np.median(r))
    mad = float(np.median(np.abs(r - med))) + 1e-6
    stats = {"median_r": med, "mad": mad, "dropped_points": 0}
    out: dict[str, np.ndarray] = {}
    for v, p in per_view.items():
        rr = np.linalg.norm(p - c, axis=1)
        keep = np.abs(rr - med) <= DEPTH_GATE_SIGMA * 1.4826 * mad
        stats["dropped_points"] += int((~keep).sum())
        if keep.any():
            out[v] = p[keep]
    return out, stats


def _box_pred(per_view: dict[str, np.ndarray], alignment: dict, mode: str
              ) -> dict[str, Any] | None:
    allp = [p for p in per_view.values() if len(p)]
    if not allp:
        return None
    box = _robust_box(np.concatenate(allp, axis=0))
    if box is None:
        return None
    if mode == "gtframe":
        return {"center": ((box[0] + box[1]) / 2.0).tolist(),
                "min": box[0].tolist(), "max": box[1].tolist()}
    tb = transform_box({"min": box[0].tolist(), "max": box[1].tolist()}, alignment)
    return {"center": tb["center"], "min": tb["min"], "max": tb["max"]}


def _evaluate(scene: str, preds: dict[str, dict], plan_map: dict
              ) -> dict[str, Any]:
    gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
    plan_sc = {k: plan_map[k] for k in preds if k in plan_map}
    if not preds:
        return {"passed": 0, "gt_total": len(gt_objects), "n_pred": 0}
    assignment = assign_predictions_to_gt(
        gt_objects, preds, plan_sc, version="semantic_v2")
    merged = assignment["merged"]
    passed = 0
    per_gt = []
    for gt in gt_objects:
        gid = str(gt["id"])
        row = merged.get(gid)
        ok = False
        if row and row.get("center") is not None:
            gc = _gt_center(gt)
            c = np.asarray(row["center"], dtype=float)
            ok = float(np.linalg.norm(c - gc)) <= _tol(gt)
        passed += int(ok)
        per_gt.append({"gt_id": gid, "passed": ok})
    return {"passed": passed, "gt_total": len(gt_objects),
            "n_pred": len(preds), "per_gt": per_gt}


def compute(out_path: Path | None = None) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for mode, tag in (("gtframe", "arm2"), ("runtimeframe", "arm3")):
        per_variant = {"raw": {"passed": 0, "gt_total": 0},
                       "consensus_crop": {"passed": 0, "gt_total": 0},
                       "depth_gate": {"passed": 0, "gt_total": 0},
                       "both": {"passed": 0, "gt_total": 0}}
        object_rows: list[dict[str, Any]] = []
        for scene in SCENES:
            print(f"[clean] {tag} {scene}", flush=True)
            run_dir = OFF_ARM / scene
            plan = _read(run_dir / "scene" / "plan.json")
            plan_map = {str(e.get("object_id")): e
                        for e in plan.get("objects") or []}
            alignment = _alignment(scene)
            rt_views = _views(_read(P2_ROOT / scene / "runtime_input"
                                    / "cameras.json"))
            gt_views = _views(_read(GT_ROOT / scene / "cameras.json"))
            preds: dict[str, dict[str, dict]] = {
                "raw": {}, "consensus_crop": {}, "depth_gate": {}, "both": {}}
            for oid in plan_map:
                obj_dir = run_dir / "objects" / oid
                pts = _collect_points(obj_dir, scene, mode, rt_views, gt_views)
                if not pts:
                    continue
                raw_pred = _box_pred(pts, alignment, mode)
                cc_pts, cc_stats = _consensus_clean(pts)
                cc_pred = _box_pred(cc_pts, alignment, mode)
                dg_pts, dg_stats = _depth_gate(pts)
                dg_pred = _box_pred(dg_pts, alignment, mode)
                b_pts, _ = _depth_gate(cc_pts)
                b_pred = _box_pred(b_pts, alignment, mode)
                for name, pred in (("raw", raw_pred), ("consensus_crop", cc_pred),
                                   ("depth_gate", dg_pred), ("both", b_pred)):
                    if pred is not None:
                        preds[name][oid] = pred
                object_rows.append({
                    "scene_id": scene, "object_id": oid,
                    "raw_ok": raw_pred is not None,
                    "cc_ok": cc_pred is not None,
                    "cc_wiped_views": cc_stats.get("wiped_views"),
                    "cc_kept_views": cc_stats.get("kept_views"),
                    "dg_dropped_points": dg_stats.get("dropped_points"),
                    "both_ok": b_pred is not None,
                })
            for name in preds:
                r = _evaluate(scene, preds[name], plan_map)
                per_variant[name]["passed"] += r["passed"]
                per_variant[name]["gt_total"] += r["gt_total"]
        summary = {}
        for name, agg in per_variant.items():
            t = agg["gt_total"] or 1
            summary[name] = {"passed": agg["passed"], "gt_total": agg["gt_total"],
                             "obj_at_25": agg["passed"] / t}
        results[tag] = {"mode": mode, "summary": summary,
                        "n_objects": len(object_rows), "objects": object_rows}
    out = {
        "stage": "phase18_p0_mask_clean_probe",
        "generated_at": _dt.datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "diagnostic_note": ("zero model calls; deterministic mask cleaning; "
                            "frozen assignment + Obj@25%; evaluation-side only"),
        "params": {"clean_margin_m": CLEAN_MARGIN_M,
                   "clean_iters": CLEAN_ITERS,
                   "depth_gate_sigma": DEPTH_GATE_SIGMA},
        "results": results,
    }
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    out = compute(args.out)
    for tag, res in out["results"].items():
        s = res["summary"]
        print(f"[{tag}] raw {s['raw']['obj_at_25']:.4f} -> "
              f"consensus {s['consensus_crop']['obj_at_25']:.4f} | "
              f"depth_gate {s['depth_gate']['obj_at_25']:.4f} | "
              f"both {s['both']['obj_at_25']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
