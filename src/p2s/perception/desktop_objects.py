"""Phase 6 P2: real-tabletop segmentation (colour seed + SAM-HQ).

Small tabletop props (cans, small boxes, tools, clamps) are the failure mode
of pure SAM 3 / SAM-HQ prompts on real photos: masks leak into the textured
tabletop or miss the object entirely.  This module combines:

* the Phase 3 colour-seed mechanism (a colour distribution -> connected
  component), seeded from the SAM-HQ mask when present, otherwise from the
  nearest-depth foreground pixels in the narrowed ROI;
* SAM-HQ masks as the fallback / large-object prior.

Small objects prefer the colour-seeded component over a leaking SAM mask.
The ROI itself is narrowed to the observed foreground depth/colour extent
instead of a full quadrant.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
from scipy import ndimage

DEFAULT_LAB_TOLERANCE = 22.0
DEFAULT_SMALL_AREA_PX = 2500
DEFAULT_MIN_AREA_PX = 25
DEFAULT_ROI_PAD_FRACTION = 0.12


def _srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """Vectorised sRGB (0..1 or 0..255) -> CIELAB (D65)."""
    rgb = np.asarray(rgb, dtype=np.float64)
    if rgb.max() > 1.5:
        rgb = rgb / 255.0
    linear = np.where(rgb <= 0.04045, rgb / 12.92,
                      ((rgb + 0.055) / 1.055) ** 2.4)
    r, g, b = linear[..., 0], linear[..., 1], linear[..., 2]
    x = r * 0.4124564 + g * 0.3575761 + b * 0.1804375
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = r * 0.0193339 + g * 0.1191920 + b * 0.9503041
    xyz = np.stack([x / 0.95047, y / 1.00000, z / 1.08883], axis=-1)

    def _f(t: np.ndarray) -> np.ndarray:
        delta = 6.0 / 29.0
        return np.where(t > delta ** 3, np.cbrt(t),
                        t / (3.0 * delta ** 2) + 4.0 / 29.0)

    fx, fy, fz = (_f(xyz[..., i]) for i in range(3))
    lab = np.stack([116.0 * fy - 16.0, 500.0 * (fx - fy),
                    200.0 * (fy - fz)], axis=-1)
    return lab.astype(np.float32)


def narrow_region(mask: np.ndarray, *, pad_px: int = 8
                  ) -> tuple[int, int, int, int] | None:
    """Narrowed ROI bbox ``(x0, y0, x1, y1)`` around a mask/foreground."""
    mask = np.asarray(mask, dtype=bool)
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    height, width = mask.shape
    return (max(0, int(xs.min()) - pad_px), max(0, int(ys.min()) - pad_px),
            min(width, int(xs.max()) + 1 + pad_px),
            min(height, int(ys.max()) + 1 + pad_px))


def _foreground_seed(image: np.ndarray, depth: np.ndarray | None,
                     roi: tuple[int, int, int, int]) -> np.ndarray | None:
    x0, y0, x1, y1 = roi
    crop = image[y0:y1, x0:x1]
    if crop.size == 0:
        return None
    if depth is not None and depth.shape[:2] == image.shape[:2]:
        dcrop = depth[y0:y1, x0:x1]
        valid = np.isfinite(dcrop) & (dcrop > 0.05)
        if valid.any():
            values = dcrop[valid]
            minimum = float(np.min(values))
            median = float(np.median(values))
            cutoff = minimum + max(0.03, 0.10 * (median - minimum))
            near = valid & (dcrop <= cutoff)
            if int(near.sum()) >= 10:
                # Use the near-foreground pixels themselves as the colour seed
                # (a dilated disk would mix in background colours).
                return crop[near]
    h, w = crop.shape[:2]
    return crop[h // 3:max(h // 3 + 1, 2 * h // 3),
                w // 3:max(w // 3 + 1, 2 * w // 3)].reshape(-1, 3)


def color_seed_mask(image: np.ndarray, *, sam_mask: np.ndarray | None = None,
                    depth: np.ndarray | None = None,
                    lab_tolerance: float = DEFAULT_LAB_TOLERANCE,
                    min_area_px: int = DEFAULT_MIN_AREA_PX,
                    pad_fraction: float = DEFAULT_ROI_PAD_FRACTION
                    ) -> tuple[np.ndarray, dict[str, Any]]:
    """Colour-seeded mask in a narrowed ROI; returns (mask, diagnostics)."""
    image = np.asarray(image)
    height, width = image.shape[:2]
    lab = _srgb_to_lab(image)
    sam = (np.asarray(sam_mask, dtype=bool)
           if sam_mask is not None and np.asarray(sam_mask).shape == (height, width)
           else np.zeros((height, width), dtype=bool))
    roi = narrow_region(sam, pad_px=0) if sam.any() else None
    if roi is None and depth is not None and depth.shape[:2] == (height, width):
        valid = np.isfinite(depth) & (depth > 0.05)
        roi = narrow_region(valid, pad_px=0)
    if roi is None:
        roi = (0, 0, width, height)
    pad_x = int(round((roi[2] - roi[0]) * pad_fraction))
    pad_y = int(round((roi[3] - roi[1]) * pad_fraction))
    roi = (max(0, roi[0] - pad_x), max(0, roi[1] - pad_y),
           min(width, roi[2] + pad_x), min(height, roi[3] + pad_y))
    x0, y0, x1, y1 = roi
    seed_pixels = None
    source = "sam_mask"
    if sam.any():
        sam_lab = lab[sam]
        # If SAM leaks into the background, its median colour is background.
        # Contrast the mask pixels against the ROI border ring and seed from
        # the contrasting foreground pixels when enough of them exist.
        ring_parts = [lab[y0:y1, x0:min(x0 + 2, x1)],
                      lab[y0:y1, max(x1 - 2, x0):x1],
                      lab[y0:min(y0 + 2, y1), x0:x1],
                      lab[max(y1 - 2, y0):y1, x0:x1]]
        ring = np.concatenate([part.reshape(-1, 3) for part in ring_parts
                               if part.size], axis=0)
        if len(ring):
            ring_lab = np.median(ring, axis=0)
            contrast = sam_lab[
                np.linalg.norm(sam_lab - ring_lab, axis=-1)
                > 2.0 * float(lab_tolerance)]
            if len(contrast) > 0.5 * len(sam_lab):
                # Most SAM pixels differ from the border: the border is not a
                # clean background reference (object touches the ROI edge).
                seed_pixels = sam_lab
            elif len(contrast) >= int(min_area_px):
                seed_pixels = contrast
                source = "sam_mask_foreground_contrast"
            else:
                seed_pixels = sam_lab
        else:
            seed_pixels = sam_lab
    else:
        pixels = _foreground_seed(image, depth, roi)
        source = "foreground_depth_seed"
        if pixels is not None and len(pixels):
            seed_pixels = _srgb_to_lab(pixels)
    if seed_pixels is None or len(seed_pixels) == 0:
        return sam, {"roi": list(roi), "seed_source": None, "area": int(sam.sum())}
    seed_lab = np.median(np.asarray(seed_pixels, dtype=np.float32), axis=0)
    roi_lab = lab[y0:y1, x0:x1]
    distance = np.linalg.norm(roi_lab - seed_lab, axis=-1)
    candidate = np.zeros((height, width), dtype=bool)
    candidate[y0:y1, x0:x1] = distance <= float(lab_tolerance)
    labels, count = ndimage.label(candidate)
    best = np.zeros((height, width), dtype=bool)
    best_score = -1.0
    for label in range(1, count + 1):
        component = labels == label
        area = int(component.sum())
        if area < int(min_area_px):
            continue
        if area > int(0.6 * (x1 - x0) * (y1 - y0)):
            continue
        overlap = int((component & sam).sum()) if sam.any() else area
        # Prefer components overlapping the SAM mask; otherwise largest near ROI centre.
        score = overlap * 10.0 + area if sam.any() else area
        if score > best_score:
            best = component
            best_score = score
    area = int(best.sum())
    return best, {
        "roi": list(roi), "seed_source": source,
        "seed_lab": [round(float(v), 2) for v in seed_lab],
        "area": area, "candidate_area": int(candidate.sum()),
        "components": int(count),
    }


def refine_masks_with_color_seed(
        sam_masks: Mapping[str, np.ndarray],
        images: Mapping[str, np.ndarray],
        depths: Mapping[str, np.ndarray] | None = None,
        *, small_area_px: int = DEFAULT_SMALL_AREA_PX,
        lab_tolerance: float = DEFAULT_LAB_TOLERANCE,
        min_area_px: int = DEFAULT_MIN_AREA_PX) -> dict[str, Any]:
    """Combine SAM-HQ masks with the colour-seeded mask per view.

    Small masks (area <= ``small_area_px``) prefer the colour-seeded component
    when it is plausible; larger masks keep the SAM mask unless the colour
    component covers a substantial overlapping region (hole/leak repair).
    """
    out: dict[str, np.ndarray] = {}
    diagnostics: dict[str, Any] = {}
    depths = depths or {}
    for name, image in images.items():
        sam = np.asarray(sam_masks.get(name, np.zeros(image.shape[:2], dtype=bool)),
                         dtype=bool)
        if sam.shape != image.shape[:2]:
            sam = np.zeros(image.shape[:2], dtype=bool)
        sam_area = int(sam.sum())
        depth = depths.get(name)
        seed_mask, diag = color_seed_mask(
            image, sam_mask=sam if sam_area > 0 else None, depth=depth,
            lab_tolerance=lab_tolerance, min_area_px=min_area_px)
        seed_area = int(seed_mask.sum())
        chosen = sam
        rule = "sam_hq"
        if seed_area >= min_area_px:
            if sam_area == 0:
                chosen, rule = seed_mask, "color_seed_fill"
            elif sam_area <= int(small_area_px):
                overlap = int((seed_mask & sam).sum())
                if overlap > 0 or seed_area <= 4 * sam_area:
                    chosen, rule = seed_mask, "color_seed_small"
            elif seed_area >= 0.35 * sam_area:
                inter = int((seed_mask & sam).sum())
                union = int((seed_mask | sam).sum())
                iou = inter / max(union, 1)
                if iou < 0.85:
                    chosen, rule = seed_mask, "color_seed_repair"
        out[name] = chosen
        diagnostics[name] = {
            **diag, "sam_area": sam_area, "seed_area": seed_area,
            "final_area": int(chosen.sum()), "rule": rule}
    return {"masks": out, "diagnostics": diagnostics}
