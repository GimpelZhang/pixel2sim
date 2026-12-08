"""Loss terms for fitting (P6 step 2): silhouette + depth + part boundaries."""

from __future__ import annotations

from typing import Any

import torch
import torch.nn.functional as F

from p2s.dsl.twin.render import RasterOutput


def _reduce_dims(x: torch.Tensor) -> tuple[int, ...]:
    return tuple(range(1, x.dim()))


def _class_balanced_bce(pred: torch.Tensor, target: torch.Tensor,
                        eps: float, dims: tuple[int, ...]) -> torch.Tensor:
    bce = F.binary_cross_entropy(pred.clamp(eps, 1 - eps), target,
                                 reduction="none")
    pos = (target > 0.5).to(bce.dtype)
    neg = 1.0 - pos
    pos_loss = (bce * pos).sum(dim=dims) / pos.sum(dim=dims).clamp_min(1.0)
    neg_loss = (bce * neg).sum(dim=dims) / neg.sum(dim=dims).clamp_min(1.0)
    return 0.5 * (pos_loss + neg_loss)


def silhouette_loss(alpha: torch.Tensor, target: torch.Tensor,
                    eps: float = 1e-6) -> torch.Tensor:
    """Soft IoU plus class-balanced BCE on the whole-object silhouette."""
    a = alpha.clamp(eps, 1.0 - eps).squeeze(-1)
    t = target.to(a.dtype)
    # A single scene gives (C,H,W) while targets are always (B,C,H,W); without
    # this the product broadcasts to (1,C,H,W) and the reduction below turns
    # into a per-column IoU over the width axis.
    if a.dim() == 3 and t.dim() == 4 and t.shape[0] == 1:
        t = t[0]
    dims = _reduce_dims(a)
    inter = (a * t).sum(dim=dims)
    union = (a + t - a * t).sum(dim=dims).clamp_min(eps)
    iou = 1.0 - inter / union
    # Equal total weight for foreground and background prevents the trivial
    # "predict nothing" minimum when the object is small.
    bce = _class_balanced_bce(a, t, eps, dims)
    return iou + bce


def depth_loss(pred: torch.Tensor, target: torch.Tensor, valid: torch.Tensor,
               coverage: torch.Tensor | None = None,
               delta: float = 0.02, eps: float = 1e-6,
               far: float = 100.0) -> torch.Tensor:
    """Huber on camera-space depth over every valid target-mask pixel.

    Pixels without predicted coverage take the far-clip depth, so shrinking
    the prediction cannot reduce this term (p2s_design, 2026-12-08).
    """
    p = pred.squeeze(-1)
    if p.dim() == 3 and target.dim() == 4 and target.shape[0] == 1:
        target = target[0]
        valid = valid[0]
    mask = valid & (target > 0)
    if coverage is not None:
        cov = coverage
        if cov.dim() == pred.dim() and cov.shape[-1] == 1:
            cov = cov.squeeze(-1)
        p = torch.where(cov > 0.5, p, torch.full_like(p, far))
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


def part_boundary_loss(pred_masks: torch.Tensor, target_masks: torch.Tensor,
                       valid: torch.Tensor, eps: float = 1e-6) -> torch.Tensor:
    """Per-Link soft IoU + class-balanced BCE, averaged over valid Links.

    p2s_design (CP2): the boundary-band BCE had a 0.12-0.38 floor at the true
    parameters and 3-6 at nearby fits, so it dominated the total loss and
    pulled the optimizer away from the truth.  A Link's boundary is already
    implicit in its mask, and this silhouette-style form is smooth and ~0 at
    truth, the same form as the whole-object term.

    pred_masks: (C, L, H, W) or (B, C, L, H, W) soft [0,1];
    target_masks: same shape, bool; valid: (C, L) or (B, C, L) bool (a missing
    target part mask disables that Link in that view).
    """
    target = target_masks.to(pred_masks.dtype)
    if pred_masks.dim() == 4 and target.dim() == 5 and target.shape[0] == 1:
        target = target[0]
        if valid.dim() == 3:
            valid = valid[0]
    pred = pred_masks.clamp(eps, 1.0 - eps)
    inter = (pred * target).sum(dim=(-2, -1))
    union = (pred + target - pred * target).sum(dim=(-2, -1)).clamp_min(eps)
    iou = 1.0 - inter / union
    bce = _class_balanced_bce(pred, target, eps, (-2, -1))
    per_link = iou + bce                       # (..., L)
    weight = valid.to(pred_masks.dtype)
    if float(weight.sum()) == 0.0:
        return pred_masks.sum() * 0.0
    per_entry = ((per_link * weight).sum(dim=-1)
                 / weight.sum(dim=-1).clamp_min(1.0))
    if pred_masks.dim() == 5:                  # (B,C,L,H,W) -> (B,)
        return per_entry.mean(dim=-1)
    return per_entry.mean()


def compute_losses(output: RasterOutput, targets: dict[str, Any],
                   config: dict[str, Any]) -> dict[str, torch.Tensor]:
    loss_cfg = config.get("loss", config)
    silhouette = silhouette_loss(output.alpha, targets["object_mask"],
                                 eps=float(loss_cfg.get("eps", 1e-6)))
    depth = depth_loss(output.depth, targets["depth"], targets["depth_valid"],
                       coverage=output.alpha[..., 0],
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
