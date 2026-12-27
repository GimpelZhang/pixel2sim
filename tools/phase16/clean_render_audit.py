#!/usr/bin/env python3
"""Phase 16 clean-render audit: wraps the Phase 15 five-check audit.

The Phase 9 four-check + Phase 15 fingerprint-boundary fifth check is kept
byte-identical (``tools/phase15/clean_render_audit.py``; Phase 8-15 frozen
manifests stay valid).  Phase 16 adds the mechanism-boundary assertion:

  * observation pixels / fitted camera corrections never enter the render
    texture/material pipeline: ``fitted_facts.json`` / ``runtime_input``
    revisions are geometry-side only, and ``camera_corrections`` must not be
    present in scene.xml or appearance params.

    python3 tools/phase16/clean_render_audit.py --run-root <dir>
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

P16_TOKENS = ("camera_correction", "fitted_facts", "measured_box_fallback")


def _scan_tokens(run_dir: Path) -> dict[str, bool]:
    """Assert no Phase 16 mechanism token leaked into render assets."""
    checks = {f"{tok}_absent_from_scene_xml": True for tok in P16_TOKENS}
    scene_xml = run_dir / "scene" / "scene.xml"
    text = scene_xml.read_text(encoding="utf-8", errors="ignore") \
        if scene_xml.exists() else ""
    low = text.lower()
    for tok in P16_TOKENS:
        if tok in low:
            checks[f"{tok}_absent_from_scene_xml"] = False
    params = run_dir / "appearance_params.json"
    if params.exists():
        try:
            doc = json.loads(params.read_text(encoding="utf-8"))
            blob = json.dumps(doc).lower()
            for tok in P16_TOKENS:
                if tok in blob:
                    checks[f"{tok}_absent_from_scene_xml"] = False
        except (OSError, ValueError):
            pass
    return checks


def audit_run(run_dir: Path) -> dict[str, Any]:
    entry = _phase15_audit_run(run_dir)
    p16 = _scan_tokens(run_dir)
    entry["p16_mechanism_boundary"] = p16
    entry["p16_boundary_ok"] = all(p16.values())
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
    out["scenes"] = entries
    out["passed"] = bool(out.get("passed")) and bool(out.get("p16_boundary_ok"))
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
        "p16_boundary_ok", "pass_scenes",
        "fingerprint_boundary_assertions")}, default=str))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
