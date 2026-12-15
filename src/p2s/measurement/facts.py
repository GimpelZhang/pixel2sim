"""Facts files: measured values with explicit provenance (Phase 3 P1).

Paper A.2.1 keeps facts and fitted values apart: a fact records where a value
came from (observation vs inference vs ground truth), and fitting writes its
own file rather than rewriting the program text.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

SOURCE_KINDS = ("observed", "inferred", "ground_truth")


def _check_source(source: Mapping[str, Any]) -> dict[str, Any]:
    kind = source.get("kind")
    if kind not in SOURCE_KINDS:
        raise ValueError(f"fact source kind must be one of {SOURCE_KINDS}, got {kind!r}")
    return dict(source)


def _check_confidence(confidence: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if confidence is None:
        return None
    kind = confidence.get("kind")
    if kind not in ("high", "medium", "low", "untrusted"):
        raise ValueError(f"confidence.kind must be high|medium|low|untrusted, got {kind!r}")
    untrusted = bool(confidence.get("untrusted", kind == "untrusted"))
    loss = confidence.get("loss_fraction")
    if loss is not None and not (0.0 <= float(loss) <= 1.0):
        raise ValueError("confidence.loss_fraction must be within [0, 1]")
    out = dict(confidence)
    out["untrusted"] = untrusted
    return out


def make_facts(object_id: str, *, bbox: Mapping[str, Any] | None = None,
               source: Mapping[str, Any], links: Mapping[str, Any] | None = None,
               views: list[str] | None = None, notes: list[str] | None = None,
               extra: Mapping[str, Any] | None = None,
               confidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "object_id": object_id,
        "source": _check_source(source),
        "confidence": _check_confidence(confidence),
        "bbox": dict(bbox) if bbox is not None else None,
        "links": {name: dict(value) for name, value in (links or {}).items()},
        "views": list(views or []),
        "notes": list(notes or []),
    }
    if extra:
        payload.update(dict(extra))
    return payload


def write_facts(path: str | Path, facts: Mapping[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(facts, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    tmp.replace(path)
    return path


def read_facts(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))
