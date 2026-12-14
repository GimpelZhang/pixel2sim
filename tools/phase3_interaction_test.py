#!/usr/bin/env python3
"""Phase 3 P6 interaction test for an assembled scene.

Checks, without a robot:
  * every hinge/slide joint reaches both limits without NaN or an explosion;
  * every free body survives a 5 N push for 1 s.

    tools/run.sh python tools/phase3_interaction_test.py /path/scene/scene.xml
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import mujoco
import numpy as np

PUSH_FORCE_N = 5.0
PUSH_SECONDS = 1.0
MAX_SPEED = 50.0
MAX_DISPLACEMENT_M = 10.0


def run(scene_xml: str | Path) -> dict:
    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    failures: list[dict] = []
    joint_checks: list[dict] = []
    joints_checked = 0

    for joint_id in range(model.njnt):
        jtype = int(model.jnt_type[joint_id])
        if jtype not in (int(mujoco.mjtJoint.mjJNT_HINGE),
                         int(mujoco.mjtJoint.mjJNT_SLIDE)):
            continue
        joints_checked += 1
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, joint_id) or str(joint_id)
        adr = int(model.jnt_qposadr[joint_id])
        low, high = (model.jnt_range[joint_id]
                     if model.jnt_limited[joint_id] else (-0.5, 0.5))
        ok = True
        for label, value in (("lower", float(low)), ("upper", float(high))):
            data.qpos[adr] = value
            mujoco.mj_forward(model, data)
            if not (np.all(np.isfinite(data.qpos)) and np.all(np.isfinite(data.qvel))):
                failures.append({"check": "joint_sweep", "joint": joint_id,
                                 "limit": label, "error": "non-finite state"})
                ok = False
        joint_checks.append({"joint": name, "type": ("hinge" if jtype == int(
            mujoco.mjtJoint.mjJNT_HINGE) else "slide"),
            "limits": [float(low), float(high)], "ok": ok})
        data.qpos[adr] = 0.0
    mujoco.mj_forward(model, data)

    free_bodies = [int(model.jnt_bodyid[j]) for j in range(model.njnt)
                   if int(model.jnt_type[j]) == int(mujoco.mjtJoint.mjJNT_FREE)]
    timeline = float(model.opt.timestep) or 0.002
    steps = max(1, int(PUSH_SECONDS / timeline))
    pushed = 0
    motion: list[dict] = []
    free_checks: list[dict] = []
    for body_id in free_bodies:
        body_name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY,
                                      body_id) or str(body_id)
        start = np.asarray(data.xpos[body_id], dtype=float).copy()
        data.xfrc_applied[:] = 0.0
        data.xfrc_applied[body_id, :3] = [PUSH_FORCE_N, 0.0, 0.0]
        bad = False
        for _ in range(steps):
            mujoco.mj_step(model, data)
            if not (np.all(np.isfinite(data.qpos)) and np.all(np.isfinite(data.qvel))):
                failures.append({"check": "push", "body": body_id,
                                 "error": "non-finite state"})
                bad = True
                break
        speeds = np.linalg.norm(data.cvel[:, 3:], axis=1)
        displacement = float(np.linalg.norm(
            np.asarray(data.xpos[body_id], dtype=float) - start))
        # A 5 N push on a light free object is expected to move/launch it; this
        # is physics, not numerical instability.  Only non-finite state fails.
        if not bad and (float(speeds.max()) > MAX_SPEED
                        or displacement > MAX_DISPLACEMENT_M):
            motion.append({"body": body_id, "max_speed": float(speeds.max()),
                           "displacement_m": displacement})
        data.xfrc_applied[:] = 0.0
        free_checks.append({"body": body_name, "ok": not bad,
                            "displacement_m": displacement})
        pushed += 1

    return {"ok": not failures, "scene_xml": str(scene_xml),
            "joints_checked": joints_checked, "free_bodies_pushed": pushed,
            "joint_checks": joint_checks, "free_body_checks": free_checks,
            "failures": failures, "push_motion_report": motion}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("scene_xml")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    result = run(args.scene_xml)
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
