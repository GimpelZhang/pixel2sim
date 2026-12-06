# T6 碰撞体对比（10 个参考资产）

用视觉网格重新生成 CoACD 凸包（阈值 0.03、20 个凸包、64 顶点），
与数据集自带的 `collisions/*.obj` 体积对比。比值 = 生成体积 / 数据集体积。

说明：生成体积是各凸包体积之和（不是布尔并集），且数据集碰撞体受 20 凸包/64 顶点预算限制，
因此比值普遍大于 1 属于预期；本表只记录，不设门禁。

| 资产 | Link 数 | 数据集体积 (m³) | 生成体积 (m³) | 比值 |
| :--- | ---: | ---: | ---: | ---: |
| fur_rotating_bookcase-28356ae658--00005 | 10 | 0.0838013 | 0.234077 | 2.7932 |
| oe_telescopic_presentation_pointer-ef858c9287--00001 | 3 | 8.15282e-05 | 0.00011487 | 1.409 |
| kit_drawer_refrigerator-a13836fee6--00001 | 11 | 0.10471 | 0.167081 | 1.5956 |
| fur_expanding_compartment_organizer-da127130fe--00007 | 3 | 0.00393893 | 0.0106274 | 2.698 |
| med_manual_injection_syringe-ba31d38111--00001 | 2 | 1.99068e-05 | 5.49566e-05 | 2.7607 |
| bath_floss_dispenser-1f809f8aab--00006 | 2 | 8.47987e-05 | 0.000129572 | 1.528 |
| ce_tv_set_top_box_rigid_controls-00da53b610--00003 | 4 | 0.00685391 | 0.00945232 | 1.3791 |
| fur_bifold_storage_cabinet-bc38310f49--00002 | 5 | 0.116602 | 0.218594 | 1.8747 |
| safety_compact_security_safe-05e3dffd1c--00001 | 3 | 0.0232453 | 0.0324996 | 1.3981 |
| ce_convertible_laptop-cec49fe665--00006 | 2 | 0.000600264 | 0.00134252 | 2.2365 |
