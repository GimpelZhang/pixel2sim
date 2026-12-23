# Phase 8 P3：同设定主实验与受控消融（F4）

- 完成日期：2026-12-23；分支 `phase8`；运行根 `/mnt/E/pixel2sim/runs_p8/`；代码基线
  P3 正式运行 commit：`9081180`（后续 P5/P6 后处理与评测修复均在 `phase8` 上，见台账）。
- 输入：`scenes_p8/<scene>/` RGB-only 包（16 图）+ `runs_p8/p2/<scene>/runtime_input/`
  估计相机（VGGT-Ω）+ MoGe-3 预测深度 + `gpt-6-luna` 单次规划产物（10 实体）。
  **GT 相机/深度/布局/预置计划均未进入运行入口**（`rgb_only.assert_rgb_only` 守卫；
  `runtime_input` 仅含估计/预测产物）。
- 入口：`tools/phase8/run_paper_benchmark.py`（full 臂 = Phase 3 系协调器 + 物体作者
  管线）；9 场景并行调度 `tools/phase8/run_p3_all.py`（并发 4 进程 + 全局 GPU 文件锁
  `p2s.gpu_lock`，CP2 批准参数）。

## 1. CP2 参数与实际预算执行

| 项 | CP2 批准上限 | 实际 |
| :--- | ---: | ---: |
| 每场景协调器 calls / 墙钟 | 64 / 3600 s | 4–5 calls / ≤980 s |
| 每物体作者 calls / 墙钟 | 12 / 600 s | 7–9 calls / 91–241 s（标定） |
| 规划调用 / 场景 | 1 | 1（9/9 ok，各 10 对象） |
| max_rounds（模型修复轮） | 1 | 1（9/9 无 budget stop） |
| 每场景最坏 calls 上限 | 185（1+64+10×12） | 实际 78–87（均值 82.1） |
| 9 场景总预算上限 / 实际 | 1665 / — | **739 calls**（含规划 9，占 44.4%） |
| 9 场景墙钟（并发 4） | ≈60–90 min 预估 | **4298.5 s ≈ 71.6 min** |

逐场景记录（`runs_p8/p3/p3_runs_summary.json`、`p3_logs/`、各场景
`paper_benchmark.json`）：

| 场景 | rc | 墙钟 s | calls（含规划 1） | 规划+作者+协调器 | 导出对象 | scene_report passed |
| :--- | ---: | ---: | ---: | :--- | ---: | :---: |
| robocasa_layout02_style01 | 0 | 1245.3 | 85 | 1+79+5 | 10/10 | true |
| robocasa_layout03_style01 | 0 | 1797.9 | 86 | 1+80+5 | 10/10 | true |
| robocasa_layout04_style03 | 0 | 983.0 | 81 | 1+75+5 | 10/10 | **false** |
| robocasa_layout05_style05 | 0 | 1123.2 | 78 | 1+73+4 | 9/10 | true |
| robocasa_layout06_style01 | 0 | 1583.6 | 83 | 1+77+5 | 10/10 | true |
| robocasa_layout07_style07 | 0 | 1589.7 | 87 | 1+81+5 | 10/10 | true |
| robocasa_layout08_style01 | 0 | 1621.7 | 79 | 1+73+5 | 10/10 | true |
| robocasa_layout09_style09 | 0 | 1495.5 | 81 | 1+76+4 | 9/10 | true |
| robocasa_layout10_style01 | 0 | 1727.8 | 79 | 1+73+5 | 10/10 | true |
| **合计/均值** | 9/9 rc0 | 4298.5（并行） | **739（82.1）** | 9+687+43 | **88/90** | 8/9 |

- **F4 完成判据逐条**：
  - **可执行率 ≥8/9 场景导出成功（硬）**：**9/9** 场景 rc=0、`scene.xml` 与视觉网格
    导出完成（`n_objects` 9–10）；**88/90** 计划对象导出成功（layout05/09 的
    `p3_free_box` 停在 `object.xml.unresolved`，作者 finished、无 API failure，属构建/
    物理准入未解决，非预算熔断）。layout04 `scene_report.passed=false`：稳态检查
    max_speed 3.57 m/s / root_drift 1.5 m（10 对象均导出，评测照常消费；如实披露）。
  - **四臂指标全出（硬）**：full + 三消融臂由**同一批 Agent 产物机械推导**（零额外
    模型调用；`derived/{w_o_fitting,w_o_repair,w_o_both}`），9 场景 × 4 臂 = 36 组
    指标全部出数（`evaluation/arms_summary.json`，无 errors）。
  - **调用 ≤ CP2 预算（硬）**：739 ≤ 1665（任意场景均 ≤ 87 ≤ 185 上限），无熔断。
- **四臂机械推导验证**：`P2S_ARM` 环境变量开关（`p2s/scene/phase8_arms.py`）：
  `w_o_fitting`/`w_o_both` 跳过 `optimizer.fit`（保留测量初值，`fit.py` 的
  `pose_base_xy` 与 `backend._initial_pose` 修正后放置目标中心）；`w_o_repair`/
  `w_o_both` 仅关闭导出期水密修复（E.7 构念）；`penetration_repair` 四臂默认关闭。
  单测 `tests/unit/scene/test_phase8_arms.py` 通过，标定与 9 场景派生链日志落盘。

## 2. 四臂指标（论文口径，P1 指标栈）

聚合（`runs_p8/p4/paper_compare.json`；Obj/Pair/OCD 为 9 场景全量口径，失败的
Obj=0/Pair=0/OCD=GT 对角线填充；P-Pen 失败插 100%；Closed/DINO 有效场景等权）：

| 臂 | Obj@25% | Pair@10cm | OCD cm | Scene DINOv3 | Closed%（主） | Closed 覆盖惩罚%（次，披露） | P-Pen% 中位 | P-Pen% 均值 | v1 P-Pen% 均值 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 0.144 | 0.0038 | 84.78 | 0.565 | 100.0 | 52.5 | 25.0 | 27.17 | 48.89 |
| w/o fitting | 0.122 | 0.0038 | 89.94 | 0.576 | 100.0 | 50.9 | 25.0 | 26.83 | 47.78 |
| w/o repair | 0.133 | 0.0038 | 88.86 | 0.567 | 100.0 | 52.5 | 25.0 | 25.94 | 47.78 |
| w/o both | 0.122 | 0.0038 | 89.94 | 0.576 | 100.0 | 50.9 | 25.0 | 26.83 | 47.78 |

- **w/o fitting 与 w/o both 完全相同**：这些场景的拟合阶段未产生可评差异（fit 输出
  或回退保留测量初值/同初值），四臂仍机械推导成功，如实披露该臂无区分度。
- **w/o repair 与 full 差异极小**：导出期水密修复在这些场景很少触发（交付网格
  已水密，Closed 四臂均 100%）。
- **与论文 v2 Table 4 full (0.685/0.284/15.6/0.863) 的差距极大**：主因见
  `docs/phase8/gap_analysis.md`（实测预算 ~82 calls/场景 vs 论文 1,085；57–80% 对象
  测量走主机 depth-region fallback，SAM3 多视图关联失败）。
- 逐场景四臂全表见 `runs_p8/p4/paper_compare.json` 与 `docs/phase8/paper_table.md`。

## 3. 测量来源与失败画像（供 F5 差距分解）

- 90 个计划对象中 88 个导出；测量来源（`objects/<id>/facts.json`）：
  `depth_region_cluster`（低置信 fallback，SAM3 多视图关联失败后由主机深度区域兜底）
  场景占比 **50–80%**（各场景 5–8 个），`multi_view_instance_association`（高置信）
  仅 1–4 个/场景，颜色种子自由件 0–2 个/场景。所有 9 场景的 Obj@25% ≤0.3、
  Pair@10cm ≤3.4%：大部分交付盒中心未落在 GT 中心容差内，free box/cylinder 与
  fixture 的测量中心/尺度误差主导。
- 所有 P3 场景 `scene_report` contact_fragments 0–53；layout04 稳态失败。
- 复原链（RGB-only→VGGT-Ω→MoGe-3→SAM3/fallback）运行期无 GT 泄漏；评测 GT 帧
  映射只发生在 `gap_closure_eval.py` 评测侧。

## 4. 产物与可复现入口

- 运行：`P2S_RUN_NETWORK=host tools/run.sh python tools/phase8/run_p3_all.py`
  （watchdog 作业 `p8-p3-all`，日志 `runs/watchdog/p8-p3-all/log.txt`）。
- 派生与评测：`tools/phase8/run_paper_benchmark.py derive`（逐场景四臂）；
  `tools/phase8/evaluate_all.py --mode p3-arms`；`tools/phase8/paper_compare.py`。
- 后续 P5/P6 复评基线一律为 `runs_p8/p3/` full 臂（配对冻结）。
