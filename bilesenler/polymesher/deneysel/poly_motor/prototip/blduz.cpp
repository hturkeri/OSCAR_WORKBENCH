// blduz <polyMesh (katmanli)> <STEP> <olcek> <cikti kasasi> [--yama walls] [--tur 6] [--acimin 20]
// CAD'e bagli Lloyd ile sinir tabakasi yumusatma. Duvar noktasi yalniz kendi CAD yuzunde, teget yonde kayar (yuz merkezlerinin alan
// agirlikli ortalamasina); ozellik kenari, yama kenari ve CAD yuzu sinirindaki noktalar SABIT. Prizma rayi noktayla birlikte tasinir:
// kat kalinliklari (ilk yukseklik, buyume, toplam) ray boyunca aynen korunur, ray yonu duvar normaline dogru kademeli dondurulur.
// Kabul: dny_yildiz.hpp (negatif hacim / tet / icbukey / aci / carpiklik sayaclari artamaz, yerel en kotu kotulesemez) + duvara dik
// kalinlik ilk degerinin %98-%104'unde kalmali; yoksa ray hic tasinmaz (yerel geri alma).
#include "dny_cad.hpp"
#include "dny_yildiz.hpp"
#include "foam_yaz.hpp"
#include <chrono>
#include <map>
#include <set>
using namespace foam;
int main(int ac, char** av)
{
    auto se = [&](const char* k, const char* v) { for (int i = 5; i + 1 < ac; ++i) if (!std::strcmp(av[i], k)) return std::string(av[i + 1]); return std::string(v); };
    Mesh m = oku(av[1]); const double olc_ = std::atof(av[3]); dny::Cad cad(av[2], olc_); const std::string ym = "," + se("--yama", "walls") + ","; const int nTur = std::atoi(se("--tur", "6").c_str()); const double cosK = std::cos(std::atof(se("--acimin", "20").c_str()) / 57.29577951308232);
    dny::Durum d(m); const Ozet once = olc(m, d.g); const size_t nP = m.pts.size(); const int nI = int(m.neigh.size()), nF = int(m.owner.size()); std::vector<char> tip(nP, 0); // 1 duvar, 2 oteki yama
    std::vector<int> wf; for (const Yama& y : m.yama) { const bool w = ym.find("," + y.ad + ",") != std::string::npos; for (int f = y.bas; f < y.bas + y.n; ++f) { if (w) wf.push_back(f); for (int64_t k = m.fs[size_t(f)]; k < m.fs[size_t(f) + 1]; ++k) tip[size_t(m.fv[size_t(k)])] |= w ? 1 : 2; } }
    auto kom = [&](int f, int c) { return f >= nI ? -1 : m.owner[size_t(f)] == c ? m.neigh[size_t(f)] : m.owner[size_t(f)]; };
    // raylar: duvar yuzunden baslayarak karsi yuze gecis (yan yuzun iki ucunu baglayan kenar); ayni nokta icin celiski varsa nokta sabitlenir
    std::vector<int> ust(nP, -1); std::vector<char> cel(nP, 0); int katMax = 0; long blH = 0;
    for (int f0 : wf)
    {
        int f = f0, c = m.owner[size_t(f0)];
        for (int kat = 0; kat < 200; ++kat)
        {
            const std::set<int> P(m.fv.begin() + m.fs[size_t(f)], m.fv.begin() + m.fs[size_t(f) + 1]); int kars = -1, say = 0; std::map<int, int> es;
            for (int k = d.g.cs[size_t(c)]; k < d.g.cs[size_t(c) + 1]; ++k) if (const int h = d.g.cf[size_t(k)]; h != f) { int o = 0; for (int64_t i = m.fs[size_t(h)]; i < m.fs[size_t(h) + 1]; ++i) o += int(P.count(m.fv[size_t(i)])); if (!o) kars = h, ++say; }
            if (say != 1) break; const std::set<int> Q(m.fv.begin() + m.fs[size_t(kars)], m.fv.begin() + m.fs[size_t(kars) + 1]); if (Q.size() != P.size()) break;
            for (int k = d.g.cs[size_t(c)]; k < d.g.cs[size_t(c) + 1]; ++k) if (const int h = d.g.cf[size_t(k)]; h != f && h != kars) { const int64_t a = m.fs[size_t(h)], b = m.fs[size_t(h) + 1]; for (int64_t i = a; i < b; ++i) { int p = m.fv[size_t(i)], q = m.fv[size_t(i + 1 < b ? i + 1 : a)]; if (Q.count(p)) std::swap(p, q); if (P.count(p) && Q.count(q)) es[p] = q; } }
            if (es.size() != P.size()) break; for (auto& [p, q] : es) { if (ust[size_t(p)] >= 0 && ust[size_t(p)] != q) cel[size_t(p)] = 1; ust[size_t(p)] = q; } ++blH, katMax = std::max(katMax, kat + 1);
            f = kars, c = kom(f, c); if (c < 0) break;
        }
    }
    struct Ray { std::vector<int> p; std::vector<double> h; int cad = -1; V n; double dik0 = 0; }; std::vector<Ray> R; std::vector<int> rId(nP, -1); long sabit = 0; double sap0 = 0; std::vector<V> x0 = m.pts;
    for (size_t p = 0; p < nP; ++p) if (tip[p] & 1)
    {
        Ray r; bool ok = tip[p] == 1; V n; std::vector<V> u; for (int64_t k = d.ps[p]; k < d.ps[p + 1]; ++k) if (const int f = d.pf[size_t(k)]; f >= nI) { const V a = (1 / mag(d.g.fS[size_t(f)])) * d.g.fS[size_t(f)]; u.push_back(a), n = n + d.g.fS[size_t(f)]; } n = (1 / mag(n)) * n; for (const V& a : u) ok = ok && dot(a, n) > cosK;
        for (int q = int(p); q >= 0 && r.p.size() < 200; q = ust[size_t(q)]) { ok = ok && !cel[size_t(q)]; if (!r.p.empty()) { r.h.push_back(mag(m.pts[size_t(q)] - m.pts[size_t(r.p.back())])); ok = ok && !tip[size_t(q)]; } r.p.push_back(q); } ok = ok && r.p.size() > 1;
        double uz = 0; if (ok) { r.cad = cad.yuzBul(m.pts[p], uz), sap0 = std::max(sap0, uz); V t = m.pts[p]; ok = r.cad >= 0 && cad.izdus(r.cad, t); } if (!ok) { ++sabit; continue; }
        r.n = (-1.0) * n, r.dik0 = dot(m.pts[size_t(r.p.back())] - m.pts[p], r.n), rId[p] = int(R.size()), R.push_back(r);
    }
    const auto t0 = std::chrono::steady_clock::now(); long uyg = 0; std::vector<int> is(R.size()); std::iota(is.begin(), is.end(), 0);
    for (int t = 0; t < nTur; ++t)
    {
        const auto s = dny::topluIs(d, is, [&](int i, dny::Alan& w) -> dny::Tasima {
            const Ray& r = R[size_t(i)]; const V a = m.pts[size_t(r.p[0])]; V g; double A = 0; for (int64_t k = d.ps[size_t(r.p[0])]; k < d.ps[size_t(r.p[0]) + 1]; ++k) if (const int f = d.pf[size_t(k)]; f >= nI) { const double q = mag(d.g.fS[size_t(f)]); g = g + q * d.g.fC[size_t(f)], A += q; } g = (1 / A) * g;
            std::vector<V> yon(r.h.size()); for (size_t k = 0; k < r.h.size(); ++k) yon[k] = (1 / r.h[k]) * (m.pts[size_t(r.p[k + 1])] - m.pts[size_t(r.p[k])]);
            w.kur(d, r.p); const std::vector<V> X0 = w.X; const dny::Puan p0 = w.puan(d); dny::Puan en = p0; std::vector<V> xe; double toplam = 0; for (double h : r.h) toplam += h;
            for (double lam : {1.0, 0.5, 0.25, 0.0}) for (double don : {0.0, 0.5, 1.0})
            {
                if (lam == 0 && don == 0) continue; V b = a + lam * (g - a), nr; if (!cad.izdus(r.cad, b, &nr)) continue; if (dot(nr, r.n) < 0) nr = (-1.0) * nr; if (dot(nr, r.n) < 0.7) continue;
                w.X[0] = lam == 0 ? a : b; for (size_t k = 0; k < r.h.size(); ++k) { V e = (1 - don) * yon[k] + don * nr; e = (1 / mag(e)) * e; w.X[k + 1] = w.X[k] + r.h[k] * e; }
                const double dk = dot(w.X.back() - w.X[0], nr); if (dk < 0.98 * r.dik0 || dk > 1.04 * r.dik0) continue;
                const dny::Puan p = w.puan(d); if (p.uygun(p0, d.L) && p.iyi(en, d.L)) en = p, xe = w.X;
            }
            dny::Tasima T; for (size_t k = 0; k < xe.size(); ++k) T.push_back({r.p[k], xe[k]}); return T;
        }, 256);
        uyg += s.uygulanan; std::fprintf(stderr, "tur %d: %ld ray tasindi\n", t, s.uygulanan); if (s.uygulanan * 200 < long(R.size())) break;
    }
    const double sn = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(); double hHata = 0, sap = 0, kay = 0, dMin = 9, dMax = 0; for (const Ray& r : R) { for (size_t k = 0; k < r.h.size(); ++k) hHata = std::max(hHata, std::fabs(mag(m.pts[size_t(r.p[k + 1])] - m.pts[size_t(r.p[k])]) / r.h[k] - 1)); double u; cad.yuzBul(m.pts[size_t(r.p[0])], u), sap = std::max(sap, u), kay = std::max(kay, mag(m.pts[size_t(r.p[0])] - x0[size_t(r.p[0])])); }
    (void)dMin, (void)dMax, (void)nF; const Ozet son = olc(m, geo(m)); std::printf("{\"ray\":%zu,\"sabitDuvarNoktasi\":%ld,\"katman\":%d,\"blHucre\":%ld,\"uygulanan\":%ld,\"sure_s\":%.3f,\"kalinlikBagilHata\":%.3g,\"cadSapmaOnce_m\":%.3g,\"cadSapmaSonra_m\":%.3g,\"enBuyukKayma_m\":%.3g,\n\"once\":", R.size(), sabit, katMax, blH, uyg, sn, hHata, sap0, sap, kay);
    yaz(once); std::printf(",\"sonra\":"); yaz(son); std::printf("}\n"); yaz(m, av[4]);
}
