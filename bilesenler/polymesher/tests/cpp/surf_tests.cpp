// surf_tests.cpp - tests of the surface size field of the final pass (pm_surf.hpp): no Gmsh, no CAD file.
//   g++ -O1 -std=c++17 -I. tests/cpp/surf_tests.cpp -o surf_tests && ./surf_tests
// Synthetic carriers with closed-form answers: circle relations, in-face growth on the surface graph, no size
// transfer between unconnected sheets, proximity between parallel plates, thin solid plate, narrow strip, mm vs m.
#include "pm_surf.hpp"

#include <cstdio>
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
