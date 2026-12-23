"""Scene-loop rendering for frame checks (Phase 4 P3, paper A.2.3).

The reconstructed scene is a plain MJCF file; MuJoCo's offscreen renderer gives
metric depth and per-geom segmentation from the same cameras that produced the
observations.  Cameras are stored as OpenCV world-to-camera matrices; this
module converts them to MJCF camera elements (pos, wxyz quaternion, fovy).
"""

from __future__ import annotations
from p2s.gpu_lock import gpu_serialized

import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable, Mapping

BACKGROUND_DEPTH_M = 50.0


class SceneRenderError(RuntimeError):
    pass


def _ensure_egl() -> None:
    os.environ.setdefault("MUJOCO_GL", "egl")


def camera_element(view: Mapping[str, Any]) -> dict[str, str]:
    """MJCF camera attributes for one OpenCV world-to-camera view."""
    import numpy as np
    from scipy.spatial.transform import Rotation

    t = np.asarray(view["T_world_to_cam"], dtype=float)
    rotation = t[:3, :3]
    position = -rotation.T @ t[:3, 3]
    # cameras.json stores world->camera; MJCF wants camera->world.
    matrix = rotation.T @ np.diag([1.0, -1.0, -1.0])
    quat = Rotation.from_matrix(matrix).as_quat()  # x y z w
    k = np.asarray(view["K"], dtype=float)
    height = float((view.get("image_size") or [k[1, 2] * 2, k[0, 2] * 2])[1])
    fovy = 2.0 * np.degrees(np.arctan(height / (2.0 * float(k[1, 1]))))
    return {
        "name": str(view["name"]),
        "pos": " ".join(f"{value:.9g}" for value in position),
        "quat": f"{quat[3]:.9g} {quat[0]:.9g} {quat[1]:.9g} {quat[2]:.9g}",
        "fovy": f"{fovy:.6g}",
    }


def prepare_render_xml(run_dir: str | Path,
                       cameras_path: str | Path,
                       out_path: str | Path | None = None,
                       source_xml: str | Path | None = None
                       ) -> tuple[Path, int, int]:
    """Write a renderable copy of scene.xml with the observation cameras."""
    run_dir = Path(run_dir)
    cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
    views = cameras.get("views") or []
    resolution = cameras.get("resolution") or [512, 512]
    width, height = int(resolution[0]), int(resolution[1])
    tree = ET.parse(Path(source_xml) if source_xml else run_dir / "scene" / "scene.xml")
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
        raise SceneRenderError("scene.xml has no worldbody")
    existing = {camera.get("name") for camera in worldbody.findall("camera")}
    for view in views:
        if str(view["name"]) in existing:
            continue
        ET.SubElement(worldbody, "camera", camera_element(view))
    out = Path(out_path) if out_path else run_dir / "scene" / "_frame_check.xml"
    out.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out, encoding="utf-8", xml_declaration=False)
    return out, width, height


def _object_and_link(model: Any, geom_id: int) -> tuple[str, str] | None:
    import mujoco

    body_id = int(model.geom_bodyid[geom_id])
    body_name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
    if "__" not in body_name:
        return None
    object_id, link = body_name.split("__", 1)
    return object_id, link


def object_pixel_maps(model: Any, segmentation: Any) -> dict[str, Any]:
    """Object and per-link pixel masks from a geom-id segmentation image."""
    import numpy as np

    geom_ids = segmentation[..., 0] if segmentation.ndim == 3 else segmentation
    objects: dict[str, np.ndarray] = {}
    links: dict[str, dict[str, np.ndarray]] = {}
    for geom_id in np.unique(geom_ids):
        geom_id = int(geom_id)
        if geom_id < 0:
            continue
        mapping = _object_and_link(model, geom_id)
        if mapping is None:
            continue
        object_id, link = mapping
        # Visual geoms render the observed surface; collision meshes may be
        # inflated and would bias the residual.
        if int(model.geom_contype[geom_id]) != 0 or int(model.geom_conaffinity[geom_id]) != 0:
            continue
        pixel = geom_ids == geom_id
        objects[object_id] = objects.get(object_id, np.zeros_like(pixel)) | pixel
        links.setdefault(object_id, {})[link] = (
            links.setdefault(object_id, {}).get(link, np.zeros_like(pixel)) | pixel)
    return {"objects": objects, "links": links}


@gpu_serialized
def render_scene(run_dir: str | Path, cameras_path: str | Path,
                 views: Iterable[str] | None = None,
                 modes: Iterable[str] = ("depth", "segmentation"),
                 source_xml: str | Path | None = None
                 ) -> dict[str, Any]:
    """Render depth / segmentation / RGB for the requested views."""
    _ensure_egl()
    import mujoco
    import numpy as np

    run_dir = Path(run_dir)
    source = Path(source_xml) if source_xml else run_dir / "scene" / "scene.xml"
    if not source.exists():
        raise SceneRenderError(f"no scene.xml at {source}")
    xml_path, width, height = prepare_render_xml(run_dir, cameras_path,
                                                 source_xml=source)
    try:
        model = mujoco.MjModel.from_xml_path(str(xml_path))
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        renderer = mujoco.Renderer(model, height=height, width=width)
        cameras = json.loads(Path(cameras_path).read_text(encoding="utf-8"))
        wanted = list(views) if views is not None else [
            str(view["name"]) for view in cameras.get("views") or []]
        out: dict[str, Any] = {"depth": {}, "segmentation": {}, "rgb": {},
                               "resolution": [width, height],
                               "cameras": {str(v["name"]): v
                                           for v in cameras.get("views") or []}}
        for name in wanted:
            if "depth" in modes:
                renderer.update_scene(data, camera=name)
                renderer.enable_depth_rendering()
                out["depth"][name] = np.asarray(renderer.render(), dtype=np.float32)
            if "segmentation" in modes:
                renderer.update_scene(data, camera=name)
                renderer.enable_segmentation_rendering()
                seg = renderer.render()
                out["segmentation"][name] = np.asarray(seg)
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


def valid_depth(depth: Any) -> Any:
    import numpy as np

    depth = np.asarray(depth, dtype=np.float32)
    return np.isfinite(depth) & (depth > 0) & (depth < BACKGROUND_DEPTH_M)


def median_abs_residual(a: Any, b: Any, mask: Any) -> float | None:
    import numpy as np

    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    mask = np.asarray(mask, dtype=bool) & valid_depth(a) & valid_depth(b)
    if mask.sum() == 0:
        return None
    return float(np.median(np.abs(a[mask] - b[mask])))


def per_object_residual(current_depth: Mapping[str, Any],
                        reference_depth: Mapping[str, Any],
                        object_masks: Mapping[str, Mapping[str, Any]],
                        *, background_penalty_m: float = 0.5
                        ) -> dict[str, dict[str, float | None]]:
    """Median depth change per object per view.

    A surface that disappears (or appears) is as important as one that moves:
    pixels valid in only one render are charged ``background_penalty_m``
    instead of being dropped, otherwise a swapped object that leaves its old
    pixels as background would look unchanged.
    """
    import numpy as np

    def difference(a: Any, b: Any, mask: Any) -> float | None:
        a = np.asarray(a, dtype=np.float64)
        b = np.asarray(b, dtype=np.float64)
        mask = np.asarray(mask, dtype=bool)
        valid_a = valid_depth(a)
        valid_b = valid_depth(b)
        mask = mask & (valid_a | valid_b)
        if mask.sum() == 0:
            return None
        delta = np.where(valid_a & valid_b, np.abs(a - b),
                         float(background_penalty_m))
        return float(np.median(delta[mask]))

    out: dict[str, dict[str, float | None]] = {}
    for view_name, masks in object_masks.items():
        current = current_depth.get(view_name)
        reference = reference_depth.get(view_name)
        if current is None or reference is None:
            continue
        for object_id, mask in masks.items():
            value = difference(current, reference, mask)
            if value is not None:
                out.setdefault(object_id, {})[view_name] = value
    return out


def regression_summary(current: Mapping[str, Any], accepted: Mapping[str, Any],
                       object_masks: Mapping[str, Mapping[str, Any]],
                       *, threshold_m: float = 0.02
                       ) -> dict[str, Any]:
    """Per-object depth change against the accepted render (paper A.2.3)."""
    per_object = per_object_residual(
        current.get("depth") or {}, accepted.get("depth") or {}, object_masks)
    implicated = {object_id: views for object_id, views in per_object.items()
                  if views and max(views.values()) >= threshold_m}
    return {"per_object_m": per_object, "implicated": implicated,
            "threshold_m": threshold_m}
