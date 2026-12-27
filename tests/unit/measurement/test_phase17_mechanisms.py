"""Phase 17 mechanism unit tests (identity binding / recorrespondence / pose)."""

from __future__ import annotations

import numpy as np

from p2s.measurement.identity_binding import (
    bind_cross_view_identities,
    identity_binding_enabled,
    local_pose_refine_enabled,
    recorrespondence_enabled,
    scene_identity_record,
)


def _camera(name, pos, yaw):
    import math

    c, s = math.cos(yaw), math.sin(yaw)
    rot = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=float)
    t = np.eye(4)
    t[:3, :3] = rot
    t[:3, 3] = -rot @ np.asarray(pos, dtype=float)
    return {"name": name, "K": [[400, 0, 256], [0, 400, 256], [0, 0, 1]],
            "T_world_to_cam": t.tolist(), "image_size": [512, 512]}


def _synthetic_views(n_views=4):
    views = [_camera(f"v{i}", [i * 1.6 - 2.4, -3.5, 1.2],
                     (i - 1.5) * 0.25) for i in range(n_views)]
    masks, depths, images = {}, {}, {}
    for i, view in enumerate(views):
        mask = np.zeros((512, 512), dtype=bool)
        image = np.full((512, 512, 3), 128, dtype=np.uint8)
        if i < n_views - 1:
            mask[180:300, 180:300] = True
            depth = np.full((512, 512), 2.0, dtype=np.float32)
            image[mask] = (220, 40, 40)
        else:
            # last view sees a clearly different (tiny, near, blue) region
            mask[90:100, 60:70] = True
            depth = np.full((512, 512), 0.2, dtype=np.float32)
            image[mask] = (20, 30, 230)
        masks[view["name"]] = mask
        depths[view["name"]] = depth
        images[view["name"]] = image
    return views, masks, depths, images


def test_identity_binding_binds_consistent_cluster_first():
    views, masks, depths, images = _synthetic_views(4)
    res = bind_cross_view_identities(masks, depths, {"views": views},
                                     images=images, instance_id="obj")
    assert res["trusted"] is True
    assert res["mode"] == "multi_view"
    assert set(res["trusted_views"]) == {"v0", "v1", "v2"}
    assert res["untrusted_views"] == ["v3"]
    identity = res["identity"]
    assert identity["instance_id"] == "obj"
    assert identity["views"] == ["v0", "v1", "v2"]
    assert identity["audit"]["reference_prior_used"] is False
    assert identity["untrusted_binding"] is False
    assert 0.0 < identity["binding_score"] <= 1.0
    assert "untrusted_measurement" in identity
    assert "measurement_loss_fraction" in identity
    # per-view binding recorded for every input view
    assert set(identity["per_view_binding"]) == {"v0", "v1", "v2", "v3"}
    assert identity["per_view_binding"]["v3"]["accepted"] is False


def test_identity_binding_no_views_is_untrusted():
    views, _masks, _depths, _images = _synthetic_views(2)
    masks = {v["name"]: np.zeros((512, 512), dtype=bool) for v in views}
    depths = {v["name"]: np.zeros((512, 512), dtype=np.float32) for v in views}
    res = bind_cross_view_identities(masks, depths, {"views": views},
                                     instance_id="empty")
    assert res["trusted"] is False
    assert res["identity"]["untrusted_binding"] is True
    assert res["identity"]["untrusted_reason"]


def test_scene_identity_record_audit_counts():
    views, masks, depths, images = _synthetic_views(3)
    res = bind_cross_view_identities(masks, depths, {"views": views},
                                     images=images, instance_id="a")
    record = scene_identity_record({"a": res["identity"]})
    assert record["stage"] == "phase17_identity_binding"
    assert record["binding_audit"]["n_instances"] == 1
    assert record["binding_audit"]["reference_prior_used"] is False


def test_phase17_env_switches_default_off(monkeypatch):
    for name in ("P2S_IDENTITY_BINDING", "P2S_LOCAL_POSE_REFINE",
                 "P2S_RECORRESPONDENCE", "P2S_BLENDER_NATIVE"):
        monkeypatch.delenv(name, raising=False)
    assert identity_binding_enabled() is False
    assert local_pose_refine_enabled() is False
    assert recorrespondence_enabled() is False
    monkeypatch.setenv("P2S_IDENTITY_BINDING", "1")
    assert identity_binding_enabled() is True


def test_recorrespondence_anti_trust_drop_check():
    from p2s.scene.recorrespondence import _anti_trust_drop_check

    before = ["a", "b"]
    rows_ok = [
        {"object_id": "a", "decision": "rebound",
         "assigned_candidate": "c0"},
        {"object_id": "b", "decision": "kept", "assigned_candidate": None},
    ]
    ok = _anti_trust_drop_check(before, before, rows_ok)
    assert ok["passed"] is True
    # delete detected
    bad = _anti_trust_drop_check(before, ["a"], rows_ok)
    assert bad["passed"] is False
    assert "instance_set_changed_delete_or_copy" in bad["violations"]
    # merge (same candidate assigned twice) detected
    rows_merge = [
        {"object_id": "a", "decision": "rebound",
         "assigned_candidate": "c0"},
        {"object_id": "b", "decision": "rebound",
         "assigned_candidate": "c0"},
    ]
    merge = _anti_trust_drop_check(before, before, rows_merge)
    assert merge["passed"] is False
    assert "candidate_merged_across_instances" in merge["violations"]
    # untrusted without explicit reason detected
    rows_untrusted = [
        {"object_id": "a", "decision": "untrusted",
         "assigned_candidate": None},
        {"object_id": "b", "decision": "kept", "assigned_candidate": None},
    ]
    untrusted = _anti_trust_drop_check(before, before, rows_untrusted)
    assert untrusted["passed"] is False


def test_local_pose_bounds_constants():
    from p2s.scene import global_pose_local as gpl

    assert gpl.POSE_TRANS_BOUND_M == 0.2
    assert gpl.POSE_ROT_BOUND_DEG == 20.0
    assert gpl.MAX_ROUNDS == 3
    init = [1.0, 2.0, 3.0]
    clipped = gpl._clamp_offsets([1.5, 1.9, 3.05], init, 0.2)
    assert clipped == [1.2, 1.9, 3.05]


def test_blender_native_selection_scan_gt_free():
    from p2s.physics_export.blender_native import (
        scan_selection_payload_gt_free)

    rows = [{"scene_id": "s", "object_id": "o", "observed_pixels": 10}]
    assert scan_selection_payload_gt_free(rows)["verified"] is True
    bad = [{"scene_id": "s", "note": "runs from gt_objects.json"}]
    assert scan_selection_payload_gt_free(bad)["verified"] is False
