"""Scene assembly for Phase 3 P6.

Mechanically merges per-object MJCF files into one ``scene.xml``:

  * every body/joint/geom/site/mesh/material name gets an ``<object_id>__`` prefix
    (paper C.2 name-prefix rule);
  * each object's ``<compiler>``/``<asset>`` contributes to one scene-level asset
    block, with mesh paths rewritten relative to the scene directory;
  * each object is placed by a wrapper body carrying the fitted pose, so the
    object's own root offset is preserved;
  * ``<equality>``/``<contact>`` fragments are merged with prefixed references.
"""

from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping

import numpy as np

NAME_ATTRS = {
    "body", "joint", "geom", "site", "mesh", "material", "texture", "hfield",
    "light", "camera", "tendon", "actuator", "sensor", "equality", "contact",
    "exclude", "pair",
}
REFERENCE_ATTRS = {
    "mesh", "material", "texture", "joint1", "joint2", "joint", "body1", "body2",
    "body", "geom1", "geom2", "site1", "site2", "tendon1", "tendon2",
}


def _prefix(prefix: str, value: str | None) -> str | None:
    if value is None or value.startswith(prefix):
        return value
    return prefix + value


def _prefix_tree(element: ET.Element, prefix: str) -> None:
    for node in element.iter():
        if "name" in node.attrib:
            node.set("name", _prefix(prefix, node.get("name")))
        for attr in REFERENCE_ATTRS:
            if attr in node.attrib and node.get(attr):
                node.set(attr, _prefix(prefix, node.get(attr)))


def _pose_quat(rpy: Any) -> list[float]:
    from p2s.physics_export.transforms import rpy_to_quat

    return list(rpy_to_quat(rpy))
def _load_pose(object_dir: Path, poses: Mapping[str, Any] | None) -> dict[str, Any] | None:
    object_id = object_dir.name
    if poses and object_id in poses:
        return poses[object_id]
    fit = object_dir / "fit.json"
    if fit.exists():
        try:
            return (json.loads(fit.read_text(encoding="utf-8")) or {}).get("pose")
        except ValueError:
            return None
    return None


def _apply_pose(body: ET.Element, pose: Mapping[str, Any]) -> None:
    """Compose the fitted object pose onto a top-level MJCF body.

    MuJoCo only allows free joints on top-level bodies, so the placement cannot
    be a wrapper body; it is composed into the object's existing root pos/quat.
    """
    from scipy.spatial.transform import Rotation

    fit = Rotation.from_euler("xyz", pose.get("rpy", (0, 0, 0)))
    xyz = np.asarray(pose.get("xyz", (0, 0, 0)), dtype=float)
    pos = np.asarray([float(v) for v in (body.get("pos") or "0 0 0").split()], dtype=float)
    quat_text = (body.get("quat") or "1 0 0 0").split()
    q0 = Rotation.from_quat([float(quat_text[1]), float(quat_text[2]),
                             float(quat_text[3]), float(quat_text[0])])
    new_pos = xyz + fit.apply(pos)
    new_quat = (fit * q0).as_quat()  # scipy is x y z w
    body.set("pos", " ".join(f"{v:.12g}" for v in new_pos))
    body.set("quat", f"{new_quat[3]:.12g} {new_quat[0]:.12g} "
                     f"{new_quat[1]:.12g} {new_quat[2]:.12g}")


def integrate(run_dir: str | Path, *, poses: Mapping[str, Any] | None = None,
              out_path: str | Path | None = None) -> dict[str, Any]:
    run_dir = Path(run_dir)
    objects_dir = run_dir / "objects"
    scene_dir = run_dir / "scene"
    scene_dir.mkdir(parents=True, exist_ok=True)
    out = Path(out_path) if out_path else scene_dir / "scene.xml"

    object_dirs = sorted(p for p in objects_dir.iterdir()
                         if p.is_dir() and (p / "object.xml").exists())
    if not object_dirs:
        raise FileNotFoundError("no object.xml files under objects/; run validate_physics first")

    root = ET.Element("mujoco", {"model": "p2s_scene"})
    ET.SubElement(root, "compiler", {
        "angle": "radian",
        "meshdir": "../objects",
        "autolimits": "true",
    })
    asset = ET.SubElement(root, "asset")
    worldbody = ET.SubElement(root, "worldbody")
    merged = {"objects": [], "equality": 0, "contact": 0}

    for object_dir in object_dirs:
        object_id = object_dir.name
        prefix = f"{object_id}__"
        tree = ET.parse(object_dir / "object.xml")
        obj_root = tree.getroot()

        # Assets: prefix names and rewrite mesh files to ../objects/<id>/meshes/...
        for node in obj_root.findall("./asset/*"):
            _prefix_tree(node, prefix)
            if node.tag == "mesh" and node.get("file"):
                file = node.get("file")
                node.set("file", f"{object_id}/meshes/{file}")
            asset.append(node)

        # Worldbody: keep top-level bodies top-level (free joints require it)
        # and compose the fitted pose into each one.
        pose = _load_pose(object_dir, poses)
        source_body = obj_root.find("worldbody")
        if source_body is not None:
            for child in list(source_body):
                _prefix_tree(child, prefix)
                if pose and child.tag == "body":
                    _apply_pose(child, pose)
                worldbody.append(child)

        for section in ("equality", "contact"):
            source = obj_root.find(section)
            if source is None:
                continue
            target = root.find(section)
            if target is None:
                target = ET.SubElement(root, section)
            for child in list(source):
                _prefix_tree(child, prefix)
                target.append(child)
                merged[section] += 1
        merged["objects"].append({"object_id": object_id,
                                  "pose": pose,
                                  "source": str(object_dir / "object.xml")})

    ET.indent(root, space="  ")
    tree = ET.ElementTree(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out, encoding="utf-8", xml_declaration=False)
    return {"scene_xml": str(out), "objects": merged["objects"],
            "n_objects": len(merged["objects"]),
            "equality_fragments": merged["equality"],
            "contact_fragments": merged["contact"]}


def _fixture_exemptions(included: list[str],
                        free_objects: set[str],
                        *, declared: Any | None = None) -> set[frozenset[str]]:
    """Fixture-fixture pairs whose contact_exempt covers designed assembly.

    Legacy path (``declared is None``) is unchanged: every pair of non-free
    objects is exempt (this is the historical ``ppen_percent``/C5 input and
    MUST NOT change; historical conclusions are not re-judged).

    Declared path (``declared`` given — a list of declarations, possibly
    empty): ONLY object pairs explicitly declared as designed fits are exempt.
    Pairs involving a free-standing object are NEVER exempt.  This feeds the
    independent ``ppen_percent_declared`` field.
    """
    ids = sorted(set(included))
    if declared is not None:
        entries = declared.get("declared_exempt", declared) if isinstance(declared, dict) else declared
        wanted: set[frozenset[str]] = set()
        for item in entries or []:
            if isinstance(item, dict):
                a = item.get("a") or item.get("object_a")
                b = item.get("b") or item.get("object_b")
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                a, b = item
            else:
                continue
            if not a or not b:
                continue
            a, b = str(a), str(b)
            if a in free_objects or b in free_objects:
                continue
            if a not in ids or b not in ids:
                continue
            wanted.add(frozenset({a, b}))
        return wanted
    exempt: set[frozenset[str]] = set()
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in free_objects or b in free_objects:
                continue
            exempt.add(frozenset({a, b}))
    return exempt


def _load_contact_declarations(run_dir: str | Path) -> list[dict[str, str]]:
    """Read explicit designed-contact declarations for a run.

    Sources (first present wins; both are optional and absent in legacy runs):
      1. ``scene/contact_declarations.json`` -> ``{"declared_exempt": [...]}``
      2. ``scene/plan.json`` -> ``"contact_exempt"`` list
    Each entry is ``{"a": <object_id>, "b": <object_id>, "reason": ...}``.
    """
    run = Path(run_dir)
    for path, key in ((run / "scene" / "contact_declarations.json", "declared_exempt"),
                      (run / "scene" / "plan.json", "contact_exempt")):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            continue
        entries = data.get(key) if isinstance(data, dict) else None
        if entries:
            return list(entries)
    return []


def _load_free_objects(run_dir: Path, included: list[str]) -> set[str]:
    path = run_dir / "scene" / "free_objects.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8")) or {}
        except ValueError:
            data = {}
        declared = data.get("free_objects")
        if isinstance(declared, list):
            return {str(oid) for oid in declared}
    # Legacy runs only encoded free-standing objects in the id prefix.
    return {oid for oid in included if oid.startswith("p3_free")}


def _strip_freejoints(xml_path: str | Path, anchored: set[str]
                      ) -> tuple[int, list[str]]:
    """Weld anchored fixtures and freeze their non-door/drawer joints.

    ``anchored`` holds object ids to weld to the world; free-standing objects
    keep their free joint.  Hinge/slide joints on door/drawer links stay
    operable; decorative joints (screws, faucet levers, knobs) are frozen so
    the anchored fixture has no unphysical drift under gravity.
    """
    from p2s.scene.scan import is_movable_part

    tree = ET.parse(str(xml_path))
    root = tree.getroot()
    removed = 0
    frozen: list[str] = []
    worldbody = root.find("worldbody")
    if worldbody is not None:
        for body in worldbody.iter("body"):
            name = body.get("name") or ""
            if "__" not in name:
                continue
            object_id = name.split("__", 1)[0]
            if object_id not in anchored:
                continue
            for child in list(body):
                if child.tag == "freejoint" or (
                        child.tag == "joint" and child.get("type") == "free"):
                    body.remove(child)
                    removed += 1
                elif child.tag == "joint":
                    joint_type = child.get("type") or "hinge"
                    if joint_type == "free":
                        continue
                    if not is_movable_part(child.get("name"), name, None):
                        frozen.append(str(child.get("name") or ""))
                        body.remove(child)
    if frozen:
        frozen_set = set(frozen)
        for section in ("equality", "contact", "tendon"):
            container = root.find(section)
            if container is None:
                continue
            for node in list(container):
                if any(str(value) in frozen_set for value in node.attrib.values()):
                    container.remove(node)
    tree.write(str(xml_path), encoding="utf-8", xml_declaration=False)
    return removed, frozen


def export_scene(run_dir: str | Path, *, poses: Mapping[str, Any] | None = None,
                 gates: Mapping[str, Any] | None = None,
                 free_objects: set[str] | None = None,
                 anchored: bool = False) -> dict[str, Any]:
    from p2s.scene.scan import joint_sweep_scene, scene_scan, steady_state_scene

    run_dir = Path(run_dir)
    scene_dir = run_dir / "scene"
    integrated = integrate(run_dir, poses=poses)
    xml = integrated["scene_xml"]
    included = [entry["object_id"] for entry in integrated["objects"]]
    free = set(free_objects) if free_objects is not None \
        else _load_free_objects(run_dir, included)
    anchored_ids = {oid for oid in included if oid not in free}
    removed_freejoints = 0
    frozen_joints: list[str] = []
    if anchored:
        removed_freejoints, frozen_joints = _strip_freejoints(xml, anchored_ids)
    exempt = _fixture_exemptions(included, free)
    declared_pairs = _fixture_exemptions(
        included, free, declared=_load_contact_declarations(run_dir))
    sanitized_meshes: list[dict[str, Any]] = []
    try:
        scan = scene_scan(xml, gates=gates, exempt_objects=exempt,
                          free_objects=free,
                          declared_exempt_objects=declared_pairs)
    except ValueError as exc:
        from p2s.scene.mesh_sanitize import (is_mesh_surface_error,
                                             sanitize_invalid_meshes)

        if not is_mesh_surface_error(exc):
            raise
        sanitized_meshes = sanitize_invalid_meshes(xml)
        scan = scene_scan(xml, gates=gates, exempt_objects=exempt,
                          free_objects=free,
                          declared_exempt_objects=declared_pairs)
    steady = steady_state_scene(xml, anchored=anchored)
    sweep = joint_sweep_scene(xml)
    # Free objects settle/roll and hinged doors may swing under gravity; only
    # NaN/warnings are blocking.  Drift/speed/joint_drift are report-only.
    blocking = [failure for failure in steady.get("failures", [])
                if failure.get("check") not in ("drift", "speed", "joint_drift")]
    report = {**integrated, "scan": scan, "steady": steady,
              "steady_blocking_failures": blocking, "joint_sweep": sweep,
              "sanitized_meshes": sanitized_meshes,
              "anchored": bool(anchored),
              "anchored_objects": sorted(anchored_ids) if anchored else [],
              "removed_freejoints": removed_freejoints,
              "frozen_joints": frozen_joints,
              "passed": bool(scan["ppen_percent"] < scan["ppen_max_percent"]
                             and not blocking and sweep["ok"])}
    out = scene_dir / "scene_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    return {**report, "report": str(out)}
