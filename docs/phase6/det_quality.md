# Phase 6 P6 · det 单点回退根因与修复（F6）

## 根因

Phase 5 报告的 `fur_pivot_mounted_sand_art-8aaa2272cb--00003` 在 det
（finite-difference 梯度）下 Framed 0.32248、`admitted=false`、`kept_initial=true`，
而 full-Adam 两次运行一次 0.5222 admitted、一次 0.3225 rejected（GPU atomics 非确定）。

P6 用 `tools/phase6/det_sand_art_probe.py` 在相同初始扰动下复核：
- FD 各种步长（1e-3、3e-3、1e-2、3e-2）与 det base 的**候选 Framed 均达到
  0.6436–0.6633**，高于 full-Adam 的 0.5222，说明回退不在 FD 精度；
- 所有候选的唯一拒绝原因都是 `param_out_of_bounds:disc_r`：候选 `disc_r` 值为
  `0.14875000715255737`，上界 `0.14875`，仅超出 `7.15e-9`。这是归一化
  float32 坐标在边界处舍入造成的 ~1e-8 级跨边界，而 `_admit` 的边界容差是
  绝对 `1e-9`；
- 因此候选虽然明显改善（mean IoU 提升、Framed≥0.64），仍被 admission 判为
  参数越界并回退初始 0.3225。full-Adam 的偶然成功只是该次原子梯度路径未把
  `disc_r` 推到边界。

结论：回退根因为 **admission 参数边界 float32 舍入容差缺陷**，非 FD 梯度噪声。

## 修复

`src/p2s/optimizer/fit.py::_admit`：参数边界检查改为宽度相对容差
`tol = max(1e-9, 1e-6 * b.width)`（不修改任何阈值，仅消除 float32 端点舍入
误报）。新增单测 `tests/unit/optimizer/test_admission.py::test_accepts_float32_rounding_at_bound_and_rejects_real_violation`。

另在 `_finite_difference_grad` 保留可选的确定性自适应步长（`determinism.fd_adaptive`，
默认关闭，本修复未采用；实验表明 eps 改变不影响根因）。

## 验证

同一 perturb seed 下修复后 det 连续两次运行：

| 指标 | run A | run B | 差 |
| :--- | ---: | ---: | ---: |
| Framed IoU | 0.66146 | 0.66146 | 0.0 |
| candidate Framed | 0.64677 | 0.64677 | 0.0 |
| admitted | true | true | 一致 |
| parameters max abs diff | — | — | 0.0 |
| pose max abs diff | — | — | 0.0 |

证据：`/mnt/E/pixel2sim/runs_p6/p6/sand_fixed_a`, `sand_fixed_b`；
候选首次通过 admission 后 parsimony 回退 4 个常量，Framed 0.64677→0.66146。
`tests/unit/optimizer/test_admission.py` 10 passed。

## det 质量对照表（5 程序 + sand_art 单列）

full-Adam／det（修复前）取自 Phase 5 `runs_p5/det_probe`、`runs_p5/det_verify`；
sand_art det（修复后）取 P6 `sand_fixed_a/b`。

| object_id | full-Adam Framed | det Framed（前） | det Framed（后） | full admitted | det admitted（前） | det admitted（后） | det 两次差 |
| :--- | ---: | ---: | ---: | :---: | :---: | :---: | ---: |
| `fur_pivot_mounted_sand_art-8aaa2272cb--00003` | 0.5222 | 0.3225 | **0.6615** | True | False | **True** | 0.0 |
| `aud_adjustable_loudspeaker-ddf8e3b3c2--00005` | 0.8121 | 0.8517 | 0.8517（未改动路径） | True | True | True | 0.0 |
| `kit_baby_bottle_warmer-bb1dc30c54--00002` | 0.9404 | 0.9466 | 0.9466 | True | True | True | 0.0 |
| `safety_compact_security_safe-05e3dffd1c--00001` | 0.8352 | 0.9635 | 0.9635 | False | True | True | 0.0 |
| `bath_adjustable_grooming_mirror-4fa48b8a51--00004` | 0.7165 | 0.8024 | 0.8024 | True | True | True | 0.0 |

结论：F6 修复验证通过（sand_art 在 det 下 Framed 0.6615 ≥ 0.5，deterministic
admitted=true，两次参数/Framed 零差）；D1 回归见后续最终回归记录。
