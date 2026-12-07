"""Gate thresholds (T9) with conservative defaults for the first run."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_GATES_PATH = REPO_ROOT / "configs" / "gates.yaml"

DEFAULTS: dict[str, float] = {
    "penetration_tol_m": 0.002,
    "closure_gap_max_m": 0.005,
    "settle_drift_m": 0.002,
    "settle_joint_drift_prismatic_m": 0.002,
    "settle_joint_drift_revolute_rad": 0.02,
    "steady_max_speed_m_s": 5.0,
    "steady_steps": 1000,
    "steady_timestep_s": 0.002,
    "floor_friction": 0.6,
}


class GatesError(ValueError):
    pass


def load_gates(path: str | Path | None = None) -> dict[str, float]:
    path = Path(path) if path else DEFAULT_GATES_PATH
    gates = dict(DEFAULTS)
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for key, value in data.items():
            if not isinstance(value, (int, float)):
                raise GatesError(f"gate {key!r} must be numeric")
            gates[key] = float(value)
    missing = [k for k in DEFAULTS if k not in gates]
    if missing:
        raise GatesError(f"missing gates: {missing}")
    return gates
