// pm_a0iface.hpp - part of polyMesher.cpp (included once, after pm_surfreuse.hpp; not a stand-alone header).
// A0 proof experiment (region meshing, NOT a production feature): two polyMesher processes mesh the two halves of a
// split domain; the cut face (one patch, e.g. 'arayuz_1') is meshed by process 1 and FROZEN for process 2.
// Hidden cfg keys (not in DERLEME.txt; without them nothing here runs and the output is byte-identical):
//   a0InterfaceWrite <patch> <file.pmif>   process 1: record the surface mesh of the patch (its CAD faces, their curves and
//                                          points: Gmsh nodes bit-exact, triangles, line elements) after SURFACE, and the
//                                          final poly faces / points of the patch (after PLANAR, before CHECK); write <file>
//   a0InterfaceRead  <patch> <file.pmif>   process 2: surface pass 2 = generate(1), the recorded curve / face meshes put on
//                                          the matching CAD entities (by geometry), then generate(2) with
//                                          Mesh.MeshOnlyEmpty = 1 (the frozen face is not remeshed, the neighbouring faces
//                                          are meshed against the frozen curve nodes); at CHECK the poly points of the patch
//                                          are paired with the recorded ones (identity transform, as pairPeriodicPoints),
//                                          the mismatch before snapping and the face topology are reported, the points are
//                                          snapped onto the recorded coordinates and the patch faces put in file order.
// File (text, doubles as C99 hex floats '%a' = bit-exact):
//   PMIF 1 / patch <name> / transform identity
//   surface <nEnt> ; per entity: E dim tag nNodes nBnd bnd... nConn / N tag x y z (nNodes lines) / C conn... (one line)
//   poly <nPts> <nFaces> ; P x y z (nPts lines) ; F n v0 .. v(n-1) (nFaces lines; owner = the cell of process 1)
//   end
#ifndef PM_A0IFACE_HPP
#define PM_A0IFACE_HPP

namespace pma0
{
static std::string hexd(double v)
{
    char b[40];
    std::snprintf(b, sizeof b, "%a", v);
    return b;
}
static double rdd(std::istream& is)
{
    std::string s;
    is >> s;
    if (!is) throw std::runtime_error("a0: .pmif truncated");
    return std::strtod(s.c_str(), nullptr);
}

struct Ent
{
    int dim = 0, tag = 0;
    std::vector<std::size_t> nodes;
    std::vector<double> xyz;
    std::vector<int> bnd;          // curve: its points; face: its curves (process-1 tags)
    std::vector<std::size_t> conn; // dim 1: lines (2 / element), dim 2: triangles (3 / element)
};
struct Record
{
    std::string patch;
    std::vector<Ent> ents;
    std::vector<Vec3> pts;
    std::vector<std::vector<int>> faces;
};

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
        }
        out.push_back(std::move(e));
    };
    for (int p : points) ent(0, p);
    for (int c : curves) ent(1, c);
    for (int f : faceTags) ent(2, f);
    return out;
}

static void writeFile(const std::string& file, const Record& R)
{
    std::ofstream os(file, std::ios::binary | std::ios::trunc);
    if (!os) throw std::runtime_error("a0InterfaceWrite: cannot write " + file);
    os << "PMIF 1\npatch " << R.patch << "\ntransform identity\nsurface " << R.ents.size() << "\n";
    for (auto& e : R.ents)
    {
        os << "E " << e.dim << ' ' << e.tag << ' ' << e.nodes.size() << ' ' << e.bnd.size();
        for (int b : e.bnd) os << ' ' << b;
        os << ' ' << e.conn.size() << "\n";
        for (size_t i = 0; i < e.nodes.size(); ++i)
            os << "N " << e.nodes[i] << ' ' << hexd(e.xyz[3 * i]) << ' ' << hexd(e.xyz[3 * i + 1]) << ' ' << hexd(e.xyz[3 * i + 2]) << "\n";
        os << "C";
        for (auto c : e.conn) os << ' ' << c;
        os << "\n";
    }
    os << "poly " << R.pts.size() << ' ' << R.faces.size() << "\n";
    for (auto& p : R.pts) os << "P " << hexd(p.x) << ' ' << hexd(p.y) << ' ' << hexd(p.z) << "\n";
    for (auto& f : R.faces)
    {
        os << "F " << f.size();
        for (int v : f) os << ' ' << v;
        os << "\n";
    }
    os << "end\n";
    if (!os) throw std::runtime_error("a0InterfaceWrite: cannot write " + file);
}

static Record readFile(const std::string& file, bool needPoly)
{
    std::ifstream is(file, std::ios::binary);
    if (!is) throw std::runtime_error("a0InterfaceRead: cannot open " + file);
    Record R;
    std::string w, tr;
    int ver = 0;
    is >> w >> ver;
    if (w != "PMIF" || ver != 1) throw std::runtime_error("a0InterfaceRead: " + file + " is not a PMIF 1 file");
    is >> w >> R.patch >> w >> tr;
    if (tr != "identity") throw std::runtime_error("a0InterfaceRead: only 'transform identity' is supported");
    size_t nE = 0;
    is >> w >> nE;
    for (size_t k = 0; k < nE; ++k)
    {
        Ent e;
        size_t nN = 0, nB = 0, nC = 0;
        is >> w >> e.dim >> e.tag >> nN >> nB;
        e.bnd.resize(nB);
        for (auto& b : e.bnd) is >> b;
        is >> nC;
        e.nodes.resize(nN), e.xyz.resize(3 * nN), e.conn.resize(nC);
        for (size_t i = 0; i < nN; ++i)
        {
            is >> w >> e.nodes[i];
            for (int j = 0; j < 3; ++j) e.xyz[3 * i + j] = rdd(is);
        }
        is >> w;
        for (auto& c : e.conn) is >> c;
        if (!is) throw std::runtime_error("a0InterfaceRead: " + file + ": surface section truncated");
        R.ents.push_back(std::move(e));
    }
    is >> w;
    if (w == "poly")
    {
        size_t nP = 0, nF = 0;
        is >> nP >> nF;
        R.pts.resize(nP), R.faces.resize(nF);
        for (auto& p : R.pts)
        {
            is >> w;
            p.x = rdd(is), p.y = rdd(is), p.z = rdd(is);
        }
        for (auto& f : R.faces)
        {
            size_t n = 0;
            is >> w >> n;
            f.resize(n);
            for (auto& v : f) is >> v;
        }
        is >> w;
    }
    if (w != "end") throw std::runtime_error("a0InterfaceRead: " + file + ": incomplete (no poly section / no 'end': was process 1 finished?)");
    if (needPoly && R.pts.empty()) throw std::runtime_error("a0InterfaceRead: " + file + ": no poly section");
    return R;
}

// ---------------------------------------------------------------------------------------- surface injection
// Called instead of 'generate(2)' of surface pass 2 (after mesh::clear()).  faceTags: the CAD faces of the patch here.
static void meshWithFrozen(const Record& R, const std::vector<int>& faceTags, double diag)
{
    ScopedTimer timer_("a0: surface pass 2 with the frozen interface");
    const double tol = 1e-7 * diag;
    pm::kern::mesher().generate(1);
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
    std::map<int, int> mapP, mapC, mapF;  // process-1 entity -> entity here
    std::map<std::size_t, std::size_t> nodeMap; // process-1 node tag -> node tag here
    auto dist = [](const std::vector<double>& a, size_t i, const std::vector<double>& b) {
        return std::sqrt((a[3 * i] - b[0]) * (a[3 * i] - b[0]) + (a[3 * i + 1] - b[1]) * (a[3 * i + 1] - b[1]) + (a[3 * i + 2] - b[2]) * (a[3 * i + 2] - b[2]));
    };
    // points: by coordinates
    for (auto& e : R.ents)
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
        if (bt < 0 || best > tol) throw std::runtime_error("a0InterfaceRead: CAD point " + std::to_string(e.tag) + " of the record has no counterpart here");
        mapP[e.tag] = bt;
        std::vector<std::size_t> nt;
        std::vector<double> c, par;
        pm::kern::store().getNodes(nt, c, par, 0, bt, false, false);
        if (nt.size() != 1 || e.nodes.size() != 1) throw std::runtime_error("a0InterfaceRead: CAD point without a mesh node");
        nodeMap[e.nodes[0]] = nt[0];
        if (c[0] != e.xyz[0] || c[1] != e.xyz[1] || c[2] != e.xyz[2])
            std::printf("[A0] note: CAD point %d: node coordinates differ from the record by %.3g (the recorded ones are used for the mesh)\n", bt,
                        dist(e.xyz, 0, c));
    }
    // curves / faces: same mapped boundary, then the farthest recorded node from the candidate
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
            if (probe.empty()) // a curve without inner nodes: the midpoint of its end points
            {
                std::vector<double> a, c;
                pm::kern::geom().getValue(0, *want.begin(), {}, a), pm::kern::geom().getValue(0, *want.rbegin(), {}, c);
                probe = {0.5 * (a[0] + c[0]), 0.5 * (a[1] + c[1]), 0.5 * (a[2] + c[2])};
            }
            for (size_t i = 0; 3 * i < probe.size(); ++i)
            {
                std::vector<double> q(probe.begin() + 3 * i, probe.begin() + 3 * i + 3), cc, pp;
                pm::kern::geom().getClosestPoint(e.dim, t, q, cc, pp);
                worst = std::max(worst, dist(probe, i, cc));
            }
            if (worst < best) best = worst, bt = t;
        }
        if (bt < 0 || best > 1e-5 * diag)
            throw std::runtime_error("a0InterfaceRead: CAD entity (" + std::to_string(e.dim) + ", " + std::to_string(e.tag) + ") of the record has no counterpart here");
        return bt;
    };
    for (auto& e : R.ents)
        if (e.dim == 1) mapC[e.tag] = pick(e, curves, mapP);
    std::set<int> fset(faceTags.begin(), faceTags.end());
    for (auto& e : R.ents)
        if (e.dim == 2) mapF[e.tag] = pick(e, fset, mapC);
    if (mapF.size() != fset.size()) throw std::runtime_error("a0InterfaceRead: the patch has " + std::to_string(fset.size()) + " CAD faces here, the record " +
                                                             std::to_string(mapF.size()));
    // periodic slave curves (e.g. the cut line on side B of a periodic pair): not injected; Gmsh copies them from their
    // master (which is injected) so that its node correspondence exists for the periodic face copy; their recorded
    // nodes are then found among the copied ones by coordinates
    std::set<int> slave;
    for (auto& [a, b] : mapC)
    {
        std::vector<int> m;
        pm::kern::store().getPeriodic(1, {b}, m);
        if (!m.empty() && m[0] != b)
        {
            slave.insert(b);
            bool inj = false;
            for (auto& [x, y] : mapC) inj = inj || y == m[0];
            std::printf("[A0] periodic curve %d (master %d%s)\n", b, m[0], inj ? ", injected" : ", NOT an interface curve");
        }
    }
    pm::kern::vectorpair clr;
    for (auto& [a, b] : mapC) clr.push_back({1, b});
    pm::kern::store().clearMesh(clr);
    std::size_t next = 0;
    pm::kern::store().getMaxNodeTag(next);
    for (int pass = 0; pass < 2; ++pass)
    {
        if (pass == 1) // the masters are in place: mesh the empty slave curves (periodic copies)
        {
            if (slave.empty()) break;
            pm::kern::session().setOptionNumber("Mesh.MeshOnlyEmpty", 1);
            pm::kern::mesher().generate(1);
            pm::kern::store().getMaxNodeTag(next);
            for (auto& e : R.ents)
            {
                if (e.dim != 1 || !slave.count(mapC.at(e.tag))) continue;
                std::vector<std::size_t> nt;
                std::vector<double> c, par;
                pm::kern::store().getNodes(nt, c, par, 1, mapC.at(e.tag), false, false);
                for (size_t i = 0; i < e.nodes.size(); ++i)
                {
                    size_t best = 0;
                    double bd = 1e300;
                    for (size_t j = 0; j < nt.size(); ++j)
                        if (dist(c, j, {e.xyz[3 * i], e.xyz[3 * i + 1], e.xyz[3 * i + 2]}) < bd) bd = dist(c, j, {e.xyz[3 * i], e.xyz[3 * i + 1], e.xyz[3 * i + 2]}), best = j;
                    if (nt.size() != e.nodes.size() || bd > tol)
                        throw std::runtime_error("a0InterfaceRead: the periodic copy of curve " + std::to_string(mapC.at(e.tag)) + " differs from the record (nodes " + std::to_string(nt.size()) + " / " + std::to_string(e.nodes.size()) + ", distance " + std::to_string(bd) + ")");
                    nodeMap[e.nodes[i]] = nt[best];
                }
            }
            continue;
        }
        for (auto& e : R.ents)
        {
            if (e.dim != 1 || slave.count(mapC.at(e.tag))) continue;
            const int here = mapC.at(e.tag);
            std::vector<std::size_t> tags(e.nodes.size());
            for (size_t i = 0; i < e.nodes.size(); ++i) tags[i] = ++next, nodeMap[e.nodes[i]] = tags[i];
            std::vector<double> par;
            pm::kern::geom().getParametrization(1, here, e.xyz, par);
            pm::kern::store().addNodes(1, here, tags, e.xyz, par);
            std::vector<std::size_t> conn(e.conn.size());
            for (size_t i = 0; i < conn.size(); ++i) conn[i] = nodeMap.at(e.conn[i]);
            pm::kern::store().addElementsByType(here, 1, {}, conn);
        }
    }
    for (int dim = 2; dim <= 2; ++dim)
        for (auto& e : R.ents)
        {
            if (e.dim != dim) continue;
            const int here = dim == 1 ? mapC.at(e.tag) : mapF.at(e.tag);
            std::vector<std::size_t> tags(e.nodes.size());
            for (size_t i = 0; i < e.nodes.size(); ++i) tags[i] = ++next, nodeMap[e.nodes[i]] = tags[i];
            std::vector<double> par;
            pm::kern::geom().getParametrization(dim, here, e.xyz, par);
            pm::kern::store().addNodes(dim, here, tags, e.xyz, par);
        }
    size_t nTri = 0;
    for (int dim = 2; dim <= 2; ++dim)
        for (auto& e : R.ents)
        {
            if (e.dim != dim) continue;
            const int here = dim == 1 ? mapC.at(e.tag) : mapF.at(e.tag);
            std::vector<std::size_t> conn(e.conn.size());
            for (size_t i = 0; i < conn.size(); ++i) conn[i] = nodeMap.at(e.conn[i]);
            pm::kern::store().addElementsByType(here, dim == 1 ? 1 : 2, {}, conn);
            if (dim == 2) nTri += conn.size() / 3;
        }
    // Mesh.MeshOnlyEmpty stays 1 for the rest of the run: Gmsh marks the injected face as not meshed (its own status),
    // so the tet generate(3) would remesh it (measured: +48 boundary triangles, 5 extra interface nodes, kutu)
    pm::kern::session().setOptionNumber("Mesh.MeshOnlyEmpty", 1);
    pm::kern::mesher().generate(2);
    // verification: the frozen entities carry exactly the recorded nodes and elements
    long bad = 0;
    for (auto& e : R.ents)
    {
        if (e.dim == 0) continue;
        const int here = e.dim == 1 ? mapC.at(e.tag) : mapF.at(e.tag);
        std::vector<std::size_t> nt, et, en;
        std::vector<double> c, par;
        pm::kern::store().getNodes(nt, c, par, e.dim, here, false, false);
        pm::kern::store().getElementsByType(e.dim == 1 ? 1 : 2, et, en, here);
        if (nt.size() != e.nodes.size() || en.size() != e.conn.size()) ++bad;
        else
            for (size_t i = 0; i < c.size(); ++i) bad += c[i] != e.xyz[i];
    }
    std::printf("[A0] frozen interface surface: %zu CAD faces, %zu curves (%zu periodic copies), %zu points matched; %zu triangles; recorded mesh kept "
                "exactly: %s\n", mapF.size(), mapC.size(), slave.size(), mapP.size(), nTri, bad ? "NO" : "yes");
    if (bad) throw std::runtime_error("a0InterfaceRead: Gmsh changed the frozen interface mesh");
}

// ---------------------------------------------------------------------------------------- poly faces
static int patchIndex(const PolyMesh& pm, const std::string& name)
{
    for (size_t p = 0; p < pm.patches.size(); ++p)
        if (pm.patches[p].name == name) return int(p);
    throw std::runtime_error("a0: no patch '" + name + "' in the mesh");
}

static void recordPoly(const PolyMesh& pm, Record& R)
{
    const Patch& P = pm.patches[patchIndex(pm, R.patch)];
    std::map<int, int> loc;
    for (int f = P.start; f < P.start + P.size; ++f)
        for (int v : pm.faces[f]) loc.emplace(v, 0);
    int k = 0;
    for (auto& [v, i] : loc) i = k++, R.pts.push_back(pm.pts[v]);
    for (int f = P.start; f < P.start + P.size; ++f)
    {
        std::vector<int> g;
        for (int v : pm.faces[f]) g.push_back(loc[v]);
        R.faces.push_back(g);
    }
    std::printf("[A0] interface %s recorded: %d poly faces, %zu points\n", R.patch.c_str(), P.size, R.pts.size());
}

// pair, check, snap; returns true when conformal (same topology), the points then carry the recorded coordinates
static bool applyPoly(PolyMesh& pm, const Record& R)
{
    ScopedTimer timer_("a0: interface pairing + snap");
    const int pi = patchIndex(pm, R.patch);
    const Patch P = pm.patches[pi];
    std::vector<int> mine;
    {
        std::set<int> s;
        for (int f = P.start; f < P.start + P.size; ++f) s.insert(pm.faces[f].begin(), pm.faces[f].end());
        mine.assign(s.begin(), s.end());
    }
    std::vector<double> hLoc(R.pts.size(), 1e300); // shortest recorded edge at every recorded point
    for (auto& f : R.faces)
        for (size_t k = 0; k < f.size(); ++k)
        {
            const double e = mag(R.pts[f[k]] - R.pts[f[(k + 1) % f.size()]]);
            hLoc[f[k]] = std::min(hLoc[f[k]], e), hLoc[f[(k + 1) % f.size()]] = std::min(hLoc[f[(k + 1) % f.size()]], e);
        }
    std::vector<Vec3> xp;
    for (int v : mine) xp.push_back(pm.pts[v]);
    KdTree kd;
    kd.build(xp);
    // 1. anchors: recorded points with a point here closer than 1e-6 of the local edge (same in both processes up to
    //    round-off: the core dual points, CAD-held points); 2. face walk: a recorded face with a matched edge (u, v)
    //    is the face here holding the directed edge (map v, map u) (the cycle is reversed on this side); its
    //    remaining points follow by cyclic position.  The coordinates of the walked points may differ by any amount
    //    (legacy layer shrink moves the interface points by a region-dependent amount): the mismatch is reported.
    std::vector<int> map(R.pts.size(), -1), back(pm.pts.size(), -1);
    double worst = 0, worstAbs = 0;
    long nExact = 0, nAnchor = 0, nConflict = 0;
    for (size_t i = 0; i < R.pts.size(); ++i)
    {
        double d;
        const int j = kd.nearest(R.pts[i], &d);
        const Vec3& q = pm.pts[mine[j]];
        nExact += q.x == R.pts[i].x && q.y == R.pts[i].y && q.z == R.pts[i].z;
        if (d <= 1e-6 * hLoc[i] && back[mine[j]] < 0) map[i] = mine[j], back[mine[j]] = int(i), ++nAnchor;
    }
    std::map<std::pair<int, int>, int> edgeFace; // directed edge here -> face
    for (int f = P.start; f < P.start + P.size; ++f)
    {
        const auto fv = pm.faces[f];
        const int n = int(fv.size());
        for (int k = 0; k < n; ++k) edgeFace[{fv[k], fv[(k + 1) % n]}] = f;
    }
    std::vector<int> faceOf(R.faces.size(), -1); // recorded face -> face here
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
                const int u = g[k], v = g[(k + 1) % n];
                if (map[u] < 0 || map[v] < 0) continue;
                auto it = edgeFace.find({map[v], map[u]});
                if (it == edgeFace.end()) continue;
                const int f = it->second;
                const auto fv = pm.faces[f];
                if (int(fv.size()) != n || taken[f]) { ++nConflict; break; }
                int s = 0; // position of map[v] in the face here
                while (fv[s] != map[v]) ++s;
                // here the cycle runs v, u, g[k-1], ... (reversed)
                bool ok = true;
                for (int m = 0; m < n && ok; ++m)
                {
                    const int rec = g[((k + 1 - m) % n + n) % n], here = fv[(s + m) % n];
                    if (map[rec] >= 0) ok = map[rec] == here;
                    else ok = back[here] < 0;
                }
                if (!ok) { ++nConflict; break; }
                for (int m = 0; m < n; ++m)
                {
                    const int rec = g[((k + 1 - m) % n + n) % n], here = fv[(s + m) % n];
                    if (map[rec] < 0) map[rec] = here, back[here] = rec;
                }
                faceOf[i] = f, taken[f] = 1, progress = true;
            }
        }
    }
    long nFar = 0;
    for (size_t i = 0; i < R.pts.size(); ++i)
    {
        if (map[i] < 0) { ++nFar; continue; }
        const double d = mag(pm.pts[map[i]] - R.pts[i]);
        worst = std::max(worst, d / std::max(hLoc[i], 1e-300)), worstAbs = std::max(worstAbs, d);
    }
    const long nTaken = nConflict;
    std::vector<std::vector<int>> nf(R.faces.size());
    std::vector<int> no(R.faces.size(), -1);
    long nMatched = 0, nOrder = 0;
    for (size_t i = 0; i < R.faces.size(); ++i)
    {
        if (faceOf[i] < 0) continue;
        ++nMatched, ++nOrder; // the walk checked the reversed cycle
        const auto& g = R.faces[i];
        std::vector<int> rev(g.size());
        rev[0] = map[g[0]];
        for (size_t s = 1; s < g.size(); ++s) rev[s] = map[g[g.size() - s]];
        nf[i] = rev, no[i] = pm.owner[faceOf[i]];
    }
    const bool conformal = nFar == 0 && R.pts.size() == mine.size() && nMatched == long(R.faces.size()) &&
                           nOrder == nMatched && long(P.size) == nMatched;
    std::printf("[A0] interface %s: here %d faces / %zu points, record %zu / %zu; points bit-identical before snapping %ld; largest mismatch "
                "before snapping %.3g (%.3g of the local edge); anchors %ld; unmatched points %ld; walk conflicts %ld; faces matched %ld (cycle order %ld)  %s\n",
                R.patch.c_str(), P.size, mine.size(), R.faces.size(), R.pts.size(), nExact, worstAbs, worst, nAnchor, nFar, nTaken, nMatched, nOrder,
                conformal ? "conformal" : "NOT CONFORMAL");
    if (!conformal) return false;
    for (size_t i = 0; i < R.pts.size(); ++i) pm.pts[map[i]] = R.pts[i];
    pm.faces.replaceRange(P.start, nf);
    for (size_t i = 0; i < nf.size(); ++i) pm.owner[P.start + int(i)] = no[i];
    std::printf("[A0] interface %s: snapped onto the record (face i = recorded face i, first vertex shared, cycle reversed)\n", R.patch.c_str());
    return true;
}
// test hook (PM_TEST_HOOKS=1 PM_A0_DIAG=1, only with an a0 key): the interface patch faces at a stage -> <file>.<tag>.txt
// (one line per face: the hex coordinates of its points in cycle order); tools/a0_asama_karsilastir.py compares two runs
static void stageDump(const PolyMesh& pm, const std::string& patch, const std::string& file, const char* tag)
{
    static const bool on = std::getenv("PM_TEST_HOOKS") && std::getenv("PM_A0_DIAG");
    if (!on || patch.empty()) return;
    int pi = -1;
    for (size_t p = 0; p < pm.patches.size(); ++p)
        if (pm.patches[p].name == patch) pi = int(p);
    if (pi < 0) return;
    std::ofstream os(file + "." + tag + ".txt");
    const Patch& P = pm.patches[pi];
    for (int f = P.start; f < P.start + P.size; ++f)
    {
        for (int v : pm.faces[f]) os << hexd(pm.pts[v].x) << ' ' << hexd(pm.pts[v].y) << ' ' << hexd(pm.pts[v].z) << " | ";
        os << "\n";
    }
}
} // namespace pma0

#endif
