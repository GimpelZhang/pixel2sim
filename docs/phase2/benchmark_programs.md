# Phase 2 · 基准集与基准程序

最终清单：`/mnt/E/pixel2sim/benchmark_p2/selection.jsonl`（2026-12-07，替换后 30 个唯一资产）。

## 选择结果

- 30 个唯一资产；领域 14 个；
- prismatic 物体 12 个、revolute 物体 27 个、无关节 1 个；
- axis=observed 的资产 11 个。

## 注意事项：物体级「未解决」清单

80 个资产的 per-joint mechanism 条目 2896 条全部为 `prior`，没有关节级 unresolved；87 条 `unresolved` 是物体级 checklist，不指向具体关节。按字面含义不排除资产；`p2s_design` 于 2026-12-07 确认并改写计划 P3 第 1 步。

## P4 初始 IoU 与替换

`tools/phase2_initial_iou_numpy.py` 在 256² 下测量草稿对 P3 真值的初始平均 IoU。替换前 27/30 ≥ 0.50；三个低于门槛的资产按 P4 第 4 步替换（同域/同关节类型优先，取替换池中最高 IoU）：

| 被替换 | 原 IoU | 替换为 | 新 IoU |
| :--- | ---: | :--- | ---: |
| `spr_fixed_length_deploying_trekking_pole-ce955dd8f6--00001` | 0.472 | `fur_expanding_compartment_organizer-da127130fe--00007` | 0.967 |
| `wear_hinged_hoop_earring-4e95b89eac--00013` | 0.492 | `ce_tv_set_top_box_rigid_controls-00da53b610--00003` | 0.965 |
| `spr_lat_pulldown_machine-2d04999290--00009` | 0.463 | `aud_stationary_powered_speaker_rigid_controls-5127652201--00004` | 0.901 |

替换后：**30/30 初始 IoU ≥ 0.50**；选择条件：30 个、14 域、12 prismatic、27 revolute、1 无关节。

## 入选资产

| # | object_id | category | domain | links | joints | axis | initial IoU | 理由 |
| ---: | :--- | :--- | :--- | ---: | :--- | :--- | ---: | :--- |
| 1 | `hh_folding_laundry_hamper-ed38261b22--00005` | Folding-frame laundry hamper | Household cleaning, laundry and waste handling | 1 | none | design_prior | 0.641 | no_joint |
| 2 | `opt_articulated_stand_magnifier-f4a66aac87--00002` | Articulated stand magnifier | Optics, photography and imaging | 3 | prismatic, revolute | observed | 0.613 | prismatic |
| 3 | `ind_adjustable_wrench-223d2c9d47--00001` | Adjustable wrench | Industrial tools and manufacturing equipment | 3 | prismatic, revolute | design_prior | 0.707 | prismatic |
| 4 | `lighting_articulated_portable_lantern-771667c390--00001` | Articulated portable lantern | Lighting, stage and exhibition equipment | 3 | prismatic, revolute | design_prior | 0.803 | prismatic |
| 5 | `fur_folding_table-0366e4df06--00007` | Folding-frame table | Furniture and general storage | 4 | prismatic, revolute | design_prior | 0.869 | prismatic |
| 6 | `bath_heated_eyelash_comb-51d03edfca--00003` | Heated eyelash comb with rigid mechanisms | Bathroom, hygiene and personal care | 3 | prismatic, revolute | design_prior | 0.567 | prismatic |
| 7 | `aud_home_audiovisual_receiver-9cbc5d49ae--00001` | Home audiovisual receiver | Audio and musical equipment | 4 | prismatic, revolute | design_prior | 0.835 | prismatic |
| 8 | `ce_indoor_intercom_station-39fbef6daf--00004` | Indoor intercom station | Computing, communications and general electronics | 4 | prismatic, revolute | design_prior | 0.637 | prismatic |
| 9 | `kit_baby_bottle_warmer-bb1dc30c54--00002` | Baby bottle warmer | Kitchen, food-processing and catering equipment | 3 | revolute | observed | 0.827 | revolute |
| 10 | `oe_adhesive_transfer_applicator-34161dfae0--00001` | Document adhesive-transfer applicator | Office, education and document equipment | 2 | revolute | observed | 0.561 | revolute |
| 11 | `tpm_packing_tape_gun-530de30d9e--00004` | Packing tape gun | Transport packaging and material handling | 4 | revolute | observed | 0.812 | fill_alphabetical |
| 12 | `safety_compact_security_safe-05e3dffd1c--00001` | Compact security safe | Safety, security and emergency equipment | 3 | revolute | design_prior | 0.980 | fill_alphabetical |
| 13 | `garden_folding_pruning_saw-03ab72620e--00006` | Folding pruning saw | Garden, grounds and outdoor living equipment | 3 | revolute | design_prior | 0.753 | fill_alphabetical |
| 14 | `med_manual_injection_syringe-ba31d38111--00001` | Manual injection syringe | Medical, dental and assistive equipment | 2 | prismatic | design_prior | 0.852 | fill_alphabetical |
| 15 | `opt_adjustable_continuous_photo_light-7f6236830e--00001` | Adjustable continuous imaging light | Optics, photography and imaging | 4 | revolute | observed | 0.943 | fill_alphabetical |
| 16 | `bath_adjustable_grooming_mirror-4fa48b8a51--00004` | Adjustable grooming mirror | Bathroom, hygiene and personal care | 4 | revolute | observed | 0.973 | fill_alphabetical |
| 17 | `bath_floss_dispenser-1f809f8aab--00006` | Dental floss strand dispenser | Bathroom, hygiene and personal care | 2 | revolute | observed | 0.888 | fill_alphabetical |
| 18 | `aud_adjustable_loudspeaker-ddf8e3b3c2--00005` | Mechanically adjustable loudspeaker | Audio and musical equipment | 2 | revolute | observed | 0.838 | fill_alphabetical |
| 19 | `aud_adjustable_loudspeaker-ddf8e3b3c2--00001` | Mechanically adjustable loudspeaker | Audio and musical equipment | 4 | revolute | observed | 0.918 | fill_alphabetical |
| 20 | `fur_pivot_mounted_sand_art-8aaa2272cb--00003` | Pivot-mounted moving-sand picture | Furniture and general storage | 2 | revolute | observed | 0.830 | fill_alphabetical |
| 21 | `hh_drying_support_clip-862d90469e--00001` | Spring clothespin | Household cleaning, laundry and waste handling | 2 | revolute | observed | 0.541 | fill_alphabetical |
| 22 | `fur_pedestal_stool-33352e7f20--00005` | Adjustable pedestal stool | Furniture and general storage | 2 | revolute | design_prior | 0.538 | fill_alphabetical |
| 23 | `bath_articulated_back_scrubber-569842aeea--00005` | Articulated manual body scrubber | Bathroom, hygiene and personal care | 2 | revolute | design_prior | 0.615 | fill_alphabetical |
| 24 | `hh_ceiling_fan-3182f38ad0--00003` | Ceiling fan | Household cleaning, laundry and waste handling | 2 | revolute | design_prior | 0.622 | fill_alphabetical |
| 25 | `ce_convertible_laptop-cec49fe665--00006` | Convertible laptop computer | Computing, communications and general electronics | 2 | revolute | design_prior | 0.984 | fill_alphabetical |
| 26 | `hh_room_humidifier-e3830e45d6--00003` | Household humidifier | Household cleaning, laundry and waste handling | 3 | prismatic, revolute | design_prior | 0.688 | fill_alphabetical |
| 27 | `ce_indoor_intercom_station-39fbef6daf--00014` | Indoor intercom station | Computing, communications and general electronics | 4 | prismatic, revolute | design_prior | 0.832 | fill_alphabetical |
| 28 | `fur_expanding_compartment_organizer-da127130fe--00007` | Sliding expandable compartment organizer | Furniture and general storage | 3 | prismatic | design_prior | 0.967 | replacement_for:spr_fixed_length_deploying_trekking_pole-ce955dd8f6--00001 |
| 29 | `ce_tv_set_top_box_rigid_controls-00da53b610--00003` | TV set-top box with rigid controls | Computing, communications and general electronics | 4 | prismatic, revolute | design_prior | 0.965 | replacement_for:wear_hinged_hoop_earring-4e95b89eac--00013 |
| 30 | `aud_stationary_powered_speaker_rigid_controls-5127652201--00004` | Stationary powered speaker with rigid controls | Audio and musical equipment | 2 | revolute | design_prior | 0.901 | replacement_for:spr_lat_pulldown_machine-2d04999290--00009 |

## 程序结构

`tools/phase2_draft_benchmark_programs.py` 从 Phase 1 的 `runs/phase1_reference/<id>/spec.json` 生成：每个 Link 最多拆成 3 个连通分量，按包围盒形状选 `box`/`cylinder`，参数总数 4–20，关节原样复制。当前 30 个程序共 129 box + 98 cylinder。

## P8 结构改进状态（2026-12-08）

- 自动草稿的初始平均 IoU（256²，CPU）：12/30 <0.80，最低 0.538（pedestal_stool）。
- p2s_design 按渲染图与真值部件掩码人工改进了 22 个结构最差的程序，交付为各物体目录下的
  `program_refined.py`（暂未替换 `program.py`）。改进后初始平均 IoU：
  **21/22 ≥0.80，19/22 ≥0.90**（0.736–0.978）。
- 替换流程：确认清单后把 `program_refined.py` 覆盖为 `program.py`，重跑
  `tools/phase2_verify_benchmark.py`（构建/导出/一致性/初始 IoU），再运行 P8 标定
  （`tools/phase2_calibrate.sh`，300 s 上限，Framed ≥0.80 才写 theta_star.json）。
- 冻结配置 `configs/optimizer.frozen.yaml`（sha256 5e4a5e19…）在 P8 标定期间不再修改。
