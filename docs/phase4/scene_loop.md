# Phase 4 P3 · 场景修复闭环

故障注入：**检测 15/15**（判据 15/15），**归因正确 15/15**（判据 ≥12/15）。
小件删除附加例（不计入 15）：检测到。

| scene | defect | expected | detected | attribution | ranked implicated |
| :--- | :--- | :--- | :---: | :---: | :--- |
| robocasa_layout02_style01 | translate | sink_basin | 是 | 是 | sink_basin |
| robocasa_layout02_style01 | delete | sink_faucet | 是 | 是 | sink_faucet |
| robocasa_layout02_style01 | swap | counter_cylinder, sink_base_cabinet | 是 | 是 | counter_cylinder, sink_base_cabinet |
| robocasa_layout04_style03 | translate | dishwasher | 是 | 是 | dishwasher |
| robocasa_layout04_style03 | delete | countertop | 是 | 是 | countertop |
| robocasa_layout04_style03 | swap | counter_box, countertop | 是 | 是 | dishwasher, counter_box, counter_cylinder, countertop |
| robocasa_layout05_style05 | translate | right_base_cabinet | 是 | 是 | right_base_cabinet |
| robocasa_layout05_style05 | delete | left_base_cabinet | 是 | 是 | left_base_cabinet |
| robocasa_layout05_style05 | swap | counter_box, left_base_cabinet | 是 | 是 | counter_box, lower_drawer, right_base_cabinet, counter_cylinder, sink_basin, left_base_cabinet |
| robocasa_layout07_style07 | translate | sink_faucet | 是 | 是 | sink_faucet |
| robocasa_layout07_style07 | delete | adjacent_lower_cabinet | 是 | 是 | adjacent_lower_cabinet |
| robocasa_layout07_style07 | swap | counter_cylinder, countertop | 是 | 是 | counter_cylinder, sink_faucet, left_sink_door, right_sink_door, sink_basin, countertop |
| robocasa_layout09_style09 | translate | navy_island_base | 是 | 是 | navy_island_base |
| robocasa_layout09_style09 | delete | navy_island_base | 是 | 是 | navy_island_base |
| robocasa_layout09_style09 | swap | counter_box, navy_island_base | 是 | 是 | counter_box, drawer_unit, counter_cylinder, cooktop, navy_island_base |

## 机制

- 帧检查/回归：渲染重建场景（MuJoCo 深度+分割），与接受版渲染逐物体比较，
  中位深度变化 ≥2 cm 视为回归；视图判据沿用论文的 2 cm 且 8%。
- 归因：按受影响视图数优先（其次为深度变化总和）对变动对象排序；
  不产生新恶化视图者判定有责任。
- 删除类：中位残差对小物体不敏感，由「测量清单 vs 建成清单」兜住。
- audit：部件掩码 IoU 排序，只报告不代改。
- 观测深度（MoGe）可用时，帧检查同时报告绝对残差；本表检测不依赖 GT 深度。
