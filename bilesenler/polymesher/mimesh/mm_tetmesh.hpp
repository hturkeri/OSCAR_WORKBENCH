// mimesh/mm_tetmesh.hpp - MiMesh hacim agi: sinir kurtarilmis Delaunay'den tet agina (MiMesh Faz 3c)
//
// Lisans: bagimsiz yazildi. Adimlar (ders kitabi Delaunay iyilestirmesi, Ruppert / Shewchuk cizgisinde, ozgun uygulama):
//   1. sinir noktalarinin Delaunay'i + yuzeyi degistirmeden sinir kurtarma (mm_tet.hpp)
//   2. alan ici / disi: her hacmin sinir ucgenlerinin ic yanindaki tetten baslayip korunan (girdi) yuzleri gecmeden yayilma
//   3. boyut alanina gore ic noktalar: cevrel yaricapi hedef boyun 0.8 katindan buyuk tetin cevrel merkezi, ayni hacimde ve
//      komsu noktalara yeterince uzaksa, kisitli Bowyer-Watson ile eklenir (bosluk sinir yuzunu gecmez); yeni nokta
//      kalmayana dek
//   4. cikti: alan ici tetler ve yeni noktalar (TetOutput), kalite ozeti (en kucuk dihedral aci)
// Kalite iyilestirme (ince tet / sliver giderme) sonraki adim.
#pragma once
#include "mm_tet.hpp"

#include <cmath>
#include <cstdlib>
#include <functional>
#include <map>
#include <random>
#include <array>
#include <unordered_map>
#include <unordered_set>

namespace pm { namespace mimesh {

struct TetMeshReport
{
    ConformityReport boundary;
    bool ok = false;
    std::string why;
    std::size_t tets = 0, newPoints = 0, passes = 0, unreached = 0;
    double minDihedral = 180, seconds = 0;
    std::size_t below5 = 0, below10 = 0, below20 = 0;
    std::size_t edgeFlips = 0, faceFlips = 0, moves = 0, splits = 0, odtRounds = 0;
    std::size_t chainBad = 0, chainFixed = 0; // sliverChain: tets below the limit after the single flips, removed by flip chains
    std::size_t wellCentred = 0; // tets whose circumcentre is inside with all barycentric coordinates >= 0.04 (polyMesher's dual rule)
    std::string odtStop; // why the ODT rounds ended early (empty: all rounds done or nothing to move)
};

// points on hash grids of doubling cell size (c0, 2 c0, 4 c0, ...): a query of radius r looks at the first level whose
// cell is at least r, so it visits 3^3 cells whatever r is (a single fine grid needs (2r/c0)^3 lookups, which in a
// far field with a large size and a fine surface is millions per query). Each level is one open-addressing table
// (cell -> first point, the points of a cell chained through 'next'): no allocation per cell or point. Queries may
// run on several threads at once while no point is added. 'extent' (> 0): the size of the domain; levels with cells
// beyond it are left out (they would hold every point in a cell or two).
struct MultiGrid
{
    double c0 = 1;
    struct Level
    {
        std::vector<std::uint64_t> key; // ~0: empty
        std::vector<int> head;
        std::size_t n = 0, mask = 0;
    };
    std::vector<Level> lv;
    std::vector<double> xyz; // the points (x, y, z per index)
    std::vector<int> next;   // per point and level: the next point of the same cell, -1
    MultiGrid(double cell, int levels, double extent = 0) : c0(std::max(cell, 1e-300))
    {
        int n = std::max(1, levels);
        if (extent > 0)
        {
            int need = 1;
            for (double c = c0; c < extent && need < n; c *= 2) ++need;
            n = need;
        }
        lv.resize(std::size_t(n));
        for (Level& g : lv) g.key.assign(64, ~std::uint64_t(0)), g.head.assign(64, -1), g.mask = 63;
    }
    static std::uint64_t key(long i, long j, long k) { return (std::uint64_t(i & 0x1fffff) << 42) | (std::uint64_t(j & 0x1fffff) << 21) | std::uint64_t(k & 0x1fffff); }
    static std::size_t hash(std::uint64_t k) { return std::size_t((k * 0x9E3779B97F4A7C15ull) >> 22); }
    static std::size_t find(const Level& g, std::uint64_t k) // the slot of cell k, or the empty slot it would take
    {
        std::size_t i = hash(k) & g.mask;
        while (g.key[i] != k && g.key[i] != ~std::uint64_t(0)) i = (i + 1) & g.mask;
        return i;
    }
    void add(const double* x)
    {
        const int id = int(xyz.size() / 3);
        xyz.insert(xyz.end(), x, x + 3);
        next.resize(next.size() + lv.size(), -1);
        double c = c0;
        for (std::size_t L = 0; L < lv.size(); ++L, c *= 2)
        {
            Level& g = lv[L];
            if (2 * (g.n + 1) > g.key.size())
            {
                Level big;
                big.key.assign(2 * g.key.size(), ~std::uint64_t(0)), big.head.assign(2 * g.key.size(), -1), big.mask = 2 * g.key.size() - 1, big.n = g.n;
                for (std::size_t i = 0; i < g.key.size(); ++i)
                    if (g.key[i] != ~std::uint64_t(0))
                    {
                        const std::size_t j = find(big, g.key[i]);
                        big.key[j] = g.key[i], big.head[j] = g.head[i];
                    }
                g = std::move(big);
            }
            const std::uint64_t k = key(long(std::floor(x[0] / c)), long(std::floor(x[1] / c)), long(std::floor(x[2] / c)));
            const std::size_t i = find(g, k);
            if (g.key[i] != k) g.key[i] = k, ++g.n;
            next[std::size_t(id) * lv.size() + L] = g.head[i], g.head[i] = id;
        }
    }
    // f(id, squared distance) for the points within r of x (and some beyond); stops when f returns true
    template <class F>
    bool any(const double* x, double r, F f) const
    {
        std::size_t L = 0;
        double c = c0;
        while (L + 1 < lv.size() && c < r) c *= 2, ++L;
        const Level& g = lv[L];
        const long reach = std::max(1L, long(std::ceil(r / c)));
        const long gi = long(std::floor(x[0] / c)), gj = long(std::floor(x[1] / c)), gl = long(std::floor(x[2] / c));
        for (long i = gi - reach; i <= gi + reach; ++i)
            for (long j = gj - reach; j <= gj + reach; ++j)
                for (long l = gl - reach; l <= gl + reach; ++l)
                {
                    const std::uint64_t k = key(i, j, l);
                    const std::size_t at = find(g, k);
                    if (g.key[at] != k) continue;
                    for (int id = g.head[at]; id >= 0; id = next[std::size_t(id) * lv.size() + L])
                    {
                        const double* q = &xyz[3 * std::size_t(id)];
                        const double d2 = (q[0] - x[0]) * (q[0] - x[0]) + (q[1] - x[1]) * (q[1] - x[1]) + (q[2] - x[2]) * (q[2] - x[2]);
                        if (f(id, d2)) return true;
                    }
                }
        return false;
    }
};

// is there a point i with |x - x_i| < f (hx + h_i)? The points lie on one MultiGrid per class of sizes h_i (factor 2), so
// the radius a query looks through is bounded by the largest size of the class, not of all points. (With one grid, a far
// field of 150 mm around a wall of 1 mm made every query near the wall read all wall points within 70 mm: the 35-layer
// aircraft did not leave the lattice step.) Queries may run on several threads.
struct SizedPointSearch
{
    struct Class
    {
        double hMax = 0;
        std::vector<int> pt;
        MultiGrid grid{1.0, 1};
    };
    std::vector<Class> cls;
    const std::vector<double>& h;
    double f;
    // the first n points of xyz with their sizes h (kept by reference); extent: the size of the domain
    SizedPointSearch(const std::vector<double>& xyz, std::size_t n, const std::vector<double>& h_, double f_, double extent) : h(h_), f(f_)
    {
        std::map<int, Class> m;
        for (std::size_t i = 0; i < n; ++i)
        {
            int e = 0;
            std::frexp(std::max(h[i], 1e-300), &e);
            Class& c = m[e];
            c.hMax = std::max(c.hMax, h[i]), c.pt.push_back(int(i));
        }
        for (auto& [e, c] : m)
        {
            c.grid = MultiGrid(std::max(f * c.hMax, 1e-300), 20, extent); // (no query of the class is smaller)
            for (int i : c.pt) c.grid.add(&xyz[3 * std::size_t(i)]);
            cls.push_back(std::move(c));
        }
    }
    bool nearPoint(const double* x, double hx, std::size_t* seen = nullptr) const // seen: counts the points looked at
    {
        for (const Class& c : cls)
            if (c.grid.any(x, f * (hx + c.hMax), [&](int k, double d2) {
                    if (seen) ++*seen;
                    const double r = f * (hx + h[std::size_t(c.pt[std::size_t(k)])]);
                    return d2 < r * r;
                }))
                return true;
        return false;
    }
};

namespace tetdetail
{
inline void circumcenter(const double* a, const double* b, const double* c, const double* d, double* cc, double& r)
{
    const double ba[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]}, ca[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]}, da[3] = {d[0] - a[0], d[1] - a[1], d[2] - a[2]};
    const double lb = ba[0] * ba[0] + ba[1] * ba[1] + ba[2] * ba[2], lc = ca[0] * ca[0] + ca[1] * ca[1] + ca[2] * ca[2], ld = da[0] * da[0] + da[1] * da[1] + da[2] * da[2];
    const double cx[3] = {ca[1] * da[2] - ca[2] * da[1], ca[2] * da[0] - ca[0] * da[2], ca[0] * da[1] - ca[1] * da[0]};
    const double dx[3] = {da[1] * ba[2] - da[2] * ba[1], da[2] * ba[0] - da[0] * ba[2], da[0] * ba[1] - da[1] * ba[0]};
    const double bx[3] = {ba[1] * ca[2] - ba[2] * ca[1], ba[2] * ca[0] - ba[0] * ca[2], ba[0] * ca[1] - ba[1] * ca[0]};
    const double den = 2 * (ba[0] * cx[0] + ba[1] * cx[1] + ba[2] * cx[2]);
    if (den == 0)
    {
        cc[0] = cc[1] = cc[2] = 0, r = 1e300;
        return;
    }
    double o[3];
    for (int k = 0; k < 3; ++k) o[k] = (lb * cx[k] + lc * dx[k] + ld * bx[k]) / den;
    for (int k = 0; k < 3; ++k) cc[k] = a[k] + o[k];
    r = std::sqrt(o[0] * o[0] + o[1] * o[1] + o[2] * o[2]);
}
// smallest dihedral angle of a tet, degrees
inline double minDihedral(const double* p0, const double* p1, const double* p2, const double* p3)
{
    const double* P[4] = {p0, p1, p2, p3};
    double n[4][3];
    for (int i = 0; i < 4; ++i)
    {
        const double* a = P[Delaunay3::F[i][0]];
        const double* b = P[Delaunay3::F[i][1]];
        const double* c = P[Delaunay3::F[i][2]];
        const double u[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]}, w[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]};
        n[i][0] = u[1] * w[2] - u[2] * w[1], n[i][1] = u[2] * w[0] - u[0] * w[2], n[i][2] = u[0] * w[1] - u[1] * w[0];
        const double l = std::sqrt(n[i][0] * n[i][0] + n[i][1] * n[i][1] + n[i][2] * n[i][2]);
        if (l > 0)
            for (double& x : n[i]) x /= l;
    }
    double best = 180;
    for (int i = 0; i < 4; ++i)
        for (int j = i + 1; j < 4; ++j)
        {
            // interior dihedral angle between faces i and j = pi - angle between their (consistently oriented) normals
            const double c = std::max(-1.0, std::min(1.0, n[i][0] * n[j][0] + n[i][1] * n[j][1] + n[i][2] * n[j][2]));
            best = std::min(best, 180.0 - std::acos(c) * 57.29577951308232);
        }
    return best;
}
} // namespace tetdetail

// region of every tet slot: index into in.volumes, -1 outside; false if two volumes meet without a protected face
inline bool classifyTets(Delaunay3& dt, const TetInput& in, std::vector<int>& region, std::size_t& unreached)
{
    region.assign(dt.slots(), -1);
    std::map<int, std::vector<int>> trisOfFace;
    for (std::size_t t = 0; t < in.triFace.size(); ++t) trisOfFace[in.triFace[t]].push_back(int(t));
    std::vector<int> todo;
    bool ok = true;
    unreached = 0;
    for (std::size_t vi = 0; vi < in.volumes.size(); ++vi)
    {
        bool seeded = false;
        for (auto& [f, outward] : in.volumes[vi].faces)
            for (int t : trisOfFace[f])
            {
                int a = in.tri[std::size_t(3 * t)], b = in.tri[std::size_t(3 * t + 1)], c = in.tri[std::size_t(3 * t + 2)];
                if (!outward) std::swap(b, c);
                // outward (a, b, c): the inner tet has its fourth vertex d with orient3d(a, b, c, d) > 0
                for (int T : dt.star(a))
                {
                    int d = -1, hit = 0;
                    for (int i = 0; i < 4; ++i)
                    {
                        const int v = dt.vert(T, i);
                        if (v == b || v == c) ++hit;
                        else if (v != a) d = v;
                    }
                    if (hit != 2 || d < 0) continue;
                    if (pred::orient3d(dt.point(a), dt.point(b), dt.point(c), dt.point(d)) > 0)
                    {
                        if (region[std::size_t(T)] >= 0 && region[std::size_t(T)] != int(vi)) ok = false;
                        if (region[std::size_t(T)] < 0) region[std::size_t(T)] = int(vi), todo.push_back(T);
                        seeded = true;
                    }
                }
                if (seeded) break; // one seed per face is enough: the flood reaches the rest
            }
        if (!seeded) ++unreached;
    }
    for (std::size_t k = 0; k < todo.size(); ++k)
    {
        const int t = todo[k], r = region[std::size_t(t)];
        for (int i = 0; i < 4; ++i)
        {
            const int u = dt.nbr(t, i);
            if (u < 0 || region[std::size_t(u)] == r) continue; // same region already: nothing to do on either branch below
            int f[3];
            for (int j = 0; j < 3; ++j) f[j] = dt.vert(t, Delaunay3::F[i][j]);
            if (dt.isProtectedFace(f[0], f[1], f[2])) continue;
            if (region[std::size_t(u)] < 0) region[std::size_t(u)] = r, todo.push_back(u);
            else if (region[std::size_t(u)] != r) ok = false;
        }
    }
    return ok;
}

// region[] is what classifyTets would give when it was one before and every new tet took the region of the tets it
// replaced: no two neighbours of different regions without a protected face between them (the flood's rule), on all
// threads. The reservation rounds carry the regions along (Delaunay3::resRound, carry); this is their check.
inline bool regionsConsistent(const Delaunay3& dt, const std::vector<int>& region, int threads)
{
    (void)threads;
    if (region.size() < dt.slots()) return false;
    long bad = 0;
#pragma omp parallel for schedule(static) reduction(+ : bad) num_threads(std::max(1, threads))
    for (long tt = 0; tt < long(dt.slots()); ++tt)
    {
        const int t = int(tt);
        if (!dt.alive(t)) continue;
        for (int i = 0; i < 4; ++i)
        {
            const int u = dt.nbr(t, i);
            if (u < 0 || region[std::size_t(u)] == region[std::size_t(t)]) continue;
            if (!dt.isProtectedFace(dt.vert(t, Delaunay3::F[i][0]), dt.vert(t, Delaunay3::F[i][1]), dt.vert(t, Delaunay3::F[i][2]))) ++bad;
        }
    }
    return bad == 0;
}

// Options. For polyMesher's polyhedral dual (dual point = circumcentre when it is well inside the tet) a Delaunay mesh
// with well-centred tets is wanted: ODT smoothing of the inner points with a fresh Delaunay after each round, and no
// quality flips (they break the Delaunay property, so the circumcentres stop being Voronoi points).
struct TetMeshOptions
{
    double refine = 0.8;    // a tet is refined when its circumradius exceeds refine x the target size
    int odtRounds = 0;      // ODT rounds (inner point moves + new Delaunay)
    bool odtInPlace = false; // ODT moves in place + Lawson flips (no new Delaunay, no recovery) instead of a rebuild
    int odtInner = 1;       // ODT moves per round on the round's connectivity (one Delaunay rebuild per round)
    bool qualityFlips = true; // flips / moves / sliver splits of Delaunay3::improve (not Delaunay afterwards)
    double sliverSplit = 0.1;  // ODT rounds: slivers of four surface points below this quality get a point at their centroid
    int fill = 0;              // 1: inner points at once from a size-graded cell grid, one new Delaunay (then refinement)
    double latticeScale = 1.0; // fill 1: cell side = latticeScale x size
    int blocks = 1;  // > 1: parallel insertion in this many fixed spatial blocks (Delaunay3::insertBatch); 1: one by one in BRIO order (faster, see ownTets)
    int threads = 1; // threads of the parallel parts (the mesh does not depend on it)
    bool fillInsert = true;    // fill 1: grid points inserted into the recovered mesh (else one new Delaunay + recovery)
    int fillRefinePasses = 2;  // fill 1: circumcentre refinement passes after the grid (the gaps by the boundary)
    double latticeGap = 0.6;   // fill 1: no point closer than latticeGap x (mean of the two sizes) to a boundary point
    double sliverFix = 0;      // without qualityFlips: flips / moves on the tets below this quality only (local, after ODT)
    double flatSplit = 0;      // without qualityFlips: > 0: a tet of four fixed points below this quality (flat) gets a point at its centroid
    double sliverChain = 0;    // without qualityFlips: > 0: tets still below this SHAPE (Delaunay3::shape, the caller's measure) after sliverFix: chains of ring re-triangulations (Delaunay3::chainFix)
    int sliverChainDepth = 3;  // sliverChain: steps a chain may take after its first one
    double sliverEmbeddedBelow = 1e300; // sliverChain: a sliver with an embedded input point (on no boundary triangle) is repaired only below this shape
    double sliverRingBelow = 1e300; // sliverRingSplit: only the slivers below this shape get a point (the others stay)
    double sliverRingSplit = 0; // sliverChain: > 0: a sliver the chains leave gets a point inside the ring of one of its edges when every new tet is above this shape
    // sliverChain: > 0: a sliver held by a short protected edge (two boundary nodes far closer than the size around
    // them) that is still below this shape after the steps above gets a point beside that edge when the tets it
    // makes are better than the ones it removes (Delaunay3::needleSplit; docs/tet_rezervasyon.md, section 5)
    double sliverNeedleSplit = 0;
    // grid points and refinement points go in by reservation rounds on all threads (Delaunay3::resRound; the same mesh
    // for every thread count). false (or MIMESH_TET_REZERV=0): the grid by 'blocks', the refinement one by one.
    // Off unless asked for (MIMESH_TET_REZERV=1): the mesh is another one of the same tet quality, and the coarse
    // Aerojet cases pass their limits downstream (sliver repair, layer join repair) with the old mesh only - as they
    // do with no other insertion order of the old path either (docs/tet_rezervasyon.md)
    bool reserve = false;
    int reserveWindow = 2048; // refinement: candidates per round (in the order of their circumradius)
};

struct ChainTotals
{
    std::size_t bad = 0, left = 0, moves = 0, fixed = 0, flips = 0, splits = 0, needles = 0;
};
inline TetMeshReport meshTets(const TetInput& in, TetOutput& out, const TetMeshOptions& opt = TetMeshOptions())
{
    TetMeshReport rep;
    const auto t0 = std::chrono::steady_clock::now();
    const bool zaman = std::getenv("MIMESH_TET_ZAMAN") != nullptr;
    bool reserve = opt.reserve;
    bool reserveFill = reserve, reserveRefine = reserve; // MIMESH_TET_REZERV: 0 neither, 1 both, 2 the fill only, 3 the refinement only
    if (const char* e = std::getenv("MIMESH_TET_REZERV")) reserveFill = std::atoi(e) == 1 || std::atoi(e) == 2, reserveRefine = std::atoi(e) == 1 || std::atoi(e) == 3;
    int resWindow = std::max(16, opt.reserveWindow), resGrow = 8;
    if (const char* e = std::getenv("MIMESH_TET_REZERV_PENCERE")) resWindow = std::max(16, std::atoi(e));
    if (const char* e = std::getenv("MIMESH_TET_REZERV_BUYUME")) resGrow = std::max(1, std::atoi(e));
    static const bool carryRegions = [] { const char* e = std::getenv("MIMESH_TET_BOLGE_TASI"); return !(e && e[0] == '0'); }();
    bool resInheritAll = false;
    if (const char* e = std::getenv("MIMESH_TET_REZERV_BOLGE")) resInheritAll = std::atoi(e) != 0;
    auto resLine = [&](const char* w, const Delaunay3& d) {
        const Delaunay3::ResStats& r = d.resStats();
        if (zaman)
            std::fprintf(stderr, "  [tet] %s rezervasyon: %zu tur, %zu deneme -> %zu eklendi, %zu sonraya, %zu reddedildi, %zu yuruyus, %zu suzgec, %zu yakin; sure: bosluk %.3f, rezerv %.3f, sayim %.3f, ekleme %.3f, ipucu %.3f\n",
                         w, r.rounds, r.probes, r.inserted, r.later, r.refused, r.noWalk, r.filtered, r.vetoed, r.tProbe, r.tReserve, r.tCount, r.tCommit, r.tHint);
        if (zaman && r.inserted) std::fprintf(stderr, "    [rezerv] eklenen nokta basina bosluk %.1f tet, yeni %.1f tet\n", double(r.cavTets) / double(r.inserted), double(r.newTets) / double(r.inserted));
        if (zaman) d.resDiag();
    };
    auto TP = t0;
    double CP = double(std::clock()) / CLOCKS_PER_SEC;
    auto phase = [&](const char* w) {
        if (!zaman) return;
        const auto n = std::chrono::steady_clock::now();
        const double c = double(std::clock()) / CLOCKS_PER_SEC; // islemci suresi (butun is parcaciklari): yuklu makinede duvar suresi yaniltir
        long hwm = 0; // surecin o ana kadarki bellek tepesi (Linux: /proc/self/status VmHWM, kB)
        if (FILE* f = std::fopen("/proc/self/status", "r"))
        {
            char line[256];
            while (std::fgets(line, sizeof line, f))
                if (std::sscanf(line, "VmHWM: %ld", &hwm) == 1) break;
            std::fclose(f);
        }
        std::fprintf(stderr, "  [tet] %-12s %.3f s  (islemci %.3f; bellek tepesi %ld MB)\n", w, std::chrono::duration<double>(n - TP).count(), c - CP, hwm / 1024);
        TP = n, CP = c;
    };
    Delaunay3 dt(in.xyz);
    phase("delaunay");
    rep.boundary = harvestConformity(in, dt, false, true);
    phase("sinir");
    const ConformityReport& b = rep.boundary;
    if (b.edgeStuck + b.edgeCol + b.faceStuck + b.faceCol > 0 || !b.structureAfter)
    {
        rep.why = "sinir kurtarilamadi (kenar: " + std::to_string(b.edgeStuck) + " takili, " + std::to_string(b.edgeCol) + " ici nokta; yuz: " +
                  std::to_string(b.faceStuck) + " takili, " + std::to_string(b.faceCol) + " ici nokta" + (b.structureAfter ? "" : "; yapi bozuk") + ")";
        for (auto& v : in.volumes) out.failures.push_back({v.tag, "sinir_kurtarma", 0, 0, 0, rep.why});
        return rep;
    }
    dt.staticFilter(); // static bound of the walk / cavity orient3d calls from here on (same answers; mm_predicates.hpp)
    // Steiner points of the boundary recovery keep their place in the ODT rounds: a recovered edge or face may need them
    std::vector<char> pinned(in.numPoints() + 4 + dt.numSteiner(), 0);
    std::fill(pinned.begin() + std::ptrdiff_t(in.numPoints() + 4), pinned.end(), char(1));
    // In the in-place rounds (odtInPlace) the connectivity is kept (a move keeps the star positive, the flips do not
    // cross a protected edge or face), so a recovered edge or face does not depend on where its Steiner point is: the
    // recovery points move there like the other inner points, and in the sliver moves below (they are placed a
    // fraction of an edge off the surface; kept there they hold thin tets beside the wall, a row of them along one
    // edge holds flat ones). Off by default (no gain measured on the layered Aerojet inputs); MIMESH_TET_STEINER_SERBEST=1: on.
    static const bool freeSteiner = [] { const char* e = std::getenv("MIMESH_TET_STEINER_SERBEST"); return e && e[0] == '1'; }();
    // ODT target of a tet with a fixed point (boundary node, embedded seed; a pinned Steiner point): its centroid
    // instead of its circumcentre (Chen and Holst 2011: the circumcentres of the tets on the boundary lie outside or
    // far off, they draw the inner points beside the boundary to it and squash those tets).
    // Off by default (no gain measured; it changes every mesh). MIMESH_TET_ODT_SINIR=1: on.
    static const bool odtBoundaryCentroid = [] { const char* e = std::getenv("MIMESH_TET_ODT_SINIR"); return e && e[0] == '1'; }();
    // target size: the size function, else the mean boundary edge length
    double meanEdge = 0;
    std::size_t ne = 0;
    for (std::size_t t = 0; 3 * t + 2 < in.tri.size(); ++t)
        for (int k = 0; k < 3; ++k)
        {
            const double* A = &in.xyz[std::size_t(3 * in.tri[3 * t + std::size_t(k)])];
            const double* B = &in.xyz[std::size_t(3 * in.tri[3 * t + std::size_t((k + 1) % 3)])];
            meanEdge += std::sqrt((A[0] - B[0]) * (A[0] - B[0]) + (A[1] - B[1]) * (A[1] - B[1]) + (A[2] - B[2]) * (A[2] - B[2])), ++ne;
        }
    meanEdge = ne ? meanEdge / double(ne) : 1.0;
    auto size = [&](const double* x) {
        double h = in.size ? in.size(x[0], x[1], x[2]) : meanEdge;
        if (!(h > 0) || h > 1e20) h = meanEdge;
        return h;
    };
    // size of a tet: the mean of the sizes at its vertices (each vertex evaluates the size function once; the size
    // function of polyMesher is a search over the surface nodes)
    std::vector<double> hv;
    std::vector<int> region;
    if (!classifyTets(dt, in, region, rep.unreached))
    {
        rep.why = "hacimler korunan yuz olmadan birbirine degiyor";
        for (auto& v : in.volumes) out.failures.push_back({v.tag, "alan_ayrimi", 0, 0, 0, rep.why});
        return rep;
    }
    // fill 1: the inner points at once. Cells of side ~latticeScale x size (a cell larger than that is cut in n^3,
    // n = ceil(side / (latticeScale x size at its centre))), one jittered point per cell, kept if it is inside a volume
    // (walk in the boundary-only mesh) and not too close to a boundary point; then one Delaunay of all the points
    if (opt.fill == 1)
    {
        const std::size_t nIn = in.numPoints();
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (std::size_t i = 0; i < nIn; ++i)
            for (int k = 0; k < 3; ++k) lo[k] = std::min(lo[k], in.xyz[3 * i + std::size_t(k)]), hi[k] = std::max(hi[k], in.xyz[3 * i + std::size_t(k)]);
        // the size at every boundary point first (the leaves read them from several threads)
        if (hv.size() < dt.numAllPoints()) hv.resize(dt.numAllPoints(), -1.0);
#pragma omp parallel for schedule(dynamic, 1024) num_threads(std::max(1, opt.threads))
        for (long i = 0; i < long(nIn); ++i) hv[std::size_t(i)] = size(dt.point(int(i)));
        const SizedPointSearch wall(in.xyz, nIn, hv, 0.5 * opt.latticeGap, std::max({hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]}));
        int hint0 = -1;
        for (std::size_t t = 0; t < dt.slots() && hint0 < 0; ++t)
            if (dt.alive(int(t)) && region[t] >= 0) hint0 = int(t);
        const double L = std::max({hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]}) * 1.001;
        const double minSide = 1e-4 * L;
        // a cell is cut in n^3 (n = ceil(side / (latticeScale x size at its centre))); one much larger than the size
        // at its centre is halved (octree): the size grows away from the surface, so cutting it straight into n^3
        // cells of the centre size would fill a far field with them
        auto cuts = [&](const std::array<double, 4>& C) {
            const double c[3] = {C[0], C[1], C[2]};
            int n = int(std::ceil(C[3] / (opt.latticeScale * size(c)) - 1e-9));
            if (n > 4) n = 2;
            return (n > 1 && C[3] > minSide) ? n : 1;
        };
        auto children = [&](const std::array<double, 4>& C, int n, std::vector<std::array<double, 4>>& out) {
            const double sd = C[3], s2 = sd / n;
            for (int i = 0; i < n; ++i)
                for (int j = 0; j < n; ++j)
                    for (int k = 0; k < n; ++k)
                        out.push_back({C[0] - sd / 2 + (i + 0.5) * s2, C[1] - sd / 2 + (j + 0.5) * s2, C[2] - sd / 2 + (k + 0.5) * s2, s2});
        };
        // tasks: the cells of the first levels (the same list for every thread count), each one a subtree with its
        // own random sequence; the points are joined in task order, so the result does not depend on the threads
        std::vector<std::array<double, 4>> tasks{{(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2, L}};
        std::size_t nCells = 0;
        for (int level = 0; level < 6 && tasks.size() < 512; ++level)
        {
            std::vector<std::array<double, 4>> next;
            bool split = false;
            for (auto& C : tasks)
            {
                const int n = cuts(C);
                if (n > 1) children(C, n, next), split = true, ++nCells;
                else next.push_back(C);
            }
            tasks.swap(next);
            if (!split) break;
        }
        // a start tet for each task's walks: a tet of the boundary point nearest its centre (among a sample)
        std::vector<int> vt(nIn, -1);
        for (std::size_t t = 0; t < dt.slots(); ++t)
            if (dt.alive(int(t)) && t < region.size() && region[t] >= 0)
                for (int i = 0; i < 4; ++i)
                {
                    const int v = dt.vert(int(t), i);
                    if (v >= 0 && std::size_t(v) < nIn && vt[std::size_t(v)] < 0) vt[std::size_t(v)] = int(t);
                }
        std::vector<int> sample;
        for (std::size_t i = 0; i < nIn; i += std::max<std::size_t>(1, nIn / 4096))
            if (vt[i] >= 0) sample.push_back(int(i));
        std::vector<int> start(tasks.size(), hint0);
#pragma omp parallel for schedule(dynamic, 8) num_threads(std::max(1, opt.threads))
        for (long ti = 0; ti < long(tasks.size()); ++ti)
        {
            double best = 1e300;
            for (int v : sample)
            {
                const double* q = &in.xyz[3 * std::size_t(v)];
                const auto& C = tasks[std::size_t(ti)];
                const double d2 = (q[0] - C[0]) * (q[0] - C[0]) + (q[1] - C[1]) * (q[1] - C[1]) + (q[2] - C[2]) * (q[2] - C[2]);
                if (d2 < best) best = d2, start[std::size_t(ti)] = vt[std::size_t(v)];
            }
        }
        std::vector<std::vector<double>> tpts(tasks.size());
        std::vector<std::vector<int>> ttet(tasks.size()); // the tet that holds each point (the start of its walk in the fill)
        std::vector<std::size_t> tcells(tasks.size(), 0);
#pragma omp parallel for schedule(dynamic, 1) num_threads(std::max(1, opt.threads))
        for (long ti = 0; ti < long(tasks.size()); ++ti)
        {
            std::mt19937 rng(std::uint32_t(7 + 7919 * ti));
            std::uniform_real_distribution<double> U(-0.15, 0.15);
            std::uint64_t wr = 0x9E3779B97F4A7C15ull ^ std::uint64_t(ti + 1);
            const int h0 = start[std::size_t(ti)];
            int hint = h0;
            auto& pts = tpts[std::size_t(ti)];
            auto& ptet = ttet[std::size_t(ti)];
            std::size_t& nc = tcells[std::size_t(ti)];
            std::vector<std::array<double, 4>> stack{tasks[std::size_t(ti)]}, kids;
            while (!stack.empty())
            {
                const auto C = stack.back();
                stack.pop_back();
                ++nc;
                const int n = cuts(C);
                if (n > 1)
                {
                    kids.clear(), children(C, n, kids);
                    stack.insert(stack.end(), kids.rbegin(), kids.rend()); // depth first, in the serial order
                    continue;
                }
                const double sd = C[3];
                const double x[3] = {C[0] + U(rng) * sd, C[1] + U(rng) * sd, C[2] + U(rng) * sd};
                if (x[0] < lo[0] || x[1] < lo[1] || x[2] < lo[2] || x[0] > hi[0] || x[1] > hi[1] || x[2] > hi[2]) continue;
                int T = dt.walkConst(x, hint, wr);
                if (T < 0 && hint != h0) T = dt.walkConst(x, h0, wr);
                if (T < 0 || std::size_t(T) >= region.size() || region[std::size_t(T)] < 0) continue;
                hint = T;
                const double hx = size(x);
                // (a boundary point closer than latticeGap x the mean of the two sizes)
                if (!wall.nearPoint(x, hx)) pts.insert(pts.end(), x, x + 3), ptet.push_back(T);
            }
        }
        std::vector<double> pts;
        std::vector<int> ptsTet;
        for (std::size_t ti = 0; ti < tasks.size(); ++ti)
            pts.insert(pts.end(), tpts[ti].begin(), tpts[ti].end()), ptsTet.insert(ptsTet.end(), ttet[ti].begin(), ttet[ti].end()), nCells += tcells[ti];
        phase("izgara");
        if (zaman) std::fprintf(stderr, "  [tet] izgara: %zu hucre, %zu nokta\n", nCells, pts.size() / 3);
        if (opt.fillInsert)
        {
            // the grid points go into the recovered mesh one by one (protected faces and edges stay; no new Delaunay,
            // no recovery): in the cell order, which is spatially coherent
            std::size_t added = 0;
            bool regionCarried = false; // the regions came along with the insertions (no flood needed afterwards)
            if (reserveFill)
            {
                // reservation rounds on all threads (the same mesh for every thread count); only the inserted points
                // enter the point array
                std::vector<int> vertexOf;
                std::size_t oneByOne = 0;
                const auto bs = dt.insertReserved(pts, ptsTet, vertexOf, opt.threads, resGrow, &region, oneByOne);
                added = bs.inserted;
                resLine("izgara", dt);
                regionCarried = oneByOne == 0;
            }
            else if (opt.blocks > 1)
            {
                // parallel: fixed spatial blocks (the same mesh for every thread count); a point that is not
                // inserted stays an unused entry of the point array (removed from the output)
                std::vector<int> ids;
                for (std::size_t i = 0; 3 * i + 2 < pts.size(); ++i) ids.push_back(dt.addPoint(pts[3 * i], pts[3 * i + 1], pts[3 * i + 2]));
                std::vector<char> ok;
                const auto bs = dt.insertBatch(ids, ok, opt.blocks, opt.threads);
                added = bs.inserted;
                if (zaman) std::fprintf(stderr, "  [tet] izgara blok: %zu nokta, ertelenen %zu (%zu tur; yuruyus %zu, bosluk %zu, yuva %zu), %.3f s\n", bs.points, bs.deferred1, bs.deferred2, dt.stats().deferWalk, dt.stats().deferCavity, dt.stats().deferSlots, bs.seconds);
            }
            else
            {
                // one by one, in BRIO order: random rounds of doubling size (fixed seed), each round in the cell order
                // (spatially coherent). In the plain cell order every point lies on the front between the filled and
                // the empty part of the volume, where the tets of the boundary-only mesh span the domain: its cavity
                // is large every time. A random first round breaks those tets up everywhere at once.
                const std::size_t n = pts.size() / 3;
                std::vector<std::size_t> perm(n);
                for (std::size_t i = 0; i < n; ++i) perm[i] = i;
                std::mt19937_64 rr(0x5EED);
                for (std::size_t i = n; i > 1; --i) std::swap(perm[i - 1], perm[std::size_t(rr() % i)]);
                std::vector<std::size_t> cut{n};
                while (cut.back() > 64) cut.push_back(cut.back() / 2);
                cut.push_back(0);
                std::reverse(cut.begin(), cut.end());
                for (std::size_t j = 0; j + 1 < cut.size(); ++j)
                {
                    std::sort(perm.begin() + long(cut[j]), perm.begin() + long(cut[j + 1]));
                    for (std::size_t q = cut[j]; q < cut[j + 1]; ++q)
                    {
                        const std::size_t i = perm[q];
                        if (dt.addSteiner(pts[3 * i], pts[3 * i + 1], pts[3 * i + 2]) >= 0) ++added;
                    }
                }
            }
            dt.sortTetsSpatially(opt.threads, regionCarried ? &region : nullptr); // the tets in spatial order (classified again just below)
            if (!(regionCarried && regionsConsistent(dt, region, opt.threads)) && !classifyTets(dt, in, region, rep.unreached))
            {
                rep.why = "izgarada alan ayrimi bozuldu";
                return rep;
            }
            if (zaman) std::fprintf(stderr, "  [tet] izgara eklendi: %zu\n", added);
        }
        else
        {
        // one Delaunay of boundary + recovery Steiner + grid points
        std::vector<double> ext = in.xyz;
        std::vector<char> pin2(nIn, 0);
        for (std::size_t v = nIn + 4; v < dt.numAllPoints(); ++v)
        {
            const double* p = dt.point(int(v));
            ext.insert(ext.end(), p, p + 3), pin2.push_back(1);
        }
        ext.insert(ext.end(), pts.begin(), pts.end());
        pin2.resize(ext.size() / 3, 0);
        TetInput in2 = in;
        in2.xyz = ext;
        Delaunay3 d2(in2.xyz);
        const ConformityReport b2 = harvestConformity(in2, d2, false, true);
        std::vector<int> reg2;
        std::size_t un2 = 0;
        if (b2.edgeStuck + b2.edgeCol + b2.faceStuck + b2.faceCol == 0 && b2.structureAfter && classifyTets(d2, in2, reg2, un2) && !un2)
        {
            pin2.resize(d2.numPoints() + 4, char(0));
            pin2.resize(d2.numPoints() + 4 + d2.numSteiner(), char(1));
            pinned.swap(pin2);
            dt = std::move(d2), region.swap(reg2);
            hv.clear();
        }
        else if (zaman)
            std::fprintf(stderr, "  [tet] izgara agi kurtarilamadi, inceltmeyle devam\n");
        }
        phase("izgara_dt");
    }
    // refinement by circumcenters
    for (int pass = 0; pass < (opt.fill == 1 ? opt.fillRefinePasses : 40); ++pass)
    {
        struct Cand
        {
            double r, x[3], h;
            int region, tet, v0;
        };
        std::vector<Cand> cand;
        auto TR = std::chrono::steady_clock::now();
        auto tr = [&](const char* w) {
            if (!zaman) return;
            const auto n = std::chrono::steady_clock::now();
            std::fprintf(stderr, "    [inceltme %d] %-10s %.3f\n", pass, w, std::chrono::duration<double>(n - TR).count());
            TR = n;
        };
        // the sizes of the new points at once, on all threads (the size function is thread safe)
        if (hv.size() < dt.numAllPoints()) hv.resize(dt.numAllPoints(), -1.0);
#pragma omp parallel for schedule(dynamic, 1024) num_threads(std::max(1, opt.threads))
        for (long v = 0; v < long(hv.size()); ++v)
            if (hv[std::size_t(v)] < 0 && !(v >= long(in.numPoints()) && v < long(in.numPoints()) + 4)) hv[std::size_t(v)] = size(dt.point(int(v)));
        // (the candidates of fixed pieces of the slot range on all threads, joined in slot order: the list of one thread)
        {
            const std::size_t PC = 16384, nPc = (dt.slots() + PC - 1) / PC;
            std::vector<std::vector<Cand>> part(nPc);
            auto hOf = [&](int v) { return hv[std::size_t(v)] < 0 ? size(dt.point(v)) : hv[std::size_t(v)]; };
#pragma omp parallel for schedule(dynamic, 4) num_threads(std::max(1, opt.threads))
            for (long pc = 0; pc < long(nPc); ++pc)
                for (std::size_t t = std::size_t(pc) * PC; t < std::min(dt.slots(), (std::size_t(pc) + 1) * PC); ++t)
                {
                    if (!dt.alive(int(t)) || region[t] < 0) continue;
                    const double *a = dt.point(dt.vert(int(t), 0)), *b2 = dt.point(dt.vert(int(t), 1)), *c = dt.point(dt.vert(int(t), 2)), *d = dt.point(dt.vert(int(t), 3));
                    Cand k;
                    tetdetail::circumcenter(a, b2, c, d, k.x, k.r);
                    k.h = (hOf(dt.vert(int(t), 0)) + hOf(dt.vert(int(t), 1)) + hOf(dt.vert(int(t), 2)) + hOf(dt.vert(int(t), 3))) / 4;
                    k.region = region[t], k.tet = int(t), k.v0 = dt.vert(int(t), 0);
                    if (!(k.r > opt.refine * k.h)) continue;
                    // a circumcentre far outside its tet (a flat tet: the centre is many edge lengths away) is not a point
                    // that refines this tet; it is skipped (it also costs a long walk)
                    double e2 = 0, m[3];
                    const double* X[4] = {a, b2, c, d};
                    for (int q = 0; q < 3; ++q) m[q] = (a[q] + b2[q] + c[q] + d[q]) / 4;
                    for (int i = 0; i < 4; ++i)
                        for (int j = i + 1; j < 4; ++j)
                            e2 = std::max(e2, (X[i][0] - X[j][0]) * (X[i][0] - X[j][0]) + (X[i][1] - X[j][1]) * (X[i][1] - X[j][1]) + (X[i][2] - X[j][2]) * (X[i][2] - X[j][2]));
                    const double dc2 = (k.x[0] - m[0]) * (k.x[0] - m[0]) + (k.x[1] - m[1]) * (k.x[1] - m[1]) + (k.x[2] - m[2]) * (k.x[2] - m[2]);
                    if (dc2 > 4 * e2) continue;
                    part[std::size_t(pc)].push_back(k);
                }
            std::size_t nc = 0;
            for (auto& p : part) nc += p.size();
            cand.reserve(nc);
            for (auto& p : part) cand.insert(cand.end(), p.begin(), p.end());
        }
        tr("adaylar");
        if (cand.empty()) break;
        // largest circumradius first. (Tried: radius classes of ratio 1.1 with the spatial slot order inside a class;
        // the pass was ~2x faster, but the coarse Aerojet case then kept 19 tets below shape 0.1 instead of 11-13:
        // the exact order matters where the mesh is a few cells thick.)
        std::sort(cand.begin(), cand.end(), [](const Cand& x, const Cand& y) { return x.r > y.r; });
        // points of this pass on a grid: two new points closer than 0.5 h are not both taken
        double hMinC = cand[0].h;
        for (const Cand& k : cand) hMinC = std::min(hMinC, k.h);
        // (levels: up to the cell that holds the largest query radius, 0.5 x the largest h; more levels would answer
        // the same and cost an entry per level and point)
        double hMaxC = cand[0].h;
        for (const Cand& k : cand) hMaxC = std::max(hMaxC, k.h);
        int gridLevels = 1;
        for (double c = 0.5 * hMinC; c < 0.25 * hMaxC && gridLevels < 24; c *= 2) ++gridLevels;
        MultiGrid grid(0.5 * hMinC, gridLevels);
        std::vector<double> gridH;
        std::size_t added = 0, seenC = 0;
        // (reservation rounds: the region of every tet as the flood of classifyTets would give it, kept beside the
        // region array the candidates are tested with)
        std::vector<int> regionTrue;
        bool regionCarried = false;
        const auto tc0 = std::chrono::steady_clock::now();
        if (zaman) std::fprintf(stderr, "  [tet] inceltme turu %d: %zu aday\n", pass, cand.size());
        if (reserveRefine)
        {
            // reservation rounds (Delaunay3::resRound): the next candidates in the order of their radius together with
            // the ones the round before left; a candidate is tested (its volume, a point within 0.5 h) on the mesh at
            // the start of its round, and again against the points of its own round in list order. The new tets take
            // the region of their cavity.
            std::vector<Delaunay3::ResItem> items;
            std::vector<std::size_t> which, later;
            std::size_t at = 0, W = std::min<std::size_t>(64, std::size_t(resWindow));
            regionTrue = region, regionCarried = true;
            dt.resBatch(opt.threads, [&]() {
            while (at < cand.size() || !later.empty())
            {
                // (later: ascending, all before 'at'; at most W of them, the rest wait)
                const std::size_t keep = std::min(later.size(), W);
                which.assign(later.begin(), later.begin() + long(keep));
                later.erase(later.begin(), later.begin() + long(keep));
                while (which.size() < W && at < cand.size()) which.push_back(at++);
                items.resize(which.size());
                for (std::size_t q = 0; q < which.size(); ++q)
                {
                    const Cand& k = cand[which[q]];
                    int s0 = k.tet;
                    if (!dt.alive(s0) || (dt.vert(s0, 0) != k.v0 && dt.vert(s0, 1) != k.v0 && dt.vert(s0, 2) != k.v0 && dt.vert(s0, 3) != k.v0)) s0 = dt.tetOf(k.v0);
                    items[q].x[0] = k.x[0], items[q].x[1] = k.x[1], items[q].x[2] = k.x[2], items[q].start = s0;
                }
                auto nearGrid = [&](const Cand& k) {
                    return grid.any(k.x, 0.5 * k.h, [&](int id, double d2) {
                        const double m = std::min(k.h, gridH[std::size_t(id)]);
                        return d2 < 0.25 * m * m;
                    });
                };
                added += dt.resRound(
                    items, opt.threads, 200, &region, resInheritAll, &regionTrue, true,
                    [&](std::size_t q, int T) {
                        const Cand& k = cand[which[q]];
                        if (std::size_t(T) >= region.size() || region[std::size_t(T)] != k.region) return false; // outside its volume
                        for (int i = 0; i < 4; ++i)
                        {
                            const double* p = dt.point(dt.vert(T, i));
                            if ((p[0] - k.x[0]) * (p[0] - k.x[0]) + (p[1] - k.x[1]) * (p[1] - k.x[1]) + (p[2] - k.x[2]) * (p[2] - k.x[2]) < 0.25 * k.h * k.h) return false;
                        }
                        return !nearGrid(k);
                    },
                    [&](std::size_t q) {
                        const Cand& k = cand[which[q]];
                        if (nearGrid(k)) return false;
                        grid.add(k.x), gridH.push_back(k.h);
                        return true;
                    });
                std::vector<std::size_t> again;
                for (std::size_t q = 0; q < which.size(); ++q)
                    if (items[q].state == Delaunay3::resLater) again.push_back(which[q]);
                later.insert(later.begin(), again.begin(), again.end());
                W = Delaunay3::resNextSize(W, which.size(), again.size(), 8, std::size_t(resWindow));
            }
            });
            resLine("inceltme", dt);
        }
        else
        {
        // (one by one. The region of every new tet as the flood of classifyTets would give it is kept beside the
        // region array the candidates are tested with: a new tet takes the region of its cavity, which never
        // crosses a protected face. MIMESH_TET_BOLGE_TASI=0: the flood after the pass, as before - the same regions)
        if (carryRegions) regionTrue = region, regionCarried = true, dt.trackMade(true);
        for (const Cand& k : cand)
        {
            if (zaman && ++seenC % 1000000 == 0)
                std::fprintf(stderr, "    %zu aday, %zu eklendi, %.1f s\n", seenC, added, std::chrono::duration<double>(std::chrono::steady_clock::now() - tc0).count());
            // a short walk from its tet: a circumcentre the walk does not reach soon lies beyond a concave part of the
            // boundary or far away (the centre of a flat tet near the surface); such a candidate is skipped (a full
            // search of the tets, or a walk across the mesh, per candidate is O(tets) on large meshes)
            // its tet may be gone (an earlier insertion of this pass) and the slot reused far away: start then
            // from a tet of one of its vertices
            int t0 = k.tet;
            if (!dt.alive(t0) || (dt.vert(t0, 0) != k.v0 && dt.vert(t0, 1) != k.v0 && dt.vert(t0, 2) != k.v0 && dt.vert(t0, 3) != k.v0)) t0 = dt.tetOf(k.v0);
            const int T = dt.locateWalk(k.x, t0, 200);
            if (T < 0 || std::size_t(T) >= region.size() || region[std::size_t(T)] != k.region) continue; // outside its volume
            bool close = false;
            for (int i = 0; i < 4 && !close; ++i)
            {
                const double* q = dt.point(dt.vert(T, i));
                close = (q[0] - k.x[0]) * (q[0] - k.x[0]) + (q[1] - k.x[1]) * (q[1] - k.x[1]) + (q[2] - k.x[2]) * (q[2] - k.x[2]) < 0.25 * k.h * k.h;
            }
            close = close || grid.any(k.x, 0.5 * k.h, [&](int id, double d2) {
                const double m = std::min(k.h, gridH[std::size_t(id)]);
                return d2 < 0.25 * m * m;
            });
            if (close) continue;
            const int rt = regionCarried ? regionTrue[std::size_t(T)] : -1;
            if (dt.addSteinerNear(k.x[0], k.x[1], k.x[2], T) < 0) continue;
            grid.add(k.x), gridH.push_back(k.h);
            ++added;
            if (region.size() < dt.slots()) region.resize(dt.slots(), -1);
            if (regionCarried)
            {
                if (regionTrue.size() < dt.slots()) regionTrue.resize(dt.slots(), -1);
                for (int m : dt.lastMade()) regionTrue[std::size_t(m)] = rt;
            }
        }
        dt.trackMade(false);
        }
        rep.passes = std::size_t(pass + 1);
        if (zaman) std::fprintf(stderr, "  [tet] inceltme turu %d: aday %zu, eklenen %zu\n", pass, cand.size(), added);
        tr("ekleme");
        dt.sortTetsSpatially(opt.threads, regionCarried ? &regionTrue : nullptr);
        tr("sirala");
        if (regionCarried && regionsConsistent(dt, regionTrue, opt.threads)) region.swap(regionTrue);
        else if (!classifyTets(dt, in, region, rep.unreached))
        {
            rep.why = "iyilestirmede alan ayrimi bozuldu";
            return rep;
        }
        tr("bolgeler");
        if (!added) break;
    }
    phase("inceltme");
    // quality: flips and moves of the inner points on the poor tets
    // ODT: every inner point moves to the volume-weighted mean of the circumcentres of its tets (the optimal Delaunay
    // triangulation step), then the Delaunay of boundary + inner points is built again and its boundary recovered
    bool noSplit = false;
    for (int round = 0; round < opt.odtRounds; ++round)
    {
        const int n0 = int(in.numPoints());
        auto TZ = std::chrono::steady_clock::now();
        double CZ = double(std::clock()) / CLOCKS_PER_SEC;
        auto tz = [&](const char* w) { if (zaman) { auto n = std::chrono::steady_clock::now(); const double c = double(std::clock()) / CLOCKS_PER_SEC; std::fprintf(stderr, "  [odt %d] %s %.3f (islemci %.3f)\n", round, w, std::chrono::duration<double>(n - TZ).count(), c - CZ); TZ = n, CZ = c; } };
        // ODT moves on the connectivity of dt: opt.odtInner Jacobi steps (circumcentres from the moved positions), each
        // move kept only if it stays in the vertex's volume (walk in dt: its boundary does not move); then one rebuild
        const std::size_t NP = dt.numAllPoints();
        std::vector<std::array<double, 3>> pos(opt.odtInPlace ? 0 : NP); // (the in-place path moves the points themselves)
        for (std::size_t v = 0; v < pos.size(); ++v)
        {
            const double* p = dt.point(int(v));
            pos[v] = {p[0], p[1], p[2]};
        }
        std::vector<char> outV(NP, 0), seen(NP, 0), movedV(NP, 0);
        std::vector<int> vreg(NP, -1), vtet(NP, -1);
        for (std::size_t t = 0; t < dt.slots(); ++t)
        {
            if (!dt.alive(int(t))) continue;
            const bool inside = t < region.size() && region[t] >= 0;
            for (int i = 0; i < 4; ++i)
            {
                const int x = dt.vert(int(t), i);
                if (!inside) outV[std::size_t(x)] = 1;
                else seen[std::size_t(x)] = 1, vreg[std::size_t(x)] = region[t], vtet[std::size_t(x)] = int(t);
            }
        }
        std::vector<std::array<double, 4>> acc(NP);
        if (opt.odtInPlace)
        {
            // targets from the current mesh, moves in place (star stays positive), then Lawson flips back towards Delaunay
            // (circumcentre and volume of every tet on all threads, then summed per vertex in slot order as before)
            std::vector<double> tcc(4 * dt.slots());
            std::vector<char> tok(dt.slots(), 0);
#pragma omp parallel for schedule(static) num_threads(std::max(1, opt.threads))
            for (long tt = 0; tt < long(dt.slots()); ++tt)
            {
                const std::size_t t = std::size_t(tt);
                if (!dt.alive(int(t)) || t >= region.size() || region[t] < 0) continue;
                const double *a = dt.point(dt.vert(int(t), 0)), *b = dt.point(dt.vert(int(t), 1)), *c = dt.point(dt.vert(int(t), 2)), *d = dt.point(dt.vert(int(t), 3));
                double r;
                const double vol = pred::orient3d(a, b, c, d) / 6;
                bool fixedV = false;
                if (odtBoundaryCentroid)
                    for (int i = 0; i < 4 && !fixedV; ++i)
                    {
                        const int x = dt.vert(int(t), i);
                        fixedV = x < n0 || (!freeSteiner && std::size_t(x) < pinned.size() && pinned[std::size_t(x)]);
                    }
                if (fixedV)
                {
                    if (!(vol > 0)) continue;
                    for (int k = 0; k < 3; ++k) tcc[4 * t + std::size_t(k)] = 0.25 * (a[k] + b[k] + c[k] + d[k]);
                    tcc[4 * t + 3] = vol, tok[t] = 1;
                    continue;
                }
                tetdetail::circumcenter(a, b, c, d, &tcc[4 * t], r);
                if (!(r < 1e300) || !(vol > 0)) continue;
                tcc[4 * t + 3] = vol, tok[t] = 1;
            }
            // (the per-vertex sums above: slot order, as the lists below are; summed there on all threads)
            // vertex -> tets lists of the free points (counting sort over the slots: every list in slot order)
            const std::size_t NF = NP - std::size_t(n0);
            std::vector<int> vOff(NF + 1, 0), vTet;
            for (std::size_t t = 0; t < dt.slots(); ++t)
                if (dt.alive(int(t)) && t < region.size() && region[t] >= 0)
                    for (int i = 0; i < 4; ++i)
                        if (dt.vert(int(t), i) >= n0) ++vOff[std::size_t(dt.vert(int(t), i) - n0) + 1];
            for (std::size_t k = 0; k < NF; ++k) vOff[k + 1] += vOff[k];
            vTet.resize(std::size_t(vOff[NF]));
            {
                std::vector<int> at(vOff.begin(), vOff.end() - 1);
                for (std::size_t t = 0; t < dt.slots(); ++t)
                    if (dt.alive(int(t)) && t < region.size() && region[t] >= 0)
                        for (int i = 0; i < 4; ++i)
                            if (dt.vert(int(t), i) >= n0) vTet[std::size_t(at[std::size_t(dt.vert(int(t), i) - n0)]++)] = int(t);
            }
            tz("listeler");
            // the points that may move (their target; all their tets in their own region), in index order
            std::vector<char> movable(NP, 0);
#pragma omp parallel for schedule(static) num_threads(std::max(1, opt.threads))
            for (long xx = n0; xx < long(NP); ++xx)
            {
                const std::size_t x = std::size_t(xx);
                auto& s4 = acc[x];
                const int* S = vTet.data() + vOff[x - std::size_t(n0)];
                const std::size_t ns = std::size_t(vOff[x - std::size_t(n0) + 1] - vOff[x - std::size_t(n0)]);
                for (std::size_t j = 0; j < ns; ++j)
                {
                    const std::size_t t = std::size_t(S[j]);
                    if (!tok[t]) continue;
                    const double* cc = &tcc[4 * t];
                    s4[0] += cc[3] * cc[0], s4[1] += cc[3] * cc[1], s4[2] += cc[3] * cc[2], s4[3] += cc[3];
                }
                if (!seen[x] || outV[x] || (!freeSteiner && x < pinned.size() && pinned[x]) || !(s4[3] > 0) || !ns) continue;
                bool inside = true;
                for (std::size_t j = 0; j < ns && inside; ++j) inside = region[std::size_t(S[j])] == vreg[x];
                movable[x] = inside;
            }
            std::vector<double>().swap(tcc), std::vector<char>().swap(tok); // (not needed any more: the round's memory peak is lower)
            std::vector<int> mv;
            for (std::size_t x = std::size_t(n0); x < NP; ++x)
                if (movable[x]) mv.push_back(int(x));
            tz("hedef");
            // independent sets: greedy colouring of the movable points in index order (two points sharing a tet get
            // different colours). The neighbours with a smaller index are gathered on all threads in fixed chunks of
            // the list (the same lists for every thread count), the colours are given one by one
            const std::size_t CH = 2048, nCh = (mv.size() + CH - 1) / CH;
            std::vector<std::vector<int>> nbL(nCh), nbO(nCh);
#pragma omp parallel for schedule(dynamic, 1) num_threads(std::max(1, opt.threads))
            for (long cc = 0; cc < long(nCh); ++cc)
            {
                auto& L = nbL[std::size_t(cc)];
                auto& O = nbO[std::size_t(cc)];
                O.push_back(0);
                for (std::size_t k = std::size_t(cc) * CH; k < std::min(mv.size(), (std::size_t(cc) + 1) * CH); ++k)
                {
                    const int x = mv[k];
                    const std::size_t b = L.size();
                    for (int j = vOff[std::size_t(x - n0)]; j < vOff[std::size_t(x - n0) + 1]; ++j)
                        for (int i = 0; i < 4; ++i)
                        {
                            const int y = dt.vert(vTet[std::size_t(j)], i);
                            if (y >= x || y < n0 || !movable[std::size_t(y)]) continue;
                            if (std::find(L.begin() + long(b), L.end(), y) == L.end()) L.push_back(y);
                        }
                    O.push_back(int(L.size()));
                }
            }
            std::vector<unsigned char> colour(NP, 255);
            std::vector<std::size_t> nCol(65, 0);
            for (std::size_t k = 0; k < mv.size(); ++k)
            {
                const auto& L = nbL[k / CH];
                const auto& O = nbO[k / CH];
                std::uint64_t used = 0;
                for (int j = O[k % CH]; j < O[k % CH + 1]; ++j)
                {
                    const unsigned char c = colour[std::size_t(L[std::size_t(j)])];
                    if (c < 64) used |= std::uint64_t(1) << c;
                    else used = ~std::uint64_t(0); // a neighbour left for the serial pass: this one too
                }
                int c = 0;
                while (c < 64 && (used >> c & 1)) ++c;
                colour[std::size_t(mv[k])] = static_cast<unsigned char>(c), ++nCol[std::size_t(c)]; // 64: more than 64 colours, serial pass
            }
            std::vector<std::vector<int>>().swap(nbL), std::vector<std::vector<int>>().swap(nbO);
            std::vector<std::size_t> cAt(66, 0);
            for (int c = 0; c < 65; ++c) cAt[std::size_t(c) + 1] = cAt[std::size_t(c)] + nCol[std::size_t(c)];
            std::vector<int> byCol(mv.size());
            {
                std::vector<std::size_t> at(cAt.begin(), cAt.end() - 1);
                for (int x : mv) byCol[at[colour[std::size_t(x)]]++] = x;
            }
            tz("renk");
            dt.dropBoxes();
            std::vector<char> movedF(NP, 0);
            auto moveOne = [&](int x) {
                const double m[3] = {acc[std::size_t(x)][0] / acc[std::size_t(x)][3], acc[std::size_t(x)][1] / acc[std::size_t(x)][3], acc[std::size_t(x)][2] / acc[std::size_t(x)][3]};
                const std::size_t o = std::size_t(x - n0);
                if (dt.moveVertexShared(x, m, vTet.data() + vOff[o], std::size_t(vOff[o + 1] - vOff[o]))) movedF[std::size_t(x)] = 1;
            };
            for (int c = 0; c < 64; ++c)
            {
                const long b = long(cAt[std::size_t(c)]), e = long(cAt[std::size_t(c) + 1]);
#pragma omp parallel for schedule(static) num_threads(std::max(1, opt.threads)) if (e - b > 256)
                for (long k = b; k < e; ++k) moveOne(byCol[std::size_t(k)]);
            }
            for (std::size_t k = cAt[64]; k < cAt[65]; ++k) moveOne(byCol[k]);
            std::size_t movedN = 0;
            for (int x : mv) movedN += std::size_t(movedF[std::size_t(x)]);
            tz("tasima");
            // the tets of the moved points whose faces break the Delaunay property now (tested on all threads: a
            // tet writes only its own cached sphere), in slot order: the flips start from them
            std::vector<char> bad(dt.slots(), 0);
#pragma omp parallel for schedule(dynamic, 4096) num_threads(std::max(1, opt.threads))
            for (long tt = 0; tt < long(dt.slots()); ++tt)
            {
                const std::size_t t = std::size_t(tt);
                if (!dt.alive(int(t)) || t >= region.size() || region[t] < 0) continue;
                bool m = false;
                for (int i = 0; i < 4; ++i) m = m || movedF[std::size_t(dt.vert(int(t), i))];
                if (m) bad[t] = dt.breaksDelaunay(int(t), region);
            }
            std::vector<int> queue;
            for (std::size_t t = dt.slots(); t-- > 0;)
                if (bad[t]) queue.push_back(int(t));
            std::vector<int>().swap(vTet), std::vector<int>().swap(vOff), std::vector<int>().swap(byCol), std::vector<int>().swap(mv);
            std::vector<char>().swap(bad), std::vector<char>().swap(movedF), std::vector<char>().swap(movable);
            tz("denetim");
            const std::size_t fl = dt.delaunayFlips(region, queue, 50 * NP);
            tz("takas");
            if (zaman) std::fprintf(stderr, "  [odt %d] yerinde: %zu nokta, %zu takas\n", round, movedN, fl);
            ++rep.odtRounds;
            if (!movedN) break;
            continue;
        }
        for (int it = 0; it < std::max(1, opt.odtInner); ++it)
        {
            std::fill(acc.begin(), acc.end(), std::array<double, 4>{0, 0, 0, 0});
            for (std::size_t t = 0; t < dt.slots(); ++t)
            {
                if (!dt.alive(int(t)) || t >= region.size() || region[t] < 0) continue;
                int v[4];
                for (int i = 0; i < 4; ++i) v[i] = dt.vert(int(t), i);
                const double *a = pos[std::size_t(v[0])].data(), *b = pos[std::size_t(v[1])].data(), *c = pos[std::size_t(v[2])].data(), *d = pos[std::size_t(v[3])].data();
                double cc[3], r;
                tetdetail::circumcenter(a, b, c, d, cc, r);
                const double vol = pred::orient3d(a, b, c, d) / 6;
                if (!(r < 1e300) || !(vol > 0)) continue;
                for (int x : v)
                {
                    if (x < n0) continue;
                    auto& s4 = acc[std::size_t(x)];
                    s4[0] += vol * cc[0], s4[1] += vol * cc[1], s4[2] += vol * cc[2], s4[3] += vol;
                }
            }
            for (std::size_t x = std::size_t(n0); x < NP; ++x)
            {
                if (!seen[x] || outV[x] || (x < pinned.size() && pinned[x]) || !(acc[x][3] > 0)) continue;
                const double m[3] = {acc[x][0] / acc[x][3], acc[x][1] / acc[x][3], acc[x][2] / acc[x][3]};
                const int T = dt.locateWalk(m, vtet[x]);
                const int rx = T >= 0 && std::size_t(T) < region.size() ? region[std::size_t(T)] : -1;
                if (rx >= 0 && rx == vreg[x]) pos[x] = {m[0], m[1], m[2]}, movedV[x] = 1;
            }
        }
        tz("tasima");
        std::vector<double> ext = in.xyz;
        std::vector<char> pin2(in.numPoints(), 0); // d2 order: input points, ext points, 4 far vertices, Steiner points
        std::size_t moved = 0;
        for (std::size_t x = std::size_t(n0); x < NP; ++x) // pinned points first (unmoved), then the others
            if (seen[x] && x < pinned.size() && pinned[x]) ext.insert(ext.end(), pos[x].begin(), pos[x].end()), pin2.push_back(1);
        for (std::size_t x = std::size_t(n0); x < NP; ++x)
            if (seen[x] && !(x < pinned.size() && pinned[x])) ext.insert(ext.end(), pos[x].begin(), pos[x].end()), pin2.push_back(0), moved += movedV[x];
        // slivers of four fixed (surface) points: their centroid joins as an inner point (it lies in their circumsphere,
        // so the new Delaunay does not form them again) and moves with the others in the next rounds
        const std::size_t extMoved = ext.size(), pinMoved = pin2.size();
        std::size_t splitsNow = 0;
        for (std::size_t t = 0; t < dt.slots() && !noSplit; ++t)
        {
            if (!dt.alive(int(t)) || t >= region.size() || region[t] < 0) continue;
            bool fixedAll = true;
            for (int i = 0; i < 4; ++i) fixedAll = fixedAll && dt.vert(int(t), i) < n0;
            if (!fixedAll || dt.quality(int(t)) >= opt.sliverSplit) continue;
            for (int k = 0; k < 3; ++k)
            {
                double g = 0;
                for (int i = 0; i < 4; ++i) g += dt.point(dt.vert(int(t), i))[k] / 4;
                ext.push_back(g);
            }
            pin2.push_back(0);
            ++moved, ++splitsNow;
        }
        if (!moved) break;
        TetInput in2 = in;
        in2.xyz = ext;
        Delaunay3 d2(in2.xyz);
        tz("delaunay");
        ConformityReport b2 = harvestConformity(in2, d2, false, true);
        tz("sinir");
        if ((b2.edgeStuck + b2.edgeCol + b2.faceStuck + b2.faceCol > 0 || !b2.structureAfter) && splitsNow)
        {
            // a sliver centroid close to the surface can block the recovery: this round and the next go without them
            noSplit = true, moved -= splitsNow, splitsNow = 0;
            ext.resize(extMoved), pin2.resize(pinMoved), in2.xyz = ext;
            if (!moved) break;
            d2 = Delaunay3(in2.xyz);
            b2 = harvestConformity(in2, d2, false, true);
        }
        rep.splits += splitsNow;
        if (b2.edgeStuck + b2.edgeCol + b2.faceStuck + b2.faceCol > 0 || !b2.structureAfter) // keep the last good mesh
        {
            rep.odtStop = "sinir geri kazanimi: kenar " + std::to_string(b2.edgeStuck + b2.edgeCol) + ", yuz " +
                          std::to_string(b2.faceStuck + b2.faceCol);
            break;
        }
        std::vector<int> reg2;
        std::size_t un2 = 0;
        const bool clOk = classifyTets(d2, in2, reg2, un2);
        tz("ayrim");
        if (!clOk || un2)
        {
            rep.odtStop = "alan ayrimi";
            break;
        }
        // new recovery points of d2 are pinned too
        pin2.resize(d2.numPoints() + 4, char(0));
        pin2.resize(d2.numPoints() + 4 + d2.numSteiner(), char(1));
        pinned.swap(pin2);
        dt = std::move(d2), region.swap(reg2), ++rep.odtRounds;
    }
    phase("odt");
    if (!opt.qualityFlips)
    {
        // the slivers left between fixed points (surface, embedded points): local flips and moves on them only; the
        // rest of the mesh stays Delaunay
        if (opt.sliverFix > 0)
        {
            const auto im = dt.improve(region, opt.sliverFix, 6, int(in.numPoints()), opt.threads);
            rep.edgeFlips += im.edgeFlips, rep.faceFlips += im.faceFlips, rep.moves += im.moves;
        }
        // what the single flips leave (flat tets between two layers of fixed points: layer cap nodes and their seed
        // points): short flip chains, no new point
        if (opt.sliverChain > 0)
        {
            ChainTotals ct;
            // embedded input points: those on no boundary triangle (the seed points of a layer cap)
            std::vector<char> embedded(in.numPoints(), 1);
            for (int v : in.tri) embedded[std::size_t(v)] = 0;
            for (int round = 0; round < 3; ++round)
            {
                // the tets below the limit, worst first (one pass over the mesh per round)
                std::vector<std::pair<double, int>> bad;
                auto collect = [&] {
                    bad.clear();
                    for (std::size_t t = 0; t < dt.slots(); ++t)
                        if (dt.alive(int(t)) && t < region.size() && region[t] >= 0)
                        {
                            const double q = dt.shape(int(t));
                            if (!(q < opt.sliverChain)) continue;
                            // one with an embedded point is the caller's (it moves the point), unless it is flat
                            bool emb = false;
                            for (int i = 0; i < 4 && !emb; ++i) emb = dt.vert(int(t), i) < int(in.numPoints()) && embedded[std::size_t(dt.vert(int(t), i))];
                            if (emb && !(q < opt.sliverEmbeddedBelow)) continue;
                            bad.push_back({q, int(t)});
                        }
                    std::sort(bad.begin(), bad.end());
                };
                auto still = [&](const std::pair<double, int>& b) { // not replaced or reshaped meanwhile
                    return dt.alive(b.second) && std::size_t(b.second) < region.size() && region[std::size_t(b.second)] >= 0 && dt.shape(b.second) < opt.sliverChain;
                };
                collect();
                if (round == 0) ct.bad = bad.size();
                if (bad.empty()) break;
                // 1. their free vertices move (nothing else changes)
                std::size_t movedNow = 0;
                for (auto& b : bad)
                {
                    if (!still(b)) continue;
                    for (int i = 0; i < 4; ++i)
                    {
                        const int x = dt.vert(b.second, i);
                        if (x < int(in.numPoints()) || (!freeSteiner && std::size_t(x) < pinned.size() && pinned[std::size_t(x)])) continue;
                        if (dt.shapeSmooth(x, region)) ++movedNow;
                        if (!still(b)) break;
                    }
                }
                ct.moves += movedNow, rep.moves += movedNow;
                // 2. flip chains, 3. a point inside the ring of one of the sliver's edges
                const auto cs = dt.chainFix(region, bad, opt.sliverChain, opt.sliverChain, opt.sliverChainDepth);
                rep.edgeFlips += cs.flips - cs.undone, ct.fixed += cs.fixed, ct.flips += cs.flips - cs.undone;
                std::size_t splitNow = 0;
                if (opt.sliverRingSplit > 0)
                {
                    collect(); // again: an undone chain puts its tets back in other slots
                    for (auto& b : bad)
                    {
                        if (!still(b)) continue; // gone with an earlier split
                        if (!(dt.shape(b.second) < opt.sliverRingBelow)) continue; // only poor, not flat: left as it is
                        if (dt.ringSplit(b.second, region, std::max(opt.sliverRingSplit, dt.shape(b.second))) >= 0) ++splitNow, ++rep.splits;
                    }
                }
                ct.splits += splitNow;
                std::size_t needleNow = 0;
                if (opt.sliverNeedleSplit > 0)
                {
                    collect();
                    for (auto& b : bad)
                    {
                        if (!still(b)) continue; // gone with an earlier point
                        if (dt.needleSplit(b.second, region, opt.sliverNeedleSplit) >= 0) ++needleNow, ++rep.splits;
                    }
                    if (pinned.size() < dt.numAllPoints()) pinned.resize(dt.numAllPoints(), char(0)); // (the new points are free)
                }
                ct.needles += needleNow;
                if (!movedNow && !cs.fixed && !splitNow && !needleNow) break;
            }
            for (std::size_t t = 0; t < dt.slots(); ++t)
                ct.left += dt.alive(int(t)) && t < region.size() && region[t] >= 0 && dt.shape(int(t)) < opt.sliverChain;
            rep.chainBad = ct.bad, rep.chainFixed = ct.bad - std::min(ct.bad, ct.left);
            if (zaman) std::fprintf(stderr, "  [tet] ince tet onarimi: %zu kotu tet (sekil < %.3g) -> %zu; %zu nokta tasindi, %zu zincir (%zu takas), %zu halka noktasi, %zu kisa kenar noktasi\n", ct.bad, opt.sliverChain, ct.left, ct.moves, ct.fixed, ct.flips, ct.splits, ct.needles);
        }
        // a FLAT tet of four fixed points (zero volume to rounding: two edge nodes of a periodic face and their images on
        // the other side of a sector through its axis are coplanar, the Delaunay tet of the four is flat) cannot be
        // flipped away (the flips keep the fixed surface) and is an invalid core mesh for the caller: a point at its
        // centroid splits it, as in the quality path below. Off by default (flatSplit 0): the caller turns it on as a last
        // resort, when the mesh without it holds such a tet (HybridMesher: MiMesh.FlatTetSplit), so every mesh that was
        // accepted without it stays as it was
        for (int round = 0; round < 3 && opt.flatSplit > 0; ++round)
        {
            std::vector<std::array<double, 3>> split;
            for (std::size_t t = 0; t < dt.slots(); ++t)
            {
                if (!dt.alive(int(t)) || t >= region.size() || region[t] < 0 || dt.quality(int(t)) >= opt.flatSplit) continue;
                bool fixed = true;
                for (int i = 0; i < 4; ++i) fixed = fixed && dt.vert(int(t), i) < int(in.numPoints());
                if (!fixed) continue;
                std::array<double, 3> g{0, 0, 0};
                for (int i = 0; i < 4; ++i)
                    for (int k = 0; k < 3; ++k) g[std::size_t(k)] += dt.point(dt.vert(int(t), i))[k] / 4;
                split.push_back(g);
            }
            if (split.empty()) break;
            std::size_t added = 0;
            for (auto& g : split)
                if (dt.addSteiner(g[0], g[1], g[2]) >= 0) ++added, ++rep.splits;
            if (!added) break;
            if (!classifyTets(dt, in, region, rep.unreached))
            {
                rep.why = "duz tet bolmesinde alan ayrimi bozuldu";
                return rep;
            }
            // the new point lies in the plane of the four: its moves (it is free) take it out of the plane
            const auto im = dt.improve(region, std::max(opt.sliverFix, 0.1), 6, int(in.numPoints()), opt.threads);
            rep.edgeFlips += im.edgeFlips, rep.faceFlips += im.faceFlips, rep.moves += im.moves;
        }
        goto output;
    }
    // slivers between four surface points can be neither flipped (all their vertices are fixed and the flips keep the
    // surface) nor smoothed: a point at their centroid splits them, then its moves repair the neighbourhood
    for (int round = 0; round < 3; ++round)
    {
        const auto im = dt.improve(region, 0.35, 12, int(in.numPoints()), opt.threads);
        rep.edgeFlips += im.edgeFlips, rep.faceFlips += im.faceFlips, rep.moves += im.moves;
        std::vector<std::array<double, 3>> split;
        for (std::size_t t = 0; t < dt.slots(); ++t)
        {
            if (!dt.alive(int(t)) || t >= region.size() || region[t] < 0 || dt.quality(int(t)) >= 0.1) continue;
            bool fixed = true;
            for (int i = 0; i < 4; ++i) fixed = fixed && dt.vert(int(t), i) < int(in.numPoints());
            if (!fixed) continue; // a free vertex: the moves handle it
            std::array<double, 3> g{0, 0, 0};
            for (int i = 0; i < 4; ++i)
                for (int k = 0; k < 3; ++k) g[std::size_t(k)] += dt.point(dt.vert(int(t), i))[k] / 4;
            split.push_back(g);
        }
        if (split.empty()) break;
        std::size_t added = 0;
        for (auto& g : split)
            if (dt.addSteiner(g[0], g[1], g[2]) >= 0) ++added, ++rep.splits;
        if (!added) break;
        if (!classifyTets(dt, in, region, rep.unreached))
        {
            rep.why = "kalite bolmesinde alan ayrimi bozuldu";
            return rep;
        }
    }
    {
        const auto im = dt.improve(region, 0.35, 12, int(in.numPoints()), opt.threads);
        rep.edgeFlips += im.edgeFlips, rep.faceFlips += im.faceFlips, rep.moves += im.moves;
    }
output:
    phase("iyilestirme");
    if (zaman)
    {
        // the poor tets (shape < 0.1) by the kind of their four vertices: Y boundary node, T embedded point (cap seed),
        // K recovery Steiner point, I inner point
        std::vector<char> emb(in.numPoints(), 1);
        for (int v : in.tri) emb[std::size_t(v)] = 0;
        std::map<std::string, std::pair<int, double>> kinds;
        for (std::size_t t = 0; t < dt.slots(); ++t)
        {
            if (!dt.alive(int(t)) || region[t] < 0) continue;
            const double q = dt.shape(int(t));
            if (!(q < 0.1)) continue;
            int c[4] = {0, 0, 0, 0};
            for (int i = 0; i < 4; ++i)
            {
                const int x = dt.vert(int(t), i);
                ++c[x < int(in.numPoints()) ? (emb[std::size_t(x)] ? 1 : 0) : (std::size_t(x) < pinned.size() && pinned[std::size_t(x)]) ? 2 : 3];
            }
            auto& k = kinds["Y" + std::to_string(c[0]) + "T" + std::to_string(c[1]) + "K" + std::to_string(c[2]) + "I" + std::to_string(c[3])];
            if (!k.first) k.second = q;
            ++k.first, k.second = std::min(k.second, q);
        }
        // MIMESH_TET_KOTU_IZ=1: every tet below shape 0.11 with the state of its six edges (Delaunay3::sliverDiag)
        if (std::getenv("MIMESH_TET_KOTU_IZ"))
            for (std::size_t t = 0; t < dt.slots(); ++t)
                if (dt.alive(int(t)) && region[t] >= 0 && dt.shape(int(t)) < 0.11)
                {
                    char kd[5] = {0, 0, 0, 0, 0};
                    for (int i = 0; i < 4; ++i)
                    {
                        const int x = dt.vert(int(t), i);
                        kd[i] = x < int(in.numPoints()) ? (emb[std::size_t(x)] ? 'T' : 'Y') : (std::size_t(x) < pinned.size() && pinned[std::size_t(x)]) ? 'K' : 'I';
                    }
                    std::fprintf(stderr, "    [kotu] tur %s h %.3f %.3f %.3f %.3f\n", kd, size(dt.point(dt.vert(int(t), 0))), size(dt.point(dt.vert(int(t), 1))), size(dt.point(dt.vert(int(t), 2))), size(dt.point(dt.vert(int(t), 3))));
                    dt.sliverDiag(int(t), region, stderr);
                }
        std::fprintf(stderr, "  [tet] kotu tet dokumu (sekil < 0.1; Y sinir, T tohum, K kurtarma, I ic nokta: adet / en kotu):");
        for (auto& [k, v] : kinds) std::fprintf(stderr, " %s %d/%.2g", k.c_str(), v.first, v.second);
        std::fprintf(stderr, "\n");
    }
    // output
    const int n = int(in.numPoints());
    std::vector<int> newIndex(dt.numAllPoints(), -1); // output index of every new point, in the order they are met
    for (std::size_t t = 0; t < dt.slots(); ++t)
    {
        if (!dt.alive(int(t)) || region[t] < 0) continue;
        int v[4];
        for (int i = 0; i < 4; ++i)
        {
            v[i] = dt.vert(int(t), i);
            if (v[i] >= n)
            {
                int& k = newIndex[std::size_t(v[i])];
                if (k < 0)
                {
                    k = n + int(out.newVolume.size());
                    const double* x = dt.point(v[i]);
                    out.newXyz.insert(out.newXyz.end(), x, x + 3), out.newVolume.push_back(in.volumes[std::size_t(region[t])].tag);
                }
                v[i] = k;
            }
        }
        out.tet.insert(out.tet.end(), v, v + 4), out.tetVolume.push_back(in.volumes[std::size_t(region[t])].tag);
    }
    {
        // the quality numbers of the report on all threads (a minimum and counts: the same for every thread count)
        double mdMin = rep.minDihedral;
        std::size_t b5 = 0, b10 = 0, b20 = 0, wc = 0;
#pragma omp parallel for schedule(static) num_threads(std::max(1, opt.threads)) reduction(min : mdMin) reduction(+ : b5, b10, b20, wc)
        for (long tt = 0; tt < long(dt.slots()); ++tt)
        {
            const std::size_t t = std::size_t(tt);
            if (!dt.alive(int(t)) || region[t] < 0) continue;
            const double* X[4] = {dt.point(dt.vert(int(t), 0)), dt.point(dt.vert(int(t), 1)), dt.point(dt.vert(int(t), 2)), dt.point(dt.vert(int(t), 3))};
            const double md = tetdetail::minDihedral(X[0], X[1], X[2], X[3]);
            mdMin = std::min(mdMin, md);
            b5 += md < 5, b10 += md < 10, b20 += md < 20;
            double cc[3], r;
            tetdetail::circumcenter(X[0], X[1], X[2], X[3], cc, r);
            const double vol = pred::orient3d(X[0], X[1], X[2], X[3]);
            bool well = r < 1e300 && vol != 0;
            for (int i = 0; i < 4 && well; ++i)
            {
                const double* Q[4] = {X[0], X[1], X[2], X[3]};
                Q[i] = cc;
                well = pred::orient3d(Q[0], Q[1], Q[2], Q[3]) / vol >= 0.04;
            }
            wc += well;
        }
        rep.minDihedral = mdMin, rep.below5 += b5, rep.below10 += b10, rep.below20 += b20, rep.wellCentred += wc;
    }
    phase("cikti");
    rep.tets = out.tetVolume.size(), rep.newPoints = out.newVolume.size();
    rep.ok = rep.unreached == 0;
    if (!rep.ok) rep.why = std::to_string(rep.unreached) + " hacim tohumlanamadi";
    rep.seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    return rep;
}

inline void printTetMesh(const char* model, const TetMeshReport& r)
{
    std::fprintf(stderr, "[MIMESH-TET] %s ag: %s%s; %zu tet, %zu ic nokta, %zu tur, en kucuk dihedral %.2f, <5: %zu, <10: %zu, <20: %zu; kalite: %zu kenar + %zu yuz takasi, %zu tasima, %zu bolme; %.3f s\n", model,
                 r.ok ? "tamam" : "BASARISIZ ", r.ok ? "" : r.why.c_str(), r.tets, r.newPoints, r.passes, r.minDihedral, r.below5, r.below10, r.below20, r.edgeFlips,
                 r.faceFlips, r.moves, r.splits, r.seconds);
}

}} // namespace pm::mimesh
