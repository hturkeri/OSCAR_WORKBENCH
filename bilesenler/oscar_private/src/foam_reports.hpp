// OSCAR Private — iterasyon başına rapor çıktısı (İP-F2, vaka anahtarı output.reports).
// Her rapor için <kök>/postProcessing/<ad>/0/<dosya>.dat dosyasına her iterasyonda bir satır eklenir:
//   surface -> surfaceFieldValue.dat, volume -> volFieldValue.dat, force -> force.dat
// Dosya BİÇİMİ OpenFOAM işlev nesnesi çıktılarına uyar ('#' başlık satırları, ilk sütun Time = iterasyon, sekme
// ayrımlı sütunlar, vektörler "(x y z)"). Kod özgündür; yalnız dosya biçimi uyumu hedeflenir.
// Kök: output.foam'un vaka kökü (foamCaseRoot) çözülebiliyorsa o; yoksa output.dir.
#pragma once

#include <fstream>
#include <memory>
#include <string>
#include <vector>

#include "case.hpp"
#include "solver.hpp"

namespace oscar {

// Raporların yazılacağı kök (postProcessing'in üst dizini).
std::string reportsRoot(const CaseSpec& cs);

// Rapor yamalarını ağa göre denetler: ağda olmayan yama -> uyarı ve atlanır (cs.reports'tan çıkarılır);
// kuvvet raporunda duvar olmayan yama -> uyarı (katkısı 0, summary.json 'force' ile aynı tanım).
void bindReports(CaseSpec& cs, const Mesh& m, std::vector<std::string>& warnings);

class ReportWriter {
public:
    // Dosyaları yeniden oluşturur (eski içerik silinir) ve başlıkları yazar. G/Ç hatasında Error fırlatır.
    ReportWriter(const Solver& s, const CaseSpec& cs);
    ~ReportWriter();
    ReportWriter(const ReportWriter&) = delete;
    ReportWriter& operator=(const ReportWriter&) = delete;
    // Her rapor dosyasına iterasyon satırı ekler (ve diske boşaltır).
    void write(int iteration);
    const std::string& directory() const { return dir_; }
    size_t count() const { return items_.size(); }

private:
    struct Item;
    const Solver& s_;
    const CaseSpec& cs_;
    std::string dir_;
    std::vector<std::unique_ptr<Item>> items_;
};

}  // namespace oscar
