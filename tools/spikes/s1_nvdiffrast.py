#!/usr/bin/env python3
"""S1: headless nvdiffrast triangle with a non-zero gradient."""

from __future__ import annotations

import json

import torch
import nvdiffrast.torch as dr


def main() -> int:
    ctx = dr.RasterizeGLContext(device="cuda")
    pos = torch.tensor([[[-0.7, -0.6, 0.5, 1.0],
                         [0.7, -0.6, 0.5, 1.0],
                         [0.0, 0.8, 0.5, 1.0]]],
                       dtype=torch.float32, device="cuda", requires_grad=True)
    tri = torch.tensor([[0, 1, 2]], dtype=torch.int32, device="cuda")
    rast, _ = dr.rasterize(ctx, pos, tri, (256, 256))
    alpha = dr.antialias((rast[..., 3:4] > 0).to(pos.dtype), rast, pos, tri)
    alpha.sum().backward()
    grad = float(pos.grad.abs().sum())
    print(json.dumps({"ok": grad > 0, "grad_abs_sum": grad,
                      "covered_pixels": int((alpha > 0.5).sum())}))
    return 0 if grad > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
