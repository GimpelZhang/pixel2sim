# Phase 13 · 验收报告（实体级重建与材质先验升级：差距收敛第六轮；C5 里程碑）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `~/robot/pixel2sim_phase13_plan.md`（v2，修订版 sha256 `0104468a2c70fecaeab1f8bf1103ae143fae1be502dd04d1b7ae5e517c652720`，mtime 2026-12-25 18:09:58 +0800） |
| 分支/基线 | `phase13`（自 `main@c220d29`）；P0 冻结 `0b20c3c`；实现分支 `p13-p1`、`p13-p2`、`p13-p3`、`p13-p4`、`p13-p5` |
| 运行根 | `/mnt/E/pixel2sim/runs_p13/{p0,p1,p2,p3,p3_work,p4,p5,p7}` |
| 回归 | `/mnt/E/pixel2sim/regression_p13/{baseline,final}` |
| 终评 | `runs_p13/final_gate.json`（`configs/gate_p13.yaml` 冻结，`tools/phase13/final_gate.py`） |
| 台账 | `~/robot/pixel2sim_phase13_Complete.md` |

判定纪律：两态、未达如实、不改门槛（CP1 仅按设计判读从严 F1⑥）；GT-free 运行期；
纹理口径 v2 + 四查；OBB 信任门控矩阵；光度三约束同臂；规划三列；冻结仪器
`semantic_v2` + Umeyama 零切换；绝对门槛全量列 + 同集冻结列防回退并双列披露；
重叠覆盖分母 = GT 组合体面积需求（`gt_composites_frozen.json`，2041.21 m²）；
计划一致性义务（快照 + checklist + CP1/CP2 `p2s_design` 确认）。

## 1. 总判定表（F1–F5）

| 验收项 | 硬判据 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| F1 实体级重建 | Obj ≥0.42（软 0.50）；覆盖 ≥60%；份额 ≤0.65；Pair ≥0.12、邻接 ≤8cm 且降 ≥50%；OCD ≤55（全量）且同集 ≤80.25；上线（CP1 从严：split 须物化） | 全量 Obj **0.3333**（同集 0.5263）、覆盖 **47.83%**（不含部件 46.84%）、份额 **0.8269**、Pair **0.0576**（同集 0.1034）、邻接 **1.290 m**（降 5.95%）、OCD **80.25**（同集 82.10）；merge/语义分配/实体组覆盖上线但 **split 未物化**（5 提案 withheld）；containment_refine 护栏回退 | **未达（硬）** |
| F2 材质先验与高频程序化 | DINOv3 ≥0.65；ΔE ≤20；lighting 全场景过（同臂）；先验库（≥3 类/≥20 样本/hash/留出≤0.15/使用证明）；四查 9/9 + RSI 9/9 + 覆盖不回退 | 交付臂 `combo`（单臂三约束）：DINOv3 **0.6605**、ΔE **30.03**、lighting **未全过（4/9 场景未过）**；先验库 3 类×24 样本/hash/使用证明齐备但**留出残差 0.40–0.69 >0.15 未达**；四查 9/9 过；RSI 9/9；覆盖 47.58% 不回退 | **未达（硬）**（①⑤ 过；②③④ 未达） |
| F3 真实域组合拳 v9 | C5 ≥3/5（双基线净增益）；lighting 全过；ΔE ≤28；规划三列；OBB 门控 | **C5 3/5**（000050/000049/000051；双基线归因：消除 OBB 负迁移 +1、组合拳净增益 +2）；lighting **5/5 all-pass（0.0682）**；材质 ΔE **36.95**（>28）；管线 Jaccard 1.0/命中 1.0/0 calls；冷启动 **0.469**（10 calls）；裸 0.352 披露；门控 27 候选采纳 15/拒 12、日志覆盖 1.0、单测 7 passed | **未达（硬）**（①②④⑤ 过；③ 未达） |
| F4 感知天花板双臂（已批准） | 诊断完成并成文；固定感知版本；复现臂冻结协议；工程臂分栏；预注册判据 | 双臂完成成文；感知版本 VGGT-Omega-1B-512+MoGe-3-ViTL（meta 哈希）；复现臂 0.3333/0.5263/80.25/0.8269；**oracle 感知上界臂**（GT 相机/深度/掩码，上界实验）0.3778/0.5614/60.38/0.7845；判据差值 +0.0444<0.05 → `method_gap_dominant` | **过** |
| F5 终评与收官 v3 | 三列终表、收官评估 v3、验收报告、phase14_handoff、D1 双跑 compare ok、清洁四查、9 文件冻结校验、一致性清单、用户批准合并 | 见 §1.1 | **见 §1.1** |

### 1.1 F5 完成判据

| 完成项 | 结果 |
| :--- | :--- |
| 三列终表（P12→P13→论文锚点；同集+全量） | 本文件 §2 + `runs_p13/p7/same_set_columns.json` |
| 收官评估 v3（论文基线档判定 = F1①≥0.42 且 F2①≥0.65） | `docs/phase13/closeout_assessment.md`：**未达论文基线档**（全量 Obj 0.3333<0.42；DINOv3 0.6605≥0.65 首次达标） |
| 验收报告 | 本文件 |
| Phase 14 交接 | `docs/phase13/phase14_handoff.md` |
| 最终 D1 双跑 + compare ok | ok=true（commit `61567d5`；watchdog `p13-d1-final` rc=0、3235.3s）：run1/run2 各 **713 passed / 30 skipped / 0 failed**（collected 743），benchmark 30/30、scenes 5/5、objects 20/20（physics 10/20），compare **ok=true**（notes 空） |
| 清洁四查（交付臂 9/9） | `runs_p13/p2/texture_prior_summary.json`：geometry/texture clean，四查字段全 true，four_check_passed=true，pass_scenes 9/9 |
| 9 文件冻结校验 | `tools/phase13/verify_freeze.py` ok（9 文件；amended 记录见 `p0_freeze.json::amendments`：CP1 F1⑥ 从严 + checklist 交付状态） |
| 一致性清单 | `docs/phase13/plan_conformance_checklist.md` |
| 用户批准合并 | **已批准（2026-12-25 AskUserQuestion 选择「批准合并并推送」）**；merge commit **`c5938f1`**（`--no-ff`，author `GimpelZhang`）；终评 F5 PASS（F1/F2/F3 未达、F4 过、F5 过） |

## 2. 三列对照（Phase 12 → Phase 13 → 论文锚点；同集 + 全量双列）

- **全量列** = 绝对门槛判定列（90 GT 对象 / 134 GT 邻接对，9 场景等权）。
- **同集列** = P0 冻结 57 对象 / 58 对（`runs_p13/p0/matched_set_frozen.json`，与
  P12 相同；前后对照与防回退列）；`runs_p13/p7/same_set_columns.json`。

| 指标 | Phase 12 终值（全量 / 同集） | Phase 13 终值（全量） | Phase 13（同集 57/58） | 论文锚点 |
| :--- | ---: | ---: | ---: | :--- |
| Obj@25% | 0.3333 / 0.5263 | **0.3333**（30/90） | 0.5263（30/57） | 0.197 / **0.419** / 0.583 / 0.685 |
| Pair@10cm | 0.0576 / 0.1034 | **0.0576** | 0.1034（6/58） | 0.005 / 0.176 / 0.284 |
| OCD (cm) | 80.25 / 82.10 | **80.25** | 82.10 | 56.9 / 22.5 / 15.6 |
| 测量残差份额 | 0.8269 / 0.7702（legacy） | **0.8269 / 0.7702** | — | — |
| 邻接对偏移中位 (m) | 1.290 | **1.290**（56/58，降 5.95%） | 同全量 | 阈值 ≤0.08 且降 ≥50% |
| Scene DINOv3（清洁） | 0.6108 | **0.6605**（+0.0497） | — | 0.761 / 0.863 |
| 合成域材质 ΔE | 30.28 | **30.03**（−0.25） | — | 阈值 ≤20 |
| 合成域 lighting | 未全过 | **未全过（4/9 场景未过）** | — | 全场景过 |
| 固定分母覆盖 | 47.58% | **47.83%**（P1 臂 +RSI 部件）/46.84%（不含）；F2 臂 47.58% | — | 阈值 ≥60% |
| 真实域 YCB C5 | 0/5（pre-OBB 1/5） | **3/5**（000050/000049/000051） | — | 阈值 ≥3/5 |
| 真实域 lighting | 5/5 all-pass | **5/5 all-pass（0.0682）** | — | all-pass |
| 真实域材质 ΔE | 35.77 | **36.95** | — | 阈值 ≤28 |
| 规划稳定性 Jaccard（管线/冷启动/裸） | 1.0 / — / 0.352 | **1.0 / 0.469 / 0.352（披露）** | — | 管线 ≥0.9、重复 0；裸披露 |
| 真实域可执行率 | 100% | 100%（27/27） | — | ≥85%（披露） |
| 非自由实体实体组（P1） | — | 11 合并组、5 split 提案（未物化） | — | — |
| 感知双臂 Obj（复现/工程 oracle） | — | **0.3333 / 0.3778** | 0.5263 / 0.5614 | 判据阈值 +0.05 |
| D1 回归 | baseline 654 / final 671 | baseline **685** / final **713 passed** / 30 skipped / 0 failed（collected 743；benchmark 30/30、scenes 5/5、objects 20/20；compare ok） | — | compare ok |

## 3. 三大发现（收官核心结论）

1. **C5 第七战首次达标 3/5（碰撞约束求解 + OBB 信任门控定案为有效机制）**：
   pre-OBB 恢复 1/5 → OBB 门控拒绝 12 个有害候选（含 0.775 m/0.631 m 中心偏移）
   保持 1/5（相对冻结 0/5 回收 +1 = 消除 OBB 负迁移）→ 碰撞约束参数空间全局优化
   （trust-interval 平移 + ±15° 有界 yaw）把剩余穿透压到 C5 3/5（000050/000049/
   000051 均 ppen 0、maxpen 0、交互过；组合拳净增益 +2）。残余未过 000055（13.3%）
   与 000057（6.7%）为真实未过；材质 ΔE 36.95 >28 仍为 F3 唯一未达硬项（如实）。
2. **DINOv3 首破 0.65（0.6605 ≥0.65），但光度三约束未齐**：高频 prior 驱动程序化
   纹理（combo）把 DINOv3 从 0.6108 推到 0.6605（highfreq_only 0.6635 更高但非交付）；
   同臂 ΔE 30.03（>20）与 lighting 4/9 场景未过仍破坏第三/第二约束——纹理-光度
   取舍在 v2 仍成立；先验库留出残差 0.40–0.69 >0.15 未达，如实记录。CP1 go/no-go =
   停止调优。
3. **同集-全量剪刀差与 oracle 感知上界诊断**：P1 同集 Obj 0.5263 vs 全量 0.3333
   （GT 实体覆盖率是主瓶颈）；P4 双臂显示 **oracle 感知上界臂**（GT 感知上界实验，
   非可获得的强感知）可把全量 Obj 提到 0.3778（+0.0444，<0.05 阈值）、OCD 降
   19.9 cm、份额降 0.042，仍不足以补齐到 0.42，判读 `method_gap_dominant`：方法侧
   （实体/几何/分配与 authored 网格）仍是主要差距；感知底座贡献可观但非充分；真实
   强感知收益必落在复现臂与 oracle 上界之间。六轮后差距归因闭环：不是感知底座、
   不是编排、不是调参，是实体层/方法本身。实体层 containment 修订被防取舍护栏正确回退（负结果）。

## 4. 各任务结果摘要

- **P0**（commit `0b20c3c`）：`configs/gate_p13.yaml`（F1–F5、全量判定列+同集防回退、
  GT 组合体覆盖分母、OBB 门控矩阵、纹理四查、F4 预注册、budget 832/1700）、
  `docs/phase13/{protocol,bridge_table,obb_gate_matrix,texture_audit_spec,f4_prereg,
  plan_conformance_checklist}.md`、`tools/phase13/{p0_baseline,p0_freeze,verify_freeze,
  final_gate,collect_gate_inputs,closeout}.py`、gate 单测；`runs_p13/p0/{matched_set_
  frozen,gt_composites_frozen,instrument_hash,baseline}.json`（同集 57/58 复用 P12，
  文件 sha256 `1db3d2a7…`；GT 组合体需求 2041.21 m²；仪器实现哈希 `5d4983dc…`）；
  9 文件冻结校验 ok；清洁审计四查升级 + 既有单测契约更新；D1 基线见 §6。
  计划在 worker 启动后经设计侧修订（判定列规则/OCD 双条件/lighting 基线），已按
  修订版重快照（偏差入档）。
- **P1**（branch `p13-p1`；`docs/phase13/entity_level.md`）：`semantic_assign.py`
  （竖直基准、语义先验键修复、containment/拓扑实体组、实体组覆盖记账）+
  `entity_merge.py`（证据门控 split/merge、containment 修订臂、实体报告日志）+
  `entity_eval.py`；单测 7 passed。交付臂 `entity_layer` 指标同 P12 基线；11 合并组、
  5 split 提案（几何 split 未物化 → CP1 判读 F1⑥ 未达）；containment_refine 臂
  （全量 Obj 0.344/OCD 75.94/邻接 0.984）因 Pair 与同集 Obj 回退被护栏回退；
  split 反事实 Obj 0.322（负结果）。F1 ①–⑥ 均未达（如实）。
- **P2**（branch `p13-p2`；`docs/phase13/texture_prior.md`）：PolyHaven CC0 72 样本
  （wood/stone/fabric 各 24；manifest sha256 `99631ec6…`）；`texture_prior.py`
  （拟合库 + 留出验证 0.40–0.69 未过）；`textures_v2.py`（高频 checker + 生成输入
  白名单 + param_hash/prior_id 溯源）；四臂：baseline 0.6108/30.28、
  prior_only 0.6552/32.76、highfreq_only 0.6635/30.27、combo 交付 **0.6605/30.03**
  （lighting 4/9 未过）；四查 9/9 过、RSI 9/9、覆盖不回退；单测 6 passed；
  CP1 停止调优。F2 ①⑤ 过，②③④ 未达 → 硬未达。
- **P3**（branch `p13-p3`；`docs/phase13/real_photos_v9.md`）：`obb_gate.py`
  （冻结矩阵 + 候选枚举 + 100% 日志）、`collision_solve.py`（有界 yaw + trust-
  interval MTV 全局优化）、`plan_spacing.py`（堆叠/重复治理幂等）、
  `real_photometric.py`（balanced lighting 标定 + 材质先验迁移接口）+
  `real_v9_run/eval.py`、`cold_start_plan_eval.py`；单测 11 passed。pre-OBB 1/5 →
  门控 1/5（27 候选 15 采纳/12 拒绝，日志覆盖 1.0）→ 碰撞求解 **3/5**；
  lighting 5/5 all-pass 0.0682；材质 ΔE 36.95 未达；规划管线 1.0/冷启动 0.469/
  裸 0.352；HB carried；预算 10 receipts（远低典型 332）。F3 ①②④⑤ 过、③ 未达。
- **P4**（branch `p13-p4`；`docs/phase13/perception_ceiling.md`）：
  `ceiling_arm_eval.py` + 单测 3 passed；复现臂 runs_p12/p2 0.3333/0.5263/80.25/
  0.8269；工程臂 oracle 感知 0.3778/0.5614/60.38/0.7845；预注册判据判定
  `method_gap_dominant`（差值 +0.0444<0.05；份额 −0.0424>−0.05）；F4 过。
- **P5**（branch `p13-p5`）：`tools/phase13/same_set_eval.py`、三列终表、收官评估
  v3、验收报告、phase14_handoff、最终 D1、清洁四查、9 文件冻结校验（含 CP1 从严
  修订 amendments）、一致性清单、用户批准合并。

## 5. 预算与实际调用（receipts 口径）

| 项 | 计划（典型/最坏） | 实际 |
| :--- | ---: | ---: |
| YCB v9 | 332 / 700 | 0（复用 v8 冻结计划缓存）+ 冷启动探测 10 |
| 感知双臂（已批） | 300 / 700 | 0（本地确定性/渲染） |
| HB（carried） | 0 / 0 | 0（沿用 P10 HB v1，仅历史披露） |
| 备用 | 200 / 300 | — |
| **合计** | **832 / ≤1,700** | **10**（未触熔断：修复轮 0、重跑 0） |

## 6. D1 回归与冻结校验

- **基线 D1**（`regression_p13/baseline`，commit `0b20c3c`，watchdog `p13-d1-baseline`
  rc=0、3353.3s）：run1/run2 ok=true，unit **685 passed / 30 skipped / 0 failed**
  （collected 715；含 P0 gate 单测 14），benchmark 30/30、scenes 5/5、objects 20/20
  （physics 10/20），compare ok=true（notes 空）。见 `docs/phase13/p0_d1.md`。
- **最终 D1**（`regression_p13/final`，commit `61567d5`，空闲机器，watchdog
  `p13-d1-final` rc=0、3235.3s）：run1/run2 均 ok=true，unit **713 passed / 30
  skipped / 0 failed**（collected 743；671 P12 + 42 新增单测），benchmark 30/30、
  scenes 5/5、objects 20/20（physics 10/20），compare **ok=true**（notes 空）。
- **冻结校验**（`tools/phase13/verify_freeze.py`）：ok=true，9 文件，**5 amended**
  （configs/gate_p13.yaml、docs/phase13/protocol.md、tools/phase13/final_gate.py、
  tools/phase13/collect_gate_inputs.py、tests/unit/metrics/test_phase13_gate.py；
  amendments 记录于 `docs/phase13/p0_freeze.json::amendments`，理由 = CP1 F1⑥ 从严
  收紧 + CP1/CP2 确认入档；原哈希保留；阈值/口径/匹配集未改）。
- **计划一致性**：计划开工快照 → 交付复核 `docs/phase13/p0_freeze.json`（修订版
  sha256 `0104468a…`）；逐条对照表与交付前 checklist 见
  `docs/phase13/plan_conformance_checklist.md`；CP0/CP1/CP2 记录于台账；偏差审计
  见 §7 无未披露项。

## 7. 执行偏差与补正记录

| # | 计划条款 | 实际执行 | 影响判定/补正 |
| :--- | :--- | :--- | :--- |
| 1 | 计划 v2 冻结前不变 | worker 启动（18:04:56）后计划于 18:09:58 经设计侧修订（判定列规则全量列、F1⑤ OCD 双条件、F2 lighting 基线未过） | 采用修订版并重快照（sha256 `0104468a…`）；P0 文件按修订版冻结；入档 |
| 2 | P1 实体合并/分裂/语义分配上线 | merge/语义分配/实体组覆盖上线；split 仅提案（几何 split 需重写网格，超出 P1 零模型调用预算） | CP1 判读从严：F1⑥ 未达；提案/反事实与日志全部披露（gate/final_gate 按 CP1 收紧） |
| 3 | P2 先验库留出验证 ≤0.15 | 公开纹理类内方差大，残差中位 0.40–0.69 | 阈值冻结不改；F2④ 未达如实；CP1 停止调优 |
| 4 | P3 YCB v9 重新规划 | 复用 v8 冻结计划缓存（0 calls）+ 冷启动另行实测（10 calls） | 预算远低于典型；冷启动证据列补齐；CP2 确认 |
| 5 | P4 工程臂「强感知」 | 采用 oracle 感知上界臂（GT 相机+深度+框投影掩码）作上界实验，单独分栏；自由探针保留原感知输入 | 比计划「强感知」更硬的上界实验（design 终审确认 F4 过并要求称「oracle 感知上界臂」）；真实强感知落在复现臂与上界之间；仅诊断分栏、不进复现臂；判定 `method_gap_dominant` |
| 6 | CP1/CP2 复核 | 通过跨会话消息提交 `p2s_design` 并获确认（CP1：护栏合规/F1⑥ 未达/P2 停止调优；CP2：参数确认、C5 通过核验） | 结论与修改已入档 |


## 8. 合并与推送

- 合并：`phase13` → `main`，`--no-ff`，merge commit **`c5938f1`**（父 `c220d29`
  + `6c2fa8b`；author `GimpelZhang <zjunchuan@gmail.com>`）。
- 终评 `runs_p13/final_gate.json`（`collect_gate_inputs.py` + `final_gate.py`）：
  **F1 未达、F2 未达、F3 未达（硬，如实）、F4 过、F5 过**（F5 全部完成判据 true，
  含 user_approval_before_merge=true、merged_to_main=true、merge_commit=c5938f1）。
- 收官评估 v3：**未达论文基线档**（全量 Obj 0.3333<0.42；DINOv3 0.6605≥0.65
  单边过、档线需双边）；三大发现与 Phase 14 建议（实体层方法差距第一杠杆）见
  `docs/phase13/closeout_assessment.md`。
- 推送：`git push origin main` 与 `git push origin phase13`（凭证取自项目内
  `user_access_methods.txt`，不落盘打印）；结果记入台账。
- 封存：Phase 13 终态 = F1/F2/F3 硬未达（如实）、F4/F5 过、未达论文基线档；C5
  3/5 里程碑与 DINOv3 0.6605 破 0.65 记录在案；冻结校验 ok（9 文件，5 amended）。
