"""Render an exported object in its evidence cameras (Phase 4 P5 metrics)."""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable, Mapping

BACKGROUND_DEPTH_M = 50.0


def _ensure_egl() -> None:
    os.environ.setdefault("MUJOCO_GL", "egl")


def prepare_object_xml(object_dir: str | Path, cameras_path: str | Path,
                       out_path: str | Path | None = None,
                       pose_path: str | Path | None = None
                       ) -> tuple[Path, int, int]:
    from p2s.scene.assembly import _apply_pose
    from p2s.scene_loop.render import camera_element

    object_dir = Path(object_dir)
    cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
    resolution = cameras.get("resolution") or [768, 768]
    width, height = int(resolution[0]), int(resolution[1])
    tree = ET.parse(object_dir / "object.xml")
    root = tree.getroot()
    visual = root.find("visual")
    if visual is None:
        visual = ET.SubElement(root, "visual")
    global_node = visual.find("global")
    if global_node is None:
        global_node = ET.SubElement(visual, "global")
    global_node.set("offwidth", str(width))
    global_node.set("offheight", str(height))
    worldbody = root.find("worldbody")
    if worldbody is None:
        raise ValueError("object.xml has no worldbody")
    fit_path = Path(pose_path) if pose_path else object_dir / "fit.json"
    if not fit_path.exists() and (object_dir.parent / "fit.json").exists():
        fit_path = object_dir.parent / "fit.json"
    pose = None
    if fit_path.exists():
        try:
            pose = json.loads(fit_path.read_text(encoding="utf-8")).get("pose")
        except ValueError:
            pose = None
    for child in list(worldbody):
        if pose and child.tag == "body":
            _apply_pose(child, pose)
    existing = {camera.get("name") for camera in worldbody.findall("camera")}
    for view in cameras.get("views") or []:
        if str(view["name"]) in existing:
            continue
        ET.SubElement(worldbody, "camera", camera_element(view))
    out = Path(out_path) if out_path else object_dir / "_metrics_render.xml"
    tree.write(out, encoding="utf-8", xml_declaration=False)
    return out, width, height


def _link_masks(model: Any, segmentation: Any) -> dict[str, Any]:
    import mujoco
    import numpy as np

    geom_ids = segmentation[..., 0] if segmentation.ndim == 3 else segmentation
    masks: dict[str, np.ndarray] = {}
    for geom_id in np.unique(geom_ids):
        geom_id = int(geom_id)
        if geom_id < 0:
            continue
        if int(model.geom_contype[geom_id]) != 0 or int(model.geom_conaffinity[geom_id]) != 0:
            continue
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if not name:
            continue
        pixel = geom_ids == geom_id
        masks[name] = masks.get(name, np.zeros_like(pixel)) | pixel
    return masks


def render_object_views(object_dir: str | Path, cameras_path: str | Path,
                        views: Iterable[str] | None = None,
                        modes: Iterable[str] = ("rgb", "depth", "segmentation"),
                        pose_path: str | Path | None = None
                        ) -> dict[str, Any]:
    _ensure_egl()
    import mujoco
    import numpy as np

    object_dir = Path(object_dir)
    xml_path, width, height = prepare_object_xml(object_dir, cameras_path,
                                                 pose_path=pose_path)
    try:
        model = mujoco.MjModel.from_xml_path(str(xml_path))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        renderer = mujoco.Renderer(model, height=height, width=width)
        cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
        camera_by_name = {str(view["name"]): view for view in cameras.get("views") or []}
        wanted = list(views) if views is not None else list(camera_by_name)
        out: dict[str, Any] = {"rgb": {}, "depth": {}, "segmentation": {},
                               "links": {}, "resolution": [width, height],
                               "cameras": camera_by_name}
        for name in wanted:
            if "depth" in modes:
                renderer.update_scene(data, camera=name)
                renderer.enable_depth_rendering()
                out["depth"][name] = np.asarray(renderer.render(), dtype=np.float32)
            if "segmentation" in modes:
                renderer.update_scene(data, camera=name)
                renderer.enable_segmentation_rendering()
                segmentation = np.asarray(renderer.render())
                out["segmentation"][name] = segmentation
                out["links"][name] = _link_masks(model, segmentation)
            if "rgb" in modes:
                renderer.update_scene(data, camera=name)
                if hasattr(renderer, "disable_depth_rendering"):
                    renderer.disable_depth_rendering()
                if hasattr(renderer, "disable_segmentation_rendering"):
                    renderer.disable_segmentation_rendering()
                out["rgb"][name] = np.asarray(renderer.render())
        renderer.close()
        return out
    finally:
        try:
            xml_path.unlink()
        except OSError:
            pass


def save_rgb_views(render: Mapping[str, Any], out_dir: str | Path
                   ) -> dict[str, str]:
    from PIL import Image

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, image in (render.get("rgb") or {}).items():
        path = out_dir / f"{name}.png"
        Image.fromarray(image.astype("uint8")).save(path)
        paths[name] = str(path)
    return paths
