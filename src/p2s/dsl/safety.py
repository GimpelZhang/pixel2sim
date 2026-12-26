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
# Phase 15 debug (B1): attribute access on allowed modules must be explicitly
# whitelisted.  Attribute chains on arbitrary local objects are also checked
# against dangerous attribute names / private attributes so allowed imports
# (torch, math) can never be traversed to the Python runtime or filesystem.
SAFE_MATH_ATTRS = {
    "pi", "e", "tau", "inf", "nan", "radians", "degrees", "sin", "cos", "tan",
    "asin", "acos", "atan", "atan2", "hypot", "sqrt", "fabs", "floor", "ceil",
    "trunc", "exp", "expm1", "log", "log2", "log10", "log1p", "pow", "fmod",
    "copysign", "isfinite", "isinf", "isnan", "isclose", "gcd", "lcm",
}
SAFE_TORCH_ATTRS = {
    "linspace", "arange", "tensor", "as_tensor", "zeros", "ones", "full",
    "empty", "eye", "stack", "cat", "concat", "hstack", "vstack", "meshgrid",
    "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sqrt", "abs",
    "sign", "pow", "exp", "log", "clamp", "clip", "minimum", "maximum", "min",
    "max", "sum", "mean", "prod", "where", "round", "floor", "ceil",
    "matmul", "bmm", "einsum", "zeros_like", "ones_like", "full_like",
    "float32", "float64", "int32", "int64", "long", "bool", "pi",
}
SAFE_DSL_ATTRS = {
    "Program", "LinkBuilder", "AssetSpec", "Link", "Joint", "Solid", "Pose",
    "Mimic", "SpecError", "PRIMITIVES", "load_spec",
    "api", "spec", "helpers", "textures", "textures_v2", "safety", "twin",
}
DANGEROUS_ATTRS = set(FORBIDDEN_NAMES) | {
    "system", "popen", "spawn", "spawnl", "spawnv", "spawnvp", "fork",
    "execv", "execl", "kill", "killpg", "remove", "unlink", "rmdir", "mkdir",
    "listdir", "scandir", "read_text", "write_text", "read_bytes",
    "write_bytes", "chmod", "chown", "environ", "getenv", "putenv",
    "import_module", "find_spec", "module_from_spec", "spec_from_file_location",
    "load", "loads", "dump", "dumps", "mro", "subclasses", "bases",
    "importlib", "ast", "types", "inspect", "functools", "operator",
    "pathlib", "tempfile", "glob", "codecs", "pickle", "marshal",
}
_MODULE_BINDINGS = {
    "math": "math",
    "torch": "torch",
    "p2s.dsl": "p2s.dsl",
}
_PRIVATE_PREFIX = "_"


def _module_attr_ok(module: str, attrs: list[str]) -> bool:
    if not attrs:
        return True
    first = attrs[0]
    if module == "math":
        return first in SAFE_MATH_ATTRS
    if module == "torch":
        return first in SAFE_TORCH_ATTRS
    if module == "p2s":
        if first != "dsl":
            return False
        if len(attrs) >= 2 and attrs[1] not in SAFE_DSL_ATTRS:
            return False
        return True
    if module == "p2s.dsl" or module.startswith("p2s.dsl."):
        return first in SAFE_DSL_ATTRS
    return False


def _strip_module_attr_chain(node: ast.Attribute) -> tuple[ast.AST, list[str]]:
    attrs: list[str] = []
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        attrs.append(cur.attr)
        cur = cur.value
    attrs.reverse()
    return cur, attrs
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
    # bound name -> module root ("math", "torch", "p2s.dsl", "p2s.dsl.*")
    module_aliases: dict[str, str] = {}
    # propagate simple aliases x = torch / x = math / x = module_alias
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Name) \
                    and node.value.id in module_aliases:
                mod = module_aliases[node.value.id]
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id not in module_aliases:
                        module_aliases[target.id] = mod
                        changed = True

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    module = alias.name
                    if not any(module == allowed or module.startswith(allowed + ".")
                               for allowed in ALLOWED_IMPORT_ROOTS):
                        errors.append({"line": getattr(node, "lineno", 0),
                                       "message": f"import not allowed: {module!r}"})
                    else:
                        canonical = ("p2s.dsl" if module.startswith("p2s.dsl")
                                     else module.split(".")[0])
                        if alias.asname:
                            module_aliases[alias.asname] = (
                                "p2s" if module == "p2s" else canonical)
                        else:
                            module_aliases[module.split(".")[0]] = (
                                canonical if module.startswith("p2s.dsl")
                                else module.split(".")[0])
                    imports.append(module)
            else:
                module = node.module or ""
                if not any(module == allowed or module.startswith(allowed + ".")
                           for allowed in ALLOWED_IMPORT_ROOTS):
                    errors.append({"line": getattr(node, "lineno", 0),
                                   "message": f"import not allowed: {module!r}"})
                for alias in node.names:
                    name = alias.name
                    if name == "*":
                        errors.append({"line": getattr(node, "lineno", 0),
                                       "message": "wildcard import not allowed"})
                        continue
                    if name in DANGEROUS_ATTRS or name.startswith("_"):
                        errors.append({"line": getattr(node, "lineno", 0),
                                       "message": f"import name not allowed: {name!r}"})
                        continue
                    if module == "math" and name not in SAFE_MATH_ATTRS:
                        errors.append({"line": getattr(node, "lineno", 0),
                                       "message": f"math attribute not allowed: {name!r}"})
                    elif module == "torch" and name not in SAFE_TORCH_ATTRS:
                        errors.append({"line": getattr(node, "lineno", 0),
                                       "message": f"torch attribute not allowed: {name!r}"})
                    elif module.startswith("p2s.dsl") and \
                            name not in SAFE_DSL_ATTRS and \
                            not (module == "p2s.dsl" and name in SAFE_DSL_ATTRS):
                        # allow public helper functions from p2s.dsl(.helpers)
                        if not (module.endswith(".helpers") or module == "p2s.dsl"):
                            errors.append({"line": getattr(node, "lineno", 0),
                                           "message": f"p2s.dsl symbol not allowed: {name!r}"})
                imports.append(module)
            continue
        if isinstance(node, BLOCKED_NODES):
            errors.append({"line": getattr(node, "lineno", 0),
                           "message": f"syntax not allowed: {type(node).__name__}"})
            continue
        if isinstance(node, ast.Attribute):
            if node.attr.startswith(_PRIVATE_PREFIX):
                errors.append({"line": getattr(node, "lineno", 0),
                               "message": f"private/dunder attribute not allowed: {node.attr}"})
                continue
            if node.attr in DANGEROUS_ATTRS:
                errors.append({"line": getattr(node, "lineno", 0),
                               "message": f"dangerous attribute not allowed: {node.attr}"})
                continue
            root, attrs = _strip_module_attr_chain(node)
            if isinstance(root, ast.Name) and root.id in module_aliases:
                mod = module_aliases[root.id]
                if not _module_attr_ok(mod, attrs):
                    errors.append({"line": getattr(node, "lineno", 0),
                                   "message": f"attribute not allowed on {mod}: "
                                              f"{'.'.join(attrs)}"})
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
