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
## Free-form vanes and tubes

A lump with a free-form face that sits in a row (`tools/freeform.rs`) is
tried in this order; the first whose body is the lump's (volume, area
and centre within 1e-3, or what the bench leaves) is taken.

| tier | made as | parameters | file |
|---|---|---|---|
| section | the lump's cross-section, held as drawn, extruded along the axis, a radius or its own direction and cut to the passage | count, angle, position, height, stagger about the stacking line, lean | `sweep.rs` |
| section | the meridian section swept as a helix | count, angle, pitch, turn | `helix.rs` |
| approximate | a loft through sections along the radius, only where it is within 5e-5 of the body | count, angle, the stations' radii (chord and stagger of each in the comments) | `loft.rs` |
| frozen | the lump's own solid stored once and patterned: the count is a parameter, the shape is not | count, angle | `frozen.rs` |

The report's `tier` of a feature says which. The section's splines are
fixed points, not dimensions: chord and thickness are measured
(`curves::chord`, `curves::thickness`) and told, not driven. A single
free-form lump (a weld bead) stays a plain leftover.

A body without a turned base whose faces are cylinders and tori of one
radius (`tools/tube.rs`) is a pipe along a 3D sketch of legs with
rounded corners: diameter, wall thickness and bend radius are
parameters, the corners are held where they are.

## What it does not make

- Free-form walls (twisted or aerofoil vanes) and bodies without a turned
  base (brackets) stay plain solids. A spline in a turned outline or in a
  vane's section is carried as it is, without dimensions.
- Relations the file does not tell: a wall thickness is two radii, not one
  value.

## Bases and prisms

- **A base that is not turned.** A body little of which turns about an
  axis is tried as a profile pushed along a direction (`Base::Extruded`,
  `plan/base.rs`). The directions come from measured area
  (`base::directions`: for each plane normal and cylinder axis, the share
  of the body's area that is an end across it or a wall along it); the
  profile is what the walls along the direction enclose, each area kept by
  the share of material a trial extrude of it finds. The best plan over
  the turned axes and up to three directions wins (`convert::best_plan`).
  It builds as a fixed plane, a dimensioned outline and an extrude by
  `<Body>_H`; holes, pockets and pads on it are lumps as on a turned base.
- **A prism's profile.** First from the lump's own faces seen along the
  direction they share, or across the two flat sides of a plate; where
  that makes no tool, from what a plane across a direction cuts of the
  lump (`prism_of_section`): the cut must be the same at three places
  along it. An ellipse is one sketch entity with two radii, two walls and
  two half circles are a slot with `_W` and `_L`.
- **A tool that makes more than its lump** (`plan/refine.rs`). A lump that
  adds and has no tool is tried as the outline its walls enclose, pushed as
  far as the lump goes; a tool kept although it missed some of its lump is
  looked at again. Where all of the lump is in the tool and less than half
  of the tool is beside the body, the tool is joined to the base before the
  lumps the base has too much are read, so a flange's bolt holes or a
  boss's bore get rows of their own. Faces of such lumps that lie on the
  tool are explained like faces on the base.
- **Equal lumps that are no turn of one another** (mirrored, as the two
  flanges of a half casing) are sorted apart (`refine::kinds`): equal
  volume, area and distance from the axis is not yet a row.
- **Equal bodies** at unequal pitch are one pattern for each run of equal
  pitch (`<Body>_Count1`, `<Body>_Angle2`, …); every copy is measured
  against the imported body at its place, and where one is not it the
  others are converted one by one. Bodies with parallel axes and no common
  one in the file (bolts without their flange) are taken about the line
  through the middle of their places.
- Not made: a prism between two walls it does not end squarely on, where
  no meridian area lies between them (a leaned strut between two cones
  needs an extrude up to the walls); a `_Lean` value for a direction that
  is neither along nor square to the axis (such a prism is built on a
  fixed plane).
## Holes and placements

- A straight hole (`tools/hole.rs`) reaches past each wall by its rim's
  run along the line, measured where the line crosses the wall's faces.
  One that leans in a turned wall has `_Incline` (to the wall's tangent
  along the axis) and `_Swing` (round the wall's normal, a compound angle)
  as its parameters; `_Tilt` and `_Offset` follow from them.
- A stepped bore (`tools/bore.rs`) is one feature: counterbore or spot
  face (`_CBore_D`, `_CBore_H`), countersink (`_CSink_D`, `_CSink_Angle`),
  counterdrill, a conical exit (`_Fan_Angle`, `_Fan_L`), a blind end
  (`_Depth`, `_Tip_Angle`) and a round pin (`_D`, `_H`). Along the axis
  from a flat face it is MitCad's `hole`, where that takes away the
  measured volume; else a revolve cut about the bore's own line, every
  point of its outline dimensioned.
- Where a row's tools are (`plan/rows.rs`, built in `build/places.rs`):
  - `Ring`: round the axis. A full turn is one circular pattern, a missing
    place a suppressed element; equal steps over a part of the turn have
    `_Pitch_Angle`; a place of its own is a seed of its own.
  - `Field`: three or more equal rings at one pitch along the axis are one
    row: `_N` round, `_Row_N` along, `_Pitch`, and `_Stagger` (the part of
    a step each second ring is turned by). Places left out are skipped
    copies.
  - `Around`: rings round seats that are themselves round the axis, a
    pattern of a pattern: `_Ring_N` in a ring, `_N` seats.
  - `Grid`: places on a lattice across the axis: `_Pitch1`, `_Pitch2`,
    and `_N1`, `_N2` where no place of the lattice is missing.
- A lump cut by a sector plane keeps its angle from its tool, not from its
  centre, so half holes at a sector's sides stay in their row.
- Not made: several bores that meet in one lump (cross-drilled passages),
  a slot that ends in a stop hole, and the check of through holes put off
  to the end (each tool is still measured by a trial).
