#!/usr/bin/env python3
"""Phase 8 F6① alignment: evaluate P3 full-arm baseline P-Pen with the full
state-set union (``state_mode="all"``), the same definition used for the P7
final runs, so the paired F6① comparison uses identical state semantics.

Writes ``runs_p8/p3/<scene>/evaluation/ppen_paper_all.json``.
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

    root = Path("/mnt/E/pixel2sim/runs_p8/p3")
    rc = 0
    for scene in SCENES:
        xml = root / scene / "scene" / "scene.xml"
        out = root / scene / "evaluation" / "ppen_paper_all.json"
        if not xml.exists():
            print(f"[ppen-all] {scene}: missing {xml}", flush=True)
            rc = 1
            continue
        started = time.monotonic()
        res = evaluate_scene(xml, state_mode="all")
        payload = {
            "scene_id": scene,
            "scene_xml": str(xml),
            "state_mode": "all",
            "ppen_percent": res.get("ppen_percent"),
            "object_pair_percent": res.get("object_pair_percent"),
            "penetrating_objects_rest": res.get("penetrating_objects_rest"),
            "penetrating_objects_any": res.get("penetrating_objects_any"),
            "n_state_samples": len(res.get("states") or []),
            "wall_seconds": round(time.monotonic() - started, 2),
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        print(f"[ppen-all] {scene}: ppen={payload['ppen_percent']:.2f} "
              f"objpair={payload['object_pair_percent']:.2f} "
              f"states={payload['n_state_samples']} "
              f"({payload['wall_seconds']}s)", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
