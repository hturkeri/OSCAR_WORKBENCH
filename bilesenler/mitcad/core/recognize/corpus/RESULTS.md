<!-- SPDX-License-Identifier: MIT -->
# Corpus results after the third round

The 122 cases of the corpus (`README.md`), converted by `mitcad-recognize` built from the merge of
`recog-s1` … `recog-s4` (round 3) on round 2 (`recog-r1` … `recog-r4`) and round 1 (`recog-p1` …
`recog-p5`), graded by `run_corpus.py --jobs 2 --edit --timeout 900` with no time budget (the two
rounded dome volumes take longer than the default 300 s). The baseline is `BASELINE.md`. Round 2
added 9 cases, round 3 added 8 (a twisted blade, aerofoil pins on a plate, a round-to-rectangle
transition, four flow volumes with roundings).

**The seconds of this run are not comparable with the earlier rounds'**: another process held one of
the 4 cores throughout. On the same loaded machine the round 2 binary takes 662 s and this one 641 s
for the 40 cases of classes A, H, I and Z, which took 448 s in round 2: the machine was 1.48 times
slower, the code is not. No case is graded lower than in any earlier round.

| | cases | A | B | C | F | seconds of conversion |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 105 | 51 | 44 | 4 | 6 | 3350 |
| round 1 | 105 | 95 | 10 | 0 | 0 | 986 |
| round 2, the 105 of round 1 | 105 | 100 | 5 | 0 | 0 | 589 |
| round 2, all | 114 | 109 | 5 | 0 | 0 | 630 |
| now, the 105 of round 1 | 105 | 103 | 2 | 0 | 0 | 834 |
| now, the 114 of round 2 | 114 | 112 | 2 | 0 | 0 | 888 |
| now, all | 122 | 118 | 3 | 1 | 0 | 1654 |

Grades as in `README.md`: an A needs every feature of tier `exact` or `section` (column tier: the
worst of the case).

## Per class

| class | cases (round 1, round 2) | baseline A / B / C / F | round 1 | round 2 | now | baseline s | round 1 s | round 2 s | now s |
|---|---:|---|---|---|---|---:|---:|---:|---:|
| A. liner holes | 20 (20, 20) | 9 / 9 / 0 / 2 | 20 / 0 / 0 / 0 | 20 / 0 / 0 / 0 | 20 / 0 / 0 / 0 | 1026 | 220 | 112 | 152 |
| B. film cooling | 3 (3, 3) | 3 / 0 / 0 / 0 | 3 / 0 / 0 / 0 | 3 / 0 / 0 / 0 | 3 / 0 / 0 / 0 | 5 | 4 | 3 | 3 |
| C. dome | 6 (6, 6) | 2 / 4 / 0 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 25 | 12 | 10 | 14 |
| D. swirlers | 11 (11, 11) | 8 / 3 / 0 / 0 | 9 / 2 / 0 / 0 | 9 / 2 / 0 / 0 | 11 / 0 / 0 / 0 | 272 | 37 | 30 | 38 |
| E. bosses and fittings | 6 (6, 6) | 2 / 3 / 1 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 152 | 23 | 14 | 23 |
| F. flanges and mounts | 13 (11, 13) | 6 / 4 / 1 / 0 | 11 / 0 / 0 / 0 | 13 / 0 / 0 / 0 | 13 / 0 / 0 / 0 | 27 | 14 | 13 | 17 |
| G. seals and grooves | 7 (7, 7) | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 4 | 3 | 2 | 2 |
| H. casing and diffuser | 7 (7, 7) | 2 / 5 / 0 / 0 | 5 / 2 / 0 / 0 | 6 / 1 / 0 / 0 | 7 / 0 / 0 / 0 | 184 | 108 | 58 | 82 |
| I. edge treatments | 9 (9, 9) | 3 / 5 / 1 / 0 | 7 / 2 / 0 / 0 | 9 / 0 / 0 / 0 | 9 / 0 / 0 / 0 | 124 | 52 | 39 | 62 |
| J. thin sheet, welds, ribs | 7 (7, 7) | 4 / 2 / 0 / 1 | 6 / 1 / 0 / 0 | 7 / 0 / 0 / 0 | 7 / 0 / 0 / 0 | 329 | 18 | 13 | 17 |
| K. fuel side | 6 (3, 6) | 2 / 0 / 1 / 0 | 3 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 6 / 0 / 0 / 0 | 19 | 17 | 18 | 27 |
| L. periodic sectors and copies | 4 (4, 4) | 2 / 2 / 0 / 0 | 4 / 0 / 0 / 0 | 4 / 0 / 0 / 0 | 4 / 0 / 0 / 0 | 17 | 7 | 4 | 5 |
| M. further combustor features | 19 (7, 11) | 1 / 5 / 0 / 1 | 7 / 0 / 0 / 0 | 11 / 0 / 0 / 0 | 17 / 1 / 1 / 0 | 407 | 64 | 74 | 865 |
| Z. assemblies | 4 (4, 4) | 0 / 2 / 0 / 2 | 1 / 3 / 0 / 0 | 2 / 2 / 0 / 0 | 2 / 2 / 0 / 0 | 760 | 408 | 239 | 345 |

## Cases that are not an A

| case | class | round 1 | round 2 | now | tier | s | why |
|---|---|:-:|:-:|:-:|---|---:|---|
| flowvol_swirler_dome_rounded | M | new | new | B | exact | 459.0 | difference 9.6e-03 |
| transition_round_to_rect | M | new | new | C | exact | 0.1 | Duct: no face is turned about an axis and no walls run along a direction |
| assy_reverse_flow_full | Z | B | B | B | section | 174.7 | 1 plain leftover solids |
| assy_reverse_flow_sector_45 | Z | B | B | B | section | 70.3 | 1 plain leftover solids |

Causes, as far as they are known:

- `flowvol_swirler_dome_rounded`: read as pushed along the axis; the dome's and liner's roundings
  (1, 2, 5 and 6.2 mm) come back, the 0.4 mm root fillets of the vanes (32 edges) do not: the
  group's fillet is made after the group is cut and lies beside the file's, which runs round the
  vanes' ends. The booleans of the two whole bodies fail on a seam, so the difference is the proxy
  (volume, area, centre) and the imported body is kept beside the made one. Before round 3's merge
  the case did not end (a boolean of a folded trial loft that never returns).
- `transition_round_to_rect`: a two-walled duct whose sections are not alike; there is no base that
  is a loft. Stays the imported solid.
- `assy_reverse_flow_full`, `assy_reverse_flow_sector_45`: the 2 mm foot fillet of the casing's boss
  runs over the 2.5 mm arc of the flange; MitCad's fillet there has a warning and another volume, so
  it is refused and stays one plain solid.

Up since round 2: `swirler_aerofoil_vanes_extruded`, `swirler_aerofoil_vanes_twisted`, `ogv_twisted`
(B to A: sections with dimensions, lofts of tier `section`).

Counts that took N + 1 without a changed volume: `ribs_circumferential` (`Casing_Rib_N`: the new
copy lies past the end of the part).

Slower than the machine explains: `fillet_variable_radius` (4.7 s with the round 2 binary, 11.3 s
now, same machine: a free-form lump on a pushed base is now tried as a pushed section first).

## Every case

P / M / X = bodies parametric / with plain leftovers / stayed as imported; par = user parameters; loose = plain
leftover solids; undim = sketches with free degrees of freedom; truth = counts (N) and diameters (D) of the
truth found among parameters and features; edit = count parameters that took N+1 with a rebuild and a changed
volume, of those tried (those of a sector whose new place lies outside it are not counted). An empty grade:
the case did not exist then.

| case | class | baseline | round 1 | round 2 | now | P | M | X | diff | feat | par | loose | undim | truth | edit | tier | baseline s | round 1 s | round 2 s | now s |
|---|---|:-:|:-:|:-:|:-:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---:|---:|---:|---:|
| effusion_compound_staggered | A | F | A | A | A | 1 | 0 | 0 | 4.6e-10 | 1 | 15 | 0 | 0 | N 3/3, D 1/1 | 2/2 | exact | 300.1 | 26.1 | 17.6 | 26.1 |
| effusion_staggered | A | F | A | A | A | 1 | 0 | 0 | 2.0e-10 | 1 | 13 | 0 | 0 | N 3/3, D 1/1 | 2/2 | exact | 300.1 | 40.4 | 29.9 | 44.6 |
| holes_compound_30_45 | A | B | A | A | A | 1 | 0 | 0 | 2.1e-13 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 68.0 | 5.2 | 3.7 | 4.1 |
| holes_conical_wall | A | A | A | A | A | 1 | 0 | 0 | 2.6e-08 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 4.6 | 3.8 | 2.4 | 3.0 |
| holes_counterbored | A | A | A | A | A | 1 | 0 | 0 | 2.7e-11 | 1 | 9 | 0 | 0 | N 1/1, D 2/2 | 1/1 | exact | 5.9 | 2.4 | 1.8 | 2.0 |
| holes_countersunk | A | A | A | A | A | 1 | 0 | 0 | 1.0e-11 | 1 | 9 | 0 | 0 | N 1/1, D 2/2 | 1/1 | exact | 7.8 | 3.4 | 2.4 | 3.1 |
| holes_d_shaped | A | B | A | A | A | 1 | 0 | 0 | 5.7e-13 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 11.0 | 2.9 | 2.2 | 2.5 |
| holes_elliptical | A | B | A | A | A | 1 | 0 | 0 | 9.6e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 22.2 | 5.0 | 3.1 | 3.6 |
| holes_inclined_20 | A | B | A | A | A | 1 | 0 | 0 | 1.1e-10 | 1 | 9 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 41.4 | 3.8 | 2.6 | 3.0 |
| holes_inclined_30 | A | B | A | A | A | 1 | 0 | 0 | 8.0e-11 | 1 | 9 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 59.9 | 4.6 | 3.1 | 3.5 |
| holes_plunged | A | A | A | A | A | 1 | 0 | 0 | 7.1e-10 | 2 | 13 | 0 | 0 | N 1/1, D 1/1 | 2/2 | exact | 5.5 | 3.9 | 2.6 | 3.0 |
| holes_radial_row | A | A | A | A | A | 1 | 0 | 0 | 1.1e-11 | 1 | 7 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 3.3 | 2.2 | 1.5 | 1.9 |
| holes_radial_row_axis_skew | A | A | A | A | A | 1 | 0 | 0 | 3.9e-12 | 1 | 8 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 7.2 | 5.0 | 3.6 | 4.0 |
| holes_radial_row_axis_z | A | A | A | A | A | 1 | 0 | 0 | 6.8e-12 | 1 | 7 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 4.5 | 3.0 | 2.1 | 2.5 |
| holes_two_rows_same_station | A | A | A | A | A | 1 | 0 | 0 | 4.1e-12 | 2 | 11 | 0 | 0 | N 2/2, D 2/2 | 2/2 | exact | 7.4 | 4.4 | 2.9 | 3.7 |
| holes_unequal_spacing | A | A | A | A | A | 1 | 0 | 0 | 1.6e-11 | 1 | 13 | 0 | 0 | D 1/1 | no _N | exact | 3.2 | 1.9 | 1.3 | 1.4 |
| slot_single_large | A | B | A | A | A | 1 | 0 | 0 | 1.7e-14 | 1 | 9 | 0 | 0 | N 1/1 | no _N | exact | 6.6 | 4.5 | 3.6 | 4.1 |
| slots_racetrack_axial | A | B | A | A | A | 1 | 0 | 0 | 1.2e-10 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 64.7 | 5.9 | 4.3 | 6.1 |
| slots_racetrack_circumferential | A | B | A | A | A | 1 | 0 | 0 | 1.4e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 34.9 | 9.7 | 7.9 | 10.1 |
| slots_rect_rounded | A | B | A | A | A | 1 | 0 | 0 | 1.1e-13 | 1 | 11 | 0 | 0 | N 1/1 | 1/1 | exact | 67.5 | 81.4 | 13.3 | 19.8 |
| cooling_skirt_castellated | B | A | A | A | A | 1 | 0 | 0 | 4.9e-14 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 2.0 | 1.4 | 1.1 | 1.3 |
| louvre_splash_ring | B | A | A | A | A | 1 | 0 | 0 | 1.4e-16 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.2 | 0.8 | 0.6 | 0.6 |
| stacked_ring_liner | B | A | A | A | A | 1 | 0 | 0 | 6.1e-15 | 3 | 17 | 0 | 0 | N 2/3, D 1/1 | 3/3 | exact | 2.0 | 1.5 | 1.4 | 1.3 |
| deflector_pin_fins | C | B | A | A | A | 1 | 0 | 0 | 6.3e-14 | 5 | 28 | 0 | 0 | N 2/2, D 3/3 | no _N | exact | 9.2 | 3.2 | 2.7 | 4.3 |
| dome_canted | C | B | A | A | A | 1 | 0 | 0 | 1.2e-08 | 2 | 21 | 0 | 0 | N 1/1, D 2/2 | 2/2 | exact | 3.4 | 2.1 | 1.4 | 1.9 |
| dome_cooling_pattern_of_patterns | C | A | A | A | A | 1 | 0 | 0 | 1.8e-15 | 2 | 12 | 0 | 0 | N 2/2, D 2/2 | 3/3 | exact | 2.4 | 2.2 | 1.5 | 2.0 |
| dome_swirler_seats | C | B | A | A | A | 1 | 0 | 0 | 4.2e-16 | 2 | 12 | 0 | 0 | N 1/1, D 2/2 | 2/2 | exact | 2.8 | 1.1 | 0.8 | 1.3 |
| dome_torus_fillet | C | A | A | A | A | 1 | 0 | 0 | 1.9e-13 | 0 | 9 | 0 | 0 |  | no _N | exact | 3.0 | 2.7 | 2.1 | 3.7 |
| heat_shield_deflectors | C | B | A | A | A | 8 | 0 | 0 | 6.5e-14 | 2 | 16 | 0 | 0 | N 1/1, D 2/2 | 0/0 | exact | 4.4 | 1.1 | 1.0 | 0.9 |
| ferrule_anti_rotation_tabs | D | A | A | A | A | 1 | 0 | 0 | 5.9e-14 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 0.4 | 0.5 | 0.3 | 0.5 |
| swirler_aerofoil_vanes_extruded | D | B | B | B | A | 1 | 0 | 0 | 6.0e-09 | 1 | 13 | 0 | 0 | N 1/1 | 1/1 | section | 8.3 | 5.4 | 4.5 | 6.3 |
| swirler_aerofoil_vanes_twisted | D | B | B | B | A | 1 | 0 | 0 | 3.8e-09 | 1 | 32 | 0 | 0 | N 1/1 | 1/1 | section | 244.3 | 12.7 | 11.0 | 12.0 |
| swirler_axial_flat_vanes | D | A | A | A | A | 1 | 0 | 0 | 7.7e-12 | 1 | 15 | 0 | 0 | N 1/1 | 1/1 | exact | 2.2 | 1.5 | 1.2 | 1.2 |
| swirler_axial_helical_vanes | D | B | A | A | A | 1 | 0 | 0 | 2.3e-08 | 1 | 12 | 0 | 0 | N 1/1 | 1/1 | section | 8.0 | 10.5 | 7.7 | 12.5 |
| swirler_double_radial_counter | D | A | A | A | A | 1 | 0 | 0 | 1.9e-09 | 2 | 24 | 0 | 0 | N 2/2 | 2/2 | exact | 1.9 | 1.3 | 1.3 | 1.2 |
| swirler_radial_curved_vanes | D | A | A | A | A | 1 | 0 | 0 | 5.0e-13 | 1 | 16 | 0 | 0 | N 1/1 | 1/1 | exact | 2.1 | 1.6 | 1.3 | 1.4 |
| swirler_radial_flat_vanes | D | A | A | A | A | 1 | 0 | 0 | 1.5e-09 | 1 | 13 | 0 | 0 | N 1/1 | 1/1 | exact | 1.2 | 0.9 | 0.7 | 0.8 |
| swirler_radial_flat_vanes_axis_z | D | A | A | A | A | 1 | 0 | 0 | 1.5e-09 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 1.2 | 0.9 | 0.8 | 0.7 |
| swirler_tangential_ports | D | A | A | A | A | 1 | 0 | 0 | 5.3e-09 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.7 | 1.1 | 0.8 | 1.1 |
| swirler_venturi_flare | D | A | A | A | A | 1 | 0 | 0 | 1.5e-09 | 1 | 19 | 0 | 0 | N 1/1 | 1/1 | exact | 1.1 | 0.8 | 0.6 | 0.6 |
| boss_borescope_hex_pad | E | A | A | A | A | 1 | 0 | 0 | 2.1e-14 | 2 | 20 | 0 | 0 | D 1/1 | no _N | exact | 1.7 | 1.8 | 1.1 | 1.9 |
| boss_borescope_square_pad | E | A | A | A | A | 1 | 0 | 0 | 1.9e-14 | 2 | 16 | 0 | 0 | D 1/1 | no _N | exact | 2.1 | 1.6 | 1.1 | 1.7 |
| boss_igniter_liner | E | B | A | A | A | 1 | 0 | 0 | 4.9e-08 | 2 | 12 | 0 | 0 | N 1/1, D 1/2 | no _N | exact | 8.5 | 2.4 | 1.7 | 2.8 |
| boss_inclined | E | B | A | A | A | 1 | 0 | 0 | 8.3e-10 | 2 | 19 | 0 | 0 | D 2/2 | no _N | exact | 20.2 | 3.5 | 2.6 | 4.0 |
| boss_injector_casing | E | B | A | A | A | 1 | 0 | 0 | 9.2e-08 | 2 | 14 | 0 | 0 | N 1/1, D 1/2 | 2/2 | exact | 98.1 | 8.1 | 4.1 | 7.7 |
| boss_on_cone | E | C | A | A | A | 1 | 0 | 0 | 2.6e-07 | 2 | 19 | 0 | 0 | D 2/2 | no _N | exact | 21.6 | 5.2 | 3.5 | 4.9 |
| bracket_hole_rows | F |  |  | A | A | 1 | 0 | 0 | 2.0e-16 | 2 | 18 | 0 | 0 | N 2/2, D 2/2 | 2/2 | exact |  |  | 1.3 | 1.9 |
| bracket_l | F | C | A | A | A | 1 | 0 | 0 | 5.9e-16 | 3 | 20 | 0 | 0 | N 1/1, D 1/1 | no _N | exact | 0.5 | 1.7 | 1.4 | 2.3 |
| dowel_pins_patterned | F | A | A | A | A | 8 | 0 | 0 | 5.6e-14 | 0 | 5 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 0.8 | 0.8 | 0.7 | 0.9 |
| flange_bolt_circle | F | A | A | A | A | 1 | 0 | 0 | 1.0e-15 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 2.2 | 1.9 | 1.5 | 1.8 |
| flange_scalloped | F | A | A | A | A | 1 | 0 | 0 | 8.1e-14 | 2 | 15 | 0 | 0 | N 1/1, D 1/1 | 2/2 | exact | 2.7 | 2.4 | 1.8 | 2.4 |
| flange_spot_faces | F | B | A | A | A | 1 | 0 | 0 | 7.9e-15 | 1 | 13 | 0 | 0 | N 1/1, D 2/2 | 1/1 | exact | 9.4 | 2.3 | 1.8 | 2.5 |
| flange_unequal_missing_bolt | F | A | A | A | A | 1 | 0 | 0 | 5.0e-16 | 1 | 13 | 0 | 0 | D 1/1 | 1/1 | exact | 3.3 | 1.8 | 1.3 | 1.8 |
| mount_ears_tangential_hole | F | B | A | A | A | 1 | 0 | 0 | 2.0e-09 | 1 | 14 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.5 | 0.6 | 0.5 | 0.4 |
| mount_lugs | F | B | A | A | A | 1 | 0 | 0 | 9.6e-14 | 1 | 14 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.5 | 0.6 | 0.5 | 0.4 |
| plate_hole_rows | F |  |  | A | A | 1 | 0 | 0 | 1.7e-15 | 2 | 18 | 0 | 0 | N 2/2, D 2/2 | 3/3 | exact |  |  | 1.1 | 1.3 |
| ring_radial_pin_holes | F | A | A | A | A | 1 | 0 | 0 | 2.0e-12 | 1 | 8 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 1.3 | 1.1 | 0.8 | 1.0 |
| sheet_clip | F | B | A | A | A | 1 | 0 | 0 | 0.0e+00 | 1 | 16 | 0 | 0 | D 1/1 | no _N | exact | 3.0 | 0.4 | 0.3 | 0.3 |
| studs_patterned | F | A | A | A | A | 7 | 0 | 0 | 6.5e-16 | 1 | 14 | 0 | 0 | N 1/1, D 3/3 | 2/2 | exact | 0.5 | 0.4 | 0.4 | 0.4 |
| fishmouth_seal_land | G | A | A | A | A | 2 | 0 | 0 | 4.6e-15 | 0 | 9 | 0 | 0 |  | no _N | exact | 0.3 | 0.3 | 0.3 | 0.4 |
| groove_face_seal | G | A | A | A | A | 1 | 0 | 0 | 9.5e-16 | 1 | 10 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 0.9 | 0.4 | 0.4 | 0.3 |
| groove_oring_outer | G | A | A | A | A | 1 | 0 | 0 | 1.8e-16 | 1 | 9 | 0 | 0 | N 1/1 | 1/1 | exact | 0.4 | 0.2 | 0.2 | 0.3 |
| groove_piston_ring_inner | G | A | A | A | A | 1 | 0 | 0 | 7.4e-16 | 1 | 8 | 0 | 0 | N 1/1 | 1/1 | exact | 0.5 | 0.2 | 0.2 | 0.2 |
| key_slot | G | A | A | A | A | 1 | 0 | 0 | 5.2e-16 | 1 | 9 | 0 | 0 |  | no _N | exact | 0.4 | 0.3 | 0.3 | 0.2 |
| labyrinth_teeth | G | A | A | A | A | 1 | 0 | 0 | 6.1e-13 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 0.4 | 0.3 | 0.3 | 0.3 |
| rim_castellations | G | A | A | A | A | 1 | 0 | 0 | 7.5e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 0.9 | 0.9 | 0.5 | 0.5 |
| casing_flanged_bosses | H | A | A | A | A | 1 | 0 | 0 | 2.3e-08 | 6 | 35 | 0 | 0 | N 1/1, D 1/1 | 3/3 | exact | 13.6 | 10.1 | 6.4 | 9.0 |
| casing_split_line | H | B | A | A | A | 2 | 0 | 0 | 2.6e-13 | 3 | 32 | 0 | 0 | N 1/1, D 1/1 | 2/2 | exact | 0.6 | 2.6 | 1.5 | 2.0 |
| diffuser_struts_leaned | H | B | A | A | A | 1 | 0 | 0 | 6.3e-08 | 1 | 26 | 0 | 0 | N 1/1 | 1/1 | section | 10.1 | 20.0 | 16.8 | 26.7 |
| dump_diffuser_cowl | H | A | A | A | A | 4 | 0 | 0 | 4.2e-13 | 0 | 38 | 0 | 0 |  | no _N | exact | 4.4 | 3.7 | 3.0 | 4.3 |
| ogv_twisted | H | B | B | B | A | 1 | 0 | 0 | 2.1e-08 | 1 | 26 | 0 | 0 | N 1/1 | 1/1 | section | 138.7 | 42.8 | 15.2 | 20.1 |
| prediffuser_struts | H | B | A | A | A | 1 | 0 | 0 | 5.0e-08 | 1 | 26 | 0 | 0 | N 1/1 | 1/1 | section | 11.9 | 24.1 | 12.3 | 15.9 |
| reverse_flow_turning_duct | H | B | B | A | A | 2 | 0 | 0 | 6.6e-13 | 0 | 8 | 0 | 0 |  | no _N | exact | 5.1 | 4.4 | 3.2 | 3.8 |
| chamfer_hole_edges | I | A | A | A | A | 1 | 0 | 0 | 2.7e-15 | 1 | 14 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 2.8 | 2.6 | 1.9 | 2.4 |
| chamfer_lug | I | B | B | A | A | 1 | 0 | 0 | 1.1e-13 | 1 | 15 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 3.0 | 2.4 | 4.6 | 6.3 |
| chamfer_radial_hole_edges | I | A | A | A | A | 1 | 0 | 0 | 4.4e-09 | 2 | 8 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 20.8 | 17.7 | 11.3 | 17.2 |
| fillet_boss_saddle | I | A | A | A | A | 1 | 0 | 0 | 7.1e-07 | 1 | 8 | 0 | 0 | D 1/1 | no _N | exact | 0.9 | 0.8 | 0.8 | 0.8 |
| fillet_full_round_leading_edge | I | B | A | A | A | 1 | 0 | 0 | 2.5e-09 | 1 | 13 | 0 | 0 | N 1/1 | 1/1 | exact | 6.8 | 0.9 | 0.8 | 1.0 |
| fillet_removes_face | I | B | A | A | A | 1 | 0 | 0 | 2.3e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 5.1 | 1.2 | 0.6 | 0.8 |
| fillet_vane_roots | I | B | A | A | A | 1 | 0 | 0 | 8.9e-08 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 44.4 | 11.7 | 8.6 | 10.2 |
| fillet_vane_roots_obround | I | B | A | A | A | 1 | 0 | 0 | 1.3e-08 | 1 | 14 | 0 | 0 | N 1/1 | 1/1 | exact | 40.2 | 9.8 | 6.4 | 9.8 |
| fillet_variable_radius | I | C | B | A | A | 1 | 0 | 0 | 3.9e-14 | 1 | 7 | 0 | 0 |  | no _N | exact | 0.2 | 4.8 | 3.6 | 14.0 |
| corrugated_wiggle_strip | J | F | A | A | A | 3 | 0 | 0 | 1.8e-07 | 1 | 19 | 0 | 0 | N 1/1 | 1/1 | exact | 300.1 | 3.8 | 2.8 | 5.1 |
| gussets_flange | J | B | A | A | A | 1 | 0 | 0 | 8.6e-08 | 2 | 20 | 0 | 0 | N 2/2, D 1/1 | 2/2 | exact | 16.6 | 5.7 | 3.9 | 4.8 |
| ribs_axial | J | A | A | A | A | 1 | 0 | 0 | 7.0e-14 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | exact | 0.7 | 0.6 | 0.5 | 0.4 |
| ribs_circumferential | J | A | A | A | A | 1 | 0 | 0 | 7.3e-15 | 1 | 8 | 0 | 0 | N 1/1 | 0/1 | exact | 0.3 | 0.4 | 0.2 | 0.3 |
| sheet_liner_thin | J | A | A | A | A | 1 | 0 | 0 | 9.6e-09 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 3.7 | 3.1 | 2.0 | 2.4 |
| weld_bead_boss_swept | J | B | B | A | A | 1 | 0 | 0 | 5.5e-09 | 3 | 12 | 0 | 0 | D 2/3 | no _N | exact | 6.1 | 4.2 | 2.9 | 3.7 |
| weld_bead_turned | J | A | A | A | A | 1 | 0 | 0 | 2.7e-10 | 0 | 9 | 0 | 0 |  | no _N | exact | 1.0 | 0.7 | 0.5 | 0.7 |
| banjo_fitting | K | A | A | A | A | 2 | 0 | 0 | 1.1e-10 | 4 | 30 | 0 | 0 | D 5/5 | 1/1 | exact | 2.5 | 1.9 | 1.7 | 1.9 |
| cross_drilled_block | K |  |  | A | A | 1 | 0 | 0 | 8.9e-14 | 2 | 8 | 0 | 0 | D 2/2 | no _N | exact |  |  | 0.6 | 1.0 |
| cross_drilled_gallery | K |  |  | A | A | 1 | 0 | 0 | 5.7e-14 | 3 | 14 | 0 | 0 | D 3/3 | no _N | exact |  |  | 2.7 | 4.3 |
| cross_drilled_tee | K |  |  | A | A | 1 | 0 | 0 | 4.2e-16 | 1 | 12 | 0 | 0 | D 2/2 | no _N | exact |  |  | 3.7 | 6.1 |
| fuel_manifold_pigtails | K | C | A | A | A | 9 | 0 | 0 | 8.7e-09 | 9 | 31 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 13.1 | 13.3 | 8.1 | 11.7 |
| injector_body | K | A | A | A | A | 1 | 0 | 0 | 3.1e-08 | 4 | 30 | 0 | 0 | N 1/1, D 4/4 | 2/2 | exact | 3.3 | 2.2 | 1.6 | 1.7 |
| bolts_equal_bodies | L | A | A | A | A | 12 | 0 | 0 | 1.4e-13 | 1 | 10 | 0 | 0 | N 1/1, D 1/1 | 2/2 | exact | 3.3 | 0.9 | 0.6 | 0.9 |
| bolts_equal_instances | L | A | A | A | A | 12 | 0 | 0 | 1.4e-13 | 1 | 10 | 0 | 0 | N 1/1, D 1/1 | 2/2 | exact | 2.7 | 0.9 | 0.5 | 0.9 |
| sector_45_liner_half_holes | L | B | A | A | A | 1 | 0 | 0 | 1.1e-09 | 2 | 16 | 0 | 0 | N 2/2, D 2/2 | 2/2 | exact | 3.7 | 2.1 | 1.1 | 1.3 |
| sector_one_swirler | L | B | A | A | A | 1 | 0 | 0 | 1.1e-13 | 2 | 23 | 0 | 0 | N 1/1, D 2/2 | 2/2 | exact | 7.1 | 3.0 | 2.0 | 2.3 |
| blade_single_twisted | M |  |  |  | A | 1 | 0 | 0 | 2.2e-07 | 1 | 24 | 0 | 0 |  | no _N | section |  |  |  | 1.3 |
| double_wall_impingement | M | F | A | A | A | 2 | 0 | 0 | 8.0e-11 | 2 | 24 | 0 | 0 | N 4/4, D 2/2 | 3/3 | exact | 300.1 | 25.1 | 17.0 | 23.5 |
| flow_volume_jets | M |  |  | A | A | 1 | 0 | 0 | 9.1e-14 | 2 | 13 | 0 | 0 | N 2/2, D 2/2 | 2/2 | exact |  |  | 2.0 | 3.4 |
| flowvol_dome_rounded | M |  |  |  | A | 1 | 0 | 0 | 1.0e-06 | 1 | 58 | 0 | 0 | N 1/1 | 1/1 | exact |  |  |  | 229.3 |
| flowvol_jet_fillets | M |  |  |  | A | 1 | 0 | 0 | 4.7e-10 | 1 | 15 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact |  |  |  | 7.7 |
| flowvol_swirler_axial_slots | M |  |  | A | A | 1 | 0 | 0 | 2.8e-14 | 1 | 22 | 0 | 0 | N 2/2 | 1/1 | exact |  |  | 1.5 | 2.3 |
| flowvol_swirler_dome_rounded | M |  |  |  | B | 0 | 1 | 0 | 9.6e-03 | 1 | 58 | 0 | 0 | N 1/1 | 1/1 | exact |  |  |  | 459.0 |
| flowvol_swirler_double | M |  |  | A | A | 1 | 0 | 0 | 7.7e-11 | 1 | 37 | 0 | 0 | N 3/3, D 1/1 | 1/1 | exact |  |  | 7.4 | 7.6 |
| flowvol_swirler_radial | M |  |  | A | A | 1 | 0 | 0 | 8.9e-11 | 1 | 25 | 0 | 0 | N 2/2, D 1/1 | 1/1 | exact |  |  | 20.3 | 26.1 |
| flowvol_swirler_rounded | M |  |  |  | A | 1 | 0 | 0 | 5.4e-08 | 1 | 60 | 0 | 0 | N 1/1 | 1/1 | exact |  |  |  | 32.9 |
| holes_fan_shaped | M | B | A | A | A | 1 | 0 | 0 | 8.4e-12 | 1 | 11 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 30.5 | 5.2 | 3.6 | 4.3 |
| hula_seal_fingers | M | B | A | A | A | 1 | 0 | 0 | 2.3e-07 | 1 | 32 | 0 | 0 | N 1/1 | 1/1 | exact | 28.5 | 7.9 | 5.3 | 6.3 |
| keyhole_expansion_slits | M | B | A | A | A | 1 | 0 | 0 | 1.6e-09 | 1 | 13 | 0 | 0 | N 1/1, D 1/1 | 1/1 | exact | 11.3 | 7.2 | 5.2 | 5.8 |
| liner_tile_pedestals | M | B | A | A | A | 1 | 0 | 0 | 1.8e-11 | 3 | 26 | 0 | 0 | N 2/2, D 2/2 | 2/2 | exact | 24.0 | 8.4 | 4.0 | 6.1 |
| plate_aerofoil_pins | M |  |  |  | A | 1 | 0 | 0 | 3.7e-11 | 5 | 43 | 0 | 0 | N 1/1 | no _N | section |  |  |  | 23.9 |
| plate_aerofoil_pins_tall | M |  |  |  | A | 1 | 0 | 0 | 8.2e-11 | 5 | 43 | 0 | 0 | N 1/1 | no _N | section |  |  |  | 12.7 |
| sheet_swaged_bead | M | A | A | A | A | 1 | 0 | 0 | 1.0e-06 | 0 | 14 | 0 | 0 |  | no _N | exact | 9.8 | 6.4 | 4.8 | 9.1 |
| swirler_helical_slots | M | B | A | A | A | 1 | 0 | 0 | 2.6e-07 | 1 | 10 | 0 | 0 | N 1/1 | 1/1 | section | 2.3 | 3.3 | 3.1 | 3.9 |
| transition_round_to_rect | M |  |  |  | C | 0 | 0 | 1 |  | 0 | 0 | 0 | 0 |  | no _N | exact |  |  |  | 0.1 |
| assy_dome_module_sector | Z | B | A | A | A | 5 | 0 | 0 | 3.3e-08 | 10 | 100 | 0 | 0 | N 1/1, D 1/1 | 3/3 | exact | 16.1 | 7.5 | 5.4 | 7.7 |
| assy_reverse_flow_full | Z | F | B | B | B | 20 | 1 | 0 | 1.8e-07 | 18 | 151 | 1 | 0 | N 11/11, D 15/15 | 3/3 | section | 300.1 | 208.5 | 117.7 | 174.7 |
| assy_reverse_flow_sector_45 | Z | F | B | B | B | 6 | 1 | 0 | 1.8e-07 | 18 | 183 | 1 | 0 | N 11/11, D 15/15 | 3/3 | section | 300.1 | 80.2 | 45.0 | 70.3 |
| assy_straight_annular_full | Z | B | B | A | A | 10 | 0 | 0 | 1.1e-07 | 18 | 180 | 0 | 0 | N 10/10, D 14/14 | 3/3 | section | 143.5 | 111.6 | 70.5 | 92.3 |
