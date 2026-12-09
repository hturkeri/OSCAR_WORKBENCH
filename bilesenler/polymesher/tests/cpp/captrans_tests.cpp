// captrans_tests.cpp - unit tests of pm_captrans.hpp (last BL cell -> first poly core cell: closed forms, seed height
// rule, seed plan, per-cap ratios).  Plain main(), no framework.  Build and run from the repository root:
//   g++ -O1 -std=c++17 -I. tests/cpp/captrans_tests.cpp -o captrans_tests && ./captrans_tests
// Every check prints: name | input | expected | actual | tolerance | PASS/FAIL.  Exit code 1 if any check fails.
// The closed forms are derivations for IDEAL geometry; no check here is a rule of a reference mesher.
#include "pm_captrans.hpp"

#include <array>
#include <cstdio>
#include <string>

using pct::V3;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-58s | %-58s | exp %-20.12g | act %-20.12g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-58s | %-58s | exp %-20s | act %-20s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)",
                "exact", ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static double tetVol(const V3& a, const V3& b, const V3& c, const V3& d) { return pct::dot(pct::cross(b - a, c - a), d - a) / 6.0; }
static V3 circumcentre(const V3& p0, const V3& p1, const V3& p2, const V3& p3)
{
    const V3 a = p1 - p0, b = p2 - p0, c = p3 - p0;
    const double D = 2.0 * pct::dot(a, pct::cross(b, c));
    const V3 n = pct::dot(a, a) * pct::cross(b, c) + pct::dot(b, b) * pct::cross(c, a) + pct::dot(c, c) * pct::cross(a, b);
    return p0 + (1.0 / D) * n;
}
// volume of a (possibly tapered) prism between two triangles a0 a1 a2 (bottom) and b0 b1 b2 (top), split into three tets
static double prismVol(const std::array<V3, 3>& a, const std::array<V3, 3>& b)
{
    return std::abs(tetVol(a[0], a[1], a[2], b[0])) + std::abs(tetVol(a[1], a[2], b[0], b[1])) + std::abs(tetVol(a[2], b[0], b[1], b[2]));
}
static double triArea(const V3& a, const V3& b, const V3& c) { return 0.5 * pct::norm(pct::cross(b - a, c - a)); }

int main()
{
    // ------------------------------------------------------------------ 1. ideal prism / tet on a common triangle
    {
        const V3 a{0, 0, 0}, b{2, 0, 0}, c{0.4, 1.7, 0};
        const double A = triArea(a, b, c), tN = 0.31, H = 1.9;
        const std::array<V3, 3> bot{{{0, 0, -tN}, {2, 0, -tN}, {0.4, 1.7, -tN}}}, top{{a, b, c}};
        const double vBl = prismVol(bot, top), vTet = std::abs(tetVol(a, b, c, {0.9, 0.3, H}));
        check("ideal prism volume V_BL = A t_N", "triangle (0,0),(2,0),(0.4,1.7), t_N 0.31", pct::prismVolume(A, tN), vBl, 1e-13);
        check("ideal tet volume V_tet = A H / 3", "apex at height 1.9 (any position)", pct::tetVolume(A, H), vTet, 1e-13);
        check("V_tet / V_BL = H / (3 t_N)", "from the coordinates", pct::tetPrismRatio(H, tN), vTet / vBl, 1e-13);
        check("V_tet / V_BL = 1 / (3 tau_h)", "tau_h = t_N / H", pct::ratioFromTauH(pct::tauH(tN, H)), vTet / vBl, 1e-13);
        check("target q*: t_N = H / (3 q*)", "q* = 1.25, H = 1.9", 1.25, pct::tetPrismRatio(H, pct::lastLayerForTetTarget(H, 1.25)), 1e-13);
    }
    // ------------------------------------------------------------------ 2. regular tet
    {
        const double L = 1.7;
        const V3 a{0, 0, 0}, b{L, 0, 0}, c{L / 2, L * std::sqrt(3.0) / 2, 0}, d{L / 2, L * std::sqrt(3.0) / 6, L * std::sqrt(2.0 / 3.0)};
        check("regular tet: all edges L", "edge a-d", L, pct::norm(d - a), 1e-13);
        check("regular tet: all edges L", "edge b-d", L, pct::norm(d - b), 1e-13);
        check("regular tet: all edges L", "edge c-d", L, pct::norm(d - c), 1e-13);
        check("regular tet height H = sqrt(2/3) L", "apex height from the coordinates", pct::regularTetHeight(L), d.z, 1e-13);
        const double tEq = pct::equalVolumeLastLayer(L);
        check("equal volume: t_N = H / 3", "V_tet / V_BL with t_N = H/3", 1.0, std::abs(tetVol(a, b, c, d)) / (triArea(a, b, c) * tEq), 1e-13);
        check("equal volume: t_N / L = sqrt(2/3)/3", "ideal geometry only", 0.2721655269759087, tEq / L, 1e-15);
        check("tau_h of the equal-volume regular tet", "t_N / H", 1.0 / 3.0, pct::tauH(tEq, pct::regularTetHeight(L)), 1e-15);
        // the project's 'transition' rule uses L_b (mean node distance), a different definition: same number only if L_b = L
        const double transition = 0.272, Lb = 1.2 * L; // an L_b that is not the tet edge
        checkTrue("transition (t_N / L_b) is not tau_h (t_N / H)", "transition 0.272, L_b = 1.2 L, H = 0.8165 L", "different values",
                  std::abs(pct::tauH(transition * Lb, pct::regularTetHeight(L)) - transition) > 0.1);
        check("tau_h for transition 0.272 with L_b = L", "0.272 / sqrt(2/3)", 0.272 / std::sqrt(2.0 / 3.0), pct::tauH(transition * L, pct::regularTetHeight(L)), 1e-15);
    }
    // ------------------------------------------------------------------ 3. layer series
    {
        const double tN = 0.272, r = 1.2;
        const int N = 3;
        const double t1 = pct::firstFromLast(tN, r, N);
        check("t_1 = t_N / r^(N-1)", "t_N 0.272, r 1.2, N 3", 0.272 / 1.44, t1, 1e-16);
        check("t_k = t_1 r^(k-1): k = N gives t_N", "k = 3", tN, pct::layerThickness(t1, r, N), 1e-16);
        double sum = 0;
        for (int k = 1; k <= N; ++k) sum += pct::layerThickness(t1, r, k);
        check("T = t_1 (r^N - 1)/(r - 1)", "sum of the layers", sum, pct::totalThickness(t1, r, N), 1e-15);
        check("T for t_N 0.272, r 1.2, N 3", "0.68755556 (x L_b in the transition rule)", 0.6875555555555556, pct::totalThickness(t1, r, N), 1e-15);
        check("r = 1: T = N t_1", "t_1 0.25, N 7", 1.75, pct::totalThickness(0.25, 1.0, 7), 1e-15);
        check("r -> 1 is continuous", "r = 1 + 1e-9", 1.75, pct::totalThickness(0.25, 1.0 + 1e-9, 7), 1e-7);
        check("N = 4 with the same t_N", "t_1 = t_N / r^3", 0.272 / 1.728, pct::firstFromLast(tN, r, 4), 1e-16);
    }
    // ------------------------------------------------------------------ 4. compression at a fixed cap
    {
        const V3 a{0, 0, 0}, b{1, 0, 0}, c{0, 1, 0};
        const double A = triArea(a, b, c), tN = 0.2, vPoly = 0.17;
        const pct::Ratio r0 = pct::capRatio(vPoly, A * tN, A);
        for (double lambda : {0.5, 0.36, 0.8})
        {
            const std::array<V3, 3> bot{{{0, 0, -lambda * tN}, {1, 0, -lambda * tN}, {0, 1, -lambda * tN}}}, top{{a, b, c}};
            const pct::Ratio r1 = pct::capRatio(vPoly, prismVol(bot, top), A);
            check("compression t_N' = lambda t_N: q' = q / lambda", "lambda " + std::to_string(lambda), pct::ratioAfterCompression(r0.q, lambda), r1.q, 1e-13);
        }
        check("half thickness doubles the ratio", "lambda 0.5", 2.0, pct::ratioAfterCompression(1.0, 0.5), 0);
    }
    // ------------------------------------------------------------------ 5. real volume / area, curved and varying section
    {
        // tapered last-layer cell: bottom triangle scaled by s about its centroid (convex wall: the cap is larger)
        const V3 a{0, 0, 0}, b{1, 0, 0}, c{0.5, 0.9, 0};
        const V3 g = (1.0 / 3.0) * (a + b + c);
        const double t = 0.3, s = 0.8;
        auto sc = [&](const V3& p) { return V3{g.x + s * (p.x - g.x), g.y + s * (p.y - g.y), -t}; };
        const std::array<V3, 3> bot{{sc(a), sc(b), sc(c)}}, top{{a, b, c}};
        const double A1 = triArea(a, b, c), A0 = s * s * A1, V = prismVol(bot, top);
        check("frustum volume t (A0 + A1 + sqrt(A0 A1)) / 3", "bottom scaled 0.8", t * (A0 + A1 + std::sqrt(A0 * A1)) / 3, V, 1e-13);
        const pct::Ratio r = pct::capRatio(1.0, V, A1);
        check("t_BL,eq = V_BL / A_cap (not t_N) on a varying section", "t_N 0.3", t * (1 + s + s * s) / 3, r.tEq, 1e-13);
        checkTrue("t_BL,eq differs from t_N when the section varies", "s = 0.8", "t_eq < t_N", r.tEq < t - 0.03);
        check("q = l_poly / t_BL,eq exactly", "same A_cap in both", r.q, r.lPoly / r.tEq, 1e-15);
        // annular last layer on a cylinder (cap at radius rho, wall at rho + t, concave wall seen from the fluid)
        const double rho = 2.0, th = 0.3, len = 1.0, tc = 0.25;
        const double Vc = 0.5 * th * ((rho + tc) * (rho + tc) - rho * rho) * len, Ac = rho * th * len;
        check("curved BL: V / A_cap = t (1 + t / (2 rho))", "rho 2, t 0.25", tc * (1 + tc / (2 * rho)), pct::capRatio(1.0, Vc, Ac).tEq, 1e-15);
    }
    // ------------------------------------------------------------------ 6. measured ratios: validity, direction, symmetry
    {
        const pct::Ratio r = pct::capRatio(3.0, 2.0, 4.0);
        check("l_poly = V_poly / A_cap", "3 / 4", 0.75, r.lPoly, 0);
        check("t_BL,eq = V_BL / A_cap", "2 / 4", 0.5, r.tEq, 0);
        check("q = V_poly / V_BL", "3 / 2", 1.5, r.q, 0);
        check("R = max(q, 1/q)", "q 1.5", 1.5, r.R, 0);
        const pct::Ratio s = pct::capRatio(2.0, 3.0, 4.0);
        check("directional q below 1 is kept", "2 / 3", 2.0 / 3.0, s.q, 1e-16);
        check("R of the inverse pair", "max(2/3, 3/2)", 1.5, s.R, 1e-15);
        checkTrue("negative V_BL is invalid (no absolute value)", "V_BL = -2", "invalid", !pct::capRatio(3.0, -2.0, 4.0).valid);
        checkTrue("zero V_poly is invalid", "V_poly = 0", "invalid", !pct::capRatio(0.0, 2.0, 4.0).valid);
        checkTrue("zero cap area is invalid", "A = 0", "invalid", !pct::capRatio(3.0, 2.0, 0.0).valid);
        std::vector<pct::CapRecord> rec(4);
        rec[0].r = pct::capRatio(3, 2, 4), rec[1].r = pct::capRatio(8, 2, 4), rec[2].r = pct::capRatio(3, -2, 4), rec[3].r = pct::capRatio(1, 2, 4);
        const pct::Summary sm = pct::summarize(rec, [](const pct::CapRecord&) { return true; });
        check("summary: invalid caps counted apart", "one negative volume in four", 1, double(sm.invalid), 0);
        check("summary: distribution holds the valid ones", "n", 3, double(sm.q.n), 0);
        check("summary: count above 3", "q = 1.5, 4, 0.5", 1, double(sm.q.above[2]), 0);
        check("summary: R of q 0.5 counts above 1.5", "R = 1.5, 4, 2", 2, double(sm.R.above[0]), 0);
        const pct::Align al = pct::alignment({0.3, 0.4, 2.0}, {0, 0, 1});
        check("d_n = |d . n|", "d (0.3, 0.4, 2)", 2.0, al.dn, 0);
        check("d_t = |d - (d.n) n|", "d (0.3, 0.4, 2)", 0.5, al.dt, 1e-16);
        check("alignment cosine", "2 / sqrt(4.25)", 2.0 / std::sqrt(4.25), al.cosine, 1e-16);
    }
    // ------------------------------------------------------------------ 7. tet level vs poly level in the prismatic arrangement
    {
        // cap nodes on a triangular lattice of edge h, one seeded node at height delta above each: every right prism has a
        // circumscribed sphere, so the circumcentres of its three tets coincide at height delta / 2
        const double h = 1.0, delta = 0.8, tN = 0.272;
        const V3 a{0, 0, 0}, b{h, 0, 0}, c{h / 2, h * std::sqrt(3.0) / 2, 0};
        const V3 A{0, 0, delta}, B{h, 0, delta}, C{h / 2, h * std::sqrt(3.0) / 2, delta};
        const V3 c1 = circumcentre(a, b, c, A), c2 = circumcentre(b, c, A, B), c3 = circumcentre(c, A, B, C);
        check("prism tets: circumcentre height delta / 2", "tet a b c A", pct::polyEquivalentLengthIdeal(delta), c1.z, 1e-14);
        check("prism tets: circumcentre height delta / 2", "tet b c A B", delta / 2, c2.z, 1e-14);
        check("prism tets: circumcentre height delta / 2", "tet c A B C", delta / 2, c3.z, 1e-14);
        check("prism tets: common circumcentre", "distance c1 - c3", 0.0, pct::norm(c1 - c3), 1e-14);
        // tet level: the tet on the cap triangle against the prism of the last layer on the same triangle
        const double At = triArea(a, b, c);
        check("tet level: V_tet / V_BL = delta / (3 t_N)", "delta 0.8, t_N 0.272", pct::tetPrismRatio(delta, tN), std::abs(tetVol(a, b, c, A)) / (At * tN), 1e-14);
        // poly level: the dual cell of a cap node is the prism over its surface Voronoi polygon with height delta / 2
        const double Avor = std::sqrt(3.0) / 2 * h * h;
        const pct::Ratio rp = pct::capRatio(Avor * delta / 2, Avor * tN, Avor);
        check("poly level: q = delta / (2 t_N)", "half dual cell of a boundary node", pct::polyRatioIdeal(delta, tN), rp.q, 1e-14);
        check("poly level / tet level = 3 / 2", "same node arrangement", 1.5, rp.q / pct::tetPrismRatio(delta, tN), 1e-14);
        check("seed height for q*", "q* = 1.5, t_N 0.272", 0.816, pct::seedHeightForTarget(1.5, tN), 1e-15);
        check("q* = 1.5 with the equal-volume t_N gives the regular tet height", "delta = 3 t_N = H", pct::regularTetHeight(1.0),
              pct::seedHeightForTarget(1.5, pct::equalVolumeLastLayer(1.0)), 1e-15);
        check("second ring over first ring, equal spacing", "half cell at the boundary", 2.0, pct::ringTwoOverRingOneIdeal(delta, delta), 0);
        check("second ring over first ring, next spacing 1.43 h", "delta 0.8", (0.8 + 1.43) / 0.8, pct::ringTwoOverRingOneIdeal(delta, 1.43), 1e-15);
    }
    // ------------------------------------------------------------------ 8. seed height rule
    {
        pct::Options o;
        pct::SeedHeight s = pct::seedHeight(0.272, 1.0, -1, o);
        check("seed height: target 2 q* t_N", "t_N 0.272, h_cap 1, no gap", 0.816, s.delta, 1e-15);
        check("seed height: limit code target", "", 0, s.limit, 0);
        s = pct::seedHeight(0.05, 1.0, -1, o);
        check("thin last layer: delta = minAspect h_cap (not t_N)", "t_N 0.05, h_cap 1", 0.5, s.delta, 0);
        check("thin last layer: limit code 1", "", 1, s.limit, 0);
        checkTrue("thin last layer: the first core edge is not t_N", "delta / t_N", "10", std::abs(s.delta / 0.05 - 10) < 1e-12);
        s = pct::seedHeight(0.6, 1.0, -1, o);
        check("thick last layer: delta = maxAspect h_cap", "t_N 0.6, h_cap 1", 1.0, s.delta, 0);
        check("thick last layer: limit code 2", "", 2, s.limit, 0);
        s = pct::seedHeight(0.272, 1.0, 2.1, o);
        check("gap: delta reduced to D_core / 3", "D_core 2.1", 0.7, s.delta, 1e-15);
        check("gap: limit code 3", "", 3, s.limit, 0);
        s = pct::seedHeight(0.272, 1.0, 1.2, o);
        check("narrow gap: one seed in the middle of the gap", "D_core 1.2: D/3 < 0.5 h_cap <= D/2", 0.6, s.delta, 1e-15);
        check("narrow gap: limit code 6, one layer", "", 6, s.limit + (s.layers - 1), 0);
        s = pct::seedHeight(0.272, 1.0, 0.9, o);
        checkTrue("gap too small: no seed", "D_core 0.9 < 2 x 0.5 h_cap", "rejected", !s.ok && s.limit == 4);
        {
            pct::Options om = o;
            om.mid = false;
            checkTrue("capSeedMid off: narrow gap rejected", "D_core 1.2", "rejected", !pct::seedHeight(0.272, 1.0, 1.2, om).ok);
        }
        s = pct::seedHeight(0.272, 1.0, 2.448, o);
        check("gap exactly 3 delta: target kept", "D_core 2.448", 0.816, s.delta, 1e-15);
        checkTrue("zero thickness: no seed", "t_N 0", "rejected", !pct::seedHeight(0.0, 1.0, -1, o).ok);
        o.layers = 2, o.growth = 1.3;
        s = pct::seedHeight(0.272, 1.0, 100, o);
        check("two seeded layers fit a wide gap", "D_core 100", 2, s.layers, 0);
        check("height of the second seeded layer", "delta (1 + 1.3)", 0.816 * 2.3, pct::seedLayerHeight(s.delta, o.growth, 2), 1e-15);
        s = pct::seedHeight(0.272, 1.0, 4.0, o);
        check("outer layer dropped first when the gap is short", "D_core 4 < 2.5 x 1.8768", 1, s.layers, 0);
        check("... and the first layer keeps its target", "", 0.816, s.delta, 1e-15);
    }
    // ------------------------------------------------------------------ 9. seed plan: opposing BLs in a narrow channel, termination
    {
        // two parallel plates z = 0 (normal +z) and z = D (normal -z), nodes on a square lattice of spacing 1
        auto channel = [](double D, double scale, bool terminateStrip) {
            std::vector<pct::SeedNode> nd;
            for (int side = 0; side < 2; ++side)
                for (int i = 0; i < 12; ++i)
                    for (int j = 0; j < 12; ++j)
                    {
                        pct::SeedNode n;
                        n.pos = {scale * i, scale * j, side ? scale * D : 0.0};
                        n.normal = {0, 0, side ? -1.0 : 1.0};
                        n.tN = scale * 0.272, n.hCap = scale * 1.0, n.dCore = scale * D, n.eligible = true;
                        if (terminateStrip && side == 0 && i >= 4 && i < 8) n.eligible = false, n.tN = 0; // columns terminated on a strip
                        nd.push_back(n);
                    }
            return nd;
        };
        pct::Options o;
        pct::SeedPlan P = pct::planSeeds(channel(6.0, 1.0, false), o);
        check("wide channel: every node gets its seed", "D = 6 h", 288, double(P.seeds.size()), 0);
        check("wide channel: seed height", "2 q* t_N", 0.816, P.seeds[0].height, 1e-15);
        P = pct::planSeeds(channel(2.1, 1.0, false), o);
        check("narrow channel: both sides seeded at D / 3", "D = 2.1 h", 288, double(P.seeds.size()), 0);
        double zLo = 0, zHi = 1e300;
        for (auto& s : P.seeds) (s.p.z < 1.05 ? zLo : zHi) = s.p.z < 1.05 ? std::max(zLo, s.p.z) : std::min(zHi, s.p.z);
        check("narrow channel: free middle third between opposing seeds", "z_hi - z_lo", 0.7, zHi - zLo, 1e-12);
        check("narrow channel: reduced-by-gap count", "all nodes", 288, double(P.limit[3]), 0);
        P = pct::planSeeds(channel(1.2, 1.0, false), o);
        check("narrow channel D = 1.2 h: one shared mid layer", "both caps propose z = D/2; duplicates dropped", 144, double(P.seeds.size()), 0);
        check("narrow channel D = 1.2 h: the other side counted 'tohum_yakin'", "", 144, double(P.byReason[pct::rSeedNear]), 0);
        bool midOk = true;
        for (auto& sd : P.seeds) midOk = midOk && std::abs(sd.p.z - 0.6) < 1e-12;
        checkTrue("narrow channel D = 1.2 h: seeds on the mid surface", "z = 0.6", "all", midOk);
        P = pct::planSeeds(channel(0.9, 1.0, false), o);
        check("very narrow channel: no seed, counted by reason", "D = 0.9 h", 0, double(P.seeds.size()), 0);
        check("very narrow channel: reason 'aralik'", "", 288, double(P.byReason[pct::rGap]), 0);
        P = pct::planSeeds(channel(6.0, 1.0, true), o);
        check("terminated strip: no seeds on columns without layers", "4 x 12 nodes not eligible", 288 - 48, double(P.seeds.size()), 0);
        check("terminated strip: reason 'uygun_degil'", "", 48, double(P.byReason[pct::rNotEligible]), 0);
        bool below = false;
        for (auto& s : P.seeds) below = below || (s.p.z < 3 && s.p.x >= 4 && s.p.x < 8);
        checkTrue("terminated strip: the core above it is left to the tet mesher", "no seed above the strip", "none", !below);
        // unit change: the same decisions in mm and m
        const pct::SeedPlan Pm = pct::planSeeds(channel(2.1, 1e-3, false), o), Pmm = pct::planSeeds(channel(2.1, 1.0, false), o);
        bool same = Pm.seeds.size() == Pmm.seeds.size();
        for (size_t i = 0; same && i < Pm.seeds.size(); ++i)
            same = Pm.seeds[i].node == Pmm.seeds[i].node && std::abs(Pm.seeds[i].height - 1e-3 * Pmm.seeds[i].height) < 1e-18;
        checkTrue("unit change mm -> m: same seeds", "coordinates x 1e-3", "same nodes, scaled heights", same);
        // concave corner: two walls meeting at 90 degrees; the seeds next to the corner would crowd -> dropped, never closer than the spacing
        std::vector<pct::SeedNode> corner;
        for (int i = 0; i < 10; ++i)
            for (int j = 0; j < 10; ++j)
            {
                pct::SeedNode n;
                n.pos = {double(i), double(j), 0}, n.normal = {0, 0, 1}, n.tN = 0.272, n.hCap = 1, n.dCore = 50, n.eligible = true;
                corner.push_back(n);
                if (i == 0) continue;
                pct::SeedNode m = n;
                m.pos = {0, double(j), double(i)}, m.normal = {1, 0, 0};
                corner.push_back(m);
            }
        P = pct::planSeeds(corner, o);
        double dmin = 1e300;
        for (size_t i = 0; i < P.seeds.size(); ++i)
            for (size_t j = i + 1; j < P.seeds.size(); ++j) dmin = std::min(dmin, pct::norm(P.seeds[i].p - P.seeds[j].p));
        checkTrue("concave corner: seeds keep the spacing", "capSeedSpacing 0.5 h_cap", ">= 0.5", dmin >= 0.5 - 1e-12);
        checkTrue("concave corner: crowding seeds are dropped and counted", "reasons", "> 0", P.byReason[pct::rBoundaryNear] + P.byReason[pct::rSeedNear] > 0);
        // two seeded layers in a wide channel, the second layer above the first of the same node
        {
            pct::Options od;
            check("default: one seeded layer", "pct::Options", 1, od.layers, 0);
            od.layers = 2;
            const pct::SeedPlan Pd = pct::planSeeds(channel(12.0, 1.0, false), od);
            check("capSeedLayers 2: two seeds per node in a wide channel", "D = 12 h", 576, double(Pd.seeds.size()), 0);
            double sp2 = 0;
            for (auto& sd : Pd.seeds)
                if (sd.layer == 2) sp2 = sd.spacing;
            check("capSeedLayers 2: second layer spacing = delta x capSeedGrowth", "0.816 x 1.3", 0.816 * 1.3, sp2, 1e-12);
        }
        // determinism: the same input twice
        const pct::SeedPlan P2 = pct::planSeeds(corner, o);
        bool det = P2.seeds.size() == P.seeds.size();
        for (size_t i = 0; det && i < P.seeds.size(); ++i) det = P.seeds[i].node == P2.seeds[i].node && P.seeds[i].p.x == P2.seeds[i].p.x;
        checkTrue("seed plan is deterministic", "two calls", "identical", det);
        // (v33.2) far-field triangles much larger than the grid cell (coarse grid of TriGrid): the face test still sees
        // them, and a far one changes nothing.  Plate z = 0 (12 x 12 nodes, triangulated) + one triangle of edge 4000 h.
        {
            auto plate = [&](double zBig, bool big) {
                std::vector<pct::SeedNode> nd = channel(60.0, 1.0, false);
                nd.resize(144); // the plate z = 0 only
                std::vector<std::array<int, 3>> tr;
                for (int i = 0; i < 11; ++i)
                    for (int j = 0; j < 11; ++j)
                    {
                        const int a = 12 * i + j, b = a + 12, c = b + 1, d = a + 1;
                        tr.push_back({a, b, c}), tr.push_back({a, c, d});
                    }
                if (big)
                {
                    const int n0 = int(nd.size());
                    for (auto q : {pct::V3{-2000, -2000, zBig}, pct::V3{2000, -2000, zBig}, pct::V3{0, 2000, zBig}})
                    {
                        pct::SeedNode n;
                        n.pos = q, n.normal = {0, 0, -1}, n.tN = 0, n.hCap = 1, n.dCore = 60, n.eligible = false;
                        nd.push_back(n);
                    }
                    tr.push_back({n0, n0 + 1, n0 + 2});
                }
                return std::make_pair(nd, tr);
            };
            const auto [n0, t0] = plate(0, false);
            const auto [n1, t1] = plate(0.5, true);
            const auto [n2, t2] = plate(100, true);
            const pct::SeedPlan Q0 = pct::planSeeds(n0, o, &t0), Q1 = pct::planSeeds(n1, o, &t1), Q2 = pct::planSeeds(n2, o, &t2);
            check("plate alone: every node seeded", "144 nodes", 144, double(Q0.seeds.size()), 0);
            check("huge triangle 0.5 h above the plate: all seeds 'yuz_yakin'", "edge 4000 h, coarse grid", 144, double(Q1.byReason[pct::rFaceNear]), 0);
            bool same = Q2.seeds.size() == Q0.seeds.size();
            for (size_t i = 0; same && i < Q0.seeds.size(); ++i) same = Q0.seeds[i].node == Q2.seeds[i].node && Q0.seeds[i].p.z == Q2.seeds[i].p.z;
            checkTrue("huge triangle far away: same plan", "z = 100 h", "identical", same);
        }
    }
    // ------------------------------------------------------------------ 10. keywords
    {
        pct::Options o;
        std::istringstream a("on"), b("1.25"), c("7"), d("x");
        checkTrue("readKey capSeed on", "", "seed = true", pct::readKey("capSeed", a, o) && o.seed && o.seedSet);
        checkTrue("readKey capSeedRatio 1.25", "", "ratio = 1.25", pct::readKey("capSeedRatio", b, o) && o.ratio == 1.25);
        bool threw = false;
        try { pct::readKey("capSeedLayers", c, o); }
        catch (const std::exception&) { threw = true; }
        checkTrue("readKey capSeedLayers 7 is refused", "range 1..3", "error", threw);
        checkTrue("unknown keyword is not consumed", "capFoo", "false", !pct::readKey("capFoo", d, o));
        // local size factor behind the seeded caps
        check("capSizeFactor: full factor up to reach0 h_cap", "d = 2 h_cap, f0 0.7, reach 3..8", 0.7, pct::capSizeFactor(2.0, 1.0, 0.7, 3, 8), 0);
        check("capSizeFactor: linear fade", "d = 5.5 h_cap", 0.85, pct::capSizeFactor(5.5, 1.0, 0.7, 3, 8), 1e-15);
        check("capSizeFactor: far field unchanged", "d = 8 h_cap", 1.0, pct::capSizeFactor(8.0, 1.0, 0.7, 3, 8), 0);
        check("capSizeFactor: far field unchanged", "d = 50 h_cap", 1.0, pct::capSizeFactor(50.0, 1.0, 0.7, 3, 8), 0);
        check("capSizeFactor: scale free", "d and h_cap x 1e-3", pct::capSizeFactor(4.0, 1.0, 0.7, 3, 8), pct::capSizeFactor(4e-3, 1e-3, 0.7, 3, 8), 1e-15);
        check("capSizeFactor: undefined cap size leaves the target alone", "h_cap = 0", 1.0, pct::capSizeFactor(1.0, 0.0, 0.7, 3, 8), 0);
        {
            pct::Options oo;
            std::istringstream r("2 1");
            bool th = false;
            try { pct::readKey("capSizeReach", r, oo); }
            catch (const std::exception&) { th = true; }
            checkTrue("readKey capSizeReach 2 1 is refused", "end <= full", "error", th);
        }
        const std::vector<double> v{1, 2, 3, 4, 5};
        check("percentile P50", "1..5", 3, pct::percentileSorted(v, 50), 0);
        check("percentile P95", "1..5", 4.8, pct::percentileSorted(v, 95), 1e-15);
    }
    // ------------------------------------------------------------------ local repair of a seed node (relaxNode)
    {
        // ball: the 8 tets from a free node to the faces of the octahedron +-1 on the axes; the free node is pushed
        // to 0.97 of the way to the face (1,1,1)/3, so the tet on that face is nearly flat
        const V3 v[6] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
        std::vector<pct::BallTet> ball;
        const V3 c0{0, 0, 0};
        for (int sx = 0; sx < 2; ++sx)
            for (int sy = 0; sy < 2; ++sy)
                for (int sz = 0; sz < 2; ++sz)
                {
                    pct::BallTet t;
                    t.p = {c0, v[sx], v[2 + sy], v[4 + sz]};
                    t.k = 0;
                    t.sign = tetVol(t.p[0], t.p[1], t.p[2], t.p[3]) >= 0 ? 1.0 : -1.0;
                    ball.push_back(t);
                }
        const V3 x0 = (0.97 / 3.0) * V3{1, 1, 1};
        double q0, q1, r0, r1;
        const V3 x1 = pct::relaxNode(ball, x0, 1.0, q0, q1);
        const V3 x2 = pct::relaxNode(ball, x0, 1.0, r0, r1);
        checkTrue("relaxNode: nearly flat tet before", "free node 0.97 of the way to a face", "q0 < 0.1", q0 < 0.1 && q0 > 0);
        checkTrue("relaxNode: smallest shape of the ball raised above 0.5", "octahedron ball", "q1 > 0.5", q1 > 0.5);
        check("relaxNode: reported value = ball minimum at the new node", "", q1, pct::ballMinShape(ball, x1), 0);
        bool pos = true;
        for (auto& t : ball)
        {
            std::array<V3, 4> p = t.p;
            p[t.k] = x1;
            pos = pos && t.sign * tetVol(p[0], p[1], p[2], p[3]) > 0;
        }
        checkTrue("relaxNode: every tet of the ball keeps its orientation", "", "all > 0", pos);
        checkTrue("relaxNode: deterministic", "same input twice", "same position", x1.x == x2.x && x1.y == x2.y && x1.z == x2.z && q1 == r1);
        double a0, a1;
        const V3 y = pct::relaxNode(ball, c0, 1.0, a0, a1);
        checkTrue("relaxNode: optimal node is not moved", "free node at the centre", "unchanged", y.x == 0 && y.y == 0 && y.z == 0 && a1 == a0);
        std::istringstream rl("remesh"), bad("maybe");
        pct::Options o2;
        checkTrue("readKey capSeedRepair remesh", "", "localRepair = false", pct::readKey("capSeedRepair", rl, o2) && !o2.localRepair);
        bool th = false;
        try { pct::readKey("capSeedRepair", bad, o2); }
        catch (const std::exception&) { th = true; }
        checkTrue("readKey capSeedRepair maybe is refused", "local | remesh", "error", th);
        checkTrue("capSeedRepair default local", "", "localRepair = true", pct::Options().localRepair);
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
