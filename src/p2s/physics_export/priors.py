"""Physics priors loading and validation (T7 uses T2's physics_priors.yaml)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PRIORS_PATH = REPO_ROOT / "configs" / "physics_priors.yaml"

DEFAULT_DENSITY = 600.0
DEFAULT_DAMPING = 0.05
DEFAULT_FRICTIONLOSS = 0.01
DEFAULT_STIFFNESS = 0.5
DEFAULT_ARMATURE = 0.0
DEFAULT_FRICTION = 0.5

DEFAULT_BEHAVIOR_MAP = {
    "friction_hold": {"damping_scale": 0.1, "frictionloss_scale": 10.0,
                      "stiffness": 0.0, "springref": "none"},
    "hold": {"damping_scale": 0.1, "frictionloss_scale": 10.0,
             "stiffness": 0.0, "springref": "none"},
    "glide": {"damping_scale": 0.02, "frictionloss_scale": 0.1,
              "stiffness": 0.0, "springref": "none"},
    "return": {"damping_scale": 1.0, "frictionloss_scale": 1.0,
               "stiffness": 0.5, "springref": "q0"},
    "center_return": {"damping_scale": 1.0, "frictionloss_scale": 1.0,
                      "stiffness": 0.5, "springref": "midpoint"},
}


class PriorsError(ValueError):
    pass


def _require_entry(group: str, name: str, entry: Any) -> dict[str, Any]:
    if not isinstance(entry, dict) or "value" not in entry:
        raise PriorsError(f"{group}.{name}: expected mapping with a 'value' key")
    if "source" not in entry:
        raise PriorsError(f"{group}.{name}: missing 'source'")
    if entry["source"] not in ("measured_from_dataset", "assumed"):
        raise PriorsError(f"{group}.{name}: unknown source {entry['source']!r}")
    value = entry["value"]
    if not isinstance(value, (int, float)) or value < 0:
        raise PriorsError(f"{group}.{name}: value must be a non-negative number")
    return entry


def validate_priors(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise PriorsError("priors root must be a mapping")
    if data.get("schema_version") != 1:
        raise PriorsError(f"unsupported priors schema_version: {data.get('schema_version')!r}")
    for group in ("material_density_kg_m3", "material_sliding_friction",
                  "joint_damping", "joint_frictionloss"):
        entries = data.get(group)
        if not isinstance(entries, dict) or not entries:
            raise PriorsError(f"{group} must be a non-empty mapping")
        for name, entry in entries.items():
            _require_entry(group, name, entry)
    budget = data.get("decomposition")
    if not isinstance(budget, dict):
        raise PriorsError("decomposition must be a mapping")
    for key in ("threshold", "max_convex_hull", "max_ch_vertex",
                "volume_ratio_min", "volume_ratio_max"):
        if key not in budget:
            raise PriorsError(f"decomposition.{key} missing")
    mapping = data.get("behavior_mode_to_mjcf")
    if not isinstance(mapping, dict):
        raise PriorsError("behavior_mode_to_mjcf must be a mapping")
    return data


def load_priors(path: str | Path | None = None) -> dict[str, Any]:
    path = Path(path) if path else DEFAULT_PRIORS_PATH
    if not path.exists():
        return fallback_priors()
    return validate_priors(yaml.safe_load(path.read_text(encoding="utf-8")))


def fallback_priors() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "source": "built-in fallback (no configs/physics_priors.yaml)",
        "samples": 0,
        "material_density_kg_m3": {
            "default": {"value": DEFAULT_DENSITY, "source": "assumed", "n": 0},
            "wood": {"value": DEFAULT_DENSITY, "source": "assumed", "n": 0},
            "metal": {"value": 2700.0, "source": "assumed", "n": 0},
            "plastic": {"value": 950.0, "source": "assumed", "n": 0},
        },
        "material_sliding_friction": {
            "default": {"value": DEFAULT_FRICTION, "source": "assumed", "n": 0},
        },
        "joint_damping": {
            "revolute": {"value": DEFAULT_DAMPING, "source": "assumed", "n": 0},
            "prismatic": {"value": DEFAULT_DAMPING, "source": "assumed", "n": 0},
            "continuous": {"value": DEFAULT_DAMPING, "source": "assumed", "n": 0},
        },
        "joint_frictionloss": {
            "revolute": {"value": DEFAULT_FRICTIONLOSS, "source": "assumed", "n": 0},
            "prismatic": {"value": DEFAULT_FRICTIONLOSS, "source": "assumed", "n": 0},
            "continuous": {"value": DEFAULT_FRICTIONLOSS, "source": "assumed", "n": 0},
        },
        "behavior_mode_to_mjcf": {
            mode: {**values, "source": "assumed"}
            for mode, values in DEFAULT_BEHAVIOR_MAP.items()
        },
        "decomposition": {
            "threshold": 0.03, "max_convex_hull": 20, "max_ch_vertex": 64,
            "threshold_fallback": 0.01,
            "volume_ratio_min": 0.85, "volume_ratio_max": 1.10,
        },
    }


def density_for(priors: dict[str, Any], material: str | None) -> tuple[float, str]:
    group = priors["material_density_kg_m3"]
    entry = group.get(material or "") or group.get("default")
    if entry is None:
        return DEFAULT_DENSITY, "assumed"
    return float(entry["value"]), entry.get("source", "assumed")


def friction_for(priors: dict[str, Any], material: str | None) -> tuple[float, str]:
    group = priors["material_sliding_friction"]
    entry = group.get(material or "") or group.get("default")
    if entry is None:
        return DEFAULT_FRICTION, "assumed"
    return float(entry["value"]), entry.get("source", "assumed")


def joint_props(priors: dict[str, Any], joint_type: str,
                behavior: str | None = None) -> dict[str, float]:
    damping_entry = priors["joint_damping"].get(joint_type, {"value": DEFAULT_DAMPING})
    friction_entry = priors["joint_frictionloss"].get(joint_type,
                                                      {"value": DEFAULT_FRICTIONLOSS})
    damping = float(damping_entry["value"])
    frictionloss = float(friction_entry["value"])
    stiffness = 0.0
    springref_mode = "none"
    if behavior:
        mapping = priors["behavior_mode_to_mjcf"].get(behavior)
        if mapping:
            damping *= float(mapping.get("damping_scale", 1.0))
            frictionloss *= float(mapping.get("frictionloss_scale", 1.0))
            stiffness = float(mapping.get("stiffness", 0.0))
            springref_mode = str(mapping.get("springref", "none"))
    return {"damping": damping, "frictionloss": frictionloss,
            "armature": DEFAULT_ARMATURE, "stiffness": stiffness,
            "springref_mode": springref_mode,
            "damping_source": damping_entry.get("source", "assumed"),
            "frictionloss_source": friction_entry.get("source", "assumed")}
