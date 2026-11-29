// pm_blmath.hpp - boundary-layer mathematics of polyMesher (header only, no dependencies beyond the C++ standard library).
//
// Every function here is a small, separately testable formula of the owner's specification (BL_SARTNAME.txt); the
// section numbers are given in brackets.  Functions marked "implementation choice" are NOT formulas of the
// specification: the specification leaves them open and asks for a documented, tested choice (sections 13, 20).
// Tests: tests/cpp/bl_math_tests.cpp.
//
// Units: lengths are in the length unit of the geometry file (the cfg 'scale' converts to metres when writing);
// angles are passed in radians unless the name ends in Deg; ratios are dimensionless.
#ifndef PM_BLMATH_HPP
#define PM_BLMATH_HPP

#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace blm
{
struct V3
{
    double x = 0, y = 0, z = 0;
};
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator*(double s, V3 a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline double norm(V3 a) { return std::sqrt(dot(a, a)); }
inline bool finite(V3 a) { return std::isfinite(a.x) && std::isfinite(a.y) && std::isfinite(a.z); }

// cos(88 deg): trigger of the additional direction-correction candidate [16].  Only that branch's trigger; it is
// not a quality threshold, not an interface default and not a guarantee of anything.
constexpr double kCos88 = 0.03489949670250108;

// normalise; ok = false (and the input is returned unchanged) when the vector is shorter than eps: a near-zero
// vector is never normalised [16]
inline V3 normalized(V3 a, bool& ok, double eps = 1e-12)
{
    const double l = norm(a);
    ok = std::isfinite(l) && l > eps;
    return ok ? (1.0 / l) * a : a;
}

// ------------------------------------------------------------------------------------------- ideal profile [3, 11.1]

// sum_{i=0}^{N-1} r^i = (r^N - 1)/(r - 1), = N for r = 1.  Numerically stable near r = 1: with e = r - 1 the
// quotient expm1(N log1p(e)) / e has no cancellation (the naive (r^N-1)/(r-1) loses all digits for |e| ~ 1e-16).
inline double geometricSum(double r, int N)
{
    const double e = r - 1.0;
    if (e == 0.0) return double(N);
    return std::expm1(double(N) * std::log1p(e)) / e;
}

// Input validation of a geometric profile [11.1].  Shrinking profiles (r < 1) are NOT supported: rejected clearly.
inline void validateProfile(double nLayers, double r, const std::string& what = "layers")
{
    if (!std::isfinite(nLayers) || nLayers < 1 || nLayers != std::floor(nLayers) || nLayers > 1000)
        throw std::invalid_argument(what + ": the number of layers must be a positive integer (got " + std::to_string(nLayers) + ")");
    if (!std::isfinite(r) || r <= 0) throw std::invalid_argument(what + ": the growth rate must be a positive finite number");
    if (r < 1.0)
        throw std::invalid_argument(what + ": growth rate " + std::to_string(r) +
                                    " < 1 (layers shrinking away from the wall) is not supported; use growth >= 1");
}
inline void validateHeight(double h, const std::string& what)
{
    if (!std::isfinite(h) || h <= 0) throw std::invalid_argument(what + " must be positive and finite (got " + std::to_string(h) + ")");
}

// h_i = h_1 r^(i-1), i = 1..N
inline std::vector<double> layerHeights(double h1, double r, int N)
{
    validateProfile(N, r);
    validateHeight(h1, "first layer height");
    std::vector<double> h(N);
    for (int i = 0; i < N; ++i) h[i] = h1 * std::pow(r, i);
    return h;
}
// T = h_1 (r^N - 1)/(r - 1);  T = N h_1 for r = 1
inline double totalThickness(double h1, double r, int N) { return h1 * geometricSum(r, N); }

// ---- the three thickness modes are kept distinct [3, 11.2]
// (i) first-height mode: h_1 is given directly.
// (ii) aspect-ratio mode: A_1 = L_b / h_1  =>  h_1 = L_b / A_1, L_b = local base size of section 15.
inline double firstHeightFromAspect(double Lb, double A1)
{
    if (!std::isfinite(A1) || A1 <= 0) throw std::invalid_argument("aspect ratio must be positive and finite (got " + std::to_string(A1) + ")");
    validateHeight(Lb, "local base size L_b");
    return Lb / A1;
}
// (iii) "smooth-transition" keyword of polyMesher ('transition <ratio>'): the LAST layer is ratio x local size high,
// h_N = ratio L_b, h_1 = h_N / r^(N-1).  This is polyMesher's own documented rule for that keyword.  It coincides
// with the aspect-ratio profile only when ratio = r^(N-1)/A_1 (0.272 for A_1 = 5.294117647058823, N = 3, r = 1.2).
inline double firstHeightFromTransition(double Lb, double ratio, double r, int N)
{
    validateProfile(N, r);
    validateHeight(ratio, "transition ratio");
    validateHeight(Lb, "local base size L_b");
    return ratio * Lb / std::pow(r, N - 1);
}

// (iv) Fluent "last-ratio" (opt-in 'lastRatio <h1> <ratio>'): h_1 is given (constant y+ along the wall), the last layer
// is ratio x L_b and the growth rate of the column follows: r = (h_last / h_1)^(1/(N-1)).  r < 1 (h_1 above the
// local last height, small faces) is clamped to 1: uniform layers of h_1, never layers shrinking away from the wall.
inline double lastRatioGrowth(double h1, double hLast, int N)
{
    validateHeight(h1, "lastRatio first height");
    validateHeight(hLast, "lastRatio last height");
    if (N <= 1) return 1.0;
    return std::max(1.0, std::pow(hLast / h1, 1.0 / (N - 1)));
}

// --------------------------------------------------------------------------------------- local base size [15]
struct BaseSize
{
    double Lb = 0;        // mean distance from the node to its unique neighbour nodes
    int m = 0;            // number of unique neighbours
    int nFaces = 0;       // number of incident faces
    bool general = true;  // false: 1, 2 or 4 incident faces (low-valence branch, see below)
};
// General-fan rule [15]: collect the nodes of all faces incident to node id0, drop id0, remove duplicates BY NODE ID,
// L_b = (1/m) sum |x_j - x_0|.  A neighbour shared by several faces counts once.
// Low-valence fans (1, 2 or 4 incident faces): the specification leaves this branch open.  Implementation choice:
// the same unique-neighbour mean is used and the result is flagged general = false so that records show the branch.
// Errors (clear exception, no silent repair): no neighbour (m = 0), a neighbour at zero distance, non-finite input.
template <class Coord> // Coord: V3(int nodeId)
inline BaseSize localBaseSize(int id0, const std::vector<std::array<int, 3>>& incidentFaces, Coord&& coord)
{
    BaseSize b;
    b.nFaces = int(incidentFaces.size());
    std::vector<int> nb;
    for (auto& f : incidentFaces)
    {
        bool has = false;
        for (int v : f) has = has || v == id0;
        if (!has) throw std::invalid_argument("local base size: face not incident to node " + std::to_string(id0));
        for (int v : f)
            if (v != id0) nb.push_back(v);
    }
    std::sort(nb.begin(), nb.end());
    nb.erase(std::unique(nb.begin(), nb.end()), nb.end());
    b.m = int(nb.size());
    if (b.m == 0) throw std::invalid_argument("local base size: node " + std::to_string(id0) + " has no neighbour (m = 0)");
    const V3 x0 = coord(id0);
    if (!finite(x0)) throw std::invalid_argument("local base size: non-finite coordinate at node " + std::to_string(id0));
    double sum = 0;
    for (int j : nb)
    {
        const V3 xj = coord(j);
        const double l = norm(xj - x0);
        if (!std::isfinite(l)) throw std::invalid_argument("local base size: non-finite coordinate at node " + std::to_string(j));
        if (l <= 0) throw std::invalid_argument("local base size: zero distance between nodes " + std::to_string(id0) + " and " +
                                                std::to_string(j) + " (duplicate node / degenerate face)");
        sum += l;
    }
    b.Lb = sum / b.m;
    b.general = !(b.nFaces == 1 || b.nFaces == 2 || b.nFaces == 4);
    return b;
}

// ------------------------------------------------------------------------------------------ normal direction [16]

// Group formation: faces i, j that are topologically adjacent (listed in 'adjacent') join one group when
// n_i . n_j >= cos(theta).  Groups are the connected components of that relation (a chain of small turns stays one
// group: a smooth curved wall is one group whatever its total turning).  theta is an explicit parameter in radians.
// Returns the groups, each sorted, ordered by their smallest member (independent of the order of 'adjacent').
inline std::vector<std::vector<int>> formGroups(const std::vector<V3>& n, const std::vector<std::pair<int, int>>& adjacent,
                                                double thetaRad)
{
    const int N = int(n.size());
    std::vector<int> root(N);
    for (int i = 0; i < N; ++i) root[i] = i;
    std::function<int(int)> find = [&](int i) { return root[i] == i ? i : root[i] = find(root[i]); };
    const double c = std::cos(thetaRad);
    for (auto& [i, j] : adjacent)
    {
        if (i < 0 || j < 0 || i >= N || j >= N) throw std::invalid_argument("formGroups: adjacency index out of range");
        if (i != j && dot(n[i], n[j]) >= c)
        {
            const int a = find(i), b = find(j);
            if (a != b) root[std::max(a, b)] = std::min(a, b);
        }
    }
    std::vector<std::vector<int>> g;
    std::vector<int> slot(N, -1);
    for (int i = 0; i < N; ++i)
    {
        const int r = find(i);
        if (slot[r] < 0) slot[r] = int(g.size()), g.emplace_back();
        g[slot[r]].push_back(i);
    }
    return g;
}

// Vector arithmetic for GIVEN groups: g_k = normalize(mean of the group's normals), d = normalize(sum_k g_k), every
// group with EQUAL weight (not area weighted, not weighted by the number of faces).  ok = false when a group mean or
// the sum is (near) zero: the zero vector is never normalised, the caller must use another candidate.
inline V3 groupDirection(const std::vector<V3>& n, const std::vector<std::vector<int>>& groups, bool& ok, double eps = 1e-9)
{
    V3 sum;
    ok = !groups.empty();
    for (auto& g : groups)
    {
        if (g.empty()) { ok = false; return {}; }
        V3 m;
        for (int i : g) m = m + n[i];
        bool okG;
        const V3 gk = normalized((1.0 / double(g.size())) * m, okG, eps);
        if (!okG) { ok = false; return {}; }
        sum = sum + gk;
    }
    if (!ok) return {};
    return normalized(sum, ok, eps);
}

// Compatibility score q = clamp(min_i n_i . d, -1, 1): every incident face takes part, also one facing away [16].
inline double compatibility(const std::vector<V3>& n, V3 d)
{
    double q = std::numeric_limits<double>::infinity();
    for (auto& ni : n) q = std::min(q, dot(ni, d));
    if (n.empty()) q = -1;
    return std::max(-1.0, std::min(1.0, q));
}

// Additional direction-correction candidate (implementation choice, the specification leaves its details open):
// the "most visible" direction, i.e. the unit vector maximising min_i n_i . d.  Exact for the small fans of a
// surface node: the optimum is one of the normals, the bisector of a pair or the direction equidistant from a
// triple; all are evaluated and the best is returned.  ok = false when no direction has a positive score.
inline V3 mostVisibleDirection(const std::vector<V3>& nIn, double& q, bool& ok)
{
    std::vector<V3> n; // distinct normals
    for (auto& a : nIn)
    {
        bool dup = false;
        for (auto& b : n) dup = dup || norm(a - b) < 1e-9;
        if (!dup) n.push_back(a);
    }
    V3 best;
    q = -2;
    auto consider = [&](V3 c) {
        bool okN;
        c = normalized(c, okN, 1e-12);
        if (!okN) return;
        const double s = compatibility(nIn, c);
        if (s > q + 1e-14) q = s, best = c;
    };
    const int N = int(n.size());
    for (int i = 0; i < N; ++i) consider(n[i]);
    for (int i = 0; i < N; ++i)
        for (int j = i + 1; j < N; ++j) consider(n[i] + n[j]);
    for (int i = 0; i < N; ++i)
        for (int j = i + 1; j < N; ++j)
            for (int k = j + 1; k < N; ++k)
            {
                const V3 c = cross(n[i], n[j]) + cross(n[j], n[k]) + cross(n[k], n[i]);
                consider(c);
                consider(-1.0 * c);
            }
    ok = q > 0;
    if (!ok && q < -1) q = -1;
    return best;
}

enum class DirMethod
{
    SingleFace,   // one incident face: its normal
    GroupMean,    // general candidate: equal-weight sum of the group directions
    MostVisible,  // additional correction candidate (q of the general candidate below cos 88 deg, or zero sum)
    None          // no usable direction (q <= 0 for every candidate): local generation must stop here
};
struct Direction
{
    V3 d;                 // unit direction (valid unless method == None)
    double q = -1;        // compatibility of d
    double qGroup = -1;   // compatibility of the general candidate (before any correction)
    int nGroups = 0;
    bool zeroSum = false; // the general candidate had a (near) zero sum: opposing normals / split fan
    bool corrected = false;
    DirMethod method = DirMethod::None;
};
// Full candidate chain of section 16 for one node: n = unit normals of the incident wall faces (oriented into the
// fluid), 'adjacent' = pairs of faces sharing an edge at the node.
inline Direction candidateDirection(const std::vector<V3>& n, const std::vector<std::pair<int, int>>& adjacent, double thetaRad)
{
    Direction r;
    if (n.empty()) return r;
    if (n.size() == 1)
    {
        r.d = n[0], r.q = r.qGroup = 1, r.nGroups = 1, r.method = DirMethod::SingleFace;
        return r;
    }
    const auto groups = formGroups(n, adjacent, thetaRad);
    r.nGroups = int(groups.size());
    bool ok;
    const V3 d = groupDirection(n, groups, ok);
    if (ok)
    {
        r.d = d, r.q = r.qGroup = compatibility(n, d), r.method = DirMethod::GroupMean;
        if (r.q >= kCos88) return r;
    }
    else r.zeroSum = true;
    // q < cos(88 deg) or no general candidate: evaluate the additional candidate and keep the better one
    double q2;
    bool ok2;
    const V3 d2 = mostVisibleDirection(n, q2, ok2);
    if (ok2 && (!ok || q2 > r.q)) r.d = d2, r.q = q2, r.method = DirMethod::MostVisible, r.corrected = true;
    if (r.method == DirMethod::None || r.q <= 0) r.method = DirMethod::None;
    return r;
}

// ------------------------------------------------------- distance correction after a direction change [17]
// Keep the projection on the reference normal: h_new = h_old / (n_ref . n_new), so that (h_new n_new) . n_ref = h_old.
// Only when the dot product is safely positive (>= minDot); otherwise no division: returns false and h_new = h_old.
inline bool projectionPreservingHeight(double hOld, V3 nRef, V3 nNew, double minDot, double& hNew)
{
    const double c = dot(nRef, nNew);
    hNew = hOld;
    if (!std::isfinite(c) || !(minDot > 0) || c < minDot) return false;
    hNew = hOld / c;
    return true;
}

// ------------------------------------------------------------------------------------- narrow gaps [18]
enum class GapBranch
{
    Fits,        // T_sum <= D_available: this distance constraint needs no compression
    Compress,    // T_sum > 0 and 0 < D_available < T_sum: s = D_available / T_sum
    NoRoom,      // D_available <= 0: no compression possible (never a negative factor) -> separate decision
    ZeroDemand,  // T_sum <= 0 (nothing to place) -> separate decision
    Invalid      // non-finite or negative input
};
struct Gap
{
    GapBranch branch = GapBranch::Invalid;
    double s = 1;          // compression factor (1 unless branch == Compress)
    double Tsum = 0;       // T_self + T_opposite
    double Davailable = 0; // D - c
};
// D: distance to the closest point of the SELECTED opposite face (not a global minimum wall distance);
// c: clearance (length); Tself / Topposite: the demands effective at this stage (lengths).
inline Gap gapCompression(double D, double c, double Tself, double Topposite)
{
    Gap g;
    if (!std::isfinite(D) || !std::isfinite(c) || !std::isfinite(Tself) || !std::isfinite(Topposite) || D < 0 || c < 0 || Tself < 0 ||
        Topposite < 0)
        return g;
    g.Tsum = Tself + Topposite;
    g.Davailable = D - c;
    if (g.Tsum <= 0) g.branch = GapBranch::ZeroDemand;
    else if (g.Tsum <= g.Davailable) g.branch = GapBranch::Fits;
    else if (g.Davailable <= 0) g.branch = GapBranch::NoRoom;
    else g.branch = GapBranch::Compress, g.s = g.Davailable / g.Tsum;
    return g;
}
// h_new = max(s h_requested, h_floor).  The floor can change the purely proportional result: the caller must
// re-check the fit afterwards.
inline double compressedHeight(double s, double hRequested, double hFloor) { return std::max(s * hRequested, hFloor); }

// Fit of one column into an allowed total thickness (implementation choice for the decision chain the
// specification leaves open): compress all layers with one factor; where the floor makes the compressed column
// exceed the allowed total again, terminate upper layers one by one (never a negative factor, never an inverted
// layer).  keepFirst: the first height is never shrunk; if it alone does not fit, the conflict is reported and the
// caller decides (firstConflict = true, n = 1 kept for the caller's geometric check).
struct ColumnFit
{
    int n = 0;                 // achieved number of layers
    double s = 1;              // factor applied to the layers that are not protected
    bool compressed = false;   // some layer is thinner than requested
    bool floorActive = false;  // the floor decided at least one height
    bool terminated = false;   // n < requested N
    bool firstKept = false;    // keepFirst protected the first height against a compression
    bool firstConflict = false;// keepFirst: the protected first height alone exceeds the allowed total
    std::vector<double> h;     // achieved heights (size N, zero for terminated layers)
};
// hReq: requested heights (all > 0); allowed: allowed total (>= 0); floorOf(i): floor of layer i (length, >= 0).
template <class Floor>
inline ColumnFit fitColumn(const std::vector<double>& hReq, double allowed, Floor&& floorOf, int keepFirst)
{
    const int N = int(hReq.size());
    ColumnFit f;
    f.h.assign(N, 0.0);
    const double tol = 1e-12 * std::max(1.0, allowed);
    if (!(allowed > 0)) // nothing may be placed: terminated (never layers of zero height)
    {
        f.terminated = true;
        return f;
    }
    for (int n = N; n >= 1; --n)
    {
        double req = 0;
        for (int i = 0; i < n; ++i) req += hReq[i];
        std::vector<double> h(hReq.begin(), hReq.begin() + n);
        double s = 1;
        bool floorActive = false, firstKept = false;
        if (req > allowed + tol)
        {
            if (keepFirst == 2)
            {
                // 'grow': h_1 stays, the layers keep a growth r' in [1, r] (never thinner than h_1, never shrinking
                // away from the wall); when even n uniform layers of h_1 do not fit the upper layers are dropped
                firstKept = true;
                if (n * hReq[0] > allowed + tol)
                {
                    if (n > 1) continue;
                    f.n = 1, f.h[0] = hReq[0], f.firstKept = true, f.firstConflict = true, f.terminated = N > 1;
                    return f;
                }
                const double r = n > 1 ? hReq[1] / hReq[0] : 1.0;
                auto sumAt = [&](double q) { double t = 0, a = hReq[0]; for (int i = 0; i < n; ++i) t += a, a *= q; return t; };
                double lo = 1, hi = std::max(1.0, r);
                for (int it = 0; it < 80; ++it)
                {
                    const double mid = 0.5 * (lo + hi);
                    (sumAt(mid) > allowed ? hi : lo) = mid;
                }
                double a = hReq[0];
                for (int i = 0; i < n; ++i) h[i] = a, a *= lo;
                s = (sumAt(lo) - hReq[0]) / std::max(1e-300, req - hReq[0]);
            }
            else if (keepFirst)
            {
                firstKept = true;
                const double rest = req - hReq[0], room = allowed - hReq[0];
                if (n == 1 || room <= 0)
                {
                    if (n > 1) continue; // drop upper layers first
                    f.n = 1, f.h[0] = hReq[0], f.firstKept = true, f.firstConflict = true, f.terminated = N > 1;
                    return f;
                }
                s = room / rest;
                for (int i = 1; i < n; ++i)
                {
                    const double fl = std::min(floorOf(i), hReq[i]);
                    h[i] = compressedHeight(s, hReq[i], fl);
                    floorActive = floorActive || h[i] > s * hReq[i] * (1 + 1e-12);
                }
            }
            else
            {
                s = allowed / req;
                for (int i = 0; i < n; ++i)
                {
                    const double fl = std::min(floorOf(i), hReq[i]);
                    h[i] = compressedHeight(s, hReq[i], fl);
                    floorActive = floorActive || h[i] > s * hReq[i] * (1 + 1e-12);
                }
            }
        }
        double tot = 0;
        for (double v : h) tot += v;
        if (tot <= allowed + tol) // re-check of the fit after floor / protection
        {
            f.n = n, f.s = s, f.compressed = s < 1, f.floorActive = floorActive, f.terminated = n < N, f.firstKept = firstKept && s < 1;
            std::copy(h.begin(), h.end(), f.h.begin());
            return f;
        }
    }
    f.n = 0, f.terminated = true;
    return f;
}

// Position update of the applicable branch [18]: ell = |x_old - x_anchor|, ell_new = max(s_local ell, ell_floor),
// x_new = x_anchor + (ell_new/ell)(x_old - x_anchor).  ell = 0 is handled before the division: returns false and
// x_new = x_old (there is no direction to move along).
inline bool radialUpdate(V3 xOld, V3 xAnchor, double sLocal, double ellFloor, V3& xNew, double* ellNewOut = nullptr)
{
    const double ell = norm(xOld - xAnchor);
    xNew = xOld;
    if (ellNewOut) *ellNewOut = ell;
    if (!(ell > 0) || !std::isfinite(ell) || !std::isfinite(sLocal) || sLocal < 0) return false;
    const double ellNew = std::max(sLocal * ell, ellFloor);
    xNew = xAnchor + (ellNew / ell) * (xOld - xAnchor);
    if (ellNewOut) *ellNewOut = ellNew;
    return true;
}
// Linked first-offset correction: h_first_new = (h_adjusted / h_requested) h_first_old, only with a valid positive
// denominator.  Returns false (and leaves the value unchanged) otherwise.
inline bool linkedFirstOffset(double hAdjusted, double hRequested, double hFirstOld, double& hFirstNew)
{
    hFirstNew = hFirstOld;
    if (!std::isfinite(hRequested) || hRequested <= 0 || !std::isfinite(hAdjusted) || hAdjusted < 0) return false;
    hFirstNew = hAdjusted / hRequested * hFirstOld;
    return true;
}

// ------------------------------------------------------------------- local layer regularisation candidate [11.4]
// When the next interval is smaller than the previous one, |x_(i+1) - x_i| < |x_i - x_(i-1)|, the candidate position
// of x_i is the midpoint (x_(i-1) + x_(i+1))/2.  It is a CANDIDATE: the caller validates it and rolls it back.
inline bool midpointCandidate(V3 xPrev, V3 xi, V3 xNext, V3& cand)
{
    cand = xi;
    if (!(norm(xNext - xi) < norm(xi - xPrev))) return false;
    cand = 0.5 * (xPrev + xNext);
    return true;
}
constexpr int kMaxRegulariseSweeps = 5; // "at most five sweeps in that branch"

} // namespace blm
#endif
