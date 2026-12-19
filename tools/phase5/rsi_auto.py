#!/usr/bin/env python3
"""Phase 5 P7: complete RSI one-round iteration.

Stages (run inside the p2s container for generation + gate because the gate
imports torch; the host wrapper runs the D1 regression through tools/run.sh):

  generate  cluster the Phase 3/4 program corpus and emit candidate helper
            drafts (signature + pure-Python implementation + evidence +
            synthetic/real test inputs) into ``<out>/candidates/``.
  gate      run the dual-end equivalence gate on every candidate: native
            Python scalar execution vs torch tensor replay, on synthetic
            inputs and inputs extracted from the real programs that contain
            the fragment.  Deliberately non-equivalent candidates are rejected.
  admit     record the automatic regression admission decision: accepted
            candidates stay in gate-and-hold (``pending_cp3.json``) and are
            never written into ``src/p2s/dsl/helpers.py`` before CP3.

    tools/run.sh python tools/phase5/rsi_auto.py generate \
        --config configs/rsi_auto.yaml --out /mnt/E/pixel2sim/runs_p5/rsi_auto
    tools/run.sh python tools/phase5/rsi_auto.py gate \
        --config configs/rsi_auto.yaml --out /mnt/E/pixel2sim/runs_p5/rsi_auto
    tools/run.sh python tools/phase5/rsi_auto.py admit \
        --config configs/rsi_auto.yaml --out /mnt/E/pixel2sim/runs_p5/rsi_auto \
        --regression-summary /mnt/E/pixel2sim/regression_p5/rsi_auto/run1/summary.json
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))

BUILTIN_HELPERS = {
    "arc_points", "center_z", "inner_from_wall", "inset_dim", "ratio_dim",
    "row_offsets", "stack_top", "standing_cylinder",
}


def _load_config(path: str | Path) -> dict[str, Any]:
    import yaml

    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


# --------------------------------------------------------------------------
# AST pattern matching + numeric evaluation
# --------------------------------------------------------------------------

def _parse_pattern(text: str) -> Any:
    """Parse the compact pattern DSL used in configs/rsi_auto.yaml.

    Grammar: ``V`` (any Name), ``K`` (any numeric Constant), ``Op(a, b)``,
    ``Unary(a)`` or a plain node name for a leaf.
    """
    import re as _re

    tokens = _re.findall(r"-?[0-9]+(?:\.[0-9]+)?|[A-Za-z_][A-Za-z0-9_]*|[(),]", text)
    pos = 0

    def parse_node() -> Any:
        nonlocal pos
        token = tokens[pos]
        pos += 1
        if _re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", token):
            return ("LIT", float(token))
        if pos < len(tokens) and tokens[pos] == "(":
            pos += 1
            args = []
            while tokens[pos] != ")":
                args.append(parse_node())
                if tokens[pos] == ",":
                    pos += 1
            pos += 1
            return (token, *args)
        return token

    node = parse_node()
    return node


def _matches(node: ast.AST, pattern: Any) -> bool:
    if isinstance(pattern, str):
        if pattern == "V":
            return isinstance(node, ast.Name)
        if pattern == "K":
            return isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
        if pattern == "Any":
            return True
        return type(node).__name__.lower() == pattern.lower()
    head, *children = pattern
    if head == "LIT":
        return (isinstance(node, ast.Constant)
                and isinstance(node.value, (int, float))
                and not isinstance(node.value, bool)
                and abs(float(node.value) - float(children[0])) <= 1e-12)
    if head in ("Add", "Sub", "Mult", "Div", "FloorDiv", "Mod", "Pow"):
        return (isinstance(node, ast.BinOp) and type(node.op).__name__ == head
                and len(children) == 2
                and _matches(node.left, children[0])
                and _matches(node.right, children[1]))
    if head in ("USub", "UAdd"):
        return (isinstance(node, ast.UnaryOp) and type(node.op).__name__ == head
                and len(children) == 1 and _matches(node.operand, children[0]))
    return False


def _eval_numeric(node: ast.AST, env: dict[str, float]) -> float | None:
    """Evaluate a pure numeric expression for real-program test inputs."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name):
        return float(env[node.id]) if node.id in env else None
    if isinstance(node, ast.UnaryOp):
        value = _eval_numeric(node.operand, env)
        if value is None:
            return None
        if isinstance(node.op, ast.USub):
            return -value
        if isinstance(node.op, ast.UAdd):
            return value
        return None
    if isinstance(node, ast.BinOp):
        left = _eval_numeric(node.left, env)
        right = _eval_numeric(node.right, env)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right if abs(right) > 1e-15 else None
        if isinstance(node.op, ast.FloorDiv):
            return float(left // right) if abs(right) > 1e-15 else None
        if isinstance(node.op, ast.Pow):
            try:
                return float(left ** right)
            except (OverflowError, ValueError):
                return None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        # p.param("name", default, ...) -> declared default numeric value.
        fname = node.func.attr
        if fname == "param":
            if len(node.args) >= 2:
                return _eval_numeric(node.args[1], env)
            for keyword in node.keywords or []:
                if keyword.arg in ("value", "default"):
                    return _eval_numeric(keyword.value, env)
            return None
        # math.sin / cos / radians-style helpers used in programs.
        if not isinstance(node.func.value, ast.Name) or node.func.value.id != "math":
            return None
        function = {"sin": math.sin, "cos": math.cos, "tan": math.tan,
                    "radians": math.radians, "degrees": math.degrees,
                    "sqrt": math.sqrt}.get(fname)
        if function is None or len(node.args) != 1:
            return None
        arg = _eval_numeric(node.args[0], env)
        if arg is None:
            return None
        try:
            return float(function(arg))
        except ValueError:
            return None
    return None


def _extract_arguments(node: ast.AST, pattern: Any,
                       env: dict[str, float]) -> list[float] | None:
    """Collect the numeric values of the pattern's V/K leaves in order."""
    values: list[float] = []
    ok = [True]

    def visit(current: ast.AST, pat: Any) -> None:
        if not ok[0]:
            return
        if isinstance(pat, str):
            if pat in ("V", "K"):
                value = _eval_numeric(current, env)
                if value is None:
                    ok[0] = False
                else:
                    values.append(value)
            return
        head, *children = pat
        if head == "LIT":
            return
        if head in ("Add", "Sub", "Mult", "Div", "FloorDiv", "Mod", "Pow"):
            visit(current.left, children[0])
            visit(current.right, children[1])
        elif head in ("USub", "UAdd"):
            visit(current.operand, children[0])

    visit(node, pattern)
    return values if ok[0] and values else None


def _program_assignment_env(tree: ast.Module) -> tuple[dict[str, float], list[tuple[ast.AST, dict[str, float]]]]:
    """Sequential environment of pure numeric assignments + snapshot per node."""
    env: dict[str, float] = {}
    snapshots: list[tuple[ast.AST, dict[str, float]]] = []
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            snapshots.append((node.value, dict(env)))
            value = _eval_numeric(node.value, env)
            if value is not None:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        env[target.id] = value
    return env, snapshots


def _collect_programs(roots: list[str]) -> list[Path]:
    programs: list[Path] = []
    for root in roots:
        base = Path(root)
        if not base.is_dir():
            continue
        for pattern in ("*/objects/*/program.py", "*/program.py"):
            programs.extend(sorted(base.glob(pattern)))
    # De-duplicate by resolved path while keeping deterministic order.
    seen = set()
    out = []
    for path in programs:
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return out


# --------------------------------------------------------------------------
# candidate generation
# --------------------------------------------------------------------------

_REQUIRED_MODULE = "p2s.dsl.helpers"


def generate(config: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    generation = config.get("generation") or {}
    min_objects = int(generation.get("min_objects", 3))
    min_occurrences = int(generation.get("min_occurrences", 3))
    max_candidates = int(generation.get("max_candidates", 5))
    templates = generation.get("templates") or []
    roots = config.get("corpus_roots") or [
        str(DATA_ROOT / "runs_p3"), str(DATA_ROOT / "runs_p4")]
    programs = _collect_programs(roots)

    existing_helpers = set(BUILTIN_HELPERS)
    try:
        from p2s.dsl.helpers import HELPER_NAMES
        existing_helpers |= set(HELPER_NAMES)
    except Exception:
        pass
    candidates: list[dict[str, Any]] = []
    evidence_report: list[dict[str, Any]] = []
    for template in templates:
        name = str(template.get("name"))
        if name in existing_helpers:
            continue
        pattern = _parse_pattern(str(template.get("pattern")))
        occurrences: list[dict[str, Any]] = []
        objects = set()
        for program in programs:
            try:
                tree = ast.parse(program.read_text(encoding="utf-8"))
            except (OSError, SyntaxError):
                continue
            _env, snapshots = _program_assignment_env(tree)
            for node, env in snapshots:
                if not _matches(node, pattern):
                    continue
                args = _extract_arguments(node, pattern, env)
                if args is None:
                    continue
                occurrences.append({
                    "program": str(program),
                    "object_id": program.parents[0].name,
                    "source": ast.unparse(node)[:200],
                    "arguments": args,
                })
                objects.add(program.parents[0].name)
        entry = {"name": name,
                 "signature": template.get("signature"),
                 "objects": len(objects),
                 "occurrences": len(occurrences),
                 "meets_threshold": (len(objects) >= min_objects
                                     and len(occurrences) >= min_occurrences)}
        evidence_report.append(entry)
        if not entry["meets_threshold"]:
            continue
        real_cases = []
        seen_cases = set()
        for item in occurrences:
            key = tuple(round(value, 9) for value in item["arguments"])
            if key in seen_cases:
                continue
            seen_cases.add(key)
            real_cases.append({"arguments": item["arguments"],
                               "object_id": item["object_id"],
                               "source": item["source"]})
        n_args = len(real_cases[0]["arguments"])
        presets = {
            2: ([0.5, 0.12], [-0.2, 0.1], [12.25, -4.75]),
            3: ([0.5, 0.12, 2.0], [-0.2, 0.1, 2.0], [1.0, 0.25, 4.0]),
            4: ([0.5, 0.12, 0.3, 0.04], [-0.2, 0.1, 0.25, 0.03],
                [12.25, -4.75, 0.5, 0.1]),
        }
        if n_args in presets:
            positive, negative, scaled = presets[n_args]
        else:
            positive = [0.5] + [0.05 * ((i % 3) + 1) for i in range(1, n_args)]
            negative = [-0.2] + [0.03 * ((i % 3) + 1)
                                 for i in range(1, n_args)]
            scaled = [12.25] + [(-4.75 if i == 1 else 0.2 * i)
                                for i in range(1, n_args)]
        synthetic_cases = [
            {"name": "positive", "arguments": list(positive)},
            {"name": "negative", "arguments": list(negative)},
            {"name": "scaled", "arguments": list(scaled)},
        ]
        implementation = (template.get("implementation") or "").strip() + "\n"
        candidate = {
            "schema_version": 1,
            "name": name,
            "signature": template.get("signature"),
            "implementation": implementation,
            "rationale": template.get("rationale"),
            "evidence": {"objects": len(objects), "occurrences": len(occurrences),
                         "examples": occurrences[:8]},
            "synthetic_cases": synthetic_cases,
            "real_cases": real_cases[:12],
            "status": "candidate",
        }
        candidates.append(candidate)
        if len(candidates) >= max_candidates:
            break

    candidates_dir = out_dir / "candidates"
    candidates_dir.mkdir(parents=True, exist_ok=True)
    for candidate in candidates:
        _write_json(candidates_dir / f"{candidate['name']}.json", candidate)
    index = {"programs_scanned": len(programs),
             "templates": evidence_report,
             "candidates": [c["name"] for c in candidates],
             "candidates_dir": str(candidates_dir)}
    _write_json(out_dir / "candidates.json", index)
    print(json.dumps(index, indent=2, ensure_ascii=False))
    return index


# --------------------------------------------------------------------------
# dual-end equivalence gate
# --------------------------------------------------------------------------

def _allowed_ast_names() -> set[str]:
    allowed = {"BinOp", "UnaryOp", "Name", "Constant", "Load", "USub", "UAdd",
               "Add", "Sub", "Mult", "Div", "FloorDiv", "Mod", "Pow"}
    try:
        for name in ("BinOp", "UnaryOp", "Name", "Constant", "Return",
                     "arguments", "arg", "FunctionDef", "Expr", "Load",
                     "Store", "USub", "UAdd", "Add", "Sub", "Mult", "Div",
                     "FloorDiv", "Mod", "Pow"):
            allowed.add(name)
    except Exception:
        pass
    return allowed


def _check_pure(source: str, name: str) -> list[str]:
    """Static purity/safety check for a candidate helper implementation."""
    errors: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"syntax error: {exc}"]
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    if len(functions) != 1 or functions[0].name != name:
        errors.append("source must define exactly one function with the candidate name")
        return errors
    disallowed = (ast.Import, ast.ImportFrom, ast.While, ast.For, ast.With,
                  ast.Try, ast.Global, ast.Nonlocal, ast.Lambda, ast.ClassDef,
                  ast.AsyncFunctionDef, ast.Yield, ast.Await)
    for node in ast.walk(tree):
        if isinstance(node, disallowed):
            errors.append(f"disallowed construct: {type(node).__name__}")
        if isinstance(node, ast.Call):
            errors.append("function calls are not allowed in a pure candidate")
        if isinstance(node, ast.Attribute):
            errors.append("attribute access is not allowed in a pure candidate")
        if isinstance(node, ast.Assign):
            errors.append("assignments/state are not allowed in a pure candidate")
    # Require the implementation to return a value (possibly implicitly via an
    # expression body is not allowed in AST FunctionDef anyway).
    if not any(isinstance(node, ast.Return) and node.value is not None
               for node in ast.walk(functions[0])):
        errors.append("candidate must return a value")
    return errors


def _numeric_derivative(function: Any, args: list[float], index: int,
                        h: float) -> float:
    plus = list(args)
    minus = list(args)
    plus[index] += h
    minus[index] -= h
    return (float(function(*plus)) - float(function(*minus))) / (2.0 * h)


def gate_candidate(candidate: dict[str, Any], gate_cfg: dict[str, Any]
                   ) -> dict[str, Any]:
    import torch

    name = candidate["name"]
    source = candidate["implementation"]
    result: dict[str, Any] = {"name": name, "signature": candidate.get("signature"),
                              "accepted": False, "checks": [], "reasons": []}
    static_errors = _check_pure(source, name)
    if static_errors:
        result["reasons"].extend(static_errors)
        return result
    namespace: dict[str, Any] = {}
    try:
        exec(compile(source, f"<candidate:{name}>", "exec"), namespace)
        function = namespace[name]
    except Exception as exc:
        result["reasons"].append(f"native load failed: {type(exc).__name__}: {exc}")
        return result
    tolerance = float(gate_cfg.get("tolerance", 1e-6))
    grad_h = float(gate_cfg.get("gradient_finite_difference_h", 1e-4))
    grad_tol = float(gate_cfg.get("gradient_tolerance", 1e-3))
    real_cases = candidate.get("real_cases") or []
    synthetic_cases = candidate.get("synthetic_cases") or []
    min_real = int(gate_cfg.get("min_real_cases", 1))
    if gate_cfg.get("check_real_programs", True) and len(real_cases) < min_real:
        result["reasons"].append(f"need >= {min_real} real program cases")
        return result
    suites: list[tuple[str, list[dict[str, Any]]]] = []
    if gate_cfg.get("check_synthetic", True):
        suites.append(("synthetic", synthetic_cases))
    if gate_cfg.get("check_real_programs", True):
        suites.append(("real_program", real_cases))
    for suite_name, cases in suites:
        for case_index, case in enumerate(cases):
            arguments = [float(v) for v in case.get("arguments") or []]
            label = f"{suite_name}[{case_index}]"
            try:
                native = float(function(*arguments))
            except Exception as exc:
                result["reasons"].append(
                    f"{label}: native failed: {type(exc).__name__}: {exc}")
                continue
            tensors = [torch.tensor(value, dtype=torch.float32, requires_grad=True)
                       for value in arguments]
            clones = [tensor.detach().clone() for tensor in tensors]
            try:
                replay = function(*tensors)
            except Exception as exc:
                result["reasons"].append(
                    f"{label}: tensor replay failed: {type(exc).__name__}: {exc}")
                continue
            if not isinstance(replay, torch.Tensor):
                result["reasons"].append(
                    f"{label}: tensor replay returned {type(replay).__name__}, not Tensor")
                continue
            if replay.dtype != torch.float32:
                result["reasons"].append(
                    f"{label}: tensor replay dtype {replay.dtype} != float32")
                continue
            value_diff = abs(float(replay.detach()) - native)
            value_ok = value_diff <= tolerance * max(1.0, abs(native))
            if not value_ok:
                result["reasons"].append(
                    f"{label}: native={native} tensor={float(replay.detach())} diff={value_diff}")
            input_stable = all(torch.equal(before, after) for before, after in
                               zip(clones, tensors))
            if not input_stable:
                result["reasons"].append(f"{label}: helper mutated its input tensors")
            grad_ok = True
            if gate_cfg.get("require_grad_propagation", True):
                if not replay.requires_grad:
                    result["reasons"].append(f"{label}: output does not require grad")
                    grad_ok = False
                else:
                    gradients = torch.autograd.grad(replay, tensors,
                                                    allow_unused=True)
                    for index, (gradient, value) in enumerate(zip(gradients, arguments)):
                        if gradient is None or not torch.isfinite(gradient).all():
                            result["reasons"].append(
                                f"{label}: missing/non-finite gradient for arg {index}")
                            grad_ok = False
                            continue
                        numerical = _numeric_derivative(function, arguments,
                                                        index, grad_h)
                        analytic = float(gradient.detach())
                        if abs(analytic - numerical) > grad_tol * max(
                                1.0, abs(numerical)):
                            result["reasons"].append(
                                f"{label}: gradient arg {index} analytic={analytic} "
                                f"numerical={numerical}")
                            grad_ok = False
            result["checks"].append({
                "case": label, "arguments": arguments,
                "native": native, "tensor": float(replay.detach()),
                "value_diff": value_diff, "value_ok": value_ok,
                "input_stable": input_stable, "grad_ok": grad_ok,
            })
    result["accepted"] = not result["reasons"] and bool(result["checks"])
    return result


def gate(config: dict[str, Any], out_dir: Path,
         candidates_path: Path | None = None) -> dict[str, Any]:
    gate_cfg = config.get("gate") or {}
    candidates_dir = Path(candidates_path) if candidates_path else (
        out_dir / "candidates")
    candidates = []
    for path in sorted(candidates_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if "implementation" in data:
            candidates.append(data)
    results = [gate_candidate(candidate, gate_cfg) for candidate in candidates]
    accepted = [r["name"] for r in results if r["accepted"]]
    report = {"schema_version": 1, "candidates": len(candidates),
              "accepted": accepted,
              "rejected": [r["name"] for r in results if not r["accepted"]],
              "results": results}
    _write_json(out_dir / "gate_report.json", report)
    print(json.dumps({"accepted": accepted,
                      "rejected": report["rejected"]}, indent=2))
    return report


# --------------------------------------------------------------------------
# automatic regression admission (gate-and-hold)
# --------------------------------------------------------------------------

def admit(config: dict[str, Any], out_dir: Path,
          regression_summary: Path | None,
          regression_cmd: str | None = None) -> dict[str, Any]:
    gate_path = out_dir / "gate_report.json"
    if not gate_path.exists():
        raise FileNotFoundError(f"missing gate report: {gate_path}")
    gate_report = json.loads(gate_path.read_text(encoding="utf-8"))
    accepted = list(gate_report.get("accepted") or [])
    regression: dict[str, Any] = {"status": "skipped",
                                  "path": None, "ok": None}
    if regression_summary is not None:
        if not regression_summary.exists():
            regression["status"] = "missing"
        else:
            summary = json.loads(regression_summary.read_text(encoding="utf-8"))
            regression = {
                "status": "ran",
                "path": str(regression_summary),
                "ok": bool(summary.get("ok")),
                "commit": summary.get("commit"),
                "label": summary.get("label"),
                "layers": {
                    name: {key: value for key, value in (layer or {}).items()
                           if key != "records"}
                    for name, layer in (summary.get("layers") or {}).items()
                },
            }
    require_ok = bool((config.get("regression") or {}).get("require_ok", True))
    if accepted and (regression["ok"] is not True and require_ok):
        decision = "rejected_regression" if regression["status"] == "ran" else "pending_regression"
    elif accepted:
        decision = "admitted_pending_cp3"
    else:
        decision = "no_qualified_candidate"
    pending = [candidate for candidate in accepted
               if decision == "admitted_pending_cp3"]
    admission = {
        "schema_version": 1,
        "decision": decision,
        "accepted_by_gate": accepted,
        "pending_cp3": pending,
        "regression": regression,
        "applied_to_helpers": False,
        "note": ("gate-and-hold: candidates are written to src/p2s/dsl/helpers.py "
                 "only after CP3 approval"),
    }
    _write_json(out_dir / "admission_report.json", admission)
    _write_json(out_dir / "pending_cp3.json", {"pending": pending,
                                               "decision": decision})
    print(json.dumps(admission, indent=2, ensure_ascii=False))
    return admission


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("generate", "gate", "admit"):
        command = sub.add_parser(name)
        command.add_argument("--config", default=str(ROOT / "configs" / "rsi_auto.yaml"))
        command.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "rsi_auto"))
    sub.choices["gate"].add_argument("--candidates", default=None)
    sub.choices["admit"].add_argument("--regression-summary", default=None)
    args = parser.parse_args(argv)
    config = _load_config(args.config)
    out_dir = Path(args.out)
    if args.command == "generate":
        generate(config, out_dir)
        return 0
    if args.command == "gate":
        report = gate(config, out_dir,
                      Path(args.candidates) if args.candidates else None)
        return 0 if report["accepted"] else 0
    summary = Path(args.regression_summary) if args.regression_summary else None
    admission = admit(config, out_dir, summary)
    return 0 if admission["decision"] != "rejected_regression" else 1


if __name__ == "__main__":
    sys.exit(main())
