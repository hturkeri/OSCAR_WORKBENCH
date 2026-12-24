// pm_localrepair.hpp - local, quality-targeted point relocation for the few faces of a finished polyhedral mesh that
// are still beyond the quality limits (standard library only; polyMesher runs it automatically, [AUTO-BL]).
//
// Why: the global optimisers of polyMesher minimise a penalty summed over the whole mesh, with the layer structure
// frozen or validated column by column.  At a few BL junctions (a sharp edge where the layers end, a concave corner
// with converging columns, the wedge of a thickness ramp) a handful of faces stay above maxNonOrtho / maxSkewness or
// get a face pyramid of the wrong sign.  A global re-mesh moves such failures elsewhere; this repair works only on the
// cells around those faces and keeps everything else bit for bit.
//
// What it does (all deterministic, serial, in a fixed order; no transcendental function decides a move):
//   region   the cells of the failing faces and 'rings' layers of face neighbours; movable = the points of those cells
//            that the caller did not fix (fixed[v] = 1), or that slide in a given plane (fixed[v] = 2, planar boundary);
//   measure  per face: OpenFOAM non-orthogonality and skewness with the exact OpenFOAM cell centres (pyramid
//            decomposition about the mean of the face centres), face pyramids of both cells, cell volumes, flatness and
//            the face part of the orthogonal quality - the expressions of polyMesher's checkQuality;
//   penalty  per face: invalid (pyramid / volume) 1e6 x (1 + depth of the inversion: a slope towards validity);
//            (180/pi)^2 (cos t - cos a)^2 when the angle a is above the target t = maxNonOrtho - margin (keepBelow: a
//            face below t at the start keeps its own start angle + 0.5 deg as target), 100 (skew - (maxSkew - 0.2))^2,
//            1e4 (0.1 - qf)^2 below orthogonal quality 0.1, 1e4 (f0 - flat)^2 below min(start flatness, flatCap);
//   search   pattern search per point (26 directions, first step 0.3 x the shortest incident edge, halved 5 times);
//            a move is kept only if the penalty over every face of every cell around the point drops by more than
//            1e-12 (1 + penalty), the layer-order constraints hold and the point stays inside its displacement bound
//            (layer points: rMax from their join position; sliding points: slideMax x their shortest edge) - a point
//            outside its bound may still move back towards it.  Only points whose neighbourhood changed in the last
//            pass are tried again; at most 64 kept moves per point and step level.  Optional early stop when the
//            passes make no progress (Params::stallFail / stallWorst).
//   columns  (v34) a layer column above a wall point that slides in an exactly planar wall (fixed[v] = 3) is also
//            moved as a whole, in the wall plane (8 directions, first step 0.3 x the shortest wall edge at its wall
//            point, halved 5 times; at most colSlideMax x that edge in total): every layer height and column step
//            stays as it is.  This is the move for a defect of the wall polygons themselves - a side face of the
//            prisms almost along the line of its two cell centres, the same at every level of the stack - which no
//            single point can mend (see tryColumn).  PM_LR_NOCOLUMN=1 switches it off.
//   gradient (experimental, off: PM_LR_GRAD=<iterations>) all points together along an L-BFGS direction of the same
//            penalty before the pattern search (see gradStage; measured: no fewer failing faces than the pattern search).
//   speed    local numbering and flat arrays for everything a trial reads, the geometry of a rejected trial restored
//            instead of recomputed, the penalty sum of a trial given up as soon as it cannot be accepted (see run());
//            repair() remembers the last searches by a hash of their input.  Diagnostics (environment): PM_LR_DUMP=<file>
//            writes the input of every repair() call (tools/lr_harness.cpp reruns the search from it), PM_LR_STATS=1 one
//            line of counters per search, PM_LR_TRACE=1 one line per pass, PM_LR_NOMEMO=1 no reuse of an earlier search.
//   held     (v36) heldTouch / releaseHeld: a second search for the faces left failing with every point fixed by the
//            caller's periodic-cell rule (see there; polyMesher stage 2b, PM_LR_NOPERFREE=1 switches it off);
//   result   positions before the search of every moved point (Report::undo), so that the caller can roll back
//            without a copy of the mesh; the caller compares its full check before / after (keepRepair below).
#ifndef PM_LOCALREPAIR_HPP
#define PM_LOCALREPAIR_HPP

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <vector>

namespace plr
{
struct V
{
    double x = 0, y = 0, z = 0;
};
inline V operator+(const V& a, const V& b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V operator-(const V& a, const V& b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V operator*(double s, const V& a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(const V& a, const V& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V cross(const V& a, const V& b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline double mag(const V& a) { return std::sqrt(dot(a, a)); }

struct Params
{
    double maxNonOrtho = 70, maxSkew = 4;
    double margin = 2;        // target angle = maxNonOrtho - margin (a little room for the final checker's round-off)
    int rings = 2;            // face-neighbour rings around the cells of the failing faces
    int maxPasses = 40;       // pattern-search passes over the movable points
    double stepRel = 0.3;     // first step: stepRel x shortest edge at the point
    int stepLevels = 6;       // step halvings
    bool signedCentre = false; // face centre with signed fan weights (polyMesher 'faceCentre signed')
    bool diagonals = true;    // 26 search directions (axes + diagonals); false: the 6 axis directions
    double oqFloor = 0.1;     // face part of the orthogonal quality, cos(S, C_f - C_cell): penalised below this
    double flatCap = 0.9;     // face flatness |S| / sum of the fan areas: penalised below min(its start value, flatCap)
    double slideMax = 0.5;    // sliding points: largest displacement, x their shortest incident edge
    bool keepBelow = false;   // faces below the target at the start are penalised above their own start angle + 0.5 deg
    // Early stop of a search without progress (0: off).  After every pass the region is measured: count = 1000 x invalid
    // faces + faces beyond the limits, and its worst angle.  A pass makes progress when the count drops below the best
    // so far, or (count 0) the worst angle drops more than stallDeg below the value of the last progress.
    double stallDeg = 0.01;
    int stallFail = 0;        // passes without progress after which the search stops while the region still fails (count > 0)
    int stallWorst = 0;       // the same while the region meets the limits (count 0: the margin stage works on the worst angle)
    // Poor decomposition tet of a face in the penalty (1e3 for a new one).  false (the form until v33.9): the centre fan
    // fails AND no vertex fan is positive - fewer faces than the final check counts.  true: the test of checkQuality
    // (centre fan fails OR no vertex fan positive), whose count vetoes a repair in keepRepair: the search to use when
    // the first one was refused by that veto.
    bool tetChecker = false;
    // Experimental gradient stage before the pattern search (see Repairer::gradStage): all movable points of the
    // region move together along a quasi-Newton (L-BFGS) direction of the same penalty, with a backtracking line
    // search; the pattern search then starts from its result.  0: off (default; PM_LR_GRAD=<n> sets it).
    int gradIters = 0;
    // Column moves (0: off).  A layer column whose wall point slides in an exactly planar wall (fixed[v] = 3) is also
    // tried as a whole: every point of it moves by the same vector in the wall plane, at most colSlideMax x the
    // shortest wall edge at its wall point (see Repairer::tryColumn).  Without points marked 3 nothing changes.
    double colSlideMax = 0.5;
    // Hard angle cap in degrees (0: off).  The angle term of the penalty is a squared cosine difference and levels off
    // towards 90 deg, so a search may trade a large skewness for a face near 90 deg.  With a cap, a face above
    // capAngle - capMargin adds capWeight x (cosine difference to that angle, in degrees)^2, and a pass makes progress
    // first by fewer faces above the cap.
    double capAngle = 0, capMargin = 1, capWeight = 100;
};
// layer order: dot(p[hi] - p[lo], u) must stay >= minDot (the column steps of the BL structure)
struct OrderCon
{
    int lo = -1, hi = -1;
    V u;
    double minDot = 0;
    V x0;              // displacement bound of the point hi: |p[hi] - x0| <= rMax (rMax <= 0: none)
    double rMax = 0;
};
struct Report
{
    int facesBefore = 0, facesAfter = 0; // faces of the region beyond the limits (angle or skew)
    int invBefore = 0, invAfter = 0;     // invalid faces of the region (face pyramid / cell volume)
    double worstBefore = 0, worstAfter = 0;
    long long movesKept = 0, pointsMoved = 0, regionCells = 0, movablePoints = 0, columnMoves = 0;
    int passes = 0;
    bool stalled = false;  // the search stopped early (Params::stallFail / stallWorst)
    double maxSlide = 0;   // largest displacement of a sliding (boundary) point
    int capBefore = 0, capAfter = 0;       // faces above Params::capAngle (0 without a cap)
    double skewBefore = 0, skewAfter = 0;  // largest skewness of the region
    std::vector<int> left; // faces of the region still beyond the limits / invalid after the search
    std::vector<std::pair<int, V>> undo; // start position of every moved point (roll back without a copy of the mesh)
};

// Keep rule of a repair (the caller's full check before / after): nothing that decides validity may get worse - open
// cells, face order, turned-over layer steps, invalid faces - and the score 1000 x invalid faces + cells beyond the limits
// must drop (on a tie: a lower worst angle, then fewer poor decomposition tets / warped faces); those two counts never
// fail the final check and veto only a repair that more than doubles them.  All counts relative to the state before: a repair that halves the invalid faces is kept.
struct CheckCounts
{
    double openMax = 0, nonOrthMax = 0;
    long long orderErr = 0, turned = 0, invalid = 0, badCells = 0, faceTet = 0, warp = 0, faces = 0;
    long long overCap = 0; // faces above the hard angle cap (0 without a cap)
};
inline bool keepRepair(const CheckCounts& a, const CheckCounts& b)
{
    // open cells: the final check asks openMax < 1e-9.  Below that the value is round-off of the area sums (1e-16),
    // which a repair changes at random in either direction: only a mesh that is open afterwards, and more than before,
    // is refused.  (Until v33.9 any increase refused the repair: keskin_kama with the Gmsh kernel, 126 -> 69 cells
    // beyond the limits, was rolled back by a difference in the 16th digit.)
    if ((b.openMax >= 1e-9 && b.openMax > a.openMax) || b.orderErr > a.orderErr || b.turned > a.turned) return false;
    // poor decomposition tets (particle tracking only) and strongly warped faces (flatness < 0.5) are reported by the
    // final check but never fail it: they only veto a repair that more than doubles them (the search penalises every
    // new one anyway), and decide a tie
    if (b.faceTet > 2 * a.faceTet + 10 || b.warp > 2 * a.warp + 10) return false;
    // hard angle cap: with the same or fewer invalid faces, fewer faces above the cap come before the count of cells
    if (b.invalid <= a.invalid && b.overCap != a.overCap) return b.overCap < a.overCap;
    const long long s0 = 1000LL * a.invalid + a.badCells, s1 = 1000LL * b.invalid + b.badCells;
    if (s1 != s0) return s1 < s0;
    if (b.nonOrthMax != a.nonOrthMax) return b.nonOrthMax < a.nonOrthMax;
    return b.faceTet + b.warp < a.faceTet + a.warp;
}

// true: keepRepair refuses b only because of its count of poor decomposition tets (the search with Params::tetChecker,
// which penalises exactly the faces that count, is then worth a second try)
inline bool refusedByTetsOnly(const CheckCounts& a, const CheckCounts& b)
{
    if (keepRepair(a, b)) return false;
    CheckCounts b2 = b;
    b2.faceTet = std::min(b.faceTet, a.faceTet);
    return keepRepair(a, b2);
}

// (v36) Points held by a rule of the caller that is wider than validity needs - polyMesher fixes every point of a cell
// with a periodic face, although only the points ON the periodic patches must stay for the two patches to match.  A
// failing face whose cells consist of such points has no movable point: no pass of the search can mend it (measured:
// the one or two invalid faces left on aerojet_kaba_bl / aerojet_bl with reserved insertion, a small cell squeezed
// between two cells on the periodic patch; docs/yerel_onarim_periyodik.md).  The caller keeps the list of the
// INTERIOR points held only by that rule and, when the mesh still fails after the first search, asks:
//   heldTouch    does a cell of a face still failing have a held point?  (the trigger: otherwise nothing changes)
//   releaseHeld  the fixed marks with the held points free again (returns how many); boundary points are never in
//                the list, so every patch - the periodic ones included - keeps its points.
template <class Faces>
inline bool heldTouch(const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh, int nCells, const std::vector<int>& left,
                      const std::vector<char>& held)
{
    const int nF = int(faces.size()), nI = int(neigh.size());
    std::vector<char> cell(size_t(nCells), 0);
    for (int f : left)
    {
        cell[size_t(owner[size_t(f)])] = 1;
        if (f < nI) cell[size_t(neigh[size_t(f)])] = 1;
    }
    for (int f = 0; f < nF; ++f)
        if (cell[size_t(owner[size_t(f)])] || (f < nI && cell[size_t(neigh[size_t(f)])]))
            for (int v : faces[size_t(f)])
                if (held[size_t(v)]) return true;
    return false;
}
inline long long releaseHeld(std::vector<char>& fixed, const std::vector<char>& held)
{
    long long n = 0;
    for (size_t v = 0; v < fixed.size() && v < held.size(); ++v)
        if (held[v] && fixed[v] == 1) fixed[v] = 0, ++n;
    return n;
}

// Face centre / area vector as polyMesher's faceGeom (and OpenFOAM): triangle fan about the vertex average.
template <class Pt, class F>
inline void faceGeom(const std::vector<Pt>& pts, const F& f, bool signedCentre, V& C, V& S, double* flat = nullptr)
{
    const size_t n = f.size();
    V avg;
    for (size_t i = 0; i < n; ++i) avg = avg + V{pts[f[i]].x, pts[f[i]].y, pts[f[i]].z};
    avg = (1.0 / double(n)) * avg;
    V sumN, sumAC;
    double sumA = 0, den = 0;
    if (signedCentre)
        for (size_t i = 0; i < n; ++i)
        {
            const V a{pts[f[i]].x, pts[f[i]].y, pts[f[i]].z}, b{pts[f[i + 1 < n ? i + 1 : 0]].x, pts[f[i + 1 < n ? i + 1 : 0]].y, pts[f[i + 1 < n ? i + 1 : 0]].z};
            sumN = sumN + 0.5 * cross(a - avg, b - avg);
        }
    V W = sumN;
    if (signedCentre) sumN = V{};
    for (size_t i = 0; i < n; ++i)
    {
        const auto& pa = pts[f[i]];
        const auto& pb = pts[f[i + 1 < n ? i + 1 : 0]];
        const V a{pa.x, pa.y, pa.z}, b{pb.x, pb.y, pb.z};
        const V nn = 0.5 * cross(a - avg, b - avg);
        const double A = mag(nn);
        const double al = signedCentre ? (dot(nn, W) >= 0 ? A : -A) : A;
        sumN = sumN + nn;
        sumA += A, den += al;
        sumAC = sumAC + (al / 3.0) * (a + b + avg);
    }
    S = sumN;
    if (signedCentre) C = std::abs(den) > 1e-12 * sumA ? (1.0 / den) * sumAC : avg;
    else C = sumA > 0 ? (1.0 / sumA) * sumAC : avg;
    if (flat) *flat = sumA > 0 ? mag(sumN) / sumA : 1;
}

template <class Pt, class Faces>
class Repairer
{
public:
    // fixed[v]: 0 free, 1 fixed, 2 slides in the plane with the normal slide[v] (planar boundary: the point stays on it),
    // 3 as 2 and the wall around the point is exactly planar: its layer column may move as a whole (Params::colSlideMax)
    // cons: read during run(), not copied (millions of column steps on a large layered mesh) - it must outlive the
    // Repairer; a temporary is taken over (second form).
    Repairer(std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh, int nCells,
             const std::vector<char>& fixed, const std::vector<OrderCon>& cons, const Params& P, const std::unordered_map<int, V>* slide = nullptr)
        : pts_(pts), faces_(faces), own_(owner), nei_(neigh), nC_(nCells), fixed_(fixed), P_(P), slide_(slide), cons_(&cons)
    {
        init();
    }
    Repairer(std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh, int nCells,
             const std::vector<char>& fixed, std::vector<OrderCon>&& cons, const Params& P, const std::unordered_map<int, V>* slide = nullptr)
        : pts_(pts), faces_(faces), own_(owner), nei_(neigh), nC_(nCells), fixed_(fixed), P_(P), slide_(slide), consOwn_(std::move(cons)), cons_(&consOwn_)
    {
        init();
    }
    Repairer(const Repairer&) = delete;
    Repairer& operator=(const Repairer&) = delete;

    // Layout (performance; same arithmetic in the same order as the first form of this file, which kept the geometry in
    // hash maps and sorted the face list of a point in every trial): the faces / cells the search can read get LOCAL
    // numbers; geometry, start values and the per-point lists (own faces, own cells, the faces of the penalty sum in
    // ascending global order, order constraints) are flat arrays.  A rejected trial restores the saved geometry of the
    // point's faces and cells instead of computing it again (the same values: a pure function of the points), and the
    // penalty sum of a trial stops at the first prefix that already rules the move out (every term is >= 0, so the
    // prefix sums never decrease: the full sum would be rejected by the same comparison).
    Report run(const std::vector<int>& badFaces)
    {
        Report R;
        // cell -> faces (all cells: the region grows over face neighbours)
        cfS_.assign(size_t(nC_) + 1, 0);
        for (int f = 0; f < nF_; ++f)
        {
            cfS_[size_t(own_[f]) + 1]++;
            if (f < nI_) cfS_[size_t(nei_[f]) + 1]++;
        }
        for (int c = 0; c < nC_; ++c) cfS_[size_t(c) + 1] += cfS_[size_t(c)];
        cfL_.assign(size_t(cfS_[size_t(nC_)]), 0);
        {
            std::vector<int> fill(cfS_.begin(), cfS_.end() - 1);
            for (int f = 0; f < nF_; ++f)
            {
                cfL_[size_t(fill[size_t(own_[f])]++)] = f;
                if (f < nI_) cfL_[size_t(fill[size_t(nei_[f])]++)] = f;
            }
        }
        // region cells
        std::vector<char> inR(size_t(nC_), 0);
        std::vector<int> region, front;
        for (int f : badFaces)
            for (int c : {own_[f], f < nI_ ? nei_[f] : -1})
                if (c >= 0 && !inR[size_t(c)]) inR[size_t(c)] = 1, region.push_back(c), front.push_back(c);
        for (int r = 0; r < P_.rings; ++r)
        {
            std::vector<int> next;
            for (int c : front)
                for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i)
                {
                    const int f = cfL_[size_t(i)];
                    if (f >= nI_) continue;
                    const int o = own_[f] == c ? nei_[f] : own_[f];
                    if (!inR[size_t(o)]) inR[size_t(o)] = 1, region.push_back(o), next.push_back(o);
                }
            front.swap(next);
        }
        std::sort(region.begin(), region.end());
        R.regionCells = long(region.size());
        // movable points: points of the region cells, not fixed
        std::vector<int>& mov = mov_;
        mov.clear();
        for (int c : region)
            for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i)
                for (int v : faces_[size_t(cfL_[size_t(i)])])
                    if (fixed_[size_t(v)] == 0 || (fixed_[size_t(v)] >= 2 && slide_ && slide_->count(v))) mov.push_back(v);
        std::sort(mov.begin(), mov.end());
        mov.erase(std::unique(mov.begin(), mov.end()), mov.end());
        // layer columns that can move as a whole (Params::colSlideMax): the chain of column steps (the constraints
        // with a displacement bound) above a wall point marked 3, every other point of it free.  A column with a
        // movable point becomes movable over its whole height.
        std::vector<std::vector<int>> colPts; // global point numbers, wall point first
        if (P_.colSlideMax > 0 && slide_)
        {
            bool any3 = false;
            for (int v : mov) any3 = any3 || fixed_[size_t(v)] == 3;
            if (any3)
            {
                std::vector<int> up(pts_.size(), -1), down(pts_.size(), -1), bases, col;
                std::vector<char> inMov(pts_.size(), 0);
                for (int v : mov) inMov[size_t(v)] = 1;
                for (const OrderCon& c : *cons_)
                    if (c.rMax > 0 && c.lo >= 0 && c.hi >= 0) up[size_t(c.lo)] = c.hi, down[size_t(c.hi)] = c.lo;
                for (int v : mov)
                {
                    if (up[size_t(v)] < 0 && down[size_t(v)] < 0) continue;
                    int b = v, n = 0;
                    while (down[size_t(b)] >= 0 && n < 1000) b = down[size_t(b)], ++n;
                    if (n < 1000 && fixed_[size_t(b)] == 3 && up[size_t(b)] >= 0 && slide_->count(b)) bases.push_back(b);
                }
                std::sort(bases.begin(), bases.end());
                bases.erase(std::unique(bases.begin(), bases.end()), bases.end());
                for (int b : bases)
                {
                    col.assign(1, b);
                    bool ok = true;
                    for (int v = up[size_t(b)]; v >= 0 && ok; v = up[size_t(v)])
                    {
                        ok = fixed_[size_t(v)] == 0 && down[size_t(v)] == col.back() && col.size() < 1000;
                        col.push_back(v);
                    }
                    if (!ok) continue;
                    for (int v : col)
                        if (!inMov[size_t(v)]) inMov[size_t(v)] = 1, mov.push_back(v);
                    colPts.push_back(col);
                }
                std::sort(mov.begin(), mov.end());
            }
        }
        R.movablePoints = long(mov.size());
        const int nM = int(mov.size());
        // point -> faces of the movable points (one sweep over all faces), ascending face numbers
        // and their order constraints (ascending constraint numbers; a constraint is listed at both of its points)
        std::vector<std::vector<int>> pf(mov.size()), pc(mov.size()), conOf(mov.size());
        {
            std::vector<int> ptLoc(pts_.size(), -1);
            for (int i = 0; i < nM; ++i) ptLoc[size_t(mov[size_t(i)])] = i;
            for (size_t i = 0; i < cons_->size(); ++i)
            {
                const OrderCon& c = (*cons_)[i];
                if (c.lo < 0 || c.hi < 0) continue;
                if (ptLoc[size_t(c.lo)] >= 0) conOf[size_t(ptLoc[size_t(c.lo)])].push_back(int(i));
                if (ptLoc[size_t(c.hi)] >= 0) conOf[size_t(ptLoc[size_t(c.hi)])].push_back(int(i));
            }
            for (int f = 0; f < nF_; ++f)
                for (int v : faces_[size_t(f)])
                {
                    const int l = ptLoc[size_t(v)];
                    if (l >= 0) pf[size_t(l)].push_back(f);
                }
        }
        for (size_t i = 0; i < mov.size(); ++i)
        {
            auto& l = pc[i];
            for (int f : pf[i])
            {
                l.push_back(own_[f]);
                if (f < nI_) l.push_back(nei_[f]);
            }
            std::sort(l.begin(), l.end());
            l.erase(std::unique(l.begin(), l.end()), l.end());
        }
        // the cells whose geometry can change, and the region
        std::vector<int> evalCells;
        for (auto& l : pc) evalCells.insert(evalCells.end(), l.begin(), l.end());
        evalCells.insert(evalCells.end(), region.begin(), region.end());
        std::sort(evalCells.begin(), evalCells.end());
        evalCells.erase(std::unique(evalCells.begin(), evalCells.end()), evalCells.end());
        // local numbers: the cells above, then their face neighbours (read, never changed); every face of those cells
        cLoc_.assign(size_t(nC_), -1), fLoc_.assign(size_t(nF_), -1);
        std::vector<int> cells = evalCells;
        for (size_t k = 0; k < cells.size(); ++k) cLoc_[size_t(cells[k])] = int(k);
        for (size_t k = 0, nE = evalCells.size(); k < nE; ++k)
        {
            const int c = evalCells[k];
            for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i)
            {
                const int f = cfL_[size_t(i)];
                if (f >= nI_) continue;
                const int o = own_[f] == c ? nei_[f] : own_[f];
                if (cLoc_[size_t(o)] < 0) cLoc_[size_t(o)] = int(cells.size()), cells.push_back(o);
            }
        }
        fGlob_.clear(), lcS_.assign(1, 0), lcF_.clear(), lcSgn_.clear();
        for (int c : cells)
        {
            for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i)
            {
                const int f = cfL_[size_t(i)];
                if (fLoc_[size_t(f)] < 0) fLoc_[size_t(f)] = int(fGlob_.size()), fGlob_.push_back(f);
                lcF_.push_back(fLoc_[size_t(f)]), lcSgn_.push_back(own_[f] == c ? 1.0 : -1.0);
            }
            lcS_.push_back(int(lcF_.size()));
        }
        const int nLF = int(fGlob_.size()), nLC = int(cells.size());
        fOwn_.assign(size_t(nLF), -1), fNei_.assign(size_t(nLF), -1), fInt_.assign(size_t(nLF), 0);
        for (int lf = 0; lf < nLF; ++lf)
        {
            const int f = fGlob_[size_t(lf)];
            fOwn_[size_t(lf)] = cLoc_[size_t(own_[f])];
            if (f < nI_) fNei_[size_t(lf)] = cLoc_[size_t(nei_[f])], fInt_[size_t(lf)] = 1;
        }
        fG_.assign(size_t(nLF), FaceG{}), cG_.assign(size_t(nLC), CellG{});
        for (int lf = 0; lf < nLF; ++lf) updateFace(lf);
        for (int lc = 0; lc < nLC; ++lc) updateCell(lc);
        // the faces measured: all faces of the region cells and of the cells around the movable points
        std::vector<int> evalFaces; // local numbers, in ascending global order
        {
            std::vector<int> g;
            for (int c : evalCells)
                for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i) g.push_back(cfL_[size_t(i)]);
            std::sort(g.begin(), g.end());
            g.erase(std::unique(g.begin(), g.end()), g.end());
            for (int f : g) evalFaces.push_back(fLoc_[size_t(f)]);
        }
        // per point: own faces, own cells, the faces of the penalty sum (ascending global numbers), order constraints
        pfS_.assign(1, 0), pcS_.assign(1, 0), lpS_.assign(1, 0), conS_.assign(1, 0);
        pfL_.clear(), pcL_.clear(), lpL_.clear(), conL_.clear();
        {
            std::vector<int> fl;
            size_t mF = 0, mC = 0;
            for (int i = 0; i < nM; ++i)
            {
                for (int f : pf[size_t(i)]) pfL_.push_back(fLoc_[size_t(f)]);
                for (int c : pc[size_t(i)]) pcL_.push_back(cLoc_[size_t(c)]);
                fl.clear();
                for (int c : pc[size_t(i)])
                    for (int k = cfS_[size_t(c)]; k < cfS_[size_t(c) + 1]; ++k) fl.push_back(cfL_[size_t(k)]);
                std::sort(fl.begin(), fl.end());
                fl.erase(std::unique(fl.begin(), fl.end()), fl.end());
                for (int f : fl) lpL_.push_back(fLoc_[size_t(f)]);
                conL_.insert(conL_.end(), conOf[size_t(i)].begin(), conOf[size_t(i)].end());
                pfS_.push_back(int(pfL_.size())), pcS_.push_back(int(pcL_.size())), lpS_.push_back(int(lpL_.size())), conS_.push_back(int(conL_.size()));
                mF = std::max(mF, pf[size_t(i)].size()), mC = std::max(mC, pc[size_t(i)].size());
            }
            saveF_.resize(mF), saveC_.resize(mC);
            size_t mL = 0;
            for (int i = 0; i < nM; ++i) mL = std::max(mL, size_t(lpS_[size_t(i) + 1] - lpS_[size_t(i)]));
            tc_.assign(mL, 0.0), tt_.assign(mL, 0.0), isHot_.assign(mL, 0);
        }
        // columns: local point numbers, faces / cells whose geometry a column move changes, the faces of its penalty
        // sum (ascending global numbers), in-plane directions, shortest wall edge at the wall point
        colS_.assign(1, 0), colL_.clear(), colFS_.assign(1, 0), colF_.clear(), colCS_.assign(1, 0), colC_.clear(), colPS_.assign(1, 0), colP_.clear();
        colLat_.clear(), colT1_.clear(), colT2_.clear();
        shift_.assign(mov.size(), V{});
        {
            std::vector<int> ptLoc(colPts.empty() ? 0 : pts_.size(), -1), tmp;
            if (!colPts.empty())
                for (int i = 0; i < nM; ++i) ptLoc[size_t(mov[size_t(i)])] = i;
            size_t mF = saveF_.size(), mC = saveC_.size(), mP = 0;
            for (const auto& col : colPts)
            {
                for (int v : col) colL_.push_back(ptLoc[size_t(v)]);
                colS_.push_back(int(colL_.size()));
                const int cb = colS_[colS_.size() - 2], ce = colS_.back();
                tmp.clear();
                for (int k = cb; k < ce; ++k) tmp.insert(tmp.end(), pfL_.begin() + pfS_[size_t(colL_[size_t(k)])], pfL_.begin() + pfS_[size_t(colL_[size_t(k)]) + 1]);
                std::sort(tmp.begin(), tmp.end()), tmp.erase(std::unique(tmp.begin(), tmp.end()), tmp.end());
                colF_.insert(colF_.end(), tmp.begin(), tmp.end()), colFS_.push_back(int(colF_.size())), mF = std::max(mF, tmp.size());
                tmp.clear();
                for (int k = cb; k < ce; ++k) tmp.insert(tmp.end(), pcL_.begin() + pcS_[size_t(colL_[size_t(k)])], pcL_.begin() + pcS_[size_t(colL_[size_t(k)]) + 1]);
                std::sort(tmp.begin(), tmp.end()), tmp.erase(std::unique(tmp.begin(), tmp.end()), tmp.end());
                colC_.insert(colC_.end(), tmp.begin(), tmp.end()), colCS_.push_back(int(colC_.size())), mC = std::max(mC, tmp.size());
                tmp.clear();
                for (int k = cb; k < ce; ++k) tmp.insert(tmp.end(), lpL_.begin() + lpS_[size_t(colL_[size_t(k)])], lpL_.begin() + lpS_[size_t(colL_[size_t(k)]) + 1]);
                std::sort(tmp.begin(), tmp.end(), [&](int a, int b) { return fGlob_[size_t(a)] < fGlob_[size_t(b)]; });
                tmp.erase(std::unique(tmp.begin(), tmp.end()), tmp.end());
                colP_.insert(colP_.end(), tmp.begin(), tmp.end()), colPS_.push_back(int(colP_.size())), mP = std::max(mP, tmp.size());
                // in-plane unit directions: the coordinate axis least along the normal, projected
                const V n = slide_->at(col[0]);
                const double ax = std::abs(n.x), ay = std::abs(n.y), az = std::abs(n.z);
                V e = ax <= ay && ax <= az ? V{1, 0, 0} : ay <= az ? V{0, 1, 0} : V{0, 0, 1};
                e = e - dot(e, n) * n;
                e = (1.0 / (mag(e) + 1e-300)) * e;
                colT1_.push_back(e), colT2_.push_back(cross(n, e));
                // shortest edge at the wall point that does not go up its column
                double lat = 1e300;
                for (int f : pf[size_t(ptLoc[size_t(col[0])])])
                {
                    const auto& fv = faces_[size_t(f)];
                    const size_t nv = fv.size();
                    for (size_t k = 0; k < nv; ++k)
                    {
                        const int a = fv[k], b = fv[k + 1 < nv ? k + 1 : 0];
                        if ((a != col[0] && b != col[0]) || a == col[1] || b == col[1]) continue;
                        lat = std::min(lat, mag(P3(b) - P3(a)));
                    }
                }
                colLat_.push_back(lat < 1e300 ? lat : 0.0);
            }
            saveF_.resize(mF), saveC_.resize(mC), colSaveP_.resize(colPts.empty() ? 0 : 1000);
            (void)mP;
        }
        slideN_.assign(mov.size(), V{});
        for (int i = 0; i < nM; ++i)
            if (fixed_[size_t(mov[size_t(i)])] >= 2) slideN_[size_t(i)] = slide_->at(mov[size_t(i)]);
        auto summary = [&](int& nBad, int& nInv, double& worst) {
            wantAngle_ = true;
            nBad = nInv = 0, worst = 0, nCap_ = 0, skewWorst_ = 0;
            for (int lf : evalFaces)
            {
                const FaceQ fq = measure(lf);
                nInv += fq.invalid;
                nBad += !fq.invalid && (fq.angle > P_.maxNonOrtho || fq.skew > P_.maxSkew);
                worst = std::max(worst, fq.angle);
                nCap_ += P_.capAngle > 0 && fq.angle > P_.capAngle, skewWorst_ = std::max(skewWorst_, fq.skew);
            }
            wantAngle_ = false;
        };
        // per-face start values: flatness floor, and (keepBelow) the angle of the faces already below the target
        flat0_.assign(size_t(nLF), P_.flatCap), tet0_.assign(size_t(nLF), 0), ang0_.assign(size_t(nLF), 0.0), hasAng0_.assign(size_t(nLF), 0);
        for (int lf : evalFaces)
        {
            const FaceQ fq = measure(lf);
            flat0_[size_t(lf)] = std::min(fq.flat, P_.flatCap);
            if (fq.tet) tet0_[size_t(lf)] = 1;
            if (P_.keepBelow && fInt_[size_t(lf)] && fq.cosA > cosTarget_)
                hasAng0_[size_t(lf)] = 1, ang0_[size_t(lf)] = std::max(cosTarget_, std::cos(std::acos(fq.cosA) + 0.5 * 3.14159265358979323846 / 180.0));
        }
        summary(R.facesBefore, R.invBefore, R.worstBefore);
        R.capBefore = nCap_, R.skewBefore = skewWorst_;
        // shortest incident edge per movable point (fixed for the run: the step scale)
        std::vector<double> hMin(mov.size(), 1e300);
        for (size_t i = 0; i < mov.size(); ++i)
            for (int f : pf[i])
            {
                const auto& fv = faces_[size_t(f)];
                const size_t n = fv.size();
                for (size_t k = 0; k < n; ++k)
                {
                    const int a = fv[k], b = fv[k + 1 < n ? k + 1 : 0];
                    if (a != mov[i] && b != mov[i]) continue;
                    hMin[i] = std::min(hMin[i], mag(P3(b) - P3(a)));
                }
            }
        std::vector<char> movedAny(mov.size(), 0);
        start_.resize(mov.size()), bound_.assign(mov.size(), 0.0);
        for (size_t i = 0; i < mov.size(); ++i)
        {
            start_[i] = P3(mov[i]);
            if (fixed_[size_t(mov[i])] >= 2) bound_[i] = P_.slideMax * hMin[i];
        }
        // cell -> movable points (local), for the active set: a point is tried again only if a point of one of its
        // cells moved in the last pass
        std::vector<int> cmS(size_t(nLC) + 1, 0), cmL(pcL_.size());
        {
            for (int c : pcL_) cmS[size_t(c) + 1]++;
            for (int c = 0; c < nLC; ++c) cmS[size_t(c) + 1] += cmS[size_t(c)];
            std::vector<int> fill(cmS.begin(), cmS.end() - 1);
            for (int i = 0; i < nM; ++i)
                for (int k = pcS_[size_t(i)]; k < pcS_[size_t(i) + 1]; ++k) cmL[size_t(fill[size_t(pcL_[size_t(k)])]++)] = i;
        }
        std::vector<char> active(mov.size(), 1), next(mov.size(), 0);
        // search directions: the 6 axis directions first, then the 20 diagonals (unit length)
        std::vector<V> dirs = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
        if (P_.diagonals)
            for (int a = -1; a <= 1; ++a)
                for (int b = -1; b <= 1; ++b)
                    for (int c = -1; c <= 1; ++c)
                        if (std::abs(a) + std::abs(b) + std::abs(c) >= 2) dirs.push_back((1.0 / std::sqrt(double(std::abs(a) + std::abs(b) + std::abs(c)))) * V{double(a), double(b), double(c)});
        const bool trace = std::getenv("PM_LR_TRACE") != nullptr; // diagnostics: one line per pass
        static const double cdir[8][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}, {0.7071067811865476, 0.7071067811865476}, {0.7071067811865476, -0.7071067811865476},
                                          {-0.7071067811865476, 0.7071067811865476}, {-0.7071067811865476, -0.7071067811865476}};
        if (P_.gradIters > 0)
        {
            gradStage(evalFaces, hMin, movedAny, trace, cmS, cmL);
            if (trace)
            {
                int nb, ni;
                double w;
                summary(nb, ni, w);
                std::printf("[LR] gradient stage: %d iterations, %lld gradient evaluations | beyond %d invalid %d worst %.4f penalty %.6g\n", gIter_, nGrad_, nb, ni, w, totalPenalty(evalFaces));
            }
        }
        long long bestCount = 1000000LL * R.capBefore + 1000LL * R.invBefore + R.facesBefore;
        double bestWorst = R.worstBefore;
        int stall = 0;
        for (int pass = 0; pass < P_.maxPasses; ++pass)
        {
            R.passes = pass + 1;
            long long kept = 0, nAct = 0;
            std::fill(next.begin(), next.end(), 0);
            for (size_t i = 0; i < mov.size(); ++i)
            {
                if (!active[i]) continue;
                ++nAct;
                double cur = beginPoint(int(i));
                if (cur <= 0) continue;
                double h = P_.stepRel * hMin[i];
                bool movedHere = false;
                for (int lev = 0; lev < P_.stepLevels && cur > 0; ++lev, h *= 0.5)
                {
                    bool improved = true;
                    for (int nk = 0; improved && cur > 0 && nk < 64; ++nk)
                    {
                        improved = false;
                        for (const V& d : dirs)
                        {
                            const double trial = tryMove(int(i), mov[i], h * d, cur);
                            if (trial < cur) { cur = trial, improved = true, ++kept, movedAny[i] = 1, movedHere = true; break; }
                        }
                    }
                }
                if (movedHere)
                    for (int k = pcS_[i]; k < pcS_[i + 1]; ++k)
                        for (int j = cmS[size_t(pcL_[size_t(k)])]; j < cmS[size_t(pcL_[size_t(k)]) + 1]; ++j) next[size_t(cmL[size_t(j)])] = 1;
            }
            // column moves: the columns with a point whose neighbourhood changed in the last pass
            for (size_t c = 0; c + 1 < colS_.size(); ++c)
            {
                bool act = false;
                for (int k = colS_[c]; k < colS_[c + 1] && !act; ++k) act = active[size_t(colL_[size_t(k)])] != 0;
                if (!act || !(colLat_[c] > 0)) continue;
                double cur = 0;
                for (int k = colPS_[c]; k < colPS_[c + 1]; ++k) cur += facePenalty(colP_[size_t(k)]);
                if (cur <= 0) continue;
                double h = P_.stepRel * colLat_[c];
                bool movedHere = false;
                for (int lev = 0; lev < P_.stepLevels && cur > 0; ++lev, h *= 0.5)
                {
                    bool improved = true;
                    for (int nk = 0; improved && cur > 0 && nk < 64; ++nk)
                    {
                        improved = false;
                        for (int di = 0; di < 8 && !improved; ++di)
                        {
                            const double a = cdir[di][0], b = cdir[di][1];
                            const V dv = h * (a * colT1_[c] + b * colT2_[c]);
                            const double trial = tryColumn(int(c), dv, cur);
                            if (trial < cur) cur = trial, improved = true, ++kept, ++R.columnMoves, movedHere = true;
                        }
                    }
                }
                if (movedHere)
                    for (int k = colS_[c]; k < colS_[c + 1]; ++k)
                    {
                        const size_t i = size_t(colL_[size_t(k)]);
                        movedAny[i] = 1;
                        for (int q = pcS_[i]; q < pcS_[i + 1]; ++q)
                            for (int j = cmS[size_t(pcL_[size_t(q)])]; j < cmS[size_t(pcL_[size_t(q)]) + 1]; ++j) next[size_t(cmL[size_t(j)])] = 1;
                    }
            }
            R.movesKept += kept;
            active.swap(next);
            if (trace)
            {
                int nb, ni;
                double w, tot = 0;
                summary(nb, ni, w);
                long long tetNew = 0, tetGone = 0;
                for (int lf : evalFaces)
                {
                    tot += facePenalty(lf);
                    const bool t = measure(lf).tet;
                    tetNew += t && !tet0_[size_t(lf)], tetGone += !t && tet0_[size_t(lf)];
                }
                std::printf("[LR] pass %d active %lld kept %lld trials %lld | beyond %d invalid %d worst %.4f penalty %.6g poor tets +%lld -%lld\n", pass + 1,
                            nAct, kept, nTrial_, nb, ni, w, tot, tetNew, tetGone);
            }
            if (!kept) break;
            if (P_.stallFail > 0 || P_.stallWorst > 0)
            {
                int nb, ni;
                double w;
                summary(nb, ni, w);
                const long long count = 1000000LL * nCap_ + 1000LL * ni + nb;
                if (count < bestCount) bestCount = count, bestWorst = w, stall = 0;
                else if (count == 0 && w < bestWorst - P_.stallDeg) bestWorst = w, stall = 0;
                else ++stall;
                const int lim = count > 0 ? P_.stallFail : P_.stallWorst;
                if (lim > 0 && stall >= lim)
                {
                    R.stalled = true;
                    break;
                }
            }
        }
        for (size_t i = 0; i < mov.size(); ++i)
        {
            if (!movedAny[i]) continue;
            ++R.pointsMoved;
            R.undo.push_back({mov[i], start_[i]});
            if (fixed_[size_t(mov[i])] >= 2) R.maxSlide = std::max(R.maxSlide, mag(P3(mov[i]) - start_[i]));
        }
        summary(R.facesAfter, R.invAfter, R.worstAfter);
        R.capAfter = nCap_, R.skewAfter = skewWorst_;
        wantAngle_ = true;
        for (int lf : evalFaces)
        {
            const FaceQ fq = measure(lf);
            if (fq.invalid || fq.angle > P_.maxNonOrtho || fq.skew > P_.maxSkew) R.left.push_back(fGlob_[size_t(lf)]);
        }
        if (std::getenv("PM_LR_STATS")) termReport(evalFaces);
        if (std::getenv("PM_LR_STATS"))
            std::printf("[LR] region %lld cells, movable %d, local cells %d, local faces %d, passes %d, kept moves %lld (%lld of whole columns, %zu columns), trials %lld (%lld rejected before every face was measured)\n",
                        R.regionCells, nM, nLC, nLF, R.passes, R.movesKept, R.columnMoves, colS_.size() - 1, nTrial_, nEarly_);
        return R;
    }

private:
    struct FaceQ
    {
        double angle = 0, skew = 0;
        int invalid = 0;
        double qf = 1; // smallest cos(S, C_f - C_cell) of the two sides (the face part of the orthogonal quality)
        double flat = 1;
        double cosA = 1;  // cos of the non-orthogonality angle (the penalty uses it: no acos in a decision)
        double depth = 0; // invalid faces: how far inverted (sum of the negative normalised pyramids, +1 per bad volume)
        bool tet = false; // poor decomposition tet (polyMesher's checkQuality / OpenFOAM 'face tets'; particle tracking)
    };
    struct CellG
    {
        V cen;
        double vol = 0;
    };
    std::vector<Pt>& pts_;
    const Faces& faces_;
    const std::vector<int>& own_;
    const std::vector<int>& nei_;
    int nC_, nF_ = 0, nI_ = 0;
    const std::vector<char>& fixed_;
    Params P_;
    const std::unordered_map<int, V>* slide_;
    std::vector<OrderCon> consOwn_;
    const std::vector<OrderCon>* cons_;
    std::vector<int> cfS_, cfL_;
    struct FaceG
    {
        V first, second; // centre, area vector
        double flat = 1; // |S| / sum of the fan areas (1: planar convex)
    };
    // local numbering (see run): faces / cells the search reads
    std::vector<int> mov_;                 // movable points (global numbers, ascending)
    std::vector<int> cLoc_, fLoc_;         // global -> local (-1: not local)
    std::vector<int> fGlob_, fOwn_, fNei_; // local face: global number, local owner / neighbour cell (-1: none)
    std::vector<char> fInt_;               // local face is an internal face
    std::vector<int> lcS_, lcF_;           // local cell -> local faces (the order of the global cell -> face list)
    std::vector<double> lcSgn_;            // +1: the cell owns the face
    std::vector<FaceG> fG_, saveF_;
    std::vector<CellG> cG_, saveC_;
    std::vector<int> pfS_, pfL_, pcS_, pcL_, lpS_, lpL_, conS_, conL_; // per movable point (CSR)
    std::vector<V> slideN_;
    std::vector<double> tc_, tt_; // penalty terms of the current point's faces: current state / the trial
    std::vector<int> hot_;        // positions (in the point's face list) with a penalty in the current state
    std::vector<char> isHot_;
    long long nTrial_ = 0, nEarly_ = 0;
    int nCap_ = 0;          // summary: faces above the cap
    double skewWorst_ = 0;  // summary: largest skewness

    void init()
    {
        nF_ = int(faces_.size()), nI_ = int(nei_.size());
        cosTarget_ = std::cos((P_.maxNonOrtho - P_.margin) * 3.14159265358979323846 / 180.0);
        cosCap_ = P_.capAngle > 0 ? std::cos((P_.capAngle - P_.capMargin) * 3.14159265358979323846 / 180.0) : -2.0;
    }
    V P3(int v) const { return V{pts_[size_t(v)].x, pts_[size_t(v)].y, pts_[size_t(v)].z}; }
    void updateFace(int lf)
    {
        FaceG& g = fG_[size_t(lf)];
        faceGeom(pts_, faces_[size_t(fGlob_[size_t(lf)])], P_.signedCentre, g.first, g.second, &g.flat);
    }
    void updateCell(int lc)
    {
        const int b = lcS_[size_t(lc)], e = lcS_[size_t(lc) + 1];
        V est;
        for (int i = b; i < e; ++i) est = est + fG_[size_t(lcF_[size_t(i)])].first;
        est = (1.0 / std::max(1, e - b)) * est;
        double v = 0;
        V cc;
        for (int i = b; i < e; ++i)
        {
            const FaceG& g = fG_[size_t(lcF_[size_t(i)])];
            const double s = lcSgn_[size_t(i)];
            const double pv = s * dot(g.second, g.first - est) / 3.0;
            v += pv;
            cc = cc + pv * (0.75 * g.first + 0.25 * est);
        }
        CellG& G = cG_[size_t(lc)];
        G.vol = v, G.cen = v > 0 ? (1.0 / v) * cc : est;
    }
public:
    struct Probe
    {
        double angle, skew;
        int invalid;
    };
    // measures of the (global) face f after run(); a face the search never read gives {0, 0, 0}
    Probe probe(int f)
    {
        const int lf = f >= 0 && f < int(fLoc_.size()) ? fLoc_[size_t(f)] : -1;
        if (lf < 0 || fOwn_[size_t(lf)] < 0 || (fInt_[size_t(lf)] && fNei_[size_t(lf)] < 0)) return {0, 0, 0};
        wantAngle_ = true;
        const FaceQ q = measure(lf);
        return {q.angle, q.skew, q.invalid};
    }

private:
    FaceQ measure(int lf)
    {
        FaceQ q;
        const FaceG& g = fG_[size_t(lf)];
        const V& C = g.first;
        const V& S = g.second;
        q.flat = g.flat;
        const auto& fv = faces_[size_t(fGlob_[size_t(lf)])];
        const CellG& go = cG_[size_t(fOwn_[size_t(lf)])];
        if (!(go.vol > 0) || !(dot(S, C - go.cen) > 0)) q.invalid = 1;
        const double mS0 = mag(S) + 1e-300;
        q.qf = dot(S, C - go.cen) / (mS0 * mag(C - go.cen) + 1e-300);
        q.depth += (go.vol > 0 ? 0.0 : 1.0) + std::max(0.0, -q.qf);
        if (fInt_[size_t(lf)])
        {
            const CellG& gn = cG_[size_t(fNei_[size_t(lf)])];
            if (!(gn.vol > 0) || !(dot(S, C - gn.cen) < 0)) q.invalid = 1;
            const double qn = -dot(S, C - gn.cen) / (mS0 * mag(C - gn.cen) + 1e-300);
            q.qf = std::min(q.qf, qn);
            q.depth += (gn.vol > 0 ? 0.0 : 1.0) + std::max(0.0, -qn);
            const V d = gn.cen - go.cen;
            const double dS = dot(d, S);
            q.cosA = std::max(-1.0, std::min(1.0, dS / (mag(d) * mag(S) + 1e-300)));
            if (wantAngle_) q.angle = std::acos(q.cosA) * 180.0 / 3.14159265358979323846;
            const V sv = C - (go.cen + (dot(C - go.cen, S) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
            const double ms = mag(sv);
            const V svHat = ms > 0 ? (1.0 / ms) * sv : V{};
            double fd = 0.2 * mag(d) + 1e-300;
            for (int v : fv) fd = std::max(fd, std::abs(dot(svHat, P3(v) - C)));
            q.skew = ms / fd;
            q.tet = poorTet(fv, C, S, go.cen, &gn.cen);
        }
        else
        {
            const V Cpf = C - go.cen;
            const double mS = mag(S);
            const V nrm = mS > 0 ? (1.0 / mS) * S : V{};
            const V d = dot(nrm, Cpf) * nrm;
            const V sv = Cpf - (dot(S, Cpf) / (dot(S, d) + 1e-300)) * d;
            const double ms = mag(sv);
            const V svHat = ms > 0 ? (1.0 / ms) * sv : V{};
            double fd = 0.4 * mag(d) + 1e-300;
            for (int v : fv) fd = std::max(fd, std::abs(dot(svHat, P3(v) - C)));
            q.skew = ms / fd;
            q.tet = poorTet(fv, C, S, go.cen, nullptr);
        }
        return q;
    }
    // The decomposition-tet test of a face (Params::tetChecker).  checkQuality counts a face as poor when a tet of the
    // face-centre fan is not positive, or when no vertex fan has all its tets positive; the legacy form of this search
    // asked for both (keskin_kama: the final check went 28 -> 110 poor faces while the search saw none new, and the
    // repair of 59 of 118 cells was rolled back by the veto of keepRepair).
    template <class FV>
    bool poorTet(const FV& fv, const V& C, const V& S, const V& co, const V* cn)
    {
        const size_t n = fv.size();
        const V ro = C - co, rn = cn ? *cn - C : V{};
        bool bad = false;
        for (size_t i = 0; i < n && !bad; ++i)
        {
            const V nt = cross(P3(fv[i]) - C, P3(fv[i + 1 < n ? i + 1 : 0]) - C);
            bad = dot(nt, ro) <= 0 || (cn && dot(nt, rn) <= 0);
        }
        if (bad == P_.tetChecker) return bad; // legacy: centre fan fine -> not poor; checker: centre fan fails -> poor
        const double sMag = mag(S) + 1e-300;
        for (size_t b = 0; b < n; ++b) // vertex fans: one with all tets positive clears the face
        {
            const V pb = P3(fv[b]);
            const V rob = pb - co, rnb = cn ? *cn - pb : V{};
            const double lo = 2 * sMag * mag(rob) + 1e-300, ln = 2 * sMag * mag(rnb) + 1e-300;
            double mn = 1e300;
            for (size_t k = 1; k + 1 < n; ++k)
            {
                const V nt = cross(P3(fv[(b + k) % n]) - pb, P3(fv[(b + k + 1) % n]) - pb);
                mn = std::min(mn, dot(nt, rob) / lo);
                if (cn) mn = std::min(mn, dot(nt, rnb) / ln);
            }
            if (mn > (P_.tetChecker ? 0.0 : 1e-300)) return false;
        }
        return true;
    }
    double facePenalty(int lf)
    {
        const FaceQ q = measure(lf);
        if (q.invalid) return 1e6 * (1.0 + q.depth);
        double p = 0;
        if (q.tet && !tet0_[size_t(lf)]) p += 1e3; // no new face with a poor decomposition tet
        double ct = cosTarget_;
        const double ts = P_.maxSkew - 0.2;
        if (P_.keepBelow && hasAng0_[size_t(lf)]) ct = ang0_[size_t(lf)];
        if (fInt_[size_t(lf)] && q.cosA < ct) p += 3282.806350011744 * (ct - q.cosA) * (ct - q.cosA); // (180/pi)^2: about deg^2
        if (fInt_[size_t(lf)] && q.cosA < cosCap_) p += P_.capWeight * 3282.806350011744 * (cosCap_ - q.cosA) * (cosCap_ - q.cosA);
        if (q.skew > ts) p += 100.0 * (q.skew - ts) * (q.skew - ts);
        if (q.qf < P_.oqFloor) p += 1e4 * (P_.oqFloor - q.qf) * (P_.oqFloor - q.qf); // orthogonal quality kept above a floor
        const double ff = flat0_[size_t(lf)]; // no face flatter than it was (capped): the repair does not undo PLANAR
        if (q.flat < ff) p += 1e4 * (ff - q.flat) * (ff - q.flat);
        return p;
    }
    // penalty summed over every face of every cell around the movable point i (the faces whose value can change)
    double localPenalty(int i)
    {
        double s = 0;
        for (int k = lpS_[size_t(i)], e = lpS_[size_t(i) + 1]; k < e; ++k) s += facePenalty(lpL_[size_t(k)]);
        return s;
    }
    // The decision of a trial, 'full sum (ascending face order) < stop', with as few face measures as possible; the
    // terms of the trial go to tt_.  Every term is >= 0 and never NaN, so
    //  - the prefix sums of the ordered sum never decrease: a prefix >= stop gives the answer of the full sum;
    //  - the faces that carry the penalty of the current state (hot_) are measured first and summed in that other
    //    order: an n-term sum of non-negative doubles is within n x 2^-53 (relative) of the exact sum in any order, so
    //    a running sum >= stop x (1 + 1e-9) proves that the ordered sum is >= stop too (n is a few hundred).
    // A trial that survives is summed again from its stored terms in the ordered form: the value returned for a kept
    // move is bit for bit the ordered sum.  false: the move is rejected (s is then not meaningful).
    bool trialBelow(int i, double stop, double& s)
    {
        if (!(stop > 0)) return false; // the sum is >= 0
        const int b = lpS_[size_t(i)], n = lpS_[size_t(i) + 1] - b;
        const double stopSafe = stop * (1.0 + 1e-9);
        double run = 0;
        for (int k : hot_)
        {
            run += (tt_[size_t(k)] = facePenalty(lpL_[size_t(b + k)]));
            if (run >= stopSafe) return ++nEarly_, false;
        }
        for (int k = 0; k < n; ++k)
        {
            if (isHot_[size_t(k)]) continue;
            run += (tt_[size_t(k)] = facePenalty(lpL_[size_t(b + k)]));
            if (run >= stopSafe) return ++nEarly_, false;
        }
        s = 0;
        for (int k = 0; k < n; ++k)
        {
            s += tt_[size_t(k)];
            if (s >= stop) return false;
        }
        return true;
    }
    // the faces of point i with a penalty in the current state (terms in tc_), in list order
    void setHot(int i)
    {
        const int n = lpS_[size_t(i) + 1] - lpS_[size_t(i)];
        hot_.clear();
        for (int k = 0; k < n; ++k)
        {
            isHot_[size_t(k)] = tc_[size_t(k)] > 0;
            if (isHot_[size_t(k)]) hot_.push_back(k);
        }
    }
    // start of the trials of point i: its penalty (the ordered sum), terms kept for the trial order
    double beginPoint(int i)
    {
        double s = 0;
        const int b = lpS_[size_t(i)], n = lpS_[size_t(i) + 1] - b;
        for (int k = 0; k < n; ++k) s += (tc_[size_t(k)] = facePenalty(lpL_[size_t(b + k)]));
        setHot(i);
        return s;
    }
    bool orderOk(int i, int v)
    {
        for (int k = conS_[size_t(i)], e = conS_[size_t(i) + 1]; k < e; ++k)
        {
            const OrderCon& c = (*cons_)[size_t(conL_[size_t(k)])];
            if (!(dot(P3(c.hi) - P3(c.lo), c.u) >= c.minDot)) return false;
            if (c.rMax > 0 && v == c.hi)
            {
                const V ref = c.x0 + shift_[size_t(i)]; // (shift_: the column moves of the point so far)
                const double r = mag(P3(c.hi) - ref);
                if (r > c.rMax && r > mag(prev_ - ref)) return false; // outside its bound: only moves back towards it
            }
        }
        return true;
    }
    double tryMove(int i, int v, V d, double cur)
    {
        if (fixed_[size_t(v)] >= 2)
        {
            const V& n = slideN_[size_t(i)];
            const double l = mag(d);
            d = d - dot(d, n) * n;
            if (!(mag(d) > 0.2 * l)) return cur; // (nearly) normal to the plane: no move
        }
        const Pt keep = pts_[size_t(v)];
        prev_ = P3(v);
        pts_[size_t(v)].x += d.x, pts_[size_t(v)].y += d.y, pts_[size_t(v)].z += d.z;
        if (bound_[size_t(i)] > 0)
        {
            const V ref = start_[size_t(i)] + shift_[size_t(i)];
            const double r = mag(P3(v) - ref);
            if (r > bound_[size_t(i)] && r > mag(prev_ - ref))
            {
                pts_[size_t(v)] = keep;
                return cur;
            }
        }
        if (!orderOk(i, v))
        {
            pts_[size_t(v)] = keep;
            return cur;
        }
        ++nTrial_;
        const int fb = pfS_[size_t(i)], fe = pfS_[size_t(i) + 1], cb = pcS_[size_t(i)], ce = pcS_[size_t(i) + 1];
        for (int k = fb; k < fe; ++k) saveF_[size_t(k - fb)] = fG_[size_t(pfL_[size_t(k)])], updateFace(pfL_[size_t(k)]);
        for (int k = cb; k < ce; ++k) saveC_[size_t(k - cb)] = cG_[size_t(pcL_[size_t(k)])], updateCell(pcL_[size_t(k)]);
        double p;
        // kept only with a real decrease, p < cur - 1e-12 (1 + cur) (also bounds the number of moves)
        if (trialBelow(i, cur - 1e-12 * (1.0 + cur), p))
        {
            tc_.swap(tt_);
            setHot(i);
            return p;
        }
        pts_[size_t(v)] = keep;
        for (int k = fb; k < fe; ++k) fG_[size_t(pfL_[size_t(k)])] = saveF_[size_t(k - fb)];
        for (int k = cb; k < ce; ++k) cG_[size_t(pcL_[size_t(k)])] = saveC_[size_t(k - cb)];
        return cur;
    }
public:
    // diagnostics (PM_LR_STATS): the penalty of the measured faces by term, and how many movable points sit at a constraint
    void termReport(const std::vector<int>& evalFaces)
    {
        double t[6] = {0, 0, 0, 0, 0, 0};
        long long n[6] = {0, 0, 0, 0, 0, 0};
        for (int lf : evalFaces)
        {
            const FaceQ q = measure(lf);
            if (q.invalid) { t[0] += 1e6 * (1.0 + q.depth), ++n[0]; continue; }
            if (q.tet && !tet0_[size_t(lf)]) t[1] += 1e3, ++n[1];
            double ct = cosTarget_;
            const double ts = P_.maxSkew - 0.2;
            if (P_.keepBelow && hasAng0_[size_t(lf)]) ct = ang0_[size_t(lf)];
            if (fInt_[size_t(lf)] && q.cosA < ct) t[2] += 3282.806350011744 * (ct - q.cosA) * (ct - q.cosA), ++n[2];
            if (q.skew > ts) t[3] += 100.0 * (q.skew - ts) * (q.skew - ts), ++n[3];
            if (q.qf < P_.oqFloor) t[4] += 1e4 * (P_.oqFloor - q.qf) * (P_.oqFloor - q.qf), ++n[4];
            const double ff = flat0_[size_t(lf)];
            if (q.flat < ff) t[5] += 1e4 * (ff - q.flat) * (ff - q.flat), ++n[5];
        }
        std::printf("[LR] penalty by term: invalid %.4g (%lld) new poor tet %.4g (%lld) angle %.4g (%lld) skew %.4g (%lld) OQ floor %.4g (%lld) flatness %.4g (%lld)\n",
                    t[0], n[0], t[1], n[1], t[2], n[2], t[3], n[3], t[4], n[4], t[5], n[5]);
        long long atB = 0, atC = 0, atR = 0, hot = 0;
        for (size_t i = 0; i < mov_.size(); ++i)
        {
            if (!(localPenalty(int(i)) > 0)) continue;
            ++hot;
            const int v = mov_[i];
            if (bound_[i] > 0 && mag(P3(v) - (start_[i] + shift_[i])) > 0.95 * bound_[i]) ++atB;
            bool c1 = false, c2 = false;
            for (int k = conS_[i], e = conS_[i + 1]; k < e; ++k)
            {
                const OrderCon& c = (*cons_)[size_t(conL_[size_t(k)])];
                const double dd = dot(P3(c.hi) - P3(c.lo), c.u);
                if (dd < c.minDot + 0.05 * std::abs(c.minDot) + 1e-300) c1 = true;
                if (c.rMax > 0 && v == c.hi && mag(P3(c.hi) - (c.x0 + shift_[i])) > 0.95 * c.rMax) c2 = true;
            }
            atC += c1, atR += c2;
        }
        std::printf("[LR] movable points with a penalty around them: %lld; of them at the slide bound %lld, at a layer-order limit %lld, at the displacement bound %lld\n", hot, atB, atC, atR);
    }

private:
    double totalPenalty(const std::vector<int>& evalFaces)
    {
        double s = 0;
        for (int lf : evalFaces) s += facePenalty(lf);
        return s;
    }
    // geometry of the faces / cells around the points of 'list' (after their positions changed)
    void refresh(const std::vector<int>& list)
    {
        for (int i : list)
            for (int k = pfS_[size_t(i)]; k < pfS_[size_t(i) + 1]; ++k) updateFace(pfL_[size_t(k)]);
        for (int i : list)
            for (int k = pcS_[size_t(i)]; k < pcS_[size_t(i) + 1]; ++k) updateCell(pcL_[size_t(k)]);
    }
    // local penalty of point i with the point displaced by d (geometry restored afterwards)
    double probeAt(int i, const V& d)
    {
        const int v = mov_[size_t(i)];
        const Pt keep = pts_[size_t(v)];
        pts_[size_t(v)].x += d.x, pts_[size_t(v)].y += d.y, pts_[size_t(v)].z += d.z;
        const int fb = pfS_[size_t(i)], fe = pfS_[size_t(i) + 1], cb = pcS_[size_t(i)], ce = pcS_[size_t(i) + 1];
        for (int k = fb; k < fe; ++k) saveF_[size_t(k - fb)] = fG_[size_t(pfL_[size_t(k)])], updateFace(pfL_[size_t(k)]);
        for (int k = cb; k < ce; ++k) saveC_[size_t(k - cb)] = cG_[size_t(pcL_[size_t(k)])], updateCell(pcL_[size_t(k)]);
        const double p = localPenalty(i);
        pts_[size_t(v)] = keep;
        for (int k = fb; k < fe; ++k) fG_[size_t(pfL_[size_t(k)])] = saveF_[size_t(k - fb)];
        for (int k = cb; k < ce; ++k) cG_[size_t(pcL_[size_t(k)])] = saveC_[size_t(k - cb)];
        return p;
    }
    // Gradient stage (experimental, Params::gradIters; off by default).  Every movable point with a penalty around
    // it moves in the same step:
    //   variables y = x / (shortest edge at the point), so that thin layer points and core points step alike;
    //   gradient  central differences of the local penalty per point and axis (step 1e-5 x its shortest edge; a
    //             difference across a jump of the penalty - a face turning invalid, a new poor tet - is replaced by
    //             the one-sided difference of the other side, or 0); sliding points: projected on their plane;
    //   direction L-BFGS (8 pairs; steepest descent at the start and after a failed step);
    //   step      no point more than stepRel x its shortest edge per iteration; halved (10 times) until the penalty
    //             summed over the measured faces drops (Armijo, 1e-4).  Barrier per point: a point whose step breaks
    //             a layer-order constraint or its displacement bound, or is a point of a cell with a face that the
    //             step turns invalid / into a new poor tet, stays where it was in that step (a whole-step line search
    //             alone is stopped by the first such face: measured, steps of 1e-9).
    // Serial, fixed order, no transcendental function: the same result on every thread count.
    // Measured (v34, docs/yerel_onarim_sutun.md): from the same start the pattern search reaches a lower penalty
    // (keskin_kama: 300 iterations 25341 -> 12108 with 121 failing faces, the pattern search 4840 with 49); as a
    // stage before or between pattern searches it changes the failing faces left by 0 - 4 (keskin_kama 49 -> 47,
    // kanat 68 -> 68).  Kept for comparison.
    void gradStage(const std::vector<int>& evalFaces, const std::vector<double>& hMin, std::vector<char>& movedAny, bool trace,
                   const std::vector<int>& cmS, const std::vector<int>& cmL)
    {
        const int nM = int(mov_.size());
        const size_t nMs = mov_.size();
        // scaled variables y = x / hMin (per point): G = hMin x dF/dx, a step D moves the point by hMin x D
        std::vector<V> g(nMs), gNew(nMs), d(nMs), x0(nMs), sv(nMs), yv(nMs);
        std::vector<int> act, moved;
        std::vector<char> on(nMs, 0);
        std::vector<char> st0(fG_.size(), 0);
        auto gradient = [&](std::vector<V>& G) {
            ++nGrad_;
            for (int i = 0; i < nM; ++i)
            {
                G[size_t(i)] = V{};
                const double base = localPenalty(i);
                if (!(base > 0)) continue;
                const double e = 1e-5 * hMin[size_t(i)];
                double gg[3];
                for (int a = 0; a < 3; ++a)
                {
                    V dv;
                    (a == 0 ? dv.x : a == 1 ? dv.y : dv.z) = e;
                    const double fp = probeAt(i, dv), fm = probeAt(i, -1.0 * dv);
                    const bool jp = std::abs(fp - base) > 500, jm = std::abs(fm - base) > 500;
                    gg[a] = !jp && !jm ? (fp - fm) / 2e-5 : !jp ? (fp - base) / 1e-5 : !jm ? (base - fm) / 1e-5 : 0.0;
                }
                V gi{gg[0], gg[1], gg[2]};
                if (fixed_[size_t(mov_[size_t(i)])] >= 2) gi = gi - dot(gi, slideN_[size_t(i)]) * slideN_[size_t(i)];
                G[size_t(i)] = gi;
            }
        };
        auto vdot = [&](const std::vector<V>& a, const std::vector<V>& b) {
            double s = 0;
            for (int i = 0; i < nM; ++i) s += dot(a[size_t(i)], b[size_t(i)]);
            return s;
        };
        auto jumpState = [&](int lf) -> char {
            const FaceQ q = measure(lf);
            return q.invalid ? 2 : (q.tet && !tet0_[size_t(lf)]) ? 1 : 0;
        };
        auto putBack = [&](int i) {
            Pt& p = pts_[size_t(mov_[size_t(i)])];
            p.x = x0[size_t(i)].x, p.y = x0[size_t(i)].y, p.z = x0[size_t(i)].z;
            on[size_t(i)] = 0;
        };
        const int mem = 8;
        std::vector<std::vector<V>> Ss, Ys;
        std::vector<double> rho;
        double F = totalPenalty(evalFaces);
        gradient(g);
        int fails = 0;
        gIter_ = 0;
        for (int it = 0; it < P_.gradIters && F > 0; ++it)
        {
            gIter_ = it + 1;
            // direction: two-loop recursion
            for (int i = 0; i < nM; ++i) d[size_t(i)] = -1.0 * g[size_t(i)];
            if (!Ss.empty())
            {
                std::vector<double> al(Ss.size());
                for (int k = int(Ss.size()) - 1; k >= 0; --k)
                {
                    al[size_t(k)] = rho[size_t(k)] * vdot(Ss[size_t(k)], d);
                    for (int i = 0; i < nM; ++i) d[size_t(i)] = d[size_t(i)] - al[size_t(k)] * Ys[size_t(k)][size_t(i)];
                }
                const double gam = vdot(Ss.back(), Ys.back()) / vdot(Ys.back(), Ys.back());
                for (int i = 0; i < nM; ++i) d[size_t(i)] = gam * d[size_t(i)];
                for (size_t k = 0; k < Ss.size(); ++k)
                {
                    const double be = rho[k] * vdot(Ys[k], d);
                    for (int i = 0; i < nM; ++i) d[size_t(i)] = d[size_t(i)] + (al[k] - be) * Ss[k][size_t(i)];
                }
            }
            double gd = vdot(g, d);
            if (!(gd < 0)) // not a descent direction: steepest descent
            {
                Ss.clear(), Ys.clear(), rho.clear();
                for (int i = 0; i < nM; ++i) d[size_t(i)] = -1.0 * g[size_t(i)];
                gd = vdot(g, d);
                if (!(gd < 0)) break; // zero gradient
            }
            double dMax = 0;
            act.clear();
            for (int i = 0; i < nM; ++i)
            {
                if (fixed_[size_t(mov_[size_t(i)])] >= 2) d[size_t(i)] = d[size_t(i)] - dot(d[size_t(i)], slideN_[size_t(i)]) * slideN_[size_t(i)];
                const double l = mag(d[size_t(i)]);
                if (!(l > 0)) continue;
                act.push_back(i);
                dMax = std::max(dMax, l);
            }
            if (act.empty()) break;
            double t = Ss.empty() ? P_.stepRel / dMax : 1.0;
            for (int i : act) x0[size_t(i)] = P3(mov_[size_t(i)]);
            for (int lf : evalFaces) st0[size_t(lf)] = jumpState(lf);
            bool ok = false;
            double Fn = F;
            for (int ls = 0; ls < 10; ++ls, t *= 0.5)
            {
                for (int i : act)
                {
                    const double l = t * mag(d[size_t(i)]);
                    const double sc = (l > P_.stepRel ? P_.stepRel / l : 1.0) * t * hMin[size_t(i)]; // no point beyond stepRel x its shortest edge
                    const V x = x0[size_t(i)] + sc * d[size_t(i)];
                    Pt& p = pts_[size_t(mov_[size_t(i)])];
                    p.x = x.x, p.y = x.y, p.z = x.z;
                    on[size_t(i)] = 1;
                }
                // points whose step breaks a constraint, or makes a face invalid / a new poor tet, stay where they were
                for (int round = 0; round < 50; ++round)
                {
                    for (bool again = true; again;)
                    {
                        again = false;
                        for (int i : act)
                        {
                            if (!on[size_t(i)]) continue;
                            const int v = mov_[size_t(i)];
                            prev_ = x0[size_t(i)];
                            bool good = true;
                            if (bound_[size_t(i)] > 0)
                            {
                                const V ref = start_[size_t(i)] + shift_[size_t(i)];
                                const double r = mag(P3(v) - ref);
                                good = !(r > bound_[size_t(i)] && r > mag(prev_ - ref));
                            }
                            if (good && orderOk(i, v)) continue;
                            putBack(i), again = true;
                        }
                    }
                    refresh(act);
                    bool jump = false;
                    for (int lf : evalFaces)
                    {
                        if (jumpState(lf) <= st0[size_t(lf)]) continue;
                        for (int c : {fOwn_[size_t(lf)], fNei_[size_t(lf)]})
                            if (c >= 0)
                                for (int j = cmS[size_t(c)]; j < cmS[size_t(c) + 1]; ++j)
                                    if (on[size_t(cmL[size_t(j)])]) putBack(cmL[size_t(j)]), jump = true;
                    }
                    if (!jump) break;
                }
                refresh(act);
                moved.clear();
                for (int i : act)
                    if (on[size_t(i)]) moved.push_back(i);
                Fn = totalPenalty(evalFaces);
                double gdm = 0; // slope along the step actually made
                for (int i : moved) gdm += dot(g[size_t(i)], P3(mov_[size_t(i)]) - x0[size_t(i)]) / hMin[size_t(i)];
                if (!moved.empty() && Fn < F + 1e-4 * gdm && Fn < F - 1e-12 * (1.0 + F))
                {
                    ok = true;
                    break;
                }
                for (int i : act) putBack(i);
            }
            if (!ok)
            {
                refresh(act);
                if (trace) std::printf("[LR] grad it %d: no step (F %.6g, memory %zu)\n", it + 1, F, Ss.size());
                if (Ss.empty() || ++fails > 5) break; // steepest descent failed too
                Ss.clear(), Ys.clear(), rho.clear();
                continue;
            }
            for (int i : moved) movedAny[size_t(i)] = 1;
            for (int i : act) on[size_t(i)] = 0;
            gradient(gNew);
            for (int i = 0; i < nM; ++i) sv[size_t(i)] = V{}, yv[size_t(i)] = gNew[size_t(i)] - g[size_t(i)];
            for (int i : moved) sv[size_t(i)] = (1.0 / hMin[size_t(i)]) * (P3(mov_[size_t(i)]) - x0[size_t(i)]);
            const double sy = vdot(sv, yv);
            if (sy > 1e-10 * std::sqrt(vdot(sv, sv) * vdot(yv, yv)))
            {
                if (int(Ss.size()) == mem) Ss.erase(Ss.begin()), Ys.erase(Ys.begin()), rho.erase(rho.begin());
                Ss.push_back(sv), Ys.push_back(yv), rho.push_back(1.0 / sy);
            }
            else Ss.clear(), Ys.clear(), rho.clear();
            if (trace && (it < 10 || it % 10 == 9)) std::printf("[LR] grad it %d F %.6g -> %.6g t %.3g moved %zu / %zu\n", it + 1, F, Fn, t, moved.size(), act.size());
            g.swap(gNew);
            F = Fn;
        }
    }
    int gIter_ = 0;
    long long nGrad_ = 0;
    // Column move: every point of column c by d (in the wall plane).  A defect of the wall polygons under a layer
    // stack - a side face of the prisms almost along the line of its two cell centres - is the same at every level,
    // and no single point can mend it: one level moved sideways by more than its (thin) layer height shears two
    // layers.  The column as a whole keeps every layer height and every column step as it is; the move is kept, like
    // a point move, only if the penalty over every face of every cell around the column drops.  Bound: the wall
    // point at most colSlideMax x its shortest wall edge from its start (it may always move back towards it).
    double tryColumn(int c, const V& d, double cur)
    {
        const int pb = colS_[size_t(c)], pe = colS_[size_t(c) + 1];
        const int base = colL_[size_t(pb)];
        {
            const V s0 = shift_[size_t(base)], s1 = s0 + d;
            const double r = mag(s1), lim = P_.colSlideMax * colLat_[size_t(c)];
            if (r > lim && r > mag(s0)) return cur;
        }
        for (int k = pb; k < pe; ++k)
        {
            Pt& p = pts_[size_t(mov_[size_t(colL_[size_t(k)])])];
            colSaveP_[size_t(k - pb)] = V{p.x, p.y, p.z};
            p.x += d.x, p.y += d.y, p.z += d.z;
        }
        ++nTrial_;
        const int fb = colFS_[size_t(c)], fe = colFS_[size_t(c) + 1], cb = colCS_[size_t(c)], ce = colCS_[size_t(c) + 1];
        for (int k = fb; k < fe; ++k) saveF_[size_t(k - fb)] = fG_[size_t(colF_[size_t(k)])], updateFace(colF_[size_t(k)]);
        for (int k = cb; k < ce; ++k) saveC_[size_t(k - cb)] = cG_[size_t(colC_[size_t(k)])], updateCell(colC_[size_t(k)]);
        const double stop = cur - 1e-12 * (1.0 + cur);
        double s = 0;
        bool ok = stop > 0;
        // the column steps do not change (both ends move); a step shared with a point outside the column must hold
        for (int k = pb; k < pe && ok; ++k)
        {
            const int i = colL_[size_t(k)];
            for (int q = conS_[size_t(i)], e = conS_[size_t(i) + 1]; q < e && ok; ++q)
            {
                const OrderCon& oc = (*cons_)[size_t(conL_[size_t(q)])];
                ok = dot(P3(oc.hi) - P3(oc.lo), oc.u) >= oc.minDot;
            }
        }
        for (int k = colPS_[size_t(c)], e = colPS_[size_t(c) + 1]; k < e && ok; ++k)
        {
            s += facePenalty(colP_[size_t(k)]);
            ok = s < stop; // every term is >= 0: a prefix at the bound decides
        }
        if (ok)
        {
            for (int k = pb; k < pe; ++k) shift_[size_t(colL_[size_t(k)])] = shift_[size_t(colL_[size_t(k)])] + d;
            return s;
        }
        for (int k = pb; k < pe; ++k)
        {
            Pt& p = pts_[size_t(mov_[size_t(colL_[size_t(k)])])];
            p.x = colSaveP_[size_t(k - pb)].x, p.y = colSaveP_[size_t(k - pb)].y, p.z = colSaveP_[size_t(k - pb)].z;
        }
        for (int k = fb; k < fe; ++k) fG_[size_t(colF_[size_t(k)])] = saveF_[size_t(k - fb)];
        for (int k = cb; k < ce; ++k) cG_[size_t(colC_[size_t(k)])] = saveC_[size_t(k - cb)];
        return cur;
    }
    std::vector<int> colS_, colL_, colFS_, colF_, colCS_, colC_, colPS_, colP_; // per column (CSR): points, faces, cells, penalty faces
    std::vector<double> colLat_;
    std::vector<V> colT1_, colT2_, colSaveP_, shift_; // shift_: per movable point, the sum of its column moves
    std::vector<double> flat0_, ang0_; // ang0_: cos of the own target of a face (keepBelow; hasAng0_)
    std::vector<char> tet0_, hasAng0_; // tet0_: faces with a poor decomposition tet at the start
    std::vector<V> start_;
    std::vector<double> bound_; // per movable point: displacement bound from its start (0: none)
    V prev_;
    double cosTarget_ = 0, cosCap_ = -2;
    bool wantAngle_ = false;    // measure() computes the angle (reports only)
};

// PM_LR_DUMP=<file> (diagnostics only): the inputs of every repair() call are written to <file>.<call number> (binary,
// same machine only); tools/lr_harness.cpp reruns the search alone from such a file (seconds instead of a full run).
template <class T>
inline void dumpVec(std::FILE* fp, const std::vector<T>& v)
{
    const long long n = (long long)v.size();
    std::fwrite(&n, sizeof n, 1, fp);
    if (n) std::fwrite(v.data(), sizeof(T), size_t(n), fp);
}
template <class T>
inline bool loadVec(std::FILE* fp, std::vector<T>& v)
{
    long long n = 0;
    if (std::fread(&n, sizeof n, 1, fp) != 1 || n < 0) return false;
    v.resize(size_t(n));
    return !n || std::fread(v.data(), sizeof(T), size_t(n), fp) == size_t(n);
}
struct DumpCase
{
    std::vector<V> pts;
    std::vector<std::vector<int>> faces;
    std::vector<int> owner, neigh, bad;
    int nCells = 0;
    std::vector<char> fixed;
    std::vector<OrderCon> cons;
    Params P;
    std::unordered_map<int, V> slide;
};
template <class Pt, class Faces>
inline void dumpCase(const char* file, const std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh,
                     int nCells, const std::vector<char>& fixed, const std::vector<OrderCon>& cons, const std::vector<int>& badFaces, const Params& P,
                     const std::unordered_map<int, V>* slide)
{
    std::FILE* fp = std::fopen(file, "wb");
    if (!fp) return;
    std::vector<V> pv(pts.size());
    for (size_t i = 0; i < pts.size(); ++i) pv[i] = V{pts[i].x, pts[i].y, pts[i].z};
    std::vector<int> fs(1, 0), fl;
    for (size_t f = 0; f < faces.size(); ++f)
    {
        for (int v : faces[f]) fl.push_back(v);
        fs.push_back(int(fl.size()));
    }
    std::vector<int> sk;
    std::vector<V> sv;
    if (slide)
        for (auto& kv : *slide) sk.push_back(kv.first);
    std::sort(sk.begin(), sk.end());
    for (int k : sk) sv.push_back(slide->at(k));
    dumpVec(fp, pv), dumpVec(fp, fs), dumpVec(fp, fl), dumpVec(fp, owner), dumpVec(fp, neigh), dumpVec(fp, badFaces), dumpVec(fp, fixed);
    dumpVec(fp, cons), dumpVec(fp, sk), dumpVec(fp, sv);
    std::fwrite(&nCells, sizeof nCells, 1, fp), std::fwrite(&P, sizeof P, 1, fp);
    std::fclose(fp);
}
inline bool loadCase(const char* file, DumpCase& D)
{
    std::FILE* fp = std::fopen(file, "rb");
    if (!fp) return false;
    std::vector<int> fs, fl, sk;
    std::vector<V> sv;
    bool ok = loadVec(fp, D.pts) && loadVec(fp, fs) && loadVec(fp, fl) && loadVec(fp, D.owner) && loadVec(fp, D.neigh) && loadVec(fp, D.bad) &&
              loadVec(fp, D.fixed) && loadVec(fp, D.cons) && loadVec(fp, sk) && loadVec(fp, sv);
    ok = ok && std::fread(&D.nCells, sizeof D.nCells, 1, fp) == 1 && std::fread(&D.P, 1, sizeof D.P, fp) > 0; // (a dump of an older, shorter Params: the new fields keep their defaults)
    std::fclose(fp);
    if (!ok) return false;
    D.faces.resize(fs.size() - 1);
    for (size_t f = 0; f + 1 < fs.size(); ++f) D.faces[f].assign(fl.begin() + fs[f], fl.begin() + fs[f + 1]);
    for (size_t i = 0; i < sk.size(); ++i) D.slide[sk[i]] = sv[i];
    return true;
}

// Two independent 64-bit hashes over a byte stream (8-byte words): the key of the memo below.
struct Hash128
{
    std::uint64_t a = 0x9E3779B97F4A7C15ULL, b = 0xC2B2AE3D27D4EB4FULL;
    void word(std::uint64_t w)
    {
        a = (a ^ w) * 0xFF51AFD7ED558CCDULL, a ^= a >> 32;
        b = (b + w) * 0xC4CEB9FE1A85EC53ULL, b ^= b >> 29;
    }
    void bytes(const void* p, size_t n)
    {
        const unsigned char* c = static_cast<const unsigned char*>(p);
        word(n);
        for (; n >= 8; n -= 8, c += 8)
        {
            std::uint64_t w;
            std::memcpy(&w, c, 8);
            word(w);
        }
        if (n)
        {
            std::uint64_t w = 0;
            std::memcpy(&w, c, n);
            word(w);
        }
    }
    template <class T>
    void pod(const T& v) { bytes(&v, sizeof v); }
    template <class T>
    void vec(const std::vector<T>& v) { bytes(v.data(), v.size() * sizeof(T)); }
};

// convenience: one call.
// Memo of the last few calls (per point / face type): the search is serial and deterministic, so the same input - points,
// topology, fixed marks, constraints, failing faces, parameters, compared by a 128-bit hash - gives the same moves.
// The automatic junction-thinning pass builds the mesh again and repairs it again; where thinning changes nothing
// (keskin_kama: the two inputs are byte for byte equal) the second search, as long as the first, is replaced by
// putting the moved points where the first one left them.  The caller's checks run as before.
template <class Pt, class Faces>
inline Report repair(std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh, int nCells,
                     const std::vector<char>& fixed, const std::vector<OrderCon>& cons, const std::vector<int>& badFaces, const Params& Pin,
                     const std::unordered_map<int, V>* slide = nullptr)
{
    if (const char* e = std::getenv("PM_LR_DUMP"))
    {
        static int nDump = 0;
        dumpCase((std::string(e) + "." + std::to_string(nDump++)).c_str(), pts, faces, owner, neigh, nCells, fixed, cons, badFaces, Pin, slide);
    }
    // switches (environment): PM_LR_NOCOLUMN=1 no column moves (the search until v33.9); PM_LR_GRAD=<n> the
    // experimental gradient stage with at most n iterations before the pattern search (default: none)
    Params P = Pin;
    if (std::getenv("PM_LR_NOCOLUMN")) P.colSlideMax = 0;
    if (const char* e = std::getenv("PM_LR_GRAD")) P.gradIters = std::max(0, std::atoi(e));
    struct Memo
    {
        std::uint64_t a = 0, b = 0;
        Report R;
        std::vector<Pt> after; // positions of the moved points (order of R.undo)
    };
    static std::vector<Memo> memo; // the last few searches (a pass can run two: see Params::tetChecker)
    Hash128 h;
    {
        h.pod(nCells), h.word(pts.size()), h.word(faces.size());
        for (const Pt& p : pts)
        {
            const double w[3] = {p.x, p.y, p.z};
            h.bytes(w, sizeof w);
        }
        for (size_t f = 0; f < faces.size(); ++f)
        {
            h.word(faces[f].size());
            for (int v : faces[f]) h.word(std::uint64_t(v));
        }
        h.vec(owner), h.vec(neigh), h.vec(fixed), h.vec(badFaces);
        h.word(cons.size());
        for (const OrderCon& c : cons) // field by field: no padding bytes in the key
        {
            const double w[10] = {double(c.lo), double(c.hi), c.u.x, c.u.y, c.u.z, c.minDot, c.x0.x, c.x0.y, c.x0.z, c.rMax};
            h.bytes(w, sizeof w);
        }
        h.pod(P.maxNonOrtho), h.pod(P.maxSkew), h.pod(P.margin), h.pod(P.rings), h.pod(P.maxPasses), h.pod(P.stepRel), h.pod(P.stepLevels);
        h.pod(P.signedCentre), h.pod(P.diagonals), h.pod(P.oqFloor), h.pod(P.flatCap), h.pod(P.slideMax), h.pod(P.keepBelow), h.pod(P.stallDeg);
        h.pod(P.stallFail), h.pod(P.stallWorst), h.pod(P.tetChecker), h.pod(P.gradIters), h.pod(P.colSlideMax);
        h.pod(P.capAngle), h.pod(P.capMargin), h.pod(P.capWeight);
        std::vector<int> sk;
        if (slide)
            for (auto& kv : *slide) sk.push_back(kv.first);
        std::sort(sk.begin(), sk.end());
        for (int k : sk)
        {
            const V& n = slide->at(k);
            h.pod(k), h.pod(n.x), h.pod(n.y), h.pod(n.z);
        }
    }
    const bool noMemo = std::getenv("PM_LR_NOMEMO") != nullptr; // diagnostics: always search
    if (!noMemo)
        for (const Memo& m : memo)
            if (m.a == h.a && m.b == h.b)
            {
                for (size_t i = 0; i < m.R.undo.size(); ++i) pts[size_t(m.R.undo[i].first)] = m.after[i];
                if (std::getenv("PM_LR_STATS")) std::printf("[LR] the same input as an earlier search: its %zu moved points taken over\n", m.R.undo.size());
                return m.R;
            }
    Repairer<Pt, Faces> r(pts, faces, owner, neigh, nCells, fixed, cons, P, slide);
    Report R = r.run(badFaces);
    if (memo.size() >= 4) memo.erase(memo.begin());
    memo.emplace_back();
    Memo& m = memo.back();
    m.a = h.a, m.b = h.b, m.R = R;
    m.after.resize(R.undo.size());
    for (size_t i = 0; i < R.undo.size(); ++i) m.after[i] = pts[size_t(R.undo[i].first)];
    return R;
}
} // namespace plr

#endif
