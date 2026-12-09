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
    std::size_t wellCentred = 0; // tets whose circumcentre is inside with all barycentric coordinates >= 0.04 (polyMesher's dual rule)
    std::string odtStop; // why the ODT rounds ended early (empty: all rounds done or nothing to move)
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
            if (u < 0) continue;
            int f[3];
            for (int j = 0; j < 3; ++j) f[j] = dt.vert(t, Delaunay3::F[i][j]);
            if (dt.isProtectedFace(f[0], f[1], f[2])) continue;
            if (region[std::size_t(u)] < 0) region[std::size_t(u)] = r, todo.push_back(u);
            else if (region[std::size_t(u)] != r) ok = false;
        }
    }
    return ok;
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
    bool fillInsert = true;    // fill 1: grid points inserted into the recovered mesh (else one new Delaunay + recovery)
    int fillRefinePasses = 2;  // fill 1: circumcentre refinement passes after the grid (the gaps by the boundary)
    double latticeGap = 0.6;   // fill 1: no point closer than latticeGap x (mean of the two sizes) to a boundary point
    double sliverFix = 0;      // without qualityFlips: flips / moves on the tets below this quality only (local, after ODT)
};

inline TetMeshReport meshTets(const TetInput& in, TetOutput& out, const TetMeshOptions& opt = TetMeshOptions())
{
    TetMeshReport rep;
    const auto t0 = std::chrono::steady_clock::now();
    const bool zaman = std::getenv("MIMESH_TET_ZAMAN") != nullptr;
    auto TP = t0;
    auto phase = [&](const char* w) {
        if (!zaman) return;
        const auto n = std::chrono::steady_clock::now();
        std::fprintf(stderr, "  [tet] %-12s %.3f s\n", w, std::chrono::duration<double>(n - TP).count());
        TP = n;
    };
    Delaunay3 dt(in.xyz);
    phase("delaunay");
    rep.boundary = harvestConformity(in, dt, false, true);
    phase("sinir");
    const ConformityReport& b = rep.boundary;
    if (b.edgeStuck + b.edgeCol + b.faceStuck + b.faceCol > 0 || !b.structureAfter)
    {
        rep.why = "sinir kurtarilamadi";
        for (auto& v : in.volumes) out.failures.push_back({v.tag, "sinir_kurtarma", 0, 0, 0, rep.why});
        return rep;
    }
    // Steiner points of the boundary recovery keep their place in the ODT rounds: a recovered edge or face may need them
    std::vector<char> pinned(in.numPoints() + 4 + dt.numSteiner(), 0);
    std::fill(pinned.begin() + std::ptrdiff_t(in.numPoints() + 4), pinned.end(), char(1));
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
    auto hVert = [&](int v) {
        if (std::size_t(v) >= hv.size()) hv.resize(std::max(dt.numAllPoints(), std::size_t(v) + 1), -1.0);
        double& h = hv[std::size_t(v)];
        if (h < 0) h = size(dt.point(v));
        return h;
    };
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
        // boundary points on a hash grid (cell = mean boundary edge)
        const double g = std::max(meanEdge, 1e-300);
        auto gk = [&](long i, long j, long k) { return (std::uint64_t(i & 0x1fffff) << 42) | (std::uint64_t(j & 0x1fffff) << 21) | std::uint64_t(k & 0x1fffff); };
        std::unordered_map<std::uint64_t, std::vector<int>> bgrid;
        for (std::size_t i = 0; i < nIn; ++i)
        {
            const double* x = &in.xyz[3 * i];
            bgrid[gk(long(std::floor(x[0] / g)), long(std::floor(x[1] / g)), long(std::floor(x[2] / g)))].push_back(int(i));
        }
        std::vector<double> pts;
        std::mt19937 rng(7);
        std::uniform_real_distribution<double> U(-0.15, 0.15);
        int hint = -1;
        for (std::size_t t = 0; t < dt.slots() && hint < 0; ++t)
            if (dt.alive(int(t)) && region[t] >= 0) hint = int(t);
        std::size_t nCells = 0;
        const double L = std::max({hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]}) * 1.001;
        const double minSide = 1e-4 * L;
        std::function<void(double, double, double, double)> cell = [&](double cx, double cy, double cz, double sd) {
            ++nCells;
            const double c[3] = {cx, cy, cz};
            const double h = size(c);
            const int n = int(std::ceil(sd / (opt.latticeScale * h) - 1e-9));
            if (n > 1 && sd > minSide)
            {
                const double s2 = sd / n;
                for (int i = 0; i < n; ++i)
                    for (int j = 0; j < n; ++j)
                        for (int k = 0; k < n; ++k)
                            cell(cx - sd / 2 + (i + 0.5) * s2, cy - sd / 2 + (j + 0.5) * s2, cz - sd / 2 + (k + 0.5) * s2, s2);
                return;
            }
            const double x[3] = {cx + U(rng) * sd, cy + U(rng) * sd, cz + U(rng) * sd};
            if (x[0] < lo[0] || x[1] < lo[1] || x[2] < lo[2] || x[0] > hi[0] || x[1] > hi[1] || x[2] > hi[2]) return;
            const int T = dt.locateWalk(x, hint);
            if (T < 0 || std::size_t(T) >= region.size() || region[std::size_t(T)] < 0) return;
            hint = T;
            const double hx = size(x);
            const long reach = long(std::ceil(opt.latticeGap * std::max(hx, meanEdge) * 2 / g)) + 1;
            const long gi = long(std::floor(x[0] / g)), gj = long(std::floor(x[1] / g)), gl = long(std::floor(x[2] / g));
            for (long i = gi - reach; i <= gi + reach; ++i)
                for (long j = gj - reach; j <= gj + reach; ++j)
                    for (long l = gl - reach; l <= gl + reach; ++l)
                    {
                        auto it = bgrid.find(gk(i, j, l));
                        if (it == bgrid.end()) continue;
                        for (int b : it->second)
                        {
                            const double* q = &in.xyz[3 * std::size_t(b)];
                            const double d2 = (q[0] - x[0]) * (q[0] - x[0]) + (q[1] - x[1]) * (q[1] - x[1]) + (q[2] - x[2]) * (q[2] - x[2]);
                            const double r = opt.latticeGap * 0.5 * (hx + hVert(b));
                            if (d2 < r * r) return;
                        }
                    }
            pts.insert(pts.end(), x, x + 3);
        };
        cell((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2, L);
        phase("izgara");
        if (zaman) std::fprintf(stderr, "  [tet] izgara: %zu hucre, %zu nokta\n", nCells, pts.size() / 3);
        if (opt.fillInsert)
        {
            // the grid points go into the recovered mesh one by one (protected faces and edges stay; no new Delaunay,
            // no recovery): in the cell order, which is spatially coherent
            std::size_t added = 0;
            for (std::size_t i = 0; 3 * i + 2 < pts.size(); ++i)
                if (dt.addSteiner(pts[3 * i], pts[3 * i + 1], pts[3 * i + 2]) >= 0) ++added;
            if (region.size() < dt.slots()) region.resize(dt.slots(), -1);
            if (!classifyTets(dt, in, region, rep.unreached))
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
            int region, tet;
        };
        std::vector<Cand> cand;
        for (std::size_t t = 0; t < dt.slots(); ++t)
        {
            if (!dt.alive(int(t)) || region[t] < 0) continue;
            const double *a = dt.point(dt.vert(int(t), 0)), *b2 = dt.point(dt.vert(int(t), 1)), *c = dt.point(dt.vert(int(t), 2)), *d = dt.point(dt.vert(int(t), 3));
            Cand k;
            tetdetail::circumcenter(a, b2, c, d, k.x, k.r);
            k.h = (hVert(dt.vert(int(t), 0)) + hVert(dt.vert(int(t), 1)) + hVert(dt.vert(int(t), 2)) + hVert(dt.vert(int(t), 3))) / 4;
            k.region = region[t], k.tet = int(t);
            if (k.r > opt.refine * k.h) cand.push_back(k);
        }
        if (cand.empty()) break;
        std::sort(cand.begin(), cand.end(), [](const Cand& x, const Cand& y) { return x.r > y.r; });
        // points of this pass on a grid: two new points closer than 0.5 h are not both taken
        const double cell = std::max(1e-300, 0.5 * cand.back().h);
        std::unordered_map<std::uint64_t, std::vector<std::array<double, 4>>> grid;
        auto gkey = [&](long i, long j, long k) { return (std::uint64_t(i & 0x1fffff) << 42) | (std::uint64_t(j & 0x1fffff) << 21) | std::uint64_t(k & 0x1fffff); };
        std::size_t added = 0;
        for (const Cand& k : cand)
        {
            const int T = dt.locateTet(k.x, k.tet);
            if (T < 0 || std::size_t(T) >= region.size() || region[std::size_t(T)] != k.region) continue; // outside its volume
            bool close = false;
            for (int i = 0; i < 4 && !close; ++i)
            {
                const double* q = dt.point(dt.vert(T, i));
                close = (q[0] - k.x[0]) * (q[0] - k.x[0]) + (q[1] - k.x[1]) * (q[1] - k.x[1]) + (q[2] - k.x[2]) * (q[2] - k.x[2]) < 0.25 * k.h * k.h;
            }
            const long gi = long(std::floor(k.x[0] / cell)), gj = long(std::floor(k.x[1] / cell)), gk = long(std::floor(k.x[2] / cell));
            const long reach = long(std::ceil(0.5 * k.h / cell));
            for (long i = gi - reach; i <= gi + reach && !close; ++i)
                for (long j = gj - reach; j <= gj + reach && !close; ++j)
                    for (long l = gk - reach; l <= gk + reach && !close; ++l)
                    {
                        auto it = grid.find(gkey(i, j, l));
                        if (it == grid.end()) continue;
                        for (auto& q : it->second)
                            if ((q[0] - k.x[0]) * (q[0] - k.x[0]) + (q[1] - k.x[1]) * (q[1] - k.x[1]) + (q[2] - k.x[2]) * (q[2] - k.x[2]) < 0.25 * std::min(k.h, q[3]) * std::min(k.h, q[3]))
                            {
                                close = true;
                                break;
                            }
                    }
            if (close) continue;
            if (dt.addSteiner(k.x[0], k.x[1], k.x[2]) < 0) continue;
            grid[gkey(gi, gj, gk)].push_back({k.x[0], k.x[1], k.x[2], k.h});
            ++added;
            if (region.size() < dt.slots()) region.resize(dt.slots(), -1);
        }
        rep.passes = std::size_t(pass + 1);
        if (zaman) std::fprintf(stderr, "  [tet] inceltme turu %d: aday %zu, eklenen %zu\n", pass, cand.size(), added);
        if (!classifyTets(dt, in, region, rep.unreached))
        {
            rep.why = "iyilestirmede alan ayrimi bozuldu";
            return rep;
        }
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
        auto tz = [&](const char* w) { if (std::getenv("MIMESH_TET_ZAMAN")) { auto n = std::chrono::steady_clock::now(); std::fprintf(stderr, "  [odt %d] %s %.3f\n", round, w, std::chrono::duration<double>(n - TZ).count()); TZ = n; } };
        // ODT moves on the connectivity of dt: opt.odtInner Jacobi steps (circumcentres from the moved positions), each
        // move kept only if it stays in the vertex's volume (walk in dt: its boundary does not move); then one rebuild
        const std::size_t NP = dt.numAllPoints();
        std::vector<std::array<double, 3>> pos(NP);
        for (std::size_t v = 0; v < NP; ++v)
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
            for (std::size_t t = 0; t < dt.slots(); ++t)
            {
                if (!dt.alive(int(t)) || t >= region.size() || region[t] < 0) continue;
                int v[4];
                for (int i = 0; i < 4; ++i) v[i] = dt.vert(int(t), i);
                const double *a = dt.point(v[0]), *b = dt.point(v[1]), *c = dt.point(v[2]), *d = dt.point(v[3]);
                double cc[3], r;
                tetdetail::circumcenter(a, b, c, d, cc, r);
                const double vol = pred::orient3d(a, b, c, d) / 6;
                if (!(r < 1e300) || !(vol > 0)) continue;
                for (int x : v)
                    if (x >= n0)
                    {
                        auto& s4 = acc[std::size_t(x)];
                        s4[0] += vol * cc[0], s4[1] += vol * cc[1], s4[2] += vol * cc[2], s4[3] += vol;
                    }
            }
            std::vector<int> queue;
            std::size_t movedN = 0;
            for (std::size_t x = std::size_t(n0); x < NP; ++x)
            {
                if (!seen[x] || outV[x] || (x < pinned.size() && pinned[x]) || !(acc[x][3] > 0)) continue;
                const double m[3] = {acc[x][0] / acc[x][3], acc[x][1] / acc[x][3], acc[x][2] / acc[x][3]};
                const std::vector<int> S = dt.star(int(x));
                bool inside = !S.empty();
                for (int t : S) inside = inside && std::size_t(t) < region.size() && region[std::size_t(t)] == vreg[x];
                if (!inside || !dt.moveVertex(int(x), m, S)) continue;
                ++movedN;
                queue.insert(queue.end(), S.begin(), S.end());
            }
            tz("tasima");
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
                const int T = dt.locateTet(m, vtet[x]);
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
            const auto im = dt.improve(region, opt.sliverFix, 6, int(in.numPoints()));
            rep.edgeFlips += im.edgeFlips, rep.faceFlips += im.faceFlips, rep.moves += im.moves;
        }
        goto output;
    }
    // slivers between four surface points can be neither flipped (all their vertices are fixed and the flips keep the
    // surface) nor smoothed: a point at their centroid splits them, then its moves repair the neighbourhood
    for (int round = 0; round < 3; ++round)
    {
        const auto im = dt.improve(region, 0.35, 12, int(in.numPoints()));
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
        const auto im = dt.improve(region, 0.35, 12, int(in.numPoints()));
        rep.edgeFlips += im.edgeFlips, rep.faceFlips += im.faceFlips, rep.moves += im.moves;
    }
output:
    phase("iyilestirme");
    // output
    const int n = int(in.numPoints());
    std::unordered_map<int, int> newIndex;
    for (std::size_t t = 0; t < dt.slots(); ++t)
    {
        if (!dt.alive(int(t)) || region[t] < 0) continue;
        int v[4];
        for (int i = 0; i < 4; ++i)
        {
            v[i] = dt.vert(int(t), i);
            if (v[i] >= n)
            {
                auto it = newIndex.find(v[i]);
                if (it == newIndex.end())
                {
                    const int k = n + int(out.newVolume.size());
                    const double* x = dt.point(v[i]);
                    out.newXyz.insert(out.newXyz.end(), x, x + 3), out.newVolume.push_back(in.volumes[std::size_t(region[t])].tag);
                    it = newIndex.emplace(v[i], k).first;
                }
                v[i] = it->second;
            }
        }
        out.tet.insert(out.tet.end(), v, v + 4), out.tetVolume.push_back(in.volumes[std::size_t(region[t])].tag);
        const double md = tetdetail::minDihedral(dt.point(dt.vert(int(t), 0)), dt.point(dt.vert(int(t), 1)), dt.point(dt.vert(int(t), 2)), dt.point(dt.vert(int(t), 3)));
        rep.minDihedral = std::min(rep.minDihedral, md);
        rep.below5 += md < 5, rep.below10 += md < 10, rep.below20 += md < 20;
        {
            const double* X[4] = {dt.point(dt.vert(int(t), 0)), dt.point(dt.vert(int(t), 1)), dt.point(dt.vert(int(t), 2)), dt.point(dt.vert(int(t), 3))};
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
            rep.wellCentred += well;
        }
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
