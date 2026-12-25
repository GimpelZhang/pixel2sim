# Phase 14 实验协议 v1（对齐 `~/robot/pixel2sim_phase14_plan.md`）

- **版本定义**：本文件为 **protocol v1**（对齐 Phase 14 计划，计划 sha256
  `5ace719afe37c1ca4b84f5faed267178ca23838df099c509f6b776fbc128896e`，size 16581 B，
  mtime `2026-12-25 21:42:46 +0800`；开工快照 `docs/phase14/p0_freeze.json`）。
  阈值/聚合/分母/匹配集合/失败规则/调用计数以机读冻结文件
  **`configs/gate_p14.yaml`** 为准；终评脚本 `tools/phase14/final_gate.py` 只读该文件；
  汇总 `tools/phase14/collect_gate_inputs.py`。
- 运行基线：`main@3e722ed`（Phase 13 合并并推送完成）；运行根
  `/mnt/E/pixel2sim/runs_p14/`；回归 `/mnt/E/pixel2sim/regression_p14/`。
- 前十三阶段全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、
  子代理 `deepseek-v4.1-flash`、GPU 串行+看门狗+续跑去重、预算熔断、两态判定、
  旧证据只读、GT 防泄漏、RGB-only、三列对照、仪器零切换、防 trust-drop、防灌水、
  GT-free 运行期、判据冻结、清洁审计四查、摆位三段归因、OBB 门控矩阵、光度同臂、
  纹理口径 v2、Phase 8–13 封存判定不追溯改判）。

## 1. 冻结基线（Phase 13 终值，唯一基线；commit `3e722ed`）

| 指标 | Phase 14 基线（P13 终值） | 来源 |
| :--- | ---: | :--- |
| Obj@25%（全量 / 同集） | 0.3333 / 0.5263（30/90；30/57） | `runs_p13/final_gate.json` F1 |
| Pair@10cm（全量 / 同集） | 0.0576 / 0.1034 | 同上 |
| OCD (cm)（全量 / 同集） | 80.25 / 82.10 | 同上 |
| 测量残差份额 | 0.8269 | 同上 |
| 邻接对偏移中位 | 1.290 m | 同上 |
| Scene DINOv3（清洁） | 0.6605 | 同上 F2 |
| 合成域材质 ΔE / lighting | 30.03 / 未全过（5/9 过） | 同上 F2 |
| 固定分母覆盖 | 47.83%（P13 entity_layer 臂；P12 口径 47.58% 并列披露） | 同上 F1 |
| 真实域 YCB C5 | 3/5 | 同上 F3 |
| 真实域材质 ΔE / lighting | 36.95 / 5/5 all-pass | 同上 F3 |
| 规划三列（管线 / 冷启动 / 裸） | 1.0 / 0.469 / 0.352（披露） | `runs_p13/p3` |
| oracle 感知上界臂 Obj | 0.3778（+0.0444，仅参照线） | `runs_p13/p4` |
| D1 回归 | 713 passed / 30 skipped / 0 failed | `regression_p13/final` |

**判定列规则**：绝对门槛按 **全量列** 判定（Obj/份额 = 90 GT 对象；Pair/邻接 = 134 GT
对）；**同集冻结列**（P12 的 57 对象 / 58 对，文件 sha256 `1db3d2a7…`）用于前后对照
与防回退并在同表双列披露。实体合并/分裂产生的新匹配集出入全部进迁移矩阵。覆盖分母
= **GT 组合体面积需求**（`runs_p14/p0/gt_composites_frozen.json`，payload sha256
`95a845db…`；总需求 2041.21 m²；post-P13 组合体清单复核，与 P13 相同）。

仪器：`semantic_v2` 分配 + Umeyama 对齐（零切换；实现 combined sha256 `5d4983dc…`）。
聚合：9 场景等权；placement 失败填 0.0；OCD 失败填 worst_observed；调用计数口径 =
receipts（planner/judge/scorer 计入；embedding/感知推理不计入）。

## 2. 判据（F1–F5，阈值逐条见 `configs/gate_p14.yaml`）

- **F1 实体覆盖攻坚（档线主战场）**：① 全量列 Obj@25% ≥0.42（硬；软 ≥0.50）；
  ② 固定分母覆盖 ≥60%（硬）；③ 测量份额 ≤0.65（硬）；④ GT 未匹配分解闭环（硬，纯评估
  侧）：90 GT 对象逐个归因（未规划/未测量/未分配/分配错误）+ 修复后迁移矩阵；
  ⑤ 实体分裂物化（硬，P13 F1⑥ 债）：5 个分裂提案中 ≥3 个几何物化并入场景（单测+日志）；
  ⑥ Pair@10cm ≥0.12 且邻接中位 ≤8 cm（硬，继承）。桥表见 `docs/phase14/bridge_table.md`。
- **F2 光度三约束收口**：**同一交付臂**同时满足：① 清洁 Scene DINOv3 ≥0.65（硬）；
  ② 合成 ΔE ≤20（硬）；③ 合成 lighting 全场景过（硬，基线 5/9）。另：材质先验库
  （≥3 类、每类 ≥20 样本、schema/参数哈希、留出残差中位 ≤0.15、交付臂使用证明、
  拟合质量修正记录）；清洁审计纹理四查 9/9；RSI 9/9 与覆盖不回退（≥47.83%）。
- **F3 真实域巩固与收口**：① YCB 5 组 C5 ≥4/5（硬；基线 3/5；目标场景 000055/000057，
  相对冻结基线归因表记录）；② lighting 5/5 维持（硬）；③ 材质 ΔE ≤28（硬，基线 36.95）；
  ④ 规划三列纪律延续（管线 Jaccard ≥0.9、重复/堆叠 0、冷启动复跑+缓存命中率+裸 0.352
  披露）；⑤ OBB 门控矩阵沿用（正负例单测）+ P1 实体改进迁入记录；HB carried reference。
- **F4 方法臂验证**：同感知同仪器下「分裂物化+合并精化+邻接模型」组合臂 vs 复现臂；
  判据 = 全量列 Obj 净增益 ≥ +0.05（硬）；oracle 上界（+0.0444）仅作参照线不进判据。
  预注册 `docs/phase14/f4_prereg.md`。
- **F5 终评与收官 v4**：三列终表（P13→P14→论文锚点，同集+全量双列）、收官评估 v4
  （档线判定只看 F1①≥0.42 且 DINOv3≥0.65，不得引入第二套标准）、验收报告、
  phase15_handoff、最终 D1 双跑+compare、清洁四查、9 文件冻结校验、一致性清单、
  用户批准合并。

## 3. 检查点

- **CP0（2026-12-25 用户决定）**：全部批准——预算 §9.1 典型 552 / 最坏 ≤1,000
  receipts；纹理库沿用 P13（样本扩充 ≤72 张 CC0 无模型调用为可选项，纹理口径 v2）；
  oracle 感知仅诊断不进判据。
- **CP1（P1+P2 后，归 `p2s_design`）**：GT 未匹配分解解读 + 分裂物化结果确认 +
  光度三约束结果确认。
- **CP2（P3 前，归 `p2s_design`）**：真实域参数确认。

## 4. 冻结文件清单（9 文件级，`docs/phase14/p0_freeze.json`）

| 类别 | 文件 |
| :--- | :--- |
| gate | `configs/gate_p14.yaml` |
| 协议 | `docs/phase14/protocol.md` |
| 终评 | `tools/phase14/final_gate.py` |
| 采集 | `tools/phase14/collect_gate_inputs.py` |
| 冻结校验 | `tools/phase14/verify_freeze.py` |
| 审计 | `tools/phase9/clean_render_audit.py`（四查，沿用） |
| 单测 | `tests/unit/metrics/test_phase14_gate.py` |
| 计划快照 | `tools/phase14/p0_freeze.py` |
| 仪器哈希 | `/mnt/E/pixel2sim/runs_p14/p0/instrument_hash.json` |

另：`docs/phase14/plan_conformance_checklist.md` 为模板与交付记录（修订走
`p0_freeze.json::amendments`）；P0 派生机读文件 `runs_p14/p0/{matched_set_frozen,
gt_composites_frozen,baseline,p0_baseline}.json` 与 GT 未匹配分解基线
`runs_p14/p0/gt_unmatched_audit_baseline.json`。

## 5. 预算与熔断（`gate_p14.yaml::budget`）

| 项 | 典型 | 最坏 |
| :--- | ---: | ---: |
| YCB v10 | 332 | 700 |
| 规划补全（P1） | 20 | 60 |
| 纹理样本扩充（若批，无模型调用） | 0 | 0 |
| 备用 | 200 | 240 |
| **合计** | **552** | **≤1,000** |

熔断：修复轮 >3/场景或重跑 >1 批即停报量。逐批报账。

## 6. 本阶段新增纪律

- **GT 未匹配分解纪律**：F1④ 分解表须逐 GT 对象可追溯（对象 ID/场景/类别/状态/原因/
  修复动作/迁移前后），机读；GT 未匹配分解仅作评估侧诊断——运行期修复只允许通用机制
  （图像证据枚举/实体分裂/合并/邻接），严禁把 GT 实体清单喂给运行期。
- **方法臂对照纪律（F4）**：方法臂与复现臂同感知、同输入、同仪器；净增益按全量列
  计算；oracle 上界仅作参照线（+0.0444）。
- **档线纪律**：收官评估 v4 的档线判定只看 F1① 与 DINOv3（两项硬值），不得引入第二套
  标准。
- **执行纪律**：看门狗包装长命令；会话状态维护；非决策点不得停；子进程/子会话卡死本
  会话必须知道。
