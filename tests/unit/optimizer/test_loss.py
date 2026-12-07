"""P6/P7: the loss minimum must coincide with the best silhouette.

A prediction shrunk to one tenth of the object must have a higher loss than
the correct prediction (p2s_design, 2026-12-08).
"""

from __future__ import annotations

import torch

from p2s.dsl.twin.render import RasterOutput
from p2s.optimizer.loss import compute_losses

H = W = 64
CONFIG = {"loss": {"silhouette_weight": 1.0, "depth_weight": 0.5,
                   "part_boundary_weight": 0.3, "depth_huber_delta": 0.02,
                   "eps": 1e-6}}


def _targets():
    mask = torch.zeros((1, H, W))
    mask[:, 16:48, 16:48] = 1.0
    depth = torch.ones((1, H, W))
    valid = mask > 0.5
    parts = mask[:, None]           # (C, L, H, W)
    return {"object_mask": mask, "depth": depth, "depth_valid": valid,
            "part_masks": parts, "part_valid": torch.ones((1, 1), dtype=torch.bool)}


def _output(mask: torch.Tensor, depth: torch.Tensor) -> RasterOutput:
    alpha = mask[..., None]
    return RasterOutput(alpha=alpha, depth=depth[..., None],
                        link_masks=mask[:, None], names=["body"])


def test_shrunk_prediction_has_higher_loss():
    targets = _targets()
    mask = targets["object_mask"]
    depth = targets["depth"]
    correct = float(compute_losses(_output(mask, depth), targets,
                                   CONFIG)["total"].mean())
    shrunk_mask = torch.zeros_like(mask)
    shrunk_mask[:, 29:35, 29:35] = 1.0
    shrunk_depth = torch.full_like(depth, 0.5)
    shrunk = float(compute_losses(_output(shrunk_mask, shrunk_depth), targets,
                                  CONFIG)["total"].mean())
    assert correct < shrunk, (correct, shrunk)


def test_missing_coverage_is_penalized_in_depth():
    targets = _targets()
    empty = torch.zeros_like(targets["object_mask"])
    out = _output(empty, torch.zeros_like(targets["depth"]))
    losses = compute_losses(out, targets, CONFIG)
    assert float(losses["depth"].mean()) > 0.1
