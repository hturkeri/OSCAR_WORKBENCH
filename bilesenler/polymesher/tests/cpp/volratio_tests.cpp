// volratio_tests.cpp - unit tests of pm_volratio.hpp (real cell volume V, neighbour volume transition SC, gates,
// local improvement with rollback).  Plain main(), no framework.  Build and run from the repository root:
//   g++ -O1 -std=c++17 -I. tests/cpp/volratio_tests.cpp -o volratio_tests && ./volratio_tests
// Every check prints: name | input | expected | actual | tolerance | PASS/FAIL.  Exit code 1 if any check fails.
#include "pm_volratio.hpp"

#include <cstdio>
#include <cstdint>
#include <cstring>
#include <string>

struct P
{
    double x = 0, y = 0, z = 0;
};
static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, double expected, double actual, double tol)
{
    const bool ok = std::isfinite(actual) && std::abs(actual - expected) <= tol;
    std::printf("%-50s | %-52s | exp %-22.15g | act %-22.15g | tol %-8.1e | %s\n", name.c_str(), input.c_str(), expected, actual, tol, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void checkTrue(const std::string& name, const std::string& input, const std::string& expected, bool ok)
{
    std::printf("%-50s | %-52s | exp %-22s | act %-22s | tol %-8s | %s\n", name.c_str(), input.c_str(), expected.c_str(), ok ? expected.c_str() : "(different)",
                "exact", ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

struct Mesh
{
    std::vector<P> pts;
    std::vector<std::vector<int>> faces; // internal first
    std::vector<int> owner, neigh;
    int nCells = 0;
    std::vector<double> vol() const { return pmv::cellVolumes(pts, faces, owner, neigh, nCells); }
};
// structured hexahedral grid with the given plane positions; cell (i, j, k) = i + nx (j + ny k)
static Mesh grid(const std::vector<double>& X, const std::vector<double>& Y, const std::vector<double>& Z)
{
    Mesh m;
    const int nx = int(X.size()) - 1, ny = int(Y.size()) - 1, nz = int(Z.size()) - 1;
    auto pid = [&](int i, int j, int k) { return i + (nx + 1) * (j + (ny + 1) * k); };
    auto cid = [&](int i, int j, int k) { return i + nx * (j + ny * k); };
    for (int k = 0; k <= nz; ++k)
        for (int j = 0; j <= ny; ++j)
            for (int i = 0; i <= nx; ++i) m.pts.push_back({X[i], Y[j], Z[k]});
    m.nCells = nx * ny * nz;
    struct F { std::vector<int> v; int o, n; };
    std::vector<F> in, bnd;
    auto add = [&](std::vector<int> v, int o, int n) { // v oriented out of o
        if (n < 0) bnd.push_back({v, o, -1});
        else if (o < n) in.push_back({v, o, n});
        else in.push_back({std::vector<int>(v.rbegin(), v.rend()), n, o});
    };
    for (int k = 0; k < nz; ++k)
        for (int j = 0; j < ny; ++j)
            for (int i = 0; i < nx; ++i)
            {
                const int c = cid(i, j, k);
                // +x face of the cell (normal +x), and the -x boundary face
                add({pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i + 1, j + 1, k + 1), pid(i + 1, j, k + 1)}, c, i + 1 < nx ? cid(i + 1, j, k) : -1);
                if (i == 0) add({pid(0, j, k), pid(0, j, k + 1), pid(0, j + 1, k + 1), pid(0, j + 1, k)}, c, -1);
                add({pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i + 1, j + 1, k + 1), pid(i + 1, j + 1, k)}, c, j + 1 < ny ? cid(i, j + 1, k) : -1);
                if (j == 0) add({pid(i, 0, k), pid(i + 1, 0, k), pid(i + 1, 0, k + 1), pid(i, 0, k + 1)}, c, -1);
                add({pid(i, j, k + 1), pid(i + 1, j, k + 1), pid(i + 1, j + 1, k + 1), pid(i, j + 1, k + 1)}, c, k + 1 < nz ? cid(i, j, k + 1) : -1);
                if (k == 0) add({pid(i, j, 0), pid(i, j + 1, 0), pid(i + 1, j + 1, 0), pid(i + 1, j, 0)}, c, -1);
            }
    for (auto& f : in) m.faces.push_back(f.v), m.owner.push_back(f.o), m.neigh.push_back(f.n);
    for (auto& f : bnd) m.faces.push_back(f.v), m.owner.push_back(f.o);
    return m;
}
// two cells given as closed point loops sharing one face: generic helper for tets / prisms / pyramids
static double tetVolume(P a, P b, P c, P d)
{
    const double ux = b.x - a.x, uy = b.y - a.y, uz = b.z - a.z, vx = c.x - a.x, vy = c.y - a.y, vz = c.z - a.z, wx = d.x - a.x, wy = d.y - a.y, wz = d.z - a.z;
    return (ux * (vy * wz - vz * wy) - uy * (vx * wz - vz * wx) + uz * (vx * wy - vy * wx)) / 6.0;
}
static Mesh regularTet(double h)
{
    Mesh m;
    m.pts = {{0, 0, 0}, {h, 0, 0}, {h / 2, h * std::sqrt(3.0) / 2, 0}, {h / 2, h * std::sqrt(3.0) / 6, h * std::sqrt(2.0 / 3.0)}};
    m.faces = {{0, 2, 1}, {0, 1, 3}, {1, 2, 3}, {2, 0, 3}}; // outward
    m.owner = {0, 0, 0, 0}, m.nCells = 1;
    return m;
}
static double surfaceArea(const Mesh& m, int cell)
{
    double a = 0;
    for (size_t f = 0; f < m.faces.size(); ++f)
    {
        if (m.owner[f] != cell && !(f < m.neigh.size() && m.neigh[f] == cell)) continue;
        P C, S;
        pmv::faceCentreArea(m.pts, m.faces[f], C, S);
        a += std::sqrt(S.x * S.x + S.y * S.y + S.z * S.z);
    }
    return a;
}

// The local improvement as it was before wave 6 (full scans of all faces / cells in every sweep): the reference of
// the equivalence test below (the incremental form must give the same points and counts bit for bit).
template <class P, class Accept, class FL>
inline pmv::ImproveResult legacyImprove(std::vector<P>& pts, const FL& faces, const std::vector<int>& owner,
                                             const std::vector<int>& neigh, int nCells, const std::vector<char>& isBl, const std::vector<char>& movableIn,
                                             const pmv::ImproveOptions& opt, Accept&& accept, const pmv::VolTopo* topo = nullptr,
                                             const std::vector<double>* vol0 = nullptr)
{
    pmv::ImproveResult res;
    const int nI = int(neigh.size()), nP = int(pts.size()), nF = int(faces.size());
    std::vector<double> vol = vol0 ? *vol0 : pmv::cellVolumes(pts, faces, owner, neigh, nCells);
    if (vol0 && opt.verify)
    {
        const std::vector<double> full = pmv::cellVolumes(pts, faces, owner, neigh, nCells);
        if (full.size() != vol.size() || (!full.empty() && std::memcmp(full.data(), vol.data(), full.size() * sizeof(double)) != 0))
            throw std::runtime_error("PM_VERIFY: the given start volumes of the volume transition differ from pmv::cellVolumes()");
    }
    const int nTh = std::max(1, std::min(opt.threads, nI / 20000 + 1));
    pmv::detail::CoreState cur = pmv::detail::coreState(vol, owner, neigh, isBl, opt.eps, opt.tau, nTh);
    res.facesAboveBefore = res.facesAboveAfter = cur.above, res.excessBefore = res.excessAfter = cur.excess;
    res.scMaxBefore = res.scMaxAfter = cur.scMax, res.vTotBefore = res.vTotAfter = cur.vTot;
    res.candidatesBefore = long(pmv::smallSideCandidates(vol, owner, neigh, isBl, opt.eps, opt.tau).size());
    res.candidatesAfter = res.candidatesBefore;
    // topology lists (the caller's, or built here once)
    std::vector<int> cfS, cfL, pfL;
    std::vector<int64_t> pfS; // VolTopo::pfStart is 64-bit (v33.3)
    pmv::VolTopo T;
    if (topo) T = *topo;
    else
    {
        cfS.assign(std::size_t(nCells) + 1, 0), pfS.assign(std::size_t(nP) + 1, 0);
        for (int f = 0; f < nF; ++f)
        {
            cfS[owner[f] + 1]++;
            if (f < nI) cfS[neigh[f] + 1]++;
            for (int v : faces[f]) pfS[v + 1]++;
        }
        for (int c = 0; c < nCells; ++c) cfS[c + 1] += cfS[c];
        for (int v = 0; v < nP; ++v) pfS[v + 1] += pfS[v];
        cfL.resize(cfS[nCells]), pfL.resize(std::size_t(pfS[nP]));
        std::vector<int> fc(cfS.begin(), cfS.end() - 1);
        std::vector<int64_t> fp(pfS.begin(), pfS.end() - 1);
        for (int f = 0; f < nF; ++f)
        {
            cfL[fc[owner[f]]++] = f;
            if (f < nI) cfL[fc[neigh[f]]++] = f;
            for (int v : faces[f]) pfL[fp[v]++] = f;
        }
        T.cfStart = cfS.data(), T.cfList = cfL.data(), T.pfStart = pfS.data(), T.pfList = pfL.data();
    }
    std::vector<char> touched(nCells, 0);
    std::vector<char> movable = movableIn;
    int nLocal = 0;
    double step = opt.step;
    // working data of a sweep, allocated once (only the entries a sweep touches are reset)
    std::vector<double> dx(nP, 0), dy(nP, 0), dz(nP, 0), lim(nP, 1e300);
    std::vector<int> cnt(nP, 0), dPts;               // dPts: the points with cnt > 0
    std::vector<char> isCand(nCells, 0), canMove(nCells, 0), cMark(nCells, 0);
    std::vector<int> chCells;                         // cells whose volume the sweep changed
    std::vector<int> offFaces;                        // offending faces of a sweep (ascending)
    std::vector<double> chOld;                        // their volumes before the sweep
    std::vector<P> keepPos, wC, wS;                   // positions of the moved points before the sweep; face scratch
    for (int sweep = 0; sweep < opt.sweeps && step >= opt.minStep; ++sweep)
    {
        std::vector<double> target;
        const std::vector<int> cand = pmv::smallSideCandidates(vol, owner, neigh, isBl, opt.eps, opt.tau, &target, T.cfStart, T.cfList, nTh);
        if (cand.empty()) break;
        for (int c : cand) isCand[c] = 1;
        // every offending same-region face moves from the small candidate cell into its big neighbour: the volume to
        // transfer for R = t (t = aim x tau) is dV = (V_j - t V_i) / (1 + t); the face is shifted along its normal by step dV / A
        // the offending faces in ascending order (read-only test, nTh parallel blocks), then handled serially in that order
        offFaces.clear();
        {
            std::vector<std::vector<int>> part(nTh);
#pragma omp parallel for num_threads(nTh) schedule(static, 1)
            for (int t = 0; t < nTh; ++t)
                for (long f = long(int64_t(nI) * t / nTh), e = long(int64_t(nI) * (t + 1) / nTh); f < e; ++f)
                {
                    const int o = owner[f], n = neigh[f];
                    if (!isBl.empty() && (isBl[o] || isBl[n])) continue;
                    if ((isCand[o] && pmv::innerGate(vol[o], vol[n], opt.tau)) || (isCand[n] && pmv::innerGate(vol[n], vol[o], opt.tau))) part[t].push_back(int(f));
                }
            for (auto& v : part) offFaces.insert(offFaces.end(), v.begin(), v.end());
        }
        for (int f : offFaces)
        {
            const int o = owner[f], n = neigh[f];
            const bool oSmall = isCand[o] && pmv::innerGate(vol[o], vol[n], opt.tau), nSmall = isCand[n] && pmv::innerGate(vol[n], vol[o], opt.tau);
            const int i = oSmall ? o : n, j = oSmall ? n : o;
            P C, S;
            pmv::faceCentreArea(pts, faces[f], C, S);
            const double A = std::sqrt(S.x * S.x + S.y * S.y + S.z * S.z);
            if (!(A > 0)) continue;
            const double sgn = oSmall ? 1.0 : -1.0; // S points from the owner to the neighbour
            const double ta = std::max(1.0, opt.aim * opt.tau);
            const double dV = (vol[j] - ta * vol[i]) / (1.0 + ta);
            const double len = std::sqrt(A), d = std::min(step * dV / A, opt.maxMove * len);
            for (int v : faces[f])
                if (movable[v])
                {
                    if (!cnt[v]) dPts.push_back(v);
                    dx[v] += sgn * d * S.x / A, dy[v] += sgn * d * S.y / A, dz[v] += sgn * d * S.z / A, cnt[v]++;
                    lim[v] = std::min(lim[v], opt.maxMove * len), canMove[i] = 1;
                }
        }
        long noMove = 0;
        for (int c : cand) noMove += !canMove[c];
        // ascending point order (as the scan over all points before): only the order of keepPos depends on it
        std::sort(dPts.begin(), dPts.end());
        for (int v : dPts)
        {
            const double m = std::sqrt(dx[v] * dx[v] + dy[v] * dy[v] + dz[v] * dz[v]) / cnt[v];
            const double sc = m > lim[v] ? lim[v] / m : 1.0; // bounded displacement
            dx[v] *= sc, dy[v] *= sc, dz[v] *= sc;
        }
        if (sweep == 0) res.candidatesNoMovablePoint = noMove;
        keepPos.resize(dPts.size());
        const long moved = long(dPts.size());
        for (std::size_t k = 0; k < dPts.size(); ++k)
        {
            const int v = dPts[k];
            keepPos[k] = pts[v];
            pts[v].x += dx[v] / cnt[v], pts[v].y += dy[v] / cnt[v], pts[v].z += dz[v] / cnt[v];
        }
        // the sweep's working entries back to their initial values
        for (int c : cand) isCand[c] = 0, canMove[c] = 0;
        for (int v : dPts) dx[v] = dy[v] = dz[v] = 0, lim[v] = 1e300, cnt[v] = 0;
        std::string why;
        std::vector<int> freeze;
        pmv::detail::CoreState nxt;
        chCells.clear(), chOld.clear();
        if (!moved) why = "no movable point";
        else
        {
            // new volumes of the cells of the faces of the moved points (no other cell has a face that changed)
            for (int v : dPts)
                for (int64_t i = T.pfStart[v]; i < T.pfStart[v + 1]; ++i)
                {
                    const int f = T.pfList[i];
                    for (int c : {owner[f], f < nI ? neigh[f] : -1})
                        if (c >= 0 && !cMark[c]) cMark[c] = 1, chCells.push_back(c);
                }
            for (int c : chCells) cMark[c] = 0, chOld.push_back(vol[c]);
            for (int c : chCells) vol[c] = pmv::detail::cellVolumeOf(c, pts, faces, owner, T.cfStart, T.cfList, wC, wS);
            if (opt.verify)
            {
                const std::vector<double> full = pmv::cellVolumes(pts, faces, owner, neigh, nCells);
                for (int c = 0; c < nCells; ++c)
                    if (std::memcmp(&full[c], &vol[c], sizeof(double)) != 0)
                        throw std::runtime_error("PM_VERIFY: incremental cell volumes of the volume transition differ from pmv::cellVolumes()");
            }
            nxt = pmv::detail::coreState(vol, owner, neigh, isBl, opt.eps, opt.tau, nTh);
            if (nxt.nonPositive > 0) why = "non-positive cell volume";
            else if (std::abs(nxt.vTot - cur.vTot) > 1e-9 * std::abs(cur.vTot)) why = "total volume not conserved";
            else if (!(nxt.above < cur.above || (nxt.above == cur.above && nxt.excess < cur.excess))) why = "volume transition not improved";
            else if (!accept(pts, freeze)) why = "quality check";
        }
        if (!why.empty())
        {
            // exact restore: the moved points and the volumes of their cells
            for (std::size_t k = 0; k < dPts.size(); ++k) pts[dPts[k]] = keepPos[k];
            for (std::size_t k = 0; k < chCells.size(); ++k) vol[chCells[k]] = chOld[k];
            dPts.clear();
            res.sweepsRolledBack++, res.lastReject = why;
            if (!moved) break;
            if (!freeze.empty() && ++nLocal <= 4 * opt.sweeps)
            {
                // local rollback: the points named by the quality gate are frozen and the sweep is repeated without them
                for (int v : freeze)
                    if (movable[v]) movable[v] = 0, res.pointsFrozen++;
                --sweep;
                continue;
            }
            step *= 0.5;
            continue;
        }
        dPts.clear();
        res.sweepsKept++, res.pointsMoved += moved;
        for (int c : cand) touched[c] = 1;
        cur = nxt;
    }
    res.facesAboveAfter = cur.above, res.excessAfter = cur.excess, res.scMaxAfter = cur.scMax, res.vTotAfter = cur.vTot;
    res.candidatesAfter = long(pmv::smallSideCandidates(vol, owner, neigh, isBl, opt.eps, opt.tau, nullptr, T.cfStart, T.cfList, nTh).size());
    for (int c = 0; c < nCells; ++c)
        if (touched[c]) res.cells.push_back(c);
    res.volAfter.swap(vol);
    return res;
}


int main()
{
    // ---- parallel-block forms of the sweep scans (opt.threads): the same lists / sums bit for bit as the serial loops
    {
        // a 3D grid with strongly varying volumes and a few prism-marked cells
        std::vector<double> X{0}, Y{0}, Z{0};
        unsigned s = 12345u;
        auto rnd = [&]() { s = s * 1103515245u + 12345u; return double((s >> 8) & 0xffff) / 65536.0; };
        for (int i = 0; i < 14; ++i) X.push_back(X.back() + 0.02 + 3 * rnd() * rnd() * rnd());
        for (int i = 0; i < 11; ++i) Y.push_back(Y.back() + 0.02 + 3 * rnd() * rnd() * rnd());
        for (int i = 0; i < 9; ++i) Z.push_back(Z.back() + 0.02 + 3 * rnd() * rnd() * rnd());
        Mesh m = grid(X, Y, Z);
        const std::vector<double> v = m.vol();
        std::vector<char> bl(m.nCells, 0);
        for (int c = 0; c < m.nCells; c += 17) bl[c] = 1;
        // cell -> faces, ascending
        std::vector<int> cfS(m.nCells + 1, 0), cfL;
        for (size_t f = 0; f < m.faces.size(); ++f)
        {
            cfS[m.owner[f] + 1]++;
            if (f < m.neigh.size()) cfS[m.neigh[f] + 1]++;
        }
        for (int c = 0; c < m.nCells; ++c) cfS[c + 1] += cfS[c];
        cfL.resize(cfS[m.nCells]);
        std::vector<int> fill(cfS.begin(), cfS.end() - 1);
        for (size_t f = 0; f < m.faces.size(); ++f)
        {
            cfL[fill[m.owner[f]]++] = int(f);
            if (f < m.neigh.size()) cfL[fill[m.neigh[f]]++] = int(f);
        }
        for (const std::vector<char>& isBl : {std::vector<char>{}, bl})
            for (double tau : {2.0, 5.0, 20.0})
                for (int nT : {2, 3, 7})
                {
                    std::vector<double> t0, t1;
                    const auto a = pmv::smallSideCandidates(v, m.owner, m.neigh, isBl, 1e-30, tau, &t0);
                    const auto b = pmv::smallSideCandidates(v, m.owner, m.neigh, isBl, 1e-30, tau, &t1, cfS.data(), cfL.data(), nT);
                    const bool same = a == b && t0.size() == t1.size() && (t0.empty() || std::memcmp(t0.data(), t1.data(), t0.size() * sizeof(double)) == 0);
                    checkTrue("smallSideCandidates blocks == serial", "grid 14x11x9 tau " + std::to_string(tau) + " nT " + std::to_string(nT) +
                              (isBl.empty() ? "" : " bl"), "same (" + std::to_string(a.size()) + ")", same);
                    const auto c0 = pmv::detail::coreState(v, m.owner, m.neigh, isBl, 1e-30, tau);
                    const auto c1 = pmv::detail::coreState(v, m.owner, m.neigh, isBl, 1e-30, tau, nT);
                    const bool sc = c0.above == c1.above && c0.nonPositive == c1.nonPositive && std::memcmp(&c0.excess, &c1.excess, sizeof(double)) == 0 &&
                                    std::memcmp(&c0.scMax, &c1.scMax, sizeof(double)) == 0 && std::memcmp(&c0.vTot, &c1.vTot, sizeof(double)) == 0;
                    checkTrue("coreState blocks == serial", "grid tau " + std::to_string(tau) + " nT " + std::to_string(nT) + (isBl.empty() ? "" : " bl"),
                              "same bits (above " + std::to_string(c0.above) + ")", sc);
                }
    }

    const double eps = 1e-12;
    std::printf("=== A. pair ratio and guard\n");
    check("R(1, 1)", "V = 1, 1", 1.0, pmv::guardedRatio(1, 1, eps), 0);
    check("R(1, 1.728)", "V = 1, 1.728", 1.728, pmv::guardedRatio(1, 1.728, eps), 1e-15);
    check("R(1.728, 1) symmetry", "V = 1.728, 1", 1.728, pmv::guardedRatio(1.728, 1, eps), 1e-15);
    check("R(2, 10)", "V = 2, 10", 5.0, pmv::guardedRatio(2, 10, eps), 1e-15);
    check("guard: R(-1, 1), eps 1e-12", "negative volume clamped to eps (guard only)", 1e12, pmv::guardedRatio(-1, 1, eps), 1e-3);
    check("guard: R(0, 1), eps 1e-12", "zero volume clamped to eps (guard only)", 1e12, pmv::guardedRatio(0, 1, eps), 1e-3);
    check("guard: R(1, 0) symmetric", "V = 1, 0", 1e12, pmv::guardedRatio(1, 0, eps), 1e-3);
    check("guard: q < eps -> DBL_MAX", "V = 1e-30 (-> eps), 1e20; eps 1e-12", DBL_MAX, pmv::guardedRatio(1e-30, 1e20, eps), 0);
    check("guard depends on eps (not universal)", "R(0, 1) with eps = 1e-6", 1e6, pmv::guardedRatio(0, 1, 1e-6), 1e-6);
    {
        // the guard does not make a non-positive volume valid: it is counted separately
        const std::vector<double> v = {-1.0, 1.0};
        const pmv::Stats st = pmv::computeStats(v, {0}, {1}, {}, eps, 0);
        checkTrue("V <= 0 is counted as a failure", "V = (-1, 1), one shared face", "nNonPositive = 1", st.nNonPositive == 1);
        check("SC stays finite under the guard", "V = (-1, 1)", 1e12, st.cellAll.max, 1e-3);
    }

    std::printf("=== B. cell measure SC: several neighbours, boundary faces, no neighbour\n");
    {
        // chain of 4 cells with volumes 1, 2, 10, 9: faces (0,1) (1,2) (2,3); plus boundary faces (owner only)
        const std::vector<double> v = {1, 2, 10, 9};
        const std::vector<int> owner = {0, 1, 2, 0, 3, 1}, neigh = {1, 2, 3};
        const pmv::Stats st = pmv::computeStats(v, owner, neigh, {}, eps, 0);
        check("SC of cell 0", "neighbours: 1 (R 2)", 2.0, st.sc[0], 1e-15);
        check("SC of cell 1 = largest of its neighbours", "neighbours: 0 (R 2), 2 (R 5)", 5.0, st.sc[1], 1e-15);
        check("SC of cell 2", "neighbours: 1 (R 5), 3 (R 10/9)", 5.0, st.sc[2], 1e-15);
        check("SC of cell 3", "neighbour: 2 (R 10/9)", 10.0 / 9.0, st.sc[3], 1e-15);
        checkTrue("boundary faces are skipped", "3 boundary faces listed after the 3 shared faces", "3 shared faces compared", st.nShared == 3 && st.faceAll.n == 3);
        check("per-face R: maximum", "R = 2, 5, 10/9", 5.0, st.faceAll.max, 1e-15);
        check("per-face R: median (numpy-style)", "R = 10/9, 2, 5", 2.0, st.faceAll.p50, 1e-15);
        checkTrue("worst cell list: ties by lower id", "cells 1 and 2 both have SC 5", "cell 1 first", st.worst.size() >= 2 && st.worst[0].cell == 1 && st.worst[1].cell == 2);
    }
    {
        const pmv::Stats st = pmv::computeStats({1.0}, {0, 0, 0, 0}, {}, {}, eps, 3.0); // one cell, boundary faces only
        check("boundary-only cell: SC = 0 (compatibility)", "one cell, 4 boundary faces", 0.0, st.sc[0], 0);
        checkTrue("... and flagged as 'no neighbour'", "one cell, 4 boundary faces", "nNoNeighbour = 1", st.nNoNeighbour == 1);
        checkTrue("... never counted as a perfect transition", "distribution of SC", "0 cells in the distribution", st.cellAll.n == 0);
    }
    {
        // BL / core split: cells 0, 1 prisms, 2, 3 core
        const std::vector<double> v = {1, 1.2, 3, 12};
        const pmv::Stats st = pmv::computeStats(v, {0, 1, 2}, {1, 2, 3}, {1, 1, 0, 0}, eps, 3.0);
        check("BL-BL face ratio", "prisms 1 and 1.2", 1.2, st.face[pmv::BlBl].max, 1e-15);
        check("BL-core face ratio", "1.2 and 3", 2.5, st.face[pmv::BlCore].max, 1e-15);
        check("core-core face ratio", "3 and 12", 4.0, st.face[pmv::CoreCore].max, 1e-15);
        checkTrue("faces above tau by pair kind", "tau = 3", "core-core 1, BL-core 0, BL-BL 0",
                  st.face[pmv::CoreCore].above == 1 && st.face[pmv::BlCore].above == 0 && st.face[pmv::BlBl].above == 0);
        check("core cell SC over core neighbours only", "cell 2: BL neighbour R 2.5, core neighbour R 4", 4.0, st.cellSameCore.max, 1e-15);
    }

    std::printf("=== C. gates: outer SC >= tau, inner V_i < V_j and V_j / V_i > tau\n");
    {
        const double tau = 3.0;
        checkTrue("outer gate at exactly tau", "SC = 3, tau = 3", "passes (>=)", pmv::outerGate(3.0, tau));
        checkTrue("inner gate at exactly tau", "V = 1, 3, tau = 3", "does not pass (strict >)", !pmv::innerGate(1.0, 3.0, tau));
        checkTrue("inner gate just above tau", "V = 1, 3.0000001", "passes", pmv::innerGate(1.0, 3.0000001, tau));
        checkTrue("outer gate just below tau", "SC = 2.9999999", "does not pass", !pmv::outerGate(2.9999999, tau));
        checkTrue("inner gate only for the SMALL cell", "V_i = 3.5, V_j = 1", "does not pass", !pmv::innerGate(3.5, 1.0, tau));
        checkTrue("gates off when tau = 0", "tau = 0", "nothing passes", !pmv::outerGate(100, 0) && !pmv::innerGate(1, 100, 0));
        const std::vector<int> ow = {0, 1}, ne = {1, 2};
        auto cand = pmv::smallSideCandidates({1, 3, 9.0000001}, ow, ne, {}, eps, tau);
        checkTrue("candidates: ratio exactly tau vs just above", "V = 1, 3, 9.0000001; tau 3", "only cell 1 (small side of 3 : 9.0000001)", cand.size() == 1 && cand[0] == 1);
        cand = pmv::smallSideCandidates({1, 3, 9}, ow, ne, {}, eps, tau);
        checkTrue("candidates: both ratios exactly tau", "V = 1, 3, 9; tau 3", "none (outer gate passes, inner gate does not)", cand.empty());
        cand = pmv::smallSideCandidates({1, 30, 9}, ow, ne, {1, 0, 0}, eps, tau);
        checkTrue("candidates: prism cells excluded", "cell 0 is a prism (V 1) next to core 30, 9", "cell 2 only (9 vs 30), never the prism", cand.size() == 1 && cand[0] == 2);
        // mm vs m: the same decisions when eps is scaled with the volume unit
        const double s3 = 1e-9;
        auto cmm = pmv::smallSideCandidates({0.5, 2, 7, 6}, {0, 1, 2}, {1, 2, 3}, {}, eps, tau);
        auto cm = pmv::smallSideCandidates({0.5 * s3, 2 * s3, 7 * s3, 6 * s3}, {0, 1, 2}, {1, 2, 3}, {}, eps * s3, tau);
        checkTrue("mm vs m: same candidates", "volumes x 1e-9, eps x 1e-9", "identical lists", cmm == cm && !cmm.empty());
    }

    std::printf("=== D. geometry: regular tets, prisms, scaling, equal volumes of different shape\n");
    {
        const Mesh a = regularTet(1.0), b = regularTet(1.2);
        const double va = a.vol()[0], vb = b.vol()[0];
        check("regular tet volume V = h^3 / (6 sqrt 2)", "h = 1", 1.0 / (6 * std::sqrt(2.0)), va, 1e-15);
        check("... same as the triple product", "h = 1.2", tetVolume(b.pts[0], b.pts[1], b.pts[2], b.pts[3]), vb, 1e-15);
        check("regular tets h = 1 vs 1.2: volume ratio", "length ratio 1.2 (same shape)", 1.728, pmv::guardedRatio(va, vb, eps), 1e-12);
        check("h_eq = (6 sqrt 2 V)^(1/3)", "V of the h = 1.2 tet", 1.2, pmv::hEquivalent(vb), 1e-14);
        check("SC^(1/3): equivalent length ratio (not an edge ratio)", "SC = 1.728", 1.2, pmv::lengthRatioEquivalent(1.728), 1e-14);
    }
    {
        // fixed-base prisms (hexahedral columns): thickness t and 1.2 t on the same 2 x 3 base
        const double t = 0.37;
        const Mesh m = grid({0, 2}, {0, 3}, {0, t, t + 1.2 * t});
        const std::vector<double> v = m.vol();
        const pmv::Stats st = pmv::computeStats(v, m.owner, m.neigh, {1, 1}, eps, 0);
        check("fixed-base prisms t vs 1.2 t: volume ratio = r", "base 2 x 3, t = 0.37", 1.2, st.face[pmv::BlBl].max, 1e-13);
        checkTrue("... not r^3", "r^3 = 1.728", "differs from 1.728", std::abs(st.face[pmv::BlBl].max - 1.728) > 0.5);
        // base area changes: ratio = thickness ratio x base-area ratio
        check("prisms with different bases: r x area ratio", "t, base 6  vs  1.2 t, base 9", 1.2 * 9.0 / 6.0, pmv::guardedRatio(6 * t, 9 * 1.2 * t, eps), 1e-13);
    }
    {
        // equal volumes, different shapes: unit cube next to a 1 x 0.25 x 4 box is not face-conformal, so compare two
        // separate single cells: cube 1^3 and box 4 x 0.5 x 0.5 (V = 1)
        const Mesh a = grid({0, 1}, {0, 1}, {0, 1}), b = grid({0, 4}, {0, 0.5}, {0, 0.5});
        const double va = a.vol()[0], vb = b.vol()[0];
        check("equal volumes, different shapes: SC", "cube 1^3 vs box 4 x 0.5 x 0.5", 1.0, pmv::guardedRatio(va, vb, eps), 1e-13);
        const double sa = surfaceArea(a, 0) / (6 * std::pow(va, 2.0 / 3.0)), sb = surfaceArea(b, 0) / (6 * std::pow(vb, 2.0 / 3.0));
        check("... shape measure of the cube (A / 6 V^(2/3))", "cube", 1.0, sa, 1e-13);
        check("... shape measure of the box differs", "box 4 x 0.5 x 0.5", 8.5 / 6.0, sb, 1e-13);
    }
    {
        // scaling by s: lengths s, areas s^2, volumes s^3, ratios unchanged
        const double s = 1e-3;
        Mesh m = grid({0, 1, 3, 3.5}, {0, 2}, {0, 1.5});
        Mesh ms = m;
        for (auto& p : ms.pts) p.x *= s, p.y *= s, p.z *= s;
        const std::vector<double> v = m.vol(), vs = ms.vol();
        check("scaling: volume x s^3", "s = 1e-3, cell 1", v[1] * s * s * s, vs[1], 1e-24);
        check("scaling: area x s^2", "s = 1e-3, cell 1", surfaceArea(m, 1) * s * s, surfaceArea(ms, 1), 1e-18);
        check("scaling: h_eq x s", "s = 1e-3, cell 1", pmv::hEquivalent(v[1]) * s, pmv::hEquivalent(vs[1]), 1e-15);
        const double vMean = (v[0] + v[1] + v[2]) / 3;
        const pmv::Stats a = pmv::computeStats(v, m.owner, m.neigh, {}, 1e-12 * vMean, 3.0), b = pmv::computeStats(vs, ms.owner, ms.neigh, {}, 1e-12 * vMean * s * s * s, 3.0);
        check("scaling: SC max unchanged", "mm vs m, eps relative to the mean cell volume", a.cellAll.max, b.cellAll.max, 1e-12);
        checkTrue("scaling: same faces above tau", "tau = 3", "identical counts", a.faceAll.above == b.faceAll.above && a.cellsAtOrAbove == b.cellsAtOrAbove);
        check("grid volumes: cell 0", "1 x 2 x 1.5", 3.0, v[0], 1e-14);
        check("grid volumes: R(0, 1)", "widths 1 and 2", 2.0, a.sc[0], 1e-13);
    }
    {
        // inverted cell: the signed volume is negative (never hidden by an absolute value)
        Mesh m = grid({0, 1}, {0, 1}, {0, 1});
        for (auto& f : m.faces) std::reverse(f.begin(), f.end());
        check("inverted cell keeps its sign", "unit cube with all faces reversed", -1.0, m.vol()[0], 1e-14);
        // non-planar face: both cells use the same face centre / area, the total volume is conserved
        Mesh w = grid({0, 1, 2}, {0, 1}, {0, 1});
        const double tot0 = w.vol()[0] + w.vol()[1];
        w.pts[1].x += 0.2; // one corner of the shared face moves: the face is warped
        const std::vector<double> vw = w.vol();
        check("warped shared face: total volume conserved", "one corner of the shared face moved by 0.2", tot0, vw[0] + vw[1], 1e-14);
        checkTrue("... and the two cells changed", "cell 0 grows, cell 1 shrinks", "V0 > 1 > V1", vw[0] > 1 && vw[1] < 1);
    }

    {
        // the parallel form (cell -> faces lists, nT > 1) gives every number of the serial computation (needs OpenMP)
        const std::vector<double> X = {0, 1, 1.3, 3, 3.2, 6, 6.1, 9}, Y = {0, 0.5, 2, 2.2, 5}, Z = {0, 1, 1.05, 4};
        Mesh m = grid(X, Y, Z);
        const std::vector<double> v = m.vol();
        std::vector<char> isBl(m.nCells, 0);
        for (int c = 0; c < m.nCells; c += 3) isBl[c] = 1;
        std::vector<int> cfS(m.nCells + 1, 0), cfL;
        const int nI = int(m.neigh.size()), nF = int(m.owner.size());
        for (int f = 0; f < nF; ++f) cfS[m.owner[f] + 1]++, cfS[f < nI ? m.neigh[f] + 1 : 0] += f < nI;
        for (int c = 0; c < m.nCells; ++c) cfS[c + 1] += cfS[c];
        cfL.resize(cfS[m.nCells]);
        std::vector<int> at(cfS.begin(), cfS.end() - 1);
        for (int f = 0; f < nF; ++f)
        {
            cfL[at[m.owner[f]]++] = f;
            if (f < nI) cfL[at[m.neigh[f]]++] = f;
        }
        const pmv::Stats a = pmv::computeStats(v, m.owner, m.neigh, isBl, 1e-12, 3.0);
        auto sameDist = [](const pmv::Dist& x, const pmv::Dist& y) {
            return x.n == y.n && x.above == y.above && x.p50 == y.p50 && x.p90 == y.p90 && x.p95 == y.p95 && x.p99 == y.p99 && x.p999 == y.p999 &&
                   x.max == y.max && x.mean == y.mean && std::equal(x.over, x.over + 6, y.over);
        };
        for (int nT : {2, 3, 5})
        {
            const pmv::Stats b = pmv::computeStats(v, m.owner, m.neigh, isBl, 1e-12, 3.0, 5, &cfS, &cfL, nT);
            bool same = a.nNoNeighbour == b.nNoNeighbour && a.cellsAtOrAbove == b.cellsAtOrAbove && a.vTot == b.vTot && a.sc == b.sc &&
                        sameDist(a.faceAll, b.faceAll) && sameDist(a.cellAll, b.cellAll) && sameDist(a.cellCore, b.cellCore) &&
                        sameDist(a.cellBl, b.cellBl) && sameDist(a.cellSameCore, b.cellSameCore) && a.worst.size() == b.worst.size();
            for (int k = 0; k < 3; ++k) same = same && sameDist(a.face[k], b.face[k]);
            for (size_t i = 0; same && i < a.worst.size(); ++i) same = a.worst[i].cell == b.worst[i].cell && a.worst[i].neighbour == b.worst[i].neighbour;
            checkTrue("computeStats: cell -> faces form = serial", "7 x 4 x 3 graded grid, every 3rd cell BL, nT = " + std::to_string(nT), "identical", same);
        }
    }

    std::printf("=== E. local improvement: kept sweep, rollback, conservation\n");
    {
        // 3 x 3 x 3 grid, small centre cell (0.4^3) between large ones: the 8 centre points are interior
        const std::vector<double> X = {0, 2, 2.4, 4.4};
        Mesh m = grid(X, X, X);
        std::vector<char> movable(m.pts.size(), 0);
        for (int k = 1; k <= 2; ++k)
            for (int j = 1; j <= 2; ++j)
                for (int i = 1; i <= 2; ++i) movable[i + 4 * (j + 4 * k)] = 1;
        pmv::ImproveOptions opt;
        opt.tau = 3.0, opt.eps = 1e-12, opt.sweeps = 8;
        const std::vector<P> p0 = m.pts;
        const std::vector<double> v0 = m.vol();
        check("setup: centre / face-neighbour ratio", "0.4^3 vs 2 x 0.4 x 0.4", 5.0, pmv::guardedRatio(v0[13], v0[12], opt.eps), 1e-12);
        // (1) rejected by the quality gate: exact restore
        int calls = 0;
        pmv::ImproveResult r = pmv::improveVolumeTransition(m.pts, m.faces, m.owner, m.neigh, m.nCells, {}, movable, opt, [&](const std::vector<P>&, std::vector<int>&) { ++calls; return false; });
        bool same = true;
        for (size_t i = 0; i < p0.size(); ++i) same = same && p0[i].x == m.pts[i].x && p0[i].y == m.pts[i].y && p0[i].z == m.pts[i].z;
        checkTrue("rollback: quality gate refuses every sweep", "accept() = false", "points restored bit by bit", same && r.sweepsKept == 0 && r.sweepsRolledBack > 0 && calls > 0);
        checkTrue("rollback: reason recorded", "accept() = false", "quality check", r.lastReject == "quality check");
        check("rollback: faces above tau unchanged", "before = after", double(r.facesAboveBefore), double(r.facesAboveAfter), 0);
        // (2) accepted
        r = pmv::improveVolumeTransition(m.pts, m.faces, m.owner, m.neigh, m.nCells, {}, movable, opt, [&](const std::vector<P>&, std::vector<int>&) { return true; });
        const std::vector<double> v1 = m.vol();
        std::printf("    (kept %d, rolled back %d, last reject \"%s\", faces above %ld -> %ld, excess %.4g -> %.4g)\n", r.sweepsKept, r.sweepsRolledBack, r.lastReject.c_str(), r.facesAboveBefore, r.facesAboveAfter, r.excessBefore, r.excessAfter);
        checkTrue("kept: at least one sweep", "accept() = true", "sweepsKept > 0", r.sweepsKept > 0);
        checkTrue("kept: faces above tau drop", "tau = 3", "after < before", r.facesAboveAfter < r.facesAboveBefore);
        checkTrue("kept: the small cell grew", "centre cell", "V after > V before", v1[13] > v0[13]);
        check("kept: total volume conserved", "interior points only", r.vTotBefore, r.vTotAfter, 1e-12);
        double vmin = 1e300;
        for (double v : v1) vmin = std::min(vmin, v);
        checkTrue("kept: all volumes positive", "27 cells", "min V > 0", vmin > 0);
        checkTrue("kept: boundary points untouched", "56 boundary points", "identical", [&] {
            for (size_t i = 0; i < p0.size(); ++i)
                if (!movable[i] && (p0[i].x != m.pts[i].x || p0[i].y != m.pts[i].y || p0[i].z != m.pts[i].z)) return false;
            return true;
        }());
        checkTrue("kept: candidate cells recorded", "centre cell 13", "listed", std::find(r.cells.begin(), r.cells.end(), 13) != r.cells.end());
        // (3) two boxes (ratio 5): the shared face slides into the big cell; kept, volume conserved
        Mesh b = grid({0, 1, 6}, {0, 1}, {0, 1});
        std::vector<char> mv(b.pts.size(), 0);
        for (size_t i = 0; i < b.pts.size(); ++i) mv[i] = b.pts[i].x == 1.0;
        r = pmv::improveVolumeTransition(b.pts, b.faces, b.owner, b.neigh, b.nCells, {}, mv, opt, [&](const std::vector<P>&, std::vector<int>&) { return true; });
        const std::vector<double> vb = b.vol();
        checkTrue("two boxes: shared face shifted into the big cell", "V = 1, 5; tau 3", "ratio <= tau afterwards, no face above tau", r.facesAboveAfter == 0 && vb[1] / vb[0] <= 3.0 + 1e-9);
        check("two boxes: total volume conserved", "V = 1 + 5", 6.0, vb[0] + vb[1], 1e-12);
        checkTrue("two boxes: not over-corrected", "the shift stops at the limit", "ratio stays above tau / 2", vb[1] / vb[0] > 1.5);
        // (4) the quality gate refuses the first sweeps and accepts later ones: the step is halved, nothing is lost
        Mesh h = grid(X, X, X);
        int nCall = 0;
        r = pmv::improveVolumeTransition(h.pts, h.faces, h.owner, h.neigh, h.nCells, {}, movable, opt, [&](const std::vector<P>&, std::vector<int>&) { return ++nCall > 2; });
        checkTrue("step halving after rejected sweeps", "accept() false twice, then true", "2 rolled back, later sweeps kept", r.sweepsRolledBack == 2 && r.sweepsKept > 0);
        // (4b) local rollback: the gate names the points of one corner; they are frozen, the rest is improved
        Mesh l = grid(X, X, X);
        const int corner = 1 + 4 * (1 + 4 * 1);
        const P pc = l.pts[corner];
        r = pmv::improveVolumeTransition(l.pts, l.faces, l.owner, l.neigh, l.nCells, {}, movable, opt, [&](const std::vector<P>& p, std::vector<int>& fr) {
            if (p[corner].x == pc.x && p[corner].y == pc.y && p[corner].z == pc.z) return true;
            fr.push_back(corner);
            return false;
        });
        checkTrue("local rollback: named point frozen, others improved", "gate refuses any move of one corner point", "corner unchanged, faces above tau drop",
                  l.pts[corner].x == pc.x && l.pts[corner].y == pc.y && l.pts[corner].z == pc.z && r.pointsFrozen == 1 && r.facesAboveAfter < r.facesAboveBefore);
        // (5) prism cells are never candidates
        Mesh c = grid(X, X, X);
        std::vector<char> isBl(c.nCells, 0);
        isBl[13] = 1;
        r = pmv::improveVolumeTransition(c.pts, c.faces, c.owner, c.neigh, c.nCells, isBl, movable, opt, [&](const std::vector<P>&, std::vector<int>&) { return true; });
        checkTrue("BL protection: a prism cell is not a candidate", "centre cell labelled BL", "cell 13 not in the candidate list", std::find(r.cells.begin(), r.cells.end(), 13) == r.cells.end());
    }
    std::printf("=== F. incremental sweeps == full-scan sweeps (pre-wave-6 reference), bit for bit\n");
    {
        // 9 x 8 x 7 grid with strongly varying plane spacing (many candidates, interacting), all interior points movable
        std::vector<double> X{0}, Y{0}, Z{0};
        uint32_t s = 12345u;
        auto rnd = [&]() { s = s * 1664525u + 1013904223u; return double(s >> 8) / double(1u << 24); };
        for (int i = 0; i < 9; ++i) X.push_back(X.back() + (rnd() < 0.35 ? 0.05 + 0.1 * rnd() : 1.0 + rnd()));
        for (int i = 0; i < 8; ++i) Y.push_back(Y.back() + (rnd() < 0.35 ? 0.05 + 0.1 * rnd() : 1.0 + rnd()));
        for (int i = 0; i < 7; ++i) Z.push_back(Z.back() + (rnd() < 0.35 ? 0.05 + 0.1 * rnd() : 1.0 + rnd()));
        const Mesh base = grid(X, Y, Z);
        std::vector<char> movable(base.pts.size(), 1);
        for (size_t f = base.neigh.size(); f < base.faces.size(); ++f)
            for (int v : base.faces[f]) movable[v] = 0;
        // small random displacement of the interior points (non-planar faces)
        Mesh w = base;
        for (size_t i = 0; i < w.pts.size(); ++i)
            if (movable[i]) w.pts[i].x += 0.01 * (rnd() - 0.5), w.pts[i].y += 0.01 * (rnd() - 0.5), w.pts[i].z += 0.01 * (rnd() - 0.5);
        for (int variant = 0; variant < 4; ++variant)
            for (int nT : {1, 3})
            {
                std::vector<char> isBl;
                if (variant == 3)
                {
                    isBl.assign(w.nCells, 0);
                    for (int c = 0; c < w.nCells; c += 7) isBl[c] = 1;
                }
                pmv::ImproveOptions opt;
                opt.tau = variant == 1 ? 2.0 : 4.0, opt.eps = 1e-12, opt.sweeps = 12, opt.threads = nT, opt.verify = true;
                Mesh A = w, B = w;
                int ca = 0, cb = 0;
                // gates: 0 always, 1 refuse every third call, 2 freeze the first point of the lowest-id moved region, 3 always (BL cells)
                auto gate = [&](int& calls, const std::vector<P>& p, std::vector<int>& fr) {
                    ++calls;
                    if (variant == 1) return calls % 3 != 0;
                    if (variant == 2 && calls % 2 == 1)
                    {
                        for (size_t i = 0; i < p.size(); ++i)
                            if (p[i].x != w.pts[i].x && movable[i]) { fr.push_back(int(i)); break; }
                        return false;
                    }
                    return true;
                };
                const pmv::ImproveResult ra = legacyImprove(A.pts, A.faces, A.owner, A.neigh, A.nCells, isBl, movable, opt,
                                                            [&](const std::vector<P>& p, std::vector<int>& fr) { return gate(ca, p, fr); });
                bool threw = false;
                pmv::ImproveResult rb;
                try
                {
                    rb = pmv::improveVolumeTransition(B.pts, B.faces, B.owner, B.neigh, B.nCells, isBl, movable, opt,
                                                      [&](const std::vector<P>& p, std::vector<int>& fr) { return gate(cb, p, fr); });
                }
                catch (const std::exception&) { threw = true; }
                bool same = !threw && A.pts.size() == B.pts.size() && std::memcmp(A.pts.data(), B.pts.data(), A.pts.size() * sizeof(P)) == 0 && ca == cb;
                same = same && ra.sweepsKept == rb.sweepsKept && ra.sweepsRolledBack == rb.sweepsRolledBack && ra.candidatesBefore == rb.candidatesBefore &&
                       ra.candidatesAfter == rb.candidatesAfter && ra.pointsMoved == rb.pointsMoved && ra.pointsFrozen == rb.pointsFrozen &&
                       ra.facesAboveBefore == rb.facesAboveBefore && ra.facesAboveAfter == rb.facesAboveAfter && ra.cells == rb.cells &&
                       ra.lastReject == rb.lastReject && ra.candidatesNoMovablePoint == rb.candidatesNoMovablePoint;
                for (const double* x : {&ra.excessBefore, &ra.excessAfter, &ra.scMaxBefore, &ra.scMaxAfter, &ra.vTotBefore, &ra.vTotAfter})
                {
                    const double* y = reinterpret_cast<const double*>(reinterpret_cast<const char*>(&rb) + (reinterpret_cast<const char*>(x) - reinterpret_cast<const char*>(&ra)));
                    same = same && std::memcmp(x, y, sizeof(double)) == 0;
                }
                same = same && ra.volAfter.size() == rb.volAfter.size() &&
                       std::memcmp(ra.volAfter.data(), rb.volAfter.data(), ra.volAfter.size() * sizeof(double)) == 0;
                char in[96];
                std::snprintf(in, sizeof in, "variant %d nT %d (kept %d, back %d, above %ld -> %ld)", variant, nT, ra.sweepsKept, ra.sweepsRolledBack,
                              ra.facesAboveBefore, ra.facesAboveAfter);
                checkTrue("incremental == full scans", in, "points, counts, volumes", same);
                if (variant == 0 && nT == 1) checkTrue("... the test exercises kept sweeps", in, "sweepsKept > 1", ra.sweepsKept > 1 && ra.candidatesBefore > 3);
            }
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
