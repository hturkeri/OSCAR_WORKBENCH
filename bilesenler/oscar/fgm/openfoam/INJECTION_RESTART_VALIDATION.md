# Parallel spray injection restart validation

Date: 2026-11-08

## Fix

`ConeInjection.C` previously initialized the rank-local `nInjected_` counter from the global saved `parcelsAddedTotal` on every MPI rank. The following sum reduction multiplied injection history by the number of ranks and suppressed further injection. Restore the global history on the master rank only and clamp the requested parcel count to zero or greater.

The GUI now excludes nonzero spray checkpoints without a nonempty `uniform/lagrangian/sprayCloud/sprayCloudOutputProperties` (or compressed equivalent) when choosing the parallel restart time. Existing checkpoint data is preserved.

## Build

Rebuilt the native Windows OpenFOAM v2106 runtime using the GCC 9 MinGW toolchain and MS-MPI. Installed these files in `runtime/windows/bin`:

- `liblagrangianIntermediate.dll`
- `liblagrangianSpray.dll`
- `simpleSprayFGMFOAM.exe`

Build log: `output/build-injection-restart.log`. Previous binaries are backed up under `output/runtime-before-injection-restart`.

## Validation

- Before the fix, a two-rank restart at 0.0001 s left the cumulative injection count at 200 for all ten subsequent steps.
- With the fixed runtime, the same saved checkpoint produced 220, 240, ... 400 parcels through 0.0002 s. A second restart then ran 980 further steps to 0.01 s and 20,000 cumulative parcels. Each step added 20 parcels; dt = 1e-5 s. Saved checkpoint hashes were unchanged.
- A separate copy of the real swirler case ran on 16 ranks from 0.006 s to 0.00603 s, restoring the saved global count of 8,000. Cumulative counts were 12,020, 12,040 and 12,060; added counts were 4,020, 20 and 20. The first step catches up injection missed during the earlier faulty run. This catch-up can affect the transient solution; it is not a validation of physical accuracy.
- The original case's 0.0061 s checkpoint lacks injection history. The GUI now chooses the complete 0.006 s checkpoint instead. No original case files were modified.
- GUI regression suite: 50 tests passed.

Reproducible Windows test: `openfoam/tools/validate_injection_restart.py --ranks 2` using the FoamStudio Python environment and the prepared steadyCarrierTransient20 tutorial.

Detailed test artifacts:

- `output/injection-restart-2-neml7hxe/validation.json`
- `output/swirler-restart-validation/validation-with-history.json`
- `output/swirler-restart-validation/log.restart-with-history`
