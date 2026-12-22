"""Parameter bounds, pose vectors and mesh-stretch checks (P7)."""

from __future__ import annotations

import math
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import torch

from p2s.dsl.twin.scene import TwinProgram, TwinScene

# Phase 7 P5 fix: the optimizer searches 5D pose (rpy 3 + lateral x/y 2) so the
# verified D1 baseline stays bit-identical.  The world placement height/depth
# z is an external offset from the measured box centre (initial_pose.xyz[2]);
# scene construction and pose outputs read it from this context variable.
POSE_Z_OFFSET: ContextVar[float] = ContextVar("p2s_pose_z_offset", default=0.0)
# Phase 8 scene-scale placement: the searched lateral x/y offsets are centred
# on this measured world base (default (0, 0) keeps all Phase 1-7 callers
# bit-identical).
POSE_XY_BASE: ContextVar[tuple[float, float]] = ContextVar(
    "p2s_pose_xy_base", default=(0.0, 0.0))


def _resolve_z_offset(z_offset: float | None) -> float:
    if z_offset is None:
        return float(POSE_Z_OFFSET.get())
    return float(z_offset)


def _resolve_xy_base() -> tuple[float, float]:
    base = POSE_XY_BASE.get()
    return float(base[0]), float(base[1])


@dataclass
class ParamBounds:
    name: str
    initial: float
    lo: float
    hi: float
    declared: bool

    @property
    def width(self) -> float:
        return self.hi - self.lo


def bounds_for(name: str, meta: Mapping[str, Any], relative: float = 0.25,
               absolute: float = 0.025) -> ParamBounds:
    value = float(meta["value"])
    if meta.get("bounds") is not None:
        lo, hi = (float(v) for v in meta["bounds"])
        return ParamBounds(name, value, lo, hi, True)
    half = max(relative * abs(value), absolute)
    lo, hi = value - half, value + half
    if value > 0:
        lo = max(lo, 0.0)
    elif value < 0:
        hi = min(hi, 0.0)
    else:
        lo, hi = 0.0, absolute
    return ParamBounds(name, value, lo, hi, False)


def all_bounds(program: TwinProgram, relative: float = 0.25,
               absolute: float = 0.025) -> dict[str, ParamBounds]:
    from p2s.dsl.twin.scene import run_program
    spec = run_program(program.source, None)
    return {name: bounds_for(name, meta, relative, absolute)
            for name, meta in spec.params.items()}


# --- pose ------------------------------------------------------------------

POSE_ROT = math.radians(20.0)
POSE_TRANS = 0.2


def pose_from_unit(u: torch.Tensor, *, z_offset: float | None = None
                   ) -> tuple[torch.Tensor, torch.Tensor]:
    """u: (..., 5) in [0,1] -> (xyz (3,), rpy (3,)).

    The lateral x/y are the searched 2D translation; z is the external
    placement offset (measured box centre z), not a search variable.
    """
    rpy = (u[..., 0:3] * 2.0 - 1.0) * POSE_ROT
    z = torch.full_like(u[..., 3], _resolve_z_offset(z_offset))
    base_x, base_y = _resolve_xy_base()
    xyz = torch.stack([base_x + (u[..., 3] * 2.0 - 1.0) * POSE_TRANS,
                       base_y + (u[..., 4] * 2.0 - 1.0) * POSE_TRANS,
                       z], dim=-1)
    return xyz, rpy


def pose_from_raw(raw: torch.Tensor, *, z_offset: float | None = None
                  ) -> tuple[torch.Tensor, torch.Tensor]:
    rpy = torch.tanh(raw[..., 0:3]) * POSE_ROT
    z = torch.full_like(raw[..., 3], _resolve_z_offset(z_offset))
    base_x, base_y = _resolve_xy_base()
    xyz = torch.stack([base_x + torch.tanh(raw[..., 3]) * POSE_TRANS,
                       base_y + torch.tanh(raw[..., 4]) * POSE_TRANS,
                       z], dim=-1)
    return xyz, rpy


def pose_to_unit(rpy: Sequence[float], xyz: Sequence[float],
                 *, z_offset: float | None = None) -> torch.Tensor:
    """Inverse of `pose_from_unit` for an initial measured pose.

    The measured z is carried as the external placement offset (default: the
    active ``POSE_Z_OFFSET`` context); only rpy and lateral x/y map into the
    5D unit vector (lateral offsets are relative to ``POSE_XY_BASE``).
    """
    base_x, base_y = _resolve_xy_base()
    r = torch.tensor([float(v) / POSE_ROT for v in rpy], dtype=torch.float32)
    t = torch.tensor([(float(xyz[0]) - base_x) / POSE_TRANS,
                      (float(xyz[1]) - base_y) / POSE_TRANS],
                     dtype=torch.float32)
    u = torch.cat([(r.clamp(-1.0, 1.0) + 1.0) / 2.0,
                   (t.clamp(-1.0, 1.0) + 1.0) / 2.0])
    return u.clamp(0.0, 1.0)


def pose_in_bounds(rpy, xyz, *, z_offset: float | None = None) -> bool:
    """Three-dimensional pose bounds check (rpy + xyz relative to base/z)."""
    xyz_t = torch.as_tensor(xyz, dtype=torch.float32).flatten()
    base_x, base_y = _resolve_xy_base()
    if xyz_t.numel() == 3:
        z_resolved = _resolve_z_offset(z_offset)
        z_delta = float(torch.as_tensor(
            xyz_t[2] - z_resolved).abs())
        lateral_ok = (abs(float(xyz_t[0]) - base_x) <= POSE_TRANS + 1e-9
                      and abs(float(xyz_t[1]) - base_y) <= POSE_TRANS + 1e-9)
        xyz_ok = lateral_ok and z_delta <= POSE_TRANS + 1e-9
    else:
        xyz_ok = float(xyz_t.abs().max()) <= POSE_TRANS + 1e-9
    return (float(torch.as_tensor(rpy).abs().max()) <= POSE_ROT + 1e-9
            and bool(xyz_ok))


# --- mesh stretch ----------------------------------------------------------

def _edges(faces: torch.Tensor) -> torch.Tensor:
    edges = torch.cat([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], dim=0)
    edges = torch.sort(edges, dim=1).values
    return torch.unique(edges, dim=0)


def _edge_lengths(scene: TwinScene) -> torch.Tensor:
    verts = scene.world_verts().detach()
    faces = scene.faces().detach()
    edges = _edges(faces)
    return torch.linalg.vector_norm(verts[edges[:, 0]] - verts[edges[:, 1]], dim=1)


def edge_growth(initial: TwinScene, candidate: TwinScene) -> tuple[float, float]:
    """Return (raw max edge growth, bbox-normalized growth ratio)."""
    base = _edge_lengths(initial)
    cand = _edge_lengths(candidate)
    valid = base > 1e-9
    if not bool(valid.any()):
        return 1.0, 1.0
    raw = float((cand[valid] / base[valid]).max())
    lo0, hi0 = initial.bbox()
    lo1, hi1 = candidate.bbox()
    base_dim = (hi0 - lo0).clamp_min(1e-6)
    cand_dim = (hi1 - lo1)
    bbox_growth = float((cand_dim / base_dim).max())
    normalized = raw / max(1.0, bbox_growth)
    return raw, normalized
