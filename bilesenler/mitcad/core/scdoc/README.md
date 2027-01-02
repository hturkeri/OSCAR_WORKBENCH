# SpaceClaim documents

`mitcad-scdoc` reads SpaceClaim's documents without SpaceClaim: `.scdoc`,
and the `.scdocx` and `.dsco` of newer versions. `Design::open` gives the
parts, the components that place them, the bodies as the neutral B-rep
model of `core/asm` in millimetres, their names and colours, and the named
selections. The geometry kernel builds the bodies
(`core/ffi/src/kernel/scdoc.rs`); `import_file` brings them in
([mihad-additions.md](../model-api/src/reference/mihad-additions.md#spaceclaim-import)).

    cargo run -p mitcad-scdoc --bin mitcad-scdoc-inspect -- <file>...
    cargo run -p mitcad-scdoc --bin mitcad-scdoc-inspect -- --write-test <out.scdocx>

**Method.** Black-box only: the documents were unpacked, compared and
checked against geometry (vertices on their curves and surfaces, closed
loops, valid OCCT solids). The areas and volumes of the bodies OCCT built
were compared with those of the display triangles that SpaceClaim keeps in
the same document. The node layouts of Parasolid XT follow the published
XT format reference. No code of the programs or of other readers was used,
and no document is kept in this repository: the tests write their own
(`src/testfile.rs`, `core/scxt/src/testfile.rs`).

## The package

A zip in the Open Packaging Conventions. What the reader uses:

| Entry | Contents |
|---|---|
| `SpaceClaim/document.xml` | Parts, bodies, components, layers, captions, colours, named selections |
| `SpaceClaim/versions.xml` | The GUIDs of the document's versions, in order |
| `SpaceClaim/Geometry/part<n>bodies.sab` | The bodies of a part, ACIS SAB (`.scdoc`) |
| `SpaceClaim/Geometry/part<n>bodies.x_b`, `allpartbodies.x_b` | The bodies, Parasolid XT binary (`.scdocx`, `.dsco`) |

`SpaceClaim/Graphics/facets.bin` holds the display triangles; it is not
read. A lightweight document has its geometry in `partition0.stride`
instead of an `.x_b`: not read, a warning.

## document.xml

- An element's id is `<version>:<number>`, `<version>` the index of a GUID
  in `versions.xml`. A reference (`refId`) is `<GUID>:<number>`.
- `PartDef` holds the part's `NominalBodyDef`s (bodies) and
  `ComponentDef`s. A component's `source` refers to the part placed; its
  `trans` is a 4 by 4 matrix by row, in metres. A part of the type
  `BeamProfile` is the section of beams and is left out.
- `RootCaptionDef` names the document's own part, `CaptionDef` every other
  object: `subjectId` and `name`.
- A body's `color` (`r, g, b` in bytes) wins over the `color` of its
  layer (`layerId`, `LayerDef`). `FaceColorDef` colours one face.
- `NamedSelectionDef` has a `name` and `objects`, references to bodies,
  faces, edges, points or beams. Only bodies and faces are taken.

SpaceClaim models directly: there is no feature history to read. Not read:
sketches and curves, beams, dimensions, assembly conditions, materials and
the hidden state of objects.

## ACIS SAB

`core/asm` reads it ([ASM_FORMAT.md](../f3d/ASM_FORMAT.md): the same
format under its older magic). What newer files (version 31) have beyond
that:

- After the header's three doubles, a boolean and a string. True: names
  are numbered. A name is written once as `<name>%<number>`, the number 4
  bytes after the percent sign, and later as `%<number>`. The names of
  string attributes share the numbering, with the number in digits.
- One more integer in the header of every entity, after the history id;
  one more before a body's lump.
- Shorter names of some subtypes: `exactsur`, `cylsur`, `rotsur`,
  `helixcur`.
- 1000 mm per unit (metres).
- The ids of `document.xml` are string attributes named
  `ATTRIB_XACIS_NAME` on bodies, faces, edges and vertices.

## Parasolid XT

`core/scxt` reads the binary form, neutral (`PS`, big-endian) and
little-endian (`B`), of schemas with embedded node descriptions
(`SCH_<version>_<schema>_13006`). `src/file.rs` describes the bytes. What
took finding out:

- Each node type is described at its first node, as edits of the base
  schema's (`src/schema.rs`). A field's count is one more than it is: 1
  for a single value, 2 for the node's own length, n for n - 1 values.
- Lengths are metres. Arrays of knots, multiplicities and poles can be
  longer than the counts beside them; the rest is padding.
- The poles of a rational surface are homogeneous, v fastest.
- An edge without a curve has one on its fins: a trimmed curve of a curve
  in a surface's parameters.
- The curve of an intersection is a chart of a few points. They are
  refined onto both surfaces until the chords between them are close
  enough. A closed one can start away from the edge's vertex.
- A torus with a negative major radius is the inner part of a spindle
  torus: made a surface of revolution.
- The ids of `document.xml` are the text of attributes on bodies, faces
  and edges.

Rolling-ball blend surfaces that the file holds without a spline are not
read; neither are wires.

## Checks

On 71 documents of the open test data of a public Python package, and one
of our own, not kept here:

- All 122 XT streams read to their end: 1210 bodies, 6012 faces, none left
  out. OCCT finds 1208 valid. The two others are test bodies made faulty
  on purpose.
- Against SpaceClaim's display triangles, areas are within 0.12 % and the
  volumes of solids within 0.14 %, which is what the triangles leave out
  on curved faces.
- 42 775 copies of the geometry entries with one to four bytes changed:
  no panic, at most 0.2 s each.

## Untrusted files

The bytes come from the file: every length and count is checked before
memory is reserved, lists that do not end are errors, and pointers to
missing nodes are errors of the body that has them. An entry inflates to
at most 4 GiB (`core/zip`). The kernel takes a panic of the reader as a
damaged file.
