"""Phase 8 P1: paper E.7 scene closure (Closed) metric.

Paper E.7 verbatim criterion: a mesh passes when every edge is incident to
exactly two consistently oriented faces, vertex neighborhoods are manifold,
and there are no zero-area or duplicate triangles.  The check itself is the
existing implementation ``p2s.physics_export.mesh_integrity.inspect_file``
(never duplicated here).

Metric definitions:

* **Primary (paper E.7)**: surface-area-weighted percentage of *delivered*
  scene meshes that pass the closure check, per scene, averaged equally over
  valid/delivered scenes:
  ``C_area = 100 * sum_s (1/N_valid) * sum_{m in M_s} A_m 1[pass] / sum A_m``.
* **Secondary coverage-penalty variant** (report-only): un-delivered/failed
  objects contribute their ground-truth surface area as a failing (0-score)
  area; the area source is disclosed as ``gt``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from p2s.physics_export.mesh_integrity import inspect_file, load_mesh

MAX_MESH_BYTES = 20_000_000


def inspect_mesh_closure(path: str | Path, *, max_bytes: int = MAX_MESH_BYTES
                         ) -> dict[str, Any]:
    """One delivered mesh: closure verdict + area via ``inspect_file``."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        return {"path": str(path), "closed": False, "area": 0.0,
                "error": "missing", "skipped": False}
    if size > max_bytes:
        return {"path": str(path), "closed": False, "area": 0.0,
                "error": None, "skipped": True,
                "note": f"mesh > {max_bytes} bytes"}
    try:
        report = inspect_file(path)
        mesh = load_mesh(path)
        area = float(mesh.area)
        return {
            "path": str(path),
            "closed": bool(report.closed),
            "area": area,
            "boundary_edges": int(report.boundary_edges),
            "nonmanifold_edges": int(report.nonmanifold_edges),
            "degenerate_faces": int(report.degenerate_faces),
            "duplicate_faces": int(report.duplicate_faces),
            "skipped": False,
            "error": None,
        }
    except Exception as exc:  # unreadable mesh counts as not closed
        return {"path": str(path), "closed": False, "area": 0.0,
                "error": f"{type(exc).__name__}: {exc}", "skipped": False}


def scene_closure(meshes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Area-weighted closure for one scene.

    Each entry may carry ``path`` (inspected with ``inspect_file``) or
    precomputed ``closed`` / ``area`` (for synthetic tests).  Missing /
    un-delivered objects are not in ``meshes`` for the primary metric.
    """
    entries: list[dict[str, Any]] = []
    passing_area = 0.0
    total_area = 0.0
    passing_count = 0
    for index, item in enumerate(meshes):
        if item.get("path") is not None and "closed" not in item:
            entry = dict(inspect_mesh_closure(item["path"]))
            entry["id"] = item.get("id", Path(str(item["path"])).stem)
        else:
            entry = dict(item)
            entry.setdefault("closed", False)
            entry.setdefault("area", 0.0)
            entry.setdefault("id", entry.get("mesh_id", str(index)))
            entry["closed"] = bool(entry["closed"])
            entry["area"] = float(entry.get("area") or 0.0)
        entries.append(entry)
        total_area += entry["area"]
        if entry["closed"]:
            passing_area += entry["area"]
            passing_count += 1
    percent = (100.0 * passing_area / total_area) if total_area > 0 else None
    return {
        "closed_percent": percent,
        "passing_area": passing_area,
        "total_area": total_area,
        "mesh_count": len(entries),
        "passing_mesh_count": passing_count,
        "meshes": entries,
    }


def scene_closure_with_coverage_penalty(
    delivered_meshes: Sequence[Mapping[str, Any]],
    missing_gt_areas: Mapping[str, Any] | Sequence[float] | None = None,
) -> dict[str, Any]:
    """Primary + coverage-penalty (E.7 paper 77.9% row semantics) variant."""
    primary = scene_closure(delivered_meshes)
    if isinstance(missing_gt_areas, Mapping):
        missing_values = [float(v) for v in missing_gt_areas.values()]
        missing_ids = list(missing_gt_areas)
    else:
        missing_values = [float(v) for v in (missing_gt_areas or [])]
        missing_ids = [f"missing_{i}" for i in range(len(missing_values))]
    missing_area = float(sum(max(0.0, v) for v in missing_values))
    total_with_missing = float(primary["total_area"]) + missing_area
    coverage_percent = (
        100.0 * float(primary["passing_area"]) / total_with_missing
        if total_with_missing > 0 else None)
    return {
        **primary,
        "coverage_penalty": {
            "closed_percent": coverage_percent,
            "missing_gt_area": missing_area,
            "missing_ids": missing_ids,
            "missing_count": len(missing_values),
            "area_source": "gt",
            "report_only": True,
        },
    }


def delivered_visual_meshes(run_dir: str | Path,
                            object_ids: Sequence[str] | None = None
                            ) -> list[dict[str, Any]]:
    """List delivered visual meshes ``objects/<id>/meshes/visual/*.obj``."""
    run = Path(run_dir)
    objects_dir = run / "objects"
    entries: list[dict[str, Any]] = []
    if not objects_dir.is_dir():
        return entries
    wanted = set(object_ids) if object_ids is not None else None
    for object_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        if wanted is not None and object_dir.name not in wanted:
            continue
        visual = object_dir / "meshes" / "visual"
        if not visual.is_dir():
            continue
        for path in sorted(visual.glob("*.obj")):
            entries.append({"id": f"{object_dir.name}/{path.stem}",
                            "object_id": object_dir.name, "path": str(path)})
    return entries


def scene_closure_from_run(run_dir: str | Path, *,
                           delivered_objects: Sequence[str] | None = None,
                           gt_areas: Mapping[str, float] | None = None
                           ) -> dict[str, Any]:
    """Evaluate a run directory's delivered meshes; optional coverage penalty.

    ``delivered_objects`` lists the objects that should have been delivered
    (e.g. plan object ids); objects in it without any delivered visual mesh
    use ``gt_areas`` (when provided) for the coverage-penalty variant.
    """
    run = Path(run_dir)
    meshes = delivered_visual_meshes(run)
    missing_areas: dict[str, float] = {}
    if delivered_objects is not None and gt_areas is not None:
        have = {item["object_id"] for item in meshes}
        for object_id in delivered_objects:
            if object_id not in have and object_id in gt_areas:
                missing_areas[object_id] = float(gt_areas[object_id])
    result = scene_closure_with_coverage_penalty(meshes, missing_areas)
    result["run_dir"] = str(run)
    return result


def aggregate_closed(scene_results: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Primary = valid-scene equal-weight mean; coverage-penalty also shown."""
    from p2s.metrics.aggregation import valid_equal_mean

    per_scene = {name: (item.get("closed_percent")) for name, item in scene_results.items()}
    coverage = {name: ((item.get("coverage_penalty") or {}).get("closed_percent"))
                for name, item in scene_results.items()}
    return {
        "primary": {
            "policy": "valid_delivered_scene_equal_weight",
            **valid_equal_mean(list(per_scene.values())),
            "per_scene": per_scene,
        },
        "coverage_penalty": {
            "policy": "valid_scene_equal_weight_with_gt_area_penalty",
            "area_source": "gt",
            "report_only": True,
            **valid_equal_mean(list(coverage.values())),
            "per_scene": coverage,
        },
    }


def gt_visual_areas(gt_run_dir: str | Path) -> dict[str, float]:
    """GT object visual surface areas from a run's ``objects/<id>`` tree.

    Used only for the report-only coverage-penalty variant; reads
    ``objects/<id>/meshes/visual/*.obj`` (same layout as deliveries).
    """
    run = Path(gt_run_dir)
    out: dict[str, float] = {}
    objects_dir = run / "objects"
    if not objects_dir.is_dir():
        return out
    for object_dir in sorted(p for p in objects_dir.iterdir() if p.is_dir()):
        visual = object_dir / "meshes" / "visual"
        if not visual.is_dir():
            continue
        area = 0.0
        for path in sorted(visual.glob("*.obj")):
            try:
                area += float(load_mesh(path).area)
            except Exception:
                continue
        out[object_dir.name] = area
    return out
