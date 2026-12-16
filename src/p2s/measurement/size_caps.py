"""Category size caps for fallback scene measurements (Phase 3 C5 repair).

A depth-region fallback can return a box that spans the whole quadrant (a 2.9 m
"dishwasher").  These caps reject structurally impossible fallback boxes; the
coordinator then leaves the object unresolved instead of integrating it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

DEFAULT_CAPS: dict[str, Any] = {
    "default_max_extent_m": 2.5,
    "flat_max_thickness_m": 0.10,
    "flat_max_extent_m": 8.0,
    "classes": {
        "dishwasher": 1.2,
        "oven": 1.2,
        "cabinet": 1.2,
        "drawer": 1.2,
        "sink": 1.2,
        "stovetop": 1.2,
        "cooktop": 1.2,
        "faucet": 0.5,
        "knob": 0.5,
        "handle": 0.5,
        "switch": 0.5,
        "valve": 0.5,
    },
}

FLAT_WORDS = ("countertop", "counter top", "wall", "floor", "ceiling",
              "backsplash", "island top")


def _caps_from_fixture_priors(path: str | Path) -> dict[str, Any] | None:
    """Map configs/fixture_priors.yaml to the legacy caps structure."""
    target = Path(path)
    if not target.exists():
        return None
    try:
        import yaml

        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception:
        return None
    categories = data.get("categories") or {}
    if not isinstance(categories, Mapping) or not categories:
        return None
    caps = {**DEFAULT_CAPS, "classes": {}}
    defaults = data.get("defaults") or {}
    extent = defaults.get("extent_m")
    if extent:
        caps["default_max_extent_m"] = float(extent[1])
    for key, value in categories.items():
        if not isinstance(value, Mapping):
            continue
        interval = value.get("extent_m")
        if interval:
            caps["classes"][str(key)] = float(interval[1])
    counter = categories.get("counter") or {}
    if isinstance(counter, Mapping):
        thickness = counter.get("thickness_m")
        if thickness:
            caps["flat_max_thickness_m"] = float(thickness[1])
        extent_counter = counter.get("extent_m")
        if extent_counter:
            caps["flat_max_extent_m"] = float(extent_counter[1])
    return caps


def load_size_caps(path: str | Path | None = None) -> dict[str, Any]:
    """Load size caps; fixture_priors.yaml is authoritative when present."""
    configs = Path(__file__).resolve().parents[3] / "configs"
    primary = _caps_from_fixture_priors(
        Path(path) if path is not None and Path(path).name == "fixture_priors.yaml"
        else configs / "fixture_priors.yaml")
    if primary is not None:
        return primary
    caps = {**DEFAULT_CAPS, "classes": dict(DEFAULT_CAPS["classes"])}
    if path is None:
        path = configs / "scene_gates.yaml"
    path = Path(path)
    if not path.exists():
        return caps
    try:
        import yaml

        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return caps
    for key in ("default_max_extent_m", "flat_max_thickness_m",
                "flat_max_extent_m"):
        if key in data:
            caps[key] = float(data[key])
    if isinstance(data.get("size_caps"), Mapping):
        caps["classes"].update(data["size_caps"])
    return caps


def check_size(category: str | None, size: Any, *,
               caps: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return {"ok", "reason", "limit_m"} for a measured box (metres)."""
    caps = caps or load_size_caps()
    values = [float(v) for v in size]
    text = (category or "").lower()
    longest = max(values)
    if any(word in text for word in FLAT_WORDS):
        thickness = min(values)
        limit = float(caps["flat_max_thickness_m"])
        extent = float(caps["flat_max_extent_m"])
        ok = thickness <= limit and longest <= extent
        return {"ok": ok, "limit_m": limit,
                "reason": ("flat surface thickness/extent within cap"
                           if ok else
                           f"flat surface thickness {thickness:.3f} m or "
                           f"extent {longest:.3f} m exceeds cap")}
    limit = None
    for word, cap in caps["classes"].items():
        if word in text:
            limit = float(cap)
            break
    if limit is None:
        limit = float(caps["default_max_extent_m"])
    ok = longest <= limit
    return {"ok": ok, "limit_m": limit,
            "reason": ("within size cap" if ok else
                       f"longest extent {longest:.3f} m exceeds "
                       f"{limit:.3f} m cap for {text or 'unknown'}")}
