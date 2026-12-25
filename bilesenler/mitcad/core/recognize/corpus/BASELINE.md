<!-- SPDX-License-Identifier: MIT -->
# Corpus grades: the baseline (2026-12-25, commit 7b7ad093, before the split into modules)

Made by `run_corpus.py --edit --jobs 2` on 4 cores with the 105 cases of `make_corpus.py`.
The same table as JSON for `--compare`: `/home/user/corpus_runs/baseline/grades.json`.

105 cases: 51 A, 44 B, 4 C, 6 F; 3350 s of conversion, 2008 s wall clock with 2 jobs; timeout 300.0 s.

Columns: bodies of the truth; P / M / X = bodies parametric / with plain leftovers (mixed) / stayed as imported; diff = worst volume difference the converter measured; feat, par = features in the report and user parameters in the design; loose = plain leftover solids; undim = sketches with free degrees of freedom; truth = counts (N) and diameters (D) of the truth found among the parameters and features; vol = the kernel's volume of the imported body against the truth's (the integration error the converter's own checks work with); edit = count parameters that took N+1 with a rebuild and a changed volume, of those tried.

| case | class | bodies | P | M | X | diff | feat | par | loose | undim | notes | truth | vol | edit | s | grade | why |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---:|:-:|---|
| effusion_compound_staggered | A | 1 | 0 | 0 | 0 |  | 0 | 0 | 0 | 0 | 0 |  |  |  | 300.1 | F | timeout after 300.0 s |
| effusion_staggered | A | 1 | 0 | 0 | 0 |  | 0 | 0 | 0 | 0 | 0 |  |  |  | 300.1 | F | timeout after 300.0 s |
| holes_compound_30_45 | A | 1 | 0 | 1 | 0 | 5.6e-09 | 1 | 7 | 72 | 0 | 0 | N 1/1, D 1/1 | 1e-12 | 1/1 | 68.0 | B | 72 plain leftover solids |
| holes_conical_wall | A | 1 | 1 | 0 | 0 | 2.6e-08 | 1 | 12 | 0 | 0 | 0 | N 1/1, D 1/1 | 9e-12 | 1/1 | 4.6 | A |  |
| holes_counterbored | A | 1 | 1 | 0 | 0 | 1.9e-05 | 1 | 10 | 0 | 0 | 0 | N 1/1, D 0/2 | 9e-14 | 1/1 | 5.9 | A |  |
| holes_countersunk | A | 1 | 1 | 0 | 0 | 2.1e-05 | 1 | 10 | 0 | 0 | 0 | N 1/1, D 0/2 | 1e-13 | 1/1 | 7.8 | A |  |
| holes_d_shaped | A | 1 | 0 | 1 | 0 | 3.7e-09 | 1 | 8 | 8 | 0 | 0 | N 1/1, D 0/1 | 2e-13 | 1/1 | 11.0 | B | 8 plain leftover solids |
| holes_elliptical | A | 1 | 0 | 1 | 0 | 1.1e-11 | 0 | 3 | 12 | 0 | 1 | N 0/1 | 4e-09 | no _N | 22.2 | B | 12 plain leftover solids |
| holes_inclined_20 | A | 1 | 0 | 1 | 0 | 2.6e-09 | 1 | 7 | 30 | 0 | 0 | N 1/1, D 1/1 | 8e-14 | 1/1 | 41.4 | B | 30 plain leftover solids |
| holes_inclined_30 | A | 1 | 0 | 1 | 0 | 3.3e-09 | 1 | 7 | 36 | 0 | 0 | N 1/1, D 1/1 | 9e-14 | 1/1 | 59.9 | B | 36 plain leftover solids |
| holes_plunged | A | 1 | 1 | 0 | 0 | 7.1e-10 | 2 | 13 | 0 | 0 | 0 | N 1/1, D 1/1 | 7e-14 | 2/2 | 5.5 | A |  |
| holes_radial_row | A | 1 | 1 | 0 | 0 | 1.1e-11 | 1 | 7 | 0 | 0 | 0 | N 1/1, D 1/1 | 1e-13 | 1/1 | 3.3 | A |  |
| holes_radial_row_axis_skew | A | 1 | 1 | 0 | 0 | 3.9e-12 | 1 | 8 | 0 | 0 | 0 | N 1/1, D 1/1 | 1e-13 | 1/1 | 7.2 | A |  |
| holes_radial_row_axis_z | A | 1 | 1 | 0 | 0 | 6.8e-12 | 1 | 7 | 0 | 0 | 0 | N 1/1, D 1/1 | 1e-13 | 1/1 | 4.5 | A |  |
| holes_two_rows_same_station | A | 1 | 1 | 0 | 0 | 4.1e-12 | 2 | 11 | 0 | 0 | 0 | N 2/2, D 2/2 | 7e-14 | 2/2 | 7.4 | A |  |
| holes_unequal_spacing | A | 1 | 1 | 0 | 0 | 1.6e-11 | 1 | 13 | 0 | 0 | 0 | D 1/1 | 4e-14 | 1/1 | 3.2 | A |  |
| slot_single_large | A | 1 | 0 | 1 | 0 | 4.7e-12 | 0 | 3 | 1 | 0 | 0 | N 0/1 | 2e-14 | no _N | 6.6 | B | 1 plain leftover solids |
| slots_racetrack_axial | A | 1 | 0 | 1 | 0 | 2.2e-12 | 0 | 3 | 12 | 0 | 0 | N 0/1 | 3e-13 | no _N | 64.7 | B | 12 plain leftover solids |
| slots_racetrack_circumferential | A | 1 | 0 | 1 | 0 | 1.1e-10 | 2 | 13 | 10 | 0 | 0 | N 1/1 | 3e-15 | 2/2 | 34.9 | B | 10 plain leftover solids |
| slots_rect_rounded | A | 1 | 0 | 1 | 0 | 2.2e-14 | 1 | 10 | 40 | 0 | 1 | N 1/1 | 1e-13 | 1/1 | 67.5 | B | 40 plain leftover solids |
| cooling_skirt_castellated | B | 1 | 1 | 0 | 0 | 4.9e-14 | 1 | 15 | 0 | 0 | 0 | N 1/1 | 5e-14 | 1/1 | 2.0 | A |  |
| louvre_splash_ring | B | 1 | 1 | 0 | 0 | 1.4e-16 | 1 | 12 | 0 | 0 | 0 | N 1/1, D 1/1 | 3e-15 | 1/1 | 1.2 | A |  |
| stacked_ring_liner | B | 1 | 1 | 0 | 0 | 6.6e-15 | 2 | 21 | 0 | 0 | 0 | N 1/3, D 1/1 | 7e-15 | 2/2 | 2.0 | A |  |
| deflector_pin_fins | C | 1 | 0 | 1 | 0 | 1.2e-08 | 18 | 80 | 1 | 1 | 0 | N 0/2, D 3/3 | 6e-14 | no _N | 9.2 | B | 1 plain leftover solids; 1 sketches not fully dimensioned |
| dome_canted | C | 1 | 0 | 1 | 0 | 2.3e-09 | 1 | 8 | 8 | 0 | 0 | N 1/1, D 1/2 | 2e-13 | 1/1 | 3.4 | B | 8 plain leftover solids |
| dome_cooling_pattern_of_patterns | C | 1 | 1 | 0 | 0 | 0.0e+00 | 7 | 39 | 0 | 0 | 0 | N 1/2, D 2/2 | 2e-16 | 3/3 | 2.4 | A |  |
| dome_swirler_seats | C | 1 | 0 | 1 | 0 | 2.1e-16 | 2 | 13 | 8 | 0 | 0 | N 1/1, D 2/2 | 2e-15 | 2/2 | 2.8 | B | 8 plain leftover solids |
| dome_torus_fillet | C | 1 | 1 | 0 | 0 | 1.9e-13 | 0 | 13 | 0 | 0 | 0 |  | 2e-13 | no _N | 3.0 | A |  |
| heat_shield_deflectors | C | 8 | 0 | 8 | 0 | 2.1e-09 | 2 | 17 | 1 | 1 | 1 | N 1/1, D 1/2 | 8e-14 | no _N | 4.4 | B | 1 plain leftover solids; 1 sketches not fully dimensioned |
| ferrule_anti_rotation_tabs | D | 1 | 1 | 0 | 0 | 5.9e-14 | 1 | 14 | 0 | 0 | 0 | N 1/1 | 7e-14 | 1/1 | 0.4 | A |  |
| swirler_aerofoil_vanes_extruded | D | 1 | 1 | 0 | 0 | 4.9e-06 | 1 | 20 | 0 | 1 | 0 | N 1/1 | 2e-02 | 1/1 | 8.3 | B | 1 sketches not fully dimensioned |
| swirler_aerofoil_vanes_twisted | D | 1 | 0 | 1 | 0 | 6.5e-10 | 0 | 5 | 10 | 0 | 1 | N 0/1 | 2e-11 | no _N | 244.3 | B | 10 plain leftover solids |
| swirler_axial_flat_vanes | D | 1 | 1 | 0 | 0 | 7.7e-12 | 1 | 15 | 0 | 0 | 0 | N 1/1 | 3e-10 | 1/1 | 2.2 | A |  |
| swirler_axial_helical_vanes | D | 1 | 0 | 1 | 0 | 1.2e-11 | 0 | 5 | 10 | 0 | 0 | N 0/1 | 2e-13 | no _N | 8.0 | B | 10 plain leftover solids |
| swirler_double_radial_counter | D | 1 | 1 | 0 | 0 | 1.9e-09 | 2 | 26 | 0 | 0 | 0 | N 2/2 | 2e-12 | 2/2 | 1.9 | A |  |
| swirler_radial_curved_vanes | D | 1 | 1 | 0 | 0 | 5.0e-13 | 1 | 17 | 0 | 0 | 0 | N 1/1 | 5e-13 | 1/1 | 2.1 | A |  |
| swirler_radial_flat_vanes | D | 1 | 1 | 0 | 0 | 1.5e-09 | 1 | 14 | 0 | 0 | 0 | N 1/1 | 8e-14 | 1/1 | 1.2 | A |  |
| swirler_radial_flat_vanes_axis_z | D | 1 | 1 | 0 | 0 | 1.5e-09 | 1 | 15 | 0 | 0 | 0 | N 1/1 | 1e-13 | 1/1 | 1.2 | A |  |
| swirler_tangential_ports | D | 1 | 1 | 0 | 0 | 1.3e-11 | 1 | 8 | 0 | 0 | 0 | N 1/1, D 1/1 | 2e-14 | 1/1 | 1.7 | A |  |
| swirler_venturi_flare | D | 1 | 1 | 0 | 0 | 1.5e-09 | 1 | 21 | 0 | 0 | 0 | N 1/1 | 1e-12 | 1/1 | 1.1 | A |  |
| boss_borescope_hex_pad | E | 1 | 1 | 0 | 0 | 2.1e-14 | 2 | 20 | 0 | 0 | 0 | D 1/1 | 5e-13 | no _N | 1.7 | A |  |
| boss_borescope_square_pad | E | 1 | 1 | 0 | 0 | 1.9e-14 | 2 | 16 | 0 | 0 | 0 | D 1/1 | 3e-13 | no _N | 2.1 | A |  |
| boss_igniter_liner | E | 1 | 0 | 1 | 0 | 1.5e-09 | 2 | 11 | 1 | 0 | 1 | N 1/1, D 1/2 | 3e-10 | no _N | 8.5 | B | 1 plain leftover solids |
| boss_inclined | E | 1 | 0 | 1 | 0 | 8.5e-07 | 1 | 7 | 2 | 0 | 0 | D 2/2 | 3e-13 | no _N | 20.2 | B | 2 plain leftover solids |
| boss_injector_casing | E | 1 | 0 | 1 | 0 | 1.1e-08 | 2 | 13 | 6 | 0 | 1 | N 1/1, D 1/2 | 2e-09 | 2/2 | 98.1 | B | 6 plain leftover solids |
| boss_on_cone | E | 1 | 0 | 0 | 1 |  | 0 | 0 | 0 | 0 | 2 | D 0/2 | 2e-11 | no _N | 21.6 | C | Liner: {"error":"a body does not exist at the timeline marker","error_detail":"body F4.b0 does not exist at the timeline marker"} |
| bracket_l | F | 1 | 0 | 0 | 1 |  | 0 | 0 | 0 | 0 | 0 | N 0/1, D 0/1 | 8e-15 | no _N | 0.5 | C | Bracket: the turned faces enclose nothing |
| dowel_pins_patterned | F | 8 | 8 | 0 | 0 | 5.6e-14 | 0 | 25 | 0 | 0 | 3 | N 0/1, D 1/1 | 6e-14 | no _N | 0.8 | A |  |
| flange_bolt_circle | F | 1 | 1 | 0 | 0 | 1.0e-15 | 1 | 12 | 0 | 0 | 0 | N 1/1, D 1/1 | 2e-15 | 1/1 | 2.2 | A |  |
| flange_scalloped | F | 1 | 1 | 0 | 0 | 8.1e-14 | 2 | 16 | 0 | 0 | 0 | N 1/1, D 1/1 | 7e-14 | 2/2 | 2.7 | A |  |
| flange_spot_faces | F | 1 | 0 | 1 | 0 | 7.1e-15 | 1 | 13 | 12 | 0 | 0 | N 1/1, D 1/2 | 6e-15 | 1/1 | 9.4 | B | 12 plain leftover solids |
| flange_unequal_missing_bolt | F | 1 | 1 | 0 | 0 | 1.3e-15 | 1 | 17 | 0 | 0 | 0 | D 1/1 | 2e-15 | 2/2 | 3.3 | A |  |
| mount_ears_tangential_hole | F | 1 | 0 | 1 | 0 | 1.9e-16 | 1 | 3 | 4 | 0 | 1 | N 1/1, D 0/1 | 2e-13 | no _N | 1.5 | B | 4 plain leftover solids |
| mount_lugs | F | 1 | 1 | 0 | 0 | 5.1e-09 | 1 | 14 | 0 | 1 | 0 | N 1/1, D 1/1 | 6e-13 | 1/1 | 1.5 | B | 1 sketches not fully dimensioned |
| ring_radial_pin_holes | F | 1 | 1 | 0 | 0 | 3.1e-11 | 1 | 8 | 0 | 0 | 0 | N 1/1, D 0/1 | 5e-14 | 1/1 | 1.3 | A |  |
| sheet_clip | F | 1 | 0 | 1 | 0 | 9.8e-16 | 3 | 19 | 2 | 0 | 1 | D 0/1 | 1e-16 | no _N | 3.0 | B | 2 plain leftover solids |
| studs_patterned | F | 7 | 7 | 0 | 0 | 6.5e-16 | 1 | 14 | 0 | 0 | 0 | N 1/1, D 3/3 | 1e-15 | 1/1 | 0.5 | A |  |
| fishmouth_seal_land | G | 2 | 2 | 0 | 0 | 4.6e-15 | 0 | 10 | 0 | 0 | 0 |  | 9e-15 | no _N | 0.3 | A |  |
| groove_face_seal | G | 1 | 1 | 0 | 0 | 9.5e-16 | 1 | 10 | 0 | 0 | 0 | N 1/1, D 1/1 | 3e-16 | 1/1 | 0.9 | A |  |
| groove_oring_outer | G | 1 | 1 | 0 | 0 | 3.6e-16 | 0 | 8 | 0 | 0 | 0 | N 0/1 | 7e-16 | no _N | 0.4 | A |  |
| groove_piston_ring_inner | G | 1 | 1 | 0 | 0 | 8.8e-16 | 0 | 8 | 0 | 0 | 0 | N 0/1 | 2e-15 | no _N | 0.5 | A |  |
| key_slot | G | 1 | 1 | 0 | 0 | 5.2e-16 | 1 | 9 | 0 | 0 | 0 |  | 9e-14 | no _N | 0.4 | A |  |
| labyrinth_teeth | G | 1 | 1 | 0 | 0 | 6.1e-13 | 0 | 24 | 0 | 0 | 0 | N 0/1 | 6e-13 | no _N | 0.4 | A |  |
| rim_castellations | G | 1 | 1 | 0 | 0 | 7.5e-14 | 1 | 10 | 0 | 0 | 0 | N 1/1 | 8e-14 | 1/1 | 0.9 | A |  |
| casing_flanged_bosses | H | 1 | 1 | 0 | 0 | 2.0e-08 | 7 | 38 | 0 | 0 | 0 | N 1/1, D 1/1 | 2e-11 | 2/3 | 13.6 | A |  |
| casing_split_line | H | 2 | 0 | 2 | 0 | 2.7e-12 | 0 | 6 | 2 | 1 | 0 | N 0/1, D 0/1 | 3e-13 | no _N | 0.6 | B | 2 plain leftover solids; 1 sketches not fully dimensioned |
| diffuser_struts_leaned | H | 1 | 0 | 1 | 0 | 4.2e-08 | 0 | 13 | 8 | 0 | 0 | N 0/1 | 3e-02 | no _N | 10.1 | B | 8 plain leftover solids |
| dump_diffuser_cowl | H | 4 | 4 | 0 | 0 | 4.2e-13 | 0 | 40 | 0 | 0 | 0 |  | 4e-13 | no _N | 4.4 | A |  |
| ogv_twisted | H | 1 | 0 | 1 | 0 | 2.2e-09 | 0 | 5 | 20 | 0 | 0 | N 0/1 | 3e-12 | no _N | 138.7 | B | 20 plain leftover solids |
| prediffuser_struts | H | 1 | 0 | 1 | 0 | 5.2e-08 | 0 | 13 | 8 | 0 | 0 | N 0/1 | 4e-02 | no _N | 11.9 | B | 8 plain leftover solids |
| reverse_flow_turning_duct | H | 2 | 2 | 0 | 0 | 6.6e-13 | 0 | 10 | 0 | 2 | 0 |  | 7e-13 | no _N | 5.1 | B | 2 sketches not fully dimensioned |
| chamfer_hole_edges | I | 1 | 1 | 0 | 0 | 2.7e-15 | 1 | 16 | 0 | 0 | 0 | N 1/1, D 1/1 | 0e+00 | 1/1 | 2.8 | A |  |
| chamfer_lug | I | 1 | 0 | 1 | 0 | 1.4e-14 | 1 | 3 | 3 | 0 | 2 | N 1/1, D 1/1 | 7e-13 | no _N | 3.0 | B | 3 plain leftover solids |
| chamfer_radial_hole_edges | I | 1 | 1 | 0 | 0 | 4.8e-05 | 2 | 8 | 0 | 0 | 0 | N 1/1, D 1/1 | 6e-11 | 1/1 | 20.8 | A |  |
| fillet_boss_saddle | I | 1 | 1 | 0 | 0 | 7.0e-07 | 2 | 8 | 0 | 0 | 0 | D 0/1 | 5e-10 | no _N | 0.9 | A |  |
| fillet_full_round_leading_edge | I | 1 | 1 | 0 | 0 | 1.8e-09 | 1 | 14 | 0 | 1 | 0 | N 1/1 | 6e-14 | 1/1 | 6.8 | B | 1 sketches not fully dimensioned |
| fillet_removes_face | I | 1 | 0 | 1 | 0 | 1.9e-14 | 1 | 10 | 6 | 0 | 1 | N 1/1 | 8e-13 | 1/1 | 5.1 | B | 6 plain leftover solids |
| fillet_vane_roots | I | 1 | 0 | 1 | 0 | 5.7e-09 | 2 | 15 | 24 | 0 | 0 | N 1/1 | 2e-07 | 1/1 | 44.4 | B | 24 plain leftover solids |
| fillet_vane_roots_obround | I | 1 | 0 | 1 | 0 | 7.3e-14 | 0 | 6 | 12 | 0 | 2 | N 0/1 | 1e-13 | no _N | 40.2 | B | 12 plain leftover solids |
| fillet_variable_radius | I | 1 | 0 | 0 | 1 |  | 0 | 0 | 0 | 0 | 0 |  | 4e-12 | no _N | 0.2 | C | Bracket: no face is turned about an axis |
| corrugated_wiggle_strip | J | 3 | 0 | 0 | 0 |  | 0 | 0 | 0 | 0 | 0 |  |  |  | 300.1 | F | timeout after 300.0 s |
| gussets_flange | J | 1 | 0 | 1 | 0 | 2.9e-11 | 1 | 12 | 12 | 0 | 0 | N 2/2, D 1/1 | 3e-12 | 1/1 | 16.6 | B | 12 plain leftover solids |
| ribs_axial | J | 1 | 1 | 0 | 0 | 7.0e-14 | 1 | 10 | 0 | 0 | 0 | N 1/1 | 7e-14 | 1/1 | 0.7 | A |  |
| ribs_circumferential | J | 1 | 1 | 0 | 0 | 7.1e-15 | 0 | 12 | 0 | 0 | 0 | N 0/1 | 8e-15 | no _N | 0.3 | A |  |
| sheet_liner_thin | J | 1 | 1 | 0 | 0 | 9.6e-09 | 1 | 13 | 0 | 0 | 0 | N 1/1, D 1/1 | 2e-12 | 1/1 | 3.7 | A |  |
| weld_bead_boss_swept | J | 1 | 0 | 1 | 0 | 1.3e-11 | 2 | 11 | 1 | 0 | 1 | D 1/3 | 1e-11 | no _N | 6.1 | B | 1 plain leftover solids |
| weld_bead_turned | J | 1 | 1 | 0 | 0 | 2.7e-10 | 0 | 9 | 0 | 0 | 0 |  | 4e-14 | no _N | 1.0 | A |  |
| banjo_fitting | K | 2 | 2 | 0 | 0 | 1.1e-10 | 4 | 30 | 0 | 0 | 0 | D 5/5 | 9e-11 | 1/1 | 2.5 | A |  |
| fuel_manifold_pigtails | K | 9 | 1 | 0 | 8 | 5.2e-11 | 1 | 7 | 0 | 0 | 0 | N 1/1, D 1/1 | 7e-13 | 1/1 | 13.1 | C | Pigtail_1: the turned faces enclose nothing |
| injector_body | K | 1 | 1 | 0 | 0 | 3.1e-08 | 4 | 30 | 0 | 0 | 0 | N 0/1, D 4/4 | 3e-11 | 2/2 | 3.3 | A |  |
| bolts_equal_bodies | L | 12 | 12 | 0 | 0 | 2.1e-12 | 7 | 67 | 0 | 0 | 5 | N 0/1, D 1/1 | 2e-12 | 3/3 | 3.3 | A |  |
| bolts_equal_instances | L | 12 | 12 | 0 | 0 | 1.4e-13 | 7 | 66 | 0 | 0 | 5 | N 0/1, D 1/1 | 1e-13 | 3/3 | 2.7 | A |  |
| sector_45_liner_half_holes | L | 1 | 0 | 1 | 0 | 2.1e-09 | 2 | 15 | 1 | 1 | 0 | N 2/2, D 2/2 | 1e-13 | 2/3 | 3.7 | B | 1 plain leftover solids; 1 sketches not fully dimensioned |
| sector_one_swirler | L | 1 | 0 | 1 | 0 | 1.1e-13 | 2 | 25 | 1 | 1 | 0 | N 1/1, D 2/2 | 1e-13 | 0/2 | 7.1 | B | 1 plain leftover solids; 1 sketches not fully dimensioned |
| double_wall_impingement | M | 2 | 0 | 0 | 0 |  | 0 | 0 | 0 | 0 | 0 |  |  |  | 300.1 | F | timeout after 300.0 s |
| holes_fan_shaped | M | 1 | 0 | 1 | 0 | 9.1e-10 | 1 | 9 | 24 | 0 | 0 | N 1/1, D 1/1 | 2e-12 | 1/1 | 30.5 | B | 24 plain leftover solids |
| hula_seal_fingers | M | 1 | 0 | 1 | 0 | 5.9e-08 | 1 | 7 | 36 | 0 | 1 | N 1/1 | 1e-10 | no _N | 28.5 | B | 36 plain leftover solids |
| keyhole_expansion_slits | M | 1 | 0 | 1 | 0 | 1.6e-09 | 0 | 3 | 12 | 0 | 0 | N 0/1, D 0/1 | 3e-09 | no _N | 11.3 | B | 12 plain leftover solids |
| liner_tile_pedestals | M | 1 | 1 | 0 | 0 | 2.8e-12 | 9 | 110 | 0 | 1 | 0 | N 1/2, D 0/2 | 6e-14 | 0/3 | 24.0 | B | 1 sketches not fully dimensioned |
| sheet_swaged_bead | M | 1 | 1 | 0 | 0 | 7.3e-07 | 0 | 23 | 0 | 0 | 0 |  | 6e-15 | no _N | 9.8 | A |  |
| swirler_helical_slots | M | 1 | 0 | 1 | 0 | 1.3e-11 | 0 | 3 | 6 | 0 | 0 | N 0/1 | 3e-08 | no _N | 2.3 | B | 6 plain leftover solids |
| assy_dome_module_sector | Z | 5 | 3 | 2 | 0 | 3.3e-08 | 10 | 104 | 2 | 2 | 1 | N 1/1, D 1/1 | 3e-11 | 1/3 | 16.1 | B | 2 plain leftover solids; 2 sketches not fully dimensioned |
| assy_reverse_flow_full | Z | 21 | 0 | 0 | 0 |  | 0 | 0 | 0 | 0 | 0 |  |  |  | 300.1 | F | timeout after 300.0 s |
| assy_reverse_flow_sector_45 | Z | 7 | 0 | 0 | 0 |  | 0 | 0 | 0 | 0 | 0 |  |  |  | 300.1 | F | timeout after 300.0 s |
| assy_straight_annular_full | Z | 10 | 8 | 2 | 0 | 5.6e-08 | 18 | 179 | 24 | 0 | 0 | N 9/10, D 14/14 | 3e-02 | 2/3 | 143.5 | B | 24 plain leftover solids |

## Per class

| class | cases | A | B | C | F | s |
|---|---:|---:|---:|---:|---:|---:|
| A. liner holes | 20 | 9 | 9 | 0 | 2 | 1026 |
| B. film cooling | 3 | 3 | 0 | 0 | 0 | 5 |
| C. dome | 6 | 2 | 4 | 0 | 0 | 25 |
| D. swirlers | 11 | 8 | 3 | 0 | 0 | 272 |
| E. bosses and fittings | 6 | 2 | 3 | 1 | 0 | 152 |
| F. flanges and mounts | 11 | 6 | 4 | 1 | 0 | 27 |
| G. seals and grooves | 7 | 7 | 0 | 0 | 0 | 4 |
| H. casing and diffuser | 7 | 2 | 5 | 0 | 0 | 184 |
| I. edge treatments | 9 | 3 | 5 | 1 | 0 | 124 |
| J. thin sheet, welds, ribs | 7 | 4 | 2 | 0 | 1 | 329 |
| K. fuel side | 3 | 2 | 0 | 1 | 0 | 19 |
| L. periodic sectors and copies | 4 | 2 | 2 | 0 | 0 | 17 |
| M. further combustor features | 7 | 1 | 5 | 0 | 1 | 407 |
| Z. assemblies | 4 | 0 | 2 | 0 | 2 | 760 |
