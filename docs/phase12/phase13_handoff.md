# Phase 12 → Phase 13 交接

- 阶段：Phase 12（分支 `phase12`，自 `main@f937b85`；计划 v2 sha256 `0963d7f7…`）；
  收官日期 2026-12-25/26。
- 文档：`docs/phase12/{protocol,plan_conformance_checklist,prior_scale,obb,
  parts_textures,layout_v2,real_photos_v8,instrument_benchmark,debt_reconciliation,
  closeout_assessment,acceptance_report,phase13_handoff}.md`；冻结
  `docs/phase12/{p0_freeze,freeze_verify}.json`；D1 `docs/phase12/p0_d1.md`。
- 运行根：`/mnt/E/pixel2sim/runs_p12/{p0,p1,p1_prior_only,p1_scale_only,p2,p3,p4,p5,
  p5_work,p6,p7}`；回归 `/mnt/E/pixel2sim/regression_p12/{baseline,final}`。
- 数据：`/mnt/E/pixel2sim/datasets/partnet_mobility/singapo77/`（SINGAPO test 77
  清单 + 前 12 对象 object.json/objs + 请求/响应记录；官方 SAPIEN `sapien-sim/
  PartNetMobility` 为 manual gated 未获得）。

## 1. 本阶段关键结论（诚实版）

- **总体判定：未达论文基线档**（Obj 0.3333 <0.42；Scene DINOv3 0.6108 <0.65）。
  F1/F2/F3 硬未达、F4 硬未达（C5 0/5、材质 35.77；lighting 5/5 all-pass 与规划双列过）；F5/F6 完成。
- **F1 先验/尺度**：prior_calibration（无监督校准 + 低置信不裁剪）是有效杠杆
  （OCD 86.34→79.83 cm、份额 0.8396→0.8235）；scale_refit 为负贡献（88.03/0.8338）；
  OBB 补课使 Pair 0.0475→0.0576（+1 对）；F1 终值 Obj 0.3333 / Pair 0.0576 /
  OCD 80.25 / 份额 0.8269（56 匹配，丢 layout06 stack_2 已披露）。
- **F2 部件+纹理**：RSI 部件 9/9 场景 199 部件（+0.0057 DINOv3，覆盖 +1.06pp）；
  builtin 参数纹理 +0.0200 DINOv3；full DINOv3 0.6108（+0.0260）、ΔE 30.28（+0.74）、
  lighting 全过被破坏；纹理强度甜点不存在（ΔE 地板 >29.55）→ 纹理-光度取舍定案；
  覆盖 47.58%（<60%）。
- **F3 布局 v2**：6 渐进臂全未过 Obj/OCD 护栏 → 回退 F1 几何（护栏成功案例）；
  Pair 0.0576、邻接同集 1.290 m（56/58 冻结对，降 5.95%）；copypose 规则实现/单测/
  日志/集成完成。
- **F4 真实域**：YCB v8 C5 **0/5**（measure 迁移前 1/5）、可执行 100%（27/27）；lighting 修复成功（**5/5 all-pass**，聚合 0.1197；000051 0.4122→0.120）；材质 ΔE **35.77**（>28 未达）；规划管线 Jaccard 1.0/重复 0，裸 0.352（0.25–0.50）披露；P1/P2 迁移真实域为负结果（OBB 中心偏移伤穿透，C5 1/5→0/5）；限流重跑 1 批与 rescore 修正如实披露。
- **F5 基准卫生：过**。仪器归档（Umeyama 零切换）；PartNet 77 SINGAPO 清单 + 12/12
  E.6 实测（rest/any 0/12；开放网格未测披露；资产差异 + pilot-500 sha256 脚注）；
  range_oven 闭环（零范围关节 `range="0 0"` 被 MuJoCo 视无限 + 脚柱嵌入；7→4 复现；
  range IoU 0.453 可信；定性入档不追溯）。

## 2. 诚实项/遗留（传递 Phase 13）

1. **Obj/覆盖/语义分配主桶**：先验校准与 OBB 只回收 ~6.5 cm OCD 与 +1 对 Pair；
   Obj 0.3333、覆盖 47.58% 主要由未匹配 GT（90−56=34 对象）与语义分配主导；需实体
   级合并/覆盖与语义分配层。
2. **视觉**：DINOv3 0.6108；部件+纹理有增益但 ΔE/lighting 回退且无甜点；若继续攻
   ≥0.65 需更细部件几何/更强程序化纹理或新范式（成本高，范围外需批准）。
3. **布局/Pair**：GT-free 松弛反复被护栏阻断；邻接偏移由测量误差主导；需测量/实体
   层或更强邻接先验。
4. **真实域**：C5 0/5 与材质 35.77 未达；OBB 迁移负结果（需信任门控/回退）；残余穿透与裸 LLM 规划方差（0.352）仍是主要问题。
5. **PartNet 官方数据**：官方 SAPIEN gated 未获得（manual gated，已记录）；当前
   PartNet 数字为 SINGAPO 77 清单 + GT 资产 E.6 口径，对外引用必须脚注资产差异与
   pilot-500 sha256 差异。
6. **纹理/渲染**：MuJoCo builtin 纹理在 triplanar/多面映射下改变合成 ΔE/lighting；
   若要纹理级真实感需材质/渲染器层升级（清洁纪律内可行方案待评估）。
7. **遗留用户侧**：Phase 13 是否继续及范式选择（见 closeout_assessment §5）；当前
   合并/推送状态见 acceptance_report §8。

## 3. 建议的 Phase 13 方向

1. 低成本：真实域 C5/穿透收尾（规划候选筛选、修复轮增强）、lighting 维持 balanced；
   P1 prior_calibration + P2 OBB 常态化。
2. 中期：实体级合并/覆盖与语义分配改进；PartNet 官方数据申请与重建管线；部件/
   纹理程序化强度与光度联合校准。
3. 高成本/高风险：模型换代或模型生成纹理（范围外，需用户批准与清洁纪律裁定）。
4. 或停止扩张：以 Phase 12 诚实终态收尾。

## 4. 补正与偏差记录

见 `docs/phase12/acceptance_report.md §7.1`（CP 时序、P5 限流重跑 1 批、既有审计
单测契约更新、匹配集合迁移、D1 机制化）；同集/全量双列见
`runs_p12/p7/same_set_columns.json`。
