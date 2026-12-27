"""Concrete backend for the Phase 3 tool handlers.

The registry and tool modules talk to a small duck-typed backend.  ``RealBackend``
maps each verb onto the existing deterministic pipeline (Blender build, fit,
export/validate, tensor rasterization, perception workers, measurement).  Tests
inject ``FakeBackend`` so the mock agent loop runs without GPU or Blender.

Only this module imports the heavy Phase 1/2 modules, and only lazily.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from p2s.gpu_lock import gpu_serialized
from p2s.measurement import carve_bbox, fit_planes, make_facts, write_facts


class BackendError(RuntimeError):
    """A backend operation failed; the tool handler turns it into a typed error."""


def _json_write(path: Path, payload: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    tmp.replace(path)
    return path


def _json_read(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _confidence_from_carving(carved: Mapping[str, Any]) -> dict[str, Any]:
    """P2/D3: measurement provenance goes into facts as a confidence block."""
    untrusted = bool(carved.get("untrusted", False))
    loss = float(carved.get("measurement_loss_fraction") or 0.0)
    kind = "untrusted" if untrusted else ("high" if loss < 0.15 else "medium")
    return {
        "kind": kind,
        "untrusted": untrusted,
        "loss_fraction": loss,
        "removed_fraction": float(carved.get("removed_fraction") or 0.0),
        "views_contributing": len(carved.get("views_contributing") or []),
        "n_views": int(carved.get("n_views") or 0),
        "method": (carved.get("source") or {}).get("method"),
    }


def _object_category(object_dir: Path) -> str | None:
    """Planner category for size caps; falls back to the object id."""
    path = Path(object_dir) / "object.json"
    if path.exists():
        try:
            data = _json_read(path)
        except ValueError:
            data = {}
        category = data.get("category_name") or data.get("category")
        if category:
            return str(category)
    return Path(object_dir).name


class RealBackend:
    """Deterministic Phase 1/2 pipeline behind the Agent tool surface."""

    def __init__(self, *, device: str = "cuda", build_timeout_s: float = 900.0,
                 fit_config: str = "configs/optimizer.yaml",
                 desktop_refine: bool = False) -> None:
        self.device = device
        self.build_timeout_s = build_timeout_s
        self.fit_config = fit_config
        # Phase 6 P2: real-tabletop colour-seed + SAM-HQ mask refinement.
        self.desktop_refine = bool(desktop_refine)

    # ------------------------------------------------------------------
    # build
    # ------------------------------------------------------------------
    def build(self, object_dir: str | Path) -> dict[str, Any]:
        from p2s.blender_worker.client import BlenderError, build as blender_build

        object_dir = Path(object_dir)
        program = object_dir / "program.py"
        if not program.exists():
            raise BackendError(f"program.py missing in {object_dir}")
        try:
            # Phase 16 P2: harness-only fitted facts override the p.param
            # defaults on the next build (A.2.1) without editing program text.
            from p2s.scene.fitted_facts import (admitted_overrides,
                                                fitted_facts_override_enabled)
            values = (admitted_overrides(object_dir)
                      if fitted_facts_override_enabled() else None)
            result = blender_build(program, object_dir,
                                   timeout=self.build_timeout_s,
                                   values=values or None)
        except BlenderError as exc:
            raise BackendError(f"build failed: {exc}") from exc
        card = self._build_card(object_dir, result)
        _json_write(object_dir / "build_status.json", card)
        return card

    def _build_card(self, object_dir: Path, result: Any) -> dict[str, Any]:
        spec_path = object_dir / "spec.json"
        spec = _json_read(spec_path) if spec_path.exists() else {}
        links = spec.get("links") or []
        n_solids = sum(len(link.get("solids") or []) for link in links)
        bbox_built = _twin_aabb(object_dir)
        bbox_measured = None
        facts_path = object_dir / "facts.json"
        if facts_path.exists():
            bbox_measured = (_json_read(facts_path) or {}).get("bbox")
        return {
            "asset_id": getattr(result, "asset_id", spec.get("asset_id")),
            "n_links": len(links),
            "n_solids": n_solids,
            "links": [link.get("name") for link in links],
            "bbox_built": bbox_built,
            "bbox_measured": bbox_measured,
            "program_messages": list(getattr(result, "messages", []) or []),
            "out_dir": str(object_dir),
        }

    # ------------------------------------------------------------------
    # fit
    # ------------------------------------------------------------------
    @gpu_serialized
    def fit(self, object_dir: str | Path, evidence_dir: str | Path, *,
            max_seconds: float = 30.0, seed: int = 0) -> dict[str, Any]:
        from p2s.optimizer.fit import FitError, fit_program
        from p2s.scene.phase8_arms import fit_enabled

        object_dir = Path(object_dir)
        evidence_dir = Path(evidence_dir)
        program = object_dir / "program.py"
        if not program.exists():
            raise BackendError(f"program.py missing in {object_dir}")
        if not evidence_dir.exists():
            raise BackendError(f"evidence directory missing: {evidence_dir}")
        if not fit_enabled():
            # Phase 8 F4 w/o-fitting arm: skip optimizer.fit entirely and
            # keep the measurement initial pose / authored constants.
            initial_pose = self._initial_pose(object_dir) or {
                "xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}
            fit_payload = {
                "program": str(program),
                "evidence": str(evidence_dir),
                "evidence_kind": "measurement_initial",
                "seed": int(seed),
                "parameters": {},
                "pose": initial_pose,
                "pose_z_offset": float(initial_pose.get("xyz", [0, 0, 0])[2])
                if len(initial_pose.get("xyz", [])) >= 3 else 0.0,
                "admitted": True,
                "kept_initial": True,
                "source": "phase8_arm_no_fitting_measurement_initial",
                "duration_s": 0.0,
            }
            _json_write(object_dir / "fit.json", fit_payload)
            return _fit_summary(fit_payload)
        try:
            # Phase 8 F4 mechanical arm derivation: keep the authored program
            # before the first optimizer fit so w/o fitting can reuse it.
            prefit = object_dir / "program_prefit.py"
            if not prefit.exists():
                shutil.copy2(program, prefit)
            initial_pose = self._initial_pose(object_dir)
            result = fit_program(
                program, evidence_dir, object_dir / "fit.json",
                max_seconds=max_seconds, seed=seed,
                config_path=self.fit_config, device=self.device,
                initial_pose=initial_pose,
                pose_base_xy=(tuple(initial_pose["xyz"][:2])
                              if initial_pose else None))
        except (FitError, FileNotFoundError, ValueError) as exc:
            raise BackendError(f"fit failed: {exc}") from exc
        return _fit_summary(result)

    @staticmethod
    def _local_bbox_center(program_path: Path, base_dir: Path) -> list[float]:
        """Local-frame bounding-box centre of a built program (no pose).

        Phase 15 debug: evaluation failures must not silently collapse to
        [0, 0, 0] (which would place the object at a bogus initial pose).
        """
        from p2s.dsl.twin.scene import evaluate, run_program

        try:
            spec = run_program(program_path, None)
            scene = evaluate(spec, None, base_dir=base_dir)
            chunks = []
            for link in scene.links:
                verts = link.verts.detach().double().cpu().numpy()
                pose = link.pose
                try:
                    pmat = pose.detach().double().cpu().numpy()
                except Exception:
                    pmat = None
                if pmat is not None and pmat.shape[:2] == (4, 4):
                    verts = verts @ pmat[:3, :3].T + pmat[:3, 3]
                chunks.append(verts)
            if not chunks:
                raise BackendError("program produced no geometry for local bbox")
            allv = np.concatenate(chunks, axis=0)
            lo, hi = allv.min(axis=0), allv.max(axis=0)
            return [float(v) for v in (lo + hi) / 2.0]
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(
                f"initial pose unavailable: local bbox evaluation failed: "
                f"{type(exc).__name__}: {exc}") from exc

    @staticmethod
    def _initial_pose(object_dir: Path) -> dict[str, Any] | None:
        """Measured world placement of the object's local geometry.

        The authored program is modelled in its own local frame (often with
        z starting at 0); the facts bbox gives the measured world box, so the
        initial placement pose is ``world_bbox_center - local_bbox_center``.
        Phase 8 fixes the scene-scale placement: the 5-D pose search in
        ``fit_program`` is centred on the measured x/y base (``pose_base_xy``)
        and z is the measured placement offset.
        """
        facts_path = Path(object_dir) / "facts.json"
        if not facts_path.exists():
            return None
        try:
            facts = json.loads(facts_path.read_text(encoding="utf-8"))
        except ValueError:
            return None
        bbox = (facts or {}).get("bbox") or {}
        center = bbox.get("center")
        if center is None and bbox.get("min") and bbox.get("max"):
            center = [(float(a) + float(b)) / 2.0
                      for a, b in zip(bbox["min"], bbox["max"])]
        if center is None:
            return None
        local_center = [0.0, 0.0, 0.0]
        program = Path(object_dir) / "program.py"
        if program.exists():
            # Raises BackendError when the program cannot be evaluated; never
            # silently treat the local centre as the origin.
            local_center = RealBackend._local_bbox_center(program,
                                                          Path(object_dir))
        return {
            "xyz": [float(center[i]) - float(local_center[i]) for i in range(3)],
            "rpy": [0.0, 0.0, 0.0],
        }

    def fit_pose(self, object_dir: str | Path, evidence_dir: str | Path, *,
                 max_seconds: float = 30.0, seed: int = 0) -> dict[str, Any]:
        object_dir = Path(object_dir)
        fit_path = object_dir / "fit.json"
        if fit_path.exists():
            data = _json_read(fit_path)
            return {"pose": data.get("pose"), "source": "fit.json",
                    "framed_iou": data.get("framed_iou")}
        summary = self.fit(object_dir, evidence_dir, max_seconds=max_seconds, seed=seed)
        return {"pose": summary.get("pose"), "source": "fit",
                "framed_iou": summary.get("framed_iou")}

    # ------------------------------------------------------------------
    # physics
    # ------------------------------------------------------------------
    def validate(self, object_dir: str | Path) -> dict[str, Any]:
        from p2s.physics_export.export import ExportError, export_asset
        from p2s.physics_export.validate import ValidationError, validate_asset
        from p2s.scene.phase8_arms import watertight_repair_enabled

        object_dir = Path(object_dir)
        spec_path = object_dir / "spec.json"
        xml_path = object_dir / "object.xml"
        program_path = object_dir / "program.py"
        if not spec_path.exists():
            raise BackendError("spec.json missing; run build first")
        if xml_path.exists() and program_path.exists() and \
                xml_path.stat().st_mtime < program_path.stat().st_mtime:
            raise BackendError("stale build artifacts (program.py newer than "
                               "object.xml); run build first")
        if xml_path.exists() and xml_path.stat().st_mtime < spec_path.stat().st_mtime:
            raise BackendError("stale build artifacts (spec.json newer than "
                               "object.xml); run build first")
        report_path = object_dir / "physics_report.json"
        try:
            if not xml_path.exists():
                export_asset(object_dir,
                             repair=watertight_repair_enabled())
            report = validate_asset(object_dir, report_path=report_path)
        except (ExportError, ValidationError, FileNotFoundError) as exc:
            raise BackendError(f"physics validation failed: {exc}") from exc
        counts: dict[str, int] = {}
        for finding in report.get("findings") or []:
            key = str(finding.get("category"))
            counts[key] = counts.get(key, 0) + 1
        return {
            "asset_id": report.get("asset_id"),
            "passed": bool(report.get("passed")),
            "finding_counts": counts,
            "findings": report.get("findings") or [],
            "duration_s": report.get("duration_s"),
            "report": str(report_path),
        }

    # ------------------------------------------------------------------
    # look
    # ------------------------------------------------------------------
    @gpu_serialized
    def look(self, object_dir: str | Path, evidence_dir: str | Path,
             views: Sequence[str] | None = None) -> dict[str, Any]:
        import torch
        from PIL import Image

        from p2s.dsl.twin.render import rasterize
        from p2s.dsl.twin.scene import TwinProgram

        object_dir = Path(object_dir)
        evidence_dir = Path(evidence_dir)
        program = object_dir / "program.py"
        if not program.exists():
            raise BackendError("program.py missing")
        cameras_path = evidence_dir / "cameras.json"
        if not cameras_path.exists():
            cameras_path = object_dir / "cameras.json"
        if not cameras_path.exists():
            raise BackendError("cameras.json missing")
        cameras = _json_read(cameras_path)
        names = [v["name"] for v in cameras["views"]]
        wanted = [n for n in names if not views or n in views]
        view_list = [v for v in cameras["views"] if v["name"] in wanted]
        if not view_list:
            raise BackendError(f"requested views {list(views or [])} not in cameras")

        res = int(cameras.get("resolution", [768, 768])[0])
        twin = TwinProgram(program)
        scene = twin.evaluate()
        # nvdiffrast requires float32; programs without fitted tensors evaluate
        # in float64 (numeric constants), so cast geometry here.
        for link in scene.links:
            link.verts = link.verts.float()
            link.pose = link.pose.float()
        with torch.no_grad():
            out = rasterize(scene, view_list, resolution=res, device=self.device)

        look_dir = object_dir / "look"
        look_dir.mkdir(parents=True, exist_ok=True)
        images = []
        residuals: dict[str, float] = {}
        for index, view in enumerate(view_list):
            name = view["name"]
            alpha = out.alpha[0, index, ..., 0].detach().cpu().numpy()
            pred = alpha >= 0.5
            target = _load_mask(evidence_dir, name, (res, res))
            if target is not None:
                inter = np.logical_and(pred, target).sum()
                union = np.logical_or(pred, target).sum()
                residuals[name] = float(inter / union) if union else 0.0
            left = _input_panel(object_dir, evidence_dir, name, res, target)
            right = _render_panel(alpha, target, res)
            composite = Image.new("RGB", (res * 2, res))
            composite.paste(left, (0, 0))
            composite.paste(right, (res, 0))
            path = look_dir / f"{name}.png"
            composite.save(path)
            bounded = _bounded_png(path, 768)
            images.append({"name": name, "path": str(path), "data": bounded})
        return {"views": wanted, "iou": residuals, "images": images,
                "look_dir": str(look_dir)}

    # ------------------------------------------------------------------
    # measurement
    # ------------------------------------------------------------------
    @gpu_serialized
    def measure(self, object_dir: str | Path, evidence_dir: str | Path, *,
                prompt: str | None, how: str = "final",
                segment: bool = False, source_kind: str = "observed",
                measure_mode: str | None = None) -> dict[str, Any]:
        from p2s.perception.pipeline import default_checkpoints

        object_dir = Path(object_dir)
        evidence_dir = Path(evidence_dir)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        cameras_path = object_dir / "cameras.json"
        if not cameras_path.exists():
            cameras_path = evidence_dir / "cameras.json"
        if not cameras_path.exists():
            raise BackendError("cameras.json missing; cannot measure")
        cameras = _json_read(cameras_path)

        mask_dir = evidence_dir / "mask"
        depth_dir = evidence_dir / "depth"
        try:
            from p2s.perception.prompt_regen import prompt_regen_enabled
            p19_prompt_regen = prompt_regen_enabled()
        except Exception:
            p19_prompt_regen = False
        regen_dir = evidence_dir / "mask_regen"
        mask_missing = (not any(mask_dir.glob("*.npy"))
                        and not (p19_prompt_regen
                                 and any(regen_dir.glob("*.npy"))))
        need_segment = segment or (mask_missing and bool(prompt))
        need_depth = not any(depth_dir.glob("*.npy"))
        if need_segment:
            if not prompt:
                raise BackendError("measure: a segment prompt is required")
            self._segment(object_dir, evidence_dir, cameras, prompt, how)
        if need_depth:
            self._depth(object_dir, evidence_dir, cameras)

        masks = None
        mask_source = None
        if p19_prompt_regen and not need_segment:
            try:
                from p2s.perception.prompt_regen import resolve_masks
                resolved = resolve_masks(object_dir)
                masks = resolved["masks"]
                mask_source = resolved["mask_source"]
            except Exception:
                masks = None
        if masks is None:
            masks = {p.stem: np.load(p).astype(bool)
                     for p in sorted(mask_dir.glob("*.npy"))}
        depths = {p.stem: np.load(p).astype(np.float32)
                  for p in sorted(depth_dir.glob("*.npy"))}
        if not masks or not depths:
            raise BackendError("measure: no masks or no depth after perception")
        # Metric-depth alignment (Phase 2 A.5; Phase 4 adds per-view offsets and
        # annealed truncation).  Without alignment the carved boxes collapse.
        try:
            from p2s.perception.align import (align_scales_offsets,
                                              apply_depth_alignment)

            alignment = align_scales_offsets(depths, cameras["views"], masks)
            depths = apply_depth_alignment(depths, alignment)
        except Exception as exc:
            raise BackendError(
                f"measure: depth alignment failed: "
                f"{type(exc).__name__}: {exc}") from exc
        if self.desktop_refine:
            try:
                from p2s.perception.desktop_objects import (
                    refine_masks_with_color_seed)
                from p2s.measurement.color_seed import load_view_images

                images = load_view_images(object_dir, set(depths))
                refined = refine_masks_with_color_seed(
                    masks, images, depths)
                masks = refined["masks"]
                mask_dir = evidence_dir / "mask"
                mask_dir.mkdir(parents=True, exist_ok=True)
                for name, mask in masks.items():
                    np.save(mask_dir / f"{name}.npy",
                            np.asarray(mask, dtype=bool))
            except Exception as exc:
                print(f"[measure] desktop refine skipped: "
                      f"{type(exc).__name__}: {exc}", flush=True)
        carved = carve_bbox(masks, depths, cameras)
        association: dict[str, Any] | None = None
        if need_segment:
            # Freshly segmented views can disagree (the same text prompt may
            # select different instances).  Only views consistent with the
            # reference view's coarse box may contribute to the measurement.
            from p2s.measurement.association import (associate_measure,
                                                     mask_color_feature)

            features = {}
            try:
                from p2s.measurement.color_seed import load_view_images
                from PIL import Image as _Image

                images = load_view_images(object_dir, set(masks))
                for name, mask in masks.items():
                    if name not in images:
                        continue
                    image = images[name]
                    if not isinstance(image, np.ndarray):
                        image = np.asarray(image)
                    feature = mask_color_feature(image, mask)
                    if feature is not None:
                        features[name] = feature
            except Exception:
                features = {}
            from p2s.measurement.identity_binding import (
                bind_cross_view_identities, identity_binding_enabled)
            if identity_binding_enabled():
                # Phase 17 P1: cross-view 2-D identity binding precedes 3-D
                # lifting/carving; no reference-view prior is used.
                association = bind_cross_view_identities(
                    masks, depths, cameras, features=features or None,
                    instance_id=str(object_dir.name),
                    allow_single_view=True)
            else:
                association = associate_measure(
                    masks, depths, cameras, features=features or None,
                    allow_single_view=True)
            if not association.get("trusted"):
                raise BackendError(
                    "multi-view instance association untrusted: "
                    f"{association.get('reason')}")
            carved = dict(association["carving"])
            carved.update({
                "association": {
                    "reference_view": association.get("reference_view"),
                    "trusted_views": association["trusted_views"],
                    "untrusted_views": association["untrusted_views"],
                    "mode": association.get("mode", "multi_view"),
                },
            })
            if association.get("identity") is not None:
                from p2s.measurement.identity_binding import (
                    scene_identity_record)
                identity = dict(association["identity"])
                identity_file = object_dir / "identity_binding.json"
                identity_file.write_text(
                    json.dumps({"stage": "phase17_identity_binding",
                                "instances": {str(object_dir.name): identity}},
                               indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
                carved["identity_binding"] = {
                    k: identity.get(k) for k in (
                        "views", "masks", "binding_score",
                        "untrusted_reason", "untrusted_binding",
                        "untrusted_measurement",
                        "measurement_loss_fraction")}
                scene_dir = object_dir.parent.parent / "scene"
                if scene_dir.is_dir():
                    scene_identity_path = scene_dir / "identity_binding.json"
                    try:
                        existing = json.loads(scene_identity_path.read_text(
                            encoding="utf-8")) if scene_identity_path.exists() else {}
                    except (OSError, ValueError):
                        existing = {}
                    instances = dict(existing.get("instances") or {})
                    instances[str(object_dir.name)] = identity
                    scene_identity_path.write_text(
                        json.dumps(scene_identity_record(instances), indent=2,
                                   ensure_ascii=False) + "\n",
                        encoding="utf-8")
        sources = {
            "kind": source_kind,
            "method": ("multi_view_instance_association" if association is not None
                       else "depth_carving_voxel_vote"),
            "mask": ("ground_truth" if source_kind == "ground_truth"
                     else ("perceived:sam3" if need_segment or how != "final" else "provided")),
            "depth": ("ground_truth" if source_kind == "ground_truth"
                      else ("perceived:moge" if need_depth else "provided")),
        }
        confidence = _confidence_from_carving(carved)
        if association is not None and association.get("mode") == "single_view":
            # Graded degradation stage 2: single-view high-confidence mask.
            # Not the last resort, but recheck-eligible (never silently final).
            confidence["kind"] = "low"
            confidence["degraded_reason"] = association.get("degraded_reason")
            confidence["remeasure_queued"] = True
        if confidence.get("kind") in ("low", "untrusted"):
            confidence["remeasure_queued"] = True
        facts = make_facts(str(object_dir.name), bbox=carved["bbox"], source=sources,
                           views=carved["views_used"],
                           notes=[f"voxel={carved['voxel_m']}m",
                                  f"support>={carved['min_support']}",
                                  f"untrusted={carved.get('untrusted')}"],
                           confidence=confidence,
                           extra={"carving": carved})
        if mask_source is not None:
            facts["mask_source"] = mask_source
        write_facts(object_dir / "facts.json", facts)
        if measure_mode:
            # Phase 16 P4: dispatch the declared measure mode.
            try:
                from p2s.measurement.measure_modes import (
                    measure_modes_enabled, measure_with_mode,
                    normalize_measure_mode)
                if measure_modes_enabled():
                    mode_result = measure_with_mode(
                        object_dir, normalize_measure_mode(measure_mode),
                        apply=True)
                    facts["measure_mode"] = normalize_measure_mode(measure_mode)
                    facts["measure_mode_result"] = mode_result
                    write_facts(object_dir / "facts.json", facts)
            except Exception as exc:
                facts["measure_mode_error"] = f"{type(exc).__name__}: {exc}"
        return facts

    def _segment(self, object_dir: Path, evidence_dir: Path,
                 cameras: Mapping[str, Any], prompt: str, how: str) -> None:
        from p2s.perception.pipeline import default_checkpoints
        from p2s.perception.workers import run_sam3

        sam_checkpoint, _ = default_checkpoints()
        if not Path(sam_checkpoint).exists():
            raise BackendError(f"SAM 3 checkpoint missing: {sam_checkpoint}")
        views = []
        for view in cameras["views"]:
            name = view["name"]
            image = _observation_path(object_dir, name)
            if image is None:
                raise BackendError(f"observation image missing for view {name!r}")
            views.append({
                "name": name, "image": str(image),
                "object_prompt": prompt,
                "combined": how == "combined",
                "box_prompt": None,
                "part_prompts": {}, "part_boxes": {},
            })
        tmp = evidence_dir / ".sam3"
        if tmp.exists():
            shutil.rmtree(tmp)
        run_sam3({
            "checkpoint": str(sam_checkpoint),
            "out": str(tmp), "device": self.device,
            "confidence": 0.5, "views": views,
        })
        mask_dir = evidence_dir / "mask"
        mask_dir.mkdir(parents=True, exist_ok=True)
        for view in views:
            name = view["name"]
            candidates = [tmp / name / "object_combined.npy",
                          tmp / name / "object.npy",
                          tmp / name / "object_text.npy"]
            source = next((p for p in candidates if p.exists()), None)
            if source is None:
                raise BackendError(f"SAM 3 produced no mask for view {name!r}")
            np.save(mask_dir / f"{name}.npy", np.load(source).astype(bool))
        shutil.rmtree(tmp, ignore_errors=True)

    def _depth(self, object_dir: Path, evidence_dir: Path,
               cameras: Mapping[str, Any]) -> None:
        from p2s.perception.pipeline import default_checkpoints
        from p2s.perception.workers import run_moge

        _, moge_checkpoint = default_checkpoints()
        if not Path(moge_checkpoint).exists():
            raise BackendError(f"MoGe checkpoint missing: {moge_checkpoint}")
        views = []
        for view in cameras["views"]:
            name = view["name"]
            image = _observation_path(object_dir, name)
            if image is None:
                raise BackendError(f"observation image missing for view {name!r}")
            k = np.asarray(view["K"], dtype=float)
            width = int(np.asarray(view.get("image_size") or cameras["resolution"])[0])
            fov_x = float(np.degrees(2.0 * np.arctan(width / (2.0 * k[0, 0]))))
            views.append({"name": name, "image": str(image), "fov_x_deg": fov_x})
        tmp = evidence_dir / ".moge"
        if tmp.exists():
            shutil.rmtree(tmp)
        run_moge({"checkpoint": str(moge_checkpoint), "out": str(tmp),
                  "device": self.device, "views": views})
        depth_dir = evidence_dir / "depth"
        depth_dir.mkdir(parents=True, exist_ok=True)
        for view in views:
            source = tmp / "depth" / f"{view['name']}.npy"
            if not source.exists():
                raise BackendError(f"MoGe produced no depth for {view['name']!r}")
            np.save(depth_dir / source.name, np.load(source).astype(np.float32))
        shutil.rmtree(tmp, ignore_errors=True)

    # ------------------------------------------------------------------
    # scene
    # ------------------------------------------------------------------
    @gpu_serialized
    def measure_region(self, object_dir: str | Path, evidence_dir: str | Path, *,
                       source_kind: str = "inferred") -> dict[str, Any]:
        """Fixture-specific fallback: a metric box from depth in the cropped views.

        Used when SAM 3 cannot segment a fixture reliably.  The observations are
        already cropped to the planner region; per-view depth is scale-aligned
        with `align_scales`, near surfaces are kept, and a robust AABB is formed.
        """
        object_dir = Path(object_dir)
        evidence_dir = Path(evidence_dir)
        cameras_path = object_dir / "cameras.json"
        if not cameras_path.exists():
            cameras_path = evidence_dir / "cameras.json"
        if not cameras_path.exists():
            raise BackendError("cameras.json missing; cannot measure the region")
        cameras = _json_read(cameras_path)
        depth_dir = evidence_dir / "depth"
        if not any(depth_dir.glob("*.npy")):
            self._depth(object_dir, evidence_dir, cameras)
        depths = {p.stem: np.load(p).astype(np.float32)
                  for p in sorted(depth_dir.glob("*.npy"))}
        if not depths:
            raise BackendError("no depth available for the region measurement")
        masks = {name: np.isfinite(depth) & (depth > 0.1)
                 for name, depth in depths.items()}
        try:
            from p2s.perception.align import align_scales

            alignment = align_scales(depths, cameras["views"], masks)
            scales = alignment.get("scales") or {}
            depths = {name: (depth * float(scales.get(name, 1.0))).astype(np.float32)
                      for name, depth in depths.items()}
        except Exception as exc:
            print(f"[measure_region] scale alignment skipped: "
                  f"{type(exc).__name__}: {exc}", flush=True)
        from p2s.measurement.carving import _view_lookup, backproject_view

        lookup = _view_lookup(cameras)
        points = []
        views_used = []
        for name, depth in depths.items():
            if name not in lookup:
                continue
            valid = np.isfinite(depth) & (depth > 0.1)
            if not valid.any():
                continue
            # Keep the nearest surfaces (the fixture front); the wall behind is
            # farther and would inflate the box.
            cutoff = float(np.percentile(depth[valid], 80))
            mask = valid & (depth <= cutoff)
            pts = backproject_view(mask, depth, lookup[name])
            if len(pts) == 0:
                continue
            # Discard floor/ceiling outliers; retain the room-height band.
            keep = (pts[:, 2] > -0.05) & (pts[:, 2] < 3.0)
            pts = pts[keep]
            if len(pts) >= 10:
                points.append(pts)
                views_used.append(name)
        if not points:
            raise BackendError("no usable depth points for the region measurement")
        all_points = np.concatenate(points, axis=0)
        from p2s.measurement.regions import (cluster_box,
                                             cluster_region_points,
                                             order_clusters)
        from p2s.measurement.fixture_priors import constrain_box

        clusters = cluster_region_points(all_points)
        if not clusters:
            raise BackendError("no 3D component in the region depth points")
        ordered = order_clusters(clusters, cameras, cameras.get("resolution"))
        category = _object_category(object_dir)
        bbox = None
        constrained = None
        cap_reason = None
        diagnostics = []
        for cluster in ordered:
            candidate = cluster_box(cluster)
            result = constrain_box(category, candidate)
            diagnostics.append({"raw_size": candidate["size"],
                                "reasons": result["reasons"],
                                "clipped": result["clipped"],
                                "untrusted": result["untrusted"]})
            if not result["untrusted"]:
                constrained = result
                bbox = result["bbox"]
                break
            cap_reason = "; ".join(result["reasons"])
        if bbox is None:
            raise BackendError(
                f"depth-region box rejected by fixture prior: {cap_reason}")
        facts = make_facts(str(object_dir.name), bbox=bbox,
                           source={"kind": source_kind,
                                   "method": "depth_region_cluster"},
                           views=views_used,
                           notes=["fixture fallback: no reliable SAM3 instance mask",
                                  "near-surface percentile 80",
                                  f"3D components={len(clusters)}, "
                                  "chosen by crop-centre distance",
                                  "box percentile 2/98 within the component",
                                  f"category={category!r}",
                                  f"prior_matched={constrained['prior']['matched']}",
                                  f"clipped={constrained['clipped']}"]
                                 + list(constrained["reasons"]),
                           confidence={"kind": "low",
                                       "untrusted": bool(constrained["untrusted"]),
                                       "method": "depth_region_cluster",
                                       "reason": "no instance mask; depth region fallback",
                                       "remeasure_queued": True,
                                       "prior": constrained["prior"]},
                           extra={"prior": constrained["prior"],
                                  "clipped": bool(constrained["clipped"]),
                                  "candidates_checked": diagnostics})
        write_facts(object_dir / "facts.json", facts)
        return facts

    @gpu_serialized
    def measure_free_object(self, object_dir: str | Path,
                            evidence_dir: str | Path, *,
                            color: tuple[float, float, float],
                            source_kind: str = "inferred") -> dict[str, Any]:
        """Colour-seeded measurement for the two synthetic free objects.

        SAM 3 returns no usable instance mask for the small counter objects.
        Their render colour is a fixed prior; colour masks restricted to small
        components are associated across views and carved on the normal path.
        A single-view fallback is used when fewer than two views agree.
        """
        from p2s.measurement.carving import _view_lookup, carve_bbox
        from p2s.measurement.color_seed import (MAX_FREE_EXTENT_M,
                                                color_seed_masks,
                                                load_view_images)

        object_dir = Path(object_dir)
        evidence_dir = Path(evidence_dir)
        cameras_path = object_dir / "cameras.json"
        if not cameras_path.exists():
            cameras_path = evidence_dir / "cameras.json"
        if not cameras_path.exists():
            raise BackendError("cameras.json missing; cannot measure the free object")
        cameras = _json_read(cameras_path)
        depth_dir = evidence_dir / "depth"
        if not any(depth_dir.glob("*.npy")):
            self._depth(object_dir, evidence_dir, cameras)
        depths = {p.stem: np.load(p).astype(np.float32)
                  for p in sorted(depth_dir.glob("*.npy"))}
        if not depths:
            raise BackendError("no depth available for the free-object measurement")
        valid = {name: np.isfinite(depth) & (depth > 0.1)
                 for name, depth in depths.items()}
        try:
            from p2s.perception.align import align_scales

            alignment = align_scales(depths, cameras["views"], valid)
            scales = alignment.get("scales") or {}
            depths = {name: (depth * float(scales.get(name, 1.0))).astype(np.float32)
                      for name, depth in depths.items()}
        except Exception as exc:
            print(f"[measure_free_object] scale alignment skipped: "
                  f"{type(exc).__name__}: {exc}", flush=True)
        images = load_view_images(object_dir, set(depths))
        lookup = _view_lookup(cameras)
        masks = color_seed_masks(images, depths, lookup, color)
        if not masks or sum(int(mask.sum()) for mask in masks.values()) < 50:
            raise BackendError("colour seed produced too few pixels")
        from p2s.measurement.association import associate_measure

        association = associate_measure(masks, depths, cameras)
        method = "color_seed_association"
        if association.get("trusted"):
            carved = dict(association["carving"])
            carved["association"] = {
                "reference_view": association["reference_view"],
                "trusted_views": association["trusted_views"],
                "untrusted_views": association["untrusted_views"],
            }
        else:
            # Deterministic single-view fallback: the colour component with the
            # most support in the view that sees the object best.
            name = max(masks, key=lambda key: int(masks[key].sum()))
            carved = carve_bbox({name: masks[name]}, depths, cameras)
            carved["association"] = {
                "reference_view": name,
                "trusted_views": [name],
                "untrusted_views": sorted(set(depths) - {name}),
                "fallback": "single_view",
            }
            method = "color_seed_single_view"
        bbox = carved["bbox"]
        extent = max(float(v) for v in bbox["size"])
        if not (0.005 <= extent <= MAX_FREE_EXTENT_M):
            raise BackendError(
                f"colour-seeded free-object box implausible: extent={extent:.3f} m")
        facts = make_facts(
            str(object_dir.name), bbox=bbox,
            source={"kind": source_kind, "method": method},
            views=carved.get("views_used") or sorted(masks),
            notes=[f"colour seed RGB={tuple(round(float(v), 3) for v in color)}",
                   f"views with colour mask={len(masks)}",
                   f"association={carved['association']}"],
            confidence=_confidence_from_carving(carved),
            extra={"carving": carved})
        write_facts(object_dir / "facts.json", facts)
        return facts

    def scene_planes(self, scene_dir: str | Path) -> dict[str, Any]:
        scene_dir = Path(scene_dir)
        evidence_dir = scene_dir / "evidence" if (scene_dir / "evidence").exists() else scene_dir
        cameras_path = evidence_dir / "cameras.json"
        if not cameras_path.exists():
            cameras_path = scene_dir / "cameras.json"
        if not cameras_path.exists():
            raise BackendError("scene cameras.json missing")
        cameras = _json_read(cameras_path)
        depth_dir = evidence_dir / "depth"
        depths = {p.stem: np.load(p).astype(np.float32)
                  for p in sorted(depth_dir.glob("*.npy"))}
        if not depths:
            raise BackendError("scene depth missing; run perception first")
        mask_dir = evidence_dir / "mask"
        masks = {p.stem: np.load(p).astype(bool)
                 for p in sorted(mask_dir.glob("*.npy"))} if mask_dir.exists() else None
        result = fit_planes(depths, cameras, masks=masks)
        _json_write(scene_dir / "planes.json", result)
        return result

    def integrate(self, run_dir: str | Path,
                  poses: Mapping[str, Any] | None = None) -> dict[str, Any]:
        from p2s.scene.assembly import integrate as integrate_scene

        return integrate_scene(run_dir, poses=poses)

    def export_scene(self, run_dir: str | Path,
                     poses: Mapping[str, Any] | None = None) -> dict[str, Any]:
        from p2s.scene.assembly import export_scene as export_scene_mjcf

        return export_scene_mjcf(run_dir, poses=poses)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _fit_summary(result: Mapping[str, Any]) -> dict[str, Any]:
    identifiable = result.get("identifiable") or {}
    unidentifiable = [name for name, info in identifiable.items()
                      if isinstance(info, Mapping) and not info.get("identifiable")]
    return {
        "parameters": result.get("parameters"),
        "pose": result.get("pose"),
        "framed_iou": result.get("framed_iou"),
        "mean_iou": result.get("mean_iou"),
        "iou_per_view": result.get("iou_per_view"),
        "admitted": result.get("admitted"),
        "rejection_reasons": result.get("rejection_reasons") or [],
        "unidentifiable": unidentifiable,
        "duration_s": result.get("duration_s"),
        "timings": result.get("timings"),
    }


def _twin_aabb(object_dir: Path) -> dict[str, list[float]] | None:
    twin_dir = object_dir / "meshes" / "twin"
    if not twin_dir.is_dir():
        return None
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    for path in sorted(twin_dir.glob("*.npz")):
        data = np.load(path)
        vertices = data["vertices"] if "vertices" in data else None
        if vertices is None or len(vertices) == 0:
            continue
        lo = np.minimum(lo, vertices.min(axis=0))
        hi = np.maximum(hi, vertices.max(axis=0))
    if not np.all(np.isfinite(lo)):
        return None
    return {"min": lo.tolist(), "max": hi.tolist(), "size": (hi - lo).tolist()}


def _observation_path(object_dir: Path, view: str) -> Path | None:
    for sub in ("observations", "rgb", "images"):
        for suffix in (".png", ".jpg", ".jpeg"):
            candidate = object_dir / sub / f"{view}{suffix}"
            if candidate.exists():
                return candidate
    return None


def _load_mask(evidence_dir: Path, view: str, shape: tuple[int, int]) -> np.ndarray | None:
    mask_dir = evidence_dir / "mask"
    path = mask_dir / f"{view}.npy"
    if path.exists():
        mask = np.load(path).astype(bool)
        if mask.shape == shape:
            return mask
        from PIL import Image

        image = Image.fromarray(mask.astype(np.uint8) * 255).resize(
            (shape[1], shape[0]), Image.NEAREST)
        return np.asarray(image) > 0
    for suffix in (".png", ".jpg"):
        candidate = mask_dir / f"{view}{suffix}"
        if candidate.exists():
            from PIL import Image

            image = Image.open(candidate).convert("L").resize((shape[1], shape[0]),
                                                              Image.NEAREST)
            return np.asarray(image) > 0
    return None


def _input_panel(object_dir: Path, evidence_dir: Path, view: str, res: int,
                 target: np.ndarray | None):
    from PIL import Image

    image = _observation_path(object_dir, view)
    if image is not None:
        return Image.open(image).convert("RGB").resize((res, res))
    if target is not None:
        return Image.fromarray((target.astype(np.uint8) * 255)).convert("RGB")
    return Image.new("RGB", (res, res), (32, 32, 32))


def _render_panel(alpha: np.ndarray, target: np.ndarray | None, res: int):
    from PIL import Image

    gray = (np.clip(alpha, 0.0, 1.0) * 255.0).astype(np.uint8)
    rgb = np.stack([gray, gray, gray], axis=-1)
    if target is not None:
        edge = target ^ _erode(target)
        rgb[edge] = (255, 60, 60)
    return Image.fromarray(rgb)


def _erode(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    out[1:, :] &= mask[:-1, :]
    out[:-1, :] &= mask[1:, :]
    out[:, 1:] &= mask[:, :-1]
    out[:, :-1] &= mask[:, 1:]
    return out


def _bounded_png(path: Path, long_edge: int) -> bytes:
    from io import BytesIO

    from PIL import Image

    image = Image.open(path).convert("RGB")
    if max(image.size) > long_edge:
        ratio = long_edge / max(image.size)
        image = image.resize((max(1, int(image.width * ratio)),
                              max(1, int(image.height * ratio))))
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def default_backend() -> RealBackend:
    return RealBackend()
