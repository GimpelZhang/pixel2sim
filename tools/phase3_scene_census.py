#!/usr/bin/env python3
"""Phase 3 P8 preparation: census the RoboCasa scenes by body/joint class.

Builds each scene in the RoboCasa venv (no rendering) and reports:
  * articulated mechanisms (hinge/slide joint bodies, with L/R door pairs merged);
  * static structure (walls, floor, countertops, backings, ceiling);
  * other fixture parts (shelves, handles, decorative shells);
  * free objects (free joints, excluding the robot).

    tools/run.sh /mnt/E/venvs/robocasa/bin/python tools/phase3_scene_census.py \
        --scenes 2:1,4:3,5:5,7:7,9:9
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import os

os.environ.setdefault("MUJOCO_GL", "egl")

STATIC_WORDS = ("wall", "floor", "counter", "backing", "ceil", "room", "arena")
MOVABLE_SUFFIXES = (
    "_leftdoorhinge", "_rightdoorhinge", "_door_joint", "_microjoint",
    "_slidejoint", "_rack", "_hinge", "_lid", "_knob", "_button", "_lever",
    "_door", "_drawer", "_joint",
)


def _entity_key(body_name: str) -> str:
    key = body_name
    for suffix in MOVABLE_SUFFIXES:
        if key.endswith(suffix):
            key = key[: -len(suffix)]
            break
    key = re.sub(r"_\d+$", "", key)
    # Merge left/right door hinges into one double-door mechanism.
    key = key.replace("_left", "").replace("_right", "")
    return key


def _build(layout: int, style: int, seed: int):
    import robocasa  # noqa: F401
    from robocasa.environments.kitchen.kitchen import Kitchen

    env = Kitchen(robots=["PandaOmron"], layout_and_style_ids=[(layout, style)],
                  has_offscreen_renderer=False, use_camera_obs=False, seed=seed,
                  render_camera="robot0_agentview_center")
    env.reset()
    return env


def census(env) -> dict:
    import mujoco

    model = env.sim.model._model
    joints_by_body: dict[int, list[tuple[str, int]]] = {}
    free_bodies = set()
    for joint_id in range(model.njnt):
        jtype = int(model.jnt_type[joint_id])
        body_id = int(model.jnt_bodyid[joint_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, joint_id) or ""
        if jtype == int(mujoco.mjtJoint.mjJNT_FREE):
            free_bodies.add(body_id)
        elif jtype in (int(mujoco.mjtJoint.mjJNT_HINGE),
                       int(mujoco.mjtJoint.mjJNT_SLIDE)):
            joints_by_body.setdefault(body_id, []).append((name, jtype))

    articulated = {}
    static = []
    other = []
    free = []
    for body_id in range(model.nbody):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if body_id == 0 or name.startswith("robot") or name.endswith("_target"):
            continue
        if body_id in free_bodies:
            free.append(name)
        elif body_id in joints_by_body:
            for joint_name, jtype in joints_by_body[body_id]:
                articulated.setdefault(_entity_key(name), []).append({
                    "body": name, "joint": joint_name,
                    "type": "hinge" if jtype == int(mujoco.mjtJoint.mjJNT_HINGE)
                    else "slide",
                })
        elif any(word in name.lower() for word in STATIC_WORDS):
            static.append(name)
        else:
            other.append(name)
    return {
        "n_bodies": len(articulated) + len(static) + len(other) + len(free),
        "articulated_mechanisms": len(articulated),
        "articulated_entities": sorted(articulated),
        "entity_details": articulated,
        "joint_count": sum(len(v) for v in articulated.values()),
        "static_bodies": len(static),
        "other_bodies": len(other),
        "free_objects": len(free),
        "free_object_names": free[:40],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenes", required=True)
    parser.add_argument("--out", default="/mnt/E/pixel2sim/runs_p3/scene_census.json")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    results = []
    for item in args.scenes.split(","):
        layout, style = (int(v) for v in item.split(":"))
        scene_id = f"robocasa_layout{layout:02d}_style{style:02d}"
        print(f"[census] {scene_id}: building", flush=True)
        env = _build(layout, style, args.seed)
        data = census(env)
        data["scene_id"] = scene_id
        results.append(data)
        print(f"[census] {scene_id}: mechanisms="
              f"{data['articulated_mechanisms']} joints={data['joint_count']} "
              f"static={data['static_bodies']} other={data['other_bodies']} "
              f"free={data['free_objects']}", flush=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"seed": args.seed, "scenes": results},
                              indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
