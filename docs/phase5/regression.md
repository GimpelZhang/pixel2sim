# Phase 5 P0 · 回归基线 v2（E1）

## 配置切换

- `tests/regression/run_all.py` 的拟合层默认配置从 `configs/optimizer.regression.yaml`（CEM-only）切换到完整
  优化器配置；P1 落地后默认配置为 `configs/optimizer.det.yaml`（完整优化器 + 前向差分参考梯度，含 Adam 100+300 步），
  `tests/regression/compare.py` 容差收紧到 **1e-4**（参数占搜索区间宽度、Framed IoU）。
- 回执 schema 沿用 Phase 4（含 `helper_used` 等字段）。

## 两代基线并列（`main` @ 8880c8e + 配置切换；两次运行）

运行：`/mnt/E/pixel2sim/regression_p5/baseline/full1` 与 `full2`（`configs/optimizer.yaml` + `configs/quality.yaml`，
`tests/regression/run_all.py run` 一条命令四层）。

| 层 | Phase 4 final/run1 | Phase 5 baseline full1 | Phase 5 baseline full2 | 并列结论 |
| :--- | :--- | :--- | :--- | :--- |
| unit | 408 passed / 30 skipped / 0 failed | 408 passed / 30 skipped / 0 failed | 408 passed / 30 skipped / 0 failed | 一致 |
| benchmark | 30 build/export/parity 30/30/30 | 30 build/export/parity 30/30/30 | 30 build/export/parity 30/30/30 | 一致 |
| scenes | 5 load 5, scan 5, interaction 5 | 5 load 5, scan 5, interaction 5 | 5 load 5, scan 5, interaction 5 | 一致 |
| objects | 20 build/export/validate 20/20/20, physics 10 | 20 build/export/validate 20/20/20, physics 10 | 20 build/export/validate 20/20/20, physics 10 | 非拟合状态一致；拟合层启用 Adam 后漂移 |

## 拟合层漂移（启用完整 Adam，P0 阶段容差沿用 1e-3）

`comparison.json` 结果：**ok=False**；benchmark/unit/scenes 层一致，objects 拟合层 8/20 超 1e-3：
- 参数/IoU 漂移超容差：carry_bolt_snap_connector、fur_adjustable_bed_base、garden_folding_snow_shovel、
  kit_adjustable_charcoal_grill、med_electric_breast_pump、oe_adhesive_transfer_applicator、
  retail_capsule_vending_machine、safety_compact_security_safe；其中 admission 翻转导致参数回退差异（如 med）。
- 这正是 B8 残余（nvdiffrast backward 原子累加 + 墙钟截断）在完整 Adam 下的表现；P0 记录为漂移基线，
  确定性达标在 P1 以 `optimizer.det.yaml` + 1e-4 容差重验（见 `docs/phase5/determinism.md` 与 P10 最终回归）。

## 最终回归（P1/P10）

（最终两次运行 `regression_p5/final/run1`、`run2` 以 det 配置执行，结果补记于此。）
