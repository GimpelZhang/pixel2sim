#!/usr/bin/env bash
# Run a command inside the Phase 2 container (`p2s:phase2`).
#
#   tools/run.sh pytest -q
#   tools/run.sh p2s --version
#
# The repository is mounted at /workspace and /mnt/E at /mnt/E.  The
# container has no network by default (plan section 4); pass
# P2S_RUN_NETWORK=host only when a build/download step genuinely needs it.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${P2S_IMAGE:-p2s:phase2}"
DATA_ROOT="${P2S_DATA_ROOT:-/mnt/E/pixel2sim}"
CACHE_ROOT="${P2S_CACHE_ROOT:-$DATA_ROOT/cache}"
HOME_DIR="$CACHE_ROOT/home"
TORCH_EXT="$CACHE_ROOT/torch_extensions"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    echo "tools/run.sh: image '$IMAGE' not found; build it with docker/Dockerfile" >&2
    exit 2
fi
if [ "$#" -eq 0 ]; then
    echo "usage: tools/run.sh <command> [args...]" >&2
    exit 2
fi

mkdir -p "$HOME_DIR" "$TORCH_EXT"

NETWORK_ARGS=(--network none)
if [ -n "${P2S_RUN_NETWORK:-}" ]; then
    NETWORK_ARGS=(--network "$P2S_RUN_NETWORK")
fi

# Name the container and clean it up on TERM/EXIT so a killed watchdog job does
# not leave an orphan container running in the daemon (the docker client dying
# does not stop the container).  The label lets watchdog.py clean up by job.
CONTAINER_NAME="p2s-run-$(id -u)-$$-$(date +%s)"
cleanup() { docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT INT TERM HUP

docker run --rm -i \
    --name "$CONTAINER_NAME" \
    --label "p2s.watchdog.job=${P2S_WATCHDOG_JOB:-none}" \
    --gpus all \
    "${NETWORK_ARGS[@]}" \
    --shm-size=8g \
    --user "$(id -u):$(id -g)" \
    -e HOME="$HOME_DIR" \
    -e HF_HOME=/mnt/E/E_cache/hf \
    -e HF_HUB_CACHE=/mnt/E/E_cache/hf/hub \
    -e TORCH_EXTENSIONS_DIR="$TORCH_EXT" \
    -e PYTHONPATH=/workspace/src:/mnt/E/pixel2sim/third_party/pydeps \
    -e P2S_REPO_ROOT=/workspace \
    -e P2S_DATA_ROOT=/mnt/E/pixel2sim \
    -e P2S_BLENDER_BIN=/opt/blender/blender \
    -e MUJOCO_GL="${MUJOCO_GL:-egl}" \
    -e ANTHROPIC_BASE_URL \
    -e ANTHROPIC_AUTH_TOKEN \
    -e ANTHROPIC_API_KEY \
    -e HF_TOKEN \
    -e HUGGING_FACE_HUB_TOKEN \
    -e HF_HUB_OFFLINE \
    -e http_proxy -e https_proxy -e HTTP_PROXY -e HTTPS_PROXY \
    -e no_proxy -e NO_PROXY \
    -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics \
    -v "$REPO_ROOT":/workspace \
    -v /mnt/E:/mnt/E \
    -w /workspace \
    "$IMAGE" "$@"
