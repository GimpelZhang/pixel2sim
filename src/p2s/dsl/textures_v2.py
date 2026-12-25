"""Phase 13 P2: high-frequency procedural textures driven by the prior library.

Builds on the Phase 12 ``p2s.dsl.textures`` generator with a higher-frequency
builtin pattern (MuJoCo ``checker`` grid selected from the prior library's
high-frequency band, contrast from the prior and fitted per-geom base colour).

Texture discipline v2 (hard):
  * MuJoCo builtin procedural textures only — no image file assets;
  * the only generation inputs are the category label, the fitted colour
    parameters and a deterministic seed (plus prior-derived scalar parameters):
    ``generation_inputs`` is explicitly restricted to that whitelist;
  * every record carries ``param_hash`` (canonical sha256 of ``params``) and
    ``prior_id`` (the fitted prior entry's ``param_hash`` or
    ``procedural_builtin``); the delivered arm records its
    ``texture_prior_provenance`` in ``appearance_params.json``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping
import xml.etree.ElementTree as ET

WOOD_WORDS = ("counter", "island", "cabinet", "shelf", "table", "desk", "drawer")
APPLIANCE_WORDS = ("refrigerator", "oven", "microwave", "dishwasher", "range",
                   "fridge", "stove", "cooktop", "hood", "sink")
FLOOR_WORDS = ("floor",)
WALL_WORDS = ("wall",)


def _seed_u32(name: str) -> int:
    return int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:4],
                          "big")


def _param_hash(params: Mapping[str, Any]) -> str:
    blob = json.dumps(dict(params), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _lin_to_srgb(v: float) -> float:
    v = max(0.0, min(1.0, float(v)))
    return 12.92 * v if v <= 0.0031308 else 1.055 * (v ** (1.0 / 2.4)) - 0.055


def _clamp01(values: list[float]) -> list[float]:
    return [max(0.0, min(1.0, float(v))) for v in values]


def _category_for_geom(geom_name: str, object_map: Mapping[str, str]) -> str:
    """Plan category of the geom's object (prefix before ``__``)."""
    oid = str(geom_name).split("__", 1)[0]
    return str(object_map.get(oid) or "")


def _prior_category(category: str, kind: str) -> str:
    text = str(category or "").lower()
    if any(w in text for w in ("fabric", "sofa", "cushion", "curtain")):
        return "fabric"
    if any(w in text for w in ("floor", "wall", "tile", "stone", "rock", "counter")):
        return "stone"
    if any(w in text for w in WOOD_WORDS) or kind == "structure":
        return "wood"
    return "wood"


def v2_texture_spec(geom_name: str, rgba: list[float] | tuple[float, ...],
                    category: str, prior_entry: Mapping[str, Any] | None,
                    *, kind: str = "object", strength: float = 1.0,
                    highfreq: bool = True) -> dict[str, Any]:
    """Deterministic high-frequency builtin texture spec for one geom."""
    rgb = [_lin_to_srgb(v) for v in list(rgba)[:3]]
    fit = (prior_entry or {}).get("fit_params") or {}
    contrast = float(fit.get("contrast") or 0.10)
    hf_ratio = float(fit.get("hf_ratio") or 0.25)
    s = max(0.0, min(1.0, float(strength)))
    # contrast delta as a fraction of base colour, scaled by prior contrast
    delta = max(0.03, min(0.22, 0.45 * contrast)) * s
    seed = _seed_u32(f"{geom_name}:{category}")
    jitter = ((seed % 1000) / 1000.0 - 0.5) * 0.03
    text = str(category or "").lower()
    if not highfreq:
        grid = [2, 2]
    elif any(w in text for w in ("floor", "tile", "wall")) or kind == "structure":
        grid = [16, 16] if hf_ratio >= 0.45 else [8, 8]
    elif any(w in text for w in WOOD_WORDS):
        grid = [8, 8] if hf_ratio >= 0.30 else [4, 4]
    else:
        grid = [6, 6] if hf_ratio >= 0.35 else [4, 4]
    if any(w in text for w in APPLIANCE_WORDS) and kind == "object":
        low = [max(0.0, v * (1.0 - delta * 0.5)) for v in rgb]
        high = [min(1.0, v * (1.0 + delta + jitter)) for v in rgb]
    else:
        low = [max(0.0, v * (1.0 - delta - jitter)) for v in rgb]
        high = [min(1.0, v * (1.0 + delta + jitter)) for v in rgb]
    params = {
        "builtin": "checker",
        "rgb1": _clamp01(high),
        "rgb2": _clamp01(low),
        "width": 64,
        "height": 64,
        "gridsize": grid,
    }
    return {
        "geom": geom_name,
        "category": category,
        "prior_category": _prior_category(category, kind),
        "family": "highfreq_checker",
        "builtin": "checker",
        "params": params,
        "texrepeat": "4 4" if highfreq else "2 2",
        "texuniform": "true",
        "strength": s,
        "seed": seed,
        "provenance": "procedural_from_params",
        "source": "procedural_from_params",
        "image_file": False,
    }


def _format_vec(values: list[float]) -> str:
    return " ".join(f"{float(v):.6f}" for v in values)


def apply_textures_v2(scene_xml: str | Path,
                      appearance_params_path: str | Path | None = None,
                      *, prior_library: Mapping[str, Any] | None = None,
                      highfreq: bool = True, strength: float = 1.0,
                      use_prior_color: bool = False) -> dict[str, Any]:
    """Attach prior-driven high-frequency builtin textures to fitted materials.

    ``use_prior_color=True`` replaces the fitted per-geom colour endpoint
    with the category prior's mean colour (the ``prior_only`` attribution
    arm); otherwise the fitted colour is kept and the prior supplies the
    contrast / high-frequency grid parameters.
    """
    from p2s.appearance.texture_prior import (prior_for_category,
                                              select_prototype)

    scene_xml = Path(scene_xml)
    params_path = (Path(appearance_params_path)
                   if appearance_params_path is not None
                   else scene_xml.parent.parent / "appearance_params.json")
    try:
        params = json.loads(params_path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        params = {}
    plan_path = scene_xml.parent / "plan.json"
    object_map: dict[str, str] = {}
    if plan_path.exists():
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8")) or {}
            object_map = {str(e.get("object_id")): str(e.get("category") or "")
                          for e in plan.get("objects") or []}
        except ValueError:
            object_map = {}
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    existing = {t.get("name"): t for t in asset.findall("texture")}
    records: list[dict[str, Any]] = []
    used_priors: set[str] = set()
    applied = 0
    for mat in asset.findall("material"):
        name = mat.get("name") or ""
        if not name.startswith("p9mat_"):
            continue
        geom_name = name[len("p9mat_"):]
        entry = (params.get("materials") or {}).get(geom_name) or {}
        rgba = entry.get("rgba")
        if rgba is None:
            raw = mat.get("rgba")
            if raw:
                rgba = [float(v) for v in raw.split()[:3]]
        if rgba is None:
            continue
        category = _category_for_geom(geom_name, object_map) or geom_name
        kind = "structure" if str(geom_name).startswith("room__") else "object"
        prior_cat = _prior_category(category, kind)
        prior_entry = None
        if prior_library:
            prior_entry = (prior_library.get("categories") or {}).get(prior_cat)
            if prior_entry is None:
                prior_entry = prior_for_category(category, prior_library)
            if prior_entry is not None:
                prior_entry = dict(prior_entry)
                prior_entry.setdefault("_category", prior_cat)
        color_rgb = [float(v) for v in rgba[:3]]
        if use_prior_color and prior_entry:
            color_rgb = [float(v) for v in
                         (prior_entry.get("fit_params") or {}).get("mean_rgb")
                         or color_rgb]
        if prior_entry is not None and prior_entry.get("prototypes"):
            # Phase 14 v2 exemplar-subclass prior: select the prototype by the
            # whitelisted fitted colour parameter (nearest mean_rgb).
            picked = select_prototype(prior_entry["prototypes"], color_rgb)
            if picked is not None:
                picked["_category"] = prior_cat
                prior_entry = picked
        spec = v2_texture_spec(geom_name, color_rgb, category, prior_entry,
                               kind=kind, strength=strength,
                               highfreq=highfreq)
        tex_name = f"p13tex_{geom_name}"
        attrs = {
            "name": tex_name, "type": "2d", "builtin": spec["builtin"],
            "rgb1": _format_vec(spec["params"]["rgb1"]),
            "rgb2": _format_vec(spec["params"]["rgb2"]),
            "width": str(spec["params"]["width"]),
            "height": str(spec["params"]["height"]),
            "gridsize": " ".join(str(int(g)) for g in spec["params"]["gridsize"]),
        }
        node = existing.get(tex_name)
        if node is None:
            node = ET.SubElement(asset, "texture", attrs)
            existing[tex_name] = node
        else:
            node.attrib.update(attrs)
        mat.set("rgba", "1.000000 1.000000 1.000000 1")
        mat.set("texture", tex_name)
        mat.set("texrepeat", spec["texrepeat"])
        mat.set("texuniform", spec["texuniform"])
        prior_id = ("procedural_builtin" if not prior_entry
                    else f"{prior_entry.get('_category', 'prior')}:"
                         f"{str(prior_entry.get('param_hash') or 'prior')[:16]}")
        if prior_entry and prior_entry.get("param_hash"):
            used_priors.add(prior_id)
        records.append({
            "name": tex_name,
            "geom": geom_name,
            "path": None,
            "provenance": "procedural_from_params",
            "source": "procedural_from_params",
            "family": spec["family"],
            "builtin": spec["builtin"],
            "params": spec["params"],
            "texrepeat": spec["texrepeat"],
            "texuniform": spec["texuniform"],
            "image_file": False,
            "seed": spec["seed"],
            "strength": spec["strength"],
            "category": category,
            "category_source": spec["prior_category"],
            "prior_id": prior_id,
            "param_hash": _param_hash(spec["params"]),
            "generation_inputs": {
                "category": category,
                "fit_params": {
                    "color_params": spec["params"]["rgb1"],
                    "contrast": float((prior_entry or {}).get("fit_params", {}).get("contrast") or 0.0),
                    "grid": spec["params"]["gridsize"],
                },
                "seed": spec["seed"],
            },
            "target_observation_used": False,
        })
        applied += 1
    # drop textures from the previous (P12) generator so only v2 records stay
    for old in list(asset.findall("texture")):
        tname = old.get("name") or ""
        if tname.startswith("p12tex_") and tname not in existing:
            asset.remove(old)
    # ensure no stale p12 texture nodes remain (only p13tex_ records are declared)
    declared_names = {r["name"] for r in records}
    for old in list(asset.findall("texture")):
        tname = old.get("name") or ""
        if tname.startswith("p12tex_") and tname not in declared_names:
            asset.remove(old)
    # remove unused p12 materials' texture references handled by material loop
    tree.write(scene_xml, encoding="utf-8", xml_declaration=False)
    params["procedural_textures"] = records
    params["procedural_texture_source"] = "procedural_from_params"
    params["procedural_texture_generator"] = "phase13_textures_v2"
    params["observation_pixels_baked"] = False
    params["texture_prior_provenance"] = {
        "schema_version": "phase13_texture_prior_v1",
        "library_id": str((prior_library or {}).get("library_sha256") or "")[:16],
        "prior_ids_used": sorted(used_priors),
        "prior_categories_used": sorted({
            str(r.get("category_source")) for r in records}),
        "use_prior_color": bool(use_prior_color),
        "highfreq": bool(highfreq),
        "delivery_arm_usage_proof": {
            "n_textures": len(records),
            "generator": "p2s.dsl.textures_v2",
            "all_records_have_prior_id": all(r.get("prior_id") for r in records),
        },
    }
    try:
        params_path.write_text(json.dumps(params, indent=2, ensure_ascii=False,
                                          default=float) + "\n", encoding="utf-8")
    except OSError:
        pass
    return {"scene_xml": str(scene_xml), "n_textures": applied,
            "textures": records,
            "prior_ids_used": sorted(used_priors)}
