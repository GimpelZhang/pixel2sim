"""MuJoCo 2-second steady-state check (T9 step 1).

Checks:
  1. no NaN and no increase in MuJoCo warning counters;
  2. max body linear speed at step 10 <= steady_max_speed_m_s (explosion probe);
  3. root-body drift between 1 s and 2 s <= settle_drift_m;
  4. per-joint drift between 1 s and 2 s <= settle_joint_drift_*.

Anchored assets (no free joint) skip checks 2 and 3, as specified in the plan.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mujoco
import numpy as np

from p2s.physics_export import gates as gates_mod


def _body_linear_speeds(data: mujoco.MjData) -> np.ndarray:
    # cvel is [angular(3), linear(3)] per body in the body frame.
    return np.linalg.norm(data.cvel[:, 3:], axis=1)


def check_steady(scene_xml: str | Path, gates: dict[str, float] | None = None,
                 anchored: bool = False) -> dict[str, Any]:
    gates = gates or gates_mod.load_gates()
    model = mujoco.MjModel.from_xml_path(str(scene_xml))
    data = mujoco.MjData(model)
    model.opt.timestep = float(gates["steady_timestep_s"])
    steps = int(gates["steady_steps"])
    half = steps // 2

    free_bodies = [int(model.jnt_bodyid[j]) for j in range(model.njnt)
                   if int(model.jnt_type[j]) == int(mujoco.mjtJoint.mjJNT_FREE)]
    warning_before = np.array(data.warning.number, copy=True)

    failures: list[dict[str, Any]] = []
    nan_detected = False
    speed_step10 = None
    xpos_half = None
    qpos_half = None
    last_time = 0.0
    for step in range(steps):
        mujoco.mj_step(model, data)
        last_time = float(data.time)
        if not (np.all(np.isfinite(data.qpos)) and np.all(np.isfinite(data.qvel))
                and np.all(np.isfinite(data.xpos))):
            nan_detected = True
            break
        if step == 9:
            speed_step10 = float(np.max(_body_linear_speeds(data))) if model.nbody > 1 else 0.0
        if step == half - 1:
            xpos_half = np.array(data.xpos, copy=True)
            qpos_half = np.array(data.qpos, copy=True)

    checks: dict[str, Any] = {
        "simulated_s": round(last_time, 6),
        "steps": steps,
        "timestep_s": float(gates["steady_timestep_s"]),
        "nan_detected": nan_detected,
        "warning_counts_before": warning_before.tolist(),
        "warning_counts_after": np.array(data.warning.number).tolist(),
    }
    if nan_detected:
        failures.append({"check": "nan", "detail": "non-finite state during simulation"})

    warnings_increased = bool(np.any(np.array(data.warning.number) > warning_before))
    checks["warning_increased"] = warnings_increased
    if warnings_increased:
        failures.append({"check": "warning", "detail": "MuJoCo warning counter increased"})

    if not anchored:
        limit = float(gates["steady_max_speed_m_s"])
        checks["max_speed_step10_m_s"] = speed_step10
        if speed_step10 is None or speed_step10 > limit:
            failures.append({"check": "speed", "detail": f"max speed at step 10 "
                             f"{speed_step10} > {limit}"})

        drift = 0.0
        if free_bodies and xpos_half is not None:
            drift = max(float(np.linalg.norm(data.xpos[b] - xpos_half[b]))
                        for b in free_bodies)
        checks["root_drift_1s_to_2s_m"] = round(drift, 9)
        if drift > float(gates["settle_drift_m"]):
            failures.append({"check": "drift",
                             "detail": f"root drift {drift:.6f} m > "
                                       f"{gates['settle_drift_m']}"})

    joint_drift = {}
    if qpos_half is not None:
        for jid in range(model.njnt):
            jtype = int(model.jnt_type[jid])
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, jid) or f"j{jid}"
            adr = int(model.jnt_qposadr[jid])
            if jtype == int(mujoco.mjtJoint.mjJNT_HINGE):
                delta = abs(float(data.qpos[adr] - qpos_half[adr]))
                limit = float(gates["settle_joint_drift_revolute_rad"])
            elif jtype == int(mujoco.mjtJoint.mjJNT_SLIDE):
                delta = abs(float(data.qpos[adr] - qpos_half[adr]))
                limit = float(gates["settle_joint_drift_prismatic_m"])
            else:
                continue
            joint_drift[name] = {"delta": round(delta, 9), "limit": limit,
                                 "ok": delta <= limit}
            if delta > limit:
                failures.append({"check": "joint_drift", "joint": name,
                                 "detail": f"{delta:.6f} > {limit}"})
    checks["joint_drift"] = joint_drift

    return {"ok": not failures, "checks": checks, "failures": failures}
