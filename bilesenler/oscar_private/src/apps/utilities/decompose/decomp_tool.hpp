// OSCAR Private — İP-8d2: ön ayrıştırma aracı (`oscar_private vaka.json --decompose N [--method rcb|graph] [--threads T]`).
//
// Amaç: 80-100 M polihedral hücrelik ağı TEK düğümde (çok iş parçacıklı) P parçaya bölüp her parçayı
// <vaka kökü>/processor<K>/constant/polyMesh altına yazmak; çözücü (İP-8b1 ParCtx) yalnız kendi parçasını
// readProcessorMesh ile okur, global ağ hiçbir rank'ta tutulmaz.
//
// Akış (Mesh KURULMAZ; Mesh::computeGeometry ve cellFaces yok):
//   1. Akışlı okuma: points, faces (faceCompactList), owner, neighbour, boundary. İkili dosyalar doğrudan kompakt
//      çalışma dizilerine okunur: nokta/yüz/hücre sayıları < 2^31 ise indisler 32 bit (dosya label=64 olsa da),
//      aksi halde 64 bit; yüz ofsetleri her zaman 64 bit. ascii ya da faceList girdide readPolyMesh'e düşülür
//      (bellek sınırı yalnız ikili girdi için geçerlidir).
//   2. Doğrulama (Mesh::check ile aynı kurallar) -> bozuk ağda anlaşılır HATA.
//   3. Yaklaşık hücre merkezi: yüz nokta ortalamalarının ortalaması — approxCellCentres(Mesh) ile BİT AYNI
//      (yüz sırasıyla birikim; yüz ortalamaları parça parça paralel, birikim seri -> iş parçacığından bağımsız).
//   4. Kompakt grafik (buildCompactCellGraph) + bölümleme (partition; varsayılan RCB + refine + repair) + PartStats.
//   5. Parça parça akışlı yazım: hücre -> parça ve yerel indis dizileri, parça -> hücre ve parça -> yüz kovaları
//      (yüz sınıflama), parçalar iş parçacıklarına dağıtılır. Her parçanın dosyaları decompose()+writeProcessorMesh
//      çıktısıyla BAYT AYNIDIR (aynı hücre->parça ataması için; sözleşme: decomp.hpp başı).
//   6. Kökte decomp.json (en son yazılır: varlığı ayrıştırmanın tamamlandığını gösterir).
//
// Vaka kökü: mesh.type=polyMesh için polyMesh dizininin iki üstü (…/constant/polyMesh -> …); dizin adı
// constant/polyMesh değilse vaka dosyasının dizini. mesh.type=box için vaka dosyasının dizini (kutu ağı bellek içi
// kurulur). mesh.scale uygulanır (çözücünün okuduğu ağ ile aynı noktalar).
// Üzerine yazma YOK: kökte processor<N> dizini varsa açık HATA (araç hiçbir şey silmez; eski dizinleri kullanıcı siler).
// Sonuç (processor dizinleri + decomp.json) iş parçacığı sayısından BAĞIMSIZDIR (bayt aynı).
#pragma once

#include <string>
#include <vector>

#include "parallel/decomposition/partition.hpp"

namespace oscar {

struct DecomposeToolOptions {
    int nParts = 0;
    PartMethod method = PartMethod::RCB;
    int nThreads = 0;            // 0: donanım iş parçacığı sayısı (sonuç bundan bağımsız)
    PartOptions part;            // refine / repair / tolerans (nThreads alanı yukarıdakiyle ezilir)
    std::string toolVersion;     // decomp.json "tool" alanına
    bool verbose = true;         // stdout ilerleme satırları
    std::vector<int>* cellRankOut = nullptr;   // test: hücre -> parça ataması buraya kopyalanır
    bool forceIndex64 = false;   // test: sayılar < 2^31 olsa da 64 bit çalışma dizileri (çıktı aynı olmalı)
};

struct DecomposeToolReport {
    std::string root;            // processor<K> dizinlerinin yazıldığı vaka kökü
    std::string source;          // okunan polyMesh dizini (ya da kutu ağı için vaka dosyası)
    label nCells = 0, nFaces = 0, nInternalFaces = 0, nPoints = 0;
    int indexBits = 32;          // çalışma dizilerinin indis genişliği
    bool streamed = true;        // false: ascii/faceList girdi readPolyMesh ile okundu
    PartStats stats;
    double tRead = 0, tCentres = 0, tPartition = 0, tWrite = 0;
};

// polyMesh dizininden (path: polyMesh dizini, constant/ ya da vaka dizini) outRoot/processor<K> + outRoot/decomp.json.
DecomposeToolReport decomposePolyMesh(const std::string& meshPath, const std::string& outRoot,
                                      const DecomposeToolOptions& opt, double scale = 1.0);
// Vaka dosyasından (mesh.type/path/scale; kök kuralı yukarıda).
DecomposeToolReport decomposeCase(const std::string& caseFile, const DecomposeToolOptions& opt);

// argv içinde --decompose var mı
bool wantsDecompose(int argc, char** argv);
// Komut satırı girişi: oscar_private <vaka.json> --decompose N [--method rcb|graph] [--threads T]
// Çıkış kodu: 0 başarı, 1 hata (HATA: ...), 2 kullanım hatası.
int decomposeMain(int argc, char** argv, const std::string& version);
// --help satırları
const char* decomposeUsage();

}  // namespace oscar
