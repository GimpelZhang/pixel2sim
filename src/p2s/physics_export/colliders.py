"""Convex collision-body generation (T6).

Rules:
  * imported NeoWorld links already carry collision hulls -> pass through;
  * a link made of exactly one box/cylinder/sphere -> direct primitive collider
    (native MuJoCo geoms are faster and more stable), regardless of pose;
  * anything else -> CoACD decomposition of the link's merged visual mesh,
    with the dataset's budget: threshold 0.03, <=20 hulls, <=64 vertices/hull;
  * volume ratio (union of hulls / original) must land in [0.85, 1.10];
    otherwise retry once at threshold 0.01 and report ``decomposition_poor``.

CoACD runs in a process pool (default: half the CPU cores).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import multiprocessing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import trimesh

from p2s.dsl.spec import Link, Pose, Solid
from p2s.physics_export.mesh_integrity import safe_convex_hull

PASSTHROUGH = ("box", "cylinder", "sphere")
DEFAULT_PARAMS = {"threshold": 0.03, "max_convex_hull": 20, "max_ch_vertex": 64}
RETRY_THRESHOLD = 0.01
VOLUME_RATIO_MIN = 0.85
VOLUME_RATIO_MAX = 1.10


@dataclass
class Collider:
    type: str                     # box | cylinder | sphere | mesh
    params: dict[str, Any] = field(default_factory=dict)
    pose: Pose = field(default_factory=Pose)
    path: str | None = None       # existing mesh file (imported assets)
    mesh: trimesh.Trimesh | None = None   # generated convex hull

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "params": self.params,
                "pose": {"xyz": list(self.pose.xyz), "rpy": list(self.pose.rpy)},
                "path": self.path}


def _solid_collider(solid: Solid) -> Collider | None:
    if solid.primitive == "mesh_file":
        return Collider("mesh", {"path": solid.params["path"]}, solid.pose,
                        path=solid.params["path"])
    if solid.primitive == "box":
        return Collider("box", {"size": list(solid.params["size"])}, solid.pose)
    if solid.primitive == "cylinder":
        return Collider("cylinder",
                        {"radius": solid.params["radius"],
                         "height": solid.params["height"]}, solid.pose)
    if solid.primitive == "sphere":
        return Collider("sphere", {"radius": solid.params["radius"]}, solid.pose)
    return None


def passthrough_collider(link: Link, ignore_override: bool = False) -> Collider | None:
    if link.collision_override is not None and not ignore_override:
        return None
    if len(link.solids) != 1:
        return None
    solid = link.solids[0]
    if solid.primitive not in PASSTHROUGH:
        return None
    return _solid_collider(solid)


def imported_colliders(link: Link, ignore_override: bool = False) -> list[Collider] | None:
    if link.collision_override is None or ignore_override:
        return None
    out = []
    for solid in link.collision_override:
        collider = _solid_collider(solid)
        if collider is not None:
            out.append(collider)
    return out


# --------------------------------------------------------------------------
# CoACD
# --------------------------------------------------------------------------

def _run_coacd(mesh: trimesh.Trimesh, params: dict[str, Any]) -> list[trimesh.Trimesh]:
    import coacd

    try:
        coacd.set_log_level("error")
    except Exception:
        pass
    cm = coacd.Mesh(np.asarray(mesh.vertices, dtype=np.float64),
                    np.asarray(mesh.faces, dtype=np.int32))
    parts = coacd.run_coacd(cm, **params)
    hulls = []
    for vertices, faces in parts:
        hull = trimesh.Trimesh(vertices=np.asarray(vertices, dtype=float).reshape(-1, 3),
                               faces=np.asarray(faces, dtype=np.int64).reshape(-1, 3),
                               process=True)
        if len(hull.faces):
            hulls.append(hull)
    return hulls


def _mesh_volume(mesh: trimesh.Trimesh) -> float:
    try:
        if mesh.is_watertight:
            return abs(float(mesh.volume))
        from p2s.physics_export.mesh_integrity import safe_convex_hull
        return abs(float(safe_convex_hull(mesh).volume))
    except Exception:
        return 0.0


def merged_volume(hulls: Iterable[trimesh.Trimesh]) -> float:
    hulls = [h for h in hulls if len(h.faces)]
    if not hulls:
        return 0.0
    if len(hulls) == 1:
        return _mesh_volume(hulls[0])
    try:
        union = trimesh.boolean.union(hulls, engine="manifold")
        if isinstance(union, trimesh.Trimesh):
            return _mesh_volume(union)
    except Exception:
        pass
    return sum(_mesh_volume(h) for h in hulls)


def check_decomposition(original: trimesh.Trimesh, hulls: list[trimesh.Trimesh]) -> dict[str, Any]:
    original_volume = _mesh_volume(original)
    hull_volume = merged_volume(hulls)
    ratio = hull_volume / original_volume if original_volume > 0 else float("nan")
    return {
        "original_volume": round(original_volume, 10),
        "hull_volume": round(hull_volume, 10),
        "ratio": round(ratio, 4) if np.isfinite(ratio) else None,
        "within_bounds": bool(np.isfinite(ratio)
                              and VOLUME_RATIO_MIN <= ratio <= VOLUME_RATIO_MAX),
    }


def _is_convex(shell: trimesh.Trimesh) -> bool:
    if not shell.is_watertight or len(shell.faces) == 0:
        return False
    hull_volume = float(safe_convex_hull(shell).volume)
    volume = abs(float(shell.volume))
    return hull_volume > 1e-12 and abs(volume - hull_volume) / hull_volume < 1e-4


def _decompose_shells(mesh: trimesh.Trimesh,
                      params: dict[str, Any]) -> list[trimesh.Trimesh]:
    if len(mesh.faces) > 200_000:
        try:
            mesh = mesh.simplify_quadric_decimation(200_000)
        except Exception:
            pass
    """Decompose each connected shell separately (plan: per solid).

    A shell that is already convex becomes its own hull without CoACD; this
    avoids the expensive preprocessing of self-intersecting multi-box links
    (e.g. a cabinet shell made of five overlapping boards).
    """
    shells = mesh.split(only_watertight=False, repair=False)
    if not shells:
        return []
    hulls: list[trimesh.Trimesh] = []
    for shell in shells:
        if len(shell.faces) == 0:
            continue
        if _is_convex(shell):
            hulls.append(safe_convex_hull(shell))
        else:
            hulls.extend(_run_coacd(shell, params))
    return hulls


def decompose_mesh(mesh: trimesh.Trimesh,
                   params: dict[str, Any] | None = None) -> tuple[list[trimesh.Trimesh], dict[str, Any]]:
    params = {**DEFAULT_PARAMS, **(params or {})}
    hulls = _decompose_shells(mesh, params)
    check = check_decomposition(mesh, hulls)
    used_threshold = params["threshold"]
    retried = False
    if not check["within_bounds"]:
        retry = dict(params, threshold=RETRY_THRESHOLD)
        hulls = _decompose_shells(mesh, retry)
        check = check_decomposition(mesh, hulls)
        used_threshold = RETRY_THRESHOLD
        retried = True
    check.update({"threshold_used": used_threshold, "retried": retried,
                  "hulls": len(hulls)})
    return hulls, check


def make_colliders(link: Link, visual_mesh: trimesh.Trimesh | None = None,
                   params: dict[str, Any] | None = None,
                   regenerate_imported: bool = False) -> tuple[list[Collider], list[dict[str, Any]]]:
    """Per-link collider generation (single-process; see build_colliders)."""
    imported = imported_colliders(link, ignore_override=regenerate_imported)
    if imported is not None:
        return imported, []
    direct = passthrough_collider(link, ignore_override=regenerate_imported)
    if direct is not None:
        return [direct], []
    if visual_mesh is None:
        raise ValueError(f"link {link.name!r} needs a visual mesh for CoACD")
    hulls, check = decompose_mesh(visual_mesh, params)
    colliders = [Collider("mesh", {}, Pose(), mesh=hull) for hull in hulls]
    findings = []
    if not check["within_bounds"]:
        findings.append({"category": "decomposition_poor", "link": link.name, **check})
    return colliders, findings


# --------------------------------------------------------------------------
# parallel driver + export
# --------------------------------------------------------------------------

def _isolated_worker(vertices, faces, params, conn) -> None:
    import os
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    try:
        mesh = trimesh.Trimesh(vertices=np.asarray(vertices),
                               faces=np.asarray(faces), process=False)
        hulls = _decompose_shells(mesh, params)
        conn.send([(h.vertices, h.faces) for h in hulls])
    except Exception:
        conn.send(None)


def _decompose_isolated(mesh: trimesh.Trimesh, params: dict[str, Any],
                        timeout: float = 20.0) -> tuple[list[trimesh.Trimesh], str | None]:
    """Run CoACD in a child process so a C++ assert/segfault cannot kill us."""
    from p2s.physics_export.mesh_integrity import safe_convex_hull

    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    process = ctx.Process(target=_isolated_worker,
                          args=(np.asarray(mesh.vertices), np.asarray(mesh.faces),
                                params, child))
    process.start()
    child.close()
    data = None
    if parent.poll(timeout):
        try:
            data = parent.recv()
        except EOFError:
            data = None
    else:
        process.terminate()
    parent.close()
    process.join(5)
    if process.is_alive():
        process.kill()
        process.join(2)
    if not data:
        print(f"[colliders] CoACD failed/timed out; convex hull fallback "
              f"({len(mesh.faces)} faces)", flush=True)
        return [safe_convex_hull(mesh)], (
            f"CoACD failed or exceeded {timeout:g}s; whole-link convex hull used "
            f"({len(mesh.faces)} faces)")
    return [trimesh.Trimesh(vertices=np.asarray(v), faces=np.asarray(f),
                            process=False) for v, f in data], None


def _worker(args: tuple[str, np.ndarray, np.ndarray, dict[str, Any]]):
    import os
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    name, vertices, faces, params = args
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    hulls, check = decompose_mesh(mesh, params)
    return name, [(np.asarray(h.vertices), np.asarray(h.faces)) for h in hulls], check


def build_colliders(spec, meshes: dict[str, trimesh.Trimesh],
                    params: dict[str, Any] | None = None,
                    workers: int | None = None,
                    regenerate_imported: bool = False) -> tuple[dict[str, list[Collider]],
                                                               list[dict[str, Any]]]:
    """Colliders for every link in ``spec``; CoACD is parallelised."""
    import os

    workers = workers or max(1, (os.cpu_count() or 2) // 2)
    results: dict[str, list[Collider]] = {}
    findings: list[dict[str, Any]] = []
    jobs = []
    for link in spec.links:
        imported = imported_colliders(link, ignore_override=regenerate_imported)
        if imported is not None:
            results[link.name] = imported
            continue
        direct = passthrough_collider(link, ignore_override=regenerate_imported)
        if direct is not None:
            results[link.name] = [direct]
            continue
        mesh = meshes.get(link.name)
        if mesh is None:
            raise ValueError(f"link {link.name!r} needs a visual mesh for CoACD")
        jobs.append((link.name, np.asarray(mesh.vertices), np.asarray(mesh.faces),
                     {**DEFAULT_PARAMS, **(params or {})}))

    if jobs:
        if regenerate_imported:
            # Dataset meshes can trigger a CoACD C++ assert/segfault; isolate
            # every link and fall back to its convex hull on failure.  Links of
            # one asset are decomposed in parallel.
            from concurrent.futures import ThreadPoolExecutor

            def run_job(job):
                name, vertices, faces, params_job = job
                mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
                hulls, fallback = _decompose_isolated(mesh, params_job)
                check = check_decomposition(mesh, hulls)
                check.update({"threshold_used": params_job["threshold"],
                              "retried": False, "hulls": len(hulls)})
                return (name, [(h.vertices, h.faces) for h in hulls], check,
                        fallback)

            with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
                outputs = list(pool.map(run_job, jobs))
            for name, _hulls, _check, fallback in outputs:
                if fallback:
                    findings.append({"category": "collider_fallback",
                                     "link": name, "reason": fallback})
        elif workers == 1 or len(jobs) == 1:
            outputs = [_worker(job) for job in jobs]
        else:
            # spawn avoids deadlocking after the parent imported CoACD and
            # created its OpenMP thread pool (fork + OpenMP is unsafe).
            ctx = multiprocessing.get_context("spawn")
            with ProcessPoolExecutor(max_workers=min(workers, len(jobs)),
                                     mp_context=ctx) as pool:
                outputs = list(pool.map(_worker, jobs))
        for name, hull_arrays, check, *_rest in outputs:
            results[name] = [Collider("mesh", {}, Pose(),
                                      mesh=trimesh.Trimesh(vertices=v, faces=f, process=False))
                             for v, f in hull_arrays]
            if not check["within_bounds"]:
                findings.append({"category": "decomposition_poor", "link": name, **check})
    return results, findings


def write_colliders(colliders: dict[str, list[Collider]], out_dir: str | Path) -> dict[str, list[str]]:
    """Write generated hulls to <out>/meshes/collision/<link>_<n>.obj."""
    out_dir = Path(out_dir) / "meshes" / "collision"
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, list[str]] = {}
    for link_name, items in colliders.items():
        paths = []
        for index, collider in enumerate(items):
            if collider.type != "mesh" or collider.mesh is None:
                continue
            path = out_dir / f"{link_name}_{index:02d}.obj"
            collider.mesh.export(path)
            collider.path = f"meshes/collision/{path.name}"
            paths.append(collider.path)
        written[link_name] = paths
    return written
