"""Phase 4 metrics: image similarity encoders and Hungarian matching (P5)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ENCODER_ALIASES = {
    "dinov3": "dinov3",
    "siglip2": "siglip2",
    "uni3d": "uni3d",
}


class MetricUnavailable(RuntimeError):
    """The requested encoder cannot be loaded; report and substitute."""


def l2_normalize(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=np.float64)
    norm = np.linalg.norm(values, axis=-1, keepdims=True)
    return values / np.clip(norm, 1e-12, None)


def cosine_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return l2_normalize(a) @ l2_normalize(b).T


def hungarian_match(similarity: np.ndarray) -> dict[str, Any]:
    """Maximise total similarity; returns pairs and the matched mean."""
    from scipy.optimize import linear_sum_assignment

    matrix = np.asarray(similarity, dtype=float)
    if matrix.ndim != 2 or matrix.size == 0:
        return {"pairs": [], "mean": None, "matched": 0}
    rows, cols = linear_sum_assignment(-matrix)
    matched = [float(matrix[i, j]) for i, j in zip(rows, cols)]
    return {"pairs": [(int(i), int(j)) for i, j in zip(rows, cols)],
            "mean": float(np.mean(matched)) if matched else None,
            "matched": len(matched)}


def mean_matched_similarity(rendered: np.ndarray,
                            reference: np.ndarray) -> dict[str, Any]:
    matrix = cosine_matrix(rendered, reference)
    result = hungarian_match(matrix)
    result["matrix"] = matrix.tolist()
    return result


# --------------------------------------------------------------------------
# encoders (lazy; heavy imports only when requested)
# --------------------------------------------------------------------------
_DINOV3_MODEL = None
_DINOV3_TRANSFORM = None


def _dinov3(device: str, model_name: str = "vit_base_patch16_dinov3.lvd1689m"):
    global _DINOV3_MODEL, _DINOV3_TRANSFORM
    try:
        import timm
        import torch
    except ImportError as exc:
        raise MetricUnavailable(f"timm/torch unavailable: {exc}") from exc
    if _DINOV3_MODEL is None:
        try:
            model = timm.create_model(model_name, pretrained=True, num_classes=0)
        except Exception as exc:
            raise MetricUnavailable(
                f"cannot load {model_name} from the local cache: {exc}") from exc
        model.eval().to(device)
        config = timm.data.resolve_data_config({}, model=model)
        _DINOV3_MODEL = model
        _DINOV3_TRANSFORM = timm.data.create_transform(**config, is_training=False)
    return _DINOV3_MODEL, _DINOV3_TRANSFORM


def encode_images(paths: Sequence[str | Path], *, encoder: str = "dinov3",
                  device: str = "cuda", batch_size: int = 16,
                  model_name: str | None = None) -> np.ndarray:
    """Embed images with the requested encoder (DINOv3 is the required one)."""
    import torch
    from PIL import Image

    encoder = ENCODER_ALIASES.get(encoder, encoder)
    if encoder != "dinov3":
        raise MetricUnavailable(
            f"encoder {encoder!r} is not installed in this image; "
            "use the documented substitute")
    model, transform = _dinov3(device, model_name or
                               "vit_base_patch16_dinov3.lvd1689m")
    vectors = []
    batch = []
    with torch.inference_mode():
        for path in paths:
            with Image.open(path) as image:
                batch.append(transform(image.convert("RGB")))
            if len(batch) == batch_size:
                tensor = torch.stack(batch).to(device)
                vectors.append(_model_embedding(model, tensor).cpu().numpy())
                batch = []
        if batch:
            tensor = torch.stack(batch).to(device)
            vectors.append(_model_embedding(model, tensor).cpu().numpy())
    if not vectors:
        return np.zeros((0, 0), dtype=np.float64)
    return np.concatenate(vectors, axis=0)


def _model_embedding(model: Any, tensor: Any) -> Any:
    output = model(tensor)
    if isinstance(output, (tuple, list)):
        output = output[0]
    if output.ndim > 2:
        output = output.mean(dim=-1)
        output = output.reshape(output.shape[0], -1)
    return output


def encoder_notes(encoder: str) -> dict[str, Any]:
    """Availability notes for the metrics table (paper E.3 substitutions)."""
    if encoder == "dinov3":
        return {"requested": "dinov3", "used": "dinov3", "substitute": False}
    return {"requested": encoder, "used": "dinov3_multiview_mean",
            "substitute": True,
            "note": f"{encoder} weights/runtime are not installed in this image"}
