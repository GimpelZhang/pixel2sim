# Phase 16 实验协议 v1（对齐 `~/robot/pixel2sim_phase16_plan.md`）

- **版本定义**：本文件为 **protocol v1**（对齐 Phase 16 计划 v1，计划 sha256
  `6bf5583e9bd9338927fde9b9b3c0cc1269f8bf853dc40e421e7ae4e3fabfb5a1`，size 20165 B，
  mtime `2026-12-26 20:08:55 +0800`；开工快照 `docs/phase16/p0_freeze.json`）。
  阈值/聚合/分母/匹配集合/失败规则/调用计数/归档清单以机读冻结文件
  **`configs/gate_p16.yaml`** 为准；终评脚本 `tools/phase16/final_gate.py` 只读该文件；
  汇总 `tools/phase16/collect_gate_inputs.py`。
- 运行基线：`main@0f17c34`（Phase 15 合并并推送完成 / debug 修复）；运行根
  `/mnt/E/pixel2sim/runs_p16/`；回归 `/mnt/E/pixel2sim/regression_p16/`。
- 前十五阶段全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、
  子代理 `deepseek-v4.1-flash`、GPU 串行+看门狗+续跑去重、预算熔断、两态判定、
  旧证据只读、GT 防泄漏、RGB-only、三列对照、仪器零切换、防 trust-drop、防灌水、
  GT-free 运行期、判据冻结、清洁审计、摆位三段归因、OBB 门控矩阵、光度同臂、
  纹理口径 v2、Phase 8–15 封存判定不追溯改判）。**本阶段新增**：机制补漏上界预注册
  （硬）、护栏采用规则（硬）、交付臂组合（硬）。

## 1. 冻结基线（Phase 15 终值，唯一基线；commit `0f17c34`）

| 指标 | Phase 15 终值 | 来源臂/口径 |
| :--- | ---: | :--- |
| 全量 Obj@25% | **0.3444**（31/90） | p15_combination（P1 指纹采纳） |
| 同集 Obj@25% | 0.5263（30/57） | 同上，57/58 冻结集 |
| wrong_assignment | 55/90（交换 29 + 中心 26） | 全量分解 |
| 覆盖（固定分母） | 47.9124% | 全量 |
| Pair@10cm / 邻接 | 0.0576 / 1.2898 m | 全量 |
| OCD | 79.2925 cm | 全量 |
| 测量残差份额 | 0.8193 | 全量 |
| Scene DINOv3 | 0.6584620916（F1 臂 p15_combination）/ 0.6587（F2 交付臂 joint_light_tight_it3） | 全量口径 |
| 合成 ΔE / lighting | 24.3037 / 9/9 | 同臂（P4 交付臂） |
| 真实域 YCB C5 / lighting / ΔE | 4/5 / 5/5（0.0760）/ 37.6273 | v11 交付 |
| 规划三列（管线/冷启动/裸） | 1.0 / 0.5417 / 0.352 | 全量 |

**判定列规则**：绝对门槛按 **全量列** 判定（Obj/份额 = 90 GT 对象；Pair/邻接 = 134 GT
对）；**同集冻结列**（P12 的 57 对象 / 58 对，文件 sha256 `1db3d2a7…`）用于前后对照
与防回退并在同表双列披露。**DINOv3 仅全量口径**（同集列不适用）。覆盖分母 = GT 组合体
面积需求（`runs_p16/p0/gt_composites_frozen.json`，payload sha256 `95a845db…`，总需求
2041.21 m²）。实体合并/分裂产生的新匹配集出入全部进迁移矩阵。

仪器：`semantic_v2` 分配 + Umeyama 对齐（零切换；实现 combined sha256 `5d4983dc…`）；
**semantic_v2 评测器冻结**，改进只作用于运行期重建/实例/摆位/测量质量。聚合：9 场景
等权；placement 失败填 0.0；OCD 失败填 worst_observed；调用计数口径 = receipts
（planner/judge/scorer/critic/author 计入；embedding/感知推理不计入）。

## 2. 判据（F1–F4，阈值逐条见 `configs/gate_p16.yaml`）

**五大护栏（硬）**：每个机制独立开关两态（关/开），在 9 合成场景全量列评估；五项护栏
——全量 Obj、全量 Pair、固定分母覆盖、OCD、交付臂 DINOv3——均不劣于 P15 终值基线才
采纳；任一劣化即回退并记「已实现未采纳」（P14/P15 先例）。
**双基线语义（裁定 2026-12-26，澄清/收紧 amendment）**：绝对地板 DINOv3 ≥
0.6584620916108925（P14 反回退，不变，两态任一臂都必须过）；两态对照基线 = off 臂
（材料化组合 P15 终态基臂，`runs_p16/base_arm`）自身实测：Obj 0.344444 / Pair
0.057591 / 覆盖 47.912415% / OCD 79.292509 / **DINO 0.6613691568（组合臂新测值，
过地板；与 F2 源值 +0.00265 已归因披露，非「复现 0.658462」）**；ON 臂五项护栏按
此组判定（DINO ≥0.66137，严于地板）。最终交付臂 = 通过护栏的子
机制组合；逐机制独立开关两态表必须成文入档。

- **F1 相机校正联合拟合（A.3.3 场景 lane）**：① 实现：per-frame camera corrections
  （±2°、±3 cm/轴）进入 twin search，与 constants/pose 同一 CEM/Adam 搜索联合拟合
  （`optimizer/params.py` + `optimizer/fit.py`；默认关，开关 `P2S_CAMERA_CORRECTION`）；
  ② 两态（关/开）全量列五项护栏不劣于 P15 基线（硬）；③ 如实报告 Obj/Pair/OCD/份额/
  覆盖增量；④ 上界预注册：受 oracle 感知上界 **+0.0444** Obj 约束（Phase 13）。
- **F2 拟合链补全（A.2.3/A.2.1/A.3.3）**：① 实现四件：每修复轮 harness 重拟合
  measured facts（`_ensure_pose` 修复轮强制重入）；fitted facts 覆盖下次 build
  （harness 独占文件 `fitted_facts.json`，不改 program 文本）；搜索范围加宽轮
  （2% 端内→区间加倍、不跨零、≤3 轮、末轮重定中）；admission 子句 hinge 化进 CEM
  目标；② 两态+五项护栏（硬）；③ 上界预注册：拟合贡献 ≤ **+0.022** Obj。
- **F3 问题发现与测量模式补全（A.2.3/A.2.1）**：① 实现 P3：shape discovery critic
  （深度不一致区域→critic agent，≤5 calls/场景，gpt-6-luna，新对象测量后入 plan）；
  escapes（模型外有观测表面→room issue，修复判定=模型与视图深度 ≤0.1 m 一致）；
  camera check（残差 ≥3× 场景中位连续两轮→相机问题；逐视图 floor/wall 对照；
  untrusted 视图排除出 copy fit 与 frame check）；P4：horizontal top 测量（mask 扫掠
  footprint）；repeated kind 全视图清点（count/spacing/facing，yaw 实测或推断并标记）；
  ② 两态+五项护栏（硬，P3/P4 各自独立开关）；③ 上界预注册：unplanned 2 件
  （coffee_machine）→ ≤ +2/90 = **+0.022** Obj；escapes/camera check 主要影响
  DINOv3/Layout；critic 预算 ≤45 calls。
- **F4 终评与收官 v6（归档级，机读清单）**：交付臂组合护栏；真实域不回归（C5 ≥4/5、
  lighting 5/5、真实域 ΔE ≤37.63 不劣；若交付臂变更需重跑则重跑）；D1 全绿；
  `archive_checklist` 逐字段过检；收官评估 v6（档线公式沿用 + 五天花板 + 机制补漏结果
  + Phase 17 双建议含触发条件/资源估算）；用户批准合并；台账结项。

## 3. 检查点

- **CP0（开工前，用户 2026-12-26 授权「需要决策的地方全都按 Plan 建议的来」）**：
  预算 §9.1 典型 ~485 / 最坏 ≤1,000 receipts；P1/P2/P4 确定性零模型调用；
  P3 shape discovery critic ≤45 calls；P5 真实域条件重跑（340/700）。
- **CP1（P1+P2 后，归 `p2s_design`）**：相机校正+拟合链两态与护栏结果确认。
- **CP2（P5 前，归 `p2s_design`）**：交付臂组合与真实域重跑参数确认。

## 4. 冻结文件清单（9 文件级，`docs/phase16/p0_freeze.json`）

| 类别 | 文件 |
| :--- | :--- |
| gate | `configs/gate_p16.yaml` |
| 协议 | `docs/phase16/protocol.md` |
| 终评 | `tools/phase16/final_gate.py` |
| 采集 | `tools/phase16/collect_gate_inputs.py` |
| 冻结校验 | `tools/phase16/verify_freeze.py` |
| 审计 | `tools/phase16/clean_render_audit.py`（包装 `tools/phase15/clean_render_audit.py` 清洁五查） |
| 单测 | `tests/unit/metrics/test_phase16_gate.py` |
| 计划快照 | `tools/phase16/p0_freeze.py` |
| 仪器哈希 | `/mnt/E/pixel2sim/runs_p16/p0/instrument_hash.json` |

另：`docs/phase16/{bridge_table,specs}.md`（设计会话 P0 预注册稿誊入；机读
`runs_p16/p0/{bridge_table,specs}.json`）作为 attached_files 并入 `p0_freeze.json`；
`docs/phase16/plan_conformance_checklist.md` 为模板与交付记录（修订走
`p0_freeze.json::amendments`）；P0 派生机读文件 `runs_p16/p0/{matched_set_frozen,
gt_composites_frozen,baseline,bridge_table,instrument_hash,p0_baseline}.json`。

## 5. 预算与熔断（`gate_p16.yaml::budget`）

| 项 | 典型 | 最坏 |
| :--- | ---: | ---: |
| P1/P2/P4（确定性优化/测量/发现；0 模型调用） | 0 | 0 |
| P3 shape discovery critic（≤5 calls/场景 × 9） | 45 | 45 |
| P5 真实域（条件重跑：不重跑 0 / 典型 340 / 最坏 700） | 340 | 700 |
| 备用 | 100 | 200 |
| **合计** | **~485** | **≤1,000** |

熔断：修复轮 >3/场景或重跑 >1 批即停报量。逐批报账。

## 6. 设计裁定硬化条款（p2s_design，2026-12-26）

1. **两态臂载体与复现校验（硬）**：off=`runs_p15/p3/arms/combination_p15`；on=该臂
   副本+机制确定性重跑。**开两态前 off 臂先 fresh 复测**，必须复现 P15 终值（B8
   容差 1e-3；DINOv3 复现基准 0.6584620916108925）；不复现即停下报设计并走
   det_guard 诊断路径，不许静默换基线。候选臂 DINOv3 实测、缺失 fail-closed。
2. **判定两层（硬）**：机制层 F1/F2/F3 各项 = 实现完成 + 两态全量列实测 + 五项护栏
   均不劣于 P15 基线 → 过/采纳；任一劣化 → 回退 + 已实现未采纳，该项**未达如实**。
   档线层 F4 公式不变、预期未达如实；机制过 ≠ 档线达。每机制增量分列报告（0 也入档）。
3. **P1 硬化**：相机校正与 constants/pose 同受 identifiability（τ=20px）、parsimony
   （0.002）、admission 约束；越界校正步=拒收；校正参数须过 parsimony（撤销代价
   <0.002 退回）；报告分列「P1 单独（仅 pose）」「P1+P2（constants 物化）」；评测侧
   Umeyama 用修订后的运行时相机（写 runtime_input 并披露；GT 不入拟合）；校正前后
   相机误差 vs GT 仅评测侧诊断披露。
4. **P2 硬化**：`_ensure_pose` 强制重入仅限修复轮路径（首建路径不变）；每轮重拟合
   记 ledger（对象/参数前后/耗时）；加宽按 A.3.3 字面；admission hinge 权重表 P0
   冻结（squared hinge，权重 1.0；子句阈值 0.002/0.02/0.05/2.0/20°+0.2m/边界），
   运行中不许调权重；默认关、两态。
5. **P3 硬化**：shape discovery critic = gpt-6-luna（critic role，≤5 calls/场景）；
   新对象主路径=Object Author（mimo-v2.6-pro，≤2 新对象，calls 另报、计入备用预算
   10–20）；确定性 measured-box fallback 仅作失败/预算熔断兜底并显式标
   `measured_box_fallback`、不计「已创作」；GT-free 运行时证据 only。
6. **P3/P4 接线前提**：untrusted 视图必须真正从 copy fit 与 frame check 排除；
   escapes 写 issue ledger 带 owner（room）并入修复轮分派；只写报告无消费者=
   「已实现，仅记录」（单列状态，不算采纳）；接线+护栏中性+增量如实 0 = 过/采纳。
   P4：`measure_mode` 扩为 `object | horizontal_top | repeated_kind`（legacy
   `perceived`→`object`）；规划时声明为主，确定性几何/实例校验可降级并记原因；
   评测适用集=校验后 mode。

## 7. 新增纪律

- **机制补漏上界预注册（硬）**：每个机制在 P0 预注册预期上界与失败判据；上界不可
  相加，乐观叠加仅在 0.41–0.43 档线边缘——不承诺达档，未达如实。
- **护栏采用规则（硬）**：每个机制独立开关两态；五项护栏均不劣于 P15 基线才采纳；
  任一劣化即回退并记「已实现未采纳」。
- **交付臂组合**：最终交付臂=通过护栏的子机制组合；逐机制独立开关两态表成文入档。
- **执行纪律**：看门狗包装长命令；会话状态维护；非决策点不得停；子进程/子会话卡死
  本会话必须知道。
