// pm_planar.hpp - face planarity: warp measure of a polygon, flattening correction of a node with its acceptance
// rule, and the cut of a warped polygon into less warped pieces along diagonals between its existing vertices.
//
// Pure geometry (no mesh types, no I/O): used by polyMesher.cpp through pm_planarhost.hpp and by
// tests/cpp/planar_tests.cpp.  User documentation (Turkish): docs/duzlem_yuzler.md.
//
// Nothing here claims exact planarity: the deviation is MEASURED, reduced in controlled steps and reported.  The
// tolerance, the step limit, the acceptance rule and the cut rules are project decisions of polyMesher (see the
// document); the warp measure W below is polyMesher's own definition and is not the metric of any other program.
//
// Warp measure (polygon p_0 .. p_{n-1}):
//   avg = vertex average,  t_i = 1/2 (p_i - avg) x (p_{i+1} - avg)  (fan about avg, SIGNED: a concave corner gives
//   a contribution against the others and is summed with its sign),  S = sum t_i,  A = |S|,  nrm = S / A
//   mean plane: through avg with normal nrm;  h_i = nrm . (p_i - avg)
//   d   = (max h_i - min h_i) / 2      half thickness of the thinnest slab normal to nrm that holds all vertices
//   D_h = 4 A / P                      P = perimeter (hydraulic diameter of the face)
//   W   = d / D_h                      n = 3: W = 0 (a triangle has no warp)
//   A = 0 with n > 3 (degenerate: zero area vector): W is set to kDegenerate (never "planar" by accident)
// W = 0 does NOT prove that a face is valid: zero area, self-intersection and wrong orientation are separate checks
// (Measure::area, Measure::negFan, and the face-pyramid / volume checks of the mesh).
// Why d / D_h: scale free, a maximum over the vertices, insensitive to very short edges (unlike the angle of the
// fan normals), and through D_h it follows the twist of elongated faces (for a twisted L x h quad with twist angle
// theta between its short ends W ~ theta / 8 for a large aspect ratio and theta / 4 for a square, while
// d / sqrt(A) ~ theta sqrt(h / L) / 4 fades with the aspect ratio).
// Reported next to it, each as a separate measure:
//   flat     = |S| / sum |triangle areas about the area centre|   (the flatness ratio OpenFOAM's checkMesh prints)
//   dSqrtA   = d / sqrt(A)
//   angleDeg = largest angle between nrm and the normals of the fan triangles about avg
//   negFan   = number of fan triangles whose contribution opposes S (concave or folded polygon)
#ifndef PM_PLANAR_HPP
#define PM_PLANAR_HPP

#include <algorithm>
#include <cmath>
#include <vector>

namespace pln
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
inline double norm(V a) { return std::sqrt(dot(a, a)); }

const double kDegenerate = 1e30; // W of a polygon (n > 3) without an area vector

struct Measure
{
    double W = 0;        // warp d / D_h
    double d = 0;        // half range of the signed distances from the mean plane
    double dh = 0;       // 4 A / P
    double area = 0;     // |S|
    double dSqrtA = 0;   // d / sqrt(A)
    double flat = 1;     // flatness ratio (only with full = true)
    double angleDeg = 0; // largest fan-normal angle (only with full = true)
    int negFan = 0;      // fan triangles opposing S (only with full = true)
    V nrm, avg;          // unit normal (zero for a degenerate polygon), vertex average
};

// warp of the polygon p[idx[0]], p[idx[1]], ... (idx == nullptr: p[0..n-1])
inline Measure measure(const V* p, const int* idx, int n, bool full = false)
{
    Measure m;
    if (n < 3) return m;
    auto P = [&](int i) -> const V& { return idx ? p[idx[i]] : p[i]; };
    V avg;
    for (int i = 0; i < n; ++i) avg = avg + P(i);
    avg = (1.0 / n) * avg;
    V S;
    double per = 0;
    for (int i = 0; i < n; ++i)
    {
        const V &a = P(i), &b = P(i + 1 == n ? 0 : i + 1);
        S = S + 0.5 * cross(a - avg, b - avg); // signed contribution
        per += norm(b - a);
    }
    m.avg = avg;
    m.area = norm(S);
    m.dh = per > 0 ? 4 * m.area / per : 0;
    if (n == 3)
    {
        if (m.area > 0) m.nrm = (1.0 / m.area) * S;
        return m; // W = 0; a zero-area triangle is reported by area == 0, not by W
    }
    if (!(m.area > 0) || !(m.dh > 0))
    {
        m.W = m.dSqrtA = kDegenerate, m.flat = 0;
        return m;
    }
    m.nrm = (1.0 / m.area) * S;
    double hMin = 1e300, hMax = -1e300;
    for (int i = 0; i < n; ++i)
    {
        const double h = dot(m.nrm, P(i) - avg);
        hMin = std::min(hMin, h), hMax = std::max(hMax, h);
    }
    m.d = 0.5 * (hMax - hMin);
    m.W = m.d / m.dh;
    m.dSqrtA = m.d / std::sqrt(m.area);
    if (full)
    {
        double sumA = 0, cosMin = 1;
        V ctr;
        for (int i = 0; i < n; ++i)
        {
            const V &a = P(i), &b = P(i + 1 == n ? 0 : i + 1);
            const V t = 0.5 * cross(a - avg, b - avg);
            const double ta = norm(t);
            sumA += ta, ctr = ctr + (ta / 3.0) * (a + b + avg);
            if (ta > 1e-12 * m.area)
            {
                const double c = dot(t, m.nrm) / ta;
                cosMin = std::min(cosMin, c);
                m.negFan += c < 0;
            }
        }
        m.angleDeg = std::acos(std::max(-1.0, std::min(1.0, cosMin))) * 180.0 / M_PI;
        if (sumA > 0)
        {
            ctr = (1.0 / sumA) * ctr;
            double sumC = 0;
            for (int i = 0; i < n; ++i) sumC += norm(0.5 * cross(P(i) - ctr, P(i + 1 == n ? 0 : i + 1) - ctr));
            m.flat = sumC > 0 ? std::min(1.0, m.area / sumC) : 1;
        }
    }
    return m;
}

// The work limit of a tolerance: faces with W > workLimit(tol) are treated.  A face whose W equals the tolerance
// exactly IS treated (workLimit < tol); the small margin keeps the 15-digit coordinates of the written files from
// pushing a piece that was accepted in memory above the tolerance when it is measured again from the files.
inline double workLimit(double tol) { return tol * (1 - 1e-6); }
inline bool needsWork(double W, double tol) { return W > workLimit(tol); }

// ------------------------------------------------------------------------------------------- flattening of a node
struct PlaneRef
{
    V c, n; // point (centre c_f of the face) and unit normal of the mean plane of a face of the node
};
// Step limit of a node: half the smallest distance from x to the given other vertices (the vertices of the cells
// around the node).  No other vertex: 0 (no move).
inline double stepLimit(V x, const V* others, int m)
{
    double best = 1e300;
    for (int i = 0; i < m; ++i)
    {
        const double l = norm(others[i] - x);
        if (l > 0) best = std::min(best, l);
    }
    return best < 1e300 ? 0.5 * best : 0.0;
}
// Correction of node x.  Direction: the AREA NORMAL n = S / |S| of the face (the signed fan sum of measure(); not
// a least-squares plane fit, and no special branch for quads - project decision, see the document).
// One face: s = n . (x - c_f), x' = x - s_lim n with |s_lim| = min(|s|, limit): the node lands on the mean plane if
// the limit allows, otherwise it only gets 'limit' closer ('limited' is set; iterate and measure).
// Several faces of the node: the point that satisfies their per-face rules best in the least-squares sense (minimum
// of sum (n_f . (x' - c_f))^2, no motion along directions no plane constrains), then the same limit on |x' - x|.
inline V correction(V x, const PlaneRef* pl, int m, double limit, bool* limited = nullptr)
{
    if (limited) *limited = false;
    if (m <= 0 || !(limit > 0)) return x;
    V d;
    bool parallel = true;
    for (int i = 1; i < m && parallel; ++i) parallel = std::abs(dot(pl[i].n, pl[0].n)) > 1 - 1e-12;
    if (parallel)
    {
        // one direction: exact formula (mean of the signed distances)
        double r = 0;
        for (int i = 0; i < m; ++i) r += dot(pl[0].n, pl[i].c - x); // = -s
        d = (r / m) * pl[0].n;
    }
    else
    {
        double A[6] = {0, 0, 0, 0, 0, 0}; // xx xy xz yy yz zz
        V b;
        for (int i = 0; i < m; ++i)
        {
            const V& n = pl[i].n;
            const double r = dot(n, pl[i].c - x);
            A[0] += n.x * n.x, A[1] += n.x * n.y, A[2] += n.x * n.z, A[3] += n.y * n.y, A[4] += n.y * n.z, A[5] += n.z * n.z;
            b = b + r * n;
        }
        const double reg = 1e-9 * (A[0] + A[3] + A[5]) / 3; // only makes an unconstrained direction well defined
        A[0] += reg, A[3] += reg, A[5] += reg;
        const double c00 = A[3] * A[5] - A[4] * A[4], c01 = A[2] * A[4] - A[1] * A[5], c02 = A[1] * A[4] - A[2] * A[3];
        const double det = A[0] * c00 + A[1] * c01 + A[2] * c02;
        if (!(det > 0)) return x;
        const double c11 = A[0] * A[5] - A[2] * A[2], c12 = A[1] * A[2] - A[0] * A[4], c22 = A[0] * A[3] - A[1] * A[1];
        d = {(c00 * b.x + c01 * b.y + c02 * b.z) / det, (c01 * b.x + c11 * b.y + c12 * b.z) / det, (c02 * b.x + c12 * b.y + c22 * b.z) / det};
    }
    const double dm = norm(d);
    if (dm > limit)
    {
        d = (limit / dm) * d;
        if (limited) *limited = true;
    }
    return x + d;
}
// Acceptance of a move by the warp: with W_old = the LARGEST warp of the affected faces before the move, every
// affected face must have W_new < W_old.  (This is weaker than "every face improves on its own old value": a face
// may get worse as long as it stays below the old neighbourhood maximum.)
inline bool acceptWarp(const double* wOld, const double* wNew, int m)
{
    double mx = 0;
    for (int i = 0; i < m; ++i) mx = std::max(mx, wOld[i]);
    for (int i = 0; i < m; ++i)
        if (!(wNew[i] < mx)) return false;
    return m > 0;
}
// Additional condition of polyMesher (project decision): after the move no face may be above the tolerance with
// more warp than it had before (a face may still get worse inside the tolerance).  With it, every face is, after
// the motion, either within the tolerance or not worse than it was.
inline bool noFaceWorse(const double* wOld, const double* wNew, int m, double tol)
{
    for (int i = 0; i < m; ++i)
        if (needsWork(wNew[i], tol) && wNew[i] > wOld[i]) return false;
    return true;
}
// "every face improves on its own old value": NOT the acceptance rule; for comparison and tests only
inline bool everyFaceImproves(const double* wOld, const double* wNew, int m)
{
    for (int i = 0; i < m; ++i)
        if (!(wNew[i] < wOld[i]) && wOld[i] > 0) return false;
    return m > 0;
}

// One guarded correction of node 'node' of a point set: faces = the polygons (global vertex lists) that contain
// the node.  No move if the worst warp of these faces is already within the tolerance.  The move is kept only if
// acceptWarp holds and cellsOk() (the caller's quality check of the affected cells, evaluated on the moved
// coordinates) returns true; otherwise the coordinates are restored exactly.  Returns: 0 no move needed, 1 moved,
// -1 rejected by the warp rule, -2 rejected by the cell check, -3 no room to move (limit 0 / no correction).
template <class CellsOk>
inline int tryFlatten(std::vector<V>& pts, int node, const std::vector<std::vector<int>>& faces, double limit, double tol, CellsOk&& cellsOk)
{
    std::vector<double> w0, w1;
    std::vector<PlaneRef> pl;
    double worst = 0;
    for (auto& f : faces)
    {
        const Measure m = measure(pts.data(), f.data(), int(f.size()));
        w0.push_back(m.W), worst = std::max(worst, m.W);
        if (f.size() > 3 && m.area > 0) pl.push_back({m.avg, m.nrm});
    }
    if (!needsWork(worst, tol)) return 0;
    const V keep = pts[node];
    const V x1 = correction(keep, pl.data(), int(pl.size()), limit);
    if (!(norm(x1 - keep) > 0)) return -3;
    pts[node] = x1;
    for (auto& f : faces) w1.push_back(measure(pts.data(), f.data(), int(f.size())).W);
    if (!acceptWarp(w0.data(), w1.data(), int(w0.size())) || !noFaceWorse(w0.data(), w1.data(), int(w0.size()), tol))
    {
        pts[node] = keep;
        return -1;
    }
    if (!cellsOk())
    {
        pts[node] = keep;
        return -2;
    }
    return 1;
}

// ------------------------------------------------------------------------------------------------------- cutting
using Piece = std::vector<int>; // local vertex indices (0 .. n-1) of a piece, in the orientation of the face

struct CutRules
{
    double tol = 0.01;         // pieces with W > workLimit(tol) are cut again
    double minAreaFrac = 0.02; // a cut is rejected if a piece has less than this share of the area of the polygon being cut
    bool keepLimits = true;    // a cut whose pieces break a limit of the caller (score >= 1) is not made: the piece stays
    double hardScore = 5;      // a cut with score >= this is never made (the caller's validity limit)
};
struct CutStats
{
    int cuts = 0;        // diagonals inserted
    int deeper = 0;      // of these: cuts of a piece that was still above the tolerance after an earlier cut
    int relaxedArea = 0; // cuts taken with the area rule relaxed to "positive area" (no cut satisfied minAreaFrac)
    int unresolved = 0;  // pieces left above the tolerance: no diagonal gives two valid pieces of positive area and lower warp
    int limitBroken = 0; // keepLimits: pieces left above the tolerance because every cut breaks a limit of the caller;
                         // otherwise: cuts made although their pieces break a limit
    double worstW = 0;   // largest W of the final pieces
};

// Cut of the polygon (p[0..n-1]; p2: optional second coordinate set of the same polygon, the periodic partner in
// the numbering of p) into pieces: while a piece is above the tolerance it is cut along the candidate diagonal
// (roughly balanced cuts, see below; not an exhaustive scan) that MINIMISES max(W(piece 1), W(piece 2)) (with p2:
// the maximum over both coordinate sets).  If the final pieces are not all below the warp of the face, the face is left uncut.  Nothing is assumed about the pieces: each is measured and cut again only if needed (counted
// in 'deeper').  A diagonal is rejected if one of its pieces has a signed area (piece area vector . polygon normal)
// below minAreaFrac of the polygon's area - this also rejects diagonals that leave a concave polygon, whose piece
// would be folded - and the two pieces always share exactly the diagonal, so the connectivity of the face is kept
// (each original edge in exactly one piece, each diagonal in exactly two, opposite directions).
// score(piece1, piece2): penalty by the caller (>= 1: breaks one of its limits); cuts that break no limit come
// first, then min max W, then the lower penalty, then the first in (i, j) order.  Putting limit-breaking cuts last,
// and with CutRules::keepLimits not making them at all (the piece stays above the tolerance and is counted), is
// polyMesher's addition (project decision).
template <class Score>
inline std::vector<Piece> cutPolygon(const V* p, const V* p2, int n, const CutRules& rules, Score&& score, CutStats* stats = nullptr)
{
    std::vector<Piece> out, work;
    CutStats st;
    Piece all(n);
    for (int i = 0; i < n; ++i) all[i] = i;
    auto warp = [&](const Piece& q) {
        double w = measure(p, q.data(), int(q.size())).W;
        if (p2) w = std::max(w, measure(p2, q.data(), int(q.size())).W);
        return w;
    };
    std::vector<char> isChild;
    work.push_back(all), isChild.push_back(0);
    while (!work.empty())
    {
        const Piece q = work.back();
        const bool child = isChild.back();
        work.pop_back(), isChild.pop_back();
        const int m = int(q.size());
        const double w = warp(q);
        if (m <= 3 || !needsWork(w, rules.tol))
        {
            st.worstW = std::max(st.worstW, w);
            out.push_back(q);
            continue;
        }
        const Measure whole = measure(p, q.data(), m);
        const Measure whole2 = p2 ? measure(p2, q.data(), m) : whole;
        auto areaFrac = [&](const V* pp, const Measure& wm, const Piece& s) {
            if (!(wm.area > 0)) return 0.0;
            V S;
            for (size_t i = 1; i + 1 < s.size(); ++i) S = S + 0.5 * cross(pp[s[i]] - pp[s[0]], pp[s[i + 1]] - pp[s[0]]);
            return dot(S, wm.nrm) / wm.area;
        };
        int bi = -1, bj = -1;
        double bw = 0, bs = 0;
        bool bv = false, relaxed = false;
        Piece s1, s2, b1, b2;
        // candidate diagonals: from every start vertex i the fan triangles (i, i+k, i+k+1) are accumulated (signed
        // area along the polygon normal) until about half of the area is reached; the diagonal that ends there and
        // the one before it are candidates (roughly balanced cuts).  Only if none of them is admissible: every
        // diagonal with two pieces of positive area (counted in relaxedArea).
        std::vector<std::pair<int, int>> cand;
        for (int i = 0; i < m && whole.area > 0; ++i)
        {
            double cum = 0;
            for (int k = 1; k <= m - 2; ++k)
            {
                cum += dot(0.5 * cross(p[q[(i + k) % m]] - p[q[i]], p[q[(i + k + 1) % m]] - p[q[i]]), whole.nrm);
                if (cum >= 0.5 * whole.area * (1 - 1e-9) || k == m - 2)
                {
                    for (int off : {k, k + 1})
                        if (off >= 2 && off <= m - 2) cand.push_back({std::min(i, (i + off) % m), std::max(i, (i + off) % m)});
                    break;
                }
            }
        }
        std::sort(cand.begin(), cand.end());
        cand.erase(std::unique(cand.begin(), cand.end()), cand.end());
        for (int pass = 0; pass < 2 && bi < 0; ++pass)
        {
            const double minFrac = pass == 0 ? rules.minAreaFrac : 1e-9;
            if (pass == 1)
            {
                cand.clear();
                for (int i = 0; i < m; ++i)
                    for (int j = i + 2; j < m; ++j)
                        if (!(i == 0 && j == m - 1)) cand.push_back({i, j});
            }
            for (auto& ij : cand)
            {
                const int i = ij.first, j = ij.second;
                s1.assign(q.begin() + i, q.begin() + j + 1);
                s2.assign(q.begin() + j, q.end());
                s2.insert(s2.end(), q.begin(), q.begin() + i + 1);
                double fr = std::min(areaFrac(p, whole, s1), areaFrac(p, whole, s2));
                if (p2) fr = std::min({fr, areaFrac(p2, whole2, s1), areaFrac(p2, whole2, s2)});
                if (!(fr >= minFrac)) continue; // tiny, empty or folded piece
                const double wc = std::max(warp(s1), warp(s2));
                const double sc = score(s1, s2);
                if (!(sc < rules.hardScore)) continue; // would make the caller's mesh invalid
                const bool v = !(sc < 1);
                bool better = bi < 0;
                if (!better)
                {
                    // ties (within 1e-9 relative: symmetric faces, rounding that depends on the length unit) keep
                    // the earlier candidate, so the decision does not depend on the scale of the coordinates
                    if (v != bv) better = !v;
                    else if (wc < bw * (1 - 1e-9) - 1e-15) better = true;
                    else if (wc > bw * (1 + 1e-9) + 1e-15) better = false;
                    else better = sc < bs - 1e-9;
                }
                if (better) bi = i, bj = j, bw = wc, bs = sc, bv = v, b1 = s1, b2 = s2;
            }
            relaxed = pass == 1 && bi >= 0;
        }
        (void)bj;
        if (bi < 0 || (bv && rules.keepLimits))
        {
            if (bi < 0) st.unresolved++;
            else st.limitBroken++;
            st.worstW = std::max(st.worstW, w);
            out.push_back(q);
            continue;
        }
        st.cuts++, st.deeper += child, st.relaxedArea += relaxed, st.limitBroken += bv;
        // depth-first, first piece first: the pieces come out in the cyclic order of the polygon
        work.push_back(b2), isChild.push_back(1);
        work.push_back(b1), isChild.push_back(1);
    }
    // The result must be better than the face: if a piece that could not be cut further is left with at least the
    // warp the whole face had, nothing is cut (an intermediate cut may raise the warp - a saddle needs several cuts -
    // but the face is never exchanged for a worse piece).
    if (out.size() > 1 && !(st.worstW < warp(all)))
    {
        CutStats none;
        none.worstW = warp(all), none.unresolved = st.limitBroken ? 0 : 1, none.limitBroken = st.limitBroken ? 1 : 0;
        st = none;
        out.assign(1, all);
    }
    if (stats) *stats = st;
    return out;
}
inline std::vector<Piece> cutPolygon(const V* p, int n, const CutRules& rules, CutStats* stats = nullptr, const V* p2 = nullptr)
{
    return cutPolygon(p, p2, n, rules, [](const Piece&, const Piece&) { return 0.0; }, stats);
}

// The pieces of the partner face of a periodic pair.  Face B has the vertices of face A in the cyclic (OpenFOAM)
// convention: vertex k of A corresponds to vertex (n - k) % n of B (first vertex shared, orientation reversed).
// Piece (a_0, a_1, .., a_m) of A becomes (a_0', a_m', .., a_1') on B: same first vertex, reversed order, so piece i
// of A and piece i of B are a pair that satisfies the same convention again.
inline std::vector<Piece> mirrorPieces(const std::vector<Piece>& a, int n)
{
    std::vector<Piece> b;
    for (const Piece& q : a)
    {
        Piece r;
        r.push_back((n - q[0]) % n);
        for (size_t i = q.size() - 1; i >= 1; --i) r.push_back((n - q[i]) % n);
        b.push_back(r);
    }
    return b;
}
} // namespace pln

#endif
