"""Measurement primitives added in Phase 3 (paper A.2.1, simplified).

The Phase 2 perception front end produces object masks and metric depth.  Phase 3
adds two deterministic measurements on top of them:

  * ``carving`` - voxel-vote depth carving of an object's bounding box
    (2 cm grid, as specified in the plan; the paper's volumetric voting is
    simplified to one vote per view per voxel);
  * ``planes``  - RANSAC plane fitting over the scene depth maps.

Both consume the Phase 2 evidence layout (``mask/<view>.npy``,
``depth/<view>.npy``, ``cameras.json`` with OpenCV K and world-to-camera T) and
return plain JSON-serializable dicts carrying an explicit source annotation.
"""

from __future__ import annotations

from p2s.measurement.carving import carve_bbox, carve_points
from p2s.measurement.facts import make_facts, read_facts, write_facts
from p2s.measurement.planes import fit_planes

__all__ = [
    "carve_bbox",
    "carve_points",
    "fit_planes",
    "make_facts",
    "read_facts",
    "write_facts",
]
