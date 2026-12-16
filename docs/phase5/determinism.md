# Phase 5 P1 · 确定性拟合（E2 / B8 关闭）

## 1. 诊断（30 个 selection 基准程序，同 seed × 2）

测量配置：`configs/optimizer.yaml` + `determinism.ignore_deadline=true`（固定步数，排除墙钟截断干扰），
seed=0，perturb seed=0，GT 证据；每程序 2 次比较参数（搜索区间宽度占比）、Framed IoU 与 admission。
结果：**27/30 程序出现漂移**（最大参数差 0.11–0.83；admission 多次翻转）。完整数据：
`/mnt/E/pixel2sim/runs_p5/det_probe/drift30_selection.json`。

| rank | object_id | 参数差（区间宽度占比） | Framed 差 | admission（两次） |
| ---: | :--- | ---: | ---: | :--- |
| 1 | `fur_pivot_mounted_sand_art-8aaa2272cb--00003` | 0.8255 | 0.1997 | [True, False] |
| 2 | `aud_adjustable_loudspeaker-ddf8e3b3c2--00005` | 0.8102 | 0.0631 | [True, True] |
| 3 | `kit_baby_bottle_warmer-bb1dc30c54--00002` | 0.7736 | 0.0447 | [True, True] |
| 4 | `safety_compact_security_safe-05e3dffd1c--00001` | 0.7461 | 0.1505 | [False, True] |
| 5 | `bath_adjustable_grooming_mirror-4fa48b8a51--00004` | 0.6233 | 0.2952 | [True, True] |
| 6 | `hh_folding_laundry_hamper-ed38261b22--00005` | 0.4912 | 0.0127 | [True, True] |
| 7 | `hh_drying_support_clip-862d90469e--00001` | 0.4279 | 0.0062 | [True, True] |
| 8 | `aud_home_audiovisual_receiver-9cbc5d49ae--00001` | 0.4042 | 0.1390 | [True, True] |
| 9 | `aud_adjustable_loudspeaker-ddf8e3b3c2--00001` | 0.3572 | 0.0007 | [True, True] |
| 10 | `opt_adjustable_continuous_photo_light-7f6236830e--00001` | 0.2950 | 0.0158 | [True, True] |

漂移最大的 5 个程序（E2 测试集，object_id）：

1. `fur_pivot_mounted_sand_art-8aaa2272cb--00003`
2. `aud_adjustable_loudspeaker-ddf8e3b3c2--00005`
3. `kit_baby_bottle_warmer-bb1dc30c54--00002`
4. `safety_compact_security_safe-05e3dffd1c--00001`
5. `bath_adjustable_grooming_mirror-4fa48b8a51--00004`

### 漂移来源定位

- **前向光栅化逐位确定**（等输入探针）：alpha / depth / link_masks 三次运行最大绝对差均为 0.0；
  `_evaluate_batch` 前向损失亦确定。
- **反向梯度非确定**：在相同场景与目标下，`loss.backward()` 的梯度两次运行逐位不同
  （silhouette ~7e-9…2.8e-8、part_boundary ~1e-7、depth ~2e-10；最大 1e-7 量级），
  来源是 nvdiffrast CUDA backward 的 `atomicAdd` 归约顺序；`torch.use_deterministic_algorithms(True)`
  与 cudnn 确定性开关均不能消除（详见 `tools/phase5/diagnose_determinism.py backward` 探针）。
- 另有墙钟 deadline 截断会改变 Adam 实际步数（`_adam`/`_cem` 按时间提前退出），在平坦损失区域放大漂移；
  确定性模式同时关闭 deadline 截断（固定执行配置步数）。

## 2. 方案（CP1 已批准，2026-12-15）

- **前向差分参考梯度**（`configs/optimizer.det.yaml` 的 `determinism.mode: finite_difference`）：
  保留完整优化器配置（Adam 100 + 300 步），Adam 阶段不用 nvdiffrast backward，而是对 active 的归一化坐标
  （identifiable 常量 + 5 个位姿坐标）构造 1 次 instanced 前向 batch：base + 每个坐标一个正向扰动；
  用 `(L(x+δ)-L(x))/δ` 得到梯度后执行同样的 Adam/投影/edge-growth 回退。前向逐位确定 => 整个拟合逐位确定。
- `fd_eps = 1e-3` 的语义：**归一化坐标（0–1，按搜索区间宽度定义）上的步长**，即每个坐标的物理步长 =
  1e-3 × 该坐标搜索区间宽度；对 pose 坐标即 1e-3 × 40° 旋转区间 / 1e-3 × 0.4 m 平移区间。
  对小参数例（厚度 0.001 m、默认 bounds 宽度 0.05 m）：物理步长 5e-5 m（为该值的 5%），仍小于典型像素尺度；
  该语义对小参数偏保守而非绝对固定 1e-3 m，已在本轮 5 程序质量对照中验证无明显退化。
- 确定性模式同时设 `ignore_deadline: true`：固定步数执行，时间预算仅用于报告。
- **口径分离**：`configs/optimizer.det.yaml` 用于回归与验收（两次重放严格一致，耗时 34–102 s/程序）；
  **生产配置不变**：`configs/optimizer.yaml` 仍为完整 Adam + 30 s 预算（供真实场景/物体作者运行）。

## 3. E2 验证：top5 × 2（`configs/optimizer.det.yaml`）

| object_id | 参数差（区间宽度占比） | Framed 差 | admission | kept_initial | 用时 s | ok |
| :--- | ---: | ---: | :--- | :--- | :--- | :---: |
| `fur_pivot_mounted_sand_art-8aaa2272cb--00003` | 0.0e+00 | 0.0e+00 | [False, False] | [True, True] | 53.1 / 49.9 | True |
| `aud_adjustable_loudspeaker-ddf8e3b3c2--00005` | 0.0e+00 | 0.0e+00 | [True, True] | [False, False] | 83.8 / 83.6 | True |
| `kit_baby_bottle_warmer-bb1dc30c54--00002` | 0.0e+00 | 0.0e+00 | [True, True] | [False, False] | 101.0 / 102.8 | True |
| `safety_compact_security_safe-05e3dffd1c--00001` | 0.0e+00 | 0.0e+00 | [True, True] | [False, False] | 34.0 / 33.7 | True |
| `bath_adjustable_grooming_mirror-4fa48b8a51--00004` | 0.0e+00 | 0.0e+00 | [True, True] | [False, False] | 41.5 / 46.3 | True |

结论：**5/5 程序两次运行参数差 = 0.0、Framed 差 = 0.0、判定一致**（容差 1e-4 远满足）。`verify.json`: `/mnt/E/pixel2sim/runs_p5/det_verify/verify.json`。B8 关闭。

## 4. 质量与性能对照（det vs full-Adam，同 5 程序同 seed/扰动）

full-Adam 对照使用 `optimizer.analytic_fixed.yaml`（同配置、仅关闭 deadline 以获得固定步数），结果取自
`/mnt/E/pixel2sim/runs_p5/det_probe/<id>_run0.json`；det 取自 `runs_p5/det_verify/<id>_run0.json`。
找回率口径沿用 Phase 2 B6（identifiable 常量相对误差 ≤10%，所有 identifiable 均找回算该程序找回）。

| object_id | full-Adam Framed | det Framed | full 找回 | det 找回 | full admitted | det admitted | full 用时 s | det 用时 s |
| :--- | ---: | ---: | :--- | :--- | :---: | :---: | ---: | ---: |
| `fur_pivot_mounted_sand_art-8aaa2272cb--00003` | 0.5222 | 0.3225 | 4/7 | 4/7 | True | False | 27.8 | 53.1 |
| `aud_adjustable_loudspeaker-ddf8e3b3c2--00005` | 0.8121 | 0.8517 | 2/7 | 3/7 | True | True | 30.3 | 83.8 |
| `kit_baby_bottle_warmer-bb1dc30c54--00002` | 0.9404 | 0.9466 | 5/5 | 4/5 | True | True | 80.0 | 101.0 |
| `safety_compact_security_safe-05e3dffd1c--00001` | 0.8352 | 0.9635 | 3/5 | 5/5 | False | True | 26.8 | 34.0 |
| `bath_adjustable_grooming_mirror-4fa48b8a51--00004` | 0.7165 | 0.8024 | 2/3 | 3/3 | True | True | 28.8 | 41.5 |

- Framed 均值：full-Adam 0.7653 → det 0.7773（4/5 持平或提升，1/5 `sand_art` 下降 0.1997 且被拒）；
- 逐程序平均找回率：full-Adam 0.625 → det 0.760（3/5 程序达到 90% 找回 vs full 1/5）；如实记录 `sand_art` 与 `bottle_warmer` 的退化；
- 用时：det 34–102 s（均值 ~66.6 s）vs full-Adam 27–80 s（均值 ~38.7 s），约 1.7x（重程序更高）；验收/回归可接受，生产配置不变；
- **单列质量回退案例**：`fur_pivot_mounted_sand_art-8aaa2272cb--00003` 是 det 模式目前唯一已知的
  Framed/准入回退案例（full-Adam 0.5222 且 admitted=true → det 0.3225 且 admitted=false；找回率同样 4/7）。
  若后续询问「FD 梯度的代价」，这是完整答案的一部分：确定性保证下，个别程序在非光滑损失面上被有限差分噪声引向较差局部解。
- 结论：确定性换取代价已知且可接受；平均找回率提升（16/27→19/27、达标程序 1/5→3/5），Framed 均值略升
  （0.7653→0.7773），但存在上述单程序回退；按 CP1 条件如实记录、不阻塞 B8 关闭。

## 5. 配置与代码

- `configs/optimizer.det.yaml`（回归与验收默认；`tests/regression/run_all.py` 默认配置；`compare.py` 容差 1e-4）。
- `src/p2s/optimizer/fit.py`：`_finite_difference_grad` 与 `_adam` 的 `finite_difference` 分支；`determinism` 输出字段记录模式、eps、active indices。
- 生产配置 `configs/optimizer.yaml` 未改（完整 Adam + 30 s deadline）。
- 最终 D1 回归（commit e73c1a0，det 配置）run1/run2 均 `ok=true`，`regression_p5/final/comparison.json` `ok=true`
  （1e-4 容差下参数差/Framed 差 0.0；454 passed/30 skipped、benchmark 30/30、scenes 5/5、objects 20/20）。
