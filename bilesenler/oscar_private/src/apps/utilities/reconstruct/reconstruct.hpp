// OSCAR Private — İP-8o1: parça başına alan çıktısının tek düğümde birleştirilmesi (`--reconstruct`).
//
// Girdi : <kök>/processor<K>/<N>/<alan>  (writeFoamFieldsParallel çıktısı; ascii ya da ikili) +
//         <kök>/processor<K>/constant/polyMesh/{boundary, cellProcAddressing, faceProcAddressing, boundaryProcAddressing}
//         + kökte GLOBAL constant/polyMesh/boundary (yalnız yama adı/tipi/yüz aralığı; global ağın kendisi okunmaz).
// Çıktı : <kök>/<N>/<alan>  — masaüstü tek parça çıktıyla (writeFoamFields) AYNI biçim, AYNI bayt düzeni (aynı yazıcı):
//         seri koşunun çıktısıyla bayt aynıdır (ikili; ascii'de %.15g gidiş-dönüş kayıpsızdır, o da bayt aynı).
// Bellek : yalnız tek bir alanın global dizisi (hücre + sınır) + parça başına kompakt dağıtım planı (hücre -> global hücre,
//         32 bit) ve sıradaki parçanın tek alan dosyası; dosya akışlı yazılır (tüm dosya bellekte biriktirilmez).
// Kural  : processor yamaları (işlemci arayüzü) global ağda iç yüzdür, yazılmaz; boundaryProcAddressing = -1 yamalar atlanır.
//         Sınır yüz değeri faceProcAddressing (işaretli, 1 tabanlı) ile global sınır yüzüne yerleştirilir.
//         Her global hücre ve sınır yüzü TAM BİR kez yazılmış olmalı (aksi halde Error).
#pragma once

#include <map>
#include <string>
#include <vector>

#include "io/case/case.hpp"

namespace oscar {

// Tek alan dosyası (vol skaler ya da vol vektör alanı sınıfı); ncomp == 0: başka sınıf (içerik okunmadı). Test ve araçlar için.
struct FoamFieldFile {
    struct PatchVal {
        std::string type;
        bool has = false, uniform = false;   // has: value girdisi var
        double uni[3] = {0, 0, 0};
        std::vector<double> v;               // nonuniform: yüz sayısı * ncomp
    };
    bool binary = false;
    std::string cls, dims;
    int ncomp = 0;
    bool intUniform = false;
    double intUni[3] = {0, 0, 0};
    std::vector<double> internal;            // nonuniform: hücre sayısı * ncomp
    std::map<std::string, PatchVal> patches;
};
// ascii ya da ikili (arch LSB, scalar=64) alan dosyasını okur. Sorunda Error.
FoamFieldFile readFoamFieldFile(const std::string& file);

struct ReconstructOptions {
    std::string caseRoot;               // processor<K> dizinlerinin ve global constant/polyMesh'in bulunduğu kök
    std::string time;                   // "" = processor0'daki en büyük (0 hariç) sayısal zaman dizini
    int nProcs = -1;                    // < 0: processor0, processor1, ... sayılır
    std::vector<std::string> fields;    // boş: processor0/<time>/ altındaki tüm vol*Field dosyaları
    bool verbose = false;               // stdout bilgi satırları
};

struct ReconstructResult {
    std::string timeName, outDir;
    int nProcs = 0;
    long long nCells = 0, nBoundaryFaces = 0;
    std::vector<std::string> fields;    // birleştirilen alanlar (yazım sırası)
};

// Sorun: Error (Türkçe, ne/nerede). warnings: atlanan dosyalar vb.
ReconstructResult reconstructFields(const ReconstructOptions& opt, std::vector<std::string>& warnings);

// argv içinde --reconstruct var mı
bool wantsReconstruct(int argc, char** argv);
const char* reconstructUsage();
// oscar_private <vaka.json | vaka kökü dizini> --reconstruct [--time N] [--fields U,p,...]
// Vaka dosyası verilirse kök processorCaseRoot(cs) (output.foam.case_dir / mesh.path / kutu ağında vaka dizini) olur.
// Çıkış kodu: 0 başarı, 1 hata (HATA: ...), 2 kullanım hatası.
int reconstructMain(int argc, char** argv, const std::string& version);

}  // namespace oscar
