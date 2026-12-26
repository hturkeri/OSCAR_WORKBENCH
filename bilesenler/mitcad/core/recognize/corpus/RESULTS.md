<!-- SPDX-License-Identifier: MIT -->
# Corpus results after the second round

The 114 cases of the corpus (`README.md`), converted by `mitcad-recognize` built from the merge of
`recog-r1` … `recog-r4` (round 2) on the merge of `recog-p1` … `recog-p5` (round 1), graded by
`run_corpus.py --jobs 2 --edit` with the default timeout of 300 s and no time budget, on 4 cores with
nothing else running. The baseline is `BASELINE.md` (the code before the split into modules, same
machine, same harness options). Round 2 added 9 cases (rows on a pushed base, flow volumes,
drillings that meet); the baseline and round 1 have the 105 before them.

| | cases | A | B | C | F | seconds of conversion |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 105 | 51 | 44 | 4 | 6 | 3350 |
| round 1 | 105 | 95 | 10 | 0 | 0 | 986 |
| now, the 105 of round 1 | 105 | 100 | 5 | 0 | 0 | 589 |
| now, all | 114 | 109 | 5 | 0 | 0 | 630 |

Wall clock with 2 jobs: 2008 s at the baseline, 716 s in round 1, 480 s now (114 cases). No case is graded lower than at the baseline or in round 1.

Grades as in `README.md`: an A needs every feature of tier `exact` or `section` (column tier: the
worst of the case).

## Per class

| class | cases (round 1) | baseline A / B / C / F | round 1 A / B / C / F | now A / B / C / F | baseline s | round 1 s | now s |
|---|---:|---|---|---|---:|---:|---:|
| A. liner holes | 20 (20) | 9 / 9 / 0 / 2 | 20 / 0 / 0 / 0 | 20 / 0 / 0 / 0 | 1026 | 220 | 112 |
| B. film cooling | 3 (3) | 3 / 0 / 0 / 0 | 3 / 0 / 0 / 0 | 3 / 0 / 0 / 0 | 5 | 4 | 3 |
| C. dome | 6 (6) | 2 / 4 / 0 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 25 | 12 | 10 |
| D. swirlers | 11 (11) | 8 / 3 / 0 / 0 | 9 / 2 / 0 / 0 | 9 / 2 / 0 / 0 | 272 | 37 | 30 |
| E. bosses and fittings | 6 (6) | 2 / 3 / 1 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 152 | 23 | 14 |
| F. flanges and mounts | 13 (11) | 6 / 4 / 1 / 0 | 11 / 0 / 0 / 0 | 13 / 0 / 0 / 0 | 27 | 14 | 13 |
| G. seals and grooves | 7 (7) | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 4 | 3 | 2 |
| H. casing and diffuser | 7 (7) | 2 / 5 / 0 / 0 | 5 / 2 / 0 / 0 | 6 / 1 / 0 / 0 | 184 | 108 | 58 |
| I. edge treatments | 9 (9) | 3 / 5 / 1 / 0 | 7 / 2 / 0 / 0 | 9 / 0 / 0 / 0 | 124 | 52 | 39 |
| J. thin sheet, welds, ribs | 7 (7) | 4 / 2 / 0 / 1 | 6 / 1 / 0 / 0 | 7 / 0 / 0 / 0 | 329 | 18 | 13 |
| K. fuel side | 6 (3) | 2 / 0 / 1 / 0 | 3 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 19 | 17 | 18 |
| L. periodic sectors and copies | 4 (4) | 2 / 2 / 0 / 0 | 4 / 0 / 0 / 0 | 4 / 0 / 0 / 0 | 17 | 7 | 4 |
| M. further combustor features | 11 (7) | 1 / 5 / 0 / 1 | 7 / 0 / 0 / 0 | 11 / 0 / 0 / 0 | 407 | 64 | 74 |
| Z. assemblies | 4 (4) | 0 / 2 / 0 / 2 | 1 / 3 / 0 / 0 | 2 / 2 / 0 / 0 | 760 | 408 | 239 |

## Cases that are not an A

| case | class | round 1 | now | tier | s | why |
|---|---|:-:|:-:|---|---:|---|
| swirler_aerofoil_vanes_extruded | D | B | B | exact | 4.5 | 1 sketches not fully dimensioned |
| swirler_aerofoil_vanes_twisted | D | B | B | approximate | 11.0 | 1 rows only near their lumps (tier approximate) |
| ogv_twisted | H | B | B | approximate | 15.2 | 1 rows only near their lumps (tier approximate) |
| assy_reverse_flow_full | Z | B | B | section | 117.7 | 1 plain leftover solids |
| assy_reverse_flow_sector_45 | Z | B | B | section | 45.0 | 1 plain leftover solids |

Causes, as far as they are known:

- `swirler_aerofoil_vanes_extruded`: the solver takes no dimensions for the section's spline sketch
  (tier `exact`, the sketch is fixed points); MitCad has no dimension that drives a held spline.
- `swirler_aerofoil_vanes_twisted`, `ogv_twisted`: a twisted vane is a loft through measured sections,
  within 5e-5 of the body but not it (tier `approximate`; in round 1 the first was a stored solid).
- `assy_reverse_flow_full`, `assy_reverse_flow_sector_45`: the 2 mm foot fillet of the casing's boss
  runs over the 2.5 mm arc of the flange; MitCad's fillet there has a warning and another volume, so
  it is refused and stays one plain solid.

Counts that took N + 1 without a changed volume: `groove_oring_outer` (`Sleeve_Groove_N`) and
`ribs_circumferential` (`Casing_Rib_N`), where the new copy lies past the end of the part, and
`bracket_hole_rows` (`Bracket_Hole1_Row_N`, a row more of a grid; not looked into).

## Every case

P / M / X = bodies parametric / with plain leftovers / stayed as imported; par = user parameters; loose = plain
leftover solids; undim = sketches with free degrees of freedom; truth = counts (N) and diameters (D) of the
truth found among parameters and features; edit = count parameters that took N+1 with a rebuild and a changed
volume, of those tried (those of a sector whose new place lies outside it are not counted). A case that is
new has no baseline and no round 1.

| case | class | baseline | round 1 | now | P | M | X | diff | feat | par | loose | undim | truth | edit | tier | baseline s | round 1 s | now s |
|---|---|:-:|:-:|:-:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---:|---:|---:|
| effusion_compound_staggered | A | F | A | A | 1 | 0 | 0 | 4.6e-10 | 1 | 15 | 0 | 0 | N 3/3, D 1/1 | 2/2 | exact | 300.1 | 26.1 | 17.6 |
| effusion_staggered | A | F | A | A | 1 | 0 | 0 | 2.0e-10 | 1 | 13 | 0 | 0 | N 3/3, D 1/1 | 2/2 | exact | 300.1 | 40.4 | 29.9 |
| holes_compound_30_45 | A | B | A | A | 1 | 0 | 0 | 2.1e-13 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 68.0 | 5.2 | 3.7 |
| holes_conical_wall | A | A | A | A | 1 | 0 | 0 | 2.6e-08 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 4.6 | 3.8 | 2.4 |
| holes_counterbored | A | A | A | A | 1 | 0 | 0 | 2.7e-11 | 1 | 9 | 0 | 0 | N 1/1, D 2/2 | 1/1 | exact | 5.9 | 2.4 | 1.8 |
| holes_countersunk | A | A | A | A | 1 | 0 | 0 | 1.0e-11 | 1 | 9 | 0 | 0 | N 1/1, D 2/2 | 1/1 | exact | 7.8 | 3.4 | 2.4 |
| holes_d_shaped | A | B | A | A | 1 | 0 | 0 | 5.7e-13 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 11.0 | 2.9 | 2.2 |
| holes_elliptical | A | B | A | A | 1 | 0 | 0 | 9.6e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 22.2 | 5.0 | 3.1 |
| holes_inclined_20 | A | B | A | A | 1 | 0 | 0 | 1.1e-10 | 1 | 9 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 41.4 | 3.8 | 2.6 |
| holes_inclined_30 | A | B | A | A | 1 | 0 | 0 | 8.0e-11 | 1 | 9 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 59.9 | 4.6 | 3.1 |
| holes_plunged | A | A | A | A | 1 | 0 | 0 | 7.1e-10 | 2 | 13 | 0 | 0 | N 1/1, D 1/1 | 2/2 | exact | 5.5 | 3.9 | 2.6 |
| holes_radial_row | A | A | A | A | 1 | 0 | 0 | 1.1e-11 | 1 | 7 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 3.3 | 2.2 | 1.5 |
| holes_radial_row_axis_skew | A | A | A | A | 1 | 0 | 0 | 3.9e-12 | 1 | 8 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 7.2 | 5.0 | 3.6 |
| holes_radial_row_axis_z | A | A | A | A | 1 | 0 | 0 | 6.8e-12 | 1 | 7 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 4.5 | 3.0 | 2.1 |
| holes_two_rows_same_station | A | A | A | A | 1 | 0 | 0 | 4.1e-12 | 2 | 11 | 0 | 0 | N 2/2, D 2/2 | 2/2 | exact | 7.4 | 4.4 | 2.9 |
| holes_unequal_spacing | A | A | A | A | 1 | 0 | 0 | 1.6e-11 | 1 | 13 | 0 | 0 | D 1/1 | no _N | exact | 3.2 | 1.9 | 1.3 |
| slot_single_large | A | B | A | A | 1 | 0 | 0 | 1.7e-14 | 1 | 9 | 0 | 0 | N 1/1 | no _N | exact | 6.6 | 4.5 | 3.6 |
| slots_racetrack_axial | A | B | A | A | 1 | 0 | 0 | 1.2e-10 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 64.7 | 5.9 | 4.3 |
| slots_racetrack_circumferential | A | B | A | A | 1 | 0 | 0 | 1.4e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 34.9 | 9.7 | 7.9 |
| slots_rect_rounded | A | B | A | A | 1 | 0 | 0 | 1.1e-13 | 1 | 11 | 0 | 0 | N 1/1 | 1/1 | exact | 67.5 | 81.4 | 13.3 |
| cooling_skirt_castellated | B | A | A | A | 1 | 0 | 0 | 4.9e-14 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 2.0 | 1.4 | 1.1 |
| louvre_splash_ring | B | A | A | A | 1 | 0 | 0 | 1.4e-16 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.2 | 0.8 | 0.6 |
| stacked_ring_liner | B | A | A | A | 1 | 0 | 0 | 6.6e-15 | 2 | 17 | 0 | 0 | N 1/3, D 1/1 | 2/2 | exact | 2.0 | 1.5 | 1.4 |
| deflector_pin_fins | C | B | A | A | 1 | 0 | 0 | 6.3e-14 | 5 | 28 | 0 | 0 | N 2/2, D 3/3 | no _N | exact | 9.2 | 3.2 | 2.7 |
| dome_canted | C | B | A | A | 1 | 0 | 0 | 1.2e-08 | 2 | 21 | 0 | 0 | N 1/1, D 2/2 | 2/2 | exact | 3.4 | 2.1 | 1.4 |
| dome_cooling_pattern_of_patterns | C | A | A | A | 1 | 0 | 0 | 1.8e-15 | 2 | 12 | 0 | 0 | N 2/2, D 2/2 | 3/3 | exact | 2.4 | 2.2 | 1.5 |
| dome_swirler_seats | C | B | A | A | 1 | 0 | 0 | 4.2e-16 | 2 | 12 | 0 | 0 | N 1/1, D 2/2 | 2/2 | exact | 2.8 | 1.1 | 0.8 |
| dome_torus_fillet | C | A | A | A | 1 | 0 | 0 | 1.9e-13 | 0 | 9 | 0 | 0 |  | no _N | exact | 3.0 | 2.7 | 2.1 |
| heat_shield_deflectors | C | B | A | A | 8 | 0 | 0 | 6.5e-14 | 2 | 16 | 0 | 0 | N 1/1, D 2/2 | no _N | exact | 4.4 | 1.1 | 1.0 |
| ferrule_anti_rotation_tabs | D | A | A | A | 1 | 0 | 0 | 5.9e-14 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 0.4 | 0.5 | 0.3 |
| swirler_aerofoil_vanes_extruded | D | B | B | B | 1 | 0 | 0 | 4.9e-06 | 1 | 19 | 0 | 1 | N 1/1 | 1/1 | exact | 8.3 | 5.4 | 4.5 |
| swirler_aerofoil_vanes_twisted | D | B | B | B | 1 | 0 | 0 | 4.4e-06 | 1 | 21 | 0 | 0 | N 1/1 | 1/1 | approximate | 244.3 | 12.7 | 11.0 |
| swirler_axial_flat_vanes | D | A | A | A | 1 | 0 | 0 | 7.7e-12 | 1 | 15 | 0 | 0 | N 1/1 | 1/1 | exact | 2.2 | 1.5 | 1.2 |
| swirler_axial_helical_vanes | D | B | A | A | 1 | 0 | 0 | 3.4e-09 | 1 | 12 | 0 | 0 | N 1/1 | 1/1 | section | 8.0 | 10.5 | 7.7 |
| swirler_double_radial_counter | D | A | A | A | 1 | 0 | 0 | 1.9e-09 | 2 | 24 | 0 | 0 | N 2/2 | 2/2 | exact | 1.9 | 1.3 | 1.3 |
| swirler_radial_curved_vanes | D | A | A | A | 1 | 0 | 0 | 5.0e-13 | 1 | 16 | 0 | 0 | N 1/1 | 1/1 | exact | 2.1 | 1.6 | 1.3 |
| swirler_radial_flat_vanes | D | A | A | A | 1 | 0 | 0 | 1.5e-09 | 1 | 13 | 0 | 0 | N 1/1 | 1/1 | exact | 1.2 | 0.9 | 0.7 |
| swirler_radial_flat_vanes_axis_z | D | A | A | A | 1 | 0 | 0 | 1.5e-09 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 1.2 | 0.9 | 0.8 |
| swirler_tangential_ports | D | A | A | A | 1 | 0 | 0 | 5.3e-09 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.7 | 1.1 | 0.8 |
| swirler_venturi_flare | D | A | A | A | 1 | 0 | 0 | 1.5e-09 | 1 | 19 | 0 | 0 | N 1/1 | 1/1 | exact | 1.1 | 0.8 | 0.6 |
| boss_borescope_hex_pad | E | A | A | A | 1 | 0 | 0 | 2.1e-14 | 2 | 20 | 0 | 0 | D 1/1 | no _N | exact | 1.7 | 1.8 | 1.1 |
| boss_borescope_square_pad | E | A | A | A | 1 | 0 | 0 | 1.9e-14 | 2 | 16 | 0 | 0 | D 1/1 | no _N | exact | 2.1 | 1.6 | 1.1 |
| boss_igniter_liner | E | B | A | A | 1 | 0 | 0 | 4.9e-08 | 2 | 12 | 0 | 0 | N 1/1, D 1/2 | no _N | exact | 8.5 | 2.4 | 1.7 |
| boss_inclined | E | B | A | A | 1 | 0 | 0 | 8.3e-10 | 2 | 19 | 0 | 0 | D 2/2 | no _N | exact | 20.2 | 3.5 | 2.6 |
| boss_injector_casing | E | B | A | A | 1 | 0 | 0 | 9.2e-08 | 2 | 14 | 0 | 0 | N 1/1, D 1/2 | 2/2 | exact | 98.1 | 8.1 | 4.1 |
| boss_on_cone | E | C | A | A | 1 | 0 | 0 | 2.6e-07 | 2 | 19 | 0 | 0 | D 2/2 | no _N | exact | 21.6 | 5.2 | 3.5 |
| bracket_hole_rows | F |  |  | A | 1 | 0 | 0 | 2.0e-16 | 2 | 17 | 0 | 0 | N 2/2, D 2/2 | 1/2 | exact |  |  | 1.3 |
| bracket_l | F | C | A | A | 1 | 0 | 0 | 5.9e-16 | 3 | 20 | 0 | 0 | N 1/1, D 1/1 | no _N | exact | 0.5 | 1.7 | 1.4 |
| dowel_pins_patterned | F | A | A | A | 8 | 0 | 0 | 5.6e-14 | 0 | 5 | 0 | 0 | N 1/1, D 1/1 | no _N | exact | 0.8 | 0.8 | 0.7 |
| flange_bolt_circle | F | A | A | A | 1 | 0 | 0 | 1.0e-15 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 2.2 | 1.9 | 1.5 |
| flange_scalloped | F | A | A | A | 1 | 0 | 0 | 8.1e-14 | 2 | 15 | 0 | 0 | N 1/1, D 1/1 | 2/2 | exact | 2.7 | 2.4 | 1.8 |
| flange_spot_faces | F | B | A | A | 1 | 0 | 0 | 7.9e-15 | 1 | 13 | 0 | 0 | N 1/1, D 2/2 | 1/1 | exact | 9.4 | 2.3 | 1.8 |
| flange_unequal_missing_bolt | F | A | A | A | 1 | 0 | 0 | 6.6e-16 | 1 | 12 | 0 | 0 | D 1/1 | 1/1 | exact | 3.3 | 1.8 | 1.3 |
| mount_ears_tangential_hole | F | B | A | A | 1 | 0 | 0 | 2.0e-09 | 1 | 14 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.5 | 0.6 | 0.5 |
| mount_lugs | F | B | A | A | 1 | 0 | 0 | 9.6e-14 | 1 | 14 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.5 | 0.6 | 0.5 |
| plate_hole_rows | F |  |  | A | 1 | 0 | 0 | 1.7e-15 | 2 | 18 | 0 | 0 | N 2/2, D 2/2 | 3/3 | exact |  |  | 1.1 |
| ring_radial_pin_holes | F | A | A | A | 1 | 0 | 0 | 2.0e-12 | 1 | 8 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.3 | 1.1 | 0.8 |
| sheet_clip | F | B | A | A | 1 | 0 | 0 | 0.0e+00 | 1 | 16 | 0 | 0 | D 1/1 | no _N | exact | 3.0 | 0.4 | 0.3 |
| studs_patterned | F | A | A | A | 7 | 0 | 0 | 6.5e-16 | 1 | 14 | 0 | 0 | N 1/1, D 3/3 | 1/1 | exact | 0.5 | 0.4 | 0.4 |
| fishmouth_seal_land | G | A | A | A | 2 | 0 | 0 | 4.6e-15 | 0 | 9 | 0 | 0 |  | no _N | exact | 0.3 | 0.3 | 0.3 |
| groove_face_seal | G | A | A | A | 1 | 0 | 0 | 9.5e-16 | 1 | 10 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 0.9 | 0.4 | 0.4 |
| groove_oring_outer | G | A | A | A | 1 | 0 | 0 | 1.8e-16 | 1 | 8 | 0 | 0 | N 1/1 | 0/1 | exact | 0.4 | 0.2 | 0.2 |
| groove_piston_ring_inner | G | A | A | A | 1 | 0 | 0 | 7.4e-16 | 1 | 8 | 0 | 0 | N 1/1 | 1/1 | exact | 0.5 | 0.2 | 0.2 |
| key_slot | G | A | A | A | 1 | 0 | 0 | 5.2e-16 | 1 | 9 | 0 | 0 |  | no _N | exact | 0.4 | 0.3 | 0.3 |
| labyrinth_teeth | G | A | A | A | 1 | 0 | 0 | 6.1e-13 | 1 | 9 | 0 | 0 | N 1/1 | 1/1 | exact | 0.4 | 0.3 | 0.3 |
| rim_castellations | G | A | A | A | 1 | 0 | 0 | 7.5e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 0.9 | 0.9 | 0.5 |
| casing_flanged_bosses | H | A | A | A | 1 | 0 | 0 | 2.3e-08 | 6 | 35 | 0 | 0 | N 1/1, D 1/1 | 3/3 | exact | 13.6 | 10.1 | 6.4 |
| casing_split_line | H | B | A | A | 2 | 0 | 0 | 2.6e-13 | 3 | 28 | 0 | 0 | N 1/1, D 1/1 | 0/0 | exact | 0.6 | 2.6 | 1.5 |
| diffuser_struts_leaned | H | B | A | A | 1 | 0 | 0 | 4.6e-08 | 1 | 23 | 0 | 0 | N 1/1 | 1/1 | section | 10.1 | 20.0 | 16.8 |
| dump_diffuser_cowl | H | A | A | A | 4 | 0 | 0 | 4.2e-13 | 0 | 38 | 0 | 0 |  | no _N | exact | 4.4 | 3.7 | 3.0 |
| ogv_twisted | H | B | B | B | 1 | 0 | 0 | 1.6e-07 | 1 | 24 | 0 | 0 | N 1/1 | 1/1 | approximate | 138.7 | 42.8 | 15.2 |
| prediffuser_struts | H | B | A | A | 1 | 0 | 0 | 3.2e-08 | 1 | 23 | 0 | 0 | N 1/1 | 1/1 | section | 11.9 | 24.1 | 12.3 |
| reverse_flow_turning_duct | H | B | B | A | 2 | 0 | 0 | 6.6e-13 | 0 | 8 | 0 | 0 |  | no _N | exact | 5.1 | 4.4 | 3.2 |
| chamfer_hole_edges | I | A | A | A | 1 | 0 | 0 | 2.7e-15 | 1 | 14 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 2.8 | 2.6 | 1.9 |
| chamfer_lug | I | B | B | A | 1 | 0 | 0 | 1.1e-13 | 1 | 15 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 3.0 | 2.4 | 4.6 |
| chamfer_radial_hole_edges | I | A | A | A | 1 | 0 | 0 | 4.4e-09 | 2 | 8 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 20.8 | 17.7 | 11.3 |
| fillet_boss_saddle | I | A | A | A | 1 | 0 | 0 | 7.1e-07 | 2 | 8 | 0 | 0 | D 1/1 | no _N | exact | 0.9 | 0.8 | 0.8 |
| fillet_full_round_leading_edge | I | B | A | A | 1 | 0 | 0 | 2.5e-09 | 1 | 13 | 0 | 0 | N 1/1 | 1/1 | exact | 6.8 | 0.9 | 0.8 |
| fillet_removes_face | I | B | A | A | 1 | 0 | 0 | 2.3e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 5.1 | 1.2 | 0.6 |
| fillet_vane_roots | I | B | A | A | 1 | 0 | 0 | 6.5e-08 | 2 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 44.4 | 11.7 | 8.6 |
| fillet_vane_roots_obround | I | B | A | A | 1 | 0 | 0 | 1.3e-08 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 40.2 | 9.8 | 6.4 |
| fillet_variable_radius | I | C | B | A | 1 | 0 | 0 | 3.9e-14 | 1 | 7 | 0 | 0 |  | no _N | exact | 0.2 | 4.8 | 3.6 |
| corrugated_wiggle_strip | J | F | A | A | 3 | 0 | 0 | 6.4e-08 | 1 | 24 | 0 | 0 | N 1/1 | 1/1 | exact | 300.1 | 3.8 | 2.8 |
| gussets_flange | J | B | A | A | 1 | 0 | 0 | 8.6e-08 | 2 | 20 | 0 | 0 | N 2/2, D 1/1 | 2/2 | exact | 16.6 | 5.7 | 3.9 |
| ribs_axial | J | A | A | A | 1 | 0 | 0 | 7.0e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 0.7 | 0.6 | 0.5 |
| ribs_circumferential | J | A | A | A | 1 | 0 | 0 | 7.3e-15 | 1 | 8 | 0 | 0 | N 1/1 | 0/1 | exact | 0.3 | 0.4 | 0.2 |
| sheet_liner_thin | J | A | A | A | 1 | 0 | 0 | 9.6e-09 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 3.7 | 3.1 | 2.0 |
| weld_bead_boss_swept | J | B | B | A | 1 | 0 | 0 | 5.5e-09 | 3 | 12 | 0 | 0 | D 2/3 | no _N | exact | 6.1 | 4.2 | 2.9 |
| weld_bead_turned | J | A | A | A | 1 | 0 | 0 | 2.7e-10 | 0 | 9 | 0 | 0 |  | no _N | exact | 1.0 | 0.7 | 0.5 |
| banjo_fitting | K | A | A | A | 2 | 0 | 0 | 1.1e-10 | 4 | 30 | 0 | 0 | D 5/5 | 1/1 | exact | 2.5 | 1.9 | 1.7 |
| cross_drilled_block | K |  |  | A | 1 | 0 | 0 | 8.9e-14 | 2 | 8 | 0 | 0 | D 2/2 | no _N | exact |  |  | 0.6 |
| cross_drilled_gallery | K |  |  | A | 1 | 0 | 0 | 5.7e-14 | 3 | 14 | 0 | 0 | D 3/3 | no _N | exact |  |  | 2.7 |
| cross_drilled_tee | K |  |  | A | 1 | 0 | 0 | 4.2e-16 | 1 | 12 | 0 | 0 | D 2/2 | no _N | exact |  |  | 3.7 |
| fuel_manifold_pigtails | K | C | A | A | 9 | 0 | 0 | 8.7e-09 | 9 | 31 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 13.1 | 13.3 | 8.1 |
| injector_body | K | A | A | A | 1 | 0 | 0 | 3.1e-08 | 4 | 30 | 0 | 0 | N 0/1, D 4/4 | 2/2 | exact | 3.3 | 2.2 | 1.6 |
| bolts_equal_bodies | L | A | A | A | 12 | 0 | 0 | 1.4e-13 | 1 | 10 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 3.3 | 0.9 | 0.6 |
| bolts_equal_instances | L | A | A | A | 12 | 0 | 0 | 1.4e-13 | 1 | 10 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 2.7 | 0.9 | 0.5 |
| sector_45_liner_half_holes | L | B | A | A | 1 | 0 | 0 | 6.5e-10 | 2 | 13 | 0 | 0 | N 2/2, D 2/2 | 0/0 | exact | 3.7 | 2.1 | 1.1 |
| sector_one_swirler | L | B | A | A | 1 | 0 | 0 | 1.1e-13 | 2 | 20 | 0 | 0 | N 1/1, D 2/2 | 0/0 | exact | 7.1 | 3.0 | 2.0 |
| double_wall_impingement | M | F | A | A | 2 | 0 | 0 | 8.0e-11 | 2 | 24 | 0 | 0 | N 4/4, D 2/2 | 3/3 | exact | 300.1 | 25.1 | 17.0 |
| flow_volume_jets | M |  |  | A | 1 | 0 | 0 | 9.1e-14 | 2 | 13 | 0 | 0 | N 2/2, D 2/2 | 2/2 | exact |  |  | 2.0 |
| flowvol_swirler_axial_slots | M |  |  | A | 1 | 0 | 0 | 2.6e-14 | 1 | 21 | 0 | 0 | N 2/2 | 0/0 | exact |  |  | 1.5 |
| flowvol_swirler_double | M |  |  | A | 1 | 0 | 0 | 7.7e-11 | 1 | 36 | 0 | 0 | N 3/3, D 1/1 | 0/0 | exact |  |  | 7.4 |
| flowvol_swirler_radial | M |  |  | A | 1 | 0 | 0 | 8.9e-11 | 1 | 24 | 0 | 0 | N 2/2, D 1/1 | 0/0 | exact |  |  | 20.3 |
| holes_fan_shaped | M | B | A | A | 1 | 0 | 0 | 8.4e-12 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 30.5 | 5.2 | 3.6 |
| hula_seal_fingers | M | B | A | A | 1 | 0 | 0 | 2.3e-07 | 1 | 32 | 0 | 0 | N 1/1 | 1/1 | exact | 28.5 | 7.9 | 5.3 |
| keyhole_expansion_slits | M | B | A | A | 1 | 0 | 0 | 1.6e-09 | 1 | 13 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 11.3 | 7.2 | 5.2 |
| liner_tile_pedestals | M | B | A | A | 1 | 0 | 0 | 1.8e-11 | 3 | 22 | 0 | 0 | N 2/2, D 2/2 | 0/0 | exact | 24.0 | 8.4 | 4.0 |
| sheet_swaged_bead | M | A | A | A | 1 | 0 | 0 | 1.0e-06 | 0 | 14 | 0 | 0 |  | no _N | exact | 9.8 | 6.4 | 4.8 |
| swirler_helical_slots | M | B | A | A | 1 | 0 | 0 | 1.9e-07 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | section | 2.3 | 3.3 | 3.1 |
| assy_dome_module_sector | Z | B | A | A | 5 | 0 | 0 | 3.3e-08 | 10 | 97 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 16.1 | 7.5 | 5.4 |
| assy_reverse_flow_full | Z | F | B | B | 20 | 1 | 0 | 1.7e-07 | 18 | 148 | 1 | 0 | N 11/11, D 15/15 | 3/3 | section | 300.1 | 208.5 | 117.7 |
| assy_reverse_flow_sector_45 | Z | F | B | B | 6 | 1 | 0 | 1.7e-07 | 18 | 160 | 1 | 0 | N 11/11, D 15/15 | 0/0 | section | 300.1 | 80.2 | 45.0 |
| assy_straight_annular_full | Z | B | B | A | 10 | 0 | 0 | 1.6e-07 | 18 | 177 | 0 | 0 | N 10/10, D 14/14 | 3/3 | section | 143.5 | 111.6 | 70.5 |
