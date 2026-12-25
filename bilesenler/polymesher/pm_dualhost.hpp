// pm_dualhost.hpp - part of polyMesher.cpp (included once, after pm_blhost.hpp): glue between the rules of
// pm_dual.hpp and the mesh types of polyMesher.cpp.  Report lines of this module start with [TETD], [DUAL],
// [FACEGEOM], [TOPO] or [SMOOTH]; no existing log line is changed.  See docs/tet_poly_donusum.md.
#ifndef PM_DUALHOST_HPP
#define PM_DUALHOST_HPP

static pmd::V3 toP(const Vec3& v) { return {v.x, v.y, v.z}; }
static Vec3 fromP(const pmd::V3& v) { return {v.x, v.y, v.z}; }

// ---------------------------------------------------------------------------------- tet distortion report [TETD]
// Size and shape distortion of the tets (SMALLER IS BETTER), next to the existing [TETQ] line.  They are tet
// measures used by the dual-centre selection; they are not the polyhedral orthogonal-quality limit.
static void dualTetReport(const TetMesh& tm, const pmd::Settings& s)
{
    double sMax = -1e300, sSum = 0, hMax = -1e300, hSum = 0;
    long n98 = 0, n99 = 0, nNeg = 0, nDeg = 0, nTrig = 0;
    // per tet in parallel (blocks of 2^20 tets); maxima and counts are reduced in any order, the two sums are read serially
    // in tet order from per-tet slots (the same sequence as a serial loop: the same numbers for any thread count)
    const int64_t nTet = int64_t(tm.tets.size()), blk = int64_t(1) << 20;
    std::vector<double> bS(size_t(std::min(nTet, blk))), bH(bS.size());
    for (int64_t b0 = 0; b0 < nTet; b0 += blk)
    {
        const int64_t nb = std::min(blk, nTet - b0);
        const int nT = ompThreadsFor(long(nb), 5000);
        double mS = sMax, mH = hMax;
        int64_t c98 = 0, c99 = 0, cNeg = 0, cDeg = 0, cTrig = 0;
        ParScope ps(long(nb), 5000);
#pragma omp parallel for num_threads(nT) schedule(static) reduction(max : mS, mH) reduction(+ : c98, c99, cNeg, cDeg, cTrig)
        for (int64_t j = 0; j < nb; ++j)
        {
            const auto& t = tm.tets[size_t(b0 + j)];
            const pmd::V3 p0 = toP(tm.pts[t[0]]), p1 = toP(tm.pts[t[1]]), p2 = toP(tm.pts[t[2]]), p3 = toP(tm.pts[t[3]]);
            int br = 0;
            const double ss = pmd::tetSizeDistortion(p0, p1, p2, p3, &br), sh = pmd::tetShapeDistortion(p0, p1, p2, p3);
            bS[size_t(j)] = ss, bH[size_t(j)] = sh;
            mS = std::max(mS, ss), mH = std::max(mH, sh);
            c98 += ss > s.sizeTriangle, c99 += ss > s.sizeCentroid, cNeg += br == 1, cDeg += br == 2;
            cTrig += pmd::tetDegenerate(pmd::tetBase(p0, p1, p2, p3), s.degenerate);
        }
        sMax = mS, hMax = mH;
        n98 += long(c98), n99 += long(c99), nNeg += long(cNeg), nDeg += long(cDeg), nTrig += long(cTrig);
        for (int64_t j = 0; j < nb; ++j) sSum += bS[size_t(j)], hSum += bH[size_t(j)];
    }
    const double n = double(std::max<size_t>(1, tm.tets.size()));
    std::printf("[TETD] metric=S_size_1_eksi_V_bolu_Videal yon=low max=%.6g ort=%.6g esik1=%g ustu=%ld esik2=%g ustu=%ld negatif_oran=%ld sifir_D=%ld\n",
                tm.tets.empty() ? 0.0 : sMax, sSum / n, s.sizeTriangle, n98, s.sizeCentroid, n99, nNeg, nDeg);
    std::printf("[TETD] metric=S_shape_1_eksi_6kok2V_bolu_m6_ussu_1.5 yon=low max=%.6g ort=%.6g dejenere_tetik_D2<=k_m3=%ld k=%.10e\n",
                tm.tets.empty() ? 0.0 : hMax, hSum / n, nTrig, s.degenerate);
}

// -------------------------------------------------------------------------------------------- PolyMesh <-> Work
// copyFaces = false: the caller lends the face list instead (see DualFaceLoan)
// (fill form: the working copy may already hold lent adjacency / geometry, see dualSmoothNodes)
static void dualWorkFill(pmd::Work& W, const PolyMesh& pm, bool signedCentre, bool copyFaces = true)
{
    W.signedCentre = signedCentre;
    const long nP = long(pm.pts.size()), nI = pm.nInternal();
    W.pts.resize(nP);
#pragma omp parallel for num_threads(ompThreadsFor(nP, 50000)) schedule(static)
    for (long i = 0; i < nP; ++i) W.pts[i] = toP(pm.pts[i]);
    if (copyFaces) W.faces.copyFrom(pm.faces.starts(), pm.faces.nodes());
    W.c0 = pm.owner;
    W.c1.assign(pm.faces.size(), -1);
    std::copy(pm.neigh.begin(), pm.neigh.begin() + nI, W.c1.begin());
    W.patch = facePatchIds(pm);
    W.nCells = pm.nCells;
    W.threads = ompThreads();
}
static pmd::Work dualWork(const PolyMesh& pm, bool signedCentre, bool copyFaces = true)
{
    pmd::Work W;
    dualWorkFill(W, pm, signedCentre, copyFaces);
    return W;
}
// The smoothing steps change positions only: instead of a copy, the face list of the mesh is lent to the working
// mesh (swapped in) and handed back when the loan ends (also when an exception passes).  Nothing may read
// pm.faces while the loan lasts.
struct DualFaceLoan
{
    PolyMesh& pm;
    pmd::Work& W;
    DualFaceLoan(PolyMesh& m, pmd::Work& w) : pm(m), W(w)
    {
        std::vector<int64_t> st;
        std::vector<int> nd;
        pm.faces.take(st, nd);
        W.faces.adopt(st, nd); // the flat arrays move over (no copy)
    }
    ~DualFaceLoan()
    {
        std::vector<int64_t> st;
        std::vector<int> nd;
        W.faces.surrender(st, nd); // positions only changed: the same arrays come back
        pm.faces.give(st, nd);
    }
    DualFaceLoan(const DualFaceLoan&) = delete;
    DualFaceLoan& operator=(const DualFaceLoan&) = delete;
};
// protection classes of the points: 1 boundary, 2 boundary point on a feature (two patches, or boundary faces whose
// normals differ by more than featureAngle), 3 point of the boundary-layer structure
// patchOf (optional): facePatchIds(pm), when the caller has it
static void dualProtection(const PolyMesh& pm, double featureAngleDeg, const std::vector<char>* blPts, std::vector<char>& prot,
                           const std::vector<int>* patchOf = nullptr)
{
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    prot.assign(pm.pts.size(), 0);
    std::vector<int> firstPatch(pm.pts.size(), -1);
    std::vector<Vec3> firstN(pm.pts.size());
    const std::vector<int> own = patchOf ? std::vector<int>() : facePatchIds(pm);
    const std::vector<int>& fp = patchOf ? *patchOf : own;
    const double cosF = std::cos(featureAngleDeg * M_PI / 180.0);
    for (int f = nI; f < nF; ++f)
    {
        Vec3 C, S;
        faceGeom(pm.pts, pm.faces[f], C, S);
        const Vec3 n = unit(S);
        for (int v : pm.faces[f])
        {
            if (!prot[v]) prot[v] = 1, firstPatch[v] = fp[f], firstN[v] = n;
            else if (firstPatch[v] != fp[f] || dot(firstN[v], n) < cosF) prot[v] = 2;
        }
    }
    if (blPts)
        for (size_t v = 0; v < prot.size() && v < blPts->size(); ++v)
            if ((*blPts)[v]) prot[v] = 3;
    if (!g_ifaceWall.empty()) // fluid-solid walls: the wall polygons of the two regions must stay the same
        for (int f = nI; f < nF; ++f)
            if (ifaceWallPatch(fp[f]))
                for (int v : pm.faces[f]) prot[v] = 3;
}
// prism marks and cap faces of the boundary-layer cells of a joined mesh (BL-first), top-cap flag per face
static void dualPrisms(const PolyMesh& pm, const BlJoin& J, pmd::Work& W, std::vector<char>* topCap = nullptr)
{
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    W.prism.assign(pm.nCells, 0);
    W.caps.assign(pm.nCells, std::array<int, 2>{-1, -1});
    if (topCap) topCap->assign(nF, 0);
    for (int c = 0; c < pm.nCells; ++c) W.prism[c] = J.cellLayer[c] > 0;
    const std::vector<int> own = W.patch.size() == size_t(nF) ? std::vector<int>() : facePatchIds(pm); // W.patch: facePatchIds(pm) (dualWork)
    const std::vector<int>& fp = W.patch.size() == size_t(nF) ? W.patch : own;
    for (int f = 0; f < nF; ++f)
    {
        const int o = pm.owner[f], n = f < nI ? pm.neigh[f] : -1;
        if (n < 0)
        {
            if (W.prism[o] && J.cellLayer[o] == 1 && fp[f] == J.stacks[J.cellColumn[o]].patch) W.caps[o][0] = f;
            continue;
        }
        if (!W.prism[o] && !W.prism[n]) continue;
        if (W.prism[o] != W.prism[n])
        {
            W.caps[W.prism[o] ? o : n][1] = f;
            if (topCap) (*topCap)[f] = 1;
        }
        else if (J.cellColumn[o] == J.cellColumn[n])
        {
            const int lo = J.cellLayer[o] < J.cellLayer[n] ? o : n, hi = lo == o ? n : o;
            W.caps[lo][1] = f, W.caps[hi][0] = f;
        }
    }
    for (int c = 0; c < pm.nCells; ++c)
        if (W.prism[c] && (W.caps[c][0] < 0 || W.caps[c][1] < 0)) W.prism[c] = 1, W.caps[c] = {-1, -1}; // caps unknown: still prism-marked
}

// ---------------------------------------------------------------------- dual topology verification [DUAL]
// Checks the dual built by buildDual against its definition: the cell of tet vertex p is bounded by one face per
// tet edge at p, each face running through the dual points of the tets around that edge; so every tet contributes
// its sub-region to exactly the cells of its four vertices.  Nothing is clustered and no cell count is targeted.
// Performance (same numbers as the sorted pair lists used before): (1) the cells at every tet point are collected per
// point (counting sort by point, then a short sort per point) instead of sorting all (point, cell) pairs; (2) the tets
// of an edge (a, b) are the tets of a that hold b (point -> tet lists), so the ring test of a face point v - "the edge
// key is listed with tet v" - is "tet v holds a and b", and the ring size is a count over the ~20 tets of a; (3) the
// cell volumes come from the same Work::faceUpdate / cellUpdate as Work::build(), on the face list lent by the mesh
// (no copy) and per face / per cell in parallel - each value is computed by the same operations as before.
static void dualVerifyReport(const TetMesh& tm, const DualOut& d, PolyMesh& base)
{
    ScopedTimer timer_("dual: topology verification");
    const int nT = int(tm.tets.size()), nV = int(tm.pts.size());
    long badCount = d.nCells != nV + d.nSplit;
    const int nF = int(d.faces.size());
    const int nThr = ompThreadsFor(std::max(nT, nF), 4000);
    (void)nThr;
    // (1) every tet point is used by the cells of exactly the four tet vertices
    long tetWrong = 0, tetSeen = 0;
    {
        // tet point -> faces using it (CSR built in parallel); the cells of a tet point are the owner / neighbour of
        // those faces.  Only the SET of cells is compared (sorted, unique), so the order inside a row is free.
        std::vector<int> us, uf;
        rowsAscending(nT, nF, us, uf, [&](int fi, auto&& add) {
            for (int v : d.faces[fi].v)
                if (v < nT) add(v);
        });
        ParScope ps(nT, 4000);
#pragma omp parallel num_threads(nThr) reduction(+ : tetWrong, tetSeen)
        {
            std::vector<int> cs;
#pragma omp for schedule(dynamic, 4096)
        for (int t = 0; t < nT; ++t)
        {
            if (us[t + 1] == us[t]) continue;
            cs.clear();
            for (int k = us[t]; k < us[t + 1]; ++k)
            {
                const auto f = d.faces[uf[k]];
                cs.push_back(f.c0);
                if (f.c1 >= 0) cs.push_back(f.c1);
            }
            std::sort(cs.begin(), cs.end());
            const int len = int(std::unique(cs.begin(), cs.end()) - cs.begin());
            std::vector<int> vs(cs.begin(), cs.begin() + len);
            for (int& c : vs) c = d.cellVertex[c];
            std::array<int, 4> q = tm.tets[t];
            std::sort(q.begin(), q.end());
            std::sort(vs.begin(), vs.end());
            ++tetSeen;
            if (vs.size() != 4 || !std::equal(vs.begin(), vs.end(), q.begin())) ++tetWrong;
        }
        }
    }
    // (2) every internal face that is not a split face belongs to one tet edge (a, b): all its tet points are tets
    //     holding both a and b; without split points it holds every tet of that edge exactly once
    std::vector<int> vtS, vtT; // vertex -> tets, ascending (the rows the serial fill loop gave)
    rowsAscending(nV, nT, vtS, vtT, [&](int t, auto&& add) {
        for (int v : tm.tets[t]) add(v);
    });
    auto holds = [&](int t, int a) { const auto& q = tm.tets[t]; return q[0] == a || q[1] == a || q[2] == a || q[3] == a; };
    long nEdges = 0;
    std::unique_ptr<ParScope> psE(new ParScope(nV, 4000));
#pragma omp parallel num_threads(nThr) reduction(+ : nEdges)
    {
        std::vector<int> nb;
#pragma omp for schedule(dynamic, 4096)
        for (int a = 0; a < nV; ++a)
        {
            nb.clear();
            for (int i = vtS[a]; i < vtS[a + 1]; ++i)
                for (int w : tm.tets[vtT[i]])
                    if (w > a) nb.push_back(w);
            std::sort(nb.begin(), nb.end());
            nEdges += long(std::unique(nb.begin(), nb.end()) - nb.begin());
        }
    }
    psE.reset();
    long faceWrong = 0, splitFaces = 0, facesChecked = 0, partial = 0;
    psE.reset(new ParScope(nF, 4000));
#pragma omp parallel for num_threads(nThr) schedule(dynamic, 4096) reduction(+ : faceWrong, splitFaces, facesChecked, partial)
    for (int fi = 0; fi < nF; ++fi)
    {
        const auto f = d.faces[fi];
        if (f.c1 < 0) continue;
        const int a = d.cellVertex[f.c0], b = d.cellVertex[f.c1];
        if (a == b) { ++splitFaces; continue; }
        ++facesChecked;
        long ringN = 0, onFace = 0;
        bool ok = true;
        for (int i = vtS[a]; i < vtS[a + 1]; ++i) ringN += holds(vtT[i], b);
        for (int v : f.v)
        {
            if (v >= nT) continue;
            ++onFace;
            ok = ok && holds(v, a) && holds(v, b);
        }
        if (!ok || ringN == 0 || onFace > ringN) ++faceWrong;
        else if (onFace < ringN) ++partial; // the ring is shared by two faces across a cell split
    }
    psE.reset();
    // (3) volumes: cell of vertex p against the sum of V_t / 4 over the tets at p (the size of the union of the
    //     centroid sub-regions; equal only for centroid dual points and planar faces - reported, not required)
    std::vector<double> cV;
    {
        pmd::Work W;
        W.signedCentre = false;
        W.nCells = base.nCells;
        W.pts.resize(base.pts.size());
        {
            const long nP = long(base.pts.size());
#pragma omp parallel for num_threads(ompThreadsFor(nP, 20000)) schedule(static)
            for (long i = 0; i < nP; ++i) W.pts[i] = toP(base.pts[i]);
        }
        W.c0 = base.owner;
        W.c1.assign(base.faces.size(), -1);
        for (int f = 0; f < base.nInternal(); ++f) W.c1[f] = base.neigh[f];
        DualFaceLoan loan(base, W); // base.faces is not read while the loan lasts
        const int nWF = int(W.faces.size());
        {
            // cell -> faces ascending (a face with c0 == c1 twice): the rows of the serial count / append loops
            std::vector<int> cfS, cfL;
            rowsAscending(W.nCells, nWF, cfS, cfL, [&](int f, auto&& add) {
                add(W.c0[f]);
                if (W.c1[f] >= 0) add(W.c1[f]);
            });
            W.cf.adopt(cfS, cfL);
        }
        W.fC.resize(nWF), W.fS.resize(nWF), W.fFlat.resize(nWF), W.cC.resize(W.nCells), W.cV.resize(W.nCells);
        const int nTf = ompThreadsFor(std::max(nWF, W.nCells), 2000);
        (void)nTf;
        ParScope ps(std::max(nWF, W.nCells), 2000);
#pragma omp parallel num_threads(nTf)
        {
#pragma omp for schedule(dynamic, 4096)
            for (int f = 0; f < nWF; ++f) W.faceUpdate(f);
#pragma omp for schedule(dynamic, 4096)
            for (int c = 0; c < W.nCells; ++c) W.cellUpdate(c);
        }
        cV.swap(W.cV);
    }
    std::vector<double> vq(nV, 0), vc(nV, 0);
    double vTet = 0, vCell = 0;
    {
        // tet volumes in parallel; the total in tet order (serial, as before); vq[v] = its tets' V / 4 added in
        // ascending tet order through the vertex -> tet rows (the order the serial tet loop added them)
        std::vector<double> Vt(nT);
        ParScope ps(std::max(nT, nV), 4000);
#pragma omp parallel for num_threads(nThr) schedule(static)
        for (int t = 0; t < nT; ++t)
        {
            const auto& q = tm.tets[t];
            Vt[t] = pmd::side(toP(tm.pts[q[0]]), toP(tm.pts[q[1]]), toP(tm.pts[q[2]]), toP(tm.pts[q[3]])) / 6.0;
        }
        for (int t = 0; t < nT; ++t) vTet += Vt[t];
#pragma omp parallel for num_threads(nThr) schedule(static)
        for (int v = 0; v < nV; ++v)
        {
            double a = 0;
            for (int i = vtS[v]; i < vtS[v + 1]; ++i) a += Vt[vtT[i]] / 4.0;
            vq[v] = a;
        }
    }
    std::vector<int>().swap(vtS), std::vector<int>().swap(vtT);
    for (int c = 0; c < base.nCells && c < int(d.cellVertex.size()); ++c) vc[d.cellVertex[c]] += cV[c], vCell += cV[c];
    std::vector<char> onB(nV, 0);
    for (auto& t : d.btri)
        for (int v : t) onB[v] = 1;
    std::vector<double> ratio;
    for (int v = 0; v < nV; ++v)
        if (!onB[v] && vq[v] > 0) ratio.push_back(vc[v] / vq[v]);
    // the std::sort order (no NaN expected; -0 / +0 order only matters for equal values, printed alike)
    if (ompThreadsFor(long(std::min<size_t>(ratio.size(), size_t(1) << 30)), 50000) > 1) sortTotal(ratio);
    else std::sort(ratio.begin(), ratio.end());
    auto pc = [&](double q) { return ratio.empty() ? 0.0 : ratio[size_t(q * double(ratio.size() - 1))]; };
    std::printf("[DUAL] dogrulama: tet_dugumu=%d hucre=%d bolunme=%d (hucre = tet_dugumu + bolunme: %s); tet_noktasi=%ld, dort kose hucresinde olmayan=%ld; "
                "tet_kenari=%ld ic_yuz=%ld (bolme yuzu %ld), kenar halkasina uymayan yuz=%ld, bolunmus halka parcasi=%ld\n",
                nV, d.nCells, d.nSplit, badCount ? "HAYIR" : "evet", tetSeen, tetWrong, nEdges, facesChecked + splitFaces, splitFaces, faceWrong, partial);
    std::printf("[DUAL] hacim: hucre_toplami/tet_toplami-1=%.3e; ic dugumlerde V_hucre/(toplam V_tet/4): min=%.4f p1=%.4f p50=%.4f p99=%.4f max=%.4f (%zu dugum); "
                "tet/hucre orani=%.3f (bilgi; hedef degildir)\n",
                vTet > 0 ? vCell / vTet - 1 : 0.0, pc(0), pc(0.01), pc(0.5), pc(0.99), pc(1), ratio.size(), double(nT) / std::max(1, d.nCells));
    if (badCount || tetWrong || faceWrong) std::printf("[DUAL] UYARI: dual topolojisi tanima uymuyor (yukaridaki sayilar)\n");
}

// ------------------------------------------------- dual points and face warp by distance from the BL cap [DUAL]
// Diagnostic (report only).  ring0[v] = 1: tet vertex on the reference surface (BL-first: the cap interface, i.e.
// the raised top of the layers; otherwise every boundary vertex).  Ring of a vertex = number of tet edges to the
// nearest ring-0 vertex; ring of a tet = smallest ring of its vertices; ring of a dual face (tet edge a-b) =
// smaller ring of a, b.  alpha = |dual point - centroid| / |circumcentre - centroid| (1: the circumcentre itself,
// 0: the centroid).  Warp of a face (own simple measure of this diagnostic, not the planarity stage's):
// w = 1 - |area vector| / sum of fan triangle areas about the vertex mean (0 = planar).  Measured on the dual as
// built from the final dual points, before the sliver collapse and the point-relocation optimiser.
// Stable partition of items 0..n-1 by ring (ringOf(i) in [0, NR), -1 = skipped) into acc[r].*list and, for every
// item that is not skipped, acc[NR].*list: the lists the serial item loop built with push_back (item order within each
// list).  count(acc[k], i) adds the integer counters of item i to ring k and to NR (integer sums: any grouping).
// Blocks of items in parallel: per block and ring the number of items, offsets in block order, then each block
// writes its own slots.
template <class AccT, class RingOf, class Count>
static void ringPartition(int n, int nThr, int NR, RingOf ringOf, const std::vector<double>& val, std::vector<AccT>& acc, Count count,
                          std::vector<double> AccT::*list)
{
    const int nB = std::max(1, nThr);
    std::vector<std::vector<long>> cnt(nB, std::vector<long>(NR + 1, 0));
    std::vector<std::vector<AccT>> part(nB, std::vector<AccT>(NR + 1));
    forBlocks(n, nB, [&](int b, long i0, long i1) {
        for (long i = i0; i < i1; ++i)
        {
            const int r = ringOf(int(i));
            if (r < 0) continue;
            cnt[b][r]++, cnt[b][NR]++;
            count(part[b][r], int(i)), count(part[b][NR], int(i));
        }
    });
    std::vector<std::vector<long>> off(nB, std::vector<long>(NR + 1, 0));
    for (int k = 0; k <= NR; ++k)
    {
        long o = long((acc[k].*list).size());
        for (int b = 0; b < nB; ++b) off[b][k] = o, o += cnt[b][k];
        (acc[k].*list).resize(size_t(o));
        // integer counters: the block partials added (sums of integers, the same in any order)
        for (int b = 0; b < nB; ++b) acc[k].addCounts(part[b][k]);
    }
    forBlocks(n, nB, [&](int b, long i0, long i1) {
        std::vector<long> o = off[b];
        for (long i = i0; i < i1; ++i)
        {
            const int r = ringOf(int(i));
            if (r < 0) continue;
            (acc[r].*list)[size_t(o[r]++)] = val[size_t(i)];
            (acc[NR].*list)[size_t(o[NR]++)] = val[size_t(i)];
        }
    });
}

static void dualRingReport(const TetMesh& tm, const DualOut& d, const std::vector<double>& alphaMax, const std::vector<char>& ring0, const char* refName)
{
    ScopedTimer timer_("dual: ring statistics");
    const int nT = int(tm.tets.size()), nV = int(tm.pts.size());
    std::vector<int> ring(nV, -1);
    std::vector<int> front;
    for (int v = 0; v < nV; ++v)
        if (ring0[v]) ring[v] = 0, front.push_back(v);
    if (front.empty())
    {
        std::printf("[DUAL] halka: referans yuzey (%s) uzerinde dugum yok; halka istatistigi yok\n", refName);
        return;
    }
    std::vector<int> vStart, vTet; // vertex -> tets (parallel CSR)
    rowsAscending(nV, nT, vStart, vTet, [&](int t, auto&& add) {
        for (int v : tm.tets[t]) add(v);
    });
    // breadth-first rings, level by level: every vertex of the front has ring L, an unvisited neighbour gets L + 1
    // (claimed by one compare-exchange; which thread claims it does not matter: the value is L + 1 for all).  The
    // ring numbers are the graph distances, independent of the visiting order; the front order is not used.
    for (int L = 0; !front.empty(); ++L)
    {
        const int nFr = int(front.size());
        const int nTh = ompThreadsFor(nFr, 2000);
        std::vector<std::vector<int>> part(std::max(1, nTh));
        ParScope ps(nFr, 2000);
        if (nTh <= 1) // one thread: plain stores
        {
            for (int v : front)
                for (int i = vStart[v]; i < vStart[v + 1]; ++i)
                    for (int w : tm.tets[vTet[i]])
                        if (ring[w] < 0) ring[w] = L + 1, part[0].push_back(w);
        }
        else
            forBlocks(nFr, nTh, [&](int th, long i0, long i1) {
                auto& nx = part[th];
                for (long k = i0; k < i1; ++k)
                {
                    const int v = front[k];
                    for (int i = vStart[v]; i < vStart[v + 1]; ++i)
                        for (int w : tm.tets[vTet[i]])
                        {
                            int expect = -1;
                            if (__atomic_load_n(&ring[w], __ATOMIC_RELAXED) < 0 &&
                                __atomic_compare_exchange_n(&ring[w], &expect, L + 1, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED))
                                nx.push_back(w);
                        }
                }
            });
        std::vector<int> next;
        for (auto& p : part) next.insert(next.end(), p.begin(), p.end());
        front.swap(next);
    }
    const int NR = 7; // rings 0..5, 6 = 6 and beyond; index NR = whole core
    struct Acc
    {
        long tets = 0, br[pmd::C_NBRANCH] = {0}, repaired = 0, faces = 0, w01 = 0, w03 = 0;
        std::vector<double> alpha, warp;
        void addCounts(const Acc& o)
        {
            tets += o.tets, repaired += o.repaired, faces += o.faces, w01 += o.w01, w03 += o.w03;
            for (int k = 0; k < pmd::C_NBRANCH; ++k) br[k] += o.br[k];
        }
    };
    std::vector<Acc> acc(NR + 1);
    // per tet / per face values in parallel into per-item slots (pure functions of the tet / face), then every list
    // and count accumulated serially in tet / face order - the sequences the serial loops gave
    const int nThr = ompThreadsFor(std::max<long>(nT, long(d.faces.size())), 4000);
    (void)nThr;
    {
        std::vector<double> alT(nT);
        std::vector<signed char> chT(nT);
        std::unique_ptr<ParScope> psA(new ParScope(nT, 4000));
#pragma omp parallel for num_threads(nThr) schedule(dynamic, 2048)
        for (int t = 0; t < nT; ++t)
        {
            const auto& q = tm.tets[t];
            int ch = 2;
            const Vec3 x = tetDualPoint(tm.pts[q[0]], tm.pts[q[1]], tm.pts[q[2]], tm.pts[q[3]], alphaMax[t], &ch);
            const pmd::V3 p0 = toP(tm.pts[q[0]]), p1 = toP(tm.pts[q[1]]), p2 = toP(tm.pts[q[2]]), p3 = toP(tm.pts[q[3]]);
            const pmd::TetBase tb = pmd::tetBase(p0, p1, p2, p3);
            double al = 0;
            if (tb.D > 0 && !pmd::tetDegenerate(tb, g_dual.degenerate))
            {
                const pmd::V3 cc = pmd::circumcentre(p0, tb), cen = 0.25 * (p0 + p1 + p2 + p3);
                const double den = pmd::norm(cc - cen);
                al = den > 0 ? std::min(1.0, pmd::norm(toP(x) - cen) / den) : 1.0;
            }
            alT[t] = al, chT[t] = (signed char)ch;
        }
        // ring of every tet in parallel; counts are integers; the per-ring lists keep the tet order (stable
        // counting partition: block counts, offsets in block order, parallel fill) - the serial push_back lists
        psA.reset();
        std::vector<signed char> rT(nT);
        ParScope ps(nT, 4000);
#pragma omp parallel for num_threads(nThr) schedule(static)
        for (int t = 0; t < nT; ++t)
        {
            int r = 1 << 30;
            for (int v : tm.tets[t]) r = std::min(r, ring[v] < 0 ? NR - 1 : ring[v]);
            rT[t] = (signed char)std::min(r, NR - 1);
        }
        ringPartition(nT, nThr, NR, [&](int t) { return int(rT[t]); }, alT, acc, [&](Acc& A, int t) {
            A.tets++, A.br[chT[t]]++, A.repaired += alphaMax[t] < 1;
        }, &Acc::alpha);
    }
    {
        const int nF = int(d.faces.size());
        std::vector<double> wF(nF, 0.0);
        ParScope ps(nF, 4000);
#pragma omp parallel num_threads(nThr)
        {
            std::vector<pmd::V3> poly;
#pragma omp for schedule(dynamic, 4096)
            for (int fi = 0; fi < nF; ++fi)
            {
                const auto f = d.faces[fi];
                if (f.c1 < 0) continue;
                poly.resize(f.v.size());
                for (size_t i = 0; i < f.v.size(); ++i) poly[i] = toP(d.pts[f.v[i]]);
                const double fan = pmd::polyFanArea(poly, pmd::polyVertexMean(poly));
                wF[fi] = fan > 0 ? 1.0 - pmd::norm(pmd::polyAreaVector(poly)) / fan : 0.0;
            }
        }
        std::vector<signed char> rF(nF);
#pragma omp parallel for num_threads(nThr) schedule(static)
        for (int fi = 0; fi < nF; ++fi)
        {
            const auto f = d.faces[fi];
            if (f.c1 < 0) { rF[fi] = -1; continue; }
            const int a = d.cellVertex[f.c0], b = d.cellVertex[f.c1];
            const int r = std::min(ring[a] < 0 ? NR - 1 : ring[a], ring[b] < 0 ? NR - 1 : ring[b]);
            rF[fi] = (signed char)std::min(r, NR - 1);
        }
        ringPartition(nF, nThr, NR, [&](int fi) { return int(rF[fi]); }, wF, acc, [&](Acc& A, int fi) {
            const double w = wF[fi];
            A.faces++, A.w01 += w > 0.01, A.w03 += w > 0.03;
        }, &Acc::warp);
    }
    auto pc = [](std::vector<double>& v, double q) {
        if (v.empty()) return 0.0;
        // values >= +0, no NaN: the std::sort order is unique, the parallel merge sort gives the same list
        if (ompThreadsFor(long(std::min<size_t>(v.size(), size_t(1) << 30)), 50000) > 1) sortTotal(v);
        else std::sort(v.begin(), v.end());
        return v[size_t(q * double(v.size() - 1))];
    };
    auto mean = [](const std::vector<double>& v) {
        double s2 = 0;
        for (double x : v) s2 += x;
        return v.empty() ? 0.0 : s2 / double(v.size());
    };
    std::printf("[DUAL] halka: referans=%s; halka = referans yuzeye tet kenari sayisiyla uzaklik; alfa = |dual nokta - agirlik merkezi| / |cevrel merkez - agirlik "
                "merkezi|; carpiklik w = 1 - |A| / yelpaze alani (bu teshisin kendi olcusu; ic dual yuzler, cokme ve iyilestirmeden once)\n", refName);
    for (int k = 0; k <= NR; ++k)
    {
        Acc& A = acc[k];
        if (!A.tets && !A.faces) continue;
        char name[16];
        if (k == NR) std::snprintf(name, sizeof name, "tum");
        else std::snprintf(name, sizeof name, k == NR - 1 ? "%d+" : "%d", k);
        long n1 = 0;
        for (double x : A.alpha) n1 += x < 1 - 1e-12;
        std::printf("[DUAL] halka=%s tet=%ld cevrel=%ld karisim=%ld agirlik=%ld dejenere=%ld ucgen=%ld kenar=%ld onarim=%ld alfa_ort=%.4f alfa_p10=%.4f alfa_p50=%.4f "
                    "alfa<1_orani=%.4f | ic_yuz=%ld w_ort=%.5f w_p50=%.5f w_p95=%.5f w_max=%.4f w>0.01=%ld (%.2f%%) w>0.03=%ld (%.2f%%)\n",
                    name, A.tets, A.br[0], A.br[1], A.br[2], A.br[3], A.br[4], A.br[5], A.repaired, mean(A.alpha), pc(A.alpha, 0.1), pc(A.alpha, 0.5),
                    A.tets ? double(n1) / A.tets : 0.0, A.faces, mean(A.warp), pc(A.warp, 0.5), pc(A.warp, 0.95), pc(A.warp, 1.0), A.w01,
                    A.faces ? 100.0 * A.w01 / A.faces : 0.0, A.w03, A.faces ? 100.0 * A.w03 / A.faces : 0.0);
    }
}

// --------------------------------------------------------------------------------- face geometry report [FACEGEOM]
// Compares the face centre the checks use (unsigned fan weights about the vertex mean, as OpenFOAM v1912) with the
// centre from signed fan weights, and |area vector| with the sum of the fan areas.
// Performance: per face in parallel; counts are integer sums and the two maxima start from 0 (a NaN candidate never
// replaces them in std::max), so the per-thread partial results combine to the same numbers as the serial loop.
static void dualFaceGeomReport(const PolyMesh& pm, bool signedActive)
{
    ScopedTimer timer_("face geometry comparison");
    long nNeg = 0, nFallback = 0, nDiff = 0;
    double maxRel = 0, maxFanExcess = 0;
    const int nF = int(pm.faces.size());
    const int nT = ompThreadsFor(nF, 4000);
    (void)nT;
#pragma omp parallel num_threads(nT) reduction(+ : nNeg, nFallback, nDiff)
    {
        std::vector<pmd::V3> p;
        double mR = 0, mF = 0;
#pragma omp for schedule(dynamic, 4096)
        for (int fi = 0; fi < nF; ++fi)
        {
            const auto& f = pm.faces[fi];
            p.resize(f.size());
            for (size_t i = 0; i < f.size(); ++i) p[i] = toP(pm.pts[f[i]]);
            const pmd::V3 r = pmd::polyVertexMean(p);
            bool fb = false;
            int neg = 0;
            const pmd::V3 cs = pmd::polyCentreSigned(p, r, &fb, &neg), cu = pmd::polyCentreUnsigned(p);
            const double A = pmd::norm(pmd::polyAreaVector(p)), fan = pmd::polyFanArea(p, r);
            nNeg += neg > 0, nFallback += fb;
            if (A > 0)
            {
                const double rel = pmd::norm(cs - cu) / std::sqrt(A);
                mR = std::max(mR, rel), nDiff += rel > 1e-9;
                mF = std::max(mF, fan / A - 1);
            }
        }
#pragma omp critical(pm_facegeom_max)
        maxRel = std::max(maxRel, mR), maxFanExcess = std::max(maxFanExcess, mF);
    }
    std::printf("[FACEGEOM] yuz=%zu merkez=%s; ters yelpaze ucgeni olan yuz=%ld, isaretli/isaretsiz merkez farki>1e-9 kok(A) olan yuz=%ld, en buyuk fark/kok(A)=%.3e, "
                "r'ye dusen (payda~0) yuz=%ld, en buyuk yelpaze_alani/|A|-1=%.3e\n",
                pm.faces.size(), signedActive ? "isaretli" : "openfoam(isaretsiz)", nNeg, nDiff, maxRel, nFallback, maxFanExcess);
}

// ------------------------------------------------------------------------- edge / face ratio statistics [TOPO]
// Performance: the per-face values in parallel into per-face slots, the per-cell min / max serially in face order;
// the quantiles are order statistics (nth_element gives the element a full sort puts at that index) and the counts
// below a value are plain counts - the same numbers as sorting both lists.
// Area vector of a face exactly as faceGeom computes S (both centre modes: the fan of cross products about the vertex
// mean, summed in vertex order from zero) without the centre, which this report does not read.
static Vec3 ratioFaceAreaVector(const std::vector<Vec3>& pts, const std::vector<int>& f)
{
    Vec3 avg;
    for (int v : f) avg = avg + pts[v];
    avg = (1.0 / f.size()) * avg;
    Vec3 S;
    for (size_t i = 0; i < f.size(); ++i) S = S + 0.5 * cross(pts[f[i]] - avg, pts[f[(i + 1) % f.size()]] - avg);
    return S;
}
static void dualRatioReport(const PolyMesh& pm, const char* tag)
{
    ScopedTimer timer_("edge / face ratio statistics");
    const int nF = int(pm.faces.size()), nI = pm.nInternal();
    std::vector<double> er(nF), fa(nF), fl(nF);
    const int nT = ompThreadsFor(std::max(nF, pm.nCells), 4000);
    (void)nT;
#pragma omp parallel for num_threads(nT) schedule(dynamic, 4096)
    for (int f = 0; f < nF; ++f)
    {
        const auto& fv = pm.faces[f];
        double mn = 1e300, mx = 0;
        for (size_t i = 0; i < fv.size(); ++i)
        {
            const double l = mag(pm.pts[fv[i]] - pm.pts[fv[(i + 1) % fv.size()]]);
            mn = std::min(mn, l), mx = std::max(mx, l);
        }
        fl[f] = mn;
        er[f] = mx > 0 ? mn / mx : 0;
        fa[f] = mag(ratioFaceAreaVector(pm.pts, fv));
    }
    double lMin = 1e300, aMin = 1e300;
    std::vector<double> cMin(pm.nCells, 1e300), cMax(pm.nCells, 0);
    if (nT <= 1)
        for (int f = 0; f < nF; ++f)
        {
            lMin = std::min(lMin, fl[f]);
            const double A = fa[f];
            aMin = std::min(aMin, A);
            for (int c : {pm.owner[f], f < nI ? pm.neigh[f] : -1})
                if (c >= 0) cMin[c] = std::min(cMin[c], A), cMax[c] = std::max(cMax[c], A);
        }
    else
    {
        // The same minima / maxima in parallel.  The values are lengths / areas (sqrt of a sum of squares: +0 or
        // more, or NaN); std::min / std::max never take a NaN here (the start values are numbers), and for numbers
        // >= +0 the order of the IEEE bit patterns is the numeric order, so a per-cell atomic min / max on the bits
        // gives the serial result in any order; the face minima per block, combined in block order.
        static_assert(sizeof(double) == sizeof(uint64_t), "double layout");
        auto bitsOf = [](double x) { uint64_t u; std::memcpy(&u, &x, sizeof u); return u; };
        uint64_t* mnB = reinterpret_cast<uint64_t*>(cMin.data());
        uint64_t* mxB = reinterpret_cast<uint64_t*>(cMax.data());
        std::vector<double> bl(nT, 1e300), ba(nT, 1e300);
#pragma omp parallel for num_threads(nT) schedule(static, 1)
        for (int t = 0; t < nT; ++t)
        {
            double l = 1e300, a = 1e300;
            for (long f = long(int64_t(nF) * t / nT), e = long(int64_t(nF) * (t + 1) / nT); f < e; ++f)
            {
                l = std::min(l, fl[f]);
                const double A = fa[f];
                a = std::min(a, A);
                if (A != A) continue;
                const uint64_t u = bitsOf(A);
                for (int c : {pm.owner[f], f < nI ? pm.neigh[f] : -1})
                {
                    if (c < 0) continue;
                    uint64_t cur = __atomic_load_n(&mnB[c], __ATOMIC_RELAXED);
                    while (u < cur && !__atomic_compare_exchange_n(&mnB[c], &cur, u, true, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {}
                    cur = __atomic_load_n(&mxB[c], __ATOMIC_RELAXED);
                    while (u > cur && !__atomic_compare_exchange_n(&mxB[c], &cur, u, true, __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {}
                }
            }
            bl[t] = l, ba[t] = a;
        }
        for (int t = 0; t < nT; ++t) lMin = std::min(lMin, bl[t]), aMin = std::min(aMin, ba[t]);
    }
    std::vector<double>().swap(fl), std::vector<double>().swap(fa);
    std::vector<double> fr(pm.nCells);
    for (int c = 0; c < pm.nCells; ++c) fr[c] = cMax[c] > 0 ? cMin[c] / cMax[c] : 0;
    // value at index q * (n - 1) of the sorted list; the indices asked rise, so each nth_element works on the part
    // above the previous one (all elements there are >= it: the same order statistics)
    auto quant = [](std::vector<double>& v, std::initializer_list<double> qs) {
        std::vector<double> out;
        size_t lo = 0;
        for (double q : qs)
        {
            if (v.empty()) { out.push_back(0.0); continue; }
            const size_t k = size_t(q * double(v.size() - 1));
            std::nth_element(v.begin() + lo, v.begin() + k, v.end());
            out.push_back(v[k]), lo = k;
        }
        return out;
    };
    auto below = [](const std::vector<double>& v, double x) {
        long n = 0;
        for (double y : v) n += y < x;
        return n;
    };
    const long e200 = below(er, 1.0 / 200), e20 = below(er, 1.0 / 20), e10 = below(er, 0.1);
    const long f4 = below(fr, 1e-4), f3 = below(fr, 1e-3), f2 = below(fr, 1e-2);
    const std::vector<double> qe = quant(er, {0, 0.001, 0.01, 0.5}), qf = quant(fr, {0, 0.001, 0.01, 0.5});
    std::printf("[TOPO] %s kenar: en_kisa=%.6g; yuz basina kisa/uzun kenar orani min=%.3e p0.1=%.3e p1=%.3e p50=%.3f; <1/200: %ld, <1/20: %ld, <1/10: %ld yuz\n", tag,
                lMin, qe[0], qe[1], qe[2], qe[3], e200, e20, e10);
    std::printf("[TOPO] %s yuz: en_kucuk_alan=%.6g; hucre basina en kucuk/en buyuk yuz alani orani min=%.3e p0.1=%.3e p1=%.3e p50=%.3f; <1e-4: %ld, <1e-3: %ld, <1e-2: %ld hucre\n",
                tag, aMin, qf[0], qf[1], qf[2], qf[3], f4, f3, f2);
}

// --------------------------------------------------------------------------------------- topological cleanup [TOPO]
// Compact numbering of the surviving points (Work::compact: a point is alive when it is not dead, numbered in point
// order) and their positions, in parallel blocks: per block the count of alive points, then each block numbers from
// its offset - the same numbers as the serial loop.
static void dualCompact(const pmd::Work& W, std::vector<int>& newId, std::vector<Vec3>& pts)
{
    const long nP = long(W.pts.size());
    newId.assign(size_t(nP), -1);
    const int nT = ompThreadsFor(nP, 50000);
    std::vector<long> off(size_t(nT) + 1, 0);
    ParScope ps(nP, 50000);
    forBlocks(nP, nT, [&](int t, long p0, long p1) {
        long n = 0;
        for (long p = p0; p < p1; ++p) n += !W.pDead[p];
        off[t + 1] = n;
    });
    for (int t = 0; t < nT; ++t) off[t + 1] += off[t];
    pts.resize(size_t(off[nT]));
    forBlocks(nP, nT, [&](int t, long p0, long p1) {
        long k = off[t];
        for (long p = p0; p < p1; ++p)
            if (!W.pDead[p]) newId[p] = int(k), pts[k] = fromP(W.pts[p]), ++k;
    });
}
// The surviving faces of the working copy in their order are already in assemble()'s order when the mesh it was made
// from was (internal faces first, owner < neighbour and (owner, neighbour) non-decreasing, then the boundary faces with
// non-decreasing patch): a merge never changes the cells or the patch of a face, so assemble()'s stable sorts would
// keep every face where it is.  Then the new mesh is written directly (dualDirectMesh), otherwise through assemble().
static bool dualCanonicalOrder(const pmd::Work& W)
{
    const long nF = long(W.faces.size());
    const int nT = ompThreadsFor(nF, 50000);
    // per block: ok, and the first / last alive face (to check the joins between blocks)
    std::vector<char> ok(size_t(std::max(1, nT)), 1);
    std::vector<long> first(size_t(std::max(1, nT)), -1), last(size_t(std::max(1, nT)), -1);
    auto inOrder = [&](long a, long b) { // alive faces a < b, consecutive among the alive ones
        const bool ia = W.c1[a] >= 0, ib = W.c1[b] >= 0;
        if (ia != ib) return ia; // internal before boundary
        if (ia) return W.c0[a] < W.c0[b] || (W.c0[a] == W.c0[b] && W.c1[a] <= W.c1[b]);
        return W.patch[a] <= W.patch[b];
    };
    ParScope ps(nF, 50000);
    forBlocks(nF, nT, [&](int t, long f0, long f1) {
        long prev = -1;
        for (long f = f0; f < f1; ++f)
        {
            if (W.fDead[f]) continue;
            if (W.c1[f] >= 0 && !(W.c0[f] < W.c1[f])) ok[t] = 0;
            if (prev >= 0 && !inOrder(prev, f)) ok[t] = 0;
            if (first[t] < 0) first[t] = f;
            prev = f;
        }
        last[t] = prev;
    });
    long prev = -1;
    for (int t = 0; t < std::max(1, nT); ++t)
    {
        if (!ok[t]) return false;
        if (first[t] < 0) continue;
        if (prev >= 0 && !inOrder(prev, first[t])) return false;
        prev = last[t];
    }
    return true;
}
// assemble() of the surviving faces for a working copy in assemble()'s order (dualCanonicalOrder): the faces in their
// order with the new point ids, owner / neighbour as they are, the patch sizes counted again.  The arrays of
// assemble() for the same input, bit for bit; the face sizes are prefix-summed in parallel blocks (integers).
// Memory: the vertex lists are compacted inside the working copy's own face list (RowList::compactInto: no second
// copy of the face vertices next to it) when no face row left its slot; W.faces is empty afterwards either way.
static PolyMesh dualDirectMesh(pmd::Work& W, const std::vector<int>& newId, std::vector<Vec3> pts, const PolyMesh& pm)
{
    const long nF = long(W.faces.size());
    const int nT = ompThreadsFor(nF, 50000), nB = std::max(1, nT);
    // 64-bit sums (long is 32 bits on Windows); 64-bit face offsets (v33.3)
    std::vector<int64_t> nFb(size_t(nB) + 1, 0), nNb(size_t(nB) + 1, 0), nIb(size_t(nB) + 1, 0);
    ParScope ps(nF, 50000);
    forBlocks(nF, nT, [&](int t, long f0, long f1) {
        int64_t a = 0, n = 0, in = 0;
        for (long f = f0; f < f1; ++f)
            if (!W.fDead[f]) ++a, n += int64_t(W.faces[f].size()), in += W.c1[f] >= 0;
        nFb[t + 1] = a, nNb[t + 1] = n, nIb[t + 1] = in;
    });
    for (int t = 0; t < nB; ++t) nFb[t + 1] += nFb[t], nNb[t + 1] += nNb[t], nIb[t + 1] += nIb[t];
    const long nAll = long(nFb[nB]), nIn = long(nIb[nB]);
    PolyMesh out;
    out.pts = std::move(pts);
    out.nCells = pm.nCells;
    out.patches = pm.patches;
    for (auto& p : out.patches) p.start = p.size = 0;
    const bool inPlace = W.faces.compactable();
    std::vector<int64_t> start(inPlace ? size_t(0) : size_t(nAll) + 1, 0);
    std::vector<int> nodes(inPlace ? size_t(0) : static_cast<size_t>(nNb[nB]));
    out.owner.resize(size_t(nAll)), out.neigh.resize(size_t(nIn));
    forBlocks(nF, nT, [&](int t, long f0, long f1) {
        int64_t k = nFb[t], n = nNb[t];
        for (long f = f0; f < f1; ++f)
        {
            if (W.fDead[f]) continue;
            if (!inPlace)
            {
                const auto fv = W.faces[f];
                for (int v : fv) nodes[size_t(n++)] = newId[v];
                start[size_t(k) + 1] = n;
            }
            out.owner[size_t(k)] = W.c0[f];
            if (k < nIn) out.neigh[size_t(k)] = W.c1[f];
            ++k;
        }
    });
    if (inPlace)
    {
        W.faces.compactInto(W.fDead, newId, start, nodes); // the same two arrays (rows in order, new point ids)
        if (long(start.size()) != nAll + 1 || int64_t(nodes.size()) != nNb[nB]) throw std::logic_error("dualDirectMesh: face list compaction");
    }
    else W.faces.release();
    {
        // boundary faces per patch: integer counts per block, added up
        const size_t nPa = out.patches.size();
        std::vector<std::vector<int>> cnt(size_t(nB), std::vector<int>(nPa, 0));
        forBlocks(nF, nT, [&](int t, long f0, long f1) {
            for (long f = f0; f < f1; ++f)
                if (!W.fDead[f] && W.c1[f] < 0) cnt[t][W.patch[f]]++;
        });
        for (int t = 0; t < nB; ++t)
            for (size_t p = 0; p < nPa; ++p) out.patches[p].size += cnt[t][p];
    }
    int first = int(nIn);
    for (auto& p : out.patches) p.start = first, first += p.size;
    out.faces.give(start, nodes);
    return out;
}

// The lists and geometry of the cleaned mesh for its QualityTracker (TrackerSeed), taken from the working copy after
// dualDirectMesh (faces in the same order: the k-th surviving face is face k of the new mesh, the points numbered by
// newId).  The rows of the working copy hold the surviving faces of every cell / point in ascending order (a merge
// only removes faces from rows or rebuilds a row sorted), so renumbered they are the tracker's ascending lists; the
// geometry is current (every merge renews the faces and cells it touched): faceGeom / cellGeom of the same points
// (pmd::Work::faceUpdate / cellUpdate have the same expressions in the same order).  The working copy's arrays are
// released as they are converted.
static void dualSeed(pmd::Work& W, const std::vector<int>& newId, int nPnew, TrackerSeed& seed)
{
    const long nF = long(W.fDead.size()); // (the face list itself went into the new mesh: dualDirectMesh)
    const int nC = W.nCells;
    std::vector<int> newF(size_t(nF), -1);
    {
        const int nT = ompThreadsFor(nF, 50000), nB = std::max(1, nT);
        std::vector<long> off(size_t(nB) + 1, 0);
        forBlocks(nF, nT, [&](int t, long f0, long f1) {
            long n = 0;
            for (long f = f0; f < f1; ++f) n += !W.fDead[f];
            off[t + 1] = n;
        });
        for (int t = 0; t < nB; ++t) off[t + 1] += off[t];
        forBlocks(nF, nT, [&](int t, long f0, long f1) {
            long k = off[t];
            for (long f = f0; f < f1; ++f)
                if (!W.fDead[f]) newF[f] = int(k++);
        });
    }
    W.faces.release();
    std::vector<int>().swap(W.c0), std::vector<int>().swap(W.c1), std::vector<int>().swap(W.patch);
    // rows -> CSR with the new ids (row lengths, prefix sums, rows filled in parallel)
    auto rows = [&](pmd::RowList& L, int nRows, auto&& rowOf, auto& start, std::vector<int>& list) { // start: int / int64_t
        using Off = typename std::decay_t<decltype(start)>::value_type;
        start.assign(size_t(nRows) + 1, 0);
        for (int r = 0; r < nRows; ++r) start[r + 1] = start[r] + Off(L[rowOf(r)].size());
        list.resize(size_t(start[nRows]));
        const int nT = ompThreadsFor(nRows, 20000);
        ParScope ps(nRows, 20000);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int r = 0; r < nRows; ++r)
        {
            Off k = start[r];
            for (int f : L[rowOf(r)]) list[size_t(k++)] = newF[f];
        }
        L.release();
    };
    rows(W.cf, nC, [](int c) { return c; }, seed.cfStart, seed.cfList);
    std::vector<int> oldOf(size_t(nPnew), -1); // new point id -> old
    for (size_t p = 0; p < newId.size(); ++p)
        if (newId[p] >= 0) oldOf[newId[p]] = int(p);
    rows(W.pf, nPnew, [&](int p) { return oldOf[p]; }, seed.pfStart, seed.pfList);
    std::vector<int>().swap(oldOf);
    // geometry: the surviving faces in their order, converted
    long nAlive = 0;
    for (long f = 0; f < nF; ++f) nAlive += newF[f] >= 0;
    auto gather = [&](std::vector<pmd::V3>& from, std::vector<Vec3>& to) {
        to.resize(size_t(nAlive));
        ParScope ps(nF, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nF, 50000)) schedule(static)
        for (long f = 0; f < nF; ++f)
            if (newF[f] >= 0) to[size_t(newF[f])] = fromP(from[f]);
        std::vector<pmd::V3>().swap(from);
    };
    gather(W.fC, seed.fC), gather(W.fS, seed.fS);
    for (long f = 0; f < nF; ++f) // in place, forwards (newF[f] <= f)
        if (newF[f] >= 0) W.fFlat[size_t(newF[f])] = W.fFlat[f];
    W.fFlat.resize(size_t(nAlive));
    seed.flat.swap(W.fFlat);
    seed.cC.resize(size_t(nC));
    for (int c = 0; c < nC; ++c) seed.cC[c] = fromP(W.cC[c]);
    std::vector<pmd::V3>().swap(W.cC);
    seed.vol.swap(W.cV);
    seed.have = true;
}
// PM_VERIFY self-check: a tracker made from handed-over data against a new one of the same mesh
static void dualVerifyTracker(const QualityTracker& T, const PolyMesh& mesh, const char* where)
{
    QualityTracker fresh(mesh, T.maxNO, T.maxSkew);
    auto same = [](const auto& x, const auto& y) { return x.size() == y.size() && (x.empty() || std::memcmp(x.data(), y.data(), x.size() * sizeof(x[0])) == 0); };
    if (!same(fresh.cfStart, T.cfStart) || !same(fresh.cfList, T.cfList) || !same(fresh.pfStart, T.pfStart) || !same(fresh.pfList, T.pfList) ||
        !same(fresh.pcStart, T.pcStart) || !same(fresh.pcList, T.pcList) || !same(fresh.fC, T.fC) || !same(fresh.fS, T.fS) || !same(fresh.cC, T.cC) ||
        !same(fresh.flat, T.flat) || !same(fresh.vol, T.vol) || !same(fresh.ang, T.ang) || !same(fresh.skew, T.skew) || !same(fresh.ff, T.ff) ||
        !same(fresh.bad, T.bad) || !same(fresh.warp, T.warp) || !same(fresh.tet, T.tet) || fresh.nBadCells != T.nBadCells || fresh.negPyr != T.negPyr ||
        fresh.nFaceTet != T.nFaceTet || fresh.orderErr0 != T.orderErr0)
        throw std::runtime_error(std::string("PM_VERIFY: the quality tracker of the ") + where + " differs from a new one");
}

// --------------------------------------------------------------------------------------- topological cleanup [TOPO]
// Short-edge merging and small-face removal on a polyhedral mesh (candidates by the rules of pm_dual.hpp, every
// change through the gated merge operation).  Returns true when the mesh was changed; newId maps the old point ids
// (-1: merged into another point).  The caller checks the result globally and may still discard it.
// What a repeated cleanup of the same mesh (partial acceptance: blocked cells, see dualCleanupStage) takes over from
// the first one: the protection classes, the prism marks / caps and the short-edge candidates of the first pass with
// their statistics - all functions of the mesh alone (the blocked cells only refuse merges).
struct DualCleanupReuse
{
    bool have = false;
    std::vector<char> prot, prism;
    std::vector<std::array<int, 2>> caps;
    std::vector<pmd::Work::EdgeCand> edges;
    pmd::EdgeCandStats edgeStats;
    std::vector<pmd::Work::EdgeRec> edgeRecs; // the records behind 'edges' (pmd::Work::edgeCandidates, incremental form)
    double edgeR0 = 0, edgeHmin = 0;
};
static bool dualCleanup(const PolyMesh& pm, const Config& cfg, const std::vector<char>* blPts, const BlJoin* J, double bboxMin, PolyMesh& out,
                        std::vector<int>& newId, const std::vector<char>* blockedCells = nullptr, long* nBlocked = nullptr,
                        DualCleanupReuse* reuse = nullptr, TrackerSeed* seed = nullptr)
{
    ScopedTimer timer_("topological cleanup (edges / small faces)");
    const pmd::Settings& s = cfg.dual;
    ScopedTimer tCopy("cleanup: working copy");
    pmd::Work W = dualWork(pm, s.signedCentre);
    const bool again = reuse && reuse->have;
    if (again) W.prot = reuse->prot, W.prism = reuse->prism, W.caps = reuse->caps;
    else
    {
        dualProtection(pm, cfg.featureAngle, blPts, W.prot, &W.patch);
        if (J) dualPrisms(pm, *J, W);
        if (reuse) reuse->prot = W.prot, reuse->prism = W.prism, reuse->caps = W.caps;
    }
    W.build();
    if (blockedCells) W.blockedCell = *blockedCells;
    // boiBelowMinSize: the absolute small-face area A_lim (a global sliver scale) follows the local size floor inside
    // and around the BOIs below minSize, A_lim (floor / minSize)^2; unchanged (constant) everywhere else
    if (g_sizeFloor && g_sizeFloor->on)
        W.faceAlimScale = [](const pmd::V3& c) {
            const double r = (*g_sizeFloor)(Vec3{c.x, c.y, c.z}) / g_sizeFloor->minSize;
            return r * r;
        };
    tCopy.done();
    const double Jgate = 1.0 - s.cleanupMinQuality;
    pmd::FaceGate g;
    g.Alim = s.faceMinArea >= 0 ? s.faceMinArea : pmd::sliverArea(bboxMin, s.sliverCount, cfg.minSize);
    const char* alimHow = s.faceMinArea >= 0 ? "kullanici" : pmd::sliverAreaCapped(bboxMin, cfg.minSize) ? "(minSize/4)^2/N < 1e-8 Lmin^2/N" : "1e-8 Lmin^2/N";
    g.fc = s.faceCellFraction, g.Rf = s.faceMaxRatio, g.gamma = s.faceGamma, g.fn = s.faceNeighbourFraction;
    long applied = 0;
    for (int pass = 0; pass < s.cleanupPasses; ++pass)
    {
        long passApplied = 0;
        if (s.edgeMerge)
        {
            ScopedTimer tEdge("cleanup: short edges");
            pmd::MergeStats ms;
            pmd::EdgeCandStats es;
            if (pass == 0 && reuse)
            {
                // the first pass of a repeated cleanup starts from the same mesh: the same candidates
                if (!again)
                {
                    reuse->edges = W.edgeCandidates(s.edgeRatio, s.edgeMinLength, &reuse->edgeStats);
                    reuse->edgeRecs = W.edgeRecs, reuse->edgeR0 = W.edgeRecsR0, reuse->edgeHmin = W.edgeRecsHmin;
                }
                else
                {
                    // the same mesh as when these records were made: the working copy starts with them, unmarked, so
                    // the candidates of the second pass are found from the cells this round's merges touch
                    W.edgeRecs = reuse->edgeRecs, W.edgeRecsR0 = reuse->edgeR0, W.edgeRecsHmin = reuse->edgeHmin, W.edgeRecsHave = true;
                    W.candDirty.assign(size_t(W.nCells), 0), W.candDirtyList.clear();
                }
                es = reuse->edgeStats;
                W.mergeEdges(s.edgeRatio, s.edgeMinLength, Jgate, ms, nullptr, &reuse->edges);
            }
            else W.mergeEdges(s.edgeRatio, s.edgeMinLength, Jgate, ms, &es);
            tEdge.done();
            std::printf("[TOPO] kisa_kenar tur=%d R0=%g h_min=%g aday=%ld (genel hucre %ld, prizma %ld; prizma korumasinda elenen %ld; h_min ile %ld) uygulanan=%ld reddedilen=%ld",
                        pass + 1, s.edgeRatio, s.edgeMinLength, ms.candidates, es.poly, es.prism, es.prismGuardRejected, es.hmin, ms.applied, ms.rejectedTotal());
            for (int r = 1; r < pmd::R_NREASON; ++r) std::printf(" %s=%ld", pmd::rejectName(r), ms.rejected[r]);
            std::printf("\n");
            passApplied += ms.applied;
        }
        if (s.smallFace)
        {
            ScopedTimer tFace("cleanup: small faces");
            pmd::MergeStats ms;
            pmd::FaceCandStats fs;
            W.removeSmallFaces(g, Jgate, ms, &fs);
            tFace.done();
            std::printf("[TOPO] kucuk_yuz tur=%d A_lim=%.6g (%s%s) f_c=%g R_f=%g gamma=%g f_n=%g aday=%ld (mutlak %ld, goreli %ld; ucgen %ld, dortgen %ld, cokgen %ld; "
                        "prizma komsusu nedeniyle aday olmayan %ld, sinir yuzu %ld, tum noktalari korunan %ld) kaldirilan=%ld birakilan=%ld",
                        pass + 1, g.Alim, alimHow,
                        W.faceAlimScale ? "; BOI icinde x (taban/minSize)^2" : "", g.fc, g.Rf, g.gamma, g.fn, ms.candidates, fs.absolute, fs.relative, fs.tri,
                        fs.quad, fs.polygon, fs.prismRejected, fs.boundary, fs.fixedPoints, ms.applied, ms.rejectedTotal());
            for (int r = 1; r < pmd::R_NREASON; ++r) std::printf(" %s=%ld", pmd::rejectName(r), ms.rejected[r]);
            std::printf("\n");
            passApplied += ms.applied;
        }
        applied += passApplied;
        if (!passApplied) break;
    }
    if (nBlocked) *nBlocked = W.nBlocked;
    if (reuse) reuse->have = true;
    if (!applied) return false;
    // Memory: this is where the run has its high-water mark (the old mesh, the editable copy and the new mesh at
    // once), so everything of the editable copy is released as soon as it is not needed: its adjacency and
    // geometry before the face list is built, the vertex lists are moved (not copied) into the face list, and
    // the rest goes before assemble() builds the new mesh.
    std::vector<Vec3> pts;
    dualCompact(W, newId, pts);
    std::vector<pmd::V3>().swap(W.pts);
    std::vector<char>().swap(W.prot), std::vector<char>().swap(W.prism), std::vector<std::array<int, 2>>().swap(W.caps);
    const bool direct = dualCanonicalOrder(W);
    // seed: the adjacency and geometry of the working copy go on to the tracker of the new mesh (dualSeed); kept
    // until then instead of being released here (the working copy's own points are gone already)
    if (!(direct && seed)) W.releaseDerived();
    if (direct)
    {
        out = dualDirectMesh(W, newId, std::move(pts), pm);
        if (seed) dualSeed(W, newId, int(out.pts.size()), *seed);
        return true;
    }
    RawFaces rf;
    {
        size_t nAlive = 0, nNodes = 0;
        for (size_t f = 0; f < W.faces.size(); ++f)
            if (!W.fDead[f]) nAlive++, nNodes += W.faces[f].size();
        rf.reserve(nAlive, nNodes);
    }
    for (size_t f = 0; f < W.faces.size(); ++f)
    {
        if (W.fDead[f]) continue;
        const auto wf = W.faces[f];
        const FaceRef v = rf.v.append(int(wf.size()));
        for (size_t i = 0; i < wf.size(); ++i) v[i] = newId[wf[i]];
        rf.c0.push_back(W.c0[f]), rf.c1.push_back(W.c1[f]), rf.patch.push_back(W.c1[f] >= 0 ? -1 : W.patch[f]);
    }
    W = pmd::Work();
    out = assemble(std::move(pts), rf, pm.nCells, pm.patches);
    return true;
}
// the layer structure after a cleanup: point ids of the entities, wall polygons, per-point arrays
static void dualRemapJoin(BlJoin& J, const std::vector<int>& newId, size_t nNew, std::vector<char>& blProtected)
{
    auto id = [&](int p) {
        if (p < 0) return p;
        if (newId[p] < 0) throw std::runtime_error("internal error: a point of the layer structure was merged away by the cleanup");
        return newId[p];
    };
    for (auto& e : J.ent)
        for (int& p : e.lev) p = id(p);
    for (auto& st : J.stacks)
        for (int& p : st.wallPts) p = id(p);
    auto remap = [&](auto& v, auto zero) {
        auto o = v;
        o.assign(nNew, zero);
        for (size_t p = 0; p < newId.size() && p < v.size(); ++p)
            if (newId[p] >= 0) o[newId[p]] = v[p];
        v.swap(o);
    };
    remap(J.fixedPts, char(0));
    J.startPos.remap(newId, nNew);
    remap(blProtected, char(0));
    J.entOf.clear();
}

// ------------------------------------------------------------------------------------------- smoothing [SMOOTH]
// The incremental check (QualityTracker) of the mesh through the node smoothing, without a second copy of its data:
// lend() moves the tracker's cell -> faces / point -> faces lists into the working mesh (the rows the working mesh
// builds itself: ascending face ids, every face alive) and converts its face / cell geometry into the working mesh
// (face centres, area vectors, flatness, cell centres and volumes of the synchronised tracker: faceGeom / cellGeom
// have the expressions of pmd::Work::faceUpdate / cellUpdate in the same order, so the same bits for the same
// points), freeing the tracker's copies and scratch arrays; reclaim() takes the lists back and converts the working
// mesh's geometry back, with 'seen' = the positions before the smoothing.  The tracker's volumes and all its flags /
// counts stay those of the positions before the smoothing; its next sync() renews them around the moved nodes, as
// for any move behind its back.  The tracker must be synchronised before lend() (while pm.faces is still there) and
// may not be used between lend() and reclaim().
struct SmoothLend
{
    QualityTracker& T;
    explicit SmoothLend(QualityTracker& t) : T(t) {}
    static void toWork(std::vector<Vec3>& from, std::vector<pmd::V3>& to)
    {
        to.resize(from.size());
        const long n = long(from.size());
        ParScope ps(n, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(n, 50000)) schedule(static)
        for (long i = 0; i < n; ++i) to[i] = toP(from[i]);
        std::vector<Vec3>().swap(from);
    }
    void lend(pmd::Work& W)
    {
        W.cf.adopt(T.cfStart, T.cfList), W.pf.adopt(T.pfStart, T.pfList);
        std::vector<Vec3>().swap(T.seen);
        std::vector<int>().swap(T.markF), std::vector<int>().swap(T.markC);
        std::vector<double>().swap(T.lenC), std::vector<int>().swap(T.lenStamp), std::vector<char>().swap(T.actMark);
        T.lenStart.clear(), T.mark = 0;
        toWork(T.fC, W.fC), toWork(T.fS, W.fS), toWork(T.cC, W.cC);
        W.fFlat.swap(T.flat), std::vector<double>().swap(T.flat);
        W.cV = T.vol; // the tracker keeps its volumes (its counts belong to them)
    }
    // before: the positions of the mesh before the smoothing (taken over as 'seen'); pm.pts receives W.pts
    void reclaim(pmd::Work& W, std::vector<Vec3>& pts)
    {
        std::vector<double>().swap(W.Jc), std::vector<int>().swap(W.c0), std::vector<int>().swap(W.c1), std::vector<int>().swap(W.patch);
        std::vector<char>().swap(W.prot), std::vector<char>().swap(W.prism), std::vector<std::array<int, 2>>().swap(W.caps);
        std::vector<char>().swap(W.fDead), std::vector<char>().swap(W.pDead), std::vector<double>().swap(W.cV);
        W.cf.surrender(T.cfStart, T.cfList), W.pf.surrender(T.pfStart, T.pfList);
        if (int(T.cfStart.size()) != T.nC + 1 || int(T.pfStart.size()) != T.nP + 1) throw std::logic_error("SmoothLend: adjacency not returned");
        auto conv = [](std::vector<pmd::V3>& from, std::vector<Vec3>& to) {
            to.resize(from.size());
            const long n = long(from.size());
            ParScope ps(n, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(n, 50000)) schedule(static)
            for (long i = 0; i < n; ++i) to[i] = fromP(from[i]);
            std::vector<pmd::V3>().swap(from);
        };
        conv(W.fC, T.fC), conv(W.fS, T.fS), conv(W.cC, T.cC);
        T.flat.swap(W.fFlat), std::vector<double>().swap(W.fFlat);
        T.seen.swap(pts);
        conv(W.pts, pts);
        T.markF.assign(T.nF, 0), T.markC.assign(T.nC, 0), T.mark = 0;
    }
};

// (a) sampled target search and (b) perturbation on the nodes of the cells below smoothQuality.  Only positions
// change; returns the number of moved nodes (the caller validates the result and may put everything back).
// live (optional): the incremental check of pm; it is lent to the working mesh (SmoothLend) and synchronised by its next
// use.
static long dualSmoothNodes(PolyMesh& pm, const Config& cfg, const std::vector<char>* protectedPts, const BlJoin* J, QualityTracker* live = nullptr)
{
    ScopedTimer timer_("smoothing: target search / perturbation");
    const pmd::Settings& s = cfg.dual;
    std::vector<char> movable(pm.pts.size(), 1);
    {
        // boundary points (CAD, periodic pairs) stay: per point, a boundary face among its faces (the tracker's lists)
        const int nP = int(pm.pts.size()), nI = pm.nInternal(), nF = int(pm.faces.size());
        if (live)
        {
            ParScope ps(nP, 50000);
#pragma omp parallel for num_threads(ompThreadsFor(nP, 50000)) schedule(static)
            for (int v = 0; v < nP; ++v)
                if (live->pfStart[v + 1] > live->pfStart[v] && live->pfList[live->pfStart[v + 1] - 1] >= nI) movable[v] = 0; // ascending: the last face is the largest
        }
        else
            for (int f = nI; f < nF; ++f)
                for (int v : pm.faces[f]) movable[v] = 0;
    }
    ScopedTimer tCopy("smoothing: working copy");
    if (live) live->sync(); // the geometry it lends must belong to the current points (before the face loan below)
    // Memory: the loan first - it frees the tracker's own scratch and converts its geometry array by array (two
    // copies of one array at a time) - and only then the working copy's points / cells / patches (before: these were
    // allocated first and the conversion ran on top of them, the high-water mark of the stage)
    pmd::Work W;
    std::unique_ptr<SmoothLend> lent;
    if (live) lent.reset(new SmoothLend(*live)), lent->lend(W);
    dualWorkFill(W, pm, s.signedCentre, false);
    const DualFaceLoan loan(pm, W); // pm.faces is with W from here to the end of the function
    W.build(bool(lent), bool(lent));
    W.cacheJ(); // the distortion of all cells, kept up to date around the nodes that move
    tCopy.done();
    ScopedTimer tSetup("smoothing: setup + statistics");
    if (protectedPts)
        for (size_t v = 0; v < movable.size() && v < protectedPts->size(); ++v)
            if ((*protectedPts)[v]) movable[v] = 0;
    // check limits with the optimiser's safety margin (optimizeMargin): faces beyond them may not increase
    W.limitNO = cfg.maxNonOrtho, W.limitSkew = cfg.maxSkewness, W.limitMargin = std::min(1.0, cfg.optimizeMargin);
    W.minFlat = s.smoothMinFlat;
    W.guardFaceTets = cfg.faceTetPolish; // faces with poor decomposition tets may not increase either (when they are polished)
    // layer points: a move must keep the column valid (the rule of blValidateColumns: every step keeps at least 10 %
    // of its length after the join along its direction then, no point further from its place then than the column
    // height); with layerStrictNormal the layer points are not smoothed at all
    std::vector<std::array<int, 2>> colOf; // per point: entity, level
    std::vector<std::vector<pmd::V3>> entNormals;
    if (J)
    {
        colOf.assign(pm.pts.size(), std::array<int, 2>{-1, -1});
        for (size_t e = 0; e < J->ent.size(); ++e)
        {
            const BlEntity& en = J->ent[e];
            if (en.lev.empty() || en.lev[0] < 0) continue;
            for (int k = 0; k <= en.nmax; ++k) colOf[en.lev[k]] = {int(e), k};
            if (g_blStrictNormal || !s.smoothLayerPoints)
                for (int k = 0; k <= en.nmax; ++k) movable[en.lev[k]] = 0;
        }
        // inward normals of the wall polygons every entity belongs to: a layer step that points into the fluid seen
        // from such a polygon must keep doing so (no new non-positive wall-normal projection by the smoothing)
        entNormals.assign(J->ent.size(), {});
        for (auto& st : J->stacks)
        {
            if (st.wallPts.size() < 3) continue;
            Vec3 C, Sv;
            faceGeom(pm.pts, st.wallPts, C, Sv);
            if (!(mag(Sv) > 0)) continue;
            const pmd::V3 nIn = toP((-1.0 / mag(Sv)) * Sv);
            for (int ei : st.ents)
                if (ei >= 0) entNormals[ei].push_back(nIn);
        }
        W.nodeGuard = [&W, &colOf, &entNormals, J](int p, pmd::V3 x) {
            const int e = colOf[p][0], k = colOf[p][1];
            if (e < 0) return true;
            const BlEntity& en = J->ent[e];
            double height = 0;
            for (int i = 1; i <= en.nmax; ++i) height += mag(J->startPos[en.lev[i]] - J->startPos[en.lev[i - 1]]);
            if (pmd::norm(x - toP(J->startPos[p])) > 0.9 * height) return false;
            for (int i : {k, k + 1})
            {
                if (i < 1 || i > en.nmax) continue;
                const pmd::V3 u = toP(J->startPos[en.lev[i]] - J->startPos[en.lev[i - 1]]);
                const pmd::V3 hi = en.lev[i] == p ? x : W.pts[en.lev[i]], lo = en.lev[i - 1] == p ? x : W.pts[en.lev[i - 1]];
                if (!(pmd::dot(hi - lo, u) >= 0.15 * pmd::dot(u, u))) return false;
                const pmd::V3 cur = W.pts[en.lev[i]] - W.pts[en.lev[i - 1]];
                for (const pmd::V3& n : entNormals[e])
                    if (pmd::dot(cur, n) > 0 && !(pmd::dot(hi - lo, n) > 0)) return false;
            }
            return true;
        };
    }
    pmd::Lcg gen(s.perturbSeed);
    pmd::SmoothStats tot;
    const double Jsel = 1.0 - s.smoothQuality;
    const double J0 = W.worstAll();
    long below0 = 0, below1 = 0;
    for (int c = 0; c < W.nCells; ++c) below0 += W.cellJkept(c) > Jsel;
    tSetup.done();
    ScopedTimer tPass("smoothing: passes");
    for (int pass = 0; pass < s.smoothPasses; ++pass)
    {
        pmd::SmoothStats st;
        W.smoothNodes(movable, Jsel, s.smoothTarget, s.smoothPerturb, s.perturbK, s.perturbTries, gen, st);
        tot.nodes += st.nodes, tot.targetAccepted += st.targetAccepted, tot.targetRejected += st.targetRejected;
        tot.perturbCandidates += st.perturbCandidates, tot.perturbAccepted += st.perturbAccepted, tot.perturbRejected += st.perturbRejected;
        if (!st.targetAccepted && !st.perturbAccepted) break;
    }
    tPass.done();
    for (int c = 0; c < W.nCells; ++c) below1 += W.cellJkept(c) > Jsel;
    std::printf("[SMOOTH] hedef_arama=%s (10 ornek) pertubasyon=%s (K=%g, deneme=%d, tohum=%ld) secim: Q<%g; dugum=%ld; hedef kabul=%ld ret=%ld; pertubasyon aday=%ld "
                "kabul=%ld ret=%ld; en kotu J=1-Q %.6g -> %.6g; secili hucre %ld -> %ld\n",
                s.smoothTarget ? "acik" : "kapali", s.smoothPerturb ? "acik" : "kapali", s.perturbK, s.perturbTries, s.perturbSeed, s.smoothQuality, tot.nodes,
                tot.targetAccepted, tot.targetRejected, tot.perturbCandidates, tot.perturbAccepted, tot.perturbRejected, J0, W.worstAll(), below0, below1);
    const long moved = tot.targetAccepted + tot.perturbAccepted;
    if (lent) lent->reclaim(W, pm.pts); // pm.pts = W.pts; the tracker's 'seen' = the positions before
    else if (moved)
        for (size_t i = 0; i < pm.pts.size(); ++i) pm.pts[i] = fromP(W.pts[i]);
    return moved;
}
// (c) path correction and (d) transition projection of the layer columns (BL-first).  Returns the moved nodes.
static long dualSmoothLayers(PolyMesh& pm, const Config& cfg, const BlJoin& J, const std::vector<char>& blProtected)
{
    ScopedTimer timer_("smoothing: layer path / transition");
    const pmd::Settings& s = cfg.dual;
    pmd::Work W = dualWork(pm, s.signedCentre);
    std::vector<char> topCap;
    dualPrisms(pm, J, W, &topCap);
    W.build();
    std::vector<char> movable(pm.pts.size(), 1);
    for (int f = pm.nInternal(); f < int(pm.faces.size()); ++f)
        for (int v : pm.faces[f]) movable[v] = 0;
    for (size_t v = 0; v < movable.size() && v < blProtected.size(); ++v)
        if (blProtected[v]) movable[v] = 0;
    std::vector<std::vector<int>> cols;
    for (auto& e : J.ent)
    {
        if (e.lev.empty() || e.lev[0] < 0 || e.nmax < 1) continue;
        cols.emplace_back(e.lev.begin(), e.lev.begin() + e.nmax + 1);
    }
    pmd::BlSmoothStats st;
    long nAbove = 0;
    for (int c = 0; c < W.nCells; ++c) nAbove += W.cellJ(c) > s.blBad;
    if (s.blPath) W.blPathCorrect(cols, movable, s.blBad, st);
    if (s.blTransition) W.blTransitionProject(cols, movable, topCap, s.blBad, s.blTangent, st);
    long nAbove1 = 0;
    for (int c = 0; c < W.nCells; ++c) nAbove1 += W.cellJ(c) > s.blBad;
    std::printf("[SMOOTH] katman: J>%g hucre %ld -> %ld; yol_duzeltme=%s denenen=%ld kabul=%ld geri_alinan=%ld kosul_disi=%ld basarili_tur=%ld; gecis_izdusumu=%s "
                "denenen=%ld kabul=%ld geri_alinan=%ld sifir_normal=%ld; teget_dali(n.d<%g) denenen=%ld kabul=%ld geri_alinan=%ld\n",
                s.blBad, nAbove, nAbove1, s.blPath ? "acik" : "kapali", st.pathTried, st.pathAccepted, st.pathUndone, st.pathNotApplicable, st.passes,
                s.blTransition ? "acik" : "kapali", st.projTried, st.projAccepted, st.projReverted, st.projZeroNormal, s.blTangent, st.tangentTried,
                st.tangentAccepted, st.tangentReverted);
    const long moved = st.pathAccepted + st.projAccepted + st.tangentAccepted;
    if (moved)
        for (size_t i = 0; i < pm.pts.size(); ++i) pm.pts[i] = fromP(W.pts[i]);
    return moved;
}

// ------------------------------------------------------------------------------------------------ stages
static long dualScore(const Quality& q) { return 1000L * (q.negVol + q.negPyr) + q.nBadCells; }

// Cleanup stage: candidates -> gated merges -> global check.  The result replaces 'mesh' only when the mesh is
// still closed and ordered, has no more invalid cells / faces than before and no more cells beyond the quality
// limits; otherwise the previous mesh is kept (whole-stage rollback).  q: quality of the mesh on return (computed
// here when the stage ran).  J / blProtected: layer structure of a joined BL-first mesh (remapped on success).
// trackOut (optional): receives the incremental check (QualityTracker) of the new mesh when the stage changed it -
// the check of the trial mesh is then made with it (make() = checkQuality) and the caller goes on with it.
// qKnown: q already is checkQuality(mesh) with the limits of cfg (the caller has just computed it for this very mesh):
// the check at the start is not repeated.
static bool dualCleanupStage(PolyMesh& mesh, Quality& q, const Config& cfg, BlJoin* J, std::vector<char>* blProtected,
                             std::unique_ptr<QualityTracker>* trackOut = nullptr, bool qKnown = false)
{
    if (!cfg.dual.edgeMerge && !cfg.dual.smallFace) return false;
    Vec3 lo{1e300, 1e300, 1e300}, hi{-1e300, -1e300, -1e300};
    for (auto& p : mesh.pts)
        lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)}, hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)};
    const double Lmin = std::min({hi.x - lo.x, hi.y - lo.y, hi.z - lo.z});
    if (qKnown && std::getenv("PM_VERIFY") && !sameQuality(q, checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness)))
        throw std::runtime_error("PM_VERIFY: dualCleanupStage: the quality handed in is not that of the mesh");
    // q0: the quality before, held in the caller's q until a result is accepted (no second copy of its per-cell /
    // per-face arrays; q is assigned only at the accepted result, after the last use of q0)
    if (!qKnown) q = checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness);
    const Quality& q0 = q;
    if (!cfg.diagLight) dualRatioReport(mesh, "once");
    PolyMesh trial;
    std::vector<int> newId;
    // cleanupPartial (class B, on by default; off: the whole-stage rollback of v24): when the global check rejects the result, the cells that it made
    // worse (beyond the limits or invalid now, not before) and their face neighbours are blocked - no merge may touch
    // them - and the cleanup is made again from the same mesh; at most 3 such rounds.  Cell ids are kept by the
    // cleanup (only faces / points merge), so the cells can be compared one to one.
    std::vector<char> blocked;
    long nBlocked = 0;
    DualCleanupReuse reuse; // what a second round on the same mesh takes over from the first
    for (int round = 0;; ++round)
    {
        TrackerSeed seed; // with trackOut: the lists / geometry of the cleaned mesh for its tracker
        if (!dualCleanup(mesh, cfg, J ? &J->fixedPts : nullptr, J, Lmin, trial, newId, blocked.empty() ? nullptr : &blocked, &nBlocked,
                         cfg.dual.cleanupPartial ? &reuse : nullptr, trackOut ? &seed : nullptr))
        {
            std::printf("[TOPO] sonuc: degisiklik yok (uygulanabilir aday yok)\n");
            return false;
        }
        // with trackOut the candidate is checked in place ('mesh' and 'trial' swapped; swapped back when rejected)
        if (trackOut)
        {
            // lean: only what the check (make) reads; the rest once the previous mesh is released (below)
            std::swap(mesh, trial), trackOut->reset(new QualityTracker(mesh, cfg.maxNonOrtho, cfg.maxSkewness, &seed, true));
            if (std::getenv("PM_VERIFY")) (*trackOut)->complete(), dualVerifyTracker(**trackOut, mesh, "cleaned mesh");
        }
        PolyMesh& cand = trackOut ? mesh : trial;
        const PolyMesh& prevMesh = trackOut ? trial : mesh;
        const Quality qt = trackOut ? (*trackOut)->make() : checkQuality(trial, cfg.maxNonOrtho, cfg.maxSkewness);
        const bool ok = qt.openMax < 1e-9 && qt.orderErr == 0 && qt.negVol + qt.negPyr <= q0.negVol + q0.negPyr && dualScore(qt) <= dualScore(q0) &&
                        std::abs(qt.vTot - q0.vTot) <= 1e-9 * std::abs(q0.vTot);
        std::printf("[TOPO] sonuc: nokta %zu -> %zu, yuz %zu -> %zu, hucre %d -> %d; gecersiz %d -> %d, sinir disi hucre %d -> %d, hacim farki %.2e, aciklik %.1e: %s\n",
                    prevMesh.pts.size(), cand.pts.size(), prevMesh.faces.size(), cand.faces.size(), prevMesh.nCells, cand.nCells, q0.negVol + q0.negPyr,
                    qt.negVol + qt.negPyr, q0.nBadCells, qt.nBadCells, std::abs(qt.vTot - q0.vTot) / std::max(std::abs(q0.vTot), 1e-300), qt.openMax,
                    ok ? "kabul" : "GERI ALINDI (onceki ag korundu)");
        if (ok)
        {
            if (round > 0)
                std::printf("[TOPO] kismi_kabul tur=%d engellenen_hucre=%ld engellenen_islem=%ld (sonuc yukaridaki satir)\n", round,
                            long(std::count(blocked.begin(), blocked.end(), 1)), nBlocked);
            q = qt;
            break;
        }
        // offending cells of the rejected result
        long nNew = 0;
        if (cfg.dual.cleanupPartial && round < 3 && cand.nCells == prevMesh.nCells && qt.bad.size() == q0.bad.size() && qt.openMax < 1e-9 && qt.orderErr == 0)
        {
            if (blocked.empty()) blocked.assign(prevMesh.nCells, 0);
            std::vector<char> off(prevMesh.nCells, 0);
            for (int c = 0; c < prevMesh.nCells; ++c)
                if (qt.bad[c] && !q0.bad[c]) off[c] = 1;
            // the neighbours too (their centres enter the non-orthogonality / skewness of the shared faces)
            for (int f = 0; f < prevMesh.nInternal(); ++f)
            {
                const int o = prevMesh.owner[f], n = prevMesh.neigh[f];
                if (off[o] == 1 || off[n] == 1)
                    for (int c : {o, n})
                        if (!blocked[c]) blocked[c] = 1, ++nNew;
            }
            for (int c = 0; c < prevMesh.nCells; ++c)
                if (off[c] && !blocked[c]) blocked[c] = 1, ++nNew;
        }
        if (trackOut) trackOut->reset(), std::swap(mesh, trial);
        // Memory: the rejected mesh is not read again; released before the next round builds its working copy (it
        // was alive through the whole second cleanup: the high-water mark of the run when a round is repeated)
        trial = PolyMesh();
        if (!nNew) return false;
        std::printf("[TOPO] kismi_kabul tur=%d: kotulesen hucreler ve komsulari engellendi (%ld yeni hucre), temizlik yeniden\n", round + 1, nNew);
    }
    if (J)
    {
        std::vector<char> dummy;
        dualRemapJoin(*J, newId, (trackOut ? mesh : trial).pts.size(), blProtected ? *blProtected : dummy);
    }
    if (!trackOut) mesh = std::move(trial);
    else trial = PolyMesh(), (*trackOut)->complete(); // the previous mesh released, then the rest of the tracker
    if (!cfg.diagLight) dualRatioReport(mesh, "sonra");
    return true;
}

// Smoothing stage (positions only).  layers = true: (c) path correction and (d) transition projection of the layer
// columns; false: (a) target search and (b) perturbation.  Kept only when the mesh has no more invalid cells and no
// more cells beyond the limits than before, the decomposition-tet count stays within the tolerance of the existing
// polish, every layer column still passes the column validation and the worst orthogonal quality did not drop;
// otherwise all positions are put back.
// live (optional): the incremental check of 'mesh' (QualityTracker), used for the checks instead of full sweeps; for
// the node smoothing it is lent to the working mesh (SmoothLend: no second copy of the adjacency and geometry) and
// synchronised around the moved nodes afterwards (make() / orthoCells give the values of checkQuality /
// orthogonalQuality bit for bit).  The caller goes on with it (synchronised by its next use, also after a rollback).
static bool dualSmoothStage(PolyMesh& mesh, Quality& q, const Config& cfg, BlJoin* J, std::vector<char>* blProtected, bool layers,
                            QualityTracker* live = nullptr)
{
    const pmd::Settings& s = cfg.dual;
    if (layers ? !(s.blPath || s.blTransition) || !J : !(s.smoothTarget || s.smoothPerturb)) return false;
    // The positions to put back when the result is rejected.  Node smoothing with the tracker: after the loan the
    // tracker's 'seen' holds the positions before the smoothing (SmoothLend::reclaim), so only the moved points are
    // kept (taken before the tracker is synchronised below) instead of a copy of all points.
    const bool sparseKeep = live && !layers;
    std::vector<Vec3> keep;
    std::vector<std::pair<int, Vec3>> keepMoved;
    if (!sparseKeep) keep = mesh.pts;
    const OrthoQuality o0 = live ? orthogonalQuality(*live, false) : orthogonalQuality(mesh);
    const long moved = layers ? dualSmoothLayers(mesh, cfg, *J, *blProtected) : dualSmoothNodes(mesh, cfg, blProtected, J, live);
    if (!moved) return false;
    if (sparseKeep)
    {
        if (live->seen.size() != mesh.pts.size()) throw std::logic_error("dualSmoothStage: the tracker does not hold the positions before the smoothing");
        for (size_t p = 0; p < mesh.pts.size(); ++p)
            if (std::memcmp(&mesh.pts[p], &live->seen[p], sizeof(Vec3)) != 0) keepMoved.push_back({int(p), live->seen[p]});
    }
    const Quality qt = live ? checkQuality(*live, cfg.maxNonOrtho, cfg.maxSkewness) : checkQuality(mesh, cfg.maxNonOrtho, cfg.maxSkewness);
    const OrthoQuality o1 = live ? orthogonalQuality(*live, false) : orthogonalQuality(mesh);
    if (live && !layers && std::getenv("PM_VERIFY")) dualVerifyTracker(*live, mesh, "node smoothing (lent)"); // self-check
    long colBad = 0;
    if (J && blProtected)
    {
        std::vector<char> prot = *blProtected;
        colBad = blValidateColumns(*J, mesh, prot, true);
    }
    const bool ok = dualScore(qt) <= dualScore(q) && qt.nFaceTet <= q.nFaceTet + q.nFaceTet / 4 + 20 && colBad == 0 && o1.below01 <= o0.below01 &&
                    o1.min >= o0.min - 1e-12;
    std::printf("[SMOOTH] sonuc(%s): tasinan dugum %ld; ortogonal kalite min %.6g -> %.6g, 0.10 alti %ld -> %ld, 0.20 alti %ld -> %ld; sinir disi hucre %d -> %d, "
                "gecersiz %d -> %d, ayrisim teti kotu yuz %d -> %d, sutun dogrulamasinda kalan %ld: %s\n",
                layers ? "katman" : "dugum", moved, o0.min, o1.min, o0.below01, o1.below01, o0.below02, o1.below02, q.nBadCells, qt.nBadCells, q.negVol + q.negPyr,
                qt.negVol + qt.negPyr, q.nFaceTet, qt.nFaceTet, colBad, ok ? "kabul" : "GERI ALINDI");
    if (!ok)
    {
        if (sparseKeep)
            for (const auto& [p, x] : keepMoved) mesh.pts[size_t(p)] = x;
        else mesh.pts = keep;
        return false;
    }
    q = qt;
    return true;
}

// final report lines of this module (after [POLYQ])
static void dualFinalReport(const PolyMesh& mesh, const Config& cfg, double oqMin, long oqBelow01)
{
    std::printf("[OQ] tanim=min_yuz(q1,q2) q1=A.d_f/(|A||d_f|) q2=A.d_n/(|A||d_n|) A=hucreden_disa_alan_vektoru d_f=yuz_merkezi-hucre_merkezi "
                "d_n=komsu_merkezi-hucre_merkezi yon=high kapsam=tum_hucreler sinir_yuzu=yalniz_q1 cyclic_yuz=yalniz_q1 baffle=yok sifir_payda=0_sayilir "
                "yuz_merkezi=%s min=%.6g esik=0.1 esik_alti=%ld\n", cfg.dual.signedCentre ? "isaretli" : "openfoam", oqMin, oqBelow01);
    if (cfg.diagLight) return;
    dualRatioReport(mesh, "son");
    dualFaceGeomReport(mesh, cfg.dual.signedCentre);
}

#endif
