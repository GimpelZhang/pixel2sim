# Phase 2 → Phase 3 交接

## `p2s fit` 接口

```bash
p2s fit <run_dir> --evidence <dir> --out fit.json [--max-seconds 30] [--seed 0] [--config configs/optimizer.yaml]
```

输出字段：`parameters`、`pose`、`identifiable`、`framed_iou`、`mean_iou`、`iou_per_view`、`losses`、`duration_s`、`admitted`、`rejection_reasons`。

## 证据包

`gt/` 或 `evidence/`：`mask/<view>.npy|png`、`mask_parts/<link>/<view>.npy|png`、`depth/<view>.npy`（米，相机 z），`cameras.json` 为 OpenCV K/T。

## 不可识别常量

`identifiable=false` 的常量（10% 扰动对平均 IoU 或深度损失的影响都 <0.01）保持的是扰动后的初值，不是正确值；它们不计入参数找回率的分母，但拟合结果在这些常量上可能与正确值相差很大（B5 实测 z_floor 98%、hole_half 76%、knob_r/h 28/34%、radius 27%）。它们同样无法从图像中确定，Phase 3 需要由 Agent 用其他方式给出（结构先验、人工指定或交互确认），不要当作可恢复的几何自由度。

## 实测耗时

- dev_gt: 中位数 23.5195 s，最大 28.016 s
- test_gt: 中位数 27.607 s，最大 47.288 s
