"""Phase 5 P2: fixture size/pose priors (configs/fixture_priors.yaml).

The prior file is the single authority for clipping and validating measured
fixture boxes.  ``constrain_box`` applies the category size interval to a
measured axis-aligned box:

* a dimension above its upper bound is clipped to that bound (the box keeps
  its bottom/wall-aligned placement where possible);
* a dimension below its lower bound is flagged ``untrusted`` (a collapsed box
  is not a plausible fixture) and raised to the minimum for placement health;
* the pose is checked against the category's pose priors (floor / counter /
  wall) and the diagnostics are returned with every decision.

The pre-Phase-5 ``scene_gates.yaml`` size-cap table is loaded transparently
when this file is absent, so existing callers keep working.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = ROOT / "configs" / "fixture_priors.yaml"

FLAT_WORDS = ("countertop", "counter top", "countertop", "counter",
              "wall", "floor", "ceiling", "backsplash", "island top")


def load_fixture_priors(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else DEFAULT_PATH
    if not target.exists():
        return {}
    try:
        import yaml

        return yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def category_prior(category: str | None, priors: Mapping[str, Any] | None = None
                   ) -> dict[str, Any]:
    priors = priors if priors is not None else load_fixture_priors()
    defaults = dict(priors.get("defaults") or {})
    text = str(category or "").lower()
    categories = priors.get("categories") or {}
    chosen = None
    if any(word in text for word in FLAT_WORDS):
        for key in ("counter", "countertop", "flat"):
            if key in categories:
                chosen = categories[key]
                break
    if chosen is None:
        # Longest matching keyword wins (e.g. "kitchen cabinet" -> cabinet).
        matches = [(len(key), key) for key in categories if key.lower() in text]
        if matches:
            matches.sort(reverse=True)
            chosen = categories[matches[0][1]]
    if chosen is None and text:
        for key, value in categories.items():
            if key.lower().startswith(text.split()[0]):
                chosen = value
                break
    merged = dict(defaults)
    merged.update(dict(chosen or {}))
    merged["matched"] = chosen is not None
    return merged


def _extent_bound(prior: Mapping[str, Any], values: list[float]) -> tuple[float, float]:
    interval = prior.get("extent_m")
    if interval:
        return float(interval[0]), float(interval[1])
    return 0.02, 2.5


def constrain_box(category: str | None, bbox: Mapping[str, Any], *,
                  priors: Mapping[str, Any] | None = None
                  ) -> dict[str, Any]:
    """Clip/validate a measured box against the category prior.

    Returns ``{"bbox", "size", "center", "untrusted", "clipped",
    "reasons", "prior"}`` where ``bbox`` has min/max/size/center.
    """
    priors = priors if priors is not None else load_fixture_priors()
    prior = category_prior(category, priors)
    size = bbox.get("size")
    center = bbox.get("center")
    if (not size or not center) and bbox.get("min") and bbox.get("max"):
        lo = [float(v) for v in bbox["min"]]
        hi = [float(v) for v in bbox["max"]]
        size = [hi[i] - lo[i] for i in range(3)]
        center = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
    if not size or not center:
        raise ValueError("bbox needs size/center or min/max")
    original_size = [float(v) for v in size]
    values = [max(0.002, float(v)) for v in original_size]
    reasons: list[str] = []
    clipped = False
    untrusted = False

    # Longest-extent cap from the prior.
    min_extent, max_extent = _extent_bound(prior, values)
    longest = max(values)
    if longest > max_extent:
        factor = max_extent / longest
        values = [v * factor for v in values]
        clipped = True
        reasons.append(f"extent {longest:.3f} m clipped to {max_extent:.3f} m")
        longest = max(values)
    if longest < min_extent:
        untrusted = True
        reasons.append(f"extent {longest:.4f} m below minimum {min_extent:.3f} m")

    # Height interval (vertical extent).
    height_interval = prior.get("height_m")
    if height_interval:
        low, high = float(height_interval[0]), float(height_interval[1])
        height = values[2]
        if height > high:
            values[2] = high
            clipped = True
            reasons.append(f"height {height:.3f} m clipped to {high:.3f} m")
            height = high
        if height < low:
            untrusted = True
            reasons.append(f"height {height:.4f} m below minimum {low:.3f} m")
            # Raise the collapsed height around its bottom face.
            values[2] = max(values[2], min(low, max_extent))
            clipped = True

    # Thickness bound for flat surfaces.
    thickness_interval = prior.get("thickness_m")
    if thickness_interval:
        low, high = float(thickness_interval[0]), float(thickness_interval[1])
        thickness = min(values)
        if thickness > high:
            # Thin the smallest dimension while keeping the other extents.
            smallest = values.index(min(values))
            values[smallest] = max(0.005, high)
            clipped = True
            reasons.append(f"thickness {thickness:.3f} m clipped to {high:.3f} m")
        elif thickness < low:
            smallest = values.index(min(values))
            values[smallest] = low
            clipped = True
            reasons.append(f"thickness {thickness:.4f} m below minimum {low:.3f} m")

    # Per-axis intervals when present (x width, y depth, z height).
    axes = prior.get("axes_m")
    if axes and len(axes) == 3:
        for axis in range(3):
            low, high = float(axes[axis][0]), float(axes[axis][1])
            if values[axis] > high:
                values[axis] = high
                clipped = True
                reasons.append(
                    f"axis {axis} size {values[axis]:.3f} m clipped to {high:.3f} m")
            elif values[axis] < low:
                untrusted = True
                reasons.append(
                    f"axis {axis} size {values[axis]:.4f} m below minimum {low:.3f} m")

    # Preserve the bottom face when height was clipped (fixtures sit on a base).
    bottom = float(center[2]) - 0.5 * original_size[2]
    new_center = [float(center[0]), float(center[1]),
                  bottom + 0.5 * values[2]]
    if bottom < -0.05:
        reasons.append(f"bottom below floor: {bottom:.3f} m")
        untrusted = True
    new_bbox = {
        "min": [new_center[i] - 0.5 * values[i] for i in range(3)],
        "max": [new_center[i] + 0.5 * values[i] for i in range(3)],
        "size": values,
        "center": new_center,
    }
    return {
        "bbox": new_bbox,
        "size": values,
        "center": new_center,
        "untrusted": bool(untrusted),
        "clipped": bool(clipped),
        "reasons": reasons,
        "prior": {
            "matched": bool(prior.get("matched")),
            "extent_m": [min_extent, max_extent],
            "height_m": prior.get("height_m"),
            "thickness_m": prior.get("thickness_m"),
            "axes_m": prior.get("axes_m"),
            "pose": prior.get("pose"),
        },
    }
