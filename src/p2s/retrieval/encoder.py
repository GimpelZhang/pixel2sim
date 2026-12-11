"""Frozen visual encoder for the retrieval index (Phase 3 P2).

DINOv3 (timm ``vit_base_patch16_dinov3``) is used as a frozen feature extractor:
images -> L2-normalized CLS embeddings.  No fine-tuning and no text tower; text
queries are scored against the stored category metadata (see ``index.py``).
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

DEFAULT_MODEL = "vit_base_patch16_dinov3"


class Encoder:
    def __init__(self, model_name: str = DEFAULT_MODEL, device: str | None = None,
                 batch_size: int = 48) -> None:
        import timm
        import torch

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model_name = model_name
        self.batch_size = batch_size
        self.model = timm.create_model(model_name, pretrained=True, num_classes=0)
        self.model.eval().to(self.device)
        config = timm.data.resolve_data_config({}, model=self.model)
        self.transform = timm.data.create_transform(**config, is_training=False)
        self.image_size = config.get("input_size")

    def embed_paths(self, paths: Sequence[str], progress=None) -> np.ndarray:
        """Return (N, D) L2-normalized embeddings for image paths."""
        import torch
        from PIL import Image

        vectors: list[np.ndarray] = []
        total = len(paths)
        for start in range(0, total, self.batch_size):
            chunk = paths[start:start + self.batch_size]
            batch = torch.stack([self.transform(Image.open(p).convert("RGB"))
                                 for p in chunk]).to(self.device)
            with torch.inference_mode():
                features = self.model.forward_features(batch)
                if isinstance(features, (tuple, list)):
                    features = features[0]
                if features.ndim == 3:
                    pooled = self.model.forward_head(features, pre_logits=True)
                else:
                    pooled = features
                pooled = torch.nn.functional.normalize(pooled.float(), dim=-1)
            vectors.append(pooled.cpu().numpy())
            if progress is not None:
                progress(min(start + len(chunk), total))
        if not vectors:
            return np.zeros((0, 0), dtype=np.float32)
        return np.concatenate(vectors, axis=0)

    def embed_path_groups(self, groups: Sequence[Sequence[str]],
                          progress=None) -> np.ndarray:
        """Average the view embeddings of each group, then re-normalize."""
        flat = [path for group in groups for path in group]
        if not flat:
            return np.zeros((0, 0), dtype=np.float32)
        embeddings = self.embed_paths(flat, progress=progress)
        out = []
        offset = 0
        for group in groups:
            chunk = embeddings[offset:offset + len(group)]
            offset += len(group)
            if len(chunk) == 0:
                out.append(np.zeros(embeddings.shape[1], dtype=np.float32))
                continue
            mean = chunk.mean(axis=0)
            norm = float(np.linalg.norm(mean))
            out.append(mean / norm if norm else mean)
        return np.stack(out, axis=0)


def l2_normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=-1, keepdims=True)
    return matrix / np.clip(norms, 1e-12, None)
