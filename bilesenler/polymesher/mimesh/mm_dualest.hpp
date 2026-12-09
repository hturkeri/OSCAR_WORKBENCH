// MiMesh: estimate of polyMesher's polyhedral dual of a tet mesh, for tuning the tets without a polyMesher run.
// Dual point of a tet: its circumcentre when all barycentric coordinates of it are >= 0.04 (polyMesher's dualSafeZone),
// otherwise blended towards the centroid (polyMesher's 'blend' rule). Dual face of an interior edge: the polygon of the
// dual points of its tet ring; its non-orthogonality: the angle between its area vector and the edge.
// One cell per tet vertex. No boundary layer, no optimisation: compare meshers on the same input, not with final stats.
#pragma once
#include "mm_tetmesh.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <set>
#include <unordered_set>
#include <vector>

namespace pm { namespace mimesh {

struct DualStats
{
    double avg = 0, max = 0, over40 = 0, circ = 0;
    std::size_t cells = 0, faces = 0;
};

inline DualStats dualEstimate(const std::vector<double>& X, const std::vector<int>& T)
{
    DualStats ds;
    const std::size_t n = T.size() / 4;
    std::vector<std::array<double, 3>> dp(n);
    std::size_t nCirc = 0;
    std::unordered_set<int> verts;
    for (std::size_t t = 0; t < n; ++t)
    {
        const double* P[4];
        for (int j = 0; j < 4; ++j) P[j] = &X[3 * std::size_t(T[4 * t + std::size_t(j)])], verts.insert(T[4 * t + std::size_t(j)]);
        double cen[3], cc[3], r;
        for (int k = 0; k < 3; ++k) cen[k] = (P[0][k] + P[1][k] + P[2][k] + P[3][k]) / 4;
        tetdetail::circumcenter(P[0], P[1], P[2], P[3], cc, r);
        const double vol = pred::orient3d(P[0], P[1], P[2], P[3]);
        double alpha = 1;
        if (!(r < 1e300) || !(vol != 0)) alpha = 0;
        else
            for (int i = 0; i < 4; ++i)
            {
                const double* Q[4] = {P[0], P[1], P[2], P[3]};
                Q[i] = cc;
                const double lam = pred::orient3d(Q[0], Q[1], Q[2], Q[3]) / vol;
                if (lam < 0.04) alpha = std::min(alpha, (0.25 - 0.04) / (0.25 - lam));
            }
        nCirc += alpha >= 1;
        for (int k = 0; k < 3; ++k) dp[t][std::size_t(k)] = cen[k] + alpha * (cc[k] - cen[k]);
    }
    ds.cells = verts.size(), ds.circ = n ? double(nCirc) / double(n) : 0;
    // faces -> tets, boundary edges
    auto fkey = [](int a, int b, int c) {
        int v[3] = {a, b, c};
        std::sort(v, v + 3);
        return std::array<int, 3>{v[0], v[1], v[2]};
    };
    std::map<std::array<int, 3>, std::vector<int>> f2t;
    for (std::size_t t = 0; t < n; ++t)
        for (int i = 0; i < 4; ++i)
        {
            int w[3], k = 0;
            for (int j = 0; j < 4; ++j)
                if (j != i) w[k++] = T[4 * t + std::size_t(j)];
            f2t[fkey(w[0], w[1], w[2])].push_back(int(t));
        }
    std::set<std::pair<int, int>> bnd;
    std::map<std::pair<int, int>, std::vector<int>> e2t;
    for (auto& [f, ts] : f2t)
        if (ts.size() == 1)
            bnd.insert({f[0], f[1]}), bnd.insert({f[0], f[2]}), bnd.insert({f[1], f[2]});
    for (std::size_t t = 0; t < n; ++t)
        for (int i = 0; i < 4; ++i)
            for (int j = i + 1; j < 4; ++j)
            {
                int a = T[4 * t + std::size_t(i)], b = T[4 * t + std::size_t(j)];
                if (a > b) std::swap(a, b);
                e2t[{a, b}].push_back(int(t));
            }
    double sum = 0;
    std::size_t over = 0;
    for (auto& [e, ts] : e2t)
    {
        if (bnd.count(e)) continue;
        // order the ring: neighbours share a face (a, b, x)
        std::vector<int> ring{ts[0]}, used(ts.size(), 0);
        used[0] = 1;
        for (std::size_t step = 1; step < ts.size(); ++step)
        {
            const int cur = ring.back();
            int nxt = -1;
            for (std::size_t q = 0; q < ts.size() && nxt < 0; ++q)
            {
                if (used[q]) continue;
                int sh = 0;
                for (int i = 0; i < 4; ++i)
                    for (int j = 0; j < 4; ++j) sh += T[4 * std::size_t(cur) + std::size_t(i)] == T[4 * std::size_t(ts[q]) + std::size_t(j)];
                if (sh == 3) nxt = int(q);
            }
            if (nxt < 0) break;
            used[std::size_t(nxt)] = 1, ring.push_back(ts[std::size_t(nxt)]);
        }
        if (ring.size() != ts.size() || ring.size() < 3) continue;
        double A[3] = {0, 0, 0};
        const auto& o = dp[std::size_t(ring[0])];
        for (std::size_t k = 1; k + 1 < ring.size(); ++k)
        {
            const auto& p = dp[std::size_t(ring[k])];
            const auto& q = dp[std::size_t(ring[k + 1])];
            const double u[3] = {p[0] - o[0], p[1] - o[1], p[2] - o[2]}, w[3] = {q[0] - o[0], q[1] - o[1], q[2] - o[2]};
            A[0] += u[1] * w[2] - u[2] * w[1], A[1] += u[2] * w[0] - u[0] * w[2], A[2] += u[0] * w[1] - u[1] * w[0];
        }
        const double* pa = &X[3 * std::size_t(e.first)];
        const double* pb = &X[3 * std::size_t(e.second)];
        const double d[3] = {pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]};
        const double la = std::sqrt(A[0] * A[0] + A[1] * A[1] + A[2] * A[2]), ld = std::sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
        if (!(la > 0) || !(ld > 0)) continue;
        const double c = std::fabs(A[0] * d[0] + A[1] * d[1] + A[2] * d[2]) / (la * ld);
        const double ang = std::acos(std::min(1.0, c)) * 57.29577951308232;
        sum += ang, ds.max = std::max(ds.max, ang), over += ang > 40, ++ds.faces;
    }
    ds.avg = ds.faces ? sum / double(ds.faces) : 0;
    ds.over40 = ds.faces ? 100.0 * double(over) / double(ds.faces) : 0;
    return ds;
}

}} // namespace pm::mimesh
