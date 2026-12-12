// OSCAR Private — İP-8p: ağ bölümleyici (alan ayrıştırma için hücre -> parça ataması).
// Yöntemler: RCB (ağırlıklı koordinat ikiye bölme) ve grafik büyütme (BFS tohumlu özyinelemeli ikiye bölme).
// Her iki yöntemin sonunda isteğe bağlı k-yollu sınır iyileştirme (paralel, Jacobi tipi, yönlü alt turlar,
// dengesizlik kısıtlı) ve bağlantısız parça onarımı (parça başına paralel BFS) uygulanır.
// Tamamen deterministiktir (rastgelelik yok) ve sonuç iş parçacığı sayısından BAĞIMSIZDIR. Yalnız C++17 std.
//
// İP-8p1 (100 M hücre ölçeği):
//  * RCB her seviyede std::sort yerine ağırlıklı nth_element seçimi (seviye başına O(N)); özyineleme dalları
//    std::thread ile koşar; 2'nin kuvveti olmayan parça sayıları orantılı bölünür (k1 = n/2, hedef = W k1/n).
//  * Global Mesh gerektirmeyen giriş: hücre merkezleri + kompakt CSR hücre bağlantısı (CompactCellGraph,
//    int64 satır başı + int32 komşu indisi; nCells < 2^31). Ön ayrıştırma aracı Mesh kurmadan çağırabilir:
//        CompactCellGraph g = buildCompactCellGraph(nCells, nInternalFaces, owner, neighbour);
//        std::vector<int> part = partition(centres, g, nParts, PartMethod::RCB, opt);
//  * Mesh tabanlı arayüz (partition(Mesh,...), CellGraph, partitionStats(CellGraph,...)) geri uyumludur.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "mesh/mesh.hpp"

namespace oscar {

enum class PartMethod { RCB, GraphGrow };

PartMethod partMethodFromString(const std::string& s);   // "rcb" | "graph" (Error fırlatır)
const char* partMethodName(PartMethod m);

struct PartOptions {
    double imbalanceTol = 0.03;        // kabul edilen maks/ortalama - 1 (ağırlıklı)
    bool refine = true;                // k-yollu sınır iyileştirme
    bool repairConnectivity = true;    // bağlantısız parça onarımı
    int refinePasses = 10;             // iyileştirme turu üst sınırı (her tur)
    int maxRounds = 6;                 // (iyileştir, onar) döngüsü üst sınırı
    std::vector<double> cellWeights;   // boşsa tüm hücreler 1
    int nThreads = 0;                  // 0: donanım iş parçacığı sayısı; SONUÇ BUNDAN BAĞIMSIZDIR
};

// Hücre komşuluk grafiği (CSR; yalnız iç yüzler). adj[xadj[c]..xadj[c+1]) komşu hücreler.
// İki hücre birden çok yüz paylaşıyorsa komşu o kadar kez yer alır (kenar ağırlığı = yüz sayısı).
struct CellGraph {
    std::vector<label> xadj;
    std::vector<label> adj;
    label nCells() const { return label(xadj.size()) - 1; }
};
CellGraph buildCellGraph(const Mesh& m);

// Kompakt CSR (bellek: 8 (nCells+1) + 4 (2 nInternalFaces) bayt). Satırlar komşu numarasına göre sıralıdır
// (iş parçacığı sayısından bağımsız, kanonik). nCells < 2^31 olmalı (aksi halde Error).
struct CompactCellGraph {
    std::vector<std::int64_t> xadj;
    std::vector<std::int32_t> adj;
    label nCells() const { return label(xadj.size()) - 1; }
};
// Mesh'siz kurulum: iç yüzlerin sahip/komşu dizileri (yüz sırası serbest). nThreads: 0 = donanım.
CompactCellGraph buildCompactCellGraph(label nCells, label nInternalFaces, const label* owner, const label* neighbour,
                                       int nThreads = 0);
CompactCellGraph buildCompactCellGraph(label nCells, label nInternalFaces, const std::int32_t* owner,
                                       const std::int32_t* neighbour, int nThreads = 0);
CompactCellGraph buildCompactCellGraph(const Mesh& m, int nThreads = 0);

// Hücre merkezleri: m.C doluysa o, değilse yüz nokta ortalamalarının ortalaması (geometri gerektirmez).
std::vector<Vec3> approxCellCentres(const Mesh& m);

// Ana API: hücre -> parça (0..nParts-1). nParts >= 1, nParts <= nCells.
std::vector<int> partition(const Mesh& m, int nParts, PartMethod method, const PartOptions& opt = PartOptions());
// Mesh'siz API (ön ayrıştırma aracı): centres.size() == g.nCells(). GraphGrow centres kullanmaz (boş olabilir).
std::vector<int> partition(const std::vector<Vec3>& centres, const CompactCellGraph& g, int nParts, PartMethod method,
                           const PartOptions& opt = PartOptions());
std::vector<int> partition(const std::vector<Vec3>& centres, const CellGraph& g, int nParts, PartMethod method,
                           const PartOptions& opt = PartOptions());

// Alt düzey adımlar (test/deney için açık). w boşsa birim ağırlık.
std::vector<int> partitionRCB(const std::vector<Vec3>& centres, const std::vector<double>& w, int nParts,
                              int nThreads = 0);
std::vector<int> partitionGraphGrow(const CellGraph& g, const std::vector<double>& w, int nParts);
std::vector<int> partitionGraphGrow(const CompactCellGraph& g, const std::vector<double>& w, int nParts);
// k-yollu iyileştirme; döndürür: taşınan hücre sayısı
label refinePartition(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                      double tol, int passes, int nThreads = 0);
label refinePartition(const CompactCellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                      double tol, int passes, int nThreads = 0);
// bağlantısız bileşenleri en çok yüz paylaştıkları komşu parçaya katar; döndürür: taşınan bileşen sayısı
label repairConnectivity(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                         int nThreads = 0);
label repairConnectivity(const CompactCellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                         int nThreads = 0);

struct PartStats {
    int nParts = 0;
    std::vector<double> weight;        // parça ağırlıkları
    std::vector<label> nCells;
    std::vector<int> nComponents;      // parça başına bağlı bileşen sayısı
    std::vector<int> nNeighbours;      // parça başına komşu parça sayısı
    std::vector<label> procFaces;      // parça başına işlemci (arayüz) yüzü sayısı
    double imbalance = 0;              // maks/ortalama - 1
    label nCutFaces = 0;               // farklı parçalar arasındaki iç yüzler
    label nInternalFaces = 0;
    double cutRatio = 0;               // nCutFaces / nInternalFaces
    double cellsPerPart = 0;           // nCells / nParts
    double procFacesPerCell = 0;       // Σ_p procFaces_p / Σ_p nCells_p  (= 2 nCutFaces / nCells)
    double maxProcFacesPerCell = 0;    // maks_p procFaces_p / nCells_p
    // işlemci yüzü oranı: parça alt ağının (fiziksel sınır hariç) yüzleri içinde işlemci yüzü payı,
    // procFaces_p / (parça içi iç yüz_p + procFaces_p). Toplam: 2 nCut / (nInternalFaces + nCut)
    double procFaceFraction = 0;
    double maxProcFaceFraction = 0;
    double avgNeighbours = 0;          // ortalama komşu parça sayısı
    int maxNeighbours = 0;             // en çok komşu parça sayısı
    bool allConnected = true;
    int graphComponents = 1;           // özgün ağın bağlı bileşen sayısı
};
PartStats partitionStats(const CellGraph& g, const std::vector<double>& w, const std::vector<int>& part, int nParts,
                         int nThreads = 0);
PartStats partitionStats(const CompactCellGraph& g, const std::vector<double>& w, const std::vector<int>& part,
                         int nParts, int nThreads = 0);
// parça p'nin bağlı bileşen sayısı
std::vector<int> componentsPerPart(const CellGraph& g, const std::vector<int>& part, int nParts, int nThreads = 0);
std::vector<int> componentsPerPart(const CompactCellGraph& g, const std::vector<int>& part, int nParts,
                                   int nThreads = 0);

}  // namespace oscar
