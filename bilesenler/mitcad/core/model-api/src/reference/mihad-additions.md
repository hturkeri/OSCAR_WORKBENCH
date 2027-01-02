# Additions of this copy

What this copy of MitCad (MiHAD Workbench) has beside upstream MitCad:
surface features up to G3, control points, laws, sections and blends,
bodies made parametric, SpaceClaim documents, named faces and the surface
inspections.

## Changes to commands of other topics

- `continuity` of a `blend_surface` side and of `match_surface` may be `g3`.
- `match_surface` takes `face_edges`, `face_openings`, `range` and
  `target_range`, trimmed faces and closed chains. `measured` is a version
  flag that adding or editing a match sets: a match saved without it keeps a
  face that misses its target, with a warning, until it is edited.
- `fair_surface` takes trimmed faces.
- `ruled_surface` takes `distance_law`, `angle_law` and `both_sides`.
- `start_condition` and `end_condition` of a `loft` may be `smooth` at
  sections of `edges`.
- `edge_continuity` takes `curvature_rate` (percent, 0 or more; left out: G3
  is not told apart, an edge reaches `g2` at most; 5 is the usual
  tolerance). Then the class of an edge may be `g3`, `counts` has `g3`,
  `worst` has `curvature_rate_percent`, and an edge whose curvatures agree
  somewhere has `curvature_rate`, `curvature_rate_percent` and
  `curvature_rate_at`.
- `add_analysis` takes the types `highlight`, `section_curvature` and
  `surface_deviation`.
- `import_file` reads `.scdoc`, `.scdocx` and `.dsco`.
- A member of a selection set may be a face: `body`, `occurrence` and the
  topological `face` name. The `selection_sets` query gives its
  `resolved_face` and `geometry`; a missing or ambiguous face stays inactive
  until it resolves again.
- `export` to STEP writes the name of the set a face is in on the face (the
  name of its `ADVANCED_FACE`), the boundary names that meshers read. A face
  in several sets gets the name of the set that finds it by the face's own
  name, then the first set's. IGES and the mesh formats leave the names out,
  and a design without face sets writes the same file as before.
- `combine` takes `tool_features`.
- A `rebuild_surface` saved by this copy before 0.100.0 (one `face`,
  `u_degree`, `v_patches`, …) is read as [refit_surface](#refit_surface).

## SpaceClaim import

`{"cmd": "import_file", "path": "duct.scdoc"}` imports a SpaceClaim
document (`.scdoc`, `.scdocx`, `.dsco`), read by the kernel without
SpaceClaim ([core/scdoc](../../../scdoc/README.md),
`core/ffi-kernel/src/kernel/scdoc.rs`, `core/model/src/exchange/design_import.rs`).
Units are millimetres (`unit_mm` is not read).

- **Bodies:** the solids and surfaces of a part are one base feature,
  named after them, with the body's colour, else its layer's, and the
  colours of faces that have their own.
- **Components:** a part placed once or more is a component with an
  occurrence per place, as a STEP assembly's (`structure` too).
- **Named selections:** each becomes a selection set
  (`selection_set`) of the bodies and faces it holds, in the first
  occurrence that has them; a name in use gets a number. Edges, points and
  beams of a selection are left out (a warning).
- **Left out:** sketches, curves, beams, dimensions, conditions,
  materials, the hidden state, and the bodies of lightweight components (a
  warning).
- **Wrap** and **Result:** as STEP's; one undo step.

## Named faces

The faces selection sets hold, as names of faces. The commands are those of
MitCad 0.81 with named faces, for scripts written for it; they change
selection sets, each one undo step that recomputes nothing.

| Command | Fields | Effect |
|---|---|---|
| `name_faces` | `uid` (the body), `faces` (their topological names), `name` | the set `name` takes the faces (made when there is none) and every other set loses them, so a face has one name; without `name` (or null) the faces only leave their sets; result `name`, `faces` (the set's faces; without a name those taken out) |
| `rename_named_face` | `name`, `new_name` | as `rename_selection_set`; result `name` |
| `delete_named_face` | `name` | as `delete_selection_set`; result `name` |
| `clear_named_faces` | `uid` (the body) | takes the body's faces out of every set, which stay; result `cleared` (the count) |

| Query | Fields | Result |
|---|---|---|
| `named_faces` | `body` (only members on it) | `named_faces`: each set with faces, or without any members: `name`, `status`, `faces` (how many faces get the name), `members` (`body`, `body_name`, `face`, `status`, `found`: the faces' names now, `taken_by`, `candidates`) |

- A member's `status`: `ok`; `renamed` (found as the one face most like
  it); `ambiguous` (several equally like it, `candidates`); `lost`;
  `no_body` (its body is not at the marker); `conflict` (another set has a
  face of it, `taken_by`). A set's: `ok`, `renamed`, `partial`, `lost`,
  `empty`.
- The `report` query has the same list as `named_faces` when a set holds a
  face. An `export` to STEP answers `named_faces` (`name`, `body`, `faces`)
  for the names it wrote and `warnings` for those that reach no face.
- **The design file** has the sets' faces in `named_faces` too (`name`,
  `faces`: `body`, `face`), beside `selection_sets`. A file with the list
  alone (0.81) opens with its names as selection sets; where both are
  there, `named_faces` decides which faces the sets hold, so a script may
  edit it.
- **STEP import** makes selection sets of the file's face names (the name
  of each `ADVANCED_FACE`; `NONE` is no name), in the import's undo step. A
  body with more than 200 different names keeps none, with a warning: such
  files number every face.

Code: `core/model/src/document/named_faces.rs`,
`core/model/src/exchange/face_names.rs`,
`core/model-api/src/named_faces.rs`, `geometry/io/src/xcaf.cpp`
`own_face_names`. Tests: `core.model.assembly` (`named_face_tests.rs`),
`core.model.files-exchange` (`face_colors_2313_tests.rs`), `geometry.io`
(`face_names`), `cli.named_faces`.

In the application: the Browser's Selection Sets folder, Create Selection
Set in the row and view menus (app/command-notes/mihad-additions.md "Selection Sets"). Code:
`core/model/src/document/selection_sets.rs` (`SelectionSet`,
`SetMember`, `Document::add_selection_set`, `set_selection_set_members`,
`rename_selection_set`, `delete_selection_set`,
`DocState::prune_selection_sets`, called after every edit;
`follow_set_members` and `follow_set_paths`, called by the moves),
`core/model-api/src/selection_sets.rs`. Tests: `core.model.assembly`
(`core/model-tests/assembly/src/selection_set_tests.rs`), `app.unit`
(`browser_selection_sets.cpp`), the UI tests
`tools/ui-selection-sets-test.sh`, `app.ui-windows-selection-sets` and
`app.ui-macos-selection-sets`.

## Bodies without history made parametric

```json
{"cmd": "import_parametric", "path": "/work/combustor.step"}
{"cmd": "make_parametric", "bodies": ["F1.b0", "F1.b3"], "keep_reference": true,
 "report_path": "/work/report.json"}
{"cmd": "import_parametric", "path": "/work/combustor.step", "seconds": 600, "body_seconds": 120,
 "jobs": 4}
```

A STEP file holds faces, not how they were made. These commands make its
bodies again as dimensioned sketches, features and named parameters.
`import_parametric` imports the file as one base feature and converts its
bodies; `make_parametric` converts bodies already in the design (`bodies`,
all solids when left out). One undo step either way; a failure leaves the
design as it was.

- **What is recognized:** a body turned about an axis (a liner, dome,
  casing, deflector, turning duct); rows of round holes, radial, axial or
  tilted; vanes and slots with straight or curved walls, radial or axial,
  their ends on flat or turned faces; openings turned about another axis;
  bosses; fillets, chamfers and weld beads; grooves, ribs and teeth that
  repeat along an outline as one with a count (`_Groove_N`, `_Rib_N`,
  `_Tooth_N`), the cells of a wavy band (`_Wave_N`); linear rows and
  grids of holes on a pushed base; drillings that meet; all of these of
  a whole ring or of a sector. Equal bodies round the common axis are
  made once and patterned.
- **Flow volumes** (the fluid of a combustor) are read as what they
  are: a round bar between two walls is the fluid in a hole of the wall,
  a row `<body>_Jet<n>` (kind `jet (a hole of the wall, as fluid)`) with
  `_D`, `_N`, `_X`, `_Angle`; a passage turned about its own axis with a
  row missing from it (a swirler's passage without its vanes) is one
  feature of kind `turned group`, `<body>_Group<n>`, with its outline
  (`_X<i>`, `_R<i>`, `_Clip_X<i>`, `_Clip_R<i>`) and the values of its
  rows (`<body>_Group<n>_Vane1_N`, `…_T`, `…_Wall_Angle`). A body with a
  group is always checked by booleans of the two whole bodies.
- **Parameters** are `<body>_<row>_<value>` in a group per body:
  `Liner_Hole1_D`, `Liner_Hole1_N`, `Swirler_Vane1_Shift`, `Swirler_Fillet1`. A
  count can be changed as any other value.
  A body that is one sector of a ring has `<body>_Sectors` and
  `<body>_Sector_Angle`; a row about its axis then has `…_N_Sector` (how
  many the one sector holds) and `…_N = …_N_Sector * <body>_Sectors`.
  Further names: `_Ring_N` (rings of holes along a wall), `_Margin` and
  `_Span` (a centred row on a pushed base), `_Twist_Hub`, `_Twist_Tip`,
  `_Chord_Hub`, `_Chord_Tip`, `_Thickness` (a twisted vane as a loft),
  `_Chord`, `_Thickness` (an aerofoil section), `…_Arc<n>` (an arc of a
  turned outline as a fillet where another rounding ran over it).
- **Nothing is dropped.** Material no feature was found for is joined or
  cut as plain solids and listed (`loose`); a body whose features would
  differ by more than 1 % stays as imported, with the `reason`. The
  imported bodies are removed unless `keep_reference`; one that stays
  plain is always kept, and so is one whose missing material could not be
  added as a plain solid (its new body differs by more than 1e-4).
- **Checked:** `difference` is the volume that is in only one of the two
  bodies, over the body's volume.
- **Time:** `seconds` is the time the conversion may take and
  `body_seconds` one body (0 or left out: no limit); each body gets its
  share of what is left, by its faces. When a body's time is over it is
  ended with what was recognized, the rest as plain solids, or stays as
  imported; bodies the time does not reach stay as imported; a command of
  the conversion that runs past the time is given up. The report says so
  for each body (`out_of_time`, `budget`, `fallbacks`, `reason`). Under a
  job the conversion shows the body and the phase it is at in the job's
  progress, and the job's cancel ends it with the design as it was
  ([Progress and cancellation](core.md#progress-and-cancellation)). `jobs`
  (`import_parametric` into a new design): that many documents import the
  file and plan its bodies side by side; the features are made in this one.
  Without a time two fixed limits hold: taking the roundings off ends
  40 s after its first try and no further fillet is begun after 150 s;
  one fillet or `delete_face` gets at most half of what is left of its
  phase.

Result: `text` (the report to read) and `report`, also written to
`report_path`:

```json
{"parameters": 53, "bodies": [
  {"name": "Liner", "source_name": "Liner", "result": "parametric", "reason": "", "copies": 1,
   "volume": 50358.19, "made_volume": 50358.19, "difference": 9.1e-11,
   "features": [{"name": "Liner_Hole1", "kind": "round hole", "count": 24, "diameter": 5.0}],
   "loose": [], "notes": []}]}
```

`result` is `parametric`, `mixed` (features and plain solids, or a
difference above 1e-4) or `plain`. `notes` say what was tried and left,
such as roundings that stay sharp. All fields of the report (`version` 2:
a feature's `tier`, a body's `base`, `fallbacks`, `dressups`, `seconds`,
`phases`, `budget`, `out_of_time`, the report's `imported`, `jobs`) are
listed in `core/recognize/README.md`, "The report".

Not made (each told in the report; the whole list is in
`core/recognize/README.md`, "What it does not make"): free-form walls as
driven values (a twisted vane is a loft near the body or a stored
solid), fillets of many edges on a patterned group where the made walls
end other than the file's (they stay sharp, with a note), a lump in two
turned groups at once, and relations between values (a wall thickness is
two radii). Large bodies with many cut faces take minutes.

A row of vanes whose ends lie on turned faces is a pattern of bodies
joined by a [combine](solid-features.md#combine); `tool_features` there names features
whose bodies are all tools, however many they make, so that the combine
follows the pattern's quantity:

```json
{"type": "combine", "target": "F2.b0", "tools": ["F6.b0"], "tool_features": ["F8"],
 "operation": "join"}
```

They are bodies of the combine's own component; the target and the bodies
in `tools` are left out; `tools` may be empty. The Combine panel keeps
`tool_features` as it is and does not show it.

Code: `core/recognize` (its README has the method),
`core/ffi-imports/src/parametric.rs`, `core/model/src/features/combine.rs`
(`made_tools`); `mitcad-cli import-parametric`. Tests: `core.recognize`,
`core/model-tests/features-solid/src/combine_tool_features_tests.rs`,
`cli.parametric` (`tools/cli/parametric-test.cmake`).

## Lofts that continue the faces beside their edges

```json
{"type": "loft", "surface": true, "operation": "new_body", "sections": [
   {"type": "edges", "body": "F3.b0", "openings": [{"opening": {"faces": ["F3:side(c1)"]}}]},
   {"type": "edges", "body": "F2.b0", "edges": ["E{…}", "E{…}"], "face": "F2:end(r{…})"}],
 "start_condition": {"type": "smooth", "weight": 1}, "end_condition": {"type": "tangent", "weight": 1}}
```

**A surface loft**: `tangent` and `smooth` as `start_condition` and
`end_condition` also at a section of `edges` (named edges and `openings`),
to the face beside each edge; `weight` as at a face section. An edge
between two faces needs the section's `face`. That `face` is also the one a
`perpendicular` condition without a `face` leaves. Where the faces beside
two neighbouring edges of the chain do not share a tangent plane at the
corner between them, a loft with one smooth side there cannot continue
both and is refused.

The feature measures its result before it returns it, at 40 stations along
each edge between the ends: within 0.001 mm of the edge, 0.05° of the
face's normal, and for curvature 1 % of the larger normal curvature (or
1e-4 / the size where both are flat). Else it fails in words, never with a
looser surface. A `tangent` end with one `face` for the whole chain is made
as the condition's own `face` is.

Code: `core/model/src/features/loft.rs` (`continued_chains`),
`geometry/src/edge_side.cpp` (the faces beside a chain, the measure),
`geometry/src/loft_skin.cpp`. Tests: `geometry.loft_chain_ends`,
`cli.loft_chain_ends` with its `_reopened`.

A Boundary Surface's network continues the faces beside its outer curves
as the [boundary surface](sweeps-surfaces.md#boundary_surface) says. In a
network with crossing curves, `g1` along the curves of a planar sketch
without `to_face` or `normal_to` is tangent to the sketch's plane, as in a
loop. Borders that the first way does not meet, or not within the limits
above (closed curves whose seams differ, curves with an uneven course), are
made a second way: the curves get one even course first
(`geometry/src/even_network.cpp`, `network_borders.cpp`; tests
`geometry.network_borders`, `cli.network_borders`).

## Match and fair trimmed faces

[match_surface](sweeps-surfaces.md#match_surface) also rebuilds faces with
holes and trims, along any chain of the face's edges, open or closed, all
of it or a part.

```json
{"type": "match_surface", "body": "F5.b0", "face": "F5:side(c1)", "target": "F7.b0",
 "openings": [{"opening": {"faces": ["F7:side(c2)"]}, "at": [[10, 0, 20]]}],
 "face_openings": [{"opening": {"faces": ["F5:side(c1)"]}, "at": [[10, 0, 12]]}],
 "continuity": "g2", "range": [0.25, 0.75], "target_range": [0, 1]}
```

| Field | Value |
|---|---|
| `face_edges`, `face_openings` | the edges of the face that move onto the target's chain: named ones and free edges ([Free edges](sweeps-surfaces.md#free-edges)), one chain of one boundary of the face. Left out: the side of the face nearest the target (its boundary taken apart where it turns by more than 15° in the face's parameters), a whole loop when the target's chain is closed |
| `range` | the part of an open chain that is matched: from and to a share of its length, 0 to 1, at least 0.01 apart. The shares count along the face's boundary, with the face on the left seen against its normal. Beyond the part the face returns to where it was, over at most a quarter of the chain; there no continuity is kept |
| `target_range` | the part of the target's chain that part meets, counted the same way along; left out: `range`'s shares |

- **The surface** is bent by the smoothest displacement over the face's
  parameters that meets the target (`geometry/src/surface_trimmed_match.cpp`)
  and refitted as a B-spline surface of degree 5 (7 for `g3`, more where
  the face's own is of a higher degree); its edges are the same curves in
  the parameters. So holes and the trims beside the chain keep their place
  in the parameters and ride along in space.
- **What stays**: the edges shared with other faces of the body, and the
  edges of the outer boundary that do not touch the chain, within 0.001 mm.
  Along those that do not touch the chain the face also keeps its tangent
  planes and curvatures (with `g3` also how they change), so that a border
  matched before stays G2; match a G3 border last.
  An edge beside the chain that no other face shares moves with the
  chain's end. An edge to match that joins another face of the body is
  refused unless it lies on the target already.
- **Pairing**: places of the two chains meet by their share of the length;
  corners (3° or more between two edges) that lie near each other meet;
  the ends of open chains that lie nearer each other are paired, and two
  closed chains start where all their pairs lie nearest each other. A
  closed chain only meets a closed one and has no `range`.
- **Check**: the result is measured against the target at 200 places or
  more: the gap (0.001 mm), the angle between the normals (0.05°), the
  curvature across (1 % of the larger, or 0.0001 / the size of both
  bodies) and its change (5 %, or 0.001 / the size squared). A match that
  misses one of them, moves an edge that stays, folds over itself or back
  over the target is refused in words, with the values measured in the
  detail; the design keeps the face as it was. Sides of untrimmed faces up
  to `g2` are measured alike (`measured` of
  [match_surface](sweeps-surfaces.md#match_surface)). A face that would swing far
  from where it was is refused too.
- **G3 onto a target whose own rate jumps** (a cubic spline face where its
  edge crosses the face's knots at a slant): no smooth face can follow a
  jump. The face made keeps between the target's least and largest rate
  within 2 % of the chain's length to either side; there it is G2, and the
  feature's information says so.

[fair_surface](sweeps-surfaces.md#fair_surface) smooths trimmed B-spline faces:
every control point that shapes the surface along one of the face's edges
is held, so the edges and the tangent planes along them stay exactly, with
`keep_edges` or without it. Where too few points are left over the face,
the net is refined first (the same surface, each span in up to 32 parts). A
face whose edges leave no point free is refused.

Tests: `geometry/tests/test_surface_trimmed_match.cpp`
(`geometry.surface_trimmed_match`), `core/model-tests/features-surface/src/trimmed_match_tests.rs`
(mock kernel), `tools/cli/tests/match_trimmed_faces.json`.

## G3, change of curvature

`continuity` `g3` of [match_surface](sweeps-surfaces.md#match_surface) and of
each end of [blend_surface](sweeps-surfaces.md#blend_surface): tangent, of the
same normal curvature across the edge, and that curvature also changes
across the edge at the same rate (the derivative by length of the
curvature of the section square to the edge). A curvature comb then runs
on without a corner. A blend with a `g3` end is of degree 7 across; it is
measured against both ends (the rate within 5 % of the larger, or 0.001 /
the size of both bodies squared) and refused in words where it misses.
Every other `continuity` (patch, boundary_surface) refuses `g3`: those
surfaces meet their neighbours up to G2. The
[edge_continuity](construction-measure.md#continuity-analysis) query tells G3 apart
from G2 when it is given `curvature_rate`. The `.solidcraft` import maps
`g3` of a blend and a match.

Code: `geometry/src/surface_blend_g3.cpp`, `surface_contact.cpp` (the rate
of a surface at a point), `surface_trimmed_match.cpp`. Tests:
`geometry.surface_trimmed_match`, `tools/cli/tests/surface_g3.json`.

## Edit Surface and Refit Surface

Two features of the control net of a face of a surface body: its control
points moved (`edit_surface`), and the face refitted with chosen degrees
and patch counts (`refit_surface`). The body keeps its id, the face its
name and its trims (the same curves in its parameters); the other faces
stay as they are. A query, `surface_poles`, reads the net.

The net of a face:

- a B-spline or Bezier surface's own: over the whole surface where the
  face is trimmed inside it (`trimmed`), cut to the face where the face is
  bounded by the surface's parameter lines alone;
- of any other surface a B-spline surface over the face's parameter range,
  the same surface exactly, with weights, for planes, cylinders, cones,
  spheres, tori, extruded and revolved surfaces, and within 0.0005 mm for
  the rest (`deviation`);
- closed in a direction in which the face closes on itself (`closed`): it
  has no first and last row there, and no border to lock.

Control points are numbered from 0, `u` first.

### edit_surface

```json
{"type": "edit_surface", "body": "F2.b0", "face": "F2:offset(F1:side0)", "net": [6, 5],
 "degree": [2, 3], "patches": [3, 2],
 "rebuild": {"v_degree": 3, "v_patches": 2},
 "moves": [{"u": 1, "v": 2, "offset": [0, 0, 5]},
           {"v": 3, "offset": [1, 0, -2], "radius": 15, "falloff": "linear"}],
 "locks": {"v_start": "g1", "v_end": "g0"}}
```

- `face`: the body's only face when left out.
- `rebuild` (`u_degree`, `v_degree`, `u_patches`, `v_patches`, each left
  out keeps the face's own): the net is rebuilt first, as Refit Surface
  does, its edges kept at least G0, trims too; where that is a fit the feature's
  information tells how far the net lies from the face.
- `net`: the control points in u and in v of the net the moves were made
  on. When what comes before the feature changes the face, the moves are
  made on its new net; when they change the size of the net the feature
  fails and says both sizes.
- `degree`, `patches` (optional, each in u and in v): those of the same net,
  as the `surface_poles` query gives them. Nets of one size may differ in
  them (6 points: 3 patches of degree 3, or 1 of degree 5), and the moves
  would take other places of the face: with them the feature fails then and
  says both. Give them always; without them (designs saved before) only the
  size is compared.
- `moves`: at least one. `u` and `v` name a control point, only `u` the row
  of every `v`, only `v` the row of every `u`. `offset` (mm) is in the
  body's coordinates. With `radius` (mm; 0, the default: none) the control
  points within it of the moved ones follow by a share that ends there,
  by their distance on the net before any move: `smooth` (the default,
  level at both ends) or `linear`. Moves add up, in any order. Offsets are
  numbers, not parameters.
- `locks`: at a side (`u_start`, `u_end`, `v_start`, `v_end`) the rows of
  control points that stay: one for `g0` (the border), two for `g1` (also
  its tangent planes), three for `g2` (also its curvature across). Points
  that follow a move skip locked ones. The sides are those of the net: on a
  trimmed face a side without an edge of the face is refused, since a lock
  there holds nothing of it. `trims: true` holds the trimmed edges inside
  the net, with their tangents and curvature: every control point that
  shapes the face along them. A coarse net may have none left to move;
  `rebuild` with more patches gives some.

The exact net of a round face is only tangent between its arcs by where
its control points lie: a single one moved creases the face there. A
`rebuild` with patches round it (degree 3, 16 patches) is smooth. On a
rational net a control point's move changes the surface by the
offset times its share there, w N / sum(w N): the weights stay. A side
collapsed to a point (a sphere's pole) moves as one point.

Refused in words: a move of a locked control point; a lock in a closed
direction; a control point the net does not have; moves that would take
an edge off a face joined to it by more than 0.001 mm (lock that side, or
unstitch first), measured from that face, so that small moves of several
features do not add up; moves that leave the face no area, fold it back onto
itself or turn it over onto its other side; a result that crosses itself at
its border or trims; a solid.

### refit_surface

```json
{"type": "refit_surface", "body": "F2.b0", "face": "F2:offset(F1:side0)", "u_degree": 3, "u_patches": 16,
 "v_degree": 3, "v_patches": 1, "borders": "g1", "tolerance": 0.01}
```

- `u_degree`, `v_degree`: 1 to 9; `u_patches`, `v_patches`: 1 to 100; each
  left out keeps the face's own.
- Raising degrees keeps the surface exactly, with its weights. So do more
  patches where the net is one smooth spline without weights that way: they
  split the face's own patches, the longest first. Anything else (a lower
  degree, fewer patches, other patches round a cylinder or where the net
  has creases) is a least-squares fit without weights, smooth across its
  even patches. A closed direction stays closed. The fit keeps the face's
  own parameters: a round face that is already a net with weights (an exact
  Edit Surface or a raised degree before) runs unevenly between its arcs
  and needs about 48 patches of degree 3 round it where the cylinder itself
  needs 16. Rebuild such a face first, then edit it.
- `borders`: what every edge of the face keeps: `free` (the default), `g0`,
  `g1` or `g2`, which take 1, 2 and 3 rows of control points at each open
  side that has an edge. A trimmed edge inside the net is not held by rows:
  it must come out right by the fit. Refused when the net has too few rows
  for that, or when the fit misses it at a side or a trim: 0.001 mm, 0.05
  degrees, 1 % of the curvature (or 1e-4 over the size of the net), each
  point against the nearest one of the old edge.
- `tolerance` (a parameter, mm; left out: any distance): refused, with the
  distance reached, when the rebuilt face lies farther than it from the
  face.

The feature's information tells the net's size and the largest distance
between the new face and the old one, measured both ways in every patch of
the old and of the new net, and between its edges and the old ones (a trim
can slide along a surface that hardly changes). A face that is no net
itself and only nearly becomes one (an offset face) tells that distance also
where degrees alone are raised. An edge joined to another face must stay
within 0.001 mm of that face.

### The surface_poles query

```json
{"query": "surface_poles", "body": "F2.b0", "face": "F2:offset(F1:side0)"}
{"query": "surface_poles", "feature": "F3"}
```

With a body: also `rebuild`, `locks`, `net`, `degree`, `patches` and `moves`
as an Edit Surface has them, and `before` (a feature: the body as it was before it). With
`feature`, an Edit Surface: its own net and moves, on the body before it.

```json
{"body": "F2.b0", "degree": [2, 3], "net": [6, 5], "patches": [3, 2],
 "closed": [true, false], "rational": true, "trimmed": false,
 "knots": [[…], […]], "multiplicities": [[…], […]],
 "poles": [[[x, y, z], …], …], "weights": [[…], …], "locked": [[…], …],
 "moved": [[[x, y, z], …], …], "deviation": 0}
```

`poles`, `weights`, `locked` and `moved` have a row for each `u`; `moved`
(the control points after the moves) is there when there are moves. In
the body's coordinates, mm. `deviation` is the largest distance of the
net's surface before the moves from the face.

Code: `geometry/include/mitcad/geometry/surface_poles.hpp`
(`geometry/src/surface_net.cpp`, `surface_poles.cpp`),
`core/ffi-kernel/src/kernel/surface_poles.rs`,
`core/cpp/bridge/surface_poles.cpp`, `core/model-base/src/surface_poles.rs`,
`core/model/src/features/edit_surface.rs`, `refit_surface.rs`,
`core/model-api/src/surface_poles.rs`. Tests: `geometry.surface_poles`
(`geometry/tests/test_surface_poles.cpp`),
`core/model-tests/features-surface/src/surface_poles_tests.rs`,
`cli.edit_surface`, `cli.refit_surface`.

## Laws, Variable Offset and Section Surface

A **law** is a value that changes along something: given at two positions
or more, from 0 to 1 and in increasing order, and running between them.

```json
{"points": [{"at": 0, "value": "5 mm"}, {"at": 0.4, "value": "w"}, {"at": 1, "value": 2}],
 "between": "smooth"}
```

`at` is a number; `value` is a value of the feature as any other (a number,
an expression, a parameter). `between` is `linear` (the default: in
proportion) or `smooth` (3 x^2 - 2 x^3, level at every position). Before
the first position and after the last the value stays.

### Laws of ruled_surface

```json
{"type": "ruled_surface", "body": "F2.b0", "edges": ["E{…|…}"], "mode": "angle",
 "distance_law": {"points": [{"at": 0, "value": 4}, {"at": 1, "value": 10}]},
 "angle_law": {"points": [{"at": 0, "value": "0 deg"}, {"at": 1, "value": "90 deg"}], "between": "smooth"},
 "reverse_laws": false, "both_sides": true}
```

[ruled_surface](sweeps-surfaces.md#ruled_surface) takes `distance_law` in place
of `distance` and, in the `angle` mode, `angle_law` in place of `angle`.
The positions are shares of the length of each chain of edges, corners
included: a law runs on over them. A chain runs with the face beside it on
its left, seen against that face's normal; a closed one from the start of
its first edge in `edges`; `reverse_laws` counts from the other end (a
closed chain the other way round from the same start). With
`both_sides` a second strip lies opposite the first, each of its lines the
other's continued except near mitred corners: faces `<feature>:opposite(<edge>)` and
`<feature>:opposite_corner(<vertex>)`.

The strip's lines are straight and square to the edges, each as long as
the law says there. Neighbouring strips share their edge. On an edge with a
mitred corner the lines lean to meet the neighbour's, evenly less from the
corner to where a `linear` law bends or to the edge's other end. The
strip's far border still keeps the width and the angle, measured square to
the edge:

- On the outside of a corner, right up to the edge's end.
- On the inside, up to where the two borders cross; the rest of the edge
  has no full width, as the neighbour cuts it off. Where the borders do not
  cross but pass each other in space (an angle or a width that changes with
  an angle other than the tangent one, a curved face, different faces beside
  the two edges), no strips can both meet and keep their laws: they are
  brought together evenly, and the width and the angle leave the laws within
  twice the strip's width of the corner (or twice the length its border
  stops short of the edge's end, where that is more; at most the edge).
  `corners: "round"` keeps them everywhere.

Strips on both sides of mitred corners, off the tangent plane and with a
width or an angle that changes, do not run into each other smoothly along
the whole edge; Thicken refuses them together. Make each side a feature of its own (`flip`) to thicken it.

One closed edge with a corner where it closes is mitred (or rounded) there
too when a law is given, in two faces; without a law its strip stays open
at the corner.
A face ends where a `linear` law bends. The strip is within 0.0001 mm of
its lines.

Refused: both a value and its law, or neither; an `angle_law` in another
mode; `reverse_laws` without a law; fewer than two positions, positions
out of order or outside 0 to 1; a width of 0 or less; a closed chain whose
law is not the same at 0 and at 1; a strip that folds over itself (wider
than the edges' curve inwards); strips that do not meet within 0.0001 mm at
a corner; a direction that runs along an edge, or an
angle measured from one that lies in the face's plane at an edge. Without the new fields the feature is made
as before.

### variable_offset

```json
{"type": "variable_offset", "body": "F2.b0", "face": "F2:end(r{…})",
 "corners": {"u0v0": 1, "u1v0": 2, "u0v1": -1, "u1v1": "t", "between": "smooth"}}
{"type": "variable_offset", "body": "F2.b0", "face": "F2:end(r{…})", "along": "v",
 "law": {"points": [{"at": 0, "value": 1}, {"at": 1, "value": 3}]}}
```

A new surface body: a face of a solid or a surface body (`face`; the
body's only face without it) with every point moved along the face's
normal by the distance there, against it where negative. The distances are
given at the four `corners` of the face's range in its parameters U and V
(`u0v0` the least of both, `u1v0` the greatest U and the least V, …), in
proportion between them along U and V or `smooth` (level at the sides); or
as a `law` `along` `u` (the default) or `v`, the same all across. The
range is the box round the face's trim curves. The face keeps its trims: the
same curves in its parameters. Its name is `<feature>:offset(<face>)`, in
pieces (`#k`) where a linear law bends. The body is not changed.

The surface is within 0.0001 mm of the distances, measured between the
places it is fitted through. Refused in words: both or neither of
`corners` and `law`; `along` with `corners`; a distance as large as the
radius the face is curved with on that side; different distances where the
face closes on itself (a whole tube along its round) or along a side that
is one point (a sphere's pole); a face with a crease.

### section_surface

```json
{"type": "section_surface", "shape": "arc", "spine": {"sketch": "F1", "curves": ["c1"], "chain": true},
 "start": {"body": "F2.b0", "edges": ["E{…|…}"]}, "end": {"sketch": "F3", "curves": ["c2"]},
 "radius": 12, "flip": false}
{"type": "section_surface", "shape": "conic", "spine": {…}, "start": {…}, "end": {…}, "apex": {…}, "rho": 0.4}
```

A new surface body whose section in every plane square to the `spine` runs
from the `start` to the `end` guide. The spine and the guides are chains
as a [boundary_surface](sweeps-surfaces.md#boundary_surface)'s curves: sketch
curves (`sketch`, `curves`, `chain`), planar or 3D, or a body's edges
(`body`, `edges`, `openings`, `face`); no points, `portions` or
`continuity`. The `shape` of the sections:

- `line`: straight;
- `arc`: through a third guide `middle`, or of a `radius` (more than 0),
  the shorter arc; `flip` the one that bulges to the other side;
- `conic`: two of the `apex` guide (where the tangents at both ends meet),
  the `shoulder` guide and `rho` (more than 0, less than 1: below 0.5 an
  ellipse, 0.5 a parabola, above a hyperbola). With an apex the conic runs
  through the shoulder; with `rho` the shoulder is its point farthest from
  the line between its ends;
- `cubic`: `start` and `end` are edges of a body, and the section leaves
  each tangent to the face beside it (`face` where an edge lies between
  two), each end pulled by a third of the distance between the guides.

The guides may run on past the spine's ends, either way round. The
surface's faces are `<feature>:section`, split (`#k`) where the spine's
curvature jumps (a line into an arc) or a guide has a corner; none of the
bodies is changed. The surface is within 0.0001 mm of its sections,
measured between the places it is fitted through.

Refused in words: a guide that ends before the spine, turns back or runs
along a section's plane; a spine with a corner; guides that meet; sections
that cross each other (on the inside of the spine's bend, farther from it
than its radius); a middle guide in line with the others but not between
them; a radius less than half the distance between the guides (the least
one is named); an apex in line with the guides; a shoulder outside the
triangle of the ends and the apex; fields of another shape.

Code: `geometry/include/mitcad/geometry/law.hpp`, `variable_offset.hpp`,
`section_surface.hpp` (`geometry/src/law_extension.cpp`,
`variable_offset.cpp`, `section_surface.cpp`, `surface_fit.cpp`),
`core/ffi-kernel/src/kernel/surface_laws.rs`, `core/cpp/bridge/surface_laws.cpp`,
`core/model-base/src/surface_laws.rs`,
`core/model/src/features/ruled_surface.rs`, `variable_offset.rs`,
`section_surface.rs`. Tests: `geometry.law_extension`,
`geometry.variable_offset`, `geometry.section_surface`,
`core/model-tests/features-surface/src/surface_laws_tests.rs`,
`cli.law_extension`, `cli.variable_offset`, `cli.section_surface`.

## Face Blend and Deform Body

Two features: a sheet a ball sweeps rolling between faces that need not
share an edge (`face_blend`), and a whole body carried through a
deformation of space (`deform_body`).

### face_blend

```json
{"type": "face_blend",
 "first": {"body": "F2.b0", "faces": ["F2:offset(F1:top)"]},
 "second": {"body": "F4.b0", "faces": ["F4:offset(F3:side0)"], "side": "front"},
 "radius": 4, "trim": true, "stitch": true}
{"type": "face_blend", "first": {…}, "second": {…},
 "law": [{"position": 0, "radius": 3}, {"position": 0.5, "radius": "r"}, {"position": 1, "radius": 3}],
 "smooth": true, "rho": 0.4}
```

- `first`, `second`: a `body` and one or more of its `faces`, the same body
  or two. Several faces are a chain: beside each other, and tangent where
  the ball passes from one to the next.
- `side`: the side of the faces the ball rolls on: `auto` (the default: the
  one most of the other faces lie on), `front` (the one their normals
  point to) or `back`.
- `radius` (a parameter, mm), or `law`: two or more radii at rising
  `position`s, shares from 0 to 1 of the length of the path of the ball's
  centre (that of a ball of the mean radius); before the first and after
  the last the radius stays. It changes evenly between two positions, or
  with `smooth` softly, level at each. `reverse` counts the positions from
  the path's other end. A path that closes on itself needs the same radius
  at both ends of the law.
- `rho` (a parameter, above 0 and below 1): the sections are conics
  tangent to the faces at the ball's contacts, instead of arcs; 0.5 is a
  parabola.
- `trim`: the faces are cut along the blend, and what lies past it, seen
  from the blend, goes, with the faces that hang on nothing else. Only the
  faces given are cut: another face of the body across the blend's end (a
  box's side wall) stays whole, joined to what is left of them and open
  toward the blend. Surface bodies only. `stitch` (needs `trim`): all
  becomes the first body; a second body is consumed.
- Fields left out are not saved: `side` auto, no `smooth`, `reverse`,
  `rho`, `trim`, `stitch`.

Without `stitch` the blend is a new surface body `<feature>.b0`; with
`trim` alone the bodies keep their ids. Its faces are `<feature>:blend`
(`#2`, … for more than one).

The blend ends where the ball runs off the faces: from where it leaves the
one side to where it leaves the other, when these lie at most three radii
apart; farther apart it ends square to the path, which the feature's
information tells and `trim` refuses. Where the ball has several paths
between the faces the longest is taken, and told.

The sheet meets the faces within 0.001 mm and 0.05 degrees; the
geometry tests measure below 0.00001 mm.

Refused in words: a radius with which no ball touches both faces, too
large or too small; a ball that does not fit into a hollow of a face, or
passes over an edge where two faces of a chain meet at an angle; a path
that turns more tightly than the ball is round, over which the blend would
pass through itself (round the narrow ends where a pipe leans through a
plane); two parts of the blend that pass through each other, as in a narrow
neck; faces that meet at less than 0.09 degrees; a trim whose border cannot
be laid on the faces within 0.005 mm, as at times round a freeform face that
closes on itself (without `trim` the blend is made); faces of
one body that would need the ball on their front and on their back; a trim
of a solid, or where the blend does not reach across the faces; the same
face on both sides.

### deform_body

```json
{"type": "deform_body", "body": "F1.b0",
 "shape": {"type": "bend", "axis": "z", "toward": "x", "angle": "30 deg"}}
{"type": "deform_body", "body": "F1.b0",
 "shape": {"type": "pull", "points": [
   {"point": {"point": [30, 20, 0]}, "offset": [0, 0, 1], "distance": "lift", "radius": 18, "falloff": "round"}]},
 "keep": [{"low": [44, 0, -1], "high": [60, 40, 1], "transition": 6}]}
```

- `body`: a surface or a solid body. It keeps its id, its faces keep their
  names and their neighbours.
- `shape`, one of:
  - `pull`: `points`, each a `point` (a vertex, a construction or sketch
    point, or a fixed point) moved by `offset` (mm, numbers in the
    component's coordinates), or by `distance` (a parameter) in the
    direction of `offset`. What lies within `radius` (a parameter) follows
    by a share that ends there with its curvature: `falloff` `smooth` (the
    default: half of it at half the radius), `round` (most of it kept until
    near the radius) or `sharp` (gone soon beside the point). Pulls add up.
  - `bend`: the axis becomes an arc of `angle` toward the direction
    `toward` (a line; its part square to the axis). The plane through the
    axis square to `toward` keeps its lengths.
  - `twist`: turned about the axis, by `angle` at the end.
  - `taper`: `scale` times as large across the axis at the end.
  - `stretch`: `scale` times as long along the axis.
- `axis`: as a pattern's, a free straight edge of a surface body too.
- `from`, `to` (parameters, mm along the axis from its point; both or
  none): the part deformed; none: from where the body begins to where it
  ends. What lies before it stays, what lies behind it moves as its end
  does.
- The amount grows evenly over the range, or with `smooth` softly from and
  to nothing. An even twist, taper or stretch would crease a body where
  its range starts or ends inside it: refused, `smooth` makes it. An even
  bend may start and end inside: it is tangent there.
- `keep`: boxes along the axes (`low` to `high`, mm) in which nothing
  moves; the deformation sets in over `transition` (a parameter) round
  each.

Every face is made anew within 0.001 mm of the exact image and with it its
edges; a face that moves as a whole keeps its surface, a plane that stays
plane stays one. A larger deviation than 0.0001 mm is told in the
feature's information.

Refused in words, with the place: a deformation that folds the body or
turns it inside out (too tight a bend, a pull too steep for its radius: a
`smooth` one along a face folds past the radius / 1.875); parts of the body
that come to pass through each other (the straight ends beside a bend of 270
degrees, two fins close together; points that lay less than 0.01 mm apart,
or less than twenty times what the faces are off each other, are not looked
at, nor crossings less deep than about a thousandth of the body's size;
where a body is too large to tell, a warning says so);
one no face follows within 0.001 mm; a bend of a full turn or more; a
`toward` along the axis; a range that does not reach the body.

When a design is turned (`reorient_design`) offsets and kept boxes turn
with it.

Code: `geometry/include/mitcad/geometry/face_blend.hpp`, `deform_body.hpp`
(`geometry/src/face_blend.cpp`, `deform_body.cpp`, `smooth_fit.cpp`),
`core/ffi-kernel/src/kernel/face_blend.rs`, `deform_body.rs`,
`core/cpp/bridge/face_blend.cpp`, `deform_body.cpp`,
`core/model-base/src/face_blend.rs`, `deform_body.rs`,
`core/model/src/features/face_blend.rs`, `deform_body.rs`. Tests:
`geometry.face_blend`, `geometry.deform_body`,
`core/model-tests/features-surface/src/face_blend_tests.rs`,
`deform_body_tests.rs`, `cli.face_blend`, `cli.deform_body`,
`cli.surface_self_crossing`.

## Highlight lines, section curvature and surface deviation

Three more [surface quality analyses](construction-measure.md#surface-quality-analyses): kept with
`add_analysis`, edited, shown and saved as those are, with their `bodies`
and `faces`, and answered by the same `surface_analysis` query.

```json
{"cmd": "add_analysis", "def": {"type": "highlight", "bodies": ["F2.b0"], "direction": "x", "count": 16}}
{"cmd": "add_analysis", "def": {"type": "section_curvature", "bodies": ["F2.b0"], "direction": "y", "count": 7}}
{"cmd": "add_analysis", "def": {"type": "surface_deviation", "bodies": ["F2.b0"], "against": "F4.b0", "tolerance": 0.05, "bands": [0.1, 0.5]}}
{"query": "surface_deviation", "bodies": ["F2.b0"], "against": "F4.b0", "tolerance": 0.05}
```

| Type | Field | |
|---|---|---|
| `highlight` | `direction`, `occurrence` | from the bodies to the lights, as a Zebra's |
| | `angle` | the light lines turned about the direction, degrees (default 0: along X for lights above) |
| | `count` | light lines, 1 to 100 (default 12) |
| | `spacing` | between two lines, mm; left out: the bodies' extent across the lines over `count` |
| | `distance` | from the middle of the bodies' box to the lights, mm; left out: the box's diagonal |
| | `width` | of a light's band, mm, less than the spacing; left out: half the spacing |
| `section_curvature` | `direction`, `occurrence` | the planes' normal, as a Zebra's direction |
| | `count` | planes, 1 to 100 (default 5) |
| | `spacing` | between two planes, mm; left out: the bodies' extent along the direction over `count` |
| | `start` | the first plane's place along the direction from the design's origin, mm; left out: the planes are centred on the bodies |
| | `teeth` | of the comb on each curve, 2 to 1000 (default 50) |
| | `size` | the longest tooth, times a quarter of the diagonal of the bodies' box (default 1) |
| `surface_deviation` | `against` | the body the distance is measured to, another one |
| | `against_faces` | only to these faces of it |
| | `tolerance` | the distance allowed either way, mm (default 0.1) |
| | `bands` | up to 10 more distances that part the area, mm |
| | `limit` | the colors' full strength, mm; left out: the largest found |
| | `spacing` | the longest distance between measured points, mm; left out: a fortieth of the faces' extent |
| | `accuracy` | how well the distance is resolved between the points, mm; left out: a twentieth of the tolerance |

**Highlight lines.** A point of a face belongs to a light line when the
line along the face's normal there, taken both ways, meets it; to its band
when that line passes the light at most half the `width` away. Across an edge the
lines jump, across a tangent joint they kink, across a curvature continuous
one they run on smoothly. The query gives the lines as curves on the
surfaces, found to 1e-9 mm of the light, with chords within `deviation`;
a closed line smaller than the faces' triangles can be missed. The bands
are cut out of the triangles.

**Section curvature.** The curves are the exact sections of the surfaces,
joined across faces. At each point the curvature is that of the plane
curve itself, positive where it bulges out of the material, negative where
it is hollow; a plane lying in a flat face gives the face's border. At a
joint the angle, the difference of curvature and the continuity reached
(`g0`, `g1`, `g2`, by 0.1° and 2 % of the larger curvature) are told. An
inflection is where the bend turns from one side to the other, straight
stretches passed over; a corner is none, nor is a ripple that stands off
its chord by less than 0.0001 mm, which fitted surfaces have.

**Surface deviation.** From points on triangles over the faces to the
nearest point of the other body's faces, wherever that is: inside a face,
on an edge or at a corner. Positive outside the material; at an edge or a
corner the side is told by all the faces that meet there. The points lie
at most `spacing` apart and are set closer until the distance half way
between two of them is within `accuracy` of their mean; the largest and
the smallest are refined on the exact surfaces. What is narrower than
`spacing` can be missed. Mean and RMS are weighted by area. Where the
nearest point is on an open border of the other body and the way to it is
not square to its face, there is nothing to measure to: that area is told
as `past_area` and takes no part in the numbers. A deviation of exactly the
tolerance or a band's limit is within it, above and below alike. After
200 000 points on a body the search ends with `complete` false and the difference left in
`resolved`.

The query `surface_analysis` ([Surface quality analyses](construction-measure.md#surface-quality-analyses))
answers for these three with `type`, and per type: **highlight** `direction`, `along`, `across`, `center` (the row of
lights), `lines`, `spacing`, `distance`, `width` (as used), `bodies`:
[{`body`, `name`, `faces`, `triangles`: {`dark` (lit), `light`}, `dark_area`,
`light_area` (mm²), `count`, `curves`: [{`line`, `face`, `closed`, `points`,
`normals`}]}], the totals and `curves` (their count); **section_curvature**
`direction`, `places` (along the direction), `origins`, `spacing`, `scale` (mm
per 1/mm: a tooth is its curvature times this), `bodies`: [{`body`, `name`,
`count`, `length`, `inflections`, `least_smooth`, `largest`, `largest_at`,
`curves`: [{`plane`, `closed`, `length`, `largest`, `largest_at`,
`smallest_radius`, `inflections` (points), `inflection_count`, `joints`:
[{`at`, `angle` (degrees), `curvature_difference`, `curvature_share`,
`continuity`}], and with `geometry` `points`, `normals`, `curvatures`,
`teeth`}]}], and the totals; **surface_deviation** `against`, `against_name`,
`tolerance`, `accuracy`, `limit`, `automatic`, `area`, `past_area`, `mean`,
`mean_magnitude`, `rms`, `within` (share within the tolerance), `bands`:
[{`from`, `to` (null: without end), `area`, `share`}], `largest`, `smallest`:
{`value`, `at`, `nearest`, `face`, `body`}, `points`, `triangles`, `complete`,
`bodies`: the same per body with `spacing`, `resolved` and `mesh`:
{`positions`, `indices`, `values` (null past a border)}

| Query | Fields | Result |
|---|---|---|
| `surface_deviation` | the fields of the definition without `type`; `geometry` (false) | as `surface_analysis` for a deviation |

Refused in words: neither a body nor a face, settings out of range, a body
measured against itself, reference faces of another body, a mesh body's
faces. When a design is turned (`reorient_design`) the directions turn with
it.

Code: `geometry/include/mitcad/geometry/surface_deviation.hpp`,
`highlight_lines.hpp`, `section_curvature.hpp` (and their `.cpp`,
`nearest_on_faces.cpp`, `meshed_faces.cpp`),
`core/ffi-kernel/src/kernel/surface_inspection.rs`,
`core/cpp/bridge/surface_inspection.cpp`,
`core/model-base/src/surface_inspection.rs`,
`core/model/src/surface_inspection_values.rs`,
`core/model/src/document/surface_inspections.rs`,
`core/model-api/src/surface_inspection.rs`. Tests:
`geometry.surface_deviation`, `geometry.surface_lines`,
`core/model-tests/analysis/src/surface_inspection_tests.rs`,
`cli.surface_deviation`, `cli.surface_lines`.

## Free-form fits of a scan

`mesh_fit_surface` ([Fit Surface](import-export.md#fit-surface-mesh_fit_surface)) with
`"surface": "bspline"` and one of these settings fits a bicubic surface to
a free-form region, folded ones too. Without any of them the definition is
fitted as before: 4 to 12 control points over the mean plane.

```json
{"type": "mesh_fit_surface", "body": "F2.b0", "surface": "bspline", "tolerance": 0.02, "refine": true}
{"type": "mesh_fit_surface", "body": "F2.b0", "surface": "bspline", "tolerance": 0.02,
 "u_points": 24, "v_points": 16, "base": "cylinder", "smoothing": 100, "trim": true}
```

- `u_points`, `v_points` (parameters, whole numbers from 4 to 64, both or
  none): the control points along u and along v. u runs along the longer
  side of the region laid flat, round the axis over a cylinder or a cone
  (but along the smallest rectangle round the region where one along the
  axis is more than a quarter larger).
- `refine`: more control points, from the chosen ones on where they are
  given, until every vertex lies within `tolerance`. Settings without
  `u_points` refine as well.
- `base`: what the region is laid flat over: `auto` (the default), `plane`
  (its mean plane), `cylinder`, `cone` (fitted to it) or `mesh` (its own
  triangles: a harmonic map into a rectangle between its four corners, or,
  without four corners or where that is too uneven, as true to length as
  the triangles allow). `auto` takes the plane where the triangles lean
  less than about 72 degrees against it, then the cylinder or cone, then
  the triangles.
- `smoothing` (a parameter, more than 0, 1 when left out): the weight of
  the bending energy in the least-squares fit. At 1 only waves shorter than
  about half the distance of two control points are flattened; 16 times the
  weight doubles that length.
- `trim`: the surface trimmed to the region's outer border by smooth
  curves on it, whole between the border's corners, within `tolerance` of
  the border's vertices where a smooth curve can be, and of its sides
  between them (but for the bulge of a round line, or of the surface, from
  one vertex to the next). Through the vertices alone where that does; else,
  with few vertices, along the sides themselves with a corner at each clean
  turn of 12 degrees or more. The
  distance told is the largest from the mesh's own border, vertices and
  straight sides. Holes are bridged.
  Untrimmed, the surface goes on to the rectangle round the region laid
  flat.

The vertices move to their nearest points of the surface between fits. The
refinement stops above the tolerance when the vertices' distances no longer
go together from neighbour to neighbour and more control points do not
make them less (noise), when there would be more than one control point for
two vertices, or at 64 by 64. The surface is made then, with a warning that
says which it was: `… what is left is the mesh's own noise, about 0.029 mm
(RMS), which more control points would only follow`. Noise that goes
together over many triangles (a scanner's waves) is not told from shape.

Single vertices that stand out of the mesh round them by more than three
times `tolerance` and eight times as far as those, and the mesh as a
rule, vary are left out of the fit and of the distances told, with a
warning: `1 point of the mesh stands 4.8 mm out of the mesh round it;
the surface is fitted without it`. When they are more than one in fifty
the mesh is taken as it is.

The surface that is kept (what lies within the border when trimmed) is cut
into triangles, four steps to a knot span. Where they cross the surface is
refused. Where it turns by more than 15 degrees from step to step beyond the
mesh's own sharpest edge it ripples, as with few control points one way and
many the other: a warning, over 60 degrees a refusal. The messages advise
`trim` where the trimmed surface is free of it.

Information: `Fitted a B-spline surface of 14 by 10 control points over a
cylinder; the mesh's points lie up to 0.0045 mm from it, 0.0005 mm on
average (RMS 0.0008 mm)`, `Trimmed to a smooth curve within 0.009 mm of the
region's border`, `The surface bridges 1 hole of the region`. Where the
border or the surface curves so much from vertex to vertex that the mesh's
straight sides lie farther from the curve than the tolerance, the second
adds `: it keeps the tolerance at the mesh's points; between them the mesh's
straight sides cut across the curve`.

Refused in words: these settings with another `surface`; a region that is
closed, open at two ends, has a handle, is in several pieces, closes in on
itself too far or, over `mesh`, has too many triangles (about 200000); a
chosen base the region folds over or goes all the way round; a mesh that is
no single sheet; a fitted surface or border curve that would cross itself; a
fitted surface that ripples or folds between the mesh's points.

Code: `core/model-leaves/src/mesh_tools/freeform/` (`map.rs` lays flat, `net.rs`
fits, `border.rs` trims, `sound.rs` looks for crossings and ripples,
`stray.rs` for stray points, `band.rs` solves),
`core/model/src/features/mesh_fit_freeform.rs`; the kernel builds the face
with `Kernel::boundary_body`. Tests: `mesh_tools::freeform::tests` (exact
shapes sampled as meshes, the surface measured against the shape),
`mesh_fit_freeform_tests` (mock kernel), `cli.mesh_fit_freeform` and its
`_reopened` pair (OCCT).
