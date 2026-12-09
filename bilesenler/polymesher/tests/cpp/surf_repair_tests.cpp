// surf_repair_tests.cpp - tests of the repair of degenerate surface triangles (bl::repairDegenerateTriangles in
// pm_bl.hpp) on a synthetic closed surface with CAD classification: a cube [0,1]^3, n x n cells per face, corners are
// CAD vertices, the 12 cube edges CAD curves, the 6 sides CAD faces.  A CAD micro-curve (two CAD vertices 'eps' apart,
// joined by a curve with one middle node) is inserted into a cube edge as on the wing / pylon junction of an aircraft
// model: it leaves a flat cap triangle (apex on the opposite edge) next to two long triangles on the other face.
// No Gmsh.
//   g++ -O2 -std=c++17 -I. tests/cpp/surf_repair_tests.cpp -o surf_repair_tests && ./surf_repair_tests
#include "pm_bl.hpp"

#include <cstdio>
#include <map>
#include <string>

using blm::V3;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-56s | %-50s | exp %-14.10g | act %-14.10g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-56s | %-50s | exp %-14s | act %-14s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)",
                "exact", ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

struct Model
{
    bl::Surface s;
    std::vector<bl::CurveEdge> curves;
    std::map<std::array<int, 3>, int> id; // grid (i, j, k) -> node
    int n = 0;
};
// face tags 1..6: z=0, z=1, y=0, y=1, x=0, x=1; curve tag of a cube edge: 100 + 10 x free axis + 2 x (first fixed
// coordinate at 1) + (second fixed coordinate at 1); CAD vertex tags 1..8
static Model makeCube(int n)
{
    Model m;
    m.n = n;
    auto node = [&](int i, int j, int k) {
        auto it = m.id.find({i, j, k});
        if (it != m.id.end()) return it->second;
        const int v = int(m.s.x.size());
        m.id[{i, j, k}] = v;
        m.s.x.push_back(V3{double(i) / n, double(j) / n, double(k) / n});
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
        int tag = 1;
        if (onB == 3) tag = 1 + (i == n) + 2 * (j == n) + 4 * (k == n);
        else if (onB == 2) tag = 100 + 10 * free + 2 * fixed[0] + fixed[1];
        else tag = k == 0 ? 1 : k == n ? 2 : j == 0 ? 3 : j == n ? 4 : i == 0 ? 5 : 6;
        m.s.nodeTag.push_back(tag);
        return v;
    };
    auto quad = [&](int a, int c, int d, int e, int tag) {
        for (auto t : {std::array<int, 3>{a, c, d}, std::array<int, 3>{a, d, e}})
            m.s.tri.push_back(t), m.s.triPatch.push_back(tag - 1), m.s.triFace.push_back(tag), m.s.triBL.push_back(1);
    };
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j)
        {
            quad(node(i, j, 0), node(i + 1, j, 0), node(i + 1, j + 1, 0), node(i, j + 1, 0), 1);
            quad(node(i, j, n), node(i + 1, j, n), node(i + 1, j + 1, n), node(i, j + 1, n), 2);
            quad(node(i, 0, j), node(i + 1, 0, j), node(i + 1, 0, j + 1), node(i, 0, j + 1), 3);
            quad(node(i, n, j), node(i + 1, n, j), node(i + 1, n, j + 1), node(i, n, j + 1), 4);
            quad(node(0, i, j), node(0, i + 1, j), node(0, i + 1, j + 1), node(0, i, j + 1), 5);
            quad(node(n, i, j), node(n, i + 1, j), node(n, i + 1, j + 1), node(n, i, j + 1), 6);
        }
    // curve edges: consecutive grid nodes along the 12 cube edges
    for (int a = 0; a < 3; ++a)
        for (int f0 : {0, n})
            for (int f1 : {0, n})
                for (int t = 0; t < n; ++t)
                {
                    std::array<int, 3> p, q;
                    const int b0 = (a + 1) % 3, b1 = (a + 2) % 3, lo = std::min(b0, b1), hi = std::max(b0, b1);
                    p[a] = t, q[a] = t + 1, p[lo] = q[lo] = f0, p[hi] = q[hi] = f1;
                    const int u = m.id.at(p), w = m.id.at(q);
                    m.curves.push_back({u, w, m.s.nodeDim[u] == 1 ? m.s.nodeTag[u] : m.s.nodeTag[w]});
                }
    return m;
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
// Micro-curve on the cube edge y = 0, z = 1 (faces 2 and 3) between grid nodes u = (iu, 0, n) and w = (iu + 1, 0, n):
// u becomes a CAD vertex P, a new CAD vertex Q lies eps further along x, a curve 'microTag' P - M - Q with M in the
// middle (apexOffset: distance of M from the straight line PQ, towards the inside of face 2).  The triangle of face 2 on
// (u, w) becomes the cap (P, M, Q) + (P, Q, t) + (Q, w, t); the one of face 3 becomes (P, M, f) + (M, Q, f) + (Q, w, f).
// The other parts of the cube edge stay on their curve.  Returns M.
static int insertMicroCurve(Model& m, int iu, double eps, int microTag, int vertexTag, double apexOffset = 0)
{
    const int n = m.n, u = m.id.at({iu, 0, n}), w = m.id.at({iu + 1, 0, n});
    const int curve = m.s.nodeTag[u];
    m.s.nodeDim[u] = 0, m.s.nodeTag[u] = vertexTag;
    const V3 P = m.s.x[u], Qx = P + V3{eps, 0, 0};
    const int Q = int(m.s.x.size());
    m.s.x.push_back(Qx), m.s.nodeDim.push_back(0), m.s.nodeTag.push_back(vertexTag + 1);
    const int M = int(m.s.x.size());
    m.s.x.push_back(0.5 * (P + Qx) + V3{0, apexOffset, 0}), m.s.nodeDim.push_back(1), m.s.nodeTag.push_back(microTag);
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
    return M;
}
static bool sameTriSets(const bl::Surface& a, const bl::Surface& b)
{
    auto key = [](const bl::Surface& s) {
        std::vector<std::array<int, 4>> k;
        for (size_t t = 0; t < s.tri.size(); ++t)
        {
            auto q = s.tri[t];
            std::sort(q.begin(), q.end());
            k.push_back({q[0], q[1], q[2], s.triFace[t]});
        }
        std::sort(k.begin(), k.end());
        return k;
    };
    return key(a) == key(b);
}

int main()
{
    const double tol = 1e-9 * std::sqrt(3.0), maxLen = 1e-3; // mergeTol of polyMesher (1e-9 x diagonal); 1e-3 x minSize (minSize 1)
    std::printf("=== 1. micro-curve on a cube edge: flat cap triangle, collapsed\n");
    {
        Model m = makeCube(4);
        bl::Surface ref = m.s;
        const int M = insertMicroCurve(m, 2, 2.7e-4, 900, 50);
        const int P = m.id.at({2, 0, 4});
        bl::SurfaceCheck c = bl::checkSurface(m.s, tol);
        check("degenerate triangles before the repair", "cap (P, M, Q), M on the segment PQ", 1, double(c.nDegenerateTris), 0);
        checkTrue("before: closed and orientable, only the cap fails", "", "closed, not ok", c.closed && c.orientable && !c.ok());
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen);
        checkTrue("repair succeeds", R.why, "ok", R.ok);
        check("one collapse", "", 1, double(R.merged.size()), 0);
        checkTrue("the curve node M is removed, a CAD vertex is kept", "", "M -> P or Q",
                  R.ok && R.merged[0].first == M && R.out.nodeDim[R.merged[0].second] == 0);
        check("two triangles removed (cap + the one on face 3)", "", 2, double(R.nRemovedTris), 0);
        check("largest displacement = |PM|", "eps / 2", 1.35e-4, R.maxEdge, 1e-15);
        bl::Surface o = R.out;
        c = bl::checkSurface(o, tol);
        checkTrue("after: valid closed oriented surface", "", "ok", c.ok() && c.nShells == 1);
        check("after: no degenerate triangle", "", 0, double(c.nDegenerateTris), 0);
        check("after: enclosed volume of the unit cube", "", 1.0, c.volume, 1e-12);
        check("after: triangle count = before - 2", "", double(m.s.tri.size() - 2), double(o.tri.size()), 0);
        bool faceOk = true; // every triangle keeps a CAD face of the cube; face 2 / 3 triangle counts as expected
        long n2 = 0, n3 = 0;
        for (size_t t = 0; t < o.tri.size(); ++t) n2 += o.triFace[t] == 2, n3 += o.triFace[t] == 3, faceOk = faceOk && o.triFace[t] >= 1 && o.triFace[t] <= 6;
        check("face 2 (cap side): 32 + 2 - 1 triangles", "", 33, double(n2), 0);
        check("face 3: 32 + 2 - 1 triangles", "", 33, double(n3), 0);
        checkTrue("CAD face labels carried over", "", "all in 1..6", faceOk);
        int nMicro = 0;
        for (auto& e : R.outCurves) nMicro += e.curve == 900 && ((e.a == P) != (e.b == P)) && e.a != M && e.b != M;
        check("micro-curve: one edge P - Q left", "", 1, double(nMicro), 0);
        bool noM = true;
        for (auto& q : o.tri) noM = noM && q[0] != M && q[1] != M && q[2] != M;
        for (auto& e : R.outCurves) noM = noM && e.a != M && e.b != M;
        checkTrue("the removed node is referenced nowhere", "", "unused", noM);
        // every edge between two CAD faces is a curve edge
        std::map<uint64_t, std::vector<int>> ef;
        for (size_t t = 0; t < o.tri.size(); ++t)
            for (int e = 0; e < 3; ++e) ef[bl::ekey(o.tri[t][e], o.tri[t][(e + 1) % 3])].push_back(o.triFace[t]);
        std::set<uint64_t> ce;
        for (auto& e : R.outCurves) ce.insert(bl::ekey(e.a, e.b));
        bool featOk = true;
        for (auto& [k, f] : ef) featOk = featOk && f.size() == 2 && ((f[0] != f[1]) == (ce.count(k) > 0));
        checkTrue("face boundaries == curve edges after the repair", "", "consistent", featOk);
        (void)ref;
    }
    std::printf("=== 2. two mirrored micro-curves (as faces 77/78 and 84/85 of the aircraft), apex slightly off the line\n");
    {
        Model m = makeCube(4);
        insertMicroCurve(m, 1, 2.7e-4, 900, 50, 1e-10);
        insertMicroCurve(m, 2, 3.1e-4, 901, 60, -1e-10);
        bl::SurfaceCheck c = bl::checkSurface(m.s, tol);
        check("degenerate triangles before", "", 2, double(c.nDegenerateTris), 0);
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen);
        checkTrue("repair succeeds", R.why, "ok", R.ok);
        check("two collapses", "", 2, double(R.merged.size()), 0);
        check("four triangles removed", "", 4, double(R.nRemovedTris), 0);
        bl::Surface o = R.out;
        c = bl::checkSurface(o, tol);
        checkTrue("after: valid closed oriented surface, volume 1", "", "ok", c.ok() && std::abs(c.volume - 1) < 1e-12);
        bl::DegenerateRepair R2 = bl::repairDegenerateTriangles(o, R.outCurves, tol, maxLen);
        checkTrue("a second repair finds nothing to do (idempotent)", "", "0 degenerate", R2.ok && R2.nDegenerate == 0 && sameTriSets(R2.out, o));
    }
    std::printf("=== 3. needles of a face node very close to a grid node: collapsed inside the face\n");
    {
        Model m = makeCube(4);
        const int a = m.id.at({2, 2, 4});
        const int t0 = findTri(m, a, m.id.at({3, 2, 4}), 2);
        const auto q = m.s.tri[size_t(t0)];
        const int x = q[(std::find(q.begin(), q.end(), a) - q.begin() + 1) % 3], y = q[(std::find(q.begin(), q.end(), a) - q.begin() + 2) % 3];
        const int b = int(m.s.x.size());
        const V3 cen = (1.0 / 3.0) * (m.s.x[a] + m.s.x[x] + m.s.x[y]);
        m.s.x.push_back(m.s.x[a] + 1e-9 * (cen - m.s.x[a])), m.s.nodeDim.push_back(2), m.s.nodeTag.push_back(2);
        m.s.tri[size_t(t0)] = {a, x, b};
        for (auto t : {std::array<int, 3>{x, y, b}, std::array<int, 3>{y, a, b}})
            m.s.tri.push_back(t), m.s.triFace.push_back(2), m.s.triPatch.push_back(1), m.s.triBL.push_back(1);
        bl::Surface ref = makeCube(4).s;
        bl::SurfaceCheck c = bl::checkSurface(m.s, tol);
        check("degenerate (needle) triangles before", "node 1e-9 x |a - centroid| from a", 2, double(c.nDegenerateTris), 0);
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen);
        checkTrue("repair succeeds by one collapse of the face node", R.why, "b -> a", R.ok && R.merged.size() == 1 && R.merged[0] == std::make_pair(b, a));
        bl::Surface o = R.out;
        c = bl::checkSurface(o, tol);
        checkTrue("after: valid surface", "", "ok", c.ok());
        checkTrue("after: exactly the triangles of the plain cube", "", "same set", sameTriSets(o, ref));
    }
    std::printf("=== 4. refusals: nothing is changed, the reason is given\n");
    {
        Model m = makeCube(4);
        insertMicroCurve(m, 2, 2.7e-4, 900, 50);
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, 1e-4);
        checkTrue("edges longer than maxLen: refused (flip would be needed)", R.why, "not ok", !R.ok && R.why.find("short enough") != std::string::npos);
    }
    {
        Model m = makeCube(4);
        const int M = insertMicroCurve(m, 2, 2.7e-4, 900, 50);
        m.s.nodeDim[M] = 0, m.s.nodeTag[M] = 70; // the apex is a CAD vertex too: no node may be removed
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen);
        checkTrue("all three nodes CAD vertices: refused", R.why, "not ok", !R.ok && R.why.find("CAD vertices") != std::string::npos);
    }
    {
        Model m = makeCube(4);
        const int M = insertMicroCurve(m, 2, 2.7e-4, 900, 50);
        for (auto& e : m.curves)
            if (e.curve == 900) e.curve = 901; // the curve node does not lie on the curve of its edges
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen);
        checkTrue("curve node off its own curve: refused", R.why, "not ok", !R.ok);
        (void)M;
    }
    {
        // a cap with long edges: a face node moved onto the segment between two of its neighbours
        Model m = makeCube(4);
        const int a = m.id.at({2, 2, 4}), l = m.id.at({1, 2, 4}), r = m.id.at({3, 2, 4});
        (void)l, (void)r;
        m.s.x[a] = 0.5 * (m.s.x[m.id.at({1, 1, 4})] + m.s.x[m.id.at({2, 1, 4})]) + V3{0, 0, 0}; // flat triangle(s) around a
        bl::SurfaceCheck c = bl::checkSurface(m.s, tol);
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen);
        checkTrue("long-edged cap (needs a flip): refused", R.why, "not ok", c.nDegenerateTris > 0 && !R.ok);
    }
    std::printf("=== 5. [AUTO-SURF] micro features (v32): micro CAD curve removed with a CAD vertex merge, fin removed\n");
    {
        // micro-curve whose middle node is off the line (no degenerate triangle: the v31 repair has nothing to do)
        Model m = makeCube(4);
        const bl::Surface ref = makeCube(4).s;
        const int M = insertMicroCurve(m, 2, 2.7e-4, 900, 50, 2e-5);
        const int P = m.id.at({2, 0, 4}), Q = M - 1;
        const bl::MicroOptions mo{maxLen, 10 * maxLen};
        bl::SurfaceCheck c = bl::checkSurface(m.s, tol);
        checkTrue("micro-curve with offset mid node: surface valid for the checks", "", "ok", c.ok());
        const bl::MicroScan ms = bl::scanMicroFeatures(m.s, mo);
        check("scan: micro edges P-M, M-Q, P-Q", "eps 2.7e-4, limit 1e-3", 3, double(ms.nEdges), 0);
        check("scan: one site", "", 1, double(ms.sites.size()), 0);
        check("scan: no fin", "", 0, double(ms.nFins), 0);
        const bl::DegenerateRepair R0 = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen);
        checkTrue("v31 path (no options): nothing to do, nothing merged", R0.why, "ok, 0 merges", R0.ok && R0.merged.empty() && sameTriSets(R0.out, m.s));
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen, &mo);
        checkTrue("micro cleanup succeeds", R.why + R.leftWhy, "ok", R.ok);
        check("two collapses (M, then Q into P)", "", 2, double(R.merged.size()), 0);
        check("one CAD vertex merge", "", 1, double(R.nVertexMerges), 0);
        checkTrue("Q merged into P (higher index removed)", "", "Q -> P", R.merged.size() == 2 && R.merged[1] == std::make_pair(Q, P));
        check("nothing left", "", 0, double(R.nMicroLeft + R.nFinLeft), 0);
        bl::Surface o = R.out;
        c = bl::checkSurface(o, tol);
        checkTrue("after: valid closed surface, volume 1", "", "ok", c.ok() && std::abs(c.volume - 1) < 1e-12);
        checkTrue("after: exactly the triangles of the plain cube", "", "same set", sameTriSets(o, ref));
        long nMicroCurve = 0;
        for (auto& e : R.outCurves) nMicroCurve += e.curve == 900;
        check("micro CAD curve has no mesh edge left", "", 0, double(nMicroCurve), 0);
        check("after: scan finds nothing", "", 0, double(bl::scanMicroFeatures(o, mo).nEdges), 0);
        // without the options the vertex merge stays refused (v31 rule)
        Model m2 = makeCube(4);
        insertMicroCurve(m2, 2, 2.7e-4, 900, 50, 0);
        const bl::DegenerateRepair R2 = bl::repairDegenerateTriangles(m2.s, m2.curves, tol, maxLen);
        checkTrue("v31 path keeps the two CAD vertices", R2.why, "1 merge, no vertex merge", R2.ok && R2.merged.size() == 1 && R2.nVertexMerges == 0);
    }
    {
        // fin: the two apexes c, e of the diagonal (a, d) of an inner quad of face 2 lifted 0.05 above the diagonal's
        // middle, 2e-4 apart: triangles (a, c, d) and (a, d, e) stand back to back
        Model m = makeCube(6);
        const bl::Surface ref = m.s;
        const int a = m.id.at({2, 2, 6}), cN = m.id.at({3, 2, 6}), d = m.id.at({3, 3, 6}), e = m.id.at({2, 3, 6});
        const V3 mid = 0.5 * (m.s.x[a] + m.s.x[d]), perp = (1.0 / std::sqrt(2.0)) * V3{1, -1, 0};
        m.s.x[cN] = mid + V3{0, 0, 0.05} + 1e-4 * perp, m.s.x[e] = mid + V3{0, 0, 0.05} - 1e-4 * perp;
        const bl::MicroOptions mo{maxLen, 10 * maxLen};
        const bl::MicroScan ms = bl::scanMicroFeatures(m.s, mo);
        check("fin: scan finds one fin", "apexes 2e-4 apart, limit 1e-2", 1, double(ms.nFins), 0);
        check("fin: no micro edge", "", 0, double(ms.nEdges), 0);
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen, &mo);
        checkTrue("fin cleanup succeeds", R.why + R.leftWhy, "ok", R.ok);
        check("two fin collapses", "", 2, double(R.nFin), 0);
        bl::Surface o = R.out;
        bl::SurfaceCheck c = bl::checkSurface(o, tol);
        checkTrue("after: valid closed surface", "", "ok", c.ok());
        check("after: no fin", "", 0, double(bl::scanMicroFeatures(o, mo).nFins), 0);
        check("after: 4 triangles fewer", "", double(ref.tri.size() - 4), double(o.tri.size()), 0);
    }
    {
        // a regular surface: the scan finds nothing and the micro cleanup changes nothing
        Model m = makeCube(5);
        const bl::MicroOptions mo{maxLen, 10 * maxLen};
        checkTrue("plain cube: scan finds nothing", "", "0", !bl::scanMicroFeatures(m.s, mo).any());
        const bl::DegenerateRepair R = bl::repairDegenerateTriangles(m.s, m.curves, tol, maxLen, &mo);
        checkTrue("plain cube: cleanup changes nothing", R.why, "0 merges", R.ok && R.merged.empty() && sameTriSets(R.out, m.s));
    }
    std::printf("\n=== 6. (v33.1) caps: findCaps by the distance from the curve, split / collapse / report, rounds\n");
    {
        const bl::MicroOptions mo{maxLen, 10 * maxLen};
        bl::CapOptions co;
        co.maxDist = 10 * maxLen; // 1e-2 x minSize
        // a face-2 node c at 'off' from the point at 'u' of the curve edge (p, q) of the cube edge y = 0, z = 1 (offset towards
        // the inside of face 2: +y); the face-2 triangle (p, q, t) becomes the cap (p, q, c) + (p, c, t) + (c, q, t)
        struct Cap1
        {
            int p, q, t, d, c, curve;
            V3 foot;
        };
        auto addCap = [&](Model& m, int i0, double u, double off, int face = 2, bool stand = false) {
            const int n = m.n, uu = m.id.at({i0, 0, n}), ww = m.id.at({i0 + 1, 0, n});
            const int tA = findTri(m, uu, ww, face), tB = findTri(m, uu, ww, face == 2 ? 3 : 2);
            auto q0 = m.s.tri[size_t(tA)];
            while (q0[2] == uu || q0[2] == ww) q0 = {q0[2], q0[0], q0[1]};
            Cap1 r;
            r.p = q0[0], r.q = q0[1], r.t = q0[2], r.d = apexOf(m.s.tri[size_t(tB)], uu, ww);
            r.foot = m.s.x[r.p] + u * (m.s.x[r.q] - m.s.x[r.p]);
            r.c = int(m.s.x.size());
            // stand: c off the plane of its face (towards the face across): the cap folds onto that face and stands
            // across the wall as on a smooth seam of gen5 (else it lies flat in its face)
            const V3 dir = face == 2 ? (stand ? V3{0, 0, -1} : V3{0, 1, 0}) : V3{0, 0, -1};
            m.s.x.push_back(r.foot + off * dir), m.s.nodeDim.push_back(2), m.s.nodeTag.push_back(face);
            m.s.tri[size_t(tA)] = {r.p, r.q, r.c};
            for (auto tr : {std::array<int, 3>{r.p, r.c, r.t}, std::array<int, 3>{r.c, r.q, r.t}})
                m.s.tri.push_back(tr), m.s.triFace.push_back(face), m.s.triPatch.push_back(face - 1), m.s.triBL.push_back(1);
            r.curve = -1;
            for (auto& ce : m.curves)
                if (bl::ekey(ce.a, ce.b) == bl::ekey(uu, ww)) r.curve = ce.curve;
            return r;
        };
        auto standing = [&](const bl::Surface& s) { return double(bl::countStandingTriangles(s, bl::surfaceEdgeTris(s))); };
        // the host's cleanup rounds without Gmsh (polyMesher.cpp REGIONS): caps of the raw surface -> fin skip + collapses,
        // micro cleanup, caps of the cleaned surface -> splits; again while something changed (at most 3 rounds)
        struct Clean
        {
            bl::Surface s;
            std::vector<bl::CurveEdge> curves;
            long rounds = 0, nSplit = 0, nCollapse = 0, nMicro = 0, nFin = 0;
            bool ok = true;
            std::string why;
        };
        auto cleanRounds = [&](const Model& m, const bl::CapOptions& o) {
            Clean C;
            C.s = m.s, C.curves = m.curves;
            for (int round = 1; round <= 3; ++round)
            {
                std::vector<bl::CapTri> caps0;
                bl::scanMicroFeatures(C.s, mo, &C.curves, &o, &caps0);
                bl::MicroOptions m2 = mo;
                m2.capApexes = bl::capApexNodes(caps0);
                for (auto& cp : caps0)
                    if (cp.action == bl::CapAction::Collapse) m2.capCollapses.push_back({cp.c, cp.keep});
                bl::DegenerateRepair R = bl::repairDegenerateTriangles(C.s, C.curves, tol, maxLen, &m2);
                if (!R.ok) { C.ok = false, C.why = R.why; break; }
                const auto caps = bl::findCaps(R.out, bl::surfaceEdgeTris(R.out), R.outCurves, o);
                std::vector<bl::CapTri> done;
                std::vector<V3> pos;
                std::vector<int> ctag;
                for (auto& cp : caps)
                    if (cp.action == bl::CapAction::Split) done.push_back(cp), pos.push_back(cp.onCurve), ctag.push_back(cp.curve);
                if (!done.empty()) bl::applyCapSplits(R.out, R.outCurves, done, pos, ctag);
                C.s = R.out, C.curves = R.outCurves, C.rounds = round;
                C.nSplit += long(done.size()), C.nCollapse += R.nCapCollapse, C.nMicro += R.nMicro, C.nFin += R.nFin;
                if (R.merged.empty() && done.empty()) break;
                if (!bl::scanMicroFeatures(C.s, mo, &C.curves, &o).any()) break;
            }
            return C;
        };
        auto finalOk = [&](const std::string& name, Clean C) {
            bl::SurfaceCheck sc = bl::checkSurface(C.s, tol);
            checkTrue(name + ": valid closed oriented surface", C.why, "ok", C.ok && sc.ok() && sc.nShells == 1);
            check(name + ": enclosed volume of the unit cube", "", 1.0, sc.volume, 1e-9);
            check(name + ": no micro feature / cap left", "", 0, double(bl::scanMicroFeatures(C.s, mo, &C.curves, &co).any()), 0);
            check(name + ": no standing triangle left", "", 0, standing(C.s), 0);
        };
        {
            // single cap: 1e-4 x |pq| from the middle of the curve edge (gen5: 0.26 um from a 2.93 mm segment = 9e-5)
            Model m = makeCube(4);
            const Cap1 k = addCap(m, 1, 0.5, 1e-4 * 0.25, 2, true);
            const size_t nTri0 = m.s.tri.size();
            check("single cap: scan finds one cap", "distance 1e-4 x |pq|", 1, double(bl::scanMicroFeatures(m.s, mo, &m.curves, &co).nCaps), 0);
            check("single cap: it stands across the wall", "", 1, standing(m.s), 0);
            const auto caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, co);
            check("single cap: findCaps lists one", "", 1, double(caps.size()), 0);
            if (caps.size() == 1)
            {
                check("single cap: apex", "", double(k.c), double(caps[0].c), 0);
                check("single cap: apex across", "", double(k.d), double(caps[0].d), 0);
                checkTrue("single cap: split chosen", "u = 0.5", "split", caps[0].action == bl::CapAction::Split && !caps[0].doubleCap);
                check("single cap: curve", "", double(k.curve), double(caps[0].curve), 0);
                check("single cap: distance from the curve", "", 2.5e-5, caps[0].dist, 1e-12);
                bl::Surface o = m.s;
                std::vector<bl::CurveEdge> cv = m.curves;
                bl::applyCapSplits(o, cv, caps, {caps[0].onCurve}, {caps[0].curve});
                bl::SurfaceCheck sc = bl::checkSurface(o, tol);
                checkTrue("cap split: valid closed surface", "", "ok", sc.ok());
                check("cap split: enclosed volume of the unit cube", "", 1.0, sc.volume, 1e-12);
                check("cap split: triangle count unchanged (cap out, one in)", "", double(nTri0), double(o.tri.size()), 0);
                check("cap split: c on the curve", "", 1, double(o.nodeDim[size_t(k.c)]), 0);
                int nCurveC = 0;
                for (auto& ce : cv) nCurveC += ce.a == k.c || ce.b == k.c;
                check("cap split: two curve edges at c", "", 2, double(nCurveC), 0);
                check("cap split: no cap left", "", 0, double(bl::findCaps(o, bl::surfaceEdgeTris(o), cv, co).size()), 0);
                check("cap split: no standing triangle", "", 0, standing(o), 0);
            }
            finalOk("single cap, rounds", cleanRounds(m, co));
        }
        {
            // the chord rule of the prototype (distance from the chord <= 0.02 |ab|) is a sag rule: a cap at 0.03 |ab| from the chord
            // of a curve of small radius (the apex ON the curve) was missed (faceSize 8 of gen5: 0.0207)
            Model m = makeCube(4);
            const Cap1 k = addCap(m, 1, 0.5, 0.03 * 0.25);
            bl::CapOptions oc = co;
            // the curve of (p, q): the circle in the plane z = 1 through p, q and the apex point (sag 0.03 |pq|)
            const V3 P0 = m.s.x[k.p], Q0 = m.s.x[k.q], top = m.s.x[k.c];
            const double half = 0.5 * norm(Q0 - P0), sag = norm(top - k.foot), R = (half * half + sag * sag) / (2 * sag);
            const V3 centre = top + (-R) * V3{0, 1, 0};
            const int cid = k.curve;
            oc.closest = [&, cid, centre, R](int curve, const V3& x, V3& on, double& par) {
                if (curve != cid) { on = x, par = 0; return false; }
                V3 d = x - centre;
                d.z = 0;
                on = centre + (R / norm(d)) * d;
                par = on.x;
                return true;
            };
            const auto caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, oc);
            check("curved curve: apex on the curve at a sag of 0.03 |ab|: one cap", "", 1, double(caps.size()), 0);
            checkTrue("curved curve: split chosen", "", "split", caps.size() == 1 && caps[0].action == bl::CapAction::Split);
            check("curved curve: distance from the curve ~ 0", "", 0, caps.empty() ? 1.0 : caps[0].dist, 1e-12);
            // the same apex without the curve (the chord stands in): 0.03 |ab| from it, not a cap
            check("straight curve: the same apex 0.03 |ab| from it is not a cap", "", 0,
                  double(bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, co).size()), 0);
        }
        {
            // harmless flat triangles: a sliver inside face 2 (no curve edge) and an apex 0.01 |ab| from a curve edge
            Model m = makeCube(4);
            addCap(m, 1, 0.5, 0.01 * 0.25);
            check("apex 0.01 |ab| from a straight curve: not a cap", "limit 1e-3 |ab|", 0,
                  double(bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, co).size()), 0);
            Model f = makeCube(4);
            {
                // split the face-2 diagonal (i, j) = (1, 1) - (2, 2) at a node 1e-6 off the diagonal: two flat slivers
                const int a = f.id.at({1, 1, 4}), b = f.id.at({2, 2, 4});
                std::vector<int> on;
                for (size_t t = 0; t < f.s.tri.size(); ++t)
                {
                    const auto& q = f.s.tri[t];
                    if ((q[0] == a || q[1] == a || q[2] == a) && (q[0] == b || q[1] == b || q[2] == b)) on.push_back(int(t));
                }
                const int c = int(f.s.x.size());
                f.s.x.push_back(0.5 * (f.s.x[a] + f.s.x[b]) + V3{1e-6, -1e-6, 0}), f.s.nodeDim.push_back(2), f.s.nodeTag.push_back(2);
                for (int t : on)
                {
                    auto q = f.s.tri[size_t(t)];
                    while (q[2] == a || q[2] == b) q = {q[2], q[0], q[1]};
                    f.s.tri[size_t(t)] = {q[0], c, q[2]};
                    f.s.tri.push_back({c, q[1], q[2]}), f.s.triFace.push_back(2), f.s.triPatch.push_back(1), f.s.triBL.push_back(1);
                }
            }
            check("flat slivers inside a face: no cap", "", 0, double(bl::findCaps(f.s, bl::surfaceEdgeTris(f.s), f.curves, co).size()), 0);
            check("flat slivers inside a face: not standing", "", 0, standing(f.s), 0);
            check("plain cube: no cap", "", 0, double(bl::findCaps(makeCube(5).s, bl::surfaceEdgeTris(makeCube(5).s), makeCube(5).curves, co).size()), 0);
            check("plain cube: no standing triangle", "", 0, standing(makeCube(5).s), 0);
        }
        {
            // seam: faces 2 and 3 are one CAD face (a closed face meets itself along the curve): the cap is still found
            Model m = makeCube(4);
            for (size_t t = 0; t < m.s.tri.size(); ++t)
                if (m.s.triFace[t] == 3) m.s.triFace[t] = 2, m.s.triPatch[t] = 1;
            for (size_t v = 0; v < m.s.x.size(); ++v)
                if (m.s.nodeDim[v] == 2 && m.s.nodeTag[v] == 3) m.s.nodeTag[v] = 2;
            addCap(m, 1, 0.5, 1e-4 * 0.25);
            const auto caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, co);
            check("seam curve (same face on both sides): one cap", "", 1, double(caps.size()), 0);
            const Clean C = cleanRounds(m, co);
            check("seam curve: split", "", 1, double(C.nSplit), 0);
            finalOk("seam curve", C);
        }
        {
            // apex near an end: u = 0.05 -> collapsed into p (no split, the curve mesh unchanged)
            Model m = makeCube(4);
            const Cap1 k = addCap(m, 1, 0.05, 1e-5 * 0.25);
            const auto caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, co);
            checkTrue("near-end apex (u = 0.05): collapse into p", "", "collapse -> p",
                      caps.size() == 1 && caps[0].action == bl::CapAction::Collapse && caps[0].keep == k.p);
            const Clean C = cleanRounds(m, co);
            check("near-end apex: one collapse", "", 1, double(C.nCollapse), 0);
            check("near-end apex: no split", "", 0, double(C.nSplit), 0);
            check("near-end apex: curve edges unchanged", "", double(m.curves.size()), double(C.curves.size()), 0);
            finalOk("near-end apex", C);
        }
        {
            // periodic: the curve periodic -> collapse instead of the split; the cap's own face periodic -> reported
            Model m = makeCube(4);
            const Cap1 k = addCap(m, 1, 0.5, 1e-4 * 0.25);
            bl::CapOptions op = co;
            op.periodicCurves.insert(k.curve);
            auto caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, op);
            checkTrue("periodic curve: collapse chosen", "", "collapse", caps.size() == 1 && caps[0].action == bl::CapAction::Collapse);
            const Clean C = cleanRounds(m, op);
            check("periodic curve: curve edges unchanged", "", double(m.curves.size()), double(C.curves.size()), 0);
            finalOk("periodic curve", C);
            bl::CapOptions of = co;
            of.periodicFaces.insert(2);
            caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, of);
            checkTrue("periodic cap face: reported, not repaired", "", "report", caps.size() == 1 && caps[0].action == bl::CapAction::Report);
            of.periodicFaces = {3};
            caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, of);
            checkTrue("periodic face across: collapse chosen", "", "collapse", caps.size() == 1 && caps[0].action == bl::CapAction::Collapse);
        }
        {
            // double cap: caps on both sides of one curve edge (faces 2 and 3), apexes back to back (a fin in the v32 sense):
            // the fin collapse is skipped, c is split, the second apex merges into the new curve node in round 2
            Model m = makeCube(4);
            const Cap1 k = addCap(m, 1, 0.5, 1e-4 * 0.25, 2, true); // both apexes below the chord in the plane y = 0: back to back
            // the face-3 triangle on (p, c) ... the curve edge is still (p, q) in face 3: put the second apex there
            Model& mm = m;
            const int n = mm.n, uu = mm.id.at({1, 0, n}), ww = mm.id.at({2, 0, n});
            const int tB = findTri(mm, uu, ww, 3);
            auto q0 = mm.s.tri[size_t(tB)];
            while (q0[2] == uu || q0[2] == ww) q0 = {q0[2], q0[0], q0[1]};
            const int c2 = int(mm.s.x.size());
            mm.s.x.push_back(k.foot + V3{0, 0, -0.7e-4 * 0.25}), mm.s.nodeDim.push_back(2), mm.s.nodeTag.push_back(3);
            mm.s.tri[size_t(tB)] = {q0[0], q0[1], c2};
            for (auto tr : {std::array<int, 3>{q0[0], c2, q0[2]}, std::array<int, 3>{c2, q0[1], q0[2]}})
                mm.s.tri.push_back(tr), mm.s.triFace.push_back(3), mm.s.triPatch.push_back(2), mm.s.triBL.push_back(1);
            checkTrue("double cap: closed surface", "", "ok", bl::checkSurface(m.s, tol).ok());
            const bl::MicroScan ms = bl::scanMicroFeatures(m.s, mo, &m.curves, &co);
            check("double cap: two caps counted", "", 2, double(ms.nCaps), 0);
            check("double cap: not counted as a fin", "", 0, double(ms.nFins), 0);
            check("double cap: v32 sees a fin", "", 1, double(bl::scanMicroFeatures(m.s, mo).nFins), 0);
            check("double cap: the cap folded onto face 3 stands (the other lies flat in face 3)", "", 1, standing(m.s), 0);
            const auto caps = bl::findCaps(m.s, bl::surfaceEdgeTris(m.s), m.curves, co);
            checkTrue("double cap: one entry, double, split", "", "double split",
                      caps.size() == 1 && caps[0].doubleCap && caps[0].action == bl::CapAction::Split);
            const Clean C = cleanRounds(m, co);
            check("double cap: no fin collapse", "", 0, double(C.nFin), 0);
            check("double cap: one split", "", 1, double(C.nSplit), 0);
            check("double cap: two rounds", "", 2, double(C.rounds), 0);
            finalOk("double cap", C);
            bool cGone = true, c2Gone = true;
            for (auto& q : C.s.tri)
                for (int v : q) cGone = cGone && v != k.c, c2Gone = c2Gone && v != c2;
            checkTrue("double cap: both apexes end in one curve node", "", "one kept on the curve, one removed",
                      cGone != c2Gone && C.s.nodeDim[size_t(cGone ? c2 : k.c)] == 1);
        }
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
