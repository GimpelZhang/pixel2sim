#!/usr/bin/env python3
"""Phase 18 P0 diagnostic 1: extent attribution on the 55 wrong-assignment bucket.

Evaluation-side only (GT masks/depth/boxes are read here; never fed back to
runtime).  Implements ``~/robot/pixel2sim_phase18_plan.md`` §4.1:

  * visible rate  V(o_i) = sum_v |M_v(o_i)| / sum_v |H_v(o_i)|
    with M_v = GT visible mask (GT z-buffer depth back-projection point falling
    into the GT box; P13 ``_oracle_masks_for_scene`` algorithm, smallest box
    wins) and H_v = projected convex-hull area of the GT box in view v;
  * layering by V: >60% / 20-60% / <20%;
  * N_extent (extent-limited failures) among the 55 wrong-assignment objects:
      ① V < 0.6  OR
      ② robust visible-point box centre differs from the GT box centre by
         > 0.25 x GT diagonal AND visible points cover < 50% of the GT box
         surface.
  * N_assign = 55 - N_extent;
  * branch selection: A (N_extent >= 20), B (11..19), S3 (< 11);
  * formula-derived ranges (floor/ceil frozen):
      R_extent = [floor(0.4 N_extent), ceil(0.6 N_extent)]
      combined Obj gain = R_extent + R_p3 - overlap,
      R_p3 in [0, 3], overlap in [0, 2].

    tools/run.sh python tools/phase18/extent_attribution.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase17.identity_binding_audit import (  # noqa: E402
    GT_DEPTH_CACHE,
    GT_ROOT,
    _gt_masks_for_scene,
    _read,
    _write,
)

DATA_ROOT = Path("/mnt/E/pixel2sim")
RUNS_P17 = DATA_ROOT / "runs_p17"
RUNS_P18 = DATA_ROOT / "runs_p18"
IDENTITY_AUDIT = RUNS_P17 / "p0" / "identity_binding_audit.json"
DEFAULT_OUT = RUNS_P18 / "p0" / "extent_attribution.json"

V_TRUNCATED_THRESHOLD = 0.6
V_BAND_LOW = 0.2
CENTER_DELTA_FRACTION = 0.25
SURFACE_COVERAGE_THRESHOLD = 0.5
SURFACE_SAMPLE_SPACING_M = 0.02
SURFACE_COVERAGE_TOL_M = 0.03
POINT_LOW_PCT = 5.0
POINT_HIGH_PCT = 95.0
P_EXTENT = (0.4, 0.6)
P_ASSIGN = (0.2, 0.35)
R_P3 = (0.0, 3.0)
OVERLAP = (0.0, 2.0)
BASE_PASSED = 31
GT_OBJECTS_TOTAL = 90
BRANCH_A_MIN = 20
BRANCH_B_MIN = 11


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _project_box_hull_area(box_min: np.ndarray, box_max: np.ndarray,
                           view: dict[str, Any],
                           image_size: tuple[int, int] = (512, 512)) -> float:
    """Convex-hull area (pixels) of the projected GT box inside the frame.

    The hull is clipped to the image rectangle [0, W] x [0, H] so image-border
    truncation is not counted as visible area (M_v only counts in-frame
    pixels).  Views where the box crosses the camera near plane are excluded.
    """
    corners = np.asarray(
        [[x, y, z]
         for x in (box_min[0], box_max[0])
         for y in (box_min[1], box_max[1])
         for z in (box_min[2], box_max[2])], dtype=float)
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = corners @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    z_near = 0.05
    # Clip the box polyhedron against the camera near plane z = z_near.
    # Vertices of the clipped convex polyhedron are kept corners plus the
    # intersection points of the 12 box edges with the near plane; their
    # perspective projection has the clipped box's exact convex silhouette.
    clipped = [cam[i] for i in range(8) if z[i] >= z_near]
    edges = []
    for i in range(8):
        for bit in (1, 2, 4):
            j = i ^ bit
            if i < j:
                edges.append((i, j))
    for i, j in edges:
        zi, zj = z[i], z[j]
        if (zi - z_near) * (zj - z_near) < 0.0:
            tpar = (z_near - zi) / (zj - zi)
            clipped.append(cam[i] + tpar * (cam[j] - cam[i]))
    if len(clipped) < 3:
        return 0.0
    cc = np.asarray(clipped, dtype=float)
    zz = np.maximum(cc[:, 2], z_near)
    u = k[0, 0] * cc[:, 0] / zz + k[0, 2]
    v = k[1, 1] * cc[:, 1] / zz + k[1, 2]
    pts = sorted(zip(u.tolist(), v.tolist()))
    if len(pts) < 3:
        return 0.0

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return 0.0
    width, height = float(image_size[0]), float(image_size[1])
    clip_edges = (
        ("x>=", 0.0), ("x<=", width), ("y>=", 0.0), ("y<=", height),
    )
    poly = hull
    for kind, bound in clip_edges:
        if not poly:
            return 0.0
        out: list[tuple[float, float]] = []

        def inside(p):
            return p[0] >= bound if kind == "x>=" else (
                p[0] <= bound if kind == "x<=" else (
                    p[1] >= bound if kind == "y>=" else p[1] <= bound))

        def intersect(a, b):
            ax, ay = a
            bx, by = b
            if kind.startswith("x"):
                tpar = (bound - ax) / (bx - ax)
                return (bound, ay + tpar * (by - ay))
            tpar = (bound - ay) / (by - ay)
            return (ax + tpar * (bx - ax), bound)

        prev = poly[-1]
        for cur in poly:
            cur_in, prev_in = inside(cur), inside(prev)
            if cur_in:
                if not prev_in:
                    out.append(intersect(prev, cur))
                out.append(cur)
            elif prev_in:
                out.append(intersect(prev, cur))
            prev = cur
        poly = out
    if len(poly) < 3:
        return 0.0
    area = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def _surface_samples(lo: np.ndarray, hi: np.ndarray,
                     spacing: float) -> np.ndarray:
    """Deterministic samples on the 6 faces of the GT box."""
    ext = np.maximum(hi - lo, spacing)
    counts = np.maximum(np.ceil(ext / spacing).astype(int), 2)
    out = []
    for axis in range(3):
        other = [a for a in range(3) if a != axis]
        us = np.linspace(lo[other[0]], hi[other[0]], counts[other[0]])
        vs = np.linspace(lo[other[1]], hi[other[1]], counts[other[1]])
        grid_u, grid_v = np.meshgrid(us, vs, indexing="ij")
        for face_value in (lo[axis], hi[axis]):
            pts = np.zeros((grid_u.size, 3), dtype=float)
            pts[:, axis] = face_value
            pts[:, other[0]] = grid_u.reshape(-1)
            pts[:, other[1]] = grid_v.reshape(-1)
            out.append(pts)
    return np.concatenate(out, axis=0)


def _surface_coverage(samples: np.ndarray, visible_points: np.ndarray,
                      tolerance: float) -> float:
    if len(samples) == 0:
        return 0.0
    if len(visible_points) == 0:
        return 0.0
    cell = max(tolerance / 3.0, 1e-4)
    uniq = np.unique(np.floor(visible_points / cell).astype(np.int64), axis=0)
    uniq_pts = (uniq + 0.5) * cell
    try:
        from scipy.spatial import cKDTree
        tree = cKDTree(uniq_pts)
        dists, _ = tree.query(samples, k=1, workers=-1)
        return float(np.mean(dists <= tolerance))
    except Exception:
        cells = set(map(tuple, uniq))
        offsets = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                   for dz in (-1, 0, 1)]
        hit = 0
        for p in samples:
            base = np.floor(p / cell).astype(np.int64)
            if any(tuple(base + np.asarray(o)) in cells for o in offsets):
                hit += 1
        return float(hit / len(samples))


def _derive_ranges(n_extent: int) -> dict[str, Any]:
    r_lo = math.floor(P_EXTENT[0] * n_extent)
    r_hi = math.ceil(P_EXTENT[1] * n_extent)
    combo_lo = r_lo + int(R_P3[0]) - int(OVERLAP[1])
    combo_hi = r_hi + int(R_P3[1]) - int(OVERLAP[0])
    return {
        "r_extent": [r_lo, r_hi],
        "combo_obj_gain": [combo_lo, combo_hi],
        "combo_obj_value": [
            round((BASE_PASSED + combo_lo) / GT_OBJECTS_TOTAL, 6),
            round((BASE_PASSED + combo_hi) / GT_OBJECTS_TOTAL, 6),
        ],
        "tier_reachable_by_upper": bool(combo_hi >= 7),
    }


def compute(out_path: Path | None = None,
            audit_path: Path | None = None) -> dict[str, Any]:
    audit = _read(Path(audit_path or IDENTITY_AUDIT))
    rows = audit.get("rows") or []
    if len(rows) != 55:
        raise SystemExit(f"expected 55 wrong-assignment rows, got {len(rows)}")

    scene_cache: dict[str, Any] = {}
    out_rows: list[dict[str, Any]] = []
    for row in rows:
        scene = str(row["scene_id"])
        gid = str(row["gt_id"])
        if scene not in scene_cache:
            cameras = _read(GT_ROOT / scene / "cameras.json")
            views = {str(v["name"]): v for v in cameras.get("views") or []}
            print(f"[extent] masks {scene}", flush=True)
            masks, points = _gt_masks_for_scene(scene)
            gt_objects = _read(GT_ROOT / scene / "gt_objects.json").get(
                "objects") or []
            gt_by_id = {str(o["id"]): o for o in gt_objects}
            scene_cache[scene] = {"views": views, "masks": masks,
                                  "points": points, "gt": gt_by_id,
                                  "depth_views": sorted(
                                      p.stem for p in
                                      (GT_DEPTH_CACHE / scene).glob("*.npy")
                                      if p.exists())}
        cache = scene_cache[scene]
        gt = cache["gt"].get(gid)
        if gt is None:
            raise SystemExit(f"GT object missing: {scene}/{gid}")
        lo = np.asarray(gt["bbox_min"], dtype=float)
        hi = np.asarray(gt["bbox_max"], dtype=float)
        gt_center = (lo + hi) / 2.0
        diagonal = float(gt.get("diagonal") or np.linalg.norm(hi - lo))

        mask_sum = 0
        hull_sum = 0.0
        per_view: dict[str, Any] = {}
        for vname in cache["depth_views"]:
            view = cache["views"].get(vname)
            if view is None:
                continue
            mask = (cache["masks"].get(gid) or {}).get(vname)
            n_pix = int(mask.sum()) if mask is not None else 0
            isz = view.get("image_size") or [512, 512]
            hull = _project_box_hull_area(lo, hi, view,
                                          (float(isz[0]), float(isz[1])))
            if hull <= 0.0:
                continue
            per_view[vname] = {"gt_mask_pixels": n_pix,
                               "projected_hull_area_px": round(hull, 3)}
            mask_sum += n_pix
            hull_sum += hull
        v_rate = float(mask_sum / hull_sum) if hull_sum > 0 else 0.0

        # visible points (all views) and robust fitted box centre
        pts_list = [p for p in (cache["points"].get(gid) or {}).values()
                    if len(p)]
        visible_points = (np.concatenate(pts_list, axis=0) if pts_list
                          else np.zeros((0, 3)))
        if len(visible_points):
            p_lo = np.percentile(visible_points, POINT_LOW_PCT, axis=0)
            p_hi = np.percentile(visible_points, POINT_HIGH_PCT, axis=0)
            vis_center = (p_lo + p_hi) / 2.0
            center_delta = float(np.linalg.norm(vis_center - gt_center))
        else:
            vis_center = None
            center_delta = None
        samples = _surface_samples(lo, hi, SURFACE_SAMPLE_SPACING_M)
        coverage = _surface_coverage(samples, visible_points,
                                     SURFACE_COVERAGE_TOL_M)
        tol_25 = max(CENTER_DELTA_FRACTION * diagonal, 0.10)
        cond_1 = bool(v_rate < V_TRUNCATED_THRESHOLD)
        cond_2 = bool(center_delta is not None
                      and center_delta > CENTER_DELTA_FRACTION * diagonal
                      and coverage < SURFACE_COVERAGE_THRESHOLD)
        if v_rate > 0.6:
            band = "gt60"
        elif v_rate >= V_BAND_LOW:
            band = "20_60"
        else:
            band = "lt20"
        out_rows.append({
            "scene_id": scene,
            "gt_id": gid,
            "bucket": row.get("bucket"),
            "category": row.get("category"),
            "gt_diagonal_m": diagonal,
            "gt_center": gt_center.tolist(),
            "visible_rate_V": v_rate,
            "mask_pixels_sum": int(mask_sum),
            "hull_area_px_sum": float(hull_sum),
            "visibility_band": band,
            "visible_points_n": int(len(visible_points)),
            "visible_box_center": (vis_center.tolist()
                                   if vis_center is not None else None),
            "center_delta_m": center_delta,
            "center_delta_fraction_of_diagonal": (
                float(center_delta / diagonal) if center_delta is not None
                and diagonal > 0 else None),
            "obj25_tolerance_m": tol_25,
            "center_error_exceeds_tolerance": bool(
                center_delta is not None and center_delta > tol_25),
            "surface_coverage": coverage,
            "cond_truncated_V_lt_0_6": cond_1,
            "cond_unrecoverable_visible": cond_2,
            "extent_limited": bool(cond_1 or cond_2),
            "per_view": per_view,
        })

    n = len(out_rows)
    n_extent = sum(1 for r in out_rows if r["extent_limited"])
    n_assign = n - n_extent
    cond1_n = sum(1 for r in out_rows if r["cond_truncated_V_lt_0_6"])
    cond2_n = sum(1 for r in out_rows if r["cond_unrecoverable_visible"])
    band_counts = {"gt60": 0, "20_60": 0, "lt20": 0}
    for r in out_rows:
        band_counts[r["visibility_band"]] += 1
    if n_extent >= BRANCH_A_MIN:
        branch = "A"
    elif n_extent >= BRANCH_B_MIN:
        branch = "B"
    else:
        branch = "S3"
    ranges = _derive_ranges(n_extent)
    # sensitivity disclosure (p2s_design ruling 2026-12-27): union vs strict
    # reading of N_extent, and the truncation-bias share among ①-only rows.
    cond1_only = [r for r in out_rows
                  if r["cond_truncated_V_lt_0_6"]
                  and not r["cond_unrecoverable_visible"]]
    cond1_only_biased = [r for r in cond1_only
                         if r["center_error_exceeds_tolerance"]]
    strict_n = int(cond2_n)
    strict_ranges = _derive_ranges(strict_n)
    strict_branch = ("A" if strict_n >= BRANCH_A_MIN else (
        "B" if strict_n >= BRANCH_B_MIN else "S3"))
    causal_n = int(sum(1 for r in out_rows if r["extent_limited"]
                       and r["center_error_exceeds_tolerance"]))
    causal_ranges = _derive_ranges(causal_n)
    causal_branch = ("A" if causal_n >= BRANCH_A_MIN else (
        "B" if causal_n >= BRANCH_B_MIN else "S3"))
    r_assign = [math.floor(P_ASSIGN[0] * n_assign),
                math.ceil(P_ASSIGN[1] * n_assign)]
    payload = {
        "stage": "phase18_p0_extent_attribution",
        "generated_at": _now(),
        "diagnostic_note": (
            "Evaluation-side only: GT masks/depth/boxes are read here to size "
            "the extent-limited failure layer; never fed to runtime "
            "plan/facts/program/scene/appearance."),
        "inputs": {
            "identity_binding_audit": str(audit_path or IDENTITY_AUDIT),
            "gt_depth_cache": str(GT_DEPTH_CACHE),
            "gt_root": str(GT_ROOT),
        },
        "definitions": {
            "visible_rate": "sum_v |M_v| / sum_v |H_v| (GT visible mask from GT z-buffer depth + GT box; H_v = projected convex-hull pixel area of GT box clipped to the image rectangle)",
            "visibility_bands": {"gt60": "V > 0.6", "20_60": "0.2 <= V <= 0.6",
                                 "lt20": "V < 0.2"},
            "n_extent": ("among the 55 wrong-assignment objects: V < 0.6 OR "
                         "(robust visible-point box centre differs from GT "
                         "centre by > 0.25*diagonal AND visible points cover "
                         "< 50% of GT box surface)"),
            "visible_box": "AABB of GT-depth back-projected visible points, 5/95 percentile centre",
            "obj25_tolerance": "max(0.25 * GT diagonal, 0.10 m)",
            "surface_coverage": (f"fraction of GT box surface samples (spacing "
                                 f"{SURFACE_SAMPLE_SPACING_M} m) within "
                                 f"{SURFACE_COVERAGE_TOL_M} m of any visible point"),
        },
        "n_rows": n,
        "n_extent": int(n_extent),
        "n_assign": int(n_assign),
        "n_cond_truncated": int(cond1_n),
        "n_cond_unrecoverable": int(cond2_n),
        "visibility_band_counts": band_counts,
        "formula": {
            "p_extent": list(P_EXTENT),
            "p_assign": list(P_ASSIGN),
            "r_p3": list(R_P3),
            "overlap": list(OVERLAP),
            "r_extent_range": ranges["r_extent"],
            "combo_obj_gain_range": ranges["combo_obj_gain"],
            "combo_obj_value_range": ranges["combo_obj_value"],
            "r_assign_range_disclosed": r_assign,
            "rounding": "lower floor, upper ceil",
            "base_passed": BASE_PASSED,
            "gt_objects_total": GT_OBJECTS_TOTAL,
        },
        "branch": branch,
        "branch_thresholds": {"A_min": BRANCH_A_MIN, "B_min": BRANCH_B_MIN},
        "sensitivity_disclosure": {
            "note": ("p2s_design ruling 2026-12-27: frozen formula (union "
                     "① or ②) selects the branch; strict reading ②-only "
                     "disclosed on the same page; no formula revision."),
            "loose_union": {
                "n_extent": int(n_extent),
                "r_extent_range": ranges["r_extent"],
                "r_extent_obj_value_range": [
                    round((BASE_PASSED + ranges["r_extent"][0])
                          / GT_OBJECTS_TOTAL, 6),
                    round((BASE_PASSED + ranges["r_extent"][1])
                          / GT_OBJECTS_TOTAL, 6)],
                "combo_obj_gain_range": ranges["combo_obj_gain"],
                "combo_obj_value_range": ranges["combo_obj_value"],
                "branch": branch,
            },
            "strict_cond2_only": {
                "n_extent": strict_n,
                "r_extent_range": strict_ranges["r_extent"],
                "r_extent_obj_value_range": [
                    round((BASE_PASSED + strict_ranges["r_extent"][0])
                          / GT_OBJECTS_TOTAL, 6),
                    round((BASE_PASSED + strict_ranges["r_extent"][1])
                          / GT_OBJECTS_TOTAL, 6)],
                "combo_obj_gain_range": strict_ranges["combo_obj_gain"],
                "combo_obj_value_range": strict_ranges["combo_obj_value"],
                "branch": strict_branch,
            },
            "causal_extent_limited_and_center_biased": {
                "n_extent": causal_n,
                "rule": "extent_limited AND visible-point box centre error > max(0.25*GT diagonal, 0.10 m)",
                "r_extent_range": causal_ranges["r_extent"],
                "r_extent_obj_value_range": [
                    round((BASE_PASSED + causal_ranges["r_extent"][0])
                          / GT_OBJECTS_TOTAL, 6),
                    round((BASE_PASSED + causal_ranges["r_extent"][1])
                          / GT_OBJECTS_TOTAL, 6)],
                "combo_obj_gain_range": causal_ranges["combo_obj_gain"],
                "combo_obj_value_range": causal_ranges["combo_obj_value"],
                "branch": causal_branch,
            },
            "cond1_only_breakdown": {
                "n": len(cond1_only),
                "n_center_error_exceeds_tolerance": len(cond1_only_biased),
                "bias_fraction": (len(cond1_only_biased) / len(cond1_only)
                                  if cond1_only else None),
                "n_none_center_delta": int(sum(
                    1 for r in cond1_only if r["center_delta_m"] is None)),
                "truncation_biased_lt_50pct": bool(
                    cond1_only
                    and len(cond1_only_biased) / len(cond1_only) < 0.5),
                "expectation_note": (
                    "if bias fraction < 50%, expectation narrative follows "
                    "branch-B / causal reading; branch selection remains "
                    "frozen-formula branch A"),
            },
            "n_assign": int(n_assign),
        },
        "cp0_go_no_go": {
            "rule": "N_extent >= 11 -> proceed (branch A/B); < 11 -> stop and report user (basis 2 fails)",
            "n_extent": int(n_extent),
            "go": bool(n_extent >= BRANCH_B_MIN),
            "verdict": ("go" if n_extent >= BRANCH_B_MIN
                        else "no_go_stop_report_user"),
        },
        "tier_reachable_by_formula_upper": ranges["tier_reachable_by_upper"],
        "rows": out_rows,
    }
    out = Path(out_path or DEFAULT_OUT)
    _write(out, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--audit", default=str(IDENTITY_AUDIT))
    args = parser.parse_args(argv)
    payload = compute(Path(args.out), Path(args.audit))
    print(f"WROTE {args.out}")
    print(json.dumps({k: payload[k] for k in (
        "n_rows", "n_extent", "n_assign", "n_cond_truncated",
        "n_cond_unrecoverable", "visibility_band_counts", "formula",
        "branch", "cp0_go_no_go")}, indent=1))
    return 0 if payload["cp0_go_no_go"]["go"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
