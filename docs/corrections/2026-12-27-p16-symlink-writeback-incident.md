# 事故勘误：P16 P2 臂构建经 symlink 写穿污染封存工件（runs_p14 combination / runs_p16 base_arm）

- 日期：2026-12-27；设计勘误稿：`p2s_design`（誊入 `docs/corrections/
  2026-12-27-p16-symlink-writeback-incident.md`；执行 `p2s_worker17`）。
- 触发：Phase 17 P0 off 臂复现校验失败（计划 §10.3 停住条款；`runs_p17/p0/
  off_arm_reproduction_failed_contaminated.json`，watchdog `p17-p0-off-repro`）。
- 性质：**数据完整性事故勘误**。不改代码判定、不改任何阈值/门槛、**不追溯改判
  P8–P16 任何封存数值与判定**；只更正工件可复现性事实、记录恢复链与预防措施。
- 涉及既有文档（只读回链注记，正文不改）：`docs/phase16/closeout_assessment_v6.md`、
  `docs/phase15/closeout_assessment.md`（如涉）、`docs/phase17/p0_off_arm_repair.md`。

## 1. 现象

Phase 17 P0 对 `runs_p16/base_arm` 做 off 臂 fresh 复现校验：9 个非 DINO 指标中
**4 项非精确**（ocd_cm_full +0.101347 cm、ocd_cm_same_set +0.162631、
measurement_residual_share +6.961e-5、closed_coverage −0.180158 pp）；DINO 实测
0.6624924073 vs P16 封存值 0.6613691568，delta +0.00112325 > B8 1e-3（绝对地板
0.658462 仍过）。而 P16 收官时（`runs_p16/p0/base_arm_eval.json` 21:34、
`runs_p16/p1/off_arm_reproduction.json` 22:14）该臂是全列复现的。

## 2. 根因（两级，均已定位）

1. **硬链接写穿**：P16 P2 臂构建（watchdog `p16-p2-arm-build` / `build2` 被杀窗口
   **2026-12-26 23:29–00:46**，可能含 build3）经 `copy_run_hardlink` 复制 meshes，
   而 `runs_p16/base_arm` 的 meshes/evidence/observations 是指向
   `runs_p14/p1/arms/combination` 的 **symlink**——写入即写穿源头。实测：
   kill 窗口内 **294 个文件**被改写 = **158 collision + 68 twin + 68 visual**，
   波及 **33 个（场景×对象）实例**（26 唯一对象 id；含 refrigerator 33 件、
   island_sink 22 件等）。即 P16 P2 fitted-facts 重物化几何被写进 P14 combo，
   进而改变 base_arm 的可见几何。
2. **共享别名 symlink**：`robocasa_layout04_style03/objects/
   oven_microwave_stack_inst1/meshes` 是共享别名 symlink → 父对象
   `oven_microwave_stack/meshes`（P15 split 子实例复用父网格）。首次恢复只替换
   父对象链接，inst1 仍读被改写的源——这是首轮恢复残留 layout04 微差的直接原因。

## 3. 影响

| 对象 | 影响 | 处置 |
| :--- | :--- | :--- |
| `runs_p14/p1/arms/combination`（33 实例/294 文件） | 封存后被改写，**不可字节复现** | **不改写、保留现状为事故证据**；本阶段不依赖它 |
| `runs_p16/base_arm` | 同源受害，封存后不可复现 | 不改写（证据）；P17 off 臂改用独立修复臂 |
| P14/P15/P16 **封存数值与判定** | 为**当时实测**，成立 | **不追溯改判**；事后工件漂移不改历史判定 |
| P16 事后未再复测 base_arm | 事故在收官后未被发现 | 由 P17 P0 复现校验（计划新设门）捕获 |
| **P16 P2 两态数字** | 源头污染，**方向未知** | 见 §5 |

## 4. 恢复链（精确，已验证）

1. **独立原件来源**：`runs_p14/p1/arms/{adjacency,reproduce,split}` 三臂对应
   **228 个文件哈希完全一致**、mtime Dec 23（未被 P16 触碰）——三副本互证原件性。
2. **首轮恢复**（33 实例 meshes 换三臂原件）：DINO 精确 0.6613691568、9 项中 6 项
   exact、layout04 三项微差（ocd −0.001383 cm、share +3.21e-5、coverage
   +0.012431 pp）→ 定位到 §2.2 的 inst1 别名链。
3. **精确恢复**（`runs_p17/p0/off_arm_restore_diag2`，watchdog rc=0）：inst1 指向
   恢复后父对象真实 meshes 目录后——**9 个非 DINO 指标全部 delta=0**
   （Obj/Pair full & same-set、OCD 79.29250922750487 / 81.7817580348386、邻接
   1.2898217212280234、share 0.819270326882863（浮点噪声 −1.1e-16）、覆盖
   47.912415341920315）；**DINO 0.661369156758015 delta=0**。即 P16 封存值
   **全列可精确复现**。
4. **落地**：`runs_p17/p0/off_arm_repaired`（深拷贝材料化、**全树禁 symlink 含别名**、
   逐文件 sha256 入 manifest）为 P17 唯一 off 臂；`runs_p16/base_arm` 与 P14 源
   不改写。恢复链全文记 `docs/phase17/p0_off_arm_repair.md`。

## 5. P16 P2 不确定性（已知限制，不重开）

P16 P2（拟合链）两态实测（Obj −0.0111 等）是在**源头已被污染**状态下评估的，
污染对其数值的**方向未知**：若污染使 P2-on 偏差，则其「已实现未采纳」存在**假阴性**
可能（真实 P2 或可通过护栏）。因 ①该机制线已被 Phase 17 攻击方向取代；②列入
P17「不得重开」清单；③重开需重建 P2 臂（成本高且污染路径已修）——本阶段**不重开**，
如实记为**已知限制**入负结果索引与偏差链。

## 6. 预防（P17 P1 两态前完成，硬）

1. 修 `copy_run_hardlink`：**禁止写穿 symlink**（解引用物化为新 inode 再写）+
   回归单测（构造 symlink 源，断言源哈希不变）。
2. 臂根材料化规则：所有臂树 **禁任何 symlink（含共享别名）**；构建前校验树内无
   symlink；构建后断言源目录哈希未变；evidence/observations 一并物化（不留只读引用）。
3. `archive_checklist` 增 `arm_build_symlink_guard` 条目。
4. 机制分工（防复发）：P1/P2a/P2b 只写元数据（facts/identity_binding/pose）不动
   meshes；P3b 使用隔离拷贝。

## 7. 双列披露（工件 vs 数值）

- **数值列**（历史判定，不变）：P14 终值、P15 终值、P16 终值（Obj 0.3444 /
  Pair 0.0576 / 覆盖 47.9124% / OCD 79.2925 / DINO 0.6613692）**照封存记录为准**。
- **工件列**（可复现性，更正）：`runs_p14/…/combination` 与 `runs_p16/base_arm`
  自 2026-12-26 23:29 起**不再字节可复现**；P17 及其后一切复现以
  `runs_p17/p0/off_arm_repaired`（manifest+sha256）为准。

## 8. 执行证据（p2s_worker17 誊入，2026-12-27）

- 首轮失败记录：watchdog `p17-p0-off-repro`（rc=1，2026-12-27T11:03）→
  `runs_p17/p0/off_arm_reproduction_failed_contaminated.json`（原
  `off_arm_reproduction.json` 改名保留）；实测 DINO 0.6624924073096721。
- 根因取证：`find /mnt/E/pixel2sim/runs_p14/p1/arms/combination -newermt '@1798294500'
  -type f` = 294 文件（68 visual/68 twin/158 collision），33 个 scene/object 实例、
  26 唯一对象 id；mtime 窗口 2026-12-26 23:29–00:46（容器/宿主时钟；+0800）。
- 候选原件哈希互证：`runs_p14/p1/arms/{adjacency,reproduce,split}` 三方共同存在
  的 228 个文件 sha256 完全一致；split 臂对少数对象缺 collision 文件（如 layout05
  upper_cabinets），以 adjacency/reproduce 一致件且满足 base object.xml 引用为准。
- 精确恢复诊断：`runs_p17/p0/off_arm_restore_diag2`（33 实例 meshes 换原件 +
  `oven_microwave_stack_inst1` 别名重定向父对象 restored 真实目录）→
  `runs_p17/p0/off_arm_restore_diag2_eval.json`：9 项非 DINO exact delta=0
  （share 仅 −1.1e-16 浮点噪声）、DINO 0.661369156758015 delta=0。
- 落地：`runs_p17/p0/off_arm_repaired/`（全树零 symlink，含 evidence/observations
  物化；逐文件 sha256 `runs_p17/p0/off_arm_manifest.json`；修复报告
  `runs_p17/p0/off_arm_repair_report.json`）；`runs_p16/base_arm` 与
  `runs_p14/p1/arms/combination` 未改写。
- 预防实现：`src/p2s/scene/placement_refine.py::copy_run_hardlink` 改为解引用物化
  新 inode；`tools/phase17/symlink_guard.py`（`assert_no_symlinks`/`tree_digest`）；
  回归单测 `tests/unit/scene/test_phase17_copy_guard.py`；P1/P2a/P2b/P3b 臂构建统一
  前置无 symlink 校验 + 源目录哈希后置断言；archive_checklist 增
  `arm_build_symlink_guard`（25 项）。
