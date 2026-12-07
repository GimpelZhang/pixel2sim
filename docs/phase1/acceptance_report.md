# pixel2sim Phase 1 验收报告

由 `p2s analyze acceptance` 自动生成；证据均指向仓库内 `runs/` 产物。

## A1–A7

| # | 判据 | 结果 | 证据 |
| :--- | :--- | :--- | :--- |
| A1 | 20 个正向程序自动导出 | **通过** | `runs/phase1/summary.json`：20/20 |
| A2 | 导出资产网格闭合 | **通过** | 正向报告中 closure_check_failed=0 |
| A3 | 关节全行程无穿透 | **通过** | 穿透类 finding：rest_overlap=0, collision=0, combined_collision=0 |
| A4 | MuJoCo 稳态 | **通过** | steady_state_failed=0 |
| A5 | 负向样本（含审查回归 n7） | **通过** | `runs/phase1_negative/summary.json`：7/7 |
| A6 | 确定性 | 一致（除 timestamp/duration_s） | 对 `runs/phase1/rigid_box` 连续两次 validate |
| A7 | 80 参考资产 | **80/80** 可加载；validate 通过 4/80 | `runs/phase1_reference/summary.json`；类别：{'closure_check_skipped': 5, 'collision': 57468, 'geometry_changed': 131, 'rest_overlap': 477, 'steady_state_failed': 13, 'closure_gap': 34, 'steady_state_motion': 3, 'travel_leaves_parent': 6, 'closure_check_failed': 2} |

## 最终阈值

| gate | value |
| :--- | ---: |
| closure_gap_max_m | 0.005 |
| floor_friction | 0.6 |
| penetration_tol_m | 0.002 |
| settle_drift_m | 0.002 |
| settle_joint_drift_prismatic_m | 0.002 |
| settle_joint_drift_revolute_rad | 0.02 |
| steady_max_speed_m_s | 5.0 |
| steady_steps | 1000.0 |
| steady_timestep_s | 0.002 |

## 参考资产通过率

- 80 个参考资产：80/80 可由 MuJoCo 加载；4/80 通过全部门禁。
- 失败类别分布：`{'closure_check_skipped': 5, 'collision': 57468, 'geometry_changed': 131, 'rest_overlap': 477, 'steady_state_failed': 13, 'closure_gap': 34, 'steady_state_motion': 3, 'travel_leaves_parent': 6, 'closure_check_failed': 2}`。
- 参考资产来自数据集自身的筛选，失败项按类别记录，不为了通过而放宽阈值。

## T7 参考资产加载抽查（前 10 个）

| 资产 | scene.xml 加载 | 关节 ref == q0 |
| :--- | :--- | :--- |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00001 | 是 | 是 |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00002 | 是 | 是 |
| aud_adjustable_loudspeaker-ddf8e3b3c2--00005 | 是 | 是 |
| aud_cd_player-eafbb3d319--00004 | 是 | 是 |
| aud_digital_piano-7e7ac65845--00001 | 是 | 是 |
| aud_digital_piano-7e7ac65845--00003 | 是 | 是 |
| aud_electronic_keyboard-18c307b1cc--00001 | 是 | 是 |
| aud_electronic_keyboard-18c307b1cc--00002 | 是 | 是 |
| aud_electronic_keyboard-18c307b1cc--00004 | 是 | 是 |
| aud_electronic_organ-2d2fc711c2--00001 | 是 | 是 |

## 执行过程中的偏离

1. **HuggingFace 限流**：匿名并发下载在 907/1324 资产处触发 429；随后由启动器从 `user_access_methods.txt` 读取 HF token 注入环境变量，未回显、未入库。
2. **关节类型**：数据集只有 revolute/prismatic（continuous/fixed 为 0 个资产）；`continuous` 由 DSL 的旋钮测试程序覆盖。
3. **Blender RPC**：按用户确认，Phase 1 采用每次请求一个容器进程 + JSON 请求文件；常驻 RPC 由 `p2s_design` 后续按现实情况决定。
4. **CoACD**：按连通壳分解（凸壳直接取凸包，凹壳才调 CoACD），避免多盒相交网格的昂贵重网格化；与计划 T6「逐实体」一致。
5. **OBJ 顶点分裂**：加载时合并重合顶点（忽略法线/UV），否则完好的闭合网格会被误判为开放；不改变几何。
6. **碰撞体自相交**：`python-fcl` 不在环境内，`self_intersections` 报告为空，按计划该项只报告、不参与门禁。
7. **大网格闭合检查**：以下参考资产的视觉网格 >20 MB，导出时跳过修复，validate 记录 `closure_check_skipped`（只报告），未做闭合验证：aud_adjustable_loudspeaker-ddf8e3b3c2--00001/speaker_head, aud_adjustable_loudspeaker-ddf8e3b3c2--00005/speaker_assembly, aud_digital_piano-7e7ac65845--00001/fixed, aud_stationary_powered_speaker_rigid_controls-5127652201--00004/housing, fur_pivot_mounted_sand_art-8aaa2272cb--00003/rotating_chamber。
8. **独立审查**：三次委派的 code-reviewer agent 挂起后，p2s_design 直接审查了门禁逻辑四文件（validate.py、joint_sweep.py、steady_state.py、mjcf_export.py），发现并已修复：单关节扫描漏检固定连接的随动子树、collider_fallback 未进入 report.json、碰撞摩擦未按材质写入、fixed 关节的closure_gap、大网格跳检数量；新增负向回归 `n7_arm_pad`。`p2s_design` 已对 `cce6e92` 最终确认结项，无遗留必须修改项。

## 未解决的问题

- `extrude`/`revolve` 的法线方向依赖 bmesh 重算；极端自交轮廓仍可能生成非流形网格，由 T5 的 D/E 兜底并报告 `geometry_changed`。
- 参考集的静止穿透主要是同链 Link 对（数据集粗凸包填满内腔）。CP2 已决定：导入资产保留数据集碰撞体；`fixed*` 根 Link 视为 anchored，其余仅整体漂移/速度失败记为只报告 `steady_state_motion`；详见 `docs/phase1/gate_calibration.md`。
- 5 个 >20 MB 网格的闭合检查未执行，仅记录 `closure_check_skipped`：aud_adjustable_loudspeaker-ddf8e3b3c2--00001/speaker_head, aud_adjustable_loudspeaker-ddf8e3b3c2--00005/speaker_assembly, aud_digital_piano-7e7ac65845--00001/fixed, aud_stationary_powered_speaker_rigid_controls-5127652201--00004/housing, fur_pivot_mounted_sand_art-8aaa2272cb--00003/rotating_chamber。
