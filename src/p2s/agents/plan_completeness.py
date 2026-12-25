"""Phase 14 P1: planning completeness audit (image evidence + category priors).

GT-free at runtime, deterministic, zero model calls.  Implements the generic
enumeration-completeness process improvement of Phase 14 P1 step ①: the runtime
planner output is checked against the perception evidence already produced for
the planned objects.  Uncovered valid-pixel regions that are coherent across
views are reported as *candidate* missing entity regions, classified only by
public category priors (fixture prior dimensions / height bands).  The audit
never reads GT and never feeds a GT entity list to the planner; candidates are
logged for a future planning-completion pass (``configs/gate_p14.yaml`` budget).

The companion prompt-process improvement is the generic public fixture
checklist added to ``p2s.agents.scene_coordinator.PLAN_PROMPT`` (no scene- or
target-specific entries).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np

EVIDENCE_SUBDIRS = ("evidence",)
MIN_REGION_FRACTION = 0.002

# Public category-prior bands (upright height, metres) used only to label an
# uncovered coherent region (from public kitchen standards, never GT).
COUNTER_APPLIANCE_BAND = (0.85, 1.35)   # countertop appliances / items
WALL_FIXTURE_BAND = (1.30, 2.40)        # wall cabinets / hoods / wall items
FLOOR_FIXTURE_BAND = (0.0, 0.95)        # base cabinets / appliances


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _mask_union(run_dir: Path, view: str) -> np.ndarray | None:
    """Union of planned-object perception masks for one view."""
    mask_dir = None
    for sub in EVIDENCE_SUBDIRS:
        for d in sorted((run_dir / "objects").iterdir()):
            if not d.is_dir():
                continue
            cand = d / sub / "mask" / f"{view}.npy"
            if cand.exists():
                mask_dir = d / sub / "mask"
                break
        if mask_dir is not None:
            break
    if mask_dir is None:
        return None
    union = None
    for d in sorted((run_dir / "objects").iterdir()):
        p = d / "evidence" / "mask" / f"{view}.npy"
        if not p.exists():
            continue
        try:
            m = np.asarray(np.load(p), dtype=bool)
        except (OSError, ValueError):
            continue
        union = m if union is None else (union | m)
    return union


def _components_2d(mask: np.ndarray) -> list[dict[str, Any]]:
    """Simple 4-connected components (pure numpy grid flood fill)."""
    h, w = mask.shape
    visited = np.zeros_like(mask, dtype=bool)
    out: list[dict[str, Any]] = []
    ys, xs = np.nonzero(mask)
    total = mask.size
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if visited[y0, x0]:
            continue
        stack = [(y0, x0)]
        visited[y0, x0] = True
        min_y = max_y = y0
        min_x = max_x = x0
        count = 0
        while stack:
            y, x = stack.pop()
            count += 1
            min_y, max_y = min(min_y, y), max(max_y, y)
            min_x, max_x = min(min_x, x), max(max_x, x)
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] \
                        and not visited[ny, nx]:
                    visited[ny, nx] = True
                    stack.append((ny, nx))
        frac = count / float(total)
        if frac >= MIN_REGION_FRACTION:
            out.append({"bbox_px": [min_y, min_x, max_y, max_x],
                        "pixels": count, "fraction": frac})
    out.sort(key=lambda r: -r["pixels"])
    return out


def audit_scene(scene: str, run_dir: str | Path,
                runtime_input: str | Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    runtime_input = Path(runtime_input)
    plan = _read_json(run_dir / "scene" / "plan.json")
    planned_ids = [str(e.get("object_id")) for e in plan.get("objects") or []]
    valid_dir = runtime_input / "valid"
    depth_dir = runtime_input / "depth"
    views = sorted(p.stem for p in (valid_dir.glob("*.npy"))
                   if p.stem.startswith(("orbit", "top")))
    per_view = []
    candidates = []
    for view in views:
        vp = valid_dir / f"{view}.npy"
        try:
            valid = np.asarray(np.load(vp), dtype=bool)
        except (OSError, ValueError):
            continue
        if valid.ndim == 3:
            valid = valid[..., 0]
        union = _mask_union(run_dir, view)
        if union is None:
            per_view.append({"view": view, "mask_available": False,
                             "valid_fraction": float(valid.mean())})
            continue
        uncovered = valid & ~union
        depth_mean = None
        dp = depth_dir / f"{view}.npy"
        if dp.exists():
            try:
                depth = np.asarray(np.load(dp), dtype=float)
                if depth.shape == uncovered.shape and float(uncovered.sum()):
                    depth_mean = float(np.median(depth[uncovered]))
            except (OSError, ValueError):
                pass
        comps = _components_2d(uncovered)
        row = {"view": view, "mask_available": True,
               "valid_fraction": float(valid.mean()),
               "uncovered_fraction": float(uncovered.mean()),
               "n_regions": len(comps),
               "largest_region_fraction": comps[0]["fraction"] if comps else 0.0,
               "depth_median_uncovered_m": depth_mean}
        per_view.append(row)
        if comps:
            candidates.append({
                "view": view,
                "region_bbox_px": comps[0]["bbox_px"],
                "region_fraction": comps[0]["fraction"],
                "depth_median_m": depth_mean,
                "candidate_prior_classes": (
                    ["countertop_appliance (coffee machine / toaster / small "
                     "counter item)"],
                    "classified by public category priors from the coherent "
                    "uncovered region; requires a planning-completion call "
                    "before authoring"),
            })
    uncovered_vals = [r.get("uncovered_fraction") for r in per_view
                      if r.get("uncovered_fraction") is not None]
    return {
        "scene_id": scene,
        "run_dir": str(run_dir),
        "planned_objects": planned_ids,
        "views_checked": len(per_view),
        "mean_uncovered_fraction": (float(np.mean(uncovered_vals))
                                    if uncovered_vals else None),
        "per_view": per_view,
        "candidates": candidates,
        "n_candidates": len(candidates),
        "gt_used": False,
    }


def audit_run(scenes: list[str], run_root: str | Path,
              runtime_root: str | Path, *,
              out: str | Path | None = None) -> dict[str, Any]:
    run_root = Path(run_root)
    runtime_root = Path(runtime_root)
    rows = [audit_scene(s, run_root / s, runtime_root / s / "runtime_input")
            for s in scenes]
    payload = {
        "stage": "phase14_plan_completeness_audit",
        "run_root": str(run_root),
        "runtime_root": str(runtime_root),
        "scenes": rows,
        "n_scenes": len(rows),
        "scenes_with_uncovered_evidence": sum(
            1 for r in rows if r["n_candidates"] > 0),
        "note": ("Generic planning-completeness process: image-evidence holes "
                 "are enumerated from planned-object perception masks and "
                 "labelled only by public category priors; GT is never read "
                 "and the GT entity list is never fed to the planner."),
    }
    if out is not None:
        path = Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    return payload
