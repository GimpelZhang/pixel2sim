# Phase 7 P1 · 标定代际重算三栏对照（F1，审查修订版）

> **三栏口径**：
> 1. **旧标定+旧程序重拟合**（`delivery_refit_old`，输入 `scenes_p3_broken_baseline`，旧程序结构 `runs_p3/p8_scenes_final` 在同一确定性重拟合流程下）；
> 2. **新标定+旧程序重拟合**（`delivery_refit`，输入 `scenes_p3`，同一旧程序结构+同一重拟合流程；**标定变量隔离列**）；
> 3. **新标定+新原始几何**（`delivery`，输入 `scenes_p3`，测量盒生成的原始盒/圆柱程序；**几何类不同，单列说明，不参与标定归因**）。
> **归因规则**：标定效应只从「旧程序两臂」（第 1 栏 vs 第 2 栏，程序结构、重拟合方法与证据生成流程相同，差异仅为输入标定）的差异得出；第 3 栏单列，不跨几何类归因。旧封存 Phase 3–5 交付数字保留在 `docs/phase3..6` 与 `runs_p3`（只读），未被改写。

口径：新输入 = `scenes_p3`（修复后标定输入）；统一 C5 谓词 = `ppen_percent < 3.0 and checked_pairs > 0 and abs(max_penetration_m) <= 0.05 and interaction.ok`；所有臂零 Agent 模型调用。

- 新输入校准自检：`/mnt/E/pixel2sim/runs_p7/p1/recalib/render_calibration.json` ok=True
- 旧输入（损坏基线，仅旧标定臂使用）：`/mnt/E/pixel2sim/scenes_p3_broken_baseline`（已知缺陷输入，不做校准自检）

## 1. C5（统一谓词；含免豁免与全对穿透披露）

| scene | arm | P-Pen% | checked | 最大穿透 m | P-Pen%（no_exempt） | max_penetration_all m | 交互（joints/free pushed） | C5 | 证据 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | :---: | :--- |
| robocasa_layout02_style01 | 旧标定+旧程序重拟合 | 2.1538 | 49 | -0.1141 | 32.6154 | -0.5590 | True (16/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/c5.json` |
| robocasa_layout02_style01 | 新标定+旧程序重拟合 | 2.7692 | 49 | -0.1154 | 32.9231 | -0.5590 | True (16/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/c5.json` |
| robocasa_layout02_style01 | 新标定+新原始几何 | 0.0000 | 17 | 0.0000 | 2.2222 | -0.1831 | True (0/2) | 是 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/c5.json` |
| robocasa_layout04_style03 | 旧标定+旧程序重拟合 | 5.6667 | 47 | -0.0880 | 37.0000 | -0.8250 | True (14/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/c5.json` |
| robocasa_layout04_style03 | 新标定+旧程序重拟合 | 5.0000 | 47 | -0.0880 | 41.6667 | -0.7510 | True (14/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/c5.json` |
| robocasa_layout04_style03 | 新标定+新原始几何 | 0.0000 | 17 | 0.0000 | 2.2222 | -0.1775 | True (0/2) | 是 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/c5.json` |
| robocasa_layout05_style05 | 旧标定+旧程序重拟合 | 3.7538 | 71 | -0.1900 | 30.9309 | -0.4210 | True (26/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/c5.json` |
| robocasa_layout05_style05 | 新标定+旧程序重拟合 | 3.7538 | 71 | -0.1900 | 30.9309 | -0.4210 | True (26/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/c5.json` |
| robocasa_layout05_style05 | 新标定+新原始几何 | 0.0000 | 17 | 0.0000 | 13.3333 | -0.5000 | True (0/2) | 是 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/c5.json` |
| robocasa_layout07_style07 | 旧标定+旧程序重拟合 | 2.4024 | 71 | -0.0800 | 24.9249 | -0.3010 | True (25/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/c5.json` |
| robocasa_layout07_style07 | 新标定+旧程序重拟合 | 1.8018 | 71 | -0.0470 | 22.5225 | -0.3010 | True (25/2) | 是 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/c5.json` |
| robocasa_layout07_style07 | 新标定+新原始几何 | 0.0000 | 17 | 0.0000 | 6.6667 | -0.4475 | True (0/2) | 是 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/c5.json` |
| robocasa_layout09_style09 | 旧标定+旧程序重拟合 | 1.8519 | 53 | -0.1881 | 33.0688 | -0.5500 | True (18/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/c5.json` |
| robocasa_layout09_style09 | 新标定+旧程序重拟合 | 1.8519 | 53 | -0.2470 | 33.0688 | -0.5500 | True (18/2) | 否 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/c5.json` |
| robocasa_layout09_style09 | 新标定+新原始几何 | 0.0000 | 17 | 0.0000 | 0.0000 | 0.0000 | True (0/2) | 是 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/c5.json` |

**C5 表口径说明**：
- 豁免结构：`_fixture_exemptions` 将非自由物体之间的 fixture–fixture 对全部标记为 `cross_object_fixture_contact_exempt`（每场景 28 对；理由：盒/原语或简化柜体无法表达 designed assembly 的台面-柜体/嵌入装配配合；Phase 3 既有约定）。因此 checked 对（约 17 对）只含自由物体对与自由物体–fixture 对；`ppen_percent`/`max_penetration_m` 按 checked 对计算，表内同时给出 `ppen_percent_no_exempt` 与 `max_penetration_all_m` 以披露豁免 fixture 对间的穿透/重叠。
- 交互口径：`interaction` 证据为各臂 `recalib/<arm>/c5.json` 的 `interaction` 字段（含 `joints_checked`、`free_bodies_pushed`、`ok`）；`scene_report.json` 不含 interaction 字段，不作交互证据指针。`joints_checked = 0` 表示这些场景无门/抽屉关节，「交互通过」仅指自由体推移 2/2 通过，非门/抽屉开合测试。

## 2. D6（场景级 DINOv3 / SigLIP-2）

| scene | arm | 新 DINOv3 | 新 SigLIP-2 | 证据 |
| :--- | :--- | ---: | ---: | :--- |
| robocasa_layout02_style01 | 旧标定+旧程序重拟合 | 0.4348 | 0.7317 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/d6.json` |
| robocasa_layout02_style01 | 新标定+旧程序重拟合 | 0.4315 | 0.6650 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/d6.json` |
| robocasa_layout02_style01 | 新标定+新原始几何 | 0.5834 | 0.7782 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/d6.json` |
| robocasa_layout04_style03 | 旧标定+旧程序重拟合 | 0.4446 | 0.7213 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/d6.json` |
| robocasa_layout04_style03 | 新标定+旧程序重拟合 | 0.4067 | 0.6405 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/d6.json` |
| robocasa_layout04_style03 | 新标定+新原始几何 | 0.5314 | 0.7140 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/d6.json` |
| robocasa_layout05_style05 | 旧标定+旧程序重拟合 | 0.3792 | 0.6932 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/d6.json` |
| robocasa_layout05_style05 | 新标定+旧程序重拟合 | 0.5213 | 0.7377 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/d6.json` |
| robocasa_layout05_style05 | 新标定+新原始几何 | 0.5689 | 0.7518 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/d6.json` |
| robocasa_layout07_style07 | 旧标定+旧程序重拟合 | 0.4829 | 0.7255 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/d6.json` |
| robocasa_layout07_style07 | 新标定+旧程序重拟合 | 0.3836 | 0.6288 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/d6.json` |
| robocasa_layout07_style07 | 新标定+新原始几何 | 0.5581 | 0.7515 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/d6.json` |
| robocasa_layout09_style09 | 旧标定+旧程序重拟合 | 0.5632 | 0.7470 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/d6.json` |
| robocasa_layout09_style09 | 新标定+旧程序重拟合 | 0.4534 | 0.7048 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/d6.json` |
| robocasa_layout09_style09 | 新标定+新原始几何 | 0.4935 | 0.7288 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/d6.json` |

⚠ D6 绝对数值同样受几何类影响：旧程序两臂（第 1/2 栏）之间可比并用于标定归因；第 3 栏为原始几何臂，仅单列参考。旧封存 Phase 4 DINOv3 场景列保留在 `runs_p4/metrics/metrics.json`（只读）。

## 3. appearance（亮度/色差/DINOv3）

| scene | arm | 亮度前 | 亮度后 | 色差前 | 色差后 | DINOv3 前→后 | 采纳材质 | 证据 |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: | :--- |
| robocasa_layout02_style01 | 旧标定+旧程序重拟合 | 0.6733 | 0.6733 | 0.4183 | 0.4183 | 0.4348→0.4348 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/appearance.json` |
| robocasa_layout02_style01 | 新标定+旧程序重拟合 | 0.4992 | 0.3512 | 0.1814 | 0.1341 | 0.4315→0.4376 | 1 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/appearance.json` |
| robocasa_layout02_style01 | 新标定+新原始几何 | 0.2779 | 0.2779 | 0.2840 | 0.2840 | 0.5834→0.5998 | 3 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/appearance.json` |
| robocasa_layout04_style03 | 旧标定+旧程序重拟合 | 0.7950 | 0.7950 | 0.9069 | 0.9069 | 0.4446→0.4446 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/appearance.json` |
| robocasa_layout04_style03 | 新标定+旧程序重拟合 | 0.2112 | 0.2112 | 0.0810 | 0.0810 | 0.4067→0.4067 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/appearance.json` |
| robocasa_layout04_style03 | 新标定+新原始几何 | 0.3694 | 0.3694 | 0.2270 | 0.2270 | 0.5314→0.5314 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/appearance.json` |
| robocasa_layout05_style05 | 旧标定+旧程序重拟合 | 2.2103 | 2.2103 | 0.1427 | 0.1427 | 0.3792→0.3792 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/appearance.json` |
| robocasa_layout05_style05 | 新标定+旧程序重拟合 | 0.6214 | 0.6214 | 0.5449 | 0.5449 | 0.5213→0.5213 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/appearance.json` |
| robocasa_layout05_style05 | 新标定+新原始几何 | 0.6504 | 0.6504 | 0.4059 | 0.4059 | 0.5689→0.5652 | 2 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/appearance.json` |
| robocasa_layout07_style07 | 旧标定+旧程序重拟合 | 0.7003 | 0.7003 | 0.7276 | 0.7276 | 0.4829→0.4829 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/appearance.json` |
| robocasa_layout07_style07 | 新标定+旧程序重拟合 | 0.5305 | 0.5305 | 0.1723 | 0.1723 | 0.3836→0.3836 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/appearance.json` |
| robocasa_layout07_style07 | 新标定+新原始几何 | 0.5137 | 0.5137 | 0.5787 | 0.5787 | 0.5581→0.5595 | 2 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/appearance.json` |
| robocasa_layout09_style09 | 旧标定+旧程序重拟合 | 0.7182 | 0.7182 | 1.0261 | 1.0261 | 0.5632→0.5632 | 0 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/appearance.json` |
| robocasa_layout09_style09 | 新标定+旧程序重拟合 | 1.0457 | 0.6083 | 0.2395 | 0.1187 | 0.4534→0.4551 | 1 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/appearance.json` |
| robocasa_layout09_style09 | 新标定+新原始几何 | 0.9196 | 0.8166 | 0.2070 | 0.1928 | 0.4935→0.4880 | 2 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/appearance.json` |

## 4. frame check（轮廓宽度 12% / 边缘行 2 cm / 射线交会 3 cm / 面偏移 3 cm）

| scene | arm | silhouette issues | edge issues | 证据 |
| :--- | :--- | ---: | ---: | :--- |
| robocasa_layout02_style01 | 旧标定+旧程序重拟合 | 5 | 7 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/frame_check.json` |
| robocasa_layout02_style01 | 新标定+旧程序重拟合 | 7 | 8 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/frame_check.json` |
| robocasa_layout02_style01 | 新标定+新原始几何 | 10 | 8 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/frame_check.json` |
| robocasa_layout04_style03 | 旧标定+旧程序重拟合 | 6 | 20 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/frame_check.json` |
| robocasa_layout04_style03 | 新标定+旧程序重拟合 | 9 | 6 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/frame_check.json` |
| robocasa_layout04_style03 | 新标定+新原始几何 | 9 | 6 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/frame_check.json` |
| robocasa_layout05_style05 | 旧标定+旧程序重拟合 | 5 | 14 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/frame_check.json` |
| robocasa_layout05_style05 | 新标定+旧程序重拟合 | 8 | 7 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/frame_check.json` |
| robocasa_layout05_style05 | 新标定+新原始几何 | 6 | 6 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/frame_check.json` |
| robocasa_layout07_style07 | 旧标定+旧程序重拟合 | 8 | 17 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/frame_check.json` |
| robocasa_layout07_style07 | 新标定+旧程序重拟合 | 7 | 8 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/frame_check.json` |
| robocasa_layout07_style07 | 新标定+新原始几何 | 9 | 8 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/frame_check.json` |
| robocasa_layout09_style09 | 旧标定+旧程序重拟合 | 9 | 15 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/old_input_refit/frame_check.json` |
| robocasa_layout09_style09 | 新标定+旧程序重拟合 | 7 | 10 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_refit/frame_check.json` |
| robocasa_layout09_style09 | 新标定+新原始几何 | 9 | 10 | `/mnt/E/pixel2sim/runs_p7/p1/recalib/new_input_primitive/frame_check.json` |

## 5. 标定归因与局限

- **标定变量隔离**：第 1 栏与第 2 栏使用同一旧程序结构（`runs_p3/p8_scenes_final`）、同一证据生成流程与同一确定性重拟合配置（`configs/optimizer.det.yaml`），仅输入标定不同；标定效应 = 两栏差值。第 3 栏为原始几何臂（单盒/圆柱原语），几何类不同，不参与标定归因（用户确认口径 (a)）。
- 各臂对无旧程序的物体使用测量盒原始几何补位（逐物体 `structure_source` 记录于交付 summary）；旧程序结构未被修改，仅重拟合参数默认值与位姿并重新构建。
- 旧程序重拟合的 fit 状态披露：42 个旧程序 + 8 个补位物体中，绝大多数旧程序 fit `admitted` 为 false 或 `kept_initial`（41 次 fit 中仅约 4 次 admitted、部分 fit 失败保持初始位姿），说明标定效应主要来自测量/位姿输入差异，拟合参数多数保持初值；逐物体 fit 记录见 `runs_p7/p1/delivery_refit_summary.json` 与 `runs_p7/p1/delivery_refit_old_summary.json`。
- 部分旧程序结构在重建时 physics validation=False（旧结构拓扑/自交等问题，object.xml 仍已导出并参与扫描）；逐场景 `built.validated` 记录见 `delivery_refit` 与 `delivery_refit_old` 的 `delivery_summary.json`。
- 新代际四类指标只认真实交付运行产物；box-proxy replay 的数字不进入本表。
- fixture 保真重试结果见 `docs/phase7/fixture_fidelity_p7.md`（硬门禁通过、软 60% 未达如实）。
