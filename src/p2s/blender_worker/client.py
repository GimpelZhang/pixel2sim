"""Host-side Blender client (T4).

Phase 1 runs one Blender process per request (plan section 2): the program dir
is mounted read-only at /job, the output dir at /job_out, the request travels
as JSON, and the client enforces a timeout.  The interface is intentionally
the same one a resident TCP service would expose in Phase 2.
"""

from __future__ import annotations

import json
import os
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


def _tail(text: str, limit: int = 4000) -> str:
    return text[-limit:] if len(text) > limit else text


def build(program_path: str | Path, out_dir: str | Path,
          image: str = DEFAULT_IMAGE, timeout: float = DEFAULT_TIMEOUT_S,
          repo_root: str | Path | None = None, render_views: bool = False,
          docker: str = "docker") -> BuildResult:
    program_path = Path(program_path).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if not program_path.exists():
        raise BlenderError(f"program not found: {program_path}")
    repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[3]

    job_dir = out_dir / ".blender_job"
    job_dir.mkdir(parents=True, exist_ok=True)
    request = {"program": f"/job/{program_path.name}", "out": "/job_out",
               "render_views": render_views}
    (job_dir / "request.json").write_text(json.dumps(request, indent=2),
                                          encoding="utf-8")

    container_name = f"p2s-blender-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    cmd = [
        docker, "run", "--rm", "--name", container_name, "--network", "none",
        "--user", f"{os.getuid()}:{os.getgid()}",
        "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-v", f"{repo_root / 'src' / 'p2s'}:/opt/p2s/src/p2s:ro",
        "-v", f"{program_path.parent}:/job:ro",
        "-v", f"{out_dir}:/job_out",
        image,
        "/opt/blender/blender", "--background", "--python",
        "/opt/p2s/src/p2s/blender_worker/entry.py", "--",
        "--request", "/job_out/.blender_job/request.json",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        # SIGKILLing the docker CLI does not stop the container: remove it.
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
        # No orphaned containers, even if the CLI was killed by a supervisor.
        subprocess.run([docker, "rm", "-f", container_name],
                       capture_output=True, text=True)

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
            f"Blender build failed (exit {proc.returncode}): "
            f"{payload.get('error', 'no result.json')}", _tail(log))
    spec_path = out_dir / "spec.json"
    if not spec_path.exists():
        raise BlenderError("Blender build produced no spec.json", _tail(log))
    return BuildResult(asset_id=str(payload.get("asset_id", out_dir.name)),
                       out_dir=out_dir, spec_path=spec_path,
                       links=payload.get("links", {}), log=_tail(log))
