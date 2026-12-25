// MiMesh saglam predikatlar (mimesh/mm_predicates.hpp) - bagimsiz birim testleri. Tam isaret, tamsayi koordinatlarla
// __int128 uzerinden hesaplanan kesin determinantla karsilastirilir (hizli cift duyarlik formulunun yanildigi yakin-dejenere
// girdiler dahil).
#include "mimesh/mm_predicates.hpp"
#include <cmath>
#include <cstdio>
#include <limits>
#include <random>

using namespace pm::mimesh::pred;
using i128 = __int128;
static int nPass = 0, nFail = 0;
static void check(const char* what, bool ok, const char* detail = "")
{
    std::printf("%s %s %s\n", ok ? "PASS" : "FAIL", what, detail);
    (ok ? nPass : nFail)++;
}
static int sgn(double x) { return (x > 0) - (x < 0); }
static int sgn(i128 x) { return (x > 0) - (x < 0); }

// exact references with integer coordinates (translated forms: differences exact for |x| < 2^53)
static i128 o2(const long long* a, const long long* b, const long long* c)
{
    return i128(a[0] - c[0]) * (b[1] - c[1]) - i128(a[1] - c[1]) * (b[0] - c[0]);
}
static i128 ic(const long long* a, const long long* b, const long long* c, const long long* d)
{
    const i128 adx = a[0] - d[0], ady = a[1] - d[1], bdx = b[0] - d[0], bdy = b[1] - d[1], cdx = c[0] - d[0], cdy = c[1] - d[1];
    return (adx * adx + ady * ady) * (bdx * cdy - cdx * bdy) + (bdx * bdx + bdy * bdy) * (cdx * ady - adx * cdy) + (cdx * cdx + cdy * cdy) * (adx * bdy - bdx * ady);
}
static i128 o3(const long long* a, const long long* b, const long long* c, const long long* d)
{
    const i128 adx = a[0] - d[0], ady = a[1] - d[1], adz = a[2] - d[2], bdx = b[0] - d[0], bdy = b[1] - d[1], bdz = b[2] - d[2];
    const i128 cdx = c[0] - d[0], cdy = c[1] - d[1], cdz = c[2] - d[2];
    return adx * (bdy * cdz - bdz * cdy) + bdx * (cdy * adz - cdz * ady) + cdx * (ady * bdz - adz * bdy);
}
static i128 is(const long long* a, const long long* b, const long long* c, const long long* d, const long long* e)
{
    i128 m[4][4];
    const long long* p[4] = {a, b, c, d};
    for (int i = 0; i < 4; ++i)
    {
        for (int k = 0; k < 3; ++k) m[i][k] = i128(p[i][k]) - e[k];
        m[i][3] = m[i][0] * m[i][0] + m[i][1] * m[i][1] + m[i][2] * m[i][2];
    }
    // 4x4 determinant by cofactors along the lift column; sign as the double formula (positive inside)
    auto d3 = [&](int r0, int r1, int r2) {
        return m[r0][0] * (m[r1][1] * m[r2][2] - m[r1][2] * m[r2][1]) - m[r0][1] * (m[r1][0] * m[r2][2] - m[r1][2] * m[r2][0]) +
               m[r0][2] * (m[r1][0] * m[r2][1] - m[r1][1] * m[r2][0]);
    };
    return -(m[0][3] * d3(1, 2, 3)) + m[1][3] * d3(0, 2, 3) - m[2][3] * d3(0, 1, 3) + m[3][3] * d3(0, 1, 2);
}
static void toD(const long long* x, double* y, int n)
{
    for (int k = 0; k < n; ++k) y[k] = double(x[k]);
}

int main()
{
    std::mt19937_64 rng(12345);
    // 1. random points: the double formulas and the exact fall-backs agree in sign with the references
    {
        std::uniform_int_distribution<long long> U(-1000000, 1000000);
        int bad2 = 0, badc = 0, bad3 = 0, bads = 0;
        for (int it = 0; it < 20000; ++it)
        {
            long long P[5][3];
            double D[5][3];
            for (int i = 0; i < 5; ++i)
                for (int k = 0; k < 3; ++k) P[i][k] = U(rng);
            for (int i = 0; i < 5; ++i) toD(P[i], D[i], 3);
            bad2 += sgn(orient2d(D[0], D[1], D[2])) != sgn(o2(P[0], P[1], P[2])) || sgn(orient2dExact(D[0], D[1], D[2])) != sgn(o2(P[0], P[1], P[2]));
            badc += sgn(incircle(D[0], D[1], D[2], D[3])) != sgn(ic(P[0], P[1], P[2], P[3])) || sgn(incircleExact(D[0], D[1], D[2], D[3])) != sgn(ic(P[0], P[1], P[2], P[3]));
            bad3 += sgn(orient3d(D[0], D[1], D[2], D[3])) != sgn(o3(P[0], P[1], P[2], P[3])) ||
                    sgn(orient3dExact(D[0], D[1], D[2], D[3])) != sgn(o3(P[0], P[1], P[2], P[3]));
            bads += sgn(insphere(D[0], D[1], D[2], D[3], D[4])) != sgn(is(P[0], P[1], P[2], P[3], P[4])) ||
                    sgn(insphereExact(D[0], D[1], D[2], D[3], D[4])) != sgn(is(P[0], P[1], P[2], P[3], P[4]));
        }
        char d[128];
        std::snprintf(d, sizeof d, "(20000 random integer configurations; wrong signs %d %d %d %d)", bad2, badc, bad3, bads);
        check("random: orient2d / incircle / orient3d / insphere signs exact", bad2 + badc + bad3 + bads == 0, d);
    }
    // 2. nearly collinear points with large coordinates: the plain double formula fails, the predicate does not
    {
        std::uniform_int_distribution<long long> U(0, 1000);
        const long long B = 1LL << 50;
        int bad = 0, naiveBad = 0, zeros = 0;
        for (int it = 0; it < 20000; ++it)
        {
            const long long t = U(rng), s = U(rng);
            long long a[2] = {B, B}, b[2] = {B + 2 * t + 2, B + 2 * t + 2}, c[2] = {B + s, B + s + (it % 3) - 1}; // c on / beside the diagonal
            double A[2], Bd[2], C[2];
            toD(a, A, 2), toD(b, Bd, 2), toD(c, C, 2);
            const int ref = sgn(o2(a, b, c));
            zeros += ref == 0;
            bad += sgn(orient2d(A, Bd, C)) != ref;
            const double naive = (Bd[0] - A[0]) * (C[1] - A[1]) - (Bd[1] - A[1]) * (C[0] - A[0]); // exact here (differences small)
            naiveBad += sgn(naive) != ref;
        }
        char d[128];
        std::snprintf(d, sizeof d, "(20000 near-collinear, %d exactly collinear; wrong %d)", zeros, bad);
        check("orient2d near-collinear at 2^50", bad == 0 && zeros > 0, d);
        // c = k (b - a) + (e, 0), e in {-1, 0, 1}: the exact value is -e * dy, the products are ~k^2 dx dy, so with
        // k^2 dx > 2^53 the plain double formula loses the sign
        int badF = 0, wrongFast = 0;
        std::uniform_int_distribution<long long> DX(1LL << 34, 1LL << 35), DY(1, 1000), K(1LL << 10, 1LL << 11);
        for (int it = 0; it < 20000; ++it)
        {
            const long long dx = DX(rng), dy = DY(rng), k = K(rng);
            long long a[2] = {0, 0}, b[2] = {dx, dy}, c[2] = {k * dx + (it % 3) - 1, k * dy};
            double A[2], Bd[2], C[2];
            toD(a, A, 2), toD(b, Bd, 2), toD(c, C, 2);
            const int ref = sgn(o2(a, b, c));
            badF += sgn(orient2d(A, Bd, C)) != ref;
            const double l = (A[0] - C[0]) * (Bd[1] - C[1]), r = (A[1] - C[1]) * (Bd[0] - C[0]);
            wrongFast += sgn(l - r) != ref;
        }
        std::snprintf(d, sizeof d, "(20000 cases; plain double wrong %d, predicate wrong %d)", wrongFast, badF);
        check("orient2d where plain double arithmetic fails", badF == 0 && wrongFast > 0, d);
    }
    // 3. exactly co-circular / co-spherical points, shifted far from the origin: exact zero
    {
        long long pts[4][2] = {{5, 0}, {3, 4}, {0, 5}, {-4, 3}};
        int bad = 0;
        for (long long off : {0LL, 1LL << 20, (1LL << 24) + 7})
            for (long long sc : {1LL, 1000LL})
            {
                double D[4][2];
                for (int i = 0; i < 4; ++i) D[i][0] = double(pts[i][0] * sc + off), D[i][1] = double(pts[i][1] * sc - off);
                bad += incircle(D[0], D[1], D[2], D[3]) != 0;
            }
        check("incircle: co-circular points give exactly 0", bad == 0);
        long long sp[5][3] = {{3, 0, 4}, {0, 5, 0}, {-4, 0, 3}, {0, -3, 4}, {5, 0, 0}};
        bad = 0;
        for (long long off : {0LL, 1LL << 16, (1LL << 18) + 3})
        {
            double D[5][3];
            for (int i = 0; i < 5; ++i)
                for (int k = 0; k < 3; ++k) D[i][k] = double(sp[i][k] + off);
            bad += insphere(D[0], D[1], D[2], D[3], D[4]) != 0;
        }
        check("insphere: co-spherical points give exactly 0", bad == 0);
        double a[3] = {1e8 + 1, 2e8, 3}, b[3] = {1e8 + 2, 2e8 + 1, 3}, c[3] = {1e8, 2e8 + 5, 3}, d[3] = {1e8 + 9, 2e8 - 4, 3};
        check("orient3d: coplanar points give exactly 0", orient3d(a, b, c, d) == 0);
    }
    // 4. orientation conventions
    {
        double a[2] = {0, 0}, b[2] = {1, 0}, c[2] = {0, 1}, in[2] = {0.2, 0.2}, out[2] = {2, 2};
        check("orient2d > 0 for counter-clockwise", orient2d(a, b, c) > 0 && orient2d(a, c, b) < 0);
        check("incircle > 0 inside, < 0 outside", incircle(a, b, c, in) > 0 && incircle(a, b, c, out) < 0);
        double A[3] = {0, 0, 0}, B[3] = {1, 0, 0}, C[3] = {0, 1, 0}, D[3] = {0, 0, -1}, E[3] = {0.1, 0.1, -0.1}, F[3] = {3, 3, 3};
        check("orient3d > 0 below the counter-clockwise plane", orient3d(A, B, C, D) > 0);
        check("insphere > 0 inside, < 0 outside", insphere(A, B, C, D, E) > 0 && insphere(A, B, C, D, F) < 0);
    }
    // 5. Two-Product is exact (x + y == a * b) without relying on the platform's fma
    {
        std::mt19937_64 g(7);
        int bad = 0;
        for (int i = 0; i < 200000; ++i)
        {
            const long long A = (long long)(g() >> 11) - (1LL << 52), B = (long long)(g() >> 11) - (1LL << 52);
            double x, y;
            pm::mimesh::pred::detail::twoProd(double(A), double(B), x, y);
            const __int128 exact = (__int128)A * B, got = (__int128)x + (__int128)y;
            if (got != exact || std::fabs(y) > std::fabs(x) * 0x1p-52) ++bad;
        }
        check("twoProd exact for random 53-bit integers", bad == 0);
        // information only: is this platform's std::fma exact? (MinGW's was suspected not to be)
        int badFma = 0;
        for (int i = 0; i < 200000; ++i)
        {
            const long long A = (long long)(g() >> 11) - (1LL << 52), B = (long long)(g() >> 11) - (1LL << 52);
            const double x = double(A) * double(B), y = std::fma(double(A), double(B), -x);
            if ((__int128)x + (__int128)y != (__int128)A * B) ++badFma;
        }
        std::printf("INFO std::fma inexact in %d of 200000 products\n", badFma);
    }
    {
        // static filter (staticOrient3d / staticInsphere): the same VALUE as the plain predicate for every call whose
        // coordinate differences are within M: random points in a box of side M, nearly coplanar / cospherical ones
        // (the filter must not decide them), and tiny tets in a large box (the filter decides nothing wrongly)
        std::mt19937_64 g(99);
        int bad3 = 0, bads = 0, fast3 = 0, fasts = 0, n3 = 0;
        for (double M : {1.0, 1e-3, 250.0, 1e6})
        {
            const double s3 = staticOrient3d(M), s5 = staticInsphere(M);
            std::uniform_real_distribution<double> U(0.0, M);
            for (int i = 0; i < 60000; ++i)
            {
                double p[5][3];
                const double scale = i % 3 == 0 ? 1.0 : (i % 3 == 1 ? 1e-3 : 1e-7); // small tets inside the large box
                const double o[3] = {U(g) * (1 - scale), U(g) * (1 - scale), U(g) * (1 - scale)};
                for (auto& q : p)
                    for (int k = 0; k < 3; ++k) q[k] = o[k] + scale * U(g);
                if (i % 5 == 0) // d in the plane of a, b, c up to rounding; e on the sphere up to rounding
                {
                    const double u = U(g) / M, v = U(g) / M;
                    for (int k = 0; k < 3; ++k) p[3][k] = p[0][k] + u * (p[1][k] - p[0][k]) + v * (p[2][k] - p[0][k]);
                    for (int k = 0; k < 3; ++k) p[4][k] = p[0][k];
                    p[4][0] = p[0][0] + (p[1][0] - p[0][0]) * 1e-17;
                }
                const double a = orient3d(p[0], p[1], p[2], p[3]), b = orient3d(p[0], p[1], p[2], p[3], s3);
                if (!(a == b)) ++bad3;
                ++n3;
                // filter taken: the determinant is beyond the static bound
                const double c = insphere(p[0], p[1], p[2], p[3], p[4]), d = insphere(p[0], p[1], p[2], p[3], p[4], s5);
                if (!(c == d)) ++bads;
                if (std::abs(a) > s3) ++fast3;
                if (std::abs(c) > s5) ++fasts;
                // an infinite bound is the plain predicate
                if (!(orient3d(p[0], p[1], p[2], p[3], std::numeric_limits<double>::infinity()) == a)) ++bad3;
            }
        }
        char d[160];
        std::snprintf(d, sizeof d, "orient3d: %d / %d decided by the static bound; insphere: %d", fast3, n3, fasts);
        check("static filter: orient3d / insphere give the value of the plain predicate", bad3 + bads == 0, d);
        check("static filter: decides part of the calls", fast3 > 0 && fasts > 0, d);
        // the bound really is above the semi-static one: brute force over signs at the corners of the box
        double worst = 0;
        for (int m = 0; m < 512; ++m)
        {
            double q[3][3];
            for (int i = 0; i < 9; ++i) q[i / 3][i % 3] = (m >> i & 1) ? 1.0 : -1.0;
            const double perm = (std::abs(q[1][1] * q[2][2]) + std::abs(q[1][2] * q[2][1])) * std::abs(q[0][0]) + (std::abs(q[2][1] * q[0][2]) + std::abs(q[2][2] * q[0][1])) * std::abs(q[1][0]) +
                                (std::abs(q[0][1] * q[1][2]) + std::abs(q[0][2] * q[1][1])) * std::abs(q[2][0]);
            worst = std::max(worst, perm);
        }
        check("static filter: permanent at most 6 M^3", worst <= 6.0 && staticOrient3d(1.0) >= detail::kOrient3 * worst);
    }
    std::printf("\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}
