# Phase 15 实验协议 v1（对齐 `~/robot/pixel2sim_phase15_plan.md`）

- **版本定义**：本文件为 **protocol v1**（对齐 Phase 15 计划 v2，计划 sha256
  `18043265a232c8c95837812b928d3f2b668cad56812ddede9a589d78c3f54a2b`，size 15521 B，
  mtime `2026-12-26 11:25:08 +0800`；开工快照 `docs/phase15/p0_freeze.json`）。
  阈值/聚合/分母/匹配集合/失败规则/调用计数/归档清单以机读冻结文件
  **`configs/gate_p15.yaml`** 为准；终评脚本 `tools/phase15/final_gate.py` 只读该文件；
  汇总 `tools/phase15/collect_gate_inputs.py`。
- 运行基线：`main@ec265c0`（Phase 14 合并并推送完成 / 最终结项文档）；运行根
  `/mnt/E/pixel2sim/runs_p15/`；回归 `/mnt/E/pixel2sim/regression_p15/`。
- 前十四阶段全部约定继续有效（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、
  子代理 `deepseek-v4.1-flash`、GPU 串行+看门狗+续跑去重、预算熔断、两态判定、
  旧证据只读、GT 防泄漏、RGB-only、三列对照、仪器零切换、防 trust-drop、防灌水、
  GT-free 运行期、判据冻结、清洁审计、摆位三段归因、OBB 门控矩阵、光度同臂、
  纹理口径 v2、Phase 8–14 封存判定不追溯改判）。**本阶段新增**：交付臂组合与护栏
  （硬）、分配改进边界（硬）、指纹边界与清洁第五查（硬）、归档级收官义务（机读
  archive_checklist）。

## 1. 冻结基线（Phase 14 终值，唯一基线；commit `ec265c0`）

| 指标 | Phase 15 基线（P14 终值） | 来源臂 |
| :--- | ---: | :--- |
| Obj@25%（全量 / 同集） | 0.3333（30/90）/ 0.5263（30/57） | P14 交付臂 `combination`（仅 merge_refine） |
| Pair@10cm（全量 / 同集） | 0.0576 / 0.1034 | 同上 |
| OCD (cm)（全量 / 同集） | 79.9455 / 81.7818 | 同上 |
| 测量残差份额 | 0.8263 | 同上 |
| 邻接对偏移中位 (m) | 1.2898 | 同上 |
| wrong_assignment（主桶） | **56/90**（交换型 30 + 中心型 26） | `runs_p14/p0/gt_unmatched_audit_baseline.json` |
| 未测量 / 未规划 / 未分配 | 2 / 2 / 0 | 同上 |
| 固定分母覆盖 | 47.8253%（P1 臂）/ 47.580857%（P12/P14-F2 臂，双值分臂披露） | `runs_p14/final_gate.json` |
| Scene DINOv3（交付臂） | 0.6585（`sweep_it3`；精确 0.6584620916） | `runs_p14/p2` |
| 合成域 ΔE / lighting | 24.3037 / 9/9 过 | 同上 |
| 先验库留出残差 | wood 0.2088 / stone 0.2250 / fabric 0.4725 | 同上 |
| 真实域 YCB C5 | 5/5 | `runs_p14/p3` |
| 真实域 lighting / ΔE | 5/5 all-pass / 34.8504 | 同上 |
| 规划三列（管线 / 冷启动 / 裸） | 1.0 / 0.4833 / 0.352（披露） | 同上 |
| 方法臂净增益 | 0.0000（oracle 参照 +0.0444） | `runs_p14/p4` |
| D1 回归 | 731 passed / 30 skipped / 0 failed | `regression_p14/final` |

**判定列规则**：绝对门槛按 **全量列** 判定（Obj/份额 = 90 GT 对象；Pair/邻接 = 134 GT
对）；**同集冻结列**（P12 的 57 对象 / 58 对，文件 sha256 `1db3d2a7…`）用于前后对照
与防回退并在同表双列披露。**DINOv3 仅全量口径交付臂（`sweep_it3` 等价交付臂），同集列
不适用于 DINOv3**。覆盖分母 = **GT 组合体面积需求**
（`runs_p15/p0/gt_composites_frozen.json`，payload sha256 `95a845db…`，总需求
2041.21 m²）。实体合并/分裂产生的新匹配集出入全部进迁移矩阵。

仪器：`semantic_v2` 分配 + Umeyama 对齐（零切换；实现 combined sha256 `5d4983dc…`）；
**semantic_v2 评测器冻结**，改进只作用于运行期重建/实例/摆位质量。聚合：9 场景等权；
placement 失败填 0.0；OCD 失败填 worst_observed；调用计数口径 = receipts
（planner/judge/scorer 计入；embedding/感知推理不计入）。

## 2. 判据（F1–F4，阈值逐条见 `configs/gate_p15.yaml`）

- **F1 分配冲突消解（档线决胜项）**：① 全量列 Obj@25% **≥0.42（硬，档线）**（基线
  0.3333）、软 ≥0.50；② **wrong_assignment 消解（硬）**：56 → **≤20**（交换型=兼容
  预测被他 GT 占用 30 桶 ≤10；中心型=已配对中心超容差 26 桶 ≤10），细分归因表（逐桶
  `pred_id/gt_wanted/gt_actual/同一性/指纹可分辨性` 或 `center_error_m/tol_m/可修子集`，
  含 evidence 链接与 P14 迁移矩阵衔接）+迁移矩阵；③ 固定分母覆盖 **≥60%（硬）**；
  ④ Pair **≥0.12 且邻接 ≤8cm（硬，继承；邻接单位=米，基线 1.290 m，降幅≥50%）**；
  ⑤ 防回退（硬）：OCD ≤79.95、交付臂 DINOv3 ≥0.6585（取数臂=sweep_it3 等价交付臂，
  全量口径）。桥表（`docs/phase15/bridge_table.md`，P0 预注册）记录 Obj 净增需 +8
  个通过对象（每对象贡献 1/90）与交换型/中心型区间及失败判据。另：GT 未匹配分解
  （90 GT 四类）与迁移矩阵沿用；**交付臂组合与护栏（硬）**：最终交付臂=通过护栏的
  子机制组合（P1 指纹/P2 中心回收/P3 覆盖邻接各自独立开关）；护栏=全量 Obj、Pair、
  覆盖、OCD、DINOv3 五项均不劣于 P14 基线（评估侧核对）；任一子机制劣化即回退并记
  「已实现未采纳」；**指纹边界（硬）**：观测统计特征（颜色直方图/纹理量）只进分配
  决策与实例消歧评分，不进渲染/纹理/材质管线（清洁审计第五查：
  `fingerprint_features_absent_from_scene_xml` 等）。
- **F2 ΔE 地板探针（条件，一锤定音）**：**判定树（硬，预注册）**：一次有界探针
  （联合语义-光度目标，扫掠点 ≤12、单点墙钟 ≤10 min（diagnostic wallclock；
  GPU 时间不单独测量）、零模型调用，P0 冻结）后——
  (a) 同臂 ΔE ≤20 且 DINOv3 ≥0.65 且 lighting 全过 → F2 过；(b) 否则地板 24.3 定案
  （第五天花板固化）+ F2 未达如实；(c) 若探针发现地板可破但需新范式 → 记录并入
  Phase 16 建议（仍判未达）。探针后**禁继续调参**。清洁审计五查 9/9、RSI 9/9。
- **F3 真实域维持与收口（v11）**：① YCB 5 组 C5 **≥5/5 维持（硬）**（v11 须含碰撞
  求解器修复链重跑，回退即未达）；② lighting 5/5 维持（硬）；③ 材质 ΔE **≤28（硬，
  六战，P13/P14 连续未达后第 3 次目标周期）**，杠杆=逐场景色度/曝光标定扩展至全部
  5 场景+采纳护栏（lighting 保持过且 ΔE 严格降才采纳）；④ 规划三列+OBB 门控沿用；
  **全管线重跑口径**（非缓存免测量；预算按 332 起）。
- **F4 终评与收官 v5（归档级，机读清单）**：`gate_p15.yaml::F4.archive_checklist`
  逐项 `{path, assert}` 机读过检：三列终表、档线公式、五天花板谱系（逐项锚点文件）、
  主桶分解表、全量负结果索引（含 split/adjacency/method arm/光度先验/真实域 ΔE/
  规划裸列，逐条链接 execution_deviations/corrections）、偏差补正链、实际预算
  receipts、继承矩阵、Phase 8–14 封存判定不追溯改判声明、D1/清洁五查/冻结/合并
  证据、Phase 16 双建议（继续：触发条件=wrong_assignment 可修子集 ≥15 且桥表收益
  区间仍可及；封存：触发条件=档线差距与五天花板谱系完备）各附资源估算；若 F2 破
  地板则第五天花板条目改写义务。

## 3. 检查点

- **CP0（2026-12-26 用户决定）**：全部批准（预算 §9.1 典型 562 / 最坏 ≤1,000 receipts；
  P4 探针=纯确定性扫掠、零模型调用、扫掠点 ≤12、单点墙钟 ≤10 min；指纹第五查与交付
  臂组合护栏入冻结）。
- **CP1（P0+P1 后，归 `p2s_design`）**：56 桶细分表+指纹结果确认。
- **CP2（P5 前，归 `p2s_design`）**：真实域参数确认。

## 4. 冻结文件清单（9 文件级，`docs/phase15/p0_freeze.json`）

| 类别 | 文件 |
| :--- | :--- |
| gate | `configs/gate_p15.yaml` |
| 协议 | `docs/phase15/protocol.md` |
| 终评 | `tools/phase15/final_gate.py` |
| 采集 | `tools/phase15/collect_gate_inputs.py` |
| 冻结校验 | `tools/phase15/verify_freeze.py` |
| 审计 | `tools/phase15/clean_render_audit.py`（包装 `tools/phase9/clean_render_audit.py` 四查 + 新增指纹第五查；phase9 文件保持不变以维护 P8–P14 冻结哈希） |
| 单测 | `tests/unit/metrics/test_phase15_gate.py` |
| 计划快照 | `tools/phase15/p0_freeze.py` |
| 仪器哈希 | `/mnt/E/pixel2sim/runs_p15/p0/instrument_hash.json` |

另：`docs/phase15/plan_conformance_checklist.md` 为模板与交付记录（修订走
`p0_freeze.json::amendments`）；P0 派生机读文件 `runs_p15/p0/{matched_set_frozen,
gt_composites_frozen,baseline,assignment_bucket_audit,gt_unmatched_audit_baseline}.json`。

## 5. 预算与熔断（`gate_p15.yaml::budget`）

| 项 | 典型 | 最坏 |
| :--- | ---: | ---: |
| P1/P2/P3/P4（确定性；探针 ≤12 点 GPU） | 0 | 0 |
| YCB v11（P5，全管线重跑） | 332 | 700 |
| 规划补全（unplanned 2 件） | 30 | 30 |
| 备用 | 200 | 240 |
| **合计** | **562** | **≤1,000** |

熔断：修复轮 >3/场景或重跑 >1 批即停报量。逐批报账。

## 6. 本阶段新增纪律

- **交付臂组合与护栏**：子机制独立开关独立评估；任一机制在五项（全量 Obj、全量
  Pair、覆盖、OCD、交付臂 DINOv3）任一劣于 P14 基线即回退并记「已实现未采纳」；
  最终交付臂只含通过护栏的组合。
- **分配改进边界**：semantic_v2 评测器冻结；机制只改运行期重建/实例/摆位/覆盖记账；
  不得改评测器、分母、阈值、比较集合。
- **指纹边界（清洁第五查）**：观测统计特征（颜色直方图/纹理量）只进分配决策与实例
  消歧评分，不进渲染/纹理/材质管线；审计扫描 scene.xml/纹理资产/材质参数，断言无
  指纹特征向量或其哈希；单测含「指纹数据被误写入渲染」负例。
- **归档级收官**：`gate_p15.yaml::F4.archive_checklist` 逐字段机读过检；负结果逐条
  链接 execution_deviations/corrections；Phase 8–14 封存判定不追溯改判。
- **执行纪律**：看门狗包装长命令；会话状态维护；非决策点不得停；子进程/子会话卡死
  本会话必须知道。
