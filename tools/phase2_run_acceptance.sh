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
tools/run.sh python tools/phase2_check_orientation.py
tools/run.sh python tools/phase2_b5_report.py --summary runs/phase2/dev_gt/summary.json \
    --set dev --out docs/phase2/b5_report.md --label B5
tools/run.sh python tools/phase2_b5_report.py --summary runs/phase2/test_gt/summary.json \
    --set test --out docs/phase2/b6_report.md --label B6
python3 tools/phase2_acceptance_report.py
