"""Phase 8 P1/P5: paper E.6 penetration metrics (manifold3d, d>0.005).

Definitions implemented (arXiv:2610.27690 v2 Appendix E.6):

* Fixed followers are merged into rigid links; each link mesh is split into
  connected components; coincident vertices are merged at ``1e-8 * D``
  (D = rest-state object diagonal); degenerate and duplicate faces are
  removed; closed manifold components are oriented outward; open components
  are rechecked after merging without hole filling.
* Every pair of link solids is intersected with ``manifold3d`` in double
  precision (``Mesh64``).  For intersection volume V and surface area A,
  penetration is detected when normalized intersection thickness
  ``d = 2V / (A * D) > 0.005``.  For scene cross-object pairs the normalizer
  is the smaller of the two objects' rest-state diagonals (conservative,
  documented in protocol.md).
* State sets: rest; 129 samples per joint across its range; lower/middle/
  upper combinations for at most five movable joints, otherwise 256 Sobol
  samples plus the all-upper corner; and five synchronized protocol states
  with the default signed 90-degree revolute excursion.  The any-state set is
  the union of penetrating objects across these state sets.

Two views are reported:

* ``ppen_percent`` — scene paper P-Pen primary column: percentage of ALL
  link-body pairs (no exemptions) whose solid intersection has d > 0.005 at
  rest;
* ``object_pair_percent`` — secondary object-pair-count column (collapsing
  link pairs to unique object-id pairs);
* per-object penetrating count for F6 ② (objects involved in any penetrating
  link pair over rest ∪ state sets).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

D_THRESHOLD = 0.005
VERTEX_MERGE_FRACTION = 1.0e-8
JOINT_SAMPLES = 129
PROTOCOL_REVOLUTE_RAD = math.radians(90.0)
PROTOCOL_SLIDE_M = 0.1
SOBOL_SAMPLES = 256
MAX_COMBINATION_JOINTS = 5


# --------------------------------------------------------------------------
# small geometry helpers
# --------------------------------------------------------------------------

def _rot_from_quat_wxyz(quat: Sequence[float]) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    w, x, y, z = [float(v) for v in quat]
    return Rotation.from_quat([x, y, z, w]).as_matrix()


def _transform_matrix(rot: np.ndarray, trans: np.ndarray) -> np.ndarray:
    out = np.zeros((3, 4), dtype=np.float64)
    out[:, :3] = rot
    out[:, 3] = trans
    return out


def _signed_volume(vertices: np.ndarray, faces: np.ndarray) -> float:
    if len(faces) == 0:
        return 0.0
    tri = vertices[faces]
    return float(np.sum(np.einsum("ij,ij->i", tri[:, 0],
                                  np.cross(tri[:, 1], tri[:, 2]))) / 6.0)


def _face_areas(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    if len(faces) == 0:
        return np.zeros(0, dtype=np.float64)
    tri = vertices[faces]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    return 0.5 * np.linalg.norm(cross, axis=1)


def merge_coincident_vertices(vertices: np.ndarray, faces: np.ndarray,
                              tolerance: float) -> tuple[np.ndarray, np.ndarray]:
    """Cluster vertices closer than ``tolerance`` (grid neighborhood search)."""
    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    count = len(vertices)
    if count == 0 or tolerance <= 0:
        return vertices, faces
    cells: dict[tuple[int, int, int], list[int]] = {}
    parent = list(range(count))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for index, point in enumerate(vertices):
        cell = tuple(int(math.floor(float(v) / tolerance)) for v in point)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for other in cells.get((cell[0] + dx, cell[1] + dy,
                                            cell[2] + dz), ()):
                        if np.linalg.norm(point - vertices[other]) <= tolerance:
                            union(index, other)
        cells.setdefault(cell, []).append(index)
    roots: dict[int, int] = {}
    remap = np.empty(count, dtype=np.int64)
    merged_vertices = []
    for index in range(count):
        root = find(index)
        if root not in roots:
            roots[root] = len(merged_vertices)
            merged_vertices.append(vertices[root])
        remap[index] = roots[root]
    merged_faces = remap[faces] if len(faces) else faces
    return np.asarray(merged_vertices, dtype=np.float64), merged_faces


def _clean_and_split_components(vertices: np.ndarray, faces: np.ndarray,
                                diagonal: float
                                ) -> tuple[list[dict[str, Any]], int, int]:
    """E.6 preprocessing: merge, drop degenerate/duplicates, split, orient.

    Returns ``(closed_components, open_component_count, dropped_faces)``.
    Each closed component dict carries ``vertices``/``faces`` (outward
    oriented) and its signed volume.
    """
    tolerance = VERTEX_MERGE_FRACTION * max(float(diagonal), 1e-9)
    merged_vertices, merged_faces = merge_coincident_vertices(
        np.asarray(vertices, dtype=np.float64),
        np.asarray(faces, dtype=np.int64), tolerance)
    kept: list[tuple[int, int, int]] = []
    seen: set[tuple[int, int, int]] = set()
    dropped = 0
    for face in merged_faces:
        a, b, c = int(face[0]), int(face[1]), int(face[2])
        if a == b or b == c or a == c:
            dropped += 1
            continue
        area = _face_areas(merged_vertices, np.asarray([[a, b, c]], dtype=np.int64))[0]
        if area <= 1e-18:
            dropped += 1
            continue
        key = tuple(sorted((a, b, c)))
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        kept.append((a, b, c))
    if not kept:
        return [], 0, dropped
    kept_faces = np.asarray(kept, dtype=np.int64)

    # connected components via shared vertices
    parent = list(range(len(merged_vertices)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for face in kept_faces:
        union(int(face[0]), int(face[1]))
        union(int(face[1]), int(face[2]))
    comp_faces: dict[int, list[int]] = {}
    for idx, face in enumerate(kept_faces):
        comp_faces.setdefault(find(int(face[0])), []).append(idx)

    closed: list[dict[str, Any]] = []
    open_count = 0
    for indices in comp_faces.values():
        faces_c = kept_faces[indices]
        oriented = _orient_component(faces_c)
        if oriented is None:
            open_count += 1
            continue
        faces_o = oriented
        used_vertices = np.unique(faces_o)
        mapping = {int(old): new for new, old in enumerate(used_vertices)}
        remap = np.vectorize(mapping.get)(faces_o)
        verts_c = merged_vertices[used_vertices]
        volume = _signed_volume(verts_c, remap)
        if volume < 0:
            remap = remap[:, [0, 2, 1]]
            volume = -volume
        if volume <= 1e-18:
            open_count += 1
            continue
        closed.append({"vertices": verts_c, "faces": remap,
                       "volume": float(volume)})
    return closed, open_count, dropped


def _orient_component(faces: np.ndarray) -> np.ndarray | None:
    """Return consistently oriented faces, or None if not a closed 2-manifold."""
    faces = np.asarray(faces, dtype=np.int64)
    edge_map: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for face_index, (a, b, c) in enumerate(faces):
        for u, v in ((int(a), int(b)), (int(b), int(c)), (int(c), int(a))):
            key = (u, v) if u < v else (v, u)
            edge_map.setdefault(key, []).append(
                (face_index, 1 if u < v else -1))
    for entries in edge_map.values():
        if len(entries) != 2:
            return None  # open boundary or non-manifold edge
    adjacency: list[list[tuple[int, bool]]] = [[] for _ in range(len(faces))]
    for entries in edge_map.values():
        (fa, da), (fb, db) = entries
        if fa == fb:
            return None
        # opposite directed edges required for consistent orientation
        same = (da == db)
        adjacency[fa].append((fb, same))
        adjacency[fb].append((fa, same))
    flip = [None] * len(faces)
    for start in range(len(faces)):
        if flip[start] is not None:
            continue
        flip[start] = False
        stack = [start]
        while stack:
            current = stack.pop()
            for neighbor, same in adjacency[current]:
                need = flip[current] ^ same
                if flip[neighbor] is None:
                    flip[neighbor] = need
                    stack.append(neighbor)
                elif flip[neighbor] != need:
                    return None  # non-orientable
    out = faces.copy()
    for index, should_flip in enumerate(flip):
        if should_flip:
            out[index] = out[index][[0, 2, 1]]
    return out


# --------------------------------------------------------------------------
# scene link extraction
# --------------------------------------------------------------------------

def _find(parent: list[int], a: int) -> int:
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


def _manifold_from_component(vertices: np.ndarray, faces: np.ndarray):
    import manifold3d

    mesh = manifold3d.Mesh64(
        vert_properties=np.ascontiguousarray(vertices, dtype=np.float64),
        tri_verts=np.ascontiguousarray(faces, dtype=np.uint32))
    try:
        manifold = manifold3d.Manifold(mesh)
    except Exception:
        return None
    if manifold.is_empty():
        return None
    return manifold


class SceneLinks:
    """Parsed scene links with preprocessed local solid components."""

    def __init__(self, scene_xml: str | Path):
        import mujoco

        self.scene_xml = str(scene_xml)
        self._mujoco = mujoco
        self.model = mujoco.MjModel.from_xml_path(self.scene_xml)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_forward(self.model, self.data)
        model = self.model
        body_count = int(model.nbody)
        body_names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, i) or f"body{i}"
                      for i in range(body_count)]
        # Fixed followers (bodies without any joint) merge into parent's link.
        parent = list(range(body_count))
        for body in range(1, body_count):
            if int(model.body_jntnum[body]) == 0:
                ra = _find(parent, body)
                rb = _find(parent, int(model.body_parentid[body]))
                parent[ra] = rb
        rest_rot = [_rot_from_quat_wxyz(self.data.xquat[b]) for b in range(body_count)]
        rest_pos = [np.asarray(self.data.xpos[b], dtype=np.float64)
                    for b in range(body_count)]
        self._rest_rot, self._rest_pos = rest_rot, rest_pos

        # Gather local-anchor-frame geometry per anchor body.
        raw: dict[int, list[tuple[np.ndarray, np.ndarray]]] = {}
        for geom_id in range(int(model.ngeom)):
            if int(model.geom_type[geom_id]) != int(mujoco.mjtGeom.mjGEOM_MESH):
                continue
            if int(model.geom_group[geom_id]) != 2 and not (
                    int(model.geom_contype[geom_id]) == 0
                    and int(model.geom_conaffinity[geom_id]) == 0):
                continue
            mesh_id = int(model.geom_dataid[geom_id])
            if mesh_id < 0:
                continue
            v_adr = int(model.mesh_vertadr[mesh_id])
            v_num = int(model.mesh_vertnum[mesh_id])
            f_adr = int(model.mesh_faceadr[mesh_id])
            f_num = int(model.mesh_facenum[mesh_id])
            verts = np.asarray(model.mesh_vert[v_adr:v_adr + v_num], dtype=np.float64)
            faces = np.asarray(model.mesh_face[f_adr:f_adr + f_num], dtype=np.int64)
            g_rot = _rot_from_quat_wxyz(model.geom_quat[geom_id])
            g_pos = np.asarray(model.geom_pos[geom_id], dtype=np.float64)
            verts_body = verts @ g_rot.T + g_pos
            body = int(model.geom_bodyid[geom_id])
            # Phase 8 P6: the deterministic visual-only backdrop is not a
            # reconstructed link solid; exclude it from penetration counts.
            if body_names[body].startswith("p8_backdrop"):
                continue
            anchor = _find(parent, body)
            # world rest -> anchor local: R_a^T (world - t_a)
            world = verts_body @ rest_rot[body].T + rest_pos[body]
            # Fixed child chain: anchor's rest transform maps anchor frame to world.
            verts_anchor = (world - rest_pos[anchor]) @ rest_rot[anchor]
            raw.setdefault(anchor, []).append((verts_anchor, faces))

        # Object diagonals from rest-world geometry of all anchors per object.
        anchor_object: dict[int, str] = {}
        anchor_verts: dict[int, np.ndarray] = {}
        anchor_faces: dict[int, np.ndarray] = {}
        for anchor, chunks in raw.items():
            verts = np.concatenate([c[0] for c in chunks], axis=0)
            faces_list = []
            offset = 0
            for v, f in chunks:
                faces_list.append(f + offset)
                offset += len(v)
            faces = np.concatenate(faces_list, axis=0)
            anchor_verts[anchor] = verts
            anchor_faces[anchor] = faces
            name = body_names[anchor]
            anchor_object[anchor] = name.split("__", 1)[0] if "__" in name else name
        world_bbox: dict[str, list[np.ndarray]] = {}
        for anchor, verts in anchor_verts.items():
            world = verts @ rest_rot[anchor].T + rest_pos[anchor]
            world_bbox.setdefault(anchor_object[anchor], []).append(world)
        self.object_diagonal: dict[str, float] = {}
        for object_id, chunks in world_bbox.items():
            stacked = np.concatenate(chunks, axis=0)
            lo, hi = stacked.min(axis=0), stacked.max(axis=0)
            self.object_diagonal[object_id] = float(np.linalg.norm(hi - lo))

        self.links: list[dict[str, Any]] = []
        self.unmeasured_components: dict[str, int] = {}
        for anchor in sorted(anchor_verts):
            object_id = anchor_object[anchor]
            diagonal = self.object_diagonal.get(object_id, 1.0)
            closed, open_count, dropped = _clean_and_split_components(
                anchor_verts[anchor], anchor_faces[anchor], diagonal)
            if open_count:
                self.unmeasured_components[f"{object_id}::{body_names[anchor]}"] = open_count
            components = []
            for component in closed:
                manifold = _manifold_from_component(component["vertices"],
                                                    component["faces"])
                if manifold is None:
                    continue
                components.append({
                    "manifold": manifold,
                    "volume": component["volume"],
                    "vertices": component["vertices"],
                    "faces": component["faces"],
                })
            if not components:
                self.unmeasured_components[f"{object_id}::{body_names[anchor]}"] = \
                    self.unmeasured_components.get(
                        f"{object_id}::{body_names[anchor]}", 0) + 1
                continue
            self.links.append({
                "id": f"{object_id}::{body_names[anchor]}",
                "object_id": object_id,
                "anchor_body_id": int(anchor),
                "anchor_body_name": body_names[anchor],
                "components": components,
                "dropped_faces": dropped,
            })

        # Joints (hinge/slide only) grouped by object id.
        self.joints: dict[str, list[dict[str, Any]]] = {}
        for joint_id in range(int(model.njnt)):
            jtype = int(model.jnt_type[joint_id])
            if jtype not in (int(mujoco.mjtJoint.mjJNT_HINGE),
                             int(mujoco.mjtJoint.mjJNT_SLIDE)):
                continue
            body = int(model.jnt_bodyid[joint_id])
            name = body_names[body]
            object_id = name.split("__", 1)[0] if "__" in name else name
            limited = bool(model.jnt_limited[joint_id])
            if limited:
                lo, hi = [float(v) for v in model.jnt_range[joint_id]]
            else:
                if jtype == int(mujoco.mjtJoint.mjJNT_HINGE):
                    lo, hi = -math.pi, math.pi
                else:
                    lo, hi = -0.5, 0.5
            self.joints.setdefault(object_id, []).append({
                "id": int(joint_id),
                "name": mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT,
                                          joint_id) or f"joint{joint_id}",
                "body_id": body,
                "qposadr": int(model.jnt_qposadr[joint_id]),
                "type": "hinge" if jtype == int(mujoco.mjtJoint.mjJNT_HINGE)
                        else "slide",
                "limited": limited,
                "low": lo,
                "high": hi,
                "rest": float(model.qpos0[int(model.jnt_qposadr[joint_id])]),
            })

    def body_poses(self) -> tuple[list[np.ndarray], list[np.ndarray]]:
        count = int(self.model.nbody)
        rots = [_rot_from_quat_wxyz(self.data.xquat[b]) for b in range(count)]
        poss = [np.asarray(self.data.xpos[b], dtype=np.float64)
                for b in range(count)]
        return rots, poss

    def reset_qpos(self) -> None:
        self.data.qpos[:] = self.model.qpos0[:]
        self._mujoco.mj_forward(self.model, self.data)

    def forward(self) -> None:
        self._mujoco.mj_forward(self.model, self.data)

    def world_manifolds(self, rots: list[np.ndarray],
                        poss: list[np.ndarray]
                        ) -> dict[str, list[tuple[Any, tuple[float, ...]]]]:
        """Transform each link's local components to world manifolds + AABBs."""
        out: dict[str, list[tuple[Any, tuple[float, ...]]]] = {}
        for link in self.links:
            body = link["anchor_body_id"]
            matrix = _transform_matrix(rots[body], poss[body])
            items = []
            for component in link["components"]:
                world = component["manifold"].transform(matrix)
                box = tuple(float(v) for v in world.bounding_box())
                items.append((world, box))
            out[link["id"]] = items
        return out


def _aabb_overlap(box_a: tuple[float, ...], box_b: tuple[float, ...],
                  eps: float = 1e-9) -> bool:
    # bounding_box() returns (xmin, ymin, zmin, xmax, ymax, zmax)
    return (box_a[0] <= box_b[3] + eps and box_b[0] <= box_a[3] + eps
            and box_a[1] <= box_b[4] + eps and box_b[1] <= box_a[4] + eps
            and box_a[2] <= box_b[5] + eps and box_b[2] <= box_a[5] + eps)


def _intersection_thickness(manifold_a: Any, box_a: tuple[float, ...],
                            manifold_b: Any, box_b: tuple[float, ...],
                            diagonal: float, threshold: float = D_THRESHOLD
                            ) -> dict[str, Any]:
    """Intersect two world manifolds; return max d over intersection shells."""
    if not _aabb_overlap(box_a, box_b):
        return {"intersects": False, "d": 0.0, "penetrating": False}
    try:
        inter = manifold_a ^ manifold_b
    except Exception as exc:
        return {"intersects": False, "d": 0.0, "penetrating": False,
                "error": f"{type(exc).__name__}: {exc}"}
    if inter.is_empty():
        return {"intersects": False, "d": 0.0, "penetrating": False}
    best_d = 0.0
    total_volume = 0.0
    total_area = 0.0
    shells = 0
    try:
        parts = inter.decompose()
    except Exception:
        parts = [inter]
    for part in parts:
        if part.is_empty():
            continue
        volume = float(part.volume())
        area = float(part.surface_area())
        if volume <= 0.0 or area <= 0.0:
            continue
        shells += 1
        total_volume += volume
        total_area += area
        d = 2.0 * volume / (area * max(diagonal, 1e-12))
        best_d = max(best_d, d)
    return {
        "intersects": shells > 0,
        "d": float(best_d),
        "volume": float(total_volume),
        "area": float(total_area),
        "shells": shells,
        "penetrating": bool(best_d > threshold),
        "diagonal_m": float(diagonal),
    }


def _link_pair_diagonal(links_by_id: Mapping[str, Mapping[str, Any]],
                        diagonals: Mapping[str, float],
                        id_a: str, id_b: str) -> float:
    oa = str(links_by_id[id_a]["object_id"])
    ob = str(links_by_id[id_b]["object_id"])
    da = float(diagonals.get(oa) or 1.0)
    db = float(diagonals.get(ob) or 1.0)
    return min(da, db)


def _evaluate_pairs(scene: SceneLinks,
                    pair_ids: Sequence[tuple[str, str]],
                    *,
                    threshold: float = D_THRESHOLD,
                    world_cache: dict[str, list[tuple[Any, tuple[float, ...]]]] | None = None
                    ) -> dict[str, Any]:
    links_by_id = {link["id"]: link for link in scene.links}
    if world_cache is None:
        rots, poss = scene.body_poses()
        world_cache = scene.world_manifolds(rots, poss)
    results: list[dict[str, Any]] = []
    penetrating_pairs: list[dict[str, Any]] = []
    object_pairs_total = set()
    object_pairs_penetrating = set()
    involved_objects: set[str] = set()
    for id_a, id_b in pair_ids:
        object_a = str(links_by_id[id_a]["object_id"])
        object_b = str(links_by_id[id_b]["object_id"])
        key_objects = tuple(sorted((object_a, object_b)))
        object_pairs_total.add(key_objects)
        diagonal = _link_pair_diagonal(links_by_id, scene.object_diagonal,
                                       id_a, id_b)
        best = {"intersects": False, "d": 0.0, "penetrating": False}
        for world_a, box_a in world_cache.get(id_a, ()):
            for world_b, box_b in world_cache.get(id_b, ()):
                result = _intersection_thickness(world_a, box_a, world_b, box_b,
                                                 diagonal, threshold)
                if result.get("d", 0.0) > best.get("d", 0.0):
                    best = result
                elif result.get("penetrating") and not best.get("penetrating"):
                    best = result
        if best.get("penetrating"):
            involved_objects.add(object_a)
            involved_objects.add(object_b)
            object_pairs_penetrating.add(key_objects)
            entry = {
                "link_a": id_a, "link_b": id_b,
                "object_a": object_a, "object_b": object_b,
                "body_a": links_by_id[id_a]["anchor_body_name"],
                "body_b": links_by_id[id_b]["anchor_body_name"],
                **best,
            }
            penetrating_pairs.append(entry)
            results.append(entry)
    total = len(pair_ids)
    return {
        "total_link_pairs": total,
        "penetrating_link_pairs": len(penetrating_pairs),
        "ppen_percent": (100.0 * len(penetrating_pairs) / total) if total else 0.0,
        "total_object_pairs": len(object_pairs_total),
        "penetrating_object_pairs": len(object_pairs_penetrating),
        "object_pair_percent": (100.0 * len(object_pairs_penetrating)
                                / len(object_pairs_total))
        if object_pairs_total else 0.0,
        "penetrating_objects": sorted(involved_objects),
        "details": sorted(penetrating_pairs,
                          key=lambda d: (-float(d.get("d", 0.0)),
                                         d["link_a"], d["link_b"])),
    }


def all_link_pairs(scene: SceneLinks) -> list[tuple[str, str]]:
    ids = [link["id"] for link in scene.links]
    return [(ids[i], ids[j]) for i in range(len(ids))
            for j in range(i + 1, len(ids))]


def _state_plan(scene: SceneLinks, object_id: str) -> list[tuple[str, dict[int, float]]]:
    """Enumerate state sets for one object (others held at rest)."""
    joints = list(scene.joints.get(object_id) or [])
    states: list[tuple[str, dict[int, float]]] = []
    if not joints:
        return states
    for joint in joints:
        values = np.linspace(joint["low"], joint["high"], JOINT_SAMPLES)
        for value in values:
            states.append(("sweeps", {joint["qposadr"]: float(value)}))
    if len(joints) <= MAX_COMBINATION_JOINTS:
        levels = [[j["low"], 0.5 * (j["low"] + j["high"]), j["high"]]
                  for j in joints]
        import itertools

        for combo in itertools.product(*levels):
            states.append(("combinations",
                           {j["qposadr"]: float(v)
                            for j, v in zip(joints, combo)}))
    else:
        from scipy.stats import qmc

        sobol = qmc.Sobol(d=len(joints), scramble=False).random(SOBOL_SAMPLES)
        for row in np.vstack([sobol, np.ones((1, len(joints)))]):
            values = {}
            for joint, fraction in zip(joints, row):
                values[joint["qposadr"]] = float(
                    joint["low"] + fraction * (joint["high"] - joint["low"]))
            states.append(("combinations", values))
    # Five synchronized protocol states: signed default excursion per joint
    # relative to its rest value, clamped to the declared joint range.
    for fraction in (-1.0, -0.5, 0.0, 0.5, 1.0):
        values = {}
        for joint in joints:
            values[joint["qposadr"]] = protocol_joint_value(joint, fraction)
        states.append(("protocol", values))
    return states


def protocol_joint_value(joint: Mapping[str, Any], fraction: float) -> float:
    """Signed protocol excursion around the joint's rest value, clamped."""
    excursion = (PROTOCOL_REVOLUTE_RAD if joint["type"] == "hinge"
                 else PROTOCOL_SLIDE_M)
    rest = float(joint.get("rest", 0.0))
    raw = rest + float(fraction) * excursion
    return float(min(max(raw, float(joint["low"])), float(joint["high"])))


def evaluate_scene_v1(scene_xml: str | Path, *,
                      min_volume_m3: float = 1e-12) -> dict[str, Any]:
    """v1 Table 5 P-Pen variant (old definition, delta comparison only).

    v1 definition (arXiv:2610.27690v1 §4.1): "the proportion of reconstructed
    articulated objects whose constituent parts intersect".  v1 gives no
    intersection threshold, so this implementation uses manifold3d in double
    precision and counts an object as intersecting when any pair of its own
    link solids has a strictly positive intersection volume above
    ``min_volume_m3`` (1e-12 m^3, disclosed).  Rest state only.

    This number is NOT comparable in absolute terms with v2 protocol runs
    (v1 used known cameras); it is reported only for the w/o both -> full
    delta comparison against v1 Table 5 (45.41 -> 0.67).
    """
    scene = SceneLinks(scene_xml)
    links_by_id = {link["id"]: link for link in scene.links}
    scene.reset_qpos()
    rots, poss = scene.body_poses()
    world = scene.world_manifolds(rots, poss)

    objects_with_links = sorted({link["object_id"] for link in scene.links})
    # v1 "constituent parts": all solid components of an object, including
    # multiple components inside one link (e.g. a box union in a single link).
    object_parts: dict[str, list[dict[str, Any]]] = {
        oid: [] for oid in objects_with_links}
    for link in scene.links:
        world_items = world.get(link["id"], [])
        for comp_index, (manifold, box) in enumerate(world_items):
            object_parts[str(link["object_id"])].append({
                "link_id": link["id"],
                "link_object_id": str(link["object_id"]),
                "body": link["anchor_body_name"],
                "manifold": manifold,
                "box": box,
            })

    intersecting_objects: list[str] = []
    details: list[dict[str, Any]] = []
    for object_id in objects_with_links:
        parts = object_parts.get(object_id) or []
        hit = None
        for i in range(len(parts)):
            if hit is not None:
                break
            for j in range(i + 1, len(parts)):
                part_a, part_b = parts[i], parts[j]
                if not _aabb_overlap(part_a["box"], part_b["box"]):
                    continue
                try:
                    inter = part_a["manifold"] ^ part_b["manifold"]
                except Exception:
                    continue
                if inter.is_empty():
                    continue
                try:
                    shells = inter.decompose()
                except Exception:
                    shells = [inter]
                best_volume = 0.0
                found = False
                for part in shells:
                    if part.is_empty():
                        continue
                    volume = float(part.volume())
                    if volume > best_volume:
                        best_volume = volume
                    if volume > min_volume_m3:
                        found = True
                if found:
                    hit = {
                        "object_id": object_id,
                        "link_a": part_a["link_id"],
                        "link_b": part_b["link_id"],
                        "body_a": part_a["body"], "body_b": part_b["body"],
                        "intersection_volume_m3": best_volume,
                    }
                    break
        if hit is not None:
            intersecting_objects.append(object_id)
            details.append(hit)
    total = len(objects_with_links)
    return {
        "definition": "v1_table5_object_constituent_parts_intersect",
        "ppen_v1_percent": (100.0 * len(intersecting_objects) / total) if total else 0.0,
        "total_objects": total,
        "objects_with_self_intersection": len(intersecting_objects),
        "intersecting_objects": intersecting_objects,
        "min_intersection_volume_m3": float(min_volume_m3),
        "details": details,
        "comparable_absolute": False,
        "note": "v1 old definition/protocol (known cameras); use delta only",
    }


def evaluate_scene(scene_xml: str | Path, *,
                   state_mode: str = "rest",
                   threshold: float = D_THRESHOLD,
                   max_pairs_states: int | None = None) -> dict[str, Any]:
    """Evaluate paper E.6 penetration for one scene.

    ``state_mode`` = ``"rest"`` evaluates only the rest state (fast; primary
    paper P-Pen) or ``"all"`` also evaluates the E.6 state sets per object
    (129 joint samples, combinations, five protocol states) to produce the
    any-state penetrating object union for F6 ②.
    """
    scene = SceneLinks(scene_xml)
    pair_ids = all_link_pairs(scene)
    scene.reset_qpos()
    rots, poss = scene.body_poses()
    rest = _evaluate_pairs(scene, pair_ids, threshold=threshold)
    rest["state_mode"] = "rest"
    result: dict[str, Any] = {
        "scene_xml": str(scene_xml),
        "scene_id": Path(scene_xml).parent.parent.name,
        "state_mode": state_mode,
        "d_threshold": float(threshold),
        "normalizer": "min(object rest diagonals) for cross-object pairs",
        "objects": {oid: {"diagonal_m": float(diag),
                          "n_joints": len(scene.joints.get(oid) or [])}
                    for oid, diag in sorted(scene.object_diagonal.items())},
        "n_links": len(scene.links),
        "links": [{
            "id": link["id"], "object_id": link["object_id"],
            "anchor_body": link["anchor_body_name"],
            "components": len(link["components"]),
        } for link in scene.links],
        "unmeasured_components": dict(sorted(scene.unmeasured_components.items())),
        "rest": rest,
        "ppen_percent": rest["ppen_percent"],
        "object_pair_percent": rest["object_pair_percent"],
        "penetrating_objects_rest": rest["penetrating_objects"],
    }
    if state_mode != "all":
        result["penetrating_objects_any"] = list(rest["penetrating_objects"])
        result["states"] = {"states_evaluated": 1, "by_set": {"rest": 1}}
        return result

    links_by_id = {link["id"]: link for link in scene.links}
    pairs_by_object: dict[str, list[tuple[str, str]]] = {}
    for pair in pair_ids:
        oa = links_by_id[pair[0]]["object_id"]
        ob = links_by_id[pair[1]]["object_id"]
        pairs_by_object.setdefault(oa, []).append(pair)
        if ob != oa:
            pairs_by_object.setdefault(ob, []).append(pair)

    penetrating_pairs_any: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in rest["details"]:
        penetrating_pairs_any[(entry["link_a"], entry["link_b"])] = {
            **entry, "state": "rest"}
    involved = set(rest["penetrating_objects"])
    by_set_counts = {"rest": 1, "sweeps": 0, "combinations": 0, "protocol": 0}
    state_set_objects: dict[str, set[str]] = {
        "rest": set(rest["penetrating_objects"]), "sweeps": set(),
        "combinations": set(), "protocol": set()}
    states_evaluated = 1
    aborted = False
    for object_id in sorted(scene.joints):
        candidate_pairs = pairs_by_object.get(object_id) or []
        if not candidate_pairs:
            continue
        for kind, values in _state_plan(scene, object_id):
            if max_pairs_states is not None and states_evaluated >= max_pairs_states:
                aborted = True
                break
            scene.reset_qpos()
            for address, value in values.items():
                scene.data.qpos[address] = value
            scene.forward()
            rots, poss = scene.body_poses()
            # Only links touched by candidate pairs are transformed.
            cache: dict[str, list[tuple[Any, tuple[float, ...]]]] = {}
            for id_a, id_b in candidate_pairs:
                for link_id in (id_a, id_b):
                    if link_id not in cache:
                        link = links_by_id[link_id]
                        body = link["anchor_body_id"]
                        matrix = _transform_matrix(rots[body], poss[body])
                        items = []
                        for component in link["components"]:
                            world = component["manifold"].transform(matrix)
                            items.append((world, tuple(
                                float(v) for v in world.bounding_box())))
                        cache[link_id] = items
                pair_result = _evaluate_pairs(
                    scene, [(id_a, id_b)], threshold=threshold,
                    world_cache=cache)
                if pair_result["penetrating_link_pairs"]:
                    entry = {**pair_result["details"][0],
                             "state": f"{kind}:{object_id}"}
                    key = (id_a, id_b)
                    if key not in penetrating_pairs_any:
                        penetrating_pairs_any[key] = entry
                    involved.add(str(links_by_id[id_a]["object_id"]))
                    involved.add(str(links_by_id[id_b]["object_id"]))
                    state_set_objects[kind].add(
                        str(links_by_id[id_a]["object_id"]))
                    state_set_objects[kind].add(
                        str(links_by_id[id_b]["object_id"]))
            states_evaluated += 1
            by_set_counts[kind] += 1
        if aborted:
            break
    scene.reset_qpos()
    result["states"] = {
        "states_evaluated": states_evaluated,
        "aborted_at_limit": aborted,
        "by_set": by_set_counts,
        "penetrating_objects_by_set": {key: sorted(value)
                                       for key, value in state_set_objects.items()},
    }
    result["penetrating_objects_any"] = sorted(involved)
    result["penetrating_pairs_any"] = sorted(
        penetrating_pairs_any.values(),
        key=lambda d: (-float(d.get("d", 0.0)), d["link_a"], d["link_b"]))
    result["penetrating_pair_count_any"] = len(penetrating_pairs_any)
    return result


def evaluate_run(run_dir: str | Path, *, state_mode: str = "rest",
                 threshold: float = D_THRESHOLD) -> dict[str, Any]:
    xml = Path(run_dir) / "scene" / "scene.xml"
    if not xml.exists():
        return {"scene_id": Path(run_dir).name, "error": "missing scene.xml",
                "ppen_percent": None, "penetrating_objects_any": []}
    try:
        result = evaluate_scene(xml, state_mode=state_mode, threshold=threshold)
        result["run_dir"] = str(run_dir)
        return result
    except Exception as exc:
        return {"scene_id": Path(run_dir).name,
                "error": f"{type(exc).__name__}: {exc}",
                "ppen_percent": None, "penetrating_objects_any": []}
