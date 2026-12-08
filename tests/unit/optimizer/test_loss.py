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


def test_losses_match_batched_and_unbatched_targets():
    """A single scene (C,H,W,1) with (1,C,H,W) targets must match (C,H,W)."""
    mask = torch.zeros((2, H, W))
    mask[:, 16:48, 16:48] = 1.0
    alpha = mask[..., None]
    depth = torch.ones((2, H, W))
    out = RasterOutput(alpha=alpha, depth=depth[..., None],
                       link_masks=mask[:, None], names=["body"])
    unbatched = {"object_mask": mask, "depth": depth,
                 "depth_valid": mask > 0.5,
                 "part_masks": mask[:, None],
                 "part_valid": torch.ones((2, 1), dtype=torch.bool)}
    batched = {"object_mask": mask[None], "depth": depth[None],
               "depth_valid": (mask > 0.5)[None],
               "part_masks": mask[None, :, None],
               "part_valid": torch.ones((1, 2, 1), dtype=torch.bool)}
    a = compute_losses(out, unbatched, CONFIG)
    b = compute_losses(out, batched, CONFIG)
    for key in ("silhouette", "depth", "part_boundary", "total"):
        assert torch.allclose(a[key].mean(), b[key].mean(), atol=1e-6), (
            key, a[key], b[key])


def test_part_loss_is_small_at_truth_and_penalizes_misalignment():
    targets = _targets()
    mask = targets["object_mask"]
    depth = targets["depth"]
    losses = compute_losses(_output(mask, depth), targets, CONFIG)
    assert float(losses["part_boundary"]) <= 0.05, float(losses["part_boundary"])
    shifted = torch.zeros_like(mask)
    shifted[:, 20:52, 16:48] = 1.0
    shifted_targets = dict(targets)
    shifted_targets["part_masks"] = shifted[:, None]
    bad = float(compute_losses(_output(mask, depth), shifted_targets,
                               CONFIG)["part_boundary"])
    assert bad > 0.1, bad


def test_missing_part_mask_is_skipped():
    targets = _targets()
    missing = dict(targets)
    missing["part_masks"] = torch.zeros_like(targets["part_masks"])
    missing["part_valid"] = torch.zeros_like(targets["part_valid"])
    out = _output(targets["object_mask"], targets["depth"])
    losses = compute_losses(out, missing, CONFIG)
    assert float(losses["part_boundary"]) == 0.0


def test_missing_coverage_is_penalized_in_depth():
    targets = _targets()
    empty = torch.zeros_like(targets["object_mask"])
    out = _output(empty, torch.zeros_like(targets["depth"]))
    losses = compute_losses(out, targets, CONFIG)
    assert float(losses["depth"].mean()) > 0.1
