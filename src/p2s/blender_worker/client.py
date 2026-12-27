"""Host-side Blender client (Phase 2, P2).

The host executes the DSL program with the tensor-side kernels, writes one
``meshes/twin/<link>.npz`` per Link plus ``spec.json``, then asks Blender only
to materialize, assign materials, and export OBJ.

Two launch modes:

* ``P2S_BLENDER_BIN`` (or an explicit ``blender_bin``) set -> run that binary
  directly.  The Phase 2 image sets it to ``/opt/blender/blender``.
* otherwise -> the Phase 1 Docker image (``p2s-blender:4.2.9``) is used, with
  the repository's ``src/p2s`` mounted read-only.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_IMAGE = "p2s-blender:4.2.9"
DEFAULT_TIMEOUT_S = 120.0


class BlenderError(RuntimeError):
    def __init__(self, message: str, log: str = ""):
        super().__init__(message)
        self.log = log


@dataclass
class BuildResult:
    asset_id: str
    out_dir: Path
    spec_path: Path
    links: dict[str, Any] = field(default_factory=dict)
    log: str = ""


def _run_process_group(cmd, *, timeout: float):
    """Run a command in its own process group; kill the group on timeout."""
    proc = subprocess.Popen(list(cmd), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
        return subprocess.CompletedProcess(list(cmd), proc.returncode, out, err)
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            pass
        try:
            out, err = proc.communicate(timeout=5.0)
        except Exception:
            out, err = "", ""
        raise subprocess.TimeoutExpired(
            list(cmd), timeout,
            output=out.encode() if isinstance(out, str) else out,
            stderr=err.encode() if isinstance(err, str) else err) from exc



def _tail(text: str, limit: int = 4000) -> str:
    return text[-limit:] if len(text) > limit else text


def _write_twin_meshes(program_path: Path, out_dir: Path,
                       values: dict[str, Any] | None = None
                       ) -> tuple[Any, dict[str, Any]]:
    """Execute the program on the host and write spec.json + twin npz files.

    Phase 16 P2: ``values`` (fitted-facts overrides) replaces ``p.param``
    defaults in both the twin spec and the Blender materialization source
    without editing the program text; ``None`` keeps the historical path.
    """
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - image always has numpy
        raise BlenderError(f"tensor side unavailable: {exc}") from exc

    from p2s.dsl.twin.scene import evaluate, run_program

    spec = run_program(program_path, values)
    scene = evaluate(spec, values, base_dir=program_path.parent)
    spec.to_json(out_dir / "spec.json")
    twin_dir = out_dir / "meshes" / "twin"
    twin_dir.mkdir(parents=True, exist_ok=True)
    names = [link.name for link in scene.links]
    if names != [link.name for link in spec.links]:
        raise BlenderError(f"tensor side link mismatch: {names}")
    for link in scene.links:
        np.savez(twin_dir / f"{link.name}.npz",
                 verts=link.verts.detach().cpu().double().numpy(),
                 faces=link.faces.detach().cpu().long().numpy())
    return spec, {}


def build(program_path: str | Path, out_dir: str | Path,
          image: str = DEFAULT_IMAGE, timeout: float = DEFAULT_TIMEOUT_S,
          repo_root: str | Path | None = None, render_views: bool = False,
          docker: str = "docker", blender_bin: str | None = None,
          values: dict[str, Any] | None = None) -> BuildResult:
    program_path = Path(program_path).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if not program_path.exists():
        raise BlenderError(f"program not found: {program_path}")
    repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[3]
    blender_bin = blender_bin or os.environ.get("P2S_BLENDER_BIN") or None

    # 1. Host: tensor-side geometry.
    spec, _ = _write_twin_meshes(program_path, out_dir, values)
    job_dir = out_dir / ".blender_job"
    job_dir.mkdir(parents=True, exist_ok=True)

    entry_py = Path(__file__).with_name("entry.py")
    container_name = f"p2s-blender-{os.getpid()}-{uuid.uuid4().hex[:8]}"

    if blender_bin:
        request = {"mode": "materialize",
                   "spec": str(out_dir / "spec.json"),
                   "twin": str(out_dir / "meshes" / "twin"),
                   "out": str(out_dir),
                   "render_views": render_views}
        request_path = job_dir / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        cmd = [blender_bin, "--background", "--python", str(entry_py), "--",
               "--request", str(request_path)]
        try:
            proc = _run_process_group(cmd, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise BlenderError(f"Blender timed out after {timeout:g}s",
                               _tail(str(exc))) from exc
        except FileNotFoundError as exc:
            raise BlenderError(f"Blender binary not found: {blender_bin}") from exc
    else:
        request = {"mode": "materialize",
                   "spec": "/job_out/spec.json",
                   "twin": "/job_out/meshes/twin",
                   "out": "/job_out",
                   "render_views": render_views}
        request_path = job_dir / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        cmd = [
            docker, "run", "--rm", "--name", container_name, "--network", "none",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-v", f"{repo_root / 'src' / 'p2s'}:/opt/p2s/src/p2s:ro",
            "-v", f"{out_dir}:/job_out",
            image,
            "/opt/blender/blender", "--background", "--python",
            "/opt/p2s/src/p2s/blender_worker/entry.py", "--",
            "--request", "/job_out/.blender_job/request.json",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout, start_new_session=True)
        except subprocess.TimeoutExpired as exc:
            subprocess.run([docker, "rm", "-f", container_name],
                           capture_output=True, text=True)
            partial = b""
            for stream in (exc.stdout, exc.stderr):
                if stream:
                    partial += stream if isinstance(stream, bytes) else stream.encode()
            raise BlenderError(f"Blender timed out after {timeout:g}s",
                               _tail(partial.decode("utf-8", "replace"))) from exc
        except FileNotFoundError as exc:
            raise BlenderError(f"docker not found: {exc}") from exc
        finally:
            # Cleanup must never mask the original BlenderError (e.g. when
            # docker itself is missing).
            try:
                subprocess.run([docker, "rm", "-f", container_name],
                               capture_output=True, text=True, timeout=30)
            except Exception:
                pass

    log = (proc.stdout or "") + (proc.stderr or "")
    result_path = out_dir / "result.json"
    payload: dict[str, Any] = {}
    if result_path.exists():
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
        except ValueError:
            payload = {}
    if proc.returncode != 0 or not payload.get("ok"):
        raise BlenderError(
            f"Blender materialization failed (exit {proc.returncode}): "
            f"{payload.get('error', 'no result.json')}", _tail(log))
    spec_path = out_dir / "spec.json"
    if not spec_path.exists():
        raise BlenderError("Blender build produced no spec.json", _tail(log))
    return BuildResult(asset_id=str(payload.get("asset_id", out_dir.name)),
                       out_dir=out_dir, spec_path=spec_path,
                       links=payload.get("links", {}), log=_tail(log))
