"""Phase 13 P2: texture prior library fitted from public CC0 texture samples.

Texture discipline v2 (Phase 13 plan §4): public texture images enter ONLY the
fitter; the fitted low-dimensional statistical/procedural parameters are what
reaches the renderer (no public image pixels, no target observation images).
Every prior entry records its sample manifest (file sha256 + source URL +
CC0 license), fitted parameters, a canonical ``param_hash`` and a holdout
validation (fit-sample residual median <= frozen threshold 0.15).

Default library root: ``/mnt/E/pixel2sim/datasets/textures/polyhaven``;
manifest ``/mnt/E/pixel2sim/datasets/textures/manifest_phase13.json``.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

SCHEMA_VERSION = "phase13_texture_prior_v1"
DEFAULT_DATASET_ROOT = Path("/mnt/E/pixel2sim/datasets/textures")
DEFAULT_MANIFEST = DEFAULT_DATASET_ROOT / "manifest_phase13.json"
HOLDOUT_THRESHOLD_MAX = 0.15
HOLDOUT_FRACTION = 0.30

# Parameters that are transferred to the renderer (low-dimensional procedural
# model).  ``mean_rgb`` sets the category colour; ``contrast`` the tonal
# spread; ``hf_ratio`` the high-frequency band that selects the grid size;
# ``spectral_slope`` documents the natural frequency falloff.
TRANSFERRED_PARAMS = ("mean_rgb", "contrast", "hf_ratio")


def _canonical_sha(payload: Any) -> str:
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def param_hash(params: Mapping[str, Any]) -> str:
    return _canonical_sha(dict(params))


def image_features(path: str | Path, size: int = 256) -> dict[str, Any]:
    """Extract low-dimensional colour / frequency statistics from one image."""
    from PIL import Image

    img = Image.open(path).convert("RGB")
    w, h = img.size
    side = min(w, h)
    left, top = (w - side) // 2, (h - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize((size, size))
    arr = np.asarray(img, dtype=np.float64) / 255.0
    mean_rgb = arr.reshape(-1, 3).mean(axis=0)
    luma = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
    contrast = float(luma.std())
    # frequency content of the luminance channel (2-D power spectrum)
    spec = np.fft.fftshift(np.abs(np.fft.fft2(luma - luma.mean())) ** 2)
    yy, xx = np.mgrid[0:size, 0:size]
    rr = np.sqrt(((xx - size / 2) / (size / 2)) ** 2
                 + ((yy - size / 2) / (size / 2)) ** 2) / math.sqrt(2.0)
    total = float(spec[rr > 0.01].sum()) + 1e-12
    hf_ratio = float(spec[rr >= 0.25].sum()) / total
    # radial power-law slope in the mid band
    bins = np.linspace(0.02, 0.45, 22)
    slopes_x, slopes_y = [], []
    for lo, hi in zip(bins[:-1], bins[1:]):
        mask = (rr >= lo) & (rr < hi)
        if mask.any():
            slopes_x.append(float(np.log((lo + hi) / 2.0)))
            slopes_y.append(float(np.log(spec[mask].mean() + 1e-12)))
    if len(slopes_x) >= 3:
        slope = float(np.polyfit(slopes_x, slopes_y, 1)[0])
    else:
        slope = -2.0
    gx = np.diff(luma, axis=1)
    gy = np.diff(luma, axis=0)
    anisotropy = float(abs(math.log((float((gx ** 2).mean()) + 1e-12)
                                    / (float((gy ** 2).mean()) + 1e-12))))
    return {
        "mean_rgb": [float(v) for v in mean_rgb],
        "contrast": contrast,
        "spectral_slope": slope,
        "hf_ratio": hf_ratio,
        "anisotropy": anisotropy,
    }


def _median_feature(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    rgb = np.median(np.stack([r["mean_rgb"] for r in rows]), axis=0)
    contrast = float(np.median([r["contrast"] for r in rows]))
    slope = float(np.median([r["spectral_slope"] for r in rows]))
    hf = float(np.median([r["hf_ratio"] for r in rows]))
    aniso = float(np.median([r["anisotropy"] for r in rows]))
    return {
        "mean_rgb": [float(v) for v in rgb],
        "contrast": contrast,
        "spectral_slope": slope,
        "hf_ratio": hf,
        "anisotropy": aniso,
    }


def _residual(features: Mapping[str, Any], fit: Mapping[str, Any]) -> float:
    """Relative residual of the transferred parameters for one sample."""
    rgb = np.asarray(features["mean_rgb"], dtype=float)
    fit_rgb = np.asarray(fit["mean_rgb"], dtype=float)
    color_err = float(np.mean(np.abs(rgb - fit_rgb) / (np.abs(fit_rgb) + 1e-3)))
    contrast_err = abs(float(features["contrast"]) - float(fit["contrast"])) / (
        float(fit["contrast"]) + 1e-3)
    hf_err = abs(float(features["hf_ratio"]) - float(fit["hf_ratio"])) / (
        float(fit["hf_ratio"]) + 1e-3)
    return float((color_err + contrast_err + hf_err) / 3.0)


def fit_category(samples: Sequence[Mapping[str, Any]], dataset_root: Path,
                 *, holdout_fraction: float = HOLDOUT_FRACTION
                 ) -> dict[str, Any]:
    """Fit one category prior with deterministic holdout validation."""
    ordered = sorted(samples, key=lambda s: str(s["asset_id"]))
    n_holdout = max(1, int(round(len(ordered) * float(holdout_fraction))))
    holdout = ordered[-n_holdout:]
    train = ordered[:-n_holdout] if len(ordered) - n_holdout >= 1 else ordered
    train_features = []
    for s in train:
        path = dataset_root / str(s["file"])
        train_features.append(image_features(path))
    fit = _median_feature(train_features)
    # deterministic seed derived from the base fit parameter hash, then the
    # final param_hash covers the complete parameter record (seed included)
    fit["seed"] = int(param_hash(fit)[:8], 16)
    fit_hash = param_hash(fit)
    holdout_residuals = []
    for s in holdout:
        feats = image_features(dataset_root / str(s["file"]))
        holdout_residuals.append(_residual(feats, fit))
    median_residual = (float(np.median(holdout_residuals))
                       if holdout_residuals else None)
    return {
        "n_samples": len(ordered),
        "n_train": len(train),
        "n_holdout": len(holdout),
        "sample_manifest": [
            {"asset_id": s["asset_id"], "file": s["file"],
             "sha256": s["sha256"], "source_url": s.get("source_url"),
             "asset_page": s.get("asset_page"), "license": s.get("license", "CC0")}
            for s in ordered],
        "fit_params": fit,
        "param_hash": fit_hash,
        "holdout": {
            "n_holdout": len(holdout),
            "residual_median": median_residual,
            "residuals": holdout_residuals,
            "threshold_max": HOLDOUT_THRESHOLD_MAX,
            "passed": bool(median_residual is not None
                           and median_residual <= HOLDOUT_THRESHOLD_MAX),
        },
    }


def fit_prior_library(manifest_path: str | Path | None = None,
                      dataset_root: str | Path | None = None,
                      out_path: str | Path | None = None
                      ) -> dict[str, Any]:
    """Fit the full wood / stone / fabric prior library and write it to disk."""
    manifest_path = Path(manifest_path or DEFAULT_MANIFEST)
    dataset_root = Path(dataset_root or DEFAULT_DATASET_ROOT)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    categories: dict[str, Any] = {}
    for category, entry in sorted((manifest.get("categories") or {}).items()):
        samples = entry.get("samples") or []
        categories[category] = fit_category(samples, dataset_root)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_from_manifest": str(manifest_path),
        "manifest_sha256": hashlib.sha256(
            manifest_path.read_bytes()).hexdigest(),
        "provider": manifest.get("provider"),
        "license": manifest.get("license"),
        "discipline": {
            "public_images_into_fitter_only": True,
            "pixels_never_entered_renderer": True,
            "forbid_target_observation_images": True,
            "transferred_params": list(TRANSFERRED_PARAMS),
        },
        "categories": categories,
        "categories_count": len(categories),
        "schema_recorded": True,
        "delivery_arm_usage": None,
    }
    payload["library_sha256"] = _canonical_sha({
        "categories": categories, "schema_version": SCHEMA_VERSION})
    if out_path is not None:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                  default=float) + "\n", encoding="utf-8")
    return payload


def load_prior_library(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8")) or {}


def prior_for_category(category: str | None, library: Mapping[str, Any]
                       ) -> dict[str, Any] | None:
    """Match a plan/geom category to a prior library category."""
    text = str(category or "").lower()
    cats = library.get("categories") or {}
    if not text:
        return None
    if "wood" in text or "cabinet" in text or "counter" in text or "island" in text:
        if "wood" in cats:
            return cats["wood"]
    if "stone" in text or "rock" in text or "floor" in text or "wall" in text \
            or "tile" in text:
        if "stone" in cats:
            return cats["stone"]
    if "fabric" in text or "sofa" in text or "cushion" in text or "curtain" in text:
        if "fabric" in cats:
            return cats["fabric"]
    for key, entry in cats.items():
        if key in text:
            return entry
    return None
