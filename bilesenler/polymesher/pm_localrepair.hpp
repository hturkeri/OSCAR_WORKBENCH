// pm_localrepair.hpp - local, quality-targeted point relocation for the few faces of a finished polyhedral mesh that
// are still beyond the quality limits (standard library only; polyMesher runs it automatically, [AUTO-BL]).
//
// Why: the global optimisers of polyMesher minimise a penalty summed over the whole mesh, with the layer structure
// frozen or validated column by column.  At a few BL junctions (a sharp edge where the layers end, a concave corner
// with converging columns, the wedge of a thickness ramp) a handful of faces stay above maxNonOrtho / maxSkewness or
// get a face pyramid of the wrong sign.  A global re-mesh moves such failures elsewhere; this repair works only on the
// cells around those faces and keeps everything else bit for bit.
//
// What it does (all deterministic, in a fixed order whatever the number of threads; no transcendental function decides
// a move):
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
//            pass are tried again; at most 64 kept moves per point and step level.  A point starts its search one
//            level above the step that worked first in its previous search.
//   parallel the points are coloured so that two points of one colour share no cell, face neighbour of a cell or layer-
//            order constraint; colour after colour, the points of a colour are searched in parallel (OpenMP).  The
//            geometry of a rejected trial is put back from a copy, not recomputed.
//   dev      env PM_LR_TRACE prints the region's state after every pass; polyMesher's PM_LR_DUMP=<file> writes the input
//            of a search (dumpInput), PM_LR_STATS prints passes / trial moves / time.
//   result   positions before the search of every moved point (Report::undo), so that the caller can roll back
//            without a copy of the mesh; the caller compares its full check before / after (keepRepair below).
#ifndef PM_LOCALREPAIR_HPP
#define PM_LOCALREPAIR_HPP

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstddef>
#include <unordered_map>
#include <vector>
#ifdef _OPENMP
#include <omp.h>
#endif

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
    long long movesKept = 0, pointsMoved = 0, regionCells = 0, movablePoints = 0, trials = 0;
    int passes = 0, colours = 0; // colours: groups of independent points (searched in parallel)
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
    if (b.openMax > a.openMax || b.orderErr > a.orderErr || b.turned > a.turned) return false;
    // poor decomposition tets (particle tracking only) and strongly warped faces (flatness < 0.5) are reported by the
    // final check but never fail it: they only veto a repair that more than doubles them (the search penalises every
    // new one anyway), and decide a tie
    if (b.faceTet > 2 * a.faceTet + 10 || b.warp > 2 * a.warp + 10) return false;
    const long long s0 = 1000LL * a.invalid + a.badCells, s1 = 1000LL * b.invalid + b.badCells;
    if (s1 != s0) return s1 < s0;
    if (b.nonOrthMax != a.nonOrthMax) return b.nonOrthMax < a.nonOrthMax;
    return b.faceTet + b.warp < a.faceTet + a.warp;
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
    Repairer(std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh, int nCells,
             const std::vector<char>& fixed, const std::vector<OrderCon>& cons, const Params& P, const std::unordered_map<int, V>* slide = nullptr)
        : pts_(pts), faces_(faces), own_(owner), nei_(neigh), nC_(nCells), fixed_(fixed), P_(P), slide_(slide)
    {
        nF_ = int(faces_.size()), nI_ = int(nei_.size());
        fLoc_.assign(size_t(nF_), -1), cLoc_.assign(size_t(nC_), -1);
#ifdef _OPENMP
        ctx_.resize(size_t(std::max(1, omp_get_max_threads())));
#else
        ctx_.resize(1);
#endif
        for (size_t i = 0; i < cons.size(); ++i)
        {
            const OrderCon& c = cons[i];
            if (c.lo < 0 || c.hi < 0) continue;
            conOf_[c.lo].push_back(int(i)), conOf_[c.hi].push_back(int(i));
        }
        cons_ = cons;
        cosTarget_ = std::cos((P_.maxNonOrtho - P_.margin) * 3.14159265358979323846 / 180.0);
    }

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
        std::vector<int> mov;
        for (int c : region)
            for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i)
                for (int v : faces_[size_t(cfL_[size_t(i)])])
                    if (fixed_[size_t(v)] == 0 || (fixed_[size_t(v)] == 2 && slide_ && slide_->count(v))) mov.push_back(v);
        std::sort(mov.begin(), mov.end());
        mov.erase(std::unique(mov.begin(), mov.end()), mov.end());
        R.movablePoints = long(mov.size());
        for (size_t i = 0; i < mov.size(); ++i) local_[mov[i]] = int(i);
        // point -> faces of the movable points (one sweep over all faces)
        pf_.assign(mov.size(), {});
        for (int f = 0; f < nF_; ++f)
            for (int v : faces_[size_t(f)])
            {
                auto it = local_.find(v);
                if (it != local_.end()) pf_[size_t(it->second)].push_back(f);
            }
        pc_.assign(mov.size(), {});
        plf_.assign(mov.size(), {});
        for (size_t i = 0; i < mov.size(); ++i)
        {
            auto& l = pc_[i];
            for (int f : pf_[i])
            {
                l.push_back(own_[f]);
                if (f < nI_) l.push_back(nei_[f]);
            }
            std::sort(l.begin(), l.end());
            l.erase(std::unique(l.begin(), l.end()), l.end());
        }
        // geometry of every face / cell that can change, and of the fixed neighbours across their faces
        std::vector<int> evalCells;
        for (auto& l : pc_) evalCells.insert(evalCells.end(), l.begin(), l.end());
        evalCells.insert(evalCells.end(), region.begin(), region.end());
        std::sort(evalCells.begin(), evalCells.end());
        evalCells.erase(std::unique(evalCells.begin(), evalCells.end()), evalCells.end());
        for (int c : evalCells)
            for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i)
            {
                const int f = cfL_[size_t(i)];
                if (fLoc_[size_t(f)] < 0) updateFace(f);
            }
        for (int c : evalCells)
        {
            updateCell(c);
            for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i)
            {
                const int f = cfL_[size_t(i)];
                if (f >= nI_) continue;
                const int o = own_[f] == c ? nei_[f] : own_[f];
                if (cLoc_[size_t(o)] < 0)
                {
                    for (int j = cfS_[size_t(o)]; j < cfS_[size_t(o) + 1]; ++j)
                        if (fLoc_[size_t(cfL_[size_t(j)])] < 0) updateFace(cfL_[size_t(j)]);
                    updateCell(o);
                }
            }
        }
        // the faces measured: all faces of the region cells and of the cells around the movable points
        std::vector<int> evalFaces;
        for (int c : evalCells)
            for (int i = cfS_[size_t(c)]; i < cfS_[size_t(c) + 1]; ++i) evalFaces.push_back(cfL_[size_t(i)]);
        std::sort(evalFaces.begin(), evalFaces.end());
        evalFaces.erase(std::unique(evalFaces.begin(), evalFaces.end()), evalFaces.end());
        auto summary = [&](int& nBad, int& nInv, double& worst) {
            wantAngle_ = true;
            nBad = nInv = 0, worst = 0;
            for (int f : evalFaces)
            {
                const FaceQ fq = measure(f);
                nInv += fq.invalid;
                nBad += !fq.invalid && (fq.angle > P_.maxNonOrtho || fq.skew > P_.maxSkew);
                worst = std::max(worst, fq.angle);
            }
            wantAngle_ = false;
        };
        // per-face start values: flatness floor, and (keepBelow) the angle of the faces already below the target
        for (int f : evalFaces)
        {
            const FaceQ fq = measure(f);
            const int l = fLoc_[size_t(f)];
            flat0_[size_t(l)] = std::min(fq.flat, P_.flatCap);
            if (fq.tet) tet0_[size_t(l)] = 1;
            if (P_.keepBelow && f < nI_ && fq.cosA > cosTarget_) hasAng0_[size_t(l)] = 1, ang0_[size_t(l)] = std::max(cosTarget_, std::cos(std::acos(fq.cosA) + 0.5 * 3.14159265358979323846 / 180.0));
        }
        summary(R.facesBefore, R.invBefore, R.worstBefore);
        // shortest incident edge per movable point (fixed for the run: the step scale)
        std::vector<double> hMin(mov.size(), 1e300);
        for (size_t i = 0; i < mov.size(); ++i)
            for (int f : pf_[i])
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
        std::unordered_map<int, std::vector<int>> cellMov;
        for (size_t i = 0; i < mov.size(); ++i)
            for (int c : pc_[i]) cellMov[c].push_back(int(i));
        std::vector<char> active(mov.size(), 1), next(mov.size(), 0);
        std::vector<int> startLev(mov.size(), 0);
        // the faces of the cells around each point (localPenalty) and their geometry slots, made before the search: the
        // search then never adds a slot (the threads share the slot tables)
        for (size_t i = 0; i < mov.size(); ++i)
        {
            std::vector<int>& fl = plf_[i];
            for (int c : pc_[i])
                for (int k = cfS_[size_t(c)]; k < cfS_[size_t(c) + 1]; ++k) fl.push_back(cfL_[size_t(k)]);
            std::sort(fl.begin(), fl.end());
            fl.erase(std::unique(fl.begin(), fl.end()), fl.end());
            for (int f : fl)
            {
                fGeo(f), cGeo(own_[size_t(f)]);
                if (f < nI_) cGeo(nei_[size_t(f)]);
            }
            for (int f : pf_[i]) fGeo(f);
            for (int c : pc_[i]) cGeo(c);
        }
        // colours: two points of one colour never touch the same data - a point writes its faces and the cells around it
        // (pc_), and reads those cells' faces, their face neighbours and its layer-order partners.  So points conflict when
        // the cells around one meet the cells around the other or their face neighbours, or when a constraint links them.
        // Greedy colouring in point order; within a colour the points are searched in parallel, colour after colour (the
        // result does not depend on the number of threads).
        std::vector<std::vector<int>> colours;
        {
            std::vector<int> colour(mov.size(), -1), mark;
            std::vector<int> stamp; // per colour: the last point that saw it used
            for (size_t i = 0; i < mov.size(); ++i)
            {
                std::vector<int> nb;
                nb.clear();
                for (int c : pc_[i])
                {
                    auto add = [&](int cc) {
                        auto it = cellMov.find(cc);
                        if (it != cellMov.end()) nb.insert(nb.end(), it->second.begin(), it->second.end());
                    };
                    add(c);
                    for (int k = cfS_[size_t(c)]; k < cfS_[size_t(c) + 1]; ++k)
                    {
                        const int f = cfL_[size_t(k)];
                        if (f < nI_) add(own_[size_t(f)] == c ? nei_[size_t(f)] : own_[size_t(f)]);
                    }
                }
                // symmetric: the points whose ring of cells (cells + face neighbours) holds a cell of this point are
                // found from this point's ring too (cells around a point and their neighbours are symmetric under the
                // face-neighbour relation), so the ring of this point is enough
                auto itc = conOf_.find(mov[i]);
                if (itc != conOf_.end())
                    for (int ci : itc->second)
                        for (int v : {cons_[size_t(ci)].lo, cons_[size_t(ci)].hi})
                        {
                            auto il = local_.find(v);
                            if (il != local_.end()) nb.push_back(il->second);
                        }
                for (int j : nb)
                    if (j < int(i) && colour[size_t(j)] >= 0)
                    {
                        if (int(stamp.size()) <= colour[size_t(j)]) stamp.resize(size_t(colour[size_t(j)]) + 1, -1);
                        stamp[size_t(colour[size_t(j)])] = int(i);
                    }
                int k = 0;
                while (k < int(stamp.size()) && stamp[size_t(k)] == int(i)) ++k;
                colour[i] = k;
                if (int(colours.size()) <= k) colours.resize(size_t(k) + 1);
                colours[size_t(k)].push_back(int(i));
            }
        }
        R.colours = int(colours.size());
        // search directions: the 6 axis directions first, then the 20 diagonals (unit length)
        std::vector<V> dirs = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
        if (P_.diagonals)
            for (int a = -1; a <= 1; ++a)
                for (int b = -1; b <= 1; ++b)
                    for (int c = -1; c <= 1; ++c)
                        if (std::abs(a) + std::abs(b) + std::abs(c) >= 2) dirs.push_back((1.0 / std::sqrt(double(std::abs(a) + std::abs(b) + std::abs(c)))) * V{double(a), double(b), double(c)});
        for (int pass = 0; pass < P_.maxPasses; ++pass)
        {
            R.passes = pass + 1;
            long long kept = 0;
            std::fill(next.begin(), next.end(), 0);
            std::vector<char> movedPass(mov.size(), 0);
            std::vector<int> todo;
            for (const std::vector<int>& col : colours)
            {
                todo.clear();
                for (int i : col)
                    if (active[size_t(i)]) todo.push_back(i);
                const int nT = int(todo.size());
#pragma omp parallel for schedule(dynamic, 4) reduction(+ : kept) if (nT > 8)
                for (int t = 0; t < nT; ++t)
                {
                    Ctx& X = ctx();
                    const size_t i = size_t(todo[size_t(t)]);
                double cur = localPenalty(int(i));
                if (cur <= 0) continue;
                // the search starts one level above the step that worked first in the point's last search (large steps
                // that keep failing are not tried pass after pass)
                const int lev0 = std::max(0, startLev[i] - 1);
                double h = std::ldexp(P_.stepRel * hMin[i], -lev0);
                bool movedHere = false;
                int firstOk = -1;
                for (int lev = lev0; lev < P_.stepLevels && cur > 0; ++lev, h *= 0.5)
                {
                    bool improved = true;
                    for (int nk = 0; improved && cur > 0 && nk < 64; ++nk)
                    {
                        improved = false;
                        for (const V& d : dirs)
                        {
                            const double trial = tryMove(X, int(i), mov[i], h * d, cur);
                            if (trial < cur)
                            {
                                cur = trial, improved = true, ++kept, movedAny[i] = 1, movedHere = true;
                                if (firstOk < 0) firstOk = lev;
                                break;
                            }
                        }
                    }
                }
                movedPass[i] = movedHere;
                if (firstOk >= 0) startLev[i] = firstOk;
                }
            }
            for (size_t i = 0; i < mov.size(); ++i)
                if (movedPass[i])
                    for (int c : pc_[i])
                        for (int j : cellMov[c]) next[size_t(j)] = 1;
            R.movesKept += kept;
            if (trace_)
            {
                int nb, ni;
                double w, pen = 0;
                summary(nb, ni, w);
                for (int f : evalFaces) pen += facePenalty(f);
                std::printf("[LRTRACE] pass %d kept %lld trials %lld bad %d inv %d worst %.4f penalty %.6g\n", pass, kept, trials(), nb, ni, w, pen);
            }
            active.swap(next);
            if (!kept) break;
        }
        for (size_t i = 0; i < mov.size(); ++i)
        {
            if (!movedAny[i]) continue;
            ++R.pointsMoved;
            R.undo.push_back({mov[i], start_[i]});
            if (fixed_[size_t(mov[i])] == 2) R.maxSlide = std::max(R.maxSlide, mag(P3(mov[i]) - start_[i]));
        }
        R.trials = trials();
        summary(R.facesAfter, R.invAfter, R.worstAfter);
        wantAngle_ = true;
        for (int f : evalFaces)
        {
            const FaceQ fq = measure(f);
            if (fq.invalid || fq.angle > P_.maxNonOrtho || fq.skew > P_.maxSkew) R.left.push_back(f);
        }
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
    std::vector<OrderCon> cons_;
    std::unordered_map<int, std::vector<int>> conOf_;
    std::vector<int> cfS_, cfL_;
    std::unordered_map<int, int> local_;
    std::vector<std::vector<int>> pf_, pc_, plf_; // plf_: faces of the cells around a point (localPenalty)
    struct FaceG
    {
        V first, second; // centre, area vector
        double flat = 1; // |S| / sum of the fan areas (1: planar convex)
    };
    // per thread: the saved geometry of a trial move, the position before it, the trial count
    struct Ctx
    {
        std::vector<FaceG> saveF;
        std::vector<CellG> saveC;
        V prev;
        long long trials = 0;
        char pad[64];
    };
    // geometry of the faces / cells measured, dense: fLoc_ / cLoc_ map a mesh face / cell to its slot (-1: none yet);
    // a slot is made on first use with a default value (as operator[] of a map would)
    std::vector<int> fLoc_, cLoc_;
    std::vector<FaceG> fG_;
    std::vector<CellG> cG_;
    FaceG& fGeo(int f)
    {
        int& l = fLoc_[size_t(f)];
        if (l < 0)
        {
            l = int(fG_.size());
            fG_.push_back(FaceG{}), flat0_.push_back(-1.0), ang0_.push_back(0.0), hasAng0_.push_back(0), tet0_.push_back(0);
        }
        return fG_[size_t(l)];
    }
    CellG& cGeo(int c)
    {
        int& l = cLoc_[size_t(c)];
        if (l < 0) l = int(cG_.size()), cG_.push_back(CellG{});
        return cG_[size_t(l)];
    }

    V P3(int v) const { return V{pts_[size_t(v)].x, pts_[size_t(v)].y, pts_[size_t(v)].z}; }
    void updateFace(int f)
    {
        FaceG& g = fGeo(f);
        faceGeom(pts_, faces_[size_t(f)], P_.signedCentre, g.first, g.second, &g.flat);
    }
    void updateCell(int c)
    {
        const int b = cfS_[size_t(c)], e = cfS_[size_t(c) + 1];
        V est;
        for (int i = b; i < e; ++i) est = est + fGeo(cfL_[size_t(i)]).first;
        est = (1.0 / std::max(1, e - b)) * est;
        double v = 0;
        V cc;
        for (int i = b; i < e; ++i)
        {
            const int f = cfL_[size_t(i)];
            const auto& g = fGeo(f);
            const double s = own_[f] == c ? 1.0 : -1.0;
            const double pv = s * dot(g.second, g.first - est) / 3.0;
            v += pv;
            cc = cc + pv * (0.75 * g.first + 0.25 * est);
        }
        CellG& G = cGeo(c);
        G.vol = v, G.cen = v > 0 ? (1.0 / v) * cc : est;
    }
public:
    struct Probe
    {
        double angle, skew;
        int invalid;
    };
    Probe probe(int f)
    {
        wantAngle_ = true;
        const FaceQ q = measure(f);
        return {q.angle, q.skew, q.invalid};
    }

private:
    FaceQ measure(int f)
    {
        FaceQ q;
        const auto& g = fGeo(f);
        const V& C = g.first;
        const V& S = g.second;
        q.flat = g.flat;
        const int o = own_[f];
        const CellG& go = cGeo(o);
        if (!(go.vol > 0) || !(dot(S, C - go.cen) > 0)) q.invalid = 1;
        const double mS0 = mag(S) + 1e-300;
        q.qf = dot(S, C - go.cen) / (mS0 * mag(C - go.cen) + 1e-300);
        q.depth += (go.vol > 0 ? 0.0 : 1.0) + std::max(0.0, -q.qf);
        if (f < nI_)
        {
            const CellG& gn = cGeo(nei_[f]);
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
            for (int v : faces_[size_t(f)]) fd = std::max(fd, std::abs(dot(svHat, P3(v) - C)));
            q.skew = ms / fd;
            q.tet = poorTet(f, C, S, go.cen, &gn.cen);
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
            for (int v : faces_[size_t(f)]) fd = std::max(fd, std::abs(dot(svHat, P3(v) - C)));
            q.skew = ms / fd;
            q.tet = poorTet(f, C, S, go.cen, nullptr);
        }
        return q;
    }
    // the decomposition-tet test of checkQuality: face-centre fan x cell centres, else the best vertex fan
    bool poorTet(int f, const V& C, const V& S, const V& co, const V* cn)
    {
        const auto& fv = faces_[size_t(f)];
        const size_t n = fv.size();
        const V ro = C - co, rn = cn ? *cn - C : V{};
        bool bad = false;
        for (size_t i = 0; i < n && !bad; ++i)
        {
            const V nt = cross(P3(fv[i]) - C, P3(fv[i + 1 < n ? i + 1 : 0]) - C);
            bad = dot(nt, ro) <= 0 || (cn && dot(nt, rn) <= 0);
        }
        if (!bad) return false;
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
            if (mn > 1e-300) return false;
        }
        return true;
    }
    double facePenalty(int f)
    {
        const FaceQ q = measure(f);
        if (q.invalid) return 1e6 * (1.0 + q.depth);
        double p = 0;
        const int l = fLoc_[size_t(f)]; // measure() made the slot
        if (q.tet && !tet0_[size_t(l)]) p += 1e3; // no new face with a poor decomposition tet
        double ct = cosTarget_;
        const double ts = P_.maxSkew - 0.2;
        if (P_.keepBelow && hasAng0_[size_t(l)]) ct = ang0_[size_t(l)];
        if (f < nI_ && q.cosA < ct) p += 3282.806350011744 * (ct - q.cosA) * (ct - q.cosA); // (180/pi)^2: about deg^2
        if (q.skew > ts) p += 100.0 * (q.skew - ts) * (q.skew - ts);
        if (q.qf < P_.oqFloor) p += 1e4 * (P_.oqFloor - q.qf) * (P_.oqFloor - q.qf); // orthogonal quality kept above a floor
        const double ff = flat0_[size_t(l)] >= 0 ? flat0_[size_t(l)] : P_.flatCap; // no face flatter than it was (capped): the repair does not undo PLANAR
        if (q.flat < ff) p += 1e4 * (ff - q.flat) * (ff - q.flat);
        return p;
    }
    // penalty summed over every face of every cell around the movable point i (the faces whose value can change)
    double localPenalty(int i)
    {
        double s = 0;
        for (int f : plf_[size_t(i)]) s += facePenalty(f); // the faces of the point (made before the search)
        return s;
    }
    bool orderOk(const Ctx& X, int v)
    {
        auto it = conOf_.find(v);
        if (it == conOf_.end()) return true;
        for (int ci : it->second)
        {
            const OrderCon& c = cons_[size_t(ci)];
            if (!(dot(P3(c.hi) - P3(c.lo), c.u) >= c.minDot)) return false;
            if (c.rMax > 0 && v == c.hi)
            {
                const double r = mag(P3(c.hi) - c.x0);
                if (r > c.rMax && r > mag(X.prev - c.x0)) return false; // outside its bound: only moves back towards it
            }
        }
        return true;
    }
    void refresh(int i)
    {
        for (int f : pf_[size_t(i)]) updateFace(f);
        for (int c : pc_[size_t(i)]) updateCell(c);
    }
    double tryMove(Ctx& X, int i, int v, V d, double cur)
    {
        if (fixed_[size_t(v)] == 2)
        {
            const V& n = slide_->at(v);
            const double l = mag(d);
            d = d - dot(d, n) * n;
            if (!(mag(d) > 0.2 * l)) return cur; // (nearly) normal to the plane: no move
        }
        const Pt keep = pts_[size_t(v)];
        X.prev = P3(v);
        pts_[size_t(v)].x += d.x, pts_[size_t(v)].y += d.y, pts_[size_t(v)].z += d.z;
        if (bound_[size_t(i)] > 0)
        {
            const double r = mag(P3(v) - start_[size_t(i)]);
            if (r > bound_[size_t(i)] && r > mag(X.prev - start_[size_t(i)]))
            {
                pts_[size_t(v)] = keep;
                return cur;
            }
        }
        if (!orderOk(X, v))
        {
            pts_[size_t(v)] = keep;
            return cur;
        }
        // the geometry the move changes is saved and put back on a rejection (the same values as a recomputation)
        X.saveF.clear(), X.saveC.clear();
        for (int f : pf_[size_t(i)]) X.saveF.push_back(fGeo(f));
        for (int c : pc_[size_t(i)]) X.saveC.push_back(cGeo(c));
        refresh(i);
        ++X.trials;
        const double p = localPenalty(i);
        if (p < cur - 1e-12 * (1.0 + cur)) return p; // a real decrease (also bounds the number of moves)
        pts_[size_t(v)] = keep;
        size_t k = 0;
        for (int f : pf_[size_t(i)]) fG_[size_t(fLoc_[size_t(f)])] = X.saveF[k++];
        k = 0;
        for (int c : pc_[size_t(i)]) cG_[size_t(cLoc_[size_t(c)])] = X.saveC[k++];
        return cur;
    }
    std::vector<Ctx> ctx_;
    Ctx& ctx()
    {
#ifdef _OPENMP
        const size_t t = size_t(omp_get_thread_num());
#else
        const size_t t = 0;
#endif
        return ctx_[t];
    }
    long long trials() const
    {
        long long n = 0;
        for (const Ctx& X : ctx_) n += X.trials;
        return n;
    }
    // per face slot: flat0_ start flatness floor (-1: none), ang0_ cos of the own target (keepBelow, hasAng0_),
    // tet0_ poor decomposition tet at the start
    std::vector<double> flat0_, ang0_;
    std::vector<char> hasAng0_, tet0_;
    std::vector<V> start_;
    std::vector<double> bound_; // per movable point: displacement bound from its start (0: none)
    bool trace_ = std::getenv("PM_LR_TRACE") != nullptr;
    double cosTarget_ = 0;
    bool wantAngle_ = false;    // measure() computes the angle (reports only)
};

// dev: write / read the input of a repair (binary, this machine's layout) - a search can then be rerun alone
template <class Pt, class Faces>
inline void dumpInput(const char* path, const std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh,
                      int nCells, const std::vector<char>& fixed, const std::vector<OrderCon>& cons, const std::vector<int>& bad, const Params& P,
                      const std::unordered_map<int, V>& slide)
{
    std::FILE* fp = std::fopen(path, "wb");
    if (!fp) return;
    auto w = [&](const void* d, size_t n) { std::fwrite(d, 1, n, fp); };
    auto wi = [&](long long v) { w(&v, sizeof v); };
    wi((long long)pts.size());
    for (const auto& p : pts)
    {
        const double x[3] = {p.x, p.y, p.z};
        w(x, sizeof x);
    }
    wi((long long)faces.size());
    for (const auto& f : faces)
    {
        wi((long long)f.size());
        for (int v : f) w(&v, sizeof v);
    }
    wi((long long)owner.size()), w(owner.data(), owner.size() * sizeof(int));
    wi((long long)neigh.size()), w(neigh.data(), neigh.size() * sizeof(int));
    wi(nCells);
    wi((long long)fixed.size()), w(fixed.data(), fixed.size());
    wi((long long)cons.size()), w(cons.data(), cons.size() * sizeof(OrderCon));
    wi((long long)bad.size()), w(bad.data(), bad.size() * sizeof(int));
    w(&P, sizeof P);
    std::vector<std::pair<int, V>> sl(slide.begin(), slide.end());
    std::sort(sl.begin(), sl.end(), [](const std::pair<int, V>& a, const std::pair<int, V>& b) { return a.first < b.first; });
    wi((long long)sl.size()), w(sl.data(), sl.size() * sizeof(sl[0]));
    std::fclose(fp);
}

// convenience: one call
template <class Pt, class Faces>
inline Report repair(std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh, int nCells,
                     const std::vector<char>& fixed, const std::vector<OrderCon>& cons, const std::vector<int>& badFaces, const Params& P,
                     const std::unordered_map<int, V>* slide = nullptr)
{
    Repairer<Pt, Faces> r(pts, faces, owner, neigh, nCells, fixed, cons, P, slide);
    return r.run(badFaces);
}
} // namespace plr

#endif
