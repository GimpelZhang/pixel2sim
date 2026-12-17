# Phase 6 P3 · HomebrewedDB（BOP 验证集）子集与适配清单

## 数据集

- 来源：BOP `homebreweddb`（HF `bop-benchmark/hb`）验证集 Primesense 归档
  `/mnt/E/pixel2sim/datasets/homebrewed/hb_val_primesense.zip`（CC0 1.0）。
- BOP 验证集含 13 个场景、每场景 340 帧、完整物体 6D 位姿；从 13 场景中筛出
  3–6 物体场景 10 个（000001–000011 除去 8 物体场景 000012/000013），选 5 个覆盖
  3/4/5/5/6 物体数：`000001`(3)、`000003`(4)、`000004`(5)、`000007`(5)、`000008`(6)。
- BOP 只给物体数字 ID，无文本类名；真值名称记为 `hb_obj_<id>`（仅评分/报告用）。
- 每场景 340 帧均匀取 12 帧（`np.linspace(0,339,12).round()`）：帧号
  `0,31,62,92,123,154,185,216,247,277,308,339`。
- 输入适配 `tools/phase6/homebrewed_prepare.py`：与 YCB-Video 同流程，以首帧相机
  为世界系，通过共同物体配准其余帧相机：
  `T_world_from_cam_f = T_world_from_obj @ inv(T_cam_f_from_obj)`；平移毫米→米，
  OpenCV 约定。输入包只含 `rgb/` + `cameras.json` + `scene_meta.json`；真值写入
  `/mnt/E/pixel2sim/datasets/homebrewed_adapted/<scene>_gt/truth.json`。
- 适配结果：5 场景各 12 视角，配准一致性残差均 < 3.1e-7 m；观测深度由 MoGe-3
  在输入包上补齐（与 YCB-Video / RoboCasa 口径一致，无传感器深度）。

| 场景 | 物体数 | 真值物体 | 配准最大残差 m |
| :--- | ---: | :--- | ---: |
| 000001 | 3 | hb_obj_20, hb_obj_28, hb_obj_33 | 2.99e-7 |
| 000003 | 4 | hb_obj_4, hb_obj_9, hb_obj_19, hb_obj_29 | 1.93e-7 |
| 000004 | 5 | hb_obj_1, hb_obj_16, hb_obj_17, hb_obj_25, hb_obj_26 | 3.05e-7 |
| 000007 | 5 | hb_obj_5, hb_obj_10, hb_obj_17, hb_obj_18, hb_obj_30 | 2.28e-7 |
| 000008 | 6 | hb_obj_11, hb_obj_15, hb_obj_22, hb_obj_24, hb_obj_31, hb_obj_32 | 2.64e-7 |

调用与运行参数按 CP2 确认（修复轮≤3/单轮≤1200s/场景≤10800s/物体≤1800s，
coordinator≤64、author≤24；每 5 场景批次典型 300–600、最坏 ≤1040 calls）；
结果与双口径判定见 `docs/phase6/real_photos_v2.md`。
