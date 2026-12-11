"""Static safety inspection for Agent-written DSL programs (Phase 3 P1).

Programs are data, not host code: the model may only describe geometry through the
``p2s.dsl`` builder.  Before a program is written or executed it is parsed and
checked against a whitelist of syntax and imports, so an injected prompt cannot
reach the filesystem, the environment or the network.

This is a static gate, not a sandbox: the repository's own fixtures and the
Blender/tensor evaluation paths are still trusted.  It runs on every
``write_program`` and ``inspect_program`` call.
"""

from __future__ import annotations

import ast
from typing import Any

ALLOWED_IMPORT_ROOTS = {"p2s.dsl", "math", "torch"}
FORBIDDEN_NAMES = {
    "__import__", "eval", "exec", "compile", "open", "input", "globals",
    "locals", "vars", "getattr", "setattr", "delattr", "breakpoint", "exit",
    "quit", "help", "memoryview", "os", "sys", "subprocess", "socket",
    "pathlib", "shutil", "builtins", "__builtins__",
}
BLOCKED_NODES = (
    ast.ClassDef, ast.AsyncFunctionDef, ast.Await, ast.Yield, ast.YieldFrom,
    ast.With, ast.AsyncWith, ast.Try, ast.Raise, ast.Global, ast.Nonlocal,
    ast.Lambda,
)
# ast.Import / ast.ImportFrom are validated separately rather than blocked.


def _literal(node: ast.AST | None) -> Any:
    if node is None:
        return None
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _first_str(node: ast.Call) -> str | None:
    if node.args:
        value = _literal(node.args[0])
        if isinstance(value, str):
            return value
    return None


def _kwarg(node: ast.Call, name: str) -> Any:
    for keyword in node.keywords:
        if keyword.arg == name:
            return _literal(keyword.value)
    return None


def inspect_source(source: str, *, max_bytes: int = 262_144) -> dict[str, Any]:
    """Parse and inspect a program; never executes it."""
    errors: list[dict[str, Any]] = []
    if len(source.encode("utf-8")) > max_bytes:
        return {"ok": False, "errors": [{"line": 0,
                                         "message": f"program exceeds {max_bytes} bytes"}],
                "imports": [], "params": [], "links": [], "joints": []}
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"ok": False,
                "errors": [{"line": exc.lineno or 0, "message": f"syntax error: {exc.msg}"}],
                "imports": [], "params": [], "links": [], "joints": []}

    imports: list[str] = []
    params: list[dict[str, Any]] = []
    links: list[str] = []
    joints: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                modules = [node.module or ""]
            for module in modules:
                root = module.split(".")[0]
                if not any(module == allowed or module.startswith(allowed + ".")
                           for allowed in ALLOWED_IMPORT_ROOTS):
                    errors.append({"line": getattr(node, "lineno", 0),
                                   "message": f"import not allowed: {module!r}"})
                imports.append(module)
            continue
        if isinstance(node, BLOCKED_NODES):
            errors.append({"line": getattr(node, "lineno", 0),
                           "message": f"syntax not allowed: {type(node).__name__}"})
            continue
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                errors.append({"line": getattr(node, "lineno", 0),
                               "message": f"dunder attribute not allowed: {node.attr}"})
            continue
        if isinstance(node, ast.Name):
            if node.id in FORBIDDEN_NAMES:
                errors.append({"line": getattr(node, "lineno", 0),
                               "message": f"name not allowed: {node.id}"})
            continue
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name == "param":
                params.append({
                    "name": _first_str(node),
                    "value": _literal(node.args[1]) if len(node.args) > 1 else None,
                    "bounds": _kwarg(node, "bounds"),
                    "source": _kwarg(node, "source"),
                    "line": getattr(node, "lineno", 0),
                })
            elif name == "link":
                value = _first_str(node)
                if value is not None:
                    links.append(value)
            elif name == "joint":
                value = _first_str(node)
                if value is not None:
                    joints.append(value)

    return {
        "ok": not errors,
        "errors": errors,
        "imports": sorted(set(imports)),
        "params": params,
        "links": links,
        "joints": joints,
    }


def check_source(source: str, *, max_bytes: int = 262_144) -> dict[str, Any]:
    """Raise nothing; return the inspection dict (``ok`` false on violations)."""
    return inspect_source(source, max_bytes=max_bytes)
