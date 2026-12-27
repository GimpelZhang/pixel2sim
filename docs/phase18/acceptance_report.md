# Phase 18 验收报告（测量-重建范式变更，v2）

- 日期：2026-12-27；执行：`p2s_worker18`；设计判读：`p2s_design`；用户授权：按 Plan 执行、按 Plan 建议决策（2026-12-27）。
- 计划：`~/robot/pixel2sim_phase18_plan.md` v2（sha256 `1e12526b…`，16:00 更新加入敏感性披露与 F1 双硬门）。
- 运行根：`/mnt/E/pixel2sim/runs_p18/`；回归：`/mnt/E/pixel2sim/regression_p18/`。
- 仪器零切换（semantic_v2 + Umeyama，`5d4983dc…`）；GT-free 运行期；纹理口径 v2。

## 0. 判定摘要（两层，未达如实）

| 层 | 结论 |
| :--- | :--- |
| 机制层 F1（P1 几何重建） | **未达**：正向门 A 0.523<0.70、B 0.159<0.60、残差 6.28 cm>5 cm；护栏 [Obj,Pair,覆盖,OCD] 拒（realized-not-adopted） |
| 机制层 F2（P2 事实取自几何） | **未达**：主臂护栏 [Obj,Pair,覆盖,OCD] 拒（realized-not-adopted）；交付链条件修（39 对象移位）护栏 [Obj,Pair,OCD,DINO] 拒（realized-not-adopted） |
| 机制层 F3（P3 程序归纳） | **未达**：parity 28/54=51.9%<60%、防灌水 2/54 通过、护栏五指标全拒（realized-not-adopted） |
| 档线层 | Obj 0.3444（31/90）<0.42；DINO 0.661369≥0.65 → 未达论文基线档 |
| 交付臂 | 采纳集 ∅ → 离线基臂 `runs_p17/p0/off_arm_repaired`（P17 终态，全列=P16/P17 终值） |
| F4 归档 | archive_checklist 32/32、收官 v8、Phase 19 双建议（新预注册）、D1 最终 compare ok → 待用户批准合并 |

## 1. P0（三诊断、CP0b、冻结）

- **extent_attribution**（`runs_p18/p0/extent_attribution.json`）：N_extent 松（冻结公式并集）=43 → 分支 A；
  敏感性同页披露：严（仅②）=12（分支 B）、因果（extent-limited ∧ 可见盒致偏）=10（S3 区间）；
  ①-only 31 个中可见盒中心超容差 0/31（7 行全遮挡 center_delta=None）；N_assign=12；①触发 38、②触发 12、交集 7。
  头条期望按严/因果口径（0.3889–0.4333 / 0.3889–0.4111），不引松口径 43 单数。
- **three_way_error**（`runs_p18/p0/three_way_error.json`）：off 臂 |measured−delivered| 中位 0.099 m、均值 0.227 m；
  >0.2 m 共 22 对象（≥10）→ F2 交付链条件项启用；|delivered−GT| 中位 0.777 m；oracle 臂同表分列。
- **oracle_arm_audit**（`runs_p18/p0/oracle_arm_audit.json`）：非 free 对象 11 个回退运行期掩码；
  `_plan_to_gt_mapping` 多对一共享 GT 掩码 16 组/37 对象/9 场景。P13 数值与判词不改。
- **perception_ceiling.md 只读注记**：措辞更正为 GT 深度反投影 + GT 盒包含可见性掩码；判词数值不动。
- **CP0b**：原型门聚合未过（2 场景 A 0.588 / B 0.235 / 残差 14.52 cm）如实入档；诊断 A（A/B 落差）与
  诊断 B（9 场景跨视图深度一致性普查：可行 ≤8 cm 7/9，不可行 layout03/08）出数；设计裁定分层全量 +
  ≥5% 连通域 bug 修正 + 一次性复测：可行层 7 场景 A 0.568 / 残差 7.38 cm / 墙钟 50.5 s → CP0b 复测字面通过；
  补全判别 harmful（median +1.05 cm，closer 11/farther 14）→ observed-only（cap=0）交付路径（设计批准），
  补全线封存为负结果。
- **off 臂复现**：9 非 DINO 指标 exact delta=0；DINO 0.661369156758015 delta=0；passed=true。
- **冻结**：9 文件 `docs/phase18/p0_freeze.json`；`verify_freeze.json` ok=true，n_amended=2（amendments：bridge/specs
  敏感性行与 ≥5% 规格；verify_freeze 附件修订支持；clean audit sys.path；均为披露/不加宽）。
- **D1 基线**：`regression_p18/baseline`（commit `6594b67`），run1/run2 + compare 见 p0_d1 记录。

## 2. F1（P1 逐实例几何重建）

- 实现：`src/p2s/perception/instance_fusion.py`（TSDF 2 cm 可见性加权、≤2% 尺度对齐、仅深度一致性相机微校正
  ±1°/±1.5 cm 逐视图 GT 误差回退、Kuhn marching cubes、≥5% 显著连通域、observed/completed 标注、observed-only 交付）。
- 可行层 7 场景（layout02/04/05/06/07/09/10）；不可行层 layout03/08 fallback 保留原测量单列。
- 臂构建：`runs_p18/p1/geometry_reconstruction_arm_build.json`（66 对象替换；symlink-free；源哈希不变；gt-free 扫零命中）。
- 正向门：A=0.523（23/44）<0.70 未达；B=0.159<0.60 未达；残差中位 6.28 cm>5 cm 未达；
  交付补全占比 0.0（observed-only）；pre-cap 中位 0.755/最大 0.914 如实披露；untrusted(cap) 交付 23。
- 两态（`runs_p18/p1/eval_p1.json`）：Obj 0.2333（Δ−0.1111）、Pair 0.0123（Δ−0.0452）、OCD 129.29 cm（Δ+49.99）、
  覆盖 34.53%（Δ−13.39pp）、DINO 0.66598（Δ+0.00461）、残差份额 0.5785（Δ−0.2408）。

## 3. F2（P2 事实取自几何 + 交付链条件修）

- 实现：`src/p2s/measurement/facts_from_geometry.py`（可见性加权 AABB/OBB；fitted_facts harness-only）。
- P2 主臂（P1+P2 vs P1-on）：Obj Δ 0、Pair Δ 0、OCD −7.69 cm、覆盖 Δ 0、DINO +0.00405（相对基线仍被护栏拒）。
- 交付链条件修独立两态（off=base / on=39 对象移位）：Obj −0.0333、Pair −0.0101、OCD +0.079 cm、
  DINO −0.00232、覆盖 +1.10pp → 护栏拒（realized-not-adopted）。

## 4. F3（P3 程序归纳）

- 实现：`src/p2s/dsl/program_from_geometry.py`（twin 几何拟合：sorted PCA extents + centered Chamfer；Blender 原生物化 + parity + 防灌水审计）。
- 54 对象拟合；parity 28/54=51.9%<60%；防灌水 2/54；护栏五指标全拒；两态增量 Obj −0.0778（vs P2）。

## 5. 归因与负结果

- 映射分解（`runs_p18/p0/attribution_disambiguation.json`）：正确匹配子集 SAM 掩码质心误差中位 1.01 m（n=30）、
  错配子集 1.12 m（n=24）→ 掩码质量/感知层问题为主，非仅映射（P1 期望下调）；务实案以 P2 链修单列但亦被护栏拒。
- 负结果索引 6 条（`runs_p18/p5/negative_results_index.json`）。
- P15 上界：本阶段终态仍 0.3444–0.378 区间外？终态 Obj 0.3444（未动）→ P15 结构性结论按计划升级覆盖本方法，如实记。
