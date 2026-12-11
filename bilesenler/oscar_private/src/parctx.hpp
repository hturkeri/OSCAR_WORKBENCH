// OSCAR Private — İP-8b1: paralel SIMPLE altyapısı (ParContext).
//
// ParContext bir rank'ın paralel çözüm bağlamıdır: Comm*, kendi alt ağı (SubMesh; processor dizininden okunmuş YA DA
// bellek içi decompose ile kurulmuş), Halo, işlemci yüzü geometrisi, kanonik hücre->yüz CSR'ı, global indirgemeler,
// çok alanlı halo paketleme (HaloPack), etiket tablosu ve OSCAR_PAR_CHECK=1 denetim yardımcıları.
// GLOBAL AĞ TUTULMAZ: ParContext yalnız yerel SubMesh'i saklar; fromDecompose'a verilen global ağ yalnız kurulum
// sırasında okunur (test/masaüstü kipi), nesneye bağlanmaz.
//
// Alt ağ yüz düzeni (decomp.hpp sözleşmesi):
//   [0, nI)          yerel iç yüzler (global iç yüzlerle aynı yön, sahip < komşu)
//   [nI, nPhys)      fiziksel (özgün yama) sınır yüzleri
//   [nPhys, nFaces)  işlemci yüzleri: komşu rank artan, her yamada global yüz artan; yerel sahip = bu rank'taki hücre.
//   pf = f - nPhys  "işlemci yüzü indisi" (düz dizi); halo değerleri ve ProcFaceGeom bu indisle tutulur.
// Seride (P=1) işlemci yüzü yoktur: nPhys = nFaces().
//
// KANONİK ÇEKİRDEK KURALI (bit düzeyinde rank-bağımsızlık): bir işlemci yüzündeki her yüz büyüklüğü GLOBAL yönde
// hesaplanır: (sahip, komşu) = sign > 0 ? (yerel, halo) : (halo, yerel), yüz vektörü ProcFaceGeom::Sf (global yön).
// Alt ağ C/V/Cf global ağla bit aynı olduğundan iki taraf aynı ifadeyle AYNI bitleri bulur; bu, seri ağdaki iç yüz
// değeridir. Hücreye katkı sign * değer (seri: sahip +=, komşu -=) olarak eklenir.
#pragma once

#include <cstdint>
#include <cstring>
#include <memory>
#include <string>
#include <type_traits>
#include <vector>

#include "amg.hpp"
#include "comm.hpp"
#include "decomp.hpp"
#include "linsolve.hpp"
#include "mesh.hpp"

namespace oscar {

class ThreadPool;   // ileride (İP-8t): forRange bu havuza bağlanacak

// ------------------------------------------------------------------ etiket tablosu (TEK YER)
// Tüm paralel ileti etiketleri buradadır; yeni etiket buraya eklenir. Hepsi <= Comm::kMaxPortableUserTag (32763).
namespace partag {
constexpr int kHalo = 7001;          // decomp.hpp Halo varsayılanı
constexpr int kGeoSync = 7101;       // syncProcFaceGeometry açılış doğrulaması
constexpr int kLdu = 7201;           // LduMatrix arayüz halo'su
constexpr int kGamgHalo = 7211;      // GAMG V-döngüsü halo
constexpr int kGamgSetup = 7212;     // GAMG kurulum
constexpr int kGamgCoarse = 7213;    // GAMG en kaba seviye dağıtımı
constexpr int kMomentum = 7301;      // momentum (U, ∇U, rAU, HbyA halo)
constexpr int kPressure = 7302;      // basınç düzeltme (p, ∇p halo)
constexpr int kTurbulence = 7303;    // k-ω SST
constexpr int kEnergy = 7304;        // enerji (T)
constexpr int kWallDist = 7305;      // duvar mesafesi
constexpr int kInit = 7306;          // başlangıç (nbrCells, komşu C/V, başlangıç akıları)
constexpr int kOutput = 7401;        // çıktı birleştirme (gather)
constexpr int kReports = 7501;       // yama raporları
constexpr int kAll[] = {kHalo, kGeoSync, kLdu, kGamgHalo, kGamgSetup, kGamgCoarse, kMomentum, kPressure,
                        kTurbulence, kEnergy, kWallDist, kInit, kOutput, kReports};
}  // namespace partag
static_assert(partag::kHalo == Halo::kDefaultTag, "etiket tablosu: Halo");
static_assert(partag::kLdu == LduMatrix::kDefaultHaloTag, "etiket tablosu: LduMatrix");
static_assert(partag::kGamgHalo == Gamg::kTagHalo && partag::kGamgSetup == Gamg::kTagSetup &&
                  partag::kGamgCoarse == Gamg::kTagCoarse, "etiket tablosu: GAMG");
static_assert(partag::kReports <= Comm::kMaxPortableUserTag, "etiket tablosu: taşınabilir üst sınır");

// ------------------------------------------------------------------ döngü yardımcısı
// forRange(n, fn): fn(i), i = 0..n-1. Şimdilik seri (sıra sabit); ileride ThreadPool verilince bloklara bölünecek.
// fn yalnız i'ye ait çıktıya yazmalıdır (yarış yok); indirgeme gerekiyorsa çağıran ayrı yapar.
template <class Fn>
inline void forRange(label n, Fn&& fn, ThreadPool* pool = nullptr) {
    (void)pool;
    for (label i = 0; i < n; ++i) fn(i);
}

// ------------------------------------------------------------------ işlemci yüzü geometrisi
// Tüm büyüklükler GLOBAL yönde (global sahip -> global komşu); iki tarafta BİT AYNI ve seri ağın iç yüz değerleriyle
// (Mesh::w/deltaCoeff/corrVec/skewVec/Sf/magSf) bit aynı. Yerel yöndeki yüz vektörü: sign * Sf.
struct ProcFaceGeom {
    scalar w = 0.5;          // global sahip enterpolasyon ağırlığı
    scalar deltaCoeff = 0;   // 1/(n·d)
    Vec3 corrVec;            // n - d·deltaCoeff
    Vec3 skewVec;            // Cf - (C_sahip + (1-w) d)  (|k| <= 1e-8|d| ise 0)
    Vec3 Sf;                 // global yönlü yüz alan vektörü
    scalar magSf = 0;
    signed char sign = 1;    // +1: yerel hücre global sahip; -1: yerel hücre global komşu
};

// İşlemci yüzlerinde akı antisimetrisi denetimi sonucu (toplu; tüm rank'larda aynı)
struct ProcAntisymReport {
    long long nFaces = 0;        // denetlenen işlemci yüzü (iki taraf ayrı sayılır)
    long long nBitMismatch = 0;  // phi_a != -phi_b (bit düzeyinde) olan yüz sayısı
    scalar maxAbs = 0;           // max |phi_a + phi_b|
};

// FNV-1a (64 bit)
std::uint64_t fnv1a(const void* data, std::size_t bytes, std::uint64_t h = 14695981039346656037ull);
// OSCAR_PAR_CHECK=1 ise true (süreç başına bir kez okunur)
bool parCheckEnabled();
// "PARCHECK <ad> <016x özet>" satırı (stdout)
void parCheckPrint(const std::string& name, std::uint64_t hash);
// Seri (global hücre sırası = yerel sıra) özet: ParContext::globalHash ile aynı tanım
std::uint64_t serialFieldHash(const std::vector<scalar>& cellVals);
std::uint64_t serialFieldHash(const std::vector<Vec3>& cellVals);

class ParContext {
public:
    // TOPLU (tüm rank'lar aynı sırada): alt ağı devralır; geometri yoksa hesaplar; nbrCells'i tek halo değişimiyle doldurur
    // (doluysa doğrular); komşu hücre C/V'yi alır; ProcFaceGeom ve kanonik CSR'ı kurar; açılış geometri doğrulaması yapar.
    ParContext(Comm& comm, SubMesh&& sub);
    ParContext(const ParContext&) = delete;
    ParContext& operator=(const ParContext&) = delete;

    // <caseDir>/processor<rank> (global ağ yok). TOPLU.
    static std::unique_ptr<ParContext> fromProcessorDir(Comm& comm, const std::string& caseDir,
                                                        const PolyMeshReadOptions& opt = PolyMeshReadOptions());
    // Bellek içi ayrıştırma (global ağ yalnız okunur, SAKLANMAZ). TOPLU.
    static std::unique_ptr<ParContext> fromDecompose(Comm& comm, const Mesh& global, const std::vector<int>& cellRank);

    // ---- kimlik
    Comm& comm() const { return *comm_; }
    int rank() const { return comm_->rank(); }
    int nRanks() const { return comm_->size(); }
    bool master() const { return comm_->rank() == 0; }
    bool parallel() const { return comm_->size() > 1; }

    // ---- ağ
    const SubMesh& sub() const { return sub_; }
    const Mesh& mesh() const { return sub_.mesh; }
    const Halo& halo() const { return halo_; }
    label nCells() const { return sub_.mesh.nCells; }
    label nPhysFaces() const { return nPhys_; }
    label nProcFaces() const { return sub_.mesh.nFaces() - nPhys_; }
    int nOrigPatches() const { return sub_.nOrigPatches; }
    long long nGlobalCells() const { return nGlobalCells_; }
    const std::vector<label>& cellMap() const { return sub_.cellMap; }

    // ---- işlemci yüzleri (pf = f - nPhysFaces())
    const std::vector<ProcFaceGeom>& procGeom() const { return pg_; }
    const ProcFaceGeom& procGeom(label pf) const { return pg_[static_cast<std::size_t>(pf)]; }
    const std::vector<label>& procFaceCell() const { return pfCell_; }      // pf -> yerel hücre
    const std::vector<label>& procFaceNbrCell() const { return pfNbr_; }    // pf -> komşu rank'taki YEREL hücre
    const std::vector<int>& procFaceNbrRank() const { return pfRank_; }     // pf -> komşu rank
    const std::vector<Vec3>& nbrC() const { return nbrC_; }                 // pf -> komşu hücre merkezi (bit aynı)
    const std::vector<scalar>& nbrV() const { return nbrV_; }               // pf -> komşu hücre hacmi

    // ---- kanonik hücre -> (yerel yüz, işaret) CSR
    // Hücre c'nin yüzleri cellFaceIdx[cellFaceStart[c] .. cellFaceStart[c+1]) aralığında, GLOBAL YÜZ NUMARASI ARTAN
    // (iç < sınır kuralı: global iç yüzler — işlemci yüzleri dahil — fiziksel sınır yüzlerinden önce). Bu, seri
    // "for f<nI: a[o]+=t, a[n]-=t; for f>=nI: a[o]+=t" saçma döngüsünün hücre başına toplama sırasıdır: toplama
    // (gather) bu sırayla yapılırsa seri sonuçla bit aynıdır. cellFaceSign: +1 c yüzün GLOBAL sahibi, -1 global komşusu
    // (= (owner[f]==c ? 1 : -1) * mesh.globalFlip(f)).
    const std::vector<label>& cellFaceStart() const { return cfStart_; }
    const std::vector<label>& cellFaceIdx() const { return cfIdx_; }
    const std::vector<signed char>& cellFaceSign() const { return cfSign_; }

    // ---- global indirgemeler (binomial ağaç; P=1'de kimlik). TOPLU.
    scalar gSum(scalar x) const { return comm_->allreduceSum(x); }
    scalar gMax(scalar x) const { return comm_->allreduceMax(x); }
    scalar gMin(scalar x) const { return comm_->allreduceMin(x); }
    void gSum(std::vector<scalar>& v) const { comm_->allreduce(v, ReduceOp::Sum); }
    void gMax(std::vector<scalar>& v) const { comm_->allreduce(v, ReduceOp::Max); }
    void gMin(std::vector<scalar>& v) const { comm_->allreduce(v, ReduceOp::Min); }
    void gReduce(std::vector<scalar>& v, const std::vector<ReduceOp>& ops) const { comm_->allreduce(v, ops); }
    long long gSum(long long x) const { return comm_->allreduceSum(x); }
    long long gMax(long long x) const { return comm_->allreduceMax(x); }

    // ---- halo (tek alan). TOPLU. procVals[pf] = komşu rank'taki karşı hücrenin değeri.
    template <class T>
    void haloCells(const std::vector<T>& cellVals, std::vector<T>& procVals, int tag) const;
    // İşlemci yüzü alanı (düz, nProcFaces) için karşı tarafın aynı yüzdeki değeri. TOPLU.
    template <class T>
    void haloFaces(const std::vector<T>& procFaceVals, std::vector<T>& nbrFaceVals, int tag) const;

    // ---- OSCAR_PAR_CHECK denetimleri. TOPLU.
    // Global hücre sırasıyla FNV-1a (değerlerin baytları); rank 0'da gather; sonuç tüm rank'lara yayınlanır.
    // Seri serialFieldHash ile aynı tanım -> P'den bağımsız, bit aynı alanlar aynı özeti verir.
    // NOT: rank 0'a tüm alanı toplar; yalnız hata ayıklama (OSCAR_PAR_CHECK=1) içindir.
    // (gather ayrılmış toplu işlem etiketlerini kullanır; kullanıcı etiketi gerekmez)
    std::uint64_t globalHash(const std::vector<scalar>& cellVals) const;
    std::uint64_t globalHash(const std::vector<Vec3>& cellVals) const;
    // parCheckEnabled() ise özet hesaplar ve rank 0 "PARCHECK <ad> <özet>" yazar (kapalıysa iletişim yok)
    void parCheck(const std::string& name, const std::vector<scalar>& cellVals) const;
    void parCheck(const std::string& name, const std::vector<Vec3>& cellVals) const;
    // Yüz akısı (nFaces, YEREL yön) işlemci yüzlerinde antisimetrik mi: phi_a == -phi_b bit düzeyinde.
    ProcAntisymReport checkProcAntisymmetry(const std::vector<scalar>& faceField, int tag) const;

private:
    template <class T>
    std::uint64_t globalHashT(const std::vector<T>& cellVals) const;
    void exchangeBytes(const std::vector<std::vector<char>>& sendPerPatch, std::vector<std::vector<char>>& recvPerPatch,
                       int tag) const;

    Comm* comm_;
    SubMesh sub_;
    Halo halo_;
    label nPhys_ = 0;
    long long nGlobalCells_ = 0;
    std::vector<label> patchPf0_;   // proc yaması i -> ilk pf
    std::vector<ProcFaceGeom> pg_;
    std::vector<label> pfCell_, pfNbr_;
    std::vector<int> pfRank_;
    std::vector<Vec3> nbrC_;
    std::vector<scalar> nbrV_;
    std::vector<label> cfStart_, cfIdx_;
    std::vector<signed char> cfSign_;

    friend class HaloPack;
};

// ------------------------------------------------------------------ çok alanlı halo paketi
// Kullanım:  HaloPack(ctx, partag::kMomentum).add(p, pH).add(U, UH).exchange();
// Komşu başına TEK ileti: alanlar eklenme sırasıyla, her alan yamanın yüz sırasıyla. Çıkışlar düz (nProcFaces) diziler.
// exchange TOPLU; aynı HaloPack tekrar exchange edilebilir (girişlerin güncel değerleriyle).
class HaloPack {
public:
    HaloPack(const ParContext& ctx, int tag) : ctx_(&ctx), tag_(tag) {}
    template <class T>
    HaloPack& add(const std::vector<T>& cellVals, std::vector<T>& procVals) {
        static_assert(std::is_trivially_copyable<T>::value, "HaloPack: T bitwise kopyalanabilir olmalı");
        Entry e;
        e.src = &cellVals;
        e.dst = &procVals;
        e.esz = sizeof(T);
        e.srcData = [](const void* v) { return reinterpret_cast<const char*>(static_cast<const std::vector<T>*>(v)->data()); };
        e.srcSize = [](const void* v) { return static_cast<const std::vector<T>*>(v)->size(); };
        e.dstPrep = [](void* v, std::size_t n) {
            auto* d = static_cast<std::vector<T>*>(v);
            d->resize(n);
            return reinterpret_cast<char*>(d->data());
        };
        entries_.push_back(e);
        return *this;
    }
    void exchange();
    std::size_t nFields() const { return entries_.size(); }

private:
    struct Entry {
        const void* src = nullptr;
        void* dst = nullptr;
        std::size_t esz = 0;
        const char* (*srcData)(const void*) = nullptr;
        std::size_t (*srcSize)(const void*) = nullptr;
        char* (*dstPrep)(void*, std::size_t) = nullptr;
    };
    const ParContext* ctx_;
    int tag_;
    std::vector<Entry> entries_;
};

// ------------------------------------------------------------------ şablon gövdeleri
template <class T>
void ParContext::haloCells(const std::vector<T>& cellVals, std::vector<T>& procVals, int tag) const {
    HaloPack(*this, tag).add(cellVals, procVals).exchange();
}

template <class T>
void ParContext::haloFaces(const std::vector<T>& procFaceVals, std::vector<T>& nbrFaceVals, int tag) const {
    static_assert(std::is_trivially_copyable<T>::value, "haloFaces: T bitwise kopyalanabilir olmalı");
    if (label(procFaceVals.size()) != nProcFaces()) throw Error("haloFaces: giriş boyutu nProcFaces değil");
    const std::size_t nP = sub_.procPatches.size();
    std::vector<std::vector<char>> snd(nP), rcv;
    for (std::size_t i = 0; i < nP; ++i) {
        const std::size_t n = sub_.procPatches[i].faceCells.size();
        snd[i].resize(n * sizeof(T));
        if (n) std::memcpy(snd[i].data(), procFaceVals.data() + patchPf0_[i], n * sizeof(T));
    }
    exchangeBytes(snd, rcv, tag);
    nbrFaceVals.resize(procFaceVals.size());
    for (std::size_t i = 0; i < nP; ++i) {
        const std::size_t n = sub_.procPatches[i].faceCells.size();
        if (rcv[i].size() != n * sizeof(T)) throw Error("haloFaces: komşudan gelen boyut uyuşmuyor");
        if (n) std::memcpy(nbrFaceVals.data() + patchPf0_[i], rcv[i].data(), n * sizeof(T));
    }
}

}  // namespace oscar
