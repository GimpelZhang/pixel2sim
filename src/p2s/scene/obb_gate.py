"""Phase 13 P3: OBB trust gating matrix (hard, P0 frozen).

Implements the P0-frozen matrix ``docs/phase13/obb_gate_matrix.md``:

* domain ``synthetic_9`` — adopt an OBB replacement when the multi-view
  consensus is stable (``n_views >= 2``, ``center_dispersion <= 0.12 m``,
  compatible size, center shift >= 5 mm); otherwise keep the pre-OBB box;
* domain ``real_ycb`` — adopt only well-observed, small-shift objects
  (``view_fraction >= 0.5``, ``n_views >= 2``, ``center_shift <= 0.05 m``,
  larger size consistency); occluded / low-view / large-shift / inconsistent
  candidates are rejected and the pre-OBB state is kept.

Every candidate gets a decision record (100% log coverage) with candidate
enum, replacement type, metrics, control state, tolerance, decision, fallback
and reason; logs are written to ``<run>/scene/obb_gate_log.json``.
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any, Mapping

SCHEMA_VERSION = "phase13_obb_gate_v1"
CANDIDATE_ENUM = (
    "accept",
    "reject_center_shift",
    "reject_occluded",
    "reject_low_views",
    "reject_size_inconsistent",
    "not_applicable",
)
REPLACEMENTS = ("obb_box_fit", "measure_box_refit", "structural/program")

MATRIX: dict[str, dict[str, Any]] = {
    "synthetic_9": {
        "obb_box_fit": {
            "metric": ("center_shift_m", "n_views", "center_dispersion_m",
                       "size_consistent"),
            "control_state": "pre_obb",
            "tolerance": {
                "min_center_shift_m": 0.005,   # adoption threshold (P12 rule)
                "min_views": 2,
                "max_dispersion_m": 0.12,
                "size_relative_max": 0.50,
            },
            "fallback": "pre_obb",
        },
    },
    "real_ycb": {
        "obb_box_fit": {
            "metric": ("view_fraction", "n_views", "center_shift_m",
                       "size_consistent"),
            "control_state": "pre_obb",
            "tolerance": {
                "min_views": 2,
                "min_view_fraction": 0.5,
                "max_center_shift_m": 0.05,
                "size_relative_max": 0.50,
            },
            "fallback": "pre_obb",
        },
        "measure_box_refit": {
            "metric": ("prior_calibrated",),
            "control_state": "pre_obb",
            "tolerance": {},
            "fallback": "pre_obb",
        },
        "structural/program": {
            "metric": (),
            "control_state": "not_applicable",
            "tolerance": {},
            "fallback": "none",
        },
    },
}


def _size_relative(obb_size: Any, facts_size: Any) -> float | None:
    try:
        import numpy as np
        a = np.asarray(obb_size, dtype=float)
        b = np.asarray(facts_size, dtype=float)
        if a.size != 3 or b.size != 3:
            return None
        denom = float(np.linalg.norm(b))
        if denom <= 1e-9:
            return None
        return float(np.linalg.norm(a - b) / denom)
    except Exception:
        return None


def decide_candidate(candidate: Mapping[str, Any], *, domain: str) -> dict[str, Any]:
    """Apply the frozen matrix to one OBB candidate (pure function).

    ``candidate`` keys: ``object_id``, ``replacement`` (default
    ``obb_box_fit``), ``n_views``, ``view_fraction``, ``center_shift_m``,
    ``center_dispersion_m``, ``obb_size``, ``facts_size``, ``prior_calibrated``.
    """
    if domain not in MATRIX:
        raise ValueError(f"unknown domain: {domain!r}")
    replacement = str(candidate.get("replacement") or "obb_box_fit")
    entry = MATRIX[domain].get(replacement)
    if entry is None:
        return {
            "object_id": candidate.get("object_id"),
            "candidate": "not_applicable",
            "replacement": replacement,
            "metric": {},
            "control_state": "not_applicable",
            "tolerance": {},
            "decision": "reject",
            "fallback": "none",
            "reason": f"replacement {replacement!r} not in {domain} matrix",
        }
    tol = entry["tolerance"]
    if replacement == "structural/program":
        return {
            "object_id": candidate.get("object_id"),
            "candidate": "not_applicable",
            "replacement": replacement,
            "metric": {},
            "control_state": entry["control_state"],
            "tolerance": tol,
            "decision": "reject",
            "fallback": "none",
            "reason": "non-OBB replacement (structural/program)",
        }
    if replacement == "measure_box_refit":
        return {
            "object_id": candidate.get("object_id"),
            "candidate": "accept",
            "replacement": replacement,
            "metric": {"prior_calibrated": bool(candidate.get("prior_calibrated", True))},
            "control_state": entry["control_state"],
            "tolerance": tol,
            "decision": "accept",
            "fallback": "none",
            "reason": "prior_calibrated measure box refit (pre-OBB state)",
        }
    n_views = int(candidate.get("n_views") or 0)
    shift = float(candidate.get("center_shift_m") or 0.0)
    view_fraction = candidate.get("view_fraction")
    dispersion = float(candidate.get("center_dispersion_m") or 0.0)
    size_rel = _size_relative(candidate.get("obb_size"),
                              candidate.get("facts_size"))
    size_consistent = (size_rel is None
                       or size_rel <= float(tol.get("size_relative_max", 0.5)))
    metric = {
        "center_shift_m": shift,
        "n_views": n_views,
        "view_fraction": view_fraction,
        "center_dispersion_m": dispersion,
        "size_relative": size_rel,
        "size_consistent": bool(size_consistent),
    }
    base = {
        "object_id": candidate.get("object_id"),
        "replacement": replacement,
        "metric": metric,
        "control_state": entry["control_state"],
        "tolerance": tol,
    }
    if domain == "real_ycb":
        if view_fraction is not None and float(view_fraction) < float(tol["min_view_fraction"]):
            return {**base, "candidate": "reject_occluded", "decision": "reject",
                    "fallback": "pre_obb",
                    "reason": f"view_fraction {float(view_fraction):.2f} < "
                              f"{tol['min_view_fraction']} (occluded/single-sided)"}
    if n_views < int(tol["min_views"]):
        return {**base, "candidate": "reject_low_views", "decision": "reject",
                "fallback": "pre_obb",
                "reason": f"n_views {n_views} < {tol['min_views']}"}
    if not size_consistent:
        return {**base, "candidate": "reject_size_inconsistent",
                "decision": "reject", "fallback": "pre_obb",
                "reason": f"size relative change {size_rel:.3f} > "
                          f"{tol['size_relative_max']}"}
    if domain == "synthetic_9":
        if dispersion > float(tol["max_dispersion_m"]):
            return {**base, "candidate": "reject_center_shift",
                    "decision": "reject", "fallback": "pre_obb",
                    "reason": f"center dispersion {dispersion:.3f} m > "
                              f"{tol['max_dispersion_m']}"}
        if shift < float(tol["min_center_shift_m"]):
            return {**base, "candidate": "not_applicable", "decision": "reject",
                    "fallback": "pre_obb",
                    "reason": f"center shift {shift:.4f} m below adoption "
                              f"threshold {tol['min_center_shift_m']}"}
        return {**base, "candidate": "accept", "decision": "accept",
                "fallback": "none",
                "reason": "synthetic multi-view consensus stable -> adopt OBB"}
    # real_ycb
    if shift > float(tol["max_center_shift_m"]):
        return {**base, "candidate": "reject_center_shift", "decision": "reject",
                "fallback": "pre_obb",
                "reason": f"center shift {shift:.3f} m > "
                          f"{tol['max_center_shift_m']}"}
    return {**base, "candidate": "accept", "decision": "accept",
            "fallback": "none",
            "reason": "well-observed small-shift OBB -> adopt"}


def build_gate_log(scene_id: str, domain: str,
                   objects: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Build the per-scene gate log with 100% candidate coverage."""
    decisions = []
    for obj in objects:
        candidates = obj.get("candidates") or []
        obj_decisions = []
        for cand in candidates:
            decision = decide_candidate({**cand, "object_id": obj.get("object_id")},
                                        domain=domain)
            obj_decisions.append(decision)
        decisions.append({"object_id": obj.get("object_id"),
                          "candidates": obj_decisions})
    flat = [c for o in decisions for c in o["candidates"]]
    n_candidates = len(flat)
    n_accepted = sum(1 for c in flat if c["decision"] == "accept")
    n_rejected = n_candidates - n_accepted
    # coverage: every candidate carries a decision record (all do by build)
    logged = sum(1 for c in flat if c.get("candidate") in CANDIDATE_ENUM)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "scene_id": scene_id,
        "domain": domain,
        "objects": decisions,
        "summary": {
            "n_candidates": n_candidates,
            "n_accepted": n_accepted,
            "n_rejected": n_rejected,
            "log_coverage_fraction": (logged / n_candidates) if n_candidates else 1.0,
        },
    }


def write_gate_log(run_dir: str | Path, log: Mapping[str, Any]) -> Path:
    path = Path(run_dir) / "scene" / "obb_gate_log.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")
    return path


def gate_summary(logs: list[Mapping[str, Any]]) -> dict[str, Any]:
    n_candidates = sum(int((log.get("summary") or {}).get("n_candidates") or 0)
                       for log in logs)
    n_accepted = sum(int((log.get("summary") or {}).get("n_accepted") or 0)
                     for log in logs)
    n_rejected = sum(int((log.get("summary") or {}).get("n_rejected") or 0)
                     for log in logs)
    cov = [float((log.get("summary") or {}).get("log_coverage_fraction") or 0.0)
           for log in logs]
    cand_counts: dict[str, int] = {}
    for log in logs:
        for obj in log.get("objects") or []:
            for cand in obj.get("candidates") or []:
                key = str(cand.get("candidate"))
                cand_counts[key] = cand_counts.get(key, 0) + 1
    return {
        "n_scenes": len(logs),
        "n_candidates": n_candidates,
        "n_accepted": n_accepted,
        "n_rejected": n_rejected,
        "log_coverage_fraction": (min(cov) if cov else 0.0),
        "candidate_counts": cand_counts,
    }
