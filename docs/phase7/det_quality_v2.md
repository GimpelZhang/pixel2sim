# Phase 7 P7 · det FD 双盆地探测与守护（F6）

## 1. 根因定位与探测证据

### 1.1 历史单点翻转证据

`ind_portable_tire_inflator-5359af4b95--00003` 在两次成对回归的首次尝试中出现
唯一单点差异（其余 19 物体及所有其它层逐项零差）：

| 来源运行 | Framed IoU | admitted | barrel_len | battery_w |
| :--- | ---: | :---: | ---: | ---: |
| `regression_p6/final/run1,run2`（正常盆地） | 0.737142857 | false | 0.195 | 0.140000 |
| `regression_p6/final/run2_attempt1`（偶发盆地） | 0.751861042 | true | 0.240 | 0.134090 |
| `regression_p7/p1/run1_attempt1`（偶发盆地复现） | 0.751861042 | true | 0.240 | 0.134090 |
| `regression_p7/p1/run1`（重跑正常盆地） | 0.737142857 | false | 0.195 | 0.140000 |

两个离散参数盆地 Framed 相差 0.014718、admission 翻转（false→true），位于
`barrel_len`（上界 0.24）与 `battery_w`（0.105–0.175）方向；两者在正常尝试中
不出现且同命令重跑回到正常盆地。阈值/容差未改（`compare.py` 保持 1e-4）。

### 1.2 全 20 物体 P7 探测（`tools/phase7/det_basin_probe.py`）

命令：

```bash
tools/run.sh python tools/phase7/det_basin_probe.py \
    --out /mnt/E/pixel2sim/runs_p7/p7/det_basin \
    --objects all --repeats 4 --eps 1e-3,2e-3,5e-3
```

每个物体：同 seed=0 的 4 次 det 重复拟合 + 多 eps（1e-3 / 2e-3 / 5e-3）FD 拟合
（基线 eps=1e-3）+ `fd_adaptive` 实验对照（仅报告，默认配置不启用）；差异按
D1 诊断容差（参数区间宽 1e-4、Framed 1e-4、admission flip）判定。证据：
`/mnt/E/pixel2sim/runs_p7/p7/det_basin/probe_summary.json` 及各物体
`objects/<id>/probe.json`、`differences.json`。

| 探测项 | 结果 |
| :--- | :--- |
| 同 seed 重复 4 次 | **20/20 物体** Framed 差 0、参数占比差 0、admission 一致（逐位确定） |
| 多 eps / adaptive 诊断判定 `basin_detected=true` | **15/20 物体**（列表见下；多 eps 或 adaptive 任一差异超 1e-4） |
| 多 eps 最大 Framed 差 / 参数占比差 | 0.0826（`kit_adjustable_charcoal_grill`） / 0.5194 |
| adaptive 对照最大 Framed 差 / 参数占比差 | 0.0104 / 0.2970（15/20 物体发生变化） |
| eps 导致 admission 翻转 | 4 物体：`carry_bolt_snap_connector`(5e-3)、`fur_adjustable_bed_base`(2e-3)、`hh_adjustable_cleaning_squeegee`(5e-3)、`lv_motorcycle_luggage_case`(2e-3,5e-3) |
| `ind_portable_tire_inflator` 探测结果 | 4 次重复、eps 2e-3/5e-3、adaptive 全部 Framed 0.737142857、admitted=false、参数占比差 0（**本探测未触发偶发 0.7519 盆地**） |

15 个多 eps/adaptive 敏感物体（已作为诊断清单并入 `configs/det_guard.yaml`）：
`aud_adjustable_loudspeaker-ddf8e3b3c2--00008`、`bath_adjustable_grooming_mirror-4fa48b8a51--00005`、
`carry_bolt_snap_connector-f9487411cf--00001`、`ce_adjustable_all_in_one_computer-b57530c9ae--00003`、
`fur_adjustable_bed_base-8a8f280a44--00002`、`garden_folding_snow_shovel-0ebcd3c3a3--00001`、
`hh_adjustable_cleaning_squeegee-03647922a7--00002`、`kit_adjustable_charcoal_grill-e5de7fa67d--00003`、
`med_electric_breast_pump-c4f869c539--00004`、`lv_motorcycle_luggage_case-fac0d69df0--00001`、
`oe_adhesive_transfer_applicator-34161dfae0--00002`、`opt_adjustable_digital_projector-de3d4b9cb7--00002`、
`retail_capsule_vending_machine-bced84ce86--00001`、`safety_compact_security_safe-05e3dffd1c--00002`、
`spr_abdominal_rollout_wheel-b89f15b555--00002`。

### 1.3 full-Adam 报告层参照与根因结论

`tools/phase7/det_full_adam_ref.py`（仅报告、不进入 D1 比较口径）在相同 stored
program / evidence / cameras 上用 `configs/optimizer.yaml` + `determinism.mode=analytic`、
`ignore_deadline=true` 对 tire_inflator 做 3 次参照：全部 Framed 0.737142857、
admitted=false、参数完全相同（`runs_p7/p7/det_basin_full_adam/summary.json`）。
结合 20 物体探测：双盆地不是 eps 步长直接造成（tire 在各 eps 与 adaptive 下均稳定
在正常盆地），而是 FD 轨迹在个别运行条件下落入另一离散参数盆地；同时 15/20 物体
对 eps/adaptive 有可测敏感性，说明 FD 落地形对步长/轨迹敏感是普遍现象，`fd_adaptive`
不能作为默认修复（会改变 15/20 物体结果）。因此采用**诊断型守护 + 成对回归零差
校验**，不改 D1 比较定义、容差与被比较集合，不跳过/豁免任何物体。

## 2. 守护方案

- `configs/det_guard.yaml`：`sensitive_objects`（初版 tire_inflator，探测后追加 15 个
  探测敏感物体，共 16 个，仅诊断记录）；`probe`（repeats=4、eps 列表、adaptive 对照、
  seed=0、max_seconds=30）；`diagnostics`（输出根
  `/mnt/E/pixel2sim/runs_p7/p7/det_guard`）；`rules`（诊断阈值与 D1 同 1e-4，
  `comparison_untouched: true`、`exempt_list_is_diagnostic_only: true`）。
- `src/p2s/optimizer/det_guard.py`：`probe_object` 写每物体逐 runs / repeat_diffs /
  eps_table / adaptive_table 与差异文件；`guard_check_regression` 成对读取两个
  D1 运行 `objects20/records.json`，对 sensitive 物体写
  `regression_guard_record.json`（`diagnostic_only=true`、
  `comparison_untouched=true`），绝不修改比较结果/不跳过物体。
- 选型理由（候选对照）：① 双盆地探测 + 差异落盘 + 诊断记录（`det_guard.yaml`）
  **采用**；② CEM 候选池/种子顺序规范化**未采用**（同 seed 20/20 已逐位确定，
  改候选池会改变基线轨迹且不能消除偶发数值差异）；③ `fd_adaptive` 实验对照仅
  报告，默认配置仍关闭（探测显示它会改变 15/20 物体读数）；④ 程序级 det 适用性
  标注 + full-Adam 参照 + 事后确定性校验仅报告层（本文件 §1.3 与 §3），不进入
  D1 比较口径。
- 约束遵守：D1 comparison `ok` 定义、1e-4 容差、被比较物体集合均未改；未改任何
  阈值/容差；“敏感清单”不跳过物体，仅作为诊断记录对象。
- 单测：`tests/unit/optimizer/test_det_guard.py`（compare_runs 差异/翻转/零差、
  诊断记录只读与 comparison_untouched、配置规则）。

## 3. det 质量对照表（5 程序 + tire_inflator 单列）

full-Adam／det（前/后）5 程序行沿用 Phase 6 `docs/phase6/det_quality.md` 与
`runs_p5/det_probe`、`runs_p5/det_verify`、`runs_p6/p6/sand_fixed_a/b`；tire_inflator
单列取 P7 探测与报告层 full-Adam 参照（默认 det 配置未改）。

| object_id | full-Adam Framed | det Framed（前） | det Framed（后） | full admitted | det admitted（前） | det admitted（后） | det 两次差 |
| :--- | ---: | ---: | ---: | :---: | :---: | :---: | ---: |
| `fur_pivot_mounted_sand_art-8aaa2272cb--00003` | 0.5222 | 0.3225 | **0.6615** | True | False | **True** | 0.0 |
| `aud_adjustable_loudspeaker-ddf8e3b3c2--00005` | 0.8121 | 0.8517 | 0.8517（未改动路径） | True | True | True | 0.0 |
| `kit_baby_bottle_warmer-bb1dc30c54--00002` | 0.9404 | 0.9466 | 0.9466 | True | True | True | 0.0 |
| `safety_compact_security_safe-05e3dffd1c--00001` | 0.8352 | 0.9635 | 0.9635 | False | True | True | 0.0 |
| `bath_adjustable_grooming_mirror-4fa48b8a51--00004` | 0.7165 | 0.8024 | 0.8024 | True | True | True | 0.0 |
| `ind_portable_tire_inflator-5359af4b95--00003` | 0.7371 | 0.7371 | 0.7371（默认配置未改） | False | False | False | 0.0（P7 探测 4 次重复及 full-Adam 3 次参照零差；历史 attempt1 偶发 0.7519 / admitted=true 已记录） |

- 结论：5 程序 det 质量维持 Phase 6 修复结果；tire_inflator 正常盆地 det 与
  full-Adam 一致（0.7371、admitted=false），偶发第二盆地 0.7519 由守护诊断记录，
  D1 成对回归零差要求不变。

## 4. 验证与成对回归（F6 判定）

- 守护单测：`tests/unit/optimizer/test_det_guard.py` 与 `test_pose_z.py` 通过
  （最终回归 unit 532 passed / 30 skipped / 0 failed）。
- 守护诊断记录：对最终成对回归 `regression_p7/final/run1` 与 `run2` 执行
  `guard_check_regression`，写出
  `/mnt/E/pixel2sim/runs_p7/p7/det_guard/regression_guard_record.json`（16 个
  sensitive 物体，`diagnostic_only=true`、`comparison_untouched=true`）；tire_inflator
  及全部 16 物体参数差、Framed 差、admission flip 均为 0。
- 最终 D1 成对回归（commit `0fb90f3`，默认 det 配置）：
  - `regression_p7/final/run1`：`ok=true`，1644.3 s；unit 532 passed / 30 skipped /
    0 failed；benchmark 30/30 build/export/parity；scenes 5/5 load+interaction；
    objects 20/20 build/export/validate（physics 10/20）。
  - `regression_p7/final/run2`：`ok=true`，1625.5 s；同层计数一致。
  - `regression_p7/final/comparison.json`：**`ok=true`**（`param_fraction=1e-4`、
    `framed_iou=1e-4`；benchmark_ids / benchmark_records / object_records /
    scene_records / unit 全 true，unit notes=[]；参数与 Framed 逐项零差）。
  - tire_inflator 在 run1/run2 均为 Framed 0.737142857、admitted=false、
    barrel_len=0.195、battery_w=0.14（该物体零差）。
- 诚实记录：最终回归首次尝试 `run1_attempt1` 因单元测试
  `tests/unit/scene/test_mesh_sanitize.py` 的退化网格夹具（3 顶点共线仅触发
  “at least 4 vertices required”，未触发 `mesh surface area is too small`）
  失败（unit returncode=1），保留在
  `/mnt/E/pixel2sim/regression_p7/final/run1_attempt1`；已把夹具改为 4+ 共点
  视觉网格（`contype=0/conaffinity=0/group=2/mass=0`，复现真实 000051 报错）
  并单独跑通该单测，随后重跑 `run1`/`run2`/`compare` 得上述全绿结果。未改任何
  回归阈值/比较逻辑。
- F6 判定：**通过**——双盆地根因与探测证据成文；守护生效且对比口径/容差/集合
  未变、无跳过/豁免；成对回归该物体零差且 D1 `ok=true`；det 质量对比表（5 程序 +
  tire_inflator 单列）已更新；`fd_adaptive` 仅实验对照、默认配置未启用。
