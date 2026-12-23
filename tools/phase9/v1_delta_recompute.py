#!/usr/bin/env python3
"""Recompute the Phase 8 baseline v1 delta under the LOCKED Phase 9 convention.

Locked convention (protocol v3): ``delta = full - w/o_both`` (percentage points).
Phase 8's ``final_gate.json`` field ``v1_arm_w_o_both_to_full_delta_pp`` used
``w/o_both - full`` (value -1.111) and is forbidden in Phase 9.

    python3 tools/phase9/v1_delta_recompute.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.phase8.paper_compare import SCENES, aggregate_arm, collect_scene  # noqa: E402
from tools.phase9.final_gate import v1_delta_pp  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p3-root", default="/mnt/E/pixel2sim/runs_p8/p3")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p9/p0/v1_delta_recomputed.json")
    args = parser.parse_args(argv)
    p3 = Path(args.p3_root)
    gt = Path(args.gt_root)
    scenes = [collect_scene(s, p3, gt) for s in SCENES]
    full = aggregate_arm(scenes, "full")
    both = aggregate_arm(scenes, "w_o_both")
    delta = v1_delta_pp(full.get("ppen_v1_mean"), both.get("ppen_v1_mean"))
    per_scene = []
    for scene in SCENES:
        data = next(s for s in scenes if s["scene_id"] == scene)
        f = (data["arms"].get("full") or {}).get("ppen_v1_percent")
        b = (data["arms"].get("w_o_both") or {}).get("ppen_v1_percent")
        per_scene.append({
            "scene": scene,
            "full_ppen_v1_percent": f,
            "w_o_both_ppen_v1_percent": b,
            "delta_full_minus_w_o_both_pp": v1_delta_pp(f, b),
        })
    payload = {
        "convention": "delta = full - w/o_both (pp); paper v1 Table 5: 0.67-45.41 = -44.74",
        "forbidden_old_field": "v1_arm_w_o_both_to_full_delta_pp (Phase 8 sign opposite)",
        "locked_field": "v1_delta_full_minus_w_o_both_pp",
        "full_mean_percent": full.get("ppen_v1_mean"),
        "w_o_both_mean_percent": both.get("ppen_v1_mean"),
        "v1_delta_full_minus_w_o_both_pp": delta,
        "per_scene": per_scene,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"v1 delta (full - w/o_both) = {delta:+.3f} pp; wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
