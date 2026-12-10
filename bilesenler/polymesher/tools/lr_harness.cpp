// lr_harness.cpp - dev: reruns one dumped [AUTO-BL] local-repair search (pm_localrepair.hpp) alone.
//   polyMesher with env PM_LR_DUMP=<file> writes <file> (first stage) and <file>.margin (margin stage); then
//   g++ -O2 -std=c++17 -fopenmp -I. tools/lr_harness.cpp -o lr_harness && ./lr_harness <file> [passes]
// The dump is binary in this machine's layout (same build machine only).
#include "pm_localrepair.hpp"
#include <chrono>
#include <cstdio>
#include <string>
using namespace plr;
struct Pt { double x, y, z; };
int main(int argc, char** argv)
{
    std::FILE* fp = std::fopen(argv[1], "rb");
    auto r = [&](void* d, size_t n) { if (std::fread(d, 1, n, fp) != n) { std::printf("short read\n"); std::exit(1); } };
    auto ri = [&]() { long long v; r(&v, sizeof v); return v; };
    std::vector<Pt> pts(ri());
    for (auto& p : pts) r(&p, 24);
    std::vector<std::vector<int>> faces(ri());
    for (auto& f : faces) { f.resize(ri()); r(f.data(), f.size() * 4); }
    std::vector<int> owner(ri()); r(owner.data(), owner.size() * 4);
    std::vector<int> neigh(ri()); r(neigh.data(), neigh.size() * 4);
    int nC = int(ri());
    std::vector<char> fixed(ri()); r(fixed.data(), fixed.size());
    std::vector<OrderCon> cons(ri()); r(cons.data(), cons.size() * sizeof(OrderCon));
    std::vector<int> bad(ri()); r(bad.data(), bad.size() * 4);
    Params P; r(&P, sizeof P);
    std::vector<std::pair<int, V>> sl(ri()); r(sl.data(), sl.size() * sizeof(sl[0]));
    std::unordered_map<int, V> slide(sl.begin(), sl.end());
    if (argc > 2) P.maxPasses = std::atoi(argv[2]);
    auto t0 = std::chrono::steady_clock::now();
    Report R = repair(pts, faces, owner, neigh, nC, fixed, cons, bad, P, &slide);
    double t = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::printf("movable %lld colours %d passes %d trials %lld kept %lld moved %lld | bad %d->%d inv %d->%d worst %.4f->%.4f | %.2fs\n", R.movablePoints, R.colours, R.passes,
                R.trials, R.movesKept, R.pointsMoved, R.facesBefore, R.facesAfter, R.invBefore, R.invAfter, R.worstBefore, R.worstAfter, t);
    // fingerprint of the result
    double h = 0;
    for (size_t i = 0; i < pts.size(); ++i) h += (i % 97 + 1) * (pts[i].x + 2 * pts[i].y + 3 * pts[i].z);
    std::printf("hash %.17g\n", h);
}
