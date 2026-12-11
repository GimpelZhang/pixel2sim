"""Budget policy loading and wall-clock accounting for the Phase 3 agents (P5)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def role_limits(role: str, config_path: str | Path | None = None) -> dict[str, float]:
    from p2s.agents.llm_client import load_agent_config

    config = load_agent_config(config_path)
    key = "scene_coordinator" if role == "coordinator" else "object_author"
    entry = (config.get("agents") or {}).get(key) or {}
    budget = entry.get("budget") or {}
    timeouts = entry.get("timeouts") or {}
    return {
        "max_calls": int(budget.get("max_calls", 64 if role == "coordinator" else 24)),
        "finish_reserve_calls": int(budget.get("finish_reserve_calls", 8 if role == "coordinator" else 4)),
        "wall_seconds": float(timeouts.get("wall_seconds", 10800 if role == "coordinator" else 1800)),
        "finish_reserve_seconds": float(timeouts.get("finish_reserve_seconds", 300)),
    }


@dataclass
class TimeBudget:
    wall_seconds: float
    finish_reserve_seconds: float = 0.0
    started_mono: float = field(default_factory=time.monotonic)

    @property
    def elapsed_s(self) -> float:
        return time.monotonic() - self.started_mono

    @property
    def remaining_s(self) -> float:
        return max(0.0, self.wall_seconds - self.elapsed_s)

    @property
    def in_finish_phase(self) -> bool:
        return self.remaining_s <= self.finish_reserve_seconds

    @property
    def expired(self) -> bool:
        return self.remaining_s <= 0.0

    def to_dict(self) -> dict[str, float]:
        return {"wall_seconds": self.wall_seconds,
                "elapsed_s": round(self.elapsed_s, 3),
                "remaining_s": round(self.remaining_s, 3),
                "in_finish_phase": self.in_finish_phase,
                "expired": self.expired}


def time_budget_for(role: str, config_path: str | Path | None = None,
                    wall_seconds: float | None = None,
                    finish_reserve_seconds: float | None = None) -> TimeBudget:
    limits = role_limits(role, config_path)
    return TimeBudget(
        wall_seconds if wall_seconds is not None else limits["wall_seconds"],
        finish_reserve_seconds if finish_reserve_seconds is not None
        else limits["finish_reserve_seconds"],
    )
