"""Phase 4 P6: appearance fitting primitives."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import numpy as np
import pytest

from p2s.appearance.fit import (add_area_lights, apply_material_scales,
                                brightness_error, color_error,
                                fit_light_intensity, material_scales,
                                median_color)


def _gray(value: float, shape=(8, 8)) -> np.ndarray:
    return np.full(shape + (3,), value, dtype=np.float64)


def test_brightness_and_color_error():
    observed = {"v": _gray(100.0)}
    rendered = {"v": _gray(80.0)}
    assert brightness_error(observed, rendered) == pytest.approx(0.2)
    assert color_error(observed, rendered) == pytest.approx(
        np.linalg.norm([20, 20, 20]) / 255.0)
    assert median_color(_gray(120.0)) == (120.0, 120.0, 120.0)


def test_light_intensity_converges_on_synthetic_renderer():
    observed = {"v": _gray(100.0)}

    def render(intensity):
        return {"v": _gray(50.0 * intensity)}

    result = fit_light_intensity(render, observed, iterations=12)
    assert result["intensity"] == pytest.approx(2.0, rel=0.15)
    assert result["error"] < 0.15


def test_material_scales_accepts_consistent_views():
    per_view = {
        "v1": {"wood": [1.2, 1.2, 1.2]},
        "v2": {"wood": [1.25, 1.2, 1.18]},
        "v3": {"wood": [1.18, 1.22, 1.2]},
    }
    result = material_scales(per_view)
    assert "wood" in result["accepted"]
    assert result["accepted"]["wood"]["scale"] == pytest.approx(
        [1.2, 1.2, 1.2], rel=0.05)


def test_material_scales_rejects_inconsistent_and_sparse_materials():
    per_view = {
        "v1": {"wood": [1.0, 1.0, 1.0], "metal": [1.0, 1.0, 1.0]},
        "v2": {"wood": [3.0, 1.0, 1.0], "metal": [1.0, 1.0, 1.0]},
        "v3": {"wood": [1.0, 1.0, 1.0]},
    }
    result = material_scales(per_view)
    assert "wood" not in result["accepted"]
    assert result["rejected"]["wood"]["reason"] == "inconsistent_views"
    assert result["rejected"]["metal"]["reason"] == "too_few_views"


def test_material_scale_is_clamped():
    per_view = {f"v{i}": {"wood": [100.0, 100.0, 100.0]} for i in range(3)}
    result = material_scales(per_view)
    assert result["accepted"]["wood"]["scale"] == pytest.approx([5.0, 5.0, 5.0])


def test_apply_material_scales_updates_rgba(tmp_path):
    path = tmp_path / "scene.xml"
    path.write_text(
        '<mujoco><asset><material name="wood" rgba="0.5 0.5 0.5 1"/>'
        '</asset><worldbody/></mujoco>', encoding="utf-8")
    apply_material_scales(path, {"wood": {"scale": [2.0, 1.0, 0.5]}})
    material = ET.parse(path).getroot().find("./asset/material")
    assert material.get("rgba").split()[:3] == ["1", "0.5", "0.25"]


def test_add_area_lights_places_lights_over_footprint(tmp_path):
    path = tmp_path / "scene.xml"
    path.write_text("<mujoco><worldbody/></mujoco>", encoding="utf-8")
    result = add_area_lights(path, [0.0, 0.0, 2.0, 1.0], height_m=2.5,
                             columns=2, rows=1)
    assert len(result["lights"]) == 2
    positions = [light["pos"] for light in result["lights"]]
    assert positions[0] == pytest.approx([0.5, 0.5, 2.5])
    assert positions[1] == pytest.approx([1.5, 0.5, 2.5])
