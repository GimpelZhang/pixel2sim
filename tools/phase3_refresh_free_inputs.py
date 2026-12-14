#!/usr/bin/env python3
"""Refresh the free objects' observations after a scene re-render.

The renderer now makes the injected free objects visible and writes their spawn
metadata to ``<scene_dir>/free_objects.json``.  This tool copies the new RGB
views into each free object's ``observations/`` and drops the stale depth/facts
so the colour-seeded measurement runs against the new renders.

    tools/run.sh python tools/phase3_refresh_free_inputs.py \
        --scene-dir /mnt/E/pixel2sim/scenes_p3/<scene> \
        --run-dir /mnt/E/pixel2sim/runs_p3/<run>/<scene>
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene-dir", required=True)
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args(argv)

    scene_dir = Path(args.scene_dir)
    run_dir = Path(args.run_dir)
    spawn = json.loads((scene_dir / "free_objects.json").read_text(encoding="utf-8"))
    declared = json.loads((run_dir / "scene" / "free_objects.json")
                          .read_text(encoding="utf-8"))["free_objects"]
    # Render aliases are p3_free_box / p3_free_cylinder; the planner names the
    # same two objects counter_box / counter_cylinder.
    alias = {}
    for spec in spawn.get("free_objects") or []:
        kind = "box" if spec["type"] == "box" else "cylinder"
        match = next((oid for oid in declared
                      if kind in oid or (kind == "cylinder"
                                         and any(w in oid for w in ("pot", "cup")))),
                     None)
        if match:
            alias[spec["name"]] = match
    if len(alias) != 2:
        raise SystemExit(f"could not map render free objects to run objects: {alias}")

    images = sorted((scene_dir / "rgb").glob("*.png"))
    for render_name, object_id in sorted(alias.items()):
        object_dir = run_dir / "objects" / object_id
        if not object_dir.is_dir():
            print(f"[refresh] missing object dir {object_dir}", file=sys.stderr)
            continue
        observations = object_dir / "observations"
        observations.mkdir(parents=True, exist_ok=True)
        for image in images:
            shutil.copy2(image, observations / image.name)
        # The old object cameras were adjusted for a 307 px region crop; the
        # refreshed observations are full 512 px frames, so use the scene K.
        shutil.copy2(scene_dir / "cameras.json", object_dir / "cameras.json")
        evidence = object_dir / "evidence"
        for pattern in ("depth/*.npy", "mask/*.npy"):
            for path in evidence.glob(pattern):
                path.unlink()
        for stale in ("facts.json", "fit.json", "program.py", "spec.json",
                      "object.xml", "report.json", "object.urdf", "result.json"):
            path = object_dir / stale
            if path.exists():
                path.unlink()
        print(f"[refresh] {object_id} <- {render_name} "
              f"({len(images)} views)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
