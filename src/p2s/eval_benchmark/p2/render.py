"""Host orchestration for P3 benchmark / dev renders."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from p2s.eval_benchmark.p2.cameras import cameras_for_bbox, root_inverse, save_cameras

DEFAULT_TIMEOUT_S = 1800.0


class RenderError(RuntimeError):
    pass


def _blender_bin() -> str | None:
    return os.environ.get("P2S_BLENDER_BIN") or None


def _run_render(request: dict[str, Any], out_dir: Path, timeout: float,
                cwd: Path | None = None) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    job_dir = out_dir / ".render_job"
    job_dir.mkdir(parents=True, exist_ok=True)
    request_path = job_dir / "request.json"
    request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
    blender_bin = _blender_bin()
    entry = Path(__file__).resolve().parents[2] / "blender_worker" / "render_entry.py"
    if blender_bin:
        cmd = [blender_bin, "--background", "--python", str(entry), "--",
               "--request", str(request_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, cwd=str(cwd) if cwd else None)
    else:
        src_p2s = Path(__file__).resolve().parents[2]
        name = f"p2s-render-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        cmd = ["docker", "run", "--rm", "--name", name, "--network", "none",
               "--user", f"{os.getuid()}:{os.getgid()}",
               "-e", "HOME=/tmp", "-e", "PYTHONPATH=/opt/p2s/src",
               "-v", f"{src_p2s}:/opt/p2s/src/p2s:ro",
               "-v", f"{out_dir}:{out_dir}",
               "-v", "/mnt/E:/mnt/E",
               "p2s-blender:4.2.9", "/opt/blender/blender", "--background",
               "--python", "/opt/p2s/src/p2s/blender_worker/render_entry.py",
               "--", "--request", str(request_path)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True,
                           text=True)
            raise RenderError(f"Blender render timed out after {timeout:g}s",
                              ) from exc
        finally:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True,
                           text=True)
    result_path = out_dir / "result.json"
    payload = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
    if proc.returncode != 0 or not payload.get("ok"):
        tail = ((proc.stdout or "") + (proc.stderr or ""))[-4000:]
        raise RenderError(f"Blender render failed: {payload.get('error', 'no result')}\n{tail}")
    return payload


def _restore_mask_orientation(out: Path) -> None:
    """The benchmark glTF path expects top-down masks (the dev npz path differs).

    `render_entry._save_mask` writes the bottom-up EXR raster; for benchmark
    renders the PNG must be top-down like the RGB, so flip it back.
    """
    from PIL import Image
    paths = list((out / "gt" / "mask").glob("*.png"))
    paths += list((out / "gt" / "mask_parts").glob("*/*.png"))
    for path in paths:
        image = Image.open(path).convert("L")
        Image.fromarray(np.flipud(np.asarray(image))).save(path)


def render_benchmark(source_dir: str | Path, out_dir: str | Path,
                     resolution: int = 768, samples: int = 32,
                     timeout: float = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    source = Path(source_dir)
    out = Path(out_dir)
    articulation = json.loads((source / "articulation.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    for name in ("articulation.json", "meta.json"):
        if (source / name).exists():
            shutil.copy2(source / name, out / name)
    m_inv = root_inverse(articulation)
    links = []
    for link in articulation["links"]:
        mesh = link.get("mesh")
        if not mesh:
            raise RenderError(f"link {link['name']} has no mesh path")
        matrix = link.get("world_from_link_at_rest")
        if matrix is not None:
            matrix = (m_inv @ np.asarray(matrix, dtype=float)).tolist()
        links.append({"name": link["name"],
                      "meshes": [str((source / mesh).resolve())],
                      "matrix": matrix})
    bbox = articulation.get("bbox_object")
    if not bbox:
        raise RenderError("articulation.json lacks bbox_object")
    lo = np.asarray(bbox["min"], dtype=float)
    hi = np.asarray(bbox["max"], dtype=float)
    corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                        for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    corners = corners @ m_inv[:3, :3].T + m_inv[:3, 3]
    cameras = cameras_for_bbox(corners.min(axis=0), corners.max(axis=0),
                               resolution=resolution)
    save_cameras(cameras, out / "cameras.json")
    request = {"mode": "render", "out": str(out.resolve()),
               "cameras": str((out / "cameras.json").resolve()),
               "links": links, "render_rgb": True, "samples": samples}
    payload = _run_render(request, out, timeout)
    _restore_mask_orientation(out)
    return {"object_id": source.name, "out": str(out), "result": payload}


def render_dev(program_dir: str | Path, out_dir: str | Path,
               resolution: int = 768, timeout: float = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    from p2s.blender_worker.client import build
    from p2s.dsl.twin.scene import TwinProgram

    source = Path(program_dir)
    source_dir = source if source.is_dir() else source.parent
    out = Path(out_dir)
    program = source_dir / "program.py"
    if not program.exists():
        program = source
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(program, out / "program.py")
    # Programs may reference local assets (e.g. sheet.obj); keep them together.
    for asset in source_dir.iterdir():
        if asset.is_file() and asset.name != "program.py":
            shutil.copy2(asset, out / asset.name)

    build_dir = out / ".build"
    build(program, build_dir, timeout=timeout)
    scene = TwinProgram(program).evaluate()
    lo, hi = scene.bbox()
    cameras = cameras_for_bbox(lo.cpu().tolist(), hi.cpu().tolist(),
                               resolution=resolution)
    save_cameras(cameras, out / "cameras.json")
    links = []
    for link in scene.links:
        links.append({"name": link.name,
                      "npz": str((build_dir / "meshes" / "twin" /
                                  f"{link.name}.npz").resolve()),
                      "matrix": link.pose.detach().cpu().tolist()})
    request = {"mode": "render", "out": str(out.resolve()),
               "cameras": str((out / "cameras.json").resolve()),
               "links": links, "render_rgb": False, "samples": 1}
    payload = _run_render(request, out, timeout)
    # Both paths must produce top-down masks/depth: the tensor renderer is
    # top-down and the benchmark GT is top-down, so the dev GT flips with it
    # (2026-12-08).  `render_entry` already saves the depth top-down.
    _restore_mask_orientation(out)
    return {"object_id": program.parent.name, "out": str(out), "result": payload}
