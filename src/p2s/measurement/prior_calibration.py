"""Phase 12 P1: prior calibration with purity + confidence-weighted clipping.

Pure geometry/statistics, deterministic, zero model calls, GT-free at runtime.

Allowed revision sources for ``configs/fixture_priors.yaml`` intervals
(Phase 12 plan §4 prior-purity hard rule):

1. **public specs** — the documented category ranges already in the YAML
   (``source`` fields / public appliance & furniture dimensions);
2. **cross-object measurement statistics without GT matching** — raw
   (unconstrained) evidence boxes of objects predicted with the same category
   across the 9 synthetic scenes (no GT object is consulted; only predicted
   category labels and runtime evidence);
3. **unsupervised measurement quantiles** — per-axis empirical quantiles of
   those raw boxes.

GT metric feedback is never used to tune intervals (the runner never reads GT).

``calibrate_priors`` widens a category interval only when the unsupervised
cross-object evidence supports it (>= ``min_observations`` raw boxes): the
upper extent/height bound becomes ``max(public_upper, q_hi)`` capped at
``max_extent_cap`` (metres); the lower bound is never tightened.  Every
revision records its source and numbers.

``constrain_box_confident`` implements confidence-weighted clipping: a box is
clipped against the calibrated prior only when the measurement confidence is
high (``n_views >= min_views`` and the box is not marked untrusted); a
low-confidence box is returned unchanged (``skipped_low_confidence=True``) —
"低置信不裁剪".
"""

from __future__ import annotations

import copy
import math
from typing import Any, Iterable, Mapping, Sequence

from p2s.measurement.fixture_priors import category_prior, constrain_box

PRIOR_PURITY_SOURCES = (
    "public_spec",
    "cross_object_stats_without_gt_match",
    "unsupervised_measurement_quantiles",
)
DEFAULT_MIN_OBSERVATIONS = 3
DEFAULT_Q_HI = 90.0
DEFAULT_MAX_EXTENT_CAP_M = 4.0


def _quantile(values: Sequence[float], q: float) -> float | None:
    vals = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = (len(vals) - 1) * (q / 100.0)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    frac = pos - lo
    return vals[lo] * (1.0 - frac) + vals[hi] * frac


def match_category_key(category: str | None, priors: Mapping[str, Any] | None) -> str | None:
    """Return the YAML category key that ``category_prior`` would match."""
    text = str(category or "").lower()
    cats = (priors or {}).get("categories") or {}
    flat_words = ("countertop", "counter top", "countertop", "counter",
                  "wall", "floor", "ceiling", "backsplash", "island top")
    if any(word in text for word in flat_words):
        for key in ("counter", "countertop", "flat"):
            if key in cats:
                return key
    matches = [(len(key), key) for key in cats if key.lower() in text]
    if matches:
        matches.sort(reverse=True)
        return matches[0][1]
    if text:
        for key in cats:
            if key.lower().startswith(text.split()[0]):
                return key
    return None


def collect_raw_extents(observations: Iterable[Mapping[str, Any]],
                        priors: Mapping[str, Any] | None = None
                        ) -> dict[str, dict[str, Any]]:
    """Per-category raw extent/height statistics (cross-object, no GT).

    ``observations`` are dicts ``{"category": str, "size": [x, y, z]}`` from
    unconstrained evidence boxes.  Returns ``{category_key: {...stats...}}``.
    """
    stats: dict[str, dict[str, Any]] = {}
    for obs in observations:
        size = [float(v) for v in (obs.get("size") or []) if v is not None]
        if len(size) != 3:
            continue
        key = match_category_key(obs.get("category"), priors)
        if key is None:
            continue
        entry = stats.setdefault(key, {"extents": [], "heights": [], "sizes": [],
                                       "categories": set()})
        entry["extents"].append(max(size))
        entry["heights"].append(size[2])
        entry["sizes"].append(size)
        entry["categories"].add(str(obs.get("category")))
    out: dict[str, dict[str, Any]] = {}
    for key, entry in stats.items():
        out[key] = {
            "n": len(entry["extents"]),
            "categories": sorted(entry["categories"]),
            "extent_q05": _quantile(entry["extents"], 5.0),
            "extent_q50": _quantile(entry["extents"], 50.0),
            "extent_q90": _quantile(entry["extents"], 90.0),
            "extent_q95": _quantile(entry["extents"], 95.0),
            "extent_max": max(entry["extents"]),
            "height_q05": _quantile(entry["heights"], 5.0),
            "height_q90": _quantile(entry["heights"], 90.0),
            "height_q95": _quantile(entry["heights"], 95.0),
            "height_max": max(entry["heights"]),
        }
    return out


def calibrate_priors(priors: Mapping[str, Any],
                     observations: Iterable[Mapping[str, Any]],
                     *, min_observations: int = DEFAULT_MIN_OBSERVATIONS,
                     q_hi: float = DEFAULT_Q_HI,
                     max_extent_cap_m: float = DEFAULT_MAX_EXTENT_CAP_M
                     ) -> dict[str, Any]:
    """Return calibrated priors + a full revision report (sources recorded).

    Only upper bounds are widened, and only from unsupervised cross-object raw
    evidence (>= ``min_observations``); public-spec bounds remain the floor.
    """
    priors = priors or {}
    stats = collect_raw_extents(observations, priors)
    calibrated = copy.deepcopy(dict(priors))
    cats = calibrated.setdefault("categories", {})
    report: dict[str, Any] = {
        "purity_sources": list(PRIOR_PURITY_SOURCES),
        "gt_used": False,
        "parameters": {"min_observations": min_observations, "q_hi": q_hi,
                       "max_extent_cap_m": max_extent_cap_m},
        "categories": {},
    }
    for key, st in sorted(stats.items()):
        base = cats.get(key) or {}
        if not base:
            continue
        revised = copy.deepcopy(base)
        changes: list[str] = []
        n = int(st["n"])
        if n >= int(min_observations):
            q_ext = st["extent_q95"] if q_hi >= 95.0 else st["extent_q90"]
            if q_ext is not None:
                cur = base.get("extent_m")
                cur_hi = float(cur[1]) if cur else 2.5
                new_hi = min(max(cur_hi, float(q_ext)), float(max_extent_cap_m))
                new_hi = max(new_hi, cur_hi)  # only widen
                if new_hi > cur_hi + 1e-9:
                    low = float(cur[0]) if cur else 0.02
                    revised["extent_m"] = [low, round(new_hi, 4)]
                    changes.append(f"extent_m upper {cur_hi:.3f}->{new_hi:.3f} "
                                   f"(unsup q{int(q_hi)}={q_ext:.3f}, n={n})")
            hgt = base.get("height_m")
            if hgt and st.get("height_q90") is not None:
                cur_hi = float(hgt[1])
                q_h = st["height_q90"]
                new_hi = min(max(cur_hi, float(q_h)), float(max_extent_cap_m))
                new_hi = max(new_hi, cur_hi)
                if new_hi > cur_hi + 1e-9:
                    revised["height_m"] = [float(hgt[0]), round(new_hi, 4)]
                    changes.append(f"height_m upper {cur_hi:.3f}->{new_hi:.3f} "
                                   f"(unsup q90={q_h:.3f}, n={n})")
        if changes:
            revised["calibration_source"] = (
                "unsupervised_cross_object_measurement_quantiles")
            revised["public_spec"] = base.get("source") or "configs/fixture_priors.yaml"
            cats[key] = revised
        report["categories"][key] = {
            "n_observations": n,
            "public_spec": base.get("source") or "configs/fixture_priors.yaml",
            "calibrated": bool(changes),
            "changes": changes,
            "stats": {k: v for k, v in st.items() if k != "categories"},
        }
    return {"priors": calibrated, "report": report}


def _box_from_bbox(bbox: Mapping[str, Any]) -> dict[str, Any]:
    size = bbox.get("size")
    center = bbox.get("center")
    if (not size or not center) and bbox.get("min") and bbox.get("max"):
        lo = [float(v) for v in bbox["min"]]
        hi = [float(v) for v in bbox["max"]]
        size = [hi[i] - lo[i] for i in range(3)]
        center = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
    size = [max(0.002, float(v)) for v in size]
    center = [float(v) for v in center]
    return {"min": [center[i] - 0.5 * size[i] for i in range(3)],
            "max": [center[i] + 0.5 * size[i] for i in range(3)],
            "size": size, "center": center}


def is_high_confidence(confidence: Any, *, min_views: int = 2) -> bool:
    """High confidence = enough evidence views and not flagged untrusted."""
    if isinstance(confidence, Mapping):
        if confidence.get("untrusted"):
            return False
        n = confidence.get("n_views")
        if n is not None:
            try:
                return int(n) >= int(min_views)
            except (TypeError, ValueError):
                return False
        return bool(confidence.get("kind") == "high")
    try:
        return float(confidence) >= 0.5
    except (TypeError, ValueError):
        return False


def constrain_box_confident(category: str | None, bbox: Mapping[str, Any],
                            confidence: Any, *,
                            priors: Mapping[str, Any] | None = None,
                            min_views: int = 2
                            ) -> dict[str, Any]:
    """Confidence-weighted prior clipping ("低置信不裁剪").

    High-confidence boxes are clipped against the (calibrated) category prior;
    low-confidence boxes are returned unchanged so that an unreliable
    measurement is not moved by an interval prior.
    """
    box = _box_from_bbox(bbox)
    prior = category_prior(category, priors)
    high = is_high_confidence(confidence, min_views=min_views)
    if not high:
        return {
            "bbox": box, "size": box["size"], "center": box["center"],
            "untrusted": False, "clipped": False,
            "skipped_low_confidence": True,
            "reasons": ["low confidence: prior clipping skipped"],
            "prior": {
                "matched": bool(prior.get("matched")),
                "extent_m": prior.get("extent_m"),
                "height_m": prior.get("height_m"),
                "axes_m": prior.get("axes_m"),
                "pose": prior.get("pose"),
                "calibration_source": prior.get("calibration_source")
                or prior.get("source"),
            },
            "confidence": confidence if isinstance(confidence, Mapping) else {"value": confidence},
        }
    constrained = constrain_box(category, box, priors=priors)
    constrained.setdefault("skipped_low_confidence", False)
    prior_out = constrained.get("prior") or {}
    prior_out["calibration_source"] = prior.get("calibration_source") or prior.get("source")
    constrained["prior"] = prior_out
    constrained["confidence"] = confidence if isinstance(confidence, Mapping) else {"value": confidence}
    return constrained
