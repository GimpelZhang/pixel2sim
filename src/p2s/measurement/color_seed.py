"""Colour-seeded masks for the two synthetic free objects (Phase 3 C5 repair).

SAM 3 text prompts give no usable instance mask for the small counter objects
(most views empty, the single hit covering the whole counter area), so the
depth-region fallback returned 2-3 m boxes.  The two free objects are rendered
by ``tools/phase3_render_scenes.py`` with fixed colours; this module turns that
colour prior into per-view masks, and the normal carving/association path does
the measurement.

The masks are only a *seed*: association still requires at least two views
whose projected boxes agree, and the carved box is checked against a plausible
free-object size before it is accepted.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import numpy as np

# RGBA of the free objects in phase3_render_scenes.py: box = pure green,
# cylinder = pure blue.  Both are deliberately rare in kitchen scenes.
FREE_OBJECT_COLORS = {
    "box": (0.0, 1.0, 0.0),
    "cylinder": (0.0, 0.0, 1.0),
}

# A free object is a small item; anything larger is a same-coloured fixture.
MAX_FREE_EXTENT_M = 0.35
MIN_COMPONENT_PIXELS = 20


def free_object_color(category: str | None, object_id: str | None) -> tuple[float, float, float] | None:
    """Map a plan category/id to the render colour of the synthetic free object."""
    text = f"{category or ''} {object_id or ''}".lower()
    if "box" in text:
        return FREE_OBJECT_COLORS["box"]
    if any(word in text for word in ("cylinder", "pot", "cup", "can")):
        return FREE_OBJECT_COLORS["cylinder"]
    return None


def rgb_to_hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorised RGB (0..1) to hue/saturation/value."""
    rgb = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    maxc = rgb.max(axis=-1)
    minc = rgb.min(axis=-1)
    delta = maxc - minc
    safe = np.where(delta > 1e-6, delta, 1.0)
    rc = (maxc - r) / safe
    gc = (maxc - g) / safe
    bc = (maxc - b) / safe
    hue = np.where(maxc == r, bc - gc,
                   np.where(maxc == g, 2.0 + rc - bc, 4.0 + gc - rc)) / 6.0
    hue = np.mod(hue, 1.0)
    sat = np.where(maxc > 1e-6, delta / np.maximum(maxc, 1e-6), 0.0)
    return hue.astype(np.float32), sat.astype(np.float32), maxc.astype(np.float32)


def color_mask(image: np.ndarray, seed: tuple[float, float, float], *,
               hue_tol: float = 0.08, sat_min: float = 0.30,
               val_min: float = 0.08, val_max: float = 1.0,
               rgb_tol: float = 0.90) -> np.ndarray:
    """Pixels whose colour is close to ``seed`` under lighting/shading."""
    rgb = np.asarray(image, dtype=np.float32)
    if rgb.max() > 1.5:
        rgb = rgb / 255.0
    seed_rgb = np.asarray(seed, dtype=np.float32)
    seed_hsv = rgb_to_hsv(seed_rgb.reshape(1, 1, 3))
    hue, sat, val = rgb_to_hsv(rgb)
    dh = np.abs(hue - float(seed_hsv[0].ravel()[0]))
    dh = np.minimum(dh, 1.0 - dh)
    dist = np.linalg.norm(rgb - seed_rgb, axis=-1)
    return ((dh <= hue_tol) & (sat >= sat_min) & (val >= val_min)
            & (val <= val_max) & (dist <= rgb_tol))


def _backproject(mask: np.ndarray, depth: np.ndarray,
                 view: Mapping[str, Any]) -> np.ndarray:
    from p2s.measurement.carving import backproject_view

    return backproject_view(mask, depth.astype(np.float32), view)


def _plausible_component(mask: np.ndarray, depth: np.ndarray,
                         view: Mapping[str, Any]) -> np.ndarray:
    """Keep only components whose 3D extent fits a small free object."""
    from scipy import ndimage

    labels, count = ndimage.label(mask)
    if count == 0:
        return np.zeros_like(mask, dtype=bool)
    best = np.zeros_like(mask, dtype=bool)
    best_area = 0
    for label in range(1, count + 1):
        component = labels == label
        area = int(component.sum())
        if area < MIN_COMPONENT_PIXELS or area <= best_area:
            continue
        points = _backproject(component, depth, view)
        if len(points) < MIN_COMPONENT_PIXELS:
            continue
        extent = np.ptp(points, axis=0)
        if float(extent.max()) > MAX_FREE_EXTENT_M:
            continue
        # One free object per view: the largest plausible component wins.
        best = component
        best_area = area
    return best


def color_seed_masks(images: Mapping[str, np.ndarray],
                     depths: Mapping[str, np.ndarray],
                     views: Mapping[str, Mapping[str, Any]],
                     seed: tuple[float, float, float]) -> dict[str, np.ndarray]:
    """Per-view colour masks restricted to plausible small components."""
    masks: dict[str, np.ndarray] = {}
    for name, image in images.items():
        depth = depths.get(name)
        view = views.get(name)
        if depth is None or view is None:
            continue
        image = np.asarray(image)
        if image.shape[:2] != depth.shape[:2]:
            continue
        mask = color_mask(image, seed)
        mask = _plausible_component(mask, depth, view)
        if mask.any():
            masks[name] = mask
    return masks


def load_view_images(object_dir: str | Path,
                     view_names: set[str]) -> dict[str, np.ndarray]:
    """Load the RGB renders that belong to the evidence depth maps."""
    from PIL import Image

    object_dir = Path(object_dir)
    search = [object_dir / "observations", object_dir / "evidence" / "rgb",
              object_dir / "look"]
    images: dict[str, np.ndarray] = {}
    for directory in search:
        if not directory.is_dir():
            continue
        for name in view_names:
            if name in images:
                continue
            for suffix in (".png", ".jpg", ".jpeg"):
                path = directory / f"{name}{suffix}"
                if path.exists():
                    with Image.open(path) as image:
                        images[name] = np.asarray(image.convert("RGB"),
                                                  dtype=np.float32) / 255.0
                    break
    return images
