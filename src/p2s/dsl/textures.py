"""Phase 12 P3: procedural texture generation (parameter-only, no image files).

Hard discipline (Phase 12 plan §4):
  * textures are parameter-generated (patterns from deterministic functions of
    the fitted per-geom colour and geom name; no observation image is read);
  * no image-file assets (MuJoCo builtin procedural textures only);
  * every texture's parameters + provenance are recorded in
    ``appearance_params.json`` under ``procedural_textures``.

The fitted appearance pipeline (Phase 9-11) leaves one base colour per visual
geom.  This module turns that colour + geom name/keyword into a deterministic
MuJoCo builtin texture:

  * ``gradient`` - soft tonal variation (wood grain proxy, walls, appliances);
  * ``checker``  - tiled pattern (floor tiles, panelled fronts);
  * ``flat``     - uniform parameter colour (small/probe objects).

The parameter source is ``procedural_from_params``: the rgb endpoints are
derived from the fitted base colour (allowed: observation pixels enter fitted
low-dimensional parameters only), and the pattern family/jitter is a
deterministic hash of the geom name (no observation hash).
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


def _param_hash(params: dict[str, Any]) -> str:
    blob = json.dumps(params, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _clamp01(values: list[float]) -> list[float]:
    return [max(0.0, min(1.0, float(v))) for v in values]


def _scaled(rgb: list[float], factor: float) -> list[float]:
    return _clamp01([float(v) * factor for v in rgb])


def pattern_family(geom_name: str, kind: str = "object") -> str:
    """Deterministic pattern family from geom name/keyword and geom kind."""
    text = str(geom_name or "").lower()
    if kind == "structure":
        if any(w in text for w in FLOOR_WORDS):
            return "floor_tile"
        if any(w in text for w in WALL_WORDS):
            return "wall_gradient"
        if any(w in text for w in WOOD_WORDS):
            return "wood_gradient"
        return "structure_gradient"
    if any(w in text for w in APPLIANCE_WORDS):
        return "appliance_gradient"
    if any(w in text for w in WOOD_WORDS):
        return "wood_gradient"
    return "object_gradient"


def _lerp_factor(factor: float, strength: float) -> float:
    """Interpolate a contrast factor toward 1.0 by ``strength`` in [0, 1]."""
    s = max(0.0, min(1.0, float(strength)))
    return 1.0 + s * (float(factor) - 1.0)


def procedural_texture_spec(geom_name: str, rgba: list[float] | tuple[float, ...],
                            kind: str = "object", *,
                            strength: float = 1.0) -> dict[str, Any]:
    """Build one deterministic builtin-texture parameter record.

    ``strength`` in [0, 1] scales the contrast of every rgb endpoint toward
    the fitted base colour (1.0 = design contrast, 0.0 = flat fitted colour);
    used by the Phase 12 texture-strength sweep.
    """
    # Material rgba values are linear; MuJoCo texture rgb1/rgb2 are sRGB, so
    # convert the fitted linear colour to sRGB endpoints (decoding restores
    # the fitted colour at strength 0).
    def _lin_to_srgb(v: float) -> float:
        v = max(0.0, min(1.0, float(v)))
        return (12.92 * v) if v <= 0.0031308 else (1.055 * (v ** (1.0 / 2.4)) - 0.055)
    rgb = [_lin_to_srgb(v) for v in list(rgba)[:3]]
    s = max(0.0, min(1.0, float(strength)))
    def _lo(f: float) -> list[float]:
        return _scaled(rgb, _lerp_factor(f, s))
    def _hi(f: float) -> list[float]:
        return _scaled(rgb, _lerp_factor(f, s))
    seed = _seed_u32(geom_name)
    jitter = ((seed % 1000) / 1000.0 - 0.5) * 0.04  # deterministic +-2%
    family = pattern_family(geom_name, kind)
    if family == "floor_tile":
        builtin = "checker"
        delta = 0.10
        params: dict[str, Any] = {
            "builtin": "checker",
            "rgb1": _hi(1.08),
            "rgb2": _lo(0.92 + jitter),
            "width": 64, "height": 64,
            "gridsize": [4, 4],
        }
    elif family == "wall_gradient":
        builtin = "gradient"
        delta = 0.05
        params = {
            "builtin": "gradient",
            "rgb1": _lo(0.95 + jitter),
            "rgb2": _hi(1.05 + jitter),
            "width": 64, "height": 64,
        }
    elif family == "wood_gradient":
        builtin = "gradient"
        delta = 0.08
        params = {
            "builtin": "gradient",
            "rgb1": _lo(0.92 + jitter),
            "rgb2": _hi(1.08 + jitter),
            "width": 64, "height": 64,
        }
    elif family == "appliance_gradient":
        builtin = "gradient"
        delta = 0.04
        params = {
            "builtin": "gradient",
            "rgb1": _lo(0.96 + jitter),
            "rgb2": _hi(1.04 + jitter),
            "width": 32, "height": 32,
        }
    elif family == "structure_gradient":
        builtin = "gradient"
        delta = 0.05
        params = {
            "builtin": "gradient",
            "rgb1": _lo(0.95 + jitter),
            "rgb2": _hi(1.05 + jitter),
            "width": 64, "height": 64,
        }
    else:
        builtin = "gradient"
        delta = 0.05
        params = {
            "builtin": "gradient",
            "rgb1": _lo(0.94 + jitter),
            "rgb2": _hi(1.06 + jitter),
            "width": 32, "height": 32,
        }
    return {
        "geom": geom_name,
        "family": family,
        "builtin": builtin,
        "delta": delta,
        "params": params,
        "texrepeat": "2 2",
        "texuniform": "true",
        "strength": s,
        "provenance": "procedural_from_params",
        "source": "procedural_from_params",
        "image_file": False,
        "seed": seed,
    }


def _format_vec(values: list[float]) -> str:
    return " ".join(f"{float(v):.6f}" for v in values)


def _geom_kind(geom_name: str) -> str:
    return "structure" if str(geom_name).startswith("room__") else "object"


def apply_procedural_textures(scene_xml: str | Path,
                              appearance_params_path: str | Path | None = None,
                              *, strength: float = 1.0
                              ) -> dict[str, Any]:
    """Attach builtin procedural textures to every fitted visual material.

    Reads the existing ``p9mat_<geom>`` materials, creates one
    ``p12tex_<geom>`` builtin texture per material derived from its fitted
    rgba, sets ``texture``/``texrepeat``/``texuniform`` on the material, and
    records every texture's parameters in ``appearance_params.json``.
    """
    scene_xml = Path(scene_xml)
    params_path = (Path(appearance_params_path)
                   if appearance_params_path is not None
                   else scene_xml.parent.parent / "appearance_params.json")
    try:
        params = json.loads(params_path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        params = {}
    tree = ET.parse(scene_xml)
    root = tree.getroot()
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    existing_tex = {t.get("name"): t for t in asset.findall("texture")}
    records: list[dict[str, Any]] = []
    applied = 0
    for mat in asset.findall("material"):
        name = mat.get("name") or ""
        if not name.startswith("p9mat_"):
            continue
        geom_name = name[len("p9mat_"):]
        # fitted rgba: prefer appearance_params material record, else XML
        rgba = None
        entry = (params.get("materials") or {}).get(geom_name) or {}
        if entry.get("rgba"):
            rgba = [float(v) for v in entry["rgba"][:3]]
        if rgba is None:
            raw = mat.get("rgba")
            if raw:
                rgba = [float(v) for v in raw.split()[:3]]
        if rgba is None:
            continue
        spec = procedural_texture_spec(geom_name, rgba, _geom_kind(geom_name),
                                       strength=strength)
        tex_name = f"p12tex_{geom_name}"
        attrs = {
            "name": tex_name,
            "type": "2d",
            "builtin": spec["builtin"],
            "rgb1": _format_vec(spec["params"]["rgb1"]),
            "rgb2": _format_vec(spec["params"]["rgb2"]),
            "width": str(spec["params"]["width"]),
            "height": str(spec["params"]["height"]),
        }
        if spec["params"].get("gridsize"):
            attrs["gridsize"] = " ".join(str(int(g))
                                         for g in spec["params"]["gridsize"])
        node = existing_tex.get(tex_name)
        if node is None:
            node = ET.SubElement(asset, "texture", attrs)
            existing_tex[tex_name] = node
        else:
            node.attrib.update(attrs)
        # MuJoCo multiplies the texture colour by the material rgba; the
        # fitted base colour is now carried by the texture endpoints, so the
        # material rgba becomes neutral white (keeps the fitted tone).
        mat.set("rgba", "1.000000 1.000000 1.000000 1")
        mat.set("texture", tex_name)
        mat.set("texrepeat", spec["texrepeat"])
        mat.set("texuniform", spec["texuniform"])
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
            "param_hash": _param_hash(spec["params"]),
            "prior_id": "procedural_builtin",
            "generation_inputs": {"category": spec["family"],
                                  "fit_params": {"rgb": spec["params"]["rgb1"]},
                                  "seed": spec["seed"]},
            "target_observation_used": False,
        })
        applied += 1
    tree.write(scene_xml, encoding="utf-8", xml_declaration=False)
    params["procedural_textures"] = records
    params["procedural_texture_source"] = "procedural_from_params"
    params["procedural_texture_strength"] = max(0.0, min(1.0, float(strength)))
    params["observation_pixels_baked"] = False
    try:
        params_path.write_text(json.dumps(params, indent=2, ensure_ascii=False,
                                          default=float) + "\n",
                               encoding="utf-8")
    except OSError:
        pass
    return {"scene_xml": str(scene_xml), "n_textures": applied,
            "textures": records}
