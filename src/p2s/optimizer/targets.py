"""Load and resize fitting targets from GT or perceived evidence (P7)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F


class TargetError(RuntimeError):
    pass


def _read_mask(path: Path) -> np.ndarray:
    if path.suffix.lower() == ".npy":
        return np.load(path).astype(bool)
    from PIL import Image
    return np.asarray(Image.open(path).convert("L")) > 127


def _kind(directory: Path) -> tuple[str, Path]:
    if (directory / "gt" / "mask").is_dir():
        return "gt", directory / "gt"
    if (directory / "evidence" / "mask").is_dir():
        return "perceived", directory / "evidence"
    if (directory / "mask").is_dir():
        return "perceived", directory
    raise TargetError(f"no gt/ or evidence/ masks under {directory}")


def load_targets(directory: str | Path, views: list[dict[str, Any]],
                 link_names: list[str], device: torch.device | str
                 ) -> dict[str, Any]:
    kind, root = _kind(Path(directory))
    object_masks, depths, valid, part_masks = [], [], [], {name: [] for name in link_names}
    for view in views:
        name = view["name"]
        mask = _read_mask(root / "mask" / f"{name}.npy"
                          if kind == "perceived" else root / "mask" / f"{name}.png")
        object_masks.append(mask)
        depth_path = root / "depth" / f"{name}.npy"
        if not depth_path.exists():
            raise TargetError(f"missing depth: {depth_path}")
        depth = np.load(depth_path).astype(np.float32)
        depth_valid = np.isfinite(depth) & (depth > 0) & mask
        depth = np.where(depth_valid, depth, 0.0)
        depths.append(depth)
        valid.append(depth_valid)
        for link in link_names:
            path = root / "mask_parts" / link / (
                f"{name}.npy" if kind == "perceived" else f"{name}.png")
            part_masks[link].append(_read_mask(path) if path.exists()
                                    else np.zeros_like(mask))
    object_t = torch.tensor(np.stack(object_masks).astype(np.float32), device=device)
    depth_t = torch.tensor(np.stack(depths), device=device)
    valid_t = torch.tensor(np.stack(valid), device=device)
    parts_t = torch.tensor(np.stack([np.stack(part_masks[link]) for link in link_names])
                           .astype(np.float32), device=device)          # (L,C,H,W)
    parts_t = parts_t.permute(1, 0, 2, 3).contiguous()                    # (C,L,H,W)
    part_valid = parts_t.flatten(2).sum(-1) > 0                           # (C,L)
    return {"kind": kind, "object_mask": object_t, "depth": depth_t,
            "depth_valid": valid_t, "part_masks": parts_t,
            "part_valid": part_valid}


def resize_targets(targets: dict[str, Any], height: int, width: int,
                   batch: int = 1, device: torch.device | str | None = None
                   ) -> dict[str, Any]:
    def resize(t: torch.Tensor) -> torch.Tensor:
        shape = t.shape
        flat = t.reshape(-1, 1, shape[-2], shape[-1]).float()
        out = F.interpolate(flat, size=(height, width), mode="nearest")
        return out.reshape(*shape[:-2], height, width)

    object_mask = resize(targets["object_mask"])
    depth = resize(targets["depth"])
    depth_valid = resize(targets["depth_valid"].float()) > 0.5
    part_masks = resize(targets["part_masks"])
    part_valid = part_masks.flatten(2).sum(-1) > 0
    out = {"object_mask": object_mask, "depth": depth,
           "depth_valid": depth_valid, "part_masks": part_masks,
           "part_valid": part_valid}

    def expand(t: torch.Tensor) -> torch.Tensor:
        return t.unsqueeze(0).expand(batch, *t.shape).contiguous()

    if device is not None:
        out = {k: v.to(device) for k, v in out.items()}
    return {k: expand(v) for k, v in out.items()}
