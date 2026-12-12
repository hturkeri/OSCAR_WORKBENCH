// OSCAR Private — İP-8o1 test sürücüsü: küme kipi parça başına alan çıktısı (processor<K>/<N>/) + --reconstruct + VTU/PVTU.
// Ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ. Koşucu: tests/par_cikti_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_cikti_main.cpp $(ls src/*.cpp | grep -v main.cpp) -o par_cikti_test
// Kullanım: par_cikti_test --out <dizin> [--catal <polyMesh>] [--parts 2,3,4,8] [--tcp-parts 2] [--json f]
//
// Yöntem: alanları global hücre / sınır yüzü / yüz numarasının belirlenimli fonksiyonu olan bir durum (SolverState) kurulur.
//   * SERİ referans: Solver(GatheredTag) + adoptState + writeFoamFields -> <ser>/<N>/ (tek parça).
//   * PARÇA BAŞINA: ağ decompose + writeProcessorMeshes + kökte global constant/polyMesh; her rank ParContext::fromProcessorDir,
//     yerel Solver + adoptState (aynı durumun yerel dilimi) + writeFoamFields -> <kök>/processor<K>/<N>/ (ThreadWorld / TCP).
//   * reconstructFields -> <kök>/<N>/ ; seri referansla BAYT karşılaştırması (ascii ve ikili).
//   * işlemci yaması değerleri: global ağın w * sahip + (1-w) * komşu formülüyle (bit/1e-14) doğrulanır.
//   * VTU: writeVtuParallel -> result_<K>.vtu + result.pvtu (+ boundary_<K>.vtp, boundary.pvtp) (açılışı python tarafı doğrular).
//   * keep: eski zaman dizinleri yalnız çözücünün yazdıkları kadar budanır (işaretsiz dizinlere dokunulmaz).
//   * negatif: bir rank yazamazsa TÜM rank'lar Error alır (kilitlenme yok).
// Sonuç: <out>/manifest.json (python denetimleri: pyvista POpenFOAMReader decomposed, OpenFOAM reconstructPar, pvtu).
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <sstream>
#include <thread>

#include "../src/io/case/case.hpp"
#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/communication/comm_tcp.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/io/output/foam_output.hpp"
#include "../src/io/output/output.hpp"
#include "../src/parallel/context/parctx.hpp"
#include "../src/parallel/decomposition/partition.hpp"
#include "../src/io/mesh/polymesh_io.hpp"
#include "../src/apps/utilities/reconstruct/reconstruct.hpp"
#include "../src/solvers/simple/solver.hpp"

using namespace oscar;
namespace fs = std::filesystem;

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }
double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
std::vector<int> parseList(const std::string& s) {
    std::vector<int> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoi(t));
    return v;
}

constexpr int kN = 7;   // yazılan zaman (iterasyon sayısı)

struct Setup {
    std::string name;
    CaseSpec cs;
    Mesh g;
    SolverState gs;
};

double fv(double id, double a, double b, double c) { return a + b * std::sin(0.31 * id + c); }

SolverState makeState(const Mesh& g, const CaseSpec& cs) {
    SolverState s;
    const label nC = g.nCells, nI = g.nInternalFaces(), nF = g.nFaces(), nB = nF - nI;
    s.U.resize(z(nC)); s.p.resize(z(nC)); s.T.resize(z(nC)); s.k.resize(z(nC)); s.omega.resize(z(nC));
    s.mut.resize(z(nC)); s.yWall.resize(z(nC));
    for (label c = 0; c < nC; ++c) {
        const double id = double(c);
        s.U[z(c)] = Vec3(fv(id, 2.0, 0.9, 1.0), fv(id, 1.0, 0.5, 2.0), fv(id, 0.7, 0.3, 3.0));
        s.p[z(c)] = fv(id, 50.0, 20.0, 0.5);
        s.T[z(c)] = fv(id, 340.0, 40.0, 1.5);
        s.k[z(c)] = fv(id, 0.5, 0.2, 2.5);
        s.omega[z(c)] = fv(id, 120.0, 50.0, 3.5);
        s.mut[z(c)] = 1e-3 * fv(id, 2.0, 0.8, 4.5);
        s.yWall[z(c)] = 1e-3 * fv(id, 2.0, 0.5, 5.5);
    }
    s.Ub.resize(z(nB)); s.pb.resize(z(nB)); s.Tb.resize(z(nB)); s.qWall.resize(z(nB)); s.kb.resize(z(nB));
    s.omegab.resize(z(nB)); s.mutb.resize(z(nB)); s.yPlusb.resize(z(nB));
    for (label b = 0; b < nB; ++b) {
        const double id = double(b) + 0.5;
        s.Ub[z(b)] = Vec3(fv(id, 1.8, 0.8, 0.3), fv(id, 0.9, 0.4, 1.3), fv(id, 0.6, 0.2, 2.3));
        s.pb[z(b)] = fv(id, 45.0, 15.0, 0.9);
        s.Tb[z(b)] = fv(id, 330.0, 30.0, 1.9);
        s.qWall[z(b)] = 1e3 * fv(id, 2.0, 0.7, 2.9);
        s.kb[z(b)] = fv(id, 0.4, 0.15, 3.9);
        s.omegab[z(b)] = fv(id, 110.0, 40.0, 4.9);
        s.mutb[z(b)] = 1e-3 * fv(id, 2.0, 0.6, 5.9);
        s.yPlusb[z(b)] = fv(id, 30.0, 10.0, 6.9);
    }
    s.phi.resize(z(nF));
    for (label f = 0; f < nF; ++f) s.phi[z(f)] = fv(double(f), 1.0, 0.3, 0.7) * 1e-2;
    s.iterations = kN;
    (void)cs;
    return s;
}

// global durumun yerel dilimi (yalnız cellMap / faceMap eşlemesi; işlemci yüzlerinin sınır alanı 0)
SolverState localState(const ParContext& X, const Mesh& g, const SolverState& S0) {
    const Mesh& m = X.mesh();
    const label nI = m.nInternalFaces(), nPh = X.nPhysFaces(), nIg = g.nInternalFaces();
    const label nB = m.nFaces() - nI;
    SolverState s;
    auto cellsOf = [&](auto& dst, const auto& src) {
        dst.resize(z(m.nCells));
        for (label c = 0; c < m.nCells; ++c) dst[z(c)] = src[z(X.cellMap()[z(c)])];
    };
    cellsOf(s.U, S0.U); cellsOf(s.p, S0.p); cellsOf(s.T, S0.T); cellsOf(s.k, S0.k); cellsOf(s.omega, S0.omega);
    cellsOf(s.mut, S0.mut); cellsOf(s.yWall, S0.yWall);
    s.Ub.assign(z(nB), Vec3());
    s.pb.assign(z(nB), 0.0); s.Tb.assign(z(nB), 0.0); s.qWall.assign(z(nB), 0.0); s.kb.assign(z(nB), 0.0);
    s.omegab.assign(z(nB), 0.0); s.mutb.assign(z(nB), 0.0); s.yPlusb.assign(z(nB), 0.0);
    for (label f = nI; f < nPh; ++f) {
        const size_t b = z(f - nI), gb = z(m.globalFace(f) - nIg);
        s.Ub[b] = S0.Ub[gb]; s.pb[b] = S0.pb[gb]; s.Tb[b] = S0.Tb[gb]; s.qWall[b] = S0.qWall[gb]; s.kb[b] = S0.kb[gb];
        s.omegab[b] = S0.omegab[gb]; s.mutb[b] = S0.mutb[gb]; s.yPlusb[b] = S0.yPlusb[gb];
    }
    s.phi.assign(z(m.nFaces()), 0.0);
    for (label f = 0; f < m.nFaces(); ++f) s.phi[z(f)] = double(m.globalFlip(f)) * S0.phi[z(m.globalFace(f))];
    s.iterations = S0.iterations;
    return s;
}

// ------------------------------------------------------------------ dosya karşılaştırma
std::map<std::string, std::string> listFiles(const std::string& root) {
    std::map<std::string, std::string> m;
    if (!fs::exists(root)) return m;
    for (auto& e : fs::recursive_directory_iterator(root))
        if (e.is_regular_file()) m[fs::relative(e.path(), root).generic_string()] = e.path().string();
    return m;
}
std::string readAll(const std::string& f) {
    std::ifstream in(f, std::ios::binary);
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}
struct DirCmp { int files = 0, bad = 0; long long bytes = 0; std::string first; };
DirCmp cmpDirs(const std::string& a, const std::string& b) {
    DirCmp c;
    const auto A = listFiles(a), B = listFiles(b);
    for (auto& kv : A) {
        auto it = B.find(kv.first);
        if (it == B.end()) { ++c.bad; if (c.first.empty()) c.first = "eksik: " + kv.first; continue; }
        ++c.files;
        const std::string x = readAll(kv.second), y = readAll(it->second);
        c.bytes += (long long)x.size();
        if (x != y) { ++c.bad; if (c.first.empty()) c.first = "bayt farkı: " + kv.first; }
    }
    for (auto& kv : B)
        if (!A.count(kv.first)) { ++c.bad; if (c.first.empty()) c.first = "fazladan: " + kv.first; }
    return c;
}

int gPass = 0, gFail = 0;
std::mutex gMu;
std::ostringstream gManifest;
bool gFirstManifest = true;

void verdict(const std::string& tag, bool ok, const std::string& info) {
    std::lock_guard<std::mutex> lk(gMu);
    ok ? ++gPass : ++gFail;
    std::printf("  %-58s %s  %s\n", tag.c_str(), ok ? "GEÇTİ" : "BAŞARISIZ", info.c_str());
    std::fflush(stdout);
}

// ------------------------------------------------------------------ rank çalışması
struct RankOut {
    long long procFacesChecked = 0, procBad = 0;
    std::string err, firstBad;
};

// işlemci yaması değerleri: global ağın w * sahip + (1-w) * komşu formülü (U, p, [T])
void checkProcPatches(const ParContext& X, const Setup& st, const std::string& root, bool binary, bool absP, RankOut& ro) {
    const std::string dir = processorDir(root, X.rank()) + "/" + std::to_string(kN);
    const Mesh& g = st.g;
    const SolverState& S = st.gs;
    const double rho = st.cs.fluid.rho;
    const bool absp = absP;
    const double sc = absp ? 1.0 : 1.0 / rho, add = absp ? st.cs.foam.operatingPressure : 0.0;
    struct F { const char* name; int nc; };
    std::vector<F> fl = {{"U", 3}, {"p", 1}};
    if (st.cs.energy) fl.push_back({"T", 1});
    for (const F& f : fl) {
        const FoamFieldFile ff = readFoamFieldFile(dir + "/" + f.name);
        auto cellVal = [&](label gc, int d) {
            if (f.name[0] == 'U') return S.U[z(gc)][d];
            if (f.name[0] == 'p') return S.p[z(gc)] * sc + add;
            return S.T[z(gc)];
        };
        const auto& pp = X.sub().procPatches;
        for (size_t i = 0; i < pp.size(); ++i) {
            const Patch& lp = X.mesh().patches[z(pp[i].patch)];
            auto it = ff.patches.find(lp.name);
            if (it == ff.patches.end() || it->second.type != "processor" || !it->second.has || it->second.v.size() != z(lp.size) * size_t(f.nc)) {
                ++ro.procBad;
                if (ro.firstBad.empty()) ro.firstBad = std::string(f.name) + ": " + lp.name + " yaması eksik/yanlış tipte";
                continue;
            }
            for (label k = 0; k < lp.size; ++k) {
                const label gf = pp[i].globalFaces[z(k)];
                for (int d = 0; d < f.nc; ++d) {
                    const double w = g.w[z(gf)];
                    const double own = cellVal(g.owner[z(gf)], d), ngb = cellVal(g.neighbour[z(gf)], d);
                    const double want = w * own + (1.0 - w) * ngb;
                    const double got = it->second.v[z(k) * size_t(f.nc) + size_t(d)];
                    ++ro.procFacesChecked;
                    const bool ok = binary ? (std::memcmp(&want, &got, sizeof want) == 0)
                                           : (std::fabs(want - got) <= 1e-14 * std::max(std::fabs(want), 1e-300) + 1e-300);
                    if (!ok) {
                        ++ro.procBad;
                        if (ro.firstBad.empty())
                            ro.firstBad = std::string(f.name) + " " + lp.name + " yüz " + std::to_string(k) + ": " + std::to_string(want) + " / " + std::to_string(got);
                    }
                }
            }
        }
    }
}

struct RunCfg {
    std::string root;
    bool binary = false, absP = false, vtu = false;
    int keep = 0;
    int N = kN;
};

void rankRun(Comm& c, const Setup& st, const RunCfg& rc, RankOut& ro) {
    std::unique_ptr<ParContext> X = ParContext::fromProcessorDir(c, rc.root);
    CaseSpec cs = st.cs;
    cs.foam.caseDir = rc.root;
    cs.foam.binary = rc.binary;
    cs.foam.absolutePressure = rc.absP;
    cs.foam.keep = rc.keep;
    Solver sp(X->mesh(), cs, X.get());
    SolverState ls = localState(*X, st.g, st.gs);
    ls.iterations = rc.N;
    sp.adoptState(std::move(ls));
    std::vector<std::string> w;
    const std::string td = writeFoamFields(sp, cs, w);
    if (td.empty()) throw Error("yazılmadı");
    if (rc.vtu) writeVtuParallel(sp, cs, rc.root + "/vtk");
    if (rc.N == kN && rc.keep == 0) checkProcPatches(*X, st, rc.root, rc.binary, rc.absP, ro);
}

void runRanks(const Setup& st, const RunCfg& rc, int P, bool tcp, std::vector<RankOut>& ro) {
    ro.assign(z(P), RankOut());
    if (!tcp) {
        ThreadWorld w(P, 180.0);
        w.run([&](Comm& c) {
            try { rankRun(c, st, rc, ro[z(c.rank())]); }
            catch (const CommAborted&) { throw; }
            catch (const std::exception& e) { ro[z(c.rank())].err = e.what(); throw; }
        });
        return;
    }
    int port = 0;
    net::init();
    net::Socket l = net::listenOn("127.0.0.1", 0, port);
    net::closeSocket(l);
    std::vector<std::thread> th;
    for (int r = 0; r < P; ++r)
        th.emplace_back([&, r] {
            try {
                TcpOptions o;
                o.rank = r;
                o.size = P;
                o.master = "127.0.0.1:" + std::to_string(port);
                o.token = "ip8o1-test-belirteci";
                o.connectTimeoutSec = 30;
                o.recvTimeoutSec = 180;
                std::unique_ptr<TcpComm> c = TcpComm::create(o);
                rankRun(*c, st, rc, ro[z(r)]);
                c->finalize();
            } catch (const std::exception& e) { ro[z(r)].err = e.what(); }
        });
    for (auto& t : th) t.join();
}

// ------------------------------------------------------------------ vaka kurulumu
std::unique_ptr<Setup> makeSetup(const std::string& name, const std::string& file) {
    auto st = std::make_unique<Setup>();
    st->name = name;
    st->cs = CaseSpec::load(file);
    st->g = st->cs.loadMesh();
    std::vector<std::string> wrn;
    st->cs.bind(st->g, wrn);
    st->gs = makeState(st->g, st->cs);
    return st;
}

std::string writeCase(const std::string& dir, const std::string& name, const std::string& json) {
    fs::create_directories(dir);
    const std::string f = dir + "/" + name + ".json";
    std::ofstream(f) << json;
    return f;
}

// seri referans (tek parça); aynı (setup, ikili, mutlak) için bir kez
std::string serialRef(const std::string& out, Setup& st, bool binary, bool absP) {
    const std::string d = out + "/ser_" + st.name + (binary ? "_bin" : "_asc") + (absP ? "_abs" : "_kin");
    if (fs::exists(d + "/" + std::to_string(kN))) return d;
    fs::create_directories(d + "/0");
    fs::create_directories(d + "/constant/polyMesh");   // dış okuyucular (pyvista) için tam vaka
    {
        PolyMeshWriteOptions wo;
        wo.binary = true;
        wo.labelBits = 0;
        writePolyMesh(st.g, d + "/constant/polyMesh", wo);
    }
    CaseSpec cs = st.cs;
    cs.foam.caseDir = d;
    cs.foam.binary = binary;
    cs.foam.absolutePressure = absP;
    Solver S(st.g, cs, Solver::GatheredTag{});
    SolverState s = st.gs;
    S.adoptState(std::move(s));
    std::vector<std::string> w;
    if (writeFoamFields(S, cs, w).empty()) throw Error("seri referans yazılamadı");
    return d;
}

void prepareProcDirs(const std::string& root, const Setup& st, const std::vector<int>& part, int P) {
    fs::remove_all(root);
    fs::create_directories(root + "/0");
    fs::create_directories(root + "/constant/polyMesh");
    PolyMeshWriteOptions wo;
    wo.binary = true;
    wo.labelBits = 0;
    writePolyMesh(st.g, root + "/constant/polyMesh", wo);
    const std::vector<SubMesh> subs = decompose(st.g, part, P);
    writeProcessorMeshes(subs, root);
}

void addManifest(const std::string& tag, const std::string& root, const std::string& ser, int P, bool binary, bool absP, bool vtu,
                 const std::string& st) {
    std::lock_guard<std::mutex> lk(gMu);
    gManifest << (gFirstManifest ? "\n  " : ",\n  ") << "{\"tag\":\"" << tag << "\",\"root\":\"" << root << "\",\"serial\":\"" << ser
              << "\",\"P\":" << P << ",\"binary\":" << (binary ? "true" : "false") << ",\"abs\":" << (absP ? "true" : "false")
              << ",\"vtu\":" << (vtu ? "true" : "false") << ",\"time\":" << kN << ",\"setup\":\"" << st << "\"}";
    gFirstManifest = false;
}

void runCase(const std::string& out, Setup& st, int P, const std::vector<int>& part, bool tcp, bool binary, bool absP,
             const std::string& partTag, bool vtu) {
    const double t0 = now();
    const std::string tag = st.name + " P=" + std::to_string(P) + (tcp ? " tcp" : " thread") + (binary ? " binary" : " ascii") +
                            (absP ? " abs" : " kin") + partTag;
    const std::string root = out + "/par_" + st.name + "_P" + std::to_string(P) + (tcp ? "_tcp" : "_th") + (binary ? "_bin" : "_asc") +
                             (absP ? "_abs" : "_kin") + partTag;
    try {
        const std::string ser = serialRef(out, st, binary, absP);
        prepareProcDirs(root, st, part, P);
        RunCfg rc;
        rc.root = root; rc.binary = binary; rc.absP = absP; rc.vtu = vtu;
        std::vector<RankOut> ro;
        runRanks(st, rc, P, tcp, ro);
        std::string rerr;
        for (const RankOut& r : ro)
            if (!r.err.empty() && rerr.empty()) rerr = r.err;
        if (!rerr.empty()) { verdict(tag + " [yazım]", false, rerr); return; }
        long long pf = 0, pb = 0;
        std::string fb;
        for (const RankOut& r : ro) { pf += r.procFacesChecked; pb += r.procBad; if (fb.empty()) fb = r.firstBad; }
        verdict(tag + " [işlemci yamaları]", pb == 0 && (P == 1 || pf > 0), std::to_string(pf) + " değer, " + (pb ? fb : "w*sahip+(1-w)*komşu " + std::string(binary ? "bit aynı" : "<=1e-14")));
        std::vector<std::string> warn;
        ReconstructOptions o;
        o.caseRoot = root;
        const ReconstructResult rr = reconstructFields(o, warn);
        const DirCmp dc = cmpDirs(ser + "/" + std::to_string(kN), root + "/" + std::to_string(kN));
        char b[160];
        std::snprintf(b, sizeof b, "%d alan/%d dosya, %lld bayt, %lld hücre; %s", int(rr.fields.size()), dc.files, dc.bytes, rr.nCells,
                      dc.bad == 0 ? "seri çıktıyla BAYT AYNI" : dc.first.c_str());
        verdict(tag + " [reconstruct = seri]", dc.bad == 0 && dc.files > 0 && rr.timeName == std::to_string(kN), b);
        if (vtu) {
            const bool ok = fs::exists(root + "/vtk/result.pvtu") && fs::exists(root + "/vtk/result_0.vtu");
            verdict(tag + " [VTU/PVTU yazıldı]", ok, "");
        }
        addManifest(tag, root, ser, P, binary, absP, vtu, st.name);
        (void)t0;
    } catch (const std::exception& e) {
        verdict(tag, false, std::string("İSTİSNA: ") + e.what());
    }
}

// ------------------------------------------------------------------ keep + negatif
void keepTest(const std::string& out, Setup& st) {
    const int P = 3;
    const std::vector<int> part = partition(st.g, P, PartMethod::RCB, PartOptions());
    const std::string root = out + "/keep_par";
    prepareProcDirs(root, st, part, P);
    // kullanıcı/OpenFOAM dizinleri: işaretsiz -> asla silinmez
    for (int k = 0; k < P; ++k) {
        fs::create_directories(processorDir(root, k) + "/9");
        std::ofstream(processorDir(root, k) + "/9/kullanici_alani") << "x";
    }
    const int times[] = {3, 5, 7};
    bool okRun = true;
    for (int N : times) {
        if (N == 5)   // en eski (3) dizinine yabancı dosya: dizin kalır, yalnız çözücü dosyaları gider
            for (int k = 0; k < P; ++k) std::ofstream(processorDir(root, k) + "/3/yabanci.txt") << "x";
        RunCfg rc;
        rc.root = root; rc.binary = true; rc.keep = 2; rc.N = N;
        std::vector<RankOut> ro;
        try { runRanks(st, rc, P, false, ro); } catch (const std::exception& e) { okRun = false; std::printf("    keep koşu hatası: %s\n", e.what()); }
    }
    bool ok = okRun;
    std::string info;
    for (int k = 0; k < P; ++k) {
        const std::string d = processorDir(root, k);
        const bool t3dir = fs::exists(d + "/3"), t3solver = fs::exists(d + "/3/U") || fs::exists(d + "/3/oscar_written.lst");
        const bool t5 = fs::exists(d + "/5/U") && fs::exists(d + "/5/oscar_written.lst");
        const bool t7 = fs::exists(d + "/7/U");
        const bool u9 = fs::exists(d + "/9/kullanici_alani");
        const bool stray = fs::exists(d + "/3/yabanci.txt");
        if (t3solver || !t5 || !t7 || !u9 || !stray || !t3dir) { ok = false; info = "processor" + std::to_string(k) + " beklenmeyen durum"; }
    }
    verdict("keep=2 (processor<K>): 3 budandı, 5/7 kaldı, 9/ ve yabancı dosya durur", ok, info);

    // seri yol
    const std::string sroot = out + "/keep_ser";
    fs::remove_all(sroot);
    fs::create_directories(sroot + "/0");
    fs::create_directories(sroot + "/9");
    std::ofstream(sroot + "/9/kullanici_alani") << "x";
    bool ok2 = true;
    for (int N : times) {
        CaseSpec cs = st.cs;
        cs.foam.caseDir = sroot; cs.foam.binary = true; cs.foam.keep = 2;
        Solver S(st.g, cs, Solver::GatheredTag{});
        SolverState s = st.gs;
        s.iterations = N;
        S.adoptState(std::move(s));
        std::vector<std::string> w;
        writeFoamFields(S, cs, w);
    }
    ok2 = !fs::exists(sroot + "/3") && fs::exists(sroot + "/5/U") && fs::exists(sroot + "/7/U") && fs::exists(sroot + "/0") &&
          fs::exists(sroot + "/9/kullanici_alani");
    verdict("keep=2 (seri): 3 budandı, 5/7 kaldı, 0/ ve 9/ durur", ok2, "");
    // keep=0 (varsayılan): hiçbir şey silinmez, marker yazılmaz
    const std::string zroot = out + "/keep_sifir";
    fs::remove_all(zroot);
    fs::create_directories(zroot + "/0");
    for (int N : times) {
        CaseSpec cs = st.cs;
        cs.foam.caseDir = zroot; cs.foam.binary = false;
        Solver S(st.g, cs, Solver::GatheredTag{});
        SolverState s = st.gs;
        s.iterations = N;
        S.adoptState(std::move(s));
        std::vector<std::string> w;
        writeFoamFields(S, cs, w);
    }
    const bool ok3 = fs::exists(zroot + "/3/U") && fs::exists(zroot + "/5/U") && fs::exists(zroot + "/7/U") &&
                     !fs::exists(zroot + "/7/oscar_written.lst");
    verdict("keep=0 (varsayılan): hiçbir dizin silinmez, işaret dosyası yok", ok3, "");
}

void negativeTest(const std::string& out, Setup& st) {
    const int P = 3;
    const std::vector<int> part = partition(st.g, P, PartMethod::RCB, PartOptions());
    const std::string root = out + "/negatif";
    prepareProcDirs(root, st, part, P);
    { std::ofstream(processorDir(root, 1) + "/" + std::to_string(kN)) << "x"; }   // processor1/7 bir DOSYA: dizin açılamaz
    std::atomic<int> thrown{0}, aborted{0};
    const double tn0 = now();
    try {
        RunCfg rc;
        rc.root = root; rc.binary = true;
        std::vector<RankOut> ro(z(P));
        ThreadWorld w(P, 60.0);
        w.run([&](Comm& c) {
            try { rankRun(c, st, rc, ro[z(c.rank())]); }
            catch (const CommAborted&) { ++aborted; throw; }
            catch (const Error&) { ++thrown; throw; }
        });
    } catch (const std::exception&) {}
    // ThreadWorld ilk fırlatan rank'ın ardından dünyayı iptal eder: diğer rank'lar Error ya da CommAborted ile çıkar (hepsi çıkar)
    const double dt = now() - tn0;
    verdict("negatif: bir rank yazamaz -> tüm rank'lar çıkar (Error/iptal), kilitlenme yok",
            thrown.load() >= 1 && thrown.load() + aborted.load() == P && dt < 30.0,
            std::to_string(thrown.load()) + " Error + " + std::to_string(aborted.load()) + " iptal, " + std::to_string(dt) + " s");

    // processor dizini eksik: yazmadan döner (uyarı), hata değil
    const std::string root2 = out + "/negatif_proc_yok";
    prepareProcDirs(root2, st, part, P);
    int warned = 0;
    try {
        std::atomic<int> w2{0};
        ThreadWorld w(P, 60.0);
        w.run([&](Comm& c) {
            std::unique_ptr<ParContext> X = ParContext::fromProcessorDir(c, root2);
            if (c.rank() == 1) fs::rename(processorDir(root2, 1), processorDir(root2, 1) + "_x");
            c.barrier();
            CaseSpec cs = st.cs;
            cs.foam.caseDir = root2;
            Solver sp(X->mesh(), cs, X.get());
            SolverState ls = localState(*X, st.g, st.gs);
            sp.adoptState(std::move(ls));
            std::vector<std::string> wr;
            const std::string td = writeFoamFields(sp, cs, wr);
            if (td.empty() && (c.rank() != 0 || !wr.empty())) ++w2;
        });
        warned = w2.load();
    } catch (const std::exception& e) { std::printf("    %s\n", e.what()); warned = -1; }
    bool none = true;
    for (int k = 0; k < P; ++k) none = none && !fs::exists(processorDir(root2, k) + "/" + std::to_string(kN));
    verdict("processor<K> eksik: hiçbir rank yazmaz (toplu karar), uyarı", warned == P && none, "");
}

}  // namespace

int main(int argc, char** argv) {
    std::string catal, outDir, jsonOut;
    std::vector<int> parts = {2, 3, 4, 8}, tcpParts = {2};
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--out" && i + 1 < argc) outDir = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--tcp-parts" && i + 1 < argc) tcpParts = parseList(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (outDir.empty()) { std::fprintf(stderr, "--out <dizin> gerekli\n"); return 2; }
    try {
        fs::create_directories(outDir);
        const std::string cdir = outDir + "/vakalar";
        auto boxJson = [](const char* n, const char* mx, const char* phys, const char* typesJson, const char* bcJson) {
            return std::string(R"({"schema":"oscar-private-case/1","mesh":{"type":"box","n":[)") + n + R"(],"min":[0,0,0],"max":[)" + mx +
                   R"(],"faces":{"xmin":"inlet","xmax":"outlet","ymin":"wallLow","ymax":"wallHigh","zmin":"side","zmax":"side"},"types":)" +
                   typesJson + "}," + phys +
                   R"("turbulence":{"intensity":0.05,"length_scale":0.01},"fluid":{"rho":1.2,"mu":1.8e-5,"cp":1000,"k":0.03},)"
                   R"("boundaries":{"inlet":{"type":"velocity-inlet","velocity_magnitude":1.0,"temperature":300},)"
                   R"("outlet":{"type":"pressure-outlet","pressure":0,"temperature":300},)" +
                   bcJson + R"(},"initial":{"velocity":[1,0,0],"temperature":300},)"
                   R"("control":{"iterations":5},"output":{"dir":"out_x"}})";
        };
        const char* turbEn = R"("physics":{"flow":true,"energy":true,"turbulence":"k-omega-sst"},)";
        const char* lamFlow = R"("physics":{"flow":true,"energy":false},)";
        const char* lamEn = R"("physics":{"flow":true,"energy":true},)";
        const char* wallTypes = R"({"wallLow":"wall","wallHigh":"wall","side":"wall"})";
        const char* wallBc = R"("wallLow":{"type":"wall"},"wallHigh":{"type":"wall"},"side":{"type":"wall"})";
        const char* symTypes = R"({"wallLow":"wall","wallHigh":"symmetry","side":"empty"})";
        const char* symBc = R"("wallLow":{"type":"wall"},"wallHigh":{"type":"symmetry"},"side":{"type":"empty"})";
        std::vector<std::unique_ptr<Setup>> setups;
        setups.push_back(makeSetup("kutuA", writeCase(cdir, "kutuA", boxJson("12,18,16", "0.6,2,2", turbEn, wallTypes, wallBc))));
        setups.push_back(makeSetup("kutuB", writeCase(cdir, "kutuB", boxJson("30,10,8", "3,1,1", lamFlow, wallTypes, wallBc))));
        setups.push_back(makeSetup("kutuC", writeCase(cdir, "kutuC", boxJson("10,8,6", "1,1,1", lamEn, symTypes, symBc))));
        if (!catal.empty()) {
            const std::string cj = std::string(R"({"schema":"oscar-private-case/1","mesh":{"type":"polyMesh","path":")") + catal +
                R"("},"physics":{"flow":true,"energy":true,"turbulence":"k-omega-sst"},"turbulence":{"intensity":0.05,"length_scale":0.007},)"
                R"("fluid":{"rho":1.225,"mu":1.8e-5,"cp":1000,"k":0.03},)"
                R"("boundaries":{"inlet":{"type":"velocity-inlet","velocity_magnitude":10.0,"temperature":300},)"
                R"("outlet_ana":{"type":"pressure-outlet","pressure":0,"temperature":300},)"
                R"("outlet_kat2":{"type":"pressure-outlet","pressure":0,"temperature":300},)"
                R"("duvar":{"type":"wall"},"walls":{"type":"wall"}},"initial":{"velocity":[10,0,0],"temperature":300},)"
                R"("control":{"iterations":5},"output":{"dir":"out_catal"}})";
            setups.push_back(makeSetup("catal", writeCase(cdir, "catal", cj)));
        }
        PartOptions opt;
        for (auto& stp : setups) {
            Setup& st = *stp;
            std::printf("\n== %s: %lld hücre, %zu yama, türbülans %s, enerji %d\n", st.name.c_str(), (long long)st.g.nCells,
                        st.g.patches.size(), st.cs.turb.model.c_str(), int(st.cs.energy));
            const bool big = st.g.nCells > 50000;
            for (int P : parts) {
                if (label(P) > st.g.nCells) continue;
                if (big && P != 4 && P != 8) continue;
                const std::vector<int> part = partition(st.g, P, PartMethod::RCB, opt);
                for (int fmt = 0; fmt < 2; ++fmt) {
                    if (big && P == 8 && fmt == 0) continue;   // büyük ağda ascii yalnız P=4
                    const bool binary = fmt == 1;
                    runCase(outDir, st, P, part, false, binary, binary /* mutlak p: ikili koşularda */, "", P == 4 || P == 3);
                }
            }
            for (int P : tcpParts) {
                if (big) break;
                const std::vector<int> part = partition(st.g, P, PartMethod::RCB, opt);
                runCase(outDir, st, P, part, true, true, false, "", true);
                runCase(outDir, st, P, part, true, false, false, "", false);
            }
            if (!big) {   // dağınık bölümleme: her rank her yamada yüze sahip, çok sayıda işlemci yüzü
                const int P = 3;
                std::vector<int> part(z(st.g.nCells));
                for (label c = 0; c < st.g.nCells; ++c) part[z(c)] = int((7 * c + c / 5) % P);
                runCase(outDir, st, P, part, false, true, false, "_dagin", false);
                runCase(outDir, st, P, part, false, false, true, "_dagin", false);
            }
        }
        std::printf("\n== keep / negatif\n");
        keepTest(outDir, *setups[0]);
        negativeTest(outDir, *setups[0]);
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::printf("\nSONUÇ: %d geçti, %d başarısız\n", gPass, gFail);
    {
        std::ofstream f(outDir + "/manifest.json");
        f << "[" << gManifest.str() << "\n]\n";
    }
    if (!jsonOut.empty()) {
        std::ofstream f(jsonOut);
        f << "{\"pass\":" << gPass << ",\"fail\":" << gFail << "}\n";
    }
    return gFail == 0 ? 0 : 1;
}
