# Phase 18 实验协议 v1（对齐 `~/robot/pixel2sim_phase18_plan.md` v2）

- **版本**：protocol v1；计划 v2 sha256
  `1e12526b1f079663bf9b8d00f0a3cac237e8df9bc86ef6b387299b64e965c7fb`（size 28362 B，
  mtime `2026-12-27 16:00:41 +0800`；计划于 16:00 由设计/用户更新，加入敏感性披露与 F1 双硬门措辞）。阈值/聚合/分母/比较集合/失败规则/预算/归档清单以机读
  冻结文件 **`configs/gate_p18.yaml`** 为准。
- **主题**：测量-重建范式变更（路线 3 差距收敛第十一轮）：①P0 三诊断+CP0b 原型门；
  ②P1 逐实例几何重建（F1）；③P2 事实取自几何 + 交付链条件修正（F2）；④P3 程序归纳
  （观测约束，F3）；⑤P4 交付臂/真实域/D1（F4）；⑥P5 收官 v8。
- **Phase 17 终值基线**（commit `635156c`；off 臂=`runs_p17/p0/off_arm_repaired`）：
  Obj 0.3444（31/90）、Pair 0.0576、覆盖 47.9124%、OCD 79.2925 cm、DINO 0.6613691568
  （地板 0.6584620916）。P17 四机制全拒（采纳集 ∅），P17 归档建议记录不改写；本阶段
  开工依据=用户 2026-12-27 明示指令 + §4 预注册上界（N_extent≥11），与 P17 trigger 记录
  并存、不覆盖。
- **方法偏离论文**：论文 A.2.1=盒提升+雕刻；本阶段改为多视图深度融合重建 + 外形补全 +
  程序对几何拟合，**以性能为纲的刻意偏离，如实入档不冒充论文机制**。
- **仪器零切换**：`semantic_v2` 分配 + Umeyama 对齐（combined sha256
  `5d4983dc…`，`runs_p18/p0/instrument_hash.json`）；纹理口径 v2（禁目标观测图）；oracle 仅诊断。
- **前十七阶段约定继续有效**（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
  `deepseek-v4.1-flash`、GPU 串行+看门狗、预算熔断、两态判定、GT-free 运行期、清洁六查、
  防 trust-drop、防灌水、未达如实、封存判定不追溯改判、五天花板谱系与 `ceiling4_maintained`）。
- **本阶段新增硬条款**：
  1. 几何-观测一致数值门（gate_p18.yaml::geometry_observation_gates）：可见表面重投影
     IoU ≥0.90；表面积增幅 ≤1.5× 观测约束表面积；隐藏内壳/重复面/自交 =0；补全面积
     占比 ≤35%/对象。
  2. GT-free 运行期（全机制）：融合/补全/事实导出/程序归纳只读运行期观测；类别先验来源=
     `fixture_priors`（无监督校准，禁 GT 尺寸表）；P0 诊断 GT 仅评测侧，产物不回喂。
  3. 相机微校正规格：目标函数=仅跨视图深度一致性；逐视图 ±1.0°/±1.5 cm；固定尺度；
     无轮廓/形状/常量/位姿项；独立评测侧相机误差 before/after 诊断（只评不喂）；相机
     误差或融合一致性任一劣化即回退（逐视图回退）。P16 已拒的相机-形状-位姿联合拟合不重开。
  4. 两层判定：机制层=护栏采用语义（零增量中性不采纳）；档线层=Obj≥0.42 且 DINO≥0.65。
  5. 五项护栏双基线：ON 臂不劣于 off 臂实测（Obj 0.3444444444 / Pair 0.0575912381 /
     覆盖 47.91241534% / OCD 79.29250923 cm / DINO 0.6613691568）；两臂 DINO ≥ 地板
     0.6584620916108925。
  6. `required_delta_fields` 六项：`obj_at_25_full, pair_at_10cm_full, ocd_cm_full,
     closed_coverage_fixed_denominator_percent, delivered_arm_dinov3,
     measurement_residual_share`。
  7. 增量两态（预注册）：P1 off=base/on=P1；P2 off=P1-on/on=P1+P2；P3 off=P1+P2-on/
     on=P1+P2+P3；另单列全栈 vs base。回退组合：某段被拒→下游 off 平移。
  8. 独立开关（默认关）：`P2S_GEOMETRY_RECON` / `P2S_FACTS_FROM_GEOMETRY` /
     `P2S_PROGRAM_FROM_GEOMETRY`。
  9. 臂构建防写穿（P17 事故硬化）：全树物化禁 symlink、构建前后源哈希断言、
     `arm_build_symlink_guard`。
  10. 三列桥表预注册与敏感性披露：冻结公式（①或②并集）选分支 A；严口径（仅②）与因果
     口径（extent-limited ∧ 可见盒致偏）同页披露；头条叙述只引松口径 43 禁止。
  11. P13 不追溯改判；`docs/phase13/perception_ceiling.md` 仅加措辞只读注记。

## 1. 检查点

- **CP0**：P0 三诊断 → N_extent=43（union，分支 A；敏感性：strict 12，causal 10）；
  `three_way_error` 交付链损伤 22 对象 ≥10 → F2 条件项启用。
- **CP0b**：原型门（1–2 场景，覆盖率双门/残差/墙钟）；聚合未过（A 0.59/B 0.24/残差
  14.5 cm）如实入档；两项零调用诊断（A/B 落差归因、9 场景深度一致性普查）出数：
  可行场景 7/9（≤8 cm）→ 分层全量（可行层按门验收、不可行层 fallback 保留原测量单列），
  待 `p2s_design` 一次性裁定。
- **CP1（P1+P2 后，归 `p2s_design`）**：增量两态+护栏+失败判据处置。
- **CP2（P3 后，归 `p2s_design`）**：防灌水四断言+parity+护栏。
- **CP3（P4 前）**：交付臂组合；变更→真实域重跑。

## 2. 运行布局

运行根 `/mnt/E/pixel2sim/runs_p18/`、回归 `/mnt/E/pixel2sim/regression_p18/`；
off 臂=`runs_p17/p0/off_arm_repaired`；简写 `runs_p18` = `/mnt/E/pixel2sim/runs_p18`。
