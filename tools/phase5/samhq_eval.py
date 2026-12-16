#!/usr/bin/env python3
"""Phase 5 P8/E9: SAM-HQ B4 mask evaluation (30 benchmark objects).

For every benchmark object we build the same object box prompt the original
SAM 3 perception pipeline uses (projected articulation bbox, normalized
cx/cy/w/h), run ``p2s.perception.samhq_worker`` per object (fresh subprocess),
write the masks into a shadow evidence root, then evaluate with the Phase 2
``phase2_perception_eval.py``口径 (IoU vs gt/mask, depth columns reused from
the existing SAM 3 evidence).  Output doc records compatibility, mask counts
and the comparison with B4 22/30.

    tools/run.sh python tools/phase5/samhq_eval.py \
        --checkpoint /mnt/E/pixel2sim/models/sam-hq/sam_hq_vit_tiny.pth \
        --out /mnt/E/pixel2sim/runs_p5/samhq \
        --doc docs/phase5/samhq.md
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))
BENCHMARK = DATA_ROOT / "benchmark_p2"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _pipeline_module():
    spec = importlib.util.spec_from_file_location(
        "p2s.perception.pipeline_mod", ROOT / "src/p2s/perception/pipeline.py")
    # Import through the package so relative imports work.
    from p2s.perception import pipeline
    return pipeline


def build_views(object_dir: Path) -> list[dict[str, Any]]:
    from p2s.eval_benchmark.p2.cameras import root_inverse
    from p2s.perception import pipeline as pipe

    cameras = json.loads((object_dir / "cameras.json").read_text(encoding="utf-8"))
    articulation = json.loads((object_dir / "articulation.json").read_text(encoding="utf-8"))
    width, height = int(cameras["resolution"][0]), int(cameras["resolution"][1])
    link_boxes = pipe._link_bboxes(object_dir, articulation)
    object_bbox = articulation.get("bbox_object")
    if object_bbox:
        import numpy as np

        m_inv = root_inverse(articulation)
        lo = np.asarray(object_bbox["min"], dtype=float)
        hi = np.asarray(object_bbox["max"], dtype=float)
        corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        corners = corners @ m_inv[:3, :3].T + m_inv[:3, 3]
        object_bbox = {"min": corners.min(axis=0).tolist(),
                       "max": corners.max(axis=0).tolist()}
    link_names = [link["name"] for link in articulation.get("links", [])]
    views = []
    for view in cameras["views"]:
        name = view["name"]
        part_boxes = {link: pipe._box_prompt(box, view, width, height, margin=1.0)
                      for link, box in link_boxes.items()}
        views.append({
            "name": name,
            "image": str((object_dir / "rgb" / f"{name}.png").resolve()),
            "box_prompt": pipe._box_prompt(object_bbox, view, width, height,
                                           margin=1.0) if object_bbox else None,
            "part_prompts": {link: f"the {link.replace('_', ' ')}"
                             for link in link_names},
            "part_boxes": part_boxes,
        })
    return views


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", default=str(
        DATA_ROOT / "models" / "sam-hq" / "sam_hq_vit_tiny.pth"))
    parser.add_argument("--out", default=str(DATA_ROOT / "runs_p5" / "samhq"))
    parser.add_argument("--doc", default=str(ROOT / "docs" / "phase5" / "samhq.md"))
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)
    from p2s.perception.workers import run_samhq

    out_root = Path(args.out)
    shadow = out_root / "benchmark"
    evidence_root = out_root / "evidence"
    shadow.mkdir(parents=True, exist_ok=True)
    if not (shadow / "selection.jsonl").exists():
        shutil.copy2(BENCHMARK / "selection.jsonl", shadow / "selection.jsonl")
    rows = [json.loads(line) for line in
            (BENCHMARK / "selection.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if args.limit:
        rows = rows[:args.limit]
    results = []
    for row in rows:
        object_id = row["object_id"]
        source = BENCHMARK / object_id
        target = shadow / object_id
        if target.exists() or target.is_symlink():
            target.unlink() if target.is_symlink() else shutil.rmtree(target)
        os.symlink(source.resolve(), target, target_is_directory=True)
        evidence = evidence_root / object_id
        if evidence.exists():
            shutil.rmtree(evidence)
        evidence.mkdir(parents=True)
        source_evidence = source / "evidence"
        for name in ("depth", "depth_raw", "mask_parts", "mask_text",
                     "meta.json"):
            src = source_evidence / name
            if src.exists():
                os.symlink(src.resolve(), evidence / name)
        views = build_views(source)
        request = {"checkpoint": args.checkpoint, "device": "cuda",
                   "out": str(out_root / "worker" / object_id), "views": views}
        sam_out = out_root / "worker" / object_id
        if sam_out.exists():
            shutil.rmtree(sam_out)
        try:
            run_samhq(request, timeout=1800.0)
            masks_dir = evidence / "mask"
            masks_dir.mkdir()
            for view in views:
                shutil.copy2(sam_out / view["name"] / "object.npy",
                             masks_dir / f"{view['name']}.npy")
            # Keep a SAM 3 evidence root copy? No: shadow evidence has the
            # SAM-HQ masks and the original depth for the B4口径 tool.
            results.append({"object_id": object_id, "ok": True})
            print(f"[samhq] {object_id}: done", flush=True)
        except Exception as exc:
            results.append({"object_id": object_id, "ok": False,
                            "error": f"{type(exc).__name__}: {exc}"})
            print(f"[samhq] {object_id}: FAILED {exc}", flush=True)
    # Reuse the Phase 2 perception evaluation口径 exactly on the shadow root.
    import subprocess

    cmd = [sys.executable, str(ROOT / "tools" / "phase2_perception_eval.py"),
           "--root", str(shadow), "--evidence-root", str(evidence_root),
           "--out", str(out_root / "b4_samhq.md")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    eval_path = shadow / "perception_eval.json"
    payload = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}
    _write_doc(Path(args.doc), payload, results, args.checkpoint,
               proc.returncode, (proc.stdout + proc.stderr)[-1000:])
    print(json.dumps({"mask_ok": payload.get("mask_ok"),
                      "depth_ok": payload.get("depth_ok"),
                      "objects": len(payload.get("objects") or []),
                      "worker_ok": sum(1 for r in results if r["ok"])},
                     indent=2))
    return 0


def _write_doc(path: Path, payload: dict[str, Any], results: list[dict[str, Any]],
               checkpoint: str, returncode: int, tail: str) -> None:
    objects = payload.get("objects") or []
    mask_ok = payload.get("mask_ok")
    lines = ["# Phase 5 P8 · SAM-HQ 掩码精修（E9，可选）", "",
             "## 兼容性",
             "- SAM-HQ 包 `segment-anything-hq==0.3`（纯 Python wheel）可安装并导入于",
             "  Python 3.12 / torch 2.10 容器环境（registry：`vit_tiny/vit_b/vit_l/vit_h`）。",
             f"- 权重：`{checkpoint}`；以独立子进程 `p2s.perception.samhq_worker` 推理。",
             "- 使用与 SAM 3 相同的物体框提示（articulation bbox 投影，归一化 cx/cy/w/h）；",
             "  深度列复用 Phase 2 MoGe 证据（30/30 维持），仅替换 B4 掩码。", "",
             f"## B4 掩码结果（沿用 `tools/phase2_perception_eval.py` 口径，返回码 {returncode}）", "",
             f"- SAM-HQ 掩码 IoU ≥0.90：**{mask_ok}/{len(objects)}**（Phase 2 SAM 3 基线 22/30；软目标 ≥27/30）",
             f"- 深度误差 ≤10%：{payload.get('depth_ok')}/{len(objects)}（未重跑，沿用原 MoGe 证据）", "",
             "| object | SAM-HQ mask IoU |", "| :--- | ---: |"]
    for item in objects:
        lines.append(f"| {item['object']} | {item['mask_iou']:.4f} |")
    failed = [r for r in results if not r.get("ok")]
    if failed:
        lines += ["", "## Worker 失败项", ""]
        lines += [f"- `{r['object_id']}`: {r['error']}" for r in failed]
    if mask_ok is not None:
        lines += ["", f"结论：SAM-HQ 达到 {mask_ok}/{len(objects)}；"
                  f"软目标 ≥27/30 {'达成' if mask_ok >= 27 else '未达（如实记录）'}。"]
    lines += ["", f"评估工具尾输出：`{tail.strip()[-400:]}`"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
