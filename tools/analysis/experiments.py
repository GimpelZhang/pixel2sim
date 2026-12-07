#!/usr/bin/env python3
"""CP2 experiments requested by the design review.

1. `collider-exp`: for reference assets that failed rest_overlap, regenerate
   colliders from the visual meshes (T6) instead of reusing the dataset hulls,
   re-export and re-validate; report pass counts and parent-child penetration.
2. `solimp-exp`: re-export assets that failed the steady-state check with the
   dataset's `mjc_friction_solimp` written to MJCF; compare outcomes.
"""

from __future__ import annotations

import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from p2s.data.neoworld_import import import_asset  # noqa: E402
from p2s.dsl import AssetSpec  # noqa: E402
from p2s.physics_export.export import export_asset  # noqa: E402
from p2s.physics_export.validate import validate_asset  # noqa: E402

REFERENCE = REPO / "runs" / "phase1_reference"
DATASET = Path("/mnt/E/pixel2sim/datasets/NeoWorld-10K/objects")


def _reports() -> dict[str, dict]:
    out = {}
    for path in sorted(REFERENCE.glob("*/report.json")):
        out[path.parent.name] = json.loads(path.read_text(encoding="utf-8"))
    return out


def _has(report: dict, category: str) -> bool:
    return any(f.get("category") == category for f in report.get("findings", []))


def _kin_check(run_dir: Path):
    spec = AssetSpec.from_json(run_dir / "spec.json")
    parent = {j.child: j.parent for j in spec.joints}
    direct = {frozenset((j.parent, j.child)) for j in spec.joints}

    def is_ancestor(child: str, ancestor: str) -> bool:
        current = child
        seen = set()
        while current in parent:
            current = parent[current]
            if current == ancestor:
                return True
            if current in seen:
                break
            seen.add(current)
        return False

    def kin(a, b) -> bool:
        return (frozenset((a, b)) in direct
                or is_ancestor(str(a), str(b)) or is_ancestor(str(b), str(a)))

    return kin


def _penetrations(run_dir: Path, report: dict) -> dict[str, float]:
    kin = _kin_check(run_dir)
    values = {"max_all": 0.0, "max_parent_child": 0.0}
    for finding in report.get("findings", []):
        if finding.get("category") != "rest_overlap":
            continue
        depth = float(finding.get("penetration_m") or 0.0)
        values["max_all"] = max(values["max_all"], depth)
        if kin(finding.get("link_a"), finding.get("link_b")):
            values["max_parent_child"] = max(values["max_parent_child"], depth)
    return values


def _prepare(source: Path, target: Path) -> None:
    """Re-import from the dataset so the current importer/exporter is used."""
    if target.exists():
        shutil.rmtree(target)
    import_asset(DATASET / source.name, target)


def collider_experiment(n: int = 25) -> dict:
    reports = _reports()
    selected = sorted(name for name, report in reports.items()
                      if _has(report, "rest_overlap"))[:n]
    root = REPO / "runs" / "collider_exp"
    root.mkdir(parents=True, exist_ok=True)
    def work(name: str) -> dict:
        source = REFERENCE / name
        target = root / name
        try:
            _prepare(source, target)
            export_asset(target, repair=True, regenerate_colliders=True, workers=8)
            report = validate_asset(target)
            values = _penetrations(target, report)
            export_findings = (target / "export_findings.json")
            fallbacks = 0
            if export_findings.exists():
                payload = json.loads(export_findings.read_text(encoding="utf-8"))
                fallbacks = sum(1 for f in payload.get("findings", [])
                                if f.get("category") == "collider_fallback")
            return {"object_id": name, "passed": report["passed"], **values,
                    "fallbacks": fallbacks,
                    "findings": sorted({f["category"] for f in report["findings"]})}
        except Exception as exc:
            return {"object_id": name, "passed": False,
                    "error": f"{type(exc).__name__}: {exc}"}

    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(work, name): name for name in selected}
        for future in as_completed(futures):
            row = future.result()
            rows.append(row)
            print(f"[collider-exp] {len(rows)}/{len(selected)} {row['object_id']} "
                  f"{'PASS' if row['passed'] else 'FAIL'}", flush=True)
    rows.sort(key=lambda r: r["object_id"])
    summary = {"experiment": "regenerate_colliders", "assets": len(rows),
               "passed": sum(1 for r in rows if r["passed"]), "rows": rows}
    (root / "result.json").write_text(json.dumps(summary, indent=2) + "\n",
                                      encoding="utf-8")
    return summary


def collider_light_experiment(n: int = 20) -> dict:
    """Same experiment on the smallest visual meshes (fast CP2 evidence)."""
    reports = _reports()
    candidates = [name for name, report in reports.items()
                  if _has(report, "rest_overlap")]

    def size(name: str) -> int:
        directory = REFERENCE / name / "meshes" / "visual"
        return sum(p.stat().st_size for p in directory.glob("*.obj")) if directory.is_dir() else 0

    selected = sorted(candidates, key=size)[:n]
    root = REPO / "runs" / "collider_exp_light"
    root.mkdir(parents=True, exist_ok=True)

    def work(name: str) -> dict:
        target = root / name
        try:
            _prepare(REFERENCE / name, target)
            export_asset(target, repair=True, regenerate_colliders=True, workers=8)
            report = validate_asset(target)
            export_findings = target / "export_findings.json"
            fallbacks = 0
            if export_findings.exists():
                payload = json.loads(export_findings.read_text(encoding="utf-8"))
                fallbacks = sum(1 for f in payload.get("findings", [])
                                if f.get("category") == "collider_fallback")
            return {"object_id": name, "passed": report["passed"],
                    **_penetrations(target, report), "fallbacks": fallbacks,
                    "findings": sorted({f["category"] for f in report["findings"]}),
                    "visual_bytes": size(name)}
        except Exception as exc:
            return {"object_id": name, "passed": False,
                    "error": f"{type(exc).__name__}: {exc}"}

    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(work, name): name for name in selected}
        for future in as_completed(futures):
            row = future.result(); rows.append(row)
            print(f"[collider-light] {len(rows)}/{len(selected)} {row['object_id']} "
                  f"{'PASS' if row['passed'] else 'FAIL'}", flush=True)
    rows.sort(key=lambda r: r["object_id"])
    summary = {"experiment": "regenerate_colliders_light", "assets": len(rows),
               "passed": sum(1 for r in rows if r["passed"]), "rows": rows}
    (root / "result.json").write_text(json.dumps(summary, indent=2) + "\n",
                                      encoding="utf-8")
    return summary


def solimp_experiment() -> dict:
    reports = _reports()
    selected = sorted(name for name, report in reports.items()
                      if _has(report, "steady_state_failed"))
    root = REPO / "runs" / "solimp_exp"
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for index, name in enumerate(selected, 1):
        source = REFERENCE / name
        target = root / name
        try:
            _prepare(source, target)
            export_asset(target, repair=True, regenerate_colliders=False, workers=8)
            report = validate_asset(target)
            rows.append({"object_id": name, "passed": report["passed"],
                         "findings": sorted({f["category"] for f in report["findings"]})})
        except Exception as exc:
            rows.append({"object_id": name, "passed": False,
                         "error": f"{type(exc).__name__}: {exc}"})
        print(f"[solimp-exp] {index}/{len(selected)} {name} "
              f"{'PASS' if rows[-1]['passed'] else 'FAIL'}", flush=True)
    summary = {"experiment": "solimp", "assets": len(rows),
               "passed": sum(1 for r in rows if r["passed"]), "rows": rows}
    (root / "result.json").write_text(json.dumps(summary, indent=2) + "\n",
                                      encoding="utf-8")
    return summary


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("collider-exp", "collider-light", "solimp-exp"):
        print(__doc__)
        return 2
    if argv[0] == "collider-exp":
        n = int(argv[1]) if len(argv) > 1 else 25
        print(json.dumps(collider_experiment(n), indent=2))
    elif argv[0] == "collider-light":
        n = int(argv[1]) if len(argv) > 1 else 20
        print(json.dumps(collider_light_experiment(n), indent=2))
    else:
        print(json.dumps(solimp_experiment(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
