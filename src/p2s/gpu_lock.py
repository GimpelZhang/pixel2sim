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
import sys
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
    except OSError as exc:
        msg = (f"[gpu_lock] GPU serialize lock unavailable ({path}: "
               f"{type(exc).__name__}: {exc}); running WITHOUT GPU lock")
        if os.environ.get("P2S_GPU_SERIAL_STRICT", "0") in ("1", "true", "True"):
            raise RuntimeError(msg) from exc
        print(msg, file=sys.stderr, flush=True)
        yield
        return
    try:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            _release_cuda_cache()
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def gpu_serialized(fn):
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        with gpu_serial(getattr(fn, "__name__", "")):
            return fn(*args, **kwargs)

    return wrapper


def _release_cuda_cache() -> None:
    """Return cached CUDA blocks to the driver after a serialized GPU section.

    Phase 8 ran four scene processes concurrently; each PyTorch process kept
    its caching-allocator blocks (several GB) after fit/look, starving the
    SAM3/MoGe workers in other processes and causing CUDA OOM -> measurement
    fallback (the measured root cause of the 57-80% depth-region fallback).
    Releasing the cache after every GPU section keeps the peak bounded.
    """
    import sys

    torch = sys.modules.get("torch")
    if torch is None:
        return
    try:
        if torch.cuda.is_available() and torch.cuda.is_initialized():
            torch.cuda.empty_cache()
    except Exception:
        pass
