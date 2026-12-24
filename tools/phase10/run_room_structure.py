#!/usr/bin/env python3
"""Phase 10 P2: extract parametric room structure and inject into clean runs.

For each of the 9 scenes: clone the frozen Phase 9 clean appearance run
(``runs_p9/p4``), fit floor / walls / counters from runtime depth through the
estimated cameras (GT-free), inject parametric box structure bodies into
``scene/scene.xml`` (visual group 2 + collision group 3, no observation
textures / backdrops), and write ``scene/structure_manifest.json``.

    tools/run.sh python tools/phase10/run_room_structure.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENES = [
    "robocasa_layout02_style01",
    "robocasa_layout03_style01",
    "robocasa_layout04_style03",
    "robocasa_layout05_style05",
    "robocasa_layout06_style01",
    "robocasa_layout07_style07",
    "robocasa_layout08_style01",
    "robocasa_layout09_style09",
    "robocasa_layout10_style01",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p9/p4")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p10/p2")
    parser.add_argument("--scenes", default=",".join(SCENES))
    args = parser.parse_args(argv)
    from p2s.scene.placement_refine import copy_run_hardlink
    from p2s.scene.room_structure import (extract_room_structure,
                                          inject_structure,
                                          write_structure_manifest)

    src_root, p2_root, out_root = Path(args.src_root), Path(args.p2_root), Path(args.out_root)
    summary = {"stage": "phase10_p2_room_structure",
               "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               "src_root": str(src_root), "out_root": str(out_root),
               "scenes": {}}
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        src_run = src_root / scene
        out_run = out_root / scene
        copy_run_hardlink(src_run, out_run)
        p2_dir = p2_root / scene
        cameras = json.loads((p2_dir / "runtime_input" / "cameras.json")
                             .read_text(encoding="utf-8"))
        depth_dir = p2_dir / "runtime_input" / "depth"
        depths = {p.stem: np.load(p) for p in sorted(depth_dir.glob("*.npy"))}
        structure = extract_room_structure(scene, cameras, depths)
        injection = inject_structure(out_run / "scene" / "scene.xml",
                                     structure["entities"])
        structure["injection"] = injection
        write_structure_manifest(out_run / "scene" / "structure_manifest.json",
                                 structure)
        summary["scenes"][scene] = {
            "present": structure["present"],
            "n_entities": len(structure["entities"]),
            "structure_area": structure["structure_area"],
            "kinds": sorted({e["kind"] for e in structure["entities"]}),
            "entity_summary": [
                {"id": e["id"], "kind": e["kind"],
                 "surface_area": e["surface_area"],
                 "size": e["size"]} for e in structure["entities"]],
        }
        print(f"[p2-structure] {scene}: present={structure['present']} "
              f"area={structure['structure_area']:.2f}", flush=True)
    out_path = out_root / "room_structure_run_summary.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    print(f"[p2-structure] WROTE {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
