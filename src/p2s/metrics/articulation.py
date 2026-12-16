"""Phase 4 metrics: articulated-part metrics (P5, paper E.3.2)."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np


def axis_angle_error_rad(recon_axis: Sequence[float],
                         gt_axis: Sequence[float]) -> float:
    """Angle between two joint axes; sign is irrelevant (lines, not arrows)."""
    a = np.asarray(recon_axis, dtype=float)
    b = np.asarray(gt_axis, dtype=float)
    denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denominator <= 1e-12:
        return math.pi / 2.0
    cosine = abs(float(np.dot(a, b))) / denominator
    return float(math.acos(min(1.0, max(0.0, cosine))))


def rotation_geodesic_rad(first: np.ndarray, second: np.ndarray) -> float:
    relative = np.asarray(first, dtype=float).T @ np.asarray(second, dtype=float)
    trace = float(np.trace(relative))
    cosine = max(-1.0, min(1.0, (trace - 1.0) / 2.0))
    return float(math.acos(cosine))


def aor(first_frames: Sequence[np.ndarray],
        second_frames: Sequence[np.ndarray]) -> float | None:
    """Average orientation error over matched part frames."""
    if not first_frames:
        return None
    values = [rotation_geodesic_rad(a, b)
              for a, b in zip(first_frames, second_frames)]
    return float(np.mean(values)) if values else None


def line_distance(point_a: Sequence[float], direction_a: Sequence[float],
                  point_b: Sequence[float], direction_b: Sequence[float]
                  ) -> float:
    """Shortest distance between two infinite 3D lines (pivot error)."""
    p1 = np.asarray(point_a, dtype=float)
    d1 = np.asarray(direction_a, dtype=float)
    p2 = np.asarray(point_b, dtype=float)
    d2 = np.asarray(direction_b, dtype=float)
    n1, n2 = np.linalg.norm(d1), np.linalg.norm(d2)
    if n1 <= 1e-12 or n2 <= 1e-12:
        return float(np.linalg.norm(p1 - p2))
    d1, d2 = d1 / n1, d2 / n2
    cross = np.cross(d1, d2)
    if np.linalg.norm(cross) <= 1e-9:
        return float(np.linalg.norm(np.cross(p2 - p1, d1)))
    return float(abs(np.dot(p2 - p1, cross)) / np.linalg.norm(cross))


def _part_iou(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=bool)
    b = np.asarray(b, dtype=bool)
    if a.shape != b.shape:
        return 0.0
    union = int(np.logical_or(a, b).sum())
    if union == 0:
        return 1.0
    return float(np.logical_and(a, b).sum()) / float(union)


def match_parts(first: Mapping[str, np.ndarray],
                second: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Hungarian part matching by mask IoU."""
    from scipy.optimize import linear_sum_assignment

    names_a = sorted(first)
    names_b = sorted(second)
    if not names_a or not names_b:
        return {"pairs": [], "mean_iou": None, "matched": 0}
    matrix = np.array([[_part_iou(first[a], second[b]) for b in names_b]
                       for a in names_a])
    rows, cols = linear_sum_assignment(-matrix)
    pairs = [(names_a[i], names_b[j], float(matrix[i, j]))
             for i, j in zip(rows, cols)]
    return {"pairs": pairs,
            "mean_iou": float(np.mean([value for _, _, value in pairs])),
            "matched": len(pairs)}


def as_giou(states_first: Sequence[Mapping[str, np.ndarray]],
            states_second: Sequence[Mapping[str, np.ndarray]]) -> dict[str, Any]:
    """AS-gIoU: mean matched part IoU over synchronized motion states."""
    if not states_first or not states_second:
        return {"as_giou": None, "states": 0}
    values = []
    for first, second in zip(states_first, states_second):
        matched = match_parts(first, second)
        if matched["mean_iou"] is not None:
            values.append(matched["mean_iou"])
    return {"as_giou": float(np.mean(values)) if values else None,
            "states": len(values)}


def match_joints(recon_joints: Sequence[Mapping[str, Any]],
                 gt_joints: Sequence[Mapping[str, Any]]
                 ) -> dict[str, Any]:
    """Match joints by axis angle + pivot distance (paper E.3.2 protocol)."""
    from scipy.optimize import linear_sum_assignment

    if not recon_joints or not gt_joints:
        return {"pairs": [], "axis_error": None, "pivot_error": None}
    matrix = np.zeros((len(recon_joints), len(gt_joints)))
    for i, recon in enumerate(recon_joints):
        for j, gt in enumerate(gt_joints):
            matrix[i, j] = (axis_angle_error_rad(recon["axis"], gt["axis"])
                            + line_distance(recon["origin"], recon["axis"],
                                            gt["origin"], gt["axis"]))
    rows, cols = linear_sum_assignment(matrix)
    axis_errors = []
    pivot_errors = []
    for i, j in zip(rows, cols):
        recon, gt = recon_joints[i], gt_joints[j]
        axis_errors.append(axis_angle_error_rad(recon["axis"], gt["axis"]))
        pivot_errors.append(line_distance(recon["origin"], recon["axis"],
                                          gt["origin"], gt["axis"]))
    return {"pairs": [(int(i), int(j)) for i, j in zip(rows, cols)],
            "axis_error": float(np.mean(axis_errors)) if axis_errors else None,
            "pivot_error": float(np.mean(pivot_errors)) if pivot_errors else None}


# --------------------------------------------------------------------------
# Phase 5 P4: AOR per paper E.3.2 (CAGE definition)
# --------------------------------------------------------------------------

def sibling_pairs(parent_of: Mapping[str, str | None],
                  link_names: Sequence[str] | None = None
                  ) -> list[tuple[str, str]]:
    """Pairs of links that share the same parent link in the predicted tree.

    A root link has no parent and is never a member; handles are not excluded
    (the SINGAPO handle exclusion applies to part matching, not AOR).
    Pairs are sorted for deterministic output.
    """
    names = set(link_names) if link_names is not None else set(parent_of)
    children: dict[str, list[str]] = {}
    for child, parent in parent_of.items():
        if child not in names or parent is None:
            continue
        if parent not in names:
            continue
        children.setdefault(str(parent), []).append(str(child))
    pairs: list[tuple[str, str]] = []
    for parent in sorted(children):
        kids = sorted(set(children[parent]))
        for i, first in enumerate(kids):
            for second in kids[i + 1:]:
                pairs.append((first, second))
    return sorted(pairs)


def box_iou(box_a: np.ndarray | Sequence[Sequence[float]],
            box_b: np.ndarray | Sequence[Sequence[float]]) -> float:
    """Volume IoU of two axis-aligned boxes given as [[lo],[hi]] or min/max."""
    a = np.asarray(box_a, dtype=float)
    b = np.asarray(box_b, dtype=float)
    if a.shape != (2, 3) or b.shape != (2, 3):
        raise ValueError("boxes must be 2x3 [[min_x,min_y,min_z],[max_x,max_y,max_z]]")
    lo = np.maximum(a[0], b[0])
    hi = np.minimum(a[1], b[1])
    inter_size = np.maximum(0.0, hi - lo)
    inter = float(np.prod(inter_size))
    vol_a = float(np.prod(np.maximum(0.0, a[1] - a[0])))
    vol_b = float(np.prod(np.maximum(0.0, b[1] - b[0])))
    union = vol_a + vol_b - inter
    if union <= 1e-15:
        return 0.0
    return float(min(1.0, max(0.0, inter / union)))


def average_overlap_ratio(state_boxes: Sequence[Mapping[str, Any]],
                          parent_of: Mapping[str, str | None],
                          link_names: Sequence[str] | None = None
                          ) -> dict[str, Any]:
    """AOR: mean box IoU over predicted sibling-part pairs and motion states.

    ``state_boxes`` is one mapping ``link -> [[lo],[hi]]`` (prediction's own
    object frame, before reference-scale alignment) per motion state.  An
    object with no eligible sibling pair scores ``0.0`` (0 is the optimum).
    """
    pairs = sibling_pairs(parent_of, link_names)
    if not pairs:
        return {"aor": 0.0, "pairs": [], "states": len(state_boxes),
                "values": []}
    values = []
    for boxes in state_boxes:
        for first, second in pairs:
            if first not in boxes or second not in boxes:
                continue
            values.append(box_iou(boxes[first], boxes[second]))
    if not values:
        return {"aor": 0.0, "pairs": [list(pair) for pair in pairs],
                "states": len(state_boxes), "values": []}
    aor_value = float(np.mean(values))
    return {"aor": aor_value, "pairs": [list(pair) for pair in pairs],
            "states": len(state_boxes), "values": values}


def aor_from_state_boxes(state_boxes: Sequence[Mapping[str, Any]],
                         parent_of: Mapping[str, str | None],
                         link_names: Sequence[str] | None = None) -> float:
    """Scalar AOR rounded to 4 decimals (paper E.3.2 reporting precision)."""
    return round(average_overlap_ratio(state_boxes, parent_of, link_names)["aor"], 4)
