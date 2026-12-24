// pm_chtprep.hpp - cok bolgeli (CHT) ag: CAD hazirligi ve alt surec arayuzu (OCCT / isletim sistemi basligi icermez).
// Uygulama: mimesh/mm_cht.hpp (OCCT derleme birimi mm_occ.cpp icinde).  Kullanan: pm_cht.hpp.
#pragma once
#include <array>
#include <string>
#include <vector>

namespace pm { namespace mimesh {

struct ChtPrepRegion
{
    std::string name;
    std::vector<int> volumes; // --list hacim numaralari
    std::string file;         // yazilacak bolge CAD dosyasi (.brep)
    bool thickness = false;   // yuz basina metal kalinligi olculsun
};
struct ChtFace // bolge CAD'inin bir yuzu; dizindeki yeri + 1 = o dosyanin --list yuz numarasi
{
    int origin = 0;                       // bu bolgenin katilarindan gelen asil yuz numarasi
    int other = -1, otherFace = -1;       // ortak yuz: komsu bolge ve onun yuz dizini (yoksa -1)
    double area = 0;
    std::array<double, 3> centre{};
    std::vector<int> edges;               // sinir kenarlari (bolge icinde ortak numara: komsu yuzleri bulmak icin)
    double thickness = 0;                 // karsi yuze uzaklik (alt %10'luk deger; 0: olculmedi / karsi yuz yok)
};
struct ChtPrepResult
{
    std::vector<std::vector<ChtFace>> faces; // bolge basina
    std::vector<int> nSolids;                // bolge basina ayrik kati sayisi
    std::vector<double> volume;
    std::vector<int> split;                  // ortusme siniri boyunca bolunen asil yuzler
};

// Bolgelerin katilarini genel birlestirmeyle (OCCT) ortak yuzlu hale getirir: kismen ortusen yuzler bolunur, ayni bolgenin
// degen katilari tek katida birlesir.  Her bolge kendi .brep dosyasina yazilir.  tol: ek temas toleransi (CAD birimi, 0: yok).
// boi: {hacim numarasi, dosya}: yalniz boyut icin kullanilan katilar oldugu gibi yazilir.  Donus false: err dolu.
bool chtPrepare(const std::string& cad, const std::vector<ChtPrepRegion>& regions, const std::vector<std::pair<int, std::string>>& boi,
                double tol, ChtPrepResult& out, std::string& err);

// Programin kendisini verilen argumanlarla cwd dizininde calistirir (cikti bu surecin ciktisina akar) ve cikis kodunu
// dondurur; baslatilamazsa -1.  Bu surec sonlandirilirsa alt surec de sonlanir.
int chtRunSelf(const std::vector<std::string>& args, const std::string& cwd);

}} // namespace pm::mimesh
