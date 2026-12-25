// pm_bl.hpp - boundary-layer (BL) prism generation on a surface triangulation, BEFORE any volume mesh exists.
// Header only; depends on pm_blmath.hpp and the C++ standard library (no Gmsh: CAD access goes through a callback).
//
// Input : closed triangulated surface of the fluid volume (nodes, triangles with patch / CAD face ids, the set of
//         triangles that carry layers) and the BL parameters.
// Output: one node column per surface node of the BL walls (positions of the N+1 levels, requested / achieved
//         heights, directions, flags and reasons), the position of every surface node on the boundary of the
//         remaining core volume (BL top front + adapted non-BL boundaries), validity checks and a record.
//
// What is a rule of the owner's specification (BL_SARTNAME.txt) and what is an implementation choice is stated at
// every step; see docs/bl_once_mimari.md for the overview.
#ifndef PM_BL_HPP
#define PM_BL_HPP

#include "pm_blmath.hpp"

#include <chrono>
#include <ctime>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <numeric>
#include <set>
#include <tuple>
#include <string>

namespace bl
{
// Diagnostics: PM_BLPROF=1 prints the CPU time of the calling (main) thread per sub-step of REGIONS and BL ([BLPROF]
// lines; work done by other threads in the parallel loops is not in it).  Off: no clock read.  No effect on the result.
struct BlProf
{
    std::vector<std::pair<std::string, double>> t;
    const bool on = std::getenv("PM_BLPROF") != nullptr;
    static double now()
    {
        timespec ts;
        clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts); // thread CPU time: robust against a loaded machine
        return double(ts.tv_sec) + 1e-9 * double(ts.tv_nsec);
    }
    double last = on ? now() : 0;
    void lap(const std::string& name) // serial code only
    {
        if (!on) return;
        const double t1 = now(), d = t1 - last;
        last = t1;
        for (auto& e : t)
            if (e.first == name) { e.second += d; return; }
        t.push_back({name, d});
    }
};
inline BlProf& blProf() { static BlProf p; return p; }

// Parallel loops of this file: nThreads is the caller's thread count (polyMesher: PM_THREADS / threads), loops with
// fewer than minPer items per thread stay serial.  Every parallel loop here is deterministic: per-item results in
// their own slots or blocks, merged / applied afterwards in the serial order; reductions over integers only.
inline int parThreads(int nThreads, int64_t nItems, int64_t minPer)
{
    return int(std::max<int64_t>(1, std::min<int64_t>(nThreads, nItems / std::max<int64_t>(1, minPer))));
}
// std::sort in parallel (sorted chunks, merged pairwise); only for elements without ties (or whose equal elements
// are identical): then the sorted order is unique whatever the thread count.  Same scheme as polyMesher's parallelSort.
template <class T> void sortPar(std::vector<T>& v, int nThreads)
{
    const int64_t n = int64_t(v.size());
    const int nT = parThreads(nThreads, n, 50000);
    if (nT <= 1)
    {
        std::sort(v.begin(), v.end());
        return;
    }
    std::vector<int64_t> b(size_t(nT) + 1);
    for (int i = 0; i <= nT; ++i) b[size_t(i)] = n * i / nT;
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int i = 0; i < nT; ++i) std::sort(v.begin() + b[size_t(i)], v.begin() + b[size_t(i) + 1]);
    for (int w = 1; w < nT; w *= 2)
    {
#pragma omp parallel for num_threads(nT) schedule(dynamic, 1)
        for (int i = 0; i < nT; i += 2 * w)
            if (i + w < nT) std::inplace_merge(v.begin() + b[size_t(i)], v.begin() + b[size_t(i + w)], v.begin() + b[size_t(std::min(i + 2 * w, nT))]);
    }
}

using blm::V3;
using blm::cross;
using blm::dot;
using blm::norm;

// ------------------------------------------------------------------------------------------------- geometry helpers
struct Box
{
    V3 lo{1e300, 1e300, 1e300}, hi{-1e300, -1e300, -1e300};
    void add(V3 p)
    {
        lo.x = std::min(lo.x, p.x), lo.y = std::min(lo.y, p.y), lo.z = std::min(lo.z, p.z);
        hi.x = std::max(hi.x, p.x), hi.y = std::max(hi.y, p.y), hi.z = std::max(hi.z, p.z);
    }
    void grow(double e) { lo = lo - V3{e, e, e}, hi = hi + V3{e, e, e}; }
    bool overlaps(const Box& o) const
    {
        return lo.x <= o.hi.x && o.lo.x <= hi.x && lo.y <= o.hi.y && o.lo.y <= hi.y && lo.z <= o.hi.z && o.lo.z <= hi.z;
    }
    bool hitBy(V3 o, V3 d, double tmax) const // segment o + t d, t in [0, tmax]
    {
        double t0 = 0, t1 = tmax;
        const double oo[3] = {o.x, o.y, o.z}, dd[3] = {d.x, d.y, d.z}, l[3] = {lo.x, lo.y, lo.z}, h[3] = {hi.x, hi.y, hi.z};
        for (int a = 0; a < 3; ++a)
        {
            if (std::abs(dd[a]) < 1e-300)
            {
                if (oo[a] < l[a] || oo[a] > h[a]) return false;
                continue;
            }
            double ta = (l[a] - oo[a]) / dd[a], tb = (h[a] - oo[a]) / dd[a];
            if (ta > tb) std::swap(ta, tb);
            t0 = std::max(t0, ta), t1 = std::min(t1, tb);
            if (t0 > t1) return false;
        }
        return true;
    }
};

// bounding-volume hierarchy over boxes (triangles); deterministic (median split on the box centres)
struct Bvh
{
    struct Node
    {
        Box b;
        int left = -1, right = -1, start = 0, count = 0;
    };
    std::vector<Node> nodes;
    std::vector<int> idx;
    // The tree shape depends on the number of boxes only (median split, leaves of <= 4): the node of a range gets its
    // depth-first (pre-order) number from the sizes of the ranges before it, so the two halves of a large range can be
    // built as parallel tasks into preallocated slots - the same nodes / idx as the serial recursion.
    void build(const std::vector<Box>& boxes, int nThreads = 1)
    {
        nodes.clear();
        idx.resize(boxes.size());
        std::iota(idx.begin(), idx.end(), 0);
        if (boxes.empty()) return;
        const int n = int(boxes.size());
        cnt_.clear();
        nodes.resize(size_t(subtreeSize(n)));
        const int nT = parThreads(nThreads, n, 20000);
        if (nT <= 1) split(boxes, 0, n, 0, false);
        else
        {
#pragma omp parallel num_threads(nT)
#pragma omp single
            split(boxes, 0, n, 0, true);
        }
    }
    // nodes of the subtree of a range of n boxes (only two sizes per depth: memoised)
    int subtreeSize(int n)
    {
        if (n <= 4) return 1;
        for (auto& [k, v] : cnt_)
            if (k == n) return v;
        const int c = 1 + subtreeSize(n / 2) + subtreeSize(n - n / 2);
        cnt_.push_back({n, c});
        return c;
    }
    std::vector<std::pair<int, int>> cnt_;
    int subtreeSizeKnown(int n) const
    {
        if (n <= 4) return 1;
        for (auto& [k, v] : cnt_)
            if (k == n) return v;
        return -1; // not reached: subtreeSize() filled every size of the tree
    }
    int split(const std::vector<Box>& boxes, int s, int e, int id, bool task)
    {
        Box b, cb;
        for (int i = s; i < e; ++i)
        {
            b.add(boxes[idx[i]].lo), b.add(boxes[idx[i]].hi);
            cb.add(0.5 * (boxes[idx[i]].lo + boxes[idx[i]].hi));
        }
        nodes[id].b = b;
        if (e - s <= 4)
        {
            nodes[id].start = s, nodes[id].count = e - s;
            return id;
        }
        const V3 ext = cb.hi - cb.lo;
        const int ax = ext.x >= ext.y && ext.x >= ext.z ? 0 : ext.y >= ext.z ? 1 : 2;
        auto key = [&](int t) {
            const V3 c = boxes[t].lo + boxes[t].hi;
            return ax == 0 ? c.x : ax == 1 ? c.y : c.z;
        };
        const int mid = (s + e) / 2;
        std::nth_element(idx.begin() + s, idx.begin() + mid, idx.begin() + e, [&](int a, int c) {
            const double ka = key(a), kc = key(c);
            return ka < kc || (ka == kc && a < c);
        });
        const int l = id + 1, r = id + 1 + subtreeSizeKnown(mid - s);
        nodes[id].left = l, nodes[id].right = r;
        if (task && e - s > 20000)
        {
#pragma omp task default(shared) firstprivate(s, mid, l)
            split(boxes, s, mid, l, true);
            split(boxes, mid, e, r, true);
#pragma omp taskwait
        }
        else split(boxes, s, mid, l, false), split(boxes, mid, e, r, false);
        return id;
    }
    template <class F> void query(const Box& q, F&& f) const
    {
        if (nodes.empty()) return;
        int stack[128], n = 0;
        stack[n++] = 0;
        while (n)
        {
            const Node& nd = nodes[stack[--n]];
            if (!nd.b.overlaps(q)) continue;
            if (nd.left < 0)
                for (int i = nd.start; i < nd.start + nd.count; ++i) f(idx[i]);
            else stack[n++] = nd.left, stack[n++] = nd.right;
        }
    }
    template <class F> void ray(V3 o, V3 d, double tmax, F&& f) const
    {
        if (nodes.empty()) return;
        int stack[128], n = 0;
        stack[n++] = 0;
        while (n)
        {
            const Node& nd = nodes[stack[--n]];
            if (!nd.b.hitBy(o, d, tmax)) continue;
            if (nd.left < 0)
                for (int i = nd.start; i < nd.start + nd.count; ++i) f(idx[i]);
            else stack[n++] = nd.left, stack[n++] = nd.right;
        }
    }
};

// ray / segment - triangle (Moeller-Trumbore); returns t (in units of |d|) or -1
inline double rayTriangle(V3 o, V3 d, V3 a, V3 b, V3 c, double tol = 1e-9)
{
    const V3 e1 = b - a, e2 = c - a, p = cross(d, e2);
    const double det = dot(e1, p);
    // (nearly) parallel to the triangle plane: no proper crossing (relative test, so that coplanar triangles of a
    // flat wall are never reported as intersecting because of round-off)
    if (!(std::abs(det) > 1e-9 * norm(e1) * norm(e2) * norm(d))) return -1;
    const double inv = 1.0 / det;
    const V3 s = o - a;
    const double u = dot(s, p) * inv;
    if (u < -tol || u > 1 + tol) return -1;
    const V3 q = cross(s, e1);
    const double v = dot(d, q) * inv;
    if (v < -tol || u + v > 1 + tol) return -1;
    const double t = dot(e2, q) * inv;
    return t >= 0 ? t : -1;
}
inline V3 closestOnTriangle(V3 p, V3 a, V3 b, V3 c)
{
    const V3 ab = b - a, ac = c - a, ap = p - a;
    const double d1 = dot(ab, ap), d2 = dot(ac, ap);
    if (d1 <= 0 && d2 <= 0) return a;
    const V3 bp = p - b;
    const double d3 = dot(ab, bp), d4 = dot(ac, bp);
    if (d3 >= 0 && d4 <= d3) return b;
    const double vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0) return a + (d1 / (d1 - d3)) * ab;
    const V3 cp = p - c;
    const double d5 = dot(ab, cp), d6 = dot(ac, cp);
    if (d6 >= 0 && d5 <= d6) return c;
    const double vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) return a + (d2 / (d2 - d6)) * ac;
    const double va = d3 * d6 - d5 * d4;
    if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) return b + ((d4 - d3) / ((d4 - d3) + (d5 - d6))) * (c - b);
    const double den = 1.0 / (va + vb + vc);
    return a + (vb * den) * ab + (vc * den) * ac;
}
// do two triangles without a common node intersect? (an edge of one pierces the other; coplanar overlap is not detected)
inline bool trianglesIntersect(const V3 p[3], const V3 q[3])
{
    for (int e = 0; e < 3; ++e)
    {
        const V3 o = p[e], d = p[(e + 1) % 3] - o;
        const double t = rayTriangle(o, d, q[0], q[1], q[2], 1e-12);
        if (t >= 0 && t <= 1) return true;
    }
    for (int e = 0; e < 3; ++e)
    {
        const V3 o = q[e], d = q[(e + 1) % 3] - o;
        const double t = rayTriangle(o, d, p[0], p[1], p[2], 1e-12);
        if (t >= 0 && t <= 1) return true;
    }
    return false;
}

// ------------------------------------------------------------------------------------------------------- surface
struct Surface
{
    std::vector<V3> x;                  // node coordinates
    std::vector<std::array<int, 3>> tri; // after checkSurface: counter-clockwise seen from OUTSIDE the fluid
    std::vector<int> triPatch;          // boundary patch of every triangle
    std::vector<int> triFace;           // CAD face tag of every triangle
    std::vector<char> triBL;            // 1: the triangle belongs to a wall selected for layers
    std::vector<int> nodeDim, nodeTag;  // CAD entity the node is classified on (dim 0 / 1 / 2 and its tag)
    V3 inward(int t) const               // unit normal pointing INTO the fluid (zero vector for a degenerate triangle)
    {
        const V3 n = cross(x[tri[t][1]] - x[tri[t][0]], x[tri[t][2]] - x[tri[t][0]]);
        const double l = norm(n);
        return l > 0 ? (-1.0 / l) * n : V3{};
    }
};

// ---- surface preparation checks [2]
struct SurfaceCheck
{
    long nNodes = 0, nTris = 0, nEdges = 0;
    long nFreeEdges = 0, nNonManifoldEdges = 0, nDuplicateTris = 0, nDegenerateTris = 0, nCoincidentNodes = 0;
    // (v33.2) of nCoincidentNodes: the pairs joined by a mesh edge, i.e. mesh edges not longer than mergeTol (CAD micro
    // edges: the micro cleanup / degenerate repair collapses them).  Only the other pairs (coincident nodes NOT joined by
    // an edge: two sheets touching, a seam that was not merged) are a topology defect.
    long nCoincidentLinked = 0;
    // (v33.9) the coincident pairs NOT joined by an edge (sorted; node ids, smaller first), whether each is a point
    // contact (1) or a seam (0), and the number of point contacts among all of them.  Point contact: the two nodes share no
    // triangle and no neighbour, the triangle fan of each is one closed cycle and no neighbour of one is coincident with a
    // neighbour of the other - two closed pieces of the fluid boundary touching in one point (CAD pinch point).  Otherwise
    // a seam (two sheets along a line, an unstitched edge).
    std::vector<std::array<int, 2>> coUnlinked;
    std::vector<char> coUnlinkedPoint;
    long nPointContact = 0;
    long nFlipped = 0;      // triangles whose orientation was reversed to make the surface consistently oriented
    int nShells = 0;        // connected closed components
    int nInnerShells = 0;   // components that bound a hole inside the fluid
    bool orientable = true; // no shell needed contradicting orientations
    bool closed = false;    // no free edge
    double mergeTol = 0;    // tolerance used for the coincident-node / degenerate tests (length, geometry units)
    double volume = 0;      // enclosed fluid volume of the oriented surface
    double area = 0, minTriArea = 0, minEdge = 0, maxEdge = 0;
    bool ok() const
    {
        return closed && orientable && nNonManifoldEdges == 0 && nDuplicateTris == 0 && nDegenerateTris == 0 && nCoincidentNodes == 0 &&
               volume > 0;
    }
    // (v33.2) a closed, oriented 2-manifold whose only possible findings are of the micro scale (degenerate triangles,
    // coincident nodes joined by a mesh edge): the gate of the micro cleanup and of the degenerate repair; the surface
    // they return must pass ok().  Free / non-manifold edges, duplicate triangles, coincident nodes that are not joined
    // by an edge, an orientation conflict or a non-positive volume stop as before.
    bool topologyOk() const
    {
        return closed && orientable && nNonManifoldEdges == 0 && nDuplicateTris == 0 && nCoincidentNodes - nCoincidentLinked == 0 && volume > 0;
    }
    // (v33.9) everything of ok() holds except the coincident nodes, and every coincident pair is a point contact: the boundary
    // layers can be built with the columns at these nodes ended (layerPinchPoint end)
    bool pointContactsOnly() const
    {
        return closed && orientable && nNonManifoldEdges == 0 && nDuplicateTris == 0 && nDegenerateTris == 0 && volume > 0 && nCoincidentNodes > 0 &&
               nCoincidentLinked == 0 && nPointContact == nCoincidentNodes;
    }
};
// (v33.2) length tolerance of the surface checks (coincident nodes, degenerate triangles; geometry units): 1e-9 of the
// bounding-box diagonal (the round-off / CAD noise floor), but never above 1e-4 x minSize = 0.1 x the micro-edge limit
// (1e-3 x minSize).  Without the cap the tolerance grew with the far field alone: a 25 m box around a 6 m aircraft
// (diagonal 86.6 m) turned its 5.6e-5 mm CAD micro edges into "coincident nodes".  With the cap every edge the checks
// can flag is a micro edge the cleanup collapses, whatever the size of the far field.  Below diagonal / minSize = 1e5
// (every model meshed so far) the value is the v33.1 one.
inline double surfaceMergeTol(double diag, double minSize)
{
    const double t = 1e-9 * diag;
    return minSize > 0 ? std::min(t, 1e-4 * minSize) : t;
}
inline bool surfaceMergeTolCapped(double diag, double minSize) { return minSize > 0 && 1e-4 * minSize < 1e-9 * diag; }
inline uint64_t ekey(int a, int b) { return a < b ? (uint64_t(a) << 32) | uint32_t(b) : (uint64_t(b) << 32) | uint32_t(a); }

// Checks the triangulation and orients every triangle counter-clockwise seen from outside the fluid (region
// information: a shell nested inside an odd number of other shells bounds a hole).  mergeTol is a length tied to
// the geometry scale by the caller.  Nothing is merged or repaired silently: defects are counted and reported.
inline SurfaceCheck checkSurface(Surface& s, double mergeTol, int nThreads = 1)
{
    SurfaceCheck c;
    c.mergeTol = mergeTol;
    const int nT = int(s.tri.size()), nN = int(s.x.size());
    c.nTris = nT;
    std::vector<char> used(nN, 0);
    for (auto& t : s.tri)
        for (int v : t) used[v] = 1;
    for (int i = 0; i < nN; ++i) c.nNodes += used[i];
    // degenerate triangles: repeated node or an altitude below the tolerance
    c.minTriArea = 1e300, c.minEdge = 1e300;
    for (int t = 0; t < nT; ++t)
    {
        const auto& q = s.tri[t];
        const V3 a = s.x[q[0]], b = s.x[q[1]], d = s.x[q[2]];
        const double l0 = norm(b - a), l1 = norm(d - b), l2 = norm(a - d), lmax = std::max({l0, l1, l2});
        const double A = 0.5 * norm(cross(b - a, d - a));
        c.area += A, c.minTriArea = std::min(c.minTriArea, A);
        c.minEdge = std::min({c.minEdge, l0, l1, l2}), c.maxEdge = std::max(c.maxEdge, lmax);
        const bool rep = q[0] == q[1] || q[1] == q[2] || q[0] == q[2];
        if (rep || !(lmax > 0) || !std::isfinite(A) || 2 * A / std::max(lmax, 1e-300) <= mergeTol) c.nDegenerateTris++;
    }
    blProf().lap("REGIONS: chk degenerate");
    // duplicate triangles (same three nodes)
    {
        std::vector<std::array<int, 3>> st(s.tri);
        for (auto& q : st) std::sort(q.begin(), q.end());
        sortPar(st, nThreads); // equal elements are identical
        for (size_t i = 1; i < st.size(); ++i) c.nDuplicateTris += st[i] == st[i - 1];
    }
    blProf().lap("REGIONS: chk duplicate (sort)");
    std::vector<uint64_t> coPairs; // the coincident pairs (edge keys; classified once the edges are sorted)
    // coincident nodes (distinct ids closer than the tolerance): reported, never merged here.  Sorted sweep along an
    // oblique unit direction u: every unordered pair with |a - b| <= tol is counted once (|u.(a - b)| <= |a - b|), and
    // planar faces do not put thousands of nodes into one sweep window as a sweep along x did on faces normal to x
    // (quadratic: 3.5e9 window pairs on a 685 k node surface).  Window 2 tol: round-off margin of the projections.
    {
        const V3 u = (1.0 / std::sqrt(0.5377 * 0.5377 + 0.7231 * 0.7231 + 0.4337 * 0.4337)) * V3{0.5377, 0.7231, 0.4337};
        std::vector<std::pair<double, int>> ord;
        ord.reserve(size_t(c.nNodes));
        for (int i = 0; i < nN; ++i)
            if (used[i]) ord.push_back({dot(s.x[i], u), i});
        sortPar(ord, nThreads); // (projection, node) unique: no ties
        const int64_t nO = int64_t(ord.size());
        int64_t nCo = 0;
#pragma omp parallel for num_threads(parThreads(nThreads, nO, 20000)) schedule(static, 4096) reduction(+ : nCo)
        for (int64_t i = 0; i < nO; ++i)
            for (int64_t j = i + 1; j < nO && ord[size_t(j)].first - ord[size_t(i)].first <= 2 * mergeTol; ++j)
                if (norm(s.x[ord[size_t(j)].second] - s.x[ord[size_t(i)].second]) <= mergeTol)
                {
                    nCo++;
#pragma omp critical(pm_chk_coincident)
                    coPairs.push_back(ekey(ord[size_t(i)].second, ord[size_t(j)].second));
                }
        c.nCoincidentNodes = long(nCo);
    }
    blProf().lap("REGIONS: chk coincident (sort)");
    // edges: free (1 triangle), manifold (2), non-manifold (> 2)
    std::vector<std::pair<uint64_t, int>> et;
    et.reserve(size_t(nT) * 3);
    for (int t = 0; t < nT; ++t)
        for (int e = 0; e < 3; ++e) et.push_back({ekey(s.tri[t][e], s.tri[t][(e + 1) % 3]), t});
    sortPar(et, nThreads); // (edge, triangle) unique: a triangle with a repeated node gives identical elements
    blProf().lap("REGIONS: chk edge sort");
    // (v33.2) coincident pairs joined by a mesh edge (micro edges); a count: independent of the order of coPairs
    for (uint64_t k : coPairs)
    {
        auto it = std::lower_bound(et.begin(), et.end(), std::pair<uint64_t, int>{k, std::numeric_limits<int>::min()});
        if (it != et.end() && it->first == k) c.nCoincidentLinked++;
    }
    // (v33.9) the pairs not joined by an edge: point contact or seam (see SurfaceCheck::coUnlinked); only when there are some
    {
        std::vector<uint64_t> un;
        for (uint64_t k : coPairs)
        {
            auto it = std::lower_bound(et.begin(), et.end(), std::pair<uint64_t, int>{k, std::numeric_limits<int>::min()});
            if (it == et.end() || it->first != k) un.push_back(k);
        }
        std::sort(un.begin(), un.end());
        if (!un.empty())
        {
            std::map<int, std::vector<int>> nt; // node of a pair -> its triangles
            for (uint64_t k : un) nt[int(k >> 32)], nt[int(k & 0xffffffffu)];
            for (int t = 0; t < nT; ++t)
                for (int v : s.tri[t])
                    if (auto it = nt.find(v); it != nt.end()) it->second.push_back(t);
            // fan of v one closed cycle: every link node has two link edges and one walk visits all of them
            auto fanClosed = [&](int v, std::vector<int>& nbr) {
                std::map<int, std::vector<int>> adj;
                for (int t : nt[v])
                {
                    int o[2], q = 0;
                    for (int w : s.tri[t])
                        if (w != v && q < 2) o[q++] = w;
                    if (q != 2) return false;
                    adj[o[0]].push_back(o[1]), adj[o[1]].push_back(o[0]);
                }
                nbr.clear();
                for (auto& [w, l] : adj)
                {
                    nbr.push_back(w);
                    if (l.size() != 2) return false;
                }
                if (adj.empty()) return false;
                int prev = -1, cur = adj.begin()->first;
                size_t len = 0;
                do
                {
                    const auto& l = adj[cur];
                    const int nx = l[0] != prev ? l[0] : l[1];
                    prev = cur, cur = nx, ++len;
                } while (cur != adj.begin()->first && len <= adj.size());
                return len == adj.size();
            };
            for (uint64_t k : un)
            {
                const int a = int(k >> 32), b = int(k & 0xffffffffu);
                std::vector<int> na, nb;
                bool pc = fanClosed(a, na);
                pc = fanClosed(b, nb) && pc;
                for (int p : na)
                    for (int q : nb)
                        if (pc && (p == q || norm(s.x[size_t(p)] - s.x[size_t(q)]) <= mergeTol)) pc = false;
                c.nPointContact += pc;
                c.coUnlinked.push_back({a, b}), c.coUnlinkedPoint.push_back(char(pc));
            }
        }
    }
    std::vector<std::array<int, 3>> nb(nT, {-1, -1, -1}); // neighbour across edge e (manifold edges only)
    for (size_t i = 0; i < et.size();)
    {
        size_t j = i;
        while (j < et.size() && et[j].first == et[i].first) ++j;
        c.nEdges++;
        if (j - i == 1) c.nFreeEdges++;
        else if (j - i > 2) c.nNonManifoldEdges++;
        else
        {
            const int t0 = et[i].second, t1 = et[i + 1].second;
            const int a = int(et[i].first >> 32), b = int(et[i].first & 0xffffffffu);
            for (int tt : {t0, t1})
                for (int e = 0; e < 3; ++e)
                    if (ekey(s.tri[tt][e], s.tri[tt][(e + 1) % 3]) == ekey(a, b)) nb[tt][e] = tt == t0 ? t1 : t0;
        }
        i = j;
    }
    blProf().lap("REGIONS: chk edge scan");
    c.closed = c.nFreeEdges == 0;
    // consistent orientation per shell (flood over manifold edges), then the sign from the nesting of the shells
    std::vector<int> shell(nT, -1);
    std::vector<std::vector<int>> shells;
    for (int t0 = 0; t0 < nT; ++t0)
    {
        if (shell[t0] >= 0) continue;
        const int id = int(shells.size());
        shells.emplace_back();
        std::vector<int> stack{t0};
        shell[t0] = id;
        while (!stack.empty())
        {
            const int t = stack.back();
            stack.pop_back();
            shells[id].push_back(t);
            for (int e = 0; e < 3; ++e)
            {
                const int u = nb[t][e];
                if (u < 0) continue;
                const int a = s.tri[t][e], b = s.tri[t][(e + 1) % 3];
                bool same = false; // does u traverse the edge in the same direction a -> b? then it is inconsistent
                for (int f = 0; f < 3; ++f) same = same || (s.tri[u][f] == a && s.tri[u][(f + 1) % 3] == b);
                if (shell[u] < 0)
                {
                    if (same) std::swap(s.tri[u][1], s.tri[u][2]), std::swap(nb[u][0], nb[u][2]), c.nFlipped++;
                    shell[u] = id;
                    stack.push_back(u);
                }
                else if (same) c.orientable = false;
            }
        }
    }
    blProf().lap("REGIONS: chk orientation flood");
    c.nShells = int(shells.size());
    auto signedVol = [&](const std::vector<int>& ts) {
        double v = 0;
        for (int t : ts) v += dot(s.x[s.tri[t][0]], cross(s.x[s.tri[t][1]], s.x[s.tri[t][2]])) / 6.0;
        return v;
    };
    std::vector<int> depth(shells.size(), 0);
    if (shells.size() > 1 && c.closed)
    {
        const V3 dir{0.5377, 0.7231, 0.4337};
        for (size_t a = 0; a < shells.size(); ++a)
        {
            const V3 o = s.x[s.tri[shells[a][0]][0]];
            for (size_t b = 0; b < shells.size(); ++b)
            {
                if (a == b) continue;
                int hits = 0;
                for (int t : shells[b]) hits += rayTriangle(o, dir, s.x[s.tri[t][0]], s.x[s.tri[t][1]], s.x[s.tri[t][2]], 0.0) >= 0;
                depth[a] += hits & 1;
            }
        }
    }
    for (size_t a = 0; a < shells.size(); ++a)
    {
        double v = signedVol(shells[a]);
        const bool inner = depth[a] & 1;
        c.nInnerShells += inner;
        if ((v < 0) != inner) // outer shells: positive volume when oriented outward; hole shells: negative
        {
            for (int t : shells[a]) std::swap(s.tri[t][1], s.tri[t][2]);
            c.nFlipped += long(shells[a].size());
            v = -v;
        }
        c.volume += v;
    }
    // "flipped" counts relative to the input; when more than half were flipped the input was simply inward oriented
    return c;
}

// ---- repair of degenerate surface triangles (runs only when checkSurface found some)
// CAD micro-edges far below the mesh resolution (e.g. a 0.05 mm curve split in two segments at a wing / pylon
// junction with minSize 114 mm) leave flat "cap" triangles whose altitude is below mergeTol: the apex lies on the
// opposite edge.  The repair collapses the shortest admissible edge of such a triangle: its two end nodes become
// one node at the position of the kept end, the two triangles on that edge disappear, every other triangle keeps
// its CAD face and patch.  It is a topological edit of a few nodes; nothing is projected or smoothed.
//
// A collapse b -> a (b removed, a kept) is accepted only if ALL of these hold (otherwise the next candidate is
// tried; if a degenerate triangle has no admissible collapse nothing is changed and the caller keeps its error):
//   - length |ab| <= maxLen (the caller passes 1e-3 x minSize: the geometry moves by at most that much);
//   - CAD classification: b is not a CAD vertex (dim 0); b on curve C: ab is a mesh edge of C and a lies on C or on
//     a CAD vertex (b slides along its own curve); b on face F: a is in the closure of F (all triangles of b on F);
//   - link condition: a and b have exactly the two apex nodes of the triangles on ab as common neighbours, and both
//     apexes keep at least three neighbours (the surface stays a closed 2-manifold, no duplicate triangle);
//   - every triangle that moves from b to a keeps its orientation (unit normals: dot >= minNormalDot = 0.5, i.e. it
//     turns by less than 60 degrees) and is not degenerate afterwards;
//   - curve edges stay consistent: the curve edges of b become edges of a without creating a duplicate, and around a
//     every edge between two different CAD faces is a curve edge and every curve edge is a manifold mesh edge.
// A "cap" whose three edges are all longer than maxLen (needle-free sliver) would need an edge flip; it is NOT
// repaired here: the triangle stays and the caller's error is kept.
struct CurveEdge
{
    int a = -1, b = -1, curve = -1; // surface nodes of one mesh edge (line element) of a CAD curve
};
struct DegenerateRepair
{
    bool ok = false;                        // every degenerate triangle was removed
    std::string why;                        // !ok: the first triangle that could not be repaired and the reason
    long nDegenerate = 0, nRemovedTris = 0; // degenerate triangles found; triangles removed by the collapses
    std::vector<std::pair<int, int>> merged; // (removed node b, kept node a) per collapse, in the order applied
    double maxEdge = 0;                     // longest collapsed edge = largest node displacement
    std::set<int> faces;                    // CAD faces of the degenerate and of the removed triangles
    std::vector<V3> where;                  // position of every collapse (kept node)
    Surface out;                            // the repaired surface: same node indices (removed nodes unused)
    std::vector<CurveEdge> outCurves;       // the curve edges of the repaired surface
    // micro-feature cleanup only (MicroOptions given; all zero otherwise)
    long nMicro = 0, nFin = 0;              // collapses of micro edges / of fin nodes
    long nVertexMerges = 0;                 // of them: CAD vertex merged into a CAD vertex (a micro CAD curve vanished)
    long nMicroLeft = 0, nFinLeft = 0;      // micro edges / fins that no admissible collapse removed (reported only)
    std::string leftWhy;                    // the reason for the first one left
    // (v33.1) the displacements apart: a micro-edge collapse moves the geometry by at most the micro edge; a fin node /
    // cap apex is a node inside its CAD face that moves to an end of an edge of its own face (no CAD deviation)
    double maxMicroMove = 0, maxFinMove = 0, maxCapMove = 0;
    long nCapCollapse = 0, nCapCollapseLeft = 0; // MicroOptions::capCollapses done / refused
    std::string capLeftWhy;                      // the reason for the first refused one
};

// ---------------------------------------------------------------- CAD micro features (v32, [AUTO-SURF])
// A CAD model can carry vertices 1e-4 .. 1e-3 mm apart (sliver curves where faces of an assembled model meet). The
// surface mesh keeps them as micro edges with needle triangles millimetres long, and where the needles end on a
// curve arc the two face nodes beside the chord can form a "fin": two triangles back to back, a slit a micro length
// wide standing on the wall. The BL and the dual build cells of 1e-10 mm3 on them, which no point relocation can
// repair (their wall points are fixed). Detection is read-only; the cleanup is only used after a pass failed.
//   micro edge: |e| <= maxLen  or  (|e| <= maxLenR and |e| <= 1e-3 x the longest edge of the triangles on e)
//   fin:        mesh edge (a, c) whose two triangles have apexes p != q, |p - q| <= maxLenR, p and q not joined by
//               an edge, and unit normals back to back (dot < -0.5)
struct MicroOptions
{
    double maxLen = 0, maxLenR = 0; // absolute limit (1e-3 x minSize), cap of the relative rule (1e-2 x minSize)
    // (v33.1) caps (findCaps) inside the micro cleanup: a fin whose two apexes are the apexes of a double cap (two caps
    // back to back on one curve edge) is left to the cap split instead of the fin collapse (which moves the face nodes
    // by half a segment).  The apex nodes are used, not the curve edge: a micro-edge collapse at its end renames the
    // edge before the fins are looked at.  capCollapses: face node b -> end node a of the caps that are not split (apex
    // near an end of the curve edge, or a periodic curve / face across); done after the fins.
    std::vector<int> capApexes;                  // sorted apex nodes (c, and d of a double cap)
    std::vector<std::pair<int, int>> capCollapses; // (b, a)
};
struct MicroScan
{
    long nEdges = 0, nNeedles = 0, nFins = 0; // micro edges, triangles with a micro edge, fins
    long nCaps = 0;                          // cap triangles (findCaps, v33.1; a double cap counts twice)
    double shortest = 0, longestMicro = 0;   // shortest mesh edge; longest micro edge
    std::vector<V3> sites;                   // one point per cluster of micro edges / fins / caps (at most 16)
    bool any() const { return nEdges + nFins + nCaps > 0; }
};
inline bool microEdge(double len, double longestAround, const MicroOptions& o)
{
    return len <= o.maxLen || (len <= o.maxLenR && len <= 1e-3 * longestAround);
}
// mesh edges with their triangles (alive ones only when 'alive' is given), sorted by edge key (then triangle)
struct EdgeTris
{
    std::vector<std::pair<uint64_t, int>> v; // (edge key, triangle)
    bool has(uint64_t k) const
    {
        auto it = std::lower_bound(v.begin(), v.end(), std::make_pair(k, std::numeric_limits<int>::min()));
        return it != v.end() && it->first == k;
    }
    template <class F> void forEach(F f) const // f(key, triangles of the edge)
    {
        std::vector<int> tl;
        for (size_t i = 0; i < v.size();)
        {
            size_t j = i;
            tl.clear();
            while (j < v.size() && v[j].first == v[i].first) tl.push_back(v[j++].second);
            f(v[i].first, tl);
            i = j;
        }
    }
};
inline EdgeTris surfaceEdgeTris(const Surface& s, const std::vector<char>* alive = nullptr)
{
    EdgeTris e;
    e.v.reserve(3 * s.tri.size());
    for (int t = 0; t < int(s.tri.size()); ++t)
    {
        if (alive && !(*alive)[size_t(t)]) continue;
        const auto& q = s.tri[size_t(t)];
        for (int k = 0; k < 3; ++k) e.v.push_back({ekey(q[k], q[(k + 1) % 3]), t});
    }
    std::sort(e.v.begin(), e.v.end());
    return e;
}
inline double triLongestEdge(const Surface& s, int t)
{
    const auto& q = s.tri[size_t(t)];
    return std::max({norm(s.x[q[1]] - s.x[q[0]]), norm(s.x[q[2]] - s.x[q[1]]), norm(s.x[q[0]] - s.x[q[2]])});
}
struct FinPair
{
    int p = -1, q = -1, a = -1, c = -1; // the two apexes, the base edge
};
inline std::vector<FinPair> findFins(const Surface& s, const EdgeTris& et, const MicroOptions& o)
{
    std::vector<FinPair> r;
    et.forEach([&](uint64_t k, const std::vector<int>& tl) {
        if (tl.size() != 2) return;
        const int a = int(k >> 32), c = int(k & 0xffffffffu);
        int ap[2] = {-1, -1};
        for (int i = 0; i < 2; ++i)
            for (int w : s.tri[size_t(tl[size_t(i)])])
                if (w != a && w != c) ap[i] = w;
        if (ap[0] < 0 || ap[1] < 0 || ap[0] == ap[1]) return;
        if (norm(s.x[ap[0]] - s.x[ap[1]]) > o.maxLenR) return;
        if (et.has(ekey(ap[0], ap[1]))) return;
        auto un = [&](int t) {
            const auto& q = s.tri[size_t(t)];
            const V3 n = cross(s.x[q[1]] - s.x[q[0]], s.x[q[2]] - s.x[q[0]]);
            const double l = norm(n);
            return l > 0 ? (1.0 / l) * n : V3{};
        };
        if (dot(un(tl[0]), un(tl[1])) >= -0.5) return;
        r.push_back({std::min(ap[0], ap[1]), std::max(ap[0], ap[1]), a, c});
    });
    std::sort(r.begin(), r.end(), [](const FinPair& x, const FinPair& y) { return std::tie(x.p, x.q, x.a, x.c) < std::tie(y.p, y.q, y.a, y.c); });
    return r;
}
// cap (v33.1, [AUTO-SURF]): triangle (a, b, c) on a mesh edge (a, b) of a CAD curve (a line element; the two triangles
// on it may belong to two CAD faces or, on a seam, to the same one) whose apex c is a node inside a CAD face lying on
// the curve: its distance from the CURVE (not from the chord) is at most min(maxDist, relDist x |ab|).  Gmsh puts such a
// face node next to a long curve segment where a CAD micro edge ends (SSAM-Gen5, faceSize 3: 0.26 um from a 2.93 mm
// segment of a section seam).  The triangle then stands across the wall (normal ~90 deg from the CAD normal, all three
// edges sharp): the BL columns of its nodes end (invalid prism), the dual splits the cell of c at the reflex edges and
// keeps a sliver cell of 1e-10 .. -1e-6 mm3 on the cap that no point relocation can repair (wall points fixed).
// The distance from the chord is only a cheap pre-filter (<= preRelHeight x |ab|, above the sag of any chord that
// curvatureAngle allows): on a curved curve it is the sag of the chord, |ab| / (8 R), and a fixed chord rule misses caps
// on long segments (faceSize 8: 0.0207 > 0.02).  Both tolerances are lengths of the model (minSize) or relative to the
// local segment: independent of the unit and of the scale.
//   repair: split   - the curve point is in [splitLo, 1 - splitLo] of ab: c moves onto the curve, (a, b) is split at
//                     c (applyCapSplits / applyCapSplitToGmsh);
//           collapse- the curve point is near an end (or the curve / the face across is periodic: the split would
//                     change their mesh): c merges into the nearer end (a face-node collapse inside c's own face, the
//                     curve mesh is not touched);
//           report  - c's own face is periodic (WP6): left, reported.
// A double cap (the triangle across (a, b) is a cap too, apex d on the other side): c is split first; d then lies at
// the new curve node c and leaves as a micro edge / near-end cap in the next round (both apexes end in one curve node).
using CurveClosest = std::function<bool(int curve, const V3& x, V3& onCurve, double& param)>; // closest point of a curve
struct CapOptions
{
    double maxDist = 0;          // absolute limit of the apex's distance from the curve (1e-2 x minSize); <= 0: none
    double relDist = 1e-3;       // ... and relative to the curve edge: <= relDist x |ab|
    double preRelHeight = 0.05;  // pre-filter: distance from the chord <= preRelHeight x |ab|
    double splitLo = 0.1;        // split when the curve point is in [splitLo, 1 - splitLo] of ab
    CurveClosest closest;        // empty: the chord stands in for the curve (straight curves, tests)
    std::set<int> periodicCurves, periodicFaces; // CAD entities with a periodic mesh (master or slave)
};
enum class CapAction
{
    Split,
    Collapse,
    Report
};
struct CapTri
{
    int t = -1, tOpp = -1;              // the cap, the triangle across its curve edge
    int a = -1, b = -1, c = -1, d = -1; // curve edge (a, b), apex c (face node), apex d of tOpp
    int curve = -1;                     // CAD curve of (a, b)
    double dist = 0, u = 0;             // distance of c from the curve; position of the curve point along ab (0 at a)
    V3 onCurve{};                       // the curve point closest to c
    double param = 0;                   // its curve parameter
    bool doubleCap = false;             // the triangle across is a cap too (apex d)
    CapAction action = CapAction::Split;
    int keep = -1;                      // Collapse: the end node c merges into
    std::string why;                    // Report: the reason
};
// curve edges as (edge key, curve) sorted by key; an edge listed by two curves is dropped (-1)
inline std::vector<std::pair<uint64_t, int>> curveEdgeKeys(const std::vector<CurveEdge>& curves)
{
    std::vector<std::pair<uint64_t, int>> k;
    k.reserve(curves.size());
    for (auto& ce : curves) k.push_back({ekey(ce.a, ce.b), ce.curve});
    std::sort(k.begin(), k.end());
    std::vector<std::pair<uint64_t, int>> r;
    for (size_t i = 0; i < k.size();)
    {
        size_t j = i;
        bool same = true;
        while (j < k.size() && k[j].first == k[i].first) same = same && k[j].second == k[i].second, ++j;
        r.push_back({k[i].first, same ? k[i].second : -1});
        i = j;
    }
    return r;
}
// is apex x of a triangle on the curve edge (a, b) of 'curve' a cap apex: the curve point (onCurve, param), the distance
// and the position u along ab when it is
inline bool capApex(const Surface& s, int a, int b, int x, int curve, const CapOptions& o, V3& P, double& par, double& dist, double& u)
{
    const V3 ab = s.x[b] - s.x[a], ac = s.x[x] - s.x[a];
    const double L2 = dot(ab, ab);
    if (!(L2 > 0)) return false;
    const double uc = dot(ac, ab) / L2;
    if (uc < 0 || uc > 1) return false;
    const double L = std::sqrt(L2);
    if (norm(ac - uc * ab) > o.preRelHeight * L) return false;
    if (o.closest)
    {
        if (!o.closest(curve, s.x[x], P, par)) return false;
    }
    else P = s.x[a] + uc * ab, par = uc;
    dist = norm(P - s.x[x]);
    const double lim = o.maxDist > 0 ? std::min(o.maxDist, o.relDist * L) : o.relDist * L;
    if (!(dist <= lim)) return false;
    u = dot(P - s.x[a], ab) / L2;
    return true;
}
// every cap of the surface, in triangle order (deterministic); a triangle / apex is listed once
inline std::vector<CapTri> findCaps(const Surface& s, const EdgeTris& et, const std::vector<CurveEdge>& curves, const CapOptions& o)
{
    std::vector<CapTri> r;
    const auto ck = curveEdgeKeys(curves);
    auto curveOf = [&](uint64_t key) {
        auto it = std::lower_bound(ck.begin(), ck.end(), std::make_pair(key, std::numeric_limits<int>::min()));
        return it != ck.end() && it->first == key ? it->second : -1;
    };
    std::set<int> usedT, usedC;
    for (int t = 0; t < int(s.tri.size()); ++t)
    {
        const auto& q = s.tri[size_t(t)];
        for (int k = 0; k < 3; ++k)
        {
            const int a = q[k], b = q[(k + 1) % 3], c = q[(k + 2) % 3];
            if (s.nodeDim[size_t(c)] != 2) continue;
            const uint64_t key = ekey(a, b);
            const int curve = curveOf(key);
            if (curve < 0) continue;
            CapTri cp;
            if (!capApex(s, a, b, c, curve, o, cp.onCurve, cp.param, cp.dist, cp.u)) continue;
            auto it = std::lower_bound(et.v.begin(), et.v.end(), std::make_pair(key, std::numeric_limits<int>::min()));
            int other = -1, n = 0;
            for (; it != et.v.end() && it->first == key; ++it, ++n)
                if (it->second != t) other = it->second;
            if (n != 2 || other < 0) continue;
            int d = -1;
            for (int w : s.tri[size_t(other)])
                if (w != a && w != b) d = w;
            if (d < 0 || d == c) continue;
            if (usedT.count(t) || usedT.count(other) || usedC.count(c)) continue;
            usedT.insert(t), usedT.insert(other), usedC.insert(c);
            cp.t = t, cp.tOpp = other, cp.a = a, cp.b = b, cp.c = c, cp.d = d, cp.curve = curve;
            if (s.nodeDim[size_t(d)] == 2)
            {
                V3 P2;
                double p2, d2, u2;
                cp.doubleCap = capApex(s, a, b, d, curve, o, P2, p2, d2, u2);
                if (cp.doubleCap) usedC.insert(d);
            }
            const bool inside = cp.u >= o.splitLo && cp.u <= 1 - o.splitLo;
            if (o.periodicFaces.count(s.triFace[size_t(t)]))
                cp.action = CapAction::Report, cp.why = "the cap's CAD face " + std::to_string(s.triFace[size_t(t)]) + " is periodic";
            else if (!inside || o.periodicCurves.count(curve) || o.periodicFaces.count(s.triFace[size_t(other)]) || et.has(ekey(c, d)))
                cp.action = CapAction::Collapse, cp.keep = cp.u < 0.5 ? a : b;
            else cp.action = CapAction::Split;
            r.push_back(cp);
        }
    }
    return r;
}
inline std::vector<int> capApexNodes(const std::vector<CapTri>& caps)
{
    std::vector<int> k;
    for (auto& cp : caps)
    {
        k.push_back(cp.c);
        if (cp.doubleCap) k.push_back(cp.d);
    }
    std::sort(k.begin(), k.end());
    k.erase(std::unique(k.begin(), k.end()), k.end());
    return k;
}
inline bool finOfCaps(const FinPair& f, const std::vector<int>& apexes) // both apexes of the fin are cap apexes: a double cap
{
    return std::binary_search(apexes.begin(), apexes.end(), f.p) && std::binary_search(apexes.begin(), apexes.end(), f.q);
}
// standing triangle (v33.1 invariant of the surface cleanup): a triangle whose largest angle exceeds maxAngleDeg and
// whose unit normal deviates by more than minDevDeg from the normals of all its edge neighbours.  Caps and needles on
// micro edges stand across the wall (80 .. 92 deg from every neighbour); flat slivers inside a face (0 .. 3 deg) and
// triangles at a sharp edge (flat with at least one neighbour) do not count.  Read-only, O(triangles).
inline long countStandingTriangles(const Surface& s, const EdgeTris& et, std::vector<V3>* where = nullptr, std::vector<int>* nodes = nullptr,
                                   double maxAngleDeg = 150, double minDevDeg = 60)
{
    const double cosA = std::cos(maxAngleDeg * 3.14159265358979323846 / 180), cosD = std::cos(minDevDeg * 3.14159265358979323846 / 180);
    auto un = [&](int t) {
        const auto& q = s.tri[size_t(t)];
        const V3 n = cross(s.x[q[1]] - s.x[q[0]], s.x[q[2]] - s.x[q[0]]);
        const double l = norm(n);
        return l > 0 ? (1.0 / l) * n : V3{};
    };
    long n = 0;
    for (int t = 0; t < int(s.tri.size()); ++t)
    {
        const auto& q = s.tri[size_t(t)];
        double cmin = 1;
        for (int k = 0; k < 3; ++k)
        {
            const V3 e1 = s.x[q[(k + 1) % 3]] - s.x[q[k]], e2 = s.x[q[(k + 2) % 3]] - s.x[q[k]];
            const double l = norm(e1) * norm(e2);
            if (l > 0) cmin = std::min(cmin, dot(e1, e2) / l);
        }
        if (!(cmin < cosA)) continue;
        const V3 nt = un(t);
        bool standing = true;
        for (int k = 0; k < 3 && standing; ++k)
        {
            const uint64_t key = ekey(q[k], q[(k + 1) % 3]);
            auto it = std::lower_bound(et.v.begin(), et.v.end(), std::make_pair(key, std::numeric_limits<int>::min()));
            for (; it != et.v.end() && it->first == key; ++it)
                if (it->second != t && dot(nt, un(it->second)) >= cosD) standing = false;
        }
        if (!standing) continue;
        ++n;
        if (where && where->size() < 16) where->push_back((1.0 / 3) * (s.x[q[0]] + s.x[q[1]] + s.x[q[2]]));
        if (nodes) nodes->insert(nodes->end(), q.begin(), q.end());
    }
    return n;
}
// the edge split of every cap on the surface: c moves to pos[i] (on the curve), the cap is removed, the triangle across
// (p, q, d) (p -> q its own orientation of the curve edge) becomes (p, c, d) + (c, q, d); the curve edge (a, b) becomes
// (a, c) + (c, b); c is classified on the curve. The new triangles are appended in the order of the caps.
inline void applyCapSplits(Surface& s, std::vector<CurveEdge>& curves, const std::vector<CapTri>& caps, const std::vector<V3>& pos,
                           const std::vector<int>& curveTag)
{
    std::vector<char> dead(s.tri.size(), 0);
    for (size_t i = 0; i < caps.size(); ++i)
    {
        const CapTri& cp = caps[i];
        dead[size_t(cp.t)] = 1;
        auto q = s.tri[size_t(cp.tOpp)];
        while (q[2] != cp.d) q = {q[2], q[0], q[1]}; // (p, q, d)
        const int p0 = q[0], q0 = q[1];
        s.tri[size_t(cp.tOpp)] = {p0, cp.c, cp.d};
        s.tri.push_back({cp.c, q0, cp.d});
        s.triFace.push_back(s.triFace[size_t(cp.tOpp)]);
        if (s.triPatch.size() + 1 == s.tri.size()) s.triPatch.push_back(s.triPatch[size_t(cp.tOpp)]);
        if (s.triBL.size() + 1 == s.tri.size()) s.triBL.push_back(s.triBL[size_t(cp.tOpp)]);
        dead.push_back(0);
        s.x[size_t(cp.c)] = pos[i];
        s.nodeDim[size_t(cp.c)] = 1, s.nodeTag[size_t(cp.c)] = curveTag[i];
        for (auto& ce : curves)
            if (ekey(ce.a, ce.b) == ekey(cp.a, cp.b))
            {
                const int b0 = ce.b;
                ce.b = cp.c;
                curves.push_back({cp.c, b0, ce.curve});
                break;
            }
    }
    Surface o;
    o.x = std::move(s.x), o.nodeDim = std::move(s.nodeDim), o.nodeTag = std::move(s.nodeTag);
    for (size_t t = 0; t < s.tri.size(); ++t)
    {
        if (dead[t]) continue;
        o.tri.push_back(s.tri[t]), o.triFace.push_back(s.triFace[t]);
        if (t < s.triPatch.size()) o.triPatch.push_back(s.triPatch[t]);
        if (t < s.triBL.size()) o.triBL.push_back(s.triBL[t]);
    }
    s = std::move(o);
}
// census of the micro features (read-only). The caps need the curve edges and the cap options (curve distance); without
// them none are counted. A fin on the curve edge of a cap is a double cap: counted as caps, not as a fin.
inline MicroScan scanMicroFeatures(const Surface& s, const MicroOptions& o, const std::vector<CurveEdge>* curves = nullptr,
                                   const CapOptions* capOpt = nullptr, std::vector<CapTri>* capsOut = nullptr)
{
    MicroScan R;
    const auto et = surfaceEdgeTris(s);
    R.shortest = 1e300;
    std::vector<int> par(s.x.size());
    for (size_t i = 0; i < par.size(); ++i) par[i] = int(i);
    std::function<int(int)> find = [&](int v) { return par[size_t(v)] == v ? v : par[size_t(v)] = find(par[size_t(v)]); };
    std::vector<char> needle(s.tri.size(), 0), inSite(s.x.size(), 0);
    et.forEach([&](uint64_t k, const std::vector<int>& tl) {
        const int a = int(k >> 32), c = int(k & 0xffffffffu);
        const double len = norm(s.x[a] - s.x[c]);
        R.shortest = std::min(R.shortest, len);
        if (len > o.maxLenR) return;
        double lmax = 0;
        for (int t : tl) lmax = std::max(lmax, triLongestEdge(s, t));
        if (!microEdge(len, lmax, o)) return;
        R.nEdges++, R.longestMicro = std::max(R.longestMicro, len);
        for (int t : tl) needle[size_t(t)] = 1;
        par[size_t(find(a))] = find(c), inSite[size_t(a)] = inSite[size_t(c)] = 1;
    });
    std::vector<CapTri> caps;
    if (curves && capOpt) caps = findCaps(s, et, *curves, *capOpt);
    const std::vector<int> ce = capApexNodes(caps);
    for (auto& f : findFins(s, et, o))
    {
        if (finOfCaps(f, ce)) continue;
        R.nFins++, par[size_t(find(f.p))] = find(f.q), inSite[size_t(f.p)] = inSite[size_t(f.q)] = 1;
    }
    for (auto& cp : caps)
    {
        R.nCaps += cp.doubleCap ? 2 : 1, inSite[size_t(cp.c)] = 1;
        if (cp.doubleCap) par[size_t(find(cp.d))] = find(cp.c), inSite[size_t(cp.d)] = 1;
    }
    if (capsOut) *capsOut = std::move(caps);
    for (char x : needle) R.nNeedles += x;
    std::set<int> roots;
    for (size_t v = 0; v < s.x.size(); ++v)
        if (inSite[v] && roots.insert(find(int(v))).second && R.sites.size() < 16) R.sites.push_back(s.x[v]);
    if (R.shortest > 1e299) R.shortest = 0;
    return R;
}
inline bool triDegenerate(const Surface& s, const std::array<int, 3>& q, double mergeTol) // same test as checkSurface
{
    const V3 a = s.x[q[0]], b = s.x[q[1]], d = s.x[q[2]];
    const double l0 = norm(b - a), l1 = norm(d - b), l2 = norm(a - d), lmax = std::max({l0, l1, l2});
    const double A = 0.5 * norm(cross(b - a, d - a));
    const bool rep = q[0] == q[1] || q[1] == q[2] || q[0] == q[2];
    return rep || !(lmax > 0) || !std::isfinite(A) || 2 * A / std::max(lmax, 1e-300) <= mergeTol;
}
// micro != nullptr (v32 [AUTO-SURF], only after a failed pass): before the degenerate triangles, (1) every micro edge
// is collapsed (shortest first; a CAD vertex may then merge into a CAD vertex when the edge is the only mesh edge of
// its CAD curve: the micro curve vanishes), (2) every fin node is collapsed into an end of the fin's base edge. All
// other admissibility rules are those of the degenerate repair. micro == nullptr: the v31 repair, unchanged.
inline DegenerateRepair repairDegenerateTriangles(const Surface& s, const std::vector<CurveEdge>& curves, double mergeTol, double maxLen,
                                                  const MicroOptions* micro = nullptr)
{
    const double minNormalDot = 0.5;
    DegenerateRepair R;
    R.out = s;
    R.outCurves = curves;
    Surface& m = R.out;
    const int nN = int(m.x.size()), nT = int(m.tri.size());
    std::vector<char> alive(size_t(nT), 1);
    std::vector<std::vector<int>> nTris{size_t(nN)}; // alive triangles of every node
    for (int t = 0; t < nT; ++t)
        for (int v : m.tri[t]) nTris[size_t(v)].push_back(t);
    std::map<uint64_t, int> curveOf; // curve edge -> index into R.outCurves
    for (size_t i = 0; i < curves.size(); ++i)
        if (!curveOf.emplace(ekey(curves[i].a, curves[i].b), int(i)).second)
        {
            R.why = "a mesh edge belongs to two CAD curves";
            return R;
        }
    std::vector<std::vector<int>> nCurves{size_t(nN)}; // curve edges of every node
    for (size_t i = 0; i < curves.size(); ++i) nCurves[size_t(curves[i].a)].push_back(int(i)), nCurves[size_t(curves[i].b)].push_back(int(i));
    auto neighbours = [&](int v) {
        std::set<int> r;
        for (int t : nTris[size_t(v)])
            for (int w : m.tri[t])
                if (w != v) r.insert(w);
        return r;
    };
    auto unitNormal = [&](const std::array<int, 3>& q) {
        const V3 n = cross(m.x[q[1]] - m.x[q[0]], m.x[q[2]] - m.x[q[0]]);
        const double l = norm(n);
        return l > 0 ? (1.0 / l) * n : V3{};
    };
    // the collapse b -> a if it is admissible ("" ) or the reason why not
    auto admissible = [&](int b, int a) -> std::string {
        const auto ce = curveOf.find(ekey(a, b));
        if (m.nodeDim[b] == 0)
        {
            if (!micro) return "both ends are CAD vertices";
            if (m.nodeDim[a] != 0) return "a CAD vertex merges only into a CAD vertex";
            if (ce == curveOf.end()) return "no CAD curve joins the two CAD vertices";
            const int cv = R.outCurves[size_t(ce->second)].curve;
            int nAlive = 0;
            for (const CurveEdge& c : R.outCurves) nAlive += c.a >= 0 && c.curve == cv;
            if (nAlive != 1) return "the CAD curve between the two CAD vertices has other mesh edges";
        }
        else if (m.nodeDim[b] == 1)
        {
            if (ce == curveOf.end() || R.outCurves[size_t(ce->second)].curve != m.nodeTag[b]) return "the edge is not a mesh edge of the node's CAD curve";
            if (m.nodeDim[a] == 2 || (m.nodeDim[a] == 1 && m.nodeTag[a] != m.nodeTag[b])) return "the kept node is not on the same CAD curve";
            if (nCurves[size_t(b)].size() != 2) return "the curve node does not have exactly two curve edges";
        }
        else
        {
            if (!nCurves[size_t(b)].empty()) return "a face node with curve edges";
            if (m.nodeDim[a] == 2 && m.nodeTag[a] != m.nodeTag[b]) return "the kept node is inside another CAD face";
            for (int t : nTris[size_t(b)])
                if (m.triFace[t] != m.nodeTag[b]) return "the face node has triangles of another CAD face";
        }
        std::vector<int> both, moving; // triangles on the edge ab; triangles that move from b to a
        for (int t : nTris[size_t(b)])
        {
            const auto& q = m.tri[t];
            (q[0] == a || q[1] == a || q[2] == a ? both : moving).push_back(t);
        }
        if (both.size() != 2) return "the edge is not shared by exactly two triangles";
        int apex[2];
        for (int k = 0; k < 2; ++k)
            for (int w : m.tri[both[size_t(k)]])
                if (w != a && w != b) apex[k] = w;
        if (apex[0] == apex[1]) return "both triangles on the edge have the same apex";
        std::set<int> na = neighbours(a), nb = neighbours(b), common;
        for (int w : nb)
            if (na.count(w)) common.insert(w);
        if (common != std::set<int>{apex[0], apex[1]}) return "link condition violated (the collapse would make the surface non-manifold)";
        for (int k = 0; k < 2; ++k)
            if (neighbours(apex[k]).size() <= 3) return "an apex node would keep only two neighbours";
        // the area-weighted normal of the fan of b: reference for a triangle that is degenerate before the collapse
        V3 fan{};
        for (int t : moving)
        {
            const auto& q = m.tri[t];
            fan = fan + cross(m.x[q[1]] - m.x[q[0]], m.x[q[2]] - m.x[q[0]]);
        }
        for (int t : moving)
        {
            std::array<int, 3> q = m.tri[t];
            const V3 n0 = unitNormal(q);
            const bool deg0 = triDegenerate(m, q, mergeTol);
            for (int& v : q)
                if (v == b) v = a;
            // (v33.2) a triangle that is degenerate only through an edge not longer than mergeTol (its two ends are a
            // coincident pair joined by an edge: a micro edge still to be collapsed here, e.g. P - Q after M -> P on a
            // micro curve P - M - Q) is a step of the cleanup, not a new defect; whatever such edge is left fails the
            // final test below.  A surface without coincident nodes never has such an edge (collapses only move nodes
            // onto other nodes), so for it the rule is the v33.1 one.
            if (triDegenerate(m, q, mergeTol) && !(q[0] != q[1] && q[1] != q[2] && q[0] != q[2] && std::min({norm(m.x[q[1]] - m.x[q[0]]), norm(m.x[q[2]] - m.x[q[1]]), norm(m.x[q[0]] - m.x[q[2]])}) <= mergeTol))
                return "a neighbouring triangle would become degenerate";
            const V3 n1 = unitNormal(q);
            if (!deg0 ? dot(n0, n1) < minNormalDot : !(dot(fan, n1) > 0)) return "a neighbouring triangle would turn by 60 degrees or more";
        }
        // curve edges: (b, x) -> (a, x) must not duplicate an existing curve edge
        for (int i : nCurves[size_t(b)])
        {
            const CurveEdge& c = R.outCurves[size_t(i)];
            const int x = c.a == b ? c.b : c.a;
            if (x != a && curveOf.count(ekey(a, x))) return "two curve edges would coincide";
        }
        // simulated fan of a after the collapse: every edge (a, y) separating two CAD faces is a curve edge, every
        // curve edge of a is an edge of exactly two triangles
        std::map<int, std::vector<int>> edgeFaces; // y -> CAD faces of the triangles on (a, y)
        auto addTri = [&](std::array<int, 3> q, int face) {
            for (int& v : q)
                if (v == b) v = a;
            for (int w : q)
                if (w != a) edgeFaces[w].push_back(face);
        };
        for (int t : nTris[size_t(a)])
            if (std::find(both.begin(), both.end(), t) == both.end()) addTri(m.tri[t], m.triFace[t]);
        for (int t : moving) addTri(m.tri[t], m.triFace[t]);
        std::set<int> curveNb; // curve neighbours of a after the collapse
        for (int i : nCurves[size_t(a)])
        {
            const CurveEdge& c = R.outCurves[size_t(i)];
            const int y = c.a == a ? c.b : c.a;
            if (y != b) curveNb.insert(y);
        }
        for (int i : nCurves[size_t(b)])
        {
            const CurveEdge& c = R.outCurves[size_t(i)];
            const int y = c.a == b ? c.b : c.a;
            if (y != a) curveNb.insert(y);
        }
        for (auto& [y, f] : edgeFaces)
        {
            if (f.size() != 2) return "an edge of the kept node would not be shared by exactly two triangles";
            if (f[0] != f[1] && !curveNb.count(y)) return "an edge between two CAD faces would not be a curve edge";
        }
        for (int y : curveNb)
            if (!edgeFaces.count(y)) return "a curve edge would not be an edge of the surface";
        return "";
    };
    auto collapse = [&](int b, int a) {
        std::vector<int> keep;
        for (int t : nTris[size_t(b)])
        {
            auto& q = m.tri[t];
            if (q[0] == a || q[1] == a || q[2] == a)
            {
                alive[size_t(t)] = 0, R.nRemovedTris++, R.faces.insert(m.triFace[t]);
                for (int v : q)
                    if (v != b)
                    {
                        auto& l = nTris[size_t(v)];
                        l.erase(std::find(l.begin(), l.end(), t));
                    }
                continue;
            }
            for (int& v : q)
                if (v == b) v = a;
            nTris[size_t(a)].push_back(t);
        }
        nTris[size_t(b)].clear();
        std::sort(nTris[size_t(a)].begin(), nTris[size_t(a)].end());
        for (int i : nCurves[size_t(b)])
        {
            CurveEdge& c = R.outCurves[size_t(i)];
            curveOf.erase(ekey(c.a, c.b));
            if ((c.a == b ? c.b : c.a) == a) // the collapsed edge itself
            {
                auto& l = nCurves[size_t(a)];
                l.erase(std::find(l.begin(), l.end(), i));
                c.a = c.b = -1;
                continue;
            }
            (c.a == b ? c.a : c.b) = a;
            curveOf[ekey(c.a, c.b)] = i;
            nCurves[size_t(a)].push_back(i);
        }
        nCurves[size_t(b)].clear();
        R.merged.push_back({b, a});
        R.maxEdge = std::max(R.maxEdge, norm(m.x[b] - m.x[a]));
        R.where.push_back(m.x[a]);
    };
    // try b -> a, then a -> b (first the node of the higher CAD dimension, ties: the higher index); "" if collapsed
    auto collapseEdge = [&](int p, int r) -> std::string {
        const bool rFirst = m.nodeDim[r] != m.nodeDim[p] ? m.nodeDim[r] > m.nodeDim[p] : r > p;
        std::string why;
        for (int k = 0; k < 2; ++k)
        {
            const int b = (k == 0) == rFirst ? r : p, a = b == r ? p : r;
            const std::string w = admissible(b, a);
            if (w.empty())
            {
                if (m.nodeDim[b] == 0) R.nVertexMerges++;
                collapse(b, a);
                return "";
            }
            if (why.empty()) why = w;
        }
        return why;
    };
    auto collapseEdgeWhy = [&](int p, int r) {
        const std::string w = admissible(p, r);
        return w.empty() ? admissible(r, p) : w;
    };
    if (micro)
    {
        // (1) micro edges, shortest first; rounds until no admissible collapse is left (a collapse can make another
        // one admissible); an edge whose node was removed or that no longer exists is skipped within a round
        auto edgeAlive = [&](int a, int c) {
            for (int t : nTris[size_t(a)])
            {
                const auto& q = m.tri[t];
                if (q[0] == c || q[1] == c || q[2] == c) return true;
            }
            return false;
        };
        auto collectMicro = [&] {
            std::vector<std::tuple<double, int, int>> cand;
            surfaceEdgeTris(m, &alive).forEach([&](uint64_t k, const std::vector<int>& tl) {
                const int a = int(k >> 32), c = int(k & 0xffffffffu);
                const double len = norm(m.x[a] - m.x[c]);
                if (len > micro->maxLenR) return;
                double lmax = 0;
                for (int t : tl) lmax = std::max(lmax, triLongestEdge(m, t));
                if (microEdge(len, lmax, *micro)) cand.push_back({len, a, c});
            });
            std::sort(cand.begin(), cand.end());
            return cand;
        };
        for (bool again = true; again;)
        {
            again = false;
            for (auto& [len, a, c] : collectMicro())
            {
                if (!edgeAlive(a, c)) continue;
                if (collapseEdge(a, c).empty())
                {
                    R.nMicro++, again = true, R.maxMicroMove = std::max(R.maxMicroMove, len);
                    for (int t : nTris[size_t(a)].empty() ? nTris[size_t(c)] : nTris[size_t(a)]) R.faces.insert(m.triFace[t]);
                }
            }
        }
        for (auto& [len, a, c] : collectMicro())
        {
            R.nMicroLeft++;
            if (R.leftWhy.empty())
            {
                char buf[160];
                std::snprintf(buf, sizeof buf, "micro edge of length %.3g at (%.6g, %.6g, %.6g): ", len, m.x[a].x, m.x[a].y, m.x[a].z);
                R.leftWhy = buf + collapseEdgeWhy(a, c);
            }
        }
        // (2) fins: each apex is collapsed into the end of the base edge that leaves the better triangles
        {
            const auto fins = findFins(m, surfaceEdgeTris(m, &alive), *micro);
            for (const FinPair& f : fins)
            {
                if (finOfCaps(f, micro->capApexes)) continue; // a double cap: split
                for (int p : {f.p, f.q})
                {
                    if (nTris[size_t(p)].empty()) continue; // already removed
                    std::vector<std::pair<double, int>> ends; // (-shape, end) best first
                    for (int x : {f.a, f.c})
                    {
                        double shape = 1e300;
                        for (int t : nTris[size_t(p)])
                        {
                            std::array<int, 3> q = m.tri[t];
                            if (q[0] == x || q[1] == x || q[2] == x) continue;
                            for (int& v : q)
                                if (v == p) v = x;
                            const double A2 = norm(cross(m.x[q[1]] - m.x[q[0]], m.x[q[2]] - m.x[q[0]]));
                            const double l = std::max({norm(m.x[q[1]] - m.x[q[0]]), norm(m.x[q[2]] - m.x[q[1]]), norm(m.x[q[0]] - m.x[q[2]])});
                            shape = std::min(shape, l > 0 ? A2 / (l * l) : 0.0);
                        }
                        ends.push_back({-shape, x});
                    }
                    std::sort(ends.begin(), ends.end());
                    std::string why;
                    bool done = false;
                    for (auto& [ns, x] : ends)
                    {
                        const std::string w = admissible(p, x);
                        if (w.empty())
                        {
                            R.maxFinMove = std::max(R.maxFinMove, norm(m.x[p] - m.x[x]));
                            collapse(p, x), R.nFin++, done = true;
                            for (int t : nTris[size_t(x)]) R.faces.insert(m.triFace[t]);
                            break;
                        }
                        if (why.empty()) why = w;
                    }
                    if (!done)
                    {
                        R.nFinLeft++;
                        if (R.leftWhy.empty())
                        {
                            char buf[160];
                            std::snprintf(buf, sizeof buf, "fin node at (%.6g, %.6g, %.6g): ", m.x[p].x, m.x[p].y, m.x[p].z);
                            R.leftWhy = buf + why;
                        }
                    }
                }
            }
        }
        // (3) caps that are not split: the apex (a face node) merges into the end of the curve edge chosen by findCaps
        for (auto& [b, a] : micro->capCollapses)
        {
            if (nTris[size_t(b)].empty() || nTris[size_t(a)].empty()) continue; // removed by an earlier collapse: found again next round
            const std::string w = admissible(b, a);
            if (w.empty())
            {
                R.maxCapMove = std::max(R.maxCapMove, norm(m.x[b] - m.x[a]));
                collapse(b, a), R.nCapCollapse++;
                for (int t : nTris[size_t(a)]) R.faces.insert(m.triFace[t]);
                continue;
            }
            R.nCapCollapseLeft++;
            if (R.capLeftWhy.empty())
            {
                char buf[160];
                std::snprintf(buf, sizeof buf, "cap apex at (%.6g, %.6g, %.6g): ", m.x[b].x, m.x[b].y, m.x[b].z);
                R.capLeftWhy = buf + w;
            }
        }
    }
    std::vector<int> deg;
    for (int t = 0; t < nT; ++t)
        if ((!micro || alive[size_t(t)]) && triDegenerate(m, m.tri[t], mergeTol)) deg.push_back(t), R.faces.insert(m.triFace[t]);
    R.nDegenerate = long(deg.size());
    for (int t : deg)
    {
        if (!alive[size_t(t)] || !triDegenerate(m, m.tri[t], mergeTol)) continue; // removed / repaired by an earlier collapse
        const auto q = m.tri[t];
        char buf[200];
        std::snprintf(buf, sizeof buf, "triangle %d (CAD face %d, at (%.6g, %.6g, %.6g)): ", t, m.triFace[t], m.x[q[0]].x, m.x[q[0]].y, m.x[q[0]].z);
        if (q[0] == q[1] || q[1] == q[2] || q[0] == q[2])
        {
            R.why = std::string(buf) + "repeated node";
            return R;
        }
        std::array<std::pair<double, int>, 3> el; // edges by length (ties: edge index)
        for (int e = 0; e < 3; ++e) el[size_t(e)] = {norm(m.x[q[(e + 1) % 3]] - m.x[q[e]]), e};
        std::sort(el.begin(), el.end());
        std::string why;
        bool done = false;
        for (auto& [len, e] : el)
        {
            if (len > maxLen)
            {
                if (why.empty()) why = "no edge is short enough to collapse (an edge flip would be needed)";
                break;
            }
            const int p = q[e], r = q[(e + 1) % 3];
            // remove the node of the higher CAD dimension (a face node before a curve node; CAD vertices stay); equal
            // dimensions: the node of the higher index first (deterministic)
            const bool rFirst = m.nodeDim[r] != m.nodeDim[p] ? m.nodeDim[r] > m.nodeDim[p] : r > p;
            for (int k = 0; k < 2 && !done; ++k)
            {
                const int b = (k == 0) == rFirst ? r : p, a = b == r ? p : r;
                const std::string w = admissible(b, a);
                if (w.empty()) collapse(b, a), done = true;
                else if (why.empty()) why = w;
            }
            if (done) break;
        }
        if (!done)
        {
            R.why = buf + why;
            return R;
        }
    }
    // the repaired surface: alive triangles only, every one of them non-degenerate
    Surface o;
    o.x = m.x, o.nodeDim = m.nodeDim, o.nodeTag = m.nodeTag;
    for (int t = 0; t < nT; ++t)
        if (alive[size_t(t)])
        {
            if (triDegenerate(m, m.tri[t], mergeTol))
            {
                R.why = "a degenerate triangle is left after the collapses";
                return R;
            }
            o.tri.push_back(m.tri[t]), o.triFace.push_back(m.triFace[t]);
            if (size_t(t) < m.triPatch.size()) o.triPatch.push_back(m.triPatch[t]);
            if (size_t(t) < m.triBL.size()) o.triBL.push_back(m.triBL[t]);
        }
    R.out = std::move(o);
    R.outCurves.erase(std::remove_if(R.outCurves.begin(), R.outCurves.end(), [](const CurveEdge& c) { return c.a < 0; }), R.outCurves.end());
    R.ok = true;
    return R;
}

// ---------------------------------------------------------------------------------------------------- parameters
enum class Mode
{
    FirstHeight, // h_1 given directly (uniform first height)
    AspectRatio, // h_1 = L_b / A_1 (L_b: local base size of section 15)
    Transition,  // polyMesher 'transition <ratio>': last layer = ratio x L_b
    LastRatio    // Fluent 'last-ratio': h_1 given (firstH), last layer = ratio x L_b, growth per column (opt-in)
};
inline const char* modeName(Mode m)
{
    return m == Mode::FirstHeight ? "firstHeight" : m == Mode::AspectRatio ? "aspectRatio" : m == Mode::LastRatio ? "lastRatio" : "transition";
}

struct Params
{
    int N = 0;
    double growth = 1.2;
    Mode mode = Mode::Transition;
    double value = 0.272;          // first height (length) | A_1 (ratio) | transition ratio
    double firstH = -1;            // LastRatio: the given first height h_1 (length)
    bool perFaceSize = false;      // 'layerThickness face': L_b replaced by the median L_b of the node's CAD face(s)
    // --- implementation choices, all explicit and recorded
    double groupAngleDeg = 30;     // theta of the normal-group formation [16] (degrees)
    int smoothIter = 10;           // sweeps of the direction smoothing (0 = off)
    double smoothWeight = 0.5;     // weight of the neighbour mean in one sweep (ratio)
    double maxTiltDeg = 40;        // largest tilt the smoothing may give a column against its wall candidate (degrees)
    bool concaveOffset = false;    // concave wall edges: column length T / q, so that the layer top stays an offset
                                   // of both walls (corner treatment; not the [17] option)
    bool offsetCorrection = false; // [17] h_new = h_old / (n_ref . n_new) after the direction change (default off)
    double correctionMinDot = 0.5; // the division of [17] is done only for dots >= this ("safely positive")
    double terminateAngleDeg = 75; // a column whose direction deviates more than this from an incident wall-face
                                   // normal is not built (local termination; the layers ramp down towards it)
    double gapClearance = -1;      // c of [18] as a length; < 0: c = gapClearanceRel x L_b of the node
    double gapClearanceRel = 0.5;
    double heightFloor = -1;       // h_floor of [18] as a length; < 0: h_floor = heightFloorRel x requested height
    double heightFloorRel = 0.05;
    int keepFirstHeight = 0;       // [18] 1: keep the requested first offset, squeeze the rest; 2: keep it, lower the growth, then stair
    bool stairTermination = false; // true: where the floor stops the compression only the upper layers are dropped
                                   // (stair); false: the column is terminated completely and its neighbours ramp
                                   // down to it (the dual layer cells of a stair are flat slivers)
    double rampSlope = 0.3;        // largest change of the total thickness per unit wall distance next to a
                                   // compressed / terminated column (ratio)
    // 'layerThicknessSmooth <s> [up <f>]' (v29, off by default): the requested total thickness becomes a field with
    // |dT/ds| <= s along the wall (s: dimensionless slope, ds: wall path between neighbouring columns).  Lower
    // envelope T_i = min_j (T_j + s d_ij) (only thins); with up f > 1 first the upper envelope max_j (T_j - s d_ij),
    // capped at f x the local request, then the lower envelope.  The ramp of the local restrictions (gap, validity
    // rounds) then uses min(rampSlope, s), so the restricted field stays inside the same slope.
    double thickSmoothSlope = 0;   // 0: off
    double thickSmoothUp = 1;      // largest raise factor of the upper envelope (1: only thinning)
    // 'layerNarrowEdges <lambda>' (v29, off by default): sharp-edge columns (several normal groups) that see further
    // normal groups within rho = lambda x max(L_b, T) along the wall (a second sharp edge closer than the layer is
    // thick: chamfer, narrow strip) take one common direction, the normalised sum of all group normals seen there.
    // The columns of such a strip become parallel instead of converging (concave) / diverging (convex).
    double narrowEdgeFactor = 0;   // 0: off
    bool regularise = true;        // [11.4] midpoint candidate with rollback
    int sideRings = 8;             // rings of non-BL surface nodes that follow the BL top at a BL / non-BL junction
    int maxRounds = 12;            // validity rounds (thin / terminate the columns of failing prisms)
    // prediction of the polygonal layer cells (the surface dual of the prisms) before any tet exists
    bool checkCells = true;
    double featureAngleDeg = 40;   // feature angle of the surface dual (the mesher's featureAngle)
    double maxNonOrthoDeg = 70;    // quality limits the layer cells are checked against (the mesher's limits)
    double maxSkewness = 4;
    double splitAngleDeg = 215;    // fluid angle above which the mesher splits the cell on a sharp solid edge
    // (v33.2) the mesher's feature edges of this surface (pmsf::classifyEdges with 'cadFeatures on': patch / angle / CAD
    // face border) as sorted pmsf::edgeKey of surface node pairs; an edge listed here separates two sectors of a node fan
    // (nodeRing) in addition to the patch / angle rule.  nullptr (default, and whenever no CAD face border edge was
    // promoted): the patch / angle rule alone (v33.1).  Not owned; must outlive the generator calls that read it.
    const std::vector<uint64_t>* featureEdges = nullptr;
    // execution only (never changes the result): threads of the parallel loops
    int threads = 1;
    // 'layerJunctionThinning on' (off by default): per surface node a factor in (0, 1] on the requested total
    // thickness (empty: off).  Set by the host from the columns whose final layer cells failed the quality limits
    // (feedback passes), already spread over the neighbourhood; the thickness ramp keeps it free of steps.
    std::vector<double> thinFactor;
    double squeezeEnd = 0;         // > 0: columns squeezed below this x request by the validity rounds are terminated
    double squeezeCount = 0;       // > 0 (squeezeEnd 0): only count the columns squeezeEnd = this would end (Result::nSqueezeWouldEnd)
    // 'layerConstant on' (off by default): constant first height AND constant layer count on every BL wall node.  Only
    // the growth rate of a column may change; no column loses a layer (no stair, no termination at sharp edges, pinch
    // regions, gaps, squeezed columns).  Modes FirstHeight (h_1 given, or firstHeightRel x reference L_b) and
    // LastRatio only.  Profile per column: r = min(maxGrowth, (lastRatio L_b / h_1)^(1/(N-1))) >= 1 (lastRatio <= 0:
    // r = growth everywhere).  A restricted column keeps h_1 and N and lowers r (>= 1); only when even N layers of h_1
    // do not fit are the N layers compressed uniformly (first-height conflict, recorded).  Columns that have no
    // marching direction at all (opposing normals: knife edge; corner of three non-BL boundaries) remain the only
    // exceptions and are counted (Result::nConstUnavoidable).
    bool constant = false;
    double constLastRatio = 0;     // > 0: last layer ~ this x L_b (per-column growth); <= 0: the 'growth' value everywhere
    double constMaxGrowth = 0;     // > 0: upper bound of the per-column growth
    // (v35) layerConstant, stair at sharp edges / where N x h_1 does not fit: instead of compressing the N layers below
    // h_1 the column keeps h_1 and drops its upper layers (n = floor(allowed / h_1) layers of h_1; none: the column
    // ends), and a sharp-edge column (direction nearly tangential to a wall face) ends as without layerConstant.  The
    // thickness ramp takes the neighbours down layer by layer.  Columns that fit N x h_1 are not touched.  false: v34.
    bool constDrop = false;
    // FirstHeight mode: h_1 = firstHRel x reference L_b of all BL wall nodes (one value for the whole surface; < 0: off)
    double firstHRel = -1;
    int firstHRef = 0;             // reference of firstHRel: 0 median L_b, 1 smallest L_b, 2 mean L_b
    // (v33.8) periodic patches: surface node pairs (a, b, map) with x_b = M(x_a), M = perMaps[map] (x -> R x + t).
    // Paired columns are kept exact images of each other (profile, direction, fitted heights, level positions) and
    // paired non-BL nodes get image positions on the core boundary, so the prism side faces and the core boundary on
    // the two periodic sides match.  Empty: no periodic patches (output unchanged).
    // (v33.8) checkMesh cell determinant guard (0: off).  A thin polygonal prism cell of height h on a wall of local
    // edge length ~L_b has an OpenFOAM cell determinant below 0.001 once L_b / h exceeds ~30 for a layer between two
    // layers (both caps are internal faces) and ~56 for the first layer (its wall face does not count); regular 5- to
    // 7-gon prisms: 29.9 .. 37.5 and 56 .. 75.  With detAspectInner > 0 every column whose layer 2 would exceed
    // L_b / h_2 > detAspectInner gets the growth r = L_b / (detAspectInner h_1) (at most detMaxGrowth), h_1 and N kept.
    // The first layer cannot be thickened (h_1 is the user's): columns with L_b / h_1 > detAspectFirst are counted and
    // the wall face size that would remove them is reported.
    double detAspectInner = 0;
    double detAspectFirst = 0;
    double detMaxGrowth = 2.5;
    struct PeriodicMap
    {
        double R[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
        V3 t;
    };
    std::vector<PeriodicMap> perMaps;
    std::vector<std::array<int, 3>> perPairs;
    // (v33.9) surface nodes whose columns are ended from the start (reason point-contact; sorted): the nodes of point
    // contacts (SurfaceCheck::pointContactsOnly, 'layerPinchPoint end') and their periodic images.  The neighbours ramp
    // down to them like to any terminated column.  Empty: no change.
    std::vector<int> endNodes;
};

// reasons for a column being thinner than requested (bit flags; a column can have several)
enum Reason : unsigned
{
    R_Gap = 1u << 0,           // [18] compression: T_sum > D_available
    R_GapNoRoom = 1u << 1,     // [18] D_available <= 0
    R_Floor = 1u << 2,         // the height floor decided a height / forced a termination
    R_FirstKept = 1u << 3,     // keep-first-height protected h_1 against a compression (conflict recorded)
    R_FirstConflict = 1u << 4, // the protected first height alone exceeds the allowed total
    R_Ramp = 1u << 5,          // thickness ramp next to a compressed / terminated column
    R_SharpEdge = 1u << 6,     // direction deviates more than terminateAngle from an incident face normal
    R_NoDirection = 1u << 7,   // no direction with positive compatibility (opposing normals / split fan)
    R_JunctionCorner = 1u << 8,  // node shared with three or more differently oriented non-BL boundaries
    R_JunctionTangent = 1u << 9, // the adjacent non-BL boundary leaves no direction to slide along
    R_InvalidPrism = 1u << 10,   // a prism of the column had a non-positive corner volume
    R_Intersection = 1u << 11,   // the BL top front intersected another part of the core boundary
    R_SideMesh = 1u << 12,       // the adjacent non-BL surface mesh could not follow the BL top
    R_GapVerify = 1u << 13,      // the fit was violated again after compression (floor / protection): re-fitted
    R_CellQuality = 1u << 14,    // a polygonal layer cell of the column would be invalid or beyond the quality limits
    R_Pinch = 1u << 15,          // most neighbours are terminated: terminated too (regular pinch-out region)
    R_Junction = 1u << 16,       // layerJunctionThinning: thinned because its final layer cells failed the limits
    R_PointContact = 1u << 17    // (v33.9) node of a point contact (CAD pinch point) or its periodic image: no layers (Params::endNodes)
};
inline std::string reasonText(unsigned r)
{
    static const char* names[] = {"gap",          "gap-no-room",     "floor",            "first-height-kept", "first-height-conflict",
                                  "ramp",         "sharp-edge",      "no-direction",     "junction-corner",   "junction-tangent",
                                  "invalid-prism", "intersection",   "side-mesh",        "gap-refit",         "cell-quality",
                                  "pinch-region", "junction-thinning", "point-contact"};
    std::string s;
    for (int i = 0; i < 18; ++i)
        if (r & (1u << i)) s += (s.empty() ? "" : "+") + std::string(names[i]);
    return s.empty() ? "none" : s;
}
constexpr int kNumReasons = 18;

struct Column
{
    int node = -1;
    std::vector<int> patches;  // wall patches of the incident BL triangles
    blm::BaseSize base;        // L_b, m, nFaces, general / low-valence branch
    double LbUsed = 0;         // base size used for the heights (= base.Lb unless perFaceSize)
    std::vector<double> hReq;  // requested heights (ideal profile)
    std::vector<double> h;     // achieved wall-normal heights before the path factor (0 for terminated layers)
    int n = 0;                 // achieved number of layers
    double allowed = 1e300;    // allowed total thickness (1e300: unrestricted)
    unsigned reasons = 0;
    // directions
    blm::Direction cand;       // candidate of [16] at the wall (before smoothing / constraints)
    V3 dir;                    // marching direction after smoothing and constraints (unit)
    double q = -1;             // compatibility of dir with the incident wall-face normals
    double smoothTurnDeg = 0;  // angle between cand.d and dir
    double pathFactor = 1;     // path length = pathFactor x height ([17] correction or junction constraint)
    bool corrected = false;    // [17] applied
    bool correctionUnsafe = false; // [17] requested but the dot product was not safely positive: not applied
    int edgeKind = 0;          // several normal groups: 1 concave edge / corner, 2 convex, 3 mixed (saddle); 0: one group
    int junction = 0;          // number of non-BL boundary directions at the node (0: wall interior)
    bool joint = false;        // layerNarrowEdges: common direction of nearby sharp edges (kept by the smoothing)
    double Tsmooth = 0;        // layerThicknessSmooth: requested total before the smoothing (0: not applied)
    int detRaised = 0;         // (v33.8) determinant guard: 1 growth raised, 2 raised but capped (detMaxGrowth)
    double detGrowth = 0;      // the raised growth
    std::vector<int> slideFaces[2]; // CAD faces the column slides on
    // gap record [18]
    int oppTri = -1;           // selected opposite face
    double D = -1, c = 0, Tself = 0, Topp = 0, s = 1;
    int oppNodes[3] = {-1, -1, -1};
    std::vector<int> oppNodeList; // nodes of the selected opposite face(s): the opposite demand is the largest over them
    blm::GapBranch gap = blm::GapBranch::Fits;
    int nRegularised = 0, nRegulariseRejected = 0;
    // result
    std::vector<V3> pos;       // N+1 level positions (level 0 = wall); terminated levels repeat the last position
    double total() const
    {
        double t = 0;
        for (double v : h) t += v;
        return t;
    }
    double totalReq() const
    {
        double t = 0;
        for (double v : hReq) t += v;
        return t;
    }
};

using CadProjector = std::function<bool(int dim, int tag, V3& p)>;

struct Result
{
    bool ok = false;
    std::string error;          // set when the stage failed: the caller must not continue
    std::vector<Column> col;    // one per BL surface node
    std::vector<int> colOf;     // per surface node: column index or -1
    std::vector<V3> core;       // per surface node: position on the boundary of the core volume
    int rounds = 0;
    long nPrisms = 0, nPrismsDegenerate = 0; // degenerate: at least one collapsed column edge (transition prism)
    double prismVolume = 0;
    long nSideMoved = 0;        // non-BL surface nodes moved to follow the BL top
    long nSmoothRejected = 0;   // direction-smoothing candidates rolled back
    long nRegularised = 0, nRegulariseRejected = 0;
    long nIntersections = 0, nInvalidPrisms = 0, nSideInverted = 0; // remaining after the last round (0 when ok)
    long nBadCells = 0, nCellsChecked = 0; // predicted polygonal layer cells: failing / checked in the last round
    double cellNonOrthoMax = 0;            // largest predicted non-orthogonality between layer cells [deg]
    long nThickLowered = 0, nThickRaised = 0; // layerThicknessSmooth: columns whose request was lowered / raised
    long nJoint = 0, nJointRejected = 0;      // layerNarrowEdges: columns given the common direction / candidates rejected
    long nJunctionThinned = 0;                // layerJunctionThinning: columns with a thinning factor < 1
    long nSqueezeEnded = 0;                   // layerJunctionThinning: squeezed columns whose layers were ended
    long nSqueezeWouldEnd = -1;               // Params::squeezeCount: columns squeezeEnd would end (-1: not counted)
    double h1Used = 0;                        // first height actually requested (FirstHeight / LastRatio; resolved firstHRel)
    long nDetRaised = 0, nDetCapped = 0, nDetFirst = 0; // (v33.8) determinant guard
    double h1RefLb = 0;                       // firstHRel: the reference L_b
    // layerConstant: final state of the columns
    long nConstFull = 0, nConstGrowthLowered = 0, nConstCompressed = 0, nConstUnavoidable = 0, nConstSharpKept = 0;
    long nConstDropped = 0, nConstDroppedAll = 0; // Params::constDrop: columns with fewer than N layers / of them with none
    double constGrowthMin = 0, constGrowthMax = 0; // realised growth rates (columns with N layers)
    std::vector<std::string> log; // decisions in the order they were taken
};

// --------------------------------------------------------------------------------------------------- generator
class Generator
{
public:
    Generator(const Surface& s, const Params& p, CadProjector cad) : S(s), P(p), cad_(std::move(cad)) {}

    Result run()
    {
        Result R;
        try
        {
            blm::validateProfile(P.N, P.growth, "layers");
            if (P.mode == Mode::FirstHeight)
            {
                if (!(P.firstHRel > 0)) blm::validateHeight(P.value, "layers: firstHeight");
            }
            else if (P.mode == Mode::AspectRatio)
            {
                if (!std::isfinite(P.value) || P.value <= 0) throw std::invalid_argument("layers: aspectRatio must be positive and finite");
            }
            else blm::validateHeight(P.value, "layers: transition");
            if (P.firstHRel >= 0 && (P.mode != Mode::FirstHeight || !std::isfinite(P.firstHRel) || P.firstHRel <= 0))
                throw std::invalid_argument("layers: firstHeightRel must be positive and finite (FirstHeight mode)");
            if (P.constant && P.mode != Mode::FirstHeight && P.mode != Mode::LastRatio)
                throw std::invalid_argument("layerConstant needs a constant first height: layers ... firstHeight <h1> | firstHeightRel <f> | lastRatio <h1> <ratio>");
            if (P.constant && P.constMaxGrowth > 0 && !(P.constMaxGrowth >= 1)) throw std::invalid_argument("layerConstant maxGrowth must be >= 1");
            if (P.mode == Mode::LastRatio) blm::validateHeight(P.firstH, "layers: lastRatio first height");
            build(R);
        }
        catch (const std::exception& e)
        {
            R.ok = false;
            R.error = e.what();
        }
        return R;
    }

private:
    const Surface& S;
    const Params& P;
    CadProjector cad_;
    std::vector<int> ntStart, ntList; // node -> triangles
    std::vector<std::vector<int>> blNbr; // per column: neighbouring columns over BL triangle edges
    std::map<int, int> endTwin;          // (v33.9) node of a point contact -> its coincident partner (Params::endNodes)

    static double rad(double deg) { return deg * 3.14159265358979323846 / 180.0; }

    void build(Result& R)
    {
        blProf().lap("(before build)");
        const int nN = int(S.x.size()), nT = int(S.tri.size());
        buildNodeTris();
        std::vector<V3> nIn(nT);
        for (int t = 0; t < nT; ++t) nIn[t] = S.inward(t);

        // ---- columns: every node of a BL triangle
        R.colOf.assign(nN, -1);
        for (int t = 0; t < nT; ++t)
            if (S.triBL[t])
                for (int v : S.tri[t]) R.colOf[v] = 0;
        for (int v = 0; v < nN; ++v)
            if (R.colOf[v] == 0)
            {
                R.colOf[v] = int(R.col.size());
                R.col.emplace_back();
                R.col.back().node = v;
            }
            else R.colOf[v] = -1;
        const int nC = int(R.col.size());
        if (nC == 0) throw std::runtime_error("layers: the selected patches have no surface triangles");
        blNbr.assign(nC, {});
        for (int t = 0; t < nT; ++t)
            if (S.triBL[t])
                for (int e = 0; e < 3; ++e)
                {
                    const int a = R.colOf[S.tri[t][e]], b = R.colOf[S.tri[t][(e + 1) % 3]];
                    blNbr[a].push_back(b), blNbr[b].push_back(a);
                }
        for (auto& l : blNbr) std::sort(l.begin(), l.end()), l.erase(std::unique(l.begin(), l.end()), l.end());
        setupPeriodic(R);

        blProf().lap("columns");
        const int nThrC = parThreads(P.threads, nC, 2000); // per-column loops: every column writes only itself
        // ---- [15] local base size from ALL incident faces of the node (implementation choice for nodes on the
        //      border of the BL walls: the fan includes the faces of the neighbouring boundary)
#pragma omp parallel for num_threads(nThrC) schedule(static, 512)
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            std::vector<std::array<int, 3>> inc;
            for (int i = ntStart[c.node]; i < ntStart[c.node + 1]; ++i) inc.push_back(S.tri[ntList[i]]);
            c.base = blm::localBaseSize(c.node, inc, [&](int id) { return S.x[id]; });
            c.LbUsed = c.base.Lb;
            for (int i = ntStart[c.node]; i < ntStart[c.node + 1]; ++i)
                if (S.triBL[ntList[i]]) c.patches.push_back(S.triPatch[ntList[i]]);
            std::sort(c.patches.begin(), c.patches.end());
            c.patches.erase(std::unique(c.patches.begin(), c.patches.end()), c.patches.end());
        }
        if (P.perFaceSize) // one size per CAD face: median L_b of the face's BL nodes, nodes on face borders take the smallest
        {
            std::map<int, std::vector<double>> byFace;
            for (int t = 0; t < nT; ++t)
                if (S.triBL[t])
                    for (int v : S.tri[t]) byFace[S.triFace[t]].push_back(R.col[R.colOf[v]].base.Lb);
            std::map<int, double> med;
            for (auto& [f, v] : byFace)
            {
                std::sort(v.begin(), v.end());
                med[f] = v[v.size() / 2];
            }
            for (auto& c : R.col)
            {
                double m = 1e300;
                for (int i = ntStart[c.node]; i < ntStart[c.node + 1]; ++i)
                    if (S.triBL[ntList[i]]) m = std::min(m, med[S.triFace[ntList[i]]]);
                c.LbUsed = m;
            }
        }
        blProf().lap("base size L_b");
        // ---- firstHeightRel: ONE first height for the whole surface from a reference of the local base sizes
        double h1Fixed = P.mode == Mode::FirstHeight ? P.value : P.mode == Mode::LastRatio ? P.firstH : 0.0;
        if (P.mode == Mode::FirstHeight && P.firstHRel > 0)
        {
            std::vector<double> lb(nC);
            for (int ci = 0; ci < nC; ++ci) lb[ci] = R.col[ci].LbUsed;
            double ref = 0;
            if (P.firstHRef == 1) ref = *std::min_element(lb.begin(), lb.end());
            else if (P.firstHRef == 2)
            {
                for (double v : lb) ref += v;
                ref /= double(nC);
            }
            else
            {
                std::nth_element(lb.begin(), lb.begin() + nC / 2, lb.end());
                ref = lb[nC / 2];
            }
            h1Fixed = P.firstHRel * ref;
            blm::validateHeight(h1Fixed, "layers: firstHeightRel x reference L_b");
            R.h1RefLb = ref;
            char buf[240];
            std::snprintf(buf, sizeof buf, "firstHeightRel %g x %s L_b %.6g = h_1 %.6g (one value for every wall node)", P.firstHRel,
                          P.firstHRef == 1 ? "smallest" : P.firstHRef == 2 ? "mean" : "median", ref, h1Fixed);
            R.log.push_back(buf);
        }
        R.h1Used = h1Fixed;
        // ---- requested (ideal) profile of every column [3, 11.1, 11.2]
#pragma omp parallel for num_threads(nThrC) schedule(static, 512)
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            if (P.constant)
            {
                // layerConstant: h_1 and N fixed, the growth of the column follows the last-layer target
                const double last = P.mode == Mode::LastRatio ? P.value : P.constLastRatio;
                double r = last > 0 ? blm::lastRatioGrowth(h1Fixed, last * c.LbUsed, P.N) : P.growth;
                if (P.constMaxGrowth > 0) r = std::min(r, P.constMaxGrowth);
                r = detGrowth(c, h1Fixed, r);
                c.hReq = blm::layerHeights(h1Fixed, std::max(1.0, r), P.N);
                c.h = c.hReq, c.n = P.N;
                continue;
            }
            if (P.mode == Mode::LastRatio)
            {
                c.hReq = blm::layerHeights(P.firstH, detGrowth(c, P.firstH, blm::lastRatioGrowth(P.firstH, P.value * c.LbUsed, P.N)), P.N);
                c.h = c.hReq, c.n = P.N;
                continue;
            }
            const double h1 = P.mode == Mode::FirstHeight   ? h1Fixed
                              : P.mode == Mode::AspectRatio ? blm::firstHeightFromAspect(c.LbUsed, P.value)
                                                            : blm::firstHeightFromTransition(c.LbUsed, P.value, P.growth, P.N);
            c.hReq = blm::layerHeights(h1, P.mode == Mode::FirstHeight ? detGrowth(c, h1, P.growth) : P.growth, P.N);
            c.h = c.hReq, c.n = P.N;
        }
        if (P.detAspectInner > 0 || P.detAspectFirst > 0)
        {
            long nRaised = 0, nCapped = 0, nFirst = 0;
            double rMax = 0, lbFirstMin = 1e300;
            for (auto& c : R.col)
            {
                nRaised += c.detRaised > 0, nCapped += c.detRaised == 2, rMax = std::max(rMax, c.detGrowth);
                if (P.detAspectFirst > 0 && c.hReq.size() && c.LbUsed > P.detAspectFirst * c.hReq[0]) ++nFirst, lbFirstMin = std::min(lbFirstMin, c.LbUsed);
            }
            R.nDetRaised = nRaised, R.nDetCapped = nCapped, R.nDetFirst = nFirst;
            char buf[420];
            std::snprintf(buf, sizeof buf,
                          "checkMesh determinant guard: %ld columns got a larger growth so that L_b / h_2 <= %g (largest growth %.3g; %ld of them "
                          "capped at %g and still beyond); %ld columns have L_b / h_1 > %g (first layer: determinant < 0.001 expected; wall faces "
                          "of size <= %.4g there would avoid it)", nRaised, P.detAspectInner, rMax, nCapped, P.detMaxGrowth, nFirst, P.detAspectFirst,
                          nFirst ? P.detAspectFirst * (R.h1Used > 0 ? R.h1Used : lbFirstMin / P.detAspectFirst) : 0.0);
            R.log.push_back(buf);
        }
        if (P.thickSmoothSlope > 0) smoothThickness(R);
        syncProfile(R);

        blProf().lap("profile");
        // ---- [16] direction candidates from the incident BL faces
        const double theta = rad(P.groupAngleDeg), cosTerm = std::cos(rad(P.terminateAngleDeg));
        std::vector<std::vector<V3>> fan(nC);                   // inward unit normals of the incident BL faces
        std::vector<std::vector<V3>> groupDirs(nC);             // g_k of the candidate (for the [17] reference)
#pragma omp parallel for num_threads(nThrC) schedule(dynamic, 256)
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            std::vector<int> ts;
            for (int i = ntStart[c.node]; i < ntStart[c.node + 1]; ++i)
                if (S.triBL[ntList[i]]) ts.push_back(ntList[i]);
            std::vector<std::pair<int, int>> adj;
            for (size_t i = 0; i < ts.size(); ++i)
                for (size_t j = i + 1; j < ts.size(); ++j)
                {
                    int shared = 0;
                    for (int a : S.tri[ts[i]])
                        for (int b : S.tri[ts[j]]) shared += a == b;
                    if (shared >= 2) adj.push_back({int(i), int(j)});
                }
            for (int t : ts) fan[ci].push_back(nIn[t]);
            c.cand = blm::candidateDirection(fan[ci], adj, theta);
            c.dir = c.cand.d, c.q = c.cand.q;
            const auto groups = blm::formGroups(fan[ci], adj, theta);
            for (auto& g : groups)
            {
                V3 m;
                for (int i : g) m = m + fan[ci][i];
                bool okG;
                m = blm::normalized(m, okG, 1e-9);
                if (okG) groupDirs[ci].push_back(m);
            }
            if (groups.size() > 1 && groupDirs[ci].size() == groups.size())
            {
                // concave: the faces of every other group rise above the plane of a group (seen from the fluid)
                int nPos = 0, nNeg = 0;
                for (size_t k = 0; k < groups.size(); ++k)
                    for (size_t l = 0; l < groups.size(); ++l)
                    {
                        if (k == l) continue;
                        double sc = 0;
                        for (int i : groups[l])
                        {
                            const auto& q = S.tri[ts[i]];
                            const V3 e = (1.0 / 3.0) * (S.x[q[0]] + S.x[q[1]] + S.x[q[2]]) - S.x[c.node];
                            sc += dot(e, groupDirs[ci][k]) / (norm(e) + 1e-300);
                        }
                        sc /= double(groups[l].size());
                        nPos += sc > 0.02, nNeg += sc < -0.02;
                    }
                c.edgeKind = nPos && !nNeg ? 1 : nNeg && !nPos ? 2 : 3;
            }
            if (c.cand.method == blm::DirMethod::None) terminate(c, R_NoDirection);
        }
        // (v33.9) point contacts: no layers at the node; the two coincident nodes of a contact count as one vertex in the
        // front intersection test (their triangles touch there by construction)
        endTwin.clear();
        if (!P.endNodes.empty())
        {
            V3 lo = S.x[0], hi = S.x[0];
            for (const V3& x : S.x)
                lo = V3{std::min(lo.x, x.x), std::min(lo.y, x.y), std::min(lo.z, x.z)}, hi = V3{std::max(hi.x, x.x), std::max(hi.y, x.y), std::max(hi.z, x.z)};
            const double tol = 1e-8 * norm(hi - lo);
            for (int v : P.endNodes)
            {
                if (v < 0 || v >= nN) continue;
                if (R.colOf[size_t(v)] >= 0) terminate(R.col[size_t(R.colOf[size_t(v)])], R_PointContact);
                for (int w : P.endNodes)
                    if (w != v && w >= 0 && w < nN && norm(S.x[size_t(v)] - S.x[size_t(w)]) <= tol) endTwin[v] = w;
            }
        }
        blProf().lap("direction candidates");
        // ---- junctions with non-BL boundaries: the column must stay ON the adjacent boundary
        std::vector<std::vector<V3>> slideN(nC); // unit normals of the constraint surfaces (1 or 2)
#pragma omp parallel for num_threads(nThrC) schedule(dynamic, 256)
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            std::vector<V3> cl;           // cluster directions (first member decides membership)
            std::vector<V3> clSum;
            std::vector<std::vector<int>> clFaces;
            for (int i = ntStart[c.node]; i < ntStart[c.node + 1]; ++i)
            {
                const int t = ntList[i];
                if (S.triBL[t]) continue;
                int k = -1;
                for (size_t j = 0; j < cl.size() && k < 0; ++j)
                    if (dot(cl[j], nIn[t]) >= std::cos(theta)) k = int(j);
                if (k < 0) k = int(cl.size()), cl.push_back(nIn[t]), clSum.push_back({}), clFaces.emplace_back();
                clSum[k] = clSum[k] + nIn[t];
                clFaces[k].push_back(S.triFace[t]);
            }
            c.junction = int(cl.size());
            if (cl.empty() || c.n == 0) continue;
            if (cl.size() >= 3)
            {
                terminate(c, R_JunctionCorner);
                continue;
            }
            bool okN;
            std::vector<V3> m;
            for (auto& v : clSum) m.push_back(blm::normalized(v, okN, 1e-12));
            V3 d = c.dir;
            if (m.size() == 2 && norm(cross(m[0], m[1])) > 0.26)
            {
                V3 t = blm::normalized(cross(m[0], m[1]), okN);
                const double a = dot(d, t);
                if (std::abs(a) < 0.26) { terminate(c, R_JunctionTangent); continue; }
                d = a > 0 ? t : -1.0 * t;
            }
            else
            {
                V3 mm = m[0];
                if (m.size() == 2) mm = blm::normalized(m[0] + m[1], okN), m = {mm};
                const V3 t = d - dot(d, mm) * mm;
                if (norm(t) < 0.26) { terminate(c, R_JunctionTangent); continue; }
                d = blm::normalized(t, okN);
            }
            slideN[ci] = m;
            for (size_t k = 0; k < m.size() && k < 2; ++k)
            {
                auto& f = c.slideFaces[k];
                f = clFaces[k];
                if (m.size() == 1 && clFaces.size() == 2) f.insert(f.end(), clFaces[1].begin(), clFaces[1].end());
                std::sort(f.begin(), f.end()), f.erase(std::unique(f.begin(), f.end()), f.end());
            }
            c.dir = d, c.q = blm::compatibility(fan[ci], d);
        }
        blProf().lap("junctions");
        if (P.narrowEdgeFactor > 0) narrowEdges(R, fan, groupDirs, theta, cosTerm);
        // ---- direction smoothing (implementation choice): candidate move with rollback.  The tangential part of the
        //      neighbours' mean layer displacement tilts a column: next to a concave edge the columns lean away from
        //      the edge, next to a convex edge towards it, so the squeeze / stretch of the layer top is spread over
        //      several rings of cells.  Only wall-interior nodes with a single normal group are tilted; edge / corner
        //      nodes (several groups) and junction nodes keep their direction.  Nothing changes on a flat wall.
        blProf().lap("direction setup (pre-smoothing)");
        const double tanMax = std::tan(rad(P.maxTiltDeg));
        std::vector<V3> tilt(nC);     // tangential offset tau: d = normalize(n + tau)
        auto dispOf = [&](int j, V3 tl) { // displacement of column j per unit ... times its requested total
            const Column& c = R.col[j];
            const double T = c.totalReq();
            if (c.n == 0) return V3{};
            if (c.junction == 0 && c.cand.nGroups == 1 && !c.joint) return T * (c.cand.d + tl);
            return (T / std::max(c.q, 0.5)) * c.dir; // edge / corner / junction: full offset position
        };
        for (int it = 0; it < P.smoothIter; ++it)
        {
            std::vector<V3> nt(tilt);
            int64_t nRej = 0;
            // Jacobi sweep: reads tilt, writes nt[ci] only
#pragma omp parallel for num_threads(nThrC) schedule(static, 512) reduction(+ : nRej)
            for (int ci = 0; ci < nC; ++ci)
            {
                const Column& c = R.col[ci];
                if (c.n == 0 || c.junction > 0 || c.cand.nGroups != 1 || c.joint) continue;
                V3 avg;
                int k = 0;
                for (int j : blNbr[ci])
                    if (R.col[j].n > 0) avg = avg + dispOf(j, tilt[j]), ++k;
                if (!k) continue;
                avg = (1.0 / k) * avg;
                const V3 n = c.cand.d;
                V3 cand = (1 - P.smoothWeight) * tilt[ci] + (P.smoothWeight / c.totalReq()) * (avg - dot(avg, n) * n);
                cand = cand - dot(cand, n) * n;
                const double l = norm(cand);
                if (l > tanMax) cand = (tanMax / l) * cand;
                // rollback when the candidate sees an incident face worse than the termination limit or clearly
                // worse than the wall candidate does
                bool okD;
                const V3 d = blm::normalized(n + cand, okD, 1e-9);
                const double qn = okD ? blm::compatibility(fan[ci], d) : -1;
                if (!okD || qn < cosTerm || qn < 0.5 * c.cand.q) { nRej++; continue; }
                nt[ci] = cand;
            }
            R.nSmoothRejected += long(nRej);
            tilt.swap(nt);
        }
#pragma omp parallel for num_threads(nThrC) schedule(static, 512)
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            if (c.n == 0) continue;
            if (c.junction == 0 && c.cand.nGroups == 1 && !c.joint)
            {
                bool okD;
                c.dir = blm::normalized(c.cand.d + tilt[ci], okD, 1e-9);
            }
            c.q = blm::compatibility(fan[ci], c.dir);
            c.smoothTurnDeg = std::acos(std::max(-1.0, std::min(1.0, dot(c.dir, c.cand.d)))) * 180.0 / 3.14159265358979323846;
            // local termination where the direction is (nearly) tangential to an incident wall face
            if (c.q < cosTerm)
            {
                // layerConstant: a sharp-edge column keeps its N layers (thin: the fit gives it the smallest stack,
                // N x h_1, the ramp blends the neighbours); only a column without any usable direction ends
                if (!P.constant || c.q <= 0 || P.constDrop) { terminate(c, c.q <= 0 ? R_NoDirection : R_SharpEdge); continue; }
                c.reasons |= R_SharpEdge;
            }
            // path factor (path length = factor x height):
            //  - junction with another boundary: the column is tilted into that boundary; 1/(n_ref . d) keeps the
            //    layers parallel to the wall (projection-preserving step, the formula of [17])
            //  - concave edge / corner between layer walls (option concaveOffset): 1/q, the layer top stays an offset
            //    of all walls meeting there
            //  - elsewhere: the [17] correction only when the option is on
            double cmin = 1;
            for (auto& g : groupDirs[ci]) cmin = std::min(cmin, dot(g, c.dir));
            // (layerConstant keeps the plain path at edges: the offset path h_1 / q of the whole column made the
            // junction / trailing-edge layer cells fail on a wing-body test; the wall-normal first height there is
            // h_1 cos(angle / 2), on the safe side for y+.  layerConcaveOffset on still applies it on request.)
            const bool corner = P.concaveOffset && c.edgeKind == 1;
            if (c.junction > 0 || P.offsetCorrection || corner)
            {
                double hn;
                if (blm::projectionPreservingHeight(1.0, V3{cmin, 0, 0}, V3{1, 0, 0}, P.correctionMinDot, hn)) c.pathFactor = hn, c.corrected = true;
                else
                {
                    c.correctionUnsafe = true; // not safely positive: no division by the dot product; capped factor at corners / junctions
                    c.pathFactor = (c.junction > 0 || corner) ? 1.0 / P.correctionMinDot : 1.0;
                }
            }
        }

        blProf().lap("direction smoothing");
        syncDirections(R, fan);
        // ---- search structure over the wall surface (all boundary triangles) for the opposite-face search [18]
        std::vector<Box> tb(nT);
#pragma omp parallel for num_threads(parThreads(P.threads, nT, 20000)) schedule(static)
        for (int t = 0; t < nT; ++t)
            for (int v : S.tri[t]) tb[t].add(S.x[v]);
        Bvh wallTree;
        wallTree.build(tb, P.threads);
        blProf().lap("opposite face: boxes + BVH");
        double Tglob = 0;
        for (auto& c : R.col) Tglob = std::max(Tglob, c.totalReq());
        auto clearance = [&](const Column& c) { return P.gapClearance >= 0 ? P.gapClearance : P.gapClearanceRel * c.base.Lb; };
        // candidate opposite face: first face hit by the ray along the column direction that (direction filter)
        // faces the column, (topology filter) is not incident to the node, (region filter) bounds the same fluid
        // region (all triangles of the checked closed surface do).  D = distance from the node to the closest
        // point of THAT face.
#pragma omp parallel for num_threads(nThrC) schedule(dynamic, 256) // columns are independent
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            if (c.n == 0) continue;
            c.c = clearance(c);
            const V3 o = S.x[c.node];
            const double tmax = 3.0 * (c.totalReq() * c.pathFactor + Tglob + c.c);
            double best = 1e300;
            std::vector<std::pair<double, int>> hits;
            wallTree.ray(o, c.dir, tmax, [&](int t) {
                const auto& q = S.tri[t];
                if (q[0] == c.node || q[1] == c.node || q[2] == c.node) return;
                if (dot(nIn[t], c.dir) >= 0) return;
                const double tt = rayTriangle(o, c.dir, S.x[q[0]], S.x[q[1]], S.x[q[2]]);
                if (tt < 0 || tt > tmax) return;
                hits.push_back({tt, t}), best = std::min(best, tt);
            });
            if (hits.empty()) continue;
            // a ray through an edge or a node of the opposite surface hits several faces at the same distance: all of
            // them are the selected opposite face (the result must not depend on round-off or on the length unit)
            std::sort(hits.begin(), hits.end());
            c.D = 1e300;
            for (auto& [tt, t] : hits)
            {
                if (tt > best * (1 + 1e-6)) break;
                const auto& q = S.tri[t];
                if (c.oppTri < 0 || t < c.oppTri) c.oppTri = t;
                c.D = std::min(c.D, norm(closestOnTriangle(o, S.x[q[0]], S.x[q[1]], S.x[q[2]]) - o));
                for (int k = 0; k < 3; ++k) c.oppNodeList.push_back(q[k]);
            }
            std::sort(c.oppNodeList.begin(), c.oppNodeList.end());
            c.oppNodeList.erase(std::unique(c.oppNodeList.begin(), c.oppNodeList.end()), c.oppNodeList.end());
            for (int k = 0; k < 3; ++k) c.oppNodes[k] = S.tri[c.oppTri][k];
        }

        blProf().lap("opposite face (BVH + rays)");
        // ---- rounds: fit the columns into their allowed thickness, march, check, thin the columns of failing
        //      prisms / intersections and repeat.  A failing configuration is never returned as a success.
        std::vector<double> extra(nC, 1e300); // allowed totals from the validity rounds
        std::vector<int> nHit(nC, 0);
        bool squeezeDone = false;
        if (!P.thinFactor.empty()) // layerJunctionThinning: local thinning, proportional (same number of layers)
            for (int ci = 0; ci < nC; ++ci)
            {
                const int v = R.col[ci].node;
                const double f = v < int(P.thinFactor.size()) ? P.thinFactor[v] : 1.0;
                if (f < 1.0)
                {
                    extra[ci] = std::max(0.0, f) * R.col[ci].totalReq();
                    if (P.constant) extra[ci] = std::max(extra[ci], P.N * R.col[ci].hReq[0]); // keeps N layers of h_1
                    R.col[ci].reasons |= R_Junction;
                    ++R.nJunctionThinned;
                }
            }
        for (int round = 0;; ++round)
        {
            R.rounds = round + 1;
            blProf().lap("rounds: misc");
            syncExtra(extra);
            fitAll(R, extra);
            for (int it = 0; it < 4 && syncFitLimits(R, extra); ++it) fitAll(R, extra); // the ramp follows the pair minimum
            copyFit(R);
            blProf().lap("rounds: fitAll (gap/ramp)");
            march(R);
            blProf().lap("rounds: march");
            if (P.regularise) regularise(R);
            syncPositions(R);
            blProf().lap("rounds: regularise");
            adaptSides(R);
            syncCore(R);
            blProf().lap("rounds: adaptSides");
            std::vector<char> bad(nC, 0);
            unsigned why = 0;
            R.nInvalidPrisms = checkPrisms(R, bad, R_InvalidPrism, why);
            blProf().lap("rounds: checkPrisms");
            R.nSideInverted = checkSides(R, bad, why);
            blProf().lap("rounds: checkSides");
            R.nIntersections = checkIntersections(R, bad, why);
            blProf().lap("rounds: checkIntersections");
            R.nBadCells = P.checkCells ? checkCells(R, bad) : 0;
            blProf().lap("rounds: checkCells");
            for (auto& pr : perCol) // a failing column thins its periodic image too
            {
                const char v = std::max(bad[size_t(pr[0])], bad[size_t(pr[1])]);
                if (!v) continue;
                if (R.col[size_t(pr[0])].n > 0) bad[size_t(pr[0])] = v;
                if (R.col[size_t(pr[1])].n > 0) bad[size_t(pr[1])] = v;
            }
            long nBad = 0;
            for (int ci = 0; ci < nC; ++ci) nBad += bad[ci];
            char buf[256];
            std::snprintf(buf, sizeof buf,
                          "round %d: invalid prisms %ld, inverted side triangles %ld, front intersections %ld, layer cells failing %ld of %ld "
                          "(largest non-orthogonality %.1f deg) -> %ld columns to thin",
                          round + 1, R.nInvalidPrisms, R.nSideInverted, R.nIntersections, R.nBadCells, R.nCellsChecked, R.cellNonOrthoMax, nBad);
            R.log.push_back(buf);
            if (P.squeezeEnd > 0 && !P.constant && !squeezeDone && R.nInvalidPrisms == 0 && R.nSideInverted == 0 && R.nIntersections == 0)
            {
                // layerJunctionThinning: columns the validity rounds squeezed below squeezeEnd x their request end their
                // layers (the ramp takes the neighbours down); one more fit / march / check follows
                squeezeDone = true;
                long nEnd = 0;
                for (int ci = 0; ci < nC; ++ci)
                {
                    Column& c = R.col[ci];
                    if (c.n == 0 || !(c.reasons & (R_InvalidPrism | R_Intersection | R_SideMesh | R_CellQuality))) continue;
                    if (c.total() < P.squeezeEnd * c.totalReq()) extra[ci] = 0.0, c.reasons |= R_Junction, ++nEnd;
                }
                R.nSqueezeEnded = nEnd;
                std::snprintf(buf, sizeof buf, "layerJunctionThinning: %ld columns squeezed below %g x their request by the validity rounds end their layers",
                              nEnd, P.squeezeEnd);
                R.log.push_back(buf);
                if (nEnd > 0) continue;
            }
            else if (P.squeezeEnd <= 0 && P.squeezeCount > 0 && !P.constant && !squeezeDone && R.nInvalidPrisms == 0 && R.nSideInverted == 0 && R.nIntersections == 0)
            {
                // read only ([AUTO-BL] automatic junction thinning): the columns the rule above would end at this round;
                // none -> a pass with squeezeEnd builds exactly these layers
                squeezeDone = true;
                long nEnd = 0;
                for (int ci = 0; ci < nC; ++ci)
                {
                    const Column& c = R.col[ci];
                    if (c.n == 0 || !(c.reasons & (R_InvalidPrism | R_Intersection | R_SideMesh | R_CellQuality))) continue;
                    if (c.total() < P.squeezeCount * c.totalReq()) ++nEnd;
                }
                R.nSqueezeWouldEnd = nEnd;
            }
            if (R.nInvalidPrisms == 0 && R.nSideInverted == 0 && R.nIntersections == 0 && R.nBadCells == 0) break;
            if (R.nInvalidPrisms == 0 && R.nSideInverted == 0 && R.nIntersections == 0 && (round + 1 >= P.maxRounds || nBad == 0))
            {
                // only quality predictions remain: the layers are valid prisms; the cells are reported, not hidden
                std::snprintf(buf, sizeof buf, "WARNING: %ld layer cells are predicted beyond the quality limits after %d rounds (reported again on the final mesh)",
                              R.nBadCells, round + 1);
                R.log.push_back(buf);
                break;
            }
            if (round + 1 >= P.maxRounds || nBad == 0)
            {
                std::snprintf(buf, sizeof buf,
                              "boundary-layer stage failed: after %d validity rounds %ld invalid prisms, %ld inverted side triangles and "
                              "%ld intersections of the layer front remain",
                              round + 1, R.nInvalidPrisms, R.nSideInverted, R.nIntersections);
                std::string msg = buf;
                if (!sideBadByPatch.empty())
                {
                    msg += " (inverted side triangles per patch:";
                    for (size_t pt = 0; pt < sideBadByPatch.size(); ++pt)
                        if (sideBadByPatch[pt]) msg += " " + std::to_string(pt) + ":" + std::to_string(sideBadByPatch[pt]);
                    msg += ")";
                }
                throw std::runtime_error(msg);
            }
            for (int ci = 0; ci < nC; ++ci)
            {
                if (!bad[ci]) continue;
                Column& c = R.col[ci];
                ++nHit[ci];
                // thin to 60 % of the current thickness; from the fourth hit on the column is terminated
                const double cur = c.total();
                // layerConstant: never terminated, the column keeps its N layers and gets thinner (growth first, then h_1)
                extra[ci] = nHit[ci] >= 4 && !P.constant ? 0.0 : 0.6 * std::min(cur, extra[ci]);
                c.reasons |= bad[ci] == 1 ? R_InvalidPrism : bad[ci] == 2 ? R_SideMesh : bad[ci] == 3 ? R_Intersection : R_CellQuality;
            }
        }
        blProf().lap("rounds: misc");
        // statistics of the prisms
        for (int t = 0; t < nT; ++t)
        {
            if (!S.triBL[t]) continue;
            const Column* c[3] = {&R.col[R.colOf[S.tri[t][0]]], &R.col[R.colOf[S.tri[t][1]]], &R.col[R.colOf[S.tri[t][2]]]};
            for (int k = 1; k <= P.N; ++k)
            {
                int nz = 0;
                for (auto* cc : c) nz += cc->n >= k;
                if (!nz) continue;
                R.nPrisms++, R.nPrismsDegenerate += nz < 3;
                // volume of the (possibly degenerate) prism between levels k-1 and k: three tets
                const V3 a0 = c[0]->pos[k - 1], b0 = c[1]->pos[k - 1], c0 = c[2]->pos[k - 1];
                const V3 a1 = c[0]->pos[k], b1 = c[1]->pos[k], c1 = c[2]->pos[k];
                auto tv = [](V3 p, V3 q, V3 r, V3 s2) { return dot(cross(q - p, r - p), s2 - p) / 6.0; };
                R.prismVolume += -(tv(a0, b0, c0, a1) + tv(b0, c0, a1, b1) + tv(c0, a1, b1, c1));
            }
        }
        blProf().lap("prism statistics");
        if (P.constant)
        {
            R.constGrowthMin = 1e300, R.constGrowthMax = 0;
            for (auto& c : R.col)
            {
                const size_t ciS = size_t(&c - R.col.data());
                if (ciS < stairMark_.size() && stairMark_[ciS] && c.n < P.N)
                {
                    ++R.nConstDropped, R.nConstDroppedAll += c.n == 0;
                    continue;
                }
                if (c.n == 0) { ++R.nConstUnavoidable; continue; }
                if (c.reasons & R_SharpEdge) ++R.nConstSharpKept;
                if (c.reasons & R_FirstConflict) { ++R.nConstCompressed; continue; }
                const double r = P.N > 1 ? c.h[1] / c.h[0] : 1.0;
                R.constGrowthMin = std::min(R.constGrowthMin, r), R.constGrowthMax = std::max(R.constGrowthMax, r);
                bool same = true;
                for (int i = 0; i < P.N && same; ++i) same = std::abs(c.h[i] - c.hReq[i]) <= 1e-9 * c.hReq[i];
                ++(same ? R.nConstFull : R.nConstGrowthLowered);
            }
            if (R.constGrowthMax == 0) R.constGrowthMin = 0;
            char buf[400];
            std::snprintf(buf, sizeof buf,
                          "layerConstant: h_1 %.6g, N %d on %ld of %zu columns (%ld as requested, %ld with a lowered growth, %ld compressed "
                          "uniformly below h_1, %ld sharp-edge columns kept); growth %.4f .. %.4f; %ld columns without any direction "
                          "(knife edge / corner of three non-BL boundaries) have no layers",
                          R.h1Used, P.N, long(R.col.size()) - R.nConstUnavoidable, R.col.size(), R.nConstFull, R.nConstGrowthLowered,
                          R.nConstCompressed, R.nConstSharpKept, R.constGrowthMin, R.constGrowthMax, R.nConstUnavoidable);
            R.log.push_back(buf);
            if (P.constDrop && R.nConstDropped > 0)
            {
                std::snprintf(buf, sizeof buf,
                              "layerConstant stair: %ld columns around a sharp concave edge, where N x h_1 does not fit, keep h_1 and drop "
                              "upper layers (%ld of them have no layer left)", R.nConstDropped, R.nConstDroppedAll);
                R.log.push_back(buf);
            }
        }
        R.ok = true;
    }

    // layerConstant: heights of a column limited to the total 'allowed': all N layers, h_1 kept and the growth lowered
    // (r in [1, r of the request]); when N x h_1 > allowed the N layers are uniform, allowed / N each (conflict)
    struct ConstFit
    {
        std::vector<double> h;
        bool lowered = false, compressed = false;
    };
    static ConstFit constFit(const std::vector<double>& hReq, double allowed)
    {
        const int N = int(hReq.size());
        ConstFit f;
        f.h = hReq;
        double req = 0;
        for (double v : hReq) req += v;
        if (N == 0 || req <= allowed * (1 + 1e-12)) return f;
        const double h1 = hReq[0];
        if (N * h1 >= allowed)
        {
            std::fill(f.h.begin(), f.h.end(), std::max(0.0, allowed) / N);
            f.compressed = true;
            return f;
        }
        const double r = N > 1 ? hReq[1] / hReq[0] : 1.0;
        auto sumAt = [&](double q) { double t = 0, a = h1; for (int i = 0; i < N; ++i) t += a, a *= q; return t; };
        double lo = 1, hi = std::max(1.0, r);
        for (int it = 0; it < 100; ++it)
        {
            const double mid = 0.5 * (lo + hi);
            (sumAt(mid) > allowed ? hi : lo) = mid;
        }
        double a = h1;
        for (int i = 0; i < N; ++i) f.h[i] = a, a *= lo;
        f.lowered = true;
        return f;
    }
    static constexpr unsigned kConstEnd = R_NoDirection | R_JunctionCorner | R_JunctionTangent | R_PointContact; // layerConstant: no direction at all
    const bool perEndExact_ = !(std::getenv("PM_BL_PER_ENDSYNC") && std::getenv("PM_BL_PER_ENDSYNC")[0] == '0');
    std::vector<char> stairMark_; // (v35) per column: in the stair region of the last fit (empty: no sharp-edge column)
    unsigned constEnd() const { return P.constDrop ? (kConstEnd | R_SharpEdge) : kConstEnd; } // (v35) stair: sharp-edge columns end too

    // (v33.8) growth of a column raised so that layer 2 keeps L_b / h_2 <= detAspectInner (checkMesh cell determinant)
    double detGrowth(Column& c, double h1, double r) const
    {
        if (!(P.detAspectInner > 0) || P.N < 2 || !(h1 > 0)) return r;
        const double need = c.LbUsed / (P.detAspectInner * h1);
        if (need <= r) return r;
        const double rr = std::min(need, std::max(r, P.detMaxGrowth));
        c.detRaised = rr < need * (1 - 1e-12) ? 2 : 1;
        c.detGrowth = rr;
        return rr;
    }
    // ---- (v33.8) periodic pairs: the two sides of a periodic pair are built as exact images of each other
    std::vector<std::array<int, 3>> perCol, perNode; // column pairs (ca, cb, map) / non-BL node pairs (a, b, map)
    V3 perVec(int m, V3 v, bool inv = false) const
    {
        const auto& M = P.perMaps[size_t(m)].R;
        if (!inv) return V3{M[0][0] * v.x + M[0][1] * v.y + M[0][2] * v.z, M[1][0] * v.x + M[1][1] * v.y + M[1][2] * v.z,
                            M[2][0] * v.x + M[2][1] * v.y + M[2][2] * v.z};
        return V3{M[0][0] * v.x + M[1][0] * v.y + M[2][0] * v.z, M[0][1] * v.x + M[1][1] * v.y + M[2][1] * v.z,
                  M[0][2] * v.x + M[1][2] * v.y + M[2][2] * v.z};
    }
    V3 perPt(int m, V3 p) const { return perVec(m, p) + P.perMaps[size_t(m)].t; }
    V3 perPtInv(int m, V3 p) const { return perVec(m, p - P.perMaps[size_t(m)].t, true); }
    void setupPeriodic(Result& R)
    {
        perCol.clear(), perNode.clear();
        if (P.perPairs.empty()) return;
        const int nN = int(S.x.size());
        std::vector<char> seen(size_t(nN), 0);
        double worst = 0;
        for (const auto& pr : P.perPairs)
        {
            const int a = pr[0], b = pr[1], m = pr[2];
            if (a < 0 || b < 0 || a >= nN || b >= nN || m < 0 || m >= int(P.perMaps.size()))
                throw std::runtime_error("layers: invalid periodic node pair");
            if (a == b || seen[size_t(a)] || seen[size_t(b)]) continue; // node on the axis / already paired by another map
            seen[size_t(a)] = seen[size_t(b)] = 1;
            worst = std::max(worst, norm(perPt(m, S.x[size_t(a)]) - S.x[size_t(b)]));
            const int ca = R.colOf[size_t(a)], cb = R.colOf[size_t(b)];
            if ((ca >= 0) != (cb >= 0))
            {
                const V3 x = S.x[size_t(ca >= 0 ? a : b)];
                char buf[300];
                std::snprintf(buf, sizeof buf, "layers: periodic node pair with layers on one side only (node at %.6g %.6g %.6g): the walls "
                              "selected for layers must be periodic images of each other", x.x, x.y, x.z);
                throw std::runtime_error(buf);
            }
            if (ca >= 0) perCol.push_back({ca, cb, m});
            else perNode.push_back({a, b, m});
        }
        char buf[260];
        std::snprintf(buf, sizeof buf, "periodic: %zu column pairs and %zu non-BL node pairs kept as exact images (largest wall node "
                      "mismatch %.3g)", perCol.size(), perNode.size(), worst);
        R.log.push_back(buf);
    }
    static constexpr unsigned kTermBits = R_NoDirection | R_SharpEdge | R_JunctionCorner | R_JunctionTangent | R_Pinch | R_PointContact;
    // requested profile: both columns take the thinner request
    void syncProfile(Result& R)
    {
        for (const auto& pr : perCol)
        {
            Column &A = R.col[size_t(pr[0])], &B = R.col[size_t(pr[1])];
            const bool aThin = A.totalReq() <= B.totalReq();
            const Column& t = aThin ? A : B;
            Column& o = aThin ? B : A;
            o.hReq = t.hReq, o.h = t.h, o.n = t.n, o.LbUsed = t.LbUsed, o.Tsmooth = t.Tsmooth;
        }
    }
    // marching direction: the mean of the two (mapped onto side A), a termination on one side ends both
    void syncDirections(Result& R, const std::vector<std::vector<V3>>& fan)
    {
        for (const auto& pr : perCol)
        {
            const int ca = pr[0], cb = pr[1], m = pr[2];
            Column &A = R.col[size_t(ca)], &B = R.col[size_t(cb)];
            const unsigned tb = (A.reasons | B.reasons) & kTermBits;
            A.reasons |= tb, B.reasons |= tb;
            if (A.n == 0 || B.n == 0)
            {
                const unsigned why = tb ? tb : R_NoDirection;
                if (A.n > 0) terminate(A, why);
                if (B.n > 0) terminate(B, why);
                continue;
            }
            bool ok;
            const V3 d = blm::normalized(A.dir + perVec(m, B.dir, true), ok, 1e-9);
            if (ok) A.dir = d, B.dir = perVec(m, d);
            else B.dir = perVec(m, A.dir);
            A.q = blm::compatibility(fan[size_t(ca)], A.dir), B.q = blm::compatibility(fan[size_t(cb)], B.dir);
            A.pathFactor = B.pathFactor = std::max(A.pathFactor, B.pathFactor);
            A.corrected = B.corrected = A.corrected || B.corrected;
            if (std::min(A.q, B.q) <= 0) terminate(A, R_NoDirection), terminate(B, R_NoDirection);
        }
    }
    void syncExtra(std::vector<double>& extra) const
    {
        for (const auto& pr : perCol)
        {
            const double v = std::min(extra[size_t(pr[0])], extra[size_t(pr[1])]);
            extra[size_t(pr[0])] = extra[size_t(pr[1])] = v;
        }
    }
    // after a fit: pairs that came out different limit both to the thinner total (true: fit again)
    bool syncFitLimits(const Result& R, std::vector<double>& extra) const
    {
        bool again = false;
        for (const auto& pr : perCol)
        {
            const Column &A = R.col[size_t(pr[0])], &B = R.col[size_t(pr[1])];
            const double ta = A.total(), tb = B.total();
            if (A.n == B.n && std::abs(ta - tb) <= 1e-12 * std::max(ta, tb)) continue;
            const double v = std::min({ta, tb, extra[size_t(pr[0])], extra[size_t(pr[1])]});
            if (v < extra[size_t(pr[0])] || v < extra[size_t(pr[1])]) again = true;
            extra[size_t(pr[0])] = extra[size_t(pr[1])] = v;
        }
        return again;
    }
    void copyFit(Result& R)
    {
        for (const auto& pr : perCol)
        {
            Column &A = R.col[size_t(pr[0])], &B = R.col[size_t(pr[1])];
            const bool aThin = A.total() <= B.total();
            const Column& t = aThin ? A : B;
            Column& o = aThin ? B : A;
            o.h = t.h, o.n = t.n, o.allowed = t.allowed;
            A.reasons |= B.reasons & ~kTermBits, B.reasons |= A.reasons & ~kTermBits;
        }
    }
    void syncPositions(Result& R)
    {
        for (const auto& pr : perCol)
        {
            Column &A = R.col[size_t(pr[0])], &B = R.col[size_t(pr[1])];
            for (size_t k = 1; k < A.pos.size() && k < B.pos.size(); ++k)
            {
                // (v35) a level above the last layer of both columns repeats the level below it exactly.  Averaging it with
                // the image left a round-off step (~1e-14) between the levels of an ended column: prismOk then saw a column
                // edge of non-zero length and arbitrary direction, an 'invalid prism' no thinning could remove (BL fail
                // after 12 rounds, aerojet_kaba_bl).  PM_BL_PER_ENDSYNC=0: the v34 averaging.
                if (perEndExact_ && int(k) > A.n && int(k) > B.n)
                {
                    A.pos[k] = A.pos[k - 1], B.pos[k] = B.pos[k - 1];
                    continue;
                }
                const V3 pa = 0.5 * (A.pos[k] + perPtInv(pr[2], B.pos[k]));
                A.pos[k] = pa, B.pos[k] = perPt(pr[2], pa);
            }
        }
    }
    void syncCore(Result& R)
    {
        for (const auto& pr : perNode)
        {
            const size_t a = size_t(pr[0]), b = size_t(pr[1]);
            const V3 &ca = R.core[a], &cb = R.core[b];
            if (ca.x == S.x[a].x && ca.y == S.x[a].y && ca.z == S.x[a].z && cb.x == S.x[b].x && cb.y == S.x[b].y && cb.z == S.x[b].z) continue;
            const V3 pa = 0.5 * (ca + perPtInv(pr[2], cb));
            R.core[a] = pa, R.core[b] = perPt(pr[2], pa);
        }
        for (const auto& pr : perCol)
            for (int k = 0; k < 2; ++k)
            {
                const Column& c = R.col[size_t(pr[size_t(k)])];
                R.core[size_t(c.node)] = c.pos[size_t(P.N)];
            }
    }

    void terminate(Column& c, unsigned reason)
    {
        c.n = 0, c.allowed = 0, c.reasons |= reason;
        std::fill(c.h.begin(), c.h.end(), 0.0);
    }

    // layerThicknessSmooth: Lipschitz envelope(s) of the requested totals over the wall graph (serial, ordered sets:
    // deterministic).  The profile of a column keeps its shape (growth); all heights are scaled by T_new / T_old.
    void smoothThickness(Result& R)
    {
        const int nC = int(R.col.size());
        const double s = P.thickSmoothSlope;
        std::vector<double> T0(nC), T(nC);
        for (int i = 0; i < nC; ++i) T0[i] = T[i] = R.col[i].totalReq();
        auto dist = [&](int a, int b) { return norm(S.x[R.col[a].node] - S.x[R.col[b].node]); };
        if (P.thickSmoothUp > 1)
        {
            // upper envelope: T_i >= T_j - s d_ij (thick regions reach into thin ones), at most up x the own request
            std::set<std::pair<double, int>> open; // ordered by -T
            for (int i = 0; i < nC; ++i) open.insert({-T[i], i});
            while (!open.empty())
            {
                const auto [mv, i] = *open.begin();
                open.erase(open.begin());
                if (-mv < T[i]) continue;
                for (int j : blNbr[i])
                {
                    const double v = std::min(T[i] - s * dist(i, j), P.thickSmoothUp * T0[j]);
                    if (v > T[j] * (1 + 1e-12)) open.erase({-T[j], j}), T[j] = v, open.insert({-v, j});
                }
            }
        }
        // lower envelope: T_i <= T_j + s d_ij
        std::set<std::pair<double, int>> open;
        for (int i = 0; i < nC; ++i) open.insert({T[i], i});
        while (!open.empty())
        {
            const auto [v0, i] = *open.begin();
            open.erase(open.begin());
            if (v0 > T[i]) continue;
            for (int j : blNbr[i])
            {
                const double v = T[i] + s * dist(i, j);
                if (v < T[j] * (1 - 1e-12)) open.erase({T[j], j}), T[j] = v, open.insert({v, j});
            }
        }
        for (int i = 0; i < nC; ++i)
        {
            Column& c = R.col[i];
            c.Tsmooth = T0[i];
            if (std::abs(T[i] - T0[i]) <= 1e-12 * T0[i]) continue;
            (T[i] < T0[i] ? R.nThickLowered : R.nThickRaised)++;
            if (P.constant) c.hReq = constFit(c.hReq, T[i]).h; // h_1 and N stay, the growth follows the total
            else
            {
                const double f = T[i] / T0[i];
                for (double& h : c.hReq) h *= f;
            }
            c.h = c.hReq;
        }
        char buf[200];
        std::snprintf(buf, sizeof buf, "thickness smoothing: slope %g, raise factor %g -> %ld columns lowered, %ld raised", s, P.thickSmoothUp,
                      R.nThickLowered, R.nThickRaised);
        R.log.push_back(buf);
    }

    // layerNarrowEdges: common direction of sharp-edge columns that see a further normal group within rho along the
    // wall.  Reads the candidates of all columns (groupDirs, fan), writes only dir / q / joint of the column itself
    // (decisions from the state before this step: order independent).
    void narrowEdges(Result& R, const std::vector<std::vector<V3>>& fan, const std::vector<std::vector<V3>>& groupDirs, double theta,
                     double cosTerm)
    {
        const int nC = int(R.col.size());
        const double cT = std::cos(theta);
        std::vector<V3> nd(nC);
        std::vector<char> take(nC, 0), rej(nC, 0);
#pragma omp parallel for num_threads(parThreads(P.threads, nC, 2000)) schedule(dynamic, 256)
        for (int ci = 0; ci < nC; ++ci)
        {
            const Column& c = R.col[ci];
            if (c.n == 0 || c.junction > 0 || c.cand.nGroups < 2 || groupDirs[ci].size() < 2) continue;
            const double rho = P.narrowEdgeFactor * std::max(c.LbUsed, c.totalReq());
            const V3 o = S.x[c.node];
            // breadth-first walk over the BL neighbours inside the ball of radius rho (sorted lists: fixed order)
            std::vector<int> q{ci};
            std::set<int> seen{ci};
            std::vector<V3> cl, clSum;
            auto addN = [&](V3 g) {
                for (size_t k = 0; k < cl.size(); ++k)
                    if (dot(cl[k], g) >= cT) { clSum[k] = clSum[k] + g; return; }
                cl.push_back(g), clSum.push_back(g);
            };
            for (auto& g : groupDirs[ci]) addN(g); // own groups first
            const size_t own = cl.size();
            for (size_t h = 0; h < q.size(); ++h)
            {
                const int k = q[h];
                if (k != ci)
                    for (auto& g : groupDirs[k]) addN(g);
                for (int j : blNbr[k])
                    if (!seen.count(j) && norm(S.x[R.col[j].node] - o) <= rho) seen.insert(j), q.push_back(j);
            }
            if (cl.size() <= own) continue;
            V3 sum;
            bool ok;
            for (auto& v : clSum) sum = sum + blm::normalized(v, ok, 1e-12);
            const V3 d = blm::normalized(sum, ok, 1e-9);
            double worst = 1;
            for (auto& v : clSum) worst = std::min(worst, dot(blm::normalized(v, ok, 1e-12), d));
            const double qd = ok ? blm::compatibility(fan[ci], d) : -1;
            // every wall seen must face the common direction, and the column's own faces must stay well inside the
            // termination limit (no knife edges, no opposing walls)
            if (!ok || worst < 0.26 || qd < std::max(cosTerm, 0.5)) { rej[ci] = 1; continue; }
            nd[ci] = d, take[ci] = 1;
        }
        for (int ci = 0; ci < nC; ++ci)
        {
            R.nJointRejected += rej[ci];
            if (!take[ci]) continue;
            Column& c = R.col[ci];
            c.dir = nd[ci], c.q = blm::compatibility(fan[ci], nd[ci]), c.joint = true;
            R.nJoint++;
        }
        char buf[200];
        std::snprintf(buf, sizeof buf, "narrow edges: rho = %g x max(L_b, T) -> %ld edge columns take the common direction, %ld rejected",
                      P.narrowEdgeFactor, R.nJoint, R.nJointRejected);
        R.log.push_back(buf);
    }

    // allowed total of every column from [18] (gap), the validity rounds and the ramp; then the column fit
    void fitAll(Result& R, const std::vector<double>& extra)
    {
        const int nC = int(R.col.size());
        std::vector<double> allowed(nC, 1e300);
        std::vector<unsigned> cause(nC, 0);
        auto limit = [&](int ci, double a, unsigned why) {
            if (a < allowed[ci]) allowed[ci] = std::max(0.0, a), cause[ci] |= why;
        };
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            if (P.constant)
            {
                if (c.reasons & constEnd()) limit(ci, 0, 0);
                else if (c.reasons & R_SharpEdge) limit(ci, P.N * c.hReq[0], 0); // smallest stack: N layers of h_1
            }
            else if (c.reasons & (R_NoDirection | R_SharpEdge | R_JunctionCorner | R_JunctionTangent | R_Pinch | R_PointContact)) limit(ci, 0, 0);
            if (extra[ci] < 1e300) limit(ci, extra[ci], 0);
        }
        // layerConstant: the clearance of [18] never takes more than half of the gap (a column always keeps room)
        auto clr = [&](const Column& c) { return P.constant ? std::min(c.c, 0.5 * c.D) : c.c; };
        // [18]: T_self = requested total of the column (path length), T_opposite = largest requested total over
        // the nodes of the selected opposite face (0 for a face without layers)
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            if (c.oppTri < 0 || allowed[ci] <= 0) continue;
            c.Tself = c.totalReq() * c.pathFactor;
            c.Topp = 0;
            const unsigned ended = P.constant ? constEnd() : (R_NoDirection | R_SharpEdge | R_JunctionCorner | R_JunctionTangent | R_PointContact);
            for (int nd : c.oppNodeList)
            {
                const int j = R.colOf[nd];
                if (j >= 0 && !(R.col[j].reasons & ended))
                    c.Topp = std::max(c.Topp, R.col[j].totalReq() * R.col[j].pathFactor);
            }
            const blm::Gap g = blm::gapCompression(c.D, clr(c), c.Tself, c.Topp);
            c.gap = g.branch, c.s = g.s;
            if (g.branch == blm::GapBranch::Compress) limit(ci, g.s * c.Tself / c.pathFactor, R_Gap);
            else if (g.branch == blm::GapBranch::NoRoom) limit(ci, 0, R_GapNoRoom);
            else if (g.branch == blm::GapBranch::Invalid) limit(ci, 0, R_GapNoRoom);
        }
        // two fit / verify passes: after the fit (floor, first-height protection) the two sides may exceed the gap again
        for (int pass = 0; pass < 3; ++pass)
        {
            rampAndFit(R, allowed, cause);
            // regular pinch-out: a column most of whose neighbours are terminated is terminated too (a wall polygon
            // whose corners are alternately pinched and not pinched would give a cell made of separate lobes).
            // layerConstant: never (only columns without any direction end; their neighbours keep N layers)
            if (!P.constant)
            {
                bool changed = false;
                for (int sweep = 0; sweep < 3; ++sweep)
                {
                    std::vector<int> add;
                    for (int ci = 0; ci < nC; ++ci)
                    {
                        if (R.col[ci].n == 0 || blNbr[ci].empty()) continue;
                        int nt = 0;
                        for (int j : blNbr[ci]) nt += R.col[j].n == 0;
                        if (2 * nt > int(blNbr[ci].size())) add.push_back(ci);
                    }
                    if (add.empty()) break;
                    for (int ci : add) limit(ci, 0, R_Pinch), R.col[ci].reasons |= R_Pinch;
                    changed = true;
                    rampAndFit(R, allowed, cause);
                }
                (void)changed;
            }
            bool again = false;
            for (int ci = 0; ci < nC; ++ci)
            {
                Column& c = R.col[ci];
                if (c.oppTri < 0 || c.n == 0) continue;
                double topp = 0;
                for (int nd : c.oppNodeList)
                {
                    const int j = R.colOf[nd];
                    if (j >= 0) topp = std::max(topp, R.col[j].total() * R.col[j].pathFactor);
                }
                const double self = c.total() * c.pathFactor, avail = c.D - clr(c);
                if (self + topp > avail * (1 + 1e-9) + 1e-300)
                {
                    // re-fit: this side takes its share of what is available
                    const double share = avail > 0 && self + topp > 0 ? avail * self / (self + topp) : 0.0;
                    if ((c.reasons & R_FirstConflict) && !P.constant) continue; // protected first height: conflict recorded, checked geometrically
                    limit(ci, share / c.pathFactor, R_GapVerify);
                    again = true;
                }
            }
            if (!again) break;
        }
    }

    void rampAndFit(Result& R, std::vector<double>& allowed, std::vector<unsigned>& cause)
    {
        const int nC = int(R.col.size());
        // ramp: next to a restricted column the total thickness may grow by rampSlope per unit wall distance
        // (with perFaceSize all columns are sources, which blends the per-face thicknesses)
        std::vector<double> tot(nC);
        std::set<std::pair<double, int>> open;
        const double rampS = P.thickSmoothSlope > 0 ? std::min(P.rampSlope, P.thickSmoothSlope) : P.rampSlope;
        for (int ci = 0; ci < nC; ++ci)
        {
            tot[ci] = std::min(R.col[ci].totalReq(), allowed[ci]);
            if (allowed[ci] < R.col[ci].totalReq() || P.perFaceSize) open.insert({tot[ci], ci});
        }
        while (!open.empty())
        {
            const auto [tv, ci] = *open.begin();
            open.erase(open.begin());
            if (tv > tot[ci]) continue;
            for (int j : blNbr[ci])
            {
                const double lim = tv + rampS * norm(S.x[R.col[j].node] - S.x[R.col[ci].node]);
                if (lim < tot[j] * (1 - 1e-12))
                {
                    tot[j] = lim;
                    if (lim < allowed[j]) allowed[j] = lim, cause[j] |= R_Ramp;
                    open.insert({lim, j});
                }
            }
        }
        // (v35) layerConstant stair region: the columns where N x h_1 does not fit that are connected, through such columns,
        // to an ended sharp-edge column (the closing gap of a sharp concave edge).  A narrow gap without a sharp edge is
        // not in it: there the N layers are compressed as before.
        std::vector<char>& stair = stairMark_;
        stair.clear();
        if (P.constant && P.constDrop)
        {
            std::vector<int> stack;
            for (int ci = 0; ci < nC; ++ci)
                if ((R.col[ci].reasons & R_SharpEdge) && !(R.col[ci].reasons & kConstEnd))
                {
                    if (stair.empty()) stair.assign(size_t(nC), 0);
                    stair[size_t(ci)] = 1, stack.push_back(ci);
                }
            while (!stack.empty())
            {
                const int ci = stack.back();
                stack.pop_back();
                for (int j : blNbr[ci])
                    if (!stair[size_t(j)] && !(R.col[j].reasons & kConstEnd) && P.N * R.col[j].hReq[0] >= allowed[j])
                        stair[size_t(j)] = 1, stack.push_back(j);
            }
        }
        for (int ci = 0; ci < nC; ++ci)
        {
            Column& c = R.col[ci];
            c.allowed = allowed[ci];
            if (P.constant)
            {
                // layerConstant: N layers, h_1 kept, the growth lowered; never fewer layers
                c.reasons |= allowed[ci] < c.totalReq() ? cause[ci] : 0u;
                if ((c.reasons & constEnd()) || !(allowed[ci] > 0))
                {
                    std::fill(c.h.begin(), c.h.end(), 0.0), c.n = 0;
                    continue;
                }
                const ConstFit f = constFit(c.hReq, allowed[ci]);
                if (f.compressed && !stair.empty() && stair[size_t(ci)])
                {
                    // stair: h_1 kept, as many layers of h_1 as fit (fewer than N); none fits: the column ends
                    const double h1 = c.hReq[0];
                    const int n = std::max(0, std::min(P.N - 1, int(std::floor(allowed[ci] / h1 + 1e-9))));
                    for (int i = 0; i < P.N; ++i) c.h[i] = i < n ? h1 : 0.0;
                    c.n = n;
                    continue;
                }
                c.h = f.h, c.n = P.N;
                if (f.compressed) c.reasons |= R_FirstConflict;
                continue;
            }
            if (allowed[ci] >= c.totalReq())
            {
                if (!(c.reasons & (R_NoDirection | R_SharpEdge | R_JunctionCorner | R_JunctionTangent | R_PointContact))) c.h = c.hReq, c.n = P.N;
                continue;
            }
            // the height floor belongs to the gap compression of [18]; a ramp towards a thinner neighbour is a plain
            // proportional compression (no floor), otherwise a termination would spread along the wall
            const bool gapLimited = (cause[ci] & (R_Gap | R_GapNoRoom | R_GapVerify)) != 0;
            auto fit = blm::fitColumn(
                c.hReq, allowed[ci],
                [&](int i) { return !gapLimited ? 0.0 : P.heightFloor >= 0 ? P.heightFloor : P.heightFloorRel * c.hReq[i]; }, P.keepFirstHeight);
            if (fit.terminated && !P.stairTermination && !fit.firstConflict && P.keepFirstHeight != 2)
            {
                std::fill(fit.h.begin(), fit.h.end(), 0.0);
                fit.n = 0;
            }
            c.h = fit.h, c.n = fit.n;
            c.reasons |= cause[ci];
            if (fit.floorActive || (fit.terminated && gapLimited && allowed[ci] > 0)) c.reasons |= R_Floor;
            if (fit.firstKept) c.reasons |= R_FirstKept;
            if (fit.firstConflict) c.reasons |= R_FirstKept | R_FirstConflict;
        }
        if (!stair.empty())
        {
            // stair: neighbouring columns differ by at most one layer (a column next to a lower one drops its upper
            // layers down to that count + 1); only columns around a dropped column are touched
            std::set<std::pair<int, int>> low;
            for (int ci = 0; ci < nC; ++ci)
                if (stair[size_t(ci)] && R.col[ci].n < P.N) low.insert({R.col[ci].n, ci});
            long nCap = 0;
            while (!low.empty())
            {
                const auto [nv, ci] = *low.begin();
                low.erase(low.begin());
                if (nv > R.col[ci].n) continue;
                for (int j : blNbr[ci])
                {
                    Column& o = R.col[j];
                    if (o.n <= nv + 1 || (o.reasons & kConstEnd)) continue;
                    for (int i = nv + 1; i < P.N; ++i) o.h[i] = 0.0;
                    o.n = nv + 1, ++nCap;
                    low.insert({o.n, j});
                }
            }
            if (nCap && std::getenv("PM_BL_CONST_DROP_DIAG")) std::fprintf(stderr, "[BLDROP] step cap lowered %ld columns\n", nCap);
        }
    }

    // [11.3] x_(i+1) = x_i + d_i n_i; junction columns are projected onto the boundary they slide on after every step
    void march(Result& R)
    {
        for (auto& c : R.col)
        {
            c.pos.assign(P.N + 1, S.x[c.node]);
            for (int k = 1; k <= P.N; ++k)
            {
                V3 p = c.pos[k - 1];
                if (k <= c.n)
                {
                    p = p + (c.h[k - 1] * c.pathFactor) * c.dir;
                    if (c.junction > 0) slideProject(c, p);
                }
                c.pos[k] = p;
            }
        }
    }
    void slideProject(const Column& c, V3& p) const
    {
        if (!cad_) return;
        const int nS = c.slideFaces[1].empty() ? 1 : 2;
        for (int it = 0; it < (nS == 2 ? 4 : 1); ++it)
            for (int k = 0; k < nS; ++k)
            {
                V3 best = p;
                double bd = 1e300;
                for (int f : c.slideFaces[k])
                {
                    V3 q = p;
                    if (cad_(2, f, q) && norm(q - p) < bd) bd = norm(q - p), best = q;
                }
                if (bd < 1e300) p = best;
            }
    }

    // prism corner test: at every corner with a non-collapsed column edge the triple product (base x base . column)
    // must be positive, on the lower and on the upper level
    static bool prismOk(const V3 lo[3], const V3 up[3], double& worst)
    {
        // triangles are counter-clockwise seen from outside the fluid: cross(b-a, c-a) points out, columns point in
        bool ok = true;
        worst = 1e300;
        const V3 nl = cross(lo[1] - lo[0], lo[2] - lo[0]), nu = cross(up[1] - up[0], up[2] - up[0]);
        for (int i = 0; i < 3; ++i)
        {
            const V3 e = up[i] - lo[i];
            const double le = norm(e);
            if (!(le > 0)) continue;
            const V3 a = cross(lo[(i + 1) % 3] - lo[i], lo[(i + 2) % 3] - lo[i]), b = cross(up[(i + 1) % 3] - up[i], up[(i + 2) % 3] - up[i]);
            const double va = -dot(a, e) / (norm(a) * le + 1e-300), vb = -dot(b, e) / (norm(b) * le + 1e-300);
            worst = std::min({worst, va, vb});
            if (!(va > 0.02) || !(vb > 0.02)) ok = false;
        }
        // the upper triangle must not be flipped against the lower one
        if (norm(nu) > 0 && norm(nl) > 0 && dot(nu, nl) <= 0) ok = false;
        return ok;
    }
    long checkPrisms(Result& R, std::vector<char>& bad, unsigned, unsigned& why) const
    {
        long nBad = 0;
        const int nT = int(S.tri.size());
        std::vector<char> fail(nT, 0); // per-triangle test in parallel (read only), the marking below in the serial order
#pragma omp parallel for num_threads(parThreads(P.threads, nT, 5000)) schedule(static, 1024)
        for (int t = 0; t < nT; ++t)
        {
            if (!S.triBL[t]) continue;
            const int ci[3] = {R.colOf[S.tri[t][0]], R.colOf[S.tri[t][1]], R.colOf[S.tri[t][2]]};
            for (int k = 1; k <= P.N; ++k)
            {
                if (R.col[ci[0]].n < k && R.col[ci[1]].n < k && R.col[ci[2]].n < k) break;
                const V3 lo[3] = {R.col[ci[0]].pos[k - 1], R.col[ci[1]].pos[k - 1], R.col[ci[2]].pos[k - 1]};
                const V3 up[3] = {R.col[ci[0]].pos[k], R.col[ci[1]].pos[k], R.col[ci[2]].pos[k]};
                double w;
                if (!prismOk(lo, up, w)) { fail[t] = 1; break; }
            }
        }
        for (int t = 0; t < nT; ++t)
        {
            if (!fail[t]) continue;
            const int ci[3] = {R.colOf[S.tri[t][0]], R.colOf[S.tri[t][1]], R.colOf[S.tri[t][2]]};
            ++nBad, why |= R_InvalidPrism;
            for (int i = 0; i < 3; ++i)
                if (R.col[ci[i]].n > 0 && !bad[ci[i]]) bad[ci[i]] = 1;
            if (std::getenv("PM_BL_PRISM_DIAG"))
            {
                std::fprintf(stderr, "[BLPRISM] round %d tri %d patch-face %d:", R.rounds, t, S.triFace.empty() ? -1 : S.triFace[t]);
                for (int i = 0; i < 3; ++i)
                {
                    const Column& c = R.col[ci[i]];
                    std::fprintf(stderr, " | node %d n %d tot %.4g req %.4g allowed %.4g q %.3f junc %d edge %d reasons %s x (%.5g %.5g %.5g) top (%.5g %.5g %.5g)", c.node, c.n,
                                 c.total(), c.totalReq(), c.allowed, c.q, c.junction, c.edgeKind, reasonText(c.reasons).c_str(), c.pos[0].x, c.pos[0].y, c.pos[0].z,
                                 c.pos[size_t(P.N)].x, c.pos[size_t(P.N)].y, c.pos[size_t(P.N)].z);
                }
                for (int k = 1; k <= P.N; ++k)
                {
                    const V3 lo[3] = {R.col[ci[0]].pos[k - 1], R.col[ci[1]].pos[k - 1], R.col[ci[2]].pos[k - 1]};
                    const V3 up[3] = {R.col[ci[0]].pos[k], R.col[ci[1]].pos[k], R.col[ci[2]].pos[k]};
                    double w;
                    const bool ok = prismOk(lo, up, w);
                    const V3 nl = cross(lo[1] - lo[0], lo[2] - lo[0]), nu = cross(up[1] - up[0], up[2] - up[0]);
                    std::fprintf(stderr, " || k %d ok %d worst %.4g flip %.4g", k, int(ok), w, dot(nu, nl) / (norm(nu) * norm(nl) + 1e-300));
                    for (int i = 0; i < 3; ++i) std::fprintf(stderr, " up%d (%.6g %.6g %.6g)", i, up[i].x, up[i].y, up[i].z);
                }
                std::fprintf(stderr, "\n");
            }
        }
        return nBad;
    }

    // ---- prediction of the polygonal layer cells.  The final mesh stacks polygonal prisms under the dual polygons of
    //      the surface triangulation (one polygon per node and per sector between feature edges; corners: triangle
    //      centres, middles of feature edges, the node itself).  Their geometry is known now, before any tet: every
    //      cell is checked for positive volume, correctly oriented face pyramids and the non-orthogonality /
    //      skewness limits against its neighbours in the layers.  Failing cells thin their columns.
    struct Poly
    {
        V3 C, S; // centre, area vector
    };
    static Poly polyGeom(const std::vector<V3>& p)
    {
        Poly g;
        V3 a;
        for (auto& v : p) a = a + v;
        a = (1.0 / double(p.size())) * a;
        double sw = 0;
        V3 cw;
        for (size_t i = 0; i < p.size(); ++i)
        {
            const V3 n = 0.5 * cross(p[i] - a, p[(i + 1) % p.size()] - a);
            g.S = g.S + n;
        }
        const double sm = norm(g.S);
        for (size_t i = 0; i < p.size(); ++i)
        {
            const V3 n = 0.5 * cross(p[i] - a, p[(i + 1) % p.size()] - a);
            const double w = sm > 0 ? dot(n, g.S) / sm : 0;
            sw += w, cw = cw + (w / 3.0) * (p[i] + p[(i + 1) % p.size()] + a);
        }
        g.C = sw > 0 ? (1.0 / sw) * cw : a;
        return g;
    }
    // Ordered fan of a node and its sectors.  ring: incident triangles (indices into the node's list) counter-clockwise
    // seen from outside; triangle ring[i] is (v, tin, tout); feat[i]: the edge (v, tout[ring[i]]) between ring[i] and
    // ring[i+1] separates two sectors - a feature edge (patch border, dihedral angle above featureAngle or, v33.2, an
    // edge of Params::featureEdges: the mesher's CAD face border decision) or the
    // split of a sector that wraps around a sharp solid edge (fan angle above splitAngle; split near its bisector).
    // splits (optional): receives the far nodes of the split edges.
    bool nodeRing(int v, const std::vector<V3>& nOut, double cosFeat, std::vector<int>& tin, std::vector<int>& tout, std::vector<int>& ring,
                  std::vector<char>& feat, int& nFeat, std::vector<int>* splits = nullptr) const
    {
        const int deg = ntStart[v + 1] - ntStart[v];
        tin.assign(deg, -1), tout.assign(deg, -1);
        for (int i = 0; i < deg; ++i)
        {
            const auto& q = S.tri[ntList[ntStart[v] + i]];
            const int iv = q[0] == v ? 0 : q[1] == v ? 1 : 2;
            tin[i] = q[(iv + 1) % 3], tout[i] = q[(iv + 2) % 3];
        }
        ring.assign(1, 0);
        std::vector<char> used(deg, 0);
        used[0] = 1;
        for (int step = 1; step < deg; ++step)
        {
            int nx = -1;
            for (int i = 0; i < deg && nx < 0; ++i)
                if (!used[i] && tin[i] == tout[ring.back()]) nx = i;
            if (nx < 0) break;
            used[nx] = 1, ring.push_back(nx);
        }
        if (int(ring.size()) != deg || tin[ring[0]] != tout[ring.back()]) return false;
        feat.assign(deg, 0);
        nFeat = 0;
        for (int i = 0; i < deg; ++i)
        {
            const int t0 = ntList[ntStart[v] + ring[i]], t1 = ntList[ntStart[v] + ring[(i + 1) % deg]];
            feat[i] = S.triPatch[t0] != S.triPatch[t1] || dot(nOut[t0], nOut[t1]) < cosFeat;
            if (!feat[i] && P.featureEdges) // (v33.2) the mesher's decision (CAD face borders): the same edges as the dual
            {
                const int w = tout[ring[i]];
                const uint64_t k = v < w ? (uint64_t(uint32_t(v)) << 32) | uint32_t(w) : (uint64_t(uint32_t(w)) << 32) | uint32_t(v);
                feat[i] = std::binary_search(P.featureEdges->begin(), P.featureEdges->end(), k);
            }
            nFeat += feat[i];
        }
        if (nFeat >= 1)
        {
            std::vector<double> ang(deg);
            for (int i = 0; i < deg; ++i)
            {
                const V3 a = S.x[tin[ring[i]]] - S.x[v], b = S.x[tout[ring[i]]] - S.x[v];
                ang[i] = std::acos(std::max(-1.0, std::min(1.0, dot(a, b) / (norm(a) * norm(b) + 1e-300)))) * 180.0 / 3.14159265358979323846;
            }
            std::vector<int> fpos;
            for (int i = 0; i < deg; ++i)
                if (feat[i]) fpos.push_back(i);
            for (size_t j = 0; j < fpos.size(); ++j)
            {
                const int first = (fpos[j] + 1) % deg, last = fpos[(j + 1) % fpos.size()];
                const int count = ((last - first + deg) % deg) + 1;
                if (count < 2 || !S.triBL[ntList[ntStart[v] + ring[first]]]) continue;
                double tot = 0;
                for (int i = 0; i < count; ++i) tot += ang[(first + i) % deg];
                if (tot <= P.splitAngleDeg) continue;
                double cum = 0, bestD = 1e300;
                int best = -1;
                for (int i = 0; i + 1 < count; ++i)
                {
                    cum += ang[(first + i) % deg];
                    if (std::abs(cum - tot / 2) < bestD) bestD = std::abs(cum - tot / 2), best = (first + i) % deg;
                }
                if (best >= 0)
                {
                    feat[best] = 1, ++nFeat;
                    if (splits) splits->push_back(tout[ring[best]]);
                }
            }
        }
        return true;
    }

public:
    // Wall edges (node pairs) along which a wall polygon that wraps around a sharp solid edge is split: the mesher's
    // dual treats them as feature edges, so that the layer cells there are two convex stacks instead of one L-shaped one.
    std::vector<std::pair<int, int>> sectorSplits()
    {
        if (ntStart.empty()) buildNodeTris();
        std::vector<V3> nOut(S.tri.size());
        for (size_t t = 0; t < S.tri.size(); ++t) nOut[t] = -1.0 * S.inward(int(t));
        const double cosFeat = std::cos(rad(P.featureAngleDeg));
        std::vector<char> isBL(S.x.size(), 0);
        for (size_t t = 0; t < S.tri.size(); ++t)
            if (S.triBL[t])
                for (int v : S.tri[t]) isBL[v] = 1;
        std::vector<std::pair<int, int>> out;
        std::vector<int> tin, tout, ring, sp;
        std::vector<char> feat;
        for (int v = 0; v < int(S.x.size()); ++v)
        {
            if (!isBL[v]) continue;
            int nFeat = 0;
            sp.clear();
            if (!nodeRing(v, nOut, cosFeat, tin, tout, ring, feat, nFeat, &sp)) continue;
            for (int w : sp) out.push_back({std::min(v, w), std::max(v, w)});
        }
        std::sort(out.begin(), out.end());
        out.erase(std::unique(out.begin(), out.end()), out.end());
        return out;
    }

private:
    void buildNodeTris()
    {
        const int nN = int(S.x.size()), nT = int(S.tri.size());
        ntStart.assign(nN + 1, 0);
        for (auto& t : S.tri)
            for (int v : t) ntStart[v + 1]++;
        for (int i = 0; i < nN; ++i) ntStart[i + 1] += ntStart[i];
        ntList.resize(ntStart[nN]);
        std::vector<int> fill(ntStart.begin(), ntStart.end() - 1);
        for (int t = 0; t < nT; ++t)
            for (int v : S.tri[t]) ntList[fill[v]++] = t;
    }
    long checkCells(Result& R, std::vector<char>& bad)
    {
        const int nN = int(S.x.size()), N = P.N;
        const double cosFeat = std::cos(rad(P.featureAngleDeg));
        struct Ent
        {
            int n[3], k; // nodes, count (1 node, 2 edge middle, 3 triangle centre)
        };
        struct Sector
        {
            int node;
            std::vector<Ent> ent;
            std::vector<int> nbr; // per polygon edge i (ent i -> ent i+1): neighbouring sector (-1: boundary without layers)
            bool closed = true;
        };
        std::vector<Sector> sec;
        std::vector<int> secOf(ntList.size(), -1); // per (node, incident triangle) slot
        auto slot = [&](int v, int t) {
            for (int i = ntStart[v]; i < ntStart[v + 1]; ++i)
                if (ntList[i] == t) return i;
            return -1;
        };
        std::vector<V3> nOut(S.tri.size());
        for (size_t t = 0; t < S.tri.size(); ++t) nOut[t] = -1.0 * S.inward(int(t));
        struct Pending { int sector, edge, node, tri; };
        std::vector<Pending> pend;
        for (int v = 0; v < nN; ++v)
        {
            if (R.colOf[v] < 0) continue;
            const int deg = ntStart[v + 1] - ntStart[v];
            std::vector<int> tin, tout, ring;
            std::vector<char> feat;
            int nFeat = 0;
            if (!nodeRing(v, nOut, cosFeat, tin, tout, ring, feat, nFeat)) continue; // not a simple fan: not predicted
            auto addSector = [&](int first, int count, bool open, bool withNode) {
                const int t0 = ntList[ntStart[v] + ring[first % deg]];
                if (!S.triBL[t0]) return;
                Sector sc;
                sc.node = v, sc.closed = !open;
                const int id = int(sec.size());
                // entity list in ring order; neighbours per polygon edge
                if (withNode) sc.ent.push_back({{v, -1, -1}, 1});
                if (open) sc.ent.push_back({{v, tin[ring[first % deg]], -1}, 2});
                for (int i = 0; i < count; ++i)
                {
                    const int r = ring[(first + i) % deg], t = ntList[ntStart[v] + r];
                    sc.ent.push_back({{S.tri[t][0], S.tri[t][1], S.tri[t][2]}, 3});
                    secOf[ntStart[v] + r] = id;
                }
                if (open && (withNode || count > 0)) sc.ent.push_back({{v, tout[ring[(first + count - 1) % deg]], -1}, 2});
                if (open && !withNode && sc.ent.size() >= 2 && sc.ent.front().k == 2 && sc.ent.back().k == 2 &&
                    sc.ent.front().n[1] == sc.ent.back().n[1])
                    sc.ent.pop_back(); // single feature edge at the node: its middle appears once
                sc.nbr.assign(sc.ent.size(), -2);
                sec.push_back(std::move(sc));
                // neighbours are resolved when all sectors exist
                Sector& s2 = sec.back();
                const int ne = int(s2.ent.size());
                for (int e = 0; e < ne; ++e)
                {
                    const Ent &a = s2.ent[e], &b = s2.ent[(e + 1) % ne];
                    if (a.k == 3 && b.k == 3) // across the mesh edge (v, w) shared by the two triangles
                    {
                        int w = -1;
                        for (int x : a.n)
                            for (int y : b.n)
                                if (x == y && x != v) w = x;
                        int ta = -1;
                        for (int i = 0; i < count; ++i)
                        {
                            const int t = ntList[ntStart[v] + ring[(first + i) % deg]];
                            if (S.tri[t][0] == a.n[0] && S.tri[t][1] == a.n[1] && S.tri[t][2] == a.n[2]) ta = t;
                        }
                        pend.push_back({id, e, w, ta});
                    }
                    else if ((a.k == 3 && b.k == 2) || (a.k == 2 && b.k == 3))
                    {
                        const Ent &tr = a.k == 3 ? a : b, &md = a.k == 3 ? b : a;
                        int ta = -1;
                        for (int i = 0; i < count; ++i)
                        {
                            const int t = ntList[ntStart[v] + ring[(first + i) % deg]];
                            if (S.tri[t][0] == tr.n[0] && S.tri[t][1] == tr.n[1] && S.tri[t][2] == tr.n[2]) ta = t;
                        }
                        pend.push_back({id, e, md.n[1], ta});
                    }
                    else if ((a.k == 1 && b.k == 2) || (a.k == 2 && b.k == 1))
                    {
                        // along the feature edge (v, w): the sector of v on the other side of that edge
                        const int w = a.k == 2 ? a.n[1] : b.n[1];
                        int other = -1;
                        for (int i = 0; i < deg; ++i)
                        {
                            const int t = ntList[ntStart[v] + i];
                            const auto& q = S.tri[t];
                            if ((q[0] == w || q[1] == w || q[2] == w) && secOf[ntStart[v] + i] != id) other = t;
                        }
                        pend.push_back({id, e, v, other});
                    }
                    else if (a.k == 2 && b.k == 2) pend.push_back({id, e, -1, -1}); // degenerate sector (no triangle)
                }
            };
            if (nFeat == 0) addSector(0, deg, false, false);
            else
            {
                std::vector<int> fpos;
                for (int i = 0; i < deg; ++i)
                    if (feat[i]) fpos.push_back(i);
                for (size_t j = 0; j < fpos.size(); ++j)
                {
                    const int first = (fpos[j] + 1) % deg;
                    const int last = fpos[(j + 1) % fpos.size()];
                    const int count = ((last - first + deg) % deg) + 1;
                    addSector(first, count, true, nFeat >= 2);
                }
            }
        }
        for (auto& pd : pend)
        {
            int nb = -1;
            if (pd.node >= 0 && pd.tri >= 0)
            {
                const int sl = slot(pd.node, pd.tri);
                if (sl >= 0) nb = secOf[sl];
            }
            sec[pd.sector].nbr[pd.edge] = nb;
        }
        // geometry of every (sector, layer) cell
        auto entPos = [&](const Ent& e, int k) {
            V3 p;
            for (int i = 0; i < e.k; ++i) p = p + R.col[R.colOf[e.n[i]]].pos[k];
            return (1.0 / e.k) * p;
        };
        auto entN = [&](const Ent& e) {
            int n = 0;
            for (int i = 0; i < e.k; ++i) n = std::max(n, R.col[R.colOf[e.n[i]]].n);
            return n;
        };
        const int nS = int(sec.size());
        std::vector<int> secLayers(nS, 0);
        std::vector<V3> cen(size_t(nS) * (N + 1));
        std::vector<char> cellBad(size_t(nS) * (N + 1), 0);
        auto same = [](V3 a, V3 b) { return a.x == b.x && a.y == b.y && a.z == b.z; };
        auto cleanPts = [&](std::vector<V3>& v) {
            std::vector<V3> o;
            for (auto& p : v)
                if (o.empty() || !same(o.back(), p)) o.push_back(p);
            while (o.size() > 1 && same(o.front(), o.back())) o.pop_back();
            v.swap(o);
        };
        long nBad = 0;
        R.nCellsChecked = 0, R.cellNonOrthoMax = 0;
        struct FaceG { Poly g; int kind; int nb; std::vector<V3> pts; }; // kind 0 wall-side cap, 1 top cap, 2 side
        std::vector<std::vector<std::vector<FaceG>>> faces(nS);
        for (int si = 0; si < nS; ++si)
        {
            const Sector& sc = sec[si];
            int n = 0;
            for (auto& e : sc.ent) n = std::max(n, entN(e));
            secLayers[si] = n;
            faces[si].resize(n + 1);
            const int ne = int(sc.ent.size());
            for (int k = 1; k <= n; ++k)
            {
                auto& fl = faces[si][k];
                std::vector<V3> lo, up;
                for (auto& e : sc.ent) lo.push_back(entPos(e, k - 1)), up.push_back(entPos(e, k));
                {
                    std::vector<V3> c0 = lo, c1(up.rbegin(), up.rend());
                    cleanPts(c0), cleanPts(c1);
                    if (c0.size() >= 3) fl.push_back({polyGeom(c0), 0, -1, c0});
                    if (c1.size() >= 3) fl.push_back({polyGeom(c1), 1, -1, c1});
                }
                for (int e = 0; e < ne; ++e)
                {
                    const int e2 = (e + 1) % ne;
                    std::vector<V3> qd{up[e], up[e2], lo[e2], lo[e]};
                    cleanPts(qd);
                    if (qd.size() >= 3) fl.push_back({polyGeom(qd), 2, sc.nbr[e], qd});
                }
                // centre and volume as in the mesher's quality check
                V3 est;
                for (auto& f : fl) est = est + f.g.C;
                est = (1.0 / double(std::max<size_t>(1, fl.size()))) * est;
                double vol = 0;
                V3 cc;
                for (auto& f : fl)
                {
                    const double pv = dot(f.g.S, f.g.C - est) / 3.0;
                    vol += pv, cc = cc + pv * (0.75 * f.g.C + 0.25 * est);
                }
                const size_t id = size_t(si) * (N + 1) + k;
                cen[id] = vol > 0 ? (1.0 / vol) * cc : est;
                R.nCellsChecked++;
                if (!(vol > 0)) cellBad[id] = 1;
                for (auto& f : fl)
                    if (!(dot(f.g.S, f.g.C - cen[id]) > 0)) cellBad[id] = 1; // wrongly oriented face pyramid
                static int nDump = 0;
                if (cellBad[id] && std::getenv("PM_DIAG_CELL") && nDump < 2)
                {
                    ++nDump;
                    const Column& c = R.col[R.colOf[sc.node]];
                    std::fprintf(stderr, "PM_DIAG bad predicted cell: node %d at (%.4g %.4g %.4g) layer %d vol %.3g edgeKind %d groups %d dir (%.3f %.3f %.3f) q %.3f\n", sc.node,
                                 S.x[sc.node].x, S.x[sc.node].y, S.x[sc.node].z, k, vol, c.edgeKind, c.cand.nGroups, c.dir.x, c.dir.y, c.dir.z, c.q);
                    for (size_t e = 0; e < sc.ent.size(); ++e)
                        std::fprintf(stderr, "   ent %zu kind %d lo (%.4g %.4g %.4g) up (%.4g %.4g %.4g) nbr %d\n", e, sc.ent[e].k, lo[e].x, lo[e].y, lo[e].z, up[e].x, up[e].y,
                                     up[e].z, sc.nbr[e]);
                    for (auto& f : fl)
                        std::fprintf(stderr, "   face kind %d pyr %.3g area %.3g\n", f.kind, dot(f.g.S, f.g.C - cen[id]), norm(f.g.S));
                }
            }
        }
        const double maxNO = P.maxNonOrthoDeg * 0.98, maxSk = P.maxSkewness * 0.95;
        for (int si = 0; si < nS; ++si)
            for (int k = 1; k <= secLayers[si]; ++k)
            {
                const size_t id = size_t(si) * (N + 1) + k;
                for (auto& f : faces[si][k])
                {
                    size_t other;
                    if (f.kind == 1)
                    {
                        if (k + 1 > secLayers[si]) continue; // interface to the core: checked on the final mesh
                        other = id + 1;
                    }
                    else if (f.kind == 2)
                    {
                        if (f.nb < 0 || secLayers[f.nb] < k) continue;
                        other = size_t(f.nb) * (N + 1) + k;
                    }
                    else continue;
                    const V3 d = cen[other] - cen[id];
                    const double dS = dot(d, f.g.S);
                    const double ang = std::acos(std::max(-1.0, std::min(1.0, dS / (norm(d) * norm(f.g.S) + 1e-300)))) * 180.0 / 3.14159265358979323846;
                    R.cellNonOrthoMax = std::max(R.cellNonOrthoMax, ang);
                    // OpenFOAM skewness definition
                    const V3 sv = f.g.C - (cen[id] + (dot(f.g.C - cen[id], f.g.S) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
                    double fd = 0.2 * norm(d) + 1e-300;
                    const double svm = norm(sv);
                    if (svm > 0)
                        for (auto& p : f.pts) fd = std::max(fd, std::abs(dot((1.0 / svm) * sv, p - f.g.C)));
                    if (ang > maxNO || svm / fd > maxSk)
                    {
                        if (!cellBad[id]) cellBad[id] = 2;
                        if (!cellBad[other]) cellBad[other] = 2;
                    }
                }
            }
        long diag[4][2] = {{0, 0}, {0, 0}, {0, 0}, {0, 0}}, diagJ = 0, diagQ[4] = {0, 0, 0, 0}, diagLayer[8] = {0};
        for (int si = 0; si < nS; ++si)
        {
            bool any = false;
            for (int k = 1; k <= secLayers[si]; ++k)
            {
                const char b = cellBad[size_t(si) * (N + 1) + k];
                any = any || b, nBad += b != 0;
                if (b)
                {
                    const Column& c = R.col[R.colOf[sec[si].node]];
                    diag[c.edgeKind][b == 1 ? 0 : 1]++, diagJ += c.junction > 0, diagLayer[std::min(k, 7)]++;
                    diagQ[c.q < 0.5 ? 0 : c.q < 0.7 ? 1 : c.q < 0.9 ? 2 : 3]++;
                }
            }
            if (si == nS - 1 && std::getenv("PM_DIAG"))
                std::fprintf(stderr, "PM_DIAG cells failing: smooth inv %ld q %ld | concave inv %ld q %ld | convex inv %ld q %ld | mixed inv %ld q %ld | junction %ld | "
                             "q<0.5 %ld <0.7 %ld <0.9 %ld >=0.9 %ld | layer1 %ld l2 %ld l3 %ld l4 %ld\n", diag[0][0], diag[0][1], diag[1][0], diag[1][1], diag[2][0],
                             diag[2][1], diag[3][0], diag[3][1], diagJ, diagQ[0], diagQ[1], diagQ[2], diagQ[3], diagLayer[1], diagLayer[2], diagLayer[3], diagLayer[4]);
            if (!any) continue;
            const int ci = R.colOf[sec[si].node];
            if (R.col[ci].n > 0 && !bad[ci]) bad[ci] = 4;
            // the node of the sector may already be terminated: then its neighbours carry the cell
            if (R.col[ci].n == 0)
                for (auto& e : sec[si].ent)
                    for (int i = 0; i < e.k; ++i)
                    {
                        const int cj = R.colOf[e.n[i]];
                        if (R.col[cj].n > 0 && !bad[cj]) bad[cj] = 4;
                    }
        }
        return nBad;
    }

    // [11.4] local regularisation candidate with rollback (at most five sweeps)
    void regularise(Result& R) const
    {
        for (auto& c : R.col) c.nRegularised = c.nRegulariseRejected = 0;
        R.nRegularised = R.nRegulariseRejected = 0;
        for (int sweep = 0; sweep < blm::kMaxRegulariseSweeps; ++sweep)
        {
            long moved = 0;
            for (auto& c : R.col)
                for (int i = 1; i < c.n; ++i)
                {
                    V3 cand;
                    if (!blm::midpointCandidate(c.pos[i - 1], c.pos[i], c.pos[i + 1], cand)) continue;
                    // protections: the wall node (level 0) and the top are never moved (i in 1..n-1); a protected
                    // first height forbids moving level 1; a junction column must stay on its boundary
                    bool reject = (i == 1 && (P.keepFirstHeight || P.constant));
                    if (!reject && c.junction > 0)
                    {
                        V3 q = cand;
                        slideProject(c, q);
                        reject = norm(q - cand) > 1e-6 * (norm(c.pos[i + 1] - c.pos[i - 1]) + 1e-300);
                    }
                    // layer order: the candidate must lie between its neighbours along the column
                    if (!reject)
                    {
                        const V3 e = c.pos[i + 1] - c.pos[i - 1];
                        const double tpar = dot(cand - c.pos[i - 1], e) / (dot(e, e) + 1e-300);
                        reject = !(tpar > 0 && tpar < 1);
                    }
                    if (!reject)
                    {
                        const V3 keep = c.pos[i];
                        c.pos[i] = cand;
                        if (!columnPrismsOk(R, c, i)) c.pos[i] = keep, reject = true; // rollback
                    }
                    if (reject) c.nRegulariseRejected++, R.nRegulariseRejected++;
                    else c.nRegularised++, R.nRegularised++, ++moved;
                }
            if (!moved) break;
        }
        // achieved heights follow the moved levels
        for (auto& c : R.col)
            if (c.nRegularised)
                for (int k = 1; k <= c.n; ++k) c.h[k - 1] = norm(c.pos[k] - c.pos[k - 1]) / c.pathFactor;
    }
    bool columnPrismsOk(const Result& R, const Column& c, int level) const
    {
        for (int i = ntStart[c.node]; i < ntStart[c.node + 1]; ++i)
        {
            const int t = ntList[i];
            if (!S.triBL[t]) continue;
            const int ci[3] = {R.colOf[S.tri[t][0]], R.colOf[S.tri[t][1]], R.colOf[S.tri[t][2]]};
            for (int k = level; k <= std::min(level + 1, P.N); ++k)
            {
                const V3 lo[3] = {R.col[ci[0]].pos[k - 1], R.col[ci[1]].pos[k - 1], R.col[ci[2]].pos[k - 1]};
                const V3 up[3] = {R.col[ci[0]].pos[k], R.col[ci[1]].pos[k], R.col[ci[2]].pos[k]};
                double w;
                if (!prismOk(lo, up, w)) return false;
            }
        }
        return true;
    }

    // ---- non-BL boundaries next to the layers: the junction nodes sit on top of their columns; the surface mesh of
    //      the neighbouring boundary keeps its topology and follows with a smoothed displacement (harmonic over
    //      'sideRings' rings), projected back onto its CAD curve / face.
    std::vector<int> sideRing; // per node: ring distance from the junction (-1: not involved)
    std::vector<int> sideSrc;  // per node: column of the nearest junction node
    void adaptSides(Result& R)
    {
        const int nN = int(S.x.size());
        R.core = S.x;
        for (auto& c : R.col) R.core[c.node] = c.pos[P.N];
        sideRing.assign(nN, -1), sideSrc.assign(nN, -1);
        std::vector<int> front;
        for (auto& c : R.col)
            if (c.junction > 0 && c.n > 0) sideRing[c.node] = 0, sideSrc[c.node] = R.colOf[c.node], front.push_back(c.node);
        if (front.empty()) { R.nSideMoved = 0; return; }
        std::vector<int> free;
        for (int ring = 1; ring <= P.sideRings && !front.empty(); ++ring)
        {
            std::vector<int> next;
            for (int v : front)
                for (int i = ntStart[v]; i < ntStart[v + 1]; ++i)
                {
                    const int t = ntList[i];
                    if (S.triBL[t]) continue;
                    for (int w : S.tri[t])
                        if (sideRing[w] < 0 && R.colOf[w] < 0) sideRing[w] = ring, sideSrc[w] = sideSrc[v], next.push_back(w);
                }
            std::sort(next.begin(), next.end());
            free.insert(free.end(), next.begin(), next.end());
            front.swap(next);
        }
        std::sort(free.begin(), free.end());
        // neighbours: over non-BL triangle edges; a node on a CAD curve follows only its neighbours along CAD
        // curves (edges between triangles of different CAD faces), a node on a CAD vertex stays
        std::vector<std::vector<int>> nbr(free.size());
        std::vector<V3> u(nN);
        for (auto& c : R.col) u[c.node] = c.pos[P.N] - S.x[c.node];
        for (size_t fi = 0; fi < free.size(); ++fi)
        {
            const int v = free[fi];
            if (S.nodeDim[v] == 0) continue;
            std::map<int, std::vector<int>> edgeFaces; // neighbour -> CAD faces of the triangles on that edge
            for (int i = ntStart[v]; i < ntStart[v + 1]; ++i)
            {
                const int t = ntList[i];
                for (int w : S.tri[t])
                    if (w != v) edgeFaces[w].push_back(S.triBL[t] ? -1 - S.triFace[t] : S.triFace[t]);
            }
            for (auto& [w, fl] : edgeFaces)
            {
                bool curveEdge = false, nonBL = false;
                for (int f : fl) curveEdge = curveEdge || f != fl[0], nonBL = nonBL || f >= 0;
                if (!nonBL) continue;
                if (S.nodeDim[v] == 1 && !curveEdge) continue;
                nbr[fi].push_back(w);
            }
        }
        const int last = P.sideRings;
        for (int it = 0; it < 200; ++it)
        {
            double change = 0, scale = 0;
            for (size_t fi = 0; fi < free.size(); ++fi)
            {
                const int v = free[fi];
                if (nbr[fi].empty() || sideRing[v] >= last) continue; // outermost ring: fixed (zero displacement)
                V3 a;
                for (int w : nbr[fi]) a = a + u[w];
                a = (1.0 / double(nbr[fi].size())) * a;
                change = std::max(change, norm(a - u[v])), scale = std::max(scale, norm(a));
                u[v] = a;
            }
            if (change <= 1e-4 * scale) break;
        }
        R.nSideMoved = 0;
        for (size_t fi = 0; fi < free.size(); ++fi)
        {
            const int v = free[fi];
            if (!(norm(u[v]) > 0)) continue;
            V3 p = S.x[v] + u[v];
            if (cad_ && S.nodeDim[v] >= 1) cad_(S.nodeDim[v], S.nodeTag[v], p);
            R.core[v] = p;
            R.nSideMoved++;
        }
    }
    // non-BL triangles next to the layers must keep their orientation and a usable shape
    mutable std::vector<long> sideBadByPatch; // diagnosis: failing side triangles per patch in the last check
    long checkSides(Result& R, std::vector<char>& bad, unsigned& why) const
    {
        long nBad = 0;
        sideBadByPatch.clear();
        for (int t = 0; t < int(S.tri.size()); ++t)
        {
            if (S.triBL[t]) continue;
            const auto& q = S.tri[t];
            if (sideRing[q[0]] < 0 && sideRing[q[1]] < 0 && sideRing[q[2]] < 0) continue;
            const V3 n0 = cross(S.x[q[1]] - S.x[q[0]], S.x[q[2]] - S.x[q[0]]);
            const V3 n1 = cross(R.core[q[1]] - R.core[q[0]], R.core[q[2]] - R.core[q[0]]);
            double lmax = 0;
            for (int e = 0; e < 3; ++e) lmax = std::max(lmax, norm(R.core[q[(e + 1) % 3]] - R.core[q[e]]));
            // orientation kept, and not a needle: height over the longest edge at least 5 % of that edge
            if (dot(n0, n1) > 0 && norm(n1) / (lmax * lmax + 1e-300) > 0.05) continue;
            ++nBad, why |= R_SideMesh;
            if (S.triPatch[t] >= 0) // diagnosis: failing side triangles per patch (reported when the stage fails)
            {
                if (size_t(S.triPatch[t]) >= sideBadByPatch.size()) sideBadByPatch.resize(size_t(S.triPatch[t]) + 1, 0);
                ++sideBadByPatch[size_t(S.triPatch[t])];
            }
            for (int v : q)
                if (sideSrc[v] >= 0 && !bad[sideSrc[v]]) bad[sideSrc[v]] = 2;
        }
        return nBad;
    }
    // the boundary of the core (BL top front + adapted non-BL boundaries) must not intersect itself
    long checkIntersections(Result& R, std::vector<char>& bad, unsigned& why) const
    {
        const int nT = int(S.tri.size());
        std::vector<Box> tb(nT);
        std::vector<char> moved(nT, 0);
        for (int t = 0; t < nT; ++t)
            for (int v : S.tri[t])
            {
                tb[t].add(R.core[v]);
                moved[t] = moved[t] || R.colOf[v] >= 0 || sideRing[v] >= 0;
            }
        Bvh tree;
        tree.build(tb, P.threads);
        blProf().lap("rounds: checkIntersections: boxes + BVH");
        // The pair tests run in parallel (read only) over blocks of triangles: block b keeps the hits (t, u) of its
        // triangles in the order of the serial loop (t ascending, u in the order of the tree query).  The marking
        // below walks the blocks in order: the same marks, counts and PM_DIAG lines as one serial loop.
        const int nThr = parThreads(P.threads, nT, 5000);
        const int64_t blk = 2048, nBlk = (int64_t(nT) + blk - 1) / blk;
        std::vector<std::vector<std::pair<int, int>>> hits(size_t(std::max<int64_t>(nBlk, 1)));
#pragma omp parallel for num_threads(nThr) schedule(dynamic, 1)
        for (int64_t b = 0; b < nBlk; ++b)
        {
            auto& out = hits[size_t(b)];
            const int t1 = int(std::min<int64_t>(nT, (b + 1) * blk));
            for (int t = int(b * blk); t < t1; ++t)
            {
                if (!moved[t]) continue;
                const auto& a = S.tri[t];
                const V3 pa[3] = {R.core[a[0]], R.core[a[1]], R.core[a[2]]};
                tree.query(tb[t], [&](int u) {
                    if (u == t || (moved[u] && u < t)) return; // each pair once
                    const auto& q = S.tri[u];
                    for (int i : a)
                        for (int j : q)
                            if (i == j) return;
                    if (!endTwin.empty()) // (v33.9) triangles meeting at a point contact (two coincident nodes) touch there
                        for (int i : a)
                            if (auto it = endTwin.find(i); it != endTwin.end())
                                for (int j : q)
                                    if (j == it->second) return;
                    const V3 pb[3] = {R.core[q[0]], R.core[q[1]], R.core[q[2]]};
                    if (trianglesIntersect(pa, pb)) out.push_back({t, u});
                });
            }
        }
        long nBad = 0;
        const bool diag = std::getenv("PM_DIAG") != nullptr;
        auto markTri = [&](int t, char code) {
            for (int v : S.tri[t])
            {
                const int ci = R.colOf[v] >= 0 ? R.colOf[v] : sideSrc[v];
                if (ci >= 0 && R.col[ci].n > 0 && !bad[ci]) bad[ci] = code;
            }
        };
        for (auto& out : hits)
            for (size_t i = 0; i < out.size();)
            {
                const int t = out[i].first;
                for (; i < out.size() && out[i].first == t; ++i)
                {
                    const int u = out[i].second;
                    if (diag)
                    {
                        std::fprintf(stderr, "PM_DIAG intersection: tri %d (BL %d) nodes", t, int(S.triBL[t]));
                        for (int v : S.tri[t]) std::fprintf(stderr, " %d[n=%d](%.4g %.4g %.4g)", v, R.colOf[v] >= 0 ? R.col[R.colOf[v]].n : -1, R.core[v].x, R.core[v].y, R.core[v].z);
                        std::fprintf(stderr, " x tri %d (BL %d) nodes", u, int(S.triBL[u]));
                        for (int v : S.tri[u]) std::fprintf(stderr, " %d[n=%d](%.4g %.4g %.4g)", v, R.colOf[v] >= 0 ? R.col[R.colOf[v]].n : -1, R.core[v].x, R.core[v].y, R.core[v].z);
                        std::fprintf(stderr, "\n");
                    }
                    markTri(u, 3);
                }
                ++nBad, why |= R_Intersection;
                markTri(t, 3);
            }
        return nBad;
    }
};

// ------------------------------------------------------------------------------------------------ measurements
// [11.3] three different measures of a column, under different names
struct ColumnMeasure
{
    std::vector<double> path;   // d_i = |x_(i+1) - x_i|            (path length of layer i)
    std::vector<double> normal; // t_i = (x_(i+1) - x_i) . n_wall    (projection on the wall normal)
    double pathTotal = 0;       // sum of d_i along the path
    double endToEnd = 0;        // |x_N - x_0|
    double normalTotal = 0;     // sum of t_i
};
inline ColumnMeasure measure(const std::vector<V3>& pos, V3 nWall)
{
    ColumnMeasure m;
    for (size_t k = 1; k < pos.size(); ++k)
    {
        const V3 e = pos[k] - pos[k - 1];
        m.path.push_back(norm(e)), m.normal.push_back(dot(e, nWall));
        m.pathTotal += m.path.back(), m.normalTotal += m.normal.back();
    }
    if (!pos.empty()) m.endToEnd = norm(pos.back() - pos.front());
    return m;
}
inline double median(std::vector<double> v)
{
    if (v.empty()) return 0;
    std::sort(v.begin(), v.end());
    const size_t n = v.size();
    return n % 2 ? v[n / 2] : 0.5 * (v[n / 2 - 1] + v[n / 2]);
}
inline double percentile(std::vector<double> v, double p) // linear interpolation, p in [0, 100]
{
    if (v.empty()) return 0;
    std::sort(v.begin(), v.end());
    const double r = p / 100.0 * double(v.size() - 1);
    const size_t i = size_t(r);
    return i + 1 < v.size() ? v[i] + (r - double(i)) * (v[i + 1] - v[i]) : v.back();
}

// per-patch summary of the prism stage (before any tet exists)
struct PatchSummary
{
    int patch = -1;
    long nNodes = 0, nTris = 0;
    std::vector<long> nodesByLayers;   // index n: columns with n achieved layers
    long nCompressed = 0, nTerminated = 0, nFull = 0; // columns: thinner than requested / fewer layers / exactly as requested
    long trisAffected = 0;             // wall triangles with a compressed or terminated column
    long trisFull = 0;                 // wall triangles whose three columns have all N layers
    long reasons[kNumReasons] = {};    // columns per reason
    double LbMin = 0, LbMed = 0, LbMax = 0;
    double h1ReqMed = 0, h1Med = 0, totalReqMed = 0, totalMed = 0; // medians over the columns (heights = path lengths)
    std::vector<double> dMedFace;      // per layer: median over the wall triangles of the median path length of their 3 columns
    std::vector<double> growthMed;     // per layer pair: median over columns of d_(i+1)/d_i (same column)
    double minNormalProj = 0;          // smallest projection of a layer step on the wall direction
    long nLowValence = 0, nMostVisible = 0, nMultiGroup = 0, nJunction = 0;
    double qMin = 1;
};
inline std::vector<PatchSummary> summarize(const Surface& S, const Params& P, const Result& R)
{
    std::map<int, PatchSummary> m;
    std::map<int, std::vector<double>> Lb, h1r, h1, tr, ta;
    std::map<int, std::vector<std::vector<double>>> growth, dFace;
    // the measures of the columns in parallel (one slot each), the sums / lists below in the serial order
    const int nC = int(R.col.size());
    std::vector<ColumnMeasure> meas(static_cast<size_t>(nC));
#pragma omp parallel for num_threads(parThreads(P.threads, nC, 2000)) schedule(static, 512)
    for (int ci = 0; ci < nC; ++ci) meas[size_t(ci)] = measure(R.col[size_t(ci)].pos, R.col[size_t(ci)].cand.d);
    for (int ci = 0; ci < nC; ++ci)
        for (int p : R.col[size_t(ci)].patches)
        {
            const Column& c = R.col[size_t(ci)];
            PatchSummary& s = m[p];
            s.patch = p;
            if (s.nodesByLayers.empty()) s.nodesByLayers.assign(P.N + 1, 0), growth[p].resize(std::max(0, P.N - 1)), dFace[p].resize(P.N), s.minNormalProj = 1e300;
            s.nNodes++, s.nodesByLayers[c.n]++;
            const bool term = c.n < P.N;
            bool comp = false;
            for (int k = 0; k < c.n; ++k) comp = comp || c.h[k] < c.hReq[k] * (1 - 1e-12);
            s.nTerminated += term, s.nCompressed += comp && !term, s.nFull += !term && !comp;
            for (int i = 0; i < kNumReasons; ++i) s.reasons[i] += (c.reasons >> i) & 1u;
            Lb[p].push_back(c.base.Lb), h1r[p].push_back(c.hReq[0] * c.pathFactor), tr[p].push_back(c.totalReq() * c.pathFactor);
            const ColumnMeasure& cm = meas[size_t(ci)];
            if (c.n > 0) h1[p].push_back(cm.path[0]);
            ta[p].push_back(cm.pathTotal);
            for (int k = 0; k + 1 < c.n; ++k) growth[p][k].push_back(cm.path[k + 1] / cm.path[k]);
            for (int k = 0; k < c.n; ++k) s.minNormalProj = std::min(s.minNormalProj, cm.normal[k]);
            s.nLowValence += !c.base.general, s.nMostVisible += c.cand.method == blm::DirMethod::MostVisible;
            s.nMultiGroup += c.cand.nGroups > 1, s.nJunction += c.junction > 0;
            if (c.n > 0) s.qMin = std::min(s.qMin, c.q);
        }
    for (int t = 0; t < int(S.tri.size()); ++t)
    {
        if (!S.triBL[t]) continue;
        PatchSummary& s = m[S.triPatch[t]];
        s.nTris++;
        const Column* c[3] = {&R.col[R.colOf[S.tri[t][0]]], &R.col[R.colOf[S.tri[t][1]]], &R.col[R.colOf[S.tri[t][2]]]};
        bool aff = false, full = true;
        for (auto* cc : c)
        {
            full = full && cc->n == P.N;
            aff = aff || cc->n < P.N;
            for (int k = 0; k < cc->n; ++k) aff = aff || cc->h[k] < cc->hReq[k] * (1 - 1e-12);
        }
        s.trisAffected += aff, s.trisFull += full;
        if (full)
            for (int k = 0; k < P.N; ++k)
                dFace[S.triPatch[t]][k].push_back(median({norm(c[0]->pos[k + 1] - c[0]->pos[k]), norm(c[1]->pos[k + 1] - c[1]->pos[k]),
                                                          norm(c[2]->pos[k + 1] - c[2]->pos[k])}));
    }
    std::vector<PatchSummary> out;
    for (auto& [p, s] : m)
    {
        auto& l = Lb[p];
        s.LbMin = *std::min_element(l.begin(), l.end()), s.LbMax = *std::max_element(l.begin(), l.end()), s.LbMed = median(l);
        s.h1ReqMed = median(h1r[p]), s.h1Med = median(h1[p]), s.totalReqMed = median(tr[p]), s.totalMed = median(ta[p]);
        for (auto& g : growth[p]) s.growthMed.push_back(median(g));
        for (auto& d : dFace[p]) s.dMedFace.push_back(median(d));
        if (s.minNormalProj == 1e300) s.minNormalProj = 0;
        out.push_back(s);
    }
    return out;
}

} // namespace bl
#endif
