#!/usr/bin/env python3
"""Probe the frozen DINOv3 encoder used by the retrieval index (P2).

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_encoder_probe.py

Downloads the timm DINOv3 weights (gated; HF_TOKEN from the shell is forwarded by
tools/run.sh) and embeds one image.  Prints only shapes and device, never a token.
"""

from __future__ import annotations

import sys

from p2s.retrieval.encoder import Encoder


def main() -> int:
    import numpy as np

    encoder = Encoder()
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    from PIL import Image

    path = "/tmp/p2s_encoder_probe.png"
    Image.fromarray(image).save(path)
    vectors = encoder.embed_paths([path])
    print(f"encoder={encoder.model_name} device={encoder.device} "
          f"image_size={encoder.image_size} dim={vectors.shape[1]}")
    print(f"norm={float(np.linalg.norm(vectors[0])):.6f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
