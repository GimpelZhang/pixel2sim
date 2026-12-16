# Phase 5 P2/E3 · anchored 导出与稳态对照

口径：静态 fixture（非自由件）删除根 body 的 free joint（焊到 world），
自由件保留 free joint，门/抽屉的 hinge/slide 关节不变；交互测试统一为
「开合只测铰接件、5 N 推拉只测自由件、fixture 两类都不施力」。

| scene | 模式 | removed freejoint | frozen joints | 稳态 ok | NaN | warning ↑ | root drift m | joint drift fail | 交互 ok | joints (skipped) | 推拉 free | fixture 未施力 | P-Pen% | 最大穿透 m |
| :--- | :--- | ---: | ---: | :---: | :---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| robocasa_layout02_style01 | free | 0 | 0 | False | False | False | 42.609167875 | 13 | True | 16 (8) | 2 | 8 | 0.0 | 0.0 |
| robocasa_layout02_style01 | anchored | 8 | 8 | True | False | False | None | 0 | True | 16 (0) | 2 | 0 | 0.0 | 0.0 |
| robocasa_layout04_style03 | free | 0 | 0 | False | False | False | 40.071957445 | 5 | True | 11 (9) | 2 | 6 | 0.0 | 0.0 |
| robocasa_layout04_style03 | anchored | 6 | 9 | True | False | False | None | 0 | True | 11 (0) | 2 | 0 | 0.0 | 0.0 |
| robocasa_layout05_style05 | free | 0 | 0 | False | False | False | 15.688452238 | 1 | True | 7 (0) | 2 | 8 | 0.0 | 0.0 |
| robocasa_layout05_style05 | anchored | 8 | 0 | True | False | False | None | 0 | True | 7 (0) | 2 | 0 | 0.0 | 0.0 |
| robocasa_layout07_style07 | free | 0 | 0 | False | False | False | 14.791869116 | 0 | True | 10 (1) | 2 | 8 | 0.0 | 0.0 |
| robocasa_layout07_style07 | anchored | 8 | 1 | True | False | False | None | 0 | True | 10 (0) | 2 | 0 | 0.0 | 0.0 |
| robocasa_layout09_style09 | free | 0 | 0 | False | False | False | 39.619928733 | 0 | True | 14 (0) | 2 | 7 | 0.0 | 0.0 |
| robocasa_layout09_style09 | anchored | 7 | 0 | True | False | False | None | 0 | True | 14 (0) | 2 | 0 | 0.0 | 0.0 |

稳态判定：anchored 模式下无 NaN、无 MuJoCo warning、joint drift 不超限；
free 模式按 Phase 4 口径 drift/speed/joint_drift 为报告项（不阻塞），NaN/warning 阻塞。

## 附：fixture 先验与批量测量（P2 步骤 2–3）

- `configs/fixture_priors.yaml` 为 fixture 尺寸/位姿先验的唯一权威来源（类别尺寸区间、平面厚度上限、贴墙/贴地/贴台面位姿先验）；
  `configs/scene_gates.yaml` 改为 `size_caps_source` 引用它，冲突时以先验文件为准；`size_caps.load_size_caps` 优先读取它。
- `src/p2s/measurement/fixture_priors.py`：`category_prior / constrain_box`（超上限按类裁剪、低于下限/贴地异常标 untrusted、保留底面）；
  已接入 `backend.measure_region`（depth-region fallback）与 `batch_measure.measure_scene_fixtures`（一次读取场景深度处理全部 fixture）。
- 单测：`tests/unit/measurement/test_fixture_priors.py`（上限裁剪保留底面、过小标 untrusted、台面厚度裁剪、正常件不误报）。
