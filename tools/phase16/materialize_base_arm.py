#!/usr/bin/env python3
"""Phase 16 P0/P1: materialise the P15 terminal combined base arm (ruling A).

Design ruling (p2s_design, 2026-12-26, option A):
  * geometry body = ``runs_p15/p3/arms/combination_p15`` (P15 F1 delivered arm
    with P15 P1 instance fingerprint; Obj 0.3444 / Pair 0.0576 / coverage
    47.9124% / OCD 79.2925);
  * transplant the room structure + appearance/texture/lighting layer of the
    P15 F2 delivered arm ``runs_p15/p4/delivered_arm`` (joint_light_tight_it3)
    onto it and rebuild scene.xml;
  * only P15's own procedural/photometric layers are transplanted (texture
    discipline: no observation pixels / image assets); source manifest with
    both-side paths + sha256 is written to runs_p16/p0/base_arm_manifest.json;
  * geometry must not move: the four geometry metrics must reproduce with
    delta=0 (changed = overreach -> stop and report);
  * DINOv3 is a new measurement on the combined arm: hard floor >=
    0.6584620916108925 (P14 anti-regression floor unchanged); the deviation
    versus the F2 source value 0.6587149024144138 is disclosed and attributed
    (fingerprint instance + structure injection); |deviation| > B8 1e-3 is
    reported to the design session (never silently accepted).

    python3 tools/phase16/materialize_base_arm.py
"""

from __future__ import annotations

import argparse
import copy
import datetime as _dt
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase16.mechanism_eval import (BASELINE, BASE_ARM, DATA_ROOT,
                                          RUNS_P16, SCENES, _now, _read,
                                          _write)

F2_ROOT = DATA_ROOT / "runs_p15" / "p4" / "delivered_arm"
OUT_ROOT = RUNS_P16 / "base_arm"
F2_SOURCE_DINOV3 = 0.6587149024144138
DINO_FLOOR = 0.6584620916108925
B8_TOL = 1.0e-3


def _sha_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _sha_json(payload: Any) -> str:
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _visual_geoms(xml_root: ET.Element) -> list[ET.Element]:
    out = []
    for geom in xml_root.findall("./worldbody//geom"):
        if str(geom.get("group") or "") != "2":
            continue
        name = geom.get("name")
        if name:
            out.append(geom)
    return out


def _map_geom(combo_geom: str, f2_geom_names: set[str]) -> tuple[str | None, str]:
    """Map one combined-arm visual geom to the F2 appearance source geom."""
    if combo_geom in f2_geom_names:
        return combo_geom, "exact"
    oid = combo_geom.split("__", 1)[0]
    candidates = sorted(g for g in f2_geom_names
                        if g.startswith(f"{oid}__v_"))
    if len(candidates) == 1:
        return candidates[0], "object_prefix"
    if not candidates:
        match = re.match(r"^(.+)_inst\d+$", oid)
        if match:
            base_oid = match.group(1)
            candidates = sorted(g for g in f2_geom_names
                                if g.startswith(f"{base_oid}__v_"))
            if len(candidates) == 1:
                return candidates[0], "instance_parent_prefix"
    return None, ("ambiguous_object_prefix" if candidates else
                  "no_f2_counterpart")


def transplant_scene(scene: str, *, apply: bool = True) -> dict[str, Any]:
    """Transplant F2 appearance/structure layer onto the combo geometry scene."""
    from p2s.scene.placement_refine import copy_run_hardlink

    combo_scene = BASE_ARM / scene
    out_scene = OUT_ROOT / scene
    if apply:
        copy_run_hardlink(combo_scene, out_scene)
    return transplant_into_dir(out_scene, scene)


def transplant_into_dir(out_scene: Path, scene: str) -> dict[str, Any]:
    """Apply the F2 appearance/structure layer to an existing run tree.

    Used by the base-arm materialisation and re-applied by arm builders after
    a scene.xml rebuild (integrate) so room structure and the transplanted
    appearance layer are preserved on every P16 arm.
    """
    from p2s.scene.room_structure import inject_structure

    combo_scene = BASE_ARM / scene
    f2_scene = F2_ROOT / scene
    out_scene = Path(out_scene)
    combo_xml_path = out_scene / "scene" / "scene.xml"
    apply = True
    f2_xml_path = f2_scene / "scene" / "scene.xml"
    combo_root = ET.parse(combo_xml_path).getroot()
    f2_root = ET.parse(f2_xml_path).getroot()
    f2_asset = f2_root.find("asset")
    f2_materials = {m.get("name"): m for m in f2_asset.findall("material")}
    f2_textures = {t.get("name"): t for t in f2_asset.findall("texture")}
    f2_geom_names = {name[len("p9mat_"):] for name in f2_materials
                     if name and name.startswith("p9mat_")}
    # 1) inject the F2 room structure entities (runtime-derived, same input).
    manifest = _read(f2_scene / "scene" / "structure_manifest.json")
    entities = manifest.get("entities") or []
    if apply and entities:
        inject_structure(combo_xml_path, entities)
        combo_root = ET.parse(combo_xml_path).getroot()
    if apply:
        shutil_copy = out_scene / "scene" / "structure_manifest.json"
        shutil_copy.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, default=float)
            + "\n", encoding="utf-8")
    # 2) transplant materials + procedural textures for every visual geom.
    combo_asset = combo_root.find("asset")
    combo_materials = {m.get("name") for m in combo_asset.findall("material")}
    combo_textures = {t.get("name") for t in combo_asset.findall("texture")}
    mappings: list[dict[str, Any]] = []
    unmapped: list[dict[str, Any]] = []
    f2_to_combo: dict[str, list[str]] = {}
    for geom in _visual_geoms(combo_root):
        gname = str(geom.get("name"))
        source, kind = _map_geom(gname, f2_geom_names)
        if source is None:
            unmapped.append({"combo_geom": gname, "reason": kind})
            continue
        mat_src = f2_materials.get(f"p9mat_{source}")
        if mat_src is None:
            unmapped.append({"combo_geom": gname,
                             "reason": "missing_source_material",
                             "source_geom": source})
            continue
        new_mat_name = f"p9mat_{gname}"
        mat_el = copy.deepcopy(mat_src)
        mat_el.set("name", new_mat_name)
        tex_source = mat_src.get("texture")
        if tex_source:
            tex_src = f2_textures.get(tex_source)
            if tex_src is not None:
                new_tex_name = f"p13tex_{gname}"
                tex_el = copy.deepcopy(tex_src)
                tex_el.set("name", new_tex_name)
                if new_tex_name not in combo_textures:
                    combo_asset.append(tex_el)
                    combo_textures.add(new_tex_name)
                mat_el.set("texture", new_tex_name)
        if new_mat_name not in combo_materials:
            combo_asset.append(mat_el)
            combo_materials.add(new_mat_name)
        geom.set("material", new_mat_name)
        mappings.append({
            "combo_geom": gname, "f2_geom": source, "mapping": kind,
            "source_material": f"p9mat_{source}",
            "source_texture": tex_source,
            "combo_material": new_mat_name,
        })
        f2_to_combo.setdefault(source, []).append(gname)
    # 3) lighting: transplant the F2 visual/headlight block (the calibrated
    #    P15 photometric lighting layer).
    f2_visual = f2_root.find("visual")
    for existing in combo_root.findall("visual"):
        combo_root.remove(existing)
    if f2_visual is not None:
        combo_root.append(copy.deepcopy(f2_visual))
    if apply:
        ET.indent(combo_root, space="  ")
        ET.ElementTree(combo_root).write(combo_xml_path, encoding="utf-8",
                                         xml_declaration=False)
    # 4) appearance_params.json: keep the combo parts/parts_rule bookkeeping
    #    (coverage accounting stays exact), transplant the F2 material /
    #    texture / lighting parameters remapped to combo geom names.
    combo_params = _read(out_scene / "appearance_params.json")
    if not combo_params or "parts" not in combo_params:
        source_params = _read(combo_scene / "appearance_params.json")
        for key in ("parts", "parts_rule"):
            if key in source_params and key not in combo_params:
                combo_params[key] = copy.deepcopy(source_params[key])
    f2_params = _read(f2_scene / "appearance_params.json")
    new_params = copy.deepcopy(combo_params)
    for key in ("version", "provenance", "parameter_kind", "flags",
                "lighting", "observation_pixels_baked",
                "procedural_texture_source", "procedural_texture_strength",
                "procedural_texture_generator", "texture_prior_provenance",
                "photometric_calibration", "fitting_history"):
        if key in f2_params:
            new_params[key] = copy.deepcopy(f2_params[key])
    new_materials = {}
    for source, combo_geoms in f2_to_combo.items():
        entry = (f2_params.get("materials") or {}).get(source)
        if entry is None:
            continue
        for combo_geom in combo_geoms:
            new_materials[combo_geom] = copy.deepcopy(entry)
    new_params["materials"] = new_materials
    new_textures = []
    for rec in f2_params.get("procedural_textures") or []:
        if not isinstance(rec, dict):
            continue
        source_geom = str(rec.get("geom") or "")
        for combo_geom in f2_to_combo.get(source_geom, []):
            item = copy.deepcopy(rec)
            item["geom"] = combo_geom
            item["name"] = f"p13tex_{combo_geom}"
            new_textures.append(item)
    new_params["procedural_textures"] = new_textures
    # disclose the transplant (no fp tokens, no 64-hex digests here).
    new_params["phase16_transplant"] = {
        "geometry_source": "runs_p15/p3/arms/combination_p15",
        "appearance_source": "runs_p15/p4/delivered_arm",
        "source_point": "joint_light_tight_it3",
        "n_mapped_geoms": len(mappings),
        "n_unmapped_geoms": len(unmapped),
        "texture_source": "procedural_from_params",
    }
    if apply:
        _write(out_scene / "appearance_params.json", new_params)
        report = {
            "stage": "phase16_base_arm_transplant_report",
            "scene": scene,
            "generated_at": _now(),
            "geometry_body": str(combo_scene),
            "appearance_source": str(f2_scene),
            "structure_entities_injected": len(entities),
            "mappings": mappings,
            "unmapped_geoms": unmapped,
            "source_sha256": {
                "combo_scene_xml": _sha_file(
                    combo_scene / "scene" / "scene.xml"),
                "combo_appearance_params": _sha_file(
                    combo_scene / "appearance_params.json"),
                "f2_scene_xml": _sha_file(f2_xml_path),
                "f2_appearance_params": _sha_file(
                    f2_scene / "appearance_params.json"),
                "f2_structure_manifest": _sha_file(
                    f2_scene / "scene" / "structure_manifest.json"),
            },
            "output_sha256": {
                "scene_xml": _sha_file(combo_xml_path),
                "appearance_params": _sha_file(
                    out_scene / "appearance_params.json"),
            },
        }
        _write(out_scene / "scene" / "base_arm_transplant_report.json",
               report)
    return {
        "scene": scene,
        "mappings": len(mappings),
        "unmapped": len(unmapped),
        "unmapped_geoms": unmapped,
        "structure_entities": len(entities),
        "scene_xml_sha256": _sha_file(combo_xml_path),
        "appearance_params_sha256": _sha_file(
            out_scene / "appearance_params.json"),
        "f2_scene_xml_sha256": _sha_file(f2_xml_path),
        "f2_appearance_params_sha256": _sha_file(
            f2_scene / "appearance_params.json"),
        "f2_structure_manifest_sha256": _sha_file(
            f2_scene / "scene" / "structure_manifest.json"),
        "combo_scene_xml_sha256": _sha_file(
            combo_scene / "scene" / "scene.xml"),
        "combo_appearance_params_sha256": _sha_file(
            combo_scene / "appearance_params.json"),
    }


def materialize(scenes: list[str] | None = None, *, run_checks: bool = True
                ) -> dict[str, Any]:
    from tools.phase16.clean_render_audit import audit_root

    scenes = list(scenes or SCENES)
    per_scene = {}
    for scene in scenes:
        print(f"[base-arm] transplant {scene}", flush=True)
        per_scene[scene] = transplant_scene(scene, apply=True)
    manifest = {
        "stage": "phase16_p0_base_arm_manifest",
        "generated_at": _now(),
        "authority": ("p2s_design ruling 2026-12-26 option A: combined P15 "
                      "terminal arm = combination_p15 geometry + F2 delivered "
                      "arm room structure/appearance/texture/lighting layer"),
        "base_arm_root": str(OUT_ROOT),
        "geometry_source_root": str(BASE_ARM),
        "appearance_source_root": str(F2_ROOT),
        "f2_source_point": "joint_light_tight_it3",
        "texture_discipline": ("only P15 procedural/photometric layers "
                               "transplanted; no observation pixels, no image "
                               "assets, no GT in runtime"),
        "scenes": per_scene,
    }
    _write(RUNS_P16 / "p0" / "base_arm_manifest.json", manifest)
    result: dict[str, Any] = {"manifest": manifest}
    if run_checks:
        clean = audit_root(OUT_ROOT, scenes)
        _write(RUNS_P16 / "p0" / "base_arm_clean_audit.json", clean)
        result["clean_audit"] = {
            "passed": bool(clean.get("passed")),
            "five_check_passed": bool(clean.get("five_check_passed")),
            "p16_boundary_ok": bool(clean.get("p16_boundary_ok")),
            "pass_scenes": clean.get("pass_scenes"),
            "n_audited": clean.get("n_audited"),
            "four_check_passed": clean.get("four_check_passed"),
            "fingerprint_boundary_assertions":
                clean.get("fingerprint_boundary_assertions"),
        }
        print("[base-arm] clean audit: "
              + json.dumps(result["clean_audit"]), flush=True)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--no-checks", action="store_true")
    args = parser.parse_args(argv)
    scenes = args.scenes.split(",") if args.scenes else None
    out = materialize(scenes, run_checks=not args.no_checks)
    print(json.dumps({"base_arm_root": str(OUT_ROOT),
                      "n_scenes": len(SCENES),
                      "clean_audit": out.get("clean_audit")}, indent=1,
                     default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
