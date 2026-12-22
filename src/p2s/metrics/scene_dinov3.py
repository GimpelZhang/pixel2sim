"""Phase 8 P1: paper E.3.3 Scene DINOv3 — 16 fixed view-ID pairs.

Paper E.3.3 verbatim: Scene DINOv3 uses **16 reference–prediction RGB pairs
matched by fixed view ID**.  For each pair, compute cosine similarity between
L2-normalized global image features, then average over views and equally over
valid scenes.  This uses fixed view correspondences rather than the
best-assignment (Hungarian) procedure used for object reconstruction.

The old 4-view Hungarian/mean-matching implementation (Phase 4–7:
``orbit00, orbit04, orbit08, top00``) is kept only as
``legacy_scene_dinov3`` for historical traceability and MUST NOT be mixed with
the paper 16-pair number.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

FIXED_VIEWS_16 = tuple(
    [f"orbit{index:02d}" for index in range(12)]
    + [f"top{index:02d}" for index in range(4)])
LEGACY_VIEWS_4 = ("orbit00", "orbit04", "orbit08", "top00")


def _view_list(views: Sequence[str] | None = None,
               cameras: Mapping[str, Any] | None = None) -> list[str]:
    if views is not None:
        return [str(v) for v in views]
    if cameras:
        names = [str(view.get("name")) for view in cameras.get("views") or []
                 if view.get("name") is not None]
        if names:
            return names
    return list(FIXED_VIEWS_16)


def _ordered_paths(source: Any, views: Sequence[str],
                   filename: str = "{view}.png") -> tuple[list[str], list[str]]:
    """Resolve reference/prediction RGB paths for the requested view IDs."""
    if isinstance(source, Mapping):
        out, missing = [], []
        for view in views:
            value = source.get(view)
            if value is None:
                missing.append(view)
            else:
                out.append(str(value))
        return out, missing
    root = Path(str(source))
    out, missing = [], []
    for view in views:
        path = root / filename.format(view=view)
        if path.exists():
            out.append(str(path))
        else:
            missing.append(view)
    return out, missing


def _cosine_per_view(first: np.ndarray, second: np.ndarray) -> list[float]:
    a = np.asarray(first, dtype=np.float64)
    b = np.asarray(second, dtype=np.float64)
    a = a / np.clip(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12, None)
    b = b / np.clip(np.linalg.norm(b, axis=-1, keepdims=True), 1e-12, None)
    return [float(np.dot(x, y)) for x, y in zip(a, b)]


def scene_dinov3_pairs(ref_paths: Mapping[str, Any] | Sequence[str],
                       pred_paths: Mapping[str, Any] | Sequence[str],
                       *,
                       views: Sequence[str] | None = None,
                       encoder: str = "dinov3",
                       device: str = "cuda") -> dict[str, Any]:
    """16 fixed view-ID DINOv3 similarity from explicit paired paths."""
    from p2s.metrics.similarity import encode_images

    if isinstance(ref_paths, Mapping) and isinstance(pred_paths, Mapping):
        if views is None:
            views = list(ref_paths)
        ref_list = [str(ref_paths[view]) for view in views if view in ref_paths]
        pred_list = [str(pred_paths[view]) for view in views if view in pred_paths]
        missing = [view for view in views
                   if view not in ref_paths or view not in pred_paths]
        if missing:
            return {"scene_dinov3": None, "views": list(views),
                    "per_view": {}, "missing_views": missing,
                    "n_pairs": len(ref_list), "errors": ["missing views"]}
    else:
        ref_list = [str(item) for item in ref_paths]
        pred_list = [str(item) for item in pred_paths]
        if len(ref_list) != len(pred_list) or not ref_list:
            return {"scene_dinov3": None, "views": list(views or []),
                    "per_view": {}, "missing_views": [],
                    "n_pairs": 0, "errors": ["path list length mismatch"]}
        views = list(views) if views is not None else [
            f"view{i:02d}" for i in range(len(ref_list))]
        missing = []
    try:
        ref_emb = encode_images(ref_list, encoder=encoder, device=device)
        pred_emb = encode_images(pred_list, encoder=encoder, device=device)
        scores = _cosine_per_view(pred_emb, ref_emb)
    except Exception as exc:
        return {"scene_dinov3": None, "views": list(views),
                "per_view": {}, "missing_views": missing,
                "n_pairs": len(ref_list),
                "errors": [f"{type(exc).__name__}: {exc}"]}
    per_view = {str(view): score for view, score in zip(views, scores)}
    return {
        "scene_dinov3": float(np.mean(scores)) if scores else None,
        "views": list(views),
        "per_view": per_view,
        "missing_views": missing,
        "n_pairs": len(scores),
        "errors": [],
        "matching": "fixed_view_id",
    }


def scene_dinov3(scene_input_dir: str | Path,
                 prediction_rgb: str | Path | Mapping[str, Any],
                 *,
                 views: Sequence[str] | None = None,
                 encoder: str = "dinov3",
                 device: str = "cuda") -> dict[str, Any]:
    """Evaluate ``reference rgb/<view>.png`` vs prediction views.

    ``prediction_rgb`` is either a directory of ``<view>.png`` renders or a
    mapping view-id -> path / PIL image path.  View IDs come from the scene
    ``cameras.json`` when present (must be the fixed 16 IDs) or from
    ``FIXED_VIEWS_16``.
    """
    scene_input = Path(scene_input_dir)
    cameras = None
    cameras_path = scene_input / "cameras.json"
    if cameras_path.exists():
        try:
            cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
        except ValueError:
            cameras = None
    wanted = _view_list(views, cameras)
    ref_paths, ref_missing = _ordered_paths(scene_input / "rgb", wanted)
    pred_paths, pred_missing = _ordered_paths(prediction_rgb, wanted)
    missing = sorted(set(ref_missing) | set(pred_missing))
    if missing:
        return {"scene_dinov3": None, "views": wanted, "per_view": {},
                "missing_views": missing, "n_pairs": 0,
                "errors": ["missing view files"]}
    ref_map = dict(zip(wanted, ref_paths))
    pred_map = dict(zip(wanted, pred_paths))
    return scene_dinov3_pairs(ref_map, pred_map, views=wanted,
                              encoder=encoder, device=device)


def legacy_scene_dinov3(ref_paths: Mapping[str, Any] | Sequence[str],
                        pred_paths: Mapping[str, Any] | Sequence[str],
                        *,
                        views: Sequence[str] = LEGACY_VIEWS_4,
                        encoder: str = "dinov3",
                        device: str = "cuda") -> dict[str, Any]:
    """Old Phase 4–7 4-view best-assignment (Hungarian) DINOv3 — trace only."""
    from p2s.metrics.similarity import encode_images, mean_matched_similarity

    if isinstance(ref_paths, Mapping):
        ref_list = [str(ref_paths[view]) for view in views if view in ref_paths]
        pred_list = [str(pred_paths[view]) for view in views
                     if view in pred_paths]
    else:
        ref_list = [str(item) for item in ref_paths]
        pred_list = [str(item) for item in pred_paths]
    try:
        ref_emb = encode_images(ref_list, encoder=encoder, device=device)
        pred_emb = encode_images(pred_list, encoder=encoder, device=device)
        result = mean_matched_similarity(pred_emb, ref_emb)
        return {"scene_dinov3": result.get("mean"), "views": list(views),
                "matching": "legacy_hungarian_best_assignment",
                "n_views": len(ref_list), "errors": []}
    except Exception as exc:
        return {"scene_dinov3": None, "views": list(views),
                "matching": "legacy_hungarian_best_assignment",
                "n_views": len(ref_list),
                "errors": [f"{type(exc).__name__}: {exc}"]}


def render_scene_views(run_dir: str | Path, cameras_path: str | Path,
                       views: Sequence[str] | None = None,
                       out_dir: str | Path | None = None) -> dict[str, str]:
    """Render RGB prediction views into ``out_dir/<view>.png``."""
    from p2s.metrics.render_object import save_rgb_views
    from p2s.scene_loop.render import render_scene

    cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
    wanted = _view_list(views, cameras)
    rendered = render_scene(run_dir, cameras_path, views=wanted, modes=("rgb",))
    out = Path(out_dir) if out_dir else Path(run_dir) / "eval_render_rgb16"
    return save_rgb_views(rendered, out)


def evaluate_scene_dinov3(scene_input_dir: str | Path, run_dir: str | Path,
                          cameras_path: str | Path | None = None, *,
                          out_dir: str | Path | None = None,
                          views: Sequence[str] | None = None,
                          encoder: str = "dinov3",
                          device: str = "cuda") -> dict[str, Any]:
    """Render a run's 16 views and score paper Scene DINOv3."""
    scene_input = Path(scene_input_dir)
    run = Path(run_dir)
    cameras = Path(cameras_path) if cameras_path else scene_input / "cameras.json"
    try:
        paths = render_scene_views(run, cameras, views=views, out_dir=out_dir)
    except Exception as exc:
        return {"scene_dinov3": None, "views": list(views or FIXED_VIEWS_16),
                "per_view": {}, "n_pairs": 0,
                "errors": [f"render: {type(exc).__name__}: {exc}"]}
    result = scene_dinov3(scene_input, paths, views=views, encoder=encoder,
                          device=device)
    result["render_dir"] = str(out_dir) if out_dir else str(
        run / "eval_render_rgb16")
    return result


def aggregate_scene_dinov3(scene_results: Mapping[str, Mapping[str, Any]]
                           ) -> dict[str, Any]:
    from p2s.metrics.aggregation import valid_equal_mean

    values = {name: item.get("scene_dinov3")
              for name, item in scene_results.items()}
    summary = valid_equal_mean(list(values.values()))
    summary["per_scene"] = values
    return summary
