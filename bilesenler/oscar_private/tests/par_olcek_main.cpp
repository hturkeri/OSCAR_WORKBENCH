// OSCAR Private — İP-8p1 bölümleyici ölçek/kalite/belirlenim sürücüsü (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ).
// Derleme (bkz. tests/par_olcek.sh):
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_olcek_main.cpp src/parallel/decomposition/partition.cpp src/mesh/mesh.cpp
//       src/io/mesh/polymesh_io.cpp src/core/json.cpp -o par_olcek
// Kullanım:
//   par_olcek [--hex NX,NY,NZ] [--bcc NX,NY,NZ] [--polymesh DIZIN] [--box-mesh NX,NY,NZ]
//             [--parts 4,64,512] [--threads 1,2,4,8] [--det-threads 1,2,4,8] [--json DOSYA] [--etiket AD]
//             [--strict] [--raw]
//   --hex      Mesh'siz altıyüzlü kutu (merkez + iç yüz sahip/komşu int32 -> CompactCellGraph); en-boy 2:1.5:1
//   --bcc      Mesh'siz polihedral ağ: BCC kafes Voronoi hücreleri (kesik sekizyüzlü, 14 yüz: 6 kare + 8 altıgen);
//              merkezler eğik döndürülmüş (kesimler kafes düzlemlerine hizalı olmasın)
//   --polymesh polyMesh dizini (Mesh tabanlı geri uyumlu yol; örn. çatal ağı ya da --write-mesh kutu ağı)
//   --box-mesh makeBoxMesh ile Mesh tabanlı kutu (çözücünün kutu ağı üreticisi)
//   --threads  süre ölçümü yapılan iş parçacığı sayıları (ilki kalite tablosunda)
//   --det-threads  belirlenim denetimi: her parça sayısı için bu T değerleriyle sonuç birebir aynı olmalı
//   --strict   kabul ölçütleri (dengesizlik <= %3, ort. komşu <= 14, en çok komşu <= 30, tüm parçalar bağlı,
//              belirlenim; parça başına >= 2000 hücrede işlemci yüzü oranı <= %15 altıyüzlü / %25 polihedral)
//              kalırsa çıkış kodu 1
// Sütunlar: kesik%/iç = kesilen yüz / iç yüz; işlY% = işlemci yüzü / parça alt ağı yüzleri (fiziksel sınır
//   hariç; ort = toplam, maks = en kötü parça); işlY/h = işlemci yüzü / hücre (Σ_p / N)
// Çıktı: tablo + isteğe bağlı JSON satırları; tepe RSS (Linux /proc/self/status VmHWM; yoksa -1). Her ağın
// bölümlemesinden önce tepe değer giriş RSS'ine sıfırlanır (clear_refs): tepeMB - giriş RSS = bölümleyici ek belleği.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include "../src/parallel/decomposition/partition.hpp"

using namespace oscar;

namespace {

int gFail = 0;
std::ostringstream gJson;
bool gFirst = true;

double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

std::vector<long long> parseList(const std::string& s) {
    std::vector<long long> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoll(t));
    return v;
}

// tepe ve anlık bellek (MB); desteklenmeyen sistemde -1
double procMB(const char* key) {
    std::ifstream f("/proc/self/status");
    std::string line;
    while (std::getline(f, line))
        if (line.compare(0, std::string(key).size(), key) == 0) {
            std::istringstream is(line.substr(std::string(key).size() + 1));
            double kb = 0;
            is >> kb;
            return kb / 1024.0;
        }
    return -1;
}
double peakMB() { return procMB("VmHWM"); }
// tepe RSS'i anlık RSS'e sıfırla (Linux >= 4.0: /proc/self/clear_refs <- 5); desteklenmezse etkisiz
void resetPeak() {
    std::ofstream f("/proc/self/clear_refs");
    if (f) f << "5";
}
double rssMB() { return procMB("VmRSS"); }

std::uint64_t fnv(const std::vector<int>& v) {
    std::uint64_t h = 1469598103934665603ull;
    for (int x : v) {
        h ^= static_cast<std::uint32_t>(x);
        h *= 1099511628211ull;
    }
    return h;
}

void check(bool ok, const std::string& what) {
    if (!ok) {
        ++gFail;
        std::printf("  [KALDI] %s\n", what.c_str());
    }
}

struct Input {
    std::string name, kind;
    std::vector<Vec3> centres;
    CompactCellGraph g;
    Mesh mesh;          // yalnız Mesh tabanlı yol
    bool useMesh = false;
    double buildGraphS = 0;
};

// Mesh'siz altıyüzlü kutu
void makeHex(Input& in, long long nx, long long ny, long long nz) {
    const long long n = nx * ny * nz;
    in.centres.resize(size_t(n));
    auto id = [&](long long i, long long j, long long k) { return (k * ny + j) * nx + i; };
    const double hx = 2.0 / double(nx), hy = 1.5 / double(ny), hz = 1.0 / double(nz);
    for (long long k = 0; k < nz; ++k)
        for (long long j = 0; j < ny; ++j)
            for (long long i = 0; i < nx; ++i)
                in.centres[size_t(id(i, j, k))] = Vec3((double(i) + 0.5) * hx, (double(j) + 0.5) * hy, (double(k) + 0.5) * hz);
    std::vector<std::int32_t> own, nei;
    const long long nI = (nx - 1) * ny * nz + nx * (ny - 1) * nz + nx * ny * (nz - 1);
    own.reserve(size_t(nI));
    nei.reserve(size_t(nI));
    for (long long k = 0; k < nz; ++k)
        for (long long j = 0; j < ny; ++j)
            for (long long i = 0; i < nx; ++i) {
                const long long c = id(i, j, k);
                if (i + 1 < nx) { own.push_back(std::int32_t(c)); nei.push_back(std::int32_t(id(i + 1, j, k))); }
                if (j + 1 < ny) { own.push_back(std::int32_t(c)); nei.push_back(std::int32_t(id(i, j + 1, k))); }
                if (k + 1 < nz) { own.push_back(std::int32_t(c)); nei.push_back(std::int32_t(id(i, j, k + 1))); }
            }
    const double t0 = now();
    in.g = buildCompactCellGraph(label(n), label(own.size()), own.data(), nei.data());
    in.buildGraphS = now() - t0;
}

// Mesh'siz polihedral: BCC kafes (A: tamsayı noktalar nx*ny*nz, B: gövde merkezleri (nx-1)(ny-1)(nz-1)).
// Voronoi hücresi kesik sekizyüzlü: aynı alt kafeste eksen komşuları (6 kare yüz), diğer alt kafeste 8 köşegen
// komşu (altıgen yüz).
void makeBcc(Input& in, long long nx, long long ny, long long nz) {
    const long long nA = nx * ny * nz, mx = nx - 1, my = ny - 1, mz = nz - 1, nB = mx * my * mz;
    const long long n = nA + nB;
    auto a = [&](long long i, long long j, long long k) { return (k * ny + j) * nx + i; };
    auto b = [&](long long i, long long j, long long k) { return nA + (k * my + j) * mx + i; };
    in.centres.resize(size_t(n));
    // eğik döndürme (z etrafında 17°, x etrafında 11°) + en-boy 2:1.5:1
    const double az = 17.0 * 3.14159265358979323846 / 180.0, ax = 11.0 * 3.14159265358979323846 / 180.0;
    const double sx = 2.0 / double(nx), sy = 1.5 / double(ny), sz = 1.0 / double(nz);
    auto place = [&](double x, double y, double zc) {
        x *= sx; y *= sy; zc *= sz;
        const double x1 = std::cos(az) * x - std::sin(az) * y, y1 = std::sin(az) * x + std::cos(az) * y;
        const double y2 = std::cos(ax) * y1 - std::sin(ax) * zc, z2 = std::sin(ax) * y1 + std::cos(ax) * zc;
        return Vec3(x1, y2, z2);
    };
    for (long long k = 0; k < nz; ++k)
        for (long long j = 0; j < ny; ++j)
            for (long long i = 0; i < nx; ++i) in.centres[size_t(a(i, j, k))] = place(double(i), double(j), double(k));
    for (long long k = 0; k < mz; ++k)
        for (long long j = 0; j < my; ++j)
            for (long long i = 0; i < mx; ++i)
                in.centres[size_t(b(i, j, k))] = place(double(i) + 0.5, double(j) + 0.5, double(k) + 0.5);
    std::vector<std::int32_t> own, nei;
    auto add = [&](long long o, long long q) { own.push_back(std::int32_t(o)); nei.push_back(std::int32_t(q)); };
    for (long long k = 0; k < nz; ++k)
        for (long long j = 0; j < ny; ++j)
            for (long long i = 0; i < nx; ++i) {
                const long long c = a(i, j, k);
                if (i + 1 < nx) add(c, a(i + 1, j, k));
                if (j + 1 < ny) add(c, a(i, j + 1, k));
                if (k + 1 < nz) add(c, a(i, j, k + 1));
            }
    for (long long k = 0; k < mz; ++k)
        for (long long j = 0; j < my; ++j)
            for (long long i = 0; i < mx; ++i) {
                const long long c = b(i, j, k);
                if (i + 1 < mx) add(c, b(i + 1, j, k));
                if (j + 1 < my) add(c, b(i, j + 1, k));
                if (k + 1 < mz) add(c, b(i, j, k + 1));
                for (int d = 0; d < 8; ++d) add(c, a(i + (d & 1), j + ((d >> 1) & 1), k + ((d >> 2) & 1)));
            }
    const double t0 = now();
    in.g = buildCompactCellGraph(label(n), label(own.size()), own.data(), nei.data());
    in.buildGraphS = now() - t0;
}

void runCase(Input& in, const std::vector<long long>& parts, const std::vector<long long>& threads,
             const std::vector<long long>& detThreads, bool strict, bool raw) {
    const label n = in.useMesh ? in.mesh.nCells : in.g.nCells();
    if (in.useMesh) {
        const double t0 = now();
        in.g = buildCompactCellGraph(in.mesh);
        in.buildGraphS = now() - t0;
    }
    resetPeak();
    const double inRss = rssMB();
    std::printf("\n== %s (%s): %lld hücre, %lld iç yüz, ort. derece %.2f; grafik kurulumu %.3f s; RSS %.0f MB, tepe %.0f MB\n",
                in.name.c_str(), in.kind.c_str(), (long long)n, (long long)(in.g.xadj.back() / 2),
                double(in.g.xadj.back()) / double(n), in.buildGraphS, inRss, peakMB());
    std::printf("%-10s %5s %8s %7s %7s %7s %7s %7s %6s %4s %5s %8s %7s %7s %2s %7s %16s\n", "ağ", "parça", "hüc/prç",
                "dngsz%", "kesik%", "işlY%", "işlY%", "işlY/h", "ortKmş", "maxK", "bağlı", "süre_s", "ham_s", "tepeMB",
                "T", "belirli", "fnv");
    std::printf("%-10s %5s %8s %7s %7s %7s %7s %7s %6s %4s %5s %8s %7s %7s %2s %7s %16s\n", "", "", "", "", "/iç",
                "ort", "maks", "ort", "", "", "", "", "", "", "", "", "");
    const std::vector<double> unit;
    for (long long npL : parts) {
        const int np = int(npL);
        if (label(np) > n) continue;
        std::vector<int> ref;
        double tRef = 0, tRaw = 0;
        // kalite + süre (ilk T)
        for (size_t ti = 0; ti < threads.size(); ++ti) {
            PartOptions opt;
            opt.nThreads = int(threads[ti]);
            const double t0 = now();
            std::vector<int> part = in.useMesh ? partition(in.mesh, np, PartMethod::RCB, opt)
                                               : partition(in.centres, in.g, np, PartMethod::RCB, opt);
            const double dt = now() - t0;
            if (ti == 0) { ref = std::move(part); tRef = dt; }
            else {
                check(part == ref, in.name + " np=" + std::to_string(np) + " T=" + std::to_string(threads[ti]) + " birebir");
                std::printf("           T=%lld süre %.3f s (hızlanma %.2f)%s\n", threads[ti], dt, tRef / dt,
                            part == ref ? "" : "  FARKLI!");
            }
        }
        if (raw) {
            PartOptions o2;
            o2.refine = false;
            o2.repairConnectivity = false;
            o2.nThreads = int(threads[0]);
            const double t0 = now();
            std::vector<int> pr = in.useMesh ? partition(in.mesh, np, PartMethod::RCB, o2)
                                             : partition(in.centres, in.g, np, PartMethod::RCB, o2);
            tRaw = now() - t0;
        }
        bool det = true;
        for (long long T : detThreads) {
            if (!threads.empty() && T == threads[0]) continue;
            PartOptions opt;
            opt.nThreads = int(T);
            std::vector<int> part = in.useMesh ? partition(in.mesh, np, PartMethod::RCB, opt)
                                               : partition(in.centres, in.g, np, PartMethod::RCB, opt);
            if (part != ref) det = false;
        }
        check(det, in.name + " np=" + std::to_string(np) + " T={1,2,4,8} birebir aynı");
        // Mesh yolu ile Mesh'siz yol aynı sonucu vermeli
        if (in.useMesh) {
            PartOptions opt;
            opt.nThreads = int(threads[0]);
            const std::vector<Vec3> cc = approxCellCentres(in.mesh);
            check(partition(cc, in.g, np, PartMethod::RCB, opt) == ref, in.name + " Mesh'siz API = Mesh API");
        }
        const PartStats s = partitionStats(in.g, unit, ref, np, int(threads[0]));
        // işlemci yüzü oranı sınırı (altıyüzlü %15, polihedral %25) parça başına >= 2000 hücrede denetlenir
        const bool hexKind = in.kind.find("hex") != std::string::npos;
        const double pfLim = hexKind ? 0.15 : 0.25;
        const bool pfOk = s.procFaceFraction <= pfLim;
        if (strict && s.cellsPerPart >= 2000)
            check(pfOk, in.name + " np=" + std::to_string(np) + " işlemci yüzü oranı <= " + (hexKind ? "%15" : "%25"));
        if (strict) {
            check(s.imbalance <= 0.03, in.name + " np=" + std::to_string(np) + " dengesizlik <= %3");
            check(s.avgNeighbours <= 14.0, in.name + " np=" + std::to_string(np) + " ortalama komşu <= 14");
            check(s.maxNeighbours <= 30, in.name + " np=" + std::to_string(np) + " en çok komşu <= 30");
            check(s.allConnected || s.graphComponents > 1, in.name + " np=" + std::to_string(np) + " parçalar bağlı");
        }
        const double pk = peakMB();
        std::printf("%-10s %5d %8.0f %7.3f %7.3f %7.2f %7.2f %7.4f %6.2f %4d %5s %8.3f %7.3f %7.0f %2lld %7s %016llx%s\n",
                    in.name.c_str(), np, s.cellsPerPart, 100 * s.imbalance, 100 * s.cutRatio, 100 * s.procFaceFraction,
                    100 * s.maxProcFaceFraction, s.procFacesPerCell, s.avgNeighbours, s.maxNeighbours,
                    s.allConnected ? "evet" : "hayır", tRef, tRaw, pk, threads[0], det ? "evet" : "HAYIR",
                    (unsigned long long)fnv(ref), pfOk ? "" : (s.cellsPerPart >= 2000 ? "  (işlY sınır üstü)" : "  (işlY: hüc/prç < 2000)"));
        std::ostringstream js;
        js << "{\"mesh\":\"" << in.name << "\",\"kind\":\"" << in.kind << "\",\"cells\":" << n << ",\"parts\":" << np
           << ",\"cellsPerPart\":" << s.cellsPerPart << ",\"imbalance\":" << s.imbalance << ",\"cutFaces\":" << s.nCutFaces
           << ",\"internalFaces\":" << s.nInternalFaces << ",\"cutRatio\":" << s.cutRatio
           << ",\"procFaceFraction\":" << s.procFaceFraction << ",\"maxProcFaceFraction\":" << s.maxProcFaceFraction
           << ",\"procFacesPerCell\":" << s.procFacesPerCell << ",\"maxProcFacesPerCell\":" << s.maxProcFacesPerCell
           << ",\"avgNeighbours\":" << s.avgNeighbours << ",\"maxNeighbours\":" << s.maxNeighbours
           << ",\"allConnected\":" << (s.allConnected ? "true" : "false") << ",\"graphComponents\":" << s.graphComponents
           << ",\"time_s\":" << tRef << ",\"raw_s\":" << tRaw << ",\"threads\":" << threads[0]
           << ",\"graph_s\":" << in.buildGraphS << ",\"inputRssMB\":" << inRss << ",\"peakMB\":" << pk
           << ",\"deterministic\":" << (det ? "true" : "false") << ",\"fnv\":\"" << std::hex << fnv(ref) << std::dec << "\"}";
        gJson << (gFirst ? "\n  " : ",\n  ") << js.str();
        gFirst = false;
    }
}

}  // namespace

int main(int argc, char** argv) {
    std::vector<long long> parts = {4, 64, 512}, threads = {1}, det = {1, 2, 4, 8};
    std::string json, etiket;
    bool strict = false, raw = false;
    std::vector<Input> inputs;
    try {
        for (int i = 1; i < argc; ++i) {
            const std::string a = argv[i];
            auto next = [&]() -> std::string {
                if (i + 1 >= argc) throw Error(a + " bir değer ister");
                return argv[++i];
            };
            if (a == "--parts") parts = parseList(next());
            else if (a == "--threads") threads = parseList(next());
            else if (a == "--det-threads") det = parseList(next());
            else if (a == "--json") json = next();
            else if (a == "--etiket") etiket = next();
            else if (a == "--strict") strict = true;
            else if (a == "--raw") raw = true;
            else if (a == "--hex" || a == "--bcc" || a == "--box-mesh") {
                const auto d = parseList(next());
                if (d.size() != 3) throw Error(a + " NX,NY,NZ ister");
                inputs.emplace_back();
                Input& in = inputs.back();
                const double t0 = now();
                if (a == "--hex") { in.kind = "hex (Mesh'siz)"; makeHex(in, d[0], d[1], d[2]); in.name = "hex" + std::to_string(in.g.nCells()); }
                else if (a == "--bcc") { in.kind = "polihedral BCC (Mesh'siz)"; makeBcc(in, d[0], d[1], d[2]); in.name = "bcc" + std::to_string(in.g.nCells()); }
                else {
                    std::ostringstream sp;
                    sp << R"({"n":[)" << d[0] << "," << d[1] << "," << d[2]
                       << R"(],"min":[0,0,0],"max":[2,1.5,1],"faces":{"xmin":"inlet","xmax":"outlet"},"types":{"ymin":"wall","ymax":"wall"}})";
                    in.mesh = makeBoxMesh(Json::parse(sp.str()));
                    in.useMesh = true;
                    in.kind = "hex kutu (Mesh)";
                    in.name = "kutu" + std::to_string(in.mesh.nCells);
                }
                std::printf("[%s] üretim %.2f s\n", in.name.c_str(), now() - t0);
            } else if (a == "--polymesh") {
                inputs.emplace_back();
                Input& in = inputs.back();
                in.mesh = readPolyMesh(next());
                in.useMesh = true;
                in.kind = "polyMesh (Mesh)";
                in.name = etiket.empty() ? "polymesh" : etiket;
            } else throw Error("bilinmeyen argüman: " + a);
        }
        if (threads.empty()) threads = {1};
        for (Input& in : inputs) {
            runCase(in, parts, threads, det, strict, raw);
            in = Input();   // belleği bırak
        }
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::printf("\nSONUÇ: %s (%d kalan), tepe RSS %.0f MB\n", gFail == 0 ? "GEÇTİ" : "KALDI", gFail, peakMB());
    if (!json.empty()) {
        std::ofstream f(json);
        f << "{\"fail\":" << gFail << ",\"peakMB\":" << peakMB() << ",\"rows\":[" << gJson.str() << "\n]}\n";
    }
    return gFail == 0 ? 0 : 1;
}
