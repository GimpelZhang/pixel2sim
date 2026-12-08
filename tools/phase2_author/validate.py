#!/usr/bin/env python3
"""Structural checks for refined Phase 2 benchmark programs.

For the programs named on the command line (default: every
`program_refined.py` under the benchmark root) check that the program can be
evaluated and that it keeps exactly the links and joints of the imported
reference spec:

    tools/run.sh python tools/phase2_author/validate.py [object_id ...]

The number of declared constants is reported but not enforced here; the
authoring guide asks for 4 to 20.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

JOINT_FIELDS = ("name", "type", "parent", "child", "axis", "origin_xyz", "origin_rpy",
                "limits", "q0", "mimic")


def _round(value, digits: int = 4):
    if isinstance(value, (list, tuple)):
        return tuple(_round(v, digits) for v in value)
    if isinstance(value, dict):
        return {k: _round(v, digits) for k, v in value.items()}
    if isinstance(value, float):
        return round(value, digits)
    return value


def _joint_key(joint: dict) -> tuple:
    return tuple(_round(joint.get(field)) for field in JOINT_FIELDS)


def check(object_id: str, repo: Path, root: Path) -> list[str]:
    from p2s.dsl.twin.scene import run_program

    problems: list[str] = []
    program = root / object_id / "program_refined.py"
    reference = json.loads(
        (repo / "runs" / "phase1_reference" / object_id / "spec.json").read_text(encoding="utf-8"))
    try:
        spec = run_program(program)
    except Exception as exc:  # noqa: BLE001 - report any failure
        return [f"cannot be evaluated: {exc!r}"]

    names = sorted(link.name for link in spec.links)
    ref_names = sorted(link["name"] for link in reference["links"])
    if names != ref_names:
        problems.append(f"links differ from the reference: {names} vs {ref_names}")
    joints = sorted(_joint_key(j.to_dict()) for j in spec.joints)
    ref_joints = sorted(_joint_key(j) for j in reference["joints"])
    if joints != ref_joints:
        got = {j[0]: j for j in joints}
        want = {j[0]: j for j in ref_joints}
        for name in sorted(set(got) | set(want)):
            if got.get(name) != want.get(name):
                problems.append(f"joint '{name}' differs from the reference: "
                                f"{got.get(name)} vs {want.get(name)}")
    solids = sum(len(link.solids) for link in spec.links)
    print(f"   constants: {len(spec.params)}   solids: {solids}")
    if not 4 <= len(spec.params) <= 20:
        problems.append(f"{len(spec.params)} declared constants; the guide asks for 4 to 20")
    return problems


def main() -> int:
    repo = Path(os.environ.get("P2S_REPO_ROOT", "/workspace"))
    root = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim")) / "benchmark_p2"
    ids = sys.argv[1:] or sorted(p.parent.name for p in root.glob("*/program_refined.py"))
    bad = 0
    for object_id in ids:
        print(f"== {object_id}")
        problems = check(object_id, repo, root)
        bad += bool(problems)
        print("   " + ("OK" if not problems else "\n   ".join(problems)))
    print(f"\n{len(ids) - bad}/{len(ids)} programs pass the structural checks")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
