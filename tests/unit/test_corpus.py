"""Corpus analysis and priors tests (T2), on a synthetic sample."""

from __future__ import annotations

import json
from pathlib import Path

import trimesh

from p2s.eval_benchmark import corpus


def make_sample(tmp_path: Path) -> tuple[Path, dict]:
    dataset = tmp_path / "dataset"
    oid = "demo-00001"
    adir = dataset / "objects" / oid
    (adir / "parts").mkdir(parents=True)
    (adir / "collisions").mkdir()
    mesh = trimesh.creation.box(extents=(0.2, 0.2, 0.2))
    mesh.export(adir / "parts" / "link0.glb")
    mesh.export(adir / "collisions" / "link0_00.obj")

    (adir / "articulation.json").write_text(json.dumps({
        "object_id": oid,
        "links": [{"name": "link0", "mesh": "parts/link0.glb"}],
        "joints": [{"name": "j0", "joint_type": "revolute", "q0": 0.2},
                   {"name": "j1", "joint_type": "prismatic", "q0": 0.0}],
        "coordinates": {"up_axis": "+z", "front_axis": "-y",
                        "handedness": "right", "units": "m"},
    }), encoding="utf-8")
    (adir / "physics.json").write_text(json.dumps({
        "links": {"link0": {"colliders": [{"path": "collisions/link0_00.obj",
                                           "type": "convex_hull"}]}},
        "joints": {"j0": {"type": "revolute", "damping": 0.1, "friction": 0.01,
                          "behavior": {"mode": "friction_hold"}}},
        "assumptions": {"decomposition": {"maxConvexHulls": 20,
                                          "maxNumVerticesPerCH": 64,
                                          "resolution": 100000}},
        "collision_exclusions": [["link0", "link1"]],
    }), encoding="utf-8")
    (adir / "object.urdf").write_text(
        """<?xml version="1.0"?>
<robot name="demo">
  <link name="link0">
    <inertial><origin xyz="0 0 0"/><mass value="1.0"/>
      <inertia ixx=".01" ixy="0" ixz="0" iyy=".01" iyz="0" izz=".01"/></inertial>
  </link>
  <joint name="j0" type="revolute"><parent link="link0"/><child link="link1"/>
    <limit lower="0" upper="1"/><mimic joint="j0" multiplier="1" offset="0"/></joint>
</robot>""", encoding="utf-8")
    (adir / "static.py").write_text(
        "import bpy\n"
        "PROVENANCE_TIERS = {'observed': 2, 'design_prior': 1}\n"
        "W = 0.4\n"
        "box(1, 2, 3)\ncylinder(2, 1)\n", encoding="utf-8")

    entry = {"object_id": oid, "domain": "Furniture", "category_name": "Demo",
             "material_categories": ["wood"], "joint_count": 2}
    return dataset, entry


def test_analyze_sample_fields(tmp_path: Path) -> None:
    dataset, entry = make_sample(tmp_path)
    sample = corpus.analyze_sample(entry, dataset)

    assert sample["joint_types"] == {"prismatic": 1, "revolute": 1}
    assert sample["q0_nonzero_joints"] == 1
    assert sample["mimic_joints"] == 1
    assert sample["link_count_urdf"] == 1
    assert sample["part_triangle_counts"] and sample["part_triangle_counts"][0] == 12
    assert sample["missing_part_meshes"] == 0
    assert sample["behavior_modes"] == {"friction_hold": 1}
    assert sample["damping_by_type"]["revolute"] == [0.1]
    assert sample["friction_by_type"]["revolute"] == [0.01]
    assert sample["decomposition"]["maxConvexHulls"] == 20
    assert sample["static_py"]["present"] is True
    assert sample["static_py"]["call_counts"]["box"] == 1
    assert sample["static_py"]["provenance_tiers"] == {"observed": 2, "design_prior": 1}
    density = sample["link_densities"][0]
    assert density["mass"] == 1.0
    assert density["collision_volume"] > 0
    assert density["density"] == round(1.0 / density["collision_volume"], 3)


def test_analyze_corpus_and_outputs(tmp_path: Path) -> None:
    dataset, entry = make_sample(tmp_path)
    stats = corpus.analyze_corpus([entry], dataset)
    assert stats["samples"] == 1
    assert stats["joint_type_counts"] == {"prismatic": 1, "revolute": 1}
    assert stats["assets_with_nonzero_q0"] == 1
    assert stats["assets_with_mimic"] == 1
    assert stats["behavior_mode_counts"] == {"friction_hold": 1}
    assert stats["decomposition_budget"]["maxConvexHulls"]["median"] == 20.0

    out = tmp_path / "corpus_stats.json"
    md = tmp_path / "analysis.md"
    priors_path = tmp_path / "physics_priors.yaml"
    priors = corpus.write_outputs(stats, out, md_path=md, priors_path=priors_path)
    assert out.exists() and md.exists() and priors_path.exists()

    import yaml
    loaded = yaml.safe_load(priors_path.read_text(encoding="utf-8"))
    assert loaded["schema_version"] == 1
    assert loaded["samples"] == 1
    assert loaded["decomposition"]["max_convex_hull"] == 20
    assert loaded["decomposition"]["max_ch_vertex"] == 64
    assert set(loaded["behavior_mode_to_mjcf"]) >= {"friction_hold", "glide",
                                                    "return", "center_return"}
    for group in ("material_density_kg_m3", "material_sliding_friction",
                  "joint_damping", "joint_frictionloss"):
        for name, data in loaded[group].items():
            assert "value" in data and "source" in data, (group, name)
            assert data["source"] in ("measured_from_dataset", "assumed")
    assert md.read_text(encoding="utf-8").count("|") > 10
