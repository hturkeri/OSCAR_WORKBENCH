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
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
