"""Phase 5 P6: material segmentation helpers."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from p2s.appearance.segmentation import (apply_material_table,
                                          assign_geoms_to_regions, kmeans,
                                          segment_pixels, srgb_to_lab)


def _two_material_image() -> np.ndarray:
    image = np.zeros((40, 60, 3), dtype=np.uint8)
    image[:, :30] = (220, 30, 30)     # red material
    image[:, 30:] = (30, 30, 220)     # blue material
    rng = np.random.default_rng(0)
    noise = rng.integers(-6, 7, size=image.shape, dtype=np.int16)
    noisy = np.clip(image.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    return noisy


def test_kmeans_separates_two_clusters_deterministically():
    points = np.array([[0.0, 0.0], [0.1, 0.1], [10.0, 10.0], [10.1, 9.9]])
    centroids_a, labels_a = kmeans(points, 2, seed=7)
    centroids_b, labels_b = kmeans(points, 2, seed=7)
    assert np.allclose(centroids_a, centroids_b)
    assert np.array_equal(labels_a, labels_b)
    assert labels_a[0] == labels_a[1] != labels_a[2] == labels_a[3]


def test_segment_pixels_synthetic_two_material_image():
    image = _two_material_image()
    result = segment_pixels(image, k=2, seed=0)
    labels = result["labels"]
    assert set(np.unique(labels)) == {0, 1}
    left = labels[:, :30]
    right = labels[:, 30:]
    assert (left == left[0, 0]).all()
    assert (right == right[0, 0]).all()
    assert left[0, 0] != right[0, 0]
    assert result["counts"][0] > 500 and result["counts"][1] > 500


def test_srgb_to_lab_separates_red_and_blue():
    lab = srgb_to_lab(np.array([[255, 0, 0], [0, 0, 255], [255, 255, 255]]))
    # Red has positive a*, blue has negative b*; white is near L*=100.
    assert lab[0, 1] > 50
    assert lab[1, 2] < -40
    assert lab[2, 0] > 90


def test_assign_geoms_to_regions_by_observed_median():
    image = _two_material_image()
    segmentation = segment_pixels(image, k=2, seed=0)
    centers = segmentation["centers"]
    geom_pixels = {
        1: {"view": image[:, :30].reshape(-1, 3)},
        2: {"view": image[:, 30:].reshape(-1, 3)},
        3: {"view": image[:1, :1].reshape(-1, 3)},
    }
    assigned = assign_geoms_to_regions(geom_pixels, centers, min_pixels=30)
    assert assigned["assignments"]["1"]["region"] != assigned["assignments"]["2"]["region"]
    assert "3" not in assigned["assignments"]
    assert sorted(assigned["regions"]) == [0, 1]


def test_apply_material_table_creates_materials_and_assigns_geoms(tmp_path: Path):
    xml = tmp_path / "scene.xml"
    xml.write_text(
        '<mujoco><asset></asset><worldbody>'
        '<body name="a__b"><geom name="g0" type="box" size="1 1 1"/></body>'
        '<body name="c__d"><geom name="g1" type="box" size="1 1 1"/></body>'
        '</worldbody></mujoco>', encoding="utf-8")
    table = {"0": 2, "1": 0}
    result = apply_material_table(xml, table,
                                  region_scales={"0": [2.0, 1.0, 1.0],
                                                 "2": [0.5, 0.5, 0.5]})
    assert set(result["materials"]) == {"p5_mat_0", "p5_mat_2"}
    root = ET.parse(xml).getroot()
    materials = {m.get("name"): m.get("rgba")
                 for m in root.iter("material")}
    assert "p5_mat_0" in materials and "p5_mat_2" in materials
    geoms = list(root.iter("geom"))
    assert geoms[0].get("material") == "p5_mat_2"
    assert geoms[1].get("material") == "p5_mat_0"
    rgba = [float(v) for v in materials["p5_mat_0"].split()]
    assert abs(rgba[0] - 1.0) < 1e-6  # 0.5 * 2.0
