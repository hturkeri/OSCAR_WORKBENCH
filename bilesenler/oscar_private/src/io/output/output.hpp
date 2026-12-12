// OSCAR Private — sonuç yazıcıları: VTK XML (polihedral .vtu, sınır .vtp), özet JSON, kalıntı geçmişi CSV.
#pragma once

#include <string>
#include <vector>

#include "io/case/case.hpp"
#include "solvers/simple/solver.hpp"

namespace oscar {

void ensureDir(const std::string& dir);
void writeVtu(const Solver& s, const CaseSpec& cs, const std::string& file);
void writeBoundaryVtp(const Solver& s, const CaseSpec& cs, const std::string& file);
// İP-8o1: küme kipi VTK çıktısı. TOPLU (tüm rank'lar çağırır). ParContext'li P > 1 ise her rank dir/result_<K>.vtu (+ boundary_<K>.vtp:
// işlemci yüzleri hariç fiziksel sınır) yazar, rank 0 dir/result.pvtu (+ boundary.pvtp) üst dosyalarını yazar (hücresi/yüzü olmayan
// parçalar listelenmez). Seri ya da P = 1: dir/result.vtu (+ boundary.vtp). Küme vakasında VTU varsayılanı KAPALIDIR: sürücü
// yalnız cs.vtuExplicit && cs.writeVtu ise çağırır. Nokta verisi parça içi ağırlıklanır (arayüz noktalarında parçalar arası
// süreksizlik olabilir; hücre verisi etkilenmez).
void writeVtuParallel(const Solver& s, const CaseSpec& cs, const std::string& dir, bool boundary = true);
void writeSummary(const Solver& s, const CaseSpec& cs, const std::string& file, int status, double seconds,
                  const std::vector<std::string>& warnings);
// İP-8b7: summary.json'un ağ/yama/global bölümleri için GLOBAL değerler. Seri writeSummary bunları yerel ağdan ve
// Solver::reports()'tan doldurur (bayt aynı çıktı); paralel sürücü toplu olarak (globalReports, ağ istatistiği indirgemeleri)
// doldurup yalnız rank 0'da aşağıdaki aşırı yüklemeyi çağırır. volumeFile/boundaryFile boşsa 'files'a yazılmaz.
struct SummaryGlobals {
    double cells = 0, faces = 0, points = 0;
    scalar volume = 0, maxNonOrthDeg = 0, maxSkewness = 0, minVolume = 0;
    scalar heatSourceTotal = 0;          // Σ heat_source·V (yalnız energy açıkken kullanılır)
    std::vector<PatchReport> reports;    // özgün yama sırasıyla, GLOBAL (seride Solver::reports())
    std::string volumeFile, boundaryFile;
};
void writeSummary(const Solver& s, const CaseSpec& cs, const std::string& file, int status, double seconds,
                  const std::vector<std::string>& warnings, const SummaryGlobals& g);
void writeHistory(const Solver& s, const std::string& file);
// hata durumunda: {"schema":"oscar-private-result/1","status":"error","message":...}
void writeErrorSummary(const std::string& file, const std::string& message);

}  // namespace oscar
