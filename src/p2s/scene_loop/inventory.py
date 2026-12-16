"""Measurement-vs-built inventory check (Phase 4 P3, paper A.2.3).

Median frame residuals are insensitive to small deleted entities; this check is
the path that catches deletions: every measured entity must appear in the built
scene, and its built footprint must be plausible against the measured box.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def measured_entities(run_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Entities with a measured facts file, with their bbox extent."""
    run_dir = Path(run_dir)
    out: dict[str, dict[str, Any]] = {}
    objects = run_dir / "objects"
    if not objects.is_dir():
        return out
    for object_dir in sorted(objects.iterdir()):
        facts = _read_json(object_dir / "facts.json")
        if not facts:
            continue
        bbox = facts.get("bbox") or {}
        size = bbox.get("size")
        if not size and bbox.get("min") and bbox.get("max"):
            size = [float(b) - float(a) for a, b in zip(bbox["min"], bbox["max"])]
        out[object_dir.name] = {
            "object_id": object_dir.name,
            "size": [float(v) for v in size] if size else None,
            "longest_extent_m": (max(float(v) for v in size) if size else 0.0),
            "facts_source": (facts.get("source") or {}).get("method"),
        }
    return out


def built_entities(run_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Object ids present in the integrated scene.xml and their world AABB."""
    run_dir = Path(run_dir)
    xml = run_dir / "scene" / "scene.xml"
    if not xml.exists():
        return {}
    root = ET.parse(xml).getroot()
    objects: dict[str, list[float]] = {}
    for body in root.iter("body"):
        name = body.get("name") or ""
        if "__" not in name:
            continue
        object_id = name.split("__", 1)[0]
        entry = objects.setdefault(object_id, [float("inf")] * 3
                                   + [float("-inf")] * 3)
        # geom aabb is local; the body transform chain is applied by MuJoCo
        # below, so XML-only footprint is filled from the model.
    try:
        import mujoco
        import numpy as np

        model = mujoco.MjModel.from_xml_path(str(xml))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        boxes: dict[str, list[float]] = {}
        for geom_id in range(model.ngeom):
            body_id = int(model.geom_bodyid[geom_id])
            body_name = mujoco.mj_id2name(
                model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
            if "__" not in body_name:
                continue
            object_id = body_name.split("__", 1)[0]
            aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
            # MuJoCo geom_aabb is (center, half-size) in the geom frame.
            center = aabb[:3]
            half = aabb[3:]
            lo = center - half
            hi = center + half
            corners = np.asarray([[x, y, z] for x in (lo[0], hi[0])
                                  for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
            world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id])
            entry = boxes.setdefault(object_id,
                                     [float("inf")] * 3 + [float("-inf")] * 3)
            entry[:3] = np.minimum(entry[:3], world.min(axis=0)).tolist()
            entry[3:] = np.maximum(entry[3:], world.max(axis=0)).tolist()
        objects = boxes
    except Exception:
        objects = {}
    out: dict[str, dict[str, Any]] = {}
    for object_id, values in objects.items():
        if values[0] == float("inf"):
            continue
        size = [values[3 + axis] - values[axis] for axis in range(3)]
        out[object_id] = {
            "object_id": object_id,
            "world_aabb_size": [float(v) for v in size],
            "longest_extent_m": float(max(size)),
        }
    return out


def inventory_check(run_dir: str | Path,
                    *, min_missing_extent_m: float = 0.0) -> dict[str, Any]:
    """Compare the measured entity list with the built scene."""
    measured = measured_entities(run_dir)
    built = built_entities(run_dir)
    missing = [
        {**entry, "kind": "missing_entity"}
        for object_id, entry in sorted(measured.items())
        if object_id not in built
        and entry["longest_extent_m"] >= float(min_missing_extent_m)
    ]
    extra = [object_id for object_id in sorted(built) if object_id not in measured]
    footprint = []
    for object_id, measured_entry in sorted(measured.items()):
        built_entry = built.get(object_id)
        if built_entry is None or not measured_entry.get("longest_extent_m"):
            continue
        ratio = (built_entry["longest_extent_m"]
                 / max(measured_entry["longest_extent_m"], 1e-9))
        if ratio < 0.5 or ratio > 2.0:
            footprint.append({
                "object_id": object_id,
                "measured_extent_m": measured_entry["longest_extent_m"],
                "built_extent_m": built_entry["longest_extent_m"],
                "ratio": ratio,
            })
    return {
        "measured_count": len(measured),
        "built_count": len(built),
        "missing": missing,
        "extra": extra,
        "footprint_mismatches": footprint,
        "ok": not missing,
    }
