# Phase 13 P4 · 感知天花板双臂诊断（F4，CP0③ 已批准）

> **Phase 18 P0 只读注记（2026-12-27，措辞更正，不改判）**：§1 工程臂描述中
> 「GT 框投影生成的 oracle 掩码」措辞更正为「GT 深度反投影 + GT 盒包含的
> 可见性掩码」：oracle 掩码由 `tools/phase13/ceiling_arm_eval.py::
> _oracle_masks_for_scene` 以 GT z-buffer 深度反投影点逐点落入 GT 盒（最小体积盒
> 优先）生成，不是框投影。本节及全文件其余数值（Obj 0.3778 / OCD 60.38 等）、
> F4 判词与 `method_gap_dominant` 结论**全部维持不变**，不做追溯改判。

- 运行根：`/mnt/E/pixel2sim/runs_p13/p4/`（`ceiling_arm_summary.json`、
  `oracle_perception/`（工程臂交付跑）、`oracle_input/`、`oracle_p1/`、
  `oracle_p2/`（oracle 感知下的同方法测量产物）、`cache/`（GT depth/masks））。
- 代码：`tools/phase13/ceiling_arm_eval.py`；单测
  `tests/unit/metrics/test_phase13_ceiling.py`（3 passed，预注册判据阈值）；
  预注册判据 `docs/phase13/f4_prereg.md`；零模型调用、确定性。
- 冻结仪器 `semantic_v2` + Umeyama；同集 57/58 + 全量 90/134 双列。

## 1. 实验设定（固定感知版本）

- **场景集**：合成 9（layout02…layout10，全部固定 16 视图）。
- **固定感知版本**：`VGGT-Omega-1B-512`（`vggt_omega_1b_512.pt` 4.58 GB，
  `models/vggt-omega/`）+ `MoGe-3-ViTL`（`models/moge-3-vitl/model.pt`），
  协议 = A.2.1/A.5 RGB-only（VGGT-Ω 估相机 + MoGe-3 预测深度 + 跨视角尺度对齐）；
  逐场景 `estimation_meta.json` 哈希记录于 `ceiling_arm_summary.json::
  perception_version`（version_sha256 `55c6a47b465b…`）。
- **复现臂（reproduction arm）**：Phase 12 F1 终值 run `runs_p12/p2`（VGGT-Ω+
  MoGe-3 冻结协议产出；论文可比数字）。
- **工程臂（engineering arm，仅分栏披露）：oracle 感知上界臂**（比计划「强感知」更硬的
  **上界实验**；真实强感知（非 GT）的性能将落在复现臂与 oracle 上界之间，本臂不表示可
  获得的实际增益）：**oracle 感知诊断**（天花板探针）：
  同一 SAM3 风格/同测量方法（P12 prior_calibration + scale consensus + OBB 拟合 +
  prior 置信加权约束），但感知输入替换为**GT 相机 + GT 渲染深度 + GT 深度反投影 +
  GT 盒包含的可见性掩码**（`oracle_input/`；P18 措辞更正见文首注记）；测得盒经冻结
  对齐逆变换回运行时帧，移位交付
  物体（`oracle_perception/`）。自由探针物体（`p3_free*`，GT scene.xml 不含）保持
  原感知输入不变，且仅在工程臂使用。工程臂使用 GT 感知输入，仅作诊断分栏，不进入
  复现臂、不作论文可比结论。

## 2. 双臂结果（冻结仪器；同集 57/58 + 全量 90/134）

| 指标 | 复现臂（VGGT-Ω+MoGe-3） | oracle 感知上界臂（GT 感知上界） | 差值（上界−复现） | 预注册阈值 |
| :--- | ---: | ---: | ---: | :--- |
| Obj@25%（全量） | 0.3333（30/90） | **0.3778**（34/90） | **+0.0444** | ≥+0.05 视为感知底座瓶颈 |
| Obj@25%（同集） | 0.5263（30/57） | **0.5614**（32/57） | +0.0351 | 披露 |
| Pair@10cm（全量） | 0.0576 | 0.0475 | −0.0101 | 披露 |
| OCD（全量，cm） | 80.25 | **60.38** | −19.87 | 披露 |
| OCD（同集，cm） | 82.10 | 57.19 | −24.91 | 披露 |
| 测量残差份额（plan 公式） | 0.8269 | **0.7845** | **−0.0424** | ≤−0.05 视为材料改善 |
| 邻接对偏移中位（m） | 1.290 | 1.001 | −0.289 | 披露 |

逐场景可在 `ceiling_arm_summary.json::{reproduction_arm,engineering_arm}.scenes`
查看。

## 3. 预注册归因判定（`docs/phase13/f4_prereg.md`）

1. **Obj 差值**：工程臂 − 复现臂 = **+0.0444 < 0.05**（阈值），且复现臂
   0.3333 < 论文锚点 0.419 → **判定：`method_gap_dominant`（方法差距为主）**。
   即：即便感知输入达到 oracle 上界（完美感知），Obj 仍仅 0.3778（<0.42），换感知
   底座不足以补齐到论文锚点（真实强感知收益必落在复现臂与 oracle 上界之间，不构成
   可获得的实际增益承诺）；方法侧（实体/几何/分配与 authored 网格）仍为主瓶颈。同时如实
   记录感知底座贡献可观：OCD −19.9 cm、份额 −0.042、同集 Obj +0.035。
2. **份额差值**：−0.0424 > −0.05 → **`no_material_share_improvement`**（未达
   「材料改善」阈值；如实记录临界差距 0.0076）。
3. 两臂分栏、固定感知版本、预注册判据均已应用；无跨臂混排；工程臂未替代复现臂。

## 4. F4 两态判定

| 判据 | 要求 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| 诊断实验完成并成文 | 硬 | 双臂完成 + 本文件 + `ceiling_arm_summary.json` | **过** |
| 固定感知版本号 | 硬 | VGGT-Omega-1B-512 + MoGe-3-ViTL，meta 哈希齐备 | **过** |
| 复现臂 VGGT-Ω+MoGe-3 冻结协议 | 硬 | runs_p12/p2（0.3333/0.5263/80.25/0.8269） | **过** |
| 工程臂分栏披露（oracle 感知上界臂） | 硬 | oracle 感知上界臂单列（0.3778/0.5614/60.38/0.7845）；真实强感知落在复现臂与上界之间 | **过** |
| 预注册归因判据应用 | 硬 | 判据文件与阈值一致；结论 `method_gap_dominant` | **过** |

**F4 整体（硬）判定：过**（诊断完成并成文；判据预注册应用；工程臂严格分栏）。

## 5. 一致性

- §6 文件：`tools/phase13/ceiling_arm_eval.py` 为评估入口；单测 3 passed；
  台账/报告披露工程臂为 oracle 诊断（非论文可比、不交付）。
- 计划偏差（如实）：工程臂使用 GT 相机/深度/框投影掩码作为强感知天花板探针
  （预注册允许「更强的深度/掩码/多视图融合或后处理」；oracle 为最强上界，且
  仅分栏披露）；自由探针物体保持原感知输入并在日志披露。
