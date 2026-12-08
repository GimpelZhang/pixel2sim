"""PyTorch tensor-side implementation of the DSL (Phase 2).

The module mirrors `p2s.dsl.blender_impl` primitive by primitive but keeps
every vertex coordinate as a differentiable tensor.  Topology (vertex and face
counts) is fixed by the resolution arguments, never by parameter values.
"""

from p2s.dsl.twin.kernels import (
    apply_pose,
    build_primitive,
    build_primitives,
    rotation_matrix,
    transform_points,
)
from p2s.dsl.twin.scene import TwinScene, evaluate, run_program

__all__ = [
    "apply_pose",
    "build_primitive",
    "build_primitives",
    "rotation_matrix",
    "transform_points",
    "TwinScene",
    "evaluate",
    "run_program",
]
