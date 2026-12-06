"""Command-line entry point for p2s.

Sub-commands are registered here as their modules land (T1: `data`, T2:
`analyze`, T3: `import-neoworld`, T4: `build`, T7: `export`, T9: `validate`,
`run-all`).  At T0 only `--version` exists, which is what the T0 acceptance
criterion asks for.
"""

from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version as pkg_version


def _version() -> str:
    try:
        return pkg_version("p2s")
    except PackageNotFoundError:  # running from a source tree without install
        return "0.0.0+uninstalled"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="p2s",
        description="pixel2sim Phase 1: DSL/NeoWorld-10K -> AssetSpec -> MuJoCo",
    )
    parser.add_argument("--version", action="version", version=f"p2s {_version()}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
