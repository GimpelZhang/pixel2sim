# Phase 14 · 验收报告（实体覆盖攻坚与档线冲刺：差距收敛第七轮；C5 八战 5/5 全胜）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `~/robot/pixel2sim_phase14_plan.md`（v1，sha256 `5ace719afe37c1ca4b84f5faed267178ca23838df099c509f6b776fbc128896e`，mtime `2026-12-25 21:42:46 +0800`，size 16581 B） |
| 分支/基线 | `phase14`（自 `main@3e722ed`）；P0 冻结 `58c2236`；P1/P2 `1375125`；P3/P4 `e014033`；CP1 记录 `fbce75f` |
| 运行根 | `/mnt/E/pixel2sim/runs_p14/{p0,p1,p2,p3,p3_work,p4,p5}` |
| 回归 | `/mnt/E/pixel2sim/regression_p14/{baseline,final}` |
| 终评 | `runs_p14/final_gate.json`（`configs/gate_p14.yaml` 冻结，`tools/phase14/final_gate.py`） |
| 台账 | `~/robot/pixel2sim_phase14_Complete.md` |

判定纪律：两态、未达如实、不改门槛；GT-free 运行期（GT 仅评估侧，未喂给规划器）；
纹理口径 v2 + 四查；OBB 信任门控矩阵；光度同臂（禁跨臂拼数）；规划三列；冻结仪器
`semantic_v2` + Umeyama 零切换；绝对门槛全量列 + 同集冻结列防回退并双列披露；
覆盖分母 = GT 组合体面积需求（`gt_composites_frozen.json`，2041.21 m²，post-P13
清单复核一致）；方法臂同感知/同输入/同仪器（oracle 仅参照）；计划一致性义务
（快照 + checklist + CP1/CP2 `p2s_design` 确认）。

## 1. 总判定表（F1–F5）

| 验收项 | 硬判据 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| F1 实体覆盖攻坚 | ① 全量 Obj ≥0.42（软 0.50）；② 覆盖 ≥60%；③ 份额 ≤0.65；④ 90 GT 未匹配分解闭环；⑤ split 物化 ≥3/5；⑥ Pair ≥0.12、邻接 ≤8cm 且降≥50% | 全量 Obj **0.3333**（同集 0.5263）、覆盖 **47.83%**（不含部件 46.84%）、份额 **0.8263**、Pair **0.0576**、邻接 **1.290 m**；④ 90 GT 逐对象分解（wrong_assignment 56 = 占用 30 + 中心 26；unmeasured 2；unplanned 2；unassigned 0）+迁移矩阵；⑤ **已物化 5/5**（12 闭合子网格、场景集成、单测+日志）/ **已采纳 0**（护栏拒 split 臂 Pair 0.0576→0.0475）；merge_refine 采纳（OCD 79.95）；adjacency 回退 | **未达（硬）**（①②③⑥ 未达；④⑤ 与上线项过） |
| F2 光度三约束收口 | 同臂：① 清洁 DINOv3 ≥0.65；② 合成 ΔE ≤20；③ 合成 lighting 全场景过；④ 先验库留出 ≤0.15/schema/哈希/使用证明；⑤ 四查 9/9 + RSI 9/9 + 覆盖不回退 | 交付臂 `sweep_it3`（同臂，CP1 有界强度扫掠 3 轮；无三约束交集 → STOP）：DINOv3 **0.6585**、ΔE **24.30**、lighting **9/9 过**；先验库 v2 留出 **0.209/0.225/0.473 >0.15**（schema/哈希/使用证明齐备）；四查 9/9；RSI 9/9；覆盖 47.58%（相对冻结基线 47.825% 非回退项未过，口径披露） | **未达（硬）**（①③ 过；②④ 未达；⑤ 四查/RSI 过，覆盖冻结口径项未过披露） |
| F3 真实域巩固 v10 | ① C5 ≥4/5；② lighting 5/5；③ ΔE ≤28；④ 规划三列纪律；⑤ OBB 门控矩阵+P1 迁入记录 | ① **C5 5/5**（000050/000055/000049/000057/000051；相对冻结基线 3/5 净增益 +2；精确几何碰撞求解修复 000055 3 步/000057 1 步）；② lighting **5/5 all-pass（0.1142）**；③ ΔE **34.85**（>28）；④ 管线 1.0/命中 1.0/0 calls、冷启动 0.4833（10 calls）、裸 0.352 披露、重复 0；⑤ 门控沿用（单测 11 passed、覆盖 1.0）；P1 迁入 0 位移披露 | **未达（硬）**（①②④⑤ 过；③ 未达） |
| F4 方法臂验证 | 同感知/输入/仪器组合臂全量 Obj 净增益 ≥+0.05 | 复现臂 0.3333 / 组合臂 0.3333，净增益 **0.0000 < +0.05**（oracle 参照 +0.0444 不入判据）；`method_gain_unmet` | **未达（硬）** |
| F5 终评与收官 v4 | 三列终表、收官评估 v4、验收报告、phase15_handoff、最终 D1 双跑 compare ok、清洁四查、9 文件冻结校验、一致性清单、用户批准合并 | 见 §1.1 | **见 §1.1** |

### 1.1 F5 完成判据

| 完成项 | 结果 |
| :--- | :--- |
| 三列终表（P13→P14→论文锚点；同集+全量） | 本文件 §2 + `runs_p14/p5/same_set_columns.json` |
| 收官评估 v4（档线 = F1①≥0.42 且 DINOv3≥0.65） | `docs/phase14/closeout_assessment.md`：**未达论文基线档——DINOv3 已过（0.6585≥0.65），档线只差 Obj（0.3333<0.42，差 0.087）** |
| 验收报告 | 本文件 |
| Phase 15 交接 | `docs/phase14/phase15_handoff.md` |
| 最终 D1 双跑 + compare ok | **ok=true**（commit `9f7add6`；空闲机器；watchdog `p14-d1-final2` rc=0、3604.1 s）：run1/run2 各 **731 passed / 30 skipped / 0 failed**（collected 761），benchmark 30/30、scenes 5/5、objects 20/20（physics 10/20），compare **ok=true**（notes 空） |
| 清洁四查（交付臂 9/9） | `runs_p14/p2/texture_prior_summary.json`：four_check_passed=true，pass_scenes 9/9 |
| 9 文件冻结校验 | `tools/phase14/verify_freeze.py` ok（9 文件；amended 0） |
| 一致性清单 | `docs/phase14/plan_conformance_checklist.md` |
| 用户批准合并 | **已批准（2026-12-25 AskUserQuestion 选择「批准合并并推送」）**；merge commit **`8814a85`**（`--no-ff`，author `GimpelZhang`）；终评 F5 PASS（F1–F4 未达如实、F5 过） |

## 2. 三列对照（Phase 13 → Phase 14 → 论文锚点；同集 + 全量双列）

- **全量列** = 绝对门槛判定列（90 GT 对象 / 134 GT 邻接对，9 场景等权）。
- **同集列** = P0 冻结 57 对象 / 58 对（与 P12/P13 相同）；前后对照与防回退列。

| 指标 | Phase 13 终值（全量 / 同集） | Phase 14 终值（全量） | Phase 14（同集 57/58） | 论文锚点 |
| :--- | ---: | ---: | ---: | :--- |
| Obj@25% | 0.3333 / 0.5263 | **0.3333**（30/90） | 0.5263（30/57） | 0.197 / **0.419** / 0.583 / 0.685 |
| Pair@10cm | 0.0576 / 0.1034 | **0.0576** | 0.1034（6/58） | 0.005 / 0.176 / 0.284 |
| OCD (cm) | 80.25 / 82.10 | **79.95** | 82.10 | 56.9 / 22.5 / 15.6 |
| 测量残差份额 | 0.8269 | **0.8263** | — | — |
| 邻接对偏移中位 (m) | 1.290 | **1.290** | 1.290 | 阈值 ≤0.08 |
| Scene DINOv3 | 0.6605 | **0.6585**（交付臂 sweep_it3） | — | 0.761 / 0.863 |
| 合成 ΔE / lighting | 30.03 / 5/9 | **24.30 / 9/9 过** | — | ≤20 / 全过 |
| 固定分母覆盖 | 47.83% / 47.58%（F2 臂） | **47.83%**（F2 臂 47.58%） | — | ≥60% |
| 真实域 YCB C5 | 3/5 | **5/5** | — | ≥3/5 |
| 真实域 lighting | 5/5 all-pass | **5/5 all-pass（0.1142）** | — | all-pass |
| 真实域材质 ΔE | 36.95 | **34.85** | — | ≤28 |
| 规划三列（管线/冷启动/裸） | 1.0 / 0.469 / 0.352 | **1.0 / 0.4833 / 0.352（披露）** | — | 管线 ≥0.9、重复 0；裸披露 |
| 真实域可执行率 | 100% | **100%（27/27）** | — | ≥85% |
| 方法臂净增益（全量 Obj） | —（oracle 上界 +0.0444 参照） | **0.0000**（0.3333 vs 0.3333） | — | 阈值 ≥+0.05 |
| 实体分裂物化/采纳 | 0/5 提案 | **已物化 5/5 / 已采纳 0** | — | ≥3/5 |
| 先验库留出残差中位 | 0.40–0.69 | **0.209–0.473**（wood 0.209/stone 0.225/fabric 0.473） | — | ≤0.15 |
| D1 回归 | baseline 685 / final 713 | baseline **724** / final **731**（+7：P1 4 + P3 3） | — | compare ok |

## 3. 四大发现（收官核心结论）

1. **C5 八战 5/5 全胜（机制定案：精确几何碰撞求解 + OBB 门控）**：`solve_scene_distance`
   以精确 `mj_geomDistance` 全体物体对最小距离为目标，在冻结信任区间内逐轴有界
   搜索：000055 3 步（2→0 穿透对）、000057 1 步（1→0）；重扫 ppen 均 0、maxpen 0、
   交互过；相对 P13 冻结基线 3/5 净增益 +2；其余三场景维持。lighting 5/5 all-pass、
   scale/domain 过；材质 ΔE 34.85 >28 未达（色度护栏采纳 2/5 仅 −2.10）。
2. **光度三约束前沿无可达交集（DINOv3 × ΔE × lighting）**：逐场景光度标定把
   lighting 5/9→9/9、ΔE 30.05→24.30；CP1 有界强度扫掠（0/1/2/3/5 轮）：lighting
   要求 ≥1 轮，DINOv3 1–3 轮保持 ≥0.65（交付臂 sweep_it3 **0.6585**/ΔE 24.30/
   lighting 9/9），5 轮跌至 0.6489，ΔE 地板 ~24.3 >20；先验库留出修正后
   0.209–0.473 仍 >0.15；无三约束同臂臂 → STOP 如实入档。
3. **F1 主桶 = wrong_assignment 56/90；实体层轻量机制净增益 0**：90 GT 分解
   （passed 30 / 占用 30 / 中心超差 26 / 未测量 2 / 未规划 2 / 未分配 0）；5/5 分裂
   物化（已物化未采纳；护栏拒 Pair 0.0576→0.0475）、merge_refine 仅 OCD −0.31 cm、
   邻接模型退化；F4 方法臂净增益 0.0000 < +0.05（未超 oracle 参照 +0.0444）→ 方法
   杠杆定量不足；需对象级重作者/测量底座或分配重设计。
4. **五天花板谱系与跨臂基线口径教训**：① 编排 → ② 模型 critic → ③ 外观程序化
   原语 DINOv3≈0.58 → ④ 感知 oracle 上界 +0.0444 Obj → ⑤ 程序化纹理+光度标定
   ΔE 地板 ≈24.3（本阶段有界扫掠）；范式内无可达交集，增量须新范式；**档线只差
   Obj 一项、主桶 wrong_assignment 56/90**。另：gate_p14 F2 覆盖基线冻结为 P1 臂
   终值 47.825%，而 F2 臂基线 47.580857%；CP1 裁定保持冻结（改低即放宽）并按
   非回退项未过披露；教训：跨臂基线不得混用，冻结时须逐臂标定。

## 4. 各任务结果摘要

- **P0**（commit `58c2236`）：`configs/gate_p14.yaml`、`docs/phase14/{protocol,
  bridge_table,f4_prereg,plan_conformance_checklist,p0_freeze,freeze_verify}.md/json`、
  `tools/phase14/{p0_baseline,p0_freeze,verify_freeze,final_gate,collect_gate_inputs,
  closeout,gt_unmatched_audit}.py`、gate 单测 11 passed；`runs_p14/p0` 冻结产物
  （同集 57/58、组合体 2041.21 m²、仪器 `5d4983dc…`、基线、GT 分解基线）；9 文件
  freeze verify ok。D1 基线（worktree `58c2236`、`p14-d1-baseline` rc=0、3726.2 s）：
  run1/run2 724 passed/30 skipped/0 failed（collected 754），benchmark 30/30、
  scenes 5/5、objects 20/20，compare ok=true（`docs/phase14/p0_d1.md`）。
- **P1**（commit `1375125`；`docs/phase14/entity_coverage.md`）：`entity_split.py`
  （精确平面裁剪+封盖、per-shell 闭合、5/5 物化 12 子网格）、`entity_merge.py`
  （护栏 max_shift 0.25m）、`entity_adjacency.py`（4 规则+消融）、
  `plan_completeness.py` + `PLAN_PROMPT` 通用清单、`tools/phase14/entity_eval.py`、
  `gt_unmatched_audit.py`；单测 4 passed（+ phase13 entity 7 + gate 11）。交付臂 combination（仅
  merge_refine）：0.3333/0.5263/0.0576/79.95/47.83%/0.8263/1.290；F1 硬未达
  （①②③⑥ 未达；④⑤ 与上线项过）。
- **P2**（`docs/phase14/photometric.md`）：+62 CC0 样本（≤72）、texture_prior v2
  exemplar-subclass、`photometric_calib.py`（逐场景 5 轮色参+照明拟合、确定性）、
  `tools/phase14/{fetch_texture_dataset_v14,texture_prior_eval,texture_v2_eval}.py`；
  交付臂 sweep_it3（CP1 有界强度扫掠）：DINOv3 0.6585、ΔE 24.30、lighting 9/9、
  四查 9/9、RSI 9/9；留出 0.209–0.473 >0.15；F2 硬未达（①③ 过；②④ 未达；⑤ 覆盖
  冻结口径项未过披露）；扫掠前沿见 photometric.md。
- **P3**（commit `e014033`；`docs/phase14/real_photos_v10.md`）：
  `collision_solve.solve_scene_distance` + `solve_translations_lp`、
  `tools/phase14/{real_v10_run,real_v10_eval}.py`、单测 3 passed；C5 5/5（+2）、
  lighting 5/5 all-pass、ΔE 34.85 未达、规划三列 1.0/0.4833/0.352、OBB 沿用；
  F3 硬未达（③ 未达）。
- **P4**（`docs/phase14/method_arm.md`）：`tools/phase14/method_arm_eval.py`；复现
  0.3333 vs 组合 0.3333，净增益 0.0000 < +0.05；F4 硬未达。
- **P5**：`tools/phase14/{same_set_eval,closeout}.py`、三列终表、收官评估 v4、
  验收报告、phase15_handoff、最终 D1、冻结校验、一致性清单、用户批准合并。

## 5. 预算与实际调用（receipts 口径）

| 项 | 计划（典型/最坏） | 实际 |
| :--- | ---: | ---: |
| YCB v10 | 332 / 700 | 0（复用 v9 缓存）+ 冷启动探测 10 |
| 规划补全（P1） | 20 / 60 | 0（证据审计+通用清单上线；候选未 authoring） |
| 纹理样本扩充（CP0 批准可选项） | 0 / 0（≤72 张、无模型调用） | +62 样本 / 0 calls |
| 备用 | 200 / 240 | — |
| **合计** | **552 / ≤1,000** | **10 receipts**（未触熔断：修复轮 1/场景、重跑 0） |

## 6. D1 回归与冻结校验

- **基线 D1**（`regression_p14/baseline`，commit `58c2236`，watchdog
  `p14-d1-baseline` rc=0、3726.2 s）：run1/run2 ok=true，unit **724 passed / 30
  skipped / 0 failed**（collected 754；713 + P0 gate 11），benchmark 30/30、
  scenes 5/5、objects 20/20（physics 10/20），compare **ok=true**。
- **最终 D1**（`regression_p14/final`，watchdog `p14-d1-final`）：**待填入**。
- **冻结校验**（`tools/phase14/verify_freeze.py`）：ok=true，9 文件，0 amended。

## 7. 执行偏差与补正记录

| # | 计划条款 | 实际执行 | 影响判定/补正 |
| :--- | :--- | :--- | :--- |
| 1 | P1 分裂物化 ≥3/5 | 5/5 几何物化（12 闭合子网格）；交付臂护栏拒 split 采纳（Pair 0.0576→0.0475） | CP1 判读：已物化未采纳分列；F1⑤ 过（物化），交付指标不受益；Rail 合规 |
| 2 | P1 规划完整性（图像证据+先验） | 证据完备性审计 9/9 场景 + PLAN_PROMPT 通用清单；0 规划补全调用（候选含 coffee_machine 待授权 authoring） | 零调用披露；未喂 GT |
| 3 | P2 先验拟合质量修正 ≤0.15 | v2 exemplar-subclass + 扩样 +62：残差 0.209/0.225/0.473 | 仍 >0.15，F2④ 未达如实；不降阈值 |
| 4 | P2 同臂三约束 | CP1 批准一次有界强度扫掠（0/1/2/3/5 轮）；交付臂 sweep_it3：DINO 0.6585 / ΔE 24.30 / lighting 9/9；无可达交集 → STOP；无跨臂拼数 | F2 ①②③: ①③ 过、②未达；④ 未达；⑤覆盖口径披露未过 → F2 硬未达 |
| 5 | F2 覆盖基线字段 | gate_p14 冻结 47.825%（P1 臂）vs F2 臂 47.58% | CP1 裁定保持冻结并披露（非回退项未过；F2 已硬未达） |
| 6 | P3 真实域修复（测量重查+碰撞求解参数） | 精确 `mj_geomDistance` 碰撞求解（冻结信任区间内，1 轮/场景）修 000055/000057；复用 v9 缓存 + 冷启动 10 calls | C5 5/5（+2）；F3③ ΔE 34.85 未达如实 |
| 7 | P3 材质 ΔE 修正 | 色度标定护栏采纳 000055/000051，其余回退；ΔE 36.95→34.85 | 未达 28 如实 |
| 8 | P4 方法臂 | 护栏采纳子集（merge_refine）；净增益 0.0000 | F4 未达如实（方法杠杆不足） |
| 9 | CP1/CP2 复核 | `p2s_design` 跨会话确认 2026-12-27（F1 判定、已物化未采纳分列、F2 有界扫掠、覆盖基线保持冻结、C5 5/5 与 F3 判定；终审定案五天花板谱系与「DINOv3 已过、档线只差 Obj」口径） | 判读入档 |
| 10 | 最终 D1 双跑 | 首跑与并发任务同机（commit `e014033`）因 `fit_program` 30s 墙钟预算漂移 compare 失败；空闲机器重跑（`9f7add6`，`p14-d1-final2`）compare ok=true | 非代码回归；记入 D1 纪律（空闲机器执行） |

## 8. 合并与推送

- 合并：`phase14` → `main`，`--no-ff`，merge commit **`8814a85`**（父 `3e722ed` +
  `c98d262`；author `GimpelZhang <zjunchuan@gmail.com>`）。
- 终评 `runs_p14/final_gate.json`（`collect_gate_inputs.py` + `final_gate.py`，closeout
  记录 user_approval_before_merge=true、merged_to_main=true、merge_commit=`8814a85`）：
  **F1 未达、F2 未达、F3 未达、F4 未达（硬，如实）、F5 过**（F5 全部完成判据 true）。
- 收官评估 v4：**未达论文基线档——DINOv3 已过（0.6585≥0.65），档线只差全量 Obj
  （0.3333<0.42，差 0.087）**；四大发现（C5 5/5 精确碰撞求解机制定案；光度三约束
  前沿无可达交集、ΔE 地板 ≈24.3 第五范式天花板；wrong_assignment 56/90 主桶、
  已物化未采纳、方法臂净增益 0；五天花板谱系与跨臂基线教训）见
  `docs/phase14/closeout_assessment.md`。
- 推送：`git push origin main` 与 `git push origin phase14`（凭证取自项目内
  `user_access_methods.txt`，不落盘打印）；结果记入台账。
- 封存：Phase 14 终态 = F1/F2/F3/F4 硬未达（如实）、F5 过、未达论文基线档；C5 5/5
  里程碑、lighting 9/9、DINOv3 0.6585 过档线单边、wrong_assignment 主桶入档；
  冻结校验 ok（9 文件，0 amended）。
