#!/usr/bin/env python3
"""Download Phase 2 model weights into /mnt/E/pixel2sim/models (P0 step 3).

The Hugging Face token is read from the credentials file at run time and is
never printed.  Layout:

    models/moge-3-vitl/   Ruicheng/moge-3-vitl
    models/sam3/          facebook/sam3.1

Re-running resumes partial downloads.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import threading
import time
from pathlib import Path

REPOS = [
    ("Ruicheng/moge-3-vitl", "moge-3-vitl"),
    # Image segmentation checkpoint used by build_sam3_image_model().
    ("facebook/sam3", "sam3"),
    # SAM 3.1 multiplex checkpoint required by the Phase 2 plan.
    ("facebook/sam3.1", "sam3.1"),
]


def read_hf_token(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^\s*huggingface token:\s*(\S+)\s*$", text,
                      re.IGNORECASE | re.MULTILINE)
    if not match:
        raise SystemExit(f"no Hugging Face token in {path}")
    return match.group(1).strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--creds", default=str(Path.home() / "robot" / "pixel2sim"
                                               / "user_access_methods.txt"))
    parser.add_argument("--models-root", default="/mnt/E/pixel2sim/models")
    parser.add_argument("--repos", nargs="*", default=None,
                        help="optional subset: repo_id=dest_name")
    parser.add_argument("--heartbeat-file", default=None,
                        help="touch this file every 15 s for the watchdog")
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

    from huggingface_hub import snapshot_download

    token = read_hf_token(Path(args.creds))
    repos = REPOS
    if args.repos:
        repos = [tuple(item.split("=", 1)) for item in args.repos]

    root = Path(args.models_root)
    for repo, name in repos:
        dest = root / name
        print(f"[models] {repo} -> {dest}", flush=True)
        snapshot_download(repo_id=repo, local_dir=str(dest), token=token,
                          max_workers=8)
        print(f"[models] done {repo}", flush=True)
    stop.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
