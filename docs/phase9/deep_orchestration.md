# Phase 9 P3 · 深化编排臂（F2）

- 运行根：`/mnt/E/pixel2sim/runs_p9/p3/`（9 场景；configs/deep_orchestration.yaml；
  `tools/phase9/run_deep_orchestration.py`，watchdog `p9-p3-full` 6h 超时后
  `p9-p3-layout10-resume` 续跑 layout10，--resume 复用已创作对象）。
- 评测：`tools/phase9/deep_orchestration_eval.py` →
  `runs_p9/p3/deep_orchestration_summary.json`；运行汇总
  `runs_p9/p3/p3_runs_summary.json`。
- 标定：`runs_p9/p3_calib/`（CP2 报呈）；判据 `configs/gate_p9.yaml:F2`。

## 1. CP2 确认参数与实现（2026-12-24）

- CP2 确认：max_rounds=5、min_rounds=3、critic_max_objects=4、coordinator 120/7200s、
  object 20/900s、确定性零调用轻量 critic、500 calls/场景硬上限；**每个修复轮必须
  经过 P2 GT-free 联合目标（joint_repair in_place）**，不允许裸平移轮。
- 实现：`SceneCoordinator(config_path=configs/deep_orchestration.yaml)`：
  - 对象作者预算 20 calls/900s；协调器 120/7200s；
  - 轮次：integrate→export→SceneLoopMonitor（frame check/regression/inventory/
    part audit）→问题回 inbox；场景通过且达到 min_rounds 后停止；否则 critic 选择
    issue ledger/part-audit top 对象（≤4）重新创作，附 critic findings；
  - 每修复轮后强制 `joint_repair.repair_scene(run_dir, in_place=True)`（P2 GT-free
    联合目标/信任区间/证据门控 sweep 修复）并记 `deep_joint_repairs`；
  - P1 会话内回炉在对象创作内嵌（`_ensure_exported` 钩子）。
- 原生崩溃修复：预置 `MUJOCO_GL=egl`（tools/run.sh/runner）解决多次 MuJoCo renderer
  初始化 libc++abi recursive static init（标定前两次 attempt 崩因）；`--resume` 复用
  已有 `author_summary.json+program.py` 对象（全量 layout10 因 6h watchdog 超时续跑时
  实测 10/10 对象 resume 复用，无重创作）。

## 2. 调用/墙钟/轮次（9 场景）

| 场景 | rounds | scene passed | receipts+plan calls | deep_joint_repairs（每轮 moves） |
| :--- | ---: | :---: | ---: | :--- |
| layout02 | 5 | 是 | 302 | 4（8,5,9,10） |
| layout03 | 4 | 是 | 220 | 3（61,2,3） |
| layout04 | 5 | 是 | 284 | 4（3,4,60,8） |
| layout05 | 5 | 是 | 298 | 4（61,4,5,4） |
| layout06 | 5 | 是 | 278 | 4（2,4,3,3） |
| layout07 | 5 | 是 | 306 | 4（7,3,7,11） |
| layout08 | 5 | 是 | 290 | 4（60,10,8,0） |
| layout09 | 5 | 是 | 303 | 4（12,4,4,6） |
| layout10 | 5（含 resume） | 是 | **570**（含 6h 超时续跑重复调用；成功进程 summary 370） | 4 |
| **合计/均值** | — | **9/9** | **2,851**（均值 316.8；无续跑开销 mean≈293） | — |

- 预算对照 CP0：批准 F2 2,250–4,500（250–500/场景）；实际合计 2,851 在额度内；
  8/9 场景 220–306 calls 落在 250–500 区间（layout03 220 略低于下沿）。
  **layout10 实际 receipts 570 > 500/场景硬上限**（因 watchdog 6h 超时后 --resume 重跑
  协调器轮次产生重复调用；成功进程自身 summary_calls 370 ≤500）；按协议实际消耗计
  **超限 1 场景 → 熔断/上限条款如实记为未达**。墙钟：首轮 job 21600s 超时 + layout10
  续跑 3995s ≈ 7.1h（并发 3；含 6h 超时损失）。
- 标定（layout02，3 轮，clean attempt 139 calls/1314s）未改善摆位（OCD 43.3→57.6），
  CP2 仍批准 5 轮以覆盖预算区间与曲线交付。

## 3. 质量-调用曲线与机制分析（核心科学交付）

| 臂/点 | 调用均值/场景 | Obj@25% | Pair@10cm | OCD cm | P-Pen rest 中位 | 备注 |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| Phase 8 基线（8 臂参考） | 82.1 | 0.144 | 0.0038 | 84.78 | 25.0% | 单遍 |
| P1 单遍+回炉 | 74.7 | 0.2333 | 0.0351 | 84.57 | 7.35% | fallback 0% |
| P2 联合修复（无新增 calls） | 74.7 | 0.2222 | 0.0351 | 85.13 | 4.55% | 9/9 场景对象保留 |
| **P3 深化编排（本项）** | **316.8** | **0.2222** | **0.0101** | **87.84** | **1.8%** | 9/9 scene_report passed；DINO 均值 ~0.578；Closed 100% |
| 论文 E.4/E.5 锚点 R1 | 197 | 0.583 | 0.176 | 22.5 | — | 论文深 object tree |
| 论文 E.4/E.5 锚点 R6 | 1,085 | 0.660 | 0.255 | 16.7 | — | 6 轮 |

**曲线结论**：把每场景调用从 ~75 提升到 ~317（×4.2）后，Obj@25% 基本不动
（0.2333→0.2222，与 P2 相同），Pair@10cm 反而从 0.0351 降到 0.0101，OCD 从 84.57
升到 87.84 cm；唯一明确收益是 **scene_report 通过 9/9**（P1 为 7/9）与 P-Pen rest
中位 7.35→1.8%（穿透由每轮 P2 joint repair 与多轮创建驱动）。**曲线在 3 轮处即已
趋平/回退**（标定 3 轮 OCD 已升；全量 4–5 轮无摆位增益）。

**为什么买到编排深度却买不到论文质量增益（机制）**：
1. **测量残差不被多轮触及**：Object Author 拿到的仍是同一份 `facts.json`（P1 测量）
   与同一套图像证据；像素/掩码证据没有新视角、没有 GT、没有更强测量模型，多轮
   重写程序不会把 0.22 的 Obj@25% 抬到 0.45——论文深 object tree 的收益很大部分来自
   更深的测量/视觉 critic 闭环（~171 reviews/场景、6 轮）与更强模型（gpt-6-sol /
   GPT-5.6 Terra），而我们是确定性零调用 critic，只按 issue ledger/part-audit 选
   对象重写程序，且写作预算被收到 2 轮内 ~7 calls/对象（Phase 8 提示为省预算），
   有效探索/修订深度远低于 calls 计数增长（重复轮次多为同对象同证据重试）。
2. **critic 驱动力错位**：确定性 critic 优化的是场景门禁/physics/穿透（scene_report
   从 7/9→9/9、P-Pen 1.8%），没有摆位/中心精度/邻接偏移的可观测无 GT 代理能在
   当前测量残差下区分优劣；每轮 P2 joint repair 的穿透消解平移进一步引入摆位
   churn（Pair 下降、OCD 上升），与 P2 观察一致（Obj 0.2333→0.2222）。
3. **证据基础与论文不可比**：论文 R1/R6 锚点为已知/估计相机 + 更丰富模型与 review
   预算下的结果；本栈 VGGT-Ω 相机误差、MoGe 深度与 512 输入限制了测量上限（见 P1），
   编排深度是必要非充分条件——没有测量/视觉证据升级，深度只会复述同一误差。
4. **结论**：差距主因在 P1/P2/P3 后收敛为「测量/摆位残差 + 结构几何缺失 + 证据/
   critic 深度不足」；单纯调用深度不买质量。若继续，应优先增强（a）测量证据/重测
   策略与（b）带观测证据的模型 critic（1 场景 ≤5 calls 试点仅备案未跑）而非加轮次。

## 4. F2 判定（两态，不改门槛）

| 判据 | 阈值 | 结果 | 判定 |
| :--- | :--- | :--- | :--- |
| ① Obj@25% | 硬 ≥0.45（软 ≥0.58） | **0.2222** | **未达（硬）** |
| ② Pair@10cm | 硬 ≥0.12 | **0.0101** | **未达（硬）** |
| ③ OCD | 硬 ≤35 cm | **87.84 cm** | **未达（硬）** |
| ④ ≤500 calls/场景 | 硬 | 均值 316.8；max 570（layout10 超限，续跑开销）；无续跑 370 | **未达（硬，1 场景超限）** |

**F2 整体（硬）判定：未达**（质量三项均未达；调用上限 layout10 超限如实记录；四臂
从深化臂产物机械重派生见 P5；质量-调用曲线与机制分析见 §3）。
