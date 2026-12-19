# Phase 7 验收报告

## 1. 任务与判定总表（F1–F8）

硬门禁只按「通过 / 未达」两态；未达项如实记录，所有阈值/容差/门控未改。

| # | 判据 | 基线（Phase 6 / 之前） | Phase 7 结果 | 判定 / 证据 |
| :--- | :--- | :--- | :--- | :--- |
| F1 | 标定代际重算收口 + fixture 保真（硬：覆盖率 ≥30%、尺寸误差中位 ≤0.25；软：覆盖率 ≥60%）；C5 统一前置 | 旧标定输入；fixture 13/40=32.5%、尺寸误差中位 0.2269、软未达；C5 判定分裂（`max_pen <=0.05` 符号缺陷）；旧重算工具写回 `runs_p3` | 新代际真实交付运行 5 场景完成（真实几何 + fixture + 装配 + 掩码/evidence；零模型调用）；三栏重算：旧标定+旧程序重拟合 C5 0/5（P-Pen 1.85–5.67%）、新标定+旧程序重拟合 C5 1/5（layout07）、新标定+新原始几何 C5 5/5（no_exempt P-Pen 2.22–13.33%、max_all 至 −0.50 全披露）；D6 新几何 DINOv3 0.493–0.583 / SigLIP-2 0.714–0.778；appearance 材质采纳 4/5 场景；frame check silhouette 6–10 / edge 6–10；fixture **15/40=37.5%**、尺寸误差中位 **0.0840**（两硬通过、软未达）；统一 C5 谓词落地并单测；旧证据只读保护 | **硬门禁通过；软目标未达如实**；`docs/phase7/recalib_comparison.md`、`fixture_fidelity_p7.md`、`c5_unification.md`、`input_consumption.md`、`runs_p7/p1/`；CP1 已确认 |
| F2 | 真实域绝对尺度锚点：留出帧场景级中位 `|s_est/s_ref−1|` ≤5%（硬）、≤2%（软）；paper-faithful 并列；无传感器回退 ≥1 组 ≤10% | 无绝对尺度锚点（MoGe 相对深度） | 传感器深度通道 `sensor_depth/` + meta 写入 10/10 场景；工程锚点 LOO 场景中位 **1.94%**（≤5%、≤2% 均过）；paper-faithful 尺度离散度 IQR/中位 3.35–8.09%；无传感器回退 000055 **3.66%** ≤10%（其余 4 组未达如实）；锚点接入测量/深度入口 | **通过（硬/软均过；回退 1/5 达标如实）**；`docs/phase7/scale_anchor.md`、`runs_p7/p2/` |
| F3 | 穿透与重叠治理：≥15 故障例 + ≥15 负样本；检出 ≥95%、修复后无穿透 ≥90%、负样本误修 0（硬）；软：YCB 5 组 P-Pen 全部下降且 ≥3/5 <3% | Phase 6 v2 真实照片 P-Pen 6.7–100%、C5 0/5 | 故障注入 18 例 / 负样本 15 例：检出 **100%**、修复后无穿透 **100%**、误修 **0**；v2 回放：000057 P-Pen 19.44→13.89%（2 次调整），其余因误差超信任区间降级 untrusted（不越区间强移）；发现 pose-z 缺陷根因并修复（见 §2）；软目标未达如实（v2 仅 1 组下降；v4 评见 F4） | **硬门禁通过；软未达如实**；`docs/phase7/penetration_governance.md`、`runs_p7/p3/` |
| F4 | 真实照片 C5 复评 v3/v4：YCB 同 5 组 C5 ≥3/5（硬，统一谓词）、可执行率 ≥85%（硬）；软 5/5；HB + 扩展无门槛对照 | Phase 6 YCB v2：可执行 25/25=100%、C5 0/5 | YCB v4（pose-z 修复）：calls 700、导出 26/27=**0.963 ≥0.85 硬通过**、**C5 2/5**（000057、000051 通过；000050 13.3%、000049 26.7%、000055 40%）；HB v4：655 calls、22/22=100%、C5 2/5（000001/000003）；扩展 v4（000048/54/56/58/59）：707 calls、26/26=100%、C5 0/5；v3 缺陷代际保留 859/738/776=**2373 calls**、C5 0/1/0；v4 三批合计 **2062 calls** ≤ CP2 典型 2200 / 最坏 3120（双代际合计 4435 如实并列） | **硬门禁未达（C5 2/5 <3/5，如实；可执行率硬通过）；软未达**；`docs/phase7/real_photos_v3.md`、`runs_p7/p5/`；F4 语义=最终判定（见 §3 机制分析） |
| F5 | Sim-to-Real 边界量化：一条命令门禁，**退出码 0**、覆盖 YCB 5 + HB 5、schema（每维 `value/threshold/passed`）齐全、可重复、≥1 负例拒；四维数值化；边界条件与外观差距归因 | 未建立边界量化 | 命令/schema/覆盖 10 场景/可重复（两次逐字段零差）/负例拒绝（`negative_test_rejected=true`）全部满足；四维 locked 数值：scale **0.0281 ≤0.05 过**、lighting **0.4923 >0.35 且 hist 0.279 <0.60 未过**、material **ΔE 53.18 >10 未过**（DINO 降幅 0，P1 参考 0.5471）、domain **0.392/0.361 ≤0.60 过**；**正向门禁 exit 1** | **按计划字面两态：硬门禁未达（exit 1）**；机制子项全过、边界量化已交付；未达原因=真实域光照/材质差距被门禁正确检出（无显式光源、OBJ 无 MTL/UV/贴图），非门禁失灵；阈值未改。**用户终审维持字面「未达」**；机制完备备选口径仅作历史记录（§4） |
| F6 | det FD 双盆地守护：成对回归该物体零差或守护生效；不改 D1 comparison `ok` 定义、1e-4 容差、被比较集合；不跳过/豁免；D1 成对比较 ok=true；软：`fd_adaptive` 对照表默认不启用 | Phase 6/P1 首次成对尝试 tire_inflator 单点翻转 0.7371→0.7519（其余 19 物体零差） | 全 20 物体探测：同 seed 4 次重复 **20/20 逐位零差**；多 eps/adaptive 敏感 **15/20**（tire 本次探测稳定 0.7371，full-Adam 3 次参照亦 0.7371）；守护 `det_guard.yaml` + `det_guard.py` + `det_basin_probe.py` 诊断记录 16 物体；det 质量表更新（5 程序 + tire 单列）；`fd_adaptive` 仅实验对照默认关闭；最终 D1 成对回归 **ok=true**（run1/run2 全层零差，tire 0.737142857/false 两次一致，1e-4） | **通过**；`docs/phase7/det_quality_v2.md`、`runs_p7/p7/`、`regression_p7/final/comparison.json` |
| F7 | RSI 结构语义：≥3 种通过证据阈值入选（硬）；≥2 轮 CI（生成→双端门禁→D1→决策记录）；一条命令 CI；CP3 后合入或拒绝；软：合入 ≥2 helper | Phase 6：9 模板、14 helpers、1 轮、5 候选 | 模板库 9→**15**（新增 6 结构语义/变体，严格去重；圆弧 0/0、旋转阵列 1/3 证据不足未入选如实）；**4 种达阈值**（bevel_margin 9/16、row_step_half 5/8、centered_offset 4/6、double_bevel_inset 3/8）；2 轮 CI 均 `ok=true`（1602.6 / 1611.5 s，unit 527/30，候选 4/0 接受）；CP3 用户批准全部 4 个候选合入，`HELPER_NAMES` 14→**18**（软 ≥2 helper 达成） | **通过**；`docs/phase7/rsi_ci.md`、`runs_p7/p8/rsi_ci/`（含 `cp3_approval.json`）；最终回归 unit 532 覆盖新 helper/门禁单测 |
| F8 | 前后对比表（F1–F7 + Phase 6 长期数字 D2/D6/D7）、验收报告、Phase 8 交接、合并封存 | — | 本报告 + `docs/phase7/phase8_handoff.md`；最终 D1 `regression_p7/final/run1,run2` 均 `ok=true`、`comparison.json ok=true`（commit `0fb90f3`）；按用户确认合并 `main` 并尝试推送；台账结项 | **完成（合并/推送与台账见 §6）** |

## 2. Phase 7 发现并修复的缺陷/机制变更

1. **C5 判定分裂（P1，审查发现）**：旧 `real_runner.py` 与 `run_real_photos.py` 的
   `max_pen <= 0.05` 对负穿透恒真（5 cm 门禁失效）；统一为唯一实现
   `src/p2s/metrics/c5.py`（`ppen_percent < 3.0 and checked_pairs > 0 and
   abs(max_penetration_m) <= 0.05 and interaction.ok`），全仓库复用。v3/v4 批次中旧/新
   谓词通过数差异为 0（无 `max_pen < −0.05` 且 P-Pen<3% 的场景）。
2. **pose-z 缺陷（P3/P5 发现，用户决定全批 v4 重跑）**：`pose_from_unit` 原先把位姿
   z 固定为 0，真实域相机系物体位于 z≈0.8–1.5 m，导致所有真实交付物体挤在相机原点
   平面附近、彼此重叠。修复为 external placement z offset（`fit_program` 读
   `initial_pose.z` 设置 ContextVar、5D 优化搜索空间不变，RoboCasa D1 零差）。v3 作为
   「pose-z 缺陷代际」保留，v4 为修复后 F4 重判代际（`docs/phase7/real_photos_v3.md`）。
3. **退化网格消毒（P5）**：000051 的 `lying_food_can__v_body` 被 MuJoCo 以
   `mesh surface area is too small` 拒绝；新增 `mesh_sanitize.py` 确定性移除该视觉
   geom（保留碰撞 body），重评分 000051 C5 通过；渲染无该视觉网格已披露（P6 材质/
   域读数不含该物体）。
4. **fixture 测量改进（P1）**：墙段 run 合并（1%–99%）、0.03 m 剖面 bin、平滑谷底
   切分与 1.0 m 平铺先验；覆盖率 13/40→15/40、尺寸误差中位 0.2269→0.0840。
5. **守护与边界门禁新增**：P7 `det_guard.py`/`det_basin_probe.py`（诊断型，不改 D1
   口径）；P6 `sim2real_boundary_eval.py`（四维锁定阈值、schema、负例测试、可重复）。
6. **RSI 模板/helper**：`rsi_auto.yaml` 新增 6 模板，CP3 批准 4 helper 合入
   `dsl/helpers.py`。

## 3. F4 双代际与机制分析（保留交 Phase 8）

- **代际对比**：v3（pose-z 缺陷代际）YCB C5 0/5、v4（pose-z 修复）C5 **2/5**
  （000057、000051）；提升归因于 pose-z 放置缺陷修复（可执行率 v4 26/27=96.3% 硬过）。
- **最终判定**：C5 **2/5 未达 ≥3/5 硬门禁**（阈值未改，如实）。
- **机制三因**（供 Phase 8 处置）：
  1. 穿透/重叠测量与关联误差：剩余未过场景 P-Pen 13.3–50%，穿透对源于物体位置/
     尺度测量误差超过 P3 信任区间（v4 修复治理仅做区间内调整，未解对降级 untrusted，
     不做区间外漂移）；
  2. `000058`（P-Pen 20%）、`000056`（50%）、`000048`（7.1%）、`000054`（30%）等
     扩展场景穿透集中；HB `000008` 出现 −0.857 m 深穿透（50%）需优先定位；
  3. `000055` 的 `small_food_can` 作者预算耗尽（24/24 calls）未导出（可执行率仍
     26/27 硬过），000051 需网格消毒后通过；`000050/000049` 为 13.3%/26.7% 穿透未过。
- 三批调用：v3 2373（859+738+776）；v4 2062（700+655+707，含扩展 v4 首轮 429
  失败 0 call 后 452 call 重试）；每代际均 ≤ CP2 最坏 3120；v4 ≤ 典型 2200。

## 4. F5 Sim-to-Real 门禁判定（用户终审维持字面「未达」）

- **计划字面两态判定：硬门禁未达**——F5 判据含「退出码 0」，正向命令 exit 1
  （lighting 0.4923 >0.35、material ΔE 53.18 >10）。
- **必须并列的两个子判定**：
  - 门禁机制子项：**全过**（一条命令、覆盖 YCB 5+HB 5、schema 每维
    `value/threshold/passed/computable`、可重复两次逐字段零差、负例拒绝、校准自检）；
  - 边界量化交付：**已交付**（四维数值、每维「可接受/需干预」边界条件、逐场景表、
    外观差距归因、000051 无视觉网格披露）。
- **未达原因**：真实域光照/材质差距被门禁正确检出——交付 `scene.xml` 无显式光源
  （仅 MuJoCo 默认 headlight），OBJ 无 MTL/UV/贴图（默认灰材质）；尺度 2.81% 与
  域迁移 0.392/0.361 均通过，说明非相机/几何误差。补救=材质/贴图/灯光导出与标定。
- **终审结论**：用户终审（经 `p2s_design` 转达，2026-12-19）**维持字面「未达」**；
  「若按门禁机制完备解读则通过」的备选口径仅作历史记录保留，不再悬置。**禁止为
  凑 exit 0 修改任何阈值**。

## 5. Phase 6 长期数字（D2/D6/D7 口径）与 Phase 7 对照

| 口径 | Phase 4–6 长期数字 | Phase 7 对照 / 影响 |
| :--- | :--- | :--- |
| D2 参数找回（B6） | Phase 4 长期：程序级 6/30、逐 seed 72/150、Framed 均值 0.8306；Phase 5 E2 det vs full-Adam：Framed 0.7653→0.7773、找回 16/27→19/27（sand_art 单列） | 本轮不以 D2 为目标；det 质量表维持/补齐（P7 tire_inflator 单列：full-Adam 0.7371、det 0.7371、admitted=false，重复零差）；无阈值/配置变更，D2 长期数字沿用并保留 Phase 6 修复（admission 容差） |
| D6 评测口径 | Phase 5 metrics v2：DINOv3 均值 GT 0.835 / perceived 0.858、SigLIP-2 0.8264、AOR v2（旧标定输入代际） | P1 新标定输入重算：新原始几何 DINOv3 0.493–0.583 / SigLIP-2 0.714–0.778（旧程序两臂并列），几何类不同不跨代比绝对数；统一 C5 谓词；P6 真实域 DINO 域距离 0.392、SigLIP-2 0.361 |
| D7 外观 | Phase 4/5 旧输入数字；Phase 6 P4 在新输入 + P1 fixed replay：材质采纳 5/5、亮度 ≥50% 降幅 0/5、色差 5/5 未维持、DINO 4/5 不降 | P1 新代际真实交付 appearance：材质采纳 4/5 场景（layout04 未采纳）、亮度/色差见 `recalib_comparison.md`；P6 真实域材质/光照未闭环（ΔE 53.18、亮度差 49.2%）判为需干预边界；软目标未达如实 |

## 6. 最终回归、合并与封存

### 6.1 最终 D1 回归（代码/配置 commit `0fb90f3`）

- `regression_p7/final/run1`：`ok=true`，1644.3 s；unit **532 passed / 30 skipped /
  0 failed**；benchmark 30/30 build/export/parity；scenes 5/5 load+interaction；
  objects 20/20 build/export/validate（physics 10/20）。
- `regression_p7/final/run2`：`ok=true`，1625.5 s；同层计数一致。
- `regression_p7/final/comparison.json`：**`ok=true`**（`param_fraction=1e-4`、
  `framed_iou=1e-4`；benchmark_ids/benchmark_records/object_records/scene_records/unit
  全 true、unit notes=[]；20 物体参数与 Framed 逐项零差，tire_inflator 两次
  0.737142857/admitted=false 一致）。
- 守护诊断：`runs_p7/p7/det_guard/regression_guard_record.json`（16 sensitive 物体
  逐项零差，`diagnostic_only=true`、`comparison_untouched=true`）。
- 诚实记录：首次最终尝试 `run1_attempt1` 因
  `tests/unit/scene/test_mesh_sanitize.py` 退化网格夹具未触发预期 MuJoCo 错误导致
  unit returncode=1（run1 ok=false）；保留在 `regression_p7/final/run1_attempt1`；
  修正夹具（4+ 共点视觉网格 + `contype=0/conaffinity=0/group=2/mass=0`，单测通过）
  后重跑 run1/run2/compare 全绿。比较口径/阈值未改。

### 6.2 台账/合并/推送

- 执行台账：`~/robot/pixel2sim_phase7_Complete.md`（P0–P9 机读行全部勾选 + 结项记录）。
- 分支 `phase7`（自 `main@4a55c2e`）；用户确认后合并到 `main`（合并提交见台账与
  git log；作者 `GimpelZhang <zjunchuan@gmail.com>`，Co-Authored-By Claude Code）。
- 远端推送：环境无 HTTPS 凭证时如实报告失败（本地 `main` 领先 `origin/main` 的
  提交数记入交接）。

## 7. 总原则遵守

- 硬/软阈值、D1 容差（1e-4）、比较集合与一致性门控未改；未用放宽阈值换取通过。
- 未达项/负结果全部如实记录（F4 C5 2/5、F5 exit 1 光照/材质、fixture 软 60%、
  F2 回退 1/5、F3 软目标、F7 两个证据不足模板、P5 000055 预算耗尽等）。
- 旧证据（`runs_p3..p6`、`regression_p4..p6`、`scenes_p3_broken_baseline`、
  `docs/phase3..6`）只读保留；新产物只在 `runs_p7/`、`regression_p7/`、`docs/phase7/`。
- GPU 任务全程严格串行（watchdog 包装）；模型调用仅 P5 复评（v3+v4，详见 §3），
  P1 模型重跑 0；凭证未打印/未入库。
