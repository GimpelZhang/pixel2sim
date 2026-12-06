"""Physics priors schema tests (T2 completion criterion)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from p2s.physics_export import priors


def test_repo_priors_load_and_validate() -> None:
    data = priors.load_priors()
    assert data["schema_version"] == 1
    assert data["samples"] >= 0
    for group in ("material_density_kg_m3", "material_sliding_friction",
                  "joint_damping", "joint_frictionloss"):
        assert data[group]
        for entry in data[group].values():
            assert "value" in entry and "source" in entry
            assert entry["source"] in ("measured_from_dataset", "assumed")
    for key in ("threshold", "max_convex_hull", "max_ch_vertex",
                "volume_ratio_min", "volume_ratio_max"):
        assert key in data["decomposition"]
    assert "hold" in data["behavior_mode_to_mjcf"]


def test_bad_priors_rejected() -> None:
    with pytest.raises(priors.PriorsError):
        priors.validate_priors({"schema_version": 1})
    with pytest.raises(priors.PriorsError):
        priors.validate_priors({"schema_version": 99})


def test_density_and_joint_props() -> None:
    data = priors.load_priors()
    value, source = priors.density_for(data, "wood")
    assert value > 0 and source in ("measured_from_dataset", "assumed")
    fallback, source = priors.density_for(data, "unknown-material")
    assert fallback > 0 and source == "assumed"
    props = priors.joint_props(data, "revolute", "friction_hold")
    assert props["frictionloss"] >= 0 and props["damping"] >= 0
    assert props["springref_mode"] == "none"
    ret = priors.joint_props(data, "revolute", "return")
    assert ret["springref_mode"] == "q0"
