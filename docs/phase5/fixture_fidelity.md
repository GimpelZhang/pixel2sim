# Phase 5 P3/E4 · fixture 保真度：静态审计与尺寸收口

## 1. GT fixture 实例与匹配口径（CP2 已确认，2026-12-15）

- `scenes_p3/_gt/<scene>/scene_truth.json` 只有 body 位置/关节；用相同 RoboCasa 配方（layout/style/seed）重建环境并由
  `tools/phase5/extract_scene_gt_boxes.py` 导出 `fixture_boxes.json`（含 group 并集与按 `_group` 前物理前缀拆分的 `instances`；
  物理实例例：`stack_1_main` 与 `stack_1_left` 拆开）。
- 修复了既有 `geom_aabb` 读取缺陷：MuJoCo `geom_aabb` 为 **(center, half-size)**，不是 min/max；并排除 RoboCasa 放在 z=10 的 1 cm
  marker geom。`geom_aabb` 语义与 marker 排除均有单测（`tests/unit/scene/test_gt_fixture_boxes.py`）。
- CP2 口径：预测 fixture（非自由件世界 AABB）与全部 GT 实例算 bbox IoU，>=0.3 贪心一对一匹配；匹配对 3 边相对误差最大值，
  中位数按匹配对统计；未匹配单独记录；**匹配对 <5 时中位数只作附注、不做前后对比判定**。另加「最近 GT 实例中心 + 类别 token」
  诊断列（不参与 E4 判定）。

## 2. 基线（Phase 4 `hybrid_final` 对 `_gt`，CP2 口径）

- 覆盖率：**1/47 预测 fixture 匹配到 GT 实例**（GT 实例 62 个）。
- 匹配对中位数（附注，仅 1 对）：**0.2024**；均值 0.2024。
- 诊断列（47 对最近中心+类别匹配，不参与判定）：中位数 **0.6892**。

| scene | 预测 fixture | GT 实例 | 匹配对 | 匹配对中位数（附注） | 诊断列中位数 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| robocasa_layout02_style01 | 10 | 8 | 0 | — | 0.2024 |
| robocasa_layout04_style03 | 8 | 11 | 0 | — | 0.8637 |
| robocasa_layout05_style05 | 10 | 14 | 0 | — | 0.6384 |
| robocasa_layout07_style07 | 10 | 16 | 1 | 0.2024 | 0.7564 |
| robocasa_layout09_style09 | 9 | 13 | 0 | — | 0.6104 |

基线失败的根因是真实缺陷而非口径：hybrid_final 场景中大量 fixture 位置/尺寸塌缩（如 layout02 8 个 fixture 中 6 个同框
`[1.2,0.65,0.9]@[2.43,-2.79]`、`top` 2.2×0.67×0.87），与 GT 实例空间几乎不重合；Phase 3 delivered 同样 0/35 匹配。
**E4 软目标「fixture 尺寸误差中位数下降 ≥30%」记为未达（如实记录，不改门槛）**：按 CP2 最小样本规则，1 对匹配无统计意义，
不做「改后」对比判定；缺陷根因（fixture 位置/尺寸保真）作为 Phase 5 未解决项交后续。

场景级 AS-gIoU / 轴误差首次基线：由于场景级 GT 部件掩码缺失且 fixture 空间匹配覆盖率仅 1/47（1 对），无法建立有意义的
场景级 AS-gIoU/轴误差数值；以「fixture 匹配覆盖率 + 匹配对 IoU 均值（1 对 IoU=0.3211）+ 诊断列尺寸中位数」作为首次基线记录，
后续 fixture 位置保真改善后按同一匹配口径复测。

## 3. 静态审计（论文 A.2.3，`src/p2s/scene_loop/static_audit.py`）

- **轮廓审计**：每个有观测掩码的对象，比较渲染模型掩码与观测掩码沿「最近墙平行宽度轴」的像素宽度，相对差 >12% 生成
  `silhouette_audit` issue。
- **边缘读数**：每视角对掩码左右边缘反投影深度点拟合 3D 直线，≥半数行在 2 cm 内则贡献一条射线；视角方向夹角 ≥12° 的射线
  最小二乘求交，≥3 条且在 3 cm 内为 checked（2 条保留但标 unchecked）；与模型深度面偏移 >3 cm 生成 `edge_reading` issue。
- 已接入 Phase 4 `audit()` 结果与 `IssueLedger`（`silhouette_audit` / `edge_reading` issue kind，monitor 每轮自动打开）。
- 单测：`tests/unit/scene_loop/test_static_audit.py`（宽度偏差检出/正常不误报、合成平面 3 视角正常不报/5 cm 偏移检出、两射线 unchecked、线拟合）。

在 Phase 3 delivered 5 场景（35/50 对象有 SAM 掩码）运行结果：

| scene | silhouette issues（对象） | edge issues（对象） |
| :--- | :--- | :--- |
| robocasa_layout02_style01 | 2 (sink_basin, sink_faucet) | 3 (lower_drawers, sink_base_cabinet, sink_faucet) |
| robocasa_layout04_style03 | 0 (—) | 1 (countertop) |
| robocasa_layout05_style05 | 1 (right_base_cabinet) | 1 (right_base_cabinet) |
| robocasa_layout07_style07 | 3 (countertop, sink_basin, sink_faucet) | 2 (countertop) |
| robocasa_layout09_style09 | 0 (—) | 0 (—) |

## 4. 故障注入复测（Phase 4 15 例，硬判据）

在 Phase 5 代码上重跑 `tools/phase4/fault_injection_eval.py`（输出 `/mnt/E/pixel2sim/runs_p5/fault_injection/fault_injection.json`）：
- **检测 15/15**、**归因正确 15/15**（判据 15/15 与 ≥12/15）；小件删除附加例 3/3 检出。
- 静态审计两类 issue 已接入 audit/IssueLedger，故障注入仍 15/15 全过，证明既有修复闭环未退化。
