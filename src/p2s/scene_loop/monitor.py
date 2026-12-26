"""Scene repair-loop monitor (Phase 4 P3, paper A.2.3 simplified).

Runs inside the coordinator's existing <=3-round integrate/export loop:

  * frame check: rendered vs observed depth, overall and per object;
  * regression: a round that makes a view worse than the accepted state;
  * attribution: revert changed objects whose rollback explains the regression;
  * issue ledger + per-object inbox;
  * inventory check (measured list vs built list);
  * part-level audit fix list (report only).

Every check is best-effort: missing cameras, depth or rendering support degrades
to a skip entry instead of breaking the coordinator.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from p2s.scene_loop import attribution
from p2s.scene_loop.audit import audit
from p2s.scene_loop.inventory import inventory_check
from p2s.scene_loop.issues import IssueLedger, write_inbox
from p2s.scene_loop.render import (object_pixel_maps, regression_summary,
                                   render_scene)

FRAME_DEGRADE_ABS_M = 0.02      # 2 cm
FRAME_DEGRADE_REL = 0.08        # 8%
OBJECT_DEGRADE_M = 0.02
MAX_OPEN_ROUNDS = 2


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def observed_depth_dir(scene_input: Path) -> Path | None:
    for name in ("depth", "depth_raw", "depth_moge"):
        candidate = scene_input / name
        if candidate.is_dir() and any(candidate.glob("*.npy")):
            return candidate
    return None


def load_observed_depth(directory: Path | None,
                        views: Mapping[str, Any]) -> dict[str, Any]:
    import numpy as np

    if directory is None:
        return {}
    out = {}
    for name in views:
        path = directory / f"{name}.npy"
        if path.exists():
            out[str(name)] = np.load(path).astype(np.float32)
    return out


def view_residuals(rendered: Mapping[str, Any],
                   observed: Mapping[str, Any]) -> dict[str, float]:
    from p2s.scene_loop.render import median_abs_residual, valid_depth

    out = {}
    for name, depth in rendered.items():
        if name not in observed:
            continue
        value = median_abs_residual(depth, observed[name], valid_depth(depth))
        if value is not None:
            out[name] = value
    return out


def degraded_views(current: Mapping[str, float],
                   accepted: Mapping[str, float]) -> list[str]:
    out = []
    for name, value in current.items():
        before = accepted.get(name)
        if before is None:
            continue
        if (value > before + FRAME_DEGRADE_ABS_M
                and value > before * (1.0 + FRAME_DEGRADE_REL)):
            out.append(name)
    return sorted(out)


class SceneLoopMonitor:
    def __init__(self, run_dir: str | Path, cameras_path: str | Path | None,
                 *, scene_input_dir: str | Path | None = None,
                 plan_path: str | Path | None = None,
                 enabled: bool = True) -> None:
        self.run_dir = Path(run_dir)
        self.cameras_path = Path(cameras_path) if cameras_path else None
        self.scene_input = Path(scene_input_dir) if scene_input_dir else None
        self.plan_path = Path(plan_path) if plan_path else None
        self.enabled = enabled and self.cameras_path is not None
        self.ledger = IssueLedger(self.run_dir / "scene" / "issues.json",
                                  round_index=0)
        self.accepted_render: dict[str, Any] | None = None
        self.accepted_masks: dict[str, Any] | None = None
        self.accepted_rgb: dict[str, Any] = {}
        self.accepted_observed_residual: dict[str, float] = {}
        self.observed = self._load_observed()
        self.last_summary: dict[str, Any] = {}
        # Phase 16 P3: residual history for the two-consecutive-rounds camera
        # check and the last untrusted view set.
        self._residual_history: list[dict[str, float]] = []
        self.untrusted_views: list[str] = []

    # ------------------------------------------------------------------
    def _load_observed(self) -> dict[str, Any]:
        if self.scene_input is None:
            return {}
        directory = observed_depth_dir(self.scene_input)
        cameras = _read_json(self.cameras_path) if self.cameras_path else None
        if directory is None or not cameras:
            return {}
        names = [str(view["name"]) for view in cameras.get("views") or []]
        return load_observed_depth(directory, {name: None for name in names})

    def _render(self, modes: tuple[str, ...] = ("depth", "segmentation")
                ) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        try:
            return render_scene(self.run_dir, self.cameras_path, modes=modes)
        except Exception as exc:
            self.last_summary.setdefault("skipped", []).append(
                f"render: {type(exc).__name__}: {exc}")
            return None

    def _object_masks(self, render: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
        import mujoco

        model = mujoco.MjModel.from_xml_path(
            str(self.run_dir / "scene" / "scene.xml"))
        return {
            view: object_pixel_maps(model, segmentation).get("objects") or {}
            for view, segmentation in (render.get("segmentation") or {}).items()
        }

    def before_round(self, round_index: int) -> None:
        self.ledger.tick(round_index, max_open_rounds=MAX_OPEN_ROUNDS)

    # ------------------------------------------------------------------
    def after_export(self, round_index: int) -> dict[str, Any]:
        """Run every check after one integrate/export round."""
        self.ledger.round = int(round_index)
        summary: dict[str, Any] = {
            "round": int(round_index),
            "frame_check": {},
            "regression": {},
            "inventory": {},
            "audit": {},
            "rollbacks": [],
            "implicated_objects": [],
            "ok": True,
            "skipped": [],
        }
        if not self.enabled:
            summary["skipped"].append("monitor disabled or no cameras")
            self.last_summary = summary
            return summary

        # 1. Inventory: measured list vs built list.
        try:
            inventory = inventory_check(self.run_dir)
            summary["inventory"] = {
                "measured_count": inventory["measured_count"],
                "built_count": inventory["built_count"],
                "missing": inventory["missing"],
                "extra": inventory["extra"],
                "footprint_mismatches": inventory["footprint_mismatches"],
            }
            for entry in inventory["missing"]:
                issue = self.ledger.open(
                    "missing_entity", entry["object_id"],
                    detail={"extent_m": entry.get("longest_extent_m")})
                object_dir = self.run_dir / "objects" / entry["object_id"]
                if object_dir.is_dir():
                    write_inbox(object_dir, issue, {})
            missing_ids = {entry["object_id"] for entry in inventory["missing"]}
            for issue in self.ledger.open_issues():
                if (issue["kind"] == "missing_entity"
                        and issue["object_id"] not in missing_ids):
                    self.ledger.close(issue["id"], note="entity present again")
            if inventory["missing"]:
                summary["ok"] = False
        except Exception as exc:
            summary["skipped"].append(f"inventory: {type(exc).__name__}: {exc}")

        # 2. Render once; reuse for frame check and regression.
        current = self._render()
        if current is None:
            self.last_summary = summary
            return summary
        masks = self._object_masks(current)

        # 3. Frame check against observed depth.
        raw_residual = view_residuals(current.get("depth") or {}, self.observed)
        summary["frame_check"] = {"residual_m": raw_residual}
        try:
            from p2s.scene_loop.issue_discovery import camera_check_enabled
            if camera_check_enabled() and self.scene_input is not None:
                from p2s.scene_loop.issue_discovery import camera_check
                camera_report = camera_check(
                    self.run_dir, self.scene_input,
                    residual_history=self._residual_history, apply=True)
                self.untrusted_views = list(
                    camera_report.get("untrusted_views") or [])
                self._residual_history = list(
                    camera_report.get("residual_history") or [])
                summary["camera_check"] = {
                    "untrusted_views": self.untrusted_views,
                    "camera_issue_views": camera_report.get(
                        "camera_issue_views"),
                    "floor_wall_untrusted_views": camera_report.get(
                        "floor_wall_untrusted_views"),
                    "scene_median_m": camera_report.get("scene_median_m"),
                }
                for view in camera_report.get("camera_issue_views") or []:
                    issue = self.ledger.open(
                        "camera_problem", None, views=[view],
                        detail={"owner": "camera",
                                "residual_m": raw_residual.get(view),
                                "scene_median_m": camera_report.get(
                                    "scene_median_m")})
                    issue["owner"] = "camera"
                self.ledger.save()
        except Exception as exc:
            summary["skipped"].append(
                f"camera_check: {type(exc).__name__}: {exc}")
        untrusted = set(self.untrusted_views)
        observed_residual = {name: value for name, value in raw_residual.items()
                             if name not in untrusted}
        summary["frame_check"] = {
            "residual_m": observed_residual,
            "raw_residual_m": raw_residual,
            "untrusted_views": sorted(untrusted),
            "excluded_from_frame_check": sorted(
                set(raw_residual) - set(observed_residual)),
        }
        if self.accepted_observed_residual and observed_residual:
            bad_views = degraded_views(observed_residual,
                                       self.accepted_observed_residual)
            summary["frame_check"]["degraded_views"] = bad_views
            for view in bad_views:
                self.ledger.open("frame_regression", None, views=[view],
                                 detail={"residual_m": observed_residual[view],
                                         "accepted_m":
                                         self.accepted_observed_residual[view]})
            if bad_views:
                summary["ok"] = False
        # Phase 16 P3: escapes -> room issues with owner=room.
        try:
            from p2s.scene_loop.issue_discovery import (escape_check,
                                                       escapes_enabled)
            if escapes_enabled() and self.scene_input is not None:
                escape_report = escape_check(self.run_dir, self.scene_input)
                summary["escapes"] = {
                    "ok": escape_report.get("ok"),
                    "n_issues": len(escape_report.get("issues") or []),
                    "views": [i.get("view") for i in
                              escape_report.get("issues") or []],
                }
                for issue in escape_report.get("issues") or []:
                    entry = self.ledger.open(
                        "room_escape", None, views=[issue["view"]],
                        detail={"owner": "room",
                                "center": issue.get("center"),
                                "n_pixels": issue.get("n_pixels"),
                                "depth_agreement_m": issue.get(
                                    "depth_agreement_m"),
                                "fix_status": issue.get("fix_status")})
                    entry["owner"] = "room"
                self.ledger.save()
        except Exception as exc:
            summary["skipped"].append(f"escapes: {type(exc).__name__}: {exc}")

        # 4. Regression against the accepted render.
        if self.accepted_render is not None:
            regression = regression_summary(
                current, self.accepted_render, masks,
                threshold_m=OBJECT_DEGRADE_M)
            summary["regression"] = regression
            implicated = regression.get("implicated") or {}
            summary["implicated_objects"] = sorted(implicated)
            if implicated:
                summary["ok"] = False
                for object_id, views in implicated.items():
                    self.ledger.open("regression", object_id,
                                     views=views.keys(), status="regression",
                                     detail={"max_delta_m": max(views.values())})
                self._attribute_and_rollback(implicated, summary)
        else:
            # First accepted state: snapshot artifacts and accepted render.
            attribution.snapshot_accepted(self.run_dir)
            self.accepted_render = current
            self.accepted_masks = masks
            self.accepted_observed_residual = observed_residual  # trusted only
            rgb_render = self._render(modes=("rgb",))
            self.accepted_rgb = dict((rgb_render or {}).get("rgb") or {})

        # 5. Part audit (report only).
        try:
            audit_result = audit(self.run_dir, self.cameras_path,
                                 plan_path=self.plan_path,
                                 scene_input=(self.scene_input
                                              if self.scene_input is not None
                                              else None))
            summary["audit"] = {"top": audit_result.get("top") or [],
                                "entries_total": audit_result.get("entries_total"),
                                "silhouette_issues": len(
                                    audit_result.get("silhouette_issues") or []),
                                "edge_reading_issues": len(
                                    audit_result.get("edge_reading_issues") or [])}
            for entry in (audit_result.get("top") or [])[:8]:
                if entry.get("action") in ("fit_constant", "rewrite_construct",
                                           "declare_missing_control"):
                    self.ledger.open(
                        "part_disagreement", entry["object_id"],
                        views=[entry["view"]],
                        detail={"link": entry["link"], "iou": entry["iou"],
                                "action": entry["action"]})
            for entry in audit_result.get("silhouette_issues") or []:
                self.ledger.open(
                    "silhouette_audit", entry.get("object_id"),
                    views=entry.get("views") or [],
                    detail={"width_axis": entry.get("width_axis"),
                            "per_view": entry.get("per_view")})
            for entry in audit_result.get("edge_reading_issues") or []:
                self.ledger.open(
                    "edge_reading", entry.get("object_id"),
                    views=entry.get("views") or [],
                    detail={"side": entry.get("side"),
                            "rays": entry.get("rays"),
                            "checked": entry.get("checked"),
                            "face_offset_m": entry.get("face_offset_m"),
                            "intersection_max_residual_m":
                                entry.get("intersection_max_residual_m")})
        except Exception as exc:
            summary["skipped"].append(f"audit: {type(exc).__name__}: {exc}")

        _write_json(self.run_dir / "scene" / "frame_check.json", summary)
        self.last_summary = summary
        return summary

    # ------------------------------------------------------------------
    def _attribute_and_rollback(self, implicated: Mapping[str, Any],
                                summary: dict[str, Any]) -> None:
        import shutil

        candidates = attribution.changed_objects(self.run_dir)
        scores = attribution.regression_scores(implicated,
                                               threshold_m=OBJECT_DEGRADE_M)
        candidates = [object_id for object_id in candidates if object_id in scores]
        if not candidates:
            return
        before = attribution.degradation_count(implicated)
        before_views = {view for views in implicated.values() for view in views}
        accepted: list[str] = []
        rejected: list[str] = []

        def evaluate(object_id: str) -> dict[str, Any]:
            object_dir = self.run_dir / "objects" / object_id
            regressed = object_dir / "_regressed"
            if regressed.exists():
                shutil.rmtree(regressed)
            regressed.mkdir(parents=True)
            for name in attribution.SNAPSHOT_FILES:
                source = object_dir / name
                if source.exists():
                    shutil.copy2(source, regressed / name)
            attribution.rollback(self.run_dir, object_id)
            try:
                from p2s.scene.assembly import export_scene

                export_scene(self.run_dir)
                after_render = self._render()
                if after_render is None:
                    return {"degradation": before, "new_views": 1}
                after_masks = self._object_masks(after_render)
                after_regression = regression_summary(
                    after_render, self.accepted_render, after_masks,
                    threshold_m=OBJECT_DEGRADE_M)
                after_implicated = after_regression.get("implicated") or {}
                after_views = {view for views in after_implicated.values()
                               for view in views}
                return {
                    "degradation": attribution.degradation_count(
                        after_implicated),
                    "new_views": len(after_views - before_views),
                }
            except Exception:
                return {"degradation": before, "new_views": 1}

        def restore_regressed(object_id: str) -> None:
            object_dir = self.run_dir / "objects" / object_id
            regressed = object_dir / "_regressed"
            if regressed.is_dir():
                for source in regressed.iterdir():
                    if source.is_file():
                        shutil.copy2(source, object_dir / source.name)
                shutil.rmtree(regressed)

        for object_id in sorted(candidates, key=lambda name: scores[name],
                                reverse=True):
            result = evaluate(object_id)
            after = int(result["degradation"])
            removed = (before - after) / before if before else 0.0
            if removed >= 0.5 and int(result.get("new_views", 0)) == 0:
                accepted.append(object_id)
                before = after
                regressed = self.run_dir / "objects" / object_id / "_regressed"
                if regressed.exists():
                    shutil.rmtree(regressed)
                self._write_regression_inbox(object_id, implicated)
            else:
                rejected.append(object_id)
                restore_regressed(object_id)
        try:
            from p2s.scene.assembly import export_scene

            export_scene(self.run_dir)
        except Exception as exc:
            summary["skipped"].append(
                f"re-export after rollback: {type(exc).__name__}: {exc}")
        summary["rollbacks"] = [{"object_id": object_id}
                                for object_id in accepted]
        summary["rejected_rollbacks"] = rejected
        if accepted:
            summary["implicated_objects"] = [
                object_id for object_id in summary.get("implicated_objects", [])
                if object_id not in accepted]

    def _write_regression_inbox(self, object_id: str,
                                implicated: Mapping[str, Any]) -> None:
        views = list(implicated.get(object_id) or {})
        if not views:
            return
        images: dict[str, bytes] = {}
        observation_root = None
        if self.scene_input is not None:
            for name in ("rgb", "observations", "images"):
                if (self.scene_input / name).is_dir():
                    observation_root = self.scene_input / name
                    break
        if observation_root is not None:
            path = observation_root / f"{views[0]}.png"
            if path.exists():
                images["observation"] = path.read_bytes()
        accepted_view = self.accepted_rgb.get(views[0])
        if accepted_view is not None and hasattr(accepted_view, "astype"):
            images["accepted"] = attribution.png_bytes(accepted_view)
        try:
            rgb = render_scene(self.run_dir, self.cameras_path,
                               views=[views[0]], modes=("rgb",))
            if rgb.get("rgb"):
                images["regressed"] = attribution.png_bytes(
                    next(iter(rgb["rgb"].values())))
        except Exception:
            pass
        images = {name: data for name, data in images.items() if data}
        issue = self.ledger.open("regression", object_id, views=views,
                                 status="regression")
        write_inbox(self.run_dir / "objects" / object_id, issue, images)
