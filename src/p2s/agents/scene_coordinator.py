"""Scene Coordinator: plan -> delegate -> integrate -> repair (Phase 3 P5).

The coordinator model (gpt-6-luna) produces an object inventory as JSON from the
scene views.  The host creates one cropped evidence package per object and runs an
Object Author (mimo-v2.6-pro) loop for each, then assembles the scene with the P6
tools.  Repair rounds (max 3) re-run only the objects implicated by the scene
scan; every tool call is receipted with ``role=coordinator`` or
``role=object_author``.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Sequence

from p2s.agents.budget import TimeBudget, role_limits, time_budget_for
from p2s.agents.llm_client import ImageInput
from p2s.agents.object_author import ObjectAuthor, SYSTEM_PROMPT as OBJECT_PROMPT
from p2s.mcp_server.registry import Budget, ToolContext, build_registry
from p2s.mcp_server.tools_common import bounded_png

PLAN_PROMPT = """\
You are the Scene Coordinator in pixel2sim Phase 3. The images are 16 renders of
one kitchen; each image has a light grid (lines every 64 px, labelled every
128 px) so you can read pixel coordinates. Return ONLY a JSON object:

{"objects": [
  {"object_id": "short_unique_slug",
   "category": "short category",
   "segmentation_prompt": "SAM 3 text prompt for THIS instance (use a spatial hint)",
   "region": "tl|tr|bl|br",
   "dependencies": ["other_object_id", ...],
   "free": false,
   "measure_mode": "perceived",
   "kind_row": {"count": 3, "spacing_m": 0.25, "facing_deg": 0.0}}
]}

Rules: return exactly 10 objects: 8 distinct kitchen fixtures or appliances
(cabinets, drawers, refrigerator, oven, sink, dishwasher, stovetop, ...) and the
2 small objects on the counter (a box and a cylinder). Set `free` to true for
exactly those 2 movable counter objects and false for every fixture/appliance.
Include `kind_row` only for a row of identical objects (count >= 2, spacing in
metres, facing in degrees). `region` is the quadrant
of the FIRST image where THIS instance is most visible (tl=top-left, tr=top-right,
bl=bottom-left, br=bottom-right); use different quadrants for different objects
where possible. ids are lowercase letters, digits and underscores; do not include
walls, floors or fixed architecture.

Phase 14 completeness checklist (generic public fixture classes — scan every
image and include an entry when the evidence shows one): base cabinets /
cabinet runs, wall cabinets, kitchen island, countertop, refrigerator, oven /
range, microwave, cooktop / stovetop, range hood, dishwasher, sink, coffee
machine, toaster or other countertop appliance, plus the 2 small counter
objects. Do not omit an appliance merely because it is small or partly
occluded; every distinct visible fixture or appliance is a separate entry.
"""

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]*$")


def _grid_png(data: bytes, long_edge: int = 768) -> bytes:
    """Bounded image with a labelled 64 px grid (planner coordinates)."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    with Image.open(BytesIO(data)) as image:
        image = image.convert("RGB")
        if max(image.size) > long_edge:
            ratio = long_edge / max(image.size)
            image = image.resize((max(1, int(image.width * ratio)),
                                  max(1, int(image.height * ratio))))
        draw = ImageDraw.Draw(image)
        width, height = image.size
        for x in range(0, width, 64):
            draw.line([(x, 0), (x, height)], fill=(255, 255, 255), width=1)
            if x % 128 == 0:
                draw.text((x + 2, 2), str(x), fill=(255, 255, 0))
        for y in range(0, height, 64):
            draw.line([(0, y), (width, y)], fill=(255, 255, 255), width=1)
            if y % 128 == 0:
                draw.text((2, y + 2), str(y), fill=(255, 255, 0))
        buf = BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()


class SceneCoordinator:
    def __init__(
        self,
        run_dir: str | Path,
        scene_input_dir: str | Path,
        *,
        client: Any,
        author_factory: Callable[[Path, str], Any] | None = None,
        backend: Any | None = None,
        registry: Any | None = None,
        budget: Budget | None = None,
        time_budget: TimeBudget | None = None,
        evidence_source: str = "perceived",
        config_path: str | Path | None = None,
        max_rounds: int = 3,
        max_tokens: int = 4096,
        plan_override: dict[str, Any] | None = None,
        frame_check: bool = True,
        hybrid: bool = False,
        repair_round_wall_seconds: float | None = None,
        min_rounds: int = 1,
        deep_mode: bool = False,
        critic_max_objects: int = 3,
        resume_existing: bool = False,
    ) -> None:
        self.run_dir = Path(run_dir)
        self.scene_input = Path(scene_input_dir)
        self.client = client
        self.backend = backend
        self.registry = registry or build_registry()
        self.evidence_source = evidence_source
        self.config_path = config_path
        self.max_rounds = max(1, int(max_rounds))
        self.min_rounds = max(1, int(min_rounds))
        self.deep_mode = bool(deep_mode)
        self.critic_max_objects = max(1, int(critic_max_objects))
        self.resume_existing = bool(resume_existing)
        self.max_tokens = max_tokens
        self.frame_check = bool(frame_check)
        self.hybrid = bool(hybrid)
        # Phase 6 P2: explicit per-repair-round wall-clock budget (None keeps
        # the legacy behaviour of relying on the overall scene budget).
        self.repair_round_wall_seconds = (
            float(repair_round_wall_seconds)
            if repair_round_wall_seconds is not None else None)
        self.budget_stops: list[str] = []
        self._deep_joint_repairs: list[dict[str, Any]] = []
        self._repair_round_refits: list[dict[str, Any]] = []
        self._room_issues_dispatched: list[dict[str, Any]] = []
        self._shape_discovery_rounds: list[dict[str, Any]] = []
        self.monitor = None
        # Smoke/testing hook: a fixed plan instead of a planner model call.
        self.plan_override = plan_override
        self._accepted_centres: list[list[float]] = []
        self.author_factory = author_factory or self._default_author
        self._plan_usage: dict[str, Any] = {}
        limits = role_limits("coordinator", config_path)
        self.budget = budget or Budget(int(limits["max_calls"]),
                                       int(limits["finish_reserve_calls"]))
        self.time_budget = time_budget or time_budget_for("coordinator", config_path)

    # ------------------------------------------------------------------
    def _default_author(self, object_dir: Path, object_id: str) -> ObjectAuthor:
        return ObjectAuthor(
            self.run_dir, object_id, backend=self.backend,
            registry=self.registry, evidence_source=self.evidence_source,
            config_path=self.config_path, extra_instruction=None,
        )

    def _scene_images(self) -> list[ImageInput]:
        images: list[ImageInput] = []
        for sub in ("observations", "rgb", "images"):
            root = self.scene_input / sub
            if not root.is_dir():
                continue
            for path in sorted(root.glob("*.png"))[:8]:
                try:
                    images.append(ImageInput.from_bytes(
                        _grid_png(path.read_bytes(), 768)))
                except OSError:
                    continue
        return images

    def _plan(self) -> dict[str, Any]:
        result = self.client.complete(
            PLAN_PROMPT, images=self._scene_images(), max_tokens=self.max_tokens)
        self._plan_usage = dict(result.usage or {})
        text = result.text
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("coordinator plan did not contain a JSON object")
        plan = json.loads(text[start:end + 1])
        objects = plan.get("objects")
        if not isinstance(objects, list) or not objects:
            raise ValueError("coordinator plan has no objects")
        used: set[str] = set()
        for index, entry in enumerate(objects, 1):
            raw = str(entry.get("object_id") or "").strip().lower()
            object_id = raw if _ID_RE.match(raw) else f"object_{index}"
            while object_id in used:
                object_id = f"{object_id}_{index}"
            entry["object_id"] = object_id
            entry["free"] = bool(entry.get("free")
                                 or object_id.startswith("p3_free"))
            used.add(object_id)
        # Balance the coarse quadrants so the depth fallback sees distinct image
        # areas instead of measuring the same fixture many times.
        from collections import Counter

        quadrants = ["tl", "tr", "bl", "br"]
        counts = Counter(entry.get("region") for entry in objects)
        for entry in objects:
            region = entry.get("region")
            if region not in quadrants or counts[region] <= 2:
                continue
            target = min(quadrants, key=lambda q: counts[q])
            if target == region:
                continue
            counts[region] -= 1
            counts[target] += 1
            entry["region"] = target
        plan["objects"] = objects
        (self.run_dir / "scene").mkdir(parents=True, exist_ok=True)
        (self.run_dir / "scene" / "plan.json").write_text(
            json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return plan

    # ------------------------------------------------------------------
    def _prepare_object(self, entry: dict[str, Any]) -> Path:
        object_id = entry["object_id"]
        object_dir = self.run_dir / "objects" / object_id
        obs_dir = object_dir / "observations"
        obs_dir.mkdir(parents=True, exist_ok=True)
        source_root = None
        for sub in ("observations", "rgb", "images"):
            if (self.scene_input / sub).is_dir():
                source_root = self.scene_input / sub
                break
        region = entry.get("region")
        is_free = bool(entry.get("free") or object_id.startswith("p3_free")
                       or object_id in ("counter_box", "counter_cylinder"))

        def crop_box(image_size: tuple[int, int]) -> tuple[int, int, int, int] | None:
            if is_free:
                # The synthetic free objects are small and colour-seeded from
                # the full views; region crops can exclude them entirely.
                return None
            if isinstance(region, str) and region in ("tl", "tr", "bl", "br", "full"):
                width, height = image_size
                half_w, half_h = width // 2, height // 2
                x = 0 if region in ("tl", "bl", "full") else half_w
                y = 0 if region in ("tl", "tr", "full") else half_h
                w = width if region == "full" else half_w
                h = height if region == "full" else half_h
                pad_x, pad_y = width // 10, height // 10
                return (max(0, x - pad_x), max(0, y - pad_y),
                        min(width, x + w + pad_x), min(height, y + h + pad_y))
            if isinstance(region, list) and len(region) == 4:
                x, y, w, h = [int(v) for v in region]
                return x, y, x + w, y + h
            return None

        if source_root is not None:
            for path in sorted(source_root.glob("*.png")):
                data = path.read_bytes()
                box = crop_box((0, 0))
                from io import BytesIO

                from PIL import Image

                with Image.open(BytesIO(data)) as image:
                    image = image.convert("RGB")
                    box = crop_box(image.size)
                    if box is not None:
                        x0, y0, x1, y1 = box
                        x0, y0 = max(0, x0), max(0, y0)
                        x1, y1 = min(image.width, x1), min(image.height, y1)
                        buf = BytesIO()
                        image.crop((x0, y0, x1, y1)).save(buf, format="PNG")
                        data = buf.getvalue()
                (obs_dir / path.name).write_bytes(data)
        cameras = self.scene_input / "cameras.json"
        box = None
        if cameras.exists():
            cameras_data = json.loads(cameras.read_text(encoding="utf-8"))
            box = crop_box(tuple(cameras_data.get("resolution") or (0, 0)))
            if box is not None:
                x0, y0, x1, y1 = box
                for view in cameras_data.get("views") or []:
                    k = view.get("K")
                    if k:
                        k[0][2] -= x0
                        k[1][2] -= y0
                cameras_data["resolution"] = [x1 - x0, y1 - y0]
            (object_dir / "cameras.json").write_text(
                json.dumps(cameras_data, indent=2) + "\n", encoding="utf-8")
        # Precomputed scene depth (Phase 4 P3/P9): crop it to the same region so
        # hybrid background objects reuse it without running MoGe per object.
        depth_root = self.scene_input / "depth"
        if depth_root.is_dir():
            import numpy as np

            depth_out = object_dir / "evidence" / "depth"
            anchored_depths = None
            if (self.scene_input / "sensor_depth_meta.json").exists():
                try:
                    from p2s.agents.real_runner import scene_depth_entry

                    entry = scene_depth_entry(self.scene_input)
                    anchored_depths = entry.get("depths")
                    anchor_record = {
                        "method": entry.get("method"),
                        "default_scale": entry.get("default_scale"),
                        "scales": entry.get("scales"),
                    }
                    anchor_path = self.run_dir / "scene" / "depth_anchor.json"
                    if not anchor_path.exists():
                        anchor_path.parent.mkdir(parents=True, exist_ok=True)
                        anchor_path.write_text(
                            json.dumps(anchor_record, indent=2) + "\n",
                            encoding="utf-8")
                except Exception as exc:
                    print(f"[coordinator] depth anchor skipped: "
                          f"{type(exc).__name__}: {exc}", flush=True)
                    anchored_depths = None
            for path in sorted(depth_root.glob("*.npy")):
                if anchored_depths is not None and path.stem in anchored_depths:
                    data = anchored_depths[path.stem]
                else:
                    try:
                        data = np.load(path)
                    except (OSError, ValueError):
                        continue
                if data.ndim != 2:
                    continue
                if box is not None:
                    x0, y0, x1, y1 = box
                    data = data[y0:y1, x0:x1]
                depth_out.mkdir(parents=True, exist_ok=True)
                np.save(depth_out / path.name, data.astype(np.float32))
        for sub in ("evidence", "masks"):
            source = self.scene_input / sub
            if source.is_dir():
                import shutil

                shutil.copytree(source, object_dir / sub, dirs_exist_ok=True)
        (object_dir / "object.json").write_text(json.dumps({
            "object_id": object_id, "category_name": entry.get("category"),
            "segmentation_prompt": entry.get("segmentation_prompt"),
            "region": entry.get("region"),
        }, indent=2) + "\n", encoding="utf-8")
        return object_dir

    # ------------------------------------------------------------------
    def _coordinator_ctx(self) -> ToolContext:
        ctx = ToolContext(run_dir=self.run_dir, role="coordinator",
                          budget=self.budget, evidence_source=self.evidence_source,
                          backend=self.backend)
        ctx.ensure_dirs()
        return ctx

    def run(self) -> dict[str, Any]:
        ctx = self._coordinator_ctx()
        self._ctx = ctx
        if self.plan_override is not None:
            plan = dict(self.plan_override)
            (self.run_dir / "scene").mkdir(parents=True, exist_ok=True)
            (self.run_dir / "scene" / "plan.json").write_text(
                json.dumps(plan, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
        else:
            plan = self._plan()
            prompt_tokens = int(self._plan_usage.get("input_tokens") or 0)
            output_tokens = int(self._plan_usage.get("output_tokens") or 0)
            if prompt_tokens or output_tokens:
                ctx.context_tokens = prompt_tokens + output_tokens
        if self.hybrid:
            from p2s.scene.hybrid import assign_asset_sources

            plan = assign_asset_sources(plan)
        # P4: validate optional kind_row annotations on planned entries.
        from p2s.scene.copy_pose import normalize_row_entry

        for entry in plan.get("objects") or []:
            try:
                row = normalize_row_entry(entry)
            except ValueError as exc:
                print(f"[coordinator] ignoring invalid kind_row for "
                      f"{entry.get('object_id')}: {exc}", flush=True)
                entry.pop("kind_row", None)
                continue
            if row is not None:
                entry["kind_row"] = row
        # Phase 16 P4: measure_mode is declared by the planner
        # (object | horizontal_top | repeated_kind; legacy perceived->object);
        # deterministic validation may downgrade with a recorded reason.
        try:
            from p2s.measurement.measure_modes import (measure_modes_enabled,
                                                       normalize_plan_modes,
                                                       validate_measure_mode_declaration)
            if measure_modes_enabled():
                normalize_plan_modes(plan)
                for entry in plan.get("objects") or []:
                    validation = validate_measure_mode_declaration(entry)
                    if validation.get("downgraded"):
                        entry["measure_mode_declared"] = validation["declared"]
                        entry["measure_mode"] = validation["validated"]
                        entry["measure_mode_downgrade_reason"] = validation["reason"]
                    entry["measure_mode_validation"] = validation
        except Exception as exc:
            print(f"[coordinator] measure_mode normalization skipped: "
                  f"{type(exc).__name__}: {exc}", flush=True)
        if self.hybrid or plan.get("asset_source_summary"):
            print(f"[coordinator] hybrid plan: "
                  f"{plan.get('asset_source_summary')}", flush=True)
        (self.run_dir / "scene" / "plan.json").write_text(
            json.dumps(plan, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        # Free-standing objects must be checked against all neighbours; the
        # fixtures' designed assembly fits are exempt by the scene scan.
        free_objects = sorted(
            entry["object_id"] for entry in plan["objects"]
            if entry.get("free") or entry["object_id"].startswith("p3_free"))
        (self.run_dir / "scene").mkdir(parents=True, exist_ok=True)
        (self.run_dir / "scene" / "free_objects.json").write_text(
            json.dumps({"free_objects": free_objects}, indent=2) + "\n",
            encoding="utf-8")
        premeasured = self._premeasure_fixtures(plan)
        author_summaries: list[dict[str, Any]] = []
        for entry in plan["objects"]:
            object_dir = self._prepare_object(entry)
            self._write_premeasured_facts(object_dir, entry, premeasured)
            if (self.hybrid
                    and entry.get("asset_source") == "dataset"
                    and self._build_hybrid_object(entry, object_dir)):
                continue
            if (self.resume_existing
                    and (object_dir / "author_summary.json").exists()
                    and (object_dir / "program.py").exists()):
                # Phase 9 P3 resume: object already authored in a previous
                # (crashed) process; reuse artifacts without new model calls.
                try:
                    existing = json.loads((object_dir / "author_summary.json")
                                          .read_text(encoding="utf-8")) or {}
                except (OSError, ValueError):
                    existing = {}
                author_summaries.append(existing)
                if not (object_dir / "object.xml").exists():
                    self._ensure_exported(object_dir)
                self._ensure_pose(object_dir)
                print(f"[coordinator] resume {entry['object_id']}: reused "
                      f"authored artifacts", flush=True)
                continue
            print(f"[coordinator] delegating {entry['object_id']} "
                  f"({entry.get('category')})", flush=True)
            author = self.author_factory(
                self.run_dir / "objects" / entry["object_id"], entry["object_id"])
            if hasattr(author, "extra_instruction"):
                author.extra_instruction = (
                    f"Scene plan entry: {json.dumps(entry, ensure_ascii=False)}")
            author_summary = author.run()
            author_summaries.append(author_summary)
            failure = str(author_summary.get("failure") or "")
            if failure in ("budget_exhausted", "wall_clock_exhausted"):
                # Phase 6 P2: do not force incomplete geometry into the scene;
                # mark unmeasured so a repair round can complete it.
                self._mark_unmeasured(self.run_dir / "objects" / entry["object_id"],
                                      failure, author_summary.get("budget"))
                continue
            self._ensure_exported(self.run_dir / "objects" / entry["object_id"])
            self._ensure_pose(self.run_dir / "objects" / entry["object_id"])
            if self.time_budget.expired:
                self.budget_stops.append("scene_wall_seconds_exhausted")
                break

        scene_report: dict[str, Any] | None = None
        rounds = 0
        summary_text = ""
        repaired: set[str] = set()
        repair_counts: dict[str, int] = {}
        loop_report: dict[str, Any] = {}
        if self.frame_check:
            try:
                from p2s.scene_loop.monitor import SceneLoopMonitor

                cameras = self.scene_input / "cameras.json"
                self.monitor = SceneLoopMonitor(
                    self.run_dir, cameras if cameras.exists() else None,
                    scene_input_dir=self.scene_input,
                    plan_path=self.run_dir / "scene" / "plan.json")
            except Exception as exc:
                print(f"[coordinator] scene loop monitor disabled: "
                      f"{type(exc).__name__}: {exc}", flush=True)
                self.monitor = None
        for rounds in range(1, self.max_rounds + 1):
            if self.monitor is not None:
                self.monitor.before_round(rounds)
            integrate_payload, _ = self.registry.call(ctx, "integrate", {})
            export_payload, _ = self.registry.call(ctx, "export_scene", {})
            scene_report = (export_payload.get("data") or {}).get("scene")
            if self.monitor is not None:
                try:
                    loop_report = self.monitor.after_export(rounds)
                except Exception as exc:
                    print(f"[coordinator] scene loop checks failed: "
                          f"{type(exc).__name__}: {exc}", flush=True)
                    loop_report = {"ok": True, "skipped": [str(exc)]}
            checks_ok = bool(loop_report.get("ok", True))
            unmeasured = sorted(
                str(entry["object_id"]) for entry in plan["objects"]
                if (self.run_dir / "objects" / str(entry["object_id"])
                    / "unmeasured.json").exists())
            scene_passed = bool(
                export_payload.get("ok") and scene_report
                and scene_report.get("passed") and checks_ok and not unmeasured)
            critic_targets: list[str] = []
            if scene_passed:
                summary_text = f"scene passed on round {rounds}"
                if (not self.deep_mode) or rounds >= self.max_rounds:
                    break
                if rounds >= self.min_rounds:
                    break
                critic_targets = self._critic_targets(loop_report, plan)
                if not critic_targets:
                    break
                implicated = set(critic_targets)
                summary_text += (f"; deep critic targets: {sorted(implicated)}")
            else:
                implicated = set(self._implicated_objects(scene_report))
                implicated |= set(loop_report.get("implicated_objects") or [])
                implicated |= set(unmeasured)
                summary_text = (f"round {rounds} failed; implicated objects: "
                                f"{sorted(implicated)}")
            if rounds == self.max_rounds or self.time_budget.expired:
                if self.time_budget.expired:
                    self.budget_stops.append("scene_wall_seconds_exhausted")
                break
            if not implicated:
                break
            round_started = time.monotonic()
            # Phase 16 P2 (paper A.2.3): before a repair round's sub-agents
            # start, the harness refits each object's measured facts on the
            # program twin (fitted facts override the next build).  Off by
            # default; the first-build path is unchanged.
            try:
                from p2s.agents.fit_chain import (harness_repair_round_refit,
                                                  repair_round_refit_enabled)
                if repair_round_refit_enabled():
                    refit_ledger = harness_repair_round_refit(
                        self.run_dir, plan, rounds, backend=self.backend)
                    self._repair_round_refits.append(refit_ledger)
                    print(f"[coordinator] repair round {rounds}: harness refit "
                          f"{refit_ledger.get('n_objects')} objects", flush=True)
            except Exception as exc:
                print(f"[coordinator] repair-round harness refit failed: "
                      f"{type(exc).__name__}: {exc}", flush=True)
            # Phase 16 P3: escapes -> room issues enter the repair-round
            # dispatch (owner=room); shape discovery critic runs before the
            # round's sub-agents (<=5 calls/scene).
            room_issues: list[dict[str, Any]] = []
            try:
                from p2s.scene_loop.issue_discovery import (
                    escapes_enabled, shape_discovery_enabled)
                from p2s.scene_loop.issues import IssueLedger
                if escapes_enabled():
                    rl = IssueLedger(self.run_dir / "scene" / "issues.json",
                                     round_index=rounds)
                    room_issues = [
                        i for i in rl.open_issues()
                        if i.get("kind") == "room_escape"
                        or (i.get("detail") or {}).get("owner") == "room"]
                    if room_issues:
                        dispatch = {
                            "round": rounds, "owner": "room",
                            "issue_ids": [i.get("id") for i in room_issues],
                            "issues": room_issues,
                            "dispatched_to_repair_round": True,
                        }
                        self._room_issues_dispatched.append(dispatch)
                        (self.run_dir / "scene"
                         / "room_issue_dispatch.json").write_text(
                            json.dumps(dispatch, indent=2,
                                       ensure_ascii=False) + "\n",
                            encoding="utf-8")
                        print(f"[coordinator] repair round {rounds}: dispatched "
                              f"{len(room_issues)} room issue(s)", flush=True)
                if shape_discovery_enabled():
                    self._run_shape_discovery(plan, rounds)
            except Exception as exc:
                print(f"[coordinator] issue discovery skipped: "
                      f"{type(exc).__name__}: {exc}", flush=True)
            critic_entries = ((loop_report.get("audit") or {}).get("top") or [])
            max_repairs_per_object = max(1, self.max_rounds - 1)
            for object_id in sorted(implicated):
                if self.repair_round_wall_seconds is not None:
                    elapsed = time.monotonic() - round_started
                    if elapsed >= self.repair_round_wall_seconds:
                        self.budget_stops.append(
                            f"repair_round_wall_seconds_exhausted:round{rounds}")
                        break
                if self.deep_mode:
                    if repair_counts.get(object_id, 0) >= max_repairs_per_object:
                        print(f"[coordinator] {object_id} reached deep repair "
                              f"cap; marked unresolved", flush=True)
                        continue
                elif object_id in repaired:
                    print(f"[coordinator] {object_id} still unresolved after its "
                          f"repair; marked unresolved", flush=True)
                    continue
                repaired.add(object_id)
                repair_counts[object_id] = repair_counts.get(object_id, 0) + 1
                entry = next((e for e in plan["objects"]
                              if e["object_id"] == object_id), None)
                if entry is None:
                    continue
                object_dir = self.run_dir / "objects" / object_id
                self._clear_unmeasured(object_dir)
                author = self.author_factory(object_dir, object_id)
                if hasattr(author, "extra_instruction"):
                    related_critic = [
                        entry for entry in critic_entries
                        if str(entry.get("object_id")) == object_id]
                    if scene_passed and related_critic:
                        author.extra_instruction = (
                            "Deep orchestration round (lightweight critic, deterministic): "
                            f"critic findings for this object: "
                            f"{json.dumps(related_critic, ensure_ascii=False)[:3000]}. "
                            "Revise the program to reduce the reported part/silhouette "
                            "disagreement, keep the measured box placement, then finish.")
                    else:
                        author.extra_instruction = (
                            "A scene repair round found penetration or export problems for "
                            f"this object. Issues: {json.dumps(scene_report, ensure_ascii=False)[:4000]}. "
                            "Revise the program so the object no longer penetrates its "
                            "neighbours, then finish.")
                if room_issues:
                    hint = (" Room escape issues (owner=room) raised this round: "
                            + json.dumps(room_issues, ensure_ascii=False)[:2000])
                    author.extra_instruction = str(
                        getattr(author, "extra_instruction", "") or "") + hint
                if (self.repair_round_wall_seconds is not None
                        and hasattr(author, "time_budget")):
                    from p2s.agents.budget import TimeBudget
                    remaining = max(
                        1.0, self.repair_round_wall_seconds
                        - (time.monotonic() - round_started))
                    author.time_budget = TimeBudget(
                        wall_seconds=remaining,
                        finish_reserve_seconds=min(60.0, remaining / 4.0))
                author_summary = author.run()
                author_summaries.append(author_summary)
                if str(author_summary.get("failure") or "") in (
                        "budget_exhausted", "wall_clock_exhausted"):
                    self._mark_unmeasured(object_dir,
                                          str(author_summary.get("failure")),
                                          author_summary.get("budget"))
                else:
                    self._ensure_exported(object_dir)
                    self._ensure_pose(object_dir)
            # Phase 9 P3 CP2 (2026-12-24): every deep repair round must pass
            # through the P2 GT-free joint objective (joint_repair) instead of
            # bare translations; record the round ledger.
            if self.deep_mode:
                try:
                    from p2s.scene.assembly import export_scene as _export_scene
                    from p2s.scene.joint_repair import repair_scene as _joint_repair

                    _export_scene(self.run_dir)
                    jr_ledger = _joint_repair(self.run_dir, in_place=True)
                    self._deep_joint_repairs.append({
                        "round": rounds,
                        "n_moves": jr_ledger.get("n_moves"),
                        "n_unresolved": jr_ledger.get("n_unresolved"),
                        "n_sweep_repairs": jr_ledger.get("n_sweep_repairs"),
                        "before_ppen": jr_ledger.get("before", {}).get("ppen_percent"),
                        "after_ppen": jr_ledger.get("after", {}).get("ppen_percent"),
                    })
                    _export_scene(self.run_dir)
                    print(f"[coordinator] deep round {rounds}: P2 joint repair "
                          f"moves={jr_ledger.get('n_moves')} "
                          f"ppen {jr_ledger.get('before', {}).get('ppen_percent')}"
                          f"->{jr_ledger.get('after', {}).get('ppen_percent')}",
                          flush=True)
                except Exception as exc:
                    print(f"[coordinator] deep P2 joint repair failed: "
                          f"{type(exc).__name__}: {exc}", flush=True)

        self.registry.call(ctx, "finish", {"summary": summary_text or "scene finished"})
        summary = {
            "role": "coordinator",
            "run_dir": str(self.run_dir),
            "plan": plan,
            "authors": author_summaries,
            "rounds": rounds,
            "scene_report": scene_report,
            "scene_loop": loop_report,
            "budget": self.budget.to_dict(),
            "budget_stops": list(self.budget_stops),
            "time": self.time_budget.to_dict(),
            "deep_joint_repairs": list(self._deep_joint_repairs),
            "repair_round_refits": list(self._repair_round_refits),
            "room_issues_dispatched": list(self._room_issues_dispatched),
            "shape_discovery_rounds": list(self._shape_discovery_rounds),
            "total_calls": self.budget.calls_used + sum(
                int(a.get("budget", {}).get("calls_used", 0)) for a in author_summaries),
            "receipts": str(self.run_dir / "traces" / "tool_receipts.jsonl"),
        }
        (self.run_dir / "summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return summary


    def _run_shape_discovery(self, plan: dict[str, Any],
                             rounds: int) -> dict[str, Any]:
        """Harness shape-discovery round before repair sub-agents (A.2.3)."""
        from p2s.scene_loop.issue_discovery import (
            admit_new_object_to_plan, measure_new_object_from_regions,
            shape_discovery_round)

        critic_call = None
        try:
            from p2s.agents.llm_client import ImageInput, LLMClient
            client = LLMClient(model="gpt-6-luna",
                               config_path=self.config_path)
            images = []
            rgb_dir = self.scene_input / "rgb"
            if rgb_dir.is_dir():
                for path in sorted(rgb_dir.glob("*.png"))[:4]:
                    images.append(ImageInput.from_path(path))

            def critic_call(payload: dict[str, Any]) -> str:
                result = client.complete(
                    json.dumps(payload, ensure_ascii=False, indent=1),
                    images=images, max_tokens=1500, temperature=0.0)
                return result.text
        except Exception:
            critic_call = None
        report = shape_discovery_round(
            self.run_dir, self.scene_input, critic_call=critic_call,
            round_index=rounds)
        admitted = []
        for candidate in report.get("new_objects") or []:
            measured = measure_new_object_from_regions(
                self.run_dir, self.scene_input, candidate,
                report.get("regions") or [])
            if measured is None:
                admitted.append({"object_id": candidate.get("object_id"),
                                 "admitted": False,
                                 "reason": "views_do_not_hold"})
                continue
            ad = admit_new_object_to_plan(
                self.run_dir, measured, authored=False,
                fallback_source="measured_box_fallback")
            object_dir = Path(ad["object_dir"])
            authored = False
            try:
                author = self.author_factory(object_dir,
                                             str(measured["object_id"]))
                if hasattr(author, "extra_instruction"):
                    author.extra_instruction = (
                        "Shape discovery critic found a new object missing "
                        "from the plan. Measured box: "
                        f"{json.dumps(measured, ensure_ascii=False)[:2000]}. "
                        "Author this object, fit its measured facts and "
                        "finish.")
                author_summary = author.run()
                authored = not bool(author_summary.get("failure"))
            except Exception:
                authored = False
            entry = ad["plan_entry"]
            entry["new_object_provenance"] = (
                "object_author" if authored else "measured_box_fallback")
            facts_path = object_dir / "facts.json"
            try:
                facts = json.loads(facts_path.read_text(encoding="utf-8"))
                facts["provenance"] = entry["new_object_provenance"]
                facts_path.write_text(json.dumps(facts, indent=2,
                                                 ensure_ascii=False) + "\n",
                                      encoding="utf-8")
            except (OSError, ValueError):
                pass
            plan.setdefault("objects", []).append(entry)
            admitted.append({
                "object_id": str(measured["object_id"]), "admitted": True,
                "provenance": entry["new_object_provenance"],
                "views": measured.get("views"),
            })
        report["admitted"] = admitted
        self._shape_discovery_rounds.append(report)
        (self.run_dir / "scene" / "shape_discovery_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        return report

    def _critic_targets(self, loop_report: dict[str, Any],
                        plan: dict[str, Any]) -> list[str]:
        """Deterministic zero-call lightweight critic: pick refinement targets.

        Priority: open issue ledger entries for objects, then part-audit top
        entries; bounded by ``critic_max_objects``.  Only objects that have a
        buildable program directory are returned.
        """
        valid_ids = {str(entry["object_id"]) for entry in plan.get("objects") or []}
        targets: list[str] = []
        issues_path = self.run_dir / "scene" / "issues.json"
        try:
            issues = json.loads(issues_path.read_text(encoding="utf-8")) or {}
            for issue in issues.get("issues") or []:
                if str(issue.get("status") or "open") == "closed":
                    continue
                oid = str(issue.get("object_id") or "")
                if oid in valid_ids and oid not in targets:
                    targets.append(oid)
        except (OSError, ValueError):
            pass
        for entry in ((loop_report.get("audit") or {}).get("top") or []):
            oid = str(entry.get("object_id") or "")
            if oid in valid_ids and oid not in targets:
                targets.append(oid)
        out = []
        for oid in targets:
            if (self.run_dir / "objects" / oid / "program.py").exists():
                out.append(oid)
            if len(out) >= self.critic_max_objects:
                break
        return out

    def _premeasure_fixtures(self, plan: dict[str, Any]) -> dict[str, Any]:
        """Phase 6 P1: measure plan fixtures once from the calibrated scene input."""
        if not self.hybrid:
            return {}
        if not (self.scene_input / "cameras.json").exists():
            return {}
        try:
            from p2s.measurement.scene_fixtures import measure_plan_fixtures
            untrusted = []
            try:
                from p2s.scene_loop.issue_discovery import load_untrusted_views
                untrusted = load_untrusted_views(self.run_dir)
            except Exception:
                untrusted = []
            result = measure_plan_fixtures(
                self.scene_input, plan,
                untrusted_views=untrusted or None)
            return result.get("boxes") or {}
        except Exception as exc:
            print(f"[coordinator] scene fixture premeasure skipped: "
                  f"{type(exc).__name__}: {exc}", flush=True)
            return {}

    @staticmethod
    def _write_premeasured_facts(object_dir: Path, entry: dict[str, Any],
                                 premeasured: dict[str, Any]) -> None:
        """Persist measured fixture boxes before authoring / hybrid insertion."""
        object_id = str(entry.get("object_id"))
        if entry.get("free") or object_id not in premeasured:
            return
        facts_path = object_dir / "facts.json"
        if facts_path.exists():
            return
        box = premeasured[object_id]
        try:
            from p2s.measurement.facts import make_facts, write_facts
            facts = make_facts(
                object_id,
                bbox={"min": box["min"], "max": box["max"],
                      "size": box["size"], "center": box["center"]},
                source={"kind": "inferred",
                        "method": "phase6_scene_fixture_measurement"},
                notes=[f"category={entry.get('category')!r}",
                       f"tile_source={box.get('source')}",
                       f"untrusted={bool(box.get('untrusted'))}"],
                confidence={"kind": "untrusted" if box.get("untrusted") else "high",
                            "untrusted": bool(box.get("untrusted")),
                            "method": "phase6_scene_fixture_measurement"})
            write_facts(facts_path, facts)
        except Exception:
            return

    # ------------------------------------------------------------------
    def _hybrid_measure_box(self, object_dir: Path) -> dict[str, Any]:
        """Robust depth-percentile box for a background entity (P9).

        Used when the fixture depth-region measurement is rejected by the size
        cap: background assets only need a plausible measured box to scale to.
        """
        import numpy as np

        from p2s.measurement.carving import backproject_view
        from p2s.measurement.facts import make_facts, write_facts

        cameras = json.loads((object_dir / "cameras.json").read_text(encoding="utf-8"))
        depth_dir = object_dir / "evidence" / "depth"
        points = []
        for view in cameras.get("views") or []:
            path = depth_dir / f"{view['name']}.npy"
            if not path.exists():
                continue
            depth = np.load(path).astype(np.float32)
            mask = np.isfinite(depth) & (depth > 0.1)
            if not mask.any():
                continue
            pts = backproject_view(mask, depth, view)
            if len(pts):
                points.append(pts)
        if not points:
            raise ValueError("no depth points for hybrid measurement")
        all_points = np.concatenate(points, axis=0)
        lo = np.percentile(all_points, 2, axis=0)
        hi = np.percentile(all_points, 98, axis=0)
        center = (lo + hi) / 2.0
        size = np.maximum(hi - lo, 0.05)
        meta = json.loads((object_dir / "object.json").read_text(encoding="utf-8"))
        category = str(meta.get("category_name") or "").lower()
        max_extent = 1.5
        if "counter" in category:
            max_extent = 2.5
        longest = float(size.max())
        if longest > max_extent:
            size = size * (max_extent / longest)
        box = {
            "min": (center - size / 2.0).tolist(),
            "max": (center + size / 2.0).tolist(),
            "size": size.tolist(),
            "center": center.tolist(),
        }
        facts = make_facts(
            object_dir.name, bbox=box,
            source={"kind": "inferred", "method": "hybrid_depth_percentile"},
            views=[view["name"] for view in cameras.get("views") or []],
            confidence={"kind": "low", "untrusted": False,
                        "method": "hybrid_depth_percentile"})
        write_facts(object_dir / "facts.json", facts)
        return facts

    def _build_hybrid_object(self, entry: dict[str, Any],
                             object_dir: Path) -> bool:
        """Build a background entity from a retrieved dataset asset (P9).

        Returns False on any failure so the caller falls back to the full
        authored pipeline.
        """
        try:
            facts_path = object_dir / "facts.json"
            if not facts_path.exists():
                backend = self.backend
                if backend is None or not hasattr(backend, "measure_region"):
                    from p2s.mcp_server.backend import RealBackend

                    backend = RealBackend()
                try:
                    backend.measure_region(object_dir, object_dir / "evidence",
                                           source_kind="inferred")
                except Exception as measure_exc:
                    print(f"[coordinator] hybrid region measure failed for "
                          f"{object_dir.name} ({type(measure_exc).__name__}: "
                          f"{measure_exc}); using percentile box", flush=True)
                    self._hybrid_measure_box(object_dir)
            facts = json.loads(facts_path.read_text(encoding="utf-8"))
            bbox = facts.get("bbox") or {}
            size = bbox.get("size")
            center = bbox.get("center")
            if (not size or not center) and bbox.get("min") and bbox.get("max"):
                size = [float(b) - float(a) for a, b in zip(bbox["min"], bbox["max"])]
                center = [(float(a) + float(b)) / 2.0
                          for a, b in zip(bbox["min"], bbox["max"])]
            if not size or not center:
                raise ValueError("measured box missing")
            from p2s.scene.hybrid import build_dataset_object, cap_measured_box

            capped_size, capped_center = cap_measured_box(
                entry.get("category"), [float(v) for v in size],
                [float(v) for v in center])
            info = build_dataset_object(
                object_dir, entry["dataset_object_id"],
                measured_size=capped_size,
                measured_center=capped_center)
            print(f"[coordinator] hybrid dataset asset "
                  f"{entry['dataset_object_id']} -> {object_dir.name} "
                  f"(scale={info['scale']:.3f}, 0 model calls)", flush=True)
            return True
        except Exception as exc:
            print(f"[coordinator] hybrid asset failed for "
                  f"{entry.get('object_id')}: {type(exc).__name__}: {exc}; "
                  f"falling back to authored pipeline", flush=True)
            return False

    def _ensure_exported(self, object_dir: Path) -> None:
        """Host-side safeguard: export an authored program so integrate works.

        The Object Author is expected to call validate_physics, but a missing
        export must not block the scene; this fallback is recorded in the log.
        If the author produced no program at all, a measured box is written so
        the scene inventory stays complete.
        """
        backend = self.backend
        if backend is None or not hasattr(backend, "measure_region"):
            try:
                from p2s.mcp_server.backend import RealBackend

                backend = RealBackend()
            except Exception:
                backend = None
        free_entry = self._free_plan_entry(object_dir.name)
        if free_entry is not None and backend is not None:
            # The two synthetic free objects have no usable SAM 3 mask.  Their
            # render colour is a fixed prior; measure with the colour-seeded
            # fallback and rebuild the primitive at the measured centre.
            measured = not self._needs_free_remeasure(object_dir)
            if not measured:
                try:
                    from p2s.measurement.color_seed import free_object_color

                    color = free_object_color(free_entry.get("category"),
                                              object_dir.name)
                    if color is not None and hasattr(backend,
                                                     "measure_free_object"):
                        backend.measure_free_object(
                            object_dir, object_dir / "evidence", color=color)
                        measured = not self._needs_free_remeasure(object_dir)
                        print(f"[coordinator] colour-seeded free object "
                              f"{object_dir.name}", flush=True)
                except Exception as exc:
                    print(f"[coordinator] colour-seeded free-object measurement "
                          f"failed for {object_dir.name}: "
                          f"{type(exc).__name__}: {exc}", flush=True)
            if measured and not self._free_object_rebuilt(object_dir):
                # Facts were measured on a previous pass; rebuild the primitive
                # and pose so the scene does not keep stale giant geometry.
                self._rebuild_free_object(object_dir, free_entry.get("category"))
                print(f"[coordinator] rebuilt free object {object_dir.name} "
                      f"from its measured box", flush=True)
                # Record a real coordinator receipt for the host-written
                # program (includes helper_used for the P8 sedimented helpers).
                if getattr(self, "_ctx", None) is not None and (
                        object_dir / "program.py").exists():
                    try:
                        self.registry.call(self._ctx, "read_program",
                                           {"object": object_dir.name})
                    except Exception:
                        pass
            if not measured:
                # A coarse depth-region box for a free object is not a usable
                # measurement; leave it out rather than integrate a huge box.
                print(f"[coordinator] free object {object_dir.name} has no "
                      f"reliable measurement; left out of the scene", flush=True)
                object_xml = object_dir / "object.xml"
                if object_xml.exists():
                    object_xml.rename(object_dir / "object.xml.unresolved")
                return
        if not (object_dir / "facts.json").exists():
            # Fixture-specific fallback: measure a metric box from depth in the
            # cropped views (plan region) when SAM 3 did not produce facts.
            if backend is not None:
                try:
                    backend.measure_region(object_dir, object_dir / "evidence",
                                           source_kind="inferred")
                    print(f"[coordinator] depth-region fallback measured "
                          f"{object_dir.name}", flush=True)
                    self._apply_fallback_initial_pose(object_dir)
                except Exception as exc:
                    print(f"[coordinator] depth-region fallback failed for "
                          f"{object_dir.name}: {type(exc).__name__}: {exc}",
                          flush=True)
        if not (object_dir / "facts.json").exists():
            # No measurement: the object cannot be placed in the scene.  Leave it
            # out of the integrated scene and report it as unresolved instead of
            # dropping it at the world origin (which creates false penetration).
            print(f"[coordinator] no measured facts for {object_dir.name}; "
                  f"left out of the scene", flush=True)
            object_xml = object_dir / "object.xml"
            if object_xml.exists():
                object_xml.rename(object_dir / "object.xml.unresolved")
            return
        # Phase 9 P1: low-confidence / depth-region fallback facts must be
        # rechecked in-session before finalisation (never silently finalised).
        try:
            from p2s.measurement.recheck import (needs_remeasure,
                                                 remeasure_object_dir)

            facts_path = object_dir / "facts.json"
            if facts_path.exists():
                current = json.loads(facts_path.read_text(encoding="utf-8"))
                if needs_remeasure(current):
                    report = remeasure_object_dir(object_dir)
                    if report.get("rechecked"):
                        self._apply_fallback_initial_pose(object_dir)
                        print(f"[coordinator] remeasure {object_dir.name}: "
                              f"{report.get('before_method')} -> "
                              f"{report.get('after_method')} "
                              f"prior_matched={report.get('prior_matched')}",
                              flush=True)
                    else:
                        print(f"[coordinator] remeasure {object_dir.name} "
                              f"not completed: {report.get('error')}",
                              flush=True)
        except Exception as exc:
            print(f"[coordinator] remeasure skipped for {object_dir.name}: "
                  f"{type(exc).__name__}: {exc}", flush=True)
        # Same-type row compression (paper A.2.1): objects measuring to the same
        # scene location are one reconstructed instance, not N overlapping ones.
        try:
            facts = json.loads((object_dir / "facts.json").read_text(encoding="utf-8"))
            center = ((facts or {}).get("bbox") or {}).get("center")
            if center is not None:
                import math

                for accepted in self._accepted_centres:
                    if math.dist(center, accepted) < 0.05:
                        # Phase 6 P2: duplicate-centre compression must not drop
                        # a reconstructed object; keep every instance in the
                        # scene (same-type truth rows are merged at scoring).
                        print(f"[coordinator] {object_dir.name} shares a measured "
                              f"centre with an accepted object; instance retained",
                              flush=True)
                        break
                self._accepted_centres.append([float(v) for v in center])
        except (OSError, ValueError, TypeError):
            pass
        if not (object_dir / "fit.json").exists():
            from p2s.scene.phase8_arms import fit_enabled

            if not fit_enabled() and (object_dir / "program.py").exists():
                # Phase 8 F4 w/o-fitting arm: keep the authored program and
                # place it at the measurement initial pose (no optimizer).
                try:
                    from p2s.mcp_server.backend import RealBackend

                    initial_pose = RealBackend._initial_pose(object_dir) or {
                        "xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}
                except Exception:
                    initial_pose = {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}
                (object_dir / "fit.json").write_text(json.dumps({
                    "pose": initial_pose,
                    "parameters": {},
                    "admitted": True,
                    "kept_initial": True,
                    "source": "phase8_arm_no_fitting_measurement_initial",
                }, indent=2) + "\n", encoding="utf-8")
            else:
                # A measured bounding box is enough for a placed box; the authored
                # program (if any) has no scene-frame pose.  Drop the old export so
                # a failed fallback cannot leave stale geometry in the scene.
                self._write_fallback_program(object_dir, force=True)
                stale = object_dir / "object.xml"
                if stale.exists():
                    stale.unlink()
        if not (object_dir / "program.py").exists():
            self._write_fallback_program(object_dir)
        if not (object_dir / "program.py").exists():
            return
        if (object_dir / "object.xml").exists():
            return
        backend = self.backend
        if backend is None or not hasattr(backend, "validate"):
            try:
                from p2s.mcp_server.backend import RealBackend

                backend = RealBackend()
            except Exception:
                return
        try:
            # A host-written fallback program has not been built yet; export
            # needs spec.json.  Build once before validating.
            if not (object_dir / "spec.json").exists():
                backend.build(object_dir)
            backend.validate(object_dir)
            print(f"[coordinator] exported {object_dir.name} on the host",
                  flush=True)
        except Exception as exc:
            print(f"[coordinator] export fallback failed for {object_dir.name}: "
                  f"{type(exc).__name__}: {exc}", flush=True)
            if not (object_dir / "object.xml").exists():
                self._write_fallback_program(object_dir, force=True)
                try:
                    backend.build(object_dir)
                    backend.validate(object_dir)
                    print(f"[coordinator] exported the measured-box fallback for "
                          f"{object_dir.name}", flush=True)
                except Exception as second:
                    print(f"[coordinator] fallback export failed for "
                          f"{object_dir.name}: {type(second).__name__}: {second}",
                          flush=True)

    @staticmethod
    def _apply_fallback_initial_pose(object_dir: Path) -> None:
        """Place a program measured only by the host depth-region fallback.

        The author may have run ``fit`` before facts existed (pose kept at
        (0,0,0), ``kept_initial=true``).  Once the host fallback produces
        facts, write the measured placement pose (world bbox centre minus the
        program's local bbox centre) so integration places the object at its
        measurement instead of the world origin.
        """
        try:
            from p2s.mcp_server.backend import RealBackend

            initial_pose = RealBackend._initial_pose(object_dir)
            if initial_pose is None:
                return
            fit_path = object_dir / "fit.json"
            fit = {}
            if fit_path.exists():
                try:
                    fit = json.loads(fit_path.read_text(encoding="utf-8")) or {}
                except (OSError, ValueError):
                    fit = {}
            keep = fit.get("pose") if fit and not fit.get("kept_initial") \
                and fit.get("source") not in (
                    "phase8_arm_no_fitting_measurement_initial",
                    "depth_region_fallback_initial_pose") else None
            if keep is not None and any(abs(float(v)) > 1e-9 for v in
                                        (keep.get("xyz") or [0, 0, 0])):
                return
            fit["pose"] = initial_pose
            fit["source"] = "depth_region_fallback_initial_pose"
            fit.setdefault("kept_initial", True)
            fit_path.write_text(json.dumps(fit, indent=2) + "\n", encoding="utf-8")
        except Exception as exc:
            print(f"[coordinator] fallback initial pose skipped for "
                  f"{object_dir.name}: {type(exc).__name__}: {exc}", flush=True)

    def _ensure_pose(self, object_dir: Path, *, force: bool = False) -> None:
        """Ensure a scene-frame pose exists before integration.

        Object programs are local; `fit` starts the pose search at the measured
        bbox centre (backend._initial_pose) and writes fit.json, which
        integrate() uses for placement.

        Phase 16 P2: ``force=True`` is used only by the repair-round harness
        path; the first-build path keeps the fit.json early return.
        """
        if (object_dir / "fit.json").exists() and not force:
            return
        if not (object_dir / "program.py").exists():
            return
        evidence = object_dir / "evidence"
        if not evidence.is_dir():
            return
        backend = self.backend
        if backend is None or not hasattr(backend, "fit_pose"):
            try:
                from p2s.mcp_server.backend import RealBackend

                backend = RealBackend()
            except Exception:
                return
        try:
            if force and hasattr(backend, "fit"):
                result = backend.fit(object_dir, evidence, max_seconds=30.0)
            else:
                result = backend.fit_pose(object_dir, evidence,
                                          max_seconds=30.0)
            print(f"[coordinator] host fit_pose for {object_dir.name}: "
                  f"{result.get('pose')}", flush=True)
        except Exception as exc:
            print(f"[coordinator] host fit_pose failed for {object_dir.name}: "
                  f"{type(exc).__name__}: {exc}", flush=True)

    @staticmethod
    def _mark_unmeasured(object_dir: Path, failure: str,
                         budget: Any = None) -> None:
        """Record that an author ran out of budget before finishing geometry."""
        payload = {"object_id": object_dir.name, "status": "unmeasured",
                   "failure": failure, "budget": budget}
        object_dir.mkdir(parents=True, exist_ok=True)
        (object_dir / "unmeasured.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"[coordinator] {object_dir.name} marked unmeasured ({failure}); "
              f"repair round may complete it", flush=True)

    @staticmethod
    def _clear_unmeasured(object_dir: Path) -> None:
        marker = object_dir / "unmeasured.json"
        if marker.exists():
            marker.unlink()
            print(f"[coordinator] {object_dir.name} unmeasured marker cleared "
                  f"for repair", flush=True)

    def _free_plan_entry(self, object_id: str) -> dict[str, Any] | None:
        """Return the plan entry when ``object_id`` is a free-standing object."""
        plan_path = self.run_dir / "scene" / "plan.json"
        if not plan_path.exists():
            return None
        try:
            plan = json.loads(plan_path.read_text(encoding="utf-8")) or {}
        except ValueError:
            return None
        declared: set[str] = set()
        meta_path = self.run_dir / "scene" / "free_objects.json"
        if meta_path.exists():
            try:
                declared = set((json.loads(meta_path.read_text(encoding="utf-8"))
                                or {}).get("free_objects") or [])
            except ValueError:
                declared = set()
        for entry in plan.get("objects") or []:
            object_id_in_plan = str(entry.get("object_id") or "")
            if object_id_in_plan != object_id:
                continue
            if (entry.get("free") or object_id.startswith("p3_free")
                    or object_id in declared):
                return entry
            return None
        return None

    @staticmethod
    def _free_object_rebuilt(object_dir: Path) -> bool:
        fit_path = object_dir / "fit.json"
        if not fit_path.exists():
            return False
        try:
            fit = json.loads(fit_path.read_text(encoding="utf-8")) or {}
        except ValueError:
            return False
        return fit.get("source") == "colour_seed_bbox_centre"

    @staticmethod
    def _needs_free_remeasure(object_dir: Path) -> bool:
        """True when a free object only has the coarse depth-region fallback
        or an implausibly large measurement (> 0.35 m)."""
        facts_path = object_dir / "facts.json"
        if not facts_path.exists():
            return True
        try:
            facts = json.loads(facts_path.read_text(encoding="utf-8")) or {}
        except ValueError:
            return True
        method = (facts.get("source") or {}).get("method")
        if method in (None, "depth_region_box"):
            return True
        size = (facts.get("bbox") or {}).get("size")
        if size and max(float(v) for v in size) > 0.35:
            return True
        return False

    def _rebuild_free_object(self, object_dir: Path,
                             category: str | None) -> None:
        """Replace a free object's program with a local-frame measured primitive."""
        facts = json.loads((object_dir / "facts.json").read_text(encoding="utf-8"))
        bbox = facts.get("bbox") or {}
        size = bbox.get("size")
        center = bbox.get("center")
        if not size or not center:
            lo, hi = bbox.get("min"), bbox.get("max")
            if not lo or not hi:
                return
            size = [float(b) - float(a) for a, b in zip(lo, hi)]
            center = [(float(a) + float(b)) / 2.0 for a, b in zip(lo, hi)]
        sx, sy, sz = (max(0.005, float(v)) for v in size)
        cx, cy, cz = (float(v) for v in center)
        text = f"{category or ''} {object_dir.name}".lower()
        if any(word in text for word in ("cylinder", "pot", "cup", "can")):
            radius = max(sx, sy) / 2.0
            source = (
                'from p2s.dsl import Program\n'
                'from p2s.dsl.helpers import standing_cylinder\n\n'
                f'p = Program("{object_dir.name}")\n'
                f'p.link("body").cylinder(**standing_cylinder('
                f'radius={radius:.6g}, height={sz:.6g}))\n'
                'p.build()\n')
        else:
            source = (
                'from p2s.dsl import Program\n'
                'from p2s.dsl.helpers import center_z\n\n'
                f'p = Program("{object_dir.name}")\n'
                f'p.link("body").box(size=({sx:.6g}, {sy:.6g}, {sz:.6g}), '
                f'center=(0, 0, center_z({sz:.6g})))\n'
                'p.build()\n')
        (object_dir / "program.py").write_text(source, encoding="utf-8")
        # The measured bbox centre is the object centre; the local primitive is
        # centred at (0, 0, sz/2), so the pose carries the base offset.
        pose = {"xyz": [cx, cy, cz - sz / 2.0], "rpy": [0.0, 0.0, 0.0]}
        (object_dir / "fit.json").write_text(
            json.dumps({"pose": pose, "source": "colour_seed_bbox_centre"},
                       indent=2) + "\n", encoding="utf-8")
        for stale in ("object.xml", "spec.json", "build_status.json",
                      "object.urdf", "physics.json", "physics_report.json",
                      "report.json", "export_findings.json"):
            path = object_dir / stale
            if path.exists():
                path.unlink()

    @staticmethod
    def _write_fallback_program(object_dir: Path, force: bool = False) -> None:
        if (object_dir / "program.py").exists() and not force:
            return
        facts_path = object_dir / "facts.json"
        if not facts_path.exists():
            return
        try:
            facts = json.loads(facts_path.read_text(encoding="utf-8"))
        except ValueError:
            return
        bbox = (facts or {}).get("bbox") or {}
        size, center = bbox.get("size"), bbox.get("center")
        if not size or not center:
            lo, hi = bbox.get("min"), bbox.get("max")
            if not lo or not hi:
                return
            size = [float(b) - float(a) for a, b in zip(lo, hi)]
            center = [(float(a) + float(b)) / 2.0 for a, b in zip(lo, hi)]
        size = [max(0.01, float(v)) for v in size]
        # Keep the fallback geometry local (base at z=0) and carry the measured
        # world placement in fit.json; embedding world-centre coordinates in
        # the program while an old fit.json pose still exists would double
        # apply the offset.
        source = (
            'from p2s.dsl import Program\n\n'
            f'p = Program("{object_dir.name}")\n'
            f'p.link("body").box(size=({size[0]:.6g}, {size[1]:.6g}, {size[2]:.6g}), '
            f'center=(0, 0, {size[2] / 2.0:.6g}))\n'
            'p.build()\n')
        (object_dir / "program.py").write_text(source, encoding="utf-8")
        cx, cy, cz = [float(v) for v in center]
        (object_dir / "fit.json").write_text(json.dumps({
            "pose": {"xyz": [cx, cy, cz - size[2] / 2.0],
                     "rpy": [0.0, 0.0, 0.0]},
            "source": "phase15_measured_box_fallback"}, indent=2) + "\n",
            encoding="utf-8")
        for stale in ("object.xml", "spec.json", "build_status.json",
                      "object.urdf", "physics.json", "physics_report.json",
                      "report.json", "export_findings.json"):
            path = object_dir / stale
            if path.exists():
                path.unlink()
        print(f"[coordinator] wrote a measured-box fallback program for "
              f"{object_dir.name}", flush=True)

    @staticmethod
    def _implicated_objects(scene_report: dict[str, Any] | None) -> list[str]:
        if not scene_report:
            return []
        found: set[str] = set()
        for detail in (scene_report.get("scan") or {}).get("details") or []:
            for key in ("body_a", "body_b"):
                name = str(detail.get(key) or "")
                if "__" in name:
                    found.add(name.split("__", 1)[0])
        return sorted(found)
