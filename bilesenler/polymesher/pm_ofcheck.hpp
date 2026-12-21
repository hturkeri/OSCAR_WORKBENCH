// pm_ofcheck.hpp - OpenFOAM checkMesh geometry checks that polyMesher's own quality check did not cover, computed with
// OpenFOAM's own definitions (primitiveMeshFaceCentresAndAreas, primitiveMeshCellCentresAndVols,
// primitiveMeshTools::cellDeterminant, primitiveMesh::checkConcaveCells, polyMesh face weights), so that the numbers
// agree with 'checkMesh -allGeometry' on the written mesh:
//   - cell determinant (wellposedness)        error: cells with det < minDeterminant (OpenFOAM: 0.001)
//   - concave cells (using face planes)       error: any cell where the centre of one of its faces lies on or in
//                                             front of the plane of another of its faces (planarCosAngle 1e-6)
//   - face interpolation weight               error: faces with w = min(dO, dN) / (dO + dN) < minWeight (OpenFOAM 0.05)
//   - concave face angles                     warning only (OpenFOAM: '*There are N faces with concave angles')
// Header only, standard library only; the mesh is passed through accessors so that the host (polyMesher.cpp) and the
// stand-alone validation tool (tests/cpp/ofcheck_tool.cpp, reads a written polyMesh) use the same code.
#ifndef PM_OFCHECK_HPP
#define PM_OFCHECK_HPP

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <functional>
#include <vector>

namespace ofc
{
struct V
{
    double x = 0, y = 0, z = 0;
};
inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V operator*(double s, V a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V cross(V a, V b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline double mag(V a) { return std::sqrt(dot(a, a)); }

struct Limits
{
    double minDeterminant = 1e-3; // OpenFOAM primitiveMesh::checkCellDeterminant warnDet
    double minWeight = 0.05;      // OpenFOAM primitiveMesh::checkFaceWeight minWeight
    double planarCosAngle = 1e-6; // OpenFOAM primitiveMesh::planarCosAngle_ (concave cells)
    double maxConcaveDeg = 10;    // OpenFOAM primitiveMesh::checkFaceAngles maxDeg (warning)
};

// Coupled (cyclic) boundary face: its partner face on the other side and the rotation / translation that maps the
// partner side onto this side (x_this = R x_partner + t).  Used for the determinant (the face counts like an internal
// face) and for the face weight (neighbour cell centre = mapped cell centre across the coupling).
struct Coupled
{
    int face = -1, partner = -1;
    double R[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
    V t;
};

struct Result
{
    long nCells = 0, nFaces = 0;
    long nUnderDetermined = 0;   // det < minDeterminant
    double detMin = 1e300, detAvg = 0;
    long nConcaveCells = 0;
    long nLowWeight = 0;         // faces (internal + coupled) with weight < minWeight
    double weightMin = 1e300, weightAvg = 0;
    long nConcaveFaces = 0;      // faces with a concave angle > maxConcaveDeg (warning)
    double concaveAngleMax = 0;  // degrees
    std::vector<int> underDetermined, concaveCells, lowWeightFaces; // ids (filled when wantLists)
    std::vector<float> concaveSeverity; // per concave cell (wantLists): largest (pC . fN) over its face pairs (> -planarCosAngle)
    long errors() const { return nUnderDetermined + nConcaveCells + nLowWeight; }
};

// fv(f, out): vertex ids of face f.  pts: point coordinates (any type with .x .y .z).  owner / neigh: per face (neigh
// only for the first nInternal faces).  'run' calls 'par(n, fn)' for the loops over faces / cells: fn(begin, end) must
// be called for disjoint ranges covering [0, n) (serial: par = [](long n, auto fn) { fn(0, n); }).
template <class PT, class FV, class PAR>
Result check(const std::vector<PT>& pts, long nFaces, long nInternal, long nCells, FV fv, const int* owner, const int* neigh,
             const std::vector<Coupled>& coupled, const Limits& L, PAR par, bool wantLists = false)
{
    Result R;
    R.nCells = nCells, R.nFaces = nFaces;
    auto P = [&](int i) { return V{pts[size_t(i)].x, pts[size_t(i)].y, pts[size_t(i)].z}; };
    // ---- face centres and area vectors: primitiveMeshFaceCentresAndAreas
    const size_t nFs = size_t(nFaces), nCs = size_t(nCells);
    std::vector<V> fC(nFs), fA(nFs);
    std::vector<double> concAng(nFs, 0.0);
    par(nFaces, [&](long f0, long f1) {
        std::vector<int> f;
        for (long fi = f0; fi < f1; ++fi)
        {
            fv(fi, f);
            const size_t n = f.size();
            if (n == 3)
            {
                fC[size_t(fi)] = (1.0 / 3.0) * (P(f[0]) + P(f[1]) + P(f[2]));
                fA[size_t(fi)] = 0.5 * cross(P(f[1]) - P(f[0]), P(f[2]) - P(f[0]));
            }
            else
            {
                V c0 = P(f[0]);
                for (size_t i = 1; i < n; ++i) c0 = c0 + P(f[i]);
                c0 = (1.0 / double(n)) * c0;
                V sumN, sumAc;
                double sumA = 0;
                for (size_t i = 0; i < n; ++i)
                {
                    const V a = P(f[i]), b = P(f[i + 1 < n ? i + 1 : 0]);
                    const V c = a + b + c0, nn = cross(b - a, c0 - a);
                    const double am = mag(nn);
                    sumN = sumN + nn, sumA += am, sumAc = sumAc + am * c;
                }
                if (sumA < 1e-150) fC[size_t(fi)] = c0, fA[size_t(fi)] = V{};
                else fC[size_t(fi)] = (1.0 / 3.0) * ((1.0 / sumA) * sumAc), fA[size_t(fi)] = 0.5 * sumN;
            }
            // concave angle between consecutive edges (primitiveMesh::checkFaceAngles): the largest angle by which an
            // edge turns the wrong way (against the face normal)
            const double mA = mag(fA[size_t(fi)]);
            if (mA > 0 && n > 3)
            {
                const V nrm = (1.0 / mA) * fA[size_t(fi)];
                V ePrev = P(f[0]) - P(f[n - 1]);
                double eL = mag(ePrev);
                if (eL > 0) ePrev = (1.0 / eL) * ePrev;
                double worst = 0;
                for (size_t i = 0; i < n; ++i)
                {
                    V e = P(f[i + 1 < n ? i + 1 : 0]) - P(f[i]);
                    const double el = mag(e);
                    if (el > 1e-300)
                    {
                        e = (1.0 / el) * e;
                        const V edgeNormal = cross(ePrev, e);
                        if (dot(edgeNormal, nrm) < 1e-300) // concave at vertex i
                        {
                            const double s = mag(edgeNormal); // sin of the turning angle
                            const double ang = std::asin(std::min(1.0, s)) * 180.0 / 3.14159265358979323846;
                            worst = std::max(worst, ang);
                        }
                        ePrev = e;
                    }
                }
                concAng[size_t(fi)] = worst;
            }
        }
    });
    // ---- cell centres and volumes: primitiveMeshCellCentresAndVols
    std::vector<V> cEst(nCs), cC(nCs);
    std::vector<double> vol(nCs, 0.0);
    std::vector<int> nCF(nCs, 0);
    for (long f = 0; f < nFaces; ++f)
    {
        cEst[size_t(owner[f])] = cEst[size_t(owner[f])] + fC[size_t(f)], ++nCF[size_t(owner[f])];
        if (f < nInternal) cEst[size_t(neigh[f])] = cEst[size_t(neigh[f])] + fC[size_t(f)], ++nCF[size_t(neigh[f])];
    }
    for (long c = 0; c < nCells; ++c) cEst[size_t(c)] = (1.0 / std::max(1, nCF[size_t(c)])) * cEst[size_t(c)];
    for (long f = 0; f < nFaces; ++f)
    {
        const int o = owner[f];
        const double p3o = dot(fA[size_t(f)], fC[size_t(f)] - cEst[size_t(o)]);
        cC[size_t(o)] = cC[size_t(o)] + p3o * (0.75 * fC[size_t(f)] + 0.25 * cEst[size_t(o)]), vol[size_t(o)] += p3o;
        if (f < nInternal)
        {
            const int n = neigh[f];
            const double p3n = dot(fA[size_t(f)], cEst[size_t(n)] - fC[size_t(f)]);
            cC[size_t(n)] = cC[size_t(n)] + p3n * (0.75 * fC[size_t(f)] + 0.25 * cEst[size_t(n)]), vol[size_t(n)] += p3n;
        }
    }
    for (long c = 0; c < nCells; ++c)
        cC[size_t(c)] = std::abs(vol[size_t(c)]) > 1e-300 ? (1.0 / vol[size_t(c)]) * cC[size_t(c)] : cEst[size_t(c)];
    // ---- per-cell face lists (CSR)
    std::vector<long> cs(nCs + 1, 0);
    for (long c = 0; c < nCells; ++c) cs[size_t(c) + 1] = cs[size_t(c)] + nCF[size_t(c)];
    std::vector<int> cf(static_cast<size_t>(cs[nCs]));
    {
        std::vector<long> fill(cs.begin(), cs.end() - 1);
        for (long f = 0; f < nFaces; ++f)
        {
            cf[size_t(fill[size_t(owner[f])]++)] = int(f);
            if (f < nInternal) cf[size_t(fill[size_t(neigh[f])]++)] = int(f);
        }
    }
    std::vector<char> internalOrCoupled(nFs, 0);
    for (long f = 0; f < nInternal; ++f) internalOrCoupled[size_t(f)] = 1;
    for (const Coupled& k : coupled)
        if (k.face >= 0 && k.face < nFaces) internalOrCoupled[size_t(k.face)] = 1;
    // ---- determinant and concave cells, per cell
    std::vector<double> det(nCs, 0.0);
    std::vector<char> conc(nCs, 0);
    std::vector<float> sev(wantLists ? nCs : 0, 0.f);
    par(nCells, [&](long c0, long c1) {
        for (long c = c0; c < c1; ++c)
        {
            const long b = cs[size_t(c)], e = cs[size_t(c) + 1];
            double avgArea = 0;
            int nIntF = 0;
            for (long i = b; i < e; ++i)
                if (internalOrCoupled[size_t(cf[size_t(i)])]) avgArea += mag(fA[size_t(cf[size_t(i)])]), ++nIntF;
            if (nIntF == 0 || avgArea < 1e-150) det[size_t(c)] = 0;
            else
            {
                avgArea /= nIntF;
                double t[6] = {0, 0, 0, 0, 0, 0}; // xx xy xz yy yz zz
                for (long i = b; i < e; ++i)
                {
                    const int f = cf[size_t(i)];
                    if (!internalOrCoupled[size_t(f)]) continue;
                    const V a = (1.0 / avgArea) * fA[size_t(f)];
                    t[0] += a.x * a.x, t[1] += a.x * a.y, t[2] += a.x * a.z, t[3] += a.y * a.y, t[4] += a.y * a.z, t[5] += a.z * a.z;
                }
                const double d = t[0] * (t[3] * t[5] - t[4] * t[4]) - t[1] * (t[1] * t[5] - t[4] * t[2]) + t[2] * (t[1] * t[4] - t[3] * t[2]);
                det[size_t(c)] = std::abs(d) / 8.0; // OpenFOAM: a unit cube (6 internal faces) gives 1
            }
            bool concave = false;
            double worstDot = -1;
            for (long i = b; i < e && (!concave || wantLists); ++i)
            {
                const int fI = cf[size_t(i)];
                V fN = fA[size_t(fI)];
                const double m = mag(fN);
                fN = (1.0 / std::max(m, 1e-300)) * fN;
                if (owner[fI] != c) fN = -1.0 * fN;
                for (long j = b; j < e; ++j)
                {
                    if (j == i) continue;
                    V pC = fC[size_t(cf[size_t(j)])] - fC[size_t(fI)];
                    const double l = mag(pC);
                    pC = (1.0 / std::max(l, 1e-300)) * pC;
                    const double dd = dot(pC, fN);
                    worstDot = std::max(worstDot, dd);
                    if (dd > -L.planarCosAngle)
                    {
                        concave = true;
                        if (!wantLists) break;
                    }
                }
            }
            conc[size_t(c)] = concave;
            if (wantLists) sev[size_t(c)] = float(worstDot);
        }
    });
    double detSum = 0;
    for (long c = 0; c < nCells; ++c)
    {
        R.detMin = std::min(R.detMin, det[size_t(c)]), detSum += det[size_t(c)];
        if (det[size_t(c)] < L.minDeterminant)
        {
            ++R.nUnderDetermined;
            if (wantLists) R.underDetermined.push_back(int(c));
        }
        if (conc[size_t(c)])
        {
            ++R.nConcaveCells;
            if (wantLists) R.concaveCells.push_back(int(c)), R.concaveSeverity.push_back(sev[size_t(c)]);
        }
    }
    R.detAvg = nCells ? detSum / double(nCells) : 0;
    // ---- face interpolation weights: internal faces, then coupled faces with the mapped neighbour centre
    double wSum = 0;
    long wN = 0;
    auto weightOf = [&](long f, V nbrCentre) {
        const double dOwn = std::abs(dot(fA[size_t(f)], fC[size_t(f)] - cC[size_t(owner[f])]));
        const double dNei = std::abs(dot(fA[size_t(f)], nbrCentre - fC[size_t(f)]));
        return std::min(dNei, dOwn) / (dNei + dOwn + 1e-300);
    };
    auto addW = [&](long f, double w) {
        R.weightMin = std::min(R.weightMin, w), wSum += w, ++wN;
        if (w < L.minWeight)
        {
            ++R.nLowWeight;
            if (wantLists) R.lowWeightFaces.push_back(int(f));
        }
    };
    for (long f = 0; f < nInternal; ++f) addW(f, weightOf(f, cC[size_t(neigh[f])]));
    for (const Coupled& k : coupled)
    {
        if (k.face < 0 || k.partner < 0) continue;
        const V c = cC[size_t(owner[k.partner])];
        const V m{k.R[0][0] * c.x + k.R[0][1] * c.y + k.R[0][2] * c.z + k.t.x, k.R[1][0] * c.x + k.R[1][1] * c.y + k.R[1][2] * c.z + k.t.y,
                  k.R[2][0] * c.x + k.R[2][1] * c.y + k.R[2][2] * c.z + k.t.z};
        addW(k.face, weightOf(k.face, m));
    }
    R.weightAvg = wN ? wSum / double(wN) : 0;
    if (R.weightMin > 1e299) R.weightMin = 0;
    for (long f = 0; f < nFaces; ++f)
    {
        R.concaveAngleMax = std::max(R.concaveAngleMax, concAng[size_t(f)]);
        R.nConcaveFaces += concAng[size_t(f)] > L.maxConcaveDeg;
    }
    return R;
}
} // namespace ofc

#endif
