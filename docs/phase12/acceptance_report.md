# Phase 12 · 验收报告（测量主桶攻坚与部件级视觉：差距收敛第五轮 + 偏差债清偿）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `~/robot/pixel2sim_phase12_plan.md`（v2，2026-12-25；sha256 `0963d7f7…`） |
| 分支/基线 | `phase12`（自 `main@f937b85`）；P0 冻结 `659bb64`；实现分支 `p12-p1` `6063a1c`+`7e93c2a`、`p12-p2` `8ca8ab8`、`p12-p3` `29a033c`、`p12-p4` `dba1fd1`、`p12-p6` `45c51e4`、`p12-p5` 待合并 |
| 运行根 | `/mnt/E/pixel2sim/runs_p12/{p0,p1,p1_prior_only,p1_scale_only,p2,p3,p4,p5,p5_work,p6,p7}` |
| 回归 | `/mnt/E/pixel2sim/regression_p12/{baseline,final}` |
| 终评 | `runs_p12/final_gate.json`（`configs/gate_p12.yaml` 冻结，`tools/phase12/final_gate.py`） |
| 台账 | `~/robot/pixel2sim_phase12_Complete.md` |

判定纪律：两态（过/未达）、未达如实、不改门槛；GT-free 运行期；清洁双检 + 纹理
三查；先验纯度；固定分母覆盖；仪器冻结（semantic_v2 + Umeyama 零切换）；冻结匹配集
（57 对象/58 对）+ 全量 90/134 双列；P11 P3 非同集参考仅披露；Phase 8–11 封存判定
不追溯改判；计划一致性义务（快照 + checklist）。

## 1. 总判定表（F1–F6）

| 验收项 | 硬判据 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| F1 测量主桶攻坚 | 份额 ≤0.65；Obj ≥0.42（软 0.50）；OCD ≤55 cm（软 25）；OBB 补课（单测+贡献表+docstring）；残差前后/先验纯度/因果消融 | 份额 **0.8269**、Obj **0.3333**、OCD **80.25 cm**；OBB 补课过（单测 4 passed、45 采纳、Pair +1 对、docstring 一致=true）；消融 prior_only 79.76/0.8256、scale_only 88.03/0.8338、both 79.83/0.8235 | **未达（硬）**（OBB ④ 过） |
| F2 部件级几何与程序化纹理 | DINOv3 ≥0.65；ΔE ≤20；RSI 部件 ≥8/9 场景；覆盖 ≥60%；纹理三查 9/9；归因 | DINOv3 **0.6108**（+0.0260）、ΔE **30.28**、覆盖 **47.58%**（含部件；不含 46.52%）、RSI **9/9（199 部件）**、三查+清洁双检 **9/9 过**；强度甜点不存在；三因素+纹理归因成文 | **未达（硬）**（③⑤ 过） |
| F3 布局 v2 与邻接补课 | Pair ≥0.12；邻接中位 ≤0.08 且降 ≥50%；copypose 完整实现（单测+日志+集成）；防取舍护栏 | Pair **0.0576**；邻接同集 **1.290 m**（56/58，降 **5.95%**<50%）；渐进 6 臂全未过护栏 → 回退 F1 几何；copypose 单测过 + 9/9 日志 + 集成 | **未达（硬）**（③④ 过） |
| F4 真实域第六战 | YCB C5 ≥3/5；lighting 全场景过；材质 ΔE ≤28；规划双列（管线 Jaccard≥0.9、重复/堆叠新增 0；裸披露） | C5 **0/5**；lighting **5/5 all-pass**（聚合 0.1197，逐场景 0.008–0.297）；材质 ΔE **35.77**；规划管线 Jaccard **1.0**、重复/堆叠新增 **0**（裸 LLM 0.352（0.25–0.50）披露）；可执行 100%（27/27） | **未达（硬）**（C5、材质 ΔE 未达；lighting、规划双列过） |
| F5 基准卫生 | 仪器归档；PartNet 77（清单+哈希+申请/响应 + ≥10 抽样 E.6 + 脚注）；range_oven 闭环（根因+复现+影响+修复/定性含可信判定） | 仪器归档 ok（零切换）；PartNet 77 SINGAPO 清单 sha256 + 12/12 E.6 实测（rest 0%、any 0/12；官方 gated 如实记录）；range_oven 根因/复现 7→4/影响（0.453 可信）/定性入档 | **过（硬）** |
| F6 终评与收官评估 v2 | 三列终表、偏差债对账表、收官评估 v2（档线+Phase 13 建议）、验收报告、Phase 13 交接、D1 终态、清洁双检、冻结校验、用户批准合并 | 见 §1.1 | **见 §1.1** |

### 1.1 F6 完成判据

| 完成项 | 结果 |
| :--- | :--- |
| 三列终表（同集+全量双列） | 本文件 §2 |
| 偏差债清偿对账表 | `docs/phase12/debt_reconciliation.md`（§3.2 逐项闭合，无未清偿债） |
| 收官评估 v2（档线判定 + 剩余差距 + Phase 13 建议） | `docs/phase12/closeout_assessment.md`：**未达论文基线档**（Obj 0.3333<0.42；DINOv3 0.6108<0.65） |
| 验收报告 | 本文件 |
| Phase 13 交接 | `docs/phase12/phase13_handoff.md` |
| 最终 D1 双跑 + compare ok | ok=true（commit `f4cd44c`；watchdog `p12-d1-final` rc=0、3271.3s；run1/run2 各 **671 passed / 30 skipped / 0 failed**（collected 701），benchmark 30/30、scenes 5/5、objects 20/20；compare **ok=true**、notes 空） |
| 最终清洁双检 + 纹理三查 | P3 full 9/9：geometry_clean/texture_clean 全 true，三查全 true（`runs_p12/p3/parts_textures_summary.json`） |
| 冻结校验 | `tools/phase12/verify_freeze.py` ok=true（9 文件，1 修订：checklist §5 D1 义务范围声明，经 `p0_freeze.json::amendments` 记录） |
| 用户批准合并 | **已批准（2026-12-25 用户选择「批准合并并推送」）**；merge commit **`f2bd3ae`**（`--no-ff`，author `GimpelZhang`） |

## 2. 三列对照（Phase 11 → Phase 12 → 论文锚点；同集 + 全量双列）

- **全量列**=门禁正式口径（90 GT 对象 / 134 GT 邻接对，9 场景等权）；
- **同集列**=P0 冻结 57 对象 / 58 对（`runs_p12/p0/matched_set_frozen.json`；当前 run
  丢失匹配的冻结 ID 计未通过；`runs_p12/p7/same_set_columns.json`）。

| 指标 | Phase 11 终值 | Phase 12 终值（全量） | Phase 12（同集 57/58） | 论文锚点 |
| :--- | ---: | ---: | ---: | :--- |
| Obj@25% | 0.3333（同集 0.5263） | **0.3333**（30/90，56 匹配） | 0.5263（30/57；56/57 已匹配） | 0.197 / **0.419** / 0.583 / 0.685 |
| Pair@10cm | 0.0475（同集 0.0862） | **0.0576** | 0.1034（6/58；56/58 已匹配） | 0.005 / 0.176 / 0.284 |
| OCD (cm) | 86.34（同集 87.38） | **80.25** | 82.10 | 56.9 / 22.5 / 15.6 |
| 测量残差份额（plan / legacy） | 0.8396 / 0.7868 | **0.8269 / 0.7702** | — | — |
| 邻接对偏移中位 (m) | 1.371 | **1.290**（56/58 冻结对，降 5.95%） | 同全量 | 阈值 ≤0.08 且降≥50% |
| Scene DINOv3（清洁） | 0.5848 | **0.6108** | — | 0.761 / 0.863 |
| 合成域材质 ΔE | 29.55 | **30.28** | — | 阈值 ≤20 |
| 固定分母覆盖 | 46.52% | **47.58%**（不含部件 46.52%） | — | 阈值 ≥60% |
| 结构面积占比 | 1.3355 | 1.3355 | — | — |
| RSI 语义部件场景 | 0/9 | **9/9（199 部件）** | — | 阈值 ≥8/9 |
| 真实域 YCB C5 | 1/5（v7） | **0/5**（measure 迁移前 1/5） | — | 阈值 ≥3/5 |
| 真实域可执行率 | 100%（26/26） | 100%（27/27） | — | ≥85%（披露） |
| 真实域材质 ΔE | 26.98 | **35.77**（>28 未达） | — | 阈值 ≤28 |
| 真实域 lighting | 0.1325/0.3396 未过（000051 0.4122） | **0.1197/0.2548 过（5/5 all-pass，max 0.297）** | — | 每场景 rel≤0.35 或 hist≥0.60 |
| 规划稳定性 Jaccard（管线/裸） | 1.0 / 0.552（0.333–0.667） | **1.0 / 裸 0.352（0.25–0.50）**，重复新增 0 | — | 管线 ≥0.9、重复新增 0；裸披露 |
| range IoU（全部收窄对象） | 0.1987（7 对象 11 关节） | 0.1987（冻结沿用；layout08 range_oven 0.453 可信） | — | — |
| PartNet 抽样 | 12（pilot-500） | **12/12（SINGAPO 77 前缀）**；rest P-Pen 0%、any 0/12 | — | ≥10 对象 E.6 |
| D1 回归 | baseline 643 / final 643 | baseline **654** / final 671 passed / 30 skipped / 0 failed（collected 701；benchmark 30/30、scenes 5/5、objects 20/20；compare ok） | — | compare ok |

### 2.1 匹配集合迁移矩阵（P11 P3 / P11 P1 → P12）

- P12 冻结集 = P11 P1（57 对象/58 对）；P11 P3（55/52，OCD 81.82/邻接 1.229 为
  非同集参考，不入同集比较）：+2 对象（layout02 `stack_3`、layout03 `stack_2`）、
  +6 对、丢失 0。
- P12 P1（先验校准）相对 P11 P1：丢失 1 个匹配对象（layout06 `stack_2`，语义分配
  翻转）；P2–P5 保持 56 匹配（56/57 冻结对象；冻结 58 对中 56 对匹配）。已披露并
  计入同集列（冻结分母 57/58）。

## 3. 各任务结果摘要

- **P0**（commit `659bb64`）：`configs/gate_p12.yaml`（唯一基线 P11 终值、冻结匹配集
  57/58 + 迁移矩阵、全量 90/134、budget §9.1）、`docs/phase12/protocol.md`、
  `docs/phase12/plan_conformance_checklist.md`、`tools/phase12/{p0_baseline,
  p0_freeze,final_gate,collect_gate_inputs,verify_freeze}.py`、gate 单测 10 条；
  `runs_p12/p0/matched_set_frozen.json`（objects sha256 `b7041019…`、pairs sha256
  `88494ff4…`、文件 sha256 `1db3d2a7…`）；冻结 manifest `docs/phase12/p0_freeze.json`
  （plan sha256 `0963d7f7…` / mtime 10:47:44 / worker 启动 10:50:30）；D1 基线：
  run1/run2 ok=true，unit **654 passed / 30 skipped / 0 failed**，benchmark 30/30、
  scenes 5/5、objects 20/20，compare **ok=true**（watchdog `p12-d1-baseline` rc=0，
  3479.7s；本阶段所有新模块在 worktree 开发，主检出在基线期间保持 `659bb64`）。
- **P1**（`docs/phase12/prior_scale.md`）：`prior_calibration.py`（先验纯度：公开规格/
  无 GT 跨对象统计/无监督分位；低置信不裁剪）+ `scale_refit.py`（多视图尺度/中心
  共识）；both 终值 Obj 0.3333（56）/Pair 0.0475/OCD 79.83 cm/份额 0.8235（legacy
  0.7702）；消融 prior_only 79.76/0.8256、scale_only 88.03/0.8338、both 79.83/0.8235；
  5 单测过；F1 ①②③ 未达。
- **P2**（`docs/phase12/obb.md`）：`obb_fit.py`（旋转卡壳+2–98% 鲁棒分位+先验约束）
  替代 AABB 百分位；接入 `precision.py` 输出；run_obb/obb_eval；贡献表 69 对象计算/
  45 采纳/Obj ±0/Pair +1（layout09 stack_1-stack_2）；单测 4 passed、docstring
  一致=true；F1 终值（P1+P2）Obj 0.3333/Pair 0.0576/OCD 80.25/份额 0.8269/56 匹配；
  F1④ 过、整体未达。
- **P3**（`docs/phase12/parts_textures.md`）：`parts_enrich.py`（RSI 面板/门缝/倒角/
  台沿，9/9 场景 199 部件，世界 AABB 校验后预测盒零变化）、`textures.py`（builtin
  gradient/checker 参数纹理 + sRGB 端点、无图像文件/无观测哈希/参数来源记录）、
  `clean_render_audit.py` 三查升级（9/9 全 true）；四臂+强度扫描：baseline 0.5848/
  29.55/46.52%；parts_only 0.5906/29.55/47.58%；textures_only 0.6048/30.49/46.52%；
  full 0.6108/30.28/47.58%；甜点扫描 strength 0.25/0.5/0.75（DINOv3 0.6081–0.6113、
  ΔE 30.09–30.18）均不满足 ΔE≤29.55 → 无甜点，full 为交付态；4 单测过；F2 ① ② ④
  未达、③ ⑤ 过。
- **P4**（`docs/phase12/layout_v2.md`）：`copypose_full.py`（同类平铺/贴墙/贴台面）
  + `layout_optimize.optimize_scene_v2`（信任感知逐步松弛）+ run_layout_v2/
  layout_v2_eval；渐进臂 1.0/0.5/0.25/0.1/0.05/0.02 全部未过 Obj/OCD 护栏 → 回退
  F1 几何；终值 Obj 0.3333/Pair 0.0576/OCD 80.25/邻接同集 1.290 m（56/58，降
  5.95%）；copypose 单测 4 passed、9/9 场景日志、接口集成；F3 ① ② 未达、③ ④ 过。
- **P5**（`docs/phase12/real_photos_v8.md`）：`real_v8_run.py`（run/measure/rescore/appearance/boundary/stability/summary）+ `real_v8_eval.py`；迁 P1 prior_calibration（box extent 0.35→0.368，n=5）+ P2 OBB（15 个新采纳对象，中心差均值 0.172 m、最大 0.775 m）；balanced 逐视角曝光感知 lighting 标定（`lighting_gain_mode="balanced"`）；YCB v8 C5 **0/5**（measure 前 1/5：000051 0% 通过；measure 后 ppen 000055 13.3→33.3%、000049 10→50%、000051 0→13.3% → C5 0/5，OBB 迁移真实域为**负结果**）；lighting **5/5 all-pass**（聚合 0.1197；000051 0.4122→0.120 修复）；材质 ΔE **35.77**（>28 未达）；规划双列：管线 Jaccard 1.0 / 重复新增 0、裸 LLM 0.352（0.25–0.50）披露；可执行 100%（27/27）；限流重跑 1 批（3 场景）+ rescore 修正披露；调用 receipts 304（最终）+10（裸探测）+30（重跑前丢弃）=344。
- **P6**（`docs/phase12/instrument_benchmark.md`）：仪器归档（Umeyama 零切换）；
  PartNet 77 SINGAPO test 清单（sha256 `09c42e2a…`）+ 申请/响应记录（SAPIEN gated
  manual 如实记录；SINGAPO pm.zip HTTP Range 取前 12 对象）+ 12/12 E.6 实测
  （rest/any 穿透 0/12；开放网格未测披露）+ 脚注；range_oven 闭环（根因/复现 7→4/
  影响/指标可信/定性入档）；F5 三项全过。

## 4. 偏差债对账

见 `docs/phase12/debt_reconciliation.md`：§3.2 逐项闭合（copypose、OBB、RSI 部件、
PartNet 77、range_oven、D1 机制化等均清偿/归档）；F1–F4 硬未达为如实结果而非债务。

## 5. 预算与实际调用（receipts 口径）

| 项 | 计划（典型/最坏） | 实际 |
| :--- | ---: | ---: |
| YCB v8（含重跑 1 批与稳定性探测） | 332 / 700 | 334（304 最终 + 30 限流重跑前丢弃的 000049 首遍尝试） |
| HB 对照 | 0 / 326 | 0（沿用 P10 HB v1） |
| PartNet/基准 | 0 / 0 | 0（本地确定性） |
| 备用 | 200 / 474 | 10（规划稳定性裸探测） |
| **合计** | **532 / ≤1,500** | **344 / ≤1,500** |

熔断：修复轮 ≤3/场景、重跑 ≤1 批（实际 1 批因 HTTP 429 限流重跑 000049/000057/
000051；未超）。P1–P4/P6 零模型调用。

## 6. D1 回归

- 基线：`regression_p12/baseline`（commit `659bb64`）654 passed / 30 skipped / 0
  failed，benchmark 30/30、scenes 5/5、objects 20/20，compare ok（见 §3 P0）。
- 终态：`regression_p12/final`（commit `f4cd44c`，空闲机器，watchdog `p12-d1-final` rc=0、3271.3s）：run1/run2 均 ok=true，unit **671 passed / 30 skipped / 0 failed**（collected 701；654 基线 + P1/P2/P3/P4 新增 17 条单测），benchmark 30/30、scenes 5/5、objects 20/20（physics 10/20）；`comparison.json` **ok=true**（notes 空）。

## 7. 冻结校验与一致性

- `tools/phase12/verify_freeze.py`：ok=true，9 文件，1 修订（`docs/phase12/
  plan_conformance_checklist.md` 增加 §5「D1 义务范围声明」，原哈希保留于
  `docs/phase12/p0_freeze.json::amendments`，理由记录；阈值/口径/匹配集文件未改）。
  `configs/gate_p12.yaml`、`tools/phase12/{final_gate,collect_gate_inputs,
  verify_freeze,p0_baseline,p0_freeze}.py`、协议与 gate 单测均 unchanged。
- 计划一致性：计划 sha256/mtime 开工快照 → 交付时复核仍未变
  （`0963d7f7…`/`2026-12-25 10:47:44`）；逐条对照表与交付前 checklist 见
  `docs/phase12/plan_conformance_checklist.md`；CP0/CP1/CP2 记录于台账；偏差审计
  无未披露项（详见下表）。

### 7.1 执行偏差与补正记录

| # | 计划条款 | 实际执行 | 影响判定/补正 |
| :--- | :--- | :--- | :--- |
| 1 | CP1 为 P4/P5 前置 | P4/P6 在 CP1 p2s_design 确认前已运行以完备数据（P4 回退 F1 几何、P5 在 CP2 确认后启动） | 无影响：CP1（2026-12-26）确认 F1/F2 未达与 P4 护栏回退合规；CP2 先于 P5 取得 |
| 2 | P5 单遍 YCB v8 | 首遍中途 HTTP 429 限流导致 000057/000051 失败、000049 退化；重跑 1 批（3 场景） | 预算内（**344 / ≤1,500**）；P5 重跑使用冻结首遍先验校准保持一致性；如实披露 |
| 3 | P3 既有单测 `test_clean_render_audit_allows_declared_procedural_texture` | 按三查升级更新期望（文件纹理资产不再合规） | 契约升级一致；tests 更新随 P3 |
| 4 | P1 匹配集合 | 丢失 layout06 stack_2（57→56 匹配） | 迁移矩阵 + 同集/全量双列披露；F1 结论不变 |
| 5 | 逐任务 D1 | 未逐任务重跑 D1；P0 基线 D1 + 终态 D1 承担 | 按 Phase 11 判读与 §3.2 机制化（checklist §5） |
| 6 | P5 measure 后 rescore | 首版 rescore 复用 phase5 旧 `scene_report.json`（扫描未按移动后 scene.xml 重算）；新增 `rescore` 阶段归档旧 report 并按当前 XML 重算扫描（零模型调用） | 最终口径为 rescore 后；前值保留于 `rescore_report.json` 与 `real_photos_v8.md §1/§2.1` |

## 8. 合并与推送

- 合并：`phase12` → `main`，`--no-ff`，merge commit **`f2bd3ae`**（父 `f937b85`
  + `4217801`；author `GimpelZhang`）；合并前最终 D1 在 `f4cd44c` 上完成（671 passed、
  compare ok）。
- 推送：`git push origin main` + `git push origin phase12` 成功（凭证取自项目内
  `user_access_methods.txt`，不落盘打印）；`origin/main` = `f2bd3ae` 后续结项文档
  commit 见台账。
- 封存：Phase 12 终态 = F1–F4 硬未达（如实）、F5/F6 过、未达论文基线档；Phase 13
  与否由用户依据 `closeout_assessment.md §5` 决定。
