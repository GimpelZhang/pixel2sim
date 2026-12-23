"""Phase 4 metrics: image similarity encoders and Hungarian matching (P5)."""

from __future__ import annotations
from p2s.gpu_lock import gpu_serialized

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
_SIGLIP2_MODEL = None
_SIGLIP2_PROCESSOR = None
_UNI3D_STATUS: dict[str, Any] | None = None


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
                f"cannot load {source} from the local cache: {exc}") from exc
        model.eval().to(device)
        config = timm.data.resolve_data_config({}, model=model)
        _DINOV3_MODEL = model
        _DINOV3_TRANSFORM = timm.data.create_transform(**config, is_training=False)
    return _DINOV3_MODEL, _DINOV3_TRANSFORM


def _siglip2_model_source(model_name: str | None = None) -> str:
    import os as _os
    if model_name:
        return model_name
    env_dir = _os.environ.get("P2S_SIGLIP2_DIR")
    if env_dir and Path(env_dir).exists():
        return env_dir
    local = Path(_os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim")) / "models" / "siglip2-base-patch16-224"
    if (local / "config.json").exists() and (local / "model.safetensors").exists():
        return str(local)
    return "google/siglip2-base-patch16-224"


def _siglip2(device: str, model_name: str | None = None):
    global _SIGLIP2_MODEL, _SIGLIP2_PROCESSOR
    try:
        from transformers import AutoModel, AutoProcessor
    except ImportError as exc:
        raise MetricUnavailable(
            f"transformers unavailable (SigLIP-2): {exc}") from exc
    source = _siglip2_model_source(model_name)
    if _SIGLIP2_MODEL is None:
        try:
            processor = AutoProcessor.from_pretrained(source)
            model = AutoModel.from_pretrained(source)
        except Exception as exc:
            raise MetricUnavailable(
                f"cannot load {source} from the local cache: {exc}") from exc
        model.eval().to(device)
        _SIGLIP2_MODEL = model
        _SIGLIP2_PROCESSOR = processor
    return _SIGLIP2_MODEL, _SIGLIP2_PROCESSOR


def _siglip2_embedding(model: Any, pixel_values: Any) -> Any:
    if hasattr(model, "get_image_features"):
        output = model.get_image_features(pixel_values=pixel_values)
    else:
        output = model(pixel_values=pixel_values)
    for attribute in ("image_embeds", "pooler_output"):
        value = getattr(output, attribute, None)
        if value is not None:
            return value
    if isinstance(output, (tuple, list)):
        return output[0]
    return output


def uni3d_available() -> dict[str, Any]:
    """Spike result for Uni3D (Phase 5 P4/E5)."""
    global _UNI3D_STATUS
    if _UNI3D_STATUS is None:
        reasons = []
        try:
            import open_clip  # noqa: F401
        except Exception as exc:
            reasons.append(f"open_clip unavailable: {type(exc).__name__}")
        try:
            import pointnet2_ops  # noqa: F401
        except Exception as exc:
            reasons.append(f"pointnet2_ops unavailable: {type(exc).__name__}")
        _UNI3D_STATUS = {"available": not reasons, "reasons": reasons,
                         "weights": "BAAI/Uni3D modelzoo present on HF",
                         "substitute": "dinov3_multiview_mean"}
    return _UNI3D_STATUS


@gpu_serialized
def encode_images(paths: Sequence[str | Path], *, encoder: str = "dinov3",
                  device: str = "cuda", batch_size: int = 16,
                  model_name: str | None = None) -> np.ndarray:
    """Embed images with the requested encoder.

    DINOv3 is the required encoder; SigLIP-2 is installed via the mounted
    transformers package (Phase 5 P4).  Uni3D is a point-cloud encoder whose
    pointnet2_ops runtime is not available in this image and is reported as
    unavailable so the documented substitute is used.
    """
    import torch
    from PIL import Image

    encoder = ENCODER_ALIASES.get(encoder, encoder)
    if encoder == "uni3d":
        status = uni3d_available()
        raise MetricUnavailable(
            "Uni3D runtime unavailable in this image: "
            + "; ".join(status["reasons"]) + "; use dinov3_multiview_mean")
    if encoder not in ("dinov3", "siglip2"):
        raise MetricUnavailable(
            f"encoder {encoder!r} is not installed in this image; "
            "use the documented substitute")
    vectors = []
    if encoder == "dinov3":
        model, transform = _dinov3(device, model_name or
                                   "vit_base_patch16_dinov3.lvd1689m")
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
    else:
        model, processor = _siglip2(device, model_name)
        images = []
        with torch.inference_mode():
            for path in paths:
                with Image.open(path) as image:
                    images.append(image.convert("RGB"))
                if len(images) == batch_size:
                    inputs = processor(images=images, return_tensors="pt")
                    inputs = {key: value.to(device) if hasattr(value, "to") else value
                              for key, value in inputs.items()}
                    vectors.append(_siglip2_embedding(model, inputs["pixel_values"]).cpu().numpy())
                    images = []
            if images:
                inputs = processor(images=images, return_tensors="pt")
                inputs = {key: value.to(device) if hasattr(value, "to") else value
                          for key, value in inputs.items()}
                vectors.append(_siglip2_embedding(model, inputs["pixel_values"]).cpu().numpy())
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
    if encoder == "siglip2":
        return {"requested": "siglip2",
                "used": "siglip2",
                "model": "google/siglip2-base-patch16-224",
                "substitute": False}
    return {"requested": encoder, "used": "dinov3_multiview_mean",
            "substitute": True,
            "note": f"{encoder} weights/runtime are not installed in this image"}
