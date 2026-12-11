#!/usr/bin/env python3
"""Phase 3 P4: compare wallboard vs solid-shell programs on hollow objects.

For each pair of programs (``program_wall.py`` and ``program_solid.py``) this

  1. builds the program into a temp run directory,
  2. exports it and runs the Phase 1 gates,
  3. records the penetrating-pair findings and the single-object P-Pen proxy.

The programs themselves are authoring work (design session); this harness only
runs the mechanical comparison and writes JSON/markdown.

    tools/run.sh python tools/phase3_collider_compare.py \
        --object <object_dir> --wall program_wall.py --solid program_solid.py

Input layout expected for the report:

    /mnt/E/pixel2sim/runs_p3/collider_compare/<object_id>/
        wall/program.py, solid/program.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

PENETRATION_CATEGORIES = {"rest_overlap", "collision", "combined_collision"}


def _penetration_depth(finding: dict) -> float | None:
    for key in ("distance_m", "distance", "depth", "penetration", "penetration_m"):
        value = finding.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def _run_one(program: Path, work: Path) -> dict:
    from p2s.blender_worker.client import build as blender_build
    from p2s.physics_export.export import export_asset
    from p2s.physics_export.validate import validate_asset

    work.mkdir(parents=True, exist_ok=True)
    shutil.copy2(program, work / "program.py")
    try:
        blender_build(work / "program.py", work, timeout=900.0)
        export_asset(work)
        report = validate_asset(work)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    findings = report.get("findings") or []
    penetrating = [f for f in findings if f.get("category") in PENETRATION_CATEGORIES]
    depths = [d for d in (_penetration_depth(f) for f in penetrating) if d is not None]
    return {
        "ok": True,
        "passed": bool(report.get("passed")),
        "penetrating_pairs": len(penetrating),
        "max_penetration": min(depths) if depths else None,
        "geometry_changed": sum(1 for f in findings
                                if f.get("category") == "geometry_changed"),
        "penetrating_findings": penetrating[:50],
        "finding_categories": sorted({f.get("category") for f in findings}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", action="append", default=[],
                        help="object directory containing wall/ and solid/")
    parser.add_argument("--dir", default=None,
                        help="directory with wallboard_<name>.py + solid_<name>.py pairs")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p3/collider_compare.json")
    parser.add_argument("--keep", action="store_true", help="keep temp build dirs")
    args = parser.parse_args(argv)

    pairs: list[tuple[str, Path, Path, Path, Path | None]] = []
    for object_dir in map(Path, args.object):
        pairs.append((object_dir.name, object_dir,
                      object_dir / "wall" / "program.py",
                      object_dir / "solid" / "program.py",
                      object_dir / "convex" / "program.py"))
    if args.dir:
        root = Path(args.dir)
        for wall in sorted(root.glob("wallboard_*.py")):
            name = wall.stem[len("wallboard_"):]
            solid = root / f"solid_{name}.py"
            convex = root / f"convex_{name}.py"
            if solid.exists():
                pairs.append((name, root, wall, solid,
                              convex if convex.exists() else None))
    if not pairs:
        parser.error("no pairs: pass --dir or --object")

    results = []
    for name, source_dir, wall, solid, convex in pairs:
        if not wall.exists() or not solid.exists():
            print(f"missing wall/solid program for {name}", file=sys.stderr)
            return 2
        with tempfile.TemporaryDirectory(prefix="p3_collider_") as tmp:
            root = Path(tmp)
            result = {
                "object": name,
                "wall": _run_one(wall, root / "wall"),
                "solid": _run_one(solid, root / "solid"),
            }
            if convex is not None and convex.exists():
                result["convex"] = _run_one(convex, root / "convex")
            results.append(result)
            if args.keep:
                keep = Path(args.out).parent / "work" / name
                shutil.copytree(root, keep, dirs_exist_ok=True)
        print(f"[collider] {name}: wall="
              f"{results[-1]['wall'].get('penetrating_pairs')} solid="
              f"{results[-1]['solid'].get('penetrating_pairs')} convex="
              f"{results[-1].get('convex', {}).get('penetrating_pairs')} "
              f"penetrating pairs", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
