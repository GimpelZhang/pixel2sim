#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
OBJECTS="ind_adjustable_wrench-223d2c9d47--00001 kit_baby_bottle_warmer-bb1dc30c54--00002 tpm_packing_tape_gun-530de30d9e--00004 garden_folding_pruning_saw-03ab72620e--00006 bath_adjustable_grooming_mirror-4fa48b8a51--00004 fur_pivot_mounted_sand_art-8aaa2272cb--00003 hh_drying_support_clip-862d90469e--00001 fur_pedestal_stool-33352e7f20--00005"
for margin in 1.0 1.3 1.5; do
  tag="m${margin//./}"
  out="/mnt/E/pixel2sim/b4_${tag}"
  tools/run.sh python tools/phase2_perceive_all.py --objects $OBJECTS \
      --box-margin "$margin" --combined --out "$out"
  python3 tools/phase2_b4_variants.py --evidence-root "$out" \
      --objects $OBJECTS --out "runs/phase2/b4_variants_${tag}.json"
done
