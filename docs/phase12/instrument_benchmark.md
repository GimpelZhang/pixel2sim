# Phase 12 P6 · 基准卫生（F5：仪器归档、PartNet 77、range_oven 闭环）

- 运行根：`/mnt/E/pixel2sim/runs_p12/p6/`；工具：
  `tools/phase12/partnet77_eval.py`、`tools/phase12/range_oven_eval.py`；
  零模型调用、确定性。
- 汇总：`runs_p12/p6/partnet77_summary.json`、`range_oven_summary.json`、
  `instrument_archive.json`。

## 1. F5 ① 仪器对照记录归档（Umeyama 保留，本阶段零切换）

`instrument_archive.json`：主仪器 = `semantic_v2` 分配 + **Umeyama** 对齐
（`configs/gate_p12.yaml::instrument.frozen=true`，本阶段所有 P1–P4 评测同源）。
证据（Phase 10 P0 双列，`docs/phase10/placement_residual.md §5` +
`runs_p10/p0/baseline_dual_instrument.json`）：

| 仪器（assignment=semantic_v2） | 相机 RMS (m) | OCD (cm，旧 assignment) | 命中 |
| :--- | ---: | ---: | ---: |
| **Umeyama（主，冻结沿用）** | **0.056** | **98.40** | 52/90 |
| 平面锚定（对照） | 0.130 | 101.59 | 53/90 |

结论：Umeyama 更优（RMS 0.056 vs 0.130、OCD 98.40 vs 101.59），保留为唯一主仪器，
**零切换**；无需仪器修正协议的全量双列重算。历史 v1_legacy 记录仅披露。
→ **F5① 过**。

## 2. F5 ② PartNet 77 基准（论文基准 77 identities，SINGAPO 预处理版）

- **清单与哈希**：SINGAPO 仓库 `3dlg-hcvc/singapo` `data/data_split.json` 的
  **test split = 77 identities**（论文基准 77）；落位
  `/mnt/E/pixel2sim/datasets/partnet_mobility/singapo77/manifest_singapo77.txt`
  （77 行），sha256 `09c42e2a449190cb73e98573953727ab6ff9b3f016506f89c1a9c87a69ab04ad`
  （原始 data_split.json sha256 `c6060844…`）；`manifest_singapo77.json` 记录来源。
- **申请/响应记录**（`request_response_record.json`）：
  * 官方 SAPIEN gated HF 数据集 `sapien-sim/PartNetMobility` 查询响应：
    HTTP 200，`gated="manual"`，仅记录申请/响应，未提供凭证、未获得（如实）；
  * SINGAPO manifest 下载记录（URL、HTTP 200、时间、sha256）；
  * 抽样数据获取记录：对 SINGAPO `pm.zip`（12.9 GB）用 HTTP Range 仅取抽样对象
    文件（`object.json` + `objs/`；**12 对象 17,708,605 字节**，记录于
    `fetch_record_first12.json`），未整包下载。
- **抽样**：清单确定性前缀前 12（≥10）：`Table/23807, 30238, 31601, 32566, 26503,
  22241, 19855, 25144, 31249, 27619; StorageFurniture/35059, 48721`。
- **E.6 口径实测**（冻结 Phase 8 实现 `p2s.metrics.ppen_paper.evaluate_scene`：
  manifold3d 双精度 `d=2V/(AD)>0.005`；rest + 状态集，状态上限 420；每对象
  SINGAPO `object.json` + part 网格转 MJCF 后评测）：
  * **12/12 对象完成转换与实测**（`objects_sampled=12`）；
  * rest P-Pen 均值 **0.0%**；rest 有穿透对象 **0/12**；any-state（sweeps+
    combinations+protocol）有穿透对象 **0/12**；
  * 状态评测对象 8/12（状态数 129–419；31249 达 419 上限）；**诚实披露**：
    SINGAPO 预处理网格中抽屉/门等部件为开放/非流形网格，E.6 预处理按原文只计闭合
    组件，导致 5 个对象的部分 link 未测（`unmeasured_components` 逐对象记录；
    Table/23807、32566、26503、22241 仅 base 闭合 → 0 个 link 对）。
- **限定与脚注**（随每个 PartNet 数字）：① 本测算为 **GT PartNet-Mobility 资产**
  （SINGAPO 预处理），不等同论文对重建资产的 E.6 评测；② Phase 11 pilot-500 镜像
  归档实测 sha256 `284f0fe3…` ≠ 镜像 README 声明 `940b218c…`（脚注必须携带）。
→ **F5② 过**（清单+哈希+申请/响应记录 + ≥10 确定性抽样 E.6 实测；不可得官方 gated
数据已如实记录并转向 SINGAPO 77 清单）。

## 3. F5 ③ range_oven 异常闭环（layout08 `range_oven`，`runs_p9/p3` sweep 1→7）

- 范围：`runs_p9/p3/robocasa_layout08_style01` ledger `sweep_repairs` 中
  `range_oven`：`repaired=false`，`reason=no_origin_offset_or_evidence_backed_range_fix`，
  `before_pairs=1`、`after_pairs=7`。
- **根因（复现脚本 `tools/phase12/range_oven_eval.py`）**：
  1. **零范围关节编码放大**：`range_oven` 的 7 个附件关节（handle/ctrl/cooktop/
     foot_0..3_attach）声明 `limits=(0,0)` 被导出为 `range="0 0"`，MuJoCo 将其视为
     **无限位**；E.6 sweep 对名义固定部件做大范围旋转/平移，产生 3 个伪 sweep 对
     （body-cooktop、foot_0-foot_1、foot_2-foot_3）。临时把 7 个零范围关节编码为
     `range="0 0.0001"` 复算：7 对 → **4 对**（3 个 sweep 对消失）。
  2. **程序几何自重叠**：p3 重新编写的 range_oven 程序中 4 个脚柱（r=0.02, h=0.05）
     嵌入 body 盒（z 0–H_body）0.05 m，产生 **4 个 rest 重叠对**（d≈0.0056 > 0.005）。
  3. **台账不一致披露**：冻结 p3 场景复算为 7 对（4 rest + 3 sweep），与 ledger
     `after_pairs=7` 一致；`before_pairs=1` 无法由冻结场景复现（如实记录，不追溯改
     Phase 9 台账）。
- **影响评估**：layout08 `range_oven` 的 **range IoU = 0.453**（门铰链
  `door_hinge` sweep：声明 [-1.45,0] vs 可行 [-0.656,0]，`source_root=runs_p9/p3`）
  来自门铰链可行区间计算，与 7 个附件/脚柱自碰撞对无关；因此**该指标可信**
  （`metric_credible=true`）。`1→7` 仅为诊断性的 sweep 自碰撞对计数，不改变
  range IoU，也不改变 Phase 11 封存判定。
- **处理**：定性入档（不改封存 Phase 9/11 资产；建议后续修复：导出器把
  `limits=(0,0)` 导为固定关节或受限微小范围，并让 `repair_intra_sweep` 的零范围
  重写支持循环生成的 `foot_i_attach` 关节、把失败项写入 evidence_log）。若未来修复
  则在后续阶段重算 range IoU 并双列，不追溯改 P11。
→ **F5③ 过**（根因 + 复现脚本 + 影响评估 + 定性入档含指标可信判定）。

## 4. F5 两态判定

| 判据 | 阈值 | 结果 | 判定 |
| :--- | :--- | :--- | :---: |
| ① 仪器对照记录归档 | 硬 | Umeyama 保留、证据表归档、零切换 | **过** |
| ② PartNet 77 基准 | 硬：清单+哈希+申请/响应 + 抽样 ≥10 E.6 实测 + 脚注 | 77 清单 sha256；12/12 实测（rest 0%、any 0/12）；官方 gated 如实记录 | **过** |
| ③ range_oven 闭环 | 硬：根因+复现+影响+修复/定性（含指标可信判定） | 根因（零范围关节 + 脚柱嵌入）、复现（7→4）、影响（range IoU 0.453 可信）、定性入档 | **过** |

**F5 整体（硬）判定：过**（三项均过；SINGAPO 网格开放组件未测、官方 gated 数据
不可得、pilot-500 sha256 差异均已披露并随数字脚注）。

## 5. 一致性

- §6 文件：`tools/phase12/partnet77_eval.py`、`tools/phase12/range_oven_eval.py`
  存在且为入口；`docs/phase12/instrument_benchmark.md`（本文件）为交付成文。
- 计划偏差：无；未追溯改 Phase 9/11；所有 PartNet 数字携带资产差异与 pilot-500
  sha256 脚注（硬纪律）。
