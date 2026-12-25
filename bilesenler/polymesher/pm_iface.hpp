// pm_iface.hpp - part of polyMesher.cpp (included once, after pm_surfreuse.hpp; not a stand-alone header).
// A1 (v33.6, EXPERIMENTAL): region meshing through frozen interfaces, contract docs/bolgeli_ag_sozlesmesi.md.
// Replaces the A0 experiment (pm_a0iface.hpp).  Two (or more) polyMesher processes mesh the regions of a split domain;
// the cut face of two regions is one patch in both (e.g. 'arayuz_1').  The process that meshes it first records it,
// the other one meshes against the record:
//   interfaceWrite <patch> <file.pmif>   - SURFACE end: the Gmsh mesh of the patch (its CAD faces, curves, points: nodes
//                                          bit-exact, triangles, line elements);
//                                        - CHECK: the BL-first result on the patch (core-boundary position of every
//                                          interface surface node, the level positions of the junction columns standing on
//                                          it) and the final poly faces / points of the patch -> <file.pmif>
//   interfaceRead  <patch> <file.pmif>   - SURFACE pass 2: generate(1), the recorded curve / face meshes are put on the
//                                          matching CAD entities (by geometry), generate(2) meshes the rest against them;
//                                        - BL: the recorded core-boundary positions / junction columns replace the
//                                          locally computed ones on the interface (the "identical motion" of a periodic
//                                          pair, fed from the file: every region would otherwise raise the interface
//                                          nodes by its own column heights);
//                                        - core dual: the centroid of an interface boundary triangle is summed in a fixed
//                                          vertex order (coordinates sorted), independent of the triangle orientation;
//                                        - CHECK: the poly points of the patch are paired with the record (anchors + face
//                                          walk), compared BIT BY BIT, the faces put in record order (face i = recorded
//                                          face i, first point shared, cycle reversed: canonical s = 0 of the contract).
// Periodic pairs (contract section 7): an interface may cross a periodic pair with 'mesher mimesh' (a periodic sector cut
// by axial planes).  The record then holds the master and the slave curve of the interface face; the reader injects
// both, MiMesh copies the periodic slave face against them.  'mesher gmsh': explicit error.
// Snap (A0): only as a fallback ('interfaceSnap on', default): a point that is not bit-identical is moved onto the
// record and counted ([BOLGE] ... snap=<n>, bolge_artefakt.json).  With 'interfaceSnap off' such a mesh is invalid.
#ifndef PM_IFACE_HPP
#define PM_IFACE_HPP

#include "pm_ifacefmt.hpp"

namespace pmif
{
// patch index by name (-1: none)
static int findPatch(const std::vector<Patch>& patches, const std::string& name)
{
    for (size_t p = 0; p < patches.size(); ++p)
        if (patches[p].name == name) return int(p);
    return -1;
}

// ---------------------------------------------------------------------------------------- surface record
static std::vector<Ent> recordSurface(const std::vector<int>& faceTags)
{
    std::vector<Ent> out;
    std::set<int> curves, points;
    for (int f : faceTags)
    {
        pm::kern::vectorpair b;
        pm::kern::geom().getBoundary({{2, f}}, b, false, false, false);
        for (auto& [d, t] : b) curves.insert(std::abs(t));
    }
    for (int c : curves)
    {
        pm::kern::vectorpair b;
        pm::kern::geom().getBoundary({{1, c}}, b, false, false, false);
        for (auto& [d, t] : b) points.insert(std::abs(t));
    }
    auto ent = [&](int dim, int tag) {
        Ent e;
        e.dim = dim, e.tag = tag;
        std::vector<double> par;
        pm::kern::store().getNodes(e.nodes, e.xyz, par, dim, tag, false, false);
        if (dim > 0)
        {
            pm::kern::vectorpair b;
            pm::kern::geom().getBoundary({{dim, tag}}, b, false, false, false);
            for (auto& [d, t] : b) e.bnd.push_back(std::abs(t));
            std::vector<std::size_t> et;
            pm::kern::store().getElementsByType(dim == 1 ? 1 : 2, et, e.conn, tag);
            std::vector<int> m;
            pm::kern::store().getPeriodic(dim, {tag}, m);
            if (!m.empty() && m[0] != tag) e.periodicMaster = m[0];
        }
        out.push_back(std::move(e));
    };
    for (int p : points) ent(0, p);
    for (int c : curves) ent(1, c);
    for (int f : faceTags) ent(2, f);
    return out;
}

// ---------------------------------------------------------------------------------------- surface injection
struct Frozen
{
    const Record* R = nullptr;
    std::vector<int> faceTags; // the CAD faces of the patch here
};
// Called instead of 'generate(2)' of surface pass 2 (after mesh::clear()).  All interfaces read by this region.
static void meshWithFrozen(const std::vector<Frozen>& fz, double diag)
{
    ScopedTimer timer_("interfaceRead: surface pass 2 with the frozen interfaces");
    const double tol = 1e-7 * diag;
    pm::kern::mesher().generate(1);
    auto dist = [](const std::vector<double>& a, size_t i, const std::vector<double>& b) {
        return std::sqrt((a[3 * i] - b[0]) * (a[3 * i] - b[0]) + (a[3 * i + 1] - b[1]) * (a[3 * i + 1] - b[1]) + (a[3 * i + 2] - b[2]) * (a[3 * i + 2] - b[2]));
    };
    struct Maps
    {
        std::map<int, int> P, C, F;
        std::map<std::size_t, std::size_t> node;
    };
    std::vector<Maps> M(fz.size());
    std::set<int> injectedCurves;
    std::size_t next = 0;
    pm::kern::store().getMaxNodeTag(next);
    for (size_t r = 0; r < fz.size(); ++r)
    {
        const Record& R = *fz[r].R;
        Maps& m = M[r];
        std::set<int> curves, points;
        for (int f : fz[r].faceTags)
        {
            pm::kern::vectorpair b;
            pm::kern::geom().getBoundary({{2, f}}, b, false, false, false);
            for (auto& [d, t] : b) curves.insert(std::abs(t));
        }
        for (int c : curves)
        {
            pm::kern::vectorpair b;
            pm::kern::geom().getBoundary({{1, c}}, b, false, false, false);
            for (auto& [d, t] : b) points.insert(std::abs(t));
        }
        for (auto& e : R.ents) // CAD points: by coordinates
        {
            if (e.dim != 0) continue;
            double best = 1e300;
            int bt = -1;
            for (int p : points)
            {
                std::vector<double> x;
                pm::kern::geom().getValue(0, p, {}, x);
                const double d = dist(e.xyz, 0, x);
                if (d < best) best = d, bt = p;
            }
            if (bt < 0 || best > tol)
                throw std::runtime_error("interfaceRead " + R.patch + ": CAD point " + std::to_string(e.tag) + " of the record has no counterpart here");
            m.P[e.tag] = bt;
            std::vector<std::size_t> nt;
            std::vector<double> c, par;
            pm::kern::store().getNodes(nt, c, par, 0, bt, false, false);
            if (nt.size() != 1 || e.nodes.size() != 1) throw std::runtime_error("interfaceRead " + R.patch + ": CAD point without a mesh node");
            m.node[e.nodes[0]] = nt[0];
            if (c[0] != e.xyz[0] || c[1] != e.xyz[1] || c[2] != e.xyz[2])
                throw std::runtime_error("interfaceRead " + R.patch + ": CAD point " + std::to_string(bt) + " lies " + std::to_string(dist(e.xyz, 0, c)) +
                                         " from the recorded one (the two regions do not share this corner bit-exactly: the STEP files of the "
                                         "regions must come from one split of one model)");
        }
        std::map<std::size_t, const double*> at; // recorded node -> coordinates
        for (auto& e : R.ents)
            for (size_t i = 0; i < e.nodes.size(); ++i) at[e.nodes[i]] = &e.xyz[3 * i];
        // curves / faces: same mapped boundary, then the farthest recorded node from the candidate.  An entity without inner
        // nodes (a short arc, a narrow ring face) is probed at the middle of its segments / triangles; those lie off a curved
        // entity, so they only choose between candidates and are not held against the tolerance.
        auto pick = [&](const Ent& e, const std::set<int>& cand, const std::map<int, int>& bmap) {
            std::set<int> want;
            for (int b : e.bnd) want.insert(bmap.at(b));
            double best = 1e300;
            int bt = -1;
            for (int t : cand)
            {
                pm::kern::vectorpair b;
                pm::kern::geom().getBoundary({{e.dim, t}}, b, false, false, false);
                std::set<int> have;
                for (auto& [d, u] : b) have.insert(std::abs(u));
                if (have != want) continue;
                double worst = 0;
                std::vector<double> probe = e.xyz;
                if (probe.empty())
                    for (size_t k = size_t(e.dim) + 1, i = 0; i + k <= e.conn.size(); i += k)
                        for (int j = 0; j < 3; ++j)
                        {
                            double v = 0;
                            for (size_t q = 0; q < k; ++q) v += at.at(e.conn[i + q])[j] / double(k);
                            probe.push_back(v);
                        }
                for (size_t i = 0; 3 * i < probe.size(); ++i)
                {
                    std::vector<double> q(probe.begin() + 3 * i, probe.begin() + 3 * i + 3), cc, pp;
                    pm::kern::geom().getClosestPoint(e.dim, t, q, cc, pp);
                    worst = std::max(worst, dist(probe, i, cc));
                }
                if (worst < best) best = worst, bt = t;
            }
            if (bt < 0 || (!e.xyz.empty() && best > 1e-5 * diag))
                throw std::runtime_error("interfaceRead " + R.patch + ": CAD entity (" + std::to_string(e.dim) + ", " + std::to_string(e.tag) +
                                         ") of the record has no counterpart here" +
                                         (bt < 0 ? std::string(" (no entity with the same boundary)")
                                                 : " (entity " + std::to_string(bt) + " has the same boundary, but a recorded node lies " + hexd(best) + " = " + std::to_string(best) + " away from it)"));
            return bt;
        };
        for (auto& e : R.ents)
            if (e.dim == 1) m.C[e.tag] = pick(e, curves, m.P);
        std::set<int> fset(fz[r].faceTags.begin(), fz[r].faceTags.end());
        for (auto& e : R.ents)
            if (e.dim == 2) m.F[e.tag] = pick(e, fset, m.C);
        if (m.F.size() != fset.size())
            throw std::runtime_error("interfaceRead " + R.patch + ": the patch has " + std::to_string(fset.size()) + " CAD faces here, the record " +
                                     std::to_string(m.F.size()));
        // contract (docs/bolgeli_ag_sozlesmesi.md 7): an interface may cross a periodic pair with 'mesher mimesh' only.
        // MiMesh: the recorded nodes of the master AND of the slave curve are injected like every other curve (the writer's
        // slave nodes are the images of its master nodes, so the pair stays periodic; the slave face is copied from the
        // master face against them in generate(2)).  Gmsh: a slave curve is copied only from a master Gmsh meshed itself.
        for (auto& [a, b] : m.C)
        {
            std::vector<int> pm;
            pm::kern::store().getPeriodic(1, {b}, pm);
            if (!pm.empty() && pm[0] != b && pm::kern::name() != "mimesh")
                throw std::runtime_error("interfaceRead " + R.patch + ": curve " + std::to_string(b) + " of the interface is the periodic copy of curve " +
                                         std::to_string(pm[0]) + " - an interface crossing a periodic patch needs 'mesher mimesh' "
                                         "(docs/bolgeli_ag_sozlesmesi.md, section 7)");
        }
        pm::kern::vectorpair clr;
        for (auto& [a, b] : m.C)
            if (!injectedCurves.count(b)) clr.push_back({1, b});
        pm::kern::store().clearMesh(clr);
        for (auto& e : R.ents)
        {
            if (e.dim != 1) continue;
            const int here = m.C.at(e.tag);
            if (!injectedCurves.insert(here).second)
            {
                // a curve on two read interfaces (e.g. the hot side and the hole wall of a liner): the records must hold the
                // same nodes bit by bit; the nodes put there by the first record are used
                std::vector<std::size_t> nt;
                std::vector<double> c, pr;
                pm::kern::store().getNodes(nt, c, pr, 1, here, false, false);
                std::map<std::array<double, 3>, std::size_t> at;
                for (size_t i = 0; i < nt.size(); ++i) at[{c[3 * i], c[3 * i + 1], c[3 * i + 2]}] = nt[i];
                bool same = nt.size() == e.nodes.size();
                for (size_t i = 0; same && i < e.nodes.size(); ++i)
                {
                    const auto it = at.find({e.xyz[3 * i], e.xyz[3 * i + 1], e.xyz[3 * i + 2]});
                    if (it == at.end()) same = false;
                    else m.node[e.nodes[i]] = it->second;
                }
                if (!same)
                    throw std::runtime_error("interfaceRead: curve " + std::to_string(here) + " is on two read interfaces and the two records have "
                                             "different nodes there (they must come from regions that share this curve)");
                continue;
            }
            std::vector<std::size_t> tags(e.nodes.size());
            for (size_t i = 0; i < e.nodes.size(); ++i) tags[i] = ++next, m.node[e.nodes[i]] = tags[i];
            std::vector<double> par;
            pm::kern::geom().getParametrization(1, here, e.xyz, par);
            pm::kern::store().addNodes(1, here, tags, e.xyz, par);
            std::vector<std::size_t> conn(e.conn.size());
            for (size_t i = 0; i < conn.size(); ++i) conn[i] = m.node.at(e.conn[i]);
            pm::kern::store().addElementsByType(here, 1, {}, conn);
        }
    }
    size_t nTri = 0;
    for (size_t r = 0; r < fz.size(); ++r)
    {
        Maps& m = M[r];
        for (auto& e : fz[r].R->ents)
        {
            if (e.dim != 2) continue;
            const int here = m.F.at(e.tag);
            std::vector<std::size_t> tags(e.nodes.size());
            for (size_t i = 0; i < e.nodes.size(); ++i) tags[i] = ++next, m.node[e.nodes[i]] = tags[i];
            std::vector<double> par;
            pm::kern::geom().getParametrization(2, here, e.xyz, par);
            pm::kern::store().addNodes(2, here, tags, e.xyz, par);
            std::vector<std::size_t> conn(e.conn.size());
            for (size_t i = 0; i < conn.size(); ++i) conn[i] = m.node.at(e.conn[i]);
            pm::kern::store().addElementsByType(here, 2, {}, conn);
            nTri += conn.size() / 3;
        }
    }
    // Gmsh does not count the injected faces as meshed (its own status): generate(2) with Mesh.MeshOnlyEmpty = 1 meshes
    // only the other faces (against the frozen curve nodes); a plain generate(2 / 3) would remesh them (A0: +48 triangles)
    pm::kern::session().setOptionNumber("Mesh.MeshOnlyEmpty", 1);
    pm::kern::mesher().generate(2);
    long bad = 0;
    for (size_t r = 0; r < fz.size(); ++r)
        for (auto& e : fz[r].R->ents)
        {
            if (e.dim == 0) continue;
            const int here = e.dim == 1 ? M[r].C.at(e.tag) : M[r].F.at(e.tag);
            std::vector<std::size_t> nt, et, en;
            std::vector<double> c, par;
            pm::kern::store().getNodes(nt, c, par, e.dim, here, false, false);
            pm::kern::store().getElementsByType(e.dim == 1 ? 1 : 2, et, en, here);
            if (nt.size() != e.nodes.size() || en.size() != e.conn.size()) ++bad;
            else
                for (size_t i = 0; i < c.size(); ++i) bad += c[i] != e.xyz[i];
        }
    // The tet stage must not remesh the injected faces, and Mesh.MeshOnlyEmpty = 1 through generate(3) hangs the HXT
    // mesher when the cap seeds are embedded as a chain curve (measured: kutu_silindir / catal, v33.5 + A0; capSeed off
    // or point seeds do not hang).  Instead the frozen faces are hidden and only visible entities are meshed from here on:
    // Gmsh skips them (MeshOnlyVisible) but the tet mesher still sees their triangles; MeshOnlyEmpty is back to 0.
    {
        pm::kern::vectorpair hide;
        for (size_t r = 0; r < fz.size(); ++r)
            for (int f : fz[r].faceTags) hide.push_back({2, f});
        pm::kern::geom().setVisibility(hide, 0, false);
        pm::kern::session().setOptionNumber("Mesh.MeshOnlyVisible", 1);
        pm::kern::session().setOptionNumber("Mesh.MeshOnlyEmpty", 0);
        std::printf("[BOLGE] frozen faces hidden from later meshing (Mesh.MeshOnlyVisible 1, Mesh.MeshOnlyEmpty 0)\n");
    }
    for (size_t r = 0; r < fz.size(); ++r)
        std::printf("[BOLGE] interfaceRead %s: frozen surface %zu CAD faces, %zu curves, %zu points matched\n", fz[r].R->patch.c_str(), M[r].F.size(),
                    M[r].C.size(), M[r].P.size());
    std::printf("[BOLGE] frozen interface surfaces: %zu triangles; recorded meshes kept exactly: %s\n", nTri, bad ? "NO" : "yes");
    if (bad) throw std::runtime_error("interfaceRead: Gmsh changed the frozen interface mesh");
}

// ---------------------------------------------------------------------------------------- BL-first section
// surface nodes of the triangles of a patch (sorted, unique)
static std::vector<int> patchSurfNodes(const BlFirst& B, int patch)
{
    std::vector<int> v;
    for (size_t t = 0; t < B.sm.s.tri.size(); ++t)
        if (B.sm.s.triPatch[t] == patch) v.insert(v.end(), B.sm.s.tri[t].begin(), B.sm.s.tri[t].end());
    std::sort(v.begin(), v.end());
    v.erase(std::unique(v.begin(), v.end()), v.end());
    return v;
}
struct Key3
{
    uint64_t a, b, c;
    bool operator<(const Key3& o) const { return a != o.a ? a < o.a : b != o.b ? b < o.b : c < o.c; }
};
static Key3 key3(double x, double y, double z)
{
    Key3 k;
    std::memcpy(&k.a, &x, 8), std::memcpy(&k.b, &y, 8), std::memcpy(&k.c, &z, 8);
    return k;
}
// writer (at CHECK, from the BL pass that was kept)
static void blCollect(const BlFirst& B, int patch, Record& R)
{
    R.hasBl = B.active;
    if (!B.active) return;
    R.blLevels = B.par.N;
    R.bl.clear();
    for (int i : patchSurfNodes(B, patch))
    {
        BlNode n;
        const blm::V3& b = B.sm.s.x[size_t(i)];
        const blm::V3& c = B.res.core[size_t(i)];
        n.b[0] = b.x, n.b[1] = b.y, n.b[2] = b.z, n.c[0] = c.x, n.c[1] = c.y, n.c[2] = c.z;
        const int ci = B.res.colOf[size_t(i)];
        if (ci >= 0)
        {
            const bl::Column& col = B.res.col[size_t(ci)];
            n.n = col.n;
            n.h.assign(size_t(B.par.N), 0.0);
            for (size_t k = 0; k < col.h.size() && k < n.h.size(); ++k) n.h[k] = col.h[k];
            for (int k = 0; k <= B.par.N; ++k)
            {
                const blm::V3 p = size_t(k) < col.pos.size() ? col.pos[size_t(k)] : col.pos.back();
                n.p.insert(n.p.end(), {p.x, p.y, p.z});
            }
        }
        R.bl.push_back(std::move(n));
    }
}
struct BlApplyStats
{
    long nodes = 0, columns = 0, coreMoved = 0, columnsChanged = 0;
    double maxCoreShift = 0, maxColShift = 0;
};
// reader (BL stage, right after the generator): the interface takes the writer's BL result
static BlApplyStats blApply(BlFirst& B, int patch, const Record& R)
{
    BlApplyStats st;
    const auto nodes = patchSurfNodes(B, patch);
    if (!R.hasBl)
    {
        for (int i : nodes)
            if (B.res.colOf[size_t(i)] >= 0)
                throw std::runtime_error("interfaceRead " + R.patch + ": layers stand on the interface here, the writing region had no BL-first stage");
        return st;
    }
    if (!B.active) throw std::runtime_error("interfaceRead " + R.patch + ": the writing region has a BL-first stage, this one has none (same layer settings needed)");
    if (R.blLevels != B.par.N)
        throw std::runtime_error("interfaceRead " + R.patch + ": layer count differs (writer " + std::to_string(R.blLevels) + ", here " + std::to_string(B.par.N) + ")");
    std::map<Key3, const BlNode*> rec;
    for (auto& n : R.bl) rec[key3(n.b[0], n.b[1], n.b[2])] = &n;
    if (rec.size() != nodes.size())
        throw std::runtime_error("interfaceRead " + R.patch + ": the interface has " + std::to_string(nodes.size()) + " surface nodes here, the record " +
                                 std::to_string(rec.size()) + " (the surface cleanup changed the frozen mesh in one region?)");
    for (int i : nodes)
    {
        const blm::V3& b = B.sm.s.x[size_t(i)];
        auto it = rec.find(key3(b.x, b.y, b.z));
        if (it == rec.end())
            throw std::runtime_error("interfaceRead " + R.patch + ": interface surface node (" + hexd(b.x) + ", " + hexd(b.y) + ", " + hexd(b.z) +
                                     ") is not in the record");
        const BlNode& n = *it->second;
        const int ci = B.res.colOf[size_t(i)];
        if ((ci >= 0) != (n.n >= 0))
            throw std::runtime_error("interfaceRead " + R.patch + ": node (" + hexd(b.x) + ", " + hexd(b.y) + ", " + hexd(b.z) + ") carries a layer column in " +
                                     (ci >= 0 ? "this region only" : "the writing region only") + " (the BL wall selection must agree at the interface)");
        blm::V3& c = B.res.core[size_t(i)];
        const blm::V3 nc{n.c[0], n.c[1], n.c[2]};
        const double d = blm::norm(nc - c);
        st.maxCoreShift = std::max(st.maxCoreShift, d);
        st.coreMoved += d > 0 || c.x != nc.x || c.y != nc.y || c.z != nc.z;
        c = nc;
        ++st.nodes;
        if (ci < 0) continue;
        bl::Column& col = B.res.col[size_t(ci)];
        ++st.columns;
        bool ch = col.n != n.n;
        col.n = n.n;
        col.h.assign(n.h.begin(), n.h.end());
        col.pos.resize(size_t(B.par.N) + 1);
        for (int k = 0; k <= B.par.N; ++k)
        {
            const blm::V3 p{n.p[3 * size_t(k)], n.p[3 * size_t(k) + 1], n.p[3 * size_t(k) + 2]};
            st.maxColShift = std::max(st.maxColShift, blm::norm(p - col.pos[size_t(k)]));
            ch = ch || p.x != col.pos[size_t(k)].x || p.y != col.pos[size_t(k)].y || p.z != col.pos[size_t(k)].z;
            col.pos[size_t(k)] = p;
        }
        st.columnsChanged += ch;
    }
    return st;
}

// ---------------------------------------------------------------------------------------- poly faces
static void recordPoly(const PolyMesh& pm, Record& R)
{
    const int pi = findPatch(pm.patches, R.patch);
    if (pi < 0) throw std::runtime_error("interfaceWrite: no patch '" + R.patch + "' in the mesh");
    const Patch& P = pm.patches[size_t(pi)];
    std::map<int, int> loc;
    for (int f = P.start; f < P.start + P.size; ++f)
        for (int v : pm.faces[f]) loc.emplace(v, 0);
    std::vector<char> border(pm.pts.size(), 0); // points used by a boundary face of another patch
    for (size_t p = 0; p < pm.patches.size(); ++p)
        if (int(p) != pi)
            for (int f = pm.patches[p].start; f < pm.patches[p].start + pm.patches[p].size; ++f)
                for (int v : pm.faces[f]) border[size_t(v)] = 1;
    int k = 0;
    R.pts.clear(), R.ptKind.clear(), R.faces.clear();
    for (auto& [v, i] : loc)
    {
        i = k++;
        R.pts.insert(R.pts.end(), {pm.pts[size_t(v)].x, pm.pts[size_t(v)].y, pm.pts[size_t(v)].z});
        R.ptKind.push_back(border[size_t(v)]);
    }
    for (int f = P.start; f < P.start + P.size; ++f)
    {
        std::vector<int> g;
        for (int v : pm.faces[f]) g.push_back(loc[v]);
        R.faces.push_back(g);
    }
}

// Wall interface (fluid -> solid), read side: right after the topological cleanup the patch still consists of the raw dual
// polygons of the shared surface mesh.  The points take the recorded coordinates (difference: round-off, the two regions
// sum in another order) and a polygon that the writer cut (PLANAR: along diagonals, no new points) is replaced by the
// recorded pieces.  Anything else (a point or a face without a counterpart) is an error: no wrong pairing is accepted.
static void adoptWall(PolyMesh& pm, const Record& R)
{
    ScopedTimer timer_("interfaceRead wall: recorded wall faces taken over");
    const int pi = findPatch(pm.patches, R.patch);
    if (pi < 0) throw std::runtime_error("interfaceRead: no patch '" + R.patch + "' in the mesh");
    const Patch P = pm.patches[size_t(pi)];
    const size_t nR = R.nPts();
    auto rp = [&](size_t i) { return Vec3{R.pts[3 * i], R.pts[3 * i + 1], R.pts[3 * i + 2]}; };
    std::unordered_map<int, std::vector<int>> facesOf; // point here -> faces of the patch
    for (int f = P.start; f < P.start + P.size; ++f)
        for (int v : pm.faces[f]) facesOf[v].push_back(f);
    std::vector<int> mine;
    for (auto& [v, l] : facesOf) mine.push_back(v);
    std::sort(mine.begin(), mine.end());
    std::vector<double> hLoc(nR, 1e300);
    for (auto& f : R.faces)
        for (size_t k = 0; k < f.size(); ++k)
        {
            const size_t a = size_t(f[k]), b = size_t(f[(k + 1) % f.size()]);
            const double e = mag(rp(a) - rp(b));
            hLoc[a] = std::min(hLoc[a], e), hLoc[b] = std::min(hLoc[b], e);
        }
    std::vector<Vec3> xp;
    for (int v : mine) xp.push_back(pm.pts[size_t(v)]);
    KdTree kd;
    kd.build(xp);
    std::vector<int> map(nR, -1);
    std::vector<char> used(mine.size(), 0);
    long noPoint = 0, moved = 0;
    double dMax = 0, dBad = 0;
    Vec3 where;
    for (size_t i = 0; i < nR; ++i)
    {
        double d = 1e300;
        const int j = kd.nearest(rp(i), &d);
        if (j < 0 || d > 1e-6 * hLoc[i] || used[size_t(j)])
        {
            if (!noPoint++) where = rp(i);
            dBad = std::max(dBad, d / hLoc[i]);
            continue;
        }
        used[size_t(j)] = 1, map[i] = mine[size_t(j)], dMax = std::max(dMax, d), moved += d > 0;
    }
    // points the writer moved after its dual (a repair slides points along planar walls): paired polygon by polygon.  A
    // recorded polygon with two consecutive paired points names one polygon here (the directed edge between them); with the
    // same number of corners its other points follow.  The host check below proves the result face by face.
    long slid = 0;
    if (noPoint && nR == mine.size())
    {
        std::unordered_map<uint64_t, std::pair<int, int>> edgeHere; // directed edge -> (face of the patch, position of its first point)
        const auto dir = [](int a, int b) { return uint64_t(uint32_t(a)) << 32 | uint32_t(b); };
        std::unordered_map<int, size_t> slot; // point here -> index in mine
        for (size_t j = 0; j < mine.size(); ++j) slot[mine[j]] = j;
        for (int f = P.start; f < P.start + P.size; ++f)
        {
            const auto v = pm.faces[f];
            for (int k = 0, n = int(v.size()); k < n; ++k) edgeHere[dir(v[k], v[(k + 1) % n])] = {f, k};
        }
        std::vector<int> open; // recorded polygons with unpaired points
        for (size_t g = 0; g < R.faces.size(); ++g)
            for (int v : R.faces[g])
                if (map[size_t(v)] < 0) { open.push_back(int(g)); break; }
        for (bool again = true; again && noPoint;)
        {
            again = false;
            for (int gi : open)
            {
                const auto& g = R.faces[size_t(gi)];
                const int n = int(g.size());
                for (int k = 0; k < n; ++k)
                {
                    const int a = map[size_t(g[size_t(k)])], b = map[size_t(g[size_t((k + 1) % n)])];
                    if (a < 0 || b < 0) continue;
                    const auto it = edgeHere.find(dir(b, a)); // the cycle runs the other way here
                    if (it == edgeHere.end() || int(pm.faces[it->second.first].size()) != n) continue;
                    const auto fv = pm.faces[it->second.first];
                    for (int m = 0; m < n; ++m) // g[k + 1 - m] <-> fv[pos + m]
                    {
                        int& to = map[size_t(g[size_t(((k + 1 - m) % n + n) % n)])];
                        const int y = fv[(it->second.second + m) % n];
                        if (to < 0 && !used[slot.at(y)]) to = y, used[slot.at(y)] = 1, ++slid, --noPoint, again = true;
                    }
                    break;
                }
            }
        }
    }
    if (noPoint || nR != mine.size())
    {
        if (std::getenv("PM_CHT_DUVAR_DEBUG")) // the unpaired points of both sides
        {
            for (size_t i = 0; i < nR; ++i)
                if (map[i] < 0) std::printf("[CHT-DUVAR] kayit %zu %.9g %.9g %.9g\n", i, rp(i).x, rp(i).y, rp(i).z);
            for (size_t j = 0; j < mine.size(); ++j)
                if (!used[j]) std::printf("[CHT-DUVAR] burada %d %.9g %.9g %.9g\n", mine[j], xp[j].x, xp[j].y, xp[j].z);
        }
        std::ostringstream os;
        os << "interfaceRead " << R.patch << " wall: " << nR << " recorded wall points, " << mine.size() << " here, " << noPoint
           << " without a counterpart";
        if (noPoint) os << " (first at " << where.x << ", " << where.y << ", " << where.z << "; largest distance " << dBad << " of the local edge)";
        throw std::runtime_error(os.str() + " - the wall faces of the two regions differ");
    }
    // host face of every recorded face; the recorded cycle is seen from the other side: reversed here
    std::vector<std::vector<std::vector<int>>> pieces(size_t(P.size));
    long noFace = 0;
    for (auto& g : R.faces)
    {
        std::vector<int> v(g.size());
        for (size_t k = 0; k < g.size(); ++k) v[k] = map[size_t(g[g.size() - 1 - k])];
        int host = -1;
        for (int f : facesOf[v[0]])
        {
            const auto fv = pm.faces[f];
            const int n = int(fv.size());
            // the points of the piece must follow each other in the cycle of the host (one turn at most)
            int prev = -1, turn = 0;
            bool ok = true;
            for (size_t k = 0; k <= v.size() && ok; ++k)
            {
                int at = -1;
                for (int m = 0; m < n; ++m)
                    if (fv[m] == v[k % v.size()]) at = m;
                if (at < 0) { ok = false; break; }
                if (prev >= 0) turn += (at - prev + n) % n;
                prev = at;
            }
            if (ok && turn == n) { host = f; break; }
        }
        if (host < 0) ++noFace;
        else pieces[size_t(host - P.start)].push_back(std::move(v));
    }
    long nCut = 0, open = 0;
    for (int i = 0; i < P.size; ++i)
    {
        int corners = 0; // the pieces of an n-gon cut along diagonals: sum (n_k - 2) = n - 2
        for (auto& v : pieces[size_t(i)]) corners += int(v.size()) - 2;
        if (corners != int(pm.faces[P.start + i].size()) - 2) ++open;
        nCut += pieces[size_t(i)].size() > 1;
    }
    if (noFace || open)
        throw std::runtime_error("interfaceRead " + R.patch + " wall: " + std::to_string(noFace) + " recorded wall faces have no host face here, " +
                                 std::to_string(open) + " faces here are not covered - the wall faces of the two regions differ");
    for (size_t i = 0; i < nR; ++i) pm.pts[size_t(map[i])] = rp(i);
    if (nCut)
    {
        FaceList fl;
        std::vector<int> own;
        fl.reserve(pm.faces.size() + R.faces.size() - size_t(P.size), pm.faces.nodeCount() + 2 * (R.faces.size() - size_t(P.size)));
        own.reserve(pm.faces.size() + R.faces.size() - size_t(P.size));
        for (int f = 0; f < int(pm.faces.size()); ++f)
        {
            const std::vector<std::vector<int>>* L = f >= P.start && f < P.start + P.size ? &pieces[size_t(f - P.start)] : nullptr;
            if (!L || L->size() < 2) fl.push_back(FaceView(pm.faces.nodes().data() + pm.faces.starts()[size_t(f)], pm.faces.faceSize(size_t(f)))), own.push_back(pm.owner[size_t(f)]);
            else
                for (auto& v : *L) fl.push_back(v), own.push_back(pm.owner[size_t(f)]);
        }
        const int add = int(R.faces.size()) - P.size;
        for (auto& p : pm.patches)
            if (p.start > P.start || (p.start == P.start && p.size == 0 && &p - pm.patches.data() > pi)) p.start += add;
        pm.patches[size_t(pi)].size += add;
        pm.faces.swap(fl), pm.owner.swap(own);
    }
    std::printf("[CHT] duvar %s: %zu yuz / %zu nokta kayittan alindi (yuvarlama farki %ld noktada, en buyuk %.3g; %ld yuz yazan taraftaki gibi "
                "parcali; %ld nokta yazan tarafin onarimiyla kaymisti)\n", R.patch.c_str(), R.faces.size(), nR, moved, dMax, nCut, slid);
}

struct PolyStats
{
    long faces = 0, points = 0, bitIdentical = 0, snapped = 0, unmatched = 0, conflicts = 0;
    double maxDist = 0, maxRel = 0;
    bool conformal = false, ok = false;
};
// pair, compare bit by bit, put the faces in record order; snap (fallback) only with allowSnap
static PolyStats applyPoly(PolyMesh& pm, const Record& R, bool allowSnap)
{
    ScopedTimer timer_("interfaceRead: poly pairing");
    PolyStats st;
    const int pi = findPatch(pm.patches, R.patch);
    if (pi < 0) throw std::runtime_error("interfaceRead: no patch '" + R.patch + "' in the mesh");
    const Patch P = pm.patches[size_t(pi)];
    const size_t nR = R.nPts();
    auto rp = [&](size_t i) { return Vec3{R.pts[3 * i], R.pts[3 * i + 1], R.pts[3 * i + 2]}; };
    std::vector<int> mine;
    {
        std::set<int> s;
        for (int f = P.start; f < P.start + P.size; ++f) s.insert(pm.faces[f].begin(), pm.faces[f].end());
        mine.assign(s.begin(), s.end());
    }
    std::vector<double> hLoc(nR, 1e300); // shortest recorded edge at every recorded point
    for (auto& f : R.faces)
        for (size_t k = 0; k < f.size(); ++k)
        {
            const double e = mag(rp(size_t(f[k])) - rp(size_t(f[(k + 1) % f.size()])));
            hLoc[size_t(f[k])] = std::min(hLoc[size_t(f[k])], e), hLoc[size_t(f[(k + 1) % f.size()])] = std::min(hLoc[size_t(f[(k + 1) % f.size()])], e);
        }
    std::vector<Vec3> xp;
    for (int v : mine) xp.push_back(pm.pts[size_t(v)]);
    KdTree kd;
    kd.build(xp);
    // 1. anchors: a point here closer than 1e-6 of the local edge; 2. face walk: a recorded face with a matched edge
    //    (u, v) is the face here holding the directed edge (map v, map u); its other points follow by cyclic position
    std::vector<int> map(nR, -1), back(pm.pts.size(), -1);
    for (size_t i = 0; i < nR; ++i)
    {
        double d;
        const int j = kd.nearest(rp(i), &d);
        if (j >= 0 && d <= 1e-6 * hLoc[i] && back[size_t(mine[size_t(j)])] < 0) map[i] = mine[size_t(j)], back[size_t(mine[size_t(j)])] = int(i);
    }
    std::map<std::pair<int, int>, int> edgeFace; // directed edge here -> face
    for (int f = P.start; f < P.start + P.size; ++f)
    {
        const auto fv = pm.faces[f];
        const int n = int(fv.size());
        for (int k = 0; k < n; ++k) edgeFace[{fv[k], fv[(k + 1) % n]}] = f;
    }
    std::vector<int> faceOf(R.faces.size(), -1);
    std::vector<char> taken(pm.faces.size(), 0);
    for (bool progress = true; progress;)
    {
        progress = false;
        for (size_t i = 0; i < R.faces.size(); ++i)
        {
            if (faceOf[i] >= 0) continue;
            const auto& g = R.faces[i];
            const int n = int(g.size());
            for (int k = 0; k < n && faceOf[i] < 0; ++k)
            {
                const int u = g[size_t(k)], v = g[size_t((k + 1) % n)];
                if (map[size_t(u)] < 0 || map[size_t(v)] < 0) continue;
                auto it = edgeFace.find({map[size_t(v)], map[size_t(u)]});
                if (it == edgeFace.end()) continue;
                const int f = it->second;
                const auto fv = pm.faces[f];
                if (int(fv.size()) != n || taken[size_t(f)]) { ++st.conflicts; break; }
                int s = 0;
                while (fv[s] != map[size_t(v)]) ++s;
                bool ok = true;
                for (int m = 0; m < n && ok; ++m)
                {
                    const int rec = g[size_t(((k + 1 - m) % n + n) % n)], here = fv[(s + m) % n];
                    ok = map[size_t(rec)] >= 0 ? map[size_t(rec)] == here : back[size_t(here)] < 0;
                }
                if (!ok) { ++st.conflicts; break; }
                for (int m = 0; m < n; ++m)
                {
                    const int rec = g[size_t(((k + 1 - m) % n + n) % n)], here = fv[(s + m) % n];
                    if (map[size_t(rec)] < 0) map[size_t(rec)] = here, back[size_t(here)] = rec;
                }
                faceOf[i] = f, taken[size_t(f)] = 1, progress = true;
            }
        }
    }
    long nMatched = 0;
    for (size_t i = 0; i < nR; ++i)
    {
        if (map[i] < 0) { ++st.unmatched; continue; }
        const Vec3 q = pm.pts[size_t(map[i])], r = rp(i);
        if (q.x == r.x && q.y == r.y && q.z == r.z) { ++st.bitIdentical; continue; }
        const double d = mag(q - r);
        st.maxDist = std::max(st.maxDist, d), st.maxRel = std::max(st.maxRel, d / std::max(hLoc[i], 1e-300));
    }
    std::vector<std::vector<int>> nf(R.faces.size());
    std::vector<int> no(R.faces.size(), -1);
    for (size_t i = 0; i < R.faces.size(); ++i)
    {
        if (faceOf[i] < 0) continue;
        ++nMatched;
        const auto& g = R.faces[i];
        std::vector<int> rev(g.size());
        rev[0] = map[size_t(g[0])];
        for (size_t s = 1; s < g.size(); ++s) rev[s] = map[size_t(g[g.size() - s])];
        nf[i] = rev, no[i] = pm.owner[size_t(faceOf[i])];
    }
    st.faces = P.size, st.points = long(mine.size());
    st.conformal = st.unmatched == 0 && nR == mine.size() && nMatched == long(R.faces.size()) && long(P.size) == nMatched;
    const long notBit = long(nR) - st.bitIdentical - st.unmatched;
    st.ok = st.conformal && (notBit == 0 || allowSnap);
    std::printf("[BOLGE] interfaceRead %s: here %d faces / %zu points, record %zu / %zu; bit-identical points %ld, different %ld (largest %.3g = %.3g "
                "of the local edge), unmatched %ld, walk conflicts %ld, faces matched %ld  %s\n",
                R.patch.c_str(), P.size, mine.size(), R.faces.size(), nR, st.bitIdentical, notBit, st.maxDist, st.maxRel, st.unmatched, st.conflicts,
                nMatched, !st.conformal ? "NOT CONFORMAL" : notBit == 0 ? "bit-identical" : allowSnap ? "SNAPPED (interfaceSnap on)" : "NOT BIT-IDENTICAL (interfaceSnap off)");
    if (!st.ok) return st;
    for (size_t i = 0; i < nR; ++i)
    {
        Vec3& q = pm.pts[size_t(map[i])];
        const Vec3 r = rp(i);
        if (q.x != r.x || q.y != r.y || q.z != r.z) q = r, ++st.snapped;
    }
    pm.faces.replaceRange(size_t(P.start), nf);
    for (size_t i = 0; i < nf.size(); ++i) pm.owner[size_t(P.start) + i] = no[i];
    if (st.snapped)
        std::printf("WARNING: interfaceRead %s: %ld points snapped onto the record (fallback; the regions are not bit-identical without it)\n", R.patch.c_str(),
                    st.snapped);
    return st;
}

// test hook (PM_TEST_HOOKS=1 PM_A0_DIAG=1): the first interface patch faces at a stage -> <file>.<tag>.txt (one line per
// face: the hex coordinates of its points in cycle order); tools/a0_asama_karsilastir.py compares two runs
static void stageDump(const PolyMesh& pm, const std::string& patch, const std::string& file, const char* tag)
{
    static const bool on = std::getenv("PM_TEST_HOOKS") && std::getenv("PM_A0_DIAG");
    if (!on || patch.empty()) return;
    const int pi = findPatch(pm.patches, patch);
    if (pi < 0) return;
    std::ofstream os(file + "." + tag + ".txt");
    const Patch& P = pm.patches[size_t(pi)];
    for (int f = P.start; f < P.start + P.size; ++f)
    {
        for (int v : pm.faces[f]) os << hexd(pm.pts[size_t(v)].x) << ' ' << hexd(pm.pts[size_t(v)].y) << ' ' << hexd(pm.pts[size_t(v)].z) << " | ";
        os << "\n";
    }
}
static void stageDumpCfg(const PolyMesh& pm, const Config& c, const char* tag)
{
    if (!c.ifaceWrite.empty()) stageDump(pm, c.ifaceWrite[0].patch, c.ifaceWrite[0].file + ".w", tag);
    else if (!c.ifaceRead.empty()) stageDump(pm, c.ifaceRead[0].patch, c.ifaceRead[0].file + ".r", tag);
}
} // namespace pmif

#endif
