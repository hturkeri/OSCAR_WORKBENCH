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

## What it does not make

- Free-form walls (twisted or aerofoil vanes) and bodies without a turned
  base (brackets) stay plain solids. A spline in a turned outline or in a
  vane's section is carried as it is, without dimensions.
- Relations the file does not tell: a wall thickness is two radii, not one
  value.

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
  their shapes are read; only the first of equal ones is read and traced
  (`plan/lumps.rs`, `read`). The others have an empty `shape`.
- **The imported bodies** are deleted with their feature, which computes
  the design again; when the time left is shorter than that took, they are
  removed by a feature at the end instead (`imported` in the report).

A time for the conversion (`Options::seconds`, 0: none) and for one body
(`body_seconds`); a body gets its share of what is left, by its faces.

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
| … `base` | `turned`, or `none` |
| … `features[]` | `name`, `kind`, `count`, `diameter`, `tier` (`exact`; `undimensioned`: a sketch the solver took no dimensions for), `parameters`, `features` (kinds in timeline order), `miss` (the trial's), `verified` (`trial`, `body`) |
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
