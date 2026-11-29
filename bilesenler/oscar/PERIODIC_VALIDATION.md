# Periodic / cyclic validation — 2026-11-12

Implemented conformal Fluent CFF periodic/shadow (12/8) to OpenFOAM cyclic conversion.
The paired shadow IDs determine correspondence; all polygon vertices must match a
single translation or proper rotation with opposite winding. Both face ordering and
vertex anchors are aligned. Axis, centre, separation and reciprocal neighbourPatch
entries are written in metres. Scalar/vector/energy/turbulence/FGM field conditions
follow the cyclic mesh constraint.

Checks on this Windows host:

- 86 OSCAR tests passed, process exit 0. The standalone converter has 19 tests.
- Real Fluent periodic.cas.h5: 3,840 hex cells, 12,272 faces, two translational pairs.
  Native v2106 checkMesh: Mesh OK, coupled vertex mismatch zero.
- Synthetic 27-cell 60-degree sector, tilted axis (1,2,3), off-origin centre (2,-3,1):
  shuffled shadow face order and rotated polygon anchors. Native v2106 checkMesh:
  Mesh OK, mean coupled mismatch 8.35e-16 m. One-sided maps and invalid correspondence
  are covered; nonzero pressure jump and inconsistent axis metadata are rejected.
- Fluent 2023 R1 round trip of an axial 60-degree sector: Fluent mesh check reports
  uniform 60-degree rotation, then its HDF5 writer produces a .cas.h5 file.
  Converted output: 27 cells, 108 faces, volume 1.5390906449655088 m3; native v2106
  checkMesh Mesh OK, coupled mismatch 3.35e-16 m. The tilted-sector legacy Fluent
  setup had a separate Fluent cell-axis setup warning; it is not used as the
  Fluent-clean reference. Its geometric conversion was separately checked.
- simpleFoam ran three iterations on the translated and tilted rotational cases;
  decomposePar and two-rank MPI simpleFoam completed three iterations on the latter.
  These are integration checks, not a converged CFD accuracy study.
- Actual Qt GUI: Read Fluent .msh.h5 imports the sector, displays cyclic types,
  opens the neighbour/transform/axis/centre/tolerance editor, runs createPatch and
  checkMesh in staging, applies the normal approved mesh reset and writes cyclic
  initial fields. Screenshots and logs are under output/periodic-gui-*.
- createPatch.exe was compiled from the bundled v2106 upstream source with the
  configured MinGW environment. No solver/library C++ was changed. Build evidence:
  output/build-createPatch.log; reproducible recipe: packaging/build_create_patch.sh.

Nonconformal periodicity requiring cyclicAMI, general interfaces/baffles, helical
periodicity and nonzero pressure-jump physics are outside plain cyclic support and
are rejected rather than approximated. Source solution values are not imported.

Installer verification includes frozen translational/rotational HDF5 conversion,
installed checkMesh and createPatch, plus the existing non-admin install, FGM,
MPI and GUI startup checks (packaging/verify_setup.py).

Final Setup verification passed: non-admin install, frozen translation/rotation, installed createPatch/checkMesh and GUI startup.

Installer SHA256: `37a41e535d477e99859bde55be0fd8cb8f7088d48c3b6b8d4e171faa4961650f`.
