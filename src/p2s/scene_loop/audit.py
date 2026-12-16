"""Part-level audit fix list (Phase 4 P3, paper C.2).

For every measured part mask (SAM 3 part masks stored per object) the rendered
scene is compared part by part: ``score = mask_area * (1 - IoU)``.  The top
entries carry an action suggestion.  Audit only reports; it never edits a
program.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from p2s.scene_loop.render import object_pixel_maps, render_scene

DEFAULT_MAX_ENTRIES = 8


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def crop_box(region: Any, width: int, height: int
             ) -> tuple[int, int, int, int] | None:
    """The coordinator's crop for one object region (kept in one place)."""
    if isinstance(region, str) and region in ("tl", "tr", "bl", "br", "full"):
        half_w, half_h = width // 2, height // 2
        x = 0 if region in ("tl", "bl", "full") else half_w
        y = 0 if region in ("tl", "tr", "full") else half_h
        w = width if region == "full" else half_w
        h = height if region == "full" else half_h
        pad_x, pad_y = width // 10, height // 10
        return (max(0, x - pad_x), max(0, y - pad_y),
                min(width, x + w + pad_x), min(height, y + h + pad_y))
    if isinstance(region, list) and len(region) == 4:
        x, y, w, h = (int(value) for value in region)
        return x, y, x + w, y + h
    return None


def _iou(pred: Any, target: Any) -> float | None:
    import numpy as np

    pred = np.asarray(pred, dtype=bool)
    target = np.asarray(target, dtype=bool)
    if pred.shape != target.shape:
        return None
    union = int(np.logical_or(pred, target).sum())
    if union == 0:
        return 1.0
    return float(np.logical_and(pred, target).sum()) / float(union)


def _action(iou: float | None, observed_area: int,
            rendered_area: int) -> tuple[str, str]:
    if observed_area == 0:
        return "unmeasurable", "the part mask is empty; audit cannot score it"
    if rendered_area == 0:
        return "declare_missing_control", "no rendered pixels for this part"
    if iou is None:
        return "unmeasurable", "shape mismatch between cropped render and mask"
    if iou < 0.35:
        return "rewrite_construct", "part geometry disagrees strongly"
    if iou < 0.70:
        return "fit_constant", "part is present but mis-sized/mis-placed"
    return "hoist_literal", "part is close; freeze a literal and re-fit the pose"


def audit(run_dir: str | Path, cameras_path: str | Path, *,
          plan_path: str | Path | None = None,
          max_entries: int = DEFAULT_MAX_ENTRIES,
          scene_input: str | Path | None = None,
          include_static: bool = True) -> dict[str, Any]:
    import numpy as np

    run_dir = Path(run_dir)
    cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
    resolution = cameras.get("resolution") or [512, 512]
    width, height = int(resolution[0]), int(resolution[1])
    plan = _read_json(Path(plan_path) if plan_path
                      else run_dir / "scene" / "plan.json") or {}
    region_by_id = {str(entry.get("object_id")): entry.get("region")
                    for entry in plan.get("objects") or []}
    rendered = render_scene(run_dir, cameras_path, modes=("segmentation",))
    import mujoco

    model = mujoco.MjModel.from_xml_path(str(run_dir / "scene" / "scene.xml"))
    maps = {view: object_pixel_maps(model, segmentation)
            for view, segmentation in rendered["segmentation"].items()}
    entries: list[dict[str, Any]] = []
    objects_dir = run_dir / "objects"
    if not objects_dir.is_dir():
        return {"entries": [], "top": [], "summary": {"objects": 0}}
    for object_dir in sorted(objects_dir.iterdir()):
        part_dir = object_dir / "evidence" / "mask_parts"
        if not part_dir.is_dir():
            continue
        meta = _read_json(object_dir / "object.json") or {}
        region = meta.get("region") or region_by_id.get(object_dir.name)
        box = crop_box(region, width, height)
        program = object_dir / "program.py"
        for part_path in sorted(part_dir.glob("*.npy")):
            link = part_path.stem
            try:
                observed = np.load(part_path).astype(bool)
            except (OSError, ValueError):
                continue
            observed_area = int(observed.sum())
            for view, per_object in maps.items():
                link_masks = per_object["links"].get(object_dir.name) or {}
                predicted_full = link_masks.get(link)
                if predicted_full is None:
                    predicted_full = np.zeros((height, width), dtype=bool)
                if box is not None:
                    x0, y0, x1, y1 = box
                    predicted = predicted_full[y0:y1, x0:x1]
                else:
                    predicted = predicted_full
                if predicted.shape != observed.shape:
                    iou = None
                else:
                    iou = _iou(predicted, observed)
                rendered_area = int(predicted.sum())
                if observed_area == 0 and rendered_area == 0:
                    continue
                score = observed_area * (1.0 - (iou if iou is not None else 0.0))
                action, reason = _action(iou, observed_area, rendered_area)
                entries.append({
                    "object_id": object_dir.name,
                    "link": link,
                    "view": view,
                    "observed_area_px": observed_area,
                    "rendered_area_px": rendered_area,
                    "iou": iou,
                    "score": score,
                    "action": action,
                    "reason": reason,
                    "source_line_hint": (str(program) if program.exists() else None),
                })
    entries.sort(key=lambda entry: entry["score"], reverse=True)
    top = entries[:max_entries]
    result = {
        "schema_version": 2,
        "entries_total": len(entries),
        "top": top,
        "summary": {
            "objects": len({entry["object_id"] for entry in entries}),
            "actions": {action: sum(1 for entry in top if entry["action"] == action)
                        for action in ("fit_constant", "hoist_literal",
                                       "declare_missing_control",
                                       "rewrite_construct", "unmeasurable")},
        },
        "silhouette_issues": [],
        "edge_reading_issues": [],
    }
    # Phase 5 P3: static audits from paper A.2.3 (report-only issue kinds).
    if include_static and scene_input is not None:
        try:
            from p2s.scene_loop.static_audit import (edge_readings_audit,
                                                     silhouette_audit)

            silhouette = silhouette_audit(run_dir, scene_input)
            edges = edge_readings_audit(run_dir, scene_input)
            result["silhouette_issues"] = silhouette.get("issues") or []
            result["edge_reading_issues"] = edges.get("issues") or []
            result["static_audit"] = {
                "silhouette_entries": len(silhouette.get("entries") or []),
                "edge_entries": len(edges.get("entries") or []),
                "silhouette_threshold": silhouette.get("threshold"),
                "edge_threshold_m": edges.get("threshold_m"),
            }
        except Exception as exc:
            result["static_audit"] = {
                "skipped": f"{type(exc).__name__}: {exc}"}
    result["summary"]["silhouette_issues"] = len(
        result["silhouette_issues"])
    result["summary"]["edge_reading_issues"] = len(
        result["edge_reading_issues"])
    out = run_dir / "scene" / "audit.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    result["path"] = str(out)
    return result
