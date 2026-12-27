# Phase 19 实验协议 v1（实例掩码再生与证据自适应链）

- **版本**：protocol v1；计划 v2 sha256
  `b7fc7c36d73744258d6c8004cb4665bdb7e846a0849fcdbae061985a80f49ac2`（size 27837 B，
  mtime `2026-12-27 21:25:23 +0800`）。阈值/聚合/分母/比较集合/失败规则/预算/归档清单以机读
  冻结文件 **`configs/gate_p19.yaml`** 为准；操作定义冻结见 `docs/phase19/specs.md` +
  `runs_p19/p0/specs.json`。
- **主题**：实例掩码再生（分割生成层）+ 证据自适应链（路线 3 差距收敛第十二轮，继续复现论文）：
  ①P0 五诊断+清洗扩基线+本地 SAM3 提示敏感性探针+冻结（零 LLM 调用）；
  ②P1 提示再生 + 重分割（F1）；③P2 证据自适应链（F2）；④P3 条件残余补全（F3）；
  ⑤P4 交付臂组合/真实域/D1（F4）；⑥P5 终评收官 v9。
- **开工依据（硬，如实）**：`runs_p18/p5/phase19_recommendations.json` 记录
  `archive.trigger_met=true`（建议封存），本计划**不改写该记录**；开工依据=①用户
  2026-12-27 明示指令（「缩小差距，新底座可接受」+ 按 Plan 建议决策），授权原文入
  `p0_freeze.json::archive_override`；②实测锚：oracle 诊断上限 0.7889（诊断上限，非可达承诺）。
- **Phase 18 终值基线（只读）**（main `7c7fc8b`；off 臂=`runs_p17/p0/off_arm_repaired`）：
  Obj 0.3444（31/90）、Pair 0.0575912381、邻接 1.2898 m、覆盖 47.91241534%、
  OCD 79.29250923 cm、DINO 0.6613691568（地板 0.6584620916108925）、残差份额 0.8193；
  真实域 C5 4/5、lighting 5/5（0.0760）、ΔE 37.6273。
- **方法偏离论文（硬）**：基线 Phase 8 plan_call 的提示契约**少于**论文 A.2.1
  （其模板未要求空间消歧）；P1=「补论文要求 + 额外一次规划调用」（该调用计入方法披露与预算，
  1 次/场景，重试 ≤2 → 最坏 3/场景；典型 9 / 最坏 27）。
- **仪器零切换**：`semantic_v2` 分配 + Umeyama 对齐（combined sha256
  `5d4983dc8a8cc1971c2346caef8e8924cc4ec72290fa8050b5ec5b572d26d181`，
  `runs_p19/p0/instrument_hash.json`）；纹理口径 v2；oracle 仅诊断。
- **前十八阶段约定继续有效**（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
  `deepseek-v4.1-flash`、GPU 串行+看门狗、预算熔断、两态判定、GT-free 运行期、清洁六查、
  防 trust-drop、防灌水、未达如实、封存判定不追溯改判、五天花板谱系与 `ceiling4_maintained`）。

## 本阶段新增硬条款

1. **掩码再生 GT-free**：再生提示只用运行期证据与公开指称（类别词/运行期可见对象/关系）；
   禁 GT 清单/布局/身份；产物过 GT-free 扫描方可进入 facts；`P2S_PROMPT_REGEN` 开启时测量链
   经 loader 读 `evidence/mask_regen/`（优先），缺失/空掩码回退 `evidence/mask/` 并记
   `mask_source`；`facts.json` 更新 `mask_source`+哈希；重跑阶段=分割→associate→carving→recheck→facts。
2. **掩码三门 + 召回门（F1）**：
   - (a) 同类邻接对 3D 点云 IoU：邻接=GT 盒中心水平距 ≤1.5 m；同类=`_category_compatible`
     冻结兼容表（双向）；2 cm 体素占据 IoU 均值 ≤0.25 且 P90 ≤0.35；跨类邻接对另列（无门）；
   - (b) 跨视图一致率 = 非空视图两两重投影 IoU 中位 ≥0.8；
   - (c) 召回门：非空掩码视图占比与可见点数相对基线不下降，空掩码率 ≤ 基线。
3. **P2 运行期 GT-free 可信代理（冻结）**：
   `trust(o) = (非空掩码视图数 ≥3) AND (非空视图两两重投影 IoU 中位 ≥0.6)
   AND (运行时投影凸包内掩码像素占比 ≥0.5)`。GT 可见率 V（P18 公式）只作评测侧事后审计，
   不入运行期决策。误判率（评测侧）：`fp_rate = |坏证据被判可信| / |坏证据|`、
   `fn_rate = |好证据被判不可信| / |好证据|`（好=GT 可见率 V≥0.4 且 GT 盒中心误差 ≤tol）；
   两向分别 >20% → P2 回退。
4. **P2 分派点（冻结）**：facts 生成后按 `P2S_EVIDENCE_ADAPTIVE_CHAIN` 与 `trust(o)` 分派：
   trust→`simple_box` facts writer（5/95 百分位盒；点数 <32→回退原链+untrusted）；
   非 trust→原链。跳过子模块：prior_calibration 尺寸膨胀、scale_refit、box_refit 二次修正
   （保留 OBB 朝向估计与交付姿态写入）。独立开关默认关；单测覆盖两路径+默认关。
5. **防 trust-drop**：交付对象数不得因新机制减少；空掩码/低召回对象保留原测量并标 untrusted；
   禁止静默删除/合并。
6. **两层判定**：机制层=护栏采用语义（`adopted = guardrail_all5_pass AND obj_delta > 0`；
   Obj 增量=0「中性不采纳」；正向门未过「机制未达」与「已实现未采纳」分列）；
   档线层=档线公式不变（Obj≥0.42 且 DINO≥0.65）。
7. **五项护栏双基线**：ON 不劣于 off 臂实测（Obj 0.3444444444 / Pair 0.0575912381 /
   覆盖 47.91241534% / OCD 79.29250923 cm / DINO 0.6613691568）；两臂 DINO ≥ 地板
   0.6584620916108925。
8. **`required_delta_fields`（六项）**：`obj_at_25_full, pair_at_10cm_full, ocd_cm_full,
   closed_coverage_fixed_denominator_percent, delivered_arm_dinov3, measurement_residual_share`。
9. **P3 条件残余补全**：触发=**P1/P2 采纳后**评测侧 `residual_center_bucket ≥8`
   （P0 干净链接过滤残余中心桶 = 20 ≥8，已武装）；对象=零可见点（非空掩码视图=0）清单
   （P0 冻结 3 对象）；先验=`fixture_priors`（GT-free）；防灌水四断言（重投影 IoU ≥0.90、
   表面积增幅 ≤1.5×、隐藏内壳/重复面/自交=0、补全面积 ≤35%/对象）。
10. **独立开关（默认关）**：`P2S_PROMPT_REGEN` / `P2S_EVIDENCE_ADAPTIVE_CHAIN` /
    `P2S_RESIDUAL_COMPLETION`。
11. **臂构建防写穿**：全树物化禁 symlink、构建前后源哈希断言；覆盖 `evidence/mask_regen/`、
    `plan_regen.json`、P3 产物；`arm_build_symlink_guard`。
12. **真实域变更判定式（冻结）**：`delivery_arm_changed = (任一段 adopted) AND
    (facts/scene 产物哈希 ≠ off 臂)`；仅 DINO/纹理不变也依该式判定是否重跑。
13. **amendment 条款**：阈值/分母/比较集合**不得放宽**；仅允许设计+用户批准的披露/实现 bug
    修订，记录前后哈希并重新 freeze verify；上述数值/判据修订须在 P0 冻结前完成。
14. **三列/双口径披露**：全量列（90 对象/134 对）为绝对门槛；同集列（57/58）仅对照/防回退；
    两口径不混用；预注册区间与敏感性同页披露，禁止求和外推。

## 检查点

- **CP0（P0 五诊断后，分支裁定）**：三分支（`gate_p19.yaml::CP0.branch_rule`）：
  A 再生可行 / B 分割器极限→停工报用户（封存/换分割模型）/ C 前提不成立→停工报设计会话。
  实际结果见 `runs_p19/p0/cp0_decision.json` 与桥表。
- **CP0b（P1 全量前）**：1 场景重分割墙钟 + 掩码三门预检；三门任意一过半 + 墙钟 ≤15 min/场景
  → 扩全量；否则转分支 B/C。
- **CP1（P1 后）**：三门+召回全过 + 两态 + 五项护栏 → 采纳（`adopted` 布尔语义）。
- **CP2（P2 后）**：误判率两向 ≤20% + 护栏过 + `obj_delta > 0` → 采纳。
- **CP3（P4 前）**：交付臂组合表；交付臂变更判定式 → 真实域重跑与否。

## Phase 20 双建议（新预注册，唯一现行停工门）

| 分支 | 触发（半开区间） | 资源 |
| :--- | :--- | :--- |
| **继续** | 组合臂净增 **≥ +7**（≥0.42222，档线达成）**且 DINO ≥0.65** 且 ≥1 段采纳 | 残余桶+真实域 340/700 |
| 中间带 | **+3..+6**（0.3778–0.4111）如实报，去留交用户 | — |
| **封存** | 全部回退 **或** 净增 **≤ +2**（≤0.3667）→ 掩码再生亦不可及，差距定案为「感知实例分割模型代差」 | 0 |

## 运行布局

运行根 `/mnt/E/pixel2sim/runs_p19/`、回归 `/mnt/E/pixel2sim/regression_p19/`；
off 臂=`runs_p17/p0/off_arm_repaired`（复现校验 9 项 exact + DINO 0.6613691568 B8 1e-3）；
证据来源冻结见 `docs/phase19/p0_freeze.json`。
