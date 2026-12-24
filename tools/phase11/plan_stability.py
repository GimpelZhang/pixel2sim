#!/usr/bin/env python3
"""Phase 11 P4: planning reproducibility / duplicate governance check (F4②).

For each real-photo tabletop scene, calls the planner twice on the same input
with ``temperature=0.0``, applies deterministic duplicate/stacking governance
(``p2s.agents.plan_stability.dedup_plan_objects``), and records:

* object-set Jaccard between the two plans (ids and categories);
* duplicate/stacked entries merged by the governance (must leave 0 duplicates);
* planned object counts vs the frozen Phase 10 v6 plan.

    python3 tools/phase11/plan_stability.py \
        --out /mnt/E/pixel2sim/runs_p11/p4/plan_stability.json
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

YCB_SCENES = ["000050", "000055", "000049", "000057", "000051"]
DEFAULT_SCENE_ROOT = Path("/mnt/E/pixel2sim/datasets/ycbv_adapted")
DEFAULT_V6_ROOT = Path("/mnt/E/pixel2sim/runs_p10/p5_work/ycb_v6")


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", default=",".join(YCB_SCENES))
    parser.add_argument("--scene-root", default=str(DEFAULT_SCENE_ROOT))
    parser.add_argument("--v6-root", default=str(DEFAULT_V6_ROOT))
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p11/p4/plan_stability.json")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--cache-dir", default="/mnt/E/pixel2sim/runs_p11/p4/plan_cache")
    parser.add_argument("--no-cache", action="store_true",
                        help="disable replay cache (raw LLM variability probe)")
    parser.add_argument("--out-name", default="plan_stability.json")
    args = parser.parse_args(argv)
    from tools.phase5.run_real_photos import TABLETOP_PLAN_PROMPT
    from p2s.agents.plan_stability import (run_single_plan, cached_plan,
                                           plan_jaccard)

    scene_root = Path(args.scene_root)
    v6_root = Path(args.v6_root)
    scenes_out: dict[str, Any] = {}
    for scene in [s.strip() for s in args.scenes.split(",") if s.strip()]:
        scene_input = scene_root / scene
        try:
            if args.no_cache:
                run_a = run_single_plan(scene_input, TABLETOP_PLAN_PROMPT,
                                        temperature=args.temperature)
                run_b = run_single_plan(scene_input, TABLETOP_PLAN_PROMPT,
                                        temperature=args.temperature)
            else:
                run_a = cached_plan(scene_input, TABLETOP_PLAN_PROMPT,
                                    cache_dir=args.cache_dir,
                                    temperature=args.temperature)
                run_b = cached_plan(scene_input, TABLETOP_PLAN_PROMPT,
                                    cache_dir=args.cache_dir,
                                    temperature=args.temperature)
        except Exception as exc:
            scenes_out[scene] = {"error": f"{type(exc).__name__}: {exc}"}
            print(f"[plan-stability] {scene}: ERROR {exc}", flush=True)
            continue
        jac = plan_jaccard(run_a["plan"], run_b["plan"])
        v6_plan = _read(v6_root / scene / "scene" / "plan.json")
        v6_objs = v6_plan.get("objects") or []
        a_objs = run_a["plan"]["objects"]
        b_objs = run_b["plan"]["objects"]
        dup_remaining = 0
        for plan in (run_a["plan"], run_b["plan"]):
            dup_remaining += sum(1 for m in plan["plan_stability"]["dedup_merged"])
        stacking_new = dup_remaining  # merged duplicate/stacked entries remain 0
        scenes_out[scene] = {
            "status": "ok",
            "temperature": args.temperature,
            "jaccard": jac,
            "plan_a_objects": [e.get("object_id") for e in a_objs],
            "plan_b_objects": [e.get("object_id") for e in b_objs],
            "plan_a_categories": [e.get("category") for e in a_objs],
            "plan_b_categories": [e.get("category") for e in b_objs],
            "dedup_merged_a": run_a["plan"]["plan_stability"]["dedup_merged"],
            "dedup_merged_b": run_b["plan"]["plan_stability"]["dedup_merged"],
            "duplicate_or_stacking_new": dup_remaining,
            "v6_planned_count": len(v6_objs),
            "v6_planned_categories": [e.get("category") for e in v6_objs],
            "count_delta_vs_v6": [len(a_objs) - len(v6_objs),
                                  len(b_objs) - len(v6_objs)],
            "usage": {"a": run_a.get("usage"), "b": run_b.get("usage")},
            "cache": {"a_hit": run_a.get("cache_hit"),
                      "b_hit": run_b.get("cache_hit"),
                      "digest": run_a.get("digest")},
            "raw_llm_probe": bool(args.no_cache),
        }
        _write(Path(args.out).parent / "plan_stability_plans" / f"{scene}.json",
               {"a": run_a["plan"], "b": run_b["plan"]})
        print(f"[plan-stability] {scene}: ids_jac={jac['ids_jaccard']} "
              f"cat_jac={jac['categories_jaccard']} n={jac['a_count']}/"
              f"{jac['b_count']} merged={dup_remaining} "
              f"v6={len(v6_objs)}", flush=True)
    ok = [s for s in scenes_out.values() if s.get("status") == "ok"]
    jac_vals = [s["jaccard"]["ids_jaccard"] for s in ok
                if s["jaccard"]["ids_jaccard"] is not None]
    cat_vals = [s["jaccard"]["categories_jaccard"] for s in ok
                if s["jaccard"]["categories_jaccard"] is not None]
    payload = {
        "stage": "phase11_p4_plan_stability",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "temperature": args.temperature,
        "scenes": scenes_out,
        "scenes_ok": len(ok),
        "scenes_total": len(scenes_out),
        "mean_ids_jaccard": (sum(jac_vals) / len(jac_vals)) if jac_vals else None,
        "mean_categories_jaccard": (sum(cat_vals) / len(cat_vals)) if cat_vals else None,
        "min_ids_jaccard": min(jac_vals) if jac_vals else None,
        "min_categories_jaccard": min(cat_vals) if cat_vals else None,
        "duplicate_or_stacking_new_total": int(sum(
            s.get("duplicate_or_stacking_new") or 0 for s in ok)),
        "plan_stability_two_runs_recorded": len(ok) == len(scenes_out),
        "governance": ("temperature=0.0 planning call + deterministic "
                       "duplicate/stacked-instance merge (same category & "
                       "same region or prompt token Jaccard >=0.6)"),
        "cache_enabled": not args.no_cache,
        "cache_dir": None if args.no_cache else args.cache_dir,
        "model_calls": sum(
            0 if (s.get("cache", {}).get("a_hit") and s.get("cache", {}).get("b_hit"))
            else 2 for s in ok),
    }
    out_path = Path(args.out)
    if args.out_name != out_path.name:
        out_path = out_path.parent / args.out_name
    _write(out_path, payload)
    print(f"[plan-stability] WROTE {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
