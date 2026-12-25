<!-- SPDX-License-Identifier: MIT -->
# mitcad-recognize: imported bodies to parametric features

A STEP file holds faces, not how they were made. This crate makes a body
again as sketches, features and named parameters, as combustor parts and
other turned bodies allow: liners with their hole rows, domes, deflectors,
swirlers with radial or axial vanes, vaned diffusers, casings and turning
ducts, full round or a sector.

It runs in a document (`make_parametric` and `import_parametric`,
`core/ffi/src/parametric.rs`), and as the program `mitcad-recognize`, a
client of `mitcad-cli mcp` that needs no command of the MitCad it drives:

```text
mitcad-recognize combustor.step --out combustor.mitcad --report report.json
```

## How a body is read

Nothing is guessed from a shape's look: every step is a volume measured
with trial features that are undone again.

1. **Axes** (`turned.rs`, `convert/`): the axis most of the turned area
   of all bodies is about is the engine's; each body tries it, then its own.
2. **Roundings** that are not turned about the axis are taken off
   (`delete_face`; all at once, else in groups that touch) and come back
   as fillets at the end; edges that take no fillet stay sharp and are
   noted. No more are tried after 150 s.
3. **Areas** (`arrangement.rs`): the meridian curves of the faces turned
   about the axis, and the axis, part the meridian plane into areas. Each,
   turned, is all material, none, or some of both (`plan/bench.rs`, `shares`).
   Those at least half material are the turned base.
4. **Lumps**: what the base has too much (holes, slots) and what the body
   has beside it (vanes) comes apart into lumps; equal ones at one place
   along and off the axis are a row.
   The areas are measured a micrometre inside their outline and lumps that
   fail are taken with the base moved as much, since faces that lie on each
   other make booleans fail.
5. **Tools**: a lump's own faces tell the feature: cylinders are round
   holes, faces about one other axis a turned opening, walls along one
   direction an extruded vane or slot. A tool counts when it makes the lump
   within 1 % of its volume and touches nothing else (a turned one within
   half: what it misses is a lump of its own). Vanes whose ends lie on
   turned faces are extruded longer and kept to the ring between them.
6. **Building** (`build/`): the base is a dimensioned sketch revolved,
   rows are one feature and a circular pattern, a sector is cut last from
   the whole ring, so that a count or the sector's angle can be changed.
7. **Check** (`convert/`): the material in only one of the two bodies.
   What is left over is kept as plain solids, joined or cut, and listed;
   a body whose features differ by more than 1 % stays as imported, with
   the reason.

Equal bodies round the engine's axis are made once and patterned.

## Where the code is

| module | what |
|---|---|
| `geom.rs`, `arrangement.rs`, `curves.rs`, `turned.rs` | geometry without a document: surfaces, curves in a plane and the areas they part it into, free curves, meridians and roundings |
| `lab.rs` | the document: commands, queries, trial features that are undone, volumes, sections of bodies (`Lab::section`), the times of the phases (`Lab::phase`) |
| `plan/` | what a body is made of: `base.rs` (the kinds of base), `bench.rs` (how far a trial tool is from making a lump), `lumps.rs` (lumps and their rows), `rows.rs` (where a row's tools are), `dressup_off.rs` (roundings taken off first), `profile.rs` (sketch planes and profiles), `mod.rs` (the plan about one axis) |
| `tools/` | one file per kind of tool (`hole.rs`, `prism.rs`, `turned.rs`): its struct, its recogniser, its trial body and its builder; `mod.rs` has the `ToolKind` and `Recogniser` traits and the list `RECOGNISERS` |
| `build/` | the features: `mod.rs` (parameters, planes, the base, the sector), `sketch.rs` (dimensioned sketches), `places.rs` (seeds, patterns and the boolean of a row) |
| `convert/` | the whole design: `mod.rs` (axes, equal bodies, the check), `dressup.rs` (fillets), `loose.rs` (plain leftovers), `names.rs`, `report.rs` |
| `corpus/` | synthetic test parts with ground truth and the harness that grades the converter on them (its `README.md`) |

A new kind of tool is a file in `tools/` with a struct that implements
`ToolKind` and a recogniser, and three lines in `tools/mod.rs`.

## Names

Parameters are `<body>_<row>_<value>`: `Liner_Outer_Hole2_D`, `…_N`,
`…_X`, `…_Angle`. The body's name is the file's; a body without one is
named after its form (Liner, Swirler, Diffuser, Deflector, …). In a
sketch `…_X1`, `…_R1` and so on are its distances along and off the axis;
equal ones share a parameter.

## Fillets, chamfers and turned outlines

- **Roundings** are taken off first (`plan/dressup_off.rs`): all at once,
  else the equal clusters round the axis together, else cluster by
  cluster, within 40 s. The healed body tells the edges that stand where
  they were: an edge the body had not before, between two walls that both
  touched a face that was taken off. The fillets go on those edges
  (`convert/dressup.rs`), one feature and one parameter `…_Fillet<n>` for
  a radius, and a fillet is kept only where its faces lie where the
  roundings were. Edges are named without the pieces of their walls
  (`#k`), so a fillet finds them again when a count changes.
- A boss' **foot fillet** is made on the seed, as `<row>_Fillet`, and goes
  into the row's pattern with it (`build/sketch.rs`, `seed_fillets`); the
  base's faces close on themselves at an angle no rounding lies at.
- A radius the faces do not tell (a rounding on a saddle edge) is fitted
  to the volume, as a fillet and, where that leaves a difference, as a
  **chamfer** of equal distances (`…_Chamfer<n>`); the one that leaves
  less of a difference stays. Chamfers square to the axis of a turned
  outline or of a hole are lines of its sketch and never taken off.
- A **full round** (a vane's or slot's end, an arc between two parallel
  lines) is no rounding: it is an arc of the outline, placed by one
  distance `…_End_R`.
- A **boss that runs on through the wall** it stands on is clipped where
  the body has nothing all round the axis: the areas of the base's
  meridian plane the body is not in, measured, are cut off the boss
  before the row joins it (`… end`, its lines at the base's own values).
- A tool **tilted** in a plane through the body's axis has its axis as a
  line of its sketch, through `…_X`, `…_R` at `…_Cant` to the body's
  axis; its profile is dimensioned from that line.
- In a **turned outline** small steps that repeat from one place to the
  next are one value: `…_W<n>` along the axis (equal grooves, the pieces
  of a row of teeth), `…_T<n>` off it (a sheet's or a ring's thickness).
  Arcs of one radius share `…_Round<n>`. A step as large as a quarter of
  what the outline spans is a place of its own.
- The time the fillets of a body may take (150 s) is
  `set_fillet_seconds`, or `MITCAD_RECOGNIZE_FILLET_SECONDS`.

Not made: fillets of a radius that changes along the edge, a weld bead
(a rounding that adds material where a concave fillet would take none: it
stays one plain solid), a blend that swallowed a face (the face is not in
the file; what the arc of an outline replaces is found, the rest is
not), teeth or rings as a count (they are steps of one sketch).

## What it does not make

- Free-form walls (twisted or aerofoil vanes) and bodies without a turned
  base (brackets) stay plain solids. A spline in a turned outline or in a
  vane's section is carried as it is, without dimensions.
- Relations the file does not tell: a wall thickness is two radii, not one
  value.
