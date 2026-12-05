// OSCAR Private — İP-8p: alan ayrıştırma (global ağ + hücre->rank ataması -> rank başına alt ağ) ve halo değişimi.
//
// Alt ağ sözleşmesi (SubMesh::mesh):
//  * Yerel hücreler global numara sırasıyla numaralanır (cellMap artan) -> yerellik korunur.
//  * İç yüzler üst üçgen sıradadır (sahip artan, aynı sahipte komşu artan); sahip < komşu (DIC/DILU buna dayanır).
//  * Yamalar: önce özgün yamaların TAMAMI özgün sırada (bu rank'ta yüzü olmasa da size=0), ardından komşu rank
//    başına bir "processor" yaması, komşu rank artan sırada: ad "procBoundary<a>to<b>" (a = bu rank, b = komşu).
//  * İşlemci yaması yüzleri her iki tarafta da global yüz numarası artan sırada -> i. yüz iki tarafta aynı yüzdür.
//    Yön: her iki tarafta da yerel sahipten dışarı. Global sahibi bu rank'ta olan taraf yüzü olduğu gibi alır
//    (faceFlip=+1); diğer taraf nokta sırasını ters çevirir (ilk nokta korunur; faceFlip=-1). Sonuç:
//    Cf iki tarafta aynı, Sf_a = -Sf_b (yuvarlama düzeyinde).
//  * Noktalar: kullanılan global noktalar global sıra ile.
#pragma once

#include <cstring>
#include <string>
#include <vector>

#include "comm.hpp"
#include "mesh.hpp"

namespace oscar {

struct ProcPatch {
    int patch = -1;                    // alt ağdaki yama indisi
    int nbrRank = -1;
    std::vector<label> faceCells;      // yama yüzü i -> yerel sahip hücre
    std::vector<label> nbrCells;       // yama yüzü i -> komşu rank'taki karşı hücrenin YEREL indisi
    std::vector<label> globalFaces;    // yama yüzü i -> global yüz numarası (artan)
};

struct SubMesh {
    int rank = 0, nRanks = 1;
    Mesh mesh;                         // geometri hesaplanmamış; çağıran mesh.computeGeometry() çağırır
    std::vector<label> cellMap;        // yerel hücre -> global hücre
    std::vector<label> faceMap;        // yerel yüz -> global yüz
    std::vector<signed char> faceFlip; // yerel yüz yönü global yüze göre: +1 aynı, -1 ters (yalnız işlemci yüzü)
    std::vector<label> pointMap;       // yerel nokta -> global nokta
    int nOrigPatches = 0;              // mesh.patches[0..nOrigPatches) özgün yamalar
    std::vector<ProcPatch> procPatches;   // komşu rank artan
    label nProcFaces() const;
};

std::string procPatchName(int myRank, int nbrRank);

// Tüm rank'lar için alt ağlar (tek süreçte; thread arka ucu için)
std::vector<SubMesh> decompose(const Mesh& global, const std::vector<int>& cellRank, int nRanks);
// Tek rank (ayrı süreçler / TCP: her süreç yalnız kendi alt ağını kurar)
SubMesh decomposeRank(const Mesh& global, const std::vector<int>& cellRank, int nRanks, int rank);

// Ayrıştırma doğrulaması. global ve tüm alt ağlarda computeGeometry() çağrılmış olmalı.
struct DecompCheck {
    bool ok = true;
    std::vector<std::string> errors;
    double volumeRelErr = 0;             // |ΣV_alt - ΣV_global| / ΣV_global
    double maxCellVolRelErr = 0;         // max_c |V_yerel - V_global| / V_global
    std::vector<double> patchAreaRelErr; // özgün yama başına |Σ|Sf|_alt - Σ|Sf|_global| / Σ|Sf|_global
    double maxProcCfErr = 0;             // max |Cf_a - Cf_b| / sqrt(|Sf|)
    double maxProcSfErr = 0;             // max |Sf_a + Sf_b| / |Sf|
    label nProcFacesTotal = 0;           // iki taraf ayrı sayılır
    label nInterfaceFaces = 0;           // kesilen global iç yüz sayısı
};
DecompCheck checkDecomposition(const Mesh& global, const std::vector<SubMesh>& subs, double tol = 1e-12);

// İşlemci yüzü geometrisini iki tarafta BİT DÜZEYİNDE eşitler (computeGeometry'den sonra çağrılır).
// Neden: ters çevrilmiş nokta sırası Cf'yi yuvarlama düzeyinde (çatalda ~3e-12 x yüz boyu) farklı hesaplatır.
// Global sahibin tarafı (faceFlip=+1) yetkilidir; diğer taraf Cf'yi aynen, Sf'yi ters işaretle alır; magSf,
// wallDist, deltaCoeff bu yüzler için yeniden hesaplanır. Hücre hacmi/merkezi DEĞİŞMEZ.
void syncProcFaceGeometry(SubMesh& s, Comm& comm, int tag = 7101);   // her rank kendi alt ağı için (taşıma bağımsız)
void syncProcFaceGeometry(std::vector<SubMesh>& subs);              // tek süreç, tüm alt ağlar

// -------------------------------------------------------------------------------- halo değişimi
// İşlemci yamaları için hücre değerlerini komşularla değiş tokuş eder. Tek çağrıda tüm komşular:
// önce tüm gönderimler (tamponlu), sonra tüm alımlar -> kilitlenmesiz.
// nbrVals[i][k] = komşu rank'ın procPatches[i] yüzü k'nın karşısındaki hücresindeki değer.
class Halo {
public:
    static constexpr int kDefaultTag = 7001;
    Halo() = default;
    explicit Halo(const SubMesh& s);

    std::size_t nPatches() const { return nbr_.size(); }
    int nbrRank(std::size_t i) const { return nbr_[i]; }
    int patchIndex(std::size_t i) const { return patch_[i]; }
    const std::vector<label>& faceCells(std::size_t i) const { return faceCells_[i]; }

    template <class T>
    void exchange(Comm& comm, const std::vector<T>& cellVals, std::vector<std::vector<T>>& nbrVals,
                  int tag = kDefaultTag) const {
        static_assert(std::is_trivially_copyable<T>::value, "Halo: T bitwise kopyalanabilir olmalı");
        std::vector<T> buf;
        for (std::size_t i = 0; i < nbr_.size(); ++i) {
            const auto& fc = faceCells_[i];
            buf.resize(fc.size());
            for (std::size_t k = 0; k < fc.size(); ++k) buf[k] = cellVals[static_cast<std::size_t>(fc[k])];
            comm.sendVec(nbr_[i], tag, buf);
        }
        nbrVals.resize(nbr_.size());
        for (std::size_t i = 0; i < nbr_.size(); ++i) {
            nbrVals[i] = comm.recvVec<T>(nbr_[i], tag);
            if (nbrVals[i].size() != faceCells_[i].size())
                throw Error("halo: rank " + std::to_string(comm.rank()) + " <- " + std::to_string(nbr_[i]) +
                            " yama boyutu uyuşmuyor");
        }
    }

private:
    std::vector<int> nbr_, patch_;
    std::vector<std::vector<label>> faceCells_;
};

}  // namespace oscar
