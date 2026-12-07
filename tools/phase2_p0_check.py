#!/usr/bin/env python3
"""P0 completion checks, run inside the p2s:phase2 container.

    tools/run.sh python tools/phase2_p0_check.py [--skip-spikes]

Writes runs/phase2/p0_container.json.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path("/workspace")
DATA = Path(os.environ.get("P2S_DATA_ROOT", "/mnt/E/pixel2sim"))


def run(cmd: list[str], timeout: float = 3600.0) -> tuple[int, str]:
    print(f"[p0] $ {' '.join(cmd)}", flush=True)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    output = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, output


def last_json(text: str):
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None


def first_object() -> str | None:
    selection = DATA / "benchmark_p2/selection.jsonl"
    if not selection.exists():
        return None
    for line in selection.read_text(encoding="utf-8").splitlines():
        if line.strip():
            return json.loads(line)["object_id"]
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-spikes", action="store_true")
    parser.add_argument("--out", default="runs/phase2/p0_container.json")
    args = parser.parse_args()
    os.chdir(REPO)
    results: dict = {"image_built": True}

    rc, output = run(["pytest", "-q"])
    results["pytest"] = rc == 0
    results["pytest_output"] = output[-3000:]
    rc, output = run(["pytest", "-q", "tests/integration/test_gpu_env.py"])
    results["gpu_tests"] = rc == 0
    results["gpu_tests_output"] = output[-2000:]

    for name, fixtures in (("positive", "tests/fixtures/positive"),
                           ("negative", "tests/fixtures/negative")):
        out_dir = f"runs/p0_{name}"
        rc, output = run(["p2s", "run-all", fixtures, "--out", out_dir])
        summary = Path(out_dir) / "summary.json"
        try:
            payload = json.loads(summary.read_text(encoding="utf-8"))
            results[name] = payload
        except (OSError, ValueError):
            results[name] = {"passed": 0, "total": 0, "error": output[-1000:]}

    if not args.skip_spikes:
        for name in ("s1_nvdiffrast", "s2_versions"):
            rc, output = run(["python", f"tools/spikes/{name}.py"])
            results[name.split("_")[0]] = last_json(output)

        object_id = first_object()
        if object_id:
            directory = DATA / "benchmark_p2" / object_id
            source = DATA / "datasets/NeoWorld-10K/objects" / object_id
            image = directory / "rgb/front.png"
            if image.exists():
                rc, output = run([
                    "python", "tools/spikes/s3_moge.py",
                    "--checkpoint", str(DATA / "models/moge-3-vitl/model.pt"),
                    "--image", str(image), "--fov-x", "40",
                    "--out", "runs/phase2/s3_depth.npy"])
                results["s3"] = last_json(output)
                meta = json.loads((source / "meta.json").read_text(encoding="utf-8"))
                prompt = meta.get("category_name") or "the object"
                rc, output = run([
                    "python", "tools/spikes/s4_sam3.py",
                    "--checkpoint", str(DATA / "models/sam3/sam3.pt"),
                    "--image", str(image), "--prompt", prompt,
                    "--out", "runs/phase2/s4_mask.npy"])
                results["s4"] = last_json(output)
            articulation = json.loads(
                (source / "articulation.json").read_text(encoding="utf-8"))
            bbox = articulation.get("bbox_object")
            if bbox:
                values = [f"{float(v):.9f}" for v in (bbox["min"] + bbox["max"])]
                rc, output = run([
                    "/opt/blender/blender", "--background", "--python",
                    "tools/spikes/s5_blender.py", "--",
                    "--glb", str(source / "object.glb"), "--bbox", *values,
                    "--out", "runs/phase2/s5"])
                result_path = Path("runs/phase2/s5/s5_result.json")
                try:
                    results["s5"] = json.loads(result_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    results["s5"] = {"ok": False, "error": output[-1000:]}

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"[p0] wrote {out}")
    ok = (results.get("pytest") and results.get("gpu_tests")
          and results.get("positive", {}).get("passed") ==
          results.get("positive", {}).get("total") == 20
          and results.get("negative", {}).get("passed") ==
          results.get("negative", {}).get("total") == 7)
    if not args.skip_spikes:
        ok = ok and bool(results.get("s1", {}).get("ok"))
        ok = ok and bool(results.get("s2", {}).get("cuda_available"))
    print(f"[p0] overall ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
