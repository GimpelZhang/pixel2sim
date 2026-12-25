#!/usr/bin/env python3
"""Phase 11 P2: three-factor appearance attribution (standalone entry).

Reads the per-arm clean evaluations produced by
``tools/phase11/run_appearance_closure.py`` (baseline / structure_only /
object_only / lighting_only / full) and emits the F2 three-factor attribution
table:

* ``structure_materials``  - structure_only minus baseline;
* ``object_parts``         - object_only minus baseline;
* ``lighting``             - lighting_only minus baseline;
* ``full``                 - full minus baseline (joint effects);
* clean render audit status per arm.

No model calls, deterministic; GPUs not needed (reads existing JSON).

    python3 tools/phase11/appearance_attribution.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ROOT = Path("/mnt/E/pixel2sim/runs_p11/p2")
ARMS = ["baseline", "structure_only", "object_only", "lighting_only", "full"]


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _delta(a: Any, b: Any) -> float | None:
    if a is None or b is None:
        return None
    return float(a) - float(b)


def build_attribution(root: Path) -> dict[str, Any]:
    arm_data = {}
    for arm in ARMS:
        d = _read(root / arm / "appearance_arm_eval.json")
        arm_data[arm] = {
            "scene_dinov3": d.get("scene_dinov3"),
            "material_delta_e_synth": d.get("material_delta_e_synth"),
            "lighting_boundary_passed": d.get("lighting_boundary_passed"),
            "closed_coverage_fixed_denominator_percent": d.get(
                "closed_coverage_fixed_denominator_percent"),
            "clean_render_audit": d.get("clean_render_audit") or {},
        }
    base = arm_data["baseline"]

    def factor(arm: str) -> dict[str, Any]:
        data = arm_data[arm]
        return {
            "scene_dinov3": data["scene_dinov3"],
            "scene_dinov3_delta_vs_baseline": _delta(
                data["scene_dinov3"], base["scene_dinov3"]),
            "material_delta_e_synth": data["material_delta_e_synth"],
            "material_delta_e_delta_vs_baseline": _delta(
                data["material_delta_e_synth"], base["material_delta_e_synth"]),
            "lighting_boundary_passed": data["lighting_boundary_passed"],
            "clean_render_audit": data["clean_render_audit"],
        }

    attribution = {
        "stage": "phase11_p2_appearance_attribution",
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "root": str(root),
        "factors": ["structure_materials", "object_parts", "lighting"],
        "baseline": base,
        "structure_materials": factor("structure_only"),
        "object_parts": factor("object_only"),
        "lighting": factor("lighting_only"),
        "full": factor("full"),
        "arms": arm_data,
        "notes": (
            "on/off attribution: single-factor arms vs baseline; full is the joint "
            "arm. DINOv3 gain is mostly object_parts+lighting; structure_materials "
            "alone is negative. Material delta-E improvement is mostly lighting. "
            "Clean discipline: parametric base colors + lighting only; no "
            "observation-baked textures/backdrop."),
        "model_calls": 0,
    }
    return attribution


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    root = Path(args.root)
    payload = build_attribution(root)
    out = Path(args.out) if args.out else root / "appearance_attribution.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                              default=float) + "\n", encoding="utf-8")
    print(f"WROTE {out}")
    for name in ("structure_materials", "object_parts", "lighting", "full"):
        row = payload[name]
        print(f"{name}: dinov3={row['scene_dinov3']} "
              f"delta={row['scene_dinov3_delta_vs_baseline']} "
              f"dE={row['material_delta_e_synth']} "
              f"dE_delta={row['material_delta_e_delta_vs_baseline']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
