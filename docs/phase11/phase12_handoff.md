# Phase 11 → Phase 12 交接

- 阶段：Phase 11（分支 `phase11`，自 `main@b57b4de`；计划 v1）；收官日期 2026-12-25。
- 文档：`docs/phase11/{protocol,measure_precision,measure_precision_fix,
  appearance_closure,layout_optimize,real_photos_v7,partnet_artic,
  closeout_assessment,acceptance_report,p0_d1,phase12_handoff}.md`；
  冻结 `docs/phase11/p0_freeze.json` + `freeze_verify.json`。
- 运行根：`/mnt/E/pixel2sim/runs_p11/{p0,p1,p2,p3,p4,p4_work,p5,p6}`；
  回归 `/mnt/E/pixel2sim/regression_p11/{baseline,final}`。
- 数据：`/mnt/E/pixel2sim/datasets/partnet_mobility/`（pilot-500 归档 440,660,164 B，
  实测 sha256 `284f0fe3…` 与镜像 README `940b218c…` 不一致，见下）。

## 1. 本阶段关键结论（诚实版）

- **总体判定：未达论文基线档**（Obj 0.3333 < 0.419 且 DINOv3 0.5848 < 0.65）。
  F1/F2/F3/F4 硬未达；F5/F6 完成（F6 收尾项见验收报告 §1.1）。
- **P0 测量精度分解**：57 匹配对象测量误差均值 0.909 m；主桶=先验裁剪/升级位移
  52.7% + 实体尺度错配 37.9%；邻接对偏移基线 1.371 m（58/134 匹配对）。
- **P1 负/持平**：深度一致性+不确定性加权多视图盒+多假设在保守采纳下持平
  （Obj 0.3333/OCD 86.34/份额 0.8396[plan 公式；legacy 0.7868]），全量重拟合变差（分配翻转）；点云非瓶颈。
- **P2 主假设负结果 + 三部曲**：structure_only −0.0018、object_only +0.0018、
  lighting_only +0.0003、full +0.0035（DINOv3 0.5813→0.5848）；ΔE 29.55（lighting
  28.62）；覆盖 46.52%；程序化原语范式 DINOv3 上限≈0.58，差距在部件级几何+纹理。
- **P3 部分改善**：保守全局松弛 Obj 0.3333 持平、OCD 86.34→81.82、邻接中位
  1.371→1.229 m（降 10.4%，未达 ≥50% 双条件）；Pair 0.0475 未达；完整松弛 Obj 0.244–0.267（trade-off）。
- **P4 真实域**：YCB v7 C5 **1/5**（000057 过）、exe 100%、calls 332、material ΔE
  26.98（≤28 过）、lighting 未过（000051 单场景 0.4122）；规划稳定性管线 Jaccard
  **1.0**（缓存+去重），裸 LLM 0.552 均值（0.333–0.667）强制披露；P3 保守迁移
  000049 P-Pen 20→10%、000057 保持 C5；HB 沿用 P10 HB v1（2/5）。
- **P5 过**：PartNet-Mobility 落位 + 12/12 对象 E.6 实测（rest P-Pen 0%、any-state
  1/12）；range IoU 扩展全 range 收窄对象 7 对象 11 关节均值 0.1987（layout08
  range_oven sweep 1→7 异常）；Astra 软项未获得。

## 2. 诚实项/遗留（传递 Phase 12）

1. **测量先验/尺度**：fixture_priors 区间（形式命中 100% 但区间错裁）+ 实体尺度
   估计是下一杠杆（52.7%+37.9% 主桶）；覆盖 46.52% 需对象覆盖/结构检出（layout03
   无结构）与语义分配。
2. **视觉**：DINOv3 0.58 天花板；若继续攻需部件级几何细节+纹理真实感（可能需模型
   生成纹理/更细程序结构），成本高收益待评估；合成域 ΔE 29.55 距 ≤20 仍需纹理/
   逐部件语义材质。
3. **布局/Pair**：已匹配对偏移误差由测量主导 >1 m；纯几何松弛不足；需与测量/
   实体尺度或邻接先验（类别共现/支撑关系）结合。
4. **真实域**：C5 1/5（残余穿透 + 规划裸方差）；lighting 边界 000051 退化（逐视角
   曝光感知标定）；HB 沿用。
5. **PartNet 来源差异**：归档实测 sha256 与镜像 README 声明不一致（`284f0fe3…`
   vs `940b218c…`），仅内部评测；对外引用必须脚注；如需正式基准须获取官方
   `sapien-sim/PartNetMobility` 授权数据。PartNet visual 网格含大量非闭合组件
   （E.6 不补洞，仅闭合流形参与求交），GT 资产 E.6 与论文重建资产评测不等价。
6. **D1/合并**：最终 D1 与合并状态见验收报告 §7–§8；冻结校验 ok=true（原 6 文件零修订；2026-12-25 审计后 4 项补正经 `p0_freeze.json::amendments` 记录，阈值数值未改；见 `docs/phase11/execution_deviations.md`）。
7. **遗留用户侧**：Phase 12 是否继续及范式选择（见收官评估 §4）；远端推送若
   需要凭证由本阶段收尾处理（见验收报告 §8）。

## 3. 建议的 Phase 12 方向

1. 低成本：fixture_priors 区间校准 + 实体尺度估计（直接主桶）；真实域穿透修复
   增强 + lighting 逐视角/曝光感知标定或保守门控；规划稳定性候选筛选（降低裸方差）。
2. 中期：PartNet-77 官方数据 + 重建管线接入；部件级几何/纹理细节（若目标 DINOv3
   ≥0.65）。
3. 高成本/高风险：模型生成纹理或模型换代（计划范围外，需用户批准）。
4. 或停止扩张：以 Phase 11 诚实终态收尾（全部负结果与机制入档）。

## 4. 2026-12-25 补正与偏差记录

- 计划修订时序与全部执行偏差（F1④ 公式/F3② 双条件/F6 档线/F4 额外 lighting 硬检查/
  P1 无 OBB/尺度校正/appearance_attribution 文件/P1 迁移跳过/裸规划 Jaccard 0.552/
  PartNet pilot-500 镜像）见 `docs/phase11/execution_deviations.md`；
  Phase 10 同类记录见 `docs/corrections/2026-12-25-phase10-execution-deviations.md`；
  后续轮次强制对照 `docs/plan_conformance_checklist.md`。
