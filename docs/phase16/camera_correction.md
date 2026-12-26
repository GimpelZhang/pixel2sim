# Phase 16 P1 · 相机校正联合拟合（论文 A.3.3 场景 lane）

- 任务：F1；机制 `p1_camera_correction`；零模型调用（确定性 optimizer）。
- 实现：
  - `src/p2s/optimizer/camera_correction.py`：per-frame 6-DOF 相机校正（相机系
    rpy ±2°/轴、t ±3 cm/轴，`T' = dT @ T`；u∈[0,1]⁶，u=0.5=identity）；
  - `src/p2s/optimizer/fit.py`：相机校正作为可微张量与 constants/pose 进同一
    CEM + Adam 搜索；`src/p2s/dsl/twin/render.py` 支持逐 batch 相机变换张量；
  - 默认关（`P2S_CAMERA_CORRECTION`）；与 constants/pose 同受 identifiability
    （τ=20 px/视图，冻结不敏感视图）、admission 约束；相机校正参数过 parsimony
    （撤销代价 <0.002 即退回）；越界步投影在界内、admission 拒越界/非有限。
  - 评测对齐（spec §1）：OFF 臂=`runs_p16/base_arm`（组合 P15 终态基臂）用原
    运行时相机；ON 臂=`runs_p16/p1/arms/p1_camera_correction` 用自身修订相机
    （`runtime_input/estimated_cameras.p1_camera_correction.json`，按对象 admitted
    拟合的逐视图校正取中位数）；两态各自重算 Umeyama，禁止共用映射；GT 不入
    运行；相机误差仅评测侧诊断（`runs_p16/p1/camera_correction_diag.json`，按各
    自 Umeyama 对齐后计）。
- 上界预注册：受 oracle 感知上界 **+0.0444** Obj 约束（Phase 13）；失败判据：五项
  护栏任一劣化→回退并记「已实现未采纳」。
- 两态结果（全量列，9 场景等权；off=`runs_p16/p0/base_arm_eval.json`；on=
  `runs_p16/p1/arm_eval_p1_camera_correction.json`）：

| 指标 | P15 终值 / off 基线 | P1 ON | Δ vs 两态基线 | 护栏 |
| :--- | ---: | ---: | ---: | :---: |
| 全量 Obj@25% | 0.344444 | 0.300000 | **−0.044444** | ✗ |
| 同集 Obj@25% | 0.526316 | 0.456140 | −0.070175 | — |
| 全量 Pair@10cm | 0.057591 | 0.020202 | **−0.037389** | ✗ |
| 同集 Pair@10cm | 0.103448 | 0.034483 | −0.068966 | — |
| 固定分母覆盖 | 47.912415% | 48.186140% | +0.273725 pp | ✓ |
| 全量 OCD (cm) | 79.292509 | 85.664504 | **+6.371995** | ✗ |
| 测量残差份额 | 0.819270 | 0.697440 | **−0.121830** | — |
| 邻接对偏移中位 (m) | 1.289822 | 1.376783 | +0.086961 | — |
| Scene DINOv3 | 0.6613692（组合臂新测值） | 0.6567721 | **−0.004597** | ✗ |

- 护栏判定：失败指标 `obj_at_25_full / pair_at_10cm_full / ocd_cm_full /
  delivered_arm_dinov3`；ON 臂 DINO 0.656772 亦低于绝对地板 0.6584620916。
  → 按规则回退，记「已实现未采纳」（`adopted=false`，
  `realized_not_adopted_disclosed=true`）；F1 机制层**未达如实**。
- 诊断披露：相机校正由对象拟合给出，按视图跨对象中位聚合后，评测侧对齐后相机
  误差 vs GT（中位）在 8/9 场景升高（如 layout02 0.566°→1.028°、layout06
  0.352°→2.016°；layout10 无校正）；平移误差多略升（如 0.0180→0.0301 m）。
  残差份额下降（−0.122）但摆放/分配指标劣化，机制净效应为负。
- P1+P2 分列说明：P2（constants 物化）若采纳才构成「P1+P2（constants 物化）」组合；
  当前 P1 单独（仅 pose 生效）结果如上（P2 结论见 `docs/phase16/fit_chain.md`）。
- 构建细节：`runs_p16/p1/camera_correction_arm_build.json`（90 对象重拟合：
  admitted 49、0 failed；85 个场景视图有非零聚合校正（仅 layout10 全 0）；`camera_correction_diag.json`
  记录逐视图 before/after 与 aggregate_views）；`camera_correction_summary.json`
  为门禁输入；样本 smoke 见 `runs_p16/p1/smoke/`。
- 清洁/指纹边界：面向几何/相机层，不写渲染纹理；清洁五查终评见 P5/P6。
