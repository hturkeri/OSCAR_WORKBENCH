// surf_tests.cpp - tests of the surface size field of the final pass (pm_surf.hpp): no Gmsh, no CAD file.
//   g++ -O1 -std=c++17 -I. tests/cpp/surf_tests.cpp -o surf_tests && ./surf_tests
// Synthetic carriers with closed-form answers: circle relations, in-face growth on the surface graph, no size
// transfer between unconnected sheets, proximity between parallel plates, thin solid plate, narrow strip, mm vs m.
#include "pm_surf.hpp"

#include <chrono>
#include <cstdio>
#include <random>
#include <string>

using namespace pmsf;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-46s | %-50s | exp %-18.12g | act %-18.12g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, bool ok)
{
    std::printf("%-46s | %-50s | exp %-18s | act %-18s | tol %-8s | %s\n", name.c_str(), input.c_str(), "true", ok ? "true" : "false", "exact", ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

// rectangle [x0,x1] x [y0,y1] at height z in the plane (u, v, w) -> (x, y, z) by 'axis' (0: normal x, 1: normal y,
// 2: normal z), nx x ny cells split into triangles, CAD face id 'face'; flip: reversed triangle orientation
static void addRect(Carrier& c, int axis, double w, double u0, double u1, int nu, double v0, double v1, int nv, int face, bool flip)
{
    const int base = int(c.x.size());
    for (int j = 0; j <= nv; ++j)
        for (int i = 0; i <= nu; ++i)
        {
            const double u = u0 + (u1 - u0) * i / nu, v = v0 + (v1 - v0) * j / nv;
            c.x.push_back(axis == 2 ? V3{u, v, w} : axis == 1 ? V3{u, w, v} : V3{w, u, v});
        }
    auto id = [&](int i, int j) { return base + j * (nu + 1) + i; };
    for (int j = 0; j < nv; ++j)
        for (int i = 0; i < nu; ++i)
        {
            std::array<int, 3> a{id(i, j), id(i + 1, j), id(i + 1, j + 1)}, b{id(i, j), id(i + 1, j + 1), id(i, j + 1)};
            if (flip) std::swap(a[1], a[2]), std::swap(b[1], b[2]);
            c.tri.push_back(a), c.triFace.push_back(face), c.tri.push_back(b), c.triFace.push_back(face);
        }
}
// closed box [0,X] x [0,Y] x [0,Z]; faces 1 z=0, 2 z=Z, 3 y=0, 4 y=Y, 5 x=0, 6 x=X (+ idOff); orientation mixed on purpose
static void addBox(Carrier& c, V3 lo, V3 hi, int n, int idOff)
{
    addRect(c, 2, lo.z, lo.x, hi.x, n, lo.y, hi.y, n, idOff + 1, false);
    addRect(c, 2, hi.z, lo.x, hi.x, n, lo.y, hi.y, n, idOff + 2, false);
    addRect(c, 1, lo.y, lo.x, hi.x, n, lo.z, hi.z, n, idOff + 3, true);
    addRect(c, 1, hi.y, lo.x, hi.x, n, lo.z, hi.z, n, idOff + 4, false);
    addRect(c, 0, lo.x, lo.y, hi.y, n, lo.z, hi.z, n, idOff + 5, true);
    addRect(c, 0, hi.x, lo.y, hi.y, n, lo.z, hi.z, n, idOff + 6, true);
}
static ProxResult runProx(Carrier& c, double N, double hMin, double scale, std::map<int, int>* signOut = nullptr)
{
    for (auto& p : c.x) p = scale * p;
    c.finish();
    TriBvh bvh;
    bvh.build(c.x, c.tri);
    const std::map<int, int> sign = fluidSideSigns(c, bvh);
    if (signOut) *signOut = sign;
    std::vector<char> wall(c.tri.size(), 1);
    ProxOptions o;
    o.cells = N, o.hMin = hMin * scale, o.dMax = 1e3 * scale;
    return proximity(c, bvh, sign, wall, wall, o);
}

// ---------------------------------------------------------------- CAD face rule fixtures (classifyEdges, v33.2)
// v33.1 body of pmsf::classifyEdges verbatim (angle + patch rule): the reference for 'cadFeatures off'
static EdgeClassResult classifyEdgesV331(const std::vector<V3>& x, const std::vector<std::array<int, 3>>& tri, const std::vector<int>& triPatch,
                                         const std::map<uint64_t, int>& curveOf, double featureAngleDeg)
{
    EdgeClassResult r;
    struct Half
    {
        uint64_t key;
        int t, e;
    };
    std::vector<Half> hs;
    for (size_t t = 0; t < tri.size(); ++t)
        for (int e = 0; e < 3; ++e) hs.push_back({edgeKey(tri[t][e], tri[t][(e + 1) % 3]), int(t), e});
    std::sort(hs.begin(), hs.end(), [](const Half& p, const Half& q) { return p.key < q.key || (p.key == q.key && p.t < q.t); });
    const double cosF = std::cos(featureAngleDeg * 3.14159265358979323846 / 180.0);
    for (size_t i = 0; i < hs.size();)
    {
        size_t j = i;
        while (j < hs.size() && hs[j].key == hs[i].key) ++j;
        if (j - i != 2)
        {
            ++r.nNonManifold;
            i = j;
            continue;
        }
        EdgeClass c;
        c.a = int(hs[i].key >> 32), c.b = int(hs[i].key & 0xffffffffu);
        const int t0 = hs[i].t, t1 = hs[i + 1].t;
        const V3 pa = x[c.a], pb = x[c.b], o0 = x[tri[t0][(hs[i].e + 2) % 3]], o1 = x[tri[t1][(hs[i + 1].e + 2) % 3]];
        const V3 n0 = cross(pb - pa, o0 - pa), n1 = cross(o1 - pa, pb - pa);
        const double m = norm(n0) * norm(n1), d = m > 0 ? dot(n0, n1) / m : 1.0;
        c.angleDeg = std::acos(std::max(-1.0, std::min(1.0, d))) * 180.0 / 3.14159265358979323846;
        c.patchDiffer = triPatch[t0] != triPatch[t1];
        const bool byAngle = d < cosF;
        c.feature = c.patchDiffer || byAngle;
        auto it = curveOf.find(hs[i].key);
        c.curve = it == curveOf.end() ? -1 : int(it->second);
        r.nFeature += c.feature, r.nPatch += c.patchDiffer, r.nAngle += !c.patchDiffer && byAngle;
        if (c.curve >= 0) ++r.nOnCurve, r.nCurveFeature += c.feature, r.nCurveSmooth += !c.feature;
        else r.nInteriorAngle += c.feature;
        r.edges.push_back(c);
        i = j;
    }
    return r;
}
struct TriSurf
{
    std::vector<V3> x;
    std::vector<std::array<int, 3>> tri;
    std::vector<int> patch, face;
    void add(std::array<int, 3> t, int f, int p = 0) { tri.push_back(t), face.push_back(f), patch.push_back(p); }
};
// strip along y (rows j = 0..rows), profile columns x = -2, -1, 0 | then 2 columns folded down by foldDeg about the
// y axis at x = 0; CAD face 1 left of x = 0, faceR right; seam edges (5 j + 2, 5 (j + 1) + 2)
static TriSurf foldStrip(double foldDeg, int rows, int faceR)
{
    TriSurf s;
    const double a = foldDeg * 3.14159265358979323846 / 180.0;
    for (int j = 0; j <= rows; ++j)
        for (int i = 0; i < 5; ++i)
        {
            const double u = i - 2.0;
            s.x.push_back(u <= 0 ? V3{u, double(j), 0} : V3{u * std::cos(a), double(j), -u * std::sin(a)});
        }
    for (int j = 0; j < rows; ++j)
        for (int i = 0; i < 4; ++i)
        {
            const int p = 5 * j + i, f = i < 2 ? 1 : faceR;
            s.add({p, p + 1, p + 6}, f), s.add({p, p + 6, p + 5}, f);
        }
    return s;
}
// needle: edge a = 0 (0,0,0) - b = 1 (1,0,0); face 1 triangle (0, 1, 2) on the far side (folded by foldDeg about x),
// face 2 triangle (1, 0, 3) with its far node 3 at (0.5, r, 0): height / edge = r;  node 3 also touches the
// triangle (3, 1, 4) of CAD face 'face34' (3: node 3 on the border of face 2; 2: node 3 inside face 2)
static TriSurf needleFix(double r, double foldDeg, int face34)
{
    TriSurf s;
    const double a = foldDeg * 3.14159265358979323846 / 180.0;
    s.x = {{0, 0, 0}, {1, 0, 0}, {0.5, -std::cos(a), -std::sin(a)}, {0.5, r, 0}, {1.5, r + 1, 0}};
    s.add({0, 1, 2}, 1), s.add({1, 0, 3}, 2), s.add({3, 1, 4}, face34);
    return s;
}
static EdgeClass findEdge(const EdgeClassResult& r, int a, int b)
{
    if (a > b) std::swap(a, b);
    for (auto& e : r.edges)
        if (e.a == a && e.b == b) return e;
    return EdgeClass{};
}
static EdgeClassResult cadClassify(const TriSurf& s, double ratio = 0.25, double angle = 40, const std::map<uint64_t, int>& curveOf = {})
{
    EdgeClassOptions o;
    o.featureAngleDeg = angle, o.cadFeatures = true, o.needleRatio = ratio;
    return classifyEdges(s.x, s.tri, s.patch, s.face, curveOf, o);
}
static bool sameAsV331(const EdgeClassResult& n, const EdgeClassResult& v)
{
    if (n.edges.size() != v.edges.size()) return false;
    for (size_t k = 0; k < n.edges.size(); ++k)
    {
        const EdgeClass &p = n.edges[k], &q = v.edges[k];
        if (p.a != q.a || p.b != q.b || p.curve != q.curve || p.feature != q.feature || p.patchDiffer != q.patchDiffer || p.angleDeg != q.angleDeg) return false;
        if (p.cad || p.needle) return false;
    }
    return n.nFeature == v.nFeature && n.nPatch == v.nPatch && n.nAngle == v.nAngle && n.nOnCurve == v.nOnCurve && n.nCurveFeature == v.nCurveFeature &&
           n.nCurveSmooth == v.nCurveSmooth && n.nInteriorAngle == v.nInteriorAngle && n.nNonManifold == v.nNonManifold && n.nCad == 0 && n.nNeedle == 0;
}

int main()
{
    const double pi = 3.14159265358979323846;
    // ---------------------------------------------------------------- circle relations [MAT]
    {
        const double R = 4.2, th = 18 * pi / 180;
        check("chord of 18 deg on R=4.2", "h = 2 R sin(theta/2)", 2 * 4.2 * std::sin(9 * pi / 180), chordLength(R, th), 1e-14);
        check("sagitta / R at 18 deg", "1 - cos(9 deg)", 0.01231165940486223, sagitta(R, th) / R, 1e-14);
        check("sagitta / R at 40 deg", "1 - cos(20 deg)", 0.06030737921409157, sagitta(1.0, 40 * pi / 180), 1e-14);
        check("curvatureSize(1/R) = chord", "kappa = 1/R", chordLength(R, th), curvatureSize(1 / R, th), 1e-14);
        check("chord angle of that chord", "inverse relation", 18.0, chordAngle(R, chordLength(R, th)) * 180 / pi, 1e-11);
        check("elements per circle at 18 deg", "2 pi / theta", 20.0, 2 * pi / chordAngle(R, curvatureSize(1 / R, th)), 1e-10);
        checkTrue("flat: no curvature request", "kappa = 0", curvatureSize(0.0, th) >= kNone);
        // a regular N-gon inscribed in the circle: every vertex on the circle, mid-chord deviation = sagitta
        const int N = 20;
        double dev = 0;
        for (int i = 0; i < N; ++i)
        {
            const double a0 = 2 * pi * i / N, a1 = 2 * pi * (i + 1) / N;
            const V3 m = 0.5 * (V3{R * std::cos(a0), R * std::sin(a0), 0} + V3{R * std::cos(a1), R * std::sin(a1), 0});
            dev = std::max(dev, R - norm(m));
        }
        check("20-gon mid-chord deviation", "= R (1 - cos(pi/20))", sagitta(R, th), dev, 1e-13);
    }
    // ---------------------------------------------------------------- in-face growth on one face: narrow part -> wide part
    {
        // one CAD face: strip x in [0,20], y in [0,1], 40 x 2 cells; fine request 0.1 at x = 0, everything else 5
        Carrier c;
        addRect(c, 2, 0, 0, 20, 40, 0, 1, 2, 1, false);
        c.finish();
        std::vector<double> h(c.x.size(), 5.0);
        for (size_t i = 0; i < c.x.size(); ++i)
            if (c.x[i].x == 0) h[i] = 0.1;
        const std::vector<double> h0 = h;
        const GrowthReport g = limitGrowth(c, h, 0.2);
        double worst = 0, enlarged = 0, exactErr = 0;
        for (size_t i = 0; i < c.x.size(); ++i)
        {
            enlarged = std::max(enlarged, h[i] - h0[i]);
            // along y = const lines the graph distance equals x (axis-aligned edges exist): h = min(5, 0.1 + 0.2 x)
            exactErr = std::max(exactErr, std::abs(h[i] - std::min(5.0, 0.1 + 0.2 * c.x[i].x)));
        }
        for (auto& t : c.tri)
            for (int k = 0; k < 3; ++k)
            {
                const int a = t[k], b = t[(k + 1) % 3];
                worst = std::max(worst, std::abs(h[a] - h[b]) / norm(c.x[a] - c.x[b]));
            }
        check("growth: closed form on the strip", "h = min(5, 0.1 + 0.2 x)", 0.0, exactErr, 1e-12);
        check("growth: max slope on edges", "<= alpha = 0.2", 0.2, worst, 1e-12);
        check("growth: no request enlarged", "max(h - h0)", 0.0, enlarged, 0.0);
        check("growth: report slope after", "report", 0.2, g.maxSlopeAfter, 1e-12);
        checkTrue("growth: report counts reduced nodes", "reduced > 0, edgesAbove > 0", g.reduced > 0 && g.edgesAbove > 0);
        // evaluation inside the face is the linear interpolation of the nodal field
        check("eval in face at x=3.3, y=0.4", "0.1 + 0.2 * 3.3", 0.76, c.eval(h, 2, 1, {3.3, 0.4, 0}), 1e-12);
        check("eval far off the face plane", "closest triangle", 0.76, c.eval(h, 2, 1, {3.3, 0.4, 0.05}), 1e-12);
    }
    // ---------------------------------------------------------------- no transfer through a thin solid wall
    {
        // two sheets 0.1 apart (the two sides of a thin wall), NOT connected on the surface; sheet A (face 1) has a
        // fine request, sheet B (face 2) none.  Straight-line growth would give B 0.1 + 0.2 * 0.1 = 0.12.
        Carrier c;
        addRect(c, 2, 0.0, 0, 10, 10, 0, 10, 10, 1, false);
        addRect(c, 2, 0.1, 0, 10, 10, 0, 10, 10, 2, true);
        c.finish();
        std::vector<double> h(c.x.size(), 4.0);
        for (size_t i = 0; i < c.x.size(); ++i)
            if (c.x[i].z == 0.0 && c.x[i].x == 5 && c.x[i].y == 5) h[i] = 0.1;
        limitGrowth(c, h, 0.2);
        check("thin wall: side B keeps its size", "face 2 at (5,5,0.1)", 4.0, c.eval(h, 2, 2, {5, 5, 0.1}), 0.0);
        check("thin wall: side A is fine", "face 1 at (5,5,0)", 0.1, c.eval(h, 2, 1, {5, 5, 0}), 1e-15);
        check("thin wall: query of face 2 near A", "entity lookup, not distance", 4.0, c.eval(h, 2, 2, {5, 5, 0.0}), 0.0);
        // connected through a shared curve the size does travel, by the surface path length (around the edge)
        Carrier d;
        addRect(d, 2, 0.0, 0, 10, 10, 0, 10, 10, 1, false);
        const int nA = int(d.x.size());
        addRect(d, 2, 0.1, 0, 10, 10, 0, 10, 10, 2, true);
        for (int j = 0; j <= 10; ++j) d.link.push_back({j * 11 + 10, nA + j * 11 + 10}); // join the x = 10 edges
        d.finish();
        std::vector<double> hd(d.x.size(), 4.0);
        for (int i = 0; i < nA; ++i)
            if (d.x[i].x == 5 && d.x[i].y == 5) hd[i] = 0.1;
        limitGrowth(d, hd, 0.2);
        check("joined at an edge: path around", "0.1 + 0.2 * (5 + 5)", 2.1, d.eval(hd, 2, 2, {5, 5, 0.1}), 1e-12);
    }
    // ---------------------------------------------------------------- periodic links: both sides identical
    {
        Carrier c;
        addRect(c, 2, 0.0, 0, 4, 4, 0, 4, 4, 1, false);
        const int nA = int(c.x.size());
        addRect(c, 2, 9.0, 0, 4, 4, 0, 4, 4, 2, false);
        for (int i = 0; i < nA; ++i) c.link.push_back({i, nA + i});
        c.finish();
        std::vector<double> h(c.x.size(), 3.0);
        h[nA + 12] = 0.2; // request on side B only
        limitGrowth(c, h, 0.2);
        double diff = 0;
        for (int i = 0; i < nA; ++i) diff = std::max(diff, std::abs(h[i] - h[nA + i]));
        check("periodic pair: identical fields", "max |hA - hB|", 0.0, diff, 0.0);
        check("periodic pair: request seen on side A", "node 12", 0.2, h[12], 0.0);
    }
    // ---------------------------------------------------------------- proximity: parallel plates, mm vs m
    for (double scale : {1.0, 1e-3})
    {
        const std::string u = scale == 1.0 ? " [mm]" : " [m]";
        Carrier c;
        addBox(c, {0, 0, 0}, {20, 20, 2}, 10, 0); // gap 2 between z = 0 and z = 2; side walls 20 apart
        std::map<int, int> sign;
        const ProxResult r = runProx(c, 4, 0.1, scale, &sign);
        double dLo = 1e300, dHi = 0;
        long nPl = 0;
        for (size_t t = 0; t < c.tri.size(); ++t)
            if (c.triFace[t] <= 2)
            {
                ++nPl;
                if (r.triClass[t] == PROX_OPPOSITE) dLo = std::min(dLo, r.triD[t]), dHi = std::max(dHi, r.triD[t]);
            }
        check("plates: gap D min" + u, "gap 2", 2 * scale, dLo, 1e-12 * scale);
        check("plates: gap D max" + u, "gap 2", 2 * scale, dHi, 1e-12 * scale);
        check("plates: all plate triangles opposite" + u, "400 triangles", 400, double(nPl), 0);
        long opp = 0;
        for (size_t t = 0; t < c.tri.size(); ++t) opp += c.triFace[t] <= 2 && r.triClass[t] == PROX_OPPOSITE;
        check("plates: accepted plate triangles" + u, "400", 400, double(opp), 0);
        double hMid = 0;
        for (size_t i = 0; i < c.x.size(); ++i)
            if (std::abs(c.x[i].x - 10 * scale) < 1e-9 * scale && std::abs(c.x[i].y - 10 * scale) < 1e-9 * scale && c.x[i].z == 0) hMid = r.hNode[i];
        check("plates: h_prox = D / N" + u, "2 / 4", 0.5 * scale, hMid, 1e-12 * scale);
        check("plates: nothing invalid" + u, "orientation by parity", 0, double(r.nClass[PROX_INVALID]), 0);
        check("plates: h_min never binding" + u, "0.5 > 0.1", 0, double(r.nodesHminBound), 0);
        // the side walls see each other at 20 (opposite), which is a real opposite wall as well
        double dSide = 0;
        for (size_t t = 0; t < c.tri.size(); ++t)
            if (c.triFace[t] == 5 && r.triClass[t] == PROX_OPPOSITE) dSide = std::max(dSide, r.triD[t]);
        check("plates: side walls 20 apart" + u, "x = 0 -> x = 20", 20 * scale, dSide, 1e-11 * scale);
        // h_min prevents N cells: reported, not hidden
        Carrier c2;
        addBox(c2, {0, 0, 0}, {20, 20, 2}, 10, 0);
        const ProxResult r2 = runProx(c2, 4, 0.8, scale);
        checkTrue("plates: h_min 0.8 binds (D / N = 0.5)" + u, "nodesHminBound > 0", r2.nodesHminBound > 0);
        check("plates: achievable D / h_min" + u, "2 / 0.8", 2.5, r2.cellsAtHminMin, 1e-9);
        double hb = 0;
        for (size_t i = 0; i < 121; ++i) // the nodes of the z = 0 plate (the box faces do not share nodes in this test)
            if (r2.hNode[i] < kNone) hb = std::max(hb, r2.hNode[i]);
        check("plates: h_prox floored at h_min" + u, "0.8", 0.8 * scale, hb, 1e-12 * scale);
    }
    // ---------------------------------------------------------------- thin solid plate inside the fluid, mm vs m
    for (double scale : {1.0, 1e-3})
    {
        const std::string u = scale == 1.0 ? " [mm]" : " [m]";
        // fluid box 20 x 20 x 10; solid plate 10 x 10 x 0.2 with its lower side at z = 4 (faces 11 bottom, 12 top)
        Carrier c;
        addBox(c, {0, 0, 0}, {20, 20, 10}, 10, 0);
        addBox(c, {5, 5, 4}, {15, 15, 4.2}, 10, 10);
        const ProxResult r = runProx(c, 4, 0.01, scale);
        double dBot = 0, dBotMin = 1e300, dTop = 0, dTopMin = 1e300;
        long nb = 0, nt = 0;
        for (size_t t = 0; t < c.tri.size(); ++t)
        {
            if (c.triFace[t] == 11 && r.triClass[t] == PROX_OPPOSITE) dBot = std::max(dBot, r.triD[t]), dBotMin = std::min(dBotMin, r.triD[t]), ++nb;
            if (c.triFace[t] == 12 && r.triClass[t] == PROX_OPPOSITE) dTop = std::max(dTop, r.triD[t]), dTopMin = std::min(dTopMin, r.triD[t]), ++nt;
        }
        check("thin plate: lower side sees the floor" + u, "D = 4, not thickness 0.2", 4 * scale, dBotMin, 1e-11 * scale);
        check("thin plate: lower side D max" + u, "D = 4", 4 * scale, dBot, 1e-11 * scale);
        check("thin plate: upper side sees the ceiling" + u, "D = 5.8", 5.8 * scale, dTopMin, 1e-11 * scale);
        check("thin plate: upper side D max" + u, "D = 5.8", 5.8 * scale, dTop, 1e-11 * scale);
        check("thin plate: all 400 plate triangles accepted" + u, "200 + 200", 400, double(nb + nt), 0);
        check("thin plate: smallest accepted D" + u, "4 (never 0.2)", 4 * scale, r.dMin, 1e-11 * scale);
        check("thin plate: nothing invalid" + u, "parity orientation", 0, double(r.nClass[PROX_INVALID]), 0);
        // the plate's thin side faces (height 0.2) look outwards to the box walls 5 away
        double dEdge = 1e300;
        for (size_t t = 0; t < c.tri.size(); ++t)
            if (c.triFace[t] >= 13 && r.triClass[t] == PROX_OPPOSITE) dEdge = std::min(dEdge, r.triD[t]);
        check("thin plate: rim faces see the box walls" + u, "D = 5", 5 * scale, dEdge, 1e-11 * scale);
    }
    // ---------------------------------------------------------------- oblique hit (corner) and open boundary are not gaps
    {
        Carrier c;
        addBox(c, {0, 0, 0}, {4, 4, 4}, 4, 0);
        c.finish();
        TriBvh bvh;
        bvh.build(c.x, c.tri);
        const std::map<int, int> sign = fluidSideSigns(c, bvh);
        std::vector<char> wall(c.tri.size(), 1), src(c.tri.size(), 0);
        for (size_t t = 0; t < c.tri.size(); ++t) wall[t] = c.triFace[t] != 2, src[t] = c.triFace[t] == 1; // top (2) is an outlet
        ProxOptions o;
        o.cells = 2, o.dMax = 100;
        const ProxResult r = proximity(c, bvh, sign, src, wall, o);
        check("open boundary: floor sees the outlet", "32 source triangles -> open", 32, double(r.nClass[PROX_OPEN]), 0);
        check("open boundary: no request", "nodesRequested", 0, double(r.nodesRequested), 0);
    }
    // ---------------------------------------------------------------- narrow face (strip) width, mm vs m
    for (double scale : {1.0, 1e-3})
    {
        const std::string u = scale == 1.0 ? " [mm]" : " [m]";
        // strip 6 x 0.173 (face 1) meshed with triangles spanning it; its four curves 1 (y=0), 2 (x=6), 3 (y=w), 4 (x=0)
        Carrier c;
        const double w = 0.173;
        addRect(c, 2, 0, 0, 6, 6, 0, w, 1, 1, false);
        for (auto& p : c.x) p = scale * p;
        for (int i = 0; i < 6; ++i) c.seg.push_back({i, i + 1}), c.segCurve.push_back(1), c.seg.push_back({7 + i, 7 + i + 1}), c.segCurve.push_back(3);
        c.seg.push_back({6, 13}), c.segCurve.push_back(2), c.seg.push_back({0, 7}), c.segCurve.push_back(4);
        c.finish();
        std::vector<char> bnd(c.x.size(), 1);
        const WidthResult r = narrowWidth(c, bnd, 1, 0.559 * scale);
        check("strip: width found" + u, "0.173", w * scale, r.wMin, 1e-12 * scale);
        checkTrue("strip: h_min binding is reported" + u, "0.173 < 0.559", r.nodesHminBound > 0);
        check("strip: request floored at h_min" + u, "0.559", 0.559 * scale, r.hNode[3], 1e-15);
        // a wide face (6 x 6, interior nodes): corner triangles do not make a width
        Carrier d;
        addRect(d, 2, 0, 0, 6, 6, 0, 6, 6, 1, false);
        for (auto& p : d.x) p = scale * p;
        std::vector<char> bd(d.x.size(), 0);
        for (int i = 0; i < 6; ++i)
        {
            d.seg.push_back({i, i + 1}), d.segCurve.push_back(1), d.seg.push_back({42 + i, 42 + i + 1}), d.segCurve.push_back(3);
            d.seg.push_back({7 * i, 7 * i + 7}), d.segCurve.push_back(4), d.seg.push_back({7 * i + 6, 7 * i + 13}), d.segCurve.push_back(2);
        }
        for (auto& s : d.seg) bd[s[0]] = bd[s[1]] = 1;
        d.finish();
        const WidthResult rd = narrowWidth(d, bd, 1, 0.1 * scale);
        check("wide face: no width request" + u, "corner triangles excluded", 0, double(rd.nodesRequested), 0);
    }

    // ---------------------------------------------------------------- narrow-face band (narrowFaceSpread), mm vs m
    for (double scale : {1.0, 1e-3})
    {
        const std::string u = scale == 1.0 ? " [mm]" : " [m]";
        // strip y in [0, w] (CAD face 1, one row of spanning triangles) and its neighbour y in [w, w + 10] (face 2, 20
        // rows of 0.5); x in [0, 20], 40 columns of 0.5.  Curves: 1 (y = 0), 3 (y = w, shared), 2 / 4 (x = 20 / 0).
        const double w = 0.1, hBig = 5;
        const int nx = 40, ny = 21; // rows: y_0 = 0, y_1 = w, y_k = w + 0.5 (k - 1)
        auto build = [&](Carrier& c) {
            for (int j = 0; j <= ny; ++j)
                for (int i = 0; i <= nx; ++i) c.x.push_back(scale * V3{0.5 * i, j == 0 ? 0.0 : w + 0.5 * (j - 1), 0.0});
            auto id = [&](int i, int j) { return j * (nx + 1) + i; };
            for (int j = 0; j < ny; ++j)
                for (int i = 0; i < nx; ++i)
                {
                    const int f = j == 0 ? 1 : 2;
                    c.tri.push_back({id(i, j), id(i + 1, j), id(i + 1, j + 1)}), c.triFace.push_back(f);
                    c.tri.push_back({id(i, j), id(i + 1, j + 1), id(i, j + 1)}), c.triFace.push_back(f);
                }
            for (int i = 0; i < nx; ++i)
                c.seg.push_back({id(i, 0), id(i + 1, 0)}), c.segCurve.push_back(1), c.seg.push_back({id(i, 1), id(i + 1, 1)}), c.segCurve.push_back(3);
            for (int j = 0; j < ny; ++j)
                c.seg.push_back({id(0, j), id(0, j + 1)}), c.segCurve.push_back(4), c.seg.push_back({id(nx, j), id(nx, j + 1)}), c.segCurve.push_back(2);
            c.finish();
            return id;
        };
        Carrier c;
        auto id = build(c);
        std::vector<char> bnd(c.x.size(), 0);
        for (auto& s : c.seg) bnd[s[0]] = bnd[s[1]] = 1;
        const WidthResult r = narrowWidth(c, bnd, 1, 0.01 * scale);
        check("band: strip width" + u, "w = 0.1", w * scale, r.wMin, 1e-12 * scale);
        const int mid = 20; // x = 10, away from the strip ends
        checkTrue("band: neighbour interior has no width" + u, "row 2", r.wNode[id(mid, 2)] >= kNone);
        // v28 path: width joins the requests, growth 1.2 -> h = 0.1 + 0.2 d on the neighbour
        std::vector<double> h0(c.x.size(), hBig * scale);
        for (size_t i = 0; i < h0.size(); ++i) h0[i] = std::min(h0[i], r.hNode[i]);
        limitGrowth(c, h0, 0.2);
        check("v28 path: neighbour at d = 3" + u, "0.1 + 0.2 x 3", (0.1 + 0.6) * scale, h0[id(mid, 7)], 1e-12 * scale);
        // band: cells 3, aspect 1, gBase 1.2, gMax 1.3 -> g = clamp((5 / 0.1)^(1/3), 1.2, 1.3) = 1.3, h = 0.1 + 0.3 d
        std::vector<double> h1(c.x.size(), hBig * scale);
        const BandResult b1 = narrowBand(c, h1, r.wNode, 1, 1, 3, 1.2, 1.3, 0.01 * scale);
        check("band: strip node keeps the width size" + u, "0.1", w * scale, h1[id(mid, 0)], 1e-15 * scale);
        check("band: shared curve node" + u, "0.1", w * scale, h1[id(mid, 1)], 1e-15 * scale);
        check("band: neighbour at d = 1" + u, "0.1 + 0.3 x 1", 0.4 * scale, h1[id(mid, 3)], 1e-12 * scale);
        check("band: neighbour at d = 3" + u, "0.1 + 0.3 x 3", 1.0 * scale, h1[id(mid, 7)], 1e-12 * scale);
        check("band: far side, linear at 1.3" + u, "0.1 + 0.3 x 10", 3.1 * scale, h1[id(mid, 21)], 1e-12 * scale);
        check("band: growth ratio used" + u, "clamped to gMax 1.3", 1.3, b1.gMax, 1e-15);
        checkTrue("band: smaller than v28 nowhere far from the strip end" + u, "h1 >= h0", h1[id(mid, 7)] >= h0[id(mid, 7)]);
        // the curve is one-valued: the 1-D mesh of curve 3 sees the same size as both faces
        const V3 q = scale * V3{10.25, w, 0};
        check("band: curve = strip face" + u, "eval dim 1 vs dim 2 face 1", c.eval(h1, 1, 3, q), c.eval(h1, 2, 1, q), 1e-15 * scale);
        check("band: curve = neighbour face" + u, "eval dim 1 vs dim 2 face 2", c.eval(h1, 1, 3, q), c.eval(h1, 2, 2, q), 1e-15 * scale);
        // larger gMax: g = (5 / 0.1)^(1/3) exactly, hBase reached after 3 geometric cells
        std::vector<double> h2(c.x.size(), hBig * scale);
        narrowBand(c, h2, r.wNode, 1, 1, 3, 1.2, 10, 0.01 * scale);
        const double g3 = std::cbrt(50.0);
        check("band: free ratio (5/0.1)^(1/3) at d = 1" + u, "0.1 + (g - 1) x 1", (0.1 + (g3 - 1)) * scale, h2[id(mid, 3)], 1e-12 * scale);
        check("band: free ratio reaches hBase" + u, "min(5, 0.1 + (g - 1) 3) = 5", hBig * scale, h2[id(mid, 7)], 0.0);
        check("band: [MAT] 3 cells 0.1 g^k reach 5" + u, "0.1 (1 + g + g^2) (g - 1) + 0.1", hBig * scale,
              (0.1 + (g3 - 1) * 0.1 * (1 + g3 + g3 * g3)) * scale, 1e-12 * scale);
        // aspect 4 with one row across: the strip size along the strip is 4 w
        std::vector<double> h3(c.x.size(), hBig * scale);
        const BandResult b3 = narrowBand(c, h3, r.wNode, 1, 4, 3, 1.2, 1.3, 0.01 * scale);
        check("band: aspect 4 strip size" + u, "4 x 0.1", 0.4 * scale, h3[id(mid, 0)], 1e-15 * scale);
        check("band: aspect nodes counted" + u, "all sources", double(b3.sources), double(b3.aspectNodes), 0);
        // two rows across (N = 2): no aspect, h = w / 2
        std::vector<double> h4(c.x.size(), hBig * scale);
        narrowBand(c, h4, r.wNode, 2, 4, 3, 1.2, 1.3, 0.01 * scale);
        check("band: N = 2 ignores the aspect" + u, "0.1 / 2", 0.05 * scale, h4[id(mid, 0)], 1e-15 * scale);
        // never enlarges: a smaller existing request stays
        std::vector<double> h5(c.x.size(), hBig * scale);
        h5[id(mid, 1)] = 0.03 * scale;
        narrowBand(c, h5, r.wNode, 1, 1, 3, 1.2, 1.3, 0.01 * scale);
        check("band: smaller request kept" + u, "0.03", 0.03 * scale, h5[id(mid, 1)], 0.0);
    }

    // ---------------------------------------------------------------- feature-edge identity: wall decision vs lifted cap
    {
        // ridge along y: left face (CAD face 1) and right face (CAD face 2) meet at x = 0 with a 45 degree fold;
        // node ids: row j (y = j), columns x = -1, 0, 1  ->  3 j + {0, 1, 2}
        auto build = [](double foldDeg, std::vector<V3>& x, std::vector<std::array<int, 3>>& tri, std::vector<int>& face) {
            const double a = foldDeg * 3.14159265358979323846 / 180.0;
            for (int j = 0; j < 3; ++j)
            {
                x.push_back({-1, double(j), 0}), x.push_back({0, double(j), 0}), x.push_back({std::cos(a), double(j), -std::sin(a)});
            }
            for (int j = 0; j < 2; ++j)
                for (int i = 0; i < 2; ++i)
                {
                    const int p = 3 * j + i;
                    tri.push_back({p, p + 1, p + 4}), tri.push_back({p, p + 4, p + 3});
                    face.push_back(i + 1), face.push_back(i + 1);
                }
        };
        std::vector<V3> xw, xc;
        std::vector<std::array<int, 3>> tri, tri2;
        std::vector<int> face, face2;
        build(45, xw, tri, face);   // wall: 45 degree fold  (> featureAngle 40)
        build(30, xc, tri2, face2); // the lifted cap of the same triangles: smoothed directions left a 30 degree fold
        const std::vector<int> onePatch(tri.size(), 0);
        std::map<uint64_t, int> curveOf{{edgeKey(1, 4), 77}, {edgeKey(4, 7), 77}}; // the ridge is CAD curve 77
        const EdgeClassResult w = classifyEdges(xw, tri, onePatch, face, curveOf, 40.0), cp = classifyEdges(xc, tri, onePatch, face, curveOf, 40.0);
        auto find = [](const EdgeClassResult& r, int a, int b) {
            for (auto& e : r.edges)
                if (e.a == a && e.b == b) return e;
            return EdgeClass{};
        };
        check("ridge: wall angle", "45 degree fold", 45.0, find(w, 1, 4).angleDeg, 1e-10);
        checkTrue("ridge: feature on the wall", "45 > 40", find(w, 1, 4).feature == 1);
        check("ridge: CAD curve id carried", "curve 77", 77, find(w, 1, 4).curve, 0);
        checkTrue("ridge: the cap angle alone would lose it", "30 < 40", find(cp, 1, 4).feature == 0);
        // what the dual receives (same node ids on the cap): the wall decision, keyed by the edge
        std::map<uint64_t, char> wallFeature;
        for (auto& e : w.edges) wallFeature[edgeKey(e.a, e.b)] = e.feature;
        checkTrue("ridge: identity survives the lifted cap", "wallFeature[edge] = 1", wallFeature.at(edgeKey(1, 4)) == 1 && wallFeature.at(edgeKey(4, 7)) == 1);
        check("ridge: interior edges of a face", "no feature inside a flat CAD face", 0, double(w.nInteriorAngle), 0);
        // smooth CAD seam (fold 5 degrees, same patch): on a CAD curve but NOT a feature
        std::vector<V3> xs;
        std::vector<std::array<int, 3>> tri3;
        std::vector<int> face3;
        build(5, xs, tri3, face3);
        const EdgeClassResult sm = classifyEdges(xs, tri3, onePatch, face3, curveOf, 40.0);
        checkTrue("smooth seam: not a feature", "5 < 40, same patch", find(sm, 1, 4).feature == 0);
        check("smooth seam: counted as smooth CAD curve", "2 edges", 2, double(sm.nCurveSmooth), 0);
        // the same seam between two PATCHES is a feature (patch boundary), whatever the angle
        std::vector<int> twoPatch;
        for (int f : face3) twoPatch.push_back(f);
        const EdgeClassResult pb = classifyEdges(xs, tri3, twoPatch, face3, curveOf, 40.0);
        checkTrue("patch boundary: feature at any angle", "patch 1 | patch 2", find(pb, 1, 4).feature == 1 && find(pb, 1, 4).patchDiffer == 1);
        // orientation independence: reverse one triangle
        std::vector<std::array<int, 3>> triF = tri;
        std::swap(triF[0][1], triF[0][2]);
        const EdgeClassResult wf = classifyEdges(xw, triF, onePatch, face, curveOf, 40.0);
        check("ridge: orientation independent", "one triangle reversed", double(w.nFeature), double(wf.nFeature), 0);
    }
    // ---------------------------------------------------------------- CAD face rule + needle guard (v33.2, classifyEdges options)
    {
        const int rows = 3;
        auto seam = [](int j) { return std::make_pair(5 * j + 2, 5 * (j + 1) + 2); };
        // (1) coplanar seam between two CAD faces, one patch: a feature by the CAD face rule (tangent seam, no threshold)
        {
            const TriSurf s = foldStrip(0, rows, 2);
            const EdgeClassResult r = cadClassify(s);
            const EdgeClass e = findEdge(r, seam(1).first, seam(1).second);
            checkTrue("cad: coplanar seam of two faces", "0 deg, faces 1 | 2 -> cad = 1", e.faceDiffer == 1 && e.cad == 1 && e.feature == 1 && e.needle == 0);
            check("cad: every seam edge promoted", "rows = 3", rows, double(r.nCad), 0);
            check("cad: nothing else promoted", "nFeature = nCad", double(r.nCad), double(r.nFeature), 0);
            check("cad: nFaceDiffer", "3 seam edges", rows, double(r.nFaceDiffer), 0);
            check("cad: nAngle unchanged meaning", "no angle feature", 0, double(r.nAngle), 0);
            check("cad: no curve map -> not counted as interior angle", "nInteriorAngle", 0, double(r.nInteriorAngle), 0);
            checkTrue("cad: rule off (same surface)", "cadFeatures false -> feature 0", findEdge(classifyEdges(s.x, s.tri, s.patch, s.face, std::map<uint64_t, int>{}, 40.0), seam(1).first, seam(1).second).feature == 0);
        }
        // (2) soft fold 20 deg (below featureAngle 40): cad; (3) 50 deg: angle feature, not cad
        for (double fold : {8.0, 20.0, 39.9})
        {
            const EdgeClass e = findEdge(cadClassify(foldStrip(fold, rows, 2)), seam(0).first, seam(0).second);
            checkTrue("cad: soft fold " + std::to_string(int(fold)) + " deg", "< 40 -> cad = 1", e.cad == 1 && e.feature == 1 && e.patchDiffer == 0);
        }
        {
            const EdgeClassResult r = cadClassify(foldStrip(50, rows, 2));
            const EdgeClass e = findEdge(r, seam(0).first, seam(0).second);
            checkTrue("cad: 50 deg fold is an angle feature", "cad = 0, feature = 1", e.cad == 0 && e.feature == 1 && e.faceDiffer == 1);
            check("cad: 50 deg -> nAngle", "3 edges, nCad 0", rows, double(r.nAngle) + 100 * double(r.nCad), 0);
        }
        // (4) two patches: patch boundary, not cad
        {
            TriSurf s = foldStrip(10, rows, 2);
            s.patch = s.face;
            const EdgeClass e = findEdge(cadClassify(s), seam(0).first, seam(0).second);
            checkTrue("cad: two patches", "patchDiffer = 1, cad = 0, feature = 1", e.patchDiffer == 1 && e.cad == 0 && e.feature == 1);
        }
        // (5) the seam of ONE face (same face both sides, CAD curve known): not a feature
        {
            const TriSurf s = foldStrip(5, rows, 1);
            std::map<uint64_t, int> curveOf;
            for (int j = 0; j < rows; ++j) curveOf[edgeKey(seam(j).first, seam(j).second)] = 9;
            const EdgeClassResult r = cadClassify(s, 0.25, 40, curveOf);
            const EdgeClass e = findEdge(r, seam(0).first, seam(0).second);
            checkTrue("cad: seam of one face", "same face, curve 9 -> feature 0", e.curve == 9 && e.faceDiffer == 0 && e.cad == 0 && e.feature == 0);
            check("cad: seam of one face counted smooth", "nCurveSmooth = 3", rows, double(r.nCurveSmooth), 0);
            check("cad: seam of one face nFeature", "0", 0, double(r.nFeature), 0);
        }
        // (6) tangent seam plane -> arc (R = 1, 10 deg arc cells): the seam (5 deg between triangles) is cad, the arc's
        //     own 10 deg edges are inside one face and stay smooth
        {
            TriSurf s;
            const double d2r = 3.14159265358979323846 / 180.0;
            std::vector<std::pair<double, double>> prof{{-2, 0}, {-1, 0}, {0, 0}};
            for (int k = 1; k <= 3; ++k) prof.push_back({std::sin(10 * k * d2r), 1 - std::cos(10 * k * d2r)});
            const int nc = int(prof.size());
            for (int j = 0; j <= rows; ++j)
                for (auto& q : prof) s.x.push_back({q.first, double(j), q.second});
            for (int j = 0; j < rows; ++j)
                for (int i = 0; i + 1 < nc; ++i)
                {
                    const int p = nc * j + i, f = i < 2 ? 1 : 2;
                    s.add({p, p + 1, p + nc + 1}, f), s.add({p, p + nc + 1, p + nc}, f);
                }
            const EdgeClassResult r = cadClassify(s);
            const EdgeClass e = findEdge(r, 2, 2 + nc), arc = findEdge(r, 3, 3 + nc);
            checkTrue("cad: tangent seam plane | arc", "5 deg -> cad = 1", e.cad == 1 && std::abs(e.angleDeg - 5) < 1e-9);
            checkTrue("cad: arc edge inside its face", "10 deg, one face -> feature 0", arc.feature == 0 && arc.faceDiffer == 0 && std::abs(arc.angleDeg - 10) < 1e-9);
            check("cad: tangent seam nCad", "rows", rows, double(r.nCad), 0);
        }
        // (7) needle guard
        {
            const EdgeClass n = findEdge(cadClassify(needleFix(0.1, 0, 3)), 0, 1);
            checkTrue("needle: h/e = 0.1, far node on face border", "needle = 1, feature = 0", n.needle == 1 && n.feature == 0 && n.cad == 0 && n.faceDiffer == 1);
            const EdgeClassResult r = cadClassify(needleFix(0.1, 0, 3));
            check("needle: nNeedle", "1 (edge 0-1 only)", 1, double(r.nNeedle), 0);
            const EdgeClass in = findEdge(cadClassify(needleFix(0.1, 0, 2)), 0, 1);
            checkTrue("needle: far node inside its face", "h/e = 0.1 -> needle = 0, cad = 1", in.needle == 0 && in.cad == 1);
            const EdgeClass ang = findEdge(cadClassify(needleFix(0.1, 60, 3)), 0, 1);
            checkTrue("needle: 60 deg edge keeps the angle feature", "feature = 1, needle = 0, cad = 0", ang.feature == 1 && ang.needle == 0 && ang.cad == 0);
            TriSurf p2 = needleFix(0.1, 0, 3);
            p2.patch = {0, 1, 1};
            const EdgeClass pd = findEdge(cadClassify(p2), 0, 1);
            checkTrue("needle: patch boundary never guarded", "feature = 1, needle = 0", pd.feature == 1 && pd.patchDiffer == 1 && pd.needle == 0);
            // threshold boundaries (strict '<'): |e| = 1, so h/e = r exactly
            checkTrue("needle: h/e 0.249 < 0.25", "needle", findEdge(cadClassify(needleFix(0.249, 0, 3)), 0, 1).needle == 1);
            checkTrue("needle: h/e 0.25 = 0.25", "not a needle (strict)", findEdge(cadClassify(needleFix(0.25, 0, 3)), 0, 1).needle == 0);
            checkTrue("needle: h/e 0.251 > 0.25", "cad", findEdge(cadClassify(needleFix(0.251, 0, 3)), 0, 1).cad == 1);
            checkTrue("needle: ratio 0.15, h/e 0.2", "cad", findEdge(cadClassify(needleFix(0.2, 0, 3), 0.15), 0, 1).cad == 1);
            checkTrue("needle: ratio 0.40, h/e 0.39", "needle", findEdge(cadClassify(needleFix(0.39, 0, 3), 0.40), 0, 1).needle == 1);
            checkTrue("needle: ratio 0 disables the guard", "h/e 0.01 -> cad", findEdge(cadClassify(needleFix(0.01, 0, 3), 0.0), 0, 1).cad == 1);
            // scale invariance (mm vs m): the guard is a ratio
            for (double sc : {1e-3, 1e3})
            {
                TriSurf t = needleFix(0.1, 0, 3), u = needleFix(0.3, 0, 3);
                for (auto& q : t.x) q = sc * q;
                for (auto& q : u.x) q = sc * q;
                checkTrue("needle: scale " + std::string(sc < 1 ? "1e-3" : "1e3"), "0.1 needle, 0.3 cad",
                          findEdge(cadClassify(t), 0, 1).needle == 1 && findEdge(cadClassify(u), 0, 1).cad == 1);
            }
            // degenerate edge (|e| = 0) between two faces: needle
            TriSurf dg;
            dg.x = {{0, 0, 0}, {0, 0, 0}, {0, -1, 0}, {0, 1, 0}};
            dg.add({0, 1, 2}, 1), dg.add({1, 0, 3}, 2);
            checkTrue("needle: degenerate edge", "|e| = 0 -> needle = 1", findEdge(cadClassify(dg), 0, 1).needle == 1);
        }
        // (8) face label < 0 never differs (partial labels: lifted / unknown triangles)
        {
            TriSurf s = foldStrip(0, rows, 2);
            for (size_t t = 0; t < s.tri.size(); ++t)
                if (s.face[t] == 2) s.face[t] = -1;
            const EdgeClassResult r = cadClassify(s);
            check("cad: face -1 never differs", "nFaceDiffer = nCad = 0", 0, double(r.nFaceDiffer + r.nCad + r.nNeedle), 0);
        }
        // (9) cadFeatures off == v33.1 field by field (old signature and options form) on every fixture above
        {
            std::vector<TriSurf> all{foldStrip(0, rows, 2), foldStrip(20, rows, 2), foldStrip(45, rows, 2), foldStrip(5, rows, 1), needleFix(0.1, 0, 3),
                                     needleFix(0.1, 60, 3), needleFix(0.3, 30, 2)};
            all[2].patch = all[2].face;
            std::map<uint64_t, int> curveOf{{edgeKey(2, 7), 5}, {edgeKey(7, 12), 5}, {edgeKey(0, 1), 3}};
            bool ok = true;
            for (const TriSurf& s : all)
            {
                const EdgeClassResult v = classifyEdgesV331(s.x, s.tri, s.patch, curveOf, 40.0);
                EdgeClassOptions o;
                o.featureAngleDeg = 40;
                ok = ok && sameAsV331(classifyEdges(s.x, s.tri, s.patch, s.face, curveOf, 40.0), v) && sameAsV331(classifyEdges(s.x, s.tri, s.patch, s.face, curveOf, o), v);
            }
            checkTrue("cad off: identical to v33.1", "7 fixtures, all fields + counters", ok);
            // and with the rule on, a surface without any CAD face border gives the v33.1 result (class A)
            const TriSurf one = foldStrip(45, rows, 1);
            checkTrue("cad on, one face: identical to v33.1", "no face border -> class A", sameAsV331(cadClassify(one, 0.25, 40, curveOf), classifyEdgesV331(one.x, one.tri, one.patch, curveOf, 40.0)));
        }
        // (10) node numbering / triangle order / vertex rotation: the same decision per geometric edge
        {
            TriSurf s = foldStrip(12, 4, 2);
            // append a needle tip sharing nothing with the strip (offset)
            const TriSurf nd = needleFix(0.1, 0, 3);
            const int off = int(s.x.size());
            for (auto q : nd.x) s.x.push_back(q + V3{10, 0, 0});
            for (size_t t = 0; t < nd.tri.size(); ++t) s.add({nd.tri[t][0] + off, nd.tri[t][1] + off, nd.tri[t][2] + off}, nd.face[t] + 10);
            const EdgeClassResult r0 = cadClassify(s);
            std::mt19937 rng(12345);
            bool ok = true;
            for (int rep = 0; rep < 5; ++rep)
            {
                std::vector<int> perm(s.x.size());
                std::iota(perm.begin(), perm.end(), 0);
                std::shuffle(perm.begin(), perm.end(), rng);
                TriSurf q;
                q.x.resize(s.x.size());
                for (size_t i = 0; i < s.x.size(); ++i) q.x[perm[i]] = s.x[i];
                std::vector<int> order(s.tri.size());
                std::iota(order.begin(), order.end(), 0);
                std::shuffle(order.begin(), order.end(), rng);
                for (int t : order)
                {
                    std::array<int, 3> v{perm[s.tri[t][0]], perm[s.tri[t][1]], perm[s.tri[t][2]]};
                    std::rotate(v.begin(), v.begin() + (t + rep) % 3, v.end());
                    q.add(v, s.face[t], s.patch[t]);
                }
                const EdgeClassResult r1 = cadClassify(q);
                ok = ok && r1.nCad == r0.nCad && r1.nNeedle == r0.nNeedle && r1.nFeature == r0.nFeature && r1.nFaceDiffer == r0.nFaceDiffer;
                for (const EdgeClass& e : r0.edges)
                {
                    const EdgeClass f = findEdge(r1, perm[e.a], perm[e.b]);
                    ok = ok && f.feature == e.feature && f.cad == e.cad && f.needle == e.needle && f.faceDiffer == e.faceDiffer;
                }
            }
            checkTrue("cad: numbering independent", "5 permutations (nodes, triangles, rotation)", ok && r0.nCad == 5 && r0.nNeedle == 1); // 4 seam edges + the 2|3 edge of the tip
        }
        // (11) featureKeys: sorted keys of exactly the feature edges
        {
            const EdgeClassResult r = cadClassify(foldStrip(0, rows, 2));
            const std::vector<uint64_t> k = featureKeys(r);
            bool ok = long(k.size()) == r.nFeature && std::is_sorted(k.begin(), k.end());
            for (int j = 0; j < rows; ++j) ok = ok && std::binary_search(k.begin(), k.end(), edgeKey(seam(j).first, seam(j).second));
            checkTrue("featureKeys: sorted seam keys", "3 keys", ok);
        }
        // (12) cost: 200 x 200 grid of 4 CAD faces (80 k triangles) well under a second
        {
            TriSurf g;
            const int n = 200;
            for (int j = 0; j <= n; ++j)
                for (int i = 0; i <= n; ++i) g.x.push_back({double(i), double(j), 0.01 * std::sin(0.1 * i)});
            for (int j = 0; j < n; ++j)
                for (int i = 0; i < n; ++i)
                {
                    const int p = j * (n + 1) + i, f = (i < n / 2) + 2 * (j < n / 2);
                    g.add({p, p + 1, p + n + 2}, f), g.add({p, p + n + 2, p + n + 1}, f);
                }
            const auto t0 = std::chrono::steady_clock::now();
            const EdgeClassResult r = cadClassify(g);
            const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
            check("cad: grid of 4 faces nCad", "2 seams x 200 edges", 2 * n, double(r.nCad), 0);
            checkTrue("cad: 80 k triangles < 0.5 s", std::to_string(sec) + " s", sec < 0.5);
        }
    }
    // ---------------------------------------------------------------- CAD-constrained node regularisation and its roll-backs
    for (double scale : {1.0, 1e-3})
    {
        const std::string u = scale == 1.0 ? " [mm]" : " [m]";
        // plane patch 4 x 4 cells; interior nodes on CAD face 1 (dim 2), rim nodes on curves (dim 1), corners dim 0
        auto grid = [&](std::vector<V3>& x, std::vector<std::array<int, 3>>& tri, std::vector<int>& tf, std::vector<std::array<int, 2>>& seg,
                        std::vector<int>& dim, std::vector<int>& tag) {
            Carrier c;
            addRect(c, 2, 0, 0, 4, 4, 0, 4, 4, 1, false);
            x = c.x, tri = c.tri, tf = c.triFace;
            for (auto& p : x) p = scale * p;
            dim.assign(x.size(), 2), tag.assign(x.size(), 1);
            for (int j = 0; j <= 4; ++j)
                for (int i = 0; i <= 4; ++i)
                {
                    const int v = 5 * j + i;
                    const bool bi = i == 0 || i == 4, bj = j == 0 || j == 4;
                    if (bi && bj) dim[v] = 0;
                    else if (bi || bj) dim[v] = 1, tag[v] = bj ? (j == 0 ? 10 : 11) : (i == 0 ? 12 : 13);
                }
            for (int i = 0; i < 4; ++i) seg.push_back({i, i + 1}), seg.push_back({20 + i, 21 + i}), seg.push_back({5 * i, 5 * i + 5}), seg.push_back({5 * i + 4, 5 * i + 9});
        };
        std::vector<V3> x;
        std::vector<std::array<int, 3>> tri;
        std::vector<int> tf, dim, tag;
        std::vector<std::array<int, 2>> seg;
        grid(x, tri, tf, seg, dim, tag);
        auto onPlane = [&](int d, int t, V3& p) {
            p.z = 0;
            if (d == 1) // the four straight curves
            {
                if (t == 10) p.y = 0;
                if (t == 11) p.y = 4 * scale;
                if (t == 12) p.x = 0;
                if (t == 13) p.x = 4 * scale;
            }
            return true;
        };
        ImproveOptions o;
        std::vector<char> frozen(x.size(), 0);
        // (a) displaced interior node and displaced curve node are regularised; corners stay
        x[12] = scale * V3{2.6, 2.5, 0};
        x[2] = scale * V3{2.7, 0, 0};
        const V3 corner = x[0];
        ImproveReport r = improveSurface(x, tri, tf, seg, dim, tag, frozen, onPlane, nullptr, o);
        checkTrue("improve: nodes moved" + u, "moved > 0", r.moved > 0 && r.movedFace > 0 && r.movedCurve > 0);
        checkTrue("improve: worst quality not reduced" + u, "qMinAfter >= qMinBefore", r.qMinAfter >= r.qMinBefore);
        check("improve: curve node stays on its curve" + u, "y = 0", 0.0, x[2].y, 0.0);
        check("improve: curve node moved along the curve" + u, "towards x = 2", 2.0 * scale, x[2].x, 0.35 * scale);
        check("improve: corner fixed" + u, "CAD vertex", 0.0, norm(x[0] - corner), 0.0);
        check("improve: stays on the plane" + u, "z = 0", 0.0, x[12].z, 0.0);
        // (b) nothing to gain: no move at all
        std::vector<V3> y;
        std::vector<std::array<int, 3>> tri2;
        std::vector<int> tf2, dim2, tag2;
        std::vector<std::array<int, 2>> seg2;
        grid(y, tri2, tf2, seg2, dim2, tag2);
        const std::vector<V3> y0 = y;
        r = improveSurface(y, tri2, tf2, seg2, dim2, tag2, frozen, onPlane, nullptr, o);
        double mv = 0;
        for (size_t i = 0; i < y.size(); ++i) mv = std::max(mv, norm(y[i] - y0[i]));
        check("improve: regular mesh untouched" + u, "max move", 0.0, mv, 0.0);
        // (c) projection failure -> rolled back
        y[12] = scale * V3{2.6, 2.5, 0};
        std::vector<V3> yb = y;
        r = improveSurface(y, tri2, tf2, seg2, dim2, tag2, frozen, [](int, int, V3&) { return false; }, nullptr, o);
        mv = 0;
        for (size_t i = 0; i < y.size(); ++i) mv = std::max(mv, norm(y[i] - yb[i]));
        checkTrue("improve: failed projection rolled back" + u, "rejProjection > 0, no move", r.rejProjection > 0 && r.moved == 0 && mv == 0);
        // (d) projection that lands on another sheet (far from the candidate) -> rolled back
        r = improveSurface(y, tri2, tf2, seg2, dim2, tag2, frozen, [&](int, int, V3& p) { p.z = 3 * scale; return true; }, nullptr, o);
        mv = 0;
        for (size_t i = 0; i < y.size(); ++i) mv = std::max(mv, norm(y[i] - yb[i]));
        checkTrue("improve: jump to another sheet rolled back" + u, "rejProjection > 0, no move", r.rejProjection > 0 && r.moved == 0 && mv == 0);
        // (e) geometric deviation grows -> rolled back.  Synthetic deviation 10 - x: it grows when a centroid moves to
        //     smaller x, which is where the regularisation wants to take node 12 (from x = 2.6 towards 2.0)
        r = improveSurface(y, tri2, tf2, seg2, dim2, tag2, frozen, onPlane, [&](int, const V3& c) { return 10 * scale - c.x; }, o);
        checkTrue("improve: growing deviation rolled back" + u, "rejDeviation > 0, node 12 unchanged", r.rejDeviation > 0 && norm(y[12] - yb[12]) == 0);
        // (f) frozen node (periodic side) never moves
        std::vector<char> fr(y.size(), 0);
        fr[12] = 1;
        const V3 y12 = y[12];
        r = improveSurface(y, tri2, tf2, seg2, dim2, tag2, fr, onPlane, nullptr, o);
        check("improve: frozen node fixed" + u, "periodic side", 0.0, norm(y[12] - y12), 0.0);
        check("improve: frozen nodes counted" + u, "1", 1, double(r.frozen), 0);
        // (g) inversion: L-shaped ring, the ring mean lies outside the kernel -> the move would fold a triangle
        std::vector<V3> z{scale * V3{0.25, 0.5, 0}, scale * V3{0, 0, 0}, scale * V3{4, 0, 0}, scale * V3{4, 1, 0}, scale * V3{0.5, 1, 0}, scale * V3{0.5, 3, 0},
                          scale * V3{0, 3, 0}};
        std::vector<std::array<int, 3>> tz;
        for (int k = 1; k <= 6; ++k) tz.push_back({0, k, k % 6 + 1});
        const std::vector<int> fz(tz.size(), 1), dz{2, 0, 0, 0, 0, 0, 0}, gz(7, 1);
        const V3 z0 = z[0];
        ImproveOptions oi;
        oi.minGain = -1; // accept any quality: only the geometric guards can stop the move
        oi.sweeps = 1;
        r = improveSurface(z, tz, fz, {}, dz, gz, std::vector<char>(7, 0), [](int, int, V3& p) { p.z = 0; return true; }, nullptr, oi);
        checkTrue("improve: folding move rolled back" + u, "rejInverted = 1, node unchanged", r.rejInverted == 1 && norm(z[0] - z0) == 0);
    }
    // ---------------------------------------------------------------- triangle quality formulas
    {
        check("quality: equilateral", "q = 4 sqrt(3) A / sum l^2", 1.0, triQuality({0, 0, 0}, {1, 0, 0}, {0.5, std::sqrt(3.0) / 2, 0}), 1e-14);
        check("quality: right isosceles", "sqrt(3)/2", std::sqrt(3.0) / 2, triQuality({0, 0, 0}, {1, 0, 0}, {0, 1, 0}), 1e-14);
        check("min angle: right isosceles", "45 deg", 45.0, triMinAngleDeg({0, 0, 0}, {1, 0, 0}, {0, 1, 0}), 1e-11);
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
