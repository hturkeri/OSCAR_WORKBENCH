// dny_dualmerkez.hpp - DENEYSEL (PM_DUAL_ADAPT=1): tet basina dual nokta secimi, yerel poly kalitesiyle.
// Tetrahedronda geometrik merkez (kose ortalamasi) ile hacim merkezi AYNI noktadir; bagimsiz adaylar: hacim merkezi, cevrel merkez
// yonunde kesirler (uretimdeki guvenli bolge siniri dahil), guvenli bolgenin cevrel merkeze en yakin noktasi, ic teget merkezi.
// Kabul: dny_yildiz.hpp Puan::iyi (hicbir sayac artmaz, yerel en kotu aci / carpiklik kotulesmez, E azalir). Aksi halde nokta oldugu gibi kalir.
#ifndef DNY_DUALMERKEZ_HPP
#define DNY_DUALMERKEZ_HPP
#include "dny_yildiz.hpp"
#include <chrono>
namespace dny
{
inline double enKucukBary(const V* v, V x, double vol6) { double q = 1e300; for (int i = 0; i < 4; ++i) { V w[4] = {v[0], v[1], v[2], v[3]}; w[i] = x; q = std::min(q, dot(w[1] - w[0], cross(w[2] - w[0], w[3] - w[0])) / vol6); } return q; }
struct DualAyar { double esikNo = 40, esikSk = 1.2, icPay = 0.02, noRahat = 30; int gecis = 2; bool hepsi = false; };
// tet(t, v[4]): t. tetin koseleri; dual nokta no = t (0 .. nTet-1)
template <class TetV> void dualMerkezSec(foam::Mesh& m, int nTet, TetV&& tet, const DualAyar& A = {})
{
    const auto t0 = std::chrono::steady_clock::now(); Durum d(m); d.L.noRahat = A.noRahat; const foam::Ozet once = foam::olc(m, d.g); TopluSonuc T;
    for (int g = 0; g < A.gecis; ++g)
    {
        std::vector<char> zayif(size_t(m.nCells), 0); const int nI = int(m.neigh.size());
#pragma omp parallel for schedule(dynamic, 512)
        for (int c = 0; c < m.nCells; ++c)
        {
            bool z = A.hepsi || !(d.g.vol[size_t(c)] > 0) || foam::icbukey(m, d.g, c);
            for (int k = d.g.cs[size_t(c)]; k < d.g.cs[size_t(c) + 1] && !z; ++k) { const int f = d.g.cf[size_t(k)]; z = (f < nI && foam::yuzAci(m, d.g, f) > A.esikNo) || foam::yuzCarpik(m, d.g, f) > A.esikSk; }
            zayif[size_t(c)] = z;
        }
        std::vector<int> is;
        for (int t = 0; t < nTet; ++t) { bool z = false; for (int64_t k = d.ps[size_t(t)]; k < d.ps[size_t(t) + 1] && !z; ++k) { const size_t f = size_t(d.pf[size_t(k)]); z = zayif[size_t(m.owner[f])] || (int(f) < nI && zayif[size_t(m.neigh[f])]); } if (z) is.push_back(t); }
        { // sabit karma sirasi: yigindaki tetler uzayda dagilir, okuma/yazma cakismasi ve yon yanliligi azalir (belirlenimci)
            auto kar = [&](int t) { uint64_t x = uint64_t(t) + 0x9e3779b97f4a7c15ull * uint64_t(g + 1); x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ull; x = (x ^ (x >> 27)) * 0x94d049bb133111ebull; return x ^ (x >> 31); };
            std::sort(is.begin(), is.end(), [&](int a, int b) { const uint64_t x = kar(a), y = kar(b); return x != y ? x < y : a < b; });
        }
        const TopluSonuc r = topluIs(d, is, [&](int t, Alan& w) -> Tasima {
            V v[4]; tet(t, v); const V cen = 0.25 * (v[0] + v[1] + v[2] + v[3]), ba = v[1] - v[0], ca = v[2] - v[0], da = v[3] - v[0]; const double v6 = dot(ba, cross(ca, da)); if (!(v6 > 0)) return {};
            const V cc = v[0] + (1 / (2 * v6)) * (dot(ba, ba) * cross(ca, da) + dot(ca, ca) * cross(da, ba) + dot(da, da) * cross(ba, ca)); V ad[8]; int n = 0;
            double lamMax = 1; for (int i = 0; i < 4; ++i) { V x[4] = {v[0], v[1], v[2], v[3]}; x[i] = cc; const double l = dot(x[1] - x[0], cross(x[2] - x[0], x[3] - x[0])) / v6; if (l < A.icPay) lamMax = std::min(lamMax, (0.25 - A.icPay) / (0.25 - l)); }
            ad[n++] = cen; for (double q : {0.25, 0.5, 0.75, 1.0}) ad[n++] = cen + (q * lamMax) * (cc - cen); // 1.0: guvenli bolge siniri ya da cevrel merkez
            { double a[4], s = 0; V x; for (int i = 0; i < 4; ++i) a[i] = mag(cross(v[(i + 2) & 3] - v[(i + 1) & 3], v[(i + 3) & 3] - v[(i + 1) & 3])), s += a[i], x = x + a[i] * v[i]; ad[n++] = (1 / s) * x; }
            w.kur(d, {t}); const V x0 = w.X[0]; const Puan p0 = w.puan(d); Puan en = p0; V xe = x0; bool var = false;
            for (int i = 0; i < n; ++i) { if (mag(ad[i] - x0) < 1e-9 * mag(ba)) continue; w.X[0] = ad[i]; const Puan p = w.puan(d); if (p.uygun(p0, d.L) && p.iyi(en, d.L)) en = p, xe = ad[i], var = true; }
            return var ? Tasima{{t, xe}} : Tasima{};
        }, std::max(64, std::min(1024, int(is.size()) / 64)));
        T.is += r.is, T.aranan += r.aranan, T.uygulanan += r.uygulanan, T.yinelenen += r.yinelenen;
    }
    const foam::Ozet son = foam::olc(m, foam::geo(m));
    std::printf("[DENEY] dual_merkez tet=%d is=%ld tasinan=%ld yinelenen=%ld sure_s=%.3f\n", nTet, T.is, T.uygulanan, T.yinelenen, std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
    std::printf("[DENEY] dual_once "); foam::yaz(once); std::printf("[DENEY] dual_sonra "); foam::yaz(son);
}
} // namespace dny
#endif
