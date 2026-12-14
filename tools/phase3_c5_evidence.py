#!/usr/bin/env python3
"""Re-export the five C5 scenes and collect the P-Pen evidence table."""

import json
from pathlib import Path

from p2s.scene.assembly import export_scene

RUNS = [
    "/mnt/E/pixel2sim/runs_p3/p8_scene_relax/robocasa_layout02_style01",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout04_style03",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax4/robocasa_layout05_style05",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout07_style07",
    "/mnt/E/pixel2sim/runs_p3/p8_scenes_relax79/robocasa_layout09_style09",
]
SCENES = Path("/mnt/E/pixel2sim/scenes_p3")

out = {}
for run_dir in RUNS:
    run = Path(run_dir)
    report = export_scene(run)
    scan = report["scan"]
    declared = json.loads((run / "scene" / "free_objects.json")
                          .read_text(encoding="utf-8"))["free_objects"]
    present = [o["object_id"] for o in report.get("objects", [])]
    free_present = [oid for oid in declared if oid in present]
    render_meta = {}
    meta_path = SCENES / run.name / "free_objects.json"
    if meta_path.exists():
        render_meta = json.loads(meta_path.read_text(encoding="utf-8"))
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
    # Tightened C5 criterion (2026-12-14): P-Pen <3% with checked pairs, and
    # no single penetration deeper than 5 cm (a percentage can hide a metre).
    limit = float(scan.get("max_penetration_limit_m", 0.05))
    out[run_dir]["max_penetration_limit_m"] = limit
    out[run_dir]["pass_evidence"] = bool(
        report["passed"] and scan["checked_pairs"] > 0
        and len(free_present) >= 1
        and abs(scan["max_penetration_m"]) <= limit)
    out[run_dir]["exempt_list"] = scan.get("exempt_list", [])
    out[run_dir]["details"] = scan.get("details", [])
    print(json.dumps({run.name: {k: v for k, v in out[run_dir].items()
                                 if k not in ("exempt_list", "details")}},
                     ensure_ascii=False), flush=True)

Path("/mnt/E/pixel2sim/runs_p3/c5_evidence.json").write_text(
    json.dumps(out, indent=2, ensure_ascii=False) + "\n")
print("WROTE /mnt/E/pixel2sim/runs_p3/c5_evidence.json")
