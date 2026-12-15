"""Typed, serializable execution receipts for every tool call (Phase 3 P0/P1).

The receipt is the single accounting record emitted per tool call.  Its schema is
documented in ``docs/phase3/receipt_schema.md`` and consumed by the budget
circuit breaker, the replay tests and the Phase 4 handoff.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

# Phase 3 core fields (required for every receipt, including old ones).
CORE_FIELDS = (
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
# Phase 4 additions (P0): optional when reading old receipts, always emitted
# by new ones.  See docs/phase4/receipts.md.
EXTENDED_FIELDS = (
    "artifact_digest",
    "helper_used",
    "context_tokens",
)
RECEIPT_FIELDS = CORE_FIELDS + EXTENDED_FIELDS
ROLES = ("coordinator", "object_author")


def digest_args(args: Mapping[str, Any] | Any) -> str:
    """Stable short digest of a call's arguments (no raw values stored)."""
    if isinstance(args, Mapping):
        payload = json.dumps(dict(args), sort_keys=True, ensure_ascii=False,
                             default=str).encode("utf-8")
    else:
        payload = str(args).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def file_digest(path: str | Path) -> str | None:
    """SHA-256 of a produced artifact file; ``None`` when the file is absent.

    Used to fill ``artifact_digest`` on receipts so downstream analysis can tie
    a receipt to the exact artifact bytes it produced.
    """
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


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
    # Phase 4 trace extensions (optional so Phase 3 receipts stay readable).
    artifact_digest: str | None = None
    helper_used: tuple[str, ...] = ()
    context_tokens: int | None = None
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
        if self.artifact_digest is not None:
            if (not isinstance(self.artifact_digest, str)
                    or len(self.artifact_digest) != 64
                    or any(c not in "0123456789abcdef" for c in self.artifact_digest)):
                raise ReceiptError("artifact_digest must be a 64-char lowercase sha256 hex")
        if not isinstance(self.helper_used, tuple) or any(
                not isinstance(name, str) or not name for name in self.helper_used):
            raise ReceiptError("helper_used must be a tuple of non-empty strings")
        if self.context_tokens is not None:
            if not isinstance(self.context_tokens, int) or self.context_tokens < 0:
                raise ReceiptError("context_tokens must be null or a non-negative int")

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
            "artifact_digest": self.artifact_digest,
            "helper_used": list(self.helper_used),
            "context_tokens": self.context_tokens,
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
        missing = [k for k in CORE_FIELDS if k not in data]
        if missing:
            raise ReceiptError(f"missing receipt fields: {', '.join(missing)}")
        extras = {k: v for k, v in data.items() if k not in RECEIPT_FIELDS}
        if strict and extras:
            raise ReceiptError(f"unknown receipt fields: {', '.join(sorted(extras))}")
        helper_used = data.get("helper_used") or []
        if isinstance(helper_used, list):
            helper_used = tuple(helper_used)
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
            artifact_digest=data.get("artifact_digest"),
            helper_used=helper_used,
            context_tokens=data.get("context_tokens"),
            extra=extras,
        )

    @classmethod
    def from_json(cls, text: str, *, strict: bool = True) -> "Receipt":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ReceiptError(f"invalid receipt JSON: {exc}") from exc
        return cls.from_dict(data, strict=strict)
