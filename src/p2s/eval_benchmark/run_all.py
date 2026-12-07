"""`p2s run-all`: build/import -> export -> validate for a whole directory (T9)."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from p2s.dsl.spec import AssetSpec
from p2s.physics_export.export import ExportError, export_asset
from p2s.physics_export.validate import validate_asset


@dataclass
class EntryResult:
    name: str
    kind: str
    passed: bool
    report_path: str | None = None
    missing: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "passed": self.passed,
                "report": self.report_path, "missing": self.missing,
                "error": self.error}


def _load_expect(path: Path) -> dict[str, Any]:
    expect_file = path / "expect.yaml"
    if not expect_file.exists():
        return {}
    return yaml.safe_load(expect_file.read_text(encoding="utf-8")) or {}


def _evaluate(name: str, kind: str, out_dir: Path, expect: dict[str, Any]) -> EntryResult:
    report_path = out_dir / "report.json"
    if not report_path.exists():
        return EntryResult(name, kind, False, str(report_path),
                           error="no report.json")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    categories = {f.get("category") for f in report.get("findings", [])}
    expected = list(expect.get("expect_fail") or [])
    missing = [c for c in expected if c not in categories]
    if expected:
        passed = (not report.get("passed")) and not missing
    else:
        passed = bool(report.get("passed"))
    return EntryResult(name, kind, passed, str(report_path), missing=missing)


def _run_program_entry(program_path: Path, out_dir: Path, *,
                       timeout: float, image: str) -> str:
    from p2s.blender_worker.client import build
    out_dir.mkdir(parents=True, exist_ok=True)
    build(program_path, out_dir, image=image, timeout=timeout)
    return "program"


def _run_import_entry(asset_dir: Path, out_dir: Path) -> str:
    from p2s.data.neoworld_import import import_asset
    out_dir.mkdir(parents=True, exist_ok=True)
    import_asset(asset_dir, out_dir)
    return "neoworld"


def run_all(entries: list[tuple[str, str, Path]], out_root: str | Path,
            *, repair_default: bool = True, workers: int | None = None,
            timeout: float = 120.0, image: str = "p2s-blender:4.2.9",
            data_root: str | Path | None = None,
            regenerate_colliders: bool = False) -> dict[str, Any]:
    """entries: (name, kind, source_path) where kind is 'program' or 'neoworld'."""
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    results: list[EntryResult] = []
    for name, kind, source in entries:
        out_dir = out_root / name
        if out_dir.exists():
            shutil.rmtree(out_dir)
        expect_dir = source.parent if kind == "program" else source
        expect = _load_expect(expect_dir)
        try:
            if kind == "program":
                _run_program_entry(source, out_dir, timeout=timeout, image=image)
            else:
                _run_import_entry(source, out_dir)
            export_asset(out_dir, repair=repair_default
                         and not expect.get("disable_repair", False),
                         workers=workers,
                         regenerate_colliders=regenerate_colliders)
            expect_file = expect_dir / "expect.yaml"
            validate_asset(out_dir, expect_path=expect_file if expect_file.exists() else None)
            results.append(_evaluate(name, kind, out_dir, expect))
        except Exception as exc:  # keep going: one bad entry must not stop the batch
            results.append(EntryResult(name, kind, False, error=f"{type(exc).__name__}: {exc}"))
        completed = len(results)
        passed = sum(1 for r in results if r.passed)
        print(f"[run-all] {completed} entries, {passed} passed (last: {name} "
              f"{'PASS' if results[-1].passed else 'FAIL'})", flush=True)

    summary = {
        "out": str(out_root),
        "entries": [r.to_dict() for r in results],
        "passed": sum(1 for r in results if r.passed),
        "total": len(results),
    }
    (out_root / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def entries_from_directory(directory: str | Path) -> list[tuple[str, str, Path]]:
    directory = Path(directory)
    entries = []
    for child in sorted(directory.iterdir()):
        if child.is_dir() and (child / "program.py").exists():
            entries.append((child.name, "program", child / "program.py"))
    return entries


def entries_from_samples(samples_path: str | Path,
                         data_root: str | Path | None = None) -> list[tuple[str, str, Path]]:
    from p2s.data.hf import dataset_dir, load_samples

    dataset = dataset_dir(data_root)
    entries = []
    for entry in load_samples(samples_path):
        oid = entry["object_id"]
        entries.append((oid, "neoworld", dataset / "objects" / oid))
    return entries
