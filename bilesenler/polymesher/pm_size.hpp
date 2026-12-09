// pm_size.hpp - target length field h(x) of the volume fill on a tetrahedral carrier (standard library only)
//
// h(x) is a TARGET LENGTH.  It is not a cell volume, not a BL thickness and not a neighbour volume ratio
// (pm_volratio.hpp); the growth parameter g of this file (cfg growthRate) only limits how fast the target length may
// grow with the distance from its sources.  See docs/hacim_buyume.md for the classification of every rule.
//
// Ideal stepped model (mathematical result): h_k = min(hmax, h0 g^k), d_(k+1) = d_k + h_k
//   => d_k = h0 (g^k - 1) / (g - 1)  (g = 1: d_k = k h0)  => h = h0 + (g - 1) d below the cap.   alpha = g - 1.
//
// Three ways to turn the sources into a field (cfg sizeGrowth):
//   envelope  (existing behaviour, polyMesher.cpp GradedSize)  h(x) = min(hmax, min_s [h(s) + alpha |x - s|_2]) over ALL
//             sources, straight-line distance.  Needs no carrier; the straight line may leave the domain.
//   graph     (project method, "alternative")  multi-source shortest path on the carrier graph:
//             h(v) <- min(h(v), h(u) + alpha l_uv), l_uv = |x_v - x_u|.  Every path is inside the domain.
//   source    (direct source-distance update, "3A")  every node carries ONE assigned source s;
//             h(v) <- min(h(v), h(s) + alpha |x_v - x_s|_2), straight distance from the source coordinate; the
//             assignment spreads across the tet adjacency and is replaced only if 1.0404 d_new^2 < d_old^2.
// Every update may only reduce a size.  Intermediate arithmetic is double; 'single' rounds the STORED node value to
// float after every update (compatibility test; polyMesher stores double).
//
// Carrier: any tetrahedral mesh of the domain (polyMesher: a first tet mesh of the core, see pm_sizehost.hpp).  Graph
// edges are the tet edges and, optionally, "face links": the two vertices opposite a shared face when the segment
// between them passes through that face (the segment then lies inside the two tets, i.e. inside the domain).
#ifndef PM_SIZE_HPP
#define PM_SIZE_HPP

#include <algorithm>
#include "pm_itemrows.hpp" // pmir::rowStartsPrefix
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <numeric>
#include <queue>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace pms
{
struct P3
{
    double x = 0, y = 0, z = 0;
};
inline double dist2(const P3& a, const P3& b)
{
    const double dx = a.x - b.x, dy = a.y - b.y, dz = a.z - b.z;
    return dx * dx + dy * dy + dz * dz;
}
inline double dist(const P3& a, const P3& b) { return std::sqrt(dist2(a, b)); }

// proximity-improvement factor of the source replacement (1.02^2): a property of the 'source' update, unrelated to g
constexpr double kSourceReplace = 1.0404;

// ------------------------------------------------------------------ parameters
// g >= 1, 0 < h0 <= hmax, all finite.  Throws std::runtime_error with a clear text otherwise.
inline void validate(double g, double hMinSource, double hmax)
{
    if (!std::isfinite(g) || g < 1.0)
        throw std::runtime_error("size field: growthRate must be >= 1 (got " + std::to_string(g) + "); a shrinking target length is not supported");
    if (!std::isfinite(hMinSource) || !(hMinSource > 0))
        throw std::runtime_error("size field: source sizes must be positive and finite (got " + std::to_string(hMinSource) + ")");
    if (!std::isfinite(hmax) || !(hmax > 0)) throw std::runtime_error("size field: the upper size limit must be positive and finite");
    if (hmax < hMinSource)
        throw std::runtime_error("size field: the upper size limit " + std::to_string(hmax) + " is below the smallest source size " +
                                 std::to_string(hMinSource));
}

// ideal stepped model
inline double idealStepSize(double h0, double g, int k, double hmax) { return std::min(hmax, h0 * std::pow(g, k)); }
// distance of step k below the cap: h0 (g^k - 1)/(g - 1); g = 1: k h0 (no division)
inline double idealStepDistance(double h0, double g, int k)
{
    if (g == 1.0) return k * h0;
    return h0 * std::expm1(k * std::log(g)) / (g - 1.0);
}
// continuous form of the same model
inline double idealSize(double h0, double g, double d, double hmax) { return std::min(hmax, h0 + (g - 1.0) * d); }

inline double stored(double h, bool single) { return single ? double(float(h)) : h; }

// one direct source-distance update (the arithmetic of option 'source'): never enlarges hCurrent
inline double sourceUpdate(double hCurrent, double hSource, double g, double d, bool single = false)
{
    return stored(std::min(hCurrent, hSource + (g - 1.0) * d), single);
}
// source replacement: only a clearly nearer source replaces the assigned one (equality does not)
inline bool sourceReplaces(double dNew2, double dOld2) { return kSourceReplace * dNew2 < dOld2; }

// ------------------------------------------------------------------ carrier
struct Carrier
{
    std::vector<P3> x;
    std::vector<std::array<int, 4>> tet;
    std::vector<int> adjStart, adj; // CSR graph
    std::vector<double> adjLen;
    long nTetEdges = 0, nFaceLinks = 0;
    // bounding-volume hierarchy of the tets (point location)
    std::vector<int> order;             // tets in tree order
    std::vector<std::array<double, 6>> box; // per tree node (implicit median tree over [a, b))
    // kd-tree of the nodes (fallback when a point is in no tet)
    std::vector<int> kdIdx;

    static double orient(const P3& a, const P3& b, const P3& c, const P3& d)
    {
        const double ax = b.x - a.x, ay = b.y - a.y, az = b.z - a.z, bx = c.x - a.x, by = c.y - a.y, bz = c.z - a.z, cx = d.x - a.x, cy = d.y - a.y,
                     cz = d.z - a.z;
        return ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx);
    }

    void buildGraph(bool faceLinks)
    {
        std::vector<std::pair<int, int>> e;
        e.reserve(tet.size() * 6);
        for (auto& t : tet)
            for (int i = 0; i < 4; ++i)
                for (int j = i + 1; j < 4; ++j) e.push_back(std::minmax(t[i], t[j]));
        std::sort(e.begin(), e.end());
        e.erase(std::unique(e.begin(), e.end()), e.end());
        nTetEdges = long(e.size()), nFaceLinks = 0;
        if (faceLinks)
        {
            // shared faces: (sorted triangle, opposite vertex)
            std::vector<std::array<int, 4>> f;
            f.reserve(tet.size() * 4);
            for (auto& t : tet)
                for (int k = 0; k < 4; ++k)
                {
                    std::array<int, 3> tri = {t[(k + 1) % 4], t[(k + 2) % 4], t[(k + 3) % 4]};
                    std::sort(tri.begin(), tri.end());
                    f.push_back({tri[0], tri[1], tri[2], t[k]});
                }
            std::sort(f.begin(), f.end());
            std::vector<std::pair<int, int>> extra;
            for (std::size_t i = 0; i + 1 < f.size(); ++i)
            {
                if (f[i][0] != f[i + 1][0] || f[i][1] != f[i + 1][1] || f[i][2] != f[i + 1][2]) continue;
                const int a = f[i][3], b = f[i + 1][3];
                const P3 &p = x[f[i][0]], &q = x[f[i][1]], &r = x[f[i][2]];
                // the segment a-b crosses the triangle (p, q, r) strictly inside
                const double s1 = orient(x[a], x[b], p, q), s2 = orient(x[a], x[b], q, r), s3 = orient(x[a], x[b], r, p);
                if ((s1 > 0 && s2 > 0 && s3 > 0) || (s1 < 0 && s2 < 0 && s3 < 0)) extra.push_back(std::minmax(a, b));
                ++i;
            }
            std::sort(extra.begin(), extra.end());
            extra.erase(std::unique(extra.begin(), extra.end()), extra.end());
            std::vector<std::pair<int, int>> all;
            std::set_union(e.begin(), e.end(), extra.begin(), extra.end(), std::back_inserter(all));
            nFaceLinks = long(all.size()) - nTetEdges;
            e.swap(all);
        }
        const int n = int(x.size());
        adjStart.assign(n + 1, 0);
        for (auto& [a, b] : e) adjStart[a + 1]++, adjStart[b + 1]++;
        pmir::rowStartsPrefix(adjStart, n); // v33.4: more than 2^31 - 1 adjacency entries (~150 M nodes): error, no wrap
        adj.resize(adjStart[n]), adjLen.resize(adjStart[n]);
        std::vector<int> fill(adjStart.begin(), adjStart.end() - 1);
        for (auto& [a, b] : e)
        {
            const double l = dist(x[a], x[b]);
            adj[fill[a]] = b, adjLen[fill[a]++] = l;
            adj[fill[b]] = a, adjLen[fill[b]++] = l;
        }
    }

    // ---- point location
    void buildLocator()
    {
        const int n = int(tet.size());
        order.resize(n);
        std::iota(order.begin(), order.end(), 0);
        box.assign(std::max(1, n), {0, 0, 0, 0, 0, 0});
        cen_.resize(n);
        for (int t = 0; t < n; ++t)
        {
            P3 c;
            for (int v : tet[t]) c.x += 0.25 * x[v].x, c.y += 0.25 * x[v].y, c.z += 0.25 * x[v].z;
            cen_[t] = c;
        }
        if (n) recBox(0, n, 0);
        cen_.clear(), cen_.shrink_to_fit();
        kdIdx.resize(x.size());
        std::iota(kdIdx.begin(), kdIdx.end(), 0);
        if (!x.empty()) recKd(0, int(x.size()), 0);
    }
    // containing tet (-1: none); bary receives the barycentric coordinates
    int locate(const P3& q, double bary[4]) const
    {
        int best = -1;
        if (!tet.empty()) search(0, int(tet.size()), q, best, bary);
        return best;
    }
    int nearestNode(const P3& q) const
    {
        int best = -1;
        double d2 = 1e300;
        if (!x.empty()) kdSearch(0, int(x.size()), 0, q, best, d2);
        return best;
    }

  private:
    std::vector<P3> cen_;
    static double comp(const P3& p, int a) { return a == 0 ? p.x : a == 1 ? p.y : p.z; }
    void recBox(int a, int b, int depth)
    {
        const int mid = (a + b) / 2, ax = depth % 3;
        std::nth_element(order.begin() + a, order.begin() + mid, order.begin() + b, [&](int i, int j) {
            const double ci = comp(cen_[i], ax), cj = comp(cen_[j], ax);
            return ci != cj ? ci < cj : i < j;
        });
        std::array<double, 6> bx = {1e300, 1e300, 1e300, -1e300, -1e300, -1e300};
        for (int v : tet[order[mid]])
        {
            bx[0] = std::min(bx[0], x[v].x), bx[1] = std::min(bx[1], x[v].y), bx[2] = std::min(bx[2], x[v].z);
            bx[3] = std::max(bx[3], x[v].x), bx[4] = std::max(bx[4], x[v].y), bx[5] = std::max(bx[5], x[v].z);
        }
        auto merge = [&](int c) {
            for (int k = 0; k < 3; ++k) bx[k] = std::min(bx[k], box[c][k]), bx[k + 3] = std::max(bx[k + 3], box[c][k + 3]);
        };
        if (a < mid) recBox(a, mid, depth + 1), merge((a + mid) / 2);
        if (mid + 1 < b) recBox(mid + 1, b, depth + 1), merge((mid + 1 + b) / 2);
        box[mid] = bx;
    }
    bool inTet(int t, const P3& q, double bary[4]) const
    {
        const P3 &a = x[tet[t][0]], &b = x[tet[t][1]], &c = x[tet[t][2]], &d = x[tet[t][3]];
        const double v = orient(a, b, c, d);
        if (v == 0) return false;
        const double w[4] = {orient(q, b, c, d) / v, orient(a, q, c, d) / v, orient(a, b, q, d) / v, orient(a, b, c, q) / v};
        const double tol = -1e-9;
        if (w[0] < tol || w[1] < tol || w[2] < tol || w[3] < tol) return false;
        for (int k = 0; k < 4; ++k) bary[k] = w[k];
        return true;
    }
    void search(int a, int b, const P3& q, int& best, double bary[4]) const
    {
        if (a >= b || best >= 0) return;
        const int mid = (a + b) / 2;
        const auto& bx = box[mid];
        const double e = 1e-9 * (std::abs(bx[3] - bx[0]) + std::abs(bx[4] - bx[1]) + std::abs(bx[5] - bx[2]));
        if (q.x < bx[0] - e || q.y < bx[1] - e || q.z < bx[2] - e || q.x > bx[3] + e || q.y > bx[4] + e || q.z > bx[5] + e) return;
        if (inTet(order[mid], q, bary))
        {
            best = order[mid];
            return;
        }
        search(a, mid, q, best, bary);
        search(mid + 1, b, q, best, bary);
    }
    void recKd(int a, int b, int depth)
    {
        if (b - a <= 1) return;
        const int mid = (a + b) / 2, ax = depth % 3;
        std::nth_element(kdIdx.begin() + a, kdIdx.begin() + mid, kdIdx.begin() + b, [&](int i, int j) {
            const double ci = comp(x[i], ax), cj = comp(x[j], ax);
            return ci != cj ? ci < cj : i < j;
        });
        recKd(a, mid, depth + 1), recKd(mid + 1, b, depth + 1);
    }
    void kdSearch(int a, int b, int depth, const P3& q, int& best, double& d2) const
    {
        if (a >= b) return;
        const int mid = (a + b) / 2, ax = depth % 3, i = kdIdx[mid];
        const double d = dist2(x[i], q);
        if (d < d2 || (d == d2 && i < best)) d2 = d, best = i;
        const double diff = comp(q, ax) - comp(x[i], ax);
        if (diff < 0)
        {
            kdSearch(a, mid, depth + 1, q, best, d2);
            if (diff * diff <= d2) kdSearch(mid + 1, b, depth + 1, q, best, d2);
        }
        else
        {
            kdSearch(mid + 1, b, depth + 1, q, best, d2);
            if (diff * diff <= d2) kdSearch(a, mid, depth + 1, q, best, d2);
        }
    }
};

// ------------------------------------------------------------------ (a) graph propagation
// h: in = initial value of every node (sources: their size, other nodes: their upper limit), out = propagated field.
// Multi-source Dijkstra; the result is the unique fixed point h(v) = min(h0(v), min_u h(u) + alpha l_uv), independent of
// the processing order.  Returns the number of reductions.
inline long propagateGraph(const Carrier& c, std::vector<double>& h, double alpha, bool single = false)
{
    const int n = int(c.x.size());
    if (int(h.size()) != n) throw std::runtime_error("size field: internal error, node value count");
    if (!(alpha >= 0)) throw std::runtime_error("size field: growthRate must be >= 1");
    for (double& v : h)
    {
        if (!std::isfinite(v) || !(v > 0)) throw std::runtime_error("size field: node sizes must be positive and finite");
        v = stored(v, single);
    }
    typedef std::pair<double, int> E;
    std::priority_queue<E, std::vector<E>, std::greater<E>> pq;
    for (int v = 0; v < n; ++v) pq.push({h[v], v});
    long nUp = 0;
    while (!pq.empty())
    {
        const E e = pq.top();
        pq.pop();
        const int u = e.second;
        if (e.first != h[u]) continue;
        for (int k = c.adjStart[u]; k < c.adjStart[u + 1]; ++k)
        {
            const int v = c.adj[k];
            const double cand = stored(h[u] + alpha * c.adjLen[k], single);
            if (cand < h[v]) h[v] = cand, pq.push({cand, v}), ++nUp;
        }
    }
    return nUp;
}

// ------------------------------------------------------------------ (b) direct source-distance update
struct SourceResult
{
    std::vector<int> src;   // assigned source node of every node (-1: never reached)
    std::vector<double> d2; // squared distance to it
    long nAssigned = 0, nReplaced = 0, nUnreached = 0;
};
// isSource[v] = 1: v is a source with size hSource[v] (assigned to itself, d = 0, never replaced).
// h: in = current size of every node (upper limits / existing field), out = updated sizes (never larger).
// Order: front by increasing squared distance to the assigned source (ties: node id), deterministic.
inline SourceResult propagateSource(const Carrier& c, const std::vector<char>& isSource, const std::vector<double>& hSource, std::vector<double>& h,
                                    double alpha, bool single = false)
{
    const int n = int(c.x.size());
    if (int(h.size()) != n || int(isSource.size()) != n || int(hSource.size()) != n) throw std::runtime_error("size field: internal error, node value count");
    if (!(alpha >= 0)) throw std::runtime_error("size field: growthRate must be >= 1");
    SourceResult r;
    r.src.assign(n, -1), r.d2.assign(n, 0.0);
    typedef std::pair<double, int> E;
    std::priority_queue<E, std::vector<E>, std::greater<E>> pq;
    for (int v = 0; v < n; ++v)
    {
        if (!std::isfinite(h[v]) || !(h[v] > 0)) throw std::runtime_error("size field: node sizes must be positive and finite");
        h[v] = stored(h[v], single);
        if (!isSource[v]) continue;
        if (!std::isfinite(hSource[v]) || !(hSource[v] > 0)) throw std::runtime_error("size field: source sizes must be positive and finite");
        r.src[v] = v, r.d2[v] = 0;
        h[v] = sourceUpdate(h[v], hSource[v], 1.0 + alpha, 0.0, single);
        pq.push({0.0, v});
    }
    while (!pq.empty())
    {
        const E e = pq.top();
        pq.pop();
        const int u = e.second;
        if (e.first != r.d2[u]) continue; // replaced meanwhile
        const int s = r.src[u];
        for (int k = c.adjStart[u]; k < c.adjStart[u + 1]; ++k)
        {
            const int v = c.adj[k];
            if (r.src[v] == s) continue;
            const double dn2 = dist2(c.x[v], c.x[s]);
            const bool first = r.src[v] < 0;
            if (!first && !sourceReplaces(dn2, r.d2[v])) continue;
            first ? ++r.nAssigned : ++r.nReplaced;
            r.src[v] = s, r.d2[v] = dn2;
            h[v] = sourceUpdate(h[v], hSource[s], 1.0 + alpha, std::sqrt(dn2), single);
            pq.push({dn2, v});
        }
    }
    for (int v = 0; v < n; ++v) r.nUnreached += r.src[v] < 0;
    return r;
}

// ------------------------------------------------------------------ envelope over all sources (reference / tests; O(N S))
inline std::vector<double> envelopeBrute(const std::vector<P3>& x, const std::vector<char>& isSource, const std::vector<double>& hSource,
                                         const std::vector<double>& cap, double alpha)
{
    std::vector<int> s;
    for (std::size_t i = 0; i < x.size(); ++i)
        if (isSource[i]) s.push_back(int(i));
    std::vector<double> h(cap);
    for (std::size_t v = 0; v < x.size(); ++v)
        for (int i : s) h[v] = std::min(h[v], hSource[i] + alpha * dist(x[v], x[i]));
    return h;
}

// ------------------------------------------------------------------ evaluation at a point
// graph field: min over the vertices of the containing tet of h(v) + alpha |q - x_v| (straight segments inside that tet,
// consistent with the node values: at a node it returns the node value).  Outside every tet: nearest node.
inline double evalGraph(const Carrier& c, const std::vector<double>& h, double alpha, const P3& q)
{
    double w[4];
    const int t = c.locate(q, w);
    if (t < 0)
    {
        const int v = c.nearestNode(q);
        return v < 0 ? 1e300 : h[v] + alpha * dist(q, c.x[v]);
    }
    double r = 1e300;
    for (int v : c.tet[t]) r = std::min(r, h[v] + alpha * dist(q, c.x[v]));
    return r;
}
// node field interpolated linearly in the containing tet (used for the 'source' option: the method defines node values
// only).  Outside every tet: value of the nearest node.
inline double evalLinear(const Carrier& c, const std::vector<double>& h, const P3& q)
{
    double w[4];
    const int t = c.locate(q, w);
    if (t < 0)
    {
        const int v = c.nearestNode(q);
        return v < 0 ? 1e300 : h[v];
    }
    double r = 0, sw = 0;
    for (int k = 0; k < 4; ++k)
    {
        const double wk = std::max(0.0, w[k]);
        r += wk * h[c.tet[t][k]], sw += wk;
    }
    return sw > 0 ? r / sw : h[c.tet[t][0]];
}

// largest gradient of a node field along the graph edges, in units of alpha (1 = exactly the growth limit).
// alpha = 0: returns the largest absolute difference instead.
inline double maxEdgeGradient(const Carrier& c, const std::vector<double>& h, double alpha, long* nAbove = nullptr, double tol = 1e-9)
{
    double m = 0;
    long n = 0;
    for (int u = 0; u < int(c.x.size()); ++u)
        for (int k = c.adjStart[u]; k < c.adjStart[u + 1]; ++k)
        {
            const int v = c.adj[k];
            if (v < u || !(c.adjLen[k] > 0)) continue;
            const double g = std::abs(h[u] - h[v]) / (alpha > 0 ? alpha * c.adjLen[k] : 1.0);
            m = std::max(m, g), n += g > 1 + tol;
        }
    if (nAbove) *nAbove = n;
    return m;
}
} // namespace pms
#endif
