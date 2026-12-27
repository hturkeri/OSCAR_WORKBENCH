// polyMesher - STEP geometry -> polyhedral finite-volume mesh (OpenFOAM / Fluent)
//
// Pipeline (explicit stages, see StageLog in pm_blhost.hpp; log markers "[STAGE] <NAME> begin|end|skip|fail")
//   SURFACE     STEP import (OpenCASCADE kernel inside Gmsh), face -> patch naming, size field (global min/max,
//               curvature, face / body / BOI local sizing, growth-rate limited), surface triangles on the CAD faces
//               (two passes), periodic face pairs meshed identically
//   REGIONS     closed / manifold / orientation / duplicate / degenerate checks of the surface triangulation,
//               normals oriented into the fluid, wall selection for the layers (only the patches named by the user)
//   BL          boundary-layer prism columns on the surface triangulation, BEFORE any volume mesh (pm_bl.hpp):
//               local base size, requested profile, direction candidates, gap compression / termination, marching,
//               validity checks, record (bl_kayit.json).  The surface nodes move to the top of their columns: the
//               surface mesh becomes the boundary of the remaining core volume
//   TET         Gmsh tetrahedra of the core (boundary = layer top front + boundaries without layers)
//   TETREFINE   extraction and verification of the tets (boundary conformity, inverted / zero / sliver tets, quality)
//   POLY        polyhedral dual of the core (one cell per tet vertex), feature edges/corners kept, boundary points
//               projected back onto the CAD, dual-point choice reported
//   BLJOIN      the prism columns are dualised in the surface only: polygonal prism cells stacked under the boundary
//               polygons of the core dual, sharing its points (no gap, no overlap, same face on both sides)
//   POLYQUALITY quality-driven point relocation (non-orthogonality, skewness, face pyramids, flatness), layer columns
//               validated (order kept, otherwise put back), orthogonal-quality polish with rollback
//   PLANAR      face planarity (pm_planar.hpp, pm_planarhost.hpp): warp W = d / D_h of every face measured; interior
//               core points moved towards the mean planes of their faces under the quality validation, the faces
//               still above 'facePlanarTol' cut into pieces along diagonals between their existing vertices
//   CHECK       periodic conformity, renumbering, quality report (minimum, distribution, counts), re-measurement of
//               the layer columns on the final mesh
//   WRITE       OpenFOAM polyMesh (cyclic patches matched) and/or Fluent .msh, reproducibility record
// 'layerMethod legacy' keeps the old flow (layers added to the finished poly mesh by shrinking it): it does NOT
// satisfy the BL-before-tet order and is kept for comparison only.  (v33.8: periodic patches + layers run BL-first too,
// the paired columns are built as exact images; legacy is no longer needed for them.)
//
// Boundary-layer keywords (all lengths in geometry units; see docs/bl_once_mimari.md):
//   layers n <N> growth <r> firstHeight <h1> | aspectRatio <A1> | transition <ratio> patches <wall patches ...>
//                        firstHeight: h_1 given; aspectRatio: h_1 = L_b / A_1, L_b = mean distance from the wall
//                        node to its unique neighbour nodes; transition: last layer = ratio x L_b (smooth-transition
//                        rule of polyMesher; equals the aspect-ratio profile only for ratio = r^(N-1)/A_1).
//                        Without 'patches' no wall gets layers (logged decision); only type 'wall' patches are accepted
//                        firstHeightRel <f> (instead of firstHeight): h_1 = f x reference L_b of the BL wall nodes, ONE
//                        value for the whole surface (layerFirstHeightRef median (default) | min | mean); BL-first only
//   layerConstant auto   on [lastRatio <ratio>] [maxGrowth <g>] [sharpEdges drop|keep] | off: constant h_1 AND the same layer count N on every wall
//                        (default since 2026-12-10: on with firstHeight / firstHeightRel / lastRatio and layerMethod
//                        first, off otherwise; 'layerConstant off' gives the old termination / stair rules)
//                        node (aero BL: no termination / stair / pinch-out at sharp edges, junctions, gaps, squeezed
//                        columns).  Only the growth rate of a column changes: r = min(g, (ratio L_b / h_1)^(1/(N-1)))
//                        >= 1 (no lastRatio: the 'growth' value); a restricted column keeps h_1 and N and lowers r;
//                        only where even N x h_1 does not fit are the N layers compressed uniformly (recorded as
//                        first-height-conflict).  The optimiser does not move level 1.  At edges / corners the
//                        wall-normal first height is h_1 cos(angle / 2) (plain path; fan columns are a later step).  Needs firstHeight | firstHeightRel | lastRatio and
//                        layerMethod first.  Exceptions, counted in the log: columns without any marching direction
//                        (knife edge with opposing normals, corner of three non-BL boundaries).
//   layerMethod first    first (default) | legacy
//   layerGroupAngle 30   [deg] faces within this angle of an adjacent face form one normal group
//   layerNormalSmooth 10 sweeps of the direction smoothing (0 = off); layerMaxTilt 40 [deg] largest tilt it may give
//   layerOffsetCorrection off   h_new = h_old / (n_ref . n_new) after the direction change (on | off)
//   layerConcaveOffset off      concave wall edges: column length T / q (layer top = offset of both walls)
//   layerTerminateAngle 75      [deg] columns deviating more than this from an incident wall-face normal are not built
//   layerGapClearance <len> | layerGapClearanceRel 0.5   clearance c of the gap rule (length | ratio of L_b)
//   layerHeightFloor <len> | layerHeightFloorRel 0.05    height floor of the gap compression (length | ratio)
//   layerKeepFirstHeight off    on: keep the requested first height in narrow gaps (upper layers squeezed), record the conflict;
//                               grow: keep h_1, lower the column growth (>= 1), then drop upper layers (Fluent 'keep first layer offsets')
//   layerTermination full       full (default): a column the floor stops is terminated completely | stair: only its
//                               upper layers are dropped
//   layerPinchPoint end         end (default) | error (v33.9): a surface whose only defect are point contacts (two closed pieces
//                               of the fluid boundary touching in one point, a CAD pinch point: coincident nodes not joined by
//                               an edge, '[SURF] cakisik_dugum (x, y, z) tur=nokta_temasi yuzler=... yamalar=...') is meshed
//                               with layers: the columns at these nodes and at their periodic images end (reason point-contact),
//                               the neighbours ramp down.  error: stop at REGIONS with the point / faces in the message.  Seams
//                               (tur=dikis) and other defects always stop.  Without layers: logged only
//   layerBlendSlope 0.3         largest change of the total thickness per unit wall distance next to a thinner column
//   layerThicknessSmooth off    <s> [up <f>] (v29): requested total thickness limited to |dT/ds| <= s along the wall
//                               (lower envelope, only thins; up f > 1: first raised towards thicker neighbours, at
//                               most f x the local request); local restrictions then ramp with min(layerBlendSlope, s)
//   layerNarrowEdges off        <lambda> (v29): sharp-edge columns that see a further sharp edge within lambda x
//                               max(L_b, T) along the wall (chamfer, narrow strip) take one common direction
//   layerRegularise on          midpoint regularisation candidate with rollback
//   layerOptimize on            layer points above the wall are optimiser candidates (validated per column) | off:
//                               the whole layer structure is frozen
//   layerStrictNormal off       the optimiser may not turn a layer step against its wall-face normal
//   orthoPolish 0.2             relax cells whose polyhedral orthogonal quality is below this (0 = off; BL-first only)
//   layerCellCheck off          predict the polygonal layer cells before the tets and thin failing columns
//   layerJunctionThinning auto  auto|on|off [end 0.65] [passes 1] [factor 0.5] [rings 2]: local BL thinning at junctions
//                               (sharp / concave edges, intersecting fronts).  (1) columns the BL validity rounds
//                               squeezed below 'end' x their request end their layers (the thickness ramp takes the
//                               neighbours down: no sliver layer cells in narrow slots); (2) the volume-transition
//                               improvement may not push a cell that met the limits beyond them; (3) passes > 1:
//                               feedback - the columns of the final cells beyond the limits get factor x thickness
//                               (squeezed / ended ones: 0; ended at a sharp edge: their first ring too), ramped over
//                               'rings', the mesh is built again, the best pass is kept (rebuilt if needed).
//                               auto (default, v31): a pass with it only when the first pass still fails after the
//                               [AUTO-BL] local repair (failing cells in / next to the layers); the better pass is
//                               kept (v33: the first pass is kept in memory meanwhile, not built a third time; the
//                               second pass is not built when it would give the same mesh: no column below 'end' and
//                               the volume-transition gate within the limits).  on: from the first pass.  off: never.
//                               PM_JT_DIAG=1 lists the failing faces.
//   [AUTO-BL] (v31, no keyword; only when the mesh would fail): layer steps turned over by the optimiser are lifted
//                               back; local point relocation around the faces beyond maxNonOrtho / maxSkewness or with
//                               a wrong pyramid (pm_localrepair.hpp); then the automatic junction-thinning pass.
//   blRecord <file>|off         BL record written after the BL stage, before the tets (default <output>/bl_kayit.json)
//   runRecord <file>|off        reproducibility record (default <output>/polyMesher_kayit.json)
//   keepStages bl tet           keep the prism layers / the core tets as VTK files next to the records
//   diagSets auto               auto (default) | on | off: diagnosis files of the OpenFOAM output (pm_tani.hpp;
//                               docs/tani_ciktilari.md).  constant/polyMesh/sets: cellSets kotuHucreler (the "cells below
//                               the limits"), nonOrthoHucreler, carpikHucreler, gecersizHucreler, dusukOQHucreler (orthogonal
//                               quality < 0.1), faceSets nonOrthoYuzler ("faces above 70 deg"), carpikYuzler, gecersizYuzler;
//                               <output>/polymesher_tani.json (counts, bounding box, the 10 worst of every set).  auto: only
//                               when a cell / face is beyond a limit; on: always (empty sets are never written); off: nothing.
//   diagFields off              off (default) | on: <output>/0/katmanNo (0 core, k = layer k from the wall), 0/sutunNo (layer
//                               column id, -1 core), 0/taniKodu (bits: 1 non-ortho, 2 skew, 4 invalid, 8 low OQ) as ASCII
//                               volScalarField (shown as cell arrays by ParaView's OpenFOAM reader and FoamStudio).
//                               Environment PM_TANI=off|auto|on|alan overrides both (alan = on + fields).  Same mesh files.
//   meshFormat binary           binary (default since v27.1) | ascii: OpenFOAM polyMesh and Fluent .msh file format.
//                               binary: polyMesh 'format binary; arch "LSB;label=32;scalar=64"' (faces faceCompactList);
//                               v33.3: arch "LSB;label=64;scalar=64" (every polyMesh file) when the face-node entries
//                               exceed 2^31 - 1 (~80 M polyhedra; was an error before),
//                               Fluent sections 3010 / 2013 / 2018; ascii: the files of v26 / v27 byte for byte.
//
// Tet -> poly conversion, topological cleanup and smoothing keywords (pm_dual.hpp; docs/tet_poly_donusum.md):
//   dualCentre blend            blend (default): circumcentre pulled towards the centroid into the safe zone | staged
//   dualSafeZone 0.04           smallest barycentric coordinate of a dual point;  dualDegenerate 1.3888858201e-26
//   dualSizeTriangle 0.98, dualSizeCentroid 0.99   size-distortion branches of 'dualCentre staged'
//   dualVerify on, dualRingReport on   report-only checks ([DUAL] lines)
//   cleanupPartial on   a cleanup rejected by the global check is redone without the merges around the cells it made worse
//                       (at most 3 rounds; off: the whole cleanup is rolled back as in v24)
//   diagnostics full            full (default) | light: skip the heavy report-only diagnostics - realised growth ([SIZE]
//                               gerceklesen), dual topology verification and ring statistics ([DUAL]), edge / face ratio
//                               statistics ([TOPO] kenar / yuz), face geometry comparison ([FACEGEOM]), the final cap
//                               transition report ([CAPTRANS] and kap_arayuz.csv unless capRecord is given).  Never skipped:
//                               the mesh, the lines the GUI reads ([STAGE] [BL] [TETQ] [POLYQ] [PLANAR] [SURF] [VOLRATIO]
//                               [IFACE] RESULT ...), cell validity, [TOPOCHECK], the quality limits.  Same mesh in both modes.
//   debug off                   off (default) | on | full: full debug report of the run (pm_debug.hpp).  on: diagnostics full +
//                               PM_PROF + PM_MEM; full: also PM_DIAG and the other report-only stage diagnostics (slower).
//                               Everything printed goes unchanged to the console and, with elapsed time / stream / stage,
//                               to <out>/polyMesher_debug.log; a structured summary (stage timeline, errors, warnings,
//                               [TAG] counts, timers) to <out>/polyMesher_debug.json.  Same mesh as without it.  Also
//                               'polyMesher --debug[=on|full] case.cfg' or the environment PM_DEBUG=on|full.
//   debugFile <path.log>        where the debug log goes ("": <out>/polyMesher_debug.log; the .json next to it)
//   faceCentre openfoam         openfoam (unsigned fan weights, as checkMesh v1912) | signed
//   edgeMerge on                short-edge merging: edgeMergeRatio 20, edgeMergeMinLength 0 (off)
//   smallFace on                small-face removal: smallFaceMinArea -1 (sliver scale 1e-8 Lmin^2 / smallFaceSliverCount 1),
//                               smallFaceCellFraction 1e-3, smallFaceMaxRatio 1e3, smallFaceGamma 20, smallFaceNeighbourFraction 1e-3
//   cleanupMinQuality 0.2, cleanupPasses 2   gate of both (a merge may not leave a cell below this unless it was worse)
//   smoothTarget on, smoothPerturb on   ten-sample target search / deterministic perturbation of the nodes of cells whose
//                               orthogonal quality is below smoothQuality 0.25; smoothPasses 10, smoothMinFlat 0.75,
//                               smoothLayerPoints on, smoothPerturbK 4, smoothPerturbTries 4, smoothPerturbSeed 1
//   layerPathCorrect off, layerTransitionProject off   BL path correction / transition projection (layerDistortionLimit 0.99,
//                               layerTangentLimit 0.15)
//   With edgeMerge, smallFace, smoothTarget and smoothPerturb off the meshes are those of the previous version, byte for byte.
//
// Build : g++ -O2 -std=c++17 polyMesher.cpp -o polyMesher -lgmsh
// Usage : polyMesher --list model.step      (print faces/volumes to pick ids)
//         polyMesher case.cfg               (see example .cfg files)
//
// Quality keywords of the .cfg file (all optional):
//   maxNonOrtho 70       maxSkewness 4       limits the mesh is checked and repaired against
//   maxNonOrthoCap 80    hard angle cap of the [AUTO-BL] local repair (default 0: off; else above maxNonOrtho, below 90): where the
//                        limits cannot all be met (knife edges), faces above the cap are removed first, before skewness
//   optimizeSweeps 40    sweeps of the point-relocation optimiser (0 switches it off)
//   optimizeMargin 0.93  once the limits are met, polish against limits scaled by this factor
//   faceTetPolish on     final optimiser pass on the face decomposition tets (only matters for
//                        Lagrangian particle tracking; off saves time).  v28: cells the pass takes beyond a limit
//                        get their points back (local rollback) instead of the whole pass being thrown away
//   concaveFix on        concave cells of the final mesh (OpenFOAM's face plane test) that the Review15-20 engine left: two
//                        faces between the same two cells that lie in one plane become one, and points of core cells move
//                        while the faces around them stay good (pm_convex.hpp, docs/icbukey_hucre.md)
//   checkMeshLimits on   v33.8: the OpenFOAM 'checkMesh -allGeometry' errors are quality limits of the volume mesh:
//                        faces with poor decomposition tets, cells with determinant < minCellDeterminant (0.001),
//                        concave cells (face planes), faces with interpolation weight < minFaceWeight (0.05).  Measured
//                        with OpenFOAM's definitions (pm_ofcheck.hpp; same counts as checkMesh), reported ([CHECKMESH])
//                        and, when on, any of them means "some cells exceed the quality limits (checkMesh errors)".
//                        off: report only
//   surfaceCleanup first v33.1: CAD micro features of the surface mesh (micro edges, fins, cap triangles: [AUTO-SURF])
//                        first (default) = cleaned at REGIONS from the first pass on, with or without layers;
//                        onFail = as v33: only a BL-first pass that failed is built again with them cleaned (the
//                        cleaned pass is judged against the raw one); off = never.  Surfaces without micro features:
//                        the same output in all three modes
//   faceTetGate tolerant v29: strict = the local volume-transition improvement (POLYQUALITY) keeps no sweep that
//                        adds a face with a poor decomposition tet (tolerant, default: up to +25 % + 20 faces, v28);
//                        repair = tolerant, then the local face-tet pass (faceTetPolish local) once more on the result
//   planarTetSplit on    v28: PLANAR also cuts the faces with a poor decomposition tet (OpenFOAM "face tets") into
//                        pieces that are all good (one diagonal or a vertex fan), under the same limits as the warp cuts
//   planarFaces on       on (default) | off: PLANAR stage.  facePlanarTol 0.05: a face counts as planar when its warp
//                        W = d / D_h <= this (d: half range of the vertex distances from the mean plane, D_h = 4 A / P);
//                        planarSweeps 30: sweeps of the point motion (0 = cut only); planarSplit on | off: cut the
//                        faces the motion leaves above the tolerance; planarMinPieceArea 0.02: a cut may not create
//                        a piece smaller than this share of the face; planarStrict off: a cut whose pieces would break
//                        a quality limit is not made (the face stays above the tolerance and is counted) | on: it is
//                        made anyway (see docs/duzlem_yuzler.md)
//   renumber on          reverse Cuthill-McKee renumbering of the cells before writing (default on): low matrix
//                        bandwidth in the written OpenFOAM / Fluent meshes without running renumberMesh (which
//                        breaks cyclic matching at the default writePrecision).  Geometry, points and boundary faces
//                        are untouched; off = cells in meshing order (boundary-layer cells after all interior cells)
//   faceSizing auto      surface sizing: curved faces get one curvature-driven size each (as uniform);
//                        planar faces are graded: the size their edges / nearby curved faces need at the face
//                        boundary, growing at growthRate up to maxSize inside the face (faceSize, bodySize, boi
//                        are upper limits); the tet sizes grow from the surface mesh at growthRate.
//                        uniform: one size per CAD face; graded: curvature-graded sizes inside all faces
//   faceSizeRatio 1.5    largest size ratio between CAD faces sharing an edge (uniform sizing, and the curved
//                        faces of auto sizing); larger value = fewer cells, bigger size jumps at face edges
//   faceSizing local     (pm_surf.hpp, docs/yuzey_iyilestirme.md) size evaluated by POSITION on every CAD face and curve:
//                        local CAD curvature (chord relation with curvatureAngle), faceSize of the face's patch,
//                        gapCells, narrowFaceCells -> minimum, clipped to [minSize, maxSize], then limited by
//                        surfaceGrowth along the surface.  No per-face number, faceSizeRatio not used.
//   surfaceCurvature off on: the local CAD curvature limit is kept in the final surface pass (auto / uniform /
//                        graded: never above the existing size; implied by faceSizing local)
//   surfaceGrowth <g>    in-face growth of the local requests (length ratio per unit length g - 1, along the
//                        surface graph; default growthRate; off = no limit)
//   gapCells <N> [patches a b ...]  surface proximity: h <= D / N, D = fluid gap to the facing wall (0 = off, default)
//   gapAngle 45          the two walls count as facing when their fluid normals are opposed within this angle
//   narrowFaceCells <N>  h <= local width / N on CAD faces spanned by first-pass triangles (0 = off, default)
//   narrowFaceSpread <n> [aspect 1] [maxGrowth 1.3]   (v29, pm_surf.hpp narrowBand; 0 = off, default = v28) the size of a
//                        narrow face stays on the face and its curves: along the strip at most aspect x width (one row
//                        across; N >= 2 rows: width / N), and on the neighbouring faces it returns to the surrounding
//                        size within n elements (growth ratio (h_around / h_strip)^(1/n), between surfaceGrowth and maxGrowth).
//                        aspect > 1 with layers on a CONCAVE strip (chamfer seen from the fluid): the columns of the two
//                        strip curves converge, a thickness above ~ w / (2 tan(turn / 2)) crosses them (measured: invalid
//                        prisms on every strip triangle at aspect 2..4) -> keep aspect 1 there
//   featureEdges union   union (default since v29) = cap decision + every sharp wall edge; cap (v28 default): feature edges of the dual decided on the lifted BL cap; wall: decided once on
//                        the original wall surface (same rule as the BL generator) and carried to the dual;
//                        union: cap decision, plus every wall edge that is sharp on the original wall surface
//                        (a sharp CAD edge whose cap was rounded by the layer fans stays a feature edge of the dual)
//   layerWarpSplit on    (v34.1) a layer column over a warped wall polygon (curved wall, warp much larger than the first
//                        layers) whose thin cells would not contain their own centroid, or whose layer faces would be
//                        beyond maxNonOrtho for the same reason, is cut along diagonals of the polygon into flatter columns; all layers are kept, no point is added.  off: up to v34.0
//   capCreases off       (v34.1) off (default) | on (up to v34.0): with featureEdges union, a crease of the lifted cap INSIDE one
//                        CAD face whose wall edge is not sharp is a feature edge of the dual.  Such creases come from columns
//                        of different height / direction, not from the geometry; they zigzag over the surface triangles, and
//                        every wall polygon and layer column on them is cut into a thin wedge and a notched rest (reflex
//                        corner up to ~310 deg: folded wall face, inverted thin layer cells).  Edges on CAD curves and patch
//                        borders keep the cap decision
//   cadFeatures on       (v33.2, default on) a surface edge between two different CAD faces is a feature edge too (no
//                        angle threshold: tangent seams included; a seam of ONE face is not), so that no wall polygon /
//                        BL column of the dual spans a CAD face border; except next to a needle triangle (the face is
//                        narrower there than a quarter of the mesh size: that part joins its neighbour). Applies with
//                        every featureEdges mode, with and without layers. off: v33.1 (patch border / featureAngle only)
//   surfaceImprove off   on: CAD-constrained node regularisation of the surface triangles before the BL
//   surfaceImproveSweeps 5 / surfaceImproveGain 0.01   sweeps / smallest relative gain of the worst incident triangle
//   layerThickness local Fluent "smooth-transition" (default): at every wall point the last layer is
//                        transition x average surface-mesh edge length high, first height = last / growth^(n-1)
//                        face: one boundary-layer thickness per CAD face; with
//                        auto sizing a graded (planar) face takes its fine end (10th percentile of its wall cell
//                        sizes) and is never thicker than its local cell size asks for (near its fine edges)
//   layerBlendSlope      largest thickness change per unit distance along the wall.  face mode (default 0.3): ramp
//                        where faces of different thickness meet; local mode: gradient limit of the node-local
//                        thickness, so gap-limited or collapsed spots get a smooth ramp instead of a step (the natural
//                        grading of the surface mesh, ~0.17 at growthRate 1.2, stays untouched).  Default of local
//                        mode: 0.3 in BL-first runs (bl::Params::rampSlope, the default path), 0.2 only in the old
//                        tet-first path (layerFirst off)
//   layerPinAngle 88     wall edges whose normals deviate more than this from their mean normal
//                        get collapsed layers from the start (smaller value = collapse earlier)
//
// Saved surface mesh (pm_surfreuse.hpp, docs/yuzey_yeniden_kullanim.md).  Without these keywords nothing changes:
//   surfaceSave <file>   after the second surface pass (before surfaceImprove) the surface mesh is written to <file>:
//                        Gmsh MSH 4.1 binary with parametric coordinates, Gmsh's tag counters, a digest of the mesh and
//                        the fingerprint of everything that can change it (SHA-256 of the geometry file and of this
//                        executable, Gmsh version, scale, minSize, maxSize, maxCellSize, growthRate, curvatureAngle,
//                        faceSizing, faceSizeRatio, surfaceCurvature, surfaceGrowth, gapCells (+ patches), gapAngle,
//                        narrowFaceCells, surfaceImprove(+Sweeps, Gain), surfaceThreads, tetThreads, defaultPatch, the patch,
//                        faceSize, bodySize, boi, boiBody (file contents by SHA-256) and periodic lines in order).
//                        Works with surfaceOnly (the GUI's surface step) and in a full run.
//   surfaceLoad <file>   the second surface pass is replaced by the saved mesh when the fingerprint is equal, the file is
//                        intact and the loaded mesh has the saved digest; the rest of the run is unchanged, so the
//                        written mesh is byte-identical to a run without surfaceLoad.  Otherwise (missing / truncated /
//                        corrupt file, other settings, geometry or executable) the surface is meshed normally.  Log:
//                        "[SURFACE] yeniden_kullanim=evet|hayir ... neden=\"...\"", "[STAGE] SURFACE end <s>s yeniden_kullanim=..."
//   Paths: rest of the line (spaces allowed, may be quoted "..."), UTF-8, relative to the working directory.
//
// Body of influence (BOI) keywords (all optional, any number, overlapping BOIs take the smallest size):
//   boi x0 y0 z0 x1 y1 z1 <size>    axis-aligned box (Gmsh Box field)
//   boiBody file <path> <size>      the solid(s) of a separate STEP file form one BOI (union); the path is used as
//                                   given, like 'geometry' (relative paths: from the working directory); quote it
//                                   "..." if it contains spaces.  The BOI may extend outside the fluid domain.
//   boiBody volume <id> <size>      volume <id> of the geometry (id as printed by --list) is a BOI, not a fluid: it
//                                   is removed before meshing (with its faces; they never become patches, and the
//                                   ids of the remaining faces stay those of --list).  Typical use: one STEP with the
//                                   fluid solid and an overlapping, not fragmented, BOI solid.
//                                   Naming convention (v33.9): a solid whose STEP name starts with BOI (any case; then
//                                   end, '_', '-' or space: BOI_FlameTube) is a BOI.  The GUI and Workbench write its
//                                   'boiBody volume' line automatically (default size 0.5 x maxSize, at least minSize,
//                                   to be set by the user); the mesher itself never changes the run: with more than one
//                                   volume and no such line it prints "WARNING: volume <id> '<name>' is named as a body
//                                   of influence ..." and meshes the solid as fluid.
//   Inside a BOI the size is at most <size>; outside it grows at growthRate with the distance to the BOI surface
//   (exact distance to a tessellation of the solid).  It caps the surface mesh (pass 2: all faces and curves, also in
//   the parts of a face inside the BOI with faceSizing uniform, whose one-size-per-face rule it overrides there) and
//   the tet mesh, in every faceSizing mode.  Like faceSize / boi, sizes below minSize are raised to minSize.
//   boiBelowMinSize off  on: the size of a box BOI (boi) and of a boiBody may go below minSize: the size floor becomes
//                        position dependent, floor(x) = min(minSize, min over these BOIs of size + (growthRate - 1) x
//                        distance to the BOI), i.e. the BOI size inside the BOI, growing back to minSize around it at
//                        growthRate.  Everywhere else the floor stays minSize (curvature, gapCells, narrowFaceCells,
//                        faceSize, bodySize are still limited by minSize there).  Gmsh's Mesh.MeshSizeMin is lowered to
//                        the smallest BOI size for surface pass 2 and the tets (pass 1 keeps minSize).  Typical use:
//                        small boxes around tiny CAD faces / micro edges (e.g. a fin tip) that need cells below minSize.
//                        off (default): unchanged, byte-identical output.  See SizeFloor for the per-site decisions.
//   --list / --tessellate print "FACEVOL <face> <volume> [<volume>...]": the volume(s) every face bounds.
//   (v33.9) with more than one volume they also print the STEP solid names at the end of the volume lines:
//   "volume <id>  V=<V>  name <solid name>" (--list), "VOLUME <id> <V> name <solid name>" (--tessellate).  The name is
//   that of the solid item (MANIFOLD_SOLID_BREP / BREP_WITH_VOIDS), else of its part (product); with OCCT (PM_OCCT)
//   from a separate XCAF read matched to the volumes by volume and centre of mass (both kernels), without OCCT from
//   the STEP text in file order when the counts agree.  Lines of unnamed volumes are unchanged.
//
// Periodicity (conformal cyclic patches):
//   periodic <A> <B> rotational ox oy oz ax ay az angleDeg | periodic <A> <B> translational dx dy dz
//                        B = T(A); if T does not map the faces, the opposite angle / shift is tried.  Each patch may
//                        consist of several CAD faces (paired by centre of mass + area, ties by the CAD vertices) and
//                        belongs to one 'periodic' line at most (doubly periodic: two lines, four patches).  Side A
//                        (master) is meshed, Gmsh copies its surface mesh onto B, so the sizes on A's faces drive both
//                        sides (a faceSize on either side is applied to both; a BOI touching only side B refines the
//                        cells next to B but not B's face).  CAD vertices present on one side only (e.g. a cylinder
//                        seam) are imprinted on the other side's edges.  Periodic patches cannot carry layers; walls
//                        meeting them get transform-consistent layer columns (BL-first, v33.8: the paired columns are exact
//                        images).  POLY (v33.9): no reflex-edge split at a periodic vertex and no wall edge promoted at a
//                        reflex edge chain end on a periodic patch ('[PERIODIC] zincir_ucu_atlanan=N'); coincident points
//                        of a periodic side (CAD pinch point) are paired by their faces, not by the nearest point.  The
//                        'splitAngle 360' workaround is not needed.  The final mesh is checked: per pair
//                        "periodic A/B: ... max point mismatch (relative to the local edge length) conformal"; above
//                        1e-6 of the local edge the RESULT is "MESH INVALID (periodic patches not conformal)".  The
//                        non-orthogonality / skewness across the coupled faces is reported ("cyclic A/B: ...") and
//                        counts towards "all quality limits met" (it is not optimised: cyclic points stay fixed).
//
// Volume growth and volume transition (docs/hacim_buyume.md).  Four separate quantities: target length h(x), real cell
// volume V, BL normal thickness t (layers ... growth), neighbour volume transition SC.  All optional:
//   growthRate 1.2       g >= 1: growth of the TARGET LENGTH with the distance from its sources, h <= h_s + (g - 1) d
//                        (1 = constant size; below 1 is an error).  Not a volume ratio and not the BL growth
//   sizeGrowth envelope  how the sizes of the core boundary grow into the volume:
//                        envelope (default, previous behaviour): min over ALL surface nodes of h_s + (g - 1) |x - s|,
//                          straight-line distance (may cross solid / outside); no carrier
//                        graph: shortest-path propagation h(v) <- min(h(v), h(u) + (g - 1) l_uv) on a first tet mesh of
//                          the core (the carrier); paths stay inside the domain
//                        source: direct source-distance update, one assigned source per carrier node, straight distance
//                          from the source coordinate, source replaced only if 1.0404 d_new^2 < d_old^2
//   sizeFieldMode geometric   geometric (default): sources = boundary / BL cap sizes, regional sizes as upper limits |
//                        field: the existing size field is evaluated on the carrier and only reduced (graph / source)
//   sizeSources wall     envelope sources with layers: wall (default, previous behaviour: surface mesh BEFORE the layers) |
//                        cap: rebuilt from the core boundary AFTER the BL stage (cap coordinates, cap tangential size)
//   capStart off         on: the start size at a BL cap node is limited by the real last-layer thickness and the
//                        remaining gap: h_start = min(h_cap, capThicknessRatio x t_N, D_core / capGapCells), never below t_N
//   capThicknessRatio 3  capGapCells 2      parameters of capStart (0 switches the term off); project choices
//   capSeed on           BL cap -> core transition (pm_captrans.hpp, docs/kap_gecisi.md): offset layers of seeded interior tet
//                        nodes behind the BL cap, one per cap node on the cap normal, embedded with the cap -> seed edges; default
//                        on for layerMethod first with tetAlgorithm hxt; off: output identical to the version without it
//   capSeedRatio 1.5     q*: first seed height delta = 2 q* t_N (t_N: real last-layer thickness), clamped to
//   capSeedMinAspect 0.5 capSeedMaxAspect 1   [min, max] x h_cap (h_cap: tangential cap size)
//   capSeedLayers 1      capSeedGrowth 1.3    seeded layers and their spacing growth
//   capSeedGapCells 3    capSeedMid on  capSeedMidSpacing 0.8   gap rules (remaining gap D_core along the cap normal)
//   capSeedClearance 0.75  capSeedSpacing 0.5   distance rules of a seed to the core boundary / to other seeds
//   capSizeScale 0.7     capSizeReach 3 8     factor on the volume size target next to the seeded caps (tet-mesher overshoot), fading out
//   capSeedMinTet 0.1    capSeedRounds 2      candidate check: seeds in tets below this shape quality are repaired / rolled back
//   capSeedRepair local  local (default): such a seed is moved inside the ball of its tets (no re-meshing); only seeds that
//                        cannot be fixed so are removed and the core is meshed again; remesh: earlier behaviour (whole core again)
//   capRecord <file>|off per-cap record of the final mesh (default <output>/kap_arayuz.csv); capNarrowGap 4 (report class)
//   volumeSizeScale 1    factor (0, 1] on the GRADED volume target length handed to the tet mesher (the tets come out
//                        ~1.4-1.5 x longer than their target); the maxCellSize cap is not scaled (see cellEdgeFactor)
//   planarVolumeKeep 0.7 PLANAR point motion guard (0: off): the neighbour volume ratio of a face may not grow past
//                        max(1.1 x before, 20), a cell may not shrink below this share of its volume before the motion
//   planarColoring on    PLANAR point motion in tile-colour order: tiles of 512 nodes along a Morton curve, greedily coloured
//                        (no shared cell within a colour), tiles of one colour in parallel; same mesh for every thread count;
//                        off: ascending node order (v24, serial)
//   planarSoftNonOrtho 0  PLANAR point motion: a face's non-orthogonality may not rise above max(before, this) deg (0: off)
//   cellEdgeFactor 0.75  explicit maxCellSize -> tet target edge length (finished poly cells are larger than the tet edges)
//   sizeStorage double   double | single: node sizes of the carrier rounded to single precision (compatibility test)
//   sizeCarrierCoarsen 1 factor >= 1 on the size field the carrier is generated with
//   sizeFaceLinks on     carrier graph: links through shared tet faces in addition to the tet edges
//   sizeCompare off      on: print the differences envelope / graph / source on the carrier nodes
//   maxVolumeRatio off   tau > 1: limit of the neighbour volume ratio R = max(Vi/Vj, Vj/Vi) for the local improvement of
//                        core cells (shared faces of the small cell shifted into the big neighbour, with rollback);
//                        0 / off (default): report only.  Independent of growthRate
//   volumeRatioSweeps 8  sweeps of that improvement      volumeRatioEps <V>  eps of the ratio guard [length^3]
//                        (default 1e-12 x mean cell volume)
//   volumeRatioMerge on  with maxVolumeRatio: core cells smaller than a core neighbour by more than tau are first merged
//                        into a neighbour where that harms no face (off: only the movement of points, as before)
// Log lines: [SIZE] (size field, carrier cost, realised growth), [BLCAP] (cap data), [VOLRATIO] (V, R per shared face,
// SC per cell, split BL-BL / BL-core / core-core, worst cells), [IFACE] (BL / core interface).
//
// Meshing-kernel keywords (all optional):
//   threads 0            OpenMP threads of polyMesher's own loops (0 = all cores); the mesh does not depend on it
//   maxCellSize <s>      largest target cell size (edge length) of the mesh (default: maxSize).  Above maxSize: the
//                        interior grows beyond the surface max size (fewer cells in the core).  Below maxSize: the
//                        surface max size is reduced to it too, so no cell is built on larger surface triangles.
//                        The limit applies to the finished cells measured as the cube root of the cell volume; the
//                        final report prints the largest cell and warns if it is above the limit
//   mesher gmsh          mesh kernel: gmsh (default; CAD import, surface mesh and core tets by Gmsh 5.0) | mimesh
//                        (in-house kernel MiMesh, built in phases: curve and surface meshes by MiMesh, CAD, tets
//                        and periodic / pole faces still by Gmsh; see pm_kernel_select.hpp, docs/mimesh.md)
//   tetAlgorithm hxt     hxt (default): Gmsh HXT (Mesh.Algorithm3D 10), about 4x faster than delaunay, slightly
//                        coarser interior; delaunay: Gmsh Delaunay (Mesh.Algorithm3D 1)
//   tetThreads 1         Gmsh threads for the tet meshing (0 = all cores).  Default 1: HXT with more than one
//                        thread is faster but NOT reproducible from run to run
//   tetOptimize 1        Gmsh Mesh.Optimize for the tets (0: off; evaluation option, see docs/tet_asamasi.md)
//   tetOptimizeThreshold Gmsh Mesh.OptimizeThreshold (default: Gmsh's own 0.3)
//   tetReproducible 0    1: Gmsh Mesh.Reproducible for the tet meshing ("reproducible meshes even when multi-threaded",
//                        experimental in Gmsh): with tetThreads > 1 the same tets from run to run for the same thread
//                        count; off by default (not set: the tets of the default settings are unchanged)
//   surfaceThreads 1     threads for the Gmsh curve and surface meshing; more than 1 is NOT reproducible and
//                        gave no speed-up
// (v33.6, A1) EXPERIMENTAL region meshing through frozen interfaces (pm_iface.hpp, contract docs/bolgeli_ag_sozlesmesi.md):
//   interfaceWrite <patch> <file.pmif>  this region records the interface patch (surface mesh, BL result, poly faces)
//   interfaceRead  <patch> <file.pmif>  this region meshes against the record: the interface points come out BIT-IDENTICAL
//                        to the writer's, the patch faces in record order (canonical s = 0); several lines allowed
//   ... <file.pmif> wall  the patch is a fluid-solid wall (CHT, docs/cht_cok_bolge.md): the writing (fluid) side may carry
//                        layers on it; the reading (solid) side has no layers and takes over the recorded wall faces one by
//                        one, the pieces of a face cut by the writer's PLANAR stage included.  No junction columns are recorded
//   regionName <name>    region name in the record / bolge_artefakt.json (default: cfg file name)
//   interfaceSnap on     fallback: a point that is not bit-identical is snapped onto the record and counted; off: invalid
//                        Without these keys nothing changes (output byte-identical).  Not with surfaceLoad / surfaceImprove
//                        on (read side) or layerMethod legacy; an interface patch carries no layers; it may cross a
//                        periodic pair with 'mesher mimesh' only (contract section 7).  Output <foamCase>/bolge_artefakt.json; log lines [BOLGE]
//
// Multi-region mesh for conjugate heat transfer (CHT, pm_cht.hpp, docs/cht_cok_bolge.md; 'mesher mimesh'):
//   region <name> fluid|solid volumes <ids> [minSize h] [maxSize h] [maxCellSize h] [thicknessCells n]
//                        one line per region; every volume of the STEP belongs to one region.  Touching faces become one shared
//                        wall (partial overlap is split), meshed at the finer of the two regions' sizes; layers stand on the fluid
//                        side only.  Output constant/<name>/polyMesh with mutual mappedWall patches, constant/regionProperties and
//                        constant/cht_ag.json.  thicknessCells: surface size <= 0.85 thickness / (n - 1) on that solid's walls
//   regionTolerance 0    contact tolerance for small CAD gaps between the regions (CAD units)
//   regionCheck on       only split the CAD into regions and list the shared walls found (CHTWALL lines); no mesh
//
// Layer repair rounds (thinning / collapse at the wall points of failing cells) start from the optimised mesh of
// the previous round: only the cells around the changed layer columns start afresh and need the optimiser again.
// Layer columns: concave wall edges march along the bisector with T / cos(half angle) (offset parallel to both
// walls); convex edges and saddle points (a concave and a convex edge meet, e.g. a vane standing on an end wall)
// wrap with a rounded offset (column length T; at saddles full T over the end wall plus a rounded wrap around the
// vane edge).  The interior is moved by a smoothed displacement field; wall points slide tangentially (needed at
// concave edges) only during its first sweeps.
// Environment variable PM_DIAG=1 prints where the cells that fail right after layering are (layer level, concave
// corners, thickness slope, gap limit, wall category: saddle / concave edge / gap / convex edge) - for tuning only.

#include "pm_kernel_select.hpp" // mesh kernel (cfg mesher gmsh|mimesh): every Gmsh call goes through pm::kern (pm_kernel.hpp)
#ifdef _OPENMP
#include <omp.h>
#endif
#include "pm_size.hpp"     // target length field h(x) on a tetrahedral carrier (graph / source propagation)
#include "pm_volratio.hpp" // real cell volume V and neighbour volume transition SC (report, gates)
#include "pm_ofcheck.hpp"  // (v33.8) OpenFOAM checkMesh geometry checks: determinant, concave cells, face weight, face angles
#include "pm_bl.hpp" // boundary-layer prisms on the surface triangulation (before the tets); includes pm_blmath.hpp
#include "pm_surf.hpp" // surface size field of the final pass (carrier, growth limit, proximity), surface checks
#include "pm_captrans.hpp" // last BL cell -> first poly core cell: closed forms, seeded offset layer, per-cap measurement (docs/kap_gecisi.md)
#include "pm_facelist.hpp" // face lists as one flat array (CSR) with face views
#include "pm_itemrows.hpp" // CSR row -> items with 64-bit row starts and 32-bit unsigned items (tet face / edge lists of buildDual)
#include "pm_facecheck.hpp" // face-face topology check (OpenFOAM checkFaceFaces rules: duplicate / non-consecutive shared points)
#include "pm_topocheck.hpp" // cells with fewer than 4 faces; boundary topology counts ([TOPOCHECK]) shared by the repair score and the report
#include "pm_dual.hpp" // tet -> poly conversion rules, topological cleanup, smoothing formulas (docs/tet_poly_donusum.md)
#include "pm_debug.hpp" // full debug report: cfg debug on|full, --debug, PM_DEBUG (tee of the output + summary JSON)
#include "pm_localrepair.hpp" // [AUTO-BL] local quality-targeted point relocation around the faces still beyond the limits
#include "pm_cellmerge.hpp"
#include "pm_tani.hpp" // diagnosis output next to the mesh: cellSets / faceSets, polymesher_tani.json, 0/ fields (glue: pm_tanihost.hpp)

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iomanip>
#include <iostream>
#include <map>
#include <memory>
#include <numeric>
#include <queue>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>
#include <cstring>
#include <cerrno>
#include <ctime>
#include <cstdlib>
#include <exception>
#include <new>
#include <charconv>
#include <atomic>
#include <thread>
#include <mutex>
#include <future>
#include <tuple>
#ifdef __GLIBC__
#include <malloc.h> // malloc_trim
#endif
#ifdef _OPENMP
#include <omp.h>
#else
#pragma GCC diagnostic ignored "-Wunknown-pragmas" // the '#pragma omp' lines of a build without OpenMP
#endif

// ---------------------------------------------------------------- scoped timers
// ScopedTimer t("name"); accumulates wall time and call count by name.  Timers nest: the table shows the inclusive
// time and the self time (inclusive minus the timers started inside it), so the self times of all timers plus the
// line "not covered by any timer" add up to the run time.  t.done() ends a timer before its scope ends (phase timers
// in main()); names must be string literals.  Not thread safe: use outside parallel regions only.
// Table printed at the end of main() as lines starting with "  time ".
struct TimerEntry
{
    const char* name;
    double sec = 0, self = 0;
    long calls = 0;
    double selfSer = 0; // PM_PROF: the self time spent outside parallel regions (ParScope)
};
static std::vector<TimerEntry>& timerTable()
{
    static std::vector<TimerEntry> t;
    return t;
}
// PM_PROF=1 (diagnostics only): one line per finished timer of at least 0.02 s with the resident memory then and
// the peak so far (Linux: /proc/self/status), so that the memory high-water mark can be placed inside a stage.
static bool profTimers()
{
    static const bool on = std::getenv("PM_PROF") != nullptr;
    return on;
}
static void profMemory(long& rssKb, long& peakKb)
{
    rssKb = peakKb = 0;
    if (FILE* fp = std::fopen("/proc/self/status", "r"))
    {
        char line[256];
        while (std::fgets(line, sizeof line, fp))
        {
            if (!std::strncmp(line, "VmRSS:", 6)) rssKb = std::atol(line + 6);
            if (!std::strncmp(line, "VmHWM:", 6)) peakKb = std::atol(line + 6);
        }
        std::fclose(fp);
    }
}
// PM_PROF: CPU time of the calling (main) thread and of the whole process (Linux clock_gettime; elsewhere 0).
// process - main = CPU of the OpenMP worker threads during a timer; with OMP_WAIT_POLICY=passive (no spinning) this
// is the parallel work the workers did, so a timer splits into serial and parallel CPU without a ParScope per loop.
static double profThreadCpu()
{
#ifdef CLOCK_THREAD_CPUTIME_ID
    timespec ts;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts) == 0) return double(ts.tv_sec) + 1e-9 * double(ts.tv_nsec);
#endif
    return 0;
}
static double profProcCpu()
{
#ifdef CLOCK_PROCESS_CPUTIME_ID
    timespec ts;
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &ts) == 0) return double(ts.tv_sec) + 1e-9 * double(ts.tv_nsec);
#endif
    return 0;
}
static void profLine(const char* name, double sec, double cpu, double mainCpu = 0, double procCpu = 0)
{
    long rss, peak;
    profMemory(rss, peak);
    std::printf("[PROF] t %-42s %7.3fs cpu %7.3fs bellek_MB=%.0f tepe_MB=%.0f ana_cpu=%.3f isci_cpu=%.3f\n", name, sec, cpu, rss / 1024.0, peak / 1024.0,
                mainCpu, procCpu - mainCpu);
}
// PM_PROF only (diagnostics, no effect on the log without it): split marks inside a long function.  Each mark()
// prints the wall / main-thread CPU / worker CPU since the previous mark ("[PROF] m <where>/<what> ...").
struct ProfMarks
{
    const char* where;
    bool on = profTimers();
    std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();
    double m0 = on ? profThreadCpu() : 0, p0 = on ? profProcCpu() : 0;
    explicit ProfMarks(const char* w) : where(w) {}
    void mark(const char* what)
    {
        if (!on) return;
        const auto t1 = std::chrono::steady_clock::now();
        const double m1 = profThreadCpu(), p1 = profProcCpu();
        std::printf("[PROF] m %s/%-30s %7.3fs ana_cpu=%.3f isci_cpu=%.3f\n", where, what, std::chrono::duration<double>(t1 - t0).count(), m1 - m0,
                    (p1 - p0) - (m1 - m0));
        t0 = t1, m0 = m1, p0 = p1;
    }
};
struct ScopedTimer
{
    const char* name;
    std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();
    ScopedTimer* parent;
    double child = 0;
    bool running = true;
    std::clock_t c0 = profTimers() ? std::clock() : 0; // process CPU time (PM_PROF only)
    double m0 = profTimers() ? profThreadCpu() : 0, p0 = profTimers() ? profProcCpu() : 0;
    double par0 = parNow(), childPar = 0; // PM_PROF: parallel-region seconds at the start / of the child timers
    static double parNow(); // (ParProf totals; defined after ParProf)
    static ScopedTimer*& top()
    {
        static ScopedTimer* p = nullptr;
        return p;
    }
    explicit ScopedTimer(const char* n) : name(n), parent(top()) { top() = this; }
    void done()
    {
        if (!running) return;
        running = false;
        top() = parent;
        const double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        if (parent) parent->child += s;
        double ser = 0; // PM_PROF: own time outside the parallel regions
        if (profTimers())
        {
            const double par = parNow() - par0;
            if (parent) parent->childPar += par;
            ser = std::max(0.0, (s - child) - (par - childPar));
        }
        if (s >= 0.02 && profTimers()) profLine(name, s, double(std::clock() - c0) / CLOCKS_PER_SEC, profThreadCpu() - m0, profProcCpu() - p0);
        auto& tab = timerTable();
        for (auto& e : tab)
            if (e.name == name || std::strcmp(e.name, name) == 0)
            {
                e.sec += s, e.self += s - child, e.selfSer += ser, ++e.calls;
                return;
            }
        tab.push_back({name, s, s - child, 1, ser});
    }
    ~ScopedTimer() { done(); }
    ScopedTimer(const ScopedTimer&) = delete;
    ScopedTimer& operator=(const ScopedTimer&) = delete;
};
// ---------------------------------------------------------------- threads (OpenMP)
// Number of threads of the program's own parallel loops (Gmsh has its own setting): cfg 'threads',
// 0 = all cores.  The environment variable PM_THREADS, if set, overrides it.  Every parallel loop
// gives results bit-identical to the serial code for any thread count: per-item work in parallel,
// everything order dependent (float sums, flags, counters) combined serially in the original order.
// ScopedTimer is not thread-safe: never construct one inside a parallel region.
static int g_threads = 0;
static int ompThreads()
{
#ifdef _OPENMP
    static const int env = [] {
        const char* e = std::getenv("PM_THREADS");
        return e && *e ? std::atoi(e) : -1;
    }();
    const int n = env >= 0 ? env : g_threads;
    return n > 0 ? n : std::max(1, omp_get_num_procs());
#else
    return 1;
#endif
}
// parallel loops are not worth it below this many (cheap) items
static int ompThreadsFor(long nItems, long minPerThread = 2000)
{
    const int n = ompThreads();
    return int(std::max(1L, std::min<long>(n, nItems / std::max(1L, minPerThread))));
}

// ---------------------------------------------------------------- CPU time and parallel fraction (diagnostics)
// cpuSeconds(): CPU time of the process (all threads) - printed on every "[STAGE] <NAME> end" line (cpu_s=, with the
// thread count is_parcacigi=) so that the owner can see on his machine how much of a stage ran on several cores
// (cpu_s / wall ~ cores used).  std::clock() is not usable for this: on Windows it is wall time.
#ifdef _WIN32
extern "C" __declspec(dllimport) void* __stdcall GetCurrentProcess(void);
extern "C" __declspec(dllimport) int __stdcall GetProcessTimes(void* process, void* creation, void* exit, void* kernel, void* user);
#endif
// HighQoS (Windows only, default; the mesh does not depend on it): the process opts out of execution-speed power
// throttling (EcoQoS) with SetProcessInformation(ProcessPowerThrottling, ControlMask = EXECUTION_SPEED, StateMask = 0),
// i.e. asks for HighQoS even when the GUI window that started it is not in focus / minimised (Windows otherwise infers
// the QoS of a child of a window from the window's visibility and may prefer efficient cores / lower frequencies).
// Prints one line [THREADS] highqos=... so that a run shows whether the call succeeded.  PM_HIGHQOS=0 (diagnostics,
// for comparison runs): the call is not made.  Elsewhere nothing is done and nothing printed.
#ifdef _WIN32
extern "C" __declspec(dllimport) int __stdcall SetProcessInformation(void* process, int infoClass, void* info, unsigned long size);
#endif
static void requestHighQos()
{
#ifdef _WIN32
    const char* e = std::getenv("PM_HIGHQOS");
    if (e && *e && std::atoi(e) == 0)
    {
        std::printf("[THREADS] highqos=kapali (PM_HIGHQOS=0)\n");
        return;
    }
    struct { unsigned long Version, ControlMask, StateMask; } st = {1, 0x1, 0x0}; // PROCESS_POWER_THROTTLING_STATE, EXECUTION_SPEED off
    const int ok = SetProcessInformation(GetCurrentProcess(), 4 /* ProcessPowerThrottling */, &st, sizeof st);
    std::printf("[THREADS] highqos=%s (SetProcessInformation ProcessPowerThrottling EXECUTION_SPEED kapali)\n", ok ? "evet" : "hayir");
#endif
}
static double cpuSeconds()
{
#ifdef _WIN32
    unsigned long long c = 0, e = 0, k = 0, u = 0; // FILETIME: 100 ns units
    if (!GetProcessTimes(GetCurrentProcess(), &c, &e, &k, &u)) return 0;
    return double(k + u) * 1e-7;
#else
    timespec ts;
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &ts) != 0) return double(std::clock()) / CLOCKS_PER_SEC;
    return double(ts.tv_sec) + 1e-9 * double(ts.tv_nsec);
#endif
}
// PM_PROF=1: wall time spent inside the parallel regions of the program's own loops (ParScope placed right before a
// '#pragma omp parallel'), summed per stage.  'par' = regions big enough to use more than one thread on a large
// machine (n >= 2 x the per-thread minimum), 'small' = regions that stay on one thread; the rest of the stage is
// serial code.  With one thread this splits a stage into its parallelisable part p and its serial part s (Amdahl:
// T(N) ~ s + p / N).  Off (no clock read) without PM_PROF; never inside a parallel region (nested scopes ignored).
struct ParProf
{
    double par = 0, small = 0;
    long nPar = 0, nSmall = 0;
};
static ParProf& parProf()
{
    static ParProf p;
    return p;
}
struct ParScope
{
    bool on = false, big = false;
    std::chrono::steady_clock::time_point t0;
    ParScope(long nItems, long minPerThread = 2000)
    {
        if (!profTimers()) return;
#ifdef _OPENMP
        if (omp_in_parallel()) return;
#endif
        on = true, big = nItems >= 2 * std::max(1L, minPerThread), t0 = std::chrono::steady_clock::now();
    }
    ~ParScope()
    {
        if (!on) return;
        const double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        ParProf& p = parProf();
        if (big) p.par += s, ++p.nPar;
        else p.small += s, ++p.nSmall;
    }
    ParScope(const ParScope&) = delete;
    ParScope& operator=(const ParScope&) = delete;
};
double ScopedTimer::parNow() { return profTimers() ? parProf().par + parProf().small : 0.0; }

// Merge levels of a parallel merge sort: v consists of nT sorted runs [b[i], b[i+1]); they are merged pairwise, level by
// level, until one run is left.  Every merge is split into 'parts' independent pieces by co-ranking (merge path: the
// piece boundaries are found by binary search in both runs), so all threads work on every level - also on the last one,
// which is a single merge (the former std::inplace_merge ran it on one thread).  The merges go out of place (ping-pong
// between v and one buffer of the same size).  The result is std::merge's result of every pair of runs, i.e. exactly
// what the former inplace_merge chain gave, whatever the thread count (with ties of identical elements only: unique).
template <class T, class Cmp>
static void mergeRunsParallel(std::vector<T>& v, const std::vector<int64_t>& b, int nT, Cmp cmp)
{
    std::vector<T> buf(v.size());
    T* src = v.data();
    T* dst = buf.data();
    struct Task
    {
        int64_t a0, a1, b0, b1, out; // A = src[a0, a1), B = src[b0, b1) -> dst[out, ...); b0 == b1 and a1 == b0: plain copy
        int pieceNo, pieces;
    };
    for (int w = 1; w < nT; w *= 2)
    {
        int nMerge = 0;
        for (int i = 0; i < nT; i += 2 * w) nMerge += i + w < nT;
        const int pieces = std::max(1, nT / std::max(1, nMerge));
        std::vector<Task> tasks;
        for (int i = 0; i < nT; i += 2 * w)
        {
            const int64_t a0 = b[i], mid = b[std::min(i + w, nT)], e = b[std::min(i + 2 * w, nT)];
            for (int j = 0; j < pieces; ++j) tasks.push_back({a0, mid, mid, e, a0, j, pieces}); // e == mid: a lone run, copied
        }
#pragma omp parallel for num_threads(nT) schedule(dynamic, 1)
        for (int64_t q = 0; q < int64_t(tasks.size()); ++q)
        {
            const Task& t = tasks[size_t(q)];
            const int64_t na = t.a1 - t.a0, nb = t.b1 - t.b0, tot = na + nb;
            const int64_t k0 = tot * t.pieceNo / t.pieces, k1 = tot * (t.pieceNo + 1) / t.pieces;
            const T* A = src + t.a0;
            const T* B = src + t.b0;
            // number of elements of A among the first k outputs of std::merge (A first on ties)
            auto corank = [&](int64_t k) {
                int64_t lo = std::max<int64_t>(0, k - nb), hi = std::min(k, na);
                while (lo < hi)
                {
                    const int64_t m = lo + (hi - lo) / 2;
                    if (!cmp(B[k - m - 1], A[m])) lo = m + 1; // B[k-m-1] >= A[m]: A[m] still belongs to the first k
                    else hi = m;
                }
                return lo;
            };
            const int64_t i0 = corank(k0), i1 = corank(k1);
            std::merge(A + i0, A + i1, B + (k0 - i0), B + (k1 - i1), dst + t.out + k0, cmp);
        }
        std::swap(src, dst);
    }
    if (src != v.data()) v.swap(buf);
}

// std::sort in parallel (sorted chunks, merged pairwise).  Only for elements without ties (or
// whose equal elements are identical): then the sorted order is unique, whatever the algorithm.
template <class T>
static void parallelSort(std::vector<T>& v)
{
    const int64_t n = int64_t(v.size());
    const int nT = ompThreadsFor(long(std::min<int64_t>(n, 1L << 30)), 50000);
    if (nT <= 1)
    {
        std::sort(v.begin(), v.end());
        return;
    }
    std::vector<int64_t> b(nT + 1);
    for (int i = 0; i <= nT; ++i) b[i] = n * i / nT;
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int i = 0; i < nT; ++i) std::sort(v.begin() + b[i], v.begin() + b[i + 1]);
    mergeRunsParallel(v, b, nT, std::less<T>());
}

static void printTimers(double total)
{
    double covered = 0;
    for (auto& e : timerTable())
    {
        std::printf("  time %-40s %8.2fs  (%ld call%s)  self %.2fs\n", e.name, e.sec, e.calls, e.calls == 1 ? "" : "s", e.self);
        covered += e.self;
    }
    std::printf("  time %-40s %8.2fs  of %.2fs total\n", "(not covered by any timer)", total - covered, total);
}

// ---------------------------------------------------------------- memory probe (diagnostic)
// PM_MEM=1 (or PM_DIAG=1) prints one line "[MEM] stage=<NAME> rss=<MB> tepe=<MB>" at the end of every pipeline
// stage: resident set size now and its high-water mark so far (Linux: VmRSS / VmHWM of /proc/self/status; Windows:
// working set / peak working set via K32GetProcessMemoryInfo; other systems print nothing).  PM_MEM=2 adds marks inside the stages ("[MEM] nokta=<where> ...").  Without the switch
// nothing is printed and nothing is read: no other output changes.
static int memLevel()
{
    static const int lv = [] {
        const char* e = std::getenv("PM_MEM");
        if (e && *e) return std::atoi(e);
        return std::getenv("PM_DIAG") ? 1 : 0;
    }();
    return lv;
}
#ifdef _WIN32
// Declared here instead of <windows.h> / <psapi.h> to keep the min / max macros out of this file.
struct PmProcMemCounters
{
    unsigned long cb, PageFaultCount;
    size_t PeakWorkingSetSize, WorkingSetSize, QuotaPeakPagedPoolUsage, QuotaPagedPoolUsage,
        QuotaPeakNonPagedPoolUsage, QuotaNonPagedPoolUsage, PagefileUsage, PeakPagefileUsage;
};
extern "C" __declspec(dllimport) void* __stdcall GetCurrentProcess(void);
extern "C" __declspec(dllimport) int __stdcall K32GetProcessMemoryInfo(void*, PmProcMemCounters*, unsigned long);
#endif
static bool memRead(double& rssMb, double& peakMb)
{
    rssMb = peakMb = 0;
#ifdef __linux__
    std::FILE* f = std::fopen("/proc/self/status", "r");
    if (!f) return false;
    char line[256];
    long rss = -1, hwm = -1;
    while (std::fgets(line, sizeof line, f))
    {
        if (!std::strncmp(line, "VmRSS:", 6)) rss = std::atol(line + 6);
        else if (!std::strncmp(line, "VmHWM:", 6)) hwm = std::atol(line + 6);
    }
    std::fclose(f);
    if (rss < 0 || hwm < 0) return false;
    rssMb = rss / 1024.0, peakMb = hwm / 1024.0;
    return true;
#elif defined(_WIN32)
    // Windows / MinGW: working set now and its peak (K32GetProcessMemoryInfo, kernel32; no -lpsapi needed).
    PmProcMemCounters c;
    std::memset(&c, 0, sizeof c);
    c.cb = sizeof c;
    if (!K32GetProcessMemoryInfo(GetCurrentProcess(), &c, sizeof c)) return false;
    rssMb = c.WorkingSetSize / 1048576.0, peakMb = c.PeakWorkingSetSize / 1048576.0;
    return true;
#else
    return false;
#endif
}
// Hands freed heap pages back to the system (glibc only; elsewhere a no-op).  Called after the large releases
// (Gmsh mesh, dual data): the tet mesher's working memory is freed in many pieces that glibc otherwise keeps
// resident.  Has no effect on any result.
static void memTrim()
{
#ifdef __GLIBC__
    malloc_trim(0);
#endif
}
// Determinism guard for Gmsh's HXT tet optimiser (found in Gmsh 4.15, kept for Gmsh 5.0; contrib/hxt/tetMesh).  Its edge removal and smoothing passes
// (hxt_edgeRemoval.c, hxt_smoothing.c) write only the 'creation' half of the per-tet date record {creation, check} of
// the tets they create, and the small polyhedron reconnection later reads 'check' of such a tet (hxtSPR_opti:
// lastCheck, then verifyDates: creation >= lastCheck).  For a tet slot that was never used before, 'check' is the
// uninitialised content of a realloc'ed heap block: stale heap data, which holds the low 16 bits of heap pointers, so it
// changes with ASLR (valgrind: one 'Conditional jump depends on uninitialised value' in the TET stage).  Seen as a rare
// (~5 %) different tet mesh for the same input, with one thread, without any race.  A fixed malloc fill makes that
// content the same on every run (and on every thread count): 0xFE bytes, i.e. 'check' is large, which skips the repeated
// SPR attempt exactly as the usual stale content does; the zero fill (the rare outcome) would not.  glibc only (mallopt
// M_PERTURB); the Windows heap is not covered (patch Gmsh: set .check in those passes, or build it with this fix).
// Opt out: PM_HEAPFILL=0.  Has no effect on any result other than removing that run-to-run variation.
struct HxtHeapFill
{
    bool on = false;
    int prev = 0;
    HxtHeapFill()
    {
#ifdef __GLIBC__
        const char* e = std::getenv("PM_HEAPFILL");
        if (e && e[0] == '0') return;
        const char* u = std::getenv("MALLOC_PERTURB_"); // the user's own setting (restored afterwards)
        prev = u ? std::atoi(u) & 0xff : 0;
        on = mallopt(M_PERTURB, 1) == 1;
#endif
    }
    ~HxtHeapFill()
    {
#ifdef __GLIBC__
        if (on) mallopt(M_PERTURB, prev);
#endif
    }
    HxtHeapFill(const HxtHeapFill&) = delete;
    HxtHeapFill& operator=(const HxtHeapFill&) = delete;
};
static void memMark(const char* key, const char* name, int level = 1)
{
    if (memLevel() < level) return;
    double r, p;
    if (memRead(r, p)) std::printf("[MEM] %s=%s rss=%.1f tepe=%.1f\n", key, name, r, p);
}

// ============================================================ basic geometry

struct Vec3
{
    double x = 0, y = 0, z = 0;
};
static Vec3 operator+(Vec3 a, Vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static Vec3 operator-(Vec3 a, Vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static Vec3 operator*(double s, Vec3 a) { return {s * a.x, s * a.y, s * a.z}; }
static double dot(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static Vec3 cross(Vec3 a, Vec3 b)
{
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
static double mag(Vec3 a) { return std::sqrt(dot(a, a)); }
static Vec3 unit(Vec3 a)
{
    double m = mag(a);
    return m > 0 ? (1.0 / m) * a : a;
}
static double comp(const Vec3& a, int i) { return i == 0 ? a.x : i == 1 ? a.y : a.z; }

// rigid transform x -> R x + t  (periodicity)
struct Xform
{
    double R[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
    Vec3 t;
    Vec3 axis; // rotation: unit axis (zero for a translation)
    // part of a displacement that a point mapped onto itself (on the rotation axis) may have: along the axis
    Vec3 fixedPart(Vec3 d) const { return dot(d, axis) * axis; }
    Vec3 rot(Vec3 v, int k = 1) const // apply R^k to a vector
    {
        for (; k > 0; --k)
            v = {R[0][0] * v.x + R[0][1] * v.y + R[0][2] * v.z, R[1][0] * v.x + R[1][1] * v.y + R[1][2] * v.z,
                 R[2][0] * v.x + R[2][1] * v.y + R[2][2] * v.z};
        for (; k < 0; ++k)
            v = {R[0][0] * v.x + R[1][0] * v.y + R[2][0] * v.z, R[0][1] * v.x + R[1][1] * v.y + R[2][1] * v.z,
                 R[0][2] * v.x + R[1][2] * v.y + R[2][2] * v.z};
        return v;
    }
    Vec3 pt(Vec3 p) const { return rot(p) + t; }
    static Xform rotation(Vec3 o, Vec3 axis, double angleRad)
    {
        Xform X;
        Vec3 u = unit(axis);
        double c = std::cos(angleRad), s = std::sin(angleRad), C = 1 - c;
        double R[3][3] = {{c + u.x * u.x * C, u.x * u.y * C - u.z * s, u.x * u.z * C + u.y * s},
                          {u.y * u.x * C + u.z * s, c + u.y * u.y * C, u.y * u.z * C - u.x * s},
                          {u.z * u.x * C - u.y * s, u.z * u.y * C + u.x * s, c + u.z * u.z * C}};
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) X.R[i][j] = R[i][j];
        X.t = o - X.rot(o);
        X.axis = u;
        return X;
    }
};

// static kd-tree, nearest-neighbour queries
struct KdTree
{
    std::vector<Vec3> p;
    std::vector<int> idx;
    void build(const std::vector<Vec3>& pts)
    {
        p = pts;
        idx.resize(p.size());
        std::iota(idx.begin(), idx.end(), 0);
        rec(0, int(idx.size()), 0);
    }
    void rec(int lo, int hi, int d)
    {
        if (hi - lo <= 1) return;
        int mid = (lo + hi) / 2, ax = d % 3;
        std::nth_element(idx.begin() + lo, idx.begin() + mid, idx.begin() + hi,
                         [&](int a, int b) { return comp(p[a], ax) < comp(p[b], ax); });
        rec(lo, mid, d + 1);
        rec(mid + 1, hi, d + 1);
    }
    int nearest(Vec3 q, double* dist = nullptr) const
    {
        int best = -1;
        double bd = 1e300;
        search(0, int(idx.size()), 0, q, best, bd);
        if (dist) *dist = std::sqrt(bd);
        return best;
    }
    template <class F> void radius(const Vec3& q, double r, F&& fn, int lo = 0, int hi = -1, int d = 0) const
    {
        if (hi < 0) hi = int(idx.size());
        if (lo >= hi) return;
        int mid = (lo + hi) / 2, ax = d % 3;
        const Vec3& m = p[idx[mid]];
        if (dot(m - q, m - q) <= r * r) fn(idx[mid]);
        double diff = comp(q, ax) - comp(m, ax);
        if (diff < r) radius(q, r, fn, lo, mid, d + 1);
        if (diff > -r) radius(q, r, fn, mid + 1, hi, d + 1);
    }
    void search(int lo, int hi, int d, const Vec3& q, int& best, double& bd) const
    {
        if (lo >= hi) return;
        int mid = (lo + hi) / 2, ax = d % 3;
        const Vec3& m = p[idx[mid]];
        double d2 = dot(m - q, m - q);
        if (d2 < bd) bd = d2, best = idx[mid];
        double diff = comp(q, ax) - comp(m, ax);
        if (diff < 0)
        {
            search(lo, mid, d + 1, q, best, bd);
            if (diff * diff < bd) search(mid + 1, hi, d + 1, q, best, bd);
        }
        else
        {
            search(mid + 1, hi, d + 1, q, best, bd);
            if (diff * diff < bd) search(lo, mid, d + 1, q, best, bd);
        }
    }
};

using Tri = std::array<int, 3>;
static Tri sortedTri(int a, int b, int c)
{
    Tri t{a, b, c};
    std::sort(t.begin(), t.end());
    return t;
}
struct TriHash
{
    size_t operator()(const Tri& t) const
    {
        uint64_t h = 1469598103934665603ull;
        for (int v : t) h = (h ^ uint64_t(uint32_t(v))) * 1099511628211ull;
        return size_t(h);
    }
};
static uint64_t edgeKey(int a, int b)
{
    if (a > b) std::swap(a, b);
    return (uint64_t(uint32_t(a)) << 32) | uint32_t(b);
}

#include "pm_tetextract.hpp" // TagIndex (Gmsh node tag -> index), TetFaceCount (face multiplicities of a tet list), compact tet numbering

// ============================================================ configuration

struct PatchDef
{
    std::string name, type = "wall"; // wall | patch | inlet | outlet | symmetry | cyclic
    std::vector<int> faces;
    std::vector<Vec3> near;
    std::vector<std::string> labels;
};
struct PeriodicDef
{
    std::string a, b;
    bool rotational = true;
    Vec3 origin, axis{0, 0, 1}, shift;
    double angleDeg = 0;
};
struct Config
{
    std::string geometry;
    double scale = 1, minSize = -1, maxSize = -1, growth = 1.2, curvatureAngle = 18, featureAngle = 40;
    std::string defaultPatch = "walls";
    std::vector<PatchDef> patches;
    std::vector<std::pair<std::string, double>> faceSizes; // patch name, size
    std::vector<std::pair<int, double>> bodySizes;         // volume id, size
    struct Region // region <name> fluid|solid volumes <ids> ... : multi-region (CHT) mesh, pm_cht.hpp
    {
        std::string name;
        bool fluid = true;
        std::vector<int> volumes;
        double hMin = 0, hMax = 0, hCell = 0; // minSize, maxSize, maxCellSize of the region (0: the global value)
        int nThick = 0;                       // thicknessCells of a solid (0: not requested)
    };
    std::vector<Region> regions;
    double regionTol = 0; // regionTolerance: contact tolerance between the regions (CAD units)
    bool regionCheck = false; // regionCheck on: only prepare the CAD and list the shared walls (CHTWALL lines), no mesh
    struct Boi
    {
        Vec3 lo, hi;
        double size;
    };
    std::vector<Boi> bois;
    struct BoiBody // body of influence given by a CAD solid: 'boiBody file <step> <size>' | 'boiBody volume <id> <size>'
    {
        std::string file; // STEP file of the BOI solid(s) (empty: a volume of the main geometry)
        int volume = -1;  // volume id of the main geometry (as printed by --list)
        double size = 0;
    };
    std::vector<BoiBody> boiBodies;
    bool boiBelowMinSize = false; // boiBelowMinSize on: box BOI / boiBody sizes may go below minSize inside (and around) the BOI
    std::vector<PeriodicDef> periodics;
    std::vector<std::string> layerPatches;
    int nLayers = 0;
    double layerGrowth = 1.2, transition = 0.272, firstHeight = -1;
    double lastRatioH1 = -1;        // 'layers ... lastRatio <h1> <ratio>' (layerMode 3, Fluent last-ratio, opt-in)
    double firstHeightRel = -1;     // 'layers ... firstHeightRel <f>' (layerMode 0): h_1 = f x reference L_b (one value)
    int firstHeightRef = 0;         // layerFirstHeightRef median (0) | min (1) | mean (2)
    bool layerConstant = false;     // layerConstant on: constant h_1 and constant N on every wall node (only the growth varies)
    bool layerConstantSet = false;  // layerConstant given in the cfg (otherwise: on for firstHeight / firstHeightRel / lastRatio)
    double layerConstantLast = 0;   // layerConstant ... lastRatio <ratio>: last layer ~ ratio x L_b (0: 'growth' everywhere)
    double layerConstantMaxGrowth = 0; // layerConstant ... maxGrowth <g> (0: no bound)
    bool layerConstantKeepSharp = false; // layerConstant ... sharpEdges keep: N layers at sharp concave edges too (no stair)
    double maxNonOrtho = 70, maxSkewness = 4;
    double maxNonOrthoCap = 0; // maxNonOrthoCap: angle no face may exceed in the last local repair, even at the cost of skewness (0: off)
    int layerSmoothIter = 100;
    int optimizeSweeps = 40;    // quality-driven point relocation sweeps (0 = off)
    double optimizeMargin = 0.93; // after success: polish against limits scaled by this factor
    bool renumber = true;         // reverse Cuthill-McKee cell renumbering before writing
    int debugLevel = 0;           // debug off|on|full (pm_debug.hpp): 0 | 1 | 2
    std::string debugFile;        // debugFile <path.log> ("": <out>/polyMesher_debug.log)
    bool diagLight = true;        // diagnostics light (default since v27): skip the heavy report-only checks (mesh, GUI-read lines and validity checks unchanged)
    bool capRecordGiven = false;  // capRecord named in the cfg (diagnostics light still writes it)
    bool planarFaces = true;      // PLANAR stage: faces within facePlanarTol (point motion, then cuts)
    double facePlanarTol = 0.05;  // warp tolerance W = d / D_h (project decision, docs/duzlem_yuzler.md)
    double planarVolumeKeep = 0.7;   // planar point motion: a cell may not shrink below this share of its volume (0: off)
    int cadProjCache = 1;         // (v33.5) cadProjectionCache on (default) | off | <file>: exact memo of the CAD projections (pm_projcache.hpp)
    std::string cadProjCacheFile; // explicit persistent file ('' = next to surfaceSave / surfaceLoad)
    bool planarColoring = true;   // point motion pass in tile-colour order (parallel, thread-count independent); off: node order (v24, serial)
    double planarSoftNonOrtho = 0;   // planar point motion: no face raised above max(before, this) degrees (0: off; 35 on the swirler: more faces cut, P95 27.4 -> 30.6, so off)
    int planarSweeps = 30;        // sweeps of the planarising point motion (0 = off)
    bool planarSplit = true;      // cut the faces still above the tolerance
    bool planarSplitSet = false;  // (v33.8) planarSplit given in the cfg
    double planarMinPieceArea = 0.02; // smallest area share of a piece a cut may create
    bool planarStrict = false;    // cut also where the pieces break a quality limit (planarity before quality)
    bool faceTetPolish = true;    // final optimiser pass on the face decomposition tets (particle tracking)
    // (v33.8) checkMesh requirements of the volume mesh (OpenFOAM 'checkMesh -allGeometry' errors): no face with poor
    // decomposition tets, no cell with determinant < minCellDeterminant, no concave cell (face planes), no face with
    // interpolation weight < minFaceWeight.  'checkMeshLimits off': measured and reported only.
    bool checkMeshLimits = true;
    double minCellDeterminant = 1e-3; // OpenFOAM primitiveMesh::checkCellDeterminant
    double minFaceWeight = 0.05;      // OpenFOAM primitiveMesh::checkFaceWeight
    int layerDetGuard = -1;           // layerDetGuard on|off (-1: = checkMeshLimits): BL growth floor for the cell determinant
    double layerDetMaxGrowth = 2.5;   // largest growth the determinant guard may give a column
    bool faceTetPolishLocal = false; // faceTetPolish local (v28): pass after the smoothing with local rollback (see below)
    int surfaceCleanup = 0;          // surfaceCleanup (v33.1): 0 first (default), 1 onFail (v33), 2 off
    bool faceTetGateStrict = false;  // faceTetGate strict (v29): the volume-transition improvement adds no poor decomposition tet
    bool faceTetGateRepair = false;  // faceTetGate repair (v29): local face-tet pass after the volume-transition improvement
    bool planarTetSplit = false;   // v28: PLANAR also cuts faces with a poor decomposition tet into good pieces (particle tracking)
    double splitAngle = 215; // fluid angle above which cells on a sharp solid edge are split
    double layerReach = 4;
    double layerGapFactor = 0.3; // max share of a gap one wall's layers may take (0 = off)
    double layerPinAngle = 88;   // wall edges sharper than this (normal deviation) collapse the layers; below it they wrap around the edge
    bool uniformFaces = false;   // one surface mesh size per CAD face (false: curvature-graded sizes inside faces)
    bool autoFaces = true;       // curved faces: one size per face; planar faces: graded from their edges at growthRate
    std::set<int> gradedFaces;   // (set in main) CAD faces meshed with sizes graded inside the face (auto sizing)
    double faceSizeRatio = 1.5;  // largest size ratio between CAD faces sharing an edge (uniform sizing)
    // surface size field of the final pass (pm_surf.hpp, docs/yuzey_iyilestirme.md); all off = previous behaviour
    bool localFaces = false;     // faceSizing local: size evaluated by position on every CAD face (no per-face number)
    int surfCurvatureSet = -1;   // surfaceCurvature on|off given explicitly (-1: not given -> on with faceSizing local, else off)
    bool surfCurvature = false;  // local CAD curvature limit kept in the final surface pass
    double surfGrowth = -1;      // surfaceGrowth: in-face size growth (length ratio); -1: growthRate; 0: off (no limit)
    double gapCells = 0;         // gapCells N: surface proximity h <= D / N across the fluid gap between walls (0: off)
    double gapAngle = 45;        // gapAngle: the two fluid normals must be opposed within this angle
    std::vector<std::string> gapPatches; // gapCells ... patches a b: source walls (empty: every wall)
    bool cadFastParam = false;   // cadFastParam on: surface size field takes the mesher's (u, v) of interior nodes (no CAD projection)
    double narrowFaceCells = 0;  // narrowFaceCells N: h <= local face width / N on faces spanned by first-pass triangles (0: off)
    int narrowSpread = 0;        // narrowFaceSpread n: narrow-face size returns to the surrounding size within n cells (0: off = v28)
    double narrowAspect = 1;     // narrowFaceSpread ... aspect A: strip length along the strip <= A x width (one row across); 1 = strip size = width
    double narrowMaxGrowth = 1.3; // narrowFaceSpread ... maxGrowth g: largest growth ratio of the band on the neighbouring faces
    bool featureFromWall = true;  // featureEdges wall: the dual takes the feature-edge decision of the original wall surface (cap: lifted cap)
    bool capCreases = false;      // capCreases on: a cap crease inside a CAD face is a feature edge of the dual (up to v34.0)
    bool featureUnion = true;     // featureEdges union (default since v29; with featureFromWall): cap decision OR sharp on the original wall surface
    bool cadFeatures = true;      // (v33.2) cadFeatures on: CAD face borders are feature edges (needle guard); off: v33.1
    bool reviewQuality = true;
    bool concaveFix = true; // concave cells of the final mesh: face pairs merged, core points moved (pm_convex.hpp)
    std::string surface6 = "auto";
    bool surfImprove = false;    // surfaceImprove on: CAD-constrained node regularisation of the surface triangles before the BL
    int surfImproveSweeps = 5;   // surfaceImproveSweeps
    double surfImproveMinGain = 0.01; // surfaceImproveGain: smallest relative gain of the worst incident triangle quality that accepts a move
    bool layerPerFace = false;   // one layer thickness per CAD face (false: thickness follows the local cell size)
    double layerBlendSlope = -1;  // largest thickness change per unit wall distance (-1: 0.3 face mode, 0.2 local mode)
    double layerSmoothSlope = 0;  // layerThicknessSmooth <s> [up <f>]: |dT/ds| <= s over the wall (0: off, v29)
    double layerSmoothUp = 1;     // raise factor of the upper envelope (1: only thinning)
    double layerNarrowEdges = 0;  // layerNarrowEdges <lambda>: common direction of sharp edges closer than lambda x max(L_b, T) (0: off, v29)
    double layerPinSlope = 0.5;  // layer thickness may grow by this much per unit distance from a collapsed edge
    int threads = 0;          // OpenMP threads of polyMesher's own loops (0 = all cores); results do not depend on it
    int tetThreads = 1;       // Gmsh threads for the tet meshing (0 = all cores); HXT with > 1 is not reproducible
    int surfaceThreads = 1;   // Gmsh threads for curve / surface meshing (parallel 1D/2D is not reproducible)
    int tetOptimize = 1;      // Gmsh Mesh.Optimize for the tet meshing (1 = as before; 0 = off, evaluation option)
    double tetOptimizeThreshold = -1; // Gmsh Mesh.OptimizeThreshold (-1: Gmsh default 0.3, not set)
    int tetReproducible = 0;           // 1: Gmsh Mesh.Reproducible during the tet meshing (0: not set)
    bool cellLimitGiven = false;
    double maxCellSize = -1;  // largest target size of the volume fill (default: maxSize); may exceed maxSize
    double cellEdgeFactor = 0.75; // explicit maxCellSize -> tet target edge (poly cells come out larger than the tet edges); swirler 2026-11-21: 0.75 keeps the largest cell V^(1/3) below the limit (5.66 / 5.97), 0.6 left the core at ~60 %
    bool tetHxt = true;       // tet algorithm: false Delaunay, true HXT
    std::string mesher = "gmsh"; // mesh kernel: gmsh (default) | mimesh (in-house, pm_kernel_select.hpp)
    std::string foamCase, fluentFile, surfaceOnly;
    bool meshBinary = true;   // meshFormat binary|ascii: OpenFOAM polyMesh / Fluent .msh written as binary (default since v27.1) or ASCII (bytes as v26 / v27)
    std::string surfaceSave, surfaceLoad; // saved surface mesh (pm_surfreuse.hpp, docs/yuzey_yeniden_kullanim.md)
    // (v33.6, A1, EXPERIMENTAL) region meshing through frozen interfaces (pm_iface.hpp, docs/bolgeli_ag_sozlesmesi.md)
    struct IfaceKey
    {
        std::string patch, file;
        bool wall = false; // '... wall': fluid-solid wall of a CHT model (docs/cht_cok_bolge.md); layers allowed on the writing side
    };
    std::vector<IfaceKey> ifaceWrite, ifaceRead; // interfaceWrite / interfaceRead <patch> <file.pmif> (A0 names a0Interface* accepted)
    std::string regionName;                       // regionName <name> (default: the cfg file name without extension)
    bool ifaceSnap = true;                        // interfaceSnap on|off: fallback snap of non-bit-identical interface points
    std::string sizeRecWrite, sizeRecRead;        // sizeRecordWrite / sizeRecordRead <file> (pm_yerelboyut.hpp: region-independent sizes)
    bool sizeRecOnly = false;                     // sizeRecordOnly on: stop after the record is written
    int ifaceSizing = 0;                          // interfaceSizing off (0, default) | on (1) | buffer (2): sizes from the frozen interface
    // ---- boundary layers first (default) / legacy shrink method
    bool layerMethodSet = false;    // layerMethod given explicitly in the cfg
    bool layerFirst = true;         // layerMethod first (BL prisms before the core tets) | legacy (shrink the finished poly mesh)
    bool layersGiven = false;       // a 'layers' line was read
    int layerMode = 2;              // 0 firstHeight, 1 aspectRatio, 2 transition (the mode named last on the 'layers' line)
    double aspectRatio = -1;        // A_1 of the aspect-ratio mode: h_1 = L_b / A_1
    double layerGrowthRaw = 1.2, nLayersRaw = 0; // as read (validated later with a clear message)
    double layerGroupAngle = 30;    // [deg] normal-group angle of the direction candidate
    int layerNormalSmooth = 10;     // direction smoothing sweeps
    bool layerConcaveOffset = false; // concave wall edges: column length T / q (layer top = offset of both walls)
    double layerMaxTilt = 40;       // [deg] largest tilt by the direction smoothing
    bool layerCellCheck = false;    // predict the polygonal layer cells before the tets and thin failing columns
    bool layerJunctionThinning = false; // 'on': junction thinning from the first pass (and feedback passes with passes > 1)
    int jtMode = 0;                 // layerJunctionThinning: 0 auto (default: a second pass only when the first one fails), 1 on, -1 off
    double jtFactor = 0.5;          // layerJunctionThinning: thickness factor per pass at a failing column
    int jtPasses = 1;               // layerJunctionThinning: largest number of full passes (feedback only with >= 2)
    int jtRings = 2;                // layerJunctionThinning: neighbour rings over which the factor ramps back to 1
    double jtEnd = 0.65;            // layerJunctionThinning: columns squeezed below this x request by the validity rounds end
    double orthoPolish = 0.2;       // BL-first: relax cells whose polyhedral orthogonal quality is below this (0 = off)
    bool layerStrictNormal = false; // optimiser may not turn a layer step against its wall-face normal (costs quality at saddle corners)
    bool layerWarpSplit = true;     // layerWarpSplit: cut the columns whose thin layer cells would not contain their centroid
    bool layerSectorSplit = false;  // experimental: split wall polygons that wrap around a sharp solid edge
    bool layerOptimize = true;      // layer points above the wall are candidates of the quality optimiser (validated per column)
    bool layerOffsetCorrection = false; // distance correction after the direction change
    double layerTerminateAngle = 75;    // [deg]
    double layerGapClearance = -1, layerGapClearanceRel = 0.5; // clearance c: length | ratio of the local base size
    double layerHeightFloor = -1, layerHeightFloorRel = 0.05;   // floor: length | ratio of the requested height
    bool layerStair = false;        // layerTermination stair | full
    bool layerPinchError = false;   // (v33.9) layerPinchPoint error | end (default): point contacts of the surface with layers
    int layerKeepFirst = 0;         // 1 'on': keep h_1, squeeze the upper layers; 2 'grow' (Fluent-like): keep h_1, lower the growth, then drop layers
    bool layerRegularise = true;    // midpoint regularisation candidate with rollback
    std::string blRecord = "";      // BL record file ("": <output>/bl_kayit.json, "off": none)
    std::string runRecord = "";     // reproducibility record ("": <output>/polyMesher_kayit.json, "off": none)
    int diagSets = 1;               // diagSets auto|on|off (pm_tani.hpp: 1 auto, 2 on, 0 off): cellSets / faceSets + polymesher_tani.json
    bool diagFields = false;        // diagFields on|off: 0/katmanNo, 0/sutunNo, 0/taniKodu (volScalarField)
    std::set<std::string> keepStages; // bl | tet: intermediate meshes kept as VTK next to the records
    // ---- volume size field h(x) (pm_size.hpp): how the surface sizes grow into the volume at growthRate
    int sizeGrowth = 0;             // 0 envelope (straight-line minimum over all surface nodes, no carrier) | 1 graph | 2 source
    int sizeFieldMode = 0;          // 0 geometric (sources = boundary / BL cap) | 1 field (existing field, only reduced)
    bool sizeSingle = false;        // store the node sizes rounded to single precision (compatibility test)
    double sizeCarrierCoarsen = 1;  // carrier tet mesh: factor on the envelope field it is generated with (>= 1)
    bool sizeFaceLinks = true;      // carrier graph: links through shared tet faces in addition to the tet edges
    bool sizeCompare = false;       // print the differences envelope / graph / source on the carrier nodes
    double volumeSizeScale = 1;     // factor on the volume target length handed to the tet mesher (1 = unchanged)
    bool sizeSourcesCap = false;    // sizeSources cap: envelope sources rebuilt from the core boundary after the BL stage (wall: before it)
    bool capStart = false;          // BL cap start control: limit the first core size by the last layer / the remaining gap
    double capThicknessRatio = 3;   // largest start size / real last-layer thickness t_N (0 = off)
    double capGapCells = 2;         // target number of core cells across the remaining gap D_core (0 = off)
    // ---- neighbour volume transition (pm_volratio.hpp); independent of growthRate
    double maxVolumeRatio = 0;      // tau: limit of SC = max neighbour volume ratio (0 = report only)
    double volumeRatioEps = -1;     // eps of the ratio guard [geometry unit^3]; -1: 1e-12 x mean cell volume
    int volumeRatioSweeps = 8;      // sweeps of the local improvement (maxVolumeRatio > 0)
    bool volumeRatioMerge = true;   // small core cells above maxVolumeRatio are merged into a neighbour first
    std::string cfgFile;
    std::vector<std::string> legacyLayerKeys; // legacy-only layer keywords found in the cfg (reported when ignored)
    pct::Options cap;   // BL cap -> core transition keywords (pm_captrans.hpp)
    pmd::Settings dual; // tet -> poly conversion, topological cleanup and smoothing keywords (pm_dual.hpp)
};

static Config readConfig(const std::string& file)
{
    std::ifstream in(file);
    if (!in) throw std::runtime_error("cannot open config " + file);
    Config c;
    c.cfgFile = file;
    std::string line;
    int ln = 0;
    auto onOff = [&](std::istringstream& s, const std::string& key) {
        std::string v;
        s >> v;
        if (v != "on" && v != "off") throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + key + ": on | off");
        return v == "on";
    };
    auto num = [&](std::istringstream& s) {
        double v;
        if (!(s >> v)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": number expected");
        return v;
    };
    auto vec = [&](std::istringstream& s) {
        Vec3 v;
        v.x = num(s), v.y = num(s), v.z = num(s);
        return v;
    };
    while (std::getline(in, line))
    {
        ++ln;
        line = line.substr(0, line.find('#'));
        std::istringstream s(line);
        std::string key, w;
        if (!(s >> key)) continue;
        if (key == "geometry") s >> c.geometry;
        else if (key == "scale") c.scale = num(s);
        else if (key == "minSize") c.minSize = num(s);
        else if (key == "maxSize") c.maxSize = num(s);
        else if (key == "growthRate") c.growth = num(s);
        else if (key == "curvatureAngle") c.curvatureAngle = num(s);
        else if (key == "featureAngle") c.featureAngle = num(s);
        else if (key == "maxNonOrtho") c.maxNonOrtho = num(s);
        else if (key == "maxSkewness") c.maxSkewness = num(s);
        else if (key == "maxNonOrthoCap")
        {
            c.maxNonOrthoCap = num(s);
            if (c.maxNonOrthoCap != 0 && !(c.maxNonOrthoCap > 1 && c.maxNonOrthoCap < 90)) throw std::runtime_error("maxNonOrthoCap: 0 (off) or an angle below 90");
        }
        else if (key == "layerSmoothIter") c.layerSmoothIter = int(num(s)), c.legacyLayerKeys.push_back(key);
        else if (key == "optimizeSweeps") c.optimizeSweeps = int(num(s));
        else if (key == "optimizeMargin") c.optimizeMargin = num(s);
        else if (key == "debug")
        {
            std::string v;
            s >> v;
            const int l = pmdbg::parseLevel(v);
            if (l < 0) throw std::runtime_error(file + ":" + std::to_string(ln) + ": debug: off | on | full");
            c.debugLevel = l;
        }
        else if (key == "debugFile")
        {
            std::getline(s >> std::ws, c.debugFile);
            while (!c.debugFile.empty() && (c.debugFile.back() == ' ' || c.debugFile.back() == '\t' || c.debugFile.back() == '\r')) c.debugFile.pop_back();
            if (c.debugFile.size() >= 2 && c.debugFile.front() == '"' && c.debugFile.back() == '"') c.debugFile = c.debugFile.substr(1, c.debugFile.size() - 2);
            if (c.debugFile.empty()) throw std::runtime_error(file + ":" + std::to_string(ln) + ": debugFile <path.log>");
        }
        else if (key == "diagnostics")
        {
            std::string v;
            s >> v;
            if (v != "full" && v != "light") throw std::runtime_error("diagnostics: full | light");
            c.diagLight = v == "light";
        }
        else if (key == "renumber")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off") throw std::runtime_error("renumber: on | off");
            c.renumber = v == "on";
        }
        else if (key == "planarFaces") c.planarFaces = onOff(s, key);
        else if (key == "planarSplit") c.planarSplit = onOff(s, key), c.planarSplitSet = true;
        else if (key == "planarStrict") c.planarStrict = onOff(s, key);
        else if (key == "planarColoring") c.planarColoring = onOff(s, key);
        else if (key == "cadProjectionCache") // (v33.5) on | off | <file>
        {
            std::string v;
            std::getline(s, v);
            const size_t a = v.find_first_not_of(" \t\r"), b = v.find_last_not_of(" \t\r");
            v = a == std::string::npos ? "" : v.substr(a, b - a + 1);
            if (v.size() >= 2 && v.front() == '"' && v.back() == '"') v = v.substr(1, v.size() - 2);
            if (v.empty()) throw std::runtime_error(file + ":" + std::to_string(ln) + ": cadProjectionCache: on, off or a file name expected");
            if (v == "off") c.cadProjCache = 0, c.cadProjCacheFile.clear();
            else if (v == "on") c.cadProjCache = 1, c.cadProjCacheFile.clear();
            else c.cadProjCache = 1, c.cadProjCacheFile = v;
        }
        else if (key == "facePlanarTol")
        {
            c.facePlanarTol = num(s);
            if (!(c.facePlanarTol > 0)) throw std::runtime_error("facePlanarTol: a positive number (warp W = d / D_h)");
        }
        else if (key == "planarSweeps") c.planarSweeps = std::max(0, int(num(s)));
        else if (key == "planarMinPieceArea")
        {
            c.planarMinPieceArea = num(s);
            if (!(c.planarMinPieceArea > 0 && c.planarMinPieceArea < 0.5)) throw std::runtime_error("planarMinPieceArea: between 0 and 0.5");
        }
        else if (key == "planarTetSplit") c.planarTetSplit = onOff(s, key);
        else if (key == "checkMeshLimits") c.checkMeshLimits = onOff(s, key);
        else if (key == "minCellDeterminant") c.minCellDeterminant = num(s);
        else if (key == "minFaceWeight") c.minFaceWeight = num(s);
        else if (key == "layerDetGuard") c.layerDetGuard = onOff(s, key) ? 1 : 0;
        else if (key == "layerDetMaxGrowth") c.layerDetMaxGrowth = num(s);
        else if (key == "faceTetPolish")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off" && v != "local") throw std::runtime_error("faceTetPolish: on | off | local");
            c.faceTetPolish = v != "off";
            c.faceTetPolishLocal = v == "local";
        }
        else if (key == "surfaceCleanup")
        {
            std::string v;
            s >> v;
            if (v != "first" && v != "onFail" && v != "off") throw std::runtime_error(file + ":" + std::to_string(ln) + ": surfaceCleanup: first | onFail | off");
            c.surfaceCleanup = v == "first" ? 0 : v == "onFail" ? 1 : 2;
        }
        else if (key == "faceTetGate")
        {
            std::string v;
            s >> v;
            if (v != "strict" && v != "tolerant" && v != "repair") throw std::runtime_error("faceTetGate: tolerant | strict | repair");
            c.faceTetGateStrict = v == "strict";
            c.faceTetGateRepair = v == "repair";
        }
        else if (key == "faceSizing")
        {
            std::string v;
            s >> v;
            if (v != "auto" && v != "uniform" && v != "graded" && v != "local") throw std::runtime_error("faceSizing: auto | uniform | graded | local");
            c.uniformFaces = v == "uniform";
            c.autoFaces = v == "auto" || v == "local"; // local: the volume side behaves as auto (sizes grow from the final surface)
            c.localFaces = v == "local";
        }
        else if (key == "surfaceCurvature")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off") throw std::runtime_error("surfaceCurvature: on | off");
            c.surfCurvatureSet = v == "on";
        }
        else if (key == "surfaceGrowth")
        {
            std::string v;
            s >> v;
            if (v == "off") c.surfGrowth = 0;
            else
            {
                c.surfGrowth = std::stod(v);
                if (!(c.surfGrowth >= 1)) throw std::runtime_error("surfaceGrowth: a length ratio >= 1, or off");
            }
        }
        else if (key == "gapCells")
        {
            c.gapCells = num(s);
            if (c.gapCells < 0) throw std::runtime_error("gapCells: N >= 0 (0 = off)");
            std::string w;
            if (s >> w)
            {
                if (w != "patches") throw std::runtime_error("gapCells: <N> [patches <wall patch> ...]");
                while (s >> w) c.gapPatches.push_back(w);
            }
        }
        else if (key == "gapAngle")
        {
            c.gapAngle = num(s);
            if (!(c.gapAngle > 0 && c.gapAngle < 90)) throw std::runtime_error("gapAngle: 0 < angle < 90 degrees");
        }
        else if (key == "capCreases") c.capCreases = onOff(s, key);
        else if (key == "featureEdges")
        {
            std::string v;
            s >> v;
            if (v != "cap" && v != "wall" && v != "union") throw std::runtime_error("featureEdges: cap | wall | union");
            c.featureFromWall = v == "wall" || v == "union";
            c.featureUnion = v == "union";
        }
        else if (key == "cadFeatures")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off") throw std::runtime_error("cadFeatures: on | off");
            c.cadFeatures = v == "on";
        }
        else if (key == "reviewQuality") c.reviewQuality = onOff(s,key);
        else if (key == "concaveFix") c.concaveFix = onOff(s, key);
        else if (key == "surfaceBLQuality")
        {
            s >> c.surface6;
            if (c.surface6 != "auto" && c.surface6 != "off" && c.surface6 != "strict")
                throw std::runtime_error("surfaceBLQuality: auto | strict | off");
        }
        else if (key == "surfaceImprove")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off") throw std::runtime_error("surfaceImprove: on | off");
            c.surfImprove = v == "on";
        }
        else if (key == "surfaceImproveSweeps") c.surfImproveSweeps = std::max(0, int(num(s)));
        else if (key == "surfaceImproveGain") c.surfImproveMinGain = std::max(0.0, num(s));
        else if (key == "cadFastParam") c.cadFastParam = onOff(s, key);
        else if (key == "boiBelowMinSize") c.boiBelowMinSize = onOff(s, key);
        else if (key == "narrowFaceCells")
        {
            c.narrowFaceCells = num(s);
            if (c.narrowFaceCells < 0) throw std::runtime_error("narrowFaceCells: N >= 0 (0 = off)");
        }
        else if (key == "narrowFaceSpread")
        {
            const double v = num(s);
            if (!(v >= 0) || v != std::floor(v) || v > 100) throw std::runtime_error("narrowFaceSpread: n = 0 (off) or a whole number of cells 1..100");
            c.narrowSpread = int(v);
            std::string k2;
            while (s >> k2)
            {
                if (k2 == "aspect")
                {
                    c.narrowAspect = num(s);
                    if (!(c.narrowAspect >= 1)) throw std::runtime_error("narrowFaceSpread ... aspect A: A >= 1");
                }
                else if (k2 == "maxGrowth")
                {
                    c.narrowMaxGrowth = num(s);
                    if (!(c.narrowMaxGrowth >= 1)) throw std::runtime_error("narrowFaceSpread ... maxGrowth g: g >= 1");
                }
                else throw std::runtime_error("narrowFaceSpread <n> [aspect <A>] [maxGrowth <g>]: unknown word '" + k2 + "'");
            }
        }
        else if (key == "faceSizeRatio") c.faceSizeRatio = std::max(1.0, num(s));
        else if (key == "layerThickness")
        {
            std::string v;
            s >> v;
            if (v != "face" && v != "local") throw std::runtime_error("layerThickness: face | local");
            c.layerPerFace = v == "face";
        }
        else if (key == "layerBlendSlope") c.layerBlendSlope = num(s);
        else if (key == "layerThicknessSmooth")
        {
            std::string v;
            s >> v;
            if (v == "off") c.layerSmoothSlope = 0;
            else
            {
                c.layerSmoothSlope = std::stod(v);
                if (!(c.layerSmoothSlope >= 0) || !std::isfinite(c.layerSmoothSlope))
                    throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerThicknessSmooth: slope >= 0 (0 / off = off)");
                std::string w;
                if (s >> w)
                {
                    if (w != "up" || !(s >> c.layerSmoothUp) || !(c.layerSmoothUp >= 1) || !std::isfinite(c.layerSmoothUp))
                        throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerThicknessSmooth <slope> [up <factor >= 1>]");
                }
            }
        }
        else if (key == "layerNarrowEdges")
        {
            std::string v;
            s >> v;
            c.layerNarrowEdges = v == "off" ? 0.0 : std::stod(v);
            if (!(c.layerNarrowEdges >= 0) || !std::isfinite(c.layerNarrowEdges))
                throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerNarrowEdges: lambda >= 0 (0 / off = off)");
        }
        else if (key == "layerReach") c.layerReach = num(s), c.legacyLayerKeys.push_back(key);
        else if (key == "splitAngle") c.splitAngle = num(s);
        else if (key == "layerGapFactor") c.layerGapFactor = num(s), c.legacyLayerKeys.push_back(key);
        else if (key == "layerPinAngle") c.layerPinAngle = num(s), c.legacyLayerKeys.push_back(key);
        else if (key == "layerPinSlope") c.layerPinSlope = num(s), c.legacyLayerKeys.push_back(key);
        else if (key == "layerMethod")
        {
            std::string v;
            s >> v;
            if (v != "first" && v != "legacy") throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerMethod: first | legacy");
            c.layerFirst = v == "first";
            c.layerMethodSet = true;
        }
        else if (key == "layerGroupAngle") c.layerGroupAngle = num(s);
        else if (key == "layerNormalSmooth") c.layerNormalSmooth = int(num(s));
        else if (key == "layerOffsetCorrection") c.layerOffsetCorrection = onOff(s, key);
        else if (key == "layerConcaveOffset") c.layerConcaveOffset = onOff(s, key);
        else if (key == "layerMaxTilt") c.layerMaxTilt = num(s);
        else if (key == "layerCellCheck") c.layerCellCheck = onOff(s, key);
        else if (key == "layerJunctionThinning")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off" && v != "auto")
                throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerJunctionThinning auto|on|off [end e] [passes n] [factor f] [rings r]");
            c.layerJunctionThinning = v == "on";
            c.jtMode = v == "on" ? 1 : v == "off" ? -1 : 0;
            std::string w;
            while (s >> w)
            {
                double x;
                if (!(s >> x) || !std::isfinite(x)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerJunctionThinning: value missing after " + w);
                if (w == "factor" && x > 0 && x < 1) c.jtFactor = x;
                else if (w == "passes" && x >= 1 && x <= 10) c.jtPasses = int(x);
                else if (w == "rings" && x >= 0 && x <= 10) c.jtRings = int(x);
                else if (w == "end" && x >= 0 && x < 1) c.jtEnd = x;
                else throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerJunctionThinning: factor in (0,1), passes 1..10, rings 0..10, end in [0,1)");
            }
        }
        else if (key == "layerOptimize") c.layerOptimize = onOff(s, key);
        else if (key == "layerWarpSplit") c.layerWarpSplit = onOff(s, key);
        else if (key == "layerSectorSplit") c.layerSectorSplit = onOff(s, key);
        else if (key == "layerStrictNormal") c.layerStrictNormal = onOff(s, key);
        else if (key == "orthoPolish") c.orthoPolish = num(s);
        else if (key == "layerTerminateAngle") c.layerTerminateAngle = num(s);
        else if (key == "layerGapClearance") c.layerGapClearance = num(s);
        else if (key == "layerGapClearanceRel") c.layerGapClearanceRel = num(s);
        else if (key == "layerHeightFloor") c.layerHeightFloor = num(s);
        else if (key == "layerHeightFloorRel") c.layerHeightFloorRel = num(s);
        else if (key == "layerKeepFirstHeight")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off" && v != "grow") throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + key + ": on | off | grow");
            c.layerKeepFirst = v == "grow" ? 2 : v == "on" ? 1 : 0;
        }
        else if (key == "layerConstant")
        {
            // layerConstant on [lastRatio <ratio>] [maxGrowth <g>] [sharpEdges drop|keep] | off
            c.layerConstant = onOff(s, key), c.layerConstantSet = true;
            std::string w;
            while (s >> w)
            {
                if (w == "lastRatio") c.layerConstantLast = num(s);
                else if (w == "maxGrowth") c.layerConstantMaxGrowth = num(s);
                else if (w == "sharpEdges")
                {
                    std::string v;
                    s >> v;
                    if (v != "drop" && v != "keep") throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerConstant sharpEdges drop | keep");
                    c.layerConstantKeepSharp = v == "keep";
                }
                else throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerConstant on|off [lastRatio <ratio>] [maxGrowth <g>] [sharpEdges drop|keep]");
            }
        }
        else if (key == "layerFirstHeightRef")
        {
            std::string v;
            s >> v;
            if (v != "median" && v != "min" && v != "mean") throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerFirstHeightRef: median | min | mean");
            c.firstHeightRef = v == "min" ? 1 : v == "mean" ? 2 : 0;
        }
        else if (key == "layerPinchPoint")
        {
            std::string v;
            s >> v;
            if (v != "end" && v != "error") throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerPinchPoint: end | error");
            c.layerPinchError = v == "error";
        }
        else if (key == "layerTermination")
        {
            std::string v;
            s >> v;
            if (v != "stair" && v != "full") throw std::runtime_error(file + ":" + std::to_string(ln) + ": layerTermination: full | stair");
            c.layerStair = v == "stair";
        }
        else if (key == "layerRegularise") c.layerRegularise = onOff(s, key);
        else if (key == "blRecord") s >> c.blRecord;
        else if (key == "runRecord") s >> c.runRecord;
        else if (key == "diagSets")
        {
            std::string v;
            s >> v;
            if (pmtani::parseMode(v) < 0) throw std::runtime_error(file + ":" + std::to_string(ln) + ": diagSets: auto | on | off");
            c.diagSets = pmtani::parseMode(v);
        }
        else if (key == "diagFields") c.diagFields = onOff(s, key);
        else if (key == "keepStages")
        {
            while (s >> w)
            {
                if (w != "bl" && w != "tet" && w != "none") throw std::runtime_error(file + ":" + std::to_string(ln) + ": keepStages: bl | tet | none");
                if (w != "none") c.keepStages.insert(w);
            }
        }
        else if (key == "defaultPatch") s >> c.defaultPatch;
        else if (key == "patch")
        {
            PatchDef p;
            s >> p.name;
            std::string mode;
            while (s >> w)
            {
                if (w == "type") s >> p.type;
                else if (w == "faces" || w == "label") mode = w;
                else if (w == "near") p.near.push_back(vec(s));
                else if (mode == "faces") p.faces.push_back(std::stoi(w));
                else if (mode == "label") p.labels.push_back(w);
                else throw std::runtime_error(file + ":" + std::to_string(ln) + ": unexpected '" + w + "'");
            }
            c.patches.push_back(p);
        }
        else if (key == "region")
        {
            Config::Region g;
            std::string kind;
            s >> g.name >> kind;
            const std::string at = file + ":" + std::to_string(ln) + ": region: ";
            bool okName = !g.name.empty() && std::isalpha((unsigned char)g.name[0]) && g.name != "polyMesh" && g.name != "region0";
            for (char ch : g.name) okName = okName && (std::isalnum((unsigned char)ch) || ch == '_');
            if (!okName) throw std::runtime_error(at + "the name '" + g.name + "' must start with a letter and hold only letters, digits and _");
            if (kind != "fluid" && kind != "solid") throw std::runtime_error(at + "<name> fluid|solid volumes <ids> [minSize h] [maxSize h] [maxCellSize h] [thicknessCells n]");
            g.fluid = kind == "fluid";
            bool vol = false;
            while (s >> w)
            {
                if (w == "volumes") { vol = true; continue; }
                if (w == "minSize" || w == "maxSize" || w == "maxCellSize")
                {
                    const double v = num(s);
                    if (!(v > 0) || !std::isfinite(v)) throw std::runtime_error(at + w + " must be positive");
                    (w == "minSize" ? g.hMin : w == "maxSize" ? g.hMax : g.hCell) = v;
                }
                else if (w == "thicknessCells")
                {
                    const double v = num(s);
                    if (g.fluid || !(v >= 2 && v <= 50) || v != std::floor(v)) throw std::runtime_error(at + "thicknessCells <n>: 2 .. 50, solid regions only");
                    g.nThick = int(v);
                }
                else if (vol && w.find_first_not_of("0123456789") == std::string::npos && w.size() < 10) { g.volumes.push_back(std::stoi(w)); continue; }
                else throw std::runtime_error(at + "unexpected '" + w + "'");
                vol = false;
            }
            if (g.volumes.empty()) throw std::runtime_error(at + g.name + ": volumes <ids> missing (see polyMesher --list)");
            c.regions.push_back(g);
        }
        else if (key == "regionCheck")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off") throw std::runtime_error("regionCheck: on | off");
            c.regionCheck = v == "on";
        }
        else if (key == "regionTolerance")
        {
            c.regionTol = num(s);
            if (!(c.regionTol >= 0) || !std::isfinite(c.regionTol)) throw std::runtime_error("regionTolerance: >= 0");
        }
        else if (key == "faceSize")
        {
            s >> w;
            c.faceSizes.push_back({w, num(s)});
        }
        else if (key == "bodySize")
        {
            int v = int(num(s));
            c.bodySizes.push_back({v, num(s)});
        }
        else if (key == "boi")
        {
            Config::Boi b;
            b.lo = vec(s), b.hi = vec(s), b.size = num(s);
            c.bois.push_back(b);
        }
        else if (key == "boiBody")
        {
            // boiBody file <path> <size> | boiBody volume <id> <size>; the path may be quoted "..." (spaces)
            const std::string where = file + ":" + std::to_string(ln) + ": boiBody: ";
            std::vector<std::string> tok;
            for (size_t i = 0; i < line.size();)
            {
                if (std::isspace(static_cast<unsigned char>(line[i]))) { ++i; continue; }
                std::string t;
                if (line[i] == '"')
                {
                    const size_t e = line.find('"', i + 1);
                    if (e == std::string::npos) throw std::runtime_error(where + "unterminated quote");
                    t = line.substr(i + 1, e - i - 1), i = e + 1;
                }
                else
                    while (i < line.size() && !std::isspace(static_cast<unsigned char>(line[i]))) t += line[i++];
                tok.push_back(t);
            }
            if (tok.size() != 4 || (tok[1] != "file" && tok[1] != "volume"))
                throw std::runtime_error(where + "expected 'boiBody file <path> <size>' or 'boiBody volume <id> <size>'");
            Config::BoiBody b;
            char* end = nullptr;
            b.size = std::strtod(tok[3].c_str(), &end);
            if (end == tok[3].c_str() || *end || !std::isfinite(b.size)) throw std::runtime_error(where + "size expected, got '" + tok[3] + "'");
            if (b.size <= 0) throw std::runtime_error(where + "size must be > 0");
            if (tok[1] == "file")
            {
                if (tok[2].empty()) throw std::runtime_error(where + "empty file name");
                b.file = tok[2];
            }
            else
            {
                const long v = std::strtol(tok[2].c_str(), &end, 10);
                if (end == tok[2].c_str() || *end || v <= 0) throw std::runtime_error(where + "volume id expected, got '" + tok[2] + "'");
                b.volume = int(v);
            }
            c.boiBodies.push_back(b);
        }
        else if (key == "periodic")
        {
            PeriodicDef p;
            s >> p.a >> p.b >> w;
            p.rotational = w == "rotational";
            if (p.rotational) p.origin = vec(s), p.axis = vec(s), p.angleDeg = num(s);
            else if (w == "translational") p.shift = vec(s);
            else throw std::runtime_error(file + ":" + std::to_string(ln) + ": rotational|translational expected");
            c.periodics.push_back(p);
        }
        else if (key == "layers")
        {
            bool inPatches = false;
            c.layersGiven = true;
            while (s >> w)
            {
                if (w == "n") c.nLayersRaw = num(s), c.nLayers = int(c.nLayersRaw), inPatches = false;
                else if (w == "growth") c.layerGrowth = c.layerGrowthRaw = num(s), inPatches = false;
                else if (w == "transition") c.transition = num(s), c.layerMode = 2, c.firstHeight = -1, inPatches = false;
                else if (w == "firstHeight") c.firstHeight = num(s), c.layerMode = 0, c.firstHeightRel = -1, inPatches = false;
                else if (w == "firstHeightRel") c.firstHeightRel = num(s), c.layerMode = 0, c.firstHeight = -1, inPatches = false;
                else if (w == "aspectRatio") c.aspectRatio = num(s), c.layerMode = 1, c.firstHeight = -1, inPatches = false;
                else if (w == "lastRatio")
                {
                    c.lastRatioH1 = num(s);
                    c.transition = num(s), c.layerMode = 3, c.firstHeight = -1, inPatches = false;
                }
                else if (w == "patches") inPatches = true;
                else if (inPatches) c.layerPatches.push_back(w);
                else throw std::runtime_error(file + ":" + std::to_string(ln) + ": unexpected '" + w + "'");
            }
        }
        else if (key == "threads")
        {
            c.threads = int(num(s));
            if (c.threads < 0) throw std::runtime_error(file + ":" + std::to_string(ln) + ": threads must be >= 0");
        }
        else if (key == "planarVolumeKeep")
        {
            c.planarVolumeKeep = num(s);
            if (!(c.planarVolumeKeep >= 0 && c.planarVolumeKeep < 1)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": planarVolumeKeep must be in [0, 1)");
        }
        else if (key == "planarSoftNonOrtho")
        {
            c.planarSoftNonOrtho = num(s);
            if (!(c.planarSoftNonOrtho >= 0 && c.planarSoftNonOrtho < 90)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": planarSoftNonOrtho must be in [0, 90)");
        }
        else if (key == "cellEdgeFactor")
        {
            c.cellEdgeFactor = num(s);
            if (!(c.cellEdgeFactor > 0 && c.cellEdgeFactor <= 1)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": cellEdgeFactor must be in (0, 1]");
        }
        else if (key == "maxCellSize")
        {
            c.maxCellSize = num(s);
            c.cellLimitGiven = true;
            if (!(c.maxCellSize > 0)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": maxCellSize must be > 0");
        }
        else if (key == "tetThreads")
        {
            c.tetThreads = int(num(s));
            if (c.tetThreads < 0) throw std::runtime_error(file + ":" + std::to_string(ln) + ": tetThreads must be >= 0");
        }
        else if (key == "tetOptimize")
        {
            c.tetOptimize = int(num(s));
            if (c.tetOptimize != 0 && c.tetOptimize != 1) throw std::runtime_error(file + ":" + std::to_string(ln) + ": tetOptimize 0 | 1");
        }
        else if (key == "tetReproducible")
        {
            c.tetReproducible = int(num(s));
            if (c.tetReproducible != 0 && c.tetReproducible != 1) throw std::runtime_error(file + ":" + std::to_string(ln) + ": tetReproducible 0 | 1");
        }
        else if (key == "tetOptimizeThreshold")
        {
            c.tetOptimizeThreshold = num(s);
            if (!(c.tetOptimizeThreshold >= 0 && c.tetOptimizeThreshold <= 1))
                throw std::runtime_error(file + ":" + std::to_string(ln) + ": tetOptimizeThreshold in [0, 1]");
        }
        else if (key == "surfaceThreads")
        {
            c.surfaceThreads = int(num(s));
            if (c.surfaceThreads < 0) throw std::runtime_error(file + ":" + std::to_string(ln) + ": surfaceThreads must be >= 0");
        }
        else if (key == "mesher")
        {
            std::string v;
            s >> v;
            if (v != "gmsh" && v != "mimesh") throw std::runtime_error(file + ":" + std::to_string(ln) + ": mesher gmsh | mimesh");
            c.mesher = v;
        }
        else if (key == "mimeshTet")
        {
            // MiMesh also meshes the tets of the core (same switch as the environment variable MIMESH_TET, which the
            // MiMesh layer reads; set here so the GUI and hand-written cfg files need no environment)
            std::string v;
            s >> v;
            if (v != "on" && v != "off") throw std::runtime_error(file + ":" + std::to_string(ln) + ": mimeshTet on | off");
#ifdef _WIN32
            _putenv_s("MIMESH_TET", v == "on" ? "1" : "0");
#else
            setenv("MIMESH_TET", v == "on" ? "1" : "0", 1);
#endif
        }
        else if (key == "tetAlgorithm")
        {
            std::string v;
            s >> v;
            if (v != "delaunay" && v != "hxt") throw std::runtime_error("tetAlgorithm: delaunay | hxt");
            c.tetHxt = v == "hxt";
        }
        else if (key == "sizeGrowth")
        {
            std::string v;
            s >> v;
            if (v != "envelope" && v != "graph" && v != "source")
                throw std::runtime_error(file + ":" + std::to_string(ln) + ": sizeGrowth: envelope | graph | source");
            c.sizeGrowth = v == "graph" ? 1 : v == "source" ? 2 : 0;
        }
        else if (key == "sizeFieldMode")
        {
            std::string v;
            s >> v;
            if (v != "geometric" && v != "field") throw std::runtime_error(file + ":" + std::to_string(ln) + ": sizeFieldMode: geometric | field");
            c.sizeFieldMode = v == "field";
        }
        else if (key == "sizeStorage")
        {
            std::string v;
            s >> v;
            if (v != "double" && v != "single") throw std::runtime_error(file + ":" + std::to_string(ln) + ": sizeStorage: double | single");
            c.sizeSingle = v == "single";
        }
        else if (key == "sizeCarrierCoarsen")
        {
            c.sizeCarrierCoarsen = num(s);
            if (!(c.sizeCarrierCoarsen >= 1)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": sizeCarrierCoarsen must be >= 1");
        }
        else if (key == "sizeFaceLinks" || key == "sizeCompare" || key == "capStart")
        {
            std::string v;
            s >> v;
            if (v != "on" && v != "off") throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + key + ": on | off");
            (key == "sizeFaceLinks" ? c.sizeFaceLinks : key == "sizeCompare" ? c.sizeCompare : c.capStart) = v == "on";
        }
        else if (key == "sizeSources")
        {
            std::string v;
            s >> v;
            if (v != "wall" && v != "cap") throw std::runtime_error(file + ":" + std::to_string(ln) + ": sizeSources: wall | cap");
            c.sizeSourcesCap = v == "cap";
        }
        else if (key == "volumeSizeScale")
        {
            c.volumeSizeScale = num(s);
            if (!(c.volumeSizeScale > 0) || c.volumeSizeScale > 1)
                throw std::runtime_error(file + ":" + std::to_string(ln) + ": volumeSizeScale must be in (0, 1]");
        }
        else if (key == "capThicknessRatio" || key == "capGapCells")
        {
            const double v = num(s);
            if (!(v >= 0)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + key + " must be >= 0 (0 = off)");
            (key == "capThicknessRatio" ? c.capThicknessRatio : c.capGapCells) = v;
        }
        else if (key == "maxVolumeRatio")
        {
            std::string v;
            s >> v;
            if (v == "off") c.maxVolumeRatio = 0;
            else
            {
                std::istringstream vs(v);
                c.maxVolumeRatio = num(vs);
                if (c.maxVolumeRatio != 0 && !(c.maxVolumeRatio > 1) )
                    throw std::runtime_error(file + ":" + std::to_string(ln) + ": maxVolumeRatio must be > 1 (a neighbour volume ratio is >= 1), or 0 / off");
            }
        }
        else if (key == "volumeRatioEps")
        {
            c.volumeRatioEps = num(s);
            if (!(c.volumeRatioEps > 0)) throw std::runtime_error(file + ":" + std::to_string(ln) + ": volumeRatioEps must be > 0 (a volume in geometry units^3)");
        }
        else if (key == "volumeRatioSweeps")
        {
            c.volumeRatioSweeps = int(num(s));
            if (c.volumeRatioSweeps < 0) throw std::runtime_error(file + ":" + std::to_string(ln) + ": volumeRatioSweeps must be >= 0");
        }
        else if (key == "volumeRatioMerge") c.volumeRatioMerge = onOff(s, key);
        else if (key == "surfaceOnly") s >> c.surfaceOnly;
        else if (key == "meshFormat")
        {
            s >> w;
            for (auto& ch : w) ch = char(std::tolower((unsigned char)ch));
            if (w != "ascii" && w != "binary") throw std::runtime_error(file + ":" + std::to_string(ln) + ": meshFormat: ascii|binary expected");
            c.meshBinary = w == "binary";
        }
        else if (key == "sizeRecordWrite") s >> c.sizeRecWrite; // (yerel yeniden ag, pm_yerelboyut.hpp)
        else if (key == "sizeRecordRead") s >> c.sizeRecRead;
        else if (key == "sizeRecordOnly") c.sizeRecOnly = onOff(s, key);
        else if (key == "interfaceSizing")
        {
            std::string v;
            s >> v;
            if (v != "off" && v != "on" && v != "buffer") throw std::runtime_error(file + ":" + std::to_string(ln) + ": interfaceSizing: off | on | buffer");
            c.ifaceSizing = v == "off" ? 0 : v == "on" ? 1 : 2;
        }
        else if (key == "interfaceWrite" || key == "interfaceRead" || key == "a0InterfaceWrite" || key == "a0InterfaceRead") // (v33.6, A1, experimental)
        {
            std::string pn, fn, extra;
            s >> pn >> fn >> extra;
            const bool wall = extra == "wall";
            if (wall) extra.clear(), s >> extra;
            if (pn.empty() || fn.empty() || !extra.empty())
                throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + key + ": <patch> <file.pmif> [wall] expected (no spaces in the file name)");
            const bool w = key == "interfaceWrite" || key == "a0InterfaceWrite";
            for (auto* l : {&c.ifaceWrite, &c.ifaceRead})
                for (auto& k : *l)
                    if (k.patch == pn) throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + key + ": patch " + pn + " already has an interface key");
            (w ? c.ifaceWrite : c.ifaceRead).push_back({pn, fn, wall});
            if (key[0] == 'a') std::printf("NOTE: %s is the A0 name of %s (v33.6)\n", key.c_str(), w ? "interfaceWrite" : "interfaceRead");
        }
        else if (key == "regionName")
        {
            s >> c.regionName;
            if (c.regionName.empty()) throw std::runtime_error(file + ":" + std::to_string(ln) + ": regionName <name> expected");
        }
        else if (key == "interfaceSnap")
        {
            s >> w;
            if (w != "on" && w != "off") throw std::runtime_error(file + ":" + std::to_string(ln) + ": interfaceSnap on|off");
            c.ifaceSnap = w == "on";
        }
        else if (key == "surfaceSave" || key == "surfaceLoad")
        {
            // the rest of the line is the path (spaces allowed); it may be quoted "..."
            std::string v;
            std::getline(s, v);
            const size_t a = v.find_first_not_of(" \t\r"), b = v.find_last_not_of(" \t\r");
            v = a == std::string::npos ? "" : v.substr(a, b - a + 1);
            if (v.size() >= 2 && v.front() == '"' && v.back() == '"') v = v.substr(1, v.size() - 2);
            if (v.empty()) throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + key + ": file name expected");
            (key == "surfaceSave" ? c.surfaceSave : c.surfaceLoad) = v;
        }
        else if (key == "output")
        {
            s >> w;
            if (w == "openfoam") s >> c.foamCase;
            else if (w == "fluent") s >> c.fluentFile;
            else throw std::runtime_error(file + ":" + std::to_string(ln) + ": openfoam|fluent expected");
        }
        else
        {
            bool known = false;
            try { known = pct::readKey(key, s, c.cap) || pmd::readKey(key, s, c.dual); } // cap transition (pm_captrans.hpp); dual / cleanup / smoothing (pm_dual.hpp)
            catch (const std::exception& e) { throw std::runtime_error(file + ":" + std::to_string(ln) + ": " + e.what()); }
            if (!known) throw std::runtime_error(file + ":" + std::to_string(ln) + ": unknown keyword '" + key + "'");
        }
    }
    if (c.geometry.empty()) throw std::runtime_error("config: 'geometry' missing");
    if (!std::isfinite(c.growth) || c.growth < 1)
        throw std::runtime_error("config: growthRate must be >= 1 (got " + std::to_string(c.growth) + "): the target length may not shrink away from the "
                                 "boundary");
    if (c.sizeFieldMode == 1 && c.sizeGrowth == 0)
        std::printf("NOTE: sizeFieldMode field has no effect with sizeGrowth envelope (the existing size field is used as it is)\n");
    c.surfCurvature = c.surfCurvatureSet >= 0 ? c.surfCurvatureSet == 1 : c.localFaces; // local mode: curvature is the local need
    if (c.surfGrowth < 0) c.surfGrowth = c.growth;                                       // in-face growth: growthRate unless given
    if (c.narrowSpread > 0 && !(c.narrowFaceCells > 0))
        std::printf("NOTE: narrowFaceSpread has no effect without narrowFaceCells (no narrow-face width request to limit)\n");
    if (c.foamCase.empty() && c.fluentFile.empty() && c.surfaceOnly.empty()) c.foamCase = "polyCase";
    // layerConstant default (2026-12-10): on whenever the first height is one value for the whole surface (firstHeight,
    // firstHeightRel, lastRatio) and the layers are built first; 'layerConstant off' restores the old termination rules
    if (!c.layerConstantSet) c.layerConstant = c.layerFirst && (c.layerMode == 0 || c.layerMode == 3);
    // (v33.8) checkMesh limits: a face cut into planar pieces leaves a fold between the pieces that makes one of its two
    // cells concave by OpenFOAM's face-plane test (AeroJET-CC coarse: 69357 concave cells before PLANAR, 85349 after
    // it with cuts, 56940 without - the point motion alone reduces them).  A warped face is only a warning for
    // checkMesh, so without an explicit planarSplit the cuts are off while the checkMesh limits are on.
    if (c.checkMeshLimits && !c.planarSplitSet && c.planarSplit)
    {
        c.planarSplit = false;
        std::printf("NOTE: checkMeshLimits on: planarSplit off (face cuts make cells concave for checkMesh; warped faces are only a checkMesh "
                    "warning).  'planarSplit on' cuts them anyway\n");
    }
    // (v33.8) BL-first supports periodic patches: the paired columns are built as exact images (pm_bl.hpp, perPairs);
    // 'layerMethod legacy' stays available explicitly
    return c;
}

// ================================================================ mesh types

struct Patch
{
    std::string name, type = "wall";
    int start = 0, size = 0;
    int partner = -1;     // cyclic neighbour patch
    int link = -1;        // index into periodic links
    bool isMaster = true; // side A of the periodic pair
};
struct PeriodicLink
{
    int patchA, patchB;
    Xform T; // maps side A onto side B
    PeriodicDef def;
};

struct PolyMesh
{
    std::vector<Vec3> pts;
    FaceList faces; // internal faces (upper-triangular order), then boundary by patch (flat CSR list: pm_facelist.hpp)
    std::vector<int> owner, neigh;       // neigh.size() == number of internal faces
    std::vector<Patch> patches;
    int nCells = 0;
    int nInternal() const { return int(neigh.size()); }
};

// face with its two cells; normal points from c0 to c1 (c1 = -1: boundary, outward).  One face being built; lists
// of them are kept flat (RawFaces).
struct RawFace
{
    std::vector<int> v;
    int c0, c1, patch;
};
// list of faces with their cells and patch (patch: boundary faces; -1 internal), vertex lists in one flat array
struct RawFaces
{
    FaceList v;
    std::vector<int> c0, c1, patch;
    size_t size() const { return c0.size(); }
    bool empty() const { return c0.empty(); }
    void reserve(size_t nFaces, size_t nNodes = 0) { v.reserve(nFaces, nNodes), c0.reserve(nFaces), c1.reserve(nFaces), patch.reserve(nFaces); }
    void push_back(FaceView f, int a, int b, int p) { v.push_back(f), c0.push_back(a), c1.push_back(b), patch.push_back(p); }
    void push_back(const RawFace& r) { push_back(r.v, r.c0, r.c1, r.patch); }
    void append(const RawFaces& o)
    {
        for (size_t i = 0; i < o.size(); ++i) push_back(o.v[i], o.c0[i], o.c1[i], o.patch[i]);
    }
    void release() { *this = RawFaces(); }
    // read access to one face (a view: valid until the list grows)
    struct Ref
    {
        FaceView v;
        int c0, c1, patch;
    };
    Ref operator[](size_t i) const { return {v[i], c0[i], c1[i], patch[i]}; }
    struct const_iterator
    {
        const RawFaces* L;
        size_t i;
        Ref operator*() const { return (*L)[i]; }
        const_iterator& operator++() { return ++i, *this; }
        bool operator!=(const const_iterator& o) const { return i != o.i; }
    };
    const_iterator begin() const { return {this, 0}; }
    const_iterator end() const { return {this, size()}; }
};
// dst += chunks[0] + chunks[1] + ... (the lists the serial appends in chunk order gave): face / node offsets per
// chunk, then every chunk copied into its own slots in parallel; the chunks are released.
static void appendRawFaces(RawFaces& dst, std::vector<RawFaces>& chunks)
{
    const int nChunk = int(chunks.size());
    std::vector<int64_t> st;
    std::vector<int> nd;
    dst.v.take(st, nd);
    const size_t f0 = dst.c0.size();
    std::vector<size_t> fOff(size_t(nChunk) + 1, f0), nOff(size_t(nChunk) + 1, nd.size());
    for (int ch = 0; ch < nChunk; ++ch)
        fOff[ch + 1] = fOff[ch] + chunks[ch].size(), nOff[ch + 1] = nOff[ch] + chunks[ch].v.nodeCount();
    if (st.empty()) st.push_back(0);
    st.resize(fOff[nChunk] + 1), nd.resize(nOff[nChunk]);
    dst.c0.resize(fOff[nChunk]), dst.c1.resize(fOff[nChunk]), dst.patch.resize(fOff[nChunk]);
    const long work = long(std::min<size_t>(fOff[nChunk] - f0, size_t(1) << 30));
    ParScope ps(work, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(work, 20000)) schedule(dynamic, 1)
    for (int ch = 0; ch < nChunk; ++ch)
    {
        RawFaces& c = chunks[ch];
        const std::vector<int64_t>& cs = c.v.starts();
        const std::vector<int>& cn = c.v.nodes();
        std::copy(cn.begin(), cn.end(), nd.begin() + nOff[ch]);
        for (size_t k = 0; k < c.size(); ++k)
        {
            const size_t f = fOff[ch] + k;
            st[f + 1] = int64_t(nOff[ch]) + cs[k + 1];
            dst.c0[f] = c.c0[k], dst.c1[f] = c.c1[k], dst.patch[f] = c.patch[k];
        }
        c.release();
    }
    dst.v.give(st, nd);
}

// The mesh of a raw face list: internal faces oriented from the lower to the higher cell (vertex order reversed
// where the cells are swapped) and sorted by (owner, neighbour), then the boundary faces by patch (stable sorts:
// equal keys keep the list order).  rf is not changed.
static PolyMesh assemble(std::vector<Vec3> pts, const RawFaces& rf, int nCells, std::vector<Patch> patches)
{
    ScopedTimer timer_("assemble");
    auto swapped = [&](int i) { return rf.c1[i] >= 0 && rf.c0[i] > rf.c1[i]; };
    auto lo = [&](int i) { return swapped(i) ? rf.c1[i] : rf.c0[i]; };
    auto hi = [&](int i) { return swapped(i) ? rf.c0[i] : rf.c1[i]; };
    const int nR = int(rf.size());
    // Exact parallel form: the stable sorts are sorts of unique (key, list index) pairs - the same order whatever the
    // algorithm (equal keys keep the list order) - and the faces are copied into their final CSR slots (sizes, prefix
    // sums, then every face at its own place in parallel): the same arrays as the serial appends.
    std::vector<std::pair<uint64_t, int>> in;
    std::vector<uint64_t> bnd;
    const int nTb = ompThreadsFor(nR, 20000);
    {
        // the two key lists per block of the face list, concatenated in block order: the serial loop's lists
        std::vector<int> nInB(size_t(nTb) + 1, 0), nBdB(size_t(nTb) + 1, 0);
        ParScope ps(nR, 20000);
#pragma omp parallel for num_threads(nTb) schedule(static, 1)
        for (int b = 0; b < nTb; ++b)
        {
            int a = 0, c = 0;
            for (int i = int(int64_t(nR) * b / nTb); i < int(int64_t(nR) * (b + 1) / nTb); ++i) (rf.c1[i] >= 0 ? a : c)++;
            nInB[b + 1] = a, nBdB[b + 1] = c;
        }
        for (int b = 0; b < nTb; ++b) nInB[b + 1] += nInB[b], nBdB[b + 1] += nBdB[b];
        in.resize(size_t(nInB[nTb])), bnd.resize(size_t(nBdB[nTb]));
#pragma omp parallel for num_threads(nTb) schedule(static, 1)
        for (int b = 0; b < nTb; ++b)
        {
            int a = nInB[b], c = nBdB[b];
            for (int i = int(int64_t(nR) * b / nTb); i < int(int64_t(nR) * (b + 1) / nTb); ++i)
                if (rf.c1[i] >= 0) in[a++] = {uint64_t(uint32_t(lo(i))) << 32 | uint32_t(hi(i)), i};
                else bnd[c++] = uint64_t(uint32_t(rf.patch[i])) << 32 | uint32_t(i);
        }
    }
    parallelSort(in);
    parallelSort(bnd);
    const int nIn = int(in.size()), nAll = nIn + int(bnd.size());
    auto src = [&](int k) { return k < nIn ? in[k].second : int(bnd[k - nIn] & 0xffffffffu); };
    PolyMesh pm;
    pm.pts = std::move(pts);
    pm.nCells = nCells;
    pm.patches = std::move(patches);
    for (auto& p : pm.patches) p.start = p.size = 0;
    std::vector<int64_t> start(size_t(nAll) + 1, 0);
    std::vector<int> nodes;
    {
        // prefix sums of the face sizes in two parallel passes (block totals, then each block from its offset);
        // integer sums: the same numbers (64-bit offsets since v33.3: no size limit below 2^63).
        const int nTp = ompThreadsFor(nAll, 20000);
        std::vector<size_t> blk(size_t(nTp) + 1, 0);
        ParScope ps(nAll, 20000);
#pragma omp parallel for num_threads(nTp) schedule(static, 1)
        for (int b = 0; b < nTp; ++b)
        {
            size_t t = 0;
            for (int k = int(int64_t(nAll) * b / nTp); k < int(int64_t(nAll) * (b + 1) / nTp); ++k) t += size_t(rf.v.faceSize(size_t(src(k))));
            blk[b + 1] = t;
        }
        for (int b = 0; b < nTp; ++b) blk[b + 1] += blk[b];
        const size_t tot = blk[nTp];
#pragma omp parallel for num_threads(nTp) schedule(static, 1)
        for (int b = 0; b < nTp; ++b)
        {
            size_t t = blk[b];
            for (int k = int(int64_t(nAll) * b / nTp); k < int(int64_t(nAll) * (b + 1) / nTp); ++k)
                t += size_t(rf.v.faceSize(size_t(src(k)))), start[k + 1] = int64_t(t);
        }
        nodes.resize(tot);
    }
    pm.owner.resize(nAll), pm.neigh.resize(nIn);
    {
        const int nT = ompThreadsFor(nAll, 20000);
        (void)nT;
        ParScope ps(nAll, 20000);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int k = 0; k < nAll; ++k)
        {
            const int i = src(k);
            const FaceView fv = rf.v[i];
            int* out = nodes.data() + start[k];
            if (k < nIn)
            {
                if (swapped(i)) std::reverse_copy(fv.begin(), fv.end(), out);
                else std::copy(fv.begin(), fv.end(), out);
                pm.owner[k] = lo(i), pm.neigh[k] = hi(i);
            }
            else std::copy(fv.begin(), fv.end(), out), pm.owner[k] = rf.c0[i];
        }
    }
    pm.faces.give(start, nodes);
    for (size_t k = 0; k < bnd.size(); ++k) pm.patches[rf.patch[int(bnd[k] & 0xffffffffu)]].size++;
    int first = pm.nInternal();
    for (auto& p : pm.patches) p.start = first, first += p.size;
    return pm;
}

// ============================================================= exact parallel building blocks
// Used by the post-tet stages (checks, reports, quality tracker): every result is independent of the thread count.
//   forBlocks      fixed contiguous blocks of an index range, one per thread: per-thread partial results are combined
//                  in block order by the caller (lists concatenated in order = the serial order; integer counts and
//                  min / max are exact in any grouping; floating-point SUMS are never split - they stay serial)
//   rowsAscending  CSR "row -> ascending items" (cell -> faces, point -> faces, ...): unique, so the same for any
//                  thread count; built with atomic counters + a per-row sort when parallel, plain loops on one thread
//   sortTotal      sort of doubles in a total order (value, then -0 before +0): the sorted sequence is unique, so the
//                  parallel merge sort gives the serial result bit for bit (NaN is not expected and not supported)
template <class Fn>
static void forBlocks(long n, int nT, Fn&& fn) // fn(thread, i0, i1)
{
    nT = std::max(1, nT);
    if (nT == 1)
    {
        fn(0, 0L, n);
        return;
    }
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int t = 0; t < nT; ++t) fn(t, long(int64_t(n) * t / nT), long(int64_t(n) * (t + 1) / nT)); // 64-bit: long is 32-bit on Windows
}
// emit(i, add): calls add(r) for every row r of item i (an item may give the same row twice: kept twice, adjacent)
// Off: int, or int64_t for lists that can exceed 2^31 entries (point -> faces = all face vertices, v33.3)
// v33.4: the prefix sum is taken in 64 bit and an int list of 2^31 or more entries is an error (pmir::rowStartsPrefix), not a wrap
template <class Off, class Emit>
static void rowsAscending(int nRows, int nItems, std::vector<Off>& start, std::vector<int>& list, Emit&& emit, long minPerThread = 20000)
{
    start.assign(size_t(nRows) + 1, 0);
    const int nT = ompThreadsFor(nItems, minPerThread);
    ParScope ps(nItems, minPerThread);
    if (nT <= 1)
    {
        for (int i = 0; i < nItems; ++i) emit(i, [&](int r) { start[r + 1]++; });
        pmir::rowStartsPrefix(start, nRows);
        list.resize(size_t(start[nRows]));
        std::vector<Off> fill(start.begin(), start.end() - 1);
        for (int i = 0; i < nItems; ++i) emit(i, [&](int r) { list[size_t(fill[r]++)] = i; });
        return;
    }
    (void)nT;
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int i = 0; i < nItems; ++i)
        emit(i, [&](int r) {
#pragma omp atomic
            start[r + 1]++;
        });
    pmir::rowStartsPrefix(start, nRows);
    list.resize(size_t(start[nRows]));
    std::vector<Off> fill(start.begin(), start.end() - 1);
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int i = 0; i < nItems; ++i)
        emit(i, [&](int r) {
            Off k;
#pragma omp atomic capture
            k = fill[r]++;
            list[size_t(k)] = i;
        });
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int r = 0; r < nRows; ++r)
    {
        int* b = list.data() + start[r];
        const int n = int(start[r + 1] - start[r]);
        if (n > 32) std::sort(b, b + n);
        else
            for (int i = 1; i < n; ++i)
                for (int j = i; j > 0 && b[j - 1] > b[j]; --j) std::swap(b[j - 1], b[j]);
    }
}
// cell -> faces (ascending); a face with owner == neighbour (never in a valid mesh) is listed twice
static void cellFacesAscending(const PolyMesh& pm, std::vector<int>& start, std::vector<int>& list)
{
    const int nI = pm.nInternal();
    rowsAscending(pm.nCells, int(pm.faces.size()), start, list, [&](int f, auto&& add) {
        add(pm.owner[f]);
        if (f < nI) add(pm.neigh[f]);
    });
}
// point -> faces (ascending)
static void pointFacesAscending(const PolyMesh& pm, std::vector<int64_t>& start, std::vector<int>& list)
{
    rowsAscending(int(pm.pts.size()), int(pm.faces.size()), start, list, [&](int f, auto&& add) {
        for (int v : pm.faces[f]) add(v);
    });
}
// side of the k-th entry of row c of cellFacesAscending: +1 owner, -1 neighbour (the second of a doubled face)
static inline double cellFaceSign(const PolyMesh& pm, const int* row, int k, int c)
{
    const int f = row[k];
    return pm.owner[f] == c && !(k > 0 && row[k - 1] == f) ? 1.0 : -1.0;
}
// Cell estimate / volume / centroid of cell c with exactly the operations (and order) of checkQuality's face loops:
// est = mean of the face centres in ascending face order, then the face pyramids in ascending face order.
// Optional: sum of the oriented area vectors and of their magnitudes (closedness, aspect ratio).
static inline void cellGeomExact(const PolyMesh& pm, const std::vector<int>& cfS, const std::vector<int>& cfL, const std::vector<Vec3>& fC,
                                 const std::vector<Vec3>& fS, int c, Vec3& est, double& vol, Vec3& cen, Vec3* sumS = nullptr, double* sumMagS = nullptr)
{
    const int b = cfS[c], e = cfS[c + 1];
    const int* row = cfL.data() + b;
    Vec3 x, ss;
    double sm = 0;
    for (int k = 0; k < e - b; ++k)
    {
        const int f = row[k];
        x = x + fC[f];
        if (sumS) ss = ss + cellFaceSign(pm, row, k, c) * fS[f], sm += mag(fS[f]);
    }
    est = (1.0 / std::max(1, e - b)) * x;
    double v = 0;
    Vec3 cc;
    for (int k = 0; k < e - b; ++k)
    {
        const int f = row[k];
        const double pv = cellFaceSign(pm, row, k, c) * dot(fS[f], fC[f] - est) / 3.0;
        v += pv;
        cc = cc + pv * (0.75 * fC[f] + 0.25 * est);
    }
    vol = v;
    cen = v > 0 ? (1.0 / v) * cc : est;
    if (sumS) *sumS = ss, *sumMagS = sm;
}
static bool lessTotal(double a, double b) { return a < b || (a == b && std::signbit(a) && !std::signbit(b)); }
static void sortTotal(std::vector<double>& v)
{
    const int64_t n = int64_t(v.size());
    const int nT = ompThreadsFor(long(std::min<int64_t>(n, 1L << 30)), 50000);
    ParScope ps(long(n), 50000);
    if (nT <= 1)
    {
        std::sort(v.begin(), v.end(), lessTotal);
        return;
    }
    std::vector<int64_t> b(nT + 1);
    for (int i = 0; i <= nT; ++i) b[i] = n * i / nT;
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int i = 0; i < nT; ++i) std::sort(v.begin() + b[i], v.begin() + b[i + 1], lessTotal);
    mergeRunsParallel(v, b, nT, lessTotal);
}

// OpenFOAM renumberMesh definitions: band = max (neighbour - owner) over internal faces; profile = sum over cells of
// the distance to the lowest-numbered connected lower cell (cell - lowest neighbour, 0 for none)
static void bandProfile(const PolyMesh& pm, long long& band, double& profile)
{
    std::vector<int> w(pm.nCells, 0);
    band = 0;
    for (int f = 0; f < pm.nInternal(); ++f)
    {
        const int d = pm.neigh[f] - pm.owner[f];
        w[pm.neigh[f]] = std::max(w[pm.neigh[f]], d);
        band = std::max<long long>(band, d);
    }
    profile = 0;
    for (int c = 0; c < pm.nCells; ++c) profile += w[c];
}

// Reverse Cuthill-McKee renumbering of the cells (graph: internal faces).  Start cell of every connected region: a
// pseudo-peripheral cell (George-Liu: repeated BFS, next start = minimum-degree cell of the last level); neighbours are
// visited in increasing degree, ties by old index; the whole order is reversed.  Serial and deterministic.
// Faces whose owner > neighbour after the permutation are flipped (owner/neighbour swapped, vertex order reversed) and
// the internal faces are re-sorted upper-triangular exactly like assemble (owner, then neighbour; stable).  Boundary
// faces keep their order and vertices (only the owner changes), points are untouched.
static void renumberCells(PolyMesh& pm, std::vector<int>* newIdxOut = nullptr)
{
    ScopedTimer timer_("renumberCells");
    const int nC = pm.nCells, nI = pm.nInternal();
    // CSR adjacency, entries sorted by (degree, index).  Parallel with the serial result: the rows come from the faces
    // of every cell (rowsAscending), each row is then sorted by (degree, index) - a unique order (equal entries, two
    // faces between the same two cells, are identical).
    std::vector<int> start, adj;
    rowsAscending(nC, nI, start, adj, [&](int f, auto&& add) { add(pm.owner[f]), add(pm.neigh[f]); });
    auto deg = [&](int c) { return start[c + 1] - start[c]; };
    const int nTc = ompThreadsFor(nC, 2000);
    (void)nTc;
    {
        ParScope ps(nC, 2000);
#pragma omp parallel for num_threads(nTc) schedule(static)
        for (int c = 0; c < nC; ++c)
        {
            for (int k = start[c], prevF = -1; k < start[c + 1]; ++k)
            {
                const int f = adj[k]; // face -> the other cell (a face listed twice: owner side first)
                adj[k] = pm.owner[f] == c && f != prevF ? pm.neigh[f] : pm.owner[f];
                prevF = f;
            }
            std::sort(adj.begin() + start[c], adj.begin() + start[c + 1], [&](int a, int b) { return deg(a) != deg(b) ? deg(a) < deg(b) : a < b; });
        }
    }
    std::vector<int> order;
    order.reserve(nC);
    std::vector<char> done(nC, 0);
    std::vector<int> level(nC, -1), bfs;
    // BFS from r over its component: fills bfs (all cells reached, in no particular order), returns the number of
    // levels and in 'best' the minimum-degree cell of the last level (ties: lowest index).  Levels are unique, so
    // this does not depend on the visiting order: level-synchronous, the large fronts in parallel (atomic claims).
    std::vector<int> front, next;
    auto bfsLevels = [&](int r, int& best) {
        bfs.assign(1, r);
        level[r] = 0;
        front.assign(1, r);
        int lev = 0;
        for (;;)
        {
            next.clear();
            const int nFr = int(front.size());
            const int nT = ompThreadsFor(nFr, 4000);
            if (nT <= 1)
            {
                for (int c : front)
                    for (int k = start[c]; k < start[c + 1]; ++k)
                        if (level[adj[k]] < 0) level[adj[k]] = lev + 1, next.push_back(adj[k]);
            }
            else
            {
                std::vector<std::vector<int>> part(nT);
                ParScope ps(nFr, 4000);
                forBlocks(nFr, nT, [&](int t, long i0, long i1) {
                    for (long i = i0; i < i1; ++i)
                    {
                        const int c = front[i];
                        for (int k = start[c]; k < start[c + 1]; ++k)
                        {
                            const int q = adj[k];
                            if (__atomic_load_n(&level[q], __ATOMIC_RELAXED) < 0 && __sync_bool_compare_and_swap(&level[q], -1, lev + 1))
                                part[t].push_back(q);
                        }
                    }
                });
                for (auto& v : part) next.insert(next.end(), v.begin(), v.end());
            }
            if (next.empty()) break;
            bfs.insert(bfs.end(), next.begin(), next.end());
            front.swap(next), ++lev;
        }
        best = -1;
        for (int c : front)
            if (best < 0 || deg(c) < deg(best) || (deg(c) == deg(best) && c < best)) best = c;
        return lev + 1;
    };
    auto resetLevels = [&]() {
        const int n = int(bfs.size());
        ParScope ps(n, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(n, 20000)) schedule(static)
        for (int i = 0; i < n; ++i) level[bfs[i]] = -1;
    };
    for (int seed = 0; seed < nC; ++seed)
    {
        if (done[seed]) continue;
        int r = seed, best = -1, nLev = bfsLevels(r, best);
        for (int iter = 0; iter < 20; ++iter)
        {
            resetLevels();
            int best2 = -1;
            const int candidate = best, nl = bfsLevels(candidate, best2);
            if (nl > nLev) r = candidate, nLev = nl, best = best2;
            else break;
        }
        resetLevels();
        // Cuthill-McKee from r (sequential: the queue order is the result)
        const size_t first = order.size();
        order.push_back(r), done[r] = 1;
        for (size_t head = first; head < order.size(); ++head)
        {
            const int c = order[head];
            for (int k = start[c]; k < start[c + 1]; ++k)
                if (!done[adj[k]]) done[adj[k]] = 1, order.push_back(adj[k]);
        }
    }
    std::vector<int> newIdx(nC);
    for (int i = 0; i < nC; ++i) newIdx[order[i]] = nC - 1 - i; // reversed
    // faces: new owner / neighbour per face, then the faces sorted by (owner, neighbour, old index) - the order of the
    // stable sort by (owner, neighbour) - and copied into their new CSR slots; all per face in parallel
    std::vector<int> no(nI), nn(nI);
    std::vector<std::pair<uint64_t, int>> key(nI);
    const int nTf = ompThreadsFor(nI, 20000);
    (void)nTf;
    {
        ParScope ps(nI, 20000);
#pragma omp parallel for num_threads(nTf) schedule(static)
        for (int f = 0; f < nI; ++f)
        {
            no[f] = newIdx[pm.owner[f]], nn[f] = newIdx[pm.neigh[f]];
            if (no[f] > nn[f])
            {
                std::swap(no[f], nn[f]);
                const FaceRef g = pm.faces[f];
                std::reverse(g.begin(), g.end());
            }
            key[f] = {uint64_t(uint32_t(no[f])) << 32 | uint32_t(nn[f]), f};
        }
    }
    parallelSort(key); // unique (old index)
    {
        // the face list in the new order (internal faces permuted, boundary faces in place): built anew
        const int nF = int(pm.faces.size());
        const std::vector<int64_t>& s0 = pm.faces.starts();
        const std::vector<int>& n0 = pm.faces.nodes();
        std::vector<int64_t> st(size_t(nF) + 1, 0);
        std::vector<int> nd(n0.size());
        for (int i = 0; i < nI; ++i) st[i + 1] = st[i] + (s0[key[i].second + 1] - s0[key[i].second]);
        for (int f = nI; f < nF; ++f) st[f + 1] = s0[f + 1]; // the internal faces hold the same nodes in total
        ParScope ps(nI, 20000);
#pragma omp parallel for num_threads(nTf) schedule(static)
        for (int i = 0; i < nI; ++i)
        {
            const int f = key[i].second;
            std::copy(n0.begin() + s0[f], n0.begin() + s0[f + 1], nd.begin() + st[i]);
            pm.owner[i] = no[f], pm.neigh[i] = nn[f];
        }
        std::copy(n0.begin() + s0[nI], n0.end(), nd.begin() + st[nI]);
        pm.faces.give(st, nd);
    }
    for (int f = nI; f < int(pm.faces.size()); ++f) pm.owner[f] = newIdx[pm.owner[f]];
    if (newIdxOut) *newIdxOut = std::move(newIdx);
}

static std::vector<int> facePatchIds(const PolyMesh& pm)
{
    std::vector<int> fp(pm.faces.size(), -1);
    for (int p = 0; p < int(pm.patches.size()); ++p)
        for (int f = pm.patches[p].start; f < pm.patches[p].start + pm.patches[p].size; ++f) fp[f] = p;
    return fp;
}

// OpenFOAM-style face centre and area vector.  'faceCentre signed' (g_dual.signedCentre): fan triangles that fold
// back against the area vector get negative weight (exact centroid of concave planar faces); flatness unchanged.
static pmd::Settings g_dual; // cfg.dual (set in main)
static void faceGeom(const std::vector<Vec3>& pts, FaceView f, Vec3& C, Vec3& S, double* flat = nullptr)
{
    Vec3 avg;
    for (int v : f) avg = avg + pts[v];
    avg = (1.0 / f.size()) * avg;
    if (g_dual.signedCentre)
    {
        Vec3 W, sumAC;
        double den = 0, sumA = 0;
        const size_t n = f.size(); // next vertex: i + 1 < n ? i + 1 : 0 (the index (i + 1) % n without a division)
        for (size_t i = 0; i < n; ++i) W = W + 0.5 * cross(pts[f[i]] - avg, pts[f[i + 1 < n ? i + 1 : 0]] - avg);
        for (size_t i = 0; i < n; ++i)
        {
            Vec3 a = pts[f[i]], b = pts[f[i + 1 < n ? i + 1 : 0]];
            Vec3 n = 0.5 * cross(a - avg, b - avg);
            const double A = mag(n), al = dot(n, W) >= 0 ? A : -A;
            sumA += A, den += al;
            sumAC = sumAC + (al / 3.0) * (a + b + avg);
        }
        S = W;
        C = std::abs(den) > 1e-12 * sumA ? (1.0 / den) * sumAC : avg;
        if (flat) *flat = sumA > 0 ? mag(W) / sumA : 1;
        return;
    }
    Vec3 sumN, sumAC;
    double sumA = 0;
    const size_t n = f.size();
    for (size_t i = 0; i < n; ++i)
    {
        Vec3 a = pts[f[i]], b = pts[f[i + 1 < n ? i + 1 : 0]];
        Vec3 n = 0.5 * cross(a - avg, b - avg);
        double A = mag(n);
        sumN = sumN + n;
        sumA += A;
        sumAC = sumAC + (A / 3.0) * (a + b + avg);
    }
    S = sumN;
    C = sumA > 0 ? (1.0 / sumA) * sumAC : avg;
    if (flat) *flat = sumA > 0 ? mag(sumN) / sumA : 1;
}

// ============================================================= tet mesh type

struct TetMesh
{
    std::vector<Vec3> pts;
    std::vector<std::array<int, 4>> tets;
    std::unordered_map<Tri, std::pair<int, int>, TriHash> triInfo; // sorted tri -> (patch, CAD surface tag)
    std::unordered_map<uint64_t, int> edgeCurve;                   // mesh edge -> CAD curve tag
};

// releases the storage of a tet mesh that is no longer read (clear() alone keeps the capacity / the buckets)
static void releaseTetMesh(TetMesh& tm)
{
    std::vector<Vec3>().swap(tm.pts);
    std::vector<std::array<int, 4>>().swap(tm.tets);
    std::unordered_map<Tri, std::pair<int, int>, TriHash>().swap(tm.triInfo);
    std::unordered_map<uint64_t, int>().swap(tm.edgeCurve);
}

using Projector = std::function<bool(int dim, int tag, Vec3& p)>;

// ============================================================ polyhedral dual

struct DualOut
{
    std::vector<Vec3> pts;
    // The dual mesh in its final (assemble) order: internal faces by (owner, neighbour), then boundary faces by patch
    // (patchSize per patch index).  Taken over by the POLY stage as the core mesh (no raw list, no assemble).
    struct Mesh
    {
        std::vector<int64_t> fStart; // 64-bit face offsets (v33.3)
        std::vector<int> fNodes, owner, neigh, patchSize;
    } mesh;
    // diagnostics only (buildDual keepRawMap): raw face list position -> final face (-1 - f: stored reversed, cells
    // swapped) - the face list of the serial construction, rebuilt from the mesh by rawDualFaces() for the dual reports
    std::vector<int> rawMap;
    RawFaces faces; // diagnostics only: the raw face list (rawDualFaces), empty otherwise
    int nCells = 0;
    int nProjected = 0, nFeatureEdges = 0;
    std::vector<double> featAngle; // per tet vertex: largest fluid angle [deg] around its feature edges
    std::vector<int> cellVertex;   // per cell: tet vertex it was built around
    int nSplit = 0;
    int nPerChainSkip = 0; // (v33.9) reflex edge chain ends on a periodic patch: no wall edge promoted (perVertex of buildDual)
    struct Split // a split face and the tets on either side
    {
        int face; // its index in the final mesh (an internal face (a, new cell): stored as built)
        std::vector<int> t1, t2;
    };
    std::vector<Split> splits;
    // origin of the boundary points (used by the boundary-layer join): point nTet + i is the centre of boundary
    // triangle btri[i]; featMid lists the middle points of the feature edges; vertexPt the points at tet vertices
    int nTet = 0;
    std::vector<std::array<int, 3>> btri;
    std::vector<std::pair<uint64_t, int>> featMid;
    std::vector<int> vertexPt;
    // dual point choice per tet (reported, section 5): circumcentre used as it is / blended towards the centroid /
    // centroid (degenerate tet or alpha = 0)
    long nCircum = 0, nBlend = 0, nCentroid = 0;
    std::vector<signed char> branch; // per tet: the 'choice' of tetDualPoint for its current point (kept by redualPoints)
};

// Dual point of a tet: centroid blended towards the circumcentre (Voronoi
// point => planar, orthogonal faces) as far as it stays well inside the tet.
// The circumcentre cc is the solution of the 3 x 3 system 2 (p_i - p_0).(c - p_0) = |p_i - p_0|^2, i = 1..3 (closed
// form below).  It is only a CANDIDATE: 'choice' reports what was used - 0 the circumcentre itself, 1 a blend with
// the centroid (the circumcentre lies outside the safe zone of the tet: smallest barycentric coordinate below
// beta, or the caller asked for alphaMax < 1 in a quality repair), 2 the centroid (degenerate tet: singular
// system; or alphaMax = 0).
static Vec3 tetDualPoint(const Vec3& a, const Vec3& b, const Vec3& c, const Vec3& d, double alphaMax, int* choice = nullptr)
{
    Vec3 cen = 0.25 * (a + b + c + d);
    if (choice) *choice = 2;
    if (alphaMax <= 0) return cen;
    if (g_dual.centreMode == 1) // 'dualCentre staged': circumcentre / triangle circumcentre / edge midpoint / centroid
    {
        const pmd::V3 x = pmd::tetCentreStaged({a.x, a.y, a.z}, {b.x, b.y, b.z}, {c.x, c.y, c.z}, {d.x, d.y, d.z}, g_dual, alphaMax, choice);
        return {x.x, x.y, x.z};
    }
    Vec3 ba = b - a, ca = c - a, da = d - a;
    double det = 2 * dot(ba, cross(ca, da));
    {
        // degenerate branch: scale-consistent trigger D^2 <= k m^3 (both length^6; the same decision in mm and m)
        // instead of an absolute tolerance; a non-positive D is never used for a circumcentre
        pmd::TetBase tb;
        tb.a = {ba.x, ba.y, ba.z}, tb.b = {ca.x, ca.y, ca.z}, tb.c = {da.x, da.y, da.z}, tb.D = 0.5 * det;
        if (!(tb.D > 0) || pmd::tetDegenerate(tb, g_dual.degenerate))
        {
            if (choice) *choice = 3;
            return cen;
        }
    }
    Vec3 cc = a + (1.0 / det) * (dot(ba, ba) * cross(ca, da) + dot(ca, ca) * cross(da, ba) + dot(da, da) * cross(ba, ca));
    const Vec3 v[4] = {a, b, c, d};
    double vol = dot(ba, cross(ca, da)), alpha = alphaMax;
    const double beta = g_dual.safeZone; // minimum barycentric coordinate of the dual point (dualSafeZone, default 0.04)
    for (int i = 0; i < 4; ++i)
    {
        Vec3 w[4] = {v[0], v[1], v[2], v[3]};
        w[i] = cc;
        double lam = dot(w[1] - w[0], cross(w[2] - w[0], w[3] - w[0])) / vol;
        if (lam < beta) alpha = std::min(alpha, (0.25 - beta) / (0.25 - lam));
    }
    if (choice) *choice = alpha >= 1 ? 0 : alpha > 0 ? 1 : 2;
    // EXPERIMENT (PM_DUAL_PROJECT=1, not a default; planarity study of the PLANAR stage): a circumcentre outside the
    // safe zone is replaced by its closest point of the safe zone (the tet scaled by 1 - 4 beta about the centroid)
    // instead of the point on the line to the centroid - the closest point to all six edge bisector planes the zone
    // allows, so the dual faces stay nearer to planar.  Quality repairs (alphaMax < 1) keep the blend.
    static const bool projectSafe = std::getenv("PM_DUAL_PROJECT") && std::atoi(std::getenv("PM_DUAL_PROJECT")) != 0;
    if (projectSafe && alpha < 1 && alpha > 0 && alphaMax >= 1)
    {
        Vec3 s4[4];
        for (int i = 0; i < 4; ++i) s4[i] = cen + (1 - 4 * beta) * (v[i] - cen);
        auto closestTri = [](const Vec3& p, const Vec3& A, const Vec3& B, const Vec3& C) { // Ericson, Real-Time Collision Detection 5.1.5
            const Vec3 ab = B - A, ac = C - A, ap = p - A;
            const double d1 = dot(ab, ap), d2 = dot(ac, ap);
            if (d1 <= 0 && d2 <= 0) return A;
            const Vec3 bp = p - B;
            const double d3 = dot(ab, bp), d4 = dot(ac, bp);
            if (d3 >= 0 && d4 <= d3) return B;
            const double vc = d1 * d4 - d3 * d2;
            if (vc <= 0 && d1 >= 0 && d3 <= 0) return A + (d1 / (d1 - d3)) * ab;
            const Vec3 cp = p - C;
            const double d5 = dot(ab, cp), d6 = dot(ac, cp);
            if (d6 >= 0 && d5 <= d6) return C;
            const double vb = d5 * d2 - d1 * d6;
            if (vb <= 0 && d2 >= 0 && d6 <= 0) return A + (d2 / (d2 - d6)) * ac;
            const double va = d3 * d6 - d5 * d4;
            if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) return B + ((d4 - d3) / ((d4 - d3) + (d5 - d6))) * (C - B);
            const double den = 1 / (va + vb + vc);
            return A + (vb * den) * ab + (vc * den) * ac;
        };
        Vec3 best = cen + alpha * (cc - cen);
        double bd = mag(best - cc);
        for (int i = 0; i < 4; ++i)
        {
            const Vec3 q = closestTri(cc, s4[(i + 1) % 4], s4[(i + 2) % 4], s4[(i + 3) % 4]);
            const double dq = mag(q - cc);
            if (dq < bd) bd = dq, best = q;
        }
        return best;
    }
    return cen + alpha * (cc - cen);
}

// is (q0,q1,q2,q3) an even permutation of the tet's stored (positively oriented) vertex order?
static bool evenPermutation(const std::array<int, 4>& tet, const std::array<int, 4>& q)
{
    int idx[4], inv = 0;
    for (int i = 0; i < 4; ++i)
        for (int j = 0; j < 4; ++j)
            if (q[i] == tet[j]) idx[i] = j;
    for (int i = 0; i < 4; ++i)
        for (int j = i + 1; j < 4; ++j) inv += idx[i] > idx[j];
    return inv % 2 == 0;
}

// CSR "row -> items" of nItems items grouped by a row (row = rowOf(item), 0 <= row < nRows), e.g. the tet faces 4t+f
// or edges 6t+e by their smallest vertex.  The order inside a row is NOT fixed (atomic fill on 4+ threads): the
// caller sorts every row by a unique key, after which the rows are the same for any thread count.  The rows in
// ascending order, each sorted by (rest of the key, item), give the sequence a global sort of (key, item) gave
// (buildDual: the tet faces sorted by node triple, the tet edges sorted by edge key) - without the global sort.
// v33.4: the starts are int64_t and the items uint32_t in buildDual (up to 2^32 - 1 items: ~715 M tets); the blhost
// call keeps int / int (boundary face vertices).  More items than the item type holds: std::length_error.
// posBase / idBase: test hook (PM_TEST_HOOKS=1 PM_TETROWS_BIAS=1), see pm_itemrows.hpp.
template <class Off, class Item, class RowOf>
static void itemRows(int nRows, int64_t nItems, std::vector<Off>& start, std::vector<Item>& list, RowOf&& rowOf, Off posBase = 0, Item idBase = 0)
{
    const long nPar = long(std::min<int64_t>(nItems, int64_t(1) << 30));
    const int nT = ompThreadsFor(nPar, 20000);
    std::unique_ptr<ParScope> ps;
    if (nT >= 4) ps.reset(new ParScope(nPar, 20000));
    pmir::itemRows(nRows, nItems, nT, start, list, rowOf, posBase, idBase);
}
// sort of a short array (rows of itemRows: some tens of entries)
template <class T>
static void sortShort(T* b, int n)
{
    if (n > 32) std::sort(b, b + n);
    else
        for (int i = 1; i < n; ++i)
            for (int j = i; j > 0 && b[j] < b[j - 1]; --j) std::swap(b[j - 1], b[j]);
}
// Chunk boundaries of the rows of a CSR (start: nRows + 1 offsets) with about equal numbers of entries per chunk
// (rows are uneven: e.g. the low numbered surface nodes carry more items): nChunk + 1 ascending row indices.
template <class Off>
static std::vector<int> rowChunks(const std::vector<Off>& start, int nRows, int nChunk)
{
    nChunk = std::max(1, nChunk);
    std::vector<int> rb(size_t(nChunk) + 1, nRows);
    rb[0] = 0;
    const int64_t tot = start[size_t(nRows)] - start[0];
    for (int c = 1; c < nChunk; ++c)
    {
        const int64_t target = start[0] + tot * c / nChunk;
        const int r = int(std::lower_bound(start.begin(), start.begin() + nRows, target) - start.begin());
        rb[size_t(c)] = std::max(rb[size_t(c) - 1], r);
    }
    return rb;
}
// parallel loop over row chunks (dynamic: uneven chunks balance; per-chunk results are combined in chunk order)
template <class Fn>
static void forChunks(int nChunk, int nTh, Fn&& fn) // fn(chunk)
{
    if (std::max(1, nTh) == 1)
    {
        for (int c = 0; c < nChunk; ++c) fn(c);
        return;
    }
#pragma omp parallel for num_threads(nTh) schedule(dynamic, 1)
    for (int c = 0; c < nChunk; ++c) fn(c);
}

// Safety net of the reflex edge split (buildDual): a split whose piece is degenerate (pmd::splitPieceDegenerate: fewer
// than 4 faces, two faces with the same point set, or a volume at or below 1e-6 of the cell - both pieces, or the tet
// volume share of the vertex if larger) - is refused and the cell stays whole.  Such pieces come from a defect of the surface mesh (a
// triangle standing on the wall: cap / micro edge needle) and are never repaired later (their points are boundary
// points).  The test runs on the finished dual; only when it finds a piece the dual is built again (CAD projections
// reused) with those vertices left unsplit - a mesh without such pieces is not touched (class A).
struct DualGuard
{
    bool on = true;
    std::vector<char> refuse;   // per tet vertex: split refused
    std::vector<Vec3> X;        // boundary / feature / vertex points of the first build (reused: no new CAD projection)
    int nProjected = 0;
    bool haveX = false;
    std::vector<int> refused;   // vertices whose split was refused (ascending per round, in round order)
    std::vector<Vec3> refusedAt; // their positions
    int nLeft = 0;              // degenerate pieces left after the last round (not expected)
};
// Limits of the tet lists of buildDual (v33.4): the tet face list (4 x tets items) and the tet edge list (6 x tets items)
// number their items with uint32_t, so 6 x tets must stay below 2^32: 715 827 882 tets (~120 M polyhedral core cells at
// 5.9 tets per node).  Tet / node indices are int.  Called when the tet mesh is complete (TET stage) and again by
// buildDual: a larger mesh stops with this message instead of a wrapped index.
static void checkTetListLimits(size_t nTets, size_t nNodes)
{
    size_t maxTets = size_t(0xffffffffu) / 6;
    if (std::getenv("PM_TEST_HOOKS")) // test hook: PM_TETLIST_LIMIT=n lowers the limit (the error path on a small mesh)
        if (const char* e = std::getenv("PM_TETLIST_LIMIT")) maxTets = size_t(std::atoll(e));
    if (nNodes > size_t(0x7fffffff))
        throw std::length_error("tet mesh: " + std::to_string(nNodes) + " nodes (more than 2^31 - 1: the node indices are int)");
    if (nTets > maxTets)
        throw std::length_error("tet mesh: " + std::to_string(nTets) + " tets - the tet edge list (6 x tets items, uint32) holds at most 2^32 - 1 items, i.e. " +
                                std::to_string(maxTets) + " tets (about 120 million polyhedral core cells); mesh the domain in smaller parts or use a coarser size");
}
// test hook, read only together with PM_TEST_HOOKS=1: PM_TETROWS_BIAS=1 lets the tet face / edge lists of buildDual start at
// a position beyond 2^32 and number their items from just below 2^31 on (stored item = item + idBase), so that a small
// mesh exercises the 64-bit row starts and the item numbers above 2^31 - 1 (the result must be byte-identical)
static bool tetRowsBias()
{
    static const bool on = [] {
        const bool b = std::getenv("PM_TEST_HOOKS") && std::getenv("PM_TETROWS_BIAS") && std::atoi(std::getenv("PM_TETROWS_BIAS")) != 0;
        if (b) std::printf("    [TEST] PM_TETROWS_BIAS=1: buildDual tet face / edge lists: row starts from 2^33 + 5, item numbers from 2^31 - n/2 (uint32, above and below 2^31)\n");
        return b;
    }();
    return on;
}
static int64_t tetRowsPosBase() { return tetRowsBias() ? (int64_t(1) << 33) + 5 : 0; }
static uint32_t tetRowsIdBase(int64_t nItems) { return tetRowsBias() ? uint32_t((int64_t(1) << 31) - std::min<int64_t>(nItems / 2, int64_t(1) << 31)) : 0u; }
// (v33.6, A1) patches of the region interfaces (pm_iface.hpp; empty without interface keys): the core dual sums the
// centroids of their boundary triangles in sorted vertex order, independent of the orientation of the triangle
static std::vector<char> g_ifacePatch;
// fluid-solid walls ('interfaceWrite / interfaceRead ... wall'): their boundary points are never merged by the dual cleanup
// (the polygons of the two regions stay the raw dual of the shared surface mesh); with 2 (read side) the faces are the
// recorded ones and the PLANAR stage does not cut them again
static std::vector<char> g_ifaceWall;
static bool ifaceWallPatch(int patch, int least = 1) { return patch >= 0 && size_t(patch) < g_ifaceWall.size() && g_ifaceWall[size_t(patch)] >= least; }
// read side of the wall interfaces: feature edges (tet-mesh node pairs, sorted) recorded by the fluid side.  Inside such a
// patch they replace every decision made here (angle, CAD border, promoted chain ends), so both duals cut the wall into the
// same polygons
static std::vector<uint64_t> g_wallFeat;
static bool ifaceTriPatch(int patch) { return patch >= 0 && size_t(patch) < g_ifacePatch.size() && g_ifacePatch[size_t(patch)]; }
static Vec3 ifaceSortedCentroid(Vec3 a, Vec3 b, Vec3 c)
{
    auto lt = [](const Vec3& p, const Vec3& q) { return p.x != q.x ? p.x < q.x : p.y != q.y ? p.y < q.y : p.z < q.z; };
    if (lt(b, a)) std::swap(a, b);
    if (lt(c, b)) std::swap(b, c);
    if (lt(b, a)) std::swap(a, b);
    return (1.0 / 3.0) * (a + b + c);
}

static DualOut buildDualOnce(const TetMesh& tm, double featureAngleDeg, double splitAngleDeg,
                             const std::vector<double>& alpha, const Projector& project,
                             const std::vector<uint64_t>* extraFeature, // boundary edges forced to be feature edges
                             const std::unordered_map<uint64_t, char>* wallFeature, // featureEdges wall: decision taken on the original wall surface
                             bool keepRawMap, // diagnostics: out.rawMap
                             DualGuard* guard,
                             const std::vector<char>* perVertex = nullptr) // (v33.9) vertices on a periodic patch (see buildDual)
{
    ScopedTimer timer_("buildDual");
    ProfMarks pmk("buildDual");
    checkTetListLimits(tm.tets.size(), tm.pts.size());
    const int nT = int(tm.tets.size()), nV = int(tm.pts.size());
    DualOut out;
    out.nCells = nV;
    out.featAngle.assign(nV, 0.0);
    auto& P = out.pts;
    // exact sizes (no reserve for 2 points per tet and no shrink_to_fit copy): the tet points first; the boundary
    // triangle centres, feature edge midpoints and vertex points are collected in X (point nT + k) and appended once
    // their number is known, with room for the cut points of the splits
    P.resize(size_t(nT));
    std::vector<Vec3> X;
    out.branch.resize(size_t(nT));
    {
        ParScope ps(nT, 5000);
#pragma omp parallel for num_threads(ompThreadsFor(nT, 5000)) schedule(static)
        for (int t = 0; t < nT; ++t)
        {
            auto& q = tm.tets[t];
            int ch = 2;
            P[t] = tetDualPoint(tm.pts[q[0]], tm.pts[q[1]], tm.pts[q[2]], tm.pts[q[3]], alpha[t], &ch);
            out.branch[size_t(t)] = (signed char)ch;
        }
    }

    // ---- boundary triangles: tet faces used once
    pmk.mark("dual noktalari");
    static const int fv[4][3] = {{1, 2, 3}, {0, 3, 2}, {0, 1, 3}, {0, 2, 1}}; // outward for positive tets
    struct BTri
    {
        int v[3], patch, surf, tet;
        Vec3 n;
    };
    // The tet faces (item 4t+f) in the order of their sorted node triple, then (t, f): rows of the smallest node,
    // each row sorted by (second, third node, item) in parallel - the sequence a global sort of (triple, t, f) gave.
    // Groups of equal triangles: the singletons (boundary triangles) are visited in ascending order as in the serial
    // scan.  A group of more than two is an error; the first one in sorted order is the one reported, as the serial
    // loop stopped there (the error text carries no position).
    auto faceTri = [&](uint32_t i) { const auto& q = tm.tets[i >> 2]; const int* w = fv[i & 3]; return sortedTri(q[w[0]], q[w[1]], q[w[2]]); };
    // v33.4: items uint32_t (item 4t + f up to 2^32 - 1), row starts int64_t (positions beyond 2^31); fPos / fId: the test
    // hook's offsets (0 normally): the position of row r is fStart[r] - fPos, the item stored at k is fList[k] - fId
    std::vector<int64_t> fStart; // row = smallest node of the face
    std::vector<uint32_t> fList;
    const int64_t fPos = tetRowsPosBase();
    const uint32_t fId = tetRowsIdBase(int64_t(nT) * 4);
    itemRows(nV, int64_t(nT) * 4, fStart, fList, [&](uint32_t i) {
        const auto& q = tm.tets[i >> 2];
        const int* w = fv[i & 3];
        return std::min(q[w[0]], std::min(q[w[1]], q[w[2]]));
    }, fPos, fId);
    std::vector<size_t> singles; // positions in fList
    size_t nonManifoldAt = SIZE_MAX; // first group of more than two triangles (sorted position)
    {
        const int nTh = ompThreadsFor(nT, 5000), nCh = nTh > 1 ? 16 * nTh : 1;
        const std::vector<int> rb = rowChunks(fStart, nV, nCh);
        std::vector<std::vector<size_t>> part(static_cast<size_t>(nCh));
        std::vector<size_t> nm(static_cast<size_t>(nCh), SIZE_MAX);
        ParScope ps(nT, 5000);
        forChunks(nCh, nTh, [&](int th) {
            const int r0 = rb[size_t(th)], r1 = rb[size_t(th) + 1];
            struct Key
            {
                uint64_t bc; // second and third node of the sorted triple
                uint32_t i;
                bool operator<(const Key& o) const { return bc != o.bc ? bc < o.bc : i < o.i; }
            };
            std::vector<Key> loc;
            for (int r = r0; r < r1; ++r)
            {
                const size_t s = size_t(fStart[size_t(r)] - fPos);
                const int n = int(fStart[size_t(r) + 1] - fStart[size_t(r)]);
                loc.resize(size_t(n));
                for (int k = 0; k < n; ++k)
                {
                    const uint32_t item = fList[s + size_t(k)] - fId;
                    const Tri tr = faceTri(item);
                    loc[size_t(k)] = {uint64_t(uint32_t(tr[1])) << 32 | uint32_t(tr[2]), item};
                }
                sortShort(loc.data(), n);
                for (int k = 0; k < n; ++k) fList[s + size_t(k)] = loc[size_t(k)].i + fId;
                for (int k = 0; k < n;)
                {
                    int j = k + 1;
                    while (j < n && loc[size_t(j)].bc == loc[size_t(k)].bc) ++j;
                    if (j - k > 2 && nm[th] == SIZE_MAX) nm[th] = s + size_t(k);
                    if (j - k == 1) part[th].push_back(s + size_t(k));
                    k = j;
                }
            }
        });
        for (int th = 0; th < int(part.size()); ++th) nonManifoldAt = std::min(nonManifoldAt, nm[th]), singles.insert(singles.end(), part[th].begin(), part[th].end());
    }
    pmk.mark("yuz satirlari + siralama");
    std::vector<BTri> btris;
    for (size_t i : singles)
    {
        if (i > nonManifoldAt) throw std::runtime_error("non-manifold tet face"); // where the serial scan stopped
        {
            const uint32_t item = fList[i] - fId;
            const int t = int(item >> 2), f = int(item & 3);
            const Tri tri = faceTri(item);
            BTri b;
            for (int k = 0; k < 3; ++k) b.v[k] = tm.tets[t][fv[f][k]];
            b.tet = t;
            b.n = 0.5 * cross(tm.pts[b.v[1]] - tm.pts[b.v[0]], tm.pts[b.v[2]] - tm.pts[b.v[0]]);
            auto it = tm.triInfo.find(tri);
            if (it == tm.triInfo.end()) throw std::runtime_error("boundary triangle without CAD surface");
            b.patch = it->second.first;
            b.surf = it->second.second;
            btris.push_back(b);
        }
    }
    if (nonManifoldAt != SIZE_MAX) throw std::runtime_error("non-manifold tet face");
    std::vector<size_t>().swap(singles);
    std::vector<int64_t>().swap(fStart), std::vector<uint32_t>().swap(fList); // memory: not read below
    if (btris.size() > size_t(0x7fffffff) / 3) // the boundary edge / vertex lists below number 3 entries per triangle with int
        throw std::length_error("buildDual: " + std::to_string(btris.size()) + " boundary triangles (more than 2^31 / 3: the boundary edge lists are int)");
    const int nB = int(btris.size());
    const bool reuseX = guard && guard->haveX; // a rebuild of the guard: the points of the first build
    if (reuseX) out.nProjected = guard->nProjected;
    for (auto& b : btris)
    {
        if (reuseX)
        {
            X.push_back(guard->X.at(X.size()));
            continue;
        }
        // (v33.6, A1) on a region interface the sum runs in a fixed (sorted) vertex order: the two regions see the triangle
        // with opposite orientations and (a + b) + c depends on the order in the last bit (default path unchanged)
        Vec3 c = ifaceTriPatch(b.patch) ? ifaceSortedCentroid(tm.pts[b.v[0]], tm.pts[b.v[1]], tm.pts[b.v[2]])
                                        : (1.0 / 3.0) * (tm.pts[b.v[0]] + tm.pts[b.v[1]] + tm.pts[b.v[2]]),
             q = c;
        if (project && project(2, b.surf, q) && mag(q - c) < 0.5 * std::sqrt(mag(b.n))) c = q, out.nProjected++;
        X.push_back(c);
    }

    // ---- boundary edges and feature detection
    pmk.mark("sinir ucgenleri");
    struct BEdge
    {
        int tri[2] = {-1, -1}, opp[2] = {-1, -1}, n = 0, mid = -1; // opp: third node of tri[k]
        bool feature = false;
    };
    // The boundary edges as CSR by their smaller node, each row sorted by the larger node (no hash map: the lookups
    // in the parallel ring / fan loops are a short row scan, empty for the interior nodes).  tri[] lists the
    // triangles in ascending order, as the serial insertion loop over the triangles did.
    struct BEdgeTab
    {
        std::vector<int> start, hi; // row a: entries [start[a], start[a+1]), larger node hi[k]
        std::vector<BEdge> e;
        BEdge* find(uint64_t key)
        {
            const int a = int(key >> 32), b = int(key & 0xffffffffu);
            for (int k = start[size_t(a)]; k < start[size_t(a) + 1]; ++k)
                if (hi[size_t(k)] == b) return &e[size_t(k)];
            return nullptr;
        }
        const BEdge* find(uint64_t key) const { return const_cast<BEdgeTab*>(this)->find(key); }
        bool count(uint64_t key) const { return find(key) != nullptr; }
        BEdge& at(uint64_t key)
        {
            BEdge* p = find(key);
            if (!p) throw std::out_of_range("_Map_base::at");
            return *p;
        }
        const BEdge& at(uint64_t key) const { return const_cast<BEdgeTab*>(this)->at(key); }
    };
    BEdgeTab bedges;
    std::vector<int> beRow; // row of every entry (iteration in key order)
    {
        // items 3i+e (edge e of triangle i) by smaller node, each row sorted by (larger node, item)
        std::vector<int> st(size_t(nV) + 1, 0), it(size_t(nB) * 3);
        auto lo = [&](int x) { return std::min(btris[size_t(x / 3)].v[x % 3], btris[size_t(x / 3)].v[(x % 3 + 1) % 3]); };
        auto hiN = [&](int x) { return std::max(btris[size_t(x / 3)].v[x % 3], btris[size_t(x / 3)].v[(x % 3 + 1) % 3]); };
        for (int x = 0; x < 3 * nB; ++x) st[size_t(lo(x)) + 1]++;
        for (int v = 0; v < nV; ++v) st[size_t(v) + 1] += st[size_t(v)];
        {
            std::vector<int> fill(st.begin(), st.end() - 1);
            for (int x = 0; x < 3 * nB; ++x) it[size_t(fill[size_t(lo(x))]++)] = x;
        }
        std::vector<uint64_t> loc;
        bedges.start.assign(size_t(nV) + 1, 0);
        bool nonManifold = false;
        for (int v = 0; v < nV; ++v)
        {
            const int s0 = st[size_t(v)], n = st[size_t(v) + 1] - s0;
            loc.resize(size_t(n));
            for (int k = 0; k < n; ++k) loc[size_t(k)] = uint64_t(uint32_t(hiN(it[size_t(s0 + k)]))) << 32 | uint32_t(it[size_t(s0 + k)]);
            sortShort(loc.data(), n);
            for (int k = 0; k < n; ++k)
            {
                const int x = int(loc[size_t(k)] & 0xffffffffu), b = int(loc[size_t(k)] >> 32);
                if (k == 0 || b != int(loc[size_t(k) - 1] >> 32)) bedges.hi.push_back(b), bedges.e.emplace_back(), beRow.push_back(v);
                BEdge& be = bedges.e.back();
                if (be.n >= 2) { nonManifold = true; continue; }
                be.opp[be.n] = btris[size_t(x / 3)].v[(x % 3 + 2) % 3];
                be.tri[be.n++] = x / 3;
            }
            bedges.start[size_t(v) + 1] = int(bedges.e.size());
        }
        if (nonManifold) throw std::runtime_error("non-manifold boundary edge");
    }
    auto beKey = [&](int k) { return uint64_t(uint32_t(beRow[size_t(k)])) << 32 | uint32_t(bedges.hi[size_t(k)]); };
    const double cosFeat = std::cos(featureAngleDeg * M_PI / 180.0);
    std::vector<uint64_t> featKeys;
    for (int kb = 0; kb < int(bedges.e.size()); ++kb)
    {
        const uint64_t key = beKey(kb);
        BEdge& be = bedges.e[size_t(kb)];
        if (be.n != 2) throw std::runtime_error("open boundary surface");
        const BTri &a = btris[be.tri[0]], &b = btris[be.tri[1]];
        be.feature = a.patch != b.patch || dot(a.n, b.n) < cosFeat * mag(a.n) * mag(b.n);
        if (wallFeature) // the classification of the ORIGINAL surface edge replaces the angle seen on the lifted cap
        {
            auto it = wallFeature->find(key);
            if (it != wallFeature->end()) be.feature = a.patch != b.patch || it->second != 0;
        }
        if (be.feature) featKeys.push_back(key);
    }
    if (extraFeature)
        for (uint64_t key : *extraFeature)
        {
            BEdge* be = bedges.find(key);
            if (be && !be->feature) be->feature = true, featKeys.push_back(key);
        }
    // edge inside a wall interface read from the fluid side
    auto wallFixed = [&](const BEdge& be) { return btris[be.tri[0]].patch == btris[be.tri[1]].patch && ifaceWallPatch(btris[be.tri[0]].patch, 2); };
    if (!g_ifaceWall.empty())
    {
        featKeys.clear();
        for (int kb = 0; kb < int(bedges.e.size()); ++kb)
        {
            BEdge& be = bedges.e[size_t(kb)];
            const uint64_t key = beKey(kb);
            if (wallFixed(be)) be.feature = std::binary_search(g_wallFeat.begin(), g_wallFeat.end(), key);
            if (be.feature) featKeys.push_back(key);
        }
    }
    std::sort(featKeys.begin(), featKeys.end());
    // ---- tet rings around edges
    pmk.mark("sinir kenarlari + ozellik");
    static const int ev[6][2] = {{0, 1}, {0, 2}, {0, 3}, {1, 2}, {1, 3}, {2, 3}};
    // The tet edges (item 6t+e) in the order of (edge key, tet): rows of the smaller node a, each row sorted by
    // (larger node b, item) in parallel; the tets of edge (a, b) are a run of equal b in row a.
    // v33.4: items uint32_t (item 6t + e up to 2^32 - 1), row starts int64_t; ePos / eId: the test hook's offsets (0 normally)
    std::vector<int64_t> eStart;
    std::vector<uint32_t> eList;
    const int64_t ePos = tetRowsPosBase();
    const uint32_t eId = tetRowsIdBase(int64_t(nT) * 6);
    itemRows(nV, int64_t(nT) * 6, eStart, eList, [&](uint32_t i) {
        const auto& q = tm.tets[i / 6];
        return std::min(q[ev[i % 6][0]], q[ev[i % 6][1]]);
    }, ePos, eId);
    auto eOther = [&](size_t k) { // larger node of the edge at position k
        const uint32_t i = eList[k] - eId;
        const auto& q = tm.tets[i / 6];
        return std::max(q[ev[i % 6][0]], q[ev[i % 6][1]]);
    };
    int64_t nEdges64 = 0;
    {
        const int nTh = ompThreadsFor(nT, 5000), nCh = nTh > 1 ? 16 * nTh : 1;
        const std::vector<int> rb = rowChunks(eStart, nV, nCh);
        std::vector<int64_t> cnt(static_cast<size_t>(nCh), 0);
        ParScope ps(nT, 5000);
        forChunks(nCh, nTh, [&](int th) {
            std::vector<uint64_t> loc; // (b, item)
            for (int r = rb[size_t(th)]; r < rb[size_t(th) + 1]; ++r)
            {
                const size_t s = size_t(eStart[size_t(r)] - ePos);
                const int n = int(eStart[size_t(r) + 1] - eStart[size_t(r)]);
                loc.resize(size_t(n));
                for (int k = 0; k < n; ++k) loc[size_t(k)] = uint64_t(uint32_t(eOther(s + size_t(k)))) << 32 | uint32_t(eList[s + size_t(k)]);
                sortShort(loc.data(), n);
                for (int k = 0; k < n; ++k)
                {
                    eList[s + size_t(k)] = uint32_t(loc[size_t(k)] & 0xffffffffu); // (the stored item: sorted by item = by stored item)
                    cnt[th] += k == 0 || (loc[size_t(k)] >> 32) != (loc[size_t(k) - 1] >> 32);
                }
            }
        });
        for (int64_t c : cnt) nEdges64 += c;
    }
    pmk.mark("kenar satirlari + siralama");
    struct Ring
    {
        std::vector<int> tets, nodes; // tet k lies between the triangles (a,b,nodes[k]) and (a,b,nodes[k+1])
        bool boundary = false, ccw = true;
    };
    struct Link
    {
        int x, y, t;
        bool used;
    };
    std::vector<Link> links;
    auto buildRingL = [&](size_t i, size_t j, int a, int b, Ring& R, std::vector<Link>& links) {
        links.clear();
        for (size_t k = i; k < j; ++k)
        {
            int t = int((eList[k] - eId) / 6), o[2], q = 0;
            for (int v : tm.tets[t])
                if (v != a && v != b) o[q++] = v;
            links.push_back({o[0], o[1], t, false});
        }
        const BEdge* be = bedges.find(edgeKey(a, b));
        R.boundary = be != nullptr;
        int start = links[0].x;
        if (be) // the last link node that closes a boundary triangle (a, b, x): x is the third node of one of the edge's two
            for (auto& l : links)
                for (int x : {l.x, l.y})
                    if (x == be->opp[0] || x == be->opp[1]) start = x;
        R.tets.clear(), R.nodes.assign(1, start);
        int cur = start;
        for (size_t step = 0; step < links.size(); ++step)
        {
            bool found = false;
            for (auto& l : links)
                if (!l.used && (l.x == cur || l.y == cur))
                {
                    l.used = found = true;
                    int nxt = l.x == cur ? l.y : l.x;
                    // orientation from the (positive) tet, not from geometry
                    if (step == 0) R.ccw = evenPermutation(tm.tets[l.t], {a, b, cur, nxt});
                    R.tets.push_back(l.t);
                    R.nodes.push_back(cur = nxt);
                    break;
                }
            if (!found) throw std::runtime_error("non-manifold tet edge");
        }
        if (!R.boundary && cur != start) throw std::runtime_error("open tet ring around internal edge");
    };
    auto buildRing = [&](size_t i, size_t j, int a, int b, Ring& R) { buildRingL(i, j, a, b, R, links); };
    auto edgeRange = [&](uint64_t key) {
        const int a = int(key >> 32), b = int(key & 0xffffffffu);
        size_t lo = size_t(eStart[size_t(a)] - ePos), n = size_t(eStart[size_t(a) + 1] - ePos) - lo; // lower bound of b in row a
        while (n > 0)
        {
            const size_t h = n / 2;
            if (eOther(lo + h) < b) lo += h + 1, n -= h + 1;
            else n = h;
        }
        size_t hi = lo;
        while (hi < size_t(eStart[size_t(a) + 1] - ePos) && eOther(hi) == b) ++hi;
        return std::make_pair(lo, hi);
    };

    // ---- reflex feature edges (sharp solid edges poking into the fluid).  The dual cell of a
    pmk.mark("tet halkalari");
    //      vertex on such an edge wraps around it and is badly concave, so it is split in two
    //      along a fan of tet faces near the bisector of the fluid angle.
    struct Reflex
    {
        std::vector<int> tets, nodes; // ordered ring
        std::vector<double> cum;      // cumulative fluid angle
        int k = 0, fin = -1;          // ring is split between tets[k-1] and tets[k], at triangle (a,b,fin)
    };
    std::unordered_map<uint64_t, Reflex> reflex;
    std::vector<int> reflexCount(nV, 0);
    Ring R;
    for (uint64_t key : featKeys)
    {
        const int a = int(key >> 32), b = int(key & 0xffffffffu);
        auto [i, j] = edgeRange(key);
        buildRing(i, j, a, b, R);
        const Vec3 e = unit(tm.pts[b] - tm.pts[a]);
        std::vector<double> cum(1, 0.0);
        for (size_t k = 0; k < R.tets.size(); ++k)
        {
            Vec3 u = tm.pts[R.nodes[k]] - tm.pts[a], w = tm.pts[R.nodes[k + 1]] - tm.pts[a];
            u = unit(u - dot(u, e) * e), w = unit(w - dot(w, e) * e);
            cum.push_back(cum.back() + std::acos(std::max(-1.0, std::min(1.0, dot(u, w)))) * 180.0 / M_PI);
        }
        const double total = cum.back();
        out.featAngle[a] = std::max(out.featAngle[a], total);
        out.featAngle[b] = std::max(out.featAngle[b], total);
        if (total > splitAngleDeg && R.tets.size() >= 2)
        {
            Reflex rx;
            rx.tets = R.tets;
            rx.nodes = R.nodes;
            rx.cum = cum;
            reflex[key] = rx;
            reflexCount[a]++, reflexCount[b]++;
        }
    }
    // split position of every reflex ring: the tet face nearest the bisector whose far vertex is
    // neither on a reflex edge itself nor joined to the edge ends by a boundary edge
    for (auto& [key, rx] : reflex)
    {
        const int a = int(key >> 32), b = int(key & 0xffffffffu);
        const double half = rx.cum.back() / 2;
        rx.k = 0;
        for (int k = 1; k < int(rx.tets.size()); ++k)
        {
            const int x = rx.nodes[k];
            if (reflexCount[x] != 0 || bedges.count(edgeKey(a, x)) || bedges.count(edgeKey(b, x))) continue;
            if (rx.k == 0 || std::abs(rx.cum[k] - half) < std::abs(rx.cum[rx.k] - half)) rx.k = k;
        }
        rx.fin = rx.k > 0 ? rx.nodes[rx.k] : -1;
    }

    // ---- ends of reflex edge chains (e.g. a vane edge running into an end wall): continue the
    //      split across the wall by promoting one wall edge near the bisector to a feature edge
    std::vector<std::vector<uint64_t>> reflexAt(nV);
    for (uint64_t key : featKeys)
        if (reflex.count(key)) reflexAt[int(key >> 32)].push_back(key), reflexAt[int(key & 0xffffffffu)].push_back(key);
    {
        std::vector<std::vector<int>> bNbr(nV);
        for (int c = 0; c < nV; ++c)
            if (reflexAt[c].size() == 1) bNbr[c].reserve(8);
        for (int kb = 0; kb < int(bedges.e.size()); ++kb)
        {
            const uint64_t key = beKey(kb);
            int p = int(key >> 32), q = int(key & 0xffffffffu);
            if (reflexAt[p].size() == 1 && reflexCount[p] == 1) bNbr[p].push_back(q);
            if (reflexAt[q].size() == 1 && reflexCount[q] == 1) bNbr[q].push_back(p);
        }
        std::vector<uint64_t> added;
        // (v33.9) periodic patches: the wall edge below is chosen from the tets around c (ring angles, bisector), and the
        // core tets are not periodic - the two sides of a periodic pair would promote different edges, and the midpoint
        // of the promoted edge (a boundary point) would have no image on the other side ("do not match ... already
        // taken").  A chain end on a periodic patch is left as it is (no promoted edge on either side), and a periodic
        // vertex is never the far end of a promoted edge.  PM_TEST_HOOKS=1 + PM_PERIODIC_CHAIN_END=1: old promotion.
        const std::vector<char>* perChain = perVertex;
        if (perChain && std::getenv("PM_TEST_HOOKS"))
            if (const char* e = std::getenv("PM_PERIODIC_CHAIN_END"); e && std::atoi(e) == 1) perChain = nullptr;
        auto onPerChain = [&](int v) { return perChain && size_t(v) < perChain->size() && (*perChain)[size_t(v)]; };
        for (int c = 0; c < nV; ++c)
        {
            if (reflexAt[c].size() != 1 || reflexCount[c] != 1) continue;
            if (onPerChain(c))
            {
                ++out.nPerChainSkip;
                continue;
            }
            const uint64_t kr = reflexAt[c][0];
            Reflex& rr = reflex[kr];
            const int a = int(kr >> 32) == c ? int(kr & 0xffffffffu) : int(kr >> 32);
            if (reflexAt[a].size() != 2 && reflexCount[a] != 2) continue; // single-segment chain
            // preferred: a tet face of the reflex ring that ends on a plain wall edge at c
            int best = -1, bestK = 0;
            const double half = rr.cum.back() / 2;
            for (int k = 1; k < int(rr.tets.size()); ++k)
            {
                const int w = rr.nodes[k];
                const BEdge* be = bedges.find(edgeKey(c, w));
                if (!be || be->feature || wallFixed(*be) || reflexCount[w] != 0 || bedges.count(edgeKey(a, w)) || onPerChain(w)) continue;
                if (bestK == 0 || std::abs(rr.cum[k] - half) < std::abs(rr.cum[bestK] - half)) bestK = k, best = w;
            }
            if (best >= 0) rr.k = bestK, rr.fin = best;
            else
            {
                if (rr.fin < 0) continue;
                const Vec3 e = unit(tm.pts[a] - tm.pts[c]);
                Vec3 db = tm.pts[rr.fin] - tm.pts[c];
                db = unit(db - dot(db, e) * e); // bisector direction of the fluid angle
                double bestDot = 0.5;
                std::sort(bNbr[c].begin(), bNbr[c].end());
                for (int w : bNbr[c])
                {
                    const BEdge& be = bedges.at(edgeKey(c, w));
                    if (be.feature || wallFixed(be) || reflexCount[w] != 0 || onPerChain(w)) continue;
                    double d = dot(unit(tm.pts[w] - tm.pts[c]), db);
                    if (d > bestDot) bestDot = d, best = w;
                }
                if (best < 0) continue;
            }
            const uint64_t kw = edgeKey(c, best);
            auto [i, j] = edgeRange(kw);
            buildRing(i, j, int(kw >> 32), int(kw & 0xffffffffu), R);
            if (R.tets.size() < 2) continue;
            // split position of the wall-edge ring: the triangle shared with the reflex edge if its
            // fin already ends on this wall vertex, otherwise the middle of the ring
            Reflex rx;
            rx.tets = R.tets;
            const int nR = int(R.tets.size());
            rx.k = -1;
            if (reflex[kr].fin == best)
            {
                for (int k = 1; k < nR; ++k)
                    if (R.nodes[k] == a) rx.k = k;
            }
            else
                for (int k = 1; k < nR; ++k)
                    if (R.nodes[k] != a && (rx.k < 0 || std::abs(2 * k - nR) < std::abs(2 * rx.k - nR))) rx.k = k;
            if (rx.k < 0) continue;
            rx.fin = R.nodes[rx.k];
            reflex[kw] = rx;
            reflexAt[c].push_back(kw);
            bedges.at(kw).feature = true;
            added.push_back(kw);
        }
        featKeys.insert(featKeys.end(), added.begin(), added.end());
        std::sort(featKeys.begin(), featKeys.end());
    }
    out.nFeatureEdges = int(featKeys.size());
    std::vector<int> featCount(nV, 0), vertexPt(nV, -1);
    for (uint64_t key : featKeys)
    {
        int a = int(key >> 32), b = int(key & 0xffffffffu);
        Vec3 m = 0.5 * (tm.pts[a] + tm.pts[b]), q = m;
        auto ec = tm.edgeCurve.find(key);
        const bool onCurve = ec != tm.edgeCurve.end();
        // (A1, periodic + interface) an edge of a region interface that is on no CAD curve (the first core edge above a layer
        // column on the periodic / interface edge: its lower node is the lifted column top) keeps the plain midpoint: the
        // surface it would be projected on is the one of whichever triangle comes first, and the two regions list them in
        // different orders (measured: parcali_sektor cut at x = 20, 2 of 210 interface points; default path unchanged)
        const bool ifaceFree = !onCurve && !g_ifacePatch.empty() &&
                               (ifaceTriPatch(btris[bedges.at(key).tri[0]].patch) || ifaceTriPatch(btris[bedges.at(key).tri[1]].patch));
        if (reuseX) m = guard->X.at(X.size());
        else if (ifaceFree) {}
        else if (project && project(onCurve ? 1 : 2, onCurve ? ec->second : btris[bedges.at(key).tri[0]].surf, q) &&
                 mag(q - m) < 0.25 * mag(tm.pts[a] - tm.pts[b]))
            m = q;
        bedges.at(key).mid = nT + int(X.size());
        X.push_back(m);
        featCount[a]++, featCount[b]++;
    }
    for (int v = 0; v < nV; ++v)
        if (featCount[v] >= 2) vertexPt[v] = nT + int(X.size()), X.push_back(tm.pts[v]);
    if (guard && !guard->haveX && !reflex.empty()) guard->X = X, guard->nProjected = out.nProjected, guard->haveX = true;
    if (reuseX && X.size() != guard->X.size()) throw std::runtime_error("internal error: dual rebuild with other boundary points");
    out.nTet = nT;
    out.btri.resize(nB);
    for (int i = 0; i < nB; ++i) out.btri[i] = {btris[i].v[0], btris[i].v[1], btris[i].v[2]};
    for (uint64_t key : featKeys) out.featMid.push_back({key, bedges.at(key).mid});
    out.vertexPt = vertexPt;

    // cell of every tet corner: the corner's vertex, except the corners of the split vertices in the second group of
    // tets (sparse: (tet, corner, new cell) of those only, sorted by tet below; a full copy of the tets before)
    std::vector<std::array<int, 3>> cellOver;
    std::unordered_map<Tri, int, TriHash> cutPt;        // tet faces carrying a split -> extra dual point
    std::vector<char> splitV(size_t(nV), 0);            // tet vertex split in two cells: every cutPt triangle holds one
    RawFaces splitFaces;                                // the split faces (raw list positions 0 .. nSplit-1)
    out.cellVertex.resize(nV);
    for (int v = 0; v < nV; ++v) out.cellVertex[v] = v;
    if (reflex.empty()) P.reserve(P.size() + X.size()), P.insert(P.end(), X.begin(), X.end()), std::vector<Vec3>().swap(X);
    if (!reflex.empty())
    {
        // the tet vertices on two reflex edges (ascending) and their tets (ascending), as CSR for these only
        std::vector<int> cand, slot(size_t(nV), -1);
        for (int a = 0; a < nV; ++a)
            if (reflexAt[a].size() == 2 && vertexPt[a] >= 0) slot[size_t(a)] = int(cand.size()), cand.push_back(a);
        const int nCand = int(cand.size());
        std::vector<int> vStart(size_t(nCand) + 1, 0), vTet;
        for (auto& t : tm.tets)
            for (int v : t)
                if (slot[size_t(v)] >= 0) vStart[size_t(slot[size_t(v)]) + 1]++;
        for (int c = 0; c < nCand; ++c) vStart[size_t(c) + 1] += vStart[size_t(c)];
        vTet.resize(size_t(vStart[size_t(nCand)]));
        {
            std::vector<int> fill(vStart.begin(), vStart.end() - 1);
            for (int t = 0; t < nT; ++t)
                for (int v : tm.tets[t])
                    if (slot[size_t(v)] >= 0) vTet[size_t(fill[size_t(slot[size_t(v)])]++)] = t;
        }
        std::vector<int>().swap(slot);
        // The cut of every candidate (fan through its link, flood of its tets) depends on the data above only: in
        // parallel; the accepted splits are then applied in vertex order (cell numbers, cut points, faces).
        struct Cut
        {
            bool ok = false;
            std::vector<int> ts; // tets around the vertex
            std::vector<char> g1; // tet in the first group
            std::vector<Tri> fan;
        };
        std::vector<Cut> cuts(static_cast<size_t>(nCand));
        std::vector<std::exception_ptr> cutErr(static_cast<size_t>(nCand));
        auto decide = [&](int ci, Cut& C) -> bool {
            const int a = cand[size_t(ci)];
            const uint64_t kp = reflexAt[a][0], km = reflexAt[a][1];
            if (perVertex && size_t(a) < perVertex->size() && (*perVertex)[size_t(a)]) return false; // (v33.9) periodic vertex: no split (both sides alike)
            if (guard && !guard->refuse.empty() && guard->refuse[size_t(a)]) return false; // degenerate piece (DualGuard)
            if (reflex.at(kp).fin < 0 || reflex.at(km).fin < 0) return false;
            auto otherEnd = [&](uint64_t key) { return int(key >> 32) == a ? int(key & 0xffffffffu) : int(key >> 32); };
            const int ap = otherEnd(kp), am = otherEnd(km), xp = reflex.at(kp).fin, xm = reflex.at(km).fin;
            std::vector<int>& ts = C.ts;
            ts.assign(vTet.begin() + vStart[ci], vTet.begin() + vStart[ci + 1]);
            // link of a: triangles (a,p,q) with the number of tets using them
            std::map<std::pair<int, int>, int> triCount;
            for (int t : ts)
            {
                int o[3], q = 0;
                for (int v : tm.tets[t])
                    if (v != a) o[q++] = v;
                for (int e2 = 0; e2 < 3; ++e2) triCount[std::minmax(o[e2], o[(e2 + 1) % 3])]++;
            }
            auto allowed = [&](int p) {
                return p != ap && p != am && reflexCount[p] == 0 && !bedges.count(edgeKey(a, p));
            };
            auto internal = [&](int p, int q) {
                auto it = triCount.find(std::minmax(p, q));
                return it != triCount.end() && it->second == 2;
            };
            std::vector<Tri>& fan = C.fan;
            if (xp == am && xm == ap) // both rim edges share one fin triangle
            {
                if (!internal(ap, am)) return false;
                fan.push_back(sortedTri(a, ap, am));
            }
            else
            {
                if (!allowed(xp) || !allowed(xm) || !internal(ap, xp) || !internal(am, xm)) return false;
                // path xp -> xm through the link, kept close to the bisector plane (smooth cut surface)
                Vec3 eAx = unit(unit(tm.pts[ap] - tm.pts[a]) - unit(tm.pts[am] - tm.pts[a]));
                Vec3 dB = unit(tm.pts[xp] - tm.pts[a]) + unit(tm.pts[xm] - tm.pts[a]);
                Vec3 nPl = unit(cross(eAx, dB));
                auto dev = [&](int p) { return std::abs(dot(unit(tm.pts[p] - tm.pts[a]), nPl)); };
                std::map<int, int> prev;
                std::map<int, double> cost;
                std::set<std::pair<double, int>> open{{0.0, xp}};
                cost[xp] = 0, prev[xp] = -1;
                while (!open.empty())
                {
                    auto [cu, u] = *open.begin();
                    open.erase(open.begin());
                    if (u == xm) break;
                    if (cu > cost[u]) continue;
                    for (auto& [pq, cnt] : triCount)
                    {
                        if (cnt != 2 || (pq.first != u && pq.second != u)) continue;
                        int nb = pq.first == u ? pq.second : pq.first;
                        if (!allowed(nb)) continue;
                        double cn = cu + 0.2 + dev(nb);
                        if (!cost.count(nb) || cn < cost[nb]) cost[nb] = cn, prev[nb] = u, open.insert({cn, nb});
                    }
                }
                if (!prev.count(xm)) return false;
                std::vector<int> path;
                for (int p = xm; p != -1; p = prev[p]) path.push_back(p);
                std::reverse(path.begin(), path.end()); // xp ... xm
                fan.push_back(sortedTri(a, ap, xp));
                for (size_t h = 0; h + 1 < path.size(); ++h) fan.push_back(sortedTri(a, path[h], path[h + 1]));
                fan.push_back(sortedTri(a, xm, am));
            }
            // flood the tets around a without crossing the fan
            std::vector<char>& g1 = C.g1;
            g1.assign(ts.size(), 0);
            auto local = [&](int t) { return int(std::find(ts.begin(), ts.end(), t) - ts.begin()); };
            const Reflex &rp = reflex.at(kp), &rm = reflex.at(km);
            std::vector<int> stack{local(rp.tets[0])};
            g1[stack[0]] = 1;
            while (!stack.empty())
            {
                int u = stack.back();
                stack.pop_back();
                for (size_t w = 0; w < ts.size(); ++w)
                {
                    if (g1[w]) continue;
                    int sh[3], ns = 0;
                    for (int v : tm.tets[ts[u]])
                        if (v != a)
                            for (int v2 : tm.tets[ts[w]])
                                if (v == v2 && ns < 3) sh[ns++] = v;
                    if (ns != 2) continue;
                    if (std::find(fan.begin(), fan.end(), sortedTri(a, sh[0], sh[1])) != fan.end()) continue;
                    g1[w] = 1;
                    stack.push_back(int(w));
                }
            }
            auto consistent = [&](const Reflex& rx) { // each side of the ring split lies in one group
                for (size_t h = 0; h < rx.tets.size(); ++h)
                    if (g1[local(rx.tets[h])] != g1[local(rx.tets[int(h) < rx.k ? 0 : rx.k])]) return false;
                return g1[local(rx.tets[0])] != g1[local(rx.tets[rx.k])];
            };
            if (!consistent(rp) || !consistent(rm)) return false;
            return true;
        };
        {
            ParScope ps(nCand, 64);
#pragma omp parallel for num_threads(ompThreadsFor(nCand, 64)) schedule(dynamic, 4)
            for (int ci = 0; ci < nCand; ++ci)
            try
            {
                Cut& C = cuts[size_t(ci)];
                C.ok = decide(ci, C);
                if (!C.ok) C = Cut();
            }
            catch (...)
            {
                cutErr[size_t(ci)] = std::current_exception();
            }
        }
        {
            // the points of the splits: at most one per fan triangle of an accepted cut
            size_t nFan = 0;
            for (int ci = 0; ci < nCand; ++ci)
                if (!cutErr[size_t(ci)] && cuts[size_t(ci)].ok) nFan += cuts[size_t(ci)].fan.size();
            P.reserve(P.size() + X.size() + nFan), P.insert(P.end(), X.begin(), X.end()), std::vector<Vec3>().swap(X);
        }
        for (int ci = 0; ci < nCand; ++ci)
        {
            if (cutErr[size_t(ci)]) std::rethrow_exception(cutErr[size_t(ci)]);
            if (!cuts[size_t(ci)].ok) continue;
            const int a = cand[size_t(ci)];
            const uint64_t kp = reflexAt[a][0], km = reflexAt[a][1];
            const std::vector<int>& ts = cuts[size_t(ci)].ts;
            const std::vector<char>& g1 = cuts[size_t(ci)].g1;
            const std::vector<Tri>& fan = cuts[size_t(ci)].fan;
            // accept the split
            const int newCell = out.nCells++;
            out.cellVertex.push_back(a);
            splitV[size_t(a)] = 1;
            DualOut::Split split;
            for (size_t w = 0; w < ts.size(); ++w)
            {
                if (g1[w]) split.t1.push_back(ts[w]);
                else
                {
                    split.t2.push_back(ts[w]);
                    for (int k = 0; k < 4; ++k)
                        if (tm.tets[ts[w]][k] == a) cellOver.push_back({ts[w], k, newCell});
                }
            }
            RawFace sf{{vertexPt[a], bedges.at(kp).mid}, a, newCell, -1};
            for (auto& tri : fan)
            {
                auto it = cutPt.find(tri);
                if (it == cutPt.end())
                {
                    it = cutPt.emplace(tri, int(P.size())).first;
                    P.push_back((1.0 / 3.0) * (tm.pts[tri[0]] + tm.pts[tri[1]] + tm.pts[tri[2]]));
                }
                sf.v.push_back(it->second);
            }
            sf.v.push_back(bedges.at(km).mid);
            // Orientation (first group -> new cell) from the tets, not from geometry: the polygon runs around a like the
            // first fan triangle (a, ap, xp), whose normal points into the first group when the group's tet on it is
            // (a, ap, xp, d) in positive order.  The area vector against the mean dual points of the two groups fails for
            // two pieces that lie side by side (cells of the half aircraft at the symmetry plane: a reversed face, both
            // cells open).
            {
                const int ap = int(kp >> 32) == a ? int(kp & 0xffffffffu) : int(kp >> 32), xp = reflex.at(kp).fin;
                bool found = false, intoFirst = false;
                for (int t : split.t1)
                {
                    const auto& q = tm.tets[size_t(t)];
                    int d = -1, n = 0;
                    for (int v : q)
                        if (v == a || v == ap || v == xp) n++;
                        else d = v;
                    if (n == 3) found = true, intoFirst = evenPermutation(q, {a, ap, xp, d});
                }
                if (!found) throw std::runtime_error("internal error: split face without a tet of the first group on it");
                if (intoFirst) std::reverse(sf.v.begin(), sf.v.end());
            }
            split.face = int(splitFaces.size());
            out.splits.push_back(std::move(split));
            splitFaces.push_back(sf);
            out.nSplit++;
            cuts[size_t(ci)] = Cut(); // memory
        }
    }

    // ---- internal faces: one (or, across a split, two) per tet edge
    pmk.mark("refleks kenarlar + bolme");
    std::sort(cellOver.begin(), cellOver.end());
    auto cornerCell = [&](int t, int v) {
        for (int k = 0; k < 4; ++k)
            if (tm.tets[t][k] == v)
            {
                if (!splitV[size_t(v)]) return v;
                auto it = std::lower_bound(cellOver.begin(), cellOver.end(), std::array<int, 3>{t, k, -1});
                return it != cellOver.end() && (*it)[0] == t && (*it)[1] == k ? (*it)[2] : v;
            }
        return -1;
    };
    // The faces of edge (a, b) (rows i..j of eList) in the order the serial loop emitted them: sink(nodes, c0, c1) per
    // face (nodes already oriented from c0 to c1).  R, links, trans, poly, p2: the caller's (per-thread) buffers.
    auto edgeFaces = [&](size_t i, size_t j, int a, int b, Ring& R, std::vector<Link>& links, std::vector<int>& trans, std::vector<int>& poly,
                         std::vector<int>& p2, auto&& sink) {
        const uint64_t key = edgeKey(a, b);
        buildRingL(i, j, a, b, R, links);
        const int n = int(R.tets.size());
        const bool abSplit = splitV[size_t(a)] || splitV[size_t(b)];
        auto cutAt = [&](int k) -> int { // extra point on the triangle between tets k-1 and k
            // every cut triangle holds a split vertex: no lookup otherwise
            if (cutPt.empty() || !(abSplit || splitV[size_t(R.nodes[k])])) return -1;
            auto it = cutPt.find(sortedTri(a, b, R.nodes[k]));
            return it == cutPt.end() ? -1 : it->second;
        };
        auto pairOf = [&](int k) { return std::make_pair(cornerCell(R.tets[k], a), cornerCell(R.tets[k], b)); };
        auto emit = [&](std::vector<int>& pl, std::pair<int, int> cells) {
            if (!R.ccw) std::reverse(pl.begin(), pl.end());
            sink(pl, cells.first, cells.second);
        };
        trans.clear(); // ring positions k where the cell pair changes between tets k-1 and k
        for (int k = 1; k < n; ++k)
            if (pairOf(k) != pairOf(k - 1)) trans.push_back(k);
        if (!R.boundary && n > 1 && pairOf(0) != pairOf(n - 1)) trans.push_back(0);
        if (R.boundary)
        {
            const BEdge& be = bedges.at(key);
            auto triOf = [&](int x) { // boundary triangle (a, b, x)
                if (x != be.opp[0] && x != be.opp[1]) throw std::out_of_range("_Map_base::at");
                return x == be.opp[0] ? be.tri[0] : be.tri[1];
            };
            const int cA = nT + triOf(R.nodes[0]), cB = nT + triOf(R.nodes[n]);
            if (trans.empty())
            {
                poly.assign(1, cA);
                for (int k = 0; k < n; ++k)
                {
                    if (k > 0 && cutAt(k) >= 0) poly.push_back(cutAt(k));
                    poly.push_back(R.tets[k]);
                }
                poly.push_back(cB);
                if (be.feature) poly.push_back(be.mid);
                emit(poly, pairOf(0));
            }
            else
            {
                if (trans.size() != 1 || !be.feature || cutAt(trans[0]) < 0)
                    throw std::runtime_error("internal error: inconsistent cell split at a boundary edge");
                const int ks = trans[0], X = cutAt(ks);
                std::vector<int>& p1 = poly;
                p1.assign(1, cA), p2.assign(1, X);
                for (int k = 0; k < ks; ++k)
                {
                    if (k > 0 && cutAt(k) >= 0) p1.push_back(cutAt(k));
                    p1.push_back(R.tets[k]);
                }
                p1.push_back(X), p1.push_back(be.mid);
                for (int k = ks; k < n; ++k)
                {
                    if (k > ks && cutAt(k) >= 0) p2.push_back(cutAt(k));
                    p2.push_back(R.tets[k]);
                }
                p2.push_back(cB), p2.push_back(be.mid);
                emit(p1, pairOf(0));
                emit(p2, pairOf(ks));
            }
        }
        else if (trans.empty())
        {
            poly.clear();
            for (int k = 0; k < n; ++k)
            {
                if (cutAt(k) >= 0) poly.push_back(cutAt(k));
                poly.push_back(R.tets[k]);
            }
            emit(poly, pairOf(0));
        }
        else
        {
            if (trans.size() != 2 || cutAt(trans[0]) < 0 || cutAt(trans[1]) < 0)
                throw std::runtime_error("internal error: inconsistent cell split at an internal edge");
            for (int s2 = 0; s2 < 2; ++s2)
            {
                const int k0 = trans[s2], k1 = trans[1 - s2];
                poly.assign(1, cutAt(k0));
                for (int k = k0;; k = (k + 1) % n)
                {
                    if (k != k0 && cutAt(k) >= 0) poly.push_back(cutAt(k));
                    poly.push_back(R.tets[k]);
                    if ((k + 1) % n == k1) break;
                }
                poly.push_back(cutAt(k1));
                emit(poly, pairOf(k0));
            }
        }
    };
    // A plain edge: no split vertex at a, b or any tet of its ring.  Its one face has the cells (a, b) - already the
    // final (owner, neighbour) order - and n tet points (+ 2 triangle centres and the feature midpoint at a boundary
    // edge); its size is known without the ring.  Every other ("complex") edge is built in the count pass.
    const bool anySplit = out.nSplit > 0;
    auto plainEdge = [&](size_t i, size_t j, int a, int b) {
        if (!anySplit) return true;
        if (splitV[size_t(a)] || splitV[size_t(b)]) return false;
        for (size_t k = i; k < j; ++k)
            for (int v : tm.tets[size_t((eList[k] - eId) / 6)])
                if (splitV[size_t(v)]) return false;
        return true;
    };
    auto plainSize = [&](int n, int a, int b) {
        const BEdge* be = bedges.find(edgeKey(a, b));
        return be ? n + 2 + (be->feature ? 1 : 0) : n;
    };
    // The internal faces are written straight into the final mesh order (count -> prefix sums -> fill; no chunk lists
    // copied together, no pair list, no sort).  assemble() ordered them by (lower cell, higher cell, list index); the
    // keys are unique (one face per tet edge and cell pair) and the faces of plain edges are emitted in ascending
    // (a, b) = (owner, neighbour) order.  Faces with a split cell (cell >= nV: higher cell >= nV) - the split faces
    // and the faces of complex edges with such a cell - form the small list S, sorted by its keys: in the final order
    // they follow the faces (a, *) with a = their lower cell, after all rows those with a lower cell >= nV.
    const int nEdges = int(std::min<int64_t>(nEdges64, 0x7fffffff)), nChunk = nEdges / 2048 + 1;
    const std::vector<int> edgeRb = rowChunks(eStart, nV, nChunk); // rows of the chunks: about equal numbers of tet edges
    struct ChunkCount
    {
        int64_t nMain = 0, nMainNodes = 0; // faces with both cells < nV (all of the chunk's faces without splits)
        int nRaw = 0;                      // all faces (the raw list position of the chunk's faces)
        RawFaces cx;                       // faces of the complex edges in emission order
        std::vector<int> cxLocal;          // their position among the chunk's faces
        std::vector<unsigned char> cxN;    // faces of every complex edge (1 or 2), in edge order
        size_t errEdge = SIZE_MAX;         // eList position of the first failing edge
    };
    std::vector<ChunkCount> cc(static_cast<size_t>(nChunk));
    std::vector<std::exception_ptr> chunkErr(static_cast<size_t>(nChunk));
    const int nThE = ompThreadsFor(nEdges, 20000);
    std::unique_ptr<ParScope> psFaces(new ParScope(nEdges, 20000));
#pragma omp parallel num_threads(nThE)
    {
        Ring R;
        std::vector<Link> links;
        std::vector<int> trans, poly, p2; // per-thread buffers (no allocation per face)
#pragma omp for schedule(dynamic, 1)
        for (int ch = 0; ch < nChunk; ++ch)
        {
            ChunkCount& C = cc[size_t(ch)];
            size_t at = 0;
            try
            {
                for (int a = edgeRb[size_t(ch)]; a < edgeRb[size_t(ch) + 1]; ++a)
                    for (size_t i = size_t(eStart[size_t(a)] - ePos), j = i, rowEnd = size_t(eStart[size_t(a) + 1] - ePos); i < rowEnd; i = j)
                    {
                        const int b = eOther(i);
                        for (j = i + 1; j < rowEnd && eOther(j) == b; ++j) {}
                        at = i;
                        if (plainEdge(i, j, a, b))
                        {
                            C.nMain++, C.nMainNodes += plainSize(int(j - i), a, b), C.nRaw++;
                            continue;
                        }
                        int ne = 0;
                        edgeFaces(i, j, a, b, R, links, trans, poly, p2, [&](const std::vector<int>& pl, int c0, int c1) {
                            C.cx.push_back(pl, c0, c1, -1), C.cxLocal.push_back(C.nRaw++), ++ne;
                            if (c0 < nV && c1 < nV) C.nMain++, C.nMainNodes += int64_t(pl.size());
                        });
                        C.cxN.push_back((unsigned char)ne);
                    }
            }
            catch (...)
            {
                chunkErr[size_t(ch)] = std::current_exception(), C.errEdge = at;
            }
        }
    }
    psFaces.reset();
    for (int ch = 0; ch < nChunk; ++ch)
        if (chunkErr[size_t(ch)])
        {
            // the first error in edge order: a plain edge before the failing complex edge may fail too (its ring is only
            // built in the fill pass) - built here, serially, up to that edge
            Ring R;
            std::vector<Link> links;
            std::vector<int> trans, poly, p2;
            for (int c = 0; c <= ch; ++c)
                for (int a = edgeRb[size_t(c)]; a < edgeRb[size_t(c) + 1]; ++a)
                    for (size_t i = size_t(eStart[size_t(a)] - ePos), j = i, rowEnd = size_t(eStart[size_t(a) + 1] - ePos); i < rowEnd; i = j)
                    {
                        const int b = eOther(i);
                        for (j = i + 1; j < rowEnd && eOther(j) == b; ++j) {}
                        if (c == ch && i >= cc[size_t(c)].errEdge) std::rethrow_exception(chunkErr[size_t(ch)]);
                        if (plainEdge(i, j, a, b)) edgeFaces(i, j, a, b, R, links, trans, poly, p2, [](const std::vector<int>&, int, int) {});
                    }
            std::rethrow_exception(chunkErr[size_t(ch)]);
        }
    // S: the split faces (raw positions 0 .. nSplit-1) and the complex-edge faces with a split cell, sorted by key
    struct SFace
    {
        uint64_t key; // (lower cell, higher cell): unique
        int chunk;    // -1: split face (out.splits order), else the chunk of cx
        int idx;      // index in its list
        int raw;      // position in the raw list (diagnostics)
        bool operator<(const SFace& o) const { return key < o.key; }
    };
    std::vector<SFace> S;
    auto keyOf = [](int c0, int c1) { return uint64_t(uint32_t(std::min(c0, c1))) << 32 | uint32_t(std::max(c0, c1)); };
    for (int k = 0; k < int(splitFaces.size()); ++k) S.push_back({keyOf(splitFaces.c0[size_t(k)], splitFaces.c1[size_t(k)]), -1, k, k});
    std::vector<int> rawBase(size_t(nChunk) + 1, int(splitFaces.size())); // raw position of the first face of a chunk
    for (int ch = 0; ch < nChunk; ++ch)
    {
        const ChunkCount& C = cc[size_t(ch)];
        if (int64_t(rawBase[size_t(ch)]) + C.nRaw > 0x7fffffff) throw std::length_error("too many faces"); // the raw list positions are int
        rawBase[size_t(ch) + 1] = rawBase[size_t(ch)] + C.nRaw;
        for (int k = 0; k < int(C.cx.size()); ++k)
            if (C.cx.c0[size_t(k)] >= nV || C.cx.c1[size_t(k)] >= nV)
                S.push_back({keyOf(C.cx.c0[size_t(k)], C.cx.c1[size_t(k)]), ch, k, rawBase[size_t(ch)] + C.cxLocal[size_t(k)]});
    }
    std::sort(S.begin(), S.end());
    auto sFace = [&](const SFace& s) { return s.chunk < 0 ? splitFaces[size_t(s.idx)] : cc[size_t(s.chunk)].cx[size_t(s.idx)]; };
    // final positions: chunk ch = its main faces and the S faces whose lower cell is in its rows; then S with lower cell >= nV
    std::vector<size_t> sB(size_t(nChunk) + 2, 0); // S range of every chunk (rows edgeRb[ch] .. edgeRb[ch+1]-1), then the tail
    for (int ch = 0; ch <= nChunk; ++ch)
    {
        const uint64_t lim = uint64_t(uint32_t(ch < nChunk ? edgeRb[size_t(ch) + 1] : nV)) << 32;
        sB[size_t(ch) + 1] = size_t(std::lower_bound(S.begin(), S.end(), SFace{lim, 0, 0, 0}) - S.begin());
    }
    sB[size_t(nChunk) + 1] = S.size();
    std::vector<int64_t> fOff(size_t(nChunk) + 2, 0), nOff(size_t(nChunk) + 2, 0);
    for (int ch = 0; ch <= nChunk; ++ch)
    {
        int64_t sf = 0, sn = 0;
        for (size_t k = sB[size_t(ch)]; k < sB[size_t(ch) + 1]; ++k) sf++, sn += int64_t(sFace(S[k]).v.size());
        const int64_t mf = ch < nChunk ? cc[size_t(ch)].nMain : 0, mn = ch < nChunk ? cc[size_t(ch)].nMainNodes : 0;
        fOff[size_t(ch) + 1] = fOff[size_t(ch)] + mf + sf, nOff[size_t(ch) + 1] = nOff[size_t(ch)] + mn + sn;
    }
    const int64_t nIn64 = fOff[size_t(nChunk) + 1], nInNodes = nOff[size_t(nChunk) + 1];
    if (nIn64 > 0x7fffffff) throw std::length_error("too many faces");
    const int nIn = int(nIn64);
    // boundary faces: fans of boundary triangles around every vertex (counted below; the internal part is filled first)
    std::vector<int64_t>& mStart = out.mesh.fStart;
    std::vector<int>& mNodes = out.mesh.fNodes;
    std::vector<int>& owner = out.mesh.owner;
    std::vector<int>& neigh = out.mesh.neigh;
    const int nSplitFaces = int(splitFaces.size());
    const int nRawIn = rawBase[size_t(nChunk)];
    std::vector<int>* rawMap = keepRawMap ? &out.rawMap : nullptr; // raw list position -> final face (-1 - f: reversed)
    if (rawMap) rawMap->assign(size_t(nRawIn), -1);
    mStart.assign(size_t(nIn) + 1, 0);
    mNodes.resize(size_t(nInNodes));
    owner.resize(size_t(nIn)), neigh.resize(size_t(nIn));
    std::vector<int> splitFinal(static_cast<size_t>(nSplitFaces), -1);
    std::vector<std::exception_ptr> fillErr(size_t(nChunk) + 1);
    psFaces.reset(new ParScope(nEdges, 20000));
#pragma omp parallel num_threads(nThE)
    {
        Ring R;
        std::vector<Link> links;
        std::vector<int> trans, poly, p2;
#pragma omp for schedule(dynamic, 1)
        for (int ch = 0; ch <= nChunk; ++ch)
        try
        {
            int64_t f = fOff[size_t(ch)], nd = nOff[size_t(ch)];
            auto put = [&](FaceView v, int c0, int c1, bool rev) { // next face of the final order
                int* o = mNodes.data() + nd;
                if (rev) std::reverse_copy(v.begin(), v.end(), o);
                else std::copy(v.begin(), v.end(), o);
                nd += int64_t(v.size()), mStart[size_t(f) + 1] = nd, owner[size_t(f)] = c0, neigh[size_t(f)] = c1, ++f;
            };
            size_t sk = sB[size_t(ch)];
            auto putS = [&](size_t k) {
                const SFace& s = S[k];
                const RawFaces::Ref r = sFace(s);
                const bool sw = r.c0 > r.c1;
                if (s.chunk < 0) splitFinal[size_t(s.idx)] = int(f);
                if (rawMap) (*rawMap)[size_t(s.raw)] = sw ? -1 - int(f) : int(f);
                put(r.v, sw ? r.c1 : r.c0, sw ? r.c0 : r.c1, sw);
            };
            if (ch == nChunk) // S faces with a lower cell >= nV
            {
                for (; sk < sB[size_t(ch) + 1]; ++sk) putS(sk);
                continue;
            }
            const ChunkCount& C = cc[size_t(ch)];
            int cxNext = 0, cxEdge = 0, raw = rawBase[size_t(ch)];
            for (int a = edgeRb[size_t(ch)]; a < edgeRb[size_t(ch) + 1]; ++a)
            {
                for (size_t i = size_t(eStart[size_t(a)] - ePos), j = i, rowEnd = size_t(eStart[size_t(a) + 1] - ePos); i < rowEnd; i = j)
                {
                    const int b = eOther(i);
                    for (j = i + 1; j < rowEnd && eOther(j) == b; ++j) {}
                    if (plainEdge(i, j, a, b))
                    {
                        if (rawMap) (*rawMap)[size_t(raw)] = int(f);
                        ++raw;
                        edgeFaces(i, j, a, b, R, links, trans, poly, p2, [&](const std::vector<int>& pl, int c0, int c1) { put(pl, c0, c1, false); });
                        continue;
                    }
                    // a complex edge: its faces from the count pass (those with a split cell are placed from S); a face with
                    // both cells < nV has the cells (a, b): already the final orientation
                    for (int e = C.cxN[size_t(cxEdge++)]; e > 0; --e, ++cxNext, ++raw)
                    {
                        const RawFaces::Ref r = C.cx[size_t(cxNext)];
                        if (r.c0 >= nV || r.c1 >= nV) continue;
                        if (rawMap) (*rawMap)[size_t(raw)] = int(f);
                        put(r.v, r.c0, r.c1, false);
                    }
                }
                for (; sk < sB[size_t(ch) + 1] && int(S[sk].key >> 32) == a; ++sk) putS(sk);
            }
        }
        catch (...)
        {
            fillErr[size_t(ch)] = std::current_exception();
        }
    }
    psFaces.reset();
    for (auto& e : fillErr)
        if (e) std::rethrow_exception(e);
    std::vector<ChunkCount>().swap(cc);
    for (size_t k = 0; k < out.splits.size(); ++k) out.splits[k].face = splitFinal[size_t(out.splits[k].face)];
    splitFaces.release();

    // ---- boundary faces: fans of boundary triangles around every vertex
    pmk.mark("ic yuzler");
    // vertex -> boundary triangles (ascending) as CSR; the vertices are independent: in parallel, in chunks of
    // consecutive vertices whose faces are appended in vertex order afterwards (the first error in vertex order is
    // the one thrown)
    std::vector<int> vtStart(size_t(nV) + 1, 0), vtList(size_t(nB) * 3);
    for (int i = 0; i < nB; ++i)
        for (int v : btris[i].v) vtStart[size_t(v) + 1]++;
    for (int v = 0; v < nV; ++v) vtStart[size_t(v) + 1] += vtStart[size_t(v)];
    {
        std::vector<int> fill(vtStart.begin(), vtStart.end() - 1);
        for (int i = 0; i < nB; ++i)
            for (int v : btris[i].v) vtList[size_t(fill[size_t(v)]++)] = i;
    }
    const int nFanChunk = nB / 1024 + 1;
    const std::vector<int> fanRb = rowChunks(vtStart, nV, nFanChunk); // about equal numbers of boundary triangles
    std::vector<RawFaces> fanFaces(static_cast<size_t>(nFanChunk));
    std::vector<std::exception_ptr> fanErr(static_cast<size_t>(nFanChunk));
    {
        ParScope ps(nB, 20000);
#pragma omp parallel num_threads(ompThreadsFor(nB, 20000))
        {
            std::vector<char> visited; // per triangle of the vertex (position in its list)
            std::vector<int> cents;
            RawFace bf;
#pragma omp for schedule(dynamic, 1)
            for (int ch = 0; ch < nFanChunk; ++ch)
            try
            {
                RawFaces& faces = fanFaces[size_t(ch)];
                for (int v = fanRb[size_t(ch)]; v < fanRb[size_t(ch) + 1]; ++v)
                {
                    const int* tl = vtList.data() + vtStart[size_t(v)];
                    const int nTl = vtStart[size_t(v) + 1] - vtStart[size_t(v)];
                    if (!nTl) continue;
                    visited.assign(size_t(nTl), 0);
                    auto has = [&](int tri, int node) {
                        return btris[tri].v[0] == node || btris[tri].v[1] == node || btris[tri].v[2] == node;
                    };
                    auto other = [&](int tri, int node) {
                        for (int w : btris[tri].v)
                            if (w != v && w != node) return w;
                        return -1;
                    };
                    auto walk = [&](int li, int enter, bool open) {
                        int tri = tl[li];
                        cents.clear();
                        int node = enter, patch = btris[tri].patch;
                        // outward triangles are stored counter-clockwise: (v, enter, exit) cyclic => walk is CCW
                        int iv = btris[tri].v[0] == v ? 0 : btris[tri].v[1] == v ? 1 : 2;
                        const bool ccw = btris[tri].v[(iv + 1) % 3] == enter;
                        while (true)
                        {
                            visited[size_t(li)] = 1;
                            cents.push_back(nT + tri);
                            node = other(tri, node);
                            if (bedges.at(edgeKey(v, node)).feature) break;
                            int next = -1;
                            for (int l2 = 0; l2 < nTl; ++l2)
                                if (!visited[size_t(l2)] && has(tl[l2], node)) next = l2;
                            if (next < 0) break;
                            li = next, tri = tl[li];
                        }
                        bf.v.clear(), bf.c0 = cornerCell(btris[tri].tet, v), bf.c1 = -1, bf.patch = patch;
                        if (open)
                        {
                            if (node != enter) bf.v.push_back(vertexPt[v]);
                            bf.v.push_back(bedges.at(edgeKey(v, enter)).mid);
                            bf.v.insert(bf.v.end(), cents.begin(), cents.end());
                            if (node != enter) bf.v.push_back(bedges.at(edgeKey(v, node)).mid);
                        }
                        else bf.v = cents;
                        if (!ccw) std::reverse(bf.v.begin(), bf.v.end());
                        faces.push_back(bf);
                    };
                    for (int li = 0; li < nTl; ++li)
                        for (int w : btris[tl[li]].v)
                            if (w != v && !visited[size_t(li)] && bedges.at(edgeKey(v, w)).feature) walk(li, w, true);
                    for (int li = 0; li < nTl; ++li)
                        if (!visited[size_t(li)]) walk(li, btris[tl[li]].v[0] != v ? btris[tl[li]].v[0] : btris[tl[li]].v[1], false);
                }
            }
            catch (...)
            {
                fanErr[size_t(ch)] = std::current_exception();
            }
        }
    }
    for (int ch = 0; ch < nFanChunk; ++ch)
        if (fanErr[size_t(ch)]) std::rethrow_exception(fanErr[size_t(ch)]);
    // The boundary faces after the internal ones, by patch and within a patch in vertex (list) order - the stable
    // sort by patch of assemble(): per chunk and patch the number of faces, offsets in (patch, chunk) order, then
    // every chunk writes its faces to their slots (sizes, prefix sum, copy).
    {
        int nPatch = 0;
        for (const BTri& bt : btris) nPatch = std::max(nPatch, bt.patch + 1);
        std::vector<int64_t> pc(size_t(nFanChunk) * size_t(nPatch) + 1, 0); // [chunk][patch] -> first slot
        for (int ch = 0; ch < nFanChunk; ++ch)
            for (int p : fanFaces[size_t(ch)].patch) pc[size_t(ch) * size_t(nPatch) + size_t(p)]++;
        out.mesh.patchSize.assign(size_t(nPatch), 0);
        int64_t o = nIn;
        for (int p = 0; p < nPatch; ++p)
            for (int ch = 0; ch < nFanChunk; ++ch)
            {
                int64_t& c = pc[size_t(ch) * size_t(nPatch) + size_t(p)];
                out.mesh.patchSize[size_t(p)] += int(c);
                const int64_t n = c;
                c = o, o += n;
            }
        const int64_t nAll = o;
        if (nAll > 0x7fffffff) throw std::length_error("too many faces");
        std::vector<int> slot; // final face of every fan face, chunk after chunk
        std::vector<int64_t> fanFirst(size_t(nFanChunk) + 1, 0);
        for (int ch = 0; ch < nFanChunk; ++ch) fanFirst[size_t(ch) + 1] = fanFirst[size_t(ch)] + int64_t(fanFaces[size_t(ch)].size());
        slot.resize(size_t(fanFirst[size_t(nFanChunk)]));
        mStart.resize(size_t(nAll) + 1);
        owner.resize(size_t(nAll));
        for (int ch = 0; ch < nFanChunk; ++ch)
        {
            const RawFaces& F = fanFaces[size_t(ch)];
            for (size_t k = 0; k < F.size(); ++k)
            {
                const int f = int(pc[size_t(ch) * size_t(nPatch) + size_t(F.patch[k])]++);
                slot[size_t(fanFirst[size_t(ch)]) + k] = f;
                mStart[size_t(f) + 1] = F.v.faceSize(k); // size for now
            }
        }
        for (int64_t f = nIn; f < nAll; ++f) // prefix (boundary faces only: small)
        {
            mStart[size_t(f) + 1] += mStart[size_t(f)];
        }
        mNodes.resize(size_t(mStart[size_t(nAll)]));
        if (rawMap) rawMap->resize(size_t(nRawIn) + slot.size());
        ParScope ps(nB, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nB, 20000)) schedule(dynamic, 1)
        for (int ch = 0; ch < nFanChunk; ++ch)
        {
            RawFaces& F = fanFaces[size_t(ch)];
            for (size_t k = 0; k < F.size(); ++k)
            {
                const int f = slot[size_t(fanFirst[size_t(ch)]) + k];
                const FaceView v = F.v[k];
                std::copy(v.begin(), v.end(), mNodes.begin() + mStart[size_t(f)]);
                owner[size_t(f)] = F.c0[k];
                if (rawMap) (*rawMap)[size_t(nRawIn) + size_t(fanFirst[size_t(ch)]) + k] = f;
            }
            F.release();
        }
    }
    pmk.mark("sinir yuzleri");
    return out;
}

// The split vertices of a dual with a degenerate piece (DualGuard), ascending.  Reads the mesh only; serial (the same
// result for any thread count).  Volume of a piece: divergence sum over its faces (faceGeom, as CHECK).  The mesh:
// nCells cells, points pts, faces faceAt(f) (FaceView), owner / neigh; cells >= tet vertices are the split cells.
template <class FaceAt>
static std::vector<int> dualDegenerateSplitsOf(const TetMesh& tm, int nCells, const std::vector<Vec3>& pts, int nF, FaceAt faceAt,
                                               const std::vector<int>& owner, const std::vector<int>& neigh, const std::vector<int>& cellVertex,
                                               const std::vector<DualOut::Split>& splits)
{
    std::vector<int> bad;
    const int nV = int(tm.pts.size()), nIn = int(neigh.size());
    if (nCells <= nV) return bad;
    std::vector<int> slot(size_t(nCells), -1); // piece index: 2 (k - nV) + (0: the vertex's own cell, 1: the new cell)
    for (int c = nV; c < nCells; ++c) slot[size_t(cellVertex[size_t(c)])] = 2 * (c - nV), slot[size_t(c)] = 2 * (c - nV) + 1;
    const size_t nP = 2 * size_t(nCells - nV);
    std::vector<double> vol(nP, 0.0);
    std::vector<std::vector<int>> faces(nP); // faces of every piece
    for (int f = 0; f < nF; ++f)
    {
        const int o = owner[size_t(f)], nb = f < nIn ? neigh[size_t(f)] : -1;
        const int so = slot[size_t(o)], sn = nb >= 0 ? slot[size_t(nb)] : -1;
        if (so < 0 && sn < 0) continue;
        Vec3 C, S;
        faceGeom(pts, faceAt(f), C, S);
        if (so >= 0) vol[size_t(so)] += dot(C - tm.pts[size_t(cellVertex[size_t(o)])], S) / 3.0, faces[size_t(so)].push_back(f);
        if (sn >= 0) vol[size_t(sn)] -= dot(C - tm.pts[size_t(cellVertex[size_t(nb)])], S) / 3.0, faces[size_t(sn)].push_back(f);
    }
    std::vector<std::vector<int>> nodes;
    auto degenerate = [&](size_t p, double ref) { // pmd::splitPieceDegenerate on the faces of piece p
        nodes.clear();
        for (int f : faces[p])
        {
            const FaceView v = faceAt(f);
            nodes.emplace_back(v.begin(), v.end());
        }
        return pmd::splitPieceDegenerate(nodes, vol[p], ref);
    };
    for (int c = nV; c < nCells; ++c)
    {
        const size_t p0 = 2 * size_t(c - nV), p1 = p0 + 1;
        const DualOut::Split& sp = splits[size_t(c - nV)];
        double vTet = 0; // volume share of the vertex in its tets (a quarter of each)
        for (const std::vector<int>* tl : {&sp.t1, &sp.t2})
            for (int t : *tl)
            {
                const auto& q = tm.tets[size_t(t)];
                vTet += dot(tm.pts[q[1]] - tm.pts[q[0]], cross(tm.pts[q[2]] - tm.pts[q[0]], tm.pts[q[3]] - tm.pts[q[0]])) / 24.0;
            }
        const double ref = std::max(std::abs(vol[p0]) + std::abs(vol[p1]), vTet);
        if (degenerate(p0, ref) || degenerate(p1, ref)) bad.push_back(cellVertex[size_t(c)]);
    }
    std::sort(bad.begin(), bad.end());
    return bad;
}
static std::vector<int> dualDegenerateSplits(const TetMesh& tm, const DualOut& d) // the dual as buildDualOnce returns it
{
    const auto& M = d.mesh;
    return dualDegenerateSplitsOf(tm, d.nCells, d.pts, int(M.owner.size()),
                                  [&](int f) { return FaceView(M.fNodes.data() + M.fStart[size_t(f)], int(M.fStart[size_t(f) + 1] - M.fStart[size_t(f)])); },
                                  M.owner, M.neigh, d.cellVertex, d.splits);
}

// buildDual with the safety net of the reflex edge split (DualGuard): the dual is built once; only if a split left a
// degenerate piece it is built again with those splits refused (at most two more rounds).  PM_TEST_HOOKS=1 +
// PM_DUAL_GUARD=0 switches the net off (comparison only).
static DualGuard g_dualGuard; // of the last dual built (report / record)
static long g_nPointContact = 0; // (v33.9) point contacts of the surface (REGIONS, [SURF] cakisik_dugum): named in a later error message
static int g_dualGuardPass = 0; // its pass (AUTO-SURF / AUTO-BL passes)
static DualOut buildDual(const TetMesh& tm, double featureAngleDeg, double splitAngleDeg,
                         const std::vector<double>& alpha, const Projector& project,
                         const std::vector<uint64_t>* extraFeature = nullptr, // boundary edges forced to be feature edges
                         const std::unordered_map<uint64_t, char>* wallFeature = nullptr, // featureEdges wall: decision taken on the original wall surface
                         bool keepRawMap = false, // diagnostics: out.rawMap
                         const std::vector<int>* preRefuse = nullptr, // DualGuard: splits refused before (pieces degenerated in the repair)
                         const std::vector<char>* perVertex = nullptr) // (v33.9) per tet vertex: on a periodic patch (no split, no chain-end promotion)
{
    DualGuard& g = g_dualGuard;
    g = DualGuard();
    if (std::getenv("PM_TEST_HOOKS"))
        if (const char* e = std::getenv("PM_DUAL_GUARD"); e && std::atoi(e) == 0) g.on = false;
    if (g.on && preRefuse && !preRefuse->empty())
    {
        g.refuse.assign(tm.pts.size(), 0);
        for (int a : *preRefuse) g.refuse[size_t(a)] = 1, g.refused.push_back(a), g.refusedAt.push_back(tm.pts[size_t(a)]);
    }
    DualOut out = buildDualOnce(tm, featureAngleDeg, splitAngleDeg, alpha, project, extraFeature, wallFeature, keepRawMap, g.on ? &g : nullptr, perVertex);
    for (int round = 0; g.on && out.nSplit > 0; ++round)
    {
        const std::vector<int> bad = dualDegenerateSplits(tm, out);
        if (bad.empty()) break;
        if (round == 2)
        {
            g.nLeft = int(bad.size());
            break;
        }
        if (g.refuse.empty()) g.refuse.assign(tm.pts.size(), 0);
        for (int a : bad) g.refuse[size_t(a)] = 1, g.refused.push_back(a), g.refusedAt.push_back(tm.pts[size_t(a)]);
        out = DualOut(); // memory: before the rebuild
        out = buildDualOnce(tm, featureAngleDeg, splitAngleDeg, alpha, project, extraFeature, wallFeature, keepRawMap, &g, perVertex);
    }
    std::vector<Vec3>().swap(g.X);
    if (!g.refused.empty() || g.nLeft) // only then: the log of a mesh without degenerate pieces is unchanged
    {
        std::string at;
        for (size_t k = 0; k < g.refused.size() && k < 8; ++k)
        {
            char b[96];
            const Vec3& x = g.refusedAt[k];
            std::snprintf(b, sizeof b, " (%.6g, %.6g, %.6g)", x.x, x.y, x.z);
            at += b;
        }
        std::printf("    [DUAL] reflex splits refused (degenerate piece): %zu at%s%s%s\n", g.refused.size(), at.c_str(), g.refused.size() > 8 ? " ..." : "",
                    g.nLeft ? (" - " + std::to_string(g.nLeft) + " degenerate piece(s) left").c_str() : "");
    }
    return out;
}

// The dual for other blending factors alpha: only the tet dual points depend on alpha (the faces and their
// orientation follow from the tets).  Updates a buildDual result in place, with the same outcome as a new buildDual
// (whose CAD projections and topology are reused).
// only: if given, the tets whose alpha changed since d.pts was computed (the point of every other tet is a pure
// function of its unchanged tet and alpha, so it is already the value a full pass would write)
static void redualPoints(const TetMesh& tm, const std::vector<double>& alpha, DualOut& d, PolyMesh& base,
                         const std::vector<int>* only = nullptr)
{
    // base: the dual mesh (dualMeshOf): its points ARE the dual points (point t = tet t)
    const long nTet = only ? long(only->size()) : long(tm.tets.size());
    ParScope ps(nTet, 5000);
#pragma omp parallel for num_threads(ompThreadsFor(nTet, 5000)) schedule(static)
    for (long k = 0; k < nTet; ++k)
    {
        const long t = only ? (*only)[k] : k;
        auto& q = tm.tets[t];
        int ch = 2;
        base.pts[t] = tetDualPoint(tm.pts[q[0]], tm.pts[q[1]], tm.pts[q[2]], tm.pts[q[3]], alpha[t], &ch);
        d.branch[size_t(t)] = (signed char)ch;
    }
}

// The core mesh of a buildDual result: the mesh assemble(d.pts, raw faces, d.nCells, patches) gave, taken over without
// a copy (d.pts and d.mesh are moved out).
static PolyMesh dualMeshOf(DualOut& d, const std::vector<Patch>& patches)
{
    PolyMesh pm;
    pm.pts = std::move(d.pts);
    pm.faces.give(d.mesh.fStart, d.mesh.fNodes);
    pm.owner.swap(d.mesh.owner), pm.neigh.swap(d.mesh.neigh);
    pm.nCells = d.nCells;
    pm.patches = patches;
    int first = pm.nInternal();
    for (size_t p = 0; p < pm.patches.size(); ++p)
        pm.patches[p].start = first, pm.patches[p].size = p < d.mesh.patchSize.size() ? d.mesh.patchSize[p] : 0, first += pm.patches[p].size;
    std::vector<int>().swap(d.mesh.patchSize);
    return pm;
}

// Diagnostics: the raw face list of the serial dual construction (split faces, internal faces in edge order, boundary
// fans in vertex order; cells (c0, c1) as built) from the mesh and buildDual's rawMap.
static RawFaces rawDualFaces(const PolyMesh& pm, const std::vector<int>& rawMap)
{
    RawFaces rf;
    const std::vector<int> fp = facePatchIds(pm);
    const int nI = pm.nInternal();
    std::vector<int> tmp;
    for (int k : rawMap)
    {
        const bool sw = k < 0;
        const int f = sw ? -1 - k : k;
        const FaceView v = pm.faces[size_t(f)];
        tmp.assign(v.begin(), v.end());
        if (sw) std::reverse(tmp.begin(), tmp.end());
        if (f < nI) rf.push_back(tmp, sw ? pm.neigh[size_t(f)] : pm.owner[size_t(f)], sw ? pm.owner[size_t(f)] : pm.neigh[size_t(f)], -1);
        else rf.push_back(tmp, pm.owner[size_t(f)], -1, fp[size_t(f)]);
    }
    return rf;
}

// Best vertex-fan decomposition of a face (OpenFOAM tet base point): the largest, over all base
// vertices, of the smallest normalised signed volume of the tets (fan triangle x cell centre).
// > 0: particle tracking can decompose both cells consistently on this face.
// Callers that only need to know whether the result is below 'enough' get some value >= enough
// as soon as one base vertex reaches it (exact whenever the result is below 'enough').
// F: std::vector<int> or a FaceView (no temporary copy of the vertex list: the same values, read in place)
template <class F>
static double faceTetBest(const std::vector<Vec3>& pts, const F& f, const Vec3& Co, const Vec3* Cn, double sMag, double enough = 1e300)
{
    const int n = int(f.size());
    double best = -1e300;
    for (int b = 0; b < n; ++b)
    {
        const Vec3& pb = pts[f[b]];
        const Vec3 ro = pb - Co, rn = Cn ? *Cn - pb : Vec3{};
        const double lo = 2 * sMag * mag(ro) + 1e-300, ln = 2 * sMag * mag(rn) + 1e-300;
        double mn = 1e300;
        // vertices (b + k) % n and (b + k + 1) % n, wrapped without a division
        int i1 = b + 1 < n ? b + 1 : 0;
        for (int k = 1; k < n - 1 && mn > best; ++k)
        {
            const int i2 = i1 + 1 < n ? i1 + 1 : 0;
            const Vec3 nt = cross(pts[f[i1]] - pb, pts[f[i2]] - pb);
            i1 = i2;
            mn = std::min(mn, dot(nt, ro) / lo);
            if (Cn) mn = std::min(mn, dot(nt, rn) / ln);
        }
        best = std::max(best, mn);
        if (best >= enough) break;
    }
    return best;
}

// ============================================================= quality check

struct Quality
{
    int negVol = 0, negPyr = 0, nNonOrtho = 0, nSkew = 0, nBadCells = 0, orderErr = 0;
    double nonOrthMax = 0, nonOrthAvg = 0, skewMax = 0, openMax = 0, vTot = 0, vMin = 0, vMax = 0, flatMin = 1,
           aspectMax = 0;
    std::vector<char> bad;     // per cell
    std::vector<char> warp;    // per cell: has a strongly warped face (flatness < 0.5); improved, never a failure
    int nWarp = 0;
    std::vector<char> tet;     // per cell: has a face with a wrongly oriented decomposition tet; improved, never a failure
    int nFaceTet = 0;
    int nFewFaces = 0;         // cells with fewer than 4 faces (v33.1): invalid, and flagged in bad[] (no point motion repairs them)
    std::vector<char> badFace; // per face: 1 = non-orthogonal, 3 = skew (beyond the limits), 2 = wrongly oriented pyramid (invalid)
    std::vector<double> faceArea; // not filled any more (8 bytes per face in every Quality): the one reader, collapseTinyBadFaces, takes |S| of faceGeom itself
    bool valid() const { return negVol == 0 && negPyr == 0 && openMax < 1e-9 && orderErr == 0 && nFewFaces == 0; }
};

// angOut (optional): the non-orthogonality angle of every internal face (the values the limits were applied to; the
// entries of the boundary faces are not angles); skewOut (optional, pm_tanihost.hpp): the skewness of every face
static Quality checkQuality(const PolyMesh& pm, double maxNonOrtho, double maxSkew, std::vector<double>* angOut = nullptr,
                            std::vector<double>* skewOut = nullptr)
{
    ScopedTimer timer_("checkQuality");
    const int nF = int(pm.faces.size()), nI = pm.nInternal(), nC = pm.nCells;
    Quality q;
    q.bad.assign(nC, 0);
    q.warp.assign(nC, 0);
    q.tet.assign(nC, 0);
    q.badFace.assign(nF, 0);
    // Exact parallel form (any thread count gives the serial result bit for bit): per-face values in parallel into
    // per-face slots; per-cell values in parallel over the cells, each cell running over its faces in ascending
    // order (cellFacesAscending) - the order in which the serial face loop added into it, so every cell sees the
    // same sequence of floating-point operations; flags are ORs, counts integers, min / max exact in any grouping
    // (no -0 among these values, NaN skipped either way); the floating-point sums over all cells / faces (total
    // volume, mean non-orthogonality) stay serial loops in the original order.
    std::vector<int> cfS, cfL;
    cellFacesAscending(pm, cfS, cfL);
    std::vector<Vec3> fC(nF), fS(nF), cC(nC);
    std::vector<double> vol(nC, 0);
    // fV: flatness, then the angles; fT: the skewness; fB bits: 1/2 owner/neighbour pyramid wrongly oriented,
    // 4 decomposition tet wrongly oriented
    std::vector<double> fV(nF), fT(nF);
    std::vector<char> fB(nF);
    const int nT = ompThreadsFor(nF), nTc = ompThreadsFor(nC);
    (void)nT, (void)nTc; // unused without OpenMP
    {
        ParScope ps(nF);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int f = 0; f < nF; ++f) faceGeom(pm.pts, pm.faces[f], fC[f], fS[f], &fV[f]);
    }
    struct Part
    {
        double flatMin = 1, vMin = 1e300, vMax = 0, openMax = 0, aspectMax = 0, nonOrthMax = 0, skewMax = 0;
        long nWarp = 0, negVol = 0, negPyr = 0, nFaceTet = 0, nNonOrtho = 0, nSkew = 0, orderErr = 0, nBad = 0, nFew = 0;
    };
    std::vector<Part> part(std::max(nT, nTc));
    {
        ParScope ps(nC);
        forBlocks(nC, nTc, [&](int t, long c0, long c1) {
            Part& P = part[t];
            for (long c = c0; c < c1; ++c)
            {
                Vec3 est, sumS;
                double sumMagS = 0;
                cellGeomExact(pm, cfS, cfL, fC, fS, int(c), est, vol[c], cC[c], &sumS, &sumMagS);
                if (!(vol[c] > 0)) P.negVol++, q.bad[c] = 1;
                P.vMin = std::min(P.vMin, vol[c]);
                P.vMax = std::max(P.vMax, vol[c]);
                P.openMax = std::max(P.openMax, mag(sumS) / std::max(sumMagS, 1e-300));
                if (vol[c] > 0) P.aspectMax = std::max(P.aspectMax, sumMagS / 6.0 / std::pow(vol[c], 2.0 / 3.0));
            }
        });
    }
    {
        ParScope ps(nF);
        forBlocks(nF, nT, [&](int t, long f0, long f1) {
            Part& P = part[t];
            for (long fl = f0; fl < f1; ++fl)
            {
                const int f = int(fl);
                const double flat = fV[f];
                P.flatMin = std::min(P.flatMin, flat);
                P.nWarp += flat < 0.5;
                // face pyramids with the true cell centres (OpenFOAM "face pyramids" check)
                char b = flat < 0.5 ? 32 : 0;
                if (1.0 * dot(fS[f], fC[f] - cC[pm.owner[f]]) <= 0) b |= 1;
                if (f < nI && -1.0 * dot(fS[f], fC[f] - cC[pm.neigh[f]]) <= 0) b |= 2;
                P.negPyr += (b & 1) + ((b >> 1) & 1);
                // decomposition tets (face-centre fan x cell centre), as checked by OpenFOAM "face tets"
                const auto& fv = pm.faces[f];
                const Vec3 ro = fC[f] - cC[pm.owner[f]], rn = f < nI ? cC[pm.neigh[f]] - fC[f] : Vec3{};
                bool badTet = false;
                for (size_t i = 0; i < fv.size() && !badTet; ++i)
                {
                    const Vec3 nt = cross(pm.pts[fv[i]] - fC[f], pm.pts[fv[(i + 1) % fv.size()]] - fC[f]);
                    badTet = dot(nt, ro) <= 0 || (f < nI && dot(nt, rn) <= 0);
                }
                if (!badTet) badTet = faceTetBest(pm.pts, fv, cC[pm.owner[f]], f < nI ? &cC[pm.neigh[f]] : nullptr, mag(fS[f]) + 1e-300, 1e-300) <= 0;
                if (badTet) b |= 4, P.nFaceTet++;
                char bf = (b & 3) ? 2 : 0;
                if (f < nI)
                {
                    const int o = pm.owner[f], n = pm.neigh[f];
                    Vec3 d = cC[n] - cC[o];
                    double dS = dot(d, fS[f]);
                    const double ang = std::acos(std::max(-1.0, std::min(1.0, dS / (mag(d) * mag(fS[f]) + 1e-300)))) * 180.0 / M_PI;
                    fV[f] = ang;
                    // OpenFOAM skewness definition
                    Vec3 sv = fC[f] - (cC[o] + (dot(fC[f] - cC[o], fS[f]) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
                    Vec3 svHat = unit(sv);
                    double fd = 0.2 * mag(d) + 1e-300;
                    for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(svHat, pm.pts[v] - fC[f])));
                    fT[f] = mag(sv) / fd;
                    P.nonOrthMax = std::max(P.nonOrthMax, ang);
                    if (ang > maxNonOrtho) P.nNonOrtho++, b |= 8, bf = std::max<char>(bf, 1);
                    if (o >= n || (f > 0 && std::make_pair(pm.owner[f - 1], pm.neigh[f - 1]) > std::make_pair(o, n))) P.orderErr++;
                }
                else // boundary face skewness (OpenFOAM definition)
                {
                    int o = pm.owner[f];
                    Vec3 Cpf = fC[f] - cC[o], nrm = unit(fS[f]);
                    Vec3 d = dot(nrm, Cpf) * nrm;
                    Vec3 sv = Cpf - (dot(fS[f], Cpf) / (dot(fS[f], d) + 1e-300)) * d;
                    Vec3 svHat = unit(sv);
                    double fd = 0.4 * mag(d) + 1e-300;
                    for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(svHat, pm.pts[v] - fC[f])));
                    fT[f] = mag(sv) / fd;
                }
                P.skewMax = std::max(P.skewMax, fT[f]);
                if (fT[f] > maxSkew) P.nSkew++, b |= 16, bf = bf ? bf : 3;
                q.badFace[f] = bf;
                fB[f] = b;
            }
        });
    }
    {
        // per-cell flags: a cell is bad / warped / has a poor tet if one of its faces says so (for its side)
        ParScope ps(nC);
        forBlocks(nC, nTc, [&](int t, long c0, long c1) {
            Part& P = part[t];
            for (long c = c0; c < c1; ++c)
            {
                const int b0 = cfS[c], e0 = cfS[c + 1];
                const int* row = cfL.data() + b0;
                char bd = q.bad[c], w = 0, tt = 0;
                if (e0 - b0 < 4) bd = 1, P.nFew++; // fewer than 4 faces: not a closed polyhedron (zero-thickness sheet)
                for (int k = 0; k < e0 - b0; ++k)
                {
                    const int f = row[k];
                    const char b = fB[f];
                    w |= (b & 32) != 0;
                    tt |= (b & 4) != 0;
                    if ((b & (8 | 16)) || (b & (cellFaceSign(pm, row, k, int(c)) > 0 ? 1 : 2))) bd = 1;
                }
                q.bad[c] = bd, q.warp[c] = w, q.tet[c] = tt;
                P.nBad += bd;
            }
        });
    }
    Part all;
    for (const Part& P : part)
    {
        all.flatMin = std::min(all.flatMin, P.flatMin), all.vMin = std::min(all.vMin, P.vMin), all.vMax = std::max(all.vMax, P.vMax);
        all.openMax = std::max(all.openMax, P.openMax), all.aspectMax = std::max(all.aspectMax, P.aspectMax);
        all.nonOrthMax = std::max(all.nonOrthMax, P.nonOrthMax), all.skewMax = std::max(all.skewMax, P.skewMax);
        all.nWarp += P.nWarp, all.negVol += P.negVol, all.negPyr += P.negPyr, all.nFaceTet += P.nFaceTet, all.nNonOrtho += P.nNonOrtho;
        all.nSkew += P.nSkew, all.orderErr += P.orderErr, all.nBad += P.nBad, all.nFew += P.nFew;
    }
    q.flatMin = all.flatMin, q.vMin = nC > 0 ? all.vMin : 1e300, q.vMax = all.vMax, q.openMax = all.openMax, q.aspectMax = all.aspectMax;
    q.nonOrthMax = all.nonOrthMax, q.skewMax = all.skewMax;
    q.nWarp = int(all.nWarp), q.negVol = int(all.negVol), q.negPyr = int(all.negPyr), q.nFaceTet = int(all.nFaceTet), q.nNonOrtho = int(all.nNonOrtho);
    q.nSkew = int(all.nSkew), q.orderErr = int(all.orderErr), q.nBadCells = int(all.nBad), q.nFewFaces = int(all.nFew);
    for (int c = 0; c < nC; ++c) q.vTot += vol[c]; // floating-point sums: serial, in the original order
    double sum = 0;
    for (int f = 0; f < nI; ++f) sum += fV[f];
    q.nonOrthAvg = sum / std::max(1, nI);
    if (angOut) angOut->swap(fV);
    if (skewOut) skewOut->swap(fT);
    return q;
}

// ================================================= incremental quality check
//
// checkQuality for a mesh whose points move: keeps the per-face and per-cell results and, after a
// set of points moved, re-evaluates only the faces and cells around them.  Every quantity is
// computed with exactly the expressions and summation order of checkQuality, so make() returns
// the same Quality as a full checkQuality of the current mesh.
//
// One tracker can serve a whole stage (the topology of the mesh must not change while it lives): it remembers the
// point positions its data belongs to ('seen'), so sync() finds the points that were moved behind its back
// (put-back columns, rollbacks, smoothing) by a bitwise comparison and updates only around them; check() is then
// the full checkQuality of the mesh as it is, at any limits, and orthoCells() the per-cell orthogonal quality of
// orthogonalQuality() (pm_blhost.hpp), both without a sweep over the whole mesh.
// What a caller that already has them hands to a new QualityTracker (moved in, not copied): the cell -> faces and
// point -> faces lists (ascending, as the tracker builds them) and the face / cell geometry of faceGeom / cellGeom
// for the mesh as it is (the topological cleanup: dualCleanup's working copy has them for the cleaned mesh).
struct TrackerSeed
{
    bool have = false;
    std::vector<int> cfStart, cfList, pfList;
    std::vector<int64_t> pfStart; // 64-bit row starts: point -> faces holds every face vertex (v33.3)
    std::vector<Vec3> fC, fS, cC;
    std::vector<double> flat, vol;
};
struct QualityTracker
{
    enum : unsigned char { FW = 1, FPO = 2, FPN = 4, FNO = 8, FSK = 16, FTET = 32 }; // per-face flags
    const PolyMesh& pm;
    double maxNO, maxSkew;
    int nF, nI, nC, nP;
    std::vector<int> cfStart, cfList, pcList, pfList; // cell -> faces, point -> cells, point -> faces
    std::vector<int64_t> pcStart, pfStart;            // 64-bit row starts (v33.3): ~27 face vertices / ~17 point cells per
                                                      // polyhedron pass 2^31 at ~80 / ~120 million cells
    std::vector<Vec3> fC, fS, cC;
    std::vector<double> flat, vol, ang, skew;
    // per cell: openness |sum s S| / sum |S| and aspect sum |S| / 6 / V^(2/3) (V > 0), the per-cell terms of
    // checkQuality's openMax / aspectMax.  cellGeom marks them stale; make() computes the stale ones (cellOA) and then
    // only reduces them in cell order.
    mutable std::vector<double> openC, aspC;
    mutable std::vector<char> oaStale;
    int orderErr0 = 0; // face order errors (topology only: counted once)
    std::vector<unsigned char> ff;
    std::vector<char> bad, warp, tet;
    int negVol = 0, negPyr = 0, nNonOrtho = 0, nSkew = 0, nWarp = 0, nFaceTet = 0, nBadCells = 0;
    int nFewFaces = 0; // cells with fewer than 4 faces (topology only: counted once, in reflag())
    std::vector<int> markF, markC;
    int mark = 0;
    std::vector<Vec3> seen;                       // point positions of the current data
    std::vector<int> updCells, updFaces, updCells2; // last update(): cells of the moved points, their faces, the cells of these faces
    std::vector<int> updGeom;                     // last update(): the faces of the moved points
    std::vector<int> syncPts;
    std::vector<double> oq;                       // orthogonal quality per cell (filled on demand by orthoCells())
    std::vector<int> oqDirty;                     // cells whose oq is out of date
    std::vector<char> oqStale;

    // the cells of every point (pcStart / pcList): each thread a block of points into its own list, then copied in order
    void buildPointCells()
    {
        pcStart.assign(nP + 1, 0);
        const int nT = ompThreadsFor(std::max(nP, nF));
        (void)nT; // unused without OpenMP
        auto pointCells = [&](int p, std::vector<int>& tmp) {
            tmp.clear();
            for (int64_t i = pfStart[p]; i < pfStart[p + 1]; ++i)
            {
                const int f = pfList[i];
                tmp.push_back(pm.owner[f]);
                if (f < nI) tmp.push_back(pm.neigh[f]);
            }
            std::sort(tmp.begin(), tmp.end());
            tmp.erase(std::unique(tmp.begin(), tmp.end()), tmp.end());
        };
#pragma omp parallel num_threads(nT)
        {
            int t = 0, nt = 1;
#ifdef _OPENMP
            t = omp_get_thread_num(), nt = omp_get_num_threads();
#endif
            const int p0 = int(int64_t(nP) * t / nt), p1 = int(int64_t(nP) * (t + 1) / nt);
            std::vector<int> tmp, loc;
            for (int p = p0; p < p1; ++p)
            {
                pointCells(p, tmp);
                loc.insert(loc.end(), tmp.begin(), tmp.end());
                pcStart[p + 1] = int(tmp.size());
            }
#pragma omp barrier
#pragma omp single
            {
                for (int p = 0; p < nP; ++p) pcStart[p + 1] += pcStart[p];
                pcList.resize(size_t(pcStart[nP]));
            }
            std::copy(loc.begin(), loc.end(), pcList.begin() + pcStart[p0]);
        }
    }
    // A lean tracker (constructed with lean = true) has everything make() reads - lists of the cells, geometry, flags,
    // counts - but not the point -> cells lists, the marks and the copy of the positions, which only update() / sync() /
    // the optimiser need.  complete() adds them (the points must not have moved since the construction); until
    // then only make() may be called.  Used where a candidate mesh is checked while the previous mesh is still held
    // (dualCleanupStage): the rest is built once the previous mesh is gone.
    bool lean_ = false;
    void complete()
    {
        if (!lean_) return;
        ScopedTimer timer_("quality tracker: build");
        buildPointCells();
        markF.assign(nF, 0), markC.assign(nC, 0);
        seen = pm.pts;
        lean_ = false;
    }
    // seed (optional): lists and geometry taken over (TrackerSeed); everything else is computed as without it
    QualityTracker(const PolyMesh& m, double no, double sk, TrackerSeed* seed = nullptr, bool lean = false) : pm(m), maxNO(no), maxSkew(sk), lean_(lean)
    {
        ScopedTimer timer_("quality tracker: build");
        nF = int(pm.faces.size()), nI = pm.nInternal(), nC = pm.nCells, nP = int(pm.pts.size());
        // cell -> faces and point -> faces, ascending: the serial counting sort, or with 4 threads and more the same
        // lists built in parallel (rowsAscending: atomic fill + row sort; slower than the serial fill on 2 cores)
        if (seed && seed->have) cfStart.swap(seed->cfStart), cfList.swap(seed->cfList), pfStart.swap(seed->pfStart), pfList.swap(seed->pfList);
        else if (ompThreads() >= 4) cellFacesAscending(pm, cfStart, cfList), pointFacesAscending(pm, pfStart, pfList);
        else
        {
            cfStart.assign(nC + 1, 0), pfStart.assign(nP + 1, 0);
            for (int f = 0; f < nF; ++f)
            {
                cfStart[pm.owner[f] + 1]++;
                if (f < nI) cfStart[pm.neigh[f] + 1]++;
                for (int v : pm.faces[f]) pfStart[v + 1]++;
            }
            pmir::rowStartsPrefix(cfStart, nC); // v33.4: more than 2^31 - 1 cell -> face entries (~150 M cells): error, no wrap
            for (int p = 0; p < nP; ++p) pfStart[p + 1] += pfStart[p];
            cfList.resize(cfStart[nC]), pfList.resize(size_t(pfStart[nP]));
            std::vector<int> fc(cfStart.begin(), cfStart.end() - 1);
            std::vector<int64_t> fp(pfStart.begin(), pfStart.end() - 1);
            for (int f = 0; f < nF; ++f)
            {
                cfList[fc[pm.owner[f]]++] = f;
                if (f < nI) cfList[fc[pm.neigh[f]]++] = f;
                for (int v : pm.faces[f]) pfList[size_t(fp[v]++)] = f;
            }
        }
        const int nT = ompThreadsFor(std::max(nP, nF));
        (void)nT; // unused without OpenMP
        if (!lean_) buildPointCells();
        const bool seeded = seed && seed->have;
        if (seeded) fC.swap(seed->fC), fS.swap(seed->fS), flat.swap(seed->flat), cC.swap(seed->cC), vol.swap(seed->vol);
        else fC.resize(nF), fS.resize(nF), flat.assign(nF, 1.0), cC.resize(nC), vol.assign(nC, 0.0);
        ang.assign(nF, 0.0), skew.assign(nF, 0.0), ff.assign(nF, 0);
        bad.assign(nC, 0), warp.assign(nC, 0), tet.assign(nC, 0);
        openC.assign(nC, 0.0), aspC.assign(nC, 0.0), oaStale.assign(nC, 1);
        {
            int oe = 0; // integer count: the same in any order
#pragma omp parallel for num_threads(nT) schedule(static) reduction(+ : oe)
            for (int f = 0; f < nI; ++f)
            {
                const int o = pm.owner[f], n = pm.neigh[f];
                if (o >= n || (f > 0 && std::make_pair(pm.owner[f - 1], pm.neigh[f - 1]) > std::make_pair(o, n))) oe++;
            }
            orderErr0 = oe;
        }
        if (!lean_) markF.assign(nF, 0), markC.assign(nC, 0), seen = pm.pts;
        if (std::getenv("PM_VERIFY")) topo0 = topoHash();
        if (seeded)
        {
            if (int(fC.size()) != nF || int(fS.size()) != nF || int(flat.size()) != nF || int(cC.size()) != nC || int(vol.size()) != nC ||
                int(cfStart.size()) != nC + 1 || int(pfStart.size()) != nP + 1)
                throw std::logic_error("QualityTracker: seed of the wrong size");
            seed->have = false;
        }
        else
        {
#pragma omp parallel num_threads(nT)
            {
#pragma omp for schedule(static)
                for (int f = 0; f < nF; ++f) faceGeom(pm.pts, pm.faces[f], fC[f], fS[f], &flat[f]);
#pragma omp for schedule(static)
                for (int c = 0; c < nC; ++c) cellGeom(c);
            }
        }
        reflag();
    }
    // per-face / per-cell evaluations are independent (each writes only its own entries): in parallel
    void evalFaces(const int* f, int n)
    {
        ParScope ps_(n, 500);
#pragma omp parallel for num_threads(ompThreadsFor(n, 500)) schedule(static)
        for (int i = 0; i < n; ++i) faceEval(f[i]);
    }
    void flagCells(const int* c, int n)
    {
        ParScope ps_(n, 1000);
#pragma omp parallel for num_threads(ompThreadsFor(n, 1000)) schedule(static)
        for (int i = 0; i < n; ++i) cellFlags(c[i]);
    }
    void cellGeom(int c)
    {
        const int b = cfStart[c], e = cfStart[c + 1];
        Vec3 est;
        for (int i = b; i < e; ++i) est = est + fC[cfList[i]];
        est = (1.0 / std::max(1, e - b)) * est;
        double v = 0;
        Vec3 cc;
        for (int i = b; i < e; ++i)
        {
            const int f = cfList[i];
            const double pv = (pm.owner[f] == c ? 1.0 : -1.0) * dot(fS[f], fC[f] - est) / 3.0;
            v += pv;
            cc = cc + pv * (0.75 * fC[f] + 0.25 * est);
        }
        vol[c] = v;
        cC[c] = v > 0 ? (1.0 / v) * cc : est;
        oaStale[c] = 1;
    }
    // openness / aspect of cell c: the sums of checkQuality (faces in ascending order, s = +1 owner / -1 neighbour)
    void cellOA(int c) const
    {
        Vec3 sumS;
        double sumMagS = 0;
        for (int i = cfStart[c]; i < cfStart[c + 1]; ++i)
        {
            const int f = cfList[i];
            sumS = sumS + (pm.owner[f] == c ? 1.0 : -1.0) * fS[f];
            sumMagS += mag(fS[f]);
        }
        openC[c] = mag(sumS) / std::max(sumMagS, 1e-300);
        aspC[c] = vol[c] > 0 ? sumMagS / 6.0 / std::pow(vol[c], 2.0 / 3.0) : 0.0;
    }
    void faceEval(int f)
    {
        unsigned char b = flat[f] < 0.5 ? FW : 0;
        const int o = pm.owner[f], n = f < nI ? pm.neigh[f] : -1;
        const double mS = mag(fS[f]); // |S|: the same value wherever it is used below
        if (1.0 * dot(fS[f], fC[f] - cC[o]) <= 0) b |= FPO;
        if (f < nI && -1.0 * dot(fS[f], fC[f] - cC[n]) <= 0) b |= FPN;
        {
            const auto& fv = pm.faces[f];
            const Vec3 ro = fC[f] - cC[o], rn = f < nI ? cC[n] - fC[f] : Vec3{};
            bool badTet = false;
            for (size_t i = 0; i < fv.size() && !badTet; ++i)
            {
                const Vec3 nt = cross(pm.pts[fv[i]] - fC[f], pm.pts[fv[i + 1 < fv.size() ? i + 1 : 0]] - fC[f]);
                badTet = dot(nt, ro) <= 0 || (f < nI && dot(nt, rn) <= 0);
            }
            if (!badTet) badTet = faceTetBest(pm.pts, fv, cC[o], f < nI ? &cC[n] : nullptr, mS + 1e-300, 1e-300) <= 0;
            if (badTet) b |= FTET;
        }
        if (f < nI)
        {
            Vec3 d = cC[n] - cC[o];
            double dS = dot(d, fS[f]);
            double a = std::acos(std::max(-1.0, std::min(1.0, dS / (mag(d) * mS + 1e-300)))) * 180.0 / M_PI;
            ang[f] = a;
            if (a > maxNO) b |= FNO;
            Vec3 sv = fC[f] - (cC[o] + (dot(fC[f] - cC[o], fS[f]) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
            Vec3 svHat = unit(sv);
            double fd = 0.2 * mag(d) + 1e-300;
            for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(svHat, pm.pts[v] - fC[f])));
            skew[f] = mag(sv) / fd;
        }
        else
        {
            Vec3 Cpf = fC[f] - cC[o], nrm = unit(fS[f]);
            Vec3 d = dot(nrm, Cpf) * nrm;
            Vec3 sv = Cpf - (dot(fS[f], Cpf) / (dot(fS[f], d) + 1e-300)) * d;
            Vec3 svHat = unit(sv);
            double fd = 0.4 * mag(d) + 1e-300;
            for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(svHat, pm.pts[v] - fC[f])));
            skew[f] = mag(sv) / fd;
        }
        if (skew[f] > maxSkew) b |= FSK;
        ff[f] = b;
    }
    void cellFlags(int c)
    {
        char bd = !(vol[c] > 0) || cfStart[c + 1] - cfStart[c] < 4, w = 0, t = 0;
        for (int i = cfStart[c]; i < cfStart[c + 1]; ++i)
        {
            const int f = cfList[i];
            const unsigned char b = ff[f];
            w |= (b & FW) != 0, t |= (b & FTET) != 0;
            if ((b & (FNO | FSK)) || (pm.owner[f] == c ? (b & FPO) : (b & FPN))) bd = 1;
        }
        bad[c] = bd, warp[c] = w, tet[c] = t;
    }
    void countFace(int f, int s)
    {
        const unsigned char b = ff[f];
        nWarp += s * ((b & FW) != 0), negPyr += s * (((b & FPO) != 0) + ((b & FPN) != 0));
        nNonOrtho += s * ((b & FNO) != 0), nSkew += s * ((b & FSK) != 0), nFaceTet += s * ((b & FTET) != 0);
    }
    // all flags and counts (after construction or a change of the limits)
    void reflag()
    {
        negVol = negPyr = nNonOrtho = nSkew = nWarp = nFaceTet = nBadCells = 0;
        nFewFaces = ptc::fewFaceCells(cfStart.data(), nC);
        const int nT = ompThreadsFor(std::max(nF, nC));
        (void)nT;
#pragma omp parallel num_threads(nT)
        {
#pragma omp for schedule(static)
            for (int f = 0; f < nF; ++f) faceEval(f);
#pragma omp for schedule(static)
            for (int c = 0; c < nC; ++c) cellFlags(c);
        }
        // integer counts: the same in any order
        int w = 0, pyr = 0, no = 0, sk = 0, ft = 0, nv = 0, nb = 0;
#pragma omp parallel num_threads(nT)
        {
#pragma omp for schedule(static) reduction(+ : w, pyr, no, sk, ft)
            for (int f = 0; f < nF; ++f)
            {
                const unsigned char b = ff[f];
                w += (b & FW) != 0, pyr += ((b & FPO) != 0) + ((b & FPN) != 0), no += (b & FNO) != 0, sk += (b & FSK) != 0, ft += (b & FTET) != 0;
            }
#pragma omp for schedule(static) reduction(+ : nv, nb)
            for (int c = 0; c < nC; ++c) nv += !(vol[c] > 0), nb += bad[c];
        }
        nWarp = w, negPyr = pyr, nNonOrtho = no, nSkew = sk, nFaceTet = ft, negVol = nv, nBadCells = nb;
    }
    // new limits: only the non-orthogonality / skewness flags change (the angles and skewness are kept)
    void setLimits(double no, double sk)
    {
        if (no == maxNO && sk == maxSkew) return;
        maxNO = no, maxSkew = sk;
        // only the faces whose flags change are counted again, and only their cells get new flags (cellFlags reads
        // the flags of the cell's faces; every other cell keeps exactly its flags); counts are integers
        ++mark;
        updFlagCells.clear();
        // the faces whose flags change, in ascending order (found in parallel blocks, handled serially below)
        std::vector<int>& chg = updLimitFaces;
        chg.clear();
        {
            const int nT = ompThreadsFor(nF, 50000);
            std::vector<std::vector<int>> part(std::max(1, nT));
            forBlocks(nF, nT, [&](int t, long f0, long f1) {
                std::vector<int> loc; // local: no shared vector header written in the loop (false sharing)
                for (long f = f0; f < f1; ++f)
                {
                    unsigned char b = ff[f] & ~(FNO | FSK);
                    if (f < nI && ang[f] > maxNO) b |= FNO;
                    if (skew[f] > maxSkew) b |= FSK;
                    if (b != ff[f]) loc.push_back(int(f));
                }
                part[t].swap(loc);
            });
            for (auto& v : part) chg.insert(chg.end(), v.begin(), v.end());
        }
        for (int f : chg)
        {
            unsigned char b = ff[f] & ~(FNO | FSK);
            if (f < nI && ang[f] > maxNO) b |= FNO;
            if (skew[f] > maxSkew) b |= FSK;
            countFace(f, -1);
            ff[f] = b;
            countFace(f, 1);
            for (int c : {pm.owner[f], f < nI ? pm.neigh[f] : -1})
                if (c >= 0 && markC[c] != mark) markC[c] = mark, updFlagCells.push_back(c);
        }
        for (int c : updFlagCells) nBadCells -= bad[c];
        for (int c : updFlagCells) cellFlags(c);
        for (int c : updFlagCells) nBadCells += bad[c];
    }
    // ---- shortest edge at the points the optimiser visits (lenBegin / lenRecordMoves / lenFor), see optimizeQuality
    std::vector<double> lenC;       // per point: shortest edge length at the start of the current optimiser call
    std::vector<int> lenStamp;      // per point: the call that filled lenC (lenCall)
    int lenCall = 0;
    std::unordered_map<int, Vec3> lenStart; // points moved during the call: their position at its start
    std::vector<char> actMark;      // per point scratch of the optimiser's active sets (all 0 between uses)
    // a new optimiser call: every shortest edge will be the one of the positions now
    void lenBegin()
    {
        if (int(lenC.size()) != nP) lenC.assign(nP, 1e300), lenStamp.assign(nP, 0), lenCall = 0;
        if (int(actMark.size()) != nP) actMark.assign(nP, 0);
        ++lenCall;
        lenStart.clear();
    }
    // before update(moved): the positions the moved points had at the start of the call (seen = their last state)
    void lenRecordMoves(const std::vector<int>& moved)
    {
        for (int p : moved) lenStart.emplace(p, seen[p]); // kept if already there (the first position counts)
    }
    // free point: on no boundary face (pfList is ascending: its last face is the largest) and not protected
    bool freePoint(int v, const std::vector<char>* prot) const
    {
        if (pfStart[v + 1] > pfStart[v] && pfList[pfStart[v + 1] - 1] >= nI) return false;
        return !(prot && v < int(prot->size()) && (*prot)[v]);
    }
    // lenC of the given points (unique) from the positions at the start of the call: the minimum over the edges of
    // the point's faces that end at it - the lengths the scan over all faces gives the point (l > 0 only, no NaN, so
    // the order of the minimum does not matter); each point writes only its own entries (parallel)
    void lenFor(const std::vector<int>& pts)
    {
        const int n = int(pts.size());
        auto P = [&](int q) -> const Vec3& {
            if (lenStart.empty()) return pm.pts[q];
            const auto it = lenStart.find(q);
            return it == lenStart.end() ? pm.pts[q] : it->second;
        };
#pragma omp parallel for num_threads(ompThreadsFor(n, 2000)) schedule(static)
        for (int k = 0; k < n; ++k)
        {
            const int p = pts[k];
            if (lenStamp[p] == lenCall) continue;
            double mn = 1e300;
            for (int64_t i = pfStart[p]; i < pfStart[p + 1]; ++i)
            {
                const FaceView fv = pm.faces[pfList[i]];
                const size_t m = fv.size();
                for (size_t j = 0; j < m; ++j)
                {
                    const int a = fv[j], b = fv[j + 1 < m ? j + 1 : 0];
                    if (a != p && b != p) continue;
                    const double l = mag(P(a) - P(b));
                    if (l > 0) mn = std::min(mn, l);
                }
            }
            lenC[p] = mn, lenStamp[p] = lenCall;
        }
    }
    std::vector<int> updFlagCells; // last setLimits(): the cells whose flags were evaluated again
    // ---- visit records of the point-relocation optimiser (QualityOptimizer::sweep; class A: the same moves, less work)
    // A visit of point p that ends without a move (penalty already zero, or no descent step found) changes nothing
    // and is a function of the positions of the points of the cells of p and of their face neighbours, of the
    // optimiser's limits / weights and (no step found) of the step length of p.  optStamp[c] = optClock of the last
    // update() (or optimiser commit) that moved a point of cell c; a record (point, optClock then, limits, length)
    // says: visited without a move.  While no cell around p carries a later stamp the visit would end the same way
    // and is skipped.  Every move reaches the tracker through update() (sync() calls it for moves behind its back).
    // Off: PM_OPT_KAYIT=0.  PM_VERIFY: the skipped visit is made anyway and must end without a move.
    // Times are (optClock << 32 | k): an update() from outside a sweep takes a new optClock with k = 0; a sweep takes
    // a new optClock and its visit number a (in the serial order the parallel sweep reproduces) is k = a + 1, for the
    // stamps of its commit and for its record - so a visit that ended without a move after an earlier move of the
    // same sweep keeps a valid record (it saw that move), and a later move of the sweep makes it stale.
    struct OptRec
    {
        int p, sig;
        int64_t time;
        double len; // < 0: the penalty was zero (the step length is not read)
    };
    std::vector<int64_t> optStamp;                // per cell (empty until the first sweep)
    int64_t optClock = 0;
    bool optInSweep = false;                      // the update() of the sweep's own moves: stamped by the commits already
    std::vector<OptRec> optRecs;                  // ascending p, one per point
    std::vector<std::array<double, 6>> optSigs;   // the limits / weights the records were made with (index = OptRec::sig)
    long optVisits = 0, optSkipped = 0, optZero = 0, optStuck = 0, optMoved = 0; // statistics (PM_PROF)
    void optStampCells(const std::vector<int>& cells)
    {
        if (optStamp.empty() || optInSweep) return;
        ++optClock;
        for (int c : cells) optStamp[c] = optClock << 32;
    }
    std::vector<int> updLimitFaces; // last setLimits(): the faces whose flags changed
    // the given points moved: update everything that depends on them
    // geomCurrent: the face centres / area vectors / flatness already belong to the current points (the optimiser
    // works on them in place): they are not computed again
    // The items emit(i, add) gives for i in [0, n), each once, in ascending order: the blocks of i in parallel claim
    // their items with the stamp mk in 'marks' (an atomic exchange: exactly one thread sees the old value), then the
    // claimed items are sorted (few) or read back from the stamps in index order (many).  A set: the same list for
    // every thread count and every interleaving.  The plain (serial) loops of update() give the same set in
    // first-visit order; every consumer of these lists is per item (or an integer count).
    template <class Emit>
    static void claimAscending(std::vector<int>& out, std::vector<int>& marks, int mk, long n, int nT, Emit&& emit, long minPer)
    {
        out.clear();
        if (nT <= 1)
        {
            // one thread: the plain loop (first-visit order, as the serial update)
            ParScope ps(n, minPer);
            for (long i = 0; i < n; ++i)
                emit(int(i), [&](int x) {
                    if (marks[size_t(x)] != mk) marks[size_t(x)] = mk, out.push_back(x);
                });
            return;
        }
        std::vector<std::vector<int>> part(nT);
        {
            ParScope ps(n, minPer);
            forBlocks(n, nT, [&](int t, long i0, long i1) {
                std::vector<int> loc; // local: no shared vector header written in the loop (false sharing)
                for (long i = i0; i < i1; ++i)
                    emit(int(i), [&](int x) {
                        int* a = &marks[size_t(x)];
                        if (__atomic_load_n(a, __ATOMIC_RELAXED) != mk && __atomic_exchange_n(a, mk, __ATOMIC_RELAXED) != mk) loc.push_back(x);
                    });
                part[t].swap(loc);
            });
        }
        size_t tot = 0;
        for (auto& v : part) tot += v.size();
        const long N = long(marks.size());
        if (tot * 16 < size_t(N))
        {
            out.reserve(tot);
            for (auto& v : part) out.insert(out.end(), v.begin(), v.end());
            ParScope ps(long(tot), 50000);
            parallelSort(out);
            return;
        }
        std::vector<std::vector<int>>().swap(part);
        // many: read back from the stamps, written straight into 'out' (count per block, offsets, fill; no copies)
        const int nS = ompThreadsFor(N, 50000);
        std::vector<size_t> at(size_t(std::max(1, nS)) + 1, 0);
        out.resize(tot);
        ParScope ps(N, 50000);
        forBlocks(N, nS, [&](int t, long x0, long x1) {
            size_t k = 0;
            for (long x = x0; x < x1; ++x) k += marks[size_t(x)] == mk;
            at[size_t(t) + 1] = k;
        });
        for (int t = 0; t < nS; ++t) at[size_t(t) + 1] += at[size_t(t)];
        forBlocks(N, nS, [&](int t, long x0, long x1) {
            size_t k = at[size_t(t)];
            for (long x = x0; x < x1; ++x)
                if (marks[size_t(x)] == mk) out[k++] = int(x);
        });
    }
    // flag counts of a list of faces (integers: any grouping)
    struct FlagCounts
    {
        long w = 0, pyr = 0, no = 0, sk = 0, ft = 0;
    };
    FlagCounts countFaces(const std::vector<int>& fl) const
    {
        const long n = long(fl.size());
        const int nT = ompThreadsFor(n, 20000);
        std::vector<FlagCounts> part(std::max(1, nT));
        ParScope ps(n, 20000);
        forBlocks(n, nT, [&](int t, long i0, long i1) {
            FlagCounts c;
            for (long i = i0; i < i1; ++i)
            {
                const unsigned char b = ff[fl[i]];
                c.w += (b & FW) != 0, c.pyr += ((b & FPO) != 0) + ((b & FPN) != 0), c.no += (b & FNO) != 0, c.sk += (b & FSK) != 0, c.ft += (b & FTET) != 0;
            }
            part[t] = c;
        });
        FlagCounts s;
        for (auto& c : part) s.w += c.w, s.pyr += c.pyr, s.no += c.no, s.sk += c.sk, s.ft += c.ft;
        return s;
    }
    void addCounts(const FlagCounts& c, int s)
    {
        nWarp += s * int(c.w), negPyr += s * int(c.pyr), nNonOrtho += s * int(c.no), nSkew += s * int(c.sk), nFaceTet += s * int(c.ft);
    }
    // sum of a per-cell char / test over a list of cells (integer)
    template <class Fn>
    static long countCells(const std::vector<int>& cl, Fn&& fn)
    {
        const long n = long(cl.size());
        const int nT = ompThreadsFor(n, 20000);
        std::vector<long> part(std::max(1, nT), 0);
        ParScope ps(n, 20000);
        forBlocks(n, nT, [&](int t, long i0, long i1) {
            long k = 0;
            for (long i = i0; i < i1; ++i) k += fn(cl[i]);
            part[t] = k;
        });
        long s = 0;
        for (long k : part) s += k;
        return s;
    }
    // update() with many moved points: the same sets and counts, the marking and counting loops in parallel blocks
    // (with several threads the lists come out ascending, see claimAscending; every consumer is per item)
    void updateParallel(const std::vector<int>& movedPts, bool geomCurrent)
    {
        std::vector<int>&cells = updCells, &faces = updFaces, &cells2 = updCells2;
        const long nM = long(movedPts.size());
        const int nTm = ompThreadsFor(nM, 1000);
        const int m1 = ++mark;
        claimAscending(cells, markC, m1, nM, nTm, [&](int k, auto&& add) {
            const int p = movedPts[k];
            for (int64_t i = pcStart[p]; i < pcStart[p + 1]; ++i) add(pcList[i]);
        }, 1000);
        optStampCells(cells);
        if (!geomCurrent)
            claimAscending(updGeom, markF, m1, nM, nTm, [&](int k, auto&& add) {
                const int p = movedPts[k];
                for (int64_t i = pfStart[p]; i < pfStart[p + 1]; ++i) add(pfList[i]);
            }, 1000);
        const int m2 = ++mark;
        claimAscending(faces, markF, m2, long(cells.size()), ompThreadsFor(long(cells.size()), 500), [&](int k, auto&& add) {
            const int c = cells[k];
            for (int i = cfStart[c]; i < cfStart[c + 1]; ++i) add(cfList[i]);
        }, 500);
        const int nFs = int(faces.size()), nCs = int(cells.size()), nG = int(updGeom.size());
        addCounts(countFaces(faces), -1);
        negVol -= int(countCells(cells, [&](int c) { return !(vol[c] > 0); }));
        {
            ParScope ps_(nFs, 500);
#pragma omp parallel num_threads(ompThreadsFor(nFs, 500))
            {
#pragma omp for schedule(static)
                for (int i = 0; i < nG; ++i) faceGeom(pm.pts, pm.faces[updGeom[i]], fC[updGeom[i]], fS[updGeom[i]], &flat[updGeom[i]]);
#pragma omp for schedule(static)
                for (int i = 0; i < nCs; ++i) cellGeom(cells[i]);
            }
        }
        negVol += int(countCells(cells, [&](int c) { return !(vol[c] > 0); }));
        const int m3 = ++mark;
        evalFaces(faces.data(), nFs);
        addCounts(countFaces(faces), 1);
        claimAscending(cells2, markC, m3, nFs, ompThreadsFor(nFs, 2000), [&](int k, auto&& add) {
            const int f = faces[k];
            add(pm.owner[f]);
            if (f < nI) add(pm.neigh[f]);
        }, 2000);
        nBadCells -= int(countCells(cells2, [&](int c) { return bad[c] != 0; }));
        flagCells(cells2.data(), int(cells2.size()));
        nBadCells += int(countCells(cells2, [&](int c) { return bad[c] != 0; }));
        {
            ParScope ps_(nM, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nM, 20000)) schedule(static)
            for (long k = 0; k < nM; ++k) seen[movedPts[k]] = pm.pts[movedPts[k]];
        }
        if (!oq.empty())
        {
            // cells2 is a set: every cell is handled by one block; the new entries in block order
            const long n2 = long(cells2.size());
            const int nT2 = ompThreadsFor(n2, 20000);
            std::vector<std::vector<int>> part(std::max(1, nT2));
            {
                ParScope ps_(n2, 20000);
                forBlocks(n2, nT2, [&](int t, long i0, long i1) {
                    std::vector<int> loc;
                    for (long i = i0; i < i1; ++i)
                        if (!oqStale[cells2[i]]) oqStale[cells2[i]] = 1, loc.push_back(cells2[i]);
                    part[t].swap(loc);
                });
            }
            for (auto& v : part) oqDirty.insert(oqDirty.end(), v.begin(), v.end());
        }
    }
    void update(const std::vector<int>& movedPts, bool geomCurrent = false)
    {
        std::vector<int>&cells = updCells, &faces = updFaces, &cells2 = updCells2; // kept: no allocation per call
        cells.clear(), faces.clear(), cells2.clear(), updGeom.clear();
        if (movedPts.size() >= 2000) return updateParallel(movedPts, geomCurrent); // (any thread count: the PM_PROF split of the work)
        ++mark;
        for (int p : movedPts)
            for (int64_t i = pcStart[p]; i < pcStart[p + 1]; ++i)
                if (markC[pcList[i]] != mark) markC[pcList[i]] = mark, cells.push_back(pcList[i]);
        optStampCells(cells);
        // centre / area vector / flatness depend on the vertices of the face only: computed again for the faces of
        // the moved points; the other faces of their cells keep their values (the same numbers would come out)
        if (!geomCurrent)
            for (int p : movedPts)
                for (int64_t i = pfStart[p]; i < pfStart[p + 1]; ++i)
                    if (markF[pfList[i]] != mark) markF[pfList[i]] = mark, updGeom.push_back(pfList[i]);
        ++mark;
        for (int c : cells)
            for (int i = cfStart[c]; i < cfStart[c + 1]; ++i)
                if (markF[cfList[i]] != mark) markF[cfList[i]] = mark, faces.push_back(cfList[i]);
        const int nFs = int(faces.size()), nCs = int(cells.size()), nG = int(updGeom.size());
        for (int f : faces) countFace(f, -1);
        for (int c : cells) negVol -= !(vol[c] > 0);
        {
        ParScope ps_(nFs, 500);
#pragma omp parallel num_threads(ompThreadsFor(nFs, 500))
        {
#pragma omp for schedule(static)
            for (int i = 0; i < nG; ++i) faceGeom(pm.pts, pm.faces[updGeom[i]], fC[updGeom[i]], fS[updGeom[i]], &flat[updGeom[i]]);
#pragma omp for schedule(static)
            for (int i = 0; i < nCs; ++i) cellGeom(cells[i]);
        }
        }
        for (int c : cells) negVol += !(vol[c] > 0);
        ++mark;
        evalFaces(faces.data(), nFs);
        for (int f : faces)
        {
            countFace(f, 1);
            for (int c : {pm.owner[f], f < nI ? pm.neigh[f] : -1})
                if (c >= 0 && markC[c] != mark) markC[c] = mark, cells2.push_back(c);
        }
        for (int c : cells2) nBadCells -= bad[c];
        flagCells(cells2.data(), int(cells2.size()));
        for (int c : cells2) nBadCells += bad[c];
        for (int p : movedPts) seen[p] = pm.pts[p];
        // orthogonal quality: a cell outside cells2 has no face whose geometry changed and no face neighbour whose
        // centre changed (such a neighbour is in 'cells', the shared face in 'faces'), so its value stands
        if (!oq.empty())
            for (int c : cells2)
                if (!oqStale[c]) oqStale[c] = 1, oqDirty.push_back(c);
    }
    // points that were moved without update() (compared bit by bit with the positions of the current data)
    // fingerprint of the topology (PM_VERIFY self-check: a tracker must never outlive a change of faces / cells)
    uint64_t topo0 = 0;
    uint64_t topoHash() const
    {
        uint64_t h = 1469598103934665603ull;
        auto mix = [&](uint64_t x) { h = (h ^ x) * 1099511628211ull; };
        for (size_t f = 0; f < pm.faces.size(); ++f)
        {
            mix(uint64_t(pm.owner[f])), mix(f < pm.neigh.size() ? uint64_t(pm.neigh[f]) : ~0ull), mix(pm.faces[f].size());
            for (int v : pm.faces[f]) mix(uint64_t(v));
        }
        return h;
    }
    void sync()
    {
        if (int(pm.pts.size()) != nP || int(pm.faces.size()) != nF || pm.nCells != nC || pm.nInternal() != nI ||
            (std::getenv("PM_VERIFY") && topoHash() != topo0))
            throw std::runtime_error("internal error: the mesh topology changed under a quality tracker");
        syncPts.clear();
        {
            // moved points in ascending order: parallel blocks, concatenated in block order
            const int nT = ompThreadsFor(nP, 50000);
            std::vector<std::vector<int>> part(std::max(1, nT));
            forBlocks(nP, nT, [&](int t, long p0, long p1) {
                std::vector<int> loc; // local: no shared vector header written in the loop (false sharing)
                for (long p = p0; p < p1; ++p)
                    if (std::memcmp(&pm.pts[p], &seen[p], sizeof(Vec3)) != 0) loc.push_back(int(p));
                part[t].swap(loc);
            });
            for (auto& v : part) syncPts.insert(syncPts.end(), v.begin(), v.end());
        }
        if (!syncPts.empty()) update(syncPts);
    }
    // checkQuality(pm, no, sk) of the mesh as it is now
    Quality check(double no, double sk)
    {
        sync();
        setLimits(no, sk);
        return make();
    }
    void check(double no, double sk, Quality& out)
    {
        sync();
        setLimits(no, sk);
        make(out);
    }
    // Orthogonal quality of one cell with exactly the operations of orthogonalQuality(): that function runs over the
    // faces in ascending order, so every cell sees its faces in ascending order (cfList is ascending) and takes,
    // as owner, min(q, cos to the face centre) then min(q, cos to the neighbour centre), as neighbour
    // min({q, cos to the owner-neighbour direction, cos of the reversed area vector to the face centre}).
    // The cell centres are those of cellGeom (same sums in the same order as orthogonalQuality).
    double orthoCell(int c) const
    {
        // cosv(a, b) = dot(a, b) / (|a| |b| + 1e-300) with |a| = |S| given (|-S| = |S| bit for bit: the squares are equal)
        auto cosv = [](const Vec3& a, double magA, const Vec3& b) { return dot(a, b) / (magA * mag(b) + 1e-300); };
        double q = 1.0;
        for (int i = cfStart[c]; i < cfStart[c + 1]; ++i)
        {
            const int f = cfList[i], o = pm.owner[f];
            const double mS = mag(fS[f]);
            if (o == c)
            {
                q = std::min(q, cosv(fS[f], mS, fC[f] - cC[o]));
                if (f < nI) q = std::min(q, cosv(fS[f], mS, cC[pm.neigh[f]] - cC[o]));
            }
            else
            {
                const double cc = cosv(fS[f], mS, cC[c] - cC[o]);
                q = std::min({q, cc, cosv(-1.0 * fS[f], mS, fC[f] - cC[c])});
            }
        }
        return q;
    }
    // per-cell orthogonal quality of the current data (call sync() first when points may have moved)
    const std::vector<double>& orthoCells()
    {
        if (oq.empty() && nC > 0)
        {
            oq.resize(nC), oqStale.assign(nC, 0);
#pragma omp parallel for num_threads(ompThreadsFor(nC, 1000)) schedule(static)
            for (int c = 0; c < nC; ++c) oq[c] = orthoCell(c);
        }
        else
        {
            const int n = int(oqDirty.size());
            ParScope ps_(n, 1000);
#pragma omp parallel for num_threads(ompThreadsFor(n, 1000)) schedule(static)
            for (int i = 0; i < n; ++i) oq[oqDirty[i]] = orthoCell(oqDirty[i]), oqStale[oqDirty[i]] = 0; // (a set: one writer per cell)
            oqDirty.clear();
        }
        return oq;
    }
    // the full result, identical to checkQuality(pm, maxNO, maxSkew)
    Quality make() const
    {
        Quality q;
        make(q);
        return q;
    }
    // the same into q (every field is set; its arrays are reused: no allocation once they have the size)
    void make(Quality& q) const
    {
        q.bad = bad, q.warp = warp, q.tet = tet;
        q.negVol = negVol, q.negPyr = negPyr, q.nNonOrtho = nNonOrtho, q.nSkew = nSkew, q.nWarp = nWarp, q.nFaceTet = nFaceTet;
        q.nBadCells = nBadCells, q.orderErr = orderErr0, q.nFewFaces = nFewFaces;
        q.badFace.resize(nF);
        // per cell / per face (independent entries): in parallel; every reduction below serially in the order of checkQuality
#pragma omp parallel for num_threads(ompThreadsFor(nC, 20000)) schedule(static)
        for (int c = 0; c < nC; ++c)
            if (oaStale[c]) cellOA(c), oaStale[c] = 0;
#pragma omp parallel for num_threads(ompThreadsFor(nF, 20000)) schedule(static)
        for (int f = 0; f < nF; ++f)
        {
            const unsigned char b = ff[f];
            q.badFace[f] = (b & (FPO | FPN)) ? 2 : (b & FNO) ? 1 : (b & FSK) ? 3 : 0;
        }
        // min / max: per block in index order, the blocks combined in block order.  std::min(a, b) / std::max(a, b)
        // keep 'a' when b is NaN and the start values are numbers, so a NaN never enters and the result is the value
        // of the serial loop in any blocking.  The two sums stay serial (floating-point order).
        q.vTot = 0;
        for (int c = 0; c < nC; ++c) q.vTot += vol[c];
        double sum = 0;
        for (int f = 0; f < nI; ++f) sum += ang[f];
        q.nonOrthAvg = sum / std::max(1, nI);
        struct MM
        {
            double flatMin = 1, vMin = 1e300, vMax = 0, openMax = 0, aspectMax = 0, nonOrthMax = 0, skewMax = 0;
        };
        const int nT = ompThreadsFor(std::max(nF, nC), 50000);
        std::vector<MM> part(std::max(1, nT));
        forBlocks(nT, nT, [&](int t, long, long) {
            MM m;
            for (long f = long(int64_t(nF) * t / nT), e = long(int64_t(nF) * (t + 1) / nT); f < e; ++f)
            {
                m.flatMin = std::min(m.flatMin, flat[f]);
                if (f < nI) m.nonOrthMax = std::max(m.nonOrthMax, ang[f]);
                m.skewMax = std::max(m.skewMax, skew[f]);
            }
            for (long c = long(int64_t(nC) * t / nT), e = long(int64_t(nC) * (t + 1) / nT); c < e; ++c)
            {
                m.vMin = std::min(m.vMin, vol[c]);
                m.vMax = std::max(m.vMax, vol[c]);
                m.openMax = std::max(m.openMax, openC[c]);
                if (vol[c] > 0) m.aspectMax = std::max(m.aspectMax, aspC[c]);
            }
            part[t] = m;
        });
        q.flatMin = 1, q.vMin = 1e300, q.vMax = 0, q.openMax = 0, q.aspectMax = 0, q.nonOrthMax = 0, q.skewMax = 0;
        for (const MM& m : part)
        {
            q.flatMin = std::min(q.flatMin, m.flatMin), q.vMin = std::min(q.vMin, m.vMin), q.vMax = std::max(q.vMax, m.vMax);
            q.openMax = std::max(q.openMax, m.openMax), q.aspectMax = std::max(q.aspectMax, m.aspectMax);
            q.nonOrthMax = std::max(q.nonOrthMax, m.nonOrthMax), q.skewMax = std::max(q.skewMax, m.skewMax);
        }
    }
};

// Parallel execution of the items 0 .. nA-1 with the outcome of the serial order 0, 1, 2, ...: item a waits for
// the items pred[predStart[a] .. predStart[a+1]) (all smaller than a).  The caller lists there, for every item,
// the earlier items whose data it reads or writes (transitively is enough: a chain of predecessors orders two
// items as well); items that are not ordered this way touch disjoint data and may run at the same time.  So
// every item sees exactly the data it sees in the serial loop, for any number of threads and any interleaving.
// fn(a, thread): thread = 0 .. nT-1.
template <class Fn>
static void runOrdered(int nA, const std::vector<int>& predStart, const std::vector<int>& pred, int nT, Fn&& fn)
{
    std::vector<int> succStart(nA + 1, 0), succ(pred.size());
    for (int x : pred) succStart[x + 1]++;
    for (int a = 0; a < nA; ++a) succStart[a + 1] += succStart[a];
    {
        std::vector<int> fill(succStart.begin(), succStart.end() - 1);
        for (int a = 0; a < nA; ++a)
            for (int i = predStart[a]; i < predStart[a + 1]; ++i) succ[fill[pred[i]]++] = a;
    }
    // ready queue (each item enters it exactly once): slot[i] = the i-th ready item, -1 until set
    std::unique_ptr<std::atomic<int>[]> waitFor(new std::atomic<int>[nA]), slot(new std::atomic<int>[nA]);
    std::atomic<int> head(0), tail(0);
    for (int a = 0; a < nA; ++a) slot[a].store(-1, std::memory_order_relaxed);
    for (int a = 0; a < nA; ++a)
    {
        waitFor[a].store(predStart[a + 1] - predStart[a], std::memory_order_relaxed);
        if (predStart[a + 1] == predStart[a]) slot[tail.fetch_add(1)].store(a, std::memory_order_relaxed);
    }
#pragma omp parallel num_threads(nT)
    {
#ifdef _OPENMP
        const int thread = omp_get_thread_num();
#else
        const int thread = 0;
#endif
        for (int spins = 0;;)
        {
            int h = head.load();
            if (h >= nA) break; // every item taken
            const int a = slot[h].load(std::memory_order_acquire);
            if (a < 0 || !head.compare_exchange_weak(h, h + 1))
            {
                if (a < 0 && ++spins > 64) std::this_thread::yield(), spins = 0;
                continue;
            }
            spins = 0;
            fn(a, thread);
            for (int i = succStart[a]; i < succStart[a + 1]; ++i)
                if (waitFor[succ[i]].fetch_sub(1, std::memory_order_acq_rel) == 1)
                    slot[tail.fetch_add(1)].store(succ[i], std::memory_order_release);
        }
    }
}

// Morton (Z-order) keys (18 bits per axis in the bounding box of the given nodes) of the given nodes, as (key, node)
// pairs: a deterministic, spatially coherent order for the tiles of the coloured passes
static std::vector<std::pair<uint64_t, int>> mortonKeys(const std::vector<Vec3>& pts, const std::vector<int>& nodes)
{
    Vec3 lo{1e300, 1e300, 1e300}, hi{-1e300, -1e300, -1e300};
    for (int i : nodes)
    {
        const Vec3& p = pts[i];
        lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)}, hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)};
    }
    const double ext = std::max({hi.x - lo.x, hi.y - lo.y, hi.z - lo.z, 1e-300});
    auto spread = [](uint64_t x) { // 21 bits -> every third bit
        x &= 0x1fffff;
        x = (x | x << 32) & 0x1f00000000ffffull, x = (x | x << 16) & 0x1f0000ff0000ffull, x = (x | x << 8) & 0x100f00f00f00f00full;
        x = (x | x << 4) & 0x10c30c30c30c30c3ull, x = (x | x << 2) & 0x1249249249249249ull;
        return x;
    };
    const int n = int(nodes.size());
    std::vector<std::pair<uint64_t, int>> key(n);
    const int nT = ompThreadsFor(n, 20000);
    (void)nT;
    ParScope ps(n, 20000);
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int i = 0; i < n; ++i)
    {
        const Vec3& p = pts[nodes[i]];
        auto q = [&](double v, double l) { return uint64_t(std::min(262143.0, std::max(0.0, (v - l) / ext * 262143.0))); };
        key[i] = {spread(q(p.x, lo.x)) | spread(q(p.y, lo.y)) << 1 | spread(q(p.z, lo.z)) << 2, nodes[i]}; // 54 bits
    }
    return key;
}

// Tile schedule for the coloured point-motion passes (class B: the visit order changes).  The nodes that may move
// are sorted along a Morton curve of their start positions and cut into tiles of kTileNodes consecutive nodes
// (spatially compact; the partition does not depend on the thread count).  Two tiles are adjacent when a node of
// one shares a cell (or, with 'ring2', a cell or a face neighbour of a cell) with a node of the other; the tiles are
// coloured greedily in tile order (smallest colour not used by an adjacent tile).  A pass then runs colour after
// colour; the tiles of one colour touch disjoint data and run in parallel, each tile sequentially in Morton order.
// The outcome is that of the sequential pass in the order (tile colour, tile, Morton position) - deterministic and
// independent of the thread count.
static const int kTileNodes = 512;
struct TileSchedule
{
    std::vector<int> tileOf;  // per node: tile, -1 = not schedulable (fixed)
    std::vector<int> colour;  // per tile
    std::vector<int> rank;    // per node: position in the Morton order of the schedulable nodes
    std::vector<int> nodes;   // the schedulable nodes (as given)
    int nTiles = 0, nColours = 0;
};
// cellsOf(p, fn): fn(c) for every cell whose data the visit of p touches (duplicates allowed)
// ts: may hold an earlier schedule of the same points (its per-node arrays are reused: no O(points) work per call)
template <class CellsOf>
static void buildTileSchedule(TileSchedule& ts, const std::vector<Vec3>& pts, const std::vector<int>& nodes, CellsOf&& cellsOf)
{
    const int nP = int(pts.size());
    if (int(ts.tileOf.size()) != nP) ts.tileOf.assign(nP, -1), ts.rank.assign(nP, -1), ts.nodes.clear();
    for (int p : ts.nodes) ts.tileOf[p] = -1, ts.rank[p] = -1;
    ts.nodes = nodes, ts.nColours = 0;
    std::vector<std::pair<uint64_t, int>> ord = mortonKeys(pts, nodes);
    parallelSort(ord); // unique pairs
    const int nM = int(ord.size());
    for (int i = 0; i < nM; ++i) ts.tileOf[ord[i].second] = i / kTileNodes, ts.rank[ord[i].second] = i;
    ts.nTiles = (nM + kTileNodes - 1) / kTileNodes;
    // (cell, tile) pairs of the nodes -> the tiles meeting in a cell are adjacent
    std::vector<std::pair<int, int>> ct;
    {
        const int nT = ompThreadsFor(nM, 20000);
        std::vector<std::vector<std::pair<int, int>>> part(nT);
        ParScope ps(nM, 20000);
        forBlocks(nM, nT, [&](int t, long i0, long i1) {
            for (long i = i0; i < i1; ++i)
            {
                const int p = ord[i].second, tl = ts.tileOf[p];
                cellsOf(p, [&](int c) { part[t].push_back({c, tl}); });
            }
            std::sort(part[t].begin(), part[t].end());
            part[t].erase(std::unique(part[t].begin(), part[t].end()), part[t].end());
        });
        for (auto& v : part) ct.insert(ct.end(), v.begin(), v.end());
    }
    parallelSort(ct);
    ct.erase(std::unique(ct.begin(), ct.end()), ct.end());
    std::vector<std::pair<int, int>> edge;
    for (size_t i = 0; i < ct.size();)
    {
        size_t j = i;
        while (j < ct.size() && ct[j].first == ct[i].first) ++j;
        for (size_t a = i; a < j; ++a)
            for (size_t b = a + 1; b < j; ++b) edge.push_back({ct[a].second, ct[b].second}), edge.push_back({ct[b].second, ct[a].second});
        i = j;
    }
    std::vector<std::pair<int, int>>().swap(ct);
    parallelSort(edge);
    edge.erase(std::unique(edge.begin(), edge.end()), edge.end());
    ts.colour.assign(ts.nTiles, -1);
    std::vector<int> stamp;
    size_t e = 0;
    for (int t = 0; t < ts.nTiles; ++t)
    {
        const size_t e0 = e;
        while (e < edge.size() && edge[e].first == t) ++e;
        for (size_t k = e0; k < e; ++k)
        {
            const int c = ts.colour[edge[k].second];
            if (c < 0) continue;
            if (int(stamp.size()) <= c) stamp.resize(c + 1, -1);
            stamp[c] = t;
        }
        int c = 0;
        while (c < int(stamp.size()) && stamp[c] == t) ++c;
        ts.colour[t] = c, ts.nColours = std::max(ts.nColours, c + 1);
    }
}
// The same schedule (bit for bit: the same tiles, adjacency and colours) from the nodes of every cell instead of the
// cells of every node: nodesOfCell(c, fn) calls fn(v) for the vertices of cell c (any order, duplicates allowed; it
// must list every schedulable node of c, other vertices are ignored).  Two tiles are adjacent when a cell holds nodes
// of both - the adjacency of buildTileSchedule - but the pairs are found per cell in parallel blocks, without the
// global sort of all (cell, tile) pairs.
template <class NodesOfCell>
static void buildTileScheduleCells(TileSchedule& ts, const std::vector<Vec3>& pts, const std::vector<int>& nodes, int nCells, NodesOfCell&& nodesOfCell)
{
    const int nP = int(pts.size());
    if (int(ts.tileOf.size()) != nP) ts.tileOf.assign(nP, -1), ts.rank.assign(nP, -1), ts.nodes.clear();
    for (int p : ts.nodes) ts.tileOf[p] = -1, ts.rank[p] = -1;
    ts.nodes = nodes, ts.nColours = 0;
    std::vector<std::pair<uint64_t, int>> ord = mortonKeys(pts, nodes);
    {
        ParScope ps(long(nodes.size()), 50000); // (PM_PROF diagnostics only)
        parallelSort(ord); // unique pairs
    }
    const int nM = int(ord.size());
#pragma omp parallel for num_threads(ompThreadsFor(nM, 20000)) schedule(static)
    for (int i = 0; i < nM; ++i) ts.tileOf[ord[i].second] = i / kTileNodes, ts.rank[ord[i].second] = i;
    ts.nTiles = (nM + kTileNodes - 1) / kTileNodes;
    std::vector<std::pair<int, int>> edge;
    {
        const int nT = ompThreadsFor(nCells, 20000);
        std::vector<std::vector<std::pair<int, int>>> part(nT);
        ParScope ps(nCells, 20000);
        forBlocks(nCells, nT, [&](int t, long c0, long c1) {
            std::vector<int> tl;
            std::vector<std::pair<int, int>> e; // local: no shared vector header written in the loop (false sharing)
            for (long c = c0; c < c1; ++c)
            {
                tl.clear();
                nodesOfCell(int(c), [&](int v) {
                    const int x = ts.tileOf[v];
                    if (x >= 0) tl.push_back(x);
                });
                if (tl.size() < 2) continue;
                std::sort(tl.begin(), tl.end());
                tl.erase(std::unique(tl.begin(), tl.end()), tl.end());
                for (size_t a = 0; a < tl.size(); ++a)
                    for (size_t b = a + 1; b < tl.size(); ++b) e.push_back({tl[a], tl[b]}), e.push_back({tl[b], tl[a]});
            }
            std::sort(e.begin(), e.end());
            e.erase(std::unique(e.begin(), e.end()), e.end());
            part[t].swap(e);
        });
        size_t n = 0;
        for (auto& v : part) n += v.size();
        edge.reserve(n);
        for (auto& v : part) edge.insert(edge.end(), v.begin(), v.end());
    }
    parallelSort(edge);
    edge.erase(std::unique(edge.begin(), edge.end()), edge.end());
    ts.colour.assign(ts.nTiles, -1);
    std::vector<int> stamp;
    size_t e = 0;
    for (int t = 0; t < ts.nTiles; ++t)
    {
        const size_t e0 = e;
        while (e < edge.size() && edge[e].first == t) ++e;
        for (size_t k = e0; k < e; ++k)
        {
            const int c = ts.colour[edge[k].second];
            if (c < 0) continue;
            if (int(stamp.size()) <= c) stamp.resize(c + 1, -1);
            stamp[c] = t;
        }
        int c = 0;
        while (c < int(stamp.size()) && stamp[c] == t) ++c;
        ts.colour[t] = c, ts.nColours = std::max(ts.nColours, c + 1);
    }
}
// The visit order of a pass over 'active' (any subset of the schedulable nodes): out = positions in 'active' sorted
// by (tile colour, tile, Morton rank); colStart[k] .. colStart[k+1] = colour k, tileStart = start of every tile run.
static void tileOrder(const TileSchedule& ts, const std::vector<int>& active, std::vector<int>& out, std::vector<int>& colStart, std::vector<int>& runStart)
{
    const int nA = int(active.size());
    std::vector<std::pair<uint64_t, int>> k(nA);
    const int nT = ompThreadsFor(nA, 20000);
    {
        ParScope ps(nA, 20000);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int a = 0; a < nA; ++a)
        {
            const int p = active[a], t = ts.tileOf[p];
            k[a] = {uint64_t(ts.colour[t]) << 50 | uint64_t(ts.rank[p]), a}; // rank orders tiles too (tile = rank / kTileNodes)
        }
    }
    {
        ParScope ps(nA, 50000); // (PM_PROF diagnostics only)
        parallelSort(k);
    }
    out.resize(nA);
    colStart.assign(ts.nColours + 1, 0);
    runStart.clear();
    // positions in parallel; colour starts by the sorted colour keys (first position of each colour); run starts:
    // positions where the tile changes, collected per block in order
    std::vector<std::vector<int>> runPart(nT);
    {
        ParScope ps(nA, 20000);
        forBlocks(nA, nT, [&](int b, long i0, long i1) {
            std::vector<int> r; // local: no shared vector header written in the loop (false sharing)
            for (long il = i0; il < i1; ++il)
            {
                const int i = int(il);
                out[i] = k[i].second;
                if (i == 0 || ts.tileOf[active[k[i - 1].second]] != ts.tileOf[active[k[i].second]]) r.push_back(i);
            }
            runPart[b].swap(r);
        });
    }
    for (auto& r : runPart) runStart.insert(runStart.end(), r.begin(), r.end());
    runStart.push_back(nA);
    for (int c = 0; c <= ts.nColours; ++c) // colStart[c] = number of entries with a colour below c
        colStart[c] = int(std::lower_bound(k.begin(), k.end(), std::pair<uint64_t, int>(uint64_t(c) << 50, -1)) - k.begin());
}
// ======================================================= quality optimiser
//
// Local, quality-driven point relocation ("untangling" smoother).  Points of the cells that fail
// a limit are moved along the numerical gradient of a penalty built from exactly the quantities
// the check uses: non-orthogonality, skewness and face-pyramid orientation.  A move is accepted
// only if the penalty of all faces it influences decreases, so the mesh never gets worse.
// Boundary points stay where they are (they lie on the CAD).
struct QualityOptimizer
{
    PolyMesh& pm;
    double maxNO, maxSkew;
    double minFlat = 0.75; // faces flatter than this are not penalised
    double tetWeight = 1;  // weight of the decomposition-tet terms relative to the limits
    double pyrMin = 0.05;  // face pyramids flatter than this (cosine between face normal and centre -> face centre) are penalised
    double softNO = 0;     // > 0: non-orthogonality above this many degrees is penalised softly (face-tet polish, v28)
    int nF, nI, nC, nP;
    const std::vector<int>&cfStart, &cfList; // from the tracker (point rows: 64-bit starts, v33.3)
    const std::vector<int64_t>& pcStart;
    const std::vector<int>& pcList;
    const std::vector<int64_t>& pfStart;
    const std::vector<int>& pfList;
    // The geometry is the tracker's own (no copies): face centres / area vectors / flatness and cell centres.  A
    // visit overwrites the face data of the faces of its point with trial values and leaves them equal to
    // faceGeom of the final position (accepted: commit; rejected: restore), and commit writes the cell centres
    // exactly as the tracker's cellGeom does - so after a sweep the tracker's geometry is that of the current
    // points, and its update(movedPts) only has to renew volumes, angles, flags and counts.
    std::vector<Vec3>&cC, &fC, &fS;
    std::vector<double>& fFlat;
    std::vector<char> fValid; // fC/fS/fFlat match the current point positions (always, between two visits)
    std::vector<int> movedPts; // points moved by the last sweep
    // per-thread working data of eval(): the trial centres of the cells of the point (a handful,
    // looked up linearly) and the faces it influences; one cache line set per thread (lastVol is written by every
    // centre() call: without the alignment it shared a line with the vector headers of the next thread's scratch)
    // What the penalty reads of a face whose points do not move during a visit (every touched face without the
    // visited point): the flatness term, |S|, the unit normal (boundary faces), vertex - face centre, the fan
    // triangle normals about the face centre with their lengths, and the triangle normals of faceTetBest for every
    // base vertex - each stored exactly as the expression in evalImpl / faceTetBest computes it, so a penalty with the
    // cache is the penalty without it bit for bit (PM_VERIFY compares them).  Off: PM_OPT_ONBELLEK=0.
    struct FaceCache
    {
        double flatTerm = 0, magS = 0;
        Vec3 nrm;
        int off = 0, tbOff = 0; // first entry in rel / fanN / fanA, in tbN
    };
    static bool cacheOn()
    {
        static const bool on = [] {
            const char* e = std::getenv("PM_OPT_ONBELLEK");
            return !(e && e[0] == '0');
        }();
        return on;
    }
    // faceTetBest with the triangle normals given: nt[b * (n - 2) + k - 1] = the normal of base vertex b, step k
    static double faceTetBestCached(const std::vector<Vec3>& pts, const FaceView& f, const Vec3* nt, const Vec3& Co, const Vec3* Cn, double sMag, double enough)
    {
        const int n = int(f.size());
        double best = -1e300;
        for (int b = 0; b < n; ++b)
        {
            const Vec3& pb = pts[f[b]];
            const Vec3 ro = pb - Co, rn = Cn ? *Cn - pb : Vec3{};
            const double lo = 2 * sMag * mag(ro) + 1e-300, ln = 2 * sMag * mag(rn) + 1e-300;
            double mn = 1e300;
            const Vec3* row = nt + size_t(b) * size_t(n - 2);
            for (int k = 1; k < n - 1 && mn > best; ++k)
            {
                const Vec3& t = row[k - 1];
                mn = std::min(mn, dot(t, ro) / lo);
                if (Cn) mn = std::min(mn, dot(t, rn) / ln);
            }
            best = std::max(best, mn);
            if (best >= enough) break;
        }
        return best;
    }
    struct alignas(64) Scratch
    {
        std::vector<int> lc;
        std::vector<Vec3> lC;
        std::vector<int> touched;
        double lastVol = 0;
        // per touched face without the visited point (FaceCache), filled by prepare()
        std::vector<char> hasP;
        std::vector<FaceCache> fcache;
        std::vector<Vec3> rel, fanN, tbN;
        std::vector<double> fanA;
    };
    std::vector<Scratch> scratch;
    std::vector<int> last; // sweep schedule (parallel runs only)
    std::vector<char> pointMoved;
    QualityTracker& trk;        // visit records (QualityTracker::optRecs)
    std::vector<char> outcome;  // per active point of the sweep: 0 moved, 1 zero penalty, 2 no step found, 3 skipped (record)
    std::vector<int> recOf;     // per active point: its usable record in trk.optRecs, -1 none
    bool stamped = false;       // the last sweep ran with records: its commits stamped the cells of the moved points
    // PM_PROF (diagnostics only): wall seconds of the sweeps of this optimiser - dependency lists, the ordered run,
    // and the visits themselves summed over the threads (run wall x threads - visits = waiting for predecessors)
    double profDag = 0, profRun = 0, profVisit = 0;
    long profSweeps = 0, profItems = 0;
    static bool recordsOn()
    {
        static const bool on = [] {
            const char* e = std::getenv("PM_OPT_KAYIT");
            return !(e && e[0] == '0');
        }();
        return on;
    }

    // the tracker must hold the geometry of the current points (after its construction, update() or sync())
    QualityOptimizer(PolyMesh& m, QualityTracker& T, double no, double sk)
        : pm(m), maxNO(no), maxSkew(sk), cfStart(T.cfStart), cfList(T.cfList), pcStart(T.pcStart), pcList(T.pcList),
          pfStart(T.pfStart), pfList(T.pfList), cC(T.cC), fC(T.fC), fS(T.fS), fFlat(T.flat), trk(T)
    {
        nF = int(pm.faces.size()), nI = pm.nInternal(), nC = pm.nCells, nP = int(pm.pts.size());
        fValid.assign(nF, 1);
        scratch.resize(1);
    }
    // the faces of point p no longer match its position
    void invalidate(int p)
    {
        for (int64_t i = pfStart[p]; i < pfStart[p + 1]; ++i) fValid[pfList[i]] = 0;
    }
    // the faces of point p again (after a rejected trial the point is back at its place)
    void restore(int p)
    {
        for (int64_t i = pfStart[p]; i < pfStart[p + 1]; ++i)
        {
            const int f = pfList[i];
            faceGeom(pm.pts, pm.faces[f], fC[f], fS[f], &fFlat[f]), fValid[f] = 1;
        }
    }
    // cell centre exactly as in checkQuality
    Vec3 centre(int c, Scratch& sc)
    {
        Vec3 est;
        const int b = cfStart[c], e = cfStart[c + 1];
        for (int i = b; i < e; ++i)
        {
            const int f = cfList[i];
            if (!fValid[f]) faceGeom(pm.pts, pm.faces[f], fC[f], fS[f], &fFlat[f]), fValid[f] = 1;
            est = est + fC[f];
        }
        est = (1.0 / std::max(1, e - b)) * est;
        double vol = 0;
        Vec3 cc;
        for (int i = b; i < e; ++i)
        {
            const int f = cfList[i];
            const double pv = (pm.owner[f] == c ? 1.0 : -1.0) * dot(fS[f], fC[f] - est) / 3.0;
            vol += pv;
            cc = cc + pv * (0.75 * fC[f] + 0.25 * est);
        }
        sc.lastVol = vol;
        return vol > 0 ? (1.0 / vol) * cc : est;
    }
    static double sq(double x) { return x * x; }
    static bool verifyOpt()
    {
        static const bool on = std::getenv("PM_VERIFY") != nullptr;
        return on;
    }
    // the cells of p and the faces they influence (ascending, unique): topology only, once per visit
    void prepare(int p, Scratch& sc)
    {
        auto& touched = sc.touched;
        touched.clear(), sc.lc.clear();
        for (int64_t i = pcStart[p]; i < pcStart[p + 1]; ++i)
        {
            const int c = pcList[i];
            sc.lc.push_back(c);
            for (int k = cfStart[c]; k < cfStart[c + 1]; ++k) touched.push_back(cfList[k]);
        }
        std::sort(touched.begin(), touched.end());
        touched.erase(std::unique(touched.begin(), touched.end()), touched.end());
        sc.lC.resize(sc.lc.size());
        if (!cacheOn()) return;
        // the touched faces with p (its face row is ascending, like 'touched'), then the cache of the others
        const size_t nTc = touched.size();
        sc.hasP.assign(nTc, 0), sc.fcache.resize(nTc);
        {
            size_t j = 0;
            for (int64_t i = pfStart[p]; i < pfStart[p + 1]; ++i)
            {
                const int f = pfList[i];
                while (j < nTc && touched[j] < f) ++j;
                if (j < nTc && touched[j] == f) sc.hasP[j] = 1;
            }
        }
        size_t nRel = 0, nTb = 0;
        for (size_t j = 0; j < nTc; ++j)
        {
            if (sc.hasP[j]) continue;
            const size_t n = pm.faces[touched[j]].size();
            sc.fcache[j].off = int(nRel), sc.fcache[j].tbOff = int(nTb);
            nRel += n, nTb += n > 2 ? n * (n - 2) : 0;
        }
        if (sc.rel.size() < nRel) sc.rel.resize(nRel), sc.fanN.resize(nRel), sc.fanA.resize(nRel);
        if (sc.tbN.size() < nTb) sc.tbN.resize(nTb);
        for (size_t j = 0; j < nTc; ++j)
        {
            if (sc.hasP[j]) continue;
            const int f = touched[j];
            FaceCache& fc = sc.fcache[j];
            const Vec3 &Cf = fC[f], &S = fS[f];
            {
                const double t = std::max(0.0, (minFlat - fFlat[f]) / 0.35);
                fc.flatTerm = t * t * (1 + t * t);
            }
            fc.magS = mag(S);
            fc.nrm = f < nI ? Vec3{} : unit(S);
            const auto& fv = pm.faces[f];
            const int n = int(fv.size());
            Vec3* rel = sc.rel.data() + fc.off;
            Vec3* fn = sc.fanN.data() + fc.off;
            double* fa = sc.fanA.data() + fc.off;
            for (int i = 0; i < n; ++i) rel[i] = pm.pts[fv[i]] - Cf;
            for (int i = 0; i < n; ++i)
            {
                fn[i] = cross(pm.pts[fv[i]] - Cf, pm.pts[fv[i + 1 < n ? i + 1 : 0]] - Cf);
                fa[i] = mag(fn[i]);
            }
            Vec3* tb = n > 2 ? sc.tbN.data() + fc.tbOff : nullptr;
            for (int b = 0; b < n && tb; ++b) // the triangles of faceTetBest, in its order
            {
                const Vec3& pb = pm.pts[fv[b]];
                int i1 = b + 1 < n ? b + 1 : 0;
                for (int k = 1; k < n - 1; ++k)
                {
                    const int i2 = i1 + 1 < n ? i1 + 1 : 0;
                    tb[size_t(b) * size_t(n - 2) + size_t(k - 1)] = cross(pm.pts[fv[i1]] - pb, pm.pts[fv[i2]] - pb);
                    i1 = i2;
                }
            }
        }
    }
    // penalty of everything that depends on the position of point p (after prepare(p)).
    // Reads: the positions of the points of the cells of p, the centres of these cells and of their
    // face neighbours.  Writes: the face cache of the faces of the cells of p (no other shared data).
    // 'enough': the caller only needs to know whether the result is below it.  Every term of the sum is >= 0 and
    // a floating-point sum of non-negative terms never decreases, so once the partial sum has reached 'enough'
    // the full sum is not below it either (a NaN term makes the comparison false in both cases): the rest is
    // skipped and the partial sum returned - the caller's decision is the one the full sum gives.
    double evalImpl(int p, Scratch& sc, double enough, bool useCache)
    {
        invalidate(p);
        double F = 0;
        const auto& touched = sc.touched;
        const int nLc = int(sc.lc.size());
        for (int i = 0; i < nLc; ++i)
        {
            sc.lC[i] = centre(sc.lc[i], sc);
            if (sc.lastVol <= 0) F += 1e3;
        }
        if (F >= enough) return F;
        auto C = [&](int c) -> const Vec3& {
            for (int i = 0; i < nLc; ++i)
                if (sc.lc[i] == c) return sc.lC[i];
            return cC[c];
        };
        // 0 below 85 % of a limit, 1 at the limit, growing steeply beyond it: the worst faces dominate
        auto pen = [](double ratio) {
            const double t = std::max(0.0, (ratio - 0.85) / 0.15);
            return t * t * (1 + t * t);
        };
        // cosine above which the non-orthogonality term is exactly 0 (see below); NaN: never
        const double cosNoZero = maxNO > 1 && maxNO < 180 / 0.85 ? std::cos(0.85 * maxNO * M_PI / 180.0) + 1e-6 : std::nan("");
        const double cosSoft = softNO > 0 ? std::cos(softNO * M_PI / 180.0) + 1e-6 : 2.0; // soft term exactly 0 above this cosine
        const size_t nTouched = touched.size();
        for (size_t j = 0; j < nTouched; ++j)
        {
            const int f = touched[j];
            const Vec3 &Cf = fC[f], &S = fS[f];
            const int o = pm.owner[f];
            // the centres of the two cells (C looked up once per face; the same values)
            const Vec3& Co = C(o);
            const Vec3& Cn = f < nI ? C(pm.neigh[f]) : Co;
            // a face without p: its points, centre, area vector and flatness do not change during the visit - the
            // values prepare() stored are the ones the expressions below give (FaceCache)
            const FaceCache* fc = useCache && !sc.hasP[j] ? &sc.fcache[j] : nullptr;
            const double magS = fc ? fc->magS : mag(S);
            if (fc) F += fc->flatTerm;
            else
            {
                const double t = std::max(0.0, (minFlat - fFlat[f]) / 0.35); // 1 at flatness 0.4
                F += t * t * (1 + t * t);
            }
            // decomposition tets (face-centre fan x cell centre, used by particle tracking): every
            // fan triangle must see the centres of both cells from the proper side
            {
                const auto& fv = pm.faces[f];
                const Vec3 ro = Cf - Co, rn = f < nI ? Cn - Cf : Vec3{};
                const double lo = mag(ro) + 1e-300, ln = mag(rn) + 1e-300, sMag = magS + 1e-300;
                const size_t n = fv.size();
                const Vec3* cN = fc ? sc.fanN.data() + fc->off : nullptr;
                const double* cA = fc ? sc.fanA.data() + fc->off : nullptr;
                for (size_t i = 0; i < n; ++i)
                {
                    const Vec3 nt = cN ? cN[i] : cross(pm.pts[fv[i]] - Cf, pm.pts[fv[i + 1 < n ? i + 1 : 0]] - Cf);
                    const double a = cA ? cA[i] : mag(nt);
                    if (a < 1e-4 * sMag) continue; // degenerate fan triangle
                    const double co = dot(nt, ro) / (a * lo);
                    if (co < 0.02) F += tetWeight * 50 * sq(0.02 - co);
                    if (f < nI)
                    {
                        const double cn = dot(nt, rn) / (a * ln);
                        if (cn < 0.02) F += tetWeight * 50 * sq(0.02 - cn);
                    }
                }
                Vec3 cn2;
                if (f < nI) cn2 = Cn;
                const double tb = fc ? faceTetBestCached(pm.pts, fv, sc.tbN.data() + fc->tbOff, Co, f < nI ? &cn2 : nullptr, sMag, 0.005)
                                     : faceTetBest(pm.pts, fv, Co, f < nI ? &cn2 : nullptr, sMag, 0.005);
                if (tb < 0.005) F += tetWeight * 2e3 * sq(0.005 - tb);
            }
            auto pyrM = [&](const Vec3& r) { // pyr(S, r) with |S| given (the same value)
                const double c = dot(S, r) / (magS * mag(r) + 1e-300);
                return c < pyrMin ? 4000 * sq(pyrMin - c) : 0.0;
            };
            const Vec3* rel = fc ? sc.rel.data() + fc->off : nullptr; // vertex - face centre
            if (f < nI)
            {
                const Vec3 d = Cn - Co;
                const double dS = dot(d, S);
                // pen(ang / maxNO) is exactly +0 when ang / maxNO <= 0.85 (t = max(0, <= 0) = +0), and F + 0 = F.  The
                // angle is a decreasing function of the cosine x: when x exceeds cos(0.85 maxNO) by a margin far above the
                // rounding of acos and of the division, ang / maxNO is below 0.85 and acos is not needed.
                const double x = dS / (mag(d) * magS + 1e-300);
                if (!(x > cosNoZero))
                {
                    const double ang = std::acos(std::max(-1.0, std::min(1.0, x))) * 180.0 / M_PI;
                    F += pen(ang / maxNO);
                    if (softNO > 0 && ang > softNO) F += sq((ang - softNO) / (maxNO - softNO));
                }
                else if (softNO > 0 && !(x > cosSoft))
                {
                    const double ang = std::acos(std::max(-1.0, std::min(1.0, x))) * 180.0 / M_PI;
                    if (ang > softNO) F += sq((ang - softNO) / (maxNO - softNO));
                }
                else if (verifyOpt()) // self-check of the shortcut (tests only)
                {
                    const double ang = std::acos(std::max(-1.0, std::min(1.0, x))) * 180.0 / M_PI;
                    const double pz = pen(ang / maxNO);
                    if (pz != 0 || std::signbit(pz)) throw std::runtime_error("PM_VERIFY: optimiser non-orthogonality shortcut gave a non-zero term");
                }
                Vec3 sv = Cf - (Co + (dot(Cf - Co, S) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
                Vec3 svHat = unit(sv);
                double fd = 0.2 * mag(d) + 1e-300;
                if (rel)
                    for (size_t i = 0, n = pm.faces[f].size(); i < n; ++i) fd = std::max(fd, std::abs(dot(svHat, rel[i])));
                else
                    for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(svHat, pm.pts[v] - Cf)));
                F += pen(mag(sv) / fd / maxSkew);
                F += pyrM(Cf - Co) + pyrM(Cn - Cf);
            }
            else
            {
                const Vec3 Cpf = Cf - Co, nrm = fc ? fc->nrm : unit(S);
                const Vec3 d = dot(nrm, Cpf) * nrm;
                Vec3 sv = Cpf - (dot(S, Cpf) / (dot(S, d) + 1e-300)) * d;
                Vec3 svHat = unit(sv);
                double fd = 0.4 * mag(d) + 1e-300;
                if (rel)
                    for (size_t i = 0, n = pm.faces[f].size(); i < n; ++i) fd = std::max(fd, std::abs(dot(svHat, rel[i])));
                else
                    for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(svHat, pm.pts[v] - Cf)));
                F += pen(mag(sv) / fd / maxSkew);
                F += pyrM(Cpf);
            }
            if (F >= enough) return F;
        }
        return F;
    }
    // the penalty; PM_VERIFY: with and without the per-visit face cache, bit for bit (enough = 1e300 runs both to the end)
    double eval(int p, Scratch& sc, double enough = 1e300)
    {
        if (!cacheOn()) return evalImpl(p, sc, enough, false);
        const double F = evalImpl(p, sc, enough, true);
        if (verifyOpt())
        {
            const double G = evalImpl(p, sc, enough, false);
            if (std::memcmp(&F, &G, sizeof(double)) != 0) throw std::runtime_error("PM_VERIFY: the optimiser's face cache changed a penalty");
        }
        return F;
    }
    // writes: the centres of the cells of p.  Called right after the eval() of the accepted position, which ran to
    // its end (an accepted penalty is below 'enough'): the faces of p match that position and sc.lC holds the
    // centres of the cells of p there - the values centre() would give again.
    // The cells of the moved point get the time of this visit (QualityTracker::OptRec; a >= 0: visit number of the
    // sweep).  A later visit of the sweep that reads these stamps is ordered after this one (runOrdered: the cells of
    // one are cells or face neighbours of cells of the other), and two visits that write the same cell are ordered
    // too, so every stamp read or left behind is the one of the serial sweep.
    void commit(Scratch& sc, int a = -1)
    {
        for (size_t i = 0; i < sc.lc.size(); ++i) cC[sc.lc[i]] = sc.lC[i];
        if (a >= 0)
            for (int c : sc.lc) trk.optStamp[c] = trk.optClock << 32 | int64_t(a + 1);
    }
    // a point of a cell of p, or of a face neighbour of such a cell, moved after 'time'
    bool changedSince(int p, int64_t time) const
    {
        const std::vector<int64_t>& st = trk.optStamp;
        for (int64_t i = pcStart[p]; i < pcStart[p + 1]; ++i)
        {
            const int c = pcList[i];
            if (st[c] > time) return true;
            for (int k = cfStart[c]; k < cfStart[c + 1]; ++k)
            {
                const int f = cfList[k];
                if (st[pm.owner[f]] > time || (f < nI && st[pm.neigh[f]] > time)) return true;
            }
        }
        return false;
    }
    int signature() const
    {
        const std::array<double, 6> s{maxNO, maxSkew, minFlat, tetWeight, pyrMin, softNO};
        for (size_t i = 0; i < trk.optSigs.size(); ++i)
            if (std::memcmp(trk.optSigs[i].data(), s.data(), sizeof(s)) == 0) return int(i);
        trk.optSigs.push_back(s);
        return int(trk.optSigs.size()) - 1;
    }
    // before a sweep: the usable record of every active point (same limits; same step length when one was read)
    bool recordsBegin(const std::vector<int>& active, const std::vector<double>& len)
    {
        const int nA = int(active.size());
        if (!recordsOn() || !std::is_sorted(active.begin(), active.end())) return false;
        if (trk.optStamp.empty()) trk.optStamp.assign(size_t(nC), 0);
        ++trk.optClock; // the time of this sweep
        const int sig = signature();
        outcome.assign(size_t(nA), 0), recOf.assign(size_t(nA), -1);
        const auto& R = trk.optRecs;
        size_t r = 0;
        for (int a = 0; a < nA; ++a)
        {
            const int p = active[a];
            while (r < R.size() && R[r].p < p) ++r;
            if (r < R.size() && R[r].p == p && R[r].sig == sig && (R[r].len < 0 || std::memcmp(&R[r].len, &len[p], sizeof(double)) == 0)) recOf[a] = int(r);
        }
        return true;
    }
    // after a sweep (before the tracker's update): the records of the active points renewed
    void recordsEnd(const std::vector<int>& active, const std::vector<double>& len)
    {
        const int nA = int(active.size());
        const int sig = signature();
        std::vector<QualityTracker::OptRec> out;
        const auto& R = trk.optRecs;
        out.reserve(R.size() + size_t(nA));
        size_t r = 0;
        for (int a = 0; a < nA; ++a)
        {
            const int p = active[a];
            while (r < R.size() && R[r].p < p) out.push_back(R[r++]);
            const bool had = r < R.size() && R[r].p == p;
            const char o = outcome[a];
            trk.optVisits++;
            const int64_t now = trk.optClock << 32 | int64_t(a + 1);
            if (o == 3) out.push_back(R[r]), trk.optSkipped++;
            else if (o == 1) out.push_back({p, sig, now, -1.0}), trk.optZero++;
            else if (o == 2) out.push_back({p, sig, now, len[p]}), trk.optStuck++;
            else trk.optMoved++;
            if (had) ++r;
        }
        while (r < R.size()) out.push_back(R[r++]);
        trk.optRecs.swap(out);
    }
    // one sweep over the given points (ascending, Gauss-Seidel); returns the number of accepted moves.
    // Parallel version, identical to the serial order: the visit of point p reads and writes only
    // data of the cells of p and of their face neighbours (see eval / commit), so two visits commute
    // unless a cell of one is a cell, or a face neighbour of a cell, of the other.  A visit waits for
    // the earlier (in the serial order) conflicting visits: for every cell c among the cells of p and
    // their face neighbours, for the last earlier point that has c among its cells (those points are
    // ordered among themselves the same way).  So every visit sees exactly the data it sees in the
    // serial sweep, for any number of threads and any interleaving.
    int sweep(const std::vector<int>& active, const std::vector<double>& len)
    {
        movedPts.clear();
        const int nA = int(active.size());
        const int nT = ompThreadsFor(nA, 64);
        const auto tProf0 = std::chrono::steady_clock::now();
        const bool rec = recordsBegin(active, len);
        stamped = rec;
        if (nT <= 1)
        {
            int moved = 0;
            for (int a = 0; a < nA; ++a)
                if (visit(active[a], len, scratch[0], rec ? a : -1)) ++moved, movedPts.push_back(active[a]);
            if (rec) recordsEnd(active, len);
            return moved;
        }
        if (int(scratch.size()) < nT) scratch.resize(nT);
        // dependency graph: last[c] = the last point so far that has c among its cells
        last.assign(nC, -1), pointMoved.assign(nA, 0);
        std::vector<int> pred, predStart(nA + 1, 0);
        for (int a = 0; a < nA; ++a)
        {
            const int p = active[a], b = int(pred.size());
            for (int64_t i = pcStart[p]; i < pcStart[p + 1]; ++i)
            {
                const int c = pcList[i];
                for (int k = cfStart[c]; k < cfStart[c + 1]; ++k)
                {
                    const int f = cfList[k];
                    if (last[pm.owner[f]] >= 0) pred.push_back(last[pm.owner[f]]); // owner or neighbour is c
                    if (f < nI && last[pm.neigh[f]] >= 0) pred.push_back(last[pm.neigh[f]]);
                }
            }
            std::sort(pred.begin() + b, pred.end());
            pred.erase(std::unique(pred.begin() + b, pred.end()), pred.end());
            if (pred.size() > size_t(0x7fffffff)) throw std::length_error("sweep dependency list: more than 2^31 entries"); // (int CSR, v33.3 guard)
            predStart[a + 1] = int(pred.size());
            for (int64_t i = pcStart[p]; i < pcStart[p + 1]; ++i) last[pcList[i]] = a;
        }
        if (!profTimers()) runOrdered(nA, predStart, pred, nT, [&](int a, int thread) { pointMoved[a] = visit(active[a], len, scratch[thread], rec ? a : -1); });
        else
        {
            const auto t1 = std::chrono::steady_clock::now();
            std::vector<double> busy(size_t(nT) * 8, 0.0); // one cache line per thread
            runOrdered(nA, predStart, pred, nT, [&](int a, int thread) {
                const auto v0 = std::chrono::steady_clock::now();
                pointMoved[a] = visit(active[a], len, scratch[thread], rec ? a : -1);
                busy[size_t(thread) * 8] += std::chrono::duration<double>(std::chrono::steady_clock::now() - v0).count();
            });
            const auto t2 = std::chrono::steady_clock::now();
            profDag += std::chrono::duration<double>(t1 - tProf0).count(), profRun += std::chrono::duration<double>(t2 - t1).count();
            for (int t = 0; t < nT; ++t) profVisit += busy[size_t(t) * 8];
            profSweeps++, profItems += nA;
        }
        if (rec) recordsEnd(active, len);
        int moved = 0;
        for (int a = 0; a < nA; ++a)
            if (pointMoved[a]) ++moved, movedPts.push_back(active[a]);
        return moved;
    }
    // a few descent steps of point p; true if it moved
    // a: index of p in the active list of the sweep (visit records), -1: no records
    bool visit(int p, const std::vector<double>& len, Scratch& sc, int a = -1)
    {
        bool any = false;
        double Facc = 0; // penalty at the last accepted position (= eval(p) there)
        bool expectNoMove = false;
        if (a >= 0 && recOf[a] >= 0 && !changedSince(p, trk.optRecs[size_t(recOf[a])].time))
        {
            if (!verifyOpt())
            {
                outcome[a] = 3;
                return false;
            }
            expectNoMove = true;
        }
        prepare(p, sc);
        for (int rep = 0; rep < 3; ++rep) // a few descent steps per visit
        {
            const double F0 = rep == 0 ? eval(p, sc) : Facc;
            if (F0 < 1e-12)
            {
                if (rep == 0 && a >= 0) outcome[a] = 1;
                break;
            }
            const Vec3 x0 = pm.pts[p];
            const double h = 0.02 * len[p];
            Vec3 g;
            for (int ax = 0; ax < 3; ++ax)
            {
                Vec3 e{ax == 0 ? h : 0, ax == 1 ? h : 0, ax == 2 ? h : 0};
                pm.pts[p] = x0 + e;
                const double Fp = eval(p, sc);
                pm.pts[p] = x0 - e;
                const double Fm = eval(p, sc);
                (ax == 0 ? g.x : ax == 1 ? g.y : g.z) = (Fp - Fm) / (2 * h);
            }
            bool ok = false;
            if (mag(g) > 0)
            {
                const Vec3 dir = (-1.0 / mag(g)) * g;
                const double Fneed = F0 * (1 - 1e-4); // a step is taken only below this
                for (double s = 0.4 * len[p]; s > 0.002 * len[p]; s *= 0.5)
                {
                    pm.pts[p] = x0 + s * dir;
                    const double F1 = eval(p, sc, Fneed);
                    if (F1 < Fneed)
                    {
                        ok = true;
                        Facc = F1;
                        break;
                    }
                }
            }
            if (!ok)
            {
                pm.pts[p] = x0;
                restore(p);
                if (rep == 0 && a >= 0) outcome[a] = 2;
                break;
            }
            if (expectNoMove) throw std::runtime_error("PM_VERIFY: an optimiser visit skipped by its record would have moved the point");
            commit(sc, a), any = true;
        }
        if (expectNoMove)
        {
            const QualityTracker::OptRec& r = trk.optRecs[size_t(recOf[a])];
            if (any || outcome[a] != (r.len < 0 ? 1 : 2)) throw std::runtime_error("PM_VERIFY: an optimiser visit skipped by its record ends differently");
            outcome[a] = 3;
        }
        return any;
    }
};

static Quality checkQuality(QualityTracker& T, double no, double sk); // incremental form (defined after pm_blhost.hpp)

// Improve the cells that fail a limit; returns the quality of the result.  When all limits are met,
// a few more sweeps against tightened limits leave a safety margin below them.  'known' may give the
// quality of the mesh as passed in, 'tracker' an incremental check of it against the given limits
// (each saves a full check).  'live': the tracker of the running stage (of this mesh; it may be behind the point
// positions and at other limits) - used instead of a new one and left up to date.  Only point positions change.
static Quality optimizeQuality(PolyMesh& pm, const Config& cfg, int maxSweeps, int* nMoved = nullptr, bool tets = false,
                               const Quality* known = nullptr, std::unique_ptr<QualityTracker> tracker = nullptr,
                               const std::vector<char>* protectedPts = nullptr, // points never moved (boundary-layer structure)
                               QualityTracker* live = nullptr, double pyrMin = 0.05, double softNO = 0) // QualityOptimizer::pyrMin / softNO
{
    ScopedTimer timer_("optimizeQuality");
    if (live) live->sync();
    Quality q = known ? *known : live ? checkQuality(*live, cfg.maxNonOrtho, cfg.maxSkewness) : checkQuality(pm, cfg.maxNonOrtho, cfg.maxSkewness);
    if (nMoved) *nMoved = 0;
    if (maxSweeps <= 0) return q;
    const int nF = int(pm.faces.size()), nI = pm.nInternal(), nP = int(pm.pts.size()), nC = pm.nCells;
    bool lenStarted = false;
    std::unique_ptr<QualityTracker> own = std::move(tracker);
    QualityTracker* T = live ? live : own.get(); // incremental check of the current mesh
    std::unique_ptr<QualityOptimizer> opt;
    bool changed = false;
    int nBad1 = q.nBadCells; // cells beyond the given limits
    for (int stage = 0; stage < 2; ++stage)
    {
        // stage 0: the given limits; stage 1: tightened limits (safety margin, only once stage 0 succeeded)
        const double k = stage == 0 ? 1.0 : cfg.optimizeMargin;
        if (stage == 1 && (nBad1 > 0 || k >= 1)) break;
        if (stage == 0 && q.nBadCells == 0 && q.nWarp == 0) continue;
        if (!T) own.reset(new QualityTracker(pm, k * cfg.maxNonOrtho, k * cfg.maxSkewness)), T = own.get();
        else T->setLimits(k * cfg.maxNonOrtho, k * cfg.maxSkewness);
        // Free points and the shortest edge at every point (as at the start of this call, kept for all its sweeps):
        // only the points of the active sets are ever read, so they are found for these points when they become
        // active (T->lenFor), from the positions the points had at the start (T->lenStart keeps them for moved points)
        if (!lenStarted) T->lenBegin(), lenStarted = true;
        const bool tetStage = stage == 1 && tets;
        if (T->nBadCells == 0 && T->nWarp == 0 && (!tetStage || T->nFaceTet == 0)) continue;
        if (!opt) opt.reset(new QualityOptimizer(pm, *T, k * cfg.maxNonOrtho, k * cfg.maxSkewness)), opt->pyrMin = pyrMin, opt->softNO = softNO;
        opt->maxNO = k * cfg.maxNonOrtho, opt->maxSkew = k * cfg.maxSkewness;
        opt->tetWeight = tetStage ? 1.0 : 0.05; // first the limits, then (on request) the decomposition tets
        int stall = 0;
        std::vector<char> inRegion(nC, 0);
        std::vector<char>& act = T->actMark;
        std::vector<int> region, active;
        for (int it = 0; it < (stage == 0 ? maxSweeps : std::min(maxSweeps, 8)); ++it)
        {
            // the neighbours of failing cells take part too: more freedom for the bad faces
            region.clear(), active.clear();
            auto add = [&](int c) {
                if (!inRegion[c]) inRegion[c] = 1, region.push_back(c);
            };
            for (int c = 0; c < nC; ++c)
            {
                if (T->bad[c])
                {
                    add(c);
                    for (int i = T->cfStart[c]; i < T->cfStart[c + 1]; ++i)
                    {
                        const int f = T->cfList[i];
                        if (f < nI) add(pm.owner[f] == c ? pm.neigh[f] : pm.owner[f]);
                    }
                }
                if (T->warp[c] || (tetStage && T->tet[c])) add(c);
            }
            for (int c : region)
            {
                inRegion[c] = 0;
                for (int i = T->cfStart[c]; i < T->cfStart[c + 1]; ++i)
                    for (int v : pm.faces[T->cfList[i]])
                        if (!act[v] && T->freePoint(v, protectedPts)) act[v] = 1, active.push_back(v);
            }
            for (int v : active) act[v] = 0;
            std::sort(active.begin(), active.end());
            T->lenFor(active);
            const long s1 = 1000L * (T->negVol + T->negPyr) + T->nBadCells + T->nWarp + (tetStage ? T->nFaceTet : 0);
            const int moved = opt->sweep(active, T->lenC);
            if (nMoved) *nMoved += moved;
            if (moved) changed = true;
            T->lenRecordMoves(opt->movedPts);
            T->optInSweep = opt->stamped; // the cells of these points carry the times of their visits already
            T->update(opt->movedPts, true);
            T->optInSweep = false;
            const long s2 = 1000L * (T->negVol + T->negPyr) + T->nBadCells + T->nWarp + (tetStage ? T->nFaceTet : 0);
            stall = s2 < s1 ? 0 : stall + 1;
            if ((T->nBadCells == 0 && T->nWarp == 0 && (!tetStage || T->nFaceTet == 0)) || moved == 0 || stall >= (T->nBadCells ? 6 : 2)) break;
        }
        if (stage == 0) nBad1 = T->nBadCells;
    }
    if (T && profTimers())
    {
        std::printf("[PROF] m optimizeQuality/ziyaret (izleyici toplami) ziyaret=%ld atlanan=%ld sifir=%ld adimsiz=%ld tasinan=%ld kayit=%zu\n", T->optVisits,
                    T->optSkipped, T->optZero, T->optStuck, T->optMoved, T->optRecs.size());
        if (opt)
            std::printf("[PROF] m optimizeQuality/supurme supurme=%ld nokta=%ld bagimlilik_s=%.3f sirali_kosu_s=%.3f ziyaret_s(is parcaciklari toplami)=%.3f\n",
                        opt->profSweeps, opt->profItems, opt->profDag, opt->profRun, opt->profVisit);
    }
    if (changed)
    {
        T->setLimits(cfg.maxNonOrtho, cfg.maxSkewness);
        q = T->make();
    }
    return q;
}

// pmd::despikeLoop with a caller-owned scratch buffer (no allocation per face): the same steps and result
static bool despikeLoopBuf(std::vector<int>& v, std::vector<int>& s)
{
    for (bool changed = true; changed && v.size() >= 3;)
    {
        changed = false;
        const size_t n = v.size();
        for (size_t i = 0; i < n && !changed; ++i)
        {
            const size_t j = (i + 1) % n, k = (i + 2) % n;
            if (v[i] == v[j]) v.erase(v.begin() + long(j)), changed = true;
            else if (n >= 3 && v[i] == v[k])
            {
                const size_t e1 = std::max(j, k), e2 = std::min(j, k);
                v.erase(v.begin() + long(e1)), v.erase(v.begin() + long(e2)), changed = true;
            }
        }
    }
    if (v.size() == 2 && v[0] == v[1]) v.pop_back();
    s.assign(v.begin(), v.end());
    std::sort(s.begin(), s.end());
    return std::adjacent_find(s.begin(), s.end()) == s.end();
}

// Collapse tiny internal faces that fail the quality limits (slivers of the dual) to a point.
// Only faces away from the boundary are touched.  Returns the number of collapsed faces; the
// result is written to 'out' only if that is > 0.
// Exact parallel form of the serial algorithm (the same mesh for any thread count):
//  - no bad internal face: 0 at once (no O(nFaces) set-up);
//  - cell areas only for the cells of bad faces, each summed over its faces in ascending face order (the serial sums);
//  - the union-find stays serial and in face order over the bad faces only (its roots - which point survives and
//    the new numbering - depend on that order);
//  - points: merged groups summed serially in ascending point order, every other point in parallel by the same
//    expression; new ids by block counts + prefix;
//  - faces: new sizes per face in parallel, prefix sums, then every face written to its slot.  Removing points never
//    changes owner / neighbour and the input is in assemble order (internal by (owner, neighbour), boundary by patch),
//    so the kept faces in input order ARE the order assemble() gave - no pair list, no sort.
static int collapseTinyBadFaces(const PolyMesh& pm, const Quality& q, double relArea, double relAreaInvalid, PolyMesh& out,
                                std::vector<int>* newIdOut = nullptr, // new id of every old point
                                const std::function<void()>& onCandidates = {}) // called once candidates exist, before the new mesh is built
{
    ScopedTimer timer_("collapseTinyBadFaces");
    ProfMarks pmk("collapseTinyBadFaces");
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    const long nP = long(pm.pts.size());
    // bad internal faces, ascending (block lists concatenated in block order)
    std::vector<int> bad;
    {
        const int nTh = ompThreadsFor(nI, 20000);
        std::vector<std::vector<int>> part(size_t(std::max(1, nTh)));
        ParScope ps(nI, 20000);
        forBlocks(nI, nTh, [&](int th, long f0, long f1) {
            for (long f = f0; f < f1; ++f)
                if (q.badFace[size_t(f)]) part[size_t(th)].push_back(int(f));
        });
        for (auto& p : part) bad.insert(bad.end(), p.begin(), p.end());
    }
    if (bad.empty()) return 0;
    // |S| of a face: the value checkQuality / the tracker have for the same points (faceGeom), for the few faces read here
    auto faceAreaOf = [&](int f) {
        Vec3 C, S;
        faceGeom(pm.pts, pm.faces[size_t(f)], C, S);
        return mag(S);
    };
    std::vector<char> onBnd(static_cast<size_t>(nP), 0);
    {
        const long nB = long(nF) - nI;
        ParScope ps(nB, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nB, 20000)) schedule(static)
        for (int f = nI; f < nF; ++f)
            for (int v : pm.faces[f])
            {
#pragma omp atomic write
                onBnd[size_t(v)] = 1;
            }
    }
    // area sum and face count of the cells of the bad faces: (cell slot, face) pairs in face order, grouped by slot
    std::vector<int> slot(size_t(pm.nCells), -1), cellsUsed;
    for (int f : bad)
        for (int c : {pm.owner[size_t(f)], pm.neigh[size_t(f)]})
            if (slot[size_t(c)] < 0) slot[size_t(c)] = int(cellsUsed.size()), cellsUsed.push_back(c);
    const int nU = int(cellsUsed.size());
    std::vector<double> cellArea(size_t(nU), 0);
    std::vector<int> cellFaces(size_t(nU), 0);
    {
        const int nTh = ompThreadsFor(nF, 20000);
        std::vector<std::vector<std::pair<int, int>>> part(size_t(std::max(1, nTh)));
        {
            ParScope ps(nF, 20000);
            forBlocks(nF, nTh, [&](int th, long f0, long f1) {
                for (long f = f0; f < f1; ++f)
                {
                    const int so = slot[size_t(pm.owner[size_t(f)])];
                    if (so >= 0) part[size_t(th)].push_back({so, int(f)});
                    if (f < nI)
                    {
                        const int sn = slot[size_t(pm.neigh[size_t(f)])];
                        if (sn >= 0) part[size_t(th)].push_back({sn, int(f)});
                    }
                }
            });
        }
        std::vector<int> st(size_t(nU) + 1, 0);
        for (auto& p : part)
            for (auto& e : p) st[size_t(e.first) + 1]++;
        for (int u = 0; u < nU; ++u) st[size_t(u) + 1] += st[size_t(u)];
        std::vector<int> lst(st[size_t(nU)]), fill(st.begin(), st.end() - 1);
        for (auto& p : part)
            for (auto& e : p) lst[size_t(fill[size_t(e.first)]++)] = e.second; // ascending faces per slot
        for (int u = 0; u < nU; ++u)
            for (int k = st[size_t(u)]; k < st[size_t(u) + 1]; ++k) cellArea[size_t(u)] += faceAreaOf(lst[size_t(k)]), cellFaces[size_t(u)]++;
    }
    std::vector<int> rep(static_cast<size_t>(nP));
    {
        ParScope ps(nP, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nP, 50000)) schedule(static)
        for (long v = 0; v < nP; ++v) rep[size_t(v)] = int(v);
    }
    auto find = [&](int x) {
        int r = x;
        while (rep[size_t(r)] != r) r = rep[size_t(r)];
        while (rep[size_t(x)] != r) { const int nx = rep[size_t(x)]; rep[size_t(x)] = r, x = nx; }
        return r;
    };
    std::vector<int> touched; // points of the collapsed faces (every point whose root can differ from itself)
    int n = 0;
    for (int f : bad)
    {
        const int o = pm.owner[size_t(f)], nb = pm.neigh[size_t(f)];
        const int so = slot[size_t(o)], sn = slot[size_t(nb)];
        const double ref = std::min(cellArea[size_t(so)] / cellFaces[size_t(so)], cellArea[size_t(sn)] / cellFaces[size_t(sn)]);
        if (faceAreaOf(f) > (q.badFace[size_t(f)] == 2 ? relAreaInvalid : relArea) * ref) continue;
        // interior points merge into one point; a boundary point in the face stays where it is
        int anchor = -1, nBnd = 0;
        for (int v : pm.faces[f])
            if (onBnd[size_t(find(v))]) anchor = find(v), nBnd++;
        if (anchor < 0) anchor = find(pm.faces[f][0]);
        for (int v : pm.faces[f])
        {
            touched.push_back(v);
            int r = find(v);
            if (r == anchor || onBnd[size_t(r)]) continue;
            rep[size_t(r)] = anchor;
        }
        if (nBnd <= 2) ++n;
    }
    pmk.mark("adaylar + birlesim");
    if (!n) return 0;
    if (onCandidates) onCandidates();
    pmk.mark("geri cagri (izleyici birakma)");
    std::vector<int>().swap(slot), std::vector<int>().swap(cellsUsed), std::vector<int>().swap(bad);
    // every touched point straight to its root (rep[v] = root for all points from here on: read-only below)
    std::sort(touched.begin(), touched.end());
    touched.erase(std::unique(touched.begin(), touched.end()), touched.end());
    for (int v : touched) rep[size_t(v)] = find(v);
    // new ids: the roots in ascending order
    std::vector<int> newId(static_cast<size_t>(nP), -1);
    int nNew = 0;
    {
        const int nTh = ompThreadsFor(nP, 50000);
        std::vector<int> cnt(size_t(std::max(1, nTh)) + 1, 0);
        ParScope ps(nP, 50000);
        forBlocks(nP, nTh, [&](int th, long v0, long v1) {
            int c = 0;
            for (long v = v0; v < v1; ++v) c += rep[size_t(v)] == int(v);
            cnt[size_t(th) + 1] = c;
        });
        for (int th = 0; th < std::max(1, nTh); ++th) cnt[size_t(th) + 1] += cnt[size_t(th)];
        nNew = cnt[size_t(std::max(1, nTh))];
        forBlocks(nP, nTh, [&](int th, long v0, long v1) {
            int c = cnt[size_t(th)];
            for (long v = v0; v < v1; ++v)
                if (rep[size_t(v)] == int(v)) newId[size_t(v)] = c++;
        });
    }
    // new points: (1 / cnt) * sum over the group in ascending point order (the serial loop's expressions)
    std::vector<Vec3> pts(static_cast<size_t>(nNew));
    std::vector<char> merged; // point in a group of more than one point
    {
        ParScope ps(nP, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nP, 50000)) schedule(static)
        for (long v = 0; v < nP; ++v)
            if (rep[size_t(v)] == int(v))
                pts[size_t(newId[size_t(v)])] = onBnd[size_t(v)] ? (1.0 / 1) * pm.pts[size_t(v)] : (1.0 / 1) * (Vec3{} + pm.pts[size_t(v)]);
        // groups with more than one point: their members are touched points; summed serially in point order
        std::vector<std::pair<int, int>> grp; // (root, member) of the touched points
        merged.assign(static_cast<size_t>(nP), 0);
        for (int v : touched) grp.push_back({rep[size_t(v)], v});
        std::sort(grp.begin(), grp.end());
        for (size_t i = 0; i < grp.size();)
        {
            size_t j = i;
            const int r = grp[i].first;
            Vec3 sum;
            int c = 0;
            for (; j < grp.size() && grp[j].first == r; ++j)
                if (onBnd[size_t(r)]) sum = pm.pts[size_t(r)], c = 1; // boundary points do not move
                else sum = sum + pm.pts[size_t(grp[j].second)], c++;
            // the root itself (rep[r] == r) is always among the touched points of its group
            pts[size_t(newId[size_t(r)])] = (1.0 / c) * sum;
            if (j - i > 1)
                for (size_t h = i; h < j; ++h) merged[size_t(grp[h].second)] = 1;
            i = j;
        }
    }
    // newId[v] = new id of v's root for every point (roots keep theirs: the loop only writes non-roots, reads roots)
    {
        ParScope ps(nP, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nP, 50000)) schedule(static)
        for (long v = 0; v < nP; ++v)
            if (rep[size_t(v)] != int(v)) newId[size_t(v)] = newId[size_t(rep[size_t(v)])];
    }
    pmk.mark("noktalar");
    // faces: new size per face (0: vanished), prefix sums, then every face into its slot
    std::vector<int> fp = facePatchIds(pm);
    std::vector<int> ns(size_t(nF), 0);
    bool fail = false;
    const int nTf = ompThreadsFor(nF, 20000);
    auto build = [&](int f, std::vector<int>& v, std::vector<int>& sc) { // false: figure-of-eight loop
        const FaceView fv = pm.faces[f];
        // a face without merged points whose points are distinct: the new ids are a one-to-one renaming, so the merge
        // of repeats and the despike below would leave it as it is - the same list, without the steps
        bool fast = fv.size() >= 3 && fv.size() <= 32;
        for (size_t i = 0; fast && i < fv.size(); ++i)
        {
            fast = !merged[size_t(fv[i])];
            for (size_t j = 0; fast && j < i; ++j) fast = fv[j] != fv[i];
        }
        if (fast)
        {
            v.resize(fv.size());
            for (size_t i = 0; i < fv.size(); ++i) v[i] = newId[size_t(fv[i])];
            return true;
        }
        v.clear();
        for (int p : fv)
        {
            const int id = newId[size_t(p)];
            if (v.empty() || v.back() != id) v.push_back(id);
        }
        while (v.size() > 1 && v.front() == v.back()) v.pop_back();
        // a repeated point in non-consecutive positions (spike a-b-a after the merge): removed; a loop that still
        // repeats a point (figure of eight) would be an invalid face - then nothing of this round is collapsed
        return !(v.size() >= 3 && !despikeLoopBuf(v, sc));
    };
    {
        ParScope ps(nF, 20000);
#pragma omp parallel num_threads(nTf) reduction(|| : fail)
        {
            std::vector<int> v, sc;
#pragma omp for schedule(static)
            for (int f = 0; f < nF; ++f)
            {
                if (!build(f, v, sc)) fail = true;
                ns[size_t(f)] = v.size() < 3 ? 0 : int(v.size());
            }
        }
    }
    if (fail) return 0;
    // kept faces: position = number of kept faces before; node offsets by block sums
    std::vector<int> pos(size_t(nF), -1);
    int nKeep = 0, nKeepI = 0;
    std::vector<int64_t> start;
    {
        const int nB = std::max(1, nTf);
        std::vector<long> bf(size_t(nB) + 1, 0);
        std::vector<int64_t> bn(size_t(nB) + 1, 0); // face vertices: 64-bit (long is 32-bit on Windows)
        forBlocks(nF, nTf, [&](int th, long f0, long f1) {
            long a = 0;
            int64_t c = 0;
            for (long f = f0; f < f1; ++f) a += ns[size_t(f)] > 0, c += ns[size_t(f)];
            bf[size_t(th) + 1] = a, bn[size_t(th) + 1] = c;
        });
        for (int b = 0; b < nB; ++b) bf[size_t(b) + 1] += bf[size_t(b)], bn[size_t(b) + 1] += bn[size_t(b)];
        nKeep = int(bf[size_t(nB)]);
        for (int f = 0; f < nI; ++f) nKeepI += ns[size_t(f)] > 0; // (cheap) internal count
        start.assign(size_t(nKeep) + 1, 0);
        forBlocks(nF, nTf, [&](int th, long f0, long f1) {
            long a = bf[size_t(th)];
            int64_t c = bn[size_t(th)];
            for (long f = f0; f < f1; ++f)
                if (ns[size_t(f)] > 0) pos[size_t(f)] = int(a), c += ns[size_t(f)], start[size_t(++a)] = c;
        });
    }
    std::vector<int> nodes(static_cast<size_t>(start[size_t(nKeep)]));
    out = PolyMesh();
    out.owner.resize(size_t(nKeep)), out.neigh.resize(size_t(nKeepI));
    {
        ParScope ps(nF, 20000);
#pragma omp parallel num_threads(nTf)
        {
            std::vector<int> v, sc;
#pragma omp for schedule(static)
            for (int f = 0; f < nF; ++f)
            {
                const int k = pos[size_t(f)];
                if (k < 0) continue;
                build(f, v, sc);
                std::copy(v.begin(), v.end(), nodes.begin() + start[size_t(k)]);
                out.owner[size_t(k)] = pm.owner[size_t(f)];
                if (f < nI) out.neigh[size_t(k)] = pm.neigh[size_t(f)];
            }
        }
    }
    out.faces.give(start, nodes);
    pmk.mark("yuzler");
    out.pts = std::move(pts);
    out.nCells = pm.nCells;
    out.patches = pm.patches;
    for (auto& p : out.patches) p.start = p.size = 0;
    for (int f = nI; f < nF; ++f)
        if (ns[size_t(f)] > 0) out.patches[size_t(fp[size_t(f)])].size++;
    int first = nKeepI;
    for (auto& p : out.patches) p.start = first, first += p.size;
    if (newIdOut)
    {
        newIdOut->resize(size_t(nP));
#pragma omp parallel for num_threads(ompThreadsFor(nP, 50000)) schedule(static)
        for (long v = 0; v < nP; ++v) (*newIdOut)[size_t(v)] = newId[size_t(v)];
    }
    return n;
}

// Relative cell volume (v33.1, REPORT ONLY - no validity rule: thin valid BL cells reach 1e-4 .. 1e-9 of these scales, the cell
// that exposed the defect 6e-11, and there is no measured safe threshold yet; see docs/kalite_metrikleri.md):
//   V / diag^3   diag = diagonal of the bounding box of the points (model units)
//   V / Amax^1.5 Amax = largest face of the cell (a flat sheet gives 0, a cube 1)
// The smallest of each over the cells with the cell ids.  Called only when it is printed (invalid mesh or diagnostics full).
struct RelVolume
{
    bool have = false;
    double diag = 0, vDiag = 0, vArea = 0;
    int cDiag = -1, cArea = -1;
};
static RelVolume relativeVolume(const PolyMesh& pm)
{
    RelVolume R;
    const int nF = int(pm.faces.size()), nC = pm.nCells;
    if (nC <= 0 || nF <= 0 || pm.pts.empty()) return R;
    ScopedTimer timer_("CHECK: relative volume");
    Vec3 lo = pm.pts[0], hi = pm.pts[0];
    for (const Vec3& p : pm.pts)
        lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)}, hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)};
    R.diag = mag(hi - lo);
    std::vector<int> cfS, cfL;
    cellFacesAscending(pm, cfS, cfL);
    std::vector<Vec3> fC(nF), fS(nF);
    for (int f = 0; f < nF; ++f) faceGeom(pm.pts, pm.faces[f], fC[f], fS[f]);
    double bestD = 1e300, bestA = 1e300;
    for (int c = 0; c < nC; ++c)
    {
        Vec3 est, cc;
        double v = 0;
        cellGeomExact(pm, cfS, cfL, fC, fS, c, est, v, cc, nullptr, nullptr);
        double aMax = 0;
        for (int i = cfS[c]; i < cfS[c + 1]; ++i) aMax = std::max(aMax, mag(fS[cfL[i]]));
        const double rd = v / std::max(R.diag * R.diag * R.diag, 1e-300), ra = aMax > 0 ? v / std::pow(aMax, 1.5) : 0.0;
        if (rd < bestD) bestD = rd, R.cDiag = c;
        if (ra < bestA) bestA = ra, R.cArea = c;
    }
    R.vDiag = bestD, R.vArea = bestA, R.have = R.cDiag >= 0;
    return R;
}
// Gmsh "N elements remain invalid in surface S" (v33.1, DIAGNOSIS only - not a trigger: with 13 face sizes of one geometry the
// warning was absent in two runs that had the defect and present in runs that did not need it).  The Gmsh logger collects the
// messages of generate(2) while the console output stays exactly as before; one line per surface is added only when the warning
// occurred.
struct GmshInvalidEntry
{
    int pass, face, count;
};
static std::vector<GmshInvalidEntry> g_gmshInvalid;
class GmshInvalidCapture
{
  public:
    explicit GmshInvalidCapture(int pass) : pass_(pass)
    {
        g_gmshInvalid.erase(std::remove_if(g_gmshInvalid.begin(), g_gmshInvalid.end(), [&](const GmshInvalidEntry& e) { return e.pass == pass_; }), g_gmshInvalid.end());
        try { pm::kern::session().logStart(), on_ = true; } catch (...) {}
    }
    GmshInvalidCapture(const GmshInvalidCapture&) = delete;
    GmshInvalidCapture& operator=(const GmshInvalidCapture&) = delete;
    ~GmshInvalidCapture()
    {
        if (on_) try { pm::kern::session().logStop(); } catch (...) {}
    }
    // after generate(2): collect, print one line per surface (in the order Gmsh reported them)
    void finish()
    {
        if (!on_) return;
        on_ = false;
        std::vector<std::string> msg;
        try { pm::kern::session().logGet(msg), pm::kern::session().logStop(); } catch (...) { return; }
        for (const std::string& m : msg)
        {
            int n = 0, face = 0;
            if (!ptc::parseGmshInvalid(m, n, face)) continue;
            g_gmshInvalid.push_back({pass_, face, n});
            std::printf("[SURFACE] gmsh_gecersiz_eleman yuz=%d adet=%d gecis=%d (Gmsh uyarisi; yalniz tani, onarimi tetiklemez)\n", face, n, pass_);
        }
    }

  private:
    int pass_;
    bool on_ = false;
};

// kept for the run record (written only when the CHECK printed the lines)
static RelVolume g_relVol;
static int g_fewFaces = 0;
static long g_topoDefects = 0; // [TOPOCHECK] defects (duplicate faces + boundary edge faults + repeated points) of the final CHECK

static bool report(const PolyMesh& pm, const Quality& q, const Config& cfg, const ptc::BoundaryTopo* pre = nullptr)
{
    ScopedTimer timer_("final quality report");
    g_relVol = RelVolume(), g_fewFaces = 0, g_topoDefects = 0;
    size_t nFaceVerts = 0;
    for (const FaceView f : pm.faces) nFaceVerts += f.size();
    std::printf("  points %zu  faces %zu (internal %d)  cells %d\n", pm.pts.size(), pm.faces.size(), pm.nInternal(),
                pm.nCells);
    std::printf("  faces/cell %.2f   vertices/face %.2f\n", double(pm.faces.size() + pm.nInternal()) / pm.nCells,
                double(nFaceVerts) / pm.faces.size());
    for (auto& p : pm.patches)
        if (p.size) std::printf("  patch %-16s %-9s %d faces\n", p.name.c_str(), p.type.c_str(), p.size);
    std::printf("  volume %.8g   cell volume min/max %.3g / %.3g\n", q.vTot, q.vMin, q.vMax);
    std::printf("  largest cell size (cube root of volume) %.4g", std::cbrt(q.vMax));
    if (cfg.cellLimitGiven)
        std::printf("   maxCellSize %g: %s", cfg.maxCellSize, std::cbrt(q.vMax) <= cfg.maxCellSize ? "met" : "EXCEEDED - reduce maxCellSize");
    std::printf("\n");
    std::printf("  cell openness max %.1e   negative volumes %d   negative face pyramids %d   ordering %s\n", q.openMax,
                q.negVol, q.negPyr, q.orderErr ? "FAIL" : "OK");
    // v33.1: new lines only where something is wrong (or diagnostics full): a valid mesh keeps its log
    if (q.nFewFaces)
    {
        const std::vector<int> cnt = ptc::cellFaceCounts(pm.nCells, int(pm.faces.size()), pm.nInternal(), pm.owner.data(), pm.neigh.data());
        std::printf("  ERROR: %d cell(s) with fewer than 4 faces (zero-thickness sheet, not a closed polyhedron)\n", q.nFewFaces);
        int shown = 0;
        for (int c = 0; c < pm.nCells && shown < 5; ++c)
        {
            if (cnt[c] >= 4) continue;
            Vec3 ctr;
            int nv = 0;
            for (int f = 0; f < int(pm.faces.size()); ++f)
                if (pm.owner[f] == c || (f < pm.nInternal() && pm.neigh[f] == c))
                {
                    for (int v : pm.faces[f]) ctr = ctr + pm.pts[v], ++nv;
                    break;
                }
            if (nv) ctr = (1.0 / nv) * ctr;
            std::printf("    cell %d: %d face(s) near (%.6g %.6g %.6g)\n", c, cnt[c], ctr.x, ctr.y, ctr.z);
            ++shown;
        }
        std::printf("[CHECK] yuz_az_hucre=%d (4'ten az yuzlu hucre; gecersiz)\n", q.nFewFaces);
        g_fewFaces = q.nFewFaces;
    }
    if (!cfg.diagLight || !q.valid())
    {
        g_relVol = relativeVolume(pm);
        if (g_relVol.have)
            std::printf("[CHECK] hacim_goreli_min=%.6g hucre=%d (V / sinir_kutusu_kosegeni^3; kosegen %.6g) hacim_alan_orani_min=%.6g hucre=%d "
                        "(V / en_buyuk_yuz^1.5)  yalniz_rapor=evet\n", g_relVol.vDiag, g_relVol.cDiag, g_relVol.diag, g_relVol.vArea, g_relVol.cArea);
    }
    std::printf("  non-orthogonality max %.2f avg %.2f  (> %.0f: %d faces)\n", q.nonOrthMax, q.nonOrthAvg,
                cfg.maxNonOrtho, q.nNonOrtho);
    std::printf("  skewness max %.3f (> %.1f: %d faces)   face flatness min %.3f\n", q.skewMax, cfg.maxSkewness,
                q.nSkew, q.flatMin);
    std::printf("  faces with poor decomposition tets (matters for particle tracking only): %d (%.2f %%)\n", q.nFaceTet,
                100.0 * q.nFaceTet / std::max<size_t>(1, pm.faces.size()));
    {
        // Boundary topology (P0, 2026-11-21): closed cells, Euler and positive volumes do not see a zero-thickness
        // double wall.  Duplicate faces (same vertex set), boundary edges not on exactly two boundary faces, boundary
        // edges not used once in each direction (orientation), and the number of connected fluid regions.
        const int nF = int(pm.faces.size()), nI = pm.nInternal();
        // the counts live in pm_topocheck.hpp (v33.1: the same function feeds the repair score before the final CHECK;
        // 'pre' = that result, taken when the mesh topology is unchanged since)
        ptc::BoundaryTopo topoLocal;
        if (!pre)
            topoLocal = ptc::boundaryTopo(nF, nI, int(pm.pts.size()), pm.nCells, pm.owner.data(), pm.neigh.data(), [&](int f) { return pm.faces[f]; },
                                          ompThreadsFor(nF, 4000));
        const ptc::BoundaryTopo& tp = pre ? *pre : topoLocal;
        g_topoDefects = tp.defects();
        const long dup = tp.dup, dupWall = tp.dupWall, nonManifold = tp.nonManifold, misoriented = tp.misoriented, regions = tp.regions, repeated = tp.repeated;
        if (repeated) std::printf("  ERROR: %ld faces list a point twice\n", repeated);
        const bool ok = !dup && !nonManifold && !misoriented && !repeated;
        std::printf("  boundary topology: duplicate faces %ld (both on walls %ld), boundary edges not on two faces %ld, "
                    "misoriented %ld, connected regions %ld: %s\n", dup, dupWall, nonManifold, misoriented, regions, ok ? "OK" : "FAIL");
        std::printf("[TOPOCHECK] cift_yuz=%ld cift_duvar=%ld manifold_disi_kenar=%ld ters_yon_kenar=%ld bagli_bolge=%ld tekrarli_nokta_yuz=%ld sonuc=%s\n",
                    dup, dupWall, nonManifold, misoriented, regions, repeated, ok ? "gecti" : "KALDI");
        // Face-face topology of all faces, internal ones included (v28; OpenFOAM checkMesh -allTopology, checkFaceFaces):
        // a face whose vertices all lie on another face ("duplicate (not baffle) faces") and two faces whose shared
        // points are not one consecutive run ("non-consecutive shared points").  A warning: the mesh stays valid for
        // the solver (checkMesh reports these without failing), but such a pair is a folded cell corner and its faces
        // get poor decomposition tets.  Counted as OpenFOAM counts them (faces, lower index of each pair).
        {
            ScopedTimer timerFF_("CHECK: face-face topology");
            const pfc::FaceFaceResult ff = pfc::checkFaceFaces(int(pm.pts.size()), nF, [&](int f) { return pm.faces[f]; }, false, 5, ompThreadsFor(nF, 4000));
            const bool ffOk = !ff.duplicate && !ff.order && !ff.baffle;
            std::printf("  face-face topology (all faces): faces inside another face %ld, non-consecutive shared points %ld, same vertex set %ld: %s\n",
                        ff.duplicate, ff.order, ff.baffle, ffOk ? "OK" : "WARNING (OpenFOAM checkMesh -allTopology reports them)");
            for (auto& pr : ff.pairs)
            {
                Vec3 c;
                for (int v : pm.faces[pr.first.first]) c = c + pm.pts[v];
                c = (1.0 / double(pm.faces[pr.first.first].size())) * c;
                std::printf("    faces %d (%zu vertices, %s) / %d (%zu vertices, %s): %s near (%.6g %.6g %.6g)\n", pr.first.first, pm.faces[pr.first.first].size(),
                            pr.first.first < nI ? "internal" : "boundary", pr.first.second, pm.faces[pr.first.second].size(),
                            pr.first.second < nI ? "internal" : "boundary", pr.second == 1 ? "inside" : pr.second == 2 ? "same vertex set" : "non-consecutive", c.x, c.y, c.z);
            }
            std::printf("[FACECHECK] ic_yuz_dahil alt_kume_yuz=%ld ardisik_olmayan=%ld ayni_kume=%ld sonuc=%s\n", ff.duplicate, ff.order, ff.baffle,
                        ffOk ? "gecti" : "UYARI");
        }
        return ok;
    }
}

// (v33.8) OpenFOAM checkMesh geometry checks on the final mesh, with OpenFOAM's own definitions (pm_ofcheck.hpp):
// cell determinant, concave cells (face planes), face interpolation weight (internal + cyclic faces), concave face
// angles.  Validated against 'checkMesh -allGeometry' (OpenFOAM v2x, AeroJET-CC sector, 1.94 M cells: identical
// counts and extrema).  cellIsBl (may be empty): split of the failing cells / faces into layer and core.
static ofc::Result ofCheckReport(const PolyMesh& pm, const std::vector<PeriodicLink>& links, const Config& cfg, const std::vector<char>& cellIsBl,
                                 int nFaceTet)
{
    ScopedTimer timer_("CHECK: checkMesh geometry (OpenFOAM definitions)");
    std::vector<ofc::Coupled> cpl;
    for (const auto& lk : links)
    {
        const Patch &A = pm.patches[size_t(lk.patchA)], &B = pm.patches[size_t(lk.patchB)];
        if (A.size != B.size) continue; // reported by the periodic conformity check
        // x_B = T x_A: a face of A sees the cell behind its partner on B mapped by T^-1, a face of B the one on A by T
        ofc::Coupled toA, toB;
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j) toB.R[i][j] = lk.T.R[i][j], toA.R[i][j] = lk.T.R[j][i];
        toB.t = {lk.T.t.x, lk.T.t.y, lk.T.t.z};
        const Vec3 ti = lk.T.rot(lk.T.t, -1);
        toA.t = {-ti.x, -ti.y, -ti.z};
        for (int i = 0; i < A.size; ++i)
        {
            ofc::Coupled a = toA, b = toB;
            a.face = A.start + i, a.partner = B.start + i;
            b.face = B.start + i, b.partner = A.start + i;
            cpl.push_back(a), cpl.push_back(b);
        }
    }
    ofc::Limits L;
    L.minDeterminant = cfg.minCellDeterminant, L.minWeight = cfg.minFaceWeight;
    auto fv = [&](long f, std::vector<int>& out) {
        const auto v = pm.faces[int(f)];
        out.assign(v.begin(), v.end());
    };
    auto par = [](long n, auto fn) {
        const int nt = std::max(1, std::min<int>(ompThreads(), int(n / 20000) + 1));
#pragma omp parallel for num_threads(nt) schedule(static, 1)
        for (int t = 0; t < nt; ++t) fn(long(int64_t(n) * t / nt), long(int64_t(n) * (t + 1) / nt)); // 64-bit: long is 32-bit on Windows
    };
    const ofc::Result r = ofc::check(pm.pts, long(pm.faces.size()), long(pm.nInternal()), long(pm.nCells), fv, pm.owner.data(), pm.neigh.data(),
                                     cpl, L, par, true);
    auto blCells = [&](const std::vector<int>& cells) {
        long n = 0;
        for (int c : cells) n += size_t(c) < cellIsBl.size() && cellIsBl[size_t(c)];
        return n;
    };
    auto blFaces = [&](const std::vector<int>& faces) {
        long n = 0;
        for (int f : faces)
        {
            const int o = pm.owner[size_t(f)], nb = f < pm.nInternal() ? pm.neigh[size_t(f)] : -1;
            n += (size_t(o) < cellIsBl.size() && cellIsBl[size_t(o)]) || (nb >= 0 && size_t(nb) < cellIsBl.size() && cellIsBl[size_t(nb)]);
        }
        return n;
    };
    const long nErr = r.errors() + nFaceTet;
    std::printf("  checkMesh (OpenFOAM definitions): cell determinant min %.4g (< %g: %ld cells, %ld of them layer cells); concave cells (face planes) "
                "%ld (%ld layer cells); face interpolation weight min %.4g (< %g: %ld faces); face tets %d faces; concave face angles > 10 deg: "
                "%ld faces (warning, max %.2f deg)%s\n",
                r.detMin, cfg.minCellDeterminant, r.nUnderDetermined, blCells(r.underDetermined), r.nConcaveCells, blCells(r.concaveCells),
                r.weightMin, cfg.minFaceWeight, r.nLowWeight, nFaceTet, r.nConcaveFaces, r.concaveAngleMax,
                nErr == 0 ? ": OK" : cfg.checkMeshLimits ? ": FAILED (checkMesh errors)" : " (checkMeshLimits off: report only)");
    std::printf("[CHECKMESH] det_min=%.6g det_alti=%ld det_alti_bl=%ld icbukey_hucre=%ld icbukey_hucre_bl=%ld agirlik_min=%.6g agirlik_alti=%ld "
                "agirlik_alti_bl=%ld yuz_tet=%d icbukey_yuz=%ld icbukey_aci_max=%.4f hata=%ld zorunlu=%s\n",
                r.detMin, r.nUnderDetermined, blCells(r.underDetermined), r.nConcaveCells, blCells(r.concaveCells), r.weightMin, r.nLowWeight,
                blFaces(r.lowWeightFaces), nFaceTet, r.nConcaveFaces, r.concaveAngleMax, nErr, cfg.checkMeshLimits ? "evet" : "hayir");
    return r;
}

// (v33.8) diagnosis: checkMesh counts after a stage (PM_OFCHECK_STAGES=1); no effect on the mesh
static void ofStage(const PolyMesh& pm, const char* stage, const std::vector<char>* isBl = nullptr)
{
    if (!std::getenv("PM_OFCHECK_STAGES")) return;
    auto fv = [&](long f, std::vector<int>& out) {
        const auto v = pm.faces[int(f)];
        out.assign(v.begin(), v.end());
    };
    auto par = [](long n, auto fn) {
        const int nt = std::max(1, std::min<int>(ompThreads(), int(n / 20000) + 1));
#pragma omp parallel for num_threads(nt) schedule(static, 1)
        for (int t = 0; t < nt; ++t) fn(long(int64_t(n) * t / nt), long(int64_t(n) * (t + 1) / nt)); // 64-bit: long is 32-bit on Windows
    };
    const ofc::Result r = ofc::check(pm.pts, long(pm.faces.size()), long(pm.nInternal()), long(pm.nCells), fv, pm.owner.data(), pm.neigh.data(),
                                     std::vector<ofc::Coupled>(), ofc::Limits(), par, true);
    long bd = 0, bc = 0;
    if (isBl && !isBl->empty())
    {
        for (int c : r.underDetermined) bd += size_t(c) < isBl->size() && (*isBl)[size_t(c)];
        for (int c : r.concaveCells) bc += size_t(c) < isBl->size() && (*isBl)[size_t(c)];
    }
    std::vector<char> hasBnd(size_t(pm.nCells), 0);
    for (int f = pm.nInternal(); f < int(pm.faces.size()); ++f) hasBnd[size_t(pm.owner[size_t(f)])] = 1;
    long cb = 0, s3 = 0, s2 = 0, s1 = 0, sBig = 0;
    for (size_t i = 0; i < r.concaveCells.size(); ++i)
    {
        cb += hasBnd[size_t(r.concaveCells[i])];
        const double v = r.concaveSeverity[i];
        (v < 1e-3 ? s3 : v < 1e-2 ? s2 : v < 0.1 ? s1 : sBig)++;
    }
    std::printf("[OFSTAGE] asama=%s hucre=%d det_alti=%ld (bl %ld) det_min=%.3g icbukey_hucre=%ld (bl %ld, sinirli %ld; siddet <1e-3 %ld, <1e-2 %ld, "
                "<0.1 %ld, >=0.1 %ld) agirlik_alti=%ld agirlik_min=%.3g icbukey_yuz=%ld\n", stage, pm.nCells, r.nUnderDetermined, bd, r.detMin,
                r.nConcaveCells, bc, cb, s3, s2, s1, sBig, r.nLowWeight, r.weightMin, r.nConcaveFaces);
    std::fflush(stdout);
    // test hook (PM_TEST_HOOKS=1): PM_STOP_AFTER=<stage> ends the run after this measurement (no output files)
    if (std::getenv("PM_TEST_HOOKS") && std::getenv("PM_STOP_AFTER") && std::string(std::getenv("PM_STOP_AFTER")) == stage)
    {
        std::printf("RESULT: stopped after %s (PM_STOP_AFTER)\n", stage);
        std::fflush(stdout);
        std::_Exit(0);
    }
}

// ============================================================ periodic tools

struct PointPair
{
    int a, b, link;
};

// Pair the points of every periodic patch couple, snap side B exactly onto T(A).
static std::vector<PointPair> pairPeriodicPoints(PolyMesh& pm, const std::vector<PeriodicLink>& links)
{
    ScopedTimer timer_("pairPeriodicPoints");
    std::vector<PointPair> pairs;
    for (int l = 0; l < int(links.size()); ++l)
    {
        const Patch &A = pm.patches[links[l].patchA], &B = pm.patches[links[l].patchB];
        auto collect = [&](const Patch& p, double& area) {
            std::set<int> s;
            area = 0;
            for (int f = p.start; f < p.start + p.size; ++f)
            {
                Vec3 C, S;
                faceGeom(pm.pts, pm.faces[f], C, S);
                area += mag(S);
                s.insert(pm.faces[f].begin(), pm.faces[f].end());
            }
            return std::vector<int>(s.begin(), s.end());
        };
        double areaA, areaB;
        std::vector<int> pa = collect(A, areaA), pb = collect(B, areaB);
        if (pa.size() != pb.size() || A.size != B.size)
            throw std::runtime_error("periodic patches " + A.name + "/" + B.name + " have different meshes");
        std::vector<Vec3> bp;
        for (int i : pb) bp.push_back(pm.pts[i]);
        KdTree kd;
        kd.build(bp);
        // tolerance: a small fraction of the shortest patch edge at the point (graded / thin patches: the mean face
        // size can be far larger than the local spacing), never more than 2 % of the mean face size
        std::unordered_map<int, double> hLoc;
        for (int f = A.start; f < A.start + A.size; ++f)
        {
            const auto& fv = pm.faces[f];
            for (size_t k = 0; k < fv.size(); ++k)
            {
                const double e = mag(pm.pts[fv[k]] - pm.pts[fv[(k + 1) % fv.size()]]);
                for (int v : {fv[k], fv[(k + 1) % fv.size()]})
                {
                    auto it = hLoc.find(v);
                    if (it == hLoc.end()) hLoc[v] = e;
                    else it->second = std::min(it->second, e);
                }
            }
        }
        const double tolMean = 0.02 * std::sqrt(areaA / std::max(1, A.size));
        std::vector<char> used(pb.size(), 0);
        double worst = 0;
        auto fail = [&](int i, const Vec3& q, double d, int j, const char* why) {
            char buf[384];
            std::snprintf(buf, sizeof buf, ": point (%g %g %g) mapped to (%g %g %g), nearest point of %s at %.3g (local edge %.3g)%s", pm.pts[i].x,
                          pm.pts[i].y, pm.pts[i].z, q.x, q.y, q.z, B.name.c_str(), d, hLoc[i],
                          why ? why : j >= 0 && used[size_t(j)] ? ", already taken by another point" : "");
            throw std::runtime_error("periodic patches " + A.name + "/" + B.name + " do not match under the given transformation" + buf +
                                     " (refleks kenar zinciri ucu / cakisik nokta? bkz. [PERIODIC] satirlari)");
        };
        // (v33.9) pass 1: the nearest image as before; a point with two (near) coincident candidates on side B (a CAD pinch
        // point: two nodes at the same place, one per touching piece) is left to pass 2 - the nearest one alone would be
        // the kd-tree's pick (cross pairing, or "already taken" for the second point)
        std::vector<int> pairB(pa.size(), -1); // per point of side A: its image (index into pb)
        std::vector<std::vector<int>> amb;     // per point of side A left to pass 2: its candidates (index into pb)
        std::vector<size_t> ambAt;
        for (size_t ia = 0; ia < pa.size(); ++ia)
        {
            const int i = pa[ia];
            double d;
            Vec3 q = links[l].T.pt(pm.pts[i]);
            int j = kd.nearest(q, &d);
            const double tol = std::min(tolMean, 0.1 * hLoc[i]);
            worst = std::max(worst, d / std::max(hLoc[i], 1e-300));
            if (d > tol) fail(i, q, d, j, nullptr);
            std::vector<std::pair<double, int>> cand;
            kd.radius(q, tol, [&](int k) { cand.push_back({mag(bp[size_t(k)] - q), k}); });
            std::sort(cand.begin(), cand.end());
            if (cand.size() >= 2 && cand[1].first - cand[0].first <= 0.25 * tol)
            {
                std::vector<int> c;
                for (const auto& [dk, k] : cand)
                    if (dk - cand[0].first <= 0.25 * tol) c.push_back(k);
                amb.push_back(std::move(c)), ambAt.push_back(ia);
                continue;
            }
            if (used[size_t(j)]) fail(i, q, d, j, nullptr);
            used[size_t(j)] = 1;
            pm.pts[pb[size_t(j)]] = q;
            pairB[ia] = j;
        }
        // (v33.9) pass 2: a candidate that shares a face of side B with the image of an already paired face neighbour of
        // the point (topology, not distance); repeated while it pairs points; still undecided: stop with the message
        if (!amb.empty())
        {
            std::unordered_map<int, int> posA, posB; // point -> index into pa / pb
            for (size_t k = 0; k < pa.size(); ++k) posA[pa[k]] = int(k);
            for (size_t k = 0; k < pb.size(); ++k) posB[pb[k]] = int(k);
            std::vector<std::vector<int>> nbrA(pa.size()), facesB(pb.size()); // face neighbours (A) / faces (B) of the points
            for (int f = A.start; f < A.start + A.size; ++f)
                for (int v : pm.faces[f])
                    for (int w : pm.faces[f])
                        if (v != w) nbrA[size_t(posA[v])].push_back(posA[w]);
            for (int f = B.start; f < B.start + B.size; ++f)
                for (int v : pm.faces[f]) facesB[size_t(posB[v])].push_back(f);
            std::vector<char> done(amb.size(), 0);
            for (bool progress = true; progress;)
            {
                progress = false;
                for (size_t m = 0; m < amb.size(); ++m)
                {
                    if (done[m]) continue;
                    const size_t ia = ambAt[m];
                    int best = -1, bestScore = 0, nBest = 0;
                    for (int c : amb[m])
                    {
                        if (used[size_t(c)]) continue;
                        int score = 0;
                        for (int n : nbrA[ia])
                        {
                            const int jn = pairB[size_t(n)];
                            if (jn < 0) continue;
                            bool shared = false;
                            for (int f : facesB[size_t(c)])
                                for (int v : pm.faces[f])
                                    if (v == pb[size_t(jn)]) shared = true;
                            score += shared;
                        }
                        if (score > bestScore) best = c, bestScore = score, nBest = 1;
                        else if (score == bestScore && score > 0) ++nBest;
                    }
                    if (best < 0 || nBest != 1) continue;
                    const int i = pa[ia];
                    used[size_t(best)] = 1;
                    pm.pts[pb[size_t(best)]] = links[l].T.pt(pm.pts[i]);
                    pairB[ia] = best, done[m] = 1, progress = true;
                }
            }
            for (size_t m = 0; m < amb.size(); ++m)
                if (!done[m])
                {
                    const int i = pa[ambAt[m]];
                    const Vec3 q = links[l].T.pt(pm.pts[i]);
                    fail(i, q, mag(bp[size_t(amb[m][0])] - q), amb[m][0],
                         (", " + std::to_string(amb[m].size()) + " coincident candidate points on " + B.name + " and no shared face decides").c_str());
                }
            std::printf("    [PERIODIC] cakisik_nokta_eslestirme %s/%s: %zu nokta yuz komsulugu ile eslendi\n", A.name.c_str(), B.name.c_str(), amb.size());
        }
        for (size_t ia = 0; ia < pa.size(); ++ia) pairs.push_back({pa[ia], pb[size_t(pairB[ia])], l});
        std::printf("    periodic %s/%s: %zu point pairs, largest mismatch before snapping %.2e of the local edge length\n", A.name.c_str(),
                    B.name.c_str(), pa.size(), worst);
    }
    return pairs;
}

// (v33.8) BL-first with periodic patches: the stages after the join that move points one column / one point at a time
// (local column compression, column lifting, local repair) may move a point of one periodic side only.  The pairs are
// taken right after the join (pairPeriodicPoints: exact there); this copies the move of the side that moved onto its
// image (the larger move wins), so both sides stay images.  ref: positions of the pair points at the last call (2 per
// pair).  Returns the number of pairs changed.
static long mirrorPeriodicPoints(PolyMesh& pm, const std::vector<PointPair>& pairs, const std::vector<PeriodicLink>& links, std::vector<Vec3>& ref)
{
    if (ref.size() != 2 * pairs.size())
    {
        ref.resize(2 * pairs.size());
        for (size_t i = 0; i < pairs.size(); ++i) ref[2 * i] = pm.pts[size_t(pairs[i].a)], ref[2 * i + 1] = pm.pts[size_t(pairs[i].b)];
        return 0;
    }
    long n = 0;
    for (size_t i = 0; i < pairs.size(); ++i)
    {
        const PointPair& pr = pairs[i];
        const Xform& T = links[size_t(pr.link)].T;
        Vec3 &a = pm.pts[size_t(pr.a)], &b = pm.pts[size_t(pr.b)];
        const double da = mag(a - ref[2 * i]), db = mag(b - ref[2 * i + 1]);
        if (da == 0 && db == 0) continue;
        if (da >= db) b = T.pt(a);
        else a = T.rot(b - T.t, -1);
        ref[2 * i] = a, ref[2 * i + 1] = b;
        ++n;
    }
    return n;
}

// Reorder the faces of side B so that face i of A matches face i of B and the
// first vertices correspond (OpenFOAM cyclic requirement).
static void matchPeriodicFaces(PolyMesh& pm, const std::vector<PeriodicLink>& links)
{
    ScopedTimer timer_("matchPeriodicFaces");
    for (auto& lk : links)
    {
        const Patch &A = pm.patches[lk.patchA], &B = pm.patches[lk.patchB];
        if (A.size != B.size) throw std::runtime_error("periodic patches differ in size after meshing");
        auto centre = [&](int f) {
            Vec3 c;
            for (int v : pm.faces[f]) c = c + pm.pts[v];
            return (1.0 / pm.faces[f].size()) * c;
        };
        std::vector<Vec3> cb;
        for (int f = B.start; f < B.start + B.size; ++f) cb.push_back(centre(f));
        KdTree kd;
        kd.build(cb);
        std::vector<std::vector<int>> nf(B.size);
        std::vector<int> no(B.size);
        std::vector<char> used(B.size, 0);
        for (int i = 0; i < A.size; ++i)
        {
            const auto& fa = pm.faces[A.start + i];
            int j = kd.nearest(lk.T.pt(centre(A.start + i)));
            if (used[j] || pm.faces[B.start + j].size() != fa.size())
                throw std::runtime_error("periodic face matching failed for " + A.name + "/" + B.name);
            used[j] = 1;
            std::vector<int> g = pm.faces[B.start + j]; // a copy (rotated below)
            Vec3 p0 = lk.T.pt(pm.pts[fa[0]]);
            size_t best = 0;
            for (size_t k = 1; k < g.size(); ++k)
                if (mag(pm.pts[g[k]] - p0) < mag(pm.pts[g[best]] - p0)) best = k;
            std::rotate(g.begin(), g.begin() + best, g.end());
            nf[i] = g;
            no[i] = pm.owner[B.start + j];
        }
        pm.faces.replaceRange(B.start, nf); // the matched faces may differ in size from the ones they replace
        for (int i = 0; i < B.size; ++i) pm.owner[B.start + i] = no[i];
    }
}

// Final conformity check of the written cyclic patches (independent of how they were built): face i of A mapped by
// T must be face i of B with the OpenFOAM cyclic vertex order (first vertex shared, order reversed), and the point
// sets of A and B must be images of each other.  Mismatch measured relative to the shortest edge of the face pair.
// Prints one line per pair; returns false if any pair exceeds relTol.
static bool checkPeriodicConformity(const PolyMesh& pm, const std::vector<PeriodicLink>& links, double relTol = 1e-6)
{
    ScopedTimer timer_("checkPeriodicConformity");
    bool allOk = true;
    for (auto& lk : links)
    {
        const Patch &A = pm.patches[lk.patchA], &B = pm.patches[lk.patchB];
        double mx = 0, rel = 0;
        int nBadSize = 0;
        if (A.size != B.size) nBadSize = std::abs(A.size - B.size);
        for (int i = 0; i < std::min(A.size, B.size); ++i)
        {
            const auto &fa = pm.faces[A.start + i], &fb = pm.faces[B.start + i];
            const size_t n = fa.size();
            if (fb.size() != n)
            {
                nBadSize++;
                continue;
            }
            double h = 1e300, e = 0;
            for (size_t k = 0; k < n; ++k)
            {
                h = std::min({h, mag(pm.pts[fa[k]] - pm.pts[fa[(k + 1) % n]]), mag(pm.pts[fb[k]] - pm.pts[fb[(k + 1) % n]])});
                e = std::max(e, mag(lk.T.pt(pm.pts[fa[k]]) - pm.pts[fb[(n - k) % n]]));
            }
            mx = std::max(mx, e), rel = std::max(rel, e / std::max(h, 1e-300));
        }
        // the point sets: every point of B is the image of exactly one point of A
        std::set<int> sa, sb;
        for (int f = A.start; f < A.start + A.size; ++f) sa.insert(pm.faces[f].begin(), pm.faces[f].end());
        for (int f = B.start; f < B.start + B.size; ++f) sb.insert(pm.faces[f].begin(), pm.faces[f].end());
        const bool ok = nBadSize == 0 && sa.size() == sb.size() && rel <= relTol;
        std::printf("  periodic %s/%s: %d / %d faces, %zu / %zu points, max point mismatch %.2e (%.2e of the local edge length)%s  %s\n",
                    A.name.c_str(), B.name.c_str(), A.size, B.size, sa.size(), sb.size(), mx, rel,
                    nBadSize ? (" , " + std::to_string(nBadSize) + " face pairs differ in vertex count").c_str() : "",
                    ok ? "conformal" : "NOT CONFORMAL");
        allOk = allOk && ok;
    }
    return allOk;
}

// Non-orthogonality and skewness ACROSS the cyclic faces (as a solver / checkMesh sees them: the neighbour of a
// face of A is the cell behind its image on B, its centre mapped back by T^-1).  The quality check and the optimiser
// treat cyclic faces as boundary faces; this reports the coupled values.  Call after matchPeriodicFaces.
// Returns the number of face pairs beyond the limits.
static int cyclicQuality(const PolyMesh& pm, const std::vector<PeriodicLink>& links, double maxNonOrtho, double maxSkew)
{
    if (links.empty()) return 0;
    ScopedTimer timer_("cyclicQuality");
    const int nF = int(pm.faces.size()), nI = pm.nInternal(), nC = pm.nCells;
    // Only the cells that own a face of a periodic patch are read below: their centres are computed alone, with the
    // operations of the former loops over all faces in the same order (the faces of a cell in ascending order, the
    // owner side of a face before its neighbour side), i.e. the same bits.  fC / fS: of the faces of these cells.
    std::vector<int> slot(nC, -1); // cell -> index among the needed cells
    int nS = 0;
    for (auto& lk : links)
        for (int pi : {lk.patchA, lk.patchB})
        {
            const Patch& P = pm.patches[pi];
            for (int f = P.start; f < P.start + P.size; ++f)
                if (slot[pm.owner[f]] < 0) slot[pm.owner[f]] = nS++;
        }
    struct Use
    {
        int f, s, g; // face, side (0 owner, 1 neighbour), index of the face geometry
    };
    std::vector<Use> use;
    std::vector<Vec3> gC, gS; // centre / area vector of the faces of the needed cells
    for (int f = 0; f < nF; ++f)
    {
        const bool o = slot[pm.owner[f]] >= 0, n = f < nI && slot[pm.neigh[f]] >= 0;
        if (!o && !n) continue;
        const int g = int(gC.size());
        gC.emplace_back(), gS.emplace_back();
        faceGeom(pm.pts, pm.faces[f], gC[g], gS[g]);
        if (o) use.push_back({f, 0, g});
        if (n) use.push_back({f, 1, g});
    }
    std::vector<Vec3> cEst(nS), cCs(nS);
    std::vector<double> vol(nS, 0);
    std::vector<int> nFc(nS, 0);
    for (const Use& u : use)
    {
        const int c = slot[u.s ? pm.neigh[u.f] : pm.owner[u.f]];
        cEst[c] = cEst[c] + gC[u.g], nFc[c]++;
    }
    for (int c = 0; c < nS; ++c) cEst[c] = (1.0 / std::max(1, nFc[c])) * cEst[c];
    for (const Use& u : use)
    {
        const int c = slot[u.s ? pm.neigh[u.f] : pm.owner[u.f]];
        const double pv = (u.s ? -1.0 : 1.0) * dot(gS[u.g], gC[u.g] - cEst[c]) / 3.0;
        vol[c] += pv, cCs[c] = cCs[c] + pv * (0.75 * gC[u.g] + 0.25 * cEst[c]);
    }
    for (int c = 0; c < nS; ++c) cCs[c] = vol[c] > 0 ? (1.0 / vol[c]) * cCs[c] : cEst[c];
    // the patch faces are boundary faces: their owner is a needed cell, their geometry is recomputed (same function)
    auto cC = [&](int c) -> const Vec3& { return cCs[size_t(slot[c])]; };
    int nBad = 0;
    for (auto& lk : links)
    {
        const Patch &A = pm.patches[lk.patchA], &B = pm.patches[lk.patchB];
        Xform Ti;
        for (int r = 0; r < 3; ++r)
            for (int c = 0; c < 3; ++c) Ti.R[r][c] = lk.T.R[c][r];
        Ti.t = -1.0 * Ti.rot(lk.T.t);
        double noMax = 0, skMax = 0;
        int nNo = 0, nSk = 0;
        for (int i = 0; i < std::min(A.size, B.size); ++i)
        {
            const int f = A.start + i;
            const Vec3 co = cC(pm.owner[f]), cn = Ti.pt(cC(pm.owner[B.start + i]));
            Vec3 fCf, fSf;
            faceGeom(pm.pts, pm.faces[f], fCf, fSf);
            const Vec3 d = cn - co;
            const double dS = dot(d, fSf);
            const double ang = std::acos(std::max(-1.0, std::min(1.0, dS / (mag(d) * mag(fSf) + 1e-300)))) * 180.0 / M_PI;
            const Vec3 sv = fCf - (co + (dot(fCf - co, fSf) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
            const Vec3 svHat = unit(sv);
            double fd = 0.2 * mag(d) + 1e-300;
            for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(svHat, pm.pts[v] - fCf)));
            const double sk = mag(sv) / fd;
            noMax = std::max(noMax, ang), skMax = std::max(skMax, sk);
            nNo += ang > maxNonOrtho, nSk += sk > maxSkew;
            nBad += ang > maxNonOrtho || sk > maxSkew;
        }
        std::printf("  cyclic %s/%s: across the coupled faces non-orthogonality max %.2f (> %.0f: %d faces), skewness max %.3f (> %.1f: %d faces)\n",
                    A.name.c_str(), B.name.c_str(), noMax, maxNonOrtho, nNo, skMax, maxSkew, nSk);
    }
    return nBad;
}

// ============================================================ boundary layers
//
// The polyhedral mesh is shrunk away from the layer patches (displacement decays
// into the interior) and the gap is filled with polygonal prisms extruded from
// the wall polygons.  Wall points lying on other patches slide inside them.

struct LayerResult
{
    PolyMesh mesh;
    std::vector<int> src;      // per base point: wall point that drives its motion (-1: none)
    std::vector<int> wallFace; // base face index of every layer wall face
    int nPinned = 0, nGapLimited = 0, nFacesT = 0, nConvexWrap = 0;
    double sizeSpreadMed = 1, sizeSpreadMax = 1; // wall cell size p90/p10 inside a CAD face: median / worst face
    double thickMin = 0, thickMax = 0, nominalShare = 1; // share of wall points at the constant thickness of their CAD face
    std::vector<char> pinned, sharp; // per base point: layers collapsed / on a knife edge
    std::vector<double> thickRaw, thickGap; std::vector<char> gapLim;
    std::vector<int> wallIdx;        // per base point: index of its layer column (-1: none); layer point (p, l) = nP + wallIdx[p] * n + l
    std::vector<double> thick, hLoc; // per base wall point: total thickness (before scale), local surface edge length
};

static LayerResult addLayers(const PolyMesh& base, const Config& cfg, const std::vector<PeriodicLink>& links,
                             const std::vector<PointPair>& pairs, const std::vector<double>& scale,
                             const std::vector<int>& cadTag, // CAD face of every base boundary face
                             const std::vector<double>& wallH) // per base face: average surface-mesh edge length there
{
    ScopedTimer timer_("addLayers");
    const int nP = int(base.pts.size()), nF = int(base.faces.size()), nI = base.nInternal(), n = cfg.nLayers;
    const double g = cfg.layerGrowth;
    std::vector<int> fp = facePatchIds(base);
    std::vector<char> layerPatch(base.patches.size(), 0);
    for (auto& name : cfg.layerPatches)
    {
        bool found = false;
        for (size_t p = 0; p < base.patches.size(); ++p)
            if (base.patches[p].name == name) layerPatch[p] = found = true;
        if (!found) throw std::runtime_error("layers: unknown patch " + name);
    }

    // ---- per boundary point: wall normal, local size, distinct face normals around it
    std::vector<Vec3> wallN(nP);
    std::vector<double> wallArea(nP, 0), wallEdgeLen(nP, 0);
    std::vector<int> wallCnt(nP, 0);
    std::vector<std::vector<Vec3>> wallNs(nP), otherNs(nP);
    std::vector<std::pair<int, int>> wallEdges;
    LayerResult res;
    auto addNormal = [](std::vector<Vec3>& list, Vec3 nrm) {
        for (auto& m : list)
            if (dot(m, nrm) > 0.94) return; // within ~20 degrees of a known direction
        list.push_back(nrm);
    };
    for (int f = nI; f < nF; ++f)
    {
        Vec3 C, S;
        faceGeom(base.pts, base.faces[f], C, S);
        const auto& fv = base.faces[f];
        for (size_t i = 0; i < fv.size(); ++i)
        {
            if (layerPatch[fp[f]])
            {
                wallN[fv[i]] = wallN[fv[i]] + S;
                wallArea[fv[i]] += mag(S);
                wallEdgeLen[fv[i]] += wallH[f];
                wallCnt[fv[i]]++;
                wallEdges.push_back(std::minmax(fv[i], fv[(i + 1) % fv.size()]));
                addNormal(wallNs[fv[i]], unit(S));
            }
            else addNormal(otherNs[fv[i]], unit(S));
        }
    }
    std::sort(wallEdges.begin(), wallEdges.end());
    wallEdges.erase(std::unique(wallEdges.begin(), wallEdges.end()), wallEdges.end());
    // At wall edges and corners the area-weighted normal is dominated by the larger faces, so a plain
    // 90 degree edge could look like a knife edge.  Use the direction with the best visibility of all
    // wall faces around the point instead (maximises the smallest n.m): the bisector at an edge.
    for (int p = 0; p < nP; ++p)
    {
        if (wallNs[p].size() < 2) continue;
        Vec3 nrm;
        for (auto& m : wallNs[p]) nrm = nrm + m;
        if (mag(nrm) < 1e-6) continue;
        nrm = unit(nrm);
        for (int it = 0; it < 60; ++it)
        {
            const Vec3* worst = &wallNs[p][0];
            for (auto& m : wallNs[p])
                if (dot(nrm, m) < dot(nrm, *worst)) worst = &m;
            Vec3 t = unit(nrm + (0.5 / (1 + it)) * (*worst));
            if (mag(t) > 0) nrm = t;
        }
        wallN[p] = nrm;
    }

    // orthonormal bases of the directions a boundary point must not move in
    auto makeBasis = [](const std::vector<Vec3>& a, const std::vector<Vec3>* b2) {
        std::vector<Vec3> basis;
        auto add = [&](const std::vector<Vec3>& l) {
            for (Vec3 m : l)
            {
                for (auto& e : basis) m = m - dot(m, e) * e;
                if (mag(m) > 0.3 && basis.size() < 3) basis.push_back(unit(m));
            }
        };
        add(a);
        if (b2) add(*b2);
        return basis;
    };
    auto project = [](const std::vector<Vec3>& basis, Vec3 v) {
        if (basis.size() >= 3) return Vec3{};
        for (auto& e : basis) v = v - dot(v, e) * e;
        return v;
    };
    std::vector<std::vector<Vec3>> consBasis(nP), tanBasis(nP);
    for (int p = 0; p < nP; ++p)
        if (!wallNs[p].empty() || !otherNs[p].empty())
        {
            consBasis[p] = makeBasis(otherNs[p], nullptr);
            tanBasis[p] = makeBasis(otherNs[p], &wallNs[p]);
        }

    // ---- thickness and prescribed (normal) displacement of wall points
    std::vector<double> thick(nP, 0);
    const double sumFrac = (std::pow(g, n) - 1) / (g - 1); // total / first height
    std::vector<int> ptTag(nP, -1);                        // CAD face that sets the thickness of a wall point
    std::map<int, double> faceT;                           // nominal thickness of every CAD face
    if (cfg.layerPerFace)
    {
        // one thickness per CAD face, from the typical (median) wall cell size on that face; on faces with graded
        // sizes (auto face sizing) from the fine end (10th percentile), and never more than the local size asks for
        std::map<int, std::vector<double>> sz;
        for (int f = nI; f < nF; ++f)
        {
            if (!layerPatch[fp[f]]) continue;
            Vec3 C, S;
            faceGeom(base.pts, base.faces[f], C, S);
            sz[cadTag[f]].push_back(std::sqrt(mag(S)));
        }
        std::vector<double> spread; // per face: p90 / p10 of the wall cell size
        for (auto& [tag, v] : sz)
        {
            std::sort(v.begin(), v.end());
            if (v.size() >= 20) spread.push_back(v[size_t(0.9 * (v.size() - 1))] / v[size_t(0.1 * (v.size() - 1))]);
            const double h = cfg.gradedFaces.count(tag) ? v[size_t(0.1 * (v.size() - 1))] : v[v.size() / 2];
            faceT[tag] = cfg.firstHeight > 0 ? cfg.firstHeight * sumFrac : cfg.transition * h * sumFrac / std::pow(g, n - 1);
        }
        std::sort(spread.begin(), spread.end());
        if (!spread.empty()) res.sizeSpreadMed = spread[spread.size() / 2], res.sizeSpreadMax = spread.back();
        for (int p = 0; p < nP; ++p)
            if (wallCnt[p]) thick[p] = 1e300;
        for (int f = nI; f < nF; ++f)
        {
            if (!layerPatch[fp[f]]) continue;
            const double T = faceT[cadTag[f]];
            for (int v : base.faces[f])
                if (T < thick[v]) thick[v] = T, ptTag[v] = cadTag[f];
        }
    }
    else
    {
        for (int p = 0; p < nP; ++p)
            if (wallCnt[p])
            {
                // Fluent "smooth-transition": height of the last layer = transition ratio x average edge length
                // of the surface mesh at the point, first height = last / growth^(n-1)
                double h = wallEdgeLen[p] / wallCnt[p];
                thick[p] = cfg.firstHeight > 0 ? cfg.firstHeight * sumFrac : cfg.transition * h * sumFrac / std::pow(g, n - 1);
            }
        for (int it = 0; it < 3; ++it) // smooth the thickness along the wall
        {
            std::vector<double> ts(nP, 0);
            std::vector<int> cnt(nP, 0);
            for (auto& [a, b] : wallEdges) ts[a] += thick[b], ts[b] += thick[a], cnt[a]++, cnt[b]++;
            for (int p = 0; p < nP; ++p)
                if (cnt[p]) thick[p] = 0.5 * thick[p] + 0.5 * ts[p] / cnt[p];
        }
    }
    res.thickRaw = thick;
    res.gapLim.assign(nP, 0);
    // ---- very sharp wall edges: the layers collapse onto the edge and grow linearly away from it
    std::vector<char> pinned(nP, 0), sharp(nP, 0);
    const double pinCos = std::cos(cfg.layerPinAngle * M_PI / 180.0);
    {
        std::vector<double> dEdge(nP, 1e300);
        bool any = false;
        for (int p = 0; p < nP; ++p)
        {
            if (!wallCnt[p]) continue;
            const Vec3 in = -1.0 * unit(wallN[p]);
            double cosEdge = 1;
            for (auto& m : wallNs[p]) cosEdge = std::min(cosEdge, -dot(in, m));
            sharp[p] = cosEdge < 0.5; // wall normals more than 120 degrees apart
            if (cosEdge < pinCos || scale[p] < 0) pinned[p] = 1, dEdge[p] = 0, any = true;
        }
        for (auto& pr : pairs)
            if (pinned[pr.a] || pinned[pr.b]) pinned[pr.a] = pinned[pr.b] = 1, dEdge[pr.a] = dEdge[pr.b] = 0;
        for (int sweep = 0; any && sweep < 12; ++sweep)
            for (auto& [a, b] : wallEdges)
            {
                const double l = mag(base.pts[a] - base.pts[b]);
                dEdge[a] = std::min(dEdge[a], dEdge[b] + l);
                dEdge[b] = std::min(dEdge[b], dEdge[a] + l);
            }
        for (int p = 0; p < nP; ++p)
            if (wallCnt[p] && !pinned[p] && dEdge[p] < 1e300) thick[p] = std::min(thick[p], cfg.layerPinSlope * dEdge[p]);
    }
    // ---- proximity: in narrow gaps the layers of both walls together may use only part of the gap
    if (cfg.layerGapFactor > 0)
    {
        std::vector<Vec3> wc, wn;
        for (int f = nI; f < nF; ++f)
        {
            if (!layerPatch[fp[f]]) continue;
            Vec3 C, S;
            faceGeom(base.pts, base.faces[f], C, S);
            wc.push_back(C), wn.push_back(unit(S));
        }
        KdTree tree;
        tree.build(wc);
        for (int p = 0; p < nP; ++p)
        {
            if (!wallCnt[p]) continue;
            const Vec3 in = -1.0 * unit(wallN[p]), x = base.pts[p];
            double gap = 1e300;
            tree.radius(x, thick[p] / cfg.layerGapFactor, [&](int i) {
                Vec3 r = wc[i] - x;
                double dist = mag(r);
                // a wall face in front of the point whose outward normal looks along our inward direction
                if (dist > 1e-12 && dot(r, in) > 0.5 * dist && dot(wn[i], in) > 0.3) gap = std::min(gap, dot(r, in));
            });
            if (gap < 1e300 && thick[p] > cfg.layerGapFactor * gap) thick[p] = cfg.layerGapFactor * gap, res.nGapLimited++, res.gapLim[p] = 1;
        }
        res.thickGap = thick;
        // a face that is gap-limited on a good part of its area gets the reduced thickness everywhere
        if (cfg.layerPerFace)
        {
            std::map<int, std::vector<double>> tv;
            for (int p = 0; p < nP; ++p)
                if (wallCnt[p] && !pinned[p] && ptTag[p] >= 0) tv[ptTag[p]].push_back(thick[p]);
            for (auto& [tag, v] : tv)
            {
                std::sort(v.begin(), v.end());
                const double t10 = v[size_t(0.1 * (v.size() - 1))];
                if (t10 < 0.999 * faceT[tag]) faceT[tag] = t10;
            }
            for (int p = 0; p < nP; ++p)
                if (wallCnt[p] && ptTag[p] >= 0) thick[p] = std::min(thick[p], faceT[ptTag[p]]);
        }
    }
    if (!cfg.layerPerFace)
    {
        // Thickness gradient limit along the wall (as Fluent does): |dT/ds| <= layerBlendSlope.  Only lowers the
        // thickness next to points that are thinner (gap-limited, near a collapsed edge, much finer surface mesh):
        // a converged min-plus propagation (Dijkstra), so a limited point leaves a smooth ramp, never a cliff.
        // (Replaces two unconverged sweeps of a 1.3 neighbour-ratio limit, which left steps of up to 7:1 next to
        // gap-limited points: those steps caused most of the cells that failed after layering.)
        const double sl = cfg.layerBlendSlope >= 0 ? cfg.layerBlendSlope : 0.2;
        std::vector<std::vector<std::pair<int, double>>> wadj(nP);
        for (auto& [a, b] : wallEdges)
        {
            const double l = mag(base.pts[a] - base.pts[b]);
            wadj[a].push_back({b, l}), wadj[b].push_back({a, l});
        }
        std::priority_queue<std::pair<double, int>, std::vector<std::pair<double, int>>, std::greater<>> pq;
        for (int p = 0; p < nP; ++p)
            if (wallCnt[p] && !pinned[p]) pq.push({thick[p], p});
        while (!pq.empty())
        {
            auto [t, p] = pq.top();
            pq.pop();
            if (t > thick[p]) continue;
            for (auto& [q, l] : wadj[p])
                if (!pinned[q] && thick[q] > t + sl * l * (1 + 1e-12)) thick[q] = t + sl * l, pq.push({thick[q], q});
        }
    }
    if (cfg.layerPerFace)
    {
        // graded faces: near their fine edges no thicker than the local wall cell size asks for
        if (cfg.firstHeight <= 0)
            for (int p = 0; p < nP; ++p)
                if (wallCnt[p] && !pinned[p] && ptTag[p] >= 0 && cfg.gradedFaces.count(ptTag[p]))
                    thick[p] = std::min(thick[p], cfg.transition * std::sqrt(wallArea[p] / wallCnt[p]) * sumFrac / std::pow(g, n - 1));
        // where faces of different thickness meet (or a point is gap-limited) the thicker side ramps down
        for (int sweep = 0; sweep < 200; ++sweep)
        {
            bool changed = false;
            for (auto& [a, b] : wallEdges)
            {
                if (pinned[a] || pinned[b]) continue;
                const double l = (cfg.layerBlendSlope >= 0 ? cfg.layerBlendSlope : 0.3) * mag(base.pts[a] - base.pts[b]);
                if (thick[a] > thick[b] + l + 1e-12) thick[a] = thick[b] + l, changed = true;
                if (thick[b] > thick[a] + l + 1e-12) thick[b] = thick[a] + l, changed = true;
            }
            if (!changed) break;
        }
        int nWall = 0, nNominal = 0;
        for (int p = 0; p < nP; ++p)
            if (wallCnt[p] && ptTag[p] >= 0) nWall++, nNominal += thick[p] >= 0.99 * faceT[ptTag[p]];
        res.nominalShare = nWall ? double(nNominal) / nWall : 1;
        res.nFacesT = int(faceT.size());
    }
    res.thick = thick;
    res.hLoc.assign(nP, 0);
    for (int p = 0; p < nP; ++p)
        if (wallCnt[p]) res.hLoc[p] = wallEdgeLen[p] / wallCnt[p];
    std::vector<Vec3> dfix(nP), disp(nP);
    // Convex wall edges / corners (and saddle points where a convex edge meets a concave one, e.g. a vane standing
    // on an end wall): the layers wrap around the edge with a rounded offset, the column has the length of the
    // thickness (a circular arc of radius T around the edge) instead of T / cos(half angle) (the square offset
    // corner, sqrt(2) T at 90 degrees).  The square corner stretched the interior cells in front of the edge
    // (fan) and pushed the end-wall layers of a vane corner out of their faces: most of the cells that failed
    // right after layering were there.  Concave edges keep T / cos (the offset stays parallel to both walls).
    // Convex vs concave from the face centres: across a convex edge the other face lies on the outer side of
    // the mean plane of the two faces (symmetric test, independent of the face sizes).
    std::vector<char> convexPt(nP, 0);
    std::vector<Vec3> saddleDir(nP);
    {
        std::vector<Vec3> fc(nF), fn(nF);
        std::vector<std::vector<int>> pfW(nP);
        for (int f = nI; f < nF; ++f)
            if (layerPatch[fp[f]])
            {
                Vec3 S;
                faceGeom(base.pts, base.faces[f], fc[f], S);
                fn[f] = unit(S);
                for (int v : base.faces[f]) pfW[v].push_back(f);
            }
        for (int p = 0; p < nP; ++p)
        {
            if (!wallCnt[p] || wallNs[p].size() < 2) continue;
            for (size_t i = 0; i < pfW[p].size() && !convexPt[p]; ++i)
                for (size_t j = i + 1; j < pfW[p].size(); ++j)
                {
                    const int f1 = pfW[p][i], f2 = pfW[p][j];
                    const Vec3 r = fc[f2] - fc[f1];
                    if (dot(fn[f1], fn[f2]) < 0.94 && dot(r, fn[f1] - fn[f2]) > 0.1 * mag(r))
                    {
                        convexPt[p] = 1;
                        break;
                    }
                }
            if (!convexPt[p]) continue;
            // saddle: one wall direction (e.g. the end wall) is concave against all the others, which form convex
            // edges among themselves (the vane): full height over the end wall + rounded wrap around the vane edge
            const auto& Ns = wallNs[p];
            const size_t K = Ns.size();
            std::vector<int> cl(pfW[p].size());
            for (size_t i = 0; i < pfW[p].size(); ++i)
            {
                int best = 0;
                for (size_t k = 1; k < K; ++k)
                    if (dot(fn[pfW[p][i]], Ns[k]) > dot(fn[pfW[p][i]], Ns[best])) best = int(k);
                cl[i] = best;
            }
            std::vector<char> concK(K * K, 0);
            for (size_t i = 0; i < pfW[p].size(); ++i)
                for (size_t j = i + 1; j < pfW[p].size(); ++j)
                {
                    const int f1 = pfW[p][i], f2 = pfW[p][j];
                    if (cl[i] == cl[j] || dot(fn[f1], fn[f2]) >= 0.94) continue;
                    const Vec3 r = fc[f2] - fc[f1];
                    const double sg = dot(r, fn[f1] - fn[f2]);
                    if (sg < -0.1 * mag(r)) concK[cl[i] * K + cl[j]] = concK[cl[j] * K + cl[i]] = 1;
                }
            int eK = -1, nE = 0;
            for (size_t k = 0; k < K; ++k)
            {
                bool all = true;
                for (size_t m = 0; m < K; ++m)
                    if (m != k && !concK[k * K + m]) all = false;
                if (all) eK = int(k), nE++;
            }
            if (nE != 1) continue;
            const Vec3 eIn = -1.0 * Ns[eK];
            Vec3 u;
            for (size_t k = 0; k < K; ++k)
                if (int(k) != eK) u = u - Ns[k];
            u = u - dot(u, eIn) * eIn;
            if (mag(u) < 1e-6) continue;
            saddleDir[p] = eIn + unit(u);
        }
    }
    res.thickMin = 1e300;
    for (int p = 0; p < nP; ++p)
        if (wallCnt[p])
        {
            Vec3 in = -1.0 * unit(wallN[p]);
            double cosEdge = 1; // at wall edges/corners: keep the full thickness normal to every wall face
            for (auto& m : wallNs[p]) cosEdge = std::min(cosEdge, -dot(in, m));
            if (pinned[p])
            {
                res.nPinned++;
                continue;
            }
            double T = thick[p] * scale[p] / (convexPt[p] ? 1.0 : std::max(cosEdge, 0.5));
            res.nConvexWrap += convexPt[p] && std::max(cosEdge, 0.5) < 1 / 1.05; // column > 5 % shorter than the square corner
            Vec3 d = unit(project(consBasis[p], in));
            double c = dot(d, in);
            if (c < 0.2) pinned[p] = 1, res.nPinned++;
            else dfix[p] = (T / std::max(c, 0.4)) * d;
            if (mag(saddleDir[p]) > 0 && consBasis[p].empty() && c >= 0.2) dfix[p] = thick[p] * scale[p] * saddleDir[p];
        }
    for (auto& pr : pairs) pinned[pr.a] = pinned[pr.b] = pinned[pr.a] || pinned[pr.b];
    for (auto& pr : pairs) // identical motion on both sides of a periodic pair
        if (wallCnt[pr.a] || wallCnt[pr.b])
        {
            const Xform& T = links[pr.link].T;
            if (pr.a == pr.b) // a point on the rotation axis is its own image: it may move along the axis only
            {
                dfix[pr.a] = T.fixedPart(dfix[pr.a]);
                continue;
            }
            Vec3 d = 0.5 * (dfix[pr.a] + T.rot(dfix[pr.b], -1));
            dfix[pr.a] = d, dfix[pr.b] = T.rot(d);
        }
    for (int p = 0; p < nP; ++p)
        if (wallCnt[p])
        {
            if (pinned[p]) dfix[p] = Vec3{};
            disp[p] = dfix[p];
            if (!pinned[p])
                res.thickMin = std::min(res.thickMin, mag(dfix[p])), res.thickMax = std::max(res.thickMax, mag(dfix[p]));
        }

    // ---- influence zone and initial interior displacement: multi-source Dijkstra, linear decay
    std::vector<std::vector<int>> adj(nP);
    for (const FaceView f : base.faces)
        for (size_t i = 0; i < f.size(); ++i)
        {
            int a = f[i], b = f[(i + 1) % f.size()];
            adj[a].push_back(b), adj[b].push_back(a);
        }
    for (auto& l : adj)
    {
        std::sort(l.begin(), l.end());
        l.erase(std::unique(l.begin(), l.end()), l.end());
    }
    std::vector<std::vector<std::pair<int, int>>> jump(nP); // partner point, signed link id (+: A->B)
    for (auto& pr : pairs) jump[pr.a].push_back({pr.b, pr.link + 1}), jump[pr.b].push_back({pr.a, -(pr.link + 1)});
    const double K = cfg.layerReach; // influence distance = K * layer thickness
    struct Node
    {
        double d;
        int p, src;
        std::array<int, 2> rot; // rotation counts for (up to) two periodic links
        bool operator>(const Node& o) const { return d > o.d; }
    };
    std::vector<double> dist(nP, 1e300);
    res.src.assign(nP, -1);
    std::vector<std::array<int, 2>> rotOf(nP, {0, 0});
    std::priority_queue<Node, std::vector<Node>, std::greater<Node>> pq;
    for (int p = 0; p < nP; ++p)
        if (wallCnt[p]) pq.push({0, p, p, {0, 0}});
    while (!pq.empty())
    {
        Node nd = pq.top();
        pq.pop();
        if (nd.d >= dist[nd.p]) continue;
        dist[nd.p] = nd.d, res.src[nd.p] = nd.src, rotOf[nd.p] = nd.rot;
        const double reach = K * mag(dfix[nd.src]);
        for (int q : adj[nd.p])
        {
            double d2 = nd.d + mag(base.pts[q] - base.pts[nd.p]);
            if (d2 < dist[q] && d2 < reach) pq.push({d2, q, nd.src, nd.rot});
        }
        for (auto& [q, lk] : jump[nd.p])
            if (nd.d < dist[q])
            {
                Node m{nd.d, q, nd.src, nd.rot};
                int l = std::abs(lk) - 1;
                if (l < 2) m.rot[l] += lk > 0 ? 1 : -1;
                pq.push(m);
            }
    }
    std::vector<int> zone;
    for (int p = 0; p < nP; ++p)
    {
        if (res.src[p] < 0) continue;
        zone.push_back(p);
        if (wallCnt[p]) continue;
        int s = res.src[p];
        Vec3 d = dfix[s];
        for (int l = 0; l < 2 && l < int(links.size()); ++l) d = links[l].T.rot(d, rotOf[p][l]);
        double w = std::max(0.0, 1.0 - dist[p] / (K * mag(dfix[s]) + 1e-300));
        disp[p] = project(tanBasis[p], w * d);
    }
    auto syncPairs = [&] {
        for (auto& pr : pairs)
        {
            const Xform& T = links[pr.link].T;
            if (pr.a == pr.b)
            {
                disp[pr.a] = T.fixedPart(disp[pr.a]);
                continue;
            }
            Vec3 d = 0.5 * (disp[pr.a] + T.rot(disp[pr.b], -1));
            disp[pr.a] = d, disp[pr.b] = T.rot(d);
        }
    };
    syncPairs();
    // ---- Laplace smoothing of the displacement inside the zone.  Wall points keep
    //      their normal displacement but slide tangentially (needed at concave corners,
    //      where the layer of one wall pushes the points of the other wall sideways).
    // inverse-distance weights (close to a geometric Laplacian), fixed during the smoothing: precomputed
    std::vector<int> zp, zStart(1, 0), zq;
    std::vector<double> zw, zInv;
    for (int p : zone)
    {
        if (adj[p].empty()) continue;
        double wsum = 0;
        for (int q : adj[p])
        {
            const double w = 1.0 / (mag(base.pts[q] - base.pts[p]) + 1e-300);
            zq.push_back(q), zw.push_back(w), wsum += w;
        }
        zp.push_back(p), zStart.push_back(int(zq.size())), zInv.push_back(1.0 / wsum);
    }
    // per smoothed point: kind (0 pinned, 1 wall, 2 free) and its tangent basis, stored flat
    std::vector<char> zKind(zp.size()), zNb(zp.size());
    std::vector<std::array<Vec3, 3>> zB(zp.size());
    for (size_t i = 0; i < zp.size(); ++i)
    {
        const int p = zp[i];
        zKind[i] = pinned[p] ? 0 : wallCnt[p] ? 1 : 2;
        zNb[i] = char(std::min<size_t>(tanBasis[p].size(), 3));
        for (int k = 0; k < zNb[i]; ++k) zB[i][k] = tanBasis[p][k];
    }
    auto projectZ = [&](size_t i, Vec3 v) { // = project(tanBasis[zp[i]], v)
        if (zNb[i] >= 3) return Vec3{};
        for (int k = 0; k < zNb[i]; ++k) v = v - dot(v, zB[i][k]) * zB[i][k];
        return v;
    };
    // The wall points slide only during the first sweeps (wallSlideSweeps): enough for the slide a concave edge
    // needs (a few wall cells), while the interior keeps smoothing.  Sliding through all sweeps let the slides of
    // corners and gaps diffuse far along flat walls and tilt their layer columns (about 1/4 of the failing cells).
    const int wallSlideSweeps = 12;
    for (int it = 0; it < cfg.layerSmoothIter; ++it)
    {
        for (size_t i = 0; i < zp.size(); ++i)
        {
            const int p = zp[i];
            if (it >= wallSlideSweeps && zKind[i] == 1) continue;
            Vec3 avg;
            for (int j = zStart[i]; j < zStart[i + 1]; ++j) avg = avg + zw[j] * disp[zq[j]];
            avg = zInv[i] * avg;
            disp[p] = zKind[i] == 0 ? Vec3{} : zKind[i] == 1 ? dfix[p] + projectZ(i, avg) : projectZ(i, avg);
        }
        syncPairs();
    }

    // ---- new points: level 0 (on the wall) .. level n (= moved base point); pinned points are shared by all levels
    std::vector<int> wallIdx(nP, -1);
    int nW = 0;
    for (int p = 0; p < nP; ++p)
        if (wallCnt[p] && !pinned[p]) wallIdx[p] = nW++;
    std::vector<Vec3> pts(base.pts);
    pts.resize(nP + size_t(nW) * n);
    for (int p = 0; p < nP; ++p)
    {
        if (wallIdx[p] >= 0)
            for (int l = 0; l < n; ++l)
                pts[nP + wallIdx[p] * n + l] = base.pts[p] + ((std::pow(g, l) - 1) / (std::pow(g, n) - 1)) * disp[p];
        pts[p] = base.pts[p] + disp[p];
    }
    auto lp = [&](int p, int l) { return (l == n || wallIdx[p] < 0) ? p : nP + wallIdx[p] * n + l; };

    // ---- topology.  A wall face is "active" (gets prism cells) unless all its points are pinned.
    std::vector<int> wfIdx(nF, -1);
    for (int f = nI; f < nF; ++f)
    {
        if (!layerPatch[fp[f]]) continue;
        bool any = false;
        for (int p : base.faces[f]) any = any || wallIdx[p] >= 0;
        if (any) wfIdx[f] = int(res.wallFace.size()), res.wallFace.push_back(f);
    }
    auto clean = [](std::vector<int>& v) { // drop repeated points of a collapsed face (and spikes a-b-a)
        std::vector<int> o;
        for (int x : v)
            if (o.empty() || o.back() != x) o.push_back(x);
        while (o.size() > 1 && o.front() == o.back()) o.pop_back();
        v.swap(o);
        if (v.size() >= 3) pmd::despikeLoop(v);
        return v.size() >= 3;
    };
    RawFaces rf;
    rf.reserve(base.faces.size() + res.wallFace.size() * (n + 4) * 2);
    auto cell = [&](int f, int l) { return base.nCells + wfIdx[f] * n + l; };
    std::unordered_map<uint64_t, std::array<int, 2>> bEdge; // boundary edge -> its two boundary faces
    for (int f = nI; f < nF; ++f)
        for (size_t i = 0; i < base.faces[f].size(); ++i)
        {
            auto it = bEdge.try_emplace(edgeKey(base.faces[f][i], base.faces[f][(i + 1) % base.faces[f].size()]),
                                        std::array<int, 2>{-1, -1}).first;
            (it->second[0] < 0 ? it->second[0] : it->second[1]) = f;
        }
    for (int f = 0; f < nF; ++f)
    {
        const auto& v = base.faces[f];
        if (f < nI) rf.push_back(v, base.owner[f], base.neigh[f], -1);
        else if (wfIdx[f] < 0) rf.push_back(v, base.owner[f], -1, fp[f]);
        else
        {
            for (int l = 0; l <= n; ++l) // caps, normal towards the wall
            {
                std::vector<int> cap;
                for (int p : v) cap.push_back(lp(p, l));
                if (l == 0) rf.push_back(cap, cell(f, 0), -1, fp[f]);
                else rf.push_back(cap, l == n ? base.owner[f] : cell(f, l), cell(f, l - 1), -1);
            }
            // side faces: one per run of consecutive edges shared with the same neighbour wall face
            const size_t m = v.size();
            std::vector<int> oth(m);
            for (size_t i = 0; i < m; ++i)
            {
                auto& two = bEdge.at(edgeKey(v[i], v[(i + 1) % m]));
                oth[i] = two[0] == f ? two[1] : two[0];
                if (oth[i] < 0) throw std::runtime_error("layers: open boundary edge");
            }
            size_t s0 = 0;
            for (size_t i = 0; i < m; ++i)
                if (oth[i] != oth[(i + m - 1) % m]) s0 = i;
            for (size_t k = 0; k < m;)
            {
                const size_t i = (s0 + k) % m;
                const int other = oth[i];
                const bool otherActive = wfIdx[other] >= 0;
                size_t len = 1;
                if (otherActive)
                    while (k + len < m && oth[(s0 + k + len) % m] == other && wallIdx[v[(i + len) % m]] >= 0) ++len;
                for (int l = 0; l < n && (!otherActive || f < other); ++l)
                {
                    std::vector<int> side;
                    for (size_t j = 0; j <= len; ++j) side.push_back(lp(v[(i + j) % m], l));
                    for (size_t j = len + 1; j-- > 0;) side.push_back(lp(v[(i + j) % m], l + 1));
                    if (!clean(side)) continue; // fully collapsed
                    if (otherActive) rf.push_back(side, cell(other, l), cell(f, l), -1);
                    else
                    {
                        std::reverse(side.begin(), side.end());
                        rf.push_back(side, cell(f, l), -1, fp[other]);
                    }
                }
                k += len;
            }
        }
    }
    res.pinned = pinned;
    res.sharp = sharp;
    res.wallIdx = wallIdx;
    res.mesh = assemble(std::move(pts), rf, base.nCells + int(res.wallFace.size()) * n, base.patches);
    return res;
}


// ---- diagnostics (PM_DIAG=1): where are the cells that fail after adding the layers?
static void layerDiag(const PolyMesh& base, const LayerResult& L, const Quality& q, const Config& cfg, const std::vector<int>& cadTag)
{
    const int nP = int(base.pts.size()), nI = base.nInternal(), nF = int(base.faces.size()), n = cfg.nLayers;
    std::vector<char> onB(nP, 0), isW(nP, 0);
    for (int f = nI; f < nF; ++f)
        for (int v : base.faces[f]) onB[v] = 1;
    for (int p = 0; p < nP; ++p) isW[p] = L.thick[p] > 0;
    // per wall point: depth of the first interior cell layer, thickness slope, concave corner
    std::vector<double> depth(nP, 1e300), slope(nP, 0);
    std::vector<char> concave(nP, 0);
    std::vector<Vec3> nrm(nP);
    std::vector<std::vector<int>> pf(nP);
    for (int f = nI; f < nF; ++f)
    {
        Vec3 C, S;
        faceGeom(base.pts, base.faces[f], C, S);
        for (int v : base.faces[f]) nrm[v] = nrm[v] + S, pf[v].push_back(f);
    }
    for (int f = 0; f < nF; ++f)
        for (size_t i = 0; i < base.faces[f].size(); ++i)
        {
            int a = base.faces[f][i], b = base.faces[f][(i + 1) % base.faces[f].size()];
            for (int k = 0; k < 2; ++k, std::swap(a, b))
            {
                if (isW[a] && !onB[b]) depth[a] = std::min(depth[a], dot(base.pts[b] - base.pts[a], -1.0 * unit(nrm[a])));
                if (isW[a] && isW[b])
                    slope[a] = std::max(slope[a], std::abs(L.thick[a] - L.thick[b]) / (mag(base.pts[a] - base.pts[b]) + 1e-300));
            }
        }
    for (int p = 0; p < nP; ++p)
        if (isW[p])
            for (int f1 : pf[p])
                for (int f2 : pf[p])
                {
                    Vec3 C1, S1, C2, S2;
                    faceGeom(base.pts, base.faces[f1], C1, S1);
                    faceGeom(base.pts, base.faces[f2], C2, S2);
                    if (dot(unit(S1), unit(S2)) < 0.94 && dot(C2 - C1, unit(S1) - unit(S2)) < -0.1 * mag(C2 - C1)) concave[p] = 1; // symmetric test
                }
    // classify every bad cell by its wall points
    auto ptsOf = [&](int c, std::vector<int>& w) {
        w.clear();
        if (c >= base.nCells)
            for (int v : base.faces[L.wallFace[(c - base.nCells) / n]]) w.push_back(v);
        return c >= base.nCells ? (c - base.nCells) % n : -1;
    };
    std::vector<std::vector<int>> cellPts(L.mesh.nCells);
    for (int f = 0; f < int(L.mesh.faces.size()); ++f)
        for (int c : {L.mesh.owner[f], f < L.mesh.nInternal() ? L.mesh.neigh[f] : -1})
            if (c >= 0 && c < base.nCells && q.bad[c])
                for (int v : L.mesh.faces[f])
                    if (v < nP && L.src[v] >= 0) cellPts[c].push_back(L.src[v]);
    int nLayerBad[8] = {0}, nBaseBad = 0, nBaseNoSrc = 0, nConc = 0, nSteep = 0, nThickRel = 0, nGapNear = 0, nTotal = 0;
    std::map<int, int> perTag;
    std::vector<double> rT, rS;
    std::vector<int> w;
    std::vector<char> badPt(nP, 0);
    for (int c = 0; c < L.mesh.nCells; ++c)
    {
        if (!q.bad[c]) continue;
        nTotal++;
        int lvl = ptsOf(c, w);
        if (lvl >= 0) nLayerBad[std::min(lvl, 7)]++;
        else
        {
            w = cellPts[c];
            std::sort(w.begin(), w.end());
            w.erase(std::unique(w.begin(), w.end()), w.end());
            nBaseBad++;
            if (w.empty()) nBaseNoSrc++;
        }
        bool cc = false;
        double tr = 0, sl = 0;
        for (int v : w)
        {
            badPt[v] = 1;
            cc = cc || concave[v];
            tr = std::max(tr, L.thick[v] / std::max(depth[v], 1e-12));
            sl = std::max(sl, slope[v]);
        }
        if (!w.empty())
        {
            nConc += cc, nSteep += sl > 0.3, nThickRel += tr > 1.0;
            rT.push_back(tr), rS.push_back(sl);
            perTag[cadTag[w[0]] >= 0 ? 0 : 0]++;
        }
    }
    auto pct = [](std::vector<double> v, double p) { if (v.empty()) return 0.0; std::sort(v.begin(), v.end()); return v[size_t(p * (v.size() - 1))]; };
    std::printf("  DIAG bad cells %d: layer cells by level", nTotal);
    for (int l = 0; l < n; ++l) std::printf(" %d", nLayerBad[l]);
    std::printf(", interior %d (outside layer zone %d)\n", nBaseBad, nBaseNoSrc);
    std::printf("  DIAG   at concave wall points %d, thickness slope > 0.3: %d, thickness > first cell depth: %d\n", nConc, nSteep, nThickRel);
    std::printf("  DIAG   bad cells: thickness/depth p10 %.2f p50 %.2f p90 %.2f; slope p50 %.3f p90 %.3f\n", pct(rT, .1), pct(rT, .5), pct(rT, .9), pct(rS, .5), pct(rS, .9));
    std::vector<double> aT, aS, aH;
    int nW = 0, nWc = 0, nBadPtConc = 0, nBadPt = 0;
    for (int p = 0; p < nP; ++p)
        if (isW[p])
        {
            nW++, nWc += concave[p];
            aT.push_back(L.thick[p] / std::max(depth[p], 1e-12)), aS.push_back(slope[p]), aH.push_back(L.thick[p] / L.hLoc[p]);
            if (badPt[p]) nBadPt++, nBadPtConc += concave[p];
        }
    std::printf("  DIAG all wall points %d (concave %d): thickness/depth p10 %.2f p50 %.2f p90 %.2f p99 %.2f; slope p50 %.3f p90 %.3f p99 %.3f; thickness/h p50 %.2f\n",
                nW, nWc, pct(aT, .1), pct(aT, .5), pct(aT, .9), pct(aT, .99), pct(aS, .5), pct(aS, .9), pct(aS, .99), pct(aH, .5));
    std::printf("  DIAG wall points touching bad cells %d (concave %d)\n", nBadPt, nBadPtConc);
    {
        // slope of the raw (unlimited) field, and where the final steep slopes are
        std::vector<double> slopeRaw(nP, 0);
        std::vector<char> nearGap(nP, 0);
        for (int f = nI; f < nF; ++f)
            for (size_t i = 0; i < base.faces[f].size(); ++i)
            {
                int a = base.faces[f][i], b = base.faces[f][(i + 1) % base.faces[f].size()];
                if (!isW[a] || !isW[b]) continue;
                double sr = std::abs(L.thickRaw[a] - L.thickRaw[b]) / (mag(base.pts[a] - base.pts[b]) + 1e-300);
                slopeRaw[a] = std::max(slopeRaw[a], sr), slopeRaw[b] = std::max(slopeRaw[b], sr);
                if (L.gapLim[a] || L.gapLim[b]) nearGap[a] = nearGap[b] = 1;
            }
        int sBad = 0, sBadRaw = 0, sBadGap = 0, sAll = 0, sAllRaw = 0, sAllGap = 0, gBad = 0, gAll = 0;
        for (int p = 0; p < nP; ++p)
            if (isW[p])
            {
                const bool st = slope[p] > 0.3;
                sAll += st, sAllRaw += st && slopeRaw[p] > 0.3, sAllGap += st && nearGap[p], gAll += L.gapLim[p];
                if (badPt[p]) sBad += st, sBadRaw += st && slopeRaw[p] > 0.3, sBadGap += st && nearGap[p], gBad += L.gapLim[p];
            }
        std::printf("  DIAG steep (>0.3) wall points: all %d (raw field already steep %d, next to gap-limited %d); touching bad cells %d (raw %d, gap %d)\n",
                    sAll, sAllRaw, sAllGap, sBad, sBadRaw, sBadGap);
        std::printf("  DIAG gap-limited wall points: all %d, touching bad cells %d\n", gAll, gBad);
        int c5g = 0, c5r = 0, c5gap = 0;
        for (int p = 0; p < nP; ++p)
            if (isW[p])
            {
                c5r += L.thick[p] < 0.95 * L.thickRaw[p];
                if (!L.thickGap.empty()) c5g += L.thick[p] < 0.95 * L.thickGap[p], c5gap += L.thickGap[p] < 0.95 * L.thickRaw[p];
            }
        std::printf("  DIAG wall points thinner by > 5%%: than the raw field %d, by the gap limit alone %d, by the gradient limit beyond it %d\n", c5r, c5gap, c5g);
    }
    // bad / invalid faces: layer side faces, layer caps, interior faces
    int fk[3][3] = {{0}}; // [kind: neg pyramid, nonortho, skew][where: layer-layer, layer top cap, interior]
    for (int f = 0; f < L.mesh.nInternal(); ++f)
    {
        const int b = q.badFace[f];
        if (!b) continue;
        const int o = L.mesh.owner[f], nb = L.mesh.neigh[f];
        const int where = (o >= base.nCells && nb >= base.nCells) ? 0 : (o >= base.nCells || nb >= base.nCells) ? 1 : 2;
        fk[b == 2 ? 0 : b == 1 ? 1 : 2][where]++;
    }
    {
        // interior bad cells: do their points take their motion from walls facing different ways?
        int opp = 0, corner = 0, same = 0, layerConc = 0, layerAll = 0;
        for (int c = 0; c < base.nCells; ++c)
        {
            if (!q.bad[c] || cellPts[c].empty()) continue;
            double mn = 1;
            for (int a : cellPts[c])
                for (int b : cellPts[c]) mn = std::min(mn, dot(unit(nrm[a]), unit(nrm[b])));
            if (mn < -0.3) opp++;
            else if (mn < 0.8) corner++;
            else same++;
        }
        for (int c = base.nCells; c < L.mesh.nCells; ++c)
            if (q.bad[c])
            {
                layerAll++;
                bool cc = false;
                for (int v : base.faces[L.wallFace[(c - base.nCells) / n]]) cc = cc || concave[v];
                layerConc += cc;
            }
        std::printf("  DIAG interior bad cells by the walls their points follow: facing walls %d, corner (> 37 deg) %d, one wall %d; layer bad cells at concave points %d of %d\n",
                    opp, corner, same, layerConc, layerAll);
    }
    std::printf("  DIAG bad internal faces (layer-layer / layer-interior / interior): neg.pyr %d %d %d, nonortho %d %d %d, skew %d %d %d\n",
                fk[0][0], fk[0][1], fk[0][2], fk[1][0], fk[1][1], fk[1][2], fk[2][0], fk[2][1], fk[2][2]);
    {
        // bad cells by the wall geometry they sit at (wall point categories spread by one wall face ring):
        // saddle (a concave and a convex edge meet), concave edge by angle, gap-limited, convex edge, other
        std::vector<double> concAng(nP, 0);
        std::vector<char> convex(nP, 0);
        for (int p = 0; p < nP; ++p)
            if (isW[p])
                for (int f1 : pf[p])
                    for (int f2 : pf[p])
                    {
                        Vec3 C1, S1, C2, S2;
                        faceGeom(base.pts, base.faces[f1], C1, S1);
                        faceGeom(base.pts, base.faces[f2], C2, S2);
                        const double c = dot(unit(S1), unit(S2)), s = dot(C2 - C1, unit(S1) - unit(S2));
                        if (c >= 0.94) continue;
                        if (s < -0.1 * mag(C2 - C1)) concAng[p] = std::max(concAng[p], std::acos(std::clamp(c, -1.0, 1.0)) * 180 / M_PI);
                        else if (s > 0.1 * mag(C2 - C1)) convex[p] = 1;
                    }
        std::vector<double> concN = concAng;
        std::vector<char> gapN(L.gapLim), convN(convex), mixN(nP, 0), mix(nP, 0);
        for (int p = 0; p < nP; ++p) mix[p] = concAng[p] > 0 && convex[p];
        for (int f = nI; f < nF; ++f)
        {
            double a = 0;
            bool gg = false, cv = false, mx = false;
            for (int v : base.faces[f]) a = std::max(a, concAng[v]), gg = gg || L.gapLim[v], cv = cv || convex[v], mx = mx || mix[v];
            for (int v : base.faces[f]) concN[v] = std::max(concN[v], a), gapN[v] |= gg, convN[v] |= cv, mixN[v] |= mx;
        }
        const char* names[8] = {"saddle", "concave<45", "concave45-75", "concave75-105", "concave>105", "gap", "convex", "other"};
        auto cat = [&](const std::vector<int>& w) {
            double a = 0;
            bool gg = false, cv = false, mx = false;
            for (int v : w) a = std::max(a, concN[v]), gg = gg || gapN[v], cv = cv || convN[v], mx = mx || mixN[v];
            if (mx) return 0;
            if (a > 0) return a < 45 ? 1 : a < 75 ? 2 : a < 105 ? 3 : 4;
            return gg ? 5 : cv ? 6 : 7;
        };
        int cl[8] = {0}, ci[8] = {0}, cw[8] = {0};
        std::vector<int> ww;
        for (int c = 0; c < L.mesh.nCells; ++c)
        {
            if (!q.bad[c]) continue;
            if (c >= base.nCells)
            {
                ww.assign(base.faces[L.wallFace[(c - base.nCells) / n]].begin(), base.faces[L.wallFace[(c - base.nCells) / n]].end());
                cl[cat(ww)]++;
            }
            else ci[cat(cellPts[c])]++;
        }
        int gOn = 0, gNext = 0, nMix = 0;
        for (int p = 0; p < nP; ++p)
            if (isW[p])
            {
                cw[cat({p})]++, nMix += mix[p];
                if (L.gapLim[p]) gOn += concAng[p] > 0, gNext += concN[p] > 0;
            }
        std::printf("  DIAG bad cells by wall category (layer / interior / wall points in category):");
        for (int k = 0; k < 8; ++k) std::printf(" %s %d/%d/%d", names[k], cl[k], ci[k], cw[k]);
        std::printf("\n  DIAG saddle points %d, convex points whose column is > 5 %% shorter (rounded wrap) %d; gap-limited points on a concave edge %d, within one face of it %d\n",
                    nMix, L.nConvexWrap, gOn, gNext);
    }
}

// =================================================================== writers

// Fast buffered binary-mode file writer (explicit "\n", identical bytes on every platform).
struct FastOut
{
    // Write errors (disk full, file locked, path missing) are thrown as std::runtime_error with the file name, the
    // system's reason (errno) and the bytes already written; main() reports them as "[STAGE] WRITE fail ..." and
    // exits with 1.  Nothing seeks: files above 2 / 4 GB are plain sequential fwrite calls (no 32-bit offsets).
    std::FILE* fp = nullptr;
    std::vector<char> buf;
    size_t n = 0;
    std::string name;
    unsigned long long written = 0; // bytes handed to the system so far
    explicit FastOut(const std::string& file, size_t cap = size_t(1) << 20) : buf(cap), name(file)
    {
        errno = 0;
        fp = std::fopen(file.c_str(), "wb");
        if (!fp) fail("cannot open for writing");
    }
    FastOut(const FastOut&) = delete;
    FastOut& operator=(const FastOut&) = delete;
    // never throws (a destructor runs during stack unwinding: a second exception would terminate the program)
    ~FastOut()
    {
        if (fp)
        {
            if (n) std::fwrite(buf.data(), 1, n, fp);
            std::fclose(fp);
        }
    }
    [[noreturn]] void fail(const char* what)
    {
        const int e = errno;
        char msg[160];
        std::snprintf(msg, sizeof msg, " (%llu bytes written to this file before the failure)", written);
        const std::string reason = e ? std::strerror(e) : "unknown reason (disk full?)";
        if (fp) std::fclose(fp), fp = nullptr; // the partial file stays; the run fails
        n = 0;
        throw std::runtime_error(std::string("write error: ") + what + " " + name + ": " + reason + msg);
    }
    void flush()
    {
        if (!n) return;
        errno = 0;
        const size_t w = std::fwrite(buf.data(), 1, n, fp);
        written += w;
        if (w != n) fail("cannot write");
        n = 0;
    }
    void close()
    {
        flush();
        errno = 0;
        if (std::fflush(fp) != 0) fail("cannot write");
        std::FILE* f = fp;
        fp = nullptr;
        if (std::fclose(f) != 0) fail("cannot close");
    }
    void bulk(const char* p, size_t k) // a large block straight to the file (after what is buffered): no second copy
    {
        if (!k) return;
        flush();
        errno = 0;
        const size_t w = std::fwrite(p, 1, k, fp);
        written += w;
        if (w != k) fail("cannot write");
    }
    char* room(size_t k) // k bytes guaranteed available (k <= 256 for numbers)
    {
        if (n + k > buf.size()) flush();
        return buf.data() + n;
    }
    void ch(char c) { *room(1) = c, ++n; }
    void str(const std::string& s)
    {
        for (size_t i = 0; i < s.size(); i += 4096)
        {
            const size_t k = std::min<size_t>(4096, s.size() - i);
            std::memcpy(room(k), s.data() + i, k);
            n += k;
        }
    }
    void str(const char* s) { str(std::string(s)); }
    void raw(const void* p, size_t k) // binary payload (bytes as in memory, little-endian hosts only)
    {
        const char* c = static_cast<const char*>(p);
        for (size_t i = 0; i < k; i += 4096)
        {
            const size_t m = std::min<size_t>(4096, k - i);
            std::memcpy(room(m), c + i, m);
            n += m;
        }
    }
    void integer(long long v, int base = 10)
    {
        char* p = room(32);
        n += size_t(std::to_chars(p, p + 32, v, base).ptr - p);
    }
    void real(double v) // same text as ostream << setprecision(15) (printf %.15g)
    {
        char* p = room(64);
        n += size_t(std::to_chars(p, p + 64, v, std::chars_format::general, 15).ptr - p);
    }
};

// Text of one chunk of a file, formatted by one thread (same member functions as FastOut for the text writers).
struct ChunkBuf
{
    std::vector<char> buf;
    size_t n = 0;
    char* room(size_t k)
    {
        if (n + k > buf.size()) buf.resize(std::max(buf.size() * 2, n + k + 4096));
        return buf.data() + n;
    }
    void ch(char c) { *room(1) = c, ++n; }
    void str(const std::string& s)
    {
        std::memcpy(room(s.size()), s.data(), s.size());
        n += s.size();
    }
    void str(const char* s) { str(std::string(s)); }
    void integer(long long v, int base = 10)
    {
        char* p = room(32);
        n += size_t(std::to_chars(p, p + 32, v, base).ptr - p);
    }
    void real(double v) // same text as FastOut::real
    {
        char* p = room(64);
        n += size_t(std::to_chars(p, p + 64, v, std::chars_format::general, 15).ptr - p);
    }
};

// Writes the text of the items [0, n) of a file section: fmt(sink, i0, i1) appends the text of the items i0 .. i1 - 1 to
// the sink (a FastOut or a ChunkBuf).  Large sections: chunks of items are formatted by all threads (dynamic schedule),
// a second thread writes the finished batch of chunks in order while the next batch is formatted.  The bytes are those
// of one serial fmt(os, 0, n): chunk boundaries fall between items, the order of the chunks is kept.
template <class Fmt>
static void writeChunked(FastOut& os, long long n, Fmt&& fmt, long long chunk = 16384)
{
    const int nT = ompThreadsFor(n, chunk);
    if (nT <= 1 || n <= 0)
    {
        fmt(os, 0LL, n);
        return;
    }
    const long long nChunks = (n + chunk - 1) / chunk, G = std::min<long long>(nChunks, 2LL * nT);
    const size_t nG = size_t(G);
    std::vector<ChunkBuf> cur(nG), prev(nG);
    long long prevCount = 0;
    std::future<void> wr;
    for (long long b0 = 0; b0 < nChunks; b0 += G)
    {
        const long long nb = std::min(G, nChunks - b0);
#pragma omp parallel for num_threads(nT) schedule(dynamic, 1)
        for (long long j = 0; j < nb; ++j)
        {
            ChunkBuf& cb = cur[size_t(j)];
            cb.n = 0;
            fmt(cb, (b0 + j) * chunk, std::min(n, (b0 + j + 1) * chunk));
        }
        if (wr.valid()) wr.get(); // the previous batch is on its way to the file (an error is rethrown here)
        cur.swap(prev), prevCount = nb;
        wr = std::async(std::launch::async, [&os, &prev, prevCount] {
            for (long long j = 0; j < prevCount; ++j) os.bulk(prev[size_t(j)].buf.data(), prev[size_t(j)].n);
        });
    }
    if (wr.valid()) wr.get();
}

// v33.3: label width of a binary polyMesh.  label=32 (the files of v27.1 - v33.2 byte for byte) while every label value
// and list size fits in a signed 32-bit int; label=64 for all polyMesh files of a mesh whose face-node entries (the
// faceCompactList offsets) exceed 2^31 - 1 (~80 million polyhedra).  The limit is that of label=32; the test hook
// PM_TEST_HOOKS=1 + PM_LABEL64_LIMIT=n lowers it (n = 0: every binary mesh is written with label=64), so that the
// 64-bit path is tested on small meshes.
static long long label64Limit()
{
    long long lim = INT32_MAX;
    if (std::getenv("PM_TEST_HOOKS"))
        if (const char* e = std::getenv("PM_LABEL64_LIMIT")) lim = std::max(0LL, std::atoll(e));
    return lim;
}
static const char* foamArch(bool label64) { return label64 ? "binary;\n    arch        \"LSB;label=64;scalar=64\";" : "binary;\n    arch        \"LSB;label=32;scalar=64\";"; }

static void foamHeader(FastOut& os, const std::string& cls, const std::string& obj, const std::string& note = "",
                       bool binary = false, bool label64 = false)
{
    // binary: the OpenFOAM header carries the architecture (endianness, label / scalar width); the payload is
    // "<size>\n(" + raw little-endian bytes + ")" per list, exactly what OpenFOAM's List<T> writes in binary
    os.str(std::string("FoamFile\n{\n    version     2.0;\n    format      ") + (binary ? foamArch(label64) : "ascii;") +
           "\n    class       " + cls + ";\n");
    if (!note.empty()) os.str("    note        \"" + note + "\";\n");
    os.str("    location    \"constant/polyMesh\";\n    object      " + obj + ";\n}\n\n");
}

// One contiguous binary OpenFOAM list: "<n>\n(" + raw bytes + ")\n", as UList<T>::writeList writes it in binary;
// an empty list is "0\n" without the parentheses (OpenFOAM writes no delimiters for size 0 and its reader, which reads
// the bytes only when the size is > 0, would otherwise leave "()" in the stream).
static void binListOpen(FastOut& os, long long n)
{
    os.integer(n), os.ch('\n');
    if (n > 0) os.ch('(');
}
static void binListClose(FastOut& os, long long n) { os.str(n > 0 ? ")\n" : ""); }

static void writeOpenFoam(const PolyMesh& pm, const std::vector<PeriodicLink>& links, const std::string& caseDir,
                          double scale, bool binary = false)
{
    ScopedTimer timer_("writeOpenFoam");
    namespace fs = std::filesystem;
    const fs::path dir = fs::path(caseDir) / "constant" / "polyMesh";
    fs::create_directories(dir);
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    std::ostringstream note;
    note << "nPoints:" << pm.pts.size() << " nCells:" << pm.nCells << " nFaces:" << nF << " nInternalFaces:" << nI;
    // face-node entries (51 M faces: ~280 M; 100 M polyhedra: ~2.7 G): 64-bit sum, decides the label width (v33.3)
    long long total = 0;
    for (size_t f = 0; f < pm.faces.size(); ++f) total += (long long)(pm.faces.faceSize(f));
    const bool label64 = binary && total > label64Limit();
    if (label64)
        std::printf("    binary polyMesh: %lld face-node entries > %lld: arch \"LSB;label=64;scalar=64\" (64-bit labels in every file)\n",
                    total, label64Limit());
    if (binary)
    {
        // binary polyMesh: little-endian, label = int32 (int64 with label64), scalar = double; faces as
        // faceCompactList (offsets + flat nodes)
        static_assert(sizeof(int) == 4 && sizeof(double) == 8 && sizeof(long long) == 8, "binary polyMesh needs 32/64-bit labels and 64-bit scalars");
        // a list of labels (int values) in the label width of the mesh, in blocks
        auto rawLabels = [&](FastOut& os, const int* v, size_t n) {
            if (!label64)
            {
                os.raw(v, n * 4); // size_t byte count: 51 M labels = 204 MB, beyond 2^31 for > 536 M
                return;
            }
            std::vector<long long> t(std::min<size_t>(n, 8192));
            for (size_t i = 0; i < n; i += t.size())
            {
                const size_t m = std::min(t.size(), n - i);
                for (size_t k = 0; k < m; ++k) t[k] = (long long)(v[i + k]);
                os.raw(t.data(), m * 8);
            }
        };
        {
            FastOut os((dir / "points").string());
            foamHeader(os, "vectorField", "points", "", true, label64);
            binListOpen(os, (long long)(pm.pts.size()));
            std::vector<double> t;
            t.reserve(3 * 4096);
            for (size_t i = 0; i < pm.pts.size(); ++i)
            {
                t.push_back(scale * pm.pts[i].x), t.push_back(scale * pm.pts[i].y), t.push_back(scale * pm.pts[i].z);
                if (t.size() >= 3 * 4096 || i + 1 == pm.pts.size()) os.raw(t.data(), t.size() * 8), t.clear();
            }
            binListClose(os, (long long)(pm.pts.size()));
            os.close();
        }
        {
            FastOut os((dir / "faces").string());
            foamHeader(os, "faceCompactList", "faces", "", true, label64);
            binListOpen(os, (long long)(nF) + 1);
            if (label64) // offsets: the 64-bit CSR starts as they are (the first is 0)
                os.raw(pm.faces.starts().data(), pm.faces.starts().size() * 8);
            else
            {
                std::vector<int> t;
                t.reserve(8192 + 64);
                long long acc = 0;
                t.push_back(0);
                for (const FaceView f : pm.faces)
                {
                    acc += (long long)(f.size()), t.push_back(int(acc));
                    if (t.size() >= 8192) os.raw(t.data(), t.size() * 4), t.clear();
                }
                os.raw(t.data(), t.size() * 4);
            }
            binListClose(os, (long long)(nF) + 1);
            os.ch('\n'), binListOpen(os, total);
            rawLabels(os, pm.faces.nodes().data(), pm.faces.nodes().size()); // the face vertices in face order
            binListClose(os, total);
            os.close();
        }
        auto labels = [&](const char* name, const std::vector<int>& v) {
            FastOut os((dir / name).string());
            foamHeader(os, "labelList", name, note.str(), true, label64);
            binListOpen(os, (long long)(v.size()));
            rawLabels(os, v.data(), v.size());
            binListClose(os, (long long)(v.size()));
            os.close();
        };
        labels("owner", pm.owner);
        labels("neighbour", pm.neigh);
    }
    else
    {
    {
        FastOut os((dir / "points").string());
        foamHeader(os, "vectorField", "points");
        os.integer((long long)(pm.pts.size())), os.str("\n(\n");
        writeChunked(os, (long long)(pm.pts.size()), [&](auto& o, long long i0, long long i1) {
            for (long long i = i0; i < i1; ++i)
            {
                const auto& p = pm.pts[size_t(i)];
                o.ch('('), o.real(scale * p.x), o.ch(' '), o.real(scale * p.y), o.ch(' '), o.real(scale * p.z);
                o.ch(')'), o.ch('\n');
            }
        });
        os.str(")\n");
        os.close();
    }
    {
        FastOut os((dir / "faces").string());
        foamHeader(os, "faceList", "faces");
        os.integer(nF), os.str("\n(\n");
        writeChunked(os, nF, [&](auto& o, long long i0, long long i1) {
            for (long long k = i0; k < i1; ++k)
            {
                const FaceView f = pm.faces[size_t(k)];
                o.integer((long long)(f.size())), o.ch('(');
                for (size_t i = 0; i < f.size(); ++i)
                {
                    if (i) o.ch(' ');
                    o.integer(f[i]);
                }
                o.ch(')'), o.ch('\n');
            }
        });
        os.str(")\n");
        os.close();
    }
    {
        FastOut os((dir / "owner").string());
        foamHeader(os, "labelList", "owner", note.str());
        os.integer(nF), os.str("\n(\n");
        writeChunked(os, (long long)(pm.owner.size()), [&](auto& o, long long i0, long long i1) {
            for (long long i = i0; i < i1; ++i) o.integer(pm.owner[size_t(i)]), o.ch('\n');
        }, 65536);
        os.str(")\n");
        os.close();
    }
    {
        FastOut os((dir / "neighbour").string());
        foamHeader(os, "labelList", "neighbour", note.str());
        os.integer(nI), os.str("\n(\n");
        writeChunked(os, (long long)(pm.neigh.size()), [&](auto& o, long long i0, long long i1) {
            for (long long i = i0; i < i1; ++i) o.integer(pm.neigh[size_t(i)]), o.ch('\n');
        }, 65536);
        os.str(")\n");
        os.close();
    }
    }
    {
        // boundary is tiny: keep the stream formatting
        std::ostringstream os;
        {
            std::ostringstream h;
            h << "FoamFile\n{\n    version     2.0;\n    format      " << (binary ? foamArch(label64) : "ascii;")
              << "\n    class       polyBoundaryMesh;\n"
                 "    location    \"constant/polyMesh\";\n    object      boundary;\n}\n\n";
            os << h.str();
        }
        int nPatches = 0;
        for (auto& p : pm.patches) nPatches += p.size > 0;
        os << std::setprecision(15) << nPatches << "\n(\n";
        for (auto& p : pm.patches)
        {
            if (!p.size) continue;
            std::string type = p.type == "inlet" || p.type == "outlet" ? "patch" : p.type;
            os << "    " << p.name << "\n    {\n        type            " << type << ";\n";
            if (type == "wall") os << "        inGroups        1(wall);\n";
            if (type == "cyclic")
            {
                const PeriodicDef& d = links[p.link].def;
                const double sgn = p.isMaster ? 1 : -1;
                os << "        inGroups        1(cyclic);\n        matchTolerance  0.0001;\n"
                   << "        neighbourPatch  " << pm.patches[p.partner].name << ";\n";
                if (d.rotational)
                    os << "        transform       rotational;\n        rotationAxis    (" << d.axis.x << ' ' << d.axis.y
                       << ' ' << d.axis.z << ");\n        rotationCentre  (" << scale * d.origin.x << ' '
                       << scale * d.origin.y << ' ' << scale * d.origin.z << ");\n";
                else
                    os << "        transform       translational;\n        separationVector (" << sgn * scale * d.shift.x
                       << ' ' << sgn * scale * d.shift.y << ' ' << sgn * scale * d.shift.z << ");\n";
            }
            os << "        nFaces          " << p.size << ";\n        startFace       " << p.start << ";\n    }\n";
        }
        os << ")\n";
        FastOut fo((dir / "boundary").string(), 1 << 16);
        fo.str(os.str());
        fo.close();
    }
}

// Fluent mesh, ASCII, polyhedral cells (element type 7), polygonal faces (type 5).
// Face nodes are ordered so that the right-hand normal points into cell c0.
// Counts and indices are hexadecimal, as the Fluent format requires (the "(45" zone lines use decimal ids).
// Cyclic patches become a periodic zone (bc type 12, zone type "periodic", the master side) and its shadow
// zone (bc type 8, zone type "shadow"), plus the periodic shadow face pair section (18): face i of the
// master patch <-> face i of the partner patch (guaranteed by matchPeriodicFaces).  Fluent stores neither
// the rotation axis nor the angle in this section; they are written as a (0 ...) comment only.
static void writeFluent(const PolyMesh& pm, const std::string& file, double scale,
                        const std::vector<PeriodicLink>* links = nullptr, bool binary = false)
{
    ScopedTimer timer_("writeFluent");
    FastOut os(file, size_t(1) << 20);
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    auto hx = [&](long long v) { os.integer(v, 16); };
    os.str("(0 \"polyMesher polyhedral mesh\")\n(2 3)\n");
    os.str("(10 (0 1 "), hx((long long)(pm.pts.size())), os.str(" 0 3))\n(12 (0 1 "), hx(pm.nCells);
    os.str(" 0 0))\n(13 (0 1 "), hx(nF), os.str(" 0 0))\n");
    // Binary (meshFormat binary): section ids 3010 (nodes, double) / 2013 (faces, int32) / 2018 (periodic pairs, int32);
    // "(<id> (<header>)(" + raw little-endian data + ")" + "End of Binary Section   <id>)" (Fluent UG appendix B.2).
    // Face records keep the polygon layout "nNodes n0 .. nk c0 c1" (int32 each).  Cell section (12 .. 7) has no body.
    static_assert(sizeof(int) == 4 && sizeof(double) == 8, "binary .msh needs 32-bit ints and 64-bit doubles");
    std::vector<int> bt;
    auto bflush = [&]() { os.raw(bt.data(), bt.size() * 4), bt.clear(); };
    auto bend = [&](const char* id) { bflush(), os.str(std::string(")\nEnd of Binary Section   ") + id + ")\n"); };
    if (binary)
    {
        os.str("(3010 (1 1 "), hx((long long)(pm.pts.size())), os.str(" 1 3)(");
        std::vector<double> t;
        t.reserve(3 * 4096);
        for (size_t i = 0; i < pm.pts.size(); ++i)
        {
            t.push_back(scale * pm.pts[i].x), t.push_back(scale * pm.pts[i].y), t.push_back(scale * pm.pts[i].z);
            if (t.size() >= 3 * 4096 || i + 1 == pm.pts.size()) os.raw(t.data(), t.size() * 8), t.clear();
        }
        os.str(")\nEnd of Binary Section   3010)\n(12 (2 1 "), hx(pm.nCells), os.str(" 1 7))\n");
    }
    else
    {
    os.str("(10 (1 1 "), hx((long long)(pm.pts.size())), os.str(" 1 3)(\n");
    writeChunked(os, (long long)(pm.pts.size()), [&](auto& o, long long i0, long long i1) {
        for (long long i = i0; i < i1; ++i)
        {
            const auto& p = pm.pts[size_t(i)];
            o.real(scale * p.x), o.ch(' '), o.real(scale * p.y), o.ch(' '), o.real(scale * p.z), o.ch('\n');
        }
    });
    os.str("))\n(12 (2 1 "), hx(pm.nCells), os.str(" 1 7))\n");
    }
    auto writeFaceAscii = [&](auto& o, int f) {
        const auto& v = pm.faces[f];
        auto h = [&](long long x) { o.integer(x, 16); };
        h((long long)(v.size()));
        if (f < nI)
        {
            for (int p : v) o.ch(' '), h(p + 1);
            o.ch(' '), h(pm.neigh[f] + 1), o.ch(' '), h(pm.owner[f] + 1), o.ch('\n');
        }
        else
        {
            for (auto it = v.rbegin(); it != v.rend(); ++it) o.ch(' '), h(*it + 1);
            o.ch(' '), h(pm.owner[f] + 1), o.str(" 0\n");
        }
    };
    auto writeFace = [&](int f) {
        const auto& v = pm.faces[f];
        if (binary)
        {
            bt.push_back(int(v.size()));
            if (f < nI)
            {
                for (int p : v) bt.push_back(p + 1);
                bt.push_back(pm.neigh[f] + 1), bt.push_back(pm.owner[f] + 1);
            }
            else
            {
                for (auto it = v.rbegin(); it != v.rend(); ++it) bt.push_back(*it + 1);
                bt.push_back(pm.owner[f] + 1), bt.push_back(0);
            }
            if (bt.size() >= 8192) bflush();
            return;
        }
        writeFaceAscii(os, f);
    };
    // ASCII face record (hexadecimal), into any sink: the sections below are formatted in chunks (writeChunked)
    auto faceRange = [&](long long first, long long count) {
        writeChunked(os, count, [&](auto& o, long long i0, long long i1) {
            for (long long i = i0; i < i1; ++i) writeFaceAscii(o, int(first + i));
        });
    };
    os.str(binary ? "(2013 (3 1 " : "(13 (3 1 "), hx(nI), os.str(binary ? " 2 5)(" : " 2 5)(\n");
    if (binary)
        for (int f = 0; f < nI; ++f) writeFace(f);
    else faceRange(0, nI);
    if (binary) bend("2013");
    else os.str("))\n");
    std::ostringstream zones;
    zones << "(45 (2 fluid fluid)())\n(45 (3 interior interior-fluid)())\n";
    int zone = 4;
    std::map<int, int> pzone; // periodic/shadow patch index -> zone id
    for (auto& p : pm.patches)
    {
        if (!p.size) continue;
        int bc = 3;
        std::string zt = "wall";
        if (p.type == "inlet") bc = 10, zt = "velocity-inlet";
        else if (p.type == "outlet") bc = 5, zt = "pressure-outlet";
        else if (p.type == "symmetry") bc = 7, zt = "symmetry";
        else if (p.type == "patch") bc = 4, zt = "pressure-inlet";
        else if (p.type == "cyclic" && p.partner >= 0 && pm.patches[p.partner].size == p.size)
            bc = p.isMaster ? 12 : 8, zt = p.isMaster ? "periodic" : "shadow";
        if (bc == 12 || bc == 8) pzone[&p - pm.patches.data()] = zone;
        os.str(binary ? "(2013 (" : "(13 ("), hx(zone), os.ch(' '), hx(p.start + 1), os.ch(' '), hx(p.start + p.size), os.ch(' '), hx(bc);
        os.str(binary ? " 5)(" : " 5)(\n");
        if (binary)
            for (int f = p.start; f < p.start + p.size; ++f) writeFace(f);
        else faceRange(p.start, p.size);
        if (binary) bend("2013");
        else os.str("))\n");
        zones << "(45 (" << std::dec << zone << ' ' << zt << ' ' << p.name << ")())\n";
        ++zone;
    }
    for (auto& [ia, za] : pzone) // one section (18) per periodic (master) patch
    {
        const Patch& A = pm.patches[ia];
        if (!A.isMaster) continue;
        const int ib = A.partner, zb = pzone.at(ib);
        if (links && A.link >= 0 && A.link < int(links->size()))
        {
            const PeriodicDef& d = (*links)[A.link].def;
            std::ostringstream c;
            // comment text restricted to letters, digits, space and . : - so that simple Fluent readers (e.g. the
            // OpenFOAM fluent3DMeshToFoam lexer) accept it
            c << std::setprecision(10) << "periodic pair: zone " << za << ' ' << A.name << " periodic and zone " << zb << ' '
              << pm.patches[ib].name << " shadow ";
            if (d.rotational)
                c << "rotational axis " << d.axis.x << ' ' << d.axis.y << ' ' << d.axis.z << " origin " << scale * d.origin.x
                  << ' ' << scale * d.origin.y << ' ' << scale * d.origin.z << " m angle " << d.angleDeg
                  << " deg from periodic to shadow";
            else
                c << "translational shift from periodic to shadow " << scale * d.shift.x << ' ' << scale * d.shift.y << ' '
                  << scale * d.shift.z << " m";
            os.str("(0 \"" + c.str() + "\")\n");
        }
        os.str(binary ? "(2018 (1 " : "(18 (1 "), hx(A.size), os.ch(' '), hx(za), os.ch(' '), hx(zb), os.str(binary ? ")(" : ")(\n");
        for (int i = 0; i < A.size; ++i)
        {
            if (binary)
            {
                bt.push_back(A.start + i + 1), bt.push_back(pm.patches[ib].start + i + 1);
                if (bt.size() >= 8192) bflush();
            }
            else hx(A.start + i + 1), os.ch(' '), hx(pm.patches[ib].start + i + 1), os.ch('\n');
        }
        if (binary) bend("2018");
        else os.str("))\n");
    }
    os.str(zones.str());
    os.close();
}

// ============================================================== gmsh driver

#include "pm_projcache.hpp" // (v33.5) cache of the CAD closest-point projections

struct CadFace
{
    int tag, patch = -1;
    double area;
    Vec3 com;
    std::string type, name;
};

static void reportSliverFaces(const std::vector<CadFace>& faces, double minSize, double ratio = 0.01);
static void reportSurfaceIntersections();

static std::vector<CadFace> cadFaces()
{
    std::vector<CadFace> faces;
    pm::kern::vectorpair ents;
    pm::kern::geom().getEntities(ents, 2);
    for (auto& [dim, tag] : ents)
    {
        CadFace f;
        f.tag = tag;
        pm::kern::geom().getMass(2, tag, f.area);
        pm::kern::geom().getCenterOfMass(2, tag, f.com.x, f.com.y, f.com.z);
        pm::kern::geom().getType(2, tag, f.type);
        pm::kern::geom().getEntityName(2, tag, f.name);
        faces.push_back(f);
    }
    return faces;
}

static bool closestPointGmsh(int dim, int tag, Vec3& p)
{
    try
    {
        std::vector<double> out, par;
        pm::kern::geom().getClosestPoint(dim, tag, {p.x, p.y, p.z}, out, par);
        if (out.size() != 3 || !std::isfinite(out[0] + out[1] + out[2])) return false;
        p = {out[0], out[1], out[2]};
        return true;
    }
    catch (...)
    {
        return false;
    }
}
// (v33.5) exact memo in front of Gmsh (pm_projcache.hpp): a hit returns what Gmsh returned for the same query
static bool closestPoint(int dim, int tag, Vec3& p)
{
    ScopedTimer timer_("  CAD closestPoint (in dual)");
    bool ok = false;
    if (pmpc::find(dim, tag, p.x, p.y, p.z, ok)) return ok;
    const Vec3 q = p;
    ok = closestPointGmsh(dim, tag, p);
    pmpc::put(dim, tag, q.x, q.y, q.z, ok, p.x, p.y, p.z);
    return ok;
}

// current Gmsh surface triangulation as legacy VTK polydata (cell data: CAD face tag, patch id)
static void writeSurfaceVtk(const std::string& file, const std::vector<CadFace>& faces, size_t* nTris = nullptr)
{
    std::vector<std::size_t> nodeTags, et, en;
    std::vector<double> coord, par;
    pm::kern::store().getNodes(nodeTags, coord, par, -1, -1, false, false);
    std::unordered_map<std::size_t, int> id;
    for (size_t i = 0; i < nodeTags.size(); ++i) id[nodeTags[i]] = int(i);
    std::vector<std::array<int, 5>> tris;
    for (auto& f : faces)
    {
        et.clear(), en.clear();
        pm::kern::store().getElementsByType(2, et, en, f.tag);
        for (size_t i = 0; i < en.size(); i += 3)
            tris.push_back({id.at(en[i]), id.at(en[i + 1]), id.at(en[i + 2]), f.tag, f.patch});
    }
    std::ofstream os(file);
    if (!os) throw std::runtime_error("cannot write " + file);
    os << "# vtk DataFile Version 3.0\npolyMesher surface\nASCII\nDATASET POLYDATA\nPOINTS " << nodeTags.size()
       << " double\n" << std::setprecision(12);
    for (size_t i = 0; i < nodeTags.size(); ++i) os << coord[3 * i] << ' ' << coord[3 * i + 1] << ' ' << coord[3 * i + 2] << '\n';
    os << "POLYGONS " << tris.size() << ' ' << 4 * tris.size() << '\n';
    for (auto& t : tris) os << "3 " << t[0] << ' ' << t[1] << ' ' << t[2] << '\n';
    os << "CELL_DATA " << tris.size() << "\nSCALARS face int 1\nLOOKUP_TABLE default\n";
    for (auto& t : tris) os << t[3] << '\n';
    os << "SCALARS patch int 1\nLOOKUP_TABLE default\n";
    for (auto& t : tris) os << t[4] << '\n';
    os.flush();
    if (!os) // disk full / file locked: reported like the mesh writers (FastOut)
    {
        const int e = errno;
        throw std::runtime_error("write error: cannot write " + file + ": " + (e ? std::strerror(e) : "unknown reason (disk full?)"));
    }
    if (nTris) *nTris = tris.size();
}

// Match CAD faces to identities known from another source (SpaceClaim face monikers of an .scdoc):
// a face is identified by its surface type and by exact samples of its analytic boundary curves.
// Every boundary curve of the CAD face must be covered and the match must be unique; neither the
// face order nor centroids are used.  File: tolerance, then per face "moniker kind n" + n points.
static void matchFaces(const std::string& idFile)
{
    std::ifstream in(idFile);
    if (!in) throw std::runtime_error("cannot open " + idFile);
    struct Src
    {
        std::string moniker, kind;
        std::vector<double> xyz;
    };
    double tol = 0;
    in >> tol;
    std::vector<Src> src;
    for (Src s; in >> s.moniker >> s.kind;)
    {
        size_t n = 0;
        in >> n;
        s.xyz.resize(3 * n);
        for (auto& v : s.xyz) in >> v;
        src.push_back(s);
    }
    pm::kern::vectorpair targets;
    pm::kern::geom().getEntities(targets, 2);
    if (src.size() != targets.size())
    {
        std::printf("MATCHERROR the CAD has %zu faces, the name source %zu\n", targets.size(), src.size());
        return;
    }
    double x0, y0, z0, x1, y1, z1;
    pm::kern::geom().getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
    const double pad = std::max(0.01 * mag(Vec3{x1 - x0, y1 - y0, z1 - z0}), tol); // broad phase only
    struct Cand
    {
        int tag;
        std::string kind;
        double box[6];
        std::vector<int> curves;
    };
    std::vector<Cand> cands;
    for (auto& [d, tag] : targets)
    {
        Cand c;
        c.tag = tag;
        std::string type;
        pm::kern::geom().getType(2, tag, type);
        for (char ch : type)
            if (std::isalpha(static_cast<unsigned char>(ch))) c.kind += char(std::tolower(static_cast<unsigned char>(ch)));
        pm::kern::geom().getBoundingBox(2, tag, c.box[0], c.box[1], c.box[2], c.box[3], c.box[4], c.box[5]);
        pm::kern::vectorpair bnd;
        pm::kern::geom().getBoundary({{2, tag}}, bnd, true, false, false); // combined: periodic seams cancel out
        std::set<int> cs;
        for (auto& [bd, bt] : bnd) cs.insert(std::abs(bt));
        c.curves.assign(cs.begin(), cs.end());
        cands.push_back(c);
    }
    std::map<int, std::string> mapping;
    for (auto& s : src)
    {
        const size_t n = s.xyz.size() / 3;
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (size_t i = 0; i < n; ++i)
            for (int k = 0; k < 3; ++k) lo[k] = std::min(lo[k], s.xyz[3 * i + k]), hi[k] = std::max(hi[k], s.xyz[3 * i + k]);
        std::vector<int> found;
        for (auto& c : cands)
        {
            if (c.kind != s.kind && c.kind != "unknown" && c.kind != "bsplinesurface") continue;
            bool inBox = true;
            for (int k = 0; k < 3; ++k) inBox = inBox && lo[k] >= c.box[k] - pad && hi[k] <= c.box[3 + k] + pad;
            if (!inBox) continue;
            std::vector<double> dist(n, 1e300);
            bool covered = true;
            for (int curve : c.curves)
            {
                std::vector<double> xyz, par, lower, upper, proj;
                pm::kern::geom().getClosestPoint(1, curve, s.xyz, xyz, par);
                pm::kern::geom().getParametrization(1, curve, xyz, par); // not all builds fill it above
                pm::kern::geom().getParametrizationBounds(1, curve, lower, upper);
                for (auto& t : par) t = std::max(lower[0], std::min(upper[0], t)); // the edge trim, not the infinite curve
                pm::kern::geom().getValue(1, curve, par, proj);
                int near = 0;
                for (size_t i = 0; i < n; ++i)
                {
                    const double dcur = mag(Vec3{proj[3 * i] - s.xyz[3 * i], proj[3 * i + 1] - s.xyz[3 * i + 1], proj[3 * i + 2] - s.xyz[3 * i + 2]});
                    dist[i] = std::min(dist[i], dcur);
                    near += dcur <= tol;
                }
                if (near < 3) covered = false; // e.g. a neighbour that holds one source loop as a hole
            }
            if (covered && *std::max_element(dist.begin(), dist.end()) <= tol) found.push_back(c.tag);
        }
        if (found.size() != 1 || mapping.count(found[0]))
        {
            std::printf("MATCHERROR face %s: no unique boundary match (%zu candidates)\n", s.moniker.c_str(), found.size());
            return;
        }
        mapping[found[0]] = s.moniker;
    }
    for (auto& [tag, moniker] : mapping) std::printf("MATCH %d %s\n", tag, moniker.c_str());
}

// (v33.9) solid names.  A volume named BOI... (BOI, then end, '_', '-' or space; any case) is a body of influence by
// naming convention: the GUI and Workbench give it as 'boiBody volume <id> <size>'; the mesher itself only warns.
static bool isBoiSolidName(const std::string& n)
{
    if (n.size() < 3) return false;
    for (int k = 0; k < 3; ++k)
        if (std::toupper(static_cast<unsigned char>(n[k])) != "BOI"[k]) return false;
    return n.size() == 3 || n[3] == '_' || n[3] == '-' || n[3] == ' ';
}

static bool isStepFile(const std::string& file)
{
    std::string ext = std::filesystem::path(file).extension().string();
    std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char c) { return char(std::tolower(c)); });
    return ext == ".step" || ext == ".stp";
}

// names of the solid items of a STEP file (MANIFOLD_SOLID_BREP / BREP_WITH_VOIDS), in file order; text scan, no CAD kernel
static std::vector<std::string> stepSolidNamesText(const std::string& file)
{
    std::vector<std::string> names;
    std::ifstream is(std::filesystem::u8path(file), std::ios::binary);
    if (!is) return names;
    const std::string t((std::istreambuf_iterator<char>(is)), std::istreambuf_iterator<char>());
    std::vector<std::pair<size_t, std::string>> hits;
    for (const std::string key : {"MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS"})
        for (size_t at = t.find(key); at != std::string::npos; at = t.find(key, at + key.size()))
        {
            size_t q = at + key.size();
            while (q < t.size() && std::isspace(static_cast<unsigned char>(t[q]))) ++q;
            if (q >= t.size() || t[q] != '(') continue; // a longer keyword / a reference in another entity
            ++q;
            while (q < t.size() && std::isspace(static_cast<unsigned char>(t[q]))) ++q;
            std::string n;
            if (q < t.size() && t[q] == '\'')
                for (++q; q < t.size(); ++q)
                {
                    if (t[q] == '\'' && q + 1 < t.size() && t[q + 1] == '\'') { n += '\'', ++q; continue; }
                    if (t[q] == '\'') break;
                    if (t[q] != '\r' && t[q] != '\n') n += t[q];
                }
            hits.push_back({at, n});
        }
    std::sort(hits.begin(), hits.end());
    for (auto& h : hits) names.push_back(h.second);
    return names;
}

// volume tag -> solid name ("" when unknown).  With OCCT (PM_OCCT): the solids of a separate XCAF read, matched to the
// volumes of the model by volume and centre of mass (any kernel, assemblies too).  Without OCCT: the solid items of the
// STEP text in file order, only when their number equals the number of volumes.  Read-only: the model is not changed.
static std::map<int, std::string> volumeNames(const std::string& file, const pm::kern::vectorpair& vols)
{
    std::map<int, std::string> out;
    if (vols.size() < 2 || !isStepFile(file)) return out; // one solid: never a BOI, no second STEP read
#ifdef PM_OCCT
    {
        const std::vector<pm::mimesh::StepSolid> sol = pm::mimesh::stepSolids(file);
        double x0, y0, z0, x1, y1, z1;
        pm::kern::geom().getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
        const double diag = std::max(mag(Vec3{x1 - x0, y1 - y0, z1 - z0}), 1e-300);
        std::vector<char> used(sol.size(), 0);
        for (auto& [d, tag] : vols)
        {
            double m = 0, cx = 0, cy = 0, cz = 0;
            pm::kern::geom().getMass(3, tag, m);
            pm::kern::geom().getCenterOfMass(3, tag, cx, cy, cz);
            int best = -1;
            double bestErr = 0;
            for (size_t i = 0; i < sol.size(); ++i)
            {
                if (used[i]) continue;
                const double dv = std::abs(sol[i].volume - m) / std::max({std::abs(m), std::abs(sol[i].volume), 1e-300});
                const double dc = mag(Vec3{sol[i].cx - cx, sol[i].cy - cy, sol[i].cz - cz}) / diag;
                if (dv > 1e-4 || dc > 1e-5) continue;
                const double err = dv + dc;
                if (best < 0 || err < bestErr) best = int(i), bestErr = err;
            }
            if (best >= 0) used[best] = 1, out[tag] = sol[best].name;
        }
        if (!sol.empty()) return out;
    }
#endif
    const std::vector<std::string> names = stepSolidNamesText(file);
    if (names.size() == vols.size())
        for (size_t i = 0; i < vols.size(); ++i) out[vols[i].second] = names[i];
    return out;
}

// machine-readable face -> volume table: "FACEVOL <face> <volume> [<volume> ...]" for every face bounding a volume
// (two volumes: a face shared by fragmented solids); lets the GUI tell fluid faces from 'boiBody volume' faces
static void printFaceVolumes(const std::vector<CadFace>& faces)
{
    for (auto& f : faces)
    {
        std::vector<int> up, down;
        pm::kern::geom().getAdjacencies(2, f.tag, up, down);
        if (up.empty()) continue;
        std::sort(up.begin(), up.end());
        std::printf("FACEVOL %d", f.tag);
        for (int v : up) std::printf(" %d", v);
        std::printf("\n");
    }
}

// display tessellation of the CAD + machine-readable face table (used by the GUI)

// Display model of the CAD (cad.vtk) from OpenCASCADE's own triangulation (BRepMesh, as CAD programs draw it):
// angular / relative linear deflection instead of a mesh-size field, so thin leading edges and fillets stay
// smooth even when the far-field box sets the model size.  Vertices are merged per face and carry area-weighted
// point normals (smooth shading inside a face, crisp edges between faces).  Display only: meshing never reads it.
// Returns false (the caller falls back to the Gmsh surface mesh) when OCC gives no triangles for some face.
static bool writeCadVtkOcc(const std::string& out, const std::vector<CadFace>& faces)
{
    const std::string stl = out + ".occ.stl";
    pm::kern::session().setOptionNumber("Mesh.StlAngularDeflection", 0.2);   // ~11 degrees between neighbouring facets
    pm::kern::session().setOptionNumber("Mesh.StlLinearDeflection", 0.001);  // relative to the edge / face size
    pm::kern::session().setOptionNumber("Mesh.StlLinearDeflectionRelative", 1);
    pm::kern::session().setOptionNumber("Mesh.StlOneSolidPerSurface", 1);
    pm::kern::session().setOptionNumber("Mesh.Binary", 0);
    pm::kern::session().write(stl);
    std::ifstream is(stl);
    if (!is) return false;
    struct Key { double x, y, z; bool operator==(const Key& o) const { return x == o.x && y == o.y && z == o.z; } };
    struct KH { size_t operator()(const Key& k) const { std::hash<double> h; return h(k.x) * 1000003u ^ h(k.y) * 10007u ^ h(k.z); } };
    std::vector<Vec3> P, N;
    std::vector<std::array<int, 4>> T; // a, b, c, face tag
    std::unordered_map<Key, int, KH> idx;
    std::set<int> seen;
    int tag = -1, k = 0, tri[3];
    std::string line;
    while (std::getline(is, line))
    {
        const auto a = line.find_first_not_of(" \t");
        if (a == std::string::npos) continue;
        if (line.compare(a, 6, "solid ") == 0)
        {
            const auto sp = line.find_last_of(' ');
            tag = std::atoi(line.c_str() + sp + 1), idx.clear(), seen.insert(tag);
        }
        else if (line.compare(a, 7, "vertex ") == 0 && tag > 0)
        {
            Key q{};
            if (std::sscanf(line.c_str() + a + 7, "%lf %lf %lf", &q.x, &q.y, &q.z) != 3) return false;
            auto it = idx.find(q);
            if (it == idx.end()) it = idx.emplace(q, int(P.size())).first, P.push_back({q.x, q.y, q.z}), N.push_back({0, 0, 0});
            tri[k++] = it->second;
            if (k == 3)
            {
                k = 0;
                if (tri[0] != tri[1] && tri[1] != tri[2] && tri[0] != tri[2])
                {
                    T.push_back({tri[0], tri[1], tri[2], tag});
                    const Vec3 n = cross(P[tri[1]] - P[tri[0]], P[tri[2]] - P[tri[0]]); // |n| = 2 area: area weights
                    for (int v : tri) N[v] = N[v] + n;
                }
            }
        }
    }
    is.close();
    std::remove(stl.c_str());
    for (auto& f : faces)
        if (!seen.count(f.tag)) return false;
    if (T.empty()) return false;
    std::unordered_map<int, int> patchOf;
    for (auto& f : faces) patchOf[f.tag] = f.patch;
    std::ofstream os(out);
    if (!os) throw std::runtime_error("cannot write " + out);
    os << "# vtk DataFile Version 3.0\npolyMesher CAD (OCC triangulation)\nASCII\nDATASET POLYDATA\nPOINTS " << P.size()
       << " double\n" << std::setprecision(12);
    for (auto& p : P) os << p.x << ' ' << p.y << ' ' << p.z << '\n';
    os << "POLYGONS " << T.size() << ' ' << 4 * T.size() << '\n';
    for (auto& t : T) os << "3 " << t[0] << ' ' << t[1] << ' ' << t[2] << '\n';
    os << "CELL_DATA " << T.size() << "\nSCALARS face int 1\nLOOKUP_TABLE default\n";
    for (auto& t : T) os << t[3] << '\n';
    os << "SCALARS patch int 1\nLOOKUP_TABLE default\n";
    for (auto& t : T) os << patchOf[t[3]] << '\n';
    os << "POINT_DATA " << P.size() << "\nNORMALS Normals float\n" << std::setprecision(6);
    for (auto& n : N)
    {
        const double l = mag(n);
        const Vec3 u = l > 0 ? (1.0 / l) * n : Vec3{0, 0, 1};
        os << u.x << ' ' << u.y << ' ' << u.z << '\n';
    }
    os.flush();
    if (!os) throw std::runtime_error("write error: cannot write " + out);
    std::printf("CADVIEW occ %zu triangles\n", T.size());
    return true;
}

static void tessellate(const std::string& file, const std::string& out, const std::string& idFile = "")
{
    pm::kern::vectorpair imp;
    pm::kern::geom().importShapes(file, imp);
    pm::kern::geom().synchronize();
    double x0, y0, z0, x1, y1, z1;
    pm::kern::geom().getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
    std::printf("BBOX %.10g %.10g %.10g %.10g %.10g %.10g\n", x0, y0, z0, x1, y1, z1);
    pm::kern::vectorpair vols;
    pm::kern::geom().getEntities(vols, 3);
    const std::map<int, std::string> vname = volumeNames(file, vols); // (v33.9) "VOLUME <id> <V> name <solid name>"
    for (auto& [d, t] : vols)
    {
        double m;
        pm::kern::geom().getMass(3, t, m);
        auto it = vname.find(t);
        if (it != vname.end() && !it->second.empty()) std::printf("VOLUME %d %.10g name %s\n", t, m, it->second.c_str());
        else std::printf("VOLUME %d %.10g\n", t, m);
    }
    std::vector<CadFace> faces = cadFaces();
    for (auto& f : faces)
    {
        std::string type = f.type; // one token: "Surface of Revolution" -> "Surface_of_Revolution"
        std::replace(type.begin(), type.end(), ' ', '_');
        std::printf("FACE %d %s %.10g %.10g %.10g %.10g %s\n", f.tag, type.c_str(), f.area, f.com.x, f.com.y, f.com.z,
                    f.name.c_str());
    }
    printFaceVolumes(faces);
    {
        double bx0, by0, bz0, bx1, by1, bz1; // the GUI's default minSize: longest bounding-box edge / 1024
        pm::kern::geom().getBoundingBox(-1, -1, bx0, by0, bz0, bx1, by1, bz1);
        reportSliverFaces(faces, std::max({bx1 - bx0, by1 - by0, bz1 - bz0}) / 1024);
    }
    if (!idFile.empty())
    {
        pm::kern::session().setOptionNumber("General.Verbosity", 0); // projections onto non-matching curves warn a lot
        matchFaces(idFile);
        pm::kern::session().setOptionNumber("General.Verbosity", 2);
    }
    bool occView = false;
    try { occView = writeCadVtkOcc(out, faces); } catch (const std::exception& e) { std::printf("CADVIEW occ failed: %s\n", e.what()); }
    if (occView)
    {
        std::printf("RESULT: geometry imported, %zu faces, %zu solids\n", faces.size(), vols.size());
        return;
    }
    std::printf("CADVIEW gmsh (fallback)\n");
    const double diag = mag(Vec3{x1 - x0, y1 - y0, z1 - z0});
    pm::kern::session().setOptionNumber("Mesh.MeshSizeMax", diag / 30);
    pm::kern::session().setOptionNumber("Mesh.MeshSizeMin", diag / 800);
    pm::kern::session().setOptionNumber("Mesh.MeshSizeFromCurvature", 40);
    pm::kern::session().setOptionNumber("Mesh.Algorithm", 1);
    pm::kern::mesher().generate(2);
    writeSurfaceVtk(out, faces);
    std::printf("RESULT: geometry imported, %zu faces, %zu solids\n", faces.size(), vols.size());
}


// ---- diagnostics of thin CAD strips and of a self-intersecting surface mesh (report only: the mesh is not changed)
// A sliver face: width w = 2 A / P (A area, P perimeter) far below minSize while it is longer than minSize.  The
// surface mesher cannot resolve it: its two long curves lie closer than one triangle, the triangles of the faces on
// both sides can cross each other and the tet mesher then stops with a "PLC Error" (CRM wing / pylon strip, v30).
static void reportSliverFaces(const std::vector<CadFace>& faces, double minSize, double ratio)
{
    long n = 0;
    for (auto& f : faces)
    try
    {
        pm::kern::vectorpair bnd;
        pm::kern::geom().getBoundary({{2, f.tag}}, bnd, false, false, false);
        double P = 0;
        std::vector<int> nb;
        for (auto& [d, c] : bnd)
        {
            double l = 0;
            try { pm::kern::geom().getMass(1, std::abs(c), l); } catch (...) { l = 0; }
            P += l;
            std::vector<int> up, down;
            pm::kern::geom().getAdjacencies(1, std::abs(c), up, down);
            for (int g : up)
                if (g != f.tag && std::find(nb.begin(), nb.end(), g) == nb.end()) nb.push_back(g);
        }
        if (!(P > 0)) continue;
        const double w = 2 * f.area / P, len = 0.5 * P;
        if (w >= ratio * minSize || len <= minSize) continue;
        if (n++ == 0)
            std::printf("UYARI: CAD'de dar serit yuz(ler) var (genislik 2A/P < %g x minSize, boyu minSize'dan uzun): yuzey agi bunlari "
                        "cozemez; iki yanindaki yuzlerin ucgenleri kesisebilir (tet asamasinda 'PLC Error'). CAD'de komsu yuzle birlestirin.\n", ratio);
        std::printf("    serit_yuz %d: genislik ~%.4g, boy ~%.4g, alan %.4g, komsu yuzler", f.tag, w, len, f.area);
        for (int g : nb) std::printf(" %d", g);
        std::printf(", merkez (%.6g, %.6g, %.6g)\n", f.com.x, f.com.y, f.com.z);
    }
    catch (...) {} // a face whose boundary cannot be queried is simply not reported
    if (n) std::printf("[CAD] serit_yuz sayisi=%ld (yalniz rapor; ag degismez)\n", n);
}

// Edges of the current 2D Gmsh mesh that pierce a triangle not sharing a node with them.  Called only after the tet
// mesher failed: names the CAD faces and the place instead of the mesher's bare "PLC Error".
static void reportSurfaceIntersections()
{
    std::vector<std::size_t> nt;
    std::vector<double> xyz, par;
    pm::kern::store().getNodes(nt, xyz, par, -1, -1, true, false);
    std::unordered_map<std::size_t, int> id;
    std::vector<Vec3> X(nt.size());
    for (size_t i = 0; i < nt.size(); ++i) id[nt[i]] = int(i), X[i] = {xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]};
    std::vector<std::array<int, 3>> T;
    std::vector<int> F;
    pm::kern::vectorpair ents;
    pm::kern::geom().getEntities(ents, 2);
    for (auto& [d, tag] : ents)
    {
        std::vector<int> et;
        std::vector<std::vector<std::size_t>> etag, en;
        pm::kern::store().getElements(et, etag, en, 2, tag);
        for (size_t k = 0; k < et.size(); ++k)
        {
            if (et[k] != 2) continue;
            for (size_t i = 0; i + 2 < en[k].size(); i += 3)
            {
                auto a = id.find(en[k][i]), b = id.find(en[k][i + 1]), c = id.find(en[k][i + 2]);
                if (a == id.end() || b == id.end() || c == id.end()) continue;
                T.push_back({a->second, b->second, c->second}), F.push_back(tag);
            }
        }
    }
    if (T.empty()) return;
    // uniform grid of the triangle boxes (cell = median edge length); triangles spanning many cells go to a short list
    std::vector<double> el;
    for (auto& t : T) el.push_back(mag(X[t[1]] - X[t[0]]));
    std::nth_element(el.begin(), el.begin() + el.size() / 2, el.end());
    const double cs = std::max(el[el.size() / 2], 1e-300);
    auto cellOf = [&](double v) { return (long long)std::floor(v / cs); };
    auto key = [](long long i, long long j, long long k) { return (uint64_t(i & 0x1fffff) << 42) | (uint64_t(j & 0x1fffff) << 21) | uint64_t(k & 0x1fffff); };
    std::unordered_map<uint64_t, std::vector<int>> grid;
    std::vector<int> big;
    std::vector<std::array<Vec3, 2>> box(T.size());
    for (size_t t = 0; t < T.size(); ++t)
    {
        Vec3 lo = X[T[t][0]], hi = lo;
        for (int k = 1; k < 3; ++k)
        {
            const Vec3& p = X[T[t][k]];
            lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)}, hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)};
        }
        box[t] = {lo, hi};
        const long long nx = cellOf(hi.x) - cellOf(lo.x) + 1, ny = cellOf(hi.y) - cellOf(lo.y) + 1, nz = cellOf(hi.z) - cellOf(lo.z) + 1;
        if (nx * ny * nz > 64) { big.push_back(int(t)); continue; }
        for (long long i = cellOf(lo.x); i <= cellOf(hi.x); ++i)
            for (long long j = cellOf(lo.y); j <= cellOf(hi.y); ++j)
                for (long long k = cellOf(lo.z); k <= cellOf(hi.z); ++k) grid[key(i, j, k)].push_back(int(t));
    }
    std::map<std::pair<int, int>, std::pair<long, Vec3>> hits; // (face of the edge, pierced face) -> count, first point
    std::set<std::pair<int, int>> seen;                          // (edge as node pair key, triangle) tested once
    long nHit = 0;
    auto test = [&](int a, int b, int fe, int t) {
        const auto& tr = T[t];
        if (tr[0] == a || tr[1] == a || tr[2] == a || tr[0] == b || tr[1] == b || tr[2] == b) return;
        const Vec3 p0 = X[a], d = X[b] - X[a], e1 = X[tr[1]] - X[tr[0]], e2 = X[tr[2]] - X[tr[0]];
        const Vec3 h = cross(d, e2);
        const double det = dot(e1, h);
        if (std::abs(det) < 1e-300) return;
        const Vec3 sv = p0 - X[tr[0]];
        const double u = dot(sv, h) / det;
        if (u < 0 || u > 1) return;
        const Vec3 q = cross(sv, e1);
        const double v = dot(d, q) / det, tt = dot(e2, q) / det;
        if (v < 0 || u + v > 1 || tt < 0 || tt > 1) return;
        ++nHit;
        auto& h2 = hits[{fe, F[t]}];
        if (h2.first++ == 0) h2.second = p0 + tt * d;
    };
    for (size_t t = 0; t < T.size(); ++t)
        for (int k = 0; k < 3; ++k)
        {
            const int a = T[t][k], b = T[t][(k + 1) % 3];
            if (a > b) continue; // each edge once (from the triangle where it runs a -> b with a < b)
            const Vec3 lo{std::min(X[a].x, X[b].x), std::min(X[a].y, X[b].y), std::min(X[a].z, X[b].z)};
            const Vec3 hi{std::max(X[a].x, X[b].x), std::max(X[a].y, X[b].y), std::max(X[a].z, X[b].z)};
            std::set<int> cand(big.begin(), big.end());
            if ((cellOf(hi.x) - cellOf(lo.x) + 1) * (cellOf(hi.y) - cellOf(lo.y) + 1) * (cellOf(hi.z) - cellOf(lo.z) + 1) <= 512)
                for (long long i = cellOf(lo.x); i <= cellOf(hi.x); ++i)
                    for (long long j = cellOf(lo.y); j <= cellOf(hi.y); ++j)
                        for (long long kk = cellOf(lo.z); kk <= cellOf(hi.z); ++kk)
                        {
                            auto it = grid.find(key(i, j, kk));
                            if (it != grid.end()) cand.insert(it->second.begin(), it->second.end());
                        }
            else
                for (size_t q = 0; q < T.size(); ++q) cand.insert(int(q));
            for (int c : cand)
            {
                const auto& bx = box[c];
                if (bx[0].x > hi.x || bx[1].x < lo.x || bx[0].y > hi.y || bx[1].y < lo.y || bx[0].z > hi.z || bx[1].z < lo.z) continue;
                test(a, b, F[t], c);
            }
        }
    if (!nHit)
    {
        std::printf("[TANI] yuzey_kesisimi=0 (yuzey aginda kesisen ucgen bulunmadi; tet hatasinin nedeni baska)\n");
        return;
    }
    std::printf("[TANI] yuzey_kesisimi=%ld: yuzey agi kendini kesiyor (kenar baska bir ucgeni deliyor). CAD yuz ciftleri:\n", nHit);
    for (auto& [fp, v] : hits)
        std::printf("    yuz %d kenari -> yuz %d: %ld kesisim, ilk (%.6g, %.6g, %.6g)\n", fp.first, fp.second, v.first, v.second.x, v.second.y, v.second.z);
    std::printf("    Olasi neden: bu yuzler arasinda ya da yaninda dar bir serit yuz / cok dar acili bir birlesim var (yukaridaki "
                "'serit_yuz' uyarilarina bakin). CAD'de seridi komsu yuzle birlestirin ya da o bolgede daha kucuk boyut verin.\n");
}

static void listGeometry(const std::string& file)
{
    pm::kern::vectorpair out;
    pm::kern::geom().importShapes(file, out);
    pm::kern::geom().synchronize();
    double x0, y0, z0, x1, y1, z1;
    pm::kern::geom().getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
    std::printf("bounding box (%g %g %g) - (%g %g %g)\n", x0, y0, z0, x1, y1, z1);
    pm::kern::vectorpair vols;
    pm::kern::geom().getEntities(vols, 3);
    const std::map<int, std::string> vname = volumeNames(file, vols); // (v33.9) "volume <id>  V=<V>  name <solid name>"
    for (auto& [d, t] : vols)
    {
        double m;
        pm::kern::geom().getMass(3, t, m);
        auto it = vname.find(t);
        if (it != vname.end() && !it->second.empty()) std::printf("volume %d  V=%g  name %s\n", t, m, it->second.c_str());
        else std::printf("volume %d  V=%g\n", t, m);
    }
    std::printf("%5s %-12s %12s  %-32s %s\n", "face", "type", "area", "centre", "label");
    const std::vector<CadFace> faces = cadFaces();
    for (auto& f : faces)
        std::printf("%5d %-12s %12.5g  (%9.4g %9.4g %9.4g)   %s\n", f.tag, f.type.c_str(), f.area, f.com.x, f.com.y,
                    f.com.z, f.name.c_str());
    printFaceVolumes(faces);
}

// Size field growing away from source points at a fixed slope: h(x) = min_i (h_i + slope |x - p_i|).
// Exact (not just the nearest source), kd-tree with branch and bound on the smallest size of a subtree.
//
// Layout (performance; the size callback of the surface and tet meshers ends here, several searches per call): the
// tree is stored in preorder (left child = node + 1), the points sit in buckets of up to kLeaf in leaf order, so a
// query touches a few contiguous nodes and point runs instead of five arrays through an index indirection.
// Exactness: the result is the minimum of the SAME floating-point values h_i + slope * mag(p_i - q) as the plain
// loop over all sources.  A minimum does not depend on the order in which the candidates are visited, and a subtree
// is skipped only when its lower bound hmin + slope * (distance to its bounding box) is >= the current best: every
// operation of the bound (subtraction, square, sum in the same x, y, z order, sqrt, product with slope >= 0, sum
// with hmin <= h_i) is monotone in floating point, so the bound is never above the value of a source inside the box.
// Hence the layout of the tree (split axis, bucket size) cannot change the result, only the number of visits.
struct GradedSize
{
    struct Node
    {
        Vec3 lo, hi;     // bounding box of the sources of the subtree
        double hmin;     // smallest source size of the subtree
        int right;       // index of the right child (left = this + 1); -1: leaf
        int begin, end;  // leaf: its sources p[begin .. end)
    };
    static constexpr int kLeaf = 8;
    std::vector<Node> node;
    std::vector<Vec3> p;   // sources, in leaf order
    std::vector<double> h; // their sizes
    double slope = 0.2;
    // Source that gave the minimum of the previous query.  The meshers ask for neighbouring points in a row, so its
    // value at the new point is a tight first upper limit and most of the tree is pruned at once.  It is one of the
    // candidates h_i + slope |p_i - q| of the minimum, so starting from it cannot change the result; the hint itself
    // never reaches the output.
    // Thread safety (the size callback runs on several Gmsh threads with tetThreads / surfaceThreads > 1): the hints
    // are PER THREAD (thread_local slots keyed by a unique id of the built tree), not shared.  Shared relaxed atomics
    // (the earlier form) were race free but every Gmsh thread overwrote the one hint of the others (useless hint,
    // cache line bouncing between cores); per thread each mesher thread keeps the locality of its own front.  A slot
    // of another tree (other id) is reset, so an index is only used with the tree it came from.
    struct HintSlot
    {
        std::uint64_t owner = 0;
        int i = -1, iD = -1;
    };
    std::uint64_t id = 0; // unique per build() (0: never built); copies share it together with identical p / h
    HintSlot& hintSlot() const
    {
        thread_local HintSlot slots[8];
        HintSlot& s = slots[id & 7];
        if (s.owner != id) s.owner = id, s.i = s.iD = -1;
        return s;
    }
    void build(std::vector<Vec3> pts, std::vector<double> hs, double s)
    {
        slope = s;
        const int n = int(pts.size());
        node.clear();
        static std::atomic<std::uint64_t> nextId{0};
        id = ++nextId;
        std::vector<int> idx(n);
        std::iota(idx.begin(), idx.end(), 0);
        if (n)
        {
            node.reserve(size_t(2) * size_t(n) / (kLeaf / 2) + 4);
            rec(pts, hs, idx, 0, n);
        }
        p.resize(n), h.resize(n);
        for (int i = 0; i < n; ++i) p[i] = pts[idx[i]], h[i] = hs[idx[i]];
    }
    int rec(const std::vector<Vec3>& pts, const std::vector<double>& hs, std::vector<int>& idx, int a, int b)
    {
        const int me = int(node.size());
        node.emplace_back();
        Vec3 l = pts[idx[a]], u = l;
        double m = hs[idx[a]];
        for (int i = a + 1; i < b; ++i)
        {
            const Vec3& x = pts[idx[i]];
            l = {std::min(l.x, x.x), std::min(l.y, x.y), std::min(l.z, x.z)};
            u = {std::max(u.x, x.x), std::max(u.y, x.y), std::max(u.z, x.z)};
            m = std::min(m, hs[idx[i]]);
        }
        int right = -1;
        if (b - a > kLeaf)
        {
            const double ex = u.x - l.x, ey = u.y - l.y, ez = u.z - l.z;
            const int ax = ex >= ey && ex >= ez ? 0 : ey >= ez ? 1 : 2; // widest extent
            const int mid = (a + b) / 2;
            std::nth_element(idx.begin() + a, idx.begin() + mid, idx.begin() + b,
                             [&](int i, int j) { return comp(pts[i], ax) < comp(pts[j], ax); });
            rec(pts, hs, idx, a, mid);
            right = rec(pts, hs, idx, mid, b);
        }
        Node& N = node[me];
        N.lo = l, N.hi = u, N.hmin = m, N.right = right, N.begin = a, N.end = b;
        return me;
    }
    double operator()(const Vec3& q, double best) const // best: upper limit (e.g. maxSize)
    {
        if (node.empty()) return best;
        HintSlot& hs = hintSlot();
        int arg = hs.i;
        if (arg >= 0)
        {
            const double v = h[arg] + slope * mag(p[arg] - q);
            if (v < best) best = v;
        }
        if (bound(node[0], q) < best) search(0, q, best, arg);
        hs.i = arg;
        return best;
    }
    // Nearest source: dBest = min(dBest, min_i (0 + slope |p_i - q|)) - the value a field on the same points with all
    // sizes 0 returns; the index of the minimising source is returned (-1: none below the dBest given).
    int nearest(const Vec3& q, double& dBest) const
    {
        if (node.empty()) return -1;
        int arg = -1;
        HintSlot& hs = hintSlot();
        const int a0 = hs.iD;
        if (a0 >= 0)
        {
            const double v = 0.0 + slope * mag(p[a0] - q);
            if (v < dBest) dBest = v, arg = a0;
        }
        if (0.0 + slope * boxDist(node[0], q) < dBest) searchNearest(0, q, dBest, arg);
        if (arg >= 0) hs.iD = arg;
        return arg;
    }
    // nearest() with a hint owned by the caller (one per thread of a parallel loop): the shared atomic hint would
    // alternate between the threads' regions.  Same value: the hint is only one of the candidates of the minimum.
    int nearestLocal(const Vec3& q, double& dBest, int& hintLocal) const
    {
        if (node.empty()) return -1;
        int arg = -1;
        if (hintLocal >= 0)
        {
            const double v = 0.0 + slope * mag(p[hintLocal] - q);
            if (v < dBest) dBest = v, arg = hintLocal;
        }
        if (0.0 + slope * boxDist(node[0], q) < dBest) searchNearest(0, q, dBest, arg);
        if (arg >= 0) hintLocal = arg;
        return arg;
    }
    // value of source i at q (one candidate of the minimum of operator())
    double value(int i, const Vec3& q) const { return h[i] + slope * mag(p[i] - q); }
    // Both minima of one query in ONE traversal (cap size factor of the tet stage):
    //   dBest = min(dBest, min_i (0 + slope |p_i - q|))   - what nearest() returns in dBest
    //   vBest = min(vBest, min_i (h_i + slope |p_i - q|)) - what operator() returns
    // Every candidate is the same floating-point expression as in nearest() / operator() (one mag per source), and a
    // subtree is skipped only when BOTH lower bounds (the monotone bounds of searchNearest() and search()) are not
    // below the current minima, so both results are exactly those of the two separate searches.
    void nearestAndMin(const Vec3& q, double& dBest, double& vBest) const
    {
        if (node.empty()) return;
        HintSlot& hs = hintSlot();
        for (const int a : {hs.iD, hs.i})
            if (a >= 0)
            {
                const double m = mag(p[a] - q);
                dBest = std::min(dBest, 0.0 + slope * m), vBest = std::min(vBest, h[a] + slope * m);
            }
        int argD = -1, argV = -1;
        const double bd0 = boxDist(node[0], q);
        if (0.0 + slope * bd0 < dBest || node[0].hmin + slope * bd0 < vBest) searchBoth(0, q, dBest, vBest, argD, argV);
        if (argD >= 0) hs.iD = argD;
        if (argV >= 0) hs.i = argV;
    }
    void searchBoth(int n, const Vec3& q, double& dBest, double& vBest, int& argD, int& argV) const
    {
        const Node& N = node[n];
        if (N.right < 0)
        {
            for (int i = N.begin; i < N.end; ++i)
            {
                const double m = mag(p[i] - q);
                const double dv = 0.0 + slope * m, vv = h[i] + slope * m;
                if (dv < dBest) dBest = dv, argD = i;
                if (vv < vBest) vBest = vv, argV = i;
            }
            return;
        }
        const Node &L = node[n + 1], &R = node[N.right];
        const double dl = boxDist(L, q), dr = boxDist(R, q);
        const double vl = L.hmin + slope * dl, vr = R.hmin + slope * dr;
        // the child with the smaller value bound first (it lowers vBest soonest; the distance bound follows the box)
        if (vl <= vr)
        {
            if (0.0 + slope * dl < dBest || vl < vBest) searchBoth(n + 1, q, dBest, vBest, argD, argV);
            if (0.0 + slope * dr < dBest || vr < vBest) searchBoth(N.right, q, dBest, vBest, argD, argV);
        }
        else
        {
            if (0.0 + slope * dr < dBest || vr < vBest) searchBoth(N.right, q, dBest, vBest, argD, argV);
            if (0.0 + slope * dl < dBest || vl < vBest) searchBoth(n + 1, q, dBest, vBest, argD, argV);
        }
    }
    double boxDist(const Node& N, const Vec3& q) const
    {
        const double dx = std::max({0.0, N.lo.x - q.x, q.x - N.hi.x}), dy = std::max({0.0, N.lo.y - q.y, q.y - N.hi.y}),
                     dz = std::max({0.0, N.lo.z - q.z, q.z - N.hi.z});
        return std::sqrt(dx * dx + dy * dy + dz * dz);
    }
    void searchNearest(int n, const Vec3& q, double& dBest, int& arg) const
    {
        const Node& N = node[n];
        if (N.right < 0)
        {
            for (int i = N.begin; i < N.end; ++i)
            {
                const double v = 0.0 + slope * mag(p[i] - q);
                if (v < dBest) dBest = v, arg = i;
            }
            return;
        }
        const double bl = 0.0 + slope * boxDist(node[n + 1], q), br = 0.0 + slope * boxDist(node[N.right], q);
        if (bl <= br)
        {
            if (bl < dBest) searchNearest(n + 1, q, dBest, arg);
            if (br < dBest) searchNearest(N.right, q, dBest, arg);
        }
        else
        {
            if (br < dBest) searchNearest(N.right, q, dBest, arg);
            if (bl < dBest) searchNearest(n + 1, q, dBest, arg);
        }
    }
    // lower bound of h_i + slope |p_i - q| over the sources of a node
    double bound(const Node& N, const Vec3& q) const
    {
        const double dx = std::max({0.0, N.lo.x - q.x, q.x - N.hi.x}), dy = std::max({0.0, N.lo.y - q.y, q.y - N.hi.y}),
                     dz = std::max({0.0, N.lo.z - q.z, q.z - N.hi.z});
        return N.hmin + slope * std::sqrt(dx * dx + dy * dy + dz * dz);
    }
    void search(int n, const Vec3& q, double& best, int& arg) const // the caller has checked bound(node[n]) < best
    {
        const Node& N = node[n];
        if (N.right < 0)
        {
            for (int i = N.begin; i < N.end; ++i)
            {
                const double v = h[i] + slope * mag(p[i] - q);
                if (v < best) best = v, arg = i; // = std::min(best, v), remembering the source
            }
            return;
        }
        // the child with the smaller bound first: it lowers 'best' soonest
        const double bl = bound(node[n + 1], q), br = bound(node[N.right], q);
        if (bl <= br)
        {
            if (bl < best) search(n + 1, q, best, arg);
            if (br < best) search(N.right, q, best, arg);
        }
        else
        {
            if (br < best) search(N.right, q, best, arg);
            if (bl < best) search(n + 1, q, best, arg);
        }
    }
};

// ------------------------------------------------------------------ evaluation prototype (PM_CB_REPLAY only)
// GridCand: exact candidate lists of a GradedSize on a uniform grid.  For a cell C with centre q0 and half diagonal r:
//   d(q) <= d(q0) + s r,  v(q) <= v(q0) + s r  (both are s-Lipschitz minima), so every source whose lower bound over C
//   (s * boxDist(C, p_i) resp. h_i + s * boxDist(C, p_i)) is above those upper bounds can never be the minimiser in C.
// A query evaluates the SAME expression (h_i + s mag(p_i - q)) over the candidates only: identical doubles.
// Cells with more than kMax candidates keep the tree search (flag -1).
struct GridCand
{
    const GradedSize* g = nullptr;
    Vec3 lo{0, 0, 0};
    double c = 1;
    long long nx = 0, ny = 0, nz = 0;
    bool wantD = true;
    double cap = 1e300; // initial best of v (graded: cap / fs)
    int kMax = 48;
    std::unordered_map<long long, std::vector<int>> cells; // built cells (prototype); key -> candidates, {-1}: fallback
    long long key(const Vec3& q) const
    {
        long long i = (long long)std::floor((q.x - lo.x) / c), j = (long long)std::floor((q.y - lo.y) / c), k = (long long)std::floor((q.z - lo.z) / c);
        i = std::max(0LL, std::min(nx - 1, i)), j = std::max(0LL, std::min(ny - 1, j)), k = std::max(0LL, std::min(nz - 1, k));
        return (i * ny + j) * nz + k;
    }
    void setup(const GradedSize& G, double cell, bool d, double capV)
    {
        g = &G, c = cell, wantD = d, cap = capV;
        Vec3 a = G.node[0].lo, b = G.node[0].hi;
        const double m = 20 * cell;
        lo = {a.x - m, a.y - m, a.z - m};
        nx = (long long)std::ceil((b.x - a.x + 2 * m) / c) + 1, ny = (long long)std::ceil((b.y - a.y + 2 * m) / c) + 1, nz = (long long)std::ceil((b.z - a.z + 2 * m) / c) + 1;
    }
    static double boxBox(const Vec3& l1, const Vec3& h1, const Vec3& l2, const Vec3& h2)
    {
        const double dx = std::max({0.0, l1.x - h2.x, l2.x - h1.x}), dy = std::max({0.0, l1.y - h2.y, l2.y - h1.y}), dz = std::max({0.0, l1.z - h2.z, l2.z - h1.z});
        return std::sqrt(dx * dx + dy * dy + dz * dz);
    }
    void collect(int n, const Vec3& cl, const Vec3& ch, double Ud, double Uv, std::vector<int>& out) const
    {
        const auto& N = g->node[n];
        const double bd = boxBox(N.lo, N.hi, cl, ch);
        const bool okD = wantD && g->slope * bd <= Ud, okV = N.hmin + g->slope * bd <= Uv;
        if (!okD && !okV) return;
        if (N.right < 0)
        {
            for (int i = N.begin; i < N.end; ++i)
            {
                const Vec3 pl = g->p[i];
                const double bi = boxBox(pl, pl, cl, ch);
                if ((wantD && g->slope * bi <= Ud) || g->h[i] + g->slope * bi <= Uv) out.push_back(i);
                if ((int)out.size() > kMax) return;
            }
            return;
        }
        collect(n + 1, cl, ch, Ud, Uv, out);
        if ((int)out.size() > kMax) return;
        collect(N.right, cl, ch, Ud, Uv, out);
    }
    std::vector<int> buildCell(long long kk) const
    {
        const long long k = kk % nz, j = (kk / nz) % ny, i = kk / (nz * ny);
        const Vec3 cl{lo.x + i * c, lo.y + j * c, lo.z + k * c}, ch{cl.x + c, cl.y + c, cl.z + c};
        const Vec3 q0{cl.x + 0.5 * c, cl.y + 0.5 * c, cl.z + 0.5 * c};
        const double r = 0.5 * c * std::sqrt(3.0) * (1 + 1e-9);
        double d0 = 1e300, v0 = 1e300;
        g->nearestAndMin(q0, d0, v0);
        const double tol = 1e-9 * (1 + std::abs(v0) + std::abs(d0));
        const double Ud = d0 + g->slope * r + tol, Uv = std::min(cap, v0) + g->slope * r + tol;
        std::vector<int> out;
        collect(0, cl, ch, Ud, Uv, out);
        if ((int)out.size() > kMax) return {-1};
        return out;
    }
    // same results as GradedSize::nearestAndMin (wantD) / operator()(q, cap)
    void eval(const std::vector<int>& cand, const Vec3& q, double& dBest, double& vBest) const
    {
        for (const int i : cand)
        {
            const double m = mag(g->p[i] - q);
            const double dv = 0.0 + g->slope * m, vv = g->h[i] + g->slope * m;
            if (dv < dBest) dBest = dv;
            if (vv < vBest) vBest = vv;
        }
    }
};

// ======================================================== bodies of influence given by CAD solids
// 'boiBody file <step> <size>' / 'boiBody volume <id> <size>': inside the solid the mesh size is at most <size>;
// outside it grows at the global growth rate with the distance to the solid's surface (Fluent "body of influence").
// The solid is tessellated once (Gmsh surface mesh in a separate, temporary Gmsh model) into closed triangle shells.
// A query (size callback, possibly from several Gmsh threads) is read-only: per shell a bounding-volume hierarchy of
// the triangles gives the closest surface point, and the angle-weighted pseudo-normal of the closest feature (face,
// edge or vertex; Baerentzen & Aanaes 2005) gives inside / outside exactly for a closed, consistently oriented shell.
// Several solids (or shells) of one BOI form their union; cavities of a solid are treated as filled.
static Vec3 closestOnTriangle(const Vec3& p, const Vec3& a, const Vec3& b, const Vec3& c, int& region)
{
    // Ericson, Real-Time Collision Detection 5.1.5; region 0..2 vertex a,b,c, 3 edge ab, 4 edge bc, 5 edge ca, 6 face
    const Vec3 ab = b - a, ac = c - a, ap = p - a;
    const double d1 = dot(ab, ap), d2 = dot(ac, ap);
    if (d1 <= 0 && d2 <= 0) return region = 0, a;
    const Vec3 bp = p - b;
    const double d3 = dot(ab, bp), d4 = dot(ac, bp);
    if (d3 >= 0 && d4 <= d3) return region = 1, b;
    const double vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0) return region = 3, a + (d1 / (d1 - d3)) * ab;
    const Vec3 cp = p - c;
    const double d5 = dot(ab, cp), d6 = dot(ac, cp);
    if (d6 >= 0 && d5 <= d6) return region = 2, c;
    const double vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) return region = 5, a + (d2 / (d2 - d6)) * ac;
    const double va = d3 * d6 - d5 * d4;
    if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) return region = 4, b + ((d4 - d3) / ((d4 - d3) + (d5 - d6))) * (c - b);
    const double den = 1 / (va + vb + vc);
    return region = 6, a + (vb * den) * ab + (vc * den) * ac;
}

struct BoiShell
{
    std::vector<Vec3> v;
    std::vector<std::array<int, 3>> t; // outward oriented
    std::vector<Vec3> fn, vn;            // unit face normals, vertex pseudo-normals
    std::vector<std::array<Vec3, 3>> en; // edge pseudo-normals, edge k = (t[k], t[(k+1)%3])
    struct Node
    {
        Vec3 lo, hi;
        int a, b, l, r; // triangles order[a..b); children l, r (-1: leaf)
    };
    std::vector<Node> nodes;
    std::vector<int> order; // non-degenerate triangles
    Vec3 lo, hi;
    double volume = 0;
    // coarse grid of exact signed distances at voxel centres: |sd(q) - sd(centre)| <= half voxel diagonal, so deep
    // interior points are inside, and far points get a distance lower bound, without a triangle search
    Vec3 g0;
    double gc = 0, ghd = 0;
    int gn[3] = {0, 0, 0};
    std::vector<double> gsd;

    double signedDistance(const Vec3& q) const
    {
        double d2 = 1e300;
        int tri = -1, region = 0;
        Vec3 cp;
        if (!nearest(q, d2, tri, region, cp)) return 1e300;
        return insideAt(q, tri, region, cp) ? -std::sqrt(d2) : std::sqrt(d2);
    }
    bool gridValue(const Vec3& q, double& sd) const
    {
        if (gsd.empty()) return false;
        int ijk[3];
        for (int k = 0; k < 3; ++k)
        {
            const double f = (comp(q, k) - comp(g0, k)) / gc;
            if (!(f >= 0 && f < gn[k])) return false;
            ijk[k] = int(f);
        }
        sd = gsd[(size_t(ijk[2]) * gn[1] + ijk[1]) * gn[0] + ijk[0]];
        return true;
    }
    void buildGrid()
    {
        const Vec3 ext = hi - lo;
        const double m = std::max({ext.x, ext.y, ext.z});
        if (!(m > 0) || nodes.empty()) return;
        gc = m / 32, ghd = 0.5 * std::sqrt(3.0) * gc, g0 = lo;
        for (int k = 0; k < 3; ++k) gn[k] = std::max(1, int(std::ceil(comp(ext, k) / gc)));
        gsd.resize(size_t(gn[0]) * gn[1] * gn[2]);
        for (int k = 0; k < gn[2]; ++k)
            for (int j = 0; j < gn[1]; ++j)
                for (int i = 0; i < gn[0]; ++i)
                    gsd[(size_t(k) * gn[1] + j) * gn[0] + i] = signedDistance(g0 + Vec3{(i + 0.5) * gc, (j + 0.5) * gc, (k + 0.5) * gc});
    }

    void finish() // t closed and oriented outward: normals and hierarchy
    {
        const int nt = int(t.size());
        fn.assign(nt, Vec3{}), vn.assign(v.size(), Vec3{}), en.assign(nt, {});
        std::unordered_map<uint64_t, Vec3> eSum;
        for (int i = 0; i < nt; ++i)
        {
            const Vec3 A = v[t[i][0]], B = v[t[i][1]], C = v[t[i][2]];
            const Vec3 N = cross(B - A, C - A);
            if (mag(N) > 0) fn[i] = unit(N), order.push_back(i);
            for (int k = 0; k < 3; ++k)
            {
                const Vec3 P = v[t[i][k]], e1 = v[t[i][(k + 1) % 3]] - P, e2 = v[t[i][(k + 2) % 3]] - P;
                const double l = mag(e1) * mag(e2);
                const double ang = l > 0 ? std::acos(std::max(-1.0, std::min(1.0, dot(e1, e2) / l))) : 0;
                vn[t[i][k]] = vn[t[i][k]] + ang * fn[i];
                Vec3& e = eSum[edgeKey(t[i][k], t[i][(k + 1) % 3])];
                e = e + fn[i];
            }
        }
        for (int i = 0; i < nt; ++i)
            for (int k = 0; k < 3; ++k) en[i][k] = eSum[edgeKey(t[i][k], t[i][(k + 1) % 3])];
        lo = hi = v.empty() ? Vec3{} : v[0];
        for (auto& p : v)
            lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)}, hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)};
        nodes.clear();
        if (!order.empty()) build(0, int(order.size()));
        buildGrid();
    }
    int build(int a, int b)
    {
        Node nd;
        nd.a = a, nd.b = b, nd.l = nd.r = -1;
        nd.lo = nd.hi = v[t[order[a]][0]];
        Vec3 cl{1e300, 1e300, 1e300}, ch{-1e300, -1e300, -1e300};
        for (int i = a; i < b; ++i)
            for (int k = 0; k < 3; ++k)
            {
                const Vec3& p = v[t[order[i]][k]];
                nd.lo = {std::min(nd.lo.x, p.x), std::min(nd.lo.y, p.y), std::min(nd.lo.z, p.z)};
                nd.hi = {std::max(nd.hi.x, p.x), std::max(nd.hi.y, p.y), std::max(nd.hi.z, p.z)};
            }
        const int id = int(nodes.size());
        nodes.push_back(nd);
        if (b - a <= 4) return id;
        auto cen = [&](int i) { return (1.0 / 3) * (v[t[i][0]] + v[t[i][1]] + v[t[i][2]]); };
        for (int i = a; i < b; ++i)
        {
            const Vec3 c = cen(order[i]);
            cl = {std::min(cl.x, c.x), std::min(cl.y, c.y), std::min(cl.z, c.z)}, ch = {std::max(ch.x, c.x), std::max(ch.y, c.y), std::max(ch.z, c.z)};
        }
        const Vec3 ext = ch - cl;
        const int ax = ext.x >= ext.y && ext.x >= ext.z ? 0 : ext.y >= ext.z ? 1 : 2;
        const int mid = (a + b) / 2;
        std::nth_element(order.begin() + a, order.begin() + mid, order.begin() + b, [&](int i, int j) {
            const double ci = comp(cen(i), ax), cj = comp(cen(j), ax);
            return ci < cj || (ci == cj && i < j);
        });
        const int l = build(a, mid), r = build(mid, b);
        nodes[id].l = l, nodes[id].r = r;
        return id;
    }
    static double boxDist2(const Vec3& q, const Vec3& lo, const Vec3& hi)
    {
        const double dx = std::max({0.0, lo.x - q.x, q.x - hi.x}), dy = std::max({0.0, lo.y - q.y, q.y - hi.y}),
                     dz = std::max({0.0, lo.z - q.z, q.z - hi.z});
        return dx * dx + dy * dy + dz * dz;
    }
    // closest surface point closer than sqrt(d2) (d2 updated); returns false if there is none
    bool nearest(const Vec3& q, double& d2, int& tri, int& region, Vec3& cp) const
    {
        if (nodes.empty()) return false;
        bool found = false;
        int stack[128], n = 0;
        stack[n++] = 0;
        while (n)
        {
            const Node& nd = nodes[stack[--n]];
            if (boxDist2(q, nd.lo, nd.hi) >= d2) continue;
            if (nd.l < 0)
            {
                for (int i = nd.a; i < nd.b; ++i)
                {
                    const int ti = order[i];
                    int rg;
                    const Vec3 c = closestOnTriangle(q, v[t[ti][0]], v[t[ti][1]], v[t[ti][2]], rg);
                    const double dd = dot(q - c, q - c);
                    if (dd < d2) d2 = dd, tri = ti, region = rg, cp = c, found = true;
                }
                continue;
            }
            const double dl = boxDist2(q, nodes[nd.l].lo, nodes[nd.l].hi), dr = boxDist2(q, nodes[nd.r].lo, nodes[nd.r].hi);
            if (n + 2 > 128) continue; // cannot happen: the depth is ~log2(triangles / 4)
            if (dl <= dr) stack[n++] = nd.r, stack[n++] = nd.l; // nearer child first
            else stack[n++] = nd.l, stack[n++] = nd.r;
        }
        return found;
    }
    bool insideAt(const Vec3& q, int tri, int region, const Vec3& cp) const
    {
        const Vec3 N = region < 3 ? vn[t[tri][region]] : region < 6 ? en[tri][region - 3] : fn[tri];
        return dot(q - cp, N) < 0;
    }
    bool inside(const Vec3& q) const
    {
        double sdc;
        if (gridValue(q, sdc) && std::abs(sdc) > ghd) return sdc < 0;
        if (q.x < lo.x || q.y < lo.y || q.z < lo.z || q.x > hi.x || q.y > hi.y || q.z > hi.z) return false;
        double d2 = 1e300;
        int tri = -1, region = 0;
        Vec3 cp;
        return nearest(q, d2, tri, region, cp) && insideAt(q, tri, region, cp);
    }
};

struct BoiRegion
{
    std::string source;
    double size = 0; // target size (raised to minSize)
    int nSolids = 0;
    double cadVolume = 0;
    std::vector<BoiShell> shells;
    Vec3 lo, hi;
};

struct BoiField
{
    std::vector<BoiRegion> regions;
    double slope = 0.2;
    bool empty() const { return regions.empty(); }
    // smallest BOI size at q, never above cap: the BOI size inside a BOI, size + slope * distance outside it
    double operator()(const Vec3& q, double cap) const
    {
        double best = cap;
        for (const auto& r : regions)
        {
            if (r.size >= best) continue;
            double reach = (best - r.size) / slope;
            if (BoiShell::boxDist2(q, r.lo, r.hi) >= reach * reach) continue;
            for (const auto& sh : r.shells)
            {
                reach = (best - r.size) / slope;
                double sdc;
                if (sh.gridValue(q, sdc))
                {
                    if (sdc < -sh.ghd)
                    {
                        best = r.size;
                        break;
                    }
                    if (sdc - sh.ghd >= reach) continue;
                }
                const bool inBox = BoiShell::boxDist2(q, sh.lo, sh.hi) == 0;
                double d2 = inBox ? 1e300 : reach * reach;
                int tri = -1, region = 0;
                Vec3 cp;
                if (!sh.nearest(q, d2, tri, region, cp)) continue;
                if (inBox && sh.insideAt(q, tri, region, cp))
                {
                    best = r.size;
                    break;
                }
                best = std::min(best, r.size + slope * std::sqrt(d2));
            }
        }
        return best;
    }
    bool inside(int r, const Vec3& q) const
    {
        for (const auto& sh : regions[r].shells)
            if (sh.inside(q)) return true;
        return false;
    }
};

// Lower limit of the mesh size (boiBelowMinSize).  off: minSize everywhere (every call site returns cfg.minSize, the
// code paths are those of the earlier versions, byte-identical output).  on: floor(x) = min(minSize, min over the box
// BOIs and boiBody regions with size < minSize of size + slope x distance), slope = growthRate - 1 (the slope of the Box
// fields and of BoiField): the BOI size inside the BOI, graded back to minSize around it; minSize elsewhere.
// Where the floor is applied (decisions, per site):
//   - FINAL clamps of every size callback (surface pass 2 dims 0..2, tets, the volume carrier callback, the cap size
//     factor wrapper) and of the volume carrier's node caps / sources / initial values: floor(x).  These decide the
//     size Gmsh realises.
//   - INTERMEDIATE requests stay clamped to minSize: per-face / per-curve sizes (faceH, curveH, curveP), the graded
//     sources (auto sizing, cap start sizes hStart), the local surface field (curvature, gapCells, narrowFaceCells,
//     narrowFaceSpread: pm_surfhost.hpp), faceSize / bodySize.  Reason: every final size is max(floor, min(lc_BOI, r))
//     with r >= minSize; where floor < minSize, floor = lc_BOI <= minSize <= r, so the result is lc_BOI whether r was
//     clamped to minSize or to floor -> the same size, and outside the BOIs nothing changes.  (Inside a BOI the cells
//     have the BOI size; curvature / narrow faces cannot ask for less than the BOI size.)
//   - Gmsh Mesh.MeshSizeMin: minSize in surface pass 1 (no callback there: the pass-1 carrier keeps its resolution),
//     lowered to 'lowest' just before pass 2 (all later Gmsh sizes go through a callback that applies floor(x)).
//   - Tolerances tied to minSize (micro-edge collapse 1e-3 x minSize, sliver face report, size reports / diagnostics)
//     are geometric thresholds or measurements, not size limits: unchanged.
//   - Dual cleanup, absolute small-face gate A_lim = 1e-8 L_min^2 / N (global bounding box, e.g. 217 mm^2 on the CRM
//     far field): a scale meant for cells >= minSize; inside a BOI of 4 mm cells EVERY face is below it (measured:
//     819k faces removed).  With the floor on, A_lim is scaled at the face centre by (floor / minSize)^2
//     (pmd::Work::faceAlimScale); 1 away from the BOIs.  The relative gates are scale free: unchanged.
struct SizeFloor
{
    double minSize = 0, slope = 0.2, lowest = 0;
    bool on = false;                 // boiBelowMinSize on and at least one BOI below minSize
    std::vector<Config::Boi> boxes;  // box BOIs below minSize
    const BoiField* body = nullptr;  // boiBody regions (sizes not raised to minSize when boiBelowMinSize is on)
    void init(const Config& cfg, const BoiField& bf)
    {
        minSize = lowest = cfg.minSize, slope = bf.slope, on = false, boxes.clear(), body = nullptr;
        if (!cfg.boiBelowMinSize) return;
        for (auto& b : cfg.bois)
            if (b.size < cfg.minSize) boxes.push_back(b), lowest = std::min(lowest, b.size);
        bool bodyBelow = false;
        for (auto& r : bf.regions)
            if (r.size < cfg.minSize) bodyBelow = true, lowest = std::min(lowest, r.size);
        if (bodyBelow) body = &bf;
        on = !boxes.empty() || bodyBelow;
    }
    double operator()(const Vec3& q) const
    {
        if (!on) return minSize;
        double f = minSize;
        for (auto& b : boxes)
        {
            if (b.size >= f) continue;
            const double reach = (f - b.size) / slope;
            const double d2 = BoiShell::boxDist2(q, b.lo, b.hi); // Euclidean distance, as Gmsh's Box field (Thickness)
            if (d2 >= reach * reach) continue;
            f = std::min(f, b.size + slope * std::sqrt(d2));
        }
        if (body) f = (*body)(q, f);
        return f;
    }
};

static const SizeFloor* g_sizeFloor = nullptr; // the run's size floor (set in main; read by the dual cleanup gate)

// Tessellate the solid(s) of a STEP file (volume > 0: only that volume) into closed, outward oriented shells.
// Runs in a temporary Gmsh model; the current model, the Gmsh mesh options and the size callback are restored.
static BoiRegion buildBoiRegion(const std::string& file, int volume, double size, double minSize)
{
    BoiRegion R;
    R.size = std::max(size, minSize);
    std::string cur;
    pm::kern::session().getCurrentModel(cur);
    const char* optNames[] = {"Mesh.MeshSizeMin", "Mesh.MeshSizeMax", "Mesh.MeshSizeFromCurvature", "Mesh.Algorithm",
                              "Mesh.MeshSizeExtendFromBoundary", "Mesh.MeshSizeFromPoints", "General.Verbosity"};
    double optVals[7];
    for (int i = 0; i < 7; ++i) pm::kern::session().getOptionNumber(optNames[i], optVals[i]);
    pm::kern::session().addModel("polyMesher_boi");
    auto restore = [&] {
        pm::kern::mesher().removeSizeCallback();
        pm::kern::session().removeModel();
        pm::kern::session().setCurrentModel(cur);
        for (int i = 0; i < 7; ++i) pm::kern::session().setOptionNumber(optNames[i], optVals[i]);
    };
    try
    {
        pm::kern::vectorpair imp, vols;
        pm::kern::geom().importShapes(file, imp);
        pm::kern::geom().synchronize();
        pm::kern::geom().getEntities(vols, 3);
        if (volume > 0)
        {
            pm::kern::vectorpair other;
            for (auto& dt : vols)
                if (dt.second != volume) other.push_back(dt);
            if (other.size() == vols.size()) throw std::runtime_error("no volume " + std::to_string(volume));
            if (!other.empty()) pm::kern::geom().removeShapes(other, true), pm::kern::geom().synchronize();
            vols = {{3, volume}};
        }
        if (vols.empty()) throw std::runtime_error("contains no solid");
        R.nSolids = int(vols.size());
        double area = 0;
        std::set<int> planar, straight;
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, 2);
        for (auto& [d, tag] : ents)
        {
            double a;
            std::string type;
            pm::kern::geom().getMass(2, tag, a), area += a;
            pm::kern::geom().getType(2, tag, type);
            if (type == "Plane") planar.insert(tag);
        }
        pm::kern::geom().getEntities(ents, 1);
        for (auto& [d, tag] : ents)
        {
            std::string type;
            pm::kern::geom().getType(1, tag, type);
            if (type == "Line") straight.insert(tag);
        }
        for (auto& [d, t] : vols)
        {
            double m;
            pm::kern::geom().getMass(3, t, m);
            R.cadVolume += m;
        }
        double x0, y0, z0, x1, y1, z1;
        pm::kern::geom().getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
        const double diag = mag(Vec3{x1 - x0, y1 - y0, z1 - z0});
        // curved faces and curves: triangles of the BOI size (chord error <= ~1.2 % of the size together with the
        // curvature limit below); planar faces / straight edges are exact at any size.  At most ~1e6 triangles.
        const double hT = std::max(R.size, std::sqrt(area / 4e5)), hBig = std::max(hT, diag / 4);
        pm::kern::session().setOptionNumber("General.Verbosity", 1);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeMin", 0);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeMax", hBig);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeFromCurvature", 64);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeExtendFromBoundary", 1);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeFromPoints", 0);
        pm::kern::session().setOptionNumber("Mesh.Algorithm", 6);
        pm::kern::mesher().setSizeCallback([&planar, &straight, hT, hBig](int dim, int tag, double, double, double, double lc) {
            const bool exact = (dim == 2 && planar.count(tag)) || (dim == 1 && straight.count(tag));
            return std::min(lc, exact ? hBig : hT);
        });
        pm::kern::mesher().generate(2);
        std::vector<std::size_t> nodeTags, et, en;
        std::vector<double> coord, par;
        pm::kern::store().getNodes(nodeTags, coord, par, -1, -1, true, false);
        std::unordered_map<std::size_t, int> id;
        for (size_t i = 0; i < nodeTags.size(); ++i) id[nodeTags[i]] = int(i);
        double devMax = 0;
        for (auto& [d, vtag] : vols)
        {
            // triangles of this solid's boundary faces
            pm::kern::vectorpair bnd;
            pm::kern::geom().getBoundary({{3, vtag}}, bnd, false, false, false);
            std::vector<std::array<int, 3>> tris;
            for (auto& [bd, ft] : bnd)
            {
                const int ftag = std::abs(ft);
                et.clear(), en.clear();
                pm::kern::store().getElementsByType(2, et, en, ftag);
                const size_t nt = en.size() / 3;
                for (size_t i = 0; i < nt; ++i) tris.push_back({id.at(en[3 * i]), id.at(en[3 * i + 1]), id.at(en[3 * i + 2])});
                // chord error check on a sample of triangle centroids
                const size_t step = std::max<size_t>(1, nt / 400);
                std::vector<double> cs;
                for (size_t i = 0; i < nt; i += step)
                    for (int k = 0; k < 3; ++k)
                    {
                        double s = 0;
                        for (int j = 0; j < 3; ++j) s += coord[3 * id.at(en[3 * i + j]) + k];
                        cs.push_back(s / 3);
                    }
                if (!cs.empty() && !planar.count(ftag))
                {
                    std::vector<double> proj, pp;
                    pm::kern::geom().getClosestPoint(2, ftag, cs, proj, pp);
                    for (size_t i = 0; i + 2 < cs.size() && i + 2 < proj.size(); i += 3)
                        devMax = std::max(devMax, mag(Vec3{cs[i] - proj[i], cs[i + 1] - proj[i + 1], cs[i + 2] - proj[i + 2]}));
                }
            }
            // connected shells over shared edges, consistently oriented, outward (positive volume)
            std::unordered_map<uint64_t, std::vector<int>> eTris;
            for (int i = 0; i < int(tris.size()); ++i)
                for (int k = 0; k < 3; ++k) eTris[edgeKey(tris[i][k], tris[i][(k + 1) % 3])].push_back(i);
            int nOpen = 0;
            for (auto& [e, l] : eTris) nOpen += l.size() != 2;
            if (nOpen)
                throw std::runtime_error("the tessellation of solid " + std::to_string(vtag) + " is not closed (" + std::to_string(nOpen) +
                                         " edges not shared by exactly two triangles)");
            std::vector<int> comp(tris.size(), -1);
            std::vector<char> flip(tris.size(), 0);
            int nComp = 0;
            for (int s0 = 0; s0 < int(tris.size()); ++s0)
            {
                if (comp[s0] >= 0) continue;
                std::vector<int> stack{s0}, members;
                comp[s0] = nComp;
                while (!stack.empty())
                {
                    const int i = stack.back();
                    stack.pop_back();
                    members.push_back(i);
                    for (int k = 0; k < 3; ++k)
                    {
                        const int a = tris[i][k], b = tris[i][(k + 1) % 3];
                        for (int j : eTris[edgeKey(a, b)])
                        {
                            if (j == i) continue;
                            bool same = false; // j has the directed edge a -> b too
                            for (int m = 0; m < 3; ++m) same = same || (tris[j][m] == a && tris[j][(m + 1) % 3] == b);
                            const char want = same ? !flip[i] : flip[i];
                            if (comp[j] < 0) comp[j] = nComp, flip[j] = want, stack.push_back(j);
                            else if (flip[j] != want)
                                throw std::runtime_error("the tessellation of solid " + std::to_string(vtag) + " is not orientable");
                        }
                    }
                }
                std::sort(members.begin(), members.end());
                BoiShell sh;
                std::unordered_map<int, int> loc;
                for (int i : members)
                {
                    std::array<int, 3> tt = tris[i];
                    if (flip[i]) std::swap(tt[1], tt[2]);
                    for (auto& g : tt)
                    {
                        auto it = loc.find(g);
                        if (it == loc.end()) it = loc.emplace(g, int(sh.v.size())).first, sh.v.push_back({coord[3 * g], coord[3 * g + 1], coord[3 * g + 2]});
                        g = it->second;
                    }
                    sh.t.push_back(tt);
                }
                double vol = 0;
                for (auto& tt : sh.t) vol += dot(sh.v[tt[0]], cross(sh.v[tt[1]], sh.v[tt[2]])) / 6;
                if (vol < 0)
                    for (auto& tt : sh.t) std::swap(tt[1], tt[2]);
                sh.volume = std::abs(vol);
                sh.finish();
                R.shells.push_back(std::move(sh));
                ++nComp;
            }
        }
        if (R.shells.empty()) throw std::runtime_error("the tessellation has no triangles");
        R.lo = R.shells[0].lo, R.hi = R.shells[0].hi;
        size_t nTri = 0;
        for (auto& sh : R.shells)
        {
            R.lo = {std::min(R.lo.x, sh.lo.x), std::min(R.lo.y, sh.lo.y), std::min(R.lo.z, sh.lo.z)};
            R.hi = {std::max(R.hi.x, sh.hi.x), std::max(R.hi.y, sh.hi.y), std::max(R.hi.z, sh.hi.z)};
            nTri += sh.t.size();
        }
        double tessVol = 0;
        for (auto& sh : R.shells) tessVol += sh.volume;
        std::printf("      tessellation: %zu shell(s), %zu triangles (size %.3g), chord deviation max %.3g = %.1f %% of the BOI size, "
                    "volume %.6g (CAD %.6g)\n", R.shells.size(), nTri, hT, devMax, 100 * devMax / R.size, tessVol, R.cadVolume);
    }
    catch (...)
    {
        restore();
        throw;
    }
    restore();
    return R;
}

#include "pm_blhost.hpp" // stages, records and the boundary-layer / core join (uses the types above)
#include "pm_surfreuse.hpp" // surfaceSave / surfaceLoad: re-use of a saved surface mesh (fingerprint, MSH 4.1 binary)
#include "pm_iface.hpp"     // (v33.6, A1, experimental) frozen region interfaces: interfaceWrite / interfaceRead, .pmif v1
// orthogonalQuality(pm) from a tracker of the mesh: the per-cell values are the tracker's (see orthoCell), the
// minimum / quantiles / counts are formed exactly as there.
// quantiles = false: the quantiles (pct) are left 0 (callers that read only the minimum, the counts and the cells);
// the minimum is then the scan minimum where the full form takes it too (no NaN, minimum != 0), else as there.
static OrthoQuality orthogonalQuality(QualityTracker& T, bool quantiles = true)
{
    ScopedTimer timer_("orthogonal quality (incremental)");
    T.sync();
    OrthoQuality q;
    q.cell = T.orthoCells();
    bool done = false;
    if (!quantiles && !q.cell.empty())
    {
        // counts (integers) and the first minimum per block, the blocks combined in order with the strict '<' of the
        // serial scan (the earliest of equal values stays, as there); a NaN sends the call to the full form below
        const long n = long(q.cell.size());
        const int nT = ompThreadsFor(n, 50000);
        struct Part
        {
            long b1 = 0, b2 = 0, b25 = 0;
            double mn = 0;
            bool nan = false;
        };
        std::vector<Part> part(std::max(1, nT));
        forBlocks(n, nT, [&](int t, long i0, long i1) {
            Part p;
            if (i0 < i1) p.mn = q.cell[i0];
            for (long i = i0; i < i1; ++i)
            {
                const double x = q.cell[i];
                p.b1 += x < 0.1, p.b2 += x < 0.2, p.b25 += x < 0.25;
                if (x != x) p.nan = true;
                if (x < p.mn) p.mn = x;
            }
            part[t] = p;
        });
        bool nan = false;
        double mn = q.cell[0];
        for (const Part& p : part) q.below01 += p.b1, q.below02 += p.b2, q.below025 += p.b25, nan = nan || p.nan;
        for (int t = 0; t < int(part.size()); ++t)
            if (int64_t(n) * t / std::max(1, nT) < int64_t(n) * (t + 1) / std::max(1, nT) && part[t].mn < mn) mn = part[t].mn;
        if (!nan && mn != 0) q.min = mn, done = true;
        else q.below01 = q.below02 = q.below025 = 0; // the full form counts again
    }
    // The minimum and the quantiles are order statistics of the values: the k-th smallest value of the sorted list is
    // found without sorting (a scan for the minimum, nth_element for the quantiles, largest index first so that every
    // further search runs on the part below).  Two values that compare equal are the same bits except +0 / -0, and
    // NaN has no order: with a NaN, or where a selected value is 0, the list is sorted as before.  The counts below
    // the thresholds do not depend on the order.
    const size_t n = done ? 0 : q.cell.size();
    if (!done)
        for (double x : q.cell) q.below01 += x < 0.1, q.below02 += x < 0.2, q.below025 += x < 0.25;
    if (n)
    {
        const double qs[5] = {0.01, 0.05, 0.25, 0.5, 0.75};
        bool fast = true;
        double mn = q.cell[0];
        for (double x : q.cell)
        {
            if (x != x) fast = false;
            if (x < mn) mn = x;
        }
        std::vector<double> v = q.cell;
        if (fast && mn != 0)
        {
            size_t hi = n;
            for (int i = 4; i >= 0 && fast; --i)
            {
                const size_t k = size_t(qs[i] * double(n - 1));
                if (k < hi) std::nth_element(v.begin(), v.begin() + k, v.begin() + hi), hi = k;
                q.pct[i] = v[k];
                fast = v[k] != 0;
            }
            q.min = mn;
        }
        if (!fast || mn == 0)
        {
            v = q.cell;
            std::sort(v.begin(), v.end());
            q.min = v[0];
            for (int i = 0; i < 5; ++i) q.pct[i] = v[size_t(qs[i] * double(n - 1))];
        }
    }
    if (std::getenv("PM_VERIFY")) // self-check of the incremental data against the full sweep (tests only)
    {
        const OrthoQuality r = orthogonalQuality(T.pm);
        if (r.cell.size() != q.cell.size() || (!r.cell.empty() && std::memcmp(r.cell.data(), q.cell.data(), r.cell.size() * sizeof(double)) != 0) ||
            std::memcmp(&r.min, &q.min, sizeof(double)) != 0 || r.below01 != q.below01 || r.below02 != q.below02 || r.below025 != q.below025 ||
            (quantiles && std::memcmp(r.pct, q.pct, sizeof r.pct) != 0))
            throw std::runtime_error("PM_VERIFY: incremental orthogonal quality differs from orthogonalQuality()");
    }
    return q;
}
// checkQuality(pm, no, sk) from a tracker of the mesh, into q (its arrays are reused)
static void checkQuality(QualityTracker& T, double no, double sk, Quality& q)
{
    ScopedTimer timer_("checkQuality (incremental)");
    T.check(no, sk, q);
    if (std::getenv("PM_VERIFY")) // self-check against the full sweep (tests only)
    {
        const Quality r = checkQuality(T.pm, no, sk);
        auto same = [](double a, double b) { return std::memcmp(&a, &b, sizeof(double)) == 0; };
        const bool ok = r.negVol == q.negVol && r.negPyr == q.negPyr && r.nNonOrtho == q.nNonOrtho && r.nSkew == q.nSkew && r.nBadCells == q.nBadCells &&
                        r.orderErr == q.orderErr && r.nWarp == q.nWarp && r.nFaceTet == q.nFaceTet && r.nFewFaces == q.nFewFaces && same(r.nonOrthMax, q.nonOrthMax) &&
                        same(r.nonOrthAvg, q.nonOrthAvg) && same(r.skewMax, q.skewMax) && same(r.openMax, q.openMax) && same(r.vTot, q.vTot) &&
                        same(r.vMin, q.vMin) && same(r.vMax, q.vMax) && same(r.flatMin, q.flatMin) && same(r.aspectMax, q.aspectMax) && r.bad == q.bad &&
                        r.warp == q.warp && r.tet == q.tet && r.badFace == q.badFace && r.faceArea.size() == q.faceArea.size() &&
                        (r.faceArea.empty() || std::memcmp(r.faceArea.data(), q.faceArea.data(), r.faceArea.size() * sizeof(double)) == 0);
        if (!ok) throw std::runtime_error("PM_VERIFY: incremental quality check differs from checkQuality()");
    }
}
static Quality checkQuality(QualityTracker& T, double no, double sk)
{
    Quality q;
    checkQuality(T, no, sk, q);
    return q;
}

// Face centres / area vectors, cell volumes and the cell -> faces lists of the volume report, handed on to the next report of
// the same mesh (capReport) so that it does not compute them again (same functions, same bits).
struct FaceGeomCache
{
    bool ok = false;
    std::vector<Vec3> fC, fS;
    std::vector<double> vol;
    std::vector<int> cfS, cfL; // empty when the report ran on one thread (the serial code needs no lists)
};
#include "pm_planarhost.hpp" // PLANAR stage: face warp, planarising point motion, cuts (geometry: pm_planar.hpp)
// Diagnostics only (PM_STAGE_DUMP=<dir> set): the mesh of a stage written as an OpenFOAM case <dir>/<tag> (binary), to
// measure where in the pipeline a bad cell appears; never changes the mesh
static void stageDump(const PolyMesh& m, const char* tag, const Config& cfg)
{
    const char* d = std::getenv("PM_STAGE_DUMP");
    if (!d) return;
    std::string t;
    for (const char* c = tag; *c; ++c) t += std::isalnum((unsigned char)*c) ? *c : '_';
    writeOpenFoam(m, {}, std::string(d) + "/" + t, cfg.scale, true);
    std::printf("[STAGEDUMP] %s -> %s/%s\n", tag, d, t.c_str());
}
// Diagnostics of the stages (PM_FFDIAG set): face-face topology (OpenFOAM checkFaceFaces) and poor decomposition tets
// Warp attribution (diagnostics full or PM_PROF=2 only; class A: reads the mesh, never changes it): faces above the
// planarity tolerance at the stage marks of ffDiag (POLY end, BL join, after the topological cleanup, after the
// optimiser, ... up to the PLANAR entry), so that the warp PLANAR has to remove can be traced to the dual
// construction or to the later point motion.  Not with PM_PROF=1 (its stage times stay comparable).
static void warpDiag(const PolyMesh& m, const char* tag, const Config& cfg)
{
    static const bool prof2 = [] {
        const char* e = std::getenv("PM_PROF");
        return e && std::atoi(e) >= 2;
    }();
    if ((cfg.diagLight && !prof2) || !cfg.planarFaces || !(cfg.facePlanarTol > 0) || !std::strcmp(tag, "PLANAR")) return;
    ScopedTimer timer_("diagnostics: planar warp count");
    std::vector<double> W;
    const PlanarCount c = planarCount(m, cfg.facePlanarTol, W, nullptr, nullptr, false);
    std::printf("[PLANARDIAG] %s yuz=%zu tolerans=%g ustu=%ld ic_ustu=%ld sinir_ustu=%ld en_kotu=%.6g\n", tag, m.faces.size(), cfg.facePlanarTol, c.above,
                c.kindAbove[0], c.kindAbove[4], c.worst);
}
static void ffDiag(const PolyMesh& m, const char* tag, const Config& cfg)
{
    stageDump(m, tag, cfg);
    warpDiag(m, tag, cfg);
    if (!std::getenv("PM_FFDIAG")) return;
    const pfc::FaceFaceResult r = pfc::checkFaceFaces(int(m.pts.size()), int(m.faces.size()), [&](int f) { return m.faces[f]; });
    QualityTracker T(m, cfg.maxNonOrtho, cfg.maxSkewness);
    const Quality q = T.make();
    std::vector<double> an(T.ang.begin(), T.ang.begin() + m.nInternal()), sk(T.skew.begin(), T.skew.end());
    std::sort(an.begin(), an.end()), std::sort(sk.begin(), sk.end());
    auto pc = [](const std::vector<double>& v, double p) { return v.empty() ? 0.0 : v[std::min(v.size() - 1, size_t(p * double(v.size())))]; };
    double vr = 0;
    for (int f = 0; f < m.nInternal(); ++f)
    {
        const double a = T.vol[m.owner[f]], b = T.vol[m.neigh[f]];
        if (a > 0 && b > 0) vr = std::max(vr, std::max(a / b, b / a));
    }
    const OrthoQuality oq = orthogonalQuality(T, false);
    std::printf("[FFDIAG] %s yuz=%zu cift_alt_kume=%ld ardisik_olmayan=%ld baffle=%ld ayrisim_teti=%d | no p95=%.2f p99=%.2f max=%.2f sk p99=%.3f max=%.3f "
                "vr_max=%.1f oq_min=%.4f\n", tag, m.faces.size(), r.duplicate, r.order, r.baffle, q.nFaceTet, pc(an, 0.95), pc(an, 0.99), an.empty() ? 0 : an.back(),
                pc(sk, 0.99), sk.empty() ? 0 : sk.back(), vr, oq.min);
}

// PM_FFDIAG: the faces with a poor decomposition tet by criterion (face-centre fan owner / neighbour, no shared
// vertex base), kind (core, interface, layer cap, layer side, boundary), size, planar piece or not
static void tetDiag(const PolyMesh& m, const char* tag, const Config& cfg, const std::vector<int>* cellLayer, const std::vector<int>* cellColumn,
                    const std::vector<std::vector<int>>* pieceKeys)
{
    stageDump(m, tag, cfg);
    if (const char* d = std::getenv("PM_STAGE_DUMP"); d && cellLayer)
    {
        std::string t;
        for (const char* c = tag; *c; ++c) t += std::isalnum((unsigned char)*c) ? *c : '_';
        if (FILE* f = std::fopen((std::string(d) + "/" + t + "/cellLayer.txt").c_str(), "w"))
        {
            for (int v : *cellLayer) std::fprintf(f, "%d\n", v);
            std::fclose(f);
        }
    }
    if (!std::getenv("PM_FFDIAG")) return;
    QualityTracker T(m, cfg.maxNonOrtho, cfg.maxSkewness);
    std::set<std::vector<int>> pk;
    if (pieceKeys) pk.insert(pieceKeys->begin(), pieceKeys->end());
    const int nF = int(m.faces.size()), nI = m.nInternal();
    long crit[3] = {0, 0, 0}, kind[5] = {0, 0, 0, 0, 0}, piece = 0, tri = 0, n = 0, onlyC = 0;
    std::map<int, long> sizes;
    const pfc::FaceFaceResult ff = pfc::checkFaceFaces(int(m.pts.size()), nF, [&](int f) { return m.faces[f]; }, true);
    long withFF = 0;
    for (int f = 0; f < nF; ++f)
    {
        const auto& fv = m.faces[f];
        Vec3 C = T.fC[f];
        const Vec3 ro = C - T.cC[m.owner[f]], rn = f < nI ? T.cC[m.neigh[f]] - C : Vec3{};
        bool a = false, b = false;
        for (size_t i = 0; i < fv.size(); ++i)
        {
            const Vec3 nt = cross(m.pts[fv[i]] - C, m.pts[fv[(i + 1) % fv.size()]] - C);
            a = a || dot(nt, ro) <= 0;
            b = b || (f < nI && dot(nt, rn) <= 0);
        }
        const bool c = faceTetBest(m.pts, fv, T.cC[m.owner[f]], f < nI ? &T.cC[m.neigh[f]] : nullptr, mag(T.fS[f]) + 1e-300, 1e-300) <= 0;
        if (!a && !b && !c) continue;
        ++n, crit[0] += a, crit[1] += b, crit[2] += c, onlyC += c && !a && !b;
        kind[planarKind(m, f, cellLayer, cellColumn)]++;
        sizes[int(fv.size())]++;
        tri += fv.size() == 3;
        withFF += ff.flag[f] != 0;
        if (!pk.empty())
        {
            std::vector<int> k = fv;
            std::sort(k.begin(), k.end());
            piece += pk.count(k) != 0;
        }
    }
    std::printf("[TETDIAG] %s kotu_yuz=%ld merkez_yelpaze_sahip=%ld merkez_yelpaze_komsu=%ld ortak_taban_yok=%ld yalniz_taban=%ld | cekirdek=%ld arayuz=%ld "
                "kapak=%ld yan=%ld sinir=%ld | planar_parca=%ld ucgen=%ld yuz_yuz_hatali=%ld | boyut:",
                tag, n, crit[0], crit[1], crit[2], onlyC, kind[0], kind[1], kind[2], kind[3], kind[4], piece, tri, withFF);
    for (auto& [k, v] : sizes) std::printf(" %d:%ld", k, v);
    std::printf("\n");
}

#include "pm_sizehost.hpp" // volume size field on a tet carrier, realised-growth report (uses the types above)
#include "pm_dualhost.hpp" // tet distortion report, dual verification, topological cleanup and smoothing stages
std::vector<std::pair<int,int>> surfaceBL6(const std::vector<pmsf::V3>&,
    const std::vector<std::array<int,3>>&,const std::vector<int>&,const std::vector<char>&,
    const std::vector<uint64_t>&,bool);
#include "pm_surfhost.hpp" // surface size field of the final surface pass: local curvature, in-face growth, proximity
#include "pm_captranshost.hpp" // BL cap -> core transition: seeded offset layer, per-cap report (rules: pm_captrans.hpp)

// [AUTO-BL] local repair of the finished mesh (automatic; called only when the mesh would fail: a layer step turned
// over, invalid faces, or cells beyond maxNonOrtho / maxSkewness; a mesh that passes is never touched).
//  1. layer order: a layer step that the optimisers turned over (the final check reports the mesh invalid) is lifted
//     back along its direction of the join to 10 % of its join length (blLiftTurned: the points above it move with it);
//  2. pm_localrepair.hpp moves the points around the failing faces (pattern search, penalty on the faces beyond the
//     limits).  Constraints: the layer order of every BL column (each step keeps 10 % of its join length along its
//     join direction; a step pointing into the fluid seen from its wall polygon keeps doing so), a displacement bound
//     per layer point (1 x the column height at the join, 3 x for the columns of a stack with an un-raised corner);
//     boundary points are fixed except where every boundary face around them lies in one plane of one non-periodic
//     patch within 0.5 deg: there they slide in that plane by at most 0.5 x their shortest edge (the distance from the
//     wall is then below 0.005 x that edge, less than the facet chord).  Points of cells with a periodic face are fixed.
//  3. margin stage: the faces of the region left in the band above maxNonOrtho - min(3, 0.05 maxNonOrtho) get the
//     target maxNonOrtho - min(8, 0.12 maxNonOrtho), the other faces may not rise more than 0.5 deg; kept only if the
//     worst angle of the region drops by more than 0.5 deg.
// Each step is a candidate: plr::keepRepair on the full check before / after (relative counts); a rejected step puts
// its points back from the undo lists (no copy of the mesh).  Returns what was done; q is the quality as left.
// v33.9 (speed; a mesh that needs no repair is untouched as before):
//  - a first stage refused only by its count of poor decomposition tets is searched once more with the tet test of
//    the final check in the penalty (plr::Params::tetChecker) - before, such a repair was simply rolled back;
//  - open cells are compared at the validity threshold 1e-9 (plr::keepRepair), not at round-off level;
//  - the margin stage is not tried while the mesh still fails after the first stage, its band is read from the face
//    angles of the first check (no second full check), and both searches stop without progress (stallFail / stallWorst);
//  - the search of an input seen before (the junction-thinning pass rebuilding the same mesh) is not repeated
//    (plr::repair memo).  PM_LR_DUMP / PM_LR_STATS / PM_LR_TRACE / PM_LR_NOMEMO: diagnostics (pm_localrepair.hpp).
// v36: stage 2b - failing faces left with every point held by the periodic-cell rule are searched once more with the
//    interior points of those cells released (only when the mesh still fails; PM_LR_NOPERFREE=1 switches it off).
struct AutoRepairInfo
{
    bool ran = false, kept = false, skipped = false;
    int facesBefore = 0, facesAfter = 0, cellsBefore = 0, cellsAfter = 0, invBefore = 0, invAfter = 0;
    double worstBefore = 0, worstAfter = 0, maxSlide = 0;
    long long pointsMoved = 0, slidePoints = 0, regionCells = 0, lifted = 0, turnedBefore = 0, turnedAfter = 0;
    int merged = 0; // collapsed core cells merged into a neighbour (stage 2c)
};
static long long autoBlOverCap(const std::vector<double>& ang, double cap)
{
    long long n = 0;
    for (double a : ang) n += a > cap;
    return n;
}
static plr::CheckCounts autoBlCounts(const Quality& q, const BlJoin* J, const PolyMesh& mesh)
{
    plr::CheckCounts c;
    c.openMax = q.openMax, c.nonOrthMax = q.nonOrthMax, c.orderErr = q.orderErr, c.invalid = q.negVol + q.negPyr, c.badCells = q.nBadCells;
    c.faceTet = q.nFaceTet, c.warp = q.nWarp, c.turned = J ? blOrderBroken(*J, mesh) : 0;
    c.faces = (long long)mesh.faces.size();
    return c;
}
static void autoBlUndo(PolyMesh& mesh, const std::vector<std::pair<int, plr::V>>& undo)
{
    for (auto it = undo.rbegin(); it != undo.rend(); ++it) mesh.pts[it->first] = Vec3{it->second.x, it->second.y, it->second.z};
}
// the cells of 'merges' (removed cell, cell it goes into) become one cell: the faces between them go, cells and internal
// faces are renumbered (upper-triangular order), the boundary faces keep their order and patches.  The points keep
// their numbers (pcm::canMerge: every point is still used).  newId[old cell] = new cell.
static void mergeMeshCells(PolyMesh& pm, const std::vector<std::pair<int, int>>& merges, std::vector<int>& newId)
{
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    const int nC = pcm::cellIds(pm.nCells, merges, newId);
    std::vector<std::pair<uint64_t, int>> key; // (owner, neighbour) of the internal faces that stay, old face
    key.reserve(size_t(nI));
    for (int f = 0; f < nI; ++f)
    {
        const int o = newId[pm.owner[f]], n = newId[pm.neigh[f]];
        if (o != n) key.push_back({uint64_t(uint32_t(std::min(o, n))) << 32 | uint32_t(std::max(o, n)), f});
    }
    std::sort(key.begin(), key.end());
    const int gone = nI - int(key.size());
    FaceList faces;
    faces.reserve(size_t(nF - gone), pm.faces.nodes().size());
    std::vector<int> owner, neigh;
    owner.reserve(size_t(nF - gone)), neigh.reserve(key.size());
    for (auto& k : key)
    {
        const int o = int(k.first >> 32), n = int(uint32_t(k.first));
        std::vector<int> v = pm.faces[k.second].vec();
        if (newId[pm.owner[k.second]] != o) std::reverse(v.begin(), v.end());
        faces.push_back(v), owner.push_back(o), neigh.push_back(n);
    }
    for (int f = nI; f < nF; ++f) faces.push_back(pm.faces[f].vec()), owner.push_back(newId[pm.owner[f]]);
    for (Patch& pa : pm.patches) pa.start -= gone;
    pm.faces = std::move(faces), pm.owner.swap(owner), pm.neigh.swap(neigh), pm.nCells = nC;
}

// the cell data of the join after mergeMeshCells (only core cells are merged: layer 0, no column)
static void blJoinFollowMerge(BlJoin& J, const std::vector<int>& newId, int nCells)
{
    std::vector<int> l(size_t(nCells), 0), k(size_t(nCells), -1);
    for (size_t c = 0; c < newId.size(); ++c) l[newId[c]] = J.cellLayer[c], k[newId[c]] = J.cellColumn[c];
    J.cellLayer.swap(l), J.cellColumn.swap(k);
    for (auto& st : J.stacks)
    {
        if (st.firstCell >= 0) st.firstCell = newId[st.firstCell];
        if (st.coreCell >= 0) st.coreCell = newId[st.coreCell];
    }
}

// Core cells much smaller than a core neighbour (volume ratio above tau; pmv::smallSideCandidates) and core cells
// without a positive volume, each with the neighbour it can go into without harm: the union is one simple closed
// surface, every face of it keeps a valid pyramid, and no face passes the limits (or its present value, if that is
// already beyond them).  Of the neighbours that pass, the one with the largest common area.  One round: the chosen
// pairs have no common neighbour cell, so the test of one is not changed by another; smallest cells first.
static std::vector<std::pair<int, int>> smallCellMerges(const PolyMesh& pm, const QualityTracker& T, const std::vector<char>& isBl, double eps, double tau,
                                                        double maxNonOrtho, double maxSkew, const std::vector<char>& banned, long& nCand)
{
    const int nI = pm.nInternal();
    std::vector<int> cand = pmv::smallSideCandidates(T.vol, pm.owner, pm.neigh, isBl, eps, tau);
    for (int c = 0; c < pm.nCells; ++c)
        if (!(T.vol[c] > 0) && !isBl[c]) cand.push_back(c);
    std::sort(cand.begin(), cand.end());
    cand.erase(std::unique(cand.begin(), cand.end()), cand.end());
    nCand = long(cand.size());
    std::sort(cand.begin(), cand.end(), [&](int a, int b) { return T.vol[a] != T.vol[b] ? T.vol[a] < T.vol[b] : a < b; });
    std::vector<char> locked(size_t(pm.nCells), 0);
    std::vector<std::pair<int, int>> out;
    auto other = [&](int f, int c) { return f >= nI ? -1 : pm.owner[f] == c ? pm.neigh[f] : pm.owner[f]; };
    auto lockedAround = [&](int c) {
        for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
        {
            const int o = other(T.cfList[i], c);
            if (o >= 0 && locked[o]) return true;
        }
        return bool(locked[c]);
    };
    // a and b with their faces as a mesh of two cells (pcm::canMerge)
    auto simple = [&](int a, int b) {
        pcm::SubMesh S;
        S.nCells = 2;
        std::vector<int> inner, outer;
        for (int c : {a, b})
            for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
            {
                const int f = T.cfList[i], o = other(f, c);
                if (o == a || o == b) { if (c == a) inner.push_back(f); }
                else outer.push_back(f);
            }
        for (int f : inner) S.faces.push_back(pm.faces[f].vec()), S.owner.push_back(pm.owner[f] == a ? 0 : 1), S.neigh.push_back(pm.owner[f] == a ? 1 : 0);
        for (int f : outer)
        {
            const int o = pm.owner[f];
            const bool own = o == a || o == b;
            std::vector<int> v = pm.faces[f].vec();
            if (!own) std::reverse(v.begin(), v.end());
            S.faces.push_back(v), S.owner.push_back((own ? o : pm.neigh[f]) == a ? 0 : 1);
        }
        return pcm::canMerge(S, pcm::cellFaces(S), 0, 1);
    };
    auto harmless = [&](int a, int b) {
        const double va = std::max(T.vol[a], 0.0), vb = std::max(T.vol[b], 0.0);
        if (!(va + vb > 0)) return false;
        const Vec3 C = (1.0 / (va + vb)) * (va * T.cC[a] + vb * T.cC[b]);
        for (int c : {a, b})
            for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
            {
                const int f = T.cfList[i], o = other(f, c);
                if (o == a || o == b) continue;
                const double sgn = pm.owner[f] == c ? 1.0 : -1.0;
                const Vec3 S = sgn * T.fS[f];
                const double A = mag(S);
                if (!(dot(S, T.fC[f] - C) > 0)) return false;
                if (o < 0) continue; // (skewness of a boundary face: seen by the full check)
                const Vec3 d = T.cC[o] - C;
                const double dS = dot(d, S);
                const double ang = std::acos(std::max(-1.0, std::min(1.0, dS / (mag(d) * A + 1e-300)))) * 180.0 / M_PI;
                if (ang > std::max(maxNonOrtho, T.ang[f])) return false;
                const Vec3 sv = T.fC[f] - (C + (dot(T.fC[f] - C, S) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
                const Vec3 h = unit(sv);
                double fd = 0.2 * mag(d) + 1e-300;
                for (int v : pm.faces[f]) fd = std::max(fd, std::abs(dot(h, pm.pts[v] - T.fC[f])));
                if (mag(sv) / fd > std::max(maxSkew, T.skew[f])) return false;
                // interpolation weight of the face (distances of the two centres along its normal; checkMesh limit 0.05)
                auto weight = [&](const Vec3& c0) {
                    const double x = std::abs(dot(S, T.fC[f] - c0)), y = std::abs(dot(S, T.cC[o] - T.fC[f]));
                    return std::min(x, y) / (x + y + 1e-300);
                };
                if (weight(C) < std::min(0.05, weight(T.cC[c]))) return false;
            }
        return true;
    };
    for (int a : cand)
    {
        if (banned[a] || lockedAround(a)) continue;
        std::map<int, double> area;
        for (int i = T.cfStart[a]; i < T.cfStart[a + 1]; ++i)
        {
            const int o = other(T.cfList[i], a);
            if (o >= 0 && !isBl[o]) area[o] += mag(T.fS[T.cfList[i]]);
        }
        std::vector<std::pair<double, int>> nb;
        for (auto& k : area) nb.push_back({-k.second, k.first});
        std::sort(nb.begin(), nb.end());
        for (auto& k : nb)
        {
            const int b = k.second;
            if (lockedAround(b) || !harmless(a, b) || !simple(a, b)) continue;
            out.push_back({a, b});
            for (int c : {a, b})
                for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                {
                    const int o = other(T.cfList[i], c);
                    if (o >= 0) locked[o] = 1;
                }
            locked[a] = locked[b] = 1;
            break;
        }
    }
    return out;
}

// cellMap (optional): filled when cells were merged (stage 2c): cellMap[old cell] = new cell; empty otherwise.  The cell
// data of J follow here, the caller's own cell data are the caller's.
static AutoRepairInfo autoBlLocalRepair(PolyMesh& mesh, BlJoin* J, const Config& cfg, Quality& q, std::vector<int>* cellMap = nullptr)
{
    ScopedTimer timer_("AUTO-BL local repair");
    AutoRepairInfo info;
    int nF = int(mesh.faces.size()), nI = mesh.nInternal(); // (stage 2c changes them)
    plr::CheckCounts c0 = autoBlCounts(q, J, mesh);
    const double cap = cfg.maxNonOrthoCap;
    if (cap > 0 && q.nonOrthMax > cap)
    {
        std::vector<double> ang0;
        checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness, &ang0);
        c0.overCap = autoBlOverCap(ang0, cap);
    }
    info.turnedBefore = c0.turned;
    std::vector<int> bad;
    for (int f = 0; f < nF && f < int(q.badFace.size()); ++f)
        if (q.badFace[f]) bad.push_back(f);
    if (bad.empty() && c0.turned == 0)
    {
        if (!q.valid() || q.nBadCells > 0)
            std::printf("[AUTO-BL] local repair: the mesh fails but no face is flagged (open cells / face order / cell volume only): nothing to repair\n");
        return info;
    }
    // a failing set this large is not a local defect: the repair is not tried (its cost grows with the set)
    if (bad.size() > size_t(std::max(20000, nF / 50)))
    {
        info.skipped = true;
        std::printf("[AUTO-BL] local repair: %zu failing faces (more than max(20000, faces / 50)): not a local defect, not tried\n", bad.size());
        return info;
    }
    info.ran = true;
    info.facesBefore = q.nNonOrtho + q.nSkew, info.cellsBefore = q.nBadCells, info.invBefore = q.negVol + q.negPyr, info.worstBefore = q.nonOrthMax;
    // ---- 1. turned-over layer steps
    std::vector<std::pair<int, plr::V>> undoLift;
    if (J && c0.turned > 0)
    {
        std::vector<int> list;
        blOrderBroken(*J, mesh, &list);
        for (int ei : list)
            for (int k = 0; k <= J->ent[ei].nmax; ++k)
            {
                const Vec3& x = mesh.pts[J->ent[ei].lev[k]];
                undoLift.push_back({J->ent[ei].lev[k], plr::V{x.x, x.y, x.z}});
            }
        std::vector<char> dummy(mesh.pts.size(), 0);
        info.lifted = blLiftTurned(*J, mesh, dummy);
    }
    // ---- boundary points: fixed, or sliding in the plane of a planar neighbourhood (compact: boundary points only)
    std::vector<char> fixed(mesh.pts.size(), 0);
    std::vector<int> bIdx(mesh.pts.size(), -1), bPts; // boundary point -> compact index; the boundary points in first-seen order
    std::vector<int> bPatch;
    std::vector<Vec3> bN;
    std::vector<double> bCos;
    for (int p = 0; p < int(mesh.patches.size()); ++p)
    {
        const Patch& pa = mesh.patches[p];
        const bool periodic = pa.partner >= 0 || pa.link >= 0;
        for (int f = pa.start; f < pa.start + pa.size; ++f)
        {
            Vec3 C, S;
            faceGeom(mesh.pts, mesh.faces[f], C, S);
            const double m = mag(S);
            const Vec3 n = m > 0 ? (1.0 / m) * S : Vec3{};
            for (int v : mesh.faces[f])
            {
                if (bIdx[v] < 0)
                {
                    bIdx[v] = int(bPatch.size()), bPts.push_back(v), bPatch.push_back(periodic ? -2 : p), bN.push_back(n), bCos.push_back(1.0);
                    fixed[v] = 2;
                }
                else
                {
                    const int b = bIdx[v];
                    if (bPatch[b] != p || periodic) bPatch[b] = -2;
                    bCos[b] = std::min(bCos[b], dot(n, bN[b]));
                }
            }
        }
    }
    std::vector<int> perHeld; // interior points of the cells with a periodic face
    for (int p = 0; p < int(mesh.patches.size()); ++p)
    {
        const Patch& pa = mesh.patches[p];
        if (!(pa.partner >= 0 || pa.link >= 0)) continue;
        std::vector<char> cellP(mesh.nCells, 0);
        for (int f = pa.start; f < pa.start + pa.size; ++f) cellP[mesh.owner[f]] = 1;
        for (int f = 0; f < nF; ++f)
            if (cellP[mesh.owner[f]] || (f < nI && cellP[mesh.neigh[f]]))
                for (int v : mesh.faces[f])
                {
                    if (fixed[v] == 0) perHeld.push_back(v); // an interior point, fixed only by this rule (see stage 2b)
                    fixed[v] = 1;
                }
    }
    std::unordered_map<int, plr::V> slide;
    const double cosTol = 0.99996192306417128; // cos 0.5 deg (a literal: the same on every platform)
    for (size_t b0 = 0; b0 < bPts.size(); ++b0)
    {
        const int v = bPts[b0], b = int(b0);
        if (fixed[v] != 2) continue;
        if (bPatch[b] < 0 || !(bCos[b] >= cosTol) || !(mag(bN[b]) > 0.5)) fixed[v] = 1;
        else
        {
            slide[v] = plr::V{bN[b].x, bN[b].y, bN[b].z};
            if (bCos[b] >= 1.0 - 1e-10) fixed[v] = 3; // exactly planar wall: the layer column may move as a whole (pm_localrepair.hpp)
        }
    }
    // ---- layer order constraints and displacement bounds of the BL columns
    std::vector<plr::OrderCon> cons;
    if (J)
    {
        std::vector<char> wedgeEnt(J->ent.size(), 0);
        for (const BlJoin::Stack& st : J->stacks)
        {
            bool unraised = false;
            for (int ei : st.ents) unraised = unraised || ei < 0 || J->ent[ei].nmax == 0;
            if (unraised)
                for (int ei : st.ents)
                    if (ei >= 0) wedgeEnt[ei] = 1;
        }
        for (size_t ei = 0; ei < J->ent.size(); ++ei)
        {
            const BlEntity& e = J->ent[ei];
            if (e.lev.empty() || e.lev[0] < 0) continue;
            double height = 0;
            for (int k = 1; k <= e.nmax; ++k) height += mag(J->startPos[e.lev[k]] - J->startPos[e.lev[k - 1]]);
            for (int k = 1; k <= e.nmax; ++k)
            {
                plr::OrderCon c;
                c.lo = e.lev[k - 1], c.hi = e.lev[k];
                const Vec3 u = J->startPos[c.hi] - J->startPos[c.lo];
                if (!(dot(u, u) > 0)) continue;
                c.u = plr::V{u.x, u.y, u.z};
                c.minDot = std::min(0.1 * dot(u, u), dot(mesh.pts[c.hi] - mesh.pts[c.lo], u));
                c.rMax = (wedgeEnt[ei] ? 3.0 : 1.0) * height;
                c.x0 = plr::V{J->startPos[c.hi].x, J->startPos[c.hi].y, J->startPos[c.hi].z};
                cons.push_back(c);
            }
        }
        // a step pointing into the fluid seen from its wall polygon keeps doing so
        for (const BlJoin::Stack& st : J->stacks)
        {
            if (st.wallPts.size() < 3) continue;
            std::vector<Vec3> wp;
            std::vector<int> wi;
            for (int id : st.wallPts) wi.push_back(int(wp.size())), wp.push_back(J->startPos[id]);
            Vec3 C, Sv;
            faceGeom(wp, wi, C, Sv);
            if (!(mag(Sv) > 0)) continue;
            const Vec3 nIn = (-1.0 / mag(Sv)) * Sv;
            for (int ei : st.ents)
            {
                if (ei < 0) continue;
                const BlEntity& e = J->ent[ei];
                if (e.lev.empty() || e.lev[0] < 0) continue;
                for (int k = 1; k <= e.nmax; ++k)
                {
                    const double now = dot(mesh.pts[e.lev[k]] - mesh.pts[e.lev[k - 1]], nIn);
                    if (!(now > 0)) continue;
                    plr::OrderCon c;
                    c.lo = e.lev[k - 1], c.hi = e.lev[k], c.u = plr::V{nIn.x, nIn.y, nIn.z};
                    c.minDot = std::min(now, 0.05 * mag(J->startPos[c.hi] - J->startPos[c.lo]));
                    cons.push_back(c);
                }
            }
        }
    }
    // the faces of the lifted columns' cells are failing faces too (their cells changed)
    if (!undoLift.empty())
    {
        std::unordered_map<int, char> liftPt;
        for (auto& u : undoLift) liftPt[u.first] = 1;
        for (int f = 0; f < nF; ++f)
            for (int v : mesh.faces[f])
                if (liftPt.count(v)) { bad.push_back(f); break; }
        std::sort(bad.begin(), bad.end());
        bad.erase(std::unique(bad.begin(), bad.end()), bad.end());
    }
    const double mTarget = std::min(2.0, 0.03 * cfg.maxNonOrtho), mBand = std::min(3.0, 0.05 * cfg.maxNonOrtho),
                 mMargin = std::min(8.0, 0.12 * cfg.maxNonOrtho);
    plr::Params P;
    P.maxNonOrtho = cfg.maxNonOrtho, P.maxSkew = cfg.maxSkewness, P.signedCentre = g_dual.signedCentre;
    P.maxPasses = 100, P.rings = 1, P.margin = mTarget;
    // a search without progress gives up (v33.9): while the region fails, 25 passes in a row without a lower count of
    // invalid / beyond-limit faces; in the margin stage (region within the limits), 3 passes in a row without 0.01 deg
    // off its worst angle.  (Measured on keskin_kama / kanat: the count of a failing region still creeps down for
    // 50 - 70 passes; stopping after 5 flat passes left 10 - 25 % more failing faces.)
    P.stallFail = 25;
    P.capAngle = cap, P.capWeight = 1000;
    // ---- 2. first stage
    plr::Report R = plr::repair(mesh.pts, mesh.faces, mesh.owner, mesh.neigh, mesh.nCells, fixed, cons, bad, P, &slide);
    info.regionCells = R.regionCells;
    if (R.stalled)
        std::printf("[AUTO-BL] local repair: the search stopped after %d passes (25 passes without fewer failing faces in the region: %d left)\n", R.passes,
                    int(R.left.size()));
    std::vector<double> ang1; // face angles of the check (the band of the margin stage is read from them)
    Quality q1 = checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness, &ang1);
    plr::CheckCounts c1 = autoBlCounts(q1, J, mesh);
    if (cap > 0) c1.overCap = autoBlOverCap(ang1, cap);
    bool keep1 = plr::keepRepair(c0, c1);
    // refused only by the count of poor decomposition tets: the search is run once more from the same start with the
    // tet test of the final check in its penalty (plr::Params::tetChecker), and that result is the candidate
    if (!keep1 && plr::refusedByTetsOnly(c0, c1))
    {
        std::printf("[AUTO-BL] local repair: first search refused by its poor decomposition tets (%lld -> %lld; cells beyond the limits %lld -> %lld): "
                    "searched again with these faces penalised\n", c0.faceTet, c1.faceTet, c0.badCells, c1.badCells);
        autoBlUndo(mesh, R.undo);
        P.tetChecker = true;
        R = plr::repair(mesh.pts, mesh.faces, mesh.owner, mesh.neigh, mesh.nCells, fixed, cons, bad, P, &slide);
        info.regionCells = R.regionCells;
        q1 = checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness, &ang1);
        c1 = autoBlCounts(q1, J, mesh);
        if (cap > 0) c1.overCap = autoBlOverCap(ang1, cap);
        keep1 = plr::keepRepair(c0, c1);
    }
    std::printf("[AUTO-BL] local repair: %zu failing faces%s -> region of %lld cells, %lld points moved; turned-over layer steps %lld -> %lld, "
                "invalid faces %lld -> %lld, cells beyond the limits %lld -> %lld, faces beyond the limits %d -> %d, non-orthogonality max %.2f -> %.2f, "
                "poor decomposition tets %lld -> %lld, warped faces %lld -> %lld: %s\n",
                bad.size(), undoLift.empty() ? "" : (" (" + std::to_string(info.lifted) + " columns lifted back first)").c_str(), R.regionCells,
                R.pointsMoved, c0.turned, c1.turned, c0.invalid, c1.invalid, c0.badCells, c1.badCells, info.facesBefore, q1.nNonOrtho + q1.nSkew,
                c0.nonOrthMax, c1.nonOrthMax, c0.faceTet, c1.faceTet, c0.warp, c1.warp, keep1 ? "kept" : "rolled back");
    if (cap > 0)
        std::printf("[AUTO-BL] local repair, hard angle cap %.1f deg: faces above it %lld -> %lld, largest skewness of the region %.3f -> %.3f\n", cap,
                    c0.overCap, c1.overCap, R.skewBefore, R.skewAfter);
    // ---- 2b. (v36) failing faces held by the periodic-cell rule.  Every point of a cell with a periodic face is fixed
    //         above, so a failing face whose two cells are such cells (or made only of their points: the small cell
    //         squeezed between two cells on the periodic patch) has no movable point at all and survives any number of
    //         passes - measured: the 1 - 2 invalid faces left on aerojet_kaba_bl and on aerojet_bl with reserved parallel
    //         insertion, docs/yerel_onarim_periyodik.md.  Only where the mesh still fails after the first stage AND a
    //         cell of a failing face has such a point: the INTERIOR points of those cells are released (the points on
    //         the periodic patches and every other boundary point stay as they were, so the two patches still match
    //         point by point; the layer-order constraints and bounds hold as before) and the faces still failing are
    //         searched once more from the present state (first stage kept), or the first stage is searched again from
    //         its start (first stage rolled back).  Kept by the same rule as every step.  PM_LR_NOPERFREE=1: off.
    if (!perHeld.empty() && (!keep1 || !q1.valid() || q1.nBadCells > 0 || c1.turned > 0) && !std::getenv("PM_LR_NOPERFREE"))
    {
        std::vector<int> left;
        if (keep1)
        {
            for (int f = 0; f < nF && f < int(q1.badFace.size()); ++f)
                if (q1.badFace[f]) left.push_back(f);
        }
        else left = bad;
        std::vector<char> held(mesh.pts.size(), 0);
        for (int v : perHeld) held[v] = 1;
        if (plr::heldTouch(mesh.faces, mesh.owner, mesh.neigh, mesh.nCells, left, held))
        {
            std::vector<char> fixedR = fixed;
            const long long nRel = plr::releaseHeld(fixedR, held);
            if (!keep1) autoBlUndo(mesh, R.undo); // back to the start of the first stage (the lifted columns stay lifted)
            plr::Report Rp = plr::repair(mesh.pts, mesh.faces, mesh.owner, mesh.neigh, mesh.nCells, fixedR, cons, left, P, &slide);
            std::vector<double> angP;
            Quality qp = checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness, &angP);
            plr::CheckCounts cp = autoBlCounts(qp, J, mesh);
            if (cap > 0) cp.overCap = autoBlOverCap(angP, cap);
            const plr::CheckCounts& cb = keep1 ? c1 : c0;
            const bool keepP = plr::keepRepair(cb, cp);
            std::printf("[AUTO-BL] local repair, periodic-cell stage: %zu failing faces %s, with points held because their cell has a periodic face -> "
                        "%lld interior points of such cells released, region of %lld cells, %lld points moved; invalid faces %lld -> %lld, cells beyond the "
                        "limits %lld -> %lld, non-orthogonality max %.2f -> %.2f, poor decomposition tets %lld -> %lld: %s\n",
                        left.size(), keep1 ? "left by the first stage" : "(first stage rolled back)", nRel, Rp.regionCells, Rp.pointsMoved, cb.invalid,
                        cp.invalid, cb.badCells, cp.badCells, cb.nonOrthMax, cp.nonOrthMax, cb.faceTet, cp.faceTet, keepP ? "kept" : "rolled back");
            if (!keepP) autoBlUndo(mesh, Rp.undo); // (first stage rolled back: the mesh is at its start again; undone once more below, same values)
            else
            {
                if (keep1)
                {
                    // one undo list: rolled back in reverse order, the start positions of the first stage are written last
                    std::unordered_map<int, char> seen;
                    for (auto& u : R.undo) seen[u.first] = 1;
                    for (auto& u : Rp.undo) R.pointsMoved += !seen.count(u.first);
                    R.undo.insert(R.undo.end(), Rp.undo.begin(), Rp.undo.end());
                    R.maxSlide = std::max(R.maxSlide, Rp.maxSlide);
                }
                else R = std::move(Rp), info.regionCells = R.regionCells;
                q1 = std::move(qp), ang1.swap(angP), c1 = cp, keep1 = true;
            }
        }
    }
    // ---- 2c. invalid faces that no movement of points mends: a collapsed cell (two faces on three points, or a sliver a
    //         thousand times smaller than its neighbours) is merged into a neighbour and the points around it are
    //         searched again (pm_cellmerge.hpp).  Only while the mesh is INVALID, never a layer cell, kept by the same
    //         rule as every step.  PM_LR_NOMERGE=1: off.
    if (cellMap) cellMap->clear();
    const Quality& qNow = keep1 ? q1 : q;
    if (cellMap && qNow.negVol + qNow.negPyr + qNow.nFewFaces > 0 && !std::getenv("PM_LR_NOMERGE"))
    {
        if (!keep1) autoBlUndo(mesh, R.undo), R.undo.clear(), R.pointsMoved = 0, R.maxSlide = 0;
        std::vector<int> left, must, nFc(size_t(mesh.nCells), 0);
        for (int f = 0; f < nF; ++f)
        {
            ++nFc[mesh.owner[f]];
            if (f < nI) ++nFc[mesh.neigh[f]];
        }
        for (int f = 0; f < nF && f < int(qNow.badFace.size()); ++f)
        {
            const bool few = nFc[mesh.owner[f]] < 4 || (f < nI && nFc[mesh.neigh[f]] < 4);
            if (qNow.badFace[f] || few) left.push_back(f);
            if (qNow.badFace[f] == 2 || few) must.push_back(f);
        }
        std::vector<char> keepCell(size_t(mesh.nCells), 0);
        if (J)
            for (int c = 0; c < mesh.nCells; ++c) keepCell[c] = J->cellLayer[c] > 0;
        std::vector<char> held(mesh.pts.size(), 0);
        for (int v : perHeld) held[v] = 1;
        std::vector<char> fixedR = fixed;
        plr::releaseHeld(fixedR, held);
        const pcm::Result M = pcm::run(mesh.pts, mesh.faces, mesh.owner, mesh.neigh, mesh.nCells, keepCell, fixedR, cons, slide, left, must, P);
        if (M.merges.empty())
            std::printf("[AUTO-BL] local repair, cell-merge stage: %zu invalid faces in %d places, %d merges tried: none helps\n", must.size(), M.clusters,
                        M.trials);
        else
        {
            PolyMesh before;
            before.faces = mesh.faces, before.owner = mesh.owner, before.neigh = mesh.neigh, before.patches = mesh.patches, before.nCells = mesh.nCells;
            std::vector<std::pair<int, plr::V>> undoM;
            for (auto& m : M.moved)
            {
                const Vec3& x = mesh.pts[m.first];
                undoM.push_back({m.first, plr::V{x.x, x.y, x.z}});
                mesh.pts[m.first] = Vec3{m.second.x, m.second.y, m.second.z};
            }
            std::vector<int> newId;
            mergeMeshCells(mesh, M.merges, newId);
            std::vector<double> angM;
            Quality qm = checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness, &angM);
            plr::CheckCounts cm = autoBlCounts(qm, J, mesh);
            if (cap > 0) cm.overCap = autoBlOverCap(angM, cap);
            const plr::CheckCounts cb = keep1 ? c1 : c0;
            const bool keepM = qm.nFewFaces <= qNow.nFewFaces && plr::keepRepair(cb, cm);
            std::printf("[AUTO-BL] local repair, cell-merge stage: %zu invalid faces in %d places, %d merges tried -> %zu collapsed core cells merged into a "
                        "neighbour, %zu points moved; invalid faces %lld -> %lld, cells with fewer than 4 faces %d -> %d, cells beyond the limits %lld -> "
                        "%lld, non-orthogonality max %.2f -> %.2f, poor decomposition tets %lld -> %lld: %s\n",
                        must.size(), M.clusters, M.trials, M.merges.size(), M.moved.size(), cb.invalid, cm.invalid, qNow.nFewFaces, qm.nFewFaces, cb.badCells,
                        cm.badCells, cb.nonOrthMax, cm.nonOrthMax, cb.faceTet, cm.faceTet, keepM ? "kept" : "rolled back");
            if (!keepM)
            {
                autoBlUndo(mesh, undoM);
                mesh.faces = std::move(before.faces), mesh.owner.swap(before.owner), mesh.neigh.swap(before.neigh);
                mesh.patches.swap(before.patches), mesh.nCells = before.nCells;
            }
            else
            {
                if (J) blJoinFollowMerge(*J, newId, mesh.nCells);
                nF = int(mesh.faces.size()), nI = mesh.nInternal();
                std::unordered_map<int, char> seen;
                for (auto& u : R.undo) seen[u.first] = 1;
                for (auto& u : undoM) R.pointsMoved += !seen.count(u.first);
                R.undo.insert(R.undo.end(), undoM.begin(), undoM.end());
                // the faces around which the margin stage looks: numbered anew
                std::vector<char> pt(mesh.pts.size(), 0);
                for (int f : bad)
                    if (f < int(before.faces.size()))
                        for (int v : before.faces[f]) pt[v] = 1;
                bad.clear();
                for (int f = 0; f < nF; ++f)
                {
                    bool all = true;
                    for (int v : mesh.faces[f]) all = all && pt[v];
                    if (all) bad.push_back(f);
                }
                info.merged = int(M.merges.size());
                q1 = std::move(qm), ang1.swap(angM), c1 = cm, keep1 = true;
                *cellMap = std::move(newId);
            }
        }
    }
    if (!keep1)
    {
        autoBlUndo(mesh, R.undo);
        autoBlUndo(mesh, undoLift);
        info.facesAfter = info.facesBefore, info.cellsAfter = info.cellsBefore, info.invAfter = info.invBefore, info.worstAfter = info.worstBefore;
        info.turnedAfter = c0.turned;
        return info;
    }
    info.kept = true;
    info.pointsMoved = R.pointsMoved, info.maxSlide = R.maxSlide;
    std::unordered_map<int, char> movedPts;
    for (auto& u : R.undo) movedPts[u.first] = 1;
    for (auto& u : undoLift) movedPts[u.first] = 1;
    for (auto& kv : movedPts) info.slidePoints += fixed[kv.first] >= 2;
    q = std::move(q1);
    // ---- 3. margin stage: the region's faces in the band just below the limit (the points of stage 2 are not yet in
    //         movedPts; c1 is the state after stage 1)
    std::vector<int> band;
    const bool fails1 = !q.valid() || q.nBadCells > 0 || c1.turned > 0;
    if (!fails1)
    {
        std::vector<char> near(mesh.nCells, 0);
        for (int f : bad)
        {
            near[mesh.owner[f]] = 1;
            if (f < nI) near[mesh.neigh[f]] = 1;
        }
        for (int r = 0; r < 2; ++r)
        {
            std::vector<char> nx = near;
            for (int f = 0; f < nI; ++f)
                if (near[mesh.owner[f]] || near[mesh.neigh[f]]) nx[mesh.owner[f]] = nx[mesh.neigh[f]] = 1;
            near.swap(nx);
        }
        // the faces a check at the limit maxNonOrtho - mBand flags as non-orthogonal (badFace 1: both face pyramids
        // valid, angle above that limit) - read from the angles of the check just made (same mesh, same values)
        // instead of a second full check
        for (int f = 0; f < nI; ++f)
            if (q.badFace[f] != 2 && ang1[f] > cfg.maxNonOrtho - mBand && (near[mesh.owner[f]] || near[mesh.neigh[f]])) band.push_back(f);
    }
    // the mesh still fails after the first stage (it goes on to the junction-thinning pass or fails the final check):
    // a margin below the limit is of no use there, and its search over the many faces of a failing region is the
    // expensive one - not tried
    if (fails1) std::printf("[AUTO-BL] local repair, margin stage: not tried (the mesh still fails after the first stage)\n");
    if (band.size() > 2000) // a margin over thousands of faces is a global task (the global optimisers' job): not tried
    {
        std::printf("[AUTO-BL] local repair, margin stage: %zu region faces above %.1f deg (more than 2000): not tried\n", band.size(),
                    cfg.maxNonOrtho - mBand);
        band.clear();
    }
    if (!band.empty())
    {
        plr::Params P2 = P;
        P2.margin = mMargin, P2.keepBelow = true, P2.maxPasses = 30, P2.stallWorst = 3;
        const plr::Report R2 = plr::repair(mesh.pts, mesh.faces, mesh.owner, mesh.neigh, mesh.nCells, fixed, cons, band, P2, &slide);
        bool ok2 = R2.worstAfter < R2.worstBefore - 0.5;
        Quality q2;
        if (ok2)
        {
            q2 = checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness);
            const plr::CheckCounts b = autoBlCounts(q2, J, mesh);
            ok2 = (b.openMax < 1e-9 || b.openMax <= c1.openMax) && b.orderErr <= c1.orderErr && b.turned <= c1.turned && b.invalid <= c1.invalid && b.badCells <= c1.badCells &&
                  b.faceTet <= 2 * c1.faceTet + 10 && b.warp <= 2 * c1.warp + 10;
        }
        std::printf("[AUTO-BL] local repair, margin stage: %zu region faces above %.1f deg -> %lld points moved, worst angle of the region %.2f -> %.2f: %s\n",
                    band.size(), cfg.maxNonOrtho - mBand, R2.pointsMoved, R2.worstBefore, R2.worstAfter, ok2 ? "kept" : "rolled back");
        if (!ok2) autoBlUndo(mesh, R2.undo);
        else
        {
            q = std::move(q2);
            for (auto& u : R2.undo)
                if (!movedPts.count(u.first)) movedPts[u.first] = 1, ++info.pointsMoved, info.slidePoints += fixed[u.first] >= 2;
            info.maxSlide = std::max(info.maxSlide, R2.maxSlide);
        }
    }
    info.facesAfter = q.nNonOrtho + q.nSkew, info.cellsAfter = q.nBadCells, info.invAfter = q.negVol + q.negPyr, info.worstAfter = q.nonOrthMax;
    info.turnedAfter = J ? blOrderBroken(*J, mesh) : 0;
    std::printf("[AUTO-BL] local repair result: %lld points moved (%lld sliding on planar boundary, largest slide %.3g), cells beyond the limits %d -> %d, "
                "invalid faces %d -> %d, non-orthogonality max %.2f -> %.2f\n", info.pointsMoved, info.slidePoints, info.maxSlide, info.cellsBefore,
                info.cellsAfter, info.invBefore, info.invAfter, info.worstBefore, info.worstAfter);
    return info;
}

// Orthogonal-quality polish (BL-first runs): the cells whose polyhedral orthogonal quality is below 'target' and
// their neighbours are relaxed with the point-relocation optimiser, the face-pyramid term raised to 'target'.
// Candidate with rollback: the caller keeps the result only if nothing got worse.  Returns the number of moved points.
// 'live': the tracker of the running stage (see optimizeQuality); the per-cell orthogonal quality of every sweep is
// then the tracker's (orthoCells: the values of orthogonalQuality, renewed only around the moved points).
static int polishOrthogonal(PolyMesh& pm, const Config& cfg, const std::vector<char>* protectedPts, double target, int sweeps,
                            QualityTracker* live = nullptr)
{
    ScopedTimer timer_("orthogonal quality polish");
    const int nF = int(pm.faces.size()), nI = pm.nInternal(), nP = int(pm.pts.size()), nC = pm.nCells;
    std::unique_ptr<QualityTracker> own;
    if (live) live->sync(), live->setLimits(cfg.maxNonOrtho, cfg.maxSkewness);
    else own.reset(new QualityTracker(pm, cfg.maxNonOrtho, cfg.maxSkewness));
    QualityTracker& T = live ? *live : *own;
    QualityOptimizer opt(pm, T, cfg.maxNonOrtho, cfg.maxSkewness);
    opt.pyrMin = target, opt.tetWeight = 0.05;
    T.lenBegin(); // free points and shortest edges of the active points as in optimizeQuality (positions at the start)
    int total = 0;
    std::vector<char>& act = T.actMark;
    std::vector<char> in(nC, 0);
    std::vector<int> inList, active;
    for (int it = 0; it < sweeps; ++it)
    {
        const std::vector<double>& oqCell = T.orthoCells(); // T is up to date: built or synchronised above, updated after every sweep
        // the cells below the target and their face neighbours (the cells of every internal face with a side below the
        // target), then the free points of their faces: the same sets as the scans over all faces, found from the cells
        // below the target; 'active' is sorted, so the order of collection does not matter
        inList.clear(), active.clear();
        auto addIn = [&](int c) {
            if (!in[c]) in[c] = 1, inList.push_back(c);
        };
        for (int c = 0; c < nC; ++c)
            if (oqCell[c] < target)
            {
                addIn(c);
                for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                {
                    const int f = T.cfList[i];
                    if (f < nI) addIn(pm.owner[f] == c ? pm.neigh[f] : pm.owner[f]);
                }
            }
        for (int c : inList)
            for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                for (int v : pm.faces[T.cfList[i]])
                    if (!act[v] && T.freePoint(v, protectedPts)) act[v] = 1, active.push_back(v);
        for (int c : inList) in[c] = 0;
        for (int v : active) act[v] = 0;
        std::sort(active.begin(), active.end());
        if (active.empty()) break;
        T.lenFor(active);
        const int moved = opt.sweep(active, T.lenC);
        total += moved;
        T.lenRecordMoves(opt.movedPts);
        T.optInSweep = opt.stamped; // the cells of these points carry the times of their visits already
        T.update(opt.movedPts, true);
        T.optInSweep = false;
        if (!moved) break;
    }
    if (profTimers())
    {
        std::printf("[PROF] m polishOrthogonal/ziyaret (izleyici toplami) ziyaret=%ld atlanan=%ld sifir=%ld adimsiz=%ld tasinan=%ld kayit=%zu\n", T.optVisits,
                    T.optSkipped, T.optZero, T.optStuck, T.optMoved, T.optRecs.size());
        std::printf("[PROF] m polishOrthogonal/supurme supurme=%ld nokta=%ld bagimlilik_s=%.3f sirali_kosu_s=%.3f ziyaret_s(is parcaciklari toplami)=%.3f\n",
                    opt.profSweeps, opt.profItems, opt.profDag, opt.profRun, opt.profVisit);
    }
    return total;
}

// Real cell volumes (same face centre / area as checkQuality: faceGeom) and the neighbour volume transition.
static std::string reportInterface(const PolyMesh&, const std::vector<char>&, const std::vector<double>&, const std::vector<Vec3>&, const std::vector<Vec3>&, double,
                                   const std::vector<int>*, const std::vector<int>*);
static pmv::Stats volumeTransition(const PolyMesh& pm, const std::vector<char>& isBl, const Config& cfg, std::vector<double>* volOut,
                                   std::string* ifaceJson = nullptr, bool defDiff = false, FaceGeomCache* keep = nullptr)
{
    const int nF = int(pm.faces.size());
    std::vector<Vec3> fC(nF), fS(nF);
    const int nT = ompThreadsFor(nF);
    (void)nT;
    {
        ParScope ps(nF);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int f = 0; f < nF; ++f) pmv::faceCentreArea(pm.pts, pm.faces[f], fC[f], fS[f]); // signed fan weights (checker's definition)
    }
    // several threads: the cell -> faces lists (ascending) give the cell sums in parallel with the order of the face loop
    std::vector<int> cfS, cfL;
    ScopedTimer tVol("VT: cell volumes");
    if (nT > 1) cellFacesAscending(pm, cfS, cfL);
    std::vector<double> vol = nT > 1 ? pmv::cellVolumesCsr(pm.nCells, pm.owner, fC, fS, cfS, cfL, nT)
                                     : pmv::cellVolumes(pm.nCells, pm.owner, pm.neigh, fC, fS);
    tVol.done();
    ScopedTimer tDef("VT: face geometry comparison (defDiff)");
    if (defDiff)
    {
        // the same volumes with the optimiser's face centre (faceGeom, unsigned fan weights): how far the two definitions differ
        std::vector<Vec3> gC(nF), gS(nF);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int f = 0; f < nF; ++f) faceGeom(pm.pts, pm.faces[f], gC[f], gS[f]);
        const std::vector<double> v2 = nT > 1 ? pmv::cellVolumesCsr(pm.nCells, pm.owner, gC, gS, cfS, cfL, nT)
                                              : pmv::cellVolumes(pm.nCells, pm.owner, pm.neigh, gC, gS);
        long nFace = 0, nCell = 0;
        double dMax = 0;
#pragma omp parallel for num_threads(nT) schedule(static) reduction(+ : nFace)
        for (int f = 0; f < nF; ++f) nFace += mag(gC[f] - fC[f]) > 1e-12 * std::sqrt(mag(fS[f]) + 1e-300);
#pragma omp parallel for num_threads(nT) schedule(static) reduction(+ : nCell) reduction(max : dMax)
        for (int c = 0; c < pm.nCells; ++c)
        {
            const double d = std::abs(v2[c] - vol[c]) / std::max(std::abs(vol[c]), 1e-300);
            dMax = std::max(dMax, d), nCell += d > 1e-12;
        }
        std::printf("[VOLRATIO] tanim yuz_merkezi=isaretli_yelpaze_alani (denetci ile ayni) | iyilestirici faceGeom (isaretsiz agirlik) ile fark: merkezi "
                    "farkli yuz=%ld / %d, hacmi farkli hucre=%ld / %d, en buyuk bagil hacim farki=%.3e\n", nFace, nF, nCell, pm.nCells, dMax);
    }
    tDef.done();
    double vSum = 0;
    for (double v : vol) vSum += v;
    // eps of the ratio guard: a volume.  Default relative to the mean cell volume, so that mm and m models decide alike
    const double eps = cfg.volumeRatioEps > 0 ? cfg.volumeRatioEps : 1e-12 * std::abs(vSum) / std::max(1, pm.nCells);
    ScopedTimer tSt("VT: computeStats");
    pmv::Stats st = pmv::computeStats(vol, pm.owner, pm.neigh, isBl, eps, cfg.maxVolumeRatio, 5, &cfS, &cfL, nT);
    tSt.done();
    ScopedTimer tIf("VT: interface report");
    if (ifaceJson) *ifaceJson = reportInterface(pm, isBl, vol, fC, fS, eps, nT > 1 ? &cfS : nullptr, nT > 1 ? &cfL : nullptr);
    tIf.done();
    if (keep) keep->fC.swap(fC), keep->fS.swap(fS), keep->vol = vol, keep->cfS.swap(cfS), keep->cfL.swap(cfL), keep->ok = true;
    if (volOut) volOut->swap(vol);
    return st;
}

// What the local improvement of the volume transition reads from volumeTransition() (eps, the cell volumes and the
// numbers of shared faces with R > tau: all / BL-core / BL-BL), without its distributions (sorting all ratios).
// Same face centres / area vectors (faceCentreArea, per face in parallel), same cellVolumes, same eps sum in cell
// order, same ratios; 'above' of a distribution counts the values greater than tau (sorted list: end - upper_bound),
// here counted directly - identical for every value that is not NaN.  ok = false (a NaN volume): the caller uses
// volumeTransition() itself.
struct VrAbove
{
    bool ok = true;
    double eps = 0;
    long all = 0, kind[3] = {0, 0, 0};
};
static VrAbove vrAbove(const PolyMesh& pm, const std::vector<char>& isBl, const Config& cfg, std::vector<double>& vol, bool haveVol)
{
    VrAbove r;
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    if (!haveVol)
    {
        std::vector<Vec3> fC(nF), fS(nF);
#pragma omp parallel for num_threads(ompThreadsFor(nF)) schedule(static)
        for (int f = 0; f < nF; ++f) pmv::faceCentreArea(pm.pts, pm.faces[f], fC[f], fS[f]);
        vol = pmv::cellVolumes(pm.nCells, pm.owner, pm.neigh, fC, fS);
    }
    double vSum = 0;
    for (double v : vol) vSum += v, r.ok = r.ok && !(v != v);
    r.eps = cfg.volumeRatioEps > 0 ? cfg.volumeRatioEps : 1e-12 * std::abs(vSum) / std::max(1, pm.nCells);
    const double tau = cfg.maxVolumeRatio;
    if (!r.ok || !(tau > 0)) return r;
    auto bl = [&](int c) { return !isBl.empty() && isBl[c]; };
    // integer counts (the same in any order); a NaN ratio makes the counts unused (the caller takes those of the
    // sorted distributions), so the blocks need not stop at the first one
    long all = 0, k0 = 0, k1 = 0, k2 = 0, nNan = 0;
    {
        const int nT = ompThreadsFor(nI, 50000);
        ParScope ps(nI, 50000);
#pragma omp parallel for num_threads(nT) schedule(static) reduction(+ : all, k0, k1, k2, nNan)
        for (int f = 0; f < nI; ++f)
        {
            const int o = pm.owner[f], n = pm.neigh[f];
            const double R = pmv::guardedRatio(vol[o], vol[n], r.eps);
            if (R != R) { ++nNan; continue; }
            if (R > tau)
            {
                ++all;
                const int k = bl(o) && bl(n) ? pmv::BlBl : (bl(o) || bl(n)) ? pmv::BlCore : pmv::CoreCore;
                k0 += k == 0, k1 += k == 1, k2 += k == 2;
            }
        }
    }
    if (nNan) { r.ok = false; return r; }
    r.all = all, r.kind[0] = k0, r.kind[1] = k1, r.kind[2] = k2;
    return r;
}

// ---------------------------------------------------------------- crash reports
// A crash (access violation, stack overflow) or an uncaught exception inside a parallel region used to end the
// process without a word (the GUI only saw the last stage line).  These handlers print one "error:" line (which the
// GUI shows in its failure summary) and flush the output before the process ends.  They change no mesh output.
static void pmTerminate()
{
    const char* what = "bilinmeyen";
    std::string msg;
    if (std::exception_ptr ep = std::current_exception())
    {
        try { std::rethrow_exception(ep); }
        catch (const std::bad_alloc&) { what = "bellek yetersiz (std::bad_alloc)"; }
        catch (const std::exception& e) { msg = e.what(), what = msg.c_str(); }
        catch (...) {}
    }
    std::printf("error: beklenmeyen sonlanma: %s\n", what);
    std::fflush(stdout), std::fflush(stderr);
    pmdbg::crash(std::string("beklenmeyen sonlanma: ") + what);
    std::abort();
}
#ifdef _WIN32
// Declared here instead of <windows.h> (keeps its min / max macros out of this file).
struct PmExceptionRecord { unsigned long code, flags; void* rec; void* addr; };
struct PmExceptionPointers { PmExceptionRecord* rec; void* ctx; };
extern "C" __declspec(dllimport) void* __stdcall SetUnhandledExceptionFilter(void*);
static long __stdcall pmCrashFilter(PmExceptionPointers* ep)
{
    const unsigned long c = ep && ep->rec ? ep->rec->code : 0;
    const char* kind = c == 0xC0000005ul ? "erisim ihlali (access violation)" : c == 0xC00000FDul ? "yigin tasmasi (stack overflow)"
                     : c == 0xC0000017ul ? "bellek yetersiz" : "islemci istisnasi";
    std::printf("error: program coktu: %s, Windows istisna kodu 0x%08lX\n", kind, c);
    std::fflush(stdout), std::fflush(stderr);
    {
        char b[160];
        std::snprintf(b, sizeof b, "program coktu: %s, Windows istisna kodu 0x%08lX", kind, c);
        pmdbg::crash(b);
    }
    return 1; // EXCEPTION_EXECUTE_HANDLER: end the process
}
#endif

// ---- layerJunctionThinning (opt-in): feedback passes.  After a full pass whose final mesh has faces beyond the
// quality limits at the layers, the columns of those cells get a thickness factor and the whole mesh is built again
// from the CAD (same surface mesh: the surface stage is deterministic; checked node by node in the BL stage).
struct JtRestart // thrown before CHECK to start the next pass (not a std::exception: never reported as a failure)
{
};
struct JunctionThinningState
{
    int pass = 1;                    // current pass (1: no thinning yet)
    std::vector<double> factor;      // per surface node of the BL stage: thickness factor (empty: none)
    std::vector<blm::V3> pos;        // per surface node: position in the pass that set the factors (identity check)
    std::vector<long> seedsPerPass;  // columns seeded per finished pass
    std::vector<int> badFacesPerPass; // faces beyond the limits per finished pass
    std::vector<long> scorePerPass;  // 1000 x invalid faces + faces beyond the limits, per finished pass
    long bestScore = 0;              // best finished pass so far, and the factors it was built with
    int bestPass = -1;
    std::vector<double> bestFactor;
    std::vector<blm::V3> bestPos;
    bool replay = false;             // the current pass rebuilds the best pass (always the last one)
    // [AUTO-BL] automatic junction thinning (layerJunctionThinning auto, the default): a second pass with it, only
    // when the first pass (with its local repair) still fails; the better pass is kept (v33: the first one restored from memory)
    bool autoPass = false;           // the current pass is the automatic junction-thinning pass
    long long autoScore1 = -1;       // score of the first pass (-1: not finished; 64 bit: Windows 'long' is 32 bit)
};
static JunctionThinningState g_jt;
// [AUTO-BL] what the automatic BL repairs did in this pass (written to the log and the run record; all zero when nothing
// was needed: the output is then that of the version without them)
struct AutoBlState
{
    long long orderColumns = 0; // columns whose turned-over layer step was lifted back
    int localRuns = 0, localKept = 0; // local repairs of the finished mesh run / kept
    long long localPoints = 0;  // points moved by the kept local repairs
};
static AutoBlState g_autoBl;
// [AUTO-SURF] (v32) CAD micro features of the surface mesh (micro edges far below minSize, fins): when a pass fails and
// the surface has them, the mesh is built again with them collapsed at REGIONS; the cleaned pass is kept unless it is
// worse (then the raw surface is built again). A mesh that passes at once never gets here: its output is unchanged.
struct SurfFixState
{
    bool on = false;          // the current pass cleans the micro features at REGIONS
    bool judged = false;      // the cleaned pass was compared with the raw one
    bool tried = false;       // the cleaned pass was worse: raw surface again, no further attempt
    long long score0 = -1;    // score of the raw pass that failed
    long long score1 = -1;    // score of the cleaned pass
    long nEdges = 0, nNeedles = 0, nFins = 0, nSites = 0; // census of the raw surface
    double shortest = 0, longestMicro = 0;
    long nMicro = 0, nFin = 0, nVertexMerges = 0, nLeft = 0; // what the cleanup did
    long nCaps = 0, nCap = 0; // (v33.1) cap triangles: census of the raw surface, split by the cleanup
    long nCapCollapse = 0, nCapLeft = 0, rounds = 0; // (v33.1) caps collapsed / left; cleanup rounds
    long nStanding = 0;       // (v33.1, surfaceCleanup first) standing triangles left after the cleanup
    double shortestAfter = 0;
    std::string failed;       // the cleanup was refused: the reason (the raw surface was kept)
};
static SurfFixState g_sf;
// (v33.2) 'cadFeatures on': the CAD face border edges of the pass (pmsf::classifyEdges) and the exact counter of the dual
// (pmd::cadFaceCrossing).  Written to the log and the run record only when the rule did something (cad + needle > 0):
// a surface whose CAD face borders are all patch borders / sharp edges keeps the log and the record of v33.1.
struct FeatState
{
    bool on = false;            // cad + needle > 0 in this pass
    long nEdges = 0, nCad = 0, nNeedle = 0;   // surface edges classified; promoted by the CAD face rule; left out by the needle guard
    long nFaces = 0, nCross = 0, nCrossNeedle = 0, nCrossOther = 0; // dual boundary polygons; over >= 2 CAD faces (needle / other)
    bool counted = false;       // the counter ran (the dual was built)
    std::vector<std::array<double, 3>> needlePts; // midpoints of the needle-guard edges (first 32, edge order)
};
static FeatState g_feat;
// test hook, read only together with PM_TEST_HOOKS=1: PM_FEAT_NOAPPLY=1 classifies and counts as 'cadFeatures on' but
// gives the CAD face border edges to no consumer (the v33.1 mesh): the [FEAT] counter then sees the crossings (negative check)
static bool featNoApply() { return std::getenv("PM_TEST_HOOKS") && std::getenv("PM_FEAT_NOAPPLY"); }
// [AUTO-BL] (v33) the first pass, kept while the junction-thinning pass runs: everything CHECK / WRITE / the run record
// read after the AUTOREPAIR decision, moved out of the first pass (no copy) when it starts the second pass.  When the
// second pass is not better, these are moved back and the first pass goes on to CHECK and WRITE: the third pass that
// rebuilt the first one from the CAD (same result, the stages are deterministic) is not needed any more.  The files a
// pass writes before CHECK (BL record, kept stage files) are kept as bytes and written back.
struct AutoBlPass1
{
    Config cfg;
    BlFirst B;
    BlJoin J;
    PolyMesh mesh;
    std::vector<PeriodicLink> links;
    Quality q;
    PlanarInfo planarInf;
    bool planarStale = false, arRan = false, arKept = false;
    std::vector<char> cellIsBl;
    CapTopo capTopo;
    CapData capData;
    CapSeedHost capSeeds;
    double cadVol = 0;
    BoiField boiField;
    RunInfo run;
    StageLog stages;
    AutoBlState autoBl;
    SurfFixState sf;
    FeatState feat;
    std::vector<std::pair<std::string, std::string>> files; // written before CHECK: path, bytes
};
static std::unique_ptr<AutoBlPass1> g_autoBlPass1;
// files a pass writes before CHECK (BL stage: BL record, kept prism / tet files): pass 1 keeps their bytes
static std::vector<std::string> preCheckFiles(const Config& cfg)
{
    namespace fs = std::filesystem;
    std::vector<std::string> v;
    if (cfg.blRecord != "off") v.push_back(cfg.blRecord);
    const fs::path dir = fs::path(cfg.runRecord == "off" ? cfg.blRecord : cfg.runRecord).parent_path();
    if (cfg.keepStages.count("bl")) v.push_back((dir / "stage_bl_prisms.vtk").string());
    if (cfg.keepStages.count("tet")) v.push_back((dir / "stage_core_tets.vtk").string());
    return v;
}
static bool readFileBytes(const std::string& file, std::string& out)
{
    std::ifstream is(file, std::ios::binary);
    if (!is) return false;
    std::ostringstream ss;
    ss << is.rdbuf();
    out = ss.str();
    return bool(is) || is.eof();
}

// Version of this source; "polyMesher --version" prints it (Workbench / MCP read it instead of guessing from file names).
// Raise it together with SURUM_NOTLARI_v<version>.txt.
#include "quality/host.hpp"
#include "quality/finish.hpp"
#include "pm_convexhost.hpp"
static const char* const kPolyMesherVersion = "34.0 (Review15-20)";

#include "pm_tanihost.hpp" // diagnosis files of the final mesh (WRITE): sets, polymesher_tani.json, layer / column fields
#include "pm_yerel.hpp" // (yerel yeniden ag) --faces-json / --split komut satiri kipleri
#include "pm_yerelboyut.hpp" // (yerel yeniden ag) bolgeden bagimsiz boyut alani: sizeRecord*, interfaceSizing
#include "pm_cht.hpp" // cok bolgeli (CHT) ag: cfg 'region' satirlari
int main(int argc, char** argv)
{
    // MPI (PM_MPI build, 'mpirun -np N'): SPMD, MiMesh shares its faces / volumes among the ranks (mimesh/mm_parallel.hpp)
    pm::mimesh::par::init(&argc, &argv);
    std::atexit([] { pm::mimesh::par::finalize(); });
    using clk = std::chrono::steady_clock;
    const auto t0 = clk::now();
    auto elapsed = [&] { return std::chrono::duration<double>(clk::now() - t0).count(); };
    // full debug report (pm_debug.hpp): '--debug[=on|full]' anywhere on the command line (removed here), or PM_DEBUG
    const int dbgArgc = argc;
    char** const dbgArgv = argv;
    std::vector<char*> argvKept;
    for (int i = 0; i < argc; ++i)
    {
        const std::string a = argv[i];
        if (i > 0 && (a == "--debug" || a.rfind("--debug=", 0) == 0))
        {
            const int l = a == "--debug" ? 2 : pmdbg::parseLevel(a.substr(8));
            if (l < 0) { std::cerr << "error: --debug=off|on|full\n"; return 2; }
            pmdbg::requested() = l;
        }
        else argvKept.push_back(argv[i]);
    }
    argvKept.push_back(nullptr);
    argc = int(argvKept.size()) - 1, argv = argvKept.data();
    if (pmdbg::requested() < 0)
        if (const char* e = std::getenv("PM_DEBUG"); e && *e)
        {
            const int l = pmdbg::parseLevel(e);
            if (l < 0) { std::cerr << "error: PM_DEBUG=off|on|full\n"; return 2; }
            pmdbg::requested() = l;
        }
    std::atexit([] { pmdbg::finish(0, "cikis"); }); // std::exit paths; the normal end calls finish with its exit code
    if (argc == 2 && (std::string(argv[1]) == "--version" || std::string(argv[1]) == "-v"))
    {
        std::printf("polyMesher v%s\n", kPolyMesherVersion);
#ifdef PM_OCCT
        std::printf("mesher: gmsh | mimesh (Gmsh'siz, %s)\n", pm::mimesh::pureKernelMarker());
#else
        std::printf("mesher: gmsh (mimesh icin OCCT'li derleme gerekir)\n");
#endif
        return 0;
    }
    if (argc < 2 || (std::string(argv[1]) == "--list" && argc < 3))
    {
        std::cerr << "usage: polyMesher --version | polyMesher --list model.step | polyMesher --tessellate model.step out.vtk [face-identities.txt] | polyMesher case.cfg\n";
        return 2;
    }
#ifdef _WIN32
    std::setvbuf(stdout, nullptr, _IONBF, 0); // the Windows C runtime treats _IOLBF as full buffering: unbuffered, so no line is lost
    SetUnhandledExceptionFilter((void*)&pmCrashFilter);
#else
    std::setvbuf(stdout, nullptr, _IOLBF, 0); // line-buffered: live progress for the GUI
#endif
    std::set_terminate(pmTerminate);
    // the kernel starts once it is chosen (cfg 'mesher'; --tessellate / --list: environment PM_MESHER): with 'mesher
    // mimesh' Gmsh is never initialized, so no stage can use it
    bool kernelUp = false;
    auto kernelStart = [&kernelUp] {
        if (kernelUp) return;
        pm::kern::session().initialize();
        pm::kern::session().setOptionNumber("General.Terminal", 1);
        pm::kern::session().setOptionNumber("General.Verbosity", 2);
        kernelUp = true;
    };
    auto kernelStop = [&kernelUp] {
        if (kernelUp) pm::kern::session().finalize();
        kernelUp = false;
    };
    if (pmyerel::isMode(argv[1])) return pmyerel::run(argc, argv, kernelStart, kernelStop); // pm_yerel.hpp
    if (std::string(argv[1]) == "--tessellate" || std::string(argv[1]) == "--list")
        if (const char* e = std::getenv("PM_MESHER"); e && *e)
        {
            std::string why;
            if (!pm::kern::select(e, why)) { std::cerr << "error: " << why << '\n'; return 2; }
        }
    int rc = 0;
    for (bool jtAgain = true; jtAgain;) // one pass unless layerJunctionThinning asks for another (JtRestart)
    {
    jtAgain = false;
    g_autoBl = AutoBlState(); // what the automatic BL repairs did, per pass
    g_feat = FeatState();     // (v33.2) CAD face border edges / counter, per pass
    StageLog stages; // explicit pipeline stages (order, dependencies, status, timing)
    RunInfo run;     // reproducibility record, also written when a stage fails
    try
    {
        if (std::string(argv[1]) == "--tessellate" && argc >= 4)
        {
            kernelStart();
            tessellate(argv[2], argv[3], argc >= 5 ? argv[4] : "");
            kernelStop();
            return 0;
        }
        if (std::string(argv[1]) == "--list")
        {
            kernelStart();
            listGeometry(argv[2]);
            kernelStop();
            return 0;
        }
        Config cfg = readConfig(argv[1]);
        if (pmdbg::requested() >= 0) cfg.debugLevel = pmdbg::requested(); // the command line / PM_DEBUG wins over the cfg
        if (cfg.debugLevel > 0)
        {
            cfg.diagLight = false; // debug: the report-only diagnostics of 'diagnostics full' too
            namespace fs = std::filesystem;
            const fs::path outDir = !cfg.foamCase.empty() ? fs::path(cfg.foamCase)
                                    : !cfg.fluentFile.empty() ? fs::path(cfg.fluentFile).parent_path() : fs::path(".");
            const std::string stem = !cfg.foamCase.empty() ? "" : !cfg.fluentFile.empty() ? fs::path(cfg.fluentFile).stem().string() + "_" : "";
            const std::string lp = !cfg.debugFile.empty() ? cfg.debugFile : (outDir / (stem + "polyMesher_debug.log")).string();
            if (pmdbg::start(cfg.debugLevel, lp, cfg.cfgFile, kPolyMesherVersion, dbgArgc, dbgArgv))
                pmdbg::note("cfg okundu: mesher=" + cfg.mesher + " threads=" + std::to_string(cfg.threads) + " minSize=" + std::to_string(cfg.minSize) +
                            " maxSize=" + std::to_string(cfg.maxSize) + " katman=" + std::to_string(cfg.nLayers) + " yama=" + std::to_string(cfg.patches.size()));
        }
        {
            std::string why;
            if (!pm::kern::select(cfg.mesher, why)) throw std::runtime_error(why);
            kernelStart();
            std::printf("[MESHER] cekirdek: %s%s\n", pm::kern::name().c_str(),
                        pm::kern::name() == "mimesh" && !std::getenv("MIMESH_HIBRIT") ? " (Gmsh kullanilmiyor)" : "");
        }
        if (!cfg.regions.empty()) // multi-region (CHT): every region is meshed by a child run of this program
        {
#ifdef PM_OCCT
            pmcht::Runner cht(cfg);
            if (pmdbg::requested() > 0) cht.childFlags.push_back(pmdbg::requested() > 1 ? "--debug=full" : "--debug=on");
            rc = cht.run();
            kernelStop();
            return rc;
#else
            throw std::runtime_error("region: this build has no OCCT geometry kernel (PM_OCCT)");
#endif
        }
        g_threads = cfg.threads;
        requestHighQos();
        g_dual = cfg.dual;
        // ---- boundary-layer request: validated before anything is meshed (clear error instead of a late failure)
        if (cfg.layersGiven && cfg.nLayersRaw != 0)
        {
            blm::validateProfile(cfg.nLayersRaw, cfg.layerGrowthRaw, "layers");
            if (cfg.layerMode == 0 && cfg.firstHeightRel < 0) blm::validateHeight(cfg.firstHeight, "layers: firstHeight");
            if (cfg.layerMode == 0 && cfg.firstHeightRel >= 0)
            {
                if (!(std::isfinite(cfg.firstHeightRel) && cfg.firstHeightRel > 0)) throw std::runtime_error("layers: firstHeightRel must be positive and finite");
                if (!cfg.layerFirst) throw std::runtime_error("layers: firstHeightRel needs layerMethod first (the legacy method has no relative first height)");
            }
            if (cfg.layerConstant)
            {
                if (!cfg.layerFirst) throw std::runtime_error("layerConstant needs layerMethod first (the legacy method drops layers by design)");
                if (cfg.layerMode != 0 && cfg.layerMode != 3)
                    throw std::runtime_error("layerConstant needs a constant first height: layers ... firstHeight <h1> | firstHeightRel <f> | lastRatio <h1> <ratio>");
                if (cfg.layerConstantLast < 0 || !std::isfinite(cfg.layerConstantLast)) throw std::runtime_error("layerConstant lastRatio must be >= 0");
                if (cfg.layerConstantMaxGrowth != 0 && !(cfg.layerConstantMaxGrowth >= 1 && std::isfinite(cfg.layerConstantMaxGrowth)))
                    throw std::runtime_error("layerConstant maxGrowth must be >= 1 (0: no bound)");
            }
            if (cfg.layerMode == 1 && !(std::isfinite(cfg.aspectRatio) && cfg.aspectRatio > 0))
                throw std::runtime_error("layers: aspectRatio must be positive and finite");
            if (cfg.layerMode == 2 || cfg.layerMode == 3) blm::validateHeight(cfg.transition, "layers: transition");
            if (cfg.layerMode == 3) blm::validateHeight(cfg.lastRatioH1, "layers: lastRatio first height");
            if (cfg.layerMode == 3 && !cfg.layerFirst)
                throw std::runtime_error("layers: lastRatio needs layerMethod first (the legacy method has no last-ratio mode)");
            if (!(cfg.layerGroupAngle > 0 && cfg.layerGroupAngle < 180)) throw std::runtime_error("layerGroupAngle must be between 0 and 180 degrees");
            if (!(cfg.layerTerminateAngle > 0 && cfg.layerTerminateAngle < 90))
                throw std::runtime_error("layerTerminateAngle must be between 0 and 90 degrees");
            if (cfg.layerMode == 1 && !cfg.layerFirst)
                throw std::runtime_error("layers: aspectRatio needs layerMethod first (the legacy method has no aspect-ratio mode)");
        }
        {
            namespace fs = std::filesystem;
            const fs::path outDir = !cfg.foamCase.empty() ? fs::path(cfg.foamCase)
                                    : !cfg.fluentFile.empty() ? fs::path(cfg.fluentFile).parent_path() : fs::path(".");
            const std::string stem = !cfg.foamCase.empty() ? "" : !cfg.fluentFile.empty() ? fs::path(cfg.fluentFile).stem().string() + "_" : "";
            if (cfg.blRecord.empty()) cfg.blRecord = (outDir / (stem + "bl_kayit.json")).string();
            cfg.capRecordGiven = !cfg.cap.record.empty() && cfg.cap.record != "off";
            if (cfg.cap.record.empty()) cfg.cap.record = (outDir / (stem + "kap_arayuz.csv")).string();
            if (cfg.runRecord.empty()) cfg.runRecord = (outDir / (stem + "polyMesher_kayit.json")).string();
            run.file = cfg.runRecord == "off" || !cfg.surfaceOnly.empty() ? "" : cfg.runRecord;
            run.geometry = cfg.geometry, run.cfgPath = cfg.cfgFile, run.scale = cfg.scale;
            run.geoSha = sha256File(cfg.geometry), run.cfgSha = sha256File(cfg.cfgFile);
            std::ifstream cf(cfg.cfgFile, std::ios::binary);
            std::ostringstream ss;
            ss << cf.rdbuf();
            run.cfgText = ss.str();
        }
        // saved surface mesh (pm_surfreuse.hpp): the fingerprint is taken from the settings as read, before the
        // SURFACE stage derives sizes from the geometry
        SurfaceReuse reuse;
        // (v33.6, A1, experimental) frozen region interfaces (pm_iface.hpp): records written / read by this region
        std::vector<pmif::Record> ifW(cfg.ifaceWrite.size()), ifR(cfg.ifaceRead.size());
        const bool ifaceOn = !cfg.ifaceWrite.empty() || !cfg.ifaceRead.empty();
        if (ifaceOn)
        {
            if (cfg.regionName.empty()) cfg.regionName = std::filesystem::path(cfg.cfgFile).stem().string();
            if (!cfg.ifaceRead.empty() && !cfg.surfaceLoad.empty())
                throw std::runtime_error("interfaceRead and surfaceLoad cannot be combined (the frozen interface replaces part of surface pass 2)");
            if (!cfg.ifaceRead.empty() && cfg.surfImprove)
                throw std::runtime_error("interfaceRead and surfaceImprove on cannot be combined (it would move the frozen interface nodes)");
            if (cfg.nLayers > 0 && !cfg.layerPatches.empty() && !cfg.layerFirst)
                throw std::runtime_error("interfaceWrite / interfaceRead need layerMethod first: the legacy method shrinks the finished mesh region by "
                                         "region and moves the interface points by a region-dependent amount (docs/bolgeli_ag_sozlesmesi.md, section 6)");
            for (size_t k = 0; k < cfg.ifaceRead.size(); ++k)
            {
                ifR[k] = pmif::readRecord(cfg.ifaceRead[k].file);
                if (cfg.ifaceRead[k].wall) ifR[k].patch = cfg.ifaceRead[k].patch; // CHT wall: each region has its own patch name
                if (ifR[k].patch != cfg.ifaceRead[k].patch)
                    throw std::runtime_error("interfaceRead " + cfg.ifaceRead[k].patch + ": " + cfg.ifaceRead[k].file + " is the record of patch " + ifR[k].patch);
                if (ifR[k].transform != "identity") throw std::runtime_error("interfaceRead: .pmif v1 supports 'transform identity' only");
                if (ifR[k].scale != cfg.scale)
                    throw std::runtime_error("interfaceRead " + ifR[k].patch + ": scale differs (writer " + pmif::hexd(ifR[k].scale) + ", here " + pmif::hexd(cfg.scale) + ")");
                std::printf("[BOLGE] interfaceRead %s <- %s (region %s, interface %s, poly %zu faces / %zu points, bl %zu nodes)\n", ifR[k].patch.c_str(),
                            cfg.ifaceRead[k].file.c_str(), ifR[k].region.c_str(), ifR[k].iface.c_str(), ifR[k].faces.size(), ifR[k].nPts(), ifR[k].bl.size());
            }
            for (size_t k = 0; k < cfg.ifaceWrite.size(); ++k)
            {
                pmif::Record& R = ifW[k];
                R.program = "polyMesher-v33.6", R.patch = cfg.ifaceWrite[k].patch, R.iface = pmif::idFromPatch(R.patch), R.region = cfg.regionName;
                R.geoSha = run.geoSha, R.cfgSha = run.cfgSha, R.scale = cfg.scale;
                std::printf("[BOLGE] interfaceWrite %s -> %s (region %s, interface %s)\n", R.patch.c_str(), cfg.ifaceWrite[k].file.c_str(), R.region.c_str(),
                            R.iface.c_str());
            }
            std::printf("[BOLGE] DENEYSEL (A1, v33.6): bolgeli ag arayuz anahtarlari; sozlesme docs/bolgeli_ag_sozlesmesi.md\n");
        }
        reuse.loadFile = cfg.surfaceLoad, reuse.saveFile = cfg.surfaceSave, reuse.requested = !cfg.surfaceLoad.empty();
        if (!cfg.surfaceLoad.empty() || !cfg.surfaceSave.empty()) reuse.keys = surfaceFingerprint(cfg, sha256Path(pmPath(cfg.geometry)), argv[0]);
        if (cfg.diagLight) // light (default since v27): one line naming what is skipped; diagnostics full brings the reports back
            std::printf("[DIAG] diagnostics=light atlanan=gerceklesen_buyume(SIZE),dual_dogrulama(DUAL),dual_halka(DUAL),kenar_yuz_orani(TOPO),"
                        "yuz_geometrisi(FACEGEOM),kap_gecisi_raporu(CAPTRANS%s) korunan=ag,STAGE,BL,TETQ,POLYQ,PLANAR,VOLRATIO,IFACE,TOPOCHECK,kalite_sinirlari,RESULT\n",
                        cfg.capRecordGiven ? "; capRecord verildigi icin yazilir" : ",kap_arayuz.csv");
        stages.begin("SURFACE");
        {
            // Gmsh kernel threads: 0 = all available cores (Gmsh resolves 0 itself), 1 = serial
            // General.NumThreads follows the surface setting until the TET stage (set to tetThreads there): the surface
            // passes never depend on tetThreads, so a saved surface (surfaceSave / surfaceLoad) is reusable across
            // tet thread settings (tetThreads is not in its fingerprint)
            pm::kern::session().setOptionNumber("General.NumThreads", cfg.surfaceThreads);
            pm::kern::session().setOptionNumber("Mesh.MaxNumThreads1D", cfg.surfaceThreads);
            pm::kern::session().setOptionNumber("Mesh.MaxNumThreads2D", cfg.surfaceThreads);
            pm::kern::session().setOptionNumber("Mesh.MaxNumThreads3D", cfg.tetThreads);
            int used = cfg.tetThreads;
#ifdef _OPENMP
            if (used == 0) used = omp_get_max_threads();
#endif
            if (pm::kern::name() == "mimesh") // MiMesh: the 'threads' setting (OpenMP) for every stage; tetThreads is Gmsh's
                std::printf("    MiMesh threads: %d (threads) for curve / surface / tet meshing\n", pm::mimesh::par::threads());
            else
            {
                if (used > 0) std::printf("    Gmsh threads: %d%s for tet meshing", used, cfg.tetThreads == 0 ? " (all available)" : "");
                else std::printf("    Gmsh threads: all available for tet meshing");
                std::printf(", %d for curve / surface meshing\n", cfg.surfaceThreads);
            }
        }

        // ------------------------------------------------------------ 1. CAD
        std::printf("[1] reading %s\n", cfg.geometry.c_str());
        pm::kern::vectorpair imported;
        ScopedTimer tImport("STEP import + synchronize");
        pm::kern::geom().importShapes(cfg.geometry, imported);
        pm::kern::geom().synchronize();
        tImport.done();
        if (cfg.cadProjCache) // (v33.5) projection cache: keyed by the surface fingerprint (program, Gmsh, geometry, surface settings)
        {
            static std::string fpSha; // once per process (same cfg in every pass)
            if (fpSha.empty())
            {
                const KeyList fk = reuse.keys.empty() ? surfaceFingerprint(cfg, sha256Path(pmPath(cfg.geometry)), argv[0]) : reuse.keys;
                Sha256 h;
                for (const auto& [k, v] : fk) h.add(k.data(), k.size()), h.add("=", 1), h.add(v.data(), v.size()), h.add("\n", 1);
                fpSha = h.hex();
            }
            std::string pf = cfg.cadProjCacheFile;
            if (pf.empty() && !cfg.surfaceSave.empty()) pf = cfg.surfaceSave + ".pmproj";
            if (pf.empty() && !cfg.surfaceLoad.empty()) pf = cfg.surfaceLoad + ".pmproj";
            pmpc::begin(true, fpSha, pf);
        }
        else pmpc::begin(false, "", "");
        ScopedTimer tCad("CAD face properties");
        pm::kern::vectorpair vols;
        pm::kern::geom().getEntities(vols, 3);
        if (vols.empty()) throw std::runtime_error("the STEP file contains no solid (fluid volume) to mesh");
        std::map<int, std::vector<int>> boiVolFaces; // 'boiBody volume': BOI volume -> its faces (not boundary patches)
        if (vols.size() > 1 && isStepFile(cfg.geometry))
        {
            // (v33.9) safety net, report only: a solid named BOI... that is not given as 'boiBody volume' is meshed as
            // fluid.  The STEP text is scanned first, the solids are matched to volumes only when such a name exists.
            bool any = false;
            for (const auto& n : stepSolidNamesText(cfg.geometry)) any = any || isBoiSolidName(n);
            if (any)
            {
                std::set<int> given;
                for (auto& b : cfg.boiBodies)
                    if (b.file.empty()) given.insert(b.volume);
                for (auto& [v, n] : volumeNames(cfg.geometry, vols))
                    if (isBoiSolidName(n) && !given.count(v))
                        std::printf("WARNING: volume %d '%s' is named as a body of influence (BOI...) but there is no 'boiBody volume %d <size>' "
                                    "line: it is meshed as FLUID and its faces are boundaries. Add the line to use it for sizing only "
                                    "(the GUI and Workbench add it automatically).\n", v, n.c_str(), v);
            }
        }
        if (!cfg.boiBodies.empty())
        {
            ScopedTimer timer_("BOI bodies: check / remove BOI volumes");
            std::set<int> boiVols;
            for (auto& b : cfg.boiBodies)
            {
                if (!b.file.empty())
                {
                    std::error_code ec;
                    if (!std::filesystem::is_regular_file(b.file, ec)) throw std::runtime_error("boiBody: cannot find the STEP file '" + b.file + "'");
                    continue;
                }
                bool found = false;
                for (auto& dt : vols) found = found || dt.second == b.volume;
                if (!found) throw std::runtime_error("boiBody volume " + std::to_string(b.volume) + ": the geometry has no volume " + std::to_string(b.volume) +
                                                     " (see polyMesher --list)");
                boiVols.insert(b.volume);
            }
            if (!boiVols.empty())
            {
                if (boiVols.size() == vols.size())
                    throw std::runtime_error("boiBody volume: every volume of the geometry is a BOI, no fluid volume is left to mesh");
                // the BOI solids are not meshed: remove them (with their faces, curves, points not used by the fluid);
                // the remaining entities keep their tags, so face ids stay those of --list
                pm::kern::vectorpair rm;
                for (int v : boiVols)
                {
                    pm::kern::vectorpair bnd;
                    pm::kern::geom().getBoundary({{3, v}}, bnd, false, false, false);
                    for (auto& [d, t] : bnd) boiVolFaces[v].push_back(std::abs(t));
                    rm.push_back({3, v});
                }
                pm::kern::geom().removeShapes(rm, true);
                pm::kern::geom().synchronize();
                vols.clear();
                pm::kern::geom().getEntities(vols, 3);
                std::printf("    BOI volume(s) removed from the volumes to mesh:");
                for (int v : boiVols) std::printf(" %d", v);
                std::printf("; fluid volume(s):");
                for (auto& dt : vols) std::printf(" %d", dt.second);
                std::printf("\n");
            }
        }
        if (vols.size() > 1 && cfg.regionName.empty())
            std::printf("WARNING: %zu solids are meshed as ONE region: touching solids are not connected and there is no fluid / solid distinction. For a "
                        "conjugate heat transfer (CHT) mesh give 'region <name> fluid|solid volumes <ids>' lines (docs/cht_cok_bolge.md).\n", vols.size());
        std::vector<CadFace> faces = cadFaces();
        double x0, y0, z0, x1, y1, z1;
        pm::kern::geom().getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
        const double diag = mag(Vec3{x1 - x0, y1 - y0, z1 - z0});
        // defaults as in Fluent Meshing (watertight workflow): longest bounding-box edge / 40 and / 1024
        const double bbMax = std::max({x1 - x0, y1 - y0, z1 - z0});
        if (cfg.maxSize <= 0) cfg.maxSize = bbMax / 40;
        if (cfg.minSize <= 0) cfg.minSize = bbMax / 1024;
        const bool cellLimit = cfg.cellLimitGiven; // explicit limit on the cell size
        if (cfg.maxCellSize <= 0) cfg.maxCellSize = cfg.maxSize;
        if (cfg.maxCellSize < cfg.minSize) throw std::runtime_error("maxCellSize is below minSize");
        if (cfg.maxCellSize < cfg.maxSize)
        {
            // no cell may be larger than maxCellSize: the surface mesh must not be coarser than that either
            std::printf("    maxCellSize %g is below maxSize %g: the surface max size is reduced to it as well\n", cfg.maxCellSize, cfg.maxSize);
            cfg.maxSize = cfg.maxCellSize;
        }
        // cap of the volume (tet) size field.  With an explicit maxCellSize the limit is meant for the finished
        // polyhedral cells (cube root of the cell volume), which come out up to ~1.5 x the target edge length of
        // the tet mesh they are built from: the target is reduced accordingly (empirical factor).
        const double hCellMax = cellLimit ? cfg.cellEdgeFactor * cfg.maxCellSize : cfg.maxCellSize;
        const double hFieldMax = std::max(cfg.maxSize, hCellMax);   // far-field value of the local-sizing fields
        reportSizeConflicts(cfg, hCellMax);
        reportSliverFaces(faces, cfg.minSize);
        std::printf("    %zu solid(s), %zu faces, bounding box diagonal %g\n", vols.size(), faces.size(), diag);
        tCad.done();

        // bodies of influence given by CAD solids: tessellated once, queried by the size callback
        BoiField boiField;
        boiField.slope = std::max(cfg.growth - 1.0, 1e-12); // divisor only: g = 1 is a (numerically) constant size, see 'slope' below
        if (!cfg.boiBodies.empty())
        {
            ScopedTimer timer_("BOI bodies: tessellation + search structure");
            for (auto& b : cfg.boiBodies)
            {
                const std::string src = b.file.empty() ? "volume " + std::to_string(b.volume) + " of " + cfg.geometry : "file " + b.file;
                // boiBelowMinSize on: the BOI keeps its size below minSize (the local floor, SizeFloor, follows it)
                const double bMin = cfg.boiBelowMinSize ? 0.0 : cfg.minSize;
                std::printf("    BOI %zu: %s, size %g%s\n", boiField.regions.size() + 1, src.c_str(), std::max(b.size, bMin),
                            b.size < cfg.minSize ? (cfg.boiBelowMinSize ? " (below minSize: boiBelowMinSize on)" : " (raised to minSize)")
                            : b.size >= cfg.maxSize ? " (not below maxSize: no effect)" : "");
                try
                {
                    boiField.regions.push_back(buildBoiRegion(b.file.empty() ? cfg.geometry : b.file, b.volume, b.size, bMin));
                }
                catch (const std::exception& e)
                {
                    throw std::runtime_error("boiBody " + src + ": " + e.what());
                }
                BoiRegion& R = boiField.regions.back();
                R.source = src;
                std::printf("      %d solid(s), bounding box (%g %g %g) - (%g %g %g), volume %g\n", R.nSolids, R.lo.x, R.lo.y, R.lo.z, R.hi.x,
                            R.hi.y, R.hi.z, R.cadVolume);
                if (R.hi.x < x0 || R.lo.x > x1 || R.hi.y < y0 || R.lo.y > y1 || R.hi.z < z0 || R.lo.z > z1)
                    std::printf("      WARNING: this BOI does not overlap the fluid domain's bounding box\n");
            }
        }
        SizeFloor sizeFloor; // lower size limit: minSize, or below it inside / around the BOIs with boiBelowMinSize on
        sizeFloor.init(cfg, boiField);
        g_sizeFloor = &sizeFloor;
        if (cfg.boiBelowMinSize)
        {
            for (size_t i = 0; i < cfg.bois.size(); ++i)
            {
                const auto& b = cfg.bois[i];
                std::printf("    BOI box %zu: (%g %g %g) - (%g %g %g), size %g%s\n", i + 1, b.lo.x, b.lo.y, b.lo.z, b.hi.x, b.hi.y, b.hi.z, b.size,
                            b.size < cfg.minSize ? " (below minSize: boiBelowMinSize on)" : b.size >= cfg.maxSize ? " (not below maxSize: no effect)" : "");
            }
            if (sizeFloor.on)
                std::printf("    boiBelowMinSize on: size floor %g inside the BOIs below minSize, graded back to minSize %g at growth rate %g "
                            "(minSize elsewhere)\n", sizeFloor.lowest, cfg.minSize, cfg.growth);
            else std::printf("    boiBelowMinSize on: no BOI below minSize, the floor stays minSize %g everywhere\n", cfg.minSize);
        }

        // patches
        ScopedTimer tPatch("patch assignment");
        std::vector<Patch> patches;
        std::map<std::string, int> patchId;
        auto getPatch = [&](const std::string& name, const std::string& type) {
            auto it = patchId.find(name);
            if (it != patchId.end()) return it->second;
            patchId[name] = int(patches.size());
            patches.push_back({name, type});
            return int(patches.size()) - 1;
        };
        std::map<int, CadFace*> faceByTag;
        for (auto& f : faces) faceByTag[f.tag] = &f;
        for (auto& pd : cfg.patches)
        {
            int id = getPatch(pd.name, pd.type);
            for (int t : pd.faces)
            {
                // (v33.9) a face of a BOI volume (boiBody volume) in a patch list is skipped with a warning: the BOI
                // solid is removed before meshing, its faces are not boundaries of the fluid (e.g. a BOI face on a
                // periodic plane picked together with the fluid face)
                int boiOf = 0;
                for (auto& [v, fl] : boiVolFaces)
                    if (!faceByTag.count(t) && std::count(fl.begin(), fl.end(), t)) boiOf = v;
                if (boiOf)
                {
                    std::printf("WARNING: patch %s: face %d belongs to the BOI volume %d (boiBody), it is not a boundary of the "
                                "fluid - skipped\n", pd.name.c_str(), t, boiOf);
                    continue;
                }
                if (!faceByTag.count(t)) throw std::runtime_error("patch " + pd.name + ": no face " + std::to_string(t));
                faceByTag[t]->patch = id;
            }
            for (auto& lab : pd.labels)
                for (auto& f : faces)
                    if (f.name.find(lab) != std::string::npos) f.patch = id;
            for (Vec3 q : pd.near)
            {
                CadFace* best = nullptr;
                double bd = 1e300;
                for (auto& f : faces)
                {
                    Vec3 c = q;
                    if (closestPoint(2, f.tag, c) && mag(c - q) < bd) bd = mag(c - q), best = &f;
                }
                if (!best) throw std::runtime_error("patch " + pd.name + ": 'near' found no face");
                best->patch = id;
            }
        }
        for (auto& f : faces)
            if (f.patch < 0) f.patch = getPatch(cfg.defaultPatch, "wall");
        auto patchFaces = [&](const std::string& name) {
            if (!patchId.count(name)) throw std::runtime_error("unknown patch '" + name + "'");
            std::vector<CadFace*> r;
            for (auto& f : faces)
                if (f.patch == patchId[name]) r.push_back(&f);
            if (r.empty()) throw std::runtime_error("patch '" + name + "' has no faces");
            return r;
        };

        tPatch.done();
        // ------------------------------------------------- 2. sizing controls
        ScopedTimer tSizing("sizing fields + periodicity setup");
        {
            // faceSize on one side of a periodic pair applies to both sides (the mesh of side A is copied onto side B:
            // a size on side B alone would refine the cells next to B but not the face itself)
            std::vector<std::pair<std::string, double>> add;
            for (auto& [name, size] : cfg.faceSizes)
                for (auto& pd : cfg.periodics)
                    for (int side = 0; side < 2; ++side)
                    {
                        const std::string &x = side ? pd.b : pd.a, &y = side ? pd.a : pd.b;
                        if (name != x || x == y) continue;
                        bool has = false;
                        for (auto& [n2, s2] : cfg.faceSizes) has = has || (n2 == y && s2 <= size);
                        for (auto& [n2, s2] : add) has = has || (n2 == y && s2 <= size);
                        if (!has)
                        {
                            add.push_back({y, size});
                            std::printf("    faceSize %s %g: also applied to its periodic partner %s\n", x.c_str(), size, y.c_str());
                        }
                    }
            cfg.faceSizes.insert(cfg.faceSizes.end(), add.begin(), add.end());
        }
        // alpha = g - 1 exactly (readConfig rejects g < 1).  Until this change the slope was max(g - 1, 0.01): growthRate 1
        // silently grew at 1 % per unit length.  g = 1 now gives the constant-size field; the divisions below use slopeDiv.
        const double slope = cfg.growth - 1.0;
        const double slopeDiv = std::max(slope, 1e-12);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeMin", cfg.minSize);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeMax", cfg.maxSize);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeFromCurvature", std::max(4.0, std::round(360.0 / cfg.curvatureAngle)));
        pm::kern::session().setOptionNumber("Mesh.MeshSizeExtendFromBoundary", 1);
        pm::kern::session().setOptionNumber("Mesh.Algorithm", 6);   // frontal-Delaunay triangles
        pm::kern::session().setOptionNumber("Mesh.Algorithm3D", cfg.tetHxt ? 10 : 1); // Delaunay (1) or HXT (10) tets
        pm::kern::session().setOptionNumber("Mesh.Optimize", cfg.tetOptimize);
        if (cfg.tetOptimizeThreshold >= 0) pm::kern::session().setOptionNumber("Mesh.OptimizeThreshold", cfg.tetOptimizeThreshold);
        std::vector<double> fieldIds;
        auto& fld = pm::kern::mesher(); // eski: namespace fld = gmsh::model::mesh::field
        for (auto& [name, size] : cfg.faceSizes)
        {
            if (cfg.uniformFaces || cfg.localFaces) break; // applied to the per-face sizes / to the local field below
            std::vector<double> tags;
            for (auto* f : patchFaces(name)) tags.push_back(f->tag);
            int d = fld.fieldAdd("Distance");
            fld.fieldSetNumbers(d, "SurfacesList", tags);
            fld.fieldSetNumber(d, "Sampling", 60);
            int t = fld.fieldAdd("Threshold");
            fld.fieldSetNumber(t, "InField", d);
            fld.fieldSetNumber(t, "SizeMin", size);
            fld.fieldSetNumber(t, "SizeMax", hFieldMax);
            fld.fieldSetNumber(t, "DistMin", 0);
            fld.fieldSetNumber(t, "DistMax", std::max(hFieldMax - size, 1e-12) / slopeDiv);
            fieldIds.push_back(t);
        }
        if (!cfg.sizeRecRead.empty() && !cfg.uniformFaces && pmyerel::boyutKaydiAcik())
            for (auto& [tag, size] : pmyerel::boyutOku(cfg.sizeRecRead).faceMax) // upper limits per face (CHT, pm_cht.hpp): as faceSize, on one face
            {
                if (!faceByTag.count(tag)) throw std::runtime_error("sizeRecordRead: no face " + std::to_string(tag));
                if (size >= cfg.maxSize) continue;
                int d = fld.fieldAdd("Distance");
                fld.fieldSetNumbers(d, "SurfacesList", {double(tag)});
                fld.fieldSetNumber(d, "Sampling", 60);
                int t = fld.fieldAdd("Threshold");
                fld.fieldSetNumber(t, "InField", d);
                fld.fieldSetNumber(t, "SizeMin", std::max(size, cfg.minSize));
                fld.fieldSetNumber(t, "SizeMax", hFieldMax);
                fld.fieldSetNumber(t, "DistMin", 0);
                fld.fieldSetNumber(t, "DistMax", std::max(hFieldMax - size, 1e-12) / slopeDiv);
                fieldIds.push_back(t);
            }
        for (auto& [vol, size] : cfg.bodySizes)
        {
            int c = fld.fieldAdd("Constant");
            fld.fieldSetNumber(c, "VIn", size);
            fld.fieldSetNumber(c, "VOut", hFieldMax);
            fld.fieldSetNumbers(c, "VolumesList", {double(vol)});
            fieldIds.push_back(c);
        }
        for (auto& b : cfg.bois)
        {
            int f = fld.fieldAdd("Box");
            fld.fieldSetNumber(f, "VIn", b.size);
            fld.fieldSetNumber(f, "VOut", hFieldMax);
            fld.fieldSetNumber(f, "XMin", b.lo.x), fld.fieldSetNumber(f, "XMax", b.hi.x);
            fld.fieldSetNumber(f, "YMin", b.lo.y), fld.fieldSetNumber(f, "YMax", b.hi.y);
            fld.fieldSetNumber(f, "ZMin", b.lo.z), fld.fieldSetNumber(f, "ZMax", b.hi.z);
            fld.fieldSetNumber(f, "Thickness", std::max(hFieldMax - b.size, 1e-12) / slopeDiv);
            fieldIds.push_back(f);
        }
        if (!fieldIds.empty())
        {
            int m = fld.fieldAdd("Min");
            fld.fieldSetNumbers(m, "FieldsList", fieldIds);
            fld.fieldSetAsBackgroundMesh(m);
        }

        // ---------------------------------------------------- 3. periodicity
        // Every face of side A is paired with the face of side B that is its image under T (centre of mass and area;
        // ties: the CAD vertices).  Gmsh meshes the A face (master) and copies the mesh onto the B face, so side A
        // drives the surface mesh of both sides (sizes asked for on side B alone, e.g. by a BOI touching only B, are
        // not seen on the face itself; faceSize on either side is applied to both, see section 2).
        // Both faces must have the same CAD topology (Gmsh maps curve to curve): CAD vertices of one side without
        // a counterpart on the other (typically the seam of a cylinder cut by one side only) are imprinted on the
        // other side's edges first.
        std::vector<PeriodicLink> links;
        std::vector<std::pair<int, int>> periodicFaces; // CAD face tags (a, b)
        auto faceVerts = [](int tag) {
            pm::kern::vectorpair pts;
            pm::kern::geom().getBoundary({{2, tag}}, pts, false, false, true);
            std::vector<Vec3> r;
            for (auto& [d, t] : pts)
            {
                std::vector<double> xyz;
                pm::kern::geom().getValue(0, std::abs(t), {}, xyz);
                if (xyz.size() == 3) r.push_back({xyz[0], xyz[1], xyz[2]});
            }
            std::sort(r.begin(), r.end(), [](const Vec3& p, const Vec3& q) { return std::tie(p.x, p.y, p.z) < std::tie(q.x, q.y, q.z); });
            r.erase(std::unique(r.begin(), r.end(), [](const Vec3& p, const Vec3& q) { return p.x == q.x && p.y == q.y && p.z == q.z; }), r.end());
            return r;
        };
        auto nearestDist = [](const Vec3& p, const std::vector<Vec3>& l) {
            double d = 1e300;
            for (auto& q : l) d = std::min(d, mag(p - q));
            return d;
        };
        const double tolCom = 1e-3 * diag, tolVert = 1e-5 * diag;
        for (size_t k = 0; k < cfg.periodics.size(); ++k)
        {
            auto& pd = cfg.periodics[k];
            if (pd.a == pd.b)
                throw std::runtime_error("periodic " + pd.a + " " + pd.b + ": a patch cannot be periodic with itself; give the two sides as two patches");
            for (size_t j = 0; j < k; ++j)
                for (auto* nm : {&pd.a, &pd.b})
                    if (*nm == cfg.periodics[j].a || *nm == cfg.periodics[j].b)
                        throw std::runtime_error("periodic: patch " + *nm + " is in two 'periodic' lines; a patch can have one periodic partner only "
                                                 "(a doubly periodic domain needs two pairs of distinct patches)");
            for (auto& lp : cfg.layerPatches)
                if (lp == pd.a || lp == pd.b)
                    throw std::runtime_error("layers: patch " + lp + " is periodic (cyclic); layers grow from walls only, remove it from 'layers ... patches'");
            if (pd.rotational && (mag(pd.axis) < 1e-12 || std::abs(pd.angleDeg) < 1e-9))
                throw std::runtime_error("periodic " + pd.a + " " + pd.b + ": rotational periodicity needs a non-zero axis and angle");
            if (!pd.rotational && mag(pd.shift) < 1e-12 * diag)
                throw std::runtime_error("periodic " + pd.a + " " + pd.b + ": translational periodicity needs a non-zero shift vector");
            auto fa = patchFaces(pd.a), fb = patchFaces(pd.b);
            if (fa.size() != fb.size())
                throw std::runtime_error("periodic: " + pd.a + " and " + pd.b + " differ in face count (" + std::to_string(fa.size()) + " / " +
                                         std::to_string(fb.size()) + " CAD faces); every face of one side needs its image on the other side");
            for (auto* a : fa)
                for (auto* b : fb)
                    if (a == b) throw std::runtime_error("periodic: face " + std::to_string(a->tag) + " is in both " + pd.a + " and " + pd.b);
            // pairing for a transform: the image of every A face must be one B face (centre within tolCom, area within 0.1 %)
            auto pairFaces = [&](const Xform& T, std::vector<CadFace*>& match, double& worst) {
                match.assign(fa.size(), nullptr);
                worst = 0;
                for (size_t i = 0; i < fa.size(); ++i)
                {
                    const Vec3 c = T.pt(fa[i]->com);
                    double bd = 1e300, bScore = 1e300;
                    for (auto* b : fb)
                    {
                        const double dc = mag(c - b->com);
                        bd = std::min(bd, dc);
                        if (dc > tolCom || std::abs(fa[i]->area - b->area) > 1e-3 * std::max(fa[i]->area, b->area)) continue;
                        double score = dc;
                        int nCand = 0;
                        for (auto* b2 : fb)
                            nCand += mag(c - b2->com) <= tolCom && std::abs(fa[i]->area - b2->area) <= 1e-3 * std::max(fa[i]->area, b2->area);
                        if (nCand > 1) // ambiguous by centre and area: compare the CAD vertices too
                        {
                            const auto va = faceVerts(fa[i]->tag), vb = faceVerts(b->tag);
                            for (auto& v : va) score += nearestDist(T.pt(v), vb) / std::max<size_t>(1, va.size());
                        }
                        if (score < bScore) bScore = score, match[i] = b;
                    }
                    worst = std::max(worst, bd);
                }
                for (size_t i = 0; i < fa.size(); ++i)
                    if (!match[i]) return false;
                return true;
            };
            Xform T;
            std::vector<CadFace*> match;
            double worst = 0, worstFirst = 0;
            bool ok = false;
            for (int attempt = 0; attempt < 2 && !ok; ++attempt) // try the given angle, then its opposite
            {
                if (pd.rotational) T = Xform::rotation(pd.origin, pd.axis, pd.angleDeg * M_PI / 180.0);
                else T = Xform(), T.t = pd.shift;
                ok = pairFaces(T, match, worst);
                if (attempt == 0) worstFirst = worst;
                if (!ok && attempt == 0) pd.angleDeg = -pd.angleDeg, pd.shift = -1.0 * pd.shift;
                else if (ok && attempt == 1)
                    std::printf("    periodic %s -> %s: the given %s does not map the faces, its opposite does: using %s\n", pd.a.c_str(), pd.b.c_str(),
                                pd.rotational ? "angle" : "shift", pd.rotational ? (std::to_string(pd.angleDeg) + " deg").c_str() : "the negated shift");
            }
            if (!ok)
            {
                pd.angleDeg = -pd.angleDeg, pd.shift = -1.0 * pd.shift; // as given
                char buf[512];
                if (pd.rotational)
                    std::snprintf(buf, sizeof buf, "rotation by +-%g deg about the axis (%g %g %g) through (%g %g %g)", std::abs(pd.angleDeg), pd.axis.x,
                                  pd.axis.y, pd.axis.z, pd.origin.x, pd.origin.y, pd.origin.z);
                else std::snprintf(buf, sizeof buf, "translation by +-(%g %g %g)", pd.shift.x, pd.shift.y, pd.shift.z);
                char buf2[256];
                std::snprintf(buf2, sizeof buf2, ": a face centre is %.3g away from the nearest face centre of %s (tolerance %.3g); check the angle, axis, "
                              "origin / shift and the faces of both patches", std::min(worst, worstFirst), pd.b.c_str(), tolCom);
                throw std::runtime_error("periodic: the faces of " + pd.a + " do not map onto those of " + pd.b + " under the " + buf + buf2);
            }
            for (size_t i = 0; i < fa.size(); ++i)
                for (size_t j = 0; j < i; ++j)
                    if (match[i] == match[j])
                        throw std::runtime_error("periodic: faces " + std::to_string(fa[i]->tag) + " and " + std::to_string(fa[j]->tag) + " of " + pd.a +
                                                 " both map onto face " + std::to_string(match[i]->tag) + " of " + pd.b);
            // CAD topology: imprint the vertices that have no counterpart on the other side
            std::vector<Vec3> imprint;
            Xform Ti; // inverse transform
            for (int r = 0; r < 3; ++r)
                for (int c = 0; c < 3; ++c) Ti.R[r][c] = T.R[c][r];
            Ti.t = -1.0 * Ti.rot(T.t);
            auto missing = [&](int from, int to, const Xform& X, std::vector<Vec3>* out) {
                const auto vf = faceVerts(from), vt = faceVerts(to);
                int n = 0;
                for (auto& v : vf)
                {
                    const Vec3 q = X.pt(v);
                    if (nearestDist(q, vt) <= tolVert) continue;
                    ++n;
                    if (!out) continue;
                    // the image must lie on a boundary curve of the target face
                    pm::kern::vectorpair cv;
                    pm::kern::geom().getBoundary({{2, to}}, cv, false, false, false);
                    double bd = 1e300;
                    Vec3 best;
                    for (auto& [d, t] : cv)
                    {
                        Vec3 p = q;
                        if (closestPoint(1, std::abs(t), p) && mag(p - q) < bd) bd = mag(p - q), best = p;
                    }
                    if (bd > 1e-4 * diag)
                        throw std::runtime_error("periodic " + pd.a + "/" + pd.b + ": faces " + std::to_string(from) + " and " + std::to_string(to) +
                                                 " are not images of each other (a corner of one has no counterpart on the edges of the other)");
                    out->push_back(best);
                }
                return n;
            };
            for (size_t i = 0; i < fa.size(); ++i)
            {
                missing(fa[i]->tag, match[i]->tag, T, &imprint);
                missing(match[i]->tag, fa[i]->tag, Ti, &imprint);
            }
            if (!imprint.empty())
            {
                ScopedTimer timer_("periodic: imprint CAD vertices");
                pm::kern::vectorpair vb, tools, out;
                std::vector<pm::kern::vectorpair> outMap;
                pm::kern::geom().getEntities(vb, 3);
                for (auto& p : imprint) tools.push_back({0, pm::kern::geom().addPoint(p.x, p.y, p.z)});
                pm::kern::geom().fragment(vb, tools, out, outMap);
                pm::kern::geom().synchronize();
                // the faces and volumes must keep their tags (patch definitions refer to them)
                pm::kern::vectorpair va;
                pm::kern::geom().getEntities(va, 3);
                bool same = va == vb;
                std::vector<CadFace> now = cadFaces();
                same = same && now.size() == faces.size();
                for (size_t i = 0; same && i < now.size(); ++i)
                    same = now[i].tag == faces[i].tag && mag(now[i].com - faces[i].com) <= 1e-9 * diag + 1e-6 * tolCom;
                if (!same)
                    throw std::runtime_error("periodic " + pd.a + "/" + pd.b + ": imprinting the missing CAD vertices changed the face numbering; "
                                             "split the edges in the CAD model so that both sides have the same vertices");
                for (size_t i = 0; i < fa.size(); ++i)
                    if (missing(fa[i]->tag, match[i]->tag, T, nullptr) || missing(match[i]->tag, fa[i]->tag, Ti, nullptr))
                        throw std::runtime_error("periodic " + pd.a + "/" + pd.b + ": faces " + std::to_string(fa[i]->tag) + " and " +
                                                 std::to_string(match[i]->tag) + " still differ in CAD topology after imprinting");
                std::printf("    periodic %s/%s: %zu CAD vertices imprinted so that both sides have the same topology (e.g. a seam on one side only)\n",
                            pd.a.c_str(), pd.b.c_str(), imprint.size());
            }
            std::vector<double> affine = {T.R[0][0], T.R[0][1], T.R[0][2], T.t.x, T.R[1][0], T.R[1][1], T.R[1][2], T.t.y,
                                          T.R[2][0], T.R[2][1], T.R[2][2], T.t.z, 0,         0,         0,         1};
            for (size_t i = 0; i < fa.size(); ++i)
            {
                pm::kern::mesher().setPeriodic(2, {match[i]->tag}, {fa[i]->tag}, affine);
                periodicFaces.push_back({fa[i]->tag, match[i]->tag});
            }
            int ia = patchId[pd.a], ib = patchId[pd.b];
            patches[ia].type = patches[ib].type = "cyclic";
            patches[ia].partner = ib, patches[ib].partner = ia;
            patches[ia].link = patches[ib].link = int(links.size());
            patches[ia].isMaster = true, patches[ib].isMaster = false;
            links.push_back({ia, ib, T, pd});
        }
        if (ifaceOn) // (v33.6, A1) interface patches: plain patches, no layers, no periodicity; touching a periodic patch: mimesh only
        {
            g_ifacePatch.assign(patches.size(), 0);
            g_ifaceWall.assign(patches.size(), 0);
            std::set<int> perCurves;
            for (auto& [a, b] : periodicFaces)
                for (int f : {a, b})
                {
                    pm::kern::vectorpair bd;
                    pm::kern::geom().getBoundary({{2, f}}, bd, false, false, false);
                    for (auto& [d, t] : bd) perCurves.insert(std::abs(t));
                }
            for (auto* l : {&cfg.ifaceWrite, &cfg.ifaceRead})
                for (auto& k : *l)
                {
                    const auto fs = patchFaces(k.patch); // throws for an unknown / empty patch
                    for (auto& lp : cfg.layerPatches)
                        if (lp == k.patch && k.wall && l == &cfg.ifaceRead)
                            throw std::runtime_error("interface patch " + k.patch + " is in 'layers ... patches': the side that reads a wall interface (the solid) has no layers");
                        else if (lp == k.patch && !k.wall) throw std::runtime_error("interface patch " + k.patch + " is in 'layers ... patches': an interface carries no layers");
                    for (auto& pd : cfg.periodics)
                        if (pd.a == k.patch || pd.b == k.patch) throw std::runtime_error("interface patch " + k.patch + " is periodic");
                    for (auto* f : fs)
                    {
                        pm::kern::vectorpair bd;
                        pm::kern::geom().getBoundary({{2, f->tag}}, bd, false, false, false);
                        for (auto& [d, t] : bd)
                            // an interface crossing a periodic pair (a periodic sector cut by axial planes): 'mesher mimesh'
                            // only.  MiMesh copies the slave curves / faces itself, so the frozen master and slave curve nodes
                            // of the interface are plain store entries; Gmsh copies a slave curve only from a master IT meshed
                            if (perCurves.count(std::abs(t)) && pm::kern::name() != "mimesh")
                                throw std::runtime_error("interface patch " + k.patch + " intersects a periodic patch (CAD curve " + std::to_string(std::abs(t)) +
                                                         "): supported with 'mesher mimesh' only (docs/bolgeli_ag_sozlesmesi.md, section 7). With "
                                                         "'mesher gmsh' the frozen interface curve cannot be the master / copy of a periodic curve");
                    }
                    if (k.wall)
                    {
                        g_ifaceWall[size_t(patchId[k.patch])] = l == &cfg.ifaceRead ? 2 : 1;
                        continue;
                    }
                    if (patches[size_t(patchId[k.patch])].type == "wall")
                        std::printf("NOTE: interface patch %s has type wall; the contract expects type patch (it becomes internal faces)\n", k.patch.c_str());
                    g_ifacePatch[size_t(patchId[k.patch])] = 1;
                }
        }

        // --------------------------------- 4. surface mesh (two passes: graded sizes)
        tSizing.done();
        std::printf("[2] surface mesh, pass 1 (curvature + local sizing)   %.1fs\n", elapsed());
        std::vector<Vec3> sPts;
        std::vector<double> sH;
        std::map<int, double> faceH, curveH; // uniform sizing: size of every CAD face / curve
        std::set<int> planar;                // auto sizing: planar CAD faces (sizes graded inside the face)
        GradedSize graded;                   // auto sizing: sources growing at growthRate (surface, then volume)
        SurfField surf;                      // local curvature / proximity / width requests on the first-pass carrier
        KdTree sizeTree;
        // surfaceLoad (pm_surfreuse.hpp): the saved file is checked first.  With a valid file that carries a pass-1
        // record, pass 1 and its size field are replaced by a coarse full 2D mesh, the saved pass-2 mesh is loaded
        // right away and the record gives what the later stages read from pass 1.  Coarse mesh incomplete or load
        // failed: the mesh is cleared and pass 1 runs normally (then pass 2 too when the load failed).
        bool pass1Skipped = false, pass2Loaded = false, loadTried = false;
        std::atomic<long long> nSurfCbAfterSkip{0}; // surface callbacks (dim 0..2) after a skipped pass 1
        Pass1Record p1rec;
        if (reuse.requested)
        {
            surfaceReuseCheck(reuse);
            std::string why;
            if (reuse.fileOk && reuse.pass1.empty()) why = "kayitta gecis-1 bilgisi yok";
            else if (reuse.fileOk && !p1rec.decode(reuse.pass1)) why = "kayittaki gecis-1 bilgisi okunamadi";
            else if (reuse.fileOk)
            {
                double L = 0;
                size_t nCoarse = 0;
                {
                    ScopedTimer timer_("surface pass 1 replaced: coarse 2D mesh");
                    std::vector<int> faceTags;
                    for (auto& f : faces) faceTags.push_back(f.tag);
                    L = std::max(cfg.maxSize, 0.1 * diag);
                    why = coarseSurfaceMesh(faceTags, L, nCoarse);
                    if (!why.empty()) why = "kaba 2B ag kullanilamadi: " + why;
                }
                if (why.empty())
                {
                    ScopedTimer timer_("surface pass 2 load saved mesh");
                    loadTried = true;
                    pm::kern::store().clearMesh();
                    pass2Loaded = surfaceReuseLoad(reuse);
                    if (!pass2Loaded)
                    {
                        why = "kayitli ag yuklenemedi: " + reuse.reason;
                        pm::kern::store().clearMesh();
                    }
                }
                pass1Skipped = pass2Loaded;
                if (pass1Skipped)
                {
                    std::fputs(p1rec.log.c_str(), stdout); // the lines of pass 1 and its size field as the saving run printed them
                    std::printf("[SURFACE] gecis1=kayittan (yerine kaba 2B ag: L=%.4g ucgen=%zu; gecis-1 sonuclari kayit dosyasindan)\n", L, nCoarse);
                }
            }
            if (reuse.fileOk && !pass1Skipped) std::printf("[SURFACE] gecis1=normal neden=\"%s\"\n", why.c_str());
        }
        std::string p1log; // surfaceSave: the lines of pass 1 and its size field (pass-1 record of the saved file)
        const std::set<int> gradedFaces0 = cfg.gradedFaces;
        // (yerel yeniden ag, pm_yerelboyut.hpp) region-independent sizes: record of the one-piece model read by a region run /
        // written by the one-piece run; sizes of the frozen interfaces (interfaceRead) as sources of the graded field
        pmyerel::BoyutKaydi sizeRecIn, sizeRecOut;
        if (!cfg.sizeRecRead.empty() && pmyerel::boyutKaydiAcik()) sizeRecIn = pmyerel::boyutOku(cfg.sizeRecRead);
        const int ifaceSizing = !cfg.ifaceRead.empty() && pmyerel::arayuzBoyutAcik() ? cfg.ifaceSizing : 0;
        // per-face / per-curve sizes near a frozen interface: on -> h <= h_i + slope d; buffer -> also h >= h_i - slope d
        GradedSize ifaceUp, ifaceLow; // ifaceLow: sources -h_i, so that -ifaceLow(q, 0) = max(0, max_i (h_i - slope d))
        bool ifaceUpOn = false, ifaceLowOn = false;
        std::vector<Vec3> ifaceP; // interface nodes and their real mean edge length (pm_yerelboyut.hpp)
        std::vector<double> ifaceHh;
        auto ifaceClamp = [&](double h, double x, double y, double z) {
            if (ifaceUpOn) h = ifaceUp({x, y, z}, h);
            if (ifaceLowOn) h = std::max(h, -ifaceLow({x, y, z}, 0.0));
            return h;
        };
        // pass 1 and the size field of pass 2 computed from it (normal run; load run without a usable pass-1 record,
        // or whose load failed after the coarse mesh)
        auto runPass1 = [&]() {
            sPts.clear(), sH.clear(), planar.clear(), cfg.gradedFaces = gradedFaces0; // runs at most once; starts from the settings
            // A rebuild (AUTO-BL second pass) must not mesh pass 1 with the volume callback of the previous build: that
            // callback holds references to locals of the previous build (dangling), and pass 1 is defined without a callback.
            pm::kern::mesher().removeSizeCallback();
            if (!cfg.surfaceSave.empty()) p1log.clear(), g_surfLog = &p1log;
            {
                ScopedTimer timer_("surface pass 1 generate(2)");
                GmshInvalidCapture cap1(1);
                pm::kern::mesher().generate(2);
                cap1.finish();
            }
            ScopedTimer tSizeField("surface size field (between passes)");
            {
                std::vector<std::size_t> nodeTags, et, en;
                std::vector<double> coord, par;
                pm::kern::store().getNodes(nodeTags, coord, par, -1, -1, false, false);
                std::unordered_map<std::size_t, int> id;
                for (size_t i = 0; i < nodeTags.size(); ++i)
                {
                    id[nodeTags[i]] = int(i);
                    sPts.push_back({coord[3 * i], coord[3 * i + 1], coord[3 * i + 2]});
                }
                pm::kern::store().getElementsByType(2, et, en);
                std::vector<std::pair<int, int>> edges;
                for (size_t i = 0; i < en.size(); i += 3)
                    for (int e = 0; e < 3; ++e) edges.push_back(std::minmax(id[en[i + e]], id[en[i + (e + 1) % 3]]));
                std::sort(edges.begin(), edges.end());
                edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
                std::vector<double> sum(sPts.size(), 0);
                std::vector<int> cnt(sPts.size(), 0);
                for (auto& [a, b] : edges)
                {
                    double l = mag(sPts[a] - sPts[b]);
                    sum[a] += l, sum[b] += l, cnt[a]++, cnt[b]++;
                }
                sH.resize(sPts.size());
                for (size_t i = 0; i < sPts.size(); ++i) sH[i] = cnt[i] ? sum[i] / cnt[i] : cfg.maxSize;
                if (cfg.localFaces || cfg.surfCurvature || cfg.gapCells > 0 || cfg.narrowFaceCells > 0)
                {
                    // surface size field of the final pass on the first-pass carrier (pm_surf.hpp)
                    std::map<int, double> userFaceSize; // faceSizing local: user sizes are node requests of the field
                    if (cfg.localFaces)
                        for (auto& [name, size] : cfg.faceSizes)
                            for (auto* f : patchFaces(name))
                                userFaceSize[f->tag] = userFaceSize.count(f->tag) ? std::min(userFaceSize[f->tag], size) : size;
                    buildSurfField(surf, cfg, faces, patches, periodicFaces, id, sPts, userFaceSize, diag);
                }
                if (cfg.autoFaces) // planar faces: analytic planes, or faces whose pass-1 triangles are all coplanar
                {
                    for (auto& f : faces)
                    {
                        bool flat = f.type == "Plane";
                        if (!flat)
                        {
                            std::vector<std::size_t> t2, n2;
                            pm::kern::store().getElementsByType(2, t2, n2, f.tag);
                            Vec3 N;
                            for (size_t i = 0; i + 2 < n2.size(); i += 3)
                            {
                                Vec3 a = sPts[id.at(n2[i])];
                                N = N + cross(sPts[id.at(n2[i + 1])] - a, sPts[id.at(n2[i + 2])] - a);
                            }
                            flat = n2.size() >= 3 && mag(N) > 0;
                            const Vec3 u = unit(N), p0 = flat ? sPts[id.at(n2[0])] : Vec3{};
                            for (size_t i = 0; flat && i + 2 < n2.size(); i += 3)
                            {
                                Vec3 a = sPts[id.at(n2[i])], S = cross(sPts[id.at(n2[i + 1])] - a, sPts[id.at(n2[i + 2])] - a);
                                if (mag(S) > 0 && dot(unit(S), u) < 0.99985) flat = false; // within 1 degree
                                for (int k = 0; k < 3; ++k)
                                    if (std::abs(dot(sPts[id.at(n2[i + k])] - p0, u)) > 1e-6 * diag) flat = false;
                            }
                        }
                        if (flat) planar.insert(f.tag);
                    }
                    for (auto& [a, b] : periodicFaces) // periodic partners are sized alike
                        if (!planar.count(a) || !planar.count(b)) planar.erase(a), planar.erase(b);
                }
                if (cfg.uniformFaces || cfg.autoFaces)
                {
                    // One size per CAD face: what curvature asks for on most of the face (lower quartile of the
                    // pass-1 sizes), never more than faceSizeRatio times the size of a face sharing an edge.
                    // auto: the per-face size is used on curved faces only (as with uniform); planar faces are graded below.
                    for (auto& f : faces)
                    {
                        std::vector<std::size_t> nt;
                        std::vector<double> c, p;
                        pm::kern::store().getNodes(nt, c, p, 2, f.tag, false, false);
                        if (nt.size() < 3) pm::kern::store().getNodes(nt, c, p, 2, f.tag, true, false);
                        std::vector<double> hs;
                        for (auto t : nt)
                            if (id.count(t)) hs.push_back(sH[id[t]]);
                        std::sort(hs.begin(), hs.end());
                        const double h = hs.empty() ? cfg.maxSize : hs[size_t(0.25 * (hs.size() - 1))];
                        // intermediate request: stays >= minSize also with boiBelowMinSize (the BOI cap and the local
                        // floor are applied by the size callback; see SizeFloor)
                        faceH[f.tag] = std::max(cfg.minSize, std::min(cfg.maxSize, h));
                        if (std::getenv("PM_YUZ_BOYUT_DEBUG"))
                            std::printf("[YUZBOYUT] yuz=%d ic_dugum=%zu p25=%.4g\n", f.tag, hs.size(), h);
                    }
                    for (auto& [name, size] : cfg.faceSizes)
                        for (auto* f : patchFaces(name)) faceH[f->tag] = std::max(cfg.minSize, std::min(faceH[f->tag], size));
                    if (ifaceSizing)
                    {
                        ifaceP.clear(), ifaceHh.clear();
                        for (auto& R : ifR) pmyerel::arayuzKaynaklari(R, ifaceP, ifaceHh);
                        double lo = 1e300, hi = 0;
                        for (auto& h : ifaceHh) lo = std::min(lo, h), hi = std::max(hi, h), h = std::max(cfg.minSize, std::min(cfg.maxSize, h));
                        if (!ifaceP.empty())
                        {
                            ifaceUp.build(ifaceP, ifaceHh, slope), ifaceUpOn = true;
                            if (ifaceSizing == 2)
                            {
                                std::vector<double> neg(ifaceHh.size());
                                for (size_t i = 0; i < neg.size(); ++i) neg[i] = -ifaceHh[i];
                                ifaceLow.build(ifaceP, neg, slope), ifaceLowOn = true;
                            }
                        }
                        surfLog("    interfaceSizing %s: %zu interface nodes are size sources (real edge length %.3g .. %.3g)\n",
                                ifaceSizing == 2 ? "buffer" : "on", ifaceP.size(), ifaceP.empty() ? 0.0 : lo, hi);
                    }
                    for (auto& f : faces) // upper limit from the neighbour region / the wall thickness (CHT, pm_cht.hpp)
                        if (auto it = sizeRecIn.faceMax.find(f.tag); it != sizeRecIn.faceMax.end()) faceH[f.tag] = std::max(cfg.minSize, std::min(faceH[f.tag], it->second));
                    std::set<int> recFixed; // faces sized by the record of the one-piece model (sizeRecordRead): not changed below
                    for (auto& f : faces)
                    {
                        auto it = sizeRecIn.faceH.find(f.tag);
                        if (it != sizeRecIn.faceH.end()) faceH[f.tag] = it->second, recFixed.insert(f.tag);
                    }
                    if (sizeRecIn.on) surfLog("    sizeRecordRead: %zu of %zu faces sized by the record, %zu outside sources\n", recFixed.size(), faces.size(), sizeRecIn.sp.size());
                    std::map<int, std::vector<int>> curveFaces;
                    for (auto& f : faces)
                    {
                        std::vector<int> up, down;
                        pm::kern::geom().getAdjacencies(2, f.tag, up, down);
                        for (int c : down) curveFaces[std::abs(c)].push_back(f.tag);
                    }
                    // auto: a curve between a planar and a curved face gets the smaller of the curved face size and the
                    // planar side's pass-1 size on that curve (thin strips, short edges), not the planar face's size
                    std::map<int, double> curveP;
                    for (auto& [c, fl] : curveFaces)
                    {
                        int nPl = 0;
                        for (int t : fl) nPl += int(planar.count(t));
                        if (!nPl || nPl == int(fl.size())) continue;
                        std::vector<std::size_t> nt;
                        std::vector<double> co, p, hs;
                        pm::kern::store().getNodes(nt, co, p, 1, c, true, false);
                        for (auto t : nt)
                            if (id.count(t)) hs.push_back(sH[id[t]]);
                        std::sort(hs.begin(), hs.end());
                        if (!hs.empty()) curveP[c] = std::max(cfg.minSize, hs[size_t(0.25 * (hs.size() - 1))]); // intermediate (SizeFloor)
                    }
                    for (bool changed = true; changed;)
                    {
                        changed = false;
                        for (auto& [c, fl] : curveFaces)
                        {
                            double m = 1e300;
                            for (int t : fl) m = std::min(m, faceH[t]);
                            for (int t : fl)
                                if (faceH[t] > cfg.faceSizeRatio * m * (1 + 1e-9) && !recFixed.count(t)) faceH[t] = cfg.faceSizeRatio * m, changed = true;
                        }
                        for (auto& [a, b] : periodicFaces)
                            if (std::abs(faceH[a] - faceH[b]) > 1e-12 * cfg.maxSize && !(recFixed.count(a) && recFixed.count(b)))
                                faceH[a] = faceH[b] = std::min(faceH[a], faceH[b]), changed = true;
                    }
                    for (auto& [c, fl] : curveFaces)
                    {
                        double m = curveP.count(c) ? curveP[c] : 1e300;
                        for (int t : fl)
                            if (!planar.count(t)) m = std::min(m, faceH[t]);
                        if (m < 1e300) curveH[c] = m; // auto: curves between planar faces only are graded
                    }
                    if (cfg.autoFaces)
                    {
                        // Sources of the graded size: curved faces and their curves (their per-face size), curves between
                        // planar faces only (their pass-1 size: curve curvature, short edges, local sizing).  Interior
                        // pass-1 nodes of planar faces are not sources (MeshSizeExtendFromBoundary made them fine).
                        std::vector<double> src(sPts.size(), 1e300);
                        auto mark = [&](int dim, int tag, double h) {
                            std::vector<std::size_t> nt;
                            std::vector<double> c, p;
                            pm::kern::store().getNodes(nt, c, p, dim, tag, true, false);
                            for (auto t : nt)
                                if (id.count(t)) src[id[t]] = std::min(src[id[t]], h < 0 ? sH[id[t]] : h);
                        };
                        for (auto& f : faces)
                            if (!planar.count(f.tag)) mark(2, f.tag, faceH[f.tag]);
                        for (auto& [c, fl] : curveFaces) mark(1, c, curveH.count(c) ? curveH[c] : -1);
                        if (surf.active) // the planar faces grow from what the final pass really uses on these nodes
                            for (size_t i = 0; i < sPts.size(); ++i)
                                if (src[i] < 1e300) src[i] = std::min(src[i], surf.h[i]);
                        std::vector<Vec3> gp;
                        std::vector<double> gh;
                        for (size_t i = 0; i < sPts.size(); ++i)
                            if (src[i] < 1e300) gp.push_back(sPts[i]), gh.push_back(std::max(cfg.minSize, std::min(cfg.maxSize, src[i]))); // intermediate (SizeFloor)
                        if (!cfg.sizeRecWrite.empty()) sizeRecOut.sp = gp, sizeRecOut.sh = gh;
                        // (yerel yeniden ag) sources this region does not see: the neighbouring geometry of the one-piece model
                        // (record) and the real edge lengths of the frozen interfaces (interfaceRead)
                        for (size_t i = 0; i < sizeRecIn.sp.size(); ++i)
                            gp.push_back(sizeRecIn.sp[i]), gh.push_back(std::max(cfg.minSize, std::min(cfg.maxSize, sizeRecIn.sh[i])));
                        for (size_t i = 0; i < ifaceP.size(); ++i) gp.push_back(ifaceP[i]), gh.push_back(ifaceHh[i]);
                        graded.build(gp, gh, slope);
                        cfg.gradedFaces = planar;
                        if (cfg.localFaces) // every face is graded inside
                            for (auto& f : faces) cfg.gradedFaces.insert(f.tag);
                        double hMin = 1e300, hMax = 0;
                        for (auto& f : faces)
                            if (!planar.count(f.tag)) hMin = std::min(hMin, faceH[f.tag]), hMax = std::max(hMax, faceH[f.tag]);
                        surfLog("    auto face sizing: %zu curved faces with one size each (%.3g .. %.3g), %zu planar faces graded\n"
                                    "    from their edges at growth rate %.2f up to %.3g\n", faces.size() - planar.size(), hMin, hMax,
                                    planar.size(), cfg.growth, cfg.maxSize);
                    }
                    else
                    {
                        std::fill(sH.begin(), sH.end(), 1e300);
                        double hMin = 1e300, hMax = 0;
                        for (auto& f : faces)
                        {
                            std::vector<std::size_t> nt;
                            std::vector<double> c, p;
                            pm::kern::store().getNodes(nt, c, p, 2, f.tag, true, false);
                            for (auto t : nt)
                                if (id.count(t)) sH[id[t]] = std::min(sH[id[t]], faceH[f.tag]);
                            hMin = std::min(hMin, faceH[f.tag]), hMax = std::max(hMax, faceH[f.tag]);
                        }
                        for (auto& h : sH) h = std::min(h, cfg.maxSize);
                        surfLog("    uniform face sizing: one size per CAD face, %.3g .. %.3g (ratio between neighbours <= %.2f)\n", hMin, hMax,
                                    cfg.faceSizeRatio);
                    }
                }
                for (int sweep = 0; sweep < 30 && !cfg.uniformFaces && !cfg.autoFaces; ++sweep) // limit the size gradient to the growth rate
                {
                    bool changed = false;
                    for (auto& [a, b] : edges)
                    {
                        double l = mag(sPts[a] - sPts[b]);
                        if (sH[a] > sH[b] + slope * l + 1e-12) sH[a] = sH[b] + slope * l, changed = true;
                        if (sH[b] > sH[a] + slope * l + 1e-12) sH[b] = sH[a] + slope * l, changed = true;
                    }
                    if (!changed) break;
                }
            }
            sizeTree.build(sPts);
            tSizeField.done();
            g_surfLog = nullptr;
        };
        if (pass1Skipped)
        {
            // what the later stages read from pass 1: the face sets and (uniform / graded sizing) the carrier sizes of
            // the volume callback; the surface callbacks (dim 0..2) are not called again once pass 2 is loaded
            planar.insert(p1rec.planar.begin(), p1rec.planar.end());
            cfg.gradedFaces = std::set<int>(p1rec.graded.begin(), p1rec.graded.end());
            for (size_t i = 0; i < p1rec.h.size(); ++i) sPts.push_back({p1rec.pts[3 * i], p1rec.pts[3 * i + 1], p1rec.pts[3 * i + 2]});
            sH = p1rec.h;
            sizeTree.build(sPts);
        }
        else runPass1();
        if (!cfg.sizeRecWrite.empty())
        {
            if (pass1Skipped || !(cfg.uniformFaces || cfg.autoFaces)) throw std::runtime_error("sizeRecordWrite: needs faceSizing auto | uniform and no surfaceLoad");
            pmyerel::boyutYaz(cfg.sizeRecWrite, faceH, sizeRecOut.sp, sizeRecOut.sh);
            std::printf("[BOLGE] sizeRecordWrite %s: %zu faces, %zu sources\n", cfg.sizeRecWrite.c_str(), faceH.size(), sizeRecOut.sp.size());
            if (cfg.sizeRecOnly)
            {
                stages.end("SURFACE", "boyut_kaydi");
                std::printf("RESULT: size record written  (%.1fs)\n", elapsed());
                kernelStop();
                return 0;
            }
        }
        // Called concurrently by Gmsh when it meshes in parallel: read-only lookups only (find, no operator[]),
        // const kd-trees, no shared scratch state.
        // Size before the BOI bodies; with BOI bodies the result is capped by them (all sizing modes, surface pass 2 and tets)
        // size floor at a point (SizeFloor): minSize, or the BOI-graded value below it with boiBelowMinSize on
        auto floorAt = [&](double x, double y, double z) { return sizeFloor.on ? sizeFloor({x, y, z}) : cfg.minSize; };
        auto baseSize0 = [&](int dim, int tag, double x, double y, double z, double lc) {
            const bool perFace = cfg.uniformFaces || cfg.autoFaces;
            if (perFace && dim == 2 && !planar.count(tag))
            {
                auto it = faceH.find(tag);
                if (it != faceH.end()) return std::max(floorAt(x, y, z), std::min(lc, ifaceClamp(it->second, x, y, z)));
            }
            if (perFace && dim == 1)
            {
                auto it = curveH.find(tag);
                if (it != curveH.end()) return std::max(floorAt(x, y, z), std::min(lc, ifaceClamp(it->second, x, y, z)));
            }
            const double cap = dim == 3 ? hCellMax : cfg.maxSize; // volume fill: maxCellSize, curves and faces: maxSize
            // volume: volumeSizeScale scales the GRADED size (the tet mesher realises longer edges than it is given),
            // the explicit cell size cap is a limit on the finished cells and stays unscaled (cellEdgeFactor calibrates it)
            const double fs = dim == 3 ? cfg.volumeSizeScale : 1.0;
            if (cfg.autoFaces && ifaceLowOn && dim >= 2) // interfaceSizing buffer: never below what the frozen interface grades down to
                return std::max(floorAt(x, y, z), std::min({lc, cap, fs * std::max(graded({x, y, z}, cap / fs), -ifaceLow({x, y, z}, 0.0))}));
            if (cfg.autoFaces) return std::max(floorAt(x, y, z), std::min({lc, cap, fs * graded({x, y, z}, cap / fs)}));
            double d;
            int i = sizeTree.nearest({x, y, z}, &d);
            double h = std::min(cap, fs * (sH[i] + slope * d));
            return std::max(floorAt(x, y, z), std::min(lc, h));
        };
        // Final-pass surface field (pm_surf.hpp): faceSizing local -> the local field alone on points, curves and faces
        // (combination rule: minimum with the Gmsh background fields lc, floor minSize); other modes -> the existing
        // value, never above the local requests (curvature / proximity / width).  The volume (dim 3) is unchanged.
        auto baseSize = [&](int dim, int tag, double x, double y, double z, double lc) {
            if (dim < 3 && pass1Skipped) nSurfCbAfterSkip++; // never expected (see the check after the TET stage)
            if (!surf.active || dim > 2) return baseSize0(dim, tag, x, y, z, lc);
            const double hs = surf.eval(dim, tag, x, y, z);
            if (cfg.localFaces) return std::max(floorAt(x, y, z), std::min(lc, hs));
            return std::max(floorAt(x, y, z), std::min(baseSize0(dim, tag, x, y, z, lc), hs));
        };
        SizeCallback sizeCb = baseSize; // the existing size field (sizeGrowth envelope uses it for the volume as well)
        if (!boiField.empty())
            sizeCb = [&](int dim, int tag, double x, double y, double z, double lc) {
                const double h = baseSize(dim, tag, x, y, z, lc);
                return std::max(floorAt(x, y, z), boiField({x, y, z}, h));
            };
        pm::kern::mesher().setSizeCallback(gmshThreadProbe(sizeCb));
        // boiBelowMinSize: pass 1 ran with Mesh.MeshSizeMin = minSize (no callback); from pass 2 on every size goes through
        // a callback that applies the local floor, so Gmsh's global clip is lowered to the smallest BOI size
        if (sizeFloor.on) pm::kern::session().setOptionNumber("Mesh.MeshSizeMin", sizeFloor.lowest);
        if (cfg.uniformFaces || cfg.autoFaces)
        {
            pm::kern::session().setOptionNumber("Mesh.MeshSizeFromCurvature", 0);
            pm::kern::session().setOptionNumber("Mesh.MeshSizeExtendFromBoundary", 0);
            pm::kern::session().setOptionNumber("Mesh.MeshSizeFromPoints", 0);
        }
        std::printf("[3] surface mesh, pass 2 (%s)   %.1fs\n",
                    cfg.localFaces ? "local size field on every face" : cfg.autoFaces ? "curved: size per face, planar: graded" : cfg.uniformFaces ? "uniform size on every face" : "growth rate limited",
                    elapsed());
        // surfaceLoad: the saved pass-2 mesh replaces pass 2 (pm_surfreuse.hpp; already loaded when pass 1 was skipped)
        if (reuse.requested && !loadTried)
        {
            ScopedTimer timer_("surface pass 2 load saved mesh");
            loadTried = reuse.fileOk;
            pm::kern::store().clearMesh();
            pass2Loaded = surfaceReuseLoad(reuse);
        }
        // a merge was attempted: a failure after it is reported as such
        if (!pass2Loaded && loadTried) reuse.reason += " (yuklemeden sonra yeniden uretildi: Gmsh numara sayaclari normal kosudan farkli olabilir)";
        if (!pass2Loaded)
        {
            ScopedTimer timer_("surface pass 2 clear + generate(2)");
            pm::kern::store().clearMesh();
            gmshThreadProbeBegin();
            {
                GmshInvalidCapture cap2(2);
                if (cfg.ifaceRead.empty()) pm::kern::mesher().generate(2);
                else
                {
                    std::vector<pmif::Frozen> fz(ifR.size());
                    for (size_t k = 0; k < ifR.size(); ++k)
                    {
                        fz[k].R = &ifR[k];
                        for (auto& f : faces)
                            if (f.patch >= 0 && patches[f.patch].name == cfg.ifaceRead[k].patch) fz[k].faceTags.push_back(f.tag);
                    }
                    pmif::meshWithFrozen(fz, diag);
                }
                cap2.finish();
            }
            std::printf("[THREADS] gmsh yuzey (1B/2B, gecis 2): istenen=%d%s kullanilan=%d (boyut geri cagrisini yapan farkli is parcacigi)%s\n",
                        gmshThreadsResolved(cfg.surfaceThreads), cfg.surfaceThreads == 0 ? " (0 = tumu)" : "", gmshThreadProbeEnd(), gmshProbeProf().c_str());
        }
        if (reuse.requested)
        {
            std::printf("[SURFACE] yeniden_kullanim=%s dosya=\"%s\"%s neden=\"%s\"\n", pass2Loaded ? "evet" : "hayir", reuse.loadFile.c_str(),
                        pass2Loaded ? (" dugum=" + std::to_string(reuse.savedNodes) + " ucgen=" + std::to_string(reuse.savedTris)).c_str() : "",
                        reuse.reason.c_str());
            std::string ex = std::string("{\"istendi\": true, \"dosya\": \"") + jsonEscape(reuse.loadFile) + "\", \"kullanildi\": " +
                             (pass2Loaded ? "true" : "false") + ", \"neden\": \"" + jsonEscape(reuse.reason) + "\"}";
            run.extra.push_back({"yuzey_yeniden_kullanim", ex});
        }
        if (!cfg.surfaceSave.empty())
        {
            ScopedTimer timer_("surface mesh save");
            long bytes = 0;
            size_t nn = 0, nt = 0;
            if (pass2Loaded) nn = size_t(reuse.savedNodes), nt = size_t(reuse.savedTris);
            std::string err;
            if (pass2Loaded) err = surfaceReuseCopy(reuse, bytes);
            else
            {
                Pass1Record rec; // what a load run needs from pass 1 (pm_surfreuse.hpp)
                rec.log = p1log;
                rec.planar.assign(planar.begin(), planar.end());
                rec.graded.assign(cfg.gradedFaces.begin(), cfg.gradedFaces.end());
                if (!cfg.autoFaces) // uniform / graded: the volume callback reads the carrier sizes
                {
                    for (auto& q : sPts) rec.pts.insert(rec.pts.end(), {q.x, q.y, q.z});
                    rec.h = sH;
                }
                err = surfaceReuseSave(reuse, rec.encode(), bytes, nn, nt);
            }
            if (err.empty())
                std::printf("[SURFACE] kayit dosya=\"%s\" dugum=%zu ucgen=%zu boyut_MB=%.2f%s\n", reuse.saveFile.c_str(), nn, nt, bytes / 1048576.0,
                            pass2Loaded ? " kaynak=yuklenen_dosya" : "");
            else std::printf("WARNING: surfaceSave %s: the surface mesh was not saved (%s)\n", reuse.saveFile.c_str(), err.c_str());
        }
        if (cfg.surfImprove) improveSurfaceMesh(cfg, faces, periodicFaces); // before the BL: no column exists yet
        for (size_t k = 0; k < ifW.size(); ++k) // (v33.6, A1) the surface mesh of the interface as the later stages read it
        {
            std::vector<int> ft;
            for (auto& f : faces)
                if (f.patch >= 0 && patches[f.patch].name == cfg.ifaceWrite[k].patch) ft.push_back(f.tag);
            ifW[k].ents = pmif::recordSurface(ft);
        }
        std::string sizePhase = "BL-oncesi: yuzey agi (duvar koordinatlari, yuzey kenar boyutu)"; // production phase of the volume size sources
        ScopedTimer tTetSize("tet size field from surface mesh");
        if (cfg.autoFaces) // tet sizes grow from the final surface mesh at growthRate (exact minimum over all surface nodes)
        {
            std::vector<std::size_t> nodeTags, et, en;
            std::vector<double> coord, par;
            pm::kern::store().getNodes(nodeTags, coord, par, -1, -1, false, false);
            std::unordered_map<std::size_t, int> id;
            std::vector<Vec3> gp(nodeTags.size());
            for (size_t i = 0; i < nodeTags.size(); ++i) id[nodeTags[i]] = int(i), gp[i] = {coord[3 * i], coord[3 * i + 1], coord[3 * i + 2]};
            std::vector<double> sum(gp.size(), 0), gh;
            std::vector<int> cnt(gp.size(), 0);
            pm::kern::store().getElementsByType(2, et, en);
            for (size_t i = 0; i < en.size(); i += 3)
                for (int e = 0; e < 3; ++e)
                {
                    const int a = id.at(en[i + e]), b = id.at(en[i + (e + 1) % 3]);
                    const double l = mag(gp[a] - gp[b]); // interior edges counted twice at both ends: plain mean
                    sum[a] += l, sum[b] += l, cnt[a]++, cnt[b]++;
                }
            std::vector<Vec3> vp;
            for (size_t i = 0; i < gp.size(); ++i)
                if (cnt[i]) vp.push_back(gp[i]), gh.push_back(std::min(cfg.maxSize, sum[i] / cnt[i]));
            graded.build(vp, gh, slope);
        }
        tTetSize.done();

        if (!cfg.surfaceOnly.empty())
        {
            size_t nTris = 0;
            writeSurfaceVtk(cfg.surfaceOnly, faces, &nTris);
            std::printf("  surface mesh: %zu triangles, written to %s\n", nTris, cfg.surfaceOnly.c_str());
            stages.end("SURFACE", reuse.requested ? std::string("yeniden_kullanim=") + (pass2Loaded ? "evet" : "hayir") : std::string());
            std::printf("RESULT: surface mesh generated  (%.1fs)\n", elapsed());
            kernelStop();
            return 0;
        }
        stages.end("SURFACE", reuse.requested ? std::string("yeniden_kullanim=") + (pass2Loaded ? "evet" : "hayir") : std::string());

        // ---------------------------------------------- regions, walls, orientation (specification section 2)
        stages.begin("REGIONS");
        BlFirst B;
        const bool legacyLayers = !cfg.layerFirst && cfg.nLayers > 0 && !cfg.layerPatches.empty();
        {
            ScopedTimer timer_("regions: surface checks + wall selection");
            B.patchBL.assign(patches.size(), 0);
            bool want = cfg.layersGiven && cfg.nLayers > 0;
            if (cfg.layersGiven && cfg.nLayers > 0 && cfg.layerPatches.empty())
            {
                // explicit decision instead of a silent "all walls": nothing is selected, so nothing gets layers
                std::printf("[BL] decision: 'layers' was given WITHOUT 'patches' - the wall selection is ambiguous, layers are NOT applied to any "
                            "wall (name the wall patches after 'patches')\n");
                want = false;
            }
            for (auto& name : cfg.layerPatches)
            {
                if (!patchId.count(name)) throw std::runtime_error("layers: unknown patch '" + name + "' (layers are applied to the named wall patches only)");
                const Patch& pt = patches[patchId[name]];
                if (pt.type != "wall")
                    throw std::runtime_error("layers: patch '" + name + "' has type " + pt.type + "; layers grow from walls only (inlets, outlets, "
                                             "symmetry and periodic patches are never walls)");
                B.patchBL[patchId[name]] = 1;
            }
            bl::blProf().lap("(regions: before)");
            B.sm = extractSurface(faces, B.patchBL);
            bl::blProf().lap("REGIONS: extractSurface (gmsh)");
            // 1e-9 of the bounding-box diagonal, capped at 1e-4 x minSize (v33.2): a larger far field alone does not turn
            // the CAD micro edges of the body into coincident nodes / degenerate triangles of a coarser tolerance
            const double mergeTol = bl::surfaceMergeTol(diag, cfg.minSize);
            const bool tolCapped = bl::surfaceMergeTolCapped(diag, cfg.minSize);
            // (v33.2) the coincident pairs joined by a mesh edge (micro edges), named only when there are some
            auto linkedNote = [](const bl::SurfaceCheck& k) {
                return k.nCoincidentLinked > 0 ? " (" + std::to_string(k.nCoincidentLinked) + " of them joined by a mesh edge: micro edges)" : std::string();
            };
            B.check = bl::checkSurface(B.sm.s, mergeTol, ompThreads());
            bl::blProf().lap("REGIONS: checkSurface");
            const bl::SurfaceCheck& c = B.check;
            std::printf("    surface: %ld triangles, %ld nodes, %ld edges; %d closed shell(s)%s; enclosed volume %.8g, area %.6g\n", c.nTris, c.nNodes,
                        c.nEdges, c.nShells, c.nInnerShells ? (" (" + std::to_string(c.nInnerShells) + " bounding holes in the fluid)").c_str() : "",
                        c.volume, c.area);
            std::printf("    surface checks: free edges %ld, non-manifold edges %ld, duplicate triangles %ld, degenerate triangles %ld, coincident "
                        "nodes %ld%s, orientable %s\n",
                        c.nFreeEdges, c.nNonManifoldEdges, c.nDuplicateTris, c.nDegenerateTris, c.nCoincidentNodes, linkedNote(c).c_str(),
                        c.orientable ? "yes" : "NO");
            std::printf("    tolerance %.3g geometry units = %.3g m (%s, scale %g); edge length %.4g .. %.4g; nothing merged\n",
                        mergeTol, mergeTol * cfg.scale, tolCapped ? "1e-4 x minSize: below 1e-9 x bounding-box diagonal" : "1e-9 x bounding-box diagonal",
                        cfg.scale, c.minEdge, c.maxEdge);
            if (c.nCoincidentLinked > 0 && c.topologyOk())
                std::printf("    the degenerate triangles / coincident nodes come from mesh edges not longer than the tolerance (CAD micro edges): "
                            "the surface cleanup / degenerate repair collapses them and the surface is checked again\n");
            {
                std::string wl, ol;
                for (size_t p = 0; p < patches.size(); ++p)
                    (B.patchBL[p] ? wl : ol) += " " + patches[p].name + (B.patchBL[p] ? "" : "(" + patches[p].type + ")");
                if (cfg.layersGiven && cfg.nLayers > 0)
                    std::printf("[BL] decision: layers on the user-selected wall patch(es):%s;  no layers on:%s\n", wl.empty() ? " (none)" : wl.c_str(),
                                ol.empty() ? " (none)" : ol.c_str());
            }
            B.active = want && cfg.layerFirst;
            // [AUTO-SURF] (v32) census of CAD micro features (read-only; a log line only when there are some).
            // surfaceCleanup first (v33.1, default): the census runs in every pass (layers or not) and a surface with micro
            // features is cleaned here from the first pass on.  onFail (v33): only with layers first, and the cleanup
            // runs only in a pass started because the raw surface failed (g_sf.on).  off: neither.
            const bool cleanFirst = cfg.surfaceCleanup == 0, cleanOnFail = cfg.surfaceCleanup == 1;
            const bl::MicroOptions microOpt{1e-3 * cfg.minSize, 1e-2 * cfg.minSize};
            bool surfClean = false;
            bl::CapOptions capOpt;
            if ((cleanOnFail && B.active) || cleanFirst)
            {
                capOpt = gmshCapOptions(cfg.minSize);
                const std::vector<bl::CurveEdge> curves0 = surfaceCurveEdges(B.sm);
                const bl::MicroScan ms = bl::scanMicroFeatures(B.sm.s, microOpt, &curves0, &capOpt);
                B.nMicroFeatures = ms.nEdges + ms.nFins + ms.nCaps;
                if (cleanFirst && ms.any())
                    g_sf = SurfFixState(), g_sf.on = true, g_sf.nEdges = ms.nEdges, g_sf.nNeedles = ms.nNeedles, g_sf.nFins = ms.nFins,
                    g_sf.nSites = long(ms.sites.size()), g_sf.shortest = ms.shortest, g_sf.longestMicro = ms.longestMicro, g_sf.nCaps = ms.nCaps;
                if (ms.any())
                {
                    std::string at;
                    for (auto& w : ms.sites)
                    {
                        char b[96];
                        std::snprintf(b, sizeof b, "%s(%.6g, %.6g, %.6g)", at.empty() ? "" : ", ", w.x, w.y, w.z);
                        at += b;
                    }
                    std::printf("    CAD micro features: %ld micro edge(s) of %.3g .. %.3g (limit %.3g = 1e-3 x minSize, or <= %.3g and 1e-3 x the "
                                "triangles' longest edge), %ld needle triangle(s), %ld fin(s)%s at %zu site(s): %s%s\n",
                                ms.nEdges, ms.shortest, ms.longestMicro, microOpt.maxLen, microOpt.maxLenR, ms.nNeedles, ms.nFins,
                                ms.nCaps ? (", " + std::to_string(ms.nCaps) + " cap triangle(s)").c_str() : "", ms.sites.size(),
                                at.c_str(), g_sf.on ? "" : " (collapsed automatically only if the mesh fails)");
                    if (cleanOnFail && !g_sf.on && !g_sf.tried)
                        g_sf.nEdges = ms.nEdges, g_sf.nNeedles = ms.nNeedles, g_sf.nFins = ms.nFins, g_sf.nSites = long(ms.sites.size()),
                        g_sf.shortest = ms.shortest, g_sf.longestMicro = ms.longestMicro, g_sf.nCaps = ms.nCaps;
                    if (cleanFirst)
                        std::printf("[AUTO-SURF] surface cleanup at the first pass (%ld micro edge(s), %ld fin(s), %ld cap triangle(s)); "
                                    "'surfaceCleanup onFail' restores the v33 behaviour\n", ms.nEdges, ms.nFins, ms.nCaps);
                }
                // test hook, read only together with PM_TEST_HOOKS=1: PM_AUTOSURF_START=1 cleans the micro features / caps from the
                // first pass on in the onFail mode (the cleaned pass counts as better than any raw one)
                if (cleanOnFail && std::getenv("PM_TEST_HOOKS") && std::getenv("PM_AUTOSURF_START") && !g_sf.on && !g_sf.tried && g_jt.pass == 1 && ms.any())
                    g_sf.on = true, g_sf.score0 = std::numeric_limits<long long>::max() / 2;
                // (v33.2) coincident nodes joined by a mesh edge are micro edges: the cleanup's work, not a reason to refuse it
                surfClean = g_sf.on && ms.any() && c.topologyOk();
                if (cleanFirst && g_sf.on && !surfClean)
                {
                    g_sf.failed = "the surface is not a closed, oriented 2-manifold";
                    std::printf("[AUTO-SURF] cleanup of the micro features refused: %s; the surface is used as it is\n", g_sf.failed.c_str());
                }
            }
            // collapsed edges are at most 1e-3 x minSize long: CAD micro-edges far below the mesh resolution; the
            // geometry moves by at most that much
            const double maxLen = 1e-3 * cfg.minSize;
            // the end of a repair applied to Gmsh (both paths): the collapse lines, the surface extracted again (it must be
            // exactly the planned one) and checked
            auto finishRepair = [&](const bl::DegenerateRepair& R, const bl::Surface& plannedSurf) {
                for (auto& [b, a] : R.merged)
                {
                    auto ent = [&](int v) {
                        const int d = B.sm.s.nodeDim[size_t(v)];
                        return std::string(d == 0 ? "CAD vertex " : d == 1 ? "curve " : "face ") + std::to_string(B.sm.s.nodeTag[size_t(v)]);
                    };
                    std::printf("      collapse: node %zu (%s) merged into node %zu (%s), edge length %.4g\n", B.sm.tag[size_t(b)], ent(b).c_str(),
                                B.sm.tag[size_t(a)], ent(a).c_str(), blm::norm(B.sm.s.x[size_t(b)] - B.sm.s.x[size_t(a)]));
                }
                // the planned surface in Gmsh node tags: the surface extracted again from Gmsh must be exactly this one
                auto triKeys = [](const SurfMesh& m, const bl::Surface& s) {
                    std::vector<std::array<std::size_t, 4>> k;
                    k.reserve(s.tri.size());
                    for (size_t t = 0; t < s.tri.size(); ++t)
                    {
                        std::array<std::size_t, 3> q{m.tag[size_t(s.tri[t][0])], m.tag[size_t(s.tri[t][1])], m.tag[size_t(s.tri[t][2])]};
                        std::sort(q.begin(), q.end());
                        k.push_back({q[0], q[1], q[2], std::size_t(s.triFace[t])});
                    }
                    std::sort(k.begin(), k.end());
                    return k;
                };
                const auto planned = triKeys(B.sm, plannedSurf);
                B.sm = extractSurface(faces, B.patchBL);
                if (triKeys(B.sm, B.sm.s) != planned)
                    throw std::runtime_error("surface repair: the Gmsh surface mesh after the repair differs from the planned one (internal error)");
                {
                    std::set<std::size_t> used;
                    for (auto& q : B.sm.s.tri) used.insert(B.sm.tag[size_t(q[0])]), used.insert(B.sm.tag[size_t(q[1])]), used.insert(B.sm.tag[size_t(q[2])]);
                    if (used.size() != B.sm.tag.size())
                        throw std::runtime_error("surface repair: the Gmsh mesh keeps nodes that no triangle uses (internal error)");
                }
                B.check = bl::checkSurface(B.sm.s, mergeTol, ompThreads());
                std::printf("    surface after the repair: %ld triangles, %ld nodes, %ld edges; %d closed shell(s); enclosed volume %.8g, area %.6g\n",
                            c.nTris, c.nNodes, c.nEdges, c.nShells, c.volume, c.area);
                std::printf("    surface checks after the repair: free edges %ld, non-manifold edges %ld, duplicate triangles %ld, degenerate triangles "
                            "%ld, coincident nodes %ld%s, orientable %s; edge length %.4g .. %.4g\n",
                            c.nFreeEdges, c.nNonManifoldEdges, c.nDuplicateTris, c.nDegenerateTris, c.nCoincidentNodes, linkedNote(c).c_str(),
                            c.orientable ? "yes" : "NO", c.minEdge, c.maxEdge);
                B.nRepairCollapses += long(R.merged.size());
            };
            std::string repairWhy;
            bool microTried = false, microFallback = false; // the micro cleanup ran; it could not be planned (the v31 repair then)
            if (surfClean)
            {
                // [AUTO-SURF] micro edges, fins and caps; rounds until nothing is left to do (at most 3: a split can leave a
                // second apex of a double cap at the new curve node, a collapse can free a cap for the split)
                microTried = true;
                g_sf.nMicro = g_sf.nFin = g_sf.nVertexMerges = g_sf.nLeft = g_sf.nCap = g_sf.nCapCollapse = g_sf.nCapLeft = 0, g_sf.rounds = 0;
                long capSplitTot = 0, capCollapseTot = 0, capLeft = 0;
                double capSplitMove = 0, capCollapseMove = 0;
                std::string capWhy;
                for (int round = 1; round <= 3; ++round)
                {
                    const std::vector<bl::CurveEdge> curves = surfaceCurveEdges(B.sm);
                    // caps of the raw surface of this round: their apexes keep their fins (double caps), the collapses
                    std::vector<bl::CapTri> caps0;
                    bl::scanMicroFeatures(B.sm.s, microOpt, &curves, &capOpt, &caps0);
                    bl::MicroOptions mo = microOpt;
                    mo.capApexes = bl::capApexNodes(caps0);
                    std::set<int> plannedCollapse;
                    for (auto& cp : caps0)
                        if (cp.action == bl::CapAction::Collapse) mo.capCollapses.push_back({cp.c, cp.keep}), plannedCollapse.insert(cp.c);
                    bl::DegenerateRepair R = bl::repairDegenerateTriangles(B.sm.s, curves, mergeTol, maxLen, &mo);
                    if (R.ok) repairWhy = applyMergesToGmsh(B.sm, R.merged);
                    else repairWhy = R.why;
                    if (!R.ok || !repairWhy.empty())
                    {
                        if (round == 1) // nothing applied; not planned (!R.ok): the v31 repair if it is needed
                        {
                            g_sf.failed = repairWhy, microFallback = !R.ok;
                            std::printf("[AUTO-SURF] cleanup of the micro features refused: %s; the surface is used as it is\n", repairWhy.c_str());
                        }
                        else // a later round could not be applied (nothing of it was): the surface of the rounds before is kept
                        {
                            std::printf("[AUTO-SURF] surface cleanup round %d not applied: %s; the surface of round %d is kept\n", round, repairWhy.c_str(), round - 1);
                            repairWhy.clear();
                        }
                        break;
                    }
                    // the caps of the cleaned surface that are split now (an apex near an end / next to a periodic entity was
                    // collapsed above; a collapse found only now waits for the next round)
                    long nSplit = 0, nLeftNow = 0, nPending = 0;
                    {
                        const std::vector<bl::CapTri> caps = bl::findCaps(R.out, bl::surfaceEdgeTris(R.out), R.outCurves, capOpt);
                        std::vector<bl::CapTri> done;
                        std::vector<blm::V3> pos;
                        std::vector<int> ctag;
                        for (const bl::CapTri& cp : caps)
                        {
                            auto left = [&](const std::string& w) {
                                ++nLeftNow;
                                if (capWhy.empty())
                                {
                                    char b[128];
                                    const blm::V3 x = R.out.x[size_t(cp.c)];
                                    std::snprintf(b, sizeof b, "cap at (%.6g, %.6g, %.6g): ", x.x, x.y, x.z);
                                    capWhy = b + w;
                                }
                            };
                            if (cp.action == bl::CapAction::Report) { left(cp.why); continue; }
                            if (cp.action == bl::CapAction::Collapse)
                            {
                                if (plannedCollapse.count(cp.c)) left(R.capLeftWhy.empty() ? "no admissible collapse" : R.capLeftWhy);
                                else if (round < 3) ++nPending;
                                else left("no cleanup round left");
                                continue;
                            }
                            const std::string w = applyCapSplitToGmsh(B.sm.tag[size_t(cp.a)], B.sm.tag[size_t(cp.b)], B.sm.tag[size_t(cp.c)], B.sm.tag[size_t(cp.d)],
                                                                      cp.curve, R.out.triFace[size_t(cp.t)], R.out.triFace[size_t(cp.tOpp)], cp.param,
                                                                      &cp.onCurve.x);
                            if (!w.empty()) { left(w); continue; }
                            done.push_back(cp), pos.push_back(cp.onCurve), ctag.push_back(cp.curve), capSplitMove = std::max(capSplitMove, cp.dist), ++nSplit;
                            R.faces.insert(R.out.triFace[size_t(cp.t)]), R.faces.insert(R.out.triFace[size_t(cp.tOpp)]);
                        }
                        if (!done.empty()) bl::applyCapSplits(R.out, R.outCurves, done, pos, ctag);
                    }
                    capSplitTot += nSplit, capCollapseTot += R.nCapCollapse, capLeft = nLeftNow;
                    capCollapseMove = std::max(capCollapseMove, R.maxCapMove);
                    g_sf.nMicro += R.nMicro, g_sf.nFin += R.nFin, g_sf.nVertexMerges += R.nVertexMerges, g_sf.nLeft = R.nMicroLeft + R.nFinLeft;
                    g_sf.nCap = capSplitTot, g_sf.nCapCollapse = capCollapseTot, g_sf.nCapLeft = capLeft, g_sf.rounds = round;
                    const std::string head = round == 1 ? "surface cleanup:" : "surface cleanup round " + std::to_string(round) + ":";
                    if (!cleanFirst)
                        std::printf("[AUTO-SURF] %s %ld micro edge(s) collapsed (%ld of them CAD vertex into CAD vertex: the micro CAD curve has "
                                    "no mesh edge left), %ld fin node(s) collapsed into the fin's base edge%s; %ld triangle(s) and %zu node(s) removed, "
                                    "largest node displacement %.4g%s%s\n",
                                    head.c_str(), R.nMicro, R.nVertexMerges, R.nFin,
                                    R.nDegenerate ? (", " + std::to_string(R.nDegenerate) + " degenerate triangle(s) left to the degenerate repair").c_str() : "",
                                    R.nRemovedTris, R.merged.size(), R.maxEdge, R.nMicroLeft + R.nFinLeft ? "; left (no admissible collapse): " : "",
                                    R.nMicroLeft + R.nFinLeft ? (std::to_string(R.nMicroLeft) + " micro edge(s), " + std::to_string(R.nFinLeft) + " fin node(s): " + R.leftWhy).c_str() : "");
                    else
                        std::printf("[AUTO-SURF] %s %ld micro edge(s) collapsed (%ld of them CAD vertex into CAD vertex: the micro CAD curve has "
                                    "no mesh edge left; geometry moved by <= %.4g), %ld fin node(s) collapsed into the fin's base edge (face nodes moved "
                                    "inside their CAD face by <= %.4g)%s; %ld triangle(s) and %zu node(s) removed%s%s\n",
                                    head.c_str(), R.nMicro, R.nVertexMerges, R.maxMicroMove, R.nFin, R.maxFinMove,
                                    R.nDegenerate ? (", " + std::to_string(R.nDegenerate) + " degenerate triangle(s) left to the degenerate repair").c_str() : "",
                                    R.nRemovedTris, R.merged.size(), R.nMicroLeft + R.nFinLeft ? "; left (no admissible collapse): " : "",
                                    R.nMicroLeft + R.nFinLeft ? (std::to_string(R.nMicroLeft) + " micro edge(s), " + std::to_string(R.nFinLeft) + " fin node(s): " + R.leftWhy).c_str() : "");
                    if (nSplit + R.nCapCollapse + nLeftNow + nPending > 0)
                        std::printf("[AUTO-SURF] cap triangles (a face node on a curve edge, standing across the wall): %ld split (the node moved onto "
                                    "the curve by <= %.4g), %ld collapsed into an end of the curve edge (face node moved inside its CAD face by <= %.4g)%s%s%s\n",
                                    nSplit, capSplitMove, R.nCapCollapse, R.maxCapMove, nPending ? (", " + std::to_string(nPending) + " to the next round").c_str() : "",
                                    nLeftNow ? ", left " : "", nLeftNow ? (std::to_string(nLeftNow) + ": " + capWhy).c_str() : "");
                    finishRepair(R, R.out);
                    g_sf.shortestAfter = c.minEdge;
                    if (!c.ok()) { repairWhy = "the repaired surface still fails the checks"; break; }
                    // one more round only when this one changed the mesh and something is left to do (onFail: only for
                    // caps: a surface with micro edges / fins alone is cleaned in one round, as in v33)
                    if (round == 3 || (R.merged.empty() && nSplit == 0)) break;
                    const std::vector<bl::CurveEdge> curves1 = surfaceCurveEdges(B.sm);
                    const bl::MicroScan ms1 = bl::scanMicroFeatures(B.sm.s, microOpt, &curves1, &capOpt);
                    const bool more = ms1.nCaps > 0 || (cleanFirst && (ms1.nFins > R.nFinLeft || ms1.nEdges > R.nMicroLeft));
                    if (!more) break;
                }
            }
            // Automatic repair of degenerate triangles: only when they are the ONLY defect and they would stop the run
            // (layers first); every other run, and every surface without such triangles, is not touched.  It also runs
            // when the micro cleanup could not be planned (a refused micro cleanup falls back to the v31 repair alone).
            if ((!microTried || microFallback) && !c.ok() && B.active && c.nDegenerateTris > 0 && c.topologyOk())
            {
                bl::DegenerateRepair R = bl::repairDegenerateTriangles(B.sm.s, surfaceCurveEdges(B.sm), mergeTol, maxLen, nullptr);
                if (R.ok) repairWhy = applyMergesToGmsh(B.sm, R.merged);
                else repairWhy = R.why;
                if (R.ok && repairWhy.empty())
                {
                    std::string fl, at;
                    for (int f : R.faces) fl += (fl.empty() ? "" : "/") + std::to_string(f);
                    for (auto& w : R.where)
                    {
                        char b[96];
                        std::snprintf(b, sizeof b, "%s(%.6g, %.6g, %.6g)", at.empty() ? "" : ", ", w.x, w.y, w.z);
                        at += b;
                    }
                    std::printf("    surface repair: %ld degenerate triangle(s) removed by collapsing %zu edge(s) of length <= %.4g (limit %.4g = 1e-3 x "
                                "minSize; CAD faces %s, at %s); %ld triangle(s) and %zu node(s) removed in total; the geometry moved by <= %.4g\n",
                                R.nDegenerate, R.merged.size(), R.maxEdge, maxLen, fl.c_str(), at.c_str(), R.nRemovedTris, R.merged.size(), R.maxEdge);
                    finishRepair(R, R.out);
                    if (!c.ok()) repairWhy = "the repaired surface still fails the checks";
                }
            }
            // (v33.1) invariant of the surface cleanup: no triangle stands across the wall (caps, needles); what is left is
            // reported (the dual safety net and CHECK see it), the mesh is built
            if (cleanFirst)
            {
                std::vector<blm::V3> where;
                B.standingNodes.clear();
                g_sf.nStanding = bl::countStandingTriangles(B.sm.s, bl::surfaceEdgeTris(B.sm.s), &where, &B.standingNodes);
                if (g_sf.nStanding > 0)
                {
                    std::string at;
                    for (auto& w : where)
                    {
                        char b[96];
                        std::snprintf(b, sizeof b, "%s(%.6g, %.6g, %.6g)", at.empty() ? "" : ", ", w.x, w.y, w.z);
                        at += b;
                    }
                    std::printf("[SURF] WARNING %ld standing triangle(s) left at %s (largest angle > 150 deg, normal > 60 deg from all its "
                                "neighbours: a surface defect the cleanup did not remove)\n", g_sf.nStanding, at.c_str());
                }
                std::sort(B.standingNodes.begin(), B.standingNodes.end());
                B.standingNodes.erase(std::unique(B.standingNodes.begin(), B.standingNodes.end()), B.standingNodes.end());
            }
            // (v33.9) coincident nodes not joined by an edge: where they are, of which kind, which CAD faces / patches meet there
            B.pinchNodes.clear();
            g_nPointContact = 0;
            std::string pinchMsg; // the same text for the error message (first 4 pairs)
            if (!c.coUnlinked.empty())
            {
                const bl::Surface& ss = B.sm.s;
                std::map<int, std::set<int>> nodeFaces, nodePatches;
                for (const auto& pr : c.coUnlinked) nodeFaces[pr[0]], nodeFaces[pr[1]], nodePatches[pr[0]], nodePatches[pr[1]];
                for (size_t t = 0; t < ss.tri.size(); ++t)
                    for (int v : ss.tri[t])
                        if (auto it = nodeFaces.find(v); it != nodeFaces.end())
                            it->second.insert(ss.triFace[t]), nodePatches[v].insert(ss.triPatch[t]);
                auto join = [](const std::set<int>& f, auto&& name) {
                    std::string r;
                    for (int x : f) r += (r.empty() ? "" : ",") + name(x);
                    return r;
                };
                auto faceName = [](int f) { return std::to_string(f); };
                auto patchName = [&](int p) { return p >= 0 && size_t(p) < patches.size() ? patches[size_t(p)].name : std::to_string(p); };
                for (size_t k = 0; k < c.coUnlinked.size(); ++k)
                {
                    const int a = c.coUnlinked[k][0], b = c.coUnlinked[k][1];
                    const blm::V3 x = ss.x[size_t(a)];
                    char at[128];
                    std::snprintf(at, sizeof at, "(%.6g, %.6g, %.6g)", x.x, x.y, x.z);
                    const std::string line = std::string(at) + " tur=" + (c.coUnlinkedPoint[k] ? "nokta_temasi" : "dikis") + " yuzler=" +
                                             join(nodeFaces[a], faceName) + " | " + join(nodeFaces[b], faceName) + " yamalar=" + join(nodePatches[a], patchName) +
                                             " | " + join(nodePatches[b], patchName);
                    if (k < 32) std::printf("[SURF] cakisik_dugum %s\n", line.c_str());
                    if (k < 4) pinchMsg += (pinchMsg.empty() ? "" : "; ") + line;
                    if (c.coUnlinkedPoint[k]) B.pinchNodes.push_back(a), B.pinchNodes.push_back(b);
                }
                if (c.coUnlinked.size() > 32) std::printf("[SURF] cakisik_dugum ... (%zu cift, ilk 32 yazildi)\n", c.coUnlinked.size());
                if (c.coUnlinked.size() > 4) pinchMsg += "; ...";
                std::sort(B.pinchNodes.begin(), B.pinchNodes.end());
                B.pinchNodes.erase(std::unique(B.pinchNodes.begin(), B.pinchNodes.end()), B.pinchNodes.end());
                g_nPointContact = c.nPointContact;
            }
            if (!c.ok())
            {
                const std::string msg = "the surface mesh is not a valid closed boundary of the fluid (free edges " + std::to_string(c.nFreeEdges) +
                                        ", non-manifold edges " + std::to_string(c.nNonManifoldEdges) + ", duplicate triangles " +
                                        std::to_string(c.nDuplicateTris) + ", degenerate triangles " + std::to_string(c.nDegenerateTris) +
                                        ", coincident nodes " + std::to_string(c.nCoincidentNodes) + linkedNote(c) + (c.orientable ? "" : ", not orientable") + ")";
                // (v33.9) point contacts only (two pieces of the fluid touching in one point): with 'layerPinchPoint end' (default)
                // the layers are built, the columns at these nodes and at their periodic images end (Params::endNodes)
                const bool pinchEnd = B.active && c.pointContactsOnly() && !cfg.layerPinchError;
                const std::string pinchWhy =
                    pinchMsg.empty() ? std::string()
                                     : "; coincident nodes not joined by an edge ([SURF] cakisik_dugum): " + pinchMsg +
                                           (c.nPointContact > 0 ? " - iki akis hacmi parcasi tek noktada degiyor (CAD sikisma noktasi): MitCad'de govdeleri "
                                                                  "minSize'dan fazla ayirin ya da ortusturun" +
                                                                      std::string(c.pointContactsOnly() ? " (ya da 'layerPinchPoint end': bu dugumlerde katman kurulmaz)" : "")
                                                                : std::string());
                if (B.active && !pinchEnd)
                    throw std::runtime_error(msg + "; boundary layers need a closed manifold surface - heal the CAD model" + pinchWhy +
                                             (repairWhy.empty() ? std::string() : "; automatic repair of the degenerate triangles refused: " + repairWhy));
                if (pinchEnd)
                    std::printf("WARNING: [BL] %ld nokta temasi: bu dugumlerde katman kurulmaz (sutun sonlandirildi, komsular rampa ile iner; "
                                "layerPinchPoint end) - [SURF] cakisik_dugum satirlarina bakin\n", c.nPointContact);
                else std::printf("    WARNING: %s\n", msg.c_str());
            }
            if (!B.active || c.ok()) B.pinchNodes.clear(); // only a surface with layers that passed through its point contacts ends columns
        }
        for (size_t k = 0; k < ifW.size(); ++k) // wall interface: the surface after the cleanup of REGIONS (micro edges, fins)
            if (cfg.ifaceWrite[k].wall && B.nRepairCollapses + g_sf.nMicro + g_sf.nFin + g_sf.nCap > 0)
            {
                std::vector<int> ft;
                for (auto& f : faces)
                    if (f.patch >= 0 && patches[f.patch].name == cfg.ifaceWrite[k].patch) ft.push_back(f.tag);
                ifW[k].ents = pmif::recordSurface(ft);
            }
        stages.end("REGIONS", "kabuk=" + std::to_string(B.check.nShells) + " ucgen=" + std::to_string(B.check.nTris) +
                                  (B.nRepairCollapses ? " onarilan_kenar=" + std::to_string(B.nRepairCollapses) : std::string()));
        // test hook, read only together with PM_TEST_HOOKS=1: PM_STOP_REGIONS=1 ends the run after REGIONS (surface census /
        // cleanup / checks only; no output files)
        if (std::getenv("PM_TEST_HOOKS") && std::getenv("PM_STOP_REGIONS"))
        {
            std::printf("RESULT: stopped after REGIONS (PM_STOP_REGIONS)  (%.1fs)\n", elapsed());
            std::fflush(stdout);
            kernelStop();
            std::_Exit(0);
        }

        // --------------------------------------- boundary layers FIRST (specification sections 1, 3, 11, 15-18)
        stages.enforce = !legacyLayers;
        std::unordered_map<Tri, std::pair<int, int>, TriHash> triInfo0;
        std::unordered_map<uint64_t, int> edgeCurve0;
        // (v33.2) the feature-edge decision of the wall surface (B.sm.s), taken ONCE before the BL generator and read by
        // its sector rule (bl::Params::featureEdges), the dual (featureEdges wall / union: wallFeature; cap: the extra
        // feature list) and the [FEAT] counter.  The surface does not change between here and the dual.
        pmsf::EdgeClassResult wallEc;
        bool wallEcHave = false;
        std::vector<uint64_t> wallFeatKeys; // sorted feature edges of wallEc (surface nodes); only with CAD face border edges
        const Projector cadProject = [](int dim, int tag, Vec3& p) { return tag >= 0 && closestPoint(dim, tag, p); };
        if (B.active)
        {
            std::printf("[4] boundary layers FIRST (prism columns on the surface mesh, before the core tets): %d layers, growth %g   %.1fs\n",
                        cfg.nLayers, cfg.layerGrowth, elapsed());
            stages.begin("BL");
            ScopedTimer timer_("boundary layers first (prisms)");
            bl::Params& P = B.par;
            P.N = cfg.nLayers, P.growth = cfg.layerGrowth;
            P.mode = cfg.layerMode == 0 ? bl::Mode::FirstHeight : cfg.layerMode == 1 ? bl::Mode::AspectRatio
                     : cfg.layerMode == 3 ? bl::Mode::LastRatio : bl::Mode::Transition;
            P.value = cfg.layerMode == 0 ? cfg.firstHeight : cfg.layerMode == 1 ? cfg.aspectRatio : cfg.transition;
            P.firstH = cfg.lastRatioH1;
            P.firstHRel = cfg.layerMode == 0 ? cfg.firstHeightRel : -1, P.firstHRef = cfg.firstHeightRef;
            P.constant = cfg.layerConstant, P.constLastRatio = cfg.layerConstantLast, P.constMaxGrowth = cfg.layerConstantMaxGrowth;
            {
                // (v35) layerConstant stair at sharp edges / where N x h_1 does not fit (docs/bl_keskin_kenar_basamak.md);
                // 'layerConstant on sharpEdges keep' (or PM_BL_CONST_DROP=0): N layers there too, compressed below h_1
                const char* e = std::getenv("PM_BL_CONST_DROP");
                P.constDrop = P.constant && !cfg.layerConstantKeepSharp && !(e && e[0] == '0');
            }
            P.perFaceSize = cfg.layerPerFace && (cfg.layerMode != 0 || P.constant);
            if (cfg.layerDetGuard == 1 || (cfg.layerDetGuard < 0 && cfg.checkMeshLimits)) // (v33.8) checkMesh cell determinant
                P.detAspectInner = 26, P.detAspectFirst = 48, P.detMaxGrowth = std::max(1.0, cfg.layerDetMaxGrowth);
            P.groupAngleDeg = cfg.layerGroupAngle, P.smoothIter = std::max(0, cfg.layerNormalSmooth);
            P.offsetCorrection = cfg.layerOffsetCorrection, P.terminateAngleDeg = cfg.layerTerminateAngle;
            P.concaveOffset = cfg.layerConcaveOffset, P.maxTiltDeg = cfg.layerMaxTilt;
            P.checkCells = cfg.layerCellCheck;
            P.threads = ompThreads(); // execution only: the result does not depend on it
            P.splitAngleDeg = cfg.splitAngle;
            P.featureAngleDeg = cfg.featureAngle, P.maxNonOrthoDeg = cfg.maxNonOrtho, P.maxSkewness = cfg.maxSkewness;
            P.gapClearance = cfg.layerGapClearance, P.gapClearanceRel = cfg.layerGapClearanceRel;
            P.heightFloor = cfg.layerHeightFloor, P.heightFloorRel = cfg.layerHeightFloorRel;
            P.keepFirstHeight = cfg.layerKeepFirst, P.regularise = cfg.layerRegularise, P.stairTermination = cfg.layerStair;
            if (cfg.layerBlendSlope > 0) P.rampSlope = cfg.layerBlendSlope;
            P.thickSmoothSlope = cfg.layerSmoothSlope, P.thickSmoothUp = cfg.layerSmoothUp, P.narrowEdgeFactor = cfg.layerNarrowEdges;
            if (P.mode == bl::Mode::FirstHeight && P.firstHRel > 0)
                std::printf("    thickness mode firstHeight (relative): h_1 = %g x %s L_b of the BL wall nodes (one value for the whole surface)\n",
                            P.firstHRel, P.firstHRef == 1 ? "smallest" : P.firstHRef == 2 ? "mean" : "median");
            else if (P.mode == bl::Mode::FirstHeight)
                std::printf("    thickness mode firstHeight: h_1 = %g (given), h_i = h_1 r^(i-1), total %g\n", P.value,
                            blm::totalThickness(P.value, P.growth, P.N));
            else if (P.mode == bl::Mode::AspectRatio)
                std::printf("    thickness mode aspectRatio: h_1 = L_b / A_1, A_1 = %.15g; L_b = mean distance from the wall node to its unique neighbour "
                            "nodes; total = %.6g L_b\n", P.value, blm::totalThickness(1.0 / P.value, P.growth, P.N));
            else if (P.mode == bl::Mode::LastRatio)
                std::printf("    thickness mode lastRatio (Fluent last-ratio): h_1 = %g (given, constant along the wall), last layer = %g x L_b, "
                            "growth per column r = (last / h_1)^(1/(N-1)) >= 1 (the 'growth' value is not used)\n", P.firstH, P.value);
            else
                std::printf("    thickness mode transition (polyMesher smooth-transition rule): last layer = %g x L_b, h_1 = last / r^(N-1) = %.6g L_b, "
                            "total = %.6g L_b\n", P.value, P.value / std::pow(P.growth, P.N - 1),
                            blm::totalThickness(P.value / std::pow(P.growth, P.N - 1), P.growth, P.N));
            std::printf("    implementation choices: normal-group angle %g deg, direction smoothing %d sweeps, distance correction %s, local termination "
                        "beyond %g deg,\n    gap clearance c = %s, height floor = %s, keep first height %s, thickness ramp %g per unit length\n",
                        P.groupAngleDeg, P.smoothIter, P.offsetCorrection ? "on" : "off", P.terminateAngleDeg,
                        P.gapClearance >= 0 ? (std::to_string(P.gapClearance) + " (length)").c_str()
                                            : (std::to_string(P.gapClearanceRel) + " x L_b").c_str(),
                        P.heightFloor >= 0 ? (std::to_string(P.heightFloor) + " (length)").c_str()
                                           : (std::to_string(P.heightFloorRel) + " x requested height").c_str(),
                        P.keepFirstHeight == 2 ? "grow" : P.keepFirstHeight ? "on" : "off", P.rampSlope);
            if (P.constant)
            {
                const double last = P.mode == bl::Mode::LastRatio ? P.value : P.constLastRatio;
                auto num = [](double v) { char b[64]; std::snprintf(b, sizeof b, "%g", v); return std::string(b); };
                std::printf("    layerConstant on: constant h_1 and %d layers on every wall node (no termination, no stair, no pinch-out); "
                            "growth per column %s%s; restricted columns lower the growth (>= 1), h_1 is only given up when N x h_1 does not fit\n",
                            P.N, last > 0 ? ("r = (" + num(last) + " x L_b / h_1)^(1/(N-1))").c_str() : ("r = " + num(P.growth)).c_str(),
                            P.constMaxGrowth > 0 ? (", at most " + num(P.constMaxGrowth)).c_str() : "");
                if (P.constDrop)
                    std::printf("    layerConstant stair (v35): around a sharp concave edge (columns nearly tangential to a wall face) the columns "
                                "where N x h_1 does not fit keep h_1 and drop upper layers; 'layerConstant on sharpEdges keep' compresses N layers there instead\n");
                else
                    std::printf("    layerConstant sharpEdges keep: N layers at sharp concave edges too (compressed below h_1 where N x h_1 does not fit)\n");
                if (cfg.layerJunctionThinning || g_jt.autoPass)
                    std::printf("    layerConstant: layerJunctionThinning only thins (growth); squeezed columns keep their layers\n");
            }
            if (cfg.layerPerFace) std::printf("    layerThickness face: L_b of a node = median L_b of its CAD face (smallest of its faces), blended by the ramp\n");
            if (P.thickSmoothSlope > 0)
                std::printf("    layerThicknessSmooth %g up %g: requested total thickness limited to |dT/ds| <= %g along the wall (%s); ramp of local restrictions %g\n",
                            P.thickSmoothSlope, P.thickSmoothUp, P.thickSmoothSlope, P.thickSmoothUp > 1 ? "upper envelope capped, then lower envelope" : "lower envelope: only thinning",
                            std::min(P.rampSlope, P.thickSmoothSlope));
            if (P.narrowEdgeFactor > 0)
                std::printf("    layerNarrowEdges %g: sharp-edge columns seeing further normal groups within %g x max(L_b, T) take one common direction\n",
                            P.narrowEdgeFactor, P.narrowEdgeFactor);
            if (cfg.layerJunctionThinning || g_jt.autoPass)
            {
                P.squeezeEnd = cfg.jtEnd; // columns squeezed below this x their request by the validity rounds end their layers
                // factors of the earlier passes, per surface node; the surface must be the same node by node
                const auto& X = B.sm.s.x;
                long nThin = 0, nMoved = 0;
                double fMin = 1, fSum = 0;
                if (!g_jt.factor.empty())
                {
                    P.thinFactor.assign(X.size(), 1.0);
                    const bool same = g_jt.pos.size() == X.size();
                    for (size_t i = 0; i < g_jt.pos.size(); ++i)
                    {
                        if (g_jt.factor[i] >= 1.0) continue;
                        size_t j = i;
                        const blm::V3& a = g_jt.pos[i];
                        if (!same || X[i].x != a.x || X[i].y != a.y || X[i].z != a.z)
                        {
                            // surface not identical (should not happen): nearest node of this pass
                            ++nMoved;
                            double bd = 1e300;
                            for (size_t k = 0; k < X.size(); ++k)
                            {
                                const double d = blm::norm(X[k] - a);
                                if (d < bd) bd = d, j = k;
                            }
                        }
                        P.thinFactor[j] = std::min(P.thinFactor[j], g_jt.factor[i]);
                    }
                    for (double f : P.thinFactor)
                        if (f < 1.0) ++nThin, fMin = std::min(fMin, f), fSum += f;
                }
                std::printf("    layerJunctionThinning pass %d (columns squeezed below %g x request end; feedback factor %g, ramp over %d rings, at most "
                            "%d passes): %ld columns thinned by feedback (factor min %.3f, mean %.3f)%s\n", g_jt.pass, cfg.jtEnd, cfg.jtFactor, cfg.jtRings,
                            cfg.jtPasses, nThin, nThin ? fMin : 1.0,
                            nThin ? fSum / nThin : 1.0, nMoved ? (", " + std::to_string(nMoved) + " nodes matched by position").c_str() : "");
            }
            // [AUTO-BL] (v33) automatic mode, a pass without junction thinning: the columns its squeezeEnd rule would end
            // are only counted (read only: these layers are unchanged); none -> a junction-thinning pass builds the
            // same layers (see the AUTOREPAIR decision)
            else if (cfg.jtMode == 0 && cfg.optimizeSweeps > 0) P.squeezeCount = cfg.jtEnd;
            if (!cfg.legacyLayerKeys.empty())
            {
                std::printf("    note: legacy-only keyword(s) ignored by layerMethod first:");
                for (auto& k : cfg.legacyLayerKeys) std::printf(" %s", k.c_str());
                std::printf("\n");
            }
            P.featureEdges = nullptr;
            if (cfg.featureFromWall || cfg.cadFeatures)
            {
                // the CAD curve ids are not known yet (tet mesh): -1 here, added below for the log counts only
                std::vector<pmsf::V3> wx(B.sm.s.x.size());
                for (size_t i = 0; i < wx.size(); ++i) wx[i] = {B.sm.s.x[i].x, B.sm.s.x[i].y, B.sm.s.x[i].z};
                const std::unordered_map<uint64_t, int> noCurve;
                pmsf::EdgeClassOptions eo;
                eo.featureAngleDeg = cfg.featureAngle, eo.cadFeatures = cfg.cadFeatures;
                wallEc = pmsf::classifyEdges(wx, B.sm.s.tri, B.sm.s.triPatch, B.sm.s.triFace, noCurve, eo);
                wallEcHave = true;
                // Build polygon sectors on the original surface before any layer is grown.
                // The same cuts are carried across the column and the lifted core cap.
                if (cfg.reviewQuality && cfg.surface6 != "off" && !cfg.layerSectorSplit && !ifaceOn && periodicFaces.empty() && cfg.cadFeatures)
                {
                    B.splitEdges = surfaceBL6(wx,B.sm.s.tri,B.sm.s.triFace,B.sm.s.triBL,
                                              pmsf::featureKeys(wallEc),cfg.surface6=="strict");
                }
                if (featNoApply())
                    for (auto& e : wallEc.edges)
                        if (e.cad) e.feature = 0, --wallEc.nFeature; // still counted as nCad (the counter runs), given to nobody
                if (wallEc.nCad > 0 || !B.splitEdges.empty())
                {
                    wallFeatKeys = pmsf::featureKeys(wallEc);
                    for (auto cut : B.splitEdges) wallFeatKeys.push_back(pmsf::edgeKey(cut.first,cut.second));
                    std::sort(wallFeatKeys.begin(),wallFeatKeys.end());
                    P.featureEdges = &wallFeatKeys;
                }
                g_feat.nEdges = long(wallEc.edges.size()), g_feat.nCad = wallEc.nCad, g_feat.nNeedle = wallEc.nNeedle;
                g_feat.on = cfg.cadFeatures && wallEc.nCad + wallEc.nNeedle > 0;
            }
            // (v33.8) periodic patches: pairs of surface nodes x_b = T(x_a) on the two sides (the Gmsh surface mesh of a periodic
            // pair is a copy, so every node of side A has its image on side B); the generator keeps the paired columns and the
            // paired core-boundary nodes exact images of each other
            P.perMaps.clear(), P.perPairs.clear();
            const bool perOff = std::getenv("PM_TEST_HOOKS") && std::getenv("PM_BL_NO_PERIODIC_PAIRS"); // test hook: the v33.7 behaviour (sides independent)
            for (int l = 0; l < int(links.size()) && !perOff; ++l)
            {
                const Xform& T = links[size_t(l)].T;
                bl::Params::PeriodicMap M;
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j) M.R[i][j] = T.R[i][j];
                M.t = toB(T.t);
                P.perMaps.push_back(M);
                const bl::Surface& ss = B.sm.s;
                std::vector<char> side(ss.x.size(), 0);
                std::vector<double> hLoc(ss.x.size(), 1e300);
                for (size_t t = 0; t < ss.tri.size(); ++t)
                {
                    const int pt = ss.triPatch[t];
                    const char sd = pt == links[size_t(l)].patchA ? 1 : pt == links[size_t(l)].patchB ? 2 : 0;
                    if (!sd) continue;
                    for (int e = 0; e < 3; ++e)
                    {
                        const int v = ss.tri[t][size_t(e)], w = ss.tri[t][size_t((e + 1) % 3)];
                        side[size_t(v)] |= sd;
                        const double le = blm::norm(ss.x[size_t(v)] - ss.x[size_t(w)]);
                        hLoc[size_t(v)] = std::min(hLoc[size_t(v)], le), hLoc[size_t(w)] = std::min(hLoc[size_t(w)], le);
                    }
                }
                std::vector<int> na, nb;
                std::vector<Vec3> xb;
                for (size_t v = 0; v < side.size(); ++v)
                {
                    if (side[v] & 1) na.push_back(int(v));
                    if (side[v] & 2) nb.push_back(int(v)), xb.push_back(toV(ss.x[v]));
                }
                if (na.size() != nb.size())
                    throw std::runtime_error("boundary layers: periodic patches " + patches[size_t(links[size_t(l)].patchA)].name + "/" +
                                             patches[size_t(links[size_t(l)].patchB)].name + " have different surface meshes (" +
                                             std::to_string(na.size()) + " / " + std::to_string(nb.size()) + " nodes)");
                KdTree kd;
                kd.build(xb);
                std::vector<char> used(nb.size(), 0);
                double worst = 0;
                auto noImage = [&](int a, const std::string& why) {
                    throw std::runtime_error("boundary layers: surface node (" + std::to_string(ss.x[size_t(a)].x) + ", " + std::to_string(ss.x[size_t(a)].y) +
                                             ", " + std::to_string(ss.x[size_t(a)].z) + ") of periodic patch " +
                                             patches[size_t(links[size_t(l)].patchA)].name + " has no image on " +
                                             patches[size_t(links[size_t(l)].patchB)].name + why);
                };
                // (v33.9) two coincident nodes on side B (CAD pinch point: one node per touching piece): the nearest one alone
                // is the kd-tree's pick; such nodes are paired in a second pass by their CAD faces (the image of every periodic
                // CAD face of node a must be a face of its partner)
                std::vector<int> pairJ(na.size(), -1);
                std::vector<std::vector<int>> amb;
                std::vector<size_t> ambAt;
                for (size_t ia = 0; ia < na.size(); ++ia)
                {
                    const int a = na[ia];
                    double d = 0;
                    const Vec3 q = T.pt(toV(ss.x[size_t(a)]));
                    const int j = kd.nearest(q, &d);
                    const double tol = 1e-3 * hLoc[size_t(a)];
                    if (j < 0 || d > tol) noImage(a, "");
                    std::vector<int> cand;
                    kd.radius(q, tol, [&](int k) { cand.push_back(k); });
                    if (cand.size() >= 2)
                    {
                        std::sort(cand.begin(), cand.end());
                        amb.push_back(std::move(cand)), ambAt.push_back(ia);
                        continue;
                    }
                    if (used[size_t(j)]) noImage(a, "");
                    used[size_t(j)] = 1;
                    worst = std::max(worst, d / hLoc[size_t(a)]);
                    pairJ[ia] = j;
                }
                if (!amb.empty())
                {
                    std::map<int, int> faceImage; // CAD face of side A -> its image on side B
                    for (const auto& [fa, fb] : periodicFaces) faceImage[fa] = fb;
                    std::vector<std::vector<int>> nodeFaces(ss.x.size());
                    for (size_t t = 0; t < ss.tri.size(); ++t)
                        for (int v : ss.tri[t]) nodeFaces[size_t(v)].push_back(ss.triFace[t]);
                    for (auto& f : nodeFaces) std::sort(f.begin(), f.end()), f.erase(std::unique(f.begin(), f.end()), f.end());
                    for (size_t m = 0; m < amb.size(); ++m)
                    {
                        const int a = na[ambAt[m]];
                        std::vector<int> img; // images of the periodic CAD faces at node a
                        for (int f : nodeFaces[size_t(a)])
                            if (auto it = faceImage.find(f); it != faceImage.end()) img.push_back(it->second);
                        int best = -1, nBest = 0;
                        for (int c : amb[m])
                        {
                            if (used[size_t(c)]) continue;
                            const auto& fc = nodeFaces[size_t(nb[size_t(c)])];
                            bool all = !img.empty();
                            for (int f : img) all = all && std::binary_search(fc.begin(), fc.end(), f);
                            if (all) best = c, ++nBest;
                        }
                        if (nBest != 1)
                            noImage(a, " (" + std::to_string(amb[m].size()) + " coincident nodes there; their CAD faces do not decide the pairing)");
                        used[size_t(best)] = 1;
                        worst = std::max(worst, blm::norm(toB(T.pt(toV(ss.x[size_t(a)]))) - ss.x[size_t(nb[size_t(best)])]) / hLoc[size_t(a)]);
                        pairJ[ambAt[m]] = best;
                    }
                    std::printf("    [PERIODIC] cakisik_dugum_eslestirme %s/%s: %zu dugum CAD yuzleri ile eslendi\n",
                                patches[size_t(links[size_t(l)].patchA)].name.c_str(), patches[size_t(links[size_t(l)].patchB)].name.c_str(), amb.size());
                }
                for (size_t ia = 0; ia < na.size(); ++ia) P.perPairs.push_back({na[ia], nb[size_t(pairJ[ia])], l});
                std::printf("    periodic %s/%s: %zu surface node pairs for the layers (largest mismatch %.2e of the local edge)\n",
                            patches[size_t(links[size_t(l)].patchA)].name.c_str(), patches[size_t(links[size_t(l)].patchB)].name.c_str(), na.size(), worst);
            }
            // (v33.9) point contacts (layerPinchPoint end): no column at their nodes, nor at the periodic images of these nodes
            P.endNodes = B.pinchNodes;
            if (!P.endNodes.empty())
            {
                const std::set<int> pin(B.pinchNodes.begin(), B.pinchNodes.end());
                for (const auto& pr : P.perPairs)
                {
                    if (pin.count(pr[0])) P.endNodes.push_back(pr[1]);
                    if (pin.count(pr[1])) P.endNodes.push_back(pr[0]);
                }
                std::sort(P.endNodes.begin(), P.endNodes.end());
                P.endNodes.erase(std::unique(P.endNodes.begin(), P.endNodes.end()), P.endNodes.end());
                std::printf("    [BL] nokta_temasi sonlandirilan_dugum=%zu (temas dugumu %zu, periyodik goruntu %zu)\n", P.endNodes.size(), B.pinchNodes.size(),
                            P.endNodes.size() - B.pinchNodes.size());
            }
            bl::Generator gen(B.sm.s, P, [](int dim, int tag, blm::V3& p) {
                Vec3 q = toV(p);
                if (tag < 0 || !closestPoint(dim, tag, q)) return false;
                p = toB(q);
                return true;
            });
            bl::blProf().lap("(host: setup)");
            B.res = gen.run();
            if (B.res.ok && cfg.layerSectorSplit) B.splitEdges = gen.sectorSplits();
            P.featureEdges = nullptr; // the list lives in this pass only (B is kept / moved past it)
            for (auto& l : B.res.log) std::printf("    %s\n", l.c_str());
            if (!B.res.ok) throw std::runtime_error("boundary layers: " + B.res.error);
            for (size_t k = 0; k < ifR.size(); ++k) // (v33.6, A1) the interface takes the writer's BL result (identical motion from the file)
            {
                if (cfg.ifaceRead[k].wall)
                    throw std::runtime_error("interfaceRead " + cfg.ifaceRead[k].patch + " ... wall: this region has boundary layers; the side that reads a "
                                             "wall interface (the solid) is meshed without layers");
                const auto st = pmif::blApply(B, pmif::findPatch(patches, cfg.ifaceRead[k].patch), ifR[k]);
                std::printf("[BOLGE] interfaceRead %s: BL from the record: %ld interface nodes (%ld moved, largest %.3g), %ld junction columns (%ld "
                            "changed, largest %.3g)\n", cfg.ifaceRead[k].patch.c_str(), st.nodes, st.coreMoved, st.maxCoreShift, st.columns, st.columnsChanged,
                            st.maxColShift);
            }
            bl::blProf().lap("(host: gen.run tail)");
            B.summary = bl::summarize(B.sm.s, P, B.res);
            printBlSummary(B, patches);
            if (!B.standingNodes.empty()) // (v33.1) diagnosis only: columns that ended on a standing triangle left by the surface cleanup
            {
                long n = 0;
                blm::V3 at{};
                for (int v : B.standingNodes)
                {
                    const int ci = size_t(v) < B.res.colOf.size() ? B.res.colOf[size_t(v)] : -1;
                    if (ci < 0 || !(B.res.col[size_t(ci)].reasons & bl::R_InvalidPrism)) continue;
                    if (n++ == 0) at = B.sm.s.x[size_t(v)];
                }
                if (n > 0)
                    std::printf("[BL] note: %ld column(s) ended with invalid-prism at nodes of a standing surface triangle (a surface defect, not a BL "
                                "fault; first at (%.6g, %.6g, %.6g))\n", n, at.x, at.y, at.z);
            }
            if (P.mode == bl::Mode::LastRatio) // y+ report of the Fluent last-ratio mode: how constant h_1 stayed along the wall
            {
                std::vector<double> rr, h1a;
                long nClamp = 0, nThin = 0, nTerm = 0;
                for (auto& c : B.res.col)
                {
                    if (c.hReq.size() > 1) rr.push_back(c.hReq[1] / c.hReq[0]), nClamp += c.hReq[1] <= c.hReq[0] * (1 + 1e-12);
                    if (c.n == 0) { ++nTerm; continue; }
                    h1a.push_back(c.h[0]);
                    nThin += c.h[0] < c.hReq[0] * (1 - 1e-9);
                }
                auto q = [](std::vector<double>& v, double f) { return v.empty() ? 0.0 : v[size_t(f * (v.size() - 1))]; };
                std::sort(rr.begin(), rr.end()), std::sort(h1a.begin(), h1a.end());
                std::printf("    lastRatio: column growth r p1/p50/p99/max %.4g / %.4g / %.4g / %.4g (%ld columns clamped to r = 1);\n"
                            "      achieved h_1 / given: p1 %.4g, p10 %.4g, p50 %.4g (%ld of %zu built columns thinner than h_1, %ld terminated)%s\n",
                            q(rr, 0.01), q(rr, 0.5), q(rr, 0.99), rr.empty() ? 0.0 : rr.back(), nClamp, q(h1a, 0.01) / P.firstH,
                            q(h1a, 0.1) / P.firstH, q(h1a, 0.5) / P.firstH, nThin, h1a.size(), nTerm,
                            P.keepFirstHeight ? "" : "; layerKeepFirstHeight grow keeps h_1 in compressed columns");
            }
            bl::blProf().lap("(host: summarize + print)");
            {
                // volume balance of the prism stage (information; the cell-wise checks follow on the final mesh)
                double coreVol = 0;
                for (auto& t : B.sm.s.tri) coreVol += dot(toV(B.res.core[t[0]]), cross(toV(B.res.core[t[1]]), toV(B.res.core[t[2]]))) / 6.0;
                std::printf("    %ld prisms (%ld transition prisms with a collapsed edge), prism volume %.8g; core boundary encloses %.8g; sum / "
                            "surface volume - 1 = %.2e\n", B.res.nPrisms, B.res.nPrismsDegenerate, B.res.prismVolume, coreVol,
                            (B.res.prismVolume + coreVol) / B.check.volume - 1);
                std::printf("    validity rounds %d; direction smoothing: %ld candidates rolled back; regularisation [11.4]: %ld accepted, %ld rolled back; "
                            "%ld nodes of neighbouring boundaries moved to follow the layer top\n", B.res.rounds, B.res.nSmoothRejected,
                            B.res.nRegularised, B.res.nRegulariseRejected, B.res.nSideMoved);
            }
            if (cfg.blRecord != "off")
            {
                writeBlRecord(B, cfg, patches, cfg.blRecord, run.geoSha);
                B.recordFile = cfg.blRecord;
                std::printf("[BLRECORD] %s\n", cfg.blRecord.c_str());
            }
            if (cfg.keepStages.count("bl"))
            {
                const std::string vf = (std::filesystem::path(cfg.runRecord == "off" ? cfg.blRecord : cfg.runRecord).parent_path() / "stage_bl_prisms.vtk").string();
                writePrismVtk(B, vf);
                std::printf("    kept the prism layers for inspection: %s\n", vf.c_str());
            }
            bl::blProf().lap("(host: volume balance + record)");
            // the surface mesh becomes the boundary of the core: wall nodes on top of their columns, neighbouring
            // boundaries adapted.  Same triangles, so patches, CAD faces and sizes carry over unchanged.
            long nMoved = 0;
            for (size_t i = 0; i < B.sm.tag.size(); ++i)
            {
                const blm::V3 &a = B.sm.s.x[i], &b = B.res.core[i];
                if (a.x == b.x && a.y == b.y && a.z == b.z) continue;
                pm::kern::store().setNode(B.sm.tag[i], {b.x, b.y, b.z}, {});
                ++nMoved;
            }
            bl::blProf().lap("(host: gmsh setNode)");
            if (std::getenv("PM_BLPROF"))
                for (auto& [n, t] : bl::blProf().t) std::printf("[BLPROF] %-34s %8.3f s\n", n.c_str(), t);
            long nTerm = 0, nComp = 0;
            for (auto& sm : B.summary) nTerm += sm.nTerminated, nComp += sm.nCompressed;
            stages.end("BL", "sutun=" + std::to_string(B.res.col.size()) + " prizma=" + std::to_string(B.res.nPrisms) + " sikistirilan=" +
                                 std::to_string(nComp) + " sonlandirilan=" + std::to_string(nTerm));
            (void)nMoved;
        }
        else if (!legacyLayers)
            stages.skip("BL", cfg.layersGiven && cfg.nLayers > 0 ? "katman-icin-duvar-secilmedi" : "katman-istenmedi");
        else
            std::printf("WARNING: layerMethod legacy - the layers are added to the finished polyhedral mesh AFTER the tets; this does NOT satisfy the "
                        "required order (boundary layers before the core tet mesh) and is kept for comparison only\n");

        // Volume size field after the BL stage.  The envelope sources above were built from the surface mesh BEFORE the
        // layers (wall coordinates, wall edge lengths; GradedSize keeps its own copy).  'sizeSources cap' rebuilds them
        // from the real core boundary: current (cap) coordinates and tangential sizes; boundaries without layers,
        // regional limits and local sizes are unchanged.  A stale field is never used silently: the phase is logged.
        CapData capData; // per surface node: t_N, h_cap, normal, D_core, layers, compression, state, start size
        std::unordered_map<std::size_t, double> capStartSize;
        if (B.active)
        {
            capData = buildCapData(B, cfg);
            if (cfg.capStart)
                for (size_t i = 0; i < capData.node.size(); ++i)
                    if (capData.node[i].bl) capStartSize[B.sm.tag[i]] = capData.node[i].hStart;
            if (cfg.autoFaces)
            {
                // what the stale field gives at the cap nodes against the real cap size (measurement, every mode)
                std::vector<double> r, rl;
                for (size_t i = 0; i < capData.node.size(); ++i)
                {
                    const CapNode& c = capData.node[i];
                    if (!c.bl || c.nLayers == 0) continue;
                    const double hOld = graded(c.pos, cfg.maxSize);
                    r.push_back(hOld / c.hCap);
                    const double lb = B.res.col[B.res.colOf[i]].base.Lb;
                    if (lb > 0) rl.push_back((hOld - c.hCap) / lb);
                }
                std::sort(r.begin(), r.end()), std::sort(rl.begin(), rl.end());
                if (!r.empty())
                    std::printf("[SIZE] kap_kaynak_farki dugum=%zu h_eski_alan(kap)/h_kap p1=%.4f p10=%.4f p50=%.4f p90=%.4f p99=%.4f max=%.4f | "
                                "(h_eski_alan(kap)-h_kap)/L_b p10=%.4f p50=%.4f p90=%.4f\n", r.size(), pmv::percentileSorted(r, 1),
                                pmv::percentileSorted(r, 10), pmv::percentileSorted(r, 50), pmv::percentileSorted(r, 90), pmv::percentileSorted(r, 99),
                                r.back(), pmv::percentileSorted(rl, 10), pmv::percentileSorted(rl, 50), pmv::percentileSorted(rl, 90));
            }
            if (cfg.sizeSourcesCap || cfg.capStart)
            {
                if (cfg.autoFaces)
                {
                    std::vector<Vec3> vp;
                    std::vector<double> gh;
                    // graded sources: intermediate requests, minSize kept (the final callback clamp is the local floor, SizeFloor)
                    for (auto& c : capData.node) vp.push_back(c.pos), gh.push_back(std::max(cfg.minSize, std::min(cfg.maxSize, c.hStart)));
                    graded.build(vp, gh, slope);
                    sizePhase = "BL-sonrasi: cekirdek siniri (kap koordinatlari, kap teget boyutu)";
                }
                else if (cfg.sizeGrowth == 0)
                    std::printf("[SIZE] uyari sizeSources cap / capStart yalniz faceSizing auto ile envelope alanini yeniler; bu faceSizing modunda hacim alani "
                                "BL-oncesi yuzeyden kalir (sizeGrowth graph | source tasiyicisi her modda kap kaynaklarini kullanir)\n");
            }
            else if (cfg.sizeGrowth == 0)
                std::printf("[SIZE] uyari hacim boyut alani BL-ONCESI yuzeyden kuruldu (kaynaklar eski duvar konumunda); BL dugumleri kapaga tasindi. "
                            "Yenilemek icin: sizeSources cap\n");
        }
        // ------------------------------------------------------- 5. tet mesh
        stages.begin("TET");
        pm::kern::session().setOptionNumber("General.NumThreads", cfg.tetThreads); // Gmsh default thread count from here on (tets)
        if (const char* v = std::getenv("PM_GMSH_VERB")) pm::kern::session().setOptionNumber("General.Verbosity", std::atoi(v)); // diagnostics only: HXT phase times
        if (cfg.tetReproducible)
        {
            pm::kern::session().setOptionNumber("Mesh.Reproducible", 1);
            std::printf("[THREADS] tetReproducible 1: Gmsh Mesh.Reproducible=1 (tetThreads %d)\n", cfg.tetThreads);
        }
        if (B.active) std::printf("[5] tetrahedral mesh of the core (volume left by the layers)   %.1fs\n", elapsed());
        else std::printf("[4] tetrahedral mesh                                 %.1fs\n", elapsed());
        pm::kern::session().setOptionNumber("Mesh.MeshSizeMax", hFieldMax);
        if (hCellMax != cfg.maxSize)
            std::printf("    volume fill: max cell size %g -> target edge length %g (surface max size %g)\n", cfg.maxCellSize, hCellMax,
                        cfg.maxSize);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeExtendFromBoundary", 0);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeFromCurvature", 0);
        pm::kern::session().setOptionNumber("Mesh.MeshSizeFromPoints", 0);
        // volume size field: 'envelope' keeps the callback above; 'graph' / 'source' propagate the sizes of the core
        // boundary (BL cap / surface mesh) on a first tet mesh of the core and mesh the volume again with that field
        SizeHost sizeHost;
        SizeCallback volumeCb = sizeCb;
        if (cfg.sizeGrowth != 0)
        {
            // the graded field saturates at hCellMax / volumeSizeScale so that volumeSizeScale x field saturates at hCellMax:
            // the scale corrects the tet mesher's overshoot of the graded sizes, not the explicit cell size cap
            buildSizeCarrier(sizeHost, cfg, sizeCb, boiField, sizeFloor, hCellMax / cfg.volumeSizeScale, std::max(hFieldMax, hCellMax / cfg.volumeSizeScale), vols,
                             capStartSize.empty() ? nullptr : &capStartSize);
            sizePhase = "TET-oncesi: cekirdek siniri (tasiyici dugumleri)";
            volumeCb = [&](int dim, int tag, double x, double y, double z, double lc) {
                if (dim != 3) return sizeCb(dim, tag, x, y, z, lc);
                // volumeSizeScale corrects the tet mesher's overshoot of the GRADED field only: the explicit cell size cap
                // (hCellMax) is a limit on the finished cells and is calibrated separately (cellEdgeFactor), so it is not scaled
                double h = std::min({lc, hCellMax, cfg.volumeSizeScale * sizeHost.eval({x, y, z})}); // lc: Gmsh background fields (faceSize, bodySize, boi)
                if (!boiField.empty()) h = boiField({x, y, z}, h);
                if (cfg.sizeFieldMode == 1) h = std::min(h, sizeCb(dim, tag, x, y, z, lc)); // never above the existing field
                return std::max(floorAt(x, y, z), h);
            };
            pm::kern::mesher().setSizeCallback(gmshThreadProbe(volumeCb));
        }
        else
            std::printf("[SIZE] yontem=envelope mod=geometric g=%.9g alpha=%.9g (duz cizgi uzakligi, butun yuzey dugumleri uzerinden minimum; tasiyici yok)\n",
                        cfg.growth, slope);
        std::printf("[SIZE] faz kaynaklar=\"%s\"\n", sizePhase.c_str());
        if (cfg.volumeSizeScale != 1)
            std::printf("[SIZE] volumeSizeScale=%g kademeli hacim alanina uygulandi (hucre boyutu siniri hCellMax=%g olceklenmedi)\n", cfg.volumeSizeScale, hCellMax);
        if (false)
        {
            // The tet mesher realises longer edges than the target it is given (measured: [SIZE] gerceklesen h_gercek/h_hedef).
            // volumeSizeScale hands it a proportionally smaller target; the surface mesh and the regional limits are untouched.
            const SizeCallback inner = volumeCb;
            const double f = cfg.volumeSizeScale, hMin = cfg.minSize;
            volumeCb = [inner, f, hMin](int dim, int tag, double x, double y, double z, double lc) {
                const double h = inner(dim, tag, x, y, z, lc);
                return dim == 3 ? std::max(hMin, f * h) : h;
            };
            pm::kern::mesher().setSizeCallback(gmshThreadProbe(volumeCb));
            std::printf("[SIZE] volumeSizeScale=%g (tet ureticisine verilen hacim hedef uzunlugu bu katsayiyla carpilir)\n", f);
        }
        run.extra.push_back({"boyut_alani", sizeHost.json});
        // BL cap -> core transition: offset layer of seeded tet nodes behind the cap (pm_captrans.hpp).  A candidate:
        // the seeded tet mesh is checked and, if it fails, the seeds are removed and the core is meshed without them.
        CapSeedHost capSeeds;
        const bool capSeedOn = B.active && pct::capSeedActive(cfg.cap, cfg.tetHxt);
        if (B.active && !capSeedOn)
            std::printf("[CAPTRANS] tohum kapali (%s)\n", cfg.cap.seedSet ? "capSeed off" : "tetAlgorithm delaunay: varsayilan kapali, capSeed on ile acilir");
        if (capSeedOn)
        {
            capSeedPlan(capSeeds, B, capData, cfg.cap);
            capSeedEmbed(capSeeds, B, vols);
        }
        // local compensation of the tet mesher's size overshoot behind the seeded caps (capSizeScale; far field unchanged)
        GradedSize capDistH; // seeded cap nodes with their h_cap: distance to the nearest one, and min (h_cap + distance)
        if (capSeeds.embedded && cfg.cap.sizeScale < 1)
        {
            std::vector<Vec3> vp;
            std::vector<double> hc;
            for (size_t i = 0; i < capData.node.size(); ++i)
                if (capSeeds.plan.nodeLayers[i] > 0) vp.push_back(capData.node[i].pos), hc.push_back(capData.node[i].hCap);
            capDistH.build(vp, hc, 1.0);
            const SizeCallback inner = volumeCb;
            const double f0 = cfg.cap.sizeScale, r0 = cfg.cap.reach0, r1 = cfg.cap.reach1;
            volumeCb = [inner, f0, r0, r1, &capDistH, &sizeFloor, &cfg](int dim, int tag, double x, double y, double z, double lc) {
                const double h = inner(dim, tag, x, y, z, lc);
                if (dim != 3) return h;
                const Vec3 q{x, y, z};
                const double hMin = sizeFloor.on ? sizeFloor(q) : cfg.minSize; // final clamp: local floor (SizeFloor)
                // d = distance to the nearest seeded cap node (what the field with all sizes 0 on the same nodes gives),
                // dh = min_i (h_cap,i + |x - p_i|); h_cap = dh - d.  Both from one traversal (nearestAndMin: the same
                // numbers as the two separate searches).  (The earlier far-field shortcut, factor exactly 1 when
                // d / (v - d) >= reach1, gave the same value; measured on the swirler it applied to 3 % of the calls.)
                double d = 1e300, dh = 1e300;
                capDistH.nearestAndMin(q, d, dh);
                if (!(d < 1e300)) return std::max(hMin, 1.0 * h); // no source: factor 1
                const double hc = dh - d;
                return std::max(hMin, pct::capSizeFactor(d, hc, f0, r0, r1) * h);
            };
            pm::kern::mesher().setSizeCallback(gmshThreadProbe(volumeCb));
            std::printf("[CAPTRANS] boyut capSizeScale=%g capSizeReach=%g %g (tohumlu kapak dugumune uzaklik d: d <= %g h_kap icin hacim hedefi x %g, %g h_kap "
                        "otesinde degismez)\n", f0, r0, r1, r0, f0, r1);
        }
        // diagnostics only (PM_CB_DUMP / PM_CB_REPLAY, evaluation of the TET size callback; never changes a size):
        //   PM_CB_DUMP=<file>   record every 3-D size query of the tet meshing (x, y, z, lc, result)
        //   PM_CB_REPLAY=<file> evaluate the final volume callback on recorded queries (1 thread and all threads), compare
        //                       with the recorded results, split graded / cap factor, then exit
        struct CbRec { double x, y, z, lc, h; };
        static std::mutex cbDumpMx;
        static std::vector<std::vector<CbRec>*> cbDumpAll;
        static std::atomic<bool> cbDumpOn{false};
        if (std::getenv("PM_CB_DUMP"))
        {
            const SizeCallback inner = volumeCb;
            volumeCb = [inner](int dim, int tag, double x, double y, double z, double lc) {
                const double h = inner(dim, tag, x, y, z, lc);
                if (dim == 3 && cbDumpOn.load(std::memory_order_relaxed))
                {
                    thread_local std::vector<CbRec>* buf = nullptr;
                    if (!buf) { buf = new std::vector<CbRec>(); std::lock_guard<std::mutex> g(cbDumpMx); cbDumpAll.push_back(buf); }
                    buf->push_back({x, y, z, lc, h});
                }
                return h;
            };
            pm::kern::mesher().setSizeCallback(gmshThreadProbe(volumeCb));
            cbDumpOn = true;
        }
        if (const char* rf = std::getenv("PM_CB_REPLAY"))
        {
            std::vector<CbRec> q;
            {
                std::FILE* f = std::fopen(rf, "rb");
                if (!f) throw std::runtime_error("PM_CB_REPLAY: cannot open");
                CbRec r;
                while (std::fread(&r, sizeof r, 1, f) == 1) q.push_back(r);
                std::fclose(f);
            }
            const long long n = (long long)q.size();
            std::vector<double> out(q.size());
            auto run = [&](int nt, const char* what, auto&& fn) {
                const auto t0 = std::chrono::steady_clock::now();
                const std::clock_t c0 = std::clock();
#pragma omp parallel for schedule(dynamic, 256) num_threads(nt)
                for (long long i = 0; i < n; ++i) out[i] = fn(q[i]);
                const double w = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
                const double c = double(std::clock() - c0) / CLOCKS_PER_SEC;
                std::printf("[CBREPLAY] %-28s threads=%d n=%lld wall=%.3fs cpu=%.3fs ns/call(cpu)=%.1f\n", what, nt, n, w, c, 1e9 * c / std::max(1LL, n));
            };
            const double hCapG = hCellMax / cfg.volumeSizeScale;
            for (int rep = 0; rep < 2; ++rep)
            {
                run(1, "full callback", [&](const CbRec& r) { return volumeCb(3, 1, r.x, r.y, r.z, r.lc); });
                long long diff = 0;
                for (long long i = 0; i < n; ++i) diff += std::memcmp(&out[i], &q[i].h, sizeof(double)) != 0;
                std::printf("[CBREPLAY] farkli_sonuc=%lld / %lld\n", diff, n);
                run(1, "graded only", [&](const CbRec& r) { return graded({r.x, r.y, r.z}, hCapG); });
                if (!capDistH.node.empty())
                    run(1, "capDistH nearestAndMin only", [&](const CbRec& r) { double d = 1e300, dh = 1e300; capDistH.nearestAndMin({r.x, r.y, r.z}, d, dh); return d + dh; });
                run(0 + omp_get_max_threads(), "full callback (all threads)", [&](const CbRec& r) { return volumeCb(3, 1, r.x, r.y, r.z, r.lc); });
            }
            // grid candidate prototype: exactness (bitwise) and speed against the tree searches
            auto gridTest = [&](const GradedSize& G, bool wantD, double capV, double cell, const char* name) {
                if (G.node.empty()) return;
                GridCand gc;
                gc.setup(G, cell, wantD, capV);
                std::vector<long long> keys(q.size());
                for (size_t i = 0; i < q.size(); ++i) keys[i] = gc.key({q[i].x, q[i].y, q[i].z});
                std::vector<long long> uk = keys;
                std::sort(uk.begin(), uk.end()), uk.erase(std::unique(uk.begin(), uk.end()), uk.end());
                std::vector<std::vector<int>> cand(uk.size());
                const auto t0 = std::chrono::steady_clock::now();
                const std::clock_t c0 = std::clock();
#pragma omp parallel for schedule(dynamic, 64) num_threads(1)
                for (long long i = 0; i < (long long)uk.size(); ++i) cand[i] = gc.buildCell(uk[i]);
                const double cb = double(std::clock() - c0) / CLOCKS_PER_SEC;
                (void)t0;
                std::vector<int> slot(q.size());
                for (size_t i = 0; i < q.size(); ++i) slot[i] = int(std::lower_bound(uk.begin(), uk.end(), keys[i]) - uk.begin());
                long long nFall = 0, sumC = 0;
                for (auto& v : cand) (v.size() == 1 && v[0] < 0) ? ++nFall : sumC += (long long)v.size();
                long long qFall = 0;
                for (size_t i = 0; i < q.size(); ++i) qFall += cand[slot[i]].size() == 1 && cand[slot[i]][0] < 0;
                std::vector<double> o1(q.size()), o2(q.size()), r1(q.size()), r2(q.size());
                const std::clock_t c1 = std::clock();
                for (long long i = 0; i < n; ++i)
                {
                    const Vec3 x{q[i].x, q[i].y, q[i].z};
                    double d = wantD ? 1e300 : 0, v = wantD ? 1e300 : capV;
                    if (wantD) G.nearestAndMin(x, d, v); else v = G(x, capV);
                    o1[i] = d, o2[i] = v;
                }
                const double tTree = double(std::clock() - c1) / CLOCKS_PER_SEC;
                const std::clock_t c2 = std::clock();
                for (long long i = 0; i < n; ++i)
                {
                    const Vec3 x{q[i].x, q[i].y, q[i].z};
                    double d = wantD ? 1e300 : 0, v = wantD ? 1e300 : capV;
                    const auto& cd = cand[slot[i]];
                    if (cd.size() == 1 && cd[0] < 0) { if (wantD) G.nearestAndMin(x, d, v); else v = G(x, capV); }
                    else gc.eval(cd, x, d, v);
                    r1[i] = d, r2[i] = v;
                }
                const double tGrid = double(std::clock() - c2) / CLOCKS_PER_SEC;
                long long diff = 0;
                for (long long i = 0; i < n; ++i) diff += std::memcmp(&o1[i], &r1[i], 8) != 0 || std::memcmp(&o2[i], &r2[i], 8) != 0;
                std::printf("[CBGRID] %-10s hucre=%.4g hucre_sayisi=%zu yedek_hucre=%lld ort_aday=%.1f yedek_sorgu=%.3f kurulum_cpu=%.3fs agac=%.1fns grid=%.1fns farkli=%lld\n",
                            name, cell, uk.size(), nFall, double(sumC) / std::max<long long>(1, (long long)uk.size() - nFall), double(qFall) / n, cb,
                            1e9 * tTree / n, 1e9 * tGrid / n, diff);
            };
            if (const char* gcs = std::getenv("PM_CB_GRID"))
            {
                std::stringstream ss(gcs);
                double cell;
                while (ss >> cell)
                {
                    gridTest(graded, false, hCapG, cell, "graded");
                    gridTest(capDistH, true, 1e300, cell, "capDistH");
                }
            }
            std::fflush(stdout);
            std::_Exit(0);
        }
        {
            ScopedTimer timer_("tet meshing gmsh generate(3)");
            // every full tet meshing of the core is counted ([CAPTRANS] cekirdek_orgusu, record 'tohum.cekirdek_orgusu')
            gmshThreadProbeBegin();
            auto coreGenerate = [&capSeeds] {
                ScopedTimer t1_("tet meshing: one full core generate(3)");
                ++capSeeds.coreMeshings;
                capSeeds.tets.clear(); // the Gmsh mesh is rebuilt: the tet list of an earlier candidate is stale
                HxtHeapFill heapFill; // deterministic heap content for HXT's uninitialised tet dates (see HxtHeapFill)
                pm::kern::mesher().generate(3);
            };
            if (capSeeds.embedded)
            {
                // candidate loop: seeded tet mesh -> check -> (a) whole candidate invalid: all seeds removed, (b) seeds in
                // poor tets: those seeds removed and the core meshed again (at most capSeedRounds times)
                for (int round = 0;; ++round)
                {
                    std::string why;
                    std::vector<char> dropNode;
                    long nPoor = 0;
                    try
                    {
                        coreGenerate();
                        why = capSeedCheck(capSeeds, B, round < cfg.cap.rounds || cfg.cap.localRepair ? cfg.cap.minTet : 0.0, dropNode, nPoor,
                                           cfg.cap.localRepair);
                    }
                    catch (const std::exception& e)
                    {
                        why = std::string("tet-uretici-hatasi");
                        std::printf("[CAPTRANS] tohumlu tet uretimi hata verdi: %s\n", e.what());
                    }
                    capSeedDone(capSeeds);
                    if (!why.empty())
                    {
                        capSeedRemove(capSeeds, vols, why);
                        coreGenerate();
                        break;
                    }
                    if (nPoor == 0) break;
                    if (round >= cfg.cap.rounds) // local repair left poor seeded tets and no re-meshing round is left: accepted as they are
                    {
                        std::printf("[CAPTRANS] tohum yerel_onarim_sonrasi kalan_kotu_tet=%ld kabul (capSeedRounds=%d tur tamamlandi)\n", nPoor, cfg.cap.rounds);
                        break;
                    }
                    // the seeds of the surface neighbours of those nodes leave too (a second poor tet next to the first is
                    // then unlikely and the core is rarely meshed a third time)
                    {
                        const std::vector<char> d0 = dropNode;
                        for (auto& q : B.sm.s.tri)
                            if (d0[q[0]] || d0[q[1]] || d0[q[2]]) dropNode[q[0]] = dropNode[q[1]] = dropNode[q[2]] = 1;
                    }
                    const long nRem = pct::removeSeedsOfNodes(capSeeds.plan, dropNode);
                    std::printf("[CAPTRANS] tohum geri_alma tur=%d neden=kotu_tet tet=%ld cikarilan_tohum=%ld kalan=%zu (cekirdek yeniden orulur)\n", round + 1,
                                nPoor, nRem, capSeeds.plan.seeds.size());
                    capSeedRemove(capSeeds, vols, "");
                    capSeedEmbed(capSeeds, B, vols);
                    if (!capSeeds.embedded)
                    {
                        coreGenerate();
                        break;
                    }
                }
            }
            else coreGenerate();
            // 'mesher mimesh', last resort: the core mesh holds a zero-volume tet (four boundary nodes coplanar and cocircular
            // to rounding: two nodes of a periodic face and their images in a sector through its axis; the core check of
            // TETREFINE rejects the mesh for it - tests/data/periyodik/pasta).  The core is meshed once more with MiMesh's
            // flat-tet split (a point at the centroid of such a tet).  Only a run that would fail is changed.
            if (B.active && pm::kern::name() == "mimesh")
            {
                long nFlat = 0;
                {
                    std::vector<std::size_t> nt, et, en;
                    std::vector<double> xc, par;
                    pm::kern::store().getNodes(nt, xc, par, -1, -1, false, false);
                    pm::kern::store().getElementsByType(4, et, en);
                    std::size_t mx = 0;
                    for (std::size_t t : nt) mx = std::max(mx, t);
                    std::vector<int> at(mx + 1, -1);
                    for (size_t i = 0; i < nt.size(); ++i) at[nt[i]] = int(i);
                    for (size_t t = 0; t + 3 < en.size(); t += 4)
                    {
                        Vec3 p[4];
                        bool ok = true;
                        for (int k = 0; k < 4 && ok; ++k)
                        {
                            const int i = en[t + size_t(k)] <= mx ? at[en[t + size_t(k)]] : -1;
                            ok = i >= 0;
                            if (ok) p[k] = {xc[3 * size_t(i)], xc[3 * size_t(i) + 1], xc[3 * size_t(i) + 2]};
                        }
                        if (!ok) continue;
                        double lmax = 0;
                        for (int i = 0; i < 4; ++i)
                            for (int k = i + 1; k < 4; ++k) lmax = std::max(lmax, mag(p[i] - p[k]));
                        // the stored orientation is not assumed (TETREFINE orients the tets it reads): |V|
                        nFlat += !(std::abs(dot(cross(p[1] - p[0], p[2] - p[0]), p[3] - p[0])) / 6 > 1e-14 * lmax * lmax * lmax);
                    }
                }
                bool haveOpt = nFlat > 0;
                if (haveOpt)
                {
                    try
                    {
                        pm::kern::session().setOptionNumber("MiMesh.FlatTetSplit", 1);
                    }
                    catch (...) // MIMESH_HIBRIT (development kernel: Gmsh session and tets): no such option, nothing is retried
                    {
                        haveOpt = false;
                    }
                }
                if (haveOpt)
                {
                    std::printf("[MIMESH] cekirdek aginda %ld sifir hacimli tet (es duzlemli dort sinir dugumu): cekirdek duz tet bolmesiyle yeniden orulur\n", nFlat);
                    pm::kern::store().clearMesh(vols);
                    coreGenerate();
                    pm::kern::session().setOptionNumber("MiMesh.FlatTetSplit", 0);
                }
            }
            if (const char* df = std::getenv("PM_CB_DUMP"))
            {
                std::FILE* f = std::fopen(df, "wb");
                long long nAll = 0;
                cbDumpOn = false; // later evaluations (reports) are not recorded; the buffers are kept (diagnostics only)
                for (auto* b : cbDumpAll) std::fwrite(b->data(), sizeof(CbRec), b->size(), f), nAll += (long long)b->size(), std::vector<CbRec>().swap(*b);
                std::fclose(f);
                std::printf("[CBDUMP] %lld sorgu -> %s\n", nAll, df);
            }
            std::printf("[THREADS] gmsh tet (3B, cekirdek): istenen=%d%s kullanilan=%d (boyut geri cagrisini yapan farkli is parcacigi)%s\n",
                        gmshThreadsResolved(cfg.tetThreads), cfg.tetThreads == 0 ? " (0 = tumu)" : "", gmshThreadProbeEnd(), gmshProbeProf().c_str());
        }
        if (B.active)
        {
            char b[512];
            std::snprintf(b, sizeof b, "{\"etkin\": %s, \"tohum\": %zu, \"tet_dugumu_olan\": %ld, \"kotu_tet_nedeniyle_cikarilan_dugum\": %ld, \"geri_alindi\": %s, "
                                       "\"neden\": \"%s\"}", capSeedOn ? "true" : "false", capSeeds.plan.seeds.size(), capSeeds.nFound,
                          capSeeds.plan.rolledBackNodes, capSeeds.rolledBack ? "true" : "false", capSeeds.reason.c_str());
            capSeeds.json = b;
            if (capSeedOn)
            {
                char r[512];
                std::snprintf(r, sizeof r, ", \"cekirdek_orgusu\": %d, \"onarim\": \"%s\", \"yerel_onarim\": {\"kotu_tet\": %ld, \"tohum\": %ld, \"duzelen\": %ld, "
                                           "\"kalan\": %ld}}", capSeeds.coreMeshings, cfg.cap.localRepair ? "local" : "remesh", capSeeds.repairTets, capSeeds.repairSeeds,
                              capSeeds.repairFixed, capSeeds.repairLeft);
                capSeeds.json.pop_back(), capSeeds.json += r;
                std::printf("[CAPTRANS] tohum cekirdek_orgusu=%d onarim=%s (tam cekirdek tet orgusu sayisi)\n", capSeeds.coreMeshings,
                            cfg.cap.localRepair ? "local" : "remesh");
            }
            if (capSeedOn)
                std::printf("[CAPTRANS] tohum sonuc uygulanan=%ld kotu_tet_nedeniyle_cikarilan_dugum=%ld geri_alindi=%s neden=%s\n",
                            capSeeds.embedded ? capSeeds.nFound : 0L, capSeeds.plan.rolledBackNodes, capSeeds.rolledBack ? "evet" : "hayir",
                            capSeeds.reason.empty() ? "-" : capSeeds.reason.c_str());
        }
        if (nSurfCbAfterSkip > 0) // the pass-1 results the surface callbacks read are not in the pass-1 record
            std::printf("WARNING: surfaceLoad: the surface size callback was called %lld times after pass 1 was replaced by the saved record; "
                        "these sizes may differ from a run without surfaceLoad\n", (long long)nSurfCbAfterSkip);
        stages.end("TET", std::string("algoritma=") + (pm::kern::name() == "mimesh" ? "mimesh" : cfg.tetHxt ? "gmsh-hxt" : "gmsh-delaunay"));
        // Refinement by the size field and the tet optimisation run inside Gmsh's generate(3) (Mesh.Optimize); this
        // stage extracts the result and verifies it: boundary conformity, inverted / zero-volume / sliver tets, quality.
        stages.begin("TETREFINE");

        TetMesh tm;
        {
            ScopedTimer timer_("tet extraction + quality stats");
            // the tet list of the accepted seeded candidate (read by the candidate check) is reused: the Gmsh mesh is the same
            GmshTets localTets;
            if (!capSeeds.tets.valid) localTets.fetch();
            GmshTets& G = capSeeds.tets.valid ? capSeeds.tets : localTets;
            const std::vector<std::size_t>& nodeTags = G.nodeTags;
            const std::vector<double>& coord = G.coord;
            const TagIndex& raw = *G.raw;
            std::vector<std::size_t> et, en;
            std::vector<int> newId;
            {
                ScopedTimer tC_("tetrefine: tet numbering");
                const int64_t nTetG = int64_t(G.en.size() / 4);
                ParScope ps(long(std::min<int64_t>(nTetG, int64_t(1) << 30)), 20000);
                tetCompact<Vec3>(
                    raw, nodeTags, coord, G.en, ompThreadsFor(long(std::min<int64_t>(nTetG, int64_t(1) << 30)), 20000), tm.tets, tm.pts, newId,
                    B.active ? &B.tmNode : nullptr,
                    [&B](std::size_t tag) {
                        const auto sn = B.sm.id.find(tag);
                        return sn == B.sm.id.end() ? -1 : sn->second;
                    },
                    [](std::array<int, 4>& t, const std::vector<Vec3>& pts) { // stored positively oriented
                        const Vec3 a = pts[t[0]];
                        if (dot(cross(pts[t[1]] - a, pts[t[2]] - a), pts[t[3]] - a) < 0) std::swap(t[2], t[3]);
                    });
            }
            if (tm.tets.empty()) throw std::runtime_error("tetrahedral meshing produced no elements");
            for (auto& f : faces)
            {
                et.clear(), en.clear();
                pm::kern::store().getElementsByType(2, et, en, f.tag);
                for (size_t i = 0; i < en.size(); i += 3)
                {
                    int a = newId[raw.at(en[i])], b = newId[raw.at(en[i + 1])], c = newId[raw.at(en[i + 2])];
                    if (a >= 0 && b >= 0 && c >= 0) tm.triInfo[sortedTri(a, b, c)] = {f.patch, f.tag};
                }
            }
            // mesh edge -> CAD curve: only the curves of the model.  The cap seeds enter the model as an auxiliary
            // discrete curve embedded in the volume (capSeedEmbed: cap node -> seed -> seed segments); it is not a CAD
            // curve and its edges are interior edges of the core, so it is skipped.  Every edge of a real CAD curve
            // lies on the core boundary: an edge with a node that is not a surface-mesh node (tmNode -1) is not one.
            pm::kern::vectorpair curves;
            pm::kern::geom().getEntities(curves, 1);
            long nSkipped = 0;
            for (auto& [d, tag] : curves)
            {
                if (capSeeds.embedded && !capSeeds.pointMode && tag == capSeeds.curve) continue;
                et.clear(), en.clear();
                pm::kern::store().getElementsByType(1, et, en, tag);
                for (size_t i = 0; i < en.size(); i += 2)
                {
                    int a = newId[raw.at(en[i])], b = newId[raw.at(en[i + 1])];
                    if (a < 0 || b < 0) continue;
                    if (B.active && (B.tmNode[a] < 0 || B.tmNode[b] < 0))
                    {
                        ++nSkipped;
                        continue;
                    }
                    tm.edgeCurve[edgeKey(a, b)] = tag;
                }
            }
            if (nSkipped) std::printf("[TET] UYARI: %ld egri kenari yuzey agi dugumu olmayan dugum iceriyor, CAD egrisi sayilmadi\n", nSkipped);
            G.clear(); // the Gmsh copy of the tets is not read any more (released here, as before)
        }
        ScopedTimer tStats("tet quality stats + CAD volume");
        double cadVol = 0;
        {
        ScopedTimer tMass_("tetrefine: occ getMass");
        for (auto& [d, t] : vols)
        {
            double m;
            pm::kern::geom().getMass(3, t, m);
            cadVol += m;
        }
        }
        std::printf("    %zu nodes, %zu tets, %zu boundary triangles\n", tm.pts.size(), tm.tets.size(), tm.triInfo.size());
        checkTetListLimits(tm.tets.size(), tm.pts.size()); // v33.4: stop here, not after the later stages, if buildDual's tet lists cannot hold the mesh
        {
            // tet shape quality: 6*sqrt(6)*V / (longest edge * total face area), 1 for a regular tet
            double qmin = 1, qmax = 0, vTet = 0;
            int n01 = 0, n005 = 0;
            long nZero = 0;
            // per tet in parallel (blocks of 2^20 tets); minima / maxima / counts are reduced in any order (they do not depend on it),
            // the volume sum is read serially in tet order from per-tet slots: the same sequence as the serial loop
            {
                ScopedTimer tQ_("tetrefine: tet quality loop");
                const int64_t nTet = int64_t(tm.tets.size()), blk = int64_t(1) << 20;
                std::vector<double> bV(size_t(std::min(nTet, blk)));
                for (int64_t b0 = 0; b0 < nTet; b0 += blk)
                {
                    const int64_t nb = std::min(blk, nTet - b0);
                    const int nT = ompThreadsFor(long(nb), 20000);
                    double qmn = qmin, qmx = qmax;
                    int64_t c01 = 0, c005 = 0, cZero = 0;
                    ParScope ps(long(nb), 20000);
#pragma omp parallel for num_threads(nT) schedule(static) reduction(min : qmn) reduction(max : qmx) reduction(+ : c01, c005, cZero)
                    for (int64_t j = 0; j < nb; ++j)
                    {
                        const auto& t = tm.tets[size_t(b0 + j)];
                        const Vec3 p[4] = {tm.pts[t[0]], tm.pts[t[1]], tm.pts[t[2]], tm.pts[t[3]]};
                        double V = dot(cross(p[1] - p[0], p[2] - p[0]), p[3] - p[0]) / 6, lmax = 0, A = 0;
                        for (int i = 0; i < 4; ++i)
                            for (int k = i + 1; k < 4; ++k) lmax = std::max(lmax, mag(p[i] - p[k]));
                        for (int i = 0; i < 4; ++i) A += 0.5 * mag(cross(p[(i + 1) % 4] - p[i], p[(i + 2) % 4] - p[i]));
                        const double ql = 6 * std::sqrt(6.0) * V / (lmax * A);
                        bV[size_t(j)] = V;
                        qmn = std::min(qmn, ql), qmx = std::max(qmx, ql);
                        c01 += ql < 0.1, c005 += ql < 0.05, cZero += !(V > 1e-14 * lmax * lmax * lmax);
                        if (!(V > 1e-14 * lmax * lmax * lmax) && std::getenv("PM_TEST_HOOKS") && std::getenv("PM_A0_DIAG"))
#pragma omp critical
                            std::printf("[TESTHOOK] zero tet V=%.3g: (%.17g %.17g %.17g) (%.17g %.17g %.17g) (%.17g %.17g %.17g) (%.17g %.17g %.17g)\n", V, p[0].x, p[0].y,
                                        p[0].z, p[1].x, p[1].y, p[1].z, p[2].x, p[2].y, p[2].z, p[3].x, p[3].y, p[3].z);
                    }
                    qmin = qmn, qmax = qmx;
                    n01 += int(c01), n005 += int(c005), nZero += long(cZero);
                    for (int64_t j = 0; j < nb; ++j) vTet += bV[size_t(j)];
                }
            }
            std::printf("    tet quality min %.4f, below 0.1: %d, below 0.05: %d\n", qmin, n01, n005);
            // named metric and its direction (never mixed with the polyhedral orthogonal quality reported later)
            std::printf("[TETQ] metric=gamma_6sqrt6_V_over_Lmax_A yon=high min=%.6g max=%.6g esik=0.1 esik_alti=%d\n", qmin, qmax, n01);
            { ScopedTimer tTd_("tetrefine: TETD report"); dualTetReport(tm, cfg.dual); } // [TETD] size / shape distortion (smaller is better)
            std::printf("    tet checks: %zu tets (stored positively oriented), zero / negative volume %ld, slivers (shape < 0.05) %d, tet volume %.8g\n",
                        tm.tets.size(), nZero, n005, vTet);
            if (B.active)
            {
                // the tets must fill exactly the core: their boundary faces are the triangles of the core boundary
                // (BL top front + boundaries without layers) - holes and concave regions kept, nothing outside
                ScopedTimer timer_("core tets: boundary conformity");
                TetFaceCount fc(tm.pts.size()); // sorted face list instead of a hash map: same counts
                long nb = 0, nbMissing = 0, nOver = 0, nSurfInside = 0;
                {
                    // build and count in parallel (PM_FC_SERIAL: one thread); integer sums: the same numbers in any order
                    const int64_t nTetF = int64_t(tm.tets.size());
                    const int nTf = std::getenv("PM_FC_SERIAL") ? 1 : ompThreadsFor(long(std::min<int64_t>(nTetF, int64_t(1) << 30)), 20000);
                    ParScope ps(long(std::min<int64_t>(nTetF, int64_t(1) << 30)), 20000);
                    fc.build(tm.tets.data(), tm.tets.size(), nTf);
                    std::atomic<long> aOver{0}, aNb{0}, aMiss{0};
                    fc.forEachParallel(nTf, [&](const Tri& tri, int c) {
                        if (c > 2) aOver.fetch_add(1, std::memory_order_relaxed);
                        if (c == 1) aNb.fetch_add(1, std::memory_order_relaxed), aMiss.fetch_add(!tm.triInfo.count(tri), std::memory_order_relaxed);
                    });
                    nb = aNb, nbMissing = aMiss, nOver = aOver;
                }
                {
                    // the constraint triangles must each be a boundary face of the tets (integer count over the hash buckets: any order)
                    const int64_t nBk = int64_t(tm.triInfo.bucket_count());
                    const int nTb = ompThreadsFor(long(std::min<int64_t>(int64_t(tm.triInfo.size()), int64_t(1) << 30)), 20000);
                    int64_t inside = 0;
#pragma omp parallel for num_threads(nTb) schedule(dynamic, 1024) reduction(+ : inside)
                    for (int64_t k = 0; k < nBk; ++k)
                        for (auto it = tm.triInfo.begin(size_t(k)); it != tm.triInfo.end(size_t(k)); ++it) inside += fc.count(it->first) != 1;
                    nSurfInside = long(inside);
                }
                double coreVol = 0;
                for (auto& t : B.sm.s.tri) coreVol += dot(toV(B.res.core[t[0]]), cross(toV(B.res.core[t[1]]), toV(B.res.core[t[2]]))) / 6.0;
                std::printf("    core boundary: %ld tet boundary faces, %zu constraint triangles; not a constraint triangle %ld, constraint triangles not "
                            "on the tet boundary %ld, faces shared by more than two tets %ld; tet volume / enclosed core volume - 1 = %.2e\n",
                            nb, tm.triInfo.size(), nbMissing, nSurfInside, nOver, vTet / coreVol - 1);
                if (nbMissing || nSurfInside || nOver || nZero || std::abs(vTet / coreVol - 1) > 1e-6)
                    throw std::runtime_error("the core tet mesh does not conform to the boundary of the core volume (layer top front + boundaries "
                                             "without layers)");
            }
            if (std::getenv("PM_DIAG")) // the boundary faces of the tets must be exactly the surface triangles
            {
                std::unordered_map<Tri, int, TriHash> fc;
                for (auto& t : tm.tets)
                    for (int k = 0; k < 4; ++k) fc[sortedTri(t[(k + 1) % 4], t[(k + 2) % 4], t[(k + 3) % 4])]++;
                int nb = 0, nbMissing = 0, nOver = 0;
                for (auto& [tri, c] : fc)
                {
                    if (c > 2) nOver++;
                    if (c == 1) nb++, nbMissing += !tm.triInfo.count(tri);
                }
                int nSurfInside = 0;
                for (auto& [tri, info] : tm.triInfo) nSurfInside += fc[tri] == 2;
                std::printf("    PM_DIAG tet boundary faces %d (not a surface triangle: %d), surface triangles inside the tet mesh %d, faces shared by >2 tets %d\n",
                            nb, nbMissing, nSurfInside, nOver);
            }
            if (std::getenv("PM_DIAG") && cfg.autoFaces) // size check: mean edge length around every node / target size (callback)
            {
                std::vector<double> sum(tm.pts.size(), 0);
                std::vector<int> cnt(tm.pts.size(), 0);
                for (auto& t : tm.tets)
                    for (int i = 0; i < 4; ++i)
                        for (int j = i + 1; j < 4; ++j)
                        {
                            const double l = mag(tm.pts[t[i]] - tm.pts[t[j]]);
                            sum[t[i]] += l, sum[t[j]] += l, cnt[t[i]]++, cnt[t[j]]++;
                        }
                std::vector<double> ratio;
                for (size_t v = 0; v < tm.pts.size(); ++v)
                    if (cnt[v]) ratio.push_back(sum[v] / cnt[v] / std::max(cfg.minSize, graded(tm.pts[v], cfg.maxSize))); // diagnostics only
                std::sort(ratio.begin(), ratio.end());
                auto pc = [&](double f) { return ratio[size_t(f * (ratio.size() - 1))]; };
                std::printf("    PM_DIAG tet edge length / target size at nodes: p10 %.2f p50 %.2f p90 %.2f max %.2f\n", pc(0.1), pc(0.5), pc(0.9), ratio.back());
            }
        }

        // Memory: everything needed from the Gmsh mesh (nodes, tets, boundary triangles, curve edges) is in 'tm' now and
        // nothing below queries the Gmsh mesh again - only the CAD (closestPoint, occ::getMass), which mesh::clear()
        // leaves untouched.  The Gmsh copy of the surface + tet mesh is released here instead of at the end of the run.
        { ScopedTimer tCl_("tetrefine: gmsh mesh clear + trim");
        pm::kern::store().clearMesh();
        memTrim(); }
        memMark("nokta", "gmsh-ag-birakildi", 2);
        if (!cfg.diagLight) reportRealisedGrowth(tm, volumeCb, hFieldMax, cfg.growth - 1.0, hCellMax);
        if (B.active) capSeeds.tetJson = capTetLevel(tm, B, capData); // interface at the tet level (before the poly conversion)
        tStats.done();
        if (cfg.keepStages.count("tet"))
        {
            const std::string vf = (std::filesystem::path(cfg.runRecord == "off" ? cfg.blRecord : cfg.runRecord).parent_path() / "stage_core_tets.vtk").string();
            std::filesystem::create_directories(std::filesystem::path(vf).parent_path());
            writeTetVtk(tm, vf);
            std::printf("    kept the %s tet mesh for inspection: %s\n", B.active ? "core" : "intermediate", vf.c_str());
        }
        stages.end("TETREFINE", pm::kern::name() == "mimesh" ? "inceltme-ve-iyilestirme=mimesh-tet-icinde" : "inceltme-ve-iyilestirme=gmsh-generate3-icinde");
        if (std::getenv("PM_STOP_TET")) // diagnostics only: stop after the tet stages (timer report, no output files)
        {
            printTimers(elapsed());
            std::fflush(stdout);
            std::_Exit(0);
        }
        // --------------------------------------------------- 6. polyhedral dual
        pm::mimesh::par::releaseWorkers(); // the MPI worker ranks are only needed for the MiMesh surface and volume meshes
        stages.begin("POLY");
        if (B.active) std::printf("[6] polyhedral dual of the core, then BL / core join   %.1fs\n", elapsed());
        else std::printf("[5] polyhedral dual                                  %.1fs\n", elapsed());
        std::vector<double> alpha(tm.tets.size(), 1.0);
        PolyMesh base;
        Quality q;
        if (B.active)
        {
            // The raised triangles / edges of the core boundary are no longer on the CAD: no CAD projection there
            // (their dual points are set by the layer structure below).  The originals are kept for the wall level.
            triInfo0 = tm.triInfo, edgeCurve0 = tm.edgeCurve;
            for (auto& [tri, info] : tm.triInfo)
                if (B.patchBL[info.first] && (B.nOf(B.tmNode[tri[0]]) > 0 || B.nOf(B.tmNode[tri[1]]) > 0 || B.nOf(B.tmNode[tri[2]]) > 0)) info.second = -1;
            for (auto it = tm.edgeCurve.begin(); it != tm.edgeCurve.end();)
            {
                const int a = int(it->first >> 32), b = int(it->first & 0xffffffffu);
                if (B.nOf(B.tmNode[a]) > 0 || B.nOf(B.tmNode[b]) > 0) it = tm.edgeCurve.erase(it);
                else ++it;
            }
        }
        std::vector<uint64_t> blSplitEdges; // wall polygons wrapping around a sharp solid edge are split (two layer stacks)
        std::vector<uint64_t> featExtra;      // (v33.2, no layers) CAD face border edges forced to be feature edges (tet-mesh nodes, sorted)
        std::vector<uint64_t> featNeedleKeys; // (v33.2) edges the needle guard left out (tet-mesh nodes, sorted): [FEAT] counter
        if (B.active)
        {
            std::vector<int> tmOf(B.sm.s.x.size(), -1);
            for (size_t v = 0; v < B.tmNode.size(); ++v)
                if (B.tmNode[v] >= 0) tmOf[B.tmNode[v]] = int(v);
            for (auto& [a, b] : B.splitEdges)
                if (tmOf[a] >= 0 && tmOf[b] >= 0) blSplitEdges.push_back(edgeKey(tmOf[a], tmOf[b]));
            if (!cfg.featureFromWall && wallEcHave && wallEc.nCad > 0) // (v33.2) featureEdges cap: the CAD face borders are listed with the splits
            {
                for (auto& e : wallEc.edges)
                    if (e.cad && e.feature && tmOf[e.a] >= 0 && tmOf[e.b] >= 0) blSplitEdges.push_back(edgeKey(tmOf[e.a], tmOf[e.b]));
                std::sort(blSplitEdges.begin(), blSplitEdges.end());
                blSplitEdges.erase(std::unique(blSplitEdges.begin(), blSplitEdges.end()), blSplitEdges.end());
            }
            std::sort(blSplitEdges.begin(), blSplitEdges.end());
            if (g_feat.on) // the needle-guard edges in tet-mesh nodes (counter) and their midpoints (record)
                for (auto& e : wallEc.edges)
                    if (e.needle)
                    {
                        if (tmOf[e.a] >= 0 && tmOf[e.b] >= 0) featNeedleKeys.push_back(edgeKey(tmOf[e.a], tmOf[e.b]));
                        if (g_feat.needlePts.size() < 32)
                        {
                            const auto &pa = B.sm.s.x[size_t(e.a)], &pb = B.sm.s.x[size_t(e.b)];
                            g_feat.needlePts.push_back({0.5 * (pa.x + pb.x), 0.5 * (pa.y + pb.y), 0.5 * (pa.z + pb.z)});
                        }
                    }
        }
        else if (cfg.cadFeatures) // (v33.2) no layers / layerMethod legacy: the same decision on the boundary of the tet mesh
        {
            std::vector<std::pair<Tri, std::pair<int, int>>> bt(tm.triInfo.begin(), tm.triInfo.end());
            std::sort(bt.begin(), bt.end());
            std::vector<std::array<int, 3>> ttri(bt.size());
            std::vector<int> tpatch(bt.size()), tface(bt.size());
            for (size_t i = 0; i < bt.size(); ++i) ttri[i] = bt[i].first, tpatch[i] = bt[i].second.first, tface[i] = bt[i].second.second;
            const std::unordered_map<uint64_t, int> noCurve;
            pmsf::EdgeClassOptions eo;
            eo.featureAngleDeg = cfg.featureAngle, eo.cadFeatures = true;
            const pmsf::EdgeClassResult ec = pmsf::classifyEdges(tm.pts, ttri, tpatch, tface, noCurve, eo);
            g_feat.nEdges = long(ec.edges.size()), g_feat.nCad = ec.nCad, g_feat.nNeedle = ec.nNeedle;
            g_feat.on = ec.nCad + ec.nNeedle > 0;
            for (auto& e : ec.edges)
            {
                if (e.cad && !featNoApply()) featExtra.push_back(edgeKey(e.a, e.b));
                if (e.needle)
                {
                    featNeedleKeys.push_back(edgeKey(e.a, e.b));
                    if (g_feat.needlePts.size() < 32)
                    {
                        const Vec3 m = 0.5 * (tm.pts[size_t(e.a)] + tm.pts[size_t(e.b)]);
                        g_feat.needlePts.push_back({m.x, m.y, m.z});
                    }
                }
            }
            if (g_feat.on)
                std::printf("[FEAT] katmansiz_yuzey kenar=%ld cad_siniri=%ld igne_korumasi=%ld (tet sinir ucgenleri; CAD yuz siniri ozellik kenari)\n",
                            g_feat.nEdges, g_feat.nCad, g_feat.nNeedle);
        }
        std::sort(featNeedleKeys.begin(), featNeedleKeys.end());
        std::unordered_map<uint64_t, char> wallFeature; // featureEdges wall: tet-mesh edge -> feature decision of the wall surface
        if (B.active && cfg.featureFromWall)
        {
            std::vector<int> tmOf(B.sm.s.x.size(), -1);
            for (size_t v = 0; v < B.tmNode.size(); ++v)
                if (B.tmNode[v] >= 0) tmOf[B.tmNode[v]] = int(v);
            std::unordered_map<uint64_t, int> curveOf; // wall edge (surface node pair) -> ORIGINAL CAD curve id
            for (auto& [key, tag] : edgeCurve0)
            {
                const int a = B.tmNode[int(key >> 32)], b = B.tmNode[int(key & 0xffffffffu)];
                if (a >= 0 && b >= 0) curveOf[pmsf::edgeKey(a, b)] = tag;
            }
            // the decision taken before the BL generator (wallEc); the CAD curve ids are added for the log counts only
            if (!wallEcHave) throw std::logic_error("feature edges of the wall surface were not classified");
            pmsf::EdgeClassResult& ec = wallEc;
            ec.nOnCurve = ec.nCurveFeature = ec.nCurveSmooth = ec.nInteriorAngle = 0;
            for (auto& e : ec.edges)
            {
                auto ic = curveOf.find(pmsf::edgeKey(e.a, e.b));
                e.curve = ic == curveOf.end() ? -1 : int(ic->second);
                if (e.curve >= 0) ++ec.nOnCurve, ec.nCurveFeature += e.feature, ec.nCurveSmooth += !e.feature;
                else ec.nInteriorAngle += e.feature && !e.cad;
            }
            long capOnly = 0, wallOnly = 0, lifted = 0;
            std::map<int, int> capOnlyCurve, wallOnlyCurve; // CAD curve id (-1: inside a CAD face) -> edges
            const double cosF = std::cos(cfg.featureAngle * M_PI / 180.0);
            std::unordered_map<uint64_t, std::vector<Vec3>> capN;
            for (auto& [tri, info] : tm.triInfo)
            {
                // orientation-independent angle: the two triangle normals are made consistent through the shared edge
                for (int e = 0; e < 3; ++e) capN[edgeKey(tri[e], tri[(e + 1) % 3])].push_back(tm.pts[tri[(e + 2) % 3]]);
            }
            for (auto& e : ec.edges)
            {
                const int a = tmOf[e.a], b = tmOf[e.b];
                if (a < 0 || b < 0) continue;
                const uint64_t key = edgeKey(a, b);
                // union: only the sharp wall edges are listed (buildDual: listed -> feature; not listed -> cap decision)
                // and the smooth edges inside a CAD face, whose cap crease is no feature (capCreases off)
                const bool inFace = e.curve < 0 && !e.patchDiffer && !e.cad;
                if (!cfg.featureUnion || e.feature || (inFace && !cfg.capCreases)) wallFeature[key] = e.feature;
                auto it = capN.find(key);
                if (it == capN.end() || it->second.size() != 2) continue;
                const bool raised = B.nOf(e.a) > 0 || B.nOf(e.b) > 0;
                lifted += raised;
                const Vec3 pa = tm.pts[a], pb = tm.pts[b];
                const Vec3 n1 = cross(pb - pa, it->second[0] - pa), n2 = cross(it->second[1] - pa, pb - pa);
                const bool capFeat = e.patchDiffer || dot(n1, n2) < cosF * mag(n1) * mag(n2);
                if (capFeat && !e.feature) ++capOnly, capOnlyCurve[e.curve]++;
                if (!capFeat && e.feature) ++wallOnly, wallOnlyCurve[e.curve]++;
            }
            std::printf("[SURF] ozellik_kenari kaynak=%s kenar=%zu ozellik=%ld (yama_siniri=%ld aci=%ld) CAD_egrisi_uzerinde=%ld "
                        "(ozellik=%ld puruzsuz_dikis=%ld) yuz_ici_aci_ozelligi=%ld | kalkmis_kenar=%ld kapak_acisi_farkli: yalniz_kapakta=%ld yalniz_duvarda=%ld%s\n",
                        cfg.featureUnion ? "kapak+duvar (featureEdges union)" : "duvar (featureEdges wall)", ec.edges.size(), ec.nFeature, ec.nPatch,
                        ec.nAngle, ec.nOnCurve, ec.nCurveFeature, ec.nCurveSmooth, ec.nInteriorAngle, lifted, capOnly, wallOnly,
                        g_feat.on ? (" cad_siniri=" + std::to_string(ec.nCad) + " igne_korumasi=" + std::to_string(ec.nNeedle)).c_str() : "");
            auto list = [](const char* what, const std::map<int, int>& m) {
                if (m.empty()) return;
                std::string t;
                int k = 0;
                for (auto& [c, cnt] : m)
                    if (k++ < 12) t += " " + (c < 0 ? std::string("yuz_ici") : "egri" + std::to_string(c)) + ":" + std::to_string(cnt);
                std::printf("[SURF] ozellik_kenari %s (CAD egri kimligi:kenar)%s%s\n", what, t.c_str(), m.size() > 12 ? " ..." : "");
            };
            list("yalniz_kapakta_ozellik_olurdu", capOnlyCurve), list("yalniz_duvarda_ozellik", wallOnlyCurve);
        }
        const bool dualVerify = cfg.dual.verify && !cfg.diagLight, dualRing = cfg.dual.ringReport && !cfg.diagLight;
        DualOut d;
        BlJoin J;
        std::unique_ptr<QualityTracker> Tb;
        std::vector<int> relaxedTets; // tets whose alpha the last repair lowered (ascending)
        // DualGuard after the repair: a split piece that the relaxed dual points (repair below) turned degenerate is refused
        // and the dual built again (at most twice); a mesh without such pieces goes through once, unchanged (class A)
        std::vector<int> guardRefuse;
        // (v33.7) Periodic patches: the reflex-edge split of a vertex cell (buildDualOnce) is decided from the tets around
        // the vertex.  The core tets are not periodic, so the same split could be taken on one side of a periodic pair
        // and refused on the other; the boundary points of the two sides then no longer match (pairPeriodicPoints:
        // "do not match under the given transformation ... already taken by another point").  The vertices of the
        // boundary triangles on a periodic patch are refused for the split, so both sides are built the same way.
        // (v33.9) They are passed to buildDual as a mask of their own (no longer through the DualGuard list: the guard
        // report stays that of the degenerate pieces, and the mask holds with PM_DUAL_GUARD=0 too); the same mask leaves
        // the reflex edge chain ends on a periodic patch without a promoted wall edge (buildDualOnce).
        std::vector<char> perVertexMask;
        if (!links.empty())
        {
            std::vector<char> perPatch;
            for (const auto& l : links)
                for (int p : {l.patchA, l.patchB})
                    if (p >= 0) { if (size_t(p) >= perPatch.size()) perPatch.resize(size_t(p) + 1, 0); perPatch[size_t(p)] = 1; }
            const auto& tiPer = B.active ? triInfo0 : tm.triInfo;
            std::vector<char> onPer(tm.pts.size(), 0);
            for (const auto& [tri, info] : tiPer)
                if (info.first >= 0 && size_t(info.first) < perPatch.size() && perPatch[size_t(info.first)])
                    for (int v : tri)
                        if (v >= 0 && size_t(v) < onPer.size()) onPer[size_t(v)] = 1;
            long nPer = 0;
            for (size_t v = 0; v < onPer.size(); ++v)
                if (onPer[v]) ++nPer;
            perVertexMask = std::move(onPer);
            std::printf("[PERIODIC] refleks_bolme_reddi dugum=%ld (periyodik yama dugumlerinde hucre bolunmez: iki yan ayni kurulur)\n", nPer);
        }
        g_wallFeat.clear();
        for (size_t k = 0; k < ifR.size(); ++k) // wall interfaces: the recorded feature edges in tet-mesh nodes
        {
            if (!cfg.ifaceRead[k].wall) continue;
            if (!ifR[k].hasFeat)
                throw std::runtime_error("interfaceRead " + ifR[k].patch + " wall: " + cfg.ifaceRead[k].file + " was not written with 'interfaceWrite ... wall'");
            std::map<pmif::Key3, int> at;
            for (const auto& [tri, info] : tm.triInfo)
                if (info.first == pmif::findPatch(patches, ifR[k].patch))
                    for (int v : tri) at[pmif::key3(tm.pts[size_t(v)].x, tm.pts[size_t(v)].y, tm.pts[size_t(v)].z)] = v;
            const auto& F = ifR[k].feat;
            for (size_t i = 0; i + 5 < F.size(); i += 6)
            {
                const auto a = at.find(pmif::key3(F[i], F[i + 1], F[i + 2])), b = at.find(pmif::key3(F[i + 3], F[i + 4], F[i + 5]));
                if (a == at.end() || b == at.end())
                    throw std::runtime_error("interfaceRead " + ifR[k].patch + " wall: a recorded feature edge has no surface edge here (the surface cleanup changed the wall?)");
                g_wallFeat.push_back(edgeKey(a->second, b->second));
            }
        }
        std::sort(g_wallFeat.begin(), g_wallFeat.end());
        std::vector<Vec3> featCrossAt; // (v33.2) centres of the boundary polygons over >= 2 CAD faces not explained by the needle guard
        for (int guardRound = 0;; ++guardRound)
        {
            d = buildDual(tm, cfg.featureAngle, cfg.splitAngle, alpha, B.active ? cadProject : Projector(closestPoint),
                          B.active ? &blSplitEdges : featExtra.empty() ? nullptr : &featExtra, wallFeature.empty() ? nullptr : &wallFeature,
                          dualVerify || dualRing, guardRefuse.empty() ? nullptr : &guardRefuse, links.empty() ? nullptr : &perVertexMask);
            for (size_t k = 0; k < ifW.size(); ++k) // wall interfaces: the feature edges of this dual inside the patch, for the solid side
            {
                if (!cfg.ifaceWrite[k].wall) continue;
                const int pi = pmif::findPatch(patches, ifW[k].patch);
                std::unordered_map<uint64_t, int> nTriOf;
                for (const auto& [tri, info] : tm.triInfo)
                    if (info.first == pi)
                        for (int e = 0; e < 3; ++e) ++nTriOf[edgeKey(tri[e], tri[(e + 1) % 3])];
                std::vector<uint64_t> keys;
                for (const auto& [key, mid] : d.featMid)
                    if (const auto it = nTriOf.find(key); it != nTriOf.end() && it->second == 2) keys.push_back(key);
                std::sort(keys.begin(), keys.end());
                ifW[k].hasFeat = true, ifW[k].feat.clear();
                for (uint64_t key : keys)
                    for (int v : {int(key >> 32), int(key & 0xffffffffu)})
                    {
                        Vec3 x = tm.pts[size_t(v)];
                        if (B.active && B.tmNode[v] >= 0) { const auto& p = B.sm.s.x[size_t(B.tmNode[v])]; x = {p.x, p.y, p.z}; } // the wall node below the lifted one
                        ifW[k].feat.insert(ifW[k].feat.end(), {x.x, x.y, x.z});
                    }
            }
            if (guardRound == 0 && !links.empty())
                std::printf("[PERIODIC] zincir_ucu_atlanan=%d (periyodik yamada biten refleks kenar zinciri: duvar kenari ozellik kenarina yukseltilmedi)\n",
                            d.nPerChainSkip);
            if (g_feat.on) // (v33.2) [FEAT] exact counter: CAD faces per boundary polygon of the dual (before the mesh is taken over)
            {
                const auto& ti = B.active ? triInfo0 : tm.triInfo;
                std::vector<int> tface(d.btri.size(), -1);
                for (size_t i = 0; i < d.btri.size(); ++i)
                {
                    auto f = ti.find(sortedTri(d.btri[i][0], d.btri[i][1], d.btri[i][2]));
                    if (f != ti.end()) tface[i] = f->second.second;
                }
                const int nBt = int(d.btri.size()), nT0 = d.nTet;
                const pmd::CadCrossing cc = pmd::cadFaceCrossing(
                    d.mesh.fStart, d.mesh.fNodes, int(d.mesh.neigh.size()), int(d.mesh.owner.size()),
                    [&](int p) { return p >= nT0 && p < nT0 + nBt ? p - nT0 : -1; }, tface, [&](int t) { return d.btri[size_t(t)]; }, featNeedleKeys);
                g_feat.nFaces = cc.nFaces, g_feat.nCross = cc.nCross, g_feat.nCrossNeedle = cc.nCrossNeedle, g_feat.nCrossOther = cc.nCrossOther;
                g_feat.counted = true;
                featCrossAt.clear();
                for (int f : cc.crossFaces)
                {
                    Vec3 c;
                    const int n = int(d.mesh.fStart[size_t(f) + 1] - d.mesh.fStart[size_t(f)]);
                    for (int64_t k = d.mesh.fStart[size_t(f)]; k < d.mesh.fStart[size_t(f) + 1]; ++k) c = c + d.pts[size_t(d.mesh.fNodes[size_t(k)])];
                    featCrossAt.push_back((1.0 / std::max(1, n)) * c);
                }
            }
            g_dualGuardPass = g_jt.pass; // the pass of the guard numbers (record)
            J = BlJoin();
            if (B.active) J = blPrepareJoin(B, tm, d, triInfo0, edgeCurve0, cadProject);
            const std::vector<int>& cellVertex = d.cellVertex;
            const int nSplit = d.nSplit;
            Tb.reset(), relaxedTets.clear();
            // Incremental check of 'base' through the repair passes (QualityTracker; created after the first pass, only if
            // a repair follows): a repair only moves dual points, and when the assembled mesh has exactly the topology of
            // the previous one (faces with their vertex order, owner, neighbour, patches) only its points are taken over and
            // the tracker updates around the points that moved (make() = checkQuality).  Otherwise a full check as before.
            for (int it = 0;; ++it)
            {
                // The dual is built in its final order (buildDual): 'base' takes it over once (points and faces moved, no
                // assemble); a repair updates the points of the relaxed tets in place (same faces, so the tracker stays).
                if (it == 0)
                {
                    ScopedTimer timer_("dual: copy faces for assemble");
                    base = dualMeshOf(d, patches);
                }
                else
                {
                    ScopedTimer timer_("redualPoints"); // repair: same topology, new dual points
                    redualPoints(tm, alpha, d, base, &relaxedTets); // only the tets relaxed by the last repair
                }
                q = Tb ? checkQuality(*Tb, cfg.maxNonOrtho, cfg.maxSkewness) : checkQuality(base, cfg.maxNonOrtho, cfg.maxSkewness);
                if (it == 0 && dualVerify)
                {
                    d.faces = rawDualFaces(base, d.rawMap);
                    dualVerifyReport(tm, d, base);
                    d.faces.release();
                }
                if (it == 0)
                    std::printf("    %d feature edges kept, %d boundary points projected onto the CAD, %d cells split at sharp edges\n",
                                d.nFeatureEdges, d.nProjected, nSplit);
                if (q.nBadCells == 0 || it == 3) break;
                // repair: cells are tet vertices -> fall back to centroids around bad cells
                int changed = 0;
                const double newAlpha = it == 0 ? 0.5 : 0.0;
                std::vector<char> badV(tm.pts.size(), 0);
                for (int c = 0; c < base.nCells; ++c)
                    if (q.bad[c]) badV[cellVertex[c]] = 1;
                {
                    // per tet independent (alpha[t] of its own tet only); 'changed' is an integer sum: same in any grouping.
                    // The relaxed tets are listed per block, in block order (ascending) for the local redualPoints.
                    const long nTet = long(tm.tets.size());
                    const int nTh = ompThreadsFor(nTet, 20000);
                    std::vector<std::vector<int>> part(std::max(1, nTh));
                    std::vector<long> cnt(std::max(1, nTh), 0);
                    ParScope ps(nTet, 20000);
                    forBlocks(nTet, nTh, [&](int th, long t0, long t1) {
                        for (long t = t0; t < t1; ++t)
                        {
                            bool hit = false;
                            for (int v : tm.tets[t])
                                if (badV[v] && alpha[t] > newAlpha) alpha[t] = newAlpha, cnt[th]++, hit = true;
                            if (hit) part[th].push_back(int(t));
                        }
                    });
                    relaxedTets.clear();
                    for (int th = 0; th < int(part.size()); ++th) changed += int(cnt[th]), relaxedTets.insert(relaxedTets.end(), part[th].begin(), part[th].end());
                }
                std::printf("    repair %d: %d cells below quality limits -> relaxing %d dual points\n", it + 1, q.nBadCells,
                            changed);
                if (!changed) break;
                if (!Tb) Tb.reset(new QualityTracker(base, cfg.maxNonOrtho, cfg.maxSkewness)); // of the mesh just checked
            }
            if (guardRound < 2 && nSplit > 0 && g_dualGuard.on)
            {
                std::vector<int> bad = dualDegenerateSplitsOf(tm, base.nCells, base.pts, int(base.faces.size()), [&](int f) { return base.faces[size_t(f)]; },
                                                              base.owner, base.neigh, d.cellVertex, d.splits);
                if (!bad.empty())
                {
                    std::printf("    [DUAL] %zu reflex split(s) with a piece made degenerate by the repair: built again without them\n", bad.size());
                    guardRefuse.insert(guardRefuse.end(), g_dualGuard.refused.begin(), g_dualGuard.refused.end());
                    guardRefuse.insert(guardRefuse.end(), bad.begin(), bad.end());
                    std::sort(guardRefuse.begin(), guardRefuse.end());
                    guardRefuse.erase(std::unique(guardRefuse.begin(), guardRefuse.end()), guardRefuse.end());
                    continue;
                }
            }
            break;
        }
        if (g_feat.on && g_feat.counted)
        {
            std::printf("[FEAT] cad_siniri duvar_yuzu=%ld cad_ozellik_kenari=%ld igne_korumasi=%ld asan_yuz=%ld (igne=%ld diger=%ld)\n", g_feat.nFaces,
                        g_feat.nCad, g_feat.nNeedle, g_feat.nCross, g_feat.nCrossNeedle, g_feat.nCrossOther);
            if (g_feat.nCrossOther > 0)
            {
                std::printf("WARNING: [FEAT] %ld boundary polygon(s) of the dual span a CAD face border that is not a feature edge (expected 0 with "
                            "cadFeatures on; the mesh validity is not affected). First at:", g_feat.nCrossOther);
                for (size_t k = 0; k < featCrossAt.size() && k < 4; ++k) std::printf(" (%.6g, %.6g, %.6g)", featCrossAt[k].x, featCrossAt[k].y, featCrossAt[k].z);
                std::printf("\n");
            }
        }
        if (dualRing) // the dual as the ring report reads it (points and faces after the repairs, before the collapse)
            d.faces = rawDualFaces(base, d.rawMap), d.pts = base.pts;
        std::vector<int>().swap(d.rawMap);
        // dual point per tet: which candidate was used and why (specification section 5): integer counts per block, added
        // in block order (the same numbers in any grouping).  Read from the branch stored with the tet's current point
        // (buildDual / redualPoints) and the blend factors - both final here (the repair loop above is the last writer).
        long nCho[pmd::C_NBRANCH] = {0, 0, 0, 0, 0, 0}, nRepair = 0;
        const size_t nTetDual = tm.tets.size();
        auto dualChoiceCounts = [&]() {
            const long nTet = long(tm.tets.size());
            const int nTh = ompThreadsFor(nTet, 20000);
            std::vector<std::array<long, pmd::C_NBRANCH + 1>> part(std::max(1, nTh));
            for (auto& a : part) a.fill(0);
            ParScope ps(nTet, 20000);
            forBlocks(nTet, nTh, [&](int th, long t0, long t1) {
                auto& a = part[th];
                for (long t = t0; t < t1; ++t) a[d.branch[size_t(t)]]++, a[pmd::C_NBRANCH] += alpha[t] < 1; // the same alpha
            });
            for (auto& a : part)
            {
                for (int k = 0; k < pmd::C_NBRANCH; ++k) nCho[k] += a[k];
                nRepair += a[pmd::C_NBRANCH];
            }
        };
        // Memory (v33.10): without layers nothing below reads the tet mesh, the blend factors or the construction records of
        // the dual any more, except these counts and the ring report - so the counts are taken here and the data is
        // released before the collapse / cleanup / optimiser, where POLY has its high-water mark (old mesh + working
        // copy + new mesh).  BL-first keeps them for the join, the legacy layers for their own stage.
        const bool dualEarlyRelease = !B.active && !legacyLayers && !dualRing;
        if (dualEarlyRelease)
        {
            dualChoiceCounts();
            const DualOut keepCounts = std::move(d); // the scalars the POLY report reads stay in 'd'
            d = DualOut();
            d.nCells = keepCounts.nCells, d.nProjected = keepCounts.nProjected, d.nFeatureEdges = keepCounts.nFeatureEdges, d.nSplit = keepCounts.nSplit;
            d.nPerChainSkip = keepCounts.nPerChainSkip, d.nTet = keepCounts.nTet;
            std::vector<double>().swap(alpha);
            releaseTetMesh(tm);
        }
        pmif::stageDumpCfg(base, cfg, "1_dual"); // A0/A1 test hook
        ofStage(base, "DUAL-ham");
        for (int pass = 0; pass < 3; ++pass)
        {
            PolyMesh trial;
            std::vector<int> newPt;
            // Memory: the tracker of 'base' is dropped once the collapse has candidates, before the trial mesh is built
            // (otherwise the peak of POLY: base + tracker + trial); an accepted collapse dropped it anyway, a rejected
            // one leaves the optimiser without it (it then builds its own: the same values)
            const int nCol = collapseTinyBadFaces(base, q, 0.05, 0.3, trial, B.active ? &newPt : nullptr, [&]() { Tb.reset(), memTrim(); });
            if (!nCol) break;
            Quality qt = checkQuality(trial, cfg.maxNonOrtho, cfg.maxSkewness);
            if (1000L * (qt.negPyr + qt.negVol) + qt.nBadCells >= 1000L * (q.negPyr + q.negVol) + q.nBadCells) break;
            if (B.active) // the boundary points keep their identity through the renumbering
            {
                std::vector<int> e2(trial.pts.size(), -1);
                for (size_t v = 0; v < J.entOf.size() && v < newPt.size(); ++v)
                    if (J.entOf[v] >= 0) e2[newPt[v]] = J.entOf[v];
                J.entOf.swap(e2);
            }
            base = std::move(trial), q = qt, Tb.reset();
            std::printf("    collapsed %d sliver faces; %d cells remain below the quality limits\n", nCol, q.nBadCells);
        }
        pmif::stageDumpCfg(base, cfg, "2_collapse"); // A0/A1 test hook
        // short edges / small faces (BL-first: after the join).  q is checkQuality(base) (the repair loop / the collapse
        // above left it so): not computed again.  The cleaned mesh comes back with its tracker (Tb: built from the
        // lists / geometry of the cleanup, its make() is the check of the candidate), which the optimiser below takes
        // over instead of building one.
        if (!B.active) Tb.reset(), dualCleanupStage(base, q, cfg, nullptr, nullptr, &Tb, true);
        if (!B.active)
        {
            bool adopted = false;
            for (size_t k = 0; k < ifR.size(); ++k)
                if (cfg.ifaceRead[k].wall)
                {
                    if (!adopted) Tb.reset();
                    pmif::adoptWall(base, ifR[k]), adopted = true;
                }
            if (adopted) q = checkQuality(base, cfg.maxNonOrtho, cfg.maxSkewness);
        }
        pmif::stageDumpCfg(base, cfg, "3_cleanup"); // A0/A1 test hook
        if ((q.nBadCells > 0 || q.nWarp > 0) && cfg.optimizeSweeps > 0)
        {
            const int nBefore = q.nBadCells;
            int nMoved = 0;
            q = optimizeQuality(base, cfg, cfg.optimizeSweeps, &nMoved, false, &q, std::move(Tb)); // Tb: of 'base' as it is, if still alive
            std::printf("    optimised: %d points moved, cells below the quality limits %d -> %d\n", nMoved, nBefore, q.nBadCells);
        }
        Tb.reset(); // memory: not used below
        pmif::stageDumpCfg(base, cfg, "4_opt"); // A0/A1 test hook
        ofStage(base, "POLY-cekirdek");
        std::vector<PointPair> pairs = pairPeriodicPoints(base, links);
        {
            // dual point per tet: which candidate was used and why (specification section 5).  The mesh is a
            // quality-driven dual with projected / relocated points - not a pure Voronoi mesh.
            if (!dualEarlyRelease) dualChoiceCounts(); // (otherwise counted before the collapse, see there)
            // [DUAL]: every branch separately; the existing line below keeps its three groups (blended includes the
            // triangle / edge branches of 'dualCentre staged', centroid includes the degenerate trigger)
            std::printf("[DUAL] merkez mod=%s cevrel=%ld karisim=%ld agirlik=%ld dejenere_tetik=%ld ucgen_cevrel=%ld kenar_ortasi=%ld onarimla_gevsetilen=%ld "
                        "(guvenli bolge beta=%g, tetik k=%.10e)\n", cfg.dual.centreMode ? "staged" : "blend", nCho[0], nCho[1], nCho[2], nCho[3], nCho[4], nCho[5],
                        nRepair, cfg.dual.safeZone, cfg.dual.degenerate);
            if (dualRing)
            {
                // statistics by distance from the BL cap interface (BL-first) or from the boundary (otherwise)
                std::vector<char> ring0(tm.pts.size(), 0);
                for (auto& bt : d.btri)
                    for (int v : bt) ring0[v] = !B.active || (B.tmNode[v] >= 0 && B.nOf(B.tmNode[v]) > 0);
                dualRingReport(tm, d, alpha, ring0, B.active ? "BL ust arayuzu" : "sinir");
            }
            if (nCho[3] > 0) std::printf("[DUAL] UYARI: %ld tet dejenere tetige takildi veya pozitif yonlu degil: dual noktasi agirlik merkezi\n", nCho[3]);
            d.nCircum = nCho[0], d.nBlend = nCho[1] + nCho[4] + nCho[5], d.nCentroid = nCho[2] + nCho[3];
            std::printf("    dual points of the %zu tets: circumcentre %ld, blended towards the centroid %ld (circumcentre outside the safe zone of "
                        "the tet, or quality repair), centroid %ld (degenerate tet or repair); relaxed by the quality repair: %ld\n",
                        nTetDual, d.nCircum, d.nBlend, d.nCentroid, nRepair);
        }
        pmpc::passReport(); // (v33.5)
        stages.end("POLY", "hucre=" + std::to_string(base.nCells) + " cevrel=" + std::to_string(d.nCircum) + " karisim=" + std::to_string(d.nBlend) +
                               " agirlik=" + std::to_string(d.nCentroid));

        // Memory: the dual construction data (points / raw faces / split records of 'd', the per-tet blend factors) is
        // not read after this stage; the tet mesh and the pre-layer boundary maps are only read again by the legacy
        // layer method.  Released here: the peak of the run comes later (POLYQUALITY / PLANAR).
        const int nBaseCells = base.nCells; // cell count of the core dual (legacy layer cells are numbered after it)
        {
            d = DualOut();
            std::vector<double>().swap(alpha);
            std::unordered_map<uint64_t, char>().swap(wallFeature);
            std::vector<uint64_t>().swap(blSplitEdges);
            if (!legacyLayers) releaseTetMesh(tm);
            if (!B.active)
            {
                // no CAD projection after the dual without the BL join: the Gmsh model (CAD) is not queried again
                std::unordered_map<Tri, std::pair<int, int>, TriHash>().swap(triInfo0);
                std::unordered_map<uint64_t, int>().swap(edgeCurve0);
                pm::kern::session().clearAll();
            }
            memTrim();
            memMark("nokta", "dual-verisi-birakildi", 2);
        }
        // ----------------------------------------------------- 7. boundary layers
        // BL-first: the joined mesh replaces the core dual (no copy of 'base' first); without layers the core dual IS
        // the mesh (moved); only the legacy method needs both (the layers are a candidate added to a copy).
        PolyMesh mesh;
        if (legacyLayers) mesh = base;
        else if (!B.active) mesh = std::move(base), base = PolyMesh();
        // One incremental quality check for the rest of POLYQUALITY and for PLANAR (QualityTracker: sync / check /
        // orthoCells): created once the topology of 'mesh' is final for these stages, dropped where it changes.
        std::unique_ptr<QualityTracker> QS;
        auto live = [&]() {
            if (!QS) QS.reset(new QualityTracker(mesh, cfg.maxNonOrtho, cfg.maxSkewness));
            return QS.get();
        };
        auto orderDiag = [&](const char* tag) { // PM_ORDER_DIAG: layer steps that lost their direction (blMeasureFinal's test)
            if (!B.active || !std::getenv("PM_ORDER_DIAG")) return;
            long n = 0, n10 = 0;
            for (auto& e : J.ent)
            {
                if (e.lev.empty() || e.lev[0] < 0) continue;
                for (int k = 1; k <= e.nmax; ++k)
                {
                    const Vec3 st = mesh.pts[e.lev[k]] - mesh.pts[e.lev[k - 1]], u0 = J.startPos[e.lev[k]] - J.startPos[e.lev[k - 1]];
                    if (!(dot(st, u0) > 0))
                    {
                        if (n < 30) std::printf("    [ORDER] %s ent lev%d at %.2f %.2f %.2f dot %.3g |u0| %.3g\n", tag, k, mesh.pts[e.lev[k]].x, mesh.pts[e.lev[k]].y, mesh.pts[e.lev[k]].z, dot(st, u0), mag(u0));
                        ++n;
                    }
                    n10 += !(dot(st, u0) >= 0.1 * dot(u0, u0));
                }
            }
            std::printf("    [ORDER] %s: order violations %ld (below 10 %%: %ld)\n", tag, n, n10);
        };
        std::vector<char> blProtected; // points of the layer structure: never moved by the optimiser
        std::vector<PointPair> perPairsJ; // (v33.8) periodic point pairs of the joined mesh (BL-first)
        std::vector<int> perEntPartner;   // (v33.8) layer column (entity) on the other periodic side, -1: none
        std::vector<Vec3> perRef;         // (v33.8) positions of the pair points at the last mirror call
        size_t perNPts = 0;               // (v33.8) point count the pairs belong to
        auto perMirror = [&](const char* where) { // (v33.8) one-sided moves on the periodic patches copied to the image
            if (perPairsJ.empty()) return;
            if (mesh.pts.size() != perNPts) // the points were renumbered: pair again (exact where the sides are images)
            {
                perPairsJ = pairPeriodicPoints(mesh, links), perRef.clear(), perNPts = mesh.pts.size();
                mirrorPeriodicPoints(mesh, perPairsJ, links, perRef);
                return;
            }
            const long n = mirrorPeriodicPoints(mesh, perPairsJ, links, perRef);
            if (n) std::printf("    periodic (%s): %ld point pairs moved on one side only, copied to the other side\n", where, n);
        };
        if (B.active)
        {
            stages.begin("BLJOIN");
            const int nCore = base.nCells;
            ffDiag(base, "POLY(cekirdek)", cfg);
            mesh = blJoin(B, base, J, cadProject, cfg.layerWarpSplit, cfg.maxNonOrtho);
            {
                std::vector<char> isBlJ(size_t(mesh.nCells), 0);
                for (int c = 0; c < mesh.nCells; ++c) isBlJ[size_t(c)] = J.cellLayer[size_t(c)] > 0;
                ofStage(mesh, "BLJOIN", &isBlJ);
            }
            ffDiag(mesh, "BLJOIN", cfg);
            // Memory: blJoin was the last reader of the core dual, of the pre-layer boundary maps and of the CAD
            // (projection of the wall-level points); none of them is used below.
            base = PolyMesh();
            releaseTetMesh(tm);
            std::unordered_map<Tri, std::pair<int, int>, TriHash>().swap(triInfo0);
            std::unordered_map<uint64_t, int>().swap(edgeCurve0);
            pm::kern::session().clearAll();
            memTrim();
            memMark("nokta", "cekirdek-dual-birakildi", 2);
            // Protection of the layer structure in the optimiser: wall points and all boundary points never move
            // (the optimiser fixes boundary points); 'layerOptimize off' also fixes every layer point.  With
            // 'layerOptimize on' the points above the wall are candidates like any other point (a move is kept only
            // if it lowers the quality penalty of the cells around it), and every column is validated afterwards:
            // layer order and a bounded displacement, otherwise the whole column is put back and frozen.
            blProtected = J.fixedPts;
            g_blStrictNormal = cfg.layerStrictNormal;
            if (cfg.layerOptimize)
            {
                std::fill(blProtected.begin(), blProtected.end(), 0);
                if (cfg.layerKeepFirst == 1 || cfg.layerConstant) // protected first height: the level-1 points stay (grow: the optimiser may move them)
                    for (auto& e : J.ent)
                        if (!e.lev.empty() && e.lev[0] >= 0 && e.nmax >= 1) blProtected[e.lev[1]] = 1;
            }
            std::printf("    BL / core join: %d core cells + %ld layer cells in %zu columns (one column per wall face of the core dual); %ld interface "
                        "faces shared point by point;\n    %ld layer cells are transition cells (fewer layers than requested or a collapsed edge), "
                        "%ld side faces lie on neighbouring boundaries, %ld wall faces of the selected patches have no layer cell\n",
                        nCore, J.nBlCells, J.stacks.size(), J.nInterfaceFaces, J.nTransitionCells, J.nSideBoundaryFaces, J.nWallFacesNoLayers);
            if (J.warpSplit.nFaces)
                std::printf("    warped wall polygons under thin layers: %ld columns cut into %ld along polygon diagonals (every layer kept), %ld pieces "
                            "without a better cut\n", J.warpSplit.nFaces, J.warpSplit.nPieces, J.warpSplit.nLeft);
            stages.end("BLJOIN", "katman_hucresi=" + std::to_string(J.nBlCells) + " gecis_hucresi=" + std::to_string(J.nTransitionCells));
            stages.begin("POLYQUALITY");
            {
                Quality qj; // short edges / small faces of the joined mesh (layer structure and boundary protected)
                dualCleanupStage(mesh, qj, cfg, &J, &blProtected, &QS); // QS: the tracker of the cleaned mesh, if it was changed
            }
            if (!links.empty()) // (v33.8) the joined mesh must be periodic here: pairs of the points of the periodic patches (throws if not)
            {
                perPairsJ = pairPeriodicPoints(mesh, links);
                perEntPartner.assign(J.ent.size(), -1);
                std::unordered_map<int, int> entOfWall;
                for (size_t e = 0; e < J.ent.size(); ++e)
                    if (!J.ent[e].lev.empty() && J.ent[e].lev[0] >= 0) entOfWall[J.ent[e].lev[0]] = int(e);
                long nEp = 0;
                for (const auto& pr : perPairsJ)
                {
                    const auto ia = entOfWall.find(pr.a), ib = entOfWall.find(pr.b);
                    if (ia == entOfWall.end() || ib == entOfWall.end()) continue;
                    perEntPartner[size_t(ia->second)] = ib->second, perEntPartner[size_t(ib->second)] = ia->second, ++nEp;
                }
                perRef.clear();
                mirrorPeriodicPoints(mesh, perPairsJ, links, perRef); // takes the reference positions
                perNPts = mesh.pts.size();
                std::printf("    periodic after the join: %zu point pairs, %ld layer column pairs (local column repairs act on both sides)\n",
                            perPairsJ.size(), nEp);
            }
            ffDiag(mesh, "TOPO-temizlik", cfg); orderDiag("TOPO-temizlik");
            Quality q0 = live()->make();
            int nMoved = 0;
            q = (q0.nBadCells > 0 || q0.nWarp > 0) && cfg.optimizeSweeps > 0
                    ? optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nMoved, false, &q0, nullptr, &blProtected, live())
                    : q0;
            long nRestored = 0;
            for (int pass = 0; pass < 4 && cfg.layerOptimize; ++pass)
            {
                const long nr = blValidateColumns(J, mesh, blProtected);
                if (!nr) break;
                nRestored += nr;
                int nm = 0;
                q = optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nm, false, nullptr, nullptr, &blProtected, live());
                nMoved += nm;
            }
            if (cfg.layerOptimize)
                std::printf("    layer points are optimiser candidates (layerOptimize on): %ld columns were put back and frozen by the layer-order / "
                            "displacement validation\n", nRestored);
            // Last local repair (candidate with rollback): the columns of the layer cells that are still invalid or
            // beyond the limits are compressed towards their wall points, x_new = x_wall + s (x_old - x_wall) with
            // s = 0.6 (the position update of the specification's section 18 with the wall point as anchor); kept
            // only if the number of failing cells drops.  The columns are recorded as compressed after the join.
            for (int pass = 0; pass < 6 && q.nBadCells > 0; ++pass)
            {
                std::vector<char> hitEnt(J.ent.size(), 0);
                long nStacks = 0;
                for (int c = 0; c < mesh.nCells; ++c)
                {
                    if (!q.bad[c] || J.cellLayer[c] == 0) continue;
                    ++nStacks;
                    for (int e : J.stacks[J.cellColumn[c]].ents)
                        if (e >= 0) hitEnt[e] = 1;
                }
                if (!nStacks) break;
                for (size_t e = 0; e < hitEnt.size() && !perEntPartner.empty(); ++e) // (v33.8) a periodic column and its image together
                    if (hitEnt[e] && perEntPartner[e] >= 0) hitEnt[size_t(perEntPartner[e])] = 1;
                std::vector<Vec3> keep = mesh.pts;
                long nEnt = 0;
                for (size_t e = 0; e < J.ent.size(); ++e)
                {
                    if (!hitEnt[e] || J.ent[e].lev.empty() || J.ent[e].lev[0] < 0) continue;
                    const BlEntity& en = J.ent[e];
                    ++nEnt;
                    for (int k = 1; k <= en.nmax; ++k)
                    {
                        blm::V3 xn;
                        if (blm::radialUpdate(toB(mesh.pts[en.lev[k]]), toB(mesh.pts[en.lev[0]]), 0.6, 0.0, xn)) mesh.pts[en.lev[k]] = toV(xn);
                    }
                }
                Quality qt = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
                int nm = 0;
                if (qt.nBadCells > 0 && cfg.optimizeSweeps > 0) qt = optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nm, false, &qt, nullptr, &blProtected, live());
                const bool better = 1000L * (qt.negVol + qt.negPyr) + qt.nBadCells < 1000L * (q.negVol + q.negPyr) + q.nBadCells &&
                                    blValidateColumns(J, mesh, blProtected, true) == 0;
                std::printf("    local repair %d: %ld columns of failing layer cells compressed to 60 %% -> cells below the limits %d -> %d (invalid faces %d "
                            "-> %d): %s\n", pass + 1, nEnt, q.nBadCells, qt.nBadCells, q.negPyr + q.negVol, qt.negPyr + qt.negVol,
                            better ? "kept" : "rolled back");
                if (!better) { mesh.pts = std::move(keep); break; }
                for (size_t e = 0; e < J.ent.size(); ++e)
                    if (hitEnt[e] && !J.ent[e].lev.empty() && J.ent[e].lev[0] >= 0)
                        for (int k = 0; k <= J.ent[e].nmax; ++k) J.startPos[J.ent[e].lev[k]] = J.startPos[J.ent[e].lev[0]] + 0.6 * (J.startPos[J.ent[e].lev[k]] - J.startPos[J.ent[e].lev[0]]);
                J.nRepairedColumns += nEnt;
                q = qt;
            }
            ffDiag(mesh, "optimize+onarim", cfg); orderDiag("optimize+onarim");
            dualSmoothStage(mesh, q, cfg, &J, &blProtected, true, live()); // layer path correction / transition projection (candidates with rollback)
            orderDiag("layer-path-smooth");
            long badLayer = 0, badCore = 0;
            for (int c = 0; c < mesh.nCells; ++c)
                if (q.bad[c]) (J.cellLayer[c] > 0 ? badLayer : badCore)++;
            std::printf("    after the join: cells below the quality limits %d (invalid faces %d); optimised with the layer structure protected: %d "
                        "points moved -> %d cells below the limits (%ld layer cells, %ld core cells), invalid faces %d\n",
                        q0.nBadCells, q0.negPyr + q0.negVol, nMoved, q.nBadCells, badLayer, badCore, q.negPyr + q.negVol);
        }
        else if (!legacyLayers) stages.skip("BLJOIN", "katman-yok"), stages.begin("POLYQUALITY");
        if (legacyLayers)
        {
            stages.begin("BL");
            std::printf("[6] boundary layers: %d layers, growth %.2f              %.1fs\n", cfg.nLayers, cfg.layerGrowth,
                        elapsed());
            std::vector<char> baseBad = q.bad;
            std::vector<double> scale(base.pts.size(), 1.0);
            // CAD face of every base boundary face (nearest surface triangle of the tet mesh)
            std::vector<int> cadTag(base.faces.size(), -1);
            // average length of the surface-mesh (triangle) edges at the surface node nearest to every boundary face
            std::vector<double> wallH(base.faces.size(), 0);
            {
                ScopedTimer timer_("layers: wall sizes (wallH)");
                std::vector<uint64_t> ek;
                for (auto& [tri, info] : tm.triInfo)
                    for (int e = 0; e < 3; ++e) ek.push_back(edgeKey(tri[e], tri[(e + 1) % 3]));
                std::sort(ek.begin(), ek.end());
                ek.erase(std::unique(ek.begin(), ek.end()), ek.end());
                std::vector<double> sum(tm.pts.size(), 0);
                std::vector<int> cnt(tm.pts.size(), 0);
                for (uint64_t k : ek)
                    {
                        const int a = int(k >> 32), b = int(k & 0xffffffffu);
                        const double l = mag(tm.pts[a] - tm.pts[b]);
                        sum[a] += l, sum[b] += l, cnt[a]++, cnt[b]++;
                    }
                std::vector<Vec3> sp;
                std::vector<double> sh;
                for (size_t v = 0; v < tm.pts.size(); ++v)
                    if (cnt[v]) sp.push_back(tm.pts[v]), sh.push_back(sum[v] / cnt[v]);
                KdTree nodeTree;
                nodeTree.build(sp);
                for (int f = base.nInternal(); f < int(base.faces.size()); ++f)
                {
                    Vec3 C, S;
                    faceGeom(base.pts, base.faces[f], C, S);
                    wallH[f] = sh[nodeTree.nearest(C)];
                }
            }
            double sizeSpreadMed = 1, sizeSpread90 = 1; // surface cell size p90/p10 inside a CAD face
            {
                ScopedTimer timer_("layers: CAD face of wall faces (cadTag)");
                std::vector<Vec3> tc;
                std::vector<int> tt;
                std::map<int, std::vector<double>> triSize; // per CAD face: edge length scale of its surface triangles
                for (auto& [tri, info] : tm.triInfo)
                {
                    tc.push_back((1.0 / 3.0) * (tm.pts[tri[0]] + tm.pts[tri[1]] + tm.pts[tri[2]]));
                    tt.push_back(info.second);
                    triSize[info.second].push_back(std::sqrt(mag(cross(tm.pts[tri[1]] - tm.pts[tri[0]], tm.pts[tri[2]] - tm.pts[tri[0]]))));
                }
                std::vector<double> spread;
                for (auto& [tag, v] : triSize)
                {
                    if (v.size() < 30) continue;
                    std::sort(v.begin(), v.end());
                    spread.push_back(v[size_t(0.9 * (v.size() - 1))] / v[size_t(0.1 * (v.size() - 1))]);
                }
                std::sort(spread.begin(), spread.end());
                if (!spread.empty()) sizeSpreadMed = spread[spread.size() / 2], sizeSpread90 = spread[size_t(0.9 * (spread.size() - 1))];
                KdTree tree;
                tree.build(tc);
                // auto sizing: small and large triangles meet, the nearest centroid may belong to a small triangle of
                // the neighbouring CAD face - take the triangle nearest to the face centre instead
                std::vector<std::array<Vec3, 3>> tv;
                std::vector<double> tRad; // distance of the farthest corner from the centroid, per triangle
                double rMax = 0;
                for (auto& [tri, info] : tm.triInfo)
                {
                    tv.push_back({tm.pts[tri[0]], tm.pts[tri[1]], tm.pts[tri[2]]});
                    tRad.push_back(0);
                    for (auto& v : tv.back()) tRad.back() = std::max(tRad.back(), mag(v - tc[tv.size() - 1]));
                    rMax = std::max(rMax, tRad.back());
                }
                auto triDist2 = [](const Vec3& p, const std::array<Vec3, 3>& t) { // squared distance point - triangle
                    const Vec3 a = t[0], ab = t[1] - a, ac = t[2] - a, ap = p - a;
                    const double d1 = dot(ab, ap), d2 = dot(ac, ap), aa = dot(ab, ab), bb = dot(ac, ac), ab_ac = dot(ab, ac);
                    const double det = aa * bb - ab_ac * ab_ac;
                    if (det > 0)
                    {
                        const double u = (bb * d1 - ab_ac * d2) / det, v = (aa * d2 - ab_ac * d1) / det;
                        if (u >= 0 && v >= 0 && u + v <= 1) { Vec3 r = ap - u * ab - v * ac; return dot(r, r); }
                    }
                    double best = 1e300;
                    for (int e = 0; e < 3; ++e) // closest point on the edges
                    {
                        const Vec3 s0 = t[e], se = t[(e + 1) % 3] - s0;
                        const double l2 = dot(se, se), w = l2 > 0 ? std::clamp(dot(p - s0, se) / l2, 0.0, 1.0) : 0;
                        const Vec3 r = p - s0 - w * se;
                        best = std::min(best, dot(r, r));
                    }
                    return best;
                };
                for (int f = base.nInternal(); f < int(base.faces.size()); ++f)
                {
                    Vec3 C, S;
                    faceGeom(base.pts, base.faces[f], C, S);
                    double d0;
                    int i = tree.nearest(C, &d0);
                    if (cfg.autoFaces)
                    {
                        double best = triDist2(C, tv[i]);
                        tree.radius(C, d0 + rMax, [&](int j) {
                            // exact shortcut: the triangle lies at least (centroid distance - its radius) from C
                            const double lb = mag(tc[j] - C) - tRad[j];
                            if (lb > 0 && lb * lb > best * (1 + 1e-9)) return;
                            const double dj = triDist2(C, tv[j]);
                            if (dj < best * (1 - 1e-9) - 1e-30) best = dj, i = j;
                        });
                    }
                    cadTag[f] = tt[i];
                }
            }
            long bestScore = -1;
            int sinceBest = 0;
            std::vector<Vec3> prevInit, prevOpt; // previous attempt: initial and optimised point positions
            std::vector<int> prevWallIdx;
            ScopedTimer tLoop("layer loop");
            for (int it = 0;; ++it)
            {
                LayerResult L = addLayers(base, cfg, links, pairs, scale, cadTag, wallH);
                // repair rounds: warm start.  Every point keeps the correction the optimiser gave it in the
                // previous attempt (optimised - initial position; layer points matched by wall point and level,
                // so this works when columns collapse too).  Where the layers did not change, the mesh is the
                // optimised one again and only the cells around the thinned columns are left to repair.
                std::vector<Vec3> initPts = L.mesh.pts;
                int nWarm = -1, nCold = 0;
                if (!prevInit.empty())
                {
                    ScopedTimer timer_("layers: warm start");
                    const int nB = int(base.pts.size()), nL = cfg.nLayers, nPt = int(L.mesh.pts.size());
                    // previous counterpart of every point (-1: none)
                    std::vector<int> old(nPt, -1);
                    for (int p = 0; p < nB; ++p)
                    {
                        old[p] = p;
                        if (L.wallIdx[p] >= 0 && prevWallIdx[p] >= 0)
                            for (int l = 0; l < nL; ++l) old[nB + L.wallIdx[p] * nL + l] = nB + prevWallIdx[p] * nL + l;
                    }
                    // points whose initial position changed (more than 1 % of their shortest edge)
                    std::vector<double> len(nPt, 1e300);
                    for (const FaceView f : L.mesh.faces)
                        for (size_t i = 0; i < f.size(); ++i)
                        {
                            const int a = f[i], b = f[(i + 1) % f.size()];
                            const double l = mag(initPts[a] - initPts[b]);
                            if (l > 0) len[a] = std::min(len[a], l), len[b] = std::min(len[b], l);
                        }
                    std::vector<char> cold(nPt, 0);
                    for (int k = 0; k < nPt; ++k)
                        cold[k] = old[k] < 0 || mag(initPts[k] - prevInit[old[k]]) > 0.01 * len[k];
                    // cold zone: the cells around changed points, widened by a few cell rings
                    const int nCl = L.mesh.nCells, nIn = L.mesh.nInternal();
                    std::vector<char> zc(nCl, 0);
                    for (int f = 0; f < int(L.mesh.faces.size()); ++f)
                    {
                        bool any = false;
                        for (int v : L.mesh.faces[f]) any = any || cold[v];
                        if (any) zc[L.mesh.owner[f]] = 1, zc[f < nIn ? L.mesh.neigh[f] : L.mesh.owner[f]] = 1;
                    }
                    for (int ring = 0; ring < 2; ++ring)
                    {
                        std::vector<char> z2 = zc;
                        for (int f = 0; f < nIn; ++f)
                            if (zc[L.mesh.owner[f]] || zc[L.mesh.neigh[f]]) z2[L.mesh.owner[f]] = z2[L.mesh.neigh[f]] = 1;
                        zc.swap(z2);
                    }
                    for (int f = 0; f < int(L.mesh.faces.size()); ++f)
                        if (zc[L.mesh.owner[f]] || (f < nIn && zc[L.mesh.neigh[f]]))
                            for (int v : L.mesh.faces[f]) cold[v] = 1;
                    nWarm = 0;
                    for (int k = 0; k < nPt; ++k)
                    {
                        if (cold[k]) { nCold++; continue; }
                        L.mesh.pts[k] = L.mesh.pts[k] + (prevOpt[old[k]] - prevInit[old[k]]);
                        nWarm++;
                    }
                }
                ScopedTimer tTrack("layers: QualityTracker init");
                std::unique_ptr<QualityTracker> T0(new QualityTracker(L.mesh, cfg.maxNonOrtho, cfg.maxSkewness));
                Quality q0 = T0->make(); // = checkQuality(L.mesh, ...), reused by the optimiser
                tTrack.done();
                if (std::getenv("PM_DIAG")) layerDiag(base, L, q0, cfg, cadTag);
                int nMoved = 0;
                Quality ql = (q0.nBadCells > 0 || q0.nWarp > 0) ? optimizeQuality(L.mesh, cfg, cfg.optimizeSweeps, &nMoved, false, &q0, std::move(T0)) : q0;

                prevInit = std::move(initPts), prevOpt = L.mesh.pts, prevWallIdx = L.wallIdx;
                int nNewBad = 0;
                std::vector<char> badNew(L.mesh.nCells, 0);
                for (int c = 0; c < L.mesh.nCells; ++c)
                    if (ql.bad[c] && (c >= base.nCells || !baseBad[c])) badNew[c] = 1, nNewBad++;
                if (it == 0 && cfg.layerPerFace)
                    std::printf("    one thickness per CAD face (%d faces); %.1f %% of the wall points have exactly their face's thickness,\n"
                                "    the rest ramp towards a thinner neighbour face or a narrow gap\n"
                                "    surface cell size inside a face (90th / 10th percentile): typical face %.2f, 9 of 10 faces below %.2f\n",
                                L.nFacesT, 100 * L.nominalShare, sizeSpreadMed, sizeSpread90);
                if (it == 0)
                    std::printf("    total thickness %.3g .. %.3g; limited by a narrow gap at %d wall points, collapsed at %d points on sharp edges\n",
                                L.thickMin, L.thickMax, L.nGapLimited, L.nPinned);
                if (nWarm >= 0)
                    std::printf("    warm start: %d points keep their optimised position, %d around the changed layers start afresh\n", nWarm, nCold);
                if (nMoved > 0)
                    std::printf("    optimised: %d points moved, cells below the quality limits %d -> %d (invalid faces %d -> %d)\n", nMoved,
                                q0.nBadCells, ql.nBadCells, q0.negPyr + q0.negVol, ql.negPyr + ql.negVol);
                // keep the best attempt: invalid cells count far more than cells merely beyond the limits
                const long score = 1000L * (ql.negVol + ql.negPyr) + nNewBad;
                std::vector<int> wallFace = L.wallFace, src = L.src;
                std::vector<char> sharpPt = L.sharp;
                if (bestScore < 0 || score < bestScore)
                {
                    bestScore = score, sinceBest = 0;
                    mesh = std::move(L.mesh);
                    q = ql;
                }
                else ++sinceBest;
                if (nNewBad == 0 || it == 8 || sinceBest >= 2)
                {
                    if (bestScore > 0) std::printf("    kept the best attempt (%ld cells still below limits)\n", bestScore % 1000);
                    break;
                }
                // wall points responsible for the new bad cells get thinner layers
                const PolyMesh& lm = sinceBest == 0 ? mesh : L.mesh;
                std::vector<char> hit(base.pts.size(), 0);
                for (int f = 0; f < int(lm.faces.size()); ++f)
                {
                    if (!(badNew[lm.owner[f]] || (f < lm.nInternal() && badNew[lm.neigh[f]]))) continue;
                    for (int v : lm.faces[f])
                        if (v < int(base.pts.size()) && src[v] >= 0) hit[src[v]] = 1;
                }
                for (int c = base.nCells; c < lm.nCells; ++c)
                    if (badNew[c])
                        for (int v : base.faces[wallFace[(c - base.nCells) / cfg.nLayers]]) hit[v] = 1;
                for (auto& pr : pairs) hit[pr.a] = hit[pr.b] = hit[pr.a] || hit[pr.b];
                // ... except on knife edges, where thin wrapped layers stay skewed whatever their
                // thickness: there the layers are collapsed onto the edge instead (scale < 0)
                int nHit = 0, nCollapse = 0;
                for (size_t p = 0; p < hit.size(); ++p)
                {
                    if (!hit[p] || scale[p] < 0) continue;
                    if (sharpPt[p]) scale[p] = -1, nCollapse++;
                    else scale[p] = std::max(0.1, scale[p] * 0.6), nHit++;
                }
                for (int sweep = 0; sweep < 2; ++sweep) // gradual thickness change along the wall
                    for (int f = base.nInternal(); f < int(base.faces.size()); ++f)
                    {
                        double mn = 1e300;
                        for (int v : base.faces[f])
                            if (scale[v] > 0) mn = std::min(mn, scale[v]);
                        for (int v : base.faces[f])
                            if (scale[v] > 0) scale[v] = std::min(scale[v], 1.25 * mn);
                    }
                for (auto& pr : pairs) scale[pr.a] = scale[pr.b] = std::min(scale[pr.a], scale[pr.b]);
                std::printf("    repair %d: %d cells below limits (neg. pyramids %d, non-ortho %d, skew %d faces) -> thinning layers at %d wall points, collapsing them at %d knife-edge points\n",
                            it + 1, nNewBad, ql.negPyr, ql.nNonOrtho, ql.nSkew, nHit, nCollapse);
            }
            stages.end("BL", "yontem=legacy-poly-sonrasi");
            // Memory: the legacy layer block was the last reader of the core dual and of the tet mesh
            base = PolyMesh();
            releaseTetMesh(tm);
            stages.skip("BLJOIN", "legacy");
            stages.begin("POLYQUALITY");
            QS.reset(); // 'mesh' was replaced
            pmif::stageDumpCfg(mesh, cfg, "5_layers"); // A0/A1 test hook
        }
        ffDiag(mesh, "katman-duzeltme", cfg); orderDiag("katman-duzeltme");
        // final polish: decomposition tets of the faces (OpenFOAM "face tets", used by particle tracking).  faceTetPolish
        // on (default): one pass, rolled back as a whole as soon as one cell gets worse (on the swirler it takes 1030 ->
        // 92 faces and is thrown away for 3 invalid / 7 limit cells).  faceTetPolish local (v28): see below.
        if (cfg.optimizeSweeps > 0 && cfg.faceTetPolish && !cfg.faceTetPolishLocal && q.nFaceTet > 0)
        {
            // faceTetPolish on: the pass of v27 (rolled back as a whole when one cell gets worse)
            ScopedTimer timer_("face-tet polish");
            std::vector<Vec3> keep = mesh.pts; // the optimiser moves points only
            int nMoved = 0;
            Quality qt = optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nMoved, true, &q, nullptr, B.active ? &blProtected : nullptr, live());
            if (B.active && cfg.layerOptimize)
            {
                // columns that lost their order are put back and frozen; the result is judged after that
                std::vector<char> prot2 = blProtected;
                if (blValidateColumns(J, mesh, prot2) > 0) qt = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
            }
            if (1000L * (qt.negVol + qt.negPyr) + qt.nBadCells <= 1000L * (q.negVol + q.negPyr) + q.nBadCells && qt.nFaceTet < q.nFaceTet)
            {
                std::printf("    optimised: %d points moved, faces with poor decomposition tets %d -> %d\n", nMoved, q.nFaceTet, qt.nFaceTet);
                q = qt;
            }
            else mesh.pts = std::move(keep);
        }
        ffDiag(mesh, "face-tet-polish", cfg); orderDiag("face-tet-polish");
        if (std::getenv("PM_DIAG") && B.active)
        {
            const OrthoQuality oq = orthogonalQuality(mesh);
            std::vector<int> ord(mesh.nCells);
            std::iota(ord.begin(), ord.end(), 0);
            std::sort(ord.begin(), ord.end(), [&](int a2, int b2) { return oq.cell[a2] < oq.cell[b2] || (oq.cell[a2] == oq.cell[b2] && a2 < b2); });
            std::vector<Vec3> cen(mesh.nCells);
            std::vector<int> nf(mesh.nCells, 0);
            for (int f = 0; f < int(mesh.faces.size()); ++f)
            {
                Vec3 C, S2;
                faceGeom(mesh.pts, mesh.faces[f], C, S2);
                cen[mesh.owner[f]] = cen[mesh.owner[f]] + C, nf[mesh.owner[f]]++;
                if (f < mesh.nInternal()) cen[mesh.neigh[f]] = cen[mesh.neigh[f]] + C, nf[mesh.neigh[f]]++;
            }
            {
                // failing faces by position in the layer structure and by kind
                long cat[5][4] = {{0}};
                const char* cn[5] = {"core-core", "core-layer(interface)", "layer cap", "layer side", "boundary"};
                for (int f = 0; f < int(mesh.faces.size()); ++f)
                {
                    if (!q.badFace[f]) continue;
                    const int o = mesh.owner[f], nb = f < mesh.nInternal() ? mesh.neigh[f] : -1;
                    const int lo = J.cellLayer[o], ln = nb >= 0 ? J.cellLayer[nb] : -1;
                    const int c = nb < 0 ? 4 : (lo == 0 && ln == 0) ? 0 : (lo == 0 || ln == 0) ? 1 : J.cellColumn[o] == J.cellColumn[nb] ? 2 : 3;
                    cat[c][int(q.badFace[f])]++;
                }
                for (int c = 0; c < 5; ++c)
                    std::printf("    PM_DIAG failing faces %-22s non-ortho %ld, pyramid %ld, skew %ld\n", cn[c], cat[c][1], cat[c][2], cat[c][3]);
                long kind[4] = {0}, jn = 0, rs[bl::kNumReasons] = {0}, qb[4] = {0}, nb2 = 0;
                for (int c = 0; c < mesh.nCells; ++c)
                {
                    if (!q.bad[c] || J.cellLayer[c] == 0) continue;
                    const int nd = J.stacks[J.cellColumn[c]].node;
                    if (nd < 0 || B.res.colOf[nd] < 0) { nb2++; continue; }
                    const bl::Column& cl = B.res.col[B.res.colOf[nd]];
                    kind[cl.edgeKind]++, jn += cl.junction > 0, qb[cl.q < 0.5 ? 0 : cl.q < 0.7 ? 1 : cl.q < 0.9 ? 2 : 3]++;
                    for (int i = 0; i < bl::kNumReasons; ++i) rs[i] += (cl.reasons >> i) & 1u;
                }
                std::printf("    PM_DIAG failing layer cells by node: smooth %ld concave %ld convex %ld mixed %ld | junction %ld | q<0.5 %ld <0.7 %ld <0.9 %ld >=0.9 %ld | no node %ld | reasons:",
                            kind[0], kind[1], kind[2], kind[3], jn, qb[0], qb[1], qb[2], qb[3], nb2);
                for (int i = 0; i < bl::kNumReasons; ++i)
                    if (rs[i]) std::printf(" %s %ld", bl::reasonText(1u << i).c_str(), rs[i]);
                std::printf("\n");
            }
            long byLayer[64] = {0};
            for (int c = 0; c < mesh.nCells; ++c)
                if (oq.cell[c] < 0.25) byLayer[std::min(63, J.cellLayer[c])]++;
            {
                long kind[4] = {0}, jn = 0, comp = 0, nn = 0;
                for (int c = 0; c < mesh.nCells; ++c)
                {
                    if (oq.cell[c] >= 0.2 || J.cellLayer[c] == 0) continue;
                    const int nd = J.stacks[J.cellColumn[c]].node;
                    if (nd < 0 || B.res.colOf[nd] < 0) { nn++; continue; }
                    const bl::Column& cl = B.res.col[B.res.colOf[nd]];
                    kind[cl.edgeKind]++, jn += cl.junction > 0, comp += cl.reasons != 0;
                }
                std::printf("    PM_DIAG layer cells with orthogonal quality < 0.2 by node: smooth %ld concave %ld convex %ld mixed %ld | junction %ld | "
                            "compressed/terminated %ld | no node %ld\n", kind[0], kind[1], kind[2], kind[3], jn, comp, nn);
            }
            std::printf("    PM_DIAG cells with orthogonal quality < 0.25 by layer (0 = core):");
            for (int l = 0; l <= B.par.N; ++l) std::printf(" %d: %ld", l, byLayer[l]);
            std::printf("\n");
            for (int i = 0; i < 25 && i < mesh.nCells; ++i)
            {
                const int c = ord[i];
                const Vec3 x = (1.0 / nf[c]) * cen[c];
                std::printf("    PM_DIAG worst cell %d oq %.3f layer %d faces %d centre %.4g %.4g %.4g\n", c, oq.cell[c], J.cellLayer[c], nf[c], x.x, x.y, x.z);
                if (i < 2 && std::getenv("PM_DIAG_CELL"))
                    for (int f = 0; f < int(mesh.faces.size()); ++f)
                    {
                        const bool own = mesh.owner[f] == c, nb = f < mesh.nInternal() && mesh.neigh[f] == c;
                        if (!own && !nb) continue;
                        const int o = own ? (f < mesh.nInternal() ? mesh.neigh[f] : -1) : mesh.owner[f];
                        std::printf("      face %d other cell %d (layer %d):", f, o, o >= 0 ? J.cellLayer[o] : -1);
                        for (int v : mesh.faces[f]) std::printf(" (%.4g %.4g %.4g)", mesh.pts[v].x, mesh.pts[v].y, mesh.pts[v].z);
                        std::printf("\n");
                    }
            }
        }
        if (B.active && cfg.orthoPolish > 0 && cfg.optimizeSweeps > 0)
        {
            // Orthogonal-quality polish, a candidate with rollback.  Columns that lose their order are put back and
            // frozen, the quality limits are repaired first, and the polish is repeated until no column is put back.
            const OrthoQuality o0 = orthogonalQuality(*live(), false);
            if (o0.min < cfg.orthoPolish)
            {
                const std::vector<Vec3> keep = mesh.pts;
                const std::vector<char> protKeep = blProtected;
                Quality qt = q;
                int nm = 0;
                long nFrozen = 0;
                for (int pass = 0; pass < 4; ++pass)
                {
                    nm += polishOrthogonal(mesh, cfg, &blProtected, cfg.orthoPolish, pass == 0 ? 12 : 6, live());
                    long nr = cfg.layerOptimize ? blValidateColumns(J, mesh, blProtected) : 0; // put back + freeze
                    Quality qc = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
                    if (qc.nBadCells > 0) // the limits come first: repair what the polish (or a put-back column) broke
                    {
                        int nm2 = 0;
                        optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nm2, false, &qc, nullptr, &blProtected, live());
                        if (cfg.layerOptimize) nr += blValidateColumns(J, mesh, blProtected);
                    }
                    nFrozen += nr;
                    if (!nr) break;
                }
                qt = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
                const OrthoQuality o1 = orthogonalQuality(*live(), false);
                long c0 = 0, c1 = 0;
                for (double v : o0.cell) c0 += v < cfg.orthoPolish;
                for (double v : o1.cell) c1 += v < cfg.orthoPolish;
                const bool ok = 1000L * (qt.negVol + qt.negPyr) + qt.nBadCells <= 1000L * (q.negVol + q.negPyr) + q.nBadCells &&
                                qt.nFaceTet <= q.nFaceTet + q.nFaceTet / 4 + 20 && (o1.below01 < o0.below01 || (o1.below01 == o0.below01 && c1 < c0));
                std::printf("    orthogonal-quality polish (target %.2f): %d points moved, %ld columns frozen; min %.4f -> %.4f, cells below the target "
                            "%ld -> %ld, below 0.10: %ld -> %ld, cells beyond the limits %d -> %d: %s\n", cfg.orthoPolish, nm, nFrozen, o0.min, o1.min, c0,
                            c1, o0.below01, o1.below01, q.nBadCells, qt.nBadCells, ok ? "kept" : "rolled back");
                if (ok) q = qt;
                else mesh.pts = keep, blProtected = protKeep;
            }
        }
        // Node smoothing (target search / perturbation) with the incremental check kept: the tracker lends its cell ->
        // faces / point -> faces lists to the working mesh of the smoothing and releases its geometry while the smoothing
        // runs (the working mesh has the same numbers); afterwards it takes the geometry of the working mesh back and
        // is synchronised around the moved nodes - no second tracker is built, and the memory of the stage stays that
        // of the working mesh (dualSmoothNodes / smoothLend).
        ffDiag(mesh, "orto-polish", cfg); orderDiag("orto-polish");
        if (cfg.dual.smoothTarget || cfg.dual.smoothPerturb)
            dualSmoothStage(mesh, q, cfg, B.active ? &J : nullptr, B.active ? &blProtected : nullptr, false, live()); // target search / perturbation
        // faceTetPolish local (v28): after the orthogonal-quality polish and the node smoothing (run before them, the
        // orthogonal-quality polish - whose gate allows only a few more poor decomposition tets - was rolled back on the
        // swirler: orthogonal quality min 0.20 -> 0.10).  Local rollback: the cells the pass takes beyond a limit, makes
        // invalid, or takes below orthogonal quality 0.2 (and below their value before), and the faces whose neighbour
        // volume ratio rises above max(before, maxVolumeRatio), get the points of the surrounding cells back and frozen;
        // the pass runs again (at most 6 rounds).  Kept only if no cell is worse than before and the number of faces
        // with a poor decomposition tet drops.  Optimiser terms of the pass: face pyramids flatter than cos 0.2 and
        // non-orthogonality above 35 degrees are penalised softly (otherwise the tail of the distribution grows).
        // (a lambda: faceTetGate repair runs the same pass once more after the volume-transition improvement)
        auto localFaceTetPolish = [&]() {
            ScopedTimer timer_("face-tet polish");
            const std::vector<Vec3> keep = mesh.pts; // the optimiser moves points only
            std::vector<char> prot = B.active ? blProtected : std::vector<char>(mesh.pts.size(), 0);
            const std::vector<double> oq0 = live()->orthoCells(); // orthogonal quality per cell before the pass
            auto oqWorse = [&](const std::vector<double>& oq1, int c) { return oq1[c] < 0.2 && oq1[c] < oq0[c] - 1e-12; };
            // the distribution of the mesh is kept too: a face whose non-orthogonality rises by more than 2 degrees to above
            // 40 degrees, or whose neighbour volume ratio rises above max(before, maxVolumeRatio), counts as worse
            const std::vector<double> ang0 = live()->ang, vol0 = live()->vol;
            const double vrLim = cfg.maxVolumeRatio > 0 ? cfg.maxVolumeRatio : 20.0;
            auto vratio = [](double a, double b) { return a > 0 && b > 0 ? std::max(a / b, b / a) : 1e300; };
            auto distWorse = [&](const QualityTracker& T, int f) {
                if (f >= mesh.nInternal()) return false;
                const double r1 = vratio(T.vol[mesh.owner[f]], T.vol[mesh.neigh[f]]);
                return r1 > vrLim && r1 > vratio(vol0[mesh.owner[f]], vol0[mesh.neigh[f]]) * (1 + 1e-9);
            };
            int nMovedAll = 0, rounds = 0;
            long nFrozen = 0;
            Quality qt;
            for (int round = 0; round < 6; ++round)
            {
                ++rounds;
                int nMoved = 0;
                // face pyramids flatter than cos 0.2 penalised (orthogonal quality kept, see oqWorse)
                qt = optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nMoved, true, round == 0 ? &q : nullptr, nullptr, &prot, live(), 0.2, 35.0);
                nMovedAll += nMoved;
                // columns that lost their order are put back and frozen; the result is judged after that
                {
                    // columns that lost their order go back to where they were before the polish (not to their
                    // positions of the BL stage: the rest of the mesh has moved since then) and are frozen
                    long nCol = 0;
                    if (B.active && cfg.layerOptimize)
                    {
                        std::vector<char> hit(mesh.pts.size(), 0);
                        const std::vector<Vec3> now = mesh.pts;
                        nCol = blValidateColumns(J, mesh, hit);
                        if (nCol)
                        {
                            mesh.pts = now;
                            for (size_t v = 0; v < hit.size(); ++v)
                                if (hit[v]) mesh.pts[v] = keep[v], prot[v] = 1;
                        }
                    }
                    if (nCol > 0) qt = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
                    if (std::getenv("PM_FFDIAG"))
                        std::printf("    [FFDIAG] polish tur %d: kolon_geri=%ld sinir_alti=%d gecersiz=%d kotu_tet=%d\n", round + 1, nCol, qt.nBadCells, qt.negVol + qt.negPyr, qt.nFaceTet);
                }
                // cells worse than before: beyond a limit / invalid now and not before
                std::vector<char> back(mesh.pts.size(), 0);
                long nWorse = 0;
                const std::vector<double>& oq1 = live()->orthoCells();
                for (int f = 0; f < int(mesh.faces.size()); ++f)
                {
                    const int o = mesh.owner[f], nb = f < mesh.nInternal() ? mesh.neigh[f] : -1;
                    const bool w = (qt.bad[o] && !q.bad[o]) || (nb >= 0 && qt.bad[nb] && !q.bad[nb]) || (qt.badFace[f] == 2 && q.badFace[f] != 2) ||
                                   oqWorse(oq1, o) || (nb >= 0 && oqWorse(oq1, nb)) || distWorse(*live(), f);
                    if (!w) continue;
                    ++nWorse;
                    for (int v : mesh.faces[f]) back[v] = 1;
                }
                if (std::getenv("PM_FFDIAG"))
                {
                    long nA = 0, nV = 0, nO = 0, nB = 0;
                    for (int f = 0; f < int(mesh.faces.size()); ++f)
                    {
                        const int o = mesh.owner[f], nb = f < mesh.nInternal() ? mesh.neigh[f] : -1;
                        nB += (qt.bad[o] && !q.bad[o]) || (nb >= 0 && qt.bad[nb] && !q.bad[nb]) || (qt.badFace[f] == 2 && q.badFace[f] != 2);
                        nO += oqWorse(oq1, o) || (nb >= 0 && oqWorse(oq1, nb));
                        if (f < mesh.nInternal())
                        {
                            const QualityTracker& T = *live();
                            nA += T.ang[f] > 40 && T.ang[f] > ang0[f] + 2;
                            const double r1 = vratio(T.vol[o], T.vol[nb]);
                            nV += r1 > vrLim && r1 > vratio(vol0[o], vol0[nb]) * (1 + 1e-9);
                        }
                    }
                    std::printf("    [FFDIAG] polish kotulesen yuz: sinir/gecersiz=%ld orto=%ld nonortho=%ld hacim_orani=%ld\n", nB, nO, nA, nV);
                }
                if (!nWorse) break;
                // the points of the faces of those cells go back and stay where they are in the next round
                // one ring wider: the points of every cell around these points
                {
                    const QualityTracker& T = *live();
                    std::vector<char> ring(mesh.nCells, 0);
                    for (size_t v = 0; v < back.size(); ++v)
                        if (back[v])
                            for (int64_t i = T.pcStart[v]; i < T.pcStart[v + 1]; ++i) ring[T.pcList[i]] = 1;
                    for (int c = 0; c < mesh.nCells; ++c)
                        if (ring[c])
                            for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                                for (int v : mesh.faces[T.cfList[i]]) back[v] = 1;
                }
                for (size_t v = 0; v < back.size(); ++v)
                    if (back[v]) nFrozen += !prot[v], mesh.pts[v] = keep[v], prot[v] = 1;
                qt = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
            }
            if (qt.nBadCells > q.nBadCells || qt.negVol + qt.negPyr > q.negVol + q.negPyr)
            {
                // still worse: the limits first (the polish of the limits, decomposition tets weighted low)
                int nm = 0;
                qt = optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nm, false, &qt, nullptr, &prot, live());
                nMovedAll += nm;
                if (B.active && cfg.layerOptimize && blValidateColumns(J, mesh, prot, true) > 0) qt.nBadCells = q.nBadCells + 1; // (rolled back below)
            }
            long nOqWorse = 0;
            {
                const std::vector<double>& oq1 = live()->orthoCells();
                for (int c = 0; c < mesh.nCells; ++c) nOqWorse += oqWorse(oq1, c);
            }
            const bool ok = 1000L * (qt.negVol + qt.negPyr) + qt.nBadCells <= 1000L * (q.negVol + q.negPyr) + q.nBadCells && qt.nFaceTet < q.nFaceTet && !nOqWorse;
            if (nOqWorse) std::printf("    face-tet polish: %ld cells below orthogonal quality 0.2 (worse than before)\n", nOqWorse);
            std::printf("    face-tet polish: %d points moved in %d round(s), %ld points put back and frozen; faces with poor decomposition tets %d -> %d, "
                        "cells beyond the limits %d -> %d, invalid faces %d -> %d: %s\n", nMovedAll, rounds, nFrozen, q.nFaceTet, qt.nFaceTet, q.nBadCells,
                        qt.nBadCells, q.negVol + q.negPyr, qt.negVol + qt.negPyr, ok ? "kept" : "rolled back");
            if (ok) q = qt;
            else mesh.pts = keep;
        };
        if (cfg.optimizeSweeps > 0 && cfg.faceTetPolish && cfg.faceTetPolishLocal && q.nFaceTet > 0) localFaceTetPolish();
        // volumeRatioMerge: core cells far smaller than a core neighbour go into a neighbour (before the point movement of
        // maxVolumeRatio, which cannot mend a collapsed cell and is refused as a whole by one that is invalid)
        if (cfg.maxVolumeRatio > 0 && cfg.volumeRatioMerge && !(legacyLayers && mesh.nCells > nBaseCells))
        {
            ScopedTimer timer_("volume transition: small cells merged");
            const Quality qs = q;
            long cand0 = -1, cand = 0, nMerged = 0;
            int rounds = 0, nBack = 0;
            std::vector<char> banned(size_t(mesh.nCells), 0); // cells whose merge the full check refused
            for (; rounds < 10; ++rounds)
            {
                std::vector<char> isBl(size_t(mesh.nCells), 0);
                if (B.active)
                    for (int c = 0; c < mesh.nCells; ++c) isBl[c] = J.cellLayer[c] > 0;
                std::vector<double> vols;
                const VrAbove s = vrAbove(mesh, isBl, cfg, vols, false);
                const auto M = smallCellMerges(mesh, *live(), isBl, s.eps, cfg.maxVolumeRatio, cfg.optimizeMargin * cfg.maxNonOrtho,
                                               cfg.optimizeMargin * cfg.maxSkewness, banned, cand);
                if (cand0 < 0) cand0 = cand;
                if (M.empty()) break;
                PolyMesh before;
                before.faces = mesh.faces, before.owner = mesh.owner, before.neigh = mesh.neigh, before.patches = mesh.patches, before.nCells = mesh.nCells;
                std::vector<int> newId;
                QS.reset();
                mergeMeshCells(mesh, M, newId);
                Quality qt = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
                if (1000L * (qt.negVol + qt.negPyr + qt.nFewFaces) + qt.nBadCells > 1000L * (q.negVol + q.negPyr + q.nFewFaces) + q.nBadCells || qt.orderErr > q.orderErr)
                {
                    // back, and once more without the merges with a cell that is worse now at or next to the merged cell
                    std::vector<char> was(size_t(mesh.nCells), 0), near(size_t(mesh.nCells), 0);
                    for (size_t c = 0; c < newId.size(); ++c) was[newId[c]] |= q.bad[c];
                    for (int c = 0; c < mesh.nCells; ++c) near[c] = qt.bad[c] && !was[c];
                    for (int ring = 0; ring < 2; ++ring)
                    {
                        const std::vector<char> n0 = near;
                        for (int f = 0; f < mesh.nInternal(); ++f)
                            if (n0[mesh.owner[f]] || n0[mesh.neigh[f]]) near[mesh.owner[f]] = near[mesh.neigh[f]] = 1;
                    }
                    long nB = 0;
                    for (auto& m : M)
                        if (near[newId[m.first]]) banned[m.first] = 1, ++nB;
                    QS.reset();
                    mesh.faces = std::move(before.faces), mesh.owner.swap(before.owner), mesh.neigh.swap(before.neigh);
                    mesh.patches.swap(before.patches), mesh.nCells = before.nCells;
                    nBack += int(nB);
                    if (!nB) break;
                    continue;
                }
                std::vector<char> bn(size_t(mesh.nCells), 0);
                for (size_t c = 0; c < newId.size(); ++c) bn[newId[c]] |= banned[c];
                banned.swap(bn);
                if (B.active) blJoinFollowMerge(J, newId, mesh.nCells);
                q = std::move(qt), nMerged += long(M.size());
            }
            std::printf("[VOLRATIO] birlestirme tau=%.9g aday_hucre %ld -> %ld, birlestirilen_hucre=%ld geri_alinan=%d tur=%d | sinir_alti_hucre %d -> %d, gecersiz_yuz %d -> %d, "
                        "non-ortho max %.2f -> %.2f, skewness max %.3f -> %.3f\n", cfg.maxVolumeRatio, std::max(0L, cand0), cand, nMerged, nBack, rounds, qs.nBadCells, q.nBadCells,
                        qs.negVol + qs.negPyr, q.negVol + q.negPyr, qs.nonOrthMax, q.nonOrthMax, qs.skewMax, q.skewMax);
        }
        // BL / core label of every cell, kept to the report stage (prism layer cell = 1, core cell = 0)
        std::vector<char> cellIsBl(mesh.nCells, 0);
        for (int c = 0; c < mesh.nCells; ++c) cellIsBl[c] = B.active ? J.cellLayer[c] > 0 : (legacyLayers && c >= nBaseCells);
        CapTopo capTopo; // production labels of the BL caps (last layer cell / core cell per column) for the [CAPTRANS] report
        if (B.active) capTopo = capTopoBuild(J);
        const int nFaceTetBeforeVr = q.nFaceTet; // faceTetGate repair: faces with a poor decomposition tet before the improvement
        bool vrStrictMatters = false; // [AUTO-BL] (v33): the gate below would refuse more with strictLimits (see the AUTOREPAIR decision)
        if (cfg.maxVolumeRatio > 0 && cfg.volumeRatioSweeps > 0)
        {
            // Local improvement of an excessive neighbour volume transition (pm_volratio.hpp): core cells only, shared
            // faces of small-side candidates are shifted into the big neighbour.  Boundary points and every point of a
            // prism cell are fixed (BL protection, boundary conformity); each sweep is a candidate with rollback.
            ScopedTimer timer_("volume transition: local improvement");
            const double tau = cfg.maxVolumeRatio;
            std::vector<double> vol0;
            VrAbove s0 = vrAbove(mesh, cellIsBl, cfg, vol0, false);
            if (!s0.ok) // NaN volume: the counts of the sorted distributions
            {
                const pmv::Stats st = volumeTransition(mesh, cellIsBl, cfg, &vol0);
                s0.eps = st.eps, s0.all = st.faceAll.above;
                for (int k = 0; k < 3; ++k) s0.kind[k] = st.face[k].above;
            }
            // a point is fixed when one of its faces is a boundary face or touches a prism cell: per point over its
            // faces (the tracker's point -> faces lists), each point writes only its own entry
            std::vector<char> movable(mesh.pts.size(), 1);
            {
                const QualityTracker& T = *live();
                const int nPm = int(mesh.pts.size()), nIm = mesh.nInternal();
                ParScope ps(nPm, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nPm, 50000)) schedule(static)
                for (int v = 0; v < nPm; ++v)
                    for (int64_t i = T.pfStart[v]; i < T.pfStart[v + 1]; ++i)
                    {
                        const int f = T.pfList[i];
                        if (f >= nIm || cellIsBl[mesh.owner[f]] || cellIsBl[mesh.neigh[f]]) { movable[v] = 0; break; }
                    }
            }
            const OrthoQuality o0 = orthogonalQuality(*live(), false);
            const Quality qStart = q;
            double oqMin = o0.min;
            pmv::ImproveOptions opt;
            opt.tau = tau, opt.eps = s0.eps, opt.sweeps = cfg.volumeRatioSweeps;
            opt.verify = std::getenv("PM_VERIFY") != nullptr; // self-check of the incremental volumes (tests only)
            opt.threads = ompThreads(); // parallel blocks of the sweep scans (same result for any count)
            pmv::VolTopo vtopo; // the tracker's cell -> faces (ascending) / point -> faces lists (same topology)
            vtopo.cfStart = live()->cfStart.data(), vtopo.cfList = live()->cfList.data(), vtopo.pfStart = live()->pfStart.data(),
            vtopo.pfList = live()->pfList.data();
            // quality gate: no cell may go beyond the polish limits (optimizeMargin x limit) or, where the mesh is already
            // worse than that, beyond its current worst value; orthogonal quality and face tets as in the polish stage
            const double gateNonOrtho = std::max(qStart.nonOrthMax, cfg.optimizeMargin * cfg.maxNonOrtho) * (1 + 1e-12),
                         gateSkew = std::max(qStart.skewMax, cfg.optimizeMargin * cfg.maxSkewness) * (1 + 1e-12);
            // strictLimits refuses cells beyond the user's limits; the gate refuses cells beyond (gateNonOrtho, gateSkew).
            // Not above the user's limits: every cell strictLimits would refuse is refused anyway (same 'worse' flags)
            // (v33.10) Above them the answer is taken per candidate sweep (below): the cells strictLimits would add to 'worse'
            // are counted read-only; none in any sweep -> the same decisions, sweep by sweep, as with strictLimits
            const bool vrStrictCould = B.active && !(gateNonOrtho <= cfg.maxNonOrtho && gateSkew <= cfg.maxSkewness);
            int nKept = 0;
            Quality qtWork; // the gate's quality check of every candidate sweep (arrays reused)
            // layerJunctionThinning: a cell inside the user's limits at the start of the stage must stay inside them (the
            // gate above tolerates everything up to the current worst value, which lets cells cross the limits)
            // (always, not only with layerJunctionThinning: with one invalid cell in the mesh the gate's limit is 90 deg, and the
            // sweeps, no longer refused as a whole, took cells beyond the limits: Tur 12 93 -> 208)
            const bool strictLimits = true;
            Quality qtUser;
            // cells that fail the gate already before the first sweep (invalid ones: the gate's limits cover the others) are
            // no reason to refuse a sweep: before, one such cell in the mesh refused them all
            checkQuality(*live(), gateNonOrtho, gateSkew, qtWork);
            const std::vector<char> bad0 = qtWork.bad;
            const long inv0 = long(qtWork.negVol) + qtWork.negPyr;
            // faceTetGate strict: the faces with a poor decomposition tet of the last kept state (tracker flags); a sweep
            // that flags another face is refused and the points of the cells of the new faces are frozen
            std::vector<char> ftRef;
            if (cfg.faceTetGateStrict)
            {
                checkQuality(*live(), gateNonOrtho, gateSkew, qtWork); // synchronises the tracker (points unchanged)
                ftRef.resize(mesh.faces.size());
                for (size_t f = 0; f < ftRef.size(); ++f) ftRef[f] = (live()->ff[f] & QualityTracker::FTET) != 0;
            }
            // same-region SC of one cell: the max over its internal faces in ascending order (the tracker's cell -> faces
            // lists are ascending), the sequence of max operations a loop over all faces applies to the cell
            auto coreScOf = [&](const std::vector<double>& vol, int c) {
                const QualityTracker& T = *live();
                double sc = 0.0;
                for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                {
                    const int f = T.cfList[i];
                    if (f >= mesh.nInternal()) continue;
                    const int o = mesh.owner[f], nb = mesh.neigh[f];
                    if (cellIsBl[o] || cellIsBl[nb]) continue;
                    sc = std::max(sc, pmv::guardedRatio(vol[o], vol[nb], s0.eps));
                }
                return sc;
            };
            ScopedTimer tSweeps("volume transition: sweeps");
            const pmv::ImproveResult ir = pmv::improveVolumeTransition(
                mesh.pts, mesh.faces, mesh.owner, mesh.neigh, mesh.nCells, cellIsBl, movable, opt, [&](const std::vector<Vec3>&, std::vector<int>& freeze) {
                    checkQuality(*live(), gateNonOrtho, gateSkew, qtWork); // synchronises the tracker
                    const Quality& qt = qtWork;
                    if (strictLimits) checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness, qtUser);
                    // per-cell orthogonal quality of the tracker (the values of orthogonalQuality().cell); the full
                    // summary (minimum) only for a kept sweep
                    const std::vector<double>& oc = live()->orthoCells();
                    // (below the present minimum for a negative one too: times (1 - 1e-9) lay above it, and the worst cell
                    // of the mesh, moved or not, then refused every sweep)
                    const double oqMin0 = std::min(o0.min, 0.2), oqFloor = oqMin0 - 1e-9 * std::abs(oqMin0);
                    // cells that became worse than the limits: their points are frozen (local rollback)
                    const int nCl = mesh.nCells;
                    std::vector<char> worse(nCl, 0);
                    // tolerant (v28): up to +25 % + 20 faces against the start of the stage; faceTetGate strict: no new face
                    // with a poor decomposition tet against the last kept state (per face, see ftRef)
                    // (only the points of the new faces are frozen: freezing whole cells stops the improvement early)
                    long nNewTet = 0;
                    std::vector<int> newTetFaces;
                    if (cfg.faceTetGateStrict)
                        for (size_t f = 0; f < ftRef.size(); ++f)
                            if ((live()->ff[f] & QualityTracker::FTET) && !ftRef[f]) ++nNewTet, newTetFaces.push_back(int(f));
                    const bool tets = cfg.faceTetGateStrict ? nNewTet > 0 : qt.nFaceTet > qStart.nFaceTet + qStart.nFaceTet / 4 + 20;
                    long nWorse = nNewTet; // integer count: the same in any order
                    {
                        ParScope psW(nCl, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nCl, 50000)) schedule(static) reduction(+ : nWorse)
                        for (int c = 0; c < nCl; ++c)
                        {
                            if ((qt.bad[c] && !bad0[c]) || oc[c] < oqFloor || (strictLimits && qtUser.bad[c] && !qStart.bad[c])) worse[c] = 1, ++nWorse;
                            if (tets && !cfg.faceTetGateStrict && qt.tet[c] && !q.tet[c]) worse[c] = 1, ++nWorse;
                        }
                    }
                    // [AUTO-BL] (v33.10) would strictLimits refuse a cell this gate lets pass?  Such a cell is inside the gate's
                    // limits (not in qt.bad: valid, no pyramid flag) and beyond the user's: one of its faces is beyond the user's
                    // non-orthogonality / skewness limit (the flags checkQuality gives with the user's limits; tracker
                    // values, read only).  Counted until the first hit: from there on a strict pass may differ.
                    if (vrStrictCould && !strictLimits && !vrStrictMatters)
                    {
                        const QualityTracker& T = *live();
                        const int nFl = int(mesh.faces.size()), nIl = mesh.nInternal();
                        long nStrict = 0; // integer count: the same in any order
                        ParScope psS(nFl, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nFl, 50000)) schedule(static) reduction(+ : nStrict)
                        for (int f = 0; f < nFl; ++f)
                        {
                            if (!((f < nIl && T.ang[f] > cfg.maxNonOrtho) || T.skew[f] > cfg.maxSkewness)) continue;
                            const int o = mesh.owner[f], nb = f < nIl ? mesh.neigh[f] : -1;
                            if (!worse[o] && !qStart.bad[o]) ++nStrict;
                            if (nb >= 0 && !worse[nb] && !qStart.bad[nb]) ++nStrict;
                        }
                        if (nStrict > 0) vrStrictMatters = true;
                        if (std::getenv("PM_VERIFY")) // self-check (tests only): the cells strictLimits adds, from its own check
                        {
                            checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness, qtUser);
                            long nRef = 0;
                            for (int c = 0; c < nCl; ++c) nRef += qtUser.bad[c] && !qStart.bad[c] && !worse[c];
                            checkQuality(*live(), gateNonOrtho, gateSkew, qtWork); // the gate's flags again (a function of the limits)
                            if ((nRef > 0) != (nStrict > 0))
                                throw std::runtime_error("PM_VERIFY: the read-only count of the strict volume-transition gate differs from its check");
                        }
                    }
                    if (!nWorse && !tets && long(qt.negVol) + qt.negPyr <= inv0 && qt.openMax < 1e-9)
                    {
                        q = qt, oqMin = orthogonalQuality(*live(), false).min, nKept++;
                        for (size_t f = 0; f < ftRef.size(); ++f) ftRef[f] = (live()->ff[f] & QualityTracker::FTET) != 0;
                        return true;
                    }
                    if (std::getenv("PM_FFDIAG"))
                    {
                        long nB = 0, nO = 0, nS = 0;
                        for (int c = 0; c < nCl; ++c)
                            nB += qt.bad[c] && !bad0[c], nO += oc[c] < oqFloor, nS += strictLimits && qtUser.bad[c] && !qStart.bad[c];
                        std::printf("    [FFDIAG] volratio ret: sinir=%ld orto=%ld kati=%ld yuz_tet=%d (izin %d) gecersiz=%ld (once %ld) acik=%.2g\n", nB, nO, nS,
                                    qt.nFaceTet, qStart.nFaceTet + qStart.nFaceTet / 4 + 20, long(qt.negVol) + qt.negPyr, inv0, qt.openMax);
                    }
                    // the points of the faces of these cells, in face order: the faces of the worse cells (tracker's cell ->
                    // faces lists), ascending and each once - the faces a loop over all faces would visit, in its order
                    std::vector<int> wf;
                    {
                        const int nTc = ompThreadsFor(nCl, 50000);
                        std::vector<std::vector<int>> part(std::max(1, nTc));
                        ParScope ps(nCl, 50000);
                        forBlocks(nCl, nTc, [&](int t, long c0, long c1) {
                            for (long c = c0; c < c1; ++c)
                                if (worse[c])
                                    for (int i = vtopo.cfStart[c]; i < vtopo.cfStart[c + 1]; ++i) part[t].push_back(vtopo.cfList[i]);
                        });
                        for (auto& v : part) wf.insert(wf.end(), v.begin(), v.end());
                    }
                    std::sort(wf.begin(), wf.end());
                    wf.erase(std::unique(wf.begin(), wf.end()), wf.end());
                    for (int f : wf)
                        for (int v : mesh.faces[f]) freeze.push_back(v);
                    for (int f : newTetFaces) // faceTetGate strict (ascending face order, after the cells' faces)
                        for (int v : mesh.faces[f]) freeze.push_back(v);
                    return false;
                },
                &vtopo, &vol0);
            tSweeps.done();
            if (nKept) q = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness); // against the user's limits again
            std::vector<double> vol1 = ir.volAfter; // = the volumes volumeTransition() gives for the result
            VrAbove s1 = vrAbove(mesh, cellIsBl, cfg, vol1, true);
            if (std::getenv("PM_VERIFY")) // self-check: volumes and counts as volumeTransition()
            {
                std::vector<double> vf;
                const pmv::Stats st = volumeTransition(mesh, cellIsBl, cfg, &vf);
                if (vf.size() != vol1.size() || (!vf.empty() && std::memcmp(vf.data(), vol1.data(), vf.size() * sizeof(double)) != 0) ||
                    (s1.ok && (st.faceAll.above != s1.all || st.face[1].above != s1.kind[1] || st.face[2].above != s1.kind[2] ||
                               std::memcmp(&st.eps, &s1.eps, sizeof(double)) != 0)))
                    throw std::runtime_error("PM_VERIFY: volume transition counts of the local improvement differ from volumeTransition()");
                std::vector<double> v0;
                const VrAbove r0 = vrAbove(mesh, cellIsBl, cfg, v0, false);
                if (std::memcmp(v0.data(), vol1.data(), v0.size() * sizeof(double)) != 0 || r0.all != s1.all)
                    throw std::runtime_error("PM_VERIFY: incremental volumes of the local improvement differ from a full computation");
            }
            if (!s1.ok)
            {
                const pmv::Stats st = volumeTransition(mesh, cellIsBl, cfg, &vol1);
                s1.all = st.faceAll.above;
                for (int k = 0; k < 3; ++k) s1.kind[k] = st.face[k].above;
            }
            std::vector<double> a, b;
            for (int c : ir.cells) a.push_back(coreScOf(vol0, c)), b.push_back(coreScOf(vol1, c));
            std::sort(a.begin(), a.end()), std::sort(b.begin(), b.end());
            // candidates that remain: without any movable point (all points on the boundary or shared with prism cells) / other.
            // A face that marks a cell is a face of a remaining candidate: the faces of these cells are enough.
            long remFixed = 0, remOther = 0;
            {
                const std::vector<int> rem = pmv::smallSideCandidates(vol1, mesh.owner, mesh.neigh, cellIsBl, s0.eps, tau, nullptr, vtopo.cfStart,
                                                                      vtopo.cfList, ompThreadsFor(mesh.nCells, 20000));
                std::vector<char> isRem(mesh.nCells, 0), can(mesh.nCells, 0);
                for (int c : rem) isRem[c] = 1;
                for (int c : rem)
                    for (int i = vtopo.cfStart[c]; i < vtopo.cfStart[c + 1]; ++i)
                    {
                        const int f = vtopo.cfList[i];
                        if (f >= mesh.nInternal()) continue;
                        const int o = mesh.owner[f], nb = mesh.neigh[f];
                        if (cellIsBl[o] || cellIsBl[nb]) continue;
                        const bool os = isRem[o] && pmv::innerGate(vol1[o], vol1[nb], tau), ns = isRem[nb] && pmv::innerGate(vol1[nb], vol1[o], tau);
                        if (!os && !ns) continue;
                        for (int v : mesh.faces[f])
                            if (movable[v]) can[os ? o : nb] = 1;
                    }
                for (int c : rem) (can[c] ? remOther : remFixed)++;
            }
            std::printf("[VOLRATIO] iyilestirme tau=%.9g yontem=yuz-kaydirma(nokta-tasima) tur_kabul=%d tur_geri_alinan=%d tasinan_nokta=%ld dondurulan_nokta=%ld aday_once=%ld "
                        "aday_sonra=%ld | core-core tau_ustu_yuz %ld -> %ld, asim_toplami %.6g -> %.6g, SC_max %.6g -> %.6g | V_toplam %.12g -> %.12g | "
                        "son_ret=\"%s\"\n", tau, ir.sweepsKept, ir.sweepsRolledBack, ir.pointsMoved, ir.pointsFrozen, ir.candidatesBefore, ir.candidatesAfter,
                        ir.facesAboveBefore, ir.facesAboveAfter, ir.excessBefore, ir.excessAfter, ir.scMaxBefore, ir.scMaxAfter, ir.vTotBefore, ir.vTotAfter,
                        ir.lastReject.c_str());
            std::printf("[VOLRATIO] iyilestirme islenen_hucre=%zu SC(core komsu) once p50=%.4f p90=%.4f max=%.4f -> sonra p50=%.4f p90=%.4f max=%.4f | "
                        "kalan_aday=%ld (hareketli noktasi yok: %ld [sinirda / prizma komsusu], diger: %ld [kalite kapisi, adim siniri, tur sayisi])\n",
                        ir.cells.size(), pmv::percentileSorted(a, 50), pmv::percentileSorted(a, 90), a.empty() ? 0.0 : a.back(), pmv::percentileSorted(b, 50),
                        pmv::percentileSorted(b, 90), b.empty() ? 0.0 : b.back(), ir.candidatesAfter, remFixed, remOther);
            std::printf("[VOLRATIO] iyilestirme kalite once/sonra: sinir_alti_hucre %d -> %d, non-ortho max %.2f -> %.2f, skewness max %.3f -> %.3f, "
                        "orthogonal quality min %.4f -> %.4f, tum yuzlerde tau_ustu %ld -> %ld (BL-core %ld -> %ld, BL-BL %ld -> %ld: islenmez, yalniz raporlanir)\n",
                        qStart.nBadCells, q.nBadCells, qStart.nonOrthMax, q.nonOrthMax, qStart.skewMax, q.skewMax, o0.min, oqMin, s0.all,
                        s1.all, s0.kind[1], s1.kind[1], s0.kind[2], s1.kind[2]);
            char jb[768];
            std::snprintf(jb, sizeof jb, "{\"tau\": %.17g, \"yontem\": \"yuz-kaydirma (nokta tasima), topoloji degismez\", \"tur_kabul\": %d, "
                                         "\"tur_geri_alinan\": %d, \"tasinan_nokta\": %ld, \"aday_once\": %ld, \"aday_sonra\": %ld, "
                                         "\"core_core_tau_ustu_yuz\": [%ld, %ld], \"SC_max_core\": [%.17g, %.17g], \"V_toplam\": [%.17g, %.17g], "
                                         "\"kalan_hareketsiz\": %ld, \"kalan_diger\": %ld}",
                          tau, ir.sweepsKept, ir.sweepsRolledBack, ir.pointsMoved, ir.candidatesBefore, ir.candidatesAfter, ir.facesAboveBefore,
                          ir.facesAboveAfter, ir.scMaxBefore, ir.scMaxAfter, ir.vTotBefore, ir.vTotAfter, remFixed, remOther);
            run.extra.push_back({"hacim_gecisi_iyilestirme", jb});
        }
        // faceTetGate repair (v29): the faces with a poor decomposition tet the volume-transition improvement added (its
        // gate tolerates +25 % + 20) are taken back by the local face-tet pass (local rollback; it also keeps the volume
        // ratio of every face below max(before, maxVolumeRatio) and the orthogonal quality)
        if (cfg.faceTetGateRepair && cfg.optimizeSweeps > 0 && cfg.faceTetPolish && q.nFaceTet > nFaceTetBeforeVr)
        {
            std::printf("    face-tet repair after the volume-transition improvement (faceTetGate repair): faces with a poor decomposition tet %d -> %d\n",
                        nFaceTetBeforeVr, q.nFaceTet);
            localFaceTetPolish();
        }
        ffDiag(mesh, "smooth+volratio", cfg); orderDiag("smooth+volratio");
        if (B.active) tetDiag(mesh, "PLANAR-oncesi", cfg, &J.cellLayer, &J.cellColumn, nullptr);
        ofStage(mesh, "POLYQUALITY");
        stages.end("POLYQUALITY", "sinir_alti_hucre=" + std::to_string(q.nBadCells));
        // ------------------------------------------------- planarInf faces (after everything that moves points)
        PlanarInfo planarInf;
        if (cfg.planarFaces)
        {
            perMirror("before PLANAR");
            stages.begin("PLANAR");
            pmif::stageDumpCfg(mesh, cfg, "6_prePlanar"); // A0/A1 test hook
            if (!links.empty()) QS.reset(); // matchPeriodicFaces reorders the faces of periodic patches: a new tracker is needed
            matchPeriodicFaces(mesh, links); // the pairs are needed to cut both sides identically
            std::vector<char> pFixed; // layer structure: never moved by the planarity step (project decision)
            std::vector<int> pLayer, pColumn;
            if (B.active) pFixed = J.fixedPts, pLayer = J.cellLayer, pColumn = J.cellColumn;
            else if (legacyLayers && mesh.nCells > nBaseCells && cfg.nLayers > 0)
            {
                pFixed.assign(mesh.pts.size(), 0), pLayer.assign(mesh.nCells, 0), pColumn.assign(mesh.nCells, -1);
                for (int c = nBaseCells; c < mesh.nCells; ++c) pLayer[c] = 1 + (c - nBaseCells) % cfg.nLayers, pColumn[c] = (c - nBaseCells) / cfg.nLayers;
                for (int f = 0; f < int(mesh.faces.size()); ++f)
                    if (pLayer[mesh.owner[f]] || (f < mesh.nInternal() && pLayer[mesh.neigh[f]]))
                        for (int v : mesh.faces[f]) pFixed[v] = 1;
            }
            planarFaces(mesh, links, cfg, cfg.facePlanarTol, cfg.optimizeSweeps > 0 ? cfg.planarSweeps : 0, cfg.planarSplit, cfg.planarMinPieceArea, !cfg.planarStrict,
                        pFixed, pLayer.empty() ? nullptr : &pLayer, pLayer.empty() ? nullptr : &pColumn, q, planarInf, &QS);
            planarReport(planarInf);
            ffDiag(mesh, "PLANAR", cfg); orderDiag("PLANAR");
            tetDiag(mesh, "PLANAR", cfg, pLayer.empty() ? nullptr : &pLayer, pLayer.empty() ? nullptr : &pColumn, &planarInf.pieceKey);
            ofStage(mesh, "PLANAR");
            stages.end("PLANAR", "ustu_once=" + std::to_string(planarInf.above0) + " ustu_sonra=" + std::to_string(planarInf.above1) +
                                     " eklenen_yuz=" + std::to_string(planarInf.addedFaces));
        }
        else stages.skip("PLANAR", "kapali");
        QS.reset(); // the incremental check of POLYQUALITY / PLANAR is not needed any more
        // v32.1: the automatic repairs between PLANAR and CHECK are a stage of their own, so the GUI shows them running
        // (log and record only; the mesh is not changed by this)
        if (B.active) stages.begin("AUTOREPAIR");
        else stages.skip("AUTOREPAIR", "katman_yok");
        bool arRan = false, arKept = false;
        // [AUTO-BL] the mesh would fail (invalid faces or cells beyond the limits): local repair around the failing faces
        // (only then: a mesh that meets the limits is not touched)
        // (a layer step turned over by the optimisers also makes the final check fail: the repair lifts it back first)
        bool planarStale = false;
        if (B.active && cfg.optimizeSweeps > 0 && (!q.valid() || q.nBadCells > 0 || blOrderBroken(J, mesh) > 0))
        {
            std::vector<int> cellMap;
            const AutoRepairInfo ar = autoBlLocalRepair(mesh, &J, cfg, q, &cellMap);
            if (!cellMap.empty()) // cells were merged: the cell data of this function follow (only core cells merge)
            {
                std::vector<char> k(size_t(mesh.nCells), 0);
                for (size_t c = 0; c < cellMap.size(); ++c) k[cellMap[c]] = cellIsBl[c];
                cellIsBl.swap(k);
                capTopoRenumber(capTopo, cellMap);
                if (capTopo.active) capTopo.cellLayer.resize(size_t(mesh.nCells)), capTopo.cellColumn.resize(size_t(mesh.nCells));
            }
            arRan = ar.ran, arKept = ar.kept;
            if (ar.ran) g_autoBl.localRuns++, g_autoBl.localKept += ar.kept, g_autoBl.localPoints += ar.kept ? ar.pointsMoved : 0;
            if (ar.kept) g_autoBl.orderColumns += ar.lifted, planarStale = true;
        }
        if (B.active && std::getenv("PM_BAD_DIAG")) // failing faces of the final mesh with their cells (diagnostics only)
        {
            const int nF = int(mesh.faces.size()), nI = mesh.nInternal();
            std::vector<int> nfc(mesh.nCells, 0), nwc(mesh.nCells, 0);
            for (int f = 0; f < nF; ++f)
            {
                nfc[mesh.owner[f]]++;
                if (f < nI) nfc[mesh.neigh[f]]++;
                else nwc[mesh.owner[f]]++;
            }
            for (int f = 0; f < nF && f < int(q.badFace.size()); ++f)
            {
                if (!q.badFace[f]) continue;
                const int o = mesh.owner[f], nb = f < nI ? mesh.neigh[f] : -1;
                Vec3 C, S2;
                faceGeom(mesh.pts, mesh.faces[f], C, S2);
                std::printf("[BADF] f %d bad %d at %.2f %.2f %.2f nv %zu area %.3g", f, int(q.badFace[f]), C.x, C.y, C.z, mesh.faces[f].size(), mag(S2));
                for (int c : {o, nb})
                {
                    if (c < 0) continue;
                    std::printf(" | c %d L %d nf %d nw %d", c, J.cellLayer[c], nfc[c], nwc[c]);
                    if (J.cellLayer[c] > 0)
                    {
                        const int nd = J.stacks[J.cellColumn[c]].node;
                        if (nd >= 0 && B.res.colOf[nd] >= 0)
                        {
                            const bl::Column& cl = B.res.col[B.res.colOf[nd]];
                            std::printf(" col n %d ek %d q %.2f T/Lb %.2f %s", cl.n, cl.edgeKind, cl.q, cl.total() / std::max(1e-300, cl.base.Lb), bl::reasonText(cl.reasons).c_str());
                        }
                    }
                }
                std::printf("\n");
            }
        }
        // v33.1 (WP4): the topology rules of the final CHECK (cells with fewer than 4 faces, duplicate faces, boundary edge faults)
        // enter the repair scores below.  Before, [TOPOCHECK] ran after the AUTO-SURF / AUTO-BL decisions: a mesh whose only
        // defect was a duplicate face scored 0 and no automatic repair was tried.  Zero for every valid mesh (score unchanged);
        // the result is handed to the final report (the mesh topology does not change afterwards, except when pass 1 is restored).
        ptc::BoundaryTopo topoPre;
        bool topoPreValid = false;
        long topoPen = 0; // defects counted in the score: cells with fewer than 4 faces + [TOPOCHECK] defects
        std::string topoNote;
        if (B.active)
        {
            topoPre = ptc::boundaryTopo(int(mesh.faces.size()), mesh.nInternal(), int(mesh.pts.size()), mesh.nCells, mesh.owner.data(), mesh.neigh.data(),
                                        [&](int f) { return mesh.faces[f]; }, ompThreadsFor(long(mesh.faces.size()), 4000));
            topoPreValid = true;
            topoPen = q.nFewFaces + topoPre.defects();
            // test hook, read only together with PM_TEST_HOOKS=1 (never in production): PM_TOPO_FORCE=n counts n more topology
            // defects in the repair score (exercises the score / log / restore path without an invalid mesh)
            if (const char* fT = std::getenv("PM_TEST_HOOKS") ? std::getenv("PM_TOPO_FORCE") : nullptr) topoPen += std::max(0, std::atoi(fT));
            if (topoPen) topoNote = ", cells with fewer than 4 faces " + std::to_string(q.nFewFaces) + ", topology defects " + std::to_string(topoPen - q.nFewFaces);
        }
        if (cfg.layerJunctionThinning && B.active) // feedback: columns of the failing cells -> thinner columns, next pass
        {
            const auto& X = B.sm.s.x;
            const int nF = int(mesh.faces.size()), nI = mesh.nInternal();
            std::vector<char> mark(mesh.nCells, 0);
            int nBadF = 0;
            for (int f = 0; f < nF && f < int(q.badFace.size()); ++f)
                if (q.badFace[f])
                {
                    ++nBadF;
                    mark[mesh.owner[f]] = 1;
                    if (f < nI) mark[mesh.neigh[f]] = 1;
                }
            for (int c = 0; c < mesh.nCells && c < int(q.bad.size()); ++c) mark[c] |= q.bad[c];
            std::vector<char> seed(X.size(), 0);
            long nNoNode = 0;
            auto addColumn = [&](int c) {
                const int st = J.cellColumn[c];
                const int nd = st >= 0 ? J.stacks[st].node : -1;
                if (nd < 0 || nd >= int(X.size()) || B.res.colOf[nd] < 0) { ++nNoNode; return; }
                seed[nd] = 1;
            };
            for (int c = 0; c < mesh.nCells; ++c)
                if (mark[c] && J.cellLayer[c] > 0) addColumn(c);
            for (int f = 0; f < nI; ++f) // failing core cells at the BL top: the columns below them
            {
                const int o = mesh.owner[f], n = mesh.neigh[f];
                if (mark[o] && J.cellLayer[o] == 0 && J.cellLayer[n] > 0) addColumn(n);
                if (mark[n] && J.cellLayer[n] == 0 && J.cellLayer[o] > 0) addColumn(o);
            }
            long nSeed = 0;
            for (char x : seed) nSeed += x;
            g_jt.seedsPerPass.push_back(nSeed), g_jt.badFacesPerPass.push_back(nBadF);
            if (std::getenv("PM_JT_DIAG"))
                for (int f = 0; f < nF && f < int(q.badFace.size()); ++f)
                {
                    if (!q.badFace[f]) continue;
                    const int o = mesh.owner[f], nb = f < nI ? mesh.neigh[f] : -1;
                    const int lo = J.cellLayer[o], ln = nb >= 0 ? J.cellLayer[nb] : -1;
                    const char* kind = nb < 0 ? "boundary" : (lo == 0 && ln == 0) ? "core-core" : (lo == 0 || ln == 0) ? "interface"
                                       : J.cellColumn[o] == J.cellColumn[nb] ? "cap" : "side";
                    Vec3 C, S2;
                    faceGeom(mesh.pts, mesh.faces[f], C, S2);
                    std::printf("[JT] diag face %d %s bad=%d at %.2f %.2f %.2f layers %d/%d", f, kind, int(q.badFace[f]), C.x, C.y, C.z, lo, ln);
                    for (int c : {o, nb})
                        if (c >= 0 && J.cellLayer[c] > 0)
                        {
                            const int nd = J.stacks[J.cellColumn[c]].node;
                            if (nd < 0 || B.res.colOf[nd] < 0) continue;
                            const bl::Column& cl = B.res.col[B.res.colOf[nd]];
                            std::printf(" | node %d kind %d q %.2f n %d T/Lb %.3f %s", nd, cl.edgeKind, cl.q, cl.n, cl.total() / std::max(1e-300, cl.base.Lb),
                                        bl::reasonText(cl.reasons).c_str());
                        }
                    std::printf("\n");
                }
            std::printf("[JT] layerJunctionThinning pass %d: faces beyond the limits %d, cells below the limits %d, invalid faces %d; columns of "
                        "failing layer / BL-top cells %ld (no wall node %ld)\n", g_jt.pass, nBadF, q.nBadCells, q.negVol + q.negPyr, nSeed, nNoNode);
            // score of the pass (invalid faces first); the best pass is replayed at the end if a later one was worse
            const long score = 1000L * (q.negVol + q.negPyr + topoPen) + nBadF;
            g_jt.scorePerPass.push_back(score);
            if (!g_jt.replay && (g_jt.bestPass < 0 || score < g_jt.bestScore))
                g_jt.bestScore = score, g_jt.bestPass = g_jt.pass, g_jt.bestFactor = g_jt.factor, g_jt.bestPos = g_jt.pos;
            if (!g_jt.replay && score > 0 && nSeed > 0 && g_jt.pass < cfg.jtPasses)
            {
                // ring distance over the BL triangles from the seeds; factor t(k) = F + (1 - F) k / (R + 1) (k = 0: F)
                std::vector<std::vector<int>> adj(X.size());
                for (size_t t = 0; t < B.sm.s.tri.size(); ++t)
                {
                    if (!B.sm.s.triBL[t]) continue;
                    const auto& tr = B.sm.s.tri[t];
                    for (int e = 0; e < 3; ++e) adj[tr[e]].push_back(tr[(e + 1) % 3]), adj[tr[(e + 1) % 3]].push_back(tr[e]);
                }
                // seeds the validity rounds already squeezed below 35 % of what this pass allowed them (or terminated) end
                // the layers (factor 0, ramped over the rings); the other seeds get the factor F, ramped over the rings
                std::vector<double> t(X.size(), 1.0);
                long nTerm = 0, nSharp = 0;
                // a seed whose column was ended at a sharp edge (several normal groups beyond the termination angle): its
                // wall polygon is a transition stack (layers at its corners, none at its node) wrapped by the core cell
                // around the edge; its first ring ends too, so that the transition moves one ring away from the edge
                for (size_t v = 0; v < X.size(); ++v)
                {
                    if (seed[v] != 1) continue;
                    const bl::Column& c = B.res.col[B.res.colOf[v]];
                    if (c.n != 0 || !(c.reasons & bl::R_SharpEdge)) continue;
                    ++nSharp;
                    for (int w : adj[v])
                        if (B.res.colOf[w] >= 0 && !seed[w]) seed[w] = 2;
                }
                for (int cls = 0; cls < 2; ++cls)
                {
                    std::vector<int> ring(X.size(), -1), front;
                    for (size_t v = 0; v < X.size(); ++v)
                    {
                        if (!seed[v]) continue;
                        const bl::Column& c = B.res.col[B.res.colOf[v]];
                        const double fUsed = v < g_jt.factor.size() ? g_jt.factor[v] : 1.0;
                        const bool squeezed = seed[v] == 2 || c.n == 0 || c.total() < 0.35 * fUsed * c.totalReq();
                        if (squeezed == (cls == 0)) ring[v] = 0, front.push_back(int(v)), nTerm += cls == 0;
                    }
                    for (int k = 1; k <= cfg.jtRings && !front.empty(); ++k)
                    {
                        std::vector<int> next;
                        for (int v : front)
                            for (int w : adj[v])
                                if (ring[w] < 0 && B.res.colOf[w] >= 0) ring[w] = k, next.push_back(w);
                        front.swap(next);
                    }
                    for (size_t v = 0; v < X.size(); ++v)
                    {
                        if (ring[v] < 0) continue;
                        const double F = cls == 0 ? 0.0 : cfg.jtFactor;
                        const double tv = F + (1.0 - F) * double(ring[v]) / double(cfg.jtRings + 1);
                        t[v] = std::min(t[v], tv);
                    }
                }
                if (g_jt.factor.size() != X.size()) g_jt.factor.assign(X.size(), 1.0);
                g_jt.pos = X;
                long nSet = 0;
                for (size_t v = 0; v < X.size(); ++v)
                {
                    if (t[v] >= 1.0) continue;
                    g_jt.factor[v] = t[v] <= 0.0 ? 0.0 : std::max(0.05, g_jt.factor[v] * t[v]);
                    ++nSet;
                }
                std::printf("[JT] pass %d -> %d: %ld seed columns (%ld squeezed below 35 %% of their allowance or terminated: layers end there, "
                            "%ld of them ended at a sharp edge: their first ring ends too; the others x %g), %ld columns get a factor ramped over %d "
                            "rings; the mesh is built again\n", g_jt.pass, g_jt.pass + 1, nSeed, nTerm, nSharp, cfg.jtFactor, nSet, cfg.jtRings);
                ++g_jt.pass;
                throw JtRestart{};
            }
            if (!g_jt.replay && g_jt.bestPass != g_jt.pass)
            {
                std::printf("[JT] pass %d is worse than pass %d (score %ld > %ld, score = 1000 x invalid faces + faces beyond the limits): "
                            "pass %d is built again with its thicknesses\n", g_jt.pass, g_jt.bestPass, score, g_jt.bestScore, g_jt.bestPass);
                g_jt.factor = g_jt.bestFactor, g_jt.pos = g_jt.bestPos, g_jt.replay = true;
                ++g_jt.pass;
                throw JtRestart{};
            }
            // final pass: what the thinning cost in thickness
            long nThin = 0;
            double rMin = 1, rSum = 0;
            for (auto& c : B.res.col)
            {
                if (!(c.reasons & bl::R_Junction)) continue;
                const double req = c.totalReq(), r = req > 0 ? c.total() / req : 1.0;
                ++nThin, rMin = std::min(rMin, r), rSum += r;
            }
            std::printf("[JT] sonuc gecis=%d inceltilen_sutun=%ld kalinlik_orani min=%.3f ort=%.3f | gecis_basina sinir_disi_yuz:", g_jt.pass, nThin,
                        nThin ? rMin : 1.0, nThin ? rSum / nThin : 1.0);
            for (size_t i = 0; i < g_jt.badFacesPerPass.size(); ++i) std::printf(" %d", g_jt.badFacesPerPass[i]);
            std::printf(" | tohum_sutun:");
            for (long x : g_jt.seedsPerPass) std::printf(" %ld", x);
            std::printf(" | puan:");
            for (long x : g_jt.scorePerPass) std::printf(" %ld", x);
            std::printf("%s\n", g_jt.replay ? (" | en_iyi_gecis_yeniden=" + std::to_string(g_jt.bestPass)).c_str() : "");
        }
        // [AUTO-SURF] (v32) the mesh fails and the surface has CAD micro features (micro edges / fins, census at REGIONS):
        // the mesh is built again with them collapsed. Judged by the score of the junction-thinning block below; a worse
        // cleaned pass makes the raw surface be built again (once). Then the junction-thinning block works on the kept
        // surface as before. A mesh that passes at once, or a surface without micro features, never gets here.
        if (cfg.surfaceCleanup == 1 && B.active && !g_jt.replay && !g_jt.autoPass && (g_sf.on || g_sf.tried || (g_jt.pass == 1 && g_jt.factor.empty())))
        {
            const long long broken = blOrderBroken(J, mesh);
            long long score = (q.openMax < 1e-9 ? 0LL : 1000000000LL) + 1000000LL * broken + 1000LL * (q.negVol + q.negPyr + topoPen) + q.nBadCells;
            // test hook, read only together with PM_TEST_HOOKS=1: PM_AUTOSURF_FORCE=1 treats the cleaned pass as worse
            const char* forceSf = std::getenv("PM_TEST_HOOKS") ? std::getenv("PM_AUTOSURF_FORCE") : nullptr;
            if (forceSf && std::atoi(forceSf) >= 1 && g_sf.on && !g_sf.judged) score = g_sf.score0 + 1;
            if (!g_sf.on && !g_sf.tried && score > 0 && B.nMicroFeatures > 0)
            {
                g_sf.on = true, g_sf.score0 = score;
                std::printf("[AUTO-SURF] pass %d fails (open cells %s, turned-over layer steps %lld, invalid faces %d, cells beyond the limits %d%s) and the "
                            "surface has %ld CAD micro edge(s) / %ld fin(s)%s at %ld site(s): they are collapsed%s and the mesh is built again\n",
                            g_jt.pass, q.openMax < 1e-9 ? "0" : "yes", broken, q.negVol + q.negPyr, q.nBadCells, topoNote.c_str(), g_sf.nEdges, g_sf.nFins,
                            g_sf.nCaps ? (" / " + std::to_string(g_sf.nCaps) + " cap triangle(s)").c_str() : "", g_sf.nSites,
                            g_sf.nCaps ? " (caps: edge split)" : "");
                ++g_jt.pass;
                throw JtRestart{};
            }
            if (g_sf.on && !g_sf.judged)
            {
                g_sf.judged = true, g_sf.score1 = score;
                const bool worse = score > g_sf.score0;
                std::printf("[AUTO-SURF] pass with the micro features collapsed: score %lld (raw surface: %lld; score = 1e9 x open cells + 1e6 x "
                            "turned-over layer steps + 1000 x invalid faces + cells beyond the limits): %s\n", score, g_sf.score0,
                            worse ? "worse, the raw surface is built again" : "kept");
                if (worse)
                {
                    g_sf.on = false, g_sf.tried = true;
                    ++g_jt.pass;
                    throw JtRestart{};
                }
            }
        }
        // [AUTO-BL] automatic junction thinning (layerJunctionThinning auto, the default): the mesh still fails after the
        // local repair (layer order, invalid faces, cells beyond the limits) -> one more pass with junction thinning (the
        // columns the BL validity rounds squeezed below 'end' x their request end their layers, the volume-transition
        // improvement keeps cells inside the limits); the better pass is kept (v33: the first one is restored from memory if needed).
        // A mesh that passes at once never gets here: its output is unchanged.
        if (B.active && cfg.jtMode == 0 && !g_jt.replay && cfg.optimizeSweeps > 0)
        {
            const long long broken = blOrderBroken(J, mesh);
            long long score = (q.openMax < 1e-9 ? 0LL : 1000000000LL) + 1000000LL * broken + 1000LL * (q.negVol + q.negPyr + topoPen) + q.nBadCells;
            // test hook, read only together with PM_TEST_HOOKS=1 (never in production): PM_AUTOBL_FORCE=2 treats a passing
            // first pass as failing next to the layers (the second pass runs and is kept if not worse... see below);
            // PM_AUTOBL_FORCE=3 also treats the second pass as worse (the first pass is restored); with a level >= 2 the second pass
            // is always built (no 'same mesh' shortcut).  PM_AUTOBL_FORCE=1 (v33): like 2, but the shortcut applies when its
            // conditions hold (output as with 3: pass 1)
            const char* force = std::getenv("PM_TEST_HOOKS") ? std::getenv("PM_AUTOBL_FORCE") : nullptr;
            const int forceLevel = force ? std::atoi(force) : 0;
            if (forceLevel >= 1 && !g_jt.autoPass && score == 0) score = 1;
            if (forceLevel >= 2 && g_jt.autoPass) score = forceLevel >= 3 ? g_jt.autoScore1 + 1 : 0;
            // the second pass can only help where the layers are: failing cells that are layer cells or touch one
            long long nearBl = 0;
            if (!g_jt.autoPass && score > 0)
            {
                std::vector<char> nb(mesh.nCells, 0);
                // v33.1: the cells of duplicate faces count as failing cells (they carry a topology defect the quality flags do not see)
                std::vector<char> badC;
                if (!topoPre.dupFaces.empty())
                {
                    badC = q.bad;
                    badC.resize(mesh.nCells, 0);
                    for (int f : topoPre.dupFaces) badC[mesh.owner[f]] = 1, f < mesh.nInternal() ? void(badC[mesh.neigh[f]] = 1) : void();
                }
                const std::vector<char>& qb = topoPre.dupFaces.empty() ? q.bad : badC;
                for (int c = 0; c < mesh.nCells && c < int(qb.size()); ++c) nb[c] = qb[c] && J.cellLayer[c] > 0;
                for (int f = 0; f < mesh.nInternal(); ++f)
                {
                    const int o = mesh.owner[f], n = mesh.neigh[f];
                    if (qb[o] && J.cellLayer[n] > 0) nb[o] = 1;
                    if (qb[n] && J.cellLayer[o] > 0) nb[n] = 1;
                }
                for (char x : nb) nearBl += x;
                nearBl += broken;
                if (forceLevel >= 1 || (std::getenv("PM_TEST_HOOKS") && std::getenv("PM_TOPO_FORCE"))) nearBl = std::max(nearBl, 1LL);
                if (!nearBl)
                    std::printf("[AUTO-BL] pass %d fails, but none of its failing cells is a layer cell or touches one: no junction-thinning pass\n", g_jt.pass);
                else if (mesh.nCells > 5000000)
                {
                    std::printf("[AUTO-BL] pass %d fails next to the layers, but a second pass of %d cells is not built automatically (more than 5 million "
                                "cells): set 'layerJunctionThinning on' to build it with junction thinning\n", g_jt.pass, mesh.nCells);
                    nearBl = 0;
                }
            }
            // v33: the junction-thinning pass differs from this one only by squeezeEnd in the BL validity rounds and by
            // strictLimits in the volume-transition gate.  When neither can change anything (no column below 'end' x its
            // request at the round the rule is applied: counted read-only in the BL stage; the gate not above the user's
            // limits, or no volume-transition improvement) it would build this mesh again: equal score, pass 1 kept (it
            // was built a third time before v33).  It is not built: same output, same record.
            // (v33.10) -1 with the count requested: the validity rounds never reached the round the rule is applied at (invalid
            // prisms / inverted sides / intersections in every round, or 'layerConstant': the rule is off there).  The rounds
            // of a pass with squeezeEnd are the same up to that round, so its rule is never applied either: same layers.
            const bool sameLayers = cfg.jtEnd <= 0 || B.res.nSqueezeWouldEnd == 0 || (B.res.nSqueezeWouldEnd < 0 && B.par.squeezeCount > 0);
            if (!g_jt.autoPass && score > 0 && nearBl > 0 && forceLevel < 2 && sameLayers && !vrStrictMatters)
            {
                g_jt.autoScore1 = score;
                std::printf("[AUTO-BL] pass %d fails after the local repair (turned-over layer steps %lld, invalid faces %d, cells beyond the limits %d%s), "
                            "but a junction-thinning pass would build the same mesh (no layer column squeezed below %g x its request by the BL "
                            "validity rounds; %s): not built, pass %d is kept\n", g_jt.pass, broken, q.negVol + q.negPyr, q.nBadCells, topoNote.c_str(), cfg.jtEnd,
                            cfg.maxVolumeRatio > 0 && cfg.volumeRatioSweeps > 0 ? "volume-transition gate within the limits" : "no volume-transition improvement",
                            g_jt.pass);
                g_jt.pass += 2, g_jt.replay = true; // numbered as the rebuild of pass 1 was before v33 (record unchanged)
            }
            else if (!g_jt.autoPass && score > 0 && nearBl > 0)
            {
                g_jt.autoScore1 = score;
                std::printf("[AUTO-BL] pass %d fails after the local repair (turned-over layer steps %lld, invalid faces %d, cells beyond the limits %d%s): "
                            "junction thinning on, the mesh is built again\n", g_jt.pass, broken, q.negVol + q.negPyr, q.nBadCells, topoNote.c_str());
                g_jt.autoPass = true;
                ++g_jt.pass;
                // v33: the first pass is kept (moved, not copied) instead of being built a third time when the second
                // pass is not better
                {
                    auto K = std::make_unique<AutoBlPass1>();
                    for (const std::string& f : preCheckFiles(cfg))
                    {
                        std::string bytes;
                        if (readFileBytes(f, bytes)) K->files.push_back({f, std::move(bytes)});
                    }
                    K->cfg = std::move(cfg), K->B = std::move(B), K->J = std::move(J), K->mesh = std::move(mesh), K->links = std::move(links);
                    K->q = std::move(q), K->planarInf = std::move(planarInf), K->planarStale = planarStale, K->arRan = arRan, K->arKept = arKept;
                    K->cellIsBl = std::move(cellIsBl), K->capTopo = std::move(capTopo), K->capData = std::move(capData);
                    K->capSeeds = std::move(capSeeds), K->cadVol = cadVol, K->boiField = std::move(boiField);
                    K->run = std::move(run), K->stages = std::move(stages), K->autoBl = g_autoBl, K->sf = g_sf, K->feat = g_feat;
                    g_autoBlPass1 = std::move(K);
                }
                throw JtRestart{};
            }
            if (g_jt.autoPass)
            {
                // kept only if strictly better: on a tie the mesh without junction thinning is built again
                const bool better = score < g_jt.autoScore1;
                std::printf("[AUTO-BL] junction-thinning pass: score %lld (pass 1: %lld; score = 1e9 x open cells + 1e6 x turned-over layer steps + 1000 x "
                            "invalid faces + cells beyond the limits): %s\n", score, g_jt.autoScore1, better ? "kept" : "not better, pass 1 is restored (kept in memory, not meshed again)");
                if (!better)
                {
                    g_jt.autoPass = false, g_jt.replay = true;
                    topoPreValid = false; // the kept pass-1 mesh replaces this one: its topology result is not known here
                    ++g_jt.pass; // numbered as the rebuild of pass 1 was before v33 (log and record unchanged)
                    if (!g_autoBlPass1) throw std::logic_error("[AUTO-BL] the first pass was not kept");
                    // v33: the kept first pass replaces this one (what CHECK / WRITE read; the files written before CHECK)
                    AutoBlPass1& K = *g_autoBlPass1;
                    cfg = std::move(K.cfg), B = std::move(K.B), J = std::move(K.J), mesh = std::move(K.mesh), links = std::move(K.links);
                    q = std::move(K.q), planarInf = std::move(K.planarInf), planarStale = K.planarStale, arRan = K.arRan, arKept = K.arKept;
                    cellIsBl = std::move(K.cellIsBl), capTopo = std::move(K.capTopo), capData = std::move(K.capData);
                    capSeeds = std::move(K.capSeeds), cadVol = K.cadVol, boiField = std::move(K.boiField);
                    run = std::move(K.run), stages = std::move(K.stages), g_autoBl = K.autoBl, g_sf = K.sf, g_feat = K.feat;
                    for (const auto& f : K.files)
                    {
                        std::ofstream os(f.first, std::ios::binary | std::ios::trunc);
                        os.write(f.second.data(), std::streamsize(f.second.size()));
                        if (!os) throw std::runtime_error("cannot write " + f.first);
                    }
                    g_autoBlPass1.reset();
                }
                else g_autoBlPass1.reset();
            }
        }
        if (B.active)
        {
            // (v33.8) checkMesh limits: the local repair above fixes invalid faces / limit cells but may add faces with a
            // poor decomposition tet (AeroJET-CC: 4610 -> 4884); a face-tet polish of the final mesh (the 'faceTetPolish
            // on' pass: kept only when no cell gets worse and the count drops)
            if (cfg.checkMeshLimits && cfg.optimizeSweeps > 0 && cfg.faceTetPolish && q.nFaceTet > 0)
            {
                ScopedTimer timer_("face-tet polish (checkMesh)");
                std::vector<Vec3> keep = mesh.pts;
                int nMoved = 0;
                Quality qt = optimizeQuality(mesh, cfg, cfg.optimizeSweeps, &nMoved, true, &q, nullptr, &blProtected, live());
                if (cfg.layerOptimize)
                {
                    std::vector<char> prot2 = blProtected;
                    if (blValidateColumns(J, mesh, prot2) > 0) qt = checkQuality(*live(), cfg.maxNonOrtho, cfg.maxSkewness);
                }
                const bool better = 1000L * (qt.negVol + qt.negPyr) + qt.nBadCells <= 1000L * (q.negVol + q.negPyr) + q.nBadCells && qt.nFaceTet < q.nFaceTet;
                std::printf("    face-tet polish after the local repair (checkMeshLimits): %d points moved, faces with poor decomposition tets %d -> %d: %s\n",
                            nMoved, q.nFaceTet, qt.nFaceTet, better ? "kept" : "rolled back");
                if (better) q = qt, planarStale = planarStale || nMoved > 0;
                else mesh.pts = std::move(keep), QS.reset();
            }
            ofStage(mesh, "AUTOREPAIR");
            stages.end("AUTOREPAIR", std::string("yerel_onarim=") + (arRan ? (arKept ? "tutuldu" : "geri_alindi") : "gerekmedi"));
        }
        QS.reset();
        const auto unifiedStatus = unified::run(mesh, q, cfg, B.active ? &J : nullptr,
                                                cellIsBl, !links.empty() || ifaceOn);
        if (unifiedStatus.committed) {
            topoPreValid = false;
            planarStale = true;
        }
        run.extra.push_back({"qualityCore", unifiedStatus.json});
        perMirror("before CHECK");
        stages.begin("CHECK");
        if (!planarInf.ran) matchPeriodicFaces(mesh, links);
        pmif::stageDumpCfg(mesh, cfg, "7_check"); // A0/A1 test hook
        bool ifaceOk = true; // (v33.6, A1) frozen region interfaces: records written, read ones paired bit by bit
        std::vector<pmif::PolyStats> ifStats(ifR.size());
        for (size_t k = 0; k < ifR.size(); ++k)
        {
            if (ifR[k].hasBl && !B.active)
                throw std::runtime_error("interfaceRead " + ifR[k].patch + ": the writing region has a BL-first stage, this one has none (same layer settings needed)");
            ifStats[k] = pmif::applyPoly(mesh, ifR[k], cfg.ifaceSnap);
            ifaceOk = ifaceOk && ifStats[k].ok;
        }
        for (size_t k = 0; k < ifW.size(); ++k)
        {
            if (!cfg.ifaceWrite[k].wall) pmif::blCollect(B, pmif::findPatch(patches, cfg.ifaceWrite[k].patch), ifW[k]);
            pmif::recordPoly(mesh, ifW[k]);
            pmif::writeRecord(cfg.ifaceWrite[k].file, ifW[k]);
            std::printf("[BOLGE] interfaceWrite %s: %zu poly faces, %zu points, bl %zu nodes -> %s (poly sha256 %s)\n", ifW[k].patch.c_str(), ifW[k].faces.size(),
                        ifW[k].nPts(), ifW[k].bl.size(), cfg.ifaceWrite[k].file.c_str(), ifW[k].sha["poly"].substr(0, 16).c_str());
        }
        bool periodicOk;
        {
            ScopedTimer timer_("CHECK: periodic conformity");
            periodicOk = checkPeriodicConformity(mesh, links); // prints one line per periodic pair
        }

        // -------------------------------------------------------------- 8. report
        const pmtani::Switch taniSw = pmtani::resolve(cfg.diagSets, cfg.diagFields, std::getenv("PM_TANI"));
        std::vector<int> taniNewIdx;  // renumbering of the cells (kept for the layer / column ids of pm_tanihost.hpp)
        std::vector<double> taniOq;   // orthogonal quality per cell of the final mesh (kept only when the sets are written)
        long taniOqBelow = 0;
        {
            ScopedTimer timer_("CHECK: renumber + band");
            long long band0, band1;
            double prof0, prof1;
            bandProfile(mesh, band0, prof0);
            if (cfg.renumber)
            {
                std::vector<int> newIdx;
                renumberCells(mesh, &newIdx);
                if (B.active && taniSw.mode != pmtani::Off && !cfg.foamCase.empty()) taniNewIdx = newIdx;
                std::vector<char> k2(cellIsBl.size());
                for (size_t c = 0; c < cellIsBl.size(); ++c) k2[newIdx[c]] = cellIsBl[c];
                capTopoRenumber(capTopo, newIdx);
                cellIsBl.swap(k2); // after all repair / optimisation: nothing cell-indexed is used below except mesh itself
                bandProfile(mesh, band1, prof1);
            }
            else band1 = band0, prof1 = prof0;
            std::printf("[7] final mesh                                       %.1fs\n", elapsed());
            if (cfg.renumber)
                std::printf("  cell renumbering (reverse Cuthill-McKee): band %lld -> %lld, profile %.0f -> %.0f\n", band0, band1, prof0, prof1);
            else
                std::printf("  cell renumbering off: band %lld, profile %.0f\n", band0, prof0);
        }
        const auto nativeStatus=meshfinish::commit(mesh,q,cfg,B.active?&J:nullptr,cellIsBl,capTopo,!links.empty()||ifaceOn);
        if(nativeStatus.committed){topoPreValid=false;planarStale=true;}
        run.extra.push_back({"qualityFinish",nativeStatus.json});
        {
            // the engine above leaves periodic meshes alone and rolls back as a whole; this step works cell by cell
            const auto convexStatus = pcxhost::run(mesh, q, cfg, links, !ifaceOn, B.active ? &J : nullptr, cellIsBl);
            if (convexStatus.committed) topoPreValid = false, planarStale = true;
            run.extra.push_back({"concaveFix", convexStatus.json});
        }
        const bool topoOk = report(mesh, q, cfg, topoPreValid ? &topoPre : nullptr);
        if (planarInf.ran)
        {
            if (planarStale) std::printf("  (the face planarity summary below was measured before the [AUTO-BL] local repair moved points)\n");
            planarSummary(planarInf);
        }
        {
            // real cell volumes and the neighbour volume transition of the final mesh (cell ids = written cell ids)
            ScopedTimer timer_("volume transition report");
            std::string ifaceJson;
            FaceGeomCache geomKeep;
            const pmv::Stats vs = volumeTransition(mesh, cellIsBl, cfg, nullptr, &ifaceJson, true, &geomKeep);
            std::printf("  neighbour volume transition (shared faces, R = max(Vi/Vj, Vj/Vi)): median %.3f, 90%% %.3f, 99%% %.3f, 99.9%% %.3f, max %.3f; "
                        "core-core max %.3f, BL-core max %.3f, BL-BL max %.3f\n", vs.faceAll.p50, vs.faceAll.p90, vs.faceAll.p99, vs.faceAll.p999,
                        vs.faceAll.max, vs.face[0].max, vs.face[1].max, vs.face[2].max);
            std::printf("  per cell SC = max over the face neighbours: median %.3f, 99%% %.3f, max %.3f (cell %d); cells without a face neighbour: %ld; "
                        "limit maxVolumeRatio %s", vs.cellAll.p50, vs.cellAll.p99, vs.cellAll.max, vs.worst.empty() ? -1 : vs.worst[0].cell, vs.nNoNeighbour,
                        cfg.maxVolumeRatio > 0 ? "" : "off (report only)\n");
            if (cfg.maxVolumeRatio > 0)
                std::printf("%g: %ld shared faces above it (core-core %ld, BL-core %ld, BL-BL %ld)\n", cfg.maxVolumeRatio, vs.faceAll.above,
                            vs.face[0].above, vs.face[1].above, vs.face[2].above);
            pmv::printReport(stdout, vs);
            run.extra.push_back({"hacim_gecisi", pmv::jsonReport(vs)});
            if (capTopo.active && (!cfg.diagLight || cfg.capRecordGiven))
            {
                // last BL cell -> first poly core cell, per real cap (true caps and side contacts apart): [CAPTRANS]
                const CapReport cr = capReport(mesh, capTopo, capData, cfg.cap, cfg.cap.record, &capSeeds, &geomKeep);
                run.extra.push_back({"kap_gecisi", "{\"tohum\": " + capSeeds.json + ", \"tet_duzeyi\": " + capSeeds.tetJson + ", \"olcum\": " + cr.json + "}"});
            }
            if (!ifaceJson.empty()) run.extra.push_back({"bl_cekirdek_arayuzu", ifaceJson});
        }
        int nCyclicBad;
        {
            ScopedTimer timer_("CHECK: cyclicQuality");
            nCyclicBad = cyclicQuality(mesh, links, cfg.maxNonOrtho, cfg.maxSkewness);
        }
        // (v33.8) checkMesh requirements (OpenFOAM definitions): part of "all quality limits met"
        const ofc::Result ofr = ofCheckReport(mesh, links, cfg, cellIsBl, q.nFaceTet);
        const long nOfErr = ofr.errors() + q.nFaceTet;
        const bool ofPass = !cfg.checkMeshLimits || nOfErr == 0;
        std::printf("  CAD volume %.8g, mesh/CAD volume difference %.2e\n", cadVol, std::abs(q.vTot - cadVol) / cadVol);
        if (!boiField.empty())
        {
            // cells whose centre lies inside each BOI: count and size (cube root of the cell volume)
            ScopedTimer timer_("BOI bodies: final mesh report");
            std::vector<double> vol(mesh.nCells, 0);
            std::vector<Vec3> cen(mesh.nCells);
            std::vector<int> nf(mesh.nCells, 0);
            for (int f = 0; f < int(mesh.faces.size()); ++f)
            {
                Vec3 C, S;
                faceGeom(mesh.pts, mesh.faces[f], C, S);
                const double v = dot(C, S) / 3;
                vol[mesh.owner[f]] += v, cen[mesh.owner[f]] = cen[mesh.owner[f]] + C, nf[mesh.owner[f]]++;
                if (f < mesh.nInternal()) vol[mesh.neigh[f]] -= v, cen[mesh.neigh[f]] = cen[mesh.neigh[f]] + C, nf[mesh.neigh[f]]++;
            }
            for (int r = 0; r < int(boiField.regions.size()); ++r)
            {
                std::vector<double> h;
                double vIn = 0;
                for (int c = 0; c < mesh.nCells; ++c)
                    if (nf[c] && boiField.inside(r, (1.0 / nf[c]) * cen[c])) h.push_back(std::cbrt(std::max(vol[c], 0.0))), vIn += vol[c];
                std::sort(h.begin(), h.end());
                const BoiRegion& R = boiField.regions[r];
                if (h.empty()) std::printf("  BOI %d (%s): no cell centre inside\n", r + 1, R.source.c_str());
                else
                    std::printf("  BOI %d (%s): %zu cells inside (volume %.4g), cell size V^(1/3) median %.3g (10%% %.3g, 90%% %.3g), "
                                "BOI size %.3g\n", r + 1, R.source.c_str(), h.size(), vIn, h[h.size() / 2], h[h.size() / 10],
                                h[h.size() * 9 / 10], R.size);
            }
        }
        bool blOk = true;
        {
            // polyhedral quality: minimum, distribution, counts below thresholds (larger = better); separate from [TETQ]
            ScopedTimer timer_("CHECK: orthogonal quality + dual report");
            const OrthoQuality oq = orthogonalQuality(mesh);
            std::printf("  orthogonal quality (polyhedral, larger is better): min %.4f; quantiles 1%% %.3f, 5%% %.3f, 25%% %.3f, 50%% %.3f, 75%% %.3f; "
                        "cells below 0.10: %ld, below 0.20: %ld, below 0.25: %ld\n", oq.min, oq.pct[0], oq.pct[1], oq.pct[2], oq.pct[3], oq.pct[4],
                        oq.below01, oq.below02, oq.below025);
            std::printf("[POLYQ] metric=orthogonal_quality yon=high min=%.6g esik=0.1 esik_alti=%ld\n", oq.min, oq.below01);
            std::printf("  non-orthogonality / skewness (smaller is better): faces above %.0f deg: %d, above skewness %.1f: %d; cells below the limits: %d\n",
                        cfg.maxNonOrtho, q.nNonOrtho, cfg.maxSkewness, q.nSkew, q.nBadCells);
            dualFinalReport(mesh, cfg, oq.min, oq.below01);
            taniOqBelow = oq.below01;
            if (!cfg.foamCase.empty() && (taniSw.fields || pmtani::wanted(taniSw, q.nBadCells, q.nNonOrtho, q.nSkew, oq.below01))) taniOq = oq.cell;
        }
        if (B.active)
        {
            // the same columns as in the BL record, re-measured on the final mesh (identity: entity of the surface mesh)
            ScopedTimer timer_("CHECK: BL final measure");
            const auto fin = blMeasureFinal(B, J, mesh, &cellIsBl);
            for (size_t i = 0; i < fin.size(); ++i)
            {
                const BlFinalPatch& o = fin[i];
                std::printf("[BL] final patch=%s n_istenen=%d yuz=%ld tam=%ld gecis=%ld katmansiz=%ld", o.name.c_str(), B.par.N, o.facesTotal, o.facesFull,
                            o.facesTransition, o.facesNone);
                if (o.facesSplit >= 0) std::printf(" planar_parca=%ld", o.facesSplit);
                for (size_t k = 0; k < o.dMed.size(); ++k) std::printf(" d%zu=%.9g", k + 1, o.dMed[k]);
                for (size_t k = 0; k < o.growthMed.size(); ++k) std::printf(" r%zu%zu=%.6f", k + 2, k + 1, o.growthMed[k]);
                std::printf(" T=%.9g min_izdusum=%.6g", o.totalMed, o.minNormalProj);
                if (B.par.N >= 3) std::printf(" adim3_sapma=%.6f", o.step3DevMed);
                std::printf(" baslangictan_sapma=%.3g sira_ihlali=%ld pozitif_olmayan_izdusum=%ld\n", o.maxMove, o.orderViolations, o.nonPositiveProj);
                std::printf("  layers on %s: %ld wall faces, %ld with all %d layer cells, %ld transition (fewer layers; not 'no BL'), %ld without a layer "
                            "cell; largest move of a layer point since the BL stage %.3g\n", o.name.c_str(), o.facesTotal, o.facesFull, B.par.N,
                            o.facesTransition, o.facesNone, o.maxMove);
                if (o.facesSplit > 0)
                    std::printf("  (%s: %ld further wall faces are PLANAR pieces of layer-cell wall faces: they have their layer cells)\n", o.name.c_str(), o.facesSplit);
                if (o.orderViolations > 0) blOk = false;
            }
            if (!blOk) std::printf("  ERROR: the layer order of a column is violated\n");
        }
        stages.end("CHECK", std::string("gecerli=") + (q.valid() && periodicOk && blOk ? "evet" : "hayir"));
        stages.begin("WRITE");
        if (!cfg.foamCase.empty())
        {
            writeOpenFoam(mesh, links, cfg.foamCase, cfg.scale, cfg.meshBinary);
            std::printf("  wrote OpenFOAM mesh  %s/constant/polyMesh\n", cfg.foamCase.c_str());
            // the case held a multi-region mesh (pm_cht.hpp): its files would make the solver look for the old regions
            if (const auto con = std::filesystem::path(cfg.foamCase) / "constant"; std::filesystem::exists(con / "cht_ag.json"))
            {
                std::error_code ec;
                for (const char* f : {"cht_ag.json", "regionProperties"})
                    std::filesystem::rename(con / f, con / (std::string(f) + ".onceki"), ec);
                std::printf("  the earlier multi-region mesh of this case is no longer active (constant/cht_ag.json, regionProperties -> .onceki)\n");
            }
            // diagnosis files next to the mesh (pm_tanihost.hpp): only reads the mesh; nothing with diagSets off / PM_TANI=off
            std::vector<int> taniLayer, taniColumn;
            const bool taniHave = B.active && taniSw.mode != pmtani::Off &&
                                  taniLayersFinal(J.cellLayer, J.cellColumn, taniNewIdx, cellIsBl, mesh.nCells, taniLayer, taniColumn);
            taniWrite(mesh, cfg, taniSw, q, taniOqBelow, taniOq, cellIsBl, B.active ? &taniLayer : nullptr, taniHave ? &taniColumn : nullptr,
                      (std::string("polyMesher-v") + kPolyMesherVersion).c_str());
        }
        if (!cfg.fluentFile.empty())
        {
            writeFluent(mesh, cfg.fluentFile, cfg.scale, &links, cfg.meshBinary);
            std::printf("  wrote Fluent mesh    %s\n", cfg.fluentFile.c_str());
        }
        if (planarInf.ran && (!cfg.foamCase.empty() || !cfg.fluentFile.empty()))
        {
            namespace fs = std::filesystem;
            const fs::path pf = !cfg.foamCase.empty() ? fs::path(cfg.foamCase) / "duzlem_parcalar.json"
                                                      : fs::path(cfg.fluentFile).parent_path() / (fs::path(cfg.fluentFile).stem().string() + "_duzlem_parcalar.json");
            ScopedTimer timer_("WRITE: planar pieces");
            planarWritePieces(pf.string(), mesh, planarInf);
            std::printf("[PLANARPIECES] %s\n", pf.string().c_str());
        }
        if (ifaceOn && !cfg.foamCase.empty()) // (v33.6, A1) region artifact description, read by tools/bolge_manifest.py
        {
            namespace fs = std::filesystem;
            const fs::path af = fs::path(cfg.foamCase) / "bolge_artefakt.json";
            const bool okNow = q.valid() && periodicOk && blOk && topoOk && ifaceOk;
            auto js = [](const std::string& x) { return "\"" + jsonEscape(x) + "\""; };
            auto absP = [](const std::string& x) {
                std::error_code ec;
                const fs::path a = fs::absolute(x, ec);
                return (ec ? fs::path(x) : a.lexically_normal()).generic_string();
            };
            std::ostringstream o;
            o << "{\n  \"schema\": \"polymesher-region-artifact/1\",\n  \"deneysel\": true,\n  \"program\": \"polyMesher-v33.6\",\n";
            o << "  \"region\": " << js(cfg.regionName) << ",\n  \"cfg\": " << js(absP(cfg.cfgFile)) << ",\n  \"cfg_sha256\": " << js(run.cfgSha) << ",\n";
            o << "  \"geometry\": " << js(absP(cfg.geometry)) << ",\n  \"geometry_sha256\": " << js(run.geoSha) << ",\n";
            o << "  \"scale\": " << pmif::hexd(cfg.scale).insert(0, "\"").append("\"") << ",\n";
            o << "  \"mesh_dir\": " << js(absP((fs::path(cfg.foamCase) / "constant" / "polyMesh").string())) << ",\n";
            o << "  \"format\": " << js(cfg.meshBinary ? "binary" : "ascii") << ",\n  \"valid\": " << (okNow ? "true" : "false") << ",\n";
            o << "  \"n_cells\": " << mesh.nCells << ",\n  \"n_points\": " << mesh.pts.size() << ",\n  \"n_faces\": " << mesh.faces.size() << ",\n";
            o << "  \"fingerprint\": null,\n  \"interfaces\": [";
            bool first = true;
            for (int pass = 0; pass < 2; ++pass)
            {
                const auto& keys = pass == 0 ? cfg.ifaceWrite : cfg.ifaceRead;
                for (size_t k = 0; k < keys.size(); ++k)
                {
                    const pmif::Record& R = pass == 0 ? ifW[k] : ifR[k];
                    const int pi = pmif::findPatch(mesh.patches, keys[k].patch);
                    o << (first ? "\n" : ",\n") << "    {\"id\": " << js(pass == 0 ? R.iface : R.iface) << ", \"patch\": " << js(keys[k].patch)
                      << ", \"role\": " << js(pass == 0 ? "write" : "read") << ", \"pmif\": " << js(absP(keys[k].file))
                      << ", \"pmif_poly_sha256\": " << js(R.sha.count("poly") ? R.sha.at("poly") : "-") << ", \"writer_region\": " << js(R.region)
                      << ", \"n_faces\": " << (pi >= 0 ? mesh.patches[size_t(pi)].size : -1);
                    if (pass == 1)
                        o << ", \"bit_identical_points\": " << ifStats[k].bitIdentical << ", \"snapped_points\": " << ifStats[k].snapped
                          << ", \"conformal\": " << (ifStats[k].conformal ? "true" : "false");
                    o << "}";
                    first = false;
                }
            }
            o << "\n  ]\n}\n";
            std::ofstream os(af, std::ios::binary | std::ios::trunc);
            os << o.str();
            if (!os) throw std::runtime_error("cannot write " + af.string());
            std::printf("[BOLGE] artefakt %s\n", af.string().c_str());
        }
        stages.end("WRITE");
        printTimers(elapsed());
        const bool valid = q.valid() && periodicOk && blOk && topoOk && ifaceOk;
        const bool pass = valid && q.nBadCells == 0 && nCyclicBad == 0 && ofPass;
        rc = valid ? 0 : 1;
        run.result = valid ? "tamam" : "basarisiz:CHECK";
        run.blMethod = B.active ? "first: surface-prism columns before the core tets (pm_bl.hpp), joined as polygonal prisms"
                       : legacyLayers ? "legacy: shrink of the finished poly mesh (does not satisfy the BL-first order)" : "yok";
        run.tetMethod = std::string(cfg.tetHxt ? "Gmsh HXT (Mesh.Algorithm3D 10)" : "Gmsh Delaunay (Mesh.Algorithm3D 1)") +
                        ", size field callback, Mesh.Optimize " + std::to_string(cfg.tetOptimize) +
                        (cfg.tetOptimizeThreshold >= 0 ? ", Mesh.OptimizeThreshold " + std::to_string(cfg.tetOptimizeThreshold) : std::string()) + (B.active ? ", boundary = BL top front + boundaries without layers" : "");
        run.polyMethod = "dual of the tets (one cell per tet vertex), dual point = circumcentre candidate blended towards the centroid, boundary points on "
                         "the CAD, quality-driven point relocation";
        auto num = [](double v) { char b[64]; std::snprintf(b, sizeof b, "%.17g", v); return std::string(b); };
        run.settings = {{"minSize", num(cfg.minSize)}, {"maxSize", num(cfg.maxSize)}, {"growthRate", num(cfg.growth)},
                        {"curvatureAngle", num(cfg.curvatureAngle)}, {"featureAngle", num(cfg.featureAngle)}, {"maxCellSize", num(cfg.maxCellSize)},
                        {"faceSizing", cfg.localFaces ? "\"local\"" : cfg.autoFaces ? "\"auto\"" : cfg.uniformFaces ? "\"uniform\"" : "\"graded\""},
                        {"mesher", "\"" + cfg.mesher + "\""},
                        {"tetAlgorithm", cfg.tetHxt ? "\"hxt\"" : "\"delaunay\""}, {"tetThreads", std::to_string(cfg.tetThreads)},
                        {"threads", std::to_string(cfg.threads)}, {"maxNonOrtho", num(cfg.maxNonOrtho)}, {"maxSkewness", num(cfg.maxSkewness)},
                        {"optimizeSweeps", std::to_string(cfg.optimizeSweeps)}, {"renumber", cfg.renumber ? "true" : "false"},
                        {"layerMethod", cfg.layerFirst ? "\"first\"" : "\"legacy\""}, {"layers_n", std::to_string(cfg.nLayers)},
                        {"layers_growth", num(cfg.layerGrowth)},
                        {"layers_mode", cfg.layerMode == 0 ? "\"firstHeight\"" : cfg.layerMode == 1 ? "\"aspectRatio\"" : cfg.layerMode == 3 ? "\"lastRatio\"" : "\"transition\""},
                        {"layers_value", num(cfg.layerMode == 0 ? cfg.firstHeight : cfg.layerMode == 1 ? cfg.aspectRatio : cfg.transition)},
                        {"layerGroupAngle_deg", num(cfg.layerGroupAngle)}, {"layerNormalSmooth", std::to_string(cfg.layerNormalSmooth)},
                        {"layerOffsetCorrection", cfg.layerOffsetCorrection ? "true" : "false"},
                        {"layerTerminateAngle_deg", num(cfg.layerTerminateAngle)}, {"layerGapClearance", num(cfg.layerGapClearance)},
                        {"layerGapClearanceRel", num(cfg.layerGapClearanceRel)}, {"layerHeightFloor", num(cfg.layerHeightFloor)},
                        {"layerHeightFloorRel", num(cfg.layerHeightFloorRel)},
                        {"layerConstant", cfg.layerConstant ? "true" : "false"}, {"layerConstantLastRatio", num(cfg.layerConstantLast)},
                        {"layerConstantMaxGrowth", num(cfg.layerConstantMaxGrowth)}, {"layerConstantSharpEdges", cfg.layerConstantKeepSharp ? "\"keep\"" : "\"drop\""}, {"firstHeightRel", num(cfg.firstHeightRel)},
                        {"firstHeightUsed", num(B.active ? B.res.h1Used : -1)}, {"layerKeepFirstHeight", cfg.layerKeepFirst == 2 ? "\"grow\"" : cfg.layerKeepFirst ? "true" : "false"},
                        {"sizeGrowth", std::string("\"") + sizeMethodName(cfg.sizeGrowth) + "\""},
                        {"sizeFieldMode", cfg.sizeFieldMode == 1 ? "\"field\"" : "\"geometric\""},
                        {"sizeSources", cfg.sizeSourcesCap || cfg.capStart ? "\"cap\"" : "\"wall\""}, {"capStart", cfg.capStart ? "true" : "false"},
                        {"capThicknessRatio", num(cfg.capThicknessRatio)}, {"capGapCells", num(cfg.capGapCells)},
                        {"volumeSizeScale", num(cfg.volumeSizeScale)}, {"maxVolumeRatio", num(cfg.maxVolumeRatio)},
                        {"capSeed", B.active && pct::capSeedActive(cfg.cap, cfg.tetHxt) ? "true" : "false"}, {"capSeedRatio", num(cfg.cap.ratio)},
                        {"capSeedMinAspect", num(cfg.cap.minAspect)}, {"capSeedMaxAspect", num(cfg.cap.maxAspect)},
                        {"capSeedLayers", std::to_string(cfg.cap.layers)}, {"capSeedGrowth", num(cfg.cap.growth)},
                        {"capSeedGapCells", num(cfg.cap.gapCells)}, {"capSeedMid", cfg.cap.mid ? "true" : "false"},
                        {"capSeedMidSpacing", num(cfg.cap.midSpacing)}, {"capSeedClearance", num(cfg.cap.clearance)},
                        {"capSeedSpacing", num(cfg.cap.spacing)}, {"capSeedMinTet", num(cfg.cap.minTet)},
                        {"capSeedRounds", std::to_string(cfg.cap.rounds)}, {"capSeedRepair", cfg.cap.localRepair ? "\"local\"" : "\"remesh\""},
                        {"capSizeScale", num(cfg.cap.sizeScale)},
                        {"capSizeReach", "[" + num(cfg.cap.reach0) + ", " + num(cfg.cap.reach1) + "]"}};
        if (!cfg.diagLight) run.settings.push_back({"diagnostics", "\"full\""}); // light (default since v27): not written
        // v29 BL options: written only when switched on (off: the record is the same as v28)
        if (cfg.layerSmoothSlope > 0) run.settings.push_back({"layerThicknessSmooth", "[" + num(cfg.layerSmoothSlope) + ", " + num(cfg.layerSmoothUp) + "]"});
        if (cfg.layerNarrowEdges > 0) run.settings.push_back({"layerNarrowEdges", num(cfg.layerNarrowEdges)});
        if (g_sf.on || g_sf.tried) // [AUTO-SURF] only when a cleaned pass was built
        {
            char b[160];
            std::snprintf(b, sizeof b, "%.4g, \"en_uzun_mikro_kenar\": %.4g, \"temizlik_sonrasi_en_kisa_kenar\": %.4g", g_sf.shortest, g_sf.longestMicro,
                          g_sf.shortestAfter);
            std::printf("[AUTO-SURF] ozet mikro_kenar=%ld igne_ucgen=%ld kanat=%ld bolge=%ld cokertilen_mikro=%ld kose_birlesimi=%ld cokertilen_kanat=%ld "
                        "kalan=%ld tutulan=%s gecis=%d%s%s\n", g_sf.nEdges, g_sf.nNeedles, g_sf.nFins, g_sf.nSites, g_sf.nMicro, g_sf.nVertexMerges, g_sf.nFin,
                        g_sf.nLeft, g_sf.on ? "temiz" : "ham", g_jt.pass,
                        cfg.surfaceCleanup == 0 ? (" mod=first tur=" + std::to_string(g_sf.rounds) + " kapak=" + std::to_string(g_sf.nCaps) + " bolunen_kapak=" +
                                                   std::to_string(g_sf.nCap) + " cokertilen_kapak=" + std::to_string(g_sf.nCapCollapse) + " kalan_kapak=" +
                                                   std::to_string(g_sf.nCapLeft) + " dik_ucgen_kalan=" + std::to_string(g_sf.nStanding)).c_str() : "",
                        g_sf.failed.empty() ? "" : (" reddedildi: " + g_sf.failed).c_str());
            run.extra.push_back({"yuzey_mikro", "{\"mikro_kenar\": " + std::to_string(g_sf.nEdges) + ", \"igne_ucgen\": " + std::to_string(g_sf.nNeedles) +
                                                    ", \"kanat\": " + std::to_string(g_sf.nFins) + ", \"bolge\": " + std::to_string(g_sf.nSites) +
                                                    ", \"en_kisa_kenar\": " + b + ", \"cokertilen_mikro\": " + std::to_string(g_sf.nMicro) +
                                                    ", \"kose_birlesimi\": " + std::to_string(g_sf.nVertexMerges) + ", \"cokertilen_kanat\": " +
                                                    std::to_string(g_sf.nFin) + ", \"kalan\": " + std::to_string(g_sf.nLeft) +
                                                    (g_sf.nCaps ? ", \"kapak_ucgeni\": " + std::to_string(g_sf.nCaps) + ", \"bolunen_kapak\": " + std::to_string(g_sf.nCap) +
                                                     ", \"cokertilen_kapak\": " + std::to_string(g_sf.nCapCollapse) + ", \"kalan_kapak\": " + std::to_string(g_sf.nCapLeft)
                                                     : std::string()) +
                                                    (cfg.surfaceCleanup == 0 ? ", \"mod\": \"first\", \"tur\": " + std::to_string(g_sf.rounds) +
                                                     ", \"dik_ucgen_kalan\": " + std::to_string(g_sf.nStanding) : std::string()) +
                                                    ", \"puan_ham\": " +
                                                    std::to_string(g_sf.score0) + ", \"puan_temiz\": " + std::to_string(g_sf.score1) + ", \"tutulan\": \"" +
                                                    (g_sf.on ? "temiz" : "ham") + "\"}"});
        }
        if (g_autoBl.orderColumns || g_autoBl.localRuns || g_jt.autoPass || g_jt.replay) // [AUTO-BL] only when something was applied
        {
            std::printf("[AUTO-BL] ozet sira_onarilan_sutun=%lld yerel_onarim=%d tutulan=%d yerel_nokta=%lld birlesim_inceltme=%s gecis=%d\n",
                        g_autoBl.orderColumns, g_autoBl.localRuns, g_autoBl.localKept, g_autoBl.localPoints, g_jt.autoPass ? "evet" : "hayir", g_jt.pass);
            run.extra.push_back({"otomatik_bl", "{\"sira_onarilan_sutun\": " + std::to_string(g_autoBl.orderColumns) + ", \"yerel_onarim\": " +
                                                    std::to_string(g_autoBl.localRuns) + ", \"yerel_onarim_tutulan\": " + std::to_string(g_autoBl.localKept) +
                                                    ", \"yerel_onarim_nokta\": " + std::to_string(g_autoBl.localPoints) + ", \"birlesim_inceltme_gecisi\": " +
                                                    (g_jt.autoPass ? "true" : "false") + ", \"gecis\": " + std::to_string(g_jt.pass) + "}"});
        }
        if (!g_dualGuard.refused.empty() || g_dualGuard.nLeft) // dual safety net: only when it refused a split (record unchanged otherwise)
        {
            std::string at;
            for (size_t k = 0; k < g_dualGuard.refusedAt.size() && k < 8; ++k)
            {
                char b[128];
                const Vec3& x = g_dualGuard.refusedAt[k];
                std::snprintf(b, sizeof b, "%s[%.9g, %.9g, %.9g]", k ? ", " : "", x.x, x.y, x.z);
                at += b;
            }
            run.extra.push_back({"dual", "{\"reddedilen_bolme\": " + std::to_string(g_dualGuard.refused.size()) + ", \"kalan_dejenere_parca\": " +
                                             std::to_string(g_dualGuard.nLeft) + ", \"gecis\": " + std::to_string(g_dualGuardPass) + ", \"konum\": [" + at + "]}"});
        }
        if (g_feat.on) // (v33.2) CAD face border edges: only when the rule promoted / left out an edge (record unchanged otherwise)
        {
            std::string at;
            for (size_t k = 0; k < g_feat.needlePts.size(); ++k)
            {
                char b[128];
                std::snprintf(b, sizeof b, "%s[%.9g, %.9g, %.9g]", k ? ", " : "", g_feat.needlePts[k][0], g_feat.needlePts[k][1],
                              g_feat.needlePts[k][2]); // CAD units (the surface mesh before 'scale'; tools/feat_ihlal.py reads them so)
                at += b;
            }
            run.extra.push_back({"cad_ozellik", "{\"kenar\": " + std::to_string(g_feat.nCad) + ", \"igne\": " + std::to_string(g_feat.nNeedle) +
                                                    ", \"duvar_yuzu\": " + std::to_string(g_feat.nFaces) + ", \"asan_yuz\": " + std::to_string(g_feat.nCross) +
                                                    ", \"asan_igne\": " + std::to_string(g_feat.nCrossNeedle) + ", \"asan_diger\": " +
                                                    std::to_string(g_feat.nCrossOther) + ", \"igne_noktalari\": [" + at + "]}"});
        }
        // v33.1: written only when the CHECK found something (4-face rule, [TOPOCHECK] failure) or printed the relative volume
        // (invalid mesh / diagnostics full): a valid mesh keeps its record
        if (!g_gmshInvalid.empty()) // only when Gmsh warned
        {
            std::string a = "[";
            for (const auto& e : g_gmshInvalid)
                a += std::string(a.size() > 1 ? ", " : "") + "{\"gecis\": " + std::to_string(e.pass) + ", \"yuz\": " + std::to_string(e.face) + ", \"adet\": " + std::to_string(e.count) + "}";
            run.extra.push_back({"gmsh_gecersiz_eleman", a + "]"});
        }
        if (g_fewFaces || !topoOk || g_relVol.have)
        {
            std::string kk = "{";
            auto add = [&](const std::string& item) { kk += (kk.size() > 1 ? ", " : "") + item; };
            if (g_fewFaces) add("\"yuz_az_hucre\": " + std::to_string(g_fewFaces));
            if (!topoOk) add("\"topoloji_kusuru\": " + std::to_string(g_topoDefects));
            if (g_relVol.have)
                add("\"hacim_goreli_min\": " + num(g_relVol.vDiag) + ", \"hacim_goreli_hucre\": " + std::to_string(g_relVol.cDiag) + ", \"hacim_alan_orani_min\": " +
                    num(g_relVol.vArea) + ", \"hacim_alan_orani_hucre\": " + std::to_string(g_relVol.cArea) + ", \"yalniz_rapor\": true");
            run.extra.push_back({"kalite_ek", kk + "}"});
        }
        if (cfg.layerJunctionThinning || g_jt.autoPass) // not active (default, mesh passed at once): the record keys unchanged
            run.settings.push_back({"layerJunctionThinning", std::string(g_jt.autoPass ? "{\"auto\": true, " : "{") + "\"end\": " + num(cfg.jtEnd) + ", \"passes\": " + std::to_string(cfg.jtPasses) +
                                                                 ", \"factor\": " + num(cfg.jtFactor) + ", \"rings\": " + std::to_string(cfg.jtRings) +
                                                                 ", \"pass\": " + std::to_string(g_jt.pass) + "}"});
        // surface field / surface improvement settings: written only when one of them is switched on (with all of them
        // off the record is the same as before these options existed)
        if (cfg.localFaces || cfg.surfCurvature || cfg.gapCells > 0 || cfg.narrowFaceCells > 0 || cfg.featureFromWall || cfg.surfImprove)
        {
            std::string gp = "\"";
            for (auto& p : cfg.gapPatches) gp += (gp.size() > 1 ? " " : "") + p;
            gp += "\"";
            for (auto& kv : std::vector<std::pair<std::string, std::string>>{
                     {"surfaceCurvature", cfg.surfCurvature ? "true" : "false"}, {"surfaceGrowth", num(cfg.surfGrowth)}, {"gapCells", num(cfg.gapCells)},
                     {"gapAngle", num(cfg.gapAngle)}, {"gapPatches", gp}, {"narrowFaceCells", num(cfg.narrowFaceCells)},
                     {"reviewQuality", cfg.reviewQuality ? "true" : "false"}, {"concaveFix", cfg.concaveFix ? "true" : "false"}, {"surfaceBLQuality", std::string(1,char(34))+cfg.surface6+char(34)}, {"featureEdges", cfg.featureUnion ? "\"union\"" : cfg.featureFromWall ? "\"wall\"" : "\"cap\""}, {"surfaceImprove", cfg.surfImprove ? "true" : "false"},
                     {"surfaceImproveSweeps", std::to_string(cfg.surfImproveSweeps)}, {"surfaceImproveGain", num(cfg.surfImproveMinGain)}})
                run.settings.push_back(kv);
        }
        if (!cfg.cadFeatures || g_feat.on) // (v33.2) on (default) without any CAD face border edge: the record keys unchanged
            run.settings.push_back({"cadFeatures", cfg.cadFeatures ? "true" : "false"});
        if (cfg.narrowSpread > 0) // off (default): the record keys unchanged
            run.settings.push_back({"narrowFaceSpread", "[" + std::to_string(cfg.narrowSpread) + ", " + num(cfg.narrowAspect) + ", " + num(cfg.narrowMaxGrowth) + "]"});
        run.settings.push_back({"planarFaces", cfg.planarFaces ? "true" : "false"});
        run.settings.push_back({"facePlanarTol", num(cfg.facePlanarTol)});
        run.settings.push_back({"planarSweeps", std::to_string(cfg.planarSweeps)});
        run.settings.push_back({"planarSplit", cfg.planarSplit ? "true" : "false"});
        run.settings.push_back({"planarMinPieceArea", num(cfg.planarMinPieceArea)});
        run.settings.push_back({"planarStrict", cfg.planarStrict ? "true" : "false"});
        if (cfg.planarTetSplit) run.settings.push_back({"planarTetSplit", "true"}); // off (default): the record keys unchanged
        if (cfg.faceTetPolishLocal) run.settings.push_back({"faceTetPolish", "\"local\""});
        if (!cfg.planarColoring) run.settings.push_back({"planarColoring", "false"}); // on (default): the record keys of v24 unchanged
        run.settings.push_back({"meshFormat", cfg.meshBinary ? "\"binary\"" : "\"ascii\""}); // v27.1: binary by default
        if (planarInf.ran) run.planar = planarJson(planarInf);
        writeRunRecord(run, stages);
        if (!run.file.empty()) std::printf("[RECORD] %s\n", run.file.c_str());
        if (!cfg.regionName.empty() && !cfg.foamCase.empty()) // read by the multi-region run (pm_cht.hpp)
        {
            std::ofstream f(std::filesystem::path(cfg.foamCase) / "sonuc.txt", std::ios::binary);
            f << (pass ? "gecti" : valid ? "gecerli" : "gecersiz") << ' ' << mesh.nCells << ' ' << q.nonOrthMax << ' ' << q.skewMax << '\n';
        }
        std::printf("RESULT: %s  (%.1fs)\n",
                    pass ? "mesh valid, all quality limits met"
                         : valid ? (q.nBadCells == 0 && nCyclicBad == 0 && !ofPass ? "mesh valid, some cells exceed the quality limits (checkMesh errors)"
                                                                                  : "mesh valid, some cells exceed the quality limits")
                                 : q.valid() ? (periodicOk ? "MESH INVALID" : "MESH INVALID (periodic patches not conformal)") : "MESH INVALID",
                    elapsed());
    }
    catch (const JtRestart&)
    {
        // next pass of layerJunctionThinning: everything of this pass is released; Gmsh starts from its defaults so
        // that the surface stage repeats the first pass exactly
        jtAgain = true;
        std::fflush(stdout);
        kernelStop();
        kernelStart();
        memTrim(); // (v33.10) the released pass goes back to the system before the next one starts (a kept first pass stays)
        memMark("nokta", "gecis-birakildi", 2);
    }
    catch (const std::exception& e)
    {
        std::fflush(stdout);
        if (stages.current() == "TET" || stages.current() == "BL") // name the crossing surface triangles (bare "PLC Error" / BL front)
        {
            try { reportSurfaceIntersections(); } catch (...) { std::printf("[TANI] yuzey kesisim taramasi yapilamadi\n"); }
            std::fflush(stdout);
        }
        std::string what = e.what();
        if (g_nPointContact > 0 && what.find("cakisik_dugum") == std::string::npos) // (v33.9) a later stage failed on a surface with point contacts
            what += " (yuzeyde " + std::to_string(g_nPointContact) + " nokta temasi var: bkz. [SURF] cakisik_dugum)";
        const std::string st = stages.fail(what);
        run.result = "basarisiz:" + (st.empty() ? std::string("?") : st);
        writeRunRecord(run, stages);
        std::fflush(stdout);
        std::cerr << "error: " << what << '\n';
        rc = 1;
    }
    catch (...)
    {
        std::fflush(stdout);
        const std::string st = stages.fail("meshing kernel failure");
        run.result = "basarisiz:" + (st.empty() ? std::string("?") : st);
        writeRunRecord(run, stages);
        std::fflush(stdout);
        std::cerr << "error: meshing kernel failure (see messages above)\n";
        rc = 1;
    }
    } // layerJunctionThinning passes
    pmpc::save(); // (v33.5) persistent projection cache (only with a file and new entries)
    kernelStop();
    if (pmdbg::on())
    {
        for (auto& e : timerTable()) pmdbg::addTimer(e.name, e.sec, e.self, e.calls);
        pmdbg::finish(rc);
    }
    return rc;
}
