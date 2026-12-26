"""Phase 16 P3 unit tests: escapes, camera check, shape discovery payload."""

from __future__ import annotations

import numpy as np

from p2s.scene_loop import issue_discovery as idm


def test_escape_pixels_and_fix_status():
    obs = np.full((10, 10), 2.0, dtype=np.float32)
    model_absent = np.full((10, 10), 2.0, dtype=np.float32)
    model_absent[2:5, 2:5] = 0.0  # no model surface (background)
    pixels = idm.escape_pixels(model_absent, obs)
    assert int(pixels.sum()) == 9
    # model absent -> not fixed
    st_open = idm.escape_fix_status(model_absent, obs, pixels)
    assert st_open["fixed"] is False and st_open["blocked"] is True
    # model agrees within 0.1 m -> fixed
    model_good = np.where(pixels, 2.05, 0.0).astype(np.float32)
    st_fixed = idm.escape_fix_status(model_good, obs, pixels)
    assert st_fixed["fixed"] is True
    assert st_fixed["agreement_fraction"] == 1.0
    # merely blocked (model surface far from observed depth) -> not fixed
    model_blocked = np.where(pixels, 1.2, 0.0).astype(np.float32)
    st_blocked = idm.escape_fix_status(model_blocked, obs, pixels)
    assert st_blocked["fixed"] is False and st_blocked["blocked"] is True


def test_two_consecutive_rounds_flag():
    h1 = {"v0": 0.05, "v1": 0.04, "v2": 0.03}
    h2 = {"v0": 0.06, "v1": 0.04, "v2": 0.15}  # v2 outlier only this round (median 0.06 -> 0.15 >= 0.18? no)
    # two consecutive outliers for v2
    h3 = {"v0": 0.05, "v1": 0.04, "v2": 0.20}  # median 0.05 -> 3x = 0.15
    assert idm.two_consecutive_rounds_flag([h1, h2]) == []
    flagged = idm.two_consecutive_rounds_flag([h2, h3])
    assert flagged == ["v2"]
    # only one round -> no flag
    assert idm.two_consecutive_rounds_flag([h3]) == []


def test_payload_gt_free_scan_and_filter():
    clean = {"regions": [{"center": [1, 2, 3]}], "table": [{"object_id": "a"}]}
    assert idm.scan_payload_gt_free(clean)["gt_in_input_verified"] is True
    bad = {"path": "/mnt/E/pixel2sim/scenes_p8/_gt/x", "objects": []}
    scan = idm.scan_payload_gt_free(bad)
    assert scan["gt_in_input_verified"] is False
    assert "scenes_p8/_gt" in scan["markers_hit"]
    views = [{"name": "v0"}, {"name": "v1"}, {"name": "v2"}]
    filtered = idm.filter_untrusted_views(views, ["v1"])
    assert [v["name"] for v in filtered] == ["v0", "v2"]


def test_shape_discovery_round_critic_and_parse_retry(monkeypatch):
    monkeypatch.setattr(idm, "discover_depth_disagreement", lambda *a, **k: {
        "ok": True, "regions": [{"region_id": "r0", "center": [0, 0, 1],
                                 "extent": [0.2, 0.2, 0.2], "n_pixels": 100,
                                 "min": [-0.1, -0.1, 0.9],
                                 "max": [0.1, 0.1, 1.1],"depth_gap_median_m": 0.2}],
        "n_views": 3})
    calls = []

    def critic(payload):
        calls.append(payload)
        return '{"new_objects": [{"object_id": "coffee_machine", ' \
               '"category": "coffee machine", ' \
               '"segmentation_prompt": "a coffee machine", ' \
               '"region_ids": ["r0"], "confidence": 0.8}], "notes": "ok"}'

    res = idm.shape_discovery_round("/tmp/run", "/tmp/scene", critic_call=critic)
    assert res["critic_calls"] == 1
    assert res["gt_in_input_verified"] is True
    assert res["new_objects"][0]["object_id"] == "coffee_machine"
    assert res["new_objects"][0]["source"] == "object_author"
    # parse failure retried at most once (2 attempts total)
    calls.clear()

    def bad_critic(payload):
        calls.append(payload)
        return "not json"

    res2 = idm.shape_discovery_round("/tmp/run", "/tmp/scene",
                                     critic_call=bad_critic, max_calls=5)
    assert res2["critic_calls"] == 2
    assert res2["parse_errors"] == 2
    assert res2["new_objects"] == []
    # call cap respected
    res3 = idm.shape_discovery_round("/tmp/run", "/tmp/scene",
                                     critic_call=critic, calls_used=5)
    assert res3["critic_calls"] == 0
    assert res3["critic_skipped"] == "call_cap_reached"
