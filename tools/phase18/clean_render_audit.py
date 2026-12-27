#!/usr/bin/env python3
"""Phase 18 clean-render audit: phase15 five-check + sixth check + P18 boundary.

Extends the Phase 17 audit (four checks + fingerprint boundary + binding-key
boundary) with a Phase 18 boundary: reconstruction/facts/program-from-geometry
tokens must not enter scene.xml / appearance_params.json render assets, and the
arm tree must be symlink-free.

    python3 tools/phase18/clean_render_audit.py --run-root <dir>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase17.clean_render_audit import audit_run as _p17_audit_run
from tools.phase17.clean_render_audit import audit_root as _p17_audit_root
from tools.phase17.symlink_guard import find_symlinks

P18_TOKENS = ("reconstruction", "instance_fusion", "facts_from_geometry",
              "program_from_geometry", "pre_cap_completion")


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
    for tok in P18_TOKENS:
        checks[f"p18_boundary_{tok}_absent"] = (tok not in low
                                                and tok not in blob)
    return checks


def audit_run(run_dir: Path) -> dict[str, Any]:
    entry = _p17_audit_run(run_dir)
    tokens = _scan_tokens(run_dir)
    entry["p18_boundary"] = tokens
    entry["p18_boundary_ok"] = all(tokens.values())
    return entry


def audit_root(root: Path, scenes: list[str] | None = None) -> dict[str, Any]:
    root = Path(root)
    if scenes is None:
        scenes = sorted(p.name for p in root.iterdir()
                        if p.is_dir()) if root.is_dir() else []
    entries = [audit_run(root / scene) for scene in scenes]
    out = _p17_audit_root(root, scenes)
    out["p18_boundary_ok"] = bool(entries) and all(
        e.get("p18_boundary_ok") for e in entries)
    symlinks = find_symlinks(root)
    out["arm_build_symlink_free"] = not symlinks
    out["symlink_hits_sample"] = symlinks[:20]
    out["scenes"] = entries
    out["passed"] = (bool(out.get("passed"))
                     and bool(out.get("p18_boundary_ok"))
                     and not symlinks)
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
    print(json.dumps({k: result.get(k) for k in (
        "root", "n_audited", "four_check_passed", "five_check_passed",
        "p16_boundary_ok", "sixth_check_binding_key_boundary_ok",
        "p18_boundary_ok", "arm_build_symlink_free", "pass_scenes")},
        default=str))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
