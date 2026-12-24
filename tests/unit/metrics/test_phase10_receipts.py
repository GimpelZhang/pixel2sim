"""Phase 10 P0: resume-safe receipt dedup keys."""

from __future__ import annotations

import json


def test_resume_duplicate_receipts_are_deduplicated(tmp_path):
    from tools.phase10.receipts_dedup import count_receipts

    traces = tmp_path / "traces"
    traces.mkdir()
    rows = [
        {"object_id": "a", "round": 1, "role": "object_author", "call_seq": 1},
        {"object_id": "a", "round": 1, "role": "object_author", "call_seq": 2},
        # duplicate written after a resume:
        {"object_id": "a", "round": 1, "role": "object_author", "call_seq": 1},
        {"object_id": "b", "round": 1, "role": "coordinator", "call_seq": 1},
    ]
    (traces / "tool_receipts.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    out = count_receipts(tmp_path)
    assert out["raw_lines"] == 4
    assert out["unique_calls"] == 3
    assert out["duplicate_lines"] == 1
    assert out["by_role"] == {"object_author": 2, "coordinator": 1}


def test_fallback_hash_key_when_fields_missing(tmp_path):
    from tools.phase10.receipts_dedup import count_receipts

    traces = tmp_path / "traces"
    traces.mkdir()
    rows = [
        {"timestamp": "2026-01-01T00:00:00", "role": "critic", "model": "gpt-6-luna"},
        {"timestamp": "2026-01-01T00:00:00", "role": "critic", "model": "gpt-6-luna"},
        {"timestamp": "2026-01-01T00:00:05", "role": "critic", "model": "gpt-6-luna"},
    ]
    (traces / "tool_receipts.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    out = count_receipts(tmp_path)
    assert out["unique_calls"] == 2
    assert out["duplicate_lines"] == 1
