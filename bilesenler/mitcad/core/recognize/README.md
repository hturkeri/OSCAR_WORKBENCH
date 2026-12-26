<!-- SPDX-License-Identifier: MIT -->
# mitcad-recognize: imported bodies to parametric features

A STEP file holds faces, not how they were made. This crate makes a body
again as sketches, features and named parameters, as combustor parts
allow: liners with their hole rows and fields, domes, deflectors, swirlers
with radial, axial, helical or aerofoil vanes, vaned diffusers, casings
with bosses and flanges, turning ducts, full round or a sector; and the
parts beside them that turn about no axis: brackets, clips, plates and
bent tubes.

It runs in a document (`make_parametric` and `import_parametric`,
`core/ffi/src/parametric.rs`), and as the program `mitcad-recognize`, a
client of `mitcad-cli mcp` that needs no command of the MitCad it drives:

```text
mitcad-recognize combustor.step --out combustor.mitcad --report report.json
```

## How a body is read

Nothing is guessed from a shape's look: every step is a volume measured
with trial features that are undone again.

1. **Axes and directions** (`turned.rs`, `convert/`, `plan/base.rs`): the
   axis most of the turned area of all bodies is about is the engine's;
   each body tries it, then its own. A body little of which turns about an
   axis and most of whose area runs along or lies across a direction is
   tried as a profile pushed along that direction first ("Bases and
   prisms").
2. **Roundings, chamfers and beads** that are not turned about the axis
   are taken off (`delete_face`) and come back as fillets, chamfers and
   pipes at the end ("Fillets, chamfers and turned outlines").
3. **Areas** (`arrangement.rs`): the meridian curves of the faces turned
   about the axis, and the axis, part the meridian plane into areas (for a
   pushed base: the walls along the direction part the plane across it).
   Each, turned or pushed, is all material, none, or some of both
   (`plan/bench.rs`, `shares`). Those at least half material are the base.
   The limits 0.5, 0 and 1 are tried; one that fills the same areas as
   another is left out.
4. **Lumps** (`plan/lumps.rs`): what the base has too much (holes, slots)
   and what the body has beside it (vanes, bosses) comes apart into lumps;
   equal ones at one place along and off the axis are a row. The areas are
   measured a micrometre inside their outline and lumps that fail are
   taken with the base moved as much, since faces that lie on each other
   make booleans fail. Which lumps are read is told under "Speed and
   budgets".
5. **Tools** (`tools/`): a lump's own faces tell the feature. The
   recognisers are asked in this order and the first that makes the lump
   is taken (`RECOGNISERS`): round and slanted holes, stepped bores and
   pins, turned openings and bosses, prisms (vanes, slots, pads; their
   profile from the lump's faces or from a cut of it), free forms last
   (section, helix, loft, stored solid). A tool counts when it makes the
   lump within 1 % of its volume and touches nothing else (a turned one
   within half: what it misses is a lump of its own). A lump no tool
   makes alone is tried as a prism that holds it and more
   (`plan/refine.rs`).
6. **Rows** (`plan/rows.rs`): rows that belong together become one: a
   field of rings, rings round seats, a grid ("Holes and placements").
7. **Building** (`build/`): the base is a dimensioned sketch revolved or
   extruded, a row is one seed and a pattern, a sector is cut last from
   the whole ring, so that a count or the sector's angle can be changed.
8. **Fillets, chamfers and beads** (`convert/dressup.rs`) on the edges
   that stand where the roundings, chamfers and beads were.
9. **Check** (`convert/`): the material in only one of the two bodies.
   What is left over is kept as plain solids, joined or cut, and listed;
   a body whose features differ by more than 1 % stays as imported, with
   the reason.

A body no base explains whose faces are a chain of cylinders and bends is
made as a tube (`tools/tube.rs`), taken when the pipe measures as the
body. Equal bodies round the engine's axis are made once and patterned.
A body is read once.

How far a feature is parametric is its **tier** in the report: `exact`
(drawn, every value named), `section` (the profile is a cut of the lump,
held as drawn; counts, angles, heights, pitches are values),
`undimensioned` (a sketch the solver took no dimensions for),
`approximate` (a loft through sections, near the lump), `frozen` (a stored
solid; only its count and angle are values).

## Where the code is

| module | what |
|---|---|
| `geom.rs`, `arrangement.rs`, `curves.rs`, `turned.rs` | geometry without a document: surfaces, curves in a plane and the areas they part it into, free curves (chord, thickness, loops), meridians and roundings |
| `lab.rs` | the document: commands, queries, trial features that are undone, volumes, sections of bodies (`Lab::section`), the times of the phases (`Lab::phase`), the time a body may take, progress and cancel |
| `plan/` | what a body is made of: `base.rs` (`Base::Turned`, `Base::Extruded`, directions), `bench.rs` (how far a trial tool is from making a lump), `lumps.rs` (lumps, which are read, their rows), `refine.rs` (tools that make more than their lump, mirrored lumps), `rows.rs` (`Places`: where a row's tools are), `dressup_off.rs` (roundings taken off first), `profile.rs` (sketch planes and profiles), `mod.rs` (the plan about one axis or along one direction) |
| `tools/` | one file per kind of tool: `hole.rs`, `bore.rs`, `turned.rs`, `prism.rs`, `freeform.rs` with `sweep.rs`, `helix.rs`, `loft.rs`, `frozen.rs`, and `tube.rs` (a whole body); each has its struct, its recogniser, its trial body and its builder; `mod.rs` has the `ToolKind` and `Recogniser` traits and the list `RECOGNISERS` |
| `build/` | the features: `mod.rs` (parameters, planes, the base, the sector), `sketch.rs` (dimensioned sketches, outlines), `places.rs` (seeds, patterns and the boolean of a row) |
| `convert/` | the whole design: `mod.rs` (the bodies in turn, their time, `best_plan`, equal bodies, the check), `ahead.rs` (plans made side by side), `dressup.rs` (fillets and chamfers), `loose.rs` (plain leftovers), `names.rs`, `report.rs` |
| `corpus/` | synthetic test parts with ground truth and the harness that grades the converter on them (its `README.md`, `BASELINE.md`, `RESULTS.md`) |

A new kind of tool is a file in `tools/` with a struct that implements
`ToolKind` and a recogniser, and three lines in `tools/mod.rs`; its place
in `RECOGNISERS` is its turn.

## Names

Parameters are `<body>_<row>_<value>`: `Liner_Outer_Hole2_D`, `…_N`,
`…_X`, `…_Angle`. The body's name is the file's; a body without one is
named after its form (Liner, Swirler, Diffuser, Deflector, …). In a
sketch `…_X1`, `…_R1` and so on are its distances along and off the axis;
equal ones share a parameter.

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

## Fillets, chamfers and turned outlines

- **Roundings** are taken off first (`plan/dressup_off.rs`): all at once,
  else the equal clusters round the axis together, else cluster by
  cluster, within 40 s. The healed body tells the edges that stand where
  they were: an edge the body had not before, between two walls that both
  touched a face that was taken off. The fillets go on those edges
  (`convert/dressup.rs`), one feature and one parameter `…_Fillet<n>` for
  a radius, and a fillet is kept only where its faces lie where the
  roundings were: their box holds that of the roundings and of those of
  their size that hung on them without an edge of their own (where the
  file's fillet ran on over a neighbour), and lies within that of the
  roundings and of all that hung on them (corners, run-outs). What
  hangs together with roundings that stay sharp stays sharp with them,
  so the plain solid holds the whole of it and not a sliver beside a
  fillet.
  Edges are named without the pieces of their walls (`#k`), so a fillet
  finds them again when a count changes. An edge that only grew at its
  end when the roundings went (a sector's side), or that reaches more
  than four radii past them, is no edge of theirs.
- A fillet or chamfer **the kernel itself warns of** (one that hangs past
  the face beside it) is undone and its roundings are kept as plain
  solids, with the warning as the reason: a feature with a warning is no
  sound design. MitCad's fillet of a boss' foot that runs over the arc
  of a flange is such a one (the casing of `assy_reverse_flow_*`).
- A **ring about the axis that a rounding ran over** (the arc of a
  flange a boss' foot fillet crosses) is an arc of the turned outline:
  where most of each such ring is there, the other roundings are taken
  off first, and the rings stay where the body heals and each then goes
  all the way round (or from one side of a sector to the other), and
  where the fillets that ran over them come back: of each kind of
  rounding that touches a ring one is taken off alone, and a fillet on
  the edge that then stands there must give the volume back without a
  warning. Else all go as before.
- The **seed's dress-ups**: a boss' foot fillet and the roundings and
  chamfers of an extruded row's edges are made on the seed, as
  `<row>_Fillet`, `<row>_Chamfer` (`_Chamfer_D2`), and go into the row's
  pattern with it (`build/sketch.rs`, `seed_fillets`), so a new place
  has them too; only where the pattern takes them, else they are made at
  the end on all places. The base's faces close on themselves at an
  angle no rounding lies at.
- **Chamfers** (`bevels_off`): a narrow flat strip or a piece of a cone
  between two walls, with two long edges and short ends, that is neither
  square nor level to a flat neighbour nor tangent to a round one, is
  taken off alone, the narrowest kind first. It is a chamfer where the
  body heals and a chamfer of the edge that stands there, with the
  distances its rims ran beside that edge, gives the volume back (within
  a hundredth of what the strip took). It comes back as a chamfer
  feature `…_Chamfer<n>` of one distance, or of two (`…_D2`) with the
  face the first lies on. Chamfers square to the axis of a turned
  outline or of a hole (full rings) are lines of its sketch and never
  taken off.
- A **radius that changes along the edge** (`varied_off`): a free-form
  strip that ends in two arcs of unlike radii is taken off alone and is
  a variable fillet where a fillet from the one radius to the other on
  the edge that stands there gives the volume and both end arcs back
  (centre and radius; this tells which end is which). Its radii are
  `…_Fillet<n>_R0` and `_R1`.
- A **bead along an edge** (a weld seam, `beads_off`): free-form strips
  that hang together at arcs of one radius whose centres lie on both
  their walls (a fillet's lie the radius off them) are taken off alone;
  they are a bead where a round pipe of that radius along the edge that
  stands there gives the volume back. It comes back as a pipe along the
  body's edge, its diameter `…_Bead<n>_D`.
- A radius the faces do not tell (a rounding on a saddle edge) is fitted
  to the volume, as a fillet and, where that leaves a difference, as a
  chamfer of equal distances; the one that leaves less of a difference
  stays.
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
free-form lump stays a plain leftover (a bead along an edge is a pipe:
"Fillets, chamfers and turned outlines").

A body without a turned base whose faces are cylinders and tori of one
radius (`tools/tube.rs`) is a pipe along a 3D sketch of legs with
rounded corners: diameter, wall thickness and bend radius are
parameters, the corners are held where they are.

## Speed and budgets

Where the time goes is measured, not guessed: `Lab::phase` sums wall
clock, calls and the time in them per phase (`plan` with `plan.roundings`,
`plan.shares`, `plan.lumps`, `plan.tools`; `build`, `loose`, `fillets`,
`check`, `retire`), the report has them per body, and
`MITCAD_RECOGNIZE_TRACE=1` prints them and every call
(`corpus/trace_times.py` sums a trace by kind of call).

- **Plain leftovers** (`convert/loose.rs`) of a kind go into few features:
  one alone, then twice as many each time while one boolean of several is
  no slower than one each (it mostly is many times faster, and once in a
  while many times slower), one by one where several fail. Every later
  recompute of the design gains as much, the delete of the imported bodies
  first of all.
- **A base tried once**: the limits 0.5, 0 and 1 of `plan_inner` often
  fill the same areas; an attempt that would repeat one is left out.
- **Lumps** are grouped by volume, area, place and number of faces before
  their shapes are read; the first of equal ones is read and traced
  (`plan/lumps.rs`, `read`), since only it is asked for its tools. The
  others are read only where equal lumps can differ: in a sector (a plane
  may have cut one: `Lump::cut`, a group of its own), and in a group whose
  first is not its own mirror image in the plane through the axis and its
  centre (`refine::own_mirror`): there the others may be mirrored, and the
  first of each kind is traced. Elsewhere they have an empty `shape` and
  count as turns of the first.
- **The imported bodies** are deleted with their feature, which computes
  the design again; when the time left is shorter than that took, they are
  removed by a feature at the end instead (`imported` in the report).

There is one clock. Without a time (`Options::seconds` 0, the default
of the program and of the corpus harness) only two fixed limits hold,
each for kernel calls that can take minutes: taking roundings off group
by group ends 40 s after the first try, and no further fillet is begun
after 150 s (`set_fillet_seconds`, `MITCAD_RECOGNIZE_FILLET_SECONDS`).
With a time for the conversion (`Options::seconds`) or for one body
(`body_seconds`) a body gets its share of what is left, by its faces, and
both limits end sooner when that share is used up.

- After 0.6 of a body's time no new work is begun: no further axis or
  limit, no further lump (those not looked at stay plain solids), no
  further trial variant or fillet. The rest of the time ends the body:
  its features, the check, the leftovers. A body without a plan by then
  stays as imported; so do the bodies after the conversion's time.
- `Cad::limit` tells the document how long the next command may take:
  what is left of the body's time, at least a grace of a tenth of it (5 to
  30 s) so that the body can be ended. In a document of this process the
  command is given up then (`core/ffi/src/parametric.rs`: a monitor with
  that deadline); the MCP server cannot stop a call, it is started with
  `MITCAD_KERNEL_TIME_LIMIT` (a body's time, else an eighth of the
  conversion's) instead, which bounds
  the kernel calls that may not return (fillets, `delete_face`). An undo
  is never limited. So a conversion ends within its time plus what a few
  last commands take; it is not cut off at the second.
- `Options::progress` is told the body, its number and the phase at every
  change and twice a second, and stops the conversion by answering
  `false`: everything is undone and `convert` fails with `CANCELLED`.
- The report says what the time cost: `budget` and `out_of_time` per
  body, a fallback "N lumps not looked at", dress-ups `not_tried`, the
  `reason` of a body that stays as imported.

Bodies can be planned side by side (`plan_ahead`, `convert_planned`): a
plan is read with trials that are all undone, so other documents of the
same design plan while one builds. `mitcad-recognize --jobs n` starts n
servers on the imported file, `import_parametric` with `jobs` imports the
file into n documents; `make_parametric` in an open design plans alone.
It gains only for files of several bodies and with free processors: each
server keeps about 1.6 busy.

## The report

`Report` (JSON, `--report`, the `report` of the model commands), version 2.
Fields are only added.

| field | what |
|---|---|
| `version` | 2 |
| `parameters` | user parameters of the design after the conversion |
| `seconds`, `budget` | what the conversion took and was given (0: no limit) |
| `jobs` | documents that planned side by side (1: none beside) |
| `imported` | the converted imported bodies: `deleted`, `removed` (a feature at the end takes them out), `kept` |
| `phases[]` | `name`, `seconds`, `calls`, `cad_seconds` of what was done for all bodies (`read`, `retire`) |
| `bodies[]` | one per body, equal bodies once: |
| … `source`, `source_name`, `body`, `name` | the imported body and the new one |
| … `result`, `reason` | `parametric`, `mixed` (plain solids, or a difference above 1e-4), `plain` (stays as imported, with the reason) |
| … `copies` | how many equal bodies it stands for |
| … `base` | `turned`, `extruded`, `path` (a tube), or `none` |
| … `features[]` | `name`, `kind`, `count`, `diameter`, `tier` (`exact`, `section`, `undimensioned`, `approximate`, `frozen`), `parameters`, `features` (kinds in timeline order), `miss` (the trial's), `verified` (`trial`, `body`) |
| … `fallbacks[]` | `what`, `to` (`plain solid`, `left out`, `undimensioned`), `why` |
| … `dressups[]` | `kind`, `size`, `made`, `left`, `not_tried`, `reason` |
| … `loose[]` | plain solids: `kind` (`added`, `removed`), `center`, `volume` |
| … `notes[]` | what was tried and left |
| … `volume`, `made_volume`, `area`, `made_area`, `difference` | of the imported and the new body; the material in only one of them over the body's volume |
| … `parametric_share` | 1 less the plain solids' share of the volume |
| … `seconds`, `phases[]` | what the body took, and where |
| … `budget`, `out_of_time` | the seconds it was given (0: no limit) and whether new work was stopped for them |

`Report::text` is the same to read: a line for all (bodies by result,
parameters, features, plain solids, seconds), then per body its result,
volumes, difference and seconds, each feature with its tier, what fell
back and why, the plain solids (four of a kind, the rest summed), the
notes, and the time that was not enough.

## What it does not make

Each of these is a result that is told in the report (a plain solid, a
tier, a note), never a silent loss: the check measures every body.

- **Chamfers of full rings as chamfer features**: a chamfer square to
  the axis, or on a hole's rim, is a line of the turned outline or of the
  hole's sketch, with its own values there. A chamfer strip the body
  does not heal without stays in a plain solid.
- **Fillets the kernel does not make as the file has them**: a foot
  fillet that runs over another rounding's arc and on up the wall behind
  it (the 2 mm fillet of the casing's boss in `assy_reverse_flow_*`,
  which climbs the 2.5 mm arc of the flange and fills the gap between
  boss and flange) comes out of MitCad's kernel with a warning and
  another volume, or only at the boss' foot; it is refused ("the fillet
  is not where the rounding was") and stays, with the arc, one plain
  solid. Roundings on a lump no feature was found for stay in that
  lump's plain solid ("no edge found"). A fillet whose radius changes
  other than evenly from one end to the other; a bead that is not round
  or not centred on its edge; a blend that swallowed a face (the face is
  not in the file).
- **Dress-ups in the pattern of every row**: a row whose seed is a body
  of its own (clipped at a wall), or whose pattern the kernel does not
  make with the fillet in it (the vanes of `fillet_vane_roots`), has its
  fillets made at the end on all places; a new place then has none.
- **Counted motifs inside one sketch**: labyrinth teeth, rings and the
  waves of a corrugated strip are steps of one outline with shared values
  (`_W<n>`, `_T<n>`), not a count N; rows on a pushed base are single
  seeds, not linear patterns.
- **Free-form walls as driven values**: a section's splines are fixed
  points; chord and thickness are measured and told, not driven. A
  twisted aerofoil vane is a loft only within 5e-5 of the body (tier
  `approximate`), else a stored solid (tier `frozen`). Free forms are
  read only on a turned base. A single free-form lump stays plain.
- **Several bores that meet in one lump** (cross-drilled passages), a slot
  that ends in a stop hole, and several holes for one lump where they
  make less than 0.99 of it.
- **A prism between two walls it does not end squarely on** where no
  meridian area lies between them (a leaned strut between two cones needs
  an extrude up to the walls); a `_Lean` for a direction neither along
  nor square to the axis (such a prism is built on a fixed plane).
- **Sketches the solver takes no dimensions for** (some turning ducts and
  aerofoil sections; tier `undimensioned`).
- **Relations the file does not tell**: a wall thickness is two radii
  unless the outline repeats it; nothing is made symmetric because it
  looks so.
- **Large assemblies within five minutes**: a casing or liner of some
  hundred faces takes minutes of booleans; with a time it ends as far as
  it came (`corpus/RESULTS.md`).
- A count edited in a sector can rebuild without moving the volume (the
  new place lies outside the sector).
