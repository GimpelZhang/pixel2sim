# Phase 12 实验协议 v1（对齐 `~/robot/pixel2sim_phase12_plan.md` v2）

- **版本定义**：本文件为 **protocol v1**（对齐 Phase 12 计划 v2，2026-12-25）。
  阈值/聚合/分母/匹配集合/失败规则/调用计数以机读冻结文件
  **`configs/gate_p12.yaml`** 为准；终评脚本 `tools/phase12/final_gate.py`
  只读该文件；汇总 `tools/phase12/collect_gate_inputs.py`。
- 计划：`~/robot/pixel2sim_phase12_plan.md`（sha256
  `0963d7f79db667dd049165dbc243c52695ccf0261929893838a0c4472b926741`，mtime
  `2026-12-25 10:47:44 +0800`，size 20526 B；开工快照 `docs/phase12/p0_freeze.json`）。
- 运行基线：`main@f937b85`（Phase 11 合并并推送完成）；运行根
  `/mnt/E/pixel2sim/runs_p12/`；回归 `/mnt/E/pixel2sim/regression_p12/`。
- 前十阶段全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
  `deepseek-v4.1-flash`、GPU 串行+看门狗+续跑去重、预算熔断、两态判定、旧证据只读、
  GT 防泄漏、RGB-only、三列对照、仪器修正协议、防 trust-drop、防灌水、GT-free
  运行期、判据冻结、清洁双检、摆位三段归因）。Phase 8–11 封存判定不追溯改判。
- 本阶段新增/强化纪律：
  - **计划一致性义务（硬）**：开工快照（计划 hash/mtime）写入
    `docs/phase12/p0_freeze.json`；每任务交付附 conformance checklist
    （`docs/phase12/plan_conformance_checklist.md`）；偏差先声明后执行、终审前补齐
    或入偏差档案；门槛漂移只许从严。
  - **仪器稳定性规则**：Umeyama 冻结主仪器，本阶段零切换（证据归档入 F5①）。
  - **纹理纪律（硬）**：纹理=参数生成（木纹/图案由噪声/函数生成）；禁观测图输入
    纹理管线；`clean_render_audit` 三查断言（无图像文件资产 / 无观测哈希 /
    程序化参数来源记录）。
  - **先验纯度（硬）**：fixture_priors 区间修正来源限「公开规格 / 无 GT 匹配的跨对象
    测量统计 / 无监督测量分位数」；禁止用 GT 指标反馈调先验；修正前后对照+来源
    逐条披露。
  - **指标冻结（硬）**：分子/分母/聚合/匹配集合定义见 `gate_p12.yaml`；冻结匹配集合
    = P11 P0/P1 的 **57 对象 / 58 对**（`runs_p12/p0/matched_set_frozen.json`，文件
    sha256 `1db3d2a70c0d74e355d9252657db8a2079a3e9e2c9f702ac45160d1b39df5c41`；
    对象列表 sha256 `b7041019…`，对列表 sha256 `88494ff4…`）；全量分母 = 90 GT 对象 /
    134 GT 邻接对；assignment 变化（含 P11 P3→P12）出迁移矩阵。

## 1. 冻结基线（Phase 11 终值，唯一基线；commit `f937b85`）

| 指标 | Phase 12 基线 | 来源 run/口径 |
| :--- | ---: | :--- |
| Obj@25% | 0.3333 | `runs_p11/p1` placement_summary |
| Pair@10cm | 0.0475 | `runs_p11/p1` placement_summary |
| OCD | 86.34 cm | `runs_p11/p1`（F1 基线） |
| 测量残差份额（plan 公式） | 0.8396 | `runs_p11/p1/placement_residual_post.json`（legacy 均值范数 0.7868 并列披露） |
| 邻接对偏移中位 | 1.371 m | `runs_p11/p0/pair_offset_baseline.json`（58/134 匹配对） |
| Scene DINOv3（清洁） | 0.5848 | `runs_p11/p2` full 臂 |
| 合成域材质 ΔE | 29.55 | `runs_p11/p2` full 臂 |
| 固定分母覆盖 | 46.52% | `runs_p11/p2` full 臂 |
| 结构面积占比 | 1.3355 | `runs_p11/p2`（8/9 场景） |
| 真实域 YCB C5 | 1/5 | `runs_p11/p4` v7 |
| 真实域材质 ΔE | 26.98 | `runs_p11/p4` v7 |
| 真实域 lighting | 未过（000051 单场景 0.4122） | `runs_p11/p4` v7 |
| 规划稳定性 Jaccard（管线 / 裸） | 1.0 / 0.552（0.333–0.667） | `runs_p11/p4` v7 |
| range IoU | 0.1987（7 对象 11 关节） | `runs_p11/p5` |
| PartNet 抽样 | 12（pilot-500，非官方 77） | `runs_p11/p5` |

**非同集参考（不入同集比较）**：P11 P3（55 对象/52 对）Obj 0.3333、OCD 81.82 cm、
邻接中位 1.229 m。**P11 P3→P12 迁移矩阵**（`matched_set_frozen.json`）：P12 相对 P3
+2 对象（layout02 `stack_3`、layout03 `stack_2`）、+6 对，丢失 0。

仪器：`semantic_v2` 分配 + Umeyama 对齐（冻结沿用，零切换）。邻接对偏移定义：
已匹配 GT 邻接对（GT 中心水平距离 ≤1.5 m，两 GT 对象均被 semantic_v2 分配；误差 =
交付相对偏移与 GT 相对偏移之差的范数中位；未匹配对计入 Pair@10cm 失败、不计入中位
分母）；分母 = 冻结 58 对。

聚合：9 场景等权；placement 失败填 0.0；OCD 失败填 worst_observed；visual 用有效场景
等权。调用计数口径 = receipts（planner/judge/scorer 计入；embedding/感知推理不计）。

## 2. 判据（F1–F6，阈值逐条见 `configs/gate_p12.yaml`）

- **F1 测量主桶攻坚**：① 测量份额 ≤0.65（硬；`share=|meas|/(|meas|+|asm|)` 逐对象
  →场景均值→9 场景等权均值）；② Obj@25% ≥0.42（硬）/≥0.50（软）；③ OCD ≤55 cm（硬）
  /≤25（软）；④ **OBB 补课（硬）**：`obb_fit` 替代 AABB 百分位上线（验收=单测过 +
  对 Obj/Pair 的贡献表 + docstring 与实现一致）；另需残差前后对照、先验纯度来源披露、
  因果消融（prior_only / scale_only / both）。**F1 终值**：P2 OBB 接入后的 P1+P2
  管道（P1 消融与 P2 贡献表分别记录）。
- **F2 部件级几何与程序化纹理**：① 清洁 Scene DINOv3 ≥0.65（硬）；② 合成 ΔE ≤20
  （硬，P11 门槛回补不删弱）；③ ≥8/9 场景对象含 RSI 语义部件（硬）；④ 固定分母
  覆盖 ≥60%（硬；归属 P3 步骤 4，规则随表披露）；⑤ 纹理纪律断言（硬）：无图像文件
  资产 / 无观测哈希 / 程序化参数来源记录，9/9 过；清洁双检过；三因素归因表成文。
- **F3 布局优化 v2 与邻接补课**：① Pair@10cm ≥0.12（硬）；② 邻接对偏移中位
  ≤0.08 m **且较冻结基线 1.371 m 下降 ≥50%**（硬，同集 58 对）；③ 邻接/copypose
  完整实现（硬）：同类平铺/贴墙/贴台面规则化摆位上线 = 规则单测过 + 逐场景摆位日志
  + 与 P4 布局 v2 接口集成；④ 防取舍：Obj/OCD 不劣于 F1 终值；独立归因成文。
- **F4 真实域第六战**：① YCB 5 组 C5 ≥3/5（硬，阈值逐字不动）；② lighting 边界
  全场景过（硬，逐场景 all-pass：`rel ≤0.35 OR hist ≥0.60`）；③ 材质 ΔE ≤28（硬）；
  ④ 规划双列纪律：管线列 Jaccard ≥0.9、重复/堆叠新增=0（判据），裸 LLM 0.552
  （0.333–0.667）强制披露。诊断披露（非硬门禁）：executability、边界四维复测、HB 沿用。
- **F5 基准卫生**：① 仪器对照记录归档（Umeyama 保留，零切换）；② **PartNet 77
  基准（硬）**：论文基准 77 identities（SINGAPO 预处理版），清单文件+哈希+申请/响应
  记录，抽样 ≥10 对象确定性前缀 E.6 实测；不可得=未达如实（禁止回软）；保留 GT 资产
  vs 论文重建资产限定与 pilot-500 sha256 差异脚注（`284f0fe3…` vs `940b218c…`）；
  ③ **range_oven 异常闭环（硬）**：范围=layout08 `range_oven`（`runs_p9/p3` ledger
  sweep 1→7）；验收=根因 + 复现脚本 + 影响评估 + 修复或定性入档（定性须含「指标是否
  可信」判定）；若修复则 P12 重算 range IoU 并双列，不追溯改 P11。
- **F6 终评与收官评估 v2**：三列终表（P11→P12→论文锚点，同集+全量双列）、偏差债
  清偿对账表（§3.2 逐项勾销）、收官评估 v2（档线 = F1②≥0.42 且 F2①≥0.65；+ Phase 13
  建议）、验收报告、phase13_handoff、合并（D1 双跑+compare、清洁双检、冻结校验、
  一致性清单、用户批准）。

## 3. 检查点

- **CP0（2026-12-25 用户批准）**：① PartNet 77 基准获取许可；② 预算拆解确认（§9.1：
  典型 532 / 最坏 ≤1,500，receipts 口径）；③ 程序化纹理方案确认。
- **CP1（P1+P2+P3 后）**：主桶/OBB/部件纹理结果确认（P4/P5 前置），归 `p2s_design`。
- **CP2（P5 前）**：真实域参数确认，归 `p2s_design`。

## 4. 冻结文件清单（P0，`docs/phase12/p0_freeze.json`）

- `configs/gate_p12.yaml`
- `docs/phase12/protocol.md`（本文件）
- `docs/phase12/plan_conformance_checklist.md`
- `tools/phase12/final_gate.py`
- `tools/phase12/collect_gate_inputs.py`
- `tools/phase12/verify_freeze.py`
- `tools/phase12/p0_baseline.py`
- 单测：`tests/unit/metrics/test_phase12_gate.py`

## 5. 预算与熔断（`gate_p12.yaml::budget`）

| 项 | 典型 | 最坏 |
| :--- | ---: | ---: |
| YCB v8 | 332 | 700 |
| HB 对照 | 0 | 326 |
| PartNet/基准 | 0 | 0 |
| 备用 | 200 | 474 |
| **合计** | **532** | **≤1,500** |

熔断：修复轮 >3/场景或重跑 >1 批即停报量。逐批报账。

## 6. 执行与集成纪律

- 依赖：P0 → {P1, P2, P3, P6} 并行；{P1, P2} → {P4, P5}（P4/P5 不依赖 P3）；P7 最后。
- 集成：P1 与 P2 同改 `src/p2s/measurement/` → worktree 隔离；P3 跨 `dsl/`、`scene/`、
  `tools/phase9/` 独立 worktree；集成顺序 P1→P2→P3；合并后跑集成 D1 一次 + 终态 D1。
- 看门狗：长命令一律 `tools/watchdog/watchdog.py run`，会话状态 `state` 维护。
