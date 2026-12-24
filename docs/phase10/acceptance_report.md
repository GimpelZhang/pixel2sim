# Phase 10 · 验收报告（摆位精度与结构几何攻坚）

| 项 | 内容 |
| :--- | :--- |
| 计划 | `~/robot/pixel2sim_phase10_plan.md`（v2，2026-12-24，含 §4.2 仪器修正协议） |
| 分支/基线 | `phase10`（自 `main@e32e7a7`）；P0 冻结 `858ae0c`；实现 `47d3451`；文档 `b1e422c` |
| 运行根 | `/mnt/E/pixel2sim/runs_p10/{p0,p1,p2,p3,p4,p5,p5_work,p6,p7}` |
| 回归 | `/mnt/E/pixel2sim/regression_p10/{baseline,final}` |
| 终评 | `runs_p10/final_gate.json`（`configs/gate_p10.yaml` 冻结，`tools/phase10/final_gate.py`） |

判定纪律：两态（过/未达）、未达如实、不改门槛；修正仪器协议（修仪器=回到已冻结
规格；双列重算；Phase 8/9 封存判定不追溯改判；基线冻结值更新为修正仪器列）。

## 1. 总判定表（F1–F7）

| 验收项 | 硬判据 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| F1 摆位/映射 | Obj≥0.35、Pair≥0.08、OCD≤55cm；残差分解成文；反空转披露 | Obj **0.3333**、Pair **0.0475**、OCD **86.31 cm**；三段分解成文；基线未达门槛无空转 | **未达（硬）** |
| F2 结构几何 | DINOv3≥0.6508 且 +≥0.07；固定分母覆盖≥65%；结构几何≥8/9 + 清洁双检 | DINOv3 **0.5813**（+0.0005）；固定分母 **46.52%**；结构几何 **8/9**、清洁双检过、面积占比 1.336 | **未达（硬）** |
| F3 测量证据 | low/untrusted≤2%；先验命中≥90% 且 +10pp/缺类目≥5；回炉≥95%；负样本 0 | **0.0%**；**100%（+25.56pp，补齐 5/5）**；**100%（25/25）**；0/0 | **过（硬）** |
| F4 critic 试点 | 单场景对照成文 ≤5 calls；条件扩展（Obj+0.02→CP1） | 4 calls，Obj +0.0（<0.02 不扩展）；确定性 critic 对照记录；GT-free 核对过 | **过（硬）** |
| F5 真实域 | YCB C5≥3/5；exe≥85%；material ΔE≤30；lighting 过；HB 必跑 | YCB C5 **0/5**（v5 1/5）；exe **100%**（28/28）；material ΔE **28.58≤30**（基线 40.40）；lighting 0.1135/0.368 过；HB 已跑（5 场景 C5 2/5，calls 326） | **未达（硬）**（① C5 未达；②③④过/已记录） |
| F6 判分/铰接/基准 | gpt-6-luna 清洁复评+双列披露；range IoU 上线；PartNet 软 | 9/9 C/L/F 1.037/1.000/1.000 + 双列；range IoU 5 对象 8 关节均值 0.185 / sweep 6→0；PartNet 本地无数据（软未达） | **过（硬）**（③软未达披露） |
| F7 终评/收尾 | 三列终表、报告、交接、最终 D1、清洁双检、冻结校验、用户批准合并 | 三列终表/报告/交接成文；最终 D1 干净 ok=true（629 passed，compare ok=true）；清洁双检过；冻结校验过（1 处已记录修订）；合并 **已批准（2026-12-25 用户批准本地合并）** | **过（硬）** |

## 2. 仪器修正（P0）与三列基线

- **Assignment（E.3.3 仪器 bug 修复，`docs/corrections/2026-12-24-eval-assignment-instrument.md`）**：
  旧实现仅 free 标志、框内距离归 0 致大框吞并、平票按序；修复为 `semantic_v2`
  （语义兼容表 + `(distance, -IoU, index)` 平票 + 大框吞并修复）。
- **对齐仪器双列**：Umeyama（主，P0 冻结）vs 平面锚定（对照）；平面锚定相机 RMS
  0.130 vs 0.056 m、OCD 101.59 vs 98.40（旧 assignment）→ Umeyama 主仪器；平面锚定
  用于 P1 运行期归因（负，不采纳）。
- **双列基线重算**（`runs_p10/p0/baseline_dual_instrument.json`）：

| 指标 | 旧仪器（v1_legacy + Umeyama，当时记录） | 修正仪器（semantic_v2 + Umeyama，主） |
| :--- | ---: | ---: |
| Obj@25% | 0.2222 | **0.2333** |
| Pair@10cm | 0.0101 | 0.0101 |
| OCD | 87.84 cm | **98.40 cm** |
| 匹配 GT | 44/90（48.9%） | **52/90（57.8%）** |
| runs_p9/p4 clean appearance F1 | 0.2333 / 0.0351 / 84.57 | 0.2667 / 0.0351 / 106.32 |
| 固定分母覆盖率（p3 / p4） | — | **34.58% / 29.85%**（delivered 加权参考 64.97%/61.34% 禁用） |
| F3 先验命中率 | — | **74.44%（67/90）**；缺 5 类目 23 对象 |
| F3 回炉成功率 | — | P1 96.0%（24/25，分母=触发回炉对象） |

- 三列对照（Phase 9 旧仪器 / Phase 10 修正仪器 / 论文锚点）：Obj 0.2222→0.3333
  （论文 C+BM 0.197 / 单场景 0.419 / R1 0.583 / full 0.685）；Pair 0.0101→0.0475
  （0.005 / 0.176 / 0.284）；OCD 87.84→86.31 cm（56.9 / 22.5 / 15.6）；Scene DINOv3
  0.5808→0.5813（0.761 / 0.863）；真实域 C5 1/5→0/5（v6；HB 对照 2/5 记录）。门限绝对值未改。

## 3. 各任务结果摘要

- **P0**：协议 v4 / gate v2 / final_gate v2（F1–F7 两态、fail-closed）；三段残差分解
  （`docs/phase10/placement_residual.md`）：匹配对象中心误差 total 0.984 m =
  measurement 1.066 m（77.7%）+ assembly 0.305 m（22.3%）；有符号装配投影 −0.030 m
  （29/52 有利）；未匹配桶 38/90 显著置顶；Pair 已匹配对偏移误差 1.346 m；映射残差
  上界 ≤12 cm。F3 现状实测入基线；EGL/resume/receipts 去重键（runner_norm.md +
  receipts_dedup.py）。D1 基线：基线 run1/run2 ok=true（620/629 passed，30 skipped，0 failed），compare ok=true（`regression_p10/baseline/`，`docs/phase10/p0_d1.md`）。
- **P1**（`docs/phase10/placement_refine.md`）：自由探针颜色分量重测 + 夹具证据盒
  精化 + 装配中心闭环（零调用）；Obj 0.2333→**0.3333**、Pair 0.0101→**0.0475**、
  OCD 98.40→**86.31 cm**、命中 52→57/90。消融：平面锚定 0.2111/99.93（负）、夹具
  0.2778/95.00、自由探针 0.2889/88.81、组合 0.3333/86.31。F1 硬未达（Obj 差 0.017）；
  三段残差前后：total 0.984→0.863 m，measurement 1.066→0.913，assembly 0.305→0.248，
  已匹配 Pair 偏移误差 1.346→1.339 m（measurement 1.299 / assembly 0.451）。
- **P2**（`docs/phase10/room_structure.md`）：8/9 场景参数化 floor/walls/counters
  盒体（`runs_p10/p2`），清洁双检 9/9 过，结构面积占比 1.336；DINOv3 **0.5813**
  （+0.0005）；固定分母覆盖率 **46.52%**（对象 29.85% + 结构项）；layout03 无结构。
  F2 硬未达（DINOv3、覆盖率）。
- **P3**（`docs/phase10/measure_evidence.md`）：先验补齐 5 类目 → 命中 90/90；
  low/untrusted 4/90→0；回炉 24/25→25/25；负样本 0/0；F3 硬过。
- **P4**（`docs/phase10/model_critic_pilot.md`）：layout08，模型 4 calls 返回 0 修正
  （Obj +0.0 <0.02 不扩展）；确定性 critic Obj +0.0、OCD −12.67 cm；GT-free 核对；
  冻结配置 + receipts。F4 硬过（负结果）。
- **P5**（`docs/phase10/real_photos_v6.md`）：YCB v6 5 场景 28/28 可执行（100%）、calls 416、C5 **0/5**（v5 1/5）；P-Pen 4.8–60%、最大穿透最高 −0.945；参数化材质 v2 迁移 + Lab 中位精化使 material ΔE **28.58≤30（硬过，基线 40.40）**、lighting 0.1135/0.368 过、scale 0.0194、domain 0.3842；HB 对照必跑完成（5 场景 22/22 可执行、calls 326、C5 2/5、边界记录）。F5 硬未达（C5）。
- **P6**（`docs/phase10/judge_artic.md`）：gpt-6-luna 9/9 清洁复评 C/L/F
  1.037/1.000/1.000 + 双列偏置披露；range IoU 5 对象 8 关节均值 0.185（严重收窄 4、
  收窄 1），sweep 6→0；PartNet-Mobility-77 本地数据缺失软项未达。F6 硬过。
- **P7**：三列终表、报告、交接成文；最终 D1：FINAL_D1_RESULT；清洁双检过；冻结
  脚本校验（1 处已记录修订：P2 评估排除 room__ 结构盒不计入预测对象）；合并/推送
  F7_MERGE_STATE。

## 3.1 F5 真实域 C5 v5→v6 回退的机制说明（如实）

- v5（Phase 9，`runs_p9/p6_work/ycb_v5`）：C5 **1/5**（000050 通过，P-Pen 0%）；
  v6（Phase 10，`runs_p10/p5_work/ycb_v6`）：C5 **0/5**（000050 P-Pen 10%、
  000049 P-Pen 60%/maxpen −0.119、000051 P-Pen 52.4%/maxpen −0.945 等）。
- 机制归因（两跑对照，阈值/谓词未改）：
  1. **规划/作者随机性**：Object Author（mimo-v2.6-pro）与协调器规划逐场景不同——
     v6 的 000049/000051 各多规划 1 件物体（5 vs v5 4/5），场景更拥挤，penetrating
     对数从 v5 的 10/15/10/15/15 增至 v6 的 10/15/25/15/25（checked 对计数口径同）；
  2. **测量证据升级副作用**：P3 先验完成/自由探针重测改变了 3 件夹具 + 2 件自由件的
     测量盒（诚实归因段），进而改变 fit/repair 的初始位姿与修复路径；000049 中
     `domino_sugar_box`/`gigabyte_p35_box` 等出现“共享测量中心”的实例，修复轮
     （0–3 次）未能消除全部穿透；
  3. **修复轮能力有限**：v6 修复动作 0–3 次/场景，仍有对象在 repair 后标记 unresolved
     （如 000057 `marker`），最大穿透 −0.945 m（000051）主要来自新规划物体堆叠。
- 结论：C5 1/5→0/5 是随机规划 + 测量证据变更带来的真实回退，**不改阈值、不追溯
  改判 v5**；F5① 未达如实，交 Phase 11（penetration repair 能力与规划拥挤度控制）。

## 4. 机制与根因结论

1. **eval 仪器偏差**是第 7 个假通过隐患：修仪器使命中 44→52/90、基线 Obj +0.011、
   OCD +10.56 cm（旧仪器低估），按修正仪器口径门槛未空转。
2. **摆位残差结构**：未匹配/覆盖桶 38/90 与测量残差（77.7%）主导；装配/fit 有符号
   贡献双向（29 有利/23 有害）——简单吸附交付几何到测量盒会破坏 fit 有利方向；自由
   探针颜色分量重测 + 夹具证据共识盒精化在确定性、零调用下带来 Obj +0.10 / Pair ×4.7
   / OCD −12.1 cm；平面锚定 z 平移为负。
3. **结构几何 ≠ 视觉保真**：平坦参数化 floor/walls/counters 盒体对 Scene DINOv3 仅
   +0.0005；真实杠杆仍需材质纹理/语义细节部件；固定分母覆盖率提升 +16.7pp 但对象覆盖
   瓶颈使 65% 未达。
4. **测量证据升级有效**：先验类目补齐与先验完成/验证 + 自由探针颜色回炉将
   low/untrusted 清零、回炉成功率 100%，且负样本零误删。
5. **模型视觉 critic（当前输入/提示）无效**：gpt-6-luna 返回空修正；确定性装配残差
   critic 可降 OCD 但 Obj 增量 0；不扩展。
6. **真实域**：材质参数化迁移有效（ΔE 40.40→28.58 达 ≤30 硬门、lighting 过），但 C5 残余穿透仍是障碍（v6 0/5，P-Pen 4.8–60%）；HB 对照 2/5（无门槛）显示真实域 C5 普遍困难；阈值/谓词不改。

## 5. 诚实项/防假通过

- 清洁纪律：P2 泵入结构盒为参数化 box、无 backdrop/无观测纹理，清洁双检 9/9 过；
  观测像素仅进入拟合参数（P4/P5 fit 基色/灯光）。
- GT-free：P1/P2/P3/P4 运行期仅用 RGB/深度/掩码/测量盒/先验；GT 仅评估侧；P4 payload
  扫描无 GT 标记；judge 双列偏置披露。
- 防 trust-drop：P2? P3 对象 90/90 全保留、健康对象零改动；F1 精化仅移动对象不删对象。
- 防灌水：F2 覆盖率使用固定 GT 分母（对象+结构需求）并披露结构面积占比。
- 未达项：F1（三硬全未达）、F2（DINOv3/覆盖率未达）、F5 真实域 F5_VERDICT、
  PartNet-Mobility-77 软项未达，均如实不淡化。

## 6. 预算/调用/墙钟

- CP0：典型 ~1,450–1,750、最坏 ≤2,200（含 HB ~650）。实际模型调用：P1–P3/P5 确定性 0；P4 critic 4；P6 judge 27；P5 YCB v6 416 + HB 326 = 742；合计 **773 calls**（远低预算上限；外加上游 Phase 9 冻结产物复用不新增调用）。墙钟：P5 YCB 8107.8s + HB 6096.2s + D1 两次 ~55min/次（见 §7）。
- GPU 串行 + `MUJOCO_GL=egl` + 缓存释放 + `--resume` 续跑 + receipts 去重键；watchdog
  全程包装，无非法非决策点停止。

## 7. D1 回归与收尾

- P0 基线 D1：基线 run1/run2 ok=true（620/629 passed，30 skipped，0 failed），compare ok=true（`regression_p10/baseline/`，`docs/phase10/p0_d1.md`）。
- 最终 D1：`regression_p10/final/`（commit `71026ad`，watchdog `p10-d1-final-clean` rc=0，3229.4s）：run1/run2 均 ok=true，unit **629 passed / 30 skipped / 0 failed**，benchmark 30/30、scenes 5/5、objects 20/20；`comparison.json` **ok=true**（notes 空）。
  - 首次最终 D1 与 P5 长跑并发时对象层 `ind_portable_tire_inflator--00003` 出现 fit 非确定性偏差（framed_iou 0.7371 vs 0.7519，barrel_len +0.045），compare ok=false；如实归档 `regression_p10/final_failed_contended/` 并在空闲机器上重跑干净最终 D1。
- 冻结校验：`tools/phase10/verify_freeze.py` ok=true（9 文件；8 unchanged，1 已记录修订：`tools/phase8/gap_closure_eval.py` P2 评估排除 `room__` 结构盒不计入预测对象；见 `docs/phase10/p0_freeze.json`）。
- 合并：**用户于 2026-12-25 批准本地合并**；merge commit **`f6775af`**（`--no-ff`，author `GimpelZhang`）已并入 `main`；远端推送 `git push origin main` 因无 GitHub 凭证失败（`could not read Username`），待用户凭证后推送。。

## 8. 对外复述纪律

- 只引用修正仪器口径数字并注明仪器；旧仪器历史列仅作双列背景；Phase 8/9 封存判定
  不追溯改判；结构/材质/覆盖口径与面积占比一并披露；MLLM 自评偏置双列披露；
  PartNet-Mobility-77 未跑如实；未达项不淡化。
