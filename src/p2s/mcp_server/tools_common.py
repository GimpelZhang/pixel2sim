"""Shared helpers for the Phase 3 tool handlers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from p2s.mcp_server.backend import RealBackend
from p2s.mcp_server.registry import ToolContext, ToolFailure

_OBJECT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def object_id(ctx: ToolContext, requested: str | None) -> str:
    oid = requested or ctx.object_id
    if not oid:
        raise ToolFailure("execution_error", "no object id in context or arguments")
    if not _OBJECT_RE.match(oid) or ".." in oid:
        raise ToolFailure("schema_violation", f"invalid object id {oid!r}")
    return oid


def object_dir(ctx: ToolContext, requested: str | None) -> Path:
    return ctx.run_dir / "objects" / object_id(ctx, requested)


def scene_dir(ctx: ToolContext) -> Path:
    return ctx.run_dir / "scene"


def evidence_dir(ctx: ToolContext, obj_dir: Path) -> Path:
    """Select the evidence directory for the configured evidence mode."""
    if ctx.evidence_source == "gt":
        candidates = [
            obj_dir / "gt",
            obj_dir / "_gt",
            ctx.run_dir / "_gt" / obj_dir.name,
            ctx.run_dir / "gt" / obj_dir.name,
        ]
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
        raise ToolFailure("not_found", "ground-truth evidence directory missing",
                          detail={"tried": [str(c) for c in candidates]})
    path = obj_dir / "evidence"
    if not path.exists():
        raise ToolFailure("not_found", f"evidence directory missing: {path}")
    return path


def backend(ctx: ToolContext) -> Any:
    if ctx.backend is not None:
        return ctx.backend
    ctx.backend = RealBackend(device="cuda" if _cuda() else "cpu")
    return ctx.backend


def _cuda() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ToolFailure("not_found", f"cannot read {path}: {exc}") from exc
    except ValueError as exc:
        raise ToolFailure("execution_error", f"invalid JSON in {path}: {exc}") from exc


def write_text_atomic(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return path


def write_json_atomic(path: Path, payload: Any) -> Path:
    return write_text_atomic(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def bounded_png(data: bytes, long_edge: int = 768) -> bytes:
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(data)) as image:
        image = image.convert("RGB")
        if max(image.size) > long_edge:
            ratio = long_edge / max(image.size)
            image = image.resize((max(1, int(image.width * ratio)),
                                  max(1, int(image.height * ratio))))
        buf = BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()


def program_helpers(obj_dir: Path) -> tuple[str, ...]:
    """Names from ``p2s.dsl.helpers`` used by the object's program (P0/P8).

    Detection is AST-based: imports from ``p2s.dsl.helpers`` (direct or via
    ``p2s.dsl``) and calls to any exported helper name.  When the helpers module
    does not exist or exports nothing, the result is empty.
    """
    import ast

    path = Path(obj_dir) / "program.py"
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, SyntaxError, ValueError):
        return ()
    try:
        from p2s.dsl import helpers as helpers_mod
    except Exception:
        return ()
    exported = getattr(helpers_mod, "HELPER_NAMES", None)
    if not exported:
        exported = [name for name in dir(helpers_mod)
                    if not name.startswith("_")
                    and callable(getattr(helpers_mod, name, None))]
    known = set(str(name) for name in exported)
    if not known:
        return ()
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in (
                "p2s.dsl.helpers", "p2s.dsl"):
            for alias in node.names:
                if alias.name in known:
                    aliases[alias.asname or alias.name] = alias.name
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in aliases:
                used.add(aliases[func.id])
            elif isinstance(func, ast.Attribute) and func.attr in known:
                used.add(func.attr)
    return tuple(sorted(used))
