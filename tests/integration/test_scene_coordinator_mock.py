"""Mock closed-loop tests for the Scene Coordinator (P5/P6)."""

from __future__ import annotations

import json
from io import BytesIO

from PIL import Image

from p2s.agents.budget import TimeBudget
from p2s.agents.llm_client import LLMResult
from p2s.agents.scene_coordinator import SceneCoordinator
from p2s.mcp_server.registry import Budget

PLAN = {
    "objects": [
        {"object_id": "alpha", "category": "box", "segmentation_prompt": "a box",
         "region": None, "dependencies": [], "measure_mode": "perceived"},
        {"object_id": "beta", "category": "lid", "segmentation_prompt": "a lid",
         "region": None, "dependencies": ["alpha"], "measure_mode": "perceived"},
    ]
}


def _png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 64), (100, 80, 60)).save(buf, format="PNG")
    return buf.getvalue()


class ScriptedCoordinator:
    def calls(self):
        return 0

    def complete(self, prompt, *, images=(), system=None, max_tokens=1024,
                 temperature=None):
        return LLMResult(text=json.dumps(PLAN), model="gpt-6-luna", raw={}, usage={})


class FakeAuthor:
    instances: list["FakeAuthor"] = []

    def __init__(self, run_dir, object_id):
        self.run_dir = run_dir
        self.object_id = object_id
        self.extra_instruction = None
        FakeAuthor.instances.append(self)

    def run(self):
        return {"object_id": self.object_id, "finished": True, "failure": None,
                "budget": {"calls_used": 3},
                "instruction_seen": self.extra_instruction}


class PassBackend:
    def integrate(self, run_dir, poses=None):
        return {"scene_xml": str(run_dir / "scene" / "scene.xml"), "n_objects": 2}

    def export_scene(self, run_dir, poses=None):
        return {"scene_xml": str(run_dir / "scene" / "scene.xml"),
                "passed": True, "scan": {"ppen_percent": 0.0, "details": []}}


class RepairBackend(PassBackend):
    def __init__(self):
        self.calls = 0

    def export_scene(self, run_dir, poses=None):
        self.calls += 1
        if self.calls == 1:
            return {"scene_xml": str(run_dir / "scene" / "scene.xml"),
                    "passed": False,
                    "scan": {"ppen_percent": 10.0,
                             "details": [{"body_a": "alpha__body",
                                          "body_b": "beta__body",
                                          "distance_m": -0.01}]}}
        return super().export_scene(run_dir, poses)


def _setup(tmp_path):
    scene_input = tmp_path / "scene_input"
    (scene_input / "rgb").mkdir(parents=True)
    (scene_input / "rgb" / "front.png").write_bytes(_png())
    (scene_input / "cameras.json").write_text(json.dumps({
        "resolution": [64, 64],
        "views": [{"name": "front", "K": [[50, 0, 32], [0, 50, 32], [0, 0, 1]],
                   "T_world_to_cam": [[1, 0, 0, 0], [0, 0, -1, 1],
                                      [0, 1, 0, 1], [0, 0, 0, 1]],
                   "image_size": [64, 64]}],
    }), encoding="utf-8")
    return scene_input


def _coordinator(tmp_path, backend, author_factory):
    return SceneCoordinator(
        tmp_path / "run", _setup(tmp_path), client=ScriptedCoordinator(),
        author_factory=author_factory, backend=backend,
        budget=Budget(max_calls=12, finish_reserve_calls=2),
        time_budget=TimeBudget(wall_seconds=600),
    )


def test_coordinator_plans_delegates_and_exports(tmp_path):
    FakeAuthor.instances.clear()
    coordinator = _coordinator(
        tmp_path, PassBackend(),
        lambda run_dir, object_id: FakeAuthor(run_dir, object_id))
    summary = coordinator.run()
    assert summary["rounds"] == 1
    assert [a["object_id"] for a in summary["authors"]] == ["alpha", "beta"]
    assert summary["scene_report"]["passed"] is True
    run = tmp_path / "run"
    assert (run / "scene" / "plan.json").exists()
    assert (run / "objects" / "alpha" / "observations" / "front.png").exists()
    assert (run / "objects" / "alpha" / "object.json").exists()
    assert (run / "summary.json").exists()
    lines = (run / "traces" / "tool_receipts.jsonl").read_text().splitlines()
    receipts = [json.loads(line) for line in lines]
    assert [r["verb"] for r in receipts] == ["integrate", "export_scene", "finish"]
    assert all(r["role"] == "coordinator" for r in receipts)


def test_coordinator_repairs_implicated_objects(tmp_path):
    FakeAuthor.instances.clear()
    backend = RepairBackend()
    seen: list[FakeAuthor] = []

    def factory(run_dir, object_id):
        author = FakeAuthor(run_dir, object_id)
        seen.append(author)
        return author

    coordinator = _coordinator(tmp_path, backend, factory)
    summary = coordinator.run()
    assert summary["rounds"] == 2
    # Two initial authors plus two re-runs for the implicated alpha/beta.
    assert len(seen) == 4
    repairs = [a for a in seen
               if a.extra_instruction and "penetration" in a.extra_instruction]
    assert len(repairs) == 2
    assert all("penetration" in (a.extra_instruction or "") for a in repairs)
    assert summary["scene_report"]["passed"] is True


def test_coordinator_plan_rejects_invalid_json(tmp_path):
    class BadClient:
        def complete(self, prompt, *, images=(), system=None, max_tokens=1024,
                     temperature=None):
            return LLMResult(text="no json here", model="x", raw={}, usage={})

    coordinator = SceneCoordinator(
        tmp_path / "run", _setup(tmp_path), client=BadClient(),
        author_factory=lambda d, o: FakeAuthor(d, o), backend=PassBackend(),
        budget=Budget(max_calls=8, finish_reserve_calls=2),
        time_budget=TimeBudget(wall_seconds=600),
    )
    try:
        coordinator.run()
    except ValueError as exc:
        assert "JSON" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")
