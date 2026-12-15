#!/usr/bin/env python3
"""Phase 4 P8: offline receipt/program clustering for helper sedimentation.

Aggregates every Phase 3/4 tool receipt into ``receipts_corpus.jsonl``, then
normalises program ASTs (numeric/string literals stripped) and ranks the
geometry/coordinate fragments that Agents wrote repeatedly.  The top fragments
are the input to the design-session review; this tool never edits helpers.

    python tools/phase4/rsi_cluster.py \
        --out /mnt/E/pixel2sim/regression_p4/receipts_corpus.jsonl \
        --report docs/phase4/rsi_report.md
"""

from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
RUN_ROOTS = [DATA_ROOT / "runs_p3", DATA_ROOT / "runs_p4"]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def aggregate_receipts(out_path: Path) -> dict[str, Any]:
    entries = []
    sources = []
    for root in RUN_ROOTS:
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*/traces/tool_receipts.jsonl")):
            run_id = path.parents[1].name
            count = 0
            with path.open(encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        receipt = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    entries.append({"source_run": str(path.parents[1]),
                                    "line": line_number,
                                    "receipt": receipt})
                    count += 1
            if count:
                sources.append({"path": str(path), "run_id": run_id,
                                "receipts": count})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    verbs = collections.Counter(entry["receipt"].get("verb") for entry in entries)
    errors = collections.Counter(
        (entry["receipt"].get("error") or {}).get("kind")
        for entry in entries if entry["receipt"].get("error"))
    return {"receipts": len(entries), "sources": sources,
            "verbs": verbs.most_common(20), "errors": errors.most_common(10)}


_KEEP_NAMES = {
    "Program", "p", "math", "sin", "cos", "tan", "radians", "degrees", "pi",
    "sqrt", "atan2", "range", "append", "min", "max", "abs", "sum", "zip",
    "len", "box", "cylinder", "rounded_box", "tube", "sphere", "extrude",
    "revolve", "loft", "link", "joint", "param", "build", "solid",
    "enumerate", "float", "int", "round", "sorted", "reversed",
}


class _StripLiterals(ast.NodeTransformer):
    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        return ast.copy_location(ast.Name(id="CONST", ctx=ast.Load()), node)

    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.AST:
        return ast.copy_location(ast.Name(id="CONST", ctx=ast.Load()), node)

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if node.id not in _KEEP_NAMES and node.id != "CONST":
            return ast.copy_location(ast.Name(id="VAR", ctx=node.ctx), node)
        return node


def _normalized(node: ast.AST) -> str:
    clone = _StripLiterals().visit(ast.parse(ast.unparse(node)))
    return ast.dump(clone, annotate_fields=False, include_attributes=False)


def _suggested_helper(shape: str) -> str | None:
    if "sin" in shape and "cos" in shape:
        return "arc_points"
    if "radians" in shape and ("append" in shape or "range" in shape):
        return "arc_points"
    if "range" in shape and ("spacing" in shape or "for" in shape.lower()):
        return "row_offsets"
    if "min" in shape and "max" in shape:
        return "aabb_center_size"
    if "lerp" in shape:
        return "lerp"
    return None


def _is_geometry_fragment(node: ast.AST) -> bool:
    """Keep coordinate/trig/loop fragments; drop DSL boilerplate calls."""
    text = ast.dump(node, annotate_fields=False, include_attributes=False)
    if not any(token in text for token in (
            "BinOp", "For", "ListComp", "DictComp", "GeneratorExp")):
        return False
    if any(token in text for token in (
            "'param'", "'link'", "'build'", "'Program'", "'joint'")):
        return False
    return True


def cluster_programs() -> dict[str, Any]:
    fragments: dict[str, dict[str, Any]] = {}
    programs = 0
    for root in RUN_ROOTS:
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*/objects/*/program.py")):
            programs += 1
            run_id = path.parents[2].name
            object_id = path.parents[0].name
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError):
                continue
            candidates = list(tree.body)
            for node in candidates:
                if not _is_geometry_fragment(node):
                    continue
                try:
                    shape = _normalized(node)
                except Exception:
                    continue
                digest = hashlib.sha1(shape.encode("utf-8")).hexdigest()[:12]
                entry = fragments.setdefault(digest, {
                    "id": digest,
                    "shape": shape[:500],
                    "count": 0,
                    "objects": set(),
                    "runs": set(),
                    "source": ast.unparse(node)[:300],
                    "suggested_helper": _suggested_helper(shape),
                })
                entry["count"] += 1
                entry["objects"].add(object_id)
                entry["runs"].add(run_id)
    ranked = []
    for entry in fragments.values():
        entry = dict(entry)
        entry["objects"] = sorted(entry["objects"])
        entry["runs"] = sorted(entry["runs"])
        entry["object_count"] = len(entry["objects"])
        entry["run_count"] = len(entry["runs"])
        ranked.append(entry)
    ranked.sort(key=lambda item: (item["object_count"], item["count"]),
                reverse=True)
    return {"programs": programs, "fragments": len(ranked),
            "top": ranked[:10]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DATA_ROOT / "regression_p4"
                                             / "receipts_corpus.jsonl"))
    parser.add_argument("--report", default=str(ROOT / "docs" / "phase4"
                                                / "rsi_report.md"))
    parser.add_argument("--json", default=str(DATA_ROOT / "regression_p4"
                                              / "rsi_clusters.json"))
    args = parser.parse_args(argv)
    receipt_summary = aggregate_receipts(Path(args.out))
    cluster_summary = cluster_programs()
    payload = {"receipts": receipt_summary, "clusters": cluster_summary,
               "corpus": str(args.out)}
    _write_json(Path(args.json), payload)
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Phase 4 P8 · 类 RSI 沉淀（回执聚类与 helper 审核）", "",
             f"回执语料：**{receipt_summary['receipts']}** 条，"
             f"来自 {len(receipt_summary['sources'])} 个运行目录；"
             f"程序：{cluster_summary['programs']} 个。",
             "",
             "## 回执动词与失败分布", "",
             "| verb | count |", "| :--- | ---: |"]
    lines += [f"| {verb} | {count} |" for verb, count in receipt_summary["verbs"]]
    lines += ["", "| error kind | count |", "| :--- | ---: |"]
    lines += [f"| {kind} | {count} |" for kind, count in receipt_summary["errors"]]
    lines += ["", "## 高频程序片段（字面量剥离）", "",
              "| rank | 片段（截断） | 出现次数 | 跨物体数 | 建议 helper |",
              "| ---: | :--- | ---: | ---: | :--- |"]
    for index, entry in enumerate(cluster_summary["top"], 1):
        snippet = entry["source"].replace("|", "\\|").replace("\n", " ")[:160]
        lines.append(f"| {index} | `{snippet}` | {entry['count']} | "
                     f"{entry['object_count']} | "
                     f"{entry['suggested_helper'] or '—'} |")
    lines += ["", "## 审核决定", "",
              "设计会话（`p2s_design`）对前 5 个高频片段逐条判定；采纳的纯函数写入",
              "`src/p2s/dsl/helpers.py` 并配单元测试。本节在审核后补记决定与理由。",
              "",
              "## 复杂度约束", "",
              "- 只做一次「聚类 → 审核 → 上线」迭代；",
              "- helper 限纯函数、无外部状态、不覆盖现有命名；",
              "- D1 回归全绿后才算上线；回执通过 `helper_used` 记录使用。"]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"receipts": receipt_summary["receipts"],
                      "programs": cluster_summary["programs"],
                      "top": [{key: entry[key] for key in
                               ("id", "count", "object_count",
                                "suggested_helper")}
                              for entry in cluster_summary["top"][:5]]},
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
