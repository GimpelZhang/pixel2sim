"""Phase 4 P9: hybrid asset classification and XML scaling."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET

from p2s.scene.hybrid import (assign_asset_sources, classify_entry,
                              manifest_categories, scale_object_xml)

CATEGORIES = {
    "fur_sliding_door_cabinet": ["cab_00001"],
    "fur_drawer_storage_unit": ["drawer_00001"],
    "kit_microwave_oven": ["microwave_00001"],
    "kit_dishwasher": ["dishwasher_00001"],
}


def test_manifest_categories_reads_manifest(tmp_path):
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text("\n".join([
        json.dumps({"object_id": "b", "category": "cat_a"}),
        json.dumps({"object_id": "a", "category": "cat_a"}),
        json.dumps({"object_id": "missing", "category": "cat_a"}),
    ]) + "\n", encoding="utf-8")
    for object_id in ("a", "b"):
        base = tmp_path / "objects" / object_id
        (base / "parts").mkdir(parents=True)
        (base / "collisions").mkdir(parents=True)
        (base / "object.glb").write_bytes(b"glb")
        (base / "parts" / "x.glb").write_bytes(b"part")
        (base / "collisions" / "x.obj").write_bytes(b"obj")
    assert manifest_categories(tmp_path) == {"cat_a": ["a", "b"]}


def test_classify_background_and_key_entities():
    rules = {
        "category_keywords": {
            "cabinet": ["fur_sliding_door_cabinet"],
            "drawer": ["fur_drawer_storage_unit"],
            "microwave": ["kit_microwave_oven"],
        },
        "always_rebuild_keywords": ["counter", "sink", "faucet", "free"],
        "always_rebuild_ids": ["counter_box", "counter_cylinder"],
    }
    assert classify_entry({"object_id": "side_cabinet", "category": "cabinet"},
                          CATEGORIES, rules)["asset_source"] == "dataset"
    assert classify_entry({"object_id": "drawers", "category": "drawer"},
                          CATEGORIES, rules)["asset_source"] == "dataset"
    assert classify_entry({"object_id": "sink_base", "category": "cabinet sink"},
                          CATEGORIES, rules)["asset_source"] == "rebuild"
    # Critical keywords apply to the category: a cabinet door next to a sink
    # is still a background cabinet.
    assert classify_entry({"object_id": "left_sink_door",
                           "category": "cabinet door"},
                          CATEGORIES, rules)["asset_source"] == "dataset"
    assert classify_entry({"object_id": "countertop", "category": "countertop"},
                          CATEGORIES, rules)["asset_source"] == "rebuild"
    assert classify_entry({"object_id": "counter_box", "category": "box",
                           "free": True}, CATEGORIES, rules)["asset_source"] == "rebuild"
    assert classify_entry({"object_id": "mystery", "category": "gadget"},
                          CATEGORIES, rules)["asset_source"] == "rebuild"
    # Keyword whose mapped dataset category is absent -> rebuild, not dropped.
    assert classify_entry({"object_id": "toaster", "category": "toaster"},
                          CATEGORIES, rules)["asset_source"] == "rebuild"


def test_assign_asset_sources_counts_denominator():
    plan = {"objects": [
        {"object_id": "cab", "category": "cabinet"},
        {"object_id": "countertop", "category": "countertop"},
        {"object_id": "counter_box", "category": "box", "free": True},
    ]}
    result = assign_asset_sources(plan, CATEGORIES, config_path=None)
    # config_path=None reads the repo quality.yaml, which maps cabinet.
    assert result["asset_source_summary"]["total"] == 3
    assert result["asset_source_summary"]["dataset"] == 1
    assert result["asset_source_summary"]["rebuild"] == 2
    assert [entry["asset_source"] for entry in result["objects"]] == [
        "dataset", "rebuild", "rebuild"]


def test_scale_object_xml_scales_geometry(tmp_path):
    source = tmp_path / "in.xml"
    out = tmp_path / "out.xml"
    source.write_text(
        '<mujoco><compiler meshdir="meshes"/>'
        '<asset><mesh name="m" file="a.obj"/></asset>'
        '<worldbody><body name="b" pos="1 2 3">'
        '<geom type="box" size="0.1 0.2 0.3"/>'
        '<geom type="cylinder" size="0.1 0.4"/>'
        '<joint type="slide" range="0 0.2"/>'
        '</body></worldbody></mujoco>', encoding="utf-8")
    scale_object_xml(source, out, 2.0)
    root = ET.parse(out).getroot()
    assert root.find("./asset/mesh").get("scale") == "2 2 2"
    body = root.find("./worldbody/body")
    assert [float(v) for v in body.get("pos").split()] == [2.0, 4.0, 6.0]
    geoms = body.findall("geom")
    assert [float(v) for v in geoms[0].get("size").split()] == [0.2, 0.4, 0.6]
    assert [float(v) for v in geoms[1].get("size").split()] == [0.2, 0.8]
    joint = body.find("joint")
    assert [float(v) for v in joint.get("range").split()] == [0.0, 0.4]
