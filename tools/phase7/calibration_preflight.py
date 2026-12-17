"""Phase 7 P1: mandatory calibration self-check before consuming scenes_p3.

Wraps ``tools/phase6/verify_render_calibration.py`` (roundtrip, cameras,
visibility, YCB adapter) and refuses to run when the output path is inside a
sealed Phase 3-6 root.  Every Phase 7 recalculation/re-evaluation calls
``ensure_calibration`` first; a failed check aborts the consuming tool.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))


def _load_verify():
    path = ROOT / "tools" / "phase6" / "verify_render_calibration.py"
    spec = importlib.util.spec_from_file_location(
        "phase6_verify_render_calibration", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def ensure_calibration(out_dir: str | Path,
                       *, scenes_root: str | Path | None = None,
                       skip_ycb: bool = False,
                       allow_legacy_write: bool = False) -> dict[str, Any]:
    """Run the self-check, writing ``<out_dir>/render_calibration.json``."""
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from p2s.io.legacy_guard import assert_writable

    out_dir = Path(out_dir)
    out_path = assert_writable(out_dir / "render_calibration.json",
                               allow_legacy=allow_legacy_write)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    verify = _load_verify()
    argv = ["--out", str(out_path)]
    if scenes_root is not None:
        argv += ["--scenes-root", str(scenes_root)]
    if skip_ycb:
        argv.append("--skip-ycb")
    rc = int(verify.main(argv) or 0)
    payload: dict[str, Any] = {}
    if out_path.exists():
        try:
            payload = json.loads(out_path.read_text(encoding="utf-8"))
        except ValueError:
            payload = {}
    return {
        "ok": bool(rc == 0 and payload.get("ok")),
        "returncode": rc,
        "out": str(out_path),
        "scenes_ok": sum(1 for item in payload.get("scenes") or []
                         if item.get("ok")),
        "scenes_total": len(payload.get("scenes") or []),
        "ycb_ok": bool((payload.get("ycb") or {}).get("ok")),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir",
                        default=str(DATA_ROOT / "runs_p7" / "p1"))
    parser.add_argument("--scenes-root", default=None)
    parser.add_argument("--skip-ycb", action="store_true")
    args = parser.parse_args()
    result = ensure_calibration(args.out_dir, scenes_root=args.scenes_root,
                                skip_ycb=args.skip_ycb)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["ok"] else 1)
