// MiMesh Faz 2: parametre duzlemi ucgen ag ureticisi (mimesh/mm_tri2d.hpp) - bagimsiz birim testleri (Gmsh gerekmez)
#include "mimesh/mm_tri2d.hpp"
#include <cmath>
#include <cstdio>
#include <map>

using namespace pm::mimesh::tri2d;
static int nPass = 0, nFail = 0;
static void checkTrue(const char* what, const char* detail, bool ok)
{
    std::printf("%s %s (%s)\n", ok ? "PASS" : "FAIL", what, detail);
    (ok ? nPass : nFail)++;
}

struct Stat
{
    double qmin = 1, qavg = 0, lavg = 0;
    int inverted = 0, nonManifold = 0, boundaryEdges = 0;
    long euler = 0;
    bool boundaryKept = true;
};

static Stat stat(const Result& r, const Mesher::MetricFn& M, const std::vector<std::vector<V2>>& loops)
{
    Stat s;
    std::map<std::pair<int, int>, int> e;
    double ls = 0;
    int nl = 0;
    for (auto& t : r.tris)
    {
        const V2 &a = r.pts[t[0]], &b = r.pts[t[1]], &c = r.pts[t[2]];
        const Metric m = M((a.u + b.u + c.u) / 3, (a.v + b.v + c.v) / 3);
        const double q = detail::quality(m, a, b, c);
        s.qmin = std::min(s.qmin, q), s.qavg += q, s.inverted += q <= 0;
        for (int k = 0; k < 3; ++k)
        {
            const int x = t[k], y = t[(k + 1) % 3];
            e[{std::min(x, y), std::max(x, y)}]++;
            ls += std::sqrt(detail::len2(m, r.pts[y].u - r.pts[x].u, r.pts[y].v - r.pts[x].v)), ++nl;
        }
    }
    s.qavg /= double(r.tris.size()), s.lavg = ls / nl;
    for (auto& [k, v] : e) s.nonManifold += v > 2, s.boundaryEdges += v == 1;
    s.euler = long(r.pts.size()) - long(e.size()) + long(r.tris.size());
    // every input segment is an edge of the mesh, the input points come first and unchanged
    size_t base = 0;
    for (auto& L : loops)
    {
        for (size_t i = 0; i < L.size(); ++i)
        {
            const int a = int(base + i), b = int(base + (i + 1) % L.size());
            s.boundaryKept = s.boundaryKept && e.count({std::min(a, b), std::max(a, b)}) && r.pts[a].u == L[i].u && r.pts[a].v == L[i].v;
        }
        base += L.size();
    }
    return s;
}

static std::vector<V2> square(int n, double x0, double y0, double s, bool rev)
{
    std::vector<V2> L;
    for (int k = 0; k < 4 * n; ++k)
    {
        const int side = k / n;
        const double f = double(k % n) / n;
        V2 p = side == 0 ? V2{x0 + f * s, y0} : side == 1 ? V2{x0 + s, y0 + f * s} : side == 2 ? V2{x0 + s - f * s, y0 + s} : V2{x0, y0 + s - f * s};
        L.push_back(p);
    }
    if (rev) std::reverse(L.begin(), L.end());
    return L;
}

static void caseRun(const char* name, const std::vector<std::vector<V2>>& loops, const Mesher::MetricFn& M, int holes, double qminLimit, double lo, double hi)
{
    Mesher m;
    const Result r = m.run(loops, M);
    char d[256];
    std::snprintf(d, sizeof d, "%s: %s", name, r.error.empty() ? "ok" : r.error.c_str());
    checkTrue("mesh produced", d, r.error.empty() && !r.tris.empty());
    if (!r.error.empty()) return;
    const Stat s = stat(r, M, loops);
    size_t nb = 0;
    for (auto& L : loops) nb += L.size();
    std::snprintf(d, sizeof d, "%s: %zu tris, qmin %.3f, qavg %.3f, mean edge %.3f", name, r.tris.size(), s.qmin, s.qavg, s.lavg);
    checkTrue("no inverted triangle", d, s.inverted == 0);
    checkTrue("manifold, boundary = input segments", d, s.nonManifold == 0 && s.boundaryEdges == int(nb) && s.boundaryKept);
    checkTrue("Euler characteristic 1 - holes", d, s.euler == 1 - holes);
    checkTrue("minimum quality", d, s.qmin >= qminLimit);
    checkTrue("mean edge length in the metric near 1", d, s.lavg >= lo && s.lavg <= hi);
}

int main()
{
    caseRun("unit square h=0.1", {square(10, 0, 0, 1, false)}, [](double, double) { return Metric{100, 0, 100}; }, 0, 0.8, 0.9, 1.1);
    caseRun("square with hole h=0.02 (hole given clockwise)", {square(50, 0, 0, 1, false), square(10, 0.3, 0.3, 0.2, true)},
            [](double, double) { return Metric{2500, 0, 2500}; }, 1, 0.8, 0.9, 1.1);
    caseRun("square with hole (both counter-clockwise)", {square(50, 0, 0, 1, false), square(10, 0.3, 0.3, 0.2, false)},
            [](double, double) { return Metric{2500, 0, 2500}; }, 1, 0.8, 0.9, 1.1);
    caseRun("graded size 0.02 .. 0.12", {square(20, 0, 0, 1, false)}, [](double u, double) { const double h = 0.02 + 0.1 * u; return Metric{1 / (h * h), 0, 1 / (h * h)}; }, 0,
            0.5, 0.85, 1.15);
    {
        // anisotropic parameter plane (cylinder-like: u stretched 100x)
        std::vector<V2> L;
        for (int i = 0; i < 100; ++i) L.push_back({i * 0.01, 0});
        for (int j = 0; j < 10; ++j) L.push_back({1, j * 0.1});
        for (int i = 0; i < 100; ++i) L.push_back({1 - i * 0.01, 1});
        for (int j = 0; j < 10; ++j) L.push_back({0, 1 - j * 0.1});
        caseRun("anisotropic metric (100:1)", {L}, [](double, double) { return Metric{10000, 0, 100}; }, 0, 0.8, 0.9, 1.1);
    }
    {
        // sheared metric (off-diagonal term)
        caseRun("sheared metric", {square(20, 0, 0, 1, false)}, [](double, double) { return Metric{400, 300, 400}; }, 0, 0.7, 0.85, 1.15);
    }
    {
        // L-shape with a reflex corner
        std::vector<V2> L;
        auto seg = [&](V2 a, V2 b, int n) { for (int i = 0; i < n; ++i) L.push_back({a.u + (b.u - a.u) * i / n, a.v + (b.v - a.v) * i / n}); };
        seg({0, 0}, {2, 0}, 20), seg({2, 0}, {2, 1}, 10), seg({2, 1}, {1, 1}, 10), seg({1, 1}, {1, 2}, 10), seg({1, 2}, {0, 2}, 10), seg({0, 2}, {0, 0}, 20);
        caseRun("L-shape", {L}, [](double, double) { return Metric{100, 0, 100}; }, 0, 0.75, 0.9, 1.1);
    }
    {
        // 10 degree wedge (keskin_kama): the tip triangle is bounded by the corner angle; the rescue pass must not split
        // it (a centroid point there dropped qmin from 0.30 to 0.13)
        const double a = 10 * M_PI / 180;
        std::vector<V2> L;
        for (int i = 0; i <= 10; ++i) L.push_back({double(i), 0});                // bottom side, tip at the origin
        for (int i = 10; i > 0; --i) L.push_back({i * std::cos(a), i * std::sin(a)}); // top side back to the tip
        caseRun("10 degree wedge, tip not split", {L}, [](double, double) { return Metric{1, 0, 1}; }, 0, 0.25, 0.75, 1.2);
    }
    {
        // strip narrower than the size (cad_dikis sliver face): no interior point, the slivers are the best possible
        std::vector<V2> L;
        for (int i = 0; i < 10; ++i) L.push_back({double(i), 0});
        for (int i = 10; i > 0; --i) L.push_back({double(i), 0.2});
        L.push_back({0, 0.2});
        Mesher m;
        const Result r = m.run({L}, [](double, double) { return Metric{1, 0, 1}; });
        char d[128];
        std::snprintf(d, sizeof d, "%zu points, %zu on the boundary", r.pts.size(), r.nBoundary);
        checkTrue("strip 0.2 x 10 at size 1: no interior point", d, r.error.empty() && r.pts.size() == r.nBoundary && r.tris.size() == r.nBoundary - 2);
    }
    {
        // reproducible: same input, same output
        Mesher a, b;
        auto M = [](double u, double v) { return Metric{400 + 100 * u, 0, 400 + 50 * v}; };
        const Result r1 = a.run({square(20, 0, 0, 1, false)}, M), r2 = b.run({square(20, 0, 0, 1, false)}, M);
        bool same = r1.tris == r2.tris && r1.pts.size() == r2.pts.size();
        for (size_t i = 0; same && i < r1.pts.size(); ++i) same = r1.pts[i].u == r2.pts[i].u && r1.pts[i].v == r2.pts[i].v;
        checkTrue("reproducible", "two runs, bit-identical points and triangles", same);
    }
    {
        Mesher m;
        std::vector<V2> L{{0, 0}, {1, 0}, {1, 1}, {0, 1}, {0.5, 0.5}, {2, 0.5}}; // self-intersecting loop
        const Result r = m.run({L}, [](double, double) { return Metric{100, 0, 100}; });
        checkTrue("self-intersecting loop is reported, not meshed", r.error.c_str(), !r.error.empty() && r.tris.empty());
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
