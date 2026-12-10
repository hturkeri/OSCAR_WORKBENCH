// pm_captrans.hpp - transition from the last boundary-layer (BL) cell to the first polyhedral core cell.
// Standard library only (unit tests: tests/cpp/captrans_tests.cpp).  The glue to the mesher is pm_captranshost.hpp.
// Documentation: docs/kap_gecisi.md (Turkish).
//
// Classes of statements (the same tags are used in the documentation):
//   [M] mathematical derivation for an ideal geometry        [D] verified behaviour (measured in this code base)
//   [P] PROJE TERCIHI - project choice, a parameter          [?] KESINLESMEYEN - open
// Nothing here is the rule of a commercial tool and no threshold is a quality limit of a reference mesh.
//
// Quantities that are kept apart (different names in the code, the cfg, the log and the record):
//   tau_h      = t_N / H            height ratio: last layer thickness over the height of the first volume cell
//   transition = t_N / L_b          the existing 'layers ... transition' rule of the project (L_b: mean distance of a
//                                    wall node to its neighbour nodes); NOT tau_h, NOT a volume ratio
//   q          = V_poly / V_BL      directional volume ratio at one cap (core cell over last layer cell)
//   R          = max(q, 1/q)        symmetric ratio (only for V > 0; V <= 0 is counted as invalid, never hidden)
//   l_poly     = V_poly / A_cap     volume / area equivalent length of the core cell (not an edge, not a centre distance)
//   t_BL,eq    = V_BL / A_cap       volume / area equivalent thickness of the last layer cell; q = l_poly / t_BL,eq exactly
//   q*         = capSeedRatio       [P] target of l_poly / t_BL,eq of the seeded offset layer
//
// Keywords (all [P]; read by readKey):
//   capSeed on|off          offset layers of seeded interior tet nodes behind the BL cap (one per cap node, on the cap normal).
//                           Default: on for 'layerMethod first' with 'tetAlgorithm hxt'; with 'tetAlgorithm delaunay' only if
//                           written explicitly (measured: Gmsh Delaunay gives many poor tets around embedded nodes)
//   capSeedRatio 1.5        q*: seed height delta = 2 q* t_N (ideal prismatic dual: l_poly = delta / 2, see seedHeightForTarget)
//   capSeedMinAspect 0.5    delta >= capSeedMinAspect x h_cap (no flat tets; where t_N is very thin the target is NOT reached)
//   capSeedMaxAspect 1      delta <= capSeedMaxAspect x h_cap (no needles; where the last layer is thick the seed stays closer)
//   capSeedLayers 1         number of seeded layers (1..3); layer m sits delta x capSeedGrowth^(m-1) above layer m-1
//   capSeedGrowth 1.3       spacing growth between seeded layers
//   capSeedGapCells 3       gap rule: the outermost seed height z_M <= D_core x M / (2M - 2 + capSeedGapCells)
//   capSeedMid on|off       gap too small for the rule above: ONE seed in the middle of the gap (z = D_core / 2) if that is at
//                           least capSeedMinAspect x h_cap; such seeds keep capSeedMidSpacing x h_cap from each other (both
//                           caps propose the same mid surface)
//   capSeedMidSpacing 0.8
//   capSeedClearance 0.75   a seed is dropped if another core-boundary node is closer than capSeedClearance x its height
//   capSeedSpacing 0.5      a seed is dropped if an accepted seed is closer than capSeedSpacing x h_cap
//   capSizeScale 0.7        factor on the volume size target next to the seeded caps (1 = off).  Measured: the tet mesher realises
//                           edges about 1.43 x the target; without this the volume jump only moves behind the seeded layers
//   capSizeReach 3 8        the factor holds up to 3 x h_cap from the cap and fades to 1 at 8 x h_cap (far field unchanged)
//   capSeedMinTet 0.1       candidate check of the seeded tet mesh: seeds that are a node of a tet with shape quality below
//                           this value are repaired locally (capSeedRepair local) or removed with the core meshed again
//                           (at most capSeedRounds times; 0 = no check)
//   capSeedRounds 2         full core re-meshings allowed for seeds that the local repair could not fix
//   capSeedRepair local|remesh  seeds in tets below capSeedMinTet: local (default) - the seed node alone is moved inside the
//                           ball of its tets (relaxNode, all tets keep their orientation) until every tet of the ball is above
//                           capSeedMinTet; only seeds that cannot be fixed this way are removed and the core is meshed again.
//                           remesh - the earlier behaviour: every such seed (and its neighbours) removed, whole core meshed again
//   capRecord <file>|off    per-cap record (CSV) of the final mesh, default <case>/kap_arayuz.csv
//   capNarrowGap 4          report class 'dar': D_core < capNarrowGap x h_cap at the cap node (report only)
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace pct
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

// ------------------------------------------------------------------------------------------------ closed forms [M]
// Ideal prism and tet on a common triangle base of area A.
inline double prismVolume(double A, double tN) { return A * tN; }
inline double tetVolume(double A, double H) { return A * H / 3.0; }
// V_tet / V_BL = H / (3 t_N) = 1 / (3 tau_h)
inline double tetPrismRatio(double H, double tN) { return H / (3.0 * tN); }
inline double tauH(double tN, double H) { return tN / H; }
inline double ratioFromTauH(double tau) { return 1.0 / (3.0 * tau); }
// regular tet of edge L: H = sqrt(2/3) L
inline double regularTetHeight(double L) { return std::sqrt(2.0 / 3.0) * L; }
// equal tet and prism volume on the common base: t_N = H / 3 (= 0.272166 L for the regular tet).  A derivation for
// the ideal geometry; not a universal rule and not the 'transition' rule of the project (that one uses L_b).
inline double equalVolumeLastLayer(double L) { return regularTetHeight(L) / 3.0; }
// ideal tet / prism target q* = V_tet / V_BL: t_N = H / (3 q*)
inline double lastLayerForTetTarget(double H, double qStar) { return H / (3.0 * qStar); }

// Geometric layer series before compression / termination: t_k = t_1 r^(k-1), k = 1..N.
inline double layerThickness(double t1, double r, int k) { return t1 * std::pow(r, k - 1); }
inline double firstFromLast(double tN, double r, int N) { return tN / std::pow(r, N - 1); }
inline double totalThickness(double t1, double r, int N)
{
    if (N <= 0) return 0;
    const double a = r - 1.0;
    if (std::abs(a) < 1e-12) return N * t1; // r = 1
    return t1 * std::expm1(N * std::log1p(a)) / a;
}
// Thickness compression at a fixed cap area and fixed core cell: t_N' = lambda t_N  =>  q' = q / lambda.
inline double ratioAfterCompression(double q, double lambda) { return q / lambda; }

// Dual (poly) cell of a tet-mesh BOUNDARY node in the ideal prismatic arrangement [M]: the cap nodes at height 0 and
// one interior node straight above each of them at height delta.  The six nodes of every prism are cospherical, the
// circumcentres of its tets sit at delta / 2, so the dual cell of a cap node is the prism over its surface dual
// polygon with height delta / 2:  l_poly = delta / 2,  q = delta / (2 t_N).
// The same tets against the prism on the common triangle: V_tet / V_BL = delta / (3 t_N).  The poly conversion
// therefore changes the interface ratio by the factor 3/2 in this arrangement (tet level 1  <->  poly level 1.5).
inline double polyEquivalentLengthIdeal(double delta) { return 0.5 * delta; }
inline double polyRatioIdeal(double delta, double tN) { return delta / (2.0 * tN); }
inline double seedHeightForTarget(double qStar, double tN) { return 2.0 * qStar * tN; }
// Second ring (the cell of the seeded node) in the same arrangement, next node spacing s2: height (delta + s2) / 2,
// ratio to the first ring (delta + s2) / delta.  With equal spacing the first ring is a HALF cell: ratio 2.
inline double ringTwoOverRingOneIdeal(double delta, double s2) { return (delta + s2) / delta; }

// ------------------------------------------------------------------------------------------------ measured ratios
struct Ratio
{
    bool valid = false; // A_cap > 0, V_BL > 0, V_poly > 0
    double lPoly = 0, tEq = 0, q = 0, R = 0;
};
// zero / negative volumes or a zero area are a separate invalidity: nothing is clamped and no absolute value is taken
inline Ratio capRatio(double vPoly, double vBl, double aCap)
{
    Ratio r;
    if (!(aCap > 0) || !(vBl > 0) || !(vPoly > 0) || !std::isfinite(vPoly) || !std::isfinite(vBl) || !std::isfinite(aCap)) return r;
    r.valid = true, r.lPoly = vPoly / aCap, r.tEq = vBl / aCap;
    r.q = vPoly / vBl, r.R = r.q >= 1 ? r.q : 1.0 / r.q;
    return r;
}
// alignment at one cap: n unit cap normal (towards the core), d = c_core - c_BL
struct Align
{
    double dn = 0, dt = 0, cosine = 0; // |d.n|, |d - (d.n) n|, (d.n)/|d| (1: centres on the cap normal)
};
inline Align alignment(const V3& d, const V3& n)
{
    Align a;
    const double s = dot(d, n);
    a.dn = std::abs(s);
    a.dt = norm(d - s * n);
    const double l = norm(d);
    a.cosine = l > 0 ? s / l : 0;
    return a;
}

inline double percentileSorted(const std::vector<double>& s, double p)
{
    if (s.empty()) return 0;
    const double x = p / 100.0 * double(s.size() - 1);
    const size_t i = size_t(x);
    if (i + 1 >= s.size()) return s.back();
    return s[i] + (x - double(i)) * (s[i + 1] - s[i]);
}
struct Dist
{
    long n = 0;
    double p10 = 0, p50 = 0, p90 = 0, p95 = 0, p99 = 0, max = 0, min = 0, mean = 0;
    long above[5] = {0, 0, 0, 0, 0}; // report levels (not limits): see levels()
};
inline const double* levels()
{
    static const double l[5] = {1.5, 2, 3, 5, 10};
    return l;
}
inline Dist distribution(std::vector<double> v)
{
    Dist d;
    d.n = long(v.size());
    if (v.empty()) return d;
    std::sort(v.begin(), v.end());
    d.min = v.front(), d.max = v.back();
    d.p10 = percentileSorted(v, 10), d.p50 = percentileSorted(v, 50), d.p90 = percentileSorted(v, 90), d.p95 = percentileSorted(v, 95);
    d.p99 = percentileSorted(v, 99);
    double s = 0;
    for (double x : v) s += x;
    d.mean = s / double(v.size());
    for (int k = 0; k < 5; ++k) d.above[k] = long(v.end() - std::upper_bound(v.begin(), v.end(), levels()[k]));
    return d;
}

// ------------------------------------------------------------------------------------------------ options
struct Options
{
    bool seed = true;        // capSeed (default on for layerMethod first with the HXT tet mesher, see capSeedActive)
    bool seedSet = false;    // capSeed given explicitly in the cfg
    double ratio = 1.5;      // capSeedRatio q*
    double minAspect = 0.5;  // capSeedMinAspect
    double maxAspect = 1.0;  // capSeedMaxAspect
    int layers = 1;          // capSeedLayers
    double growth = 1.3;     // capSeedGrowth
    double gapCells = 3;     // capSeedGapCells
    bool mid = true;         // capSeedMid
    double midSpacing = 0.8; // capSeedMidSpacing
    double clearance = 0.75; // capSeedClearance
    double spacing = 0.5;    // capSeedSpacing
    double sizeScale = 0.7;  // capSizeScale
    double reach0 = 3, reach1 = 8; // capSizeReach
    double minTet = 0.1;     // capSeedMinTet
    int rounds = 2;          // capSeedRounds
    bool localRepair = true; // capSeedRepair local (true) | remesh
    std::string record;      // capRecord ("" = default file, "off")
    double narrowGap = 4;    // capNarrowGap
};
inline bool readKey(const std::string& key, std::istream& s, Options& o)
{
    auto num = [&](double lo, double hi) {
        double v;
        if (!(s >> v) || !std::isfinite(v) || v < lo || v > hi)
            throw std::runtime_error(key + ": a number in [" + std::to_string(lo) + ", " + std::to_string(hi) + "] expected");
        return v;
    };
    auto onoff = [&]() {
        std::string v;
        s >> v;
        if (v != "on" && v != "off") throw std::runtime_error(key + ": on | off");
        return v == "on";
    };
    if (key == "capSeed") o.seed = onoff(), o.seedSet = true;
    else if (key == "capSeedRatio") o.ratio = num(0.25, 100);
    else if (key == "capSeedMinAspect") o.minAspect = num(0.05, 10);
    else if (key == "capSeedMaxAspect") o.maxAspect = num(0.05, 10);
    else if (key == "capSeedLayers") o.layers = int(num(1, 3));
    else if (key == "capSeedGrowth") o.growth = num(1, 4);
    else if (key == "capSeedGapCells") o.gapCells = num(2, 100);
    else if (key == "capSeedMid") o.mid = onoff();
    else if (key == "capSeedMidSpacing") o.midSpacing = num(0, 10);
    else if (key == "capSeedClearance") o.clearance = num(0, 1);
    else if (key == "capSeedSpacing") o.spacing = num(0, 10);
    else if (key == "capSizeScale") o.sizeScale = num(0.3, 1);
    else if (key == "capSizeReach")
    {
        o.reach0 = num(0, 1e6), o.reach1 = num(0, 1e6);
        if (!(o.reach1 > o.reach0)) throw std::runtime_error("capSizeReach: <full> <end> with end > full");
    }
    else if (key == "capSeedMinTet") o.minTet = num(0, 1);
    else if (key == "capSeedRounds") o.rounds = int(num(0, 10));
    else if (key == "capSeedRepair")
    {
        std::string v;
        s >> v;
        if (v != "local" && v != "remesh") throw std::runtime_error(key + ": local | remesh");
        o.localRepair = v == "local";
    }
    else if (key == "capRecord")
    {
        if (!(s >> o.record)) throw std::runtime_error("capRecord: <file> | off");
    }
    else if (key == "capNarrowGap") o.narrowGap = num(0, 1e6);
    else return false;
    if (o.minAspect > o.maxAspect) throw std::runtime_error("capSeedMinAspect must not exceed capSeedMaxAspect");
    return true;
}

// Local compensation of the tet mesher's size overshoot behind the seeded caps [P]: factor on the volume size target
// at distance d from the nearest seeded cap node of tangential size h_cap:
//   s = f0                                   for d <= reach0 h_cap
//   s = f0 + (1 - f0) (d / h_cap - reach0) / (reach1 - reach0)   in between
//   s = 1                                    for d >= reach1 h_cap        (the far field is not changed)
inline double capSizeFactor(double d, double hCap, double f0, double reach0, double reach1)
{
    if (!(hCap > 0) || !(d >= 0)) return 1.0;
    const double t = d / hCap;
    if (t <= reach0) return f0;
    if (t >= reach1) return 1.0;
    return f0 + (1.0 - f0) * (t - reach0) / (reach1 - reach0);
}

// capSeed without an explicit keyword: on with the HXT tet mesher, off with Gmsh Delaunay
inline bool capSeedActive(const Options& o, bool tetHxt) { return o.seedSet ? o.seed : (o.seed && tetHxt); }

// ------------------------------------------------------------------------------------------------ seed height [P]
// Uses together: the real last-layer thickness t_N, the tangential cap size h_cap, the remaining gap D_core.
//   delta_target = 2 q* t_N                                   (ideal prismatic dual: l_poly = delta / 2)
//   delta        = clamp(delta_target, minAspect h_cap, maxAspect h_cap)
//   gap          : the outermost of M seeded layers, z_M, must satisfy z_M <= D_core M / (2M - 2 + gapCells)
//                  (gapCells = 3, M = 1: a third of the gap, so two opposing caps leave the middle third free);
//                  outer layers are dropped first, then delta is reduced; below minAspect h_cap no seed is placed.
// The first core edge is NOT set to t_N: the lower bound keeps the tets near-regular; where t_N << h_cap the
// target q* is not reached and this is reported (limit = 1).
struct SeedHeight
{
    bool ok = false;
    int layers = 0;   // seeded layers that fit
    double delta = 0; // height of the first seeded node above the cap
    int limit = 0;    // 0 target, 1 minAspect, 2 maxAspect, 3 reduced by the gap, 4 rejected by the gap, 5 no thickness / size,
                      // 6 single seed in the middle of a narrow gap (capSeedMid)
};
inline double seedLayerHeight(double delta, double growth, int m) // height of seeded layer m = 1..M above the cap
{
    double z = 0, s = delta;
    for (int k = 1; k <= m; ++k) z += s, s *= growth;
    return z;
}
inline SeedHeight seedHeight(double tN, double hCap, double dCore, const Options& o)
{
    SeedHeight h;
    if (!(tN > 0) || !(hCap > 0) || !std::isfinite(tN) || !std::isfinite(hCap))
    {
        h.limit = 5;
        return h;
    }
    double d = seedHeightForTarget(o.ratio, tN);
    if (d < o.minAspect * hCap) d = o.minAspect * hCap, h.limit = 1;
    else if (d > o.maxAspect * hCap) d = o.maxAspect * hCap, h.limit = 2;
    int M = std::max(1, o.layers);
    if (dCore > 0)
    {
        auto fits = [&](double dd, int m) { return seedLayerHeight(dd, o.growth, m) <= dCore * m / (2.0 * m - 2.0 + o.gapCells); };
        while (M > 1 && !fits(d, M)) --M;
        if (!fits(d, M))
        {
            const double dg = dCore / o.gapCells; // M = 1
            if (dg < o.minAspect * hCap)
            {
                // narrow gap: one node layer in the middle of the gap, shared by the two caps (ideal: l_poly = D_core / 4 instead of D_core / 2)
                if (o.mid && 0.5 * dCore >= o.minAspect * hCap)
                {
                    h.ok = true, h.layers = 1, h.delta = 0.5 * dCore, h.limit = 6;
                    return h;
                }
                h.limit = 4;
                return h;
            }
            d = dg, h.limit = 3;
        }
    }
    h.ok = true, h.layers = M, h.delta = d;
    return h;
}

// ------------------------------------------------------------------------------------------------ seed plan [P]
struct SeedNode
{
    V3 pos, normal;    // cap node and unit cap normal into the core
    double tN = 0;     // real thickness of the last layer at the node
    double hCap = 0;   // tangential size of the cap at the node
    double dCore = -1; // remaining gap along the normal (-1: nothing hit)
    bool eligible = false;
};
struct Seed
{
    int node = -1, layer = 1;
    V3 p;
    double height = 0; // above the cap
    double spacing = 0; // distance to the node below it (cap node or the previous seeded layer)
};
enum Reason { rOk = 0, rNotEligible, rNoThickness, rGap, rBoundaryNear, rSeedNear, rFaceNear, rCount };
inline const char* reasonName(int r)
{
    static const char* n[rCount] = {"yerlesti", "uygun_degil", "kalinlik_yok", "aralik", "sinir_yakin", "tohum_yakin", "yuz_yakin"};
    return n[r];
}
struct SeedPlan
{
    std::vector<Seed> seeds;
    std::vector<int> nodeLayers;  // per node: seeded layers placed
    std::vector<double> nodeDelta; // per node: delta (0: no seed)
    long byReason[rCount] = {0, 0, 0, 0, 0, 0, 0};      // first layer, per node
    long outerDropped[rCount] = {0, 0, 0, 0, 0, 0, 0};  // layers >= 2 that were not placed, by reason
    long limit[7] = {0, 0, 0, 0, 0, 0, 0};           // SeedHeight::limit of the nodes with a seed
    long rolledBackNodes = 0;                        // nodes whose seeds were removed by the candidate check (poor tets)
};
namespace detail
{
struct Grid // uniform hash grid over points; deterministic queries (no iteration over the hash order)
{
    double h = 1;
    std::unordered_map<uint64_t, std::vector<int>> cell;
    std::vector<V3> pt;
    static uint64_t key(long i, long j, long k)
    {
        return (uint64_t(i & 0x1FFFFF) << 42) | (uint64_t(j & 0x1FFFFF) << 21) | uint64_t(k & 0x1FFFFF);
    }
    long idx(double v) const { return long(std::floor(v / h)); }
    // occupied blocks of kB^3 cells: a query box of many cells (a large radius over a fine grid, e.g. seeds in the
    // far field of a large box) looks only into the occupied blocks instead of every empty cell (same cells visited)
    static constexpr long kB = 16;
    std::unordered_set<uint64_t> block;
    static long bdiv(long i) { return i >= 0 ? i / kB : -((-i + kB - 1) / kB); }
    void add(const V3& p)
    {
        const long i = idx(p.x), j = idx(p.y), k = idx(p.z);
        cell[key(i, j, k)].push_back(int(pt.size()));
        block.insert(key(bdiv(i), bdiv(j), bdiv(k)));
        pt.push_back(p);
    }
    // f(cell) for every stored cell in the index box [i0, i1] x [j0, j1] x [k0, k1]; true as soon as f is true
    template <class F>
    static bool cells(const std::unordered_map<uint64_t, std::vector<int>>& m, const std::unordered_set<uint64_t>& blk, long i0, long i1, long j0, long j1,
                      long k0, long k1, F&& f)
    {
        auto range = [&](long a0, long a1, long b0, long b1, long c0, long c1) {
            for (long i = a0; i <= a1; ++i)
                for (long j = b0; j <= b1; ++j)
                    for (long k = c0; k <= c1; ++k)
                    {
                        const auto it = m.find(key(i, j, k));
                        if (it != m.end() && f(it->second)) return true;
                    }
            return false;
        };
        if (double(i1 - i0 + 1) * double(j1 - j0 + 1) * double(k1 - k0 + 1) <= double(4 * kB * kB * kB)) return range(i0, i1, j0, j1, k0, k1);
        for (long I = bdiv(i0); I <= bdiv(i1); ++I)
            for (long J = bdiv(j0); J <= bdiv(j1); ++J)
                for (long K = bdiv(k0); K <= bdiv(k1); ++K)
                    if (blk.count(key(I, J, K)) &&
                        range(std::max(i0, I * kB), std::min(i1, I * kB + kB - 1), std::max(j0, J * kB), std::min(j1, J * kB + kB - 1), std::max(k0, K * kB),
                              std::min(k1, K * kB + kB - 1)))
                        return true;
        return false;
    }
    // true if a stored point other than 'skip' lies closer than r to p
    bool anyWithin(const V3& p, double r, int skip = -1) const
    {
        const double r2 = r * r;
        return cells(cell, block, idx(p.x - r), idx(p.x + r), idx(p.y - r), idx(p.y + r), idx(p.z - r), idx(p.z + r), [&](const std::vector<int>& v) {
            for (int q : v)
            {
                if (q == skip) continue;
                const V3 d = pt[q] - p;
                if (dot(d, d) < r2) return true;
            }
            return false;
        });
    }
};
} // namespace detail

// distance from point p to triangle a b c (Ericson, Real-Time Collision Detection 5.1.5)
inline double pointTriangleDistance(const V3& p, const V3& a, const V3& b, const V3& c)
{
    const V3 ab = b - a, ac = c - a, ap = p - a;
    const double d1 = dot(ab, ap), d2 = dot(ac, ap);
    if (d1 <= 0 && d2 <= 0) return norm(ap);
    const V3 bp = p - b;
    const double d3 = dot(ab, bp), d4 = dot(ac, bp);
    if (d3 >= 0 && d4 <= d3) return norm(bp);
    const double vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0) return norm(ap - (d1 / (d1 - d3)) * ab);
    const V3 cp = p - c;
    const double d5 = dot(ab, cp), d6 = dot(ac, cp);
    if (d6 >= 0 && d5 <= d6) return norm(cp);
    const double vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) return norm(ap - (d2 / (d2 - d6)) * ac);
    const double va = d3 * d6 - d5 * d4;
    if (va <= 0 && (d4 - d3) >= 0 && (d5 - d6) >= 0) return norm(bp - ((d4 - d3) / ((d4 - d3) + (d5 - d6))) * (c - b));
    const double den = va + vb + vc;
    if (!(den > 0)) return norm(ap);
    const double v = vb / den, w = vc / den;
    return norm(ap - v * ab - w * ac);
}
namespace detail
{
struct TriGrid // triangles in every grid cell their bounding box overlaps
{
    double h = 1;
    std::unordered_map<uint64_t, std::vector<int>> cell;
    // (v33.2) a triangle whose bounding box covers more than bigCells cells goes into a coarse grid (cell coarse x h)
    // instead: far-field triangles of a large box (gen5 with a 50 m box: 1250 mm triangles, 10 mm cells) put ~1e8
    // entries into the fine grid (6 GB, out of memory).  Only the candidates change: every triangle whose bounding box
    // meets the query box is still visited and the caller decides by the exact distance (an "any" test: the result does
    // not depend on the order or on repeated visits).
    static constexpr long bigCells = 4096, coarse = 64;
    std::unordered_map<uint64_t, std::vector<int>> cellC;
    long idx(double v) const { return long(std::floor(v / h)); }
    long idxC(double v) const { return long(std::floor(v / (h * coarse))); }
    void add(int t, const V3& a, const V3& b, const V3& c)
    {
        const long i0 = idx(std::min({a.x, b.x, c.x})), i1 = idx(std::max({a.x, b.x, c.x}));
        const long j0 = idx(std::min({a.y, b.y, c.y})), j1 = idx(std::max({a.y, b.y, c.y}));
        const long k0 = idx(std::min({a.z, b.z, c.z})), k1 = idx(std::max({a.z, b.z, c.z}));
        if (double(i1 - i0 + 1) * double(j1 - j0 + 1) * double(k1 - k0 + 1) > double(bigCells))
        {
            const long I0 = idxC(std::min({a.x, b.x, c.x})), I1 = idxC(std::max({a.x, b.x, c.x}));
            const long J0 = idxC(std::min({a.y, b.y, c.y})), J1 = idxC(std::max({a.y, b.y, c.y}));
            const long K0 = idxC(std::min({a.z, b.z, c.z})), K1 = idxC(std::max({a.z, b.z, c.z}));
            for (long i = I0; i <= I1; ++i)
                for (long j = J0; j <= J1; ++j)
                    for (long k = K0; k <= K1; ++k) cellC[Grid::key(i, j, k)].push_back(t);
            return;
        }
        for (long i = i0; i <= i1; ++i)
            for (long j = j0; j <= j1; ++j)
                for (long k = k0; k <= k1; ++k) cell[Grid::key(i, j, k)].push_back(t), block.insert(Grid::key(Grid::bdiv(i), Grid::bdiv(j), Grid::bdiv(k)));
    }
    std::unordered_set<uint64_t> block; // occupied blocks of the fine grid (see Grid::cells)
    // f(t) for the triangles of every cell that meets the box [lo, hi] (fine, then coarse); true as soon as f is true
    template <class F>
    bool any(const V3& lo, const V3& hi, F&& f) const
    {
        for (int g = 0; g < 2; ++g)
        {
            const auto& m = g == 0 ? cell : cellC;
            if (m.empty()) continue;
            auto ix = [&](double v) { return g == 0 ? idx(v) : idxC(v); };
            const long i0 = ix(lo.x), i1 = ix(hi.x), j0 = ix(lo.y), j1 = ix(hi.y), k0 = ix(lo.z), k1 = ix(hi.z);
            if (g == 0)
            {
                if (Grid::cells(m, block, i0, i1, j0, j1, k0, k1, [&](const std::vector<int>& v) {
                        for (int t : v)
                            if (f(t)) return true;
                        return false;
                    }))
                    return true;
                continue;
            }
            for (long a = i0; a <= i1; ++a)
                for (long b = j0; b <= j1; ++b)
                    for (long c = k0; c <= k1; ++c)
                    {
                        const auto it = m.find(Grid::key(a, b, c));
                        if (it == m.end()) continue;
                        for (int t : it->second)
                            if (f(t)) return true;
                    }
        }
        return false;
    }
};
} // namespace detail

// nodes: every node of the core boundary (cap nodes and nodes of boundaries without layers); only 'eligible' nodes
// get seeds, all nodes take part in the clearance test.  Deterministic: nodes in index order, layer by layer.
// Scale free: every test is a ratio of lengths of the model.
// tris (optional): triangles of the core boundary (node indices).  A seed at height z is dropped (reason yuz_yakin) if
// a triangle that does not contain its node is closer than capSeedClearance x z, or if it stands lower than
// capSeedClearance x z / 2 above the plane of a triangle of its own node (flat tets on the cap).
inline SeedPlan planSeeds(const std::vector<SeedNode>& nodes, const Options& o, const std::vector<std::array<int, 3>>* tris = nullptr)
{
    SeedPlan P;
    const int n = int(nodes.size());
    P.nodeLayers.assign(n, 0), P.nodeDelta.assign(n, 0.0);
    if (n == 0) return P;
    std::vector<double> hs;
    for (auto& c : nodes)
        if (c.hCap > 0 && std::isfinite(c.hCap)) hs.push_back(c.hCap);
    if (hs.empty()) return P;
    std::sort(hs.begin(), hs.end());
    const double hGrid = std::max(hs[hs.size() / 2], 1e-300);
    detail::Grid gb, gs;
    gb.h = gs.h = hGrid;
    for (auto& c : nodes) gb.add(c.pos);
    detail::TriGrid gt;
    gt.h = 2 * hGrid;
    if (tris)
        for (size_t t = 0; t < tris->size(); ++t) gt.add(int(t), nodes[(*tris)[t][0]].pos, nodes[(*tris)[t][1]].pos, nodes[(*tris)[t][2]].pos);
    auto faceNear = [&](const V3& p, double z, int i) {
        if (!tris || !(o.clearance > 0)) return false;
        const double r = o.clearance * z;
        return gt.any(p - V3{r, r, r}, p + V3{r, r, r}, [&](int t) {
            const auto& q = (*tris)[t];
            const bool own = q[0] == i || q[1] == i || q[2] == i;
            return pointTriangleDistance(p, nodes[q[0]].pos, nodes[q[1]].pos, nodes[q[2]].pos) < (own ? 0.5 * r : r);
        });
    };
    std::vector<SeedHeight> sh(n);
    for (int i = 0; i < n; ++i)
    {
        const SeedNode& c = nodes[i];
        if (!c.eligible || !(norm(c.normal) > 0))
        {
            P.byReason[rNotEligible]++;
            continue;
        }
        sh[i] = seedHeight(c.tN, c.hCap, c.dCore, o);
        if (!sh[i].ok) P.byReason[sh[i].limit == 4 ? rGap : rNoThickness]++;
    }
    const int M = std::max(1, o.layers);
    for (int m = 1; m <= M; ++m)
        for (int i = 0; i < n; ++i)
        {
            if (!sh[i].ok) continue;
            if (m > 1 && P.nodeLayers[i] != m - 1) continue; // the layer below was not placed
            long* cnt = m == 1 ? P.byReason : P.outerDropped;
            if (m > sh[i].layers)
            {
                cnt[rGap]++;
                continue;
            }
            const SeedNode& c = nodes[i];
            const double z = seedLayerHeight(sh[i].delta, o.growth, m);
            const V3 p = c.pos + z * c.normal;
            if (o.clearance > 0 && gb.anyWithin(p, o.clearance * z, i))
            {
                cnt[rBoundaryNear]++;
                continue;
            }
            if (faceNear(p, z, i))
            {
                cnt[rFaceNear]++;
                continue;
            }
            const double sp = sh[i].limit == 6 ? std::max(o.spacing, o.midSpacing) : o.spacing;
            if (sp > 0 && gs.anyWithin(p, sp * c.hCap))
            {
                cnt[rSeedNear]++;
                continue;
            }
            gs.add(p);
            Seed s;
            s.node = i, s.layer = m, s.p = p, s.height = z, s.spacing = z - (m > 1 ? seedLayerHeight(sh[i].delta, o.growth, m - 1) : 0.0);
            P.seeds.push_back(s);
            P.nodeLayers[i] = m;
            if (m == 1) P.nodeDelta[i] = sh[i].delta, P.byReason[rOk]++, P.limit[sh[i].limit]++;
        }
    return P;
}

// ------------------------------------------------------------------------------------------------ local repair [P]+[D]
// Measured (sahip/hxt, 4 + 1 poor seeded tets in two HXT meshings of ~947 000 tets): every poor tet is made of two
// neighbouring cap nodes and their two seeds.  With (nearly) parallel cap normals and equal seed heights these four
// points form a (nearly) planar rectangle, i.e. four cospherical points - the degenerate case of the Delaunay kernel -
// and the tet mesher sometimes leaves that flat tet in place (shape 0.006 .. 0.09).  It is not tied to a gap,
// clearance, curvature or spacing condition (diagnostics PM_DIAG_SEED): it cannot be predicted from the plan.
// Repair: only the seed node moves, inside the ball of its tets; the connectivity is unchanged.  Every tet of the
// ball keeps its orientation (signed volume > 0 after the sign of the original tet), which is the condition for the
// node to stay inside the kernel of its ball, so the tet mesh stays valid and conforming; the boundary and every
// other node are untouched.  Objective: the smallest shape 6 sqrt(6) V / (l_max A) of the ball (the measure of the
// candidate check).  Deterministic pattern search (fixed directions and order, step halving).
struct BallTet
{
    std::array<V3, 4> p; // the tet; p[k] is the free node (its value here is ignored)
    int k = 0;
    double sign = 1;     // orientation of the original tet (+1 / -1)
};
// shape 6 sqrt(6) V / (l_max A) with V the SIGNED volume times 'sign' (<= 0: inverted or flat)
inline double tetShapeSigned(const V3& a, const V3& b, const V3& c, const V3& d, double sign)
{
    const double V = sign * dot(cross(b - a, c - a), d - a) / 6.0;
    const V3* p[4] = {&a, &b, &c, &d};
    double lmax = 0, A = 0;
    for (int i = 0; i < 4; ++i)
        for (int j = i + 1; j < 4; ++j) lmax = std::max(lmax, norm(*p[i] - *p[j]));
    for (int i = 0; i < 4; ++i) A += 0.5 * norm(cross(*p[(i + 1) % 4] - *p[i], *p[(i + 2) % 4] - *p[i]));
    if (!(lmax > 0) || !(A > 0)) return -1;
    return 6.0 * std::sqrt(6.0) * V / (lmax * A);
}
inline double ballMinShape(const std::vector<BallTet>& ball, const V3& x)
{
    double q = 1e300;
    for (const BallTet& t : ball)
    {
        std::array<V3, 4> p = t.p;
        p[t.k] = x;
        q = std::min(q, tetShapeSigned(p[0], p[1], p[2], p[3], t.sign));
    }
    return q;
}
// Moves x inside its ball to raise the smallest shape; h: length scale of the ball (first step 0.25 h, last 1e-3 h).
// Returns the new position (x itself if nothing better was found); qBefore / qAfter: smallest shape of the ball.
inline V3 relaxNode(const std::vector<BallTet>& ball, const V3& x, double h, double& qBefore, double& qAfter)
{
    static const double r = 1.0 / std::sqrt(3.0);
    static const V3 dir[14] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}, {r, r, r}, {-r, -r, -r},
                               {r, r, -r}, {-r, -r, r}, {r, -r, r}, {-r, r, -r}, {-r, r, r}, {r, -r, -r}};
    V3 best = x;
    double qb = ballMinShape(ball, x);
    qBefore = qb;
    double step = 0.25 * h;
    for (int it = 0; it < 400 && step > 1e-3 * h; ++it)
    {
        V3 cand = best;
        double qc = qb;
        for (const V3& d : dir)
        {
            const V3 y = best + step * d;
            const double q = ballMinShape(ball, y);
            if (q > qc) qc = q, cand = y;
        }
        if (qc > qb) best = cand, qb = qc;
        else step *= 0.5;
    }
    qAfter = qb;
    return best;
}

// Rollback of single seeds: all seeds of the given nodes leave the plan (the caller meshes the core again).
inline long removeSeedsOfNodes(SeedPlan& P, const std::vector<char>& dropNode)
{
    std::vector<Seed> keep;
    long n = 0;
    for (auto& s : P.seeds)
        if (s.node >= 0 && s.node < int(dropNode.size()) && dropNode[s.node]) ++n;
        else keep.push_back(s);
    for (size_t i = 0; i < dropNode.size() && i < P.nodeLayers.size(); ++i)
        if (dropNode[i] && P.nodeLayers[i] > 0) P.nodeLayers[i] = 0, P.nodeDelta[i] = 0, P.rolledBackNodes++;
    P.seeds.swap(keep);
    return n;
}

// ------------------------------------------------------------------------------------------------ per-cap record
// One record per real cap: the last layer cell of a column and the core cell on the other side of its top face.
// 'side' records are BL / core contacts that are NOT a cap (side faces next to a layer termination); they are
// reported separately and never mixed into the cap distribution.
struct CapRecord
{
    int kind = 0;          // 0 cap, 1 side contact
    int blCell = -1, coreCell = -1, column = -1, layer = 0, layersOfColumn = 0, patch = -1, node = -1;
    int capsOfNode = 1;    // caps that belong to the same surface node (> 1: the node lies on a feature edge / patch border: sector polygons)
    int nFaces = 0;        // mesh faces the contact consists of (a cap may be cut into parts by the PLANAR stage)
    double area = 0;       // sum of the face areas
    double vBl = 0, vPoly = 0;
    Ratio r;
    Align a;
    double tN = 0;         // |(c_top - c_bottom) . n| of the last layer cell (face centres); 0 for side contacts
    double hCap = 0;       // 2 sqrt(A / pi)
    double warp = 0;       // largest 1 - |sum A| / sum |fan areas| of its faces
    double minFaceFrac = 1; // smallest face area / total contact area
    double nonOrthoDeg = 0; // angle between the face normal and the line of the two cell centres
    int narrow = 0;        // 1: D_core < capNarrowGap x h_cap at the cap node
    int state = 0;         // CapNode state of the column node (1 all layers, 2 fewer, 3 none)
    double compression = 1;
    V3 centre;
};
struct Summary
{
    long n = 0, invalid = 0;
    Dist q, R, lPoly, tEq, dnT, dtH, nonOrtho, warp, lOverT;
    long smallFace = 0; // contacts with a face below 5 % of the contact area
    long multiFace = 0;
};
template <class Pred>
inline Summary summarize(const std::vector<CapRecord>& rec, Pred take)
{
    Summary s;
    std::vector<double> q, R, lp, te, dn, dt, no, w;
    for (auto& c : rec)
    {
        if (!take(c)) continue;
        s.n++;
        if (!c.r.valid)
        {
            s.invalid++;
            continue;
        }
        q.push_back(c.r.q), R.push_back(c.r.R), lp.push_back(c.r.lPoly), te.push_back(c.r.tEq);
        if (c.tN > 0) dn.push_back(c.a.dn / c.tN);
        if (c.hCap > 0) dt.push_back(c.a.dt / c.hCap);
        no.push_back(c.nonOrthoDeg), w.push_back(c.warp);
        s.smallFace += c.minFaceFrac < 0.05, s.multiFace += c.nFaces > 1;
    }
    s.q = distribution(q), s.R = distribution(R), s.lPoly = distribution(lp), s.tEq = distribution(te);
    s.dnT = distribution(dn), s.dtH = distribution(dt), s.nonOrtho = distribution(no), s.warp = distribution(w);
    return s;
}
inline void printSummary(std::FILE* f, const char* scope, const Summary& s)
{
    std::fprintf(f, "[CAPTRANS] olcu=q kapsam=%s n=%ld gecersiz=%ld p10=%.6g p50=%.6g p90=%.6g p95=%.6g p99=%.6g max=%.6g ort=%.6g ust_1.5=%ld ust_2=%ld "
                    "ust_3=%ld ust_5=%ld ust_10=%ld\n", scope, s.n, s.invalid, s.q.p10, s.q.p50, s.q.p90, s.q.p95, s.q.p99, s.q.max, s.q.mean, s.q.above[0],
                 s.q.above[1], s.q.above[2], s.q.above[3], s.q.above[4]);
    std::fprintf(f, "[CAPTRANS] olcu=R kapsam=%s n=%ld p50=%.6g p90=%.6g p95=%.6g p99=%.6g max=%.6g ust_1.5=%ld ust_2=%ld ust_3=%ld ust_5=%ld ust_10=%ld\n",
                 scope, s.R.n, s.R.p50, s.R.p90, s.R.p95, s.R.p99, s.R.max, s.R.above[0], s.R.above[1], s.R.above[2], s.R.above[3], s.R.above[4]);
    std::fprintf(f, "[CAPTRANS] olcu=hizalanma kapsam=%s l_poly p50=%.6g t_BL_eq p50=%.6g | d_n/t_N p50=%.4f p90=%.4f p99=%.4f | d_t/h_kap p50=%.4f p90=%.4f "
                    "p99=%.4f | dik_olmama_derece p50=%.2f p90=%.2f p99=%.2f max=%.2f | carpiklik p50=%.4g p99=%.4g max=%.4g | kucuk_yuzlu=%ld "
                    "cok_parcali=%ld\n", scope, s.lPoly.p50, s.tEq.p50, s.dnT.p50, s.dnT.p90, s.dnT.p99, s.dtH.p50, s.dtH.p90, s.dtH.p99, s.nonOrtho.p50,
                 s.nonOrtho.p90, s.nonOrtho.p99, s.nonOrtho.max, s.warp.p50, s.warp.p99, s.warp.max, s.smallFace, s.multiFace);
}
inline std::string jsonDist(const Dist& d)
{
    char b[512];
    std::snprintf(b, sizeof b, "{\"n\":%ld,\"p10\":%.9g,\"p50\":%.9g,\"p90\":%.9g,\"p95\":%.9g,\"p99\":%.9g,\"max\":%.9g,\"ort\":%.9g,\"ust_1.5\":%ld,"
                               "\"ust_2\":%ld,\"ust_3\":%ld,\"ust_5\":%ld,\"ust_10\":%ld}", d.n, d.p10, d.p50, d.p90, d.p95, d.p99, d.max, d.mean, d.above[0],
                  d.above[1], d.above[2], d.above[3], d.above[4]);
    return b;
}
inline std::string jsonSummary(const Summary& s)
{
    std::ostringstream o;
    o << "{\"n\":" << s.n << ",\"gecersiz\":" << s.invalid << ",\"q\":" << jsonDist(s.q) << ",\"R\":" << jsonDist(s.R) << ",\"l_poly\":" << jsonDist(s.lPoly)
      << ",\"t_BL_eq\":" << jsonDist(s.tEq) << ",\"dn_tN\":" << jsonDist(s.dnT) << ",\"dt_hkap\":" << jsonDist(s.dtH) << ",\"dik_olmama_derece\":"
      << jsonDist(s.nonOrtho) << ",\"carpiklik\":" << jsonDist(s.warp) << ",\"kucuk_yuzlu\":" << s.smallFace << ",\"cok_parcali\":" << s.multiFace << "}";
    return o.str();
}
} // namespace pct
