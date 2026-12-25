#!/usr/bin/env python3
"""Phase 9 F7④ / Phase 12 P3: clean-render audit, geometry + texture checks.

Hard cleanliness discipline (protocol): hard-gate renders must not contain
observation feedback (回贴):
  * geometry check: no visual backdrop body/geom reprojecting observed RGB
    (``p8_backdrop*`` or equivalent observation-backdrop markers);
  * texture check: no observation-baked UV texture assets; only parameterized
    appearance is allowed (per-geom base colors/scales, low-dim palettes,
    procedural textures generated from fitted parameters).

Checks (legacy):
  1. scene.xml body/geom names must not contain ``backdrop`` (case-insensitive)
     and a run must not carry a backdrop manifest (``p6_backdrop.json``-style).
  2. Texture assets: any ``<texture>`` file attribute or MTL ``map_Kd`` must be
     documented in ``appearance_params.json`` with
     ``provenance == "procedural_from_params"``; otherwise it is treated as an
     observation-baked texture and fails the audit.
  3. If an ``appearance_manifest.json`` records observation sampling
     (``observed_pixels`` / ``bake_observed`` / ``samples_per_vertex``),
     the audit fails.

Phase 12 P3 texture-source assertions (three checks; reported under
``texture_source_assertions`` and required to pass 9/9):
  a. **no_image_file_assets** — no image file asset anywhere in the scene
     assets: no ``<texture file=...>``, no MTL ``map_Kd``, and no image files
     (``.png/.jpg/...``) under ``scene/`` or ``assets/``;
  b. **no_observation_hashes** — no observation hash / digest in the appearance
     parameters or manifest (no 64-hex digest and no observation-sampling keys);
  c. **procedural_param_source_recorded** — every ``<texture>`` used by a
     material is a MuJoCo builtin procedural texture whose parameters and
     ``provenance == "procedural_from_params"`` source are recorded in
     ``appearance_params.json::procedural_textures`` (vacuous true when the
     run declares no textures).

    tools/run.sh python tools/phase9/clean_render_audit.py --run-root <dir>
"""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
BACKDROP_RE = re.compile(r"backdrop", re.IGNORECASE)
HEX64_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
OBSERVATION_KEYS = ("observed_pixels", "bake_observed", "samples_per_vertex",
                    "atlas_px", "obs_hash", "observation_hash", "obs_sha256")
# Phase 13 P0: declared parameter-hash keys are allowed 64-hex provenance
# digests (they hash fitted procedural parameters, not observation data).
ALLOWED_HASH_KEYS = ("param_hash",)
GENERATION_INPUT_WHITELIST = ("category", "fit_params", "color_params",
                              "fitted_color_params", "seed")
ALLOWED_TEXTURE_RECORD_KEYS = {
    "name", "geom", "path", "provenance", "source", "family", "builtin",
    "params", "texrepeat", "texuniform", "image_file", "seed", "strength",
    "param_hash", "prior_id", "category", "category_source",
    "target_observation_used", "generation_inputs", "inputs", "patterns",
    "texture_prior_id", "source_category",
}


def param_hash_for(params: Any) -> str:
    """Canonical sha256 of a procedural texture parameter dict."""
    import hashlib
    blob = json.dumps(params if params is not None else {}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _declared_procedural(params: Any) -> dict[str, dict[str, Any]]:
    """Map declared texture name/path -> declaration record."""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(params, dict):
        return out
    for item in params.get("procedural_textures") or []:
        if isinstance(item, str):
            out[item] = {"name": item, "source": "procedural_from_params"}
        elif isinstance(item, dict):
            key = item.get("path") or item.get("name")
            if key:
                out[str(key)] = item
    return out


def _record_is_procedural(record: dict[str, Any]) -> bool:
    prov = (record.get("provenance") or record.get("source")
            or "procedural_from_params")
    if prov not in ("procedural_from_params",):
        return False
    # new-format records carry the builtin params; legacy path-only records
    # are accepted when declared as path/provenance
    if record.get("path"):
        return True
    params = record.get("params")
    return isinstance(params, dict) and bool(params)


def _has_observation_hash(blob: str, data: Any) -> bool:
    """Detect observation digests/sampling keys, exempting declared param_hash."""
    if isinstance(data, (dict, list)):
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                for key, value in cur.items():
                    skey = str(key)
                    if skey in OBSERVATION_KEYS:
                        return True
                    if isinstance(value, str) and HEX64_RE.search(value) \
                            and skey not in ALLOWED_HASH_KEYS:
                        return True
                    stack.append(value)
            elif isinstance(cur, list):
                stack.extend(cur)
            elif isinstance(cur, str) and HEX64_RE.search(cur) \
                    and not HEX64_RE.fullmatch(cur.strip()):
                # a 64-hex substring inside free text is suspicious
                return True
        return False
    return bool(HEX64_RE.search(blob or ""))


def audit_run(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    xml_path = run_dir / "scene" / "scene.xml"
    if not xml_path.exists():
        return {"run_dir": str(run_dir), "geometry_clean": False,
                "texture_clean": False, "reasons": [f"missing {xml_path}"],
                "texture_source_assertions": {
                    "no_image_file_assets": False,
                    "no_observation_hashes": False,
                    "procedural_param_source_recorded": False,
                    "generation_input_whitelist": False,
                    "param_hash_provenance": False,
                    "four_check_passed": False}}
    reasons: list[str] = []
    geometry_clean = True
    texture_clean = True
    text = xml_path.read_text(encoding="utf-8", errors="ignore")
    if BACKDROP_RE.search(text):
        geometry_clean = False
        reasons.append("scene.xml references an observation backdrop (matched 'backdrop')")
    para = None
    try:
        para = json.loads((run_dir / "appearance_params.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        para = None
    procedural = _declared_procedural(para)
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError as exc:
        return {"run_dir": str(run_dir), "geometry_clean": False,
                "texture_clean": False, "reasons": [f"XML parse error: {exc}"],
                "texture_source_assertions": {
                    "no_image_file_assets": False,
                    "no_observation_hashes": False,
                    "procedural_param_source_recorded": False,
                    "generation_input_whitelist": False,
                    "param_hash_provenance": False,
                    "four_check_passed": False}}

    no_image_assets = True
    image_reasons: list[str] = []
    for tex in root.findall("./asset/texture"):
        file_attr = tex.get("file")
        name = tex.get("name") or ""
        if BACKDROP_RE.search(name):
            geometry_clean = False
            reasons.append(f"backdrop texture asset: {name}")
        if file_attr:
            no_image_assets = False
            image_reasons.append(f"texture file asset: {name}:{file_attr}")
            if file_attr not in procedural and not any(
                    file_attr.endswith(p) or p.endswith(file_attr) for p in procedural):
                texture_clean = False
                reasons.append(f"texture asset not declared procedural: {file_attr}")
    # no image files under scene/ or assets/
    for sub in ("scene", "assets"):
        d = run_dir / sub
        if d.is_dir():
            for path in d.rglob("*"):
                if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
                    no_image_assets = False
                    image_reasons.append(f"image file asset: {path.relative_to(run_dir)}")
    if not no_image_assets:
        texture_clean = False
        reasons.extend(image_reasons)
    # MTL map_Kd references.
    for mtl in run_dir.rglob("*.mtl"):
        try:
            lines = mtl.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            if line.strip().lower().startswith("map_kd"):
                target = line.split(None, 1)[-1].strip()
                no_image_assets = False
                texture_clean = False
                reasons.append(f"MTL map_Kd image asset: {mtl.name}:{target}")
    # observation-baked manifests
    manifests: dict[str, Any] = {}
    for manifest_name in ("appearance_manifest.json", "p6_guard.json",
                          "appearance_params.json"):
        path = run_dir / manifest_name
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8")) or {}
            except ValueError:
                continue
            manifests[manifest_name] = data
            if manifest_name == "appearance_manifest.json":
                blob = json.dumps(data)
                if any(key in blob for key in ("observed_pixels", "bake_observed",
                                               "samples_per_vertex", "atlas_px")):
                    texture_clean = False
                    reasons.append(f"{manifest_name} records observation baking")
            if manifest_name == "p6_guard.json" and "p6_backdrop_views" in data:
                geometry_clean = False
                reasons.append("p6_guard.json records p6 backdrop views")

    # ---- Phase 12 P3 texture-source assertions ---------------------------
    hash_reasons: list[str] = []
    no_observation_hashes = True
    for mname, data in manifests.items():
        blob = json.dumps(data, sort_keys=True, default=str)
        if _has_observation_hash(blob, data):
            no_observation_hashes = False
            hash_reasons.append(f"{mname} contains an observation hash/digest")
    if HEX64_RE.search(text):
        no_observation_hashes = False
        hash_reasons.append("scene.xml contains a 64-hex digest")
    procedural_source_recorded = True
    source_reasons: list[str] = []
    used_textures = set()
    for mat in root.findall("./asset/material"):
        tex_name = mat.get("texture")
        if tex_name:
            used_textures.add(tex_name)
    declared_names = set(procedural)
    for tex in root.findall("./asset/texture"):
        name = str(tex.get("name") or "")
        builtin = tex.get("builtin")
        rec = procedural.get(name) or procedural.get(
            str(tex.get("file") or ""))
        if tex.get("file") or not builtin:
            procedural_source_recorded = False
            source_reasons.append(f"texture {name} is not a builtin procedural texture")
            continue
        if name not in declared_names:
            procedural_source_recorded = False
            source_reasons.append(
                f"texture {name} not recorded in appearance_params.procedural_textures")
            continue
        if rec is not None and not _record_is_procedural(rec):
            procedural_source_recorded = False
            source_reasons.append(
                f"texture {name} provenance is not procedural_from_params")
    for tex_name in used_textures:
        if tex_name not in declared_names:
            procedural_source_recorded = False
            source_reasons.append(
                f"material references undeclared texture {tex_name}")
    if not no_observation_hashes:
        texture_clean = False
        reasons.extend(hash_reasons)
    if not procedural_source_recorded:
        texture_clean = False
        reasons.extend(source_reasons)
    # ---- Phase 13 P0 four-check upgrade ---------------------------------
    generation_reasons: list[str] = []
    generation_input_whitelist = True
    param_hash_provenance = True
    hash_prov_reasons: list[str] = []
    records = (para or {}).get("procedural_textures") or [] if isinstance(para, dict) else []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        name = str(rec.get("name") or rec.get("geom") or "?")
        extra_keys = set(rec) - ALLOWED_TEXTURE_RECORD_KEYS
        if extra_keys:
            generation_input_whitelist = False
            generation_reasons.append(
                f"texture {name} has non-whitelisted input keys: {sorted(extra_keys)}")
        if rec.get("path") not in (None, ""):
            generation_input_whitelist = False
            generation_reasons.append(f"texture {name} references a path: {rec.get('path')}")
        if rec.get("target_observation_used") is True:
            generation_input_whitelist = False
            generation_reasons.append(f"texture {name} records target_observation_used=true")
        for input_key in ("inputs", "generation_inputs"):
            inputs = rec.get(input_key)
            if isinstance(inputs, dict):
                bad = set(inputs) - set(GENERATION_INPUT_WHITELIST)
                if bad:
                    generation_input_whitelist = False
                    generation_reasons.append(
                        f"texture {name} {input_key} keys outside whitelist: {sorted(bad)}")
            elif inputs is not None and not isinstance(inputs, dict):
                generation_input_whitelist = False
                generation_reasons.append(f"texture {name} {input_key} is not a dict")
        # Param hash provenance: declared param_hash must match the params and
        # prior_id must identify the fitted prior entry or procedural_builtin.
        ph = rec.get("param_hash")
        prior_id = rec.get("prior_id")
        if not ph or not prior_id:
            param_hash_provenance = False
            hash_prov_reasons.append(
                f"texture {name} missing param_hash/prior_id provenance")
        elif isinstance(rec.get("params"), dict) and ph != param_hash_for(rec.get("params")):
            param_hash_provenance = False
            hash_prov_reasons.append(f"texture {name} param_hash does not match params")
    if not generation_input_whitelist:
        texture_clean = False
        reasons.extend(generation_reasons)
    if not param_hash_provenance:
        texture_clean = False
        reasons.extend(hash_prov_reasons)
    assertions = {
        "no_image_file_assets": bool(no_image_assets),
        "no_observation_hashes": bool(no_observation_hashes),
        "procedural_param_source_recorded": bool(procedural_source_recorded),
        "generation_input_whitelist": bool(generation_input_whitelist),
        "param_hash_provenance": bool(param_hash_provenance),
    }
    assertions["four_check_passed"] = bool(
        geometry_clean and texture_clean and all(assertions.values()))
    return {
        "run_dir": str(run_dir),
        "geometry_clean": geometry_clean,
        "texture_clean": texture_clean,
        "passed": geometry_clean and texture_clean,
        "reasons": reasons,
        "appearance_params_found": para is not None,
        "texture_source_assertions": assertions,
        "n_declared_procedural_textures": len(declared_names),
    }


def audit_root(root: Path, scenes: list[str] | None = None) -> dict[str, Any]:
    root = Path(root)
    entries = []
    if scenes is None:
        scenes = sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    for scene in scenes:
        entries.append(audit_run(root / scene))
    keys = ("no_image_file_assets", "no_observation_hashes",
            "procedural_param_source_recorded", "generation_input_whitelist",
            "param_hash_provenance", "four_check_passed")
    assertion_all = {
        key: bool(entries) and all(
            (e.get("texture_source_assertions") or {}).get(key) is True
            for e in entries)
        for key in keys
    }
    return {
        "root": str(root),
        "n_audited": len(entries),
        "scene_names": list(scenes),
        "geometry_clean": all(e.get("geometry_clean") for e in entries) if entries else False,
        "texture_clean": all(e.get("texture_clean") for e in entries) if entries else False,
        "texture_source_assertions": assertion_all,
        "passed": bool(entries) and all(e.get("passed") for e in entries),
        "pass_scenes": sum(1 for e in entries if e.get("passed")),
        "scenes": entries,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    scenes = args.scenes.split(",") if args.scenes else None
    result = audit_root(Path(args.run_root), scenes)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("root", "n_audited", "geometry_clean",
                                             "texture_clean", "passed",
                                             "texture_source_assertions")},
                     default=str))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
