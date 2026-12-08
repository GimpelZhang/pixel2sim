"""GPU integration: nvdiffrast availability, P6 raster accuracy and gradients.

Requires the Phase 2 container (RTX 3090).  Per the plan, a missing GPU is a
failure, never a skip.
"""

from __future__ import annotations

import math

import torch

from p2s.dsl.twin.render import rasterize
from p2s.dsl.twin.scene import TwinProgram
from p2s.optimizer.loss import depth_loss, silhouette_loss

BOX = """
from p2s.dsl import Program
p = Program("box")
W = p.param("W", 0.20, bounds=(0.10, 0.30))
p.link("body").box(size=(W, 0.20, 0.10))
p.build()
"""


def _ortho_view(width=512, focal=1000.0, distance=1.0):
    k = [[focal, 0.0, width / 2.0], [0.0, focal, width / 2.0], [0.0, 0.0, 1.0]]
    t = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0],
         [0.0, 0.0, 1.0, distance], [0.0, 0.0, 0.0, 1.0]]
    return {"name": "ortho", "K": k, "T_world_to_cam": t,
            "projection": "orthographic", "image_size": [width, width]}


def test_cuda_and_nvdiffrast_available():
    assert torch.cuda.is_available(), "GPU integration tests require CUDA"
    import nvdiffrast.torch as dr  # noqa: F401


def test_silhouette_area_and_depth_match_theory():
    program = TwinProgram(BOX)
    scene = program.evaluate({"W": torch.tensor(0.20, dtype=torch.float32,
                                                device="cuda")})
    out = rasterize(scene, [_ortho_view()], resolution=512)
    alpha = out.alpha[0, 0, ..., 0]
    area = float((alpha > 0.5).sum())
    expected = (0.20 * 1000.0) ** 2
    assert abs(area - expected) / expected < 0.01, (area, expected)

    depth = out.depth[0, 0, ..., 0]
    inside = alpha > 0.99
    expected_depth = 1.0 - 0.10 / 2.0  # camera at z=-1 looks +Z; near face z=-0.05
    err = float((depth[inside] - expected_depth).abs().max())
    assert err / expected_depth < 1e-3, err


def test_silhouette_gradient_points_toward_larger_width():
    program = TwinProgram(BOX)
    width = torch.tensor(0.20, dtype=torch.float32, device="cuda",
                         requires_grad=True)
    # A small rotation keeps the silhouette edges off pixel boundaries, which
    # is where the antialiased gradient is defined.
    scene = program.evaluate({"W": width}, object_rpy=(0.0, 0.0, 0.2))
    out = rasterize(scene, [_ortho_view()], resolution=256)
    target = torch.zeros_like(out.alpha[..., 0])
    # Target silhouette is larger than the current ~100 px box.
    target[:, :, 40:216, 40:216] = 1.0
    loss = silhouette_loss(out.alpha, target)
    loss.backward()
    assert width.grad is not None
    assert float(width.grad) < 0, float(width.grad)


def test_single_link_mask_matches_alpha():
    program = TwinProgram(BOX)
    scene = program.evaluate({"W": torch.tensor(0.20, dtype=torch.float32,
                                                device="cuda")})
    out = rasterize(scene, [_ortho_view()], resolution=256)
    alpha = out.alpha[0, 0, :, :, 0]
    link = out.link_masks[0, 0, 0]
    assert float((alpha - link).abs().max()) < 1e-6
    assert float(link.sum()) > 100


def test_perspective_camera_renders_the_object():
    from p2s.eval_benchmark.p2.cameras import cameras_for_bbox

    program = TwinProgram(BOX)
    scene = program.evaluate({"W": torch.tensor(0.20, dtype=torch.float32,
                                                device="cuda")},
                             object_rpy=(0.0, 0.0, 0.1))
    cameras = cameras_for_bbox([-0.1, -0.1, 0.0], [0.1, 0.1, 0.1], resolution=256)
    out = rasterize(scene, cameras["views"], resolution=256)
    assert float(out.alpha.sum()) > 100
    inside = out.alpha[..., 0] > 0.5
    assert bool(inside.any())
    assert torch.isfinite(out.depth[..., 0][inside]).all()


def test_depth_loss_is_zero_at_truth_and_positive_off():
    program = TwinProgram(BOX)
    scene = program.evaluate({"W": torch.tensor(0.20, dtype=torch.float32,
                                                device="cuda")})
    out = rasterize(scene, [_ortho_view()], resolution=256)
    depth = out.depth
    valid = out.alpha[..., 0] > 0.99
    assert float(depth_loss(depth, depth[..., 0], valid)) < 1e-7
    shifted = depth + 0.05
    assert float(depth_loss(shifted, depth[..., 0], valid)) > 0
