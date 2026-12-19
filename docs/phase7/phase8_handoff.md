# Phase 7 → Phase 8 交接

## 1. 交付状态

- 分支：`phase7`（基线 `main@4a55c2e`）；最终代码/配置/测试 commit `0fb90f3`，
  最终 D1 回归 `regression_p7/final/run1,run2` 均 `ok=true`、`comparison.json`
  `ok=true`（unit 532 passed/30 skipped/0 failed；benchmark 30/30；scenes 5/5；
  objects 20/20，physics 10/20；20 物体参数与 Framed 逐项零差）。
- 验收报告：`docs/phase7/acceptance_report.md`；F1–F8 判定齐备：F1 硬过/软未达、
  F2 过、F3 硬过/软未达、F4 硬未达（C5 2/5）、F5 按计划字面未达（exit 1，光照/材质
  需干预；机制子项全过；用户终审维持字面「未达」，机制完备备选口径仅历史记录）、
  F6 过、F7 过、F8 完成。
- Phase 7 文档包：`docs/phase7/{c5_unification,fixture_fidelity_p7,input_consumption,
  recalib_comparison,scale_anchor,penetration_governance,real_photos_v3,
  sim2real_boundary,det_quality_v2,rsi_ci,regression,acceptance_report}.md`。
- 证据根：`/mnt/E/pixel2sim/runs_p7/{p0,p1,p2,p3,p5,p6,p7,p8}`、
  `/mnt/E/pixel2sim/regression_p7/{baseline,p1,p5_posez,final}`；旧证据只读未改。
- 运行纪律：所有 GPU 长命令用 `tools/watchdog/watchdog.py run` 包装，严格单 GPU
  任务串行；`tools/watchdog/watchdog.py state` 管理会话状态；凭证只在环境变量，
  未打印/未入库。

## 2. 本轮主要产出（可复用组件）

| 组件 | 作用 |
| :--- | :--- |
| `src/p2s/metrics/c5.py` | 全仓库唯一 C5 谓词（`ppen<3% and checked>0 and abs(max_pen)<=0.05 and interaction.ok`） |
| `src/p2s/io/legacy_guard.py` | 旧证据只读写入保护 |
| `src/p2s/measurement/scene_fixtures.py` | fixture 测量改进（墙段合并、0.03 m 剖面、谷底切分） |
| `src/p2s/perception/scale_anchor.py` + `sensor_depth.py` | BOP 传感器深度绝对尺度锚点、paper-faithful 并列、桌面先验回退 |
| `src/p2s/scene/penetration_repair.py` | 真实域穿透/重叠治理（信任区间、去重/分摆/unmeasured、issue ledger） |
| `src/p2s/scene/mesh_sanitize.py` | 退化视觉网格确定性消毒（保留碰撞 body） |
| `src/p2s/optimizer/params.py` + `fit.py` | 真实域 initial pose z 外部放置偏移修复（5D 优化不变） |
| `src/p2s/optimizer/det_guard.py` + `configs/det_guard.yaml` | det FD 双盆地诊断守护（不改 D1 比较口径） |
| `configs/rsi_auto.yaml` + `src/p2s/dsl/helpers.py` | 结构语义模板 6 新增 / helpers 14→18（CP3 批准） |
| `tools/phase7/*` | 重算、尺度评估、穿透注入/回放、P5 报告、P6 边界门禁、P7 探测/full-Adam 参照 |

## 3. Phase 8 候选方向（按优先级）

1. **真实域规模化收口（F4/F5 未达项）**
   - F5 光照/材质边界：为真实交付 `scene.xml` 导出材质/贴图/UV 与显式灯光（或相机-
     灯光标定），补齐 `scene.xml` 背景/桌面几何；重跑
     `tools/phase7/sim2real_boundary_eval.py`，目标将 lighting/material 压入
     35%/0.60 与 ΔE≤10/降幅≤0.02（阈值不变）。
   - F4 C5 2/5：对 P-Pen 13–50% 未过场景做误差分解（测量/关联误差 vs 几何尺度 vs
     穿透治理信任区间），优先 HB `000008` −0.857 m 深穿透与扩展 `000058/000056`
     20–50%；`000055` small_food_can 预算策略与作者预算评估（不改 CP2 硬预算需用户
     确认）；重评 C5 目标 ≥3/5（阈值不变）。
   - 000051 的 `lying_food_can` 需重新生成可渲染视觉网格（当前渲染无视觉 mesh）。
2. **外观软目标闭环**
   - 真实域 P6 四维中的 lighting/material 与 Phase 6 P4 RoboCasa 材质采纳（5/5）打通；
     亮度中位差/直方图交与 ΔE 目标门槛不变，建立真实域材质/灯光拟合与验收门禁。
3. **论文完整 RSI 门禁体系**
   - 当前 15 模板/18 helpers；`arc_span_step`（0/0）与 `rotational_array_pitch`（1/3）
     证据不足未入选，需要更多语料或新模板；沿 `tools/phase6/rsi_ci.py run --round N`
     多轮 CI + CP3 流程。
4. **未达/诚实项处置（不重开阈值）**
   - F1 fixture 软覆盖 15/40=37.5%（目标 ≥60%）：上柜/多墙面归属与深度偏置；
   - F2 无传感器回退仅 000055 3.66%（其余 4 组 >10%）；
   - F3 软目标（YCB P-Pen 全部下降且 ≥3/5 <3%）v4 仍未达（见 F4）；
   - F4 双代际成本 4435 calls 如实保留；F5 用户终审维持字面「未达」（机制完备备选口径
     仅作历史记录）；
   - P0/P1 曾出现的 tire_inflator 0.7519 偶发盆地：P7 守护已诊断记录，后续若再触发
     通过 `runs_p7/p7/det_guard/regression_guard_record.json` 轨迹排查。

## 4. 关键数字索引

- 最终 D1：`regression_p7/final/comparison.json`（ok=true，commit `0fb90f3`）。
- P5 v4：`docs/phase7/real_photos_v3.md`、`runs_p7/p5/{ycb/ycb_v4,hb/hb_v4,
  expansion/exp_v4}`；双代际 v3 2373 calls / v4 2062 calls；F4 C5 2/5。
- P6：`docs/phase7/sim2real_boundary.md`、`runs_p7/p6/{sim2real_gate.json,
  sim2real_gate_repeat.json,sim2real_gate_negative.json}`；scale 0.0281、lighting
  0.4923、material ΔE 53.18、domain 0.392/0.361；正向 exit 1、负例拒绝 true。
- P7：`docs/phase7/det_quality_v2.md`、`runs_p7/p7/{det_basin,det_basin_full_adam,
  det_guard}/`；probe 20 物体、15 敏感、tire 0.7371/0.7371。
- P8：`docs/phase7/rsi_ci.md`、`runs_p7/p8/rsi_ci/{round1,round2,cp3_approval.json}`。
- P1/P2/P3：`docs/phase7/{recalib_comparison,scale_anchor,penetration_governance}.md`。

## 5. 复现/环境提示

- 入口：单元/回归/渲染/拟合在 `tools/run.sh` 容器中执行；GPU 任务严格串行。
- 校准自检前置：`tools/phase7/calibration_preflight.py`（内调
  `tools/phase6/verify_render_calibration.py`）。
- P5 真实照片复评：`tools/phase5/run_real_photos.py --out ... --run-id ... --scenes ...`
  （输出根须在 Phase 7 可写根；旧 `runs_p3..p6` 由 `legacy_guard` 保护）。
- P6 门禁：`tools/phase7/sim2real_boundary_eval.py --scenes ycbv:... --homebrewed
  --out ...`（默认 run roots 指向 v4）。
- P7 探测：`tools/phase7/det_basin_probe.py --objects all --repeats 4 --eps
  1e-3,2e-3,5e-3`；报告层 full-Adam：`tools/phase7/det_full_adam_ref.py`。
- 最终文档提交仅在代码 commit `0fb90f3` 之后做 docs/台账更新；合并/推送状态见台账
  与 git log。
