// sisirme <polyMesh (katmansiz)> <cikti kasasi> --yama a,b --n 3 --h1 <m> --buyume 1.2 [--R 5] [--adim 1] [--no 70] [--sk 4]
// Ag SONRASI sinir tabakasi sisirme: duvar noktalari ic normal boyunca toplam kalinlik kadar iceri tasinir, tasima ic aga Wendland C2
// cekirdekli RBF ile yayilir (destek R x T), duvarla tasinan yuzey arasina n kat prizma konur. Bagimsiz deney; polyMesher'a bagli degildir.
//   RBF: butun duvar noktalari denetim noktasi, seyrek SPD dizge, Jacobi on kosullu CG (toplamlar sabit bloklu: is parcacigindan bagimsiz)
//   Kabul / geri alma: aci, carpiklik ya da hacim siniri asilan yildizlarin duvar noktalarinda kalinlik 0,6 ile kisilir (komsuya en cok
//   1,3 kat fark), alan bastan kurulur. Kalinlik orani 0,3'un altina inmek isterse ya da 12 turda duzelmezse BASARISIZ: cikti yazilmaz.
#include "dny_yildiz.hpp"
#include "foam_yaz.hpp"
#include <chrono>
#include <map>
#include <set>
#include <unordered_map>
using namespace foam;
static double top(const std::vector<double>& v) { const long n = long(v.size()), B = 4096, nb = (n + B - 1) / B; std::vector<double> s(static_cast<size_t>(nb));
#pragma omp parallel for schedule(static)
    for (long b = 0; b < nb; ++b) { double t = 0; for (long i = b * B; i < std::min(n, (b + 1) * B); ++i) t += v[size_t(i)]; s[size_t(b)] = t; }
    double t = 0; for (double x : s) t += x; return t; }
static double wendland(double r) { if (r >= 1) return 0; const double q = (1 - r) * (1 - r); return q * q * (4 * r + 1); }
struct Izgara // noktalari R kenarli hucrelere ayirir
{
    double R; const std::vector<V>& P; std::unordered_map<int64_t, std::vector<int>> h;
    static int64_t key(int64_t i, int64_t j, int64_t k) { return ((i + (1 << 20)) << 42) | ((j + (1 << 20)) << 21) | (k + (1 << 20)); }
    Izgara(const std::vector<V>& p, double r) : R(r), P(p) { for (size_t i = 0; i < p.size(); ++i) h[key(int64_t(std::floor(p[i].x / R)), int64_t(std::floor(p[i].y / R)), int64_t(std::floor(p[i].z / R)))].push_back(int(i)); }
    template <class F> void yakin(V x, F&& f) const { const int64_t a = int64_t(std::floor(x.x / R)), b = int64_t(std::floor(x.y / R)), c = int64_t(std::floor(x.z / R)); for (int64_t i = a - 1; i <= a + 1; ++i) for (int64_t j = b - 1; j <= b + 1; ++j) for (int64_t k = c - 1; k <= c + 1; ++k) if (auto it = h.find(key(i, j, k)); it != h.end()) for (int q : it->second) { const double r = mag(P[size_t(q)] - x) / R; if (r < 1) f(q, r); } }
};
int main(int ac, char** av)
{
    auto se = [&](const char* k, const char* v) { for (int i = 3; i + 1 < ac; ++i) if (!std::strcmp(av[i], k)) return std::string(av[i + 1]); return std::string(v); }; auto sd = [&](const char* k, const char* v) { return std::atof(se(k, v).c_str()); };
    const Mesh m0 = oku(av[1]); const int n = int(sd("--n", "3")); const double h1 = sd("--h1", "1e-4"), gr = sd("--buyume", "1.2"), Rk = sd("--R", "5"), noS = sd("--no", "70"), skS = sd("--sk", "4"); const int adim = int(sd("--adim", "1"));
    const std::string ym = "," + se("--yama", "duvar") + ","; const auto t0 = std::chrono::steady_clock::now(); double T = 0, h = h1; std::vector<double> s(size_t(n) + 1, 0); for (int k = 0; k < n; ++k, h *= gr) T += h, s[size_t(k) + 1] = T; for (double& x : s) x /= T;
    const size_t nF = m0.owner.size(), nI = m0.neigh.size(), nP = m0.pts.size(); std::vector<int> yid(nF, -1); std::vector<char> duvar(nF, 0);
    for (size_t y = 0; y < m0.yama.size(); ++y) for (int f = m0.yama[y].bas; f < m0.yama[y].bas + m0.yama[y].n; ++f) yid[size_t(f)] = int(y), duvar[size_t(f)] = ym.find("," + m0.yama[y].ad + ",") != std::string::npos;
    const Geo g0 = geo(m0); const Ozet once = olc(m0, g0); std::vector<int> wId(nP, -1), W; std::vector<std::vector<V>> nw(nP), nd(nP); // duvar / oteki yama yuz normalleri (disari)
    for (size_t f = nI; f < nF; ++f) { const V u = (1 / mag(g0.fS[f])) * g0.fS[f]; for (int64_t k = m0.fs[f]; k < m0.fs[f + 1]; ++k) { const size_t p = size_t(m0.fv[size_t(k)]); (duvar[f] ? nw : nd)[p].push_back(u); if (duvar[f] && wId[p] < 0) wId[p] = int(W.size()), W.push_back(int(p)); } }
    auto teget = [&](size_t p, V d) { for (int it = 0; it < 8; ++it) for (const V& u : nd[p]) d = d - dot(d, u) * u; return d; }; // oteki sinirlarda kayarak (duzlem varsayimi)
    std::vector<V> yon(W.size()); double gorMin = 1;
    for (size_t i = 0; i < W.size(); ++i)
    {
        const size_t p = size_t(W[i]); V d; std::vector<double> w(nw[p].size(), 1.0);
        for (int it = 0; it < 60; ++it) { d = V(); for (size_t k = 0; k < w.size(); ++k) d = d - w[k] * nw[p][k]; d = teget(p, d); d = (1 / (mag(d) + 1e-300)) * d; size_t e = 0; double q = 9; for (size_t k = 0; k < w.size(); ++k) if (-dot(d, nw[p][k]) < q) q = -dot(d, nw[p][k]), e = k; w[e] += 0.15 * double(w.size()) / (1 + it * 0.3); }
        double q = 9; for (const V& u : nw[p]) q = std::min(q, -dot(d, u)); gorMin = std::min(gorMin, q); yon[i] = (1 / std::max(0.5, q)) * d; // en kotu yuze dik kalinlik korunur (uzama <= 2)
    }
    std::vector<std::vector<int>> kw(W.size()); for (size_t f = nI; f < nF; ++f) if (duvar[f]) { const int64_t a = m0.fs[f], b = m0.fs[f + 1]; for (int64_t k = a; k < b; ++k) { const int p = wId[size_t(m0.fv[size_t(k)])], q = wId[size_t(m0.fv[size_t(k + 1 < b ? k + 1 : a)])]; kw[size_t(p)].push_back(q), kw[size_t(q)].push_back(p); } }
    std::vector<double> kal(W.size(), 1); Mesh y; int tur = 0, kot = 0, cgIt = 0; double sRbf = 0, enB = 0; size_t sifirDegil = 0; bool tamam = false; Ozet son; double hizKal = 1;
    std::vector<int> prW(nP, -1); // ic noktanin en yakin duvar noktasi (geri alma icin)
    for (; tur < 12; ++tur)
    {
        std::vector<V> P = m0.pts;
        for (int ad = 0; ad < adim; ++ad)
        {
            const auto t1 = std::chrono::steady_clock::now(); const double R = Rk * T; std::vector<V> X(W.size()); for (size_t i = 0; i < W.size(); ++i) X[i] = P[size_t(W[i])]; const Izgara G(X, R); const long N = long(W.size());
            std::vector<std::vector<std::pair<int, double>>> A(W.size());
#pragma omp parallel for schedule(dynamic, 64)
            for (long i = 0; i < N; ++i) G.yakin(X[size_t(i)], [&](int q, double r) { A[size_t(i)].push_back({q, wendland(r) + (q == i ? 1e-6 : 0)}); });
            sifirDegil = 0; for (auto& a : A) sifirDegil += a.size();
            std::vector<double> c[3]; double V::*ek[3] = {&V::x, &V::y, &V::z};
            for (int e = 0; e < 3; ++e)
            {
                std::vector<double> b(W.size()), x(W.size(), 0), r, p, Ap(W.size()), t(W.size()); for (size_t i = 0; i < W.size(); ++i) b[i] = kal[i] * T / adim * (yon[i].*ek[e]);
                r = b, p = r; for (size_t i = 0; i < b.size(); ++i) t[i] = r[i] * r[i]; double rr = top(t); const double bb = rr; int it = 0;
                for (; it < 2000 && rr > 1e-14 * bb && rr > 0; ++it)
                {
#pragma omp parallel for schedule(static)
                    for (long i = 0; i < N; ++i) { double q = 0; for (auto& [j, w] : A[size_t(i)]) q += w * p[size_t(j)]; Ap[size_t(i)] = q, t[size_t(i)] = q * p[size_t(i)]; }
                    const double al = rr / top(t);
#pragma omp parallel for schedule(static)
                    for (long i = 0; i < N; ++i) x[size_t(i)] += al * p[size_t(i)], r[size_t(i)] -= al * Ap[size_t(i)], t[size_t(i)] = r[size_t(i)] * r[size_t(i)];
                    const double r2 = top(t), be = r2 / rr; rr = r2;
#pragma omp parallel for schedule(static)
                    for (long i = 0; i < N; ++i) p[size_t(i)] = r[size_t(i)] + be * p[size_t(i)];
                }
                cgIt = std::max(cgIt, it), c[e].swap(x);
            }
            std::vector<V> Y = P;
#pragma omp parallel for schedule(dynamic, 512)
            for (long p = 0; p < long(nP); ++p)
            {
                V d; double en = 9; if (wId[size_t(p)] >= 0) { const size_t i = size_t(wId[size_t(p)]); Y[size_t(p)] = P[size_t(p)] + (kal[i] * T / adim) * yon[i], prW[size_t(p)] = int(i); continue; }
                int e = -1; G.yakin(P[size_t(p)], [&](int q, double r) { const double w = wendland(r); d = d + V{w * c[0][size_t(q)], w * c[1][size_t(q)], w * c[2][size_t(q)]}; if (r < en || (r == en && q < e)) en = r, e = q; });
                if (e < 0) continue; if (ad == 0) prW[size_t(p)] = e; Y[size_t(p)] = P[size_t(p)] + teget(size_t(p), d);
            }
            P.swap(Y); sRbf += std::chrono::duration<double>(std::chrono::steady_clock::now() - t1).count();
        }
        // kat prizmalar: ic noktalar numarasini korur (tasinan yuzey), duzey k = 0 .. n-1 (0: gercek duvar) yeni noktalar
        y = Mesh(); y.pts = P; auto dz = [&](int p, int k) { return k == n ? p : int(nP) + wId[size_t(p)] * n + k; }; for (size_t i = 0; i < W.size(); ++i) for (int k = 0; k < n; ++k) y.pts.push_back(m0.pts[size_t(W[i])] + s[size_t(k)] * (P[size_t(W[i])] - m0.pts[size_t(W[i])]));
        struct Yz { std::vector<int> v; int o, ne; }; std::vector<Yz> ic; std::vector<std::vector<Yz>> sn(m0.yama.size()); std::vector<int> pr(nF, -1); int nc = m0.nCells; std::map<std::pair<int, int>, std::pair<int, int>> kn; // kenar -> (duvar yuzu, oteki yuz)
        for (size_t f = 0; f < nF; ++f) { Yz z{{m0.fv.begin() + m0.fs[f], m0.fv.begin() + m0.fs[f + 1]}, m0.owner[f], f < nI ? m0.neigh[f] : -1}; if (f < nI) { ic.push_back(z); continue; } if (!duvar[f]) { sn[size_t(yid[f])].push_back(z); for (size_t k = 0; k < z.v.size(); ++k) { const int a = z.v[k], b = z.v[(k + 1) % z.v.size()]; if (wId[size_t(a)] >= 0 && wId[size_t(b)] >= 0) { auto it = kn.emplace(std::minmax(a, b), std::pair<int, int>{-1, int(f)}); it.first->second.second = int(f); } } continue; } pr[f] = nc, nc += n; }
        for (size_t f = nI; f < nF; ++f) if (duvar[f])
        {
            const std::vector<int> v(m0.fv.begin() + m0.fs[f], m0.fv.begin() + m0.fs[f + 1]); auto kat = [&](int k) { std::vector<int> r; for (int p : v) r.push_back(dz(p, k)); return r; }; const int b0 = pr[f]; // hucre b0 + k: duzey k .. k+1
            ic.push_back({v, m0.owner[f], b0 + n - 1}); for (int k = 1; k < n; ++k) ic.push_back({kat(k), b0 + k, b0 + k - 1}); sn[size_t(yid[f])].push_back({kat(0), b0, -1});
            for (size_t i = 0; i < v.size(); ++i) { const int a = v[i], b = v[(i + 1) % v.size()]; auto it = kn.find(std::minmax(a, b)); auto yan = [&](int k) { return std::vector<int>{dz(a, k + 1), dz(b, k + 1), dz(b, k), dz(a, k)}; };
                if (it != kn.end() && it->second.second >= 0) for (int k = 0; k < n; ++k) sn[size_t(yid[size_t(it->second.second)])].push_back({yan(k), b0 + k, -1});
                else if (it != kn.end()) for (int k = 0; k < n; ++k) ic.push_back({yan(k), b0 + k, pr[size_t(it->second.first)] + k}); else kn[std::minmax(a, b)] = {int(f), -1}; }
        }
        y.fs.assign(1, 0); y.nCells = nc; auto ko = [&](const Yz& z) { y.fv.insert(y.fv.end(), z.v.begin(), z.v.end()), y.fs.push_back(int64_t(y.fv.size())), y.owner.push_back(z.o); if (z.ne >= 0) y.neigh.push_back(z.ne); };
        for (auto& z : ic) ko(z); for (size_t q = 0; q < sn.size(); ++q) { y.yama.push_back({m0.yama[q].ad, m0.yama[q].tip, int(y.owner.size()), int(sn[q].size())}); for (auto& z : sn[q]) ko(z); } sirala(y);
        const Geo g = geo(y); std::set<int> kis; const int yI = int(y.neigh.size()); kot = 0; auto isaret = [&](int f) { for (int64_t k = y.fs[size_t(f)]; k < y.fs[size_t(f) + 1]; ++k) { int p = y.fv[size_t(k)]; const int w = p >= int(nP) ? (p - int(nP)) / n : prW[size_t(p)]; if (w >= 0) kis.insert(w); } };
        for (int f = 0; f < int(y.owner.size()); ++f) { const V S = g.fS[size_t(f)], C = g.fC[size_t(f)]; bool b = !(dot(S, C - g.cC[size_t(y.owner[size_t(f)])]) > 0) || yuzCarpik(y, g, f) > skS || (f < yI && (!(dot(S, g.cC[size_t(y.neigh[size_t(f)])] - C) > 0) || yuzAci(y, g, f) > noS)); if (b) ++kot, isaret(f); }
        for (int c = 0; c < y.nCells; ++c) if (!(g.vol[size_t(c)] > 0)) for (int k = g.cs[size_t(c)]; k < g.cs[size_t(c) + 1]; ++k) isaret(g.cf[size_t(k)]), ++kot;
        std::fprintf(stderr, "tur %d: sinir asan yuz %d, kisilan nokta %zu\n", tur, kot, kis.size()); if (kis.empty()) { tamam = kot == 0; son = olc(y, g); ++tur; break; }
        for (int w : kis) kal[size_t(w)] *= 0.6;
        for (int it = 0; it < 50; ++it) { bool d = false; for (size_t i = 0; i < W.size(); ++i) for (int j : kw[i]) if (kal[i] > 1.3 * kal[size_t(j)]) kal[i] = 1.3 * kal[size_t(j)], d = true; if (!d) break; }
        hizKal = *std::min_element(kal.begin(), kal.end()); if (hizKal < 0.3) { ++tur; break; }
    }
    double ort = 0; for (double k : kal) ort += k / double(kal.size()); long kisik = 0; for (double k : kal) kisik += k < 1; for (size_t i = 0; i < W.size(); ++i) enB = std::max(enB, kal[i] * T * mag(yon[i]));
    std::printf("{\"tamam\":%s,\"tur\":%d,\"duvarNokta\":%zu,\"kalinlik\":%.6g,\"kalOran\":{\"min\":%.3f,\"ort\":%.4f,\"kisik\":%ld},\"gorusMin\":%.3f,\"rbf\":{\"R\":%.6g,\"sifirDegil\":%zu,\"cg\":%d,\"sure_s\":%.3f},\"enBuyukTasima\":%.6g,\"sure_s\":%.3f,\"kalanKotu\":%d,\n\"once\":", tamam ? "true" : "false", tur, W.size(), T, hizKal, ort, kisik, gorMin, Rk * T, sifirDegil, cgIt, sRbf, enB, std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(), kot);
    yaz(once); if (tamam) { yaz(y, av[2]); std::printf(",\"sonra\":"); yaz(son); } std::printf("}\n"); return tamam ? 0 : 2;
}
