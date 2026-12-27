"""Phase 16 P2: A.3.3 search-range widening (pure helpers).

Paper A.3.3: "A constant that ends within 2% of an end of its searched range
receives one widened interval in the next round, twice the span, centered on
the bound it reached, and the widening never changes sign; constants still at
a bound after the last round get one more round re-centered at their value."
"""

from __future__ import annotations

DEFAULT_END_BAND_FRACTION = 0.02
DEFAULT_SPAN_MULTIPLIER = 2.0
DEFAULT_MAX_ROUNDS = 3


def bound_hit(lo: float, hi: float, value: float,
              end_band_fraction: float = DEFAULT_END_BAND_FRACTION
              ) -> str | None:
    """Return ``"hi"`` / ``"lo"`` when ``value`` ends within the end band."""
    span = float(hi) - float(lo)
    if span <= 1e-12:
        return None
    tol = float(end_band_fraction) * span
    if float(value) >= float(hi) - tol:
        return "hi"
    if float(value) <= float(lo) + tol:
        return "lo"
    return None


def _clamp_sign(lo: float, hi: float, new_lo: float, new_hi: float
                ) -> tuple[float, float]:
    if lo >= 0.0:
        new_lo = max(new_lo, 0.0)
    if hi <= 0.0:
        new_hi = min(new_hi, 0.0)
    return new_lo, new_hi


def widen_interval(lo: float, hi: float, hit: str,
                   span_multiplier: float = DEFAULT_SPAN_MULTIPLIER
                   ) -> tuple[float, float]:
    """Twice the span, centered on the bound reached, never changes sign."""
    span = float(hi) - float(lo)
    half = 0.5 * float(span_multiplier) * span
    center = float(hi) if hit == "hi" else float(lo)
    return _clamp_sign(float(lo), float(hi), center - half, center + half)


def recenter_interval(lo: float, hi: float, value: float,
                      span_multiplier: float = DEFAULT_SPAN_MULTIPLIER
                      ) -> tuple[float, float]:
    """One more round re-centered at the value (twice the span)."""
    span = float(hi) - float(lo)
    half = 0.5 * float(span_multiplier) * span
    return _clamp_sign(float(lo), float(hi), float(value) - half,
                       float(value) + half)
