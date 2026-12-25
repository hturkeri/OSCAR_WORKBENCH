// pm_dual.hpp - tet -> polyhedral dual conversion rules and topological cleanup of polyMesher (header only, no
// dependencies beyond the C++ standard library).  Description, justification and measurements:
// docs/tet_poly_donusum.md.  Tests: tests/cpp/dual_tests.cpp.
//
// Every threshold here is configurable (Settings, cfg keywords of the same name).  The values marked "local rule"
// were given by the product owner from published documentation as the rule of ONE branch; they are defaults, not a
// claim that this code behaves like any other software.  Everything else is a project decision of polyMesher.
//
// Units: lengths are in the unit of the geometry file.  Every comparison is between quantities of the same
// dimension built from the mesh itself, so that a model in mm and the same model in m take the same decisions.
//
// Contents
//   1  vectors
//   2  settings + cfg keywords
//   3  tetrahedron: D, circumcentre (closed form + independent linear solve), degeneracy trigger, size / shape
//      distortion, triangle circumcentre, side tests, centre selection, the 24 centroid sub-tets
//   4  polygon: area vector, fan area, centre with signed fan weights
//   5  candidate rules: short edges, small faces
//   6  smoothing formulas: sampled target search, perturbation generator, BL path interpolation, normal projection
//   7  Work: an editable polyhedral mesh with local geometry, the local distortion measure J = 1 - orthogonal
//      quality, the atomic point-merge operation with rollback, candidate selection and the cleanup / smoothing
//      drivers
//   8  split piece guard: degenerate piece of a reflex edge split (buildDual safety net)
#ifndef PM_DUAL_HPP
#define PM_DUAL_HPP

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace pmd
{
// ============================================================================================== 1. vectors
struct V3
{
    double x = 0, y = 0, z = 0;
};
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator*(double s, V3 a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline double norm2(V3 a) { return dot(a, a); }
inline double norm(V3 a) { return std::sqrt(dot(a, a)); }
// scalar triple product [(v-u) x (w-u)] . (x-u): > 0 when x lies on the side the normal of (u, v, w) points to
inline double side(V3 u, V3 v, V3 w, V3 x) { return dot(cross(v - u, w - u), x - u); }

// ============================================================================================== 2. settings
struct Settings
{
    // ---- dual point of a tet
    int centreMode = 0;                    // dualCentre blend (0) | staged (1)
    double degenerate = 1.3888858201e-26;  // dualDegenerate: D^2 <= value * m^3 -> degenerate branch (local rule)
    double sizeTriangle = 0.98;            // dualSizeTriangle: S_size above this -> triangle branch (staged; local rule value)
    double sizeCentroid = 0.99;            // dualSizeCentroid: S_size above this -> centroid (staged; local rule value)
    double safeZone = 0.04;                // dualSafeZone: smallest barycentric coordinate of a dual point
    bool verify = true;                    // dualVerify: topology check of the dual against the tets (report only)
    bool ringReport = true;                // dualRingReport: dual-point / face-warp statistics by distance from the BL cap
    // ---- face centre
    bool signedCentre = false;             // faceCentre openfoam (unsigned fan weights) | signed
    // ---- short-edge merging
    bool edgeMerge = true;                 // edgeMerge on | off
    double edgeRatio = 20;                 // edgeMergeRatio R0
    double edgeMinLength = 0;              // edgeMergeMinLength h_min (0 = off), geometry units
    // ---- small faces
    bool smallFace = true;                 // smallFace on | off
    bool cleanupPartial = true;            // cleanupPartial on (default) | off: a rejected cleanup is redone without the operations around the cells it made worse
    double faceMinArea = -1;               // smallFaceMinArea A_lim (< 0: sliver scale 1e-8 L_min^2 / N)
    double sliverCount = 1;                // smallFaceSliverCount N of the sliver scale
    double faceCellFraction = 1e-3;        // smallFaceCellFraction f_c
    double faceMaxRatio = 1e3;             // smallFaceMaxRatio R_f
    double faceGamma = 20;                 // smallFaceGamma gamma (the factors 10 and 5 of the rule multiply it)
    double faceNeighbourFraction = 1e-3;   // smallFaceNeighbourFraction f_n
    // ---- gates of both cleanup operations
    double cleanupMinQuality = 0.2;        // cleanupMinQuality: a merge may not leave a cell below this unless it was worse before
    int cleanupPasses = 2;                 // cleanupPasses
    // ---- smoothing
    bool smoothTarget = true;              // smoothTarget on | off (ten-sample target search)
    bool smoothPerturb = true;             // smoothPerturb on | off
    double smoothQuality = 0.25;           // smoothQuality: cells whose orthogonal quality is below this are selected
    double smoothMinFlat = 0.75;           // smoothMinFlat: a move may not leave a face less flat than min(before, this)
    bool smoothLayerPoints = true;         // smoothLayerPoints: layer points above the wall may be moved by (a), (b)
    int smoothPasses = 10;                 // smoothPasses
    double perturbK = 4;                   // smoothPerturbK: delta = min(d_mean / K, d_min / 4)
    int perturbTries = 4;                  // smoothPerturbTries: candidates per node and pass
    long perturbSeed = 1;                  // smoothPerturbSeed: start value of the generator
    bool blPath = false;                   // layerPathCorrect on | off
    bool blTransition = false;             // layerTransitionProject on | off
    double blBad = 0.99;                   // layerDistortionLimit: distortion J above this triggers the two BL corrections
    double blTangent = 0.15;               // layerTangentLimit: n_f . d_unit below this -> boundary branch candidate
};

// reads one cfg keyword; false: not a keyword of this module.  Throws std::runtime_error on a bad value.
inline bool readKey(const std::string& key, std::istringstream& s, Settings& c)
{
    auto num = [&]() {
        double v;
        if (!(s >> v) || !std::isfinite(v)) throw std::runtime_error(key + ": number expected");
        return v;
    };
    auto onOff = [&]() {
        std::string v;
        s >> v;
        if (v != "on" && v != "off") throw std::runtime_error(key + ": on | off");
        return v == "on";
    };
    auto pos = [&](double v, bool zeroOk = false) {
        if (!(v > 0 || (zeroOk && v == 0))) throw std::runtime_error(key + ": must be " + (zeroOk ? ">= 0" : "> 0"));
        return v;
    };
    if (key == "dualCentre")
    {
        std::string v;
        s >> v;
        if (v != "blend" && v != "staged") throw std::runtime_error("dualCentre: blend | staged");
        c.centreMode = v == "staged";
    }
    else if (key == "dualDegenerate") c.degenerate = pos(num(), true);
    else if (key == "dualSizeTriangle") c.sizeTriangle = num();
    else if (key == "dualSizeCentroid") c.sizeCentroid = num();
    else if (key == "dualSafeZone")
    {
        c.safeZone = num();
        if (!(c.safeZone >= 0 && c.safeZone < 0.25)) throw std::runtime_error("dualSafeZone: 0 <= value < 0.25");
    }
    else if (key == "dualVerify") c.verify = onOff();
    else if (key == "cleanupPartial") c.cleanupPartial = onOff();
    else if (key == "dualRingReport") c.ringReport = onOff();
    else if (key == "faceCentre")
    {
        std::string v;
        s >> v;
        if (v != "openfoam" && v != "signed") throw std::runtime_error("faceCentre: openfoam | signed");
        c.signedCentre = v == "signed";
    }
    else if (key == "edgeMerge") c.edgeMerge = onOff();
    else if (key == "edgeMergeRatio") c.edgeRatio = pos(num());
    else if (key == "edgeMergeMinLength") c.edgeMinLength = pos(num(), true);
    else if (key == "smallFace") c.smallFace = onOff();
    else if (key == "smallFaceMinArea") c.faceMinArea = num();
    else if (key == "smallFaceSliverCount") c.sliverCount = num();
    else if (key == "smallFaceCellFraction") c.faceCellFraction = pos(num(), true);
    else if (key == "smallFaceMaxRatio") c.faceMaxRatio = pos(num());
    else if (key == "smallFaceGamma") c.faceGamma = pos(num(), true);
    else if (key == "smallFaceNeighbourFraction") c.faceNeighbourFraction = pos(num(), true);
    else if (key == "cleanupMinQuality") c.cleanupMinQuality = num();
    else if (key == "cleanupPasses") c.cleanupPasses = int(pos(num(), true));
    else if (key == "smoothTarget") c.smoothTarget = onOff();
    else if (key == "smoothPerturb") c.smoothPerturb = onOff();
    else if (key == "smoothQuality") c.smoothQuality = num();
    else if (key == "smoothLayerPoints") c.smoothLayerPoints = onOff();
    else if (key == "smoothMinFlat") c.smoothMinFlat = num();
    else if (key == "smoothPasses") c.smoothPasses = int(pos(num(), true));
    else if (key == "smoothPerturbK") c.perturbK = pos(num());
    else if (key == "smoothPerturbTries") c.perturbTries = int(pos(num(), true));
    else if (key == "smoothPerturbSeed") c.perturbSeed = long(pos(num(), true));
    else if (key == "layerPathCorrect") c.blPath = onOff();
    else if (key == "layerTransitionProject") c.blTransition = onOff();
    else if (key == "layerDistortionLimit") c.blBad = num();
    else if (key == "layerTangentLimit") c.blTangent = num();
    else return false;
    return true;
}

// ============================================================================================== 3. tetrahedron
// Vertex order: (p0, p1, p2, p3) is POSITIVE when D = a . (b x c) > 0 with a = p1 - p0, b = p2 - p0, c = p3 - p0
// (p3 lies on the side of the triangle (p0, p1, p2) its right-hand normal points to).  V_s = D / 6 is the signed
// volume.  polyMesher stores every tet in this order (the tet stage reorders and verifies).
struct TetBase
{
    V3 a, b, c;
    double D = 0;
};
inline TetBase tetBase(V3 p0, V3 p1, V3 p2, V3 p3)
{
    TetBase t;
    t.a = p1 - p0, t.b = p2 - p0, t.c = p3 - p0;
    t.D = dot(t.a, cross(t.b, t.c));
    return t;
}
// mean squared edge length over the three edges at p0 (scale of the degeneracy trigger)
inline double tetM3(const TetBase& t) { return (norm2(t.a) + norm2(t.b) + norm2(t.c)) / 3.0; }
// Degeneracy trigger (local rule): D^2 <= k m^3, m = (|a|^2 + |b|^2 + |c|^2) / 3.  Both sides are length^6: the
// decision does not depend on the unit.  It is a trigger for the degenerate branch only, not a guarantee that a
// tet passing it is numerically safe (the centre selection checks its result separately).
inline bool tetDegenerate(const TetBase& t, double k = 1.3888858201e-26)
{
    const double m = tetM3(t);
    return !(t.D * t.D > k * m * m * m);
}
// circumcentre, closed form: o = p0 + [|a|^2 (b x c) + |b|^2 (c x a) + |c|^2 (a x b)] / (2 D).  D != 0 required.
// The circumcentre may lie outside the tet.
inline V3 circumcentre(V3 p0, const TetBase& t)
{
    return p0 + (1.0 / (2.0 * t.D)) * (norm2(t.a) * cross(t.b, t.c) + norm2(t.b) * cross(t.c, t.a) + norm2(t.c) * cross(t.a, t.b));
}
// The same point from the linear system 2 [a^T; b^T; c^T] (o - p0) = [|a|^2, |b|^2, |c|^2]^T, solved by Gaussian
// elimination with partial pivoting (independent of the closed form; used as its cross-check).  false: singular.
inline bool circumcentreLinear(V3 p0, const TetBase& t, V3& o)
{
    double M[3][4] = {{2 * t.a.x, 2 * t.a.y, 2 * t.a.z, norm2(t.a)}, {2 * t.b.x, 2 * t.b.y, 2 * t.b.z, norm2(t.b)}, {2 * t.c.x, 2 * t.c.y, 2 * t.c.z, norm2(t.c)}};
    for (int i = 0; i < 3; ++i)
    {
        int p = i;
        for (int r = i + 1; r < 3; ++r)
            if (std::abs(M[r][i]) > std::abs(M[p][i])) p = r;
        if (M[p][i] == 0) return false;
        if (p != i)
            for (int k = 0; k < 4; ++k) std::swap(M[i][k], M[p][k]);
        for (int r = i + 1; r < 3; ++r)
        {
            const double f = M[r][i] / M[i][i];
            for (int k = i; k < 4; ++k) M[r][k] -= f * M[i][k];
        }
    }
    double x[3];
    for (int i = 2; i >= 0; --i)
    {
        double s = M[i][3];
        for (int k = i + 1; k < 3; ++k) s -= M[i][k] * x[k];
        x[i] = s / M[i][i];
    }
    o = p0 + V3{x[0], x[1], x[2]};
    return std::isfinite(x[0]) && std::isfinite(x[1]) && std::isfinite(x[2]);
}
// Size distortion S_size = 1 - V_s / V_ideal, V_ideal = 8 / (9 sqrt 3) R^3 (volume of the regular tet with the same
// circumradius R).  0 for the regular tet, tends to 1 as the volume collapses.  SMALLER IS BETTER.  Branches:
//   0 normal        q = V_s / V_ideal >= 0:  S = 1 - q
//   1 negative      q < 0 (inverted tet):    q' = min(q, -2.220446049250313e-13), S = 1 - q' (> 1; never clipped
//                                            into [0, 1]: an inverted tet stays visible as S > 1)   (local rule)
//   2 degenerate    D = 0 or R not finite:   S = 1 (the ratio is 0 by definition; reported separately)
constexpr double kIdealTet = 0.5132002392796673; // 8 / (9 sqrt 3)
constexpr double kNegRatio = -2.220446049250313e-13;
inline double sizeDistortionFromRatio(double q, int* branch = nullptr)
{
    if (!std::isfinite(q))
    {
        if (branch) *branch = 2;
        return 1.0;
    }
    if (q < 0)
    {
        if (branch) *branch = 1;
        return 1.0 - std::min(q, kNegRatio);
    }
    if (branch) *branch = 0;
    return 1.0 - q;
}
inline double tetSizeDistortion(V3 p0, V3 p1, V3 p2, V3 p3, int* branch = nullptr)
{
    const TetBase t = tetBase(p0, p1, p2, p3);
    if (t.D == 0) return sizeDistortionFromRatio(std::numeric_limits<double>::quiet_NaN(), branch);
    const double R = norm(circumcentre(p0, t) - p0);
    return sizeDistortionFromRatio((t.D / 6.0) / (kIdealTet * R * R * R), branch);
}
// Shape distortion S_shape = 1 - 6 sqrt 2 V_s / m6^(3/2), m6 = mean squared length of the six edges.  0 for the
// regular tet, 1 for zero volume, > 1 for an inverted tet (not clipped).  SMALLER IS BETTER.
inline double tetShapeDistortion(V3 p0, V3 p1, V3 p2, V3 p3)
{
    const TetBase t = tetBase(p0, p1, p2, p3);
    const double m6 = (norm2(t.a) + norm2(t.b) + norm2(t.c) + norm2(p2 - p1) + norm2(p3 - p1) + norm2(p3 - p2)) / 6.0;
    if (!(m6 > 0)) return 1.0;
    return 1.0 - 6.0 * std::sqrt(2.0) * (t.D / 6.0) / (m6 * std::sqrt(m6));
}
// circumcentre of the triangle (u, v, w): a = v - u, b = w - u, n = a x b,
// o_f = u + [|a|^2 (b x n) + |b|^2 (n x a)] / (2 |n|^2).  false: zero area (|n|^2 <= 1e-28 (|a|^2 |b|^2), a
// dimensionless sin^2 test).
inline bool triCircumcentre(V3 u, V3 v, V3 w, V3& o)
{
    const V3 a = v - u, b = w - u, n = cross(a, b);
    const double n2 = norm2(n);
    if (!(n2 > 1e-28 * norm2(a) * norm2(b))) return false;
    o = u + (1.0 / (2.0 * n2)) * (norm2(a) * cross(b, n) + norm2(b) * cross(n, a));
    return true;
}
// Suitability of a triangle centre x for the triangle (u, v, w) of a tet whose fourth vertex is z: x must lie
// strictly on the inner side of the three planes through one triangle edge and z (side tests by scalar triple
// products, compared with the third triangle vertex), with a relative margin 'tol' of the triangle's own value.
inline bool triCentreSuitable(V3 u, V3 v, V3 w, V3 z, V3 x, double tol = 0.0)
{
    const V3 q[3] = {u, v, w};
    for (int i = 0; i < 3; ++i)
    {
        const V3 e0 = q[i], e1 = q[(i + 1) % 3], third = q[(i + 2) % 3];
        const double ref = side(e0, e1, z, third), val = side(e0, e1, z, x);
        if (ref == 0) return false;
        if (!(val / ref > tol)) return false;
    }
    return true;
}
// barycentric coordinates of x in the tet (needs D != 0)
inline std::array<double, 4> barycentric(V3 p0, V3 p1, V3 p2, V3 p3, V3 x)
{
    const double D = side(p0, p1, p2, p3);
    return {side(x, p1, p2, p3) / D, side(p0, x, p2, p3) / D, side(p0, p1, x, p3) / D, side(p0, p1, p2, x) / D};
}

// Dual point of a tet.  branch:
enum CentreBranch
{
    C_CIRCUM = 0,   // circumcentre used as it is
    C_BLEND = 1,    // (blend mode) circumcentre pulled towards the centroid into the safe zone, or a repair blend
    C_CENTROID = 2, // centroid: requested by the caller (alphaMax = 0), or size distortion above sizeCentroid (staged)
    C_DEGEN = 3,    // degenerate trigger D^2 <= k m^3 (or D <= 0): centroid, reported separately
    C_TRIANGLE = 4, // (staged) circumcentre of the chosen triangle, pulled into the safe zone
    C_EDGE = 5,     // (staged) midpoint of the longest edge of the chosen triangle, pulled into the safe zone
    C_NBRANCH = 6
};
// Staged selection (project decision, 'dualCentre staged'):
//   1. D <= 0 or the degeneracy trigger                       -> centroid               (C_DEGEN)
//   2. S_size > sizeCentroid                                   -> centroid               (C_CENTROID)
//   3. circumcentre inside the safe zone (every barycentric coordinate >= beta) and S_size <= sizeTriangle
//                                                              -> circumcentre           (C_CIRCUM)
//   4. otherwise the triangle opposite the smallest barycentric coordinate of the circumcentre (the face the
//      circumcentre left the tet through; for a circumcentre still inside: the face it is nearest to) is chosen:
//      its circumcentre if that passes triCentreSuitable                                  (C_TRIANGLE)
//      else the midpoint of its longest edge                                              (C_EDGE)
//      Both lie on the tet boundary; a dual point there would give zero-length dual edges, so the point is pulled
//      towards the centroid until its smallest barycentric coordinate is beta.
// alphaMax < 1 (quality repair of the caller) blends the selected point towards the centroid in every mode.
inline V3 tetCentreStaged(V3 p0, V3 p1, V3 p2, V3 p3, const Settings& s, double alphaMax, int* branch = nullptr)
{
    const V3 cen = 0.25 * (p0 + p1 + p2 + p3);
    auto ret = [&](V3 x, int b) {
        if (branch) *branch = b;
        return x;
    };
    if (alphaMax <= 0) return ret(cen, C_CENTROID);
    const TetBase t = tetBase(p0, p1, p2, p3);
    if (!(t.D > 0) || tetDegenerate(t, s.degenerate)) return ret(cen, C_DEGEN);
    const V3 cc = circumcentre(p0, t);
    const double R = norm(cc - p0);
    const double S = sizeDistortionFromRatio((t.D / 6.0) / (kIdealTet * R * R * R));
    if (!(S <= s.sizeCentroid)) return ret(cen, C_CENTROID);
    const V3 v[4] = {p0, p1, p2, p3};
    auto pull = [&](V3 x) { // towards the centroid until the smallest barycentric coordinate is beta
        const auto l = barycentric(p0, p1, p2, p3, x);
        double al = 1;
        for (double li : l)
            if (li < s.safeZone) al = std::min(al, (0.25 - s.safeZone) / (0.25 - li));
        return cen + al * (x - cen);
    };
    const auto lam = barycentric(p0, p1, p2, p3, cc);
    int imin = 0;
    for (int i = 1; i < 4; ++i)
        if (lam[i] < lam[imin]) imin = i;
    V3 x;
    int b;
    if (lam[imin] >= s.safeZone && S <= s.sizeTriangle) x = cc, b = C_CIRCUM;
    else
    {
        V3 q[3];
        for (int i = 0, k = 0; i < 4; ++i)
            if (i != imin) q[k++] = v[i];
        V3 of;
        if (triCircumcentre(q[0], q[1], q[2], of) && triCentreSuitable(q[0], q[1], q[2], v[imin], of)) x = pull(of), b = C_TRIANGLE;
        else
        {
            int e = 0;
            double best = -1;
            for (int i = 0; i < 3; ++i)
            {
                const double l2 = norm2(q[(i + 1) % 3] - q[i]);
                if (l2 > best) best = l2, e = i;
            }
            x = pull(0.5 * (q[e] + q[(e + 1) % 3])), b = C_EDGE;
        }
    }
    if (alphaMax < 1) x = cen + alphaMax * (x - cen);
    return ret(x, b);
}
// The 24 centroid sub-tets of a tet (vertex, edge midpoint, face centroid, tet centroid): each has volume V / 24;
// the 6 sub-tets at one vertex are that vertex's sub-region of the tet in the barycentric dual (V / 4).
// Returns the signed volumes, ordered vertex by vertex (6 per vertex).
inline std::array<double, 24> subTetVolumes(V3 p0, V3 p1, V3 p2, V3 p3)
{
    const V3 v[4] = {p0, p1, p2, p3};
    const V3 g = 0.25 * (p0 + p1 + p2 + p3);
    const double sgn = side(p0, p1, p2, p3) >= 0 ? 1.0 : -1.0;
    std::array<double, 24> out{};
    int n = 0;
    for (int i = 0; i < 4; ++i)
        for (int j = 0; j < 4; ++j)
        {
            if (j == i) continue;
            for (int k = 0; k < 4; ++k)
            {
                if (k == i || k == j) continue;
                const int l = 6 - i - j - k;
                // sub-tet (v_i, midpoint of edge ij, centroid of face ijk, g); orientation follows the parity of (i,j,k,l)
                const V3 m = 0.5 * (v[i] + v[j]), f = (1.0 / 3.0) * (v[i] + v[j] + v[k]);
                int perm[4] = {i, j, k, l}, inv = 0;
                for (int a = 0; a < 4; ++a)
                    for (int b = a + 1; b < 4; ++b) inv += perm[a] > perm[b];
                out[n++] = sgn * (inv % 2 ? -1.0 : 1.0) * side(v[i], m, f, g) / 6.0;
            }
        }
    return out;
}

// ============================================================================================== 4. polygon
// area vector A = 1/2 sum p_i x p_(i+1) (independent of the origin for a closed polygon; computed about p_0)
inline V3 polyAreaVector(const std::vector<V3>& p)
{
    V3 s;
    for (size_t i = 1; i + 1 < p.size(); ++i) s = s + cross(p[i] - p[0], p[i + 1] - p[0]);
    return 0.5 * s;
}
// sum of the fan triangle areas about r; equals |A| only for a planar polygon that is star-shaped about r
inline double polyFanArea(const std::vector<V3>& p, V3 r)
{
    double s = 0;
    for (size_t i = 0; i < p.size(); ++i) s += 0.5 * norm(cross(p[i] - r, p[(i + 1) % p.size()] - r));
    return s;
}
inline V3 polyVertexMean(const std::vector<V3>& p)
{
    V3 s;
    for (auto& x : p) s = s + x;
    return (1.0 / double(p.size())) * s;
}
// Face centre with SIGNED fan weights about r: w_i = (p_i - r) x (p_(i+1) - r), W = sum w_i,
// alpha_i = +|w_i| if w_i . W >= 0 else -|w_i|, t_i = (r + p_i + p_(i+1)) / 3, c = sum alpha_i t_i / sum alpha_i.
// For a planar polygon this is the exact centroid for ANY r, also when the polygon is concave (fan triangles that
// fold back get negative weight).  Fallback to r when |sum alpha_i| <= tol * sum |alpha_i| (default tol 1e-12:
// a dimensionless ratio, the same in every unit).  usedFallback reports the branch; nNegative the folded triangles.
inline V3 polyCentreSigned(const std::vector<V3>& p, V3 r, bool* usedFallback = nullptr, int* nNegative = nullptr, double tol = 1e-12)
{
    const size_t n = p.size();
    V3 W;
    for (size_t i = 0; i < n; ++i) W = W + cross(p[i] - r, p[(i + 1) % n] - r);
    V3 num;
    double den = 0, absSum = 0;
    int neg = 0;
    for (size_t i = 0; i < n; ++i)
    {
        const V3 w = cross(p[i] - r, p[(i + 1) % n] - r);
        const double m = norm(w), al = dot(w, W) >= 0 ? m : -m;
        neg += al < 0;
        den += al, absSum += m;
        num = num + (al / 3.0) * (r + p[i] + p[(i + 1) % n]);
    }
    if (nNegative) *nNegative = neg;
    const bool fb = !(std::abs(den) > tol * absSum) || !(absSum > 0);
    if (usedFallback) *usedFallback = fb;
    return fb ? r : (1.0 / den) * num;
}
// centre with unsigned fan weights about the vertex mean (the OpenFOAM v1912 face centre polyMesher's checks use)
inline V3 polyCentreUnsigned(const std::vector<V3>& p)
{
    const V3 r = polyVertexMean(p);
    V3 num;
    double den = 0;
    for (size_t i = 0; i < p.size(); ++i)
    {
        const double m = norm(cross(p[i] - r, p[(i + 1) % p.size()] - r));
        den += m, num = num + (m / 3.0) * (r + p[i] + p[(i + 1) % p.size()]);
    }
    return den > 0 ? (1.0 / den) * num : r;
}

// ============================================================================================== 5. candidate rules
// Short edge between two consecutive edges of one face (squared lengths l1sq, l2sq): candidate when
// (h_min > 0 and l < h_min) or R^2 l1^2 < l2^2 or R^2 l2^2 < l1^2.  STRICT: equality does not trigger.
// Returns 0 none, 1 the first edge is the short one, 2 the second, 3 both (only through h_min).
// General polyhedral branch: R = max(R0, 2 AR_c); prism branch: R = R0 (edgeRatioFor).
inline double edgeRatioFor(double R0, double cellAspect, bool prism) { return prism ? R0 : std::max(R0, 2.0 * cellAspect); }
inline int shortEdgeCandidate(double l1sq, double l2sq, double R, double hmin)
{
    int r = 0;
    if (hmin > 0)
    {
        if (l1sq < hmin * hmin) r |= 1;
        if (l2sq < hmin * hmin) r |= 2;
    }
    if (R * R * l1sq < l2sq) r |= 1;
    if (R * R * l2sq < l1sq) r |= 2;
    return r;
}
// prism guard: the short edge must be shorter than the smallest cap-centre distance of the neighbouring prisms
// (a face-centre distance, not a wall-normal thickness)
inline bool prismEdgeGuard(double lShortSq, double HminSq) { return lShortSq < HminSq; }

// sliver area scale (local rule): A_sliver = 1e-8 L_min^2 / N, L_min = smallest dimension of the global bounding
// box; N < 1 gives 0 (no absolute gate).  What N counts is open: polyMesher uses the cfg value (default 1).
// (v33.2) minSize > 0: the scale is capped at (minSize / 4)^2 / N.  1e-8 L_min^2 grew with the far field alone: gen5 with
// its box enlarged from +-1.36 m to +-25 m went from A_lim 0.05 to 25 mm^2 and 2.1 million faces of the 5 mm wall mesh
// became "slivers" (cleanup rolled back).  Below L_min / minSize = 2500 (every model meshed so far: at most 2227) the
// value is the v33.1 one, bit for bit.
inline double sliverArea(double Lmin, double N, double minSize = 0)
{
    if (N < 1) return 0.0;
    const double a = 1e-8 * Lmin * Lmin, cap = 0.0625 * minSize * minSize;
    return (minSize > 0 && cap < a ? cap : a) / N;
}
inline bool sliverAreaCapped(double Lmin, double minSize) { return minSize > 0 && 0.0625 * minSize * minSize < 1e-8 * Lmin * Lmin; }

struct FaceGate
{
    double Alim = 0, fc = 1e-3, Rf = 1e3, gamma = 20, fn = 1e-3;
};
// Small-face candidate seen from cell c (total face area Sc, largest face Amax) with the cell on the other side:
// nbr = 0 none, 1 a prism-marked cell, 2 another cell with total face area Sn.
// Returns 0 no candidate, 1 absolute gate (A_f < A_lim), 2 relative gate.
//   relative: (A_f < f_c S_c and S_c / A_f > 10 gamma) or (A_max / A_f > R_f and A_max / A_f > 5 gamma)
//   then: no neighbour -> accepted; prism neighbour -> rejected; other: A_f < f_n S_n or S_c > 50 S_n
inline int smallFaceCandidate(double Af, double Sc, double Amax, int nbr, double Sn, const FaceGate& g)
{
    if (!(Af > 0)) return 1; // a zero-area face is always a candidate (never silently accepted)
    if (g.Alim > 0 && Af < g.Alim) return 1;
    const bool rel = (Af < g.fc * Sc && Sc / Af > 10.0 * g.gamma) || (Amax / Af > g.Rf && Amax / Af > 5.0 * g.gamma);
    if (!rel) return 0;
    if (nbr == 0) return 2;
    if (nbr == 1) return 0;
    return (Af < g.fn * Sn || Sc > 50.0 * Sn) ? 2 : 0;
}
// Additional branch of the rule: ratio of two positive per-cell scalars against a threshold.  What the scalar is
// is open (it is NOT assumed to be a volume); the function is provided and tested but not used by the pipeline.
inline bool scalarRatioExceeds(double sc, double sn, double threshold)
{
    if (!(sc > 0) || !(sn > 0)) return false;
    return std::max(sc, sn) / std::min(sc, sn) > threshold;
}

// ============================================================================================== 6. smoothing formulas
// (a) sampled target search: J at x0 and at the ten fixed points x_k = x0 + (k / 10)(t - x0), k = 1..10.  The
// start is a candidate; a sample replaces the best only when its J is STRICTLY smaller (ties keep the earlier
// candidate).  Returns the index of the best candidate (0 = start) and its position.  The search is not a line
// minimisation: a minimum between two samples is not found, the better neighbouring sample is returned.
template <class F> inline int targetSearch(V3 x0, V3 t, F&& J, V3& best, double* Jbest = nullptr, double* Jstart = nullptr, int nSamples = 10)
{
    double jb = J(x0);
    if (Jstart) *Jstart = jb;
    int kb = 0;
    best = x0;
    for (int k = 1; k <= nSamples; ++k)
    {
        const V3 x = x0 + (double(k) / double(nSamples)) * (t - x0);
        const double j = J(x);
        if (j < jb) jb = j, kb = k, best = x;
    }
    if (Jbest) *Jbest = jb;
    return kb;
}
// (b) perturbation generator (local rule): s_(n+1) = (3877 s_n + 29573) mod 139968, u_n = s_n / 139968 in [0, 1)
struct Lcg
{
    long s;
    explicit Lcg(long seed = 1) : s(((seed % 139968) + 139968) % 139968) {}
    double next()
    {
        s = (3877 * s + 29573) % 139968;
        return double(s) / 139968.0;
    }
};
// delta = min(d_mean / K, d_min / 4) from the distances to the other vertices of the affected cells (a vertex that
// belongs to several of the cells is counted once per cell: it is not a unique-neighbour mean)
inline double perturbDelta(const std::vector<double>& dist, double K)
{
    if (dist.empty() || !(K > 0)) return 0;
    double sum = 0, mn = dist[0];
    for (double d : dist) sum += d, mn = std::min(mn, d);
    return std::min(sum / double(dist.size()) / K, mn / 4.0);
}
// candidate x'_j = x_j + delta (u_j - 1/2): |dx_j| <= delta / 2, |dx| <= sqrt(3) delta / 2.  mask: components that
// may change (boundary / linked nodes are constrained by the caller; a masked component still consumes its draw so
// that the sequence does not depend on the constraints)
inline V3 perturbCandidate(V3 x, double delta, Lcg& g, bool mx = true, bool my = true, bool mz = true)
{
    const double ux = g.next(), uy = g.next(), uz = g.next();
    return {mx ? x.x + delta * (ux - 0.5) : x.x, my ? x.y + delta * (uy - 0.5) : x.y, mz ? x.z + delta * (uz - 0.5) : x.z};
}
// (c) BL path correction: x' = (d_v u + d_u v) / (d_u + d_v), d_u = |x - u|, d_v = |x - v|.  x' lies on the line
// (u, v) and keeps |x' - u| : |x' - v| = d_u : d_v.  false: d_u + d_v = 0.
inline bool blPathPoint(V3 x, V3 u, V3 v, V3& out)
{
    const double du = norm(x - u), dv = norm(x - v);
    if (!(du + dv > 0)) return false;
    out = (1.0 / (du + dv)) * (dv * u + du * v);
    return true;
}
// applicability (local rule): every lateral edge at the node is longer than both path distances and the
// distortion before is above the limit (0.99: the polyhedral distortion J = 1 - orthogonal quality)
inline bool blPathApplies(double minLateral, double du, double dv, double Jold, double limit = 0.99)
{
    return minLateral > du && minLateral > dv && Jold > limit;
}
// undo test (local rule): undo when S_new > J_old or (S_new > limit and S_old < limit).  J_old: worst distortion of
// the affected cells before; (S_old, S_new): one cell before / after (called per affected cell).
inline bool blPathUndo(double Jold, double Sold, double Snew, double limit = 0.99) { return Snew > Jold || (Snew > limit && Sold < limit); }
// (d) projection on the line through b along n: x' = b + [(x - b) . n] n, n = normalised SUM OF UNIT normals.
// false when the sum is (near) zero: that case is invalid and never normalised.
inline bool unitNormalSum(const std::vector<V3>& areaVectors, V3& n)
{
    V3 s;
    int cnt = 0;
    for (auto& a : areaVectors)
    {
        const double l = norm(a);
        if (!(l > 0)) continue;
        s = s + (1.0 / l) * a, ++cnt;
    }
    const double l = norm(s);
    if (cnt == 0 || !(l > 1e-9 * cnt)) return false;
    n = (1.0 / l) * s;
    return true;
}
inline V3 projectOnNormalLine(V3 x, V3 b, V3 n) { return b + dot(x - b, n) * n; }
// tried when J_old > limit; kept only when J_new <= J_old and J_new <= limit (local rule)
inline bool transitionTry(double Jold, double limit = 0.99) { return Jold > limit; }
inline bool transitionKeep(double Jold, double Jnew, double limit = 0.99) { return Jnew <= Jold && Jnew <= limit; }
// boundary branch: when n_f . d_unit < 0.15 the candidate is x' = (x + u + H n) / 2 (halfway to the point at
// distance H along n above u)
inline bool tangentBranch(V3 nf, V3 dUnit, double limit = 0.15) { return dot(nf, dUnit) < limit; }
inline V3 tangentCandidate(V3 x, V3 u, double H, V3 n) { return 0.5 * (x + u + H * n); }

// ============================================================================================== 7. editable mesh
// reasons a merge is rejected with
enum Reject
{
    R_ACCEPT = 0, // (was R_OK: <unistd.h> defines R_OK as a macro on MinGW and with OCCT)
    R_BOUNDARY,  // both points on the boundary
    R_FEATURE,   // both protected, one on a feature edge / corner or patch border
    R_PRISM,     // both protected, one belongs to the boundary-layer structure
    R_CONNECT,   // connectivity: a cell would lose a face it needs, stop being closed, or get a pinched face
    R_GEOM,      // zero area, non-positive volume or wrongly oriented face pyramid
    R_QUALITY,   // distortion of an affected cell above the gate and above its value before
    R_STALE,     // candidate no longer exists (changed by an earlier merge)
    R_NREASON
};
inline const char* rejectName(int r)
{
    static const char* n[R_NREASON] = {"uygulandi", "sinir", "ozellik_kenari", "prizma", "baglanti", "hacim_alan", "kalite", "eskimis"};
    return n[r];
}
struct MergeStats
{
    long candidates = 0, applied = 0, rejected[R_NREASON] = {0};
    long rejectedTotal() const
    {
        long s = 0;
        for (int i = 1; i < R_NREASON; ++i) s += rejected[i];
        return s;
    }
};
struct EdgeCandStats
{
    long poly = 0, prism = 0, prismGuardRejected = 0, hmin = 0;
};
struct FaceCandStats
{
    long absolute = 0, relative = 0, prismRejected = 0, boundary = 0, tri = 0, quad = 0, polygon = 0;
    long fixedPoints = 0; // small faces with only protected points: no merge path can pass, not in the list
};
struct SmoothStats
{
    long nodes = 0, targetAccepted = 0, targetRejected = 0, perturbCandidates = 0, perturbAccepted = 0, perturbRejected = 0;
    double Jbefore = 0, Jafter = 0;
};
struct BlSmoothStats
{
    long pathTried = 0, pathAccepted = 0, pathUndone = 0, pathNotApplicable = 0, passes = 0;
    long projTried = 0, projAccepted = 0, projReverted = 0, projZeroNormal = 0, tangentTried = 0, tangentAccepted = 0, tangentReverted = 0;
};

// Lists of ints per row (point -> faces, cell -> faces), all rows in one array instead of one heap block per row:
// the contents, the order inside a row and the operations are those of the std::vector<std::vector<int>> it
// replaces (so every loop sees the same sequence), at a third of the memory and without a heap allocation per
// row.  Rows are sized once (init / append); a row may shrink in place, and a row that outgrows its slot moves
// to a block of its own (rare: a merged point takes over the faces of the points merged into it).
class RowList
{
    std::vector<int64_t> start_;             // slot [start_[i], start_[i+1]) in data_ (64-bit: face / point -> face rows
                                             // of 80+ million polyhedra exceed 2^31 entries, v33.3)
    std::vector<int> len_, spillOf_;         // current length; own block or -1
    std::vector<int> data_;
    std::vector<std::vector<int>> spill_;
    const int* ptr(int i) const { return spillOf_[i] >= 0 ? spill_[spillOf_[i]].data() : data_.data() + start_[i]; }
    int* ptr(int i) { return spillOf_[i] >= 0 ? spill_[spillOf_[i]].data() : data_.data() + start_[i]; }
    void initRows()
    {
        const size_t n = start_.empty() ? 0 : start_.size() - 1;
        len_.resize(n), spillOf_.assign(n, -1), spill_.clear();
        for (size_t i = 0; i < n; ++i) len_[i] = int(start_[i + 1] - start_[i]);
    }
    void set(int i, const int* b, size_t n)
    {
        if (spillOf_[i] < 0 && n > size_t(start_[i + 1] - start_[i])) spillOf_[i] = int(spill_.size()), spill_.emplace_back();
        if (spillOf_[i] >= 0) spill_[spillOf_[i]].assign(b, b + n);
        else std::copy(b, b + n, data_.data() + start_[i]);
        len_[i] = int(n);
    }

public:
    struct CRow
    {
        const RowList* L;
        int i;
        const int* begin() const { return L->ptr(i); }
        const int* end() const { return L->ptr(i) + L->len_[i]; }
        size_t size() const { return size_t(L->len_[i]); }
        bool empty() const { return L->len_[i] == 0; }
        int operator[](size_t k) const { return L->ptr(i)[k]; }
        std::vector<int> vec() const { return std::vector<int>(begin(), end()); }
        operator std::vector<int>() const { return vec(); }
    };
    struct Row
    {
        RowList* L;
        int i;
        int* begin() const { return L->ptr(i); }
        int* end() const { return L->ptr(i) + L->len_[i]; }
        size_t size() const { return size_t(L->len_[i]); }
        bool empty() const { return L->len_[i] == 0; }
        int& operator[](size_t k) const { return L->ptr(i)[k]; }
        std::vector<int> vec() const { return std::vector<int>(begin(), end()); }
        operator std::vector<int>() const { return vec(); }
        void clear() const { L->len_[i] = 0; }
        // erase(first, end()): the only form used (after std::remove)
        void erase(int* first, int* /*last = end()*/) const { L->len_[i] = int(first - begin()); }
        const Row& operator=(const std::vector<int>& v) const
        {
            L->set(i, v.data(), v.size());
            return *this;
        }
        void push_back(int x) const
        {
            const size_t n = size();
            if (L->spillOf_[i] >= 0)
            {
                std::vector<int>& sv = L->spill_[L->spillOf_[i]];
                sv.resize(n), sv.push_back(x), L->len_[i] = int(n + 1);
            }
            else if (n < size_t(L->start_[i + 1] - L->start_[i])) L->data_[L->start_[i] + n] = x, L->len_[i] = int(n + 1);
            else
            {
                std::vector<int> v(begin(), end());
                v.push_back(x);
                L->set(i, v.data(), v.size());
            }
        }
    };
    size_t size() const { return len_.size(); }
    bool empty() const { return len_.empty(); }
    Row operator[](size_t i) { return Row{this, int(i)}; }
    CRow operator[](size_t i) const { return CRow{this, int(i)}; }
    // rows with room for count[i] entries each, all empty; then append() in the order the entries are wanted
    void init(const std::vector<int>& count)
    {
        const size_t n = count.size();
        start_.assign(n + 1, 0);
        for (size_t i = 0; i < n; ++i) start_[i + 1] = start_[i] + count[i];
        len_.assign(n, 0), spillOf_.assign(n, -1);
        data_.assign(size_t(start_[n]), 0);
        spill_.clear();
    }
    void append(int i, int x) { data_[size_t(start_[i]) + size_t(len_[i]++)] = x; }
    // the rows of init(count) filled from items 0 .. nItems-1 in parallel: emit(item, add) calls add(row) for each row
    // of the item; every row then holds its items in ascending order - what append in an item loop gives
    template <class Emit>
    void fillAscending(int nItems, int nT, Emit&& emit)
    {
        const int nRows = int(len_.size());
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int it = 0; it < nItems; ++it)
            emit(it, [&](int r) {
                int k;
#pragma omp atomic capture
                k = len_[r]++;
                data_[size_t(start_[r]) + size_t(k)] = it;
            });
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int r = 0; r < nRows; ++r)
        {
            int* b = data_.data() + start_[r];
            const int n = len_[r];
            if (n > 32) std::sort(b, b + n);
            else
                for (int i = 1; i < n; ++i)
                    for (int j = i; j > 0 && b[j - 1] > b[j]; --j) std::swap(b[j - 1], b[j]);
        }
    }
    void release() { *this = RowList(); }
    // a new last row (a copy of v), with a slot of exactly its size
    void push_back(const std::vector<int>& v)
    {
        if (start_.empty()) start_.push_back(0);
        start_.push_back(start_.back() + int64_t(v.size()));
        len_.push_back(int(v.size())), spillOf_.push_back(-1);
        data_.insert(data_.end(), v.begin(), v.end());
    }
    // Flat (CSR) rows: start (rows + 1 entries) and data.  copyFrom: a copy; adopt: the arrays are taken over (no
    // copy; start / data are left empty); surrender: the rows as flat arrays again (taken back without a copy when
    // no row changed its size, otherwise compacted), the list is empty afterwards.
    // (start: int64_t, or int for row lists below 2^31 entries - converted, data still moves without a copy)
    template <class Off>
    void copyFrom(const std::vector<Off>& start, const std::vector<int>& data)
    {
        start_.assign(start.begin(), start.end()), data_ = data;
        initRows();
    }
    void adopt(std::vector<int64_t>& start, std::vector<int>& data)
    {
        start_.swap(start), data_.swap(data);
        std::vector<int64_t>().swap(start), std::vector<int>().swap(data);
        initRows();
    }
    void adopt(std::vector<int>& start, std::vector<int>& data)
    {
        start_.assign(start.begin(), start.end()), data_.swap(data);
        std::vector<int>().swap(start), std::vector<int>().swap(data);
        initRows();
    }
    // int start: the rows must hold fewer than 2^31 entries (checked)
    void surrender(std::vector<int>& start, std::vector<int>& data)
    {
        std::vector<int64_t> s;
        surrender(s, data);
        if (!s.empty() && s.back() > int64_t(0x7fffffff)) throw std::length_error("RowList: more than 2^31 entries for a 32-bit row start");
        start.assign(s.begin(), s.end());
    }
    void surrender(std::vector<int64_t>& start, std::vector<int>& data)
    {
        const size_t n = size();
        bool same = spill_.empty();
        for (size_t i = 0; i < n && same; ++i) same = len_[i] == start_[i + 1] - start_[i];
        if (same) start.swap(start_), data.swap(data_);
        else
        {
            start.assign(n + 1, 0);
            for (size_t i = 0; i < n; ++i) start[i + 1] = start[i] + len_[i];
            data.resize(size_t(start[n]));
            for (size_t i = 0; i < n; ++i) std::copy(ptr(int(i)), ptr(int(i)) + len_[i], data.begin() + start[i]);
        }
        release();
    }
    // The rows that are not 'dead', every entry renumbered through newId, as flat arrays in row order - written
    // forwards inside this list's own storage (a row never starts before the end of the rows written so far while no
    // row left its slot: compactable()), then moved out.  The list is empty afterwards.
    bool compactable() const { return spill_.empty(); }
    void compactInto(const std::vector<char>& dead, const std::vector<int>& newId, std::vector<int64_t>& start, std::vector<int>& data)
    {
        if (!compactable()) throw std::logic_error("RowList::compactInto: a row has a block of its own");
        const size_t n = size();
        int64_t w = 0;
        size_t k = 0;
        for (size_t i = 0; i < n; ++i)
        {
            if (dead[i]) continue;
            const int64_t b = start_[i]; // read before start_[k] (k <= i) is written
            const int len = len_[i];
            for (int j = 0; j < len; ++j) data_[size_t(w + j)] = newId[size_t(data_[size_t(b + j)])];
            start_[k++] = w;
            w += len;
        }
        start_[k] = w;
        start_.resize(k + 1), data_.resize(size_t(w));
        start.swap(start_), data.swap(data_);
        release();
    }
    bool operator==(const RowList& o) const
    {
        if (size() != o.size()) return false;
        for (size_t i = 0; i < size(); ++i)
        {
            const CRow a = (*this)[i], b = o[i];
            if (a.size() != b.size() || !std::equal(a.begin(), a.end(), b.begin())) return false;
        }
        return true;
    }
    bool operator!=(const RowList& o) const { return !(*this == o); }
};

inline uint64_t ekey(int a, int b) { return a < b ? (uint64_t(uint32_t(a)) << 32) | uint32_t(b) : (uint64_t(uint32_t(b)) << 32) | uint32_t(a); }

struct Work
{
    // ---- mesh (faces: normal from c0 to c1; c1 = -1: boundary face, outward)
    std::vector<V3> pts;
    RowList faces; // one row per face (flat storage, see RowList)
    std::vector<int> c0, c1, patch;
    int nCells = 0;
    bool signedCentre = false;
    // ---- classification (filled by the caller before build())
    std::vector<char> prot;                 // per point: 0 free, 1 boundary, 2 feature / patch border, 3 boundary-layer structure
    std::vector<char> prism;                // per cell: prism-marked (boundary-layer cell)
    std::vector<std::array<int, 2>> caps;   // per prism cell: its two cap faces (bottom, top); {-1, -1} otherwise
    // ---- derived
    std::vector<char> fDead, pDead;
    int threads = 1;                        // threads the host allows for the candidate searches (results do not depend on it)
    std::vector<char> blockedCell;          // per cell (may be empty): a merge touching such a cell is not made (counted in nBlocked)
    long nBlocked = 0;
    // optional factor on the absolute small-face gate A_lim at a face centre (empty: 1, the gate is the constant A_lim).
    // polyMesher sets it only with boiBelowMinSize: (local size floor / minSize)^2, so that the cells of a BOI below
    // minSize are not all small-face candidates of the global sliver scale
    std::function<double(const V3&)> faceAlimScale;
    RowList pf, cf;                         // point -> faces, cell -> faces (alive only), ascending
    std::vector<V3> fC, fS, cC;
    std::vector<double> cV, fFlat; // fFlat: |area vector| / sum of fan areas (1 = planar)
    static constexpr double kInvalid = 3.0; // J of an invalid cell (J = 1 - Q is at most 2 for a valid one)

    // adjacencyGiven: pf / cf were set by the caller (lent rows: every row ascending, all faces alive) and are kept;
    // geometryGiven: so were fC, fS, fFlat, cC, cV (the values faceUpdate / cellUpdate give for the current points)
    void build(bool adjacencyGiven = false, bool geometryGiven = false)
    {
        const int nF = int(faces.size()), nP = int(pts.size());
        const int nT = std::max(1, std::min(threads, nF / 20000));
        fDead.assign(nF, 0), pDead.assign(nP, 0);
        if (prot.empty()) prot.assign(nP, 0);
        if (prism.empty()) prism.assign(nCells, 0);
        if (caps.empty()) caps.assign(nCells, std::array<int, 2>{-1, -1});
        if (adjacencyGiven && (pf.size() != size_t(nP) || cf.size() != size_t(nCells))) throw std::logic_error("Work::build: lent adjacency of the wrong size");
        if (!adjacencyGiven)
        {
            // count, then fill in ascending face order (the order push_back in a face loop gives)
            std::vector<int> nPf(nP, 0), nCf(nCells, 0);
            if (nT < 4)
                for (int f = 0; f < nF; ++f)
                {
                    for (int v : faces[f]) nPf[v]++;
                    nCf[c0[f]]++;
                    if (c1[f] >= 0) nCf[c1[f]]++;
                }
            else
            {
                // the same integer counts with atomic increments (any order gives the same numbers)
#pragma omp parallel for num_threads(nT) schedule(static)
                for (int f = 0; f < nF; ++f)
                {
                    for (int v : faces[f])
                    {
#pragma omp atomic
                        nPf[v]++;
                    }
#pragma omp atomic
                    nCf[c0[f]]++;
                    if (c1[f] >= 0)
                    {
#pragma omp atomic
                        nCf[c1[f]]++;
                    }
                }
            }
            pf.init(nPf), cf.init(nCf);
            // the atomic fill + row sort pays off only with several cores (measured: 2 threads slower than the serial
            // counting fill on a memory-bound 2-core machine); both give the same rows
            if (nT < 4)
                for (int f = 0; f < nF; ++f)
                {
                    for (int v : faces[f]) pf.append(v, f);
                    cf.append(c0[f], f);
                    if (c1[f] >= 0) cf.append(c1[f], f);
                }
            else
            {
                // the same rows (ascending face order) filled in parallel
                pf.fillAscending(nF, nT, [&](int f, auto&& add) {
                    for (int v : faces[f]) add(v);
                });
                cf.fillAscending(nF, nT, [&](int f, auto&& add) {
                    add(c0[f]);
                    if (c1[f] >= 0) add(c1[f]);
                });
            }
        }
        if (geometryGiven)
        {
            if (fC.size() != size_t(nF) || fS.size() != size_t(nF) || fFlat.size() != size_t(nF) || cC.size() != size_t(nCells) || cV.size() != size_t(nCells))
                throw std::logic_error("Work::build: lent geometry of the wrong size");
            return;
        }
        fC.resize(nF), fS.resize(nF), fFlat.resize(nF), cC.resize(nCells), cV.resize(nCells);
        // per face / per cell, independent entries
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int f = 0; f < nF; ++f) faceUpdate(f);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int c = 0; c < nCells; ++c) cellUpdate(c);
    }
    // face centre / area vector: fan about the vertex mean, weights |n| (OpenFOAM v1912) or signed (section 4)
    void faceUpdate(int f)
    {
        const auto& fv = faces[f];
        const size_t n = fv.size();
        V3 avg;
        for (int v : fv) avg = avg + pts[v];
        avg = (1.0 / double(n)) * avg;
        V3 sumN, sumAC;
        double sumA = 0;
        if (signedCentre)
            for (size_t i = 0; i < n; ++i) sumN = sumN + 0.5 * cross(pts[fv[i]] - avg, pts[fv[(i + 1) % n]] - avg);
        const V3 W = sumN;
        if (signedCentre) sumN = V3{};
        double absA = 0;
        for (size_t i = 0; i < n; ++i)
        {
            const V3 a = pts[fv[i]], b = pts[fv[(i + 1) % n]];
            const V3 nn = 0.5 * cross(a - avg, b - avg);
            double A = norm(nn);
            absA += A;
            if (signedCentre && dot(nn, W) < 0) A = -A;
            sumN = sumN + nn, sumA += A, sumAC = sumAC + (A / 3.0) * (a + b + avg);
        }
        fS[f] = sumN;
        fFlat[f] = absA > 0 ? norm(sumN) / absA : 1.0;
        fC[f] = (signedCentre ? std::abs(sumA) > 1e-12 * absA : sumA > 0) ? (1.0 / sumA) * sumAC : avg;
    }
    // cell centre and volume exactly as polyMesher's checkQuality: estimate = mean of the face centres, then the
    // face pyramids about the estimate
    void cellUpdate(int c)
    {
        V3 est;
        for (int f : cf[c]) est = est + fC[f];
        est = (1.0 / double(std::max<size_t>(1, cf[c].size()))) * est;
        double vol = 0;
        V3 cen;
        for (int f : cf[c])
        {
            const double pv = (c0[f] == c ? 1.0 : -1.0) * dot(fS[f], fC[f] - est) / 3.0;
            vol += pv, cen = cen + pv * (0.75 * fC[f] + 0.25 * est);
        }
        cV[c] = vol, cC[c] = vol > 0 ? (1.0 / vol) * cen : est;
    }
    // Orthogonal quality of a cell: Q = min over its faces of q1 = A.d_f / (|A||d_f|) and (internal faces)
    // q2 = A.d_n / (|A||d_n|), A = area vector out of the cell, d_f = face centre - cell centre, d_n = neighbour
    // centre - cell centre.  Distortion J = 1 - Q (smaller is better).  Explicit branches: non-positive volume,
    // zero area, zero |d_f| or a face pyramid that is not positive -> kInvalid; coincident cell centres -> q2 = -1.
    double cellJ(int c) const
    {
        if (!(cV[c] > 0)) return kInvalid;
        double q = 1;
        for (int f : cf[c])
        {
            const double sg = c0[f] == c ? 1.0 : -1.0;
            const V3 A = sg * fS[f], df = fC[f] - cC[c];
            const double am = norm(A), dm = norm(df), pyr = dot(A, df);
            if (!(am > 0) || !(dm > 0) || !(pyr > 0)) return kInvalid;
            q = std::min(q, pyr / (am * dm));
            const int o = c0[f] == c ? c1[f] : c0[f];
            if (o >= 0)
            {
                const V3 dn = cC[o] - cC[c];
                const double nm = norm(dn);
                q = std::min(q, nm > 0 ? dot(A, dn) / (am * nm) : -1.0);
            }
        }
        return 1.0 - q;
    }
    // Distortion of every cell kept for the node smoothing (cacheJ switches it on): the smoothing asks for the
    // distortion of all cells in every pass although a pass only changes the cells around the nodes it moved.
    // A cell's distortion depends on its own faces and centre and on the centres of its face neighbours, so after a
    // node moved for good the values of its cells and of their face neighbours are renewed (refreshJ) and all
    // others stand; a trial position that is taken back restores the geometry bit for bit (setPoint computes it
    // again from the restored coordinates).  The kept value is therefore always cellJ of the current mesh.
    std::vector<double> Jc;
    void cacheJ()
    {
        Jc.resize(nCells);
        const int nT = std::max(1, std::min(threads, nCells / 5000));
        (void)nT;
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int c = 0; c < nCells; ++c) Jc[c] = cellJ(c);
    }
    void refreshJ(const std::vector<int>& cells)
    {
        if (Jc.empty()) return;
        for (int c : cells)
        {
            Jc[c] = cellJ(c);
            for (int f : cf[c])
            {
                const int o = c0[f] == c ? c1[f] : c0[f];
                if (o >= 0) Jc[o] = cellJ(o);
            }
        }
    }
    double cellJkept(int c) const { return Jc.empty() ? cellJ(c) : Jc[c]; }
    double worstJ(const std::vector<int>& cells) const
    {
        double j = 0;
        for (int c : cells) j = std::max(j, cellJ(c));
        return j;
    }
    // ---- limits of the mesh check (OpenFOAM definitions, as polyMesher's checkQuality): a smoothing move may not
    //      push a face beyond them.  limitNO [deg] / limitSkew <= 0: not checked.
    //      limitMargin < 1: faces beyond margin x limit may not increase either (counted with weight 1, faces
    //      beyond the full limits with weight 1000, so trading one for the other is not possible).
    double limitNO = 0, limitSkew = 0, limitMargin = 1;
    int faceBeyondLimits(int f) const
    {
        const double a = faceLimitRatio(f);
        return a > 1 ? 1000 : a > limitMargin ? 1 : 0;
    }
    // largest of non-orthogonality / limitNO and skewness / limitSkew of a face
    double faceLimitRatio(int f) const
    {
        double worst = 0;
        const int o = c0[f], n = c1[f];
        const double sm = norm(fS[f]);
        if (n >= 0)
        {
            const V3 d = cC[n] - cC[o];
            const double dS = dot(d, fS[f]);
            if (limitNO > 0)
            {
                const double ang = std::acos(std::max(-1.0, std::min(1.0, dS / (norm(d) * sm + 1e-300)))) * 180.0 / 3.14159265358979323846;
                worst = std::max(worst, ang / limitNO);
            }
            if (limitSkew > 0)
            {
                const V3 sv = fC[f] - (cC[o] + (dot(fC[f] - cC[o], fS[f]) / (std::abs(dS) > 1e-300 ? dS : 1e-300)) * d);
                const double svm = norm(sv);
                double fd = 0.2 * norm(d) + 1e-300;
                if (svm > 0)
                    for (int v : faces[f]) fd = std::max(fd, std::abs(dot(sv, pts[v] - fC[f])) / svm);
                worst = std::max(worst, svm / fd / limitSkew);
            }
            return worst;
        }
        if (limitSkew > 0 && sm > 0)
        {
            const V3 Cpf = fC[f] - cC[o], nrm = (1.0 / sm) * fS[f];
            const V3 d = dot(nrm, Cpf) * nrm;
            const V3 sv = Cpf - (dot(fS[f], Cpf) / (dot(fS[f], d) + 1e-300)) * d;
            const double svm = norm(sv);
            double fd = 0.4 * norm(d) + 1e-300;
            if (svm > 0)
                for (int v : faces[f]) fd = std::max(fd, std::abs(dot(sv, pts[v] - fC[f])) / svm);
            worst = std::max(worst, svm / fd / limitSkew);
        }
        return worst;
    }
    // decomposition tets of a face (the face-centre fan AND the best base-vertex fan x cell centres must be positive), as
    // polyMesher's checkQuality counts them ("faces with poor decomposition tets", OpenFOAM face tets)
    bool guardFaceTets = false;
    bool faceTetBad(int f) const
    {
        const auto& fv = faces[f];
        const int n = int(fv.size()), o = c0[f], nb = c1[f];
        const V3 ro = fC[f] - cC[o], rn = nb >= 0 ? cC[nb] - fC[f] : V3{};
        bool bad = false;
        for (int i = 0; i < n && !bad; ++i)
        {
            const V3 nt = cross(pts[fv[i]] - fC[f], pts[fv[(i + 1) % n]] - fC[f]);
            bad = dot(nt, ro) <= 0 || (nb >= 0 && dot(nt, rn) <= 0);
        }
        if (bad) return true;
        for (int b = 0; b < n; ++b) // ... and some base vertex whose fan is positive on both sides
        {
            const V3 pb = pts[fv[b]];
            const V3 bo = pb - cC[o], bn = nb >= 0 ? cC[nb] - pb : V3{};
            bool ok = true;
            for (int k = 1; k < n - 1 && ok; ++k)
            {
                const V3 nt = cross(pts[fv[(b + k) % n]] - pb, pts[fv[(b + k + 1) % n]] - pb);
                ok = dot(nt, bo) > 0 && (nb < 0 || dot(nt, bn) > 0);
            }
            if (ok) return false;
        }
        return true;
    }
    long facesBeyondLimits(const std::vector<int>& cells) const
    {
        if (!(limitNO > 0) && !(limitSkew > 0) && !guardFaceTets) return 0;
        long n = 0;
        for (int c : cells)
            for (int f : cf[c])
                if (c0[f] == c || std::find(cells.begin(), cells.end(), c0[f]) == cells.end()) // each face once
                    n += ((limitNO > 0 || limitSkew > 0) ? faceBeyondLimits(f) : 0) + (guardFaceTets && faceTetBad(f));
        return n;
    }
    // objective of the node smoothing: the worst distortion of the affected cells; a position that puts more faces
    // beyond the check limits than 'allowed' is treated as invalid
    double guardedJ(const std::vector<int>& cells, long allowed) const
    {
        const double j = worstJ(cells);
        if (j >= kInvalid) return j;
        return facesBeyondLimits(cells) > allowed ? kInvalid + 1.0 : j;
    }
    // flatness guard of a node move: no face of the node may end less flat than min(its flatness before, minFlat)
    double minFlat = 0;
    // aspect ratio of a cell (project decision): largest / smallest of {normal distance cell centre -> face plane,
    // distance cell centre -> vertex}
    double cellAspect(int c) const
    {
        double mx = 0, mn = std::numeric_limits<double>::max();
        for (int f : cf[c])
        {
            const double am = norm(fS[f]);
            if (am > 0)
            {
                const double d = std::abs(dot(fS[f], fC[f] - cC[c])) / am;
                mx = std::max(mx, d), mn = std::min(mn, d);
            }
            for (int v : faces[f])
            {
                const double d = norm(pts[v] - cC[c]);
                mx = std::max(mx, d), mn = std::min(mn, d);
            }
        }
        return mn > 0 ? mx / mn : std::numeric_limits<double>::max();
    }
    void cellsOfPoint(int p, std::vector<int>& out) const
    {
        out.clear();
        for (int f : pf[p])
        {
            out.push_back(c0[f]);
            if (c1[f] >= 0) out.push_back(c1[f]);
        }
        std::sort(out.begin(), out.end());
        out.erase(std::unique(out.begin(), out.end()), out.end());
    }
    // move a point and refresh the geometry of its faces and cells ('cells' = cellsOfPoint(p))
    void setPoint(int p, V3 x, const std::vector<int>& cells)
    {
        edgeRecsHave = false; // (a point moved outside tryMerge: the kept short-edge records are not used again)
        pts[p] = x;
        for (int f : pf[p]) faceUpdate(f);
        for (int c : cells) cellUpdate(c);
    }
    // distortion of the cells around p with p at x; the mesh is left unchanged.  allowed >= 0: guardedJ
    double trialJ(int p, V3 x, const std::vector<int>& cells, long allowed = -1)
    {
        const V3 keep = pts[p];
        setPoint(p, x, cells);
        const double j = allowed >= 0 ? guardedJ(cells, allowed) : worstJ(cells);
        setPoint(p, keep, cells);
        return j;
    }
    // optional constraint of a node position (layer columns: order and displacement); false: the position is invalid
    std::function<bool(int, V3)> nodeGuard;

    // ------------------------------------------------------------------------------------------ atomic merge
    // Every group of points becomes one point.  A group may hold at most one protected point (it then stays where
    // it is and survives); a group of free points is placed at 'target' (nullptr: mean of the group).  Either the
    // whole operation passes all gates and is applied, or the mesh is exactly as before (rollback).
    // Gates: protection (boundary / feature / prism), connectivity (every affected cell keeps >= 4 faces, every
    // face >= 3 distinct points without a repeated point, every cell stays closed: each of its edges is used by
    // exactly two of its faces, in opposite directions; no two faces of a cell with the same points), geometry
    // (non-zero face areas, positive volumes, positive face pyramids), quality (the worst distortion of the
    // affected cells may not end above max(its value before, Jgate)).
    struct Saved
    {
        std::vector<std::pair<int, V3>> pos;
        std::vector<std::pair<int, std::vector<int>>> faces, pf, cf;
        std::vector<std::pair<int, char>> fDead, pDead;
        std::vector<std::pair<int, std::pair<V3, V3>>> fGeom;
        std::vector<std::pair<int, double>> fFl;
        std::vector<std::pair<int, std::pair<V3, double>>> cGeom;
    };
    void restore(const Saved& s)
    {
        for (auto& [p, x] : s.pos) pts[p] = x;
        for (auto& [f, v] : s.faces) faces[f] = v;
        for (auto& [p, v] : s.pf) pf[p] = v;
        for (auto& [c, v] : s.cf) cf[c] = v;
        for (auto& [f, d] : s.fDead) fDead[f] = d;
        for (auto& [p, d] : s.pDead) pDead[p] = d;
        for (auto& [f, g] : s.fGeom) fC[f] = g.first, fS[f] = g.second;
        for (auto& [f, v] : s.fFl) fFlat[f] = v;
        for (auto& [c, g] : s.cGeom) cC[c] = g.first, cV[c] = g.second;
    }
    int protectionReject(const std::vector<int>& g) const
    {
        int n = 0, worst = 0;
        for (int p : g)
            if (prot[p]) ++n, worst = std::max(worst, int(prot[p]));
        if (n < 2) return R_ACCEPT;
        return worst == 3 ? R_PRISM : worst == 2 ? R_FEATURE : R_BOUNDARY;
    }
    bool cellClosed(int c, std::vector<std::pair<uint64_t, int>>& scratch) const
    {
        if (cf[c].size() < 4) return false;
        scratch.clear();
        for (int f : cf[c])
        {
            const auto& fv = faces[f];
            const bool fwd = c0[f] == c;
            for (size_t i = 0; i < fv.size(); ++i)
            {
                int a = fv[i], b = fv[(i + 1) % fv.size()];
                if (!fwd) std::swap(a, b);
                scratch.push_back({ekey(a, b), a < b ? 1 : -1});
            }
        }
        std::sort(scratch.begin(), scratch.end());
        for (size_t i = 0; i < scratch.size(); i += 2)
        {
            if (i + 1 >= scratch.size() || scratch[i].first != scratch[i + 1].first || scratch[i].second == scratch[i + 1].second) return false;
            if (i + 2 < scratch.size() && scratch[i + 2].first == scratch[i].first) return false;
        }
        return true;
    }
    int tryMerge(const std::vector<std::vector<int>>& groups, double Jgate, const std::vector<V3>* targets = nullptr)
    {
        for (auto& g : groups)
        {
            for (int p : g)
                if (pDead[p]) return R_STALE;
            const int r = protectionReject(g);
            if (r) return r;
        }
        std::vector<int> touched, cells;
        for (auto& g : groups)
            for (int p : g) touched.insert(touched.end(), pf[p].begin(), pf[p].end());
        std::sort(touched.begin(), touched.end());
        touched.erase(std::unique(touched.begin(), touched.end()), touched.end());
        for (int f : touched)
        {
            cells.push_back(c0[f]);
            if (c1[f] >= 0) cells.push_back(c1[f]);
        }
        std::sort(cells.begin(), cells.end());
        cells.erase(std::unique(cells.begin(), cells.end()), cells.end());
        if (!blockedCell.empty())
            for (int c : cells)
                if (blockedCell[c]) return ++nBlocked, R_STALE;
        if (int(candDirty.size()) == nCells) // (edgeCandidates, incremental form) whatever the outcome of the attempt
            for (int c : cells)
                if (!candDirty[c]) candDirty[c] = 1, candDirtyList.push_back(c);
        const double Jb = worstJ(cells);
        Saved S;
        for (int f : touched) S.faces.push_back({f, faces[f]}), S.fDead.push_back({f, fDead[f]}), S.fGeom.push_back({f, {fC[f], fS[f]}}), S.fFl.push_back({f, fFlat[f]});
        for (int c : cells) S.cf.push_back({c, cf[c].vec()}), S.cGeom.push_back({c, {cC[c], cV[c]}});
        for (auto& g : groups)
            for (int p : g) S.pos.push_back({p, pts[p]}), S.pDead.push_back({p, pDead[p]});
        {
            std::vector<int> tp; // every point of a touched face: its face list may change
            for (int f : touched) tp.insert(tp.end(), faces[f].begin(), faces[f].end());
            std::sort(tp.begin(), tp.end());
            tp.erase(std::unique(tp.begin(), tp.end()), tp.end());
            for (int p : tp) S.pf.push_back({p, pf[p].vec()});
        }
        // ---- apply
        bool pinched = false;
        for (size_t gi = 0; gi < groups.size(); ++gi)
        {
            const auto& g = groups[gi];
            int rep = g[0];
            for (int p : g)
                if (prot[p]) rep = p;
            if (!prot[rep])
            {
                rep = *std::min_element(g.begin(), g.end());
                V3 t;
                if (targets) t = (*targets)[gi];
                else
                {
                    for (int p : g) t = t + pts[p];
                    t = (1.0 / double(g.size())) * t;
                }
                pts[rep] = t;
            }
            std::vector<int> all = pf[rep];
            for (int p : g)
            {
                if (p == rep) continue;
                for (int f : pf[p])
                {
                    for (int& v : faces[f])
                        if (v == p) v = rep;
                    all.push_back(f);
                }
                pf[p].clear(), pDead[p] = 1;
            }
            std::sort(all.begin(), all.end());
            all.erase(std::unique(all.begin(), all.end()), all.end());
            pf[rep] = all;
        }
        for (int f : touched)
        {
            if (fDead[f]) continue;
            std::vector<int> o;
            for (int v : faces[f])
                if (o.empty() || o.back() != v) o.push_back(v);
            while (o.size() > 1 && o.front() == o.back()) o.pop_back();
            faces[f] = o;
            const auto fv = faces[f];
            if (fv.size() < 3)
            {
                fDead[f] = 1;
                for (int c : {c0[f], c1[f]})
                    if (c >= 0) cf[c].erase(std::remove(cf[c].begin(), cf[c].end(), f), cf[c].end());
                for (int v : fv) pf[v].erase(std::remove(pf[v].begin(), pf[v].end(), f), pf[v].end());
                continue;
            }
            std::vector<int> srt = fv;
            std::sort(srt.begin(), srt.end());
            if (std::adjacent_find(srt.begin(), srt.end()) != srt.end()) pinched = true;
        }
        int rej = pinched ? R_CONNECT : R_ACCEPT;
        std::vector<std::pair<uint64_t, int>> scratch;
        if (!rej)
            for (int c : cells)
            {
                if (!cellClosed(c, scratch)) { rej = R_CONNECT; break; }
                // two faces of one cell with the same points
                std::vector<std::vector<int>> sets;
                for (int f : cf[c])
                {
                    sets.push_back(faces[f]);
                    std::sort(sets.back().begin(), sets.back().end());
                }
                std::sort(sets.begin(), sets.end());
                if (std::adjacent_find(sets.begin(), sets.end()) != sets.end()) { rej = R_CONNECT; break; }
            }
        if (!rej)
        {
            for (int f : touched)
                if (!fDead[f])
                {
                    faceUpdate(f);
                    // zero area: |A|^2 against the squared fan area scale (dimensionless)
                    double per = 0;
                    for (size_t i = 0; i < faces[f].size(); ++i) per += norm(pts[faces[f][i]] - pts[faces[f][(i + 1) % faces[f].size()]]);
                    if (!(norm(fS[f]) > 1e-12 * per * per)) rej = R_GEOM;
                }
            if (!rej)
            {
                for (int c : cells) cellUpdate(c);
                const double Ja = worstJ(cells);
                if (Ja >= kInvalid) rej = Jb >= kInvalid ? R_QUALITY : R_GEOM;
                else if (Ja > std::max(Jb, Jgate)) rej = R_QUALITY;
            }
        }
        if (rej) restore(S);
        return rej;
    }

    // ------------------------------------------------------------------------------------------ candidates
    struct EdgeCand
    {
        double l2;
        int a, b;
        bool operator<(const EdgeCand& o) const { return l2 != o.l2 ? l2 < o.l2 : a != o.a ? a < o.a : b < o.b; }
    };
    // Short-edge candidates (section 5).  General cells: R_c = max(R0, 2 AR_c) on every face of the cell.  Prism
    // cells: only their cap faces are examined (the edges along the layer path are never candidates), R = R0, and
    // the short edge must pass the guard l^2 < H_min^2 over the prisms that hold the edge in a cap.
    // Incremental form (exact): the records of a call are kept with the cell they came from (few: only the candidate
    // edges), and every merge attempt marks the cells of the faces it touches (tryMerge: candDirty).  A record of the
    // pair (face f, cell c) depends only on the vertices of f and on the faces / centre of c, and every change of
    // these goes through tryMerge, which touches c.  So the next call keeps the records of the unmarked cells and
    // computes those of the marked cells again (their alive faces: cf) - the same set of records as the full scan;
    // the list below is sorted and grouped, so the order of the records does not matter (records of one edge carry
    // the same l2: the squares of the same or the negated edge vector).  PM_VERIFY compares with the full scan.
    struct EdgeRec
    {
        uint64_t key;
        double l2;
        int kind; // 0 general cell, 1 prism cell
        double H2;
        int c; // the cell of the record
    };
    mutable std::vector<EdgeRec> edgeRecs;      // records of the last edgeCandidates call
    mutable bool edgeRecsHave = false;
    mutable double edgeRecsR0 = 0, edgeRecsHmin = 0;
    mutable std::vector<char> candDirty;        // per cell: touched by a merge attempt since that call
    mutable std::vector<int> candDirtyList;
    std::vector<EdgeCand> edgeCandidates(double R0, double hmin, EdgeCandStats* st = nullptr) const
    {
        const bool incr = edgeRecsHave && edgeRecsR0 == R0 && edgeRecsHmin == hmin && int(candDirty.size()) == nCells;
        static const bool verify = std::getenv("PM_VERIFY") != nullptr;
        EdgeCandStats st0;
        if (st) st0 = *st;
        std::vector<EdgeCand> out = edgeCandidatesOf(R0, hmin, st, incr);
        if (incr && verify)
        {
            EdgeCandStats a = st0, *pa = st ? &a : nullptr;
            const std::vector<EdgeRec> keepRecs = edgeRecs; // (the full scan below stores its own records: the same set)
            const std::vector<EdgeCand> full = edgeCandidatesOf(R0, hmin, pa, false);
            bool same = full.size() == out.size() && keepRecs.size() == edgeRecs.size();
            for (size_t i = 0; same && i < full.size(); ++i) same = full[i].l2 == out[i].l2 && full[i].a == out[i].a && full[i].b == out[i].b;
            if (same && st) same = a.poly == st->poly && a.prism == st->prism && a.prismGuardRejected == st->prismGuardRejected && a.hmin == st->hmin;
            if (!same) throw std::runtime_error("PM_VERIFY: incremental short-edge candidates differ from the full scan");
        }
        return out;
    }
    std::vector<EdgeCand> edgeCandidatesOf(double R0, double hmin, EdgeCandStats* st, bool incr) const
    {
        std::vector<double> ar(incr ? 0 : nCells, -1.0);
        typedef EdgeRec Rec;
        std::vector<Rec> recs;
        auto capDist2 = [&](int c) {
            V3 m[2];
            for (int k = 0; k < 2; ++k)
            {
                const auto& fv = faces[caps[c][k]];
                for (int v : fv) m[k] = m[k] + pts[v];
                m[k] = (1.0 / double(fv.size())) * m[k];
            }
            return norm2(m[1] - m[0]);
        };
        const int nF = int(faces.size());
        // Several threads (host sets 'threads'): the aspect of every non-prism cell first (a pure function of the
        // cell: the same value the lazy cache would hold), then the records per fixed block of faces, concatenated
        // in block order - the vector of the serial loop, sorted by the same serial sort below.
        const int nT = incr ? 1 : std::max(1, std::min(threads, nF / 20000));
        if (nT > 1)
        {
#pragma omp parallel for num_threads(nT) schedule(static)
            for (int c = 0; c < nCells; ++c)
                if (!prism[c]) ar[c] = cellAspect(c);
        }
        std::vector<std::vector<Rec>> part(nT);
        // the records of the pair (face f, cell c); l2: the squared edge lengths of f; arc: aspect of c (general cell)
        auto faceCell = [&](int f, int c, const std::vector<double>& l2, double arc, std::vector<Rec>& out) {
            const auto& fv = faces[f];
            const int n = int(fv.size());
            const bool pr = prism[c] != 0;
            const double R = edgeRatioFor(R0, pr ? 0.0 : arc, pr);
            const double H2 = pr ? capDist2(c) : 0.0;
            for (int i = 0; i < n; ++i)
            {
                const int j = (i + 1) % n, r = shortEdgeCandidate(l2[i], l2[j], R, hmin);
                if (r & 1) out.push_back({ekey(fv[i], fv[j]), l2[i], pr, H2, c});
                if (r & 2) out.push_back({ekey(fv[j], fv[(j + 1) % n]), l2[j], pr, H2, c});
            }
        };
        auto faceRange = [&](int t, int f0, int f1) {
            std::vector<double> l2;
            std::vector<Rec>& out = nT > 1 ? part[t] : recs;
            for (int f = f0; f < f1; ++f)
            {
                if (fDead[f]) continue;
                const auto& fv = faces[f];
                const int n = int(fv.size());
                l2.resize(n);
                for (int i = 0; i < n; ++i) l2[i] = norm2(pts[fv[i]] - pts[fv[(i + 1) % n]]);
                for (int c : {c0[f], c1[f]})
                {
                    if (c < 0) continue;
                    const bool pr = prism[c] != 0;
                    if (pr && caps[c][0] != f && caps[c][1] != f) continue;
                    if (!pr && ar[c] < 0) ar[c] = cellAspect(c);
                    faceCell(f, c, l2, pr ? 0.0 : ar[c], out);
                }
            }
        };
        if (incr)
        {
            for (const Rec& r : edgeRecs)
                if (!candDirty[r.c]) recs.push_back(r);
            std::vector<double> l2;
            for (int c : candDirtyList)
            {
                const bool pr = prism[c] != 0;
                const double arc = pr ? 0.0 : cellAspect(c);
                for (int f : cf[c])
                {
                    if (fDead[f]) continue;
                    if (pr && caps[c][0] != f && caps[c][1] != f) continue;
                    const auto& fv = faces[f];
                    const int n = int(fv.size());
                    l2.resize(n);
                    for (int i = 0; i < n; ++i) l2[i] = norm2(pts[fv[i]] - pts[fv[(i + 1) % n]]);
                    faceCell(f, c, l2, arc, recs);
                }
            }
        }
        else if (nT <= 1) faceRange(0, 0, nF);
        else
        {
#pragma omp parallel for num_threads(nT) schedule(static, 1)
            for (int t = 0; t < nT; ++t) faceRange(t, int(int64_t(nF) * t / nT), int(int64_t(nF) * (t + 1) / nT));
            for (auto& v : part) recs.insert(recs.end(), v.begin(), v.end());
        }
        // the records of this call for the next one; the marks start again
        edgeRecs = recs, edgeRecsHave = true, edgeRecsR0 = R0, edgeRecsHmin = hmin;
        if (int(candDirty.size()) != nCells) candDirty.assign(nCells, 0);
        else
            for (int c : candDirtyList) candDirty[c] = 0;
        candDirtyList.clear();
        std::sort(recs.begin(), recs.end(), [](const Rec& x, const Rec& y) { return x.key != y.key ? x.key < y.key : x.kind < y.kind; });
        // an edge that lies in a cap of a prism must pass the guard of ALL prisms holding it; H_min over them
        std::vector<EdgeCand> out;
        for (size_t i = 0; i < recs.size();)
        {
            size_t j = i;
            bool anyPoly = false, anyPrism = false;
            double Hmin2 = std::numeric_limits<double>::max();
            while (j < recs.size() && recs[j].key == recs[i].key)
            {
                if (recs[j].kind) anyPrism = true, Hmin2 = std::min(Hmin2, recs[j].H2);
                else anyPoly = true;
                ++j;
            }
            const int a = int(recs[i].key >> 32), b = int(recs[i].key & 0xffffffffu);
            bool keep = true;
            if (anyPrism && !prismEdgeGuard(recs[i].l2, Hmin2))
            {
                keep = false;
                if (st) st->prismGuardRejected++;
            }
            if (keep)
            {
                out.push_back({recs[i].l2, a, b});
                if (st)
                {
                    (anyPrism ? st->prism : st->poly)++;
                    if (hmin > 0 && recs[i].l2 < hmin * hmin) st->hmin++;
                }
            }
            (void)anyPoly;
            i = j;
        }
        std::sort(out.begin(), out.end());
        return out;
    }
    bool edgeExists(int a, int b) const
    {
        if (pDead[a] || pDead[b]) return false;
        for (int f : pf[a])
        {
            const auto& fv = faces[f];
            for (size_t i = 0; i < fv.size(); ++i)
                if ((fv[i] == a && fv[(i + 1) % fv.size()] == b) || (fv[i] == b && fv[(i + 1) % fv.size()] == a)) return true;
        }
        return false;
    }
    // given (optional): the candidate list edgeCandidates(R0, hmin) gives for the mesh as it is (computed earlier on
    // the same mesh; its statistics are then the caller's)
    void mergeEdges(double R0, double hmin, double Jgate, MergeStats& ms, EdgeCandStats* es = nullptr, const std::vector<EdgeCand>* given = nullptr)
    {
        const std::vector<EdgeCand> own = given ? std::vector<EdgeCand>() : edgeCandidates(R0, hmin, es);
        const std::vector<EdgeCand>& cand = given ? *given : own;
        ms.candidates += long(cand.size());
        for (auto& e : cand)
        {
            int r = edgeExists(e.a, e.b) ? tryMerge({{e.a, e.b}}, Jgate) : R_STALE;
            if (r == R_ACCEPT) ms.applied++;
            else ms.rejected[r]++;
        }
    }
    struct FaceCand
    {
        double A;
        int f, why;
        bool operator<(const FaceCand& o) const { return A != o.A ? A < o.A : f < o.f; }
    };
    // Small-face candidates.  Boundary faces are examined (rule: no neighbour -> the relative gate accepts) but a
    // boundary face is never removed: it is counted in 'boundary' and left.
    std::vector<FaceCand> faceCandidates(const FaceGate& g, FaceCandStats* st = nullptr) const
    {
        std::vector<double> S(nCells, 0), Amax(nCells, 0);
        const int nF = int(faces.size());
        std::vector<double> A(nF, 0);
        const int nT = std::max(1, std::min(threads, nF / 20000));
        if (nT <= 1)
            for (int f = 0; f < nF; ++f)
            {
                if (fDead[f]) continue;
                A[f] = norm(fS[f]);
                for (int c : {c0[f], c1[f]})
                    if (c >= 0) S[c] += A[f], Amax[c] = std::max(Amax[c], A[f]);
            }
        else
        {
            // the same sums: per cell over its alive faces in ascending order (cf), the order of the face loop
#pragma omp parallel for num_threads(nT) schedule(static)
            for (int f = 0; f < nF; ++f)
                if (!fDead[f]) A[f] = norm(fS[f]);
#pragma omp parallel for num_threads(nT) schedule(static)
            for (int c = 0; c < nCells; ++c)
            {
                // (the row sorted and filtered here, so the order is the face order even if a merge left it otherwise)
                std::vector<int> row;
                for (int f : cf[c])
                    if (!fDead[f]) row.push_back(f);
                std::sort(row.begin(), row.end());
                double sum = 0, mx = 0;
                for (int f : row) sum += A[f], mx = std::max(mx, A[f]);
                S[c] = sum, Amax[c] = mx;
            }
        }
        // the candidates per fixed block of faces (lists concatenated in block order = the face order of the serial
        // loop; the statistics are integer counts, added up), then the serial sort
        std::vector<std::vector<FaceCand>> part(nT);
        std::vector<FaceCandStats> pst(nT);
        auto faceRange = [&](int t, int f0, int f1) {
            std::vector<FaceCand>& out = part[t];
            FaceCandStats& ps = pst[t];
            for (int f = f0; f < f1; ++f)
            {
                if (fDead[f]) continue;
                int why = 0;
                bool prismRej = false;
                FaceGate gl = g; // local gate (A_lim scaled at the face centre when faceAlimScale is set)
                if (faceAlimScale) gl.Alim = g.Alim * faceAlimScale(fC[f]);
                for (int sidx = 0; sidx < 2 && !why; ++sidx)
                {
                    const int c = sidx ? c1[f] : c0[f], o = sidx ? c0[f] : c1[f];
                    if (c < 0) continue;
                    const int nb = o < 0 ? 0 : prism[o] ? 1 : 2;
                    why = smallFaceCandidate(A[f], S[c], Amax[c], nb, o >= 0 ? S[o] : 0.0, gl);
                    if (!why && nb == 1)
                    {
                        FaceGate g2 = gl;
                        if (smallFaceCandidate(A[f], S[c], Amax[c], 0, 0.0, g2) == 2) prismRej = true;
                    }
                }
                if (!why)
                {
                    if (prismRej) ps.prismRejected++;
                    continue;
                }
                if (c1[f] < 0)
                {
                    ps.boundary++;
                    continue;
                }
                // every path of removeFace merges at least two points of the face; with all of them protected each path
                // ends in protectionReject before anything is touched.  Leaving these faces out changes no result, and
                // in a mesh with many thin layers they are nearly all of the candidates.
                if (!prot.empty() && std::all_of(faces[f].begin(), faces[f].end(), [&](int v) { return prot[v] != 0; }))
                {
                    ps.fixedPoints++;
                    continue;
                }
                out.push_back({A[f], f, why});
                (why == 1 ? ps.absolute : ps.relative)++;
                const size_t n = faces[f].size();
                (n == 3 ? ps.tri : n == 4 ? ps.quad : ps.polygon)++;
            }
        };
        if (nT <= 1) faceRange(0, 0, nF);
        else
        {
#pragma omp parallel for num_threads(nT) schedule(static, 1)
            for (int t = 0; t < nT; ++t) faceRange(t, int(int64_t(nF) * t / nT), int(int64_t(nF) * (t + 1) / nT));
        }
        std::vector<FaceCand> out;
        for (int t = 0; t < nT; ++t)
        {
            out.insert(out.end(), part[t].begin(), part[t].end());
            if (st)
            {
                const FaceCandStats& p = pst[t];
                st->absolute += p.absolute, st->relative += p.relative, st->prismRejected += p.prismRejected, st->boundary += p.boundary;
                st->fixedPoints += p.fixedPoints;
                st->tri += p.tri, st->quad += p.quad, st->polygon += p.polygon;
            }
        }
        std::sort(out.begin(), out.end());
        return out;
    }
    // Removal paths (the face is never just deleted: its points are merged, the neighbouring faces and cells are
    // rebuilt by the merge operation, and when no path passes the gates the face stays and is reported):
    //   triangle: its shortest edge is merged (the face becomes an edge); then the other edges, shortest first;
    //             last the whole face to one point
    //   quad:     the pair of opposite edges with the smaller total length is merged (the face becomes an edge);
    //             then the other pair; last the whole face to one point
    //   polygon:  the whole face to one point
    // Returns R_ACCEPT or the reason of the LAST path tried.
    int removeFace(int f, double Jgate)
    {
        if (fDead[f]) return R_STALE;
        const std::vector<int> fv = faces[f];
        const int n = int(fv.size());
        int r = R_STALE;
        if (n == 3)
        {
            std::array<std::pair<double, int>, 3> e;
            for (int i = 0; i < 3; ++i) e[i] = {norm2(pts[fv[i]] - pts[fv[(i + 1) % 3]]), i};
            std::sort(e.begin(), e.end());
            for (auto& [l, i] : e)
            {
                r = tryMerge({{fv[i], fv[(i + 1) % 3]}}, Jgate);
                if (r == R_ACCEPT) return r;
            }
        }
        else if (n == 4)
        {
            double l[4];
            for (int i = 0; i < 4; ++i) l[i] = norm(pts[fv[i]] - pts[fv[(i + 1) % 4]]);
            const int first = l[0] + l[2] <= l[1] + l[3] ? 0 : 1;
            for (int k : {first, 1 - first})
            {
                r = tryMerge({{fv[k], fv[k + 1]}, {fv[k + 2], fv[(k + 3) % 4]}}, Jgate);
                if (r == R_ACCEPT) return r;
            }
        }
        (void)r;
        return tryMerge({fv}, Jgate);
    }
    void removeSmallFaces(const FaceGate& g, double Jgate, MergeStats& ms, FaceCandStats* fs = nullptr)
    {
        const auto cand = faceCandidates(g, fs);
        ms.candidates += long(cand.size());
        for (auto& c : cand)
        {
            const int r = removeFace(c.f, Jgate);
            if (r == R_ACCEPT) ms.applied++;
            else ms.rejected[r]++;
        }
    }
    // frees the adjacency and the geometry (point -> faces, cell -> faces, centres, areas, volumes); the mesh
    // itself (points, faces, cells of the faces, dead marks) stays.  build() makes them again.
    void releaseDerived()
    {
        pf.release(), cf.release();
        std::vector<V3>().swap(fC), std::vector<V3>().swap(fS), std::vector<V3>().swap(cC);
        std::vector<double>().swap(cV), std::vector<double>().swap(fFlat);
    }
    // compact numbering of the surviving points: newId[old] (-1: merged away, see rep) and the surviving faces
    void compact(std::vector<int>& newId, std::vector<V3>& outPts) const
    {
        newId.assign(pts.size(), -1);
        outPts.clear();
        // a point is alive when it is not dead; dead points are not referenced by any alive face
        for (size_t p = 0; p < pts.size(); ++p)
            if (!pDead[p]) newId[p] = int(outPts.size()), outPts.push_back(pts[p]);
    }
    // full validity check (used by tests and after a cleanup): closed cells, positive volumes and pyramids
    bool valid() const
    {
        std::vector<std::pair<uint64_t, int>> scratch;
        for (int c = 0; c < nCells; ++c)
            if (!cellClosed(c, scratch) || cellJ(c) >= kInvalid) return false;
        return true;
    }

    // ------------------------------------------------------------------------------------------ smoothing (a), (b)
    // Nodes of the cells whose distortion is above Jsel, in increasing node id (Gauss-Seidel, serial: the result
    // does not depend on the thread count).  movable[p] = 0: the node is constrained (boundary, linked / periodic,
    // protected layer structure) and is skipped.
    //   (a) target t = mean of the centres of the faces of the affected cells that do not contain the node; ten
    //       samples towards t; strictly better worst distortion of the affected cells, otherwise nothing
    //   (b) if (a) did not move the node: 'tries' deterministic pseudo-random candidates in the box of size delta;
    //       the best strictly better one is taken
    void smoothNodes(const std::vector<char>& movable, double Jsel, bool doTarget, bool doPerturb, double K, int tries, Lcg& gen, SmoothStats& st)
    {
        std::vector<char> sel(pts.size(), 0);
        std::vector<int> nodes, cells;
        for (int c = 0; c < nCells; ++c)
            if (cellJkept(c) > Jsel)
                for (int f : cf[c])
                    for (int v : faces[f])
                        if (movable[v] && !sel[v]) sel[v] = 1, nodes.push_back(v);
        std::sort(nodes.begin(), nodes.end());
        std::vector<double> dist;
        for (int p : nodes)
        {
            cellsOfPoint(p, cells);
            const double J0 = worstJ(cells);
            if (!(J0 > Jsel)) continue;
            st.nodes++;
            bool moved = false;
            const long allowed = facesBeyondLimits(cells); // a move may not add faces beyond the check limits
            std::vector<double> flat0;
            for (int f : pf[p]) flat0.push_back(std::min(fFlat[f], minFlat));
            auto Jat = [&](V3 x) {
                if (nodeGuard && !nodeGuard(p, x)) return kInvalid + 2.0;
                const V3 keep = pts[p];
                setPoint(p, x, cells);
                double j = guardedJ(cells, allowed);
                if (minFlat > 0)
                    for (size_t i = 0; i < pf[p].size(); ++i)
                        if (fFlat[pf[p][i]] < flat0[i]) j = kInvalid + 3.0;
                setPoint(p, keep, cells);
                return j;
            };
            if (doTarget)
            {
                V3 t;
                int nt = 0;
                std::vector<int> fl;
                for (int c : cells) fl.insert(fl.end(), cf[c].begin(), cf[c].end());
                std::sort(fl.begin(), fl.end());
                fl.erase(std::unique(fl.begin(), fl.end()), fl.end());
                for (int f : fl)
                    if (std::find(faces[f].begin(), faces[f].end(), p) == faces[f].end()) t = t + fC[f], ++nt;
                if (nt > 0)
                {
                    t = (1.0 / nt) * t;
                    V3 best;
                    double jb = J0;
                    const int k = targetSearch(pts[p], t, [&](V3 x) { return x.x == pts[p].x && x.y == pts[p].y && x.z == pts[p].z ? J0 : Jat(x); }, best, &jb);
                    if (k > 0) setPoint(p, best, cells), refreshJ(cells), st.targetAccepted++, moved = true;
                    else st.targetRejected++;
                }
            }
            if (doPerturb && !moved)
            {
                dist.clear();
                for (int c : cells)
                {
                    std::vector<int> vs;
                    for (int f : cf[c]) vs.insert(vs.end(), faces[f].begin(), faces[f].end());
                    std::sort(vs.begin(), vs.end());
                    vs.erase(std::unique(vs.begin(), vs.end()), vs.end());
                    for (int v : vs)
                        if (v != p) dist.push_back(norm(pts[v] - pts[p]));
                }
                const double delta = perturbDelta(dist, K);
                V3 best = pts[p];
                double jb = J0;
                const V3 x0 = pts[p];
                for (int tr = 0; tr < tries && delta > 0; ++tr)
                {
                    const V3 x = perturbCandidate(x0, delta, gen);
                    st.perturbCandidates++;
                    const double j = Jat(x);
                    if (j < jb) jb = j, best = x;
                }
                if (jb < J0) setPoint(p, best, cells), refreshJ(cells), st.perturbAccepted++;
                else st.perturbRejected++;
            }
        }
    }
    double worstAll() const
    {
        double j = 0;
        for (int c = 0; c < nCells; ++c) j = std::max(j, cellJkept(c));
        return j;
    }

    // ------------------------------------------------------------------------------------------ smoothing (c), (d)
    // lateral edges of a node: its face edges to nodes other than the path neighbours
    double minLateral(int x, int u, int v) const
    {
        double mn = std::numeric_limits<double>::max();
        for (int f : pf[x])
        {
            const auto& fv = faces[f];
            const int n = int(fv.size());
            for (int i = 0; i < n; ++i)
            {
                if (fv[i] != x) continue;
                for (int w : {fv[(i + 1) % n], fv[(i + n - 1) % n]})
                    if (w != u && w != v) mn = std::min(mn, norm(pts[w] - pts[x]));
            }
        }
        return mn;
    }
    // (c) columns: node ids from the wall (level 0) to the top of the layers.  For every inner path node x with
    // path neighbours u, v: applies when every lateral edge is longer than both path distances and J_old > limit;
    // x' keeps the distance ratio on the line (u, v); undone by blPathUndo per affected cell.  The sweep over all
    // columns is repeated while it changed something, at most three successful passes.
    void blPathCorrect(const std::vector<std::vector<int>>& columns, const std::vector<char>& movable, double limit, BlSmoothStats& st)
    {
        std::vector<int> cells;
        std::vector<double> before;
        for (int pass = 0; pass < 3; ++pass)
        {
            long acc = 0;
            for (auto& col : columns)
                for (size_t k = 1; k + 1 < col.size(); ++k)
                {
                    const int x = col[k], u = col[k - 1], v = col[k + 1];
                    if (x == u || x == v || !movable[x]) continue;
                    cellsOfPoint(x, cells);
                    const double Jold = worstJ(cells);
                    const double du = norm(pts[x] - pts[u]), dv = norm(pts[x] - pts[v]);
                    if (!blPathApplies(minLateral(x, u, v), du, dv, Jold, limit))
                    {
                        if (Jold > limit) st.pathNotApplicable++;
                        continue;
                    }
                    V3 xn;
                    if (!blPathPoint(pts[x], pts[u], pts[v], xn)) continue;
                    st.pathTried++;
                    before.clear();
                    for (int c : cells) before.push_back(cellJ(c));
                    const V3 keep = pts[x];
                    setPoint(x, xn, cells);
                    bool undo = false;
                    for (size_t i = 0; i < cells.size() && !undo; ++i) undo = blPathUndo(Jold, before[i], cellJ(cells[i]), limit);
                    if (undo) setPoint(x, keep, cells), st.pathUndone++;
                    else st.pathAccepted++, ++acc;
                }
            if (!acc) break;
            st.passes++;
        }
    }
    // (d) top node x of a column, b the node below it.  Relevant prism end faces: the top cap faces (topCap[f] = 1)
    // that contain x; their area vectors point out of the prism (into the core).  n = normalised sum of their UNIT
    // normals (zero sum: invalid, counted, nothing done).
    //   projection: tried when J_old > limit: x' = b + [(x - b).n] n; kept only if J_new <= J_old and J_new <= limit
    //   tangent branch: when n . unit(x - b) < tangentLimit and the projection was not kept:
    //                   x' = (x + b + H n) / 2, H = smallest cap-centre distance of the prisms under those faces;
    //                   kept only if J_new < J_old (strict; project decision) and valid
    void blTransitionProject(const std::vector<std::vector<int>>& columns, const std::vector<char>& movable, const std::vector<char>& topCap,
                             double limit, double tangentLimit, BlSmoothStats& st)
    {
        std::vector<int> cells;
        for (auto& col : columns)
        {
            if (col.size() < 2) continue;
            const int x = col.back(), b = col[col.size() - 2];
            if (x == b || !movable[x]) continue;
            cellsOfPoint(x, cells);
            const double Jold = worstJ(cells);
            std::vector<V3> nv;
            double H = std::numeric_limits<double>::max();
            for (int f : pf[x])
            {
                if (!topCap[f]) continue;
                const int pc = prism[c0[f]] ? c0[f] : c1[f]; // the prism under the cap
                if (pc < 0 || !prism[pc]) continue;
                nv.push_back(c0[f] == pc ? fS[f] : -1.0 * fS[f]);
                if (caps[pc][0] >= 0 && caps[pc][1] >= 0)
                {
                    V3 m[2];
                    for (int k = 0; k < 2; ++k)
                    {
                        for (int v : faces[caps[pc][k]]) m[k] = m[k] + pts[v];
                        m[k] = (1.0 / double(faces[caps[pc][k]].size())) * m[k];
                    }
                    H = std::min(H, norm(m[1] - m[0]));
                }
            }
            if (nv.empty()) continue;
            const bool tryProj = transitionTry(Jold, limit);
            const V3 d = pts[x] - pts[b];
            const double dl = norm(d);
            V3 n;
            const bool nOk = unitNormalSum(nv, n);
            const bool tang = nOk && dl > 0 && tangentBranch(n, (1.0 / dl) * d, tangentLimit);
            if (!tryProj && !tang) continue;
            if (!nOk)
            {
                st.projZeroNormal++;
                continue;
            }
            const V3 keep = pts[x];
            bool kept = false;
            if (tryProj)
            {
                st.projTried++;
                if (dot(d, n) > 0)
                {
                    setPoint(x, projectOnNormalLine(pts[x], pts[b], n), cells);
                    const double Jn = worstJ(cells);
                    if (transitionKeep(Jold, Jn, limit)) kept = true, st.projAccepted++;
                    else setPoint(x, keep, cells);
                }
                if (!kept) st.projReverted++;
            }
            if (!kept && tang && H < std::numeric_limits<double>::max())
            {
                st.tangentTried++;
                setPoint(x, tangentCandidate(keep, pts[b], H, n), cells);
                const double Jn = worstJ(cells);
                if (Jn < Jold && Jn < kInvalid) st.tangentAccepted++;
                else setPoint(x, keep, cells), st.tangentReverted++;
            }
        }
    }
};
// Clean the point loop of a face after point merges: consecutive repeats (cyclic) and spikes a-b-a (the face runs out
// to b and back: zero area there, and a repeated point in non-consecutive positions that OpenFOAM reports as a face
// inside another face) are removed until none is left.  Returns true if the points left are all distinct; false: a
// repeated point is left (figure-of-eight loop: the caller must not accept the face).  v.size() < 3: the face vanished.
inline bool despikeLoop(std::vector<int>& v)
{
    for (bool changed = true; changed && v.size() >= 3;)
    {
        changed = false;
        const size_t n = v.size();
        for (size_t i = 0; i < n && !changed; ++i)
        {
            const size_t j = (i + 1) % n, k = (i + 2) % n;
            if (v[i] == v[j]) v.erase(v.begin() + long(j)), changed = true;
            else if (n >= 3 && v[i] == v[k])
            {
                // a b a: drop b and the second a (erase the larger index first)
                const size_t e1 = std::max(j, k), e2 = std::min(j, k);
                v.erase(v.begin() + long(e1)), v.erase(v.begin() + long(e2)), changed = true;
            }
        }
    }
    if (v.size() == 2 && v[0] == v[1]) v.pop_back();
    std::vector<int> s(v);
    std::sort(s.begin(), s.end());
    return std::adjacent_find(s.begin(), s.end()) == s.end();
}

// ============================================================================================== 8. split piece guard
// Safety net of the reflex edge split of the dual (polyMesher buildDual, docs/tet_poly_donusum.md): a vertex cell cut
// in two along a fan of tet faces is kept whole when one of the two pieces is degenerate.  Such a piece is the trace of
// a surface defect (a triangle standing on the wall: cap / micro edge needle): it has zero thickness (2-face cell: wall
// face and split face on the same points), a volume of order 1e-10 of its neighbours or a reversed orientation, and
// every point of it is a fixed boundary point, so no later stage repairs it.  Measured margin: the smallest piece of a
// healthy split is 0.07 (swirler_255k), 0.4 (run/accept), 0.03 away from the defects of gen5; the defect pieces are
// <= 1e-9 or negative.  Dimensionless: the same decision in mm and in m.
constexpr double kSplitPieceRelVol = 1e-6;
// Volume of a closed cell from its faces (outward oriented point loops): sum of the fan tetrahedra about the vertex
// mean of every face and r (exact for a closed triangulated surface, independent of r; r near the cell avoids
// cancellation).
inline double closedCellVolume(const std::vector<std::vector<V3>>& faces, V3 r)
{
    double v = 0;
    for (const auto& f : faces)
    {
        const V3 m = polyVertexMean(f);
        for (size_t i = 0; i < f.size(); ++i) v += side(r, m, f[i], f[(i + 1) % f.size()]) / 6.0;
    }
    return v;
}
// The rule: degenerate when the piece has fewer than 4 faces, two faces on the same point set, or a volume not above
// relVol * ref (ref: the size of the whole cell, e.g. |V1| + |V2| or the tet volume share of the vertex if larger;
// a negative or NaN volume is degenerate).  faces: the point indices of every face of the piece.
inline bool splitPieceDegenerate(const std::vector<std::vector<int>>& faces, double vol, double ref, double relVol = kSplitPieceRelVol)
{
    if (faces.size() < 4 || !(vol > relVol * ref)) return true;
    std::vector<std::vector<int>> sets(faces);
    for (auto& f : sets) std::sort(f.begin(), f.end());
    std::sort(sets.begin(), sets.end());
    return std::adjacent_find(sets.begin(), sets.end()) != sets.end();
}

// ------------------------------------------------------------------ (v33.2) CAD faces per boundary polygon  [KOD]
// The exact (topological) counter of the CAD face rule ('cadFeatures on', pmsf::classifyEdges): every boundary polygon
// of the dual is one sector (surface node, fan of boundary triangles between two feature edges); its corners that are
// triangle centres name the triangles, so the CAD faces it covers are known without any geometry.  A polygon over more
// than one CAD face crosses a CAD face border.  It is a needle crossing when every border it crosses inside the fan
// (two consecutive triangle-centre corners on different faces: their shared surface edge) is an edge the needle guard
// left out; otherwise an 'other' crossing - with the CAD face rule on the latter is always 0 (invariant, warned).
// fStart / fNodes: polygons [f0, f1) as point lists; triOfPt(p): boundary triangle of point p (a triangle-centre
// corner) or -1; triFace[t]: its CAD face (< 0: unknown, ignored); triNodes(t): its three surface nodes;
// needleKeys: sorted edge keys (smaller node << 32 | larger node) of the edges the needle guard left out.
struct CadCrossing
{
    long nFaces = 0;        // polygons examined
    long nCross = 0;        // polygons over >= 2 CAD faces
    long nCrossNeedle = 0;  // ... crossing only at needle-guard edges
    long nCrossOther = 0;   // ... crossing elsewhere (invariant: 0 with the CAD face rule)
    std::vector<int> crossFaces; // the 'other' polygons (first 32, ascending)
};
template <class Off, class TriOfPt, class TriNodes> // Off: int or int64_t (polyMesher's 64-bit face offsets, v33.3)
inline CadCrossing cadFaceCrossing(const std::vector<Off>& fStart, const std::vector<int>& fNodes, int f0, int f1, TriOfPt triOfPt,
                                   const std::vector<int>& triFace, TriNodes triNodes, const std::vector<uint64_t>& needleKeys)
{
    CadCrossing r;
    std::vector<int> tl;
    for (int f = f0; f < f1; ++f)
    {
        ++r.nFaces;
        tl.clear();
        for (Off k = fStart[size_t(f)]; k < fStart[size_t(f) + 1]; ++k) tl.push_back(triOfPt(fNodes[size_t(k)]));
        int fa = -1, fb = -1; // first two distinct CAD faces
        for (int t : tl)
        {
            if (t < 0 || triFace[size_t(t)] < 0) continue;
            const int c = triFace[size_t(t)];
            if (fa < 0) fa = c;
            else if (c != fa) { fb = c; break; }
        }
        if (fb < 0) continue;
        ++r.nCross;
        bool other = false, seen = false;
        const int n = int(tl.size());
        for (int k = 0; k < n && !other; ++k)
        {
            const int t0 = tl[size_t(k)], t1 = tl[size_t((k + 1) % n)];
            if (t0 < 0 || t1 < 0 || triFace[size_t(t0)] < 0 || triFace[size_t(t1)] < 0 || triFace[size_t(t0)] == triFace[size_t(t1)]) continue;
            seen = true;
            const std::array<int, 3> a = triNodes(t0), b = triNodes(t1);
            int common[2], nc = 0;
            for (int x : a)
                if ((x == b[0] || x == b[1] || x == b[2]) && nc < 2) common[nc++] = x;
            if (nc != 2) { other = true; break; }
            const int lo = std::min(common[0], common[1]), hi = std::max(common[0], common[1]);
            const uint64_t key = (uint64_t(uint32_t(lo)) << 32) | uint32_t(hi);
            if (!std::binary_search(needleKeys.begin(), needleKeys.end(), key)) other = true;
        }
        if (other || !seen)
        {
            ++r.nCrossOther;
            if (r.crossFaces.size() < 32) r.crossFaces.push_back(f);
        }
        else ++r.nCrossNeedle;
    }
    return r;
}

} // namespace pmd

#endif
