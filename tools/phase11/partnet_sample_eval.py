#!/usr/bin/env python3
"""Phase 11 P5: PartNet-Mobility-77 sampled evaluation (E.6 caliber).

Dataset: ``/mnt/E/pixel2sim/datasets/partnet_mobility/partnet_mobility_pilot_500``
(500 distinct PartNet-Mobility objects with URDF + OBJ meshes; CP0 download
approved 2026-12-24, mirror of SAPIEN PartNet-Mobility).

For each sampled object (>=10, deterministic stratified hinge/slider sample):

1. convert the PartNet ``mobility.urdf`` kinematic tree + OBJ meshes into a
   temporary MJCF with one object id prefix (``object_id__link`` bodies, hinge
   / slide joints with limits, visual mesh geoms);
2. evaluate with the frozen Phase 8 E.6 implementation
   (``p2s.metrics.ppen_paper.evaluate_scene``):
   * manifold3d double precision, ``d = 2V/(A*D) > 0.005``;
   * rest state (P-Pen% and penetrating link pairs);
   * E.6 state sets (129 samples per joint, lower/middle/upper combinations,
     five synchronized protocol states) with a state cap for wall-clock;
3. record per-object closure/measurability proxies, penetration counts,
   joint sweep outcomes and state-set coverage.

Outputs ``/mnt/E/pixel2sim/runs_p11/p5/partnet_sample_eval.json``.

    python3 tools/phase11/partnet_sample_eval.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_DATA = Path("/mnt/E/pixel2sim/datasets/partnet_mobility/partnet_mobility_pilot_500")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p11/p5/partnet_sample_eval.json")


def _rpy_to_quat(rpy: list[float]) -> list[float]:
    from scipy.spatial.transform import Rotation

    q = Rotation.from_euler("xyz", rpy).as_quat()  # xyzw
    return [float(q[3]), float(q[0]), float(q[1]), float(q[2])]


def _floats(text: str | None, default: list[float]) -> list[float]:
    if not text:
        return list(default)
    vals = [float(v) for v in text.split()]
    return vals if len(vals) == len(default) else list(default)


def urdf_to_mjcf(object_dir: Path, out_xml: Path) -> dict[str, Any]:
    """Convert PartNet URDF (links/joints/meshes) to MJCF for SceneLinks."""
    object_dir = Path(object_dir)
    urdf_path = object_dir / "mobility.urdf"
    root = ET.parse(urdf_path).getroot()
    object_id = object_dir.name
    links: dict[str, dict[str, Any]] = {}
    link_order: list[str] = []
    for link in root.findall("link"):
        name = link.get("name") or f"link_{len(links)}"
        link_order.append(name)
        visuals = []
        for tag in ("visual", "collision"):
            for node in link.findall(tag):
                origin = node.find("origin")
                xyz = _floats(origin.get("xyz") if origin is not None else None,
                              [0.0, 0.0, 0.0])
                rpy = _floats(origin.get("rpy") if origin is not None else None,
                              [0.0, 0.0, 0.0])
                mesh = node.find("./geometry/mesh")
                if mesh is None or not mesh.get("filename"):
                    continue
                filename = str(mesh.get("filename"))
                visuals.append({"xyz": xyz, "rpy": rpy, "file": filename,
                                "origin_tag": tag})
        # de-duplicate by mesh file + origin, keep visual first
        seen = set()
        uniq = []
        for v in visuals:
            key = (v["file"], tuple(round(x, 6) for x in v["xyz"]),
                   tuple(round(x, 6) for x in v["rpy"]))
            if key in seen:
                continue
            seen.add(key)
            uniq.append(v)
        links[name] = {"name": name, "visuals": uniq, "children": [],
                       "joint": None}
    joints = []
    child_links = set()
    for joint in root.findall("joint"):
        name = joint.get("name") or f"joint_{len(joints)}"
        jtype = joint.get("type") or "fixed"
        parent = joint.find("parent").get("link") if joint.find("parent") is not None else None
        child = joint.find("child").get("link") if joint.find("child") is not None else None
        if parent not in links or child not in links:
            continue
        origin = joint.find("origin")
        xyz = _floats(origin.get("xyz") if origin is not None else None, [0.0, 0.0, 0.0])
        rpy = _floats(origin.get("rpy") if origin is not None else None, [0.0, 0.0, 0.0])
        axis_node = joint.find("axis")
        axis = _floats(axis_node.get("xyz") if axis_node is not None else None,
                       [1.0, 0.0, 0.0])
        limit = joint.find("limit")
        lower = float(limit.get("lower")) if limit is not None and limit.get("lower") else None
        upper = float(limit.get("upper")) if limit is not None and limit.get("upper") else None
        if jtype in ("revolute", "continuous"):
            if lower is None or upper is None:
                lower, upper = (-np.pi, np.pi) if jtype == "continuous" else (lower or -np.pi, upper or np.pi)
            mtype = "hinge"
        elif jtype == "prismatic":
            if lower is None or upper is None:
                lower, upper = -0.5, 0.5
            mtype = "slide"
        else:
            mtype = "fixed"
        joints.append({"name": name, "type": mtype, "parent": parent,
                       "child": child, "xyz": xyz, "rpy": rpy,
                       "axis": axis, "lower": lower, "upper": upper})
        links[child]["joint"] = joints[-1]
        links[parent]["children"].append(child)
        child_links.add(child)
    # root link(s): not a child of any joint (prefer "base")
    roots = [n for n in link_order if n not in child_links]
    if not roots:
        roots = [link_order[0]]
    mesh_files: dict[str, str] = {}
    out = ET.Element("mujoco", {"model": f"partnet_{object_id}"})
    ET.SubElement(out, "compiler", {
        "angle": "radian", "meshdir": str(object_dir.resolve()),
        "strippath": "false", "autolimits": "true"})
    asset = ET.SubElement(out, "asset")
    worldbody = ET.SubElement(out, "worldbody")
    skipped_meshes = []

    def mesh_name(filename: str) -> str | None:
        full = object_dir / filename
        if not full.exists():
            skipped_meshes.append(filename)
            return None
        if filename not in mesh_files:
            mname = f"m_{len(mesh_files)}"
            mesh_files[filename] = mname
            ET.SubElement(asset, "mesh", {"name": mname, "file": filename,
                                           "inertia": "shell"})
        return mesh_files[filename]

    vis_count = 0
    joint_count = 0

    def add_body(parent_xml: ET.Element, link_name: str, *, is_root: bool) -> None:
        nonlocal vis_count, joint_count
        info = links[link_name]
        joint = info["joint"]
        attrs = {"name": f"{object_id}__{link_name}"}
        if joint is not None and not is_root:
            attrs["pos"] = " ".join(f"{v:.9g}" for v in joint["xyz"])
            quat = _rpy_to_quat(joint["rpy"])
            if joint["rpy"] != [0.0, 0.0, 0.0]:
                attrs["quat"] = " ".join(f"{v:.9g}" for v in quat)
        elif is_root:
            attrs["pos"] = "0 0 0"
        if not is_root and joint is None:
            attrs["pos"] = "0 0 0"
        body = ET.SubElement(parent_xml, "body", attrs)
        # explicit inertial: PartNet visual meshes can be open/thin shells
        ET.SubElement(body, "inertial", {"pos": "0 0 0", "mass": "1",
                                         "diaginertia": "1 1 1"})
        if is_root:
            # freejoint keeps the root link as its own body/anchor (not merged
            # into MJCF world) so all link pairs belong to this object id
            ET.SubElement(body, "freejoint", {"name": f"{object_id}__root_free"})
        if not is_root and joint is not None and joint["type"] in ("hinge", "slide"):
            axis = np.asarray(joint["axis"], dtype=float)
            norm = float(np.linalg.norm(axis))
            if norm < 1e-9:
                axis = np.array([1.0, 0.0, 0.0])
            else:
                axis = axis / norm
            ET.SubElement(body, "joint", {
                "name": f"{object_id}__{joint['name']}",
                "type": joint["type"],
                "axis": " ".join(f"{v:.9g}" for v in axis),
                "pos": "0 0 0",
                "range": f"{joint['lower']:.9g} {joint['upper']:.9g}",
                "limited": "true"})
            joint_count += 1
        for visual in info["visuals"]:
            mname = mesh_name(visual["file"])
            if mname is None:
                continue
            gattrs = {"name": f"{object_id}__{link_name}__g{vis_count}",
                      "type": "mesh", "mesh": mname, "group": "2",
                      "contype": "0", "conaffinity": "0",
                      "pos": " ".join(f"{v:.9g}" for v in visual["xyz"])}
            if visual["rpy"] != [0.0, 0.0, 0.0]:
                quat = _rpy_to_quat(visual["rpy"])
                gattrs["quat"] = " ".join(f"{v:.9g}" for v in quat)
            ET.SubElement(body, "geom", gattrs)
            vis_count += 1
        for child in info["children"]:
            add_body(body, child, is_root=False)

    for root_name in roots:
        add_body(worldbody, root_name, is_root=True)
    out_xml.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(out).write(out_xml, encoding="utf-8", xml_declaration=False)
    return {"links": len(links), "joints_total": len(joints),
            "motion_joints": joint_count, "geoms": vis_count,
            "skipped_meshes": sorted(set(skipped_meshes)),
            "n_roots": len(roots)}


def select_sample(manifest_path: Path, data_root: Path, n: int = 12
                  ) -> list[dict[str, Any]]:
    rows = [json.loads(line) for line in
            manifest_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    seen_objects: set[str] = set()
    chosen: list[dict[str, Any]] = []
    # deterministic stratified: alternate hinge/slider, prefer category diversity
    by_motion = {"hinge": [], "slider": []}
    for row in sorted(rows, key=lambda r: (str(r.get("object_id")),
                                          int(r.get("part_id") or 0))):
        oid = str(row.get("object_id"))
        if oid in seen_objects:
            continue
        if not (data_root / "objects" / oid / "mobility.urdf").exists():
            continue
        motion = str(row.get("motion_type") or "hinge")
        if motion not in by_motion:
            motion = "hinge"
        if any(c["object_id"] == oid for c in by_motion[motion]):
            continue
        by_motion[motion].append({"object_id": oid,
                                  "category": row.get("category"),
                                  "motion_type": motion,
                                  "semantic_name": row.get("semantic_name"),
                                  "part_id": row.get("part_id")})
        seen_objects.add(oid)
    # category-diverse round robin
    used_cat: set[str] = set()
    for motion in ("hinge", "slider"):
        pool = by_motion[motion]
        # first pass unique categories, then rest
        unique = [r for r in pool if str(r.get("category")) not in used_cat]
        rest = [r for r in pool if str(r.get("category")) in used_cat]
        for r in unique + rest:
            if len(chosen) >= n:
                break
            cat = str(r.get("category"))
            if r in chosen:
                continue
            chosen.append(r)
            used_cat.add(cat)
        if len(chosen) >= n:
            break
    # ensure alternating motion types roughly balanced
    if len(chosen) < n:
        for motion in ("hinge", "slider"):
            for r in by_motion[motion]:
                if len(chosen) >= n:
                    break
                if r not in chosen:
                    chosen.append(r)
    # reorder alternating hinge/slider for readability
    hinge = [r for r in chosen if r["motion_type"] == "hinge"]
    slider = [r for r in chosen if r["motion_type"] == "slider"]
    ordered = []
    while len(hinge) or len(slider):
        if hinge:
            ordered.append(hinge.pop(0))
        if slider:
            ordered.append(slider.pop(0))
    return ordered[:n]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=str(DEFAULT_DATA))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--n-objects", type=int, default=12)
    parser.add_argument("--max-pairs-states", type=int, default=420,
                        help="cap on E.6 state evaluations per object")
    parser.add_argument("--rest-only", action="store_true")
    args = parser.parse_args(argv)
    from p2s.metrics.ppen_paper import evaluate_scene

    data_root = Path(args.data_root)
    out_path = Path(args.out)
    # deterministic candidate pool: alternating hinge/slider, category diverse
    manifest_rows = [json.loads(line) for line in
                     (data_root / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
                     if line.strip()]
    seen_oid: set[str] = set()
    by_motion = {"hinge": [], "slider": []}
    for row in sorted(manifest_rows, key=lambda r: (str(r.get("object_id")),
                                                   int(r.get("part_id") or 0))):
        oid = str(row.get("object_id"))
        if oid in seen_oid:
            continue
        if not (data_root / "objects" / oid / "mobility.urdf").exists():
            continue
        motion = str(row.get("motion_type") or "hinge")
        if motion not in by_motion:
            motion = "hinge"
        by_motion[motion].append({"object_id": oid,
                                  "category": row.get("category"),
                                  "motion_type": motion,
                                  "semantic_name": row.get("semantic_name"),
                                  "part_id": row.get("part_id")})
        seen_oid.add(oid)
    # category-diverse ordering per motion
    ordered_pool = []
    used_cat: set[str] = set()
    for motion in ("hinge", "slider"):
        pool = by_motion[motion]
        uniq = [r for r in pool if str(r.get("category")) not in used_cat]
        rest_pool = [r for r in pool if str(r.get("category")) in used_cat]
        ordered_pool.append(uniq + rest_pool)
        used_cat.update(str(r.get("category")) for r in uniq)
    cand_lists = [ordered_pool[0], ordered_pool[1]]
    candidates = []
    idx = 0
    while len(cand_lists[0]) > idx or len(cand_lists[1]) > idx:
        for lst in cand_lists:
            if idx < len(lst):
                candidates.append(lst[idx])
        idx += 1
    work = out_path.parent / "partnet_mjcf"
    work.mkdir(parents=True, exist_ok=True)
    rows = []
    n_selected = 0
    for item in candidates:
        if n_selected >= args.n_objects:
            break
        oid = item["object_id"]
        object_dir = data_root / "objects" / oid
        xml_path = work / f"{oid}.xml"
        started = time.monotonic()
        try:
            conv = urdf_to_mjcf(object_dir, xml_path)
            # quick rest pre-check to skip objects with <2 measurable links
            pre = evaluate_scene(xml_path, state_mode="rest")
            if int(pre.get("n_links") or 0) < 2:
                continue
            n_selected += 1
            ev = (pre if args.rest_only else
                  evaluate_scene(xml_path, state_mode="all",
                                 max_pairs_states=args.max_pairs_states))
            rest = ev.get("rest") or {}
            states = ev.get("states") or {}
            row = {
                "object_id": oid,
                "category": item.get("category"),
                "motion_type": item.get("motion_type"),
                "semantic_name": item.get("semantic_name"),
                "conversion": conv,
                "n_links": ev.get("n_links"),
                "n_joints": len((ev.get("objects") or {}).get(oid, {}).get("n_joints") or [])
                if isinstance((ev.get("objects") or {}).get(oid, {}).get("n_joints"), list)
                else (ev.get("objects") or {}).get(oid, {}).get("n_joints"),
                "diagonal_m": (ev.get("objects") or {}).get(oid, {}).get("diagonal_m"),
                "rest_ppen_percent": ev.get("ppen_percent"),
                "rest_penetrating_pairs": rest.get("penetrating_link_pairs"),
                "rest_checked_pairs": rest.get("total_link_pairs"),
                "rest_max_d": max((float(d.get("d") or 0.0)
                                   for d in rest.get("details") or []), default=0.0),
                "rest_penetrating_objects": ev.get("penetrating_objects_rest"),
                "penetrating_objects_any": ev.get("penetrating_objects_any"),
                "penetrating_pair_count_any": ev.get("penetrating_pair_count_any"),
                "states": states,
                "unmeasured_components": ev.get("unmeasured_components"),
                "d_threshold": ev.get("d_threshold"),
                "wall_seconds": round(time.monotonic() - started, 2),
                "error": None,
            }
        except Exception as exc:
            row = {"object_id": oid, "category": item.get("category"),
                   "motion_type": item.get("motion_type"),
                   "error": f"{type(exc).__name__}: {exc}",
                   "wall_seconds": round(time.monotonic() - started, 2)}
        rows.append(row)
        print(f"[partnet] {oid} {item.get('category')}/{item.get('motion_type')}: "
              f"rest_ppen={row.get('rest_ppen_percent')} "
              f"any_pen={len(row.get('penetrating_objects_any') or [])} "
              f"err={row.get('error')} wall={row.get('wall_seconds')}s", flush=True)
    ok = [r for r in rows if not r.get("error")]
    rest_ppen_vals = [r["rest_ppen_percent"] for r in ok
                      if r.get("rest_ppen_percent") is not None]
    results_dir = out_path.parent
    payload = {
        "stage": "phase11_p5_partnet_sample_eval",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "dataset_root": str(data_root),
        "dataset": "PartNet-Mobility pilot 500 (mirror of SAPIEN PartNet-Mobility)",
        "metric": "E.6 caliber: manifold3d double precision d=2V/(AD)>0.005; rest + state sets",
        "n_objects_sampled": len(rows),
        "n_objects_ok": len(ok),
        "objects_sampled": len(rows),
        "objects_ok": len(ok),
        "rest_ppen_percent_mean": (sum(rest_ppen_vals) / len(rest_ppen_vals))
        if rest_ppen_vals else None,
        "objects_with_rest_penetration": sum(
            1 for r in ok if (r.get("rest_penetrating_pairs") or 0) > 0),
        "objects_with_any_state_penetration": sum(
            1 for r in ok if r.get("penetrating_objects_any")),
        "rest_only_mode": bool(args.rest_only),
        "max_pairs_states": args.max_pairs_states,
        "rows": rows,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    print(f"[partnet] WROTE {out_path} ({len(ok)}/{len(rows)} ok)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
