"""Phase 5 P2: batch fixture measurement constrained by fixture priors.

One call reads a scene input package's cameras and full-scene depth once,
then measures every fixture entry of the plan against the same aligned depth
maps.  Each measured box is constrained/validated by ``fixture_priors``
(size clipping or ``untrusted`` flag with recorded reasons) before its
``facts.json`` is written.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _region_box(region: Any, width: int, height: int
                ) -> tuple[int, int, int, int] | None:
    if isinstance(region, str) and region in ("tl", "tr", "bl", "br", "full"):
        half_w, half_h = width // 2, height // 2
        x = 0 if region in ("tl", "bl", "full") else half_w
        y = 0 if region in ("tl", "tr", "full") else half_h
        w = width if region == "full" else half_w
        h = height if region == "full" else half_h
        return x, y, x + w, y + h
    if isinstance(region, (list, tuple)) and len(region) == 4:
        x, y, w, h = (int(v) for v in region)
        return x, y, x + w, y + h
    return None


def _crop_view(view: Mapping[str, Any], box: tuple[int, int, int, int]
               ) -> dict[str, Any]:
    out = dict(view)
    x0, y0, x1, y1 = box
    k = [list(row) for row in view["K"]]
    k[0][2] = float(k[0][2]) - x0
    k[1][2] = float(k[1][2]) - y0
    out["K"] = k
    out["image_size"] = [x1 - x0, y1 - y0]
    return out


def measure_scene_fixtures(scene_input: str | Path, plan: Mapping[str, Any],
                           out_root: str | Path, *,
                           priors_path: str | Path | None = None,
                           max_points_per_view: int = 40000
                           ) -> dict[str, Any]:
    """Measure every non-free fixture in ``plan`` in one batch pass."""
    from p2s.measurement.carving import backproject_view
    from p2s.measurement.facts import make_facts, write_facts
    from p2s.measurement.fixture_priors import (constrain_box,
                                                load_fixture_priors)
    from p2s.measurement.regions import (cluster_box, cluster_region_points,
                                         order_clusters)
    from p2s.perception.align import align_scales

    scene_input = Path(scene_input)
    out_root = Path(out_root)
    priors = load_fixture_priors(priors_path)
    cameras = json.loads((scene_input / "cameras.json").read_text(encoding="utf-8"))
    resolution = cameras.get("resolution") or [512, 512]
    width, height = int(resolution[0]), int(resolution[1])
    depth_dir = scene_input / "depth"
    depths = {path.stem: np.load(path).astype(np.float32)
              for path in sorted(depth_dir.glob("*.npy"))}
    views_by_name = {str(view["name"]): view for view in cameras.get("views") or []}
    depths = {name: depth for name, depth in depths.items() if name in views_by_name}
    if not depths:
        raise ValueError(f"no depth maps in {depth_dir}")
    masks = {name: np.isfinite(depth) & (depth > 0.1)
             for name, depth in depths.items()}
    try:
        alignment = align_scales(depths, cameras.get("views") or [], masks)
        scales = alignment.get("scales") or {}
        depths = {name: (depth * float(scales.get(name, 1.0))).astype(np.float32)
                  for name, depth in depths.items()}
    except Exception:
        scales = {}

    results: dict[str, Any] = {}
    for entry in plan.get("objects") or []:
        object_id = str(entry.get("object_id"))
        if entry.get("free") or object_id.startswith("p3_free"):
            continue
        category = entry.get("category")
        box = _region_box(entry.get("region"), width, height)
        points = []
        views_used = []
        for name, depth in depths.items():
            view = views_by_name[name]
            if box is not None:
                x0, y0, x1, y1 = box
                depth_crop = depth[y0:y1, x0:x1]
                view_use = _crop_view(view, box)
            else:
                depth_crop = depth
                view_use = view
            valid = np.isfinite(depth_crop) & (depth_crop > 0.1)
            if not valid.any():
                continue
            cutoff = float(np.percentile(depth_crop[valid], 80))
            mask = valid & (depth_crop <= cutoff)
            pts = backproject_view(mask, depth_crop, view_use)
            if len(pts) == 0:
                continue
            keep = (pts[:, 2] > -0.05) & (pts[:, 2] < 3.0)
            pts = pts[keep]
            if len(pts) >= 10:
                points.append(pts[-max_points_per_view:] if len(pts) > max_points_per_view else pts)
                views_used.append(name)
        object_dir = out_root / object_id
        if not points:
            results[object_id] = {"ok": False, "error": "no usable depth points"}
            continue
        all_points = np.concatenate(points, axis=0)
        clusters = cluster_region_points(all_points)
        if not clusters:
            results[object_id] = {"ok": False, "error": "no 3D component"}
            continue
        ordered = order_clusters(clusters, cameras.get("views") or [], resolution)
        chosen = None
        diagnostics = []
        for cluster in ordered:
            candidate = cluster_box(cluster)
            constrained = constrain_box(category, candidate, priors=priors)
            diagnostics.append({
                "raw_size": candidate["size"],
                "clipped": constrained["clipped"],
                "untrusted": constrained["untrusted"],
                "reasons": constrained["reasons"],
                "prior_matched": constrained["prior"]["matched"],
            })
            if not constrained["untrusted"]:
                chosen = constrained
                break
        if chosen is None:
            chosen = constrain_box(category, cluster_box(ordered[0]), priors=priors)
            chosen["untrusted"] = True
        confidence_kind = "untrusted" if chosen["untrusted"] else "low"
        facts = make_facts(
            object_id, bbox=chosen["bbox"],
            source={"kind": "inferred",
                    "method": "batch_depth_region_prior"},
            views=views_used,
            notes=["batch fixture measurement (single scene depth pass)",
                   "near-surface percentile 80",
                   f"category={category!r}",
                   f"prior_matched={chosen['prior']['matched']}",
                   f"clipped={chosen['clipped']}"] + list(chosen["reasons"]),
            confidence={"kind": confidence_kind,
                        "untrusted": bool(chosen["untrusted"]),
                        "method": "batch_depth_region_prior",
                        "reasons": list(chosen["reasons"])},
            extra={"prior": chosen["prior"],
                   "clipped": bool(chosen["clipped"]),
                   "candidates_checked": diagnostics})
        write_facts(object_dir / "facts.json", facts)
        results[object_id] = {"ok": True, "bbox": chosen["bbox"],
                              "untrusted": chosen["untrusted"],
                              "clipped": chosen["clipped"]}
    summary = {"scene_input": str(scene_input), "fixtures": len(results),
               "ok": sum(1 for r in results.values() if r.get("ok")),
               "untrusted": sorted(k for k, v in results.items()
                                   if v.get("untrusted")),
               "results": results}
    _write_json(out_root / "batch_measure_report.json", summary)
    return summary
