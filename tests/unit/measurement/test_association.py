"""Synthetic-camera tests for multi-view instance measurement association (P3)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from p2s.measurement.association import (
    associate_measure,
    box_from_points,
    mask_bbox_iou,
    pick_reference_view,
    project_box_to_view,
)

W = H = 160
FX = FY = 180.0
CX = CY = 80.0

LO = np.array([0.0, 0.0, 0.0])
HI = np.array([0.10, 0.10, 0.08])


def _normalize(v):
    return v / np.linalg.norm(v)


def _look_at(eye, target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0)) -> dict:
    eye = np.asarray(eye, dtype=float)
    forward = _normalize(np.asarray(target, dtype=float) - eye)
    right = _normalize(np.cross(forward, np.asarray(up, dtype=float)))
    down = np.cross(forward, right)
    rotation = np.stack([right, down, forward])
    translation = -rotation @ eye
    t = np.eye(4)
    t[:3, :3] = rotation
    t[:3, 3] = translation
    k = np.array([[FX, 0.0, CX], [0.0, FY, CY], [0.0, 0.0, 1.0]])
    return {"name": None, "K": k.tolist(), "T_world_to_cam": t.tolist(),
            "image_size": [W, H]}


def _render_points(points: np.ndarray, view: dict) -> tuple[np.ndarray, np.ndarray]:
    k = np.asarray(view["K"], dtype=float)
    t = np.asarray(view["T_world_to_cam"], dtype=float)
    cam = points @ t[:3, :3].T + t[:3, 3]
    z = cam[:, 2]
    valid = z > 1e-3
    u = k[0, 0] * cam[:, 0] / z + k[0, 2]
    v = k[1, 1] * cam[:, 1] / z + k[1, 2]
    ui = np.rint(u).astype(int)
    vi = np.rint(v).astype(int)
    ok = valid & (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
    depth = np.full((H, W), np.inf)
    np.minimum.at(depth, (vi[ok], ui[ok]), z[ok])
    mask = np.isfinite(depth)
    depth[~mask] = 0.0
    return mask, depth


def _box_surface(lo, hi, n=24) -> np.ndarray:
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    points = []
    for axis in range(3):
        a, b = [i for i in range(3) if i != axis]
        for side in (lo[axis], hi[axis]):
            for u in np.linspace(lo[a], hi[a], n):
                for v in np.linspace(lo[b], hi[b], n):
                    p = np.empty(3)
                    p[axis] = side
                    p[a] = u
                    p[b] = v
                    points.append(p)
    return np.asarray(points)


def _surrounding_cameras(lo, hi, *, extra_offsets=()) -> list[dict]:
    center = (np.asarray(lo, dtype=float) + np.asarray(hi, dtype=float)) / 2.0
    offsets = [(0.5, 0.05, 0.15), (-0.5, 0.05, 0.15),
               (0.05, 0.5, 0.15), (0.05, -0.5, 0.15), *extra_offsets]
    views = []
    for index, offset in enumerate(offsets):
        view = _look_at(center + np.asarray(offset))
        view["name"] = f"v{index}"
        views.append(view)
    return views


def _render_all(points: np.ndarray, views: list[dict]):
    masks, depths = {}, {}
    for view in views:
        mask, depth = _render_points(points, view)
        masks[view["name"]] = mask
        depths[view["name"]] = depth
    return masks, depths


def _mask_with_count(count: int, shape=(40, 40)) -> np.ndarray:
    mask = np.zeros(shape, dtype=bool)
    mask.ravel()[:count] = True
    return mask


def test_associate_recovers_box_and_trusts_consistent_views():
    points = _box_surface(LO, HI)
    views = _surrounding_cameras(LO, HI)
    masks, depths = _render_all(points, views)

    result = associate_measure(masks, depths, {"views": views})

    assert result["trusted"] is True
    assert result["reference_view"] in {view["name"] for view in views}
    assert set(result["trusted_views"]) == {"v0", "v1", "v2", "v3"}
    assert result["untrusted_views"] == []
    for stats in result["per_view"].values():
        assert stats["trusted"] is True
        assert stats["iou"] >= 0.5
        assert stats["points"] >= 30
    assert result["source"] == {"kind": "observed",
                                "method": "multi_view_instance_association"}
    box = result["box"]
    assert box is not None
    assert np.allclose(box["min"], LO, atol=0.02), (box["min"], LO)
    assert np.allclose(box["max"], HI, atol=0.02), (box["max"], HI)
    assert np.allclose(box["size"], HI - LO, atol=0.02)
    assert result["coarse_box"]["percentiles"] == [5.0, 95.0]
    # the result must cross the backend boundary as plain JSON
    json.dumps(result)


def test_associate_rejects_view_with_wrong_mask():
    points = _box_surface(LO, HI)
    views = _surrounding_cameras(LO, HI)
    masks, depths = _render_all(points, views)

    # A fifth camera observes a different instance, displaced sideways so its
    # mask is well populated but does not overlap the reference projection.
    center = (LO + HI) / 2.0
    wrong_view = _look_at(center + np.asarray((0.05, -0.5, 0.15)))
    wrong_view["name"] = "wrong"
    wrong_points = _box_surface(np.array([0.0, 0.20, 0.0]),
                                np.array([0.10, 0.25, 0.08]), n=12)
    wrong_mask, wrong_depth = _render_points(wrong_points, wrong_view)
    masks["wrong"] = wrong_mask
    depths["wrong"] = wrong_depth
    views = views + [wrong_view]

    result = associate_measure(
        masks, depths, {"views": views},
        scores={"v0": 0.99, "v1": 0.9, "v2": 0.8, "v3": 0.7, "wrong": 0.1})

    assert result["trusted"] is True
    assert result["reference_view"] == "v0"
    assert result["untrusted_views"] == ["wrong"]
    assert "wrong" not in result["trusted_views"]
    stats = result["per_view"]["wrong"]
    # Enough points, so it was rejected by geometry (IoU), not starvation.
    assert stats["points"] >= 30
    assert stats["iou"] < 0.3
    assert stats["trusted"] is False


def test_associate_untrusted_with_fewer_than_two_views():
    points = _box_surface(LO, HI)
    views = _surrounding_cameras(LO, HI)
    masks, depths = _render_all(points, views)
    only_reference = {"v0": masks["v0"]}
    only_reference_depths = {"v0": depths["v0"]}

    result = associate_measure(only_reference, only_reference_depths,
                               {"views": views})

    assert result["trusted"] is False
    assert "at least 2" in result["reason"]
    assert result["reference_view"] == "v0"
    assert result["trusted_views"] == ["v0"]
    assert result["box"] is None
    assert result["coarse_box"] is not None
    json.dumps(result)


def test_associate_untrusted_without_any_valid_points():
    views = _surrounding_cameras(LO, HI)
    empty = {view["name"]: np.zeros((H, W), dtype=bool) for view in views}
    zero_depth = {view["name"]: np.zeros((H, W), dtype=np.float32)
                  for view in views}

    result = associate_measure(empty, zero_depth, {"views": views})

    assert result["trusted"] is False
    assert "no view" in result["reason"]
    assert result["reference_view"] is None
    assert result["box"] is None


def test_box_from_points_percentiles_ignore_outliers():
    rng = np.random.default_rng(0)
    cluster = rng.uniform(0.0, 0.1, size=(200, 3))
    outliers = np.array([[5.0, 5.0, 5.0], [-3.0, -3.0, -3.0], [4.0, 4.0, 4.0]])

    box = box_from_points(np.vstack([cluster, outliers]))

    assert box["percentiles"] == [5.0, 95.0]
    # robust extents stay near the cluster ...
    assert np.all(np.asarray(box["min"]) > -0.05)
    assert np.all(np.asarray(box["max"]) < 0.2)
    # ... while the raw extents record the outliers.
    assert np.all(np.asarray(box["raw_max"]) >= 5.0)
    assert np.all(np.asarray(box["raw_min"]) <= -3.0)

    full = box_from_points(np.vstack([cluster, outliers]), low=0, high=100)
    assert np.allclose(full["min"], full["raw_min"])
    assert np.allclose(full["max"], full["raw_max"])


def test_box_from_points_rejects_empty_and_bad_percentiles():
    with pytest.raises(ValueError):
        box_from_points(np.zeros((0, 3)))
    with pytest.raises(ValueError):
        box_from_points(np.zeros((4, 2)))
    with pytest.raises(ValueError):
        box_from_points(np.zeros((4, 3)), low=90, high=10)


def test_project_box_validity_and_clipping():
    camera = _look_at((1.0, 0.0, 0.0), target=(0.0, 0.0, 0.0))

    behind = project_box_to_view((2.0, 2.0, 2.0), (2.1, 2.1, 2.1), camera)
    assert behind["valid"] is False
    assert behind["bbox"] is None
    assert behind["n_in_front"] == 0

    front = project_box_to_view(LO, HI, camera)
    assert front["valid"] is True
    assert front["n_in_front"] == 8
    x0, y0, x1, y1 = front["bbox"]
    assert 0.0 <= x0 <= x1 <= W - 1
    assert 0.0 <= y0 <= y1 <= H - 1

    # One corner in front is enough for the projection to be valid.
    straddling = project_box_to_view((0.5, 0.0, 0.0), (2.0, 0.1, 0.1), camera)
    assert straddling["valid"] is True
    assert 0 < straddling["n_in_front"] < 8


def test_mask_bbox_iou_identical_disjoint_and_dilation():
    mask = np.zeros((20, 20), dtype=bool)
    mask[5:15, 5:15] = True

    assert mask_bbox_iou(mask, [5, 5, 14, 14], dilate_px=0) == pytest.approx(1.0)
    assert mask_bbox_iou(mask, [0, 0, 3, 3], dilate_px=0) == 0.0
    assert mask_bbox_iou(mask, None) == 0.0
    assert mask_bbox_iou(np.zeros((20, 20), dtype=bool), [5, 5, 14, 14]) == 0.0

    shifted = [8, 8, 17, 17]
    tight = mask_bbox_iou(mask, shifted, dilate_px=0)
    dilated = mask_bbox_iou(mask, shifted, dilate_px=4)
    assert dilated > tight


def test_pick_reference_view_by_points_and_scores():
    depths = {"a": np.full((40, 40), 2.0), "b": np.full((40, 40), 2.0),
              "c": np.full((40, 40), 2.0)}
    masks = {"a": _mask_with_count(100), "b": _mask_with_count(200),
             "c": _mask_with_count(0)}

    # Most valid masked depth points wins; empty views are ignored.
    assert pick_reference_view(masks, depths) == "b"

    # Confidence wins among views with enough points.
    assert pick_reference_view(masks, depths,
                               scores={"a": 0.9, "b": 0.5, "c": 0.1}) == "a"

    # A high score on a view with too few points does not win.
    sparse = {"a": _mask_with_count(10), "b": _mask_with_count(100)}
    sparse_depths = {"a": depths["a"], "b": depths["b"]}
    assert pick_reference_view(sparse, sparse_depths,
                               scores={"a": 0.99, "b": 0.1}) == "b"

    # Equal evidence and equal score: deterministic by name.
    tied = {"a": _mask_with_count(100), "b": _mask_with_count(100)}
    tied_depths = {"a": depths["a"], "b": depths["b"]}
    assert pick_reference_view(tied, tied_depths) == "a"
    assert pick_reference_view(tied, tied_depths,
                               scores={"a": 0.5, "b": 0.5}) == "a"

    assert pick_reference_view(
        {"a": _mask_with_count(0)}, {"a": depths["a"]}) is None
