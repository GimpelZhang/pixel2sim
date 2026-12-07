# Phase 2 交接：必须带过去的三个后果（来自 p2s_design 复核，2026-12-07）

1. **参考集不能用来验证行程扫描门禁。**
   80 个参考资产里 73 个会因数据集自带碰撞体（粗凸包、填满内腔）在 rest_overlap/
   collision 上失败；这是 CP2 已确认的已知结果，不是阈值问题。
   参考集只用于「80/80 可加载」和记录通过率。要验证行程扫描门禁，应使用 DSL
   测试程序或重新生成碰撞体后的资产。

2. **来自网格壳的碰撞体都会遇到同链 Link 穿透问题。**
   不仅数据集资产；本管线自己生成的**非基元实体**（多实体 Link、extrude/revolve/
   loft/tube 等）也会用 CoACD 生成碰撞体，同样可能出现父子 Link 穿透。
   本次实验（20 个导入资产，CoACD + 20 s 超时 + 整壳凸包回退）显示重生成并未改善：
   最新一轮 3/20 全门禁通过、4/20 同链 ≤2 mm，部分资产显著更差；9/20 资产至少有一个
   Link 回退为整壳凸包（共 12 个 Link），回退会填满内腔并放大穿透。因此这组数据
   既不能证明“重生成本身可行”，也不能排除；CoACD 分解带内腔网格壳是否可行，
   截至目前**没有被证实**。
   Phase 2 需要单独设计：孔洞/内腔的显式建模，或碰撞体的薄壳化，或接受并声明
   `contact_exempt`。

3. **「根 Link 名称以 fixed 开头即视为固定安装」依赖数据集命名习惯。**
   这是 CP2 稳态策略的实现依据（跳过整体漂移/速度检查）。换一批资产或不同来源时
   必须重新确认命名/元数据约定，不能默认沿用。

## 附：本阶段已实现、Phase 2 可直接复用的东西

- `--regenerate-colliders`（含 CoACD 子进程隔离、20 s 超时、整壳凸包回退，回退会写
  `collider_fallback` finding）。
- 数据集的 `mjc_friction_solimp` / `mjc_mimic_solver` 已进入导入器与 MJCF。
- `steady_state_motion` 只报告类别、`anchored_hint`（fixed* 根）规则。
- 单关节扫描已覆盖被驱动 Link 的固定连接随动子树（`n7_arm_pad` 回归）；
  碰撞几何按 `physics_priors.material_sliding_friction` 写 `friction`，地面摩擦由
  `gates.floor_friction` 配置；`collider_fallback` 会进入 `report.json`（只报告）。
- 参考集报告与实验数据：`runs/phase1_reference/`、`runs/collider_exp_light/`、
  `runs/solimp_exp/`；汇总见 `docs/phase1/gate_calibration.md`。
