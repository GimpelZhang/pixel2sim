"""Phase 7 P1: the single C5 scene-gate predicate for the whole repository.

Every tool, runner and report MUST evaluate the scene gate through this module
(``c5_passed`` / ``c5_from_scan``).  Writing a second predicate elsewhere is a
defect (Phase 7 plan section 4).

Predicate (verbatim from the Phase 7 plan, F4):

    ppen_percent < 3.0
    and checked_pairs > 0
    and abs(max_penetration_m) <= 0.05
    and interaction.ok

``ppen_percent`` / ``max_penetration_m`` come from the single P-Pen source
``p2s.scene.scan.scene_scan`` (penetration distances are negative; a deep
overlap is ``max_penetration_m = -0.061`` and MUST fail the absolute value
check).  Phase 6 had drifted implementations that compared
``float(max_pen) <= 0.05`` without ``abs`` (always true for negative values);
this module supersedes all of them.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

PPEN_MAX_PERCENT = 3.0
MAX_PENETRATION_LIMIT_M = 0.05


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def c5_passed(
    *,
    ppen_percent: Any,
    checked_pairs: Any,
    max_penetration_m: Any,
    interaction_ok: Any,
    ppen_max_percent: float = PPEN_MAX_PERCENT,
    max_penetration_limit_m: float = MAX_PENETRATION_LIMIT_M,
) -> bool:
    """Return True only when the unified C5 predicate holds.

    Missing / non-finite inputs and ``checked_pairs <= 0`` (empty gate) fail
    closed.  The penetration limit is applied to the absolute value.
    """
    ppen = _finite(ppen_percent)
    max_pen = _finite(max_penetration_m)
    try:
        checked = int(checked_pairs)
    except (TypeError, ValueError):
        checked = 0
    limit = _finite(max_penetration_limit_m)
    ppen_limit = _finite(ppen_max_percent)
    if ppen is None or max_pen is None or limit is None or ppen_limit is None:
        return False
    if not bool(interaction_ok):
        return False
    return bool(ppen < ppen_limit and checked > 0
                and abs(max_pen) <= limit)


def c5_from_scan(
    scan: Mapping[str, Any] | None,
    interaction: Mapping[str, Any] | bool | None,
    *,
    ppen_max_percent: float | None = None,
    max_penetration_limit_m: float | None = None,
) -> bool:
    """Evaluate C5 from a ``scene_scan`` result and an interaction report."""
    payload = scan or {}
    if isinstance(interaction, Mapping):
        interaction_ok = interaction.get("ok")
    else:
        interaction_ok = interaction
    ppen_limit = (payload.get("ppen_max_percent")
                  if ppen_max_percent is None else ppen_max_percent)
    pen_limit = (payload.get("max_penetration_limit_m")
                 if max_penetration_limit_m is None else max_penetration_limit_m)
    return c5_passed(
        ppen_percent=payload.get("ppen_percent"),
        checked_pairs=payload.get("checked_pairs"),
        max_penetration_m=payload.get("max_penetration_m"),
        interaction_ok=interaction_ok,
        ppen_max_percent=(PPEN_MAX_PERCENT if ppen_limit is None else ppen_limit),
        max_penetration_limit_m=(
            MAX_PENETRATION_LIMIT_M if pen_limit is None else pen_limit),
    )


def c5_details(
    scan: Mapping[str, Any] | None,
    interaction: Mapping[str, Any] | bool | None,
) -> dict[str, Any]:
    """Boolean verdict plus the raw inputs, for evidence files and reports."""
    payload = scan or {}
    if isinstance(interaction, Mapping):
        interaction_ok = interaction.get("ok")
    else:
        interaction_ok = interaction
    ok = c5_from_scan(payload, interaction)
    return {
        "ok": ok,
        "ppen_percent": payload.get("ppen_percent"),
        "checked_pairs": payload.get("checked_pairs"),
        "max_penetration_m": payload.get("max_penetration_m"),
        "interaction_ok": interaction_ok,
        "predicate": ("ppen_percent < 3.0 and checked_pairs > 0 and "
                      "abs(max_penetration_m) <= 0.05 and interaction.ok"),
    }
