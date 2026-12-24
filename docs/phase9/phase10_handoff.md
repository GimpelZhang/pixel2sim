# Phase 9 → Phase 10 交接

- 阶段：Phase 9（分支 `phase9`，自 `main@79de6e3`）；完成日期 2026-12-24。
- 文档：`docs/phase9/{protocol,measure_loop,joint_repair,deep_orchestration,
  visual_fidelity_v2,ablation_v1_retest,real_photos_v5,judge_and_audit,p0_d1,
  acceptance_report,phase10_handoff}.md`；勘误
  `docs/corrections/2026-12-24-gap-analysis-oom-attribution.md`。
- 运行根：`/mnt/E/pixel2sim/runs_p9/`（`p1,p2,p3,p3_calib,p4,p6,p6_work,p7`；
  `final_gate.json`）；D1 回归 `/mnt/E/pixel2sim/regression_p9/{baseline,final}`。

## 1. 本阶段关键结论（诚实版）

- **F7 未达（硬，终审重判）**：F7① 官方等价判分器（GPT-6 Astra/等价物）未获得，
  仅同源 gpt-6-luna 自评 9/9（C/L/F 1.000/1.074/1.037，双列+偏置披露合规保留）；
  F7② DINOv3 权重一致（过）、③ v1 社区口径核对（过）、④清洁审计 p2/p4 9/9 过。
  用户例外通道：明示接受 gpt-6-luna 为官方等价判分器可改判 F7①=过（当前未获明示）。
- **F1–F6 未达（硬）**，如实：
  - F1：fallback 0%（root cause CUDA OOM 修复）过；Obj 0.2333/Pair 0.0351/OCD 84.57
    未达（但 Obj +62%、Pair ×9.2 vs Phase 8）。
  - F2：深度编排 calls ~317（×4.2）后 Obj 0.2222/Pair 0.0101/OCD 87.84——不买摆位；
    layout10 570 calls 超 500 cap（6h watchdog 超时续跑开销）。
  - F3：intra 清零 8/9 过、rest 地板 4.55%≤10 过、负样本 0/防 trust-drop 过；
    union 对象≤1 场景 0/9、OCD +0.56cm、union 4.55%>3.81 未达。
  - F4：清洁参数化 DINOv3 0.5808（−0.004）、ΔE 25.77、lighting 8/9 场景过（聚合否）、
    MLLM 1.0/1.074/1.037；清洁断言过。
  - F5：v1 delta −20.75pp（符号负硬过、软 |δ|≥20 达）；full−w/o fitting Obj +0.0222
    与 w/o repair 差 +0.556 未达。
  - F6：YCB C5 1/5 未达；lighting 过、exec 100% 过；material ΔE 40.4 记录。
- **核心机制结论**：差距主因收敛为**测量/摆位残差 + 结构几何缺失 + 证据/critic
  深度不足**；纯调用深度与调色/灯光不是杠杆（参数化外观天花板 ≈0.58 DINOv3；P3 曲线
  在 3 轮已平；P8 0.945 全靠回贴墙纸）。
- **纠正**：Phase 8 fallback 归因由「SAM3 关联失败」更正为并发进程 CUDA 缓存 OOM
  （corrections 文档；Phase 8 数字/判定不回改）。
- **工具/基建沉淀**：measurement recheck/association 升级、gpu_lock CUDA 缓存释放、
  joint_repair（GT-free 目标/信任区间/证据门控 range 收窄/zero-range 编码修复）、
  deep_mode coordinator + deterministic critic + 每轮 joint repair + --resume、
  fit_materials 参数化外观、clean_render_audit、官方判分 runner、gate_p9/final_gate、
  MUJOCO_GL=egl 预置（修多轮 renderer libc++abi 崩溃）。

## 2. 诚实项/遗留（传递 Phase 10）

1. **测量/摆位残差**：Obj 0.222–0.233、Pair 0.010–0.035、OCD 84.6–87.8；残余 4/90
   low/untrusted（layout07 p3_dishwasher；layout09 countertop_microwave/refrigerator/
   p3_free_cylinder 回炉失败）；回炉先验未覆盖类目 点云尺度降级。
2. **结构几何缺失**：无房间墙体/地板/台面/部件细节几何；P4 参数化上限 ≈0.58 DINOv3；
   任何回贴背景层永不进判据（构造性上限参考）。
3. **P2 range 收窄语义变化**：5 对象铰接活动范围据 E.6 几何不可行证明收窄
   （range_oven -1.57→-0.169；oven_microwave_stack -1.5→-1.084；p3_microwave
   -1.5→-0.047；p3_range -1.5→-0.023；microwave 1.57→0.078），并披露 range IoU/
   铰接指标语义变化；island_counter 固定关节编码修复。unrepairable：layout03
   side_wall_base_cabinets（rest body-drawer 3 对 >0.08m）。
4. **P2 修复副作用**：严格 GT-free 信任区间平移伤摆位（Obj 0.2333→0.2222，layout02
   0.3→0.2），OCD 均 +0.56cm；跨对象残余穿透 unresolved 2–114/场景。
5. **P3 质量-调用曲线平坦/回退机制**；layout10 570 calls 超 cap（续跑重复）；
   deterministic zero-call critic 无视觉/摆位证据；1 场景模型 critic 试点仅备案未跑。
6. **P5**：w/o repair Closed 100% 现象未复现；Ab 区分度除 v1 delta −20.75pp 与 OCD
   差异外仍弱；v1 绝对值为旧协议变体不可并排。
7. **P6**：YCB C5 1/5（<3/5），残余穿透 P-Pen 6.7–33.3%/maxpen −0.156；material ΔE
   40.4 记录；Phase 7 F5 判定不变。
8. **相机/VGGT-Ω/MoGe-3 误差**（先阶段遗留：layout10 重投影 11px、平移 0.058m）仅做
   鲁棒性处理与披露，未换模型。
9. **D1 最终回归**结果见 `docs/phase9/acceptance_report.md` §7 / 台账。

## 3. 建议的 Phase 10 方向（候选，按优先级）

1. **结构几何/房间重建**：从 RGB-only 估计墙体/台面/地板等参数化结构（多视图
   几何 + 深度一致性，非回贴），填补 DINOv3/材质差距的真实杠杆；清洁纪律下评估。
2. **测量证据升级**：更强多视图关联/分割与重测策略（如 VGGT/MoGe 升级、跨视图
   特征匹配、尺度先验覆盖扩展）；残余 low/untrusted 与回炉失败对象处理。
3. **带证据的 critic**：模型视觉 critic（1 场景 ≤5 calls 试点已备案）对比确定性
   critic；质量-调用曲线需能驱动摆位/测量而非仅 scene gate。
4. **真实域规模化**：YCB 5 组 C5 1/5 → 提升（残余穿透/最大穿透）；可选 HB 对照未跑。
5. **对象级 PartNet-Mobility-77 / E.6 基准**（本阶段未跑）；AOR 指标细化。
6. **铰接语义**：range 收窄后的 range IoU/运动能力评测（articulation benchmark）补齐。
7. **D1/回归**：原生 libc++abi/EGL 崩溃以 MUJOCO_GL=egl + resume 缓解，可固化到
   更多 runner；watchdog 6h 超时预算按任务调整或分段。
