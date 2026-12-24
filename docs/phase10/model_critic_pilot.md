# Phase 10 P4 · 带证据模型 critic 试点（F4）

- 配置（冻结规格）：`configs/critic_model.yaml`（模型 `gpt-6-luna`、端点 env 名、
  输入证据白名单 RGB/掩码/深度/测量盒摘要、**GT 禁入**、prompt 版本/hash
  `phase10_critic_pilot_prompt_v1` / `e5bfb956…308d`、输出 schema、计数与 trace 格式、
  layout08 单场景、≤5 calls、最多 4 条修正、|δ|≤0.50 m、条件扩展阈值 Obj +0.02）。
- 工具：`tools/phase10/model_critic_pilot.py`；输出
  `runs_p10/p4/model_critic_pilot.json`、receipts `runs_p10/p4/traces/tool_receipts.jsonl`
  （去重键 `(object_id, round, role, call_seq)`）。
- 试点场景：`robocasa_layout08_style01`（修正仪器主仪器基线 Obj 0.30 / Pair 0.1111 /
  OCD 83.78 cm，来自 `runs_p10/p1` P1 精化运行）。

## 1. 对照设计与执行

| 分支 | 调用 | 方法 | 结果（Δ vs baseline） |
| :--- | ---: | :--- | :--- |
| 确定性 critic | 0 | 交付中心→测量盒中心装配残差 top-4（|δ|≤0.5 m） | Obj **+0.0**、Pair +0.0、OCD **+8.79 cm**（变差） |
| 模型视觉 critic | **3**（≤5 上限；其中前 2 次 reasoning 耗尽 token 未产出文本，第 3 次 3000 token 产出合法 JSON） | 4 张 runtime RGB 视图 + runtime 对象表（无 GT）；返回 JSON 修正 | Obj **+0.0**、Pair +0.0、OCD **+0.00 cm**（模型返回 `corrections: []`，理由：可见物体与周围柜体对齐，仅凭中心差无明确摆位错误） |

## 2. GT-free 与调用留痕

- `gt_in_input_verified = true`：payload 扫描 `scenes_p8/_gt` / `gt_objects` /
  `gt_cameras` / `gt_scene` / `fixture_boxes` / `ground_truth` 均无命中；图像仅来自
  `runs_p8/p2/<scene>/runtime_input/rgb`。
- receipts（3 条）：call_seq 1/2 ok=true parse_ok=false（reasoning-only，保留如实）；
  call_seq 3 ok=true parse_ok=true n_corrections=0。总调用 **3**（≤5；CP0 critic 试点
  预算 ~5–50 内）。

## 3. F4 判定与条件扩展

- 试点完成并成文：**是**（硬过）；对照确定性 critic 同场景同预算完成；calls=3≤5；
  GT-free 校验通过。
- 模型 critic 在该场景 Obj@25% 增量 **0.000 < 门槛 0.02** → **不触发扩展**（止步试点，
  如实记为负结果：在当前视觉输入与提示下，模型 critic 未给出有价值摆位修正；
  确定性装配残差 critic 反而使 OCD +8.79 cm 变差）。
- **F4 整体（硬）判定：过**（试点完成 + 比较记录；条件扩展未触发，如实记录）。
