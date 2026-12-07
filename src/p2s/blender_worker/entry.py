"""Blender entry point: materialize precomputed tensor-side meshes (P2).

Invoked as:

    blender --background --python entry.py -- --request /job_out/.blender_job/request.json

The host has already executed the program with the tensor-side kernels.  The
request JSON is::

    {"mode": "materialize",
     "spec": "<out>/spec.json",
     "twin": "<out>/meshes/twin",
     "out": "<out>",
     "render_views": false}

Writes ``meshes/visual/<link>.obj`` and ``result.json``; exits non-zero on any
error.  Blender never runs the DSL program or computes geometry.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

# Running as a script puts blender_worker/ on sys.path, not src/.
_HERE = Path(__file__).resolve()
_SRC = _HERE.parents[2]  # .../src
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


def _write_result(out_dir: Path, payload: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(payload, indent=2) + "\n",
                                         encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    request_path = None
    for index, arg in enumerate(argv):
        if arg == "--request" and index + 1 < len(argv):
            request_path = Path(argv[index + 1])
    if request_path is None:
        print("entry.py: missing --request PATH", file=sys.stderr)
        return 2

    request = json.loads(request_path.read_text(encoding="utf-8"))
    out_dir = Path(request["out"])
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        mode = request.get("mode")
        if mode != "materialize":
            raise ValueError(f"unsupported request mode {mode!r}; Phase 2 only "
                             f"materializes precomputed tensor meshes")
        from p2s.dsl.spec import AssetSpec
        from p2s.dsl import blender_impl

        spec = AssetSpec.from_json(request["spec"])
        stats = blender_impl.materialize_asset(
            spec, request["twin"], out_dir,
            render_views=bool(request.get("render_views", False)))
        _write_result(out_dir, {"ok": True, "asset_id": spec.asset_id,
                                "links": stats})
        print(f"entry.py: materialized {spec.asset_id} ({len(spec.links)} links)")
        return 0
    except Exception as exc:  # noqa: BLE001 - report everything to the host
        tb = traceback.format_exc()
        _write_result(out_dir, {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                                "traceback": tb})
        print(tb, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
