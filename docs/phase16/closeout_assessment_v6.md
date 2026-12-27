# Phase 16 · 收官评估报告 v6（论文机制补漏轮；归档级）

- 日期：2026-12-26/27；执行：`p2s_worker16`；设计判读：`p2s_design`。
- 依据：`docs/phase16/{bridge_table,specs,protocol,camera_correction,fit_chain,
  issue_discovery,measurement_modes,acceptance_report}.md`；
  `runs_p16/{p0,p1,p2,p3,p4,p5}` 与 `final_gate.json`；P15 勘误
  `docs/corrections/2026-12-26-p15-arm-attribution-dinov3.md`。
- 冻结清单：`docs/phase16/p0_freeze.json`（9 文件 + bridge/specs attached；
  verify ok，5 amended 全为澄清/收紧）。

## 1. 收官总判定：「是否达论文基线档」

**档线（与门禁同源；`configs/gate_p16.yaml::F4.closeout_paper_tier_rule`，一字未改）**：
全量列 Obj@25% ≥ **0.42** **且** 交付臂 Scene DINOv3 ≥ **0.65**。

| 档线指标 | P16 终值 | 档线 | 是否达档 |
| :--- | ---: | ---: | :---: |
| Obj@25%（全量列，交付臂=组合 P15 终态基臂） | **0.3444**（31/90） | ≥0.42 | **否（差 0.0756）** |
| 交付臂 Scene DINOv3（组合基臂新测值） | **0.6613692** | ≥0.65 | **是** |

**判定：未达论文基线档——DINOv3 已过，档线仍差全量 Obj 一项（0.3444 vs 0.42）；
机制层四机制全部被五项护栏拒绝（已实现未采纳），交付臂无 P16 改动；P15 结构性
不可达结论不追溯改判、维持。**

## 2. 机制补漏结果（全量列；off=组合 P15 终态基臂；五项护栏 vs 两态基线）

| 机制 | 论文条款 | 上界预注册 | 实测 ΔObj | 护栏 | 结论 |
| :--- | :--- | ---: | ---: | :--- | :--- |
| P1 相机校正联合拟合 | A.3.3 | +0.0444 | −0.0444 | 拒 [Obj,Pair,OCD,DINO] | 已实现未采纳 |
| P2 拟合链补全 | A.2.3/A.2.1/A.3.3 | +0.022 | −0.0111 | 拒 [Obj,Pair,覆盖] | 已实现未采纳 |
| P3 问题发现补全 | A.2.3 | +0.022 | 0.0000 | 拒 [覆盖,OCD,DINO] | 已实现未采纳 |
| P4 测量模式补全 | A.2.1 | +0.022 | −0.0111 | 拒 [Obj,Pair,覆盖,OCD] | 已实现未采纳 |

- 机制窗口实测（Obj/Pair/OCD/份额/覆盖增量）见 `docs/phase16/acceptance_report.md`
  §3 两态表；逐机制实际增量（含 0）全部入档；负结果索引见
  `runs_p16/p5/negative_results_index.json`。
- **负结果如实披露**：本轮四个论文机制均已实现、接线并两态实测，但全部劣化/
  零增量于护栏：相机校正由对象拟合给出的逐视图校正使摆放劣化；fitted facts
  物化与加宽/ hinge 使 Obj/Pair/覆盖轻微劣化（OCD/DINO 改善未抵消）；shape
  discovery critic 找到并 authored 2 个新对象（非 unplanned coffee_machine）
  导致覆盖/OCD 轻微劣化、Obj 0 增量；mask 扫掠 horizontal_top + repeated-kind
  inferred yaw 使摆放劣化。所有劣化机制按护栏规则回退并记「已实现未采纳」。
- 交付臂 = 组合 P15 终态基臂 `runs_p16/base_arm`（几何四指标=P15 终值
  delta=0；DINO 新测 0.6613692 过地板 0.658462；与 F2 源值 0.6587149 偏差
  +0.00265 已归因：指纹实例 0.0000 / 结构注入 +0.06547 / 几何作者树差 −0.06291）。

## 3. 五天花板谱系（Phase 15 固化；本阶段未重复攻关）

1. 编排深度不买质量：`docs/phase9/deep_orchestration.md`
2. 模型 critic 零增量：`docs/phase10/model_critic_pilot.md`
3. 程序化外观原语 DINOv3 天花板 ≈0.58→0.66：`docs/phase10/room_structure.md`、
   `docs/phase11/appearance_closure.md`
4. 感知 oracle 上界仅 +0.0444 Obj：`docs/phase13/perception_ceiling.md`
5. 光度 ΔE 地板 23.9–24.3：`docs/phase14/photometric.md`、
   `docs/phase15/delta_e_probe.md`

**机制补漏结果与五天花板一致**：论文机制在本项目输入/测量/分配范式下不能闭合
Obj 缺口（实测 ΔObj ≤0，最乐观上界不可相加；务实区间 0.3444–0.42）。

## 4. 真实域不回归

- 交付臂未变更（无机制采纳；P1–P4 默认关），真实域 v11 管线默认路径未改 →
  不重跑（CP2 确认），维持 v11 终值：YCB C5 **4/5**（≥4）、lighting **5/5**
  （0.0760）、材质 ΔE **37.6273**（≤37.63 不劣）；`runs_p16/p5/real_domain_non_regression.json`
  passed=true。

## 5. 预算与执行纪律

- receipts=**25**（P3 critic 9 + Object Author 16；P1/P2/P4 0；P5 0）≤ 典型 485 /
  最坏 ≤1,000；未触熔断（修复轮 0、重跑 0）；零 trust-drop/灌水；仪器零切换
  （semantic_v2 + Umeyama）；GT-free 运行期；P15 勘误只读注记、不追溯改判。
- 最终 D1：watchdog `p16-d1-final`（rc=0，3331.4 s）run1/run2 各 **811 passed /
  30 skipped / 0 failed**（collected 841），benchmark 30/30、scenes 5/5、objects
  20/20，compare **ok=true**（`regression_p16/final/comparison.json`）。

## 6. 负结果索引与偏差链

- `runs_p16/p5/negative_results_index.json`（全部链接 execution_deviations/
  corrections）；`runs_p16/p5/execution_deviations.json`；
  `docs/phase16/acceptance_report.md` §7。

## 7. Phase 17 双建议（触发条件 + 资源估算）

| 分支 | 触发条件 | P16 后状态 | 建议 | 资源估算 |
| :--- | :--- | :---: | :--- | :--- |
| **继续** | 新范式可用（对象级重作者 / 测量底座重做 / 语义-光度联合范式）且预注册上界可达 Obj ≥0.42 | **否**（论文机制补漏实测 ΔObj ≤0；四机制全部护栏拒绝） | 不建议在本范式内继续微调；若续做须新范式 | 典型 ~500 / 最坏 ≤1,000 receipts |
| **封存** | 档线差距仍在且五天花板谱系 + 论文机制补漏结果完备 | **是**（缺口 0.0756 + 五天花板 + 四机制实测负结果） | **建议以 Phase 16 终态归档封存** | 0 模型调用 |

- 机读：`runs_p16/p5/phase17_recommendations.json`。
- 合并与终评：用户批准后 `phase16` → `main`（merge commit `648cba2`，author
  GimpelZhang），推送 main + phase16；`runs_p16/final_gate.json`：F1/F2/F3 未达
  （硬，如实）、**F4 过**（archive_checklist 20/20）。
- 遗留（非档线）：P15 勘误记录为已知限制（F1 几何臂 DINO 维度假过已披露，不追溯
  改判）；P16 四机制代码保留默认关供后续范式参考。

## 只读勘正注记（2026-12-27，Phase 17 P0 事故勘误）

- 数据完整性事故（不改判定/不改阈值/不追溯改判）：Phase 16 P2 臂构建经 symlink
  写穿污染 `runs_p14/p1/arms/combination`（33 实例/294 文件）与 `runs_p16/base_arm`
  工件，导致二者自 2026-12-26 23:29 起不可字节复现；P16 封存数值与判定为当时实测、
  维持不追溯改判；P16 P2 两态数字存在源头污染不确定性（方向未知），不重开，记已知
  限制。
- 勘误全文：`docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`；
  恢复与 P17 off 臂：`docs/phase17/p0_off_arm_repair.md`、
  `runs_p17/p0/off_arm_repaired`（manifest sha256）。
