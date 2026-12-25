"""Phase 13 P3: real-domain material / photometric calibration (F3②③ lever).

Wraps the clean parametric appearance pipeline for YCB v9:

1. ``fit_materials_v2.fit_run_v2`` — per-geom median colour fit from the
   observed views (clean: observation pixels enter fitted scalar colours only);
2. optional **material prior transfer** — blend each object geom's fitted
   colour toward the public-texture prior category mean (wood / stone /
   fabric) with a bounded weight (default off; ablation parameter);
3. ``apply_materials.fit_scene(..., lighting_gain_mode="balanced")`` — per-view
   exposure-aware scalar lighting gain minimising the median per-view relative
   luminance error, with a configurable number of lighting iterations.

GT-free runtime, deterministic, zero model calls.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

DEFAULT_LIGHTING_ITERATIONS = 6
DEFAULT_FIT_ITERATIONS = 8
DEFAULT_LAB_ITERATIONS = 3
DEFAULT_PRIOR_WEIGHT = 0.0


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                               default=float) + "\n", encoding="utf-8")


def _srgb_to_linear(v: float) -> float:
    v = max(0.0, min(1.0, float(v)))
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def prior_category_for_plan_category(category: str | None) -> str | None:
    text = str(category or "").lower()
    if not text:
        return None
    if any(w in text for w in ("fabric", "cloth", "towel", "sponge", "spatula")):
        return "fabric"
    if any(w in text for w in ("stone", "ceramic", "can", "bottle", "bowl",
                               "mug", "cup", "jar", "metal", "drill", "tool",
                               "cracker", "box", "package")):
        return "stone"
    if any(w in text for w in ("wood", "board", "block", "banana", "fruit")):
        return "wood"
    return None


def transfer_material_prior(run_dir: str | Path,
                            prior_library: Mapping[str, Any] | None,
                            weight: float = DEFAULT_PRIOR_WEIGHT) -> dict[str, Any]:
    """Blend fitted geom colours toward the prior category mean colours."""
    run_dir = Path(run_dir)
    w = max(0.0, min(0.3, float(weight)))
    params_path = run_dir / "appearance_params.json"
    params = _read(params_path)
    if not params or not prior_library or w <= 0.0:
        return {"applied": False, "weight": w, "n_updated": 0}
    plan = _read(run_dir / "scene" / "plan.json")
    object_cat = {str(e.get("object_id")): str(e.get("category") or "")
                  for e in plan.get("objects") or []}
    cats = prior_library.get("categories") or {}
    updated = 0
    for geom, entry in (params.get("materials") or {}).items():
        oid = str(geom).split("__", 1)[0]
        cat = prior_category_for_plan_category(object_cat.get(oid, geom))
        if not cat or cat not in cats:
            continue
        mean_rgb = ((cats[cat].get("fit_params") or {}).get("mean_rgb") or [])
        if len(mean_rgb) != 3:
            continue
        rgba = list(entry.get("rgba") or [])
        if len(rgba) < 3:
            continue
        prior_lin = [_srgb_to_linear(float(v)) for v in mean_rgb]
        entry["rgba"] = [
            float((1.0 - w) * float(rgba[i]) + w * prior_lin[i]) for i in range(3)
        ] + [1.0]
        entry["prior_transfer"] = {"prior_category": cat, "weight": w}
        updated += 1
    _write(params_path, params)
    return {"applied": updated > 0, "weight": w, "n_updated": updated}


def calibrate_scene(run_dir: str | Path, cameras_path: str | Path,
                    scene_dir: str | Path, raw_dir: str | Path,
                    out_dir: str | Path, *,
                    prior_library: Mapping[str, Any] | None = None,
                    prior_weight: float = DEFAULT_PRIOR_WEIGHT,
                    fit_iterations: int = DEFAULT_FIT_ITERATIONS,
                    lab_iterations: int = DEFAULT_LAB_ITERATIONS,
                    lighting_iterations: int = DEFAULT_LIGHTING_ITERATIONS
                    ) -> dict[str, Any]:
    """Full real-domain material + balanced-lighting calibration for one scene."""
    from p2s.appearance.apply_materials import fit_scene
    from p2s.appearance.fit_materials_v2 import fit_run_v2

    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    fit_run_v2(run_dir, cameras_path, scene_dir, raw_dir,
               fit_iterations=int(fit_iterations))
    transfer = transfer_material_prior(raw_dir, prior_library,
                                       weight=prior_weight)
    params = fit_scene(raw_dir, cameras_path, scene_dir, out_dir,
                       fit_structure=False, fit_objects=False,
                       fit_lighting=True,
                       lighting_iterations=int(lighting_iterations),
                       lighting_gain_mode="balanced")
    params["real_photometric"] = {
        "stage": "phase13_p3_real_photometric",
        "fit_iterations": int(fit_iterations),
        "lighting_iterations": int(lighting_iterations),
        "lighting_gain_mode": "balanced",
        "material_prior_transfer": transfer,
    }
    _write(out_dir / "appearance_params.json", params)
    lighting_gains = [h.get("gain") for h in params.get("fitting_history") or []
                      if h.get("phase") == "lighting"]
    return {
        "scene_id": Path(run_dir).name,
        "out_dir": str(out_dir),
        "n_materials": len(params.get("materials") or {}),
        "lighting_gains": lighting_gains,
        "material_prior_transfer": transfer,
        "model_calls": 0,
    }
