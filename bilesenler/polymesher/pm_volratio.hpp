// pm_volratio.hpp - real cell volume V and neighbour volume transition SC (standard library only)
//
// Four different quantities are kept apart in polyMesher (docs/hacim_buyume.md):
//   h(x)  target length of the size field           (pm_size.hpp, cfg growthRate / sizeGrowth)
//   V     real geometric cell volume                (this file)
//   t     wall-normal thickness of a BL layer       (pm_bl.hpp, 'layers ... growth')
//   SC    neighbour volume transition of a cell     (this file, cfg maxVolumeRatio)
// Nothing in this file knows the size field or its growth rate: the limit tau is a separate user parameter.
//
// Definitions
//   face      centre C_f and area vector S_f from the triangle fan around the vertex average: S_f = sum of the fan area
//             vectors, C_f = mean of the fan centroids weighted by the SIGNED fan area (faceCentreArea below; the
//             definition of the independent checker).  One definition for planar and non-planar faces in every volume
//             report; the optimiser's faceGeom differs only on faces with a reflex fan (difference reported).
//   volume    V_c = (1/3) sum_f s_cf S_f . (C_f - r_c),  s = +1 for the owner, -1 for the neighbour, r_c = mean of the
//             face centres of the cell.  Signed: an inverted cell gives V <= 0 and is NOT hidden by an absolute value.
//   pair      R_ij = max(V_i / V_j, V_j / V_i) >= 1 over a shared (internal) face; boundary faces are skipped
//   cell      SC_i = max_j R_ij over the face neighbours; a cell without a comparable neighbour returns 0 and is counted
//             separately ("no neighbour"), never as a perfect transition
//   guard     compatibility guard of the ratio: V* = clamp(V, eps, DBL_MAX), q = V_i* / V_j*;  (v33.5: DBL_MAX only with a clamped volume)
//             q < eps -> DBL_MAX, q < 1 -> 1 / q, otherwise q.  The guard keeps the arithmetic finite; it does not make
//             a non-positive volume valid (those are counted in nNonPositive and fail the physical check elsewhere).
//             eps has the unit of a volume ratio after clamping volumes at eps [length^3]: it depends on the unit and
//             the scale of the model, so the caller chooses it (polyMesher: relative to the mean cell volume).
#ifndef PM_VOLRATIO_HPP
#define PM_VOLRATIO_HPP

#include <algorithm>
#include <cfloat>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

#include "pm_itemrows.hpp" // pmir::rowStartsPrefix (64-bit prefix sum with an explicit overflow error)
#ifdef _OPENMP
#include <omp.h>
#endif

namespace pmv
{
// ------------------------------------------------------------------ scalar rules
inline double clampVolume(double v, double eps) { return v < eps ? eps : (v > DBL_MAX ? DBL_MAX : v); }

// guarded ratio of the pair (i, j); see the header comment
inline double guardedRatio(double vi, double vj, double eps)
{
    const double q = clampVolume(vi, eps) / clampVolume(vj, eps);
    // (v33.5) 'q < eps' compares a dimensionless ratio with a VOLUME (eps = 1e-12 x mean cell volume, model units^3).
    // On large models in mm (NASA CRM: mean 6.5e9 mm3 -> eps 0.0065) every honest pair ratio above 1 / eps (~155)
    // became DBL_MAX: the statistics showed max = 1.8e308 and the local improvement never saw its excess sum go down
    // (inf -> inf: every round rolled back).  The DBL_MAX guard now applies only when a volume was clamped (degenerate /
    // inverted cell, as the header says); two cells with V >= eps give their real ratio.  Models whose mean cell volume
    // keeps 1 / eps above every pair ratio (all of the reference cases) are byte-identical.
    if (q < eps && (vi < eps || vj < eps)) return DBL_MAX;
    return q < 1.0 ? 1.0 / q : q;
}

// outer gate of the local improvement: the cell is looked at when SC_i >= tau (equality passes)
inline bool outerGate(double sc, double tau) { return tau > 0 && sc >= tau; }
// inner gate: the neighbour j makes the SMALL cell i a candidate only when V_i < V_j and V_j / V_i > tau (strict)
inline bool innerGate(double vi, double vj, double tau) { return tau > 0 && vi > 0 && vi < vj && vj / vi > tau; }

// equivalent edge length of a volume: edge of the regular tetrahedron with that volume, V = h^3 / (6 sqrt 2).
// A volume-based length, not a measured edge.
inline double hEquivalent(double v) { return v > 0 ? std::cbrt(6.0 * std::sqrt(2.0) * v) : 0.0; }
// SC^(1/3): volume-based equivalent length ratio (NOT a real edge ratio)
inline double lengthRatioEquivalent(double sc) { return sc > 0 ? std::cbrt(sc) : 0.0; }

// ------------------------------------------------------------------ geometry
// Face centre and area vector of the volume report.  Fan around the vertex average c0: t_i = 0.5 (p_i - c0) x (p_(i+1) - c0),
// S = sum t_i, n = S / |S|, centre C = c0 + sum(a_i g_i) / sum(a_i) with the SIGNED fan area a_i = sign(t_i . n) |t_i| and
// g_i = (p_i + p_(i+1) - 2 c0) / 3.  This is the definition of the independent checker (tools/poly_denetim.py): exact area
// centroid also for a face with a reflex corner.  polyMesher's faceGeom (optimiser, checkQuality) weights with |t_i|
// (unsigned, the OpenFOAM primitiveMesh formula): identical whenever every fan triangle faces the same way as the face,
// different on faces with a reflex fan.  'signedWeights = false' reproduces faceGeom.
template <class P, class F>
inline void faceCentreArea(const std::vector<P>& pts, const F& f, P& C, P& S, bool signedWeights = true)
{
    const double n = double(f.size());
    double ax = 0, ay = 0, az = 0;
    for (int v : f) ax += pts[v].x, ay += pts[v].y, az += pts[v].z;
    ax /= n, ay /= n, az /= n;
    double sx = 0, sy = 0, sz = 0;
    for (std::size_t i = 0; i < f.size(); ++i)
    {
        const P &a = pts[f[i]], &b = pts[f[(i + 1) % f.size()]];
        const double ux = a.x - ax, uy = a.y - ay, uz = a.z - az, vx = b.x - ax, vy = b.y - ay, vz = b.z - az;
        sx += 0.5 * (uy * vz - uz * vy), sy += 0.5 * (uz * vx - ux * vz), sz += 0.5 * (ux * vy - uy * vx);
    }
    S.x = sx, S.y = sy, S.z = sz;
    double cx = 0, cy = 0, cz = 0, sumA = 0;
    for (std::size_t i = 0; i < f.size(); ++i)
    {
        const P &a = pts[f[i]], &b = pts[f[(i + 1) % f.size()]];
        const double ux = a.x - ax, uy = a.y - ay, uz = a.z - az, vx = b.x - ax, vy = b.y - ay, vz = b.z - az;
        const double nx = 0.5 * (uy * vz - uz * vy), ny = 0.5 * (uz * vx - ux * vz), nz = 0.5 * (ux * vy - uy * vx);
        double A = std::sqrt(nx * nx + ny * ny + nz * nz);
        if (signedWeights)
        {
            const double d = nx * sx + ny * sy + nz * sz;
            A = d > 0 ? A : d < 0 ? -A : 0.0;
        }
        sumA += A;
        cx += (A / 3.0) * (ux + vx), cy += (A / 3.0) * (uy + vy), cz += (A / 3.0) * (uz + vz);
    }
    if (sumA != 0 && (!signedWeights || sx * sx + sy * sy + sz * sz > 0)) C.x = ax + cx / sumA, C.y = ay + cy / sumA, C.z = az + cz / sumA;
    else C.x = ax, C.y = ay, C.z = az;
}

// signed cell volumes from oriented faces.  owner.size() = number of faces, neigh.size() = number of internal faces
// (internal faces first); the face normal points from the owner to the neighbour / out of the domain.
template <class P>
inline std::vector<double> cellVolumes(int nCells, const std::vector<int>& owner, const std::vector<int>& neigh, const std::vector<P>& fC,
                                       const std::vector<P>& fS)
{
    const int nF = int(owner.size()), nI = int(neigh.size());
    std::vector<double> rx(nCells, 0), ry(nCells, 0), rz(nCells, 0), vol(nCells, 0);
    std::vector<int> cnt(nCells, 0);
    auto add = [&](int c, int f) { rx[c] += fC[f].x, ry[c] += fC[f].y, rz[c] += fC[f].z, cnt[c]++; };
    for (int f = 0; f < nF; ++f)
    {
        add(owner[f], f);
        if (f < nI) add(neigh[f], f);
    }
    for (int c = 0; c < nCells; ++c)
    {
        const double s = 1.0 / std::max(1, cnt[c]);
        rx[c] *= s, ry[c] *= s, rz[c] *= s;
    }
    auto pyr = [&](int c, int f, double sgn) {
        vol[c] += sgn * (fS[f].x * (fC[f].x - rx[c]) + fS[f].y * (fC[f].y - ry[c]) + fS[f].z * (fC[f].z - rz[c])) / 3.0;
    };
    for (int f = 0; f < nF; ++f)
    {
        pyr(owner[f], f, 1.0);
        if (f < nI) pyr(neigh[f], f, -1.0);
    }
    return vol;
}

// The same volumes cell by cell in parallel: cfStart / cfList = the faces of every cell in ASCENDING face order (CSR; a
// face with owner == neighbour listed twice, owner side first).  Every cell receives its face centres and pyramids in the
// order in which the loop over the faces above feeds it (ascending faces), with the same expressions: the same bits.
template <class P>
inline std::vector<double> cellVolumesCsr(int nCells, const std::vector<int>& owner, const std::vector<P>& fC, const std::vector<P>& fS,
                                          const std::vector<int>& cfStart, const std::vector<int>& cfList, int nT)
{
    std::vector<double> vol(nCells, 0);
#ifdef _OPENMP
#pragma omp parallel for num_threads(nT > 0 ? nT : 1) schedule(static)
#endif
    for (int c = 0; c < nCells; ++c)
    {
        const int b = cfStart[c], e = cfStart[c + 1];
        double rx = 0, ry = 0, rz = 0;
        for (int i = b; i < e; ++i) rx += fC[cfList[i]].x, ry += fC[cfList[i]].y, rz += fC[cfList[i]].z;
        const double s = 1.0 / std::max(1, e - b);
        rx *= s, ry *= s, rz *= s;
        double v = 0;
        for (int i = b; i < e; ++i)
        {
            const int f = cfList[i];
            const double sgn = owner[f] == c && !(i > b && cfList[i - 1] == f) ? 1.0 : -1.0;
            v += sgn * (fS[f].x * (fC[f].x - rx) + fS[f].y * (fC[f].y - ry) + fS[f].z * (fC[f].z - rz)) / 3.0;
        }
        vol[c] = v;
    }
    return vol;
}

template <class P, class FL>
inline std::vector<double> cellVolumes(const std::vector<P>& pts, const FL& faces, const std::vector<int>& owner,
                                       const std::vector<int>& neigh, int nCells)
{
    std::vector<P> fC(faces.size()), fS(faces.size());
    for (std::size_t f = 0; f < faces.size(); ++f) faceCentreArea(pts, faces[f], fC[f], fS[f]);
    return cellVolumes(nCells, owner, neigh, fC, fS);
}

// ------------------------------------------------------------------ statistics
// numpy-style percentile (linear interpolation between order statistics) of a SORTED vector; p in [0, 100]
inline double percentileSorted(const std::vector<double>& s, double p)
{
    if (s.empty()) return 0.0;
    const double pos = p / 100.0 * double(s.size() - 1);
    const std::size_t i = std::size_t(pos);
    if (i + 1 >= s.size()) return s.back();
    const double w = pos - double(i);
    return s[i] + w * (s[i + 1] - s[i]);
}

struct Dist // distribution of a set of ratios (per shared face: R, or per cell: SC)
{
    long n = 0, above = 0; // above: strictly greater than tau (0 when tau is off)
    double p50 = 0, p90 = 0, p95 = 0, p99 = 0, p999 = 0, max = 0, mean = 0;
    long over[6] = {0, 0, 0, 0, 0, 0}; // > 1.728, 3, 5, 10, 20, 50 (fixed reporting thresholds, not limits)
};
inline const double* reportThresholds()
{
    static const double t[6] = {1.728, 3, 5, 10, 20, 50};
    return t;
}
// std::sort of non-negative ratios in parallel (sorted blocks, merged pairwise): the sorted sequence is unique (no NaN, no -0)
inline void sortRatios(std::vector<double>& v, int nT)
{
#ifdef _OPENMP
    const long long n = (long long)(v.size());
    nT = int(std::min<long long>(nT, n / 100000));
    if (nT > 1)
    {
        std::vector<long long> b(nT + 1);
        for (int i = 0; i <= nT; ++i) b[i] = n * i / nT;
#pragma omp parallel for num_threads(nT) schedule(static, 1)
        for (int i = 0; i < nT; ++i) std::sort(v.begin() + b[i], v.begin() + b[i + 1]);
        for (int w = 1; w < nT; w *= 2)
        {
#pragma omp parallel for num_threads(nT) schedule(dynamic, 1)
            for (int i = 0; i < nT; i += 2 * w)
                if (i + w < nT) std::inplace_merge(v.begin() + b[i], v.begin() + b[i + w], v.begin() + b[std::min(i + 2 * w, nT)]);
        }
        return;
    }
#endif
    std::sort(v.begin(), v.end());
}
inline Dist distribution(std::vector<double> v, double tau, int nT = 1)
{
    Dist d;
    d.n = long(v.size());
    if (v.empty()) return d;
    sortRatios(v, nT);
    d.p50 = percentileSorted(v, 50), d.p90 = percentileSorted(v, 90), d.p95 = percentileSorted(v, 95), d.p99 = percentileSorted(v, 99),
    d.p999 = percentileSorted(v, 99.9), d.max = v.back();
    long double s = 0;
    for (double x : v) s += x; // sorted order: deterministic
    d.mean = double(s / v.size());
    for (int k = 0; k < 6; ++k) d.over[k] = long(v.end() - std::upper_bound(v.begin(), v.end(), reportThresholds()[k]));
    if (tau > 0) d.above = long(v.end() - std::upper_bound(v.begin(), v.end(), tau));
    return d;
}

enum PairKind { CoreCore = 0, BlCore = 1, BlBl = 2 };
inline const char* pairName(int k) { return k == CoreCore ? "core-core" : k == BlCore ? "BL-core" : "BL-BL"; }

struct Worst
{
    int cell = -1, neighbour = -1, kind = 0; // kind: PairKind of the worst pair of the cell
    double sc = 0, v = 0, vNeighbour = 0;
};

struct Stats
{
    int nCells = 0;
    long nShared = 0;       // internal faces compared (each once)
    long nNonPositive = 0;  // cells with V <= 0 (hard failure of the physical check; the guard only keeps SC finite)
    long nNoNeighbour = 0;  // cells without any shared face: SC = 0, never counted as a good transition
    double eps = 0, tau = 0, vMin = 0, vMax = 0, vTot = 0;
    Dist faceAll, face[3];  // per shared face R: all, and by pair kind (PairKind)
    Dist cellAll, cellCore, cellBl; // per cell SC over all neighbours: all cells / core cells / BL cells
    Dist cellSameCore;      // per core cell: SC over core neighbours only (the measure the local improvement works on)
    long cellsAtOrAbove = 0; // cells with SC >= tau (outer gate), all neighbours
    std::vector<double> sc; // per cell, all neighbours (0 = no neighbour)
    std::vector<Worst> worst; // the worst cells by SC (ties: lower id)
};

#ifdef _OPENMP
inline Stats computeStatsCsr(const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh, const std::vector<char>& isBl,
                             double eps, double tau, int nWorst, const std::vector<int>& cfS, const std::vector<int>& cfL, int nT)
{
    Stats st;
    const int nC = int(vol.size()), nI = int(neigh.size());
    st.nCells = nC, st.eps = eps, st.tau = tau, st.nShared = nI;
    st.sc.assign(nC, 0.0);
    std::vector<double> scCore(nC, 0.0);
    std::vector<int> worstN(nC, -1);
    std::vector<char> has(nC, 0), hasCore(nC, 0);
    auto bl = [&](int c) { return !isBl.empty() && isBl[c]; };
    if (nC) st.vMin = vol[0], st.vMax = vol[0];
    for (int c = 0; c < nC; ++c)
    {
        st.vMin = std::min(st.vMin, vol[c]), st.vMax = std::max(st.vMax, vol[c]), st.vTot += vol[c];
        st.nNonPositive += !(vol[c] > 0);
    }
    // ratio and pair kind of every shared face
    std::vector<double> rAll(nI);
    std::vector<unsigned char> kindOf(nI);
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int f = 0; f < nI; ++f)
    {
        const int o = owner[f], n = neigh[f];
        rAll[f] = guardedRatio(vol[o], vol[n], eps);
        kindOf[f] = (unsigned char)(bl(o) && bl(n) ? BlBl : (bl(o) || bl(n)) ? BlCore : CoreCore);
    }
    // per cell: the largest ratio over its shared faces, the lowest neighbour id among the faces with that ratio
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int c = 0; c < nC; ++c)
    {
        double sc = 0.0, sk = 0.0;
        int wn = -1;
        char h = 0, hc = 0;
        for (int i = cfS[c]; i < cfS[c + 1]; ++i)
        {
            const int f = cfL[i];
            if (f >= nI) continue;
            const int n = owner[f] == c && !(i > cfS[c] && cfL[i - 1] == f) ? neigh[f] : owner[f];
            const double r = rAll[f];
            h = 1;
            if (r > sc || (r == sc && (wn < 0 || n < wn))) sc = r, wn = n;
            if (kindOf[f] == CoreCore) sk = std::max(sk, r), hc = 1;
        }
        st.sc[c] = sc, worstN[c] = wn, scCore[c] = sk, has[c] = h, hasCore[c] = hc;
    }
    std::vector<double> rk[3];
    {
        std::vector<std::vector<double>> part(size_t(nT) * 3);
#pragma omp parallel for num_threads(nT) schedule(static, 1)
        for (int t = 0; t < nT; ++t)
            for (long long f = (long long)(nI) * t / nT; f < (long long)(nI) * (t + 1) / nT; ++f) part[size_t(t) * 3 + kindOf[f]].push_back(rAll[f]);
        for (int k = 0; k < 3; ++k)
        {
            size_t tot = 0;
            for (int t = 0; t < nT; ++t) tot += part[size_t(t) * 3 + k].size();
            rk[k].reserve(tot);
            for (int t = 0; t < nT; ++t) rk[k].insert(rk[k].end(), part[size_t(t) * 3 + k].begin(), part[size_t(t) * 3 + k].end());
        }
    }
    // the per-cell lists in cell order: blocks of cells in parallel, appended in block order
    std::vector<double> cAll, cCore, cBl, cSame;
    {
        struct Part
        {
            std::vector<double> all, core, blc, same;
            long noNb = 0, atOrAbove = 0;
        };
        std::vector<Part> part(std::max(1, nT));
#pragma omp parallel for num_threads(nT) schedule(static, 1)
        for (int t = 0; t < nT; ++t)
        {
            Part& P = part[size_t(t)];
            for (long long cl = (long long)(nC) * t / nT; cl < (long long)(nC) * (t + 1) / nT; ++cl)
            {
                const int c = int(cl);
                if (!has[c])
                {
                    P.noNb++;
                    continue;
                }
                P.all.push_back(st.sc[c]);
                (bl(c) ? P.blc : P.core).push_back(st.sc[c]);
                if (hasCore[c]) P.same.push_back(scCore[c]);
                P.atOrAbove += outerGate(st.sc[c], tau);
            }
        }
        for (Part& P : part)
        {
            st.nNoNeighbour += P.noNb, st.cellsAtOrAbove += P.atOrAbove;
            cAll.insert(cAll.end(), P.all.begin(), P.all.end()), cCore.insert(cCore.end(), P.core.begin(), P.core.end());
            cBl.insert(cBl.end(), P.blc.begin(), P.blc.end()), cSame.insert(cSame.end(), P.same.begin(), P.same.end());
        }
    }
    // the distributions (each the same for any thread count): the largest with the parallel sort, the others side by side
    st.faceAll = distribution(std::move(rAll), tau, nT);
    {
        std::vector<double>* L[7] = {&rk[0], &rk[1], &rk[2], &cAll, &cCore, &cBl, &cSame};
        Dist* D[7] = {&st.face[0], &st.face[1], &st.face[2], &st.cellAll, &st.cellCore, &st.cellBl, &st.cellSameCore};
#pragma omp parallel for num_threads(std::min(7, nT)) schedule(dynamic, 1)
        for (int i = 0; i < 7; ++i) *D[i] = distribution(std::move(*L[i]), tau, 1);
    }
    std::vector<int> ord;
    for (int c = 0; c < nC; ++c)
        if (has[c]) ord.push_back(c);
    const std::size_t k = std::min<std::size_t>(std::size_t(std::max(0, nWorst)), ord.size());
    std::partial_sort(ord.begin(), ord.begin() + k, ord.end(), [&](int a, int b) { return st.sc[a] != st.sc[b] ? st.sc[a] > st.sc[b] : a < b; });
    for (std::size_t i = 0; i < k; ++i)
    {
        Worst w;
        w.cell = ord[i], w.neighbour = worstN[ord[i]], w.sc = st.sc[ord[i]], w.v = vol[ord[i]], w.vNeighbour = vol[w.neighbour];
        w.kind = bl(w.cell) && bl(w.neighbour) ? BlBl : (bl(w.cell) || bl(w.neighbour)) ? BlCore : CoreCore;
        st.worst.push_back(w);
    }
    return st;
}
#endif

// isBl: per cell 1 = boundary-layer (prism) cell, 0 = core cell; may be empty (all core)
// cfStart / cfList (optional, with nT > 1): the faces of every cell in ascending order (CSR): the per face ratios and the per
// cell maxima are then computed in parallel and the distributions sorted in parallel; every number of the result is the one
// of the serial code (a maximum and the lowest id among the equal maxima do not depend on the order of the faces).
inline Stats computeStats(const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh, const std::vector<char>& isBl,
                          double eps, double tau, int nWorst = 5, const std::vector<int>* cfStart = nullptr, const std::vector<int>* cfList = nullptr,
                          int nT = 1)
{
#ifdef _OPENMP
    if (cfStart && cfList && nT > 1) return computeStatsCsr(vol, owner, neigh, isBl, eps, tau, nWorst, *cfStart, *cfList, nT);
#endif
    (void)cfStart, (void)cfList, (void)nT;
    Stats st;
    const int nC = int(vol.size()), nI = int(neigh.size());
    st.nCells = nC, st.eps = eps, st.tau = tau, st.nShared = nI;
    st.sc.assign(nC, 0.0);
    std::vector<double> scCore(nC, 0.0);
    std::vector<int> worstN(nC, -1);
    std::vector<char> has(nC, 0), hasCore(nC, 0);
    auto bl = [&](int c) { return !isBl.empty() && isBl[c]; };
    std::vector<double> rAll, rk[3];
    rAll.reserve(nI);
    if (nC) st.vMin = vol[0], st.vMax = vol[0];
    for (int c = 0; c < nC; ++c)
    {
        st.vMin = std::min(st.vMin, vol[c]), st.vMax = std::max(st.vMax, vol[c]), st.vTot += vol[c];
        st.nNonPositive += !(vol[c] > 0);
    }
    for (int f = 0; f < nI; ++f)
    {
        const int o = owner[f], n = neigh[f];
        const double r = guardedRatio(vol[o], vol[n], eps);
        const int kind = bl(o) && bl(n) ? BlBl : (bl(o) || bl(n)) ? BlCore : CoreCore;
        rAll.push_back(r), rk[kind].push_back(r);
        has[o] = has[n] = 1;
        if (r > st.sc[o] || (r == st.sc[o] && (worstN[o] < 0 || n < worstN[o]))) st.sc[o] = r, worstN[o] = n;
        if (r > st.sc[n] || (r == st.sc[n] && (worstN[n] < 0 || o < worstN[n]))) st.sc[n] = r, worstN[n] = o;
        if (kind == CoreCore) scCore[o] = std::max(scCore[o], r), scCore[n] = std::max(scCore[n], r), hasCore[o] = hasCore[n] = 1;
    }
    std::vector<double> cAll, cCore, cBl, cSame;
    for (int c = 0; c < nC; ++c)
    {
        if (!has[c])
        {
            st.nNoNeighbour++;
            continue;
        }
        cAll.push_back(st.sc[c]);
        (bl(c) ? cBl : cCore).push_back(st.sc[c]);
        if (hasCore[c]) cSame.push_back(scCore[c]);
        st.cellsAtOrAbove += outerGate(st.sc[c], tau);
    }
    st.faceAll = distribution(std::move(rAll), tau);
    for (int k = 0; k < 3; ++k) st.face[k] = distribution(std::move(rk[k]), tau);
    st.cellAll = distribution(std::move(cAll), tau), st.cellCore = distribution(std::move(cCore), tau), st.cellBl = distribution(std::move(cBl), tau);
    st.cellSameCore = distribution(std::move(cSame), tau);
    std::vector<int> ord;
    for (int c = 0; c < nC; ++c)
        if (has[c]) ord.push_back(c);
    const std::size_t k = std::min<std::size_t>(std::size_t(std::max(0, nWorst)), ord.size());
    std::partial_sort(ord.begin(), ord.begin() + k, ord.end(), [&](int a, int b) { return st.sc[a] != st.sc[b] ? st.sc[a] > st.sc[b] : a < b; });
    for (std::size_t i = 0; i < k; ++i)
    {
        Worst w;
        w.cell = ord[i], w.neighbour = worstN[ord[i]], w.sc = st.sc[ord[i]], w.v = vol[ord[i]], w.vNeighbour = vol[w.neighbour];
        w.kind = bl(w.cell) && bl(w.neighbour) ? BlBl : (bl(w.cell) || bl(w.neighbour)) ? BlCore : CoreCore;
        st.worst.push_back(w);
    }
    return st;
}

// ------------------------------------------------------------------ candidates of the local improvement
// Small-side candidates: core cell i with SC_i >= tau (outer gate, same-region neighbours only) that has a core
// neighbour j with V_i < V_j and V_j / V_i > tau (inner gate).  Prism (BL) cells are never candidates and never
// counted as neighbours here.  Returns the candidate cells in increasing id order; 'target' (optional) receives the
// volume the cell would need to satisfy its worst same-region neighbour, V_j / tau.
inline std::vector<int> smallSideCandidates(const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh,
                                            const std::vector<char>& isBl, double eps, double tau, std::vector<double>* target = nullptr)
{
    const int nC = int(vol.size()), nI = int(neigh.size());
    std::vector<double> sc(nC, 0.0), need(nC, 0.0);
    auto bl = [&](int c) { return !isBl.empty() && isBl[c]; };
    for (int f = 0; f < nI; ++f)
    {
        const int o = owner[f], n = neigh[f];
        if (bl(o) || bl(n)) continue;
        const double r = guardedRatio(vol[o], vol[n], eps);
        sc[o] = std::max(sc[o], r), sc[n] = std::max(sc[n], r);
        if (innerGate(vol[o], vol[n], tau)) need[o] = std::max(need[o], vol[n] / tau);
        if (innerGate(vol[n], vol[o], tau)) need[n] = std::max(need[n], vol[o] / tau);
    }
    std::vector<int> out;
    if (target) target->clear();
    for (int c = 0; c < nC; ++c)
        if (!bl(c) && outerGate(sc[c], tau) && need[c] > 0)
        {
            out.push_back(c);
            if (target) target->push_back(need[c]);
        }
    return out;
}
// The same list from the cell -> faces lists (ascending face order, as VolTopo): every cell takes the max over its
// internal faces in ascending face order - the sequence of max operations the face loop applies to that cell - so the
// values are the same bit for bit; cells are independent (nT blocks in parallel, concatenated in cell order).
inline std::vector<int> smallSideCandidates(const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh,
                                            const std::vector<char>& isBl, double eps, double tau, std::vector<double>* target, const int* cfStart,
                                            const int* cfList, int nT)
{
    if (nT <= 1 || !cfStart) return smallSideCandidates(vol, owner, neigh, isBl, eps, tau, target);
    const int nC = int(vol.size()), nI = int(neigh.size());
    auto bl = [&](int c) { return !isBl.empty() && isBl[c]; };
    std::vector<std::vector<int>> po(nT);
    std::vector<std::vector<double>> pt(nT);
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int t = 0; t < nT; ++t)
    {
        const int c0 = int(int64_t(nC) * t / nT), c1 = int(int64_t(nC) * (t + 1) / nT);
        for (int c = c0; c < c1; ++c)
        {
            if (bl(c)) continue;
            double sc = 0.0, need = 0.0;
            for (int i = cfStart[c]; i < cfStart[c + 1]; ++i)
            {
                const int f = cfList[i];
                if (f >= nI) continue;
                const int o = owner[f], n = neigh[f];
                if (bl(o) || bl(n)) continue;
                const double r = guardedRatio(vol[o], vol[n], eps);
                if (o == c)
                {
                    sc = std::max(sc, r);
                    if (innerGate(vol[o], vol[n], tau)) need = std::max(need, vol[n] / tau);
                }
                if (n == c)
                {
                    sc = std::max(sc, r);
                    if (innerGate(vol[n], vol[o], tau)) need = std::max(need, vol[o] / tau);
                }
            }
            if (outerGate(sc, tau) && need > 0) po[t].push_back(c), pt[t].push_back(need);
        }
    }
    std::vector<int> out;
    if (target) target->clear();
    for (int t = 0; t < nT; ++t)
    {
        out.insert(out.end(), po[t].begin(), po[t].end());
        if (target) target->insert(target->end(), pt[t].begin(), pt[t].end());
    }
    return out;
}
// ------------------------------------------------------------------ local improvement of an excessive volume transition
// What it is: a local RE-SIZING of the cavity on the small cell's side by point relocation.  For every small-side
// candidate i (smallSideCandidates: same region, prisms excluded) each offending shared face (i, j) is shifted along
// its normal into the big neighbour j, so the small cell takes volume from it.  Topology, boundary points and every point
// of a prism (BL) cell stay as they are, so cells stay closed, the boundary keeps its shape and the total volume is
// conserved by construction (checked nevertheless).
// What it is NOT: no cell is split or merged, no cavity is re-triangulated, no point is inserted or removed.
// Every sweep is a candidate: it is kept only if (1) all volumes stay positive, (2) the total volume is conserved,
// (3) the number of same-region shared faces above tau drops or, at equal count, their summed excess drops, and (4) the
// caller's quality check accepts the mesh.  Otherwise the points are restored exactly and the step is halved.
struct ImproveOptions
{
    double tau = 0, eps = 0;
    int sweeps = 8;
    double step = 0.5;        // share of the needed face shift applied per sweep
    double maxMove = 0.25;    // largest displacement of a point per sweep, relative to sqrt(area) of the smallest face that moves it
    double minStep = 0.05;    // stop when the step fell below this
    double aim = 0.9;         // the shift aims at R = aim x tau (below the limit, so that the strict test R > tau clears)
    bool verify = false;      // self-check of the incremental volumes against cellVolumes() (tests only; see improveVolumeTransition)
    int threads = 1;          // parallel blocks of the per-sweep scans (the result does not depend on it)
};
struct ImproveResult
{
    int sweepsKept = 0, sweepsRolledBack = 0;
    long candidatesBefore = 0, candidatesAfter = 0, candidatesNoMovablePoint = 0, pointsMoved = 0, pointsFrozen = 0;
    long facesAboveBefore = 0, facesAboveAfter = 0; // same-region (core-core) shared faces with R > tau
    double excessBefore = 0, excessAfter = 0;       // sum of (R - tau) over those faces
    double scMaxBefore = 0, scMaxAfter = 0;         // largest same-region SC
    double vTotBefore = 0, vTotAfter = 0;
    std::vector<int> cells;                         // every cell that was a candidate in a kept sweep (sorted, unique)
    std::string lastReject;                         // why the last rejected sweep was rolled back
    std::vector<double> volAfter;                   // cellVolumes() of the result (the incremental volumes, equal bit for bit)
};
namespace detail
{
struct CoreState
{
    long above = 0;
    double excess = 0, scMax = 0, vTot = 0;
    long nonPositive = 0;
};
inline CoreState coreState(const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh, const std::vector<char>& isBl,
                           double eps, double tau)
{
    CoreState c;
    for (double v : vol) c.vTot += v, c.nonPositive += !(v > 0);
    for (std::size_t f = 0; f < neigh.size(); ++f)
    {
        const int o = owner[f], n = neigh[f];
        if (!isBl.empty() && (isBl[o] || isBl[n])) continue;
        const double r = guardedRatio(vol[o], vol[n], eps);
        c.scMax = std::max(c.scMax, r);
        if (r > tau) c.above++, c.excess += r - tau;
    }
    return c;
}
// the same state with the face loop in nT parallel blocks: counts and maxima per block (combined in block order: a
// max keeps the earlier value on ties and never takes a NaN, as the serial loop), the excess summed serially in face
// order over the faces above tau (the only faces that add to it); vTot stays a serial sum in cell order
inline CoreState coreState(const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh, const std::vector<char>& isBl,
                           double eps, double tau, int nT)
{
    if (nT <= 1) return coreState(vol, owner, neigh, isBl, eps, tau);
    CoreState c;
    for (double v : vol) c.vTot += v, c.nonPositive += !(v > 0);
    const long nI = long(neigh.size());
    std::vector<double> mx(nT, 0.0);
    std::vector<std::vector<double>> ex(nT);
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int t = 0; t < nT; ++t)
    {
        double m = 0;
        for (long f = long(int64_t(nI) * t / nT), e = long(int64_t(nI) * (t + 1) / nT); f < e; ++f)
        {
            const int o = owner[f], n = neigh[f];
            if (!isBl.empty() && (isBl[o] || isBl[n])) continue;
            const double r = guardedRatio(vol[o], vol[n], eps);
            m = std::max(m, r);
            if (r > tau) ex[t].push_back(r - tau);
        }
        mx[t] = m;
    }
    for (int t = 0; t < nT; ++t)
    {
        c.scMax = std::max(c.scMax, mx[t]);
        c.above += long(ex[t].size());
        for (double x : ex[t]) c.excess += x;
    }
    return c;
}
} // namespace detail

// Topology of the incremental volumes (optional input of improveVolumeTransition; built there when not given):
// cell -> faces in ASCENDING face order (cfStart / cfList, nCells + 1 / ...) and point -> faces (pfStart / pfList).
struct VolTopo
{
    const int *cfStart = nullptr, *cfList = nullptr, *pfList = nullptr;
    const int64_t* pfStart = nullptr; // 64-bit row starts (v33.3): point -> faces holds every face vertex
};
namespace detail
{
// Volume of one cell with exactly the operations of cellVolumes(): the face centres of the cell summed in ascending face
// order (cellVolumes runs over the faces in ascending order, so every cell receives its faces in that order), scaled by
// 1 / count, then the pyramid volumes summed in the same order.  Same expressions, same order: the same bits.
template <class P, class FL>
inline double cellVolumeOf(int c, const std::vector<P>& pts, const FL& faces, const std::vector<int>& owner,
                           const int* cfStart, const int* cfList, std::vector<P>& fC, std::vector<P>& fS)
{
    const int b = cfStart[c], e = cfStart[c + 1];
    fC.resize(std::size_t(e - b)), fS.resize(std::size_t(e - b));
    double rx = 0, ry = 0, rz = 0;
    for (int i = b; i < e; ++i)
    {
        faceCentreArea(pts, faces[cfList[i]], fC[i - b], fS[i - b]);
        rx += fC[i - b].x, ry += fC[i - b].y, rz += fC[i - b].z;
    }
    const double s = 1.0 / std::max(1, e - b);
    rx *= s, ry *= s, rz *= s;
    double v = 0;
    for (int i = b; i < e; ++i)
    {
        const P &C = fC[i - b], &S = fS[i - b];
        const double sgn = owner[cfList[i]] == c ? 1.0 : -1.0;
        v += sgn * (S.x * (C.x - rx) + S.y * (C.y - ry) + S.z * (C.z - rz)) / 3.0;
    }
    return v;
}
} // namespace detail

namespace detail
{
// Small-side test of one cell with the operations of smallSideCandidates (CSR form): the max over its internal faces
// in ascending face order (cfList is ascending) - the same values bit for bit, so the same decision.
inline bool isSmallSideCandidate(int c, const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh,
                                 const std::vector<char>& isBl, double eps, double tau, const int* cfStart, const int* cfList)
{
    auto bl = [&](int x) { return !isBl.empty() && isBl[x]; };
    if (bl(c)) return false;
    const int nI = int(neigh.size());
    double sc = 0.0, need = 0.0;
    for (int i = cfStart[c]; i < cfStart[c + 1]; ++i)
    {
        const int f = cfList[i];
        if (f >= nI) continue;
        const int o = owner[f], n = neigh[f];
        if (bl(o) || bl(n)) continue;
        const double r = guardedRatio(vol[o], vol[n], eps);
        if (o == c)
        {
            sc = std::max(sc, r);
            if (innerGate(vol[o], vol[n], tau)) need = std::max(need, vol[n] / tau);
        }
        if (n == c)
        {
            sc = std::max(sc, r);
            if (innerGate(vol[n], vol[o], tau)) need = std::max(need, vol[o] / tau);
        }
    }
    return outerGate(sc, tau) && need > 0;
}
// The same-region faces above tau (ascending) with their R, and the largest same-region R: the face loop of
// coreState in nT parallel blocks, concatenated in block order (a max keeps the earlier value on ties, never a NaN)
inline double coreAbove(const std::vector<double>& vol, const std::vector<int>& owner, const std::vector<int>& neigh, const std::vector<char>& isBl,
                        double eps, double tau, int nT, std::vector<int>& abF, std::vector<double>& abR)
{
    nT = std::max(1, nT);
    const long nI = long(neigh.size());
    std::vector<double> mx(nT, 0.0);
    std::vector<std::vector<int>> pf(nT);
    std::vector<std::vector<double>> pr(nT);
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int t = 0; t < nT; ++t)
    {
        double m = 0;
        for (long f = long(int64_t(nI) * t / nT), e = long(int64_t(nI) * (t + 1) / nT); f < e; ++f)
        {
            const int o = owner[f], n = neigh[f];
            if (!isBl.empty() && (isBl[o] || isBl[n])) continue;
            const double r = guardedRatio(vol[o], vol[n], eps);
            m = std::max(m, r);
            if (r > tau) pf[t].push_back(int(f)), pr[t].push_back(r);
        }
        mx[t] = m;
    }
    double scMax = 0;
    abF.clear(), abR.clear();
    for (int t = 0; t < nT; ++t)
    {
        scMax = std::max(scMax, mx[t]);
        abF.insert(abF.end(), pf[t].begin(), pf[t].end()), abR.insert(abR.end(), pr[t].begin(), pr[t].end());
    }
    return scMax;
}
} // namespace detail

// movable[p] = 1: the point may move (the caller clears boundary points and every point of a prism cell).
// accept(pts, freeze): the caller's quality gate for a candidate sweep (true = keep).  When it refuses it may name the
// points that caused the refusal in 'freeze': they are frozen and the sweep is repeated without them (local rollback);
// with an empty list the whole sweep is rolled back and the step is halved.  pts is modified in place.
// topo (optional): the cell -> faces / point -> faces lists of the mesh (VolTopo); vol0 (optional): cellVolumes() of the
// mesh as passed in (saves the first sweep over all faces).
// Incremental: after a sweep moved some points, only the cells of the faces of these points get a new volume
// (cellVolumeOf: the operations of cellVolumes, bit for bit); a rolled-back sweep restores the points and these volumes
// exactly.  The scans over all faces / cells of a sweep are local as well (wave 6): the candidate list is renewed only
// for the changed cells and their face neighbours (the only cells whose test reads a changed volume), the offending
// faces are the qualifying faces of the candidates (sorted), and the same-region faces above tau are kept as a sorted
// list renewed on the faces of the changed cells; the count, the excess (summed in ascending face order, as before)
// and the decisions are those of the full scans.  The total volume stays a serial sum over all cells in cell order;
// the largest R (report only) is taken by a full scan at the start and at the end.  opt.verify: every incremental
// volume set and the kept lists are compared with full computations (self-check, tests only; throws on a difference).
template <class P, class Accept, class FL>
inline ImproveResult improveVolumeTransition(std::vector<P>& pts, const FL& faces, const std::vector<int>& owner,
                                             const std::vector<int>& neigh, int nCells, const std::vector<char>& isBl, const std::vector<char>& movableIn,
                                             const ImproveOptions& opt, Accept&& accept, const VolTopo* topo = nullptr,
                                             const std::vector<double>* vol0 = nullptr)
{
    ImproveResult res;
    const int nI = int(neigh.size()), nP = int(pts.size()), nF = int(faces.size());
    std::vector<double> vol = vol0 ? *vol0 : cellVolumes(pts, faces, owner, neigh, nCells);
    if (vol0 && opt.verify)
    {
        const std::vector<double> full = cellVolumes(pts, faces, owner, neigh, nCells);
        if (full.size() != vol.size() || (!full.empty() && std::memcmp(full.data(), vol.data(), full.size() * sizeof(double)) != 0))
            throw std::runtime_error("PM_VERIFY: the given start volumes of the volume transition differ from cellVolumes()");
    }
    const int nTh = std::max(1, std::min(opt.threads, nI / 20000 + 1));
    auto bl = [&](int c) { return !isBl.empty() && isBl[c]; };
    // the totals over all cells: serial, in cell order (as coreState)
    auto cellTotals = [&](detail::CoreState& c) {
        c.vTot = 0, c.nonPositive = 0;
        for (double v : vol) c.vTot += v, c.nonPositive += !(v > 0);
    };
    auto excessOf = [&](const std::vector<double>& r) {
        double e = 0;
        for (double x : r) e += x - opt.tau;
        return e;
    };
    detail::CoreState cur;
    std::vector<int> abF, nAbF;     // same-region faces above tau (ascending): current state / trial
    std::vector<double> abR, nAbR;  // their R
    cellTotals(cur);
    cur.scMax = detail::coreAbove(vol, owner, neigh, isBl, opt.eps, opt.tau, nTh, abF, abR);
    cur.above = long(abF.size()), cur.excess = excessOf(abR);
    res.facesAboveBefore = res.facesAboveAfter = cur.above, res.excessBefore = res.excessAfter = cur.excess;
    res.scMaxBefore = res.scMaxAfter = cur.scMax, res.vTotBefore = res.vTotAfter = cur.vTot;
    // topology lists (the caller's, or built here once)
    std::vector<int> cfS, cfL, pfL;
    std::vector<int64_t> pfS;
    VolTopo T;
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
        pmir::rowStartsPrefix(cfS, nCells); // v33.4: more than 2^31 - 1 cell -> face entries: error, no wrap
        for (int v = 0; v < nP; ++v) pfS[v + 1] += pfS[v];
        cfL.resize(cfS[nCells]), pfL.resize(std::size_t(pfS[nP]));
        std::vector<int> fc(cfS.begin(), cfS.end() - 1);
        std::vector<int64_t> fp(pfS.begin(), pfS.end() - 1);
        for (int f = 0; f < nF; ++f)
        {
            cfL[fc[owner[f]]++] = f;
            if (f < nI) cfL[fc[neigh[f]]++] = f;
            for (int v : faces[f]) pfL[std::size_t(fp[v]++)] = f;
        }
        T.cfStart = cfS.data(), T.cfList = cfL.data(), T.pfStart = pfS.data(), T.pfList = pfL.data();
    }
    // candidate list of the current state (ascending); the same list as smallSideCandidates
    std::vector<int> cand = smallSideCandidates(vol, owner, neigh, isBl, opt.eps, opt.tau, nullptr, T.cfStart, T.cfList, nTh);
    res.candidatesBefore = res.candidatesAfter = long(cand.size());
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
    std::vector<int> chFaces, aff, nCand;             // same-region faces of the changed cells; cells to test again; new list
    std::vector<double> chOld;                        // their volumes before the sweep
    std::vector<P> keepPos, wC, wS;                   // positions of the moved points before the sweep; face scratch
    auto verifyLists = [&]() {
        const std::vector<int> full = smallSideCandidates(vol, owner, neigh, isBl, opt.eps, opt.tau);
        if (full != cand) throw std::runtime_error("PM_VERIFY: incremental candidate list of the volume transition differs from a full scan");
        const detail::CoreState c = detail::coreState(vol, owner, neigh, isBl, opt.eps, opt.tau);
        if (c.above != cur.above || std::memcmp(&c.excess, &cur.excess, sizeof(double)) != 0)
            throw std::runtime_error("PM_VERIFY: incremental faces above tau of the volume transition differ from a full scan");
    };
    for (int sweep = 0; sweep < opt.sweeps && step >= opt.minStep; ++sweep)
    {
        if (opt.verify) verifyLists();
        if (cand.empty()) break;
        for (int c : cand) isCand[c] = 1;
        // every offending same-region face moves from the small candidate cell into its big neighbour: the volume to
        // transfer for R = t (t = aim x tau) is dV = (V_j - t V_i) / (1 + t); the face is shifted along its normal by step dV / A
        // the offending faces in ascending order (they are faces of candidates), then handled serially in that order
        offFaces.clear();
        for (int c : cand)
            for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
            {
                const int f = T.cfList[i];
                if (f >= nI) continue;
                const int o = owner[f], n = neigh[f];
                if (bl(o) || bl(n)) continue;
                if ((isCand[o] && innerGate(vol[o], vol[n], opt.tau)) || (isCand[n] && innerGate(vol[n], vol[o], opt.tau))) offFaces.push_back(f);
            }
        std::sort(offFaces.begin(), offFaces.end());
        offFaces.erase(std::unique(offFaces.begin(), offFaces.end()), offFaces.end());
        for (int f : offFaces)
        {
            const int o = owner[f], n = neigh[f];
            const bool oSmall = isCand[o] && innerGate(vol[o], vol[n], opt.tau), nSmall = isCand[n] && innerGate(vol[n], vol[o], opt.tau);
            (void)nSmall;
            const int i = oSmall ? o : n, j = oSmall ? n : o;
            P C, S;
            faceCentreArea(pts, faces[f], C, S);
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
        detail::CoreState nxt;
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
            for (int c : chCells) vol[c] = detail::cellVolumeOf(c, pts, faces, owner, T.cfStart, T.cfList, wC, wS);
            if (opt.verify)
            {
                const std::vector<double> full = cellVolumes(pts, faces, owner, neigh, nCells);
                for (int c = 0; c < nCells; ++c)
                    if (std::memcmp(&full[c], &vol[c], sizeof(double)) != 0)
                        throw std::runtime_error("PM_VERIFY: incremental cell volumes of the volume transition differ from cellVolumes()");
            }
            // the state after the sweep: only same-region faces of the changed cells can change their R
            cellTotals(nxt);
            chFaces.clear();
            for (int c : chCells)
                for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
                {
                    const int f = T.cfList[i];
                    if (f < nI && !bl(owner[f]) && !bl(neigh[f])) chFaces.push_back(f);
                }
            std::sort(chFaces.begin(), chFaces.end());
            chFaces.erase(std::unique(chFaces.begin(), chFaces.end()), chFaces.end());
            nAbF.clear(), nAbR.clear();
            {
                std::size_t a = 0, b = 0;
                while (a < abF.size() || b < chFaces.size())
                {
                    if (b == chFaces.size() || (a < abF.size() && abF[a] < chFaces[b])) { nAbF.push_back(abF[a]), nAbR.push_back(abR[a]), ++a; continue; }
                    const int f = chFaces[b++];
                    if (a < abF.size() && abF[a] == f) ++a; // replaced by its new value
                    const double r = guardedRatio(vol[owner[f]], vol[neigh[f]], opt.eps);
                    if (r > opt.tau) nAbF.push_back(f), nAbR.push_back(r);
                }
            }
            nxt.above = long(nAbF.size()), nxt.excess = excessOf(nAbR);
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
        abF.swap(nAbF), abR.swap(nAbR);
        // candidate list of the new state: the test of a cell reads its own volume and those of its face neighbours,
        // so only the changed cells and their face neighbours are tested again
        aff.clear();
        for (int c : chCells)
        {
            if (!cMark[c]) cMark[c] = 1, aff.push_back(c);
            for (int i = T.cfStart[c]; i < T.cfStart[c + 1]; ++i)
            {
                const int f = T.cfList[i];
                if (f >= nI) continue;
                const int o = owner[f] == c ? neigh[f] : owner[f];
                if (!cMark[o]) cMark[o] = 1, aff.push_back(o);
            }
        }
        std::sort(aff.begin(), aff.end());
        nCand.clear();
        {
            std::size_t a = 0;
            for (int c : aff)
            {
                while (a < cand.size() && cand[a] < c) nCand.push_back(cand[a++]);
                if (a < cand.size() && cand[a] == c) ++a;
                if (detail::isSmallSideCandidate(c, vol, owner, neigh, isBl, opt.eps, opt.tau, T.cfStart, T.cfList)) nCand.push_back(c);
            }
            while (a < cand.size()) nCand.push_back(cand[a++]);
        }
        for (int c : aff) cMark[c] = 0;
        cand.swap(nCand);
    }
    if (opt.verify) verifyLists();
    // the final state is the last kept one (a rolled-back sweep restores the volumes exactly): its largest R
    std::vector<int> fF;
    std::vector<double> fR;
    cur.scMax = detail::coreAbove(vol, owner, neigh, isBl, opt.eps, opt.tau, nTh, fF, fR);
    res.facesAboveAfter = cur.above, res.excessAfter = cur.excess, res.scMaxAfter = cur.scMax, res.vTotAfter = cur.vTot;
    res.candidatesAfter = long(cand.size());
    for (int c = 0; c < nCells; ++c)
        if (touched[c]) res.cells.push_back(c);
    res.volAfter.swap(vol);
    return res;
}

// ------------------------------------------------------------------ report (log lines and JSON)
// Log format (one key=value line per distribution; parsed by the GUI and the verification tools):
//   [VOLRATIO] ozet hucre=.. ortak_yuz=.. V_min=.. V_max=.. V_toplam=.. pozitif_olmayan=.. komsusuz=.. eps=.. tau=..|kapali ...
//   [VOLRATIO] olcu=R_yuz|SC_hucre kapsam=<set> n=.. p50=.. p90=.. p95=.. p99=.. p99.9=.. max=.. ort=.. tau_ustu=.. ust_1.728=.. ust_3=.. ...
//   [VOLRATIO] en_kotu sira=k hucre=.. SC=.. V=.. komsu=.. V_komsu=.. tur=core-core|BL-core|BL-BL
// R_yuz: one value per shared face.  SC_hucre: one value per cell (maximum over its face neighbours).
inline void printDist(std::FILE* f, const char* measure, const char* scope, const Dist& d)
{
    std::fprintf(f, "[VOLRATIO] olcu=%s kapsam=%s n=%ld p50=%.6g p90=%.6g p95=%.6g p99=%.6g p99.9=%.6g max=%.6g ort=%.6g tau_ustu=%ld", measure, scope, d.n,
                 d.p50, d.p90, d.p95, d.p99, d.p999, d.max, d.mean, d.above);
    static const char* nm[6] = {"1.728", "3", "5", "10", "20", "50"};
    for (int k = 0; k < 6; ++k) std::fprintf(f, " ust_%s=%ld", nm[k], d.over[k]);
    std::fprintf(f, "\n");
}
inline void printReport(std::FILE* f, const Stats& s, const char* label = "son")
{
    char tau[64];
    if (s.tau > 0) std::snprintf(tau, sizeof tau, "%.9g", s.tau);
    else std::snprintf(tau, sizeof tau, "kapali");
    std::fprintf(f, "[VOLRATIO] ozet asama=%s hucre=%d ortak_yuz=%ld V_min=%.9g V_max=%.9g V_toplam=%.12g pozitif_olmayan=%ld komsusuz=%ld eps=%.6g tau=%s "
                    "tau_ustu_yuz=%ld tau_esit_ustu_hucre=%ld SC_max=%.6g SC_max_kupkok=%.6g\n",
                 label, s.nCells, s.nShared, s.vMin, s.vMax, s.vTot, s.nNonPositive, s.nNoNeighbour, s.eps, tau, s.faceAll.above, s.cellsAtOrAbove,
                 s.cellAll.max, lengthRatioEquivalent(s.cellAll.max));
    printDist(f, "R_yuz", "tum", s.faceAll);
    for (int k = 0; k < 3; ++k) printDist(f, "R_yuz", pairName(k), s.face[k]);
    printDist(f, "SC_hucre", "tum", s.cellAll);
    printDist(f, "SC_hucre", "core", s.cellCore);
    printDist(f, "SC_hucre", "BL", s.cellBl);
    printDist(f, "SC_hucre", "core_yalniz_core_komsu", s.cellSameCore);
    for (std::size_t i = 0; i < s.worst.size(); ++i)
        std::fprintf(f, "[VOLRATIO] en_kotu sira=%zu hucre=%d SC=%.6g V=%.6g komsu=%d V_komsu=%.6g tur=%s\n", i + 1, s.worst[i].cell, s.worst[i].sc,
                     s.worst[i].v, s.worst[i].neighbour, s.worst[i].vNeighbour, pairName(s.worst[i].kind));
}
inline std::string jsonDist(const Dist& d)
{
    char b[512];
    std::snprintf(b, sizeof b, "{\"n\": %ld, \"p50\": %.17g, \"p90\": %.17g, \"p95\": %.17g, \"p99\": %.17g, \"p99_9\": %.17g, \"max\": %.17g, \"ort\": %.17g, "
                               "\"tau_ustu\": %ld, \"ust\": {\"1.728\": %ld, \"3\": %ld, \"5\": %ld, \"10\": %ld, \"20\": %ld, \"50\": %ld}}",
                  d.n, d.p50, d.p90, d.p95, d.p99, d.p999, d.max, d.mean, d.above, d.over[0], d.over[1], d.over[2], d.over[3], d.over[4], d.over[5]);
    return b;
}
inline std::string jsonReport(const Stats& s)
{
    char b[512];
    std::snprintf(b, sizeof b, "{\"hucre\": %d, \"ortak_yuz\": %ld, \"V_min\": %.17g, \"V_max\": %.17g, \"V_toplam\": %.17g, \"pozitif_olmayan\": %ld, "
                               "\"komsusuz\": %ld, \"eps\": %.17g, \"tau\": %.17g, \"tau_esit_ustu_hucre\": %ld",
                  s.nCells, s.nShared, s.vMin, s.vMax, s.vTot, s.nNonPositive, s.nNoNeighbour, s.eps, s.tau, s.cellsAtOrAbove);
    std::string o = b;
    o += ", \"R_yuz\": {\"tum\": " + jsonDist(s.faceAll);
    for (int k = 0; k < 3; ++k) o += std::string(", \"") + pairName(k) + "\": " + jsonDist(s.face[k]);
    o += "}, \"SC_hucre\": {\"tum\": " + jsonDist(s.cellAll) + ", \"core\": " + jsonDist(s.cellCore) + ", \"BL\": " + jsonDist(s.cellBl) +
         ", \"core_yalniz_core_komsu\": " + jsonDist(s.cellSameCore) + "}, \"en_kotu\": [";
    for (std::size_t i = 0; i < s.worst.size(); ++i)
    {
        std::snprintf(b, sizeof b, "%s{\"hucre\": %d, \"SC\": %.17g, \"V\": %.17g, \"komsu\": %d, \"V_komsu\": %.17g, \"tur\": \"%s\"}", i ? ", " : "",
                      s.worst[i].cell, s.worst[i].sc, s.worst[i].v, s.worst[i].neighbour, s.worst[i].vNeighbour, pairName(s.worst[i].kind));
        o += b;
    }
    return o + "]}";
}
} // namespace pmv
#endif
