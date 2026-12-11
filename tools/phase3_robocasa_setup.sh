#!/usr/bin/env bash
# Phase 3 P3 spike: install RoboCasa365 + robosuite 1.5.1 in a separate venv.
#
# Kept out of the p2s container environment because RoboCasa pins mujoco==3.3.1
# and numpy==2.2.5, while the Phase 2 image uses mujoco 4.1 / numpy 2.5.
# The venv lives on /mnt/E and can be executed inside the p2s container (which
# supplies the EGL/GL system libraries and the GPU).
#
# Run with network:
#   P2S_RUN_NETWORK=host tools/run.sh bash tools/phase3_robocasa_setup.sh
set -euo pipefail

VENV="${P2S_ROBOCASA_VENV:-/mnt/E/venvs/robocasa}"
ROBOSUITE_SRC="${ROBOSUITE_SRC:-/mnt/E/pixel2sim/third_party/robosuite_master}"
ROBOCASA_SRC="${ROBOCASA_SRC:-/mnt/E/pixel2sim/third_party/robocasa}"

if [ ! -x "$VENV/bin/python" ]; then
    echo "[robocasa] creating venv $VENV"
    /opt/venv/bin/python -m venv "$VENV"
fi

echo "[robocasa] installing pinned runtime dependencies"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q \
    numpy==2.2.5 mujoco==3.3.1 scipy==1.15.3 numba==0.61.2 \
    pyyaml lxml opencv-python pillow imageio tqdm termcolor pygame gymnasium h5py

echo "[robocasa] installing robosuite 1.5.1 (editable, no deps)"
"$VENV/bin/pip" install -q --no-deps -e "$ROBOSUITE_SRC"

echo "[robocasa] installing robocasa (editable, no deps)"
"$VENV/bin/pip" install -q --no-deps -e "$ROBOCASA_SRC"

echo "[robocasa] import smoke"
"$VENV/bin/python" - <<'PY'
import mujoco, numpy, robosuite
print("robosuite", robosuite.__version__, "mujoco", mujoco.__version__,
      "numpy", numpy.__version__)
import robocasa
print("robocasa", getattr(robocasa, "__version__", "unknown"))
from robocasa.models.scenes.scene_registry import LayoutType, StyleType
print("layouts", LayoutType.LAYOUT002, "styles", StyleType.STYLE001)
PY

if [ "${P2S_DOWNLOAD_ROBOCASA_ASSETS:-1}" = "1" ]; then
    echo "[robocasa] downloading kitchen assets (~10 GB; progress to stderr)"
    printf 'y\n' | "$VENV/bin/python" -m robocasa.scripts.download_kitchen_assets --type all
fi

echo "[robocasa] setup complete"
