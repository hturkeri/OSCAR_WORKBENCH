// mimesh/mm_predicates.hpp - MiMesh saglam geometrik predikatlar: orient2d, incircle, orient3d, insphere (MiMesh Faz 2d)
//
// Lisans: bagimsiz yazildi. Yontem yayimlanmis makaleden: J. R. Shewchuk, "Adaptive Precision Floating-Point Arithmetic
// and Fast Robust Geometric Predicates", Discrete & Computational Geometry 18 (1997) 305-363. Makaledeki fikirler
// kullanildi: (1) once cift duyarlikla hizli deger ve makalenin statik hata siniri (A siniri) ile isaret kesin mi
// denetimi, (2) degilse genisleme (expansion) aritmetigiyle tam deger: Two-Sum (Knuth), Two-Product (Dekker),
// Grow-Expansion, skaler carpim. Makalenin uyarlamali ara asamalari (B, C sinirlari) yok: tam yol dogrudan ozgun
// koordinatlarla acilmis determinanttan hesaplanir (yavas ama nadir; dogrulugu basit).
//
// Donus degerleri: isareti kesin (tam aritmetikte determinantin isareti), buyuklugu yaklasik.
//   orient2d(a, b, c) > 0 : a, b, c saat yonunun tersine
//   incircle(a, b, c, d) > 0 : d, saat yonunun tersine a, b, c'nin cevrel cemberinin icinde
//   orient3d(a, b, c, d) > 0 : d, a, b, c duzleminin altinda (a, b, c ustten bakista saat yonunun tersine)
//   insphere(a, b, c, d, e) > 0 : e, orient3d(a, b, c, d) > 0 olan dortyuzlunun cevrel kuresinin icinde
// Tasma / alttasma (|x| > ~1e150 ya da < ~1e-150 koordinat) kapsam disi.
#pragma once
#include <cmath>
#include <vector>

namespace pm::mimesh::pred
{
namespace detail
{
using Exp = std::vector<double>; // non-overlapping components, increasing magnitude, no zeros (except a single 0)

inline void twoSum(double a, double b, double& x, double& y)
{
    x = a + b;
    const double bv = x - a, av = x - bv;
    y = (a - av) + (b - bv);
}
// Veltkamp split + Dekker Two-Product (Shewchuk makalesindeki bicim). std::fma kullanilmaz: MinGW gibi bazi
// calisma zamanlarinda fma yazilimla ve her zaman tam olmayan sekilde hesaplanir (Windows derlemesinde predikat
// isaretleri bozuluyordu); bu bicim yalniz IEEE cift duyarlik ve en yakina yuvarlama ister.
inline void split(double a, double& hi, double& lo)
{
    const double c = 134217729.0 * a; // 2^27 + 1
    const double big = c - a;
    hi = c - big, lo = a - hi;
}
inline void twoProd(double a, double b, double& x, double& y)
{
    x = a * b;
    double ah, al, bh, bl;
    split(a, ah, al), split(b, bh, bl);
    const double e1 = x - ah * bh, e2 = e1 - al * bh, e3 = e2 - ah * bl;
    y = al * bl - e3;
}
inline Exp grow(const Exp& e, double b)
{
    Exp h;
    h.reserve(e.size() + 1);
    double q = b;
    for (double c : e)
    {
        double s, t;
        twoSum(q, c, s, t);
        if (t != 0) h.push_back(t);
        q = s;
    }
    if (q != 0 || h.empty()) h.push_back(q);
    return h;
}
inline Exp add(const Exp& e, const Exp& f)
{
    Exp h = e;
    for (double c : f) h = grow(h, c);
    return h;
}
inline Exp neg(Exp e)
{
    for (double& c : e) c = -c;
    return e;
}
inline Exp scale(const Exp& e, double b)
{
    Exp h{0.0};
    for (double c : e)
    {
        double p, q;
        twoProd(c, b, p, q);
        h = grow(grow(h, q), p);
    }
    return h;
}
inline Exp mul(const Exp& e, const Exp& f)
{
    Exp h{0.0};
    for (double c : f) h = add(h, scale(e, c));
    return h;
}
inline Exp prod(double a, double b)
{
    double x, y;
    twoProd(a, b, x, y);
    return grow(Exp{y}, x);
}
inline double top(const Exp& e) { return e.empty() ? 0.0 : e.back(); } // sign of the exact value

// exact 3x3 determinant | x y 1 | of three rows (2D points)
inline Exp det3xy1(const double* a, const double* b, const double* c)
{
    Exp s = prod(a[0], b[1]);
    s = add(s, neg(prod(a[0], c[1])));
    s = add(s, neg(prod(a[1], b[0])));
    s = add(s, prod(a[1], c[0]));
    s = add(s, prod(b[0], c[1]));
    s = add(s, neg(prod(b[1], c[0])));
    return s;
}
// exact 3x3 determinant | x y z | of three rows
inline Exp det3xyz(const double* a, const double* b, const double* c)
{
    Exp s = scale(prod(b[1], c[2]), a[0]);
    s = add(s, neg(scale(prod(b[2], c[1]), a[0])));
    s = add(s, neg(scale(prod(b[0], c[2]), a[1])));
    s = add(s, scale(prod(b[2], c[0]), a[1]));
    s = add(s, scale(prod(b[0], c[1]), a[2]));
    s = add(s, neg(scale(prod(b[1], c[0]), a[2])));
    return s;
}
// exact 4x4 determinant | x y z 1 | of four rows: cofactors along the column of ones
inline Exp det4xyz1(const double* a, const double* b, const double* c, const double* d)
{
    // | a;b;c;d | with last column 1: = -det(b,c,d) + det(a,c,d) - det(a,b,d) + det(a,b,c)
    Exp s = neg(det3xyz(b, c, d));
    s = add(s, det3xyz(a, c, d));
    s = add(s, neg(det3xyz(a, b, d)));
    s = add(s, det3xyz(a, b, c));
    return s;
}
inline Exp lift2(const double* p) { return add(prod(p[0], p[0]), prod(p[1], p[1])); }
inline Exp lift3(const double* p) { return add(add(prod(p[0], p[0]), prod(p[1], p[1])), prod(p[2], p[2])); }

constexpr double kEps = 1.1102230246251565e-16; // 2^-53
constexpr double kOrient2 = (3.0 + 16.0 * kEps) * kEps;
constexpr double kInCircle = (10.0 + 96.0 * kEps) * kEps;
constexpr double kOrient3 = (7.0 + 56.0 * kEps) * kEps;
constexpr double kInSphere = (16.0 + 224.0 * kEps) * kEps;
} // namespace detail

inline double orient2dExact(const double* a, const double* b, const double* c) { return detail::top(detail::det3xy1(a, b, c)); }
inline double orient2d(const double* a, const double* b, const double* c)
{
    const double l = (a[0] - c[0]) * (b[1] - c[1]), r = (a[1] - c[1]) * (b[0] - c[0]);
    const double det = l - r;
    const double bound = detail::kOrient2 * (std::abs(l) + std::abs(r));
    if (det > bound || -det > bound) return det;
    return orient2dExact(a, b, c);
}

inline double incircleExact(const double* a, const double* b, const double* c, const double* d)
{
    using namespace detail;
    // | x y x^2+y^2 1 | rows a, b, c, d, along the lift column: +la*O(bcd) - lb*O(acd) + lc*O(abd) - ld*O(abc)
    Exp s = mul(lift2(a), det3xy1(b, c, d));
    s = add(s, neg(mul(lift2(b), det3xy1(a, c, d))));
    s = add(s, mul(lift2(c), det3xy1(a, b, d)));
    s = add(s, neg(mul(lift2(d), det3xy1(a, b, c))));
    return top(s); // positive inside (sign checked against the translated form, tests/cpp/mimesh_predicates_tests.cpp)
}
inline double incircle(const double* a, const double* b, const double* c, const double* d)
{
    const double adx = a[0] - d[0], ady = a[1] - d[1], bdx = b[0] - d[0], bdy = b[1] - d[1], cdx = c[0] - d[0], cdy = c[1] - d[1];
    const double bc = bdx * cdy - cdx * bdy, ca = cdx * ady - adx * cdy, ab = adx * bdy - bdx * ady;
    const double la = adx * adx + ady * ady, lb = bdx * bdx + bdy * bdy, lc = cdx * cdx + cdy * cdy;
    const double det = la * bc + lb * ca + lc * ab;
    const double perm = (std::abs(bdx * cdy) + std::abs(cdx * bdy)) * la + (std::abs(cdx * ady) + std::abs(adx * cdy)) * lb +
                        (std::abs(adx * bdy) + std::abs(bdx * ady)) * lc;
    const double bound = detail::kInCircle * perm;
    if (det > bound || -det > bound) return det;
    return incircleExact(a, b, c, d);
}

// exact differences (Sterbenz: nearby coordinates subtract without rounding; then the translated determinant is exact
// from far fewer expansion operations): true when every x - y of the rows is exact
inline bool exactDiffs(const double* const* r, int n, const double* o, double (*out)[3])
{
    for (int i = 0; i < n; ++i)
        for (int k = 0; k < 3; ++k)
        {
            double x, y;
            detail::twoSum(r[i][k], -o[k], x, y);
            if (y != 0) return false;
            out[i][k] = x;
        }
    return true;
}
inline double orient3dExact(const double* a, const double* b, const double* c, const double* d)
{
    {
        const double* r[3] = {a, b, c};
        double t[3][3];
        if (exactDiffs(r, 3, d, t)) return detail::top(detail::det3xyz(t[0], t[1], t[2]));
    }
    return detail::top(detail::det4xyz1(a, b, c, d)); // sign convention checked in the tests
}
inline double orient3d(const double* a, const double* b, const double* c, const double* d)
{
    const double adx = a[0] - d[0], ady = a[1] - d[1], adz = a[2] - d[2];
    const double bdx = b[0] - d[0], bdy = b[1] - d[1], bdz = b[2] - d[2];
    const double cdx = c[0] - d[0], cdy = c[1] - d[1], cdz = c[2] - d[2];
    const double bc = bdy * cdz - bdz * cdy, ca = cdy * adz - cdz * ady, ab = ady * bdz - adz * bdy;
    const double det = adx * bc + bdx * ca + cdx * ab;
    const double perm = (std::abs(bdy * cdz) + std::abs(bdz * cdy)) * std::abs(adx) + (std::abs(cdy * adz) + std::abs(cdz * ady)) * std::abs(bdx) +
                        (std::abs(ady * bdz) + std::abs(adz * bdy)) * std::abs(cdx);
    const double bound = detail::kOrient3 * perm;
    if (det > bound || -det > bound) return det;
    return orient3dExact(a, b, c, d);
}

// ---- static filter (one error bound per mesh, in front of the semi-static bound above). When every coordinate
// difference of a call is at most M in absolute value, the permanent of orient3d is at most 6 M^3 (six products of three
// differences), so bound <= kOrient3 * 6 M^3 * (1 + rounding). A determinant beyond staticOrient3d(M) is therefore
// beyond the bound the plain orient3d would compute: the same value is returned without the permanent (9 abs, 4
// products, 5 sums less per call). Otherwise the call goes on exactly as orient3d does: the result (value and sign) is
// the one of orient3d in every case. M: e.g. the largest side of the bounding box of all the points the caller passes
// (it must hold for every call the bound is given to; infinity turns the filter off).
// (Idea: Bartels, Fisikopoulos, Weiser 2022, static filters in front of the semi-static ones; the bound here is the
// crude one from the box, not their per-expression one.)
inline double staticOrient3d(double M) { return detail::kOrient3 * 6.0 * M * M * M * (1.0 + 1e-9); }
inline double orient3d(const double* a, const double* b, const double* c, const double* d, double staticBound)
{
    const double adx = a[0] - d[0], ady = a[1] - d[1], adz = a[2] - d[2];
    const double bdx = b[0] - d[0], bdy = b[1] - d[1], bdz = b[2] - d[2];
    const double cdx = c[0] - d[0], cdy = c[1] - d[1], cdz = c[2] - d[2];
    const double bc = bdy * cdz - bdz * cdy, ca = cdy * adz - cdz * ady, ab = ady * bdz - adz * bdy;
    const double det = adx * bc + bdx * ca + cdx * ab;
    if (det > staticBound || -det > staticBound) return det;
    const double perm = (std::abs(bdy * cdz) + std::abs(bdz * cdy)) * std::abs(adx) + (std::abs(cdy * adz) + std::abs(cdz * ady)) * std::abs(bdx) +
                        (std::abs(ady * bdz) + std::abs(adz * bdy)) * std::abs(cdx);
    const double bound = detail::kOrient3 * perm;
    if (det > bound || -det > bound) return det;
    return orient3dExact(a, b, c, d);
}

// ---- exact insphere without heap allocation. The expansions live in fixed arrays on the stack and are summed by the
// linear-time merge (Shewchuk 1997: fast expansion sum and scale expansion, with zero elimination); the std::vector
// expansions above allocate at every step (~100 us per call, and a mesh with many nearly cospherical points - a graded
// surface grid, ODT flips - asks thousands of times). Only the sign of the result is used (insphere callers compare
// with 0), and it is the sign of the same exact value as insphereExactRef (the vector form, kept for the tests).
namespace detail
{
inline int xProd(double a, double b, double* h) // a * b: 2 components at most
{
    double x, y;
    twoProd(a, b, x, y);
    int n = 0;
    if (y != 0) h[n++] = y;
    h[n++] = x;
    return n;
}
// h = e + f (ne, nf >= 1; h holds ne + nf): merge by magnitude, one two-sum per component
inline int xSum(const double* e, int ne, const double* f, int nf, double* h)
{
    int i = 0, j = 0, k = 0;
    auto next = [&]() -> double {
        if (j >= nf || (i < ne && std::abs(e[i]) <= std::abs(f[j]))) return e[i++];
        return f[j++];
    };
    double q = next();
    for (int t = 1; t < ne + nf; ++t)
    {
        double sm, r;
        twoSum(q, next(), sm, r);
        q = sm;
        if (r != 0) h[k++] = r;
    }
    if (q != 0 || k == 0) h[k++] = q;
    return k;
}
// h = e * b (n >= 1; h holds 2 n)
inline int xScale(const double* e, int n, double b, double* h)
{
    double q, r;
    int k = 0;
    twoProd(e[0], b, q, r);
    if (r != 0) h[k++] = r;
    for (int i = 1; i < n; ++i)
    {
        double p1, p0, sm;
        twoProd(e[i], b, p1, p0);
        twoSum(q, p0, sm, r);
        if (r != 0) h[k++] = r;
        twoSum(p1, sm, q, r);
        if (r != 0) h[k++] = r;
    }
    if (q != 0 || k == 0) h[k++] = q;
    return k;
}
inline void xNeg(double* e, int n)
{
    for (int i = 0; i < n; ++i) e[i] = -e[i];
}
// | x y z | of the rows a, b, c: 24 components at most
inline int xDet3(const double* a, const double* b, const double* c, double* h)
{
    auto minor = [](double p, double q, double r, double s, double* out) { // p q - r s
        double x[2], y[2];
        const int nx = xProd(p, q, x), ny = xProd(-r, s, y);
        return xSum(x, nx, y, ny, out);
    };
    double m[4], t[8], u[8], v[8], w[16];
    int n = minor(b[1], c[2], b[2], c[1], m);
    const int nt = xScale(m, n, a[0], t);
    n = minor(b[2], c[0], b[0], c[2], m);
    const int nu = xScale(m, n, a[1], u);
    n = minor(b[0], c[1], b[1], c[0], m);
    const int nv = xScale(m, n, a[2], v);
    const int nw = xSum(t, nt, u, nu, w);
    return xSum(w, nw, v, nv, h);
}
// | x y z 1 | of the rows a, b, c, d (as det4xyz1): 96 components at most
inline int xDet4(const double* a, const double* b, const double* c, const double* d, double* h)
{
    double p[24], q[24], r[24], s[24], pq[48], rs[48];
    const int np = xDet3(b, c, d, p), nq = xDet3(a, c, d, q), nr = xDet3(a, b, d, r), ns = xDet3(a, b, c, s);
    xNeg(p, np), xNeg(r, nr);
    const int npq = xSum(p, np, q, nq, pq), nrs = xSum(r, nr, s, ns, rs);
    return xSum(pq, npq, rs, nrs, h);
}
inline int xLift3(const double* p, double* h) // x^2 + y^2 + z^2: 6 components at most
{
    double x[2], y[2], z[2], xy[4];
    const int nx = xProd(p[0], p[0], x), ny = xProd(p[1], p[1], y), nz = xProd(p[2], p[2], z);
    const int nxy = xSum(x, nx, y, ny, xy);
    return xSum(xy, nxy, z, nz, h);
}
// h = e * f (ne <= 96, nf <= 6; h holds 2 ne nf <= 1152)
inline int xMul(const double* e, int ne, const double* f, int nf, double* h)
{
    double sc[192], acc[2][1152];
    int n = xScale(e, ne, f[0], acc[0]), cur = 0;
    for (int j = 1; j < nf; ++j)
    {
        const int ns = xScale(e, ne, f[j], sc);
        n = xSum(acc[cur], n, sc, ns, acc[1 - cur]);
        cur = 1 - cur;
    }
    for (int i = 0; i < n; ++i) h[i] = acc[cur][i];
    return n;
}
} // namespace detail
inline double insphereExact(const double* a, const double* b, const double* c, const double* d, const double* e)
{
    using namespace detail;
    double term[1152], lift[6], sum[2][5760];
    int n = 0, cur = 0;
    auto addTerm = [&](const double* dt, int nd, const double* p, bool minus) { // sum += (+/-) lift3(p) * dt
        const int nl = xLift3(p, lift);
        int nt = xMul(dt, nd, lift, nl, term);
        if (minus) xNeg(term, nt);
        if (n == 0)
        {
            for (int i = 0; i < nt; ++i) sum[cur][i] = term[i];
            n = nt;
            return;
        }
        n = xSum(sum[cur], n, term, nt, sum[1 - cur]);
        cur = 1 - cur;
    };
    {
        const double* r[4] = {a, b, c, d};
        double t[4][3];
        if (exactDiffs(r, 4, e, t))
        {
            // the filtered formula on exact differences: (ld abc - lc dab) + (lb cda - la bcd), xyz = det of the rows
            double abc[24], bcd[24], cda[24], dab[24];
            const int n1 = xDet3(t[0], t[1], t[2], abc), n2 = xDet3(t[1], t[2], t[3], bcd), n3 = xDet3(t[2], t[3], t[0], cda), n4 = xDet3(t[3], t[0], t[1], dab);
            addTerm(abc, n1, t[3], false), addTerm(dab, n4, t[2], true), addTerm(cda, n3, t[1], false), addTerm(bcd, n2, t[0], true);
            return sum[cur][n - 1];
        }
    }
    // | x y z l 1 | rows a..e, along the lift column (index 3): sum_i (-1)^(i+3) l_i M_i, M_i = | x y z 1 | of the others
    double m[96];
    int nm = xDet4(b, c, d, e, m);
    addTerm(m, nm, a, true);
    nm = xDet4(a, c, d, e, m), addTerm(m, nm, b, false);
    nm = xDet4(a, b, d, e, m), addTerm(m, nm, c, true);
    nm = xDet4(a, b, c, e, m), addTerm(m, nm, d, false);
    nm = xDet4(a, b, c, d, m), addTerm(m, nm, e, true);
    return sum[cur][n - 1]; // the largest component: the sign of the exact value
}
// the same value by the std::vector expansions (reference for the tests)
inline double insphereExactRef(const double* a, const double* b, const double* c, const double* d, const double* e)
{
    using namespace detail;
    {
        const double* r[4] = {a, b, c, d};
        double t[4][3];
        if (exactDiffs(r, 4, e, t))
        {
            // the filtered formula on exact differences: (ld abc - lc dab) + (lb cda - la bcd), xyz = det of the rows
            const Exp abc = det3xyz(t[0], t[1], t[2]), bcd = det3xyz(t[1], t[2], t[3]), cda = det3xyz(t[2], t[3], t[0]), dab = det3xyz(t[3], t[0], t[1]);
            Exp s = mul(lift3(t[3]), abc);
            s = add(s, neg(mul(lift3(t[2]), dab)));
            s = add(s, mul(lift3(t[1]), cda));
            s = add(s, neg(mul(lift3(t[0]), bcd)));
            return top(s);
        }
    }
    // | x y z l 1 | rows a..e, along the lift column (index 3): sum_i (-1)^(i+3) l_i M_i, M_i = | x y z 1 | of the others
    Exp s = neg(mul(lift3(a), det4xyz1(b, c, d, e)));
    s = add(s, mul(lift3(b), det4xyz1(a, c, d, e)));
    s = add(s, neg(mul(lift3(c), det4xyz1(a, b, d, e))));
    s = add(s, mul(lift3(d), det4xyz1(a, b, c, e)));
    s = add(s, neg(mul(lift3(e), det4xyz1(a, b, c, d))));
    return top(s); // sign convention checked in the tests
}
inline double insphere(const double* a, const double* b, const double* c, const double* d, const double* e)
{
    const double aex = a[0] - e[0], aey = a[1] - e[1], aez = a[2] - e[2];
    const double bex = b[0] - e[0], bey = b[1] - e[1], bez = b[2] - e[2];
    const double cex = c[0] - e[0], cey = c[1] - e[1], cez = c[2] - e[2];
    const double dex = d[0] - e[0], dey = d[1] - e[1], dez = d[2] - e[2];
    const double ab = aex * bey - bex * aey, bc = bex * cey - cex * bey, cd = cex * dey - dex * cey;
    const double da = dex * aey - aex * dey, ac = aex * cey - cex * aey, bd = bex * dey - dex * bey;
    const double abc = aez * bc - bez * ac + cez * ab, bcd = bez * cd - cez * bd + dez * bc;
    const double cda = cez * da + dez * ac + aez * cd, dab = dez * ab + aez * bd + bez * da;
    const double la = aex * aex + aey * aey + aez * aez, lb = bex * bex + bey * bey + bez * bez;
    const double lc = cex * cex + cey * cey + cez * cez, ld = dex * dex + dey * dey + dez * dez;
    const double det = (ld * abc - lc * dab) + (lb * cda - la * bcd);
    // permanent: the same sum with absolute values everywhere
    const double aAB = std::abs(aex * bey) + std::abs(bex * aey), aBC = std::abs(bex * cey) + std::abs(cex * bey), aCD = std::abs(cex * dey) + std::abs(dex * cey);
    const double aDA = std::abs(dex * aey) + std::abs(aex * dey), aAC = std::abs(aex * cey) + std::abs(cex * aey), aBD = std::abs(bex * dey) + std::abs(dex * bey);
    const double pABC = std::abs(aez) * aBC + std::abs(bez) * aAC + std::abs(cez) * aAB, pBCD = std::abs(bez) * aCD + std::abs(cez) * aBD + std::abs(dez) * aBC;
    const double pCDA = std::abs(cez) * aDA + std::abs(dez) * aAC + std::abs(aez) * aCD, pDAB = std::abs(dez) * aAB + std::abs(aez) * aBD + std::abs(bez) * aDA;
    const double perm = ld * pABC + lc * pDAB + lb * pCDA + la * pBCD;
    const double bound = detail::kInSphere * perm;
    if (det > bound || -det > bound) return det;
    return insphereExact(a, b, c, d, e);
}
// static filter of insphere (see staticOrient3d): with every coordinate difference at most M in absolute value the
// permanent is at most 4 lifts (3 M^2 each) x 3 x 2 M^3 = 72 M^5. The same value as insphere in every case.
inline double staticInsphere(double M) { return detail::kInSphere * 72.0 * M * M * M * M * M * (1.0 + 1e-9); }
inline double insphere(const double* a, const double* b, const double* c, const double* d, const double* e, double staticBound)
{
    const double aex = a[0] - e[0], aey = a[1] - e[1], aez = a[2] - e[2];
    const double bex = b[0] - e[0], bey = b[1] - e[1], bez = b[2] - e[2];
    const double cex = c[0] - e[0], cey = c[1] - e[1], cez = c[2] - e[2];
    const double dex = d[0] - e[0], dey = d[1] - e[1], dez = d[2] - e[2];
    const double ab = aex * bey - bex * aey, bc = bex * cey - cex * bey, cd = cex * dey - dex * cey;
    const double da = dex * aey - aex * dey, ac = aex * cey - cex * aey, bd = bex * dey - dex * bey;
    const double abc = aez * bc - bez * ac + cez * ab, bcd = bez * cd - cez * bd + dez * bc;
    const double cda = cez * da + dez * ac + aez * cd, dab = dez * ab + aez * bd + bez * da;
    const double la = aex * aex + aey * aey + aez * aez, lb = bex * bex + bey * bey + bez * bez;
    const double lc = cex * cex + cey * cey + cez * cez, ld = dex * dex + dey * dey + dez * dez;
    const double det = (ld * abc - lc * dab) + (lb * cda - la * bcd);
    if (det > staticBound || -det > staticBound) return det;
    return insphere(a, b, c, d, e);
}
} // namespace pm::mimesh::pred
