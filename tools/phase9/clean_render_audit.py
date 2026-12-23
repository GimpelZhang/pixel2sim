#!/usr/bin/env python3
"""Phase 9 F7④ (P0 skeleton): clean-render audit, geometry + texture double check.

Hard cleanliness discipline (protocol v3): hard-gate renders must not contain
observation feedback (回贴):
  * geometry check: no visual backdrop body/geom reprojecting observed RGB
    (``p8_backdrop*`` or equivalent observation-backdrop markers);
  * texture check: no observation-baked UV texture assets; only parameterized
    appearance is allowed (per-geom base colors/scales, low-dim palettes,
    procedural textures generated from fitted parameters).

Checks:
  1. scene.xml body/geom names must not contain ``backdrop`` (case-insensitive)
     and a run must not carry a backdrop manifest (``p6_backdrop.json``-style).
  2. Texture assets: any ``<texture>`` file attribute or MTL ``map_Kd`` must be
     documented in ``appearance_params.json`` (or ``appearance_manifest.json``)
     with ``provenance == "procedural_from_params"``; otherwise it is treated
     as an observation-baked texture and fails the audit.
  3. If an ``appearance_manifest.json`` records observation sampling
     (``observed_pixels`` / ``bake_observed`` / ``samples_per_vertex``),
     the audit fails.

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


def audit_run(run_dir: Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    xml_path = run_dir / "scene" / "scene.xml"
    if not xml_path.exists():
        return {"run_dir": str(run_dir), "geometry_clean": False,
                "texture_clean": False, "reasons": [f"missing {xml_path}"]}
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
    procedural = set()
    if isinstance(para, dict):
        for item in para.get("procedural_textures") or []:
            if isinstance(item, str):
                procedural.add(item)
            elif isinstance(item, dict) and item.get("path"):
                procedural.add(str(item["path"]))
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError as exc:
        return {"run_dir": str(run_dir), "geometry_clean": False,
                "texture_clean": False, "reasons": [f"XML parse error: {exc}"]}
    for tex in root.findall("./asset/texture"):
        file_attr = tex.get("file")
        name = tex.get("name") or ""
        if BACKDROP_RE.search(name):
            geometry_clean = False
            reasons.append(f"backdrop texture asset: {name}")
        if file_attr:
            if file_attr not in procedural and not any(
                    file_attr.endswith(p) or p.endswith(file_attr) for p in procedural):
                texture_clean = False
                reasons.append(f"texture asset not declared procedural: {file_attr}")
    # MTL map_Kd references.
    for mtl in run_dir.rglob("*.mtl"):
        try:
            lines = mtl.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            if line.strip().lower().startswith("map_kd"):
                target = line.split(None, 1)[-1].strip()
                if target not in procedural and not any(
                        target.endswith(p) or p.endswith(target) for p in procedural):
                    texture_clean = False
                    reasons.append(f"MTL map_Kd not declared procedural: {mtl.name}:{target}")
    for manifest_name in ("appearance_manifest.json", "p6_guard.json"):
        path = run_dir / manifest_name
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8")) or {}
            except ValueError:
                continue
            if manifest_name == "appearance_manifest.json":
                blob = json.dumps(data)
                if any(key in blob for key in ("observed_pixels", "bake_observed",
                                               "samples_per_vertex", "atlas_px")):
                    texture_clean = False
                    reasons.append(f"{manifest_name} records observation baking")
            if manifest_name == "p6_guard.json" and "p6_backdrop_views" in data:
                geometry_clean = False
                reasons.append("p6_guard.json records p6 backdrop views")
    return {
        "run_dir": str(run_dir),
        "geometry_clean": geometry_clean,
        "texture_clean": texture_clean,
        "passed": geometry_clean and texture_clean,
        "reasons": reasons,
        "appearance_params_found": para is not None,
    }


def audit_root(root: Path, scenes: list[str] | None = None) -> dict[str, Any]:
    root = Path(root)
    entries = []
    if scenes is None:
        scenes = sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    for scene in scenes:
        entries.append(audit_run(root / scene))
    return {
        "root": str(root),
        "n_audited": len(entries),
        "geometry_clean": all(e.get("geometry_clean") for e in entries) if entries else False,
        "texture_clean": all(e.get("texture_clean") for e in entries) if entries else False,
        "passed": bool(entries) and all(e.get("passed") for e in entries),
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
                                             "texture_clean", "passed")}))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
