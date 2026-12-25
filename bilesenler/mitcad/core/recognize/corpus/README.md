<!-- SPDX-License-Identifier: MIT -->
# Test corpus: combustor features as STEP with ground truth

`make_corpus.py` makes small synthetic parts that together hold the
mechanical features of a gas-turbine combustor (annular and reverse-flow,
small engine: radii 30 to 150 mm, walls 0.4 to 3 mm). Each case is one
STEP file (AP214, millimetres, named products) and one JSON file that
says what is in it. They are input for `mitcad-recognize`; nothing here
is used by the crate's build or tests.

The output is not kept in the repository.

## How to run

```text
python3 -m venv /home/user/corpus_env
/home/user/corpus_env/bin/pip install cadquery
/home/user/corpus_env/bin/python make_corpus.py --out /home/user/corpus
```

| option | meaning |
|---|---|
| `--out <dir>` | where the files go (default `/home/user/corpus`) |
| `--only <case>` | make only this case; may be given more than once |
| `--jobs <n>` | processes (default 4) |
| `--list` | print the cases with their class letter |
| `--check` | make nothing; read the STEP files in `--out` again and compare body count and volumes with the JSON |

The whole corpus takes about two minutes on four cores (CadQuery 2.8).
The script is deterministic: no random numbers, and the time stamp in the
STEP header is fixed.

## What is written

- `<case>.step`: a root product named after the case and one named
  product per body. `bolts_equal_instances` is the one file where a
  product is used several times with different placements.
- `<case>.json`:
  - `case`, `class` (letter), `class_name`, `units`;
  - `axis`: origin and direction of the axis the part is turned about
    (the engine axis X unless the case is about another axis);
  - `bodies`: name, `volume_mm3`, `faces` for each body;
  - `params`: the true counts, diameters, angles, positions, radii;
  - `expect`: what a perfect recogniser would make of it;
  - `note`: where the README of the crate says the form is out of reach
    today, or how a face was made;
  - `reimport_volume_error`: relative volume difference after reading
    the STEP file again (a case is written only if it is below 1e-6).
- `INDEX.md` (full runs only): table of all cases, and the cases the
  kernel could not make, with the reason. A case that fails is skipped;
  no other shape is written under its name.

Volumes are integrated adaptively (`BRepGProp` with a tolerance of 1e-8).
The kernel's default integration, which `Shape.Volume()` uses, is wrong by
up to 2 % on a wall with some hundred small holes; a tool that compares
volumes against these files must integrate the same way.

## Grading the converter: `run_corpus.py`

```text
python3 run_corpus.py --out <dir> [--bin <mitcad-recognize>] [--cli <mitcad-cli>]
        [--only <case>,...] [--class <letter>,...] [--timeout 300] [--jobs 2]
        [--edit] [--trace] [--compare <old grades.json>] [--regrade]
```

Plain Python 3. Each case is converted by `mitcad-recognize` (`--bin`: the
real binary, not a wrapper that adds `--cli` itself) and the saved design
is read back through `mitcad-cli`. `<dir>/<case>/` holds the design, the
report, the converter's output (`.log`; with `--trace` every call and its
time) and the design's timeline and parameters; `<dir>/GRADES.md` and
`<dir>/grades.json` hold the table.

| grade | meaning |
|---|---|
| A | every body parametric, no plain leftover solid, no sketch with free degrees of freedom, volume difference below 1e-4 |
| B | every body made of features, but with plain leftover solids, a row whose seed is a stored solid (tier `frozen`: only its count is a parameter), a sketch that is not fully dimensioned, or a difference up to 1 % |
| C | some body stayed as imported |
| F | crash, timeout, or a saved design that does not open or has a failed feature |

The `truth` column tells how many of the truth's counts (keys such as `n`,
`rows`, `teeth`) are a count parameter (`_N`, `_Count`) or a feature's
count, and how many of its diameters (`d`, `hole_d`) are a length
parameter, twice one, or a feature's diameter. It does not tell whether
the right feature carries the value. `vol` is the kernel's volume of the
imported body against the truth's: where it is large (walls with many
small holes) the converter's own volume checks are as wrong. `--edit`
sets up to three count parameters (`_N`) to N + 1 and tells how many
rebuilt without a failed feature and with another volume. `--compare`
lists the cases whose grade, counts or time changed against an older
`grades.json`, and exits with 1 when a grade went down.

`BASELINE.md` is the table of the code before the refactor into modules
(2026-12-25): the reference a change must not fall below.

## Conventions

- Meridian plane is XY: an outline is a list of (x, r) points turned
  about X. Angle 0 is the +Y direction; angles grow from +Y towards +Z.
- A hole's `tilt_from_wall_deg` is the angle between its axis and the
  wall in the meridian plane (90 is a radial hole); `tangential_deg`
  swings the axis about the radial line.
- A row's first member is at angle 0 unless `a0_deg` says otherwise.
- "Full round" faces (`fillet_full_round_leading_edge`,
  `fillet_removes_face`) are tangent arcs in the section: the kernel's
  fillet fails when a face vanishes. The faces are the same as a fillet
  of that radius would leave.

## Cases

| class | cases |
|---|---|
| A. liner holes | `holes_radial_row` (also `_axis_z`, `_axis_skew`), `holes_inclined_20`, `holes_inclined_30`, `holes_compound_30_45`, `effusion_staggered`, `effusion_compound_staggered`, `holes_conical_wall`, `holes_plunged`, `slots_racetrack_axial`, `slots_racetrack_circumferential`, `slots_rect_rounded`, `holes_d_shaped`, `holes_elliptical`, `holes_counterbored`, `holes_countersunk`, `slot_single_large`, `holes_unequal_spacing`, `holes_two_rows_same_station` |
| B. film cooling | `louvre_splash_ring`, `stacked_ring_liner`, `cooling_skirt_castellated` |
| C. dome | `dome_swirler_seats`, `dome_canted`, `dome_cooling_pattern_of_patterns`, `dome_torus_fillet`, `heat_shield_deflectors`, `deflector_pin_fins` |
| D. swirlers | `swirler_radial_flat_vanes` (also `_axis_z`), `swirler_radial_curved_vanes`, `swirler_axial_flat_vanes`, `swirler_axial_helical_vanes`, `swirler_aerofoil_vanes_extruded`, `swirler_aerofoil_vanes_twisted`, `swirler_tangential_ports`, `swirler_double_radial_counter`, `swirler_venturi_flare`, `ferrule_anti_rotation_tabs` |
| E. bosses and fittings | `boss_igniter_liner`, `boss_injector_casing`, `boss_borescope_hex_pad`, `boss_borescope_square_pad`, `boss_on_cone`, `boss_inclined` |
| F. flanges and mounts | `flange_bolt_circle`, `flange_scalloped`, `flange_unequal_missing_bolt`, `flange_spot_faces`, `ring_radial_pin_holes`, `mount_lugs`, `mount_ears_tangential_hole`, `bracket_l`, `sheet_clip`, `dowel_pins_patterned`, `studs_patterned` |
| G. seals and grooves | `groove_oring_outer`, `groove_piston_ring_inner`, `groove_face_seal`, `fishmouth_seal_land`, `rim_castellations`, `key_slot`, `labyrinth_teeth` |
| H. casing and diffuser | `casing_flanged_bosses`, `prediffuser_struts`, `diffuser_struts_leaned`, `dump_diffuser_cowl`, `ogv_twisted`, `reverse_flow_turning_duct`, `casing_split_line` |
| I. edge treatments | `chamfer_hole_edges`, `chamfer_radial_hole_edges`, `chamfer_lug`, `fillet_vane_roots`, `fillet_vane_roots_obround`, `fillet_variable_radius`, `fillet_boss_saddle`, `fillet_full_round_leading_edge`, `fillet_removes_face` |
| J. thin sheet, welds, ribs | `sheet_liner_thin`, `ribs_axial`, `ribs_circumferential`, `gussets_flange`, `weld_bead_turned`, `weld_bead_boss_swept`, `corrugated_wiggle_strip` |
| K. fuel side | `injector_body`, `fuel_manifold_pigtails`, `banjo_fitting` |
| L. periodic sectors and copies | `sector_45_liner_half_holes`, `sector_one_swirler`, `bolts_equal_bodies`, `bolts_equal_instances` |
| M. further combustor features | `double_wall_impingement`, `hula_seal_fingers`, `keyhole_expansion_slits`, `swirler_helical_slots`, `liner_tile_pedestals`, `sheet_swaged_bead`, `holes_fan_shaped` |
| Z. assemblies | `assy_reverse_flow_sector_45`, `assy_reverse_flow_full`, `assy_dome_module_sector`, `assy_straight_annular_full` |

Cases about another axis on purpose: `holes_radial_row_axis_z`,
`swirler_radial_flat_vanes_axis_z` (Z), `holes_radial_row_axis_skew`
(through (25, -40, 10) along (2, 1, 2)/3), `injector_body` and
`banjo_fitting` (turned about Y).

## Adding a case

Write a function with `@case("<letter>")` that returns `bodies` (name and
solid), `params` and `expect`. Raise `Skip` when the kernel fails. Keep
it small: one or two features on a simple turned base.
