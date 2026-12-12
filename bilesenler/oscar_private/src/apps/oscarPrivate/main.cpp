// OSCAR Private — komut satırı girişi.
//   oscar_private <vaka.json>                 çöz
//   oscar_private <vaka.json> --check         vaka + ağ + sınır koşulu eşlemesini doğrula (çözmez)
//   oscar_private <vaka.json> --check-mesh    yalnız ağı oku ve kalite raporu ver
//   oscar_private <vaka.json> --write-mesh D  (kutu ağı vb.) ağı D dizinine polyMesh olarak yaz
//   oscar_private --version                   (argv'nin herhangi bir yerinde geçerli)
//   oscar_private <vaka.json> --decompose N [--method rcb|graph] [--threads T]   ön ayrıştırma (İP-8d2; decomp_tool.hpp)
//   oscar_private [<vaka.json>] --decompose N --regions bolgeler.json [...]       bölgeli ön ayrıştırma (OP-B1)
//   oscar_private <vaka.json | kök> --reconstruct [--time N] [--fields U,p]      parça başına çıktıyı birleştir (İP-8o1)
//   oscar_private <vaka.json> --np N                  masaüstü paralel: tek süreçte N rank (ThreadWorld), tek parça çıktı
//   oscar_private <vaka.json> --comm tcp|mpi [...]    küme: her rank processor<rank>/ okur (önce --decompose), dağıtık çözüm
//   oscar_private <vaka.json> [--np N | --comm ...] --restart <kayıt.odat.h5>   HDF5 kaydından sürdür (her rank sayısıyla)
// İP-8b7 kip tasarımı (ayrıntı: docs/SOZLESME.md (c) "Sürücü kipleri"):
//   * seri   : '--np' / '--comm' yoksa davranış İP-8b7 öncesiyle bayt aynı (serialMain).
//   * --np N : vaka + GLOBAL ağ bu süreçte okunur (masaüstünde kabul), --decompose aracıyla AYNI atama (RCB, varsayılan
//              seçenekler, yaklaşık hücre merkezleri) bellek içinde hesaplanır; ThreadWorld(N) içinde her rank
//              ParContext::fromDecompose + Solver(par) + ReportWriter (toplu) koşar. Özet/rapor/kalıntı değerleri dağıtık
//              (globalReports + toplu ağ istatistiği) -> küme kipiyle BİT AYNI. Alanlar paylaşımlı bellekte global sıraya
//              toplanır; rank 0 (ana iş parçacığı) Solver(GatheredTag) ile seri yazıcılarla TEK PARÇA çıktı yazar
//              (result.vtu/boundary.vtp, <kök>/<N>/; --reconstruct çıktısıyla bayt aynı). processor dizinleri kullanılmaz.
//   * küme   : her rank yalnız <kök>/processor<rank>/ okur (global ağ YOK); decomp.json nParts == rank sayısı olmalı,
//              yoksa açık HATA. Alanlar processor<K>/<N>/ (writeFoamFields, toplu), VTU yalnız output.vtu açıkça true ise
//              (result.pvtu). summary.json, residuals.csv, stdout yalnız rank 0; postProcessing ReportWriter (toplu).
// Çıkış kodları: 0 başarı, 1 hata (HATA: ... basılır; çözme kipinde summary.json status=error yazılır), 2 kullanım hatası.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <memory>
#include <new>
#include <string>
#include <vector>

#include "io/case/case.hpp"
#include "parallel/communication/cluster.hpp"
#include "parallel/communication/comm.hpp"
#include "core/ThreadPool.hpp"
#include "parallel/decomposition/decomp.hpp"
#include "parallel/decomposition/decomp_regions.hpp"
#include "apps/utilities/decompose/decomp_tool.hpp"
#include "io/output/foam_output.hpp"
#include "io/output/foam_reports.hpp"
#include "io/output/OscarH5.hpp"
#include "core/json.hpp"
#include "parallel/communication/launcher.hpp"
#include "mesh/mesh.hpp"
#include "io/output/output.hpp"
#include "parallel/context/parctx.hpp"
#include "parallel/decomposition/partition.hpp"
#include "apps/utilities/reconstruct/reconstruct.hpp"
#include "solvers/simple/solver.hpp"

#ifdef _WIN32
#include <windows.h>
#endif

#ifndef OSCAR_PRIVATE_VERSION
#define OSCAR_PRIVATE_VERSION "0.1.0"
#endif
#ifndef OSCAR_GIT_COMMIT
#define OSCAR_GIT_COMMIT "unknown"   // derle.sh: -DOSCAR_GIT_COMMIT="<git kısa özeti>"
#endif

using namespace oscar;

namespace {

bool fileExists(const std::string& p) {
    std::ifstream f(p);
    return bool(f);
}

void printUsage() {
    std::printf("Kullanım: oscar_private <vaka.json> [--threads T] [--check] [--check-mesh] [--write-mesh <dizin>]\n");
    std::printf("          oscar_private --version\n");
    std::printf("          oscar_private <vaka.json> --np N   (masaüstü paralel: tek süreçte N rank)\n");
    std::printf("          oscar_private <vaka.json> --comm tcp [--secret-file F] [--port P] [--scheduler auto|slurm|pbs|env] [--comm-check]\n");
    std::printf("          oscar_private <vaka.json> --comm mpi [--reduce tree|mpi] [--comm-check]   (yalnız MPI derlemesi: derle_mpi.sh; srun/mpirun ile)\n");
    std::printf("          oscar_private --make-secret <dosya>   (küme kipi için paylaşılan sır dosyası üretir)\n");
    std::printf("          oscar_private <vaka.json> [--np N | --comm ...] --restart <kayıt.odat.h5>\n");
    std::printf("  --check        vaka, ağ ve sınır koşulu eşlemesini doğrular; çözmez\n");
    std::printf("  --check-mesh   yalnız ağı okur ve kalite raporu verir\n");
    std::printf("  --write-mesh D ağı D dizinine OpenFOAM polyMesh olarak yazar\n");
    std::printf("  --version      sürümü yazar\n");
    std::printf("  --restart F    HDF5 veri dosyasından (.odat.h5; output.hdf5 ile yazılır) sürdürür; yazıldığı rank sayısından\n");
    std::printf("                 bağımsız (seri, --np, --comm). control.iterations EK iterasyon sayısıdır. Vakadaki restart.file'a üstündür.\n");
    std::printf("  --threads T    (seri kip) paylaşımlı bellekte T iş parçacığı (varsayılan 1; 0 = donanım sayısı). Sonuç T'den\n");
    std::printf("                 bağımsızdır (bit düzeyinde aynı); yalnız süre değişir\n");
    std::printf("  --np N         masaüstü paralel çözüm: global ağ bu süreçte okunur, --decompose ile aynı atama (RCB) bellek\n");
    std::printf("                 içinde yapılır, N rank iş parçacığı olarak çözer; çıktılar seri kiple aynı yerde TEK PARÇA\n");
    std::printf("                 (processor dizinleri kullanılmaz). 1 <= N <= hücre sayısı; --np 1 = seri yol.\n");
    std::printf("  --comm tcp|mpi HPC kümesi: dağıtık çözüm; her rank yalnız <vaka kökü>/processor<rank>/ okur (önce --decompose N,\n");
    std::printf("                 N = rank sayısı). Alanlar processor<K>/<iterasyon>/ altına; birleştirmek için --reconstruct.\n");
    std::printf("                 Slurm: srun ... --comm tcp (sır dosyası) | srun --mpi=pmix ... --comm mpi; ayrıntı hpc/OKUBENI.md\n");
    std::printf("  --reduce M     (yalnız --comm mpi) toplu işlemler: tree (varsayılan, binomial ağaç, bit-aynı) | mpi (yerel MPI,\n");
    std::printf("                 bit-aynılık garantisi yok)\n");
    std::printf("%s", decomposeUsage());
    std::printf("%s", decomposeRegionsUsage());
    std::printf("%s", reconstructUsage());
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

    std::string caseFile, writeMeshDir, restartCli;
    bool checkMeshOnly = false, checkCase = false;
    int nThreads = 1;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--threads") {
            if (i + 1 >= argc) return usageError("--threads bir sayı ister (örn. --threads 4; 0 = donanım)");
            const std::string v = argv[++i];
            char* e = nullptr;
            const long n = std::strtol(v.c_str(), &e, 10);
            if (v.empty() || !e || *e || n < 0 || n > 1024) return usageError("--threads değeri '" + v + "' geçersiz (0..1024 tamsayı)");
            nThreads = ThreadPool::resolve(int(n));
            continue;
        }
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
        } else if (a == "--restart") {
            if (i + 1 >= argc || std::string(argv[i + 1]).rfind("--", 0) == 0)
                return usageError("--restart bir kayıt dosyası ister (örn. --restart results/oscar.odat.h5)");
            restartCli = argv[++i];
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
        if (!restartCli.empty()) cs.restartFile = restartCli;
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
        std::printf("Sayısal: taşınım %s, gevşetme U %.2f p %.2f T %.2f, non-ortogonal düzeltici %s, basınç %s\n",
                    cs.num.convection.c_str(), cs.num.relaxU, cs.num.relaxP, cs.num.relaxT,
                    cs.num.nonOrthCorrectors < 0 ? "otomatik" : std::to_string(cs.num.nonOrthCorrectors).c_str(),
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
        std::unique_ptr<ThreadPool> pool;   // İP-8t: çözüm ve çıktı boyunca yaşar (çözücü yıkıcısı havuzu kullanmaz)
        if (nThreads > 1) {
            pool = std::make_unique<ThreadPool>(nThreads);
            solver.setThreadPool(pool.get());
            std::printf("İş parçacığı: %d (paylaşımlı bellek; sonuç iş parçacığı sayısından bağımsız)\n", nThreads);
        }
        std::unique_ptr<ReportWriter> reportWriter;   // İP-F2: output.reports (yoksa hiçbir şey yazılmaz)
        if (!cs.reports.empty()) {
            reportWriter = std::make_unique<ReportWriter>(solver, cs);
            ReportWriter* rw = reportWriter.get();
            solver.onIteration = [rw](int it) { rw->write(it); };
            std::printf("Raporlar (%zu, her iterasyon): %s\n", rw->count(), rw->directory().c_str());
        }
        H5Session h5s(solver, cs, nullptr);   // HDF5 kayıt / restart (output.hdf5, restart.file; yoksa etkisiz)
        h5s.restart();
        h5s.begin();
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
        h5s.finish();
        writeSummary(solver, cs, cs.outputDir + "/summary.json", status, secs, warnings);

        // kısa rapor (İP-8b7: globalReports; seride reports() ile aynı)
        for (auto& r : solver.globalReports()) {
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

// ================================================================================================= İP-8b7: paralel sürücü
namespace {

// Tüm rank'ların AYNI anda (toplu karar sonrası) fırlattığı hata: küme kipinde iptal yayılımı gerekmez, temiz çıkış 1.
class AgreedError : public Error {
public:
    using Error::Error;
};

enum class ParMode { Np, Tcp, Mpi };

const char* parModeName(ParMode m) { return m == ParMode::Np ? "masaüstü --np (ThreadWorld)" : (m == ParMode::Tcp ? "küme tcp" : "küme mpi"); }

// --np: rank'ların paylaşımlı belleğe yazdığı birleştirilmiş durum + rank 0'ın dağıtık sonuçları (ayrık indisler: yarış yok)
struct NpShared {
    const Mesh* global = nullptr;
    std::vector<int> part;
    SolverState st;                   // global sırada alanlar (rank'lar kendi dilimlerini yazar)
    // rank 0 doldurur
    int status = 1;
    double secs = 0;
    std::vector<std::string> warnings;
    SummaryGlobals sg;
    bool done = false;
};

// Toplu ağ istatistiği (global ağ olmadan). İşlemci yüzleri yalnız GLOBAL sahip tarafında (sign > 0) sayılır; yüz başına
// büyüklükler Mesh::quality ile aynı ifadelerle (aynı bitlerle) hesaplanır -> maks/min değerleri seriyle BİT AYNI, toplamlar
// (hacim, ortalama açı) toplama sırası farkıyla tolerans düzeyinde.
struct GlobalMeshStats {
    long long cells = 0, faces = 0, internalFaces = 0, points = 0;
    MeshQuality q;
    std::vector<Patch> patches;       // özgün yamalar, GLOBAL yüz sayısıyla (start anlamsız)
};

GlobalMeshStats globalMeshStats(const ParContext& X) {
    const Mesh& m = X.mesh();
    const label nI = m.nInternalFaces(), nPhys = X.nPhysFaces();
    MeshQuality q;
    q.minVolume = GREAT;
    q.maxVolume = -GREAT;
    for (label c = 0; c < m.nCells; ++c) {
        q.minVolume = std::min(q.minVolume, m.V[c]);
        q.maxVolume = std::max(q.maxVolume, m.V[c]);
        q.totalVolume += m.V[c];
        if (m.V[c] <= 0) ++q.nNegativeVolume;
    }
    scalar sumAngle = 0;
    long long nAngle = 0;
    auto faceQ = [&](const Vec3& Co, const Vec3& Cn, const Vec3& Sf, scalar magSf, const Vec3& Cf) {
        Vec3 d = Cn - Co;
        scalar cs = dot(d, Sf) / std::max(mag(d) * magSf, VSMALL);
        cs = std::min(1.0, std::max(-1.0, cs));
        scalar ang = std::acos(cs) * 180.0 / 3.14159265358979323846;
        sumAngle += ang;
        ++nAngle;
        q.maxNonOrthDeg = std::max(q.maxNonOrthDeg, ang);
        if (ang > 70) ++q.nHighNonOrth;
        scalar dn = dot(d, Sf);
        if (std::fabs(dn) > VSMALL) {
            scalar t = dot(Cf - Co, Sf) / dn;
            Vec3 xi = Co + t * d;
            q.maxSkewness = std::max(q.maxSkewness, mag(Cf - xi) / std::max(mag(d), VSMALL));
        }
    };
    for (label f = 0; f < nI; ++f) faceQ(m.C[m.owner[f]], m.C[m.neighbour[f]], m.Sf[f], m.magSf[f], m.Cf[f]);
    long long nProcOwned = 0;
    for (label pf = 0; pf < X.nProcFaces(); ++pf) {
        const ProcFaceGeom& g = X.procGeom(pf);
        if (g.sign <= 0) continue;   // global komşu tarafı: yüz karşı rank'ta sayılır
        ++nProcOwned;
        const label f = nPhys + pf;
        faceQ(m.C[X.procFaceCell()[size_t(pf)]], X.nbrC()[size_t(pf)], g.Sf, g.magSf, m.Cf[f]);
    }
    Vec3 bbMin(GREAT, GREAT, GREAT), bbMax(-GREAT, -GREAT, -GREAT);
    for (auto& p : m.points)
        for (int i = 0; i < 3; ++i) {
            bbMin[i] = std::min(bbMin[i], p[i]);
            bbMax[i] = std::max(bbMax[i], p[i]);
        }
    long long maxPoint = -1;
    for (label pm : X.sub().pointMap) maxPoint = std::max<long long>(maxPoint, pm);
    // tek toplu indirgeme: [toplamlar | maks | min]
    std::vector<scalar> v = {q.totalVolume, sumAngle, scalar(nAngle), scalar(q.nHighNonOrth), scalar(q.nNegativeVolume),
                             scalar(m.nCells), scalar(nI + nProcOwned), scalar(nPhys - nI),
                             q.maxVolume, q.maxNonOrthDeg, q.maxSkewness, bbMax.x, bbMax.y, bbMax.z, scalar(maxPoint),
                             q.minVolume, bbMin.x, bbMin.y, bbMin.z};
    std::vector<ReduceOp> ops(v.size(), ReduceOp::Sum);
    for (size_t i = 8; i < 15; ++i) ops[i] = ReduceOp::Max;
    for (size_t i = 15; i < v.size(); ++i) ops[i] = ReduceOp::Min;
    X.gReduce(v, ops);
    GlobalMeshStats gs;
    gs.q.totalVolume = v[0];
    gs.q.avgNonOrthDeg = v[2] > 0 ? v[1] / v[2] : 0;
    gs.q.nHighNonOrth = label(v[3]);
    gs.q.nNegativeVolume = label(v[4]);
    gs.cells = (long long)v[5];
    gs.internalFaces = (long long)v[6];
    gs.faces = (long long)v[6] + (long long)v[7];
    gs.q.maxVolume = v[8];
    gs.q.maxNonOrthDeg = v[9];
    gs.q.maxSkewness = v[10];
    gs.q.bbMax = Vec3(v[11], v[12], v[13]);
    gs.points = (long long)v[14] + 1;
    gs.q.minVolume = v[15];
    gs.q.bbMin = Vec3(v[16], v[17], v[18]);
    // özgün yamalar, global boyut
    const int nO = X.nOrigPatches();
    std::vector<scalar> sz(static_cast<size_t>(nO));
    for (int i = 0; i < nO; ++i) sz[size_t(i)] = scalar(m.patches[size_t(i)].size);
    X.gSum(sz);
    for (int i = 0; i < nO; ++i) {
        Patch pt = m.patches[size_t(i)];
        pt.start = 0;
        pt.size = label(sz[size_t(i)]);
        gs.patches.push_back(pt);
    }
    return gs;
}

void printGlobalQuality(const GlobalMeshStats& g) {
    const MeshQuality& q = g.q;
    std::printf("Ağ: %lld nokta, %lld yüz (%lld iç), %lld hücre, %zu yama (global; işlemci yamaları hariç)\n", g.points,
                g.faces, g.internalFaces, g.cells, g.patches.size());
    std::printf("  Sınır kutusu: (%g %g %g) - (%g %g %g)\n", q.bbMin.x, q.bbMin.y, q.bbMin.z, q.bbMax.x, q.bbMax.y, q.bbMax.z);
    std::printf("  Toplam hacim: %.6g  min/max hücre hacmi: %.4g / %.4g\n", q.totalVolume, q.minVolume, q.maxVolume);
    std::printf("  Non-ortogonallik: en büyük %.2f°, ortalama %.2f°  (>70°: %lld yüz)\n", q.maxNonOrthDeg, q.avgNonOrthDeg,
                (long long)q.nHighNonOrth);
    std::printf("  En büyük çarpıklık: %.3f\n", q.maxSkewness);
    if (q.nNegativeVolume) std::printf("  UYARI: %lld hücrenin hacmi sıfır/negatif!\n", (long long)q.nNegativeVolume);
    for (auto& p : g.patches)
        std::printf("  yama %-24s tip %-10s yüz %lld\n", p.name.c_str(), p.type.c_str(), (long long)p.size);
}

void printBanner() {
    std::printf("=============================================================\n");
    std::printf(" OSCAR Private %s — özgün sonlu hacim CFD çözücüsü (TEI MTAG)\n", OSCAR_PRIVATE_VERSION);
    std::printf("=============================================================\n");
}

void printPhysics(const CaseSpec& cs) {
    std::printf("Fizik: akış %s, enerji %s | rho %g, mu %g, cp %g, k %g\n",
                cs.flow ? (cs.turb.on() ? "açık (k-ω SST)" : "açık (laminer)") : "kapalı", cs.energy ? "açık" : "kapalı",
                cs.fluid.rho, cs.fluid.mu, cs.fluid.cp, cs.fluid.k);
    std::printf("Sayısal: taşınım %s, gevşetme U %.2f p %.2f T %.2f, non-ortogonal düzeltici %s, basınç %s\n",
                cs.num.convection.c_str(), cs.num.relaxU, cs.num.relaxP, cs.num.relaxT,
                    cs.num.nonOrthCorrectors < 0 ? "otomatik" : std::to_string(cs.num.nonOrthCorrectors).c_str(),
                cs.num.pressureSolver.c_str());
    for (size_t i = 0; i < cs.boundaries.size(); ++i) {
        const auto& b = cs.boundaries[i];
        std::printf("  sınır %-24s %-16s", b.name.c_str(), flowBcName(b.flow));
        if (b.flow == FlowBc::Wall && cs.energy) std::printf(" ısıl %s", thermalBcName(b.thermal));
        std::printf("\n");
    }
}

void printTail(const CaseSpec& cs, const std::vector<PatchReport>& reps, int iters, double secs, int status) {
    for (auto& r : reps) {
        if (r.nFaces == 0 || r.type == "empty") continue;
        std::printf("Rapor %-24s A=%.5g", r.name.c_str(), r.area);
        if (cs.flow) std::printf("  mdot=%.6g kg/s  p=%.6g Pa", r.massFlow, r.pAvg);
        if (cs.energy) std::printf("  T=%.6g K  Q=%.6g W", r.TAvgMass, r.heatRate);
        std::printf("\n");
    }
    std::printf("Sonuçlar: %s\n", cs.outputDir.c_str());
    std::printf("Bitti: %d iterasyon, %.2f s, durum %s\n", iters, secs,
                status == 0 ? "YAKINSADI" : (status == 2 ? "DURDURULDU" : "ITERASYON SINIRI"));
    std::fflush(stdout);
}

// --np: --decompose aracıyla AYNI atama. Araç hücre merkezini Mesh kurmadan "yüz nokta ortalamalarının ortalaması" olarak
// hesaplar (approxCellCentres ile bit aynı); burada ağın geometrisi hesaplanmış olduğundan (m.C dolu) approxCellCentres m.C'yi
// döndürürdü -> aynı aritmetik açıkça yinelenir. Grafik: buildCompactCellGraph; yöntem RCB, PartOptions varsayılan.
std::vector<int> npPartition(const Mesh& m, int P) {
    if (P == 1) return std::vector<int>(static_cast<size_t>(m.nCells), 0);
    std::vector<Vec3> c(static_cast<size_t>(m.nCells));
    std::vector<label> n(static_cast<size_t>(m.nCells), 0);
    const label nI = m.nInternalFaces();
    for (label f = 0; f < m.nFaces(); ++f) {
        Vec3 pa;
        const label* fp = m.facePoints(f);
        const label ns = m.faceSize(f);
        for (label k = 0; k < ns; ++k) pa += m.points[size_t(fp[k])];
        pa /= scalar(ns);
        c[size_t(m.owner[size_t(f)])] += pa;
        ++n[size_t(m.owner[size_t(f)])];
        if (f < nI) {
            c[size_t(m.neighbour[size_t(f)])] += pa;
            ++n[size_t(m.neighbour[size_t(f)])];
        }
    }
    for (label i = 0; i < m.nCells; ++i) c[size_t(i)] /= scalar(std::max<label>(1, n[size_t(i)]));
    const CompactCellGraph g = buildCompactCellGraph(m);
    return partition(c, g, P, PartMethod::RCB, PartOptions());
}

// --np: rank'ın yerel durumunu global sıralı paylaşımlı duruma yazar (ayrık indisler; işlemci yüzünün phi'sini yalnız
// global sahip tarafı yazar). Yerel iç yüzler global iç yüzlerle aynı yöndedir; işlemci yüzünde phi_global = flip * phi_yerel.
void npScatterToGlobal(const ParContext& X, const Solver& s, NpShared& np) {
    const SubMesh& sub = X.sub();
    const Mesh& m = X.mesh();
    const Mesh& g = *np.global;
    const label nI = m.nInternalFaces(), nPhys = X.nPhysFaces(), gI = g.nInternalFaces();
    SolverState& st = np.st;
    const bool turb = s.turbulent();
    for (label c = 0; c < m.nCells; ++c) {
        const size_t gc = size_t(sub.cellMap[size_t(c)]);
        st.U[gc] = s.U[size_t(c)];
        st.p[gc] = s.p[size_t(c)];
        st.T[gc] = s.T[size_t(c)];
        if (turb) {
            st.k[gc] = s.k[size_t(c)];
            st.omega[gc] = s.omega[size_t(c)];
            st.mut[gc] = s.mut[size_t(c)];
            st.yWall[gc] = s.yWall[size_t(c)];
        }
    }
    for (label f = 0; f < nI; ++f) st.phi[size_t(sub.faceMap[size_t(f)])] = s.phi[size_t(f)];
    for (label f = nI; f < nPhys; ++f) {
        const label gf = sub.faceMap[size_t(f)];
        const size_t lb = size_t(f - nI), gb = size_t(gf - gI);
        st.phi[size_t(gf)] = s.phi[size_t(f)];
        st.Ub[gb] = s.Ub[lb];
        st.pb[gb] = s.pb[lb];
        st.Tb[gb] = s.Tb[lb];
        st.qWall[gb] = s.qWall[lb];
        if (turb) {
            st.kb[gb] = s.kb[lb];
            st.omegab[gb] = s.omegab[lb];
            st.mutb[gb] = s.mutb[lb];
            st.yPlusb[gb] = s.yPlusb[lb];
        }
    }
    for (label f = nPhys; f < m.nFaces(); ++f) {
        const signed char fl = sub.faceFlip.empty() ? 1 : sub.faceFlip[size_t(f)];
        if (fl < 0) continue;
        st.phi[size_t(sub.faceMap[size_t(f)])] = s.phi[size_t(f)];
    }
}

// TOPLU: fn'i her rank'ta çalıştırır; herhangi bir rank'ta istisna olursa TÜM rank'lar aynı AgreedError'ı fırlatır (ileti: en küçük
// numaralı hatalı rank'ınki). Vaka okuma / processor ağı okuma gibi bir rank'ta yarıda kalabilecek adımlar için (kilitlenme yok,
// MPI_Abort gerekmez: temiz çıkış 1).
void agreeStep(Comm& comm, const std::string& what, const std::function<void()>& fn) {
    std::string err;
    try {
        fn();
    } catch (const std::bad_alloc&) {
        err = "bellek yetersiz";
    } catch (const std::exception& e) {
        err = e.what();
    }
    const int P = comm.size();
    const long long firstBad = comm.allreduceMin(err.empty() ? (long long)P : (long long)comm.rank());
    if (firstBad >= P) return;
    if (!err.empty() && comm.rank() != 0) std::fprintf(stderr, "[rank %d] HATA: %s%s\n", comm.rank(), what.c_str(), err.c_str());
    std::vector<char> msg(err.begin(), err.end());
    comm.broadcastVec(msg, int(firstBad));
    throw AgreedError(what + std::string(msg.begin(), msg.end()) + (firstBad > 0 ? " (rank " + std::to_string(firstBad) + ")" : ""));
}

// Toplu: bir rank'ın paralel çözümü. job.np != nullptr: --np (fromDecompose; tek parça çıktıyı ana iş parçacığı yazar).
struct RankJob {
    std::string caseFile;
    std::string restartFile;   // --restart (boş: vakadaki restart.file)
    ParMode mode = ParMode::Tcp;
    NpShared* np = nullptr;
    std::chrono::steady_clock::time_point t0;
};

int parallelSolveRank(Comm& comm, const RankJob& job) {
    const bool lead = comm.rank() == 0;
    const int P = comm.size();
    if (lead && !job.np) {
        printBanner();
        std::printf("Vaka: %s\n", job.caseFile.c_str());
    }
    CaseSpec cs;
    agreeStep(comm, "", [&] { cs = CaseSpec::load(job.caseFile); });
    if (!job.restartFile.empty()) cs.restartFile = job.restartFile;
    std::vector<std::string> warnings = cs.loadWarnings;
    if (lead)
        for (auto& w : warnings) std::printf("UYARI: %s\n", w.c_str());
    std::unique_ptr<ParContext> X;
    if (job.np) {
        X = ParContext::fromDecompose(comm, *job.np->global, job.np->part);
    } else {
        // processor dizinleri + decomp.json denetimi (TOPLU karar: hiçbir rank yarıda kalmaz)
        const std::string root = processorCaseRoot(cs);
        double nParts = -1, haveJson = 0;
        if (lead) {
            std::ifstream jf(root + "/decomp.json");
            if (jf) {
                try {
                    Json dj = Json::parseFile(root + "/decomp.json");
                    nParts = dj.num("nParts", -1);
                    haveJson = 1;
                } catch (const std::exception&) {
                    haveJson = 2;   // bozuk
                }
            }
        }
        const std::string myDir = root + "/processor" + std::to_string(comm.rank());
        const bool haveDir = fileExists(myDir + "/constant/polyMesh/owner") && fileExists(myDir + "/constant/polyMesh/boundary");
        std::vector<double> v = {haveJson, nParts, haveDir ? 0.0 : 1.0, haveDir ? double(P) : double(comm.rank())};
        comm.allreduce(v, std::vector<ReduceOp>{ReduceOp::Max, ReduceOp::Max, ReduceOp::Sum, ReduceOp::Min});
        const std::string hint = " Önce tek düğümde 'oscar_private " + job.caseFile + " --decompose " + std::to_string(P) +
                                 "' çalıştırın (parça sayısı = rank sayısı).";
        if (v[0] == 0)
            throw AgreedError("küme kipi: '" + root + "/decomp.json' yok — vaka kökünde ön ayrıştırma (processor dizinleri) bulunamadı ya da yarım kaldı." + hint);
        if (v[0] == 2) throw AgreedError("küme kipi: '" + root + "/decomp.json' okunamadı (bozuk)." + hint);
        if (long(v[1]) != P)
            throw AgreedError("küme kipi: ayrıştırma " + std::to_string(long(v[1])) + " parçalı (decomp.json nParts), rank sayısı " +
                              std::to_string(P) + "; ikisi eşit olmalı." + hint);
        if (v[2] > 0)
            throw AgreedError("küme kipi: " + std::to_string(long(v[2])) + " rank'ın processor dizini eksik (ilki: '" + root +
                              "/processor" + std::to_string(long(v[3])) + "/constant/polyMesh')." + hint);
        // alt ağ okuma (hata bir rank'ta olabilir: toplu karar)
        SubMesh sm;
        agreeStep(comm, "küme kipi: processor ağı okunamadı: ", [&] { sm = readProcessorMesh(root, comm.rank(), P); });
        X = std::make_unique<ParContext>(comm, std::move(sm));
    }
    // vaka <-> ağ eşlemesi: özgün yamalar GLOBAL yüz sayılarıyla (uyarılar seriyle aynı; her rank aynı sonucu bulur)
    const GlobalMeshStats gms = globalMeshStats(*X);
    Mesh skel;
    skel.patches = gms.patches;
    if (lead) {
        if (job.np)
            std::printf("Paralel: %s, %d rank (bellek içi ayrıştırma: RCB, --decompose ile aynı atama)\n", parModeName(job.mode), P);
        else
            std::printf("Paralel: %s, %d rank (processor dizinleri: %s)\n", parModeName(job.mode), P, processorCaseRoot(cs).c_str());
        printGlobalQuality(gms);
    }
    std::vector<std::string> bindWarnings;
    cs.bind(skel, bindWarnings);
    if (!cs.reports.empty()) bindReports(cs, skel, bindWarnings);
    for (auto& w : bindWarnings) {
        if (lead) std::printf("UYARI: %s\n", w.c_str());
        warnings.push_back(w);
    }
    if (lead) printPhysics(cs);
    if (!cs.flow && !cs.energy) throw AgreedError("physics: akış ve enerji kapalı — çözülecek denklem yok");
    if (lead && !cs.flow && cs.energy) std::printf("Yalnız ısı iletimi çözülüyor (katı / durgun ortam)\n");

    Solver solver(X->mesh(), cs, X.get());
    std::unique_ptr<ReportWriter> reportWriter;   // TOPLU: tüm rank'larda kurulur ve çağrılır; yalnız rank 0 dosya yazar
    if (!cs.reports.empty()) {
        reportWriter = std::make_unique<ReportWriter>(solver, cs);
        ReportWriter* rw = reportWriter.get();
        solver.onIteration = [rw](int it) { rw->write(it); };
        if (lead) std::printf("Raporlar (%zu, her iterasyon): %s\n", rw->count(), rw->directory().c_str());
    }
    // HDF5 kayıt / restart (TOPLU; hatalar tüm rank'larda aynı -> temiz çıkış 1)
    auto agreed = [](const std::function<void()>& fn) {
        try {
            fn();
        } catch (const CommAborted&) {
            throw;
        } catch (const AgreedError&) {
            throw;
        } catch (const Error& e) {
            throw AgreedError(e.what());
        }
    };
    std::unique_ptr<H5Session> h5s;
    agreed([&] { h5s = std::make_unique<H5Session>(solver, cs, X.get()); });
    agreed([&] { h5s->restart(); });
    agreed([&] { h5s->begin(); });
    const std::string stop1 = cs.caseDir + "/oscar_private.stop";
    const std::string stop2 = cs.outputDir + "/oscar_private.stop";
    const int status = solver.run([&] { return fileExists(stop1) || fileExists(stop2); });   // yalnız rank 0 sorar
    if (lead && status == 0 && !cs.flow && solver.iterationsDone() == 1)
        std::printf("YAKINSADI: %d iterasyonda tüm kalıntılar ölçütün altında\n", solver.iterationsDone());
    const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - job.t0).count();

    // ---- dağıtık global değerler (TOPLU)
    SummaryGlobals sg;
    sg.cells = double(gms.cells);
    sg.faces = double(gms.faces);
    sg.points = double(gms.points);
    sg.volume = gms.q.totalVolume;
    sg.maxNonOrthDeg = gms.q.maxNonOrthDeg;
    sg.maxSkewness = gms.q.maxSkewness;
    sg.minVolume = gms.q.minVolume;
    if (cs.energy) {
        scalar src = 0;
        const Mesh& m = X->mesh();
        for (label c = 0; c < m.nCells; ++c) src += cs.heatSource * m.V[c];
        sg.heatSourceTotal = X->gSum(src);
    }
    sg.reports = solver.globalReports();
    agreed([&] { h5s->finish(); });

    if (job.np) {   // tek parça çıktıyı ana iş parçacığı yazar
        npScatterToGlobal(*X, solver, *job.np);
        if (lead) {
            NpShared& np = *job.np;
            np.status = status;
            np.secs = secs;
            np.warnings = warnings;
            np.sg = sg;
            np.st.res = solver.lastResiduals();
            np.st.iterations = solver.iterationsDone();
            np.st.converged = solver.converged();
            np.st.history = solver.history();
            np.done = true;
        }
        return 0;
    }
    // ---- küme: çıktılar
    if (lead) ensureDir(cs.outputDir);
    comm.barrier();   // writeVtuParallel tüm rank'lardan çıktı dizinine yazar
    if (cs.vtuExplicit && cs.writeVtu) {
        writeVtuParallel(solver, cs, cs.outputDir);
        sg.volumeFile = P > 1 ? "result.pvtu" : "result.vtu";
        sg.boundaryFile = P > 1 ? "boundary.pvtp" : "boundary.vtp";
    }
    if (lead) writeHistory(solver, cs.outputDir + "/residuals.csv");
    if (cs.foam.enabled) {
        std::vector<std::string> fw;
        const std::string td = writeFoamFields(solver, cs, fw);   // TOPLU (P > 1: processor<K>/<N>/)
        if (lead) {
            for (auto& w : fw) {
                std::printf("UYARI: %s\n", w.c_str());
                warnings.push_back(w);
            }
            if (!td.empty())
                std::printf("OpenFOAM biçiminde alanlar: %s%s\n", P > 1 ? (processorCaseRoot(cs) + "/processor*/").c_str() : "",
                            P > 1 ? std::to_string(solver.iterationsDone()).c_str() : td.c_str());
        }
    }
    if (lead) {
        writeSummary(solver, cs, cs.outputDir + "/summary.json", status, secs, warnings, sg);
        printTail(cs, sg.reports, solver.iterationsDone(), secs, status);
    }
    return 0;
}

bool hasSerialOnlyFlag(const std::vector<std::string>& args) {
    for (size_t i = 1; i < args.size(); ++i)
        if (args[i] == "--check" || args[i] == "--check-mesh" || args[i] == "--write-mesh" || args[i] == "--help" || args[i] == "-h")
            return true;
    return false;
}

int callSerial(const std::vector<std::string>& args);

// Küme gövdesi (TÜM rank'lar): vaka dosyası tek argüman; --check vb. seri işlemler yalnız rank 0'da (önceki davranış).
int clusterBody(Comm& c, const std::vector<std::string>& args, ParMode mode) {
    if (hasSerialOnlyFlag(args)) return runOnRankZero(c, [&] { return callSerial(args); });
    std::string caseFile, restartFile;
    std::string usageErr;
    for (size_t i = 1; i < args.size(); ++i) {
        const std::string& a = args[i];
        if (a == "--restart") {
            if (i + 1 >= args.size()) usageErr = "--restart bir kayıt dosyası ister";
            else restartFile = args[++i];
            continue;
        }
        if (a.size() > 1 && a[0] == '-') usageErr = "bilinmeyen bayrak '" + a + "'";
        else if (!caseFile.empty()) usageErr = "birden fazla vaka dosyası verildi ('" + caseFile + "' ve '" + a + "')";
        else caseFile = a;
    }
    if (usageErr.empty() && caseFile.empty()) usageErr = "vaka dosyası (.json) verilmedi";
    if (!usageErr.empty()) return runOnRankZero(c, [&] { return usageError(usageErr); });
    RankJob job;
    job.caseFile = caseFile;
    job.restartFile = restartFile;
    job.mode = mode;
    job.t0 = std::chrono::steady_clock::now();
    const bool lead = c.rank() == 0;
    try {
        return parallelSolveRank(c, job);
    } catch (const AgreedError& e) {   // tüm rank'larda aynı: temiz çıkış 1
        if (lead) {
            std::printf("HATA: %s\n", e.what());
            std::fflush(stdout);
            tryWriteErrorSummary(CaseSpec::peekOutputDir(caseFile), e.what());
        }
        return 1;
    } catch (const CommAborted& e) {   // başka rank'ın hatası
        if (lead) {
            std::printf("HATA: başka bir rank hata ile sonlandı: %s\n", e.what());
            std::fflush(stdout);
            tryWriteErrorSummary(CaseSpec::peekOutputDir(caseFile), std::string("başka bir rank hata ile sonlandı: ") + e.what());
        }
        throw;
    } catch (const std::bad_alloc&) {
        const std::string msg = "bellek yetersiz (rank " + std::to_string(c.rank()) + ")";
        if (lead) {
            std::printf("HATA: %s\n", msg.c_str());
            std::fflush(stdout);
            tryWriteErrorSummary(CaseSpec::peekOutputDir(caseFile), msg);
        }
        throw Error(msg);
    } catch (const std::exception& e) {
        if (lead) {
            std::printf("HATA: %s\n", e.what());
            std::fflush(stdout);
            tryWriteErrorSummary(CaseSpec::peekOutputDir(caseFile), e.what());
        }
        throw;   // iptal yayılımı (TCP: diğer rank'lar CommAborted; MPI: MPI_Abort)
    }
}

// Masaüstü --np N: tek süreç, N rank (ThreadWorld). Çıktılar seri kiple aynı yerde TEK PARÇA.
int desktopMain(int argc, char** argv) {
#ifdef _WIN32
    SetConsoleOutputCP(65001);
#endif
    std::setvbuf(stdout, nullptr, _IOLBF, 1 << 14);
    std::vector<std::string> rest;   // --np N çıkarılmış argümanlar
    long npVal = -1;
    rest.push_back(argv[0]);
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--threads") return usageError("--threads şimdilik yalnız seri kipte; --np ile birlikte verilemez");
        if (a == "--np") {
            if (npVal >= 0) return usageError("--np birden fazla verildi");
            if (i + 1 >= argc) return usageError("--np bir rank sayısı ister (örn. --np 4)");
            const std::string v = argv[++i];
            char* e = nullptr;
            const long n = std::strtol(v.c_str(), &e, 10);
            if (v.empty() || !e || *e || n < 1 || n > 4096) return usageError("--np değeri '" + v + "' geçersiz (1..4096 tamsayı)");
            npVal = n;
            continue;
        }
        rest.push_back(a);
    }
    if (hasSerialOnlyFlag(rest)) return callSerial(rest);   // --np, --check vb. ile anlamsız: seri yol
    std::string caseFile, restartFile;
    for (size_t i = 1; i < rest.size(); ++i) {
        const std::string& a = rest[i];
        if (a == "--restart") {
            if (i + 1 >= rest.size()) return usageError("--restart bir kayıt dosyası ister");
            restartFile = rest[++i];
            continue;
        }
        if (a.size() > 1 && a[0] == '-') return usageError("bilinmeyen bayrak '" + a + "'");
        if (!caseFile.empty()) return usageError("birden fazla vaka dosyası verildi ('" + caseFile + "' ve '" + a + "')");
        caseFile = a;
    }
    if (caseFile.empty()) return usageError("vaka dosyası (.json) verilmedi");
    const int P = int(npVal);
    // --np 1: seri yol (bayt aynı çıktı). Not: tek parçalı ayrıştırma bile iç yüzleri üst üçgen (sahip, komşu) sırasına dizer;
    // ağ bu sırada değilse (ör. polyMesher çatal ağı) P = 1 ParContext yolu seriden yuvarlama düzeyinde ayrışır.
    if (P == 1) return callSerial(rest);
    std::string outDir;
    auto t0 = std::chrono::steady_clock::now();
    try {
        printBanner();
        std::printf("Vaka: %s\n", caseFile.c_str());
        CaseSpec cs = CaseSpec::load(caseFile);   // ana iş parçacığı: global ağ + atama + tek parça çıktı
        outDir = cs.outputDir;
        Mesh mesh = cs.loadMesh();
        if (label(P) > mesh.nCells)
            throw Error("--np " + std::to_string(P) + ": rank sayısı hücre sayısından (" + std::to_string(mesh.nCells) + ") büyük olamaz");
        NpShared np;
        np.global = &mesh;
        np.part = npPartition(mesh, P);
        {   // global durum dizileri (rank'lar dilimlerini yazar)
            const size_t nC = size_t(mesh.nCells), nF = size_t(mesh.nFaces()), nB = nF - size_t(mesh.nInternalFaces());
            SolverState& st = np.st;
            st.U.assign(nC, Vec3());
            st.p.assign(nC, 0.0);
            st.T.assign(nC, 0.0);
            st.Ub.assign(nB, Vec3());
            st.pb.assign(nB, 0.0);
            st.Tb.assign(nB, 0.0);
            st.qWall.assign(nB, 0.0);
            st.phi.assign(nF, 0.0);
            if (cs.turb.on()) {
                st.k.assign(nC, 0.0);
                st.omega.assign(nC, 0.0);
                st.mut.assign(nC, 0.0);
                st.yWall.assign(nC, 0.0);
                st.kb.assign(nB, 0.0);
                st.omegab.assign(nB, 0.0);
                st.mutb.assign(nB, 0.0);
                st.yPlusb.assign(nB, 0.0);
            }
        }
        RankJob job;
        job.caseFile = caseFile;
        job.restartFile = restartFile;
        job.mode = ParMode::Np;
        job.np = &np;
        job.t0 = t0;
        {
            ThreadWorld world(P);
            world.run([&](Comm& c) { parallelSolveRank(c, job); });
        }
        if (!np.done) throw Error("--np: çözüm tamamlanmadı (iç hata)");
        // ---- tek parça çıktı: birleştirilmiş çözücü (çözmez) + seri yazıcılar. Vaka eşlemesi global ağa göre (uyarılar
        // rank 0'da toplanmıştır; burada tekrar basılmaz).
        std::vector<std::string> bw;
        cs.bind(mesh, bw);
        Solver gsol(mesh, cs, Solver::GatheredTag{});
        gsol.adoptState(std::move(np.st));
        std::vector<std::string> warnings = np.warnings;
        ensureDir(cs.outputDir);
        if (cs.writeVtu) {
            writeVtu(gsol, cs, cs.outputDir + "/result.vtu");
            writeBoundaryVtp(gsol, cs, cs.outputDir + "/boundary.vtp");
            np.sg.volumeFile = "result.vtu";
            np.sg.boundaryFile = "boundary.vtp";
        }
        writeHistory(gsol, cs.outputDir + "/residuals.csv");
        if (cs.foam.enabled) {
            std::vector<std::string> fw;
            const std::string td = writeFoamFields(gsol, cs, fw);
            for (auto& w : fw) {
                std::printf("UYARI: %s\n", w.c_str());
                warnings.push_back(w);
            }
            if (!td.empty()) std::printf("OpenFOAM biçiminde alanlar: %s\n", td.c_str());
        }
        writeSummary(gsol, cs, cs.outputDir + "/summary.json", np.status, np.secs, warnings, np.sg);
        printTail(cs, np.sg.reports, gsol.iterationsDone(), np.secs, np.status);
        return 0;
    } catch (const std::bad_alloc&) {
        const std::string msg = "bellek yetersiz (ağ ya da vaka bu makine için çok büyük)";
        std::printf("HATA: %s\n", msg.c_str());
        std::fflush(stdout);
        tryWriteErrorSummary(outDir.empty() ? CaseSpec::peekOutputDir(caseFile) : outDir, msg);
        return 1;
    } catch (const std::exception& e) {
        const std::string msg = e.what();
        std::printf("HATA: %s\n", msg.c_str());
        std::fflush(stdout);
        tryWriteErrorSummary(outDir.empty() ? CaseSpec::peekOutputDir(caseFile) : outDir, msg);
        return 1;
    }
}

}  // namespace

namespace {
int callSerial(const std::vector<std::string>& args) {
    std::vector<char*> av;
    for (auto& a : args) av.push_back(const_cast<char*>(a.c_str()));
    av.push_back(nullptr);
    return serialMain(static_cast<int>(args.size()), av.data());
}
}  // namespace

// Giriş. '--np' / '--comm' yoksa önceki (seri) davranış BİREBİR korunur.
int main(int argc, char** argv) {
    setBuildInfo(OSCAR_PRIVATE_VERSION, OSCAR_GIT_COMMIT);
    bool version = false;
    for (int i = 1; i < argc; ++i) version = version || std::string(argv[i]) == "--version";
    // İP-8o1: parça başına çıktıyı birleştir (--version her zaman önceliklidir)
    if (!version && wantsReconstruct(argc, argv)) {
#ifdef _WIN32
        SetConsoleOutputCP(65001);
#endif
        return reconstructMain(argc, argv, OSCAR_PRIVATE_VERSION);
    }
    // İP-8d2 / OP-B1: ön ayrıştırma aracı
    if (!version && wantsDecompose(argc, argv)) {
#ifdef _WIN32
        SetConsoleOutputCP(65001);
#endif
        if (wantsRegions(argc, argv)) return decomposeRegionsMain(argc, argv, OSCAR_PRIVATE_VERSION);
        return decomposeMain(argc, argv, OSCAR_PRIVATE_VERSION);
    }
    bool wantComm = false, wantMpi = false, wantNp = false;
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
        if (a == "--comm" && i + 1 < argc && std::string(argv[i + 1]) == "mpi") wantMpi = true;   // İP-8m
        if (a == "--np") wantNp = true;
    }
    if (version) return serialMain(argc, argv);
    if (wantNp && wantComm) return usageError("--np (masaüstü, tek süreç) ile --comm (küme) birlikte verilemez");
    if (wantNp) return desktopMain(argc, argv);
    if (!wantComm) return serialMain(argc, argv);
    std::setvbuf(stdout, nullptr, _IOLBF, 1 << 14);
#ifdef _WIN32
    SetConsoleOutputCP(65001);
#endif
    if (wantMpi) return runMpiClusterMain(argc, argv, [](Comm& c, const std::vector<std::string>& a) { return clusterBody(c, a, ParMode::Mpi); });
    TcpCli cli;
    std::string err;
    if (!parseTcpCli(argc, argv, cli, err)) {
        std::fprintf(stderr, "HATA: %s\n%s", err.c_str(), tcpUsage().c_str());
        return 2;
    }
    return runClusterMain(cli, argv[0], [](Comm& c, const std::vector<std::string>& a) { return clusterBody(c, a, ParMode::Tcp); });
}
