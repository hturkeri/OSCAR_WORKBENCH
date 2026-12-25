// olcut.hpp - bagimsiz ("native") poly ag geometrisi ve kalite olcutleri; tanimlar OpenFOAM v1912 primitiveMesh ile ayni
// (yuz merkezi yelpazesi, hucre piramit merkezi, nonOrthogonality, faceSkewness, checkConcaveCells planarCos 1e-6).
#ifndef OLCUT_HPP
#define OLCUT_HPP
#include "foam_oku.hpp"
#include <algorithm>
#include <array>
namespace foam
{
struct Geo { std::vector<V> fC, fS, cC; std::vector<double> flat, vol; std::vector<int> cs, cf; };
inline void yuzGeo(const std::vector<V>& P, const int* v, int n, V& C, V& S, double& flat)
{
    V a; for (int i = 0; i < n; ++i) a = a + P[size_t(v[i])];
    a = (1.0 / n) * a; V s, ac; double A = 0;
    for (int i = 0; i < n; ++i) { const V p = P[size_t(v[i])], q = P[size_t(v[(i + 1) % n])], k = 0.5 * cross(p - a, q - a); const double m = mag(k); s = s + k, A += m, ac = ac + (m / 3) * (p + q + a); }
    S = s, C = A > 0 ? (1 / A) * ac : a, flat = A > 0 ? mag(s) / A : 1;
}
inline void hucreYuz(const Mesh& m, std::vector<int>& cs, std::vector<int>& cf)
{
    const int nF = int(m.owner.size()), nI = int(m.neigh.size());
    cs.assign(size_t(m.nCells) + 1, 0);
    for (int f = 0; f < nF; ++f) { cs[size_t(m.owner[size_t(f)]) + 1]++; if (f < nI) cs[size_t(m.neigh[size_t(f)]) + 1]++; }
    for (int c = 0; c < m.nCells; ++c) cs[size_t(c) + 1] += cs[size_t(c)];
    cf.resize(size_t(cs.back())); std::vector<int> k(cs.begin(), cs.end() - 1);
    for (int f = 0; f < nF; ++f) { cf[size_t(k[size_t(m.owner[size_t(f)])]++)] = f; if (f < nI) cf[size_t(k[size_t(m.neigh[size_t(f)])]++)] = f; }
}
inline void hucreGeo(const Mesh& m, Geo& g, int c)
{
    const int b = g.cs[size_t(c)], e = g.cs[size_t(c) + 1]; V x, cc; double v = 0;
    for (int k = b; k < e; ++k) x = x + g.fC[size_t(g.cf[size_t(k)])];
    x = (1.0 / std::max(1, e - b)) * x;
    for (int k = b; k < e; ++k) { const size_t f = size_t(g.cf[size_t(k)]); const double pv = (m.owner[f] == c ? 1 : -1) * dot(g.fS[f], g.fC[f] - x) / 3; v += pv, cc = cc + pv * (0.75 * g.fC[f] + 0.25 * x); }
    g.vol[size_t(c)] = v, g.cC[size_t(c)] = v > 0 ? (1 / v) * cc : x;
}
inline Geo geo(const Mesh& m)
{
    Geo g; const int nF = int(m.owner.size());
    hucreYuz(m, g.cs, g.cf); g.fC.resize(size_t(nF)), g.fS.resize(size_t(nF)), g.flat.resize(size_t(nF)), g.cC.resize(size_t(m.nCells)), g.vol.resize(size_t(m.nCells));
#pragma omp parallel for schedule(static)
    for (int f = 0; f < nF; ++f) yuzGeo(m.pts, m.fv.data() + m.fs[size_t(f)], int(m.fs[size_t(f) + 1] - m.fs[size_t(f)]), g.fC[size_t(f)], g.fS[size_t(f)], g.flat[size_t(f)]);
#pragma omp parallel for schedule(static)
    for (int c = 0; c < m.nCells; ++c) hucreGeo(m, g, c);
    return g;
}
inline double yuzAci(const Mesh& m, const Geo& g, int f) // [derece], ic yuz
{
    const V d = g.cC[size_t(m.neigh[size_t(f)])] - g.cC[size_t(m.owner[size_t(f)])]; const double k = mag(d) * mag(g.fS[size_t(f)]);
    return k > 0 ? std::acos(std::max(-1.0, std::min(1.0, dot(d, g.fS[size_t(f)]) / k))) * 57.29577951308232 : 180;
}
inline double yuzCarpik(const Mesh& m, const Geo& g, int f)
{
    const size_t F = size_t(f); const V o = g.cC[size_t(m.owner[F])], Cf = g.fC[F], S = g.fS[F], Cpf = Cf - o; const bool ic = F < m.neigh.size(); V d;
    if (ic) d = g.cC[size_t(m.neigh[F])] - o; else { const double a = mag(S); const V n = (1 / (a + 1e-300)) * S; d = dot(n, Cpf) * n; }
    const V sv = Cpf - (dot(S, Cpf) / (dot(S, d) + 1e-300)) * d; const double sm = mag(sv); const V sh = (1 / (sm + 1e-300)) * sv;
    double fd = (ic ? 0.2 : 0.4) * mag(d) + 1e-300;
    for (int64_t k = m.fs[F]; k < m.fs[F + 1]; ++k) fd = std::max(fd, std::fabs(dot(sh, m.pts[size_t(m.fv[size_t(k)])] - Cf)));
    return sm / fd;
}
inline bool icbukey(const Mesh& m, const Geo& g, int c)
{
    for (int i = g.cs[size_t(c)]; i < g.cs[size_t(c) + 1]; ++i)
    {
        const size_t f = size_t(g.cf[size_t(i)]); V n = (m.owner[f] == c ? 1.0 : -1.0) * g.fS[f]; n = (1 / (mag(n) + 1e-300)) * n;
        for (int j = g.cs[size_t(c)]; j < g.cs[size_t(c) + 1]; ++j) if (j != i) { V d = g.fC[size_t(g.cf[size_t(j)])] - g.fC[f]; d = (1 / (mag(d) + 1e-300)) * d; if (dot(d, n) > -1e-6) return true; }
    }
    return false;
}
// ortogonal kalite: min_yuz(A.df, A.dn) (ic yuzlerde ikisi), sinir yuzunde yalniz ilki
inline double oq(const Mesh& m, const Geo& g, int c)
{
    double q = 1;
    for (int i = g.cs[size_t(c)]; i < g.cs[size_t(c) + 1]; ++i)
    {
        const size_t f = size_t(g.cf[size_t(i)]); const bool o = m.owner[f] == c; const V A = (o ? 1.0 : -1.0) * g.fS[f], df = g.fC[f] - g.cC[size_t(c)]; const double a = mag(A);
        q = std::min(q, dot(A, df) / (a * mag(df) + 1e-300));
        if (f < m.neigh.size()) { const V dn = g.cC[size_t(o ? m.neigh[f] : m.owner[f])] - g.cC[size_t(c)]; q = std::min(q, dot(A, dn) / (a * mag(dn) + 1e-300)); }
    }
    return q;
}
struct Ozet
{
    int nC = 0, nF = 0, nI = 0, nP = 0, negHacim = 0, negPiramit = 0, icbukeyH = 0, no70 = 0, sk4 = 0, azYuz = 0, acik = 0, oq01 = 0, oq02 = 0, baglanti = 0, ihmalYuz = 0;
    double hacim = 0, minV = 0, noMax = 0, noOrt = 0, noP99 = 0, skMax = 0, skP99 = 0, arMax = 0, arP99 = 0, flatMin = 1, oqMin = 1, oqP1 = 0, oqOrt = 0, vrMax = 0, vrP99 = 0, yuzOrt = 0, minAlanOran = 1; int yuzMax = 0;
    std::vector<std::pair<std::string, double>> yamaAlan;
};
inline double yuzdelik(std::vector<double> v, double p) { if (v.empty()) return 0; const size_t k = std::min(v.size() - 1, size_t(p * double(v.size()))); std::nth_element(v.begin(), v.begin() + long(k), v.end()); return v[k]; }
inline Ozet olc(const Mesh& m, const Geo& g)
{
    Ozet o; o.nC = m.nCells, o.nF = int(m.owner.size()), o.nI = int(m.neigh.size()), o.nP = int(m.pts.size()); o.minV = 1e300;
    std::vector<double> no(static_cast<size_t>(o.nI)), sk(static_cast<size_t>(o.nF)), ar(static_cast<size_t>(o.nC)), q(static_cast<size_t>(o.nC)), vr(static_cast<size_t>(o.nI)); std::vector<char> ib(static_cast<size_t>(o.nC));
#pragma omp parallel for schedule(static)
    for (int f = 0; f < o.nF; ++f) { sk[size_t(f)] = yuzCarpik(m, g, f); if (f < o.nI) { no[size_t(f)] = yuzAci(m, g, f); const double a = std::fabs(g.vol[size_t(m.owner[size_t(f)])]) + 1e-300, b = std::fabs(g.vol[size_t(m.neigh[size_t(f)])]) + 1e-300; vr[size_t(f)] = std::max(a / b, b / a); } }
#pragma omp parallel for schedule(dynamic, 512)
    for (int c = 0; c < o.nC; ++c)
    {
        V s; double S = 0; for (int i = g.cs[size_t(c)]; i < g.cs[size_t(c) + 1]; ++i) { const V A = g.fS[size_t(g.cf[size_t(i)])]; s = s + V{std::fabs(A.x), std::fabs(A.y), std::fabs(A.z)}, S += mag(A); }
        const double mx = std::max({s.x, s.y, s.z}), mn = std::min({s.x, s.y, s.z}); // v1912 cellClosedness: iki olcunun buyugu
        ar[size_t(c)] = std::max(mx / (mn + 1e-300), S / 6 / std::pow(std::max(1e-300, g.vol[size_t(c)]), 2.0 / 3)), ib[size_t(c)] = icbukey(m, g, c), q[size_t(c)] = oq(m, g, c);
    }
    double t = 0; for (int f = 0; f < o.nI; ++f) { t += no[size_t(f)], o.no70 += no[size_t(f)] > 70, o.baglanti += m.owner[size_t(f)] >= m.neigh[size_t(f)]; } o.noOrt = o.nI ? t / o.nI : 0;
    for (int f = 0; f < o.nF; ++f)
    {
        o.sk4 += sk[size_t(f)] > 4, o.flatMin = std::min(o.flatMin, g.flat[size_t(f)]);
        const V A = g.fS[size_t(f)], C = g.fC[size_t(f)]; bool n = !(dot(A, C - g.cC[size_t(m.owner[size_t(f)])]) > 0); if (f < o.nI) n = n || !(dot(A, g.cC[size_t(m.neigh[size_t(f)])] - C) > 0); o.negPiramit += n;
        if (m.fs[size_t(f) + 1] - m.fs[size_t(f)] < 3) o.baglanti++;
    }
    for (int c = 0; c < o.nC; ++c)
    {
        const double v = g.vol[size_t(c)]; o.hacim += v, o.minV = std::min(o.minV, v), o.negHacim += !(v > 0), o.icbukeyH += ib[size_t(c)], o.oqMin = std::min(o.oqMin, q[size_t(c)]), o.oq01 += q[size_t(c)] < 0.1, o.oq02 += q[size_t(c)] < 0.2, o.oqOrt += q[size_t(c)] / o.nC;
        const int nf = g.cs[size_t(c) + 1] - g.cs[size_t(c)]; o.yuzMax = std::max(o.yuzMax, nf), o.azYuz += nf < 4, o.yuzOrt += double(nf) / o.nC; V s; double S = 0, aMin = 1e300;
        for (int i = g.cs[size_t(c)]; i < g.cs[size_t(c) + 1]; ++i) { const size_t f = size_t(g.cf[size_t(i)]); s = s + (m.owner[f] == c ? 1.0 : -1.0) * g.fS[f], S += mag(g.fS[f]), aMin = std::min(aMin, mag(g.fS[f])); }
        o.acik += mag(s) > 1e-6 * S; const double oran = aMin / (S / nf); o.minAlanOran = std::min(o.minAlanOran, oran), o.ihmalYuz += oran < 1e-3;
    }
    auto mk = [](const std::vector<double>& v) { return v.empty() ? 0.0 : *std::max_element(v.begin(), v.end()); };
    o.noMax = mk(no), o.noP99 = yuzdelik(no, .99), o.skMax = mk(sk), o.skP99 = yuzdelik(sk, .99), o.arMax = mk(ar), o.arP99 = yuzdelik(ar, .99), o.oqP1 = yuzdelik(q, .01), o.vrMax = mk(vr), o.vrP99 = yuzdelik(vr, .99);
    for (const Yama& y : m.yama) { double A = 0; for (int f = y.bas; f < y.bas + y.n; ++f) A += mag(g.fS[size_t(f)]); o.yamaAlan.push_back({y.ad, A}); }
    return o;
}
inline void yaz(const Ozet& o, FILE* h = stdout)
{
    std::fprintf(h, "{\"hucre\":%d,\"yuz\":%d,\"icYuz\":%d,\"nokta\":%d,\"negHacim\":%d,\"negPiramit\":%d,\"acikHucre\":%d,\"baglantiHatasi\":%d,\"azYuzluHucre\":%d,\"hacim\":%.12g,\"minHacim\":%.6g,"
        "\"noMax\":%.4f,\"noOrt\":%.4f,\"noP99\":%.3f,\"no70\":%d,\"skMax\":%.4f,\"skP99\":%.4f,\"sk4\":%d,\"arMax\":%.3f,\"arP99\":%.3f,\"icbukey\":%d,\"flatMin\":%.4f,\"oqMin\":%.4f,\"oqP1\":%.4f,\"oqOrt\":%.4f,\"oq01\":%d,\"oq02\":%d,\"vrMax\":%.2f,\"vrP99\":%.3f,\"yuzOrt\":%.3f,\"yuzMax\":%d,\"minAlanOran\":%.3g,\"cokKucukYuzluHucre\":%d,\"yama\":{",
        o.nC, o.nF, o.nI, o.nP, o.negHacim, o.negPiramit, o.acik, o.baglanti, o.azYuz, o.hacim, o.minV, o.noMax, o.noOrt, o.noP99, o.no70, o.skMax, o.skP99, o.sk4, o.arMax, o.arP99, o.icbukeyH, o.flatMin, o.oqMin, o.oqP1, o.oqOrt, o.oq01, o.oq02, o.vrMax, o.vrP99, o.yuzOrt, o.yuzMax, o.minAlanOran, o.ihmalYuz);
    for (size_t i = 0; i < o.yamaAlan.size(); ++i) std::fprintf(h, "%s\"%s\":%.10g", i ? "," : "", o.yamaAlan[i].first.c_str(), o.yamaAlan[i].second);
    std::fprintf(h, "}}\n");
}
} // namespace foam
#endif
