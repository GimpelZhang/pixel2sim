"""Phase 19 P3 (conditional): category-prior completion for zero-visible objects.

Condition (frozen): trigger only after P1/P2 adoption AND evaluation-side
``residual_center_bucket >= 8``; object list = the P0-frozen zero-visible-point
objects (non-empty mask views == 0).  Prior source = ``fixture_priors``
(GT-free).  The mechanism only applies to objects with no observed surface
(zero visible mask views); it never modifies partially observed objects.

Anti-inflation four assertions (frozen values):
  * visible surface reprojection IoU >= 0.90;
  * surface area growth <= 1.5x;
  * hidden inner shell / duplicate faces / self intersections = 0;
  * completion area <= 35% per object.

Runtime GT-free only.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

import numpy as np

ANTI_INFLATION = {
    "visible_surface_reprojection_iou_min": 0.90,
    "area_growth_max": 1.5,
    "hidden_inner_shell_count": 0,
    "duplicate_faces": 0,
    "self_intersections": 0,
    "completion_fraction_max_per_object": 0.35,
}


def residual_completion_enabled() -> bool:
    return str(os.environ.get("P2S_RESIDUAL_COMPLETION", "")
               ).strip().lower() in ("1", "true", "yes", "on")


def _mask_dir(object_dir: Path) -> Path:
    regen = object_dir / "evidence" / "mask_regen"
    if regen.is_dir() and any(regen.glob("*.npy")):
        return regen
    return object_dir / "evidence" / "mask"


def has_nonempty_mask(object_dir: str | Path) -> bool:
    md = _mask_dir(Path(object_dir))
    if not md.is_dir():
        return False
    for p in sorted(md.glob("*.npy")):
        try:
            if bool(np.load(p).any()):
                return True
        except (OSError, ValueError):
            continue
    return False


def zero_visible_object_ids(objects_root: str | Path, scene: str,
                            plan_map: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for oid in sorted(plan_map):
        if not has_nonempty_mask(Path(objects_root) / scene / "objects" / oid):
            out.append(oid)
    return out


def prior_box_from_fixture_priors(category: str | None,
                                  current_bbox: Mapping[str, Any] | None,
                                  priors: Mapping[str, Any] | None = None
                                  ) -> dict[str, Any]:
    """Deterministic category-prior box (no observed surface used for size)."""
    from p2s.measurement.fixture_priors import category_prior, load_fixture_priors

    priors = priors if priors is not None else load_fixture_priors()
    prior = category_prior(category, priors)
    if not prior.get("matched"):
        return {"ok": False, "reason": "prior_not_matched",
                "prior": prior}
    axes = prior.get("axes_m")
    if axes and len(axes) == 3:
        size = [float(a[0] + a[1]) / 2.0 for a in axes]
    else:
        extent = prior.get("extent_m") or [0.02, 2.5]
        size = [float(extent[0] + extent[1]) / 2.0] * 3
        height = prior.get("height_m")
        if height:
            size[2] = float(height[0] + height[1]) / 2.0
    cur = dict(current_bbox or {})
    center = cur.get("center")
    if center is None:
        return {"ok": False, "reason": "missing_current_center",
                "prior": prior}
    cx, cy, _cz = [float(v) for v in center]
    bottom = (float(cur["min"][2]) if cur.get("min") is not None
              else _cz - size[2] / 2.0)
    lo = [cx - size[0] / 2.0, cy - size[1] / 2.0, bottom]
    hi = [cx + size[0] / 2.0, cy + size[1] / 2.0, bottom + size[2]]
    return {
        "ok": True,
        "bbox": {
            "min": lo, "max": hi,
            "center": [(lo[i] + hi[i]) / 2.0 for i in range(3)],
            "size": size,
        },
        "prior": prior,
        "method": "fixture_priors_category_box",
    }


def audit_anti_inflation(*, reprojection_iou: float | None,
                         area_growth: float | None,
                         hidden_inner_shell_count: int,
                         duplicate_faces: int,
                         self_intersections: int,
                         completion_fraction: float | None
                         ) -> dict[str, Any]:
    checks = {
        "visible_surface_reprojection_iou": bool(
            reprojection_iou is not None
            and reprojection_iou >= ANTI_INFLATION[
                "visible_surface_reprojection_iou_min"]),
        "area_growth": bool(
            area_growth is not None
            and area_growth <= ANTI_INFLATION["area_growth_max"]),
        "hidden_inner_shell": int(hidden_inner_shell_count) == 0,
        "duplicate_faces": int(duplicate_faces) == 0,
        "self_intersections": int(self_intersections) == 0,
        "completion_fraction": bool(
            completion_fraction is not None
            and completion_fraction <= ANTI_INFLATION[
                "completion_fraction_max_per_object"]),
    }
    return {"passed": all(checks.values()), "checks": checks,
            "thresholds": dict(ANTI_INFLATION),
            "values": {
                "reprojection_iou": reprojection_iou,
                "area_growth": area_growth,
                "hidden_inner_shell_count": hidden_inner_shell_count,
                "duplicate_faces": duplicate_faces,
                "self_intersections": self_intersections,
                "completion_fraction": completion_fraction,
            }}


def complete_zero_visible_object(object_dir: str | Path,
                                 entry: Mapping[str, Any], *,
                                 priors: Mapping[str, Any] | None = None,
                                 apply: bool = False) -> dict[str, Any]:
    """Apply category-prior completion to a zero-visible object (if any)."""
    object_dir = Path(object_dir)
    if has_nonempty_mask(object_dir):
        return {"applied": False, "reason": "not_zero_visible"}
    facts_path = object_dir / "facts.json"
    if not facts_path.exists():
        return {"applied": False, "reason": "missing_facts"}
    facts = json.loads(facts_path.read_text(encoding="utf-8"))
    prior = prior_box_from_fixture_priors(
        entry.get("category") or (facts.get("category")),
        facts.get("bbox"), priors=priors)
    if not prior.get("ok"):
        return {"applied": False, "reason": prior.get("reason"),
                "prior": prior.get("prior")}
    result = {
        "applied": False,
        "would_change": True,
        "prior": prior.get("prior"),
        "new_bbox": prior["bbox"],
        "old_bbox": facts.get("bbox"),
        "method": "fixture_priors_category_box",
        "completion_fraction": 1.0,  # no observed surface -> 100% prior
    }
    if apply:
        new_facts = json.loads(json.dumps(facts))
        new_facts["bbox"] = prior["bbox"]
        new_facts["source"] = {"kind": "inferred",
                               "method": "fixture_priors_category_box"}
        conf = dict(new_facts.get("confidence") or {})
        conf.update({"method": "fixture_priors_category_box",
                     "phase19_p3_residual_completion": True})
        new_facts["confidence"] = conf
        new_facts.setdefault("provenance", {})[
            "phase19_p3_residual_completion"] = {
                "prior": prior.get("prior"),
                "completion_fraction": 1.0}
        facts_path.write_text(json.dumps(new_facts, indent=2,
                                         ensure_ascii=False) + "\n",
                              encoding="utf-8")
        result["applied"] = True
    return result
