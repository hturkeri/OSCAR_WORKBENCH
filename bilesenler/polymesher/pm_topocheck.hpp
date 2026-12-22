// pm_topocheck.hpp - topology rules of the final CHECK that need no geometry (standard library + OpenMP only):
//
//   fewFaceCells   cells with fewer than 4 faces (WP4, v33.1): no closed polyhedron has fewer than four faces; a cell
//                  with 2 (or 3) faces is a zero-thickness sheet (its faces share the point set) whose volume is
//                  zero or numerically a rounding residue, so the positive-volume rule does not see it.
//   boundaryTopo   duplicate faces (same vertex set), boundary edges not on exactly two boundary faces, boundary
//                  edges not used once in each direction, connected regions, faces listing a point twice.  This is
//                  the [TOPOCHECK] of the report, moved here unchanged so that the same counts can enter the repair
//                  score (before v33.1 they were computed after the AUTO-SURF / AUTO-BL decisions).
//
// All counts are integers and independent of the thread count.  The face accessor getFace(f) returns something with
// size(), begin(), end() and operator[] (FaceView, std::vector<int>).
#ifndef PM_TOPOCHECK_HPP
#define PM_TOPOCHECK_HPP

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <string>
#include <functional>
#include <numeric>
#include <unordered_map>
#include <vector>

namespace ptc
{
// faces per cell from the owner / neighbour lists (nI internal faces)
inline std::vector<int> cellFaceCounts(int nCells, int nF, int nI, const int* owner, const int* neigh)
{
    std::vector<int> n(size_t(std::max(nCells, 0)), 0);
    for (int f = 0; f < nF; ++f)
    {
        n[owner[f]]++;
        if (f < nI) n[neigh[f]]++;
    }
    return n;
}
// cells with fewer than 4 faces; cfStart = CSR row starts (nCells + 1 entries)
inline int fewFaceCells(const int* cfStart, int nCells)
{
    int n = 0;
    for (int c = 0; c < nCells; ++c) n += cfStart[c + 1] - cfStart[c] < 4;
    return n;
}
inline int fewFaceCellsFromCounts(const std::vector<int>& counts)
{
    int n = 0;
    for (int k : counts) n += k < 4;
    return n;
}

struct BoundaryTopo
{
    long dup = 0, dupWall = 0, nonManifold = 0, misoriented = 0, regions = 0, repeated = 0;
    std::vector<int> dupFaces; // the second face of every duplicate pair and its predecessor (unsorted; for cell marking)
    bool ok() const { return !dup && !nonManifold && !misoriented && !repeated; }
    long defects() const { return dup + nonManifold + misoriented + repeated; }
};

template <class FaceFn>
inline BoundaryTopo boundaryTopo(int nF, int nI, int nP, int nCells, const int* owner, const int* neigh, const FaceFn& getFace, int nT)
{
    BoundaryTopo R;
    (void)nT;
    // Duplicate faces: the (sorted vertex list, face id) pairs in sorted order, neighbours compared.  Equal vertex
    // lists share their smallest vertex, so the sort is done per smallest vertex (counting sort by it, then the
    // few faces of a vertex sorted by the same key) - the same neighbour pairs as one sort of all faces, without
    // a vector per face.  Performance only: dup / dupWall are the same counts.
    // faces that list a point twice (a spike a-b-a or a figure of eight: zero area, OpenFOAM "faces inside another
    // face"); none may pass silently
    long dup = 0, dupWall = 0, repeated = 0;
    {
        std::vector<size_t> vs(size_t(nF) + 1, 0);
        for (int f = 0; f < nF; ++f) vs[f + 1] = vs[f] + getFace(f).size();
        std::vector<int> sv(vs[nF]);
        // (faces that list a point twice are counted here, on the sorted vertex list of the face: the count of the
        // former serial loop that sorted a copy of every face again)
#pragma omp parallel for num_threads(nT) schedule(dynamic, 4096) reduction(+ : repeated)
        for (int f = 0; f < nF; ++f)
        {
            const auto fv = getFace(f);
            std::copy(fv.begin(), fv.end(), sv.begin() + vs[f]);
            std::sort(sv.begin() + vs[f], sv.begin() + vs[f + 1]);
            repeated += std::adjacent_find(sv.begin() + vs[f], sv.begin() + vs[f + 1]) != sv.begin() + vs[f + 1];
        }
        std::vector<int> bs(size_t(nP) + 1, 0), bf;
        for (int f = 0; f < nF; ++f)
            if (vs[f + 1] > vs[f]) bs[sv[vs[f]] + 1]++;
        for (int v = 0; v < nP; ++v) bs[v + 1] += bs[v];
        bf.resize(bs[nP]);
        {
            std::vector<int> fill(bs.begin(), bs.end() - 1);
            for (int f = 0; f < nF; ++f)
                if (vs[f + 1] > vs[f]) bf[fill[sv[vs[f]]]++] = f;
        }
        auto less = [&](int a, int b) { // (sorted vertex list, id) as std::pair<std::vector<int>, int> compares
            if (std::lexicographical_compare(sv.begin() + vs[a], sv.begin() + vs[a + 1], sv.begin() + vs[b], sv.begin() + vs[b + 1])) return true;
            if (std::lexicographical_compare(sv.begin() + vs[b], sv.begin() + vs[b + 1], sv.begin() + vs[a], sv.begin() + vs[a + 1])) return false;
            return a < b;
        };
        auto same = [&](int a, int b) { return vs[a + 1] - vs[a] == vs[b + 1] - vs[b] && std::equal(sv.begin() + vs[a], sv.begin() + vs[a + 1], sv.begin() + vs[b]); };
#pragma omp parallel for num_threads(nT) schedule(dynamic, 4096) reduction(+ : dup, dupWall)
        for (int v = 0; v < nP; ++v)
        {
            int* const b = bf.data() + bs[v];
            const int n = bs[v + 1] - bs[v];
            if (n < 2) continue;
            std::sort(b, b + n, less);
            for (int i = 1; i < n; ++i)
                if (same(b[i], b[i - 1]))
                {
                    dup++, dupWall += b[i] >= nI && b[i - 1] >= nI;
#pragma omp critical(ptc_dupfaces)
                    R.dupFaces.push_back(b[i]), R.dupFaces.push_back(b[i - 1]);
                }
        }
        // faces without vertices (not produced): all equal to each other, sorted first
        long nEmpty = 0;
        for (int f = 0; f < nF; ++f) nEmpty += vs[f + 1] == vs[f];
        if (nEmpty > 1)
        {
            std::vector<int> e;
            for (int f = 0; f < nF; ++f)
                if (vs[f + 1] == vs[f]) e.push_back(f);
            for (size_t i = 1; i < e.size(); ++i) dup++, dupWall += e[i] >= nI && e[i - 1] >= nI;
        }
    }
    // Boundary edges: uses and direction balance per edge.  The (edge key, direction) records are sorted by the key and
    // the runs of equal keys counted - the same two integer counts as the former hash maps (edge -> uses, edge ->
    // direction sum), whatever the order inside a run.
    long nonManifold = 0, misoriented = 0;
    {
        size_t nE = 0;
        for (int f = nI; f < nF; ++f) nE += getFace(f).size();
        std::vector<std::pair<uint64_t, int>> ed;
        ed.reserve(nE);
        for (int f = nI; f < nF; ++f)
        {
            const auto fv = getFace(f);
            const size_t n = fv.size();
            for (size_t i = 0; i < n; ++i)
            {
                const uint32_t a = uint32_t(fv[i]), b = uint32_t(fv[(i + 1) % n]);
                const uint64_t k = a < b ? (uint64_t(a) << 32 | b) : (uint64_t(b) << 32 | a);
                ed.push_back({k, a < b ? 1 : -1});
            }
        }
        std::sort(ed.begin(), ed.end());
        for (size_t i = 0; i < ed.size();)
        {
            size_t j = i;
            int d = 0;
            while (j < ed.size() && ed[j].first == ed[i].first) d += ed[j].second, ++j;
            nonManifold += j - i != 2, misoriented += d != 0;
            i = j;
        }
    }
    std::vector<int> par(size_t(std::max(nCells, 0)));
    std::iota(par.begin(), par.end(), 0);
    auto root = [&](int c) { while (par[c] != c) c = par[c] = par[par[c]]; return c; };
    for (int f = 0; f < nI; ++f) par[root(owner[f])] = root(neigh[f]);
    long regions = 0;
    for (int c = 0; c < nCells; ++c) regions += root(c) == c;
    R.dup = dup, R.dupWall = dupWall, R.nonManifold = nonManifold, R.misoriented = misoriented, R.regions = regions, R.repeated = repeated;
    return R;
}

// "<n> elements remain invalid in surface <tag>" (Gmsh warning of the 2D mesher; the logger line may carry a "Warning : "
// prefix).  true and n / face set when the line is that warning.
inline bool parseGmshInvalid(const std::string& m, int& count, int& face)
{
    static const std::string key = "elements remain invalid in surface";
    const size_t k = m.find(key);
    if (k == std::string::npos) return false;
    size_t e = k;
    while (e > 0 && m[e - 1] == ' ') --e;
    size_t b = e;
    while (b > 0 && m[b - 1] >= '0' && m[b - 1] <= '9') --b;
    if (b == e || std::sscanf(m.c_str() + b, "%d", &count) != 1 || std::sscanf(m.c_str() + k + key.size(), "%d", &face) != 1) return false;
    return true;
}
} // namespace ptc

#endif
