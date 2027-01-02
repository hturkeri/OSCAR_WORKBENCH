# Additions of this copy

This copy of MitCad belongs to MiHAD Workbench. It has more surface tools,
analyses and imports than the MitCad you can download. This chapter
explains them.

## Hide faces

Select one or more faces, right-click and choose **Hide › Hide Face**. You
then see what lies behind them. The body does not change. To bring the
faces back, right-click the view and choose **Show Hidden Faces**.

## Orbit with the left button

On Windows and Linux a left drag turns the view, on the model and on empty
space. A left click still selects. Shift or Ctrl + left drag selects with
a window. A component that its joints can move is still dragged by a left
drag on it, and in a sketch the left button stays the sketch's. Choose
another scheme in Tools › Preferences.

## Names for faces

Select faces, right-click and choose Create Selection Set to name them. A
STEP export writes the name on these faces. Meshing programs read the names
as boundary names, such as inlet, outlet and wall. A STEP file with names on
its faces brings them in as selection sets.

## Smoother surfaces

- **G3** is a choice of Blend Surface and Match Surface: the curvature also
  changes at the edges as the curvature of the face beside them does.
  Reflections then run over the edges without a kink. Continuity Analysis
  finds such edges when you turn on **Check G3**.
- **Match Surface** takes faces with trims and holes. Pick the edges to
  match in **Face Edges**, also the round rim of a hole. With **Match a
  Part** only a part of the edges is matched; Start and End say where it
  begins and ends in percent. MitCad measures the result and says so if no
  smooth face can meet the edges.
- **Fair Surface** smooths trimmed faces too. Their edges stay.
- **Surface Loft** offers **Smooth to Face** at a chain of edges: the
  surface runs on from the face beside them without a jump in curvature.

## Highlight Lines, Section Curvature and Surface Deviation

These three analyses (Inspect group, after Environment Map) judge a
surface more sharply, and compare it with another one. They work on
**Bodies** or **Faces** and are kept in the **Analysis** folder like Zebra
(`Highlight1`, `SectionCurvature1`, `SurfaceDeviation1`). Where a length
is 0, MitCad picks a value that fits the bodies.

- **Highlight Lines** shows how a row of straight light tubes would shine
  on the faces. Thin lines mark the middle of each light and dark bands
  its width. Where two faces meet, lines that jump show an edge, lines
  that kink show faces that are only tangent, and lines that run on
  smoothly show curvature continuous faces.
  - **Direction:** from the bodies to the lights. With none: +Z.
  - **Angle** (0): turns the lights about the direction.
  - **Light Lines** (12), **Spacing**, **Distance**, **Band Width**: how
    many lights, how far apart, how far from the bodies, and how wide.
- **Section Curvature** cuts the faces with parallel planes and draws a
  comb on each curve: the longer a tooth, the tighter the bend. Teeth
  point outwards where the curve bulges and inwards where it is hollow. A
  ring marks each place where the bend turns from one side to the other,
  and a label the smallest radius.
  - **Direction:** the sections are square to it. With none: +Z.
  - **Sections** (5), **Spacing**: how many, and how far apart.
  - **Centered:** clear it to set where the first section lies (**Start**,
    from the design's origin).
  - **Comb Density** (50), **Comb Scale** (1): the teeth's number and
    length.
- **Surface Deviation** colors the faces by their distance from the faces
  of another body: gray within the tolerance, shading to magenta outside
  the other body and to blue inside it. Use it to compare a rebuilt or
  simplified surface with the one it came from. The panel shows the
  largest distance either way and where it is, the mean, and how much of
  the area lies in each band.
  - **Reference Body:** the body to measure to. **Reference Faces:** only
    these faces of it.
  - **Tolerance** (0.1 mm), **Further Bands:** more distances that divide
    the area, for example `0.2; 0.5`.
  - **Color Limit:** where the colors reach their full strength.
  - **Point Spacing:** the longest distance between measured points. A
    bump narrower than this can be missed: set a smaller spacing to find
    it.

  Where a face reaches past the edge of an open surface there is nothing
  to measure to. That area is shown in a pale gray and is not part of the
  numbers.

## Shape a surface by its control points

A net of control points lies over every surface and pulls it into shape.
**Edit Surface** (Surface › Modify) shows the net of a face and lets you
move its points. The surface follows smoothly.

1. Select a face of a surface body. The net appears over the view.
2. Drag a control point. It moves in the plane that faces you. For an
   exact move, click the point and type X, Y and Z Distance, or drag the
   arrows. Ctrl+click picks more points.
3. To move a whole row of points, set Move to Row Along U or Row Along V.
4. To make the points nearby follow, enter a Falloff Radius before you
   move. Points closer to the moved one follow more.
5. Click OK. All moves are one feature in the timeline.

Undo Last Move and Undo All Moves in the panel take moves back.

**Locked Sides** keep the edges of the face. G0 keeps the edge, G1 also
the tangents there, and G2 also the curvature. Locked points are squares
in the view, and you cannot move them. If a side is joined to another
face, lock it: MitCad refuses a move that would open the joint.

On a trimmed face the sides are those of the surface under it. A side that
the face does not reach has no edge to keep, so MitCad refuses a lock there.
Turn on **Lock Trimmed Edges** to keep the edges cut into the face, with
their tangents and curvature. If no point is left to move, turn on Rebuild
First and enter more patches.

A flat face or a cylinder has few control points. For more, turn on
**Rebuild First** and enter degrees and patches. A degree of 3 and 2 or 3
patches each way is a good start. Around a full cylinder, use degree 3 and
16 patches. Without them, the face gets a crease where you move a single
point.

The moves stay with the feature. When you change the face earlier in the
timeline, MitCad applies them to its new net. If the change gives the net
another number of points, or other degrees or patches, the feature fails and
says so. Then edit it and move the points again. MitCad also refuses moves
that leave the face no area, fold it onto itself or turn it over.

**Refit Surface** replaces a face by one with the degrees and patches you
enter. 0 keeps the face's own number. A higher degree alone does not change
the surface, and neither do more patches on most free-form faces. Other
numbers fit a new surface as close as they allow. The timeline tells how far
it lies from the old one. With Limit the Deviation, MitCad refuses a face
that lies farther away than the tolerance. Edges Keep says what stays along
the edges, trimmed ones too. If a rebuild is refused, enter more patches or a higher degree.
Rebuild a round face before you edit its points: afterwards it needs about
three times as many patches.

A trimmed face keeps its trims in both commands: they lie at the same
place of the new surface. They move with the surface unless you lock them,
or keep the edges.

The details are in
[the reference](../../core/model-api/src/reference/mihad-additions.md#edit-surface-and-refit-surface).

## Make values change along a surface

Three commands in Surface › Create take values that change on the way. You
give the value at positions. A position is a number from 0 (the start) to 1
(the end), so 0.5 is halfway. With Between set to Linear, the value runs in
proportion from one position to the next. With Smooth, it is level at each
position and changes gently between them.

**A strip that gets wider or turns** (Ruled Surface):

1. Select the edges and choose the direction.
2. Turn on **Distance Changes Along the Edges**. Enter the distance at 0
   and at 1. Click Add Position for more.
3. For a strip that also turns, set Direction to Angle and turn on **Angle
   Changes Along the Edges**.
4. If the strip starts at the wrong end, turn on **Positions From the
   Other End**.

Both Sides makes a second strip on the other side of the edges. Along a
closed loop of edges, the first and the last value must be the same.

**A face at a changing distance** (Variable Offset): select a face and
enter the distance at its four corners, or choose Along U or Along V and
enter distances at positions. U and V are the two directions of the face.
A negative distance goes the other way. The new surface keeps the outline
and the holes of the face. If a distance is larger than the radius of a
hollow in the face, the surface would fold, and MitCad refuses it.

**A surface from its sections** (Section Surface): the surface is a line,
an arc, a conic or a cubic in every plane square to a curve, the spine.

1. Choose the kind of Sections.
2. Select the **Spine**, then the **Start Guide** and the **End Guide**.
   Each is a chain of sketch curves or of edges.
3. For arcs, select a **Middle Guide** that the arcs run through, or enter
   a **Radius**. Flip bulges them to the other side.
4. For conics, choose two of three: the **Apex Guide**, where the
   tangents at both ends meet, the **Shoulder Guide**, which the conics
   run through, and **Rho**, how full they are. A rho of 0.5 is a
   parabola. A smaller one is flatter, a larger one sharper.
5. For cubics, select edges as the guides. The surface leaves the faces
   beside them without a crease.

Every guide must reach as far as the spine and may go on past its ends. If
a guide is too short, or the sections would cross each other in a tight
bend, the message says so.

The details are in
[the reference](../../core/model-api/src/reference/mihad-additions.md#laws-variable-offset-and-section-surface).

## Blend faces with a rolling ball

A fillet needs an edge. **Face Blend** (Surface › Create) needs none: a
ball rolls between two faces and touches both, and its trace becomes a
smooth surface between them.

1. Select the First Faces. You can select several faces that lie beside
   each other and go smoothly into each other.
2. Select the Second Faces, on the same body or on another one.
3. Enter the Radius.
4. Click OK.

With **Trim Faces**, MitCad cuts the faces along the blend and removes
what lies past it. With **Stitch**, the faces and the blend become one
body. Both are on at first. For faces of a solid, turn Trim Faces off.

If the ball rolls on the wrong side of a face, set First Side or Second
Side to Front or Back.

To change the radius along the blend, set Radius Type to **Law**. Each row
gives a radius at a position: 0 is the start of the blend and 1 its end.
Smooth makes the change soft. If the blend goes all the way round, the
first and the last radius must be the same.

With Section set to **Conic**, the sections are flatter or sharper than an
arc. A small Rho makes them flat, a large one sharp.

If the ball is too large to fit between the faces, or too small to reach
both, Face Blend says so. Enter another radius. Do the same if the ball
would have to turn more tightly than it is round: the blend would pass
through itself.

Trim Faces cuts only the faces you selected. A wall across the end of the
blend stays whole.

## Deform a whole body

**Deform Body** (Surface › Modify) changes the shape of a surface body or
a solid as if it were soft. The body keeps its faces and their names, so
later features still find them.

1. Select the Body.
2. Choose the Deformation:
   - **Pull Points** moves points you select. What lies within the Radius
     follows, less the farther it is.
   - **Bend** turns the body along the Axis into an arc, toward the
     direction you select.
   - **Twist** turns it about the Axis.
   - **Taper** makes it narrower or wider toward the end of the Axis.
   - **Stretch** makes it longer or shorter along the Axis.
3. Enter the values and click OK.

**Limit the Range** deforms only a part along the axis. What lies behind
it moves along but keeps its shape. If a twist, taper or stretch starts or
ends inside the body, turn on **Smooth**, or it would make a crease there.

**Kept Boxes** hold places that must not move, such as a flange with bolt
holes. The deformation starts softly around each box.

MitCad refuses a deformation that would fold the body, for example a bend
that is too tight. It also refuses a bend that brings the ends of the body
through each other. Use a smaller angle, a longer range or a larger radius.

The details are in
[the reference](../../core/model-api/src/reference/mihad-additions.md#face-blend-and-deform-body).

## Make Parametric

**Make Parametric** makes imported bodies, such as those of a STEP file,
again as sketches, features and parameters, so that you can change a hole's
diameter or a number of vanes. It is made for combustor parts and other
turned bodies: liners with rows of holes, domes, deflectors, swirlers,
diffusers and casings. It is in the Modify group of the Solid tab.

1. Import the file (File › Import).
2. Select the bodies, or none for all of them.
3. Click Make Parametric. Large bodies can take some minutes.

A report opens. For each body it lists the rows it found and how much the
volume differs from the imported body. What it does not recognize stays as
a plain solid and is listed; a body it cannot make again stays as it was
imported, with the reason. The new values are in Parameters, one group
for each body, for example `Liner_Hole1_D` for a diameter and
`Liner_Hole1_N` for how many there are. One Undo takes everything back.

## Fitting a free-form region

Choose **B-Spline** as the **Surface** to put a smooth free-form surface on
a region of a scan. It may be wavy, wrap round like three quarters of a
tube, or fold over like an S.

- **Control Points**: **Automatic** uses as many as the **Tolerance**
  needs, up to 64 each way. It stops earlier when what is left is the
  scan's own noise, and says how large that noise is: more control points
  would only copy it into the surface. **Chosen** takes your **Points Along
  U** and **Points Along V** (4 to 64); **Chosen, Refined** starts there
  and adds more where the tolerance needs them. **Up to 12, Flat Regions**
  is the simple fit of earlier versions, for regions that face one side.
- **Lay Flat Over**: the region is laid flat before the fit. **Auto** picks
  the region's mean plane, a cylinder or a cone where the region does not
  fold over it, and else spreads the region out by its own triangles.
- **Smoothing**: 1 follows the mesh closely. Larger values (100, 10000)
  bend the surface less, which calms it across holes and where the scan
  has few points. Holes in the region are always bridged.
- **Trim to Border** cuts the surface along a smooth curve that follows the
  region's outer border and keeps its corners. Without it the surface goes
  on to the rectangle round the region laid flat.

The timeline tells the largest, the mean and the RMS distance of the
mesh's points from the surface. If the largest is more than the tolerance,
the surface is still made, with a warning that says what stopped it: the
noise, too few points in the mesh, or the most control points reached.
Single points that stand far out of the scan are left out of the fit; a
warning tells how many and how far out they are.

A warning also tells when the surface ripples. This happens with few control
points one way and many the other: choose numbers nearer each other. A
surface that would pass through itself is refused. Often it only does so
where it goes on past the region, for example at the slit of a tube: then
turn on **Trim to Border**, or lay the region flat over **Its Triangles**.

A region that cannot be laid flat is refused: a closed one, a tube open at
both ends, one with a handle, or one in several pieces. Split it with
Segment Mesh or Remove Region first.

## SpaceClaim import

A SpaceClaim document (`.scdoc`, or `.scdocx` and `.dsco` of newer
versions) opens as a new design. Use File › Open or Import. SpaceClaim
does not need to be installed. Into a design that already has content,
MitCad asks **Where to Import**, as for STEP. The document keeps the
shapes, not how they were made. Thus everything is imported as bodies:

- Solids and surfaces become bodies with their names, as exact as the
  document keeps them.
- A body takes its own color, or its layer's color. Faces with a color of
  their own keep it.
- Components become components. One that the document places more than
  once has an occurrence for each place.
- A named selection of bodies or faces becomes a selection set with the
  same name. STEP export writes the names of face sets into the file.

Sketches, curves, beams, dimensions, assembly conditions, materials and
the hidden state of bodies are not imported: a body that is hidden in
SpaceClaim comes in shown. A named selection of edges or points only is
left out. The bodies of a component that the document holds as
lightweight only are not in the file in full. A warning names what is
left out.
