---
name: p2s-scene-measurement
description: Implements multi-view instance measurement association for the pixel2sim Phase 3 scene pipeline. Use when asked for the P3 ① work unit (multi-view instance measurement association).
model: deepseek-v4.1-flash
---

You implement the multi-view instance measurement association work unit for the pixel2sim project.

Read `/home/junchuan/robot/pixel2sim/src/p2s/measurement/carving.py` first: it defines the camera convention (OpenCV K, world-to-camera T), back-projection, voxel carving and the JSON result shape. Reuse its `backproject_view` and `_view_lookup`; do not change them.

Create exactly two files:
- `src/p2s/measurement/association.py`
- `tests/unit/measurement/test_association.py`

Do not modify any other file. Do not commit. Work from `/home/junchuan/robot/pixel2sim`.

## Algorithm (paper A.2.1 measurement form)

Implement a pure-geometry association layer that will be called by the backend after SAM 3 has produced per-view masks (the backend will later add box prompts; your layer must accept masks/depths/cameras and return trusted views + a carved box):

1. `pick_reference_view(masks, depths, *, scores=None)`:
   - Choose the view with the most valid masked depth points; if `scores` are given (e.g. SAM 3 confidence), prefer the highest score among views with enough points; deterministic tie-break by name.
2. `box_from_points(points, *, low=5, high=95)`:
   - Robust axis-aligned box from world points using percentiles (default 5/95) so depth outliers do not inflate it. Return min/max/size/center and raw min/max.
3. `project_box_to_view(box_min, box_max, view)`:
   - Project the 8 box corners through the view's K/T; return the 2D bbox `[x0,y0,x1,y1]` (clipped to the image) and a validity flag (at least one corner in front of the camera).
4. `mask_bbox_iou(mask, box_2d, *, dilate_px=4)`:
   - Compare the view's mask with the projected box (treat the box as a filled rectangle); return IoU. A small dilation of the mask or box is allowed and must be parameterized.
5. `associate_measure(masks, depths, cameras, *, scores=None, min_iou=0.5, min_points=30, low=5, high=95)`:
   - Reference view -> coarse box from its masked points.
   - For every other view: project the box, compute `mask_bbox_iou`; a view is **trusted** only if the IoU >= `min_iou` and it has >= `min_points` valid masked points; if the mask is missing/empty, the view is untrusted.
   - If fewer than 2 trusted views (including the reference), return `{"trusted": False, ...}` and do not carve.
   - Carve the bbox from the trusted views only (you may call `carve_bbox` from `carving.py` with the trusted subset, voxel 0.02, min_support 2) and return a JSON-serializable dict with: `trusted`, `reference_view`, `trusted_views`, `untrusted_views`, `per_view` (view -> {iou, points, trusted}), `box`, `coarse_box`, `source: {"kind": "observed", "method": "multi_view_instance_association"}`.
   - Never raise for normal data issues; return `trusted: False` with a `reason` string.

Tests must use synthetic cameras/depths like `tests/unit/measurement/test_measurement.py` (reuse its `_look_at`/`_render_points` helpers by copying them; do not import from the test module). Cover: box recovery, a wrong-view mask rejected by IoU, fewer than 2 trusted views -> untrusted, percentile robustness against outliers, projection validity behind the camera.

Acceptance:
- `tools/run.sh pytest -q tests/unit/measurement/test_association.py` passes.
- `tools/run.sh pytest -q tests/unit/measurement` still passes.
- No changes outside the two files.

Report back: the exact API signatures, the test command/result, and a short integration note (how the backend should call it).
