// pm_yerelboyut.hpp - yerel yeniden ag: bolgeden bagimsiz boyut alani ve arayuzde boyut surekliligi
// (cfg: sizeRecordWrite / sizeRecordRead / sizeRecordOnly / interfaceSizing; Python tarafi pmyerel/boyut.py).
// polyMesher.cpp icinden bir kez eklenir (Vec3 ve mag() tanimlandiktan sonra).
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace pmyerel {
// ---------------------------------------------------------------------------------------------------------------------
// Bolgeden bagimsiz boyut alani ve arayuzde boyut surekliligi (docs/yerel_yeniden_ag.md, bolum 2.7)
//
//   sizeRecordWrite <dosya>   yuzey gecis-1 boyut alaninin sonucu yazilir: CAD yuzu basina boyut (faceSizing auto / uniform:
//                             'yuz basina tek boyut', faceSizeRatio yayilimindan SONRA) ve auto kipinde kademeli alanin
//                             kaynaklari (nokta + boyut).  sizeRecordOnly on: kayit yazilinca kosu biter (ag uretilmez).
//   sizeRecordRead <dosya>    bolge kosusu: kayittaki yuz boyutlari bu bolgenin yuzlerine AYNEN konur (bolgenin kendi
//                             gecis-1 ceyregi ve komsuluk yayilimi o yuzleri degistirmez) ve kayittaki dis kaynaklar
//                             (bolgenin disinda kalan komsu geometrinin kaynaklari) kademeli alana eklenir.  pmyerel tek
//                             parca modelin kaydini bolge yuz numaralarina cevirir.  Kapatma: PM_BOYUT_KAYDI=0.
//   interfaceSizing off|on|buffer   interfaceRead ile okunan arayuzun GERCEK kenar boylari (iki kez komsu ortalamasi alinmis)
//                             boyut kaynagi olur (faceSizing auto / uniform).  off (varsayilan): kullanilmaz.  on: ust sinir,
//                             h <= h_arayuz + (growthRate - 1) d (kademeli alanin kaynagi; yuz / egri basina tek boyda kelepce).
//                             buffer: ayrica alt sinir (tampon halka), h >= h_arayuz - (growthRate - 1) d (hacim, yuzler ve
//                             'tek boy' egrileri; kademeli egrilerde yok).  PM_ARAYUZ_BOYUT=0 anahtari her zaman kapatir.
//                             Olcum (docs/yerel_yeniden_ag.md 4b): boyut kaydi varken on / buffer ek kazanc vermedi; buffer
//                             kayitsiz kosuda arayuz hacim orani ortancasini 1.54 -> 1.2 indirdi ama dar katmanli bir
//                             bolgeyi gecersiz yapti (tam aga donus).  Bu yuzden varsayilan off.
// Bicim (metin, %.17g: gidis-donus kesin):  PMBOYUT 1 / F <yuz> <h> / M <yuz> <en buyuk h> / S <x> <y> <z> <h> / end
struct BoyutKaydi
{
    bool on = false;
    std::map<int, double> faceH;
    std::map<int, double> faceMax; // yuz basina ust sinir (cok bolgeli ag, pm_cht.hpp); yuzun kendi boyu daha kucukse o kalir
    std::vector<Vec3> sp; // kaynaklar
    std::vector<double> sh;
};

inline BoyutKaydi boyutOku(const std::string& file)
{
    BoyutKaydi R;
    std::ifstream in(file);
    if (!in) throw std::runtime_error("sizeRecordRead: cannot open " + file);
    std::string line, w;
    bool head = false, end = false;
    while (std::getline(in, line))
    {
        std::istringstream s(line);
        if (!(s >> w)) continue;
        if (!head)
        {
            int v = 0;
            if (w != "PMBOYUT" || !(s >> v) || v != 1) throw std::runtime_error("sizeRecordRead: " + file + ": 'PMBOYUT 1' expected");
            head = true;
        }
        else if (w == "F" || w == "M")
        {
            int t = 0;
            double h = 0;
            if (!(s >> t >> h) || !(h > 0) || !std::isfinite(h)) throw std::runtime_error("sizeRecordRead: " + file + ": bad F line: " + line);
            (w == "F" ? R.faceH : R.faceMax)[t] = h;
        }
        else if (w == "S")
        {
            Vec3 p;
            double h = 0;
            if (!(s >> p.x >> p.y >> p.z >> h) || !(h > 0) || !std::isfinite(h)) throw std::runtime_error("sizeRecordRead: " + file + ": bad S line: " + line);
            R.sp.push_back(p), R.sh.push_back(h);
        }
        else if (w == "end") end = true;
    }
    if (!head || !end) throw std::runtime_error("sizeRecordRead: " + file + ": truncated record (no 'end')");
    R.on = true;
    return R;
}

inline void boyutYaz(const std::string& file, const std::map<int, double>& faceH, const std::vector<Vec3>& sp, const std::vector<double>& sh)
{
    const std::string tmp = file + ".tmp";
    FILE* f = std::fopen(tmp.c_str(), "wb");
    if (!f) throw std::runtime_error("sizeRecordWrite: cannot write " + tmp);
    std::fprintf(f, "PMBOYUT 1\n");
    for (auto& [t, h] : faceH) std::fprintf(f, "F %d %.17g\n", t, h);
    for (size_t i = 0; i < sp.size(); ++i) std::fprintf(f, "S %.17g %.17g %.17g %.17g\n", sp[i].x, sp[i].y, sp[i].z, sh[i]);
    std::fprintf(f, "end\n");
    if (std::fclose(f) != 0 || std::rename(tmp.c_str(), file.c_str()) != 0) throw std::runtime_error("sizeRecordWrite: cannot write " + file);
}

// Dondurulmus arayuz kaydinin (.pmif 'section surface') dugumleri ve her dugumde GERCEK kenar boyu: arayuzun sinir egrileri
// uzerindeki dugumde egri kenarlarinin (komsu yuzlerin gordugu dugum araligi), ic dugumde ucgen kenarlarinin ortalamasi.
// Sira dugum etiketine gore (kayit sabit oldugundan sonuc is parcacigi sayisindan bagimsizdir).
template <class Rec>
inline void arayuzKaynaklari(const Rec& R, std::vector<Vec3>& p, std::vector<double>& h)
{
    std::map<std::size_t, Vec3> nodePos;
    for (auto& e : R.ents)
        for (size_t i = 0; i < e.nodes.size(); ++i) nodePos[e.nodes[i]] = Vec3{e.xyz[3 * i], e.xyz[3 * i + 1], e.xyz[3 * i + 2]};
    std::map<std::size_t, std::pair<double, int>> acc[2]; // 0: egri kenarlari, 1: ucgen kenarlari
    std::vector<std::pair<std::size_t, std::size_t>> edAll;
    for (int pass = 0; pass < 2; ++pass)
    {
        std::vector<std::pair<std::size_t, std::size_t>> ed;
        const size_t k = pass == 0 ? 2 : 3;
        for (auto& e : R.ents)
        {
            if (e.dim != (pass == 0 ? 1 : 2)) continue;
            for (size_t i = 0; i + k <= e.conn.size(); i += k)
                for (size_t j = 0; j < (k == 3 ? 3 : 1); ++j) ed.push_back(std::minmax(e.conn[i + j], e.conn[i + (j + 1) % k]));
        }
        std::sort(ed.begin(), ed.end());
        ed.erase(std::unique(ed.begin(), ed.end()), ed.end());
        if (pass == 1) edAll = ed; // ucgen kenarlari sinir egrisi kenarlarini da icerir
        for (auto& [a, b] : ed)
        {
            auto ia = nodePos.find(a), ib = nodePos.find(b);
            if (ia == nodePos.end() || ib == nodePos.end()) continue;
            const double l = mag(ia->second - ib->second);
            acc[pass][a].first += l, acc[pass][a].second++, acc[pass][b].first += l, acc[pass][b].second++;
        }
    }
    std::map<std::size_t, double> hn;
    for (auto& [t, pos] : nodePos)
    {
        auto it = acc[0].find(t);
        if (it == acc[0].end() && (it = acc[1].find(t)) == acc[1].end()) continue;
        if (it->second.second > 0 && it->second.first > 0) hn[t] = it->second.first / it->second.second;
    }
    // Tek tek kenar boylari hedef boyun cevresinde sacilir; kaynaklar bir minimum alanina girdigi icin sacilmanin kisa ucu
    // okuyan bolgeyi yerel olarak inceltirdi.  Dugum degeri komsulariyla (kenar grafigi) iki kez ortalanir: gercek boyut
    // gecisleri (birkac kenar boyunca) kalir, tek kenarlik sapmalar soner.
    for (int sweep = 0; sweep < 2; ++sweep)
    {
        std::map<std::size_t, std::pair<double, int>> sm;
        for (auto& [t, v] : hn) sm[t] = {v, 1};
        for (auto& [a, b] : edAll)
        {
            auto ia = hn.find(a), ib = hn.find(b);
            if (ia == hn.end() || ib == hn.end()) continue;
            sm[a].first += ib->second, sm[a].second++, sm[b].first += ia->second, sm[b].second++;
        }
        for (auto& [t, v] : hn) v = sm[t].first / sm[t].second;
    }
    for (auto& [t, v] : hn) p.push_back(nodePos.at(t)), h.push_back(v);
}

inline bool boyutKaydiAcik()
{
    const char* v = std::getenv("PM_BOYUT_KAYDI");
    return !(v && std::string(v) == "0");
}
inline bool arayuzBoyutAcik()
{
    const char* v = std::getenv("PM_ARAYUZ_BOYUT");
    return !(v && std::string(v) == "0");
}

} // namespace pmyerel
