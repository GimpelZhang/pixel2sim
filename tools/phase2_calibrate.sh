#!/usr/bin/env bash
# P8: fit every benchmark program to GT and write theta_star.json.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
tools/run.sh p2s benchmark calibrate \
    --config configs/optimizer.yaml \
    --max-seconds 300 \
    --doc docs/phase2/calibration.md
