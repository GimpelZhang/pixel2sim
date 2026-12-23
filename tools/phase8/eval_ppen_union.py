#!/usr/bin/env python3
"""Phase 8 F6① disclosure: P-Pen over the full E.6 state-set union.

``ppen_paper.evaluate_scene(state_mode="all")`` reports ``ppen_percent`` on the
rest state and separately the union of penetrating link pairs across rest +
sweeps + combinations + protocol states. This tool records the union pair-count
P-Pen (``100 * penetrating_pair_count_any / total_link_pairs``) and object-pair
percent for the P3 full baseline (``runs_p8/p3/<scene>/evaluation/
ppen_paper_union.json``) and the P7 final runs (``runs_p8/p7/final/<scene>/
evaluation/ppen_paper_union.json``), so F6① can report rest-primary and
state-union values side by side.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.paper_compare import SCENES  # noqa: E402


def main() -> int:
    from p2s.metrics.ppen_paper import evaluate_scene

    roots = {
        "baseline": Path("/mnt/E/pixel2sim/runs_p8/p3"),
        "final": Path("/mnt/E/pixel2sim/runs_p8/p7/final"),
    }
    rc = 0
    for label, root in roots.items():
        for scene in SCENES:
            xml = root / scene / "scene" / "scene.xml"
            out = root / scene / "evaluation" / "ppen_paper_union.json"
            if not xml.exists():
                print(f"[ppen-union] {label}/{scene}: missing {xml}", flush=True)
                rc = 1
                continue
            started = time.monotonic()
            res = evaluate_scene(xml, state_mode="all")
            rest = res.get("rest") or {}
            total_pairs = int(rest.get("total_link_pairs") or 0)
            union_pairs = int(res.get("penetrating_pair_count_any") or 0)
            total_obj_pairs = int(rest.get("total_object_pairs") or 0)
            pair_objects = set()
            for entry in res.get("penetrating_pairs_any") or []:
                pair_objects.add(tuple(sorted(
                    (str(entry.get("link_a", "")).split("::", 1)[0],
                     str(entry.get("link_b", "")).split("::", 1)[0]))))
            cross_pairs = {p for p in pair_objects if p[0] != p[1]}
            payload = {
                "run": label,
                "scene_id": scene,
                "scene_xml": str(xml),
                "state_mode": "all",
                "rest_ppen_percent": res.get("ppen_percent"),
                "union_ppen_percent": (100.0 * union_pairs / total_pairs
                                       if total_pairs else None),
                "union_penetrating_link_pairs": union_pairs,
                "total_link_pairs": total_pairs,
                "rest_object_pair_percent": res.get("object_pair_percent"),
                "union_object_pair_percent": (
                    100.0 * len(pair_objects) / total_obj_pairs
                    if total_obj_pairs else None),
                "union_cross_object_pairs": len(cross_pairs),
                "penetrating_objects_any": res.get("penetrating_objects_any"),
                "n_states_evaluated": (res.get("states") or {}).get(
                    "states_evaluated"),
                "wall_seconds": round(time.monotonic() - started, 2),
            }
            out.write_text(json.dumps(payload, indent=2, ensure_ascii=False)
                           + "\n", encoding="utf-8")
            print(f"[ppen-union] {label}/{scene}: rest={payload['rest_ppen_percent']:.2f} "
                  f"union={payload['union_ppen_percent']:.2f} "
                  f"pairs {union_pairs}/{total_pairs} "
                  f"({payload['wall_seconds']}s)", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
