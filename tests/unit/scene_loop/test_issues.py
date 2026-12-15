"""Phase 4 P3: issue ledger, inbox and status transitions."""

from __future__ import annotations

import json

from p2s.scene_loop.issues import (IssueLedger, inbox_cards, write_inbox)


def test_open_matches_same_issue_across_rounds(tmp_path):
    ledger = IssueLedger(tmp_path / "issues.json", round_index=1)
    first = ledger.open("missing_entity", "oven", detail={"extent_m": 0.4})
    ledger.round = 2
    second = ledger.open("missing_entity", "oven", detail={"extent_m": 0.4})
    assert first["id"] == second["id"]
    assert len(ledger.issues) == 1
    assert second["last_round"] == 2


def test_reopening_a_closed_issue_marks_regression(tmp_path):
    ledger = IssueLedger(tmp_path / "issues.json", round_index=1)
    issue = ledger.open("regression", "sink", views=["orbit00"])
    ledger.close(issue["id"])
    ledger.round = 2
    again = ledger.open("regression", "sink", views=["orbit00"])
    assert again["status"] == "regression"


def test_unresolved_after_two_open_rounds(tmp_path):
    ledger = IssueLedger(tmp_path / "issues.json", round_index=1)
    ledger.open("frame_regression", None, views=["orbit00"])
    assert ledger.tick(2) == []
    changed = ledger.tick(3)
    assert len(changed) == 1
    assert changed[0]["status"] == "unresolved"


def test_status_and_sorted_open(tmp_path):
    ledger = IssueLedger(tmp_path / "issues.json", round_index=1)
    later = ledger.open("missing_entity", "b")
    ledger.round = 2
    earlier = ledger.open("missing_entity", "a")
    order = [issue["object_id"] for issue in ledger.sorted_open()]
    assert order == ["b", "a"]
    ledger.set_status(later["id"], "disputed")
    assert [issue["object_id"] for issue in ledger.open_issues()] == ["a"]


def test_inbox_cards_are_sorted_by_age(tmp_path):
    object_dir = tmp_path / "objects" / "oven"
    early = {"id": "e1", "created_at": "2026-01-01T00:00:00+08:00"}
    late = {"id": "l1", "created_at": "2026-01-02T00:00:00+08:00"}
    write_inbox(object_dir, early, {"observation": b"png"})
    write_inbox(object_dir, late, {"regressed": b"png"})
    cards = inbox_cards(object_dir)
    assert [card["id"] for card in cards] == ["e1", "l1"]
    assert (object_dir / "inbox" / "e1" / "observation.png").exists()
