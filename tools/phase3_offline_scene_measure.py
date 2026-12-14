#!/usr/bin/env python3
"""Offline: apply host measurement/export safeguards to an existing scene run.

Used to validate the fixture depth-region fallback without re-running the LLM:

    tools/run.sh python tools/phase3_offline_scene_measure.py \
        --run-dir /mnt/E/pixel2sim/runs_p3/<run>/<scene> \
        --scene-dir /mnt/E/pixel2sim/scenes_p3/<scene>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


class _Dummy:
    pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--scene-dir", required=True)
    parser.add_argument("--remeasure-fallback", action="store_true",
                        help="drop stale depth-region facts so they are "
                             "re-measured with the local-cluster fallback")
    args = parser.parse_args(argv)

    from p2s.agents.scene_coordinator import SceneCoordinator
    from p2s.scene.assembly import export_scene

    run_dir = Path(args.run_dir)
    if args.remeasure_fallback:
        stale = ("facts.json", "fit.json", "program.py", "spec.json",
                 "object.xml", "report.json")
        for obj in sorted((run_dir / "objects").iterdir()):
            facts_path = obj / "facts.json"
            if not obj.is_dir() or not facts_path.exists():
                continue
            try:
                facts = json.loads(facts_path.read_text(encoding="utf-8")) or {}
            except ValueError:
                continue
            if (facts.get("source") or {}).get("method") != "depth_region_box":
                continue
            print(f"[offline] re-measuring stale fallback {obj.name}", flush=True)
            for name in stale:
                path = obj / name
                if path.exists():
                    path.unlink()
    coordinator = SceneCoordinator(run_dir, Path(args.scene_dir),
                                   client=_Dummy(), max_rounds=1)
    for obj in sorted((run_dir / "objects").iterdir()):
        if not obj.is_dir():
            continue
        print(f"[offline] {obj.name}", flush=True)
        coordinator._ensure_exported(obj)
        coordinator._ensure_pose(obj)
    report = export_scene(run_dir)
    print(json.dumps({
        "passed": report["passed"],
        "ppen_percent": report["scan"]["ppen_percent"],
        "ppen_pairs": report["scan"]["penetrating_pairs"],
        "total_pairs": report["scan"]["total_pairs"],
        "exempt_pairs": report["scan"].get("exempt_pairs"),
        "objects": [o["object_id"] for o in report["objects"]],
        "details": report["scan"]["details"][:10],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
