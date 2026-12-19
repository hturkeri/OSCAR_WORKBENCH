// surf_tol_tests.cpp - scale independence of the surface checks (v33.2, bl::checkSurface / bl::surfaceMergeTol /
// SurfaceCheck::topologyOk in pm_bl.hpp).  No Gmsh.
//   g++ -O2 -std=c++17 -I. tests/cpp/surf_tol_tests.cpp -o surf_tol_tests && ./surf_tol_tests
// The same local geometry - a unit cube "body" (minSize 1) carrying a CAD micro curve of 5.6e-5 on one of its edges,
// as on the wing / pylon junction of the gen5 aircraft - is put inside far-field boxes of growing size (edge 3 ..
// 3e6, bounding-box diagonal 5.2 .. 5.2e6).  v33.1 used 1e-9 x diagonal as the tolerance: from a diagonal of 5.6e4 on
// the micro edge counted as coincident nodes and the micro cleanup was refused ("not a closed, oriented 2-manifold").
// Expected now, for every far field: the same gate decision (topologyOk), no coincident node outside a mesh edge, the
// same micro-feature census, and after the micro cleanup exactly the same cleaned body surface, which passes ok().
// Counter-checks: two bodies touching at a corner (coincident nodes NOT joined by an edge) and a non-manifold edge
// stop the gate at every size.  (v33.9) The unlinked pairs are classified: a corner contact of two closed bodies is a
// point contact (SurfaceCheck::pointContactsOnly), an unstitched common face is a seam.
#include "pm_bl.hpp"

#include <cstdio>
#include <map>
#include <string>

using blm::V3;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-58s | %-34s | exp %-12.6g | act %-12.6g | tol %-7.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-58s | %-34s | exp %-12s | act %-12s | tol %-7s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)",
                "exact", ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

struct Model
{
    bl::Surface s;
    std::vector<bl::CurveEdge> curves;
    std::map<std::array<int, 3>, int> id; // grid (i, j, k) -> node of the body
    int n = 0;
};
// cube [0,1]^3 + off, edge 'size', n x n cells per side; faces tagFace0 + 1..6, curves tagBase + 100.., vertices tagBase + 1..8
// (the classification of surf_repair_tests.cpp)
static void addCube(Model& m, int n, double size, V3 off, int tagFace0, int tagBase, bool body)
{
    std::map<std::array<int, 3>, int> id;
    auto node = [&](int i, int j, int k) {
        auto it = id.find({i, j, k});
        if (it != id.end()) return it->second;
        const int v = int(m.s.x.size());
        id[{i, j, k}] = v;
        m.s.x.push_back(off + size * V3{double(i) / n, double(j) / n, double(k) / n});
        const int c[3] = {i, j, k};
        int onB = 0, free = -1, fixed[2], nf = 0;
        for (int a = 0; a < 3; ++a)
        {
            const bool b = c[a] == 0 || c[a] == n;
            onB += b;
            if (!b) free = a;
            else if (nf < 2) fixed[nf++] = c[a] == n;
        }
        m.s.nodeDim.push_back(onB == 3 ? 0 : onB == 2 ? 1 : 2);
        int tag;
        if (onB == 3) tag = tagBase + 1 + (i == n) + 2 * (j == n) + 4 * (k == n);
        else if (onB == 2) tag = tagBase + 100 + 10 * free + 2 * fixed[0] + fixed[1];
        else tag = tagFace0 + (k == 0 ? 1 : k == n ? 2 : j == 0 ? 3 : j == n ? 4 : i == 0 ? 5 : 6);
        m.s.nodeTag.push_back(tag);
        return v;
    };
    auto quad = [&](int a, int c, int d, int e, int tag) {
        for (auto t : {std::array<int, 3>{a, c, d}, std::array<int, 3>{a, d, e}})
            m.s.tri.push_back(t), m.s.triPatch.push_back(tag - 1), m.s.triFace.push_back(tag), m.s.triBL.push_back(body ? 1 : 0);
    };
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j)
        {
            quad(node(i, j, 0), node(i + 1, j, 0), node(i + 1, j + 1, 0), node(i, j + 1, 0), tagFace0 + 1);
            quad(node(i, j, n), node(i + 1, j, n), node(i + 1, j + 1, n), node(i, j + 1, n), tagFace0 + 2);
            quad(node(i, 0, j), node(i + 1, 0, j), node(i + 1, 0, j + 1), node(i, 0, j + 1), tagFace0 + 3);
            quad(node(i, n, j), node(i + 1, n, j), node(i + 1, n, j + 1), node(i, n, j + 1), tagFace0 + 4);
            quad(node(0, i, j), node(0, i + 1, j), node(0, i + 1, j + 1), node(0, i, j + 1), tagFace0 + 5);
            quad(node(n, i, j), node(n, i + 1, j), node(n, i + 1, j + 1), node(n, i, j + 1), tagFace0 + 6);
        }
    for (int a = 0; a < 3; ++a)
        for (int f0 : {0, n})
            for (int f1 : {0, n})
                for (int t = 0; t < n; ++t)
                {
                    std::array<int, 3> p, q;
                    const int b0 = (a + 1) % 3, b1 = (a + 2) % 3, lo = std::min(b0, b1), hi = std::max(b0, b1);
                    p[a] = t, q[a] = t + 1, p[lo] = q[lo] = f0, p[hi] = q[hi] = f1;
                    const int u = id.at(p), w = id.at(q);
                    m.curves.push_back({u, w, m.s.nodeDim[u] == 1 ? m.s.nodeTag[u] : m.s.nodeTag[w]});
                }
    if (body) m.id = id, m.n = n;
}
static int findTri(const Model& m, int a, int b, int face)
{
    for (size_t t = 0; t < m.s.tri.size(); ++t)
    {
        const auto& q = m.s.tri[t];
        const bool ha = q[0] == a || q[1] == a || q[2] == a, hb = q[0] == b || q[1] == b || q[2] == b;
        if (ha && hb && m.s.triFace[t] == face) return int(t);
    }
    return -1;
}
static int apexOf(const std::array<int, 3>& q, int a, int b)
{
    for (int v : q)
        if (v != a && v != b) return v;
    return -1;
}
// micro CAD curve P - M - Q (|PQ| = eps, M in the middle, on the line) on the body edge y = 0, z = 1 (faces 2 / 3) between
// grid nodes (iu, 0, n) and (iu + 1, 0, n); same construction as in surf_repair_tests.cpp
static void insertMicroCurve(Model& m, int iu, double eps, int microTag, int vertexTag)
{
    const int n = m.n, u = m.id.at({iu, 0, n}), w = m.id.at({iu + 1, 0, n});
    const int curve = m.s.nodeTag[u];
    m.s.nodeDim[u] = 0, m.s.nodeTag[u] = vertexTag;
    const V3 P = m.s.x[u], Qx = P + V3{eps, 0, 0};
    const int Q = int(m.s.x.size());
    m.s.x.push_back(Qx), m.s.nodeDim.push_back(0), m.s.nodeTag.push_back(vertexTag + 1);
    const int M = int(m.s.x.size());
    m.s.x.push_back(0.5 * (P + Qx)), m.s.nodeDim.push_back(1), m.s.nodeTag.push_back(microTag);
    const int tTop = findTri(m, u, w, 2), tFront = findTri(m, u, w, 3);
    const int t = apexOf(m.s.tri[tTop], u, w), f = apexOf(m.s.tri[tFront], u, w);
    auto put = [&](int slot, std::array<int, 3> q, int face) {
        if (slot >= 0) m.s.tri[slot] = q, m.s.triFace[slot] = face, m.s.triPatch[slot] = face - 1;
        else m.s.tri.push_back(q), m.s.triFace.push_back(face), m.s.triPatch.push_back(face - 1), m.s.triBL.push_back(1);
    };
    put(tTop, {u, M, Q}, 2), put(-1, {u, Q, t}, 2), put(-1, {Q, w, t}, 2);
    put(tFront, {u, M, f}, 3), put(-1, {M, Q, f}, 3), put(-1, {Q, w, f}, 3);
    for (auto& c : m.curves)
        if (bl::ekey(c.a, c.b) == bl::ekey(u, w)) c = {Q, w, curve};
    m.curves.push_back({u, M, microTag}), m.curves.push_back({M, Q, microTag});
}
// body (unit cube, 4 x 4 cells per side, micro curve) inside a far-field box of edge L centred on it; the body is
// built first: its node numbers do not depend on L
static Model aircraft(double L, double eps = 5.6e-5)
{
    Model m;
    addCube(m, 4, 1.0, V3{0, 0, 0}, 0, 0, true);
    insertMicroCurve(m, 2, eps, 900, 50);
    addCube(m, 2, L, V3{0.5 - 0.5 * L, 0.5 - 0.5 * L, 0.5 - 0.5 * L}, 10, 1000, false);
    return m;
}
// triangles of the body only (faces 1..6), as sorted node triples
static std::vector<std::array<int, 4>> bodyKeys(const bl::Surface& s)
{
    std::vector<std::array<int, 4>> k;
    for (size_t t = 0; t < s.tri.size(); ++t)
        if (s.triFace[t] <= 6)
        {
            auto q = s.tri[t];
            std::sort(q.begin(), q.end());
            k.push_back({q[0], q[1], q[2], s.triFace[t]});
        }
    std::sort(k.begin(), k.end());
    return k;
}

int main()
{
    const double minSize = 1, maxLen = 1e-3 * minSize; // micro-edge limit of polyMesher (1e-3 x minSize)
    bl::MicroOptions mo;
    mo.maxLen = maxLen, mo.maxLenR = 1e-2 * minSize;
    std::printf("=== 1. the tolerance: 1e-9 x diagonal, capped at 1e-4 x minSize\n");
    {
        check("small model: 1e-9 x diagonal (v33.1 value)", "diag 6139, minSize 1", 6.139e-6, bl::surfaceMergeTol(6139, 1), 1e-18);
        checkTrue("small model: not capped", "diag 6139, minSize 1", "false", !bl::surfaceMergeTolCapped(6139, 1));
        check("g3 far field: 1e-9 x diagonal", "diag 86602.6, minSize 1", 8.66026e-5, bl::surfaceMergeTol(86602.6, 1), 1e-15);
        check("huge far field: 1e-4 x minSize", "diag 5e6, minSize 1", 1e-4, bl::surfaceMergeTol(5e6, 1), 0);
        checkTrue("huge far field: capped", "diag 5e6, minSize 1", "true", bl::surfaceMergeTolCapped(5e6, 1));
        check("no minSize: 1e-9 x diagonal", "diag 5e6, minSize 0", 5e-3, bl::surfaceMergeTol(5e6, 0), 1e-15);
        check("cap = 0.1 x the micro-edge limit", "", 0.1 * maxLen, bl::surfaceMergeTol(1e300, minSize), 1e-18);
    }
    std::printf("=== 2. one body, far fields of edge 3 .. 3e6: same classification, same cleaned surface\n");
    std::vector<std::array<int, 4>> ref;
    long refMicro = -1;
    for (double L : {3.0, 30.0, 3e3, 3e4, 5e4, 3e5, 3e6})
    {
        Model m = aircraft(L);
        const double diag = L * std::sqrt(3.0), tol = bl::surfaceMergeTol(diag, minSize);
        char in[64];
        std::snprintf(in, sizeof in, "L %g, tol %.3g", L, tol);
        bl::Surface s = m.s;
        const bl::SurfaceCheck c = bl::checkSurface(s, tol);
        checkTrue("gate: closed oriented 2-manifold (topologyOk)", in, "true", c.topologyOk());
        check("coincident nodes not joined by an edge", in, 0, double(c.nCoincidentNodes - c.nCoincidentLinked), 0);
        checkTrue("two shells (body + far field), one bounds a hole", in, "2 / 1", c.nShells == 2 && c.nInnerShells == 1);
        checkTrue("fluid volume = box - body", in, "positive", c.volume > 0 && std::abs(c.volume - (L * L * L - 1)) <= 1e-9 * L * L * L);
        // the v33.1 tolerance without the classification: the micro curve became "coincident nodes" from a diagonal of
        // 5.6e4 on (the reproduced regression); the classification alone already keeps the gate open
        bl::Surface s1 = m.s;
        const bl::SurfaceCheck c1 = bl::checkSurface(s1, 1e-9 * diag);
        checkTrue("v33.1 tolerance: gate decided by the classification", in, "true", c1.topologyOk());
        if (1e-9 * diag >= 5.6e-5)
            checkTrue("v33.1 tolerance: micro edge seen as coincident nodes", in, "linked > 0", c1.nCoincidentLinked > 0 && c1.nCoincidentLinked == c1.nCoincidentNodes);
        const bl::MicroScan ms = bl::scanMicroFeatures(s, mo, &m.curves);
        if (refMicro < 0) refMicro = ms.nEdges;
        check("micro-feature census independent of L", in, double(refMicro), double(ms.nEdges), 0);
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(s, m.curves, tol, maxLen, &mo);
        checkTrue("micro cleanup planned", in + std::string(" ") + R.why + R.leftWhy, "ok", R.ok && R.nMicroLeft + R.nFinLeft == 0);
        bl::Surface o = R.out;
        const bl::SurfaceCheck co = bl::checkSurface(o, tol);
        checkTrue("after the cleanup: surface passes ok()", in, "ok", co.ok() && co.nCoincidentNodes == 0 && co.nDegenerateTris == 0);
        const auto k = bodyKeys(o);
        if (ref.empty()) ref = k;
        checkTrue("cleaned body surface identical for every L", in, "same set", k == ref);
    }
    std::printf("=== 3. real topology defects stop the gate at every size\n");
    for (double L : {3.0, 3e4, 3e6})
    {
        const double diag = L * std::sqrt(3.0), tol = bl::surfaceMergeTol(diag, minSize);
        char in[64];
        std::snprintf(in, sizeof in, "L %g, tol %.3g", L, tol);
        // a second body touching the first at its corner (1,1,1): coincident nodes NOT joined by an edge
        Model m = aircraft(L);
        addCube(m, 2, 0.5, V3{1, 1, 1}, 20, 2000, false);
        bl::Surface s = m.s;
        const bl::SurfaceCheck c = bl::checkSurface(s, tol);
        check("touching bodies: one unlinked coincident pair", in, 1, double(c.nCoincidentNodes - c.nCoincidentLinked), 0);
        checkTrue("touching bodies: gate closed", in, "false", !c.topologyOk() && !c.ok());
        // a triangle of the body repeated with a third node off the surface: non-manifold edge
        Model m2 = aircraft(L);
        const auto q = m2.s.tri[0];
        m2.s.x.push_back(V3{0.5, 0.5, 0.5}), m2.s.nodeDim.push_back(2), m2.s.nodeTag.push_back(1);
        m2.s.tri.push_back({q[0], q[1], int(m2.s.x.size()) - 1}), m2.s.triFace.push_back(1), m2.s.triPatch.push_back(0), m2.s.triBL.push_back(1);
        bl::Surface s2 = m2.s;
        const bl::SurfaceCheck c2 = bl::checkSurface(s2, tol);
        checkTrue("non-manifold edge: gate closed", in, "false", c2.nNonManifoldEdges > 0 && !c2.topologyOk());
    }
    std::printf("=== 4. thread independence of the classification\n");
    {
        Model m = aircraft(3e6);
        addCube(m, 2, 0.5, V3{1, 1, 1}, 20, 2000, false);
        bl::Surface a = m.s, b = m.s;
        const double tol = bl::surfaceMergeTol(3e6 * std::sqrt(3.0), minSize);
        const bl::SurfaceCheck c1 = bl::checkSurface(a, tol, 1), c4 = bl::checkSurface(b, tol, 4);
        checkTrue("1 and 4 threads: same counts", "L 3e6 + touching body", "equal",
                  c1.nCoincidentNodes == c4.nCoincidentNodes && c1.nCoincidentLinked == c4.nCoincidentLinked && c1.nDegenerateTris == c4.nDegenerateTris);
    }
    std::printf("=== 5. (v33.9) unlinked coincident pairs: point contact vs seam\n");
    {
        // two closed cubes touching in one corner (1,1,1): a point contact (layerPinchPoint end may build the layers)
        Model m;
        addCube(m, 2, 1.0, V3{0, 0, 0}, 0, 0, true);
        addCube(m, 2, 1.0, V3{1, 1, 1}, 10, 1000, true);
        bl::Surface a = m.s, b = m.s;
        const bl::SurfaceCheck c = bl::checkSurface(a, 1e-9), c4 = bl::checkSurface(b, 1e-9, 4);
        check("corner contact: point contacts", "2 cubes, corner (1,1,1)", 1, double(c.nPointContact), 0);
        checkTrue("corner contact: pair listed as point contact", "2 cubes, corner (1,1,1)", "1 / point",
                  c.coUnlinked.size() == 1 && c.coUnlinkedPoint.size() == 1 && c.coUnlinkedPoint[0] == 1 &&
                      blm::norm(a.x[size_t(c.coUnlinked[0][0])] - V3{1, 1, 1}) < 1e-12 && blm::norm(a.x[size_t(c.coUnlinked[0][1])] - V3{1, 1, 1}) < 1e-12);
        checkTrue("corner contact: pointContactsOnly, ok() false", "2 cubes, corner (1,1,1)", "true", c.pointContactsOnly() && !c.ok() && !c.topologyOk());
        checkTrue("corner contact: 1 and 4 threads alike", "2 cubes, corner (1,1,1)", "equal",
                  c4.coUnlinked == c.coUnlinked && c4.coUnlinkedPoint == c.coUnlinkedPoint && c4.nPointContact == c.nPointContact);
        // two closed cubes side by side, the common face x = 1 not stitched: coincident nodes whose neighbours are
        // coincident too (a seam, not a point contact)
        Model w;
        addCube(w, 2, 1.0, V3{0, 0, 0}, 0, 0, true);
        addCube(w, 2, 1.0, V3{1, 0, 0}, 10, 1000, true);
        bl::Surface sw = w.s;
        const bl::SurfaceCheck cw = bl::checkSurface(sw, 1e-9);
        long nPoint = 0;
        for (char v : cw.coUnlinkedPoint) nPoint += v;
        check("unstitched face: unlinked pairs (3 x 3 nodes)", "cubes [0,1] + [1,2] in x", 9, double(cw.coUnlinked.size()), 0);
        checkTrue("unstitched face: no point contact", "cubes [0,1] + [1,2] in x", "0", cw.nPointContact == 0 && nPoint == 0 && !cw.pointContactsOnly());
        // a surface without coincident nodes: nothing listed
        Model one;
        addCube(one, 2, 1.0, V3{0, 0, 0}, 0, 0, true);
        bl::Surface so = one.s;
        const bl::SurfaceCheck c1 = bl::checkSurface(so, 1e-9);
        checkTrue("single cube: nothing listed, pointContactsOnly false", "unit cube", "empty", c1.coUnlinked.empty() && c1.nPointContact == 0 && !c1.pointContactsOnly() && c1.ok());
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
