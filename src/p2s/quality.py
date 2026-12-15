"""Project-wide quality knobs (Phase 4 P1/P2).

``configs/quality.yaml`` holds mechanism parameters that are frozen for the
Phase 4 before/after comparisons: identifiability gating, parsimony, carving
rules and depth annealing.  Modules read it through this loader so a missing
file consistently means "use built-in defaults".
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import yaml

DEFAULT_PATH = Path("configs/quality.yaml")


def load_quality(path: str | Path | None = None) -> dict[str, Any]:
    candidate = Path(path) if path is not None else DEFAULT_PATH
    if candidate.exists():
        data = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
        return dict(data)
    return {}


def quality_section(name: str, path: str | Path | None = None,
                    defaults: Mapping[str, Any] | None = None) -> dict[str, Any]:
    data = dict(defaults or {})
    section = load_quality(path).get(name)
    if isinstance(section, Mapping):
        data.update(section)
    return data
