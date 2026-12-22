#!/usr/bin/env python3
"""Phase 8 P0: recompute P-Pen under the legacy and declared-exemption views.

For each of the five in-repo synthetic scenes (read-only legacy evidence under
``runs_p4/hybrid/hybrid_final``) this tool re-evaluates the exported
``scene/scene.xml`` with the existing unified scanner and reports:

  * legacy fields exactly as before (``ppen_percent``, ``ppen_percent_checked``,
    ``ppen_percent_no_exempt``, ``max_penetration_m`` ...): the historical C5
    inputs MUST reproduce the stored ``scene_report.json`` numbers;
  * the new independent declared-exemption fields
    (``ppen_percent_declared``, ``checked_pairs_declared`` ...): only pairs
    explicitly declared in ``scene/contact_declarations.json`` or
    ``scene/plan.json:contact_exempt`` are exempt; with no declarations this
    equals the no-exemption control;
  * a cross-check that the legacy numbers match the stored report.

Output goes under the Phase 8 run root; legacy run directories are never
written.

    tools/run.sh python tools/phase8/ppen_recompute.py \
        --runs /mnt/E/pixel2sim/runs_p4/hybrid/hybrid_final \
        --out /mnt/E/pixel2sim/runs_p8/p0/ppen_declared_recompute.json
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p4/hybrid/hybrid_final")
DEFAULT_OUT = Path("/mnt/E/pixel2sim/runs_p8/p0/ppen_declared_recompute.json")
LEGACY_KEYS = [
    "ppen_percent", "ppen_percent_checked", "ppen_percent_no_exempt",
    "penetrating_pairs", "penetrating_pairs_no_exempt", "total_pairs",
    "checked_pairs", "exempt_pairs", "max_penetration_m",
    "max_penetration_all_m",
]
DECLARED_KEYS = [
    "ppen_percent_declared", "penetrating_pairs_declared",
    "checked_pairs_declared", "declared_exempt_pairs",
    "max_penetration_declared_m",
]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) or {}


def recompute_scene(run_dir: Path) -> dict[str, Any]:
    from p2s.scene.assembly import (_fixture_exemptions,
                                    _load_contact_declarations,
                                    _load_free_objects)
    from p2s.scene.scan import scene_scan

    xml = run_dir / "scene" / "scene.xml"
    objects_dir = run_dir / "objects"
    included = sorted(p.name for p in objects_dir.iterdir()
                      if p.is_dir() and (p / "object.xml").exists()) \
        if objects_dir.is_dir() else []
    free = _load_free_objects(run_dir, included)
    declarations = _load_contact_declarations(run_dir)
    legacy = _fixture_exemptions(included, free)
    declared = _fixture_exemptions(included, free, declared=declarations)
    scan = scene_scan(xml, gates=None, exempt_objects=legacy,
                      free_objects=free,
                      declared_exempt_objects=declared)
    stored_path = run_dir / "scene" / "scene_report.json"
    stored = _read_json(stored_path).get("scan", {}) if stored_path.exists() else {}
    legacy_match = {
        key: (stored.get(key) == scan.get(key)) if key in stored else None
        for key in LEGACY_KEYS
    }
    return {
        "scene_id": run_dir.name,
        "run_dir": str(run_dir),
        "included_objects": included,
        "free_objects": sorted(free),
        "declarations": declarations,
        "declared_exempt_pairs": sorted(
            [" | ".join(sorted(pair)) for pair in declared]),
        "legacy": {key: scan.get(key) for key in LEGACY_KEYS},
        "declared": {key: scan.get(key) for key in DECLARED_KEYS},
        "legacy_matches_stored": legacy_match,
        "legacy_all_match": all(v is not False for v in legacy_match.values()),
        "declared_equals_no_exempt_when_undeclared": (
            (not declared) and
            abs(float(scan.get("ppen_percent_declared") or 0.0)
                - float(scan.get("ppen_percent_no_exempt") or 0.0)) < 1e-9 and
            abs(float(scan.get("max_penetration_declared_m") or 0.0)
                - float(scan.get("max_penetration_all_m") or 0.0)) < 1e-9),
        "exempt_by_reason": scan.get("exempt_by_reason"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", default=str(DEFAULT_RUNS))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)

    runs_root = Path(args.runs)
    scenes = sorted(p for p in runs_root.iterdir()
                    if p.is_dir() and (p / "scene" / "scene.xml").exists())
    results = [recompute_scene(path) for path in scenes]
    payload = {
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "runs_root": str(runs_root),
        "scenes": results,
        "summary": {
            "n_scenes": len(results),
            "legacy_all_match": all(item["legacy_all_match"] for item in results),
            "declared_ppen_percent": {
                item["scene_id"]: item["declared"]["ppen_percent_declared"]
                for item in results},
            "legacy_ppen_percent": {
                item["scene_id"]: item["legacy"]["ppen_percent"]
                for item in results},
            "no_exempt_ppen_percent": {
                item["scene_id"]: item["legacy"]["ppen_percent_no_exempt"]
                for item in results},
        },
        "tool": "tools/phase8/ppen_recompute.py",
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(json.dumps(payload["summary"], indent=2, ensure_ascii=False))
    print(f"WROTE {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
