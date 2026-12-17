#!/usr/bin/env python3
"""Re-export the five C5 scenes and collect the P-Pen evidence table.

Phase 7 P1: parameterised (``--runs`` / ``--out`` / ``--scenes-root``);
re-exporting writes inside the run directory, so sealed Phase 3-6 evidence
roots require an explicit ``--allow-legacy-write`` (never used in Phase 7).
The unified C5 predicate (``p2s.metrics.c5``) is applied alongside the
evidence flags.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

RUNS = [
    "/mnt/E/pixel2sim/runs_p3/p8_scene_relax/robocasa_layout02_style01",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout04_style03",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout05_style05",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout07_style07",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout09_style09",
]
DEFAULT_OUT = "/mnt/E/pixel2sim/runs_p7/p1/c5_evidence.json"
DEFAULT_SCENES = Path("/mnt/E/pixel2sim/scenes_p3")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", default=",".join(RUNS))
    parser.add_argument("--scenes-root", default=str(DEFAULT_SCENES))
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--allow-legacy-write", action="store_true")
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import assert_writable, is_legacy_path, write_json
    from p2s.metrics.c5 import c5_details
    from p2s.scene.assembly import export_scene

    scenes_root = Path(args.scenes_root)
    run_dirs = [item.strip() for item in args.runs.split(",") if item.strip()]
    for run_dir in run_dirs:
        assert_writable(Path(run_dir), allow_legacy=args.allow_legacy_write)
    assert_writable(Path(args.out), allow_legacy=args.allow_legacy_write)
    out = {}
    for run_dir in run_dirs:
        run = Path(run_dir)
        report = export_scene(run)
        scan = report["scan"]
        declared = json.loads((run / "scene" / "free_objects.json")
                              .read_text(encoding="utf-8"))["free_objects"]
        present = [o["object_id"] for o in report.get("objects", [])]
        free_present = [oid for oid in declared if oid in present]
        render_meta = {}
        meta_path = scenes_root / run.name / "free_objects.json"
        if meta_path.exists():
            render_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        interaction_path = run / "scene" / "interaction_report.json"
        interaction = (json.loads(interaction_path.read_text(encoding="utf-8"))
                       if interaction_path.exists() else None)
        out[run_dir] = {k: scan.get(k) for k in (
            "total_pairs", "exempt_pairs", "checked_pairs", "penetrating_pairs",
            "penetrating_pairs_no_exempt", "ppen_percent", "ppen_percent_checked",
            "ppen_percent_no_exempt", "exempt_by_reason", "max_penetration_m",
            "max_penetration_all_m", "tol_m")}
        out[run_dir]["passed"] = report["passed"]
        out[run_dir]["objects"] = present
        out[run_dir]["free_declared"] = declared
        out[run_dir]["free_present"] = free_present
        out[run_dir]["render_visibility"] = {
            item["name"]: item.get("views_over_200px")
            for item in render_meta.get("free_objects", [])}
        # Unified C5 predicate (Phase 7 P1); evidence flags kept separately.
        c5 = c5_details(scan, interaction)
        out[run_dir]["c5"] = c5
        out[run_dir]["pass_evidence"] = bool(
            c5["ok"] and report["passed"]
            and len(free_present) >= 1)
        out[run_dir]["exempt_list"] = scan.get("exempt_list", [])
        out[run_dir]["details"] = scan.get("details", [])
        print(json.dumps({run.name: {k: v for k, v in out[run_dir].items()
                                     if k not in ("exempt_list", "details")}},
                         ensure_ascii=False), flush=True)
    write_json(Path(args.out), out, allow_legacy=args.allow_legacy_write)
    print(f"WROTE {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
