#!/usr/bin/env python3
"""Phase 15 clean-render audit: Phase 9 four-check + fingerprint fifth check.

The Phase 9/12/13/14 audit (``tools/phase9/clean_render_audit.py``) is kept
byte-identical so the Phase 8-14 frozen manifests stay valid.  Phase 15 adds
the **fingerprint boundary fifth check** on top:

  * ``fingerprint_features_absent_from_scene_xml`` — no fingerprint /
    appearance-statistics token in scene.xml;
  * ``fingerprint_features_absent_from_texture_assets`` — no texture asset
    name/definition or asset file name carries a fingerprint token;
  * ``fingerprint_features_absent_from_material_params`` — no fingerprint key
    or feature payload in appearance_params.json / render manifests;
  * ``no_fingerprint_hashes_in_render`` — no fingerprint digest in render files;
  * ``fifth_check_passed`` — all four above hold.

Observation statistics features (colour histograms / texture statistics) may
only enter the runtime assignment decision and instance-disambiguation
scoring; they must never enter the render / texture / material pipeline.
A diagnostic report such as ``scene/instance_fingerprint_report.json`` is
allowed (it is not a render asset).

    python3 tools/phase15/clean_render_audit.py --run-root <dir>
"""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from tools.phase9.clean_render_audit import (
    HEX64_RE,
    audit_run as _phase9_audit_run,
)

FINGERPRINT_KEY_TOKENS = (
    "fingerprint", "color_hist", "colour_hist", "colourhist", "colorhist",
    "obs_hist", "obs_color_hist", "obs_colour_hist", "texture_stats",
    "texture_statistics", "appearance_fp", "appearance_stats",
    "appearance_histogram", "instance_fp", "feature_vector",
    "fp_vector", "hist8", "histogram_rgb",
)
FINGERPRINT_ALLOWED_FILES = {"instance_fingerprint_report.json"}
FP_ASSERTION_KEYS = (
    "fingerprint_features_absent_from_scene_xml",
    "fingerprint_features_absent_from_texture_assets",
    "fingerprint_features_absent_from_material_params",
    "no_fingerprint_hashes_in_render",
    "fifth_check_passed",
)


def _contains_fingerprint_token(text: str) -> bool:
    low = str(text or "").lower()
    return any(tok in low for tok in FINGERPRINT_KEY_TOKENS)


def _scan_fingerprint_json(data: Any, prefix: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            skey = str(key)
            path = f"{prefix}.{skey}" if prefix else skey
            if _contains_fingerprint_token(skey):
                hits.append(f"fingerprint key {path}")
                continue
            hits.extend(_scan_fingerprint_json(value, path))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            hits.extend(_scan_fingerprint_json(value, f"{prefix}[{index}]"))
    elif isinstance(data, str) and _contains_fingerprint_token(data):
        hits.append(f"fingerprint token in value at {prefix}")
    return hits


def _empty_fp(status: str) -> dict[str, Any]:
    assertions = {key: False for key in FP_ASSERTION_KEYS}
    return {"assertions": assertions, "reasons": [status], "passed": False}


def fingerprint_boundary_audit(run_dir: Path, xml_text: str,
                               params: dict[str, Any] | None,
                               manifests: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    xml_ok = True
    asset_ok = True
    params_ok = True
    hash_ok = True
    if _contains_fingerprint_token(xml_text):
        xml_ok = False
        reasons.append("scene.xml contains a fingerprint/appearance-statistics token")
    try:
        root = ET.parse(run_dir / "scene" / "scene.xml").getroot()
    except (ET.ParseError, OSError):
        root = None
    if root is not None:
        for tex in root.findall("./asset/texture"):
            blob = " ".join(str(v) for v in tex.attrib.values())
            if _contains_fingerprint_token(blob):
                asset_ok = False
                reasons.append(
                    f"texture asset definition carries fingerprint token: {blob[:120]}")
    for sub in ("scene", "assets", "meshes", "textures"):
        d = run_dir / sub
        if d.is_dir():
            for path in d.rglob("*"):
                if not path.is_file() or path.name in FINGERPRINT_ALLOWED_FILES:
                    continue
                if _contains_fingerprint_token(path.name):
                    asset_ok = False
                    reasons.append("render asset file name carries fingerprint token: "
                                   f"{path.relative_to(run_dir)}")
    if isinstance(params, dict):
        hits = _scan_fingerprint_json(params)
        if hits:
            params_ok = False
            reasons.extend(f"appearance_params: {hit}" for hit in hits[:10])
    else:
        params_ok = False
        reasons.append("appearance_params.json missing or unparseable; "
                       "cannot assert fingerprint boundary")
    for mname, data in manifests.items():
        if mname == "appearance_params.json":
            continue
        hits = _scan_fingerprint_json(data)
        if hits:
            params_ok = False
            reasons.extend(f"{mname}: {hit}" for hit in hits[:10])
        if mname == "appearance_manifest.json":
            blob = json.dumps(data, sort_keys=True, default=str)
            if HEX64_RE.search(blob) and _contains_fingerprint_token(blob):
                hash_ok = False
                reasons.append("appearance_manifest contains a fingerprint digest")
    if xml_ok and HEX64_RE.search(xml_text) and _contains_fingerprint_token(xml_text):
        hash_ok = False
        reasons.append("scene.xml contains a fingerprint hash")
    assertions = {
        "fingerprint_features_absent_from_scene_xml": bool(xml_ok),
        "fingerprint_features_absent_from_texture_assets": bool(asset_ok),
        "fingerprint_features_absent_from_material_params": bool(params_ok),
        "no_fingerprint_hashes_in_render": bool(hash_ok),
    }
    assertions["fifth_check_passed"] = bool(all(assertions.values()))
    return {"assertions": assertions, "reasons": reasons,
            "passed": assertions["fifth_check_passed"]}


def audit_run(run_dir: Path) -> dict[str, Any]:
    """Phase 9 four-check + Phase 15 fingerprint boundary fifth check."""
    run_dir = Path(run_dir)
    base = _phase9_audit_run(run_dir)
    xml_path = run_dir / "scene" / "scene.xml"
    if not xml_path.exists():
        fp = _empty_fp(f"missing {xml_path}")
    else:
        try:
            text = xml_path.read_text(encoding="utf-8", errors="ignore")
            params = None
            try:
                params = json.loads(
                    (run_dir / "appearance_params.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                params = None
            manifests: dict[str, Any] = {}
            for mname in ("appearance_manifest.json", "p6_guard.json"):
                p = run_dir / mname
                if p.exists():
                    try:
                        manifests[mname] = json.loads(
                            p.read_text(encoding="utf-8")) or {}
                    except ValueError:
                        continue
            if params is not None:
                manifests["appearance_params.json"] = params
            fp = fingerprint_boundary_audit(run_dir, text, params, manifests)
        except (OSError, ET.ParseError) as exc:
            fp = _empty_fp(f"fifth check error: {type(exc).__name__}: {exc}")
    reasons = list(base.get("reasons") or []) + list(fp["reasons"])
    four_ok = bool(base.get("passed"))
    five_ok = bool(fp["passed"])
    out = dict(base)
    out.update({
        "reasons": reasons,
        "four_check_passed": four_ok,
        "fingerprint_boundary_assertions": fp["assertions"],
        "fingerprint_boundary_reasons": fp["reasons"],
        "five_check_passed": bool(four_ok and five_ok),
        "passed": bool(four_ok and five_ok),
    })
    return out


def audit_root(root: Path, scenes: list[str] | None = None) -> dict[str, Any]:
    root = Path(root)
    entries = []
    if scenes is None:
        scenes = sorted(p.name for p in root.iterdir()
                        if p.is_dir()) if root.is_dir() else []
    for scene in scenes:
        entries.append(audit_run(root / scene))
    fp_assertion_all = {
        key: bool(entries) and all(
            (e.get("fingerprint_boundary_assertions") or {}).get(key) is True
            for e in entries)
        for key in FP_ASSERTION_KEYS
    }
    five_check = bool(entries) and all(
        e.get("five_check_passed") is True for e in entries)
    return {
        "root": str(root),
        "n_audited": len(entries),
        "scene_names": list(scenes),
        "geometry_clean": all(e.get("geometry_clean") for e in entries)
        if entries else False,
        "texture_clean": all(e.get("texture_clean") for e in entries)
        if entries else False,
        "texture_source_assertions": all(
            (e.get("texture_source_assertions") or {}).get(k) is True
            for e in entries for k in ("four_check_passed",)) if entries else False,
        "fingerprint_boundary_assertions": fp_assertion_all,
        "five_check_passed": five_check,
        "four_check_passed": bool(entries) and all(
            e.get("four_check_passed") is True for e in entries),
        "passed": bool(entries) and all(e.get("five_check_passed") is True
                                        for e in entries),
        "pass_scenes": sum(1 for e in entries if e.get("five_check_passed")),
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
    print(json.dumps({k: result[k] for k in (
        "root", "n_audited", "four_check_passed", "five_check_passed",
        "pass_scenes", "fingerprint_boundary_assertions")}, default=str))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
