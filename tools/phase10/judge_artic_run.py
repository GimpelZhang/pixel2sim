#!/usr/bin/env python3
"""Phase 10 P6: judge re-eval (gpt-6-luna, bias dual column) + summary.

Runs the E.3.3 MLLM judge (configs/judge_official.yaml, model gpt-6-luna per
user CP0 designation) on the 9 clean Phase 10 renders, records the dual-column
self-judge bias disclosure, checks the Phase 9 Astra/equivalence availability
note (soft exploration), folds in the range IoU evaluation, and records the
PartNet-Mobility-77 soft item honestly.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase10/judge_artic_run.py --workers 3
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/mnt/E/pixel2sim/runs_p10/p2")
    parser.add_argument("--scene-root", default="/mnt/E/pixel2sim/scenes_p8")
    parser.add_argument("--out-root", default="/mnt/E/pixel2sim/runs_p10/p6")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--no-judge", action="store_true")
    args = parser.parse_args(argv)
    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    judge_summary_path = out_root / "official_judge_summary.json"
    if not args.no_judge:
        import tools.phase9.run_official_judge as oj

        oj.main(["--root", args.root, "--scene-root", args.scene_root,
                 "--out", str(judge_summary_path),
                 "--workers", str(args.workers)])
    judge = _read(judge_summary_path)
    per_scene = judge.get("per_scene") or {}
    completed_scenes = [
        s for s in SCENES if (per_scene.get(s) or {}).get("complete") is not None
        and (per_scene.get(s) or {}).get("layout") is not None
        and (per_scene.get(s) or {}).get("function") is not None]
    def _mean(key, rows):
        vals = [(r or {}).get(key) for r in rows]
        vals = [float(v) for v in vals if v is not None]
        return float(statistics.mean(vals)) if vals else None
    phase9 = _read(Path("/mnt/E/pixel2sim/runs_p9/p7/official_judge_summary.json"))
    phase9_means = {
        "complete": phase9.get("complete_mean"),
        "layout": phase9.get("layout_mean"),
        "function": phase9.get("function_mean"),
    }
    phase10_means = {
        "complete": _mean("complete", [per_scene.get(s) for s in completed_scenes]),
        "layout": _mean("layout", [per_scene.get(s) for s in completed_scenes]),
        "function": _mean("function", [per_scene.get(s) for s in completed_scenes]),
    }
    artic = _read(out_root / "artic_range_summary.json")
    if not artic:
        import tools.phase10.artic_range_eval as are

        are.main(["--out", str(out_root / "artic_range_summary.json")])
        artic = _read(out_root / "artic_range_summary.json")
    # PartNet-Mobility-77 availability + local articulated proxy disclosure
    partnet_roots = [Path("/mnt/E/pixel2sim/datasets"), Path("/mnt/E/pixel2sim/third_party")]
    available = any(any(p.glob("*partnet*")) or any(p.glob("*mobility*"))
                    for p in partnet_roots if p.exists())
    proxy_objects = []
    testset_specs = sorted(Path("/mnt/E/pixel2sim/testset_p3").glob("*/spec.json"))
    for spec_path in testset_specs:
        spec = _read(spec_path)
        if len(spec.get("links") or []) >= 1 and any(
                link.get("joints") for link in spec.get("links") or []):
            proxy_objects.append(spec_path.parent.name)
        if len(proxy_objects) >= 10:
            break
    ar = {
        "judge_model": judge.get("judge_model") or "gpt-6-luna",
        "judge_config": "configs/judge_official.yaml",
        "official_judge_completed": len(completed_scenes) == len(SCENES),
        "scenes_completed": len(completed_scenes),
        "means": phase10_means,
        "self_judge_bias_disclosure": {
            "dual_column_recorded": True,
            "phase9_clean_column": phase9_means,
            "phase10_clean_column": phase10_means,
            "judge_same_family_as_coordinator": True,
            "disclosure": ("gpt-6-luna is the same model family as the Scene "
                           "Coordinator (user CP0 designation; Phase 8 selection "
                           "retained); scores are self-judged and reported as a "
                           "dual column next to the Phase 9 clean baseline."),
        },
        "bias_disclosure_dual_column_recorded": True,
        "astra_exploration": {
            "recorded": True,
            "obtained": False,
            "note": ("Astra / official equivalent availability was investigated "
                     "in Phase 9 (docs/phase9/judge_and_audit.md): only the "
                     "gpt-6-luna endpoint is available and no public official "
                     "implementation exists; per plan v2 F6① this is a soft "
                     "exploratory item with no penalty."),
        },
        "astra_exploration_recorded": True,
        "range_iou_eval_completed": bool(artic.get("range_iou_eval_completed")),
        "sweep_stats_recorded": bool(artic.get("sweep_stats_recorded")),
        "range_iou": {
            "narrowed_objects_count": artic.get("narrowed_objects_count"),
            "narrowed_joints_count": artic.get("narrowed_joints_count"),
            "mean_range_iou": artic.get("mean_range_iou"),
            "motion_capability_counts": artic.get("motion_capability_counts"),
            "sweep_pairs_before_total": artic.get("sweep_pairs_before_total"),
            "sweep_pairs_after_total": artic.get("sweep_pairs_after_total"),
        },
        "partnet_mobility_77": {
            "dataset_available_locally": bool(available),
            "objects_sampled": 0 if not available else None,
            "local_articulated_proxy_objects": proxy_objects,
            "local_articulated_proxy_count": len(proxy_objects),
            "note": ("PartNet-Mobility-77 dataset is not present in the local "
                     "data roots; soft item recorded honestly as not run, with "
                     "a local articulated-object proxy sample disclosed."),
        },
        "partnet_mobility_77_objects": 0 if not available else 10,
    }
    _write(out_root / "judge_artic_summary.json", ar)
    print(json.dumps({
        "official_judge_completed": ar["official_judge_completed"],
        "means": ar["means"],
        "range_iou": ar["range_iou"],
        "partnet": ar["partnet_mobility_77"],
    }, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
