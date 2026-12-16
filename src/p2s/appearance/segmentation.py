"""Phase 5 P6: material segmentation and per-region appearance fitting.

Phase 4 fitted a single material scale per scene; every scene ended with one
whole-object material whose multi-view ratios failed the consistency gate.
Phase 5 segments the observed object pixels into colour/texture regions
(deterministic k-means in CIELAB), classifies each rendered geom into a region
by its observed median colour, writes one MuJoCo material per region and fits
an independent base-colour scale per region under the Phase 4 consistency
gate.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Mapping, Sequence

import numpy as np


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """Convert RGB in [0, 255] or [0, 1] to CIELAB (D65)."""
    array = np.asarray(rgb, dtype=np.float64)
    if array.size and array.max() > 1.5:
        array = array / 255.0
    array = np.clip(array, 0.0, 1.0)
    linear = np.where(array <= 0.04045,
                      array / 12.92,
                      ((array + 0.055) / 1.055) ** 2.4)
    matrix = np.array([[0.4124564, 0.3575761, 0.1804375],
                       [0.2126729, 0.7151522, 0.0721750],
                       [0.0193339, 0.1191920, 0.9503041]])
    xyz = linear @ matrix.T
    white = np.array([0.95047, 1.0, 1.08883])
    xyz = xyz / white
    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0

    def f(t: np.ndarray) -> np.ndarray:
        return np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)

    fx, fy, fz = f(xyz[..., 0]), f(xyz[..., 1]), f(xyz[..., 2])
    lightness = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    b = 200.0 * (fy - fz)
    return np.stack([lightness, a, b], axis=-1)


def _kmeans_pp_init(points: np.ndarray, k: int, rng: np.random.Generator
                    ) -> np.ndarray:
    n = len(points)
    centers = [points[int(rng.integers(0, n))]]
    distances = np.sum((points - centers[0]) ** 2, axis=1)
    for _ in range(1, k):
        total = float(distances.sum())
        if total <= 1e-15:
            centers.append(points[int(rng.integers(0, n))])
            continue
        probabilities = distances / total
        index = int(rng.choice(n, p=probabilities))
        centers.append(points[index])
        distances = np.minimum(distances,
                               np.sum((points - points[index]) ** 2, axis=1))
    return np.stack(centers)


def kmeans(points: np.ndarray, k: int, *, seed: int = 0,
           iterations: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic k-means; returns (centroids, labels)."""
    points = np.asarray(points, dtype=np.float64)
    if len(points) == 0:
        raise ValueError("kmeans needs at least one point")
    k = max(1, min(int(k), len(points)))
    rng = np.random.default_rng(int(seed))
    centers = _kmeans_pp_init(points, k, rng)
    labels = np.zeros(len(points), dtype=np.int64)
    for _ in range(max(1, int(iterations))):
        # Squared Euclidean distances, chunked to keep memory bounded.
        labels_new = np.empty(len(points), dtype=np.int64)
        chunk = 8192
        for start in range(0, len(points), chunk):
            block = points[start:start + chunk]
            distances = np.sum((block[:, None, :] - centers[None, :, :]) ** 2,
                               axis=-1)
            labels_new[start:start + chunk] = np.argmin(distances, axis=1)
        new_centers = centers.copy()
        for index in range(k):
            members = points[labels_new == index]
            if len(members):
                new_centers[index] = members.mean(axis=0)
        if np.allclose(new_centers, centers, atol=1e-7, rtol=0.0) and np.array_equal(
                labels_new, labels):
            labels = labels_new
            centers = new_centers
            break
        centers = new_centers
        labels = labels_new
    order = np.argsort(centers[:, 0])
    remap = np.empty(k, dtype=np.int64)
    remap[order] = np.arange(k)
    return centers[order], remap[labels]


def segment_pixels(rgb: np.ndarray, *, k: int = 2, seed: int = 0,
                   max_samples: int = 60000
                   ) -> dict[str, Any]:
    """Cluster image pixels into colour/material regions by CIELAB."""
    rgb = np.asarray(rgb, dtype=np.float64)
    pixels = rgb.reshape(-1, 3)
    if len(pixels) > max_samples:
        step = max(1, len(pixels) // max_samples)
        sample = pixels[::step]
    else:
        sample = pixels
    lab = srgb_to_lab(sample)
    centers, sample_labels = kmeans(lab, k, seed=seed)
    all_lab = srgb_to_lab(pixels)
    labels = np.empty(len(all_lab), dtype=np.int64)
    chunk = 8192
    for start in range(0, len(all_lab), chunk):
        block = all_lab[start:start + chunk]
        distances = np.sum((block[:, None, :] - centers[None, :, :]) ** 2,
                           axis=-1)
        labels[start:start + chunk] = np.argmin(distances, axis=1)
    if rgb.ndim == 2 and rgb.shape[1] == 3:
        label_shape: tuple[int, ...] = (len(rgb),)
    else:
        label_shape = rgb.shape[:2]
    return {"labels": labels.reshape(label_shape),
            "centers": centers,
            "counts": np.bincount(labels, minlength=len(centers)).tolist()}


def assign_geoms_to_regions(
        geom_observed_pixels: Mapping[int, Mapping[str, np.ndarray]],
        centers: np.ndarray,
        *, min_pixels: int = 30) -> dict[str, Any]:
    """Classify every geom into a colour region by its observed median colour.

    ``geom_observed_pixels`` maps geom id -> view -> observed RGB pixels
    (N, 3).  A geom must accumulate at least ``min_pixels`` pixels across its
    views to receive a region; otherwise it keeps the default material.
    """
    centers = np.asarray(centers, dtype=np.float64)
    assignments: dict[str, dict[str, Any]] = {}
    for geom_id in sorted(geom_observed_pixels):
        per_view = geom_observed_pixels[geom_id]
        pixels = [np.asarray(values, dtype=np.float64).reshape(-1, 3)
                  for values in per_view.values() if len(values)]
        if not pixels:
            continue
        all_pixels = np.concatenate(pixels, axis=0)
        if len(all_pixels) < min_pixels:
            continue
        median_rgb = np.median(all_pixels, axis=0)
        median_lab = srgb_to_lab(median_rgb[None, :])[0]
        distances = np.sum((centers - median_lab[None, :]) ** 2, axis=1)
        region = int(np.argmin(distances))
        assignments[str(int(geom_id))] = {
            "region": region,
            "median_rgb": [float(v) for v in median_rgb],
            "pixels": int(len(all_pixels)),
            "views": sorted(per_view),
        }
    return {"assignments": assignments,
            "regions": sorted({item["region"] for item in assignments.values()})}


def apply_material_table(xml_path: str | Any,
                         geom_regions: Mapping[str, Any],
                         *,
                         base_rgba: Sequence[float] = (0.5, 0.5, 0.5, 1.0),
                         prefix: str = "p5_mat_",
                         region_scales: Mapping[str, Sequence[float]] | None = None,
                         out_path: str | Any | None = None) -> dict[str, Any]:
    """Create one material per segmented region and assign geoms to it.

    ``geom_regions`` maps geom id (str/int) -> region index (or assignment
    dict with a ``region`` key).  When ``region_scales`` is given, the
    material rgba is base_rgba[:3] * scale, clamped to [0, 1].  Geoms listed in
    the assignment receive ``material=<prefix><region>``; geoms without a
    region are left untouched.
    """
    if isinstance(xml_path, ET.ElementTree):
        tree = xml_path
    else:
        tree = ET.parse(str(xml_path))
    root = tree.getroot()
    asset = root.find("asset")
    if asset is None:
        asset = ET.SubElement(root, "asset")
    # Find geoms by id order in the XML: the compiled MuJoCo geom id order is
    # the document order of <geom> elements under <worldbody>.
    geoms = list(root.iter("geom"))
    regions_used: dict[int, list[int]] = {}
    cleaned: dict[str, int] = {}
    for key, value in geom_regions.items():
        region = int(value["region"]) if isinstance(value, Mapping) else int(value)
        cleaned[str(key)] = region
    for geom_id_text, region in cleaned.items():
        try:
            geom_id = int(geom_id_text)
        except ValueError:
            continue
        if 0 <= geom_id < len(geoms):
            regions_used.setdefault(region, []).append(geom_id)
    existing = {material.get("name"): material
                for material in root.iter("material")}
    created = {}
    for region in sorted(regions_used):
        name = f"{prefix}{region}"
        material = existing.get(name)
        if material is None:
            material = ET.SubElement(asset, "material", {"name": name})
            existing[name] = material
        rgba = list(base_rgba)
        scale = None
        if region_scales is not None:
            scale = region_scales.get(str(region)) or region_scales.get(region)
        if scale is not None:
            values = [float(scale[i]) if not isinstance(scale, Mapping)
                      else float(scale["scale"][i]) for i in range(3)]
            rgba[:3] = [float(np.clip(base_rgba[i] * values[i], 0.0, 1.0))
                        for i in range(3)]
        material.set("rgba", " ".join(f"{v:.6g}" for v in rgba))
        created[name] = {"region": region, "rgba": rgba,
                         "scale": scale, "geoms": len(regions_used[region])}
    for geom_id_text, region in cleaned.items():
        try:
            geom_id = int(geom_id_text)
        except ValueError:
            continue
        if 0 <= geom_id < len(geoms):
            geoms[geom_id].set("material", f"{prefix}{region}")
    if not isinstance(xml_path, ET.ElementTree):
        tree.write(str(out_path if out_path is not None else xml_path),
                   encoding="utf-8", xml_declaration=False)
    return {"materials": created,
            "assignments": {str(key): value for key, value in cleaned.items()}}
