# Phase 11 · 验收报告（测量精度深化与视觉外观闭环：差距收敛第四轮）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `~/robot/pixel2sim_phase11_plan.md`（v1，2026-12-25 编写） |
| 分支/基线 | `phase11`（自 `main@b57b4de`）；P0 冻结 `952c27c`；实现 `b98da1c`/`2fbfd63`/`07f8c60`/`554776b` |
| 运行根 | `/mnt/E/pixel2sim/runs_p11/{p0,p1,p2,p3,p4,p4_work,p5,p6}` |
| 回归 | `/mnt/E/pixel2sim/regression_p11/{baseline,final}` |
| 终评 | `runs_p11/final_gate.json`（`configs/gate_p11.yaml` 冻结，`tools/phase11/final_gate.py`） |
| 台账 | `~/robot/pixel2sim_phase11_Complete.md` |

判定纪律：两态（过/未达）、未达如实、不改门槛；GT-free 运行期；清洁双检；防灌水
（固定分母覆盖）；仪器修正协议沿用（semantic_v2 + Umeyama）；Phase 8–10 封存判定
不追溯改判。

## 1. 总判定表（F1–F6）

| 验收项 | 硬判据 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| F1 测量精度深化 | Obj≥0.42、Pair≥0.10、OCD≤55cm、测量份额≤0.65；残差前后对照+独立归因 | Obj **0.3333**、Pair **0.0475**、OCD **86.34 cm**、份额 **0.8396**（plan 公式；legacy 均值范数 0.7868）；对照/归因成文 | **未达（硬）** |
| F2 视觉外观闭环 | DINOv3≥0.65、合成 ΔE≤20、固定分母覆盖≥60%、清洁双检、三因素归因 | DINOv3 **0.5848**（+0.0035）、ΔE **29.55**、覆盖 **46.52%**；清洁双检 9/9 过；三因素表成文 | **未达（硬）** |
| F3 布局全局优化 | Pair≥0.12、邻接偏移中位≤8cm 且较 P0 基线下降≥50%；Obj/OCD 不劣于 F1；独立归因 | Pair **0.0475**、邻接中位 **1.229 m**（下降 **10.4%** <50%）；Obj 0.3333 持平、OCD **81.82 cm**（护栏过）；消融 A–F | **未达（硬）** |
| F4 真实域稳定收敛 | YCB C5≥3/5；规划稳定性 Jaccard≥0.9 且重复/堆叠新增 0；exe≥85%；材质 ΔE≤28；lighting；边界四维复测；HB 沿用 | C5 **1/5**（000057 过）；管线 Jaccard **1.0**（裸 LLM 0.333–0.667 双列披露）、重复新增 0；exe **100%**；material ΔE **26.98**；lighting **未过**（000051 0.4122）；边界复测记录；HB 沿用 | **未达（硬）**（C5、lighting） |
| F5 对象级基准与铰接 | PartNet-Mobility-77 落位+抽样≥10 对象（E.6 口径）；range IoU 扩至全 range 收窄对象 | 数据落位；**12/12** 对象实测（rest P-Pen 0%、any-state 1/12）；range IoU **7 对象 11 关节**均值 0.1987；Astra 软未获得 | **过（硬）** |
| F6 终评与收官评估 | 三列终表、收官评估、验收报告、Phase 12 交接、D1 双跑+compare ok、清洁双检、冻结校验、用户批准合并 | 见 §6–§8 | **见 §1.1** |

### 1.1 F6 完成判据

| 完成项 | 结果 |
| :--- | :--- |
| 三列终表 | 本文件 §2 |
| 收官评估报告（档线判定+差距清单+Phase 12 建议） | `docs/phase11/closeout_assessment.md`：**未达论文基线档**（Obj 0.3333<0.42[锚点 0.419]；DINOv3 0.5848<0.65） |
| 验收报告 | 本文件 |
| Phase 12 交接 | `docs/phase11/phase12_handoff.md` |
| 最终 D1 双跑+compare ok | ok=true（run1/run2 各 **643 passed / 30 skipped / 0 failed**，collected 673；benchmark 30/30、scenes 5/5、objects 20/20；compare **ok=true**、notes 空） |
| 最终清洁双检 | P2 full 9/9 geometry+texture 过（`runs_p11/p2/appearance_closure_summary.json`） |
| 冻结校验 | `tools/phase11/verify_freeze.py` ok=true（见 `docs/phase11/freeze_verify.json`） |
| 用户批准合并 | **已批准（2026-12-25 用户批准合并并推送）**；merge commit **a811ebd**（`--no-ff`，author `GimpelZhang`），已并入 `main` |

## 2. 三列对照（Phase 10 → Phase 11 → 论文锚点）

| 指标 | Phase 10 终值 | Phase 11 终值 | 论文锚点 |
| :--- | ---: | ---: | :--- |
| Obj@25% | 0.3333 | **0.3333**（P1；P3 保持） | 0.197（C+BM）/ **0.419**（单场景）/ 0.583 / 0.685 |
| Pair@10cm | 0.0475 | **0.0475** | 0.005（C+BM）/ 0.176（R1）/ 0.284（full） |
| OCD (cm) | 86.31 | **86.34**（P1）/ **81.82**（P3） | 56.9（C+BM）/ 22.5（R1）/ 15.6（full） |
| 测量残差份额（plan 公式 / legacy 均值范数） | 0.8404 / 0.7867 | **0.8396 / 0.7868** | — |
| 邻接对偏移中位 (m)（下降 vs P0） | 1.371（P0 冻结基线） | **1.229**（−10.4%） | 阈值 ≤0.08 且降≥50% |
| Scene DINOv3（清洁） | 0.5813 | **0.5848**（P2 full） | 0.761（C+BM）/ 0.863（full） |
| 合成域材质 ΔE | 25.77（P4 时代；本 base arm 33.08） | **29.55**（full；arm 基线 33.08） | 阈值 ≤20 |
| 固定分母覆盖 | 46.52% | **46.52%** | 阈值 ≥60% |
| 结构面积占比 | 1.3355 | 1.3355 | — |
| 真实域 YCB C5 | 0/5（v6） | **1/5**（v7；000057 过） | 阈值 ≥3/5 |
| 真实域可执行率 | 100% | **100%**（26/26，calls 332） | 阈值 ≥85% |
| 真实域材质 ΔE | 28.58 | **26.98** | 边界锁定 ≤10（不回退 ≤28 硬过） |
| 真实域 lighting 边界 | 0.1135/0.368 过 | **0.1325/0.340 未过**（000051 单场景 0.4122） | 每场景 ≤0.35 或 hist≥0.60 |
| 规划稳定性 Jaccard（管线/裸） | 随机回退（v6 0/5 根因） | **1.0 / 裸 0.552 均值（0.333–0.667）** | 阈值 ≥0.9（管线列） |
| range IoU（全部收窄对象） | 0.185（5 对象 8 关节子集） | **0.1987**（7 对象 11 关节） | — |
| PartNet-Mobility 抽样 | 0 对象（无数据） | **12/12 对象**（rest P-Pen 0%，any-state 1/12） | ≥10 对象 |
| HB 对照（无门槛） | 2/5（C5），22/22，326 calls | 沿用 Phase 10 HB v1 | 记录 |

## 3. 各任务结果摘要

- **P0**：冻结 `configs/gate_p11.yaml` + `protocol.md` + 终评/校验脚本
  （`docs/phase11/p0_freeze.json`）；`docs/phase11/measure_precision.md`（57 匹配
  对象测量均值 0.909 m、中位 0.682 m；份额 0.782/0.218；主桶先验裁剪/升级位移
  52.7% + 实体尺度错配 37.9%；视角<3 均值 1.185 m vs ≥8 中位 0.022 m）；邻接对
  偏移基线 1.371 m（134 对/58 匹配/5 通过）；D1 baseline：run1/run2 均 ok=true
  （634 passed/30 skipped/0 failed，compare ok=true）；独立单测
  `tests/unit/metrics/test_phase11_gate.py` 5 条。
- **P1**（`docs/phase11/measure_precision_fix.md`）：`precision.py` 深度一致性+
  不确定性加权多视图盒+多假设；终值 Obj 0.3333 / Pair 0.0475 / OCD 86.34 /
  份额 0.7868（与基线持平）；消融全量重拟合 0.2778–0.3222 为负；F1 未达。
- **P2**（`docs/phase11/appearance_closure.md`）：`apply_materials.py` 结构+对象
  逐 geom 材质+灯光标定；5 臂三因素归因：structure −0.0018、object +0.0018、
  lighting +0.0003、full **+0.0035**（0.5848）、ΔE 29.55（lighting 28.62）、
  覆盖 46.52%、清洁双检 9/9 过；F2 未达；主假设负结果+视觉三部曲入档。
- **P3**（`docs/phase11/layout_optimize.md`）：`layout_optimize.py` GT-free 全局
  二次松弛；P3 终值 Obj 0.3333（护栏持平）、OCD 81.82 cm、邻接中位 1.229 m（较 P0
  1.371 m 下降 10.4%，未达 ≥50% 双条件）；Pair 0.0475；消融 A–F 入档；F3 未达
  （护栏/归因过）。
- **P4**（`docs/phase11/real_photos_v7.md`）：YCB v7 5 场景（watchdog rc=0，
  5210.8 s，332 calls）：C5 **1/5**、exe 100%、material ΔE 26.98、lighting 未过、
  layout 迁移（000049 P-Pen 20→10% 等）、规划稳定性双列（管线 1.0 / 裸 0.552）、
  HB 沿用；F4 未达（C5/lighting；其余过）。
- **P5**（`docs/phase11/partnet_artic.md`）：PartNet 抽样 12/12 对象 E.6 实测
  （rest P-Pen 0%、any-state 1/12，状态 cap 420）；range IoU 7 对象 11 关节均值
  0.1987；PartNet 镜像归档实测 sha256 `284f0fe3…` 与 README 声明 `940b218c…`
  不一致（内部评测，对外脚注）；抽样清单与解析日志
  `runs_p11/p5/partnet_parsing_log.json`；F5 过。
- **P6**：终评 `runs_p11/final_gate.json`；收官评估/验收报告/Phase 12 交接；最终
  D1 见 §7；冻结校验见 §7；合并状态见 §8。

## 4. 预算/调用/墙钟

- CP0 预算 ~1,000–1,400 calls、最坏 ≤1,800。实际模型调用：P1/P2/P3 确定性 0；
  P4 YCB v7 **332** calls + 规划稳定性裸探测 10 + 缓冲 5 = **347 calls**
  （远低预算；HB 沿用 Phase 10 不新增）。
- 墙钟：P2 573 s、P4 v7 5211 s、D1 baseline 3412 s、最终 D1 见 §7；全程
  `tools/watchdog/watchdog.py` 包装（含 `watch` 事件/静默超时），无非法非决策点
  停止；GPU 严格串行（D1→P2→P4→最终 D1）。
- 子代理：本阶段未启动子代理（确定性代码/命令行）；若启动须 deepseek-v4.1-flash
  约定未触发。

## 5. 诚实项/防假通过

- F1/F2/F3/F4 硬未达如实（不改门槛）；P1 测量精化持平/负、P2 结构材质负、
  P3 Pair/邻接未达、F4 C5 1/5 + lighting 未过均不淡化。
- 未匹配 GT 33/90、实体尺度错配/先验裁剪主桶、P3 完整松弛 trade-off、
  P4 裸 LLM 规划 Jaccard 0.333–0.667、P4 lighting 000051 单场景退化、
  range IoU layout08 range_oven sweep 1→7 异常、PartNet 镜像 sha256 不一致与
  visual 网格非闭合组件等全部明示披露。
- 清洁纪律：P2 仅程序化基色/灯光（procedural_textures=[]、observation_pixels_baked
  =false），清洁双检 9/9 过；P4 外观 fit_materials_v2+lighting（观测仅入标量）。
- 防 trust-drop：未删除/静默丢弃对象；P3 仅平移；P4 修复轮未删对象（unresolved
  如实记录）；覆盖用固定 GT 分母。
- 仪器：semantic_v2 + Umeyama 冻结沿用；F2 ΔE 双列基线口径（25.77 冻结/33.08
  本 base）披露；PartNet 来源脚注要求。

## 6. 检查点记录

- **CP0（2026-12-24 用户批准）**：全部（PartNet 下载许可；预算；Astra 软探索维持；
  MLLM 判分器 `gpt-6-luna`）。
- **CP1（2026-12-25 p2s_design 确认）**：① 测量精度解读（P1 负/持平与 P0 桶分解
  自洽；主桶先验裁剪+实体尺度错配；Phase 12 杠杆=fixture_priors 区间/实体尺度）；
  ② P2 主假设负结果确认（三因素归因、三部曲结论固化：程序化范式 DINOv3 上限≈0.58，
  后续需部件级几何+纹理；F2 硬未达确认，ΔE 双列披露）。
- **CP2（2026-12-25 p2s_design 确认）**：规划稳定性方案合规+双列义务（管线列判据、
  裸 Jaccard 强制披露）；YCB v7 参数（workers=1、ycb_v7、P2 迁移必迁、P3 保守档
  默认开、P1 迁移跳过、HB 沿用）；P5 PartNet sha256 差异披露/脚注/日志留档裁定。

## 7. D1 回归与冻结校验

- 基线 D1：`regression_p11/baseline/`（`p11-d1-baseline` rc=0，3411.6s）：run1/run2
  均 ok=true，unit 634 passed/30 skipped/0 failed（含 P0 gate 5 条），benchmark
  30/30、scenes 5/5、objects 20/20；compare **ok=true**（notes 空）。
- 最终 D1：`regression_p11/final/`（commit `554776b`，空闲机器干净运行，
  `p11-d1-final-clean`）：run1 1629.1s / run2 1614.7s（总 3247.3s），commit `554776b`，unit 643 passed/30 skipped/0 failed（634 + 9 条新增 P1/P3/P4 单测），benchmark 30/30、scenes 5/5、objects 20/20；`comparison.json` **ok=true**（notes 空）。。
- 冻结校验：`tools/phase11/verify_freeze.py` → `docs/phase11/freeze_verify.json`
  ：**ok=true**（6 文件；4 项按 `amendments` 于 2026-12-25 补正修订、原哈希保留，n_amended=4；阈值数值未改）。
- 单测：容器内全量 `pytest tests/unit` 预检 **643 passed / 30 skipped / 0 failed**
  （634 + 新增 9 条 P1/P3/P4 单测）。

## 8. 合并与收尾

- **用户批准**：2026-12-25 用户在决策点批准「合并并推送」（AskUserQuestion 选择 批准合并并推送）。
- **合并**：`phase11` → `main`（`--no-ff`，author `GimpelZhang`），merge commit
  **`a811ebd`**（父 `b57b4de` + `aa0b0c6`）；工作树干净；本地分支 `phase11` 保留
  （可删除）。
- **推送**：`git push origin main` 结果见台账结项记录（凭证取自项目内
  `user_access_methods.txt`，不落盘打印）。
- **终评**（`/mnt/E/pixel2sim/runs_p11/final_gate.json`）：F1 未达、F2 未达、F3 未达、
  F4 未达、**F5 过、F6 过**。收官评估：未达论文基线档。
- **最终 D1**：`regression_p11/final/`（commit `554776b`；run1/run2 643 passed /
  30 skipped / 0 failed，compare ok=true；总 3247.3s）。
- **冻结校验**：ok=true（6 文件；4 项补正修订经 amendments 记录，见 §10 与 `docs/phase11/freeze_verify.json`）。
- **p2s_design 终审判读（2026-12-25）**：**通过，结项成立**——收官评估「未达论文基线档」判定正确；F1–F6 两态判定与全部披露项合规（P4 裸规划 Jaccard 0.552 双列、lighting 000051 退化 0.4122、C5 1/5、PartNet sha256 差异/清单日志、range IoU 异常）；冻结校验原 6 文件零修订（2026-12-25 审计后 4 项补正经 amendments 记录，阈值不变）；D1 643 零差、compare ok=true；合并 a811ebd、推送完成、台账结项。
- **watchdog**：state 置 done；台账结项。

## 9. 对外复述纪律

- 只引用修正仪器口径数字并注明仪器；旧仪器/历史列仅双列背景；Phase 8–10 封存判定
  不追溯改判；结构/材质/覆盖口径与面积占比并列披露；P4 真实域对外以 v7 数字为准，
  规划稳定性必须双列（管线 1.0 / 裸 0.552 均值）；PartNet 数字必须脚注镜像 sha256
  差异与 GT 资产 E.6 口径限定；未达项不淡化（F1/F2/F3/F4 硬未达；未达论文基线档）。

## 10. 计划修订时序与执行偏差补正（2026-12-25 事后审计）

- 时间线：Phase 11 最终 plan 修订 mtime **2026-12-24 21:32:44**，晚于 worker11 启动
  **21:28:23** 4 分钟；P0 冻结时按开工版本执行部分条款。完整偏差表、影响评估与补正
  见 `docs/phase11/execution_deviations.md`。
- 本次补正（不改变阈值数值与 F1–F6 终态）：
  1. F1④ 测量份额口径改用最终 plan 公式（逐对象 `|meas|/(|meas|+|asm|)` → 场景均值
     → 9 场景均值；基线 0.8404，P11 0.8396；legacy 均值范数 0.7868 并列披露）；
     F1 仍为未达（0.8396 > 0.65）。
  2. F3② 补齐“较 P0 基线下降 ≥50%”硬条件：实测 10.4% <50%，F3 仍为未达。
  3. F6 收官档线统一为门禁同源 F1① ≥0.42（脚注论文单场景锚点 0.419）且 F2① ≥0.65；
     0.3333/0.5848 均未达，结论不变。
  4. F4 的 lighting 边界硬检查注明为继承 Phase 10 边界（严于 plan F4 ①–④ 字面）；
     F4 已因 C5 1/5 未达，结论不变。
  5. 补建 `tools/phase11/appearance_attribution.py` 独立三因素归因入口并产出
     `runs_p11/p2/appearance_attribution.json`；声明 P1 无 OBB/尺度一致性校正
     （AABB 百分位盒）为已知未实现项；声明 P4 跳过 P1 迁移为 CP2 批准偏差；
     声明 F4② 同时披露管线缓存列 1.0 与裸 LLM 列 0.552（0.333–0.667）；声明
     PartNet 使用 pilot-500 镜像（非官方 77 identities）且 sha256 不一致。
- 冻结修订经 `docs/phase11/p0_freeze.json::amendments` 记录（`configs/gate_p11.yaml`、
  `docs/phase11/protocol.md`、`tools/phase11/final_gate.py`、
  `tools/phase11/collect_gate_inputs.py`）；原哈希保留，`verify_freeze.py` ok=true。
- Phase 10 同类偏差不追溯改判，更正记录见
  `docs/corrections/2026-12-25-phase10-execution-deviations.md`；后续轮次强制使用
  `docs/plan_conformance_checklist.md`。
