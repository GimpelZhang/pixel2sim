#!/usr/bin/env python3
"""Phase 9 P1: measurement-loop fault injection (15 cases) + negative samples.

Deterministic, CPU-only synthetic tests of the association + recheck loop:

  * 5 association-failure cases (wrong-view masks, single-view evidence,
    spurious extra blobs, missing views, depth outliers);
  * 5 depth-gap cases (NaN half, zeros, empty view, scale bias, speckle holes);
  * 5 occlusion cases (30% block, 50% block, near-plane occluder, shifted crop,
    lower-half cut);
  * 5 negative samples: healthy high-confidence facts must NOT be queued or
    modified (zero false recheck / zero false delete).

    python3 tools/phase9/measure_loop_injection.py \
        --out /mnt/E/pixel2sim/runs_p9/p1/measure_loop_injection.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

W = H = 160
FX = FY = 180.0
CX = CY = 80.0
GT_LO = np.array([0.0, 0.0, 0.42])
GT_HI = np.array([0.60, 0.45, 1.30])


def _normalize(v):
    return v / np.linalg.norm(v)


def _look_at(eye, target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0)) -> dict:
    eye = np.asarray(eye, dtype=float)
    forward = _normalize(np.asarray(target, dtype=float) - eye)
    right = _normalize(np.cross(forward, np.asarray(up, dtype=float)))
    down = np.cross(forward, right)
    rotation = np.stack([right, down, forward])
    t = np.eye(4)
    t[:3, :3] = rotation
    t[:3, 3] = -rotation @ eye
    return {"name": None,
            "K": [[FX, 0, CX], [0, FY, CY], [0, 0, 1]],
            "T_world_to_cam": t.tolist(), "image_size": [W, H]}


def _box_surface(lo, hi, n=24) -> np.ndarray:
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    pts = []
    for axis in range(3):
        a, b = [i for i in range(3) if i != axis]
        for side in (lo[axis], hi[axis]):
            for u in np.linspace(lo[a], hi[a], n):
                for v in np.linspace(lo[b], hi[b], n):
                    p = np.empty(3)
                    p[axis] = side
                    p[a], p[b] = u, v
                    pts.append(p)
    return np.asarray(pts)


def _render_points(points, view):
    k = np.asarray(view["K"], float)
    t = np.asarray(view["T_world_to_cam"], float)
    cam = points @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    valid = z > 1e-3
    u = k[0, 0] * cam[:, 0] / z + k[0, 2]
    v = k[1, 1] * cam[:, 1] / z + k[1, 2]
    ui = np.rint(u).astype(int)
    vi = np.rint(v).astype(int)
    ok = valid & (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
    depth = np.full((H, W), np.inf)
    np.minimum.at(depth, (vi[ok], ui[ok]), z[ok])
    mask = np.isfinite(depth)
    depth[~mask] = 0.0
    return mask, depth.astype(np.float32)


def _cameras():
    center = (GT_LO + GT_HI) / 2.0
    offsets = [(1.7, 0.2, 0.4), (-1.7, 0.2, 0.4), (0.2, 1.7, 0.4),
               (0.2, -1.7, 0.4), (1.2, 1.2, 0.8), (-1.2, 1.2, 0.8),
               (1.2, -1.2, 0.8), (-1.2, -1.2, 0.8)]
    views = []
    for i, off in enumerate(offsets):
        v = _look_at(center + np.asarray(off))
        v["name"] = f"v{i}"
        views.append(v)
    return views


def _scene():
    views = _cameras()
    surface = _box_surface(GT_LO, GT_HI)
    masks, depths = {}, {}
    for v in views:
        masks[v["name"]], depths[v["name"]] = _render_points(surface, v)
    return views, masks, depths


def _fallback_facts(object_id="obj"):
    # Deliberately poor depth-region fallback box (2x too large, offset).
    lo = GT_LO - [0.55, 0.35, 0.0]
    hi = GT_HI + [0.15, 0.05, 0.10]
    return {
        "object_id": object_id,
        "source": {"kind": "inferred", "method": "depth_region_cluster"},
        "confidence": {"kind": "low", "untrusted": False, "method": "depth_region_cluster"},
        "bbox": {"min": lo.tolist(), "max": hi.tolist(),
                 "size": (hi - lo).tolist(), "center": ((lo + hi) / 2).tolist()},
    }


def _case_assoc_wrong_view(views, masks, depths):
    v = views[0]
    wrong_pts = _box_surface(GT_LO + [1.2, 0.8, 0.0], GT_HI + [1.2, 0.8, 0.0], n=10)
    masks[v["name"]], depths[v["name"]] = _render_points(wrong_pts, v)
    return masks, depths


def _case_assoc_single_view(views, masks, depths):
    keep = [views[0]["name"], views[1]["name"]]
    return ({n: m for n, m in masks.items() if n in keep},
            {n: d for n, d in depths.items() if n in keep})


def _case_assoc_spurious(views, masks, depths):
    rng = np.random.default_rng(7)
    for i in range(0, 3):
        extra = np.zeros((H, W), dtype=bool)
        extra[5:25, 5:25] = True
        masks[views[i]["name"]] = masks[views[i]["name"]] | extra
        depths[views[i]["name"]][5:25, 5:25] = rng.uniform(0.5, 1.0, size=(20, 20)).astype(np.float32)
    return masks, depths


def _case_assoc_missing_views(views, masks, depths):
    keep = {views[i]["name"] for i in range(3)}
    return ({n: m for n, m in masks.items() if n in keep},
            {n: d for n, d in depths.items() if n in keep})


def _case_assoc_depth_outliers(views, masks, depths):
    rng = np.random.default_rng(11)
    for v in views:
        d = depths[v["name"]].copy()
        sel = rng.random(d.shape) < 0.15
        d[sel] += rng.uniform(1.5, 3.0, size=int(sel.sum())).astype(np.float32)
        depths[v["name"]] = d
    return masks, depths


def _case_depth_half_nan(views, masks, depths):
    for v in views:
        d = depths[v["name"]].copy()
        d[H // 2:, :] = 0.0
        depths[v["name"]] = d
    return masks, depths


def _case_depth_zeros(views, masks, depths):
    for v in views[:4]:
        depths[v["name"]] = depths[v["name"]] * 0.0
    return masks, depths


def _case_depth_empty_view(views, masks, depths):
    depths[views[0]["name"]] = np.zeros((H, W), dtype=np.float32)
    masks[views[0]["name"]] = np.zeros((H, W), dtype=bool)
    return masks, depths


def _case_depth_scale_bias(views, masks, depths):
    for v in views[::2]:
        depths[v["name"]] = depths[v["name"]] * 1.35
    return masks, depths


def _case_depth_speckle(views, masks, depths):
    rng = np.random.default_rng(19)
    for v in views:
        d = depths[v["name"]].copy()
        sel = (rng.random(d.shape) < 0.25) & (d > 0)
        d[sel] = 0.0
        depths[v["name"]] = d
    return masks, depths


def _case_occlusion_block(fraction):
    def make(views, masks, depths):
        for v in views:
            h = int(H * fraction)
            depths[v["name"]][H - h:, :] = 0.0
            masks[v["name"]][H - h:, :] = False
        return masks, depths
    return make


def _case_near_plane(views, masks, depths):
    for v in views[:4]:
        d = depths[v["name"]].copy()
        m = np.zeros_like(masks[v["name"]])
        m[50:70, 60:100] = True
        d[50:70, 60:100] = 0.75
        masks[v["name"]] = masks[v["name"]] | m
        depths[v["name"]] = d
    return masks, depths


def _case_shifted_crop(views, masks, depths):
    for v in views:
        m = np.zeros_like(masks[v["name"]])
        m[:, : W - 25] = masks[v["name"]][:, 25:]
        masks[v["name"]] = m
    return masks, depths


def _case_lower_half_cut(views, masks, depths):
    for v in views:
        masks[v["name"]][H // 3:, :] = False
        depths[v["name"]][H // 3:, :] = 0.0
    return masks, depths


CASES = [
    ("assoc_wrong_view_mask", "association", _case_assoc_wrong_view),
    ("assoc_single_view", "association", _case_assoc_single_view),
    ("assoc_spurious_blobs", "association", _case_assoc_spurious),
    ("assoc_missing_views", "association", _case_assoc_missing_views),
    ("assoc_depth_outliers", "association", _case_assoc_depth_outliers),
    ("depth_half_nan", "depth_gap", _case_depth_half_nan),
    ("depth_zero_views", "depth_gap", _case_depth_zeros),
    ("depth_empty_view", "depth_gap", _case_depth_empty_view),
    ("depth_scale_bias", "depth_gap", _case_depth_scale_bias),
    ("depth_speckle_holes", "depth_gap", _case_depth_speckle),
    ("occlusion_block_30", "occlusion", _case_occlusion_block(0.30)),
    ("occlusion_block_50", "occlusion", _case_occlusion_block(0.50)),
    ("occlusion_near_plane", "occlusion", _case_near_plane),
    ("occlusion_shifted_crop", "occlusion", _case_shifted_crop),
    ("occlusion_lower_cut", "occlusion", _case_lower_half_cut),
]


def _center_error_m(box: dict) -> float:
    gt = (GT_LO + GT_HI) / 2.0
    return float(np.linalg.norm(np.asarray(box["center"], float) - gt))


def run(out_path: Path | None = None) -> dict:
    from p2s.measurement.facts import make_facts
    from p2s.measurement.recheck import (needs_remeasure,
                                         remeasure_from_evidence)

    cases_report = []
    recovered = 0
    for name, group, mutate in CASES:
        views, masks, depths = _scene()
        masks, depths = mutate(views, masks, depths)
        prev = _fallback_facts(name)
        before_error = _center_error_m(prev["bbox"])
        try:
            facts = remeasure_from_evidence(
                name, {"views": views}, masks, depths, category="cabinet",
                previous_center=prev["bbox"]["center"],
                previous_bbox=prev["bbox"], scale_align=True)
            after_error = _center_error_m(facts["bbox"])
            ok = bool(facts.get("remeasure", {}).get("rechecked")) and after_error < before_error
            recovered += int(ok)
            entry = {
                "name": name, "group": group, "rechecked": True,
                "recovered": ok, "before_center_error_m": before_error,
                "after_center_error_m": after_error,
                "confidence": facts.get("confidence"),
                "bbox": facts["bbox"],
                "error": None,
            }
        except Exception as exc:
            entry = {"name": name, "group": group, "rechecked": False,
                     "recovered": False,
                     "before_center_error_m": before_error,
                     "after_center_error_m": None,
                     "error": f"{type(exc).__name__}: {exc}"}
        cases_report.append(entry)

    # Negative samples: healthy high-confidence facts must not be touched.
    negatives = []
    for i in range(5):
        facts = make_facts(
            f"healthy_{i}",
            bbox={"min": GT_LO.tolist(), "max": GT_HI.tolist(),
                  "size": (GT_HI - GT_LO).tolist(),
                  "center": ((GT_LO + GT_HI) / 2).tolist()},
            source={"kind": "observed", "method": "multi_view_instance_association"},
            confidence={"kind": "high", "untrusted": False, "n_views": 6},
        )
        negatively_flagged = needs_remeasure(facts)
        negatives.append({"name": f"healthy_{i}",
                          "false_recheck": bool(negatively_flagged)})
    false_positive = sum(1 for n in negatives if n["false_recheck"])
    result = {
        "cases": cases_report,
        "n_cases": len(cases_report),
        "n_recovered": recovered,
        "detect_rate": recovered / len(cases_report) if cases_report else 0.0,
        "recover_rate": recovered / len(cases_report) if cases_report else 0.0,
        "negative_samples": negatives,
        "negative_false_recheck": false_positive,
        "negative_zero_false_repair": false_positive == 0,
        "ok": recovered == len(cases_report) and false_positive == 0,
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False,
                                       default=float) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p9/p1/measure_loop_injection.json")
    args = parser.parse_args(argv)
    result = run(Path(args.out))
    for case in result["cases"]:
        print(f"[inject] {case['name']:24s} recovered={case['recovered']} "
              f"err {case['before_center_error_m']:.3f}->"
              f"{case['after_center_error_m']} {case.get('error') or ''}")
    print(f"[inject] recovered {result['n_recovered']}/{result['n_cases']} "
          f"neg_false={result['negative_false_recheck']} ok={result['ok']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
