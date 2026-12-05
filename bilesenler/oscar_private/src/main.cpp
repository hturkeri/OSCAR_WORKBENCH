// OSCAR Private — komut satırı girişi.
//   oscar_private <vaka.json>                 çöz
//   oscar_private <vaka.json> --check         vaka + ağ + sınır koşulu eşlemesini doğrula (çözmez)
//   oscar_private <vaka.json> --check-mesh    yalnız ağı oku ve kalite raporu ver
//   oscar_private <vaka.json> --write-mesh D  (kutu ağı vb.) ağı D dizinine polyMesh olarak yaz
//   oscar_private --version                   (argv'nin herhangi bir yerinde geçerli)
// Çıkış kodları: 0 başarı, 1 hata (HATA: ... basılır; çözme kipinde summary.json status=error yazılır), 2 kullanım hatası.
#include <chrono>
#include <cstdio>
#include <fstream>
#include <memory>
#include <new>
#include <string>

#include "case.hpp"
#include "cluster.hpp"
#include "foam_output.hpp"
#include "foam_reports.hpp"
#include "launcher.hpp"
#include "mesh.hpp"
#include "output.hpp"
#include "solver.hpp"

#ifdef _WIN32
#include <windows.h>
#endif

#ifndef OSCAR_PRIVATE_VERSION
#define OSCAR_PRIVATE_VERSION "0.1.0"
#endif

using namespace oscar;

namespace {

bool fileExists(const std::string& p) {
    std::ifstream f(p);
    return bool(f);
}

void printUsage() {
    std::printf("Kullanım: oscar_private <vaka.json> [--check] [--check-mesh] [--write-mesh <dizin>]\n");
    std::printf("          oscar_private --version\n");
    std::printf("          oscar_private <vaka.json> --comm tcp [--secret-file F] [--port P] [--scheduler auto|slurm|pbs|env] [--comm-check]\n");
    std::printf("          oscar_private --make-secret <dosya>   (küme kipi için paylaşılan sır dosyası üretir)\n");
    std::printf("  --check        vaka, ağ ve sınır koşulu eşlemesini doğrular; çözmez\n");
    std::printf("  --check-mesh   yalnız ağı okur ve kalite raporu verir\n");
    std::printf("  --write-mesh D ağı D dizinine OpenFOAM polyMesh olarak yazar\n");
    std::printf("  --version      sürümü yazar\n");
    std::printf("  --comm tcp     HPC kümesinde (Slurm: srun ile) TCP iletişimi kur; çözücü seri: rank 0 çözer (hpc/OKUBENI.md)\n");
}

int usageError(const std::string& msg) {
    std::printf("HATA: %s\n", msg.c_str());
    printUsage();
    std::fflush(stdout);
    return 2;
}

void printQuality(const Mesh& m) {
    MeshQuality q = m.quality();
    std::printf("%s\n", m.info().c_str());
    std::printf("  Sınır kutusu: (%g %g %g) - (%g %g %g)\n", q.bbMin.x, q.bbMin.y, q.bbMin.z, q.bbMax.x, q.bbMax.y,
                q.bbMax.z);
    std::printf("  Toplam hacim: %.6g  min/max hücre hacmi: %.4g / %.4g\n", q.totalVolume, q.minVolume, q.maxVolume);
    std::printf("  Non-ortogonallik: en büyük %.2f°, ortalama %.2f°  (>70°: %lld yüz)\n", q.maxNonOrthDeg,
                q.avgNonOrthDeg, (long long)q.nHighNonOrth);
    std::printf("  En büyük çarpıklık: %.3f\n", q.maxSkewness);
    if (q.nNegativeVolume) std::printf("  UYARI: %lld hücrenin hacmi sıfır/negatif!\n", (long long)q.nNegativeVolume);
    for (auto& p : m.patches)
        std::printf("  yama %-24s tip %-10s yüz %lld\n", p.name.c_str(), p.type.c_str(), (long long)p.size);
}

// hata durumunda çıktı dizinine summary.json (status=error) yazmayı dener; başarısızlığı yutar
void tryWriteErrorSummary(const std::string& dir, const std::string& msg) {
    if (dir.empty()) return;
    try {
        ensureDir(dir);
        writeErrorSummary(dir + "/summary.json", msg);
    } catch (...) {
    }
}

}  // namespace

static int serialMain(int argc, char** argv) {
#ifdef _WIN32
    SetConsoleOutputCP(65001);
#endif
    std::setvbuf(stdout, nullptr, _IOLBF, 1 << 14);

    // --version argv'nin herhangi bir yerinde
    for (int i = 1; i < argc; ++i)
        if (std::string(argv[i]) == "--version") {
            std::printf("OSCAR Private %s\n", OSCAR_PRIVATE_VERSION);
            return 0;
        }

    std::string caseFile, writeMeshDir;
    bool checkMeshOnly = false, checkCase = false;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--help" || a == "-h") {
            printUsage();
            return 0;
        } else if (a == "--check-mesh") {
            checkMeshOnly = true;
        } else if (a == "--check") {
            checkCase = true;
        } else if (a == "--write-mesh") {
            if (i + 1 >= argc || std::string(argv[i + 1]).rfind("--", 0) == 0)
                return usageError("--write-mesh bir dizin yolu ister (örn. --write-mesh polyMesh_cikti)");
            writeMeshDir = argv[++i];
        } else if (a.size() > 1 && a[0] == '-') {
            return usageError("bilinmeyen bayrak '" + a + "'");
        } else if (!caseFile.empty()) {
            return usageError("birden fazla vaka dosyası verildi ('" + caseFile + "' ve '" + a + "')");
        } else {
            caseFile = a;
        }
    }
    if (caseFile.empty()) return usageError("vaka dosyası (.json) verilmedi");

    const bool solveMode = !checkMeshOnly && !checkCase;
    std::string outDir;   // çıktı dizini (biliniyorsa)
    auto t0 = std::chrono::steady_clock::now();
    try {
        std::printf("=============================================================\n");
        std::printf(" OSCAR Private %s — özgün sonlu hacim CFD çözücüsü (TEI MTAG)\n", OSCAR_PRIVATE_VERSION);
        std::printf("=============================================================\n");
        CaseSpec cs = CaseSpec::load(caseFile);
        outDir = cs.outputDir;
        std::printf("Vaka: %s\n", caseFile.c_str());
        std::vector<std::string> warnings = cs.loadWarnings;
        for (auto& w : warnings) std::printf("UYARI: %s\n", w.c_str());
        Mesh mesh = cs.loadMesh();
        printQuality(mesh);
        if (!writeMeshDir.empty()) {
            ensureDir(writeMeshDir);
            writePolyMesh(mesh, writeMeshDir);
            std::printf("polyMesh yazıldı: %s\n", writeMeshDir.c_str());
        }
        if (checkMeshOnly) return mesh.quality().nNegativeVolume ? 1 : 0;

        std::vector<std::string> bindWarnings;
        cs.bind(mesh, bindWarnings);
        if (!cs.reports.empty()) bindReports(cs, mesh, bindWarnings);   // İP-F2: rapor yamaları ağa göre
        for (auto& w : bindWarnings) {
            std::printf("UYARI: %s\n", w.c_str());
            warnings.push_back(w);
        }
        std::printf("Fizik: akış %s, enerji %s | rho %g, mu %g, cp %g, k %g\n",
                    cs.flow ? (cs.turb.on() ? "açık (k-ω SST)" : "açık (laminer)") : "kapalı",
                    cs.energy ? "açık" : "kapalı", cs.fluid.rho, cs.fluid.mu, cs.fluid.cp, cs.fluid.k);
        std::printf("Sayısal: taşınım %s, gevşetme U %.2f p %.2f T %.2f, non-ortogonal düzeltici %d, basınç %s\n",
                    cs.num.convection.c_str(), cs.num.relaxU, cs.num.relaxP, cs.num.relaxT, cs.num.nonOrthCorrectors,
                    cs.num.pressureSolver.c_str());
        for (size_t i = 0; i < cs.boundaries.size(); ++i) {
            const auto& b = cs.boundaries[i];
            std::printf("  sınır %-24s %-16s", b.name.c_str(), flowBcName(b.flow));
            if (b.flow == FlowBc::Wall && cs.energy) std::printf(" ısıl %s", thermalBcName(b.thermal));
            std::printf("\n");
        }
        if (!cs.flow && !cs.energy) throw Error("physics: akış ve enerji kapalı — çözülecek denklem yok");
        if (!cs.flow && cs.energy) std::printf("Yalnız ısı iletimi çözülüyor (katı / durgun ortam)\n");

        if (checkCase) {
            if (mesh.quality().nNegativeVolume)
                throw Error("ağda sıfır/negatif hacimli hücre var; vaka çözülemez");
            std::printf("KONTROL TAMAM: vaka, ağ ve sınır koşulu eşlemesi geçerli (%lld hücre, %zu yama, %zu uyarı). Çözülmedi.\n",
                        (long long)mesh.nCells, mesh.patches.size(), warnings.size());
            std::fflush(stdout);
            return 0;
        }

        Solver solver(mesh, cs);
        std::unique_ptr<ReportWriter> reportWriter;   // İP-F2: output.reports (yoksa hiçbir şey yazılmaz)
        if (!cs.reports.empty()) {
            reportWriter = std::make_unique<ReportWriter>(solver, cs);
            ReportWriter* rw = reportWriter.get();
            solver.onIteration = [rw](int it) { rw->write(it); };
            std::printf("Raporlar (%zu, her iterasyon): %s\n", rw->count(), rw->directory().c_str());
        }
        const std::string stop1 = cs.caseDir + "/oscar_private.stop";
        const std::string stop2 = cs.outputDir + "/oscar_private.stop";
        int status = solver.run([&] { return fileExists(stop1) || fileExists(stop2); });
        // flow=false: ilk iterasyonda yakınsarsa çözücü satırı basmaz; burada tamamla
        if (status == 0 && !cs.flow && solver.iterationsDone() == 1)
            std::printf("YAKINSADI: %d iterasyonda tüm kalıntılar ölçütün altında\n", solver.iterationsDone());
        double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();

        ensureDir(cs.outputDir);
        if (cs.writeVtu) {
            writeVtu(solver, cs, cs.outputDir + "/result.vtu");
            writeBoundaryVtp(solver, cs, cs.outputDir + "/boundary.vtp");
        }
        writeHistory(solver, cs.outputDir + "/residuals.csv");
        if (cs.foam.enabled) {   // İP-F1: OpenFOAM biçiminde alanlar (<vaka kökü>/<N>/); anahtar yoksa atlanır
            std::vector<std::string> fw;
            const std::string td = writeFoamFields(solver, cs, fw);
            for (auto& w : fw) {
                std::printf("UYARI: %s\n", w.c_str());
                warnings.push_back(w);
            }
            if (!td.empty()) std::printf("OpenFOAM biçiminde alanlar: %s\n", td.c_str());
        }
        writeSummary(solver, cs, cs.outputDir + "/summary.json", status, secs, warnings);

        // kısa rapor
        for (auto& r : solver.reports()) {
            if (r.nFaces == 0 || r.type == "empty") continue;
            std::printf("Rapor %-24s A=%.5g", r.name.c_str(), r.area);
            if (cs.flow) std::printf("  mdot=%.6g kg/s  p=%.6g Pa", r.massFlow, r.pAvg);
            if (cs.energy) std::printf("  T=%.6g K  Q=%.6g W", r.TAvgMass, r.heatRate);
            std::printf("\n");
        }
        std::printf("Sonuçlar: %s\n", cs.outputDir.c_str());
        std::printf("Bitti: %d iterasyon, %.2f s, durum %s\n", solver.iterationsDone(), secs,
                    status == 0 ? "YAKINSADI" : (status == 2 ? "DURDURULDU" : "ITERASYON SINIRI"));
        std::fflush(stdout);
        return 0;
    } catch (const std::bad_alloc&) {
        const std::string msg = "bellek yetersiz (ağ ya da vaka bu makine için çok büyük)";
        std::printf("HATA: %s\n", msg.c_str());
        std::fflush(stdout);
        if (solveMode) tryWriteErrorSummary(outDir.empty() ? CaseSpec::peekOutputDir(caseFile) : outDir, msg);
        return 1;
    } catch (const std::exception& e) {
        const std::string msg = e.what();
        std::printf("HATA: %s\n", msg.c_str());
        std::fflush(stdout);
        if (solveMode) tryWriteErrorSummary(outDir.empty() ? CaseSpec::peekOutputDir(caseFile) : outDir, msg);
        return 1;
    } catch (...) {
        const std::string msg = "beklenmeyen iç hata";
        std::printf("HATA: %s\n", msg.c_str());
        std::fflush(stdout);
        if (solveMode) tryWriteErrorSummary(outDir.empty() ? CaseSpec::peekOutputDir(caseFile) : outDir, msg);
        return 1;
    }
}

// İP-8c2: giriş. '--comm' yoksa önceki (seri) davranış BİREBİR korunur.
int main(int argc, char** argv) {
    bool wantComm = false;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--make-secret") {
            if (i + 1 >= argc) return usageError("--make-secret bir dosya yolu ister");
            std::string err;
            if (!writeSecretFile(argv[i + 1], err)) {
                std::fprintf(stderr, "HATA: %s\n", err.c_str());
                return 1;
            }
            std::printf("Sır dosyası yazıldı: %s (içeriğini paylaşmayın; yalnız küme düğümlerinden okunabilir olsun)\n", argv[i + 1]);
            return 0;
        }
        if (a == "--comm") wantComm = true;
    }
    if (!wantComm) return serialMain(argc, argv);
    TcpCli cli;
    std::string err;
    if (!parseTcpCli(argc, argv, cli, err)) {
        std::fprintf(stderr, "HATA: %s\n%s", err.c_str(), tcpUsage().c_str());
        return 2;
    }
    return runClusterMain(cli, argv[0], serialMain);
}
