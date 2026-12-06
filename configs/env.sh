# Source this file for every Phase 1 shell: `. configs/env.sh`
# No secrets live here; credentials stay in user_access_methods.txt.

export P2S_DATA_ROOT=/mnt/E/pixel2sim
export HF_HOME=/mnt/E/E_cache/hf
export PIP_CACHE_DIR=/mnt/E/E_cache/pip
export HF_HUB_CACHE="$HF_HOME/hub"

# Repository root (this file's parent directory).
P2S_REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
export P2S_REPO_ROOT
