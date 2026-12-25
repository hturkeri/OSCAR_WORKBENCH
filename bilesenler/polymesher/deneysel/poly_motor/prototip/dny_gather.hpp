// dny_gather.hpp - DENEYSEL: yarissiz (atomiksiz) paralel "satir -> artan ogeler" (CSR) toplama.
//
// Uretimdeki yol (polyMesher.cpp rowsAscending, pm_dual.hpp RowList::fillAscending, pm_itemrows.hpp itemRows): atomik
// sayac + atomik yuva alma + satir basina siralama. Veri yarisi yoktur ama yuva sirasi rastlantisaldir, siralama onu
// giderir. Buradaki yontemler satirlari dogrudan artan sirada yazar: siralama ve atomik yoktur.
//   AYRIK (tls): oge blogu basina satir sayaci (T x nRow), once satir icinde blok sirasiyla onek toplami, sonra her is
//        parcacigi kendi yuvalarina yazar. Ek bellek T x nRow x sizeof(uint32).
//   KOVA (bucket): 1. gecis (satir, oge) ciftlerini P satir araligina gore is parcacigi basina kovalar; 2. gecis: her satir
//        araligini tek is parcacigi, kovalari blok sirasiyla okuyarak sayar ve doldurur. Ek bellek 2 x girdi sayisi x 4 bayt.
// Iki yontemde de her bellek hucresini tek is parcacigi yazar (yaris imkansiz) ve oge bloklari artan sirada
// birlestirildigi icin satirlar seri sayma siralamasiyla OZDESTIR (is parcacigi sayisindan bagimsiz).
#ifndef DNY_GATHER_HPP
#define DNY_GATHER_HPP
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <memory>
#include <stdexcept>
#include <vector>
namespace dny
{
enum Gather { G_SERI = 0, G_ATOMIK = 1, G_AYRIK = 2, G_KOVA = 3, G_OTO = 4 };
inline Gather gatherMode()
{
    static const Gather m = [] {
        const char* e = std::getenv("PM_GATHER");
        if (!e || !std::strcmp(e, "atomik")) return G_ATOMIK;
        if (!std::strcmp(e, "ayrik")) return G_AYRIK;
        if (!std::strcmp(e, "kova")) return G_KOVA;
        if (!std::strcmp(e, "seri")) return G_SERI;
        if (!std::strcmp(e, "oto")) return G_OTO;
        throw std::runtime_error("PM_GATHER: atomik | ayrik | kova | seri | oto");
    }();
    return m;
}
inline int64_t& gatherExtraBytes() { static int64_t b = 0; return b; } // en buyuk ek bellek (rapor)
template <class Off> inline void checkedPrefix(Off* st, int nRows)
{
    int64_t run = 0;
    for (int r = 0; r < nRows; ++r)
    {
        run += int64_t(st[r + 1]);
        if (run > int64_t(std::numeric_limits<Off>::max())) throw std::length_error("CSR satir baslari tasti");
        st[r + 1] = Off(run);
    }
}
// emit(i, add): oge i'nin her satiri r icin add(r). start: nRows + 1; list: Item
template <class Off, class Item, class Emit>
void gatherAyrik(int nRows, int64_t nItems, int nT, std::vector<Off>& start, std::vector<Item>& list, Emit&& emit)
{
    const size_t R = size_t(nRows);
    // sayaclar is parcacigi basina ayri, ilk dokunan is parcacigi sahibi: yanlis paylasim yalniz dizi uclarinda olabilir (ayri ayirma)
    std::vector<std::unique_ptr<uint32_t[]>> cnt(static_cast<size_t>(nT));
    start.assign(R + 1, Off(0));
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int t = 0; t < nT; ++t)
    {
        std::unique_ptr<uint32_t[]> c(new uint32_t[R]());
        uint32_t* p = c.get();
        for (int64_t i = nItems * t / nT; i < nItems * (t + 1) / nT; ++i) emit(i, [&](int r) { p[r]++; });
        cnt[size_t(t)] = std::move(c);
    }
    // satir icinde blok oneki: cnt[t][r] <- blok t'nin r satirindaki ilk yeri (satir basina gore); toplam start[r + 1]
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int r = 0; r < nRows; ++r)
    {
        uint32_t s = 0;
        for (int t = 0; t < nT; ++t) { const uint32_t k = cnt[size_t(t)][size_t(r)]; cnt[size_t(t)][size_t(r)] = s, s += k; }
        start[size_t(r) + 1] = Off(s);
    }
    checkedPrefix(start.data(), nRows);
    list.resize(size_t(start[R]));
#pragma omp parallel for num_threads(nT) schedule(static, 1)
    for (int t = 0; t < nT; ++t)
    {
        uint32_t* p = cnt[size_t(t)].get();
        for (int64_t i = nItems * t / nT; i < nItems * (t + 1) / nT; ++i) emit(i, [&](int r) { list[size_t(start[size_t(r)]) + p[r]++] = Item(i); });
        cnt[size_t(t)].reset();
    }
    gatherExtraBytes() = std::max(gatherExtraBytes(), int64_t(nT) * nRows * 4);
}
template <class Off, class Item, class Emit>
void gatherKova(int nRows, int64_t nItems, int nT, std::vector<Off>& start, std::vector<Item>& list, Emit&& emit)
{
    struct E { uint32_t r; Item i; };
    const int P = nT; // satir araligi sayisi
    int sh = 0;       // aralik = r >> sh: bolme yerine kaydirma
    while ((int64_t(nRows) >> sh) > int64_t(P) * 8) ++sh;
    const int B = int((int64_t(std::max(1, nRows)) - 1) >> sh) + 1; // <= 8 P + 1 kova (yuk dengesi)
    std::vector<std::vector<int64_t>> off(static_cast<size_t>(nT));
    std::vector<std::unique_ptr<E[]>> buf(static_cast<size_t>(nT));
    start.assign(size_t(nRows) + 1, Off(0));
    int64_t tot = 0;
#pragma omp parallel for num_threads(nT) schedule(static, 1) reduction(+ : tot)
    for (int t = 0; t < nT; ++t)
    {
        const int64_t a = nItems * t / nT, b = nItems * (t + 1) / nT;
        std::vector<int64_t> o(size_t(B) + 1, 0);
        for (int64_t i = a; i < b; ++i) emit(i, [&](int r) { o[size_t(r >> sh) + 1]++; });
        for (int k = 0; k < B; ++k) o[size_t(k) + 1] += o[size_t(k)];
        std::unique_ptr<E[]> e(new E[size_t(o[size_t(B)])]);
        std::vector<int64_t> f(o.begin(), o.end() - 1);
        for (int64_t i = a; i < b; ++i) emit(i, [&](int r) { e[size_t(f[size_t(r >> sh)]++)] = {uint32_t(r), Item(i)}; });
        tot += o[size_t(B)], off[size_t(t)].swap(o), buf[size_t(t)] = std::move(e);
    }
#pragma omp parallel for num_threads(nT) schedule(dynamic, 1)
    for (int k = 0; k < B; ++k)
        for (int t = 0; t < nT; ++t)
            for (int64_t j = off[size_t(t)][size_t(k)]; j < off[size_t(t)][size_t(k) + 1]; ++j) start[size_t(buf[size_t(t)][size_t(j)].r) + 1]++;
    checkedPrefix(start.data(), nRows);
    list.resize(size_t(start[size_t(nRows)]));
#pragma omp parallel for num_threads(nT) schedule(dynamic, 1)
    for (int k = 0; k < B; ++k)
    {
        const int r0 = int(int64_t(k) << sh), r1 = int(std::min<int64_t>(nRows, int64_t(k + 1) << sh));
        std::vector<Off> f(start.begin() + r0, start.begin() + r1);
        for (int t = 0; t < nT; ++t)
            for (int64_t j = off[size_t(t)][size_t(k)]; j < off[size_t(t)][size_t(k) + 1]; ++j)
            {
                const E& e = buf[size_t(t)][size_t(j)];
                list[size_t(f[size_t(int(e.r) - r0)]++)] = e.i;
            }
    }
    gatherExtraBytes() = std::max(gatherExtraBytes(), tot * int64_t(sizeof(E)));
}
template <class Off, class Item, class Emit>
void gatherSeri(int nRows, int64_t nItems, std::vector<Off>& start, std::vector<Item>& list, Emit&& emit)
{
    start.assign(size_t(nRows) + 1, Off(0));
    for (int64_t i = 0; i < nItems; ++i) emit(i, [&](int r) { start[size_t(r) + 1]++; });
    checkedPrefix(start.data(), nRows);
    list.resize(size_t(start[size_t(nRows)]));
    std::vector<Off> f(start.begin(), start.end() - 1);
    for (int64_t i = 0; i < nItems; ++i) emit(i, [&](int r) { list[size_t(f[size_t(r)]++)] = Item(i); });
}
// uretimdeki uc toplama yerinin cagirdigi kapi. false: PM_GATHER=atomik (degismemis eski yol cagirilir).
// oto: AYRIK, sayaclari (T x nRow x 4 bayt) 128 MB'yi asarsa KOVA
template <class Off, class Item, class Emit>
bool gather(int nRows, int64_t nItems, int nT, std::vector<Off>& start, std::vector<Item>& list, Emit&& emit)
{
    Gather m = gatherMode();
    if (m == G_ATOMIK) return false;
    if (m == G_OTO) m = int64_t(nT) * nRows <= (int64_t(1) << 25) ? G_AYRIK : G_KOVA;
    if (nT <= 1 || m == G_SERI) gatherSeri(nRows, nItems, start, list, emit);
    else if (m == G_AYRIK) gatherAyrik(nRows, nItems, nT, start, list, emit);
    else gatherKova(nRows, nItems, nT, start, list, emit);
    return true;
}
} // namespace dny
#endif
