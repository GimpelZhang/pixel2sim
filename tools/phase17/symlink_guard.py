#!/usr/bin/env python3
"""Phase 17 arm-build symlink guards (incident prevention, design ruling).

* arm roots must be materialized (no symlinks anywhere, including shared mesh
  aliases such as ``oven_microwave_stack_inst1 -> oven_microwave_stack``);
* the source tree must be byte-unchanged before/after an arm build.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Iterable


def find_symlinks(root: str | Path) -> list[str]:
    root = Path(root)
    out: list[str] = []
    if root.is_symlink():
        return [str(root)]
    for current, dirs, files in os.walk(root, followlinks=False):
        cur = Path(current)
        for name in list(dirs) + list(files):
            path = cur / name
            if path.is_symlink():
                out.append(str(path))
    return out


def assert_no_symlinks(root: str | Path, *, label: str = "arm") -> None:
    hits = find_symlinks(root)
    if hits:
        raise RuntimeError(
            f"{label} tree contains {len(hits)} symlink(s); arm roots must be "
            f"fully materialized (first: {hits[:5]})")


def tree_digest(root: str | Path,
                skip_names: Iterable[str] = ("evaluation", "traces",
                                             "derived")) -> str:
    """Deterministic digest over file paths + contents (for source guard)."""
    root = Path(root)
    skip = set(skip_names)
    h = hashlib.sha256()
    entries: list[Path] = []
    for current, dirs, files in os.walk(root, followlinks=False):
        cur = Path(current)
        if cur == root:
            dirs[:] = [d for d in dirs if d not in skip]
        for name in files:
            entries.append(cur / name)
    for path in sorted(entries, key=lambda p: str(p.relative_to(root))):
        rel = str(path.relative_to(root))
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        if path.is_symlink():
            h.update(b"SYMLINK:" + os.readlink(path).encode("utf-8"))
        else:
            h.update(hashlib.sha256(path.read_bytes()).digest())
        h.update(b"\n")
    return h.hexdigest()


def file_manifest(root: str | Path) -> dict[str, str]:
    root = Path(root)
    manifest: dict[str, str] = {}
    for current, dirs, files in os.walk(root, followlinks=False):
        cur = Path(current)
        for name in files:
            path = cur / name
            rel = str(path.relative_to(root))
            if path.is_symlink():
                manifest[rel] = "SYMLINK:" + os.readlink(path)
            else:
                manifest[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return dict(sorted(manifest.items()))


def materialize_tree(src: str | Path, dst: str | Path, *,
                     skip_top: Iterable[str] = ("evaluation", "traces",
                                                "derived")) -> None:
    """Copy a tree dereferencing every symlink into a real destination."""
    src = Path(src)
    dst = Path(dst)
    if dst.exists():
        shutil_rmtree(dst)
    skip = set(skip_top)
    dst.mkdir(parents=True, exist_ok=True)
    for item in sorted(src.iterdir()):
        if item.name in skip:
            continue
        _copy_real_recursive(item, dst / item.name)
    assert_no_symlinks(dst, label=str(dst))


def shutil_rmtree(path: Path) -> None:
    import shutil
    if path.is_symlink() or path.is_file():
        path.unlink()
    else:
        shutil.rmtree(path)


def _copy_real_recursive(src: Path, dst: Path) -> None:
    import shutil
    resolved = src.resolve() if src.is_symlink() else src
    if resolved.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for item in sorted(resolved.iterdir()):
            _copy_real_recursive(item, dst / item.name)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(resolved, dst)
