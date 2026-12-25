# Phase 14 → Phase 15 交接

- 阶段：Phase 14（分支 `phase14`，自 `main@3e722ed`；计划 sha256
  `5ace719a…`）；收官日期 2026-12-25/27。
- 文档：`docs/phase14/{protocol,bridge_table,f4_prereg,plan_conformance_checklist,
  entity_coverage,photometric,real_photos_v10,method_arm,closeout_assessment,
  acceptance_report,phase15_handoff}.md`；冻结 `docs/phase14/{p0_freeze,
  freeze_verify}.json`；D1 `docs/phase14/p0_d1.md`（最终 D1 见验收报告）。
- 运行根：`/mnt/E/pixel2sim/runs_p14/{p0,p1,p2,p3,p3_work,p4,p5}`；回归
  `/mnt/E/pixel2sim/regression_p14/{baseline,final}`。
- 数据：`/mnt/E/pixel2sim/datasets/textures/`（`manifest_phase13.json` 72 样本 +
  `manifest_phase14.json` 新增 62 CC0 样本，共 wood 48/stone 48/fabric 38）。

## 1. 本阶段关键结论（诚实版）

- **总体判定：未达论文基线档——DINOv3 已过（0.6585≥0.65），档线只差全量 Obj 一项（0.3333<0.42，差 0.087）**。
  F1/F2/F3/F4 硬未达、F5 完成（合并动作见验收报告）。
- **F3（重大里程碑）**：YCB C5 **5/5 全过**（000055/000057 双修：精确
  `mj_geomDistance` 碰撞求解在冻结信任区间内 3 步/1 步解决；相对 P13 冻结基线
  3/5 净增益 +2）；lighting 5/5 all-pass（0.1142）；材质 ΔE 34.85 >28 未达；
  规划三列：管线 1.0/命中 1.0/0 calls、冷启动 0.4833（10 calls）、裸 0.352 披露；
  OBB 门控沿用（单测 11 passed、覆盖 1.0）；P1 迁入 0 位移披露。
- **F2**：光度标定（逐几何色参 + 曝光/环境光）把 lighting 5/9→9/9、ΔE
  30.05→24.30；CP1 有界强度扫掠（0/1/2/3/5）无可达交集（ΔE 地板 ~24.3>20；
  DINOv3 1–3 轮 ≥0.65，交付臂 sweep_it3 0.6585）；
  先验库 v2 留出残差 0.209/0.225/0.473 >0.15；CP1 有界强度扫掠见
  `photometric.md`（前沿无交集，STOP）；F2 覆盖基线口径冻结 47.825% 披露。
- **F1**：GT 未匹配分解闭环（90 GT）：wrong_assignment **56/90** 主桶（占用 30 +
  中心超容差 26）、unmeasured 2、unplanned 2、unassigned 0；5/5 分裂提案几何物化
  （12 闭合子网格）但护栏拒采纳（Pair 0.0576→0.0475）；merge_refine 通过（OCD
  79.95）；邻接模型退化回退；交付臂 Obj 0.3333/覆盖 47.83%/份额 0.8263/Pair 0.0576
  /邻接 1.290 —— F1 ①②③⑥ 未达，④⑤ 与上线项过。
- **F4 方法臂**：同感知同仪器组合臂净增益 **0.0000 < +0.05**（不超 oracle 上界参照
  +0.0444）→ 方法杠杆定量不足，硬未达如实。
- **预算**：实际 10 receipts（冷启动规划探测；对象规划复用 v9 缓存 0；其余确定性/
  渲染）远低于典型 552 / 最坏 1,000；修复轮 1/场景 ≤3；纹理扩样 +62 ≤72 无模型调用。

## 2. 诚实项/遗留（传递 Phase 15）

1. **全量 Obj/覆盖/Pair/邻接主桶**：wrong_assignment 56/90（30 占用 + 26 中心误差）；
   实体层轻量机制三臂（split/merge/adjacency）净增益 0 或回退；需对象级重作者/
   测量底座重建或分配算法重设计（需 CP0 预算授权）。
2. **光度三约束前沿互斥**：DINOv3×ΔE×lighting 同臂无可达交集（详见 sweep）；
   先验留出 0.209–0.473 >0.15；需新纹理/材质范式或综合目标。
3. **真实域材质 ΔE**：34.85 >28（色度护栏采纳 2/5）；需几何/光照联合。
4. **规划补全候选**：图像证据审计 9 场景检出未覆盖区域（含 coffee_machine ×2
   未规划）；规划完备性 prompt/流程已入代码，候选 authoring 需授权预算。
5. **C5 求解器泛化**：`solve_scene_distance` 可常态化为真实域标准步骤，建议在
   HomebrewedDB/新场景做泛化检验。
6. **跨臂基线教训**：F2 覆盖基线冻结混用 P1 臂 47.825% vs F2 臂 47.58%；教训：
   冻结时逐臂标定，不得跨臂混用。

## 3. 建议的 Phase 15 方向

**五天花板谱系**：① 编排（P9）→ ② 模型 critic（P10）→ ③ 外观程序化原语
DINOv3≈0.58（P11/P12）→ ④ 感知 oracle 上界 +0.0444 Obj（P13 F4）→ ⑤ 程序化
纹理+光度标定 ΔE 地板 ≈24.3（P14 P2）。五个范式天花板已定界；**档线只差 Obj /
主桶 wrong_assignment 56/90**——Phase 15 增量须来自新范式（对象级重作者/测量
底座重做/分配重设计），同类微调空间耗尽。

1. **测量/几何底座重做（第一杠杆）**：针对 wrong_assignment 主桶的对象级重作者/
   网格重建预算与分配重设计；F4 已证轻量实体机制净增益 0。
2. **光度-语义联合目标（高风险，或止损）**：前沿互斥已定量；若续做需新材质/渲染
   范式或 DINO 条件化先验选择；否则以 Phase 14 终态入档。
3. **C5 机制常态化 + 泛化检验**：把精确几何碰撞求解纳入标准真实域管线。
4. **或收敛封存**：Phase 14 终态（C5 5/5、lighting 9/9、DINO 0.6585、frontier
   无可达交集、wrong_assignment 主桶）已可诚实收尾。

## 4. 补正与偏差记录

见 `docs/phase14/acceptance_report.md §7`（CP1/CP2 判读、split 已物化未采纳、CP1 有界
强度扫掠、F2 覆盖基线口径冻结披露、P1 邻接规则消融与回退、P3 外观护栏采纳 2/5、
v9 计划缓存复用+冷启动 10 calls、P4 净增益 0.0000）。
