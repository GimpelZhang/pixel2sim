"""Loss terms for fitting (P6 step 2): silhouette + depth + part boundaries."""

from __future__ import annotations

from typing import Any

import torch
import torch.nn.functional as F

from p2s.dsl.twin.render import RasterOutput


def _reduce_dims(x: torch.Tensor) -> tuple[int, ...]:
    return tuple(range(1, x.dim()))


def silhouette_loss(alpha: torch.Tensor, target: torch.Tensor,
                    eps: float = 1e-6) -> torch.Tensor:
    """Soft IoU plus binary cross entropy on the whole-object silhouette.

    Accepts (C,H,W,1) or (B,C,H,W,1); returns a scalar or one value per batch.
    """
    a = alpha.clamp(eps, 1.0 - eps).squeeze(-1)
    t = target.to(a.dtype)
    dims = _reduce_dims(a)
    inter = (a * t).sum(dim=dims)
    union = (a + t - a * t).sum(dim=dims).clamp_min(eps)
    iou = 1.0 - inter / union
    bce_map = F.binary_cross_entropy(a, t, reduction="none")
    bce = bce_map.mean(dim=dims)
    return iou + bce


def depth_loss(pred: torch.Tensor, target: torch.Tensor, valid: torch.Tensor,
               delta: float = 0.02, eps: float = 1e-6) -> torch.Tensor:
    """Huber on camera-space depth, inside the target mask and valid pixels."""
    p = pred.squeeze(-1)
    mask = valid & (target > 0)
    loss = F.huber_loss(p, target.to(p.dtype), reduction="none", delta=delta)
    if p.dim() == 3:
        if mask.sum() == 0:
            return pred.sum() * 0.0
        return (loss * mask.to(p.dtype)).sum() / mask.to(p.dtype).sum().clamp_min(1.0)
    per_batch = []
    for b in range(p.shape[0]):
        m = mask[b]
        per_batch.append((loss[b] * m.to(p.dtype)).sum()
                         / m.to(p.dtype).sum().clamp_min(1.0)
                         if m.any() else p[b].sum() * 0.0)
    return torch.stack(per_batch)


def _boundary(mask: torch.Tensor) -> torch.Tensor:
    shape = mask.shape
    flat = mask.reshape(-1, 1, shape[-2], shape[-1])
    dilated = F.max_pool2d(flat, 3, stride=1, padding=1)
    return (dilated - flat).clamp_min(0).reshape(shape)


def part_boundary_loss(pred_masks: torch.Tensor, target_masks: torch.Tensor,
                       valid: torch.Tensor, eps: float = 1e-6) -> torch.Tensor:
    """Boundary BCE over valid Link masks.

    pred_masks: (C, L, H, W) soft [0,1]; target_masks: (C, L, H, W) bool;
    valid: (C, L) bool (a missing target part mask disables that term).
    """
    pred_b = _boundary(pred_masks)
    target_b = _boundary(target_masks.to(pred_masks.dtype))
    weight = valid.to(pred_masks.dtype)[..., None, None]
    if weight.sum() == 0:
        return pred_masks.sum() * 0.0
    bce_map = F.binary_cross_entropy(pred_b.clamp(eps, 1 - eps), target_b,
                                     reduction="none")
    if pred_masks.dim() == 5:  # (B,C,L,H,W)
        dims = tuple(range(1, bce_map.dim()))
        return (bce_map * weight).sum(dim=dims) / weight.sum(dim=dims).clamp_min(1.0)
    return (bce_map * weight).sum() / weight.sum().clamp_min(1.0)


def compute_losses(output: RasterOutput, targets: dict[str, Any],
                   config: dict[str, Any]) -> dict[str, torch.Tensor]:
    loss_cfg = config.get("loss", config)
    silhouette = silhouette_loss(output.alpha, targets["object_mask"],
                                 eps=float(loss_cfg.get("eps", 1e-6)))
    depth = depth_loss(output.depth, targets["depth"], targets["depth_valid"],
                       delta=float(loss_cfg.get("depth_huber_delta", 0.02)))
    if "part_masks" in targets and targets["part_masks"] is not None:
        part = part_boundary_loss(output.link_masks, targets["part_masks"],
                                  targets["part_valid"])
    else:
        part = output.link_masks.sum() * 0.0
    total = (float(loss_cfg.get("silhouette_weight", 1.0)) * silhouette
             + float(loss_cfg.get("depth_weight", 0.5)) * depth
             + float(loss_cfg.get("part_boundary_weight", 0.3)) * part)
    return {"total": total, "silhouette": silhouette, "depth": depth,
            "part_boundary": part}
