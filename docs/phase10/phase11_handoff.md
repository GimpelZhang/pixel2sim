# Phase 10 → Phase 11 交接

- 阶段：Phase 10（分支 `phase10`，自 `main@e32e7a7`）；计划 v2（`~/robot/pixel2sim_phase10_plan.md`）。
- 文档：`docs/phase10/{protocol,placement_residual,placement_refine,
  room_structure,measure_evidence,model_critic_pilot,judge_artic,
  real_photos_v6,acceptance_report,phase11_handoff,p0_d1,runner_norm}.md`；
  更正 `docs/corrections/2026-12-24-eval-assignment-instrument.md`。
- 运行根：`/mnt/E/pixel2sim/runs_p10/{p0,p1,p2,p3,p4,p5,p5_work,p6,p7}`；
  回归 `/mnt/E/pixel2sim/regression_p10/{baseline,final}`。

## 1. 本阶段关键结论（诚实版）

- **仪器修正（P0 新增，第 7 个假通过隐患修复）**：eval assignment 修道 E.3.3 语义
  兼容（`semantic_v2`：类目兼容表 + IoU 平票 + 大框吞并修复），双列基线重算；
  GT 命中 44/90→52/90；P3 后 57/90。修正仪器基线 Obj 0.2333 / Pair 0.0101 /
  OCD 98.40 cm；历史列保留（0.2222/0.0101/87.84）；Phase 8/9 封存判定不追溯改判。
- **F1 摆位/映射（硬未达）**：P1 确定性精化（自由探针多视角颜色分量重测 + 夹具证据
  共识盒精化 + 装配中心闭环，零模型调用）使 Obj **0.2333→0.3333**（+42.9%，差硬门槛
  0.017）、Pair **0.0101→0.0475**、OCD **98.40→86.31 cm**；命中 52→57/90。三段残差
  分解（有符号装配/未匹配桶 38→33、测量 78.7%/装配 21.3% 份额）成文。平面锚定
  运行期 z 校正为负（−0.022 Obj）不采纳；映射残差上界 ≤12 cm；主因是测量残差 +
  未匹配覆盖 + 语义/GT 实体错配。
- **F2 结构几何（硬未达）**：8/9 场景注入参数化 floor/walls/counters 盒体（清洁双检
  9/9 过，结构面积占比 1.336）；固定分母覆盖率 **29.85%→46.52%**（<65%）；
  Scene DINOv3 **0.5808→0.5813**（+0.0005，<0.6508 且增益 <0.07）——平坦色块结构
  无纹理/细节对视觉相似度几乎无益。
- **F3 测量证据（硬过）**：先验类目补齐 5/5 → 命中 90/90（100%，基线 74.44%）；
  low/untrusted 4.44%→**0%**；回炉成功率 96%→**100%（25/25）**；负样本零误删/零误
  触发。
- **F4 模型 critic 试点（硬过，负结果）**：layout08 模型 gpt-6-luna 4 calls（≤5；
  前 2 次 reasoning-only，后 2 次合法 JSON 返回 0 修正）→ Obj +0.0 <0.02 不扩展；
  确定性 critic 0 calls → Obj +0.0、OCD −12.67 cm；GT-free 校验/冻结配置过。
- **F5 真实域（硬未达）**：YCB v6 5 场景 28/28 可执行（100%，calls 416），C5 **0/5**（v5 1/5；P-Pen 4.8–60%、最大穿透最高 −0.945）；参数化材质 v2 迁移 + Lab 中位精化使 material ΔE **28.58≤30（硬过；基线 40.40）**、lighting 0.1135/0.368 过、scale 0.0194、domain 0.3842；HB 对照必跑完成（5 场景 22/22、calls 326、C5 2/5、边界记录无门槛）。
- **F6 判分/铰接（硬过）**：gpt-6-luna 清洁复评 9/9 C/L/F 1.037/1.000/1.000 +
  自评偏置双列披露；range IoU 评测上线（5 对象 8 关节，均值 IoU 0.185，sweep 6→0，
  标注齐）；PartNet-Mobility-77 本地数据缺失软项未达如实。
- **F7 终评/收尾**：三列终表/验收报告/交接成文；最终 D1 见下；冻结校验 ok（1 处已记录修订）；待用户批准合并后并入 `main`。

## 2. 诚实项/遗留（传递 Phase 11）

1. **摆位测量残差**：未匹配 GT 33/90；已匹配对象中心误差 0.913 m（layout09/10 的 GT
   实体选择与预测语义错配主导）；Pair@10cm 0.0475（90/134 对未匹配）；邻接/copypose
   未新增规则（无证据不调参）。
2. **结构几何**：DINOv3 对平坦参数化色块几乎无响应（+0.0005）；结构需材质纹理/细节
   部件/RSI 语义补件；layout03 未检出墙/台面；固定分母覆盖率 46.52% 远低于 65%
   （对象覆盖 29.85% 是主要瓶颈）。
3. **P5 真实域**：C5 0/5（残余穿透主导，P-Pen 4.8–60%）；材质 ΔE 28.58 已过但 000051/000050 sticky 在 38–43；HB 对照 C5 2/5、lighting 0.248 未过（无门槛记录）。
4. **PartNet-Mobility-77**：数据集本地不可得；软项未跑。
5. **D1**：基线 run1/run2+compare ok=true（620→629 单测新增）；最终 D1 干净 ok=true（run1/run2 均 629 passed/30 skipped/0 failed，compare ok=true，notes 空；首次与 P5 并发时 1 对象 fit 非确定性偏差已归档重跑）。

## 3. 建议的 Phase 11 方向（候选）

1. **对象覆盖/语义匹配 + 测量残差**：提升 Obj 硬门槛（当前 0.3333 距 0.35 仅 1.5 对象）；
   研究 GT 实体清单与预测语义错配（layout09/10）与未匹配桶。
2. **结构几何 + 材质纹理深化**：参数化但带拟合低维程序纹理/细节部件（门缝/面板/台沿）
   提升 Scene DINOv3 与固定分母覆盖率；结构完整检出（layout03）。
3. **真实域规模化**：YCB/HB 更多场景与材质模型（ΔE 进一步降低），penetration repair
   提升 C5。
4. **对象级 PartNet-Mobility-77**：获取数据集后补软项。
5. **critic 扩展**：模型 critic 在更强输入（掩码/深度/多视角+反馈）下重试；或在
   CP1 触发条件下扩展 9 场景。
6. **判分**：Astra/等价官方判分器若可得则补对照复评。
