# Phase 13 实验协议 v1（对齐 `~/robot/pixel2sim_phase13_plan.md` v2）

- **版本定义**：本文件为 **protocol v1**（对齐 Phase 13 计划 v2，2026-12-26 / 快照 2026-12-25）。
  阈值/聚合/分母/匹配集合/失败规则/调用计数以机读冻结文件
  **`configs/gate_p13.yaml`** 为准；终评脚本 `tools/phase13/final_gate.py` 只读该文件；
  汇总 `tools/phase13/collect_gate_inputs.py`。
- 计划：`~/robot/pixel2sim_phase13_plan.md`（sha256
  `0104468a2c70fecaeab1f8bf1103ae143fae1be502dd04d1b7ae5e517c652720`，mtime
  `2026-12-25 18:09:58 +0800`，size 18640 B；开工快照 `docs/phase13/p0_freeze.json`）。
  注：计划在 worker 启动（18:04:56）后于 18:09:58 经设计侧修订（判定列规则、F1⑤
  OCD 双条件、F2 lighting 基线口径）；P0 冻结采用修订后版本，偏差已入档。
- 运行基线：`main@c220d29`（Phase 12 合并并推送完成）；运行根
  `/mnt/E/pixel2sim/runs_p13/`；回归 `/mnt/E/pixel2sim/regression_p13/`。
- 前十二阶段全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
  `deepseek-v4.1-flash`、GPU 串行+看门狗+续跑去重、预算熔断、两态判定、旧证据只读、
  GT 防泄漏、RGB-only、三列对照、仪器修正协议、防 trust-drop、防灌水、GT-free
  运行期、判据冻结、清洁审计、摆位三段归因）。Phase 8–12 封存判定不追溯改判。

## 1. 冻结基线（Phase 12 终值，唯一基线；commit `c220d29`）

| 指标 | Phase 13 基线（P12 终值） | 来源 run/口径 |
| :--- | ---: | :--- |
| Obj@25%（全量 / 同集） | 0.3333 / 0.5263（30/57；56 匹配） | `runs_p12/final_gate.json` F1；`runs_p12/p7/same_set_columns.json` |
| Pair@10cm（全量 / 同集） | 0.0576 / 0.1034（6/58） | 同上 |
| OCD (cm)（全量 / 同集） | 80.25 / 82.10 | 同上 |
| 测量残差份额（plan 公式 / legacy） | 0.8269 / 0.7702 | `runs_p12/final_gate.json` F1 |
| 邻接对偏移中位 | 1.290 m（56/58，较 1.371 降 5.95%） | `runs_p12/final_gate.json` F3 |
| Scene DINOv3（清洁） | 0.6108 | `runs_p12/final_gate.json` F2 |
| 合成域材质 ΔE | 30.28 | 同上 |
| 固定分母覆盖 | 47.58%（不含部件 46.52%） | 同上 |
| RSI 语义部件场景 | 9/9（199 部件） | 同上 |
| 真实域 YCB C5 | **0/5**（pre-OBB 1/5 双列披露） | `runs_p12/final_gate.json` F4 |
| 真实域 lighting | 全场景过（5/5 all-pass；P12 full 臂合成域 lighting 基线=未过） | 同上 |
| 真实域材质 ΔE | 35.77 | 同上 |
| 规划稳定性（管线 / 裸） | 1.0 / 0.352（0.25–0.50） | 同上 |
| 真实域可执行率 | 100%（27/27） | 同上 |

**判定列规则（P0 机读冻结，逐指标）**：**绝对门槛按全量分母列判定**（Obj/份额 = 90 GT
对象、Pair/邻接 = 134 GT 对，论文口径分母）；**同集冻结列**（P12 的 57 对象 / 58 对清单，
文件 sha256 `1db3d2a7…`，对象 sha256 `b7041019…`，对 sha256 `88494ff4…`）用于前后对照与
防回退判定（F1⑤ OCD 同集不劣于 80.25 等）；实体合并/分裂产生的新匹配集出入全部进迁移
矩阵；两列同表披露。覆盖分母 = **GT 组合体面积需求**
（`runs_p13/p0/gt_composites_frozen.json`，payload sha256 `95a845db…`；总需求
2041.21 m²）。

仪器：`semantic_v2` 分配 + Umeyama 对齐（冻结沿用，零切换；实现哈希
`runs_p13/p0/instrument_hash.json`，combined sha256 `5d4983dc…`）。邻接对偏移定义
沿用 Phase 12：已匹配 GT 邻接对（GT 中心水平距离 ≤1.5 m，两 GT 对象均被 semantic_v2
分配；误差 = 交付相对偏移与 GT 相对偏移之差的范数中位；未匹配对计入 Pair@10cm 失败、
不计入中位分母）；分母 = 冻结 58 对。

聚合：9 场景等权；placement 失败填 0.0；OCD 失败填 worst_observed；visual 用有效场景
等权。调用计数口径 = receipts（planner/judge/scorer 计入；embedding/感知推理不计）。

## 2. 判据（F1–F5，阈值逐条见 `configs/gate_p13.yaml`）

- **F1 实体级重建（Obj/覆盖/份额主桶 + 继承门槛）**：
  ① Obj@25% ≥0.42（硬；软 ≥0.50，全量列）；② 固定分母覆盖 ≥60%（硬）；③ 测量份额
  ≤0.65（硬，第三次挑战——新机制 = 实体合并/分裂语义分配层）；④ 继承不删弱：Pair@10cm
  ≥0.12、邻接对偏移中位 ≤8 cm 且较 1.371 降 ≥50%（硬双条件，全量列）；⑤ OCD 继承
  目标与防回退（硬双条件）：OCD ≤55 cm（全量列）且同集列不劣于 80.25 cm；⑥ 实体合并/
  分裂/语义分配上线 = 迁移矩阵 + 日志 + 归因表
  （硬）。目标-机制-预期贡献桥表 P0 预注册（`docs/phase13/bridge_table.md`，不降门槛）。
- **F2 材质先验与高频程序化（光度三约束）**：
  ① 清洁 Scene DINOv3 ≥0.65（硬）；② 合成 ΔE ≤20（硬）；③ 合成域 lighting 全场景过
  （硬；基线态 = P12 交付臂 lighting 全场景未过，本项含修复义务）；①②③ **同一交付臂**（禁跨臂拼数/择优混排）；④ 材质先验库（硬）：≥3 类别
  （木/石/织物）、每类 ≥20 公开样本、拟合参数 schema+哈希、留出验证（拟合-样本残差中位
  ≤0.15，P0 冻结）、交付臂使用证明；⑤ 清洁审计**纹理四查**（硬，P0 冻结字段与单测）：
  几何 / 纹理 / 生成输入白名单（类别/色参/种子）/ 参数哈希溯源，9/9 过；RSI 部件 9/9
  与覆盖不回退。
- **F3 真实域组合拳（第七战）**：
  ① YCB 5 组 C5 ≥3/5（硬，阈值逐字不动）——双基线净增益规则：冻结基线 0/5（OBB 后）
  与 pre-OBB 1/5 双列披露，达成 3/5 须在归因表区分「消除 OBB 负迁移」与「组合拳净
  增益」；② lighting 全场景过维持（硬）；③ 材质 ΔE ≤28（硬，不因 35.77 下调）；
  ④ 规划三列（硬）：管线 Jaccard ≥0.9、重复/堆叠 =0；**冷启动（缓存关闭）复跑结果
  与缓存命中率**强制披露；裸列 0.352（0.25–0.50）强制披露，禁止以管线列替代裸列；
  ⑤ **OBB 信任门控（硬）**：P0 冻结分域门控矩阵（指标/对照状态/容差/回退对象/日志
  schema/候选枚举），正负例单测（已知有害/有益 OBB 各 ≥2）；日志 100% 覆盖采纳候选。
  HB = carried reference（P12 HB v1，仅历史披露，不宣称同期控制）。
- **F4 感知天花板双臂（条件项，CP0③ 已批准）**：诊断实验完成并成文（硬）：场景集 =
  合成 9，固定感知版本号，复现臂 = VGGT-Ω + MoGe-3 冻结协议（论文可比数字），工程臂 =
  强感知**仅分栏披露**；归因结论按预注册判据（`docs/phase13/f4_prereg.md`）。
- **F5 终评与收官 v3**：三列终表（P12→P13→论文锚点，同集+全量）；收官评估 v3（论文
  基线档判定 = F1①≥0.42 且 F2①≥0.65）；验收报告；phase14_handoff；合并封存（D1 双跑
  + compare、清洁四查、**9 文件级冻结清单校验**（gate/协议/终评/采集/冻结校验/审计/
  单测/计划快照/仪器哈希）、一致性清单、用户批准合并）。

## 3. 检查点

- **CP0（2026-12-25 用户决定）**：① 公开纹理数据集获取许可（DTD/PolyHaven/ambientCG
  一类，落 `/mnt/E/pixel2sim/datasets/textures/`，来源清单+哈希）；② 预算（§9.1：典型
  832 / 最坏 ≤1,700，receipts 口径）；③ 感知双臂批准（F4 条件项）。
- **CP1（P1+P2 后）**：桥表 go/no-go、实体/材质结果确认（归 `p2s_design`，已确认：
  P1 护栏回退合规、F1⑥ split 未物化从严未达、同集-全量剪刀差入归因；P2 停止调优、
  combo 交付态、F2 硬未达如实、留出未过不降阈值）。
- **CP2（P3 前）**：真实域参数确认（归 `p2s_design`，已确认：v8 冻结缓存复用 + OBB
  门控 + trust-interval 碰撞求解 + balanced lighting + 冷启动 10 calls；C5 3/5 干净
  通过、F3③ 未达如实）。

## 4. 冻结文件清单（9 文件级，`docs/phase13/p0_freeze.json`）

| 类别 | 文件 |
| :--- | :--- |
| gate | `configs/gate_p13.yaml` |
| 协议 | `docs/phase13/protocol.md` |
| 终评 | `tools/phase13/final_gate.py` |
| 采集 | `tools/phase13/collect_gate_inputs.py` |
| 冻结校验 | `tools/phase13/verify_freeze.py` |
| 审计 | `tools/phase9/clean_render_audit.py`（四查升级） |
| 单测 | `tests/unit/metrics/test_phase13_gate.py` |
| 计划快照 | `tools/phase13/p0_freeze.py`（生成含 plan hash/mtime 的快照） |
| 仪器哈希 | `/mnt/E/pixel2sim/runs_p13/p0/instrument_hash.json` |

另：`docs/phase13/plan_conformance_checklist.md` 为模板与交付记录（修订走
`p0_freeze.json::amendments`）；P0 派生机读文件 `runs_p13/p0/{matched_set_frozen,
gt_composites_frozen,baseline,p0_baseline}.json`。

## 5. 预算与熔断（`gate_p13.yaml::budget`）

| 项 | 典型 | 最坏 |
| :--- | ---: | ---: |
| YCB v9 | 332 | 700 |
| 感知双臂（已批） | 300 | 700 |
| HB（carried reference） | 0 | 0 |
| 备用 | 200 | 300 |
| **合计** | **832** | **≤1,700** |

熔断：修复轮 >3/场景或重跑 >1 批即停报量。逐批报账。

## 6. 执行与集成纪律

- 依赖：P0 → {P1, P2, P3} 并行 → P4（已批）→ P5；worktree 隔离：
  P1 `scene/` + `measurement/`、P2 `appearance/` + `dsl/`、P3 `scene/` + `agents/` +
  `appearance/`；集成序 P1→P2→P3+集成 D1。
- 看门狗：长命令一律 `tools/watchdog/watchdog.py run`，会话状态 `state` 维护；
  子进程/子会话不得在非决策点停顿。
- 纹理口径 v2（硬）：来源白名单 = 程序化参数 / 公开纹理数据集拟合参数；公开图只进
  拟合器；生成输入白名单 = 类别/拟合色参/种子；禁目标观测图；审计四查见
  `docs/phase13/texture_audit_spec.md`。
- OBB 信任门控矩阵见 `docs/phase13/obb_gate_matrix.md`。
- 桥表见 `docs/phase13/bridge_table.md`；F4 预注册见 `docs/phase13/f4_prereg.md`。
