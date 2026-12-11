"""Typed, serializable execution receipts for every tool call (Phase 3 P0/P1).

The receipt is the single accounting record emitted per tool call.  Its schema is
documented in ``docs/phase3/receipt_schema.md`` and consumed by the budget
circuit breaker, the replay tests and the Phase 4 handoff.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping

RECEIPT_FIELDS = (
    "ordinal",
    "verb",
    "args_digest",
    "elapsed_ms",
    "record_bytes",
    "images",
    "error",
    "budget_left",
    "role",
)
ROLES = ("coordinator", "object_author")


def digest_args(args: Mapping[str, Any] | Any) -> str:
    """Stable short digest of a call's arguments (no raw values stored)."""
    if isinstance(args, Mapping):
        payload = json.dumps(dict(args), sort_keys=True, ensure_ascii=False,
                             default=str).encode("utf-8")
    else:
        payload = str(args).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


class ReceiptError(ValueError):
    """Raised when a receipt payload does not match the schema."""


@dataclass(frozen=True)
class Receipt:
    ordinal: int
    verb: str
    args_digest: str
    elapsed_ms: float
    record_bytes: int
    images: int = 0
    error: dict[str, Any] | None = None
    budget_left: int = 0
    role: str = "object_author"
    extra: dict[str, Any] = field(default_factory=dict, compare=False)

    def __post_init__(self) -> None:
        if self.ordinal < 0:
            raise ReceiptError("ordinal must be non-negative")
        if not self.verb:
            raise ReceiptError("verb must be non-empty")
        if not self.args_digest:
            raise ReceiptError("args_digest must be non-empty")
        if self.elapsed_ms < 0:
            raise ReceiptError("elapsed_ms must be non-negative")
        if self.record_bytes < 0:
            raise ReceiptError("record_bytes must be non-negative")
        if self.images < 0:
            raise ReceiptError("images must be non-negative")
        if self.budget_left < 0:
            raise ReceiptError("budget_left must be non-negative")
        if self.role not in ROLES:
            raise ReceiptError(f"role must be one of {ROLES}, got {self.role!r}")
        if self.error is not None:
            if not isinstance(self.error, dict) or "kind" not in self.error:
                raise ReceiptError("error must be null or a dict with a 'kind'")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "ordinal": self.ordinal,
            "verb": self.verb,
            "args_digest": self.args_digest,
            "elapsed_ms": self.elapsed_ms,
            "record_bytes": self.record_bytes,
            "images": self.images,
            "error": self.error,
            "budget_left": self.budget_left,
            "role": self.role,
        }
        for key, value in self.extra.items():
            if key not in out:
                out[key] = value
        return out

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, strict: bool = True) -> "Receipt":
        if not isinstance(data, Mapping):
            raise ReceiptError("receipt must be a mapping")
        missing = [k for k in RECEIPT_FIELDS if k not in data]
        if missing:
            raise ReceiptError(f"missing receipt fields: {', '.join(missing)}")
        extras = {k: v for k, v in data.items() if k not in RECEIPT_FIELDS}
        if strict and extras:
            raise ReceiptError(f"unknown receipt fields: {', '.join(sorted(extras))}")
        return cls(
            ordinal=int(data["ordinal"]),
            verb=str(data["verb"]),
            args_digest=str(data["args_digest"]),
            elapsed_ms=float(data["elapsed_ms"]),
            record_bytes=int(data["record_bytes"]),
            images=int(data["images"]),
            error=data["error"] if data["error"] is None else dict(data["error"]),
            budget_left=int(data["budget_left"]),
            role=str(data["role"]),
            extra=extras,
        )

    @classmethod
    def from_json(cls, text: str, *, strict: bool = True) -> "Receipt":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ReceiptError(f"invalid receipt JSON: {exc}") from exc
        return cls.from_dict(data, strict=strict)
