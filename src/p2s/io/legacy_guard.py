"""Phase 7 P1: read-only guard for sealed evidence roots.

Phase 3-6 evidence roots are read-only for Phase 7 recalculation: recomputed
outputs always go to ``/mnt/E/pixel2sim/runs_p7`` (or another Phase 7 root).
Tools that write evidence default to refusing any target path under a legacy
root; ``allow_legacy=True`` is reserved for explicit one-off confirmations and
is never used by Phase 7 recalculation.

The roots are resolved through symlinks and checked component-wise so a path
like ``runs_p3/../runs_p3/foo`` or a symlink into ``runs_p3`` is still caught.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))

# Evidence roots sealed at the end of Phases 3-6 plus the broken-calibration
# baseline input.  ``docs/phase1``..``docs/phase6`` are sealed reports: append
# notes is not done through these helpers either.
LEGACY_RELATIVE_ROOTS = (
    "runs_p3",
    "runs_p4",
    "runs_p5",
    "runs_p6",
    "regression_p4",
    "regression_p5",
    "regression_p6",
    "scenes_p3_broken_baseline",
)
LEGACY_REPO_RELATIVE_ROOTS = (
    "docs/phase3",
    "docs/phase4",
    "docs/phase5",
    "docs/phase6",
)


class LegacyWriteError(PermissionError):
    """Raised when a tool tries to write into sealed Phase 3-6 evidence."""


def legacy_roots(data_root: str | Path | None = None,
                 repo_root: str | Path | None = None) -> tuple[Path, ...]:
    data = Path(data_root) if data_root is not None else DATA_ROOT
    roots = [data / name for name in LEGACY_RELATIVE_ROOTS]
    if repo_root is not None:
        repo = Path(repo_root)
        roots.extend(repo / name for name in LEGACY_REPO_RELATIVE_ROOTS)
    else:
        repo = Path(__file__).resolve().parents[3]
        roots.extend(repo / name for name in LEGACY_REPO_RELATIVE_ROOTS)
    return tuple(root.resolve() for root in roots)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def is_legacy_path(path: str | Path, *,
                   data_root: str | Path | None = None,
                   repo_root: str | Path | None = None) -> bool:
    """True when *path* resolves inside a sealed legacy evidence/doc root."""
    target = Path(path).expanduser()
    # ``strict=False`` resolves existing prefix components (symlinks) and
    # normalises ``..`` without requiring the final file to exist yet.
    resolved = target.resolve(strict=False)
    for root in legacy_roots(data_root=data_root, repo_root=repo_root):
        if _is_within(resolved, root):
            return True
    return False


def assert_writable(path: str | Path, *, allow_legacy: bool = False,
                    data_root: str | Path | None = None,
                    repo_root: str | Path | None = None) -> Path:
    """Return *path* as Path or raise LegacyWriteError for a legacy target."""
    target = Path(path)
    if not allow_legacy and is_legacy_path(
            target, data_root=data_root, repo_root=repo_root):
        raise LegacyWriteError(
            f"refusing to write to sealed legacy evidence root: {target} "
            f"(recomputation outputs belong under runs_p7)"
        )
    return target


def write_text(path: str | Path, text: str, *, allow_legacy: bool = False,
               data_root: str | Path | None = None,
               repo_root: str | Path | None = None,
               encoding: str = "utf-8") -> Path:
    target = assert_writable(path, allow_legacy=allow_legacy,
                             data_root=data_root, repo_root=repo_root)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding=encoding)
    return target


def write_json(path: str | Path, payload: Any, *, allow_legacy: bool = False,
               data_root: str | Path | None = None,
               repo_root: str | Path | None = None) -> Path:
    return write_text(path, json.dumps(payload, indent=2, ensure_ascii=False)
                      + "\n", allow_legacy=allow_legacy, data_root=data_root,
                      repo_root=repo_root)
