"""Phase 19 P1 prompt regen planning-call tests (mock client, no API)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np


def _write_views(root: Path, n: int = 16) -> None:
    from PIL import Image

    (root / "rgb").mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(np.zeros((8, 8, 3), dtype=np.uint8))
    views = []
    for i in range(n):
        name = f"orbit{i:02d}"
        img.save(root / "rgb" / f"{name}.png")
        views.append(name)
    (root / "scene_meta.json").write_text(
        json.dumps({"view_ids": views}), encoding="utf-8")


class _FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def complete(self, prompt, images=None, max_tokens=1024, temperature=0.0):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item, model="fake-model",
                               raw={}, usage={"input_tokens": 1,
                                              "output_tokens": 1})


def _plan():
    return {
        "scene_id": "s",
        "objects": [
            {"object_id": "sink", "category": "sink",
             "description": "sink", "segmentation_prompt": "a sink",
             "free": False},
            {"object_id": "cab", "category": "kitchen cabinets",
             "description": "cabinets", "segmentation_prompt": "cabinets",
             "free": False},
            {"object_id": "p3_free_box", "category": "box",
             "description": "small box", "segmentation_prompt": "a small box",
             "free": True},
        ],
    }


def test_plan_regen_valid_and_fallback(tmp_path):
    from p2s.perception.prompt_regen import generate_plan_regen

    _write_views(tmp_path)
    good = json.dumps({"scene_id": "s", "objects": [
        {"object_id": "sink", "regen_prompt": "the kitchen sink",
         "instance_of": None},
        {"object_id": "cab", "regen_prompt": "the sink cabinet run",
         "instance_of": "sink"},
        {"object_id": "p3_free_box", "regen_prompt": "a small green box",
         "instance_of": None},
    ]})
    out = tmp_path / "plan_regen.json"
    doc = generate_plan_regen("s", tmp_path, _plan(), out_path=out,
                              client=_FakeClient([good]))
    assert doc["ok"] is True and doc["calls"] == 1
    assert doc["n_regen_valid"] == 3
    assert all(v["source"] == "regen" for v in doc["objects"].values())
    assert out.exists()


def test_plan_regen_retry_then_success(tmp_path):
    from p2s.perception.prompt_regen import generate_plan_regen

    _write_views(tmp_path)
    good = json.dumps({"scene_id": "s", "objects": [
        {"object_id": "sink", "regen_prompt": "the kitchen sink",
         "instance_of": None},
        {"object_id": "cab", "regen_prompt": "the sink cabinet run",
         "instance_of": "sink"},
        {"object_id": "p3_free_box", "regen_prompt": "a small green box",
         "instance_of": None},
    ]})
    client = _FakeClient([RuntimeError("boom"), "not json", good])
    doc = generate_plan_regen("s", tmp_path, _plan(), client=client)
    assert doc["ok"] is True and doc["calls"] == 3
    assert len(doc["attempts"]) == 3


def test_plan_regen_exhausted_fallback_original(tmp_path):
    from p2s.perception.prompt_regen import generate_plan_regen

    _write_views(tmp_path)
    client = _FakeClient([RuntimeError("x"), RuntimeError("y"),
                          RuntimeError("z")])
    doc = generate_plan_regen("s", tmp_path, _plan(), client=client)
    assert doc["ok"] is False and doc["calls"] == 3
    assert doc["n_regen_valid"] == 0
    assert all(v["source"] == "fallback_original"
               and v["fallback_reason"] == "plan_call_failed_use_original"
               for v in doc["objects"].values())


def test_plan_regen_validation_fallback_reasons(tmp_path):
    from p2s.perception.prompt_regen import generate_plan_regen

    _write_views(tmp_path)
    bad = json.dumps({"scene_id": "s", "objects": [
        {"object_id": "sink", "regen_prompt": "dark basin without faucet",
         "instance_of": None},
        {"object_id": "cab", "regen_prompt": "the sink cabinet run",
         "instance_of": "missing_object"},
        {"object_id": "p3_free_box", "regen_prompt": "a small green box",
         "instance_of": None},
    ]})
    # validation failure triggers ONE automatic retry; second call returns
    # the same invalid payload -> prompt_invalid fallback for bad entries
    client = _FakeClient([bad, bad])
    doc = generate_plan_regen("s", tmp_path, _plan(), client=client)
    assert doc["calls"] == 2
    assert doc["validation_retry"]["used"] is True
    assert doc["objects"]["sink"]["source"] == "fallback_original"
    assert doc["objects"]["sink"]["fallback_reason"] == "prompt_invalid"
    assert "missing_head_noun" in doc["objects"]["sink"][
        "validation"]["reasons"]
    assert doc["objects"]["sink"]["validation"]["reasons"]
    assert doc["objects"]["cab"]["source"] == "fallback_original"
    assert doc["objects"]["cab"]["fallback_reason"] == "prompt_invalid"
    assert "instance_of_missing_object" in doc["objects"]["cab"][
        "validation"]["reasons"]
    assert doc["objects"]["p3_free_box"]["source"] == "regen"


def test_plan_regen_validation_retry_success(tmp_path):
    from p2s.perception.prompt_regen import generate_plan_regen

    _write_views(tmp_path)
    bad = json.dumps({"scene_id": "s", "objects": [
        {"object_id": "sink", "regen_prompt": "light-counter sink cabinet",
         "instance_of": None},
        {"object_id": "cab", "regen_prompt": "the sink cabinet run",
         "instance_of": "sink"},
        {"object_id": "p3_free_box", "regen_prompt": "a small green box",
         "instance_of": None},
    ]})
    good = json.dumps({"scene_id": "s", "objects": [
        {"object_id": "sink", "regen_prompt": "the kitchen sink",
         "instance_of": None},
        {"object_id": "cab", "regen_prompt": "the sink cabinet run",
         "instance_of": "sink"},
        {"object_id": "p3_free_box", "regen_prompt": "a small green box",
         "instance_of": None},
    ]})
    client = _FakeClient([bad, good])
    doc = generate_plan_regen("s", tmp_path, _plan(), client=client)
    assert doc["ok"] is True and doc["calls"] == 2
    assert doc["n_regen_valid"] == 3
    assert doc["validation_retry"]["used"] is True
