// dual_tests.cpp - unit tests of pm_dual.hpp (tet -> poly conversion rules, candidate rules, smoothing formulas,
// gated merge with rollback, split piece guard).  Plain main(), no framework.  Build and run (from the repository root):
//   g++ -O1 -std=c++17 -I. tests/cpp/dual_tests.cpp -o dual_tests && ./dual_tests
// Every check prints: name | input | expected | actual | tolerance | PASS/FAIL.  Exit code 1 if any check fails.
// These are tests of THIS implementation; they prove no equivalence with any other software.
#include "pm_dual.hpp"

#include <cstdio>
#include <random>
#include <string>

using namespace pmd;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-50s | %-56s | exp %-22.15g | act %-22.15g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-50s | %-56s | exp %-22s | act %-22s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)", "exact",
                ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static std::string fmt(const char* f, double a = 0, double b = 0, double c = 0)
{
    char buf[160];
    std::snprintf(buf, sizeof buf, f, a, b, c);
    return buf;
}

// ---- a small closed test mesh: an nx x ny x nz block of unit hexahedra, optionally with one grid plane moved
static Work block(int nx, int ny, int nz, double h = 1.0)
{
    Work W;
    auto pid = [&](int i, int j, int k) { return i + (nx + 1) * (j + (ny + 1) * k); };
    auto cid = [&](int i, int j, int k) { return i + nx * (j + ny * k); };
    for (int k = 0; k <= nz; ++k)
        for (int j = 0; j <= ny; ++j)
            for (int i = 0; i <= nx; ++i) W.pts.push_back({h * i, h * j, h * k});
    W.nCells = nx * ny * nz;
    auto add = [&](std::vector<int> v, int a, int b) {
        if (a < 0) { std::swap(a, b); std::reverse(v.begin(), v.end()); }
        if (b >= 0 && a > b) { std::swap(a, b); std::reverse(v.begin(), v.end()); }
        W.faces.push_back(v), W.c0.push_back(a), W.c1.push_back(b), W.patch.push_back(b < 0 ? 0 : -1);
    };
    for (int k = 0; k < nz; ++k)
        for (int j = 0; j < ny; ++j)
            for (int i = 0; i <= nx; ++i) // x-normal faces, normal +x: from cell (i-1) to cell i
                add({pid(i, j, k), pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i, j, k + 1)}, i > 0 ? cid(i - 1, j, k) : -1, i < nx ? cid(i, j, k) : -1);
    for (int k = 0; k < nz; ++k)
        for (int j = 0; j <= ny; ++j)
            for (int i = 0; i < nx; ++i)
                add({pid(i, j, k), pid(i, j, k + 1), pid(i + 1, j, k + 1), pid(i + 1, j, k)}, j > 0 ? cid(i, j - 1, k) : -1, j < ny ? cid(i, j, k) : -1);
    for (int k = 0; k <= nz; ++k)
        for (int j = 0; j < ny; ++j)
            for (int i = 0; i < nx; ++i)
                add({pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)}, k > 0 ? cid(i, j, k - 1) : -1, k < nz ? cid(i, j, k) : -1);
    return W;
}
static void markBoundary(Work& W)
{
    W.prot.assign(W.pts.size(), 0);
    for (size_t f = 0; f < W.faces.size(); ++f)
        if (W.c1[f] < 0)
            for (int v : W.faces[f]) W.prot[v] = 1;
}
static bool sameMesh(const Work& a, const Work& b)
{
    if (a.faces != b.faces || a.fDead != b.fDead || a.pDead != b.pDead || a.pf != b.pf || a.cf != b.cf) return false;
    for (size_t i = 0; i < a.pts.size(); ++i)
        if (a.pts[i].x != b.pts[i].x || a.pts[i].y != b.pts[i].y || a.pts[i].z != b.pts[i].z) return false;
    for (size_t i = 0; i < a.fC.size(); ++i)
        if (a.fC[i].x != b.fC[i].x || a.fS[i].z != b.fS[i].z || a.fS[i].x != b.fS[i].x || a.fFlat[i] != b.fFlat[i]) return false;
    for (size_t i = 0; i < a.cV.size(); ++i)
        if (a.cV[i] != b.cV[i] || a.cC[i].x != b.cC[i].x) return false;
    return true;
}

// (v33.2) boundary polygons of a flat wall as the dual builds them: per node, the fan of its triangles (counter-
// clockwise) cut at feature edges into sectors; corners: triangle centres (point nT0 + t) and, on an open sector,
// the two feature edge middles (points -1: not a triangle).  n x n grid of the unit square, two triangles per quad;
// CAD face 1 for x < xs, face 2 beyond (the seam on the grid line x = xs).
struct FlatWall
{
    std::vector<std::array<double, 2>> x;
    std::vector<std::array<int, 3>> tri;
    std::vector<int> face;
};
static FlatWall flatWall(int n, int seamCol)
{
    FlatWall w;
    for (int j = 0; j <= n; ++j)
        for (int i = 0; i <= n; ++i) w.x.push_back({double(i), double(j)});
    auto id = [&](int i, int j) { return j * (n + 1) + i; };
    for (int j = 0; j < n; ++j)
        for (int i = 0; i < n; ++i)
        {
            const int f = i < seamCol ? 1 : 2;
            w.tri.push_back({id(i, j), id(i + 1, j), id(i + 1, j + 1)}), w.face.push_back(f);
            w.tri.push_back({id(i, j), id(i + 1, j + 1), id(i, j + 1)}), w.face.push_back(f);
        }
    return w;
}
static uint64_t fwKey(int a, int b) { return a < b ? (uint64_t(uint32_t(a)) << 32) | uint32_t(b) : (uint64_t(uint32_t(b)) << 32) | uint32_t(a); }
static void flatWallPolygons(const FlatWall& w, const std::vector<uint64_t>& feat, int nT0, std::vector<int>& fStart, std::vector<int>& fNodes)
{
    fStart.assign(1, 0), fNodes.clear();
    const int nV = int(w.x.size());
    for (int v = 0; v < nV; ++v)
    {
        std::vector<std::pair<double, int>> ring;
        for (int t = 0; t < int(w.tri.size()); ++t)
        {
            const auto& q = w.tri[size_t(t)];
            if (q[0] != v && q[1] != v && q[2] != v) continue;
            const double cx = (w.x[size_t(q[0])][0] + w.x[size_t(q[1])][0] + w.x[size_t(q[2])][0]) / 3 - w.x[size_t(v)][0];
            const double cy = (w.x[size_t(q[0])][1] + w.x[size_t(q[1])][1] + w.x[size_t(q[2])][1]) / 3 - w.x[size_t(v)][1];
            ring.push_back({std::atan2(cy, cx), t});
        }
        std::sort(ring.begin(), ring.end());
        const int deg = int(ring.size());
        if (deg < 6) continue; // interior nodes only (a closed fan)
        auto shared = [&](int ta, int tb) { // the far node of the edge (v, w) shared by two triangles
            for (int a : w.tri[size_t(ta)])
                for (int b : w.tri[size_t(tb)])
                    if (a == b && a != v) return a;
            return -1;
        };
        std::vector<char> cut(size_t(deg), 0); // cut[i]: the edge between ring i and i + 1 is a feature
        int nCut = 0;
        for (int i = 0; i < deg; ++i)
        {
            const int o = shared(ring[size_t(i)].second, ring[size_t((i + 1) % deg)].second);
            cut[size_t(i)] = std::binary_search(feat.begin(), feat.end(), fwKey(v, o));
            nCut += cut[size_t(i)];
        }
        if (!nCut)
        {
            for (auto& r : ring) fNodes.push_back(nT0 + r.second);
            fStart.push_back(int(fNodes.size()));
            continue;
        }
        int start = 0;
        while (!cut[size_t(start)]) ++start;
        for (int k = 1; k <= deg; ++k)
        {
            const int i = (start + k) % deg;
            if (fNodes.size() == size_t(fStart.back())) fNodes.push_back(-1); // middle of the entering feature edge
            fNodes.push_back(nT0 + ring[size_t(i)].second);
            if (cut[size_t(i)]) fNodes.push_back(-1), fStart.push_back(int(fNodes.size()));
        }
    }
}

int main()
{
    std::mt19937_64 rng(20261120);
    std::uniform_real_distribution<double> U(-1.0, 1.0);
    auto rnd = [&] { return V3{U(rng), U(rng), U(rng)}; };

    std::printf("=== A. circumcentre: closed form against the independent linear solve (100000 random non-singular tets)\n");
    {
        double worst = 0, worstEq = 0;
        long n = 0, nOutside = 0;
        while (n < 100000)
        {
            V3 p[4] = {rnd(), rnd(), rnd(), rnd()};
            TetBase t = tetBase(p[0], p[1], p[2], p[3]);
            if (t.D < 0) std::swap(p[2], p[3]), t = tetBase(p[0], p[1], p[2], p[3]);
            const double m = tetM3(t);
            if (!(t.D * t.D > 1e-6 * m * m * m)) continue; // non-singular sample: D / m^1.5 > 1e-3
            ++n;
            const V3 o = circumcentre(p[0], t);
            V3 ol;
            if (!circumcentreLinear(p[0], t, ol)) { worst = 1e300; break; }
            const double R = norm(o - p[0]);
            worst = std::max(worst, norm(o - ol) / R);
            for (int i = 1; i < 4; ++i) worstEq = std::max(worstEq, std::abs(norm(o - p[i]) - R) / R);
            const auto l = barycentric(p[0], p[1], p[2], p[3], o);
            nOutside += l[0] < 0 || l[1] < 0 || l[2] < 0 || l[3] < 0;
        }
        check("largest |o_closed - o_linear| / R", "100000 tets, D^2 > 1e-6 m^3, coordinates in [-1,1]", 0, worst, 1e-9);
        check("largest | |o - p_i| - R | / R (equidistance)", "same tets", 0, worstEq, 1e-9);
        checkTrue("circumcentre outside the tet occurs", fmt("%.0f of 100000 tets", double(nOutside)), "some outside", nOutside > 0);
        std::printf("    measured: largest relative difference closed form / linear solve = %.3e; equidistance error = %.3e; outside the tet: %ld\n", worst, worstEq, nOutside);
    }
    const double s2 = std::sqrt(2.0), s3 = std::sqrt(3.0);
    // regular tet, positively oriented
    const V3 r0{1, 1, 1}, r1{-1, 1, -1}, r2{1, -1, -1}, r3{-1, -1, 1};

    std::printf("=== B. vertex order, distortion measures\n");
    {
        check("regular tet: D > 0 for the stated order", "(1,1,1),(-1,1,-1),(1,-1,-1),(-1,-1,1)", 16.0, tetBase(r0, r1, r2, r3).D, 1e-12);
        int br = -1;
        check("regular tet: S_size = 0", "V_ideal = 8/(9 sqrt 3) R^3", 0, tetSizeDistortion(r0, r1, r2, r3, &br), 1e-14);
        checkTrue("regular tet: normal branch", "", "branch 0", br == 0);
        check("regular tet: S_shape = 0", "1 - 6 sqrt2 V / m6^1.5", 0, tetShapeDistortion(r0, r1, r2, r3), 1e-14);
        check("kIdealTet = 8 / (9 sqrt 3)", "", 8.0 / (9.0 * s3), kIdealTet, 1e-15);
        // corner tet (0,0,0),(1,0,0),(0,1,0),(0,0,1): V = 1/6, R = sqrt(3)/2
        const V3 a{0, 0, 0}, b{1, 0, 0}, c{0, 1, 0}, d{0, 0, 1};
        check("corner tet: S_size", "V=1/6, R=sqrt(3)/2 -> 1 - (1/6)/(8/(9 sqrt3) (sqrt3/2)^3) = 0.5", 0.5, tetSizeDistortion(a, b, c, d), 1e-14);
        check("corner tet: S_shape", "m6 = 1.5 -> 1 - sqrt2/1.5^1.5", 1 - s2 / std::pow(1.5, 1.5), tetShapeDistortion(a, b, c, d), 1e-14);
        // collapsing volume
        const double Sflat = tetSizeDistortion(a, b, c, V3{0.3, 0.3, 1e-3});
        check("flat tet: S_size -> 1", "apex 1e-3 above the base", 1.0, Sflat, 1e-8);
        checkTrue("flat tet: S_size < 1 (not clipped)", "", "< 1", Sflat < 1.0);
        // inverted: negative ratio branch
        const double Sinv = tetSizeDistortion(a, c, b, d, &br);
        check("inverted corner tet: S_size = 1 - q = 1.5", "q = -0.5", 1.5, Sinv, 1e-14);
        checkTrue("inverted tet: negative branch reported", "", "branch 1", br == 1);
        check("negative ratio just below zero: q' = min(q, -2.22e-13)", "q = -1e-300", 1.0 + 2.220446049250313e-13, sizeDistortionFromRatio(-1e-300, &br), 1e-16);
        checkTrue("-> S strictly above 1 (never clipped to [0,1])", "q = -1e-300", "> 1", sizeDistortionFromRatio(-1e-300) > 1.0 && br == 1);
        check("q = 0 exactly: normal branch, S = 1", "", 1.0, sizeDistortionFromRatio(0.0, &br), 0);
        checkTrue("q = 0: branch 0", "", "branch 0", br == 0);
        check("D = 0: degenerate branch S = 1", "four coplanar points", 1.0, tetSizeDistortion(a, b, c, V3{1, 1, 0}, &br), 0);
        checkTrue("D = 0: branch 2", "", "branch 2", br == 2);
        check("inverted tet: S_shape > 1", "corner tet with two vertices swapped", 1 + s2 / std::pow(1.5, 1.5), tetShapeDistortion(a, c, b, d), 1e-14);
    }

    std::printf("=== C. degeneracy trigger D^2 <= k m^3: scale consistency (mm against m)\n");
    {
        const double k = 1.3888858201e-26;
        // tet with base edges ~1 and height h: D = h, m = (1 + 1 + ~0.18)/3
        auto mk = [&](double h, double sc, V3 p[4]) {
            p[0] = {0, 0, 0}, p[1] = {sc, 0, 0}, p[2] = {0, sc, 0}, p[3] = {0.3 * sc, 0.3 * sc, h * sc};
        };
        V3 p[4];
        mk(1e-12, 1, p);
        checkTrue("height 1e-12 of unit base: not degenerate", "D^2 = 1e-24 > k m^3 ~ 5e-27", "false", !tetDegenerate(tetBase(p[0], p[1], p[2], p[3]), k));
        mk(5e-14, 1, p);
        checkTrue("height 5e-14 of unit base: degenerate", "D^2 = 2.5e-27 <= k m^3 ~ 5e-27", "true", tetDegenerate(tetBase(p[0], p[1], p[2], p[3]), k));
        long diff = 0, nDeg = 0, n = 0, diff2 = 0, nBand = 0;
        std::uniform_real_distribution<double> E(-16.0, -10.0);
        for (int i = 0; i < 200000; ++i)
        {
            const double h = std::pow(10.0, E(rng));
            V3 q0 = rnd(), e1 = rnd(), e2 = rnd();
            V3 nrm = cross(e1, e2);
            const double nl = norm(nrm);
            if (!(nl > 0.05)) continue;
            const V3 q1 = q0 + e1, q2 = q0 + e2, q3 = q0 + 0.3 * e1 + 0.4 * e2 + (h / nl) * nrm;
            const TetBase tm = tetBase(q0, q1, q2, q3);
            const double m = tetM3(tm), ratio = tm.D * tm.D / (k * m * m * m);
            // |D| at the threshold is ~1e-13 L^3, a few hundred rounding units of the triple product: within 1 % of the
            // threshold the rounding of a non-binary scale factor decides, so that band is excluded here (the exact
            // identity for binary scale factors is checked below without any band)
            if (ratio > 0.98 && ratio < 1.02)
            {
                bool same2 = true;
                for (double sc : {1024.0, 1.0 / 1024.0}) same2 = same2 && tetDegenerate(tetBase(sc * q0, sc * q1, sc * q2, sc * q3), k) == tetDegenerate(tm, k);
                diff2 += !same2, ++nBand;
                continue;
            }
            ++n;
            const bool dm = tetDegenerate(tm, k);
            bool same = true;
            for (double sc : {1000.0, 0.001, 25.4})
                same = same && tetDegenerate(tetBase(sc * q0, sc * q1, sc * q2, sc * q3), k) == dm;
            diff += !same, nDeg += dm;
        }
        check("decisions that differ between units", fmt("%.0f random thin tets (outside the 1 %% band), scales 1000, 0.001, 25.4", double(n)), 0, double(diff), 0);
        check("inside the 1 % band: decisions that differ for binary scale factors", fmt("%.0f tets within 1 %% of the threshold, scales 1024, 1/1024", double(nBand)), 0, double(diff2), 0);
        checkTrue("both branches were sampled", fmt("%.0f degenerate of %.0f", double(nDeg), double(n)), "both", nDeg > 1000 && n - nDeg > 1000);
        // an absolute tolerance would NOT be consistent: the same tet in mm and m
        mk(1e-12, 1e-3, p);
        const double Dm = tetBase(p[0], p[1], p[2], p[3]).D;
        checkTrue("(for contrast) |D| < 1e-20 absolute changes with the unit", "D(m) = 1e-21, D(mm) = 1e-12", "differs", (std::abs(Dm) < 1e-20) != (1e-12 < 1e-20));
    }

    std::printf("=== D. triangle circumcentre, side tests, staged centre selection\n");
    {
        V3 o;
        checkTrue("right triangle: circumcentre found", "(0,0,0),(2,0,0),(0,2,0)", "true", triCircumcentre({0, 0, 0}, {2, 0, 0}, {0, 2, 0}, o));
        check("right triangle: o = midpoint of the hypotenuse (x)", "", 1.0, o.x, 1e-15);
        check("right triangle: o (y)", "", 1.0, o.y, 1e-15);
        double worst = 0;
        for (int i = 0; i < 20000; ++i)
        {
            const V3 u = rnd(), v = rnd(), w = rnd();
            if (norm(cross(v - u, w - u)) < 0.05) continue;
            triCircumcentre(u, v, w, o);
            const double R = norm(o - u);
            worst = std::max({worst, std::abs(norm(o - v) - R) / R, std::abs(norm(o - w) - R) / R, std::abs(side(u, v, w, o)) / (R * R * R)});
        }
        check("triangle circumcentre: equidistant and in the plane", "20000 random triangles", 0, worst, 1e-9);
        checkTrue("collinear points: no circumcentre", "(0,0,0),(1,0,0),(2,0,0)", "false", !triCircumcentre({0, 0, 0}, {1, 0, 0}, {2, 0, 0}, o));
        check("side(): positive on the normal side", "[(v-u)x(w-u)].(x-u), x=(0,0,1)", 1.0, side({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}), 0);
        check("side(): negative on the other side", "x=(0,0,-2)", -2.0, side({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, -2}), 0);
        // suitability: acute triangle centre inside, obtuse outside
        const V3 z{0.3, 0.3, 1};
        triCircumcentre({0, 0, 0}, {1, 0, 0}, {0.5, 0.9, 0}, o);
        checkTrue("acute triangle: centre suitable", "(0,0,0),(1,0,0),(0.5,0.9,0)", "true", triCentreSuitable({0, 0, 0}, {1, 0, 0}, {0.5, 0.9, 0}, z, o));
        triCircumcentre({0, 0, 0}, {1, 0, 0}, {0.5, 0.1, 0}, o);
        checkTrue("obtuse triangle: centre unsuitable", "(0,0,0),(1,0,0),(0.5,0.1,0)", "false", !triCentreSuitable({0, 0, 0}, {1, 0, 0}, {0.5, 0.1, 0}, z, o));
        Settings s;
        int br = -1;
        V3 c = tetCentreStaged(r0, r1, r2, r3, s, 1.0, &br);
        checkTrue("regular tet: circumcentre branch", "", "C_CIRCUM", br == C_CIRCUM);
        check("regular tet: centre at the origin", "", 0, norm(c), 1e-15);
        // corner tet: circumcentre (.5,.5,.5) lies outside beyond the oblique face, whose own circumcentre is its centroid
        c = tetCentreStaged({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, s, 1.0, &br);
        checkTrue("corner tet: triangle branch", "circumcentre (.5,.5,.5) outside", "C_TRIANGLE", br == C_TRIANGLE);
        auto l = barycentric({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, c);
        check("corner tet: pulled inside, smallest barycentric = beta", "beta = 0.04", 0.04, std::min({l[0], l[1], l[2], l[3]}), 1e-12);
        // tet whose circumcentre leaves through an obtuse face: edge midpoint branch
        c = tetCentreStaged({0, 0, 0}, {0.5, 0.1, 0}, {1, 0, 0}, {0.5, 0.05, -0.2}, s, 1.0, &br);
        checkTrue("flat obtuse tet: an alternative branch", "", "TRIANGLE/EDGE/CENTROID", br == C_EDGE || br == C_TRIANGLE || br == C_CENTROID);
        l = barycentric({0, 0, 0}, {0.5, 0.1, 0}, {1, 0, 0}, {0.5, 0.05, -0.2}, c);
        checkTrue("flat obtuse tet: point strictly inside", "", "all barycentric >= beta", std::min({l[0], l[1], l[2], l[3]}) >= 0.04 - 1e-12);
        tetCentreStaged({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0.3, 0.3, 1e-15}, s, 1.0, &br);
        checkTrue("degenerate tet: reported, centroid", "height 1e-15", "C_DEGEN", br == C_DEGEN);
        tetCentreStaged({0, 0, 0}, {0, 1, 0}, {1, 0, 0}, {0, 0, 1}, s, 1.0, &br);
        checkTrue("inverted tet: never a circumcentre", "D < 0", "C_DEGEN", br == C_DEGEN);
        tetCentreStaged({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0.3, 0.3, 1e-3}, s, 1.0, &br);
        checkTrue("S_size > 0.99: centroid branch", "height 1e-3", "C_CENTROID", br == C_CENTROID);
        // unit independence of the branch
        long diff = 0;
        for (int i = 0; i < 20000; ++i)
        {
            V3 p[4] = {rnd(), rnd(), rnd(), rnd()};
            if (tetBase(p[0], p[1], p[2], p[3]).D < 0) std::swap(p[2], p[3]);
            int b1, b2;
            const V3 x1 = tetCentreStaged(p[0], p[1], p[2], p[3], s, 1.0, &b1);
            const V3 x2 = tetCentreStaged(1000.0 * p[0], 1000.0 * p[1], 1000.0 * p[2], 1000.0 * p[3], s, 1.0, &b2);
            diff += b1 != b2 || norm(1000.0 * x1 - x2) > 1e-9 * 1000.0;
        }
        check("staged centre: branch / point differ between m and mm", "20000 random tets", 0, double(diff), 0);
    }

    std::printf("=== E. the 24 centroid sub-tets\n");
    {
        double worst = 0, worstSum = 0, worstQuarter = 0;
        for (int i = 0; i < 2000; ++i)
        {
            V3 p[4] = {rnd(), rnd(), rnd(), rnd()};
            if (tetBase(p[0], p[1], p[2], p[3]).D < 0) std::swap(p[2], p[3]);
            const double V = tetBase(p[0], p[1], p[2], p[3]).D / 6.0;
            if (V < 1e-3) continue;
            const auto sv = subTetVolumes(p[0], p[1], p[2], p[3]);
            double sum = 0;
            for (int k = 0; k < 24; ++k) worst = std::max(worst, std::abs(sv[k] - V / 24.0) / V), sum += sv[k];
            worstSum = std::max(worstSum, std::abs(sum - V) / V);
            for (int v = 0; v < 4; ++v)
            {
                double q = 0;
                for (int k = 0; k < 6; ++k) q += sv[6 * v + k];
                worstQuarter = std::max(worstQuarter, std::abs(q - V / 4.0) / V);
            }
        }
        check("each sub-tet has volume V / 24 (signed, positive)", "random positive tets", 0, worst, 1e-12);
        check("the 24 sub-tets sum to V", "", 0, worstSum, 1e-12);
        check("the 6 sub-tets at a vertex sum to V / 4", "sub-region of the tet for that vertex", 0, worstQuarter, 1e-12);
    }

    std::printf("=== F. polygon area vector and centre\n");
    {
        const std::vector<V3> tri{{0, 0, 0}, {2, 0, 0}, {0, 2, 0}}, quad{{0, 0, 0}, {2, 0, 0}, {2, 1, 0}, {0, 1, 0}};
        check("triangle: |A| = 2", "(0,0,0),(2,0,0),(0,2,0)", 2.0, norm(polyAreaVector(tri)), 1e-15);
        check("triangle: A along +z", "", 2.0, polyAreaVector(tri).z, 1e-15);
        check("quad: |A| = 2", "2 x 1 rectangle", 2.0, norm(polyAreaVector(quad)), 1e-15);
        V3 c = polyCentreSigned(quad, polyVertexMean(quad));
        check("quad: centre x", "", 1.0, c.x, 1e-15);
        check("quad: centre y", "", 0.5, c.y, 1e-15);
        // concave L-shape: [0,2]x[0,2] minus [1,2]x[1,2]; area 3, centroid (5/6, 5/6)
        const std::vector<V3> L{{0, 0, 0}, {2, 0, 0}, {2, 1, 0}, {1, 1, 0}, {1, 2, 0}, {0, 2, 0}};
        check("concave L: |A| = 3", "", 3.0, norm(polyAreaVector(L)), 1e-15);
        int neg = -1;
        bool fb = true;
        c = polyCentreSigned(L, V3{1.9, 1.9, 0}, &fb, &neg);
        check("concave L: signed centre x (reference outside the polygon)", "r = (1.9,1.9,0)", 5.0 / 6.0, c.x, 1e-14);
        check("concave L: signed centre y", "", 5.0 / 6.0, c.y, 1e-14);
        checkTrue("concave L: negative fan weights were used", fmt("%.0f negative triangles", double(neg)), "> 0", neg > 0 && !fb);
        c = polyCentreSigned(L, polyVertexMean(L));
        check("concave L: signed centre is independent of r", "r = vertex mean", 5.0 / 6.0, c.x, 1e-14);
        // strongly concave arrow: the unsigned fan about the vertex mean is wrong, the signed one exact
        const std::vector<V3> arrow{{0, 0, 0}, {4, 0, 0}, {4, 4, 0}, {3.9, 0.1, 0}};
        const V3 cs = polyCentreSigned(arrow, polyVertexMean(arrow), nullptr, &neg), cu = polyCentreUnsigned(arrow);
        // exact centroid from the two triangles (0,0)-(4,0)-(3.9,.1) and (4,0)-(4,4)-(3.9,.1)
        const double a1 = 0.5 * 4 * 0.1, a2 = 0.5 * 4 * 0.1;
        const double ex = (a1 * (0 + 4 + 3.9) / 3 + a2 * (4 + 4 + 3.9) / 3) / (a1 + a2), ey = (a1 * (0.1) / 3 + a2 * (4 + 0.1) / 3) / (a1 + a2);
        check("concave arrow: signed centre x = exact centroid", "", ex, cs.x, 1e-13);
        check("concave arrow: signed centre y", "", ey, cs.y, 1e-13);
        checkTrue("concave arrow: unsigned fan centre differs", fmt("|c_u - c_s| = %.3f", norm(cu - cs)), "differs", norm(cu - cs) > 0.1 && neg > 0);
        check("concave arrow: fan area > |A|", "sum of |fan| about the vertex mean", 1, polyFanArea(arrow, polyVertexMean(arrow)) > norm(polyAreaVector(arrow)) + 0.1, 0);
        // non-planar quad: |A| differs from the fan sum
        const std::vector<V3> warp{{0, 0, 0}, {1, 0, 0.5}, {1, 1, 0}, {0, 1, 0.5}};
        checkTrue("warped quad: |A| < fan area", fmt("|A| = %.4f, fan = %.4f", norm(polyAreaVector(warp)), polyFanArea(warp, polyVertexMean(warp))), "smaller",
                  norm(polyAreaVector(warp)) < polyFanArea(warp, polyVertexMean(warp)) - 1e-3);
        // scaling: area x s^2, centre x s
        std::vector<V3> Ls;
        for (auto& p : L) Ls.push_back(1000.0 * p);
        check("scaling by 1000: area x 1e6", "concave L", 3e6, norm(polyAreaVector(Ls)), 1e-8);
        check("scaling by 1000: centre x 1000", "", 5000.0 / 6.0, polyCentreSigned(Ls, polyVertexMean(Ls)).x, 1e-10);
        // degenerate: all points equal -> fallback to r
        const std::vector<V3> pt{{1, 1, 1}, {1, 1, 1}, {1, 1, 1}};
        c = polyCentreSigned(pt, V3{1, 1, 1}, &fb);
        checkTrue("zero polygon: falls back to r", "", "fallback", fb && c.x == 1);
        // collinear points: every fan weight is zero -> r
        const std::vector<V3> lin{{0, 0, 0}, {1, 0, 0}, {2, 0, 0}};
        c = polyCentreSigned(lin, V3{1, 0, 0}, &fb);
        checkTrue("collinear points: falls back to r", "", "fallback", fb && c.x == 1 && c.y == 0);
        // bow-tie with zero net area vector: W = 0, so w_i . W >= 0 holds for every triangle and all weights are
        // positive by the stated rule (documented branch: no fallback, the result is the unsigned fan centre)
        const std::vector<V3> bow{{0, 0, 0}, {1, 1, 0}, {1, 0, 0}, {0, 1, 0}};
        c = polyCentreSigned(bow, V3{0.5, 0.5, 0}, &fb, &neg);
        checkTrue("bow-tie (W = 0): all weights positive, no fallback", fmt("centre (%.4f, %.4f)", c.x, c.y), "no fallback, 0 negative", !fb && neg == 0);
        check("bow-tie: |A| = 0 although the fan area is 0.5", "", 0, norm(polyAreaVector(bow)), 1e-15);
    }

    std::printf("=== G. short-edge rule\n");
    {
        const double mm = 1.0;
        checkTrue("R = 20, long = 1 mm, short = 0.049 mm: candidate", "20^2 0.049^2 = 0.9604 < 1", "short edge (1)", shortEdgeCandidate(0.049 * 0.049, mm * mm, 20, 0) == 1);
        checkTrue("R = 20, long = 1 mm, short = 0.05 mm: NOT a candidate", "20^2 0.05^2 = 1 (equality)", "0", shortEdgeCandidate(0.05 * 0.05, mm * mm, 20, 0) == 0);
        checkTrue("the same in metres: 0.049e-3 candidate", "", "1", shortEdgeCandidate(0.049e-3 * 0.049e-3, 1e-3 * 1e-3, 20, 0) == 1);
        checkTrue("the same in metres: 0.05e-3 not", "", "0", shortEdgeCandidate(0.05e-3 * 0.05e-3, 1e-3 * 1e-3, 20, 0) == 0);
        checkTrue("exact equality (binary exact values)", "R = 4, l = 0.25, 1", "0", shortEdgeCandidate(0.0625, 1.0, 4, 0) == 0);
        checkTrue("second edge short", "", "2", shortEdgeCandidate(1.0, 0.049 * 0.049, 20, 0) == 2);
        checkTrue("h_min: l < h_min triggers alone", "l = 0.5, 0.6, h_min = 0.55", "1", shortEdgeCandidate(0.25, 0.36, 20, 0.55) == 1);
        checkTrue("h_min = 0 is off", "", "0", shortEdgeCandidate(0.25, 0.36, 20, 0) == 0);
        check("general cell: R_c = max(R0, 2 AR_c)", "R0 = 20, AR = 15", 30, edgeRatioFor(20, 15, false), 0);
        check("general cell: R_c = R0 for small AR", "R0 = 20, AR = 3", 20, edgeRatioFor(20, 3, false), 0);
        check("prism cell: R = R0", "R0 = 20, AR = 15", 20, edgeRatioFor(20, 15, true), 0);
        checkTrue("prism guard: l^2 < H_min^2", "l = 0.1, H = 0.2", "true", prismEdgeGuard(0.01, 0.04));
        checkTrue("prism guard: equality fails", "l = H", "false", !prismEdgeGuard(0.04, 0.04));
    }

    std::printf("=== H. small-face gates\n");
    {
        check("sliver scale 1e-8 L_min^2 / N", "L_min = 100, N = 1", 1e-4, sliverArea(100, 1), 1e-18);
        check("sliver scale: N = 4", "", 2.5e-5, sliverArea(100, 4), 1e-18);
        check("sliver scale: N < 1 -> 0", "N = 0.5", 0, sliverArea(100, 0.5), 0);
        check("sliver scale in m = 1e-6 x in mm", "L_min = 0.1", 1e-10, sliverArea(0.1, 1), 1e-24);
        // (v33.2) cap (minSize / 4)^2 / N: only when L_min / minSize > 2500; below it the v33.1 value bit for bit
        checkTrue("sliver cap off below L_min / minSize = 2500: v33.1 value", "gen5 L_min 2227, minSize 1", "bit equal", sliverArea(2227, 1, 1) == 1e-8 * 2227 * 2227 / 1 && !sliverAreaCapped(2227, 1));
        check("sliver cap: far field 50 m, minSize 1 mm", "L_min 50000", 0.0625, sliverArea(50000, 1, 1), 1e-18);
        check("sliver cap with N = 4", "L_min 50000", 0.0625 / 4, sliverArea(50000, 4, 1), 1e-18);
        checkTrue("sliver cap: same for L_min 5e4 and 5e6", "minSize 1", "equal", sliverArea(5e4, 1, 1) == sliverArea(5e6, 1, 1) && sliverAreaCapped(5e6, 1));
        check("sliver: minSize 0 -> no cap", "L_min 50000", 25, sliverArea(50000, 1, 0), 1e-12);
        FaceGate g;
        g.Alim = 1e-4, g.fc = 1e-3, g.Rf = 1e3, g.gamma = 20, g.fn = 1e-3;
        checkTrue("absolute gate", "A = 5e-5 < A_lim", "1", smallFaceCandidate(5e-5, 6, 1, 2, 6, g) == 1);
        checkTrue("zero area is always a candidate", "A = 0", "1", smallFaceCandidate(0, 6, 1, 1, 6, g) == 1);
        checkTrue("relative, first clause, neighbour passes f_n", "A = 1e-3, S_c = 6, S_n = 6", "2", smallFaceCandidate(1e-3, 6, 1, 2, 6, g) == 2);
        checkTrue("relative: A / S_c above f_c -> no", "A = 0.01, S_c = 6", "0", smallFaceCandidate(0.01, 6, 1, 2, 6, g) == 0);
        checkTrue("relative: S_c / A not above 10 gamma -> no", "gamma = 1000", "0", [&] { FaceGate h = g; h.gamma = 1000; return smallFaceCandidate(1e-3, 6, 1, 2, 6, h) == 0; }());
        checkTrue("second clause: A_max / A > R_f and > 5 gamma", "A = 5e-4, A_max = 1, S_c = 0.4", "2", smallFaceCandidate(5e-4, 0.4, 1, 0, 0, g) == 2);
        checkTrue("no neighbour: accepted by the relative gate", "", "2", smallFaceCandidate(1e-3, 6, 1, 0, 0, g) == 2);
        checkTrue("prism neighbour rejects the relative branch", "", "0", smallFaceCandidate(1e-3, 6, 1, 1, 6, g) == 0);
        checkTrue("prism neighbour does not block the absolute gate", "", "1", smallFaceCandidate(5e-5, 6, 1, 1, 6, g) == 1);
        checkTrue("other neighbour: neither A < f_n S_n nor S_c > 50 S_n", "S_n = 0.5", "0", smallFaceCandidate(1e-3, 6, 1, 2, 0.5, g) == 0);
        checkTrue("other neighbour: S_c > 50 S_n", "S_c = 6, S_n = 0.1", "2", smallFaceCandidate(1e-3, 6, 1, 2, 0.1, g) == 2);
        // mm against m: areas x 1e-6, A_lim from the sliver scale
        FaceGate gm = g;
        gm.Alim = sliverArea(0.1, 1), g.Alim = sliverArea(100, 1);
        long diff = 0;
        for (int i = 0; i < 100000; ++i)
        {
            std::uniform_real_distribution<double> E(-7.0, 1.0);
            const double A = std::pow(10, E(rng)), Sc = std::pow(10, E(rng)) + A, Am = std::min(Sc, std::max(A, std::pow(10, E(rng)))), Sn = std::pow(10, E(rng)) + A;
            const int nb = i % 3;
            diff += smallFaceCandidate(A, Sc, Am, nb, Sn, g) != smallFaceCandidate(A * 1e-6, Sc * 1e-6, Am * 1e-6, nb, Sn * 1e-6, gm);
        }
        check("gate decisions that differ between mm and m", "100000 random cases", 0, double(diff), 0);
        checkTrue("scalar ratio branch", "max/min = 8 > 5", "true", scalarRatioExceeds(2, 16, 5) && !scalarRatioExceeds(2, 8, 5) && !scalarRatioExceeds(0, 8, 5));
    }

    std::printf("=== I. sampled target search\n");
    {
        const V3 x0{0, 0, 0}, t{1, 0, 0};
        V3 best;
        double jb, js;
        int k = targetSearch(x0, t, [](V3 x) { return (x.x - 0.63) * (x.x - 0.63); }, best, &jb, &js);
        check("true minimum at 0.63: sample index", "J = (s - 0.63)^2, samples s = k/10", 6, k, 0);
        check("true minimum at 0.63: returned position is the 0.6 sample", "", 0.6, best.x, 1e-15);
        check("its J", "", 0.03 * 0.03, jb, 1e-15);
        k = targetSearch(x0, t, [](V3 x) { const int i = int(std::lround(10 * x.x)); return i == 6 || i == 7 ? 0.5 : 1.0; }, best);
        check("tie between the 0.6 and 0.7 samples keeps the earlier", "equal J at both", 6, k, 0);
        k = targetSearch(x0, t, [](V3 x) { return x.x; }, best, &jb);
        check("start is the best: start kept", "J increasing", 0, k, 0);
        check("start kept: position", "", 0, best.x, 0);
        k = targetSearch(x0, t, [](V3) { return 1.0; }, best);
        check("constant J: nothing strictly better, start kept", "", 0, k, 0);
        k = targetSearch(x0, t, [](V3 x) { return -x.x; }, best);
        check("monotone decreasing: the target itself (k = 10)", "", 10, k, 0);
        check("target position reached exactly", "", 1.0, best.x, 0);
        // fixed fractions of the START distance (k/10), not 10 % of the remaining distance
        std::vector<double> seen;
        targetSearch(x0, t, [&](V3 x) { seen.push_back(x.x); return 0.0; }, best);
        bool ok = seen.size() == 11;
        for (int i = 0; ok && i <= 10; ++i) ok = std::abs(seen[i] - i / 10.0) < 1e-15;
        checkTrue("samples are x0 and x0 + (k/10)(t - x0), k = 1..10", "11 evaluations", "0, 0.1, ..., 1.0", ok);
    }

    std::printf("=== J. perturbation generator and candidates\n");
    {
        Lcg g(1), h(1);
        long outOfRange = 0, differ = 0;
        double mn = 1, mx = 0;
        std::vector<double> first;
        for (int i = 0; i < 10000; ++i)
        {
            const double u = g.next(), v = h.next();
            outOfRange += !(u >= 0 && u < 1);
            differ += u != v;
            mn = std::min(mn, u), mx = std::max(mx, u);
            if (i < 3) first.push_back(u);
        }
        check("10000 draws: outside [0, 1)", "", 0, double(outOfRange), 0);
        check("10000 draws: two generators with the same seed differ", "", 0, double(differ), 0);
        check("first draw from s = 1", "(3877 + 29573) mod 139968 = 33450", 33450.0 / 139968.0, first[0], 0);
        check("second draw", "(3877 * 33450 + 29573) mod 139968", double((3877L * 33450L + 29573L) % 139968L) / 139968.0, first[1], 0);
        checkTrue("draws cover the range", fmt("min %.5f max %.5f", mn, mx), "min < 0.001, max > 0.999", mn < 1e-3 && mx > 0.999);
        check("delta = min(d_mean / K, d_min / 4)", "d = {1, 2, 3, 2}, K = 4 -> min(0.5, 0.25)", 0.25, perturbDelta({1, 2, 3, 2}, 4), 1e-15);
        check("delta: mean branch", "d = {1, 1, 1}, K = 8", 0.125, perturbDelta({1, 1, 1}, 8), 1e-15);
        check("delta: repeated vertices count repeatedly", "d = {1, 1, 1, 9} vs unique {1, 9}", 3.0 / 20.0, perturbDelta({1, 1, 1, 9}, 20), 1e-15);
        Lcg a(7), b(7);
        double worstC = 0, worstN = 0;
        long diff = 0;
        const double delta = 0.3;
        for (int i = 0; i < 10000; ++i)
        {
            const V3 x{1, 2, 3}, c1 = perturbCandidate(x, delta, a), c2 = perturbCandidate(x, delta, b);
            worstC = std::max({worstC, std::abs(c1.x - x.x), std::abs(c1.y - x.y), std::abs(c1.z - x.z)});
            worstN = std::max(worstN, norm(c1 - x));
            diff += c1.x != c2.x || c1.y != c2.y || c1.z != c2.z;
        }
        checkTrue("candidates: |dx_j| <= delta / 2", fmt("largest %.6f, delta/2 = %.2f", worstC, delta / 2), "inside", worstC <= delta / 2 * (1 + 1e-12));
        checkTrue("candidates: |dx| <= sqrt(3) delta / 2", fmt("largest %.6f, bound %.6f", worstN, s3 * delta / 2), "inside", worstN <= s3 * delta / 2 * (1 + 1e-12));
        check("candidates: reproducible", "two runs, seed 7", 0, double(diff), 0);
        Lcg m1(7), m2(7);
        const V3 cm = perturbCandidate({1, 2, 3}, delta, m1, true, false, true);
        const V3 cf = perturbCandidate({1, 2, 3}, delta, m2);
        checkTrue("constrained component stays, sequence unchanged", "mask y", "y fixed, x z as unconstrained", cm.y == 2 && cm.x == cf.x && cm.z == cf.z);
    }

    std::printf("=== K. BL path correction\n");
    {
        const V3 u{0, 0, 0}, v{0, 0, 3}, x{0.4, -0.2, 1.1};
        V3 xn;
        blPathPoint(x, u, v, xn);
        const double du = norm(x - u), dv = norm(x - v);
        check("x' lies on the line (u, v)", "", 0, norm(cross(xn - u, v - u)), 1e-14);
        check("distance ratio kept: |x'-u| / |x'-v| = d_u / d_v", "", du / dv, norm(xn - u) / norm(xn - v), 1e-13);
        double worst = 0;
        for (int i = 0; i < 20000; ++i)
        {
            const V3 a = rnd(), b = rnd(), c = rnd();
            if (norm(a - b) < 0.1) continue;
            blPathPoint(c, a, b, xn);
            worst = std::max({worst, norm(cross(xn - a, b - a)) / norm2(b - a), std::abs(norm(xn - a) * norm(c - b) - norm(xn - b) * norm(c - a))});
        }
        check("random nodes: on the line and ratio kept", "20000 cases", 0, worst, 1e-12);
        checkTrue("coincident u = v = x: no candidate", "", "false", !blPathPoint(u, u, u, xn));
        checkTrue("applies: laterals longer than both path distances, J_old > 0.99", "lat 1, d 0.3/0.4, J 0.995", "true", blPathApplies(1.0, 0.3, 0.4, 0.995));
        checkTrue("not at J_old = 0.99 exactly", "", "false", !blPathApplies(1.0, 0.3, 0.4, 0.99));
        checkTrue("not when a lateral edge is shorter than a path distance", "lat 0.35", "false", !blPathApplies(0.35, 0.3, 0.4, 0.995));
        checkTrue("undo: S_new > J_old", "J_old 0.995, S_new 0.996", "undo", blPathUndo(0.995, 0.5, 0.996));
        checkTrue("keep: S_new = J_old", "S_new 0.995, S_old 0.995", "keep", !blPathUndo(0.995, 0.995, 0.995));
        checkTrue("undo: a cell crosses the limit", "S_old 0.985 -> S_new 0.992 (J_old 0.995)", "undo", blPathUndo(0.995, 0.985, 0.992));
        checkTrue("keep: S_new = 0.99 exactly does not cross", "S_old 0.985 -> 0.99", "keep", !blPathUndo(0.995, 0.985, 0.99));
        checkTrue("keep: the cell was already above the limit and improved", "S_old 0.995 -> 0.992", "keep", !blPathUndo(0.995, 0.995, 0.992));
        checkTrue("keep: S_old = 0.99 exactly is not 'below'", "S_old 0.99 -> 0.993", "keep", !blPathUndo(0.995, 0.99, 0.993));
    }

    std::printf("=== L. transition projection\n");
    {
        V3 n;
        // unit normals are summed: a large face must not dominate
        checkTrue("normal sum found", "", "true", unitNormalSum({{0, 0, 10}, {0.1, 0, 0}}, n));
        check("sum of UNIT normals (not area weighted): n.x", "areas 10 and 0.1", 1 / s2, n.x, 1e-14);
        check("n.z", "", 1 / s2, n.z, 1e-14);
        checkTrue("opposite normals: zero sum is invalid, not normalised", "(0,0,2) and (0,0,-5)", "false", !unitNormalSum({{0, 0, 2}, {0, 0, -5}}, n));
        checkTrue("no usable face: invalid", "zero vectors", "false", !unitNormalSum({{0, 0, 0}}, n));
        const V3 b{1, 1, 1}, x{1.3, 0.8, 2.0}, nn{0, 0, 1};
        const V3 xp = projectOnNormalLine(x, b, nn);
        check("projection residual: (x' - b) x n = 0", "", 0, norm(cross(xp - b, nn)), 1e-15);
        check("projection keeps the normal distance", "(x - b).n = 1", 1.0, dot(xp - b, nn), 1e-15);
        double worst = 0;
        for (int i = 0; i < 20000; ++i)
        {
            const V3 bb = rnd(), xx = rnd();
            V3 m = rnd();
            if (norm(m) < 0.1) continue;
            m = (1 / norm(m)) * m;
            const V3 p = projectOnNormalLine(xx, bb, m);
            worst = std::max({worst, norm(cross(p - bb, m)), std::abs(dot(p - bb, m) - dot(xx - bb, m)), std::abs(dot(xx - p, m))});
        }
        check("random cases: residuals", "20000 cases", 0, worst, 1e-14);
        checkTrue("tried only when J_old > 0.99", "0.99 -> no, 0.9901 -> yes", "as stated", !transitionTry(0.99) && transitionTry(0.9901));
        checkTrue("kept: J_new <= J_old and J_new <= 0.99", "0.995 -> 0.99", "keep", transitionKeep(0.995, 0.99));
        checkTrue("reverted: improved but still above 0.99", "0.995 -> 0.991", "revert", !transitionKeep(0.995, 0.991));
        checkTrue("reverted: worse", "0.995 -> 0.996", "revert", !transitionKeep(0.995, 0.996));
        checkTrue("tangent branch: n.d < 0.15", "0.149 yes, 0.15 no", "as stated", tangentBranch({0, 0, 1}, {std::sqrt(1 - 0.149 * 0.149), 0, 0.149}) && !tangentBranch({0, 0, 1}, {0, std::sqrt(1 - 0.15 * 0.15), 0.15}));
        const V3 tc = tangentCandidate({1, 0, 0}, {0, 0, 0}, 2.0, {0, 0, 1});
        check("tangent candidate (x + u + H n) / 2: x", "x=(1,0,0), u=0, H=2, n=z", 0.5, tc.x, 0);
        check("tangent candidate: z", "", 1.0, tc.z, 0);
    }

    std::printf("=== M. merge operation: gates and rollback (3 x 3 x 3 block of hexahedra)\n");
    {
        Work W = block(3, 3, 3);
        markBoundary(W);
        W.build();
        checkTrue("test mesh is valid", "27 cells", "valid", W.valid());
        check("cell distortion of a cube: J = 0", "", 0, W.worstAll(), 1e-14);
        check("cell aspect of a cube: sqrt(3)", "vertex distance / face distance", s3, W.cellAspect(13), 1e-13);
        auto pid = [](int i, int j, int k) { return i + 4 * (j + 4 * k); };
        // 1. two boundary points: rejected, nothing changed
        Work K = W;
        int r = W.tryMerge({{pid(0, 0, 0), pid(1, 0, 0)}}, 0.8);
        checkTrue("two boundary points: rejected (boundary)", "", "R_BOUNDARY", r == R_BOUNDARY);
        checkTrue("mesh unchanged after the rejection", "", "identical", sameMesh(W, K));
        W.prot[pid(1, 0, 0)] = 2;
        checkTrue("feature point involved: reason feature", "", "R_FEATURE", W.tryMerge({{pid(0, 0, 0), pid(1, 0, 0)}}, 0.8) == R_FEATURE);
        W.prot[pid(1, 0, 0)] = 3;
        checkTrue("layer-structure point involved: reason prism", "", "R_PRISM", W.tryMerge({{pid(0, 0, 0), pid(1, 0, 0)}}, 0.8) == R_PRISM);
        W.prot[pid(1, 0, 0)] = 1;
        // 2. interior edge of a regular hex block with a strict gate (J may not rise above its value before, 0):
        //    rejected by the quality gate, and the mesh is exactly as before
        r = W.tryMerge({{pid(1, 1, 1), pid(2, 1, 1)}}, 0.0);
        checkTrue("interior edge of unit cubes, strict gate: rejected (quality)", rejectName(r), "R_QUALITY", r == R_QUALITY);
        checkTrue("rollback: mesh identical to before (faces, adjacency, geometry)", "", "identical", sameMesh(W, K));
        checkTrue("rollback: still valid", "", "valid", W.valid());
        // a merge that would fold a cell: target far outside -> geometry gate, rollback
        std::vector<V3> far{{9, 9, 9}};
        r = W.tryMerge({{pid(1, 1, 1), pid(2, 1, 1)}}, 2.0, &far);
        checkTrue("merge to a point outside the block: rejected (volume / pyramid)", rejectName(r), "R_GEOM", r == R_GEOM);
        checkTrue("rollback after the geometry rejection", "", "identical", sameMesh(W, K));
        // merging a whole interior face to a point and a neighbouring edge would pinch cells: connectivity or geometry
        r = W.tryMerge({{pid(1, 1, 1), pid(2, 1, 1), pid(2, 2, 1), pid(1, 2, 1), pid(1, 1, 2), pid(2, 1, 2), pid(2, 2, 2), pid(1, 2, 2)}}, 2.0);
        checkTrue("collapsing a whole cell: rejected (connectivity)", rejectName(r), "R_CONNECT", r == R_CONNECT);
        checkTrue("rollback after the connectivity rejection", "", "identical", sameMesh(W, K));
        // 3. one short interior edge: node (2,1,1) moved to 0.02 from node (1,1,1)
        Work S = block(3, 3, 3);
        S.pts[pid(2, 1, 1)] = {1.02, 1, 1};
        markBoundary(S);
        S.build();
        const auto cand = S.edgeCandidates(20, 0);
        check("short-edge candidates: the one short edge", "length 0.02 next to edges of length ~1", 1, double(cand.size()), 0);
        checkTrue("it is the edge (1,1,1)-(2,1,1)", "", "ids", !cand.empty() && cand[0].a == pid(1, 1, 1) && cand[0].b == pid(2, 1, 1));
        MergeStats ms;
        EdgeCandStats es;
        Work S0 = S;
        const size_t nFaceBefore = S.faces.size();
        S.mergeEdges(20, 0, 2.0, ms, &es);
        check("applied", "gate J <= 2 (only validity)", 1, double(ms.applied), 0);
        checkTrue("candidates = applied + rejected", fmt("%.0f applied, %.0f rejected", double(ms.applied), double(ms.rejectedTotal())), "sum",
                  ms.candidates == ms.applied + ms.rejectedTotal());
        checkTrue("mesh valid after the merge (closed cells, positive volumes and pyramids)", "", "valid", S.valid());
        check("merged point at the midpoint", "x = 1.01", 1.01, S.pts[pid(1, 1, 1)].x, 1e-15);
        checkTrue("the other point is dead, no face lost (quads became triangles)", "", "as stated", S.pDead[pid(2, 1, 1)] && S.faces.size() == nFaceBefore);
        double vol = 0;
        for (double v : S.cV) vol += v;
        check("total volume unchanged by the interior merge", "27", 27.0, vol, 1e-12);
        // in a uniformly thin slab the rule does not fire: R_c = max(R0, 2 AR_c) grows with the cell aspect ratio
        Work Sl = block(3, 3, 3);
        for (int k = 0; k <= 3; ++k)
            for (int j = 0; j <= 3; ++j) Sl.pts[pid(2, j, k)].x = 1.02;
        markBoundary(Sl);
        Sl.build();
        check("thin slab of cells (aspect ~70): no candidates in the general branch", "0.02 x 1 x 1 cells", 0, double(Sl.edgeCandidates(20, 0).size()), 0);
        checkTrue("... but h_min selects them", "h_min = 0.05", "16 edges", Sl.edgeCandidates(20, 0.05).size() == 16);
        // boundary pair: one short edge on the hull
        Work Sb = block(3, 3, 3);
        Sb.pts[pid(1, 0, 0)] = {0.02, 0, 0};
        markBoundary(Sb);
        Sb.build();
        MergeStats mb;
        Work Sb0 = Sb;
        Sb.mergeEdges(20, 0, 2.0, mb);
        checkTrue("short edge on the boundary: candidate, rejected (boundary), mesh untouched", fmt("%.0f candidates, %.0f boundary", double(mb.candidates), double(mb.rejected[R_BOUNDARY])),
                  "1 / 1", mb.candidates == 1 && mb.rejected[R_BOUNDARY] == 1 && mb.applied == 0 && sameMesh(Sb, Sb0));
        // one protected point: the free point moves onto it
        Work Sp = block(3, 3, 3);
        Sp.pts[pid(1, 1, 1)] = {0.03, 1, 1};
        markBoundary(Sp);
        Sp.build();
        MergeStats mp;
        Sp.mergeEdges(20, 0, 2.0, mp);
        checkTrue("interior point next to a boundary point: merged onto the boundary point", fmt("%.0f applied", double(mp.applied)), "boundary point unmoved",
                  mp.applied == 1 && Sp.pts[pid(0, 1, 1)].x == 0 && Sp.pDead[pid(1, 1, 1)] && !Sp.pDead[pid(0, 1, 1)] && Sp.valid());
        S0 = Sl;
        S = Sl;
        // 4. stale candidate
        Work Q = block(2, 2, 2);
        Q.build();
        Q.prot.assign(Q.pts.size(), 0);
        Q.pDead[13] = 1;
        checkTrue("dead point: stale", "", "R_STALE", Q.tryMerge({{13, 14}}, 2.0) == R_STALE);
        // 5. small faces in the thin slab
        FaceGate g;
        g.Alim = 0, g.fc = 0.05, g.Rf = 10, g.gamma = 0.5, g.fn = 0.05;
        FaceCandStats fs;
        const auto fc = S0.faceCandidates(g, &fs);
        checkTrue("small-face candidates found in the squeezed block", fmt("%.0f internal, %.0f boundary", double(fc.size()), double(fs.boundary)), "> 0", !fc.empty());
        checkTrue("they are quads", "", "all quads", fs.quad == long(fc.size()));
        Work F = S0;
        MergeStats mf;
        F.removeSmallFaces(g, 2.0, mf);
        checkTrue("small faces: removed + left = candidates; mesh valid", fmt("%.0f removed, %.0f left", double(mf.applied), double(mf.rejectedTotal())), "consistent",
                  mf.candidates == mf.applied + mf.rejectedTotal() && F.valid());
        // prism-marked neighbour: the relative branch is rejected
        Work P = S0;
        P.prism.assign(P.nCells, 1);
        FaceCandStats fp;
        const auto pc = P.faceCandidates(g, &fp);
        check("all cells prism-marked: no relative candidates between cells", "", 0, double(pc.size()), 0);
        checkTrue("... and they are counted as rejected by the prism rule", fmt("%.0f", double(fp.prismRejected)), "> 0", fp.prismRejected > 0);
        // all points protected (thin layers): not a candidate, and the mesh is the one of the full list
        Work L = S0;
        L.prot.assign(L.pts.size(), 3);
        FaceCandStats fl;
        const auto lc = L.faceCandidates(g, &fl);
        check("faces with only protected points: no candidate", "", 0, double(lc.size()), 0);
        check("... counted apart", "", double(fc.size()) + double(fs.fixedPoints), double(fl.fixedPoints), 0);
        bool allRejected = true;
        Work L0 = L;
        for (const auto& c : fc) allRejected = allRejected && L.removeFace(c.f, 2.0) != R_ACCEPT;
        checkTrue("... removeFace on them: rejected, mesh untouched", fmt("%.0f faces", double(fc.size())), "as stated", allRejected && sameMesh(L, L0));
        // 6. compact numbering
        std::vector<int> newId;
        std::vector<V3> np;
        S.compact(newId, np);
        long dead = 0;
        for (char d : S.pDead) dead += d;
        check("compact: surviving points", "", double(S.pts.size() - dead), double(np.size()), 0);
    }

    std::printf("=== N. node smoothing on a distorted block: only strictly better moves, reproducible\n");
    {
        auto make = [] {
            Work W = block(3, 3, 3);
            auto pid = [](int i, int j, int k) { return i + 4 * (j + 4 * k); };
            W.pts[pid(1, 1, 1)] = {1.55, 1.5, 1.45};
            W.pts[pid(2, 2, 2)] = {1.6, 2.3, 2.2};
            W.build();
            return W;
        };
        Work W = make();
        std::vector<char> mov(W.pts.size(), 1);
        for (size_t f = 0; f < W.faces.size(); ++f)
            if (W.c1[f] < 0)
                for (int v : W.faces[f]) mov[v] = 0;
        const double J0 = W.worstAll();
        Lcg g(1);
        SmoothStats st;
        W.smoothNodes(mov, 0.05, true, true, 4, 4, g, st);
        checkTrue("target search improved the worst distortion", fmt("J %.4f -> %.4f", J0, W.worstAll()), "smaller", W.worstAll() < J0);
        checkTrue("boundary nodes did not move", "", "fixed", W.pts[0].x == 0 && W.pts[3].x == 3);
        checkTrue("accept + reject = nodes visited (target)", fmt("%.0f accepted, %.0f rejected", double(st.targetAccepted), double(st.targetRejected)), "sum",
                  st.targetAccepted + st.targetRejected == st.nodes);
        Work W2 = make();
        Lcg g2(1);
        SmoothStats st2;
        W2.smoothNodes(mov, 0.05, true, true, 4, 4, g2, st2);
        bool same = true;
        for (size_t i = 0; i < W.pts.size(); ++i) same = same && W.pts[i].x == W2.pts[i].x && W.pts[i].y == W2.pts[i].y && W.pts[i].z == W2.pts[i].z;
        checkTrue("second run gives bit-identical positions", "", "identical", same);
        // perturbation only: never worse
        Work W3 = make();
        Lcg g3(5);
        SmoothStats st3;
        W3.smoothNodes(mov, 0.05, false, true, 4, 8, g3, st3);
        checkTrue("perturbation only: worst distortion not above before", fmt("J %.4f -> %.4f", J0, W3.worstAll()), "<=", W3.worstAll() <= J0);
        checkTrue("perturbation: candidates = tries x nodes", fmt("%.0f candidates, %.0f nodes", double(st3.perturbCandidates), double(st3.nodes)), "8 per node",
                  st3.perturbCandidates == 8 * st3.nodes);
        checkTrue("perturbation: accept + reject = nodes", "", "sum", st3.perturbAccepted + st3.perturbRejected == st3.nodes);
        // trial evaluation leaves the mesh untouched (rollback of a single node move)
        Work W4 = make(), W5 = W4;
        std::vector<int> cells;
        W4.cellsOfPoint(21, cells);
        W4.trialJ(21, V3{1.2, 1.3, 1.1}, cells);
        checkTrue("trialJ puts the node and the geometry back", "", "identical", sameMesh(W4, W5));
    }

    std::printf("=== W6. parallel forms (wave 6): build counts, lent adjacency, small-face scan - the serial results\n");
    {
        // 40 x 40 x 30 block (~150000 faces: 7 blocks of 20000 faces), interior points moved at random, some thin cells
        Work W1 = block(40, 40, 30);
        std::mt19937_64 r2(7);
        std::uniform_real_distribution<double> u(-0.2, 0.2);
        for (auto& p : W1.pts)
        {
            const bool in = p.x > 0 && p.x < 40 && p.y > 0 && p.y < 40 && p.z > 0 && p.z < 30;
            if (in) p.x += u(r2), p.y += u(r2), p.z += u(r2);
            if (in && int(p.z + 0.5) % 7 == 3) p.z = std::floor(p.z) + 0.995; // thin layers of cells: small faces
        }
        Work Ws = W1, Wp = W1;
        Ws.threads = 1, Wp.threads = 8;
        Ws.build(), Wp.build();
        checkTrue("build: parallel counts / fill == serial", "40x40x30 block, threads 1 / 8", "same rows and geometry", sameMesh(Ws, Wp));
        // lent adjacency: the rows of another working copy, kept as they are
        Work Wl = W1;
        Wl.threads = 8;
        {
            std::vector<int> st, nd;
            Work Wt = Ws;
            Wt.cf.surrender(st, nd), Wl.cf.adopt(st, nd);
            Wt.pf.surrender(st, nd), Wl.pf.adopt(st, nd);
        }
        Wl.build(true);
        checkTrue("build with lent adjacency == build", "rows from a built copy", "same rows and geometry", sameMesh(Ws, Wl));
        FaceGate g;
        g.Alim = 0, g.fc = 0.05, g.Rf = 10, g.gamma = 0.5, g.fn = 0.05;
        FaceCandStats a, b;
        const auto ca = Ws.faceCandidates(g, &a), cb = Wp.faceCandidates(g, &b);
        bool same = ca.size() == cb.size();
        for (size_t i = 0; same && i < ca.size(); ++i) same = ca[i].f == cb[i].f && ca[i].why == cb[i].why && ca[i].A == cb[i].A;
        same = same && a.absolute == b.absolute && a.relative == b.relative && a.prismRejected == b.prismRejected && a.boundary == b.boundary &&
               a.tri == b.tri && a.quad == b.quad && a.polygon == b.polygon;
        checkTrue("small-face candidates: parallel blocks == serial", fmt("%.0f candidates, %.0f boundary", double(ca.size()), double(a.boundary)),
                  "same list and statistics", same && !ca.empty());
        // the short-edge merge with a given candidate list == with its own search
        Work Ea = Ws, Eb = Ws;
        markBoundary(Ea), markBoundary(Eb);
        MergeStats ma, mb;
        EdgeCandStats ea;
        Ea.mergeEdges(20, 0.05, 2.0, ma, &ea);
        const auto given = Eb.edgeCandidates(20, 0.05);
        Eb.mergeEdges(20, 0.05, 2.0, mb, nullptr, &given);
        checkTrue("mergeEdges with the given candidates == own search", fmt("%.0f candidates, %.0f applied", double(ma.candidates), double(ma.applied)),
                  "same mesh and counts", sameMesh(Ea, Eb) && ma.candidates == mb.candidates && ma.applied == mb.applied && ma.applied > 0);
    }

    // ---- despikeLoop: faces after point merges (v31; CRM: 'a b c b' faces with zero area)
    {
        auto eq = [](const std::vector<int>& a, const std::vector<int>& b) { return a == b; };
        std::vector<int> v = {1, 2, 3, 2};
        bool ok = pmd::despikeLoop(v);
        checkTrue("despikeLoop: spike b-c-b removed", "1 2 3 2", "vanished", v.size() < 3);
        (void)ok;
        v = {1, 2, 3, 4, 3, 5};
        ok = pmd::despikeLoop(v);
        checkTrue("despikeLoop: inner spike removed", "1 2 3 4 3 5", "1 2 3 5, distinct", ok && eq(v, {1, 2, 3, 5}));
        v = {1, 2, 2, 3, 1};
        ok = pmd::despikeLoop(v);
        checkTrue("despikeLoop: cyclic and consecutive repeats", "1 2 2 3 1", "2 3 1, distinct", ok && v.size() == 3);
        v = {1, 2, 3, 4};
        ok = pmd::despikeLoop(v);
        checkTrue("despikeLoop: clean face unchanged", "1 2 3 4", "1 2 3 4", ok && eq(v, {1, 2, 3, 4}));
        v = {1, 2, 3, 1, 4, 5};
        ok = pmd::despikeLoop(v);
        checkTrue("despikeLoop: figure of eight reported", "1 2 3 1 4 5", "false", !ok && v.size() == 6);
    }
    std::printf("=== P. split piece guard (buildDual safety net: degenerate piece of a reflex edge split)\n");
    {
        // an axis box [x0,x1] x [y0,y1] x [z0,z1] as a piece: global points (appended) and 6 outward faces
        auto box = [](std::vector<V3>& P, double x0, double x1, double y0, double y1, double z0, double z1, std::vector<std::vector<int>>& F) {
            const int b = int(P.size());
            for (int k = 0; k < 8; ++k) P.push_back({k & 1 ? x1 : x0, k & 2 ? y1 : y0, k & 4 ? z1 : z0});
            F = {{b + 0, b + 2, b + 3, b + 1}, {b + 4, b + 5, b + 7, b + 6}, {b + 0, b + 1, b + 5, b + 4},
                 {b + 2, b + 6, b + 7, b + 3}, {b + 0, b + 4, b + 6, b + 2}, {b + 1, b + 3, b + 7, b + 5}};
        };
        double L = 1; // reference point near the piece (as buildDual: the cell's vertex), scaled with it
        auto vol = [&L](const std::vector<V3>& P, const std::vector<std::vector<int>>& F) {
            std::vector<std::vector<V3>> f;
            for (auto& g : F)
            {
                f.emplace_back();
                for (int i : g) f.back().push_back(P[size_t(i)]);
            }
            return closedCellVolume(f, V3{0.3 * L, -0.7 * L, 2.1 * L});
        };
        for (double Ls : {1.0, 1e-3, 1e3}) // the same decisions in m, mm and km: dimensionless rule
        {
            L = Ls;
            const std::string u = fmt("scale %g", L);
            std::vector<V3> P;
            std::vector<std::vector<int>> A, B;
            box(P, 0, 0.5 * L, 0, L, 0, L, A), box(P, 0.5 * L, L, 0, L, 0, L, B);
            const double va = vol(P, A), vb = vol(P, B), ref = std::abs(va) + std::abs(vb);
            check("closedCellVolume: half of a cube", u, 0.5 * L * L * L, va, 1e-12 * L * L * L);
            checkTrue("guard: healthy split (two halves) kept", u, "not degenerate", !splitPieceDegenerate(A, va, ref) && !splitPieceDegenerate(B, vb, ref));
            // zero-thickness slab beside the wall (the cap / needle trace: 1e-9 of the cell)
            std::vector<std::vector<int>> T;
            P.clear(), box(P, 0, 1e-9 * L, 0, L, 0, L, T);
            const double vt = vol(P, T);
            checkTrue("guard: zero-thickness piece (1e-9) refused", u, "degenerate", splitPieceDegenerate(T, vt, L * L * L));
            // thin but real piece (1e-3 of the cell: far below every healthy split measured, 0.07)
            P.clear(), box(P, 0, 1e-3 * L, 0, L, 0, L, T);
            checkTrue("guard: thin piece (1e-3) kept", u, "not degenerate", !splitPieceDegenerate(T, vol(P, T), L * L * L));
            // reversed piece: negative volume
            for (auto& f : A) std::reverse(f.begin(), f.end());
            P.clear(), box(P, 0, 0.5 * L, 0, L, 0, L, B);
            for (auto& f : B) std::reverse(f.begin(), f.end());
            const double vr = vol(P, B);
            check("closedCellVolume: reversed faces", u, -0.5 * L * L * L, vr, 1e-12 * L * L * L);
            checkTrue("guard: inverted piece refused", u, "degenerate", splitPieceDegenerate(B, vr, L * L * L));
        }
        // the 2-face cell of gen5: wall face and split face on the same four points (opposite orientation), volume 0
        const std::vector<std::vector<int>> two = {{1, 2, 3, 4}, {4, 3, 2, 1}};
        checkTrue("guard: 2-face cell refused", "faces {1 2 3 4} {4 3 2 1}, V=4.9e-18", "degenerate", splitPieceDegenerate(two, 4.9e-18, 1.0));
        checkTrue("guard: 2-face cell refused even with a volume", "same, V=0.5", "degenerate", splitPieceDegenerate(two, 0.5, 1.0));
        // 4 faces, positive volume, but two of them on the same point set (zero-thickness fold)
        const std::vector<std::vector<int>> fold = {{1, 2, 3, 4}, {2, 1, 5}, {3, 2, 5, 6}, {4, 3, 2, 1}};
        checkTrue("guard: two faces on the same points refused", "{1 2 3 4} twice of 4 faces", "degenerate", splitPieceDegenerate(fold, 0.3, 1.0));
        checkTrue("guard: NaN volume refused", "V = NaN", "degenerate", splitPieceDegenerate({{1, 2, 3}, {1, 3, 4}, {1, 4, 2}, {2, 4, 3}}, std::nan(""), 1.0));
        // the pieces measured in the gen5 surface without cleanup (katmansiz, faceSize walls 3; V / ref):
        // micro edge -2.1e-7 .. -1.5e-7 and 4.1e-10 refused; cap base (inverted) -490 .. -24 refused; 4.2e-5 (cap side) kept
        const std::vector<std::vector<int>> six = {{1, 2, 3}, {1, 3, 4}, {1, 4, 5}, {1, 5, 2}, {2, 5, 6}, {2, 6, 3}};
        checkTrue("guard: gen5 micro edge piece (4.1e-10) refused", "6 faces, V/ref 4.1e-10", "degenerate", splitPieceDegenerate(six, 4.1e-10, 1.0));
        checkTrue("guard: gen5 micro edge piece (-2.1e-7) refused", "6 faces, V/ref -2.1e-7", "degenerate", splitPieceDegenerate(six, -2.1e-7, 1.0));
        checkTrue("guard: gen5 cap side piece (4.2e-5) kept", "6 faces, V/ref 4.2e-5", "not degenerate", !splitPieceDegenerate(six, 4.2e-5, 1.0));
    }
    std::printf("=== v33.2. CAD faces per boundary polygon ([FEAT] counter, cadFaceCrossing)\n");
    {
        const int n = 6, nT0 = 1000;
        const FlatWall w = flatWall(n, 3);
        std::vector<uint64_t> seam;
        for (const auto& q : w.tri)
            for (int e = 0; e < 3; ++e)
            {
                const int a = q[size_t(e)], b = q[size_t((e + 1) % 3)];
                if (w.x[size_t(a)][0] == 3 && w.x[size_t(b)][0] == 3) seam.push_back(fwKey(a, b));
            }
        std::sort(seam.begin(), seam.end()), seam.erase(std::unique(seam.begin(), seam.end()), seam.end());
        auto triOf = [&](int p) { return p >= nT0 && p < nT0 + int(w.tri.size()) ? p - nT0 : -1; };
        auto nodes = [&](int t) { return w.tri[size_t(t)]; };
        std::vector<int> fs, fn;
        const std::vector<uint64_t> none;
        // v33.1 rule: the seam (same patch, 0 deg) is no feature -> the polygons of the interior seam nodes span both faces
        flatWallPolygons(w, none, nT0, fs, fn);
        CadCrossing c0 = cadFaceCrossing(fs, fn, 0, int(fs.size()) - 1, triOf, w.face, nodes, none);
        check("seam not a feature: polygons over 2 CAD faces", "6 x 6 wall, seam x = 3: interior seam nodes", n - 1, double(c0.nCross), 0);
        check("seam not a feature: all of them 'other'", "no needle edges", n - 1, double(c0.nCrossOther), 0);
        check("polygons examined", "interior nodes", (n - 1) * (n - 1), double(c0.nFaces), 0);
        // the CAD face rule: the seam edges are features -> two polygons per seam node, each on one face
        flatWallPolygons(w, seam, nT0, fs, fn);
        CadCrossing c1 = cadFaceCrossing(fs, fn, 0, int(fs.size()) - 1, triOf, w.face, nodes, none);
        check("seam a feature: no polygon over 2 faces", "CAD face rule", 0, double(c1.nCross), 0);
        check("seam a feature: one more polygon per interior seam node", "polygons", (n - 1) * (n - 1) + (n - 1), double(c1.nFaces), 0);
        // needle guard left the seam out: the crossings are needle crossings, not 'other'
        flatWallPolygons(w, none, nT0, fs, fn);
        CadCrossing c2 = cadFaceCrossing(fs, fn, 0, int(fs.size()) - 1, triOf, w.face, nodes, seam);
        checkTrue("seam left out by the needle guard: needle crossings only", "needle keys = seam edges", "needle 5, other 0",
                  c2.nCross == n - 1 && c2.nCrossNeedle == n - 1 && c2.nCrossOther == 0);
        // only part of the seam is a needle edge: a polygon crossing one needle and one other edge is 'other'
        std::vector<uint64_t> half(seam.begin(), seam.begin() + 2);
        CadCrossing c3 = cadFaceCrossing(fs, fn, 0, int(fs.size()) - 1, triOf, w.face, nodes, half);
        checkTrue("part of the seam needle: mixed polygons are 'other'", "needle keys = 2 lowest seam edges", "needle + other = 5, other >= 1",
                  c3.nCross == n - 1 && c3.nCrossNeedle + c3.nCrossOther == n - 1 && c3.nCrossOther >= 1 && c3.nCrossNeedle >= 1);
        // unknown CAD face (< 0) never counts as a different face
        FlatWall wu = w;
        for (auto& f : wu.face)
            if (f == 2) f = -1;
        CadCrossing c4 = cadFaceCrossing(fs, fn, 0, int(fs.size()) - 1, triOf, wu.face, nodes, none);
        check("unknown CAD face ids are ignored", "face 2 -> -1", 0, double(c4.nCross), 0);
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
