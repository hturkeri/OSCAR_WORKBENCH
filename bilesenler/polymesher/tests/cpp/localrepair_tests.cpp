// localrepair_tests.cpp - unit tests of pm_localrepair.hpp ([AUTO-BL] local quality-targeted point relocation).
// Plain main(), no framework.  Build and run from the repository root:
//   g++ -O1 -std=c++17 -I. tests/cpp/localrepair_tests.cpp -o localrepair_tests && ./localrepair_tests
// Every check prints: name | input | expected | actual | tolerance | PASS/FAIL.  Exit code 1 if any check fails.
#include "pm_localrepair.hpp"

#include <cmath>
#include <cstdio>
#include <string>
#include <unordered_map>
#include <vector>

using plr::V;
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-46s | %-44s | exp %-14.8g | act %-14.8g | tol %-7.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, bool ok)
{
    std::printf("%-46s | %-44s | exp %-14s | act %-14s | tol %-7s | %s\n", name.c_str(), input.c_str(), "true", ok ? "true" : "false", "exact", ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

// n x n x n unit hexahedra; faces as point lists (owner -> neighbour orientation), boundary faces outward
struct Mesh
{
    std::vector<V> pts;
    std::vector<std::vector<int>> faces;
    std::vector<int> owner, neigh;
    int nCells = 0, n = 0;
    int pid(int i, int j, int k) const { return (k * (n + 1) + j) * (n + 1) + i; }
    int cid(int i, int j, int k) const { return (k * n + j) * n + i; }
};
static Mesh hexGrid(int n)
{
    Mesh m;
    m.n = n, m.nCells = n * n * n;
    for (int k = 0; k <= n; ++k)
        for (int j = 0; j <= n; ++j)
            for (int i = 0; i <= n; ++i) m.pts.push_back(V{double(i), double(j), double(k)});
    // face normal to axis a at the low side of cell (i,j,k), oriented +a
    auto quad = [&](int a, int i, int j, int k) {
        std::vector<int> f;
        if (a == 0) f = {m.pid(i, j, k), m.pid(i, j + 1, k), m.pid(i, j + 1, k + 1), m.pid(i, j, k + 1)};
        if (a == 1) f = {m.pid(i, j, k), m.pid(i, j, k + 1), m.pid(i + 1, j, k + 1), m.pid(i + 1, j, k)};
        if (a == 2) f = {m.pid(i, j, k), m.pid(i + 1, j, k), m.pid(i + 1, j + 1, k), m.pid(i, j + 1, k)};
        return f;
    };
    std::vector<std::vector<int>> bf;
    std::vector<int> bo;
    for (int a = 0; a < 3; ++a)
        for (int k = 0; k < n + (a == 2); ++k)
            for (int j = 0; j < n + (a == 1); ++j)
                for (int i = 0; i < n + (a == 0); ++i)
                {
                    const int s = a == 0 ? i : a == 1 ? j : k;
                    std::vector<int> f = quad(a, i, j, k);
                    const int lo = s > 0 ? m.cid(i - (a == 0), j - (a == 1), k - (a == 2)) : -1, hi = s < n ? m.cid(i, j, k) : -1;
                    if (lo >= 0 && hi >= 0) m.faces.push_back(f), m.owner.push_back(lo), m.neigh.push_back(hi);
                    else if (hi >= 0) bf.push_back(std::vector<int>(f.rbegin(), f.rend())), bo.push_back(hi); // outward = -a
                    else bf.push_back(f), bo.push_back(lo);
                }
    for (size_t b = 0; b < bf.size(); ++b) m.faces.push_back(bf[b]), m.owner.push_back(bo[b]);
    return m;
}
static std::vector<char> boundaryFixed(const Mesh& m)
{
    std::vector<char> fx(m.pts.size(), 0);
    for (size_t f = m.neigh.size(); f < m.faces.size(); ++f)
        for (int v : m.faces[f]) fx[size_t(v)] = 1;
    return fx;
}
static double worstAngle(const Mesh& m)
{
    // via the repairer's own measure on all internal faces (no movable points: nothing moves)
    std::vector<char> fx(m.pts.size(), 1);
    std::vector<V> p = m.pts;
    std::vector<int> all;
    for (size_t f = 0; f < m.neigh.size(); ++f) all.push_back(int(f));
    plr::Params P;
    plr::Repairer<V, std::vector<std::vector<int>>> r(p, m.faces, m.owner, m.neigh, m.nCells, fx, {}, P);
    return r.run(all).worstAfter;
}

int main()
{
    // ---- face geometry
    {
        std::vector<V> p = {{0, 0, 0}, {2, 0, 0}, {2, 1, 0}, {0, 1, 0}};
        std::vector<int> f = {0, 1, 2, 3};
        V C, S;
        double flat = 0;
        plr::faceGeom(p, f, false, C, S, &flat);
        check("faceGeom: rectangle area", "2 x 1 in z = 0", 2.0, S.z, 1e-14);
        check("faceGeom: rectangle centre x", "2 x 1 in z = 0", 1.0, C.x, 1e-14);
        check("faceGeom: planar flatness", "2 x 1 in z = 0", 1.0, flat, 1e-14);
        p[2].z = 1; // warped
        plr::faceGeom(p, f, false, C, S, &flat);
        checkTrue("faceGeom: warped face flatness < 1", "corner lifted by 1", flat < 1.0);
    }
    // ---- a regular grid needs nothing: no move, no point changed
    {
        Mesh m = hexGrid(3);
        const std::vector<V> p0 = m.pts;
        std::vector<char> fx = boundaryFixed(m);
        plr::Params P;
        const plr::Report R = plr::repair(m.pts, m.faces, m.owner, m.neigh, m.nCells, fx, {}, {}, P);
        check("regular grid, no failing face: moves", "3x3x3 hexes", 0, double(R.movesKept), 0);
        bool same = true;
        for (size_t i = 0; i < p0.size(); ++i) same = same && p0[i].x == m.pts[i].x && p0[i].y == m.pts[i].y && p0[i].z == m.pts[i].z;
        checkTrue("regular grid: points bit-identical", "3x3x3 hexes", same);
        check("regular grid: worst non-orthogonality", "3x3x3 hexes", 0.0, worstAngle(m), 1e-6);
    }
    // ---- one interior point pushed far: faces beyond 30 deg, repaired locally
    Mesh m = hexGrid(4);
    const int pc = m.pid(2, 2, 2);
    m.pts[size_t(pc)] = V{2.8, 2.75, 2.7};
    const double w0 = worstAngle(m);
    checkTrue("distorted grid: worst angle above 30 deg", "point (2,2,2) -> (2.8,2.75,2.7)", w0 > 30);
    plr::Params P;
    P.maxNonOrtho = 30, P.margin = 2;
    std::vector<int> bad;
    {
        std::vector<char> fx1(m.pts.size(), 1);
        std::vector<V> pp = m.pts;
        std::vector<int> all;
        for (size_t f = 0; f < m.neigh.size(); ++f) all.push_back(int(f));
        plr::Repairer<V, std::vector<std::vector<int>>> probe(pp, m.faces, m.owner, m.neigh, m.nCells, fx1, {}, P);
        probe.run(all);
        for (int f : all)
            if (probe.probe(f).angle > 30) bad.push_back(f);
    }
    checkTrue("distorted grid: failing faces found", std::to_string(bad.size()) + " faces > 30 deg", !bad.empty());
    std::vector<char> fx = boundaryFixed(m);
    {
        Mesh a = m, b = m;
        const plr::Report Ra = plr::repair(a.pts, a.faces, a.owner, a.neigh, a.nCells, fx, {}, bad, P);
        const plr::Report Rb = plr::repair(b.pts, b.faces, b.owner, b.neigh, b.nCells, fx, {}, bad, P);
        check("repair: faces beyond the limit after", "maxNonOrtho 30, margin 2", 0, Ra.facesAfter, 0);
        check("repair: invalid faces after", "maxNonOrtho 30", 0, Ra.invAfter, 0);
        checkTrue("repair: worst angle below the limit", std::to_string(Ra.worstAfter) + " deg", Ra.worstAfter <= 30);
        bool fixedSame = true, det = true;
        for (size_t i = 0; i < m.pts.size(); ++i)
        {
            if (fx[i]) fixedSame = fixedSame && a.pts[i].x == m.pts[i].x && a.pts[i].y == m.pts[i].y && a.pts[i].z == m.pts[i].z;
            det = det && a.pts[i].x == b.pts[i].x && a.pts[i].y == b.pts[i].y && a.pts[i].z == b.pts[i].z;
        }
        checkTrue("repair: fixed (boundary) points unchanged", "bitwise", fixedSame);
        checkTrue("repair: deterministic (two runs equal)", "bitwise", det);
        check("repair: same report twice", "moves kept", double(Ra.movesKept), double(Rb.movesKept), 0);
        // points far from the region stay (6 x 6 x 6 grid, the same distortion, region without extra rings)
        {
            Mesh g = hexGrid(6);
            g.pts[size_t(g.pid(2, 2, 2))] = V{2.8, 2.75, 2.7};
            std::vector<int> badg;
            for (size_t f = 0; f < g.neigh.size(); ++f)
                for (int v : g.faces[f])
                    if (v == g.pid(2, 2, 2)) badg.push_back(int(f));
            plr::Params P0 = P;
            P0.rings = 0;
            const std::vector<V> before = g.pts;
            plr::repair(g.pts, g.faces, g.owner, g.neigh, g.nCells, boundaryFixed(g), {}, badg, P0);
            const int far = g.pid(5, 5, 5);
            checkTrue("repair: point outside the region unchanged", "6^3 grid, point (5,5,5), 0 rings",
                      g.pts[size_t(far)].x == before[size_t(far)].x && g.pts[size_t(far)].y == before[size_t(far)].y &&
                          g.pts[size_t(far)].z == before[size_t(far)].z);
        }
        check("repair: worst angle of the whole mesh", "after", 0.0, std::max(0.0, worstAngle(a) - 30), 1e-9);
    }
    // ---- layer-order constraint: the point may not go below 0.1 along u relative to its lower neighbour
    {
        Mesh a = m;
        plr::OrderCon c;
        c.lo = m.pid(2, 2, 1), c.hi = pc, c.u = V{0, 0, 1};
        c.minDot = 1.65; // z(hi) - z(lo) must stay >= 1.65 (start 1.7)
        const plr::Report R = plr::repair(a.pts, a.faces, a.owner, a.neigh, a.nCells, fx, {c}, bad, P);
        checkTrue("order constraint kept", "dz >= 1.65", a.pts[size_t(pc)].z - a.pts[size_t(c.lo)].z >= 1.65);
        checkTrue("order constraint: still improves", std::to_string(R.worstBefore) + " -> " + std::to_string(R.worstAfter), R.worstAfter < R.worstBefore);
        // displacement bound: |p - x0| <= rMax
        Mesh b = m;
        plr::OrderCon d;
        d.lo = m.pid(2, 2, 1), d.hi = pc, d.u = V{0, 0, 1}, d.minDot = -1e9, d.x0 = m.pts[size_t(pc)], d.rMax = 0.2;
        plr::repair(b.pts, b.faces, b.owner, b.neigh, b.nCells, fx, {d}, bad, P);
        check("displacement bound kept", "rMax 0.2", 0.0, std::max(0.0, plr::mag(b.pts[size_t(pc)] - m.pts[size_t(pc)]) - 0.2), 1e-12);
    }
    // ---- sliding boundary point stays in its plane
    {
        Mesh a = hexGrid(3);
        const int pb = a.pid(1, 1, 0); // on the bottom plane z = 0
        a.pts[size_t(pb)] = V{1.7, 1.6, 0};
        std::vector<int> bad2;
        {
            std::vector<char> fx1(a.pts.size(), 1);
            std::vector<V> pp = a.pts;
            std::vector<int> all;
            for (size_t f = 0; f < a.neigh.size(); ++f) all.push_back(int(f));
            plr::Params Q;
            Q.maxNonOrtho = 20;
            plr::Repairer<V, std::vector<std::vector<int>>> probe(pp, a.faces, a.owner, a.neigh, a.nCells, fx1, {}, Q);
            probe.run(all);
            for (int f : all)
                if (probe.probe(f).angle > 20) bad2.push_back(f);
        }
        std::vector<char> fxs = boundaryFixed(a);
        fxs[size_t(pb)] = 2;
        std::unordered_map<int, V> slide;
        slide[pb] = V{0, 0, 1};
        plr::Params Q;
        Q.maxNonOrtho = 20;
        const plr::Report R = plr::repair(a.pts, a.faces, a.owner, a.neigh, a.nCells, fxs, {}, bad2, Q, &slide);
        check("sliding point stays in its plane", "z = 0", 0.0, a.pts[size_t(pb)].z, 0.0);
        checkTrue("sliding point moved towards (1,1)", "from (1.7,1.6)", std::abs(a.pts[size_t(pb)].x - 1) < 0.7 && std::abs(a.pts[size_t(pb)].y - 1) < 0.6);
        checkTrue("sliding: improves the worst angle", std::to_string(R.worstBefore) + " -> " + std::to_string(R.worstAfter), R.worstAfter < R.worstBefore);
    }
    // ---- keep rule (plr::keepRepair): relative counts, decomposition tets / warp only veto a doubling
    {
        plr::CheckCounts a;
        a.invalid = 5, a.badCells = 20, a.faceTet = 900, a.warp = 1, a.nonOrthMax = 85, a.faces = 1800000;
        plr::CheckCounts b = a;
        b.invalid = 1, b.badCells = 25;
        checkTrue("keep: invalid faces 5 -> 1 kept", "badCells 20 -> 25", plr::keepRepair(a, b));
        b = a, b.invalid = 0, b.badCells = 0, b.faceTet = 1040, b.warp = 0, b.nonOrthMax = 69.9;
        checkTrue("keep: limits met, tets 900 -> 1040 kept", "tets are particle tracking only", plr::keepRepair(a, b));
        b.faceTet = 1900;
        checkTrue("keep: tets more than doubled rejected", "900 -> 1900", !plr::keepRepair(a, b));
        b = a, b.badCells = 0, b.invalid = 0, b.turned = 1;
        checkTrue("keep: a new turned-over layer step rejected", "turned 0 -> 1", !plr::keepRepair(a, b));
        a.turned = 3, b.turned = 3;
        checkTrue("keep: pre-existing turned steps do not veto", "turned 3 -> 3", plr::keepRepair(a, b));
        b = a, b.openMax = 1e-3;
        checkTrue("keep: open cells rejected", "openMax 0 -> 1e-3", !plr::keepRepair(a, b));
        b = a;
        checkTrue("keep: no change rejected", "identical counts", !plr::keepRepair(a, b));
        b.nonOrthMax = 80;
        checkTrue("keep: tie broken by the worst angle", "85 -> 80", plr::keepRepair(a, b));
        // hard angle cap: fewer faces above it win over the count of cells, more of them are refused, invalid faces come first
        a.overCap = 6, b = a, b.overCap = 0, b.badCells = 40;
        checkTrue("keep: cap 6 -> 0 kept", "badCells 20 -> 40", plr::keepRepair(a, b));
        b.overCap = 7, b.badCells = 1;
        checkTrue("keep: cap 6 -> 7 rejected", "badCells 20 -> 1", !plr::keepRepair(a, b));
        b.overCap = 0, b.invalid = 6;
        checkTrue("keep: cap met with a new invalid face rejected", "invalid 5 -> 6", !plr::keepRepair(a, b));
    }
    // ---- metric: probe() against an independent copy of the checker's formulas on a jittered grid (h1 review harness)
    {
        Mesh g = hexGrid(5);
        unsigned seed = 12345u;
        auto rnd = [&]() { seed = seed * 1103515245u + 12345u; return double((seed >> 8) & 0xffff) / 65535.0 - 0.5; };
        std::vector<char> fx = boundaryFixed(g);
        for (size_t v = 0; v < g.pts.size(); ++v)
            if (!fx[v]) g.pts[v].x += 0.5 * rnd(), g.pts[v].y += 0.5 * rnd(), g.pts[v].z += 0.5 * rnd();
        const int nF = int(g.faces.size()), nI = int(g.neigh.size());
        const size_t nFs = static_cast<size_t>(nF), nCs = static_cast<size_t>(g.nCells);
        std::vector<V> fC(nFs), fS(nFs), est(nCs), acc(nCs), cc(nCs);
        std::vector<double> vol(size_t(g.nCells), 0);
        std::vector<int> cnt(size_t(g.nCells), 0);
        for (int f = 0; f < nF; ++f) plr::faceGeom(g.pts, g.faces[size_t(f)], false, fC[size_t(f)], fS[size_t(f)]);
        for (int f = 0; f < nF; ++f)
            for (int sd = 0; sd < (f < nI ? 2 : 1); ++sd)
            {
                const int c = sd ? g.neigh[size_t(f)] : g.owner[size_t(f)];
                est[size_t(c)] = est[size_t(c)] + fC[size_t(f)], cnt[size_t(c)]++;
            }
        for (int c = 0; c < g.nCells; ++c) est[size_t(c)] = (1.0 / cnt[size_t(c)]) * est[size_t(c)];
        for (int f = 0; f < nF; ++f)
            for (int sd = 0; sd < (f < nI ? 2 : 1); ++sd)
            {
                const int c = sd ? g.neigh[size_t(f)] : g.owner[size_t(f)];
                const double pv = (sd ? -1.0 : 1.0) * plr::dot(fS[size_t(f)], fC[size_t(f)] - est[size_t(c)]) / 3.0;
                vol[size_t(c)] += pv, acc[size_t(c)] = acc[size_t(c)] + pv * (0.75 * fC[size_t(f)] + 0.25 * est[size_t(c)]);
            }
        for (int c = 0; c < g.nCells; ++c) cc[size_t(c)] = vol[size_t(c)] > 0 ? (1.0 / vol[size_t(c)]) * acc[size_t(c)] : est[size_t(c)];
        std::vector<char> all1(g.pts.size(), 1);
        std::vector<V> pp = g.pts;
        std::vector<int> allF;
        for (int f = 0; f < nI; ++f) allF.push_back(f);
        plr::Params P0;
        plr::Repairer<V, std::vector<std::vector<int>>> pr(pp, g.faces, g.owner, g.neigh, g.nCells, all1, {}, P0);
        pr.run(allF);
        double maxDiff = 0;
        for (int f = 0; f < nI; ++f)
        {
            const V d = cc[size_t(g.neigh[size_t(f)])] - cc[size_t(g.owner[size_t(f)])];
            const double a = std::acos(std::max(-1.0, std::min(1.0, plr::dot(d, fS[size_t(f)]) / (plr::mag(d) * plr::mag(fS[size_t(f)]))))) * 180.0 / M_PI;
            maxDiff = std::max(maxDiff, std::abs(a - pr.probe(f).angle));
        }
        check("metric = checker formulas (jittered 5^3 grid)", "largest angle difference [deg]", 0.0, maxDiff, 1e-9);
    }
    // ---- column moves (v34): a stack of thin layers on a planar wall, one column displaced sideways as a whole (the
    //      defect of the wall polygons under a layer stack).  The column comes back as a whole: every level keeps its
    //      height and stays above its wall point; without the mark 3 nothing changes.
    {
        Mesh g = hexGrid(6);
        const double hL = 0.02; // levels 0 .. 3: three layers of 0.02; above: unit cells
        for (V& q : g.pts) q.z = q.z <= 3 ? hL * q.z : 3 * hL + (q.z - 3);
        std::vector<char> fx = boundaryFixed(g);
        std::unordered_map<int, V> slide;
        std::vector<plr::OrderCon> cons;
        for (int j = 1; j < 6; ++j)
            for (int i = 1; i < 6; ++i)
            {
                fx[size_t(g.pid(i, j, 0))] = 3, slide[g.pid(i, j, 0)] = V{0, 0, 1};
                for (int k = 1; k <= 3; ++k)
                {
                    plr::OrderCon c;
                    c.lo = g.pid(i, j, k - 1), c.hi = g.pid(i, j, k), c.u = V{0, 0, hL}, c.minDot = 0.1 * hL * hL;
                    c.x0 = g.pts[size_t(c.hi)], c.rMax = 3 * hL;
                    cons.push_back(c);
                }
            }
        for (int k = 0; k <= 3; ++k) g.pts[size_t(g.pid(3, 3, k))].x += 0.6;
        plr::Params Pc;
        Pc.maxNonOrtho = 20, Pc.margin = 2, Pc.maxPasses = 20;
        std::vector<int> badC;
        {
            std::vector<char> fx1(g.pts.size(), 1);
            std::vector<V> pp = g.pts;
            std::vector<int> all;
            for (size_t f = 0; f < g.neigh.size(); ++f) all.push_back(int(f));
            plr::Repairer<V, std::vector<std::vector<int>>> probe(pp, g.faces, g.owner, g.neigh, g.nCells, fx1, {}, Pc);
            probe.run(all);
            for (int f : all)
                if (probe.probe(f).angle > 20) badC.push_back(f);
        }
        checkTrue("column: displaced column gives failing faces", std::to_string(badC.size()) + " faces > 20 deg", badC.size() >= 4);
        Mesh a = g;
        const plr::Report Ra = plr::repair(a.pts, a.faces, a.owner, a.neigh, a.nCells, fx, cons, badC, Pc, &slide);
        check("column: failing faces after", "column moves on", 0, double(Ra.facesAfter + Ra.invAfter), 0);
        checkTrue("column: whole-column moves kept", std::to_string(Ra.columnMoves) + " column moves", Ra.columnMoves > 0);
        bool heights = true, plane = true;
        for (int j = 1; j < 6; ++j)
            for (int i = 1; i < 6; ++i)
            {
                plane = plane && a.pts[size_t(a.pid(i, j, 0))].z == 0.0;
                for (int k = 1; k <= 3; ++k) heights = heights && a.pts[size_t(a.pid(i, j, k))].z - a.pts[size_t(a.pid(i, j, k - 1))].z > 0.5 * hL;
            }
        checkTrue("column: wall points stay in the wall plane", "z == 0 (bitwise)", plane);
        checkTrue("column: every layer step keeps more than half its height", "25 columns x 3 steps", heights);
        const double back = g.pts[size_t(g.pid(3, 3, 0))].x - a.pts[size_t(a.pid(3, 3, 0))].x;
        checkTrue("column: the displaced wall point moved back", "x shift " + std::to_string(back), back > 0.05 && back <= 0.5 + 0.5 * hL + 1e-12);
        // a tight bound holds
        Mesh b = g;
        plr::Params Pb = Pc;
        Pb.colSlideMax = 0.1;
        plr::repair(b.pts, b.faces, b.owner, b.neigh, b.nCells, fx, cons, badC, Pb, &slide);
        double far = 0;
        for (int j = 1; j < 6; ++j)
            for (int i = 1; i < 6; ++i) far = std::max(far, plr::mag(b.pts[size_t(b.pid(i, j, 0))] - g.pts[size_t(g.pid(i, j, 0))]));
        // (point moves of a wall point: slideMax x its shortest edge = 0.5 x 0.02 on top of the column bound)
        checkTrue("column: colSlideMax 0.1 bounds the wall points", "largest wall slide " + std::to_string(far), far <= 0.1 * 1.0 + 0.5 * hL + 1e-12);
        // without the mark 3 (sliding points marked 2): no column move, the same points as with colSlideMax = 0
        std::vector<char> fx2 = fx;
        for (char& c : fx2)
            if (c == 3) c = 2;
        Mesh c2 = g, c0 = g;
        const plr::Report R2 = plr::repair(c2.pts, c2.faces, c2.owner, c2.neigh, c2.nCells, fx2, cons, badC, Pc, &slide);
        plr::Params P0 = Pc;
        P0.colSlideMax = 0;
        plr::repair(c0.pts, c0.faces, c0.owner, c0.neigh, c0.nCells, fx, cons, badC, P0, &slide);
        bool same = R2.columnMoves == 0;
        for (size_t i = 0; i < c2.pts.size(); ++i) same = same && c2.pts[i].x == c0.pts[i].x && c2.pts[i].y == c0.pts[i].y && c2.pts[i].z == c0.pts[i].z;
        checkTrue("column: no mark 3 = colSlideMax 0 (bitwise)", "sliding points marked 2", same);
        // the experimental gradient stage keeps the mesh valid and the constraints
        Mesh d = g;
        plr::Params Pg = Pc;
        Pg.gradIters = 30;
        const plr::Report Rg = plr::repair(d.pts, d.faces, d.owner, d.neigh, d.nCells, fx, cons, badC, Pg, &slide);
        bool consOk = Rg.invAfter == 0;
        for (const plr::OrderCon& oc : cons) consOk = consOk && plr::dot(d.pts[size_t(oc.hi)] - d.pts[size_t(oc.lo)], oc.u) >= oc.minDot;
        checkTrue("gradient stage: valid, layer order kept", "gradIters 30, then the pattern search", consOk && Rg.facesAfter <= Rg.facesBefore);
    }
    // ---- (v36) faces held by the periodic-cell rule: heldTouch / releaseHeld
    {
        // 3 x 3 x 3 grid; the patches x = 0 and x = 3 play a periodic pair: every point of the cells i = 0 and i = 2 is
        // fixed (the rule of the caller), and the cells i = 1 between them consist of such points only - the measured
        // case.  The interior point (1, 1, 1) pushed into the middle cell turns faces invalid; no point can move.
        Mesh g = hexGrid(3);
        std::vector<char> fx = boundaryFixed(g), held(g.pts.size(), 0);
        for (int k = 0; k <= 3; ++k)
            for (int j = 0; j <= 3; ++j)
                for (int i : {0, 1, 2, 3})
                    if (!fx[size_t(g.pid(i, j, k))]) fx[size_t(g.pid(i, j, k))] = 1, held[size_t(g.pid(i, j, k))] = 1;
        const int pv = g.pid(1, 1, 1);
        g.pts[size_t(pv)] = V{2.8, 1.2, 1.1};
        std::vector<int> all;
        for (int f = 0; f < int(g.neigh.size()); ++f) all.push_back(f);
        plr::Params P;
        P.maxPasses = 60;
        std::vector<plr::OrderCon> cons;
        Mesh a = g;
        plr::Repairer<V, std::vector<std::vector<int>>> ra(a.pts, a.faces, a.owner, a.neigh, a.nCells, fx, cons, P);
        const plr::Report Ra = ra.run(all);
        checkTrue("held: the invalid faces stay while the point is fixed", "invalid " + std::to_string(Ra.invBefore) + " -> " + std::to_string(Ra.invAfter),
                  Ra.invBefore > 0 && Ra.invAfter == Ra.invBefore && a.pts[size_t(pv)].x == 2.8);
        checkTrue("held: heldTouch finds the held point", std::to_string(Ra.left.size()) + " faces left",
                  plr::heldTouch(a.faces, a.owner, a.neigh, a.nCells, Ra.left, held));
        // a failing face whose cells have no held point is no trigger: the face between the cells (1,0,0) and (2,0,0)
        int fMid = -1;
        for (int f = 0; f < int(g.neigh.size()); ++f)
            if (g.owner[size_t(f)] == g.cid(1, 0, 0) && g.neigh[size_t(f)] == g.cid(2, 0, 0)) fMid = f;
        std::vector<char> heldFar(g.pts.size(), 0);
        for (int j = 0; j <= 3; ++j)
            for (int i = 0; i <= 3; ++i) heldFar[size_t(g.pid(i, j, 3))] = 1;
        checkTrue("held: no held point around the face, no trigger", "face " + std::to_string(fMid),
                  fMid >= 0 && !plr::heldTouch(g.faces, g.owner, g.neigh, g.nCells, std::vector<int>{fMid}, heldFar));
        std::vector<char> fr = fx;
        const long long nRel = plr::releaseHeld(fr, held);
        check("held: releaseHeld frees the interior points only", "the 8 interior points", 8, double(nRel), 0);
        bool bndKept = true;
        for (size_t v = 0; v < fr.size(); ++v) bndKept = bndKept && (held[v] || fr[v] == fx[v]);
        checkTrue("held: every other mark unchanged", "boundary points stay fixed", bndKept);
        plr::Repairer<V, std::vector<std::vector<int>>> rb(a.pts, a.faces, a.owner, a.neigh, a.nCells, fr, cons, P);
        const plr::Report Rb = rb.run(Ra.left);
        bool bndSame = true;
        for (size_t v = 0; v < a.pts.size(); ++v)
            if (!held[v] && fx[v]) bndSame = bndSame && a.pts[v].x == g.pts[v].x && a.pts[v].y == g.pts[v].y && a.pts[v].z == g.pts[v].z;
        checkTrue("held: released, the second search mends them", "invalid " + std::to_string(Rb.invBefore) + " -> " + std::to_string(Rb.invAfter),
                  Rb.invAfter == 0 && Rb.facesAfter == 0);
        checkTrue("held: boundary points not moved", "bitwise", bndSame);
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}
