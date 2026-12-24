// cellmerge_tests.cpp - unit tests of pm_cellmerge.hpp (collapsed cells of the final mesh merged into a neighbour).
// Plain main(), no framework.  Build and run from the repository root:
//   g++ -O1 -std=c++17 -I. tests/cpp/cellmerge_tests.cpp -o cellmerge_tests && ./cellmerge_tests
// Every check prints: name | input | PASS/FAIL.  Exit code 1 if any check fails.
#include "pm_cellmerge.hpp"

#include <cstdio>
#include <string>

using plr::V;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, bool ok)
{
    std::printf("%-58s | %-50s | %s\n", name.c_str(), input.c_str(), ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

struct Mesh
{
    std::vector<V> pts;
    std::vector<std::vector<int>> faces;
    std::vector<int> owner, neigh;
    int nCells = 0;
};
// n x n x n unit hexahedra, faces from owner to neighbour, boundary faces outward
static Mesh hexGrid(int n)
{
    Mesh m;
    m.nCells = n * n * n;
    auto pid = [&](int i, int j, int k) { return (k * (n + 1) + j) * (n + 1) + i; };
    auto cid = [&](int i, int j, int k) { return (k * n + j) * n + i; };
    for (int k = 0; k <= n; ++k)
        for (int j = 0; j <= n; ++j)
            for (int i = 0; i <= n; ++i) m.pts.push_back(V{double(i), double(j), double(k)});
    std::vector<std::vector<int>> bf;
    std::vector<int> bo;
    for (int a = 0; a < 3; ++a)
        for (int k = 0; k < n + (a == 2); ++k)
            for (int j = 0; j < n + (a == 1); ++j)
                for (int i = 0; i < n + (a == 0); ++i)
                {
                    std::vector<int> f;
                    if (a == 0) f = {pid(i, j, k), pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i, j, k + 1)};
                    if (a == 1) f = {pid(i, j, k), pid(i, j, k + 1), pid(i + 1, j, k + 1), pid(i + 1, j, k)};
                    if (a == 2) f = {pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)};
                    const int s = a == 0 ? i : a == 1 ? j : k;
                    const int lo = s > 0 ? cid(i - (a == 0), j - (a == 1), k - (a == 2)) : -1, hi = s < n ? cid(i, j, k) : -1;
                    if (lo >= 0 && hi >= 0) m.faces.push_back(f), m.owner.push_back(lo), m.neigh.push_back(hi);
                    else if (hi >= 0) bf.push_back(std::vector<int>(f.rbegin(), f.rend())), bo.push_back(hi);
                    else bf.push_back(f), bo.push_back(lo);
                }
    for (size_t b = 0; b < bf.size(); ++b) m.faces.push_back(bf[b]), m.owner.push_back(bo[b]);
    return m;
}
// a cell of zero volume between the two cells of internal face f: the face is doubled (2 faces on the same points)
static int addFlatCell(Mesh& m, int f)
{
    const int c = m.nCells++, nI = int(m.neigh.size());
    const int n = m.neigh[size_t(f)];
    m.neigh[size_t(f)] = c; // owner -> new cell
    std::vector<int> back(m.faces[size_t(f)].rbegin(), m.faces[size_t(f)].rend()); // n (< c) -> new cell
    m.faces.insert(m.faces.begin() + nI, back);
    m.owner.insert(m.owner.begin() + nI, n);
    m.neigh.push_back(c);
    return c;
}
static std::vector<char> boundaryFixed(const Mesh& m)
{
    std::vector<char> b(m.pts.size(), 0);
    for (size_t f = m.neigh.size(); f < m.faces.size(); ++f)
        for (int v : m.faces[f]) b[size_t(v)] = 1;
    return b;
}
static plr::Params params()
{
    plr::Params P;
    P.maxNonOrtho = 70, P.maxSkew = 4, P.margin = 2;
    return P;
}
static pcm::Result run(const Mesh& m, const std::vector<char>& keep, const std::vector<int>& left, const std::vector<int>& must)
{
    return pcm::run(m.pts, m.faces, m.owner, m.neigh, m.nCells, keep, boundaryFixed(m), {}, {}, left, must, params());
}

int main()
{
    { // canMerge / mergeCells on a sound grid
        Mesh g = hexGrid(3);
        pcm::SubMesh s;
        s.pts = g.pts, s.faces = g.faces, s.owner = g.owner, s.neigh = g.neigh, s.nCells = g.nCells;
        for (int c = 0; c < g.nCells; ++c) s.cellId.push_back(c), s.keep.push_back(0);
        const auto cf = pcm::cellFaces(s);
        check("canMerge: two hexahedra with a common face", "cells 13, 14", pcm::canMerge(s, cf, 13, 14));
        check("canMerge: no common face", "cells 13, 26", !pcm::canMerge(s, cf, 13, 26));
        std::vector<int> fm;
        pcm::mergeCells(s, 13, 12, fm); // the removed cell has the larger number
        bool order = true;
        for (size_t f = 0; f < s.neigh.size(); ++f) order = order && s.owner[f] < s.neigh[f];
        check("mergeCells: one cell and one face fewer", "", s.nCells == 26 && s.faces.size() == g.faces.size() - 1 && s.neigh.size() == g.neigh.size() - 1);
        check("mergeCells: owner below neighbour", "", order);
        // closed cells: the sum of the area vectors of every cell is zero with the new owners
        std::vector<V> sum(size_t(s.nCells), V{0, 0, 0});
        for (size_t f = 0; f < s.faces.size(); ++f)
        {
            const auto& v = s.faces[f];
            const V &a = s.pts[size_t(v[0])], &b = s.pts[size_t(v[1])], &c = s.pts[size_t(v[2])], &d = s.pts[size_t(v[3])];
            const double px = c.x - a.x, py = c.y - a.y, pz = c.z - a.z, qx = d.x - b.x, qy = d.y - b.y, qz = d.z - b.z;
            const V S{0.5 * (py * qz - pz * qy), 0.5 * (pz * qx - px * qz), 0.5 * (px * qy - py * qx)};
            V& o = sum[size_t(s.owner[f])];
            o.x += S.x, o.y += S.y, o.z += S.z;
            if (f < s.neigh.size())
            {
                V& n = sum[size_t(s.neigh[f])];
                n.x -= S.x, n.y -= S.y, n.z -= S.z;
            }
        }
        double open = 0;
        for (const V& x : sum) open = std::max({open, std::abs(x.x), std::abs(x.y), std::abs(x.z)});
        check("mergeCells: every cell closed", "", open < 1e-12);
    }
    // the collapsed cell between cells 13 and 14 of a 3 x 3 x 3 grid
    Mesh m = hexGrid(3);
    int f0 = -1;
    for (size_t f = 0; f < m.neigh.size(); ++f)
        if (m.owner[f] == 13 && m.neigh[f] == 14) f0 = int(f);
    const int flat = addFlatCell(m, f0), f1 = int(m.neigh.size()) - 1;
    {
        const pcm::Result r = run(m, {}, {f0, f1}, {f0, f1});
        check("run: cell of two faces merged", std::to_string(r.merges.size()) + " merge(s)", r.merges.size() == 1 && r.mended == 1);
        check("run: the collapsed cell and its neighbour", "13 or 14 with the flat cell",
              r.merges.size() == 1 && (r.merges[0].first == flat || r.merges[0].second == flat));
        std::vector<int> id;
        const int n = pcm::cellIds(m.nCells, r.merges, id);
        check("cellIds: numbers without a gap", "", n == 27 && *std::max_element(id.begin(), id.end()) == 26);
        check("cellIds: both cells of the pair have one number", "", id[size_t(r.merges[0].first)] == id[size_t(r.merges[0].second)]);
    }
    {
        std::vector<char> keep(size_t(m.nCells), 0);
        keep[13] = keep[14] = 1;
        check("run: nothing merged into marked (layer) cells", "13, 14 marked", run(m, keep, {f0, f1}, {f0, f1}).merges.empty());
        keep.assign(size_t(m.nCells), 0);
        keep[size_t(flat)] = 1;
        check("run: a marked (layer) cell is not removed", "flat cell marked", run(m, keep, {f0, f1}, {f0, f1}).merges.empty());
    }
    check("run: cluster without an invalid face left alone", "must empty", run(m, {}, {f0, f1}, {}).clusters == 0);
    {
        const Mesh g = hexGrid(3);
        check("run: sound mesh unchanged", "a sound face given", run(g, {}, {f0}, {f0}).merges.empty());
    }
    { // chain of merges
        std::vector<int> id;
        const int n = pcm::cellIds(5, {{3, 1}, {1, 0}}, id);
        check("cellIds: chain 3 -> 1 -> 0", "", n == 3 && id == std::vector<int>({0, 0, 1, 0, 2}));
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
