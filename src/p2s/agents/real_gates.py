"""Phase 6 P2: real-photo budget/wall-clock configuration loader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = ROOT / "configs" / "real_gates.yaml"


def load_real_gates(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else DEFAULT_PATH
    try:
        import yaml

        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception:
        data = {}
    section = dict(data.get("tabletop") or {})
    return {
        "max_repair_rounds": int(section.get("max_repair_rounds", 3)),
        "repair_round_wall_seconds": float(
            section.get("repair_round_wall_seconds", 1200.0)),
        "scene_wall_seconds": float(section.get("scene_wall_seconds", 10800.0)),
        "object_wall_seconds": float(section.get("object_wall_seconds", 1800.0)),
        "coordinator_max_calls": int(section.get("coordinator_max_calls", 64)),
        "object_max_calls": int(section.get("object_max_calls", 24)),
        "desktop_segmentation": str(
            section.get("desktop_segmentation", "color_seed_samhq")),
        "allow_unmeasured_repair": bool(
            section.get("allow_unmeasured_repair", True)),
        "duplicate_centres": str(section.get("duplicate_centres", "keep_all_instances")),
        "source": str(target),
    }
