// pm_planarhost.hpp - PLANAR stage of polyMesher: face warp measured, reduced towards 'facePlanarTol' and reported.
// Included by polyMesher.cpp after the mesh types, the quality check and pm_blhost.hpp (uses PolyMesh, Quality,
// QualityTracker, PeriodicLink, Config); the geometry (measure W = d / D_h, node correction, cuts) is pm_planar.hpp.
//
// Nothing here claims exact planarity: the warp is measured, reduced in controlled steps and reported next to (never
// folded into) the quality measures.  Two steps, after everything that moves points and before the final check and
// the writers:
//   1. planarMove   Nodes that may move: interior nodes of the core only.  Boundary nodes (they lie on the CAD), the
//                   nodes of the boundary-layer structure (heights and directions stay exactly as built) and the
//                   nodes of the cells on cyclic patches never move.  A node is visited only if one of its faces is
//                   above the tolerance.  Sequential pass in node order (thread-count independent): correction
//                   along the area normals of its faces (pln::correction), limited to half the smallest distance
//                   to the other vertices of its cells; kept only if every face of the node is then below the
//                   largest warp its faces had before (pln::acceptWarp) and no face ends above the tolerance worse
//                   than it was (pln::noFaceWorse), else the coordinates are restored.  After the pass the
//                   incremental quality check decides per cell: not invalid, not across the margin-scaled
//                   non-orthogonality / skewness limits or worse beyond them, no new poor decomposition tet or
//                   strongly warped face, not below the orthogonal-quality threshold; the nodes around a cell that
//                   fails are put back (reasons counted), with them the nodes of faces that would end worse.
//   2. planarSplit  Faces still above the tolerance are cut along diagonals between their existing vertices (no new
//                   points; pln::cutPolygon: roughly balanced candidate cuts, the one minimising max(W1, W2), pieces
//                   measured and cut again only if needed).  A cut is not made if a piece would be tiny, folded,
//                   make a cell invalid or (unless planarStrict) break a quality limit of the piece: margin-scaled
//                   non-orthogonality / skewness, orthogonal quality below the threshold, a poor decomposition tet,
//                   interpolation weight below 0.05.  The cut mesh is checked with its true cell centres and cuts
//                   that still harm a cell are taken back (repair rounds).  Faces left above the tolerance are
//                   counted and reported.  The pieces replace the face in place (same owner / neighbour or patch,
//                   same orientation: upper-triangular order and patch ranges stay valid); periodic pairs are
//                   decided together and cut identically, piece i of A paired with piece i of B.
#include <array>
#ifndef PM_PLANARHOST_HPP
#define PM_PLANARHOST_HPP

#include "pm_planar.hpp"

struct PlanarInfo
{
    bool ran = false;
    double tol = 0;
    long faces0 = 0, faces1 = 0;       // faces before / after
    long above0 = 0, aboveMove = 0, above1 = 0; // faces above the tolerance: before, after the point motion, at the end
    long movedPts = 0, sweeps = 0, putBack = 0, frozenPts = 0;
    long byMotion = 0;                 // faces brought into the tolerance by the point motion
    long splitFaces = 0, addedFaces = 0, triangulated = 0, pieces = 0, maxPieces = 0;
    long splitPeriodicPairs = 0;
    long cuts = 0, deeperCuts = 0, relaxedArea = 0, unresolved = 0, keptForLimits = 0, splitRounds = 0;
    long qualityOver = 0;              // faces of the cut mesh beyond a quality limit (never hidden)
    long fixedBoundary = 0, fixedLayer = 0, fixedPeriodic = 0, fixedMoved = 0; // preserved points; fixedMoved must stay 0
    double maxMove = 0;                // largest displacement of a moved point
    // put-back reasons of the point motion: 0 warp rule (per node), then per cell: 1 invalid (volume / pyramid),
    // 2 non-orthogonality, 3 skewness, 4 decomposition tet, 5 strongly warped face, 6 orthogonal quality
    long reason[10] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0}; // 7: restored with a neighbour (a shared face would have ended worse),
    // 8: cell volume below planarVolumeKeep x its volume before the motion, 9: face non-orthogonality raised above planarSoftNonOrtho
    double worst0 = 0, worstMove = 0, worst1 = 0, flat0 = 1, flat1 = 1, angle0 = 0, angle1 = 0;
    long flatBelow08_0 = 0, flatBelow08_1 = 0, flatBelow08Move = 0;
    double flatMove = 1;
    // by kind of face: 0 core, 1 core/layer interface, 2 layer cap, 3 layer side, 4 boundary
    long kindFaces[5] = {0, 0, 0, 0, 0}, kindAbove0[5] = {0, 0, 0, 0, 0}, kindAboveMove[5] = {0, 0, 0, 0, 0}, kindSplit[5] = {0, 0, 0, 0, 0},
         kindAdded[5] = {0, 0, 0, 0, 0}, kindLeft[5] = {0, 0, 0, 0, 0};
    double kindWorst0[5] = {0, 0, 0, 0, 0};
    double secMove = 0, secSplit = 0;
    // the pieces of the cut faces (sorted vertex list -> index of the cut face): identifies them after the renumbering
    std::vector<std::vector<int>> pieceKey;
    std::vector<int> pieceGroup;
    // faces with a poor decomposition tet (planarTetSplit): candidates, cut so that every piece is good
    long tetTargets = 0, tetCut = 0;
};
static const char* const kPlanarKind[5] = {"cekirdek", "arayuz", "katman_kapak", "katman_yan", "sinir"};


static pln::Measure planarFaceMeasure(const PolyMesh& pm, int f, std::vector<pln::V>& buf, bool full = false)
{
    const auto& fv = pm.faces[f];
    buf.resize(fv.size());
    for (size_t i = 0; i < fv.size(); ++i) buf[i] = {pm.pts[fv[i]].x, pm.pts[fv[i]].y, pm.pts[fv[i]].z};
    return pln::measure(buf.data(), nullptr, int(fv.size()), full);
}

// kind of face from the layer index / column of its cells (null: no layers)
static int planarKind(const PolyMesh& pm, int f, const std::vector<int>* cellLayer, const std::vector<int>* cellColumn)
{
    if (f >= pm.nInternal()) return 4;
    if (!cellLayer || cellLayer->empty()) return 0;
    const int lo = (*cellLayer)[pm.owner[f]], ln = (*cellLayer)[pm.neigh[f]];
    if (lo == 0 && ln == 0) return 0;
    if (lo == 0 || ln == 0) return 1;
    return (*cellColumn)[pm.owner[f]] == (*cellColumn)[pm.neigh[f]] ? 2 : 3;
}

struct PlanarCount
{
    long above = 0, flatBelow08 = 0, kindAbove[5] = {0, 0, 0, 0, 0}, kindFaces[5] = {0, 0, 0, 0, 0};
    double worst = 0, flat = 1, angle = 0, kindWorst[5] = {0, 0, 0, 0, 0};
};
// planarity of all faces (W per face; counts above tol)
// flOut / anOut (optional, full only): the per-face flatness ratio / fan-normal angle handed out (moved)
static PlanarCount planarCount(const PolyMesh& pm, double tol, std::vector<double>& W, const std::vector<int>* cellLayer = nullptr,
                               const std::vector<int>* cellColumn = nullptr, bool full = true, std::vector<double>* flOut = nullptr,
                               std::vector<double>* anOut = nullptr)
{
    const int nF = int(pm.faces.size());
    W.assign(nF, 0.0);
    std::vector<double> fl(full ? nF : 0, 1.0), an(full ? nF : 0, 0.0);
    {
        ParScope ps(nF, 2000);
#pragma omp parallel num_threads(ompThreadsFor(nF))
    {
        std::vector<pln::V> buf;
#pragma omp for schedule(static)
        for (int f = 0; f < nF; ++f)
        {
            if (pm.faces[f].size() <= 3) continue;
            const pln::Measure m = planarFaceMeasure(pm, f, buf, full);
            W[f] = m.W;
            if (full) fl[f] = m.flat, an[f] = m.angleDeg;
        }
    }
    }
    // counts, minima and maxima (NaN never taken: std::min / max keep the first argument): exact in any grouping, so
    // blocks of faces in parallel, then the blocks combined
    const int nT = ompThreadsFor(nF, 20000);
    std::vector<PlanarCount> part(nT);
    {
    ParScope ps(nF, 20000);
    forBlocks(nF, nT, [&](int t, long f0, long f1) {
        PlanarCount c; // local (the partial results of neighbouring threads share cache lines)
        for (long fl_ = f0; fl_ < f1; ++fl_)
        {
            const int f = int(fl_);
            const int k = planarKind(pm, f, cellLayer, cellColumn);
            c.kindFaces[k]++;
            c.worst = std::max(c.worst, W[f]), c.kindWorst[k] = std::max(c.kindWorst[k], W[f]);
            if (pln::needsWork(W[f], tol)) c.above++, c.kindAbove[k]++;
            if (full) c.flat = std::min(c.flat, fl[f]), c.angle = std::max(c.angle, an[f]), c.flatBelow08 += fl[f] < 0.8;
        }
        part[t] = c;
    });
    }
    PlanarCount c;
    for (const PlanarCount& P : part)
    {
        c.above += P.above, c.flatBelow08 += P.flatBelow08;
        c.worst = std::max(c.worst, P.worst), c.flat = std::min(c.flat, P.flat), c.angle = std::max(c.angle, P.angle);
        for (int k = 0; k < 5; ++k)
            c.kindAbove[k] += P.kindAbove[k], c.kindFaces[k] += P.kindFaces[k], c.kindWorst[k] = std::max(c.kindWorst[k], P.kindWorst[k]);
    }
    if (full && flOut) flOut->swap(fl);
    if (full && anOut) anOut->swap(an);
    return c;
}
// One face's share of the whole-mesh counts of planarCount (above, worst, flatness, angle; the per-kind fields are
// not used): planarCount's operations, so partial counts combined in any grouping give its result
static void planarCountAdd(PlanarCount& c, double W, double fl, double an, double tol)
{
    c.worst = std::max(c.worst, W);
    if (pln::needsWork(W, tol)) c.above++;
    c.flat = std::min(c.flat, fl), c.angle = std::max(c.angle, an), c.flatBelow08 += fl < 0.8;
}
static void planarCountMerge(PlanarCount& c, const PlanarCount& P)
{
    c.above += P.above, c.flatBelow08 += P.flatBelow08;
    c.worst = std::max(c.worst, P.worst), c.flat = std::min(c.flat, P.flat), c.angle = std::max(c.angle, P.angle);
}

// ----------------------------------------------------------------------------------------------- 1. point motion
// 'fixedIn': points that never move (layer structure); boundary points and the points of the cells on cyclic patches
// are fixed here.  q: quality of the mesh as passed in / of the result (cfg limits).  Returns the number of points
// that ended away from their start position.
// live (optional): the incremental quality check of 'pm' kept by the caller (QualityTracker; brought up to date and
// set to the limits used here) instead of a new one.
// Win (optional): the warp of every face of 'pm' as planarCount gives it (W of pln::measure, 0 for triangles: the
// numbers computed here) - taken over (moved) instead of measuring every face again.
static long planarMove(PolyMesh& pm, const Config& cfg, const std::vector<char>& fixedIn, double tol, int maxSweeps, double oqThr, Quality& q,
                       PlanarInfo& info, QualityTracker* live = nullptr, std::vector<double>* Win = nullptr)
{
    ScopedTimer timer_("planar faces: point motion");
    using QT = QualityTracker;
    const int nF = int(pm.faces.size()), nI = pm.nInternal(), nP = int(pm.pts.size()), nC = pm.nCells;
    const double kLim = cfg.optimizeMargin > 0 && cfg.optimizeMargin < 1 ? cfg.optimizeMargin : 1.0;
    std::vector<char> fixed(nP, 0);
    {
        const int nPi = std::min(nP, int(fixedIn.size()));
        ParScope ps(nPi, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nPi, 20000)) schedule(static)
        for (int v = 0; v < nPi; ++v) fixed[v] = fixedIn[v] ? 2 : 0;
    }
    for (int f = nI; f < nF; ++f)
        for (int v : pm.faces[f]) fixed[v] = 1;
    std::unique_ptr<QT> ownT;
    if (live) live->sync(), live->setLimits(kLim * cfg.maxNonOrtho, kLim * cfg.maxSkewness);
    else ownT.reset(new QT(pm, kLim * cfg.maxNonOrtho, kLim * cfg.maxSkewness));
    QT& T = live ? *live : *ownT;
    {
        // cells on cyclic patches: their centres enter the coupled non-orthogonality / skewness, which the tracker
        // does not see - their points stay
        std::vector<char> cyc(nC, 0);
        bool any = false;
        for (auto& p : pm.patches)
            if (p.type == "cyclic")
                for (int f = p.start; f < p.start + p.size; ++f) cyc[pm.owner[f]] = 1, any = true;
        if (any)
            for (int f = 0; f < nF; ++f)
                if (cyc[pm.owner[f]] || (f < nI && cyc[pm.neigh[f]]))
                    for (int v : pm.faces[f])
                        if (!fixed[v]) fixed[v] = 3;
    }
    {
        long fb = 0, fl = 0, fp = 0; // integer counts: any grouping
        ParScope ps(nP, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nP, 20000)) schedule(static) reduction(+ : fb, fl, fp)
        for (int v = 0; v < nP; ++v) fb += fixed[v] == 1, fl += fixed[v] == 2, fp += fixed[v] == 3;
        info.fixedBoundary += fb, info.fixedLayer += fl, info.fixedPeriodic += fp;
    }
    // Start positions: only of the points that moved (a point changes its coordinates only through an accepted
    // move of its visit; a put-back restores the position before the pass bit for bit), recorded at their first
    // accepted move - the full copy of the points is not kept (memory).
    std::vector<int> startPt;
    std::vector<Vec3> startPos;
    std::vector<char> everMoved(nP, 0);
    const long score0 = 1000L * (T.negVol + T.negPyr) + T.nBadCells;
    // Warp of every face.  The mean planes (vertex average, unit area normal) of the faces of a node are measured
    // when its visit needs them (pln::measure of the current coordinates: the same numbers a stored copy would hold,
    // because every change of a coordinate is followed by a new measure of all faces of the point) - not stored per
    // face (memory: 48 bytes per face).
    std::vector<double> W;
    const bool haveW = Win && int(Win->size()) == nF;
    if (haveW) W.swap(*Win);
    else W.assign(nF, 0.0);
    auto planeOf = [&](int f, std::vector<pln::V>& buf) {
        if (pm.faces[f].size() <= 3) { W[f] = 0; return; }
        W[f] = planarFaceMeasure(pm, f, buf).W;
    };
    // Vertices of every cell around a node that may move (each once): the step limit of a visit is the
    // smallest distance to these; the minimum over the face lists of the cells (every vertex several times) is the
    // same number, the lists only spare the repeated vertices and the face indirection.
    std::vector<int64_t> cvStart; // 64-bit row starts (v33.3): ~17 vertices per polyhedron
    std::vector<int> cvList;
    {
        std::vector<char> needC(nC, 0);
        {
            // (the same value stored by every thread that reaches a cell: relaxed atomic stores)
            ParScope ps(nP, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nP, 20000)) schedule(static)
            for (int p = 0; p < nP; ++p)
                if (!fixed[p])
                    for (int64_t i = T.pcStart[p]; i < T.pcStart[p + 1]; ++i) __atomic_store_n(&needC[T.pcList[i]], char(1), __ATOMIC_RELAXED);
        }
        cvStart.assign(nC + 1, 0);
        // each thread a block of cells into its own list (the vertices of a cell sorted, repeated ones dropped: no
        // per-thread O(points) stamp array - at 24 threads and 60 - 80 M points that was 6 - 8 GB), then copied in
        // cell order (the order inside a cell does not matter: only the minimum distance is taken, and the tile
        // schedule takes the vertices of a cell in any order)
        {
            ParScope ps(nC, 2000);
#pragma omp parallel num_threads(ompThreadsFor(nC, 2000))
        {
            int t = 0, nt = 1;
#ifdef _OPENMP
            t = omp_get_thread_num(), nt = omp_get_num_threads();
#endif
            const int c0 = int(int64_t(nC) * t / nt), c1 = int(int64_t(nC) * (t + 1) / nt);
            std::vector<int> loc;
            for (int c = c0; c < c1; ++c)
            {
                if (!needC[c]) continue;
                const size_t b = loc.size();
                for (int k = T.cfStart[c]; k < T.cfStart[c + 1]; ++k)
                    for (int v : pm.faces[T.cfList[k]]) loc.push_back(v);
                std::sort(loc.begin() + long(b), loc.end());
                loc.erase(std::unique(loc.begin() + long(b), loc.end()), loc.end());
                cvStart[c + 1] = int(loc.size() - b);
            }
#pragma omp barrier
#pragma omp single
            {
                for (int c = 0; c < nC; ++c) cvStart[c + 1] += cvStart[c];
                cvList.resize(size_t(cvStart[nC]));
            }
            std::copy(loc.begin(), loc.end(), cvList.begin() + cvStart[c0]);
        }
        }
    }
    if (!haveW)
    {
        ParScope ps(nF, 2000);
#pragma omp parallel num_threads(ompThreadsFor(nF))
        {
            std::vector<pln::V> buf;
#pragma omp for schedule(static)
            for (int f = 0; f < nF; ++f) planeOf(f, buf);
        }
    }
    std::vector<int> fm(nF, 0), fl;
    int fmk = 0;
    // planes / warp of the faces of the given points
    auto planesAround = [&](const std::vector<int>& ptsList) {
        fl.clear(), ++fmk;
        for (int p : ptsList)
            for (int64_t i = T.pfStart[p]; i < T.pfStart[p + 1]; ++i)
                if (fm[T.pfList[i]] != fmk) fm[T.pfList[i]] = fmk, fl.push_back(T.pfList[i]);
        const int n = int(fl.size());
        {
            ParScope ps(n, 500);
#pragma omp parallel num_threads(ompThreadsFor(n, 500))
        {
            std::vector<pln::V> buf;
#pragma omp for schedule(static)
            for (int i = 0; i < n; ++i) planeOf(fl[i], buf);
        }
        }
    };
    std::vector<char> movable(nF, 0); // faces with at least one node that may move
    {
        ParScope ps(nF, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nF, 20000)) schedule(static)
    for (int f = 0; f < nF; ++f)
        for (int v : pm.faces[f]) movable[f] = movable[f] || !fixed[v];
    }
    auto countAbove = [&]() { // among the faces the motion can change (an integer count: any grouping)
        long n = 0;
        {
            ParScope ps(nF, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nF, 20000)) schedule(static) reduction(+ : n)
        for (int f = 0; f < nF; ++f) n += movable[f] && pln::needsWork(W[f], tol);
        }
        return n;
    };
    // orthogonal quality per cell: the tracker's (orthoCells: the definition and the operations of orthogonalQuality;
    // after an update only the cells around the moved points are computed again, the others keep their values)
    std::vector<double> oq0;
    std::vector<double> ang0, skew0, W0;
    std::vector<unsigned char> ff0;
    std::vector<char> volOk0(nC);
    std::vector<double> vol0(nC);
    // soft guards (below the hard quality limits): the point motion may not shrink a cell below volKeep x its volume
    // before the motion (tiny cells next to large ones: neighbour volume ratio) and may not raise the non-orthogonality
    // of a face above max(its value before, softNO) - measured on the swirler: without them the motion took the
    // neighbour volume ratio max 156 -> 507 and the non-orthogonality P95 25.1 -> 27.4 deg
    const double volKeep = cfg.planarVolumeKeep, softNO = cfg.planarSoftNonOrtho;
    // Faces / cells whose tracker data may differ from the reference state: the faces and cells every update() of
    // the sweep evaluated again (updFaces: angle, skewness, flags; updCells2: volume, flags, orthogonal quality - a
    // superset of the cells whose volume changed).  Everything else holds exactly its reference values, and a face
    // or cell with its reference values never counts as worse (every test below compares with a margin or a flag
    // change; the volume test only for volKeep <= 1, else the cells are all scanned): violations() only looks at
    // these, in the same ascending order as the full scan, so the same cells come out with the same reasons.
    std::vector<char> touchF(nF, 0), touchC(nC, 0);
    std::vector<int> touchFl, touchCl;
    // (the tracker's lists are sets: every entry is handled by one block, the new ones appended in block order -
    // counted per block first, then written straight into the list: no per-thread copies)
    std::vector<long> touchAt;
    auto touchAdd = [&](const std::vector<int>& src, std::vector<char>& mark, std::vector<int>& dst) {
        const long n = long(src.size());
        const int nTt = ompThreadsFor(n, 20000);
        touchAt.assign(size_t(nTt) + 1, 0);
        ParScope ps(n, 20000);
        forBlocks(n, nTt, [&](int t, long i0, long i1) {
            long k = 0;
            for (long i = i0; i < i1; ++i) k += !mark[src[i]];
            touchAt[size_t(t) + 1] = k;
        });
        const size_t d0 = dst.size();
        for (int t = 0; t < nTt; ++t) touchAt[size_t(t) + 1] += touchAt[size_t(t)];
        dst.resize(d0 + size_t(touchAt[size_t(nTt)]));
        forBlocks(n, nTt, [&](int t, long i0, long i1) {
            size_t k = d0 + size_t(touchAt[size_t(t)]);
            for (long i = i0; i < i1; ++i)
                if (!mark[src[i]]) mark[src[i]] = 1, dst[k++] = src[i];
        });
    };
    auto touchUpdated = [&]() {
        touchAdd(T.updFaces, touchF, touchFl);
        touchAdd(T.updCells2, touchC, touchCl);
    };
    // The reference state is copied whole once; afterwards only the touched faces / cells can differ from it (see
    // above: the pass and the put-backs change W only on faces of moved points, which update() evaluates again), so
    // only these entries are copied.
    bool refInit = false;
    auto reference = [&]() {
        const std::vector<double>& oqNow = T.orthoCells();
        if (!refInit)
        {
            ang0 = T.ang, skew0 = T.skew, ff0 = T.ff, W0 = W;
            for (int c = 0; c < nC; ++c) volOk0[c] = T.vol[c] > 0, vol0[c] = T.vol[c];
            oq0 = oqNow;
            refInit = true;
        }
        else
        {
            const int nTf = int(touchFl.size()), nTcl = int(touchCl.size());
            {
                ParScope ps(std::max(nTf, nTcl), 20000);
#pragma omp parallel num_threads(ompThreadsFor(std::max(nTf, nTcl), 20000))
            {
#pragma omp for schedule(static) nowait
                for (int i = 0; i < nTf; ++i)
                {
                    const int f = touchFl[i];
                    ang0[f] = T.ang[f], skew0[f] = T.skew[f], ff0[f] = T.ff[f], W0[f] = W[f], touchF[f] = 0;
                }
#pragma omp for schedule(static)
                for (int i = 0; i < nTcl; ++i)
                {
                    const int c = touchCl[i];
                    volOk0[c] = T.vol[c] > 0, vol0[c] = T.vol[c], oq0[c] = oqNow[c], touchC[c] = 0;
                }
            }
            }
        }
        if (std::getenv("PM_VERIFY") && (ang0 != T.ang || skew0 != T.skew || ff0 != T.ff || W0 != W || vol0 != T.vol || oq0 != oqNow))
            throw std::runtime_error("internal error: planar point motion: incremental reference state differs");
        // (the marks of the touched entries were cleared in the copy loops above; the first call has none)
        touchFl.clear(), touchCl.clear();
    };
    std::vector<int> cm(nC, 0);
    int mk = 0;
    // The marked entries in ascending order (sorted list when short, else a scan of the marks; mark == null: all
    // entries): code(i) is evaluated in parallel (a pure function of the data), then apply(i, code) is called
    // serially in ascending order for the entries with a non-zero code - the calls and their order of a serial loop
    // that evaluates code(i) and applies it right away.
    std::vector<std::vector<std::pair<int, int>>> hitPart;
    auto forAscending = [&](std::vector<int>* lst, const std::vector<char>* mark, int n, auto&& code, auto&& apply) {
        const bool useList = lst && mark && lst->size() * 16 < size_t(n);
        if (useList)
        {
            ParScope ps(long(lst->size()), 50000); // (PM_PROF diagnostics only)
            parallelSort(*lst);
        }
        const long m = useList ? long(lst->size()) : long(n);
        const int nT = ompThreadsFor(m, 4000);
        if (int(hitPart.size()) < nT) hitPart.resize(nT);
        ParScope ps(m, 4000);
        forBlocks(m, nT, [&](int t, long i0, long i1) {
            std::vector<std::pair<int, int>> h; // local (no shared vector header written in the loop), capacity reused
            h.swap(hitPart[t]), h.clear();
            for (long k = i0; k < i1; ++k)
            {
                const int i = useList ? (*lst)[k] : int(k);
                if (!useList && mark && !(*mark)[i]) continue;
                const int c = code(i);
                if (c) h.push_back({i, c});
            }
            hitPart[t].swap(h);
        });
        for (int t = 0; t < nT; ++t)
            for (auto& e : hitPart[t]) apply(e.first, e.second);
    };
    // cells that got worse than the reference state; reasons counted per cell (first reason found)
    // full: every face and cell (the PM_VERIFY self-check of the restriction); reasons: counts per reason (or null)
    auto violations = [&](std::vector<int>& vc, long* reasons, bool full) {
        vc.clear();
        ++mk;
        auto add = [&](int c, int reason) {
            if (cm[c] == mk) return;
            cm[c] = mk, vc.push_back(c);
            if (reasons) reasons[reason]++;
        };
        // code of face f: the reason r (1 .. 9) for both cells, or 100 / 101: volume ratio (reason 8) for the owner /
        // the neighbour
        auto faceCode = [&](int f) -> int {
            const unsigned char b = T.ff[f], b0 = ff0[f];
            const int r = ((b & (QT::FPO | QT::FPN)) & ~b0) ? 1 : ((b & QT::FNO) && T.ang[f] > ang0[f] + 1e-9) ? 2 :
                          ((b & QT::FSK) && T.skew[f] > skew0[f] + 1e-9) ? 3 : ((b & QT::FTET) && !(b0 & QT::FTET)) ? 4 :
                          ((b & QT::FW) && !(b0 & QT::FW)) ? 5 :
                          (softNO > 0 && f < nI && T.ang[f] > std::max(ang0[f], softNO) + 1e-9) ? 9 : 0;
            if (!r && volKeep > 0 && f < nI)
            {
                // neighbour volume ratio of the face may not grow past max(1.1 x before, 20) (guard of the tiny cells)
                const double vo = T.vol[pm.owner[f]], vn = T.vol[pm.neigh[f]], wo = vol0[pm.owner[f]], wn = vol0[pm.neigh[f]];
                if (vo > 0 && vn > 0 && wo > 0 && wn > 0)
                {
                    const double R = std::max(vo / vn, vn / vo), R0 = std::max(wo / wn, wn / wo);
                    if (R > std::max(1.1 * R0, 20.0)) return vo < vn ? 100 : 101;
                }
            }
            return r;
        };
        auto faceApply = [&](int f, int r) {
            if (r >= 100) { add(r == 100 ? pm.owner[f] : pm.neigh[f], 8); return; }
            add(pm.owner[f], r);
            if (f < nI) add(pm.neigh[f], r);
        };
        if (full) forAscending(nullptr, nullptr, nF, faceCode, faceApply);
        else forAscending(&touchFl, &touchF, nF, faceCode, faceApply);
        const std::vector<double>& oq = T.orthoCells();
        auto cellCode = [&](int c) -> int {
            if (!(T.vol[c] > 0) && volOk0[c]) return 1;
            if (oq[c] < oqThr && oq[c] < oq0[c] - 1e-9) return 6;
            if (volKeep > 0 && volOk0[c] && T.vol[c] < volKeep * vol0[c]) return 8;
            return 0;
        };
        auto cellApply = [&](int c, int r) { add(c, r); };
        if (volKeep <= 1 && !full) forAscending(&touchCl, &touchC, nC, cellCode, cellApply);
        else forAscending(nullptr, nullptr, nC, cellCode, cellApply);
        std::sort(vc.begin(), vc.end());
    };
    std::vector<char> frozen(nP, 0), movedNow(nP, 0);
    std::vector<std::vector<int>> actPart;
    std::vector<unsigned char> nBack(nP, 0);
    // step factor of a node: halved at every direct put-back (nBack, at most 3: then the node is frozen), i.e.
    // exactly 2^-nBack - derived from nBack instead of stored
    auto stepOf = [&](int p) {
        double s = 1.0;
        for (int k = 0; k < nBack[p]; ++k) s *= 0.5;
        return s;
    };
    std::vector<int> active, actCand, moved, vc, back, prevOf(nP, -1);
    static const bool verify = std::getenv("PM_VERIFY") != nullptr;
    std::vector<Vec3> prev;
    // The pass can run on several threads with exactly the result of the sequential pass (see below); it is off by
    // default and switched on with the environment variable PM_PLANAR_PARALLEL=1: the dependency chains of the
    // pass are long (thousands of levels when most nodes are active), so it needs the ordered scheduler, whose
    // bookkeeping costs 10 - 40 % of the pass on one thread - measured slower than the plain loop on two shared
    // cores, not measured on a machine with more free cores (docs/performans_kalite_duzlem.md).
    static const bool planarParallel = [] {
        const char* e = std::getenv("PM_PLANAR_PARALLEL");
        return e && *e && std::atoi(e) != 0;
    }();
    struct alignas(64) PassScratch // working data of one visit (one per thread; own cache lines: cnt is written every visit)
    {
        std::vector<pln::PlaneRef> pl;
        std::vector<double> wOld, wNew;
        std::vector<pln::Measure> mNew;
        std::vector<pln::V> buf;
        long cnt[7] = {0, 0, 0, 0, 0, 0, 0}; // PM_DIAG: visits, within the tolerance, unchanged since a failure, no move, trials, accepted, face measures of trials
    };
    std::vector<PassScratch> passScratch(1);
    std::vector<char> passMoved;
    std::vector<unsigned char> passRejects; // rejected trial steps of the visit (at most two)
    std::vector<int> lastOfCell, pred, predStart;
    std::vector<long> lastChange(nP, 0), lastFail(nP, 0);
    long tick = 0;
    // planarColoring (class B, default on): tile schedule of the nodes that may move (conflict: a shared cell), built
    // once.  The visit of a node reads / writes only the data of its cells (see the pass below), so tiles with no
    // shared cell can run at the same time.
    std::vector<int> colourStart, colourOrder, runStart;
    TileSchedule tiles;
    if (cfg.planarColoring && maxSweeps > 0)
    {
        ScopedTimer tCol("planar faces: tile colouring");
        std::vector<int> mov;
        for (int v = 0; v < nP; ++v)
            if (!fixed[v]) mov.push_back(v);
        // the cells of a movable node are exactly the cells with a vertex list here (cvStart / cvList: the vertices
        // of every cell around a movable node), so the adjacency is that of the cells of the nodes
        buildTileScheduleCells(tiles, pm.pts, mov, nC, [&](int c, auto&& fn) {
            for (int64_t k = cvStart[c]; k < cvStart[c + 1]; ++k) fn(cvList[k]);
        });
        if (std::getenv("PM_VERIFY"))
        {
            TileSchedule t2;
            buildTileSchedule(t2, pm.pts, mov, [&](int p, auto&& fn) {
                for (int64_t i = T.pcStart[p]; i < T.pcStart[p + 1]; ++i) fn(T.pcList[i]);
            });
            if (t2.colour != tiles.colour || t2.tileOf != tiles.tileOf || t2.rank != tiles.rank)
                throw std::runtime_error("internal error: planar tile schedule from the cells differs");
        }
        std::printf("    planar faces: coloured point motion (planarColoring on): %d tiles of %d nodes, %d colours\n", tiles.nTiles, kTileNodes,
                    tiles.nColours);
    }
    // PM_DIAG: wall / CPU seconds per part of the sweeps (diagnostics only)
    static const bool diag = std::getenv("PM_DIAG") != nullptr;
    const char* const phName[9] = {"active", "reference", "order", "pass", "after-pass", "update", "violations", "put-back", "count"};
    double phW[9] = {0}, phC[9] = {0}, phP[9] = {0}; // phP: inside parallel regions (PM_PROF)
    auto phT = std::chrono::steady_clock::now();
    double phCpu = diag ? cpuSeconds() : 0, phPar = parProf().par + parProf().small;
    auto ph = [&](int k) {
        if (!diag) return;
        const auto t = std::chrono::steady_clock::now();
        const double c = cpuSeconds(), pp = parProf().par + parProf().small;
        phW[k] += std::chrono::duration<double>(t - phT).count(), phC[k] += c - phCpu, phP[k] += pp - phPar, phT = t, phCpu = c, phPar = pp;
    };
    long above = countAbove();
    int stall = 0;
    for (int it = 0; it < maxSweeps && above > 0; ++it)
    {
        // only nodes with a face above the tolerance: no move where the neighbourhood is already within it
        ph(8);
        // (the nodes in ascending order: each block of nodes into its own list, the lists in block order)
        // Incremental after the first sweep (R4, exact): between two sweeps W changes only on faces whose W differs
        // from the reference copy W0 (taken at the start of the sweep; the faces evaluated by the sweep's updates,
        // touchFl, are a superset of them), and 'frozen' is only ever set, on nodes of the sweep's active set.  A
        // node outside the old active set and off every changed face keeps its (inactive) state, so the new set is
        // the test applied to: the old set + the movable vertices of the changed faces (sorted, unique).  When that
        // is not much smaller than the node range, the full scan.
        bool incr = it > 0 && touchFl.size() < size_t(nP);
        auto activeTest = [&](int p) {
            if (fixed[p] || frozen[p]) return false;
            for (int64_t i = T.pfStart[p]; i < T.pfStart[p + 1]; ++i)
                if (pln::needsWork(W[T.pfList[i]], tol)) return true;
            return false;
        };
        auto changedVerts = [&](int f) { // movable vertices of a face whose W changed in the last sweep (0: unchanged)
            if (std::memcmp(&W[f], &W0[f], sizeof(double)) == 0) return 0;
            int k = 0;
            for (int v : pm.faces[f]) k += !fixed[v];
            return k;
        };
        if (incr)
        {
            // size of the candidate list first (it is built only when small: no large transient list)
            const long nTf = long(touchFl.size());
            long nCand = long(active.size());
            {
                ParScope ps(nTf, 5000);
#pragma omp parallel for num_threads(ompThreadsFor(nTf, 5000)) schedule(static) reduction(+ : nCand)
                for (long i = 0; i < nTf; ++i) nCand += changedVerts(touchFl[i]);
            }
            incr = nCand * 3 < long(nP); // (else the full scan is cheaper than the sort)
        }
        if (incr)
        {
            std::vector<int>& cand = actCand;
            cand.assign(active.begin(), active.end()); // the old set (a copy only on this path: late sweeps, small sets)
            const long nTf = long(touchFl.size());
            const int nTa = ompThreadsFor(nTf, 5000);
            if (int(actPart.size()) < nTa) actPart.resize(nTa);
            {
                ParScope ps(nTf, 5000);
                forBlocks(nTf, nTa, [&](int t, long i0, long i1) {
                    std::vector<int> l;
                    l.swap(actPart[t]), l.clear();
                    for (long i = i0; i < i1; ++i)
                    {
                        const int f = touchFl[i];
                        if (std::memcmp(&W[f], &W0[f], sizeof(double)) == 0) continue;
                        for (int v : pm.faces[f])
                            if (!fixed[v]) l.push_back(v);
                    }
                    actPart[t].swap(l);
                });
            }
            for (int t = 0; t < nTa; ++t) cand.insert(cand.end(), actPart[t].begin(), actPart[t].end());
        }
        active.clear();
        if (incr)
        {
            std::vector<int>& cand = actCand;
            {
                ParScope ps(long(cand.size()), 50000);
                parallelSort(cand);
            }
            cand.erase(std::unique(cand.begin(), cand.end()), cand.end());
            const long nCd = long(cand.size());
            const int nTc = ompThreadsFor(nCd, 5000);
            if (int(actPart.size()) < nTc) actPart.resize(nTc);
            {
                ParScope ps(nCd, 5000);
                forBlocks(nCd, nTc, [&](int t, long i0, long i1) {
                    std::vector<int> l;
                    l.swap(actPart[t]), l.clear();
                    for (long i = i0; i < i1; ++i)
                        if (activeTest(cand[i])) l.push_back(cand[i]);
                    actPart[t].swap(l);
                });
            }
            for (int t = 0; t < nTc; ++t) active.insert(active.end(), actPart[t].begin(), actPart[t].end());
        }
        if (!incr || verify)
        {
            // full scan (into 'active' itself, as before: its capacity and the block lists' are reused across sweeps)
            std::vector<int> fullV;
            std::vector<int>& full = incr ? fullV : active;
            const int nTa = ompThreadsFor(nP, 20000);
            if (int(actPart.size()) < nTa) actPart.resize(nTa);
            {
                ParScope ps(nP, 20000);
                forBlocks(nP, nTa, [&](int t, long p0, long p1) {
                    std::vector<int> l; // local (no shared vector header written in the loop), capacity reused
                    l.swap(actPart[t]), l.clear();
                    for (long pl = p0; pl < p1; ++pl)
                        if (activeTest(int(pl))) l.push_back(int(pl));
                    actPart[t].swap(l);
                });
            }
            for (int t = 0; t < nTa; ++t) full.insert(full.end(), actPart[t].begin(), actPart[t].end());
            if (incr && full != active) throw std::runtime_error("internal error: planar point motion: incremental active set differs from the full scan");
        }
        if (active.empty()) break;
        ph(0);
        reference();
        ph(1);
        const int nA = int(active.size());
        const auto tA = std::chrono::steady_clock::now();
        // Pass in ascending node order.  Each node: correction from the current mean planes of its faces, limited to
        // half the smallest distance to the other vertices of its cells; kept only if every face of the node is then
        // below the largest warp its faces had just before the move (acceptWarp) and no face ends above the tolerance
        // with more warp than it had (noFaceWorse); otherwise the coordinates are restored (then half the step is
        // tried once).
        // One thread unless PM_PLANAR_PARALLEL=1 (see planarParallel above).  Then
        // parallel with the outcome of the sequential order (any thread count): the visit of node p reads the
        // coordinates of the vertices of the cells of p, the planes / warp of the faces of p and the change marks of
        // their vertices, and writes the coordinates and marks of p and the planes / warp of the faces of p.  Two
        // visits therefore touch common data only if their nodes share a cell, and such visits are run in node
        // order (runOrdered: every visit waits for the last earlier node of each of its cells; a chain of these
        // orders any two nodes of a cell).  The event marks lastChange / lastFail only need the order of the events:
        // visit a of the pass gets tick + a + 1 (the sequential loop numbers the same events in the same order).
        moved.clear();
        prev.resize(nA);
        passMoved.assign(nA, 0), passRejects.assign(nA, 0);
        const long tick0 = tick;
        // seq: position of the visit in the visit order of the pass (node order, or colour order with planarColoring)
        auto visit = [&](int a, long seq, PassScratch& sc) {
            const int p = active[a];
            const Vec3 x = pm.pts[p];
            prev[a] = x, prevOf[p] = a;
            const int64_t f0 = T.pfStart[p];
            const int nPf = int(T.pfStart[p + 1] - f0);
            auto &pl = sc.pl;
            auto &wOld = sc.wOld, &wNew = sc.wNew;
            auto& mNew = sc.mNew;
            pl.clear(), wOld.resize(nPf), wNew.resize(nPf), mNew.resize(nPf);
            sc.cnt[0]++;
            double wm = 0;
            for (int i = 0; i < nPf; ++i)
            {
                const int f = T.pfList[f0 + i];
                wOld[i] = W[f], wm = std::max(wm, W[f]);
            }
            if (!pln::needsWork(wm, tol)) { sc.cnt[1]++; return; } // the neighbourhood is within the tolerance: no move
            if (lastFail[p] > 0) // rejected before: tried again only after a vertex of its faces changed
            {
                bool changed = false;
                for (int i = 0; i < nPf && !changed; ++i)
                    for (int v : pm.faces[T.pfList[f0 + i]])
                        if (lastChange[v] > lastFail[p]) { changed = true; break; }
                if (!changed) { sc.cnt[2]++; return; }
            }
            double dmin = 1e300;
            for (int64_t i = T.pcStart[p]; i < T.pcStart[p + 1]; ++i)
            {
                const int c = T.pcList[i];
                for (int64_t k = cvStart[c]; k < cvStart[c + 1]; ++k)
                {
                    const int v = cvList[k];
                    if (v == p) continue;
                    const Vec3 e = pm.pts[v] - x;
                    const double l2 = dot(e, e);
                    if (l2 > 0 && l2 < dmin) dmin = l2;
                }
            }
            const double lim = dmin < 1e300 ? 0.5 * std::sqrt(dmin) * stepOf(p) : 0.0;
            // mean planes of the faces of the node (faces with more than three vertices and an area vector)
            for (int i = 0; i < nPf; ++i)
            {
                const int f = T.pfList[f0 + i];
                if (pm.faces[f].size() <= 3) continue;
                const pln::Measure m = planarFaceMeasure(pm, f, sc.buf);
                if (m.area > 0) pl.push_back({m.avg, m.nrm});
            }
            const pln::V y = pln::correction({x.x, x.y, x.z}, pl.data(), int(pl.size()), lim);
            const Vec3 d = Vec3{y.x, y.y, y.z} - x;
            if (!(mag(d) > 0)) { sc.cnt[3]++; return; }
            bool ok = false;
            for (double s = 1.0; s > 0.4 && !ok; s *= 0.5)
            {
                pm.pts[p] = x + s * d;
                sc.cnt[4]++;
                // pln::acceptWarp and pln::noFaceWorse face by face (both are "every face satisfies ..."; wm is the
                // largest old warp, nPf > 0): the first face that fails decides, the others need not be measured
                ok = true;
                for (int i = 0; i < nPf && ok; ++i)
                {
                    const int f = T.pfList[f0 + i];
                    mNew[i] = pm.faces[f].size() > 3 ? planarFaceMeasure(pm, f, sc.buf) : pln::Measure();
                    wNew[i] = mNew[i].W;
                    sc.cnt[6]++;
                    ok = wNew[i] < wm && !(pln::needsWork(wNew[i], tol) && wNew[i] > wOld[i]);
                }
                if (!ok) passRejects[a]++;
            }
            if (!ok) { pm.pts[p] = x, lastFail[p] = tick0 + seq + 1; return; }
            lastChange[p] = tick0 + seq + 1, lastFail[p] = 0;
            for (int i = 0; i < nPf; ++i)
            {
                const int f = T.pfList[f0 + i];
                if (pm.faces[f].size() <= 3) continue;
                W[f] = mNew[i].W;
            }
            passMoved[a] = 1;
            sc.cnt[5]++;
        };
        const int nT = planarParallel ? ompThreadsFor(nA, 2000) : 1;
        if (cfg.planarColoring)
        {
            // Coloured pass (class B, cfg planarColoring on): no node of a tile shares a cell with a node of another
            // tile of the same colour, so their visits touch disjoint data (see above) and the tiles of one colour run
            // at the same time, each tile sequentially; colours one after the other.  The outcome (event numbers
            // included: position in this order) is that of the sequential pass in the order (tile colour, tile,
            // Morton position) - for every thread count; it differs from the node-order pass of v24 (planarColoring off).
            const int nTc = ompThreads();
            if (int(passScratch.size()) < nTc) passScratch.resize(nTc);
            tileOrder(tiles, active, colourOrder, colourStart, runStart);
            ph(2);
            int r0 = 0; // first run of the colour
            for (int k = 0; k < tiles.nColours; ++k)
            {
                const int b = colourStart[k], e = colourStart[k + 1];
                if (b == e) continue;
                int r1 = r0;
                while (runStart[r1] < e) ++r1; // runs r0 .. r1-1 belong to colour k
                const int nRuns = r1 - r0;
                const int nTk = std::max(1, std::min(nTc, ompThreadsFor(e - b, 64) > 1 ? nRuns : 1));
                (void)nTk;
                ParScope ps(e - b, 64);
#pragma omp parallel for num_threads(nTk) schedule(dynamic, 1)
                for (int r = r0; r < r1; ++r)
                {
#ifdef _OPENMP
                    const int thread = omp_get_thread_num();
#else
                    const int thread = 0;
#endif
                    for (int i = runStart[r]; i < runStart[r + 1]; ++i) visit(colourOrder[i], i, passScratch[thread]);
                }
                r0 = r1;
            }
        }
        else if (nT <= 1)
            for (int a = 0; a < nA; ++a) visit(a, a, passScratch[0]);
        else
        {
            if (int(passScratch.size()) < nT) passScratch.resize(nT);
            // every visit waits for the last earlier node of each of its cells
            lastOfCell.assign(nC, -1);
            pred.clear(), predStart.assign(nA + 1, 0);
            for (int a = 0; a < nA; ++a)
            {
                const int p = active[a], b = int(pred.size());
                for (int64_t i = T.pcStart[p]; i < T.pcStart[p + 1]; ++i)
                {
                    const int c = T.pcList[i];
                    if (lastOfCell[c] >= 0) pred.push_back(lastOfCell[c]);
                    lastOfCell[c] = a;
                }
                std::sort(pred.begin() + b, pred.end());
                pred.erase(std::unique(pred.begin() + b, pred.end()), pred.end());
                if (pred.size() > size_t(0x7fffffff)) throw std::length_error("sweep dependency list: more than 2^31 entries"); // (int CSR, v33.3 guard)
                predStart[a + 1] = int(pred.size());
            }
            runOrdered(nA, predStart, pred, nT, [&](int a, int thread) { visit(a, a, passScratch[thread]); });
        }
        tick = tick0 + nA;
        ph(3);
        {
            // blocks of the visits (every node once in 'active'): the lists in block order = the serial loop's lists
            // (counted per block, then written straight into the lists: no per-thread copies)
            const int nTp = ompThreadsFor(nA, 20000);
            std::vector<std::array<long, 3>> cnt(size_t(std::max(1, nTp)) + 1, std::array<long, 3>{0, 0, 0}); // rejects, moved, new start
            ParScope ps(nA, 20000);
            forBlocks(nA, nTp, [&](int t, long a0, long a1) {
                std::array<long, 3> c{0, 0, 0};
                for (long a = a0; a < a1; ++a)
                {
                    c[0] += passRejects[a];
                    if (passMoved[a]) c[1]++, c[2] += !everMoved[active[a]];
                }
                cnt[size_t(t) + 1] = c;
            });
            for (int t = 0; t < nTp; ++t)
                for (int k = 0; k < 3; ++k) cnt[size_t(t) + 1][k] += cnt[size_t(t)][k];
            info.reason[0] += cnt[size_t(nTp)][0];
            const size_t m0 = moved.size(), s0 = startPt.size();
            moved.resize(m0 + size_t(cnt[size_t(nTp)][1]));
            startPt.resize(s0 + size_t(cnt[size_t(nTp)][2])), startPos.resize(s0 + size_t(cnt[size_t(nTp)][2]));
            forBlocks(nA, nTp, [&](int t, long a0, long a1) {
                size_t im = m0 + size_t(cnt[size_t(t)][1]), is = s0 + size_t(cnt[size_t(t)][2]);
                for (long al = a0; al < a1; ++al)
                {
                    const int a = int(al);
                    if (!passMoved[a]) continue;
                    const int p = active[a];
                    movedNow[p] = 1, moved[im++] = p;
                    if (!everMoved[p]) everMoved[p] = 1, startPt[is] = p, startPos[is] = prev[a], ++is; // prev[a]: position before the first accepted move
                }
            });
        }
        if (moved.empty()) break;
        const auto tB = std::chrono::steady_clock::now();
        int nRounds = 0;
        ph(4);
        T.update(moved);
        touchUpdated();
        ph(5);
        // Quality validation of the pass (incremental check): the nodes around every cell that got worse than the
        // reference state are put back to their positions before the pass.  A face next to a restored node that is
        // then above the tolerance and worse than before the pass gets its other moved nodes restored too, so a
        // failed correction leaves the previous state there.  Repeated until the state is clean.
        for (int round = 0;; ++round)
        {
            back.clear(), ++nRounds;
            violations(vc, info.reason, false);
            ph(6);
            if (std::getenv("PM_VERIFY")) // self-check: the same cells and reasons as the scan of the whole mesh
            {
                long r1[10] = {0}, r2[10] = {0};
                std::vector<int> v1, v2;
                violations(v1, r1, false), violations(v2, r2, true);
                if (v1 != vc || v2 != vc || !std::equal(r1, r1 + 10, r2))
                    throw std::runtime_error("internal error: planar point motion: restricted quality validation differs from the full scan");
            }
            auto cellPts = [&](int c) {
                for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                    for (int v : pm.faces[T.cfList[i]])
                        if (movedNow[v]) movedNow[v] = 0, back.push_back(v);
            };
            for (int c : vc) // first the nodes of the cell itself; only if none of them moved, those of its neighbours
            {
                const size_t n0 = back.size();
                cellPts(c);
                if (back.size() > n0) continue;
                for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                {
                    const int f = T.cfList[i];
                    if (f < nI) cellPts(pm.owner[f] == c ? pm.neigh[f] : pm.owner[f]);
                }
            }
            const size_t nDirect = back.size();
            if (back.empty() && !vc.empty()) // cannot happen (the reference state is clean): undo the whole pass
                for (int v : moved)
                    if (movedNow[v]) movedNow[v] = 0, back.push_back(v);
            if (back.empty()) { ph(7); break; }
            for (size_t done = 0; done < back.size();)
            {
                const size_t end = back.size();
                std::vector<int> part(back.begin() + done, back.end());
                for (int v : part) pm.pts[v] = prev[prevOf[v]], lastChange[v] = ++tick;
                planesAround(part);
                for (int f : fl)
                    if (pln::needsWork(W[f], tol) && W[f] > W0[f])
                        for (int v : pm.faces[f])
                            if (movedNow[v]) movedNow[v] = 0, back.push_back(v), info.reason[7]++;
                done = end;
            }
            for (size_t i = 0; i < back.size(); ++i)
            {
                const int v = back[i];
                info.putBack++;
                if (i >= nDirect) continue; // restored with a neighbour: no penalty
                if (++nBack[v] >= 3) frozen[v] = 1; // step factor halved (stepOf)
            }
            std::sort(back.begin(), back.end());
            ph(7);
            T.update(back);
            touchUpdated();
            ph(5);
        }
        for (int v : moved) movedNow[v] = 0;
        // faces above the tolerance (R4, exact): W changed only on faces evaluated by the sweep's updates (touchFl)
        // and W0 holds every face's value at the start of the sweep, so the count changes by the difference there
        long a2 = above;
        {
            const long nTf = long(touchFl.size());
            long d = 0;
            ParScope ps(nTf, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nTf, 20000)) schedule(static) reduction(+ : d)
            for (long i = 0; i < nTf; ++i)
            {
                const int f = touchFl[i];
                if (movable[f]) d += long(pln::needsWork(W[f], tol)) - long(pln::needsWork(W0[f], tol));
            }
            a2 += d;
        }
        if (verify && a2 != countAbove()) throw std::runtime_error("internal error: planar point motion: incremental count above the tolerance differs");
        ph(8);
        info.sweeps = it + 1;
        if (std::getenv("PM_DIAG"))
            std::printf("    PM_DIAG planar sweep %d: active %d (%s), moved %zu, faces above the tolerance %ld -> %ld; pass %.3fs, validation %.3fs (%d rounds)\n",
                        it + 1, nA, incr ? "incremental" : "full scan", moved.size(), above, a2, std::chrono::duration<double>(tB - tA).count(),
                        std::chrono::duration<double>(std::chrono::steady_clock::now() - tB).count(), nRounds);
        if (diag)
        {
            static double last[9] = {0};
            std::printf("    PM_DIAG planar sweep %d cpu:", it + 1);
            for (int k = 0; k < 9; ++k) std::printf(" %s %.3f", phName[k], phC[k] - last[k]), last[k] = phC[k];
            std::printf("\n");
        }
        stall = a2 < above - std::max(1L, above / 64) ? 0 : stall + 1;
        above = a2;
        if (stall >= 2) break; // two sweeps in a row with less than 1/64 fewer faces above the tolerance
    }
    if (diag)
    {
        long cn[7] = {0, 0, 0, 0, 0, 0, 0};
        for (auto& sc : passScratch)
            for (int k = 0; k < 7; ++k) cn[k] += sc.cnt[k];
        std::printf("    PM_DIAG planar visits %ld: within tol %ld, unchanged since failure %ld, no move %ld, trial steps %ld, accepted %ld, face measures in trials %ld\n", cn[0], cn[1], cn[2],
                    cn[3], cn[4], cn[5], cn[6]);
        std::printf("    PM_DIAG planar point motion parts (wall / cpu / in parallel regions s):");
        for (int k = 0; k < 9; ++k) std::printf(" %s %.3f / %.3f / %.3f;", phName[k], phW[k], phC[k], phP[k]);
        std::printf("\n");
    }
    T.setLimits(cfg.maxNonOrtho, cfg.maxSkewness);
    const long score1 = 1000L * (T.negVol + T.negPyr) + T.nBadCells;
    long nMoved = 0;
    if (score1 > score0) // never worse than before (cannot happen with the per-sweep validation)
    {
        for (size_t i = 0; i < startPt.size(); ++i) pm.pts[startPt[i]] = startPos[i];
        std::printf("    planar faces: point motion rolled back (quality score %ld -> %ld)\n", score0, score1);
    }
    else
    {
        // the points never recorded never changed (displacement 0: neither counted nor a larger maximum)
        for (size_t i = 0; i < startPt.size(); ++i)
        {
            const int v = startPt[i];
            const double dv = mag(pm.pts[v] - startPos[i]);
            nMoved += dv > 0, info.maxMove = std::max(info.maxMove, dv);
            if (dv > 0 && fixed[v]) info.fixedMoved++;
        }
        if (nMoved > 0) q = T.make();
    }
    for (int v = 0; v < nP; ++v) info.frozenPts += frozen[v];
    info.movedPts = nMoved;
    return nMoved;
}

// ------------------------------------------------------------------------------------------------- 2. splitting
// Quality check of the cut meshes of the selection rounds (incremental; checkQuality bit for bit).
// The cut mesh of a round is 'orig' with face f replaced by nNew[f] faces (its pieces, or itself) at firstNew[f].  The
// cuts of round 1 are never changed afterwards, only taken back (the face is then whole again), so every face of every
// round has a fixed slot in the face layout of round 1: slot s0[f] + k for the k-th face of f.  The per-face and per-cell
// values live in that layout; a round after the first re-evaluates only around the faces whose cut was taken back:
// their cells (geometry), the faces of these cells (centre-dependent measures) and the cells of those faces (flags).
// Every value is computed with the expressions and the operation order of checkQuality (face geometry by faceGeom,
// cell geometry over the cell's faces in ascending face order, the per-face checks, the per-cell flags; maxima / minima
// and integer counts in blocks, the floating-point sums serial in mesh order), so make() equals
// checkQuality(cut mesh) bit for bit; PM_VERIFY compares the two in every round.
// Not used (the caller does the full check) when a face of 'orig' has the same cell on both sides (never in a valid
// mesh): the per-cell face order then differs from cellFacesAscending.
struct SplitCheck
{
    const PolyMesh& orig;
    double maxNO, maxSkew;
    int nF0 = 0, nI0 = 0, nC = 0;
    std::vector<int> s0, sf;            // first slot of every face of orig; face of orig of every slot
    std::vector<int> cS, cL;            // cell -> slots of the current round (ascending = ascending face order)
    std::vector<Vec3> fC, fS, cC;       // per slot: face centre / area vector; per cell: centre
    std::vector<double> flat, ang, skew; // per slot (ang: internal faces)
    std::vector<unsigned char> fB;      // per slot: bits of checkQuality (1/2 pyramid owner/neighbour, 4 tet, 8 non-ortho, 16 skew, 32 warp)
    std::vector<double> vol, openR, aspR; // per cell
    std::vector<char> negV, bad, warp, tet;
    std::vector<int> prevNew;           // nNew of the previous round
    SplitCheck(const PolyMesh& o, double no, double sk) : orig(o), maxNO(no), maxSkew(sk)
    {
        nF0 = int(orig.faces.size()), nI0 = orig.nInternal(), nC = orig.nCells;
    }
    static bool usable(const PolyMesh& o)
    {
        const int nI = o.nInternal();
        for (int f = 0; f < nI; ++f)
            if (o.owner[f] == o.neigh[f]) return false;
        return true;
    }
    void faceGeomSlot(const PolyMesh& m, int s, int g) { faceGeom(m.pts, m.faces[g], fC[s], fS[s], &flat[s]); }
    // cell geometry of c (cellGeomExact over the slots of the round)
    void cellGeomSlot(int c)
    {
        const int b = cS[c], e = cS[c + 1];
        const int* row = cL.data() + b;
        Vec3 x, ss;
        double sm = 0;
        for (int k = 0; k < e - b; ++k)
        {
            const int s = row[k];
            const double sg = orig.owner[sf[s]] == c ? 1.0 : -1.0;
            x = x + fC[s];
            ss = ss + sg * fS[s], sm += mag(fS[s]);
        }
        const Vec3 est = (1.0 / std::max(1, e - b)) * x;
        double v = 0;
        Vec3 cc;
        for (int k = 0; k < e - b; ++k)
        {
            const int s = row[k];
            const double pv = (orig.owner[sf[s]] == c ? 1.0 : -1.0) * dot(fS[s], fC[s] - est) / 3.0;
            v += pv;
            cc = cc + pv * (0.75 * fC[s] + 0.25 * est);
        }
        vol[c] = v;
        cC[c] = v > 0 ? (1.0 / v) * cc : est;
        negV[c] = !(v > 0);
        openR[c] = mag(ss) / std::max(sm, 1e-300);
        aspR[c] = v > 0 ? sm / 6.0 / std::pow(v, 2.0 / 3.0) : 0.0;
    }
    // the per-face checks of checkQuality for slot s (mesh face g)
    void faceEvalSlot(const PolyMesh& m, int s, int g)
    {
        const int f = sf[s];
        const bool in = f < nI0;
        const int o = orig.owner[f];
        const auto& fv = m.faces[g];
        const Vec3 C = fC[s], S = fS[s];
        unsigned char b = flat[s] < 0.5 ? 32 : 0;
        if (1.0 * dot(S, C - cC[o]) <= 0) b |= 1;
        if (in && -1.0 * dot(S, C - cC[orig.neigh[f]]) <= 0) b |= 2;
        const Vec3 ro = C - cC[o], rn = in ? cC[orig.neigh[f]] - C : Vec3{};
        bool badTet = false;
        for (size_t i = 0; i < fv.size() && !badTet; ++i)
        {
            const Vec3 nt = cross(m.pts[fv[i]] - C, m.pts[fv[(i + 1) % fv.size()]] - C);
            badTet = dot(nt, ro) <= 0 || (in && dot(nt, rn) <= 0);
        }
        if (!badTet) badTet = faceTetBest(m.pts, fv, cC[o], in ? &cC[orig.neigh[f]] : nullptr, mag(S) + 1e-300, 1e-300) <= 0;
        if (badTet) b |= 4;
        double t;
        if (in)
        {
            const int n = orig.neigh[f];
            Vec3 d = cC[n] - cC[o];
            double dS = dot(d, S);
            const double a = std::acos(std::max(-1.0, std::min(1.0, dS / (mag(d) * mag(S) + 1e-300)))) * 180.0 / M_PI;
            ang[s] = a;
            Vec3 sv = C - (cC[o] + (dot(C - cC[o], S) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
            Vec3 svHat = unit(sv);
            double fd = 0.2 * mag(d) + 1e-300;
            for (int v : fv) fd = std::max(fd, std::abs(dot(svHat, m.pts[v] - C)));
            t = mag(sv) / fd;
            if (a > maxNO) b |= 8;
        }
        else
        {
            Vec3 Cpf = C - cC[o], nrm = unit(S);
            Vec3 d = dot(nrm, Cpf) * nrm;
            Vec3 sv = Cpf - (dot(S, Cpf) / (dot(S, d) + 1e-300)) * d;
            Vec3 svHat = unit(sv);
            double fd = 0.4 * mag(d) + 1e-300;
            for (int v : fv) fd = std::max(fd, std::abs(dot(svHat, m.pts[v] - C)));
            t = mag(sv) / fd;
        }
        skew[s] = t;
        if (t > maxSkew) b |= 16;
        fB[s] = b;
    }
    void cellFlagsSlot(int c)
    {
        const int b0 = cS[c], e0 = cS[c + 1];
        char bd = negV[c], w = 0, tt = 0;
        for (int k = b0; k < e0; ++k)
        {
            const int s = cL[k];
            const unsigned char b = fB[s];
            w |= (b & 32) != 0;
            tt |= (b & 4) != 0;
            if ((b & (8 | 16)) || (b & (orig.owner[sf[s]] == c ? 1 : 2))) bd = 1;
        }
        bad[c] = bd, warp[c] = w, tet[c] = tt;
    }
    // cell -> slots of the round, ascending.  Round 1: the faces of the cell in orig, each expanded to its nNew faces;
    // later rounds: the slots of the previous round that are still faces (k < nNew[f]; a cut is only ever taken back)
    void buildRows(const std::vector<int>& nNew, bool first)
    {
        std::vector<int> oS, oL; // round 1: cell -> faces of orig (ascending); later: the previous rows
        if (first) cellFacesAscending(orig, oS, oL);
        else oS.swap(cS), oL.swap(cL);
        auto keep = [&](int x, auto&& add) { // the slots of entry x of the old rows
            if (first)
                for (int k = 0; k < nNew[x]; ++k) add(s0[x] + k);
            else if (x - s0[sf[x]] < nNew[sf[x]]) add(x);
        };
        cS.assign(size_t(nC) + 1, 0);
        const int nT = ompThreadsFor(nC, 20000);
        {
            ParScope ps(nC, 20000);
#pragma omp parallel for num_threads(nT) schedule(static)
            for (int c = 0; c < nC; ++c)
            {
                int k = 0;
                for (int i = oS[c]; i < oS[c + 1]; ++i) keep(oL[i], [&](int) { ++k; });
                cS[c + 1] = k;
            }
        }
        pmir::rowStartsPrefix(cS, nC); // v33.4: more than 2^31 - 1 cell -> slot entries: error, no wrap
        cL.resize(size_t(cS[nC]));
        ParScope ps(nC, 20000);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int c = 0; c < nC; ++c)
        {
            int at = cS[c];
            for (int i = oS[c]; i < oS[c + 1]; ++i) keep(oL[i], [&](int sl) { cL[at++] = sl; });
        }
    }
    // brings the values up to the cut mesh m of this round (round 0: everything)
    void update(const PolyMesh& m, const std::vector<int>& nNew, const std::vector<int>& firstNew, int round)
    {
        ScopedTimer timer_("planar split: quality of the cut mesh");
        if (round == 0 || s0.empty())
        {
            s0 = firstNew;
            const int S = int(m.faces.size());
            sf.resize(size_t(S));
            fC.resize(S), fS.resize(S), flat.assign(S, 1.0), ang.assign(S, 0.0), skew.assign(S, 0.0), fB.assign(S, 0);
            cC.resize(nC), vol.assign(nC, 0.0), openR.assign(nC, 0.0), aspR.assign(nC, 0.0);
            negV.assign(nC, 0), bad.assign(nC, 0), warp.assign(nC, 0), tet.assign(nC, 0);
            const int nT = ompThreadsFor(nF0), nTc = ompThreadsFor(nC);
            (void)nT, (void)nTc;
            {
                ParScope ps(nF0);
#pragma omp parallel for num_threads(nT) schedule(static)
                for (int f = 0; f < nF0; ++f)
                    for (int k = 0; k < nNew[f]; ++k) sf[s0[f] + k] = f;
            }
            buildRows(nNew, true);
            {
                ParScope ps(nF0);
#pragma omp parallel for num_threads(nT) schedule(static)
                for (int f = 0; f < nF0; ++f)
                    for (int k = 0; k < nNew[f]; ++k) faceGeomSlot(m, s0[f] + k, firstNew[f] + k);
            }
            {
                ParScope ps(nC);
#pragma omp parallel for num_threads(nTc) schedule(static)
                for (int c = 0; c < nC; ++c) cellGeomSlot(c);
            }
            {
                ParScope ps(nF0);
#pragma omp parallel for num_threads(nT) schedule(static)
                for (int f = 0; f < nF0; ++f)
                    for (int k = 0; k < nNew[f]; ++k) faceEvalSlot(m, s0[f] + k, firstNew[f] + k);
            }
            {
                ParScope ps(nC);
#pragma omp parallel for num_threads(nTc) schedule(static)
                for (int c = 0; c < nC; ++c) cellFlagsSlot(c);
            }
            prevNew = nNew;
            return;
        }
        // faces whose cut was taken back (the only change: a cut never changes, it is only undone)
        std::vector<int> back;
        {
            // blocks of faces, the lists in block order (ascending)
            const int nTb = ompThreadsFor(nF0, 20000);
            std::vector<std::vector<int>> part(std::max(1, nTb));
            std::vector<char> err(std::max(1, nTb), 0);
            {
                ParScope ps(nF0, 20000);
                forBlocks(nF0, nTb, [&](int t, long f0, long f1) {
                    std::vector<int> loc;
                    for (long f = f0; f < f1; ++f)
                        if (nNew[f] != prevNew[f])
                        {
                            if (nNew[f] != 1 || prevNew[f] < 2) err[t] = 1;
                            loc.push_back(int(f));
                        }
                    part[t].swap(loc);
                });
            }
            for (char e : err)
                if (e) throw std::logic_error("planar split: a cut changed between rounds");
            for (auto& v : part) back.insert(back.end(), v.begin(), v.end());
        }
        prevNew = nNew;
        if (back.empty()) return;
        buildRows(nNew, false);
        for (int f : back) faceGeomSlot(m, s0[f], firstNew[f]);
        // their cells (each once), the slots of these cells (each once: from its owner's row, or from its
        // neighbour's row when the owner is not one of the cells), the cells of these slots
        std::vector<char> markC(nC, 0);
        std::vector<int> cells, slots, flagC;
        for (int f : back)
            for (int c : {orig.owner[f], f < nI0 ? orig.neigh[f] : -1})
                if (c >= 0 && !markC[c]) markC[c] = 1, cells.push_back(c);
        for (int c : cells)
            for (int k = cS[c]; k < cS[c + 1]; ++k)
            {
                const int s = cL[k], f = sf[s];
                if (orig.owner[f] == c || !markC[orig.owner[f]]) slots.push_back(s);
            }
        for (int s : slots)
        {
            const int f = sf[s];
            for (int c : {orig.owner[f], f < nI0 ? orig.neigh[f] : -1})
                if (c >= 0 && markC[c] != 2) markC[c] = 2, flagC.push_back(c);
        }
        const int nCl = int(cells.size()), nSl = int(slots.size()), nFl = int(flagC.size());
        (void)nCl, (void)nSl, (void)nFl;
        {
            ParScope ps(nCl, 500);
#pragma omp parallel for num_threads(ompThreadsFor(nCl, 500)) schedule(static)
            for (int i = 0; i < nCl; ++i) cellGeomSlot(cells[i]);
        }
        {
            ParScope ps(nSl, 500);
#pragma omp parallel for num_threads(ompThreadsFor(nSl, 500)) schedule(static)
            for (int i = 0; i < nSl; ++i)
            {
                const int s = slots[i], f = sf[s];
                faceEvalSlot(m, s, firstNew[f] + (s - s0[f]));
            }
        }
        {
            ParScope ps(nFl, 1000);
#pragma omp parallel for num_threads(ompThreadsFor(nFl, 1000)) schedule(static)
            for (int i = 0; i < nFl; ++i) cellFlagsSlot(flagC[i]);
        }
    }
    // the Quality of checkQuality(m)
    Quality make(const PolyMesh& m, const std::vector<int>& nNew, const std::vector<int>& firstNew) const
    {
        ScopedTimer timer_("planar split: quality of the cut mesh");
        const int nF = int(m.faces.size()), nI = m.nInternal();
        Quality q;
        q.bad = bad, q.warp = warp, q.tet = tet;
        q.badFace.assign(nF, 0);
        struct Part
        {
            double flatMin = 1, vMin = 1e300, vMax = 0, openMax = 0, aspectMax = 0, nonOrthMax = 0, skewMax = 0;
            long nWarp = 0, negVol = 0, negPyr = 0, nFaceTet = 0, nNonOrtho = 0, nSkew = 0, orderErr = 0, nBad = 0;
        };
        const int nT = ompThreadsFor(nF0, 20000), nTc = ompThreadsFor(nC, 20000);
        std::vector<Part> part(std::max(nT, nTc));
        {
            ParScope ps(nF0, 20000);
            forBlocks(nF0, nT, [&](int t, long f0, long f1) {
                Part& P = part[t];
                for (long fl = f0; fl < f1; ++fl)
                {
                    const int f = int(fl);
                    for (int k = 0; k < nNew[f]; ++k)
                    {
                        const int s = s0[f] + k, g = firstNew[f] + k;
                        const unsigned char b = fB[s];
                        P.flatMin = std::min(P.flatMin, flat[s]);
                        P.nWarp += flat[s] < 0.5;
                        P.negPyr += (b & 1) + ((b >> 1) & 1);
                        P.nFaceTet += (b & 4) != 0;
                        if (f < nI0)
                        {
                            P.nonOrthMax = std::max(P.nonOrthMax, ang[s]);
                            P.nNonOrtho += (b & 8) != 0;
                            const int o = m.owner[g], n = m.neigh[g];
                            if (o >= n || (g > 0 && std::make_pair(m.owner[g - 1], m.neigh[g - 1]) > std::make_pair(o, n))) P.orderErr++;
                        }
                        P.skewMax = std::max(P.skewMax, skew[s]);
                        P.nSkew += (b & 16) != 0;
                        q.badFace[g] = (b & 3) ? 2 : (b & 8) ? 1 : (b & 16) ? 3 : 0;
                    }
                }
            });
        }
        {
            ParScope ps(nC, 20000);
            forBlocks(nC, nTc, [&](int t, long c0, long c1) {
                Part& P = part[t];
                for (long c = c0; c < c1; ++c)
                {
                    P.negVol += negV[c];
                    P.vMin = std::min(P.vMin, vol[c]);
                    P.vMax = std::max(P.vMax, vol[c]);
                    P.openMax = std::max(P.openMax, openR[c]);
                    if (vol[c] > 0) P.aspectMax = std::max(P.aspectMax, aspR[c]);
                    P.nBad += bad[c];
                }
            });
        }
        Part all;
        for (const Part& P : part)
        {
            all.flatMin = std::min(all.flatMin, P.flatMin), all.vMin = std::min(all.vMin, P.vMin), all.vMax = std::max(all.vMax, P.vMax);
            all.openMax = std::max(all.openMax, P.openMax), all.aspectMax = std::max(all.aspectMax, P.aspectMax);
            all.nonOrthMax = std::max(all.nonOrthMax, P.nonOrthMax), all.skewMax = std::max(all.skewMax, P.skewMax);
            all.nWarp += P.nWarp, all.negVol += P.negVol, all.negPyr += P.negPyr, all.nFaceTet += P.nFaceTet, all.nNonOrtho += P.nNonOrtho;
            all.nSkew += P.nSkew, all.orderErr += P.orderErr, all.nBad += P.nBad;
        }
        q.flatMin = all.flatMin, q.vMin = nC > 0 ? all.vMin : 1e300, q.vMax = all.vMax, q.openMax = all.openMax, q.aspectMax = all.aspectMax;
        q.nonOrthMax = all.nonOrthMax, q.skewMax = all.skewMax;
        q.nWarp = int(all.nWarp), q.negVol = int(all.negVol), q.negPyr = int(all.negPyr), q.nFaceTet = int(all.nFaceTet), q.nNonOrtho = int(all.nNonOrtho);
        q.nSkew = int(all.nSkew), q.orderErr = int(all.orderErr), q.nBadCells = int(all.nBad);
        for (int c = 0; c < nC; ++c) q.vTot += vol[c]; // floating-point sums: serial, in mesh order
        double sum = 0;
        for (int f = 0; f < nI0; ++f)
            for (int k = 0; k < nNew[f]; ++k) sum += ang[s0[f] + k];
        q.nonOrthAvg = sum / std::max(1, nI);
        return q;
    }
};
// PM_VERIFY: two Quality results equal in every field (bitwise for the doubles)
static bool sameQuality(const Quality& a, const Quality& b)
{
    auto eqd = [](double x, double y) { return std::memcmp(&x, &y, sizeof x) == 0; };
    return a.negVol == b.negVol && a.negPyr == b.negPyr && a.nNonOrtho == b.nNonOrtho && a.nSkew == b.nSkew && a.nBadCells == b.nBadCells &&
           a.orderErr == b.orderErr && eqd(a.nonOrthMax, b.nonOrthMax) && eqd(a.nonOrthAvg, b.nonOrthAvg) && eqd(a.skewMax, b.skewMax) &&
           eqd(a.openMax, b.openMax) && eqd(a.vTot, b.vTot) && eqd(a.vMin, b.vMin) && eqd(a.vMax, b.vMax) && eqd(a.flatMin, b.flatMin) &&
           eqd(a.aspectMax, b.aspectMax) && a.bad == b.bad && a.warp == b.warp && a.nWarp == b.nWarp && a.tet == b.tet && a.nFaceTet == b.nFaceTet &&
           a.badFace == b.badFace && a.faceArea.size() == b.faceArea.size() &&
           (a.faceArea.empty() || std::memcmp(a.faceArea.data(), b.faceArea.data(), a.faceArea.size() * sizeof(double)) == 0);
}

// Returns the number of faces that were cut.  pm is replaced by the mesh with the pieces; q by its quality.
// live (optional): the caller's incremental quality check of 'pm'; its cell centres, face flags and orthogonal
// quality are taken over and the tracker is released (the meshes built here have another topology).
static long planarSplit(PolyMesh& pm, const std::vector<PeriodicLink>& links, const Config& cfg, double tol, double minAreaFrac, bool keepLimits, double oqThr,
                        Quality& q, PlanarInfo& info, const std::vector<int>* cellLayer, const std::vector<int>* cellColumn,
                        std::unique_ptr<QualityTracker>* live = nullptr, std::vector<double>* Win = nullptr,
                        std::vector<double>* flIn = nullptr, std::vector<double>* anIn = nullptr, PlanarCount* after = nullptr, bool* afterSet = nullptr)
// flIn / anIn (optional, with Win): flatness ratio / fan-normal angle of every face as planarCount gives them; with
// them 'after' gets planarCount(result) (the counts, worst, flatness, angle; *afterSet = true) without measuring the
// faces that were not cut again (released here, like Win)
{
    ScopedTimer timer_("planar faces: splitting");
    ScopedTimer tPrep("planar split: preparation");
    // hit(i) for i in [0, n) in parallel blocks, then apply(i) serially in ascending order for the hits: the calls of a
    // serial loop 'if (hit(i)) apply(i)' when hit only reads data that apply does not change
    std::vector<std::vector<int>> hitPart;
    auto hitsAscending = [&](long n, long minPer, auto&& hit, auto&& apply) {
        const int nTh = ompThreadsFor(n, minPer);
        if (int(hitPart.size()) < nTh) hitPart.resize(nTh);
        {
            ParScope ps(n, minPer);
            forBlocks(n, nTh, [&](int t, long i0, long i1) {
                std::vector<int> h; // local (no shared vector header written in the loop), capacity reused
                h.swap(hitPart[t]), h.clear();
                for (long i = i0; i < i1; ++i)
                    if (hit(int(i))) h.push_back(int(i));
                hitPart[t].swap(h);
            });
        }
        for (int t = 0; t < nTh; ++t)
            for (int i : hitPart[t]) apply(i);
    };
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    std::vector<double> W;
    if (Win && Win->size() == pm.faces.size()) W.swap(*Win); // the warp of the mesh as it is (planarCount of the caller)
    else planarCount(pm, tol, W, nullptr, nullptr, false);
    // periodic partner of every face (after matchPeriodicFaces: face i of A <-> face i of B)
    std::vector<int> partner(nF, -1);
    std::vector<char> isB(nF, 0);
    for (auto& lk : links)
    {
        const Patch &A = pm.patches[lk.patchA], &B = pm.patches[lk.patchB];
        for (int i = 0; i < std::min(A.size, B.size); ++i)
            if (pm.faces[A.start + i].size() == pm.faces[B.start + i].size()) // otherwise not a pair (reported by the conformity check)
                partner[A.start + i] = B.start + i, partner[B.start + i] = A.start + i, isB[B.start + i] = 1;
    }
    std::vector<char> keepWhole; // faces of a wall interface read from the fluid region: recorded pieces already, never cut here
    if (!g_ifaceWall.empty())
        for (size_t p = 0; p < pm.patches.size(); ++p)
            if (ifaceWallPatch(int(p), 2))
            {
                keepWhole.resize(size_t(nF), 0);
                std::fill(keepWhole.begin() + pm.patches[p].start, keepWhole.begin() + pm.patches[p].start + pm.patches[p].size, 1);
            }
    auto whole = [&](int f) { return !keepWhole.empty() && keepWhole[size_t(f)]; };
    std::vector<int> todo; // faces to cut (of a periodic pair: the A side decides for both)
    hitsAscending(nF, 20000, [&](int f) {
        if (pm.faces[f].size() <= 3 || isB[f] || whole(f)) return false;
        return pln::needsWork(W[f], tol) || (partner[f] >= 0 && pln::needsWork(W[partner[f]], tol));
    }, [&](int f) { todo.push_back(f); });
    // per-face flatness / angle of the caller (planarCount of this mesh): the counts after the cuts are taken from them
    // for the faces that stay as they are (below), only the pieces are measured
    const bool countAfter = after && flIn && anIn && int(flIn->size()) == nF && int(anIn->size()) == nF && int(W.size()) == nF;
    std::vector<double> flF, anF;
    if (countAfter) flF.swap(*flIn), anF.swap(*anIn);
    auto releaseW = [&]() { std::vector<double>().swap(W), std::vector<double>().swap(flF), std::vector<double>().swap(anF); };
    // faces with a poor decomposition tet are candidates too (cfg.planarTetSplit): they need the tracker's flags
    if (todo.empty() && !(cfg.planarTetSplit && live && *live)) return 0;
    // 'pm' is the mesh being cut ('orig'); it is replaced at the very end.  Its points are lent to the mesh with the
    // pieces of every round (moved, not copied) and taken back for the next round; the faces that stay uncut are
    // copied into the flat face list of that mesh.
    const PolyMesh& orig = pm;
    // of the quality passed in only the counts and the cells with a poor decomposition tet are needed; q is replaced
    // at the end, its per-face arrays are released now (memory)
    const int q0BadCells = q.nBadCells;
    const std::vector<char> q0tet = std::move(q.tet);
    q = Quality();
    // cell centres for the piece quality: of the mesh as it is, then (repair rounds) of the cut mesh
    std::vector<Vec3> cC;
    std::vector<unsigned char> ffOrig; // flags of the uncut faces (decomposition tet)
    std::vector<double> oqCell; // a piece may not take a cell below the threshold
    // Point -> faces of 'orig' (CSR, ascending faces): the diagonal rule below.  Taken over from the tracker (its
    // lists of this mesh: the rows a counting pass over the faces gives) instead of two serial passes over every face
    // vertex; released after the cuts of the first round (the only user).
    std::vector<int64_t> dgS;
    std::vector<int> dgL;
    if (live && *live)
    {
        // the tracker's data of the mesh as it is now: the values a new tracker / orthogonalQuality(orig) would give
        QualityTracker& T = **live;
        T.sync();
        T.setLimits(cfg.maxNonOrtho, cfg.maxSkewness);
        oqCell = T.orthoCells();
        cC.swap(T.cC), ffOrig.swap(T.ff);
        dgS.swap(T.pfStart), dgL.swap(T.pfList);
        live->reset();
    }
    else
    {
        {
            QualityTracker T(orig, cfg.maxNonOrtho, cfg.maxSkewness);
            cC.swap(T.cC), ffOrig.swap(T.ff);
            dgS.swap(T.pfStart), dgL.swap(T.pfList);
        }
        oqCell = orthogonalQuality(orig).cell;
    }
    // Decomposition-tet cuts (v28, cfg.planarTetSplit): a face with a poor decomposition tet (OpenFOAM "face tets":
    // a fan triangle about the face centre sees a cell centre from the wrong side, or no vertex gives a fan that
    // both cells see properly) is cut, when possible, so that every piece is good: one diagonal (two pieces) or a
    // fan of triangles from one vertex, all under the same limits as the warp cuts (and the diagonal rule below).
    // Typical faces: warped caps of thin layer cells and boundary faces, warp below the tolerance.
    std::vector<char> tetTarget(nF, 0);
    if (cfg.planarTetSplit)
    {
        const size_t n0 = todo.size();
        hitsAscending(nF, 20000, [&](int f) { return (ffOrig[f] & QualityTracker::FTET) && orig.faces[f].size() > 3 && partner[f] < 0 && !isB[f] && !whole(f); },
                      [&](int f) {
                          tetTarget[f] = 1, info.tetTargets++;
                          if (!std::binary_search(todo.begin(), todo.begin() + long(n0), f)) todo.push_back(f);
                      });
        std::sort(todo.begin(), todo.end());
    }
    if (todo.empty())
    {
        releaseW();
        q = checkQuality(orig, cfg.maxNonOrtho, cfg.maxSkewness);
        return 0;
    }
    // Counts after the cuts (R3): only the faces of 'todo' and their periodic partners can be cut.  Every other face
    // stays as it is (same vertices, same points), so its share of planarCount(result) is that of the caller's
    // values, taken now; the values of the candidates are kept (they may stay uncut), the pieces are measured in the
    // bookkeeping.  (A face outside the candidates is never above the tolerance: a non-B face above it is in todo, a
    // B face above it makes its A face a todo face.)
    PlanarCount cntRest;
    std::vector<std::array<double, 3>> candVal; // W, flatness, angle of todo[t] (2t) and of its partner (2t + 1)
    if (countAfter)
    {
        std::vector<char> isCand(nF, 0);
        const int nTd = int(todo.size());
        candVal.resize(2 * size_t(nTd));
        for (int t = 0; t < nTd; ++t)
        {
            const int f = todo[t], g = partner[f];
            isCand[f] = 1, candVal[2 * t] = {W[f], flF[f], anF[f]};
            if (g >= 0) isCand[g] = 1, candVal[2 * t + 1] = {W[g], flF[g], anF[g]};
        }
        const int nTb = ompThreadsFor(nF, 20000);
        std::vector<PlanarCount> part(std::max(1, nTb));
        {
            ParScope ps(nF, 20000);
            forBlocks(nF, nTb, [&](int b, long f0, long f1) {
                PlanarCount c;
                for (long f = f0; f < f1; ++f)
                    if (!isCand[f]) planarCountAdd(c, W[f], flF[f], anF[f], tol);
                part[b] = c;
            });
        }
        for (const PlanarCount& P : part) planarCountMerge(cntRest, P);
    }
    releaseW();
    const int nT = int(todo.size());
    std::vector<std::vector<pln::Piece>> chosen(nT);
    std::vector<pln::CutStats> cst(nT);
    std::vector<char> noCut(nT, 0); // repair rounds: faces whose pieces ended beyond a limit with the true cell centres stay uncut
    // Diagonal rule (v28): a diagonal (a, b) of face f is not cut when a and b are both vertices of another face h.
    // In a valid mesh f and h then share a chain a .. b of at least three vertices (two faces of the same cell that
    // meet along two or more edges, the middle vertex belonging to these two faces only), and the cut leaves a piece
    // whose vertices all lie on h - OpenFOAM checkMesh -allTopology: "duplicate (not baffle) faces" and "faces with
    // non-consecutive shared points" (the rest of f shares a and b, not consecutive, with h).  Measured on the
    // swirler: 31 such pieces (r ~ 22 mm, the outer radius of the swirler, and r ~ 7 - 11 mm), all from PLANAR.
    // Point -> faces of 'orig': dgS / dgL above (every row; only the rows of the vertices of the faces that may be
    // cut are read).
    auto diagShared = [&](int f, int a, int b) { // another face than f has both a and b
        for (int64_t i = dgS[a]; i < dgS[a + 1]; ++i)
        {
            const int h = dgL[i];
            if (h == f) continue;
            for (int v : orig.faces[h])
                if (v == b) return true;
        }
        return false;
    };
    static const bool allowSharedDiag = std::getenv("PM_PLANAR_ALLOW_SHARED_DIAG") != nullptr; // regression test of the face-face check
    auto cosv = [](const Vec3& a, const Vec3& b) { return dot(a, b) / (mag(a) * mag(b) + 1e-300); };
    // penalty of one piece of face f (global vertex list g): >= 1 breaks a limit
    auto pieceScore = [&](int f, const std::vector<int>& g, double margin, bool strictTet = false, double minWeight = 0.05) {
        const int o = orig.owner[f], n = f < nI ? orig.neigh[f] : -1;
        Vec3 C, S;
        faceGeom(orig.pts, g, C, S);
        if (!(mag(S) > 0)) return 10.0;
        if (dot(S, C - cC[o]) <= 0 || (n >= 0 && dot(S, C - cC[n]) >= 0)) return 5.0; // wrongly oriented pyramid
        double r, oqp = cosv(S, C - cC[o]);
        if (n >= 0)
        {
            const Vec3 d = cC[n] - cC[o];
            const double dS = dot(d, S);
            const double ang = std::acos(std::max(-1.0, std::min(1.0, dS / (mag(d) * mag(S) + 1e-300)))) * 180.0 / M_PI;
            const Vec3 sv = C - (cC[o] + (dot(C - cC[o], S) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
            const Vec3 svHat = unit(sv);
            double fd = 0.2 * mag(d) + 1e-300;
            for (int v : g) fd = std::max(fd, std::abs(dot(svHat, orig.pts[v] - C)));
            r = std::max(ang / cfg.maxNonOrtho, mag(sv) / fd / cfg.maxSkewness);
            oqp = std::min({oqp, cosv(S, d), cosv(-1.0 * S, C - cC[n])});
        }
        else
        {
            const Vec3 Cpf = C - cC[o], nrm = unit(S);
            const Vec3 d = dot(nrm, Cpf) * nrm;
            const Vec3 sv = Cpf - (dot(S, Cpf) / (dot(S, d) + 1e-300)) * d;
            const Vec3 svHat = unit(sv);
            double fd = 0.4 * mag(d) + 1e-300;
            for (int v : g) fd = std::max(fd, std::abs(dot(svHat, orig.pts[v] - C)));
            r = mag(sv) / fd / cfg.maxSkewness;
        }
        r /= margin;
        if (r < 1)
        {
            // orthogonal quality: a piece may not take a cell below the threshold (unless the cell is already lower)
            const double oqo = cosv(S, C - cC[o]);
            if (oqo < oqThr && oqo < oqCell[o]) return 2.0;
            if (n >= 0 && oqp < oqThr && oqp < std::min(oqCell[o], oqCell[n])) return 2.0;
            // decomposition tets (fan about the piece centre x cell centres), unless the face has a poor one already
            if (strictTet || !(ffOrig[f] & QualityTracker::FTET))
            {
                const Vec3 ro = C - cC[o], rn = n >= 0 ? cC[n] - C : Vec3{};
                bool badTet = false;
                for (size_t i = 0; i < g.size() && !badTet; ++i)
                {
                    const Vec3 nt = cross(orig.pts[g[i]] - C, orig.pts[g[(i + 1) % g.size()]] - C);
                    badTet = dot(nt, ro) <= 0 || (n >= 0 && dot(nt, rn) <= 0);
                }
                if (!badTet) badTet = faceTetBest(orig.pts, g, cC[o], n >= 0 ? &cC[n] : nullptr, mag(S) + 1e-300, 1e-300) <= 0;
                if (badTet) return 3.0;
            }
            // interpolation weight of an internal piece (share of the centre distance on the smaller side)
            if (n >= 0)
            {
                const double wo = std::abs(dot(S, C - cC[o])), wn = std::abs(dot(S, cC[n] - C));
                if (std::min(wo, wn) < minWeight * (wo + wn)) return 4.0;
            }
            // below the limits: the cut with the better orthogonal quality of its pieces is preferred (tie-break only)
            r = std::max(r, std::min(0.999, 0.999 * (1 - oqp)));
        }
        return r;
    };
    // Decomposition-tet cut of face f (tetTarget): the pieces of 'warpCut' if they are all good (strict decomposition
    // tet check, no limit broken), otherwise the best of: one diagonal (two pieces), a fan of triangles from one
    // vertex - every piece of positive area along the face normal, below the limits (score < 1, strict tets), no
    // diagonal between two vertices of another face, its largest warp not above that of the face.  Fewer pieces
    // first, then the lower largest score, then the first in vertex order.  None: 'warpCut' unchanged.
    auto tetCut = [&](int f, const std::vector<pln::V>& a, const std::vector<pln::Piece>& warpCut, double margin) {
        const auto& fv = orig.faces[f];
        const int n = int(fv.size());
        std::vector<int> g1;
        // interpolation weight: the rule of the warp cuts (0.05), or 90 % of the face's own weight where that is lower
        double minW = 0.05;
        if (f < nI)
        {
            Vec3 C, S;
            faceGeom(orig.pts, fv, C, S);
            const double wo = std::abs(dot(S, C - cC[orig.owner[f]])), wn = std::abs(dot(S, cC[orig.neigh[f]] - C));
            minW = std::min(0.05, 0.9 * std::min(wo, wn) / (wo + wn + 1e-300));
        }
        auto edgeOf = [&](int i, int j) { return (i + 1) % n == j || (j + 1) % n == i; };
        auto pieceOk = [&](const pln::Piece& pc, double& sc) {
            for (size_t k = 0; k < pc.size(); ++k)
            {
                const int i = pc[k], j = pc[(k + 1) % pc.size()];
                if (!edgeOf(i, j) && !allowSharedDiag && diagShared(f, fv[i], fv[j])) return false;
            }
            g1.clear();
            for (int i : pc) g1.push_back(fv[i]);
            const double s = pieceScore(f, g1, margin, true, minW);
            sc = std::max(sc, s);
            return s < 1;
        };
        const pln::Measure whole = pln::measure(a.data(), nullptr, n);
        auto positive = [&](const pln::Piece& pc) {
            pln::V S;
            for (size_t i = 1; i + 1 < pc.size(); ++i) S = S + 0.5 * cross(a[pc[i]] - a[pc[0]], a[pc[i + 1]] - a[pc[0]]);
            return whole.area > 0 && dot(S, whole.nrm) > 1e-6 * whole.area;
        };
        // a piece may not be warped beyond the tolerance (or the face, if that is warped more)
        auto warpOk = [&](const pln::Piece& pc) { return pc.size() <= 3 || !(pln::measure(a.data(), pc.data(), int(pc.size())).W > std::max(whole.W, tol)); };

        auto allOk = [&](const std::vector<pln::Piece>& ps, double& sc) {
            sc = 0;
            for (const auto& pc : ps)
                if (!positive(pc) || !warpOk(pc) || !pieceOk(pc, sc)) return false;
            return true;
        };
        double sc = 0;
        if (warpCut.size() > 1 && allOk(warpCut, sc)) return warpCut;
        std::vector<pln::Piece> best, cand;
        double bestSc = 1e300;
        // one diagonal
        for (int i = 0; i < n; ++i)
            for (int j = i + 2; j < n; ++j)
            {
                if (i == 0 && j == n - 1) continue;
                cand.assign(2, pln::Piece());
                for (int k = i; k <= j; ++k) cand[0].push_back(k);
                for (int k = j; k != i; k = (k + 1) % n) cand[1].push_back(k);
                cand[1].push_back(i);
                if (allOk(cand, sc) && sc < bestSc) bestSc = sc, best = cand;
            }
        if (best.empty() && n > 4)
            for (int i = 0; i < n; ++i) // vertex fan
            {
                cand.clear();
                for (int k = 1; k + 1 < n; ++k) cand.push_back({i, (i + k) % n, (i + k + 1) % n});
                if (allOk(cand, sc) && sc < bestSc) bestSc = sc, best = cand;
            }
        if (best.empty() && std::getenv("PM_FFDIAG"))
        {
            // reasons of the single-diagonal candidates (diagnostics)
            int cnt[8] = {0, 0, 0, 0, 0, 0, 0, 0};
            for (int i = 0; i < n; ++i)
                for (int j = i + 2; j < n; ++j)
                {
                    if (i == 0 && j == n - 1) continue;
                    cand.assign(2, pln::Piece());
                    for (int k = i; k <= j; ++k) cand[0].push_back(k);
                    for (int k = j; k != i; k = (k + 1) % n) cand[1].push_back(k);
                    cand[1].push_back(i);
                    int r = 0;
                    for (auto& pc : cand)
                    {
                        if (!positive(pc)) { r = std::max(r, 7); continue; }
                        if (!warpOk(pc)) { r = std::max(r, 6); continue; }
                        bool sh = false;
                        for (size_t k = 0; k < pc.size(); ++k)
                            if (!edgeOf(pc[k], pc[(k + 1) % pc.size()]) && diagShared(f, fv[pc[k]], fv[pc[(k + 1) % pc.size()]])) sh = true;
                        if (sh) { r = std::max(r, 5); continue; }
                        g1.clear();
                        for (int i2 : pc) g1.push_back(fv[i2]);
                        const double s2 = pieceScore(f, g1, margin, true, minW);
                        r = std::max(r, s2 >= 1 ? std::min(4, int(s2)) : 0); // 4: weight, or (5, 10) pyramid / degenerate
                    }
                    cnt[r]++;
                }
#pragma omp critical
            std::printf("    [FFDIAG] tetCut yuz %d n=%d tur=%d: aday sebepleri ok=%d sinir1=%d orto2=%d tet3=%d agirlik4=%d paylasilan5=%d carpik6=%d alan7=%d\n", f, n,
                        planarKind(orig, f, cellLayer, cellColumn), cnt[0], cnt[1], cnt[2], cnt[3], cnt[4], cnt[5], cnt[6], cnt[7]);
        }
        return best.empty() ? warpCut : best; // every piece keeps the orientation of the face
    };
    // quality of the cut meshes: incremental from round to round (checkQuality when the layout does not allow it)
    std::unique_ptr<SplitCheck> sc;
    if (SplitCheck::usable(orig)) sc.reset(new SplitCheck(orig, cfg.maxNonOrtho, cfg.maxSkewness));
    tPrep.done();
    PolyMesh best;
    Quality qBest;
    for (int round = 0; round < 8; ++round) // (the bookkeeping below knows the last round: 7)
    {
        // like the optimiser's polish: the pieces stay below the margin-scaled limits
        const double margin = cfg.optimizeMargin > 0 && cfg.optimizeMargin < 1 ? cfg.optimizeMargin : 1.0;
        if (round > 0) best = PolyMesh(), qBest = Quality(); // the mesh of the previous round is not needed any more (memory)
        ScopedTimer tCut("planar split: cuts");
        {
            ParScope ps(nT, 200);
#pragma omp parallel num_threads(ompThreadsFor(nT, 200))
        {
            std::vector<pln::V> a, b;
            std::vector<int> g1;
#pragma omp for schedule(dynamic, 64)
            for (int t = 0; t < nT; ++t)
            {
                const int f = todo[t];
                const auto& fv = orig.faces[f];
                const int n = int(fv.size());
                if (noCut[t])
                {
                    chosen[t].clear(), cst[t] = pln::CutStats(), cst[t].limitBroken = 1;
                    continue;
                }
                if (round > 0) continue; // the inputs of the cut are those of round 1: the same cut (kept)
                a.resize(n);
                for (int i = 0; i < n; ++i) a[i] = {orig.pts[fv[i]].x, orig.pts[fv[i]].y, orig.pts[fv[i]].z};
                const int g = partner[f];
                if (g >= 0)
                {
                    // partner coordinates in the vertex numbering of f: vertex k of A <-> vertex (n - k) % n of B
                    const auto& gv = orig.faces[g];
                    b.resize(n);
                    for (int k = 0; k < n; ++k) b[k] = {orig.pts[gv[(n - k) % n]].x, orig.pts[gv[(n - k) % n]].y, orig.pts[gv[(n - k) % n]].z};
                }
                pln::CutRules rules;
                rules.tol = tol, rules.minAreaFrac = minAreaFrac, rules.keepLimits = keepLimits;
                auto one = [&](const pln::Piece& pc) {
                    // the diagonal that closes the piece: its first and last vertex
                    if (!allowSharedDiag && (diagShared(f, fv[pc.front()], fv[pc.back()]) ||
                                             (g >= 0 && diagShared(g, orig.faces[g][(n - pc.front()) % n], orig.faces[g][(n - pc.back()) % n]))))
                        return 10.0;
                    g1.clear();
                    for (int i : pc) g1.push_back(fv[i]);
                    double s = pieceScore(f, g1, margin);
                    if (g >= 0)
                    {
                        const auto& gv = orig.faces[g];
                        g1.clear();
                        g1.push_back(gv[(n - pc[0]) % n]);
                        for (size_t i = pc.size() - 1; i >= 1; --i) g1.push_back(gv[(n - pc[i]) % n]);
                        s = std::max(s, pieceScore(g, g1, margin));
                    }
                    return s;
                };
                chosen[t] = pln::cutPolygon(a.data(), g >= 0 ? b.data() : nullptr, n, rules,
                                            [&](const pln::Piece& s1, const pln::Piece& s2) { return std::max(one(s1), one(s2)); }, &cst[t]);
                if (tetTarget[f]) chosen[t] = tetCut(f, a, chosen[t], margin);
            }
        }
        }
        tCut.done();
        if (round == 0) std::vector<int64_t>().swap(dgS), std::vector<int>().swap(dgL); // (memory: the cuts of later rounds are kept)
        // the mesh with the pieces in place of the faces
        ScopedTimer tMesh("planar split: mesh with the pieces");
        std::vector<int> slot(nF, -1);
        for (int t = 0; t < nT; ++t) slot[todo[t]] = t;
        PolyMesh m;
        m.nCells = orig.nCells, m.patches = orig.patches;
        std::vector<int> nNew(nF, 1), firstNew(nF, 0);
        auto cutOf = [&](int f, bool& mirror) { // index into 'chosen' of the cut that replaces face f (-1: kept)
            int t = slot[f];
            mirror = t < 0 && isB[f] && slot[partner[f]] >= 0;
            if (mirror) t = slot[partner[f]];
            return t < 0 || chosen[t].size() <= 1 ? -1 : t;
        };
        {
            // In face order: the face itself (copied: 'orig' keeps its faces for the next round) or its pieces.  The
            // number of new faces / vertices of every face first, their offsets (exclusive sums in blocks), then
            // every face writes its own entries (in parallel; the same lists as appending face by face).
            std::vector<int64_t> nodeStart(size_t(nF), 0); // 64-bit face offsets (v33.3)
            const int nTb = ompThreadsFor(nF, 20000);
            std::vector<int64_t> blkF(nTb + 1, 0), blkN(nTb + 1, 0);
            {
            ParScope ps(nF, 20000);
            forBlocks(nF, nTb, [&](int b, long f0, long f1) {
                int64_t sf = 0, sn = 0;
                for (long fl_ = f0; fl_ < f1; ++fl_)
                {
                    const int f = int(fl_);
                    bool mirror;
                    const int t = cutOf(f, mirror);
                    int nn = 0;
                    if (t < 0) nNew[f] = 1, nn = orig.faces.faceSize(f);
                    else
                    {
                        nNew[f] = int(chosen[t].size());
                        for (const pln::Piece& pc : chosen[t]) nn += int(pc.size());
                    }
                    firstNew[f] = int(sf), nodeStart[f] = sn; // offsets inside the block for now
                    sf += nNew[f], sn += nn;
                }
                blkF[b + 1] = sf, blkN[b + 1] = sn;
            });
            }
            for (int b = 0; b < nTb; ++b) blkF[b + 1] += blkF[b], blkN[b + 1] += blkN[b];
            const int64_t nTot = blkF[nTb], nNodes = blkN[nTb];
            int64_t nTotI = 0;
            {
            ParScope ps(nF, 20000);
            forBlocks(nF, nTb, [&](int b, long f0, long f1) {
                for (long fl_ = f0; fl_ < f1; ++fl_) firstNew[fl_] += int(blkF[b]), nodeStart[fl_] += blkN[b];
            });
            }
            nTotI = nI > 0 ? int64_t(firstNew[nI - 1]) + nNew[nI - 1] : 0;
            std::vector<int64_t> fStart(static_cast<size_t>(nTot) + 1);
            std::vector<int> fNodes(static_cast<size_t>(nNodes));
            fStart[size_t(nTot)] = nNodes;
            m.owner.resize(size_t(nTot)), m.neigh.resize(size_t(nTotI));
            {
                ParScope ps(nF, 20000);
#pragma omp parallel num_threads(nTb)
            {
#pragma omp for schedule(static)
                for (int f = 0; f < nF; ++f)
                {
                    bool mirror;
                    const int t = cutOf(f, mirror);
                    const auto& fv = orig.faces[f];
                    int g = firstNew[f];
                    int64_t at = nodeStart[f];
                    if (t < 0)
                    {
                        fStart[g] = at;
                        std::copy(fv.begin(), fv.end(), fNodes.begin() + at);
                        m.owner[g] = orig.owner[f];
                        if (f < nI) m.neigh[g] = orig.neigh[f];
                        continue;
                    }
                    const std::vector<pln::Piece> pcs = mirror ? pln::mirrorPieces(chosen[t], int(fv.size())) : chosen[t];
                    for (const pln::Piece& pc : pcs)
                    {
                        fStart[g] = at;
                        for (size_t i = 0; i < pc.size(); ++i) fNodes[at + i] = fv[pc[i]];
                        at += int64_t(pc.size());
                        m.owner[g] = orig.owner[f];
                        if (f < nI) m.neigh[g] = orig.neigh[f];
                        ++g;
                    }
                }
            }
            }
            m.faces.give(fStart, fNodes);
        }
        {
            int startF = int(m.neigh.size());
            for (size_t p = 0; p < m.patches.size(); ++p)
            {
                const int b = orig.patches[p].start, n = orig.patches[p].size;
                long sz = 0; // integer sum: any grouping
                ParScope ps(n, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(n, 50000)) schedule(static) reduction(+ : sz)
                for (int f = b; f < b + n; ++f) sz += nNew[f];
                m.patches[p].start = startF, m.patches[p].size = int(sz), startF += int(sz);
            }
        }
        m.pts = std::move(pm.pts); // lent as well (the cuts of this round are made)
        tMesh.done();
        // every repair round only removes cuts that proved harmful: the latest round is the one kept
        if (sc)
        {
            sc->update(m, nNew, firstNew, round);
            qBest = sc->make(m, nNew, firstNew);
            if (std::getenv("PM_VERIFY"))
            {
                if (!sameQuality(qBest, checkQuality(m, cfg.maxNonOrtho, cfg.maxSkewness)))
                    throw std::runtime_error("internal error: planar split incremental quality differs from checkQuality()");
                std::printf("    PM_VERIFY planar split round %d: incremental quality equal to checkQuality()\n", round + 1);
            }
        }
        else qBest = checkQuality(m, cfg.maxNonOrtho, cfg.maxSkewness);
        ScopedTimer tChk("planar split: checks of the cut mesh");
        const Quality& qm = qBest;
        if (std::getenv("PM_DIAG"))
            std::printf("    PM_DIAG planar split round %d: cells beyond the limits %d (before the split %d), invalid %d\n", round + 1, qm.nBadCells,
                        q0BadCells, qm.negVol + qm.negPyr);
        best = std::move(m);
        // repair round: the cut faces whose pieces are beyond a limit or belong to a cell that is, in the cut mesh
        // (true cell centres), are left uncut; the others are decided again with the same centres as before
        const PolyMesh& cm = best;
        // Orthogonal quality of the cut mesh, only where cellBad() reads it: the cells next to a piece (keepLimits; A).
        // Definition and operations of orthogonalQuality(cm) for these cells: the face centres / area vectors and the
        // cell centres of the incremental check (faceGeom / the checkQuality centres, which orthogonalQuality also
        // uses), every cell of A over its faces in ascending order with the minima taken in the order of the face
        // loop of orthogonalQuality - the same values, without the per-face arrays of the whole mesh (memory).
        // Without the incremental check (a face with one cell on both sides): orthogonalQuality(cm) itself.
        std::vector<double> oqNew;
        if (keepLimits)
        {
            const int nC = cm.nCells;
            std::vector<char> inA(nC, 0); // cells next to a piece
            if (!sc) oqNew = orthogonalQuality(cm).cell;
            else
            {
                oqNew.assign(nC, 1.0);
                const SplitCheck& K = *sc;
                ParScope ps(nC, 5000);
#pragma omp parallel for num_threads(ompThreadsFor(nC, 5000)) schedule(static)
                for (int c = 0; c < nC; ++c)
                {
                    bool a = false;
                    for (int k = K.cS[c]; k < K.cS[c + 1] && !a; ++k) a = nNew[K.sf[K.cL[k]]] > 1;
                    if (!a) continue;
                    inA[c] = 1;
                    double r = 1.0;
                    for (int k = K.cS[c]; k < K.cS[c + 1]; ++k)
                    {
                        const int s = K.cL[k], f = K.sf[s], o = orig.owner[f];
                        const Vec3 &C = K.fC[s], &S = K.fS[s];
                        if (o == c)
                        {
                            r = std::min(r, cosv(S, C - K.cC[o]));
                            if (f < nI) r = std::min(r, cosv(S, K.cC[orig.neigh[f]] - K.cC[o]));
                        }
                        else
                            r = std::min({r, cosv(S, K.cC[c] - K.cC[o]), cosv(-1.0 * S, C - K.cC[c])});
                    }
                    oqNew[c] = r;
                }
            }
            if (sc && std::getenv("PM_VERIFY")) // self-check: the values of the full computation
            {
                const std::vector<double> full = orthogonalQuality(cm).cell;
                long nA = 0;
                for (int c = 0; c < nC; ++c)
                    if (inA[c])
                    {
                        nA++;
                        if (std::memcmp(&full[c], &oqNew[c], sizeof(double)) != 0)
                            throw std::runtime_error("internal error: planar split orthogonal quality differs from orthogonalQuality()");
                    }
                std::printf("    PM_VERIFY planar split: orthogonal quality of %ld cells next to a piece equal to orthogonalQuality()\n", nA);
            }
        }
        // planarStrict: only the cuts that made a cell invalid are taken back
        std::vector<char> inval(cm.nCells, 0);
        hitsAscending(long(cm.faces.size()), 20000, [&](int g) { return qm.badFace[g] == 2; },
                      [&](int g) { inval[cm.owner[g]] = 1, inval[g < cm.nInternal() ? cm.neigh[g] : cm.owner[g]] = 1; });
        const bool tetKnown = q0tet.size() == qm.tet.size();
        auto cellBad = [&](int c) {
            if (!keepLimits) return inval[c] != 0;
            return qm.bad[c] || (oqNew[c] < oqThr && oqNew[c] < oqCell[c] - 1e-9) || (tetKnown && qm.tet[c] && !q0tet[c]);
        };
        long nUndo = 0;
        hitsAscending(nF, 20000,
                      [&](int f) {
                          if (nNew[f] <= 1) return false;
                          bool bad = false;
                          for (int g = firstNew[f]; g < firstNew[f] + nNew[f] && !bad; ++g)
                              bad = (keepLimits ? qm.badFace[g] != 0 : qm.badFace[g] == 2) || cellBad(cm.owner[g]) ||
                                    (g < cm.nInternal() && cellBad(cm.neigh[g]));
                          return bad;
                      },
                      [&](int f) {
                          const int t = slot[f] >= 0 ? slot[f] : slot[partner[f]];
                          if (!noCut[t]) noCut[t] = 1, nUndo++;
                      });
        {
            // P0 (2026-11-21): cutting two boundary polygons that share a chain of three vertices (the wall folds back
            // on itself around the middle vertex, e.g. at a thin wedge) along the same diagonal gives two identical
            // triangles with opposite orientation and different owners: a zero-thickness baffle inside the fluid
            // (each such pair also leaves one edge on four boundary faces).  Measured on the swirler: 14 - 19 pairs.
            // Any piece whose vertex set equals that of another face of the cut mesh keeps its face uncut.
            // PM_PLANAR_ALLOW_DUP=1: the guard is off (regression test of the final boundary topology check)
            static const bool allowDup = std::getenv("PM_PLANAR_ALLOW_DUP") != nullptr;
            if (!allowDup)
            {
            // Only groups of equal vertex sets that contain a piece count.  The keys of the pieces are collected, then
            // every other face whose smallest vertex is the smallest vertex of a piece is looked up among them; the
            // groups found are exactly the groups of the full sorted key list that contain a piece, with the same
            // members in the same (key, face) order, so the pairs below are the same.
            using Key = std::array<int, 4>;
            auto keyOf = [&](int g) {
                const auto& fv = cm.faces[g];
                Key k{-1, -1, -1, -1};
                for (size_t i = 0; i < fv.size(); ++i) k[i] = fv[i];
                std::sort(k.begin(), k.begin() + fv.size());
                return k;
            };
            struct Entry
            {
                Key k;
                int g, f; // face of the cut mesh, the cut face it is a piece of (-1: not a piece)
                bool operator<(const Entry& o) const { return k != o.k ? k < o.k : g < o.g; }
            };
            std::vector<Entry> keys;
            std::vector<char> pieceMin(cm.pts.size(), 0), isPiece(cm.faces.size(), 0);
            {
                // the cut faces in blocks (every piece written by its own face; the keys in block order = face order)
                const int nTb = ompThreadsFor(nF, 20000);
                std::vector<std::vector<Entry>> kp(std::max(1, nTb));
                {
                    ParScope ps(nF, 20000);
                    forBlocks(nF, nTb, [&](int b, long f0, long f1) {
                        std::vector<Entry> loc;
                        for (long fl_ = f0; fl_ < f1; ++fl_)
                        {
                            const int f = int(fl_);
                            if (nNew[f] <= 1) continue;
                            for (int g = firstNew[f]; g < firstNew[f] + nNew[f]; ++g)
                            {
                                isPiece[g] = 1;
                                if (cm.faces[g].size() <= 4) loc.push_back({keyOf(g), g, f});
                            }
                        }
                        kp[b].swap(loc);
                    });
                }
                for (auto& v : kp) keys.insert(keys.end(), v.begin(), v.end());
                for (const Entry& e : keys) pieceMin[e.k[0]] = 1;
            }
            std::vector<Key> pieceKeys(keys.size());
            for (size_t i = 0; i < keys.size(); ++i) pieceKeys[i] = keys[i].k;
            std::sort(pieceKeys.begin(), pieceKeys.end());
            hitsAscending(long(cm.faces.size()), 20000,
                          [&](int g) {
                              const auto& fv = cm.faces[g];
                              if (isPiece[g] || fv.size() > 4 || !pieceMin[*std::min_element(fv.begin(), fv.end())]) return false;
                              return std::binary_search(pieceKeys.begin(), pieceKeys.end(), keyOf(g));
                          },
                          [&](int g) { keys.push_back({keyOf(g), g, -1}); });
            std::sort(keys.begin(), keys.end());
            long nDup = 0;
            for (size_t i = 1; i < keys.size(); ++i)
                if (keys[i].k == keys[i - 1].k)
                    for (const Entry* e : {&keys[i], &keys[i - 1]})
                    {
                        const int f = e->f;
                        if (f < 0) continue;
                        const int t = slot[f] >= 0 ? slot[f] : slot[partner[f]];
                        nDup++;
                        if (!noCut[t]) noCut[t] = 1, nUndo++;
                    }
            if (nDup) std::printf("    [PLANAR] cift_yuz: tur %d, ayni dugum kumesine sahip parca %ld -> kesimleri geri alindi\n", round + 1, nDup);
            }
        }
        tChk.done();
        // bookkeeping of the kept round: only the last round counts (every round would overwrite all of it)
        if (!nUndo || round == 7)
        {
            ScopedTimer tBook("planar split: bookkeeping");
            // bookkeeping of the kept round: blocks of faces in parallel, integer counts / maxima added and the
            // lists concatenated in block order (the serial loops' results)
            info.splitFaces = info.addedFaces = info.triangulated = info.pieces = info.maxPieces = info.splitPeriodicPairs = 0;
            info.cuts = info.deeperCuts = info.relaxedArea = info.unresolved = info.keptForLimits = 0;
            for (int k = 0; k < 5; ++k) info.kindSplit[k] = info.kindAdded[k] = 0;
            for (int t = 0; t < nT; ++t)
                info.cuts += cst[t].cuts, info.deeperCuts += cst[t].deeper, info.relaxedArea += cst[t].relaxedArea, info.unresolved += cst[t].unresolved, info.keptForLimits += cst[t].limitBroken;
            info.qualityOver = 0;
            for (int k = 0; k < 5; ++k) info.kindLeft[k] = 0;
            info.tetCut = 0;
            info.pieceKey.clear(), info.pieceGroup.clear();
            // t of every candidate face (todo[t] or its partner), for the kept values (countAfter)
            auto candOf = [&](int f, int& t) {
                t = slot[f];
                if (t >= 0) return 0;
                if (isB[f] && slot[partner[f]] >= 0) { t = slot[partner[f]]; return 1; }
                return -1;
            };
            struct Book
            {
                long split = 0, added = 0, tri = 0, pieces = 0, maxP = 0, perPairs = 0, tetCut = 0, qOver = 0;
                long kindSplit[5] = {0, 0, 0, 0, 0}, kindAdded[5] = {0, 0, 0, 0, 0}, kindLeft[5] = {0, 0, 0, 0, 0};
                PlanarCount cnt;
                std::vector<std::vector<int>> keys;
                std::vector<int> grp;
            };
            const int nTb = ompThreadsFor(nF, 5000);
            std::vector<Book> part(std::max(1, nTb));
            {
                ParScope ps(nF, 5000);
                forBlocks(nF, nTb, [&](int b, long f0, long f1) {
                    std::vector<pln::V> buf;
                    Book B;
                    for (long fl_ = f0; fl_ < f1; ++fl_)
                    {
                        const int f = int(fl_);
                        const int k = planarKind(orig, f, cellLayer, cellColumn);
                        for (int g = firstNew[f]; g < firstNew[f] + nNew[f]; ++g) B.qOver += qm.badFace[g] != 0;
                        if (nNew[f] <= 1)
                        {
                            // the face as it was: its warp of the caller's planarCount (R3; not measured again).  A face
                            // that cannot be cut is within the tolerance (see cntRest above).
                            int t;
                            const int side = countAfter ? candOf(f, t) : -1;
                            bool left = false;
                            if (side >= 0)
                            {
                                const auto& v = candVal[2 * size_t(t) + size_t(side)];
                                left = best.faces[firstNew[f]].size() > 3 && pln::needsWork(v[0], tol);
                                planarCountAdd(B.cnt, v[0], v[1], v[2], tol);
                            }
                            else if (!countAfter)
                                left = best.faces[firstNew[f]].size() > 3 && pln::needsWork(planarFaceMeasure(best, firstNew[f], buf).W, tol);
                            B.kindLeft[k] += left;
                            continue;
                        }
                        B.split++, B.added += nNew[f] - 1, B.pieces += nNew[f], B.kindSplit[k]++, B.kindAdded[k] += nNew[f] - 1;
                        B.maxP = std::max<long>(B.maxP, nNew[f]);
                        B.tri += nNew[f] == int(orig.faces[f].size()) - 2;
                        B.perPairs += isB[f];
                        B.tetCut += tetTarget[f] != 0;
                        bool left = false;
                        for (int g = firstNew[f]; g < firstNew[f] + nNew[f]; ++g)
                        {
                            // pieces: measured (planarCount's operations: triangles 0 / 1 / 0, the others in full)
                            double w = 0, fl = 1, an = 0;
                            if (best.faces[g].size() > 3)
                            {
                                const pln::Measure m = planarFaceMeasure(best, g, buf, countAfter);
                                w = m.W, fl = m.flat, an = m.angleDeg;
                                left = left || pln::needsWork(w, tol);
                            }
                            if (countAfter) planarCountAdd(B.cnt, w, fl, an, tol);
                            std::vector<int> key = best.faces[g];
                            std::sort(key.begin(), key.end());
                            B.keys.push_back(std::move(key)), B.grp.push_back(f);
                        }
                        B.kindLeft[k] += left;
                    }
                    part[b] = std::move(B);
                });
            }
            PlanarCount cntAfter = cntRest;
            for (Book& B : part)
            {
                info.splitFaces += B.split, info.addedFaces += B.added, info.pieces += B.pieces, info.triangulated += B.tri;
                info.maxPieces = std::max(info.maxPieces, B.maxP), info.splitPeriodicPairs += B.perPairs, info.tetCut += B.tetCut;
                info.qualityOver += B.qOver;
                for (int k = 0; k < 5; ++k) info.kindSplit[k] += B.kindSplit[k], info.kindAdded[k] += B.kindAdded[k], info.kindLeft[k] += B.kindLeft[k];
                planarCountMerge(cntAfter, B.cnt);
                for (auto& key : B.keys) info.pieceKey.push_back(std::move(key));
                info.pieceGroup.insert(info.pieceGroup.end(), B.grp.begin(), B.grp.end());
            }
            info.splitRounds = round + 1;
            if (countAfter) *after = cntAfter, *afterSet = true;
        }
        if (!nUndo) break;
        if (round < 7)
        {
            // the next round cuts 'orig' again: its points are taken back from the cut mesh (its faces were copied)
            pm.pts = std::move(best.pts);
        }
    }
    pm = std::move(best);
    q = std::move(qBest);
    return info.splitFaces;
}

// ------------------------------------------------------------------------------------------------------- stage
// PM_PLANAR_DUMP=<file> (diagnostics only, no effect on the mesh): the input of planarFaces (mesh, preserved points,
// layer index / column per cell) is written to <file> so that the stage can be measured alone
// (tools/planar_bench.cpp).  Periodic links are not written (the dump is refused for meshes with periodic pairs).
static void planarDump(const char* file, const PolyMesh& pm, const std::vector<PeriodicLink>& links, const std::vector<char>& fixedPts,
                       const std::vector<int>* cellLayer, const std::vector<int>* cellColumn)
{
    if (!links.empty()) { std::printf("    PM_PLANAR_DUMP: periodic links are not supported, nothing written\n"); return; }
    if (pm.faces.nodeCount() > size_t(0x7fffffff)) { std::printf("    PM_PLANAR_DUMP: more than 2^31 face vertices, nothing written\n"); return; }
    std::FILE* f = std::fopen(file, "wb");
    if (!f) return;
    auto wi = [&](int64_t v) { std::fwrite(&v, sizeof v, 1, f); };
    auto wv = [&](const auto& v) { wi(int64_t(v.size())); if (!v.empty()) std::fwrite(v.data(), sizeof(v[0]), v.size(), f); };
    auto ws = [&](const std::string& s) { wi(int64_t(s.size())); std::fwrite(s.data(), 1, s.size(), f); };
    wi(0x504c414e44554d50LL); // "PLANDUMP"
    // face starts as 32-bit ints (the dump format of tools/planar_bench.cpp; refused beyond 2^31 face vertices)
    const std::vector<int> st32(pm.faces.starts().begin(), pm.faces.starts().end());
    wv(pm.pts), wv(st32), wv(pm.faces.nodes()), wv(pm.owner), wv(pm.neigh), wi(pm.nCells);
    wi(int64_t(pm.patches.size()));
    for (const Patch& p : pm.patches) ws(p.name), ws(p.type), wi(p.start), wi(p.size), wi(p.partner), wi(p.link), wi(p.isMaster);
    wv(fixedPts);
    wv(cellLayer ? *cellLayer : std::vector<int>()), wv(cellColumn ? *cellColumn : std::vector<int>());
    std::fclose(f);
    std::printf("    PM_PLANAR_DUMP: PLANAR input written to %s\n", file);
}

// fixedPts: points of the layer structure (never moved).  cellLayer / cellColumn: per cell, for the statistics only.
static void planarFaces(PolyMesh& pm, const std::vector<PeriodicLink>& links, const Config& cfg, double tol, int sweeps, bool split, double minAreaFrac,
                        bool keepLimits,
                        const std::vector<char>& fixedPts, const std::vector<int>* cellLayer, const std::vector<int>* cellColumn, Quality& q,
                        PlanarInfo& info, std::unique_ptr<QualityTracker>* live = nullptr) // live: the caller's tracker of pm (may be empty)
{
    using clk = std::chrono::steady_clock;
    if (const char* dump = std::getenv("PM_PLANAR_DUMP")) planarDump(dump, pm, links, fixedPts, cellLayer, cellColumn);
    info.ran = true, info.tol = tol;
    const double oqThr = cfg.orthoPolish > 0 ? cfg.orthoPolish : 0.1;
    std::vector<double> W;
    const PlanarCount c0 = planarCount(pm, tol, W, cellLayer, cellColumn);
    info.faces0 = long(pm.faces.size()), info.above0 = c0.above, info.worst0 = c0.worst, info.flat0 = c0.flat, info.angle0 = c0.angle;
    info.flatBelow08_0 = c0.flatBelow08;
    for (int k = 0; k < 5; ++k) info.kindFaces[k] = c0.kindFaces[k], info.kindAbove0[k] = c0.kindAbove[k], info.kindWorst0[k] = c0.kindWorst[k];
    auto t0 = clk::now();
    // W: handed to the point motion as its starting warp (the same numbers), not measured again
    // one tracker for the point motion and the cuts (the caller's, or made here and handed on)
    if (live && !*live && sweeps > 0 && c0.above > 0) live->reset(new QualityTracker(pm, cfg.maxNonOrtho, cfg.maxSkewness));
    if (sweeps > 0 && c0.above > 0) planarMove(pm, cfg, fixedPts, tol, sweeps, oqThr, q, info, live ? live->get() : nullptr, &W);
    std::vector<double>().swap(W); // (memory)
    info.secMove = std::chrono::duration<double>(clk::now() - t0).count();
    std::vector<double> fl1, an1; // per-face flatness / angle of c1: handed to the cuts (counts after them, R3)
    const PlanarCount c1 = planarCount(pm, tol, W, cellLayer, cellColumn, true, split ? &fl1 : nullptr, split ? &an1 : nullptr);
    info.flatMove = c1.flat, info.flatBelow08Move = c1.flatBelow08;
    info.aboveMove = c1.above, info.worstMove = c1.worst, info.byMotion = c0.above - c1.above;
    for (int k = 0; k < 5; ++k) info.kindAboveMove[k] = c1.kindAbove[k];
    // W: the warp of the mesh the cuts start from, handed to planarSplit (not measured again)
    t0 = clk::now();
    // counts of the result: without cuts the mesh is the one c1 measured (c1's whole-mesh counts are planarCount's
    // without the layer split); with cuts planarSplit gives them from c1's values and the measured pieces (R3)
    PlanarCount c2 = c1;
    bool c2Set = false;
    if (split && c1.above > 0)
        planarSplit(pm, links, cfg, tol, minAreaFrac, keepLimits, oqThr, q, info, cellLayer, cellColumn, live, &W, &fl1, &an1, &c2, &c2Set);
    std::vector<double>().swap(W), std::vector<double>().swap(fl1), std::vector<double>().swap(an1); // (memory)
    if (live) live->reset(); // the topology may have changed
    info.secSplit = std::chrono::duration<double>(clk::now() - t0).count();
    if (split && c1.above > 0 && !c2Set) c2 = planarCount(pm, tol, W); // (cuts made without the caller's values: measured)
    if (std::getenv("PM_VERIFY"))
    {
        const PlanarCount cv = planarCount(pm, tol, W);
        auto eqd = [](double x, double y) { return std::memcmp(&x, &y, sizeof x) == 0; };
        if (cv.above != c2.above || cv.flatBelow08 != c2.flatBelow08 || !eqd(cv.worst, c2.worst) || !eqd(cv.flat, c2.flat) || !eqd(cv.angle, c2.angle))
            throw std::runtime_error("internal error: planar counts after the cuts differ from planarCount()");
        std::vector<double>().swap(W);
    }
    info.faces1 = long(pm.faces.size()), info.above1 = c2.above, info.worst1 = c2.worst, info.flat1 = c2.flat, info.angle1 = c2.angle;
    info.flatBelow08_1 = c2.flatBelow08;
}

// Runs (first face, number of faces) of the pieces of every cut face in the final face order (after the cell
// renumbering: the pieces of a face stay together because they have the same owner / neighbour and the sort is
// stable).  Written next to the mesh so that tools which read prism columns from the face topology can treat the
// pieces of a face as one face again (tools/bl_olcum.py).
static std::vector<std::pair<int, int>> planarPieceRuns(const PolyMesh& pm, const PlanarInfo& info)
{
    std::vector<std::pair<int, int>> runs;
    const size_t nK = info.pieceKey.size();
    if (nK == 0) return runs;
    // group of every face: its sorted vertex list looked up among the keys of the pieces.  The keys are hashed and
    // sorted by (hash, index) in parallel (no ordered map of vectors: serial and one heap block per entry); among
    // equal keys the last one counts (what the map assignment in key order gave).  The faces are independent, so
    // they are looked up in parallel.
    auto hashKey = [](const int* a, size_t n) {
        uint64_t h = 1469598103934665603ULL ^ uint64_t(n);
        for (size_t i = 0; i < n; ++i) h = (h ^ uint64_t(uint32_t(a[i]))) * 1099511628211ULL, h ^= h >> 29;
        return h;
    };
    std::vector<std::pair<uint64_t, int>> hs(nK);
    {
        ParScope ps(long(nK), 20000);
#pragma omp parallel for num_threads(ompThreadsFor(long(nK), 20000)) schedule(static)
        for (long i = 0; i < long(nK); ++i) hs[size_t(i)] = {hashKey(info.pieceKey[size_t(i)].data(), info.pieceKey[size_t(i)].size()), int(i)};
    }
    {
        ParScope ps(long(nK), 50000);
        parallelSort(hs); // unique pairs
    }
    const int nF = int(pm.faces.size());
    std::vector<int> gOf(size_t(nF), -1);
    const int nT = ompThreadsFor(nF, 20000);
    (void)nT;
    {
    ParScope ps(nF, 20000);
#pragma omp parallel num_threads(nT)
    {
        std::vector<int> key;
#pragma omp for schedule(static)
        for (int f = 0; f < nF; ++f)
        {
            const FaceView fv = pm.faces[f];
            key.assign(fv.begin(), fv.end());
            std::sort(key.begin(), key.end());
            const uint64_t h = hashKey(key.data(), key.size());
            auto it = std::lower_bound(hs.begin(), hs.end(), std::pair<uint64_t, int>(h, -1));
            int found = -1;
            for (; it != hs.end() && it->first == h; ++it)
                if (info.pieceKey[size_t(it->second)] == key) found = it->second; // ascending index: the last equal key wins
            if (found >= 0) gOf[size_t(f)] = info.pieceGroup[size_t(found)];
        }
    }
    }
    int prev = -1;
    for (int f = 0; f < nF; ++f)
    {
        const int g = gOf[size_t(f)];
        if (g >= 0 && g == prev) runs.back().second++;
        else if (g >= 0) runs.push_back({f, 1});
        prev = g;
    }
    return runs;
}
static void planarWritePieces(const std::string& file, const PolyMesh& pm, const PlanarInfo& info)
{
    const std::vector<std::pair<int, int>> runs = planarPieceRuns(pm, info);
    std::FILE* f = std::fopen(file.c_str(), "wb");
    if (!f) return;
    std::fprintf(f, "{\"sema\": \"polyMesher.duzlem_parcalar/1\", \"aciklama\": \"kesilen her yuzun parcalari: [ilk yuz indeksi (0 tabanli, yazilan "
                    "dosyalardaki sira), parca sayisi]\", \"tolerans\": %.17g, \"yuz\": %zu, \"kesilen_yuz\": %zu,\n \"gruplar\": [", info.tol,
                 pm.faces.size(), runs.size());
    for (size_t i = 0; i < runs.size(); ++i) std::fprintf(f, "%s%s[%d, %d]", i ? "," : "", i % 16 == 0 ? "\n  " : " ", runs[i].first, runs[i].second);
    std::fprintf(f, "\n ]}\n");
    errno = 0;
    const bool bad = std::ferror(f) != 0;
    if (std::fclose(f) != 0 || bad) // disk full and the like: reported as a write failure (see FastOut)
        throw std::runtime_error("write error: cannot write " + file + ": " + (errno ? std::strerror(errno) : "unknown reason (disk full?)"));
}

static void planarReport(const PlanarInfo& p)
{
    std::printf("    face warp W = d / D_h (d: half range of the vertex distances from the mean plane, D_h = 4 A / P), tolerance %g: %ld of %ld "
                "faces above it (worst W %.4f, flatness ratio min %.4f, largest fan-normal angle %.1f deg)\n", p.tol, p.above0, p.faces0, p.worst0,
                p.flat0, p.angle0);
    std::printf("    by kind (faces / above the tolerance / after the point motion / cut / faces added / original faces left above):");
    const char* kn[5] = {"core", "core-layer interface", "layer cap", "layer side", "boundary"};
    for (int k = 0; k < 5; ++k)
        if (p.kindFaces[k]) std::printf("  %s %ld / %ld / %ld / %ld / %ld / %ld;", kn[k], p.kindFaces[k], p.kindAbove0[k], p.kindAboveMove[k], p.kindSplit[k], p.kindAdded[k], p.kindLeft[k]);
    std::printf("\n");
    std::printf("    point motion: %ld sweeps, %ld interior points moved (largest move %.3g), faces above the tolerance %ld -> %ld (worst W %.4f, "
                "flatness ratio min %.4f, below 0.8: %ld)   %.2fs\n", p.sweeps, p.movedPts, p.maxMove, p.above0, p.aboveMove, p.worstMove, p.flatMove,
                p.flatBelow08Move, p.secMove);
    std::printf("    preserved points (never moved): %ld on the boundary, %ld of the layer structure, %ld in cells on periodic patches; moved among "
                "them: %ld\n", p.fixedBoundary, p.fixedLayer, p.fixedPeriodic, p.fixedMoved);
    std::printf("    corrections put back: %ld node moves (%ld nodes frozen after three attempts); reasons - warp not below the old neighbourhood "
                "maximum: %ld nodes; cells: invalid %ld, non-orthogonality %ld, skewness %ld, decomposition tet %ld, strongly warped face %ld, "
                "orthogonal quality %ld, volume shrink %ld, soft non-orthogonality %ld\n", p.putBack, p.frozenPts, p.reason[0], p.reason[1], p.reason[2], p.reason[3], p.reason[4], p.reason[5],
                p.reason[6], p.reason[8], p.reason[9]);
    std::printf("    cuts along diagonals between existing vertices: %ld faces -> %ld pieces (+%ld faces; %ld cuts, %ld of them second or later "
                "cuts of a piece; at most %ld pieces per face; %ld faces ended as triangles only; %ld periodic pairs cut identically)   %.2fs\n",
                p.splitFaces, p.pieces, p.addedFaces, p.cuts, p.deeperCuts, p.maxPieces, p.triangulated, p.splitPeriodicPairs, p.secSplit);
    std::printf("    cut safety: %ld cuts needed the relaxed area rule (no balanced cut kept every piece above the minimum share); left above "
                "the tolerance: %ld pieces without a diagonal that gives two pieces of positive area, %ld faces / pieces whose cuts would break "
                "a quality limit or make a cell invalid; faces beyond a quality limit after the cuts: %ld (%ld selection rounds)\n", p.relaxedArea,
                p.unresolved, p.keptForLimits, p.qualityOver, p.splitRounds);
    std::printf("    result: %ld faces, %ld above the tolerance, worst W %.3g, flatness ratio min %.6f (faces below 0.8: %ld -> %ld), largest "
                "fan-normal angle %.2f deg\n", p.faces1, p.above1, p.worst1, p.flat1, p.flatBelow08_0, p.flatBelow08_1, p.angle1);
    if (p.tetTargets)
        std::printf("    [PLANAR] ayrisim_teti_kesimi: hedef_yuz=%ld kesilen=%ld (planarTetSplit: kotu ayrisim tetli yuzler, her parcasi iyi olacak bicimde)\n",
                    p.tetTargets, p.tetCut);
    std::printf("[PLANAR] yuz=%ld tolerans=%g olcut=W_d_bolu_Dh ustu_once=%ld tasinan_nokta=%ld tasima_sonrasi_ustu=%ld bolunen_yuz=%ld eklenen_yuz=%ld "
                "ucgenlenen_yuz=%ld ustu_sonra=%ld en_kotu=%.6g en_kotu_once=%.6g min_flatness_once=%.6g min_flatness=%.6g geri_alinan=%ld "
                "kesilemeyen_alan=%ld kesilmeyen_kalite=%ld kalite_siniri_asan=%ld\n",
                p.faces1, p.tol, p.above0, p.movedPts, p.aboveMove, p.splitFaces, p.addedFaces, p.triangulated, p.above1, p.worst1, p.worst0, p.flat0,
                p.flat1, p.putBack, p.unresolved, p.keptForLimits, p.qualityOver);
}

// line of the final report
static void planarSummary(const PlanarInfo& p)
{
    std::printf("  face warp W = d / D_h (tolerance %g): faces above it %ld -> %ld (worst %.4f -> %.3g); %ld points moved, %ld faces cut, %ld faces "
                "added; flatness ratio min %.4f -> %.6f\n", p.tol, p.above0, p.above1, p.worst0, p.worst1, p.movedPts, p.splitFaces, p.addedFaces,
                p.flat0, p.flat1);
}

static std::string planarJson(const PlanarInfo& p)
{
    char b[4096];
    auto g = [](double v) { return std::isfinite(v) ? v : 1e30; };
    int n = std::snprintf(b, sizeof b,
                  "{\"olcut\": \"W = d / D_h\", \"tolerans\": %.17g, \"yuz_once\": %ld, \"yuz\": %ld, \"ustu_once\": %ld, \"tasima_sonrasi_ustu\": %ld, "
                  "\"ustu_sonra\": %ld, \"tasinan_nokta\": %ld, \"en_buyuk_tasima\": %.9g, \"tarama\": %ld, \"geri_alinan\": %ld, \"dondurulan_nokta\": %ld, "
                  "\"geri_alma_nedenleri\": {\"egrilik_kurali\": %ld, \"gecersiz\": %ld, \"non_ortho\": %ld, \"skewness\": %ld, \"ayrisma_tet\": %ld, "
                  "\"cok_bukuk_yuz\": %ld, \"orthogonal_quality\": %ld}, \"korunan_nokta\": {\"sinir\": %ld, \"katman\": %ld, \"periyodik\": %ld, "
                  "\"tasinan\": %ld}, \"bolunen_yuz\": %ld, \"eklenen_yuz\": %ld, \"parca\": %ld, \"kesim\": %ld, \"ikinci_kesim\": %ld, "
                  "\"ucgenlenen_yuz\": %ld, \"en_cok_parca\": %ld, \"periyodik_cift\": %ld, \"gevsek_alan_kurali\": %ld, \"kesilemeyen_alan\": %ld, \"kesilmeyen_kalite\": %ld, "
                  "\"kalite_siniri_asan\": %ld, \"en_kotu_once\": %.9g, \"en_kotu\": %.9g, \"min_flatness_once\": %.9g, \"min_flatness\": %.9g, "
                  "\"flatness_0.8_alti_once\": %ld, \"flatness_0.8_alti\": %ld, \"sure_tasima_s\": %.3f, \"sure_bolme_s\": %.3f, \"tur\": {",
                  p.tol, p.faces0, p.faces1, p.above0, p.aboveMove, p.above1, p.movedPts, p.maxMove, p.sweeps, p.putBack, p.frozenPts, p.reason[0],
                  p.reason[1], p.reason[2], p.reason[3], p.reason[4], p.reason[5], p.reason[6], p.fixedBoundary, p.fixedLayer, p.fixedPeriodic,
                  p.fixedMoved, p.splitFaces, p.addedFaces, p.pieces, p.cuts, p.deeperCuts, p.triangulated, p.maxPieces, p.splitPeriodicPairs,
                  p.relaxedArea, p.unresolved, p.keptForLimits, p.qualityOver, g(p.worst0), g(p.worst1), p.flat0, p.flat1, p.flatBelow08_0, p.flatBelow08_1, p.secMove,
                  p.secSplit);
    std::string s(b, size_t(std::min<int>(n, int(sizeof b) - 1)));
    for (int k = 0; k < 5; ++k)
    {
        std::snprintf(b, sizeof b, "%s\"%s\": {\"yuz\": %ld, \"ustu_once\": %ld, \"tasima_sonrasi_ustu\": %ld, \"bolunen\": %ld, \"eklenen\": %ld, \"ustu_kalan\": %ld}", k ? ", " : "",
                      kPlanarKind[k], p.kindFaces[k], p.kindAbove0[k], p.kindAboveMove[k], p.kindSplit[k], p.kindAdded[k], p.kindLeft[k]);
        s += b;
    }
    return s + "}}";
}

#endif
