<!-- SPDX-License-Identifier: MIT -->
# Commands this copy adds

The panels of the additions of this copy of MitCad (MiHAD Workbench); the
model's side is in
[its reference](../../core/model-api/src/reference/mihad-additions.md).

## Hide Face, left orbit and Save for the Workbench

- **Hide Face**, **Hide *n* Faces** and **Show Hidden Faces**: in the view's
  context menu, under Hide, on selected faces. Only the view changes: the
  body, its picks and its exports stay (`OcctViewer::hideFaces`,
  `updateVisiblePart`).
- **Left orbits** is the default mouse scheme on Windows and Linux
  (`NavigationScheme::LeftOrbit`): a left drag orbits, Shift or Ctrl + left
  drag selects with a window.
- With `MITCAD_WORKBENCH_SAVE=1` Save stays enabled without unsaved changes
  (`workbenchSave`, `files/MainWindowFiles.cpp`).

## Smaller changes

- Blend Surface's and Match Surface's Continuity goes up to G3. Match
  Surface has Face Edges, Match a Part with Start and End in percent, and
  Another Part of the Target with its own.
- Continuity Analysis has Check G3 (`check_g3`, off) with Change of
  Curvature (%) (`rate`, `5`; sent as `curvature_rate`), drawn in the role
  `ContinuityG3`.
- Surface Loft's first and last section of edges offers Smooth to Face
  beside Tangent to Face; its Face is the face beside the edges to continue
  (the section's `face`), needed only for edges between two faces.
- Faces can be added to selection sets; a set of exactly one face shows only
  its name in the Browser, which selects the face.

## Make Parametric

Solid › Modify › **Make Parametric** (`solid.make_parametric`) makes the
selected bodies, or all solids when none is selected, again as sketches,
features and parameters (`make_parametric`, mihad-additions.md *Bodies without
history made parametric*). It runs at once, without a panel, as one undo
step, then shows its report in the import details dialog: how many bodies
are parametric, partly or as imported, and for each body its rows with
their counts, the volume difference, the places kept as plain solids and
the notes; the dialog's details have the whole text. The log has one line,
`Make Parametric: 6 parametric, 0 partly, 0 plain, 53 parameters`. Greyed
without bodies.

It is a job of the model's worker as every model command: the window stays
responsive and, after 0.4 s, the progress dialog shows where the conversion
is, `Liner_Outer: looking for its features, 42 of 600 s (3 of 12)` (the
body, the phase, the seconds of its time, the body's number), with Cancel,
which leaves the design as it was. The conversion gets 600 s
(`MITCAD_MAKE_PARAMETRIC_SECONDS` sets another time, 0 none), each body its
share by its faces. When a body's time is over it is ended with what was
recognized, the rest as plain solids, or stays as imported; bodies the time
does not reach stay as imported. The report then says for each such body
`Its time (N s) was not enough`, and its title how many they are; Make
Parametric on those bodies alone (selected) gives them the whole time. Each
body's section also has what fell back and why (`12 removed lumps, 16.5 mm3:
plain solid (no tool makes them)`), a row's tier where it is not exact
(`Vane1 × 10 (undimensioned)`) and `Took 12.3 s`.

The rows of the report are named after what they are made as: holes
(`_Hole`, round, blind, counterbored, countersunk, fan-shaped), pins,
bosses, vanes and slots (also helical, lofted and of a free-form
section), ribs, grooves and teeth with their count (`_Rib_N`,
`_Groove_N`, `_Tooth_N`), waves (`_Wave_N`), tubes, fillets, chamfers
and beads. Two names belong to the flow volume of a combustor: `_Jet<n>`,
a round bar between two walls (the fluid in a hole of the wall), and
`_Group<n>`, a `turned group`: a passage turned about its own axis with
a row missing from it (the fluid of a swirler; `…_Group1_Vane1_N` is its
vane count), whose rows the report lists beneath it. A body that is one
sector of a ring has `<body>_Sectors`; a row about its axis then has
`…_N_Sector`, how many the one sector holds (`…_N = …_N_Sector *
<body>_Sectors`): one more there is one more in the sector. Rings of
holes along a wall have `_Ring_N`. A row on a pushed base is centred
with `_Margin` and `_Span`. A twisted vane is a loft with `_Twist_Hub`,
`_Twist_Tip`, `_Chord_Hub`, `_Chord_Tip` and `_Thickness`; an aerofoil
section has `_Chord` and `_Thickness`. An arc of a turned outline that
another rounding ran over is a fillet `…_Arc<n>`. For each radius the
report says how many edges came back as fillets and how many stay sharp,
with the reason. The title's parts are translated and its numbers follow
the locale; the report's text below it comes from the converter and is
English.

Code: `app/files/MainWindowParametric.cpp`,
`ImportDetailsDialog::showReport` (its title is now an argument).

## Edit Surface and Refit Surface

The SURFACE tab's MODIFY menu, after Fair Surface (`surface.edit_poles`,
`surface.refit`; [the features](../../core/model-api/src/reference/mihad-additions.md#edit-surface-and-refit-surface)).

**Edit Surface** moves the control points of a face of a surface body. Its
inputs:

| Input | |
|---|---|
| Face | one face; another one starts with no moves |
| Move | Control Point, Row Along U or Row Along V: what a pick or a drag moves |
| X, Y, Z Distance | shown while control points are picked, with arrows at their middle |
| Falloff Radius, Falloff | the control points near the moved ones follow, Smooth or Linear |
| Locked Sides | U Start, U End, V Start, V End: Free, G0, G1 or G2; a side the face is trimmed off is refused |
| Lock Trimmed Edges | shown for a trimmed face: its trims stay, with their tangents and curvature |
| Rebuild First | other degrees and patches before the moves |

While the panel is open the face's control net, with the moves made, lies
over the view, drawn by the overlay of a Form's cage
(`view/FormCageOverlay.hpp`): locked control points as squares. A click
picks a control point, Ctrl or Shift+click adds one or takes it out; a drag
moves it in the plane through it that faces the viewer. Both go to the
hidden inputs `picked` and `drag` (`MainWindow::registerSurfacePoleActions`).
Picking other points keeps the typed distances as a move and sets them back
to 0; the note row says how many moves were made, with Undo Last Move and
Undo All Moves. OK makes one feature of them all, moves of the same points
joined into one. The feature keeps the size, the degrees and the patches of
the net the moves were made on. The net is read again (the `surface_poles` query) with
the handles, where the face, the moves, the locks or the rebuild changed.

**Refit Surface** refits a face: U and V Degree (1 to 9), U and V Patches
(1 to 100), 0 for the face's own, which a row under the face tells; Edges
Keep (Free, G0, G1, G2; G0 at first), at the trims too; Limit the Deviation with its
Tolerance (0.01 mm at first). The feature's information tells how far the
face went.

A feature that takes its body's only face without naming it opens in no
panel (`editRefusal`).

Code: `app/commands/SurfacePoleCommands.cpp`,
`app/MainWindowSurfacePoles.cpp`.

## Laws, Variable Offset and Section Surface

In the SURFACE tab's CREATE menu ([the
features](../../core/model-api/src/reference/mihad-additions.md#laws-variable-offset-and-section-surface)).

**A law in a panel** is a list of positions, each a share from 0 to 1 with
its value, and *Between* (Linear, Smooth). A new list has a row at 0 and
one at 1; the rows may be in any order, a position given twice is refused.

**Ruled Surface** (`surface.ruled`) has *Distance Changes Along the Edges*
and, with Direction Angle, *Angle Changes Along the Edges*: each shows a
law in place of the value. *Positions From the Other End* counts them from
the edges' other end. *Both Sides* makes a second strip opposite the first.

**Variable Offset** (`surface.variable_offset`, `variable-offset`; after
Offset Surface):

| Input | |
|---|---|
| Face | one face of a solid or a surface body |
| Distances | At the Corners, Along U, Along V |
| U Start, V Start … U End, V End | the distances at the corners, with *Between* |
| Distances Along the Face | a law (Along U, Along V) |

**Section Surface** (`surface.section`, `section-surface`; after Blend
Surface):

| Input | |
|---|---|
| Sections | Lines, Arcs, Conics, Cubics |
| Spine, Start Guide, End Guide | curves of one sketch or edges of one body each |
| Face Beside the Start, Face Beside the End | Cubics: for edges between two faces |
| Arcs By | Middle Guide, or Radius with Flip |
| Conics By | Apex and Rho, Apex and Shoulder, Shoulder and Rho |
| Chain Selection | the curves joined to the selected ones, for every sketch curve |

Features that name no face (the body's only one) or whose curves chain
differently open in no panel.

Code: `app/commands/SurfaceLawCommands.cpp`, `app/commands/SurfaceLaws.hpp`.

## Face Blend and Deform Body

[The features](../../core/model-api/src/reference/mihad-additions.md#face-blend-and-deform-body).

**Face Blend** (`surface.face_blend`, the SURFACE tab's CREATE menu, after
Blend Surface) rolls a ball between two faces or chains of faces:

| Input | |
|---|---|
| First Faces, Second Faces | faces of one body each; the same body or two |
| First Side, Second Side | the side the ball rolls on: Automatic, Front or Back |
| Radius Type | Constant (Radius) or Law (Radii: rows of Position 0 to 1 and Radius) |
| Smooth, Reverse | of a law: soft between two positions; counted from the other end |
| Section | Arc or Conic (Rho) |
| Trim Faces, Stitch | on at first; Trim Faces off for faces of solids |

**Deform Body** (`surface.deform_body`, the MODIFY menu, after Rebuild
Surface) takes a surface or solid Body and a Deformation:

| Deformation | Inputs |
|---|---|
| Pull Points | rows of Point, X, Y, Z Distance (with arrows at the point), Set Total Distance, Radius, Falloff |
| Bend | Axis, Toward, Angle |
| Twist | Axis, Angle |
| Taper, Stretch | Axis, Scale |

All but Pull Points have Limit the Range (From, To along the axis) and
Smooth. Kept Boxes hold boxes along the axes in which nothing moves, each
with its Transition. X, Y and Z Distance and the boxes' sides are saved as
numbers; Total Distance, Radius, Angle, Scale, From, To and Transition may
be expressions. A feature with a fixed point or axis, which the command
interface makes, opens in no panel (`editRefusal`).

Code: `app/commands/FaceBlendCommands.cpp`,
`app/commands/DeformBodyCommands.cpp`.

## Highlight Lines, Section Curvature and Surface Deviation

Three inspections after Environment Map in SOLID › INSPECT, made and kept
as [the other surface quality
analyses](../COMMANDS.md#zebra-curvature-map-isocurve-analysis-and-environment-map-mitcad2517)
are, with their Bodies and Faces inputs, their rows in the Analysis folder
(*New* and *Edit* entries) and their overlay.

| Command | Inputs |
|---|---|
| **Highlight Lines** (`inspect.highlight_lines`, icon `highlight-lines`) | Direction, Angle, Light Lines, Spacing, Distance, Band Width |
| **Section Curvature** (`inspect.section_curvature`, icon `section-curvature`) | Direction, Sections, Spacing, Centered or Start, Comb Density, Comb Scale |
| **Surface Deviation** (`inspect.surface_deviation`, icon `surface-deviation`) | Reference Body, Reference Faces, Tolerance, Further Bands (mm, `0.2; 0.5`), Color Limit, Point Spacing |

A length of 0 is automatic. Surface Deviation starts with what is
selected only, so that a body stays free to be measured to. The view draws
the lit bands as a Zebra's stripes with the exact lines over them; the
sections with their combs colored by curvature, a ring at each inflection
and the smallest radius marked; the faces by their deviation (`Deviation…`
roles) with the largest either way marked and what lies past an open border
in `DeviationUnmeasured`.

Log lines: `Inspect Highlight Lines: direction (0, 0, 1), 12 lines 5 mm
apart, 2.5 mm wide: Body1 24 curves, lit …`, `Inspect Section Curvature:
direction (0, 0, 1), 5 planes 4 mm apart: Body1 5 curves, largest 0.125, 0
inflections`, `Inspect Surface Deviation: against Body2, tolerance 0.1 mm:
Body1 from -1.0000 to 1.0000 mm, mean 0.0333, RMS 0.5774, …`.

Code: `app/commands/SurfaceInspections.cpp` (definitions, words, overlay),
`app/commands/InspectCommands.cpp` (the panels). Test:
`app/tests/surface_analysis.cpp`.
