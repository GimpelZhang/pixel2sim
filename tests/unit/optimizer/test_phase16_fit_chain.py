"""Phase 16 P2 unit tests: hinge objective, widening, fitted facts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import torch

from p2s.optimizer.hinge import (
    HINGE_WEIGHT,
    HINGE_WEIGHTS,
    clause_thresholds,
    hinge_losses,
    hinge_objective_record,
    param_bounds_hinge,
    pose_bounds_hinge,
)
from p2s.optimizer.params import ParamBounds
from p2s.optimizer.widening import (bound_hit, recenter_interval,
                                    widen_interval)
from p2s.scene import fitted_facts as ff


def test_hinge_weight_table_frozen_equal_weights():
    assert HINGE_WEIGHT == 1.0
    assert set(HINGE_WEIGHTS.values()) == {1.0}
    assert len(HINGE_WEIGHTS) == 6
    rec = hinge_objective_record(True)
    assert rec["enabled"] is True
    assert rec["form"] == "squared_hinge"
    assert rec["weights_frozen_at_p0"] is True
    assert rec["no_weight_tuning_mid_run"] is True


def test_hinge_losses_zero_when_clauses_satisfied_and_positive_violated():
    th = {"mean_iou_gain": 0.002, "worst_view_drop": 0.02,
          "any_view_drop": 0.05, "edge_growth_ratio": 2.0,
          "pose_rotation_deg": 20.0, "pose_translation_m": 0.2}
    init = torch.tensor([0.80, 0.80, 0.80])
    good = torch.tensor([[0.86, 0.86, 0.86]])
    edge = torch.tensor([1.0])
    assert float(hinge_losses(good, init, edge, th)[0]) == pytest.approx(0.0)
    # no IoU gain -> mean_iou_gain hinge = (0.002 - 0)^2
    same = init.unsqueeze(0)
    h = float(hinge_losses(same, init, edge, th)[0])
    assert h == pytest.approx(0.002 ** 2, abs=1e-9)
    # worst view drops 0.05 > 0.02 -> hinge (0.03)^2 (or more if any drop)
    drop = torch.tensor([[0.90, 0.70, 0.90]])
    h2 = float(hinge_losses(drop, torch.tensor([0.80, 0.80, 0.80]), edge,
                            th)[0])
    assert h2 > 0.0
    # edge growth above 2.0 priced as hinge
    h3 = float(hinge_losses(good, init, torch.tensor([3.0]), th)[0])
    assert h3 == pytest.approx(1.0, abs=1e-6)


def test_pose_and_param_bounds_hinges():
    assert pose_bounds_hinge([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]) == 0.0
    assert pose_bounds_hinge([1.0, 0.0, 0.0], [0.0, 0.0, 0.0]) > 0.0
    bounds = {"W": ParamBounds("W", 0.2, 0.15, 0.25, False)}
    assert param_bounds_hinge({"W": 0.2}, bounds) == 0.0
    assert param_bounds_hinge({"W": 0.3}, bounds) == pytest.approx(0.0025)
    th = clause_thresholds({"admission": {"min_mean_iou_gain": 0.002,
                                          "max_worst_view_drop": 0.02,
                                          "max_any_view_drop": 0.05,
                                          "max_edge_growth_ratio": 2.0}})
    assert th["mean_iou_gain"] == 0.002


def test_widening_literal_semantics():
    assert bound_hit(0.0, 1.0, 0.995, 0.02) == "hi"
    assert bound_hit(0.0, 1.0, 0.005, 0.02) == "lo"
    assert bound_hit(0.0, 1.0, 0.5, 0.02) is None
    # twice the span, centered on the reached bound
    lo, hi = widen_interval(0.0, 1.0, "hi")
    assert (lo, hi) == pytest.approx((0.0, 2.0))
    # never changes sign (positive range cannot go negative)
    lo2, hi2 = widen_interval(0.5, 1.0, "lo")
    assert lo2 == pytest.approx(0.0) and hi2 == pytest.approx(1.0)
    # recenter at value: twice span centered at value
    lo3, hi3 = recenter_interval(0.0, 1.0, 0.8)
    assert (lo3, hi3) == pytest.approx((0.0, 1.8))


def test_fitted_facts_write_read_and_override(tmp_path: Path):
    obj = tmp_path / "obj"
    obj.mkdir()
    (obj / "program.py").write_text("# program text\n", encoding="utf-8")
    fit = {
        "object_id": "obj", "admitted": True, "rejection_reasons": [],
        "parameters": {"W": 0.612, "D": 0.40},
        "search_widening": {"applied": False, "constants": []},
        "hinge_objective": {"enabled": True, "weights": HINGE_WEIGHTS},
    }
    rec = ff.write_fitted_facts(obj, fit, round_index=2,
                                previous_values={"W": 0.60, "D": 0.40})
    assert rec["written_by"] == "harness"
    assert rec["round"] == 2
    assert rec["entries"]["W"]["value"] == pytest.approx(0.612)
    assert rec["entries"]["W"]["previous"] == pytest.approx(0.60)
    assert rec["entries"]["W"]["source"] == "fitted"
    assert rec["entries"]["W"]["admitted"] is True
    for key in ("value", "previous", "source", "views_seen", "admitted",
                "admission_reasons", "parity_bbox_delta_m"):
        assert key in rec["entries"]["W"]
    assert rec["program_sha256"] == ff.program_sha256(obj)
    overrides = ff.admitted_overrides(obj)
    assert overrides == pytest.approx({"W": 0.612, "D": 0.40})
    # rejected fit -> assumed entries, no overrides
    fit_bad = dict(fit, admitted=False, rejection_reasons=["mean_iou_gain"])
    rec_bad = ff.write_fitted_facts(obj, fit_bad, round_index=3)
    assert rec_bad["entries"]["W"]["source"] == "assumed"
    assert rec_bad["entries"]["W"]["admitted"] is False
    assert ff.admitted_overrides(obj) == {}
    # materialization rejected -> defaults kept
    rec["materialization_rejected"] = True
    (obj / ff.FITTED_FACTS_FILE).write_text(json.dumps(rec),
                                            encoding="utf-8")
    assert ff.admitted_overrides(obj) == {}
