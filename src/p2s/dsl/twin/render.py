"""nvdiffrast rasterization of tensor-side scenes (P6).

The rasterizer consumes :class:`TwinScene` objects and a list of camera views
(OpenCV K / world-to-camera, as written by `cameras_for_bbox`).  It returns,
per view, the antialiased object alpha, camera-space depth and per-Link masks,
all differentiable with respect to vertex positions.

Depth is camera-space z (metres), matching Blender's Z pass.  Every scene in a
batch must share one topology (same program, same resolution), which is what
the optimizer's population is.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import torch

from p2s.dsl.twin.scene import TwinScene

_CTX_CACHE: dict[str, Any] = {}
NEAR = 0.01
FAR = 100.0


def _import_dr():
    try:
        import nvdiffrast.torch as dr
    except ImportError as exc:  # pragma: no cover - container always has it
        raise RuntimeError("nvdiffrast is required for rasterization") from exc
    return dr


def get_context(device: torch.device | str = "cuda"):
    key = str(device)
    if key in _CTX_CACHE:
        return _CTX_CACHE[key]
    dr = _import_dr()
    try:
        ctx = dr.RasterizeGLContext(device=device)
    except Exception:
        ctx = dr.RasterizeCudaContext(device=device)
    _CTX_CACHE[key] = ctx
    return ctx


def scene_world_batch(scenes: Sequence[TwinScene]) -> tuple[torch.Tensor, torch.Tensor, list[str]]:
    """Stack world-space vertices and per-vertex link ids for a population."""
    if not scenes:
        raise ValueError("no scenes to rasterize")
    names = scenes[0].names
    verts = []
    for scene in scenes:
        if scene.names != names:
            raise ValueError("raster batch must share one link structure")
        verts.append(scene.world_verts())
    return torch.stack(verts, dim=0), scenes[0].link_ids(), names


def _clip_positions(verts: torch.Tensor, view: dict[str, Any]) -> torch.Tensor:
    """World vertices (B,V,3) -> clip-space (B,V,4)."""
    k = torch.tensor(view["K"], dtype=verts.dtype, device=verts.device)
    t_batch = view.get("T_batch_torch")
    if t_batch is not None:
        # Phase 16 P1: per-batch-element camera transforms (B, 3, 4), possibly
        # carrying gradients for camera-correction parameters.
        t_batch = t_batch.to(device=verts.device, dtype=verts.dtype)
        if t_batch.shape[0] == 1 and verts.shape[0] > 1:
            t_batch = t_batch.expand(verts.shape[0], -1, -1, -1)
        rot = t_batch[:, :, :3]
        trans = t_batch[:, :, 3]
        cam = torch.einsum("bvj,bij->bvi", verts, rot) + trans.unsqueeze(1)
    else:
        t = torch.tensor(view["T_world_to_cam"], dtype=verts.dtype, device=verts.device)
        cam = verts @ t[:3, :3].transpose(0, 1) + t[:3, 3]
    height, width = int(view["_height"]), int(view["_width"])
    orig_w, orig_h = view.get("image_size", [width, height])
    sx, sy = width / float(orig_w), height / float(orig_h)
    fx, fy = k[0, 0] * sx, k[1, 1] * sy
    cx, cy = k[0, 2] * sx, k[1, 2] * sy
    x, y, z = cam[..., 0], cam[..., 1], cam[..., 2]
    if view.get("projection") == "orthographic":
        x_clip = (2.0 * fx / width) * x + (2.0 * cx / width - 1.0)
        y_clip = -(2.0 * fy / height) * y + (1.0 - 2.0 * cy / height)
        z_clip = 2.0 * (z - NEAR) / (FAR - NEAR) - 1.0
        w_clip = torch.ones_like(z)
    else:
        x_clip = (2.0 * fx / width) * x + (2.0 * cx / width - 1.0) * z
        y_clip = -(2.0 * fy / height) * y + (1.0 - 2.0 * cy / height) * z
        # Our camera z is positive (OpenCV convention).  Map near -> -1 and
        # far -> +1 with w = z:  z_clip/z = ((f+n)/(f-n)) - 2fn/((f-n) z).
        z_clip = ((FAR + NEAR) / (FAR - NEAR)) * z - (2.0 * FAR * NEAR / (FAR - NEAR))
        w_clip = z
    return torch.stack([x_clip, y_clip, z_clip, w_clip], dim=-1)


@dataclass
class RasterOutput:
    alpha: torch.Tensor        # (C,H,W,1) for one scene, (B,C,H,W,1) for a batch
    depth: torch.Tensor        # same leading shape
    link_masks: torch.Tensor   # (..., L, H, W)
    names: list[str]

    def squeeze_batch(self) -> "RasterOutput":
        return RasterOutput(self.alpha[0], self.depth[0], self.link_masks[0],
                            self.names)


def rasterize(scenes: TwinScene | Sequence[TwinScene],
              cameras: Sequence[dict[str, Any]],
              resolution: int | tuple[int, int] = 256,
              device: torch.device | str | None = None) -> RasterOutput:
    dr = _import_dr()
    batch_scene = scenes if isinstance(scenes, (list, tuple)) else [scenes]
    height, width = (resolution, resolution) if isinstance(resolution, int) else resolution
    verts, link_ids, names = scene_world_batch(batch_scene)
    device = device or verts.device
    if str(device).startswith("cuda"):
        verts = verts.to(device)
    ctx = get_context(device)

    alphas, depths, link_masks = [], [], []
    tri = batch_scene[0].faces().to(dtype=torch.int32, device=verts.device).contiguous()
    for view in cameras:
        view = dict(view)
        view["_height"], view["_width"] = height, width
        pos = _clip_positions(verts, view).contiguous()
        rast, _ = dr.rasterize(ctx, pos, tri, (height, width))
        t_batch = view.get("T_batch_torch")
        if t_batch is not None:
            t_batch = t_batch.to(device=verts.device, dtype=verts.dtype)
            if t_batch.shape[0] == 1 and verts.shape[0] > 1:
                t_batch = t_batch.expand(verts.shape[0], -1, -1, -1)
            cam = (torch.einsum("bvj,bij->bvi", verts, t_batch[:, :, :3])
                   + t_batch[:, :, 3].unsqueeze(1)).contiguous()
        else:
            transform = torch.tensor(view["T_world_to_cam"], dtype=verts.dtype,
                                     device=verts.device)
            cam = (verts @ transform[:3, :3].transpose(0, 1)
                   + transform[:3, 3]).contiguous()
        depth = dr.interpolate(cam[..., 2:3].contiguous(), rast, tri)[0][..., 0]
        ids = dr.interpolate(link_ids.to(verts.device).float()[:, None].contiguous(),
                             rast, tri)[0][..., 0]
        covered = (rast[..., 3:4] > 0).to(verts.dtype).contiguous()
        alpha = dr.antialias(covered, rast, pos, tri)
        masks = []
        for index in range(len(names)):
            # `link_ids` is 0-based; comparing to index+1 left the first Link
            # mask empty and shifted every other mask (part-loss bug).
            raw = (ids.round() == index).to(verts.dtype).unsqueeze(-1) * covered
            masks.append(dr.antialias(raw, rast, pos, tri).squeeze(-1))
        # nvdiffrast stores row 0 at the bottom; every consumer (the RGB, the
        # benchmark GT masks, the numpy silhouette and the depth arrays) uses
        # the top-down image convention, so flip here once (2026-12-08: the
        # benchmark fits were vertical mirrors of their targets).
        alphas.append(torch.flip(alpha, dims=[-3]))
        depths.append(torch.flip(depth.unsqueeze(-1), dims=[-3]))
        link_masks.append(torch.flip(torch.stack(masks, dim=1), dims=[-2]))
    return RasterOutput(torch.stack(alphas, dim=1), torch.stack(depths, dim=1),
                        torch.stack(link_masks, dim=1), names)
