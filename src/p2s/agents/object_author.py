"""Object Author: the single-object closed loop (Phase 3 P5).

The agent talks to the model through native Anthropic tool use.  Every tool call
goes through the strict registry (receipts, budget, role surface); this module
only owns the conversation, the initial evidence message and the timeout/finish
policy.  ``ObjectAuthor`` can run with the real ``LLMClient`` or any object with a
compatible ``run_turn`` (tests use a scripted client).
"""

from __future__ import annotations

import json
import secrets
import time
from pathlib import Path
from typing import Any, Sequence

from p2s.agents.budget import TimeBudget, role_limits, time_budget_for
from p2s.agents.llm_client import (ImageInput, LLMClient, LLMError, TurnResult,
                                   parse_text_tool_calls)
from p2s.mcp_server.registry import Budget, ToolContext, build_registry
from p2s.mcp_server.tools_common import bounded_png

SYSTEM_PROMPT = """\
You are the Object Author in pixel2sim Phase 3. Given multi-view RGB images,
known cameras and measured facts, you write a parametric program, build it,
fit its constants and pose, look at the result, validate physics, and finish.

Coordinate and unit conventions
- Right-handed frame, +Z up, -Y is the front, units are metres.
- Link-local geometry: a child link's solids are expressed in the child's own
  frame; the joint origin places it relative to the parent.

Program API (the only allowed imports are p2s.dsl, math, and a function-local
torch for vectorized profiles; numpy is not allowed)
    from p2s.dsl import Program
    p = Program("<asset_id>")
    v = p.param("name", 0.10, bounds=(0.05, 0.2))   # fitted constant
    link = p.link("body", material="wood")
    link.box(size=(W, D, H), center=(0, 0, H/2))
    link.rounded_box(size=(W, D, H), radius=0.01, center=(...))
    link.cylinder(radius=R, height=H, center=(...))
    link.sphere(radius=R, center=(...))
    link.extrude(profile=[(x, y), ...], height=H, center=(...), holes=[...])
    link.revolve(profile=[(r, z), ...], center=(...))
    link.loft(profiles=[[(x, y), ...], ...], z_positions=[...], center=(...))
    link.tube(path=[(x, y, z), ...], radius=R, closed=False, center=(...))
    p.joint("name", parent="body", child="lid", type="revolute",
            axis=(1, 0, 0), origin=(0, 0.1, 0.2), limits=(-1.4, 0.0), q0=0.0)
    p.build()
Joint types are "revolute" or "prismatic"; limits are radians or metres.

Hollow objects (Phase 1 lesson)
- Build hollow bodies from wall boards (top/bottom/side/back panels), not as a
  shell minus a cavity.  A shell-minus-cavity collider fills the interior and
  creates false parent-child penetration.
- Set wall thickness from a structural prior (e.g. 18 mm); do not leave it for
  fitting to guess.

Unidentifiable constants (Phase 2 handoff)
- Constants that depth/silhouette cannot identify (inner radii, floor z, knob
  radii, rail sizes) must get structural prior values.  `fit` reports them as
  `unidentifiable`; treat them as fixed design choices, not fitted values.

- Workflow and budget
- **Budget efficiency (Phase 8, strict)**: work in **two replies only**:
  1. First reply: call `measure` and at most one `read_observation` together.
  2. Second reply (after the results): emit these tool calls **together in
     execution order in the same reply**: `write_program` with a complete
     parametric program (measured dimensions as `p.param` constants), `build`,
     `fit`, `validate_physics`, and `finish` (with generation_id and an honest
     summary). They execute sequentially, so `build` sees the written program,
     `fit` has the built program, `validate_physics` has `spec.json`, and
     `finish` ends the episode.
  Do NOT call `look`, do NOT enumerate views with `read_observation`, and do
  NOT rewrite the program unless `validate_physics` reports a failure.
  Target ≤8 tool calls per object; extra exploration burns the budget.
- Keep reasoning concise: prefer emitting the next tool call over long
  deliberation; a turn that spends its whole output budget on reasoning is
  wasted.
- Start from the images and facts; write the program once the structure is
  clear, then iterate: build -> fit -> look -> revise -> validate_physics.
- Use `look` to compare your render with the input views; each look returns
  per-view IoU.  Use `read_observation` for a closer crop when needed.
- `validate_physics` returns `ok=true` for the call itself; the gate result is
  `data.physics.passed`.  If that is false, read the findings and fix the
  program before finishing (add `contact_exempt` only for genuinely designed
  flush fits, or move the parts so they do not intersect).
- Finish with `finish(summary)`; state what is uncertain.  The host counts your
  tool calls and wall clock.  When the finish reserve is reached only
  finish/export verbs are accepted.  Do not exceed the budget.
- Never ask for credentials or files outside the tool surface; never emit
  non-JSON tool arguments.
"""


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _observation_images(object_dir: Path, limit: int = 4) -> list[ImageInput]:
    images: list[ImageInput] = []
    for sub in ("observations", "rgb", "images"):
        root = object_dir / sub
        if not root.is_dir():
            continue
        paths = sorted(root.glob("*.png")) + sorted(root.glob("*.jpg"))
        if len(paths) > limit:
            # Spread the views over the capture arc instead of taking the first
            # four sorted names (a 16-view scene would otherwise show one side).
            step = max(1, len(paths) // limit)
            paths = paths[::step][:limit]
        for path in paths:
            try:
                images.append(ImageInput.from_bytes(bounded_png(path.read_bytes(), 768)))
            except OSError:
                continue
            if len(images) >= limit:
                return images
    return images


def _observation_views(object_dir: Path) -> list[str]:
    for sub in ("observations", "rgb", "images"):
        root = object_dir / sub
        if root.is_dir():
            names = sorted(path.stem for path in root.glob("*.png"))
            if names:
                return names
    return []


def tool_result_block(tool_use_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """One Anthropic ``tool_result`` block, with images when the tool returned any."""
    images = payload.get("_images") or []
    text_payload = {k: v for k, v in payload.items() if k != "_images"}
    content: list[dict[str, Any]] = [{
        "type": "text",
        "text": json.dumps(text_payload, ensure_ascii=False, sort_keys=True, default=str),
    }]
    for image in images:
        import base64

        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image.media_type,
                "data": base64.b64encode(image.data).decode("ascii"),
            },
        })
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": content}


REPO_ROOT = Path(__file__).resolve().parents[3]
AUTHORING_GUIDE = REPO_ROOT / "docs" / "phase3" / "authoring_guide.md"


def _trim_images(messages: list[dict[str, Any]], keep_images: int = 6) -> None:
    """Replace all but the most recent images with a text placeholder.

    Image blocks accumulate across a 20-call loop and can make a request stall
    at the proxy; the host still archives the full images in the run directory.
    """
    seen = 0
    for message in reversed(messages):
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in reversed(content):
            items = None
            if block.get("type") == "image":
                items = content
            elif block.get("type") == "tool_result":
                items = block.get("content")
            if not isinstance(items, list):
                continue
            for index in range(len(items) - 1, -1, -1):
                item = items[index]
                if not isinstance(item, dict) or item.get("type") != "image":
                    continue
                seen += 1
                if seen > keep_images:
                    items[index] = {"type": "text",
                                    "text": "[earlier image omitted; see run directory]"}


class ObjectAuthor:
    def __init__(
        self,
        run_dir: str | Path,
        object_id: str,
        *,
        client: Any | None = None,
        backend: Any | None = None,
        registry: Any | None = None,
        budget: Budget | None = None,
        time_budget: TimeBudget | None = None,
        evidence_source: str = "perceived",
        config_path: str | Path | None = None,
        max_tokens: int = 4096,
        max_text_turns: int = 5,
        fewshot_neighbors: int = 3,
        extra_instruction: str | None = None,
    ) -> None:
        self.run_dir = Path(run_dir)
        self.object_id = object_id
        self.object_dir = self.run_dir / "objects" / object_id
        self.client = client or LLMClient(role="object_author", config_path=config_path)
        self.registry = registry or build_registry()
        self.backend = backend
        self.evidence_source = evidence_source
        self.config_path = config_path
        self.max_tokens = max_tokens
        self.max_text_turns = max_text_turns
        self.fewshot_neighbors = fewshot_neighbors
        self.extra_instruction = extra_instruction

        limits = role_limits("object_author", config_path)
        self.budget = budget or Budget(int(limits["max_calls"]),
                                       int(limits["finish_reserve_calls"]))
        self.time_budget = time_budget or time_budget_for("object_author", config_path)
        self.finished = False
        self.failure: str | None = None
        # P7: per-run generation credential the finish call must echo.
        self.generation_id = secrets.token_hex(8)
        # P4: real-model runs must see the authoring guide (hollow objects,
        # contact_exempt, unidentifiable constants).
        self.system_prompt = SYSTEM_PROMPT
        if AUTHORING_GUIDE.exists():
            self.system_prompt += ("\n\n# Program authoring guide\n"
                                   + AUTHORING_GUIDE.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    def _initial_content(self) -> list[dict[str, Any]]:
        self.object_dir.mkdir(parents=True, exist_ok=True)
        content: list[dict[str, Any]] = []
        images = _observation_images(self.object_dir, limit=2)
        for image in images:
            content.append(image.to_block())

        facts = _read_json(self.object_dir / "facts.json")
        object_meta = _read_json(self.object_dir / "object.json") or {}
        text = [
            f"Object id: {self.object_id}",
            f"Evidence source: {self.evidence_source}",
            f"Tool-call budget: {self.budget.max_calls} "
            f"(finish reserve {self.budget.finish_reserve_calls})",
            f"Wall clock: {self.time_budget.wall_seconds:.0f}s",
        ]
        if object_meta:
            text.append(f"Category: {object_meta.get('category_name')}")
        views = _observation_views(self.object_dir)
        if views:
            text.append("Available view names (use these exact names with "
                        f"read_observation/look): {', '.join(views)}")
        if facts:
            text.append("Measured facts (with provenance):\n" +
                        json.dumps(facts, ensure_ascii=False)[:4000])
        else:
            text.append("No facts.json yet; call `measure` (or `read_facts` after "
                        "the host has measured) before writing geometry.")
        fewshot = self._fewshot(object_meta)
        if fewshot:
            text.append("Retrieved neighbours and a DSL example:\n" +
                        json.dumps(fewshot, ensure_ascii=False)[:8000])
        if self.extra_instruction:
            text.append(self.extra_instruction)
        text.append(
            f"Generation credential: {self.generation_id}. The final `finish` "
            "call MUST pass generation_id with exactly this value; a finish "
            "without it is rejected.")
        text.append("Begin. Use tools; finish with `finish`.")
        content.append({"type": "text", "text": "\n\n".join(text)})
        return content

    def _fewshot(self, object_meta: dict[str, Any]) -> dict[str, Any] | None:
        category = object_meta.get("category_name")
        if not category:
            return None
        try:
            from p2s.retrieval.fewshot import assemble
            from p2s.retrieval.index import Index, query_text

            index = Index.load()
            neighbors = query_text(index, category, k=self.fewshot_neighbors)
            return assemble(neighbors)
        except Exception:
            return None

    # ------------------------------------------------------------------
    def _progress_content(self, ctx: Any) -> list[dict[str, Any]]:
        """A compact restart message; the files and receipts carry the state."""
        lines = [
            f"Resuming object {self.object_id} after context compaction.",
            f"Tool calls used: {self.budget.calls_used}/{self.budget.max_calls}; "
            f"time left: {self.time_budget.remaining_s:.0f}s.",
            f"Object directory: {self.object_dir}",
        ]
        program = self.object_dir / "program.py"
        if program.exists():
            lines.append(f"program.py exists ({program.stat().st_size} bytes); "
                         "read_program to inspect it.")
        facts = _read_json(self.object_dir / "facts.json")
        if facts:
            lines.append("facts.json exists; read_facts to inspect it.")
        fit = _read_json(self.object_dir / "fit.json")
        if fit:
            lines.append(f"Last fit: framed_iou={fit.get('framed_iou')} "
                         f"admitted={fit.get('admitted')}.")
        views = _observation_views(self.object_dir)
        if views:
            lines.append("Views: " + ", ".join(views))
        lines.append(f"Generation credential: {self.generation_id} "
                     "(pass it as generation_id in finish).")
        lines.append("Continue: build/fit/look/validate_physics as needed, then "
                     "finish with a summary.")
        return [{"type": "text", "text": "\n".join(lines)}]

    def run(self) -> dict[str, Any]:
        ctx = ToolContext(
            run_dir=self.run_dir, role="object_author", budget=self.budget,
            object_id=self.object_id, evidence_source=self.evidence_source,
            backend=self.backend, generation_id=self.generation_id,
            require_generation=True,
        )
        ctx.ensure_dirs()
        tools = self.registry.tool_definitions("object_author")
        messages: list[dict[str, Any]] = [{
            "role": "user", "content": self._initial_content(),
        }]
        text_turns = 0
        llm_failures = 0
        finish_nudged = False

        while True:
            if self.time_budget.expired:
                self.failure = "wall_clock_exhausted"
                break
            # Bound the request size: a very long conversation makes the proxy
            # stall.  The files and receipts carry the episode state, so restart
            # the message list with a compact progress note.
            if len(messages) >= 16:
                messages = [{"role": "user", "content": self._progress_content(ctx)}]
                print(f"[author {self.object_id}] compacted conversation at "
                      f"call {self.budget.calls_used}", flush=True)
            if self.budget.remaining <= 0 and not self.finished:
                self.failure = "budget_exhausted"
                break
            if self.time_budget.in_finish_phase and not finish_nudged:
                finish_nudged = True
                messages.append({"role": "user", "content": (
                    "The finish reserve has been reached. Stop exploring and call "
                    "`finish` with an honest summary.")})
            try:
                _trim_images(messages, keep_images=4)
                turn: TurnResult = self.client.run_turn(
                    messages, tools=tools, system=self.system_prompt,
                    max_tokens=self.max_tokens, temperature=0.0)
            except LLMError as exc:
                llm_failures += 1
                print(f"[author {self.object_id}] LLM error "
                      f"({llm_failures}/1): {exc.kind}: {exc.message}", flush=True)
                if llm_failures > 1:
                    self.failure = f"llm_error:{exc.kind}"
                    break
                time.sleep(5.0 * llm_failures)
                continue
            print(f"[author {self.object_id}] turn calls="
                  f"{self.budget.calls_used} remaining={self.budget.remaining} "
                  f"time_left={self.time_budget.remaining_s:.0f}s "
                  f"stop={turn.stop_reason} "
                  f"tool_uses={[u.name for u in turn.tool_uses]}", flush=True)
            # P0 trace extension: record the model context that issued the
            # calls of this turn (prompt + completion tokens, when reported).
            usage = turn.usage or {}
            prompt_tokens = int(usage.get("input_tokens") or 0)
            output_tokens = int(usage.get("output_tokens") or 0)
            if prompt_tokens or output_tokens:
                ctx.context_tokens = prompt_tokens + output_tokens
            if not turn.tool_uses:
                parsed = parse_text_tool_calls(turn.text)
                if parsed:
                    turn.tool_uses = parsed
                    # The assistant turn must contain matching tool_use blocks
                    # for the tool_result ids we are about to send back.
                    turn.content = [{
                        "type": "tool_use", "id": use.id, "name": use.name,
                        "input": use.input,
                    } for use in parsed]
                    print(f"[author {self.object_id}] parsed text tool calls "
                          f"{[u.name for u in parsed]}", flush=True)
            messages.append({"role": "assistant", "content": turn.content})
            if not turn.tool_uses:
                text_turns += 1
                print(f"[author {self.object_id}] text-only turn "
                      f"({text_turns}/{self.max_text_turns}): "
                      f"{turn.text[:240]!r}", flush=True)
                if text_turns >= self.max_text_turns:
                    self.failure = "no_tool_calls"
                    break
                messages.append({"role": "user", "content": (
                    ("Your reply was cut off by the output-token limit. "
                     "Be concise and emit one tool call now. " if turn.stop_reason == "max_tokens"
                     else "")
                    + "Your previous reply contained no tool call. Do not paste "
                    "code or explain in text. If you have a program, call "
                    "`write_program` with the complete source; otherwise call "
                    "the next needed tool (measure/read_observation/build/fit/"
                    "look/validate_physics). Finish with `finish`.")})
                continue
            text_turns = 0
            results: list[dict[str, Any]] = []
            for use in turn.tool_uses:
                payload, _receipt = self.registry.call(ctx, use.name, use.input)
                print(f"[author {self.object_id}] {use.name} "
                      f"ok={payload['ok']} budget_left={payload['budget_left']} "
                      f"{('error=' + str(payload['error'].get('kind'))) if payload['error'] else ''}",
                      flush=True)
                results.append(tool_result_block(use.id, payload))
                if use.name == "finish":
                    self.finished = True
            results.append({
                "type": "text",
                "text": ("Phase 8 budget discipline reminder: keep internal "
                         "reasoning very brief (a few sentences) and emit the "
                         "required tool calls now; do not write prose or "
                         "restate the program outside write_program."),
            })
            messages.append({"role": "user", "content": results})
            if self.finished:
                break

        summary = {
            "object_id": self.object_id,
            "role": "object_author",
            "finished": self.finished,
            "failure": self.failure,
            "budget": self.budget.to_dict(),
            "time": self.time_budget.to_dict(),
            "receipts": str(ctx.trace_path),
            "program": str(self.object_dir / "program.py"),
            "fit": str(self.object_dir / "fit.json"),
            "report": str(self.object_dir / "report.json"),
            "failure_report": str(self.object_dir / "author_failure_report.json"),
            "evidence_source": self.evidence_source,
        }
        if not self.finished:
            report = self.object_dir / "author_failure_report.json"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(json.dumps({
                "role": "object_author", "object_id": self.object_id,
                "finished": False, "failure": self.failure,
                "budget": self.budget.to_dict(), "time": self.time_budget.to_dict(),
            }, indent=2) + "\n", encoding="utf-8")
        path = self.run_dir / "objects" / self.object_id / "author_summary.json"
        path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return summary
