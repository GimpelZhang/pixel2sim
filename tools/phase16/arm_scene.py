#!/usr/bin/env python3
"""Phase 16: scene.xml maintenance helpers for P16 arms.

P16 arms are derived from the materialised combined P15 terminal base arm
(geometry body ``combination_p15`` + F2 room structure/appearance layer).
Arm builders must preserve that appearance/structure layer:

  * ``update_scene_object_poses(run_dir)`` — update only the object body
    pos/quat in ``scene/scene.xml`` from each object's ``fit.json`` pose
    (same composition as ``p2s.scene.assembly._apply_pose``) without touching
    meshes, materials, textures or room structure;
  * ``reapply_appearance(run_dir, scene)`` — after a full ``integrate()``
    rebuild (geometry changed by fitted-facts materialization / new objects),
    re-inject the F2 room structure and re-apply the transplanted
    appearance/texture/lighting layer.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _compose_pose(local_pos, local_quat, pose: dict[str, Any]):
    from scipy.spatial.transform import Rotation

    fit_rot = Rotation.from_euler("xyz", pose.get("rpy", (0, 0, 0)))
    xyz = np.asarray(pose.get("xyz", (0, 0, 0)), dtype=float)
    pos = np.asarray(local_pos, dtype=float)
    q = local_quat
    q0 = Rotation.from_quat([q[1], q[2], q[3], q[0]])
    new_pos = xyz + fit_rot.apply(pos)
    new_quat = (fit_rot * q0).as_quat()
    return new_pos, new_quat


def update_scene_object_poses(run_dir: str | Path) -> dict[str, Any]:
    """Update object body poses in scene.xml from fit.json (preserve assets)."""
    run_dir = Path(run_dir)
    scene_xml = run_dir / "scene" / "scene.xml"
    objects_dir = run_dir / "objects"
    if not scene_xml.exists() or not objects_dir.is_dir():
        return {"updated_bodies": 0, "missing": ["scene_or_objects"]}
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    worldbody = root.find("worldbody")
    if worldbody is None:
        return {"updated_bodies": 0, "missing": ["worldbody"]}
    by_name = {str(b.get("name")): b for b in worldbody.findall("body")}
    updated = 0
    missing: list[str] = []
    for object_dir in sorted(objects_dir.iterdir()):
        if not object_dir.is_dir():
            continue
        obj_xml = object_dir / "object.xml"
        fit = _read(object_dir / "fit.json")
        pose = fit.get("pose")
        if not obj_xml.exists() or pose is None:
            continue
        try:
            oroot = ET.parse(obj_xml).getroot()
        except ET.ParseError:
            continue
        owb = oroot.find("worldbody")
        if owb is None:
            continue
        oid = object_dir.name
        for local_body in owb.findall("body"):
            local_name = str(local_body.get("name") or "")
            candidates = [f"{oid}__{local_name}", local_name]
            target = next((by_name[c] for c in candidates if c in by_name), None)
            if target is None:
                missing.append(f"{oid}__{local_name}")
                continue
            pos = [float(v) for v in (local_body.get("pos") or "0 0 0").split()]
            qtxt = (local_body.get("quat") or "1 0 0 0").split()
            quat = [float(v) for v in (qtxt + ["0", "0", "0", "0"])[:4]]
            new_pos, new_quat = _compose_pose(pos, quat, pose)
            target.set("pos", " ".join(f"{v:.12g}" for v in new_pos))
            target.set(
                "quat",
                f"{new_quat[3]:.12g} {new_quat[0]:.12g} "
                f"{new_quat[1]:.12g} {new_quat[2]:.12g}")
            updated += 1
    ET.indent(tree, space="  ")
    tree.write(scene_xml, encoding="utf-8", xml_declaration=False)
    return {"updated_bodies": updated, "missing": missing[:20]}


def reapply_appearance(run_dir: str | Path, scene: str) -> dict[str, Any]:
    """Re-inject F2 structure + appearance layer after integrate()."""
    from tools.phase16.materialize_base_arm import transplant_into_dir

    return transplant_into_dir(Path(run_dir), scene)
