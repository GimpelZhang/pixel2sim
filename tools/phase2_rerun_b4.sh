#!/usr/bin/env bash
# B4 re-run: re-perceive the objects whose masks were below 0.90 with the
# corrected object box prompt, keeping the text-only masks for the report.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
tools/run.sh python tools/phase2_perceive_all.py --objects \
    hh_folding_laundry_hamper-ed38261b22--00005 \
    ind_adjustable_wrench-223d2c9d47--00001 \
    fur_folding_table-0366e4df06--00007 \
    ce_indoor_intercom_station-39fbef6daf--00004 \
    kit_baby_bottle_warmer-bb1dc30c54--00002 \
    tpm_packing_tape_gun-530de30d9e--00004 \
    garden_folding_pruning_saw-03ab72620e--00006 \
    bath_adjustable_grooming_mirror-4fa48b8a51--00004 \
    bath_floss_dispenser-1f809f8aab--00006 \
    aud_adjustable_loudspeaker-ddf8e3b3c2--00005 \
    fur_pivot_mounted_sand_art-8aaa2272cb--00003 \
    hh_drying_support_clip-862d90469e--00001 \
    fur_pedestal_stool-33352e7f20--00005
tools/run.sh python tools/phase2_perception_eval.py
