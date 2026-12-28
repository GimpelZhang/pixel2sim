# Phase 19 → Phase 20 交接

- 阶段：Phase 19（分支 `phase19`，自 `main@7c7fc8b` 拉出；已 `--no-ff` 合并入 `main`
  merge commit **`6b5d10f`**（2026-12-28）；计划 v2 sha256 `b7fc7c36…`）；
  收官 2026-12-28。
- 终审结论：P15–P19 **17 机制全拒**（P15 3 + P16 4 + P17 4 + P18 4 + P19 2）；
  `final_gate` F1/F2/F3=false 如实、F4=true、archive_checklist 34/34；D1 最终
  854 passed/30 skipped/0 failed ×2 compare ok；归因合成文档
  `~/robot/pixel2sim_gap_attribution_synthesis.md` 已更新至 P19 终章。
- 运行根：`/mnt/E/pixel2sim/runs_p19/{p0,p1,p2,p3,p4,p5}`；回归
  `/mnt/E/pixel2sim/regression_p19/{baseline,final}`。
- 结果：F1/F2 机制未达 + 已实现未采纳（护栏回退），F3 条件未触发如实记，F4 归档级；
  档线未达（Obj 0.3444 <0.42；DINO 0.661369 ≥0.65）。交付臂=off 臂
  `runs_p17/p0/off_arm_repaired`；真实域 v11 沿用。
- 关键负结果：
  1. P1 提示再生+重分割：三门/召回门全败（P90 渗漏 0.4309 反超、一致性 0.6498、召回退步
     9/37）；护栏 4 项拒（Obj −13、OCD +47.5）；仅 38.7% 视图为新分割、87/91 混用、
     42/91 size-shift；direction sanity 0.341 预警；
  2. P2 证据自适应链（off=base）：误判率 fp 0.49/fn 0.60 双向失败；护栏 3 项拒
     （Obj −9、OCD +14.9）；trust_clean 子集亦 −0.333 Obj；
  3. 头条闭环：**链是噪声补偿器**——GT 掩码下 clean_chain N_dest=14，base SAM 掩码下
     简单盒直通失败；掩码层双失效（部分生效 + 渗漏自洽不可见）；
  4. 像素清洗扩基线封存为探针（至多 +5）；cross_view_majority 有害。
- Phase 20 双建议（新预注册）：continue（净增 ≥+7 且 ≥1 采纳）未触发；intermediate
  未触发；**archive 触发**（全部回退，净增 0）→ 建议以 Phase 19 终态归档封存；若再攻须
  换感知实例分割模型底座或对象级重作者范式（全新立项，预注册上界 ≥0.42 且实测锚）。
- 必须继承：/mnt/E、右手系、author GimpelZhang、凭证严禁、仪器零切换、GT-free 运行期、
  清洁六查、臂构建无 symlink 守卫、看门狗协议（`docs/phase1/watchdog.md`）、
  `docs/phase19/{protocol,specs,bridge_table}.md` + `p0_freeze.json` 的 A1–A6 amendments。
