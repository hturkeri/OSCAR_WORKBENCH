// pm_surf.hpp - surface size field of the FINAL surface pass and surface checks (standard library only, no Gmsh)
//
// Scope: the target edge length h(x) used by the second (final) Gmsh surface pass on CAD curves and CAD faces, and
// the CAD-constrained improvement of the surface triangles before the boundary layer.  The volume size field
// (pm_size.hpp, cfg sizeSources / capStart / sizeGrowth / maxVolumeRatio) is a different problem and is not touched.
// See docs/yuzey_iyilestirme.md (Turkish) for the measurements behind every default.
//
// Every statement below carries one of four labels, which are never mixed:
//   [KOD]   verified behaviour of this code
//   [MAT]   mathematical result
//   [HIP]   possible cause (hypothesis, not an established cause)
//   [TERCIH] method chosen for this project (PROJE TERCIHI).  None of these rules is, or is presented as, the
//           internal algorithm of any commercial tool.
//
// 1. Carrier [KOD].  The first-pass surface triangulation (nodes, triangles with their CAD face id, curve segments
//    with their CAD curve id).  A field value is stored per carrier NODE (single valued: a node on a CAD curve has the
//    same value for both faces, so the size is continuous ALONG a curve by construction).  At a query point on CAD
//    face F the value is the linear (barycentric) interpolation in the closest carrier triangle OF FACE F; on CAD
//    curve C in the closest carrier segment OF CURVE C.  Nothing is looked up by straight-line distance across
//    entities, so a size cannot jump through a thin solid wall to an unrelated face.
//
// 2. Local curvature need [MAT + TERCIH].  For a circle of radius R meshed with the chord angle theta:
//    h_chord = 2 R sin(theta/2), sagitta = R (1 - cos(theta/2))   [MAT, circle relations].
//    [TERCIH] On a general surface the same chord relation is applied isotropically with R = 1 / max(|k1|, |k2|)
//    (largest principal curvature of the CAD face at the node) and, on a CAD curve, also with the curvature of the
//    curve itself.  This is a size CHOICE; whether the produced elements meet the normal-change and deviation targets
//    is MEASURED on the result (tools/yuzey_egrilik.py), not assumed.
//
// 3. Combination [TERCIH].  need(node) = min over the enabled sources (curvature, user face size of the node's faces,
//    proximity, narrow-face width), clipped to [minSize, maxSize].  A request below minSize is raised to minSize and
//    COUNTED (reported, never silent).  Sources only ever reduce a size.
//
// 4. In-face growth [MAT + TERCIH].  limitGrowth() enforces h(v) <= h(u) + alpha * l_uv along the carrier edges
//    (alpha = surfaceGrowth - 1, l_uv = edge length): exact multi-source shortest path (Dijkstra), i.e.
//    h(v) = min_s [ need(s) + alpha * d_surface(s, v) ] with d_surface the path length ALONG THE SURFACE GRAPH [MAT].
//    The update can only reduce a value: a small request is never enlarged by the smoothing [KOD].
//    Names: this alpha limits a LENGTH ratio per unit length.  For two neighbouring surface elements the length
//    ratio is r_L = h_b / h_a, the AREA ratio is r_A = r_L^2 (2-D), and a VOLUME ratio (r_L^3 for isotropic cells) is
//    a property of the volume mesh (pm_volratio.hpp) - three different numbers, never interchanged.
//    Across a sharp CAD edge the two faces share the curve nodes (continuity ALONG the edge); ACROSS the edge each
//    face grows away from the common curve values with the same in-face rule.  The separate face-to-face ratio
//    (faceSizeRatio) belongs to the one-size-per-face mode only.
//    Periodic node pairs are joined by zero-length links: both sides get identical values.
//
// 5. Proximity [TERCIH].  h_prox = max(minSize, D / N): D = distance from a WALL carrier triangle, along its normal
//    into the FLUID, to the first surface triangle hit, accepted only when that triangle is a wall whose fluid normal
//    faces the source (n_s . n_t <= -cos(gapAngle)) and is entered from its fluid side.  Not accepted: an oblique hit
//    (corner), an open boundary (inlet / outlet / periodic / symmetry), no hit within the search length.  The ray goes
//    into the fluid, so the far side of a thin SOLID wall can never be the "opposite wall"; neighbouring triangles of
//    the same face do not qualify unless they really face the source (inside of a pipe).  CAD face centres are not
//    used.  When D / minSize < N the node is counted as "h_min prevents N cells" and the achievable D / minSize is
//    reported.  This control is independent of the boundary-layer gap compression.
//
// 6. Narrow face width [TERCIH].  A carrier triangle with an edge on a CAD curve whose opposite node lies on ANOTHER
//    CAD curve that does not touch the first one spans the face: its altitude w is a local face width;
//    h_width = max(minSize, w / narrowFaceCells).  Corner triangles (third node on the next curve) do not count.
// 7. Narrow-face band [MAT + TERCIH] (cfg narrowFaceSpread, off by default).  Without it the width request joins item 3
//    and spreads by item 4 at alpha = g - 1 over (h_around - h_width) / alpha along the surface (0.14 -> 1.5 at g 1.2:
//    6.8 length units, 13 elements).  With it the width is a separate source (narrowBand): strip size tied to the width
//    by an aspect A along the strip, return to the surrounding size within n elements on the neighbouring faces.
//    [KOD, measured] A > 1 on a concave strip with boundary layers: the columns of its two curves converge and cross
//    above ~ w / (2 tan(turn/2)); the transition-mode thickness follows the (longer) strip edges -> invalid prisms.
#ifndef PM_SURF_HPP
#define PM_SURF_HPP

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <map>
#include <numeric>
#include <queue>
#include <utility>
#include <vector>

namespace pmsf
{
struct V3
{
    double x = 0, y = 0, z = 0;
};
inline V3 operator+(const V3& a, const V3& b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator-(const V3& a, const V3& b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator*(double s, const V3& a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(const V3& a, const V3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 cross(const V3& a, const V3& b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline double norm(const V3& a) { return std::sqrt(dot(a, a)); }
inline V3 unit(const V3& a)
{
    const double m = norm(a);
    return m > 0 ? (1.0 / m) * a : V3{};
}
inline double comp(const V3& a, int k) { return k == 0 ? a.x : k == 1 ? a.y : a.z; }

constexpr double kNone = 1e300; // "no request"

// ------------------------------------------------------------------ circle relations [MAT]
inline double chordLength(double R, double thetaRad) { return 2.0 * R * std::sin(0.5 * thetaRad); }
inline double sagitta(double R, double thetaRad) { return R * (1.0 - std::cos(0.5 * thetaRad)); }
// chord angle of a chord of length h on a circle of radius R (h <= 2R)
inline double chordAngle(double R, double h) { return 2.0 * std::asin(std::min(1.0, h / (2.0 * R))); }
// [TERCIH] size asked by a curvature kappa (1/length) for the chord angle theta; kNone when flat or not finite
inline double curvatureSize(double kappa, double thetaRad)
{
    kappa = std::abs(kappa);
    if (!std::isfinite(kappa) || kappa <= 0) return kNone;
    return 2.0 * std::sin(0.5 * thetaRad) / kappa;
}

// ------------------------------------------------------------------ triangle helpers
inline V3 closestOnTriangle(const V3& p, const V3& a, const V3& b, const V3& c, double w[3])
{
    // Ericson, Real-Time Collision Detection 5.1.5; w: barycentric weights of the closest point
    const V3 ab = b - a, ac = c - a, ap = p - a;
    const double d1 = dot(ab, ap), d2 = dot(ac, ap);
    if (d1 <= 0 && d2 <= 0) return w[0] = 1, w[1] = 0, w[2] = 0, a;
    const V3 bp = p - b;
    const double d3 = dot(ab, bp), d4 = dot(ac, bp);
    if (d3 >= 0 && d4 <= d3) return w[0] = 0, w[1] = 1, w[2] = 0, b;
    const double vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0)
    {
        const double v = d1 / (d1 - d3);
        return w[0] = 1 - v, w[1] = v, w[2] = 0, a + v * ab;
    }
    const V3 cp = p - c;
    const double d5 = dot(ab, cp), d6 = dot(ac, cp);
    if (d6 >= 0 && d5 <= d6) return w[0] = 0, w[1] = 0, w[2] = 1, c;
    const double vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0)
    {
        const double t = d2 / (d2 - d6);
        return w[0] = 1 - t, w[1] = 0, w[2] = t, a + t * ac;
    }
    const double va = d3 * d6 - d5 * d4;
    if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0)
    {
        const double t = (d4 - d3) / ((d4 - d3) + (d5 - d6));
        return w[0] = 0, w[1] = 1 - t, w[2] = t, b + t * (c - b);
    }
    const double den = 1.0 / (va + vb + vc), v = vb * den, t = vc * den;
    return w[0] = 1 - v - t, w[1] = v, w[2] = t, a + v * ab + t * ac;
}
// triangle shape quality q = 4 sqrt(3) A / (l1^2 + l2^2 + l3^2)  (equilateral 1, degenerate 0) - same formula as
// tools/yuzey_olcum.py 'ucgen_kalite_q'
inline double triQuality(const V3& a, const V3& b, const V3& c)
{
    const double A = 0.5 * norm(cross(b - a, c - a));
    const double s = dot(b - a, b - a) + dot(c - b, c - b) + dot(a - c, a - c);
    return s > 0 ? 4.0 * std::sqrt(3.0) * A / s : 0.0;
}
inline double triMinAngleDeg(const V3& a, const V3& b, const V3& c)
{
    auto ang = [](const V3& p, const V3& q, const V3& r) {
        const V3 u = q - p, v = r - p;
        const double m = norm(u) * norm(v);
        return m > 0 ? std::acos(std::max(-1.0, std::min(1.0, dot(u, v) / m))) : 0.0;
    };
    return std::min({ang(a, b, c), ang(b, c, a), ang(c, a, b)}) * 180.0 / 3.14159265358979323846;
}

// ------------------------------------------------------------------ kd-tree over a subset of points (nearest)
struct PointTree
{
    const std::vector<V3>* pts = nullptr;
    std::vector<int> idx;
    void build(const std::vector<V3>& p, std::vector<int> subset)
    {
        pts = &p, idx = std::move(subset);
        if (!idx.empty()) rec(0, int(idx.size()), 0);
    }
    void rec(int a, int b, int d)
    {
        if (b - a <= 1) return;
        const int mid = (a + b) / 2, ax = d % 3;
        std::nth_element(idx.begin() + a, idx.begin() + mid, idx.begin() + b, [&](int i, int j) {
            const double ci = comp((*pts)[i], ax), cj = comp((*pts)[j], ax);
            return ci < cj || (ci == cj && i < j); // index tie-break: deterministic tree
        });
        rec(a, mid, d + 1), rec(mid + 1, b, d + 1);
    }
    int nearest(const V3& q) const
    {
        int best = -1;
        double bd = 1e300;
        search(0, int(idx.size()), 0, q, best, bd);
        return best;
    }
    void search(int a, int b, int d, const V3& q, int& best, double& bd) const
    {
        if (a >= b) return;
        const int mid = (a + b) / 2, ax = d % 3, i = idx[mid];
        const V3 e = (*pts)[i] - q;
        const double d2 = dot(e, e);
        if (d2 < bd || (d2 == bd && i < best)) bd = d2, best = i;
        const double dx = comp(q, ax) - comp((*pts)[i], ax);
        if (dx < 0)
        {
            search(a, mid, d + 1, q, best, bd);
            if (dx * dx <= bd) search(mid + 1, b, d + 1, q, best, bd);
        }
        else
        {
            search(mid + 1, b, d + 1, q, best, bd);
            if (dx * dx <= bd) search(a, mid, d + 1, q, best, bd);
        }
    }
};

// ------------------------------------------------------------------ carrier
struct Carrier
{
    std::vector<V3> x;                   // nodes
    std::vector<std::array<int, 3>> tri; // triangles (node indices)
    std::vector<int> triFace;            // CAD face id of every triangle
    std::vector<std::array<int, 2>> seg; // curve segments
    std::vector<int> segCurve;           // CAD curve id of every segment
    std::vector<std::pair<int, int>> link; // zero-length links (periodic node pairs)

    // built by finish()
    struct Entity
    {
        PointTree tree;
        std::vector<int> elems;                // triangles (faces) / segments (curves) of the entity
        std::vector<int> start, list;          // node -> elements of this entity (CSR over 'local' ids)
        std::map<int, int> local;              // node -> local id
    };
    std::map<int, Entity> face, curve;
    PointTree all;

    void finish()
    {
        face.clear(), curve.clear();
        for (size_t t = 0; t < tri.size(); ++t) face[triFace[t]].elems.push_back(int(t));
        for (size_t s = 0; s < seg.size(); ++s) curve[segCurve[s]].elems.push_back(int(s));
        auto fill = [&](Entity& e, int nv, const std::function<int(int, int)>& node) {
            std::vector<int> nodes;
            for (int el : e.elems)
                for (int k = 0; k < nv; ++k) nodes.push_back(node(el, k));
            std::sort(nodes.begin(), nodes.end());
            nodes.erase(std::unique(nodes.begin(), nodes.end()), nodes.end());
            for (size_t i = 0; i < nodes.size(); ++i) e.local[nodes[i]] = int(i);
            e.start.assign(nodes.size() + 1, 0);
            for (int el : e.elems)
                for (int k = 0; k < nv; ++k) e.start[e.local[node(el, k)] + 1]++;
            for (size_t i = 0; i < nodes.size(); ++i) e.start[i + 1] += e.start[i];
            e.list.resize(e.start.back());
            std::vector<int> pos(e.start.begin(), e.start.end() - 1);
            for (int el : e.elems)
                for (int k = 0; k < nv; ++k) e.list[pos[e.local[node(el, k)]]++] = el;
            e.tree.build(x, nodes);
        };
        for (auto& [id, e] : face) fill(e, 3, [&](int el, int k) { return tri[el][k]; });
        for (auto& [id, e] : curve) fill(e, 2, [&](int el, int k) { return seg[el][k]; });
        std::vector<int> ids(x.size());
        std::iota(ids.begin(), ids.end(), 0);
        all.build(x, ids);
    }

    // value of the nodal field h at point q of CAD face 'tag' (dim 2) or CAD curve 'tag' (dim 1); other dims or an
    // unknown entity: value of the nearest carrier node.  Read-only (safe for concurrent calls).
    double eval(const std::vector<double>& h, int dim, int tag, const V3& q) const
    {
        if (dim == 2)
        {
            auto it = face.find(tag);
            if (it != face.end() && !it->second.elems.empty()) return evalFace(it->second, h, q);
        }
        else if (dim == 1)
        {
            auto it = curve.find(tag);
            if (it != curve.end() && !it->second.elems.empty()) return evalCurve(it->second, h, q);
        }
        const int i = all.nearest(q);
        return i < 0 ? kNone : h[i];
    }
    double evalFace(const Entity& e, const std::vector<double>& h, const V3& q) const
    {
        const int n0 = e.tree.nearest(q);
        double bd = 1e300, val = h[n0];
        int bt = -1;
        auto ring = [&](int node) {
            const int l = e.local.at(node);
            for (int k = e.start[l]; k < e.start[l + 1]; ++k)
            {
                const int t = e.list[k];
                double w[3];
                const V3 c = closestOnTriangle(q, x[tri[t][0]], x[tri[t][1]], x[tri[t][2]], w);
                const V3 d = c - q;
                const double d2 = dot(d, d);
                if (d2 < bd || (d2 == bd && t < bt)) bd = d2, bt = t, val = w[0] * h[tri[t][0]] + w[1] * h[tri[t][1]] + w[2] * h[tri[t][2]];
            }
        };
        ring(n0);
        if (bt >= 0) // the containing triangle need not touch the nearest node: also look around the best triangle
        {
            const std::array<int, 3> t0 = tri[bt];
            for (int k = 0; k < 3; ++k)
                if (t0[k] != n0) ring(t0[k]);
        }
        return val;
    }
    double evalCurve(const Entity& e, const std::vector<double>& h, const V3& q) const
    {
        const int n0 = e.tree.nearest(q);
        double bd = 1e300, val = h[n0];
        int bs = -1;
        const int l = e.local.at(n0);
        for (int k = e.start[l]; k < e.start[l + 1]; ++k)
        {
            const int s = e.list[k];
            const V3 a = x[seg[s][0]], b = x[seg[s][1]], ab = b - a;
            const double L2 = dot(ab, ab);
            const double t = L2 > 0 ? std::max(0.0, std::min(1.0, dot(q - a, ab) / L2)) : 0.0;
            const V3 d = a + t * ab - q;
            const double d2 = dot(d, d);
            if (d2 < bd || (d2 == bd && s < bs)) bd = d2, bs = s, val = (1 - t) * h[seg[s][0]] + t * h[seg[s][1]];
        }
        return val;
    }
};

// ------------------------------------------------------------------ in-face growth limit  [MAT + TERCIH, item 4]
struct GrowthReport
{
    long reduced = 0;      // nodes whose value was reduced by the limit
    double maxSlopeBefore = 0, maxSlopeAfter = 0; // max over carrier edges of |h_a - h_b| / l_ab
    long edgesAbove = 0;   // carrier edges whose slope was above alpha before the limit
};
// h(v) <- min(h(v), h(u) + alpha l_uv) to convergence (Dijkstra; deterministic: ties by node index).  Values only fall.
inline GrowthReport limitGrowth(const Carrier& c, std::vector<double>& h, double alpha)
{
    GrowthReport rep;
    const int n = int(c.x.size());
    std::vector<std::pair<int, int>> edges;
    for (auto& t : c.tri)
        for (int k = 0; k < 3; ++k) edges.push_back(std::minmax(t[k], t[(k + 1) % 3]));
    for (auto& s : c.seg) edges.push_back(std::minmax(s[0], s[1]));
    std::sort(edges.begin(), edges.end());
    edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
    auto slopeMax = [&](long* above) {
        double m = 0;
        for (auto& [a, b] : edges)
        {
            const double l = norm(c.x[a] - c.x[b]);
            if (l <= 0 || h[a] >= kNone || h[b] >= kNone) continue;
            const double s = std::abs(h[a] - h[b]) / l;
            m = std::max(m, s);
            if (above && s > alpha * (1 + 1e-9) + 1e-12) ++*above;
        }
        return m;
    };
    rep.maxSlopeBefore = slopeMax(&rep.edgesAbove);
    std::vector<int> start(n + 1, 0), adj;
    std::vector<double> len;
    const size_t nE = edges.size();
    for (auto& [a, b] : edges) start[a + 1]++, start[b + 1]++;
    for (auto& [a, b] : c.link) start[a + 1]++, start[b + 1]++;
    for (int i = 0; i < n; ++i) start[i + 1] += start[i];
    adj.resize(start[n]), len.resize(start[n]);
    std::vector<int> pos(start.begin(), start.end() - 1);
    for (size_t e = 0; e < nE; ++e)
    {
        const int a = edges[e].first, b = edges[e].second;
        const double l = norm(c.x[a] - c.x[b]);
        adj[pos[a]] = b, len[pos[a]++] = l, adj[pos[b]] = a, len[pos[b]++] = l;
    }
    for (auto& [a, b] : c.link) adj[pos[a]] = b, len[pos[a]++] = 0, adj[pos[b]] = a, len[pos[b]++] = 0;
    const std::vector<double> h0 = h;
    typedef std::pair<double, int> Q;
    std::priority_queue<Q, std::vector<Q>, std::greater<Q>> pq;
    for (int i = 0; i < n; ++i)
        if (h[i] < kNone) pq.push({h[i], i});
    while (!pq.empty())
    {
        const auto [hv, v] = pq.top();
        pq.pop();
        if (hv > h[v]) continue;
        for (int k = start[v]; k < start[v + 1]; ++k)
        {
            const int u = adj[k];
            const double cand = hv + alpha * len[k];
            if (cand < h[u]) h[u] = cand, pq.push({cand, u});
        }
    }
    for (int i = 0; i < n; ++i) rep.reduced += h[i] < h0[i];
    rep.maxSlopeAfter = slopeMax(nullptr);
    return rep;
}

// ------------------------------------------------------------------ narrow-face band  [MAT + TERCIH, item 7]
// Growth of a set of sources with their OWN slope: h(v) <- h(u) + alpha(u) l_uv, alpha travelling with the value
// (Dijkstra by value, ties by node index; the label of a node keeps the slope of the source that reached it first
// with the smallest value).  h: source values (kNone elsewhere), filled on every node reachable along the carrier
// graph (curve segments, triangle edges, zero-length periodic links); alpha: slope of every source node (ignored
// elsewhere, overwritten by the travelling slope).  [MAT] A linear size h0 + a d meshed with elements following the
// field gives a geometric element sequence of ratio 1 + a, so a slope a = g_s - 1 means "growth ratio g_s per cell".
// [KOD] With equal slopes this is limitGrowth exactly; with different slopes the result is an upper envelope that is
// reached by a path from one source with that source's slope (not necessarily the minimum over all sources): the
// largest edge slope of the result is <= max alpha.  Values only fall below the source values (never enlarged).
inline void growBand(const Carrier& c, std::vector<double>& h, std::vector<double>& alpha)
{
    const int n = int(c.x.size());
    std::vector<std::pair<int, int>> edges;
    for (auto& t : c.tri)
        for (int k = 0; k < 3; ++k) edges.push_back(std::minmax(t[k], t[(k + 1) % 3]));
    for (auto& s : c.seg) edges.push_back(std::minmax(s[0], s[1]));
    std::sort(edges.begin(), edges.end());
    edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
    std::vector<int> start(n + 1, 0), adj;
    std::vector<double> len;
    for (auto& [a, b] : edges) start[a + 1]++, start[b + 1]++;
    for (auto& [a, b] : c.link) start[a + 1]++, start[b + 1]++;
    for (int i = 0; i < n; ++i) start[i + 1] += start[i];
    adj.resize(start[n]), len.resize(start[n]);
    std::vector<int> pos(start.begin(), start.end() - 1);
    for (auto& [a, b] : edges)
    {
        const double l = norm(c.x[a] - c.x[b]);
        adj[pos[a]] = b, len[pos[a]++] = l, adj[pos[b]] = a, len[pos[b]++] = l;
    }
    for (auto& [a, b] : c.link) adj[pos[a]] = b, len[pos[a]++] = 0, adj[pos[b]] = a, len[pos[b]++] = 0;
    typedef std::pair<double, int> Q;
    std::priority_queue<Q, std::vector<Q>, std::greater<Q>> pq;
    for (int i = 0; i < n; ++i)
        if (h[i] < kNone) pq.push({h[i], i});
    while (!pq.empty())
    {
        const auto [hv, v] = pq.top();
        pq.pop();
        if (hv > h[v]) continue;
        for (int k = start[v]; k < start[v + 1]; ++k)
        {
            const int u = adj[k];
            const double cand = hv + alpha[v] * len[k];
            if (cand < h[u]) h[u] = cand, alpha[u] = alpha[v], pq.push({cand, u});
        }
    }
}

// [TERCIH] narrowFaceSpread: the size asked by a narrow face (width w, N cells across) stays on that face and its
// curves and returns to the size the rest of the surface asks for within 'cells' elements on the neighbouring faces.
//   strip size     h_s = max(hMin, min(hBase(s), A w / N))  when N < 2 (one element across an isotropic mesher can only
//                  give one row: the length ALONG the strip is tied to the width by the aspect A, <= A, instead of w);
//                  h_s = max(hMin, min(hBase(s), w / N))     when N >= 2 (N rows across need h <= w / N)
//   growth ratio   g_s = clamp((hBase(s) / h_s)^(1 / cells), gBase, gMax): the geometric sequence h_s g_s^k reaches
//                  hBase(s) after 'cells' elements [MAT]; never below the in-face growth gBase, never above gMax
//   result         h = min(hBase, band) with band = growBand(sources h_s, slopes g_s - 1)
// hBase: the field of every other request after the in-face growth limit (limitGrowth).  wNode: local width (kNone
// where the node is not on a spanning triangle).  Every curve node keeps one value for both faces (carrier rule 1), so
// the 1-D mesh of a strip curve is the same for the strip and its neighbour.
struct BandResult
{
    long sources = 0, reduced = 0, aspectNodes = 0; // source nodes, nodes below hBase after the band, sources sized by A w / N
    double hsMin = kNone, hsMax = 0, gMin = kNone, gMax = 0;
};
inline BandResult narrowBand(const Carrier& c, std::vector<double>& h, const std::vector<double>& wNode, double cellsAcross, double aspect,
                             int cells, double gBase, double gMax, double hMin)
{
    BandResult r;
    const size_t n = c.x.size();
    std::vector<double> band(n, kNone), alpha(n, 0.0);
    for (size_t i = 0; i < n; ++i)
    {
        if (wNode[i] >= kNone) continue;
        const bool aniso = cellsAcross < 2;
        const double want = (aniso ? aspect : 1.0) * wNode[i] / cellsAcross;
        const double hs = std::max(hMin, std::min(h[i], want));
        r.aspectNodes += aniso && want < h[i];
        double g = gBase;
        if (cells > 0 && h[i] > hs) g = std::pow(h[i] / hs, 1.0 / cells);
        g = std::max(gBase, std::min(gMax, g));
        band[i] = hs, alpha[i] = g - 1.0;
        ++r.sources;
        r.hsMin = std::min(r.hsMin, hs), r.hsMax = std::max(r.hsMax, hs), r.gMin = std::min(r.gMin, g), r.gMax = std::max(r.gMax, g);
    }
    growBand(c, band, alpha);
    for (size_t i = 0; i < n; ++i)
        if (band[i] < h[i]) h[i] = band[i], ++r.reduced;
    return r;
}

// ------------------------------------------------------------------ BVH with ray queries
struct TriBvh
{
    const std::vector<V3>* x = nullptr;
    const std::vector<std::array<int, 3>>* tri = nullptr;
    struct Node
    {
        V3 lo, hi;
        int left = -1, right = -1, first = 0, count = 0;
    };
    std::vector<Node> nodes;
    std::vector<int> order;
    void build(const std::vector<V3>& pts, const std::vector<std::array<int, 3>>& tris)
    {
        x = &pts, tri = &tris;
        order.resize(tris.size());
        std::iota(order.begin(), order.end(), 0);
        nodes.clear();
        if (!tris.empty()) rec(0, int(tris.size()));
    }
    V3 cen(int t) const { return (1.0 / 3.0) * ((*x)[(*tri)[t][0]] + (*x)[(*tri)[t][1]] + (*x)[(*tri)[t][2]]); }
    int rec(int a, int b)
    {
        const int id = int(nodes.size());
        nodes.push_back({});
        V3 lo{1e300, 1e300, 1e300}, hi{-1e300, -1e300, -1e300}, clo = lo, chi = hi;
        for (int i = a; i < b; ++i)
        {
            for (int k = 0; k < 3; ++k)
            {
                const V3& p = (*x)[(*tri)[order[i]][k]];
                lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)};
                hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)};
            }
            const V3 c = cen(order[i]);
            clo = {std::min(clo.x, c.x), std::min(clo.y, c.y), std::min(clo.z, c.z)};
            chi = {std::max(chi.x, c.x), std::max(chi.y, c.y), std::max(chi.z, c.z)};
        }
        nodes[id].lo = lo, nodes[id].hi = hi;
        if (b - a <= 4)
        {
            nodes[id].first = a, nodes[id].count = b - a;
            return id;
        }
        const V3 e = chi - clo;
        const int ax = e.x >= e.y && e.x >= e.z ? 0 : e.y >= e.z ? 1 : 2, mid = (a + b) / 2;
        std::nth_element(order.begin() + a, order.begin() + mid, order.begin() + b, [&](int i, int j) {
            const double ci = comp(cen(i), ax), cj = comp(cen(j), ax);
            return ci < cj || (ci == cj && i < j);
        });
        const int l = rec(a, mid), r = rec(mid, b);
        nodes[id].left = l, nodes[id].right = r;
        return id;
    }
    static bool boxHit(const V3& lo, const V3& hi, const V3& o, const V3& inv, double tmax)
    {
        double t0 = 0, t1 = tmax;
        for (int k = 0; k < 3; ++k)
        {
            double a = (comp(lo, k) - comp(o, k)) * comp(inv, k), b = (comp(hi, k) - comp(o, k)) * comp(inv, k);
            if (a > b) std::swap(a, b);
            if (!(a <= t1 && b >= t0)) return false; // also rejects NaN (0 * inf)
            t0 = std::max(t0, a), t1 = std::min(t1, b);
        }
        return true;
    }
    // Moeller-Trumbore; returns t (> 0) or -1
    static double rayTri(const V3& o, const V3& d, const V3& a, const V3& b, const V3& c)
    {
        const V3 e1 = b - a, e2 = c - a, p = cross(d, e2);
        const double det = dot(e1, p);
        if (std::abs(det) < 1e-300) return -1;
        const double inv = 1.0 / det;
        const V3 s = o - a;
        const double u = dot(s, p) * inv;
        if (u < 0 || u > 1) return -1;
        const V3 q = cross(s, e1);
        const double v = dot(d, q) * inv;
        if (v < 0 || u + v > 1) return -1;
        const double t = dot(e2, q) * inv;
        return t > 0 ? t : -1;
    }
    // first hit with t in (tmin, tmax), skipping triangle 'skip'; returns triangle or -1 (ties: smaller index)
    int first(const V3& o, const V3& d, double tmin, double tmax, int skip, double& tHit) const
    {
        int best = -1;
        tHit = tmax;
        if (nodes.empty()) return -1;
        const V3 inv{1.0 / d.x, 1.0 / d.y, 1.0 / d.z};
        std::vector<int> stack{0};
        while (!stack.empty())
        {
            const Node& n = nodes[stack.back()];
            stack.pop_back();
            if (!boxHit(n.lo, n.hi, o, inv, tHit)) continue;
            if (n.left < 0)
            {
                for (int i = n.first; i < n.first + n.count; ++i)
                {
                    const int t = order[i];
                    if (t == skip) continue;
                    const double s = rayTri(o, d, (*x)[(*tri)[t][0]], (*x)[(*tri)[t][1]], (*x)[(*tri)[t][2]]);
                    if (s > tmin && (s < tHit || (s == tHit && t < best))) tHit = s, best = t;
                }
            }
            else
                stack.push_back(n.left), stack.push_back(n.right);
        }
        return best;
    }
    // number of triangles crossed by the ray (t > tmin), skipping 'skip'
    int count(const V3& o, const V3& d, double tmin, int skip) const
    {
        int c = 0;
        if (nodes.empty()) return 0;
        const V3 inv{1.0 / d.x, 1.0 / d.y, 1.0 / d.z};
        std::vector<int> stack{0};
        while (!stack.empty())
        {
            const Node& n = nodes[stack.back()];
            stack.pop_back();
            if (!boxHit(n.lo, n.hi, o, inv, 1e300)) continue;
            if (n.left < 0)
            {
                for (int i = n.first; i < n.first + n.count; ++i)
                    if (order[i] != skip && rayTri(o, d, (*x)[(*tri)[order[i]][0]], (*x)[(*tri)[order[i]][1]], (*x)[(*tri)[order[i]][2]]) > tmin) ++c;
            }
            else
                stack.push_back(n.left), stack.push_back(n.right);
        }
        return c;
    }
};

// Sign s_F per CAD face such that s_F * (geometric normal of the face's triangles) points INTO THE FLUID (the meshed
// volume).  [MAT] A ray leaving a closed surface from a point on it crosses the surface an odd number of times when it
// starts into the enclosed volume.  Three triangles per face vote (the triangles of one CAD face share an orientation);
// the ray direction is tilted by a fixed small amount so that it does not run along mesh edges of flat neighbours.
inline std::map<int, int> fluidSideSigns(const Carrier& c, const TriBvh& bvh)
{
    std::map<int, std::vector<int>> byFace;
    for (size_t t = 0; t < c.tri.size(); ++t) byFace[c.triFace[t]].push_back(int(t));
    std::map<int, int> sign;
    for (auto& [f, ts] : byFace)
    {
        int vote = 0;
        const size_t n = ts.size();
        for (size_t s : {n / 2, n / 4, (3 * n) / 4, size_t(0), n - 1})
        {
            const int t = ts[std::min(s, n - 1)];
            const V3 a = c.x[c.tri[t][0]], b = c.x[c.tri[t][1]], cc = c.x[c.tri[t][2]];
            const V3 nrm = unit(cross(b - a, cc - a));
            if (norm(nrm) == 0) continue;
            const V3 e = unit(b - a), g = cross(nrm, e);
            const V3 d = unit(nrm + 0.0137 * e + 0.0071 * g); // fixed tilt (deterministic)
            const V3 o = (1.0 / 3.0) * (a + b + cc);
            vote += bvh.count(o, d, 0.0, t) % 2 ? 1 : -1;
        }
        sign[f] = vote >= 0 ? 1 : -1;
    }
    return sign;
}

// ------------------------------------------------------------------ proximity  [TERCIH, item 5]
enum ProxClass { PROX_NONE = 0, PROX_OPPOSITE = 1, PROX_OBLIQUE = 2, PROX_OPEN = 3, PROX_INVALID = 4, PROX_NOT_SOURCE = 5 };
struct ProxOptions
{
    double cells = 3;          // N: target number of surface-size lengths across the gap
    double cosAngle = 0.70710678118654752; // cos(gapAngle): the two fluid normals must be at least this opposed
    double dMax = 1e300;       // search length
    double hMin = 0;           // minSize
};
struct ProxResult
{
    std::vector<double> hNode; // kNone: no request
    std::vector<double> triD;  // accepted D per triangle (kNone otherwise)
    std::vector<int> triClass, triHit;
    long nSource = 0, nClass[6] = {0, 0, 0, 0, 0, 0};
    long nodesRequested = 0, nodesHminBound = 0; // nodes with a request / nodes where D / N < hMin
    double dMin = kNone, cellsAtHminMin = kNone; // smallest accepted D; smallest D / hMin among the h_min-bound nodes
    std::vector<double> nodeD; // smallest accepted D seen by the node (kNone)
};
// wall[t]: triangle belongs to a wall patch in scope (source and valid target); open boundaries are all other triangles.
// sign: fluid-side sign per CAD face (fluidSideSigns).
inline ProxResult proximity(const Carrier& c, const TriBvh& bvh, const std::map<int, int>& sign, const std::vector<char>& source,
                            const std::vector<char>& wall, const ProxOptions& o)
{
    ProxResult r;
    const size_t nT = c.tri.size();
    r.hNode.assign(c.x.size(), kNone), r.nodeD.assign(c.x.size(), kNone);
    r.triD.assign(nT, kNone), r.triClass.assign(nT, PROX_NOT_SOURCE), r.triHit.assign(nT, -1);
    auto fluidNormal = [&](int t) {
        const V3 a = c.x[c.tri[t][0]], b = c.x[c.tri[t][1]], cc = c.x[c.tri[t][2]];
        return double(sign.at(c.triFace[t])) * unit(cross(b - a, cc - a));
    };
    for (size_t t = 0; t < nT; ++t)
    {
        if (!source[t]) continue;
        const V3 n = fluidNormal(int(t));
        if (norm(n) == 0) continue;
        ++r.nSource;
        const V3 o3 = (1.0 / 3.0) * (c.x[c.tri[t][0]] + c.x[c.tri[t][1]] + c.x[c.tri[t][2]]);
        double D;
        const int hit = bvh.first(o3, n, 0.0, o.dMax, int(t), D);
        int cls = PROX_NONE;
        if (hit >= 0)
        {
            const double nm = dot(n, fluidNormal(hit));
            if (nm >= 0) cls = PROX_INVALID;        // the ray enters the target from its solid side (orientation defect)
            else if (!wall[hit]) cls = PROX_OPEN;   // inlet / outlet / periodic / symmetry: not a wall gap
            else if (nm <= -o.cosAngle) cls = PROX_OPPOSITE;
            else cls = PROX_OBLIQUE;                // corner / inclined wall: not counted as a gap
        }
        r.triClass[t] = cls, r.triHit[t] = hit;
        r.nClass[cls]++;
        if (cls != PROX_OPPOSITE) continue;
        r.triD[t] = D;
        r.dMin = std::min(r.dMin, D);
        for (int k = 0; k < 3; ++k) r.nodeD[c.tri[t][k]] = std::min(r.nodeD[c.tri[t][k]], D);
    }
    for (size_t i = 0; i < c.x.size(); ++i)
    {
        if (r.nodeD[i] >= kNone) continue;
        ++r.nodesRequested;
        const double want = r.nodeD[i] / o.cells;
        if (want < o.hMin) ++r.nodesHminBound, r.cellsAtHminMin = std::min(r.cellsAtHminMin, r.nodeD[i] / o.hMin);
        r.hNode[i] = std::max(o.hMin, want);
    }
    return r;
}

// ------------------------------------------------------------------ narrow face width  [TERCIH, item 6]
struct WidthResult
{
    std::vector<double> hNode;
    std::vector<double> wNode; // local width at the node (kNone: not on a spanning triangle)
    long nTri = 0, nodesRequested = 0, nodesHminBound = 0;
    double wMin = kNone;
};
// onBoundary[i]: carrier node i lies on a CAD curve or CAD vertex.  A triangle with an edge that is a curve segment
// and whose opposite node is on the boundary too spans its face; altitude = local width.
inline WidthResult narrowWidth(const Carrier& c, const std::vector<char>& onBoundary, double cells, double hMin)
{
    WidthResult r;
    r.hNode.assign(c.x.size(), kNone);
    std::map<std::pair<int, int>, int> segCurve; // segment -> CAD curve
    std::vector<std::vector<int>> nodeCurves(c.x.size());
    for (size_t s = 0; s < c.seg.size(); ++s)
    {
        segCurve[std::minmax(c.seg[s][0], c.seg[s][1])] = c.segCurve[s];
        for (int k = 0; k < 2; ++k)
        {
            auto& v = nodeCurves[c.seg[s][k]];
            if (std::find(v.begin(), v.end(), c.segCurve[s]) == v.end()) v.push_back(c.segCurve[s]);
        }
    }
    std::vector<std::pair<int, int>> touch; // pairs of curves sharing a node (including a curve with itself)
    for (auto& v : nodeCurves)
        for (int a : v)
            for (int b : v) touch.push_back({a, b});
    std::sort(touch.begin(), touch.end());
    touch.erase(std::unique(touch.begin(), touch.end()), touch.end());
    std::vector<double> wNode(c.x.size(), kNone);
    for (size_t t = 0; t < c.tri.size(); ++t)
    {
        double w = kNone;
        for (int k = 0; k < 3; ++k)
        {
            const int a = c.tri[t][k], b = c.tri[t][(k + 1) % 3], o = c.tri[t][(k + 2) % 3];
            if (!onBoundary[o]) continue;
            auto it = segCurve.find(std::minmax(a, b));
            if (it == segCurve.end()) continue;
            // the opposite node must lie on a curve that does not touch the curve of the edge: a corner triangle
            // (edge on one curve, third node on the next curve around the corner) is not a width
            bool far = !nodeCurves[o].empty();
            for (int co : nodeCurves[o]) far = far && !std::binary_search(touch.begin(), touch.end(), std::make_pair(it->second, co));
            if (!far) continue;
            const double l = norm(c.x[b] - c.x[a]);
            if (l > 0) w = std::min(w, norm(cross(c.x[b] - c.x[a], c.x[o] - c.x[a])) / l);
        }
        if (w >= kNone) continue;
        ++r.nTri;
        r.wMin = std::min(r.wMin, w);
        for (int k = 0; k < 3; ++k) wNode[c.tri[t][k]] = std::min(wNode[c.tri[t][k]], w);
    }
    for (size_t i = 0; i < c.x.size(); ++i)
        if (wNode[i] < kNone)
        {
            ++r.nodesRequested;
            if (wNode[i] / cells < hMin) ++r.nodesHminBound;
            r.hNode[i] = std::max(hMin, wNode[i] / cells);
        }
    r.wNode = std::move(wNode);
    return r;
}

// ------------------------------------------------------------------ feature-edge classification of the wall surface
// [KOD] One decision per ORIGINAL surface edge, taken on the surface the CAD describes (before any layer lifts it).
// For an edge e shared by the triangles t0, t1:
//   patchDiffer = triPatch[t0] != triPatch[t1]
//   byAngle     = the two normals differ by more than featureAngle
//   faceDiffer  = triFace[t0] != triFace[t1]            (CAD face ids; a label < 0 never differs)
//   needle      = t0 or t1 spans its CAD face as a needle at e: its far node lies on the border of its CAD face
//                 (the triangles at that node carry >= 2 CAD face ids) AND height(far node, e) < needleRatio * |e|
//                 (|e| = 0 counts as a needle).  The face is narrower there than a quarter of the mesh size: it cannot
//                 hold a cell row, the unresolved part joins its neighbour.
//   cad         = cadFeatures && faceDiffer && !patchDiffer && !byAngle && !needle     (the CAD face rule)
//   feature     = patchDiffer || byAngle || cad
// The CAD face rule has no angle threshold: tangent CAD seams between two faces are features too, a seam of ONE face
// (cylinder / profile / periodic parameter seam: the same face on both sides) is not.  The needle guard is only ever
// applied to the CAD face rule (an edge that is a feature by patch or angle stays one: cadFeatures off == v33.1).
// The decision is local and sequential (independent of threads and of node numbering).  This is the same set the
// boundary-layer generator reads on the wall (pm_bl.hpp nodeRing, bl::Params::featureEdges), so the wall and the dual
// see the same edges.  The CAD curve id (or -1) travels with the edge for the log only; the rule never reads it.
inline uint64_t edgeKey(int a, int b) { return a < b ? (uint64_t(uint32_t(a)) << 32) | uint32_t(b) : (uint64_t(uint32_t(b)) << 32) | uint32_t(a); }
struct EdgeClass
{
    int a = -1, b = -1, curve = -1; // nodes (a < b), CAD curve id (-1: none known)
    char feature = 0, patchDiffer = 0;
    double angleDeg = 0;            // angle between the two triangle normals
    char faceDiffer = 0, cad = 0, needle = 0; // cad: a feature by the CAD face rule only; needle: left out by the needle guard
};
struct EdgeClassOptions
{
    double featureAngleDeg = 40;
    bool cadFeatures = false;  // the CAD face rule ('cadFeatures on'); false: v33.1 decision
    double needleRatio = 0.25; // needle guard: height / edge below this (internal constant, not a user setting)
};
struct EdgeClassResult
{
    std::vector<EdgeClass> edges; // sorted by (a, b)
    long nFeature = 0, nPatch = 0, nAngle = 0, nOnCurve = 0, nCurveFeature = 0, nCurveSmooth = 0, nInteriorAngle = 0, nNonManifold = 0;
    long nFaceDiffer = 0, nCad = 0, nNeedle = 0; // CAD face border edges (any class); features by the CAD face rule; left out by the needle guard
};
template <class Vec, class CurveMap>
inline EdgeClassResult classifyEdges(const std::vector<Vec>& x, const std::vector<std::array<int, 3>>& tri, const std::vector<int>& triPatch,
                                     const std::vector<int>& triFace, const CurveMap& curveOf, const EdgeClassOptions& o)
{
    EdgeClassResult r;
    struct Half
    {
        uint64_t key;
        int t, e;
    };
    std::vector<Half> hs;
    hs.reserve(3 * tri.size());
    for (size_t t = 0; t < tri.size(); ++t)
        for (int e = 0; e < 3; ++e) hs.push_back({edgeKey(tri[t][e], tri[t][(e + 1) % 3]), int(t), e});
    std::sort(hs.begin(), hs.end(), [](const Half& p, const Half& q) { return p.key < q.key || (p.key == q.key && p.t < q.t); });
    // CAD face border nodes (needle guard): the smallest and largest face id (>= 0) of the triangles at each node
    std::vector<int> fLo, fHi;
    if (o.cadFeatures)
    {
        fLo.assign(x.size(), INT32_MAX), fHi.assign(x.size(), -1);
        for (size_t t = 0; t < tri.size(); ++t)
            if (triFace[t] >= 0)
                for (int v : tri[t]) fLo[v] = std::min(fLo[v], triFace[t]), fHi[v] = std::max(fHi[v], triFace[t]);
    }
    auto onFaceBorder = [&](int v) { return fHi[v] >= 0 && fLo[v] != fHi[v]; };
    const double cosF = std::cos(o.featureAngleDeg * 3.14159265358979323846 / 180.0);
    auto P = [&](int i) { return V3{x[i].x, x[i].y, x[i].z}; };
    for (size_t i = 0; i < hs.size();)
    {
        size_t j = i;
        while (j < hs.size() && hs[j].key == hs[i].key) ++j;
        if (j - i != 2)
        {
            ++r.nNonManifold;
            i = j;
            continue;
        }
        EdgeClass c;
        c.a = int(hs[i].key >> 32), c.b = int(hs[i].key & 0xffffffffu);
        const int t0 = hs[i].t, t1 = hs[i + 1].t;
        const int io0 = tri[t0][(hs[i].e + 2) % 3], io1 = tri[t1][(hs[i + 1].e + 2) % 3];
        const V3 pa = P(c.a), pb = P(c.b), o0 = P(io0), o1 = P(io1);
        // normals made consistent through the shared edge (independent of the stored orientation)
        const V3 n0 = cross(pb - pa, o0 - pa), n1 = cross(o1 - pa, pb - pa);
        const double m = norm(n0) * norm(n1), d = m > 0 ? dot(n0, n1) / m : 1.0;
        c.angleDeg = std::acos(std::max(-1.0, std::min(1.0, d))) * 180.0 / 3.14159265358979323846;
        c.patchDiffer = triPatch[t0] != triPatch[t1];
        const bool byAngle = d < cosF;
        c.faceDiffer = triFace[t0] >= 0 && triFace[t1] >= 0 && triFace[t0] != triFace[t1];
        if (o.cadFeatures && c.faceDiffer && !c.patchDiffer && !byAngle)
        {
            // height of the far node over e = |n| / |e|; needle when height < ratio * |e|, i.e. |n| < ratio * |e|^2
            const double le2 = dot(pb - pa, pb - pa), lim = o.needleRatio * le2;
            c.needle = le2 <= 0 || (onFaceBorder(io0) && norm(n0) < lim) || (onFaceBorder(io1) && norm(n1) < lim);
            c.cad = !c.needle;
        }
        c.feature = c.patchDiffer || byAngle || c.cad;
        auto it = curveOf.find(hs[i].key);
        c.curve = it == curveOf.end() ? -1 : int(it->second);
        r.nFeature += c.feature, r.nPatch += c.patchDiffer, r.nAngle += !c.patchDiffer && byAngle;
        r.nFaceDiffer += c.faceDiffer, r.nCad += c.cad, r.nNeedle += c.needle;
        if (c.curve >= 0) ++r.nOnCurve, r.nCurveFeature += c.feature, r.nCurveSmooth += !c.feature;
        else r.nInteriorAngle += c.feature && !c.cad; // patch / angle features off any known CAD curve
        r.edges.push_back(c);
        i = j;
    }
    return r;
}
// v33.1 signature: angle + patch rule only (cadFeatures off), field by field the v33.1 result
template <class Vec, class CurveMap>
inline EdgeClassResult classifyEdges(const std::vector<Vec>& x, const std::vector<std::array<int, 3>>& tri, const std::vector<int>& triPatch,
                                     const std::vector<int>& triFace, const CurveMap& curveOf, double featureAngleDeg)
{
    EdgeClassOptions o;
    o.featureAngleDeg = featureAngleDeg, o.cadFeatures = false;
    return classifyEdges(x, tri, triPatch, triFace, curveOf, o);
}
// the feature edges of a classification as sorted pmsf::edgeKey (bl::Params::featureEdges, wall / cap feature lists)
inline std::vector<uint64_t> featureKeys(const EdgeClassResult& r)
{
    std::vector<uint64_t> k;
    for (const EdgeClass& c : r.edges)
        if (c.feature) k.push_back(edgeKey(c.a, c.b));
    std::sort(k.begin(), k.end()); // already sorted by (a, b); kept explicit for callers that rely on it
    return k;
}

// ------------------------------------------------------------------ CAD-constrained node regularisation  [TERCIH]
// Runs on the final surface triangles BEFORE the boundary layer exists (no column has to be rebuilt).
//   node on a CAD face (dim 2)  : moves towards the mean of its ring, tangentially (normal component removed), then is
//                                 projected onto ITS OWN CAD face (never onto another face)
//   node on a CAD curve (dim 1) : moves towards the midpoint of its two neighbours on the curve, projected onto ITS curve
//   CAD vertex (dim 0), frozen  : fixed (frozen: periodic sides, so that the two sides stay images of each other)
// A candidate is ROLLED BACK (counted by reason) when
//   projection : the CAD projection fails or lands farther from the candidate than the step itself
//   inverted   : an incident triangle turns by more than maxTurnDeg against its previous normal (includes inversion)
//   zero area  : an incident triangle area falls below 1e-12 * (ring edge)^2
//   short edge : an incident edge becomes shorter than minEdgeFrac * the shortest incident edge before the move
//   deviation  : (curved faces) the largest distance of the incident triangle centroids to the CAD grows above
//                max(previous, devFrac * ring edge)
//   no gain    : the worst incident triangle quality does not improve by the relative gain minGain (this also means no
//                neighbour is damaged: every triangle touched by the move is in the test)
// [MAT] A move that keeps every incident triangle within maxTurnDeg of its previous normal and keeps the node on its
// CAD entity changes the surface only inside the node's ring; a self-intersection would need another part of the
// surface closer than the ring size, which this test does not see (limit, documented).
struct ImproveOptions
{
    int sweeps = 5;
    double minGain = 0.01, relax = 1.0, maxTurnDeg = 20, minEdgeFrac = 0.5, devFrac = 0.02;
};
struct ImproveReport
{
    long candidates = 0, moved = 0, rejProjection = 0, rejInverted = 0, rejZeroArea = 0, rejShortEdge = 0, rejDeviation = 0, rejNoGain = 0;
    long fixedVertex = 0, frozen = 0, movedFace = 0, movedCurve = 0;
    double qMinBefore = 0, qMinAfter = 0, qP5Before = 0, qP5After = 0, maxMove = 0;
    int sweepsDone = 0;
};
// project(dim, tag, p): closest point on the CAD entity (false: failed).  deviation(tag, p): distance of p to CAD
// face 'tag' (negative: not available / planar face -> the deviation test is skipped for that triangle).
inline ImproveReport improveSurface(std::vector<V3>& x, const std::vector<std::array<int, 3>>& tri, const std::vector<int>& triFace,
                                    const std::vector<std::array<int, 2>>& seg, const std::vector<int>& nodeDim, const std::vector<int>& nodeTag,
                                    const std::vector<char>& frozen, const std::function<bool(int, int, V3&)>& project,
                                    const std::function<double(int, const V3&)>& deviation, const ImproveOptions& o)
{
    ImproveReport r;
    const int n = int(x.size());
    std::vector<int> start(n + 1, 0), list;
    for (auto& t : tri)
        for (int k = 0; k < 3; ++k) start[t[k] + 1]++;
    for (int i = 0; i < n; ++i) start[i + 1] += start[i];
    list.resize(start[n]);
    {
        std::vector<int> pos(start.begin(), start.end() - 1);
        for (size_t t = 0; t < tri.size(); ++t)
            for (int k = 0; k < 3; ++k) list[pos[tri[t][k]]++] = int(t);
    }
    std::vector<std::vector<int>> curveNb(n);
    for (auto& s : seg) curveNb[s[0]].push_back(s[1]), curveNb[s[1]].push_back(s[0]);
    auto quality = [&](int t) { return triQuality(x[tri[t][0]], x[tri[t][1]], x[tri[t][2]]); };
    auto stats = [&](double& qmin, double& qp5) {
        std::vector<double> q(tri.size());
        for (size_t t = 0; t < tri.size(); ++t) q[t] = quality(int(t));
        std::sort(q.begin(), q.end());
        qmin = q.empty() ? 0 : q.front(), qp5 = q.empty() ? 0 : q[size_t(0.05 * (q.size() - 1))];
    };
    stats(r.qMinBefore, r.qP5Before);
    const double cosTurn = std::cos(o.maxTurnDeg * 3.14159265358979323846 / 180.0);
    for (int i = 0; i < n; ++i) r.fixedVertex += nodeDim[i] == 0, r.frozen += nodeDim[i] != 0 && frozen[i];
    for (int sweep = 0; sweep < o.sweeps; ++sweep)
    {
        long movedNow = 0;
        for (int v = 0; v < n; ++v)
        {
            if (nodeDim[v] == 0 || frozen[v] || start[v] == start[v + 1]) continue;
            V3 target{};
            if (nodeDim[v] == 2)
            {
                std::vector<int> nb;
                V3 nrm{};
                for (int k = start[v]; k < start[v + 1]; ++k)
                {
                    const auto& t = tri[list[k]];
                    nrm = nrm + cross(x[t[1]] - x[t[0]], x[t[2]] - x[t[0]]);
                    for (int j = 0; j < 3; ++j)
                        if (t[j] != v) nb.push_back(t[j]);
                }
                std::sort(nb.begin(), nb.end());
                nb.erase(std::unique(nb.begin(), nb.end()), nb.end());
                V3 c{};
                for (int u : nb) c = c + x[u];
                c = (1.0 / nb.size()) * c;
                V3 step = o.relax * (c - x[v]);
                const V3 nu = unit(nrm);
                step = step - dot(step, nu) * nu; // tangential motion
                target = x[v] + step;
            }
            else
            {
                if (curveNb[v].size() != 2) continue; // not a plain curve node
                target = x[v] + o.relax * (0.5 * (x[curveNb[v][0]] + x[curveNb[v][1]]) - x[v]);
            }
            const double stepLen = norm(target - x[v]);
            double ringEdge = 0, minEdge0 = 1e300, q0 = 1e300;
            int ne = 0;
            for (int k = start[v]; k < start[v + 1]; ++k)
            {
                const auto& t = tri[list[k]];
                q0 = std::min(q0, quality(list[k]));
                for (int j = 0; j < 3; ++j)
                    if (t[j] != v) ringEdge += norm(x[t[j]] - x[v]), ++ne, minEdge0 = std::min(minEdge0, norm(x[t[j]] - x[v]));
            }
            ringEdge /= std::max(1, ne);
            if (stepLen < 1e-6 * ringEdge) continue;
            ++r.candidates;
            V3 p = target;
            if (!project(nodeDim[v], nodeTag[v], p) || norm(p - target) > stepLen)
            {
                ++r.rejProjection;
                continue;
            }
            const V3 old = x[v];
            std::vector<V3> n0;
            for (int k = start[v]; k < start[v + 1]; ++k)
            {
                const auto& t = tri[list[k]];
                n0.push_back(cross(x[t[1]] - x[t[0]], x[t[2]] - x[t[0]]));
            }
            x[v] = p;
            bool inverted = false, zero = false, shortE = false;
            double q1 = 1e300;
            for (int k = start[v]; k < start[v + 1]; ++k)
            {
                const auto& t = tri[list[k]];
                const V3 n1 = cross(x[t[1]] - x[t[0]], x[t[2]] - x[t[0]]);
                const V3& nOld = n0[k - start[v]];
                if (norm(n1) < 2e-12 * ringEdge * ringEdge) zero = true;
                else if (dot(n1, nOld) < cosTurn * norm(n1) * norm(nOld)) inverted = true;
                q1 = std::min(q1, quality(list[k]));
                for (int j = 0; j < 3; ++j)
                    if (t[j] != v && norm(x[t[j]] - p) < o.minEdgeFrac * minEdge0) shortE = true;
            }
            bool ok = true;
            if (zero) ++r.rejZeroArea, ok = false;
            else if (inverted) ++r.rejInverted, ok = false;
            else if (shortE) ++r.rejShortEdge, ok = false;
            else if (!(q1 > q0 * (1.0 + o.minGain))) ++r.rejNoGain, ok = false;
            if (ok && deviation)
            {
                double d0 = 0, d1 = 0;
                bool any = false;
                for (int k = start[v]; k < start[v + 1] && ok; ++k)
                {
                    const auto& t = tri[list[k]];
                    const V3 c1 = (1.0 / 3.0) * (x[t[0]] + x[t[1]] + x[t[2]]);
                    const double e1 = deviation(triFace[list[k]], c1);
                    if (e1 < 0) continue;
                    x[v] = old;
                    const V3 c0 = (1.0 / 3.0) * (x[t[0]] + x[t[1]] + x[t[2]]);
                    const double e0 = deviation(triFace[list[k]], c0);
                    x[v] = p;
                    any = true, d0 = std::max(d0, e0), d1 = std::max(d1, e1);
                }
                if (any && d1 > std::max(d0, o.devFrac * ringEdge)) ++r.rejDeviation, ok = false;
            }
            if (!ok)
            {
                x[v] = old; // roll back
                continue;
            }
            ++r.moved, ++movedNow;
            (nodeDim[v] == 2 ? r.movedFace : r.movedCurve)++;
            r.maxMove = std::max(r.maxMove, norm(p - old));
        }
        r.sweepsDone = sweep + 1;
        if (!movedNow) break;
    }
    stats(r.qMinAfter, r.qP5After);
    return r;
}
} // namespace pmsf
#endif
