# Native OpenFOAM v2106 Windows runtime

`bin/` contains the WSL/MinGW cross-compiled Windows solvers, utilities, EWT/FGM libraries and dependencies. `mpi/` supplies app-local Microsoft MPI components. `etc/` and OpenFOAM-v2106.cmd configure this runtime.

Custom FGM source and tutorials: ../fgm/openfoam/. Full upstream sources: sources/OpenFOAM-v2106-sources.tar.gz. Preserve licenses/ when redistributing. The installer copies this complete tree to runtime/windows in the installed application.
