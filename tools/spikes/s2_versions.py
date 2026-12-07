#!/usr/bin/env python3
"""S2: torch/cu128 wheel and GPU availability."""

from __future__ import annotations

import json

import torch


def main() -> int:
    available = torch.cuda.is_available()
    info = {"torch": torch.__version__, "cuda_available": available,
            "cuda_version": torch.version.cuda}
    if available:
        info["device"] = torch.cuda.get_device_name(0)
        a = torch.randn(256, 256, device="cuda")
        info["matmul"] = float((a @ a).sum().item())
    print(json.dumps(info))
    return 0 if available else 1


if __name__ == "__main__":
    raise SystemExit(main())
