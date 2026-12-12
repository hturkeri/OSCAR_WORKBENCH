// OSCAR Private — OP-B1: bölgeli ön ayrıştırma (`oscar_private [vaka.json] --decompose N --regions bolgeler.json`).
//
// Amaç: polyMesher'ın AYRI ikili polyMesh olarak ürettiği bölgelerden (ve aynı bölgenin dönel/ötelemeli örneklerinden)
// GLOBAL AĞI HİÇ KURMADAN doğrudan <kök>/processor<K>/constant/polyMesh yazmak. Tepe bellek ≈ en büyük tek bölgenin
// kompakt dizileri + arayüz tabloları (+ bölge başına 2 bayt/hücre parça önbelleği).
//
// Manifest (şema "oscar-private-regions/1", ayrıntı docs/SOZLESME.md (f); ortak sözleşme v1 = polyMesher deposunda
// docs/bolgeli_ag_sozlesmesi.md: "regions" / "contract" / interfaces[].{kind, pmif, writer, n_faces, pmif_poly_sha256} uyarısız):
//   { "schema": "oscar-private-regions/1", "scale": 1.0, "root": "<isteğe bağlı çıktı kökü>",
//     "instances": [ {"name": "a", "path": "<polyMesh dizini>",
//                     "transform": {"type": "identity"} | {"type": "rotation", "axis": [x,y,z], "origin": [x,y,z],
//                                    "angle_deg": a} | {"type": "translation", "vector": [x,y,z]},
//                     "parts": n (isteğe bağlı)} , ... ],
//     "interfaces": [ {"id": "0", "a": {"instance": "a", "patch": "arayuz_0"},
//                                 "b": {"instance": "b", "patch": "arayuz_0"}} , ... ] }
//
// Arayüz sözleşmesi: a ve b yamalarının yüz sayıları eşit; i. yüzler aynı fiziksel yüzdür ve her biri KENDİ hücresinden
// dışarı bakar (yön ters). Nokta eşlemesi: B_i[k] = A_i[(s - k) mod n] (s yüz başına aranır; s = 0 kanonik:
// B = [a0, a(n-1) ... a1]). Koordinatlar dönüşümden sonra karşılaştırılır (göreli tolerans, vars. 1e-6 x yüz boyu);
// özdeş dönüşümde bit aynılık sayımı decomp.json'a yazılır.
//
// GLOBAL NUMARALAMA (birleştirilmiş tek parça ağ; processor dosyaları bu ağın decompose()+writeProcessorMesh çıktısıyla
// BAYT AYNIDIR — aynı hücre->parça atamasıyla):
//   * hücre: örnek ofseti + yerel hücre (örnekler manifest sırasıyla).
//   * nokta: örnekler sırayla, her örneğin KALAN noktaları yerel sırayla; arayüz noktaları birleşim-bul ile eşlenir ve
//     temsilci = en küçük (örnek, yerel nokta) — yani düşük numaralı örnek tarafı. Temsilci olmayan noktalar atılır ve
//     temsilcinin numarası/koordinatı kullanılır.
//   * yüz: önce iç yüzler — örnek i'nin bloğu = (i'nin bölge iç yüzleri) ∪ (global sahibi i'de olan arayüz yüzleri),
//     (global sahip, global komşu) anahtarıyla üst üçgen birleşim; eşit anahtarda bölge iç yüzü önce, arayüz yüzleri
//     (arayüz sırası, yüz sırası) ile. Arayüz yüzünün yönü/noktaları global sahip tarafının yamasındaki gibidir.
//     Sonra sınır yamaları: arayüzde kullanılmayan yamalar AD ile birleşir (ilk görülme sırası: örnek, yama); global yama
//     yüzleri örnek sırasıyla, örnek içinde yerel sırayla. Aynı adlı yamaların tipleri aynı olmalı.
//   * Parçalar: örnek başına N_r (hücre sayısıyla orantılı; en büyük yük/parça en küçük), parça numaraları örnek
//     sırasıyla ardışık. Aynı (artefakt, N_r) bir kez bölümlenir (artefaktın yerel koordinatlarında) ve tüm
//     örneklerde kullanılır.
#pragma once

#include <string>
#include <vector>

#include "parallel/decomposition/partition.hpp"

namespace oscar {

struct RegionTransform {
    enum class Kind { Identity, Rotation, Translation };
    Kind kind = Kind::Identity;
    Vec3 axis{0, 0, 1}, origin{0, 0, 0}, shift{0, 0, 0};
    double angleDeg = 0;
    double R[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
    // p' = origin + R (p - origin) (dönme), p + shift (öteleme), p (özdeş; bitler değişmez)
    Vec3 apply(const Vec3& p) const;
    void finalize();   // R'yi eksen + açıdan kurar (dönme)
    std::string describe() const;
};

struct RegionInstance {
    std::string name;
    std::string pathRaw;   // manifestte yazıldığı gibi
    std::string meshDir;   // çözülmüş polyMesh dizini
    RegionTransform tf;
    int partsOverride = 0;
};

struct RegionInterfaceSpec {
    std::string id;
    int a = -1, b = -1;
    std::string patchA, patchB;
};

struct RegionsManifest {
    std::string file, dir;
    double scale = 1.0;
    std::string root;   // çözülmüş (boşsa yok)
    double matchTol = 1e-6;
    std::vector<RegionInstance> instances;
    std::vector<RegionInterfaceSpec> interfaces;
    std::vector<std::string> warnings;
};

// bolgeler.json okuyucu (src/core/json.hpp). Bozuk manifestte anlaşılır Error.
RegionsManifest readRegionsManifest(const std::string& file);

struct RegionsDecomposeOptions {
    int nParts = 0;
    PartMethod method = PartMethod::RCB;
    int nThreads = 0;
    PartOptions part;
    std::string toolVersion;
    bool verbose = true;
    std::vector<int>* cellPartOut = nullptr;   // test: global hücre -> parça (GLOBAL boyutlu; yalnız test)
};

struct RegionsInstanceReport {
    std::string name;
    long long nCells = 0, nFaces = 0, nInternalFaces = 0, nPoints = 0, nPointsDropped = 0;
    long long cellOffset = 0, pointOffset = 0, faceBlockStart = 0;
    int nParts = 0, partOffset = 0;
};

struct RegionsInterfaceReport {
    std::string id;
    long long nFaces = 0;
    long long nPointPairsNotBitIdentical = 0;
    double maxPointDistRel = 0;
};

struct RegionsDecomposeReport {
    std::string root;
    long long nCells = 0, nFaces = 0, nInternalFaces = 0, nPoints = 0;
    int nParts = 0, nPatches = 0;
    std::vector<RegionsInstanceReport> instances;
    std::vector<RegionsInterfaceReport> interfaces;
    PartStats stats;
    double tCount = 0, tPartition = 0, tTables = 0, tWrite = 0;
};

RegionsDecomposeReport decomposeRegions(const RegionsManifest& man, const std::string& outRoot,
                                        const RegionsDecomposeOptions& opt);

// argv içinde --regions var mı
bool wantsRegions(int argc, char** argv);
// oscar_private [<vaka.json>] --decompose N --regions bolgeler.json [--root D] [--method rcb|graph] [--threads T]
// Kök: --root > vaka dosyasının dizini > manifest "root" > manifest dizini. Çıkış: 0 / 1 (HATA) / 2 (kullanım).
int decomposeRegionsMain(int argc, char** argv, const std::string& version);
const char* decomposeRegionsUsage();

}  // namespace oscar
