"""Phase 16 P2: admission clauses priced as hinges in the CEM objective.

Paper A.3.3: "Search is bounded cross-entropy sampling over silhouette,
contour, and applicable depth and interior terms, with admission's clauses
priced as hinges."

The P0-frozen weight table (``configs/gate_p16.yaml::F2.prereg.
hinge_admission``, design ruling 2026-12-26) prices every admission clause as a
squared hinge with equal weight 1.0:

  * ``mean_iou_gain``:    max(0, 0.002 - (mean_iou_cand - mean_iou_init))^2
  * ``worst_view_drop``:  max(0, (iou_init[argmin_init] - iou_cand[argmin_init]) - 0.02)^2
  * ``any_view_drop``:    max(0, max_v(iou_init[v] - iou_cand[v]) - 0.05)^2
  * ``edge_growth_ratio``: max(0, norm_edge - 2.0)^2
  * ``pose_bounds``:      max(0, |rpy|_max/20deg - 1)^2 + max(0, |t|_max/0.2)^2
  * ``param_bounds``:     sum_c (max(0, lo_c - v_c)^2 + max(0, v_c - hi_c)^2)

Weights are frozen at P0 and never tuned mid-run.  The module exposes pure
functions so the objective is unit-testable without a GPU.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import torch

HINGE_WEIGHT = 1.0
HINGE_WEIGHTS = {
    "mean_iou_gain": 1.0,
    "worst_view_drop": 1.0,
    "any_view_drop": 1.0,
    "edge_growth": 1.0,
    "pose_bounds": 1.0,
    "param_bounds": 1.0,
}
DEFAULT_CLAUSES = {
    "mean_iou_gain": 0.002,
    "worst_view_drop": 0.02,
    "any_view_drop": 0.05,
    "edge_growth_ratio": 2.0,
    "pose_rotation_deg": 20.0,
    "pose_translation_m": 0.2,
}


def clause_thresholds(config: Mapping[str, Any] | None = None) -> dict[str, float]:
    """Read the admission clause thresholds from the optimizer config."""
    admission = dict((config or {}).get("admission") or {})
    return {
        "mean_iou_gain": float(admission.get(
            "min_mean_iou_gain", DEFAULT_CLAUSES["mean_iou_gain"])),
        "worst_view_drop": float(admission.get(
            "max_worst_view_drop", DEFAULT_CLAUSES["worst_view_drop"])),
        "any_view_drop": float(admission.get(
            "max_any_view_drop", DEFAULT_CLAUSES["any_view_drop"])),
        "edge_growth_ratio": float(admission.get(
            "max_edge_growth_ratio", DEFAULT_CLAUSES["edge_growth_ratio"])),
        "pose_rotation_deg": float(admission.get(
            "max_rotation_deg", DEFAULT_CLAUSES["pose_rotation_deg"])),
        "pose_translation_m": float(admission.get(
            "max_translation_m", DEFAULT_CLAUSES["pose_translation_m"])),
    }


def hinge_losses(iou_cand: torch.Tensor, iou_init: torch.Tensor,
                 edge_norm: torch.Tensor,
                 thresholds: Mapping[str, float]) -> torch.Tensor:
    """Per-candidate squared-hinge total for the IoU and edge clauses.

    ``iou_cand``: (B, V); ``iou_init``: (V,); ``edge_norm``: (B,).
    Returns (B,) total hinge penalty (weights all equal 1.0).
    """
    if iou_init.numel() == 0:
        zero = torch.zeros(iou_cand.shape[0], dtype=iou_cand.dtype,
                           device=iou_cand.device)
    else:
        init = iou_init.to(device=iou_cand.device, dtype=iou_cand.dtype)
        mean_init = init.mean()
        mean_cand = iou_cand.mean(dim=1)
        h_gain = torch.clamp(
            thresholds["mean_iou_gain"] - (mean_cand - mean_init), min=0.0) ** 2
        worst_idx = int(torch.argmin(init).item())
        h_worst = torch.clamp(
            (init[worst_idx] - iou_cand[:, worst_idx])
            - thresholds["worst_view_drop"], min=0.0) ** 2
        drops = init.unsqueeze(0) - iou_cand
        h_any = torch.clamp(
            drops.max(dim=1).values - thresholds["any_view_drop"],
            min=0.0) ** 2
        zero = h_gain + h_worst + h_any
    h_edge = torch.clamp(
        edge_norm.to(device=iou_cand.device, dtype=iou_cand.dtype)
        - thresholds["edge_growth_ratio"], min=0.0) ** 2
    return zero + h_edge


def pose_bounds_hinge(rpy: Sequence[float], xyz: Sequence[float],
                      thresholds: Mapping[str, float] | None = None) -> float:
    """Squared hinge for the pose bounds clause (zero inside the box)."""
    th = thresholds or DEFAULT_CLAUSES
    rot_limit = math.radians(float(th["pose_rotation_deg"]))
    trans_limit = float(th["pose_translation_m"])
    h = 0.0
    if rot_limit > 0:
        h += max(0.0, max(abs(float(v)) for v in rpy) / rot_limit - 1.0) ** 2
    if trans_limit > 0:
        h += max(0.0, max(abs(float(v)) for v in xyz) / trans_limit - 1.0) ** 2
    return float(h)


def param_bounds_hinge(values: Mapping[str, float],
                       bounds: Mapping[str, Any]) -> float:
    """Squared hinge for the param bounds clause (zero inside the box)."""
    total = 0.0
    for name, bound in bounds.items():
        if name not in values:
            continue
        if hasattr(bound, "lo"):
            lo, hi = float(bound.lo), float(bound.hi)
        else:
            lo, hi = float(bound[0]), float(bound[1])
        value = float(values[name])
        total += max(0.0, lo - value) ** 2 + max(0.0, value - hi) ** 2
    return float(total)


def hinge_objective_record(enabled: bool,
                           thresholds: Mapping[str, float] | None = None
                           ) -> dict[str, Any]:
    """Machine-readable descriptor stored in fit.json for the ledger."""
    return {
        "enabled": bool(enabled),
        "form": "squared_hinge",
        "weights": dict(HINGE_WEIGHTS) if enabled else {},
        "thresholds": dict(thresholds or DEFAULT_CLAUSES),
        "weights_frozen_at_p0": True,
        "no_weight_tuning_mid_run": True,
    }
