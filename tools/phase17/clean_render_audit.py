#!/usr/bin/env python3
"""Phase 17 clean-render audit: Phase 15 five-check wrapper + sixth check.

The Phase 9 four-check + Phase 15 fingerprint-boundary fifth check is kept
byte-identical via ``tools/phase15/clean_render_audit.py``.  Phase 17 adds:

  * Phase 16 mechanism-boundary assertion (P16 tokens absent from render
    assets, kept for continuity);
  * **sixth check — binding key boundary**: identity-binding / recorrespondence
    keys (``identity_binding``, ``binding_score``, ``per_view_binding``,
    ``recorrespondence``) must never enter ``scene.xml``,
    ``appearance_params.json`` or render sidecars.

    python3 tools/phase17/clean_render_audit.py --run-root <dir>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from tools.phase15.clean_render_audit import (
    FP_ASSERTION_KEYS,
    audit_root as _phase15_audit_root,
    audit_run as _phase15_audit_run,
)
from tools.phase17.symlink_guard import find_symlinks

P16_TOKENS = ("camera_correction", "fitted_facts", "measured_box_fallback")
P17_BINDING_TOKENS = ("identity_binding", "binding_score", "per_view_binding",
                      "recorrespondence")


def _scan_tokens(run_dir: Path) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    scene_xml = run_dir / "scene" / "scene.xml"
    text = scene_xml.read_text(encoding="utf-8", errors="ignore") \
        if scene_xml.exists() else ""
    low = text.lower()
    blob = ""
    params = run_dir / "appearance_params.json"
    if params.exists():
        try:
            blob = json.dumps(json.loads(
                params.read_text(encoding="utf-8"))).lower()
        except (OSError, ValueError):
            blob = params.read_text(encoding="utf-8", errors="ignore").lower()
    for tok in P16_TOKENS:
        key = f"{tok}_absent_from_render_assets"
        checks[key] = (tok not in low and tok not in blob)
    for tok in P17_BINDING_TOKENS:
        key = f"binding_key_boundary_{tok}_absent"
        checks[key] = (tok not in low and tok not in blob)
    return checks


def audit_run(run_dir: Path) -> dict[str, Any]:
    entry = _phase15_audit_run(run_dir)
    tokens = _scan_tokens(run_dir)
    entry["p16_mechanism_boundary"] = {k: v for k, v in tokens.items()
                                       if not k.startswith("binding_key")}
    entry["p16_boundary_ok"] = all(
        v for k, v in tokens.items() if not k.startswith("binding_key"))
    entry["p17_binding_key_boundary"] = {k: v for k, v in tokens.items()
                                         if k.startswith("binding_key")}
    entry["sixth_check_binding_key_boundary_ok"] = all(
        v for k, v in tokens.items() if k.startswith("binding_key"))
    return entry


def audit_root(root: Path, scenes: list[str] | None = None) -> dict[str, Any]:
    root = Path(root)
    if scenes is None:
        scenes = sorted(p.name for p in root.iterdir()
                        if p.is_dir()) if root.is_dir() else []
    entries = [audit_run(root / scene) for scene in scenes]
    out = _phase15_audit_root(root, scenes)
    out["p16_boundary_ok"] = bool(entries) and all(
        e.get("p16_boundary_ok") for e in entries)
    out["sixth_check_binding_key_boundary_ok"] = bool(entries) and all(
        e.get("sixth_check_binding_key_boundary_ok") for e in entries)
    symlinks = find_symlinks(root)
    out["arm_build_symlink_free"] = not symlinks
    out["symlink_hits_sample"] = symlinks[:20]
    out["scenes"] = entries
    out["passed"] = (bool(out.get("passed")) and bool(out.get("p16_boundary_ok"))
                     and bool(out.get("sixth_check_binding_key_boundary_ok"))
                     and bool(out.get("arm_build_symlink_free")))
    return out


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
        "p16_boundary_ok", "sixth_check_binding_key_boundary_ok",
        "arm_build_symlink_free", "pass_scenes",
        "fingerprint_boundary_assertions")}, default=str))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
