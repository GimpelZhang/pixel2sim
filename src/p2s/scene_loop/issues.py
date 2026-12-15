"""Cross-round issue ledger and per-object inbox (Phase 4 P3, paper A.2.3).

Issues are identified by ``(kind, object_id, views)`` so the same problem seen in
consecutive repair rounds updates one record instead of spawning duplicates.
Statuses: ``open``, ``closed``, ``disputed``, ``regression``, ``unresolved``.
An issue still open two rounds after it was first seen becomes ``unresolved``.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

STATUSES = ("open", "closed", "disputed", "regression", "unresolved")
MAX_OPEN_ROUNDS = 2


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _issue_id(kind: str, object_id: str | None, views: Iterable[str]) -> str:
    key = json.dumps([kind, object_id, sorted(set(views))], sort_keys=True)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


class IssueLedger:
    def __init__(self, path: str | Path, *, round_index: int = 0) -> None:
        self.path = Path(path)
        self.round = int(round_index)
        self.issues: list[dict[str, Any]] = []
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8")) or {}
                self.issues = list(data.get("issues") or [])
            except (OSError, ValueError):
                self.issues = []

    # -- persistence -----------------------------------------------------
    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"round": self.round, "issues": self.issues,
                   "updated_at": _now()}
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        tmp.replace(self.path)

    # -- mutation --------------------------------------------------------
    def open(self, kind: str, object_id: str | None = None, *,
             views: Iterable[str] = (), detail: Any = None,
             status: str = "open") -> dict[str, Any]:
        views = sorted(set(str(v) for v in views))
        issue_id = _issue_id(kind, object_id, views)
        now = _now()
        for issue in self.issues:
            if issue["id"] != issue_id:
                continue
            issue["last_round"] = self.round
            issue["updated_at"] = now
            if issue["status"] in ("closed", "unresolved"):
                # A closed problem re-appearing is a regression.
                issue["status"] = "regression"
            elif issue["status"] == "open" and status == "regression":
                issue["status"] = "regression"
            if detail is not None:
                issue["detail"] = detail
            self.save()
            return issue
        issue = {
            "id": issue_id,
            "kind": kind,
            "object_id": object_id,
            "views": views,
            "status": status if status in STATUSES else "open",
            "first_round": self.round,
            "last_round": self.round,
            "detail": detail,
            "created_at": now,
            "updated_at": now,
        }
        self.issues.append(issue)
        self.save()
        return issue

    def set_status(self, issue_id: str, status: str, *,
                   note: str | None = None) -> dict[str, Any] | None:
        if status not in STATUSES:
            raise ValueError(f"unknown issue status {status!r}")
        for issue in self.issues:
            if issue["id"] != issue_id:
                continue
            issue["status"] = status
            issue["updated_at"] = _now()
            issue["last_round"] = self.round
            if note is not None:
                issue["note"] = note
            self.save()
            return issue
        return None

    def close(self, issue_id: str, *, note: str | None = None) -> None:
        self.set_status(issue_id, "closed", note=note)

    def tick(self, round_index: int | None = None,
             *, max_open_rounds: int = MAX_OPEN_ROUNDS) -> list[dict[str, Any]]:
        """Advance the round; open issues older than the limit become unresolved."""
        if round_index is not None:
            self.round = int(round_index)
        changed = []
        for issue in self.issues:
            if issue["status"] != "open":
                continue
            if self.round - int(issue["first_round"]) >= max_open_rounds:
                issue["status"] = "unresolved"
                issue["updated_at"] = _now()
                changed.append(issue)
        if changed:
            self.save()
        return changed

    # -- queries ---------------------------------------------------------
    def by_status(self, status: str) -> list[dict[str, Any]]:
        return [issue for issue in self.issues if issue["status"] == status]

    def open_issues(self) -> list[dict[str, Any]]:
        return self.by_status("open")

    def sorted_open(self) -> list[dict[str, Any]]:
        return sorted(self.by_status("open"),
                      key=lambda issue: (issue["first_round"],
                                         issue["created_at"]))


def write_inbox(object_dir: str | Path, issue: Mapping[str, Any],
                images: Mapping[str, bytes]) -> Path:
    """Write one inbox card: issue JSON plus observation/accepted/regressed PNGs."""
    inbox = Path(object_dir) / "inbox" / str(issue["id"])
    inbox.mkdir(parents=True, exist_ok=True)
    payload = {**dict(issue), "written_at": _now()}
    (inbox / "issue.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, data in images.items():
        suffix = "" if str(name).endswith(".png") else ".png"
        (inbox / f"{name}{suffix}").write_bytes(data)
    return inbox


def inbox_cards(object_dir: str | Path) -> list[dict[str, Any]]:
    """Inbox cards sorted by issue age (oldest first)."""
    root = Path(object_dir) / "inbox"
    cards = []
    if not root.is_dir():
        return cards
    for card in root.iterdir():
        path = card / "issue.json"
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        data["_dir"] = str(card)
        cards.append(data)
    return sorted(cards, key=lambda card: card.get("created_at") or "")
