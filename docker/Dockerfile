# pixel2sim Phase 2 unified image: PyTorch 2.10 + nvdiffrast + MoGe-3 + SAM 3 + Blender 4.2.9.
#
# Build (needs network; the run-time container does not):
#   docker build --network host \
#     --build-arg http_proxy="$http_proxy" --build-arg https_proxy="$https_proxy" \
#     -f docker/Dockerfile -t p2s:phase2 .
#
# Pinned dependency commits (checked 2026-12-07):
#   nvdiffrast  253ac4fcea7de5f396371124af597e6cc957bfae
#   MoGe        74fbce054ebed49800de42d0ad0e83495065719a  (MoGe-3, 3.0.0)
#   SAM 3       31cb7e624e4fe95301b1be1d4e809111593d2e45  (main, includes SAM 3.1)
#   Blender     4.2.9, official sha256 below.
#
# Dependency note: SAM 3 declares numpy<2 while MoGe-3 declares numpy>=2.
# The image installs MoGe normally (numpy 2) and SAM 3 with --no-deps, then
# installs SAM 3's non-numpy dependencies. Spike S4 verifies SAM 3 works on
# numpy 2; if it does not, tools/run.sh can point SAM 3 at a dedicated venv.
FROM nvidia/cuda:12.8.1-cudnn-devel-ubuntu24.04

ARG http_proxy
ARG https_proxy
ARG TORCH_VERSION=2.10.0
ARG TORCHVISION_VERSION=0.25.0
ARG NVDR_REF=253ac4fcea7de5f396371124af597e6cc957bfae
ARG MOGE_REF=74fbce054ebed49800de42d0ad0e83495065719a
ARG SAM3_REF=31cb7e624e4fe95301b1be1d4e809111593d2e45
ARG BLENDER_VERSION=4.2.9
ARG BLENDER_SHA256=dfbc127a7d28f9c2175b23bf9d6701b2855f31eedfb391f9a6e60adb24572846

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TORCH_CUDA_ARCH_LIST=8.6 \
    PYTHONPATH=/workspace/src \
    HF_HOME=/mnt/E/E_cache/hf \
    P2S_BLENDER_BIN=/opt/blender/blender \
    P2S_REPO_ROOT=/workspace \
    P2S_DATA_ROOT=/mnt/E/pixel2sim

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git xz-utils unzip \
        python3.12 python3.12-venv python3.12-dev python3-pip \
        build-essential ninja-build pkg-config \
        libegl1 libgl1 libglvnd0 libgles2 libglx0 libglu1-mesa \
        libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxext6 \
        libsm6 libice6 libxkbcommon0 libxrandr2 \
        libfontconfig1 libfreetype6 libdbus-1-3 libgomp1 libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

RUN python3.12 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -U pip setuptools wheel \
    && /opt/venv/bin/pip install --no-cache-dir "setuptools==80.9.0"
# setuptools >= 81 removed pkg_resources, which SAM 3's model_builder imports.
ENV PATH=/opt/venv/bin:$PATH

# --- PyTorch (cu128) -------------------------------------------------------
RUN pip install --no-cache-dir \
        torch==${TORCH_VERSION} torchvision==${TORCHVISION_VERSION} \
        --index-url https://download.pytorch.org/whl/cu128

# --- nvdiffrast (compiled against the installed torch) ---------------------
RUN pip install --no-cache-dir --no-build-isolation \
        "git+https://github.com/NVlabs/nvdiffrast.git@${NVDR_REF}"

# --- MoGe-3 (pulls FlexGEMM/triton and numpy>=2) ---------------------------
RUN pip install --no-cache-dir \
        "git+https://github.com/microsoft/MoGe.git@${MOGE_REF}"

# --- SAM 3 (installed without its numpy<2 pin; S4 validates) ---------------
RUN git clone https://github.com/facebookresearch/sam3.git /opt/sam3 \
    && git -C /opt/sam3 checkout ${SAM3_REF} \
    && pip install --no-cache-dir --no-build-isolation --no-deps -e /opt/sam3 \
    && pip install --no-cache-dir \
        "timm>=1.0.17" "ftfy==6.1.1" regex "iopath>=0.1.10" tqdm typing_extensions \
        einops pycocotools psutil

# --- Phase 1 dependencies on Python 3.12 -----------------------------------
COPY requirements/phase1.py312.txt /tmp/phase1.py312.txt
RUN pip install --no-cache-dir -r /tmp/phase1.py312.txt \
    && rm /tmp/phase1.py312.txt

# --- Blender 4.2.9 ---------------------------------------------------------
RUN curl -fsSL --retry 3 -o /tmp/blender.tar.xz \
        "https://download.blender.org/release/Blender4.2/blender-${BLENDER_VERSION}-linux-x64.tar.xz" \
    && echo "${BLENDER_SHA256}  /tmp/blender.tar.xz" | sha256sum -c - \
    && mkdir -p /opt/blender \
    && tar -xf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 \
    && rm /tmp/blender.tar.xz \
    && /opt/blender/blender --version | head -1

# `p2s` is provided as a thin wrapper so the mounted /workspace/src is used
# without rebuilding the image after every source edit.
RUN printf '#!/bin/sh\nexec python3 -m p2s.cli "$@"\n' > /usr/local/bin/p2s \
    && chmod +x /usr/local/bin/p2s

# Machine-readable snapshot of the resolved environment; extracted to
# requirements/phase2.lock.txt after the build.
RUN pip freeze > /opt/phase2-pip-freeze.txt

# --- Phase 3 dependencies (FastMCP tool surface) ---------------------------
COPY requirements/phase3.txt /tmp/phase3.txt
RUN pip install --no-cache-dir -r /tmp/phase3.txt \
    && rm /tmp/phase3.txt \
    && pip freeze > /opt/phase3-pip-freeze.txt

# --- RoboCasa365 scene spike: OpenCV (robosuite viewer) needs glib/gthread ----
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace
CMD ["/bin/bash"]
