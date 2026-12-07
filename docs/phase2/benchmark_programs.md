# Phase 2 · 基准集与基准程序

选择命令：`p2s benchmark select --n 30 --seed 0`（2026-12-07，清单 `/mnt/E/pixel2sim/benchmark_p2/selection.jsonl`）。

## 选择结果

- 候选：Link 数 ≤ 4 且无关节级 unresolved 标记的 45 个资产。
- 入选：30 个（无重复）；领域 16 个；prismatic 物体 11 个、revolute 物体 28 个、无关节 1 个。
- axis 证据为 `observed` 的资产 13 个（排序优先，p2s_design 2026-12-07 建议）。

## 注意事项：物体级「未解决」清单

数据集 80 个资产的 per-joint mechanism 条目共 2896 条，全部 `status=prior`，没有关节级 unresolved；87 条 `unresolved` 是物体级 `mechanisms_and_unknowns` 清单条目，分布在 78 个资产上，不指向具体关节。按计划措辞的字面含义（“没有未解决机构的关节”），本筛选不排除资产；这 87 条物体级清单作为已知注意事项记录于此。`p2s_design` 于 2026-12-07 确认该解释，并已改写计划 P3 第 1 步。

## 入选资产

| # | object_id | category | domain | links | joints | axis | 选择理由 |
| ---: | :--- | :--- | :--- | ---: | :--- | :--- | :--- |
| 1 | `hh_folding_laundry_hamper-ed38261b22--00005` | Folding-frame laundry hamper | Household cleaning, laundry and waste handling | 1 | none | design_prior | no_joint |
| 2 | `opt_articulated_stand_magnifier-f4a66aac87--00002` | Articulated stand magnifier | Optics, photography and imaging | 3 | prismatic, revolute | observed | prismatic |
| 3 | `ind_adjustable_wrench-223d2c9d47--00001` | Adjustable wrench | Industrial tools and manufacturing equipment | 3 | prismatic, revolute | design_prior | prismatic |
| 4 | `lighting_articulated_portable_lantern-771667c390--00001` | Articulated portable lantern | Lighting, stage and exhibition equipment | 3 | prismatic, revolute | design_prior | prismatic |
| 5 | `spr_fixed_length_deploying_trekking_pole-ce955dd8f6--00001` | Fixed-length trekking pole with retained deployment mechanism | Sports, exercise and recreation | 3 | prismatic, revolute | design_prior | prismatic |
| 6 | `fur_folding_table-0366e4df06--00007` | Folding-frame table | Furniture and general storage | 4 | prismatic, revolute | design_prior | prismatic |
| 7 | `bath_heated_eyelash_comb-51d03edfca--00003` | Heated eyelash comb with rigid mechanisms | Bathroom, hygiene and personal care | 3 | prismatic, revolute | design_prior | prismatic |
| 8 | `aud_home_audiovisual_receiver-9cbc5d49ae--00001` | Home audiovisual receiver | Audio and musical equipment | 4 | prismatic, revolute | design_prior | prismatic |
| 9 | `ce_indoor_intercom_station-39fbef6daf--00004` | Indoor intercom station | Computing, communications and general electronics | 4 | prismatic, revolute | design_prior | prismatic |
| 10 | `kit_baby_bottle_warmer-bb1dc30c54--00002` | Baby bottle warmer | Kitchen, food-processing and catering equipment | 3 | revolute | observed | revolute |
| 11 | `oe_adhesive_transfer_applicator-34161dfae0--00001` | Document adhesive-transfer applicator | Office, education and document equipment | 2 | revolute | observed | revolute |
| 12 | `wear_hinged_hoop_earring-4e95b89eac--00013` | Hinged hoop earring | Wearable accessories and personal carrying equipment | 2 | revolute | observed | domain_coverage |
| 13 | `tpm_packing_tape_gun-530de30d9e--00004` | Packing tape gun | Transport packaging and material handling | 4 | revolute | observed | fill_alphabetical |
| 14 | `safety_compact_security_safe-05e3dffd1c--00001` | Compact security safe | Safety, security and emergency equipment | 3 | revolute | design_prior | fill_alphabetical |
| 15 | `garden_folding_pruning_saw-03ab72620e--00006` | Folding pruning saw | Garden, grounds and outdoor living equipment | 3 | revolute | design_prior | fill_alphabetical |
| 16 | `med_manual_injection_syringe-ba31d38111--00001` | Manual injection syringe | Medical, dental and assistive equipment | 2 | prismatic | design_prior | fill_alphabetical |
| 17 | `opt_adjustable_continuous_photo_light-7f6236830e--00001` | Adjustable continuous imaging light | Optics, photography and imaging | 4 | revolute | observed | fill_alphabetical |
| 18 | `bath_adjustable_grooming_mirror-4fa48b8a51--00004` | Adjustable grooming mirror | Bathroom, hygiene and personal care | 4 | revolute | observed | fill_alphabetical |
| 19 | `bath_floss_dispenser-1f809f8aab--00006` | Dental floss strand dispenser | Bathroom, hygiene and personal care | 2 | revolute | observed | fill_alphabetical |
| 20 | `spr_lat_pulldown_machine-2d04999290--00009` | Lat pulldown machine | Sports, exercise and recreation | 4 | revolute | observed | fill_alphabetical |
| 21 | `aud_adjustable_loudspeaker-ddf8e3b3c2--00005` | Mechanically adjustable loudspeaker | Audio and musical equipment | 2 | revolute | observed | fill_alphabetical |
| 22 | `aud_adjustable_loudspeaker-ddf8e3b3c2--00001` | Mechanically adjustable loudspeaker | Audio and musical equipment | 4 | revolute | observed | fill_alphabetical |
| 23 | `fur_pivot_mounted_sand_art-8aaa2272cb--00003` | Pivot-mounted moving-sand picture | Furniture and general storage | 2 | revolute | observed | fill_alphabetical |
| 24 | `hh_drying_support_clip-862d90469e--00001` | Spring clothespin | Household cleaning, laundry and waste handling | 2 | revolute | observed | fill_alphabetical |
| 25 | `fur_pedestal_stool-33352e7f20--00005` | Adjustable pedestal stool | Furniture and general storage | 2 | revolute | design_prior | fill_alphabetical |
| 26 | `bath_articulated_back_scrubber-569842aeea--00005` | Articulated manual body scrubber | Bathroom, hygiene and personal care | 2 | revolute | design_prior | fill_alphabetical |
| 27 | `hh_ceiling_fan-3182f38ad0--00003` | Ceiling fan | Household cleaning, laundry and waste handling | 2 | revolute | design_prior | fill_alphabetical |
| 28 | `ce_convertible_laptop-cec49fe665--00006` | Convertible laptop computer | Computing, communications and general electronics | 2 | revolute | design_prior | fill_alphabetical |
| 29 | `hh_room_humidifier-e3830e45d6--00003` | Household humidifier | Household cleaning, laundry and waste handling | 3 | prismatic, revolute | design_prior | fill_alphabetical |
| 30 | `ce_indoor_intercom_station-39fbef6daf--00014` | Indoor intercom station | Computing, communications and general electronics | 4 | prismatic, revolute | design_prior | fill_alphabetical |

## P4 程序草稿

`tools/phase2_draft_benchmark_programs.py` 从 Phase 1 的 `runs/phase1_reference/<id>/spec.json`（Link 局部 +Z 朝上的视觉网格、关节帧）生成初稿：每个 Link 一个 `box`，参数为 1–3 个尺寸（总数控制在 4–20），关节原样复制。30 个草稿均可在宿主环境执行。

每个草稿仍需在容器中执行 `p2s build` / `p2s export` / `p2s parity`，并用真值掩码测初始平均 IoU；低于 0.50 的按 P4 第 4 步修改结构。

## 草稿的已知结构化简

初稿直接复用 Phase 1 导入器的 `spec.json`：Link 名与关节名沿用数据集，但导入器会把 screw 关节拆成「旋转 + 平移」两个 Link（例如 `*_turn__screw_rotation`）。因此部分草稿的 Link 数多于 articulation.json 的计数（选择时按 articulation 计数）。P4 第 4 步会按渲染图与初始 IoU 复核，必要时合并回 articulation 的 Link 划分。

## P4 初始 IoU（2026-12-07）

使用 `tools/phase2_initial_iou_numpy.py` 在 256² 下对草稿与 P3 真值掩码测量：**27/30 ≥ 0.50**。低于门槛的 3 个：

| object | initial IoU | 处理 |
| :--- | ---: | :--- |
| `spr_fixed_length_deploying_trekking_pole-ce955dd8f6--00001` | 0.472 | 替换或改 tube |
| `wear_hinged_hoop_earring-4e95b89eac--00013` | 0.492 | 替换或改 tube |
| `spr_lat_pulldown_machine-2d04999290--00009` | 0.463 | 替换 |

替换池：`unused.jsonl`（15 个候选），其 P3 渲染与初始 IoU 正在生成；替换后重新验证 30/30 与选择条件。
