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
#include <unordered_map>

namespace pm { namespace mimesh {

struct TetMeshReport
{
    ConformityReport boundary;
    bool ok = false;
    std::string why;
    std::size_t tets = 0, newPoints = 0, passes = 0, unreached = 0;
    double minDihedral = 180, seconds = 0;
    std::size_t below5 = 0, below10 = 0, below20 = 0;
    std::size_t edgeFlips = 0, faceFlips = 0, moves = 0, splits = 0;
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

inline TetMeshReport meshTets(const TetInput& in, TetOutput& out)
{
    TetMeshReport rep;
    const auto t0 = std::chrono::steady_clock::now();
    Delaunay3 dt(in.xyz);
    rep.boundary = harvestConformity(in, dt, false, true);
    const ConformityReport& b = rep.boundary;
    if (b.edgeStuck + b.edgeCol + b.faceStuck + b.faceCol > 0 || !b.structureAfter)
    {
        rep.why = "sinir kurtarilamadi";
        for (auto& v : in.volumes) out.failures.push_back({v.tag, "sinir_kurtarma", 0, 0, 0, rep.why});
        return rep;
    }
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
    std::vector<int> region;
    if (!classifyTets(dt, in, region, rep.unreached))
    {
        rep.why = "hacimler korunan yuz olmadan birbirine degiyor";
        for (auto& v : in.volumes) out.failures.push_back({v.tag, "alan_ayrimi", 0, 0, 0, rep.why});
        return rep;
    }
    // refinement by circumcenters
    for (int pass = 0; pass < 40; ++pass)
    {
        struct Cand
        {
            double r, x[3], h;
            int region;
        };
        std::vector<Cand> cand;
        for (std::size_t t = 0; t < dt.slots(); ++t)
        {
            if (!dt.alive(int(t)) || region[t] < 0) continue;
            const double *a = dt.point(dt.vert(int(t), 0)), *b2 = dt.point(dt.vert(int(t), 1)), *c = dt.point(dt.vert(int(t), 2)), *d = dt.point(dt.vert(int(t), 3));
            Cand k;
            tetdetail::circumcenter(a, b2, c, d, k.x, k.r);
            const double g[3] = {(a[0] + b2[0] + c[0] + d[0]) / 4, (a[1] + b2[1] + c[1] + d[1]) / 4, (a[2] + b2[2] + c[2] + d[2]) / 4};
            k.h = size(g), k.region = region[t];
            if (k.r > 0.8 * k.h) cand.push_back(k);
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
            const int T = dt.locateTet(k.x);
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
        if (!classifyTets(dt, in, region, rep.unreached))
        {
            rep.why = "iyilestirmede alan ayrimi bozuldu";
            return rep;
        }
        if (!added) break;
    }
    // quality: flips and moves of the inner points on the poor tets
    // slivers between four surface points can be neither flipped (all their vertices are fixed and the flips keep the
    // surface) nor smoothed: a point at their centroid splits them, then its moves repair the neighbourhood
    for (int round = 0; round < 3; ++round)
    {
        const auto im = dt.improve(region, 0.35, 12, int(in.numPoints()) + 4);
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
        const auto im = dt.improve(region, 0.35, 12, int(in.numPoints()) + 4);
        rep.edgeFlips += im.edgeFlips, rep.faceFlips += im.faceFlips, rep.moves += im.moves;
    }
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
    }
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
