#!/usr/bin/env bash
# Start one headless authoring sub-session on the required model.
#   tools/phase2_author/run_author.sh <name> <prompt-file>
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOG_DIR="${P2S_AUTHOR_LOGS:-/mnt/E/pixel2sim/benchmark_p2/_author_logs}"
mkdir -p "$LOG_DIR"
cd "$REPO_ROOT"
claude -p --model "${P2S_AUTHOR_MODEL:-deepseek-v4.1-flash}" --agent p2s-benchmark-author \
    --allowedTools "Bash,Read,Write,Edit,Glob,Grep" \
    -- "$(cat "$2")" > "$LOG_DIR/$1.log" 2>&1
echo "exit=$?" >> "$LOG_DIR/$1.log"
