"""Few-shot assembly for the Object Author (Phase 3 P2).

CP1 decision (p2s_design, 2026-12-11): DSL examples come only from
``tests/fixtures/positive/*/program.py`` and the 30 benchmark programs selected in
``benchmark_p2/selection.jsonl``.  Test-object programs (``testset_p3`` /
``runs_p3``) are forbidden, and the dataset's ``static.py`` is never used as code
(it depends on an unpublished SDK).

The assembler returns, for a query object, up to ``neighbors`` retrieved assets
with their render images and kinematic structure, plus the closest DSL example
program.  The Agent prompt layer turns this payload into message content.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from p2s.dsl.safety import inspect_source

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO_ROOT / "configs" / "retrieval.yaml"
DEFAULT_ALLOWED = (
    REPO_ROOT / "tests" / "fixtures" / "positive",
    Path("/mnt/E/pixel2sim/benchmark_p2"),
)
DEFAULT_FORBIDDEN = (
    Path("/mnt/E/pixel2sim/testset_p3"),
    Path("/mnt/E/pixel2sim/runs_p3"),
)


def _config(path: str | Path | None = None) -> dict[str, Any]:
    import yaml

    p = Path(path) if path else DEFAULT_CONFIG
    if p.exists():
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {}


def roots_from_config(config_path: str | Path | None = None) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    config = _config(config_path).get("fewshot") or {}

    def expand(value: str) -> Path:
        # ${REPO_ROOT} keeps the same config working on the host and in the
        # container (/workspace), where the host repo path does not exist.
        return Path(str(value).replace("${REPO_ROOT}", str(REPO_ROOT)))

    allowed = tuple(expand(p) for p in config.get("allowed_roots") or DEFAULT_ALLOWED)
    forbidden = tuple(expand(p) for p in config.get("forbidden_roots") or DEFAULT_FORBIDDEN)
    return allowed, forbidden


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def assert_allowed(path: str | Path,
                   allowed: Sequence[Path] = DEFAULT_ALLOWED,
                   forbidden: Sequence[Path] = DEFAULT_FORBIDDEN) -> Path:
    p = Path(path)
    if any(_within(p, root) for root in forbidden):
        raise ValueError(f"few-shot example is forbidden (test-set program): {p}")
    if not any(_within(p, root) for root in allowed):
        raise ValueError(f"few-shot example outside allowed roots: {p}")
    return p


def _example(path: Path) -> dict[str, Any]:
    source = path.read_text(encoding="utf-8")
    inspection = inspect_source(source)
    return {
        "path": str(path),
        "source": source,
        "structure": {
            "n_links": len(inspection["links"]),
            "n_joints": len(inspection["joints"]),
            "n_params": len(inspection["params"]),
            "links": inspection["links"],
            "joints": inspection["joints"],
        },
        "imports": inspection["imports"],
    }


def load_examples(config_path: str | Path | None = None) -> list[dict[str, Any]]:
    allowed, forbidden = roots_from_config(config_path)
    examples: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in allowed:
        if not root.exists():
            continue
        selection = root / "selection.jsonl"
        if selection.exists():
            # Only the 30 assets named in selection.jsonl are allowed; the
            # benchmark directory also holds 15 unused candidates.
            for line in selection.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                entry = json.loads(line)
                path = root / entry["object_id"] / "program.py"
                if not path.exists():
                    continue
                try:
                    assert_allowed(path, allowed, forbidden)
                except ValueError:
                    continue
                if str(path) not in seen:
                    seen.add(str(path))
                    examples.append(_example(path))
        else:
            for path in sorted(root.glob("*/program.py")):
                try:
                    assert_allowed(path, allowed, forbidden)
                except ValueError:
                    continue
                if str(path) not in seen:
                    seen.add(str(path))
                    examples.append(_example(path))
    return examples


def select_example(target: Mapping[str, Any],
                   examples: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    if not examples:
        return None
    target_links = int(target.get("n_links") or 0)
    target_joints = int(target.get("n_joints") or 0)

    def distance(example: Mapping[str, Any]) -> tuple[float, str]:
        structure = example.get("structure") or {}
        value = (abs(int(structure.get("n_links") or 0) - target_links)
                 + 2 * abs(int(structure.get("n_joints") or 0) - target_joints)
                 + 0.1 * abs(int(structure.get("n_params") or 0)))
        return value, str(example.get("path"))

    return dict(min(examples, key=distance))


def assemble(neighbors: Sequence[Mapping[str, Any]],
             examples: Sequence[Mapping[str, Any]] | None = None,
             config_path: str | Path | None = None,
             max_neighbors: int | None = None) -> dict[str, Any]:
    """Return the few-shot payload: neighbor renders/structure + one program."""
    config = _config(config_path).get("fewshot") or {}
    wanted = int(max_neighbors if max_neighbors is not None else
                 config.get("neighbors", 3))
    chosen = list(neighbors[:wanted])
    # Do not leak a test-set program through a neighbor record.
    for neighbor in chosen:
        for render in neighbor.get("renders") or []:
            assert_allowed(render, *roots_from_config(config_path))
    selected_examples = list(examples) if examples is not None else load_examples(config_path)
    target_structure = (chosen[0].get("structure") if chosen else {}) or {}
    example = select_example(target_structure, selected_examples)
    return {
        "neighbors": [{
            "object_id": neighbor.get("object_id"),
            "score": neighbor.get("score"),
            "category": neighbor.get("category"),
            "category_name": neighbor.get("category_name"),
            "structure": neighbor.get("structure"),
            "renders": [p for p in neighbor.get("renders") or [] if Path(p).exists()],
        } for neighbor in chosen],
        "program_example": example,
    }
