"""Phase 12 P2: oriented bounding box (rotating calipers) fit."""

from __future__ import annotations

import math

import numpy as np
import pytest


def _rotated_box_points(size=(2.0, 1.0, 0.8), yaw_deg=30.0, n=4000,
                        center=(1.0, -0.5, 0.4)):
    rng = np.random.default_rng(7)
    local = rng.uniform(-0.5, 0.5, size=(n, 3)) * np.asarray(size, dtype=float)
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    R = np.asarray([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    return local @ R.T + np.asarray(center, dtype=float)


def test_fit_obb_recovers_rotated_box_center_size_yaw():
    from p2s.measurement.obb_fit import fit_obb

    pts = _rotated_box_points()
    obb = fit_obb(pts, constrain=False)
    assert obb is not None
    assert np.asarray(obb["center"]) == pytest.approx([1.0, -0.5, 0.4], abs=0.03)
    assert sorted(obb["size"]) == pytest.approx(sorted([2.0, 1.0, 0.8]), abs=0.12)
    # yaw is defined modulo 90 degrees for the axis-aligned rectangle
    yaw = float(obb["yaw_rad"])
    err = abs(((yaw - math.radians(30.0)) + math.pi / 4.0) % (math.pi / 2.0)
              - math.pi / 4.0)
    assert err < math.radians(3.0)
    # world AABB equivalent encloses the OBB with the same centre
    assert np.asarray(obb["aabb_center"]) == pytest.approx(obb["center"], abs=1e-6)
    assert all(a <= b + 1e-9 for a, b in zip(obb["min"], obb["max"]))


def test_fit_obb_prior_clips_extent_and_keeps_bottom():
    from p2s.measurement.fixture_priors import load_fixture_priors
    from p2s.measurement.obb_fit import fit_obb

    pts = _rotated_box_points(size=(3.0, 0.6, 2.5), yaw_deg=0.0)
    obb = fit_obb(pts, category="cabinet", priors=load_fixture_priors(),
                  constrain=True)
    assert obb is not None
    assert obb["prior_matched"] is True
    assert obb["clipped"] is True
    # cabinet prior: extent <= 1.2, height <= 1.2 (public spec)
    assert max(obb["size"]) <= 1.2 + 1e-6
    assert obb["size"][2] <= 1.2 + 1e-6
    # bottom face is preserved under height clipping
    bottom = obb["center"][2] - obb["size"][2] / 2.0
    pts_bottom = float(np.percentile(pts[:, 2], 2.0))
    assert bottom == pytest.approx(pts_bottom, abs=0.05)


def test_fit_obb_docstring_matches_implementation():
    import inspect

    from p2s.measurement import obb_fit

    doc = obb_fit.fit_obb.__doc__ or ""
    src = inspect.getsource(obb_fit.fit_obb)
    assert "rotating calipers" in doc.lower()
    assert "prior" in doc.lower()
    assert "yaw_from_rotating_calipers" in src
    assert "constrain_box" in src
    module_doc = obb_fit.__doc__ or ""
    assert "oriented bounding box" in module_doc.lower()


def test_fit_obb_needs_points():
    from p2s.measurement.obb_fit import fit_obb

    assert fit_obb(np.zeros((3, 3))) is None
    assert fit_obb(np.full((20, 3), np.nan)) is None
