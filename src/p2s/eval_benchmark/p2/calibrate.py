"""P8 calibration: fit each benchmark program, write theta_star.json."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from p2s.optimizer.fit import fit_program


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def calibrate(root: str | Path, config: str | Path,
              max_seconds: float = 300.0, seed: int = 0,
              device: str = "cuda", threshold: float = 0.80,
              doc: str | Path | None = None) -> dict[str, Any]:
    root = Path(root)
    selection = root / "selection.jsonl"
    if selection.exists():
        ids = [json.loads(line)["object_id"] for line in
               selection.read_text(encoding="utf-8").splitlines() if line.strip()]
        dirs = [root / object_id for object_id in ids
                if (root / object_id / "program.py").exists()
                and (root / object_id / "gt" / "mask").is_dir()]
    else:
        dirs = sorted(p for p in root.iterdir()
                      if p.is_dir() and (p / "program.py").exists()
                      and (p / "gt" / "mask").is_dir())
    rows = []
    for directory in dirs:
        out = directory / "fit_calibration.json"
        result = fit_program(directory / "program.py", directory, out,
                             max_seconds=max_seconds, seed=seed,
                             config_path=config, device=device,
                             cameras_path=directory / "cameras.json")
        ok = result["framed_iou"] >= threshold
        if ok:
            theta = {"parameters": result["parameters"],
                     "pose": result["pose"],
                     "framed_iou": result["framed_iou"],
                     "mean_iou": result["mean_iou"],
                     "program_sha256": _sha256(directory / "program.py"),
                     "optimizer_sha256": _sha256(Path(config))}
            (directory / "theta_star.json").write_text(
                json.dumps(theta, indent=2) + "\n", encoding="utf-8")
        rows.append({"object": directory.name, "framed_iou": result["framed_iou"],
                     "mean_iou": result["mean_iou"],
                     "duration_s": result["duration_s"], "ok": ok})
        state = "ok" if ok else "FAIL"
        print(f"{directory.name}: framed={result['framed_iou']:.4f} "
              f"mean={result['mean_iou']:.4f} {state}", flush=True)

    all_ok = all(row["ok"] for row in rows) and len(rows) > 0
    frozen = Path(config).with_name("optimizer.frozen.yaml")
    if all_ok:
        shutil.copy2(config, frozen)
    doc = Path(doc) if doc else Path("docs/phase2/calibration.md")
    doc.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Phase 2 · P8 calibration", "",
             f"threshold: Framed IoU >= {threshold}", "",
             "| object | Framed IoU | mean IoU | seconds | ok |",
             "| :--- | ---: | ---: | ---: | :--- |"]
    for row in rows:
        lines.append(f"| {row['object']} | {row['framed_iou']:.4f} | "
                     f"{row['mean_iou']:.4f} | {row['duration_s']} | "
                     f"{'yes' if row['ok'] else 'no'} |")
    lines += ["", f"frozen config written: {frozen if all_ok else 'no'}", ""]
    doc.write_text("\n".join(lines), encoding="utf-8")
    summary = {"ok": sum(1 for row in rows if row["ok"]), "total": len(rows),
               "all_ok": all_ok,
               "frozen": str(frozen) if all_ok else None,
               "rows": rows}
    summary_path = Path("runs/phase2/calibration.json")
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2) + "\n",
                            encoding="utf-8")
    return {"rows": rows, "all_ok": all_ok, "frozen": str(frozen) if all_ok else None,
            "doc": str(doc), "summary": str(summary_path)}
