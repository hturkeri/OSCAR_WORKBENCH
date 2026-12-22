// pm_facecheck.hpp - face-face topology check of a polyhedral mesh (standard library only), the same rules as
// OpenFOAM primitiveMesh::checkFaceFaces (checkMesh -allTopology):
//
//   pairs      every two faces that share at least one point (point -> faces), each pair once (lower face index
//              first); the faces need not belong to the same cell
//   duplicate  n shared points == size of one of the two faces, sizes different: all vertices of the smaller face lie
//              on the larger one ("duplicate (not baffle) faces").  Typical source: a triangle whose three vertices
//              are also vertices of a larger face (a corner cut off a face, or a diagonal cut that left a piece whose
//              vertices all belong to a neighbouring face).  Both faces then meet along more than one edge chain, the
//              cell shape between them is folded and the face decomposition tets around them are poor.
//   baffle     n == both sizes (same vertex set): two faces on top of each other
//   order      partial overlap (n < both sizes, n >= 2): the shared points must form ONE consecutive run in both
//              faces, walked in the same order or reversed ("non-consecutive shared points")
//
// Counts are faces, as OpenFOAM counts them: a face is counted once for each rule that fails with at least one of
// its higher-numbered partners.  The result does not depend on the thread count (per-face flags, integer sums).
#ifndef PM_FACECHECK_HPP
#define PM_FACECHECK_HPP

#include <algorithm>
#include <cstdint>
#include <utility>
#include <vector>
#ifdef _OPENMP
#include <omp.h>
#endif

namespace pfc
{
struct FaceFaceResult
{
    long duplicate = 0, baffle = 0, order = 0; // faces (OpenFOAM counting)
    // per face: bit 1 duplicate, 2 baffle, 4 non-consecutive (set on both faces of a failing pair); filled when asked
    std::vector<char> flag;
    // the failing pairs (a < b, rule bit), at most maxPairs kept (first ones in face order)
    std::vector<std::pair<std::pair<int, int>, int>> pairs;
};

// Shared points of the faces A and B (vertex lists, no repeated vertex inside a face): one consecutive run in both,
// in the same or the reversed order.  n = number of shared points (>= 2, smaller than both sizes).
template <class FA, class FB>
inline bool sharedRunConsecutive(const FA& A, const FB& B, int n)
{
    const int na = int(A.size()), nb = int(B.size());
    auto inB = [&](int v) {
        for (int k = 0; k < nb; ++k)
            if (B[k] == v) return k;
        return -1;
    };
    // run start in A: a shared vertex whose predecessor is not shared; exactly one start for one run
    int start = -1, starts = 0;
    for (int i = 0; i < na; ++i)
    {
        const bool s = inB(A[i]) >= 0, sp = inB(A[(i + na - 1) % na]) >= 0;
        if (s && !sp) start = i, ++starts;
    }
    if (starts != 1) return false; // n < na, so a single run has exactly one start
    // one start and n shared vertices in all: A[start .. start + n) is the run.  Walk it: the matching vertices in B
    // must follow one direction step by step (then they are one run in B as well)
    int dir = 0;
    for (int j = 1; j < n; ++j)
    {
        const int v = A[(start + j) % na];
        const int kPrev = inB(A[(start + j - 1) % na]);
        if (dir >= 0 && v == B[(kPrev + 1) % nb]) dir = 1;
        else if (dir <= 0 && v == B[(kPrev + nb - 1) % nb]) dir = -1;
        else return false;
    }
    return true;
}

// rule bits of one pair of faces with n shared points (0: none fails)
template <class FA, class FB>
inline char pairRule(const FA& A, const FB& B, int n)
{
    const int na = int(A.size()), nb = int(B.size());
    if (n == na || n == nb) return na != nb ? 1 : 2;
    if (n >= 2 && !sharedRunConsecutive(A, B, n)) return 4;
    return 0;
}

// nPoints: number of points; nFaces faces, faceOf(f) returns a vertex list (operator[], size()).  wantFlags: fill
// r.flag; maxPairs: failing pairs kept for diagnostics.  nThreads: threads of the pair loop (0: the OpenMP default - which
// is 1 once Gmsh has set its own thread count, so the caller passes its own number).
template <class FaceOf>
inline FaceFaceResult checkFaceFaces(int nPoints, int nFaces, const FaceOf& faceOf, bool wantFlags = false, size_t maxPairs = 0, int nThreads = 0)
{
    FaceFaceResult r;
    // point -> faces (CSR, ascending face ids)
    std::vector<int64_t> ps(size_t(nPoints) + 1, 0); // 64-bit row starts: every face vertex (v33.3)
    std::vector<int> pf;
    for (int f = 0; f < nFaces; ++f)
        for (int v : faceOf(f)) ps[size_t(v) + 1]++;
    for (int p = 0; p < nPoints; ++p) ps[p + 1] += ps[p];
    pf.resize(size_t(ps[nPoints]));
    {
        std::vector<int64_t> fill(ps.begin(), ps.end() - 1);
        for (int f = 0; f < nFaces; ++f)
            for (int v : faceOf(f)) pf[size_t(fill[v]++)] = f;
    }
    std::vector<char> fl, own(size_t(nFaces), 0);
    long dup = 0, baf = 0, ord = 0;
#ifdef _OPENMP
    const int nT = nThreads > 0 ? nThreads : omp_get_max_threads();
#pragma omp parallel num_threads(nT) reduction(+ : dup, baf, ord)
#else
    (void)nThreads;
#endif
    {
        std::vector<int> nb; // neighbour faces with a higher index, one entry per shared point (reused)
#ifdef _OPENMP
#pragma omp for schedule(dynamic, 4096)
#endif
        for (int f = 0; f < nFaces; ++f)
        {
            nb.clear();
            const auto A = faceOf(f);
            for (int v : A)
                for (int64_t k = ps[v]; k < ps[v + 1]; ++k)
                    if (pf[size_t(k)] > f) nb.push_back(pf[size_t(k)]);
            std::sort(nb.begin(), nb.end());
            char bits = 0;
            for (size_t i = 0; i < nb.size();)
            {
                size_t j = i;
                while (j < nb.size() && nb[j] == nb[i]) ++j;
                const int g = nb[i], n = int(j - i);
                i = j;
                bits |= pairRule(A, faceOf(g), n);
            }
            dup += (bits & 1) != 0, baf += (bits & 2) != 0, ord += (bits & 4) != 0;
            own[f] = bits;
        }
    }
    r.duplicate = dup, r.baffle = baf, r.order = ord;
    if (wantFlags || maxPairs > 0)
    {
        if (wantFlags) fl = own;
        // second, serial pass over the failing faces only: the partners (rare)
        for (int f = 0; f < nFaces; ++f)
        {
            if (!own[f]) continue;
            std::vector<int> nb;
            const auto A = faceOf(f);
            for (int v : A)
                for (int64_t k = ps[v]; k < ps[v + 1]; ++k)
                    if (pf[size_t(k)] > f) nb.push_back(pf[size_t(k)]);
            std::sort(nb.begin(), nb.end());
            for (size_t i = 0; i < nb.size();)
            {
                size_t j = i;
                while (j < nb.size() && nb[j] == nb[i]) ++j;
                const int g = nb[i], n = int(j - i);
                i = j;
                const char b = pairRule(A, faceOf(g), n);
                if (!b) continue;
                if (wantFlags) fl[size_t(g)] |= b;
                if (r.pairs.size() < maxPairs) r.pairs.push_back({{f, g}, int(b)});
            }
        }
        if (wantFlags) r.flag.swap(fl);
    }
    return r;
}
} // namespace pfc

#endif
