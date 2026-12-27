# Phase 18 → Phase 19 交接

- 阶段：Phase 18（分支 `phase18`，自 `main@635156c` 拉出；计划 v2 sha256 `1e12526b…`）；收官 2026-12-27。
- 运行根：`/mnt/E/pixel2sim/runs_p18/{p0,p1,p2,p3,p4,p5}`；回归 `/mnt/E/pixel2sim/regression_p18/{baseline,final}`。
- 结果：F1/F2/F3 机制层未达如实（P1/P2/P2-交付链/P3 全被护栏拒 → 采纳 ∅）；F4 归档级；档线未达
  （Obj 0.3444 <0.42；DINO 0.661369 ≥0.65）。交付臂=off 臂 `runs_p17/p0/off_arm_repaired`；真实域 v11 沿用。
- 关键负结果：补全线（completion_harmful）；SAM 掩码质心误差匹配/错配子集皆 ~1 m（感知/掩码底噪，非分配单独问题）；
  交付链修 39 对象护栏拒（Obj −3、DINO −0.0023）；跨视图深度一致性 2/9 场景不可行（layout03/08）。
- Phase 19 双建议（新预注册）：continue（净增 ≥+7 且 ≥1 采纳）未触发；intermediate（+3..+6）未触发；
  **archive 已触发**（全部回退）→ 建议以 Phase 18 终态归档封存；若再攻须换感知/掩码底座或对象级重作者。
- 必须继承：/mnt/E、右手系、author GimpelZhang、凭证严禁、仪器零切换、GT-free 运行期、清洁六查、
  臂构建无 symlink 守卫、看门狗协议（`docs/phase1/watchdog.md`）。
