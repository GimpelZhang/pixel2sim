"""Phase 12 P1: prior calibration purity / confidence-weighted clipping / scale refit."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest


def _priors():
    from p2s.measurement.fixture_priors import load_fixture_priors

    return load_fixture_priors()


def _box(center, size):
    c = np.asarray(center, dtype=float)
    s = np.asarray(size, dtype=float)
    return {"center": c.tolist(), "size": s.tolist(),
            "min": (c - s / 2).tolist(), "max": (c + s / 2).tolist()}


def test_calibrate_priors_uses_unsupervised_cross_object_quantiles_only():
    from p2s.measurement.prior_calibration import calibrate_priors

    priors = _priors()
    obs = [{"category": "cabinet", "size": [3.0, 0.6, 1.1]}
           for _ in range(5)]
    out = calibrate_priors(priors, obs, q_hi=90.0)
    rep = out["report"]
    assert rep["gt_used"] is False
    assert "unsupervised_measurement_quantiles" in rep["purity_sources"]
    cat = out["priors"]["categories"]["cabinet"]
    # public upper 1.20 widened to observed q90 3.0 (capped 4.0)
    assert cat["extent_m"][1] == pytest.approx(3.0)
    assert cat["calibration_source"] == (
        "unsupervised_cross_object_measurement_quantiles")
    # public-spec floor kept
    assert cat["extent_m"][0] == pytest.approx(0.10)
    # unchanged category keeps its public-spec interval
    assert out["priors"]["categories"]["toaster"]["extent_m"] == (
        priors["categories"]["toaster"]["extent_m"])


def test_calibrate_priors_requires_min_observations_and_never_narrows():
    from p2s.measurement.prior_calibration import calibrate_priors

    priors = _priors()
    obs = [{"category": "cabinet", "size": [0.3, 0.3, 0.3]} for _ in range(2)]
    out = calibrate_priors(priors, obs, min_observations=3)
    assert out["priors"]["categories"]["cabinet"].get("extent_m") == (
        priors["categories"]["cabinet"]["extent_m"])
    obs = [{"category": "cabinet", "size": [0.3, 0.3, 0.3]} for _ in range(5)]
    out = calibrate_priors(priors, obs, min_observations=3)
    cat = out["priors"]["categories"]["cabinet"]
    assert cat["extent_m"][1] >= priors["categories"]["cabinet"]["extent_m"][1]


def test_confidence_weighted_clipping_skips_low_confidence():
    from p2s.measurement.prior_calibration import constrain_box_confident

    priors = _priors()
    big = _box([1.0, 2.0, 0.5], [0.6, 0.6, 3.0])
    low = constrain_box_confident("cabinet", big, {"n_views": 1}, priors=priors)
    assert low["skipped_low_confidence"] is True
    assert low["clipped"] is False
    assert low["center"] == pytest.approx(big["center"])
    high = constrain_box_confident("cabinet", big, {"n_views": 4}, priors=priors)
    assert high["skipped_low_confidence"] is False
    assert high["clipped"] is True
    assert high["bbox"]["size"][2] <= 1.2 + 1e-9


def test_scale_refit_consensus_on_synthetic_evidence(tmp_path, monkeypatch):
    from p2s.measurement import scale_refit as sr

    # two views with consistent boxes around the same size
    items = [
        {"view": "orbit00", "weight": 1.0,
         "box": {"center": [0.0, 0.0, 0.5], "size": [0.6, 0.5, 1.0]}},
        {"view": "orbit01", "weight": 1.0,
         "box": {"center": [0.02, 0.0, 0.5], "size": [0.62, 0.5, 1.0]}},
    ]
    cluster = {"views": [0, 1]}
    cons = sr.view_scale_consensus(items, cluster)
    assert cons["n_views"] == 2
    assert cons["size_consistent"] is True
    assert cons["size"] == pytest.approx([0.61, 0.5, 1.0], abs=0.02)
    # inconsistent sizes flagged
    items[1]["box"]["size"] = [1.5, 0.5, 1.0]
    cons2 = sr.view_scale_consensus(items, cluster)
    assert cons2["size_consistent"] is False


def test_refit_object_scale_reads_runtime_evidence(tmp_path):
    from p2s.measurement.scale_refit import refit_object_scale

    obj = tmp_path / "obj"
    (obj / "evidence" / "mask").mkdir(parents=True)
    (obj / "evidence" / "depth").mkdir(parents=True)
    # pinhole camera at origin looking +z (world = camera for this synthetic)
    K = np.array([[50.0, 0, 10], [0, 50.0, 10], [0, 0, 1.0]])
    T = np.eye(4)
    cams = {"views": [{"name": "orbit00", "K": K.tolist(),
                       "T_world_to_cam": T.tolist()},
                      {"name": "orbit01", "K": K.tolist(),
                       "T_world_to_cam": T.tolist()}]}
    (obj / "cameras.json").write_text(json.dumps(cams), encoding="utf-8")
    mask = np.zeros((20, 20), dtype=bool)
    mask[5:15, 5:15] = True
    depth = np.full((20, 20), 2.0)
    for view in ("orbit00", "orbit01"):
        np.save(obj / "evidence" / "mask" / f"{view}.npy", mask)
        np.save(obj / "evidence" / "depth" / f"{view}.npy", depth)
    (obj / "facts.json").write_text(json.dumps({
        "category": "cabinet", "bbox": _box([0.0, 0.0, 2.0], [0.4, 0.4, 0.4])}),
        encoding="utf-8")
    out = refit_object_scale(obj)
    assert out is not None
    assert out["n_cluster_views"] == 2
    assert out["consensus_center"] is not None
    assert len(out["consensus_size"]) == 3
