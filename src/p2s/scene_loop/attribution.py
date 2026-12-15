"""Regression attribution and rollback (Phase 4 P3, paper A.2.3).

When a repair round makes the render worse than the accepted state, objects
changed since acceptance are scored by how much of the degradation they explain.
Candidates whose rollback removes at least half of the degradation and does not
create a new degraded view are reverted to their accepted artifacts; the three
views (observation, accepted render, regressed render) go to the object inbox.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Iterable, Mapping

SNAPSHOT_FILES = ("object.xml", "program.py", "fit.json", "facts.json",
                  "report.json", "physics.json", "spec.json")
SNAPSHOT_DIRNAME = "_accepted"


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def snapshot_accepted(run_dir: str | Path) -> dict[str, Any]:
    """Copy every object's accepted artifacts into ``objects/<id>/_accepted``."""
    run_dir = Path(run_dir)
    objects_dir = run_dir / "objects"
    saved: dict[str, Any] = {}
    if not objects_dir.is_dir():
        return saved
    for object_dir in sorted(objects_dir.iterdir()):
        if not object_dir.is_dir() or not (object_dir / "object.xml").exists():
            continue
        target = object_dir / SNAPSHOT_DIRNAME
        target.mkdir(parents=True, exist_ok=True)
        files = {}
        for name in SNAPSHOT_FILES:
            source = object_dir / name
            if not source.exists():
                continue
            shutil.copy2(source, target / name)
            files[name] = _digest(source)
        saved[object_dir.name] = {"files": files}
    (run_dir / "scene" / "accepted.json").write_text(
        json.dumps({"objects": saved}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return saved


def _accepted_manifest(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "scene" / "accepted.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("objects") or {}
    except (OSError, ValueError):
        return {}


def changed_objects(run_dir: str | Path) -> list[str]:
    """Objects whose current artifacts differ from the accepted snapshot."""
    run_dir = Path(run_dir)
    manifest = _accepted_manifest(run_dir)
    changed = []
    for object_id, entry in manifest.items():
        object_dir = run_dir / "objects" / object_id
        if not object_dir.is_dir():
            changed.append(object_id)
            continue
        for name, accepted_digest in (entry.get("files") or {}).items():
            if _digest(object_dir / name) != accepted_digest:
                changed.append(object_id)
                break
    return sorted(set(changed))


def rollback(run_dir: str | Path, object_id: str) -> list[str]:
    """Restore one object's accepted artifacts; returns the restored names."""
    run_dir = Path(run_dir)
    object_dir = run_dir / "objects" / object_id
    snapshot = object_dir / SNAPSHOT_DIRNAME
    restored = []
    if not snapshot.is_dir():
        return restored
    for source in snapshot.iterdir():
        if not source.is_file():
            continue
        shutil.copy2(source, object_dir / source.name)
        restored.append(source.name)
    return restored


def regression_scores(per_object_delta: Mapping[str, Mapping[str, float]],
                      *, threshold_m: float = 0.02) -> dict[str, float]:
    """Object -> fraction of its views whose median depth move exceeds threshold."""
    scores = {}
    for object_id, views in per_object_delta.items():
        if not views:
            continue
        exceeded = sum(1 for value in views.values() if value >= threshold_m)
        scores[object_id] = exceeded / float(len(views))
    return scores


def degradation_count(implicated: Mapping[str, Any],
                      *, threshold_m: float = 0.02) -> int:
    """Number of (object, view) pairs whose depth move exceeds the threshold."""
    total = 0
    for views in implicated.values():
        values = views.values() if isinstance(views, Mapping) else views
        total += sum(1 for value in values if float(value) >= threshold_m)
    return int(total)


def choose_rollbacks(
        candidates: Iterable[str],
        scores: Mapping[str, float],
        before_degradation: int,
        evaluate_after_rollback: Any,
        *, min_responsibility: float = 0.5) -> dict[str, Any]:
    """Rollback candidates that explain at least half of the degradation.

    ``evaluate_after_rollback(object_id)`` must return
    ``{"degradation": int, "new_views": int}`` after that object is reverted.
    The caller is responsible for restoring a candidate that is rejected.
    """
    before = int(before_degradation)
    accepted: list[str] = []
    rejected: list[str] = []
    for object_id in sorted(candidates, key=lambda name: scores.get(name, 0.0),
                            reverse=True):
        result = evaluate_after_rollback(object_id)
        after = int(result["degradation"])
        removed = (before - after) / before if before else 0.0
        if removed >= min_responsibility and int(result.get("new_views", 0)) == 0:
            accepted.append(object_id)
            before = after
        else:
            rejected.append(object_id)
    return {"accepted": accepted, "rejected": rejected,
            "min_responsibility": min_responsibility}


def png_bytes(rgb: Any) -> bytes:
    import io

    from PIL import Image

    image = Image.fromarray(rgb.astype("uint8"))
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()
