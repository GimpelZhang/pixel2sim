# Phase 2 · P0 spikes（S1–S5）

执行环境：`p2s:phase2` 容器，`tools/run.sh` 启动；无显示、无网络。
每个 spike 的可重跑脚本在 `tools/spikes/`。

| Spike | 结论 | 脚本 | 证据 |
| :--- | :--- | :--- | :--- |
| S1 无显示光栅化 | **通过**：`RasterizeGLContext` 已弃用并在内部使用 CUDA 上下文；三角形覆盖 16020 px，`sum|grad|=77465`（非零）。 | `tools/spikes/s1_nvdiffrast.py` | |
| S2 版本组合 | **通过**：torch 2.10.0+cu128、CUDA 12.8、RTX 3090，matmul 正常。 | `tools/spikes/s2_versions.py` | |
| S3 MoGe-3 | **通过**：768² 图像 11.86 s，峰值显存 3115.8 MB；输出 `depth/intrinsics/mask/normal/points`。 | `tools/spikes/s3_moge.py` | |
| S4 SAM 3 | **通过**（需 numpy 2 下的 bf16 autocast）：加载 12.23 s，单张推理 0.70 s，得到 1 个掩码、36,619 px、score 0.512。 | `tools/spikes/s4_sam3.py` | |
| S5 Blender 渲染 | **通过**：`object.glb` 40,896 三角形，四视角 768² Cycles CPU 共 9.22 s（导入 0.48 s），彩色图/掩码/深度齐全。 | `tools/spikes/s5_blender.py` | |

## 运行命令

```bash
tools/run.sh python tools/spikes/s2_versions.py
tools/run.sh python tools/spikes/s1_nvdiffrast.py
tools/run.sh python tools/spikes/s3_moge.py \
  --checkpoint /mnt/E/pixel2sim/models/moge-3-vitl/model.pt \
  --image /mnt/E/pixel2sim/datasets/NeoWorld-10K/objects/<id>/renders/front.png \
  --out /tmp/s3_depth.npy
tools/run.sh python tools/spikes/s4_sam3.py \
  --checkpoint /mnt/E/pixel2sim/models/sam3/sam3.pt \
  --image /mnt/E/pixel2sim/datasets/NeoWorld-10K/objects/<id>/renders/front.png \
  --prompt "the object" --out /tmp/s4_mask.npy
tools/run.sh /opt/blender/blender --background --python \
  tools/spikes/s5_blender.py -- --glb <object.glb> --bbox ... --out /tmp/s5
```

## 已知依赖说明

- SAM 3 声明 `numpy<2`，MoGe-3 要求 `numpy>=2`。镜像中 MoGe 正常安装，SAM 3 以
  `--no-deps` 安装后补依赖；S4 用于确认 SAM 3 在 numpy 2 下可用。
- `facebook/sam3.1` 只含 `sam3.1_multiplex.pt`（视频 multiplex）；图像模型
  `build_sam3_image_model()` 使用 `facebook/sam3` 的 `sam3.pt`，因此两个仓库都下载。

## 镜像

`p2s:phase2` 实际大小 **20,520,138,118 bytes ≈ 19.1 GiB（20.5 GB）**。计划允许 15–25 GB 并在本文件记录实际大小与主要占用；主要占用为 CUDA 12.8.1 devel 基础镜像、PyTorch cu128（含 CUDA 运行库）、MoGe-3 依赖（gradio/matplotlib/opencv）、SAM 3、Phase 1 依赖与 Blender 4.2.9。

## 补充依赖（S4 实测）

SAM 3 的 `model_builder` 在数值 2 环境下还需要 `einops`、`pycocotools`、`psutil`；`setuptools>=81` 移除了 `pkg_resources`（SAM 3 仍在用），镜像固定 `setuptools==80.9.0`。SAM 3 的融合 MLP 内部把激活转成 bf16，图像与文本前向必须在 `torch.autocast(cuda, bfloat16)` 下运行，评分张量转 float32 后再写 numpy。
