"""Hybrid asset acceleration (Phase 4 P9, roadmap task).

The planner marks every entity with ``asset_source``:

  * ``dataset`` - a common background entity whose category exists in
    NeoWorld-10K: retrieve a matching dataset asset, import it with
    ``import-neoworld``, scale it uniformly to the measured box and place it,
    with **zero model calls**;
  * ``rebuild`` - critical / long-tail entities (countertops, sinks, faucets,
    free objects, unmatched categories) run the full authored pipeline.

Counters, sinks and faucets are always ``rebuild`` because NeoWorld-10K has no
such kitchen categories.  Unmatched categories are ``rebuild`` and stay in the
denominator (all planned entities).
"""

from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping

from p2s.quality import quality_section

DATASET_ROOT = Path("/mnt/E/pixel2sim/datasets/NeoWorld-10K")
RETRIEVAL_ROOT = Path("/mnt/E/pixel2sim/retrieval")

DEFAULT_RULES = {
    "enabled": True,
    "category_keywords": {
        "cabinet": ["fur_sliding_door_cabinet", "fur_filing_cabinet"],
        "drawer": ["fur_drawer_storage_unit"],
        "organizer": ["fur_storage_ottoman"],
        "storage": ["fur_sliding_door_cabinet"],
        "refrigerator": ["kit_drawer_refrigerator"],
        "oven": ["kit_microwave_oven"],
        "microwave": ["kit_microwave_oven"],
        "dishwasher": ["kit_dishwasher"],
        "toaster": ["kit_popup_toaster"],
        "rack": ["kit_folding_dish_rack"],
        "hamper": ["hh_folding_laundry_hamper"],
    },
    "always_rebuild_keywords": [
        "counter", "sink", "faucet", "stovetop", "cooktop", "free",
    ],
    "always_rebuild_ids": ["counter_box", "counter_cylinder"],
}

# Phase 6 P1: the size limits below are a fallback only; the single source of
# truth for fixture extents/heights is configs/fixture_priors.yaml.  The old
# duplicate SIZE_CAPS table was removed to stop the two tables drifting.


def _prior_caps(category: str | None) -> list[float]:
    from p2s.measurement.fixture_priors import category_prior, load_fixture_priors

    prior = category_prior(category, load_fixture_priors())
    axes = prior.get("axes_m")
    if axes and len(axes) == 3:
        return [max(0.02, float(axes[i][1])) for i in range(3)]
    extent = prior.get("extent_m") or [0.02, 2.5]
    height = prior.get("height_m") or extent
    depth = prior.get("extent_m") or extent
    cap = [float(extent[1]), float(depth[1]), float(height[1])]
    thickness = prior.get("thickness_m")
    if thickness:
        cap[2] = min(cap[2], float(thickness[1]))
    return [max(0.02, v) for v in cap]


def cap_measured_box(category: str | None, size: list[float],
                     center: list[float]
                     ) -> tuple[list[float], list[float]]:
    """Clamp a measured box to the fixture-prior category caps.

    A box over its prior bound is clipped to the prior maximum (untrusted
    measurements are replaced by the prior-box size); placement keeps the
    measured bottom face on the floor/counter.
    """
    cap = _prior_caps(category)
    capped = [max(0.05, min(float(size[i]), cap[i])) for i in range(3)]
    bottom = float(center[2]) - 0.5 * float(size[2])
    bottom = max(-0.02, bottom)
    z_center = bottom + 0.5 * capped[2]
    return capped, [float(center[0]), float(center[1]), z_center]


def _asset_available(root: Path, object_id: str) -> bool:
    base = root / "objects" / object_id
    return ((base / "object.glb").exists()
            and (base / "parts").is_dir()
            and any((base / "parts").glob("*"))
            and (base / "collisions").is_dir()
            and any((base / "collisions").glob("*")))


def manifest_categories(dataset_root: str | Path = DATASET_ROOT) -> dict[str, list[str]]:
    """category -> sorted locally available object ids from the manifest."""
    root = Path(dataset_root)
    out: dict[str, list[str]] = {}
    manifest = root / "manifest.jsonl"
    if not manifest.exists():
        return out
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        category = entry.get("category")
        object_id = entry.get("object_id")
        if not (category and object_id):
            continue
        if not _asset_available(root, str(object_id)):
            continue
        out.setdefault(str(category), []).append(str(object_id))
    for category in out:
        out[category] = sorted(set(out[category]))
    return out


def hybrid_rules(config_path: str | Path | None = None) -> dict[str, Any]:
    rules = json.loads(json.dumps(DEFAULT_RULES))
    section = quality_section("hybrid", config_path)
    if section:
        rules.update(section)
    return rules


def classify_entry(entry: Mapping[str, Any],
                   categories: Mapping[str, list[str]],
                   rules: Mapping[str, Any] | None = None
                   ) -> dict[str, Any]:
    """Decide rebuild vs dataset for one plan entry."""
    rules = dict(rules or DEFAULT_RULES)
    object_id = str(entry.get("object_id") or "")
    category = str(entry.get("category") or "")
    category_text = category.lower()
    if entry.get("free") or object_id.startswith(("p3_free", "counter_box",
                                                  "counter_cylinder")):
        return {"asset_source": "rebuild", "reason": "free_object"}
    if object_id in set(rules.get("always_rebuild_ids") or []):
        return {"asset_source": "rebuild", "reason": "always_rebuild_id"}
    # Critical keywords are judged on the category, not the object id: a
    # "cabinet door" next to a sink is still a cabinet, while the sink itself,
    # countertop and faucet stay on the full authored pipeline.
    for keyword in rules.get("always_rebuild_keywords") or []:
        if keyword.lower() in category_text:
            return {"asset_source": "rebuild", "reason": f"always_rebuild:{keyword}"}
    for keyword, dataset_categories in (rules.get("category_keywords") or {}).items():
        if keyword.lower() not in category_text:
            continue
        for dataset_category in dataset_categories:
            ids = categories.get(dataset_category) or []
            if ids:
                return {"asset_source": "dataset",
                        "dataset_category": dataset_category,
                        "dataset_object_id": ids[0],
                        "reason": f"keyword:{keyword}"}
    return {"asset_source": "rebuild", "reason": "no_dataset_category"}


def assign_asset_sources(plan: dict[str, Any],
                         categories: Mapping[str, list[str]] | None = None,
                         *, config_path: str | Path | None = None,
                         dataset_root: str | Path = DATASET_ROOT
                         ) -> dict[str, Any]:
    """Annotate every plan entry with ``asset_source`` and provenance."""
    rules = hybrid_rules(config_path)
    if not rules.get("enabled", True):
        for entry in plan.get("objects") or []:
            entry.setdefault("asset_source", "rebuild")
            entry.setdefault("asset_source_reason", "hybrid_disabled")
        return plan
    categories = categories if categories is not None else manifest_categories(dataset_root)
    entries = plan.get("objects") or []
    for entry in entries:
        decision = classify_entry(entry, categories, rules)
        entry["asset_source"] = decision["asset_source"]
        entry["asset_source_reason"] = decision["reason"]
        for key in ("dataset_category", "dataset_object_id"):
            if key in decision:
                entry[key] = decision[key]
    dataset_count = sum(1 for entry in entries
                        if entry.get("asset_source") == "dataset")
    plan["asset_source_summary"] = {
        "total": len(entries),
        "dataset": dataset_count,
        "rebuild": len(entries) - dataset_count,
        "dataset_fraction": (dataset_count / len(entries)) if entries else 0.0,
    }
    return plan


def _xml_aabb(model_path: Path, meshdir: Path | None = None) -> tuple[list[float], list[float]]:
    import mujoco
    import numpy as np

    model = mujoco.MjModel.from_xml_path(str(model_path))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    lo = np.full(3, float("inf"))
    hi = np.full(3, float("-inf"))
    for geom_id in range(model.ngeom):
        aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
        center = aabb[:3]
        half = aabb[3:]
        low = center - half
        high = center + half
        corners = np.asarray([[x, y, z] for x in (low[0], high[0])
                              for y in (low[1], high[1])
                              for z in (low[2], high[2])])
        rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
        world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id])
        lo = np.minimum(lo, world.min(axis=0))
        hi = np.maximum(hi, world.max(axis=0))
    if not np.all(np.isfinite(lo)):
        raise ValueError(f"no geoms in {model_path}")
    return lo.tolist(), hi.tolist()


def scale_object_xml(xml_in: str | Path, xml_out: str | Path,
                     factor: float) -> None:
    """Scale an exported object uniformly (meshes, body poses, primitives)."""
    factor = float(factor)
    tree = ET.parse(str(xml_in))
    root = tree.getroot()
    for mesh in root.iter("mesh"):
        existing = mesh.get("scale")
        if existing:
            values = [float(v) * factor for v in existing.split()]
        else:
            values = [factor, factor, factor]
        mesh.set("scale", " ".join(f"{v:.9g}" for v in values))
    for body in root.iter("body"):
        if body.get("pos"):
            values = [float(v) * factor for v in body.get("pos").split()]
            body.set("pos", " ".join(f"{v:.9g}" for v in values))
    for geom in root.iter("geom"):
        if geom.get("pos"):
            values = [float(v) * factor for v in geom.get("pos").split()]
            geom.set("pos", " ".join(f"{v:.9g}" for v in values))
        size = geom.get("size")
        kind = geom.get("type") or "sphere"
        if size:
            values = [float(v) for v in size.split()]
            if kind == "box":
                values = [v * factor for v in values]
            elif kind == "cylinder":
                values = [values[0] * factor, values[1] * factor] + values[2:]
            elif kind == "sphere":
                values = [values[0] * factor] + values[1:]
            geom.set("size", " ".join(f"{v:.9g}" for v in values))
    for joint in root.iter("joint"):
        if joint.get("range") and (joint.get("type") or "hinge") == "slide":
            values = [float(v) * factor for v in joint.get("range").split()]
            joint.set("range", " ".join(f"{v:.9g}" for v in values))
    tree.write(str(xml_out), encoding="utf-8", xml_declaration=False)


def _replace_colliders_with_box(xml_path: Path, box_center: list[float],
                                box_size: list[float]) -> None:
    """Replace dataset collision meshes with one box of the measured extents.

    Dataset hulls follow the asset's own proportions, which can protrude outside
    the measured box when uniform scaling is used.  A single box collider keeps
    background contact consistent with the measured placement box.
    """
    tree = ET.parse(str(xml_path))
    root = tree.getroot()
    worldbody = root.find("worldbody")
    if worldbody is None:
        return
    bodies = list(worldbody.iter("body"))
    if not bodies:
        return
    root_body = bodies[0]
    root_pos = [float(v) for v in (root_body.get("pos") or "0 0 0").split()]
    for body in bodies:
        for geom in list(body.findall("geom")):
            contype = geom.get("contype")
            conaffinity = geom.get("conaffinity")
            collision = not (contype == "0" and conaffinity == "0")
            if collision:
                body.remove(geom)
    half = [max(0.01, 0.5 * float(dim)) for dim in box_size]
    pos = [float(box_center[i]) - root_pos[i] for i in range(3)]
    ET.SubElement(root_body, "geom", {
        "name": "hybrid_box", "type": "box",
        "size": " ".join(f"{v:.9g}" for v in half),
        "pos": " ".join(f"{v:.9g}" for v in pos),
        "group": "3", "friction": "0.5 0.005 0.0001",
    })
    tree.write(str(xml_path), encoding="utf-8", xml_declaration=False)


def build_dataset_object(object_dir: str | Path, dataset_object_id: str, *,
                         measured_size: list[float], measured_center: list[float],
                         dataset_root: str | Path = DATASET_ROOT,
                         applied_scale: float | None = None) -> dict[str, Any]:
    """Import a NeoWorld asset, scale it to the measured box and place it."""
    from p2s.data.neoworld_import import import_asset
    from p2s.physics_export.export import export_asset

    object_dir = Path(object_dir)
    object_dir.mkdir(parents=True, exist_ok=True)
    asset_dir = Path(dataset_root) / "objects" / dataset_object_id
    if not asset_dir.is_dir():
        raise FileNotFoundError(f"dataset asset missing: {asset_dir}")
    work = object_dir / "_dataset_import"
    if work.exists():
        shutil.rmtree(work)
    spec = import_asset(asset_dir, work)
    export_asset(work)
    source_xml = work / "object.xml"
    if not source_xml.exists():
        raise FileNotFoundError(f"import produced no object.xml: {source_xml}")
    lo, hi = _xml_aabb(source_xml)
    asset_size = [hi[i] - lo[i] for i in range(3)]
    longest_asset = max(asset_size)
    longest_measured = max(float(v) for v in measured_size)
    if longest_asset <= 1e-9:
        raise ValueError("imported asset has zero size")
    factor = (longest_measured / longest_asset) if applied_scale is None \
        else float(applied_scale)
    factor = min(max(factor, 0.05), 20.0)
    shutil.copytree(work / "meshes", object_dir / "meshes", dirs_exist_ok=True)
    scale_object_xml(source_xml, object_dir / "object.xml", factor)
    lo_scaled, hi_scaled = _xml_aabb(object_dir / "object.xml")
    center_scaled = [(lo_scaled[i] + hi_scaled[i]) / 2.0 for i in range(3)]
    _replace_colliders_with_box(object_dir / "object.xml", center_scaled,
                                [float(v) for v in measured_size])
    pose_xyz = [float(measured_center[i]) - center_scaled[i] for i in range(3)]
    (object_dir / "fit.json").write_text(json.dumps({
        "pose": {"xyz": pose_xyz, "rpy": [0.0, 0.0, 0.0]},
        "source": "dataset_scaled_insert",
        "dataset_object_id": dataset_object_id,
        "scale": factor,
    }, indent=2) + "\n", encoding="utf-8")
    facts = {
        "object_id": object_dir.name,
        "source": {"kind": "dataset", "method": "neoworld_retrieval_scaled_insert",
                   "dataset_object_id": dataset_object_id},
        "confidence": {"kind": "high", "untrusted": False, "source": "dataset"},
        "bbox": {"size": [float(v) for v in measured_size],
                 "center": [float(v) for v in measured_center]},
    }
    (object_dir / "facts.json").write_text(json.dumps(facts, indent=2) + "\n",
                                           encoding="utf-8")
    info = {
        "dataset_object_id": dataset_object_id,
        "dataset_category": spec.asset_id,
        "scale": factor,
        "asset_size_m": asset_size,
        "measured_size_m": [float(v) for v in measured_size],
        "scaled_center": center_scaled,
        "pose_xyz": pose_xyz,
        "spec_links": len(spec.links),
        "model_calls": 0,
    }
    (object_dir / "asset_source.json").write_text(
        json.dumps(info, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return info
