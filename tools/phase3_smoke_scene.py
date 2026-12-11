#!/usr/bin/env python3
"""Phase 3 P5 smoke: two-object scene through the real coordinator + authors."""

from __future__ import annotations

import argparse
import json
import sys

PLAN_FREE = {"objects": [
    {"object_id": "free_box", "category": "small box",
     "segmentation_prompt": "a small box", "region": None,
     "dependencies": [], "measure_mode": "perceived"},
    {"object_id": "free_cylinder", "category": "small cylinder",
     "segmentation_prompt": "a small cylinder", "region": None,
     "dependencies": [], "measure_mode": "perceived"},
]}

PLAN_FIXTURE = {"objects": [
    {"object_id": "sink", "category": "kitchen sink",
     "segmentation_prompt": "a kitchen sink", "region": None,
     "dependencies": [], "measure_mode": "perceived"},
    {"object_id": "refrigerator", "category": "refrigerator",
     "segmentation_prompt": "a refrigerator", "region": None,
     "dependencies": [], "measure_mode": "perceived"},
]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--scene-dir", required=True)
    parser.add_argument("--max-rounds", type=int, default=1)
    parser.add_argument("--plan", choices=["free", "fixture"], default="fixture")
    args = parser.parse_args(argv)
    from p2s.agents.llm_client import LLMClient
    from p2s.agents.scene_coordinator import SceneCoordinator

    plan = PLAN_FIXTURE if args.plan == "fixture" else PLAN_FREE
    coordinator = SceneCoordinator(
        args.run_dir, args.scene_dir, client=LLMClient(role="scene_coordinator"),
        plan_override=plan, max_rounds=args.max_rounds)
    summary = coordinator.run()
    print(json.dumps(summary, indent=2)[:6000])
    scene_xml = summary.get("scene_report", {}).get("scene_xml")
    return 0 if scene_xml else 1


if __name__ == "__main__":
    sys.exit(main())
