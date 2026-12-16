"""Appearance fitting: lights and material base colours (Phase 4 P6, A.2.4).

Simplified paper A.2.4:

  * place a small set of area/point lights above the observed floor rectangle;
  * fit one global light intensity so the rendered median luminance matches the
    photo (binary search on the intensity scale);
  * scale each material's base colour by ``photo median / render median`` only
    when at least three views agree (log-brightness spread <= 0.35), and clamp
    the change to 0.2-5x;
  * refit the light after material changes.

The module keeps rendering behind a callback so the fitting logic is testable
without a GPU.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np

MATERIAL_MIN_SCALE = 0.2
MATERIAL_MAX_SCALE = 5.0
MATERIAL_MIN_VIEWS = 3
MATERIAL_MAX_LOG_SPREAD = 0.35


def luminance(rgb: np.ndarray) -> np.ndarray:
    rgb = np.asarray(rgb, dtype=np.float64)
    if rgb.shape[-1] < 3:
        raise ValueError("luminance expects an RGB image")
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def median_color(rgb: np.ndarray, mask: np.ndarray | None = None
                 ) -> tuple[float, float, float]:
    rgb = np.asarray(rgb, dtype=np.float64)
    if mask is not None:
        mask = np.asarray(mask, dtype=bool)
        pixels = rgb[mask]
    else:
        pixels = rgb.reshape(-1, 3)
    if pixels.size == 0:
        return (0.0, 0.0, 0.0)
    return tuple(float(v) for v in np.median(pixels, axis=0))


def brightness_error(observed: Mapping[str, np.ndarray],
                     rendered: Mapping[str, np.ndarray],
                     masks: Mapping[str, np.ndarray] | None = None) -> float:
    """Median relative luminance error over views (0 is perfect)."""
    errors = []
    for name, obs in observed.items():
        if name not in rendered:
            continue
        mask = (masks or {}).get(name)
        obs_luma = luminance(np.asarray(obs))
        ren_luma = luminance(np.asarray(rendered[name]))
        if mask is not None:
            mask = np.asarray(mask, dtype=bool)
            if not mask.any():
                continue
            obs_median = float(np.median(obs_luma[mask]))
            ren_median = float(np.median(ren_luma[mask]))
        else:
            obs_median = float(np.median(obs_luma))
            ren_median = float(np.median(ren_luma))
        if obs_median <= 1e-9:
            continue
        errors.append(abs(obs_median - ren_median) / obs_median)
    return float(np.median(errors)) if errors else float("nan")


def color_error(observed: Mapping[str, np.ndarray],
                rendered: Mapping[str, np.ndarray],
                masks: Mapping[str, np.ndarray] | None = None) -> float:
    """Median per-view Euclidean RGB-median error, normalised by 255."""
    errors = []
    for name, obs in observed.items():
        if name not in rendered:
            continue
        mask = (masks or {}).get(name)
        obs_color = np.asarray(median_color(obs, mask))
        ren_color = np.asarray(median_color(rendered[name], mask))
        errors.append(float(np.linalg.norm(obs_color - ren_color)) / 255.0)
    return float(np.median(errors)) if errors else float("nan")


def fit_light_intensity(render_fn: Callable[[float], Mapping[str, np.ndarray]],
                        observed: Mapping[str, np.ndarray],
                        masks: Mapping[str, np.ndarray] | None = None,
                        *, initial: float = 1.0, iterations: int = 6,
                        bounds: tuple[float, float] = (0.05, 50.0)
                        ) -> dict[str, Any]:
    """Binary-search a global light scale on log brightness error."""
    low, high = math.log(bounds[0]), math.log(bounds[1])
    best = None
    history = []
    for _ in range(max(1, iterations)):
        middle = (low + high) / 2.0
        intensity = math.exp(middle)
        rendered = render_fn(intensity)
        error = brightness_error(observed, rendered, masks)
        history.append({"intensity": intensity, "error": error})
        if best is None or error < best["error"]:
            best = {"intensity": intensity, "error": error}
        # Rendered luminance rises with intensity; adjust in log space.
        # Use the same masked object pixels as the error when masks exist (an
        # unmasked whole-image median is dominated by black/background pixels
        # and can send the search in the wrong direction).
        def _median_luma(images):
            values = []
            for name, image in images.items():
                luma = luminance(np.asarray(image))
                mask = (masks or {}).get(name)
                if mask is not None:
                    mask = np.asarray(mask, dtype=bool)
                    if mask.any():
                        values.append(float(np.median(luma[mask])))
                else:
                    values.append(float(np.median(luma)))
            return float(np.median(values)) if values else 0.0

        obs_luma = _median_luma(observed)
        ren_luma = _median_luma(rendered)
        if ren_luma <= 1e-9:
            low = middle
        elif ren_luma < obs_luma:
            low = middle
        else:
            high = middle
    return {"intensity": best["intensity"], "error": best["error"],
            "history": history}


def material_scales(per_view_ratios: Mapping[str, Mapping[str, Sequence[float]]]
                    ) -> dict[str, Any]:
    """Per-material RGB scale when the views agree; rejects inconsistent ones.

    ``per_view_ratios`` maps view -> material -> [ratio_r, ratio_g, ratio_b].
    """
    materials: dict[str, dict[str, Any]] = {}
    for view, ratios in per_view_ratios.items():
        for material, values in ratios.items():
            materials.setdefault(material, {})[view] = np.asarray(values,
                                                                 dtype=float)
    accepted = {}
    rejected = {}
    for material, per_view in materials.items():
        if len(per_view) < MATERIAL_MIN_VIEWS:
            rejected[material] = {"reason": "too_few_views",
                                  "views": len(per_view)}
            continue
        logs = np.log(np.clip(np.stack(list(per_view.values())),
                              MATERIAL_MIN_SCALE, MATERIAL_MAX_SCALE))
        spread = float(np.max(np.ptp(logs, axis=0)))
        if spread > MATERIAL_MAX_LOG_SPREAD:
            rejected[material] = {"reason": "inconsistent_views",
                                  "log_spread": spread}
            continue
        scale = np.exp(np.median(logs, axis=0))
        scale = np.clip(scale, MATERIAL_MIN_SCALE, MATERIAL_MAX_SCALE)
        accepted[material] = {"scale": [float(v) for v in scale],
                              "views": sorted(per_view),
                              "log_spread": spread}
    return {"accepted": accepted, "rejected": rejected}


def apply_material_scales(xml_path: str | Any, scales: Mapping[str, Mapping[str, Any]],
                          out_path: str | Any | None = None) -> dict[str, Any]:
    """Scale ``<material rgba>`` in scene.xml; returns the applied materials."""
    if isinstance(xml_path, ET.ElementTree):
        tree = xml_path
    else:
        tree = ET.parse(str(xml_path))
    root = tree.getroot()
    applied = {}
    for material in root.iter("material"):
        name = material.get("name")
        if name not in scales:
            continue
        rgba = material.get("rgba") or "0.5 0.5 0.5 1"
        values = [float(v) for v in rgba.split()]
        scale = scales[name]["scale"] if isinstance(scales[name], Mapping) else scales[name]
        values[:3] = [float(np.clip(values[i] * float(scale[i]), 0.0, 1.0))
                      for i in range(3)]
        material.set("rgba", " ".join(f"{v:.6g}" for v in values))
        applied[name] = {"rgba": values, "scale": list(scale)}
    if not isinstance(xml_path, ET.ElementTree):
        tree.write(str(out_path if out_path is not None else xml_path),
                   encoding="utf-8", xml_declaration=False)
    return {"applied": applied}


def add_area_lights(xml_path: str | Any, footprint: Sequence[float],
                    *, height_m: float = 2.6, columns: int = 3,
                    rows: int = 1, intensity: float = 1.0,
                    out_path: str | Any | None = None) -> dict[str, Any]:
    """Add simple lights above the observed floor rectangle.

    ``footprint`` is ``[xmin, ymin, xmax, ymax]``.  MuJoCo point lights stand in
    for the paper's area lights; the intensity is fitted afterwards.
    """
    tree = xml_path if isinstance(xml_path, ET.ElementTree) else ET.parse(str(xml_path))
    root = tree.getroot()
    worldbody = root.find("worldbody")
    if worldbody is None:
        raise ValueError("scene has no worldbody")
    xmin, ymin, xmax, ymax = (float(v) for v in footprint)
    positions = []
    for row in range(max(1, rows)):
        for column in range(max(1, columns)):
            x = xmin + (xmax - xmin) * (column + 0.5) / max(1, columns)
            y = ymin + (ymax - ymin) * (row + 0.5) / max(1, rows)
            positions.append((x, y, float(height_m)))
    added = []
    for index, (x, y, z) in enumerate(positions):
        ET.SubElement(worldbody, "light", {
            "name": f"p4_area_{index}",
            "pos": f"{x:.6g} {y:.6g} {z:.6g}",
            "dir": "0 0 -1",
            "diffuse": f"{intensity:.6g} {intensity:.6g} {intensity:.6g}",
            "specular": "0.05 0.05 0.05",
            "castshadow": "false",
        })
        added.append({"name": f"p4_area_{index}", "pos": [x, y, z]})
    if not isinstance(xml_path, ET.ElementTree):
        tree.write(str(out_path if out_path is not None else xml_path),
                   encoding="utf-8", xml_declaration=False)
    return {"lights": added, "intensity": intensity}


def scale_light_intensity(xml_path: str | Any, intensity: float,
                          out_path: str | Any | None = None) -> None:
    tree = xml_path if isinstance(xml_path, ET.ElementTree) else ET.parse(str(xml_path))
    for light in tree.getroot().iter("light"):
        if (light.get("name") or "").startswith("p4_area_"):
            light.set("diffuse", f"{intensity:.6g} {intensity:.6g} {intensity:.6g}")
    if not isinstance(xml_path, ET.ElementTree):
        tree.write(str(out_path if out_path is not None else xml_path),
                   encoding="utf-8", xml_declaration=False)
