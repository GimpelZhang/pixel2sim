#!/usr/bin/env python3
"""Phase 11 P0: measurement-precision decomposition + adjacency-offset baseline.

Goal: re-decompose the Phase 10 "measurement residual 77.7%" lever into finer
sources for the 57/90 matched objects, using runtime evidence only (GT is read
on the evaluation side for attribution, never fed to a runtime algorithm):

  * prior clipping / P10 measurement-evidence upgrade shift (facts.remeasure)
  * P10 P1 deterministic refit shift (facts.placement_refine)
  * multi-view centre / size inconsistency (per-view mask+depth backprojection
    clusters, same robust box convention as ``box_refit``)
  * depth-noise proxy (median absolute local depth residual inside mask)
  * mask-boundary/outlier proxy (tail fraction beyond robust 2-98 percentiles
    and rejected implausible views)
  * box-fitting ill-posedness (flatness, view count, clipping)
  * entity-scale mismatch (GT diagonal vs measured diagonal ratio; semantic
    assignment keeps the frozen E.3.3 semantic_v2 instrument)

Also freezes the F3 adjacency-pair offset-error baseline: for all GT neighbor
pairs (centres within 1.5 m horizontally), the offset error is the norm of the
delivered relative offset minus the GT relative offset; the frozen F3 median
denominator is the matched adjacency pairs (both GT objects assigned).

Outputs (``/mnt/E/pixel2sim/runs_p11/p0``):
  * measure_precision.json
  * pair_offset_baseline.json

    python3 tools/phase11/measure_precision.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

import numpy as np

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
MIN_POINTS = 10
MAX_PLAUSIBLE_EXTENT_M = 3.5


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


def _robust_bbox(points: np.ndarray, *, lo_pct: float = 2.0,
                 hi_pct: float = 98.0) -> dict[str, Any]:
    lo = np.percentile(points, lo_pct, axis=0)
    hi = np.percentile(points, hi_pct, axis=0)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2.0).tolist(),
            "size": (hi - lo).tolist()}


def _nearest_cluster_stats(items: list[tuple[str, np.ndarray, dict[str, Any], int]],
                           radius: float = 0.25) -> dict[str, Any]:
    """Cluster per-view centres exactly like ``box_refit._cluster_centres``.

    Returns the dominant cluster with per-view centre and size dispersion.
    """
    if not items:
        return {"n_views": 0, "n_candidate_views": 0, "n_clusters": 0}
    remaining = list(range(len(items)))
    clusters: list[dict[str, Any]] = []
    while remaining:
        seed = items[remaining[0]][1]
        group = [i for i in remaining
                 if float(np.linalg.norm(items[i][1] - seed)) <= radius]
        remaining = [i for i in remaining if i not in group]
        by_view: dict[str, int] = {}
        for i in group:
            view = items[i][0]
            if view not in by_view or items[i][3] > items[by_view[view]][3]:
                by_view[view] = i
        chosen = list(by_view.values())
        centres = np.stack([items[i][1] for i in chosen])
        sizes = np.stack([np.asarray(items[i][2]["size"], dtype=float)
                          for i in chosen])
        center_std = np.linalg.norm(centres - centres.mean(axis=0), axis=1)
        clusters.append({
            "views": [items[i][0] for i in chosen],
            "n_views": len(chosen),
            "center": np.median(centres, axis=0).tolist(),
            "size": np.median(sizes, axis=0).tolist(),
            "center_dispersion_mean_m": float(center_std.mean()),
            "center_dispersion_max_m": float(center_std.max()),
            "size_dispersion_mean_m": float(
                np.linalg.norm(sizes - np.median(sizes, axis=0), axis=1).mean()),
        })
    clusters.sort(key=lambda c: (-c["n_views"],
                                 -float(np.mean(c["size"])),
                                 float(np.max(c["size"]))))
    top = clusters[0]
    top["n_candidate_views"] = len(items)
    top["n_clusters"] = len(clusters)
    return top


def _evidence_features(object_dir: Path, cameras: dict[str, Any]) -> dict[str, Any]:
    """Per-object multi-view evidence proxies (GT-free)."""
    from p2s.measurement.carving import backproject_view

    mask_dir = object_dir / "evidence" / "mask"
    depth_dir = object_dir / "evidence" / "depth"
    views = {str(v["name"]): v for v in cameras.get("views") or []}
    items: list[tuple[str, np.ndarray, dict[str, Any], int]] = []
    rejected_views = 0
    tail_fractions: list[float] = []
    depth_noise: list[float] = []
    n_mask_views = 0
    for name, view in sorted(views.items()):
        mask_path = mask_dir / f"{name}.npy"
        depth_path = depth_dir / f"{name}.npy"
        if not mask_path.exists() or not depth_path.exists():
            continue
        try:
            mask = np.asarray(np.load(mask_path), dtype=bool)
            depth = np.asarray(np.load(depth_path), dtype=float)
        except (OSError, ValueError):
            continue
        if mask.shape != depth.shape:
            continue
        n_mask_views += 1
        # local depth residual (3x3 median) inside the mask: depth-noise proxy
        finite = np.isfinite(depth) & (depth > 1e-6)
        if int((mask & finite).sum()) >= MIN_POINTS:
            from scipy.ndimage import median_filter

            d_med = median_filter(np.where(finite, depth, 0.0), size=3)
            resid = np.abs(depth[mask & finite] - d_med[mask & finite])
            if resid.size:
                depth_noise.append(float(np.median(resid)))
        pts = backproject_view(mask, depth, view)
        if len(pts) < MIN_POINTS:
            continue
        box = _robust_bbox(pts)
        if max(box["size"]) > MAX_PLAUSIBLE_EXTENT_M:
            rejected_views += 1
            continue
        # tail fraction: points outside the robust 2-98 percentile box
        lo = np.asarray(box["min"], dtype=float)
        hi = np.asarray(box["max"], dtype=float)
        outside = np.any((pts < lo) | (pts > hi), axis=1)
        tail_fractions.append(float(outside.mean()))
        items.append((name, np.asarray(box["center"], dtype=float), box,
                      int(len(pts))))
    cluster = _nearest_cluster_stats(items)
    return {
        "n_mask_views": n_mask_views,
        "n_valid_views": len(items),
        "rejected_views": rejected_views,
        "rejected_view_fraction": (rejected_views / n_mask_views
                                   if n_mask_views else None),
        "depth_noise_m": (float(statistics.median(depth_noise))
                          if depth_noise else None),
        "mask_boundary_tail_fraction": (float(statistics.median(tail_fractions))
                                        if tail_fractions else None),
        **cluster,
    }


def _prior_clip_shift(object_dir: Path) -> dict[str, Any]:
    facts = _read(object_dir / "facts.json")
    remeasure = facts.get("remeasure") or {}
    conf = facts.get("confidence") or {}
    prev = remeasure.get("previous_bbox") or {}
    cur = facts.get("bbox") or {}
    shift = None
    size_change = None
    if prev.get("center") is not None and cur.get("center") is not None:
        shift = float(np.linalg.norm(np.asarray(prev["center"], dtype=float)
                                     - np.asarray(cur["center"], dtype=float)))
    if prev.get("size") is not None and cur.get("size") is not None:
        size_change = float(np.linalg.norm(np.asarray(prev["size"], dtype=float)
                                           - np.asarray(cur["size"], dtype=float)))
    reasons = list(conf.get("reasons") or remeasure.get("reasons") or [])
    clipped = bool(remeasure.get("clipped")) or any("clipped" in str(r) for r in reasons)
    refit = facts.get("placement_refine") or {}
    refit_shift = None
    if refit:
        mags = []
        for entry in refit.values():
            if isinstance(entry, dict) and entry.get("delta") is not None:
                mags.append(float(np.linalg.norm(np.asarray(entry["delta"], dtype=float))))
        if mags:
            refit_shift = float(sum(mags))
    # 3D connected components note from the P9 measurement pipeline
    components = None
    for note in facts.get("notes") or []:
        if "3D components=" in str(note):
            try:
                components = int(str(note).split("3D components=")[1].split()[0])
            except (ValueError, IndexError):
                pass
    return {
        "has_previous_bbox": bool(prev),
        "prior_clip_shift_m": shift,
        "prior_clip_size_change_m": size_change,
        "prior_clipped": clipped,
        "clip_reasons": reasons,
        "refit_shift_m": refit_shift,
        "n_views_recorded": conf.get("n_views") or remeasure.get("n_views"),
        "components_3d": components,
        "source_method": (facts.get("source") or {}).get("method"),
    }


def evaluate_scene(scene: str, *, run_root: Path, scene_root: Path,
                   p2_root: Path, cache_dir: Path) -> dict[str, Any]:
    from p2s.metrics.placement import neighbor_pairs, pair_at_10cm
    from tools.phase8.gap_closure_eval import (
        _scene_alignment, assign_predictions_to_gt, predicted_object_boxes,
        transform_box)

    run_dir = run_root / scene
    scene_dir = scene_root / scene
    p2_dir = p2_root / scene
    gt_dir = scene_root / "_gt" / scene
    est_cameras = p2_dir / "runtime_input" / "cameras.json"
    if not est_cameras.exists():
        est_cameras = p2_dir / "estimated_cameras.json"
    gt_cameras = gt_dir / "cameras.json"
    cache_path = cache_dir / f"{scene}__umeyama.json"
    if cache_path.exists():
        alignment = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        alignment = _scene_alignment(est_cameras, gt_cameras, p2_dir, gt_dir,
                                     "umeyama")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(alignment, indent=2, default=float),
                              encoding="utf-8")
    cameras = _read(est_cameras)
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    gt_objects = _read(gt_dir / "gt_objects.json").get("objects") or []
    xml = run_dir / "scene" / "scene.xml"
    raw = predicted_object_boxes(xml) if xml.exists() else {}
    delivered = {oid: transform_box(box, alignment) for oid, box in raw.items()}
    measured: dict[str, dict[str, Any]] = {}
    featured: dict[str, dict[str, Any]] = {}
    for obj_dir in sorted(p for p in (run_dir / "objects").iterdir() if p.is_dir()):
        oid = obj_dir.name
        if oid not in plan_map:
            continue
        facts = _read(obj_dir / "facts.json")
        box = facts.get("bbox") or {}
        if box.get("min") is None or box.get("max") is None:
            continue
        measured[oid] = transform_box({"min": box["min"], "max": box["max"]},
                                      alignment)
        features = _prior_clip_shift(obj_dir)
        features.update(_evidence_features(obj_dir, cameras))
        featured[oid] = features
    assignment = assign_predictions_to_gt(gt_objects, delivered, plan_map,
                                          version="semantic_v2")
    assignments = assignment.get("assignments") or {}

    def merge(boxes: dict[str, dict[str, Any]], gid: str) -> dict[str, Any] | None:
        comps = [str(c) for c in (assignments.get(gid) or []) if str(c) in boxes]
        if not comps:
            return None
        lo = np.min([np.asarray(boxes[c]["min"], dtype=float) for c in comps], axis=0)
        hi = np.max([np.asarray(boxes[c]["max"], dtype=float) for c in comps], axis=0)
        return {"center": ((lo + hi) / 2.0).tolist(), "size": (hi - lo).tolist(),
                "components": comps}

    objects: list[dict[str, Any]] = []
    for row in gt_objects:
        gid = str(row["id"])
        comps = [str(c) for c in (assignments.get(gid) or [])]
        d = merge(delivered, gid)
        m = merge(measured, gid)
        if d is None or m is None:
            objects.append({"gt_id": gid, "matched": False, "components": comps,
                            "reason": "unmatched_gt" if d is None else "no_facts_box"})
            continue
        g = np.asarray(row["center"], dtype=float)
        dc = np.asarray(d["center"], dtype=float)
        mc = np.asarray(m["center"], dtype=float)
        e_total = dc - g
        e_meas = mc - g
        e_asm = dc - mc
        gt_size = np.asarray(row["bbox_max"], dtype=float) - np.asarray(
            row["bbox_min"], dtype=float)
        meas_size = np.asarray(m["size"], dtype=float)
        diag_gt = float(np.linalg.norm(gt_size))
        diag_meas = float(np.linalg.norm(meas_size))
        # aggregate per-component features (max magnitude for shifts)
        comp_feats = [featured[c] for c in m["components"] if c in featured]
        def _max_num(key):
            vals = [f.get(key) for f in comp_feats if f.get(key) is not None]
            return float(max(vals)) if vals else None
        def _median_num(key):
            vals = [f.get(key) for f in comp_feats if f.get(key) is not None]
            return float(statistics.median(vals)) if vals else None
        err_norm = float(np.linalg.norm(e_meas))
        flatness = (float(np.min(meas_size) / max(np.max(meas_size), 1e-9))
                    if meas_size.size and max(meas_size) > 0 else None)
        entry = {
            "gt_id": gid,
            "matched": True,
            "components": m["components"],
            "category": row.get("category"),
            "error_total_m": float(np.linalg.norm(e_total)),
            "error_measurement_m": err_norm,
            "error_assembly_m": float(np.linalg.norm(e_asm)),
            "error_measurement_axes_m": np.abs(e_meas).tolist(),
            "error_measurement_vertical_m": float(abs(e_meas[2])),
            "error_measurement_horizontal_m": float(
                math.hypot(float(e_meas[0]), float(e_meas[1]))),
            "signed_assembly_projection_m": (
                float(np.dot(e_asm, e_total) / max(np.linalg.norm(e_total), 1e-9))),
            "gt_diagonal_m": diag_gt,
            "measured_diagonal_m": diag_meas,
            "diagonal_ratio_gt_over_meas": (diag_gt / max(diag_meas, 1e-9)),
            "entity_scale_mismatch": bool(
                diag_gt > 2.0 * max(diag_meas, 1e-9)
                or diag_meas > 2.0 * max(diag_gt, 1e-9)),
            "size_error_m": float(np.linalg.norm(meas_size - gt_size)),
            "half_size_error_m": float(np.linalg.norm(meas_size - gt_size) / 2.0),
            "flatness": flatness,
            "ill_posed_flat": bool(flatness is not None and flatness < 0.15),
            **{
                k: _max_num(k) for k in (
                    "prior_clip_shift_m", "prior_clip_size_change_m",
                    "refit_shift_m", "center_dispersion_mean_m",
                    "center_dispersion_max_m", "size_dispersion_mean_m",
                    "depth_noise_m", "mask_boundary_tail_fraction")},
            "n_views_evidence": _max_num("n_views"),
            "n_views_recorded": _max_num("n_views_recorded"),
            "n_mask_views": _max_num("n_mask_views"),
            "rejected_view_fraction": _max_num("rejected_view_fraction"),
            "n_clusters": _max_num("n_clusters"),
            "components_3d": _max_num("components_3d"),
            "prior_clipped": any(bool(f.get("prior_clipped")) for f in comp_feats),
            "il_posed_sparse_views": bool(
                (_max_num("n_views") or 0) < 3
                or (_max_num("n_views_recorded") or 0) < 3),
            "source_methods": [f.get("source_method") for f in comp_feats],
        }
        # heuristic dominant bucket (descriptive; overlapping stats reported above)
        prior_shift = entry.get("prior_clip_shift_m") or 0.0
        disp = entry.get("center_dispersion_mean_m") or 0.0
        noise = entry.get("depth_noise_m") or 0.0
        tail = entry.get("mask_boundary_tail_fraction") or 0.0
        if entry["entity_scale_mismatch"]:
            bucket = "entity_scale_mismatch"
        elif prior_shift > max(0.25 * err_norm, 0.05) or entry["prior_clipped"]:
            bucket = "prior_clipping_or_remeasure"
        elif disp > max(0.25 * err_norm, 0.05):
            bucket = "multiview_scale_inconsistency"
        elif (noise > 0.05 or tail > 0.25):
            bucket = "mask_boundary_or_depth_noise"
        elif entry["ill_posed_flat"] or entry["il_posed_sparse_views"]:
            bucket = "box_fitting_ill_posed"
        else:
            bucket = "other_residual"
        entry["dominant_bucket_heuristic"] = bucket
        objects.append(entry)

    # ----- adjacency pair baseline (full GT neighbor pairs) ---------------
    pairs_gt = neighbor_pairs(gt_objects)
    gt_by_id = {str(r["id"]): np.asarray(r["center"], dtype=float)
                for r in gt_objects}
    deliv_centers = {}
    for row in gt_objects:
        gid = str(row["id"])
        m = merge(delivered, gid)
        if m is not None:
            deliv_centers[gid] = np.asarray(m["center"], dtype=float)
    pair_rows = []
    for a, b in pairs_gt:
        ga, gb = gt_by_id[a], gt_by_id[b]
        if a in deliv_centers and b in deliv_centers:
            err = float(np.linalg.norm((deliv_centers[a] - deliv_centers[b])
                                       - (ga - gb)))
            pair_rows.append({"pair": [a, b], "matched": True,
                              "offset_error_m": err,
                              "passed": bool(err <= 0.10)})
        else:
            pair_rows.append({"pair": [a, b], "matched": False,
                              "offset_error_m": None, "passed": False})
    matched_pairs = [p for p in pair_rows if p["matched"]]
    pair_summary = {
        "scene": scene,
        "gt_pairs_total": len(pair_rows),
        "matched_pairs": len(matched_pairs),
        "passed_pairs": sum(1 for p in pair_rows if p["passed"]),
        "pair_at_10cm": (sum(1 for p in pair_rows if p["passed"]) / len(pair_rows)
                         if pair_rows else None),
        "matched_pair_offset_error_median_m": (
            float(statistics.median(p["offset_error_m"] for p in matched_pairs))
            if matched_pairs else None),
        "matched_pair_offset_error_mean_m": (
            float(statistics.mean(p["offset_error_m"] for p in matched_pairs))
            if matched_pairs else None),
    }
    return {"scene_id": scene, "alignment": {
        "scale": alignment.get("scale"), "rms_m": alignment.get("rms_m")},
        "gt_objects": len(gt_objects),
        "matched_objects": len([o for o in objects if o.get("matched")]),
        "objects": objects, "pair_summary": pair_summary,
        "pairs": pair_rows}


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    x = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=float)
    if x.std() < 1e-12 or y.std() < 1e-12:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def _group_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in ("prior_clipped", "entity_scale_mismatch",
                "ill_posed_flat", "il_posed_sparse_views"):
        for flag in (True, False):
            vals = [r["error_measurement_m"] for r in rows
                    if bool(r.get(key)) is flag]
            out[f"{key}={flag}"] = {
                "n": len(vals),
                "mean_error_m": float(statistics.mean(vals)) if vals else None,
                "median_error_m": float(statistics.median(vals)) if vals else None,
            }
    for name, lo, hi in (("n_views_recorded<3", None, 3),
                         ("n_views_recorded 3-7", 3, 8),
                         ("n_views_recorded>=8", 8, None)):
        vals = []
        for r in rows:
            n = r.get("n_views_recorded")
            if n is None:
                continue
            if (lo is None or n >= lo) and (hi is None or n < hi):
                vals.append(r["error_measurement_m"])
        out[name] = {"n": len(vals),
                     "mean_error_m": float(statistics.mean(vals)) if vals else None,
                     "median_error_m": float(statistics.median(vals)) if vals else None}
    buckets: dict[str, dict[str, Any]] = {}
    for r in rows:
        b = r.get("dominant_bucket_heuristic") or "unknown"
        item = buckets.setdefault(b, {"n": 0, "error_sum_m": 0.0})
        item["n"] += 1
        item["error_sum_m"] += float(r["error_measurement_m"])
    total_err = sum(v["error_sum_m"] for v in buckets.values()) or 1.0
    for b, item in buckets.items():
        item["mean_error_m"] = item["error_sum_m"] / max(item["n"], 1)
        item["error_mass_share"] = item["error_sum_m"] / total_err
    out["buckets"] = buckets
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p10/p1")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p11/p0")
    args = parser.parse_args(argv)
    run_root, scene_root, p2_root, out_root = (
        Path(args.run_root), Path(args.scene_root), Path(args.p2_root),
        Path(args.out_root))
    cache_dir = out_root / "alignment_cache"
    scenes = []
    for scene in SCENES:
        res = evaluate_scene(scene, run_root=run_root, scene_root=scene_root,
                             p2_root=p2_root, cache_dir=cache_dir)
        scenes.append(res)
        print(f"[p0-precision] {scene}: matched={res['matched_objects']} "
              f"pairs={res['pair_summary']['matched_pairs']}/"
              f"{res['pair_summary']['gt_pairs_total']} "
              f"median_pair_err={res['pair_summary']['matched_pair_offset_error_median_m']}",
              flush=True)
    rows = [o for s in scenes for o in s["objects"] if o.get("matched")]
    errors = [r["error_measurement_m"] for r in rows]
    features = [
        "prior_clip_shift_m", "refit_shift_m", "center_dispersion_mean_m",
        "size_dispersion_mean_m", "depth_noise_m", "mask_boundary_tail_fraction",
        "flatness", "diagonal_ratio_gt_over_meas", "n_views_recorded",
    ]
    correlations = {}
    for f in features:
        pairs = [(r[f], r["error_measurement_m"]) for r in rows
                 if r.get(f) is not None]
        if len(pairs) >= 3:
            correlations[f] = {
                "n": len(pairs),
                "pearson_r": _pearson([p[0] for p in pairs],
                                      [p[1] for p in pairs]),
            }
    per_scene = []
    for s in scenes:
        matched = [o for o in s["objects"] if o.get("matched")]
        top = sorted(matched, key=lambda o: -o["error_measurement_m"])[:3]
        per_scene.append({
            "scene_id": s["scene_id"],
            "matched_objects": s["matched_objects"],
            "gt_objects": s["gt_objects"],
            "mean_error_measurement_m": (
                float(statistics.mean(o["error_measurement_m"] for o in matched))
                if matched else None),
            "median_error_measurement_m": (
                float(statistics.median(o["error_measurement_m"] for o in matched))
                if matched else None),
            "mean_error_assembly_m": (
                float(statistics.mean(o["error_assembly_m"] for o in matched))
                if matched else None),
            "hotspots": [{
                "gt_id": o["gt_id"], "components": o["components"],
                "category": o.get("category"),
                "error_measurement_m": o["error_measurement_m"],
                "error_assembly_m": o["error_assembly_m"],
                "bucket": o["dominant_bucket_heuristic"],
            } for o in top],
        })
    mean_measurement = float(statistics.mean(errors)) if errors else None
    mean_assembly = float(statistics.mean(
        r["error_assembly_m"] for r in rows)) if rows else None
    shares = {}
    if mean_measurement is not None and mean_assembly is not None:
        denom = mean_measurement + mean_assembly or 1.0
        shares = {"measurement": mean_measurement / denom,
                  "assembly": mean_assembly / denom}
    # pair aggregate across all scenes
    all_pairs = [p for s in scenes for p in s["pairs"]]
    matched_all = [p for p in all_pairs if p["matched"]]
    pair_baseline = {
        "stage": "phase11_p0_pair_offset_baseline",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "instrument": {"assignment_version": "semantic_v2",
                       "alignment_method": "umeyama",
                       "neighbor_horizontal_m": 1.5,
                       "pair_tolerance_m": 0.10},
        "denominator_definition": (
            "F3 adjacency offset-error median: over matched GT neighbor pairs "
            "(GT centres within 1.5 m horizontally, both GT objects assigned "
            "under semantic_v2); error = ||(delivered_a - delivered_b) - "
            "(gt_a - gt_b)||.  Unmatched pairs fail Pair@10cm and are excluded "
            "from the median denominator."),
        "gt_pairs_total": len(all_pairs),
        "matched_pairs_total": len(matched_all),
        "passed_pairs_total": sum(1 for p in all_pairs if p["passed"]),
        "pair_at_10cm": (sum(1 for p in all_pairs if p["passed"]) / len(all_pairs)
                         if all_pairs else None),
        "matched_pair_offset_error_median_m": (
            float(statistics.median(p["offset_error_m"] for p in matched_all))
            if matched_all else None),
        "matched_pair_offset_error_mean_m": (
            float(statistics.mean(p["offset_error_m"] for p in matched_all))
            if matched_all else None),
        "scenes": [s["pair_summary"] for s in scenes],
    }
    result = {
        "stage": "phase11_p0_measure_precision",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "instrument": {"assignment_version": "semantic_v2",
                       "alignment_method": "umeyama"},
        "matched_objects_total": len(rows),
        "unmatched_gt_total": sum(s["gt_objects"] - s["matched_objects"]
                                  for s in scenes),
        "mean_error_measurement_m": mean_measurement,
        "median_error_measurement_m": (
            float(statistics.median(errors)) if errors else None),
        "mean_error_assembly_m": mean_assembly,
        "error_shares": shares,
        "features": {f: correlations.get(f) for f in features},
        "group_stats": _group_stats(rows),
        "scenes": per_scene,
        "objects": rows,
        "pair_baseline": pair_baseline,
        "note": ("Descriptive decomposition on field runtime evidence + "
                 "evaluation-side GT; GT never enters any runtime algorithm. "
                 "Heuristic dominant buckets are overlapping-signal labels; "
                 "group stats and correlations are the primary evidence."),
    }
    _write(out_root / "pair_offset_baseline.json", pair_baseline)
    _write(out_root / "measure_precision.json", result)
    print("[p0-precision] " + json.dumps({
        "matched": len(rows), "mean_meas_m": mean_measurement,
        "error_shares": shares,
        "pair_median_m": pair_baseline["matched_pair_offset_error_median_m"],
        "pair_at_10cm": pair_baseline["pair_at_10cm"],
    }, default=float), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
