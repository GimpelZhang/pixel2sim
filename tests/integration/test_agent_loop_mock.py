"""Scripted-agent integration test for the Phase 3 tool surface (P1).

No real model, GPU or Blender is involved: a fake backend stands in for the
deterministic pipeline.  The script exercises the full receipt/budget path,
including a deliberate schema violation, an over-budget call and an unknown
verb, and then replays every receipt from disk.
"""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from p2s.mcp_server.registry import Budget, ToolContext, build_registry
from p2s.mcp_server.receipts import Receipt

PROGRAM = '''
from p2s.dsl import Program

p = Program("demo_box")
W = p.param("W", 0.10)
H = p.param("H", 0.08)
p.link("body").box(size=(W, W, H), center=(0, 0, H / 2))
p.build()
'''


class FakeBackend:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def build(self, object_dir):
        self.calls.append("build")
        return {"asset_id": "demo_box", "n_links": 1, "n_solids": 1,
                "links": ["body"], "bbox_built": {"min": [0, 0, 0]},
                "bbox_measured": {"min": [0, 0, 0], "max": [0.1, 0.1, 0.08]},
                "program_messages": [], "out_dir": str(object_dir)}

    def fit(self, object_dir, evidence_dir, *, max_seconds=30.0, seed=0):
        self.calls.append("fit")
        return {"parameters": {"W": 0.101}, "pose": {"rpy": [0, 0, 0],
                                                     "xyz": [0, 0, 0]},
                "framed_iou": 0.93, "mean_iou": 0.91,
                "iou_per_view": {"front": 0.93}, "admitted": True,
                "rejection_reasons": [], "unidentifiable": [], "duration_s": 1.0,
                "timings": {}}

    def look(self, object_dir, evidence_dir, views=None):
        self.calls.append("look")
        return {"views": ["front"], "iou": {"front": 0.93},
                "images": [{"name": "front", "data": _png_bytes()}],
                "look_dir": str(object_dir / "look")}

    def validate(self, object_dir):
        self.calls.append("validate")
        return {"passed": True, "finding_counts": {}, "findings": [],
                "duration_s": 0.5, "report": str(object_dir / "report.json")}

    def fit_pose(self, object_dir, evidence_dir, *, max_seconds=30.0, seed=0):
        self.calls.append("fit_pose")
        return {"pose": {"rpy": [0, 0, 0], "xyz": [0, 0, 0]},
                "source": "fit.json", "framed_iou": 0.93}

    def measure(self, object_dir, evidence_dir, *, prompt, how="final",
                segment=False, source_kind="observed"):
        self.calls.append("measure")
        return {"object_id": "demo_box", "bbox": {"min": [0, 0, 0],
                                                  "max": [0.1, 0.1, 0.08]},
                "source": {"kind": source_kind}}

    def scene_planes(self, scene_dir):
        self.calls.append("scene_planes")
        return {"planes": []}

    def integrate(self, run_dir, poses=None):
        self.calls.append("integrate")
        return {"scene_xml": str(run_dir / "scene" / "scene.xml"),
                "n_objects": 1, "objects": []}

    def export_scene(self, run_dir, poses=None):
        self.calls.append("export_scene")
        return {"scene_xml": str(run_dir / "scene" / "scene.xml"),
                "passed": True, "scan": {"ppen_percent": 0.0}}


def _png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (48, 48), (140, 90, 40)).save(buf, format="PNG")
    return buf.getvalue()


def _prepare(tmp_path) -> tuple[ToolContext, object]:
    run_dir = tmp_path / "run"
    obj_dir = run_dir / "objects" / "demo_box"
    (obj_dir / "observations").mkdir(parents=True)
    (obj_dir / "evidence").mkdir(parents=True)
    Image.new("RGB", (64, 48), (120, 80, 40)).save(obj_dir / "observations" / "front.png")
    backend = FakeBackend()
    ctx = ToolContext(run_dir=run_dir, role="object_author", object_id="demo_box",
                      budget=Budget(max_calls=10, finish_reserve_calls=0),
                      backend=backend)
    return ctx, backend


def test_mock_agent_loop_records_and_replays_every_call(tmp_path):
    ctx, backend = _prepare(tmp_path)
    registry = build_registry()

    script = [
        ("read_observation", {"view": "front"}),
        ("write_program", {"source": PROGRAM}),
        ("inspect_program", {}),
        ("build", {}),
        ("fit", {"max_seconds": 1}),
        ("look", {}),
        ("validate_physics", {}),
        ("measure", {"prompt": "a box", "how": "final"}),
        ("write_program", {"source": "def broken(\n"}),          # deliberate violation
        ("write_program", {"source": PROGRAM, "extra": 1}),       # schema violation
        ("read_facts", {}),                                       # over budget
        ("not_a_verb", {}),                                       # unknown verb
    ]
    payloads = []
    for verb, args in script:
        payload, _receipt = registry.call(ctx, verb, args)
        payloads.append(payload)

    # Budget: 10 calls are allowed, then calls 11 and 12 are refused.
    assert payloads[0]["ok"] and payloads[0]["data"]["view"] == "front"
    assert len(payloads[0]["_images"]) == 1
    assert payloads[1]["ok"] and payloads[1]["data"]["written"]
    assert payloads[2]["data"]["inspect"]["params"][0]["name"] == "W"
    assert all(p["ok"] for p in payloads[:8])
    assert payloads[8]["error"]["kind"] == "ast_violation"
    assert payloads[9]["error"]["kind"] == "schema_violation"
    assert payloads[10]["error"]["kind"] == "budget_exhausted"
    assert payloads[11]["error"]["kind"] == "unknown_verb"
    assert backend.calls == ["build", "fit", "look", "validate", "measure"]

    # Every attempted call has one receipt, unique ordinals, monotone budget.
    lines = ctx.trace_path.read_text().splitlines()
    receipts = [Receipt.from_json(line) for line in lines]
    assert len(receipts) == len(script)
    assert [r.ordinal for r in receipts] == list(range(len(script)))
    assert all(r.role == "object_author" for r in receipts)
    assert all(a.budget_left >= b.budget_left for a, b in zip(receipts, receipts[1:]))
    assert receipts[10].budget_left == 0
    expected_errors = [None] * 8 + ["ast_violation", "schema_violation",
                                    "budget_exhausted", "unknown_verb"]
    assert [r.verb for r in receipts] == [verb for verb, _args in script]
    assert [(r.error or {}).get("kind") for r in receipts] == expected_errors


def test_finish_writes_report(tmp_path):
    ctx, _backend = _prepare(tmp_path)
    registry = build_registry()
    payload, receipt = registry.call(ctx, "finish", {"summary": "box built"})
    assert payload["ok"] and payload["data"]["finished"]
    report = ctx.run_dir / "objects" / "demo_box" / "report.json"
    assert report.exists()
    assert receipt.verb == "finish"
    assert ctx.finished is True


def test_scene_verbs_run_through_the_coordinator(tmp_path):
    coordinator = ToolContext(run_dir=tmp_path / "scene_run", role="coordinator",
                              budget=Budget(max_calls=64, finish_reserve_calls=8),
                              backend=FakeBackend())
    registry = build_registry()
    for verb in ("integrate", "export_scene"):
        payload, _ = registry.call(coordinator, verb, {})
        assert payload["ok"] is True, payload
        assert payload["data"]["scene"]


def test_role_surfaces_are_enforced(tmp_path):
    author, _ = _prepare(tmp_path)
    coordinator = ToolContext(run_dir=tmp_path / "coord_run", role="coordinator",
                              budget=Budget(max_calls=64, finish_reserve_calls=8),
                              backend=FakeBackend())
    registry = build_registry()

    payload, receipt = registry.call(author, "integrate", {})
    assert payload["error"]["kind"] == "unknown_verb"
    assert payload["error"]["detail"]["reason"] == "not_in_role_surface"
    assert receipt.role == "object_author"

    payload, receipt = registry.call(coordinator, "write_program", {"source": PROGRAM})
    assert payload["error"]["kind"] == "unknown_verb"
    assert "write_program" not in payload["error"]["detail"]["known"]
    assert receipt.role == "coordinator"

    # The coordinator's build/look status cards are available (read-only use).
    assert registry.call(coordinator, "inspect_program", {"object": "demo_box"})[0]["error"]["kind"] == "not_found"
