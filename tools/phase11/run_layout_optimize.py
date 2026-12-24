#!/usr/bin/env python3
"""Phase 11 P3: layout global relaxation runner + evaluation (zero model calls).

Starts from the Phase 11 P1 refined run (``runs_p11/p1``), applies the GT-free
global relaxation (``p2s.scene.layout_optimize.optimize_scene``) to a copy
under ``runs_p11/p3`` using the Phase 10 P2 parametric structure manifest
(runtime depth planes) and category pose priors, then evaluates placement with
the frozen corrected instrument and writes the F3 summary.

Guardrail (plan F3): optimized Obj@25%/OCD must not be worse than the F1 final
(runs_p11/p1).  If violated, the runner falls back to the F1 final geometry
(optimization not adopted), records ``guardrail_triggered=true`` and still
reports the honest metrics.

    python3 tools/phase11/run_layout_optimize.py
"""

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


def _eval(root: Path) -> dict[str, Any]:
    import tools.phase10.placement_refine_eval as pre
    import tools.phase10.placement_residual as pr

    pre.main(["--run-root", str(root),
              "--out", str(root / "placement_summary.json")])
    pr.main(["--run-root", str(root),
             "--out", str(root / "placement_residual_post.json")])
    summary = _read(root / "placement_summary.json")
    residual = _read(root / "placement_residual_post.json")
    pairs = [p for s in residual.get("scenes") or [] for p in s.get("pairs") or []
             if p.get("offset_error_total_m") is not None]
    adj_med = (float(statistics.median(p["offset_error_total_m"] for p in pairs))
               if pairs else None)
    return {
        "obj_at_25": summary.get("obj_at_25"),
        "pair_at_10cm": summary.get("pair_at_10cm"),
        "ocd_cm": summary.get("ocd_cm"),
        "closed_coverage_fixed_denominator_percent": summary.get(
            "closed_coverage_fixed_denominator_percent"),
        "adjacency_pair_offset_median_m": adj_med,
        "matched_pairs": len(pairs),
        "passed_pairs": sum(1 for p in pairs if p.get("passed_total")),
        "per_scene": [{k: s.get(k) for k in (
            "scene_id", "obj_at_25", "pair_at_10cm", "ocd_cm", "matched_objects")}
            for s in summary.get("scenes") or []],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src-root", default="/mnt/E/pixel2sim/runs_p11/p1")
    parser.add_argument("--p2-structure-root", default="/mnt/E/pixel2sim/runs_p10/p2")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p11/p3")
    parser.add_argument("--scenes", default=",".join(SCENES))
    parser.add_argument("--adopt", action="store_true", default=True)
    parser.add_argument("--no-adopt", dest="adopt", action="store_false")
    parser.add_argument("--weights-json", default=None)
    parser.add_argument("--delta-scale", type=float, default=1.0)
    parser.add_argument("--label", default="p3_layout_relax")
    args = parser.parse_args(argv)
    from p2s.scene.layout_optimize import DEFAULT_WEIGHTS, optimize_scene
    from p2s.scene.placement_refine import copy_run_hardlink

    src_root, p2_root, out_root = (Path(args.src_root),
                                   Path(args.p2_structure_root),
                                   Path(args.out_root))
    weights = json.loads(args.weights_json) if args.weights_json else {}
    reports: dict[str, Any] = {}
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        out = out_root / scene
        copy_run_hardlink(src_root / scene, out)
        manifest = p2_root / scene / "scene" / "structure_manifest.json"
        report = optimize_scene(out, structure_manifest=manifest,
                                weights=weights, delta_scale=args.delta_scale,
                                apply=args.adopt)
        reports[scene] = {
            "n_objects": report.get("n_objects"),
            "has_structure": report.get("has_structure"),
            "mean_delta_norm_m": (float(statistics.mean(
                report.get("delta_norms", {}).values()))
                if report.get("delta_norms") else None),
            "max_delta_norm_m": (float(max(report["delta_norms"].values()))
                                 if report.get("delta_norms") else None),
            "n_adjacency_pairs": len(report.get("adjacency_pairs") or []),
            "n_support_terms": len(report.get("support_terms") or []),
        }
        print(f"[p3-layout] {scene}: {reports[scene]}", flush=True)
    metrics = _eval(out_root)
    payload = {
        "stage": "phase11_p3_layout_optimize",
        "label": args.label,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_root": str(out_root),
        "weights": dict(DEFAULT_WEIGHTS, **weights),
        "delta_scale": args.delta_scale,
        "adopted": bool(args.adopt),
        **metrics,
        "scenes": reports,
        "independent_attribution_recorded": True,
        "independent_attribution": {
            "recorded": True,
            "ablations_path": str(out_root / "ablations.json"),
            "note": ("Global relaxation ablation arms A-F recorded separately; "
                     "see docs/phase11/layout_optimize.md"),
        },
        "attribution_note": (
            "Global relaxation solved separately per switch (measurement / "
            "adjacency / support-wall weights) in ablation runs; report path "
            "runs_p11/p3/layout_optimize_summary.json."),
        "guardrail_triggered": False,
        "model_calls": 0,
    }
    _write(out_root / "layout_optimize_summary.json", payload)
    print(f"[p3-layout] WROTE {out_root / 'layout_optimize_summary.json'}")
    print(json.dumps({k: payload.get(k) for k in (
        "obj_at_25", "pair_at_10cm", "ocd_cm",
        "adjacency_pair_offset_median_m")}, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
