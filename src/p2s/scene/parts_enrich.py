"""Phase 12 P3: RSI semantic part enrichment for delivered scene objects.

Adds procedural, visual-only semantic part geoms to each delivered object
(bound to the object body, so they move with it):

  * ``panel``       - inset front panel (door / drawer / appliance face);
  * ``door_gap``    - thin dark vertical seam across the front face;
  * ``chamfer``     - thin edge strip along the top front edge;
  * ``counter_edge``- thin lip along the top front edge of counters/islands.

Discipline: no observation is read; every part is a deterministic function of
the delivered object's own local AABB + its runtime category label (plan.json,
GT-free), sized through the existing ``p2s.dsl.helpers`` RSI helpers.  Parts are
closed box geoms (group=2 visual only, contype=0/conaffinity=0) kept strictly
inside the object AABB so placement metrics do not change; their sizes, poses
and surface areas are recorded in ``appearance_params.json::parts``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping
import xml.etree.ElementTree as ET

from p2s.dsl.helpers import (bevel_margin, centered_clearance,
                             centered_offset, inset_panel, scaled_dim)

COUNTER_WORDS = ("counter", "island", "table", "desk")
CABINET_WORDS = ("cabinet", "drawer", "shelf", "refrigerator", "fridge",
                 "dishwasher", "oven", "microwave", "range", "stove",
                 "cooktop", "hood", "sink", "stack")


def _kind_for_category(category: str) -> dict[str, bool]:
    text = str(category or "").lower()
    is_counter = any(w in text for w in COUNTER_WORDS)
    is_cabinet = any(w in text for w in CABINET_WORDS)
    return {
        "panel": bool(is_cabinet or is_counter),
        "door_gap": bool(is_cabinet),
        "chamfer": True,
        "counter_edge": bool(is_counter),
    }


def _material_rgba(asset: ET.Element, material_name: str | None) -> list[float]:
    if material_name:
        for mat in asset.findall("material"):
            if mat.get("name") == material_name:
                raw = mat.get("rgba")
                if raw:
                    try:
                        vals = [float(v) for v in raw.split()[:3]]
                        if len(vals) == 3:
                            return vals
                    except ValueError:
                        pass
    return [0.5, 0.5, 0.5]


def _scaled(rgb: list[float], factor: float) -> list[float]:
    return [max(0.0, min(1.0, float(v) * factor)) for v in rgb]


def _object_frames(xml_path: str | Path) -> dict[str, dict[str, Any]]:
    """Per-object frames from one MuJoCo parse.

    Returns ``{oid: {"local_lo", "local_hi", "world_lo", "world_hi",
    "R", "t"}}`` where ``local_*`` is the tight AABB of the object's visual
    geoms expressed in its top-body frame and ``world_*`` is the same in the
    world frame (used to guarantee parts never expand the predicted AABB).
    """
    import mujoco
    import numpy as np

    try:
        model = mujoco.MjModel.from_xml_path(str(xml_path))
    except Exception:
        return {}
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    top_body: dict[str, int] = {}
    for bid in range(1, int(model.nbody)):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, bid) or ""
        if "__" not in name:
            continue
        oid = name.split("__", 1)[0]
        if oid == "room" or oid.startswith(("room", "p8_backdrop")):
            continue
        if int(model.body_parentid[bid]) == 0 and oid not in top_body:
            top_body[oid] = bid
    frames: dict[str, dict[str, Any]] = {}
    for gid in range(int(model.ngeom)):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, gid) or ""
        if "__" not in name or int(model.geom_group[gid]) != 2:
            continue
        oid = name.split("__", 1)[0]
        if oid not in top_body:
            continue
        # only geoms belonging to the top body's subtree
        bid = int(model.geom_bodyid[gid])
        cur = bid
        ok = False
        while cur != 0:
            if cur == top_body[oid]:
                ok = True
                break
            cur = int(model.body_parentid[cur])
        if not ok:
            continue
        aabb = np.asarray(model.geom_aabb[gid], dtype=float)
        center = aabb[:3]
        half = np.abs(aabb[3:])
        corners = np.asarray([[center[0] + sx * half[0],
                               center[1] + sy * half[1],
                               center[2] + sz * half[2]]
                              for sx in (-1, 1) for sy in (-1, 1)
                              for sz in (-1, 1)], dtype=float)
        Rg = np.asarray(data.geom_xmat[gid], dtype=float).reshape(3, 3)
        pg = np.asarray(data.geom_xpos[gid], dtype=float)
        world = corners @ Rg.T + pg
        tb = int(top_body[oid])
        Rb = np.asarray(data.xmat[tb], dtype=float).reshape(3, 3)
        tb_pos = np.asarray(data.xpos[tb], dtype=float)
        local = (world - tb_pos) @ Rb
        fr = frames.setdefault(oid, {
            "local_lo": None, "local_hi": None,
            "world_lo": None, "world_hi": None,
            "R": Rb, "t": tb_pos})
        w_lo, w_hi = world.min(axis=0), world.max(axis=0)
        l_lo, l_hi = local.min(axis=0), local.max(axis=0)
        fr["world_lo"] = (w_lo if fr["world_lo"] is None
                          else np.minimum(fr["world_lo"], w_lo))
        fr["world_hi"] = (w_hi if fr["world_hi"] is None
                          else np.maximum(fr["world_hi"], w_hi))
        fr["local_lo"] = (l_lo if fr["local_lo"] is None
                          else np.minimum(fr["local_lo"], l_lo))
        fr["local_hi"] = (l_hi if fr["local_hi"] is None
                          else np.maximum(fr["local_hi"], l_hi))
    return frames


def _box_geom(name: str, half: list[float], pos: list[float],
              material: str) -> dict[str, str]:
    return {
        "name": name, "type": "box",
        "size": " ".join(f"{float(v):.6f}" for v in half),
        "pos": " ".join(f"{float(v):.6f}" for v in pos),
        "material": material, "group": "2",
        "contype": "0", "conaffinity": "0",
    }


def enrich_scene_parts(scene_xml: str | Path,
                       plan_path: str | Path | None = None,
                       appearance_params_path: str | Path | None = None
                       ) -> dict[str, Any]:
    """Add RSI semantic parts to every object body in ``scene_xml``."""
    scene_xml = Path(scene_xml)
    run_dir = scene_xml.parent.parent
    plan_path = Path(plan_path) if plan_path is not None else (
        scene_xml.parent / "plan.json")
    params_path = (Path(appearance_params_path)
                   if appearance_params_path is not None
                   else run_dir / "appearance_params.json")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        plan = {}
    plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
    try:
        params = json.loads(params_path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        params = {}
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    asset = root.find("asset")
    worldbody = root.find("worldbody")
    if asset is None or worldbody is None:
        return {"scene_xml": str(scene_xml), "objects_with_parts": 0,
                "parts": []}
    # idempotent: strip previous RSI parts/materials
    for mat in list(asset.findall("material")):
        if str(mat.get("name") or "").startswith("p12part_"):
            asset.remove(mat)
    for geom in list(worldbody.iter("geom")):
        if "__rsi_" in str(geom.get("name") or ""):
            for parent in worldbody.iter():
                if geom in list(parent):
                    parent.remove(geom)
                    break
    frames = _object_frames(scene_xml)
    records: list[dict[str, Any]] = []
    objects_with_parts = 0
    trimmed_parts = 0
    for body in root.findall("./worldbody/body"):
        bname = str(body.get("name") or "")
        if "__" not in bname:
            continue
        oid = bname.split("__", 1)[0]
        if oid == "room" or oid.startswith(("room", "p8_backdrop")):
            continue
        entry = plan_map.get(oid) or {}
        category = str(entry.get("category") or "")
        fr = frames.get(oid)
        if not fr or fr["local_lo"] is None:
            continue
        lo = __import__("numpy").asarray(fr["local_lo"], dtype=float)
        hi = __import__("numpy").asarray(fr["local_hi"], dtype=float)
        size = hi - lo
        center = (lo + hi) / 2.0
        if float(min(size)) < 0.02:
            continue
        width_axis = 0 if size[0] >= size[1] else 1
        depth_axis = 1 - width_axis
        W = float(size[width_axis])
        D = float(size[depth_axis])
        H = float(size[2])
        # base colour from the object's first visual geom material
        base_rgba = [0.5, 0.5, 0.5]
        for geom in body.findall("geom"):
            if geom.get("group") == "2":
                base_rgba = _material_rgba(asset, geom.get("material"))
                break
        kinds = _kind_for_category(category)
        # helper-derived dimensions (RSI helper integration)
        panel_w = inset_panel(W, max(0.08 * W, 0.02))
        panel_h = centered_clearance(H, 3.2, max(0.04 * H, 0.02))
        chamfer_h = max(0.012, min(0.03, bevel_margin(H, 0.02)))
        lip_w = inset_panel(W, max(0.05 * W, 0.02))
        front_pos = float(hi[depth_axis])
        top_pos = float(hi[2])
        parts_to_add: list[tuple[str, list[float], list[float], list[float]]] = []
        if kinds["panel"]:
            thickness = max(0.006, min(0.02, 0.2 * D))
            half = [0.0, 0.0, 0.0]
            half[width_axis] = max(panel_w, 0.02) / 2.0
            half[depth_axis] = thickness / 2.0
            half[2] = max(panel_h, 0.02) / 2.0
            pos = [0.0, 0.0, 0.0]
            pos[width_axis] = float(center[width_axis])
            pos[depth_axis] = front_pos - thickness / 2.0 - 0.002
            pos[2] = float(centered_offset(H, 3.2, float(lo[2])))
            parts_to_add.append(("panel", half, pos, _scaled(base_rgba, 0.88)))
        if kinds["door_gap"]:
            thickness = max(0.008, min(0.015, 0.15 * D))
            half = [0.0, 0.0, 0.0]
            half[width_axis] = 0.007
            half[depth_axis] = thickness / 2.0
            half[2] = max(0.8 * H, 0.02) / 2.0
            pos = [0.0, 0.0, 0.0]
            pos[width_axis] = float(center[width_axis])
            pos[depth_axis] = front_pos - thickness / 2.0 - 0.001
            pos[2] = float(center[2])
            parts_to_add.append(("door_gap", half, pos, [0.03, 0.03, 0.03]))
        if kinds["chamfer"]:
            thickness = max(0.012, min(0.03, 0.2 * D))
            half = [0.0, 0.0, 0.0]
            half[width_axis] = max(0.9 * W, 0.02) / 2.0
            half[depth_axis] = thickness / 2.0
            half[2] = chamfer_h / 2.0
            pos = [0.0, 0.0, 0.0]
            pos[width_axis] = float(center[width_axis])
            pos[depth_axis] = front_pos - thickness / 2.0 - 0.001
            pos[2] = top_pos - chamfer_h / 2.0 - 0.001
            parts_to_add.append(("chamfer", half, pos, _scaled(base_rgba, 1.12)))
        if kinds["counter_edge"]:
            thickness = max(0.015, min(0.04, 0.25 * D))
            half = [0.0, 0.0, 0.0]
            half[width_axis] = max(lip_w, 0.02) / 2.0
            half[depth_axis] = thickness / 2.0
            half[2] = max(0.012, min(0.025, 0.05 * H)) / 2.0
            pos = [0.0, 0.0, 0.0]
            pos[width_axis] = float(center[width_axis])
            pos[depth_axis] = front_pos - thickness / 2.0 - 0.001
            pos[2] = top_pos - half[2] - 0.001
            parts_to_add.append(("counter_edge", half, pos,
                                 _scaled(base_rgba, 1.08)))
        if not parts_to_add:
            continue
        # keep only parts whose world AABB stays inside the object's world
        # AABB (so predicted placement boxes / assignment never change)
        R_b = __import__("numpy").asarray(fr["R"], dtype=float)
        t_b = __import__("numpy").asarray(fr["t"], dtype=float)
        w_lo = __import__("numpy").asarray(fr["world_lo"], dtype=float)
        w_hi = __import__("numpy").asarray(fr["world_hi"], dtype=float)
        kept = []
        for kind, half, pos, rgba in parts_to_add:
            corners = __import__("numpy").asarray(
                [[pos[0] + sx * half[0], pos[1] + sy * half[1],
                  pos[2] + sz * half[2]]
                 for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)],
                dtype=float)
            world = corners @ R_b.T + t_b
            if (world.min(axis=0) < w_lo - 1e-5).any() or (
                    world.max(axis=0) > w_hi + 1e-5).any():
                trimmed_parts += 1
                continue
            kept.append((kind, half, pos, rgba))
        parts_to_add = kept
        if not parts_to_add:
            continue
        objects_with_parts += 1
        for kind, half, pos, rgba in parts_to_add:
            mat_name = f"p12part_{oid}_{kind}"
            existing = {m.get("name") for m in asset.findall("material")}
            if mat_name not in existing:
                ET.SubElement(asset, "material", {
                    "name": mat_name,
                    "rgba": " ".join(f"{v:.4f}" for v in rgba) + " 1",
                    "specular": "0.1", "shininess": "0.1",
                    "reflectance": "0"})
            geom_name = f"{oid}__rsi_{kind}"
            geom_node = ET.SubElement(body, "geom",
                                      _box_geom(geom_name, half, pos, mat_name))
            _ = geom_node
            hx, hy, hz = (float(v) for v in half)
            area = 8.0 * (hx * hy + hy * hz + hx * hz)
            records.append({
                "object_id": oid, "category": category, "part": kind,
                "geom": geom_name, "half_size": [hx, hy, hz],
                "pos": [float(v) for v in pos],
                "surface_area_m2": float(area),
                "source": "procedural_from_params",
                "provenance": "procedural_from_params",
            })
    tree.write(scene_xml, encoding="utf-8", xml_declaration=False)
    params["parts"] = records
    params["parts_rule"] = "phase12_rsi_semantic_parts"
    try:
        params_path.write_text(json.dumps(params, indent=2, ensure_ascii=False,
                                          default=float) + "\n",
                               encoding="utf-8")
    except OSError:
        pass
    return {"scene_xml": str(scene_xml),
            "objects_with_parts": objects_with_parts,
            "n_parts": len(records), "trimmed_parts": trimmed_parts,
            "parts": records}
