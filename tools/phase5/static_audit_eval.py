#!/usr/bin/env python3
"""Phase 5 P3/E4: static audit evaluation on the five delivered scenes.

Runs both paper A.2.3 static checks (silhouette width along the nearest wall,
edge readings) on the scene runs and writes a combined report.  Only objects
that have observed SAM masks in their evidence directory contribute; objects
without masks are reported as skipped without fabricating readings.

    tools/run.sh python tools/phase5/static_audit_eval.py \
        --out /mnt/E/pixel2sim/runs_p5/static_audit/audit_eval.json
"""

from __future__ import annotations

import os as _os
_os.environ.setdefault("MUJOCO_GL", "egl")

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
SCENE_ROOT = DATA_ROOT / "scenes_p3"
SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout07_style07",
    "robocasa_layout09_style09",
]
RUN_SETS = {
    "phase4_hybrid_final": {
        scene: DATA_ROOT / "runs_p4" / "hybrid" / "hybrid_final" / scene
        for scene in SCENES
    },
    "phase3_delivered": {
        "robocasa_layout02_style01": DATA_ROOT / "runs_p3" / "p8_scene_relax" / "robocasa_layout02_style01",
        "robocasa_layout04_style03": DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout04_style03",
        "robocasa_layout05_style05": DATA_ROOT / "runs_p3" / "p8_scenes_relax4" / "robocasa_layout05_style05",
        "robocasa_layout07_style07": DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout07_style07",
        "robocasa_layout09_style09": DATA_ROOT / "runs_p3" / "p8_scenes_relax79" / "robocasa_layout09_style09",
    },
}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "static_audit"
                                             / "audit_eval.json"))
    parser.add_argument("--run-set", default="phase3_delivered",
                        choices=sorted(RUN_SETS))
    args = parser.parse_args(argv)
    from p2s.scene_loop.static_audit import edge_readings_audit, silhouette_audit

    results = []
    for scene in SCENES:
        run_dir = RUN_SETS[args.run_set][scene]
        scene_input = SCENE_ROOT / scene
        row: dict[str, Any] = {"scene_id": scene, "run_dir": str(run_dir),
                              "error": None}
        try:
            silhouette = silhouette_audit(run_dir, scene_input)
            edges = edge_readings_audit(run_dir, scene_input)
            row["silhouette"] = {
                "issues": len(silhouette.get("issues") or []),
                "entries": silhouette.get("entries") or [],
                "objects_flagged": sorted({e["object_id"] for e in
                                           silhouette.get("issues") or []}),
            }
            row["edge_readings"] = {
                "issues": len(edges.get("issues") or []),
                "entries": [entry for entry in (edges.get("entries") or [])
                            if "checked" in entry],
                "objects_flagged": sorted({e["object_id"] for e in
                                           edges.get("issues") or []}),
            }
            print(f"[static_audit] {scene}: silhouette={row['silhouette']['issues']} "
                  f"edge={row['edge_readings']['issues']}", flush=True)
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
            print(f"[static_audit] {scene}: error {row['error']}", flush=True)
        results.append(row)
    payload = {"schema_version": 1, "run_set": args.run_set,
               "scenes": results}
    _write_json(Path(args.out), payload)
    return 0 if all(not r.get("error") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
