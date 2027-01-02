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
   (section, helix, loft, stored solid), and after them the lump as a
   body of its own (a turned group, "Bases and prisms"). A tool counts when it makes the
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
body; one that is a single free-form solid whose sections are alike (a
blade) as a loft through them (`loft::solid`). Equal bodies round the engine's axis are made once and patterned.
A body is read once.

How far a feature is parametric is its **tier** in the report: `exact`
(drawn, every value named), `section` (the profile is a cut of the lump
or a curve of the file's own surface, its shape held as drawn; counts,
angles, heights, pitches, and chord, thickness, stagger and twist are
values; its bound is in "Free-form vanes and tubes"),
`undimensioned` (a sketch the solver took no dimensions for),
`approximate` (a loft through sections, near the lump), `frozen` (a stored
solid; only its count and angle are values).

## Where the code is

| module | what |
|---|---|
| `geom.rs`, `arrangement.rs`, `curves.rs`, `turned.rs` | geometry without a document: surfaces, curves in a plane and the areas they part it into, free curves (chord, thickness, loops), meridians and roundings |
| `surfaces.rs` | the B-spline surfaces of a body read from its BRep text, where its faces are: points, curves across a surface (`Patch::iso`), how far a point is from it (`Patch::distance`) |
| `lab.rs` | the document: commands, queries, trial features that are undone, volumes, sections of bodies (`Lab::section`), the times of the phases (`Lab::phase`), the time a body may take, progress and cancel |
| `plan/` | what a body is made of: `motif.rs` (what repeats in an outline: bumps at one pitch, the cells of a band; no document), `base.rs` (`Base::Turned`, `Base::Extruded`, directions), `bench.rs` (how far a trial tool is from making a lump), `lumps.rs` (lumps, which are read, their rows), `refine.rs` (tools that make more than their lump, mirrored lumps), `rows.rs` (`Places`: where a row's tools are), `dressup_off.rs` (roundings taken off first), `profile.rs` (sketch planes and profiles), `mod.rs` (the plan about one axis or along one direction) |
| `tools/` | one file per kind of tool: `hole.rs`, `bore.rs`, `turned.rs`, `prism.rs`, `freeform.rs` with `sweep.rs`, `helix.rs`, `loft.rs`, `frozen.rs` (and `skin.rs`: the sections a body's surfaces are a stack of; `placed.rs`: a body made along the model's axes, scaled and moved to its place), `group.rs` (a lump that is a body of its own), and `tube.rs` (a whole body); each has its struct, its recogniser, its trial body and its builder; `mod.rs` has the `ToolKind` and `Recogniser` traits and the list `RECOGNISERS` |
| `build/` | the features: `mod.rs` (parameters, planes, the base, the sector), `sketch.rs` (dimensioned sketches, outlines), `places.rs` (seeds, patterns and the boolean of a row), `motif.rs` (a counted motif as its own feature and pattern) |
| `convert/` | the whole design: `mod.rs` (the bodies in turn, their time, `best_plan`, equal bodies, the check), `ahead.rs` (plans made side by side), `dressup.rs` (fillets and chamfers), `loose.rs` (plain leftovers), `names.rs`, `report.rs` |
| `corpus/` | synthetic test parts with ground truth and the harness that grades the converter on them (its `README.md`, `BASELINE.md`, `RESULTS.md`) |

A new kind of tool is a file in `tools/` with a struct that implements
`ToolKind` and a recogniser, and three lines in `tools/mod.rs`; its place
in `RECOGNISERS` is its turn.

## Names

Parameters are `<body>_<row>_<value>`: `Liner_Outer_Hole2_D`, `…_N`,
`…_X`, `…_Angle`. The body's name is the one it has in the file. A body
without one (`Solid1`, `Body2`: what systems call bodies on their own)
that is the file's only body is named after the file where that is a
name (`Options::file`: `rig_duct.stp` gives `rig_duct`); else it
is named after its form (Liner, Swirler, Diffuser, Deflector, …). In a
sketch `…_X1`, `…_R1` and so on are its distances along and off the axis;
equal ones share a parameter.

A row is named after what it is made as, with one exception that is
measured (`convert/names.rs`, `jet`): a round pin (a hole tool that adds)
on a turned base whose two ends both lie in the base's material, with a
stretch of its line between them that lies in none, joins two regions of
the body across a gap. A solid part has no reason for round bars between
two walls at a hole's places; a flow volume has one, the fluid in a hole
of the wall between two passages. Such a row is `…_Jet<n>` with `_D`,
`_N`, `_X`, `_Angle`, and its kind in the report is "jet (a hole of the
wall, as fluid)". A pin that stands on one wall stays `…_Pin<n>`. The
rule is wrong for a solid part with round spokes between two rings: they
are named jets. Nothing but the name follows from it.

## Bases and prisms


- **A base that is not turned.** A body little of which turns about an
  axis is tried as a profile pushed along a direction (`Base::Extruded`,
  `plan/base.rs`). The directions come from measured area
  (`base::directions`: for each plane normal and cylinder axis, the share
  of the body's area that is an end across it or a wall along it); the
  profile is what the walls along the direction enclose, each area kept by
  the share of material a trial extrude of it finds. The best plan over
  the turned axes and up to three directions wins (`convert::best_plan`):
  among plans that explain the whole body the one whose tools cost least
  (`Plan::cost`), so an L bracket is its L with two rows of holes and not
  a plate with a vane on it. Once one direction has explained the whole
  body, another is read only as far as it can still win
  (`Lab::only_cheaper`): its reading ends when it leaves more than that
  plan or when its tools, with the rows that belong together counted as
  one (`rows::merge`), cost as much, and no lump is read as a body of
  its own. A direction is not read a second time with its roundings off
  when none came off (`plan::AS_KEPT`): it is the body that was read
  with them on. And faces that could not be taken off a document are not
  tried again on the same document (`Lab::feature`, by the state of the
  timeline and the definition; only where no time was set that could
  have ended the call): the directions across a turned axis try the
  same arcs of its outline as roundings, 33 s each on a duct with an
  injector. That part took 204 s with the three directions read in
  full, 79 s so.
  It builds as a fixed plane, a dimensioned outline and an extrude by
  `<Body>_H`; holes, pockets and pads on it are lumps as on a turned base.
- **Where a pushed base begins and ends** (`base::stretch`,
  `base::levels`). A footprint is pushed as far as the body goes, or,
  where its widest area holds most of the body without being filled
  from end to end, over a stretch of its own. That stretch was only
  looked for from one end of the body, as far as the area's share times
  the length, and taken where it was filled wholly (a plate under its
  pins). Where neither end gives one, the flat faces across the
  direction of a tenth of the area or more part the length (the places
  the body's section changes at), the area's share is measured in each
  part, and the base goes from the first part that is mostly material
  to the last, where that stretch is itself mostly material. A square
  duct that goes on as a narrower pipe and has a wall across it is then
  the duct from its first end to its last: the pipe and its cone are a
  turned boss joined on the duct's end, not a ring cut out of a base as
  long as duct and pipe together, and the wall is taken out of the duct.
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
- **A lump that is a body of its own** (`tools/group.rs`,
  `Bench::composed` in `plan/refine.rs`): the swirler passage of a flow
  volume is one lump of the sector, turned about the swirler's axis with
  the vanes missing from it; in the metal it is a ring with a row of
  slots. Such a lump is read as a body: its own axis is the line most
  of its own turned area is about (not the body's), and it is read so
  where a fifth of its own area is turned about that line, the flat
  faces square to it counted with the cylinders, cones and tori about
  it (`refine::square_to`): a plane across an axis is turned about it.
  Without them the wall between the plenum and the chamber of a test
  section, a plate with the injector in its middle, was no body of its
  own for its two large flat faces, its turned tool missed the slots,
  and the body stayed as imported. The meridian curves
  of its faces about that axis part the plane into areas; each area's
  share is the lump's part of the room the lump can be in (beside the
  base where it adds; where it takes away, the areas of the base's
  meridian plane its lumps lie in, turned in the sector); the areas at
  least half the lump's are its base, kept to that room, and what the
  lump has beside that base and lacks in it are lumps again, read by the
  same recognisers and made rows about the lump's own axis
  (`lumps_to_rows`; one level deep). It counts only with a row of two or
  more, and when the group's body is the lump: by the bench's booleans,
  or, where they fail because the group lies on the body's own faces,
  by volume, area and centre (within 1e-3; within 1e-2 where the booleans
  give no number). It is built as a body beside the base (a revolve
  about its own axis, kept to the base's areas by a revolve named
  `… ends` where it reaches past them, then its rows), joined to the base
  or cut from it as one feature of the report, `turned group`. Its
  parameters are `<Body>_Group<n>_X<i>`, `_R<i>` (its outline),
  `_Clip_X<i>`, `_Clip_R<i>` and those of its rows,
  `<Body>_Group<n>_Vane1_N`, `…_Wall_Angle`, `…_T`, `…_H`; the report
  counts the group, the rows' counts are in the parameters.
  Three things keep the group's body the lump and the check honest.
  A row that is itself turned about the body's axis and only takes away
  (an opening through the group) is no row: it is taken out of the areas
  of `… ends` in the sketch (`Group::ends`, `Profile::without`), so its
  cone or cylinder is the clip's own line. As a revolve of its own its
  values were rounded apart from the clip's, the two surfaces lay a
  millionth of a millimetre from one another, and the kernel's boolean
  of them left an edge with a tolerance of some tenths of a millimetre,
  on which the document's volume of the body and its `interference` were
  wrong. A group cut from a sector is kept to the sector's wedge
  (`… sector`, the values `Sector_Start`, `Sector_Angle` of the body's
  own sector cut) before it is patterned, else the copies reach into
  each other's sectors. And a body with a group is never taken by
  volume, area and centre alone: the check of the whole body is the
  booleans (`interference`, else `cut`, else `intersect`, which tells
  the common volume where a cut fails on a seam), and where none gives
  a number, the largest of the relative differences of volume, area and
  centre.
- **A tool kept to the areas its lump lies in** (`Profile::part`). A
  prism between turned walls is pushed past them and kept to the ring
  of areas the lumps are in (`… ends`). Where that ring is several areas
  apart (two rows of slots at two places along a group's axis) the tool
  is first tried kept to those the middles of its lump's faces lie in,
  so each row's clip is drawn of its own area alone: 5 values where the
  whole ring had 21.
- **Slivers** (`turned::sliver`). A face of less than 1e-4 of its
  lump's area is what a modeller left where two features met a hair
  apart (a free-form strip two thousandths of a millimetre wide along
  a slot's wall). It does not tell the direction a lump's faces run
  along, is no wall of a prism's outline and does not make its lump a
  free form. Each of twelve such slots was a stored solid before
  (tier `frozen`), and a section and a loft were tried on the whole
  wall first. What the tool leaves of the sliver is measured like all
  else, in the trial and in the check of the whole body.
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
  - A `Field` with one place round the axis is a linear pattern alone:
    `_Row_N`, `_Pitch` and no `_N`. Rows with one place each that differ
    only by equal steps of their offset from the axis (`side_by_side`)
    are one row with a second direction: `_N1`, `_Pitch1` along,
    `_N2`, `_Pitch2` across; one such line across is `_Row_N`, `_Pitch`.
    So the bolt holes of a split line and the holes of a plate or a
    bracket are linear patterns, never a ring of one or two.
  - A hole square to a sector's cut plane is of the cut, not of the turn:
    its row keeps only the places inside the sector, so the two halves of
    a split casing have no `_N` of 2 that means nothing.
  - Equal steps are a pattern only where they are most of the row: where
    the runs of equal steps cover no more than half of the places
    (`placed`), every place is a seed with its own `_<letter>_Angle`,
    and `_D`, `_X` are shared. A full turn with places left out stays
    one pattern with suppressed elements.
- Drillings that meet in one lump (`tools/bore.rs`, `Meetings`): the
  lump's round faces are sorted by the line they are about; each line is
  a hole or a stepped bore of its own, and they are taken where their
  union, joined and measured, makes the lump within 0.01 of it. Each has
  its own `_D`, `_Depth`, `_Tilt`.
- A lump cut by a sector plane keeps its angle from its tool, not from its
  centre, so half holes at a sector's sides stay in their row.
- **Counts in a sector** (`Builder::sector_span`, `round_count`): a body
  that is a whole share of the turn (360° over a whole number, within
  2e-6 rad) has `<Body>_Sectors` and `<Body>_Sector_Angle = 360 deg /
  <Body>_Sectors`. A row about the body's axis whose count round the
  whole ring is a multiple of the sectors then has `…_N_Sector`, how many
  the one sector holds, and `…_N = …_N_Sector * <Body>_Sectors`: one more
  in `_N_Sector` is one more feature in the sector (half holes at the
  sides counted as halves), where `_N` plus one moved all places and
  could leave the volume as it was. The first angle is written from the
  sector's start where the file shows it so: `<Body>_Sector_Start`, or
  `<Body>_Sector_Start + 0.5 * 360 deg / …_N` for a row that starts half
  a step in (a quarter or three in a staggered field); any other first
  angle stays a number. A sector that is no whole share (43°) has no
  `_Sectors`, and its rows keep their plain `_N`. A row inside a turned
  group has its own axis and keeps `_N`; the group itself has
  `…_Group<n>_N_Sector` and an explicit angle.
- **A row centred on its part** (`rows::centred`): where a row along the
  axis, or a line of holes on a plate, starts as far from one end of the
  base as it ends from the other (2e-5), the pitch is not a value of its
  own: `…_Margin` is, with `…_Span` (the base's length less two margins
  and the feature's width), and the pattern takes the span as its extent,
  so one more copy closes the others up and none leaves the part. A row
  that is not centred keeps `_Pitch`; where one more copy would lie past
  the end of the part the comment of its count says so.
- **A ring with places left out** has the row's one count: `…_N` is the
  count of the lattice, the comment names the places left out
  (suppressed elements). A single place a little off a left-out place is
  tied to it: `…_b_Angle = …_Angle + k * 360 deg / …_N + …_b_Shift`, so
  `_Shift = 0` puts it back on the lattice (`flange_unequal_missing_bolt`:
  one `_N` of 12, two places suppressed, one hole 5° off its place).
  Places at chance angles stay seeds, each with its angle.
- **Of two readings that are the same solid, the one with fewer
  features** (`rows::drillings`): an even ring of radial holes that all
  run from the outside into an open bore on the axis is the same solid as
  half as many drillings through. It is read as the drillings: `…_N` is
  how many go through (a pattern over half a turn), the hole runs from
  wall to wall. That is taken only where a drill would do it so
  (`rows::drilled`): the two walls a pass cuts are together at least as
  long as the open bore between them (the cross holes of an injector's
  stem). The holes of a thin liner across its chamber, holes that stop
  in the wall, an odd ring, or a bore that is not open between them stay
  radial holes, N of them.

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
  end when the roundings went (a sector's side, or a piece no longer
  than a rounding is wide that begins where an old edge between the same
  two walls ends: a fin's edge that ended on the fillet round the fin's
  foot), or that reaches more than four radii past them, is no edge of
  theirs; what went beside them on one of the two walls counts as theirs
  for that reach (where a fillet ran on over an arc of the outline that
  is gone as well, the two walls now meet all along both). A rounding whose face a row's own fillet has brought back
  already (a fillet's face of that radius in the rounding's box, both
  ways) is not looked for again at the end, and edges that stay sharp
  with their cluster are told once.
- A fillet or chamfer **the kernel itself warns of** (one that hangs past
  the face beside it) is undone and its roundings are kept as plain
  solids, with the warning as the reason: a feature with a warning is no
  sound design. MitCad's fillet of a boss' foot that runs over the arc
  of a flange is such a one (the casing of `assy_reverse_flow_*`): made
  after the arc, on the foot's edge, with or without the tangent chain,
  it holds 223.69 mm3 where the file's rounding holds 281.26 mm3.
- A **ring about the axis that a rounding ran over** (the arc of a
  flange a boss' foot fillet crosses) is an arc of the turned outline:
  where most of each such ring is there, the other roundings are taken
  off first, and the rings stay where the body heals and each then goes
  all the way round (or from one side of a sector to the other), and
  where the fillets that ran over them come back: of each kind of
  rounding that touches a ring one is taken off alone, and a fillet on
  the edge that then stands there must give the volume back without a
  warning. Else all go as before, and the arcs come back first:
- **Arcs of an outline that came off as roundings** (`build/sketch.rs`,
  `hull_fillets`): a rounding between two faces turned about the axis
  of the base, or of a turned group's hull, is an arc of that outline
  which another rounding ran over (a flange's arc under a boss' foot
  fillet, the arcs of a swirler's dome under the fillets where the dome
  meets the liners) and that would not heal without it. It is put back
  as a fillet `<body>_Base_Arc<n>` or `<group>_Arc<n>` on the whole
  circle of the base or the hull, between the same two walls, before
  the rows and before the group is cut from the body, and kept where its
  faces are rings of that radius about the axis and the kernel has no
  warning. The fillets that ran over the arcs then find them as the
  file has them.
- The **seed's dress-ups**: a boss' foot fillet and the roundings and
  chamfers of an extruded row's edges are made on the seed, as
  `<row>_Fillet`, `<row>_Chamfer` (`_Chamfer_D2`), and go into the row's
  pattern with it (`build/sketch.rs`, `seed_fillets`), so a new place
  has them too; only where the pattern takes them (tried on two places
  of the row before the whole row). Where it does not (the vanes of
  `fillet_vane_roots`: the kernel refuses the second place of a pattern
  of the vane with its fillet, whatever way the pattern is computed), or
  where the seed is a body of its own, the fillet is made on the seed
  after the row and repeated by a pattern of its own, `<row> fillet
  row` (`row_fillets`: the row's pattern with the fillet as its only
  object, computed `optimized`), kept where the copies change the
  volume by the seed's change times the count, within a hundredth. A
  new place then has its rounding too. The rows of a turned group round
  their own seeds the same way, inside the group, and so do the rims of
  a row of holes (24 jets with rounded rims: the fillet in the pattern
  of the hole took the kernel a hundred seconds, a pattern of the fillet
  alone under twenty). Else they are made at the end on all places. The base's faces close on themselves at an angle no
  rounding lies at; a group's hull is drawn where the faces it was read
  from do not close on themselves (`Frame::clear_of_seams`: the kernel
  cannot cut one body from another along a seam both share, and the
  lumps then came out a micrometre short of the walls they stand on).
- **Chamfers** (`bevels_off`): a narrow flat strip or a piece of a cone
  between two walls, with two long edges and short ends, that is neither
  square nor level to a flat neighbour nor tangent to a round one, is
  taken off alone, the narrowest kind first. A piece of a cone that goes
  on in a face which does not come off with it is a wall cut in pieces
  (a dome's cone between the root fillets of its vanes), no chamfer: a
  body healed over such a piece had a film in it. It is a chamfer where the
  body heals and a chamfer of the edge that stands there, with the
  distances its rims ran beside that edge, gives the volume back (within
  a hundredth of what the strip took). It comes back as a chamfer
  feature `…_Chamfer<n>` of one distance, or of two (`…_D2`) with the
  face the first lies on. Chamfers square to the axis of a turned
  outline or of a hole (full rings) are lines of its sketch and never
  taken off. A flat strip square or level to a round wall at its edge,
  or between two walls whose normals there are parallel (the side of a
  slot, the end of a slit), is no chamfer and costs no `delete_face`
  (`turned::chamfers`, `normal_on`).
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
- A **counted motif** (`plan/motif.rs`, `build/motif.rs`): where a turned
  outline leaves a level line and comes back to it with the same run of
  segments twice or more at one pitch, the
  outline without them is the base and the one bump is a revolve of its
  own (join for teeth and ribs, cut for grooves) with a linear pattern
  along the axis: `…_Tooth_N`, `…_Tooth_Pitch`, `…_Tooth_X`, `_W`,
  `_Tip_W`, `_H` (`…_Rib_…` for a square bump, `…_Groove_…` with
  `_Depth`). It stays only where the body made so has the volume of the
  plain outline's, shares all of it with that body (1e-7 of it) and its
  sketches are fully held; else all of it is undone and the outline is
  made as before. `MITCAD_RECOGNIZE_NO_MOTIFS` turns it off.
- **Stacked rings** (`motif::stack`, `Builder::rings`): three or more
  rings of one thickness, each a step along the axis and a step outward
  from the one before and joined to it by a web, the last of a length of
  its own. A ring moved outward is no turn of the same sketch, so no
  pattern of a revolve makes them. Their sections are made as a slab
  1 mm thick in the meridian plane instead: the first ring, the one
  after it with a linear pattern along the slant (`…_Ring_N - 2`,
  spacing the root of `…_Ring_Step_X` and `…_Ring_Step_R` squared), the
  last at `(…_Ring_N - 1)` steps; the slab's one face in that plane is
  turned about the axis and the slab removed. Values: `_Ring_N`, `_X`,
  `_R`, `_T`, `_Step_X`, `_Step_R`, `_L`, `_Last_L`, `_Web_W`. Taken on
  the same terms as a counted motif: held sketches, the turned outline's
  volume, all of it shared.
- A **wavy band** (a pushed outline of two loops that both repeat round
  one point, a corrugated strip) is cut between two corners into one
  cell; the cell is pushed and turned `…_Wave_N` times about the centre
  and the copies joined. A band folded of straight flanks with round
  bends at crest and root (`motif::zigzag`) is drawn from its values
  first, every point by an expression of `…_Wave_N`: `_Wave_Crest_R`,
  `_Wave_Root_R`, `_Wave_Crest_Bend`, `_Wave_Root_Bend`, `_Wave_T`,
  `_Wave_Angle`, with the half step 180°/N, the flank's lean and the two
  bend centres derived from them, so the band closes for any N. Any other
  wave keeps the file's cell, and the comment of its `_Wave_N` says that
  the cell does not follow. The cell and the band are each taken where
  their measured volume, area and centre are the plain outline's within
  5e-6 (a boolean of faces that lie within the sixth decimal on one
  another gives no volume to trust; these are the measures of the check
  of the whole body).
- A **half circle** in a turned outline has its centre held on the line
  between its ends, which its radius alone does not do.

## Free-form vanes and tubes

A lump with a free-form face that sits in a row (`tools/freeform.rs`) is
tried in this order; the first whose body is the lump's (volume, area
and centre within 1e-3, or what the bench leaves) is taken.

| tier | made as | parameters | file |
|---|---|---|---|
| section | the lump's cross-section, its shape held as drawn, made along the model's axes, scaled to its chord and thickness, turned and moved to its place, and cut to the passage | count, angle, position, height, chord, thickness, stagger about the stacking line, lean | `sweep.rs` |
| section | the meridian section swept as a helix | count, angle, pitch, turn | `helix.rs` |
| section | a loft through curves of the file's own surfaces, as many as bring its faces within 2e-5 mm of the file's; one section sketch turned and scaled where the sections are alike | count, angle, twist and chord at hub and tip (and each station's step off the even run), thickness, the heights of the first and the last station | `loft.rs`, `skin.rs` |
| approximate | a loft through sections cut along the radius, drawn alike, only where it is within 5e-5 of the body | count, angle, the stations' radii (chord and stagger of each in the comments) | `loft.rs` |
| frozen | the lump's own solid stored once and patterned: the count is a parameter, the shape is not | count, angle | `frozen.rs` |

The report's `tier` of a feature says which, its `kind` how ("vane of
free-form section, held as drawn and scaled", "lofted vane, one section
turned and scaled").

**The bound of tier `section`.** A feature with a free-form wall is
`section` only where what it makes is the file's shape as nearly as an
exact prism is: by volume, area and centre of its lump within 1e-4
(`loft::NEAR`, the share below which `Bench::first` takes a prism as
made), and, for a loft, every point of a 64 x 32 grid on each of its
free-form faces within 2e-5 mm of the file's surfaces (`loft::OFF`,
which is `curves::CHAIN`: what a chain of arcs may be from the curve it
stands for in an exact profile). The distance is measured on the trial
loft, which is undone: its BRep is read (`surfaces.rs`) and each grid
point taken to the nearest point of the file's surfaces
(`Patch::distance`). A pushed section needs no such grid: its walls are
the file's curve pushed. What misses the bound stays `approximate` or
`frozen`; nothing is called `section` by its looks.

**A section with values** (`Strut::build_scaled`). A spline held in a
sketch takes no dimension, and MitCad's `scale` of a body goes along the
model's axes only. So the section is drawn once on the model's plane
about its stacking point with its chord along X (every point fixed where
the file has it, not at a round value near it), pushed along Z, scaled
by `<row>_Chord / <chord as read>` along X and `<row>_Thickness /
<thickness as read>` along Y, turned about Z by `<row>_Stagger` (a
radial strut) or `<row>_Vane_Angle` (a vane along the axis), leaned
(`_Lean`, `_Lean_R`), moved to `<row>_X` or `<row>_R`, put in its place
by one fixed move and turned about the axis by `<row>_Angle`. The shape
of the outline is held; its chord, thickness, stagger and place are
driven. On a base that is not turned (aerofoil pins on a plate) nothing
is told about an axis: after the stagger the body is turned as its
plane lies and moved by `_At_X`, `_At_Y`, `_At_Z` along the model's
axes. A prism whose outline has a spline is made this way too
(`freeform::section_for`), since its sketch would take no dimensions.
Where the scaled build fails, the section is drawn where it stands as
before and the report says `undimensioned`.

**A twisted vane** (`loft::skinned`). The file's faces of a lofted vane
are B-spline surfaces whose curves across the stacking direction are
plane sections (`Stacked::read` finds the direction and tells it for
every face, flat within 1e-6). These curves are drawn as splines with
the file's own poles and knots (`Stacked::section`), at 3, 5, 9, 17, 33
equal heights, until the loft through them is within `OFF`. MitCad's
loft through three or more sections is a piecewise cubic by the
distance between the sections' centres, the file's (OpenCASCADE's) one
polynomial through its sections: the two are not the same surface for
any count, they come together as the count grows. Measured, largest
distance of the made faces from the file's:

| route | `swirler_aerofoil_vanes_twisted` | `ogv_twisted` |
|---|---|---|
| cuts of the lump drawn alike (the old way), per vane by volume | 3.9e-5 | 2.4e-5 |
| the file's curves, 3 sections | 2.0e-4 mm | 2.4e-5 mm |
| 5 sections | 2.5e-5 mm | 3.0e-6 mm (taken) |
| 9 sections | 3.0e-6 mm (taken) | |
| 17 sections | 4.5e-7 mm | |
| ruled through 3 sections | 5.7e-2 mm | |

Rails were not taken: MitCad's rails bend its own interpolation, they
do not make it the file's. Where every section is the first one turned
and scaled about one point (`skin::alike`, within 1e-6 mm), the loft is
made from one sketch (`Twisted`): the seed pushed 1 mm, a copy lifted
to each station, scaled, turned and, where the stacking points do not
lie on one line, shifted; the loft goes through the copies' faces and
the copies are removed. The values: `<row>_Twist_Hub`, `_Twist_Tip`,
`_Chord_Hub`, `_Chord_Tip`, `_Thickness`, `_S_Hub`, `_S_Tip`; a station
between them stands at an equal step and has the even run of twist and
chord plus its own `_S<k>_Twist`, `_S<k>_Chord` (what the file's
station is off the even run: nothing where the file's twist is even).
The count of stations is chosen when the file is read; it is not a
value. Where the sections are not alike each is drawn as it is and the
values are the row's count, angle and heights. Where the surfaces are
no stack of plane sections the cuts drawn alike are tried as before
(tier `approximate`).

A body that is one free-form solid with nothing else on it and no base
(a single blade) is made the same way (`loft::solid`, from
`tube::body`): its stacking direction is read from its own faces, the
values are as above with `_At_X`, `_At_Y`, `_At_Z` for its place; it is
taken where its faces are within `OFF` and the body within 1e-4.

A lump with a free-form face that no tool makes stays a plain leftover
(a bead along an edge is a pipe: "Fillets, chamfers and turned
outlines").

A strut that ends on walls it is not square to (a diffuser strut between
two cones) has its ends on the walls' own faces, where the bench's
booleans fail: the section pushed through and kept to the passage is
then taken by volume, area and centre as the other free forms are, and
where it adds its ends reach 0.01 mm into the walls (`sweep::INTO`), so
that the join makes one body. A strut on a radial line that is kept to
the passage has `<row>_Lean` (0 deg as read) and `<row>_Lean_R`, as a
leaned one has: it is pushed through the walls and cut to them, so it
can be leaned afterwards.

Where the file's surfaces are no stack of sections, the sections of a
loft are cuts drawn alike (`loft::alike`). The kernel gives
each cut of a twisted vane splines of its own degree and knots, and a
loft relates the points of its sections by their curves' parameters:
through the cuts as they come the loft does not get nearer the vane with
more of them (measured on `swirler_aerofoil_vanes_twisted`, per vane, 5,
9, 17 cuts: 6.2e-3, 6.5e-3, 2.9e-3; 33: the loft fails). So each cut's
outline is parted at its corners (`curves::pieces`) and every free piece
drawn again as one cubic spline through 257 points at equal steps of its
length (`curves::resample`, `curves::through_points`), and the stations
past the lump's ends take each point along the parabola through its
three nearest cuts. Then 3 to 17 cuts all give the same 4e-5 to 9e-5 per
vane (what is left is how fine the sections are drawn: 129 points give
8.7e-5, 257 give 3.9e-5), which is within the limit for both twisted
vanes of the corpus. It stays tier `approximate`: the sections are held
as drawn.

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
(`corpus/trace_times.py` sums a trace by kind of call, `--phases` per
phase, `--slow <ms>` lists the calls that took longer, `--slowest <n>`
the n longest with the phases they are in).

- **Plain leftovers** (`convert/loose.rs`) of a kind go into few features:
  one alone, then twice as many each time while one boolean of several is
  no slower than one each (it mostly is many times faster, and once in a
  while many times slower), one by one where several fail. Every later
  recompute of the design gains as much, the delete of the imported bodies
  first of all.
- **A base tried once**: the limits 0.5, 0 and 1 of `plan_inner` and of
  `plan_along_inner` often fill the same areas; an attempt that would
  repeat one is left out.
- **Lumps** are grouped by volume, area, place and number of faces before
  their shapes are read; the first of equal ones is read and traced
  (`plan/lumps.rs`, `read`), since only it is asked for its tools. The
  others are read only where equal lumps can differ: in a sector (a plane
  may have cut one: `Lump::cut`, a group of its own), and in a group whose
  first is not its own mirror image in the plane through the axis and its
  centre (`refine::own_mirror`): there the others may be mirrored, and the
  first of each kind is traced. Elsewhere they have an empty `shape` and
  count as turns of the first.
- **The features go before the imported bodies** in the timeline
  (`Lab::ahead_of`, `Lab::built`): a pattern of features reads every body
  of the design, so with the import before it, deleting the import
  computed every pattern and all after it again (the slowest step of a
  large body). The import's feature and those after it must be imports
  and the marker at the end, else the features go to the end as before.
  Trials (`Lab::trace`, `Lab::section`) and what names an imported body
  stay at the end; `add_feature` with `index` is one undo step, and the
  features before it come from the recompute cache.
- **The imported bodies** are deleted with their feature. With the
  features before them nothing is computed again (`retire` takes
  hundredths of a second); where a feature had to go after them the
  design is computed again, and when the time left is shorter than that
  took, they are removed by a feature at the end instead (`imported` in
  the report).
- **Plain solids before the sector**: a sector is cut from the whole ring
  last. A plain solid that lies on the sector's planes is a boolean of
  faces on faces after that cut, which the kernel tries several times;
  before it (`Lab::feature_before` the sector's first plane) it is an
  ordinary one. What is removed goes before what is added there, for the
  same reason; a solid that does not go in before the sector goes after
  it as before.
- **`delete_face` runs in parallel** (`geometry/src/faceops.cpp`,
  `delete_faces`): taking all roundings off a large body is one such
  call and can be the largest single item of a plan; in parallel on 4
  cores it takes well under half the time, with the same faces, names
  and result (`slots_rect_rounded`: 19.7 s to 13.3 s for the case, the
  corpus 653 s to 630 s; large bodies of some hundred faces gain most).
- **A side without material is not looked for**: the check measures what
  only the made body has and what only the imported one has
  (`unlike_sides`); a side with less than a fifth of the least a piece
  must have costs no boolean of the two whole bodies.

- **Another base only as far as it can be simpler**: once a plan
  explains the whole body (less than 1e-4 of it left), the other limits
  of `plan_inner` are only of use if they explain as much with less
  (`Plan::better`). Such a reading runs under `Lab::only_simpler`: it
  ends as soon as it has left more than the plan there is leaves
  (`plan/lumps.rs`, `simpler`), and it reads no lump as a body of its
  own (`Bench::composed`), which is the costliest tool to look for and
  never a simple one. On a flow volume the limit 1 takes the chamber
  itself out of the base; reading that lump as a group and looking for
  a prism that fills it was a quarter of the conversion.
- **What the shares tell is not measured again**: whether the body has
  anything outside a base, and whether the base has anything the body
  has not, decides which lumps are looked for at all. Each took a
  boolean of the base and the whole body. The shares of the areas were
  measured a little inside each area, so an area left out of the base
  that holds material, or one in it that is not full, tells the same for
  certain (`bench::certain`, `lumps_beside`): only where the shares do
  not tell (a base that fills its areas wholly) the boolean is made.
- **The check of a body against the imported one** (`unlike_whole`,
  `Lab::alike`) asks what the two have in common (`intersect`) before
  what the one leaves of the other (`cut`): two bodies that are alike
  all over are what the cut fails on, after as long as the other takes.
  For a body with a turned group the plain common volume is not asked
  first: the group is made of its lump's own faces, and of two bodies
  that lie on one another everywhere it finds nothing. The measure is
  the same common volume of the two whole bodies as before.

There is one clock. Without a time (`Options::seconds` 0, the default
of the program and of the corpus harness) only two fixed limits hold,
each for kernel calls that can take minutes: taking roundings off group
by group ends 40 s after the first try, and no further fillet is begun
after 150 s (`set_fillet_seconds`, `MITCAD_RECOGNIZE_FILLET_SECONDS`).
One fillet or `delete_face` gets at most half of what is left of its
phase's time, and not less than 6 s (`Lab::until`, `Lab::allow`); the
program started without a time starts its server with
`MITCAD_KERNEL_TIME_LIMIT` of the fillets' time (150 s) instead of the
server's 300 s, unless the environment sets it.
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
  `MITCAD_KERNEL_TIME_LIMIT` (a body's time, else a quarter of the
  conversion's, 5 to 300 s) instead, which bounds
  the kernel calls that may not return (fillets, `delete_face`). It is
  not an eighth: on a loaded machine one `delete_face` of all roundings
  of a large body ran into that, the roundings stayed on, and the plan
  of the rounded body took several times as long. An undo
  is never limited. So a conversion ends within its time plus what a few
  last commands take; it is not cut off at the second.
- `Options::progress` is told the body, its number and the phase at every
  change and twice a second, and stops the conversion by answering
  `false`: everything is undone and `convert` fails with `CANCELLED`.
  A call of the document cannot tell where it is, and some take long
  (the roundings of a body taken off in one `delete_face`, a boolean of
  the made body and the imported one): while one runs a thread of the
  conversion tells the progress once a second, with the phase and the
  seconds so far (`Pulse`, `BEAT` in `lab.rs`), so the window that shows
  it never stands still. An answer `false` to it stops the conversion
  when the call is back; the document of the application gives the call
  itself up on its Cancel.
- The report says what the time cost: `budget` and `out_of_time` per
  body, a fallback "N lumps not looked at", dress-ups `not_tried`, the
  `reason` of a body that stays as imported.

Bodies can be planned side by side (`plan_ahead`, `convert_planned`): a
plan is read with trials that are all undone, so other documents of the
same design plan while one builds. `mitcad-recognize --jobs n` starts n
servers on the imported file, `import_parametric` with `jobs` imports the
file into n documents; `make_parametric` in an open design plans alone.
It gains only for files of several bodies and with free processors: each
server keeps about 1.6 busy. Measured on `assy_straight_annular_full` (10
bodies), `--jobs 1` and `--jobs 3` run at the same time on 4 loaded
cores: 159 s and 103 s, the same features and differences; the plans
take longer side by side (138 s of them against 197 s summed over three
servers) and the build, check and delete stay one after another. A file
of one body gains nothing.

Measured on the corpus, the converter before these changes and after
them run at the same time on each case (4 cores shared with other work,
load 7 to 16, so the seconds are several times those of an idle machine;
the calls are the same on both sides except in `loose`):

| case | before, s | after, s | `retire` before / after, s | `loose` before / after, s |
|---|---|---|---|---|
| `assy_reverse_flow_full` | 484.6 | 447.7 | 13.9 / 0.01 | 104.0 / 43.3 |
| `assy_reverse_flow_sector_45` | 247.0 | 218.8 | 26.8 / 0.01 | 21.4 / 16.4 |
| `assy_straight_annular_full` | 151.1 | 142.9 | 8.1 / 0.00 | none |
| `effusion_staggered` | 135.5 | 126.3 | 9.2 / 0.02 | none |
| `double_wall_impingement` | 72.0 | 67.1 | 4.1 / 0.01 | none |
| `slots_rect_rounded` | 214.5 | 209.4 | 1.4 / 0.01 | none |
| `slots_racetrack_circumferential` | 25.7 | 26.6 | 0.3 / 0.00 | none |
| `slots_racetrack_axial` | 18.0 | 17.6 | 0.3 / 0.00 | none |

Every case has the same features, tiers, parameters and volume
differences on both sides. What is left is the plan: one `delete_face`
of all roundings (`plan.roundings`: 65 of the 67 s of the plan of
`slots_rect_rounded`, which then spends 142 s in `fillets`), the
booleans of two whole bodies that find the lumps (`plan.lumps`) and
confirm a tool that touches nothing (`Lab::overlap` in `plan.tools`).

The reading of other bases only as far as they can be simpler, the
shares and the order of the check, measured the same way (the converter
before and after at the same time on each case, load 15 to 28, so the
seconds are 4 to 8 times those of an idle machine; the calls do not
depend on the load):

| case | calls before / after | before, s | after, s |
|---|---|---|---|
| a combustor flow volume of one body (11 rows of jets, a group of vanes) | 4457 / 2163 | 1339.7 | 1072.1 |
| `flowvol_swirler_double` | 4120 / 3387 | 23.7 | 14.3 (not at the same time) |
| `flowvol_swirler_radial` | 2823 / 2471 | 119.1 | 119.3 |
| `assy_reverse_flow_full` | 2231 / 2219 | 527.4 | 521.2 |
| `assy_reverse_flow_sector_45` | 2058 / 2046 | 173.8 | 174.9 |
| `assy_straight_annular_full` | 2111 / 2103 | 292.5 | 288.1 |
| `effusion_staggered` | 515 / 513 | 127.6 | 122.5 |
| `double_wall_impingement` | 516 / 512 | 53.5 | 50.8 |
| `slots_rect_rounded` | 223 / 221 | 51.4 | 51.3 |
| `fillet_vane_roots` | 307 / 305 | 32.1 | 31.8 |

The same features, tiers, parameters and differences on both sides. It
gains where a second base was read to the end and thrown away (flow
volumes with a group: the plan of the first went from 4043 calls to
1752, the check from 12 to 9) and next to nothing elsewhere: the solid
parts of the corpus spend their time in a few booleans of whole bodies
that each tell something nothing else tells (one `delete_face` of all
roundings, the cut that finds the lumps, the common volume of a tool
that fits and the body, the pattern of the build). A trial that asked
the cut of a tool and the body before their plain common volume was
taken back: it saved the plain one where a tool fits and cost a cut,
many times dearer, for every tool that does not.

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
| … `groups[]` | for each turned group among the features: `feature` (its name in `features[]`) and `rows[]`, the rows about the group's own axis: `name` (as their features and parameters are named, `CC_Group1_Vane1`), `kind`, `count` (in each place of the group), `diameter`, `tier` |
| … `dressups[]` | `kind` (`fillet`, `chamfer`, `bead`), `size`, `made`, `left`, `not_tried`, `reason` |
| … `loose[]` | plain solids: `kind` (`added`, `removed`), `center`, `volume` |
| … `notes[]` | what was tried and left; the last ones sum `dressups[]` by kind and size: `fillets of 0.300 mm: 16 of 76 edges came back, 60 stay sharp (17 of them not tried)` |
| … `volume`, `made_volume`, `area`, `made_area`, `difference` | of the imported and the new body; the material in only one of them over the body's volume |
| … `parametric_share` | 1 less the plain solids' share of the volume |
| … `seconds`, `phases[]` | what the body took, and where |
| … `budget`, `out_of_time` | the seconds it was given (0: no limit) and whether new work was stopped for them |

`Report::text` is the same to read: a line for all (bodies by result,
parameters, features, plain solids, seconds), then per body its result,
volumes, difference and seconds, each feature with its tier (a turned
group is one feature; its rows follow it, further in, each with its
count: `CC_Group1_Vane1: vane x8 [exact]`), what fell back and why, the
plain solids (four of a kind, the rest summed), the notes, and the time
that was not enough.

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
  boss and flange) comes out of MitCad's kernel with the warning that it
  hangs past the edge of the face beside it and with another volume
  (223.69 mm3 where the file's rounding holds 281.26, with or without
  the tangent chain); it is refused and stays one plain solid. The arc
  itself is parametric (`Casing_Base_Arc1`). A fillet wider than a face
  beside it that it would take away (the 0.3 mm root fillets of thin
  vanes in a flow volume) fails in the kernel and stays sharp, with the
  kernel's reason in the note. Edges of one tangent chain that the
  kernel rounds soundly but each beside its own roundings (the fillet of
  one runs on over the others) are rounded together and kept where
  together they are the roundings of all of them; the pieces of the
  chain the kernel warns of (a corner that reaches out of the body) stay
  sharp. Roundings on a lump no feature was found for stay in that
  lump's plain solid ("no edge found"). A fillet whose radius changes
  other than evenly from one end to the other; a bead that is not round
  or not centred on its edge; a blend that swallowed a face (the face is
  not in the file).
- **Fillets of many edges on a patterned group or row**: more than 32
  edges in several rows are rounded row after row first, all or none
  (`convert/dressup.rs`, `MANY`): one fillet of all of them ran minutes
  in the kernel. Each row need only lie in the roundings of all (a
  rounding's face in the file runs on from row to row), all rows
  together must be them. Where a row's fillet lies beside the file's
  roundings (the made body's walls end other than the file's: a vane
  that ends on the wall of its group, walls cut by the sector), one
  fillet of all rows would lie there too and is not tried: all stay
  sharp, with the note, and the body is within the check's bound
  without them or keeps the imported body beside it. Where a row fails
  in the kernel, all are tried in one as for few edges.
- **Dress-ups in the pattern of every row**: where neither the row's
  pattern takes the seed's fillet nor a pattern of the fillet alone
  gives the seed's change at every place, the fillets are made at the
  end on all places; a new place then has none.
- **Counted motifs that are not one bump on one level**: stacked rings
  are a count only as three or more rings of straight sides stepping
  outward along the axis; two rings (`louvre_splash_ring`: nothing
  repeats), rings with rounded corners, stepping inward or with lips that
  differ, and bumps of a pushed outline along a straight line stay steps
  of one outline with shared values (`_W<n>`, `_T<n>`). The rows of
  holes in the webs of stacked rings are rows of their own: a new ring
  has no holes. A wave that is not a folded band of flanks and bends has
  a `_Wave_N` its cell does not follow.
- **A row that is not centred and ends near the end of its part**
  (`ribs_circumferential`): the pitch stays a value, one more copy lies
  past the end and rebuilds without changing the part; the count's
  comment says so.
- **Unequal spacing as one count**: places at chance angles are seeds,
  each with its angle (`holes_unequal_spacing`); only a ring with places
  left out, and one place shifted from a left-out place, is one count.
- **Sector counts for every row**: a row inside a turned group, a sector
  that is no whole share of the turn and a first angle that is neither on
  the sector's start nor half a step in keep `_N` or a number. Some
  counts the kernel does not rebuild (a boss row or a group at three in
  a sector that held one: the sector cut turns inside out).
- **The shape of a free-form wall as driven values**: a section's
  outline is held as drawn; its chord, thickness, stagger, twist and
  place are values, its camber and the curve itself are not (MitCad has
  no dimension on a held spline). The number of a loft's stations is
  chosen at conversion. A twisted vane whose surfaces are no stack of
  plane sections is a loft only within 5e-5 of the body (tier
  `approximate`), else a stored solid (tier `frozen`). Aerofoil pins on
  a pushed base are each a feature of their own, not one row with a
  count. A body without a base that is one free-form solid is made only
  where its sections are one outline turned and scaled; a transition
  from a round to a rectangle (`transition_round_to_rect`: two walls,
  sections that are not alike) stays the imported solid: there is no
  base that is a loft, and an outer loft less an inner one was not
  built. A plate whose pins are taller than it is thick
  (`plate_aerofoil_pins_tall`) is the plate pushed as far as it is thick
  (to the flat face square to the direction that ends it), the pins
  stand on it: where the areas filled from end to end hold less than
  half the body and the widest other area more than half its shadow.
- **Roundings of a flow volume with a group**: the roundings of the
  dome and the liner come back where the body is read as pushed or
  turned (`flowvol_dome_rounded`: all four radii; a wall is all the
  faces on its surface when the edges of roundings are looked for). The
  root fillets of the vanes inside a group come back where the kernel
  rounds all edges of the seed together (`flowvol_swirler_rounded`: 32);
  where the body is read as pushed along the axis
  (`flowvol_swirler_dome_rounded`) the group's fillet is made after the
  group is cut and lies beside the file's, which runs round the vanes'
  ends: its 32 edges stay sharp, the booleans of the two whole bodies
  fail on a seam, and the imported body is kept beside the made one
  (`mixed`). Where the kernel rounds the seed's edges only one at a
  time (a narrow face beside the vane's root) they stay sharp:
  rounding those it makes was tried and left out, every later fillet on
  the body then takes minutes (`/home/user/mcbuild/KERNEL_LIMITS.md`,
  4 and 5).
- **A trial's loft far smaller than its lump** is refused before it is
  kept to its ring: that boolean of a folded loft does not return, and a
  boolean is not given up by the kernel's time limit.
- A slot that ends in a stop hole, and drillings that meet where one of
  them is no hole or bore about a line (a milled pocket they open into)
  or their union makes less than 0.99 of the lump.
- **A lump in two turned groups at once**: a group has one axis of its
  own and is read one level deep. What of the lump lies in an area about
  its axis that the lump does not mostly fill, and is bounded there by
  faces about the body's axis, has no tool and stays a leftover; a cut
  turned about the body's axis is taken out of the group's clip instead
  ("Bases and prisms"). What differs after that cannot always be kept as
  a plain solid (a leftover that runs along a face's seam fails in the
  kernel's boolean): the report says so. The two sides (what only the
  imported body has, what only the made one has) are booleans of their
  own: where one fails the other side's pieces are kept, and the note
  names the side that is missing. The made body alone is kept
  when the material in only one of the two is below 1e-4 of the volume
  (the bound of grade A in the corpus, a tenth of a millimetre on a
  metre: below what a mesh of the body resolves); above it the imported
  body stays beside the made one, the result is `mixed`.
- **A prism between two walls it does not end squarely on** where no
  meridian area lies between them (a leaned strut between two cones needs
  an extrude up to the walls); a `_Lean` for a direction neither along
  nor square to the axis (such a prism is built on a fixed plane).
- **A pushed base in pieces**: where a body is read as pushed across
  its length, a duct with a wall across it is two outlines and so two
  bodies until the passages through the wall join them; such a plan
  built as separate bodies and the body stayed as imported. It is no
  longer taken where the direction along the duct explains the body
  with tools that cost less, and was not repaired.
- **The wall of a test section as a plate**: the wall between plenum
  and chamber is part of the injector's turned group, a disc as wide as
  the duct's diagonal that the duct itself bounds. Its thickness is the
  two positions `…_Group<n>_X<i>` it lies between, not a value of its
  own, and the plenum's and the chamber's lengths follow from them and
  `<Body>_H`.
- **Sketches the solver takes no dimensions for** (some turning ducts and
  aerofoil sections; tier `undimensioned`).
- **Relations the file does not tell**: a wall thickness is two radii
  unless the outline repeats it; nothing is made symmetric because it
  looks so.
- **Large assemblies within five minutes**: a casing or liner of some
  hundred faces takes minutes of booleans; with a time it ends as far as
  it came (`corpus/RESULTS.md`).
- A count edited in a sector that is no whole share of the turn, or in
  a row without `_N_Sector`, can rebuild without moving the volume (the
  new place lies outside the sector).
