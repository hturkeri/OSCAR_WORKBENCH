// convex_tests.cpp - unit tests of pm_convex.hpp (concave cells: face pairs merged, core points moved).
// Plain main(), no framework.  Build and run from the repository root:
//   g++ -O1 -std=c++17 -pthread -I. tests/cpp/convex_tests.cpp -o convex_tests && ./convex_tests
// Every check prints PASS/FAIL.  Exit code 1 if any check fails.
#include "pm_convex.hpp"

#include <cstdio>
#include <cstring>
#include <string>
#include <thread>

static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& detail, bool ok)
{
    std::printf("%-72s | %-60s | %s\n", name.c_str(), detail.c_str(), ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

struct F
{
    std::vector<int> v;
    int o, n; // n < 0: boundary patch -1 - n
};
static pcx::Mesh build(std::vector<pcx::V> pts, const std::vector<F>& f, int nCells, int nPatches)
{
    pcx::Mesh m;
    m.pts = std::move(pts), m.nCells = nCells, m.patchSize.assign(size_t(nPatches), 0);
    std::vector<F> in, out;
    for (const F& x : f) (x.n < 0 ? out : in).push_back(x);
    std::stable_sort(in.begin(), in.end(), [](const F& a, const F& b) { return a.o != b.o ? a.o < b.o : a.n < b.n; });
    std::stable_sort(out.begin(), out.end(), [](const F& a, const F& b) { return a.n > b.n; });
    for (const F& x : in) m.faces.push_back(x.v), m.owner.push_back(x.o), m.neigh.push_back(x.n);
    for (const F& x : out) m.faces.push_back(x.v), m.owner.push_back(x.o), ++m.patchSize[size_t(-1 - x.n)];
    return m;
}
// bricks in an n x n x n box: the odd columns (x) are shifted by half a cell in y, so that every cell inside has two
// quads in one plane that lead to two different neighbours
static pcx::Mesh bricks(int n)
{
    std::vector<pcx::V> p;
    std::vector<F> f;
    auto P = [&](int i, int h, int k) { return i + (n + 1) * (h + (2 * n + 1) * k); }; // (i, h / 2, k)
    for (int k = 0; k <= n; ++k)
        for (int h = 0; h <= 2 * n; ++h)
            for (int i = 0; i <= n; ++i) p.push_back({double(i), 0.5 * h, double(k)});
    std::vector<std::vector<int>> at(size_t(n), std::vector<int>(size_t(2 * n))); // column, half cell -> cell of layer k = 0
    int layer = 0;
    for (int i = 0; i < n; ++i)
        for (int h = 0; h < 2 * n; ++h)
        {
            if (h && (h + i) % 2 == 0) ++layer;
            at[size_t(i)][size_t(h)] = layer;
            if (h == 2 * n - 1) ++layer;
        }
    auto A = [&](int i, int h) { return at[size_t(i)][size_t(h)]; };
    for (int k = 0; k < n; ++k)
        for (int i = 0; i < n; ++i)
            for (int h = 0, e; h < 2 * n; h = e)
            {
                for (e = h + 1; e < 2 * n && A(i, e) == A(i, h);) ++e;
                const int c = A(i, h) + layer * k;
                if (!i) f.push_back({{P(0, h, k), P(0, h, k + 1), P(0, e, k + 1), P(0, e, k)}, c, -1});
                if (i + 1 == n) f.push_back({{P(n, h, k), P(n, e, k), P(n, e, k + 1), P(n, h, k + 1)}, c, -1});
                else
                    for (int q = h; q < e; ++q) f.push_back({{P(i + 1, q, k), P(i + 1, q + 1, k), P(i + 1, q + 1, k + 1), P(i + 1, q, k + 1)}, c, A(i + 1, q) + layer * k});
                f.push_back({{P(i, e, k), P(i, e, k + 1), P(i + 1, e, k + 1), P(i + 1, e, k)}, c, e < 2 * n ? A(i, e) + layer * k : -1});
                if (!h) f.push_back({{P(i, 0, k), P(i + 1, 0, k), P(i + 1, 0, k + 1), P(i, 0, k + 1)}, c, -1});
                for (int z : {k, k + 1})
                {
                    if (z == k && k) continue;
                    std::vector<int> v;
                    for (int q = h; q <= e; q += i + 1 < n ? 1 : e - h) v.push_back(P(i + 1, q, z));
                    for (int q = e; q >= h; q -= i ? 1 : e - h) v.push_back(P(i, q, z));
                    if (z == k) std::reverse(v.begin(), v.end());
                    f.push_back({v, c, z == k || z == n ? -1 : c + layer});
                }
            }
    return build(std::move(p), f, layer * n, 1);
}
// two unit cubes along x; the face between them (x = 1) is written as two quads with the common edge at x = 1 + bend
static pcx::Mesh splitPair(double bend)
{
    std::vector<pcx::V> p;
    for (int i = 0; i < 3; ++i)
        for (int k = 0; k < 2; ++k)
            for (int j = 0; j < 2; ++j) p.push_back({double(i), double(j), double(k)}); // 4 i + 2 k + j
    p.push_back({1 + bend, 0.5, 0}), p.push_back({1 + bend, 0.5, 1});                    // 12, 13
    auto q = [](int i, int j, int k) { return 4 * i + 2 * k + j; };
    std::vector<F> f = {{{q(1, 0, 0), 12, 13, q(1, 0, 1)}, 0, 1}, {{12, q(1, 1, 0), q(1, 1, 1), 13}, 0, 1}};
    for (int c = 0; c < 2; ++c)
    {
        f.push_back({{q(c, 0, 0), q(c + 1, 0, 0), q(c + 1, 0, 1), q(c, 0, 1)}, c, -1});
        f.push_back({{q(c, 1, 0), q(c, 1, 1), q(c + 1, 1, 1), q(c + 1, 1, 0)}, c, -1});
    }
    f.push_back({{q(0, 0, 0), q(0, 1, 0), q(1, 1, 0), 12, q(1, 0, 0)}, 0, -1}), f.push_back({{q(0, 0, 1), q(1, 0, 1), 13, q(1, 1, 1), q(0, 1, 1)}, 0, -1});
    f.push_back({{q(1, 0, 0), 12, q(1, 1, 0), q(2, 1, 0), q(2, 0, 0)}, 1, -1}), f.push_back({{q(1, 0, 1), q(2, 0, 1), q(2, 1, 1), q(1, 1, 1), 13}, 1, -1});
    f.push_back({{q(0, 0, 0), q(0, 0, 1), q(0, 1, 1), q(0, 1, 0)}, 0, -1}), f.push_back({{q(2, 0, 0), q(2, 1, 0), q(2, 1, 1), q(2, 0, 1)}, 1, -1});
    return build(std::move(p), f, 2, 1);
}
// one unit cube, periodic in x (patches 1 and 2), both periodic sides written as two quads
static pcx::Mesh splitPeriodic(double bend)
{
    std::vector<pcx::V> p;
    for (int i = 0; i < 2; ++i)
    {
        for (int k = 0; k < 2; ++k)
            for (int j = 0; j < 2; ++j) p.push_back({double(i), double(j), double(k)}); // 6 i + 2 k + j
        p.push_back({i + bend, 0.5, 0}), p.push_back({i + bend, 0.5, 1});              // 6 i + 4, 6 i + 5
    }
    const std::vector<F> f = {{{0, 6, 8, 2}, 0, -1}, {{1, 3, 9, 7}, 0, -1}, {{0, 4, 1, 7, 10, 6}, 0, -1}, {{2, 8, 11, 9, 3, 5}, 0, -1},
         {{0, 2, 5, 4}, 0, -2}, {{4, 5, 3, 1}, 0, -2}, {{6, 10, 11, 8}, 0, -3}, {{10, 7, 9, 11}, 0, -3}};
    pcx::Mesh m = build(std::move(p), f, 1, 3);
    m.partner = {-1, -1, -1, -1, 6, 7, 4, 5};
    m.imageOf = {0, 0, 0, 0, 0, 0, 1, 1};
    m.image = {{1, 0, 0, -1, 0, 1, 0, 0, 0, 0, 1, 0}, {1, 0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0}};
    return m;
}
static long concave(const pcx::Mesh& m, const pcx::Options& o)
{
    pcx::Geo g;
    pcx::geometry(m, g, o);
    long a = 0, s = 0;
    pcx::count(m, g, o, a, s);
    return a;
}
static bool closed(const pcx::Mesh& m, double& volume)
{
    pcx::Geo g;
    pcx::geometry(m, g, pcx::Options());
    std::vector<pcx::V> s(size_t(m.nCells));
    for (size_t f = 0; f < m.owner.size(); ++f)
    {
        s[size_t(m.owner[f])] = s[size_t(m.owner[f])] + g.fS[f];
        if (f < m.neigh.size()) s[size_t(m.neigh[f])] = s[size_t(m.neigh[f])] - g.fS[f];
    }
    bool ok = true;
    volume = 0;
    for (int c = 0; c < m.nCells; ++c) ok = ok && pcx::mag(s[size_t(c)]) < 1e-12 && g.vol[size_t(c)] > 0, volume += g.vol[size_t(c)];
    return ok;
}

int main()
{
    pcx::Options o;
    double vol = 0;
    { // (0) the blocks of a large mesh on many cores: items x blocks is above 2^31 (long is 32-bit on Windows)
        const long n = 8561994, parts = 16 * 22;
        long at = 0;
        bool ok = true;
        for (long i = 0; i < parts; ++i) ok = ok && pcx::blockStart(n, i, parts) == at && pcx::blockStart(n, i + 1, parts) > at, at = pcx::blockStart(n, i + 1, parts);
        check("blocks of 8.6 million faces on 22 threads cover the list once", std::to_string(at), ok && at == n);
    }
    { // (1) pairs of faces
        pcx::Mesh m = splitPair(0.01);
        check("pair with a small bend: a cell is concave", std::to_string(concave(m, o)), closed(m, vol) && concave(m, o) == 1);
        pcx::Geo g;
        pcx::Stats st;
        pcx::geometry(m, g, o), pcx::mergePairs(m, g, o, st);
        check("  the two quads become one face with 6 points", std::to_string(st.merged) + " merged", st.merged == 1 && m.nInternal() == 1 && m.faces[0].size() == 6);
        check("  no concave cell left, cells closed, volume kept", std::to_string(vol), concave(m, o) == 0 && closed(m, vol) && std::abs(vol - 2) < 1e-6);
        check("  no point dropped", "", m.pts.size() == 14);
    }
    {
        pcx::Mesh m = splitPair(0.2); // 44 degrees between the quads
        pcx::Geo g;
        pcx::Stats st;
        pcx::geometry(m, g, o), pcx::mergePairs(m, g, o, st);
        check("pair with a real bend stays two faces", std::to_string(st.merged) + " merged", st.merged == 0 && m.nInternal() == 2);
    }
    { // periodic sides together
        pcx::Mesh m = splitPeriodic(0.005);
        check("periodic pair: test mesh is closed", "", closed(m, vol));
        pcx::Geo g;
        pcx::Stats st;
        pcx::geometry(m, g, o), pcx::mergePairs(m, g, o, st);
        check("periodic pair: merged on both sides", std::to_string(st.mergedBoundary) + " merged", st.mergedBoundary == 2 && m.patchSize == std::vector<int>({4, 1, 1}));
        bool same = m.faces.size() == 6 && m.faces[4].size() == 6 && m.faces[5].size() == 6;
        for (int k = 0; same && k < 6; ++k)
        {
            const pcx::V a = m.pts[size_t(m.faces[4][size_t(k)])], b = m.pts[size_t(m.faces[5][size_t((6 - k) % 6)])];
            same = pcx::mag(a + pcx::V{1, 0, 0} - b) < 1e-14;
        }
        check("periodic pair: first point shared, order reversed", "", same && closed(m, vol));
        m = splitPeriodic(0.005), st = pcx::Stats();
        pcx::Options off;
        off.mergeCoupled = false;
        pcx::geometry(m, g, off), pcx::mergePairs(m, g, off, st);
        check("periodic pair: left alone with mergeCoupled off", "", st.mergedBoundary == 0 && m.faces.size() == 8);
    }
    { // (2) point motion: bricks whose inner points were pushed around
        const int n = 8;
        pcx::Mesh m = bricks(n);
        check("bricks: closed cells", "", closed(m, vol) && std::abs(vol - n * n * n) < 1e-9);
        uint64_t r = 1;
        std::vector<char> fixed(m.pts.size(), 0);
        for (size_t i = 0; i < m.pts.size(); ++i)
        {
            pcx::V& p = m.pts[i];
            const bool in = p.x > 0 && p.x < n && p.y > 0 && p.y < n && p.z > 0 && p.z < n;
            fixed[i] = !in || p.x < 2.5; // two layers of points held, as those of a boundary layer
            if (!in) continue;
            double d[3];
            for (double& x : d) r = pcx::mix(r + 0x9e3779b97f4a7c15ull), x = (double(r >> 11) / 9007199254740992.0 - 0.5) * 0.1;
            p = p + pcx::V{d[0], d[1], d[2]};
        }
        const pcx::Mesh before = m;
        const long c0 = concave(m, o);
        auto run = [&](const pcx::Options& q) {
            pcx::Mesh t = before;
            pcx::Geo g;
            pcx::Stats st;
            pcx::geometry(t, g, q), pcx::movePoints(t, g, q, fixed, st);
            return t;
        };
        const pcx::Mesh a = run(o);
        const long c1 = concave(a, o);
        check("disturbed bricks: fewer than half of the concave cells left", std::to_string(c0) + " -> " + std::to_string(c1), c0 > 50 && c1 < c0 / 2);
        bool held = true;
        for (size_t i = 0; i < fixed.size(); ++i) held = held && (!fixed[i] || pcx::mag(a.pts[i] - before.pts[i]) == 0);
        check("disturbed bricks: fixed points did not move", "", held);
        check("disturbed bricks: cells valid, total volume kept", std::to_string(vol), closed(a, vol) && std::abs(vol - n * n * n) < 1e-9 * n * n * n);
        pcx::Options par = o;
        par.parallel = [](long cnt, const std::function<void(long, long)>& fn) {
            std::vector<std::thread> t;
            for (int k = 0; k < 4; ++k) t.emplace_back([=, &fn] { fn(cnt * k / 4, cnt * (k + 1) / 4); });
            for (auto& x : t) x.join();
        };
        const pcx::Mesh b = run(par);
        check("disturbed bricks: 4 threads give the same points", "bitwise", !std::memcmp(a.pts.data(), b.pts.data(), a.pts.size() * sizeof(pcx::V)));
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
