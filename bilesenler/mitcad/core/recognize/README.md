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

1. **Axes** (`turned.rs`, `convert.rs`): the axis most of the turned area
   of all bodies is about is the engine's; each body tries it, then its own.
2. **Roundings** that are not turned about the axis are taken off
   (`delete_face`; all at once, else in groups that touch) and come back
   as fillets at the end; edges that take no fillet stay sharp and are
   noted. No more are tried after 150 s.
3. **Areas** (`arrangement.rs`): the meridian curves of the faces turned
   about the axis, and the axis, part the meridian plane into areas. Each,
   turned, is all material, none, or some of both (`plan.rs`, `shares`).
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
6. **Building** (`build.rs`): the base is a dimensioned sketch revolved,
   rows are one feature and a circular pattern, a sector is cut last from
   the whole ring, so that a count or the sector's angle can be changed.
7. **Check** (`convert.rs`): the material in only one of the two bodies.
   What is left over is kept as plain solids, joined or cut, and listed;
   a body whose features differ by more than 1 % stays as imported, with
   the reason.

Equal bodies round the engine's axis are made once and patterned.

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
