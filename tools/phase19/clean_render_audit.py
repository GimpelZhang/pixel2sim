#!/usr/bin/env python3
"""Phase 19 clean-render audit: P18 clean audit + P19 mechanism boundary.

Extends the Phase 18 audit (four checks + fingerprint + binding-key +
P18 boundary) with a P19 boundary: mask regeneration / evidence-adaptive /
residual-completion tokens must not enter scene.xml / appearance_params.json
render assets, and the arm tree must be symlink-free.

    python3 tools/phase19/clean_render_audit.py --run-root <dir>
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

from tools.phase18.clean_render_audit import audit_run as _p18_audit_run
from tools.phase18.clean_render_audit import audit_root as _p18_audit_root
from tools.phase17.symlink_guard import find_symlinks

P19_TOKENS = ("mask_regen", "plan_regen", "prompt_regen",
              "evidence_adaptive", "residual_completion")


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
    for tok in P19_TOKENS:
        checks[f"p19_boundary_{tok}_absent"] = (tok not in low
                                                and tok not in blob)
    return checks


def audit_run(run_dir: Path) -> dict[str, Any]:
    entry = _p18_audit_run(run_dir)
    tokens = _scan_tokens(run_dir)
    entry["p19_boundary"] = tokens
    entry["p19_boundary_ok"] = all(tokens.values())
    return entry


def audit_root(root: Path, scenes: list[str] | None = None) -> dict[str, Any]:
    root = Path(root)
    if scenes is None:
        scenes = sorted(p.name for p in root.iterdir()
                        if p.is_dir()) if root.is_dir() else []
    entries = [audit_run(root / scene) for scene in scenes]
    out = _p18_audit_root(root, scenes)
    out["p19_boundary_ok"] = bool(entries) and all(
        e.get("p19_boundary_ok") for e in entries)
    symlinks = find_symlinks(root)
    out["arm_build_symlink_free"] = not symlinks
    out["symlink_hits_sample"] = symlinks[:20]
    out["scenes"] = entries
    out["passed"] = (bool(out.get("passed"))
                     and bool(out.get("p19_boundary_ok"))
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
        "p18_boundary_ok", "p19_boundary_ok", "arm_build_symlink_free",
        "pass_scenes")}, default=str))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
