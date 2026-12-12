// OSCAR Private — global sıralı paralel G/Ç (HDF5 kayıt dosyaları için).
//
// İlke: dosyadaki her dizi GLOBAL sıradadır (global hücre / yüz / sınır yüzü / nokta numarası). Dosya hangi rank sayısıyla
// yazılmış olursa olsun her rank sayısıyla (1, 4, 16, ...) açılabilir: okuyan rank yalnız kendi global numaralarını seçer.
//
// IoLayout: bir rank'ın yerel -> global eşlemesi ve "katkı" kümeleri. Katkı kümeleri tüm rank'lar üzerinde global diziyi
// AYRIK ve EKSİKSİZ örter (her global satırı tam bir rank yazar):
//   hücre        : yerel tüm hücreler
//   yüz          : yerel iç yüzler + fiziksel sınır yüzleri + işlemci yüzlerinden global yönü yerelle aynı olanlar (flip > 0)
//   sınır yüzü   : fiziksel sınır yüzleri (global sınır numarası = global yüz - global iç yüz sayısı)
//   nokta        : yerel tüm noktalar (aynı nokta birden çok rank'ta olabilir; birleştirici yinelenenlerin bit düzeyinde
//                  aynı olduğunu denetleyip birini yazar: writeRows(..., allowDuplicates = true))
//
// GlobalWriter (TOPLU): yazılacak satırlar K "birleştirici" rank'a global numara bloklarıyla dağıtılır (blok b =
// [N b / K, N (b+1) / K)); her birleştirici bloğunu BİTİŞİK tek bir hiperdilim olarak yazar. Birleştiriciler dosyaya
// SIRAYLA yazar (dosyayı açar, bloğunu yazar, kapatır; aradaki engel sırayı korur) — MPI'sız TCP ve masaüstü kiplerinde
// tek bir paylaşılan dosya böyle güvenle yazılır. Seride (comm == nullptr) dağıtım yoktur, dosya baştan sona açık kalır.
// MPI derlemesi paralel HDF5 ile bağlandıysa (OSCAR_HDF5_PARALLEL) ve iletişim MPI ise dosya tüm rank'larda MPI-IO ile
// açılır, bloklar AYNI ANDA tek toplu yazımla yazılır (birleştirici sayısı vars. min(P, 64); OSCAR_HDF5_MPIO=0 sırayla kipe
// döndürür). Dosya içeriği iki kipte de aynıdır.
//
// Sağlama: her veri kümesine "oscar_checksum" özniteliği yazılır: Σ_i karıştır(i, satır_i baytları) mod 2^64 (satır
// konumuna duyarlı, sıradan bağımsız toplanabilir). Okumada her rank katkı kümesindeki satırların toplamını hesaplar,
// toplam dosyadakiyle karşılaştırılır. HDF5 ayrıca parça başına Fletcher-32 denetler.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "parallel/communication/comm.hpp"
#include "core/core.hpp"
#include "io/output/hdf5/H5File.hpp"
#include "mesh/mesh.hpp"

namespace oscar {

class ParContext;

struct IoLayout {
    Comm* comm = nullptr;   // nullptr: seri
    int rank = 0, nRanks = 1;
    // global boyutlar
    std::int64_t nCells = 0, nFaces = 0, nInternal = 0, nPoints = 0;
    std::int64_t nBoundary() const { return nFaces - nInternal; }
    // yerel boyutlar
    label nLocalCells = 0, nLocalInternal = 0, nLocalPhys = 0, nLocalFaces = 0, nLocalPoints = 0;
    // yerel -> global (seride boş = özdeş)
    std::vector<std::int64_t> cellGid, faceGid, pointGid;
    std::vector<signed char> faceFlip;   // yerel yüz yönü global yüze göre (+1 / -1)
    std::vector<std::int64_t> procNbrCell;   // işlemci yüzü pf = f - nLocalPhys -> komşu rank'taki hücrenin GLOBAL numarası
    // yerel yüz f'nin GLOBAL sahip / komşu hücresi (iç ve işlemci yüzleri; fiziksel sınırda komşu -1)
    std::int64_t globalOwner(const Mesh& m, label f) const;
    std::int64_t globalNeighbour(const Mesh& m, label f) const;

    bool serial() const { return comm == nullptr; }
    std::int64_t cell(label c) const { return cellGid.empty() ? c : cellGid[size_t(c)]; }
    std::int64_t face(label f) const { return faceGid.empty() ? f : faceGid[size_t(f)]; }
    signed char flip(label f) const { return faceFlip.empty() ? 1 : faceFlip[size_t(f)]; }
    std::int64_t point(label p) const { return pointGid.empty() ? p : pointGid[size_t(p)]; }
    // katkı kümeleri (yerel indisler)
    std::vector<label> ownedFaces;    // yazdığı yerel yüzler (global yön = yerel yön)

    static IoLayout serialLayout(const Mesh& m);
    static IoLayout parallelLayout(const ParContext& X);   // TOPLU
};

// Konuma duyarlı, toplanabilir sağlama
std::uint64_t rowHash(std::int64_t gid, const void* row, std::size_t bytes);
// TOPLU: rank başına kısmi toplamları (mod 2^64) birleştirir (seride kimlik)
std::uint64_t reduceHash(Comm* comm, std::uint64_t partial);
std::vector<std::uint64_t> reduceHashes(Comm* comm, const std::vector<std::uint64_t>& partial);
// Satırların sağlama katkısı: Σ rowHash(gids[i], rows + i*rowBytes)
std::uint64_t partialHash(const std::vector<std::int64_t>& gids, const void* rows, std::size_t rowBytes);
std::string hashHex(std::uint64_t h);

struct WriterOptions {
    int compression = 1;   // 0: yok, 1..9 deflate
    int aggregators = 0;   // 0: otomatik (min(P, 8))
};

class GlobalWriter {
public:
    // TOPLU. Rank 0 dosyayı oluşturur (varsa üzerine yazar).
    GlobalWriter(const std::string& path, const IoLayout& L, const WriterOptions& o);
    ~GlobalWriter();
    const std::string& path() const { return path_; }
    // "seri" | "sıralı birleştirici (K)" | "MPI-IO toplu (K birleştirici)"
    std::string modeName() const;

    // Sabit uzunluklu satırlar: nGlobal satır, satır başına ncomp eleman (tür t). gids[i] yerel satır i'nin global
    // numarası, data[i*ncomp ...] değerleri. Tüm rank'ların gids birleşimi [0, nGlobal) aralığını AYRIK ve EKSİKSİZ
    // örtmelidir (yoksa Error). allowDuplicates: aynı global satır birden çok rank'tan gelebilir (bitleri aynı olmalı).
    // TOPLU. Döner: sağlama (tüm rank'larda aynı).
    std::uint64_t writeRows(const std::string& dset, h5::DType t, std::int64_t nGlobal, int ncomp,
                            const std::vector<std::int64_t>& gids, const void* data, bool allowDuplicates = false);
    // Değişken uzunluklu satırlar (int64): satır i'nin değerleri vals[off[i] .. off[i+1]). Dosyaya iki veri kümesi:
    //   <dset>_offsets [nGlobal+1] (global ofsetler) ve <dset> [toplam]. TOPLU. Döner: değer veri kümesinin sağlaması.
    std::uint64_t writeVarRows(const std::string& dset, std::int64_t nGlobal, const std::vector<std::int64_t>& gids,
                               const std::vector<std::int64_t>& off, const std::vector<std::int64_t>& vals);
    // Rank 0'ın yazdığı küçük üstveri (diğer rank'larda çağrı yok sayılır; TOPLU değil). close()'da uygulanır.
    void attr(const std::string& obj, const std::string& name, const std::string& v);
    void attr(const std::string& obj, const std::string& name, std::int64_t v);
    void attr(const std::string& obj, const std::string& name, double v);
    void strings(const std::string& dset, const std::vector<std::string>& v);   // yalnız rank 0'ın verisi kullanılır
    // TOPLU: bekleyen üstveriyi yazar, dosyayı kapatır.
    void close();

private:
    struct Pending {
        int kind;   // 0 dizge, 1 tamsayı, 2 gerçel, 3 dizge listesi
        std::string obj, name, s;
        std::int64_t i = 0;
        double d = 0;
        std::vector<std::string> list;
    };
    std::string path_;
    const IoLayout& L_;
    WriterOptions o_;
    int K_ = 1;
    bool mpio_ = false;   // paralel HDF5: dosya tüm rank'larda açık, bloklar MPI-IO ile TOPLU yazılır (sıra yok)
    h5::File f_;   // seride ve MPI-IO kipinde açık tutulur
    std::vector<Pending> pending_;
    bool closed_ = false;
    std::int64_t blockLo(std::int64_t n, int b) const { return n * b / K_; }
    int aggRank(int b) const;
    int blockOf(std::int64_t n, std::int64_t gid) const;
    // birleştiricilere dağıtım: rank başına [gid][satır baytları] kayıtları -> birleştiricinin bloğu (sıralı)
    std::vector<char> redistribute(std::int64_t nGlobal, std::size_t rowBytes, const std::vector<std::int64_t>& gids,
                                   const char* data, bool allowDuplicates, int& myBlock);
    template <class Fn>
    void inTurn(const Fn& fn);   // birleştiriciler sırayla dosyaya erişir (MPI-IO kipinde: hepsi birlikte, TOPLU)
    void createDatasets(const std::vector<std::pair<std::string, std::int64_t>>& dsets, h5::DType t, int ncomp);
};

class GlobalReader {
public:
    // Her rank dosyayı salt okunur açar (TOPLU değil).
    GlobalReader(const std::string& path, const IoLayout& L);
    h5::File& file() { return f_; }
    const h5::File& file() const { return f_; }
    // gids (yerel sıra; herhangi bir sırada) satırlarını okur: out[i*ncomp ...]. Bitişik koşular birleştirilir.
    void readRows(const std::string& dset, h5::DType t, int ncomp, const std::vector<std::int64_t>& gids, void* out) const;
    // Dosyadaki "oscar_checksum" (yoksa "")
    std::string expectedHash(const std::string& dset) const;

private:
    h5::File f_;
    const IoLayout& L_;
};

}  // namespace oscar
