"""Phase 16 P4: measurement modes (paper A.2.1).

* ``object`` (legacy alias ``perceived``): the default mask/depth carving.
* ``horizontal_top``: a horizontal top gets its footprint from a sweep of
  masks (the masked top-slab points of every view are swept into a robust
  horizontal footprint).
* ``repeated_kind``: a repeated kind is inventoried over all views and grouped
  into rows with a count, a spacing and a facing; each copy gets a position
  and a yaw.  The yaw is measured where the row's front is seen; otherwise it
  is assumed toward the middle of the rows and marked ``inferred``.

The planner declares ``measure_mode`` (A.2.1 literal); a deterministic
geometry/instance validation may downgrade an unreasonable declaration with a
recorded reason, and the evaluation set is the validated mode.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

MEASURE_MODES = ("object", "horizontal_top", "repeated_kind")
LEGACY_ALIAS = {"perceived": "object"}
DEFAULT_TOP_BAND_M = 0.04


def measure_modes_enabled() -> bool:
    return str(os.environ.get("P2S_MEASUREMENT_MODES") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def normalize_measure_mode(value: Any) -> str:
    mode = str(value or "object").strip().lower()
    mode = LEGACY_ALIAS.get(mode, mode)
    return mode if mode in MEASURE_MODES else "object"


def normalize_plan_modes(plan: dict[str, Any]) -> dict[str, Any]:
    """Rewrite legacy ``perceived`` entries to ``object`` (in place)."""
    changed = 0
    for entry in plan.get("objects") or []:
        raw = entry.get("measure_mode")
        mode = normalize_measure_mode(raw)
        if raw != mode:
            entry["measure_mode_raw"] = raw
            entry["measure_mode"] = mode
            changed += 1
    return {"changed": changed}


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _up_vector(cameras: Mapping[str, Any]) -> np.ndarray:
    try:
        from p2s.scene.room_structure import orbit_up
        up, _ = orbit_up(cameras)
        up = np.asarray(up, dtype=float)
        norm = float(np.linalg.norm(up))
        if norm > 1e-9:
            return up / norm
    except Exception:
        pass
    return np.array([0.0, 0.0, 1.0])


def _plane_basis(up: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ref = np.array([1.0, 0.0, 0.0])
    if abs(float(ref @ up)) > 0.9:
        ref = np.array([0.0, 1.0, 0.0])
    e1 = ref - float(ref @ up) * up
    e1 /= max(float(np.linalg.norm(e1)), 1e-9)
    e2 = np.cross(up, e1)
    e2 /= max(float(np.linalg.norm(e2)), 1e-9)
    return e1, e2


def _backproject(mask: np.ndarray, depth: np.ndarray,
                 view: Mapping[str, Any]) -> np.ndarray:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    vs, us = np.nonzero(mask)
    if len(us) == 0:
        return np.zeros((0, 3))
    z = np.asarray(depth, dtype=float)[vs, us]
    x = (us - k[0, 2]) / k[0, 0] * z
    y = (vs - k[1, 2]) / k[1, 1] * z
    cam = np.stack([x, y, z], axis=1)
    return (cam - t[:3, 3]) @ t[:3, :3]


def _view_points(object_dir: Path, cameras: Mapping[str, Any]
                 ) -> list[tuple[str, np.ndarray]]:
    evidence = object_dir / "evidence"
    mask_dir = evidence / "mask"
    depth_dir = evidence / "depth"
    out = []
    for view in cameras.get("views") or []:
        name = str(view.get("name"))
        mask_path = mask_dir / f"{name}.npy"
        depth_path = depth_dir / f"{name}.npy"
        if not mask_path.exists() or not depth_path.exists():
            continue
        try:
            mask = np.load(mask_path).astype(bool)
            depth = np.load(depth_path).astype(np.float32)
        except (OSError, ValueError):
            continue
        if mask.shape != depth.shape or not mask.any():
            continue
        pts = _backproject(mask & np.isfinite(depth) & (depth > 0.05),
                           depth, view)
        if len(pts):
            out.append((name, pts))
    return out


def measure_horizontal_top(object_dir: str | Path, *,
                          cameras_path: str | Path | None = None,
                          top_band_m: float = DEFAULT_TOP_BAND_M
                          ) -> dict[str, Any] | None:
    """Horizontal-top footprint from a sweep of masks (A.2.1)."""
    object_dir = Path(object_dir)
    cameras = _read(Path(cameras_path) if cameras_path is not None
                    else object_dir / "cameras.json")
    if not cameras:
        return None
    up = _up_vector(cameras)
    e1, e2 = _plane_basis(up)
    view_points = _view_points(object_dir, cameras)
    if not view_points:
        return None
    all_pts = np.concatenate([p for _, p in view_points], axis=0)
    heights = all_pts @ up
    top_height = float(np.percentile(heights, 95.0))
    top_cut = top_height - float(top_band_m)
    per_view_footprints: list[dict[str, Any]] = []
    for name, pts in view_points:
        h = pts @ up
        slab = pts[h >= top_cut]
        if len(slab) < 20:
            continue
        u = slab @ e1
        v = slab @ e2
        per_view_footprints.append({
            "view": name,
            "n_points": int(len(slab)),
            "u_lo": float(np.percentile(u, 2.0)),
            "u_hi": float(np.percentile(u, 98.0)),
            "v_lo": float(np.percentile(v, 2.0)),
            "v_hi": float(np.percentile(v, 98.0)),
            "top_h": float(np.percentile(h, 95.0)),
        })
    if not per_view_footprints:
        return None
    # Mask-sweep consistency: keep views whose top surface height agrees with
    # the scene-wide top (within 0.15 m) and whose footprint area is within
    # 0.3-3x the median footprint area of the remaining views.
    top_med = float(np.median([f["top_h"] for f in per_view_footprints]))
    consistent = [f for f in per_view_footprints
                  if abs(f["top_h"] - top_med) <= 0.15]
    if consistent:
        per_view_footprints = consistent
    areas = [(f["u_hi"] - f["u_lo"]) * (f["v_hi"] - f["v_lo"])
             for f in per_view_footprints]
    area_med = float(np.median(areas)) if areas else 0.0
    if area_med > 1e-9:
        kept = [f for f, area in zip(per_view_footprints, areas)
                if 0.3 * area_med <= area <= 3.0 * area_med]
        if kept:
            per_view_footprints = kept
    # Sweep: robust median over the consistent views of the footprint extents
    # and top height.
    u_lo = float(np.median([f["u_lo"] for f in per_view_footprints]))
    u_hi = float(np.median([f["u_hi"] for f in per_view_footprints]))
    v_lo = float(np.median([f["v_lo"] for f in per_view_footprints]))
    v_hi = float(np.median([f["v_hi"] for f in per_view_footprints]))
    top_h = float(np.median([f["top_h"] for f in per_view_footprints]))
    below = heights[heights < top_cut]
    bottom_h = float(np.percentile(below, 2.0)) if len(below) else float(
        heights.min())
    corners = []
    for u in (u_lo, u_hi):
        for v in (v_lo, v_hi):
            for h in (bottom_h, top_height):
                corners.append(u * e1 + v * e2 + h * up)
    corners = np.asarray(corners)
    lo, hi = corners.min(axis=0), corners.max(axis=0)
    center = ((lo + hi) / 2.0).tolist()
    size = np.maximum(hi - lo, 0.01).tolist()
    return {
        "method": "horizontal_top_mask_sweep",
        "bbox": {"min": lo.tolist(), "max": hi.tolist(),
                 "center": center, "size": size},
        "top_height": top_h,
        "top_band_m": float(top_band_m),
        "footprint_uv_m": {"u": [u_lo, u_hi], "v": [v_lo, v_hi]},
        "views_used": [f["view"] for f in per_view_footprints],
        "per_view": per_view_footprints,
        "n_views": len(per_view_footprints),
    }


def _horizontal_yaw(vec: np.ndarray, up: np.ndarray, e1: np.ndarray,
                    e2: np.ndarray) -> float:
    """Yaw of a horizontal direction in the (e1, e2) frame (degrees)."""
    vec = np.asarray(vec, dtype=float)
    vec = vec - float(vec @ up) * up
    if float(np.linalg.norm(vec)) < 1e-9:
        return 0.0
    return math.degrees(math.atan2(float(vec @ e2), float(vec @ e1)))


def inventory_repeated_kind(copies: Sequence[Mapping[str, Any]], *,
                            cameras: Mapping[str, Any] | None = None,
                            row_gap_m: float = 1.5,
                            facing_deg: float | None = None
                            ) -> dict[str, Any]:
    """Inventory same-kind copies across views into rows (A.2.1).

    Each copy dict: ``object_id``, ``category``, ``bbox`` (center/size),
    optional ``yaw_rad`` (measured yaw when the row's front is seen) and
    optional ``views``.  Copies without a measured yaw get an inferred yaw
    assumed toward the middle of the rows.
    """
    if cameras is None:
        cameras = {}
    up = _up_vector(cameras) if cameras else np.array([0.0, 0.0, 1.0])
    e1, e2 = _plane_basis(up)
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for copy in copies:
        center = (copy.get("bbox") or {}).get("center")
        if center is None:
            continue
        by_kind.setdefault(str(copy.get("category") or copy.get("kind") or "kind"),
                           []).append(dict(copy))
    rows_out: list[dict[str, Any]] = []
    for kind, group in sorted(by_kind.items()):
        if len(group) < 2:
            continue
        centers = np.asarray([c["bbox"]["center"] for c in group], dtype=float)
        # connected components by horizontal gap <= row_gap_m
        parent = list(range(len(group)))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                diff = centers[i] - centers[j]
                diff = diff - float(diff @ up) * up
                if float(np.linalg.norm(diff)) <= float(row_gap_m):
                    parent[find(i)] = find(j)
        components: dict[int, list[int]] = {}
        for i in range(len(group)):
            components.setdefault(find(i), []).append(i)
        for members in components.values():
            if len(members) < 2:
                continue
            pts = centers[members]
            flat = np.stack([pts @ e1, pts @ e2], axis=1)
            principal = flat - flat.mean(axis=0)
            try:
                _u, _s, vh = np.linalg.svd(principal, full_matrices=False)
                d2 = vh[0]
            except np.linalg.LinAlgError:
                d2 = np.array([1.0, 0.0])
            proj = principal @ d2
            order = np.argsort(proj)
            ordered = [members[i] for i in order]
            sorted_proj = proj[order]
            diffs = np.diff(sorted_proj)
            spacing = float(np.median(diffs)) if len(diffs) else 0.0
            row_dir = d2[0] * e1 + d2[1] * e2
            row_center = pts.mean(axis=0)
            facing_rad = None
            if facing_deg is not None:
                facing_rad = math.radians(float(facing_deg))
            else:
                # facing = perpendicular to the row direction in the plane
                front_dir = np.cross(up, row_dir)
                if float(np.linalg.norm(front_dir)) > 1e-9:
                    facing_rad = math.radians(
                        _horizontal_yaw(front_dir, up, e1, e2))
            positions = []
            yaws = []
            yaw_sources = []
            for idx in ordered:
                copy = group[idx]
                center = centers[idx]
                positions.append([float(v) for v in center])
                measured_yaw = copy.get("yaw_rad")
                if measured_yaw is not None and copy.get("views"):
                    yaws.append(float(measured_yaw))
                    yaw_sources.append("measured")
                else:
                    toward = row_center - center
                    yaw = math.radians(_horizontal_yaw(toward, up, e1, e2))
                    yaws.append(float(yaw))
                    yaw_sources.append("inferred")
            rows_out.append({
                "kind": kind,
                "count": len(ordered),
                "spacing_m": spacing,
                "facing_deg": (math.degrees(facing_rad)
                               if facing_rad is not None else None),
                "positions": positions,
                "yaws": yaws,
                "yaw_sources": yaw_sources,
                "object_ids": [str(group[i].get("object_id")) for i in ordered],
                "row_direction": row_dir.tolist(),
            })
    return {"stage": "phase16_p4_repeated_kind_inventory",
            "rows": rows_out, "all_views": True,
            "yaw_sources": ["measured", "inferred"]}


def validate_measure_mode_declaration(entry: Mapping[str, Any],
                                      *, object_dir: str | Path | None = None,
                                      repeated_inventory: Mapping[str, Any] | None = None
                                      ) -> dict[str, Any]:
    """Validate/downgrade a declared measure_mode with a recorded reason."""
    declared = normalize_measure_mode(entry.get("measure_mode"))
    mode = declared
    reason = None
    if declared == "repeated_kind":
        rows = (repeated_inventory or {}).get("rows") or []
        count = len(rows)
        kind_row = entry.get("kind_row") or {}
        if kind_row.get("count"):
            count = max(count, int(kind_row.get("count") or 0))
        if count < 2:
            mode, reason = "object", "repeated_kind_count_lt_2"
    elif declared == "horizontal_top" and object_dir is not None:
        measured = measure_horizontal_top(object_dir)
        if measured is None or int(measured.get("n_views") or 0) < 1:
            mode, reason = "object", "horizontal_top_not_supported"
    return {"declared": declared, "validated": mode, "downgraded": mode != declared,
            "reason": reason}


def apply_horizontal_top_to_object(object_dir: str | Path, *,
                                   apply: bool = True) -> dict[str, Any]:
    """Re-measure one object with the horizontal-top mode (facts + pose)."""
    from p2s.scene.placement_refine import _shift_facts_and_pose

    object_dir = Path(object_dir)
    facts = _read(object_dir / "facts.json")
    old_bbox = facts.get("bbox") or {}
    measured = measure_horizontal_top(object_dir)
    if measured is None:
        return {"adopted": False, "reason": "not_supported"}
    new_bbox = measured["bbox"]
    old_center = old_bbox.get("center")
    new_center = new_bbox["center"]
    delta = (np.asarray(new_center, dtype=float)
             - np.asarray(old_center, dtype=float)
             if old_center is not None else np.zeros(3))
    adopted = bool(np.linalg.norm(delta) > 1e-6 or old_bbox.get("size") !=
                   new_bbox.get("size"))
    if adopted and apply:
        _shift_facts_and_pose(
            object_dir, new_bbox=new_bbox, delta=delta,
            method="phase16_p4_horizontal_top_mask_sweep",
            extra={"views_used": measured.get("views_used"),
                   "top_height": measured.get("top_height"),
                   "measure_mode": "horizontal_top"})
    return {"adopted": adopted, "method": "horizontal_top_mask_sweep",
            "old_center": old_center, "new_center": new_center,
            "delta": delta.tolist(),
            "size_before": old_bbox.get("size"),
            "size_after": new_bbox.get("size"),
            "views_used": measured.get("views_used"),
            "new_bbox": new_bbox}


def measure_with_mode(object_dir: str | Path, mode: Any, *,
                      apply: bool = True) -> dict[str, Any]:
    """Dispatch a measurement-mode request (consumed by the backend/harness)."""
    normalized = normalize_measure_mode(mode)
    if normalized == "horizontal_top":
        result = apply_horizontal_top_to_object(object_dir, apply=apply)
        result["mode"] = normalized
        return result
    result = {"mode": normalized, "adopted": False,
              "reason": "object_mode_default"}
    if normalized == "repeated_kind":
        result["reason"] = "repeated_kind_inventory_requires_copies"
    return result
