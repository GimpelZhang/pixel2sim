"""Phase 8 P1: scene-aggregation policies fixed in protocol.md.

Two families are intentionally different:

* P-Pen / OCD (our defined scene metrics, F6): **worst-case fill over all 9
  scenes** — a failed/undelivered scene takes the worst scene value (P-Pen
  100 %, OCD the worst observed value / caller-supplied fill), then median /
  mean over all scenes.
* Closed / Scene DINOv3 (paper E.3.3 / E.7): **equal weight over valid /
  delivered scenes** — failed scenes are excluded from the mean and listed
  separately as undelivered.

``summary`` computes both so reports can carry the policy explicitly.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

import numpy as np


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def valid_equal_mean(values: Sequence[Any]) -> dict[str, Any]:
    """Equal-weight mean / median over finite values; ``None`` ignored."""
    good = [v for v in (_finite(x) for x in values) if v is not None]
    return {
        "policy": "valid_scene_equal_weight",
        "n_total": len(values),
        "n_valid": len(good),
        "n_missing_or_undelivered": len(values) - len(good),
        "mean": float(np.mean(good)) if good else None,
        "median": float(np.median(good)) if good else None,
        "values": list(values),
    }


def worst_fill_mean(values: Sequence[Any], *, fill: float) -> dict[str, Any]:
    """Mean / median over all scenes with missing values replaced by ``fill``."""
    fill_value = float(fill)
    filled = []
    for value in values:
        number = _finite(value)
        filled.append(fill_value if number is None else number)
    return {
        "policy": "worst_case_fill_all_scenes",
        "n_total": len(values),
        "n_valid": sum(1 for value in values if _finite(value) is not None),
        "n_filled": sum(1 for value in values if _finite(value) is None),
        "fill_value": fill_value,
        "mean": float(np.mean(filled)) if filled else None,
        "median": float(np.median(filled)) if filled else None,
        "values": list(values),
        "filled_values": filled,
    }


def worst_fill_from_observed(values: Sequence[Any], *,
                             direction: str = "max") -> dict[str, Any]:
    """Worst-fill using the worst observed finite value as the fill value."""
    good = [v for v in (_finite(x) for x in values) if v is not None]
    if not good:
        fill = 0.0
    else:
        fill = max(good) if direction == "max" else min(good)
    return worst_fill_mean(values, fill=fill)


def relative_reduction(baseline: float | None, final: float | None) -> float | None:
    """Fractional reduction ``(baseline - final) / |baseline|``."""
    base, new = _finite(baseline), _finite(final)
    if base is None or new is None or abs(base) <= 1e-12:
        return None
    return float((base - new) / abs(base))


def summarize_family(
    per_scene: Mapping[str, Mapping[str, Any]],
    key: str,
    *,
    policy: str,
    fill: float | None = None,
) -> dict[str, Any]:
    """Extract ``key`` per scene and apply the named policy."""
    values = [((per_scene.get(scene) or {}).get(key)) for scene in per_scene]
    if policy in ("valid_equal", "valid_scene_equal_weight"):
        return valid_equal_mean(values)
    if policy == "worst_fill":
        if fill is None:
            raise ValueError("worst_fill requires a fill value")
        return worst_fill_mean(values, fill=fill)
    if policy == "worst_fill_observed":
        return worst_fill_from_observed(values)
    raise ValueError(f"unknown aggregation policy: {policy!r}")
