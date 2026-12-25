#!/usr/bin/env python3
"""Phase 12 P2: OBB fit runner (replaces AABB percentile measurement box).

Starts from the Phase 12 P1 run (``runs_p12/p1``) and writes a refined copy
under ``runs_p12/p2``: for each non-free object the oriented bounding box is
fitted from the runtime evidence points of the dominant view cluster
(``p2s.measurement.obb_fit.fit_obb_from_evidence``: rotating calipers yaw +
robust 2-98 percentile extents + category prior constraint).  Objects with
consistent multi-view evidence (cluster views >= 2) adopt the OBB's world-AABB
equivalent as their facts box and shift facts/pose by the OBB centre delta;
per-object decisions are recorded in ``<out>/<scene>/scene/obb_report.json``.

    python3 tools/phase12/run_obb.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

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


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _is_free(oid: str, entry: dict[str, Any]) -> bool:
    if oid.startswith("p3_free") or entry.get("free"):
        return True
    return str(entry.get("category") or "").lower() in (
        "box", "cylinder", "small box", "small cylinder")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p12/p1")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p12/p2")
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--min-views", type=int, default=2,
                        help="minimum evidence cluster views to adopt the OBB")
    parser.add_argument("--min-delta", type=float, default=0.005)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from p2s.measurement.fixture_priors import load_fixture_priors
    from p2s.measurement.obb_fit import aabb_from_obb, fit_obb_from_evidence
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import (_shift_facts_and_pose,
                                            copy_run_hardlink)

    src_root, out_root = Path(args.src_root), Path(args.out_root)
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    priors = load_fixture_priors()
    summary: dict[str, Any] = {
        "stage": "phase12_p2_obb_fit",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "src_root": str(src_root), "out_root": str(out_root),
        "flags": {"min_views": args.min_views, "min_delta": args.min_delta},
        "scenes": {}, "model_calls": 0,
    }
    for scene in scenes:
        src_run = src_root / scene
        out_run = out_root / scene
        if not args.dry_run and src_run.exists():
            copy_run_hardlink(src_run, out_run)
        plan = _read(src_run / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        decisions: dict[str, Any] = {}
        adopted = 0
        for obj_dir in sorted(p for p in (src_run / "objects").iterdir()
                              if p.is_dir()):
            oid = obj_dir.name
            entry = plan_map.get(oid)
            if entry is None or _is_free(oid, entry):
                continue
            facts = _read(obj_dir / "facts.json")
            box = facts.get("bbox") or {}
            if box.get("center") is None:
                continue
            obb = fit_obb_from_evidence(obj_dir, priors=priors)
            if not obb:
                continue
            n_views = int(obb.get("n_views") or 0)
            delta = (np.asarray(obb["aabb_center"], dtype=float)
                     - np.asarray(box["center"], dtype=float))
            delta_norm = float(np.linalg.norm(delta))
            adopt = bool(n_views >= args.min_views
                         and delta_norm >= args.min_delta)
            rec = {
                "category": obb.get("category"),
                "n_views": n_views,
                "yaw_rad": obb.get("yaw_rad"),
                "obb_center": obb.get("center"),
                "obb_size": obb.get("size"),
                "aabb_center": obb.get("aabb_center"),
                "aabb_size": obb.get("aabb_size"),
                "prior_matched": obb.get("prior_matched"),
                "clipped": obb.get("clipped"),
                "center_delta_m": delta.tolist(),
                "center_delta_norm_m": delta_norm,
                "adopted": adopt,
            }
            if adopt:
                new_bbox = aabb_from_obb(obb)
                adopted += 1
                if not args.dry_run:
                    rec["applied"] = _shift_facts_and_pose(
                        out_run / "objects" / oid, new_bbox=new_bbox,
                        delta=delta, method="phase12_obb_fit",
                        extra={"n_views": n_views,
                               "yaw_rad": obb.get("yaw_rad"),
                               "obb_size": obb.get("size")})
            decisions[oid] = rec
        if adopted and not args.dry_run:
            integrate(out_run)
        if not args.dry_run:
            _write(out_run / "scene" / "obb_report.json",
                   {"scene_id": scene, "adopted_objects": adopted,
                    "objects": decisions})
        summary["scenes"][scene] = {"adopted_objects": adopted,
                                    "objects": len(decisions)}
        print(f"[p2-obb] {scene}: adopted={adopted}/{len(decisions)}", flush=True)
    if not args.dry_run:
        _write(out_root / "obb_refine_summary.json", summary)
    print(f"[p2-obb] WROTE {out_root / 'obb_refine_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
