// pm_convexhost.hpp - runs pm_convex.hpp on polyMesher's final mesh (part of polyMesher.cpp, included after
// quality/finish.hpp).  Used where the Review15-20 engine did not take the concave cells away: it leaves periodic meshes
// and meshes with a frozen region interface alone and gives up as a whole when a few cells remain.
// Points of the layer cells, of the boundary and nothing else are fixed; no cell is added or removed, so the per-cell
// data (layer flags, columns) stays valid.  The result replaces the mesh only when no check of the final report is worse.
#ifndef PM_CONVEXHOST_HPP
#define PM_CONVEXHOST_HPP
#include "pm_convex.hpp"

namespace pcxhost
{
struct Status
{
    bool committed;
    std::string json;
};
// links: periodic pairs whose faces are matched one to one; pairFaces: merge pairs of periodic faces too
static Status run(PolyMesh& pm, Quality& q, const Config& cfg, const std::vector<PeriodicLink>& links, bool pairFaces, const BlJoin* join,
                  const std::vector<char>& cellIsBl)
{
    pcx::Stats st;
    auto finish = [&](const char* status, bool ok = false) {
        std::ostringstream s;
        s << "{\"status\":\"" << status << "\",\"concaveBefore\":" << st.before << ",\"concaveAfter\":" << st.after << ",\"over2degBefore\":" << st.severeBefore
          << ",\"over2degAfter\":" << st.severeAfter << ",\"mergedFaces\":" << st.merged << ",\"mergedPeriodicFaces\":" << st.mergedBoundary
          << ",\"movedPoints\":" << st.moved << "}";
        std::printf("[ICBUKEY] %s\n", s.str().c_str());
        return Status{ok, s.str()};
    };
    if (!cfg.concaveFix) return finish("disabled");
    if (!q.valid() || !pm.nInternal()) return finish("ineligible");
    ScopedTimer timer_("concave cells: face pairs + point motion");
    pcx::Options o;
    o.parallel = [](long n, const std::function<void(long, long)>& fn) {
        const int nt = ompThreadsFor(n, 32);
        const long parts = nt > 1 ? 16L * nt : 1;
#pragma omp parallel for num_threads(nt) schedule(dynamic, 1)
        for (long i = 0; i < parts; ++i) fn(pcx::blockStart(n, i, parts), pcx::blockStart(n, i + 1, parts));
    };
    pcx::Mesh m;
    m.nCells = pm.nCells, m.faces = pm.faces, m.owner = pm.owner, m.neigh = pm.neigh;
    m.pts.reserve(pm.pts.size());
    for (const Vec3& p : pm.pts) m.pts.push_back({p.x, p.y, p.z});
    for (const Patch& p : pm.patches) m.patchSize.push_back(p.size);
    const int nI = pm.nInternal(), nF = int(pm.faces.size());
    if (!links.empty())
    {
        m.partner.assign(size_t(nF - nI), -1), m.imageOf.assign(size_t(nF - nI), 0);
        for (const PeriodicLink& lk : links)
        {
            const Patch &A = pm.patches[lk.patchA], &B = pm.patches[lk.patchB];
            const Xform& T = lk.T; // A -> B: x' = R x + t; B -> A: x = R^T x' - R^T t
            const Vec3 b = T.rot(T.t, -1);
            m.image.push_back({T.R[0][0], T.R[1][0], T.R[2][0], -b.x, T.R[0][1], T.R[1][1], T.R[2][1], -b.y, T.R[0][2], T.R[1][2], T.R[2][2], -b.z});
            m.image.push_back({T.R[0][0], T.R[0][1], T.R[0][2], T.t.x, T.R[1][0], T.R[1][1], T.R[1][2], T.t.y, T.R[2][0], T.R[2][1], T.R[2][2], T.t.z});
            for (int i = 0; i < A.size; ++i)
            {
                m.partner[size_t(A.start + i - nI)] = B.start + i, m.imageOf[size_t(A.start + i - nI)] = int(m.image.size()) - 2;
                m.partner[size_t(B.start + i - nI)] = A.start + i, m.imageOf[size_t(B.start + i - nI)] = int(m.image.size()) - 1;
            }
        }
    }
    o.mergeCoupled = pairFaces;
    pcx::Geo g;
    pcx::geometry(m, g, o);
    pcx::count(m, g, o, st.before, st.severeBefore), st.after = st.before, st.severeAfter = st.severeBefore;
    if (!st.before) return finish("clean");
    pcx::mergePairs(m, g, o, st);
    std::vector<char> fixed(m.pts.size(), 0);
    for (size_t f = 0; f < m.owner.size(); ++f)
    {
        const bool in = f < m.neigh.size();
        if (in && !cellIsBl[size_t(m.owner[f])] && !cellIsBl[size_t(m.neigh[f])]) continue;
        for (int v : m.faces[f]) fixed[size_t(v)] = 1;
    }
    pcx::movePoints(m, g, o, fixed, st);
    if (!st.merged && !st.mergedBoundary && !st.moves) return finish("unchanged");
    pcx::count(m, g, o, st.after, st.severeAfter);
    PolyMesh t;
    t.nCells = pm.nCells, t.patches = pm.patches;
    int start = m.nInternal();
    for (size_t p = 0; p < t.patches.size(); ++p) t.patches[p].start = start, t.patches[p].size = m.patchSize[p], start += m.patchSize[p];
    t.pts.reserve(m.pts.size());
    for (const pcx::V& p : m.pts) t.pts.push_back({p.x, p.y, p.z});
    t.faces.swap(m.faces), t.owner.swap(m.owner), t.neigh.swap(m.neigh);
    const auto topo = ptc::boundaryTopo(int(t.faces.size()), t.nInternal(), int(t.pts.size()), t.nCells, t.owner.data(), t.neigh.data(),
                                        [&](int f) { return t.faces[f]; }, ompThreadsFor(long(t.faces.size()), 4000));
    if (topo.defects()) return finish("rollback-topology");
    std::vector<char> dummy;
    if (join && blValidateColumns(*join, t, dummy, true) > blValidateColumns(*join, pm, dummy, true)) return finish("rollback-layers");
    Quality qt = checkQuality(t, cfg.maxNonOrtho, cfg.maxSkewness);
    const ofc::Result a = unified::audit(pm, cfg), b = unified::audit(t, cfg);
    const OrthoQuality oa = orthogonalQuality(pm), ob = orthogonalQuality(t);
    std::printf("[ICBUKEY] concave cells %ld -> %ld, non-orthogonality max %.3f -> %.3f avg %.3f -> %.3f, skewness max %.3f -> %.3f, faces with poor "
                "decomposition tets %d -> %d, cell determinant below the limit %ld -> %ld, face weight below the limit %ld -> %ld, orthogonal quality min %.4f -> %.4f below 0.1: %ld -> %ld below 0.2: %ld -> %ld, faces %d -> %zu\n",
                a.nConcaveCells, b.nConcaveCells, q.nonOrthMax, qt.nonOrthMax, q.nonOrthAvg, qt.nonOrthAvg, q.skewMax, qt.skewMax, q.nFaceTet, qt.nFaceTet,
                a.nUnderDetermined, b.nUnderDetermined, a.nLowWeight, b.nLowWeight, oa.min, ob.min, oa.below01, ob.below01, oa.below02, ob.below02, nF, t.faces.size());
    if (!qt.valid() || qt.nBadCells > q.nBadCells || qt.nNonOrtho > q.nNonOrtho || qt.nSkew > q.nSkew || qt.nFaceTet > q.nFaceTet || qt.nWarp > q.nWarp ||
        b.nUnderDetermined > a.nUnderDetermined || b.nLowWeight > a.nLowWeight || ob.below01 > oa.below01 || ob.min < std::min(0.2, oa.min * (1 - 1e-6)) || b.nConcaveCells >= a.nConcaveCells ||
        !(std::abs(qt.vTot - q.vTot) <= 1e-6 * std::abs(q.vTot)))
        return finish("rollback-quality");
    pm = std::move(t), q = std::move(qt);
    return finish("accepted", true);
}
} // namespace pcxhost
#endif
