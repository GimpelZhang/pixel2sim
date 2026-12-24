"""Phase 10 P0: instrument fixes (semantic assignment v2, alignment helpers)."""

from __future__ import annotations

import numpy as np
import pytest


def _box(lo, hi):
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    return {"min": lo.tolist(), "max": hi.tolist(),
            "center": ((lo + hi) / 2).tolist(),
            "size": (hi - lo).tolist()}


def _gt(oid, category, lo, hi, free=False):
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    return {"id": oid, "category": category, "free": free,
            "bbox_min": lo.tolist(), "bbox_max": hi.tolist(),
            "center": ((lo + hi) / 2).tolist(),
            "diagonal": float(np.linalg.norm(hi - lo))}


def test_semantic_v2_restricts_category_compatibility():
    from tools.phase8.gap_closure_eval import assign_predictions_to_gt

    gt = [
        _gt("cab", "kitchen cabinet", [0, 0, 0], [4, 2, 1]),
        _gt("dw", "dishwasher", [2, 0, 0], [2.7, 0.8, 1]),
    ]
    predicted = {
        # Dishwasher prediction sits inside the big cabinet box: v1 swallows
        # it into the cabinet, v2 must route it to the dishwasher GT.
        "my_dw": _box([2.0, 0.0, 0.0], [2.6, 0.7, 0.9]),
    }
    plan = {"my_dw": {"object_id": "my_dw", "category": "dishwasher",
                      "free": False}}
    v1 = assign_predictions_to_gt(gt, predicted, plan, version="v1_legacy")
    assert v1["assignments"]["cab"] == ["my_dw"]
    assert v1["assignments"]["dw"] == []
    v2 = assign_predictions_to_gt(gt, predicted, plan, version="semantic_v2")
    assert v2["assignments"]["dw"] == ["my_dw"]
    assert v2["assignments"]["cab"] == []


def test_semantic_v2_unassigns_when_no_compatible_gt():
    from tools.phase8.gap_closure_eval import assign_predictions_to_gt

    gt = [_gt("cab", "kitchen cabinet", [0, 0, 0], [2, 2, 1])]
    predicted = {"fridge": _box([0.1, 0.1, 0.1], [0.8, 1.0, 1.9])}
    plan = {"fridge": {"object_id": "fridge", "category": "refrigerator",
                       "free": False}}
    result = assign_predictions_to_gt(gt, predicted, plan,
                                      version="semantic_v2")
    assert result["unassigned"] == ["fridge"]
    assert result["unmatched_gt"] == ["cab"]


def test_containment_tie_breaks_by_iou_not_row_order():
    from tools.phase8.gap_closure_eval import assign_predictions_to_gt

    # Two overlapping cabinets both contain the prediction (distance 0).
    # The smaller box has much higher IoU with the prediction and should win
    # even though it comes second in GT order.
    gt = [
        _gt("big", "kitchen cabinet", [0, 0, 0], [5, 5, 2]),
        _gt("small", "kitchen cabinet", [1, 1, 0], [1.6, 1.6, 1]),
    ]
    predicted = {"counter": _box([1.0, 1.0, 0.0], [1.5, 1.5, 0.9])}
    plan = {"counter": {"object_id": "counter", "category": "countertop",
                        "free": False}}
    v1 = assign_predictions_to_gt(gt, predicted, plan, version="v1_legacy")
    assert v1["assignments"]["big"] == ["counter"]  # legacy row-order bug
    v2 = assign_predictions_to_gt(gt, predicted, plan, version="semantic_v2")
    assert v2["assignments"]["small"] == ["counter"]
    assert v2["assignments"]["big"] == []


def test_free_shape_compatibility():
    from tools.phase8.gap_closure_eval import assign_predictions_to_gt

    gt = [
        _gt("small box", "small box", [0, 0, 0], [0.1, 0.1, 0.1], free=True),
        _gt("small cylinder", "small cylinder", [0.2, 0, 0], [0.3, 0.1, 0.1],
            free=True),
    ]
    predicted = {
        "p3_free_cylinder": _box([0.0, 0.0, 0.0], [0.1, 0.1, 0.1]),
    }
    plan = {"p3_free_cylinder": {"object_id": "p3_free_cylinder",
                                 "category": "cylinder", "free": True}}
    result = assign_predictions_to_gt(gt, predicted, plan,
                                      version="semantic_v2")
    assert result["assignments"]["small cylinder"] == ["p3_free_cylinder"]
    assert result["assignments"]["small box"] == []


def test_alignment_instruments_return_consistent_frames():
    from p2s.metrics.alignment import align_umeyama

    # Identity rigs in the same frame -> identity similarity.
    views_gt = [{"name": f"orbit0{i}",
                 "T_world_to_cam": np.eye(4).tolist()} for i in range(4)]
    for i, view in enumerate(views_gt):
        T = np.eye(4)
        T[:3, 3] = [i * 0.5, 0.0, 1.5]
        view["T_world_to_cam"] = T.tolist()
    result = align_umeyama({"views": views_gt}, {"views": views_gt})
    assert result["scale"] == pytest.approx(1.0)
    assert result["rms_m"] == pytest.approx(0.0, abs=1e-9)
    assert np.asarray(result["rotation"]) == pytest.approx(np.eye(3))


def test_minimal_rotation_maps_up_to_z():
    from p2s.metrics.alignment import _minimal_rotation_to_z

    up = np.array([0.0, -0.9, -0.4])
    up = up / np.linalg.norm(up)
    R = _minimal_rotation_to_z(up)
    assert (R @ up) == pytest.approx([0.0, 0.0, 1.0])
    assert np.linalg.det(R) == pytest.approx(1.0)
