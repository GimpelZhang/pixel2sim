"""Phase 8 P1: scene placement metrics — paper E.3.3 verbatim.

Implemented definitions (arXiv:2610.27690 v2, Appendix E.3.3):

* ``Obj@25%`` — share of *all* ground-truth objects whose reconstructed
  **center** lies within 25 % of the object's own size, measured by the
  diagonal of its ground-truth box, with a 10 cm lower bound:
  ``tol = max(0.25 * diag_gt, 0.10 m)``.  Center-position error only (not a
  size error).  Unmatched GT objects count as failures.
* ``Pair@10cm`` — share of ground-truth neighboring pairs (GT centers within
  1.5 m horizontally) whose reconstructed relative offset is within 10 cm of
  the true offset; a pair with an unmatched object fails.
* ``OCD`` — 3-D Euclidean object center distance in centimeters, averaged over
  matched objects within a scene; unmatched GT objects are excluded from the
  distance average but count as failures in the placement accuracies.

The denominator of both placement accuracies is ALL ground-truth objects/pairs.
Scene aggregation helpers live in ``p2s.metrics.aggregation``.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

OBJ_FRACTION = 0.25
OBJ_MIN_TOL_M = 0.10
PAIR_NEIGHBOR_M = 1.5
PAIR_TOL_M = 0.10


def _as_vec3(value: Any) -> np.ndarray:
    arr = np.asarray(value, dtype=float).reshape(-1)
    if arr.size != 3:
        raise ValueError(f"expected a 3-vector, got shape {np.asarray(value).shape}")
    return arr


def _rows(items: Any) -> list[dict[str, Any]]:
    if items is None:
        return []
    if isinstance(items, Mapping):
        out = []
        for key, value in items.items():
            row = dict(value) if isinstance(value, Mapping) else {"center": value}
            row.setdefault("id", str(key))
            row.setdefault("object_id", str(key))
            out.append(row)
        return out
    out = []
    for value in items:
        row = dict(value) if isinstance(value, Mapping) else {"center": value}
        out.append(row)
    return out


def _row_id(row: Mapping[str, Any]) -> str:
    return str(row.get("id", row.get("object_id", row.get("name", ""))))


def _gt_diagonal(row: Mapping[str, Any]) -> float:
    if "diagonal" in row and row["diagonal"] is not None:
        return float(row["diagonal"])
    if "bbox_min" in row and "bbox_max" in row:
        lo = _as_vec3(row["bbox_min"])
        hi = _as_vec3(row["bbox_max"])
        return float(np.linalg.norm(hi - lo))
    if "size" in row:
        return float(np.linalg.norm(_as_vec3(row["size"])))
    raise ValueError(f"GT object {_row_id(row)!r} needs bbox_min/bbox_max, diagonal or size")


def _pred_center(row: Mapping[str, Any]) -> np.ndarray | None:
    if row.get("center") is not None:
        return _as_vec3(row["center"])
    components = row.get("components")
    if components:
        centers = [_as_vec3(c.get("center", c)) for c in components]
        if centers:
            return np.mean(np.stack(centers, axis=0), axis=0)
    return None


def obj_tolerance(gt_row: Mapping[str, Any], *,
                  size_fraction: float = OBJ_FRACTION,
                  min_tolerance_m: float = OBJ_MIN_TOL_M) -> float:
    """``tol = max(size_fraction * diag_gt, min_tolerance_m)`` (E.3.3)."""
    return max(float(size_fraction) * _gt_diagonal(gt_row),
               float(min_tolerance_m))


def obj_at_25(gt_objects: Any, pred_objects: Any, *,
              size_fraction: float = OBJ_FRACTION,
              min_tolerance_m: float = OBJ_MIN_TOL_M) -> dict[str, Any]:
    """Obj@25% over all ground-truth objects (fraction in [0, 1])."""
    gt_rows = _rows(gt_objects)
    pred_rows = {_row_id(row): row for row in _rows(pred_objects)}
    details: list[dict[str, Any]] = []
    passed = 0
    for gt_row in gt_rows:
        gid = _row_id(gt_row)
        gt_center = _as_vec3(gt_row["center"])
        pred_row = pred_rows.get(gid)
        center = _pred_center(pred_row) if pred_row is not None else None
        tol = obj_tolerance(gt_row, size_fraction=size_fraction,
                            min_tolerance_m=min_tolerance_m)
        if center is None:
            ok = False
            error = None
        else:
            error = float(np.linalg.norm(center - gt_center))
            ok = bool(error <= tol)
        if ok:
            passed += 1
        details.append({"object_id": gid, "matched": center is not None,
                        "center_error_m": error, "tolerance_m": tol,
                        "passed": ok})
    total = len(gt_rows)
    return {
        "obj_at_25": (passed / total) if total else None,
        "passed": passed,
        "total": total,
        "details": details,
        "size_fraction": float(size_fraction),
        "min_tolerance_m": float(min_tolerance_m),
    }


def neighbor_pairs(gt_objects: Any, *,
                   horizontal_m: float = PAIR_NEIGHBOR_M) -> list[tuple[str, str]]:
    """GT object pairs whose centers are within ``horizontal_m`` (x-y plane)."""
    rows = _rows(gt_objects)
    centers = {_row_id(row): _as_vec3(row["center"]) for row in rows}
    ids = sorted(centers)
    pairs: list[tuple[str, str]] = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            delta = centers[a] - centers[b]
            if math.hypot(float(delta[0]), float(delta[1])) <= horizontal_m:
                pairs.append((a, b))
    return pairs


def pair_at_10cm(gt_objects: Any, pred_objects: Any, *,
                 horizontal_m: float = PAIR_NEIGHBOR_M,
                 offset_tol_m: float = PAIR_TOL_M) -> dict[str, Any]:
    """Pair@10cm over all GT neighbor pairs (fraction in [0, 1] or None)."""
    gt_rows = _rows(gt_objects)
    gt_by_id = {_row_id(row): _as_vec3(row["center"]) for row in gt_rows}
    pred_rows = {_row_id(row): row for row in _rows(pred_objects)}
    pred_by_id = {key: _pred_center(row) for key, row in pred_rows.items()}
    pairs = neighbor_pairs(gt_rows, horizontal_m=horizontal_m)
    details: list[dict[str, Any]] = []
    passed = 0
    for a, b in pairs:
        gt_offset = gt_by_id[a] - gt_by_id[b]
        pa, pb = pred_by_id.get(a), pred_by_id.get(b)
        matched = pa is not None and pb is not None
        if matched:
            pred_offset = pa - pb
            error = float(np.linalg.norm(pred_offset - gt_offset))
            ok = bool(error <= offset_tol_m)
        else:
            error = None
            ok = False
        if ok:
            passed += 1
        details.append({"pair": [a, b], "matched": matched,
                        "offset_error_m": error,
                        "tolerance_m": float(offset_tol_m), "passed": ok})
    total = len(pairs)
    return {
        "pair_at_10cm": (passed / total) if total else None,
        "passed": passed,
        "total": total,
        "details": details,
        "neighbor_horizontal_m": float(horizontal_m),
        "offset_tolerance_m": float(offset_tol_m),
    }


def ocd_cm(gt_objects: Any, pred_objects: Any) -> dict[str, Any]:
    """Object Center Distance in cm (mean over matched objects)."""
    gt_rows = _rows(gt_objects)
    pred_rows = {_row_id(row): row for row in _rows(pred_objects)}
    distances_cm: list[float] = []
    matched_ids: list[str] = []
    unmatched: list[str] = []
    details: list[dict[str, Any]] = []
    for gt_row in gt_rows:
        gid = _row_id(gt_row)
        gt_center = _as_vec3(gt_row["center"])
        pred_row = pred_rows.get(gid)
        center = _pred_center(pred_row) if pred_row is not None else None
        if center is None:
            unmatched.append(gid)
            details.append({"object_id": gid, "matched": False,
                            "distance_cm": None})
            continue
        distance = float(np.linalg.norm(center - gt_center)) * 100.0
        distances_cm.append(distance)
        matched_ids.append(gid)
        details.append({"object_id": gid, "matched": True,
                        "distance_cm": distance})
    return {
        "ocd_cm": float(np.mean(distances_cm)) if distances_cm else None,
        "matched": len(distances_cm),
        "total_gt": len(gt_rows),
        "unmatched": unmatched,
        "details": details,
    }


def evaluate_placement(gt_objects: Any, pred_objects: Any, *,
                       size_fraction: float = OBJ_FRACTION,
                       min_tolerance_m: float = OBJ_MIN_TOL_M,
                       horizontal_m: float = PAIR_NEIGHBOR_M,
                       pair_tol_m: float = PAIR_TOL_M) -> dict[str, Any]:
    """All three E.3.3 placement metrics for one scene."""
    obj = obj_at_25(gt_objects, pred_objects,
                    size_fraction=size_fraction,
                    min_tolerance_m=min_tolerance_m)
    pair = pair_at_10cm(gt_objects, pred_objects,
                        horizontal_m=horizontal_m,
                        offset_tol_m=pair_tol_m)
    ocd = ocd_cm(gt_objects, pred_objects)
    return {
        "obj_at_25": obj["obj_at_25"],
        "pair_at_10cm": pair["pair_at_10cm"],
        "ocd_cm": ocd["ocd_cm"],
        "obj_at_25_details": obj["details"],
        "pair_at_10cm_details": pair["details"],
        "ocd_details": ocd["details"],
        "matched_objects": ocd["matched"],
        "total_gt_objects": ocd["total_gt"],
    }


def assign_components_to_gt(
    gt_objects: Any,
    components: Sequence[Mapping[str, Any]],
    *,
    compatible: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Assign predicted components to GT objects and merge per object.

    Paper E.3.3: predicted components are assigned to semantically compatible
    ground-truth objects by proximity to their boxes; components assigned to
    the same object are merged before its center is computed.  Each component
    should carry ``center`` (and optionally ``bbox_min``/``bbox_max`` and
    ``category``).  ``compatible`` optionally maps component id/category to
    allowed GT categories.  Without category information proximity is used.
    """
    gt_rows = _rows(gt_objects)
    centers = {_row_id(row): _as_vec3(row["center"]) for row in gt_rows}
    assigned: dict[str, list[Mapping[str, Any]]] = {gid: [] for gid in centers}
    for index, component in enumerate(components):
        center = _pred_center(component)
        if center is None:
            continue
        kind = component.get("category", component.get("id"))
        allowed = None
        if compatible and kind in compatible:
            allowed = set(compatible[kind])
        best = None
        for gt_row in gt_rows:
            gid = _row_id(gt_row)
            if allowed is not None and str(gt_row.get("category")) not in allowed:
                continue
            distance = float(np.linalg.norm(center - centers[gid]))
            if best is None or distance < best[0]:
                best = (distance, gid)
        if best is not None:
            assigned[best[1]].append(component)
    merged: dict[str, dict[str, Any]] = {}
    for gid, items in assigned.items():
        if not items:
            continue
        centers_list = [_pred_center(item) for item in items]
        centers_list = [c for c in centers_list if c is not None]
        if not centers_list:
            continue
        entry: dict[str, Any] = {"id": gid,
                                 "center": np.mean(np.stack(centers_list), axis=0).tolist(),
                                 "components": len(items)}
        merged[gid] = entry
    return merged
