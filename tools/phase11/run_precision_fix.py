#!/usr/bin/env python3
"""Phase 11 P1: measurement precision refinement runner (zero model calls).

Starts from the frozen Phase 10 terminal run (``runs_p10/p1``, corrected
instrument Obj 0.3333) and applies the Phase 11 precision refinement to a copy
under ``runs_p11/p1``:

* free probes keep their Phase 10 multi-view colour-component refit (already
  frozen in the source run);
* fixture objects: cross-view depth-consistency filtered, uncertainty-weighted
  multi-view box refit with hypothesis scoring (``p2s.measurement.precision``);
  box + pose shift by the measured-centre delta (fit orientation and the
  beneficial assembly direction are preserved; no blanket assembly closure).

The runner records per-object decisions, hypotheses and diagnostics in
``objects/<id>/precision_refit.json`` and a scene report in
``scene/precision_report.json``.

    python3 tools/phase11/run_precision_fix.py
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
    if oid.startswith("p3_free"):
        return True
    if entry.get("free"):
        return True
    return str(entry.get("category") or "").lower() in (
        "box", "cylinder", "small box", "small cylinder")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p10/p1")
    parser.add_argument("--p2-root", default="/mnt/E/pixel2sim/runs_p8/p2")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p11/p1")
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--min-views", type=int, default=2,
                        help="minimum weighted consensus views to adopt a refit")
    parser.add_argument("--min-views-when-old-sparse", type=int, default=1,
                        help="relaxed view requirement when old facts recorded <3 views")
    parser.add_argument("--max-clip-fraction", type=float, default=0.9)
    parser.add_argument("--box-mode", default="auto",
                        choices=["auto", "union", "median"])
    parser.add_argument("--max-hypotheses", type=int, default=4)
    parser.add_argument("--max-delta-sparse", type=float, default=None,
                        help="skip sparse-view refits whose centre jump exceeds this")
    parser.add_argument("--max-delta-dense", type=float, default=None,
                        help="skip dense-view refits whose centre jump exceeds this")
    parser.add_argument("--min-delta", type=float, default=0.0,
                        help="skip refits that move the box less than this")
    parser.add_argument("--depth-tol", type=float, default=0.05,
                        help="depth-consistency tolerance (m); large value disables filtering")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from p2s.measurement.precision import refit_object_precise
    from p2s.scene.assembly import integrate
    from p2s.scene.placement_refine import (_shift_facts_and_pose,
                                            copy_run_hardlink)

    src_root, p2_root, out_root = (Path(args.src_root), Path(args.p2_root),
                                   Path(args.out_root))
    summary = {
        "stage": "phase11_p1_precision_refine",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "src_root": str(src_root),
        "out_root": str(out_root),
        "flags": {"min_views": args.min_views,
                  "min_views_when_old_sparse": args.min_views_when_old_sparse,
                  "max_clip_fraction": args.max_clip_fraction,
                  "box_mode": args.box_mode,
                  "max_hypotheses": args.max_hypotheses,
                  "max_delta_sparse": args.max_delta_sparse,
                  "max_delta_dense": args.max_delta_dense,
                  "min_delta": args.min_delta,
                  "depth_tol": args.depth_tol},
        "scenes": {},
    }
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        src_run = src_root / scene
        out_run = out_root / scene
        copy_run_hardlink(src_run, out_run)
        p2_dir = p2_root / scene
        cameras_path = p2_dir / "runtime_input" / "cameras.json"
        plan = _read(out_run / "scene" / "plan.json")
        plan_map = {str(e.get("object_id")): e for e in plan.get("objects") or []}
        decisions: dict[str, Any] = {}
        adopted = 0
        for oid, entry in plan_map.items():
            object_dir = out_run / "objects" / oid
            if not (object_dir / "facts.json").exists():
                decisions[oid] = {"skip": "missing_facts"}
                continue
            if _is_free(oid, entry):
                decisions[oid] = {"skip": "free_probe_keeps_phase10_refit"}
                continue
            facts = _read(object_dir / "facts.json")
            old_conf = facts.get("confidence") or {}
            old_views = old_conf.get("n_views")
            old_bbox = facts.get("bbox") or {}
            refit = refit_object_precise(
                object_dir, cameras_path=cameras_path,
                max_hypotheses=args.max_hypotheses,
                depth_tol_m=args.depth_tol,
                reference_center=old_bbox.get("center"))
            if not refit:
                decisions[oid] = {"adopted": False, "reason": "no_evidence"}
                continue
            if args.box_mode in ("union", "median"):
                cands = [h for h in refit["hypotheses"]
                         if h["box_mode"] == args.box_mode]
                if cands:
                    best = max(cands, key=lambda h: h["score"])
                    refit.update({
                        "selected_mode": best["box_mode"], "bbox": best["bbox"],
                        "n_views": best["n_views"], "views_used": best["views"],
                        "prior_matched": best["prior_matched"],
                        "clipped": best["clipped"], "reasons": best["reasons"],
                        "untrusted": best["untrusted"], "score": best["score"],
                        "center_dispersion_m": best["center_dispersion_m"],
                        "size_dispersion_m": best["size_dispersion_m"],
                    })
            required_views = args.min_views
            if old_views is not None and int(old_views) < 3:
                required_views = int(args.min_views_when_old_sparse)
            reasons = []
            if refit["untrusted"]:
                reasons.append("new_box_untrusted")
            if int(refit.get("n_views") or 0) < required_views:
                reasons.append(f"n_views {refit.get('n_views')} < {required_views}")
            if float(refit.get("hypotheses", [{}])[0].get("clip_fraction", 0.0)) > args.max_clip_fraction:
                reasons.append("clip_fraction_too_high")
            new_bbox = refit["bbox"]
            old_center = np.asarray(old_bbox.get("center") or new_bbox["center"],
                                    dtype=float)
            new_center = np.asarray(new_bbox["center"], dtype=float)
            delta = new_center - old_center
            delta_norm = float(np.linalg.norm(delta))
            new_nv = int(refit.get("n_views") or 0)
            if delta_norm < float(args.min_delta):
                reasons.append(f"delta {delta_norm:.3f} < min_delta")
            if new_nv < 3 and args.max_delta_sparse is not None and \
                    delta_norm > float(args.max_delta_sparse):
                reasons.append(f"sparse delta {delta_norm:.3f} > max_delta_sparse")
            if new_nv >= 3 and args.max_delta_dense is not None and \
                    delta_norm > float(args.max_delta_dense):
                reasons.append(f"dense delta {delta_norm:.3f} > max_delta_dense")
            decision = {
                "adopted": not reasons,
                "reason": "adopted" if not reasons else ";".join(reasons),
                "selected_mode": refit.get("selected_mode"),
                "n_views": refit.get("n_views"),
                "n_candidate_views": refit.get("n_candidate_views"),
                "n_clusters": refit.get("n_clusters"),
                "old_n_views": old_views,
                "delta": delta.tolist(),
                "delta_norm_m": float(np.linalg.norm(delta)),
                "new_bbox": new_bbox,
                "old_bbox": old_bbox,
                "prior_matched": refit.get("prior_matched"),
                "clipped": refit.get("clipped"),
                "reasons": refit.get("reasons"),
                "score": refit.get("score"),
                "center_dispersion_m": refit.get("center_dispersion_m"),
                "size_dispersion_m": refit.get("size_dispersion_m"),
                "hypotheses": refit.get("hypotheses"),
            }
            if decision["adopted"] and not args.dry_run:
                decision["applied"] = _shift_facts_and_pose(
                    object_dir, new_bbox=new_bbox, delta=delta,
                    method="phase11_precision_weighted_multiview",
                    extra={"views_used": refit.get("views_used"),
                           "n_views": refit.get("n_views"),
                           "selected_mode": refit.get("selected_mode"),
                           "hypotheses_retained": len(
                               refit.get("hypotheses") or [])})
                adopted += 1
            _write(object_dir / "precision_refit.json", refit)
            decisions[oid] = decision
        if adopted and not args.dry_run:
            integrate(out_run)
        report = {"scene_id": scene, "run_dir": str(out_run),
                  "adopted_objects": adopted,
                  "objects": decisions, "model_calls": 0}
        if not args.dry_run:
            _write(out_run / "scene" / "precision_report.json", report)
        summary["scenes"][scene] = {
            "adopted_objects": adopted,
            "planned_objects": len(plan_map),
            "modes": {m: sum(1 for d in decisions.values()
                             if d.get("selected_mode") == m)
                      for m in ("union", "median") if any(
                          d.get("selected_mode") == m for d in decisions.values())},
        }
        print(f"[p1-refine] {scene}: adopted={adopted}/{len(plan_map)}", flush=True)
    if not args.dry_run:
        _write(out_root / "precision_refine_summary.json", summary)
    print(f"[p1-refine] WROTE {out_root / 'precision_refine_summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
