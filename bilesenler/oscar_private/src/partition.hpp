// OSCAR Private — İP-8p: ağ bölümleyici (alan ayrıştırma için hücre -> parça ataması).
// Yöntemler: RCB (ağırlıklı koordinat ikiye bölme) ve grafik büyütme (BFS tohumlu özyinelemeli ikiye bölme).
// Her iki yöntemin sonunda isteğe bağlı k-yollu sınır iyileştirme (FM benzeri açgözlü, dengesizlik kısıtlı)
// ve bağlantısız parça onarımı uygulanır. Tamamen deterministiktir (rastgelelik yok). Yalnız C++17 std.
#pragma once

#include <string>
#include <vector>

#include "mesh.hpp"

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
};

// Hücre komşuluk grafiği (CSR; yalnız iç yüzler). adj[xadj[c]..xadj[c+1]) komşu hücreler.
struct CellGraph {
    std::vector<label> xadj;
    std::vector<label> adj;
    label nCells() const { return label(xadj.size()) - 1; }
};
CellGraph buildCellGraph(const Mesh& m);

// Hücre merkezleri: m.C doluysa o, değilse yüz nokta ortalamalarının ortalaması (geometri gerektirmez).
std::vector<Vec3> approxCellCentres(const Mesh& m);

// Ana API: hücre -> parça (0..nParts-1). nParts >= 1, nParts <= nCells.
std::vector<int> partition(const Mesh& m, int nParts, PartMethod method, const PartOptions& opt = PartOptions());

// Alt düzey adımlar (test/deney için açık)
std::vector<int> partitionRCB(const std::vector<Vec3>& centres, const std::vector<double>& w, int nParts);
std::vector<int> partitionGraphGrow(const CellGraph& g, const std::vector<double>& w, int nParts);
// k-yollu iyileştirme; döndürür: taşınan hücre sayısı
label refinePartition(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                      double tol, int passes);
// bağlantısız bileşenleri en çok yüz paylaştıkları komşu parçaya katar; döndürür: taşınan bileşen sayısı
label repairConnectivity(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts);

struct PartStats {
    int nParts = 0;
    std::vector<double> weight;        // parça ağırlıkları
    std::vector<label> nCells;
    std::vector<int> nComponents;      // parça başına bağlı bileşen sayısı
    std::vector<int> nNeighbours;      // parça başına komşu parça sayısı
    double imbalance = 0;              // maks/ortalama - 1
    label nCutFaces = 0;               // farklı parçalar arasındaki iç yüzler
    label nInternalFaces = 0;
    double cutRatio = 0;               // nCutFaces / nInternalFaces
    bool allConnected = true;
    int graphComponents = 1;           // özgün ağın bağlı bileşen sayısı
};
PartStats partitionStats(const CellGraph& g, const std::vector<double>& w, const std::vector<int>& part, int nParts);
// parça p'nin bağlı bileşen sayısı
std::vector<int> componentsPerPart(const CellGraph& g, const std::vector<int>& part, int nParts);

}  // namespace oscar
