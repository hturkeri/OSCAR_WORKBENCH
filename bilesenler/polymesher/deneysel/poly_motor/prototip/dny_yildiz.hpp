// dny_yildiz.hpp - DENEYSEL: bir ya da birkac noktanin tasinmasini yalniz etkilenen yildizda, OpenFOAM olcutleriyle degerlendirme
// ve kurgusal (speculative) paralel, belirlenimci uygulama. Uyarlamali dual merkez, sinir tabakasi yumusatma ve sisirme bunu kullanir.
//
//   F1 = tasinan noktalara degen yuzler (geometrisi degisir)      C1 = F1'in hucreleri (hacim ve merkezi degisir)
//   F2 = C1'in butun yuzleri (acisi / carpikligi degisebilir)       okunan hucreler = C1 ve F2 uzerinden komsulari
//
// Toplu is: is listesi sabit boylu yiginlara bolunur (is parcacigi sayisindan bagimsiz). Yigin salt okunur durumda paralel aranir,
// sonra oneriler liste sirasiyla SERI uygulanir; okudugu bir hucre bu yiginda degismis olan oneri atilir ve sonraki yiginda yeniden
// aranir. Paylasilan durumu yalniz seri bolum yazar: yaris yoktur, sonuc her is parcacigi sayisinda aynidir.
#ifndef DNY_YILDIZ_HPP
#define DNY_YILDIZ_HPP
#include "dny_gather.hpp"
#include "olcut.hpp"
#include <omp.h>
#include <utility>
namespace dny
{
using foam::V;
struct Sinir { double no = 70, sk = 4, noRahat = 45, skRahat = 1.5; }; // 'rahat' altinda yerel en buyuk artabilir (E yine azalmali)
struct Puan
{
    int neg = 0, tet = 0, conc = 0, no = 0, sk = 0; double noMax = 0, skMax = 0, E = 0;
    // geri almanin karsiligi: sayaclardan biri bile artarsa ya da yerel en kotu aci / carpiklik kotulesirse oneri hic uygulanmaz
    bool uygun(const Puan& e, const Sinir& L) const
    {
        return neg <= e.neg && tet <= e.tet && conc <= e.conc && no <= e.no && sk <= e.sk && noMax <= std::max(e.noMax, L.noRahat) && skMax <= std::max(e.skMax, L.skRahat);
    }
    bool iyi(const Puan& e, const Sinir& L) const { return uygun(e, L) && (neg < e.neg || tet < e.tet || conc < e.conc || no < e.no || sk < e.sk || E < e.E * (1 - 1e-3)); }
};
using Tasima = std::vector<std::pair<int, V>>;
struct Durum
{
    foam::Mesh& m; foam::Geo g; std::vector<int64_t> ps; std::vector<int> pf; Sinir L;
    explicit Durum(foam::Mesh& mm) : m(mm), g(foam::geo(mm))
    {
        gatherAyrik(int(m.pts.size()), int64_t(m.owner.size()), std::max(1, omp_get_max_threads()), ps, pf,
                    [&](int64_t f, auto&& add) { for (int64_t k = m.fs[size_t(f)]; k < m.fs[size_t(f) + 1]; ++k) add(m.fv[size_t(k)]); });
    }
    void uygula(const Tasima& T) // seri bolum: noktalar + F1 + C1
    {
        std::vector<int> F, C;
        for (auto& [p, x] : T) { m.pts[size_t(p)] = x; F.insert(F.end(), pf.begin() + ps[size_t(p)], pf.begin() + ps[size_t(p) + 1]); }
        std::sort(F.begin(), F.end()), F.erase(std::unique(F.begin(), F.end()), F.end());
        for (int f : F) { foam::yuzGeo(m.pts, &m.fv[size_t(m.fs[size_t(f)])], int(m.fs[size_t(f) + 1] - m.fs[size_t(f)]), g.fC[size_t(f)], g.fS[size_t(f)], g.flat[size_t(f)]); C.push_back(m.owner[size_t(f)]); if (size_t(f) < m.neigh.size()) C.push_back(m.neigh[size_t(f)]); }
        std::sort(C.begin(), C.end()), C.erase(std::unique(C.begin(), C.end()), C.end());
        for (int c : C) foam::hucreGeo(m, g, c);
    }
};
struct Alan // is parcacigi basina calisma alani
{
    std::vector<int> pi, fi, ci; std::vector<int> P, F1, F2, C1, oku; std::vector<V> X, fC, fS, fN, cC; std::vector<double> vol;
    std::vector<V> yp; std::vector<int> yv; // yuz geometrisi icin gecici
    explicit Alan(const Durum& d) : pi(d.m.pts.size(), -1), fi(d.m.owner.size(), -1), ci(size_t(d.m.nCells), -1) {}
    void kur(const Durum& d, const std::vector<int>& nokta) // yildizi bir kez kur, sonra ayni noktalar icin cok kez puanla
    {
        for (int p : P) pi[size_t(p)] = -1;
        for (int f : F2) fi[size_t(f)] = -1;
        for (int c : C1) ci[size_t(c)] = -1;
        P = nokta, F1.clear(), F2.clear(), C1.clear(), oku.clear();
        for (size_t k = 0; k < P.size(); ++k) pi[size_t(P[k])] = int(k);
        for (int p : P) for (int64_t k = d.ps[size_t(p)]; k < d.ps[size_t(p) + 1]; ++k) if (const int f = d.pf[size_t(k)]; fi[size_t(f)] < 0) fi[size_t(f)] = int(F1.size()), F1.push_back(f);
        F2 = F1; auto C = [&](int c) { if (ci[size_t(c)] < 0) ci[size_t(c)] = int(C1.size()), C1.push_back(c); };
        for (int f : F1) { C(d.m.owner[size_t(f)]); if (size_t(f) < d.m.neigh.size()) C(d.m.neigh[size_t(f)]); }
        for (int c : C1) for (int k = d.g.cs[size_t(c)]; k < d.g.cs[size_t(c) + 1]; ++k) if (const int f = d.g.cf[size_t(k)]; fi[size_t(f)] < 0) fi[size_t(f)] = int(F2.size()), F2.push_back(f);
        oku = C1; for (int f : F2) if (size_t(f) < d.m.neigh.size()) oku.push_back(d.m.owner[size_t(f)]), oku.push_back(d.m.neigh[size_t(f)]);
        std::sort(oku.begin(), oku.end()), oku.erase(std::unique(oku.begin(), oku.end()), oku.end());
        X.resize(P.size()), fC.resize(F2.size()), fS.resize(F2.size()), fN.resize(F2.size()), cC.resize(C1.size()), vol.resize(C1.size());
        for (size_t k = 0; k < P.size(); ++k) X[k] = d.m.pts[size_t(P[k])];
        for (size_t k = 0; k < F2.size(); ++k) fC[k] = d.g.fC[size_t(F2[k])], fS[k] = d.g.fS[size_t(F2[k])], fN[k] = (1 / (mag(fS[k]) + 1e-300)) * fS[k];
    }
    V nk(const Durum& d, int p) const { const int k = pi[size_t(p)]; return k < 0 ? d.m.pts[size_t(p)] : X[size_t(k)]; }
    V mer(const Durum& d, int c) const { const int k = ci[size_t(c)]; return k < 0 ? d.g.cC[size_t(c)] : cC[size_t(k)]; }
    Puan puan(const Durum& d) // X icin
    {
        const foam::Mesh& m = d.m; Puan s; double fl;
        for (size_t k = 0; k < F1.size(); ++k)
        {
            const size_t f = size_t(F1[k]); const int n = int(m.fs[f + 1] - m.fs[f]); yp.resize(size_t(n)), yv.resize(size_t(n));
            for (int i = 0; i < n; ++i) yp[size_t(i)] = nk(d, m.fv[size_t(m.fs[f] + i)]), yv[size_t(i)] = i;
            foam::yuzGeo(yp, yv.data(), n, fC[k], fS[k], fl), fN[k] = (1 / (mag(fS[k]) + 1e-300)) * fS[k];
        }
        for (size_t k = 0; k < C1.size(); ++k)
        {
            const int c = C1[k], b = d.g.cs[size_t(c)], e = d.g.cs[size_t(c) + 1]; V x, cc; double v = 0;
            for (int i = b; i < e; ++i) x = x + fC[size_t(fi[size_t(d.g.cf[size_t(i)])])];
            x = (1.0 / (e - b)) * x;
            for (int i = b; i < e; ++i) { const int f = d.g.cf[size_t(i)]; const size_t j = size_t(fi[size_t(f)]); const double pv = (m.owner[size_t(f)] == c ? 1 : -1) * dot(fS[j], fC[j] - x) / 3; v += pv, cc = cc + pv * (0.75 * fC[j] + 0.25 * x); }
            vol[k] = v, cC[k] = v > 0 ? (1 / v) * cc : x, s.neg += !(v > 0);
            double q = -1; // icbukeylik: yuz duzleminin disina en cok cikan yuz merkezi
            for (int i = b; i < e; ++i)
            {
                const int f = d.g.cf[size_t(i)]; const size_t a = size_t(fi[size_t(f)]); const V n = (m.owner[size_t(f)] == c ? 1.0 : -1.0) * fN[a];
                for (int j = b; j < e; ++j) if (j != i) { const V r = fC[size_t(fi[size_t(d.g.cf[size_t(j)])])] - fC[a]; const double y = dot(r, n); if (y > -0.02 * mag(r)) q = std::max(q, y / (mag(r) + 1e-300)); }
            }
            s.conc += q > -1e-6; s.E += 10 * std::max(0.0, q + 0.02);
        }
        for (size_t k = 0; k < F2.size(); ++k)
        {
            const size_t f = size_t(F2[k]); const bool ic = f < m.neigh.size(); const V o = mer(d, m.owner[f]), Cf = fC[k], S = fS[k], Cpf = Cf - o; V D; const double A = mag(S);
            bool neg = !(dot(S, Cpf) > 0); V n2;
            if (ic) { n2 = mer(d, m.neigh[f]), D = n2 - o, neg = neg || !(dot(S, n2 - Cf) > 0); } else D = dot(fN[k], Cpf) * fN[k];
            s.neg += neg;
            if (ic) { const double no = std::acos(std::max(-1.0, std::min(1.0, dot(D, S) / (mag(D) * A + 1e-300)))) * 57.29577951308232; s.no += no > d.L.no, s.noMax = std::max(s.noMax, no); const double y = no / d.L.no; s.E += y * y * y * y; }
            const V sv = Cpf - (dot(S, Cpf) / (dot(S, D) + 1e-300)) * D; const double sm = mag(sv); const V sh = (1 / (sm + 1e-300)) * sv; double fd = (ic ? 0.2 : 0.4) * mag(D) + 1e-300;
            const int64_t a = m.fs[f], b = m.fs[f + 1]; const int n = int(b - a);
            for (int64_t i = a; i < b; ++i) fd = std::max(fd, std::fabs(dot(sh, nk(d, m.fv[size_t(i)]) - Cf)));
            const double sk = sm / fd; s.sk += sk > d.L.sk, s.skMax = std::max(s.skMax, sk); { const double y = sk / d.L.sk; s.E += y * y * y * y; }
            bool var = false; // yuzun, iki hucre icin de artili bir tepe yelpazesi (parcacik izleme tetleri) var mi
            bool fan = true; // OpenFOAM checkFaceTets once yuz merkezi yelpazesinin tetlerini ister
            for (int i = 0; i < n && fan; ++i) { const V N = cross(nk(d, m.fv[size_t(a + i)]) - Cf, nk(d, m.fv[size_t(a + (i + 1) % n)]) - Cf); fan = dot(N, Cf - o) > 1e-10 * A * mag(Cf - o) && (!ic || dot(N, n2 - Cf) > 1e-10 * A * mag(n2 - Cf)); }
            for (int i = 0; i < n && fan && !var; ++i)
            {
                const V x = nk(d, m.fv[size_t(a + i)]); bool t = true;
                for (int j = 1; j < n - 1 && t; ++j) { const V y = nk(d, m.fv[size_t(a + (i + j) % n)]), z = nk(d, m.fv[size_t(a + (i + j + 1) % n)]), N = cross(y - x, z - x); t = dot(N, x - o) > 1e-10 * A * mag(x - o) && (!ic || dot(N, n2 - x) > 1e-10 * A * mag(n2 - x)); }
                var = t;
            }
            s.tet += !var;
        }
        return s;
    }
};
struct TopluSonuc { long is = 0, aranan = 0, uygulanan = 0, yinelenen = 0; };
// ara(is, Alan&) -> Tasima (bos: oneri yok); ara, Alan::oku'yu dolu birakmalidir (kur cagirmissa doludur)
template <class Ara> TopluSonuc topluIs(Durum& d, const std::vector<int>& isler, Ara&& ara, int yigin = 1024)
{
    TopluSonuc r; r.is = long(isler.size());
    const int nT = std::max(1, omp_get_max_threads()); std::vector<std::unique_ptr<Alan>> W(static_cast<size_t>(nT));
    std::vector<int> bek, simdi, damga(size_t(d.m.nCells), -1); size_t i0 = 0; int tur = 0;
    std::vector<Tasima> on(static_cast<size_t>(yigin)); std::vector<std::vector<int>> oku(static_cast<size_t>(yigin)), yaz(static_cast<size_t>(yigin));
    while (i0 < isler.size() || !bek.empty())
    {
        simdi.swap(bek), bek.clear(); while (int(simdi.size()) < yigin && i0 < isler.size()) simdi.push_back(isler[i0++]);
        const int n = int(simdi.size());
#pragma omp parallel for num_threads(nT) schedule(dynamic, 8)
        for (int k = 0; k < n; ++k)
        {
            auto& w = W[size_t(omp_get_thread_num())]; if (!w) w.reset(new Alan(d));
            on[size_t(k)] = ara(simdi[size_t(k)], *w); if (!on[size_t(k)].empty()) oku[size_t(k)] = w->oku, yaz[size_t(k)] = w->C1;
        }
        r.aranan += n; ++tur;
        for (int k = 0; k < n; ++k) if (!on[size_t(k)].empty())
        {
            bool cak = false; for (int c : oku[size_t(k)]) if (damga[size_t(c)] == tur) { cak = true; break; }
            if (cak) { bek.push_back(simdi[size_t(k)]), ++r.yinelenen; continue; }
            d.uygula(on[size_t(k)]); for (int c : yaz[size_t(k)]) damga[size_t(c)] = tur; ++r.uygulanan;
        }
    }
    return r;
}
} // namespace dny
#endif
