// pm_surfhost.hpp - Gmsh side of the surface size field of the final surface pass (algorithms: pm_surf.hpp)
// Included by polyMesher.cpp after Config / Vec3 / CadFace / Patch.  Labels [KOD] [MAT] [HIP] [TERCIH] as in pm_surf.hpp.
//
// buildSurfField() runs between the two surface passes:
//   carrier   = first-pass nodes, triangles (CAD face), curve segments (CAD curve), periodic node pairs
//   curvature = CAD principal curvatures at the carrier nodes of every non-plane face + curvature of every CAD curve,
//               turned into a size by the chord relation with cfg curvatureAngle            (cfg surfaceCurvature)
//   faceSize  = user size of a patch on the nodes of its faces                              (faceSizing local)
//   proximity = fluid-side ray to the true opposite wall, h = D / gapCells                  (cfg gapCells)
//   width     = narrow face width / narrowFaceCells                                         (cfg narrowFaceCells)
//   need      = min of the enabled sources clipped to [minSize, maxSize]; then the in-face growth limit along the
//               carrier graph (cfg surfaceGrowth)
// The log lines start with "[SURF]".
#ifndef PM_SURFHOST_HPP
#define PM_SURFHOST_HPP

struct SurfField
{
    bool active = false;
    pmsf::Carrier car;
    std::vector<double> h; // final nodal target length (after the growth limit)
    // diagnostics kept for the run record / surface VTK
    std::vector<double> hCurv, hProx, hWidth, nodeGapD;
    long nCurvNodes = 0, nCurvBelowMin = 0, nProxNodes = 0, nProxHmin = 0, nWidthNodes = 0, nWidthHmin = 0;
    double eval(int dim, int tag, double x, double y, double z) const { return car.eval(h, dim, tag, {x, y, z}); }
};

static inline pmsf::V3 toS(const Vec3& p) { return {p.x, p.y, p.z}; }

// id: Gmsh node tag -> index into sPts (first-pass nodes).  patchOfFace / wallFace: by CAD face tag.
static void buildSurfField(SurfField& S, const Config& cfg, const std::vector<CadFace>& faces, const std::vector<Patch>& patches,
                           const std::vector<std::pair<int, int>>& periodicFaces, const std::unordered_map<std::size_t, int>& id,
                           const std::vector<Vec3>& sPts, const std::map<int, double>& userFaceSize, double diag)
{
    using namespace pmsf;
    Carrier& C = S.car;
    const size_t n = sPts.size();
    C.x.resize(n);
    for (size_t i = 0; i < n; ++i) C.x[i] = toS(sPts[i]);
    const double theta = cfg.curvatureAngle * 3.14159265358979323846 / 180.0;
    std::vector<double> need(n, kNone);
    S.hCurv.assign(n, kNone);
    std::vector<char> onBoundary(n, 0);
    // ---- carrier triangles + curvature of the faces
    for (auto& f : faces)
    {
        std::vector<std::size_t> et, en;
        pm::kern::store().getElementsByType(2, et, en, f.tag);
        std::vector<int> fn;
        for (size_t i = 0; i + 2 < en.size(); i += 3)
        {
            const int a = id.at(en[i]), b = id.at(en[i + 1]), c = id.at(en[i + 2]);
            C.tri.push_back({a, b, c}), C.triFace.push_back(f.tag);
            fn.push_back(a), fn.push_back(b), fn.push_back(c);
        }
        std::sort(fn.begin(), fn.end());
        fn.erase(std::unique(fn.begin(), fn.end()), fn.end());
        auto us = userFaceSize.find(f.tag);
        if (us != userFaceSize.end())
            for (int i : fn) need[i] = std::min(need[i], us->second);
        if (!cfg.surfCurvature || f.type == "Plane" || fn.empty()) continue;
        std::vector<double> xyz, uv, kMax, kMin, dMax, dMin;
        for (int i : fn) xyz.push_back(sPts[i].x), xyz.push_back(sPts[i].y), xyz.push_back(sPts[i].z);
        try
        {
            if (cfg.cadFastParam)
            {
                // the mesher's own (u, v) of the nodes inside the face; only the nodes on its curves are projected
                // (the projection is the expensive part on large B-spline faces: CRM 1158 s)
                std::vector<std::size_t> nt;
                std::vector<double> nc, np;
                pm::kern::store().getNodes(nt, nc, np, 2, f.tag, false, true);
                std::unordered_map<int, std::pair<double, double>> own;
                if (np.size() == 2 * nt.size())
                    for (size_t k = 0; k < nt.size(); ++k)
                    {
                        auto it = id.find(nt[k]);
                        if (it != id.end()) own[it->second] = {np[2 * k], np[2 * k + 1]};
                    }
                std::vector<double> rest, restUv;
                for (int i : fn)
                    if (!own.count(i)) rest.push_back(sPts[i].x), rest.push_back(sPts[i].y), rest.push_back(sPts[i].z);
                if (!rest.empty()) pm::kern::geom().getParametrization(2, f.tag, rest, restUv);
                size_t r = 0;
                for (int i : fn)
                {
                    auto it = own.find(i);
                    if (it != own.end()) uv.push_back(it->second.first), uv.push_back(it->second.second);
                    else uv.push_back(restUv.at(2 * r)), uv.push_back(restUv.at(2 * r + 1)), ++r;
                }
            }
            else pm::kern::geom().getParametrization(2, f.tag, xyz, uv);
            pm::kern::geom().getPrincipalCurvatures(f.tag, uv, kMax, kMin, dMax, dMin);
        }
        catch (...)
        {
            surfLog("[SURF] uyari yuz %d: egrilik sorgusu basarisiz, bu yuzde egrilik kaynagi yok\n", f.tag);
            continue;
        }
        for (size_t k = 0; k < fn.size() && k < kMax.size(); ++k)
        {
            const double kk = std::max(std::abs(kMax[k]), std::abs(kMin[k]));
            if (!std::isfinite(kk) || kk * diag < 1e-9) continue; // flat at the scale of the model
            S.hCurv[fn[k]] = std::min(S.hCurv[fn[k]], curvatureSize(kk, theta));
        }
    }
    // ---- carrier segments + curvature of the curves
    pm::kern::vectorpair curves;
    pm::kern::geom().getEntities(curves, 1);
    for (auto& [d, ct] : curves)
    {
        std::vector<std::size_t> et, en;
        pm::kern::store().getElementsByType(1, et, en, ct);
        for (size_t i = 0; i + 1 < en.size(); i += 2)
        {
            auto ia = id.find(en[i]), ib = id.find(en[i + 1]);
            if (ia == id.end() || ib == id.end()) continue;
            C.seg.push_back({ia->second, ib->second}), C.segCurve.push_back(ct);
            onBoundary[ia->second] = onBoundary[ib->second] = 1;
        }
        if (!cfg.surfCurvature) continue;
        std::vector<std::size_t> nt;
        std::vector<double> co, par, kk;
        pm::kern::store().getNodes(nt, co, par, 1, ct, false, true);
        if (nt.empty() || par.size() != nt.size()) continue;
        try
        {
            pm::kern::geom().getCurvature(1, ct, par, kk);
        }
        catch (...)
        {
            continue;
        }
        double kEnd[2] = {0, 0}; // end points take the curvature of the nearest interior node of the curve
        double tLo = 1e300, tHi = -1e300;
        for (size_t k = 0; k < nt.size() && k < kk.size(); ++k)
        {
            auto it = id.find(nt[k]);
            if (it == id.end() || !std::isfinite(kk[k])) continue;
            if (par[k] < tLo) tLo = par[k], kEnd[0] = kk[k];
            if (par[k] > tHi) tHi = par[k], kEnd[1] = kk[k];
            if (std::abs(kk[k]) * diag < 1e-9) continue;
            S.hCurv[it->second] = std::min(S.hCurv[it->second], curvatureSize(kk[k], theta));
        }
        pm::kern::vectorpair ends;
        pm::kern::geom().getBoundary({{1, ct}}, ends, false, false, false);
        std::vector<double> lo, hi;
        pm::kern::geom().getParametrizationBounds(1, ct, lo, hi);
        for (auto& [d0, vt] : ends)
        {
            std::vector<std::size_t> vn;
            std::vector<double> vc, vp;
            pm::kern::store().getNodes(vn, vc, vp, 0, vt, false, false);
            if (vn.empty() || !id.count(vn[0]) || lo.empty()) continue;
            std::vector<double> pv;
            try
            {
                pm::kern::geom().getParametrization(1, ct, vc, pv);
            }
            catch (...)
            {
                continue;
            }
            if (pv.empty()) continue;
            const double kv = std::abs(pv[0] - lo[0]) <= std::abs(pv[0] - hi[0]) ? kEnd[0] : kEnd[1];
            if (std::abs(kv) * diag >= 1e-9) S.hCurv[id.at(vn[0])] = std::min(S.hCurv[id.at(vn[0])], curvatureSize(kv, theta));
        }
    }
    // ---- periodic node pairs (zero-length links: both sides get the same value)
    {
        std::set<std::pair<int, int>> ents; // (dim, tag) of both sides and their curves
        for (auto& [a, b] : periodicFaces)
            for (int t : {a, b})
            {
                ents.insert({2, t});
                pm::kern::vectorpair bnd;
                pm::kern::geom().getBoundary({{2, t}}, bnd, false, false, false);
                for (auto& [d1, c1] : bnd) ents.insert({1, std::abs(c1)});
            }
        std::set<std::pair<int, int>> links;
        for (auto& [d, t] : ents)
        {
            int master = -1;
            std::vector<std::size_t> nt, ntm;
            std::vector<double> aff;
            try
            {
                pm::kern::store().getPeriodicNodes(d, t, master, nt, ntm, aff, false);
            }
            catch (...)
            {
                continue;
            }
            for (size_t k = 0; k < nt.size() && k < ntm.size(); ++k)
            {
                auto ia = id.find(nt[k]), ib = id.find(ntm[k]);
                if (ia != id.end() && ib != id.end() && ia->second != ib->second) links.insert(std::minmax(ia->second, ib->second));
            }
        }
        C.link.assign(links.begin(), links.end());
        if (!periodicFaces.empty()) surfLog("[SURF] periyodik dugum_cifti=%zu (iki yan ayni boyutu alir)\n", C.link.size());
    }
    C.finish();
    // ---- curvature source
    if (cfg.surfCurvature)
    {
        double lo = kNone, hi = 0;
        for (size_t i = 0; i < n; ++i)
            if (S.hCurv[i] < kNone)
            {
                ++S.nCurvNodes;
                if (S.hCurv[i] < cfg.minSize) ++S.nCurvBelowMin;
                lo = std::min(lo, S.hCurv[i]), hi = std::max(hi, S.hCurv[i]);
                need[i] = std::min(need[i], S.hCurv[i]);
            }
        surfLog("[SURF] egrilik kaynak=CAD_ana_egrilik aci=%.6g derece (h = 2 sin(aci/2) / kappa_max) dugum=%ld / %zu h_istek=%.4g..%.4g "
                    "minSize_altinda=%ld (minSize'a yukseltildi)\n", cfg.curvatureAngle, S.nCurvNodes, n, S.nCurvNodes ? lo : 0.0, hi, S.nCurvBelowMin);
    }
    // ---- proximity
    S.hProx.assign(n, kNone), S.nodeGapD.assign(n, kNone);
    if (cfg.gapCells > 0)
    {
        std::map<int, int> facePatch;
        for (auto& f : faces) facePatch[f.tag] = f.patch;
        std::set<int> scope;
        for (auto& nm : cfg.gapPatches)
            for (size_t p = 0; p < patches.size(); ++p)
                if (patches[p].name == nm) scope.insert(int(p));
        TriBvh bvh;
        bvh.build(C.x, C.tri);
        const std::map<int, int> sign = fluidSideSigns(C, bvh);
        std::vector<char> wall(C.tri.size(), 0), src(C.tri.size(), 0);
        for (size_t t = 0; t < C.tri.size(); ++t)
        {
            const int p = facePatch[C.triFace[t]];
            wall[t] = p >= 0 && patches[p].type == "wall";
            src[t] = wall[t] && (scope.empty() || scope.count(p));
        }
        ProxOptions o;
        o.cells = cfg.gapCells, o.cosAngle = std::cos(cfg.gapAngle * 3.14159265358979323846 / 180.0), o.hMin = cfg.minSize;
        o.dMax = cfg.gapCells * cfg.maxSize; // beyond this D / N > maxSize: no effect on the size
        const ProxResult r = proximity(C, bvh, sign, src, wall, o);
        S.hProx = r.hNode, S.nodeGapD = r.nodeD;
        S.nProxNodes = r.nodesRequested, S.nProxHmin = r.nodesHminBound;
        long below = 0;
        for (size_t i = 0; i < n; ++i)
            if (r.hNode[i] < kNone) need[i] = std::min(need[i], r.hNode[i]), below += r.hNode[i] < cfg.maxSize;
        surfLog("[SURF] yakinlik N=%.6g aci=%.6g kapsam=%s kaynak_ucgen=%ld | karsi_duvar=%ld egik=%ld acik_sinir=%ld isabet_yok=%ld gecersiz=%ld | "
                    "istek_dugum=%ld D_min=%.6g\n", cfg.gapCells, cfg.gapAngle, scope.empty() ? "butun_duvarlar" : "secili_yamalar", r.nSource,
                    r.nClass[PROX_OPPOSITE], r.nClass[PROX_OBLIQUE], r.nClass[PROX_OPEN], r.nClass[PROX_NONE], r.nClass[PROX_INVALID], r.nodesRequested,
                    r.dMin < kNone ? r.dMin : 0.0);
        if (r.nodesHminBound)
            surfLog("[SURF] yakinlik h_min_engeli dugum=%ld: D / N < minSize (%.6g); N=%.6g hucre SAGLANAMAZ, bu dugumlerde en az D / minSize = %.3g "
                        "boyut (minSize kucultulmedikce)\n", r.nodesHminBound, cfg.minSize, cfg.gapCells, r.cellsAtHminMin);
        else
            surfLog("[SURF] yakinlik h_min_engeli dugum=0\n");
    }
    // ---- narrow face width
    S.hWidth.assign(n, kNone);
    std::vector<double> wNode; // narrowFaceSpread: local width of the spanning-triangle nodes
    if (cfg.narrowFaceCells > 0)
    {
        const WidthResult r = narrowWidth(C, onBoundary, cfg.narrowFaceCells, cfg.minSize);
        S.hWidth = r.hNode, S.nWidthNodes = r.nodesRequested, S.nWidthHmin = r.nodesHminBound;
        if (cfg.narrowSpread > 0) wNode = r.wNode; // narrowFaceSpread: the width becomes a band source after the growth limit
        else
            for (size_t i = 0; i < n; ++i)
                if (r.hNode[i] < kNone) need[i] = std::min(need[i], r.hNode[i]);
        surfLog("[SURF] dar_yuz N=%.6g yuzu_kateden_ucgen=%ld istek_dugum=%ld genislik_min=%.6g h_min_engeli_dugum=%ld (genislik / N < minSize)\n",
                    cfg.narrowFaceCells, r.nTri, r.nodesRequested, r.wMin < kNone ? r.wMin : 0.0, r.nodesHminBound);
    }
    // ---- combination [TERCIH]: minimum of the requests, clipped to [minSize, maxSize]; then the in-face growth limit
    long raised = 0;
    for (size_t i = 0; i < n; ++i)
    {
        if (need[i] < cfg.minSize) ++raised;
        // intermediate requests: minSize also with boiBelowMinSize (inside a BOI below minSize the size callback's
        // min(lc_BOI, .) and local floor give the BOI size whatever this clamp is; see SizeFloor in polyMesher.cpp)
        need[i] = std::max(cfg.minSize, std::min(cfg.maxSize, need[i]));
    }
    S.h = need;
    if (cfg.surfGrowth >= 1)
    {
        const GrowthReport g = limitGrowth(C, S.h, cfg.surfGrowth - 1.0);
        surfLog("[SURF] yuz_ici_buyume g=%.6g (uzunluk orani; alfa=%.6g / birim uzunluk, yuzey grafi uzerinden) azaltilan_dugum=%ld "
                    "egim_maks once=%.4g sonra=%.4g alfa_ustu_kenar_once=%ld\n", cfg.surfGrowth, cfg.surfGrowth - 1.0, g.reduced, g.maxSlopeBefore,
                    g.maxSlopeAfter, g.edgesAbove);
    }
    else
        surfLog("[SURF] yuz_ici_buyume kapali (surfaceGrowth off): istekler oldugu gibi, yuz icinde gecis siniri yok\n");
    if (!wNode.empty())
    {
        // narrowFaceSpread (pm_surf.hpp narrowBand): the narrow-face size stays on the strip and its curves and returns
        // to the surrounding size within narrowFaceSpread elements on the neighbouring faces
        const double gBase = cfg.surfGrowth >= 1 ? cfg.surfGrowth : 1.0;
        const BandResult b = narrowBand(C, S.h, wNode, cfg.narrowFaceCells, cfg.narrowAspect, cfg.narrowSpread, gBase, cfg.narrowMaxGrowth, cfg.minSize);
        surfLog("[SURF] dar_yuz_yayilma hucre=%d en_boy=%.6g g_maks=%.6g kaynak_dugum=%ld en_boy_ile=%ld h_serit=%.4g..%.4g g_kaynak=%.4g..%.4g "
                    "kuculen_dugum=%ld (serit boyutu seritte ve egrilerinde; komsu yuzde %d hucrede cevre boyutuna doner)\n", cfg.narrowSpread,
                    cfg.narrowAspect, cfg.narrowMaxGrowth, b.sources, b.aspectNodes, b.sources ? b.hsMin : 0.0, b.hsMax, b.sources ? b.gMin : 0.0, b.gMax,
                    b.reduced, cfg.narrowSpread);
    }
    double lo = kNone, hi = 0;
    for (double v : S.h) lo = std::min(lo, v), hi = std::max(hi, v);
    surfLog("[SURF] alan dugum=%zu ucgen=%zu egri_parcasi=%zu h=%.4g..%.4g minSize_altindaki_istek=%ld (yukseltildi, sessiz degil)\n", n,
                C.tri.size(), C.seg.size(), n ? lo : 0.0, hi, raised);
    S.active = true;
}

// ---------------------------------------------------------------------------------------------------------------
// CAD-constrained node regularisation of the FINAL surface triangles, before the boundary layer (pm_surf.hpp
// improveSurface).  Reads the Gmsh surface mesh, moves nodes with gmsh::model::mesh::setNode; the connectivity is not
// changed (no swap / split / collapse: see docs/yuzey_iyilestirme.md for the measured reason).  Nodes of periodic
// faces and of their curves are frozen, so the two sides of a periodic pair stay images of each other.
static void improveSurfaceMesh(const Config& cfg, const std::vector<CadFace>& faces, const std::vector<std::pair<int, int>>& periodicFaces)
{
    using namespace pmsf;
    ScopedTimer timer_("surface improvement (CAD-constrained)");
    std::vector<std::size_t> tagOf;
    std::unordered_map<std::size_t, int> id;
    std::vector<V3> x;
    std::vector<int> nodeDim, nodeTag;
    for (int dim = 0; dim <= 2; ++dim)
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        for (auto& [d, t] : ents)
        {
            std::vector<std::size_t> nt;
            std::vector<double> c, p;
            pm::kern::store().getNodes(nt, c, p, dim, t, false, false);
            for (size_t i = 0; i < nt.size(); ++i)
            {
                if (id.count(nt[i])) continue;
                id[nt[i]] = int(tagOf.size());
                tagOf.push_back(nt[i]);
                x.push_back({c[3 * i], c[3 * i + 1], c[3 * i + 2]});
                nodeDim.push_back(dim), nodeTag.push_back(t);
            }
        }
    }
    std::vector<std::array<int, 3>> tri;
    std::vector<int> triFace;
    std::set<int> plane;
    for (auto& f : faces)
    {
        if (f.type == "Plane") plane.insert(f.tag);
        std::vector<std::size_t> et, en;
        pm::kern::store().getElementsByType(2, et, en, f.tag);
        for (size_t i = 0; i + 2 < en.size(); i += 3) tri.push_back({id.at(en[i]), id.at(en[i + 1]), id.at(en[i + 2])}), triFace.push_back(f.tag);
    }
    std::vector<std::array<int, 2>> seg;
    pm::kern::vectorpair curves;
    pm::kern::geom().getEntities(curves, 1);
    for (auto& [d, ct] : curves)
    {
        std::vector<std::size_t> et, en;
        pm::kern::store().getElementsByType(1, et, en, ct);
        for (size_t i = 0; i + 1 < en.size(); i += 2)
            if (id.count(en[i]) && id.count(en[i + 1])) seg.push_back({id.at(en[i]), id.at(en[i + 1])});
    }
    std::vector<char> frozen(x.size(), 0);
    for (auto& [a, b] : periodicFaces)
        for (int t : {a, b})
        {
            std::vector<std::size_t> nt;
            std::vector<double> c, p;
            pm::kern::store().getNodes(nt, c, p, 2, t, true, false);
            for (auto g : nt)
                if (id.count(g)) frozen[id[g]] = 1;
        }
    auto project = [](int dim, int tag, V3& p) {
        Vec3 q{p.x, p.y, p.z};
        if (!closestPoint(dim, tag, q)) return false;
        p = {q.x, q.y, q.z};
        return true;
    };
    auto deviation = [&](int face, const V3& p) {
        if (plane.count(face)) return -1.0;
        Vec3 q{p.x, p.y, p.z};
        if (!closestPoint(2, face, q)) return -1.0;
        return mag(q - Vec3{p.x, p.y, p.z});
    };
    ImproveOptions o;
    o.sweeps = cfg.surfImproveSweeps, o.minGain = cfg.surfImproveMinGain;
    const std::vector<V3> x0 = x;
    const ImproveReport r = improveSurface(x, tri, triFace, seg, nodeDim, nodeTag, frozen, project, deviation, o);
    long applied = 0;
    for (size_t i = 0; i < x.size(); ++i)
    {
        if (x[i].x == x0[i].x && x[i].y == x0[i].y && x[i].z == x0[i].z) continue;
        std::vector<double> par;
        try
        {
            pm::kern::geom().getParametrization(nodeDim[i], nodeTag[i], {x[i].x, x[i].y, x[i].z}, par);
        }
        catch (...)
        {
            par.clear();
        }
        pm::kern::store().setNode(tagOf[i], {x[i].x, x[i].y, x[i].z}, par);
        ++applied;
    }
    std::printf("[SURF] iyilestirme (BL oncesi, CAD kisitli dugum duzenleme) tur=%d aday=%ld tasinan=%ld (yuz_ici=%ld egri_ustu=%ld) dugum_degisen=%ld | "
                "geri_alinan: izdusum=%ld ters_donme=%ld sifir_alan=%ld kisa_kenar=%ld sapma=%ld kazanc_yok=%ld | sabit: kose=%ld periyodik=%ld\n",
                r.sweepsDone, r.candidates, r.moved, r.movedFace, r.movedCurve, applied, r.rejProjection, r.rejInverted, r.rejZeroArea, r.rejShortEdge,
                r.rejDeviation, r.rejNoGain, r.fixedVertex, r.frozen);
    std::printf("[SURF] iyilestirme ucgen_kalite q = 4 sqrt(3) A / sum l^2: min %.4f -> %.4f, p5 %.4f -> %.4f; en_buyuk_tasinma=%.4g\n", r.qMinBefore,
                r.qMinAfter, r.qP5Before, r.qP5After, r.maxMove);
}
#endif
