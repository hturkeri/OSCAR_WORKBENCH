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
//   speed    local numbering and flat arrays for everything a trial reads, the geometry of a rejected trial restored
//            instead of recomputed, the penalty sum of a trial given up as soon as it cannot be accepted (see run());
//            repair() remembers the last searches by a hash of their input.  Diagnostics (environment): PM_LR_DUMP=<file>
//            writes the input of every repair() call (tools/lr_harness.cpp reruns the search from it), PM_LR_STATS=1 one
//            line of counters per search, PM_LR_TRACE=1 one line per pass, PM_LR_NOMEMO=1 no reuse of an earlier search.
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
    long long movesKept = 0, pointsMoved = 0, regionCells = 0, movablePoints = 0;
    int passes = 0;
    bool stalled = false;  // the search stopped early (Params::stallFail / stallWorst)
    double maxSlide = 0;   // largest displacement of a sliding (boundary) point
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
    // fixed[v]: 0 free, 1 fixed, 2 slides in the plane with the normal slide[v] (planar boundary: the point stays on it)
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
                    if (fixed_[size_t(v)] == 0 || (fixed_[size_t(v)] == 2 && slide_ && slide_->count(v))) mov.push_back(v);
        std::sort(mov.begin(), mov.end());
        mov.erase(std::unique(mov.begin(), mov.end()), mov.end());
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
        slideN_.assign(mov.size(), V{});
        for (int i = 0; i < nM; ++i)
            if (fixed_[size_t(mov[size_t(i)])] == 2) slideN_[size_t(i)] = slide_->at(mov[size_t(i)]);
        auto summary = [&](int& nBad, int& nInv, double& worst) {
            wantAngle_ = true;
            nBad = nInv = 0, worst = 0;
            for (int lf : evalFaces)
            {
                const FaceQ fq = measure(lf);
                nInv += fq.invalid;
                nBad += !fq.invalid && (fq.angle > P_.maxNonOrtho || fq.skew > P_.maxSkew);
                worst = std::max(worst, fq.angle);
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
            if (fixed_[size_t(mov[i])] == 2) bound_[i] = P_.slideMax * hMin[i];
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
        long long bestCount = 1000LL * R.invBefore + R.facesBefore;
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
                const long long count = 1000LL * ni + nb;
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
            if (fixed_[size_t(mov[i])] == 2) R.maxSlide = std::max(R.maxSlide, mag(P3(mov[i]) - start_[i]));
        }
        summary(R.facesAfter, R.invAfter, R.worstAfter);
        wantAngle_ = true;
        for (int lf : evalFaces)
        {
            const FaceQ fq = measure(lf);
            if (fq.invalid || fq.angle > P_.maxNonOrtho || fq.skew > P_.maxSkew) R.left.push_back(fGlob_[size_t(lf)]);
        }
        if (std::getenv("PM_LR_STATS"))
            std::printf("[LR] region %lld cells, movable %d, local cells %d, local faces %d, passes %d, kept moves %lld, trials %lld (%lld rejected before every face was measured)\n",
                        R.regionCells, nM, nLC, nLF, R.passes, R.movesKept, nTrial_, nEarly_);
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

    void init()
    {
        nF_ = int(faces_.size()), nI_ = int(nei_.size());
        cosTarget_ = std::cos((P_.maxNonOrtho - P_.margin) * 3.14159265358979323846 / 180.0);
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
                const double r = mag(P3(c.hi) - c.x0);
                if (r > c.rMax && r > mag(prev_ - c.x0)) return false; // outside its bound: only moves back towards it
            }
        }
        return true;
    }
    double tryMove(int i, int v, V d, double cur)
    {
        if (fixed_[size_t(v)] == 2)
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
            const double r = mag(P3(v) - start_[size_t(i)]);
            if (r > bound_[size_t(i)] && r > mag(prev_ - start_[size_t(i)]))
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
    std::vector<double> flat0_, ang0_; // ang0_: cos of the own target of a face (keepBelow; hasAng0_)
    std::vector<char> tet0_, hasAng0_; // tet0_: faces with a poor decomposition tet at the start
    std::vector<V> start_;
    std::vector<double> bound_; // per movable point: displacement bound from its start (0: none)
    V prev_;
    double cosTarget_ = 0;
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
                     const std::vector<char>& fixed, const std::vector<OrderCon>& cons, const std::vector<int>& badFaces, const Params& P,
                     const std::unordered_map<int, V>* slide = nullptr)
{
    if (const char* e = std::getenv("PM_LR_DUMP"))
    {
        static int nDump = 0;
        dumpCase((std::string(e) + "." + std::to_string(nDump++)).c_str(), pts, faces, owner, neigh, nCells, fixed, cons, badFaces, P, slide);
    }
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
        h.pod(P.stallFail), h.pod(P.stallWorst), h.pod(P.tetChecker);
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
