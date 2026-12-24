# Phase 10 实验协议 v4（计划 v2 对齐修订版；继承 Phase 9 protocol v3）

- **版本定义**：本文件为 **protocol v4**（对齐 `~/robot/pixel2sim_phase10_plan.md` v2，
  2026-12-24）。阈值/聚合/分母/失败场景规则/调用计数以机读冻结文件
  **`configs/gate_p10.yaml`** 为准；终评脚本 `tools/phase10/final_gate.py` 只读该文件；
  汇总 `tools/phase10/collect_gate_inputs.py`。
- 计划：`~/robot/pixel2sim_phase10_plan.md`（v2，含 §4.2 仪器修正协议）。
- 运行基线：`main@e32e7a7`（Phase 9 合并并推送完成）；运行根
  `/mnt/E/pixel2sim/runs_p10/`；回归 `/mnt/E/pixel2sim/regression_p10/`。
- Phase 8/9 全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
  `deepseek-v4.1-flash`、GPU 串行+看门狗、预算熔断、两态判定、旧证据只读、GT 防泄漏、
  RGB-only、三列对照、v1 delta 锁定 `full − w/o_both`、v1 绝对值不并排、清洁双检）。

## 1. 仪器修正协议（§4.2；P0 判读 2026-12-24）

1. **修仪器=回到已冻结规格，不是改阈值**：assignment 修至 E.3.3 口径（语义兼容表 +
   平票打破：框距离→IoU→稳定顺序 + 大框吞并修复）；eval 对齐允许升级（平面锚定 vs
   相机中心 Umeyama）。
2. **双列重算**：同一 run 产物用旧/新仪器各算一列；历史数字=「当时仪器记录」保留；
   F1–F3 门槛绝对值不动。
3. **基线冻结值更新为修正仪器列**（随 CP1 呈报）；若门槛空转按 F1 反空转披露，
   gap-to-paper 列为实际进展度量。
4. **不追溯改判** Phase 8/9 封存判定；影响面走 `docs/corrections/`。
5. 对齐仪器的 GT 仅 eval 侧作锚定义（地板 z=0/墙轴）；运行期不接触 GT。

P0 冻结口径：assignment 主仪器 `semantic_v2`（对照 `v1_legacy`）；eval 对齐主仪器
`umeyama`（对照 `plane_anchored`，P0 双列证据见 `docs/phase10/placement_residual.md`，
平面锚定用于 P1 运行期 GT-free 摆位组织 + 对照列）。

## 2. 冻结基线（按仪器标注）

| 指标 | 修正仪器列（主；semantic_v2 + Umeyama） | 旧仪器列（当时记录） |
| :--- | :--- | :--- |
| Obj@25% | **0.23333** | 0.22222 |
| Pair@10cm | **0.010101** | 0.010101 |
| OCD | **98.40 cm** | 87.84 cm |
| 匹配 GT | **52/90（57.8%）** | 44/90（48.9%） |
| Scene DINOv3（P4 清洁） | 0.58083（仪器无关） | 0.58083 |
| Closed 主 | 100.0% | 100.0% |
| Closed 覆盖（delivered 加权，非 F2 门槛） | 58.74% | 58.74% |
| Closed 覆盖（固定分母，F2 门槛口径） | **34.58%**（`runs_p9/p3` 主仪器重算；`runs_p9/p4` 清洁外观几何 29.85%）；delivered 加权参考 64.97%/61.34% | — |
| 材质 ΔE（合成域） | 25.77 | 25.77 |
| 真实域 C5 | 1/5（exe 100%，lighting 0.0847/0.278 过，material ΔE 40.40） | 同左 |
| low/untrusted | 4.44%（P1 4/90；P3 8/90=8.89% 披露） | 同左 |
| fixture_priors 命中率 | **74.44%（67/90）**；缺类目 5 个（cylinder, kitchen island, range, range hood, kitchen range）23 对象 | — |
| 回炉成功率 | **P1 96.0%（24/25；分母=触发回炉对象）**；P3 100%（52/52） | — |
| v1 delta | **−20.75 pp**（`full − w/o_both` 锁定） | 同左 |
| P-Pen rest 中位 | 1.818%（P3）/ 4.545%（P2） | 同左 |
| 结构几何场景数 | 0/9 | — |

基线链：F1/F2 全部判据相对上述 Phase 9 清洁终值（`runs_p9/p3`、`runs_p9/p4`）；
终评同 run 根配对（`runs_p10`），三列对照（论文锚点 / 我方 / 差）逐行标注。

## 3. 判据（F1–F7，阈值逐条见 `configs/gate_p10.yaml`）

- **F1 摆位/映射精度**：Obj@25% ≥0.35（硬）/≥0.42（软）；Pair@10cm ≥0.08（硬）/
  ≥0.18（软）；OCD ≤55 cm（硬）/≤25（软）。三段残差分解（P0）成文；
  **反空转披露（硬）**：若修正仪器基线已达门槛须报「仪器修正即达」。
- **F2 结构几何/房间重建**：① 清洁 Scene DINOv3 ≥0.6508（=max(0.65, 0.5808+0.07)）
  且相对基线提升 ≥0.07（硬）；② **固定分母覆盖率 ≥65%（硬，防灌水）**：
  `sum_e min(passing closed delivered area matched to element e, GT element area demand) /
  sum_e GT element area demand`（e = GT 对象 + 结构件；禁止 delivered 面积加权）；
  ③ 结构几何 ≥8/9 场景含参数化墙/地板/台面（非回贴）+ 清洁双检过 + 结构面积占比披露。
- **F3 测量证据升级**：① low/untrusted ≤2%（硬，P1 单遍 90 对象分母）；② 类目先验
  命中率 ≥90% 且较 P0 实测基线（74.44%）+≥10pp（硬）；分母=9 场景全部对象类目匹配
  事件；若基线已 ≥90% 则保持 ≥90% 且补齐未命中类目 ≥5 个；缺类目补齐 ≥5（硬）；
  ③ 回炉成功率 ≥95%（硬；分母=触发回炉对象 `remeasure_queued|recheck_attempted|
  rechecked|recheck_exhausted`）；负样本零误删。
- **F4 带证据 critic 试点**：模型视觉 critic 单场景（layout08）对照实验完成并成文
  （硬，≤5 calls，`configs/critic_model.yaml` 规格冻结，GT 禁入输入白名单）；
  **条件扩展**：Obj 增量 ≥0.02 → CP1 报量后扩展 9 场景（+50–200 calls），并入 F1
  终评；否则止步试点如实。
- **F5 真实域收口**：① YCB 5 组 C5 ≥3/5（硬）；② 可执行率 ≥85%（硬）；③ **材质
  工作包（硬）**：Phase 9 P4 参数化外观迁入真实域，material ΔE ≤30（硬，基线 40.40）、
  lighting 维持过（硬）；④ **HB 对照必跑**（CP0；无门槛须出数）。
- **F6 判分、铰接与基准**：① 判分器复评（硬）：按用户 CP0 指定 `gpt-6-luna` 完成
  9 场景清洁复评 + 自评偏置双列披露=通过（Astra/等价物为软探索项，不扣分）；
  ② range IoU/运动能力评测上线（硬）：range 收窄对象 declared→feasible range IoU、
  sweep 统计、运动能力标注；③ PartNet-Mobility-77 抽样（软，≥10 对象）。
- **F7 终评与收尾**：三列终表（修正仪器口径）、验收报告、Phase 11 交接、合并封存；
  完成判据：最终 D1 run1/run2+compare ok=true、最终清洁双检、冻结脚本 hash 未改校验、
  用户批准合并前置、台账结项。

## 4. 纪律（硬）

- **摆位三段归因**：映射残差（对齐变换后中心差）/ 测量残差（测量盒 vs GT 在映射
  校正后）/ 装配残差（**有符号** delivered vs 测量意图）；正负贡献分开记；改进须归段，
  无归因不调参；逐项 on/off 归因复评。
- **结构几何**：参数化几何（多视图深度拟合平面/实体），禁止观测回贴；结构件进
  覆盖分母（固定分母口径）；清洁审计几何+纹理双检硬拦截。
- **critic 扩展纪律**：只经 F4 条件扩展条款（CP1 报量）；默认试点边界。
- **清洁/Gt-free/防 trust-drop/防灌水/回炉纪律**：延续 Phase 8/9；覆盖率禁止用
  delivered 面积加权；未匹配/低置信不得静默定稿或删除。
- **EGL/resume 固化**：长程 runner 预置 `MUJOCO_GL=egl`、`--resume` 续跑、
  receipts 去重键 `(object_id, round, role, call_seq)`；watchdog 分段防超时重复计数。
- **判据冻结**：本文件 + `configs/gate_p10.yaml` + `tools/phase10/final_gate.py`
  于 P0 冻结（hash 记录于 `docs/phase10/p0_freeze.json`）；聚合不得中途更改。

## 5. 检查点

- **CP0（2026-12-24 用户批准）**：预算 ~800–1,100 + HB ~650 = 合计 ~1,450–1,750、
  最坏 ≤2,200；HB 必跑；判分器 `gpt-6-luna`；官方判分器访问许可批准。
- **CP1（P0 分解 + P4 试点后）**：修正仪器双列基线呈报（门槛是否空转确认）；
  critic 扩展与否。
- **CP2（P5 前）**：真实域运行参数确认。

## 6. 冻结文件清单

- `configs/gate_p10.yaml`（判据/聚合/预算）
- `tools/phase10/final_gate.py`（终评脚本）
- `tools/phase10/collect_gate_inputs.py`（输入汇总）
- `tools/phase10/placement_residual.py`（P0 三段残差分解）
- `src/p2s/metrics/alignment.py`（对齐仪器：Umeyama + 平面锚定）
- `tools/phase8/gap_closure_eval.py::assign_predictions_to_gt`（E.3.3 semantic_v2）
- 单测：`tests/unit/metrics/test_phase10_gate.py`、`tests/unit/metrics/test_phase10_p0.py`
