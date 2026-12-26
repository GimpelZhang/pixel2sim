"""Phase 16 P1: per-frame camera corrections for the joint twin search (A.3.3).

Paper A.3.3 scene lane: "One twin search can carry a label's constants, the
x, y, and yaw of its declared rigid bodies ..., and, on request, per-frame
camera corrections (within +-2 deg and +-3 cm per axis), so shape, pose, and
cameras are fitted jointly by the same search."

The correction is a camera-frame rigid perturbation ``dT = [Rc | tc]`` composed
with the runtime world-to-camera matrix ``T`` as ``T' = dT @ T`` (OpenCV
convention: ``p_cam = R p_world + t``).  Each view has 6 normalised variables
``u in [0, 1]^6`` (rpy 3 axes, translation 3 axes); ``u = 0.5`` is the identity
correction.  Bounds: +-``CAMERA_ROT_DEG`` per axis and +-``CAMERA_TRANS_M`` per
axis.  The switch defaults OFF; set ``P2S_CAMERA_CORRECTION=1`` to enable
(same env-switch pattern as ``p2s.scene.phase8_arms.fit_enabled``).

All tensors are differentiable so the same CEM + Adam search can optimise
constants, pose and camera corrections jointly.  Out-of-bounds corrections are
projected back into the box (a rejected out-of-bounds step never survives) and
admission rejects any non-finite/out-of-bounds state.
"""

from __future__ import annotations

import copy
import math
import os
from typing import Any, Mapping, Sequence

import torch

CAMERA_ROT_DEG = 2.0
CAMERA_TRANS_M = 0.03
CAMERA_ROT_RAD = math.radians(CAMERA_ROT_DEG)
CAMERA_DOF = 6
CAMERA_UNIT_IDENTITY = 0.5


def camera_correction_enabled() -> bool:
    """Env switch (default OFF) for Phase 16 P1 camera corrections."""
    return str(os.environ.get("P2S_CAMERA_CORRECTION") or "").strip().lower() in (
        "1", "true", "yes", "on")


def rotation_matrix_from_rpy(rpy: torch.Tensor) -> torch.Tensor:
    """Differentiable xyz-euler rotation matrix (..., 3) -> (..., 3, 3)."""
    roll, pitch, yaw = rpy[..., 0], rpy[..., 1], rpy[..., 2]
    cr, sr = torch.cos(roll), torch.sin(roll)
    cp, sp = torch.cos(pitch), torch.sin(pitch)
    cy, sy = torch.cos(yaw), torch.sin(yaw)
    zero = torch.zeros_like(roll)
    one = torch.ones_like(roll)
    rx = torch.stack([
        torch.stack([one, zero, zero], -1),
        torch.stack([zero, cr, -sr], -1),
        torch.stack([zero, sr, cr], -1)], -2)
    ry = torch.stack([
        torch.stack([cp, zero, sp], -1),
        torch.stack([zero, one, zero], -1),
        torch.stack([-sp, zero, cp], -1)], -2)
    rz = torch.stack([
        torch.stack([cy, -sy, zero], -1),
        torch.stack([sy, cy, zero], -1),
        torch.stack([zero, zero, one], -1)], -2)
    return rz @ ry @ rx


def corrections_from_units(units: torch.Tensor
                           ) -> tuple[torch.Tensor, torch.Tensor]:
    """Normalised units (..., V, 6) in [0,1] -> (rpy (...,V,3) rad,
    translation (...,V,3) m).  u=0.5 maps to the identity correction."""
    rpy = (units[..., :3] * 2.0 - 1.0) * CAMERA_ROT_RAD
    trans = (units[..., 3:6] * 2.0 - 1.0) * CAMERA_TRANS_M
    return rpy, trans


def units_from_corrections(rpy_rad: Sequence[float],
                           trans_m: Sequence[float]) -> list[float]:
    """Inverse of ``corrections_from_units`` for a single view."""
    out = []
    for value in rpy_rad:
        out.append(min(1.0, max(0.0, float(value) / CAMERA_ROT_RAD * 0.5 + 0.5)))
    for value in trans_m:
        out.append(min(1.0, max(0.0, float(value) / CAMERA_TRANS_M * 0.5 + 0.5)))
    return out


def corrections_unit_dict(unit: Sequence[float]) -> dict[str, Any]:
    """Normalised unit -> human-readable correction (deg / m)."""
    rpy, trans = corrections_from_units(
        torch.tensor([list(unit)], dtype=torch.float64))
    return {
        "rpy_deg": [math.degrees(float(v)) for v in rpy[0]],
        "translation_m": [float(v) for v in trans[0]],
        "unit": [float(v) for v in unit],
    }


def corrected_transforms(base_T: torch.Tensor, units: torch.Tensor
                         ) -> torch.Tensor:
    """Compose camera-frame corrections with base world-to-camera matrices.

    ``base_T``: (V, 3, 4) or (4, 4); ``units``: (..., V, 6) in [0,1].
    Returns (..., V, 3, 4) differentiable in ``units``.
    """
    if base_T.dim() == 2:
        base_T = base_T[:3, :4]
    base_T = base_T[..., :3, :4]
    rpy, trans = corrections_from_units(units)
    rot = rotation_matrix_from_rpy(rpy)               # (..., V, 3, 3)
    base_rot = base_T[..., :3, :3]
    base_trans = base_T[..., :3, 3]
    new_rot = rot @ base_rot
    new_trans = torch.einsum("...ij,...j->...i", rot, base_trans) + trans
    return torch.cat([new_rot, new_trans.unsqueeze(-1)], dim=-1)


def corrections_in_bounds(units: torch.Tensor, *, tol: float = 1e-6) -> bool:
    values = units.detach().reshape(-1)
    return bool(torch.isfinite(values).all()
                and float(values.min()) >= -tol
                and float(values.max()) <= 1.0 + tol)


def apply_units_to_cameras(cameras: Mapping[str, Any],
                           units_by_view: Mapping[str, Sequence[float]]
                           ) -> dict[str, Any]:
    """Return a deep-copied cameras dict with the corrections composed in."""
    out = copy.deepcopy(dict(cameras))
    views = out.get("views") or []
    applied: dict[str, Any] = {}
    for index, view in enumerate(views):
        name = str(view.get("name"))
        unit = units_by_view.get(name)
        if unit is None:
            continue
        rpy, trans = corrections_from_units(
            torch.tensor([list(unit)], dtype=torch.float64))
        rot = rotation_matrix_from_rpy(rpy)[0].numpy()
        t = trans[0].numpy()
        base = torch.tensor(view["T_world_to_cam"], dtype=torch.float64)
        base = base[:3, :4]
        new_rot = rot @ base[:3, :3].numpy()
        new_trans = rot @ base[:3, 3].numpy() + t
        new_T = torch.eye(4, dtype=torch.float64)
        new_T[:3, :3] = torch.tensor(new_rot)
        new_T[:3, 3] = torch.tensor(new_trans)
        view["T_world_to_cam"] = new_T.numpy().tolist()
        applied[name] = corrections_unit_dict(unit)
    out["camera_corrections"] = {
        "stage": "phase16_p1_camera_corrections",
        "bounds": {"rotation_deg": CAMERA_ROT_DEG,
                   "translation_m": CAMERA_TRANS_M},
        "per_view": applied,
    }
    return out


def revised_camera_error_vs_gt(estimated: Mapping[str, Any],
                               revised: Mapping[str, Any],
                               gt: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluation-side diagnostic only: per-view camera error vs GT.

    Each camera set (before = estimated, after = revised) is aligned to the
    GT rig by its own Umeyama similarity (the runtime cameras live in the
    runtime frame; raw matrices are never directly comparable).  Never fed
    back into fitting/runtime (spec §1 rule 3).
    """
    import numpy as np

    from tools.phase8.eval_camera_quality import (
        _center_and_rotation, _rotation_error_deg, umeyama_similarity)

    def _by_name(doc: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
        return {str(v.get("name")): v for v in (doc.get("views") or [])}

    gt_views = _by_name(gt)
    common = [n for n in gt_views if n in _by_name(estimated)
              and n in _by_name(revised)]
    if not common:
        return {"per_view": {}, "median_before_rotation_deg": None,
                "median_after_rotation_deg": None,
                "median_before_translation_m": None,
                "median_after_translation_m": None,
                "note": "evaluation-side diagnostic only; never fed back"}

    def _errors(doc: Mapping[str, Any]) -> dict[str, dict[str, float]]:
        est_views = _by_name(doc)
        est_c, est_r, gt_c, gt_r = [], [], [], []
        for name in common:
            c, r = _center_and_rotation(dict(est_views[name]))
            est_c.append(c)
            est_r.append(r)
            c, r = _center_and_rotation(dict(gt_views[name]))
            gt_c.append(c)
            gt_r.append(r)
        est_c = np.stack(est_c)
        gt_c = np.stack(gt_c)
        sim = umeyama_similarity(est_c, gt_c)
        R = np.asarray(sim["rotation"], dtype=float)
        sc = float(sim["scale"])
        t = np.asarray(sim["translation"], dtype=float)
        out = {}
        for i, name in enumerate(common):
            aligned_c = sc * (R @ est_c[i]) + t
            trans_err = float(np.linalg.norm(aligned_c - gt_c[i]))
            aligned_wc = est_r[i] @ R.T
            rot_err = _rotation_error_deg(aligned_wc, gt_r[i])
            out[name] = {"rotation_deg": rot_err,
                         "translation_m": trans_err}
        return out

    before = _errors(estimated)
    after = _errors(revised)
    rows = {name: {"before": before[name], "after": after[name]}
            for name in common}

    def _median_side(side: str, field: str) -> float | None:
        vals = [r[side][field] for r in rows.values()
                if r[side].get(field) is not None]
        return float(np.median(vals)) if vals else None

    return {
        "per_view": rows,
        "median_before_rotation_deg": _median_side("before", "rotation_deg"),
        "median_after_rotation_deg": _median_side("after", "rotation_deg"),
        "median_before_translation_m": _median_side("before", "translation_m"),
        "median_after_translation_m": _median_side("after", "translation_m"),
        "note": "evaluation-side diagnostic only; never fed back; "
                "each side aligned to GT by its own Umeyama similarity",
    }
