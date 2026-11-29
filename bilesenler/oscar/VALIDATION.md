# Restructured repository verification - 2026-11-10

- Built Setup from this new OSCARCFD layout using a new isolated Python environment and the tracked requirements lock. No existing GUI build/dist folders or WSL build tree were used as inputs.
- 52 GUI unit tests passed with a successful process exit.
- Cloned https://github.com/hturkeri/OSCARCFD separately and verified 669 runtime/config/source files against the SHA256 manifest. OpenFOAM files are marked -text to preserve their bytes across Windows clones.
- The actual Setup installed successfully without administrator privileges.
- Installed portable Python ran the Cantera dependency probe, FGM and PDF commands successfully.
- Installed simpleSprayFGMFOAM help and two-rank MPI startup succeeded.
- Installed GUI startup and inclusion of FGM/OpenFOAM source archives passed.

These are installer/startup and source-layout checks on the current Windows host. No clean VM or new full CFD physics validation was run as part of restructuring. Native binaries were preserved from the previously validated v2106 runtime, not recompiled during this task.

Setup SHA256: `2d80431b112d37cd0933d757fc1aac22cbf1f33743796bca7638fd43d096d5e7`.

The Release includes Setup, its checksum and the machine-readable verification report. To reproduce: run Build-OSCAR-Setup.bat, then run packaging/verify_setup.py with the build environment Python as a standard user.
