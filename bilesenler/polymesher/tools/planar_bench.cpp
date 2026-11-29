// planar_bench.cpp - measures the PLANAR stage alone on a dump of its input (diagnostics; not part of polyMesher).
//   polyMesher with PM_PLANAR_DUMP=<file> writes the input of planarFaces; then
//   planar_bench case.cfg <file> [out.bin]   runs planarFaces with the cfg's settings (threads: PM_THREADS / cfg),
//   prints the PLANAR report, the timers and a 64-bit FNV hash of the result (points, faces, owner, neighbour);
//   out.bin: the result mesh in the same dump format (for comparisons).
// Build: g++ -O2 -std=c++17 -fopenmp tools/planar_bench.cpp -o pb -I. -I/usr/local/include /usr/local/lib/libgmsh.so.4.15 -Wl,-rpath,/usr/local/lib
#define main polymesher_main
#include "../polyMesher.cpp"
#undef main

static uint64_t fnv(uint64_t h, const void* p, size_t n)
{
    const unsigned char* b = static_cast<const unsigned char*>(p);
    for (size_t i = 0; i < n; ++i) h = (h ^ b[i]) * 1099511628211ULL;
    return h;
}
template <class T> static uint64_t fnvv(uint64_t h, const std::vector<T>& v) { return fnv(h, v.data(), v.size() * sizeof(T)); }

int main(int argc, char** argv)
{
    if (argc < 3) { std::fprintf(stderr, "usage: planar_bench case.cfg dump.bin [out.bin]\n"); return 2; }
    std::setvbuf(stdout, nullptr, _IOLBF, 0);
    Config cfg = readConfig(argv[1]);
    g_threads = cfg.threads;
    std::FILE* f = std::fopen(argv[2], "rb");
    if (!f) { std::fprintf(stderr, "cannot open %s\n", argv[2]); return 2; }
    auto ri = [&]() { int64_t v = 0; if (std::fread(&v, sizeof v, 1, f) != 1) throw std::runtime_error("short dump"); return v; };
    auto rv = [&](auto& v) { v.resize(size_t(ri())); if (!v.empty() && std::fread(v.data(), sizeof(v[0]), v.size(), f) != v.size()) throw std::runtime_error("short dump"); };
    auto rs = [&]() { std::string s(size_t(ri()), ' '); if (!s.empty()) std::fread(&s[0], 1, s.size(), f); return s; };
    if (ri() != 0x504c414e44554d50LL) throw std::runtime_error("not a PLANAR dump");
    PolyMesh pm;
    rv(pm.pts);
    std::vector<int> st, nd;
    rv(st), rv(nd);
    pm.faces.give(st, nd);
    rv(pm.owner), rv(pm.neigh);
    pm.nCells = int(ri());
    pm.patches.resize(size_t(ri()));
    for (Patch& p : pm.patches) p.name = rs(), p.type = rs(), p.start = int(ri()), p.size = int(ri()), p.partner = int(ri()), p.link = int(ri()), p.isMaster = ri() != 0;
    std::vector<char> fixedPts;
    std::vector<int> layer, column;
    rv(fixedPts), rv(layer), rv(column);
    std::fclose(f);
    std::printf("dump: %zu points, %zu faces, %d cells, threads %d\n", pm.pts.size(), pm.faces.size(), pm.nCells, ompThreads());
    const auto t0 = std::chrono::steady_clock::now();
    const double c0 = cpuSeconds();
    Quality q = checkQuality(pm, cfg.maxNonOrtho, cfg.maxSkewness);
    std::unique_ptr<QualityTracker> QS;
    PlanarInfo info;
    std::vector<PeriodicLink> links;
    const double tq = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    const ParProf ppA = parProf();
    const auto t1 = std::chrono::steady_clock::now();
    const double c1 = cpuSeconds();
    planarFaces(pm, links, cfg, cfg.facePlanarTol, cfg.optimizeSweeps > 0 ? cfg.planarSweeps : 0, cfg.planarSplit, cfg.planarMinPieceArea, !cfg.planarStrict,
                fixedPts, layer.empty() ? nullptr : &layer, layer.empty() ? nullptr : &column, q, info, &QS);

    const double tp = std::chrono::duration<double>(std::chrono::steady_clock::now() - t1).count(), cp = cpuSeconds() - c1;
    planarReport(info);
    uint64_t h = 1469598103934665603ULL;
    h = fnvv(h, pm.pts), h = fnvv(h, pm.faces.starts()), h = fnvv(h, pm.faces.nodes()), h = fnvv(h, pm.owner), h = fnvv(h, pm.neigh);
    std::printf("[BENCH] planar_s=%.3f cpu_s=%.3f (input quality %.3f s, cpu before %.3f) hash=%016llx faces=%zu nBad=%d\n", tp, cp, tq, c1 - c0,
                (unsigned long long)h, pm.faces.size(), q.nBadCells);
    {
        const ParProf& p = parProf();
        const double par = p.par - ppA.par, small = p.small - ppA.small;
        std::printf("[BENCH] parallel regions %.3f s (%ld), small regions %.3f s (%ld), outside %.3f s (PM_PROF only)\n", par, p.nPar - ppA.nPar, small,
                    p.nSmall - ppA.nSmall, tp - par - small);
    }
    printTimers(tp);
    if (argc > 3)
    {
        std::FILE* o = std::fopen(argv[3], "wb");
        auto wi = [&](int64_t v) { std::fwrite(&v, sizeof v, 1, o); };
        auto wv = [&](const auto& v) { wi(int64_t(v.size())); if (!v.empty()) std::fwrite(v.data(), sizeof(v[0]), v.size(), o); };
        wi(0x504c414e44554d50LL);
        wv(pm.pts), wv(pm.faces.starts()), wv(pm.faces.nodes()), wv(pm.owner), wv(pm.neigh), wi(pm.nCells);
        std::fclose(o);
    }
    return 0;
}
