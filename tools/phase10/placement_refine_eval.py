#!/usr/bin/env python3
"""Phase 10 P1: evaluate refined placement runs (primary instrument)."""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any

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
    parser.add_argument("--run-root", default="/mnt/E/pixel2sim/runs_p10/p1")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--gt-root", default="/mnt/E/pixel2sim/scenes_p8/_gt")
    parser.add_argument("--out", default=None)
    parser.add_argument("--label", default="p1_refined")
    args = parser.parse_args(argv)
    from tools.phase10.recompute_baseline import evaluate_scene

    run_root = Path(args.run_root)
    p2_root = Path(args.p2_root)
    gt_root = Path(args.gt_root)
    cache_dir = Path("/mnt/E/pixel2sim/runs_p10/p0/alignment_cache")
    rows = []
    for scene in SCENES:
        try:
            res = evaluate_scene(
                scene, run_dir=run_root / scene, p2_dir=p2_root / scene,
                gt_dir=gt_root / scene, alignment_method="umeyama",
                assignment_version="semantic_v2", cache_dir=cache_dir)
        except Exception as exc:
            res = {"scene_id": scene, "error": f"{type(exc).__name__}: {exc}"}
        rows.append(res)
        print(f"[p1-eval] {scene}: obj={res.get('obj_at_25')} "
              f"pair={res.get('pair_at_10cm')} ocd={res.get('ocd_cm')} "
              f"err={res.get('error')}", flush=True)

    def mean(key):
        vals = [r.get(key) for r in rows if r.get(key) is not None]
        return float(statistics.mean(vals)) if vals else None

    summary = {
        "stage": "phase10_p1_placement_eval",
        "label": args.label,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(run_root),
        "instrument": {"assignment_version": "semantic_v2",
                       "alignment_method": "umeyama"},
        "obj_at_25": mean("obj_at_25"),
        "pair_at_10cm": mean("pair_at_10cm"),
        "ocd_cm": mean("ocd_cm"),
        "closed_coverage_fixed_denominator_percent": mean(
            "closed_coverage_fixed_denominator_percent"),
        "matched_objects_total": int(sum(r.get("matched_objects") or 0 for r in rows)),
        "scenes": rows,
    }
    out_path = Path(args.out) if args.out else run_root / "placement_summary.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    print("[p1-eval] " + json.dumps({k: summary[k] for k in (
        "obj_at_25", "pair_at_10cm", "ocd_cm",
        "closed_coverage_fixed_denominator_percent")}, default=float))
    print(f"[p1-eval] WROTE {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
