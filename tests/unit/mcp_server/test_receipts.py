"""Unit tests for the tool-call receipt schema (P0/P1)."""

from __future__ import annotations

import pytest

from p2s.mcp_server.receipts import (
    RECEIPT_FIELDS,
    Receipt,
    ReceiptError,
    digest_args,
)


def _receipt(**overrides) -> Receipt:
    values = dict(
        ordinal=3,
        verb="build",
        args_digest="0123456789abcdef",
        elapsed_ms=1234.5,
        record_bytes=4096,
        images=2,
        error=None,
        budget_left=17,
        role="object_author",
    )
    values.update(overrides)
    return Receipt(**values)


def test_round_trip_json():
    receipt = _receipt()
    restored = Receipt.from_json(receipt.to_json())
    assert restored == receipt


def test_round_trip_dict_with_error():
    receipt = _receipt(error={"kind": "schema_violation", "message": "bad arg"})
    restored = Receipt.from_dict(receipt.to_dict())
    assert restored.error == {"kind": "schema_violation", "message": "bad arg"}


def test_schema_fields_exact():
    assert tuple(_receipt().to_dict().keys()) == RECEIPT_FIELDS


def test_extended_fields_round_trip():
    receipt = _receipt(artifact_digest="a" * 64,
                       helper_used=("row_copy", "yaw_grid"),
                       context_tokens=1234)
    restored = Receipt.from_json(receipt.to_json())
    assert restored == receipt
    assert restored.to_dict()["helper_used"] == ["row_copy", "yaw_grid"]


def test_phase3_receipt_without_extended_fields_is_readable():
    data = _receipt().to_dict()
    for key in ("artifact_digest", "helper_used", "context_tokens"):
        data.pop(key)
    restored = Receipt.from_dict(data)
    assert restored.artifact_digest is None
    assert restored.helper_used == ()
    assert restored.context_tokens is None


def test_invalid_extended_fields_are_rejected():
    with pytest.raises(ReceiptError):
        _receipt(artifact_digest="not-a-digest")
    with pytest.raises(ReceiptError):
        _receipt(helper_used=("",))
    with pytest.raises(ReceiptError):
        _receipt(context_tokens=-1)


def test_missing_field_is_rejected():
    data = _receipt().to_dict()
    data.pop("budget_left")
    with pytest.raises(ReceiptError):
        Receipt.from_dict(data)


def test_unknown_field_is_rejected_in_strict_mode():
    data = _receipt().to_dict()
    data["surprise"] = 1
    with pytest.raises(ReceiptError):
        Receipt.from_dict(data)
    # Non-strict keeps the extra field.
    assert Receipt.from_dict(data, strict=False).extra == {"surprise": 1}


def test_invalid_role_is_rejected():
    with pytest.raises(ReceiptError):
        _receipt(role="builder")


def test_error_must_have_kind():
    with pytest.raises(ReceiptError):
        _receipt(error={"message": "no kind"})


def test_negative_budget_is_rejected():
    with pytest.raises(ReceiptError):
        _receipt(budget_left=-1)


def test_digest_is_stable_and_order_independent():
    assert digest_args({"a": 1, "b": 2}) == digest_args({"b": 2, "a": 1})
    assert digest_args({"a": 1}) != digest_args({"a": 2})
    assert len(digest_args({"a": 1})) == 16
