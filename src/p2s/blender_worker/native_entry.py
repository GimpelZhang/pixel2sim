"""Blender entry point: native geometry materialization (Phase 17 P3b).

Invoked as:

    blender --background --python native_entry.py -- --request request.json

The request is ``{"mode": "native_materialize", "spec": ".../spec.json",
"out": "..."}``.  Blender builds the geometry from the DSL AssetSpec solids
natively (no host twin npz arrays) and exports ``meshes/visual/<link>.obj``.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

_HERE = Path(__file__).resolve()
_SRC = _HERE.parents[2]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


def _write_result(out_dir: Path, payload: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "native_result.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    request_path = None
    for index, arg in enumerate(argv):
        if arg == "--request" and index + 1 < len(argv):
            request_path = Path(argv[index + 1])
    if request_path is None:
        print("native_entry.py: missing --request PATH", file=sys.stderr)
        return 2
    request = json.loads(request_path.read_text(encoding="utf-8"))
    out_dir = Path(request["out"])
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        if request.get("mode") != "native_materialize":
            raise ValueError(f"unsupported request mode {request.get('mode')!r}")
        from p2s.dsl.spec import AssetSpec
        from p2s.dsl import blender_native_impl

        spec = AssetSpec.from_json(request["spec"])
        stats = blender_native_impl.materialize_asset_native(spec, out_dir)
        _write_result(out_dir, {"ok": True, "asset_id": spec.asset_id,
                                "links": stats, "native": True})
        print(f"native_entry.py: materialized {spec.asset_id} "
              f"({len(spec.links)} links) natively")
        return 0
    except Exception as exc:  # noqa: BLE001
        tb = traceback.format_exc()
        _write_result(out_dir, {"ok": False,
                                "error": f"{type(exc).__name__}: {exc}",
                                "traceback": tb})
        print(tb, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
