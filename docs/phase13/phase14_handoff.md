# Phase 13 → Phase 14 交接

- 阶段：Phase 13（分支 `phase13`，自 `main@c220d29`；计划 v2 修订版 sha256
  `0104468a…`）；收官日期 2026-12-25/26。
- 文档：`docs/phase13/{protocol,bridge_table,obb_gate_matrix,texture_audit_spec,
  f4_prereg,plan_conformance_checklist,entity_level,texture_prior,real_photos_v9,
  perception_ceiling,closeout_assessment,acceptance_report,phase14_handoff}.md`；
  冻结 `docs/phase13/{p0_freeze,freeze_verify}.json`；D1 `docs/phase13/p0_d1.md`
  （见 `runs_p13` 回归记录）。
- 运行根：`/mnt/E/pixel2sim/runs_p13/{p0,p1,p1_baseline,p1_refine,p2,p3,p3_work,
  p4,p5,p7}`；回归 `/mnt/E/pixel2sim/regression_p13/{baseline,final}`。
- 数据：`/mnt/E/pixel2sim/datasets/textures/`（PolyHaven CC0 72 样本 +
  `manifest_phase13.json`，sha256 `99631ec6…`；来源 URL/许可/文件哈希齐备）。

## 1. 本阶段关键结论（诚实版）

- **总体判定：未达论文基线档**（全量 Obj 0.3333 <0.42；DINOv3 0.6605 ≥0.65 首次
  达标但档线需二者同达）。F1/F2/F3 硬未达、F4 过、F5 完成。
- **F3（重大里程碑）**：YCB C5 **3/5 首次达标**（000050/000049/000051）；
  双基线归因：消除 OBB 负迁移 +1（门控拒 12 个有害候选，含 0.775/0.631 m）；
  组合拳净增益 +2（trust-interval 平移 + ±15° yaw 碰撞约束全局优化）；
  lighting 5/5 all-pass（0.0682）；材质 ΔE 36.95 >28 未达（F3 唯一未达硬项）；
  规划三列：管线 1.0/命中 1.0/0 calls、冷启动 0.469（10 calls）、裸 0.352 披露。
- **F2**：combo 交付臂 DINOv3 **0.6605**（+0.0497，首破 0.65）、ΔE 30.03、
  lighting 4/9 未过；公开纹理先验库 3 类×24 样本 + 参数哈希/使用证明，但留出
  残差 0.40–0.69 >0.15 未达；四查 9/9、RSI 9/9、覆盖不回退；CP1 停止调优。
- **F1**：实体层（语义分配/containment 合并/实体组覆盖记账）上线，指标与 P12
  基线相同（全量 Obj 0.3333/同集 0.5263/Pair 0.0576/OCD 80.25/份额 0.8269/
  覆盖 47.83%）；11 合并组、5 split 提案未物化（CP1 从严 F1⑥ 未达）；
  containment_refine 臂因 Pair/同集 Obj 回退被防取舍护栏回退（负结果）。
- **F4 感知双臂**：复现臂（VGGT-Omega-1B-512 + MoGe-3-ViTL 冻结协议）
  0.3333/0.5263/80.25/0.8269；**oracle 感知上界臂**（GT 相机/深度/掩码上界实验，
  仅分栏；真实强感知将落在复现臂与上界之间，不表示可获得实际增益）0.3778/
  0.5614/60.38/0.7845；预注册判据：Obj 差 +0.0444<0.05、份额差 −0.0424>−0.05 →
  `method_gap_dominant` + `no_material_share_improvement`；即使 oracle 上界仍
  <0.42 → 方法/实体层差距为主。
- **预算**：实际 10 receipts（冷启动规划探测；对象规划复用 v8 冻结缓存 0 calls；
  双臂 0；HB 0）；典型 832 / 最坏 ≤1,700 内大幅结余。

## 2. 诚实项/遗留（传递 Phase 14）

1. **全量 Obj/覆盖/份额主桶**：34/90 GT 未匹配 + authored 网格面积/测量误差；
   P4 证明换感知底座（oracle）仅 +0.0444 Obj，不足补齐；需对象级重作者/网格重建
   或实体 split 物化（需预算授权）。
2. **真实域 C5 残余**：000055（13.3%）与 000057（6.7%）在 trust interval 内碰撞
   求解无法完全分离；可做规划候选筛选/修复轮增强（低成本）。
3. **材质/光度**：合成 ΔE 30.03/lighting 4/9 未过（纹理-光度取舍）；真实域 ΔE
   36.95 >28；先验库留出 0.40–0.69 >0.15（公开纹理类内方差）。
4. **实体 split 物化**：需网格重写/重切（P1 预算外）；当前仅提案+反事实（+0.022
   Obj 上限，仍 <0.42）。
5. **HB 对照**：carried reference（P10 HB v1），非同期控制；同期重跑需另批 +326。
6. **官方 PartNet/PBR 数据集**：沿用 P12 PartNet 77 SINGAPO 清单与资产差异脚注；
   公开纹理源已扩充至 PolyHaven CC0（72 样本，manifest 全哈希）。

## 3. 建议的 Phase 14 方向

1. **第一杠杆：实体层方法差距**——对象级重作者/网格重建预算（或 split 物化）
   直接攻 GT 实体覆盖率与覆盖；实体层方法/语义分配改进（六轮归因闭环：非感知
   底座、非编排、非调参，是实体层/方法本身）。
2. 低成本：真实域残余 2 场景（000055/000057）碰撞/规划候选筛选；C5 机制常态化。
3. 中期：材质-光照联合标定攻 ΔE/lighting；先验库子类混合模型。
3. 或收敛封存：以 Phase 13 终态（C5 3/5、DINOv3 0.6605、三发现入档）收尾。

## 4. 补正与偏差记录

见 `docs/phase13/acceptance_report.md §7`（计划修订重快照、P1 split 未物化 CP1
从严、P2 留出未达、P3 缓存复用+冷启动探测、P4 oracle 感知诊断臂、CP1/CP2 跨会话
确认）；同集/全量双列见 `runs_p13/p7/same_set_columns.json`。
