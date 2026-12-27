# Phase 17 P2a · 局部位姿精修（F2a）

- 任务：F2a `p2a_local_pose`；预注册：中心桶 −2~−5、OCD −5~−18 cm（数学上界 ≤20 cm）、
  Obj +0.02~+0.05（`docs/phase17/bridge_table.md`）。
- 实现：`src/p2s/scene/global_pose_local.py`（默认关 `P2S_LOCAL_POSE_REFINE`）。
  - 输入：对象 `fit.json` 起始位姿、程序 twin、运行期证据掩码/深度、观测相机；无 GT。
  - 目标：twin 渲染-比对 objective = mean silhouette IoU − 0.25 × mean depth
    residual (m)（canonical 证据视图，128 px）；**严格改善才接受**（eps=1e-6），
    ≤3 轮确定性坐标候选（步长 0.10 m/10° → 0.05 m/5° → 0.025 m/2.5°）。
  - 边界：**±0.2 m / ±20°**（欧氏增量范数差；任何候选超出即裁剪/拒绝；逐轮 ledger
    `local_pose_refine.json`；`bound_violation` 硬断言）。不动 facts 测量盒中心；
    不改几何常量/程序；scene.xml 经 `update_scene_object_poses` 更新（保外观）。
- 臂构建（`runs_p17/p2a/arms/p2a_local_pose`；独立物化拷贝，无 symlink，源 digest
  未变；watchdog `p17-p2a-arm-build` rc=0 86.1 s）：
  - 87 对象处理（90 中 3 个 `no_observation_views` 跳过：layout06 p3_sink、layout09
    countertop_microwave、layout10 refrigerator）；**83 accepted**；
  - max |Δt| **0.175 m** ≤0.2、max |Δr| **17.5°** ≤20°、bound_violation **0**；
  - 对象 local_pose_refine.json 写入臂内；GT-free scan 9/9 通过。
- 两态结果（全量列；off=`runs_p17/p0/off_arm_repaired`；on=上述臂；
  `arm_eval_p2a_local_pose.json`）：

| 指标 | off（P16 冻结） | on | Δ |
| :--- | ---: | ---: | ---: |
| 全量 Obj@25% | 0.344444 | 0.333333 | **−0.011111** |
| 同集 Obj@25% | 0.526316 | 0.508772 | −0.017544 |
| 全量 Pair@10cm | 0.057591 | 0.053760 | **−0.003831** |
| 同集 Pair@10cm | 0.103448 | 0.086207 | −0.017241 |
| OCD full (cm) | 79.292509 | 79.675747 | **+0.383238** |
| OCD same-set (cm) | 81.781758 | 82.801891 | +1.020133 |
| 测量残差份额 | 0.819270 | 0.681931 | **−0.137339** |
| 固定分母覆盖 | 47.912415% | 47.662842% | **−0.249573 pp** |
| 邻接中位 (m) | 1.289822 | 1.349049 | +0.059228 |
| Scene DINOv3 | 0.6613692 | 0.6686779 | **+0.007309** |

- 护栏：失败 [Obj, Pair, 覆盖, OCD] → **回退「已实现未采纳」**；F2a 机制层未达
  如实。预注册未达（Obj 反向 −0.0111；OCD 反向 +0.38；中心桶 25 vs 26 = −1 但
  整体摆放劣化）；区间不修订。DINO +0.0073 与份额 −0.137 如实披露（单一维度改善
  不能抵消四项护栏）。
- 轻量归因（`runs_p17/p1/identity_binding_attribution.json::p2a_light_attribution`）：
  丢失 1 个通过对象 = layout07 `p3_free_box`（old err 0.020 m → new 0.162 m > tol
  0.10 m；accepted Δt=0.152 m/Δr=0；objective 0.0252→0.0572、silhouette IoU
  0.071→0.092、depth residual 0.183→0.138 m；仅改 pose 不改 facts）。属目标函数/
  ±0.2 m 界内设计与 Obj 容差交互，非实现 bug。
- 门禁输入：`runs_p17/p2a/local_pose_summary.json`。
