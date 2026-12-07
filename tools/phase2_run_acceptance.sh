#!/usr/bin/env bash
# P9: the three acceptance runs, reproducibility, perception evaluation,
# and the final report.  Requires configs/optimizer.frozen.yaml (P8).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
CONFIG=configs/optimizer.frozen.yaml
if [ ! -f "$CONFIG" ]; then
    echo "missing $CONFIG; run tools/phase2_calibrate.sh first" >&2
    exit 2
fi
tools/run.sh p2s benchmark run --set dev --evidence gt --seeds 0,1,2,3,4 \
    --out runs/phase2/dev_gt --config "$CONFIG"
tools/run.sh p2s benchmark run --set test --evidence gt --seeds 0,1,2,3,4 \
    --out runs/phase2/test_gt --config "$CONFIG"
tools/run.sh p2s benchmark run --set test --evidence perceived --seeds 0,1,2,3,4 \
    --out runs/phase2/test_perceived --config "$CONFIG"
tools/run.sh python tools/phase2_reproducibility.py --config "$CONFIG"
tools/run.sh python tools/phase2_perception_eval.py
python3 tools/phase2_acceptance_report.py
