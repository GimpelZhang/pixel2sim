#!/usr/bin/env bash
# Phase 3 P8: run C4 (perceived), C8 (gt diagnostic) and C5 (5 scenes) in order.
#
#   P2S_RUN_NETWORK=host tools/run.sh bash tools/phase3_run_p8_all.sh
#
# Each stage writes its own run_id under /mnt/E/pixel2sim/runs_p3/.
set -uo pipefail
TS="$(date +%Y%m%d_%H%M%S)"
echo "[p8] start $TS"

echo "[p8] precomputing perceived evidence for the test set (SAM3 + MoGe)"
python tools/phase3_perceive_testset.py --skip-existing
echo "[p8] perceive exit=$?"

echo "[p8] C4 perceived object evaluation"
python tools/phase3_run_object_eval.py --mode perceived --run-id "p8_perceived_${TS}"
echo "[p8] C4 exit=$?"

echo "[p8] C8 gt diagnostic object evaluation"
python tools/phase3_run_object_eval.py --mode gt --run-id "p8_gt_${TS}"
echo "[p8] C8 exit=$?"

echo "[p8] C5 scene evaluation (5 scenes x 10 entities)"
python tools/phase3_run_scene_eval.py --run-id "p8_scenes_${TS}"
echo "[p8] C5 exit=$?"

echo "[p8] all stages finished"
