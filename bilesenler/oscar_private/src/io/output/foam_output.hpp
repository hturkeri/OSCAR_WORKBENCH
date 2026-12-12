// OSCAR Private — OpenFOAM vaka dizini BİÇİMİNDE alan çıktısı (İP-F1, vaka anahtarı output.foam).
// Workbench'in sonuç görüntüleyicisi / ParaView (OpenFOAM okuyucusu, <vaka>.foam) sonuçları doğrudan okuyabilsin diye çözümün son hali
// <vaka kökü>/<N>/ altına (N = yapılan iterasyon sayısı) OpenFOAM biçimli skaler / vektör alan dosyaları olarak yazılır.
// OpenFOAM yalnız DOSYA BİÇİMİ olarak kullanılır: kod tamamen özgündür, hiçbir dış kütüphaneye bağımlı değildir.
//
// İP-8o1 (küme kipi): ParContext'li (P > 1) bir Solver için writeFoamFields TOPLU çalışır: her rank kendi alanlarını
// <vaka kökü>/processor<K>/<N>/ altına yazar (aynı alan dosyaları, aynı biçim; işlemci yamaları `type processor; value
// nonuniform ...` = YÜZ değeri). Birleştirme: src/reconstruct.* (--reconstruct).
#pragma once

#include <string>
#include <vector>

#include "io/case/case.hpp"
#include "solvers/simple/solver.hpp"

namespace oscar {

// Vaka kökünü çöz: output.foam.case_dir verilmişse o; yoksa polyMesh ağında mesh.path'ten (…/constant/polyMesh ->
// iki üstü; …/constant -> bir üstü; vaka kökü -> kendisi). Kutu ağında case_dir yoksa "" döner.
std::string foamCaseRoot(const CaseSpec& cs);

// İP-8o1: processor<K> dizinlerinin ve --reconstruct çıktısının kökü: foamCaseRoot(cs); çözülemezse (kutu ağı, case_dir yok)
// vaka dosyasının dizini (--decompose'un kutu ağı kuralıyla aynı).
std::string processorCaseRoot(const CaseSpec& cs);

// Alanları yazar. Yazılan zaman dizinini döndürür; yazılmadıysa "" (neden 'warnings'e eklenir: vaka kökü
// çözülemedi ya da vaka kökünde 0/ yok). 0/ dizinine hiçbir zaman dokunulmaz. Dosyalar atomik yazılır
// (geçici dosya + yeniden adlandırma). G/Ç hatasında Error fırlatır.
// ParContext'li ve nRanks > 1 ise TOPLU (tüm rank'lar çağırır): processor<K>/<N>/ yazılır (writeFoamFieldsParallel).
std::string writeFoamFields(const Solver& s, const CaseSpec& cs, std::vector<std::string>& warnings);

// İP-8o1: parça başına yazım. TOPLU. Dönüş: bu rank'ın zaman dizini (yazılmadıysa ""; neden warnings'e). Bir rank'ta G/Ç hatası
// olursa TÜM rank'larda Error fırlar (kilitlenme yok). output.foam.keep > 0 ise eski (çözücünün yazdığı) zaman dizinleri budanır.
std::string writeFoamFieldsParallel(const Solver& s, const CaseSpec& cs, std::vector<std::string>& warnings);

// ---- paylaşılan düşük düzey parçalar (reconstruct.cpp de kullanır)
// çözücü yazdığı zaman dizinlerini bu dosyayla işaretler (yalnız output.foam.keep > 0): içinde yazılan dosya adları, satır satır
inline const char* foamWrittenMarker() { return "oscar_written.lst"; }
// polyMesh kısıt yamaları (alan dosyasında değersiz): empty | symmetry | symmetryPlane | wedge; diğerleri nullptr
const char* foamConstraintType(const std::string& patchType);

struct FoamPatchOut {
    std::string name;
    const char* constraint = nullptr;   // != nullptr: değersiz kısıt yaması
    bool processor = false;             // true: type processor + value
    const double* vals = nullptr;       // n * ncomp sayı (kısıt yamasında kullanılmaz)
    size_t n = 0;
};
// Tek alan dosyasını <timeDir>/<fieldName> olarak atomik (geçici dosya + yeniden adlandırma), AKIŞLI (tamponlu) yazar.
// Bayt düzeni foam_output.cpp başındaki sözleşmedir; seri çıktı ile --reconstruct çıktısı AYNI işlevden geçer.
void writeFoamFieldFile(const std::string& timeDir, const std::string& timeName, const char* fieldName, const char* dims,
                        int ncomp, const double* internal, size_t nCells, const std::vector<FoamPatchOut>& patches,
                        bool binary);

// timeParent altındaki işaretli (oscar_written.lst) zaman dizinlerinden en yeni 'keep' tanesi kalır; diğerlerinin YALNIZ
// işaret dosyasında listelenen dosyaları ve işaret dosyası silinir, dizin boşaldıysa kaldırılır. keep <= 0: hiçbir şey yapmaz.
// İşaretsiz dizinlere (0/, kullanıcı/OpenFOAM dizinleri) dokunulmaz. Silinen zaman adları döner.
std::vector<std::string> pruneFoamTimes(const std::string& timeParent, int keep);

}  // namespace oscar
