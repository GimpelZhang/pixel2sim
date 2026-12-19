#!/usr/bin/env python3
"""Phase 7 P3: deterministic replay of the repair pipeline on Phase 6 v2.

Copies the sealed YCB-Video v2 real-photo scenes (``runs_p6/p3/ycb/ycb_v2``)
into a Phase 7 root and applies ``penetration_repair.repair_scene`` (no Agent
model calls).  Reports before/after P-Pen%, max penetration and the unified C5
predicate from the same ``scene_scan``.

    tools/run.sh python tools/phase7/penetration_replay.py \
        --src-root /mnt/E/pixel2sim/runs_p6/p3/ycb/ycb_v2 \
        --out-root /mnt/E/pixel2sim/runs_p7/p3/ycb_v2_replay
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
DATA_ROOT = Path("/mnt/E/pixel2sim")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root",
                        default=str(DATA_ROOT / "runs_p6" / "p3" / "ycb" / "ycb_v2"))
    parser.add_argument("--out-root",
                        default=str(DATA_ROOT / "runs_p7" / "p3" / "ycb_v2_replay"))
    parser.add_argument("--scenes", default=None)
    parser.add_argument("--report", default=None)
    args = parser.parse_args(argv)
    from p2s.io.legacy_guard import assert_writable, write_json
    from p2s.metrics.c5 import c5_from_scan
    from p2s.scene.penetration_repair import load_config, repair_scene
    from p2s.scene.scan import scene_scan

    src_root = Path(args.src_root)
    out_root = assert_writable(Path(args.out_root))
    out_root.mkdir(parents=True, exist_ok=True)
    scenes = ([s.strip() for s in args.scenes.split(",")] if args.scenes else
              sorted(p.name for p in src_root.iterdir()
                     if p.is_dir() and (p / "scene" / "scene.xml").exists()))
    rows = []
    for scene in scenes:
        source = src_root / scene
        target = out_root / scene
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(
            "_frame_check.xml", "traces"))
        before_xml = target / "scene" / "scene.xml"
        before_scan = scene_scan(before_xml)
        before_interaction_path = target / "scene" / "interaction_report.json"
        before_interaction = {}
        if before_interaction_path.exists():
            try:
                before_interaction = json.loads(
                    before_interaction_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                before_interaction = {}
        result = repair_scene(target, load_config(), apply=True)
        after_scan = scene_scan(target / "scene" / "scene.xml")
        after_interaction = {}
        after_interaction_path = target / "scene" / "interaction_report.json"
        if after_interaction_path.exists():
            try:
                after_interaction = json.loads(
                    after_interaction_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                after_interaction = {}
        row = {
            "scene_id": scene,
            "run_dir": str(target),
            "before": {
                "ppen_percent": before_scan.get("ppen_percent"),
                "checked_pairs": before_scan.get("checked_pairs"),
                "penetrating_pairs": before_scan.get("penetrating_pairs"),
                "max_penetration_m": before_scan.get("max_penetration_m"),
                "c5_unified": c5_from_scan(before_scan, before_interaction),
            },
            "after": {
                "ppen_percent": after_scan.get("ppen_percent"),
                "checked_pairs": after_scan.get("checked_pairs"),
                "penetrating_pairs": after_scan.get("penetrating_pairs"),
                "max_penetration_m": after_scan.get("max_penetration_m"),
                "c5_unified": c5_from_scan(after_scan, after_interaction),
            },
            "duplicates": {
                "actions": result["duplicates"]["actions"],
                "issues": result["duplicates"]["issues"],
            },
            "repair": {
                "adjustments": len(result["repair"]["adjustments"]),
                "issues": result["repair"]["issues"],
                "untrusted_objects": result["repair"]["untrusted_objects"],
            },
        }
        rows.append(row)
        print(f"[replay] {scene}: P-Pen {row['before']['ppen_percent']} -> "
              f"{row['after']['ppen_percent']} "
              f"maxpen {row['before']['max_penetration_m']} -> "
              f"{row['after']['max_penetration_m']} "
              f"adjust={row['repair']['adjustments']} "
              f"dup_actions={len(row['duplicates']['actions'])}", flush=True)
    payload = {
        "schema_version": 1,
        "source_root": str(src_root),
        "output_root": str(out_root),
        "model_calls": 0,
        "scenes": rows,
    }
    report = Path(args.report) if args.report else out_root / "replay_report.json"
    write_json(report, payload)
    print(json.dumps({"scenes": len(rows), "report": str(report)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
