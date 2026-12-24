# Phase 9 验收报告（F1–F8，两态判定）

- 计划：`~/robot/pixel2sim_phase9_plan.md`（v2）；冻结协议：`docs/phase9/protocol.md` v3
  + `configs/gate_p9.yaml`；终评：`tools/phase9/final_gate.py` →
  `/mnt/E/pixel2sim/runs_p9/final_gate.json`（由 `tools/phase9/collect_gate_inputs.py`
  从各任务 summary 汇总生成）。
- 台账：`~/robot/pixel2sim_phase9_Complete.md`；分支 `phase9`（自 `main@79de6e3`）。
- 判定纪律：两态（过/未达）；未达如实；**不改任何阈值/容差/比较集合**；Phase 7/8
  判定不追溯改判；三列对照（Phase 8 基线 → Phase 9 → 论文锚点）；旧证据只读。

## 1. 终评总表（final_gate.json）

| 项 | 硬判据 | 实测 | 判定 |
| :--- | :--- | :--- | :--- |
| F1 测量闭环 | fallback ≤20%；Obj≥0.30；Pair≥0.05；OCD≤50；机制单测+注入 | fallback **0.0%**（low/untrusted 4.4%）；Obj **0.2333**；Pair **0.0351**；OCD **84.57**；注入 15/15+负样本 0 误改 | **未达（硬）**（①与机制过，②③④未达） |
| F2 深化编排 | Obj≥0.45；Pair≥0.12；OCD≤35；≤500 calls/场景 | Obj **0.2222**；Pair **0.0101**；OCD **87.84**；calls 均值 316.8，max **570**（layout10 续跑超限，成功进程 370） | **未达（硬）**（质量三项与调用上限均未达） |
| F3 穿透/摆位联合 | ① union 穿透对象≤1 场景≥8/9；② OCD 修复后不升；③ intra 清零场景≥8/9；④ rest 中位≤10% 且 union 对计数≤3.81%；负样本 0 | ① **0/9**；② OCD 84.57→**85.13**；③ **8/9**；④ rest **4.55%** / union **4.55%**；负样本 0、对象 9/9 保留 | **未达（硬）**（③、rest 地板、负样本/防 trust-drop 过） |
| F4 外观材质（清洁） | DINOv3≥0.65 且增益≥0.10；ΔE≤20；lighting 过；清洁断言 | DINOv3 **0.5808**（基线 0.585，−0.004）；ΔE **25.77**；lighting 8/9 场景过（聚合 all=否）；MLLM 软 1.000/1.074/1.037；清洁审计 9/9 过 | **未达（硬）**（清洁断言过；其余未达） |
| F5 消融/v1 复测 | ① full−w/o fitting Obj≥0.03；② w/o repair 差可测；③ v1 delta<0 | ① **+0.0222**；② Closed 差 0pp、穿透对象差 **+0.556**/场景；③ **−20.75 pp（负，软 |δ|≥20 达）** | **未达（硬）**（③过；①②未达） |
| F6 真实域收口 | ① YCB C5≥3/5；② lighting 过；③ 可执行率≥85% | ① **1/5**；② lighting **0.085/0.278 过**（material ΔE40.40 仅记录，scale 1.94% 过，domain 0.371/0.362 记录）；③ **100%** | **未达（硬）**（①未达；②lighting 与③过） |
| F7 判分/基准/审计 | 官方判分（Astra/等价物）9 场景；DINOv3 权重一致；v1 口径核对；清洁审计 | **①未达**：等价官方判分器未获得（仅同源 gpt-6-luna 自评 9/9，C/L/F 1.000/1.074/1.037，双列+偏置披露保留；Astra 可得性调查见 `judge_and_audit.md`）；②权重一致（过）；③口径记录（过）；④审计 p2/p4 9/9 通过（过） | **未达（硬）** |
| F8 复评与收尾 | 报告/交接/合并/推送/台账 | 见 §5–§7 与台账 | **完成** |

**总计：F1–F7 均未达（硬，F7②③④过、①官方等价判分器未获得）；均如实记录不改门槛；F8 完成。**
（F7① 终审 2026-12-24 重判：gpt-6-luna 同源自评不构成 Astra/等价物官方判分器；
用户如明示接受 gpt-6-luna 为官方等价物可改判 F7①=过，当前未获该明示。）

## 2. 三列对照（Phase 8 基线 → Phase 9 → 论文锚点）

| 指标 | Phase 8 清洁基线 | Phase 9 P1（单遍+回炉） | Phase 9 P2（联合修复） | Phase 9 P3 深化臂 | 论文锚点 |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Obj@25% | 0.144 | 0.233 | 0.222 | **0.222** | 0.197（Codex+BlenderMCP）/0.419（单场景 Agent）/0.583（R1，197 calls）/0.660（R6，1085 calls）/0.685（v2 Table 4 full） |
| Pair@10cm | 0.0038 | 0.0351 | 0.0351 | **0.0101** | 0.176（R1）/0.255（R6）/0.284（v2 full）/0.005（Codex+BlenderMCP） |
| OCD cm | 84.78 | 84.57 | 85.13 | **87.84** | 22.5（R1）/16.7（R6）/15.6（v2 full）/56.9（Codex+BlenderMCP） |
| Scene DINOv3 | 0.565（清洁 0.585） | 0.568 | — | 0.567 | 0.761（Codex+BlenderMCP）/0.863（v2 full） |
| Scene DINOv3（P4 外观） | 0.585（appearance-only） | — | — | **0.5808**（P4 清洁） | 同上 |
| Closed 主% / 覆盖惩罚% | 100 / 57.0（final；P3 52.5） | 100 / — | — | 100 / —（P4 同） | 100 / w/o repair 77.9（E.7） |
| P-Pen rest 中位% | 25.0 | 7.35 | 4.55 | **1.8** | v1 旧协议 45.41→0.67（不可并排） |
| P-Pen union 对计数% | 3.81（final） | — | 4.55 | — | — |
| union 穿透对象≤1 场景 | 3/9 | — | 0/9 | — | — |
| intra 自交清零场景 | — | 4/9 | **8/9** | — | — |
| 材质 ΔE | 41.62 | — | — | **25.77** | — |
| 边界 lighting | 未达（0.722/0.122） | — | — | 8/9 场景过（中位 0.228/0.214；聚合未达） | — |
| MLLM C/L/F（clean） | 1.00/1.00/1.00 | — | — | **1.000/1.074/1.037** | 4.22/4.07/4.70（Codex+BlenderMCP） |
| 真实域边界 lighting/scale/material/domain | Phase 7 未达/— | — | — | **lighting 过**；ΔE 40.4 记录；scale 1.94% 过；domain 0.371/0.362 记录 | — |
| 调用/场景 | 82.1（78–87） | 74.7 | 74.7 | **316.8**（220–570） | 197（R1）/1085（R6） |
| v1 delta（full−w/o_both） | +1.11 pp | — | — | **−20.75 pp**（软 |δ|≥20 达） | −44.74 pp（v1 Table 5，旧协议） |

- **F3④ 地板脚注（CP1 审查要求）**：F3④ 的 union 对计数地板（≤3.81%）是与 Phase 8
  final 的比较，本阶段 P1 已重测测量盒（跨测量代际：P1 重测 vs Phase 8 final），
  可比性脚注不得省略；F3② OCD 为同 run 修复前后（同代际）评估侧核对。
- v1 绝对值不并排（旧协议/旧定义）；只对照 delta 方向/幅度。

## 3. 各任务要点与诚实项（不追溯改判）

- **P0**：protocol v3 + gate_p9 冻结；DINOv3 权重钉死
  （`vit_base_patch16_dinov3.lvd1689m`，sha256 `1f9ed8a2…`，与 Phase 8 基线一致）；
  v1 delta 锁定 `full − w/o_both`（单测）；D1 基线见 `docs/phase9/p0_d1.md`。
- **P1**（`docs/phase9/measure_loop.md`）：根因纠正——Phase 8 57–80% fallback 实为并发
  进程 CUDA 缓存 OOM 致 SAM3 worker 失败（`docs/corrections/2026-12-24-gap-analysis-oom-attribution.md`；
  `docs/phase8/gap_analysis.md` 仅追加只读回链注记）；修复 gpu_lock 释放缓存 +
  `expandable_segments`。fallback 0/90=0.0%（另 low/untrusted 4/90=4.44%：layout07
  p3_dishwasher、layout09 countertop_microwave/refrigerator 回炉后 untrusted，
  layout09 p3_free_cylinder 回炉失败保留）；90/90 对象交付（Phase 8 88/90）；
  回炉 24 对象（先验未覆盖类目走点云尺度降级并记录）；故障注入 15/15 + 负样本 0。
- **P2**（`docs/phase9/joint_repair.md`）：CP1 硬约束落实——joint-range 收窄仅接受
  observed_motion 或 manifold3d E.6 几何不可行证明（无证据拒绝单测）；实际证据门控
  收窄 5 对象（03 range_oven、04 oven_microwave_stack、06 p3_microwave/p3_range、
  08 microwave；before/after limits 与 collision_intervals 见文档表）+ 1 zero-range
  固定关节编码修复（10 island_counter）；unrepairable：03 side_wall_base_cabinets
  rest 3 对（>0.08m，CP1 确认保留可接受）。跨对象修复严格累计信任区间+测量一致性，
  超界强制 P1 回炉（按对象去重）；对象 9/9 保留、负样本误修 0。副作用披露：Obj@25%
  0.2333→0.2222（layout02 0.3→0.2、06 0.4→0.3、10 0.3→0.4）。F3③ 8/9 过；F3① 0/9、
  ② OCD +0.56cm、④ union 4.55% 未达。
- **P3**（`docs/phase9/deep_orchestration.md`）：CP2 参数（max_rounds5/min3/critic4/
  120·7200/20·900/500 cap），每修复轮强制 P2 joint repair；9/9 scene_report passed；
  calls 2,851（均值 316.8；8/9 场景 220–306；layout10 因 6h watchdog 超时 --resume
  重跑实际 570 超 500 cap，成功进程 summary 370）；质量-调用曲线：Obj 0.2333(P1 75
  calls)→0.2222(317 calls)、Pair 0.0351→0.0101、OCD 84.57→87.84——深度不买摆位；
  机制：测量证据不变、确定性零调用 critic 驱动 scene gate/穿透而非摆位、P2 平移
  churn；论文锚点 197→0.583、1085→0.660 对照成文。标定（layout02 3 轮 139 calls）
  与全量曲线一致；未跑 1 场景模型 critic 备案试点。
- **P4**（`docs/phase9/visual_fidelity_v2.md`）：参数化逐 geom 基色+灯光（零纹理资产、
  无回贴）；DINOv3 0.5808（−0.004 vs 0.585）、ΔE 25.77（自 41.62 降但 >20）、lighting
  8/9 场景过（仅 layout05 失败，聚合 all=否）、MLLM 1.000/1.074/1.037、清洁审计 9/9
  过。自查修复亮度双计 bug 并披露。科学结论（p2s_design 审查固化）：**清洁口径
  参数化外观天花板 ≈0.58 DINOv3**；Phase 8 的 0.945 全靠回贴墙纸；真实杠杆是房间结构
  几何（墙/台面/部件细节），与 P3「深度不买摆位」互相印证，差距主因收敛为「测量/
  摆位残差 + 结构几何缺失」。
- **P5**（`docs/phase9/ablation_v1_retest.md`）：四臂机械重派生（零模型调用）；full/
  w_o_fitting/w_o_repair/w_o_both 指标全出；v1 delta **−20.75 pp**（符号负硬过，软
  ≥20pp 达），与 Phase 8 +1.11pp 方向翻转；F5① +0.0222<0.03、② 穿透对象差 +0.556<1
  未达；w/o repair Closed 仍 100%（水密修复现象仍未复现）。
- **P6**（`docs/phase9/real_photos_v5.md`）：YCB 5 组 v5：exe 100%（26/26）、calls 342
  （≤700/860）、3 轮完成无崩溃、C5 **1/5**（000050 过）；边界：lighting 过
  （0.085/0.278）、scale 1.94% 过、material ΔE 40.40 仅记录、domain 0.371/0.362 记录。
  Phase 7 F5 判定不追溯改判。
- **P7**（`docs/phase9/judge_and_audit.md`）：同源自评复评 9/9（gpt-6-luna，
  C/L/F 1.000/1.074/1.037，双列+偏置披露保留）；**终审重判 F7① 未达**（等价官方
  判分器 GPT-6 Astra 未获得；Astra 可得性调查记录：仅 gpt-6-luna 端点可用、未尝试
  公开获取）；DINOv3 权重一致（过）；v1 社区口径核对（过）；清洁审计 p2/p4 9/9
  几何+纹理双检通过（过）。F7 整体未达。

## 4. 机制与根因结论（本阶段科学交付）

1. **测量**：CUDA OOM 伪装的「测量算法失败」被根除后 fallback 0%；Obj +62% /
   Pair ×9.2，但残差仍是摆位/拟合（OCD 几乎不变）→ F1②③④ 未达。
2. **编排深度**：调用 ×4.2 不买质量增益（Obj 持平、Pair/OCD 回退）；场景门禁通过 9/9
   但测量残差未触及；深度是必要非充分，缺证据/ critic 深度。
3. **外观**：清洁参数化上限 ≈0.58 DINOv3；背景/房间结构几何是真实杠杆而非调色灯光。
4. **联合修复**：严格 GT-free 信任区间下可清 intra（8/9）但跨对象残余穿透难消、
   OCD 微升；证据门控 range 收窄合法但改变铰接范围（已披露 before/after）。
5. 差距五因收敛为：**测量/摆位残差 + 结构几何缺失 + 证据/critic 深度不足**；交接
   Phase 10 首选方向见 `docs/phase9/phase10_handoff.md`。

## 5. 清洁/防泄漏/防 trust-drop 审计

- 清洁审计（F7④）：`runs_p9/p4` 与 `runs_p9/p2` 9/9 geometry_clean+texture_clean 通过；
  P4 `appearance_params.json` 声明 `procedural_textures=[]`、`observation_pixels_baked=false`；
  `p8_backdrop` 未进任何 Phase 9 运行；观测像素仅进入 P4 低维基色/灯光参数。
- GT-free：P1/P2/P3 运行期只用无 GT 信号（P2 目标/接受准则 GT-free；OCD 仅评估侧）；
  运行入口 GT 防泄漏断言沿用。
- 防 trust-drop：P2 对象 9/9 全保留（前后 id 相等）、负样本误修 0；P3 轮次未删对象。

## 6. 基础设施与预算

- **看门狗**：全部长命令经 `tools/watchdog/watchdog.py run` 包装；会话状态 working/
  decision_point/done 维护；Stop hook/SessionStart hook 启用（工程内 `tools/watchdog/`
  协议，`docs/phase1/watchdog.md`）。
- **原生崩溃修复**：多轮 MuJoCo renderer 在进程内二次初始化触发 libc++abi
  recursive static init；根因 MUJOCO_GL 未在外部预置，修复 tools/run.sh/runner 默认
  `MUJOCO_GL=egl`；`--resume` 可复用已创作对象（layout10 超时续跑实测 10/10 对象复用）。
- **预算（CP0 批准 F2 2250–4500、F6 ~700/860、总典型 3000–5400 最坏 ≤7500）**：
  P3 实际 2,851 calls（layout10 含续跑重复 570；无续跑 ≈2,651）；P6 实际 342（预算
  700/860）；标定 248（含两次崩溃恢复）；其余 P1 672、P4 MLLM 27、P7 官方判分 27；
  总计 ~4,167 calls，在典型区间内；F2 layout10 单场景超 500 cap 如实记未达。
- 墙钟：P1 5922s；P2 331s×2；P3 21600s（超时）+3995s 续跑；P4 322s（终轮）；
  P6 5128s；P7 120s；D1 基线两次各 ~27min（见 §7）。

## 7. D1 回归（基线/最终）

- P0 基线（`docs/phase9/p0_d1.md`）：run1（`0c8141f`）ok=true 580 passed/30 skipped；
  修复 association 排序回归（`01d5fec`）后 run2 ok=true 599 passed；compare **ok=true**
  （notes：新增 Phase 9 单测致计数不同）。
- **最终 D1 回归**（`/mnt/E/pixel2sim/regression_p9/final/`，watchdog `p9-d1-final`）：
  - run1（commit `8d5d08f`）：ok=true，1608.7 s；unit **600 passed / 30 skipped /
    0 failed**（631 collected）；benchmark 30/30；scenes 5/5；objects 20/20
    （physics 10/20 与 Phase 7/8 一致）。
  - run2（commit `a27717e`，含 F7 终审重判新增单测）：ok=true，1615.4 s；unit
    **601 passed / 30 skipped / 0 failed**；其余各层同 run1。
  - `comparison.json`：**ok=true**（benchmark/scenes/objects 逐项一致；unit ok=true，
    notes：两跑间测试套件新增 1 条 F7 自评判分门禁单测，计数/收集清单不同，均 0 失败）。
  两跑期间仅文档/gate 配置与单测改动，未改 D1 被测算法路径；D1 最终回归通过。

## 8. 对外复述纪律

- 只引用清洁口径数字；Phase 8 含背景层 0.945/4.67 等仅作构造性上限参考，永不并排/
  不进判据；v1 绝对值不并排；F3④ 地板脚注（跨测量代际）必带；MLLM 自评偏置披露；
  未达项（F1–F6）不淡化；CUDA OOM 归因更正引用 corrections 文档。

## 9. 合并与推送

- 用户于 2026-12-24 明示：**批准将 `phase9` 合并入 `main`、推送并删除分支**；同时明示
  **维持 F7① 未达**（gpt-6-luna 同源自评不构成官方等价判分器，例外开关保持关闭）。
- 分支 `phase9` 已先行推送 origin；用户批准后 `phase9` 合并入 `main`（merge commit
  **`6a2e2ef`**，父 `2616d0a` + phase9 `baa77c5`），推送 `origin/main`
  （`79de6e3..6a2e2ef main -> main` 成功），删除远端 `phase9` 与本地 `phase9`
  （仅保留 `main`，工作树干净）。合并/推送结果同步记录于台账
  `~/robot/pixel2sim_phase9_Complete.md`。
