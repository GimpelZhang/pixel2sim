"""Phase 13 P4: perception dual-arm attribution prereg criteria."""

from __future__ import annotations

from tools.phase13.ceiling_arm_eval import decide_attribution


def test_attribution_perception_base_bottleneck():
    rep = {"obj_at_25_full": 0.33, "obj_at_25_same_set": 0.52,
           "measurement_residual_share": 0.83}
    eng = {"obj_at_25_full": 0.40, "obj_at_25_same_set": 0.60,
           "measurement_residual_share": 0.70}
    out = decide_attribution(rep, eng)
    assert out["verdict"] == "perception_base_bottleneck"
    assert out["share_verdict"] == "perception_base_improves_share"
    assert out["obj_diff_full"] == 0.07


def test_attribution_method_gap_dominant_and_no_share_gain():
    rep = {"obj_at_25_full": 0.33, "obj_at_25_same_set": 0.52,
           "measurement_residual_share": 0.83}
    eng = {"obj_at_25_full": 0.35, "obj_at_25_same_set": 0.54,
           "measurement_residual_share": 0.80}
    out = decide_attribution(rep, eng)
    assert out["verdict"] == "method_gap_dominant"
    assert out["share_verdict"] == "no_material_share_improvement"


def test_attribution_inconclusive_when_missing():
    out = decide_attribution({}, {})
    assert out["verdict"] == "inconclusive"
