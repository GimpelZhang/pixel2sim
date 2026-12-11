#!/usr/bin/env python3
"""Phase 3 P3: render the 5 RoboCasa365 scene inputs (16 views, known cameras).

Runs in the isolated RoboCasa venv (mujoco 3.3.1 / robosuite master), not in the
p2s container environment:

    MUJOCO_GL=egl tools/run.sh /mnt/E/venvs/robocasa/bin/python \
        tools/phase3_render_scenes.py --scenes 2:1,4:3,5:5,7:7,9:9

The script builds a ``Kitchen`` environment for each (layout, style) pair, injects
16 cameras (12 orbit + 4 elevated) into the MJCF before compilation, renders RGB
with ``mujoco.Renderer``, and writes OpenCV K/T for exactly the compiled camera
poses.  Truth (body list, layout, camera poses) goes to ``_gt/<scene>/``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")

DEFAULT_OUT = Path("/mnt/E/pixel2sim/scenes_p3")
RESOLUTION = 512
ORBIT_ELEVATION = 25.0
TOP_ELEVATION = 70.0
DISTANCE = 4.6
LOOKAT = (0.0, 0.0, 1.0)


def _look_at_quat(az_deg: float, el_deg: float, distance: float,
                  lookat) -> tuple[list[float], list[float]]:
    """Camera eye and MJCF quaternion for an orbit pose around ``lookat``."""
    import numpy as np
    from scipy.spatial.transform import Rotation

    az = np.radians(az_deg)
    el = np.radians(el_deg)
    lookat = np.asarray(lookat, dtype=float)
    eye = lookat + distance * np.array([np.cos(el) * np.cos(az),
                                       np.cos(el) * np.sin(az),
                                       np.sin(el)])
    forward = lookat - eye
    forward /= np.linalg.norm(forward)
    up = np.array([0.0, 0.0, 1.0])
    right = np.cross(forward, up)
    if np.linalg.norm(right) < 1e-8:
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    # OpenCV: x right, y down, z forward.  MJCF looks along -z, y up.
    r_cv = np.stack([right, down, forward], axis=0)
    r_mj = r_cv @ np.diag([1.0, -1.0, -1.0])
    quat = Rotation.from_matrix(r_mj).as_quat()  # x y z w
    return eye.tolist(), [quat[3], quat[0], quat[1], quat[2]]


def _camera_specs(lookat, room_radius) -> list[dict]:
    # Cameras stay inside the room footprint: orbit near the walls at eye
    # height, elevated views above the counters but below the wall tops.
    orbit_distance = max(1.2, room_radius * 0.72)
    top_distance = max(1.8, room_radius * 1.05)
    specs = []
    for i in range(12):
        az = i * 30.0
        pos, quat = _look_at_quat(az, ORBIT_ELEVATION, orbit_distance, lookat)
        specs.append({"name": f"orbit{i:02d}", "pos": pos, "quat": quat})
    for i, az in enumerate((0.0, 90.0, 180.0, 270.0)):
        pos, quat = _look_at_quat(az, TOP_ELEVATION, top_distance, lookat)
        specs.append({"name": f"top{i:02d}", "pos": pos, "quat": quat})
    return specs


def _build_env(layout: int, style: int, seed: int,
               camera_specs: list[dict] | None = None,
               render_camera: str = "orbit00",
               free_specs: list[dict] | None = None):
    import robocasa  # noqa: F401  (imports the kitchen envs)
    from robocasa.environments.kitchen.kitchen import Kitchen
    from robosuite.utils.mjcf_utils import new_element

    cameras = camera_specs or []

    class CameraKitchen(Kitchen):
        def _load_model(self, attempt_num=1):
            super()._load_model(attempt_num)
            # Robosuite's _load_model stores the model on self and returns None.
            model = self.model
            if model is not None and not getattr(self, "_p3_cameras_added", False):
                for spec in cameras:
                    model.worldbody.append(new_element(
                        "camera", name=spec["name"],
                        pos=" ".join(f"{v:.9g}" for v in spec["pos"]),
                        quat=" ".join(f"{v:.9g}" for v in spec["quat"]),
                        fovy="45"))
                self._p3_cameras_added = True
            if model is not None and free_specs and not getattr(self, "_p3_objects_added", False):
                import xml.etree.ElementTree as ET
                for spec in free_specs:
                    body = ET.SubElement(model.worldbody, "body", {
                        "name": spec["name"],
                        "pos": " ".join(f"{v:.9g}" for v in spec["pos"]),
                    })
                    ET.SubElement(body, "freejoint", {"name": spec["name"] + "_joint"})
                    size = " ".join(f"{v:.9g}" for v in spec["size"])
                    ET.SubElement(body, "geom", {
                        "name": spec["name"] + "_geom", "type": spec["type"],
                        "size": size, "mass": "0.1",
                        "contype": "1", "conaffinity": "1",
                        "rgba": "0.8 0.3 0.2 1" if spec["type"] == "box"
                        else "0.2 0.5 0.8 1",
                    })
                self._p3_objects_added = True
            return model

    env = CameraKitchen(
        robots=["PandaOmron"], layout_and_style_ids=[(layout, style)],
        has_offscreen_renderer=False, use_camera_obs=False, seed=seed,
        render_camera=render_camera,
    )
    env.reset()
    # RoboCasa asserts exactly one robot.  It is not part of the target scene, so
    # hide its geoms from rendering by moving them to geom group 5 (off in the
    # default MjvOption); physics still includes it.
    import mujoco

    model = env.sim.model._model  # raw mujoco.MjModel
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if name.startswith("robot"):
            model.geom_group[geom_id] = 5
    return env


def _camera_matrices(model, view: dict) -> dict:
    import mujoco
    import numpy as np

    cam_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_CAMERA, view["name"])
    pos = np.asarray(model.cam_pos[cam_id], dtype=float)
    quat = np.asarray(model.cam_quat[cam_id], dtype=float)  # w x y z
    from scipy.spatial.transform import Rotation

    r_mj = Rotation.from_quat([quat[1], quat[2], quat[3], quat[0]]).as_matrix()
    r_cv = r_mj @ np.diag([1.0, -1.0, -1.0])
    t = np.eye(4)
    t[:3, :3] = r_cv
    t[:3, 3] = -r_cv @ pos
    fovy = float(np.degrees(model.cam_fovy[cam_id]))
    fy = RESOLUTION / (2.0 * np.tan(np.radians(fovy) / 2.0))
    k = np.array([[fy, 0.0, RESOLUTION / 2.0],
                  [0.0, fy, RESOLUTION / 2.0],
                  [0.0, 0.0, 1.0]])
    return {"name": view["name"], "K": k.tolist(),
            "T_world_to_cam": t.tolist(), "image_size": [RESOLUTION, RESOLUTION]}


def _truth(env) -> dict:
    import mujoco
    import numpy as np

    model = env.sim.model._model
    data = env.sim.data._data
    bodies = []
    for body_id in range(model.nbody):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id)
        if not name or name.startswith("robot"):
            continue
        bodies.append({"name": name,
                       "pos": np.asarray(data.xpos[body_id]).tolist()})
    joints = []
    for joint_id in range(model.njnt):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, joint_id)
        joints.append({"name": name,
                       "type": int(model.jnt_type[joint_id]),
                       "range": np.asarray(model.jnt_range[joint_id]).tolist()})
    return {"bodies": bodies, "joints": joints}


def _free_object_specs(env) -> list[dict]:
    """Two simple free objects placed on a counter for the C5 interaction test."""
    import mujoco
    import numpy as np

    model = env.sim.model._model
    data = env.sim.data._data
    mujoco.mj_forward(model, data)
    counter = None
    for body_id in range(model.nbody):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if name.startswith(("robot", "mobilebase", "gripper", "manipulator")):
            continue
        if "counter" in name or "island" in name:
            counter = np.asarray(data.xpos[body_id], dtype=float)
            break
    if counter is None:
        counter = np.asarray([0.0, 0.0, 0.0])
    x, y, _ = counter
    return [
        {"name": "p3_free_box", "type": "box", "size": [0.04, 0.04, 0.06],
         "pos": [float(x + 0.20), float(y), 0.96]},
        {"name": "p3_free_cylinder", "type": "cylinder", "size": [0.035, 0.075],
         "pos": [float(x - 0.20), float(y), 0.98]},
    ]


def _scene_bounds(env) -> tuple[list[float], float]:
    """Room center (from the floor) and usable interior radius (from walls)."""
    import mujoco
    import numpy as np

    model = env.sim.model._model
    data = env.sim.data._data
    mujoco.mj_forward(model, data)
    floor = None
    walls = []
    for body_id in range(model.nbody):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        pos = np.asarray(data.xpos[body_id], dtype=float)
        if name == "floor_room_main":
            floor = pos
        elif name.startswith("wall_") and "backing" not in name:
            walls.append(pos)
    if floor is None:
        floor = np.asarray([0.0, 0.0, 0.0])
    if walls:
        pts = np.asarray(walls)
        x_extent = float(pts[:, 0].max() - pts[:, 0].min())
        y_extent = float(pts[:, 1].max() - pts[:, 1].min())
        radius = max(1.0, 0.5 * min(x_extent, y_extent))
    else:
        radius = 2.0
    lookat = [float(floor[0]), float(floor[1]), 0.9]
    return lookat, radius


def render_scene(layout: int, style: int, out_root: Path, seed: int = 0) -> dict:
    import mujoco
    import numpy as np
    from PIL import Image

    # First build to measure the scene, then rebuild with cameras aimed at it.
    probe = _build_env(layout, style, seed, camera_specs=[],
                       render_camera="robot0_agentview_center")
    lookat, room_radius = _scene_bounds(probe)
    free_specs = _free_object_specs(probe)
    print(f"[scenes] layout {layout} lookat={lookat} room_radius={room_radius:.2f}",
          flush=True)
    env = _build_env(layout, style, seed,
                     camera_specs=_camera_specs(lookat, room_radius),
                     free_specs=free_specs)
    model = env.sim.model._model
    data = env.sim.data._data
    scene_id = f"robocasa_layout{layout:02d}_style{style:02d}"
    scene_dir = out_root / scene_id
    rgb_dir = scene_dir / "rgb"
    rgb_dir.mkdir(parents=True, exist_ok=True)

    # The default offscreen framebuffer is 640x480; enlarge it for 512x512.
    model.vis.global_.offwidth = max(int(model.vis.global_.offwidth), RESOLUTION)
    model.vis.global_.offheight = max(int(model.vis.global_.offheight), RESOLUTION)
    renderer = mujoco.Renderer(model, height=RESOLUTION, width=RESOLUTION)
    views = []
    for spec in _camera_specs(lookat, room_radius):
        renderer.update_scene(data, camera=spec["name"])
        image = renderer.render()
        # mujoco.Renderer returns a top-left origin image in current versions.
        Image.fromarray(np.asarray(image, dtype=np.uint8)).save(
            rgb_dir / f"{spec['name']}.png")
        views.append(_camera_matrices(model, spec))
    renderer.close()

    cameras = {"resolution": [RESOLUTION, RESOLUTION], "views": views}
    (scene_dir / "cameras.json").write_text(
        json.dumps(cameras, indent=2) + "\n", encoding="utf-8")
    (scene_dir / "scene_meta.json").write_text(json.dumps({
        "scene_id": scene_id, "source": "RoboCasa365",
        "layout": layout, "style": style, "seed": seed,
        "views": len(views), "resolution": RESOLUTION,
        "renderer": "mujoco.Renderer", "sensor_depth": False,
    }, indent=2) + "\n", encoding="utf-8")
    truth_dir = out_root / "_gt" / scene_id
    truth_dir.mkdir(parents=True, exist_ok=True)
    (truth_dir / "scene_truth.json").write_text(
        json.dumps(_truth(env), indent=2) + "\n", encoding="utf-8")
    # The compiled scene XML is useful for P-Pen scoring.
    try:
        mujoco.mj_saveLastXML(str(truth_dir / "scene.xml"), model, data)
    except Exception:
        pass
    return {"scene_id": scene_id, "views": len(views),
            "bodies": len(_truth(env)["bodies"])}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenes", required=True,
                        help="comma-separated layout:style pairs, e.g. 2:1,4:3")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    out_root = Path(args.out)
    results = []
    for item in args.scenes.split(","):
        layout, style = (int(v) for v in item.split(":"))
        print(f"[scenes] rendering layout {layout} style {style}", flush=True)
        results.append(render_scene(layout, style, out_root, args.seed))
        print(f"[scenes] done {results[-1]}", flush=True)
    (out_root / "render_report.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
