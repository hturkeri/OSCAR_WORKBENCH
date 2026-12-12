// OSCAR Private — OP-B1 test sürücüsü: bölgeli ön ayrıştırma (`--decompose N --regions bolgeler.json`).
// Ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ. Koşucu: tests/decomp_regions_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/decomp_regions_test_main.cpp $(ls src/*.cpp | grep -v main.cpp)
// Kipler:
//   bayt  --manifest M --merged D --parts N --out O [--method rcb|graph] [--threads T]
//         decomposeRegions(M) -> O/reg ; birleştirilmiş tek parça ağ D (tests/bolge_uret.py birlestir) ->
//         decompose(D, AYNI hücre->parça) + writeProcessorMeshes -> O/ref ; processor*/constant/polyMesh dosyaları BAYT
//         karşılaştırılır; ayrıca readProcessorMesh + computeGeometry + checkDecomposition(D) (hücre C/V bit aynı, yüz eşlemesi).
//   tek   --mesh D --parts N --out O [--method] [--threads]
//         tek örnekli (özdeş) manifest: --regions çıktısı = decomposePolyMesh (--decompose aracı) çıktısı (bayt; decomp.json hariç)
//   cozum --case C --reg R --ref Rref --parts N [--iters K]
//         ThreadWorld(N): ParContext::fromProcessorDir(R) ve (Rref) ile Solver::run K iterasyon; alanlar global hücre
//         numarasıyla BİT karşılaştırılır; seri (tek parça, vaka ağı) çözümle bağıl fark raporlanır.
//   rss   --manifest M --parts N --out O    |   rss-tek --mesh D --parts N --out O
//         yalnız ayrıştırma; sonunda VmHWM (Linux, kB) yazılır.
// Çıkış: 0 geçti, 1 kaldı, 2 kullanım.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "../src/io/case/case.hpp"
#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/parallel/decomposition/decomp_regions.hpp"
#include "../src/apps/utilities/decompose/decomp_tool.hpp"
#include "../src/parallel/context/parctx.hpp"
#include "../src/io/mesh/polymesh_io.hpp"
#include "../src/solvers/simple/solver.hpp"

using namespace oscar;
namespace fs = std::filesystem;

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }

long vmHWM() {
    std::ifstream f("/proc/self/status");
    std::string line;
    while (std::getline(f, line))
        if (line.compare(0, 6, "VmHWM:") == 0) return std::atol(line.c_str() + 6);
    return -1;
}

std::string readAll(const std::string& p) {
    std::ifstream f(p, std::ios::binary);
    std::stringstream ss;
    ss << f.rdbuf();
    return ss.str();
}

// root altındaki processor*/constant/polyMesh dosyalarını bayt karşılaştırır; döner: farklı dosya sayısı
int compareRoots(const std::string& a, const std::string& b, int P, long long& nFiles, long long& nBytes) {
    int bad = 0;
    for (int r = 0; r < P; ++r) {
        const std::string da = processorDir(a, r) + "/constant/polyMesh", db = processorDir(b, r) + "/constant/polyMesh";
        std::vector<std::string> names;
        std::error_code ec;
        for (const auto& e : fs::directory_iterator(db, ec)) names.push_back(e.path().filename().string());
        std::vector<std::string> namesA;
        for (const auto& e : fs::directory_iterator(da, ec)) namesA.push_back(e.path().filename().string());
        std::sort(names.begin(), names.end());
        std::sort(namesA.begin(), namesA.end());
        if (names != namesA) {
            std::printf("  FARK: processor%d dosya kümesi farklı\n", r);
            ++bad;
        }
        for (const auto& n : names) {
            const std::string x = readAll(da + "/" + n), y = readAll(db + "/" + n);
            ++nFiles;
            nBytes += static_cast<long long>(y.size());
            if (x != y) {
                if (bad < 10) std::printf("  FARK: processor%d/constant/polyMesh/%s (%zu / %zu bayt)\n", r, n.c_str(), x.size(), y.size());
                ++bad;
            }
        }
    }
    return bad;
}

struct Args {
    std::map<std::string, std::string> kv;
    std::string get(const std::string& k, const std::string& d = "") const {
        auto it = kv.find(k);
        return it == kv.end() ? d : it->second;
    }
};

RegionsDecomposeOptions regOpts(const Args& a) {
    RegionsDecomposeOptions o;
    o.nParts = std::atoi(a.get("--parts", "0").c_str());
    o.method = partMethodFromString(a.get("--method", "rcb"));
    o.nThreads = std::atoi(a.get("--threads", "0").c_str());
    o.verbose = a.get("--quiet", "0") == "0";
    return o;
}

int modeBayt(const Args& a) {
    const std::string out = a.get("--out");
    RegionsDecomposeOptions o = regOpts(a);
    std::vector<int> part;
    o.cellPartOut = &part;
    const RegionsManifest man = readRegionsManifest(a.get("--manifest"));
    const std::string reg = out + "/reg", ref = out + "/ref";
    fs::create_directories(reg);
    fs::create_directories(ref);
    const RegionsDecomposeReport rep = decomposeRegions(man, reg, o);
    Mesh g = readPolyMesh(a.get("--merged"));
    int fail = 0;
    if (g.nCells != rep.nCells || g.nFaces() != rep.nFaces || g.nInternalFaces() != rep.nInternalFaces ||
        label(g.points.size()) != rep.nPoints || int(g.patches.size()) != rep.nPatches) {
        std::printf("  FARK: global sayılar (hücre %lld/%lld yüz %lld/%lld iç %lld/%lld nokta %lld/%lld yama %d/%d)\n",
                    (long long)g.nCells, rep.nCells, (long long)g.nFaces(), rep.nFaces, (long long)g.nInternalFaces(),
                    rep.nInternalFaces, (long long)g.points.size(), rep.nPoints, int(g.patches.size()), rep.nPatches);
        ++fail;
    }
    {
        const std::vector<SubMesh> subs = decompose(g, part, o.nParts);
        writeProcessorMeshes(subs, ref);
    }
    long long nf = 0, nb = 0;
    const int bad = compareRoots(reg, ref, o.nParts, nf, nb);
    std::printf("BAYT %s: %lld dosya, %lld bayt, farklı %d  (hücre %lld, parça %d, örnek %zu)\n", bad ? "FARKLI" : "AYNI", nf,
                nb, bad, rep.nCells, o.nParts, rep.instances.size());
    fail += bad;
    // eşdeğerlik denetimi: okunan parçalar global ağla (C/V bit, yüz eşlemesi, arayüz Sf/Cf)
    g.computeGeometry();
    std::vector<SubMesh> rs;
    for (int r = 0; r < o.nParts; ++r) {
        rs.push_back(readProcessorMesh(reg, r, o.nParts));
        rs.back().mesh.computeGeometry();
    }
    // nbrCells dosyada yok (decomp.hpp): karşı tarafın faceCells'i ile doldurulur (tek süreç)
    for (auto& s : rs)
        for (auto& pp : s.procPatches)
            for (const auto& q : rs[z(pp.nbrRank)].procPatches)
                if (q.nbrRank == s.rank) pp.nbrCells = q.faceCells;
    const DecompCheck dc = checkDecomposition(g, rs, 1e-12);
    double maxCV = 0;
    long long cvBits = 0;
    for (const auto& s : rs)
        for (label c = 0; c < s.mesh.nCells; ++c) {
            const label gc = s.cellMap[z(c)];
            if (std::memcmp(&s.mesh.V[z(c)], &g.V[z(gc)], sizeof(double)) != 0 ||
                std::memcmp(&s.mesh.C[z(c)], &g.C[z(gc)], sizeof(Vec3)) != 0)
                ++cvBits;
            maxCV = std::max(maxCV, std::fabs(s.mesh.V[z(c)] - g.V[z(gc)]) / std::fabs(g.V[z(gc)]));
        }
    std::printf("DENETIM checkDecomposition %s (hata %zu), C/V bit farklı hücre %lld, arayüz yüzü %lld, maks |Sf_a+Sf_b|/|Sf| %.3g\n",
                dc.ok ? "OK" : "KALDI", dc.errors.size(), cvBits, (long long)dc.nInterfaceFaces, dc.maxProcSfErr);
    for (size_t i = 0; i < dc.errors.size() && i < 5; ++i) std::printf("   %s\n", dc.errors[i].c_str());
    if (!dc.ok || cvBits) ++fail;
    for (const auto& q : rep.interfaces)
        std::printf("  arayüz %s: %lld yüz, bit-aynı olmayan nokta çifti %lld, maks bağıl sapma %.3g\n", q.id.c_str(),
                    q.nFaces, q.nPointPairsNotBitIdentical, q.maxPointDistRel);
    return fail ? 1 : 0;
}

int modeTek(const Args& a) {
    const std::string out = a.get("--out"), mesh = a.get("--mesh");
    fs::create_directories(out + "/reg");
    fs::create_directories(out + "/dec");
    {
        std::ofstream f(out + "/tek.json");
        f << "{\"schema\": \"oscar-private-regions/1\", \"instances\": [{\"name\": \"tek\", \"path\": \""
          << fs::absolute(mesh).generic_string() << "\"}]}\n";
    }
    RegionsDecomposeOptions o = regOpts(a);
    std::vector<int> pr, pd;
    o.cellPartOut = &pr;
    decomposeRegions(readRegionsManifest(out + "/tek.json"), out + "/reg", o);
    DecomposeToolOptions d;
    d.nParts = o.nParts;
    d.method = o.method;
    d.nThreads = o.nThreads;
    d.verbose = false;
    d.cellRankOut = &pd;
    decomposePolyMesh(mesh, out + "/dec", d);
    long long nf = 0, nb = 0;
    const int bad = compareRoots(out + "/reg", out + "/dec", o.nParts, nf, nb);
    const bool samePart = pr == pd;
    std::printf("TEK %s: --regions (1 örnek) = --decompose: %lld dosya, %lld bayt, farklı %d; hücre->parça aynı: %s\n",
                (bad || !samePart) ? "FARKLI" : "AYNI", nf, nb, bad, samePart ? "evet" : "HAYIR");
    return (bad || !samePart) ? 1 : 0;
}

int modeCozum(const Args& a) {
    const int P = std::atoi(a.get("--parts", "0").c_str());
    const int iters = std::atoi(a.get("--iters", "30").c_str());
    const std::string caseFile = a.get("--case");
    CaseSpec cs0 = CaseSpec::load(caseFile);
    cs0.ctl.iterations = iters;
    cs0.ctl.logInterval = 1000000;
    const Mesh gMesh = cs0.loadMesh();   // tek parça (birleştirilmiş) ağ: sınır koşulu eşlemesi + seri referans
    {
        std::vector<std::string> wrn;
        cs0.bind(gMesh, wrn);
    }
    std::vector<std::vector<double>> res(2);
    std::vector<int> itDone(2, 0);
    long long nC = 0;
    for (int k = 0; k < 2; ++k) {
        const std::string root = k == 0 ? a.get("--reg") : a.get("--ref");
        ThreadWorld w(P);
        std::vector<std::vector<double>> loc(z(P));
        std::vector<std::vector<label>> cm(z(P));
        w.run([&](Comm& c) {
            std::unique_ptr<ParContext> X = ParContext::fromProcessorDir(c, root);
            CaseSpec cs = cs0;
            Solver S(X->mesh(), cs, X.get());
            S.run(nullptr);
            auto& v = loc[z(c.rank())];
            for (label i = 0; i < X->nCells(); ++i) {
                v.push_back(S.U[z(i)].x);
                v.push_back(S.U[z(i)].y);
                v.push_back(S.U[z(i)].z);
                v.push_back(S.p[z(i)]);
            }
            cm[z(c.rank())] = X->cellMap();
            if (c.rank() == 0) itDone[z(k)] = S.iterationsDone();
        });
        nC = 0;
        for (auto& m : cm) nC += static_cast<long long>(m.size());
        res[z(k)].assign(z(nC) * 4, 0.0);
        for (int r = 0; r < P; ++r)
            for (size_t i = 0; i < cm[z(r)].size(); ++i)
                for (int q = 0; q < 4; ++q) res[z(k)][z(cm[z(r)][i]) * 4 + z(q)] = loc[z(r)][i * 4 + z(q)];
    }
    const bool same = std::memcmp(res[0].data(), res[1].data(), res[0].size() * sizeof(double)) == 0;
    // seri (tek parça; vaka dosyasının ağı) ile bağıl fark (D3: yalnız tolerans)
    double du = 0, dp = 0, mu = 0, mp = 0;
    {
        CaseSpec cs = cs0;
        const Mesh& g = gMesh;
        if (g.nCells == nC) {
            Solver S(g, cs);
            S.run(nullptr);
            for (label i = 0; i < g.nCells; ++i) {
                for (int q = 0; q < 3; ++q) {
                    du = std::max(du, std::fabs(res[0][z(i) * 4 + z(q)] - S.U[z(i)][q]));
                    mu = std::max(mu, std::fabs(S.U[z(i)][q]));
                }
                dp = std::max(dp, std::fabs(res[0][z(i) * 4 + 3] - S.p[z(i)]));
                mp = std::max(mp, std::fabs(S.p[z(i)]));
            }
        } else {
            du = dp = -1;
        }
    }
    std::printf("COZUM %s: P=%d, %d iterasyon (reg %d / ref %d), U,p bit aynı (bölgeli = tek parça ayrıştırma): %s; "
                "seriye bağıl fark U %.3g p %.3g\n",
                same && itDone[0] == itDone[1] ? "AYNI" : "FARKLI", P, iters, itDone[0], itDone[1], same ? "evet" : "HAYIR",
                mu > 0 ? du / mu : du, mp > 0 ? dp / mp : dp);
    return same && itDone[0] == itDone[1] ? 0 : 1;
}

int modeRss(const Args& a, bool tek) {
    const std::string out = a.get("--out");
    fs::create_directories(out);
    const auto t0 = std::chrono::steady_clock::now();
    long long nC = 0;
    if (tek) {
        DecomposeToolOptions d;
        d.nParts = std::atoi(a.get("--parts", "0").c_str());
        d.nThreads = std::atoi(a.get("--threads", "0").c_str());
        d.verbose = false;
        nC = decomposePolyMesh(a.get("--mesh"), out, d).nCells;
    } else {
        RegionsDecomposeOptions o = regOpts(a);
        o.verbose = false;
        nC = decomposeRegions(readRegionsManifest(a.get("--manifest")), out, o).nCells;
    }
    const double t = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::printf("RSS %s hücre %lld VmHWM_kB %ld süre_s %.2f\n", tek ? "tek" : "bolgeli", nC, vmHWM(), t);
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        std::printf("kullanım: decomp_regions_test bayt|tek|cozum|rss|rss-tek --anahtar değer ...\n");
        return 2;
    }
    const std::string mode = argv[1];
    Args a;
    for (int i = 2; i + 1 < argc; i += 2) a.kv[argv[i]] = argv[i + 1];
    try {
        if (mode == "bayt") return modeBayt(a);
        if (mode == "tek") return modeTek(a);
        if (mode == "cozum") return modeCozum(a);
        if (mode == "rss") return modeRss(a, false);
        if (mode == "rss-tek") return modeRss(a, true);
    } catch (const std::exception& e) {
        std::printf("HATA: %s\n", e.what());
        return 1;
    }
    std::printf("bilinmeyen kip: %s\n", mode.c_str());
    return 2;
}
