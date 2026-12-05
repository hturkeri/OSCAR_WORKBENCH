// OSCAR Private — OpenFOAM vaka dizini BİÇİMİNDE alan çıktısı (İP-F1, vaka anahtarı output.foam).
// Workbench'in sonuç görüntüleyicisi / ParaView (OpenFOAM okuyucusu, <vaka>.foam) sonuçları doğrudan okuyabilsin diye çözümün son hali
// <vaka kökü>/<N>/ altına (N = yapılan iterasyon sayısı) OpenFOAM biçimli skaler / vektör alan dosyaları olarak yazılır.
// OpenFOAM yalnız DOSYA BİÇİMİ olarak kullanılır: kod tamamen özgündür, hiçbir dış kütüphaneye bağımlı değildir.
#pragma once

#include <string>
#include <vector>

#include "case.hpp"
#include "solver.hpp"

namespace oscar {

// Vaka kökünü çöz: output.foam.case_dir verilmişse o; yoksa polyMesh ağında mesh.path'ten (…/constant/polyMesh ->
// iki üstü; …/constant -> bir üstü; vaka kökü -> kendisi). Kutu ağında case_dir yoksa "" döner.
std::string foamCaseRoot(const CaseSpec& cs);

// Alanları yazar. Yazılan zaman dizinini döndürür; yazılmadıysa "" (neden 'warnings'e eklenir: vaka kökü
// çözülemedi ya da vaka kökünde 0/ yok). 0/ dizinine hiçbir zaman dokunulmaz. Dosyalar atomik yazılır
// (geçici dosya + yeniden adlandırma). G/Ç hatasında Error fırlatır.
std::string writeFoamFields(const Solver& s, const CaseSpec& cs, std::vector<std::string>& warnings);

}  // namespace oscar
