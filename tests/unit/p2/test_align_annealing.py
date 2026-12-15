"""Phase 4 P2: annealed per-view depth scale + offset alignment (paper A.5)."""

from __future__ import annotations

import numpy as np

from p2s.perception.align import (apply_depth_alignment,
                                  fit_scale_offset)


def test_recovers_known_scale_and_offset_within_one_percent():
    rng = np.random.default_rng(0)
    raw = rng.uniform(0.5, 3.0, 800)
    true_scale, true_offset = 1.7, 0.08
    target = true_scale * raw + true_offset
    fit = fit_scale_offset(raw, target, truncation_start=0.3,
                           truncation_end=0.02, iterations=6)
    assert fit is not None
    assert abs(fit["scale"] - true_scale) / true_scale <= 0.01
    assert abs(fit["offset"] - true_offset) <= 0.01
    assert fit["inliers"] >= 700


def test_truncation_rejects_gross_outliers():
    rng = np.random.default_rng(1)
    raw = rng.uniform(0.5, 2.5, 600)
    target = 1.3 * raw + 0.02
    target[:120] += 2.0  # 20% gross outliers
    fit = fit_scale_offset(raw, target, truncation_start=0.3,
                           truncation_end=0.02, iterations=6)
    assert fit is not None
    assert abs(fit["scale"] - 1.3) / 1.3 <= 0.01
    assert abs(fit["offset"] - 0.02) <= 0.02


def test_truncation_anneals_tightly():
    raw = np.linspace(0.5, 2.0, 400)
    target = raw * 1.1
    target[:80] += 0.12  # outliers inside the loose 0.3 m band
    fit = fit_scale_offset(raw, target, truncation_start=0.3,
                           truncation_end=0.02, iterations=8,
                           min_samples=50)
    assert fit is not None
    assert fit["median_abs_residual_m"] <= 0.02


def test_apply_depth_alignment_applies_scale_and_offset():
    depth = np.array([[0.0, 1.0], [2.0, np.nan]], dtype=np.float32)
    out = apply_depth_alignment({"v": depth},
                                {"scales": {"v": 2.0}, "offsets": {"v": 0.5}})
    assert out["v"][0, 1] == np.float32(2.5)
    assert out["v"][1, 0] == np.float32(4.5)
    assert out["v"][0, 0] == 0.0
    assert np.isnan(out["v"][1, 1])
