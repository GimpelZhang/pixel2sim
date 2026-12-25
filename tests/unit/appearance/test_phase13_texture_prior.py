"""Phase 13 P2: texture prior library, high-frequency v2 textures, four-check audit."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from p2s.appearance.texture_prior import (
    HOLDOUT_THRESHOLD_MAX, fit_category, image_features, param_hash)
from p2s.dsl.textures_v2 import _param_hash, apply_textures_v2, v2_texture_spec

ROOT = Path(__file__).resolve().parents[3]

SIMPLE_SCENE = """<mujoco model="t">
  <compiler angle="radian" autolimits="true"/>
  <asset>
    <material name="p9mat_o1__v_body" rgba="0.6 0.4 0.2 1" specular="0.1" shininess="0.1" reflectance="0"/>
  </asset>
  <worldbody>
    <body name="o1__body" pos="1 1 0">
      <geom name="o1__v_body" type="box" size="0.3 0.25 0.5" pos="0 0 0.5" group="2" contype="0" conaffinity="0" material="p9mat_o1__v_body"/>
    </body>
  </worldbody>
</mujoco>
"""


def _write_run(tmp_path: Path):
    run = tmp_path / "run"
    (run / "scene").mkdir(parents=True)
    (run / "scene" / "scene.xml").write_text(SIMPLE_SCENE, encoding="utf-8")
    (run / "scene" / "plan.json").write_text(json.dumps({
        "objects": [{"object_id": "o1", "category": "cabinet"}]}), encoding="utf-8")
    (run / "appearance_params.json").write_text(json.dumps({
        "version": "p11_appearance_params_v1",
        "materials": {"o1__v_body": {"rgba": [0.6, 0.4, 0.2, 1.0]}},
        "procedural_textures": [], "observation_pixels_baked": False}),
        encoding="utf-8")
    return run


def _tiny_library():
    fit = {"mean_rgb": [0.5, 0.4, 0.3], "contrast": 0.15,
           "hf_ratio": 0.35, "seed": 1234}
    return {
        "schema_version": "phase13_texture_prior_v1",
        "library_sha256": "a" * 64,
        "categories": {
            "wood": {"n_samples": 24, "fit_params": fit,
                     "param_hash": param_hash(fit),
                     "holdout": {"residual_median": 0.05,
                                 "threshold_max": HOLDOUT_THRESHOLD_MAX,
                                 "passed": True}},
            "stone": {"n_samples": 24, "fit_params": fit,
                      "param_hash": param_hash(fit),
                      "holdout": {"residual_median": 0.05,
                                  "threshold_max": HOLDOUT_THRESHOLD_MAX,
                                  "passed": True}},
            "fabric": {"n_samples": 24, "fit_params": fit,
                       "param_hash": param_hash(fit),
                       "holdout": {"residual_median": 0.05,
                                   "threshold_max": HOLDOUT_THRESHOLD_MAX,
                                   "passed": True}},
        },
    }


def _write_images(tmp_path: Path, n: int = 8):
    from PIL import Image

    samples = []
    for idx in range(n):
        arr = np.full((32, 32, 3), [120 + idx, 80, 40], dtype=np.uint8)
        path = tmp_path / f"img_{idx:02d}.png"
        Image.fromarray(arr).save(path)
        samples.append({"asset_id": f"a{idx:02d}", "file": f"img_{idx:02d}.png",
                        "sha256": "0" * 64, "source_url": "local",
                        "license": "CC0"})
    return samples


def test_fit_category_holdout_validation_schema(tmp_path):
    samples = _write_images(tmp_path, n=10)
    out = fit_category(samples, tmp_path)
    assert out["n_samples"] == 10
    assert out["n_holdout"] >= 1
    assert out["param_hash"] == param_hash(out["fit_params"])
    assert out["holdout"]["threshold_max"] == HOLDOUT_THRESHOLD_MAX
    assert "passed" in out["holdout"]


def test_prior_library_file_schema_and_threshold():
    lib_path = Path("/mnt/E/pixel2sim/runs_p13/p2/texture_prior_library.json")
    if not lib_path.exists():
        pytest.skip("prior library not fitted yet")
    lib = json.loads(lib_path.read_text())
    assert lib["schema_version"] == "phase13_texture_prior_v1"
    assert lib["categories_count"] >= 3
    for cat in ("wood", "stone", "fabric"):
        entry = lib["categories"][cat]
        assert entry["n_samples"] >= 20
        assert entry["param_hash"] == param_hash(entry["fit_params"])
        assert entry["holdout"]["threshold_max"] == HOLDOUT_THRESHOLD_MAX
        assert entry["holdout"]["residual_median"] is not None
    assert lib["discipline"]["public_images_into_fitter_only"] is True
    assert lib["discipline"]["forbid_target_observation_images"] is True


def test_v2_spec_deterministic_and_hashed():
    lib = _tiny_library()
    fit = lib["categories"]["wood"]
    a = v2_texture_spec("cabinet__v_body", [0.6, 0.4, 0.2], "kitchen cabinet",
                        fit, highfreq=True)
    b = v2_texture_spec("cabinet__v_body", [0.6, 0.4, 0.2], "kitchen cabinet",
                        fit, highfreq=True)
    assert a == b
    assert a["builtin"] == "checker"
    assert a["image_file"] is False
    assert a["params"]["gridsize"][0] in (4, 8, 16)
    assert _param_hash(a["params"]) != ""


def test_apply_textures_v2_passes_four_check_audit(tmp_path):
    from tools.phase9.clean_render_audit import audit_run

    run = _write_run(tmp_path)
    rep = apply_textures_v2(run / "scene" / "scene.xml",
                            run / "appearance_params.json",
                            prior_library=_tiny_library(), highfreq=True)
    assert rep["n_textures"] == 1
    audit = audit_run(run)
    assert audit["passed"] is True
    src = audit["texture_source_assertions"]
    assert src["four_check_passed"] is True
    assert src["generation_input_whitelist"] is True
    assert src["param_hash_provenance"] is True
    params = json.loads((run / "appearance_params.json").read_text())
    rec = params["procedural_textures"][0]
    assert rec["param_hash"] == _param_hash(rec["params"])
    assert rec["prior_id"].startswith("wood:")
    assert rec["target_observation_used"] is False
    prov = params["texture_prior_provenance"]
    assert prov["delivery_arm_usage_proof"]["all_records_have_prior_id"] is True


def test_apply_textures_v2_prior_color_and_highfreq_only(tmp_path):
    run = _write_run(tmp_path / "prior")
    rep = apply_textures_v2(run / "scene" / "scene.xml",
                            run / "appearance_params.json",
                            prior_library=_tiny_library(),
                            highfreq=False, use_prior_color=True)
    rec = rep["textures"][0]
    assert rec["prior_id"].startswith("wood:")
    assert rep["prior_ids_used"]
    params = json.loads((run / "appearance_params.json").read_text())
    assert params["texture_prior_provenance"]["use_prior_color"] is True
    run2 = _write_run(tmp_path / "hf")
    rep2 = apply_textures_v2(run2 / "scene" / "scene.xml",
                             run2 / "appearance_params.json",
                             prior_library=None, highfreq=True)
    rec2 = rep2["textures"][0]
    assert rec2["prior_id"] == "procedural_builtin"
    audit2 = __import__("tools.phase9.clean_render_audit",
                        fromlist=["audit_run"]).audit_run(run2)
    assert audit2["passed"] is True


def test_image_features_shape(tmp_path):
    samples = _write_images(tmp_path, n=2)
    feats = image_features(tmp_path / samples[0]["file"])
    assert set(feats) == {"mean_rgb", "contrast", "spectral_slope",
                          "hf_ratio", "anisotropy"}
    assert len(feats["mean_rgb"]) == 3
    assert feats["contrast"] >= 0.0
