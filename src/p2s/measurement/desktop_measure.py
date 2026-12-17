"""Phase 6 P2: real-tabletop object measurement (SAM-HQ + colour seed + priors)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from p2s.measurement.carving import carve_bbox
from p2s.measurement.color_seed import load_view_images
from p2s.measurement.facts import make_facts, write_facts
from p2s.measurement.fixture_priors import constrain_box, load_fixture_priors

SOURCE_METHOD = "desktop_samhq_color_seed_prior"


def _observation_images(object_dir: Path, views: list[dict[str, Any]]
                        ) -> dict[str, tuple[str, str, int, int]]:
    from PIL import Image

    out: dict[str, tuple[str, str, int, int]] = {}
    for view in views:
        name = str(view["name"])
        for sub in ("observations", "rgb", "images"):
            path = object_dir / sub / f"{name}.png"
            if path.exists():
                with Image.open(path) as image:
                    out[name] = (str(path), str(object_dir / sub), image.width,
                                 image.height)
                break
    return out


def desktop_samhq_masks(object_dir: str | Path,
                        out_dir: str | Path,
                        cameras: Mapping[str, Any], *,
                        checkpoint: str | Path | None = None,
                        device: str = "cuda",
                        timeout: float = 1800.0,
                        box_prompt: list[float] | None = None
                        ) -> dict[str, np.ndarray]:
    """Run SAM-HQ (box prompt, default full crop) for each observation view."""
    from p2s.perception.workers import run_samhq

    object_dir = Path(object_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if checkpoint is None:
        root = Path("/mnt/E/pixel2sim/models")
        candidates = [root / "sam-hq" / "sam_hq_vit_tiny.pth",
                      Path("/mnt/E/pixel2sim/third_party/sam-hq/sam_hq_vit_tiny.pth")]
        checkpoint = next((p for p in candidates if p.exists()),
                          root / "sam-hq" / "sam_hq_vit_tiny.pth")
    if not Path(checkpoint).exists():
        return {}
    images = _observation_images(object_dir, list(cameras.get("views") or []))
    if not images:
        return {}
    request_views = []
    for view in cameras.get("views") or []:
        name = str(view["name"])
        entry = images.get(name)
        if entry is None:
            continue
        path, _sub, _w, _h = entry
        request_views.append({"name": name, "image": path,
                              "box_prompt": box_prompt})
    if not request_views:
        return {}
    tmp = out_dir / "samhq_request"
    tmp.mkdir(parents=True, exist_ok=True)
    request_path = tmp / "request.json"
    request_path.write_text(json.dumps({
        "checkpoint": str(checkpoint), "device": device,
        "out": str(out_dir), "views": request_views}, indent=2),
        encoding="utf-8")
    try:
        run_samhq({"checkpoint": str(checkpoint), "device": device,
                   "out": str(out_dir), "views": request_views}, timeout=timeout)
    except Exception:
        pass
    masks: dict[str, np.ndarray] = {}
    for view in request_views:
        path = out_dir / str(view["name"]) / "object.npy"
        if path.exists():
            masks[str(view["name"])] = np.load(path).astype(bool)
    return masks


def refine_desktop_masks(object_dir: str | Path,
                         masks: Mapping[str, np.ndarray],
                         depths: Mapping[str, np.ndarray], *,
                         small_area_px: int = 2500,
                         lab_tolerance: float = 22.0
                         ) -> dict[str, Any]:
    """Combine SAM-HQ masks with colour-seeded tabletop refinement."""
    from p2s.perception.desktop_objects import refine_masks_with_color_seed

    object_dir = Path(object_dir)
    images = load_view_images(object_dir, set(depths))
    return refine_masks_with_color_seed(
        masks, images, depths, small_area_px=small_area_px,
        lab_tolerance=lab_tolerance)


def measure_desktop_object(object_dir: str | Path, *,
                           prior_category: str | None = None,
                           priors_path: str | Path | None = None,
                           use_samhq: bool = True,
                           samhq_checkpoint: str | Path | None = None,
                           device: str = "cuda",
                           out_dir: str | Path | None = None,
                           mask_small_area_px: int = 2500,
                           anchor_scene_dir: str | Path | None = None
                           ) -> dict[str, Any]:
    """Measure one real-tabletop object box and write facts.json."""
    object_dir = Path(object_dir)
    cameras_path = object_dir / "cameras.json"
    if not cameras_path.exists():
        raise FileNotFoundError(f"cameras.json missing: {cameras_path}")
    cameras = json.loads(cameras_path.read_text(encoding="utf-8"))
    evidence = object_dir / "evidence"
    depths = {p.stem: np.load(p).astype(np.float32)
              for p in sorted((evidence / "depth").glob("*.npy"))}
    if not depths:
        raise FileNotFoundError(f"depth maps missing under {evidence / 'depth'}")
    anchor_diagnostics: dict[str, Any] = {}
    if anchor_scene_dir is not None:
        # Phase 7 P2: metric sensor-depth anchor (fallback: table plane + priors).
        from p2s.perception.scale_anchor import anchored_depth_maps

        anchored = anchored_depth_maps(anchor_scene_dir, cameras, depths)
        for name in list(depths):
            if name in anchored.get("depths", {}):
                depths[name] = np.asarray(anchored["depths"][name],
                                          dtype=np.float32)
        anchor_diagnostics = {
            "method": anchored.get("method"),
            "default_scale": anchored.get("default_scale"),
        }
    masks = {p.stem: np.load(p).astype(bool)
             for p in sorted((evidence / "mask").glob("*.npy"))}
    samhq_diag: dict[str, Any] = {}
    if use_samhq and not masks:
        mask_root = Path(out_dir) / "samhq" if out_dir else object_dir / "evidence" / "_samhq"
        sam_masks = desktop_samhq_masks(
            object_dir, mask_root, cameras, checkpoint=samhq_checkpoint,
            device=device)
        samhq_diag = {"views": sorted(sam_masks),
                      "areas": {k: int(v.sum()) for k, v in sam_masks.items()}}
        masks = sam_masks
    refined = refine_desktop_masks(
        object_dir, masks, depths, small_area_px=mask_small_area_px)
    masks = refined["masks"]
    if not any(np.asarray(mask, dtype=bool).any() for mask in masks.values()):
        raise ValueError("desktop segmentation produced no usable masks")
    carved = carve_bbox(masks, depths, cameras)
    category = prior_category
    if category is None and (object_dir / "object.json").exists():
        try:
            category = json.loads((object_dir / "object.json").read_text(
                encoding="utf-8")).get("category_name")
        except ValueError:
            category = None
    priors = load_fixture_priors(priors_path) if priors_path else load_fixture_priors()
    constrained = constrain_box(category, carved["bbox"], priors=priors)
    box = constrained["bbox"]
    facts = make_facts(
        object_dir.name, bbox=box,
        source={"kind": "inferred", "method": SOURCE_METHOD},
        views=carved.get("views_used") or sorted(masks),
        notes=[f"category={category!r}",
               f"prior_matched={constrained['prior']['matched']}",
               f"depth_anchor={anchor_diagnostics.get('method', 'none')}",
               f"clipped={constrained['clipped']}",
               f"untrusted={constrained['untrusted']}",
               f"desktop_rules={ {k: v.get('rule') for k, v in refined['diagnostics'].items()} }"]
              + list(constrained["reasons"]),
        confidence={"kind": "low", "untrusted": bool(constrained["untrusted"]),
                    "method": SOURCE_METHOD,
                    "prior": constrained["prior"]},
        extra={"carving": carved, "desktop": refined["diagnostics"],
               "samhq": samhq_diag},
    )
    write_facts(object_dir / "facts.json", facts)
    return {"facts": facts, "bbox": box, "untrusted": constrained["untrusted"],
            "clipped": constrained["clipped"], "diagnostics": refined["diagnostics"]}
