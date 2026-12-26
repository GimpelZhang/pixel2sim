"""Phase 11 P4: planning stability governance + deterministic cache."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from p2s.agents.plan_stability import (
    cached_plan, canonical_category, dedup_plan_objects, plan_input_digest,
    plan_jaccard, prompt_similarity)


def test_dedup_merges_duplicate_category_same_region():
    objects = [
        {"object_id": "a", "category": "Snack Box", "region": "tr",
         "segmentation_prompt": "red cracker box on the table"},
        {"object_id": "b", "category": "snack box", "region": "tr",
         "segmentation_prompt": "red cracker box on the table"},
        {"object_id": "c", "category": "bottle", "region": "br",
         "segmentation_prompt": "yellow mustard bottle"},
    ]
    kept, merged = dedup_plan_objects(objects)
    assert [e["object_id"] for e in kept] == ["a", "c"]
    assert len(merged) == 1
    assert merged[0]["dropped_object_id"] == "b"
    assert merged[0]["merged_into"] == "a"


def test_dedup_keeps_distinct_same_region_objects_with_disjoint_prompts():
    objects = [
        {"object_id": "a", "category": "mug", "region": "tr",
         "segmentation_prompt": "a red ceramic mug"},
        {"object_id": "b", "category": "mug", "region": "tr",
         "segmentation_prompt": "a blue stainless tumbler"},
    ]
    kept, merged = dedup_plan_objects(objects)
    assert [e["object_id"] for e in kept] == ["a", "b"]
    assert merged == []


def test_prompt_similarity_and_jaccard():
    a = {"segmentation_prompt": "the upright yellow mustard squeeze bottle"}
    b = {"segmentation_prompt": "upright yellow squeeze bottle on table"}
    assert prompt_similarity(a, b) >= 0.5
    p1 = {"objects": [{"object_id": "x", "category": "can"},
                      {"object_id": "y", "category": "box"}]}
    p2 = {"objects": [{"object_id": "x", "category": "can"},
                      {"object_id": "z", "category": "box"}]}
    jac = plan_jaccard(p1, p2)
    assert jac["ids_jaccard"] == 1 / 3
    assert jac["categories_jaccard"] == 1.0
    assert canonical_category("  Snack  Box ") == "snack box"


def test_cached_plan_replays_same_plan(tmp_path):
    scene_input = tmp_path / "scene"
    (scene_input / "rgb").mkdir(parents=True)
    Image.fromarray(np.full((8, 8, 3), 120, dtype=np.uint8)).save(
        scene_input / "rgb" / "orbit00.png")
    prompt = "plan the scene"
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    digest = plan_input_digest(scene_input, prompt, model=None)
    assert digest == plan_input_digest(scene_input, prompt, model=None)
    plan = {"objects": [{"object_id": "a", "category": "box"},
                        {"object_id": "b", "category": "can"}]}
    (cache_dir / f"plan_{digest[:16]}.json").write_text(json.dumps(
        {"plan": plan}), encoding="utf-8")
    first = cached_plan(scene_input, prompt, cache_dir=cache_dir, client=object())
    second = cached_plan(scene_input, prompt, cache_dir=cache_dir, client=object())
    assert first["cache_hit"] is True and second["cache_hit"] is True
    assert plan_jaccard(first["plan"], second["plan"])["ids_jaccard"] == 1.0
