"""`p2s perceive`: SAM 3 masks + MoGe-3 depth + scale alignment (P5)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from p2s.eval_benchmark.p2.cameras import project, root_inverse
from p2s.perception.align import (align_scales_offsets,
                                  apply_depth_alignment,
                                  visual_hull_scales)
from p2s.perception.evidence import write_evidence
from p2s.perception.workers import (PerceptionError, run_moge, run_sam3,
                                    run_samhq)


def _default(path: str) -> Path:
    root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
    return root / path


def _link_bboxes(object_dir: Path, articulation: dict[str, Any]) -> dict[str, Any]:
    import trimesh

    repo = Path(os.environ.get("P2S_REPO_ROOT", "/workspace"))
    m_inv = root_inverse(articulation)
    out = {}
    for link in articulation.get("links", []):
        name = link["name"]
        matrix = link.get("world_from_link_at_rest")
        if matrix is None:
            continue
        # Prefer the Phase 1 imported link mesh: already Z-up and link-local.
        reference = (repo / "runs" / "phase1_reference" / object_dir.name
                     / "meshes" / "visual" / f"{name}.obj")
        try:
            if reference.exists():
                geom = trimesh.load(reference, force="mesh", process=False)
                verts = np.asarray(geom.vertices, dtype=float)
            else:
                mesh = link.get("mesh")
                if not mesh:
                    continue
                geom = trimesh.load(object_dir / mesh, force="mesh", process=False)
                raw = np.asarray(geom.vertices, dtype=float)
                # glTF Y-up -> Blender Z-up: (x, y, z) -> (x, -z, y).
                verts = np.stack([raw[:, 0], -raw[:, 2], raw[:, 1]], axis=1)
        except Exception:
            continue
        m = m_inv @ np.asarray(matrix, dtype=float)
        world = verts @ m[:3, :3].T + m[:3, 3]
        out[name] = {"min": world.min(axis=0).tolist(),
                     "max": world.max(axis=0).tolist()}
    return out


def _box_prompt(bbox: dict[str, Any], view: dict[str, Any],
                width: int, height: int,
                margin: float = 1.0) -> list[float] | None:
    lo = np.asarray(bbox["min"], dtype=float)
    hi = np.asarray(bbox["max"], dtype=float)
    corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                        for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    uv, z = project(corners, view)
    if np.any(z <= 1e-6):
        return None
    u0, u1 = float(uv[:, 0].min()), float(uv[:, 0].max())
    v0, v1 = float(uv[:, 1].min()), float(uv[:, 1].max())
    x0, x1 = max(u0 / width, 0.0), min(u1 / width, 1.0)
    y0, y1 = max(v0 / height, 0.0), min(v1 / height, 1.0)
    if x1 - x0 < 1e-3 or y1 - y0 < 1e-3:
        return None
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = (x1 - x0) * margin, (y1 - y0) * margin
    # A margin > 1 gives SAM 3 a slightly looser localization hint; a tight
    # box can make it segment a box-shaped region for thin objects
    # (B4 experiments, 2026-12-08).
    x0, x1 = max(cx - w / 2, 0.0), min(cx + w / 2, 1.0)
    y0, y1 = max(cy - h / 2, 0.0), min(cy + h / 2, 1.0)
    return [cx, cy, x1 - x0, y1 - y0]


def perceive(object_dir: str | Path, out_dir: str | Path | None = None,
             sam3_checkpoint: str | Path | None = None,
             moge_checkpoint: str | Path | None = None,
             device: str = "cuda", confidence: float = 0.5,
             timeout: float = 1800.0, box_margin: float = 1.0,
             combined: bool = False, union_prompts: bool = False,
             sam_backend: str = "sam3",
             samhq_checkpoint: str | Path | None = None
             ) -> dict[str, Any]:
    source = Path(object_dir)
    out = Path(out_dir) if out_dir else source / "evidence"
    cameras = json.loads((source / "cameras.json").read_text(encoding="utf-8"))
    meta = json.loads((source / "meta.json").read_text(encoding="utf-8")) \
        if (source / "meta.json").exists() else {}
    articulation = json.loads((source / "articulation.json").read_text(encoding="utf-8"))
    width, height = int(cameras["resolution"][0]), int(cameras["resolution"][1])

    sam3_ckpt = Path(sam3_checkpoint) if sam3_checkpoint else _default("models/sam3/sam3.pt")
    moge_ckpt = Path(moge_checkpoint) if moge_checkpoint else _default("models/moge-3-vitl/model.pt")
    for path, label in ((sam3_ckpt, "SAM 3"), (moge_ckpt, "MoGe-3")):
        if not path.exists():
            raise PerceptionError(f"{label} checkpoint missing: {path}")

    category_name = meta.get("category_name") or meta.get("category") or \
        articulation.get("category", source.name)
    prompt_list = [category_name]
    if union_prompts:
        for key in ("subfamily", "family"):
            value = meta.get(key)
            if value and value not in prompt_list:
                prompt_list.append(value)
    link_boxes = _link_bboxes(source, articulation)
    object_bbox = articulation.get("bbox_object")
    if object_bbox:
        # The cameras are built in the render frame (render_benchmark applies
        # root_inverse to the bbox corners), so the object box prompt must use
        # the same frame; without this the box lands off the object and SAM 3
        # segments the wrong region.
        m_inv = root_inverse(articulation)
        lo = np.asarray(object_bbox["min"], dtype=float)
        hi = np.asarray(object_bbox["max"], dtype=float)
        corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        corners = corners @ m_inv[:3, :3].T + m_inv[:3, 3]
        object_bbox = {"min": corners.min(axis=0).tolist(),
                       "max": corners.max(axis=0).tolist()}
    link_names = [link["name"] for link in articulation.get("links", [])]

    sam_views = []
    for view in cameras["views"]:
        name = view["name"]
        image = source / "rgb" / f"{name}.png"
        if not image.exists():
            raise PerceptionError(f"missing render: {image}")
        part_prompts = {link: f"the {link.replace('_', ' ')}" for link in link_names}
        part_boxes = {link: _box_prompt(box, view, width, height,
                                        margin=box_margin)
                      for link, box in link_boxes.items()}
        sam_views.append({
            "name": name, "image": str(image.resolve()),
            "object_prompt": category_name,
            "part_prompts": part_prompts,
            "box_prompt": _box_prompt(object_bbox, view, width, height,
                                      margin=box_margin)
            if object_bbox else None,
            "combined": combined,
            "union_prompts": prompt_list if union_prompts else None,
            "part_boxes": part_boxes,
        })
    moge_views = []
    for view in cameras["views"]:
        k = np.asarray(view["K"], dtype=float)
        fov_x = 2.0 * np.degrees(np.arctan(width / (2.0 * k[0, 0])))
        moge_views.append({"name": view["name"],
                           "image": str((source / "rgb" / f"{view['name']}.png").resolve()),
                           "fov_x_deg": float(fov_x)})

    with tempfile.TemporaryDirectory(prefix="p2s_sam3_") as sam_tmp, \
            tempfile.TemporaryDirectory(prefix="p2s_moge_") as moge_tmp:
        if sam_backend == "samhq":
            samhq_ckpt = (Path(samhq_checkpoint) if samhq_checkpoint else
                          _default("models/sam-hq/sam_hq_vit_tiny.pth"))
            if not samhq_ckpt.exists():
                raise PerceptionError(f"SAM-HQ checkpoint missing: {samhq_ckpt}")
            sam_result = run_samhq({
                "checkpoint": str(samhq_ckpt), "device": device,
                "out": sam_tmp, "views": sam_views,
            }, timeout=timeout)
        else:
            sam_result = run_sam3({
                "checkpoint": str(sam3_ckpt), "device": device,
                "confidence": confidence, "out": sam_tmp, "views": sam_views,
            }, timeout=timeout)
        moge_result = run_moge({
            "checkpoint": str(moge_ckpt), "device": device,
            "out": moge_tmp, "views": moge_views,
        }, timeout=timeout)

        object_masks = {name: np.load(Path(sam_tmp) / name / "object.npy").astype(bool)
                        for name in (v["name"] for v in sam_views)}
        text_masks = {}
        combined_masks = {}
        union_masks = {}
        for view in sam_views:
            path = Path(sam_tmp) / view["name"] / "object_text.npy"
            if path.exists():
                text_masks[view["name"]] = np.load(path).astype(bool)
            path = Path(sam_tmp) / view["name"] / "object_combined.npy"
            if path.exists():
                combined_masks[view["name"]] = np.load(path).astype(bool)
            path = Path(sam_tmp) / view["name"] / "object_union.npy"
            if path.exists():
                union_masks[view["name"]] = np.load(path).astype(bool)
        part_masks = {}
        for link in link_names:
            per_view = {}
            for view in sam_views:
                path = Path(sam_tmp) / view["name"] / "parts" / f"{link}.npy"
                if path.exists():
                    per_view[view["name"]] = np.load(path).astype(bool)
            part_masks[link] = per_view
        raw_depths = {name: np.load(Path(moge_tmp) / "depth" / f"{name}.npy")
                      for name in (v["name"] for v in moge_views)}
        valid = {name: np.load(Path(moge_tmp) / "valid" / f"{name}.npy")
                 for name in (v["name"] for v in moge_views)}

    bbox = articulation.get("bbox_object")
    m_inv = root_inverse(articulation)
    if bbox:
        lo = np.asarray(bbox["min"], dtype=float)
        hi = np.asarray(bbox["max"], dtype=float)
        corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        corners = corners @ m_inv[:3, :3].T + m_inv[:3, 3]
        alignment = align_scales_offsets(raw_depths, cameras["views"], object_masks,
                                         bbox_min=corners.min(axis=0),
                                         bbox_max=corners.max(axis=0))
        if str(alignment.get("method", "")).endswith("fallback"):
            alignment = align_scales_offsets(raw_depths, cameras["views"],
                                             object_masks)
    else:
        alignment = align_scales_offsets(raw_depths, cameras["views"], object_masks)
    aligned_depths = apply_depth_alignment(raw_depths, alignment)
    depths = {}
    for view in cameras["views"]:
        name = view["name"]
        keep = object_masks[name] & valid[name] & (raw_depths[name] > 0)
        depths[name] = np.where(keep, aligned_depths[name], 0.0).astype(np.float32)

    missing = {link: sorted(name for name, mask in per.items() if mask.sum() == 0)
               for link, per in part_masks.items()}
    missing = {k: v for k, v in missing.items() if v}
    meta_out = {
        "category_name": category_name,
        "sam3_checkpoint": (str(samhq_checkpoint) if sam_backend == "samhq"
                            and samhq_checkpoint else str(sam3_ckpt)),
        "sam_backend": sam_backend,
        "moge_checkpoint": str(moge_ckpt),
        "sam3_confidence": confidence,
        "alignment_scales": alignment["scales"],
        "alignment_offsets": alignment.get("offsets", {}),
        "alignment_method": alignment.get("method", "a5"),
        "alignment_truncation": alignment.get("truncation"),
        "alignment_ratios": alignment.get("ratios", {}),
        "alignment_pairs": alignment.get("pairs", {}),
        "missing_part_masks": missing,
        "sam3_diagnostics": sam_result.get("diagnostics", {}),
        "moge_diagnostics": moge_result.get("diagnostics", {}),
    }
    write_evidence(out, object_masks, part_masks, depths, raw_depths, meta_out,
                   text_masks=text_masks)
    for subdir, masks in (("mask_combined", combined_masks),
                          ("mask_union", union_masks)):
        for view, mask in masks.items():
            path = out / subdir / f"{view}.npy"
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, mask)
    return {"object_dir": str(source), "evidence": str(out),
            "scales": alignment["scales"], "missing_part_masks": missing,
            "views": len(cameras["views"])}


def default_checkpoints() -> tuple[Path, Path]:
    return _default("models/sam3/sam3.pt"), _default("models/moge-3-vitl/model.pt")
