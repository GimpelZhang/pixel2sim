"""Unit tests for text retrieval over a synthetic index (P2)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from p2s.retrieval.index import Index, query_text


def _index(tmp_path: Path) -> Index:
    records = [
        {"object_id": "chair-1", "category": "furn_chair", "category_name": "Chair",
         "family": "Seating", "subfamily": "Chairs", "domain": "Furniture",
         "renders": [], "structure": {"n_links": 1, "n_joints": 0}},
        {"object_id": "chair-2", "category": "furn_chair", "category_name": "Armchair",
         "family": "Seating", "subfamily": "Chairs", "domain": "Furniture",
         "renders": [], "structure": {"n_links": 2, "n_joints": 1}},
        {"object_id": "lamp-1", "category": "light_lamp", "category_name": "Desk lamp",
         "family": "Lighting", "subfamily": "Lamps", "domain": "Lighting",
         "renders": [], "structure": {"n_links": 2, "n_joints": 2}},
    ]
    root = tmp_path / "index"
    root.mkdir()
    np.save(root / "embeddings.npy", np.eye(3, dtype=np.float32))
    (root / "ids.json").write_text(json.dumps([r["object_id"] for r in records]))
    (root / "records.jsonl").write_text(
        "\n".join(json.dumps(r) for r in records) + "\n")
    (root / "meta.json").write_text(json.dumps({"encoder": "x", "dim": 3, "n_assets": 3}))
    return Index.load(root)


def test_index_round_trip(tmp_path):
    index = _index(tmp_path)
    assert index.ids == ["chair-1", "chair-2", "lamp-1"]
    assert index.meta["n_assets"] == 3


def test_text_query_ranks_same_category_first(tmp_path):
    index = _index(tmp_path)
    results = query_text(index, "chair", k=3)
    assert results[0]["category"] == "furn_chair"
    assert {r["object_id"] for r in results[:2]} == {"chair-1", "chair-2"}


def test_text_query_matches_category_name(tmp_path):
    index = _index(tmp_path)
    results = query_text(index, "Desk lamp", k=1)
    assert results[0]["object_id"] == "lamp-1"
    assert results[0]["score"] == 1.0


def test_text_query_returns_structure_summary(tmp_path):
    index = _index(tmp_path)
    result = query_text(index, "armchair", k=1)[0]
    assert result["structure"]["n_joints"] == 1
