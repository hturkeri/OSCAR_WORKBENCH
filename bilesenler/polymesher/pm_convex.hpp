// pm_convex.hpp - removes concave cells of a finished polyhedral mesh (standard library only).  polyMesher runs it once,
// after the last repair and before the CHECK stage ('concaveFix on'); the OpenFOAM test it works on is
// primitiveMesh::checkConcaveCells: a cell is concave when the centre of one of its faces lies on or outside the plane
// of another one.
//
// Where such cells come from (measured on a swirler sector with 916 000 cells, 86 500 of them concave):
//   - 40 %: two neighbouring layer cells share TWO side faces that lie (almost) in one plane.  The dual polygon of a
//     wall point keeps the middle of a CAD edge as a corner, so the common side of the two columns is written as two
//     quads.  Nothing is wrong with the shape; the second face only costs a face and a concave flag.
//   - 55 %: core cells whose faces meet at slightly more than 180 degrees (median 1 - 2 degrees): a dual point that had
//     to leave the circumcentre, or that a planarity / quality step moved.
//   - the rest: cells that wrap around a sharp edge of the wall.
//
// (1) mergePairs: the two faces become one polygon (no point moves, no point is dropped).
// (2) movePoints: points of the two worst faces of a concave core cell move along the gradient of the plane distance.
//     Every move is judged on the exact geometry of all cells and faces around it: the sum of concavity and a penalty for
//     poor faces must fall (Score::cost), and no value beyond the calm limits may get worse (Score::noWorse).  Points on
//     the boundary and points of the layer structure never move.
// Not done: cutting a cell along a closed loop of its own edges.  Tried on 1 914 clearly concave cells of the same sector:
// no cut was better than the cell it replaced (the loops of a dual cell zigzag, so the new face is far from flat).
// Order of work fixed, proposals found in parallel and applied serially: same mesh for any thread count.
#ifndef PM_CONVEX_HPP
#define PM_CONVEX_HPP

#include "pm_facelist.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <functional>
#include <map>
#include <vector>

namespace pcx
{
struct V
{
    double x = 0, y = 0, z = 0;
};
inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V operator*(double s, V a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V cross(V a, V b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline double mag(V a) { return std::sqrt(dot(a, a)); }

const double kPlanarCos = 1e-6; // OpenFOAM primitiveMesh::planarCosAngle_
const double kDeg = 57.29577951308232;

struct Mesh
{
    std::vector<V> pts;
    FaceList faces; // internal faces by (owner, neighbour), then the boundary faces by patch
    std::vector<int> owner, neigh;
    std::vector<int> patchSize;
    std::vector<int> partner; // coupled patches: boundary face - nInternal -> the face it is matched with (-1: none); may be empty
    std::vector<int> imageOf;                 // same index: which entry of 'image' maps the partner's side onto this side
    std::vector<std::array<double, 12>> image; // row-major 3 x 4: x' = R x + t
    int nCells = 0;
    int nInternal() const { return int(neigh.size()); }
    int partnerOf(int f) const { return f < nInternal() || partner.empty() ? -1 : partner[size_t(f - nInternal())]; }
    V toThisSide(int f, V x) const
    {
        const std::array<double, 12>& a = image[size_t(imageOf[size_t(f - nInternal())])];
        return {a[0] * x.x + a[1] * x.y + a[2] * x.z + a[3], a[4] * x.x + a[5] * x.y + a[6] * x.z + a[7], a[8] * x.x + a[9] * x.y + a[10] * x.z + a[11]};
    }
};

struct Options
{
    // (1) pairs of faces between the same two cells
    double mergeBend = 10;   // [degrees] largest angle between the two faces
    double mergeFlat = 0.996; // smallest flatness |sum S| / sum |S| of the merged polygon
    bool mergeCoupled = true; // also pairs on coupled patches
    double mergeTurn = 12;   // [degrees] largest re-entrant corner the merged polygon may have
    // (2) point motion
    int sweeps = 12;
    double margin = 2e-4;    // sine of the angle below the plane that is aimed at
    double step = 0.12;      // largest move per step, x shortest edge at the point
    double reach = 0.6;      // largest distance from the starting position, x shortest edge at the point
    // a neighbourhood that is already beyond one of these may not get worse in it; below it the penalty decides
    double calmAngle = 62;   // [degrees] non-orthogonality
    double calmSkew = 3;
    double calmRatio = 12;   // volume ratio of two neighbours
    double calmFlat = 0.97;  // flatness |sum S| / sum |S|
    std::function<void(long, const std::function<void(long, long)>&)> parallel; // fn(begin, end) in blocks; empty: serial
};

struct Stats
{
    long before = 0, after = 0;       // concave cells (OpenFOAM test)
    long severeBefore = 0, severeAfter = 0; // re-entrant angle above 2 degrees
    long merged = 0, mergedBoundary = 0, mergeRefused = 0;
    long moved = 0, moves = 0, tried = 0;
};

inline void faceGeom(const V* p, const int* v, int n, V& C, V& S, double& flat)
{
    V a;
    for (int i = 0; i < n; ++i) a = a + p[v[i]];
    a = (1.0 / n) * a;
    V s, ac;
    double A = 0;
    for (int i = 0; i < n; ++i)
    {
        const V x = p[v[i]], y = p[v[i + 1 < n ? i + 1 : 0]], k = 0.5 * cross(x - a, y - a);
        const double m = mag(k);
        s = s + k, A += m, ac = ac + (m / 3) * (x + y + a);
    }
    S = s, C = A > 0 ? (1 / A) * ac : a, flat = A > 0 ? mag(s) / A : 1;
}

// geometry and adjacency of the whole mesh
struct Geo
{
    std::vector<V> fC, fS, cC;
    std::vector<double> flat, vol;
    std::vector<int64_t> cs, ps; // cell -> faces, point -> faces
    std::vector<int> cf, pf;
};
// first item of block i of 'parts'; 64-bit product: long is 32-bit on Windows, and items x parts passes 2^31 there
// (8.6 million faces x 352 blocks)
inline long blockStart(long n, long i, long parts) { return long(int64_t(n) * i / parts); }
template <class F> inline void blocks(const Options& o, long n, F&& fn)
{
    if (o.parallel) o.parallel(n, fn);
    else fn(0, n);
}
// n faces of a cell given by face(k) -> id, sgn(k); same operations as OpenFOAM primitiveMeshCellCentresAndVols
template <class FC, class FS, class SG> inline void cellGeom(int n, FC&& fC, FS&& fS, SG&& sgn, V& C, double& vol)
{
    V e, c;
    double v = 0;
    for (int k = 0; k < n; ++k) e = e + fC(k);
    e = (1.0 / std::max(1, n)) * e;
    for (int k = 0; k < n; ++k)
    {
        const double pv = sgn(k) * dot(fS(k), fC(k) - e) / 3;
        v += pv, c = c + pv * (0.75 * fC(k) + 0.25 * e);
    }
    vol = v, C = std::abs(v) > 1e-300 ? (1 / v) * c : e;
}
inline void adjacency(const Mesh& m, Geo& g)
{
    const int nF = int(m.owner.size()), nI = m.nInternal();
    g.cs.assign(size_t(m.nCells) + 1, 0), g.ps.assign(m.pts.size() + 1, 0);
    for (int f = 0; f < nF; ++f)
    {
        ++g.cs[size_t(m.owner[size_t(f)]) + 1];
        if (f < nI) ++g.cs[size_t(m.neigh[size_t(f)]) + 1];
        for (int v : m.faces[size_t(f)]) ++g.ps[size_t(v) + 1];
    }
    for (size_t i = 1; i < g.cs.size(); ++i) g.cs[i] += g.cs[i - 1];
    for (size_t i = 1; i < g.ps.size(); ++i) g.ps[i] += g.ps[i - 1];
    g.cf.resize(size_t(g.cs.back())), g.pf.resize(size_t(g.ps.back()));
    std::vector<int64_t> a(g.cs.begin(), g.cs.end() - 1), b(g.ps.begin(), g.ps.end() - 1);
    for (int f = 0; f < nF; ++f)
    {
        g.cf[size_t(a[size_t(m.owner[size_t(f)])]++)] = f;
        if (f < nI) g.cf[size_t(a[size_t(m.neigh[size_t(f)])]++)] = f;
        for (int v : m.faces[size_t(f)]) g.pf[size_t(b[size_t(v)]++)] = f;
    }
}
inline void geometry(const Mesh& m, Geo& g, const Options& o)
{
    const size_t nF = m.owner.size(), nC = size_t(m.nCells);
    adjacency(m, g);
    g.fC.resize(nF), g.fS.resize(nF), g.flat.resize(nF), g.cC.resize(nC), g.vol.resize(nC);
    blocks(o, long(nF), [&](long b, long e) {
        for (long f = b; f < e; ++f)
        {
            const FaceView v = m.faces[size_t(f)];
            faceGeom(m.pts.data(), v.data(), int(v.size()), g.fC[size_t(f)], g.fS[size_t(f)], g.flat[size_t(f)]);
        }
    });
    blocks(o, long(nC), [&](long b, long e) {
        for (long c = b; c < e; ++c)
        {
            const int* cf = g.cf.data() + g.cs[size_t(c)];
            cellGeom(int(g.cs[size_t(c) + 1] - g.cs[size_t(c)]), [&](int k) { return g.fC[size_t(cf[k])]; }, [&](int k) { return g.fS[size_t(cf[k])]; },
                     [&](int k) { return m.owner[size_t(cf[k])] == c ? 1.0 : -1.0; }, g.cC[size_t(c)], g.vol[size_t(c)]);
        }
    });
}

// concavity of one cell: sine of the largest re-entrant angle (OpenFOAM: concave when > -kPlanarCos), the face pair it
// belongs to, and the sum of the violations beyond the margin
struct Hinge
{
    double worst = -1, sum = 0;
    int i = -1, j = -1; // local faces: plane i, centre j
};
template <class FC, class NR> inline Hinge hinge(int n, FC&& fC, NR&& nrm, double margin)
{
    Hinge h;
    for (int i = 0; i < n; ++i)
    {
        const V c = fC(i), m = nrm(i);
        for (int j = 0; j < n; ++j)
        {
            if (j == i) continue;
            const V d = fC(j) - c;
            const double x = dot(d, m);
            if (x < 0 && x * x > margin * margin * dot(d, d)) continue; // clearly behind the plane
            const double q = x / std::max(mag(d), 1e-300);
            h.sum += std::max(0.0, q + margin);
            if (q > h.worst) h.worst = q, h.i = i, h.j = j;
        }
    }
    return h;
}
inline Hinge cellHinge(const Mesh& m, const Geo& g, int c, double margin)
{
    const int* cf = g.cf.data() + g.cs[size_t(c)];
    const int n = int(g.cs[size_t(c) + 1] - g.cs[size_t(c)]);
    V nr[256];
    if (n > 256) return Hinge{};
    for (int k = 0; k < n; ++k)
    {
        const V s = (m.owner[size_t(cf[k])] == c ? 1.0 : -1.0) * g.fS[size_t(cf[k])];
        nr[k] = (1 / std::max(mag(s), 1e-300)) * s;
    }
    return hinge(n, [&](int k) { return g.fC[size_t(cf[k])]; }, [&](int k) { return nr[k]; }, margin);
}
inline void count(const Mesh& m, const Geo& g, const Options& o, long& all, long& severe, std::vector<float>* sev = nullptr)
{
    std::vector<float> w(size_t(m.nCells), -1.0f);
    blocks(o, m.nCells, [&](long b, long e) {
        for (long c = b; c < e; ++c) w[size_t(c)] = float(cellHinge(m, g, int(c), kPlanarCos).worst);
    });
    all = severe = 0;
    for (float x : w) all += x > -float(kPlanarCos), severe += x > 0.035f; // sin 2 degrees
    if (sev) sev->swap(w);
}

// smallest signed volume (scaled) of the tets of a face with the two cell centres: > 0 when the face can be decomposed
// (OpenFOAM face tets: the fan from the face centre and at least one fan from a corner)
template <class P> inline bool faceTetsOk(P&& p, int n, V fc, double area, V co, const V* cn)
{
    auto ok = [&](V a, V b, V c) {
        const V t = cross(b - a, c - a);
        return dot(t, a - co) > 1e-12 * area * mag(a - co) && (!cn || dot(t, *cn - a) > 1e-12 * area * mag(*cn - a));
    };
    for (int i = 0; i < n; ++i)
        if (!ok(fc, p(i), p(i + 1 < n ? i + 1 : 0))) return false;
    for (int b = 0; b < n; ++b)
    {
        bool good = true;
        for (int k = 1; k + 1 < n && good; ++k) good = ok(p(b), p((b + k) % n), p((b + k + 1) % n));
        if (good) return true;
    }
    return false;
}

struct FaceQ
{
    double angle = 0, skew = 0, ratio = 1, weight = 0.5;
    double ortho[2] = {1, 1}; // owner, neighbour: cosine between the face normal and the way from the cell centre to the face centre
    bool pyrOk = true, tetOk = true;
};
template <class P> inline FaceQ faceQuality(P&& p, int n, V fc, V fs, V co, double vo, const V* cn, double vn)
{
    FaceQ q;
    const double a = mag(fs);
    const V d = cn ? *cn - co : (dot(fs, fc - co) / std::max(a * a, 1e-300)) * fs;
    const double dS = dot(d, fs), l = mag(d);
    if (cn) q.angle = kDeg * std::acos(std::max(-1.0, std::min(1.0, dS / std::max(l * a, 1e-300))));
    const double so = dot(fs, fc - co), sn = cn ? dot(fs, *cn - fc) : so;
    q.pyrOk = so > 0 && sn > 0;
    q.ortho[0] = so / std::max(a * mag(fc - co), 1e-300);
    if (cn) q.ortho[1] = sn / std::max(a * mag(*cn - fc), 1e-300);
    if (cn) q.weight = std::min(so, sn) / std::max(so + sn, 1e-300), q.ratio = std::max(vo / std::max(vn, 1e-300), vn / std::max(vo, 1e-300));
    const V sv = (fc - co) - (so / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d;
    const double sm = mag(sv);
    double fd = (cn ? 0.2 : 0.4) * l + 1e-300;
    if (sm > q.skew * fd)
    {
        const V h = (1 / std::max(sm, 1e-300)) * sv;
        for (int i = 0; i < n; ++i) fd = std::max(fd, std::abs(dot(h, p(i) - fc)));
    }
    q.skew = sm / fd;
    q.tetOk = q.pyrOk && faceTetsOk(p, n, fc, a, co, cn);
    return q;
}

// what a change is judged by: everything in the neighbourhood it touches
struct Score
{
    int concave = 0, badPyr = 0, badTet = 0, warped = 0, low1 = 0, low2 = 0; // low: orthogonality below 0.1 / 0.2
    double sum = 0, pen = 0, angle = 0, skew = 0, ratio = 1, flat = 1, weight = 0.5, ortho = 1;
    static double sq(double x) { return x > 0 ? x * x : 0; }
    // sum: concavity (sines); pen: the price of poor faces on the same scale (55 degrees ~ 0.08, skewness 2.5 ~ 0.1,
    // volume ratio 10 ~ 0.04, flatness 0.98 ~ 0.13)
    double cost() const { return sum + pen; }
    void addFlat(double f) { flat = std::min(flat, f), pen += 0.4 * sq((0.9985 - f) / 0.033); }
    void add(const FaceQ& q)
    {
        pen += 0.3 * sq((q.angle - 45) / 20) + 0.15 * sq(q.skew - 1.2) + 0.05 * sq(std::log(q.ratio / 4)) + 0.1 * sq((0.15 - q.weight) / 0.1);
        badPyr += !q.pyrOk, badTet += !q.tetOk;
        angle = std::max(angle, q.angle), skew = std::max(skew, q.skew), ratio = std::max(ratio, q.ratio), weight = std::min(weight, q.weight);
        for (double x : q.ortho) pen += 0.1 * sq((0.3 - x) / 0.2), ortho = std::min(ortho, x), low1 += x < 0.1, low2 += x < 0.2;
    }
    // nothing gets worse than it was (values below the calm limits may change)
    bool noWorse(const Score& o, const Options& P) const
    {
        const double e = 1 + 1e-9;
        return badPyr <= o.badPyr && badTet <= o.badTet && warped <= o.warped && low1 <= o.low1 && low2 <= o.low2 && angle <= std::max(P.calmAngle, o.angle * e) &&
               skew <= std::max(P.calmSkew, o.skew * e) && ratio <= std::max(P.calmRatio, o.ratio * e) && flat >= std::min(P.calmFlat, o.flat * (2 - e)) &&
               weight >= std::min(0.2, o.weight * (2 - e)) && ortho >= std::min(0.25, o.ortho * (2 - e));
    }
};

// open-addressing map id -> local number (small neighbourhoods)
struct IdMap
{
    std::vector<int> key, val, used;
    IdMap() : key(4096, -1), val(4096) {}
    void clear()
    {
        for (int s : used) key[size_t(s)] = -1;
        used.clear();
    }
    int find(int k) const
    {
        for (size_t s = (size_t(k) * 2654435761u) & (key.size() - 1);; s = (s + 1) & (key.size() - 1))
            if (key[s] == k) return val[s];
            else if (key[s] < 0) return -1;
    }
    bool insert(int k, int v)
    {
        if (used.size() * 2 > key.size())
        {
            std::vector<std::pair<int, int>> all;
            for (int s : used) all.push_back({key[size_t(s)], val[size_t(s)]});
            key.assign(key.size() * 2, -1), val.resize(key.size()), used.clear();
            for (auto& a : all) insert(a.first, a.second);
        }
        for (size_t s = (size_t(k) * 2654435761u) & (key.size() - 1);; s = (s + 1) & (key.size() - 1))
            if (key[s] == k) return false;
            else if (key[s] < 0) return key[s] = k, val[s] = v, used.push_back(int(s)), true;
    }
};

// the neighbourhood of a set of points: the faces using one of them (geometry recomputed), their cells (centre, volume,
// concavity) and all faces of these cells (quality)
struct Star
{
    const Mesh* m = nullptr;
    const Geo* g = nullptr;
    const Options* o = nullptr;
    std::vector<int> pt, face, cell, qface;
    std::vector<V> pos, fC, fS, cC;
    std::vector<double> fl, vol;
    IdMap lp, lf, lc, lq;

    void build(const Mesh& M, const Geo& G, const Options& O, const std::vector<int>& points)
    {
        m = &M, g = &G, o = &O;
        lp.clear(), lf.clear(), lc.clear(), lq.clear();
        pt = points, face.clear(), cell.clear(), qface.clear(), pos.clear();
        const int nI = M.nInternal();
        for (size_t i = 0; i < pt.size(); ++i) lp.insert(pt[i], int(i)), pos.push_back(M.pts[size_t(pt[i])]);
        for (int p : pt)
            for (int64_t k = G.ps[size_t(p)]; k < G.ps[size_t(p) + 1]; ++k)
                if (lf.insert(G.pf[size_t(k)], int(face.size()))) face.push_back(G.pf[size_t(k)]);
        for (int f : face)
        {
            if (lc.insert(M.owner[size_t(f)], int(cell.size()))) cell.push_back(M.owner[size_t(f)]);
            if (f < nI && lc.insert(M.neigh[size_t(f)], int(cell.size()))) cell.push_back(M.neigh[size_t(f)]);
        }
        for (int c : cell)
            for (int64_t k = G.cs[size_t(c)]; k < G.cs[size_t(c) + 1]; ++k)
                if (lq.insert(G.cf[size_t(k)], 0)) qface.push_back(G.cf[size_t(k)]);
        fC.resize(face.size()), fS.resize(face.size()), fl.resize(face.size()), cC.resize(cell.size()), vol.resize(cell.size());
    }
    V point(int p) const
    {
        const int l = lp.find(p);
        return l < 0 ? m->pts[size_t(p)] : pos[size_t(l)];
    }
    V fc(int f) const
    {
        const int l = lf.find(f);
        return l < 0 ? g->fC[size_t(f)] : fC[size_t(l)];
    }
    V fs(int f) const
    {
        const int l = lf.find(f);
        return l < 0 ? g->fS[size_t(f)] : fS[size_t(l)];
    }
    // 'limit': the concavity sum the result must stay below (the face quality is not computed when it does not)
    bool measure(Score& s, double limit, int maxConcave)
    {
        s = Score();
        std::vector<V>& w = tmpP;
        for (size_t i = 0; i < face.size(); ++i)
        {
            const FaceView v = m->faces[size_t(face[i])];
            w.clear(), ids.clear();
            for (size_t k = 0; k < v.size(); ++k) w.push_back(point(v[k])), ids.push_back(int(k));
            faceGeom(w.data(), ids.data(), int(w.size()), fC[i], fS[i], fl[i]);
            s.addFlat(fl[i]);
        }
        for (size_t i = 0; i < cell.size(); ++i)
        {
            const int c = cell[i], n = int(g->cs[size_t(c) + 1] - g->cs[size_t(c)]);
            const int* cf = g->cf.data() + g->cs[size_t(c)];
            tC.clear(), tS.clear(), tN.clear();
            for (int k = 0; k < n; ++k)
            {
                const V S = (m->owner[size_t(cf[k])] == c ? 1.0 : -1.0) * fs(cf[k]);
                tC.push_back(fc(cf[k])), tS.push_back(S), tN.push_back((1 / std::max(mag(S), 1e-300)) * S);
            }
            const Hinge h = hinge(n, [&](int k) { return tC[size_t(k)]; }, [&](int k) { return tN[size_t(k)]; }, o->margin);
            s.sum += h.sum, s.concave += h.worst > -kPlanarCos;
            if (s.sum > limit || s.concave > maxConcave) return false;
            cellGeom(n, [&](int k) { return tC[size_t(k)]; }, [&](int k) { return tS[size_t(k)]; }, [](int) { return 1.0; }, cC[i], vol[i]);
            if (!(vol[i] > 0)) ++s.badPyr;
        }
        const int nI = m->nInternal();
        for (int f : qface)
        {
            const FaceView v = m->faces[size_t(f)];
            const int co = m->owner[size_t(f)], lo = lc.find(co), cn = f < nI ? m->neigh[size_t(f)] : -1, ln = cn < 0 ? -1 : lc.find(cn);
            const V O = lo < 0 ? g->cC[size_t(co)] : cC[size_t(lo)];
            V N = cn < 0 ? V{} : ln < 0 ? g->cC[size_t(cn)] : cC[size_t(ln)];
            const double vo = lo < 0 ? g->vol[size_t(co)] : vol[size_t(lo)];
            double vn = cn < 0 ? 0 : ln < 0 ? g->vol[size_t(cn)] : vol[size_t(ln)];
            const int pf = m->partnerOf(f);
            if (pf >= 0)
            {
                const int c = m->owner[size_t(pf)], l = lc.find(c);
                N = m->toThisSide(f, l < 0 ? g->cC[size_t(c)] : cC[size_t(l)]), vn = l < 0 ? g->vol[size_t(c)] : vol[size_t(l)];
            }
            s.add(faceQuality([&](int k) { return point(v[size_t(k)]); }, int(v.size()), fc(f), fs(f), O, vo, cn < 0 && pf < 0 ? nullptr : &N, vn));
        }
        return true;
    }
    std::vector<V> tmpP, tC, tS, tN;
    std::vector<int> ids;
};

// ------------------------------------------------------------------------------------------------ (1) face pairs
// one ring from two faces that share exactly one edge (a, b); empty otherwise
inline std::vector<int> joinRings(FaceView x, FaceView y)
{
    int ia = -1, common = 0;
    const int nx = int(x.size()), ny = int(y.size());
    int iy = -1;
    for (int i = 0; i < nx; ++i)
        for (int j = 0; j < ny; ++j)
            if (x[size_t(i)] == y[size_t(j)])
            {
                ++common;
                if (x[size_t((i + 1) % nx)] == y[size_t((j + ny - 1) % ny)]) ia = i, iy = j;
            }
    std::vector<int> r;
    if (common != 2 || ia < 0) return r;
    for (int k = 0; k < nx - 1; ++k) r.push_back(x[size_t((ia + 1 + k) % nx)]); // b ... (before a)
    for (int k = 0; k < ny - 1; ++k) r.push_back(y[size_t((iy + k) % ny)]);     // a ... (before b)
    return r;
}
// largest re-entrant corner of a polygon [degrees]
template <class P> inline double reentrant(P&& p, int n, V S)
{
    double w = 0;
    for (int i = 0; i < n; ++i)
    {
        const V a = p(i) - p((i + n - 1) % n), b = p((i + 1) % n) - p(i), t = cross(a, b);
        if (dot(t, S) < 0) w = std::max(w, kDeg * std::atan2(mag(t), dot(a, b)));
    }
    return w;
}

// faces between the same two cells become one polygon where the result is (almost) flat and nothing around gets worse.
// Pairs on a coupled patch are merged together with their images, or not at all.
inline void mergePairs(Mesh& m, Geo& g, const Options& o, Stats& st)
{
    const int nF = int(m.owner.size()), nI = m.nInternal();
    std::vector<char> dead(size_t(nF), 0);
    Options strict = o; // a flat side is no reason to accept a poorer face
    strict.calmAngle = 50, strict.calmSkew = 1.5, strict.calmRatio = 5;
    std::vector<int> slot(size_t(nF), -1);
    std::vector<std::vector<int>> ring;
    auto R = [&](int f) { return slot[size_t(f)] >= 0 ? FaceView(ring[size_t(slot[size_t(f)])]) : FaceView(m.faces[size_t(f)]); };
    struct Trial
    {
        int f1, f2;
        std::vector<int> r;
        V C, S;
        double flat;
    };
    // state of the two cells (or the one cell of a boundary pair); t == nullptr: as they are
    auto score = [&](const int* cells, int nCells, const Trial* t, std::array<std::pair<V, double>, 2>* out) {
        Score s;
        std::array<std::pair<V, double>, 2> cg;
        std::vector<V> fC, nr;
        std::vector<int> fs;
        auto C = [&](int f) { return t && f == t->f1 ? t->C : g.fC[size_t(f)]; };
        auto S = [&](int f) { return t && f == t->f1 ? t->S : g.fS[size_t(f)]; };
        for (int i = 0; i < nCells; ++i)
        {
            const int c = cells[i];
            fs.clear(), fC.clear(), nr.clear();
            for (int64_t k = g.cs[size_t(c)]; k < g.cs[size_t(c) + 1]; ++k)
            {
                const int f = g.cf[size_t(k)];
                if (dead[size_t(f)] || (t && f == t->f2)) continue;
                fs.push_back(f), fC.push_back(C(f));
                const V a = (m.owner[size_t(f)] == c ? 1.0 : -1.0) * S(f);
                nr.push_back((1 / std::max(mag(a), 1e-300)) * a);
            }
            const Hinge h = hinge(int(fs.size()), [&](int k) { return fC[size_t(k)]; }, [&](int k) { return nr[size_t(k)]; }, o.margin);
            s.sum += h.sum, s.concave += h.worst > -kPlanarCos;
            if (fs.size() < 4) ++s.badPyr;
            cellGeom(int(fs.size()), [&](int k) { return fC[size_t(k)]; }, [&](int k) { return S(fs[size_t(k)]); },
                     [&](int k) { return m.owner[size_t(fs[size_t(k)])] == c ? 1.0 : -1.0; }, cg[size_t(i)].first, cg[size_t(i)].second);
            if (!(cg[size_t(i)].second > 0)) ++s.badPyr;
        }
        auto cell = [&](int c) { return c == cells[0] ? cg[0] : nCells > 1 && c == cells[1] ? cg[1] : std::make_pair(g.cC[size_t(c)], g.vol[size_t(c)]); };
        for (int i = 0; i < nCells; ++i)
            for (int64_t k = g.cs[size_t(cells[i])]; k < g.cs[size_t(cells[i]) + 1]; ++k)
            {
                const int f = g.cf[size_t(k)];
                if (dead[size_t(f)] || (t && f == t->f2)) continue;
                const FaceView v = t && f == t->f1 ? FaceView(t->r) : R(f);
                const auto a = cell(m.owner[size_t(f)]);
                std::pair<V, double> b;
                if (f < nI) b = cell(m.neigh[size_t(f)]);
                s.add(faceQuality([&](int q) { return m.pts[size_t(v[size_t(q)])]; }, int(v.size()), C(f), S(f), a.first, a.second, f < nI ? &b.first : nullptr, b.second));
            }
        if (out) *out = cg;
        return s;
    };
    // the merged polygon of f1 and f2, or false
    auto propose = [&](int f1, int f2, Trial& t) {
        const V a = g.fS[size_t(f1)], b = g.fS[size_t(f2)];
        if (dot(a, b) < std::cos(o.mergeBend / kDeg) * mag(a) * mag(b)) return false;
        t.f1 = f1, t.f2 = f2, t.r = joinRings(R(f1), R(f2));
        if (t.r.empty() || t.r.size() > 64) return false;
        // the common edge belongs to these two faces only
        const int p = t.r[0], q = t.r[R(f1).size() - 1];
        for (int64_t k = g.ps[size_t(p)]; k < g.ps[size_t(p) + 1]; ++k)
        {
            const int f = g.pf[size_t(k)];
            if (f == f1 || f == f2 || dead[size_t(f)]) continue;
            const FaceView v = R(f);
            for (size_t i = 0; i < v.size(); ++i)
            {
                const int x = v[i], y = v[i + 1 < v.size() ? i + 1 : 0];
                if ((x == p && y == q) || (x == q && y == p)) return false;
            }
        }
        faceGeom(m.pts.data(), t.r.data(), int(t.r.size()), t.C, t.S, t.flat);
        return t.flat >= o.mergeFlat && reentrant([&](int k) { return m.pts[size_t(t.r[size_t(k)])]; }, int(t.r.size()), t.S) <= o.mergeTurn;
    };
    auto good = [&](const Trial& t, std::array<std::pair<V, double>, 2>& cg) {
        const int c[2] = {m.owner[size_t(t.f1)], t.f1 < nI ? m.neigh[size_t(t.f1)] : -1}, n = c[1] < 0 ? 1 : 2;
        const Score b = score(c, n, nullptr, nullptr), a = score(c, n, &t, &cg);
        return a.noWorse(b, strict) && a.concave <= b.concave && a.sum <= b.sum + 1e-9;
    };
    auto take = [&](Trial& t, const std::array<std::pair<V, double>, 2>& cg) {
        g.fC[size_t(t.f1)] = t.C, g.fS[size_t(t.f1)] = t.S, g.flat[size_t(t.f1)] = t.flat, dead[size_t(t.f2)] = 1;
        g.cC[size_t(m.owner[size_t(t.f1)])] = cg[0].first, g.vol[size_t(m.owner[size_t(t.f1)])] = cg[0].second;
        if (t.f1 < nI) g.cC[size_t(m.neigh[size_t(t.f1)])] = cg[1].first, g.vol[size_t(m.neigh[size_t(t.f1)])] = cg[1].second;
        if (slot[size_t(t.f1)] < 0) slot[size_t(t.f1)] = int(ring.size()), ring.emplace_back();
        ring[size_t(slot[size_t(t.f1)])] = std::move(t.r);
    };
    Trial t, u;
    std::array<std::pair<V, double>, 2> cg, cu;
    for (int i = 0, e; i < nI; i = e)
    {
        for (e = i + 1; e < nI && m.owner[size_t(e)] == m.owner[size_t(i)] && m.neigh[size_t(e)] == m.neigh[size_t(i)];) ++e;
        for (int a = i; a < e; ++a)
            for (int b = a + 1; b < e; ++b)
            {
                if (dead[size_t(a)] || dead[size_t(b)]) continue;
                if (propose(a, b, t) && good(t, cg)) take(t, cg), ++st.merged, b = a;
                else ++st.mergeRefused;
            }
    }
    // coupled patches: face i of one side is matched with face i of the other, first corner shared, order reversed
    std::vector<int> size = m.patchSize;
    if (!m.partner.empty() && o.mergeCoupled)
    {
        std::map<int, std::vector<int>> of; // owner -> its faces on the first side
        for (int f = nI; f < nF; ++f)
            if (m.partner[size_t(f - nI)] > f) of[m.owner[size_t(f)]].push_back(f);
        std::vector<int> patchOf(size_t(nF - nI));
        for (size_t p = 0, f = 0; p < size.size(); ++p)
            for (int k = 0; k < size[p]; ++k) patchOf[f++] = int(p);
        for (auto& it : of)
            for (size_t a = 0; a < it.second.size(); ++a)
                for (size_t b = a + 1; b < it.second.size(); ++b)
                {
                    const int f1 = it.second[a], f2 = it.second[b], g1 = m.partner[size_t(f1 - nI)], g2 = m.partner[size_t(f2 - nI)];
                    if (dead[size_t(f1)] || dead[size_t(f2)] || m.owner[size_t(g1)] != m.owner[size_t(g2)] || patchOf[size_t(f1 - nI)] != patchOf[size_t(f2 - nI)]) continue;
                    if (!propose(f1, f2, t) || !propose(g1, g2, u) || t.r.size() != u.r.size()) continue;
                    std::map<int, int> im;
                    for (auto pr : {std::make_pair(f1, g1), std::make_pair(f2, g2)})
                    {
                        const FaceView x = R(pr.first), y = R(pr.second);
                        for (size_t k = 0; k < x.size(); ++k) im[x[k]] = y[(y.size() - k) % y.size()];
                    }
                    std::vector<int> r(t.r.size());
                    for (size_t k = 0; k < r.size(); ++k) r[(r.size() - k) % r.size()] = im[t.r[k]];
                    std::vector<int> x = r, y = u.r; // the image must be the polygon found on the other side
                    std::rotate(x.begin(), std::min_element(x.begin(), x.end()), x.end()), std::rotate(y.begin(), std::min_element(y.begin(), y.end()), y.end());
                    if (x != y) continue;
                    u.r = std::move(r);
                    faceGeom(m.pts.data(), u.r.data(), int(u.r.size()), u.C, u.S, u.flat);
                    if (!good(t, cg) || !good(u, cu)) continue;
                    take(t, cg), take(u, cu);
                    --size[size_t(patchOf[size_t(f1 - nI)])], --size[size_t(patchOf[size_t(g1 - nI)])];
                    st.mergedBoundary += 2, b = a;
                }
    }
    if (!st.merged && !st.mergedBoundary) return;
    std::vector<int> id(size_t(nF), -1);
    FaceList F;
    F.reserve(size_t(nF - st.merged - st.mergedBoundary), m.faces.nodeCount());
    int n = 0, ni = 0;
    for (int f = 0; f < nF; ++f)
    {
        if (dead[size_t(f)]) continue;
        id[size_t(f)] = n, F.push_back(R(f)), m.owner[size_t(n)] = m.owner[size_t(f)];
        if (f < nI) m.neigh[size_t(n)] = m.neigh[size_t(f)], ++ni;
        ++n;
    }
    if (!m.partner.empty())
    {
        std::vector<int> pn, im;
        for (int f = nI; f < nF; ++f)
            if (!dead[size_t(f)]) pn.push_back(m.partner[size_t(f - nI)] < 0 ? -1 : id[size_t(m.partner[size_t(f - nI)])]), im.push_back(m.imageOf[size_t(f - nI)]);
        m.partner.swap(pn), m.imageOf.swap(im);
    }
    m.owner.resize(size_t(n)), m.neigh.resize(size_t(ni)), m.faces.swap(F), m.patchSize.swap(size);
    geometry(m, g, o);
}

// ------------------------------------------------------------------------------------------------ (2) point motion
struct Move
{
    std::vector<int> pt, cells; // cells whose values were read
    std::vector<V> x;
};
// one step for the two worst faces of cell c
inline bool proposeMove(const Mesh& m, const Geo& g, const Options& o, const std::vector<char>& fixed, const std::vector<V>& start,
                        const std::vector<float>& len, int c, Star& s, Move& mv)
{
    const Hinge h = cellHinge(m, g, c, o.margin);
    if (h.worst <= -kPlanarCos) return false;
    const int I = g.cf[size_t(g.cs[size_t(c)] + h.i)], J = g.cf[size_t(g.cs[size_t(c)] + h.j)];
    std::vector<int> pt;
    for (int f : {I, J})
        for (int v : m.faces[size_t(f)])
            if (!fixed[size_t(v)] && std::find(pt.begin(), pt.end(), v) == pt.end()) pt.push_back(v);
    if (pt.empty()) return false;
    std::vector<V> gr(pt.size());
    auto at = [&](int v) -> V* {
        auto it = std::find(pt.begin(), pt.end(), v);
        return it == pt.end() ? nullptr : &gr[size_t(it - pt.begin())];
    };
    const double sg = m.owner[size_t(I)] == c ? 1.0 : -1.0, aI = std::max(mag(g.fS[size_t(I)]), 1e-300);
    const V n = (sg / aI) * g.fS[size_t(I)], d = g.fC[size_t(J)] - g.fC[size_t(I)], tang = d - dot(d, n) * n;
    for (int f : {I, J})
    {
        // face centre: areas held, d C / d p_k = ((A_k-1 + A_k) / A + 1 / n) / 3; face normal: exact
        const FaceView v = m.faces[size_t(f)];
        const int k = int(v.size());
        V a;
        for (int p : v) a = a + m.pts[size_t(p)];
        a = (1.0 / k) * a;
        std::vector<double> A(static_cast<size_t>(k));
        double sum = 0;
        for (int i = 0; i < k; ++i) sum += A[size_t(i)] = 0.5 * mag(cross(m.pts[size_t(v[size_t(i)])] - a, m.pts[size_t(v[size_t((i + 1) % k)])] - a));
        for (int i = 0; i < k; ++i)
        {
            V* q = at(v[size_t(i)]);
            if (!q) continue;
            const double w = ((A[size_t(i)] + A[size_t((i + k - 1) % k)]) / std::max(sum, 1e-300) + 1.0 / k) / 3;
            *q = *q + (f == I ? -w : w) * n;
            if (f == I) *q = *q + (sg * 0.5 / aI) * cross(m.pts[size_t(v[size_t((i + 1) % k)])] - m.pts[size_t(v[size_t((i + k - 1) % k)])], tang);
        }
    }
    double den = 0;
    for (size_t i = 0; i < pt.size(); ++i) den += dot(gr[i], gr[i]) * double(len[size_t(pt[i])]) * double(len[size_t(pt[i])]);
    if (!(den > 0)) return false;
    s.build(m, g, o, pt);
    Score s0, s1;
    s.measure(s0, 1e300, 1 << 30);
    // tried: points of both faces, points of one of them only, shorter steps
    std::array<std::pair<int, double>, 5> tries{{{0, 1.0}, {1, 1.0}, {2, 1.0}, {0, 0.4}, {0, 0.12}}};
    auto in = [&](int f, int v) {
        for (int x : m.faces[size_t(f)])
            if (x == v) return true;
        return false;
    };
    for (auto& tr : tries)
    {
        double part = 0;
        for (size_t i = 0; i < pt.size(); ++i)
            if (!tr.first || in(tr.first == 1 ? I : J, pt[i])) part += dot(gr[i], gr[i]) * double(len[size_t(pt[i])]) * double(len[size_t(pt[i])]);
        if (!(part > 0)) continue;
        const double q = tr.second, full = -(h.worst + 1.5 * o.margin) * mag(d) / part;
        for (size_t i = 0; i < pt.size(); ++i)
        {
            if (tr.first && !in(tr.first == 1 ? I : J, pt[i]))
            {
                s.pos[i] = m.pts[size_t(pt[i])];
                continue;
            }
            const double L = double(len[size_t(pt[i])]);
            V a = (q * full * L * L) * gr[i];
            const double l = mag(a);
            if (l > o.step * L) a = (o.step * L / l) * a;
            V r = m.pts[size_t(pt[i])] + a - start[size_t(pt[i])];
            const double lr = mag(r);
            if (lr > o.reach * L) r = (o.reach * L / lr) * r;
            s.pos[i] = start[size_t(pt[i])] + r;
        }
        if (!s.measure(s1, s0.cost() - 1e-4, s0.concave) || s1.cost() > s0.cost() - 1e-4 || !s1.noWorse(s0, o)) continue;
        mv.pt = pt, mv.x = s.pos, mv.cells = s.cell;
        const int nI = m.nInternal();
        for (int f : s.qface)
        {
            if (s.lc.insert(m.owner[size_t(f)], int(mv.cells.size()))) mv.cells.push_back(m.owner[size_t(f)]);
            const int n = f < nI ? m.neigh[size_t(f)] : m.partnerOf(f) >= 0 ? m.owner[size_t(m.partnerOf(f))] : -1;
            if (n >= 0 && s.lc.insert(n, int(mv.cells.size()))) mv.cells.push_back(n);
        }
        return true;
    }
    return false;
}
// new positions into the mesh and its geometry
inline void applyPoints(Mesh& m, Geo& g, const std::vector<int>& pt, const std::vector<V>& x, std::vector<int>& cells)
{
    std::vector<int> fs;
    for (size_t i = 0; i < pt.size(); ++i)
    {
        m.pts[size_t(pt[i])] = x[i];
        for (int64_t k = g.ps[size_t(pt[i])]; k < g.ps[size_t(pt[i]) + 1]; ++k) fs.push_back(g.pf[size_t(k)]);
    }
    std::sort(fs.begin(), fs.end()), fs.erase(std::unique(fs.begin(), fs.end()), fs.end());
    cells.clear();
    for (int f : fs)
    {
        const FaceView v = FaceView(m.faces[size_t(f)]);
        faceGeom(m.pts.data(), v.data(), int(v.size()), g.fC[size_t(f)], g.fS[size_t(f)], g.flat[size_t(f)]);
        cells.push_back(m.owner[size_t(f)]);
        if (f < m.nInternal()) cells.push_back(m.neigh[size_t(f)]);
    }
    std::sort(cells.begin(), cells.end()), cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
    for (int c : cells)
    {
        const int* cf = g.cf.data() + g.cs[size_t(c)];
        cellGeom(int(g.cs[size_t(c) + 1] - g.cs[size_t(c)]), [&](int k) { return g.fC[size_t(cf[k])]; }, [&](int k) { return g.fS[size_t(cf[k])]; },
                 [&](int k) { return m.owner[size_t(cf[k])] == c ? 1.0 : -1.0; }, g.cC[size_t(c)], g.vol[size_t(c)]);
    }
}
inline uint64_t mix(uint64_t x)
{
    x += 0x9e3779b97f4a7c15ull, x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ull, x = (x ^ (x >> 27)) * 0x94d049bb133111ebull;
    return x ^ (x >> 31);
}
// fixed: per point, never moved
inline void movePoints(Mesh& m, Geo& g, const Options& o, const std::vector<char>& fixed, Stats& st)
{
    const std::vector<V> start = m.pts;
    std::vector<float> len(m.pts.size(), 1e30f);
    for (size_t f = 0; f < m.faces.size(); ++f)
    {
        const FaceView v = FaceView(m.faces[f]);
        for (size_t i = 0; i < v.size(); ++i)
        {
            const int a = v[i], b = v[i + 1 < v.size() ? i + 1 : 0];
            const float l = float(mag(m.pts[size_t(a)] - m.pts[size_t(b)]));
            len[size_t(a)] = std::min(len[size_t(a)], l), len[size_t(b)] = std::min(len[size_t(b)], l);
        }
    }
    std::vector<char> active(size_t(m.nCells), 1), moved(m.pts.size(), 0);
    std::vector<int> stamp(size_t(m.nCells), 0), work, next, touched;
    int batch = 0;
    for (int sweep = 0; sweep < o.sweeps; ++sweep)
    {
        std::vector<char> bad(size_t(m.nCells), 0);
        blocks(o, m.nCells, [&](long b, long e) {
            for (long c = b; c < e; ++c) bad[size_t(c)] = active[size_t(c)] && cellHinge(m, g, int(c), kPlanarCos).worst > -kPlanarCos;
        });
        work.clear();
        for (int c = 0; c < m.nCells; ++c)
            if (bad[size_t(c)]) work.push_back(c);
        std::fill(active.begin(), active.end(), 0);
        if (work.empty()) break;
        // cells far apart follow each other, so that few proposals of one batch meet
        std::sort(work.begin(), work.end(), [&](int a, int b) {
            const uint64_t x = mix(uint64_t(a) + uint64_t(sweep) * 0x1000193u), y = mix(uint64_t(b) + uint64_t(sweep) * 0x1000193u);
            return x != y ? x < y : a < b;
        });
        long took = 0;
        const size_t size = std::max<size_t>(64, std::min<size_t>(2048, work.size() / 32));
        for (int again = 0; again < 4 && !work.empty(); ++again)
        {
            next.clear();
            for (size_t at = 0; at < work.size(); at += size)
            {
                const size_t n = std::min(size, work.size() - at);
                std::vector<Move> mv(n);
                std::vector<char> ok(n, 0);
                blocks(o, long(n), [&](long b, long e) {
                    static thread_local Star s;
                    for (long i = b; i < e; ++i) ok[size_t(i)] = proposeMove(m, g, o, fixed, start, len, work[at + size_t(i)], s, mv[size_t(i)]);
                });
                ++batch, st.tried += long(n);
                for (size_t i = 0; i < n; ++i)
                {
                    if (!ok[i]) continue;
                    bool clash = false;
                    for (int c : mv[i].cells) clash = clash || stamp[size_t(c)] == batch;
                    if (clash)
                    {
                        next.push_back(work[at + i]);
                        continue;
                    }
                    applyPoints(m, g, mv[i].pt, mv[i].x, touched);
                    for (int c : touched) stamp[size_t(c)] = batch, active[size_t(c)] = 1;
                    for (int p : mv[i].pt) moved[size_t(p)] = 1;
                    ++took;
                }
            }
            work.swap(next);
        }
        for (int c : work) active[size_t(c)] = 1;
        st.moves += took;
        if (!took) break;
    }
    for (char c : moved) st.moved += c;
}
} // namespace pcx
#endif
