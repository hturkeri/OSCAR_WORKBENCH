// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef OSCAR_CHECKPOINT_H
#define OSCAR_CHECKPOINT_H

namespace OscarCheckpoint
{
// The probe reads one exact, rank-local path relative to the current time.
// No OpenFOAM or MPI dependency. All returned strings have static lifetime.
template<class Probe>
inline const char* firstFailure(bool writeOK, bool compressed, Probe probe)
{
    // v2106 Time::writeTimeDict writes ASCII without compression.
    const char* failed = probe("uniform/time") ? nullptr : "uniform/time";
    const char* const fields[][2] =
    {
        {"ha", "ha.gz"}, {"U", "U.gz"}, {"p", "p.gz"}, {"T", "T.gz"},
        {"rho", "rho.gz"}, {"Zmean", "Zmean.gz"}, {"Zvar", "Zvar.gz"}, {"C", "C.gz"}
    };
    for (const auto& field : fields)
    {
        const char* name = field[compressed ? 1 : 0];
        const bool present = probe(name);
        if (!present && !failed) failed = name;
    }
    // Prefer a specific missing path over a generic write failure.
    return failed ? failed : (writeOK ? nullptr : "writeNow");
}

// Both Windows spray solvers register the cloud under the name "sprayCloud".
// CloudIO writes its own dictionary even on ranks with no parcels.
template<class Probe>
inline const char* firstSprayFailure(bool writeOK, bool compressed, Probe probe)
{
    const char* failure = firstFailure(writeOK, compressed, probe);
    const char* cloud = compressed
        ? "uniform/lagrangian/sprayCloud/cloudProperties.gz"
        : "uniform/lagrangian/sprayCloud/cloudProperties";
    const bool hasCloud = probe(cloud);
    return failure ? failure : (hasCloud ? nullptr : cloud);
}
}
#endif
