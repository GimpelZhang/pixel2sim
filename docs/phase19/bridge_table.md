# Phase 19 桥表（P0 冻结；机读 `runs_p19/p0/bridge_table.json`）

- 日期：2026-12-27；设计：`p2s_design`；执行：`p2s_worker19`。
- 预注册来自计划 §4（v2，冻结于 P0 前）；本表在 P0 冻结时写入 P0-3 出数后的代入值，
  公式/区间/折扣/取整规则**不改**。
- **取整规则**：对象数下沿 `floor`、上沿 `ceil`；Obj=对象数/90。**不可相加声明**：组合区间
  按 §4.2 折扣 `[0.7, 0.8]` 派生，禁止求和外推。每对象 1/90≈0.011111；档线 **+7**
  （38/90=0.422222）；基准 31/90（0.344444）。

## 1. 情形触发（P0-3 干净诊断代入）

| 项 | 值 | 说明 |
| :--- | ---: | :--- |
| 干净 1:1 连接 GT | 40/90 | `_plan_to_gt_mapping` → 剔除 flaw_1（11 回退）与 flaw_2（37 对象/16 组共享）→ 强制 1:1（最近盒中心+id 稳定序） |
| good evidence（ARM1 同法） | 34 | GT 可见点 5/95 robust box 中心在 Obj@25 容差内 |
| **N_dest（主口径，delivery 级）** | **14** | good ∧ ¬delivery_pass（oracle_perception 交付位姿） |
| N_dest_measured（辅报） | 19 | good ∧ ¬measurement_pass（oracle_p1 facts） |
| 位移 \|delivery−simple\| median/mean/p90 | 0.172 / 0.448 / 1.317 m | 见 `clean_chain.json` |
| 位移 \|measurement−simple\| median/mean/p90 | 0.761 / 1.384 / 4.132 m | 同上 |
| 残余 center 桶（干净链接后） | **20**（原 26） | F3 触发阈值 ≥8 → **已武装**（P1/P2 采纳后启用） |
| 零可见点对象（非空掩码视图=0） | **3** | F3 对象清单（≤7）：layout06 `p3_sink`、layout09 `countertop_microwave`、layout10 `refrigerator` |

**情形选择（P0-3 诊断决定，非事后挑选）**：N_dest=14 ≥ 5 → **情形甲**。

## 2. 两情形组合区间（冻结公式）

公式：`P2 期望 = N_dest × [0.5, 0.8]`；`Σ = P1(0~3) + P2 + P3(0~2)`；
组合折扣 `[Σ×0.7, Σ×0.8]`；取整下沿 floor / 上沿 ceil。

| 情形 | 触发 | P2 对象区间 | Σ 合计 | 折扣后 +对象 | Obj 区间（/90） | 选定 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **甲**（链毁成立） | N_dest ≥ 5 | `14×[0.5,0.8]` → 7–12 | 7–17 | **+4~+14** | **0.38889–0.50000** | **是**（N_dest=14） |
| 乙（链毁不成立） | N_dest ≤ 1 | 不立（P2 负结果） | 0–5 | +0~+4 | 0.34444–0.38889 | 否 |
| 中间带 | 2 ≤ N_dest ≤ 4 | 公式代入 | — | — | 按公式 | 否 |

- 档线 +7 位于情形甲折扣区间内（下沿 +4 / 上沿 +14）；**不承诺**达到档线。
- 任一段回退即回落至情形乙量级（如实记录）。

## 2b. 残余主源与三分列（设计裁定 2026-12-27）

- ARM2 失败 70 分解：**no_plan_link 31**（真实规划/映射覆盖缺口：raw `_plan_to_gt_mapping`
  无任何 plan 对象映射到该 GT；**29** 个结构 GT 子实体 cab/stack/top/counter/coffee_machine +
  **2** 个 free box 缺 off 臂 scene.xml body（off 臂既有工件属性，非本阶段引入））
  + **掩码类 39**（P1 真实作用面：empty 1 + same_class_bleed 7 + cross_class_bleed 9 +
  low_recall 16 + non_bleed_centroid_offset 6）+ 3 个 no_plan_link 行经合并 assignment
  通过单列（layout06 stack_1/stack_2、layout07 stack_2）。
- 期望三分列：**掩码杠杆 39 / 链杠杆 14（N_dest）/ 结构残余 31**。P1/P2/P3 预注册区间
  不变（P1 +0~+3、P2 = N_dest 14×[0.5,0.8] = +7~+12、P3 +0~+2）。
- 31 行明细：`runs_p19/p0/no_plan_link_rows.json`（含 `mapped_oids=[]`/`attributed_oid=None`
  判定式与逐行 scene::gt_id）。
- 像素级清洗扩基线（P0-4）**封存为探针**：确定性清洗至多 +5（arm2
  `neighbor_mask_subtract`）/ +4（arm3 `depth_gate`），均 < +7 档线；`cross_view_majority`
  有害（arm2 −3 / arm3 −10）记负结果；`neighbor_mask_subtract` 仅记后续可选确定性后处理
  候选（不作独立机制、不重开）。
- **召回门 v2（P0 amendment A1）**：评测侧 GT 可见表面覆盖率
  `recall(o)=|GT 可见点中被 SAM 掩码 2cm 最近邻覆盖|/|GT 可见点|`，逐对象
  `recall_new ≥ recall_old`；非空视图数/可见点数仅披露。提示措辞规则 v2：短语优先
  ≤8 词、可见属性+稳定器具锚、避免长复合空间从句、禁否定/图像方位词；P0-5 可响应措辞为
  in-sample schema 验证样例（非 P1 提示集）。

## 3. 机制预注册

| 机制 | 验收 | 目标 | 预注册区间 / 判据 | 失败判据 |
| :--- | :--- | :--- | :--- | :--- |
| P1 提示再生+重分割 | F1 | 掩码三门+召回、Obj | Obj +0~+3（上限 oracle 34/90=0.3778）；渗漏对 −50%~−80% | 三门/召回任一未过→机制未达；护栏劣化→回退 |
| P2 证据自适应链 | F2 | 好证据毁损项、Obj | 条件式：情形甲 `N_dest×[0.5,0.8]`（N_dest=14 → +7~+12） | 误判率两向 >20%→回退；护栏劣化→回退 |
| P3 条件残余补全 | F3 | 零可见点对象 | +0~+2（零可见点对象 3 ≤7）；触发需 P1/P2 采纳且残余 center 桶 ≥8（20，已武装）；`fixture_priors`；防灌水四断言 | 防灌水失败/护栏劣化→回退；条件未触发如实记 |
| 组合（§4.2） | 全量 | 全量 90 对象/134 对 | 见 §2 两情形 | 交付臂净增>0 且护栏过才采纳 |

## 4. CP0 三分支证据（P0 五诊断）

- **分支定义**：A 再生可行：渗漏对（同类邻接对 2cm 体素 IoU>0.25）≥8 且其提示对无相对消歧
  指称 ≥50% 且 SAM3 提示敏感性探针显示重分割可变；B 分割器极限：渗漏成立但提示已具判别力或
  SAM3 对空间提示不响应；C 前提不成立：渗漏对 <8。
- **实测**：
  - 相邻对 135（同类 110 / 跨类 25；同类邻接对中 2cm 体素 IoU>0.25 渗漏对 **20**，≥8 ✓）：
    layout05 **10**、layout03 2、layout06 2、layout09 3、layout04 1、layout08 1、layout10 1、
    layout02 **0**；跨类渗漏对 0（另列无门）。
  - `prompt_audit`（分母=20 渗漏对）：disambiguated 0 / undisambiguated 20 →
    **undisambiguated_ratio = 1.0 ≥ 0.5 ✓**（`no_prompt` 计未消歧）。
  - `prompt_sensitivity`（P0-5，本地 SAM3 GPU，零 LLM）：4 对采样（layout05 三 `a kitchen
    cabinet run` 两两 3 对 + layout02 对照 1 对）；responsive=true；variable_and_gate_improved
    4/4；sam3_unresponsive=false → **探针可变 ✓**（三门改善：3 对渗漏 hotspot 的 2cm
    体素 IoU 0.820–0.891 → 0.011–0.501，跨视图一致率改善；召回门相对旧提示 16 视图下降——
    旧提示过分割全视图，属新提示收窄，如实披露）。
  - **prompt-risk 披露**：layout02 对照对 pair IoU 0.003→0.025（轻微升）与 rear_base
    跨视图一致率 0.165→0.0003（cooktop 0→0.667）；recall 均改善。对照劣化即披露，
    不掩盖。
- **判定**：**分支 A（再生可行）** → 执行 P1/P2；情形=甲；F3 条件触发已武装。
- **不重攻/只读登记**：P13 `method_gap_dominant`、0.3778 只读不改判（与 P0-3 新证据并列记录：
  clean 1:1 连接下 N_dest=14 表明「链毁好证据」在干净链接下成立，情形甲）；P18 封存建议记录
  不改写；十二机制未重开；像素级清洗仅扩基线探针（非机制）。
