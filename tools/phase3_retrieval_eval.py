#!/usr/bin/env python3
"""Phase 3 P2 retrieval quality evaluation.

Runs 10 text queries (category names) and 10 image queries (front renders) against
the built index, checks whether the top hit is the same category, and writes
``docs/phase3/retrieval_eval.md`` plus a JSON record.  A category-name match is
automatic; the image list includes the top-3 neighbours for the design session's
visual spot check.

    P2S_RUN_NETWORK=host tools/run.sh python tools/phase3_retrieval_eval.py
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INDEX = Path("/mnt/E/pixel2sim/retrieval")
DEFAULT_OUT = REPO_ROOT / "docs" / "phase3" / "retrieval_eval.md"
DEFAULT_JSON = Path("/mnt/E/pixel2sim/runs_p3/p2_retrieval_eval.json")


def _rows_for(results):
    return [{"object_id": r["object_id"], "category": r["category"],
             "category_name": r.get("category_name"), "score": r["score"]}
            for r in results]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument("--device", default=None)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--n", type=int, default=10)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--json-out", default=str(DEFAULT_JSON))
    args = parser.parse_args(argv)

    from p2s.retrieval.encoder import Encoder
    from p2s.retrieval.fewshot import assemble
    from p2s.retrieval.index import Index, query_text

    index = Index.load(args.index)
    rng = random.Random(args.seed)
    by_category: dict[str, list[dict]] = {}
    for record in index.records:
        by_category.setdefault(record.get("category"), []).append(record)
    categories = sorted(c for c, rows in by_category.items() if len(rows) >= 3)
    if len(categories) < args.n:
        categories = sorted(by_category)
    rng.shuffle(categories)
    text_categories = categories[:args.n]

    text_rows = []
    text_hits = 0
    for category in text_categories:
        query = by_category[category][0].get("category_name") or category
        results = query_text(index, query, k=3)
        top = results[0] if results else None
        hit = bool(top and top["category"] == category)
        text_hits += hit
        text_rows.append({"query": query, "expected_category": category, "hit": hit,
                          "top3": _rows_for(results)})

    # Image queries: one front render per distinct category.
    shuffled = list(index.records)
    rng.shuffle(shuffled)
    image_records = []
    used = set()
    for record in shuffled:
        renders = [p for p in record.get("renders") or [] if Path(p).exists()]
        if not renders or record.get("category") in used:
            continue
        used.add(record.get("category"))
        image_records.append({**record, "query_render": renders[0]})
        if len(image_records) >= args.n:
            break

    encoder = Encoder(device=args.device)
    vectors = encoder.embed_path_groups([[r["query_render"]] for r in image_records])
    score_matrix = index.embeddings @ vectors.T
    image_rows = []
    image_hits = 0
    for column, record in enumerate(image_records):
        scores = score_matrix[:, column].copy()
        order = [i for i in np.argsort(-scores) if index.ids[i] != record["object_id"]][:3]
        top = index.records[order[0]]
        hit = top.get("category") == record.get("category")
        image_hits += hit
        image_rows.append({
            "query_object": record["object_id"],
            "query_category": record.get("category"),
            "query_category_name": record.get("category_name"),
            "hit": hit,
            "top3": [{"object_id": index.ids[i], "category": index.records[i].get("category"),
                      "category_name": index.records[i].get("category_name"),
                      "score": round(float(scores[i]), 6)} for i in order],
        })

    total_hits = text_hits + image_hits
    total = len(text_rows) + len(image_rows)

    fewshot = None
    if image_rows:
        first = image_rows[0]
        neighbours = [index.records[index.ids.index(row["object_id"])]
                      for row in first["top3"]]
        try:
            fewshot = assemble(neighbours)
        except Exception as exc:  # report, do not fail the retrieval eval
            fewshot = {"error": f"{type(exc).__name__}: {exc}"}

    payload = {
        "index": str(args.index), "seed": args.seed,
        "encoder": index.meta.get("encoder"), "n_assets": index.meta.get("n_assets"),
        "text_hits": text_hits, "image_hits": image_hits,
        "total_hits": total_hits, "total": total,
        "threshold": 15, "passed": total_hits >= 15,
        "text": text_rows, "image": image_rows,
        "fewshot": {
            "neighbor_count": len((fewshot or {}).get("neighbors") or []),
            "program_example": ((fewshot or {}).get("program_example") or {}).get("path"),
            "error": (fewshot or {}).get("error"),
        },
    }
    json_out = Path(args.json_out)
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")

    lines = [
        "# Phase 3 检索库质量评估（P2）",
        "",
        f"- 索引：`{args.index}`（{index.meta.get('n_assets')} 个资产，编码器 "
        f"`{index.meta.get('encoder')}`）",
        f"- 查询：10 条类目名 + 10 条图像（seed {args.seed}）",
        f"- 判定：同类目命中 **{total_hits}/{total}**（门槛 15/20）→ "
        f"**{'通过' if total_hits >= 15 else '未通过'}**",
        "- 「同类目」按 `category` 字段精确匹配；视觉相近的抽查列留给设计会话复核。",
        "",
        "## 文本查询",
        "",
        "| 查询 | 期望类目 | 命中 | Top-3 |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for row in text_rows:
        top3 = ", ".join(f"{r['object_id']} ({r['score']:.3f})" for r in row["top3"])
        lines.append(f"| {row['query']} | `{row['expected_category']}` | "
                     f"{'✓' if row['hit'] else '✗'} | {top3} |")
    lines += [
        "",
        "## 图像查询",
        "",
        "| 查询物体 | 期望类目 | 命中 | Top-3（供人工抽查视觉相近） |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for row in image_rows:
        top3 = ", ".join(f"{r['object_id']} ({r['score']:.3f})" for r in row["top3"])
        lines.append(f"| {row['query_object']} | `{row['query_category']}` | "
                     f"{'✓' if row['hit'] else '✗'} | {top3} |")
    lines += [
        "",
        "## 少样本注入",
        "",
        f"- 邻居数：{(fewshot or {}).get('neighbor_count', 0)}",
        f"- DSL 示例：`{((fewshot or {}).get('program_example') or {}).get('path')}`",
        f"- 错误：{(fewshot or {}).get('error') or '无'}",
        "",
        "> 图像查询的 Top-3 需人工抽查「是否目视相近」；类目匹配只是自动代理指标。",
        "",
    ]
    Path(args.out).write_text("\n".join(lines), encoding="utf-8")
    print(f"retrieval eval: {total_hits}/{total} category hits, "
          f"{'PASS' if total_hits >= 15 else 'FAIL'} -> {args.out}")
    return 0 if total_hits >= 15 else 1


if __name__ == "__main__":
    sys.exit(main())
