"""Phase 15 P2: targeted placement refinement v2 (measurement recheck +
adjacency/support constraints, bounded and deterministic).

Two independently switchable, GT-free runtime mechanisms operate on the
delivered run tree:

* ``measurement_recheck`` — for each object, re-measure its evidence masks
  with the Phase 12 uncertainty-weighted multi-view refit
  (``p2s.measurement.precision.refit_object_precise``).  A recheck shift is
  adopted only when the refit has strong multi-view consensus
  (``n_views >= min_views`` and ``score >= min_score``) AND the bounded
  translation is small (``norm(delta) <= max_shift_m``); large/unstable
  rechecks are rejected (no trust drop, no forced moves).
* ``support_contact`` — for an object whose plan entry declares a support
  dependency, compute the signed gap between the object's bottom face and the
  support's top face along the runtime upright axis
  (``upright_basis_from_cameras``).  Only a bounded gap
  (``|gap| <= max_gap_m``) is corrected; larger violations are left as
  measured (hard-tier residual reported honestly).

Every decision is logged per object in
``scene/placement_refine_v2_report.json``; the mechanism never reads GT and
makes zero model calls.  The evaluation-side five-metric guardrail decides
whether an arm built with this refinement is adopted or rolled back
("realized-not-adopted").
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

DEFAULT_MAX_SHIFT_M = 0.10
DEFAULT_MIN_VIEWS = 3
DEFAULT_MIN_SCORE = 50.0
DEFAULT_MAX_GAP_M = 0.12
DEFAULT_CONTACT_MARGIN_M = 0.002


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _fact_box(facts: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray] | None:
    bbox = facts.get("bbox") or {}
    if bbox.get("min") is None or bbox.get("max") is None:
        return None
    return (np.asarray(bbox["min"], dtype=float),
            np.asarray(bbox["max"], dtype=float))


def support_gap_m(object_facts: Mapping[str, Any], support_facts: Mapping[str, Any],
                  basis: np.ndarray) -> float | None:
    """Signed gap between object bottom and support top along the upright axis.

    Positive = object floats above the support; negative = penetration.
    Returns ``None`` when boxes are unavailable.
    """
    ob = _fact_box(object_facts)
    sb = _fact_box(support_facts)
    if ob is None or sb is None:
        return None
    up = np.asarray(basis, dtype=float)[2]
    up = up / max(float(np.linalg.norm(up)), 1e-9)
    obj_bottom = float(np.min(np.stack([ob[0], ob[1]]) @ up))
    sup_top = float(np.max(np.stack([sb[0], sb[1]]) @ up))
    return obj_bottom - sup_top


def recheck_object(object_dir: Path, *,
                   cameras_path: str | Path | None = None,
                   max_shift_m: float = DEFAULT_MAX_SHIFT_M,
                   min_views: int = DEFAULT_MIN_VIEWS,
                   min_score: float = DEFAULT_MIN_SCORE
                   ) -> dict[str, Any]:
    """Run bounded precision recheck on one object (no writes)."""
    from p2s.measurement.precision import refit_object_precise

    facts = _read(object_dir / "facts.json")
    old_box = _fact_box(facts)
    if old_box is None:
        return {"adopted": False, "reason": "missing_facts_bbox"}
    old_center = (old_box[0] + old_box[1]) / 2.0
    cam_path = (Path(cameras_path) if cameras_path is not None
                else object_dir / "cameras.json")
    result = refit_object_precise(object_dir, cameras_path=cam_path)
    if not result:
        return {"adopted": False, "reason": "no_recheck_result",
                "old_center": old_center.tolist()}
    bbox = result.get("bbox") or {}
    if bbox.get("min") is None or bbox.get("max") is None:
        return {"adopted": False, "reason": "recheck_missing_bbox"}
    lo = np.asarray(bbox["min"], dtype=float)
    hi = np.asarray(bbox["max"], dtype=float)
    new_center = (lo + hi) / 2.0
    delta = new_center - old_center
    dist = float(np.linalg.norm(delta))
    n_views = int(result.get("n_views") or 0)
    score = float(result.get("score") or 0.0)
    reason = "adopted_bounded_consensus"
    adopted = True
    if dist < 1e-6:
        adopted, reason = False, "zero_shift"
    elif dist > max_shift_m:
        adopted, reason = False, "shift_exceeds_bound"
    elif n_views < min_views:
        adopted, reason = False, "insufficient_view_consensus"
    elif score < min_score:
        adopted, reason = False, "insufficient_recheck_score"
    return {
        "adopted": adopted,
        "reason": reason,
        "old_center": old_center.tolist(),
        "new_center": new_center.tolist(),
        "delta": delta.tolist(),
        "shift_m": dist,
        "n_views": n_views,
        "score": score,
        "selected_mode": result.get("selected_mode"),
        "new_bbox": {"min": lo.tolist(), "max": hi.tolist(),
                     "center": new_center.tolist(),
                     "size": (hi - lo).tolist()},
    }


def refine_scene(run_dir: str | Path, p2_dir: str | Path | None = None, *,
                 cameras_path: str | Path | None = None,
                 enable_recheck: bool = True,
                 enable_support: bool = True,
                 max_shift_m: float = DEFAULT_MAX_SHIFT_M,
                 min_views: int = DEFAULT_MIN_VIEWS,
                 min_score: float = DEFAULT_MIN_SCORE,
                 max_gap_m: float = DEFAULT_MAX_GAP_M,
                 contact_margin_m: float = DEFAULT_CONTACT_MARGIN_M,
                 apply: bool = True) -> dict[str, Any]:
    """Apply enabled bounded refinements to one run tree (fixed order)."""
    from p2s.measurement.semantic_assign import upright_basis_from_cameras
    from p2s.scene.placement_refine import _shift_facts_and_pose

    run_dir = Path(run_dir)
    plan = _read(run_dir / "scene" / "plan.json")
    plan_objects = list(plan.get("objects") or [])
    plan_map = {str(e.get("object_id")): e for e in plan_objects}
    del plan_map
    cameras: dict[str, Any] = {}
    if p2_dir is not None:
        cameras = _read(Path(p2_dir) / "runtime_input" / "cameras.json")
    if not cameras and cameras_path is not None:
        cameras = _read(Path(cameras_path))
    if not cameras:
        cameras = _read(run_dir / "cameras.json")
    if not cameras:
        for entry in plan_objects:
            cameras = _read(run_dir / "objects" / str(entry.get("object_id"))
                            / "cameras.json")
            if cameras:
                break
    basis = (upright_basis_from_cameras(cameras) if cameras
             else np.eye(3))
    report: dict[str, Any] = {
        "stage": "phase15_p2_placement_refine_v2",
        "run_dir": str(run_dir),
        "enabled": {"measurement_recheck": bool(enable_recheck),
                    "support_contact": bool(enable_support)},
        "bounds": {"max_shift_m": max_shift_m, "min_views": min_views,
                   "min_score": min_score, "max_gap_m": max_gap_m,
                   "contact_margin_m": contact_margin_m},
        "objects": {},
        "n_adopted": 0,
        "model_calls": 0,
    }
    applied_any = False
    for entry in sorted(plan_objects, key=lambda e: str(e.get("object_id"))):
        oid = str(entry.get("object_id"))
        object_dir = run_dir / "objects" / oid
        if not (object_dir / "facts.json").exists():
            continue
        decisions: list[dict[str, Any]] = []
        if enable_recheck:
            decision = recheck_object(
                object_dir, cameras_path=cameras_path,
                max_shift_m=max_shift_m, min_views=min_views,
                min_score=min_score)
            if decision.get("adopted") and apply:
                delta = np.asarray(decision["delta"], dtype=float)
                _shift_facts_and_pose(
                    object_dir, new_bbox=decision["new_bbox"], delta=delta,
                    method="phase15_p2_measurement_recheck",
                    extra={"max_shift_m": max_shift_m,
                           "n_views": decision.get("n_views"),
                           "score": decision.get("score")})
                applied_any = True
                report["n_adopted"] += 1
            decisions.append({"mechanism": "measurement_recheck",
                              **{k: decision.get(k) for k in (
                                  "adopted", "reason", "shift_m", "n_views",
                                  "score", "selected_mode", "delta")}})
        if enable_support:
            deps = [str(d) for d in (entry.get("dependencies") or [])]
            support_facts = None
            support_id = None
            for dep in deps:
                candidate = _read(run_dir / "objects" / dep / "facts.json")
                if candidate:
                    support_facts = candidate
                    support_id = dep
                    break
            if support_facts is not None:
                obj_facts = _read(object_dir / "facts.json")
                gap = support_gap_m(obj_facts, support_facts, basis)
                adopted = bool(
                    gap is not None and abs(gap) > contact_margin_m
                    and abs(gap) <= max_gap_m)
                reason = ("adopted_support_contact" if adopted else (
                    "no_gap" if gap is not None and abs(gap) <= contact_margin_m
                    else "gap_exceeds_bound" if gap is not None
                    else "no_gap_result"))
                if adopted and apply:
                    up = np.asarray(basis, dtype=float)[2]
                    up = up / max(float(np.linalg.norm(up)), 1e-9)
                    delta = -float(gap) * up
                    _shift_facts_and_pose(
                        object_dir, new_bbox=None, delta=delta,
                        method="phase15_p2_support_contact",
                        extra={"support_object_id": support_id,
                               "gap_m": float(gap),
                               "max_gap_m": max_gap_m})
                    applied_any = True
                    report["n_adopted"] += 1
                decisions.append({"mechanism": "support_contact",
                                  "support_object_id": support_id,
                                  "gap_m": gap, "adopted": adopted,
                                  "reason": reason,
                                  "delta": (-float(gap) * basis[2]).tolist()
                                  if (adopted and gap is not None) else None})
            else:
                decisions.append({"mechanism": "support_contact",
                                  "adopted": False, "reason": "no_support_dependency"})
        report["objects"][oid] = decisions
    if applied_any and apply:
        from p2s.scene.assembly import integrate
        integrate(run_dir)
    report["applied"] = bool(applied_any and apply)
    report["generated_at"] = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    if apply:
        _write(run_dir / "scene" / "placement_refine_v2_report.json", report)
    return report


def apply_placement_refine_v2(src_root: Path, dst_root: Path,
                              scenes: Sequence[str], *,
                              p2_root: Path | None = None,
                              enable_recheck: bool = True,
                              enable_support: bool = True,
                              max_shift_m: float = DEFAULT_MAX_SHIFT_M,
                              min_views: int = DEFAULT_MIN_VIEWS,
                              min_score: float = DEFAULT_MIN_SCORE,
                              max_gap_m: float = DEFAULT_MAX_GAP_M,
                              ) -> dict[str, Any]:
    """Build the P2 arm from ``src_root`` into ``dst_root``."""
    from p2s.scene.placement_refine import copy_run_hardlink

    src_root, dst_root = Path(src_root), Path(dst_root)
    summary: dict[str, Any] = {
        "stage": "phase15_p2_placement_refine_arm",
        "src_root": str(src_root),
        "dst_root": str(dst_root),
        "scenes": {},
        "n_adopted_total": 0,
        "model_calls": 0,
    }
    for scene in scenes:
        copy_run_hardlink(src_root / scene, dst_root / scene)
        p2_dir = (Path(p2_root) / scene) if p2_root is not None else None
        report = refine_scene(
            dst_root / scene, p2_dir, enable_recheck=enable_recheck,
            enable_support=enable_support, max_shift_m=max_shift_m,
            min_views=min_views, min_score=min_score, max_gap_m=max_gap_m,
            apply=True)
        summary["scenes"][scene] = {
            "n_adopted": report.get("n_adopted"),
            "applied": report.get("applied"),
            "adopted_objects": sorted(
                oid for oid, ds in (report.get("objects") or {}).items()
                if any(d.get("adopted") for d in ds)),
        }
        summary["n_adopted_total"] += int(report.get("n_adopted") or 0)
    return summary
