// OSCAR Private — İP-8d2 test sürücüsü: ön ayrıştırma aracı (decomp_tool) eşdeğerliği ve doğrulaması.
// (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ; src/*.cpp'nin main.cpp dışındakilerle derlenir — bkz. tests/decomp_tool_testi.sh)
// Kullanım: decomp_tool_test --out <dizin> [--mesh ad=<polyMesh>]... [--case ad=<vaka.json>]... [--parts 2,4,8,64]
//                            [--methods rcb,graph] [--threads 1,2,4] [--json <dosya>]
//   Her ağ x parça sayısı x yöntem için:
//   A) Araç (decomposePolyMesh / decomposeCase) -> <out>/<ad>_P<n>_<yöntem>_T<t>/processor<K> + decomp.json.
//   B) Aynı ağ readPolyMesh (ya da CaseSpec::loadMesh) ile belleğe; approxCellCentres + buildCompactCellGraph + partition
//      (aynı seçenekler) -> hücre->parça ataması araçla AYNI olmalı (merkezler bit aynı).
//   C) decompose() + writeProcessorMeshes (aracın atamasıyla) -> <..>_ref; iki ağaçtaki TÜM dosyalar BAYT AYNI.
//   D) readProcessorMesh(K) (her parça) + nbrCells karşı taraftan; computeGeometry; syncProcFaceGeometry (tek süreç)
//      sıfır fark; checkDecomposition (her hücre tam bir parçada, yüz eşleşmeleri, hacim/alan, Cf/Sf) GEÇER.
//   E) Farklı iş parçacığı sayıları (T listesi): processor ağaçları + decomp.json BAYT AYNI.
//   F) Hata yolları: mevcut processor dizini, kesik faces, aralık dışı sahip, bozuk boundary -> anlaşılır Error.
#include <chrono>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <sstream>

#include "../src/io/case/case.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/apps/utilities/decompose/decomp_tool.hpp"
#include "../src/parallel/decomposition/partition.hpp"
#include "../src/io/mesh/polymesh_io.hpp"

using namespace oscar;
namespace fs = std::filesystem;

namespace {

int gFail = 0, gPass = 0;
std::ostringstream gJson;
bool gFirstJson = true;

void check(bool ok, const std::string& what) {
    if (ok) ++gPass;
    else {
        ++gFail;
        std::printf("  [HATA] %s\n", what.c_str());
    }
}
void jsonRow(const std::string& obj) {
    gJson << (gFirstJson ? "\n  " : ",\n  ") << obj;
    gFirstJson = false;
}
double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
std::vector<std::string> split(const std::string& s) {
    std::vector<std::string> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(t);
    return v;
}
inline size_t z(label i) { return static_cast<size_t>(i); }

std::string readAll(const fs::path& p) {
    std::ifstream f(p, std::ios::binary);
    std::stringstream ss;
    ss << f.rdbuf();
    return ss.str();
}

// a ve b ağaçlarındaki dosyalar (göreli yol) birebir aynı mı; farkları say
int compareTrees(const fs::path& a, const fs::path& b, int& nFiles, bool withDecompJson) {
    std::map<std::string, fs::path> fa, fb;
    for (auto& e : fs::recursive_directory_iterator(a))
        if (e.is_regular_file()) fa[fs::relative(e.path(), a).generic_string()] = e.path();
    for (auto& e : fs::recursive_directory_iterator(b))
        if (e.is_regular_file()) fb[fs::relative(e.path(), b).generic_string()] = e.path();
    auto keep = [&](std::map<std::string, fs::path>& m) {
        for (auto it = m.begin(); it != m.end();) {
            const bool proc = it->first.rfind("processor", 0) == 0;
            if (proc || (withDecompJson && it->first == "decomp.json")) ++it;
            else it = m.erase(it);
        }
    };
    keep(fa);
    keep(fb);
    int diff = 0;
    nFiles = int(fa.size());
    for (auto& kv : fa) {
        auto it = fb.find(kv.first);
        if (it == fb.end()) {
            if (diff < 5) std::printf("    yalnız %s: %s\n", a.string().c_str(), kv.first.c_str());
            ++diff;
            continue;
        }
        if (readAll(kv.second) != readAll(it->second)) {
            if (diff < 5) std::printf("    içerik farklı: %s\n", kv.first.c_str());
            ++diff;
        }
    }
    for (auto& kv : fb)
        if (!fa.count(kv.first)) {
            if (diff < 5) std::printf("    yalnız %s: %s\n", b.string().c_str(), kv.first.c_str());
            ++diff;
        }
    return diff;
}

struct Source {
    std::string name, path;
    bool isCase = false;
};

Mesh loadGlobal(const Source& s) {
    if (s.isCase) {
        CaseSpec cs = CaseSpec::load(s.path);
        Mesh m = cs.loadMesh();   // ölçek + geometri
        return m;
    }
    Mesh m = readPolyMesh(s.path);
    m.computeGeometry();
    return m;
}

// aracın kökü: polyMesh için outDir (decomposePolyMesh), vaka için vaka dosyasının dizini (kopya vaka yazılır)
DecomposeToolReport runTool(const Source& s, const std::string& outDir, const DecomposeToolOptions& opt) {
    if (!s.isCase) return decomposePolyMesh(s.path, outDir, opt);
    // vakayı outDir'e kopyala (kutu ağı: kök = vaka dosyasının dizini)
    fs::create_directories(outDir);
    const std::string vj = outDir + "/vaka.json";
    fs::copy_file(s.path, vj, fs::copy_options::overwrite_existing);
    return decomposeCase(vj, opt);
}

void runOne(const Source& s, const Mesh& g, int P, PartMethod method, const std::vector<int>& threads,
            const std::string& out) {
    const std::string tag = s.name + "_P" + std::to_string(P) + "_" + partMethodName(method);
    std::printf("== %s (%lld hücre)\n", tag.c_str(), (long long)g.nCells);
    const std::string d1 = out + "/" + tag + "_T" + std::to_string(threads[0]);
    DecomposeToolOptions opt;
    opt.nParts = P;
    opt.method = method;
    opt.nThreads = threads[0];
    opt.verbose = false;
    opt.toolVersion = "test";
    std::vector<int> partTool;
    opt.cellRankOut = &partTool;
    double t0 = now();
    DecomposeToolReport rep;
    try {
        rep = runTool(s, d1, opt);
    } catch (const std::exception& e) {
        check(false, tag + ": araç hatası: " + e.what());
        return;
    }
    const double tTool = now() - t0;
    // B) bellek içi bölümleme
    PartOptions po;
    po.nThreads = threads[0];
    // aracın merkezi: yaklaşık merkez (yüz nokta ortalamalarının ortalaması); g.C (gerçek merkez) dolu olduğundan
    // topoloji kopyasıyla hesaplanır
    std::vector<Vec3> c;
    {
        Mesh t;
        t.points = g.points;
        t.faceOffsets = g.faceOffsets;
        t.faceConn = g.faceConn;
        t.owner = g.owner;
        t.neighbour = g.neighbour;
        t.nCells = g.nCells;
        c = approxCellCentres(t);
    }
    const CompactCellGraph cg = buildCompactCellGraph(g, threads[0]);
    const std::vector<int> partMem = partition(c, cg, P, method, po);
    check(partMem == partTool, tag + ": bellek içi partition ataması araçla aynı değil");
    // C) referans yazım
    const std::string dr = out + "/" + tag + "_ref";
    t0 = now();
    std::vector<SubMesh> subs = decompose(g, partTool, P);
    writeProcessorMeshes(subs, dr);
    const double tRef = now() - t0;
    subs.clear();
    const std::string& root1 = d1;
    int nFiles = 0;
    const int nd = compareTrees(root1, dr, nFiles, false);
    check(nd == 0, tag + ": araç ve decompose()+writeProcessorMeshes dosyaları farklı (" + std::to_string(nd) + ")");
    // D) okuma + doğrulama
    std::vector<SubMesh> rs;
    bool readOk = true;
    try {
        for (int k = 0; k < P; ++k) rs.push_back(readProcessorMesh(root1, k, P));
    } catch (const std::exception& e) {
        readOk = false;
        check(false, tag + ": readProcessorMesh: " + e.what());
    }
    label nSync = -1;
    double volErr = -1;
    bool decOk = false;
    if (readOk) {
        for (auto& sm : rs)
            for (auto& pp : sm.procPatches) {
                const SubMesh& o = rs[z(pp.nbrRank)];
                for (auto& q : o.procPatches)
                    if (q.nbrRank == sm.rank) pp.nbrCells = q.faceCells;
            }
        for (auto& sm : rs) sm.mesh.computeGeometry();
        try {
            nSync = syncProcFaceGeometry(rs);
        } catch (const std::exception& e) {
            check(false, tag + ": syncProcFaceGeometry: " + e.what());
        }
        const DecompCheck dc = checkDecomposition(g, rs);
        decOk = dc.ok;
        volErr = dc.volumeRelErr;
        check(dc.ok, tag + ": checkDecomposition: " + (dc.errors.empty() ? std::string("?") : dc.errors[0]));
        check(dc.nProcFacesTotal == 2 * rep.stats.nCutFaces, tag + ": işlemci yüzü sayısı != 2 x kesik yüz (PartStats)");
    }
    rs.clear();
    // E) iş parçacığı bağımsızlığı (decomp.json dahil)
    std::string thr = "[";
    for (size_t i = 1; i < threads.size(); ++i) {
        const std::string dt = out + "/" + tag + "_T" + std::to_string(threads[i]);
        DecomposeToolOptions o2 = opt;
        o2.nThreads = threads[i];
        o2.cellRankOut = nullptr;
        try {
            runTool(s, dt, o2);
            int nf = 0;
            const int ndt = compareTrees(root1, dt, nf, !s.isCase);   // kutu vakasında kaynak yolu dizine göre değişir
            check(ndt == 0, tag + ": T=" + std::to_string(threads[0]) + " ile T=" + std::to_string(threads[i]) +
                                " çıktıları farklı (" + std::to_string(ndt) + ")");
            thr += std::string(thr.size() > 1 ? "," : "") + std::to_string(threads[i]);
        } catch (const std::exception& e) {
            check(false, tag + ": T=" + std::to_string(threads[i]) + ": " + e.what());
        }
    }
    thr += "]";
    std::printf("  dosya %d bayt aynı=%s, atama aynı=%s, işlemci yüzü doğrulanan %lld, checkDecomposition %s (hacim bağıl "
                "%.2e), T%s aynı; araç %.2f s, bellek içi %.2f s\n",
                nFiles, nd == 0 ? "evet" : "HAYIR", partMem == partTool ? "evet" : "HAYIR", (long long)nSync,
                decOk ? "GEÇTİ" : "KALDI", volErr, thr.c_str(), tTool, tRef);
    std::ostringstream js;
    js << "{\"case\":\"" << tag << "\",\"cells\":" << g.nCells << ",\"files\":" << nFiles << ",\"bytesIdentical\":"
       << (nd == 0 ? "true" : "false") << ",\"partitionIdentical\":" << (partMem == partTool ? "true" : "false")
       << ",\"procFacesSynced\":" << nSync << ",\"checkDecomposition\":" << (decOk ? "true" : "false")
       << ",\"imbalance\":" << rep.stats.imbalance << ",\"nCutFaces\":" << rep.stats.nCutFaces << ",\"threadsIdentical\":\""
       << thr << "\",\"toolSeconds\":" << tTool << "}";
    jsonRow(js.str());
}

// G) girdi biçimi çeşitleri: aynı ağ label=64 ikili, ascii (17 basamak, faceList) ve 64 bit çalışma dizileriyle
//    -> processor dosyaları özgün ikili girdinin araç çıktısıyla BAYT AYNI (aynı P, yöntem RCB)
void formatVariants(const std::string& polyMesh, const std::string& out, int P) {
    std::printf("== girdi biçimi çeşitleri (P=%d)\n", P);
    DecomposeToolOptions opt;
    opt.nParts = P;
    opt.verbose = false;
    opt.nThreads = 2;
    const std::string base = out + "/bicim_taban";
    decomposePolyMesh(polyMesh, base, opt);
    Mesh m = readPolyMesh(polyMesh);
    struct V { const char* name; bool binary; int bits; bool force64; };
    for (const V& v : {V{"label64", true, 64, false}, V{"ascii", false, 64, false}, V{"index64", true, 32, true}}) {
        const std::string pm = out + "/bicim_" + v.name + "_ag/constant/polyMesh";
        fs::create_directories(pm);
        PolyMeshWriteOptions wo;
        wo.binary = v.binary;
        wo.labelBits = v.bits;
        wo.asciiPrecision = 17;
        writePolyMesh(m, pm, wo);
        DecomposeToolOptions o = opt;
        o.forceIndex64 = v.force64;
        const std::string d = out + "/bicim_" + v.name;
        try {
            const DecomposeToolReport r = decomposePolyMesh(pm, d, o);
            int nf = 0;
            const int nd = compareTrees(base, d, nf, false);
            check(nd == 0, std::string("biçim ") + v.name + ": processor dosyaları ikili label=32 girdiyle farklı (" +
                               std::to_string(nd) + ")");
            std::printf("  %-8s girdi (%s, indis %d bit): %d dosya bayt aynı=%s\n", v.name, r.streamed ? "akışlı" : "readPolyMesh",
                        r.indexBits, nf, nd == 0 ? "evet" : "HAYIR");
        } catch (const std::exception& e) {
            check(false, std::string("biçim ") + v.name + ": " + e.what());
        }
    }
}

// F) hata yolları
void errorPaths(const std::string& polyMesh, const std::string& out) {
    std::printf("== hata yolları\n");
    auto expectError = [&](const std::string& what, auto&& fn, const std::string& key) {
        try {
            fn();
            check(false, what + ": hata bekleniyordu");
        } catch (const Error& e) {
            const std::string m = e.what();
            const bool ok = m.find(key) != std::string::npos;
            check(ok, what + ": ileti '" + key + "' içermiyor: " + m);
            std::printf("  %-44s -> %s\n", what.c_str(), m.substr(0, 150).c_str());
        }
    };
    DecomposeToolOptions opt;
    opt.nParts = 2;
    opt.verbose = false;
    // mevcut processor dizini
    const std::string d = out + "/hata_mevcut";
    fs::create_directories(d + "/processor0");
    expectError("mevcut processor dizini", [&] { decomposePolyMesh(polyMesh, d, opt); }, "processor dizinleri var");
    // bozuk ağ kopyaları
    auto copyMesh = [&](const std::string& name) {
        const std::string pm = out + "/" + name + "/constant/polyMesh";
        fs::create_directories(pm);
        for (const char* f : {"points", "faces", "owner", "neighbour", "boundary"})
            fs::copy_file(polyMesh + "/" + f, pm + "/" + f, fs::copy_options::overwrite_existing);
        return pm;
    };
    {
        const std::string pm = copyMesh("hata_kesik");
        const std::string b = readAll(pm + "/faces");
        std::ofstream(pm + "/faces", std::ios::binary).write(b.data(), std::streamsize(b.size() / 2));
        expectError("faces yarıya kesik", [&] { decomposePolyMesh(pm, out + "/hata_kesik_o", opt); }, "faces");
    }
    {
        const std::string pm = copyMesh("hata_sahip");
        std::string b = readAll(pm + "/owner");
        // ikili listenin ilk öğesini (label=32) çok büyük bir hücre numarası yap -> komşu <= sahip ya da aralık dışı
        const size_t p = b.find('(', b.find("}")) + 1;
        const std::int32_t big = -5;
        std::memcpy(&b[p], &big, 4);
        std::ofstream(pm + "/owner", std::ios::binary).write(b.data(), std::streamsize(b.size()));
        expectError("negatif sahip hücre", [&] { decomposePolyMesh(pm, out + "/hata_sahip_o", opt); }, "ağ:");
    }
    {
        const std::string pm = copyMesh("hata_yama");
        std::string b = readAll(pm + "/boundary");
        const size_t p = b.find("startFace");
        if (p != std::string::npos) b.insert(b.find_first_of("0123456789", p), "1");
        std::ofstream(pm + "/boundary", std::ios::binary).write(b.data(), std::streamsize(b.size()));
        expectError("yama başlangıcı sıralı değil", [&] { decomposePolyMesh(pm, out + "/hata_yama_o", opt); }, "yama");
    }
    {
        const std::string pm = copyMesh("hata_eksik");
        fs::remove(pm + "/neighbour");
        expectError("neighbour dosyası yok", [&] { decomposePolyMesh(pm, out + "/hata_eksik_o", opt); }, "neighbour");
    }
    {
        DecomposeToolOptions o = opt;
        o.nParts = 1 << 30;
        expectError("parça sayısı > hücre sayısı", [&] { decomposePolyMesh(polyMesh, out + "/hata_np_o", o); }, "parça sayısı");
    }
}

}  // namespace

int main(int argc, char** argv) {
    std::string out, jsonOut;
    std::vector<Source> srcs;
    std::vector<int> parts = {2, 4, 8, 64}, threads = {1, 2, 4};
    std::vector<PartMethod> methods = {PartMethod::RCB};
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto nxt = [&]() -> std::string {
            if (i + 1 >= argc) {
                std::printf("eksik değer: %s\n", a.c_str());
                std::exit(2);
            }
            return argv[++i];
        };
        if (a == "--out") out = nxt();
        else if (a == "--json") jsonOut = nxt();
        else if (a == "--mesh" || a == "--case") {
            const std::string v = nxt();
            const size_t e = v.find('=');
            if (e == std::string::npos) {
                std::printf("%s ad=yol bekler\n", a.c_str());
                return 2;
            }
            srcs.push_back({v.substr(0, e), v.substr(e + 1), a == "--case"});
        } else if (a == "--parts") {
            parts.clear();
            for (auto& t : split(nxt())) parts.push_back(std::stoi(t));
        } else if (a == "--threads") {
            threads.clear();
            for (auto& t : split(nxt())) threads.push_back(std::stoi(t));
        } else if (a == "--methods") {
            methods.clear();
            for (auto& t : split(nxt())) methods.push_back(partMethodFromString(t));
        } else {
            std::printf("bilinmeyen argüman: %s\n", a.c_str());
            return 2;
        }
    }
    if (out.empty() || srcs.empty() || threads.empty()) {
        std::printf("kullanım: decomp_tool_test --out D --mesh ad=polyMesh [--case ad=vaka.json] [--parts ..]\n");
        return 2;
    }
    fs::create_directories(out);
    std::string firstPoly;
    for (const Source& s : srcs) {
        if (!s.isCase && firstPoly.empty()) firstPoly = s.path;
        Mesh g;
        try {
            g = loadGlobal(s);
        } catch (const std::exception& e) {
            check(false, s.name + ": ağ okunamadı: " + e.what());
            continue;
        }
        for (PartMethod m : methods)
            for (int P : parts) {
                if (label(P) > g.nCells) continue;
                runOne(s, g, P, m, threads, out);
            }
    }
    if (!firstPoly.empty()) {
        // polyMesh dizinine çöz (resolveMeshDir ile aynı adaylar)
        std::string pm = firstPoly;
        for (const std::string& c : {firstPoly, firstPoly + "/polyMesh", firstPoly + "/constant/polyMesh"})
            if (fs::exists(c + "/faces")) {
                pm = c;
                break;
            }
        formatVariants(pm, out, 4);
        errorPaths(pm, out);
    }
    std::printf("\nSONUÇ: %d denetim geçti, %d kaldı\n", gPass, gFail);
    if (!jsonOut.empty()) {
        std::ofstream f(jsonOut);
        f << "{\"pass\":" << gPass << ",\"fail\":" << gFail << ",\"rows\":[" << gJson.str() << "\n]}\n";
    }
    return gFail == 0 ? 0 : 1;
}
