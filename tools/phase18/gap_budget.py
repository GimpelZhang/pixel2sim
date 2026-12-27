"""Gap budget: four-arm decomposition of the Obj gap (Phase 18 follow-up, zero calls).

Arm 1  gt_simple      : GT visible masks + simple robust box  -> identity eval
                        (evidence ceiling; comparable to the 69/90 estimate)
Arm 2  sam_simple_gt  : runtime SAM masks + GT depth/cameras   -> frozen assignment
                        (isolates the mask term given perfect depth/cameras)
Arm 3  sam_simple_rt  : runtime SAM masks + runtime depth/cameras + Umeyama
                        -> frozen assignment (realistic minimal chain)
Chain distortion      : oracle facts box (P12 chain on GT masks) vs arm-1 box

Usage:
  tools/run.sh python tools/phase18/gap_budget.py \\
      --out /mnt/E/pixel2sim/runs_p18/p0/gap_budget.json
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

from tools.phase17.identity_binding_audit import (  # noqa: E402
    GT_ROOT,
    GT_DEPTH_CACHE,
)
from tools.phase14.entity_eval import _alignment  # noqa: E402
from tools.phase8.gap_closure_eval import (  # noqa: E402
    assign_predictions_to_gt,
    transform_box,
)

BASE = Path("/mnt/E/pixel2sim")
OFF_ARM = BASE / "runs_p17/p0/off_arm_repaired"
P2_ROOT = BASE / "runs_p8/p2"          # runtime_input source (same as frozen eval)
ORACLE = BASE / "runs_p13/p4"
SCENES = [
    "robocasa_layout02_style01", "robocasa_layout03_style01",
    "robocasa_layout04_style03", "robocasa_layout05_style05",
    "robocasa_layout06_style01", "robocasa_layout07_style07",
    "robocasa_layout08_style01", "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]
POINT_LOW_PCT = 5.0
POINT_HIGH_PCT = 95.0
OBJ_MIN_TOL_M = 0.10
SIZE_FRACTION = 0.25


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _robust_box(points: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    if points is None or len(points) < 32:
        return None
    lo = np.percentile(points, POINT_LOW_PCT, axis=0)
    hi = np.percentile(points, POINT_HIGH_PCT, axis=0)
    return lo, hi


def _tol(gt_row: dict[str, Any]) -> float:
    lo = np.asarray(gt_row["bbox_min"], dtype=float)
    hi = np.asarray(gt_row["bbox_max"], dtype=float)
    diag = float(np.linalg.norm(hi - lo))
    return max(SIZE_FRACTION * diag, OBJ_MIN_TOL_M)


def _gt_center(gt_row: dict[str, Any]) -> np.ndarray:
    lo = np.asarray(gt_row["bbox_min"], dtype=float)
    hi = np.asarray(gt_row["bbox_max"], dtype=float)
    return (lo + hi) / 2.0


def _backproject(mask: np.ndarray, depth: np.ndarray,
                 view: dict[str, Any]) -> np.ndarray:
    """Mask & depth pixels -> runtime-frame points (pinhole, world->cam T)."""
    import numpy as _np
    valid = mask.astype(bool) & np.isfinite(depth) & (depth > 1e-6)
    ys, xs = np.nonzero(valid)
    if len(ys) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    d = depth[ys, xs].astype(np.float64)
    K = np.asarray(view["K"], dtype=np.float64)
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    u = (xs + 0.5 - cx) / fx * d
    v = (ys + 0.5 - cy) / fy * d
    pts_cam = np.stack([u, v, d], axis=1)
    T = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    R = T[:3, :3]
    t = T[:3, 3]
    pts_world = (R.T @ (pts_cam - t).T).T
    return pts_world


def _views(cameras: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(v["name"]): v for v in cameras.get("views") or []}


def compute(out_path: Path | None = None) -> dict[str, Any]:
    arm1_pass = 0
    gt_total = 0
    arm1_rows: list[dict[str, Any]] = []
    arms_pred: dict[str, dict[str, dict[str, Any]]] = {
        "sam_simple_gt": {}, "sam_simple_rt": {}}
    arms_plan: dict[str, dict[str, Any]] = {}
    chain_rows: list[dict[str, Any]] = []

    for scene in SCENES:
        print(f"[gap] {scene}", flush=True)
        gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get("objects") or []
        gt_by_id = {str(o["id"]): o for o in gt_objects}
        run_dir = OFF_ARM / scene
        plan = _read(run_dir / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        arms_plan.update({f"{scene}::{k}": v for k, v in plan_map.items()})
        alignment = _alignment(scene)

        # ---- Arm 1: GT visible masks + simple box (evidence ceiling) ----
        sys.path.insert(0, str(REPO_ROOT))
        from tools.phase17.identity_binding_audit import _gt_masks_for_scene
        gt_masks, gt_points = _gt_masks_for_scene(scene)
        oracle_facts_dir = (ORACLE / "oracle_p1" / scene / "objects")
        for gt in gt_objects:
            gid = str(gt["id"])
            gt_total += 1
            gc = _gt_center(gt)
            tol = _tol(gt)
            pts_list = [p for p in (gt_points.get(gid) or {}).values() if len(p)]
            pts = (np.concatenate(pts_list, axis=0) if pts_list
                   else np.zeros((0, 3)))
            box = _robust_box(pts)
            c1 = (box[0] + box[1]) / 2.0 if box else None
            err1 = (float(np.linalg.norm(c1 - gc)) if c1 is not None else None)
            pass1 = bool(err1 is not None and err1 <= tol)
            if pass1:
                arm1_pass += 1
            arm1_rows.append({"scene_id": scene, "gt_id": gid,
                              "center_error_m": err1, "tol_m": tol,
                              "passed": pass1, "n_points": int(len(pts))})
            # ---- chain distortion: oracle facts box vs arm-1 box ----
            facts_path = oracle_facts_dir / gid / "facts.json"
            if box is not None and facts_path.exists():
                fb = (_read(facts_path) or {}).get("bbox") or {}
                if fb.get("min") is not None and fb.get("max") is not None:
                    f_lo = np.asarray(fb["min"], dtype=float)
                    f_hi = np.asarray(fb["max"], dtype=float)
                    # oracle facts live in the runtime frame: align to GT first
                    tb = transform_box({"min": f_lo.tolist(),
                                        "max": f_hi.tolist()}, alignment)
                    fc = np.asarray(tb["center"], dtype=float)
                    chain_rows.append({
                        "scene_id": scene, "gt_id": gid,
                        "simple_center": c1.tolist(), "chain_center": fc.tolist(),
                        "chain_minus_simple_m": float(np.linalg.norm(fc - c1)),
                        "chain_err_vs_gt_m": float(np.linalg.norm(fc - gc)),
                        "simple_err_vs_gt_m": err1,
                        "tol_m": tol,
                        "simple_pass": pass1,
                        "chain_pass": bool(np.linalg.norm(fc - gc) <= tol),
                    })

        # ---- Arms 2/3: runtime SAM masks -> simple box -> frozen assignment ----
        rt_cameras = _read(P2_ROOT / scene / "runtime_input" / "cameras.json")
        rt_views = _views(rt_cameras)
        gt_cameras = _read(GT_ROOT / scene / "cameras.json")
        gt_views = _views(gt_cameras)
        for oid in plan_map:
            obj_dir = run_dir / "objects" / oid
            mask_dir = obj_dir / "evidence" / "mask"
            depth_dir = obj_dir / "evidence" / "depth"
            if not mask_dir.is_dir() or not depth_dir.is_dir():
                continue
            pts_rt: list[np.ndarray] = []
            pts_gt: list[np.ndarray] = []
            for mp in sorted(mask_dir.glob("*.npy")):
                vname = mp.stem
                dp = depth_dir / f"{vname}.npy"
                if not dp.exists():
                    continue
                mask = np.load(mp)
                depth = np.load(dp)
                rv = rt_views.get(vname)
                gv = gt_views.get(vname)
                if rv is not None:
                    p = _backproject(mask, depth, rv)
                    if len(p):
                        pts_rt.append(p)
                if gv is not None:
                    gdp = GT_DEPTH_CACHE / scene / f"{vname}.npy"
                    if gdp.exists():
                        p = _backproject(mask, np.load(gdp), gv)  # GT depth+cam
                        if len(p):
                            pts_gt.append(p)
            if pts_rt:
                box = _robust_box(np.concatenate(pts_rt, axis=0))
                if box is not None:
                    center = (box[0] + box[1]) / 2.0
                    tb = transform_box({"min": box[0].tolist(),
                                        "max": box[1].tolist()}, alignment)
                    arms_pred["sam_simple_rt"][oid] = {
                        "center": tb["center"], "min": tb["min"], "max": tb["max"]}
            if pts_gt:
                box = _robust_box(np.concatenate(pts_gt, axis=0))
                if box is not None:
                    arms_pred["sam_simple_gt"][oid] = {
                        "center": ((box[0] + box[1]) / 2.0).tolist(),
                        "min": box[0].tolist(), "max": box[1].tolist()}

        for arm, preds in arms_pred.items():
            pass  # aggregated after scene loop via per-scene eval below
        # per-scene assignment for arms 2/3 (predictions are per-scene; clear
        # after evaluation so same-named objects in other scenes cannot leak in)
        for arm in ("sam_simple_gt", "sam_simple_rt"):
            preds = {k: arms_pred[arm].pop(k) for k in list(arms_pred[arm])
                     if k in plan_map}
            if not preds:
                continue
            plan_sc = {k: plan_map[k] for k in preds}
            assignment = assign_predictions_to_gt(
                gt_objects, preds, plan_sc, version="semantic_v2")
            merged = assignment["merged"]
            passed = 0
            for gt in gt_objects:
                gid = str(gt["id"])
                row = merged.get(gid)
                if row and row.get("center") is not None:
                    gc = _gt_center(gt)
                    c = np.asarray(row["center"], dtype=float)
                    if float(np.linalg.norm(c - gc)) <= _tol(gt):
                        passed += 1
            arms_pred.setdefault(f"__counts__{arm}", {})[scene] = {
                "passed": passed, "gt_total": len(gt_objects),
                "n_pred": len(preds)}

    counts = {}
    for arm in ("sam_simple_gt", "sam_simple_rt"):
        per = arms_pred.get(f"__counts__{arm}", {})
        p = sum(v["passed"] for v in per.values())
        t = sum(v["gt_total"] for v in per.values())
        counts[arm] = {"passed": p, "gt_total": t,
                       "obj_at_25": (p / t if t else None),
                       "per_scene": per}
    simple_pass_chain = sum(1 for r in chain_rows if r["simple_pass"])
    chain_pass = sum(1 for r in chain_rows if r["chain_pass"])
    destroyed = sum(1 for r in chain_rows
                    if r["simple_pass"] and not r["chain_pass"])
    out = {
        "stage": "phase18_p0_gap_budget",
        "generated_at": _now(),
        "diagnostic_note": ("zero model calls; arms evaluated with the frozen "
                            "assignment (semantic_v2) and Obj@25% criterion; "
                            "evaluation-side only, nothing fed back to runtime"),
        "arm1_gt_simple": {
            "passed": arm1_pass, "gt_total": gt_total,
            "obj_at_25": (arm1_pass / gt_total if gt_total else None),
            "rows": arm1_rows},
        "arm2_sam_simple_gtframe": counts.get("sam_simple_gt"),
        "arm3_sam_simple_runtime": counts.get("sam_simple_rt"),
        "chain_distortion": {
            "n_with_oracle_facts": len(chain_rows),
            "simple_pass_among_them": simple_pass_chain,
            "chain_pass_among_them": chain_pass,
            "destroyed_by_chain": destroyed,
            "median_chain_minus_simple_m": float(np.median(
                [r["chain_minus_simple_m"] for r in chain_rows])) if chain_rows else None,
            "rows": chain_rows},
        "paper_reference": {"obj_at_25_full": 0.685},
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
    print(json.dumps({k: v for k, v in out.items() if k != "arm1_gt_simple"
                      and not isinstance(v, list)}, indent=1, ensure_ascii=False)[:1200])
    a1 = out["arm1_gt_simple"]
    print(f"arm1 GT-simple: {a1['passed']}/{a1['gt_total']} = {a1['obj_at_25']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
