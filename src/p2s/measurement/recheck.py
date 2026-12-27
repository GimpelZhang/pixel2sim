"""Phase 9 P1: in-session measurement recheck (回炉) for low-confidence facts.

A measurement that fell back to a depth region (``depth_region_cluster`` /
``hybrid_depth_percentile`` / ``batch_depth_region_prior``) or carries
``confidence.kind in {low, untrusted}`` must not be silently finalised: it is
queued for re-measurement (``remeasure_queued``) and rechecked before the
session ends.

Recheck uses only GT-free evidence:

  1. multi-view mask union (SAM3 per-view masks when present; otherwise a
     per-view depth-region mask derived from the object's own depth map);
  2. MoGe back-projected point cloud (per-view depth maps, optionally aligned);
  3. a GT-free scale constraint: Fixture priors category intervals
     (``configs/fixture_priors.yaml``) when the category is covered; otherwise a
     point-cloud scale estimate (robust percentile extents) with the coverage
     and degradation path recorded.

The output is a new ``facts.json`` with method ``remeasure_masked_union`` and a
``remeasure`` provenance block.  No ground truth is read anywhere.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

FALLBACK_METHODS = (
    "depth_region_cluster",
    "depth_region_fallback",
    "hybrid_depth_percentile",
    "batch_depth_region_prior",
)
DEFAULT_MIN_POINTS = 20
Z_BAND = (-0.05, 3.0)


def facts_method(facts: Mapping[str, Any] | None) -> str:
    return str(((facts or {}).get("source") or {}).get("method") or "")


def is_fallback_facts(facts: Mapping[str, Any] | None) -> bool:
    method = facts_method(facts)
    if method in FALLBACK_METHODS or "depth_region" in method:
        return True
    conf = (facts or {}).get("confidence") or {}
    return str(conf.get("kind") or "") in ("low", "untrusted")


def needs_remeasure(facts: Mapping[str, Any] | None) -> bool:
    if not facts:
        return False
    conf = facts.get("confidence") or {}
    if conf.get("rechecked") or conf.get("recheck_exhausted"):
        return False
    if conf.get("remeasure_queued"):
        return True
    return is_fallback_facts(facts)


def queue_remeasure(facts: Mapping[str, Any]) -> dict[str, Any]:
    """Mark a low-confidence facts block as queued for in-session recheck."""
    out = json.loads(json.dumps(facts))
    conf = out.setdefault("confidence", {})
    conf["remeasure_queued"] = True
    return out


def point_cloud_scale(points: np.ndarray, *, low: float = 2.0,
                      high: float = 98.0) -> dict[str, Any]:
    """GT-free robust scale estimate from the object's own back-projected cloud."""
    pts = np.asarray(points, dtype=float)
    pts = pts[np.isfinite(pts).all(axis=1)]
    if len(pts) < 3:
        raise ValueError("not enough points for scale estimate")
    lo = np.percentile(pts, low, axis=0)
    hi = np.percentile(pts, high, axis=0)
    size = np.maximum(hi - lo, 0.002)
    return {
        "size": size.tolist(),
        "min": lo.tolist(),
        "max": hi.tolist(),
        "center": ((lo + hi) / 2.0).tolist(),
        "diagonal_m": float(np.linalg.norm(size)),
        "n_points": int(len(pts)),
    }


def _box_from_bounds(lo: Sequence[float], hi: Sequence[float]) -> dict[str, list[float]]:
    lo_a = np.asarray(lo, dtype=float)
    hi_a = np.asarray(hi, dtype=float)
    return {
        "min": lo_a.tolist(),
        "max": hi_a.tolist(),
        "size": (hi_a - lo_a).tolist(),
        "center": ((lo_a + hi_a) / 2.0).tolist(),
    }


def _depth_region_mask(depth: np.ndarray, *, percentile: float = 80.0) -> np.ndarray:
    """Per-view near-surface mask used only when no SAM3 mask is available."""
    valid = np.isfinite(depth) & (depth > 0.1)
    if not valid.any():
        return valid
    cutoff = float(np.percentile(depth[valid], percentile))
    return valid & (depth <= cutoff)


def remeasure_from_evidence(
    object_id: str,
    cameras: Mapping[str, Any] | Sequence[Mapping[str, Any]],
    masks: Mapping[str, np.ndarray] | None,
    depths: Mapping[str, np.ndarray],
    *,
    category: str | None = None,
    priors: Mapping[str, Any] | None = None,
    previous_center: Sequence[float] | None = None,
    previous_bbox: Mapping[str, Any] | None = None,
    min_points: int = DEFAULT_MIN_POINTS,
    scale_align: bool = False,
) -> dict[str, Any]:
    """Re-measure one low-confidence object from masks + back-projected depth.

    Returns a complete ``facts`` dict (see ``p2s.measurement.facts.make_facts``).
    """
    from p2s.measurement.carving import _view_lookup, backproject_view
    from p2s.measurement.facts import make_facts
    from p2s.measurement.fixture_priors import (constrain_box,
                                                load_fixture_priors)
    from p2s.measurement.regions import cluster_box, cluster_region_points, order_clusters

    lookup = _view_lookup(cameras)
    cameras_obj = cameras if isinstance(cameras, Mapping) else {"views": list(cameras)}
    priors = priors if priors is not None else load_fixture_priors()
    depths = {str(k): np.asarray(v, dtype=np.float64) for k, v in depths.items()}
    masks = {str(k): np.asarray(v, dtype=bool) for k, v in (masks or {}).items()}
    scale_alignment_method = None
    if scale_align and len(depths) >= 2:
        views_list = list(cameras_obj.get("views") or cameras_obj)
        valid_masks = {}
        for name, d in depths.items():
            m = masks.get(name)
            if m is None or m.shape != d.shape or not bool(m.any()):
                m = _depth_region_mask(d)
            valid_masks[name] = m & np.isfinite(d) & (d > 0.1)
        scales = None
        # Visual-hull metric scales use the cameras + masks only (no depth), so
        # they recover per-view metric scale even from a coarse region bbox.
        if previous_bbox and previous_bbox.get("min") and previous_bbox.get("max"):
            try:
                from p2s.perception.align import visual_hull_scales

                lo = np.asarray(previous_bbox["min"], dtype=float)
                hi = np.asarray(previous_bbox["max"], dtype=float)
                pad = 0.25 * np.maximum(hi - lo, 0.2)
                hull_views = [v for v in views_list if v["name"] in depths]
                hull = visual_hull_scales(
                    depths, hull_views, valid_masks,
                    (lo - pad).tolist(), (hi + pad).tolist(), resolution=80)
                scales = hull.get("scales") or {}
                scale_alignment_method = "visual_hull_masks_v1"
            except Exception:
                scales = None
        if not scales:
            try:
                from p2s.perception.align import align_scales

                alignment = align_scales(depths, views_list, valid_masks)
                scales = alignment.get("scales") or {}
                scale_alignment_method = "align_scales"
            except Exception:
                scales = {}
        depths = {k: d * float((scales or {}).get(k, 1.0)) for k, d in depths.items()}

    per_view_points: dict[str, np.ndarray] = {}
    mask_source_counts = {"sam3_mask": 0, "depth_region_mask": 0}
    for name, depth in depths.items():
        if name not in lookup:
            continue
        mask = masks.get(name)
        if mask is not None and mask.shape == depth.shape and bool(mask.any()):
            mask_source_counts["sam3_mask"] += 1
        else:
            mask = _depth_region_mask(depth)
            mask_source_counts["depth_region_mask"] += 1
        if not bool(mask.any()):
            continue
        pts = backproject_view(mask, depth, lookup[name])
        if len(pts) == 0:
            continue
        keep = (pts[:, 2] > Z_BAND[0]) & (pts[:, 2] < Z_BAND[1])
        pts = pts[keep]
        if previous_bbox and previous_bbox.get("min") and previous_bbox.get("max"):
            # GT-free spatial support: keep points within the coarse previous
            # box (padded), which rejects near-camera occluder/outlier clouds.
            lo = np.asarray(previous_bbox["min"], dtype=float) - 0.15
            hi = np.asarray(previous_bbox["max"], dtype=float) + 0.15
            pts = pts[np.all((pts >= lo) & (pts <= hi), axis=1)]
        if len(pts) >= min_points:
            per_view_points[name] = pts
    if not per_view_points:
        raise ValueError("no view produced enough points for re-measurement")

    views_used = sorted(per_view_points)
    all_points = np.concatenate([per_view_points[n] for n in views_used], axis=0)
    clusters = cluster_region_points(all_points)
    if clusters:
        if previous_center is not None:
            prev = np.asarray(previous_center, dtype=float)
            chosen = min(clusters, key=lambda c: float(
                np.linalg.norm(np.asarray(cluster_box(c)["center"]) - prev)))
        else:
            ordered = order_clusters(clusters, cameras_obj,
                                     cameras_obj.get("resolution"))
            chosen = ordered[0]
        candidate = cluster_box(chosen)
        cluster_note = f"3D components={len(clusters)}"
    else:
        candidate = point_cloud_scale(all_points)
        cluster_note = "no 3D component >= min_points; robust percentile box"

    # GT-free scale constraint.
    from p2s.measurement.fixture_priors import category_prior

    prior = category_prior(category, priors)
    degraded_path = None
    if prior.get("matched"):
        constrained = constrain_box(category, candidate, priors=priors)
        bbox = constrained["bbox"]
        untrusted = bool(constrained["untrusted"])
        reasons = list(constrained["reasons"])
        clipped = bool(constrained["clipped"])
        scale_source = "fixture_priors_category_interval"
        prior_matched = True
    else:
        # Uncovered category: point-cloud scale estimate, clipped to the global
        # default extent interval, and record the degradation explicitly.
        est = point_cloud_scale(all_points)
        size = np.asarray(est["size"], dtype=float)
        default_extent = (prior.get("extent_m") or [0.02, 2.5])
        longest = float(size.max())
        clipped = False
        if longest > float(default_extent[1]):
            size = size * (float(default_extent[1]) / longest)
            clipped = True
        lo = np.asarray(est["center"]) - size / 2.0
        hi = np.asarray(est["center"]) + size / 2.0
        bbox = _box_from_bounds(lo, hi)
        untrusted = longest < float(default_extent[0])
        reasons = [f"prior not matched for category {category!r}; "
                   "point-cloud scale estimate used"]
        scale_source = "point_cloud_scale_estimate"
        prior_matched = False
        degraded_path = "point_cloud_scale_estimate"

    n_views = len(views_used)
    kind = "untrusted" if untrusted else ("high" if n_views >= 2 else "medium")
    if n_views < 2:
        degraded_path = degraded_path or "single_view_recheck"
    facts = make_facts(
        object_id,
        bbox=bbox,
        source={"kind": "inferred", "method": "remeasure_masked_union"},
        views=views_used,
        notes=[
            "Phase 9 in-session recheck (low-confidence fallback requeued)",
            f"mask_source={mask_source_counts}",
            f"{cluster_note}",
            f"category={category!r}",
            f"prior_matched={prior_matched}",
            f"scale_source={scale_source}",
            f"depth_alignment={scale_alignment_method}",
            f"clipped={clipped}",
        ] + reasons,
        confidence={
            "kind": kind,
            "untrusted": untrusted,
            "method": "remeasure_masked_union",
            "rechecked": True,
            "prior_matched": prior_matched,
            "scale_source": scale_source,
            "degraded_path": degraded_path,
            "reasons": reasons,
            "n_views": n_views,
        },
        extra={
            "remeasure": {
                "rechecked": True,
                "n_views": n_views,
                "mask_source": mask_source_counts,
                "prior_matched": prior_matched,
                "prior": prior,
                "scale_source": scale_source,
                "depth_alignment": scale_alignment_method,
                "degraded_path": degraded_path,
                "clipped": clipped,
                "untrusted": untrusted,
                "reasons": reasons,
                "n_points": int(len(all_points)),
            },
            "prior": prior,
        },
    )
    return facts


def _categories_from_object(object_dir: Path, facts: Mapping[str, Any] | None) -> str | None:
    meta_path = object_dir / "object.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            cat = meta.get("category_name") or meta.get("category")
            if cat:
                return str(cat)
        except ValueError:
            pass
    notes = " ".join((facts or {}).get("notes") or [])
    marker = "category="
    if marker in notes:
        chunk = notes.split(marker, 1)[1]
        if chunk.startswith("'") or chunk.startswith('"'):
            quote = chunk[0]
            end = chunk.find(quote, 1)
            return chunk[1:end] if end > 0 else None
    return object_dir.name


def remeasure_object_dir(object_dir: str | Path, *,
                         priors: Mapping[str, Any] | None = None,
                         scale_align: bool = False,
                         force: bool = False) -> dict[str, Any]:
    """Recheck one object directory's facts in place.

    Returns ``{"object_id", "before", "after", "rechecked", "error"}`` and
    writes ``remeasure_report.json`` + ``facts.json`` when the recheck succeeds.
    Low-confidence facts that could not be rechecked are marked
    ``recheck_exhausted`` (never silently finalised without a trace).
    """
    from p2s.measurement.facts import write_facts

    object_dir = Path(object_dir)
    facts_path = object_dir / "facts.json"
    if not facts_path.exists():
        return {"object_id": object_dir.name, "rechecked": False,
                "error": "missing facts.json"}
    facts = json.loads(facts_path.read_text(encoding="utf-8"))
    if not force and not needs_remeasure(facts):
        return {"object_id": object_dir.name, "rechecked": False,
                "skipped": True, "before": facts}
    # Queue marker first (low objects are never silently finalised).
    if is_fallback_facts(facts):
        facts = queue_remeasure(facts)
        write_facts(facts_path, facts)
    evidence = object_dir / "evidence"
    cameras_path = object_dir / "cameras.json"
    if not cameras_path.exists():
        cameras_path = evidence / "cameras.json"
    report: dict[str, Any] = {
        "object_id": object_dir.name,
        "before_method": facts_method(facts),
        "before_confidence": facts.get("confidence"),
        "rechecked": False,
    }
    try:
        cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
        masks = {}
        mask_source = None
        try:
            from p2s.perception.prompt_regen import (prompt_regen_enabled,
                                                     resolve_masks)
            if prompt_regen_enabled():
                resolved = resolve_masks(object_dir)
                masks = dict(resolved["masks"])
                mask_source = resolved["mask_source"]
        except Exception:
            mask_source = None
        if mask_source is None:
            mask_dir = evidence / "mask"
            if mask_dir.is_dir():
                masks = {p.stem: np.load(p).astype(bool)
                         for p in sorted(mask_dir.glob("*.npy"))}
        depths = {}
        depth_dir = evidence / "depth"
        if depth_dir.is_dir():
            depths = {p.stem: np.load(p).astype(np.float64)
                      for p in sorted(depth_dir.glob("*.npy"))}
        if not depths:
            raise FileNotFoundError(f"no depth arrays in {depth_dir}")
        category = _categories_from_object(object_dir, facts)
        previous_center = (facts.get("bbox") or {}).get("center")
        new_facts = remeasure_from_evidence(
            str(object_dir.name), cameras, masks, depths,
            category=category, priors=priors,
            previous_center=previous_center,
            previous_bbox=facts.get("bbox"), scale_align=scale_align)
        new_facts["remeasure"]["previous_method"] = facts_method(facts)
        new_facts["remeasure"]["previous_bbox"] = facts.get("bbox")
        if mask_source is not None:
            new_facts["mask_source"] = mask_source
        write_facts(facts_path, new_facts)
        report.update({
            "rechecked": True,
            "after_method": facts_method(new_facts),
            "after_confidence": new_facts.get("confidence"),
            "after_bbox": new_facts.get("bbox"),
            "prior_matched": (new_facts.get("remeasure") or {}).get("prior_matched"),
            "degraded_path": (new_facts.get("confidence") or {}).get("degraded_path"),
        })
    except Exception as exc:  # keep trace, do not silently finalise
        conf = facts.setdefault("confidence", {})
        conf["recheck_attempted"] = True
        conf["recheck_exhausted"] = True
        conf["recheck_error"] = f"{type(exc).__name__}: {exc}"
        write_facts(facts_path, facts)
        report.update({"error": f"{type(exc).__name__}: {exc}",
                       "after_confidence": conf})
    report_path = object_dir / "remeasure_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                      default=str) + "\n", encoding="utf-8")
    return report


def complete_collapsed_axes(facts: Mapping[str, Any], category: str | None, *,
                            priors: Mapping[str, Any] | None = None
                            ) -> dict[str, Any]:
    """Phase 10 P3: complete below-minimum axes from the category prior.

    A recheck box whose measured extent on an axis collapsed below the
    category prior minimum (e.g. depth-region masks projecting onto a
    countertop) is completed to the prior minimum on that axis while keeping
    the measured box centre (z bottom preserved for the vertical axis).  The
    output is marked ``confidence.kind = medium`` (not high) with full
    provenance; axes above the prior maximum are left as clipped.
    """
    from p2s.measurement.fixture_priors import category_prior, load_fixture_priors

    priors = priors if priors is not None else load_fixture_priors()
    prior = category_prior(category, priors)
    if not prior.get("matched"):
        raise ValueError(f"no fixture prior for category {category!r}")
    out = json.loads(json.dumps(facts))
    conf = out.setdefault("confidence", {})
    bbox = out.get("bbox") or {}
    if not bbox.get("size") or not bbox.get("center"):
        raise ValueError("facts box missing size/center")
    values = [float(v) for v in bbox["size"]]
    center = [float(v) for v in bbox["center"]]
    original = list(values)
    completed: list[dict[str, Any]] = []
    axes = prior.get("axes_m")
    if axes and len(axes) == 3:
        for axis in range(3):
            low = float(axes[axis][0])
            if values[axis] < low:
                completed.append({"axis": axis, "from": values[axis],
                                  "to": low,
                                  "source": "axes_m_min"})
                values[axis] = low
    height_interval = prior.get("height_m")
    if height_interval and values[2] < float(height_interval[0]):
        low = float(height_interval[0])
        completed.append({"axis": 2, "from": values[2], "to": low,
                          "source": "height_m_min"})
        values[2] = low
    extent_interval = prior.get("extent_m")
    if extent_interval and max(values) < float(extent_interval[0]):
        low = float(extent_interval[0])
        longest = max(range(3), key=lambda i: values[i])
        completed.append({"axis": longest, "from": values[longest],
                          "to": low, "source": "extent_m_min"})
        values[longest] = low
    if not completed:
        # No axis needs raising; the prior may already have been applied by the
        # Phase 9 constrain step (box now satisfies all intervals) while the
        # confidence flag stayed untrusted.  Re-validate before promoting.
        from p2s.measurement.fixture_priors import constrain_box

        validation = constrain_box(category, bbox, priors=priors)
        if validation.get("untrusted"):
            return out
        resolved = []
        for reason in conf.get("reasons") or []:
            text = str(reason)
            if "below minimum" in text:
                resolved.append(text)
        if not resolved and not conf.get("untrusted"):
            return out
        conf.update({
            "kind": "medium",
            "untrusted": False,
            "prior_matched": True,
            "prior_resolved_reasons": resolved,
            "method": "prior_validated_evidence_recheck",
            "rechecked": True,
            "phase10_p3": "prior_validation",
        })
        out.setdefault("remeasure", {})["prior_validation"] = {
            "resolved_reasons": resolved,
            "validated_bbox": validation["bbox"],
            "prior": validation.get("prior"),
        }
        out.setdefault("notes", []).append(
            "Phase 10 P3 prior validation: box satisfies category intervals")
        return out
    bottom = center[2] - 0.5 * original[2]
    below_floor = bottom < -0.05
    new_center = [center[0], center[1], bottom + 0.5 * values[2]]
    new_bbox = {
        "min": [new_center[i] - 0.5 * values[i] for i in range(3)],
        "max": [new_center[i] + 0.5 * values[i] for i in range(3)],
        "size": values,
        "center": new_center,
    }
    out["bbox"] = new_bbox
    prior_completion = {
        "completed_axes": completed,
        "original_size": original,
        "new_size": values,
        "centre_before": center,
        "centre_after": new_center,
        "bottom_preserved": True,
    }
    out.setdefault("remeasure", {})["prior_completion"] = prior_completion
    out.setdefault("notes", []).append(
        "Phase 10 P3 prior completion: " + ", ".join(
            f"axis{a['axis']} {a['from']:.3f}->{a['to']:.3f}" for a in completed))
    conf.update({
        "kind": "untrusted" if below_floor else "medium",
        "untrusted": bool(below_floor),
        "prior_matched": True,
        "prior_completed_axes": completed,
        "prior_completion": prior_completion,
        "method": "prior_completed_evidence_recheck",
        "rechecked": True,
        "phase10_p3": "prior_completion",
    })
    return out
