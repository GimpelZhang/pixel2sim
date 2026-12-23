"""Phase 8: process-level serialization of GPU work via an advisory file lock.

The plan keeps GPU tasks strictly serial.  When multiple scene processes run
concurrently (API/LLM latency dominates), every GPU-using operation acquires
this lock so only one process touches the GPU at a time while LLM calls wait
unlocked.
"""

from __future__ import annotations

import contextlib
import functools
import os
import time
from pathlib import Path
from typing import Any, Iterator


@contextlib.contextmanager
def gpu_serial(label: str = "") -> Iterator[None]:
    if os.environ.get("P2S_GPU_SERIAL", "1") in ("0", "false", "False"):
        yield
        return
    path = Path(os.environ.get("P2S_GPU_LOCK_FILE",
                               "/mnt/E/pixel2sim/.gpu_serial.lock"))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "a+")
    except OSError:
        yield
        return
    try:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def gpu_serialized(fn):
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        with gpu_serial(getattr(fn, "__name__", "")):
            return fn(*args, **kwargs)

    return wrapper
