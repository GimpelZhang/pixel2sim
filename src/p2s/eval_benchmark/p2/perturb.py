"""P9 perturbation: constants x (1+u); pose rotated by `pose_deg`."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from p2s.optimizer.params import bounds_for


def perturb(program_path: str | Path, seed: int,
            base_values: Mapping[str, float] | None = None,
            base_pose: Mapping[str, Any] | None = None,
            magnitude: float = 0.2, pose_deg: float = 10.0
            ) -> dict[str, Any]:
    from p2s.dsl.twin.scene import run_program

    spec = run_program(program_path, None)
    rng = np.random.default_rng(seed)
    values = dict(base_values) if base_values else {
        name: float(meta["value"]) for name, meta in spec.params.items()}
    perturbed = {}
    bounds = {}
    for name, meta in spec.params.items():
        b = bounds_for(name, meta)
        bounds[name] = [b.lo, b.hi]
        u = float(rng.uniform(-magnitude, magnitude))
        value = float(values.get(name, b.initial)) * (1.0 + u)
        perturbed[name] = min(max(value, b.lo), b.hi)

    pose = dict(base_pose or {"rpy": [0.0, 0.0, 0.0], "xyz": [0.0, 0.0, 0.0]})
    axis = rng.normal(size=3)
    axis /= max(np.linalg.norm(axis), 1e-12)
    angle = math.radians(pose_deg)
    from scipy.spatial.transform import Rotation
    base_rot = Rotation.from_euler("xyz", [float(v) for v in pose.get("rpy", (0, 0, 0))])
    rot = Rotation.from_rotvec(axis * angle) * base_rot
    rpy = rot.as_euler("xyz")
    out_pose = {"rpy": [float(v) for v in rpy],
                "xyz": [float(v) for v in pose.get("xyz", (0, 0, 0))]}
    return {"seed": int(seed), "parameters": perturbed, "pose": out_pose,
            "base_values": {k: float(v) for k, v in values.items()},
            "base_pose": pose, "bounds": bounds}


def write_perturbation(result: dict[str, Any], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return path
