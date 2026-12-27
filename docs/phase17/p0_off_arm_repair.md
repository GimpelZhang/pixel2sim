# Phase 17 P0 · off 臂事故修复与复现记录

- 日期：2026-12-27；执行：`p2s_worker17`；设计裁定：`p2s_design`（选择 A 精确恢复版）。
- 事故勘误全文：`docs/corrections/2026-12-27-p16-symlink-writeback-incident.md`
  （设计勘误稿誊入；`docs/phase16/closeout_assessment_v6.md` 只追加只读回链注记）。
- 性质：**数据完整性事故恢复**（非阈值变更；P14/P15/P16 封存数值与判定不追溯改判；
  P16 P2 两态数字存在源头污染不确定性、不重开、记已知限制入负结果索引）。

## 1. 发现（off 臂复现校验失败，det_guard）

- watchdog `p17-p0-off-repro`（rc=1，计划 §10.3 停住条款）→ 旧记录保留为
  `runs_p17/p0/off_arm_reproduction_failed_contaminated.json`：
  - 4/9 非 DINO 指标非精确：`ocd_cm_full` +0.101347 cm、`ocd_cm_same_set`
    +0.162631、`measurement_residual_share` +6.961e-5、
    `closed_coverage_fixed_denominator_percent` −0.180158 pp；Obj/Pair full &
    same-set、邻接 median exact delta=0。
  - DINO 0.6624924073 vs P16 封存 0.6613691568（delta +0.00112325 > B8 1e-3）。
- P16 封存时（`runs_p16/p0/base_arm_eval.json` 21:34、`runs_p16/p1/
  off_arm_reproduction.json` 22:14）该臂全列复现；事故发生在 2026-12-26
  23:29–00:46（P16 P2 臂构建窗口）。

## 2. 根因（两级）

1. **硬链接/symlink 写穿**：`runs_p16/base_arm` 对象 `meshes`/`evidence`/
   `observations` 为指向 `runs_p14/p1/arms/combination` 的 symlink；P16 P2 臂构建
   经 `copy_run_hardlink`（旧实现 symlink 这些目录）写 fitted-facts 重建网格，
   **写穿**源目录。kill 窗口内 `runs_p14/p1/arms/combination` 恰 **294 文件**
   （158 collision + 68 twin + 68 visual）被改写，涉 **33 个 scene/object 实例**
   （26 唯一对象 id），mtime 2026-12-26 23:29–00:46。
2. **共享别名 symlink**：`robocasa_layout04_style03/objects/
   oven_microwave_stack_inst1/meshes` 为共享别名 symlink → 父对象
   `oven_microwave_stack/meshes`；首轮恢复只替换父对象，inst1 仍读被改写源，
   导致首轮 layout04 三项微差（ocd −0.001383 cm、share +3.21e-5、coverage
   +0.012431 pp）。

## 3. 精确恢复（诊断 → 落地）

- 独立原件来源：`runs_p14/p1/arms/{adjacency,reproduce,split}`（mtime Dec 23 未受
  P16 触碰）；三方共同存在文件 sha256 一致（reproduce 236 件、split 228 件；split
  缺少数对象 collision 文件，以 adjacency/reproduce 一致且满足 base object.xml
  引用为准）。
- 诊断：`runs_p17/p0/off_arm_restore_diag2`（33 实例 meshes 换原件 + inst1 别名
  重定向父对象 restored 真实目录）→ `off_arm_restore_diag2_eval.json`：
  **9 项非 DINO delta=0、DINO 0.661369156758015 delta=0**。
- 落地工具：`tools/phase17/repair_off_arm.py --apply`
  （watchdog `p17-p0-build-off-arm4` rc=0，40.7 s）：
  - `runs_p17/p0/off_arm_repaired/`：全树深拷贝物化（**0 symlink**，含
    evidence/observations 与共享别名实目录化；跳过 `evaluation/traces/derived`）；
  - `runs_p17/p0/off_arm_manifest.json`：8231 文件逐文件 sha256、`symlinks: 0`；
  - `runs_p17/p0/off_arm_repair_report.json`：33 修复对象清单、候选臂一致性
    比较、别名修复记录；
  - `runs_p16/base_arm` 与 `runs_p14/p1/arms/combination` **未改写**（事故证据）。

## 4. off 臂复现校验（修复后，硬判据原文）

- watchdog `p17-p0-off-repro3`（rc=0，20.2 s）→
  `runs_p17/p0/off_arm_reproduction.json`：**passed=true**；
  - 9 个非 DINO 指标全部 exact delta=0（Obj 0.34444444444444444、同集 0.5263157895、
    Pair 0.05759123805100816 / 0.10344827586206896、OCD 79.29250922750487 /
    81.7817580348386、邻接 1.2898217212280234、share 0.8192703268828630、
    覆盖 47.912415341920315）；
  - DINOv3 实测 **0.661369156758015**（expected 相同，delta=0.0 ≤ B8 1e-3，
    绝对地板 0.6584620916108925 过）；
  - off_arm_symlink_count 0；manifest_files 8231；恢复链与赔偿链记录在 payload
    `off_arm_restoration_chain`。
- `runs_p17/p0/off_arm_eval.json` 为上述 fresh 评估行（供机制 summary/护栏对照）。
- 五项护栏基线 = P16 冻结值逐字（off-fresh 与冻结值全列相等，无取严/放宽问题）：
  Obj 0.34444444444444444 / Pair 0.05759123805100816 / 覆盖 47.912415341920315% /
  OCD 79.29250922750487 / DINO 0.661369156758015；两臂 DINO ≥ 绝对地板
  0.6584620916108925。

## 5. 预防（P1 两态前已落地）

- `src/p2s/scene/placement_refine.py::copy_run_hardlink`：改写为解引用物化真实
  文件/目录（新 inode，无 symlink；保留函数名兼容既有调用）。
- 回归单测：`tests/unit/scene/test_phase17_copy_guard.py`（源 symlink 目录复制后
  修改目标不写穿源、源树 digest 不变；`assert_no_symlinks` 拒绝别名 symlink；
  `materialize_tree` 物化）。
- 臂根规则：`tools/phase17/symlink_guard.py`（`assert_no_symlinks`、
  `tree_digest`、`materialize_tree`）；P1/P2a/P2b/P3b arm builder 构建前断言臂树
  无 symlink、构建后断言源目录 digest 未变，结果入 build summary 与
  `runs_p17/p5/arm_build_symlink_guard.json`；clean audit 扩展 `arm_build_symlink_free`。
- 冻结核对：`p0_freeze.json::amendments`（4 项：gate/protocol/clean audit/gate 单测；
  全为事故恢复/收紧，verify ok，n_amended=4）。
- 机制分工：P1/P2a/P2b 只写元数据（facts/identity_binding/pose）不动 meshes；
  P3b 使用独立物化拷贝。
