"""Phase 17 P1: cross-view 2-D identity binding before 3-D lifting/carving.

Paper §3.1 / A.2.1 adapted: each object is segmented in every view, lifted to
3-D using depth and carved using free space visible in other views.  The
Phase 3/9 ``association.py`` layer lifts a reference view to a coarse 3-D box
first and projects that box into other views (reference-view prior).  This
module changes the order: it first binds per-view 2-D masks into identity
clusters using appearance (colour histograms), 2-D mask scale/shape consistency
and co-visibility cues, **without** a reference view or reference 3-D box;
only the bound identity cluster is lifted (2 cm voxel carving) and carved.
Unbound views are excluded and recorded with an explicit reason.

Switch: ``P2S_IDENTITY_BINDING=1`` (default OFF; when off the existing
``associate_measure`` path is byte-identical).  The output follows the P0
contract (``identity_binding.json``):
  {instance_id: {views, masks, binding_score, untrusted_reason?}}
plus audit fields.  ``untrusted_binding`` (binding failure) and
``untrusted_measurement`` (A.2.1 measurement loss >40% of box) are separate
semantics with separate fields.
"""

from __future__ import annotations

import os
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.measurement.association import (
    _valid_pixel_count,
    box_from_points,
    feature_similarity,
    mask_color_feature,
)
from p2s.measurement.carving import _view_lookup, carve_bbox

DEFAULT_MIN_POINTS = 10
DEFAULT_MIN_PAIR_SCORE = 0.50
DEFAULT_LOW_PERCENTILE = 5.0
DEFAULT_HIGH_PERCENTILE = 95.0
DEFAULT_VOXEL_M = 0.02
WEIGHT_APPEARANCE = 0.45
WEIGHT_SCALE = 0.25
WEIGHT_ASPECT = 0.15
WEIGHT_COVISIBILITY = 0.15
NEUTRAL_APPEARANCE = 0.75
SOURCE = {"kind": "observed", "method": "cross_view_2d_identity_binding"}


def identity_binding_enabled() -> bool:
    return str(os.environ.get("P2S_IDENTITY_BINDING") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def local_pose_refine_enabled() -> bool:
    return str(os.environ.get("P2S_LOCAL_POSE_REFINE") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def recorrespondence_enabled() -> bool:
    return str(os.environ.get("P2S_RECORRESPONDENCE") or "").strip().lower() \
        in ("1", "true", "yes", "on")


def blender_native_enabled() -> bool:
    return str(os.environ.get("P2S_BLENDER_NATIVE") or "").strip().lower() \
        in ("1", "true", "yes", "on")


# ---------------------------------------------------------------------------
# 2-D descriptors and pairwise binding score
# ---------------------------------------------------------------------------

def _mask_descriptor(mask: Any, depth: Any,
                     feature: np.ndarray | None) -> dict[str, Any] | None:
    if mask is None or depth is None:
        return None
    m = np.asarray(mask, dtype=bool)
    d = np.asarray(depth, dtype=np.float64)
    if m.ndim != 2 or d.shape != m.shape:
        return None
    valid = m & np.isfinite(d) & (d > 1e-6)
    n = int(np.count_nonzero(valid))
    if n <= 0:
        return None
    ys, xs = np.nonzero(m)
    h = float(ys.max() - ys.min() + 1)
    w = float(xs.max() - xs.min() + 1)
    aspect = float(w / max(h, 1.0))
    depth_median = float(np.median(d[valid]))
    return {
        "pixels": int(np.count_nonzero(m)),
        "valid_pixels": n,
        "area_px": float(np.count_nonzero(m)),
        "aspect": aspect,
        "depth_median": depth_median,
        "width_px": w,
        "height_px": h,
        "feature": feature,
    }


def _apparent_scale(desc: Mapping[str, Any], focal_px: float) -> float:
    """2-D apparent physical scale cue sqrt(area) * depth / focal (no lifting)."""
    return float(np.sqrt(max(float(desc.get("area_px", 0.0)), 1.0))
                 * max(float(desc.get("depth_median", 1.0)), 1e-3)
                 / max(float(focal_px), 1e-3))


def _view_forward(view: Mapping[str, Any]) -> np.ndarray:
    t = np.asarray(view["T_world_to_cam"], dtype=np.float64)
    fwd = t[:3, :3].T @ np.asarray([0.0, 0.0, 1.0])
    norm = float(np.linalg.norm(fwd))
    return fwd / norm if norm > 1e-9 else np.asarray([0.0, 0.0, 1.0])


def _pair_score(a: Mapping[str, Any], b: Mapping[str, Any],
                view_a: Mapping[str, Any], view_b: Mapping[str, Any],
                focal_a: float, focal_b: float) -> dict[str, float]:
    fa = a.get("feature")
    fb = b.get("feature")
    if fa is not None and fb is not None:
        appearance = float(feature_similarity(fa, fb))
    else:
        appearance = NEUTRAL_APPEARANCE
    sa = _apparent_scale(a, focal_a)
    sb = _apparent_scale(b, focal_b)
    scale_sim = float(np.exp(-abs(sa - sb) / max(sa, sb, 1e-6)))
    aa = float(a.get("aspect", 1.0))
    ab = float(b.get("aspect", 1.0))
    aspect_sim = 1.0 - min(1.0, abs(aa - ab) / max(aa, ab, 1e-6))
    dot = float(np.clip(np.dot(_view_forward(view_a), _view_forward(view_b)),
                        -1.0, 1.0))
    vis_sim = float(np.clip(0.5 + 0.5 * dot, 0.0, 1.0))
    score = (WEIGHT_APPEARANCE * appearance
             + WEIGHT_SCALE * scale_sim
             + WEIGHT_ASPECT * aspect_sim
             + WEIGHT_COVISIBILITY * vis_sim)
    return {
        "score": float(score),
        "appearance_similarity": appearance,
        "scale_similarity": scale_sim,
        "aspect_similarity": aspect_sim,
        "covisibility_similarity": vis_sim,
    }


def _components(names: list[str], edges: dict[tuple[str, str], float]
                ) -> list[list[str]]:
    parent = {n: n for n in names}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for (a, b) in sorted(edges):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups: dict[str, list[str]] = {}
    for n in names:
        groups.setdefault(find(n), []).append(n)
    return [sorted(v) for _, v in sorted(groups.items())]


def _untrusted_payload(reason: str, *, per_view: Mapping[str, Any],
                       names: Sequence[str]) -> dict[str, Any]:
    return {
        "trusted": False,
        "mode": "untrusted",
        "reason": reason,
        "trusted_views": [],
        "untrusted_views": sorted(names),
        "per_view": dict(per_view),
        "box": None,
        "coarse_box": None,
        "carving": None,
        "source": dict(SOURCE),
        "identity": {
            "instance_id": None,
            "views": [],
            "masks": {},
            "binding_score": 0.0,
            "untrusted_reason": reason,
            "untrusted_binding": True,
            "untrusted_measurement": False,
            "measurement_loss_fraction": None,
            "per_view_binding": {
                v: {"score": 0.0, "accepted": False, "reason": reason}
                for v in sorted(names)},
            "audit": {"n_input_views": len(names), "n_bound_views": 0,
                      "n_unbound_views": len(names),
                      "method": "cross_view_2d_identity_binding",
                      "reference_prior_used": False},
        },
    }


def bind_cross_view_identities(
        masks: Mapping[str, np.ndarray],
        depths: Mapping[str, np.ndarray],
        cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]], *,
        images: Mapping[str, Any] | None = None,
        features: Mapping[str, Any] | None = None,
        instance_id: str | None = None,
        min_points: int = DEFAULT_MIN_POINTS,
        min_pair_score: float = DEFAULT_MIN_PAIR_SCORE,
        allow_single_view: bool = True,
        low: float = DEFAULT_LOW_PERCENTILE,
        high: float = DEFAULT_HIGH_PERCENTILE,
        voxel_m: float = DEFAULT_VOXEL_M) -> dict[str, Any]:
    """Bind 2-D masks across views first, then carve the bound cluster.

    No reference view is selected before clustering and no reference 3-D box is
    used as a prior.  Returns a dict with the same consumers as
    ``associate_measure`` (``trusted``, ``trusted_views``, ``untrusted_views``,
    ``carving``, ``box``) plus the ``identity`` contract record.
    """
    try:
        lookup = _view_lookup(cameras)
    except (KeyError, TypeError, ValueError) as exc:
        return _untrusted_payload(f"invalid cameras: {type(exc).__name__}: {exc}",
                                  per_view={}, names=sorted(masks or {}))
    names = sorted(lookup)
    per_view: dict[str, Any] = {}
    usable: list[str] = []
    descriptors: dict[str, dict[str, Any]] = {}
    for name in names:
        mask = masks.get(name)
        depth = depths.get(name)
        valid = _valid_pixel_count(mask, depth)
        feature = None
        if features and name in features:
            feature = features[name]
        elif images is not None and name in images and mask is not None:
            try:
                feature = mask_color_feature(images[name], mask)
            except (ValueError, TypeError, IndexError):
                feature = None
        desc = _mask_descriptor(mask, depth, feature) if valid > 0 else None
        if desc is None or valid < int(min_points):
            per_view[name] = {
                "valid_pixels": int(valid),
                "accepted": False,
                "score": 0.0,
                "reason": ("no_masked_depth" if desc is None
                           else "below_min_points"),
            }
            continue
        descriptors[name] = desc
        usable.append(name)
    if not usable:
        return _untrusted_payload("no view has valid masked depth points",
                                  per_view=per_view, names=names)

    edges: dict[tuple[str, str], float] = {}
    pair_details: dict[tuple[str, str], dict[str, float]] = {}
    for i, a in enumerate(usable):
        for b in usable[i + 1:]:
            ka = float(np.asarray(lookup[a]["K"], dtype=float)[0, 0])
            kb = float(np.asarray(lookup[b]["K"], dtype=float)[0, 0])
            detail = _pair_score(descriptors[a], descriptors[b],
                                 lookup[a], lookup[b], ka, kb)
            pair_details[(a, b)] = detail
            if detail["score"] >= float(min_pair_score):
                edges[(a, b)] = detail["score"]

    components = _components(usable, edges)

    def _rank(component: list[str]) -> tuple:
        pair_scores = []
        for i, a in enumerate(component):
            for b in component[i + 1:]:
                key = (a, b) if (a, b) in pair_details else (b, a)
                if key in pair_details:
                    pair_scores.append(pair_details[key]["score"])
        total_valid = sum(descriptors[n]["valid_pixels"] for n in component)
        mean_score = float(np.mean(pair_scores)) if pair_scores else 0.0
        return (-len(component), -total_valid, -mean_score, component)

    components = sorted(components, key=_rank)
    dominant = components[0]
    bound_views = sorted(dominant)
    unbound_views = sorted(n for n in names if n not in bound_views)

    pair_scores_in = []
    for i, a in enumerate(bound_views):
        for b in bound_views[i + 1:]:
            key = (a, b) if (a, b) in pair_details else (b, a)
            if key in pair_details:
                pair_scores_in.append(pair_details[key]["score"])
    binding_score = (float(np.mean(pair_scores_in)) if pair_scores_in
                     else (1.0 if len(bound_views) == 1 else 0.0))
    per_view_binding: dict[str, Any] = {}
    for name in names:
        if name in bound_views:
            if len(bound_views) == 1:
                score = 1.0
                reason = "single_view_only"
            else:
                scores = []
                for other in bound_views:
                    if other == name:
                        continue
                    key = (name, other) if (name, other) in pair_details \
                        else (other, name)
                    if key in pair_details:
                        scores.append(pair_details[key]["score"])
                score = float(max(scores)) if scores else 0.0
                reason = None
            per_view_binding[name] = {"score": score, "accepted": True,
                                      "reason": reason}
        else:
            per_view_binding[name] = {
                "score": 0.0, "accepted": False,
                "reason": ("below_min_points" if name not in descriptors
                           else "identity_cluster_disagreement")}

    if len(bound_views) < 2 and not allow_single_view:
        payload = _untrusted_payload(
            f"only {len(bound_views)} bound view(s); at least 2 required",
            per_view=per_view, names=names)
        payload["per_view"] = per_view
        payload["identity"]["per_view_binding"] = per_view_binding
        return payload

    trusted_masks = {n: np.asarray(masks[n], dtype=bool) for n in bound_views
                     if n in masks}
    trusted_depths = {n: np.asarray(depths[n], dtype=np.float64)
                      for n in bound_views if n in depths}
    trusted_cameras = {"views": [lookup[n] for n in bound_views]}
    try:
        coarse = box_from_points(
            np.concatenate([
                _points(trusted_masks[n], trusted_depths[n], lookup[n])
                for n in bound_views
                if n in trusted_masks and n in trusted_depths
                and len(_points(trusted_masks[n], trusted_depths[n],
                                lookup[n]))
            ], axis=0) if bound_views else np.zeros((0, 3)),
            low=low, high=high)
    except (ValueError, KeyError):
        coarse = None
    try:
        carved = carve_bbox(
            trusted_masks, trusted_depths, trusted_cameras,
            voxel_m=voxel_m, min_support=1 if len(bound_views) < 2 else None)
    except (KeyError, TypeError, ValueError) as exc:
        payload = _untrusted_payload(
            f"carving failed: {type(exc).__name__}: {exc}",
            per_view=per_view, names=names)
        payload["per_view"] = per_view
        return payload

    measurement_loss = float(carved.get("measurement_loss_fraction") or 0.0)
    untrusted_measurement = bool(carved.get("untrusted"))
    reason = None
    if len(bound_views) == 1:
        reason = "single_view_only"
    identity = {
        "instance_id": instance_id,
        "views": bound_views,
        "masks": {
            v: {"source": "evidence_mask",
                "pixels": int(descriptors.get(v, {}).get("pixels", 0))}
            for v in bound_views},
        "binding_score": float(binding_score),
        "untrusted_reason": reason,
        "untrusted_binding": False,
        "untrusted_measurement": untrusted_measurement,
        "measurement_loss_fraction": measurement_loss,
        "per_view_binding": per_view_binding,
        "audit": {
            "n_input_views": len(names),
            "n_bound_views": len(bound_views),
            "n_unbound_views": len(unbound_views),
            "method": "cross_view_2d_identity_binding",
            "reference_prior_used": False,
            "pair_score_weights": {
                "appearance": WEIGHT_APPEARANCE,
                "scale": WEIGHT_SCALE,
                "aspect": WEIGHT_ASPECT,
                "covisibility": WEIGHT_COVISIBILITY},
            "min_pair_score": float(min_pair_score),
            "components": components if len(components) > 1 else [],
        },
    }
    return {
        "trusted": True,
        "mode": "multi_view" if len(bound_views) >= 2 else "single_view",
        "degraded_reason": reason,
        "trusted_views": bound_views,
        "untrusted_views": unbound_views,
        "per_view": per_view,
        "per_view_binding": per_view_binding,
        "box": carved["bbox"],
        "coarse_box": coarse,
        "carving": carved,
        "source": dict(SOURCE),
        "identity": identity,
    }


def _points(mask: np.ndarray, depth: np.ndarray,
            view: Mapping[str, Any]) -> np.ndarray:
    from p2s.measurement.carving import backproject_view
    try:
        return backproject_view(mask, depth, view)
    except (KeyError, TypeError, ValueError):
        return np.zeros((0, 3), dtype=np.float64)


def scene_identity_record(instances: Mapping[str, Mapping[str, Any]]
                          ) -> dict[str, Any]:
    """Build the scene-level ``identity_binding.json`` payload."""
    n_untrusted_binding = sum(
        1 for rec in instances.values() if rec.get("untrusted_binding"))
    n_untrusted_measurement = sum(
        1 for rec in instances.values() if rec.get("untrusted_measurement"))
    return {
        "stage": "phase17_identity_binding",
        "instances": {str(k): dict(v) for k, v in sorted(instances.items())},
        "binding_audit": {
            "n_instances": len(instances),
            "n_untrusted_binding": int(n_untrusted_binding),
            "n_untrusted_measurement": int(n_untrusted_measurement),
            "reference_prior_used": False,
        },
    }
