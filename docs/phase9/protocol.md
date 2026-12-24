# Phase 9 实验协议 v3（继承 Phase 8 protocol 的修订版）

- **版本定义**：本文件为 **protocol v3**，在 Phase 8 protocol v1（`docs/phase8/protocol.md`）
  基础上修订：新增 Phase 9 判据（F1–F7）、冻结基线链、CP0 预算与判分器许可、
  v1 delta 符号锁定、指标清洁纪律（几何+纹理双检）、GT-free 运行期约束、防 trust-drop、
  测量回炉纪律。阈值/聚合/分母/失败场景规则/调用计数以机读冻结文件
  **`configs/gate_p9.yaml`** 为准；终评脚本 `tools/phase9/final_gate.py` 只读该文件。
- 计划：`~/robot/pixel2sim_phase9_plan.md`（2026-12-23 v2）。
- 运行基线：`main@79de6e3`（Phase 8 合并并推送完成）。
- 运行根：`/mnt/E/pixel2sim/runs_p9/`；回归：`/mnt/E/pixel2sim/regression_p9/`。
- Phase 8 全部约定（/mnt/E、右手系、author `GimpelZhang`、凭证严禁、子代理
  `deepseek-v4.1-flash`、GPU 串行+看门狗、预算熔断、两态判定、旧证据只读、GT 防泄漏、
  RGB-only 输入链、三列对照、v1 绝对值不并排）继续有效。

## 1. 冻结基线（Phase 8 清洁口径）

| 指标 | 基线值 | 口径 |
| :--- | :--- | :--- |
| Obj@25% | 0.14444 | `runs_p8/p3` full 臂，9 场景等权 |
| Pair@10cm | 0.003831 | 同上 |
| OCD | 84.78 cm | 同上 |
| Closed 主 | 100.0% | 已交付场景等权；覆盖惩罚次口径 final 57.0%（P3 full 52.5%） |
| Scene DINOv3 | **0.585** | **appearance-only（无回贴背景层）** `runs_p8/p7/final_appearance_only`；P3 full 裸基线 0.565 |
| 材质 ΔE | 41.62 | 清洁口径合成域边界（`boundary_synth_appearance_only.json`） |
| MLLM clean | 1.00/1.00/1.00 | `runs_p8/p7/final_appearance_only/mllm_summary_final.json`，判分器 gpt-6-luna |
| P-Pen rest 中位 | 25.0% | Phase 8 P3 full |
| P-Pen union 对计数 | 3.81% | Phase 8 final；全状态并集穿透对象计数 `[5,9,3,3,3,0,0,2,0]` |
| v1 (full / w/o_both) | 48.89 / 47.78 | 锁定 delta = full − w/o_both = **+1.11 pp**（旧字段 `v1_arm_w_o_both_to_full_delta_pp` 方向相反，禁止复用） |
| 调用深度 | 82.1（78–87）/场景，总 739 | P3 full，`traces/tool_receipts.jsonl` 计数 |

基线链：F1 相对 Phase 8 清洁基线；F2 相对「F1 修复后单遍运行」并对照论文锚点；
F3 P-Pen 地板相对 Phase 8 final、OCD 防回退相对同 run 修复前（评估侧）。

## 2. 聚合与失败场景规则（frozen）

- 9 场景等权（`robocasa_layout02_style01` … `robocasa_layout10_style01`）。
- 失败场景：P-Pen 填 100%；OCD 填最差观测 / GT 对角线；Obj@25%、Pair@10cm 填 0；
  Closed / Scene DINOv3 / MLLM 用有效场景等权 + 「未交付」单列。
- 调用计数：模型 API 调用（plan_call/协调器/作者/critic/重试，`tool_receipts.jsonl` 计数）；
  感知模型推理（SAM3/MoGe/VGGT）不计 calls 但记墙钟。F2 硬上限 **≤500 calls/场景**。
- 判定一律两态（过/未达），未达如实，不改门槛。

## 3. 判据（F1–F7，阈值逐条见 `configs/gate_p9.yaml`）

- **F1 测量闭环**：单遍+会话内重测运行；fallback ≤20%（硬）/≤10%（软）；
  Obj@25% ≥0.30（硬）/≥0.42（软）；Pair@10cm ≥0.05（硬）/≥0.15（软）；OCD ≤50 cm（硬）。
  重测机制单测+故障注入 15 例过。
- **F2 深化编排臂（CP0 已批准）**：多轮（3–6 轮）+轻量 critic；Obj@25% ≥0.45（硬）/
  ≥0.58（软）、Pair@10cm ≥0.12（硬）、OCD ≤35 cm（硬）、≤500 calls/场景（硬）；
  四臂从深化臂产物机械重派生；质量-调用曲线对照 E.4/E.5 锚点（197→0.583、1085→0.660）。
- **F3 穿透与摆位联合收敛**：全状态并集穿透对象数 ≤1 的场景 ≥8/9（硬）；
  同 run 修复后 OCD 不上升（评估侧核对，硬）；intra-object 自交对象数=0 的场景 ≥8/9
  （硬；pilot 于 P1 后、CP1 前完成）；P-Pen rest 中位 ≤10%、union 对计数 ≤3.81%（硬）；
  负样本误修 0。
- **F4 外观材质闭环（清洁渲染）**：Scene DINOv3 ≥0.65 且相对清洁基线 +≥0.10（硬）；
  材质 ΔE ≤20（硬）；合成域边界 lighting 过（硬，rel≤0.35 或 hist≥0.60）；
  material 维仅记录（参考 ΔE≤10）；MLLM 清洁口径软目标 ≥2.0/理想 ≥3.0，不设硬门禁。
- **F5 消融与 v1 复测**：**delta = full − w/o_both**（锁定；v1 Table 5：0.67−45.41 =
  −44.74 pp；Phase 8：+1.11 pp）；full − w/o fitting ≥0.03（硬）；w/o repair 相对 full
  差可测（Closed 差 ≥2pp 或穿透对象数差 ≥1/场景均值，硬）；v1 delta 符号为负（硬）、
  |delta|≥20pp（软）。`final_gate.json` 字段改名 `v1_delta_full_minus_w_o_both_pp`，
  旧字段禁止复用（单测 `tests/unit/metrics/test_phase9_gate.py`）。
- **F6 真实照片域收口**：YCB 5 组 C5 ≥3/5（硬，统一谓词阈值不动）；真实域边界四维
  全测：lighting 过（硬）、material 软仅记录、scale 按有无 sensor_depth 处理并披露、
  domain 记录复测；可执行率 ≥85%（硬）。
- **F7 判分/基准/清洁审计**：官方判分器复评硬（CP0 批准访问；判分器选型维持
  **gpt-6-luna**，自评偏置披露；不可得则本项未达如实）；DINOv3 权重版本钉死并与
  Phase 8 基线一致性验证（硬）：`vit_base_patch16_dinov3.lvd1689m`，snapshot
  `c6a5fb7d…`，`model.safetensors` SHA-256 `1f9ed8a2…26332`
  （`docs/phase9/dinov3_weights.json`）；v1 P-Pen 社区口径核对记录；清洁审计硬：
  终评全部硬判据渲染过「无观测回贴」自动断言（几何面片+纹理资产双检，
  `tools/phase9/clean_render_audit.py`）。

## 4. 纪律（硬）

- **指标清洁纪律**：硬判据渲染禁止观测回贴（`p8_backdrop` 类几何面片 **与** 观测烘焙
  UV 纹理资产）；材质限参数化形式（逐 geom 基色/缩放、低维调色板、由拟合参数程序化
  生成的纹理）；观测像素仅允许进入拟合参数（标量/低维向量）。背景层永不进判据。
- **GT-free 运行期约束**：修复/摆位/重测运行期决策只用无 GT 信号（测量盒一致性、
  跨视图证据、邻接偏移、trust interval、支撑约束）；GT 指标只在评估侧计算。
- **防 trust-drop**：不得删除/合并/移出未匹配或低置信对象以降低穿透指标；
  对象保留策略变更必须报 CP1。
- **测量回炉纪律**：fallback 必须标 `confidence.kind=low` 且带重测资格；
  low 置信对象不得静默定稿。
- **判据冻结**：本文件 + `configs/gate_p9.yaml` + `tools/phase9/final_gate.py` 于 P0
  冻结；聚合方式不得中途更改。

## 5. CP0（2026-12-23 用户批准）

1. 深化编排臂预算批准（F2：250–500 calls/场景 × 9 ≈ 2,250–4,500）；
2. 真实域复评预算（YCB 5 组 ~700 calls，上限 860；可选 HB 对照 ~650）；
3. 合计典型 ~3,000–5,400、最坏 ≤7,500（含标定与重测开销余量）；
4. MLLM 官方判分器访问许可批准；判分器选型维持 gpt-6-luna（Phase 8 决定）。

CP1（P1 后，测量闭环结果解读）、CP2（P3 前，1 场景标定后报量）、
CP3（P5 后，消融/v1 复测结论与目标维持确认）待办。

## 6. 冻结文件清单

- `configs/gate_p9.yaml`（判据/聚合/预算）
- `tools/phase9/final_gate.py`（终评脚本）
- `tools/phase9/clean_render_audit.py`（清洁审计）
- `tools/phase9/pin_dinov3.py` → `docs/phase9/dinov3_weights.json`
- `tools/phase9/v1_delta_recompute.py` → `runs_p9/p0/v1_delta_recomputed.json`
- 单测：`tests/unit/metrics/test_phase9_gate.py`
