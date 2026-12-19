// bl_periodic_tests.cpp - (v33.8) BL-first with periodic patches: the columns and the core boundary of the two periodic
// sides must be exact images under the periodic transformation.  Case: 45 degree sector of an annular duct around the
// x axis (walls: inner r = 1 and outer r = 2 cylinders; periodic sides at 0 and 45 deg; inlet x = 0, outlet x = L).
// The angular spacing is graded, so the wall cells next to the two periodic sides differ in size: without the pairs
// the two sides get different columns (checked), with them the columns are images to round-off.
// Build: g++ -O2 -std=c++17 -fopenmp -I../.. bl_periodic_tests.cpp -o bl_periodic_tests
#include "pm_bl.hpp"
#include <cmath>
#include <cstdio>
#include <map>
#include <string>

using blm::V3;
static int nPass = 0, nFail = 0;
static void checkTrue(const std::string& name, bool ok, const std::string& info = "")
{
    std::printf("%-78s %s %s\n", name.c_str(), ok ? "PASS" : "FAIL", info.c_str());
    (ok ? nPass : nFail)++;
}
static const double PI = 3.14159265358979323846, ANG = PI / 4, LX = 3.0, R0 = 1.0, R1 = 2.0;
enum { F_IN = 1, F_OUT = 2, F_PA = 3, F_PB = 4, F_INLET = 5, F_OUTLET = 6 };
static V3 cyl(double x, double r, double th) { return V3{x, r * std::cos(th), r * std::sin(th)}; }

struct Case
{
    bl::Surface s;
    std::vector<std::array<int, 3>> pairs; // (node on 0 deg, node on 45 deg, 0)
};
static Case build(int nx, int nt, int nr)
{
    Case C;
    std::map<std::array<long long, 3>, int> id;
    auto node = [&](V3 p) {
        const std::array<long long, 3> k{std::llround(p.x * 1e9), std::llround(p.y * 1e9), std::llround(p.z * 1e9)};
        auto it = id.find(k);
        if (it != id.end()) return it->second;
        id[k] = int(C.s.x.size());
        C.s.x.push_back(p);
        return int(C.s.x.size()) - 1;
    };
    std::vector<double> th(nt + 1), xs(nx + 1), rs(nr + 1);
    for (int j = 0; j <= nt; ++j) { const double u = double(j) / nt; th[j] = ANG * (u + 0.3 * u * (1 - u)); } // graded: spacing 1.3 -> 0.7 x mean
    th[nt] = ANG;
    for (int i = 0; i <= nx; ++i) xs[i] = LX * i / nx;
    for (int k = 0; k <= nr; ++k) rs[k] = R0 + (R1 - R0) * k / nr;
    auto quad = [&](int a, int b, int c, int d, int face, int patch, bool flip) {
        // alternating diagonal, orientation left to checkSurface
        std::array<int, 3> t1{a, b, c}, t2{a, c, d};
        if (flip) t1 = {a, b, d}, t2 = {b, c, d};
        for (auto& t : {t1, t2}) C.s.tri.push_back(t), C.s.triFace.push_back(face), C.s.triPatch.push_back(patch), C.s.triBL.push_back(patch == 0);
    };
    for (int sd = 0; sd < 2; ++sd) // periodic sides: the same (x, r) grid and diagonals on both
        for (int i = 0; i < nx; ++i)
            for (int k = 0; k < nr; ++k)
            {
                const double t = sd ? ANG : 0.0;
                quad(node(cyl(xs[i], rs[k], t)), node(cyl(xs[i + 1], rs[k], t)), node(cyl(xs[i + 1], rs[k + 1], t)), node(cyl(xs[i], rs[k + 1], t)),
                     sd ? F_PB : F_PA, sd ? 2 : 1, (i + k) % 2);
            }
    for (int e = 0; e < 2; ++e) // inlet / outlet
        for (int j = 0; j < nt; ++j)
            for (int k = 0; k < nr; ++k)
            {
                const double x = e ? LX : 0.0;
                quad(node(cyl(x, rs[k], th[j])), node(cyl(x, rs[k], th[j + 1])), node(cyl(x, rs[k + 1], th[j + 1])), node(cyl(x, rs[k + 1], th[j])),
                     e ? F_OUTLET : F_INLET, e ? 4 : 3, (j + k) % 2);
            }
    for (int w = 0; w < 2; ++w) // walls (patch 0), numbered after the other boundaries: column index != node index
        for (int i = 0; i < nx; ++i)
            for (int j = 0; j < nt; ++j)
            {
                const double r = w ? R1 : R0;
                quad(node(cyl(xs[i], r, th[j])), node(cyl(xs[i + 1], r, th[j])), node(cyl(xs[i + 1], r, th[j + 1])), node(cyl(xs[i], r, th[j + 1])),
                     w ? F_OUT : F_IN, 0, (i + j) % 2);
            }
    // CAD classification: number of distinct faces at the node
    std::vector<std::vector<int>> nf(C.s.x.size());
    for (size_t t = 0; t < C.s.tri.size(); ++t)
        for (int v : C.s.tri[t]) nf[size_t(v)].push_back(C.s.triFace[t]);
    C.s.nodeDim.resize(C.s.x.size()), C.s.nodeTag.resize(C.s.x.size());
    for (size_t v = 0; v < nf.size(); ++v)
    {
        std::sort(nf[v].begin(), nf[v].end()), nf[v].erase(std::unique(nf[v].begin(), nf[v].end()), nf[v].end());
        C.s.nodeDim[v] = nf[v].size() == 1 ? 2 : nf[v].size() == 2 ? 1 : 0;
        C.s.nodeTag[v] = nf[v].size() == 1 ? nf[v][0] : -1;
    }
    for (int i = 0; i <= nx; ++i)
        for (int k = 0; k <= nr; ++k) C.pairs.push_back({node(cyl(xs[i], rs[k], 0.0)), node(cyl(xs[i], rs[k], ANG)), 0});
    return C;
}
static bool project(int dim, int tag, V3& p)
{
    if (dim != 2) return true; // curves / vertices: left (the test needs the faces only)
    const double r = std::hypot(p.y, p.z), t = std::atan2(p.z, p.y);
    switch (tag)
    {
    case F_IN: p = cyl(p.x, R0, t); return true;
    case F_OUT: p = cyl(p.x, R1, t); return true;
    case F_PA: p = V3{p.x, std::max(0.0, p.y), 0.0}; return true;
    case F_PB: { const V3 u{0, std::cos(ANG), std::sin(ANG)}; const double a = blm::dot(p, u); p = V3{p.x, a * u.y, a * u.z}; return true; }
    case F_INLET: p.x = 0; return true;
    case F_OUTLET: p.x = LX; return true;
    }
    (void)r;
    return false;
}
static bl::Params::PeriodicMap rot45()
{
    bl::Params::PeriodicMap M;
    const double c = std::cos(ANG), s = std::sin(ANG);
    M.R[1][1] = c, M.R[1][2] = -s, M.R[2][1] = s, M.R[2][2] = c;
    return M;
}
static V3 mapPt(const bl::Params::PeriodicMap& M, V3 p)
{
    return V3{M.R[0][0] * p.x + M.R[0][1] * p.y + M.R[0][2] * p.z, M.R[1][0] * p.x + M.R[1][1] * p.y + M.R[1][2] * p.z,
              M.R[2][0] * p.x + M.R[2][1] * p.y + M.R[2][2] * p.z} + M.t;
}
// largest image mismatch of the paired columns (all levels) and of the paired core-boundary nodes
static void mismatch(const Case& C, const bl::Result& R, const bl::Params::PeriodicMap& M, double& colErr, double& coreErr, double& hDiff)
{
    colErr = coreErr = hDiff = 0;
    for (auto& pr : C.pairs)
    {
        coreErr = std::max(coreErr, blm::norm(mapPt(M, R.core[size_t(pr[0])]) - R.core[size_t(pr[1])]));
        const int ca = R.colOf[size_t(pr[0])], cb = R.colOf[size_t(pr[1])];
        if (ca < 0 || cb < 0) continue;
        const auto &A = R.col[size_t(ca)], &B = R.col[size_t(cb)];
        for (size_t k = 0; k < A.pos.size(); ++k) colErr = std::max(colErr, blm::norm(mapPt(M, A.pos[k]) - B.pos[k]));
        hDiff = std::max(hDiff, std::abs(A.total() - B.total()));
    }
}

int main()
{
    std::printf("=== BL-first with periodic patches (45 deg annular sector, graded angular spacing)\n");
    for (int variant = 0; variant < 3; ++variant)
    {
        Case C = build(16, 10, 5);
        const bl::SurfaceCheck sc = bl::checkSurface(C.s, 1e-9);
        checkTrue("surface of the sector is closed and valid", sc.ok());
        bl::Params P;
        P.N = 5, P.growth = 1.2;
        std::string vn;
        if (variant == 0) P.mode = bl::Mode::LastRatio, P.firstH = 0.004, P.value = 0.272, P.constant = true, vn = "lastRatio + layerConstant";
        if (variant == 1) P.mode = bl::Mode::LastRatio, P.firstH = 0.004, P.value = 0.272, P.constant = false, vn = "lastRatio";
        if (variant == 2) P.mode = bl::Mode::Transition, P.value = 0.15, vn = "transition";
        const auto M = rot45();
        double e0c = 0, e0n = 0, e0h = 0;
        bl::Result R0;
        {
            bl::Generator g(C.s, P, project);
            R0 = g.run();
            const bl::Result& R = R0;
            checkTrue(vn + ": without pairs the stage succeeds", R.ok, R.error);
            if (R.ok) mismatch(C, R, M, e0c, e0n, e0h);
            char b[120];
            std::snprintf(b, sizeof b, "(column mismatch %.3g, total difference %.3g)", e0c, e0h);
            checkTrue(vn + ": without pairs the two sides differ (the test sees the problem)", R.ok && e0c > 1e-6, b);
        }
        P.perMaps = {M};
        P.perPairs = C.pairs;
        for (int nt : {1, 3})
        {
            P.threads = nt;
            bl::Generator g(C.s, P, project);
            const bl::Result R = g.run();
            checkTrue(vn + ": with pairs the stage succeeds (" + std::to_string(nt) + " threads)", R.ok, R.error);
            if (!R.ok) continue;
            double ec, en, eh;
            mismatch(C, R, M, ec, en, eh);
            char b[160];
            std::snprintf(b, sizeof b, "(columns %.2e, core %.2e, totals %.2e)", ec, en, eh);
            checkTrue(vn + ": paired columns and core nodes are images", ec < 1e-12 && en < 1e-12 && eh < 1e-14, b);
            long nFull = 0, nFull0 = 0;
            for (auto& c : R.col) nFull += c.n == P.N;
            for (auto& c : R0.col) nFull0 += c.n == P.N;
            char bb[120];
            std::snprintf(bb, sizeof bb, "(%ld of %zu columns with %d layers; without pairs %ld)", nFull, R.col.size(), P.N, nFull0);
            checkTrue(vn + ": the pairs cost no layers on this case", nFull >= nFull0 && nFull > long(R.col.size()) * 8 / 10, bb);
            bl::Surface core = C.s;
            core.x = R.core;
            checkTrue(vn + ": core boundary is a closed valid surface", bl::checkSurface(core, 1e-12).ok());
            double colCore = 0; // every wall node sits on top of its own column
            for (auto& c : R.col) colCore = std::max(colCore, blm::norm(R.core[size_t(c.node)] - c.pos[size_t(P.N)]));
            checkTrue(vn + ": core position of every wall node = top of its column", colCore == 0);
            // no core-boundary node moves further than the thickest column (catches positions written to the wrong node)
            double tmax = 0, mv = 0;
            for (auto& c : R.col) tmax = std::max(tmax, c.total() * c.pathFactor);
            for (size_t v = 0; v < C.s.x.size(); ++v) mv = std::max(mv, blm::norm(R.core[v] - C.s.x[v]));
            checkTrue(vn + ": core nodes move at most the thickest column", mv <= 1.5 * tmax + 1e-12);
            // the periodic-side columns stay in their plane
            double off = 0;
            for (auto& pr : C.pairs)
            {
                const int ca = R.colOf[size_t(pr[0])];
                if (ca >= 0) for (auto& p : R.col[size_t(ca)].pos) off = std::max(off, std::abs(p.z));
            }
            checkTrue(vn + ": columns on the periodic side stay in its plane", off < 1e-12);
        }
    }
    // (v33.9) Params::endNodes (point contacts, 'layerPinchPoint end'): the listed columns end (reason point-contact), their
    // neighbours ramp down; a node listed on one periodic side only ends its image too, so the sides stay images
    std::printf("=== (v33.9) endNodes: columns ended at point contacts, periodic images included\n");
    {
        Case C = build(16, 10, 5);
        bl::checkSurface(C.s, 1e-9);
        std::vector<char> isBL(C.s.x.size(), 0);
        for (size_t t = 0; t < C.s.tri.size(); ++t)
            if (C.s.triBL[t])
                for (int v : C.s.tri[t]) isBL[size_t(v)] = 1;
        int a = -1, b = -1, mid = -1; // a wall node of the 0 deg side (middle of the duct) and its image; an interior wall node
        for (auto& pr : C.pairs)
            if (isBL[size_t(pr[0])] && std::abs(C.s.x[size_t(pr[0])].x - 0.5 * LX) < 0.1 && std::abs(std::hypot(C.s.x[size_t(pr[0])].y, C.s.x[size_t(pr[0])].z) - R1) < 1e-9)
                a = pr[0], b = pr[1];
        for (size_t v = 0; v < C.s.x.size(); ++v)
        {
            const V3& x = C.s.x[v];
            if (isBL[v] && std::abs(x.x - 0.5 * LX) < 0.1 && std::abs(std::hypot(x.y, x.z) - R0) < 1e-9 && std::atan2(x.z, x.y) > 0.3 * ANG &&
                std::atan2(x.z, x.y) < 0.7 * ANG)
                mid = int(v);
        }
        checkTrue("endNodes: test nodes found", a >= 0 && b >= 0 && mid >= 0);
        bl::Params P;
        P.N = 5, P.growth = 1.2, P.mode = bl::Mode::Transition, P.value = 0.15;
        P.perMaps = {rot45()};
        P.perPairs = C.pairs;
        P.endNodes = {std::min(a, mid), std::max(a, mid)}; // side A node only: its image must end as well
        for (int nt : {1, 3})
        {
            P.threads = nt;
            bl::Generator g(C.s, P, project);
            const bl::Result R = g.run();
            const std::string tn = " (" + std::to_string(nt) + " threads)";
            checkTrue("endNodes: the stage succeeds" + tn, R.ok, R.error);
            if (!R.ok) continue;
            const auto &A = R.col[size_t(R.colOf[size_t(a)])], &B = R.col[size_t(R.colOf[size_t(b)])], &Mc = R.col[size_t(R.colOf[size_t(mid)])];
            checkTrue("endNodes: listed columns have no layers, reason point-contact" + tn,
                      A.n == 0 && Mc.n == 0 && (A.reasons & bl::R_PointContact) && (Mc.reasons & bl::R_PointContact), bl::reasonText(Mc.reasons));
            checkTrue("endNodes: the periodic image of a listed node ends too" + tn, B.n == 0, bl::reasonText(B.reasons));
            double ec, en, eh;
            mismatch(C, R, rot45(), ec, en, eh);
            char bb[160];
            std::snprintf(bb, sizeof bb, "(columns %.2e, core %.2e, totals %.2e)", ec, en, eh);
            checkTrue("endNodes: paired columns and core nodes are still images" + tn, ec < 1e-12 && en < 1e-12 && eh < 1e-14, bb);
            long nRamp = 0, nNbr = 0; // wall neighbours of the ended interior column are thinner than requested
            for (size_t t = 0; t < C.s.tri.size(); ++t)
            {
                if (!C.s.triBL[t]) continue;
                const auto& q = C.s.tri[t];
                if (q[0] != mid && q[1] != mid && q[2] != mid) continue;
                for (int v : q)
                    if (v != mid)
                    {
                        const auto& c = R.col[size_t(R.colOf[size_t(v)])];
                        ++nNbr, nRamp += c.n > 0 && c.total() < c.totalReq() * (1 - 1e-9);
                    }
            }
            checkTrue("endNodes: the neighbours ramp down (thinner, not ended)" + tn, nNbr > 0 && nRamp == nNbr,
                      std::to_string(nRamp) + " of " + std::to_string(nNbr));
            bl::Surface core = C.s;
            core.x = R.core;
            checkTrue("endNodes: core boundary is a closed valid surface" + tn, bl::checkSurface(core, 1e-12).ok());
        }
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
