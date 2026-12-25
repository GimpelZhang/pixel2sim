"""Phase 12 P4: rule-based regular placement (copypose full).

Extends the Phase 4 copy-pose mechanism (``p2s.scene.copy_pose``) with three
GT-free placement rules, returned as linear constraints for the Phase 12
layout-v2 solver:

1. **same-class tiling** (同类平铺): objects sharing a category label in a
   scene are checked for a regular row; when >= 2 members are roughly
   collinear (perpendicular deviation <= ``max_off_axis_m``), the ordered row
   receives equal-spacing constraints ``(x_a - x_b) . dir = spacing`` where
   ``spacing`` is the median measured centre spacing and ``dir`` the row
   direction (PCA of the measured centres).
2. **wall snapping** (贴墙): objects whose category pose prior includes
   ``wall`` snap their back face to the nearest runtime wall plane from the
   Phase 10 P2 structure manifest: ``n . x = plane . n + side *
   (half_extent_along_n + clearance)``.
3. **counter snapping** (贴台面): objects whose pose prior includes
   ``counter`` snap their bottom face onto the nearest runtime counter plane:
   ``up . x = counter_top + half_extent_up``.

Every constraint carries its rule name, weight and diagnostic info; the
per-scene placement log is written by the layout-v2 runner to
``<scene>/scene/copypose_full_report.json``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

NEIGHBOR_HORIZONTAL_M = 1.5
DEFAULT_WALL_CLEARANCE_M = 0.02
DEFAULT_WALL_MAX_DISTANCE_M = 0.8
DEFAULT_WALL_MAX_IN_PLANE_M = 2.0
DEFAULT_COUNTER_MAX_LATERAL_M = 1.0
DEFAULT_COUNTER_MAX_VERTICAL_M = 0.45
DEFAULT_TILING_MAX_OFF_AXIS_M = 0.35
DEFAULT_TILING_WEIGHT = 0.6
DEFAULT_WALL_WEIGHT = 1.0
DEFAULT_COUNTER_WEIGHT = 1.0


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _box_extent_along(size: Sequence[float], direction: np.ndarray) -> float:
    return float(np.sum(np.abs(np.asarray(direction, dtype=float))
                        * np.asarray(size, dtype=float)))


def _normalize(vec: Sequence[float]) -> np.ndarray | None:
    v = np.asarray(vec, dtype=float)
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return None
    return v / n


def same_class_rows(members: Sequence[Mapping[str, Any]],
                    *, max_off_axis_m: float = DEFAULT_TILING_MAX_OFF_AXIS_M
                    ) -> list[dict[str, Any]]:
    """Detect regular same-category rows from measured 3-D centres.

    ``members`` are ``{"object_id", "category", "center"}``.  Groups with >= 2
    members are ordered along their principal horizontal direction; a group is
    accepted as a row when every member lies within ``max_off_axis_m`` of the
    fitted line.  Returns rows with pairwise consecutive constraints.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for m in members:
        cat = str(m.get("category") or "").strip().lower()
        if not cat or m.get("center") is None:
            continue
        c = np.asarray(m["center"], dtype=float)
        groups.setdefault(cat, []).append({
            "object_id": str(m["object_id"]), "category": cat,
            "center": c})
    rows: list[dict[str, Any]] = []
    for cat, group in sorted(groups.items()):
        if len(group) < 2:
            continue
        xy = np.stack([g["center"][:2] for g in group])
        mean = xy.mean(axis=0)
        centered = xy - mean
        # principal horizontal direction
        try:
            _, _, vt = np.linalg.svd(centered, full_matrices=False)
            direction_xy = vt[0]
        except np.linalg.LinAlgError:
            continue
        if float(np.linalg.norm(direction_xy)) < 1e-9:
            continue
        normal_xy = np.asarray([-direction_xy[1], direction_xy[0]])
        off_axis = np.abs(centered @ normal_xy)
        if float(off_axis.max()) > float(max_off_axis_m):
            continue
        proj = centered @ direction_xy
        order = np.argsort(proj)
        ordered = [group[int(i)] for i in order]
        ordered_proj = proj[order]
        diffs = np.diff(ordered_proj)
        spacing = float(np.median(diffs))
        if spacing <= 0.05:
            continue
        direction3 = np.asarray([direction_xy[0], direction_xy[1], 0.0],
                                dtype=float)
        pairs = []
        for a, b, d in zip(ordered[:-1], ordered[1:], diffs):
            pairs.append({
                "a": a["object_id"], "b": b["object_id"],
                "direction": direction3.tolist(),
                "spacing": float(spacing),
                "measured_gap": float(d),
            })
        rows.append({
            "category": cat,
            "members": [g["object_id"] for g in ordered],
            "direction": direction3.tolist(),
            "spacing_m": spacing,
            "max_off_axis_m": float(off_axis.max()),
            "pairs": pairs,
        })
    return rows


def wall_snap_target(center: Sequence[float], size: Sequence[float],
                     wall_entities: Sequence[Mapping[str, Any]], *,
                     clearance_m: float = DEFAULT_WALL_CLEARANCE_M,
                     max_distance_m: float = DEFAULT_WALL_MAX_DISTANCE_M,
                     max_in_plane_m: float = DEFAULT_WALL_MAX_IN_PLANE_M
                     ) -> dict[str, Any] | None:
    """Snap the object's back face to the nearest wall plane (if close).

    A wall entity is a wall panel/plane; snapping applies when the object
    centre is within ``max_distance_m`` of the plane along its normal and
    within ``max_in_plane_m`` of the wall entity centre inside the plane.
    """
    c = np.asarray(center, dtype=float)
    best = None
    for entity in wall_entities:
        plane = entity.get("plane") or {}
        n = _normalize(plane.get("normal") or entity.get("axes", [[1, 0, 0]])[2])
        if n is None:
            continue
        p = np.asarray(entity["center"], dtype=float)
        signed = float((c - p) @ n)
        if abs(signed) > float(max_distance_m):
            continue
        lateral = float(np.linalg.norm((c - p) - signed * n))
        if lateral > float(max_in_plane_m):
            continue
        if best is None or abs(signed) < best[0]:
            best = (abs(signed), n, p, signed)
    if best is None:
        return None
    lateral, n, p, signed = best
    side = 1.0 if signed >= 0 else -1.0
    half = _box_extent_along(size, n) / 2.0
    target = float(p @ n) + side * (half + float(clearance_m))
    return {
        "direction": n.tolist(), "target": float(target),
        "wall_center": p.tolist(), "side": side,
        "lateral_m": float(lateral), "rule": "wall_snap",
        "weight": DEFAULT_WALL_WEIGHT,
    }


def counter_snap_target(center: Sequence[float], size: Sequence[float],
                        counter_entities: Sequence[Mapping[str, Any]],
                        up: Sequence[float], *,
                        max_lateral_m: float = DEFAULT_COUNTER_MAX_LATERAL_M,
                        max_vertical_m: float = DEFAULT_COUNTER_MAX_VERTICAL_M
                        ) -> dict[str, Any] | None:
    """Snap the object's bottom face onto the nearest counter plane."""
    c = np.asarray(center, dtype=float)
    u = _normalize(up)
    if u is None:
        return None
    best = None
    for entity in counter_entities:
        plane = entity.get("plane") or {}
        n = _normalize(plane.get("normal") or u)
        if n is None or abs(float(n @ u)) < 0.9:
            continue
        p = np.asarray(entity["center"], dtype=float)
        diff = c - p
        vertical = float(diff @ u)
        lateral = float(np.linalg.norm(diff - vertical * u))
        if lateral > float(max_lateral_m) or abs(vertical) > float(max_vertical_m):
            continue
        if best is None or lateral < best[0]:
            best = (lateral, p, vertical)
    if best is None:
        return None
    lateral, p, vertical = best
    half = _box_extent_along(size, u) / 2.0
    top = float(p @ u)
    target = top + half
    return {
        "direction": u.tolist(), "target": float(target),
        "counter_top_up": float(top), "lateral_m": float(lateral),
        "vertical_offset_m": float(vertical), "rule": "counter_snap",
        "weight": DEFAULT_COUNTER_WEIGHT,
    }


def rule_placement_constraints(run_dir: str | Path,
                               structure_manifest: str | Path | Mapping[str, Any] | None,
                               priors: Mapping[str, Any] | None = None, *,
                               tiling_weight: float = DEFAULT_TILING_WEIGHT
                               ) -> dict[str, Any]:
    """Collect all copypose-full constraints for one scene (GT-free)."""
    from p2s.measurement.fixture_priors import category_prior, load_fixture_priors

    run_dir = Path(run_dir)
    priors = priors if priors is not None else load_fixture_priors()
    if isinstance(structure_manifest, (str, Path)):
        manifest = _read(Path(structure_manifest))
    else:
        manifest = dict(structure_manifest or {})
    entities = manifest.get("entities") or []
    up = np.asarray(manifest.get("up") or [0.0, 0.0, 1.0], dtype=float)
    walls = [e for e in entities if e.get("kind") == "wall"]
    counters = [e for e in entities if e.get("kind") == "counter"]
    plan = _read(run_dir / "scene" / "plan.json")
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    members: list[dict[str, Any]] = []
    single: list[dict[str, Any]] = []
    for oid, entry in plan_map.items():
        facts = _read(run_dir / "objects" / oid / "facts.json")
        box = facts.get("bbox") or {}
        if box.get("center") is None or box.get("size") is None:
            continue
        center = np.asarray(box["center"], dtype=float)
        size = np.asarray(box["size"], dtype=float)
        category = entry.get("category")
        members.append({"object_id": oid, "category": category,
                        "center": center.tolist()})
        prior = category_prior(category, priors)
        poses = set(prior.get("pose") or [])
        if "wall" in poses and walls:
            snap = wall_snap_target(center, size, walls)
            if snap is not None:
                single.append({"object_id": oid, **snap})
        if "counter" in poses and counters:
            snap = counter_snap_target(center, size, counters, up)
            if snap is not None:
                single.append({"object_id": oid, **snap})
    rows = same_class_rows(members)
    pairs: list[dict[str, Any]] = []
    for row in rows:
        for pair in row["pairs"]:
            pairs.append({"category": row["category"], **pair,
                          "rule": "same_class_tiling",
                          "weight": float(tiling_weight)})
    log = {
        "stage": "phase12_p4_copypose_full",
        "scene": run_dir.name,
        "n_single_constraints": len(single),
        "n_tiling_pairs": len(pairs),
        "tiling_rows": rows,
        "single": single,
        "rules": ["same_class_tiling", "wall_snap", "counter_snap"],
        "model_calls": 0,
    }
    return {"single": single, "pairs": pairs, "rows": rows, "log": log}
