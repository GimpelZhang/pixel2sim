"""Blender entry point: execute a DSL program and export link meshes (T4).

Invoked as:

    blender --background --python entry.py -- --request /job_out/request.json

The request JSON is::

    {"program": "/job/program.py", "out": "/job_out", "render_views": false}

Writes ``spec.json``, ``meshes/visual/<link>.obj`` and ``result.json`` into the
output directory, and exits non-zero on any error.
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
    program = Path(request["program"])
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        if not program.exists():
            raise FileNotFoundError(f"program not found: {program}")
        sys.path.insert(0, str(program.parent))
        import runpy
        namespace = runpy.run_path(str(program), run_name="__p2s_program__")

        from p2s.dsl import Program
        programs = [value for value in namespace.values()
                    if isinstance(value, Program)]
        if not programs:
            raise RuntimeError("program does not define a p2s.dsl.Program instance")
        program_obj = programs[-1]
        spec = program_obj.spec if getattr(program_obj, "_built", False) else program_obj.build()

        from p2s.dsl import blender_impl
        stats = blender_impl.build_asset(
            spec, out_dir, base_dir=program.parent,
            render_views=bool(request.get("render_views", False)))
        spec.to_json(out_dir / "spec.json")
        _write_result(out_dir, {"ok": True, "asset_id": spec.asset_id,
                                "links": stats})
        print(f"entry.py: built {spec.asset_id} ({len(spec.links)} links)")
        return 0
    except Exception as exc:  # noqa: BLE001 - report everything to the host
        tb = traceback.format_exc()
        _write_result(out_dir, {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                                "traceback": tb})
        print(tb, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
