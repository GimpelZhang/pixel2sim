#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
O=/mnt/E/pixel2sim/benchmark_p2/opt_articulated_stand_magnifier-f4a66aac87--00002
for cfg in configs/optimizer.frozen.yaml configs/optimizer.conv.yaml; do
  tag=$(basename "$cfg" .yaml)
  tools/run.sh p2s fit "$O" --evidence "$O" --out "/tmp/magnifier_${tag}.json" \
      --cameras "$O/cameras.json" --max-seconds 300 --config "$cfg" | tail -3
  cp "/tmp/magnifier_${tag}.json" "runs/phase2/magnifier_${tag}.json" 2>/dev/null || true
done
