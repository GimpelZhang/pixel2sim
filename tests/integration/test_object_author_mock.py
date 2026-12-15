"""Mock closed-loop tests for the Object Author (P5).

A scripted client replays tool calls without any model or GPU; the fake backend
stands in for Blender/fit/validation.  The test asserts the loop's receipts,
budget breaker, finish-reserve behaviour and timeout handling.
"""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from p2s.agents.budget import TimeBudget
from p2s.agents.llm_client import ToolUse, TurnResult
from p2s.agents.object_author import ObjectAuthor
from p2s.mcp_server.registry import Budget

PROGRAM = '''
from p2s.dsl import Program

p = Program("demo_box")
W = p.param("W", 0.10)
H = p.param("H", 0.08)
p.link("body").box(size=(W, W, H), center=(0, 0, H / 2))
p.build()
'''


def _png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (48, 48), (140, 90, 40)).save(buf, format="PNG")
    return buf.getvalue()


class FakeBackend:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def measure(self, object_dir, evidence_dir, *, prompt=None, how="final",
                segment=False, source_kind="observed"):
        self.calls.append("measure")
        return {"object_id": "demo_box", "bbox": {"min": [0, 0, 0],
                                                  "max": [0.1, 0.1, 0.08]},
                "source": {"kind": source_kind}}

    def build(self, object_dir):
        self.calls.append("build")
        return {"asset_id": "demo_box", "n_links": 1, "n_solids": 1,
                "links": ["body"], "bbox_built": {"min": [0, 0, 0]},
                "bbox_measured": {"min": [0, 0, 0]}, "program_messages": []}

    def fit(self, object_dir, evidence_dir, *, max_seconds=30.0, seed=0):
        self.calls.append("fit")
        return {"parameters": {"W": 0.1}, "pose": {"rpy": [0, 0, 0],
                                                   "xyz": [0, 0, 0]},
                "framed_iou": 0.93, "mean_iou": 0.91, "admitted": True,
                "rejection_reasons": [], "unidentifiable": [], "duration_s": 1.0}

    def look(self, object_dir, evidence_dir, views=None):
        self.calls.append("look")
        return {"views": ["front"], "iou": {"front": 0.93},
                "images": [{"name": "front", "data": _png()}],
                "look_dir": str(object_dir / "look")}

    def validate(self, object_dir):
        self.calls.append("validate")
        return {"passed": True, "finding_counts": {}, "findings": [],
                "duration_s": 0.5}


class ScriptedClient:
    def __init__(self, turns: list[list[tuple[str, dict]]]) -> None:
        self.turns = list(turns)
        self.calls = 0
        self.generation_id: str | None = None

    def run_turn(self, messages, *, tools=None, system=None, max_tokens=4096,
                 temperature=None):
        assert tools and all("input_schema" in tool for tool in tools)
        blocks = self.turns[self.calls] if self.calls < len(self.turns) else []
        self.calls += 1
        # P7: the mocked model echoes the generation credential in finish.
        adjusted = []
        for name, args in blocks:
            if name == "finish":
                args = {**args, "generation_id": self.generation_id}
            adjusted.append((name, args))
        blocks = adjusted
        uses = [ToolUse(id=f"call-{self.calls}-{i}", name=name, input=args)
                for i, (name, args) in enumerate(blocks)]
        content = [{"type": "tool_use", "id": use.id, "name": use.name,
                    "input": use.input} for use in uses]
        return TurnResult(text="", tool_uses=uses, content=content,
                          raw={"content": content}, usage={}, stop_reason="tool_use")


def _author(tmp_path, turns, *, budget=None, time_budget=None):
    object_id = "demo_box"
    object_dir = tmp_path / "run" / "objects" / object_id
    (object_dir / "evidence").mkdir(parents=True)
    (object_dir / "observations").mkdir(parents=True)
    (object_dir / "observations" / "front.png").write_bytes(_png())
    client = ScriptedClient(turns)
    author = ObjectAuthor(
        tmp_path / "run", object_id, client=client, backend=FakeBackend(),
        budget=budget or Budget(max_calls=12, finish_reserve_calls=2),
        time_budget=time_budget or TimeBudget(wall_seconds=600),
    )
    client.generation_id = author.generation_id
    return author, object_dir


def test_full_loop_finishes_and_records_receipts(tmp_path):
    turns = [
        [("measure", {"prompt": "a box", "how": "final"})],
        [("write_program", {"source": PROGRAM}), ("inspect_program", {})],
        [("build", {})],
        [("fit", {"max_seconds": 1})],
        [("look", {})],
        [("validate_physics", {})],
        [("finish", {"summary": "box built; W uncertain"})],
    ]
    author, object_dir = _author(tmp_path, turns)
    summary = author.run()
    assert summary["finished"] is True
    assert summary["failure"] is None
    assert (object_dir / "report.json").exists()
    assert (object_dir / "author_summary.json").exists()
    lines = (tmp_path / "run" / "traces" / "tool_receipts.jsonl").read_text().splitlines()
    assert len(lines) == 8
    assert summary["budget"]["calls_used"] == 8


def test_budget_exhaustion_stops_the_loop(tmp_path):
    turns = [[("write_program", {"source": PROGRAM})],
             [("inspect_program", {})],
             [("build", {})]]  # must never be requested
    author, _ = _author(tmp_path, turns,
                        budget=Budget(max_calls=2, finish_reserve_calls=0))
    summary = author.run()
    assert summary["finished"] is False
    assert summary["failure"] == "budget_exhausted"
    receipts = (tmp_path / "run" / "traces" / "tool_receipts.jsonl").read_text().splitlines()
    assert len(receipts) == 2


def test_finish_reserve_restricts_exploration_but_allows_finish(tmp_path):
    turns = [
        [("write_program", {"source": PROGRAM})],
        [("inspect_program", {})],
        [("build", {})],                  # restricted: in finish reserve
        [("finish", {"summary": "done"})],
    ]
    author, _ = _author(tmp_path, turns,
                        budget=Budget(max_calls=4, finish_reserve_calls=2))
    summary = author.run()
    assert summary["finished"] is True
    lines = (tmp_path / "run" / "traces" / "tool_receipts.jsonl").read_text().splitlines()
    import json

    receipts = [json.loads(line) for line in lines]
    assert receipts[2]["error"]["kind"] == "finish_phase_restricted"
    assert receipts[3]["verb"] == "finish" and receipts[3]["error"] is None


def test_wall_clock_exhaustion_stops_before_any_turn(tmp_path):
    author, _ = _author(tmp_path, [],
                        time_budget=TimeBudget(wall_seconds=0.0))
    summary = author.run()
    assert summary["finished"] is False
    assert summary["failure"] == "wall_clock_exhausted"
    assert not (tmp_path / "run" / "traces" / "tool_receipts.jsonl").exists() or \
        (tmp_path / "run" / "traces" / "tool_receipts.jsonl").read_text() == ""


def test_text_only_turns_are_nudged_then_stop(tmp_path):
    author, _ = _author(tmp_path, [[], [], []])
    summary = author.run()
    assert summary["finished"] is False
    assert summary["failure"] == "no_tool_calls"
