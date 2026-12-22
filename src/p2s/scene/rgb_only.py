"""Phase 8 F3④: RGB-only input contract and GT leak guard.

Paper A.2.1 / CP0④: the runtime input is **RGB only** — "No ground-truth
camera, depth, or layout enters a run".  A runtime scene input directory may
contain only:

    rgb/<view>.png          (16 fixed views)
    scene_meta.json         (scene id, source, view ids, resolution, input_mode)

Forbidden at runtime (evaluation-only, live under ``_gt/`` or derived runtime
artifacts): cameras.json / camera poses / K / T / depth / valid / plan /
free_objects / true layout / GT fields.  The run entry calls
``assert_rgb_only(scene_input)`` before any measurement or planning.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

REQUIRED_VIEWS = tuple(
    [f"orbit{index:02d}" for index in range(12)]
    + [f"top{index:02d}" for index in range(4)])

FORBIDDEN_NAMES = {
    "cameras.json", "camera.json", "plan.json", "free_objects.json",
    "depth", "valid", "depth_meta.json", "_gt", "gt", "layout.json",
    "scene_truth.json", "fixture_boxes.json", "sensor_depth",
    "sensor_depth_meta.json", "estimated_cameras.json",
}
FORBIDDEN_META_KEYS = {
    "cameras", "camera", "K", "T", "T_world_to_cam", "depth", "plan",
    "layout", "gt", "ground_truth", "scene_truth", "objects", "poses",
    "bbox", "boxes",
}


class GTLeakError(ValueError):
    """Raised when a runtime input directory violates the RGB-only contract."""


def inspect_rgb_only(scene_input: str | Path,
                     *, require_views: bool = True) -> dict[str, Any]:
    """Return a report of RGB-only contract violations (empty = compliant)."""
    root = Path(scene_input)
    violations: list[str] = []
    if not root.is_dir():
        raise GTLeakError(f"scene input directory missing: {root}")
    entries = sorted(p.name for p in root.iterdir())
    allowed = {"rgb", "scene_meta.json"}
    for name in entries:
        if name in FORBIDDEN_NAMES:
            violations.append(f"forbidden input entry: {name}")
        elif name not in allowed:
            violations.append(f"unexpected input entry (not RGB-only): {name}")
    rgb_dir = root / "rgb"
    views: list[str] = []
    if not rgb_dir.is_dir():
        violations.append("missing rgb/ directory")
    else:
        files = sorted(p.name for p in rgb_dir.iterdir() if p.is_file())
        views = [Path(name).stem for name in files]
        for name in files:
            if not name.lower().endswith((".png", ".jpg", ".jpeg")):
                violations.append(f"non-image entry inside rgb/: {name}")
        if require_views:
            missing = [view for view in REQUIRED_VIEWS if view not in views]
            if missing:
                violations.append(f"missing fixed views: {missing}")
            extra = [view for view in views if view not in REQUIRED_VIEWS]
            if extra:
                violations.append(f"unexpected view ids: {extra}")
    meta_path = root / "scene_meta.json"
    meta: dict[str, Any] = {}
    if not meta_path.exists():
        violations.append("missing scene_meta.json")
    else:
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError) as exc:
            violations.append(f"unreadable scene_meta.json: {exc}")
            meta = {}
        if not isinstance(meta, dict):
            violations.append("scene_meta.json is not an object")
            meta = {}
        else:
            leaked = sorted(key for key in meta if key in FORBIDDEN_META_KEYS)
            if leaked:
                violations.append(f"forbidden scene_meta keys: {leaked}")
            if str(meta.get("input_mode") or "") != "rgb_only":
                violations.append("scene_meta.input_mode must be 'rgb_only'")
            if int(meta.get("views") or 0) != 16:
                violations.append("scene_meta.views must be 16")
    return {"ok": not violations, "violations": violations,
            "scene_input": str(root), "views": views, "meta": meta}


def assert_rgb_only(scene_input: str | Path,
                    *, require_views: bool = True) -> dict[str, Any]:
    """Raise :class:`GTLeakError` unless the input is strictly RGB-only."""
    report = inspect_rgb_only(scene_input, require_views=require_views)
    if not report["ok"]:
        raise GTLeakError(
            "runtime input violates RGB-only contract (GT leak guard): "
            + "; ".join(report["violations"]))
    return report


def assert_no_gt_fields(payload: Mapping[str, Any]) -> None:
    """Assert a runtime plan/config payload carries no GT layout/camera keys."""
    leaked = sorted(key for key in payload if key in FORBIDDEN_META_KEYS)
    if leaked:
        raise GTLeakError(f"runtime payload carries forbidden GT fields: {leaked}")


DERIVED_FORBIDDEN_GT = {
    "scene_truth.json", "fixture_boxes.json", "gt_objects.json",
    "gt_entity_plan.json", "legacy_old_protocol", "sensor_depth_meta.json",
}


def assert_derived_runtime_input(runtime_dir: str | Path) -> dict[str, Any]:
    """Check a derived runtime input (from RGB-only) carries no GT artifacts.

    The derived runtime directory legitimately contains the pipeline's own
    *estimated* cameras and *predicted* depth (computed from RGB); the raw
    RGB-only package assertion is enforced separately by ``assert_rgb_only``.
    """
    root = Path(runtime_dir)
    violations: list[str] = []
    for name in sorted(set(p.name for p in root.iterdir())):
        if name in DERIVED_FORBIDDEN_GT:
            violations.append(f"GT artifact present in runtime input: {name}")
    cameras_path = root / "cameras.json"
    if not cameras_path.exists():
        violations.append("derived cameras.json missing")
    else:
        try:
            cameras = json.loads(cameras_path.read_text(encoding="utf-8")) or {}
        except ValueError as exc:
            cameras = {}
            violations.append(f"unreadable derived cameras.json: {exc}")
        if not cameras.get("estimated"):
            violations.append("derived cameras.json is not flagged estimated=true")
        meta = cameras.get("meta") or {}
        if str(meta.get("input") or "") != "rgb_only":
            violations.append("derived cameras.json meta.input must be rgb_only")
    depth_meta = root / "depth_meta.json"
    if not depth_meta.exists():
        violations.append("derived depth_meta.json missing")
    else:
        try:
            meta = json.loads(depth_meta.read_text(encoding="utf-8")) or {}
        except ValueError as exc:
            meta = {}
            violations.append(f"unreadable depth_meta.json: {exc}")
        source = str(meta.get("source") or "").lower()
        if "moge" not in source or "rgb" not in source:
            violations.append("derived depth_meta must declare MoGe RGB depth")
    meta_path = root / "scene_meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8")) or {}
            if str(meta.get("input_mode") or "") != "rgb_only":
                violations.append("derived scene_meta.input_mode must be rgb_only")
        except ValueError:
            violations.append("unreadable derived scene_meta.json")
    if violations:
        raise GTLeakError("derived runtime input guard failed: "
                          + "; ".join(violations))
    return {"ok": True, "runtime_dir": str(root)}
