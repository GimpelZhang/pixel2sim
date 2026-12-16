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
# Phase 6 P1: widened from 45 deg so every planned fixture (including upper
# cabinets in the narrow layout05 room) is visible in >=2 views.
FOVY_DEG = 55.0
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
    # r_cv maps world vectors to OpenCV camera coordinates (rows: right, down,
    # forward).  MuJoCo's local-to-world camera matrix has columns
    # (right, -down, -forward), i.e. r_cv.T @ diag(1, -1, -1).  Using
    # r_cv @ diag(...) here transposed the rendered camera orientation
    # (Phase 6 P1 root cause: only symmetric poses such as az=90 matched).
    r_cv = np.stack([right, down, forward], axis=0)
    r_mj = r_cv.T @ np.diag([1.0, -1.0, -1.0])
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
                        fovy=f"{FOVY_DEG:g}"))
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
                        # Explicit visible group 0: the robot is hidden with
                        # group 5, and the free objects must never inherit it.
                        "group": "0",
                        "rgba": spec.get("rgba", "1 0 1 1"),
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


def _cv_camera_from_pose(pos, quat_wxyz, fovy_deg: float,
                          resolution: int = RESOLUTION) -> dict:
    """OpenCV K and world-to-camera T from a MuJoCo camera pose.

    ``quat_wxyz`` is the MuJoCo camera quaternion (local-to-world rotation
    ``r_mj``; MuJoCo cameras look along local -z with +y up).  A world point is
    expressed in OpenCV camera coordinates as
    ``diag(1, -1, -1) @ r_mj.T @ (P - pos)``.

    Phase 6 P1 root cause: the old code used ``r_mj @ diag(1,-1,-1)`` (wrong
    transpose order) and ``np.degrees(model.cam_fovy)`` although MuJoCo's
    ``cam_fovy`` is already in degrees.  Non-symmetric views were rendered with
    a transposed orientation and every focal length was off by ~1.35x.
    """
    import numpy as np
    from scipy.spatial.transform import Rotation

    pos = np.asarray(pos, dtype=float)
    quat = np.asarray(quat_wxyz, dtype=float)
    r_mj = Rotation.from_quat([quat[1], quat[2], quat[3], quat[0]]).as_matrix()
    r_cv = np.diag([1.0, -1.0, -1.0]) @ r_mj.T
    t = np.eye(4)
    t[:3, :3] = r_cv
    t[:3, 3] = -r_cv @ pos
    fy = resolution / (2.0 * np.tan(np.radians(float(fovy_deg)) / 2.0))
    k = np.array([[fy, 0.0, resolution / 2.0],
                  [0.0, fy, resolution / 2.0],
                  [0.0, 0.0, 1.0]])
    return {"K": k.tolist(), "T_world_to_cam": t.tolist(),
            "image_size": [resolution, resolution]}


def _camera_matrices(model, view: dict) -> dict:
    import mujoco
    import numpy as np

    cam_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_CAMERA, view["name"])
    fovy = float(model.cam_fovy[cam_id])
    pose = _cv_camera_from_pose(model.cam_pos[cam_id],
                                model.cam_quat[cam_id], fovy)
    return {"name": view["name"], "fovy_deg": fovy, **pose}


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


def _body_geoms(model, body_id: int) -> list[int]:
    """Geom ids belonging to ``body_id`` or any of its descendants."""
    parents = model.body_parentid
    bodies = set()
    for other in range(model.nbody):
        node = other
        while node != 0 and node != body_id:
            node = int(parents[node])
        if node == body_id:
            bodies.add(other)
    return [g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in bodies]


def _geom_world_aabb(model, data, geom_id: int):
    """World-frame AABB of one geom (8 transformed local AABB corners)."""
    import numpy as np

    aabb = np.asarray(model.geom_aabb[geom_id], dtype=float)
    lo, hi = aabb[:3] - aabb[3:], aabb[:3] + aabb[3:]
    corners = np.asarray([[x, y, z] for x in (lo[0], hi[0])
                          for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    rotation = np.asarray(data.geom_xmat[geom_id], dtype=float).reshape(3, 3)
    world = corners @ rotation.T + np.asarray(data.geom_xpos[geom_id], dtype=float)
    return world.min(axis=0), world.max(axis=0)


def _counter_top(env, lookat=None):
    """Best flat top surface at counter height: (x, y, top_z, footprint).

    Surfaces nearer the camera look-at point are preferred: a wall counter far
    from the orbit centre is often occluded by cabinets, which makes the
    injected free objects invisible.
    """
    import math

    import mujoco
    import numpy as np

    model = env.sim.model._model
    data = env.sim.data._data
    mujoco.mj_forward(model, data)
    best = None
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if name.startswith(("robot", "mobilebase", "gripper", "manipulator")):
            continue
        lo, hi = _geom_world_aabb(model, data, geom_id)
        height = hi[2] - lo[2]
        z_center = (hi[2] + lo[2]) / 2.0
        # A counter top is a wide, flat surface around 0.5-1.5 m; this rejects
        # hanging cabinets and tall bodies that merely have a matching name.
        if not (0.5 <= z_center <= 1.5) or height > 0.30:
            continue
        footprint = (hi[0] - lo[0]) * (hi[1] - lo[1])
        if footprint < 0.05:
            continue
        score = footprint * (1.5 if ("counter" in name or "island" in name) else 1.0)
        if lookat is not None:
            center = ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0)
            distance = math.dist((float(center[0]), float(center[1])),
                                 (float(lookat[0]), float(lookat[1])))
            score = score / (1.0 + distance)
        if best is None or score > best[0]:
            best = (score, lo, hi, name)
    if best is None:
        return 0.0, 0.0, 0.96, (0.4, 0.4), None
    _, lo, hi, name = best
    center = (lo + hi) / 2.0
    return (float(center[0]), float(center[1]), float(hi[2]),
            (float(hi[0] - lo[0]), float(hi[1] - lo[1])), name)


def _counter_candidates(env, lookat=None, limit: int = 8) -> list[tuple]:
    """Ranked flat counter-height surfaces, best first."""
    import math

    import mujoco
    import numpy as np

    model = env.sim.model._model
    data = env.sim.data._data
    mujoco.mj_forward(model, data)
    ranked = []
    for geom_id in range(model.ngeom):
        body_id = int(model.geom_bodyid[geom_id])
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, body_id) or ""
        if name.startswith(("robot", "mobilebase", "gripper", "manipulator")):
            continue
        lo, hi = _geom_world_aabb(model, data, geom_id)
        height = hi[2] - lo[2]
        z_center = (hi[2] + lo[2]) / 2.0
        if not (0.5 <= z_center <= 1.5) or height > 0.30:
            continue
        footprint = (hi[0] - lo[0]) * (hi[1] - lo[1])
        if footprint < 0.05:
            continue
        score = footprint * (1.5 if ("counter" in name or "island" in name) else 1.0)
        center = ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0)
        if lookat is not None:
            distance = math.dist((float(center[0]), float(center[1])),
                                 (float(lookat[0]), float(lookat[1])))
            score = score / (1.0 + distance)
        ranked.append((score, float(center[0]), float(center[1]), float(hi[2]),
                       float(hi[0] - lo[0]), float(hi[1] - lo[1]), name))
    ranked.sort(reverse=True)
    return ranked[:limit]


def _free_object_specs_on(candidate) -> list[dict]:
    _, x, y, top, width, depth, _ = candidate
    # 0.4 m apart along the counter's longer horizontal axis, clamped inward.
    if width >= depth:
        half = min(0.20, max(0.10, width / 2.0 - 0.08))
        first = [x - half, y]
        second = [x + half, y]
    else:
        half = min(0.20, max(0.10, depth / 2.0 - 0.08))
        first = [x, y - half]
        second = [x, y + half]
    return [
        {"name": "p3_free_box", "type": "box", "size": [0.04, 0.04, 0.06],
         "pos": [first[0], first[1], top + 0.06 + 0.002],
         "rgba": "0 1 0 1", "color": "green"},
        {"name": "p3_free_cylinder", "type": "cylinder", "size": [0.035, 0.075],
         "pos": [second[0], second[1], top + 0.075 + 0.002],
         "rgba": "0 0 1 1", "color": "blue"},
    ]


def _free_object_specs(env, lookat=None) -> list[dict]:
    """Two high-contrast free objects resting on the best counter top."""
    candidates = _counter_candidates(env, lookat)
    if not candidates:
        return _free_object_specs_on((0, 0.0, 0.0, 0.96, 0.4, 0.4, None))
    return _free_object_specs_on(candidates[0])


def _color_pixels(image, color: str) -> int:
    """Pixels of small components in the pure green/blue free-object colour.

    Large same-colour regions (blue floor tiles, green walls) are scenery, not
    the injected object; the gate counts only components up to 5000 px.
    """
    import numpy as np
    from scipy import ndimage

    rgb = np.asarray(image, dtype=np.float32)
    if rgb.max() > 1.5:
        rgb = rgb / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if color == "green":
        mask = (g > 0.20) & (g > 1.4 * r) & (g > 1.4 * b)
    else:
        mask = (b > 0.20) & (b > 1.4 * r) & (b > 1.4 * g)
    labels, count = ndimage.label(mask)
    total = 0
    for label in range(1, count + 1):
        area = int((labels == label).sum())
        if 30 <= area <= 5000:
            total += area
    return total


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
    print(f"[scenes] layout {layout} lookat={lookat} room_radius={room_radius:.2f}",
          flush=True)
    scene_id = f"robocasa_layout{layout:02d}_style{style:02d}"
    scene_dir = out_root / scene_id
    rgb_dir = scene_dir / "rgb"
    rgb_dir.mkdir(parents=True, exist_ok=True)
    camera_specs = _camera_specs(lookat, room_radius)
    candidates = _counter_candidates(probe, lookat)
    if not candidates:
        raise RuntimeError(f"no counter-height surface found for {scene_id}")

    # Try counter surfaces best-first until the visibility gate passes.  A wall
    # counter occluded by cabinets cannot provide a measurable free object.
    last_error = None
    env = None
    free_specs: list[dict] = []
    views: list[dict] = []
    free_report: list[dict] = []
    for candidate in candidates:
        free_specs = _free_object_specs_on(candidate)
        surface = candidate[6]
        env = _build_env(layout, style, seed, camera_specs=camera_specs,
                         free_specs=free_specs)
        model = env.sim.model._model
        data = env.sim.data._data
        model.vis.global_.offwidth = max(int(model.vis.global_.offwidth), RESOLUTION)
        model.vis.global_.offheight = max(int(model.vis.global_.offheight), RESOLUTION)
        renderer = mujoco.Renderer(model, height=RESOLUTION, width=RESOLUTION)
        views = []
        for spec in camera_specs:
            renderer.update_scene(data, camera=spec["name"])
            image = renderer.render()
            # mujoco.Renderer returns a top-left origin image in current versions.
            Image.fromarray(np.asarray(image, dtype=np.uint8)).save(
                rgb_dir / f"{spec['name']}.png")
            views.append(_camera_matrices(model, spec))
        renderer.close()

        # Visibility gate: a free object that is not rendered is not
        # measurable.  Every injected object must show its colour in at least
        # 3 views with more than 200 pixels.
        free_report = []
        visible_ok = True
        for spec in free_specs:
            counts = {}
            for view in views:
                path = rgb_dir / f"{view['name']}.png"
                with Image.open(path) as image:
                    counts[view["name"]] = _color_pixels(image, spec["color"])
            visible = sum(1 for value in counts.values() if value > 200)
            free_report.append({"name": spec["name"], "type": spec["type"],
                                "pos": spec["pos"], "size": spec["size"],
                                "color": spec["color"], "rgba": spec["rgba"],
                                "surface": surface,
                                "views_over_200px": visible, "pixels": counts})
            if visible < 3:
                visible_ok = False
                last_error = (f"free object {spec['name']} is not visible on "
                              f"{surface}: colour {spec['color']} exceeds "
                              f"200 px in only {visible} views "
                              f"(counts={sorted(counts.items())})")
                break
        if visible_ok:
            print(f"[scenes] {scene_id} free objects on {surface}", flush=True)
            break
        print(f"[scenes] {scene_id} candidate {surface} rejected: "
              f"{last_error}", flush=True)
    else:
        raise RuntimeError(last_error or "no counter candidate passed")

    import math

    separation = float(math.dist(free_specs[0]["pos"], free_specs[1]["pos"]))
    if abs(separation - 0.40) > 0.02:
        raise RuntimeError(f"free objects are {separation:.3f} m apart, not 0.40 m")
    (scene_dir / "free_objects.json").write_text(
        json.dumps({"scene_id": scene_id, "separation_m": separation,
                    "free_objects": free_report}, indent=2) + "\n",
        encoding="utf-8")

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
