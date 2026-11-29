// tetextract_tests.cpp - unit tests of pm_tetextract.hpp (TetFaceCount: face multiplicities of a tet list; tetCompact:
// first-appearance numbering of a Gmsh tet list).  The parallel paths must give exactly what the serial code gives, for
// every thread count.  Plain main(), no framework.  Build and run from the repository root:
//   g++ -O1 -std=c++17 -fopenmp -I. tests/cpp/tetextract_tests.cpp -o tetextract_tests && ./tetextract_tests
// Exit code 1 if any check fails.
#include "pm_tetextract.hpp"

#include <cstdio>
#include <map>
#include <random>
#include <string>

static int nPass = 0, nFail = 0;
static void check(const std::string& name, bool ok)
{
    std::printf("%-70s | %s\n", name.c_str(), ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

struct P3
{
    double x, y, z;
};

// regular grid cut into 6 tets per cube (conforming), nodes numbered shuffled; plus a few duplicated tets (faces used 3x)
static std::vector<std::array<int, 4>> gridTets(int n, std::mt19937& rng, int& nNodes)
{
    const int N = n + 1;
    nNodes = N * N * N;
    std::vector<int> perm(nNodes);
    for (int i = 0; i < nNodes; ++i) perm[i] = i;
    std::shuffle(perm.begin(), perm.end(), rng);
    auto id = [&](int i, int j, int k) { return perm[(i * N + j) * N + k]; };
    static const int tt[6][4][3] = {{{0, 0, 0}, {1, 0, 0}, {1, 1, 0}, {1, 1, 1}}, {{0, 0, 0}, {1, 0, 0}, {1, 0, 1}, {1, 1, 1}},
                                    {{0, 0, 0}, {0, 1, 0}, {1, 1, 0}, {1, 1, 1}}, {{0, 0, 0}, {0, 1, 0}, {0, 1, 1}, {1, 1, 1}},
                                    {{0, 0, 0}, {0, 0, 1}, {1, 0, 1}, {1, 1, 1}}, {{0, 0, 0}, {0, 0, 1}, {0, 1, 1}, {1, 1, 1}}};
    std::vector<std::array<int, 4>> t;
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j)
            for (int k = 0; k < n; ++k)
                for (auto& q : tt)
                {
                    std::array<int, 4> a;
                    for (int m = 0; m < 4; ++m) a[m] = id(i + q[m][0], j + q[m][1], k + q[m][2]);
                    std::shuffle(a.begin(), a.end(), rng); // corner order must not matter
                    t.push_back(a);
                }
    return t;
}

static std::map<Tri, int> naiveCount(const std::vector<std::array<int, 4>>& tets)
{
    std::map<Tri, int> m;
    for (auto& t : tets)
        for (int k = 0; k < 4; ++k)
        {
            Tri f{t[(k + 1) % 4], t[(k + 2) % 4], t[(k + 3) % 4]};
            std::sort(f.begin(), f.end());
            m[f]++;
        }
    return m;
}

static void testFaceCount()
{
    std::mt19937 rng(7);
    int nNodes = 0;
    auto tets = gridTets(9, rng, nNodes);
    for (int i = 0; i < 40; ++i) tets.push_back(tets[size_t(i) * 11]); // duplicates: faces shared by 3 / 4 tets
    const auto ref = naiveCount(tets);
    for (int nThr : {1, 2, 3, 8})
    {
        TetFaceCount fc(static_cast<size_t>(nNodes));
        fc.build(tets.data(), tets.size(), nThr);
        std::map<Tri, int> got;
        int order = 1;
        Tri prev{-1, -1, -1};
        fc.forEach([&](const Tri& f, int c) {
            got[f] = c;
            order &= prev < f; // ascending sorted-triple order
            prev = f;
        });
        const std::string tag = " (" + std::to_string(nThr) + " thread(s))";
        check("TetFaceCount forEach = naive count" + tag, got == ref);
        check("TetFaceCount forEach ascending order" + tag, order == 1);
        bool lookups = true;
        for (auto& [f, c] : ref) lookups = lookups && fc.count(f) == c;
        lookups = lookups && fc.count(Tri{0, 1, 2}) == (ref.count(Tri{0, 1, 2}) ? ref.at(Tri{0, 1, 2}) : 0);
        lookups = lookups && fc.count(Tri{-1, 2, 3}) == 0 && fc.count(Tri{nNodes + 5, 2, 3}) == 0;
        check("TetFaceCount count() lookups" + tag, lookups);
        std::atomic<long> n1{0}, n2{0}, n3{0};
        fc.forEachParallel(nThr, [&](const Tri&, int c) { (c == 1 ? n1 : c == 2 ? n2 : n3).fetch_add(1); });
        long r1 = 0, r2 = 0, r3 = 0;
        for (auto& [f, c] : ref) (c == 1 ? r1 : c == 2 ? r2 : r3)++;
        check("TetFaceCount forEachParallel sums" + tag, n1 == r1 && n2 == r2 && n3 == r3);
    }
    // node ids beyond the node count given (not expected, but handled): the table grows
    {
        TetFaceCount fc(10);
        fc.build(tets.data(), tets.size(), 4);
        std::map<Tri, int> got;
        fc.forEach([&](const Tri& f, int c) { got[f] = c; });
        check("TetFaceCount ids beyond the node count (serial fallback)", got == ref);
    }
    {
        TetFaceCount fc(100);
        fc.build(nullptr, 0, 4);
        long n = 0;
        fc.forEach([&](const Tri&, int) { ++n; });
        check("TetFaceCount empty list", n == 0);
    }
    {
        std::vector<std::array<int, 4>> bad{{0, 1, 2, -3}};
        bool thrown = false;
        try
        {
            TetFaceCount fc(10);
            fc.build(bad.data(), bad.size(), 2);
        }
        catch (const std::out_of_range&)
        {
            thrown = true;
        }
        check("TetFaceCount negative id throws", thrown);
    }
}

static void testSort4()
{
    std::mt19937 rng(3);
    bool ok = true;
    for (int it = 0; it < 20000; ++it)
    {
        std::array<int, 4> a;
        for (auto& v : a) v = int(rng() % 6) - 2; // many ties
        auto b = a;
        std::sort(b.begin(), b.end());
        sort4(a);
        ok = ok && a == b;
    }
    check("sort4 = std::sort (random incl. ties)", ok);
}

struct CompactOut
{
    std::vector<std::array<int, 4>> tets;
    std::vector<P3> pts;
    std::vector<int> newId, tmNode;
    bool operator==(const CompactOut& o) const
    {
        if (tets != o.tets || newId != o.newId || tmNode != o.tmNode || pts.size() != o.pts.size()) return false;
        for (size_t i = 0; i < pts.size(); ++i)
            if (pts[i].x != o.pts[i].x || pts[i].y != o.pts[i].y || pts[i].z != o.pts[i].z) return false;
        return true;
    }
};

static CompactOut runCompact(const TagIndex& raw, const std::vector<size_t>& tags, const std::vector<double>& coord, const std::vector<size_t>& en, int nThr)
{
    CompactOut o;
    tetCompact<P3>(
        raw, tags, coord, en, nThr, o.tets, o.pts, o.newId, &o.tmNode, [](std::size_t tag) { return tag % 5 == 0 ? -1 : int(tag % 1000); },
        [](std::array<int, 4>& t, const std::vector<P3>& pts) { // reorder depends on the points only
            if (pts[size_t(t[1])].x < pts[size_t(t[2])].x) std::swap(t[2], t[3]);
        });
    return o;
}

static void testCompact()
{
    std::mt19937 rng(11);
    int nNodes = 0;
    auto tets = gridTets(22, rng, nNodes); // > 2 chunks of 32768 tets
    // sparse tags (beyond 4 n + 10^6: hash map in TagIndex) and dense tags, unused extra nodes, tets in shuffled order
    for (int mode = 0; mode < 2; ++mode)
    {
        const int nRaw = nNodes + 300; // 300 nodes without a tet
        std::vector<size_t> tags(static_cast<size_t>(nRaw));
        for (int i = 0; i < nRaw; ++i) tags[size_t(i)] = mode == 0 ? size_t(i) + 1 : size_t(i) * 9000 + 17;
        std::shuffle(tags.begin(), tags.end(), rng);
        std::vector<double> coord(static_cast<size_t>(3 * nRaw));
        for (auto& c : coord) c = double(rng() % 100000) / 977.0;
        std::shuffle(tets.begin(), tets.end(), rng);
        std::vector<size_t> en;
        for (auto& t : tets)
            for (int k = 0; k < 4; ++k) en.push_back(tags[size_t(t[size_t(k)])]);
        const TagIndex raw(tags);
        // naive reference of the first-appearance numbering
        std::vector<int> refNew(size_t(nRaw), -1);
        int next = 0;
        for (size_t s = 0; s < en.size(); ++s)
        {
            const int r = raw.at(en[s]);
            if (refNew[size_t(r)] < 0) refNew[size_t(r)] = next++;
        }
        const CompactOut ser = runCompact(raw, tags, coord, en, 1);
        check(std::string("tetCompact serial = first-appearance numbering (") + (mode ? "sparse" : "dense") + " tags)", ser.newId == refNew && int(ser.pts.size()) == next);
        bool ptsOk = true;
        for (int r = 0; r < nRaw; ++r)
            if (refNew[size_t(r)] >= 0) ptsOk = ptsOk && ser.pts[size_t(refNew[size_t(r)])].x == coord[3 * size_t(r)] && ser.tmNode[size_t(refNew[size_t(r)])] == (tags[size_t(r)] % 5 == 0 ? -1 : int(tags[size_t(r)] % 1000));
        check("tetCompact points and tmNode", ptsOk);
        for (int nThr : {2, 3, 4, 16})
            check("tetCompact " + std::to_string(nThr) + " threads identical to serial", runCompact(raw, tags, coord, en, nThr) == ser);
        // unknown tag
        std::vector<size_t> bad = en;
        bad[bad.size() / 2] = 999999937;
        for (int nThr : {1, 4})
        {
            bool thrown = false;
            try
            {
                runCompact(raw, tags, coord, bad, nThr);
            }
            catch (const std::out_of_range&)
            {
                thrown = true;
            }
            check("tetCompact unknown tag throws (" + std::to_string(nThr) + " thread(s))", thrown);
        }
        std::vector<std::array<int, 4>> rt;
        check("tetRawIndex unknown tag -> false", !tetRawIndex(raw, bad, 3, rt));
        check("tetRawIndex known tags -> true", tetRawIndex(raw, en, 3, rt) && rt.size() == tets.size());
    }
    // empty list
    {
        std::vector<size_t> tags{1, 2, 3}, en;
        std::vector<double> coord(9, 0.0);
        const TagIndex raw(tags);
        const CompactOut o = runCompact(raw, tags, coord, en, 4);
        check("tetCompact empty tet list", o.tets.empty() && o.pts.empty() && o.newId.size() == 3);
    }
}

int main()
{
    testSort4();
    testFaceCount();
    testCompact();
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
