#!/usr/bin/env python3
"""Phase 10 P1: deterministic placement refinement runner (zero model calls)."""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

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
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p9/p3")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p10/p1")
    parser.add_argument("--enable-free-refit", action="store_true", default=True)
    parser.add_argument("--disable-free-refit", action="store_true")
    parser.add_argument("--enable-fixture-refit", action="store_true")
    parser.add_argument("--enable-plane-anchor", action="store_true")
    args = parser.parse_args(argv)
    from p2s.scene.placement_refine import run_scene

    free_refit = not args.disable_free_refit
    out = {"stage": "phase10_p1_placement_refine",
           "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
           "flags": {"free_refit": free_refit,
                     "fixture_refit": bool(args.enable_fixture_refit),
                     "plane_anchor": bool(args.enable_plane_anchor)},
           "scenes": {}}
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        report = run_scene(
            scene, src_root=args.src_root, p2_root=args.p2_root,
            out_root=args.out_root, enable_free_refit=free_refit,
            enable_fixture_refit=bool(args.enable_fixture_refit),
            enable_plane_anchor=bool(args.enable_plane_anchor))
        out["scenes"][scene] = report
        free = (report.get("free_probe_refit") or {}).get("probes") or {}
        print(f"[p1-refine] {scene}: " + "; ".join(
            f"{oid}:{d.get('chosen')}/{d.get('reason')}" for oid, d in free.items()),
            flush=True)
    out_path = Path(args.out_root) / "placement_refine_summary.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False,
                                   default=float) + "\n", encoding="utf-8")
    print(f"[p1-refine] WROTE {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
