#!/usr/bin/env python3
"""Re-measure the two synthetic free objects with the colour-seeded fallback.

    tools/run.sh python tools/phase3_free_measure.py \
        --run-dir /mnt/E/pixel2sim/runs_p3/<run>/<scene>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args(argv)

    from p2s.measurement.color_seed import free_object_color
    from p2s.mcp_server.backend import RealBackend

    run_dir = Path(args.run_dir)
    plan = json.loads((run_dir / "scene" / "plan.json").read_text(encoding="utf-8"))
    declared: set[str] = set()
    meta_path = run_dir / "scene" / "free_objects.json"
    if meta_path.exists():
        declared = set(json.loads(meta_path.read_text(encoding="utf-8"))
                       .get("free_objects") or [])
    free = {str(entry["object_id"]): entry for entry in plan.get("objects", [])
            if entry.get("free") or str(entry["object_id"]).startswith("p3_free")
            or str(entry["object_id"]) in declared}
    backend = RealBackend()
    for object_id, entry in sorted(free.items()):
        object_dir = run_dir / "objects" / object_id
        if not (object_dir / "evidence" / "depth").is_dir():
            print(f"[free] {object_id}: no depth evidence", flush=True)
            continue
        color = free_object_color(entry.get("category"), object_id)
        if color is None:
            print(f"[free] {object_id}: no colour prior for category "
                  f"{entry.get('category')!r}", flush=True)
            continue
        try:
            facts = backend.measure_free_object(
                object_dir, object_dir / "evidence", color=color)
        except Exception as exc:
            print(f"[free] {object_id}: FAILED {type(exc).__name__}: {exc}",
                  flush=True)
            continue
        print(json.dumps({"object_id": object_id,
                          "method": facts["source"]["method"],
                          "bbox": facts["bbox"],
                          "views": facts.get("views")},
                         ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
