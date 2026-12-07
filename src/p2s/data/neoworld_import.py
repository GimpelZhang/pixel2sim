"""NeoWorld-10K asset importer (T3 step 4).

Reads ``object.urdf`` + ``articulation.json`` + ``physics.json`` and produces an
:class:`~p2s.dsl.spec.AssetSpec` plus link-local visual/collision meshes:

    runs/<asset_id>/spec.json
    runs/<asset_id>/meshes/visual/<link>.obj      (+Z up, link-local)
    runs/<asset_id>/meshes/collision/<link>_N.obj (dataset's own hulls, copied)

Axis conversion happens here and only here on the input side: glTF is Y-up,
the URDF visual origin rpy (usually +90 deg about X) rotates it into the Z-up
link frame; the transform is baked into the OBJ vertices and the solid pose is
identity afterwards.
"""

from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from p2s.dsl.spec import AssetSpec, Joint, Link, Mimic, Pose, Solid

JOINT_TYPE_MAP = {
    "revolute": "revolute",
    "continuous": "continuous",
    "prismatic": "prismatic",
    "fixed": "fixed",
}
SUPPORTED_JOINT_TYPES = set(JOINT_TYPE_MAP)


# --------------------------------------------------------------------------
# URDF parsing
# --------------------------------------------------------------------------

def _floats(text: str | None, default: tuple[float, ...]) -> tuple[float, ...]:
    if not text:
        return default
    return tuple(float(x) for x in text.split())


def _origin(elem: ET.Element | None) -> Pose:
    if elem is None:
        return Pose()
    return Pose(_floats(elem.get("xyz"), (0, 0, 0)),
                _floats(elem.get("rpy"), (0, 0, 0)))


def _geometry(elem: ET.Element | None) -> dict[str, Any] | None:
    if elem is None:
        return None
    mesh = elem.find("mesh")
    if mesh is not None:
        return {"kind": "mesh", "path": mesh.get("filename") or ""}
    box = elem.find("box")
    if box is not None:
        return {"kind": "box", "size": _floats(box.get("size"), (0, 0, 0))}
    cyl = elem.find("cylinder")
    if cyl is not None:
        return {"kind": "cylinder", "radius": float(cyl.get("radius", 0)),
                "height": float(cyl.get("length", 0))}
    sph = elem.find("sphere")
    if sph is not None:
        return {"kind": "sphere", "radius": float(sph.get("radius", 0))}
    return None


def parse_urdf(path: Path) -> dict[str, Any]:
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    links = []
    for link in root.findall("link"):
        visuals = []
        for visual in link.findall("visual"):
            geo = _geometry(visual.find("geometry"))
            if geo is not None:
                visuals.append({"geometry": geo, "origin": _origin(visual.find("origin"))})
        collisions = []
        for collision in link.findall("collision"):
            geo = _geometry(collision.find("geometry"))
            if geo is not None:
                collisions.append({"name": collision.get("name"),
                                   "geometry": geo,
                                   "origin": _origin(collision.find("origin"))})
        inertial = link.find("inertial")
        mass, com, inertia = None, (0.0, 0.0, 0.0), None
        if inertial is not None:
            m = inertial.find("mass")
            if m is not None:
                mass = float(m.get("value", 0))
            com = _origin(inertial.find("origin")).xyz
            i = inertial.find("inertia")
            if i is not None:
                inertia = {k: float(i.get(k, 0))
                           for k in ("ixx", "ixy", "ixz", "iyy", "iyz", "izz")}
        links.append({"name": link.get("name"), "visuals": visuals,
                      "collisions": collisions, "mass": mass, "com": com,
                      "inertia": inertia})

    joints = []
    for joint in root.findall("joint"):
        parent = joint.find("parent")
        child = joint.find("child")
        axis = joint.find("axis")
        limit = joint.find("limit")
        dyn = joint.find("dynamics")
        mimic = joint.find("mimic")
        joints.append({
            "name": joint.get("name"),
            "type": joint.get("type"),
            "parent": parent.get("link") if parent is not None else None,
            "child": child.get("link") if child is not None else None,
            "origin": _origin(joint.find("origin")),
            "axis": _floats(axis.get("xyz") if axis is not None else None, (1, 0, 0)),
            "limits": ((float(limit.get("lower", 0)), float(limit.get("upper", 0)))
                       if limit is not None and limit.get("lower") is not None
                       else None),
            "damping": float(dyn.get("damping", 0)) if dyn is not None else None,
            "friction": float(dyn.get("friction", 0)) if dyn is not None else None,
            "mimic": ({"joint": mimic.get("joint"),
                       "multiplier": float(mimic.get("multiplier", 1)),
                       "offset": float(mimic.get("offset", 0))}
                      if mimic is not None else None),
        })
    return {"links": links, "joints": joints}


# --------------------------------------------------------------------------
# mesh conversion
# --------------------------------------------------------------------------

def _rotation(rpy: tuple[float, float, float]) -> np.ndarray:
    """Extrinsic XYZ: Rz(yaw) @ Ry(pitch) @ Rx(roll)."""
    roll, pitch, yaw = rpy
    cr, sr = np.cos(roll), np.sin(roll)
    cp, sp = np.cos(pitch), np.sin(pitch)
    cy, sy = np.cos(yaw), np.sin(yaw)
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]], dtype=float)
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]], dtype=float)
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]], dtype=float)
    return rz @ ry @ rx


def _transform(pose: Pose) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = _rotation(pose.rpy)
    m[:3, 3] = np.asarray(pose.xyz, dtype=float)
    return m


def _load_mesh(path: Path) -> trimesh.Trimesh:
    try:
        loaded = trimesh.load(path, force="scene", skip_materials=True)
    except TypeError:
        loaded = trimesh.load(path, force="scene")
    if isinstance(loaded, trimesh.Scene):
        if not loaded.geometry:
            raise ValueError(f"no geometry in {path}")
        if hasattr(loaded, "to_geometry"):
            mesh = loaded.to_geometry()
        else:  # trimesh < 4.6
            mesh = loaded.dump(concatenate=True)
    else:
        mesh = loaded
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError(f"unexpected mesh type {type(mesh)} for {path}")
    return mesh


def _geometry_only(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Drop textures/materials; the pipeline exports geometry only, and
    textured meshes make trimesh deep-copy every image."""
    return trimesh.Trimesh(vertices=np.asarray(mesh.vertices),
                           faces=np.asarray(mesh.faces), process=False)


def _convert_visual(src: Path, dst: Path, pose: Pose) -> dict[str, Any]:
    mesh = _geometry_only(_load_mesh(src))
    mesh.apply_transform(_transform(pose))
    dst.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(dst)
    return {"triangles": int(len(mesh.faces)),
            "bbox_min": [round(float(v), 6) for v in mesh.bounds[0]],
            "bbox_max": [round(float(v), 6) for v in mesh.bounds[1]]}


def _copy_collision(src: Path, dst: Path, pose: Pose) -> dict[str, Any]:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if np.allclose(_transform(pose), np.eye(4)):
        shutil.copyfile(src, dst)
        mesh = _load_mesh(src)
    else:
        mesh = _geometry_only(_load_mesh(src))
        mesh.apply_transform(_transform(pose))
        mesh.export(dst)
    return {"triangles": int(len(mesh.faces))}


# --------------------------------------------------------------------------
# import
# --------------------------------------------------------------------------

def import_asset(asset_dir: str | Path, out_dir: str | Path) -> AssetSpec:
    asset_dir = Path(asset_dir)
    out_dir = Path(out_dir)
    urdf_path = asset_dir / "object.urdf"
    art_path = asset_dir / "articulation.json"
    phys_path = asset_dir / "physics.json"
    if not urdf_path.exists():
        raise FileNotFoundError(urdf_path)
    urdf = parse_urdf(urdf_path)
    articulation = json.loads(art_path.read_text(encoding="utf-8")) if art_path.exists() else {}
    physics = json.loads(phys_path.read_text(encoding="utf-8")) if phys_path.exists() else {}

    art_links = {l.get("name"): l for l in articulation.get("links", [])}
    art_joints = {j.get("name"): j for j in articulation.get("joints", [])}

    spec = AssetSpec(asset_id=asset_dir.name)
    mesh_log: dict[str, Any] = {"visual": {}, "collision": {}}
    physics_links: dict[str, Any] = {}

    for link in urdf["links"]:
        name = link["name"]
        if not name:
            continue
        art_link = art_links.get(name, {})
        visuals = link["visuals"]
        solids: list[Solid] = []
        if not visuals and art_link.get("mesh"):
            # Fallback: articulation.json knows the mesh even if URDF has no visual.
            visuals = [{"geometry": {"kind": "mesh", "path": art_link["mesh"]},
                        "origin": Pose((0, 0, 0), tuple(art_link.get("mesh_to_link_rpy") or (0, 0, 0)))}]
        for index, visual in enumerate(visuals):
            geo = visual["geometry"]
            pose = visual["origin"]
            if geo["kind"] == "mesh":
                src = asset_dir / geo["path"]
                suffix = "" if len(visuals) == 1 else f"_{index}"
                dst = out_dir / "meshes" / "visual" / f"{name}{suffix}.obj"
                if src.exists():
                    info = _convert_visual(src, dst, pose)
                    solids.append(Solid("mesh_file",
                                        {"path": dst.relative_to(out_dir).as_posix()},
                                        Pose(), art_link.get("material")))
                    mesh_log["visual"][dst.name] = info
                else:
                    # Keep the reference; the exporter will report it as missing.
                    solids.append(Solid("mesh_file", {"path": geo["path"]}, pose))
            elif geo["kind"] == "box":
                solids.append(Solid("box", {"size": geo["size"]}, pose))
            elif geo["kind"] == "cylinder":
                solids.append(Solid("cylinder",
                                    {"radius": geo["radius"], "height": geo["height"]}, pose))
            elif geo["kind"] == "sphere":
                solids.append(Solid("sphere", {"radius": geo["radius"]}, pose))
        if not solids:
            # Some links are collision-only (kinematic helpers, screws).  Use
            # the collision mesh as the visual so the link still has geometry.
            fallback = None
            for index, collision in enumerate(link["collisions"]):
                geo = collision["geometry"]
                if geo["kind"] != "mesh":
                    continue
                src = asset_dir / geo["path"]
                if not src.exists():
                    continue
                dst = out_dir / "meshes" / "visual" / f"{name}_c{index}.obj"
                info = _copy_collision(src, dst, collision["origin"])
                solids.append(Solid("mesh_file",
                                    {"path": dst.relative_to(out_dir).as_posix()},
                                    Pose()))
                mesh_log["visual"][dst.name] = info
                fallback = "collision_mesh"
            if not solids:
                dst = out_dir / "meshes" / "visual" / f"{name}.obj"
                dst.parent.mkdir(parents=True, exist_ok=True)
                trimesh.creation.box(extents=(0.001, 0.001, 0.001)).export(dst)
                solids.append(Solid("mesh_file",
                                    {"path": dst.relative_to(out_dir).as_posix()},
                                    Pose()))
                fallback = "tiny_box"
            mesh_log.setdefault("visual_fallback", {})[name] = fallback

        collisions: list[Solid] = []
        for index, collision in enumerate(link["collisions"]):
            geo = collision["geometry"]
            pose = collision["origin"]
            if geo["kind"] == "mesh":
                src = asset_dir / geo["path"]
                dst = out_dir / "meshes" / "collision" / f"{name}_{index:02d}.obj"
                if src.exists():
                    info = _copy_collision(src, dst, pose)
                    collisions.append(Solid("mesh_file",
                                            {"path": dst.relative_to(out_dir).as_posix()},
                                            Pose()))
                    mesh_log["collision"][dst.name] = info
                else:
                    collisions.append(Solid("mesh_file", {"path": geo["path"]}, pose))
            elif geo["kind"] == "box":
                collisions.append(Solid("box", {"size": geo["size"]}, pose))
            elif geo["kind"] == "cylinder":
                collisions.append(Solid("cylinder",
                                        {"radius": geo["radius"], "height": geo["height"]}, pose))
            elif geo["kind"] == "sphere":
                collisions.append(Solid("sphere", {"radius": geo["radius"]}, pose))

        spec.links.append(Link(name=name, solids=solids,
                               collision_override=collisions or None))
        if link["mass"] is not None:
            physics_links[name] = {
                "mass": link["mass"], "com": list(link["com"]),
                "inertia": link["inertia"],
            }

    joint_dynamics: dict[str, Any] = {}
    for joint in urdf["joints"]:
        urdf_type = str(joint["type"])
        if urdf_type not in SUPPORTED_JOINT_TYPES:
            raise ValueError(f"joint {joint['name']!r}: unsupported URDF type {urdf_type!r}")
        art_joint = art_joints.get(joint["name"], {})
        q0 = float(art_joint.get("q0", art_joint.get("urdf", {}).get("rest", 0.0)) or 0.0)
        axis = tuple(joint["axis"])
        if urdf_type == "fixed":
            axis = (1.0, 0.0, 0.0)
        phys_joint = (physics.get("joints") or {}).get(joint["name"]) or {}
        mimic = None
        mimic_data = (joint["mimic"] or art_joint.get("mimic")
                      or phys_joint.get("mimic"))
        if mimic_data:
            mimic = Mimic(joint=str(mimic_data["joint"]),
                          multiplier=float(mimic_data.get("multiplier", 1.0)),
                          offset=float(mimic_data.get("offset", 0.0)))
        spec.joints.append(Joint(
            name=str(joint["name"]), type=JOINT_TYPE_MAP[urdf_type],
            parent=str(joint["parent"]), child=str(joint["child"]),
            origin_xyz=tuple(joint["origin"].xyz),
            origin_rpy=tuple(joint["origin"].rpy),
            axis=axis, limits=joint["limits"], q0=q0, mimic=mimic,
        ))
        behavior_obj = phys_joint.get("behavior") or {}
        dynamics: dict[str, Any] = {}
        if joint.get("damping") is not None or joint.get("friction") is not None:
            dynamics.update({"damping": joint.get("damping"),
                             "frictionloss": joint.get("friction")})
        if behavior_obj.get("mode"):
            dynamics["behavior"] = str(behavior_obj["mode"])
        if behavior_obj.get("mjc_friction_solimp"):
            dynamics["solimp_friction"] = [float(v) for v in
                                           behavior_obj["mjc_friction_solimp"]]
        if phys_joint.get("mjc_mimic_solver"):
            solver = phys_joint["mjc_mimic_solver"]
            dynamics["mimic_solver"] = {
                "solref": [float(v) for v in solver.get("solref", [])],
                "solimp": [float(v) for v in solver.get("solimp", [])],
            }
        if dynamics:
            joint_dynamics[str(joint["name"])] = dynamics

    # Materials: keep a compact subset of the dataset's material table.
    materials = {}
    for name, mat in (articulation.get("materials") or {}).items():
        materials[name] = {k: mat.get(k) for k in
                           ("base_color_linear", "metallic", "roughness", "obj_material_id")
                           if k in mat}

    spec.materials = materials
    spec.contact_exclusions = [list(pair) for pair in physics.get("collision_exclusions", [])]
    coords = articulation.get("coordinates") or {}
    for key in ("handedness", "up_axis", "front_axis", "units",
                "rotation_rpy_convention"):
        if key in coords:
            spec.frame[key] = coords[key]
    spec.physics_override = {"links": physics_links, "joints": joint_dynamics} or None
    child_links = {joint.child for joint in spec.joints}
    root_links = [link.name for link in spec.links if link.name not in child_links]
    anchored_hint = any(str(name).lower().startswith("fixed") for name in root_links)
    spec.source = {
        "kind": "neoworld",
        "anchored_hint": anchored_hint,
        "root_links": root_links,
        "asset_dir": str(asset_dir.resolve()),
        "urdf": str(urdf_path),
        "articulation": str(art_path),
        "physics": str(phys_path),
        "mesh_log": mesh_log,
    }
    spec.validate()
    spec.to_json(out_dir / "spec.json")
    return spec
