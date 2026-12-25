"""Phase 13 P3: OBB trust gate matrix — positive/negative examples (>=2 each)."""

from __future__ import annotations

from p2s.scene.obb_gate import (CANDIDATE_ENUM, build_gate_log, decide_candidate,
                                gate_summary)


# ---- positive examples (known-beneficial OBB candidates -> accept) --------

def test_positive_synthetic_well_observed_cabinet_accepted():
    out = decide_candidate({
        "object_id": "rear_wall_cabinets", "n_views": 8,
        "center_shift_m": 0.02, "center_dispersion_m": 0.05,
        "obb_size": [1.0, 0.45, 0.92], "facts_size": [0.98, 0.47, 0.90],
    }, domain="synthetic_9")
    assert out["candidate"] == "accept" and out["decision"] == "accept"
    assert out["fallback"] == "none"
    assert out["metric"]["size_consistent"] is True


def test_positive_real_well_observed_object_accepted():
    out = decide_candidate({
        "object_id": "cheezit_box", "n_views": 10, "view_fraction": 0.8,
        "center_shift_m": 0.03, "center_dispersion_m": 0.05,
        "obb_size": [0.16, 0.06, 0.21], "facts_size": [0.16, 0.07, 0.20],
    }, domain="real_ycb")
    assert out["candidate"] == "accept" and out["decision"] == "accept"
    assert out["control_state"] == "pre_obb"


# ---- negative examples (known-harmful OBB candidates -> reject / rollback) --

def test_negative_real_occluded_object_rejected_to_pre_obb():
    out = decide_candidate({
        "object_id": "tomato_soup_can", "n_views": 3, "view_fraction": 0.3,
        "center_shift_m": 0.40, "center_dispersion_m": 0.10,
        "obb_size": [0.07, 0.07, 0.10], "facts_size": [0.07, 0.07, 0.10],
    }, domain="real_ycb")
    assert out["candidate"] == "reject_occluded"
    assert out["decision"] == "reject" and out["fallback"] == "pre_obb"


def test_negative_real_large_center_shift_rejected():
    # reproduces the Phase 12 negative transfer magnitude (0.775 m)
    out = decide_candidate({
        "object_id": "mustard_bottle", "n_views": 8, "view_fraction": 0.7,
        "center_shift_m": 0.775, "center_dispersion_m": 0.08,
        "obb_size": [0.09, 0.09, 0.19], "facts_size": [0.09, 0.09, 0.19],
    }, domain="real_ycb")
    assert out["candidate"] == "reject_center_shift"
    assert out["decision"] == "reject" and out["fallback"] == "pre_obb"


def test_negative_low_views_and_size_inconsistent_rejected():
    low = decide_candidate({
        "object_id": "x", "n_views": 1, "view_fraction": 0.9,
        "center_shift_m": 0.01, "obb_size": [1, 1, 1], "facts_size": [1, 1, 1],
    }, domain="real_ycb")
    assert low["candidate"] == "reject_low_views"
    sz = decide_candidate({
        "object_id": "x", "n_views": 5, "view_fraction": 0.9,
        "center_shift_m": 0.01, "obb_size": [2, 2, 2], "facts_size": [1, 1, 1],
    }, domain="real_ycb")
    assert sz["candidate"] == "reject_size_inconsistent"


def test_structural_and_measure_refit_candidates():
    na = decide_candidate({"object_id": "room", "replacement": "structural/program"},
                          domain="real_ycb")
    assert na["candidate"] == "not_applicable" and na["fallback"] == "none"
    refit = decide_candidate({"object_id": "x", "replacement": "measure_box_refit",
                              "prior_calibrated": True}, domain="real_ycb")
    assert refit["decision"] == "accept" and refit["replacement"] == "measure_box_refit"


def test_gate_log_covers_all_candidates_and_summarises():
    log = build_gate_log("000050", "real_ycb", [
        {"object_id": "a", "candidates": [
            {"candidate": "accept", "n_views": 8, "view_fraction": 0.8,
             "center_shift_m": 0.02, "obb_size": [1, 1, 1], "facts_size": [1, 1, 1]}]},
        {"object_id": "b", "candidates": [
            {"candidate": "accept", "n_views": 8, "view_fraction": 0.3,
             "center_shift_m": 0.4, "obb_size": [1, 1, 1], "facts_size": [1, 1, 1]},
            {"candidate": "not_applicable", "replacement": "structural/program"}]},
    ])
    assert set(CANDIDATE_ENUM) >= {"accept", "reject_occluded", "not_applicable"}
    assert log["schema_version"] == "phase13_obb_gate_v1"
    assert log["summary"]["n_candidates"] == 3
    assert log["summary"]["n_accepted"] == 1
    assert log["summary"]["n_rejected"] == 2
    assert log["summary"]["log_coverage_fraction"] == 1.0
    summ = gate_summary([log])
    assert summ["log_coverage_fraction"] == 1.0
    assert summ["n_accepted"] == 1 and summ["n_rejected"] == 2
