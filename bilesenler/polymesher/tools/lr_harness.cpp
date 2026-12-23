// lr_harness.cpp - reruns the [AUTO-BL] local-repair search (pm_localrepair.hpp) alone from a PM_LR_DUMP file.
// Build (repository root):  g++ -O2 -std=c++17 -fopenmp -I. tools/lr_harness.cpp -o lr_harness
// Use:   PM_LR_DUMP=/tmp/lr polyMesher case.cfg   ->  /tmp/lr.0, /tmp/lr.1, ... (one per repair call)
//        lr_harness /tmp/lr.0 [maxPasses [stallFail [stallWorst [tetChecker 0/1 [gradIters [colSlideMax [mark3 0/1]]]]]]]
// (PM_LR_NOCOLUMN / PM_LR_GRAD act here as in polyMesher; mark3 1: every sliding point of an older dump may move its column)
// Prints the report, the wall time and an FNV-1a hash of the point coordinates after the search (two builds of the
// header give the same mesh if and only if the hashes agree).
#include "pm_localrepair.hpp"

#include <chrono>
#include <cstdint>
#include <cstring>

int main(int argc, char** argv)
{
    if (argc < 2) return std::printf("use: lr_harness <dump> [maxPasses [stallFail [stallWorst [tetChecker 0/1 [gradIters [colSlideMax [mark3 0/1]]]]]]]\n"), 2;
    plr::DumpCase D;
    if (!plr::loadCase(argv[1], D)) return std::printf("cannot read %s\n", argv[1]), 2;
    if (argc > 2) D.P.maxPasses = std::atoi(argv[2]);
    if (argc > 3) D.P.stallFail = std::atoi(argv[3]);
    if (argc > 4) D.P.stallWorst = std::atoi(argv[4]);
    if (argc > 5) D.P.tetChecker = std::atoi(argv[5]) != 0;
    if (argc > 6) D.P.gradIters = std::atoi(argv[6]);
    if (argc > 7) D.P.colSlideMax = std::atof(argv[7]);
    if (argc > 8 && std::atoi(argv[8]) != 0) // a dump written before v34 holds no mark 3: every sliding point taken as one
        for (char& c : D.fixed)
            if (c == 2) c = 3;
    unsetenv("PM_LR_DUMP");
    const auto t0 = std::chrono::steady_clock::now();
    const plr::Report R = plr::repair(D.pts, D.faces, D.owner, D.neigh, D.nCells, D.fixed, D.cons, D.bad, D.P, &D.slide);
    const double dt = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::uint64_t hsh = 1469598103934665603ULL;
    for (const plr::V& p : D.pts)
    {
        unsigned char b[sizeof(plr::V)];
        std::memcpy(b, &p, sizeof b);
        for (unsigned char c : b) hsh = (hsh ^ c) * 1099511628211ULL;
    }
    std::printf("points %zu faces %zu cells %d bad %zu cons %zu | region %lld cells, movable %lld, passes %d%s, kept moves %lld (%lld of whole columns), points moved %lld\n",
                D.pts.size(), D.faces.size(), D.nCells, D.bad.size(), D.cons.size(), R.regionCells, R.movablePoints, R.passes, R.stalled ? " (stopped: no progress)" : "", R.movesKept, R.columnMoves, R.pointsMoved);
    std::printf("faces beyond %d -> %d, invalid %d -> %d, worst %.6f -> %.6f, left %zu, undo %zu, maxSlide %.6g\n", R.facesBefore, R.facesAfter,
                R.invBefore, R.invAfter, R.worstBefore, R.worstAfter, R.left.size(), R.undo.size(), R.maxSlide);
    std::printf("hash %016llx  time %.3f s\n", (unsigned long long)hsh, dt);
    return 0;
}
