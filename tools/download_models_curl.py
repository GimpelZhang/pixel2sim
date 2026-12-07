#!/usr/bin/env python3
"""Download gated model files with curl (bypasses the httpx2 decoder bug).

The Hugging Face token is read from the credentials file, written to a
mode-600 curl config file, and never printed or passed on the command line.

    python tools/download_models_curl.py --repo facebook/sam3 --dest ... \
        --files config.json tokenizer.json ... --heartbeat-file ...
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


def read_token(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^\s*huggingface token:\s*(\S+)\s*$", text,
                      re.IGNORECASE | re.MULTILINE)
    if not match:
        raise SystemExit(f"no Hugging Face token in {path}")
    return match.group(1).strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--dest", required=True)
    parser.add_argument("--files", nargs="+", required=True)
    parser.add_argument("--creds", default=str(Path.home() / "robot" / "pixel2sim"
                                               / "user_access_methods.txt"))
    parser.add_argument("--heartbeat-file", default=None)
    args = parser.parse_args()

    stop = threading.Event()
    if args.heartbeat_file:
        hb = Path(args.heartbeat_file)

        def beat() -> None:
            while not stop.is_set():
                try:
                    hb.parent.mkdir(parents=True, exist_ok=True)
                    hb.touch()
                except OSError:
                    pass
                stop.wait(15)

        threading.Thread(target=beat, daemon=True).start()

    token = read_token(Path(args.creds))
    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", prefix="curlcfg_", delete=False) as fh:
        fh.write(f'header = "Authorization: Bearer {token}"\n')
        config_path = fh.name
    try:
        for name in args.files:
            out = dest / name
            out.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://huggingface.co/{args.repo}/resolve/main/{name}"
            print(f"[curl] {args.repo}/{name} -> {out}", flush=True)
            cmd = ["curl", "--config", config_path, "-L", "--fail", "--retry", "5",
                   "--retry-delay", "5", "-C", "-", "--output", str(out), url]
            proc = subprocess.run(cmd)
            if proc.returncode != 0:
                print(f"[curl] failed: {name} (exit {proc.returncode})", file=sys.stderr)
                return proc.returncode
            print(f"[curl] done: {name} ({out.stat().st_size} bytes)", flush=True)
    finally:
        stop.set()
        try:
            Path(config_path).unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
