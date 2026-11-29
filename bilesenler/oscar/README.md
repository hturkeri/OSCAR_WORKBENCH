# OSCAR CFD

OpenFOAM v2106 / FGM combustion and spray solver development, Windows GUI and complete per-user Windows installer.

Download the validated installer from [Releases](https://github.com/hturkeri/OSCARCFD/releases). See [VALIDATION.md](VALIDATION.md) for checks and scope.

## Repository layout

- `fgm/`: canonical FGM table generator Python sources, custom OpenFOAM libraries/solvers under `fgm/openfoam/src` and `fgm/openfoam/applications`, tutorials under `fgm/openfoam/tutorials`, GUI tutorial cases under `fgm/examples/oscar`, validation tools and mechanisms.
- `GUI/`: OSCAR CFD interface (the internal Python package remains `foamstudio` for compatibility). `GUI/foamstudio/fgmengine` is a bundled worker copy refreshed from `fgm/` during every build.
- `openfoam/`: native Windows v2106 EXE/DLL files, MPI runtime, configuration and licenses. These are real tracked binaries, not placeholders or external downloads. Full upstream v2106 sources are in `openfoam/sources/OpenFOAM-v2106-sources.tar.gz`.
- `packaging/`: installer build, locked Python dependencies and installation verification. `packaging/legacy` contains historical scripts that are not the supported build entry point.

## Build a complete installer from a fresh clone

Requirements: Windows 10/11 x64, Python 3.12 x64, Inno Setup 6 and internet access for the locked Python wheels. No WSL installation is needed to assemble the installer: compiled OpenFOAM/MPI files are already in this repository.

1. Clone this repository using Git; no LFS or submodules are required.
2. Run `Build-OSCAR-Setup.bat`, or `powershell -NoProfile -ExecutionPolicy Bypass -File packaging/build_oscar_installer.ps1`.
3. The build verifies every required native file, creates a local Python environment, installs `packaging/requirements-build.lock.txt`, synchronizes the FGM worker, freezes the GUI, prepares portable Python and archives the sources.
4. Output: `release/OSCAR-CFD-v2106-Setup-x64.exe`.

For a custom Python location, pass `-Python C:\path\to\python.exe` to the PowerShell script or set `OSCAR_BUILD_PYTHON`.

If Python or Inno Setup is missing, the builder attempts installation through winget. On restricted machines, install these build tools in the current user's profile first. The resulting application installer itself uses `PrivilegesRequired=lowest` and installs under `%LOCALAPPDATA%/Programs/OSCAR CFD` without admin rights. Building requires network access; running the installed application does not require a separate Python/OpenFOAM installation.

## Development and verification

- Launch source GUI after a build with `OSCAR-GUI.bat`.
- Run GUI tests: `build/oscar-setup-env/Scripts/python.exe -m unittest discover -s GUI/tests` with `PYTHONPATH=GUI` and `QT_QPA_PLATFORM=offscreen`.
- Verify the actual installer as a non-admin user: `build/oscar-setup-env/Scripts/python.exe packaging/verify_setup.py`. Close any manually opened instance of Setup first. The verifier installs into `output/installed-full-test`, checks FGM/PDF commands, native solver and two-rank MPI startup, source inclusion and GUI startup. It leaves the test installation available for inspection; uninstall it using its `unins000.exe` afterwards.
- The GUI worker uses OpenFOAM's `localInteraction`: normal retention maps to `e`, tangent retention maps to `mu = 1 - tangent`.

## Updating native solvers

The supplied runtime was cross-compiled under WSL for Windows (MinGW/MS-MPI). `fgm/openfoam/Allwmake` is the custom-source build entry point after sourcing a compatible OpenFOAM v2106 build environment. Windows cross-compilation also requires its MinGW toolchain, OpenFOAM compatibility changes and MPI headers/libraries; those external compiler tools are not required for installer assembly and are not shipped as a Windows compiler SDK. Historical build scripts/provenance are under `packaging/legacy`.

After a native change, replace the corresponding binaries in `openfoam/bin`, regenerate the runtime manifest and rerun native physics/regression cases. Merely rebuilding the GUI installer does not compile C++ sources. Never claim a native binary was rebuilt without a build log.

The OpenFOAM GPL license and dependency license notices are retained under `COPYING` and `openfoam/licenses`. Hardware/OpenGL and production CFD validation remain specific to each target machine and case.

## In-memory spray Pause / Resume (Windows)

The native `simpleSprayFGMFOAM` and `sprayFGMFoam` accept `-oscarPauseFile <unique-token> -oscarMemoryPause`.
The GUI detects this capability when starting a new calculation. Interrupt waits for a completed flow/cloud step;
each MPI rank publishes its volume mesh, registered volume fields, physical boundary values and spray parcels
in a page-file-backed Windows named mapping. The GUI reads these mappings on its graphics worker; it does not
read time directories or reconstruct processor results. Run sends a memory command to rank zero; all ranks
resume the same solver objects, particle counters and MPI processes. Default polling is 10 ms, not a real-time guarantee.

Normal scheduled writes remain enabled. Interrupt does not force a checkpoint. Closing a paused calculation
safely writes a checkpoint before exiting; killing it or a power failure loses progress since the last saved time.
Memory transfer/VTK conversion still costs time and additional RAM, especially for large meshes. Windows may
page memory under pressure. The current legacy VTK transport has a 2 GB per-record limit; snapshot failures
are reported and do not silently switch to disk or restart the solver. Older solvers retain write-and-stop or
checkpoint-pause behavior. Already running processes must finish or be stopped before using the new binaries.

Verification: `packaging/verify_memory_pause.py <prepared steadyCarrierTransient20 case>` tests serial and two-rank
MPI pause/resume with forbidden disk result reads, unchanged per-rank PIDs, unsaved snapshot times and continued
particle injection. Repeat with `--solver sprayFGMFoam`. `--stop` compares the memory snapshot against the explicit
stop checkpoint (allowing for VTK float precision and its slip-boundary reconstruction).

## Fluent HDF5 mesh import

Use **File > Import > Mesh > Read Fluent .msh.h5** or **Domain > Mesh > Import**.
Select a `.msh.h5` (or `.cas.h5`) volume mesh. The bundled worker converts it
without Fluent or WSL, keeps the interface responsive, and writes the result to
the active OSCAR case's `constant/polyMesh`. Boundary names/types and cell zones
are loaded into the project and the mesh is displayed. File units are converted
to metres automatically; no extra legacy 0.001 scaling is applied.

Conversion completes in staging before the existing mesh replacement prompt.
A failed conversion or a cancelled replacement keeps the current mesh/results.
On approved replacement OSCAR applies its normal result reset. Details are saved
in `log.fluentH5ToFoam` and `constant/polyMesh/conversion.json`. Run Mesh Check /
Quality after import: source mesh quality defects are preserved.

Supported scope: conformal 3-D face/node volume meshes. Surface-only, 2-D,
nonconformal/interface, baffle and adaptive parent/child topology are rejected
with an error. Solution fields and physical boundary values are not imported.
The converter is maintained in `GUI/foamstudio/core/fluenth5.py`; h5py is locked
and included in the frozen executable and installer.

## Periodic Fluent meshes and cyclic boundaries

Conformal Fluent periodic / periodic-shadow pairs (zone types 12/8) are imported
as reciprocal OpenFOAM `cyclic` patches. The converter reads CFF shadow face IDs,
checks bijective correspondence and every polygon vertex, reorders paired faces
and vertex anchors, and writes translational separation vectors or a rotational
axis/centre in metres. Rotation angle is determined from geometry by OpenFOAM.
Fluent angular metadata constrains the fit when present. Unsupported nonconformal
interfaces, screw transformations and nonzero periodic pressure jumps are rejected;
these need different boundary models and are never silently converted to walls.

In **Setup > Boundary Conditions**, select a boundary and choose **periodic / cyclic**
in Type to pair matching patches. For an existing cyclic patch, press **Edit**.
The dialog exposes neighbour, transform, translation to neighbour, rotation axis,
rotation centre and match tolerance. Existing pairs keep their partner. Automatic
matching can be used for simple geometry; specify axis/centre for off-origin rotations.
Both sides are updated together. OSCAR runs `createPatch` and `checkMesh` in staging;
failed matching leaves the current case untouched. On successful validation, the
normal mesh replacement prompt resets old results and regenerates all solution fields
with `type cyclic` (including velocity, pressure, turbulence, energy and FGM fields).

The Windows `createPatch.exe` is built from the bundled upstream v2106 sources.
`packaging/build_create_patch.sh` reproduces it after a compatible v2106 MinGW
environment has been sourced; installer assembly uses the tracked executable.
Run `packaging/verify_periodic_gui.py` for the actual import/edit/field-write GUI flow.
