# Working on OSCARCFD with Codex

Read README.md first. The supported Windows installer command is:
`powershell -NoProfile -ExecutionPolicy Bypass -File packaging/build_oscar_installer.ps1`.

## Ownership and paths
- Edit custom C++ in fgm/openfoam/src and fgm/openfoam/applications. Tutorials live in fgm/openfoam/tutorials and fgm/examples/oscar.
- Edit the canonical flamelet/PDF Python implementation in fgm/. Run packaging/sync_fgm_engine.py before GUI tests/builds. Keep the GUI-specific foamstudio_fgm.py helper in GUI/foamstudio/fgmengine.
- Edit the interface in GUI/foamstudio. Internal package/executable names remain foamstudio/FoamStudio for compatibility.
- Native Windows runtime is openfoam/bin, openfoam/mpi and openfoam/etc. Keep the binaries in Git. Do not ignore this tree or replace it with local absolute paths.
- Full upstream OpenFOAM sources are openfoam/sources/OpenFOAM-v2106-sources.tar.gz.
- Use packaging/*.ps1 and packaging/oscar-installer.iss; packaging/legacy is historical reference only.

## Build and checks
Use Python 3.12 x64 and the locked build dependencies. Keep Qt at the version in requirements-build.lock.txt (6.8.3); previous unpinned versions failed frozen startup. Do not silently upgrade packages.
Run GUI/tests with PYTHONPATH=GUI; use offscreen Qt for automated tests. Tests printing OK must also exit successfully; investigate process teardown failures separately.
Run packaging/verify_oscar_runtime.ps1 and build the actual Setup. Verify it without elevation using packaging/verify_setup.py. The installer must remain per-user with PrivilegesRequired=lowest.
Do not reuse another checkout's build directories, runtime or private WSL paths. A fresh clone must build Setup using only tracked inputs plus downloaded Python/build tools. The portable Python is generated during the build, not copied from an installed application.
Do not remove user cases, processor results or initial fields during verification. Use output/ for isolated cases. Keep solver and GUI environment variables separate during verification.
When changing C++, rebuild the affected EXE/DLLs under a configured v2106 cross-build environment, update openfoam/bin and validate before reporting success. Installer assembly alone is not a C++ rebuild.
Do not commit credentials, local environments, generated build/output/release trees or personal settings. Publish Setup through a GitHub Release, not a >100 MB Git blob.
