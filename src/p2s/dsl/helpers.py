"""Reusable pure geometry helpers (Phase 4 P8, lightweight RSI).

Accepted after the offline clustering review of the Phase 3/4 program corpus
(``docs/phase4/rsi_report.md``).  They are pure functions: no I/O, no global
state, and they never shadow existing DSL names.  Programs import them from
``p2s.dsl.helpers``; receipts record the names through ``helper_used``.
"""

from __future__ import annotations

import math
from typing import Sequence

HELPER_NAMES = (
    "arc_points",
    "bevel_margin",
    "center_z",
    "centered_below",
    "centered_clearance",
    "centered_offset",
    "double_bevel_inset",
    "inner_from_wall",
    "inset_dim",
    "inset_panel",
    "offset_value",
    "place_above",
    "ratio_dim",
    "row_offsets",
    "row_step_half",
    "scaled_dim",
    "stack_top",
    "standing_cylinder",
)


def stack_top(bottom: float, height: float) -> float:
    """Top face of a segment stacked on ``bottom`` with thickness ``height``."""
    return float(bottom) + float(height)


def inset_dim(dim: float, margin: float) -> float:
    """Shrink a dimension by a total ``margin`` (clamped at zero)."""
    return max(0.0, float(dim) - float(margin))


def center_z(height: float, base: float = 0.0, offset: float = 0.0) -> float:
    """Half-height centring: ``base + height/2 - offset``."""
    return float(base) + 0.5 * float(height) - float(offset)


def ratio_dim(dim: float, ratio: float) -> float:
    """Scale a dimension by a unitless ``ratio``."""
    return float(dim) * float(ratio)


def centered_below(top: float, height: float, divisor: float = 2.0) -> float:
    """Centre coordinate of a segment hanging below ``top``.

    ``top`` and ``height`` must use the same length unit (e.g. metres);
    ``divisor`` defaults to 2.0, i.e. half-height centring below ``top``
    (equivalent to ``top - 0.5 * height`` when left at the default).
    Example: ``collar_zc = centered_below(collar_top, collar_H, 2.0)``.
    """
    return top - height / divisor


def place_above(base, height):
    """Top coordinate of a segment stacked above ``base``."""
    return base + height


def scaled_dim(value, factor):
    """Scale a dimension by a unitless factor."""
    return value * factor


def inset_panel(outer, margin):
    """Inner dimension of a panel inset by ``margin``."""
    return outer - margin


def offset_value(value, offset):
    """Shift a coordinate by a constant offset."""
    return value + offset


def centered_clearance(dim, divisor, clearance):
    """Half-dimension minus a constant clearance."""
    return dim / divisor - clearance


def bevel_margin(dim, margin):
    """Dimension reduced by a constant bevel/edge margin (倒角余量)."""
    return dim - margin


def row_step_half(base, extent, divisor=2.0):
    """Row/stack offset: base plus a fraction of an extent (成排半距)."""
    return base + extent / divisor


def centered_offset(dim, divisor, offset):
    """Half-dimension plus a constant offset (居中偏移结构变体)."""
    return dim / divisor + offset


def double_bevel_inset(dim, coeff, extent, margin):
    """Double-sided inset: dim - coeff*extent - margin (倒角双壁内缩)."""
    return dim - coeff * extent - margin


def inner_from_wall(outer: float, thickness: float) -> float:
    """Inner dimension of a hollow wall: outer minus the radial thickness."""
    return max(0.0, float(outer) - float(thickness))


def standing_cylinder(radius: float, height: float,
                      at_z: float = 0.0) -> dict[str, object]:
    """Keyword arguments placing a cylinder upright on a base at ``at_z``.

    Usage: ``link.cylinder(**standing_cylinder(r, h, at_z))``.
    """
    return {"radius": float(radius), "height": float(height),
            "center": (0.0, 0.0, float(at_z) + 0.5 * float(height))}


def arc_points(radius: float, start_deg: float, end_deg: float, count: int,
               center: Sequence[float] = (0.0, 0.0),
               plane: str = "xy") -> list[tuple[float, float, float]]:
    """``count`` points on a circular arc, endpoints included (degrees)."""
    if count < 2:
        raise ValueError("arc_points needs at least two points")
    if plane not in ("xy", "xz", "yz"):
        raise ValueError("plane must be xy, xz or yz")
    if len(center) == 2:
        cx, cy = (float(v) for v in center)
        cz = 0.0
    elif len(center) == 3:
        cx, cy, cz = (float(v) for v in center)
    else:
        raise ValueError("center must have 2 or 3 coordinates")
    start = math.radians(float(start_deg))
    end = math.radians(float(end_deg))
    points = []
    for index in range(int(count)):
        angle = start + (end - start) * index / (int(count) - 1)
        first = float(radius) * math.cos(angle)
        second = float(radius) * math.sin(angle)
        if plane == "xy":
            points.append((cx + first, cy + second, cz))
        elif plane == "xz":
            points.append((cx + first, cy, cz + second))
        else:
            points.append((cx, cy + first, cz + second))
    return points


def row_offsets(count: int, spacing_m: float,
                origin: Sequence[float] = (0.0, 0.0, 0.0),
                facing_deg: float = 0.0) -> list[tuple[float, float, float]]:
    """Positions of a repeated row authored in a program (not copy posing)."""
    if count < 1:
        raise ValueError("row_offsets needs count >= 1")
    angle = math.radians(float(facing_deg))
    direction = (math.sin(angle), math.cos(angle), 0.0)
    ox, oy, oz = (float(v) for v in origin)
    return [(ox + direction[0] * float(spacing_m) * index,
             oy + direction[1] * float(spacing_m) * index,
             oz) for index in range(int(count))]
