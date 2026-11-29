// bl_math_tests.cpp - unit tests of pm_blmath.hpp (boundary-layer formulas of BL_SARTNAME.txt, sections 11, 15-19).
// Plain main(), no framework.  Build and run (from the repository root):
//   g++ -O2 -std=c++17 -I. tests/cpp/bl_math_tests.cpp -o bl_math_tests && ./bl_math_tests
// Every check prints: name | input | expected | actual | tolerance | PASS/FAIL.  Exit code 1 if any check fails.
// These are tests of THIS implementation; the reference checks quoted in the specification are not re-used as results.
#include "pm_blmath.hpp"

#include <cstdio>
#include <string>

using namespace blm;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-46s | %-58s | exp %-22.15g | act %-22.15g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-46s | %-58s | exp %-22s | act %-22s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)", "exact",
                ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
template <class F> static bool throws(F&& f)
{
    try { f(); }
    catch (const std::exception&) { return true; }
    return false;
}
static const double S2 = std::sqrt(2.0);

int main()
{
    std::printf("=== A. geometric totals: r in {1, 1.000001, 1.2, 2} x N in {1, 3, 10} (12 checks) [11.1]\n");
    for (double r : {1.0, 1.000001, 1.2, 2.0})
        for (int N : {1, 3, 10})
        {
            long double ref = 0, p = 1; // independent reference: direct summation in extended precision
            for (int i = 0; i < N; ++i) ref += p, p *= (long double)r;
            char in[96];
            std::snprintf(in, sizeof in, "h1 = 0.37, r = %.7g, N = %d", r, N);
            check("geometric total T = h1 (r^N-1)/(r-1)", in, double(0.37L * ref), totalThickness(0.37, r, N), 1e-13 * double(0.37L * ref));
        }
    check("stable near r = 1 (r - 1 = 1e-12)", "r = 1 + 1e-12, N = 7", 7.0 + 21e-12, geometricSum(1.0 + 1e-12, 7), 1e-12);
    check("r = 1 exactly: T = N h1", "h1 = 0.5, N = 4", 2.0, totalThickness(0.5, 1.0, 4), 0);

    std::printf("=== B. ideal profile N = 3, r = 1.2 and the aspect-ratio algebra [11.1, 11.2]\n");
    {
        const auto h = layerHeights(1.0, 1.2, 3);
        check("h2 = 1.2 h1", "h1 = 1, r = 1.2", 1.2, h[1], 1e-15);
        check("h3 = 1.44 h1", "h1 = 1, r = 1.2", 1.44, h[2], 1e-15);
        check("T = 3.64 h1", "h1 = 1, r = 1.2, N = 3", 3.64, totalThickness(1.0, 1.2, 3), 1e-14);
        const double A1 = 5.294117647058823, h1 = firstHeightFromAspect(1.0, A1);
        check("h1 = Lb / A1 = 0.188888889 Lb", "Lb = 1, A1 = 5.294117647058823", 0.188888888888889, h1, 1e-14);
        check("h3 = r^2 / A1 = 0.272 Lb", "Lb = 1, A1, r = 1.2, N = 3", 0.272, layerHeights(h1, 1.2, 3)[2], 1e-14);
        check("T = 0.687555556 Lb", "Lb = 1, A1, r = 1.2, N = 3", 0.687555555555556, totalThickness(h1, 1.2, 3), 1e-14);
        check("transition 0.272 == aspect profile (N=3, r=1.2)", "Lb = 2.5: h1 from transition 0.272 vs Lb/A1", firstHeightFromAspect(2.5, A1),
              firstHeightFromTransition(2.5, 0.272, 1.2, 3), 1e-14);
        check("transition 0.272 != aspect profile for N = 4", "Lb = 1, N = 4: h1(transition) - h1(aspect) = 0.272/1.728 - 1/A1",
              0.272 / 1.728 - 1.0 / A1, firstHeightFromTransition(1.0, 0.272, 1.2, 4) - firstHeightFromAspect(1.0, A1), 1e-14);
    }
    std::printf("=== C. input validation [11.1, 15]\n");
    checkTrue("N = 0 rejected", "validateProfile(0, 1.2)", "exception", throws([] { validateProfile(0, 1.2); }));
    checkTrue("N = 2.5 rejected", "validateProfile(2.5, 1.2)", "exception", throws([] { validateProfile(2.5, 1.2); }));
    checkTrue("r < 1 rejected (shrinking profile unsupported)", "validateProfile(3, 0.9)", "exception", throws([] { validateProfile(3, 0.9); }));
    checkTrue("non-finite r rejected", "validateProfile(3, NaN)", "exception", throws([] { validateProfile(3, std::nan("")); }));
    checkTrue("h1 <= 0 rejected", "layerHeights(0, 1.2, 3)", "exception", throws([] { layerHeights(0.0, 1.2, 3); }));
    checkTrue("A <= 0 rejected", "firstHeightFromAspect(1, 0)", "exception", throws([] { firstHeightFromAspect(1.0, 0.0); }));
    checkTrue("A non-finite rejected", "firstHeightFromAspect(1, inf)", "exception", throws([] { firstHeightFromAspect(1.0, INFINITY); }));

    std::printf("=== D. the 18 branch checks of section 19\n");
    // fan of node 0 at the origin: neighbours 1..5 at distances 1, 2, 2, 3, 2 (mean 2.0)
    std::vector<V3> X = {{0, 0, 0}, {1, 0, 0}, {0, 2, 0}, {-2, 0, 0}, {0, -3, 0}, {0, 0, 2}};
    auto coord = [&](int i) { return X[i]; };
    const std::vector<std::array<int, 3>> fan = {{0, 1, 2}, {0, 2, 3}, {0, 3, 4}, {0, 4, 1}, {0, 1, 5}};
    const BaseSize b0 = localBaseSize(0, fan, coord);
    check("D01 unique-neighbour mean", "fan of 5 faces, neighbour distances 1,2,2,3,2", 2.0, b0.Lb, 1e-15);
    {
        auto fan2 = fan;
        fan2.push_back({0, 2, 5}), fan2.push_back({0, 1, 2}); // neighbours 1, 2, 5 again: no extra weight
        check("D02 repeated neighbour has no effect", "same fan + faces (0,2,5), (0,1,2) again", b0.Lb, localBaseSize(0, fan2, coord).Lb, 0);
    }
    {
        std::vector<V3> Y = X;
        for (auto& p : Y) p = 1000.0 * p;
        check("D03 length scaling (x 1000)", "coordinates x 1000", 1000.0 * b0.Lb, localBaseSize(0, fan, [&](int i) { return Y[i]; }).Lb, 1e-12);
        for (auto& p : Y) p = p + V3{123.5, -77.25, 9e3};
        check("D04 translation invariance", "coordinates x 1000 + (123.5, -77.25, 9000)", 1000.0 * b0.Lb, localBaseSize(0, fan, [&](int i) { return Y[i]; }).Lb, 1e-9);
    }
    check("D05 aspect-ratio division h = Lb / A", "Lb = 2.0, A = 5.294117647058823", 2.0 / 5.294117647058823, firstHeightFromAspect(b0.Lb, 5.294117647058823), 1e-15);
    {
        const std::vector<V3> n = {{1, 0, 0}, {0, 1, 0}};
        bool ok;
        const V3 d = groupDirection(n, {{0}, {1}}, ok);
        check("D06 bisector of two perpendicular normals, d.x", "groups {(1,0,0)}, {(0,1,0)}", 1 / S2, d.x, 1e-15);
        check("D06 bisector of two perpendicular normals, d.y", "groups {(1,0,0)}, {(0,1,0)}", 1 / S2, d.y, 1e-15);
        check("D07 min-dot score q = 1/sqrt 2", "q = min(n_i . d)", 1 / S2, compatibility(n, d), 1e-15);
    }
    {
        const V3 nRef{0, 0, 1}, nNew{std::sin(0.4), 0, std::cos(0.4)};
        double hn;
        const bool ok = projectionPreservingHeight(0.5, nRef, nNew, 0.5, hn);
        check("D08 projection-preserving correction", "h = 0.5, angle 0.4 rad: (h_new n_new) . n_ref", 0.5, ok ? hn * dot(nNew, nRef) : -1, 1e-15);
        double h2;
        checkTrue("D08b no division for an unsafe dot product", "n_ref . n_new = cos(80 deg) < 0.5", "not applied, h unchanged",
                  !projectionPreservingHeight(0.5, nRef, V3{std::sin(1.396), 0, std::cos(1.396)}, 0.5, h2) && h2 == 0.5);
    }
    check("D09 a negative normal enters the score", "normals (0,0,1), (0,0,-1); d = (0,0,1)", -1.0, compatibility({{0, 0, 1}, {0, 0, -1}}, {0, 0, 1}), 0);
    {
        // group A has three faces, group B one: equal contribution per GROUP -> bisector, not the face-count weighted mean
        const std::vector<V3> n = {{1, 0, 0}, {1, 0, 0}, {1, 0, 0}, {0, 1, 0}};
        bool ok;
        const V3 d = groupDirection(n, {{0, 1, 2}, {3}}, ok);
        check("D10 equal contribution per group", "group A: 3 x (1,0,0), group B: 1 x (0,1,0): d.y / d.x", 1.0, d.y / d.x, 1e-15);
    }
    {
        V3 xn;
        double ell;
        radialUpdate({3, 4, 0}, {0, 0, 0}, 0.5, 0.0, xn, &ell);
        check("D11 radial compression", "x = (3,4,0), anchor 0, s = 0.5: |x_new|", 2.5, norm(xn), 1e-15);
        radialUpdate({3, 4, 0}, {0, 0, 0}, 0.5, 4.0, xn, &ell);
        check("D12 radial floor", "same with ell_floor = 4", 4.0, norm(xn), 1e-15);
        checkTrue("D12b ell = 0 handled before the division", "x = anchor", "no move, returns false", !radialUpdate({1, 1, 1}, {1, 1, 1}, 0.5, 0.1, xn) && norm(xn - V3{1, 1, 1}) == 0);
    }
    {
        double hf;
        linkedFirstOffset(0.3, 0.5, 0.2, hf);
        check("D13 linked offset scaling", "h_adjusted 0.3, h_requested 0.5, h_first_old 0.2", 0.12, hf, 1e-16);
        checkTrue("D13b invalid denominator: not applied", "h_requested = 0", "unchanged, returns false", !linkedFirstOffset(0.3, 0.0, 0.2, hf) && hf == 0.2);
    }
    check("D14 score clamping", "collinear normal scaled by 1.0000001", 1.0, compatibility({{0, 0, 1.0000001}}, {0, 0, 1}), 0);
    check("D15 cos(88 deg)", "kCos88", std::cos(88.0 * 3.14159265358979323846 / 180.0), kCos88, 1e-16);
    {
        const Gap g = gapCompression(2.0, 0.2, 1.2, 1.8);
        check("D16 gap ratio s = D_available / T_sum", "D = 2, c = 0.2, T_self = 1.2, T_opposite = 1.8", 0.6, g.s, 1e-15);
        check("D17 scaled demand", "s (T_self + T_opposite)", 1.8, g.s * g.Tsum, 1e-15);
        check("D18 offset floor", "h_requested = 0.5, h_floor = 0.35, s = 0.6", 0.35, compressedHeight(g.s, 0.5, 0.35), 0);
    }
    std::printf("=== E. gap branches and the column fit [18]\n");
    checkTrue("no compression when T_sum <= D_available", "D = 4, c = 0.2, T = 1.2 + 1.8", "Fits, s = 1", gapCompression(4, 0.2, 1.2, 1.8).branch == GapBranch::Fits && gapCompression(4, 0.2, 1.2, 1.8).s == 1);
    checkTrue("D_available <= 0 is its own branch", "D = 0.1, c = 0.2", "NoRoom (no negative factor)", gapCompression(0.1, 0.2, 1.2, 1.8).branch == GapBranch::NoRoom && gapCompression(0.1, 0.2, 1.2, 1.8).s == 1);
    checkTrue("zero demand is its own branch", "T_self = T_opposite = 0", "ZeroDemand", gapCompression(1, 0.2, 0, 0).branch == GapBranch::ZeroDemand);
    checkTrue("invalid input is its own branch", "D = NaN", "Invalid", gapCompression(std::nan(""), 0.2, 1, 1).branch == GapBranch::Invalid);
    {
        const std::vector<double> h = layerHeights(0.2, 1.2, 3); // 0.2 0.24 0.288, total 0.728
        auto noFloor = [](int) { return 0.0; };
        ColumnFit f = fitColumn(h, 0.728 * 0.6, noFloor, false);
        check("both sides fit after compression: total", "requested 0.728, allowed 0.4368, no floor", 0.4368, f.h[0] + f.h[1] + f.h[2], 1e-15);
        check("compression keeps the growth ratio", "h2 / h1 after compression", 1.2, f.h[1] / f.h[0], 1e-14);
        checkTrue("all layers kept", "n", "3", f.n == 3 && f.compressed && !f.terminated);
        f = fitColumn(h, 0.39, [&](int i) { return 0.9 * h[i]; }, false); // floor 90 %: 3 layers need 0.655, 2 layers 0.396 > 0.39
        checkTrue("floor prevents the compression -> upper layers terminated", "allowed 0.39, floor = 0.9 x requested", "n = 1, h1 = 0.2 uncompressed",
                  f.n == 1 && f.terminated && f.h[0] == 0.2 && f.h[1] == 0 && f.h[2] == 0);
        f = fitColumn(h, 0.4, [&](int i) { return 0.9 * h[i]; }, false); // 2 layers fit with s = 0.909 >= floor
        check("floor not reached: two layers compressed by 0.4 / 0.44", "allowed 0.4, floor = 0.9 x requested: h1", 0.2 * 0.4 / 0.44, f.n == 2 ? f.h[0] : -1, 1e-15);
        f = fitColumn(h, 0.5, noFloor, true);
        check("keep first height: h1 unchanged", "allowed 0.5, keepFirst", 0.2, f.h[0], 0);
        check("keep first height: the rest takes what is left", "h2 + h3", 0.3, f.h[1] + f.h[2], 1e-15);
        checkTrue("keep first height: protection recorded", "flags", "firstKept, no conflict", f.firstKept && !f.firstConflict);
        f = fitColumn(h, 0.1, noFloor, true);
        checkTrue("keep first height conflict is reported, not hidden", "allowed 0.1 < h1 = 0.2, keepFirst", "n = 1, h1 = 0.2, conflict flag", f.n == 1 && f.h[0] == 0.2 && f.firstConflict);
        f = fitColumn(h, 0.6, noFloor, 2); // grow: 0.2 + 0.2 q + 0.2 q^2 = 0.6 -> q = 1
        check("keep first (grow): h1 unchanged", "allowed 0.6, grow", 0.2, f.h[0], 0);
        check("keep first (grow): total fits", "h1 + h2 + h3", 0.6, f.h[0] + f.h[1] + f.h[2], 1e-12);
        checkTrue("keep first (grow): no layer thinner than h1, growth kept >= 1", "h2 >= h1, h3 >= h2",
                  "monotone", f.n == 3 && f.h[1] >= f.h[0] * (1 - 1e-12) && f.h[2] >= f.h[1] * (1 - 1e-12) && f.firstKept);
        f = fitColumn(h, 0.65, noFloor, 2);
        check("keep first (grow): common ratio of the fitted column", "h3/h2 = h2/h1", f.h[1] / f.h[0], f.h[2] / f.h[1], 1e-12);
        f = fitColumn(h, 0.5, noFloor, 2); // 3 x 0.2 = 0.6 > 0.5: one layer dropped, 2 x 0.2 .. 0.44 fit 0.5 with q = 1.2? 0.2+0.24 = 0.44 <= 0.5
        checkTrue("keep first (grow): upper layer dropped when n uniform layers of h1 do not fit", "allowed 0.5",
                  "n = 2, requested h1 h2 kept", f.n == 2 && f.terminated && f.h[0] == 0.2 && std::abs(f.h[1] - 0.24) < 1e-15 && f.h[2] == 0);
        f = fitColumn(h, 0.1, noFloor, 2);
        checkTrue("keep first (grow): conflict reported", "allowed 0.1 < h1", "n = 1, conflict", f.n == 1 && f.firstConflict);
        check("last-ratio growth", "h1 0.01, last 0.16, N 5: (16)^(1/4)", 2.0, lastRatioGrowth(0.01, 0.16, 5), 1e-14);
        check("last-ratio growth clamped to 1", "h1 above the last height", 1.0, lastRatioGrowth(0.2, 0.1, 4), 0);
        check("last-ratio growth, one layer", "N = 1", 1.0, lastRatioGrowth(0.01, 0.5, 1), 0);
        f = fitColumn(h, 0.0, noFloor, false);
        checkTrue("nothing allowed: terminated, never zero-height layers", "allowed 0", "n = 0", f.n == 0 && f.terminated);
        f = fitColumn(h, 1.0, noFloor, false);
        checkTrue("enough room: requested profile unchanged", "allowed 1.0 >= 0.728", "n = 3, not compressed", f.n == 3 && !f.compressed && f.h[2] == h[2]);
    }
    std::printf("=== F. local base size: special fans and errors [15]\n");
    {
        const BaseSize b1 = localBaseSize(0, {{0, 1, 2}}, coord);
        check("single face (low valence): same mean, flagged", "1 face, neighbours at 1 and 2", 1.5, b1.Lb, 1e-15);
        checkTrue("1 / 2 / 4 incident faces are flagged as special branch", "nFaces = 1, 2, 4 vs 5",
                  "flag set for 1, 2, 4 only", !b1.general && !localBaseSize(0, {{0, 1, 2}, {0, 2, 3}}, coord).general &&
                                                   !localBaseSize(0, {{0, 1, 2}, {0, 2, 3}, {0, 3, 4}, {0, 4, 1}}, coord).general && b0.general);
        const std::vector<std::array<int, 3>> perm = {{5, 0, 1}, {4, 1, 0}, {3, 0, 2}, {2, 0, 1}, {0, 3, 4}};
        check("node / face ordering has no effect", "faces and their nodes permuted", b0.Lb, localBaseSize(0, perm, coord).Lb, 1e-15);
        checkTrue("m = 0 is an error", "no incident face", "exception", throws([&] { localBaseSize(0, {}, coord); }));
        std::vector<V3> Z = X;
        Z[1] = Z[0];
        checkTrue("zero length is an error", "neighbour coincides with the node", "exception", throws([&] { localBaseSize(0, fan, [&](int i) { return Z[i]; }); }));
        Z[1] = {std::nan(""), 0, 0};
        checkTrue("non-finite coordinate is an error", "neighbour coordinate NaN", "exception", throws([&] { localBaseSize(0, fan, [&](int i) { return Z[i]; }); }));
    }
    std::printf("=== G. group FORMATION (separate from the vector arithmetic of given groups) [16, 19]\n");
    {
        const double th = 30.0 * 3.14159265358979323846 / 180.0;
        // flat fan: 6 faces, all (0,0,1)
        std::vector<V3> flat(6, V3{0, 0, 1});
        std::vector<std::pair<int, int>> ring;
        for (int i = 0; i < 6; ++i) ring.push_back({i, (i + 1) % 6});
        checkTrue("flat wall: one group", "6 coplanar faces, theta 30 deg", "1 group of 6", formGroups(flat, ring, th).size() == 1 && formGroups(flat, ring, th)[0].size() == 6);
        // cylinder-like fan: consecutive faces turn by 18 deg (total 90 deg): a chain of small turns is ONE group
        std::vector<V3> cyl;
        for (int i = 0; i < 6; ++i) cyl.push_back({std::cos(i * 0.314159265), std::sin(i * 0.314159265), 0});
        std::vector<std::pair<int, int>> chain;
        for (int i = 0; i + 1 < 6; ++i) chain.push_back({i, i + 1});
        checkTrue("cylinder: chain of 18 deg turns stays one group", "6 faces, 18 deg between neighbours", "1 group", formGroups(cyl, chain, th).size() == 1);
        // sharp 90 deg edge: 3 faces on each side
        std::vector<V3> edge = {{1, 0, 0}, {1, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 1, 0}, {0, 1, 0}};
        const auto ge = formGroups(edge, ring, th);
        checkTrue("sharp 90 deg edge: two groups of three", "faces 0-2 (1,0,0), 3-5 (0,1,0)", "{0,1,2}, {3,4,5}", ge.size() == 2 && ge[0] == std::vector<int>({0, 1, 2}) && ge[1] == std::vector<int>({3, 4, 5}));
        std::vector<std::pair<int, int>> rev(ring.rbegin(), ring.rend());
        for (auto& p : rev) std::swap(p.first, p.second);
        checkTrue("adjacency order has no effect", "same edge, adjacency list reversed and swapped", "same groups", formGroups(edge, rev, th) == ge);
        // split fan: equal normals that are NOT adjacent do not join
        std::vector<V3> split = {{1, 0, 0}, {0, 1, 0}, {1, 0, 0}, {0, 1, 0}};
        checkTrue("split fan: equal but non-adjacent faces stay apart", "normals x, y, x, y in a ring", "4 groups", formGroups(split, {{0, 1}, {1, 2}, {2, 3}, {3, 0}}, th).size() == 4);
        checkTrue("theta is an explicit parameter", "18 deg turns with theta = 10 deg", "6 groups", formGroups(cyl, chain, 10.0 * 3.14159265358979323846 / 180.0).size() == 6);
        // the full candidate on the sharp edge
        const Direction d = candidateDirection(edge, ring, th);
        check("sharp edge candidate: q", "two groups at 90 deg", 1 / S2, d.q, 1e-15);
        checkTrue("sharp edge candidate: method", "q >= cos 88 deg", "GroupMean, not corrected", d.method == DirMethod::GroupMean && !d.corrected && d.nGroups == 2);
        const Direction ds = candidateDirection({{0, 0, 1}}, {}, th);
        checkTrue("single face: its normal", "one face (0,0,1)", "d = (0,0,1), q = 1", ds.method == DirMethod::SingleFace && ds.d.z == 1 && ds.q == 1);
    }
    std::printf("=== H. opposing normals, near-zero sum, the cos 88 deg branch [16]\n");
    {
        const double th = 30.0 * 3.14159265358979323846 / 180.0;
        bool ok;
        groupDirection({{0, 0, 1}, {0, 0, -1}}, {{0}, {1}}, ok);
        checkTrue("zero vector is never normalised", "groups (0,0,1) and (0,0,-1)", "ok = false", !ok);
        const Direction d = candidateDirection({{0, 0, 1}, {0, 0, -1}}, {{0, 1}}, th);
        checkTrue("opposing normals: no usable direction", "fan (0,0,1), (0,0,-1)", "method None, zeroSum", d.method == DirMethod::None && d.zeroSum);
        // knife edge: normals 176 deg apart -> q of the bisector = cos 88 deg - a hair: the extra candidate is evaluated
        const double a = 88.5 * 3.14159265358979323846 / 180.0;
        const std::vector<V3> knife = {{std::sin(a), 0, std::cos(a)}, {-std::sin(a), 0, std::cos(a)}};
        const Direction dk = candidateDirection(knife, {{0, 1}}, th);
        check("knife edge: q below the trigger", "normals 177 deg apart", std::cos(a), dk.qGroup, 1e-15);
        checkTrue("trigger evaluates the extra candidate; best direction kept", "q < cos 88 deg", "q >= q of the general candidate", dk.q >= dk.qGroup - 1e-15 && dk.q > 0);
        // three groups where the equal-weight sum is poor but a better direction exists
        const std::vector<V3> tri3 = {{1, 0, 0}, {-0.98, 0.2, 0}, {0, 0.2, 0.98}};
        double q;
        const V3 mv = mostVisibleDirection(tri3, q, ok);
        bool gok;
        const V3 gs = groupDirection(tri3, {{0}, {1}, {2}}, gok);
        checkTrue("most visible direction is at least as good as the group sum", "normals (1,0,0), (-0.98,0.2,0), (0,0.2,0.98)", "q_mv >= q_sum, q_mv > 0",
                  ok && q >= compatibility(tri3, gs) - 1e-12 && q > 0 && std::abs(norm(mv) - 1) < 1e-12);
        check("most visible direction of a perpendicular pair = bisector", "normals (1,0,0), (0,1,0)", 1 / S2, (mostVisibleDirection({{1, 0, 0}, {0, 1, 0}}, q, ok), q), 1e-15);
    }
    std::printf("=== I. local regularisation candidate [11.4]\n");
    {
        V3 c;
        const bool moved = midpointCandidate({0, 0, 0}, {2, 0, 0}, {3, 0, 0}, c);
        check("midpoint example 0, 2, 3 -> first interval", "x = 0, 2, 3 mm", 1.5, moved ? c.x - 0 : -1, 0);
        check("midpoint example 0, 2, 3 -> second interval", "x = 0, 2, 3 mm", 1.5, moved ? 3 - c.x : -1, 0);
        checkTrue("no candidate when the next interval is not smaller", "x = 0, 1, 3", "unchanged", !midpointCandidate({0, 0, 0}, {1, 0, 0}, {3, 0, 0}, c) && c.x == 1);
        checkTrue("at most five sweeps in this branch", "kMaxRegulariseSweeps", "5", kMaxRegulariseSweeps == 5);
    }
    std::printf("=== J. unit change: mm vs m gives physically equivalent results [19]\n");
    {
        // the same wall node in mm and in m (scale 0.001): lengths scale, ratios and angles do not
        std::vector<V3> Xm = X;
        for (auto& p : Xm) p = 0.001 * p;
        const double LbMm = localBaseSize(0, fan, coord).Lb, LbM = localBaseSize(0, fan, [&](int i) { return Xm[i]; }).Lb;
        check("L_b: m x 1000 = mm", "fan in mm and in m", LbMm, 1000 * LbM, 1e-12);
        check("aspect-ratio h1: m x 1000 = mm", "A1 = 5.294117647058823", firstHeightFromAspect(LbMm, 5.294117647058823), 1000 * firstHeightFromAspect(LbM, 5.294117647058823), 1e-12);
        const Gap gmm = gapCompression(2.0, 0.2, 1.2, 1.8), gm = gapCompression(2.0e-3, 0.2e-3, 1.2e-3, 1.8e-3);
        check("gap factor s is dimensionless", "D, c, T in mm and in m", gmm.s, gm.s, 1e-13);
        check("compressed height: m x 1000 = mm", "h_requested 0.5 mm, floor 0.35 mm", compressedHeight(gmm.s, 0.5, 0.35), 1000 * compressedHeight(gm.s, 0.5e-3, 0.35e-3), 1e-13);
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
