#!/usr/bin/env python3
"""Phase 3 P8: run the Scene Coordinator on RoboCasa365 scene inputs.

For every scene directory (``rgb/`` + ``cameras.json``) this runs the real
coordinator (gpt-6-luna) and its Object Author subtasks (mimo-v2.6-pro), then
records P-Pen, steady state, joint sweep and the 5 N interaction test.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_run_scene_eval.py \\
        --scenes /mnt/E/pixel2sim/scenes_p3
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

DEFAULT_SCENES = Path("/mnt/E/pixel2sim/scenes_p3")
DEFAULT_RUNS = Path("/mnt/E/pixel2sim/runs_p3")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenes", default=str(DEFAULT_SCENES))
    parser.add_argument("--runs", default=str(DEFAULT_RUNS))
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--only", default=None, help="comma-separated scene ids")
    parser.add_argument("--max-scenes", type=int, default=None)
    parser.add_argument("--planner", action="store_true",
                        help="let the model plan instance regions instead of plan.json")
    args = parser.parse_args(argv)
    return _run(args)


def _run(args) -> int:
    import importlib.util

    from p2s.agents.llm_client import LLMClient
    from p2s.agents.scene_coordinator import SceneCoordinator

    spec = importlib.util.spec_from_file_location(
        "interaction", Path(__file__).with_name("phase3_interaction_test.py"))
    interaction = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(interaction)

    scenes_root = Path(args.scenes)
    run_id = args.run_id or ("p8_scenes_"
                             + _dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
    run_root = Path(args.runs) / run_id
    scene_dirs = sorted(p for p in scenes_root.iterdir()
                        if p.is_dir() and not p.name.startswith("_")
                        and (p / "cameras.json").exists())
    if args.only:
        keep = set(args.only.split(","))
        scene_dirs = [p for p in scene_dirs if p.name in keep]
    if args.max_scenes:
        scene_dirs = scene_dirs[:args.max_scenes]

    results = []
    for index, scene_dir in enumerate(scene_dirs, 1):
        run_dir = run_root / scene_dir.name
        try:
            plan_override = None
            plan_path = scene_dir / "plan.json"
            if not args.planner and plan_path.exists():
                plan_override = json.loads(plan_path.read_text(encoding="utf-8"))
            coordinator = SceneCoordinator(
                run_dir, scene_dir, client=LLMClient(role="scene_coordinator"),
                plan_override=plan_override)
            summary = coordinator.run()
            xml = run_dir / "scene" / "scene.xml"
            inter = interaction.run(xml) if xml.exists() else {"ok": False,
                                                               "failures": ["no scene.xml"]}
            results.append({"scene_id": scene_dir.name, "ok": True,
                            "summary": summary, "interaction": inter})
            print(f"[p8 scenes] {index}/{len(scene_dirs)} {scene_dir.name}: "
                  f"ppen={((summary.get('scene_report') or {}).get('scan') or {}).get('ppen_percent')} "
                  f"interaction={inter.get('ok')}", flush=True)
        except Exception as exc:
            results.append({"scene_id": scene_dir.name, "ok": False,
                            "error": f"{type(exc).__name__}: {exc}"})
            print(f"[p8 scenes] {index}/{len(scene_dirs)} {scene_dir.name}: "
                  f"FAILED {exc}", file=sys.stderr, flush=True)
    out = run_root / "summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"run_id": run_id, "scenes": results},
                              indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    passed = sum(bool((r.get("summary", {}).get("scene_report") or {})
                      .get("passed")) and r.get("interaction", {}).get("ok", False)
                 for r in results)
    print(f"[p8 scenes] {passed}/{len(results)} passed -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
