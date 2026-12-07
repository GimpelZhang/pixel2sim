# Phase 2 → Phase 3 交接

## `p2s fit` 接口

```bash
p2s fit <run_dir> --evidence <dir> --out fit.json [--max-seconds 30] [--seed 0] [--config configs/optimizer.yaml]
```

输出字段：`parameters`、`pose`、`identifiable`、`framed_iou`、`mean_iou`、`iou_per_view`、`losses`、`duration_s`、`admitted`、`rejection_reasons`。

## 证据包

`gt/` 或 `evidence/`：`mask/<view>.npy|png`、`mask_parts/<link>/<view>.npy|png`、`depth/<view>.npy`（米，相机 z），`cameras.json` 为 OpenCV K/T。

## 不可识别常量

`identifiable=false` 的常量保持初值、不计入找回率分母；Phase 3 不要用它们作为可恢复的几何自由度。

## 实测耗时

