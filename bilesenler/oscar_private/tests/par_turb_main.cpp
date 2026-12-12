// OSCAR Private — İP-8b4 test sürücüsü: dağıtık k-ω SST (turbulence.cpp) ve dağıtık duvar mesafesi. (ayrı main; src/apps/oscarPrivate/main.cpp
// ile BAĞLANMAZ). Betik: tests/par_turb_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_turb_main.cpp $(ls src/*.cpp | grep -v main.cpp)
//          -o par_turb_test      (MPI: mpicxx ... -DOSCAR_WITH_MPI; mpirun -np P par_turb_test --mpi ...)
// Kullanım: par_turb_test --out <dizin> --case <vaka.json> ... [--catal <polyMesh>] [--parts 1,2,3,4,8] [--methods rcb,graph]
//                         [--pre N] [--tcp 2,4] [--no-bozma] [--wall exact|meshwave] [--mpi]
// Her vaka için önce SERİ (ParContext'siz) çözücü N (vars. 5) SIMPLE iterasyonu koşulur; bu durum "ilk iterasyon" girdisidir.
// Kahin (yalnız testte): seri Solver(global ağ). Her P, ayrıştırma yöntemi ve arka uç (Thread; TCP; MPI) için her rank'ta:
//   W) wall_distance = exact (varsayılan): yWall seriyle BİT AYNI ve (W2) kaba kuvvet kahinle (en yakın duvar yüzü
//      merkezi, O(hücre x duvar yüzü)) BİT AYNI. --wall meshwave: W BİLGİ (Gauss–Seidel sırasına bağlı, yaklaşık; genel ağda
//      P>1 seriyle aynı olmayabilir), W2 dağıtık sonucun kahine sapması <= seri meshwave sapması.
//   I) başlangıç k, ω, mut ve sınır kb/ωb/mutb seriyle BİT AYNI (girişi olmayan rank'lar dahil: kRef/wRef global)
//   A) "donmuş çözüm" (solT.maxIter = 0): seri durumdan turbulenceStepForTest; k ve ω matrisi (köşegen, köşegen dışı =
//      hücre başına kanonik sıralı katsayı dizisi özeti — iç + ARAYÜZ katsayıları, sağ taraf) ve sonuçtaki k/ω/mut
//      PARCHECK özetleri (global hücre sıralı FNV-1a) seri (ParContext'siz) çözücüyle ve P=1 ile BİT AYNI. yWall seriyle bit
//      aynı değilse (W) A, seri yWall enjekte edilerek denetlenir (operatör bit-eşitliği); yerel yWall'lı sonuç BİLGİ.
//   B) sıkı çözüm (solT: tolerans 1e-15, relTol 0): yakınsamış dağıtık BiCGStab (arayüz katsayıları + blok-Jacobi)
//      sonucu k/ω/mut seriye göre maks|fark|/maks|seri| <= 1e-6 (yanlış arayüz katsayısı ~1e-2 fark verir)
//   X) bozma: Solver::testCorruptProcKernel = 1 (işlemci yüzü enterpolasyonu ve akı yönü yerel yönde, kanonik değil) -> P>1'de A özetleri
//      BOZULMALI (en az bir özet P=1'den farklı); bozma kapalıyken yeniden aynı
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <sstream>
#include <thread>

#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/communication/comm_tcp.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/parallel/context/parctx.hpp"
#include "../src/parallel/decomposition/partition.hpp"
#include "../src/io/mesh/polymesh_io.hpp"
#include "../src/solvers/simple/solver.hpp"
#ifdef OSCAR_WITH_MPI
#include "../src/parallel/communication/comm_mpi.hpp"
#endif

using namespace oscar;

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }
bool sameD(double a, double b) { return std::memcmp(&a, &b, sizeof(double)) == 0; }
double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
std::vector<int> parseList(const std::string& s) {
    std::vector<int> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoi(t));
    return v;
}
std::vector<std::string> parseNames(const std::string& s) {
    std::vector<std::string> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(t);
    return v;
}
SolverControls tightSolT() { return SolverControls{"PBiCGStab", 1e-15, 0.0, 5000}; }
double relDiff(double a, double b) { return std::fabs(a - b) / std::max(std::max(std::fabs(a), std::fabs(b)), 1e-300); }

using HashList = std::vector<std::pair<std::string, std::uint64_t>>;

// ------------------------------------------------------------------ vaka bağlamı (global ağ + seri kahin; yalnız TEST)
struct CaseCtx {
    std::string name;
    std::unique_ptr<Mesh> g;
    CaseSpec cs;                        // bağlanmış (bind) vaka
    // seri başlangıç (kurucu sonrası) ve "ilk iterasyon" durumu (pre iterasyon sonrası)
    std::vector<scalar> y0, k0, w0, mut0, kb0, wb0, mutb0;
    std::vector<scalar> yExact;         // kaba kuvvet kesin uzaklık (en yakın duvar yüzü merkezi; bitişik hücrede wallDist)
    double serialExactErr = 0;          // seri mesh-wave'in kesin uzaklığa en büyük bağıl sapması
    SolverState st;                     // seri durum (global sıralı)
    HashList refA;                      // seri (ParContext'siz) donmuş çözüm özetleri
    std::vector<scalar> kB, wB, mutB;   // seri gerçek çözüm sonucu
};

void captureState(const Solver& s, SolverState& st) {
    st.U = s.U; st.Ub = s.Ub; st.p = s.p; st.T = s.T; st.pb = s.pb; st.Tb = s.Tb; st.qWall = s.qWall; st.phi = s.phi;
    st.k = s.k; st.omega = s.omega; st.mut = s.mut; st.yWall = s.yWall; st.kb = s.kb; st.omegab = s.omegab;
    st.mutb = s.mutb; st.yPlusb = s.yPlusb;
}

// seri durumu (global sıralı) bir alt ağ çözücüsüne dağıt: hücre cellMap, yüz globalFace (phi: globalFlip * seri)
void scatterState(Solver& s, const SolverState& st, const Mesh& g, const ParContext* X) {
    const Mesh& m = s.mesh();
    const label nC = m.nCells, nF = m.nFaces(), nI = m.nInternalFaces(), nIg = g.nInternalFaces();
    const label nPh = X ? X->nPhysFaces() : nF;
    for (label l = 0; l < nC; ++l) {
        const size_t G = X ? z(X->cellMap()[z(l)]) : z(l);
        s.U[z(l)] = st.U[G]; s.p[z(l)] = st.p[G]; s.T[z(l)] = st.T[G];
        s.k[z(l)] = st.k[G]; s.omega[z(l)] = st.omega[G]; s.mut[z(l)] = st.mut[G];
    }
    for (label f = 0; f < nF; ++f) {
        const label gf = m.globalFace(f);
        s.phi[z(f)] = m.globalFlip(f) < 0 ? -st.phi[z(gf)] : st.phi[z(gf)];
        if (f >= nI && f < nPh) {
            const size_t bf = z(f - nI), gb = z(gf - nIg);
            s.Ub[bf] = st.Ub[gb]; s.pb[bf] = st.pb[gb]; s.Tb[bf] = st.Tb[gb]; s.qWall[bf] = st.qWall[gb];
            s.kb[bf] = st.kb[gb]; s.omegab[bf] = st.omegab[gb]; s.mutb[bf] = st.mutb[gb]; s.yPlusb[bf] = st.yPlusb[gb];
        }
    }
}

void prepareCase(CaseCtx& cc, int pre) {
    const Mesh& g = *cc.g;
    CaseSpec cs0 = cc.cs;
    Solver S0(g, cs0);
    cc.y0 = S0.yWall; cc.k0 = S0.k; cc.w0 = S0.omega; cc.mut0 = S0.mut;
    cc.kb0 = S0.kb; cc.wb0 = S0.omegab; cc.mutb0 = S0.mutb;
    {   // kesin uzaklık kahini (yalnız test; O(hücre x duvar yüzü))
        const label nI = g.nInternalFaces();
        std::vector<Vec3> wc;
        std::vector<char> isWall(z(g.nFaces()), 0);
        for (size_t ip = 0; ip < g.patches.size() && ip < cc.cs.boundaries.size(); ++ip)
            if (cc.cs.boundaries[ip].flow == FlowBc::Wall)
                for (label f = g.patches[ip].start; f < g.patches[ip].start + g.patches[ip].size; ++f) {
                    isWall[z(f)] = 1;
                    wc.push_back(g.Cf[z(f)]);
                }
        cc.yExact.assign(z(g.nCells), 1e10);
        if (!wc.empty())
            for (label c = 0; c < g.nCells; ++c) {
                double b = 1e300;
                for (const Vec3& q : wc) b = std::min(b, magSqr(g.C[z(c)] - q));
                cc.yExact[z(c)] = std::max(std::sqrt(b), 1e-12);
            }
        for (label f = nI; f < g.nFaces(); ++f)
            if (isWall[z(f)]) cc.yExact[z(g.owner[z(f)])] = std::min(cc.yExact[z(g.owner[z(f)])], g.wallDist[z(f)]);
        for (label c = 0; c < g.nCells; ++c) cc.serialExactErr = std::max(cc.serialExactErr, relDiff(cc.y0[z(c)], cc.yExact[z(c)]));
    }
    cs0.ctl.iterations = pre;
    cs0.ctl.logInterval = 1000000;
    S0.run(nullptr);
    captureState(S0, cc.st);
    {   // A: seri donmuş çözüm
        CaseSpec csA = cc.cs;
        csA.num.solT.maxIter = 0;
        Solver Sa(g, csA);
        scatterState(Sa, cc.st, g, nullptr);
        Sa.onParCheck = [&](const std::string& n, const std::vector<scalar>& v) { cc.refA.push_back({n, serialFieldHash(v)}); };
        Sa.turbulenceStepForTest();
    }
    {   // B: seri sıkı çözüm (yakınsamış doğrusal çözüm: arayüz katsayılarının doğruluğunu sınar)
        CaseSpec csB = cc.cs;
        csB.num.solT = tightSolT();
        Solver Sb(g, csB);
        scatterState(Sb, cc.st, g, nullptr);
        Sb.turbulenceStepForTest();
        cc.kB = Sb.k; cc.wB = Sb.omega; cc.mutB = Sb.mut;
    }
}

// ------------------------------------------------------------------ rank işi
struct RankOut {
    long long yBit = 0, yN = 0, initBad = 0;
    double yMaxRel = 0, yExactErr = 0;
    bool injected = false;           // yWall bit aynı değildi: A, seri yWall enjekte edilerek koşuldu
    HashList hashNative;             // enjeksiyonsuz A özetleri (BİLGİ)
    HashList hashA;                  // rank 0'da anlamlı
    double bMax[3] = {0, 0, 0};      // k, ω, mut bağıl fark (global en büyük)
};

void rankWork(Comm& c, const CaseCtx& cc, const std::vector<int>& part, bool doB, RankOut& out) {
    const Mesh& g = *cc.g;
    std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, part);
    CaseSpec cs = cc.cs;
    Solver sp(X->mesh(), cs, X.get());
    const Mesh& m = X->mesh();
    const label nC = m.nCells, nI = m.nInternalFaces(), nIg = g.nInternalFaces();
    // W, I
    for (label l = 0; l < nC; ++l) {
        const size_t G = z(X->cellMap()[z(l)]);
        ++out.yN;
        out.yBit += sameD(sp.yWall[z(l)], cc.y0[G]);
        out.yMaxRel = std::max(out.yMaxRel, relDiff(sp.yWall[z(l)], cc.y0[G]));
        out.yExactErr = std::max(out.yExactErr, relDiff(sp.yWall[z(l)], cc.yExact[G]));
        out.initBad += !(sameD(sp.k[z(l)], cc.k0[G]) && sameD(sp.omega[z(l)], cc.w0[G]) && sameD(sp.mut[z(l)], cc.mut0[G]));
    }
    for (label f = nI; f < X->nPhysFaces(); ++f) {
        const size_t bf = z(f - nI), gb = z(m.globalFace(f) - nIg);
        out.initBad += !(sameD(sp.kb[bf], cc.kb0[gb]) && sameD(sp.omegab[bf], cc.wb0[gb]) && sameD(sp.mutb[bf], cc.mutb0[gb]));
    }
    // A: donmuş çözüm. yWall seriyle bit aynı değilse (mesh-wave sıraya bağlı; bkz. W) önce yerel yWall ile (BİLGİ),
    // sonra seri yWall enjekte edilerek (operatör bit-eşitliği) koşulur. Karar global.
    const SolverControls solT0 = cs.num.solT;
    cs.num.solT.maxIter = 0;
    const bool yDiff = X->gSum(static_cast<long long>(out.yN - out.yBit)) > 0;
    sp.onParCheck = [&](const std::string& n, const std::vector<scalar>& v) { out.hashA.push_back({n, X->globalHash(v)}); };
    if (yDiff) {
        scatterState(sp, cc.st, g, X.get());
        sp.turbulenceStepForTest();
        out.hashNative.swap(out.hashA);
        for (label l = 0; l < nC; ++l) sp.yWall[z(l)] = cc.y0[z(X->cellMap()[z(l)])];
        out.injected = true;
    }
    scatterState(sp, cc.st, g, X.get());
    sp.turbulenceStepForTest();
    sp.onParCheck = nullptr;
    // B: gerçek çözüm
    if (doB) {
        cs.num.solT = tightSolT();
        scatterState(sp, cc.st, g, X.get());
        sp.turbulenceStepForTest();
        cs.num.solT = solT0;
        // en büyük |fark| / en büyük |seri değer| (alan ölçeğine göre)
        std::vector<scalar> mx(6, 0.0);
        for (label l = 0; l < nC; ++l) {
            const size_t G = z(X->cellMap()[z(l)]);
            mx[0] = std::max(mx[0], std::fabs(sp.k[z(l)] - cc.kB[G]));
            mx[1] = std::max(mx[1], std::fabs(sp.omega[z(l)] - cc.wB[G]));
            mx[2] = std::max(mx[2], std::fabs(sp.mut[z(l)] - cc.mutB[G]));
            mx[3] = std::max(mx[3], std::fabs(cc.kB[G]));
            mx[4] = std::max(mx[4], std::fabs(cc.wB[G]));
            mx[5] = std::max(mx[5], std::fabs(cc.mutB[G]));
        }
        X->gMax(mx);
        for (int i = 0; i < 3; ++i) out.bMax[i] = mx[size_t(i)] / std::max(mx[size_t(i) + 3], 1e-300);
    }
}

// ------------------------------------------------------------------ rapor
int gFail = 0, gPass = 0;
std::ostringstream gJson;
bool gFirst = true;

void check(const std::string& tag, const std::string& what, bool ok, const std::string& val) {
    std::printf("  [%s] %-44s %-60s %s\n", ok ? "GEÇTİ" : "HATA ", tag.c_str(), what.c_str(), val.c_str());
    ok ? ++gPass : ++gFail;
    gJson << (gFirst ? "\n  " : ",\n  ") << "{\"tag\":\"" << tag << "\",\"check\":\"" << what << "\",\"ok\":" << (ok ? "true" : "false")
          << ",\"value\":\"" << val << "\"}";
    gFirst = false;
}

std::string fmt(const char* f, double a) {
    char b[64];
    std::snprintf(b, sizeof b, f, a);
    return b;
}

int firstDiff(const HashList& a, const HashList& b) {
    if (a.size() != b.size()) return -2;
    for (size_t i = 0; i < a.size(); ++i)
        if (a[i] != b[i]) return int(i);
    return -1;
}

// aggregate rank outputs (Thread/TCP)
RankOut combine(const std::vector<RankOut>& v) {
    RankOut t;
    for (const RankOut& r : v) {
        t.yBit += r.yBit; t.yN += r.yN; t.initBad += r.initBad; t.yMaxRel = std::max(t.yMaxRel, r.yMaxRel);
        t.yExactErr = std::max(t.yExactErr, r.yExactErr);
    }
    t.hashA = v[0].hashA;
    t.hashNative = v[0].hashNative;
    t.injected = v[0].injected;
    for (int i = 0; i < 3; ++i) t.bMax[i] = v[0].bMax[i];
    return t;
}

void reportRun(const std::string& tag, const CaseCtx& cc, const RankOut& t, const HashList& p1, bool doB, bool corrupt) {
    if (corrupt) {
        const int d = firstDiff(t.hashA, cc.refA);
        check(tag, "X bozma: A özetleri seriden FARKLI olmalı", d != -1,
              d >= 0 ? "ilk fark: " + t.hashA[size_t(d)].first : (d == -2 ? "liste boyu farklı" : "AYNI (bozma yakalanmadı)"));
        return;
    }
    const bool exact = cc.cs.turb.wallDistance == "exact";
    const std::string yv = std::to_string(t.yBit) + "/" + std::to_string(t.yN) + " bit aynı, maks bağıl " + fmt("%.3e", t.yMaxRel);
    if (exact) {
        check(tag, "W yWall (exact) = seri, BİT AYNI", t.yBit == t.yN, yv);
        check(tag, "W2 yWall (exact) = kaba kuvvet kahin (bit)", t.yExactErr == 0.0, fmt("maks bağıl %.3e", t.yExactErr));
    } else {   // meshwave: Gauss–Seidel sırasına bağlı, yaklaşık -> W BİLGİ; W2 zorunlu
        std::printf("  [BİLGİ] %-44s %-60s %s\n", tag.c_str(), "W yWall (meshwave) = seri (<= 1e-12 bağıl)", yv.c_str());
        check(tag, "W2 meshwave kesin uzaklığa sapma <= seri meshwave sapması", t.yExactErr <= cc.serialExactErr * (1 + 1e-9) + 1e-14,
              fmt("dağıtık %.3e", t.yExactErr) + fmt(" seri %.3e", cc.serialExactErr));
    }
    if (t.injected) {
        const int dn = firstDiff(t.hashNative, cc.refA);
        std::printf("  [BİLGİ] %-44s A (yerel yWall ile) ilk fark: %s -> A seri yWall enjekte edilerek denetlendi\n", tag.c_str(),
                    dn >= 0 ? t.hashNative[size_t(dn)].first.c_str() : (dn == -1 ? "yok" : "liste boyu"));
    }
    check(tag, "I başlangıç k/ω/mut + kb/ωb/mutb = seri (bit)", t.initBad == 0, std::to_string(t.initBad) + " uyumsuz");
    const int d = firstDiff(t.hashA, cc.refA);
    check(tag, "A k/ω matris (diag/offdiag/b) + k/ω/mut özetleri = seri (bit)", d == -1,
          d == -1 ? std::to_string(t.hashA.size()) + " özet" : (d == -2 ? "liste boyu farklı" : "ilk fark: " + t.hashA[size_t(d)].first));
    if (!p1.empty()) {
        const int d1 = firstDiff(t.hashA, p1);
        check(tag, "A özetleri = P=1 (bit)", d1 == -1, d1 == -1 ? "aynı" : "FARKLI");
    }
    if (doB) {
        const bool ok = t.bMax[0] <= 1e-6 && t.bMax[1] <= 1e-6 && t.bMax[2] <= 1e-6;
        check(tag, "B sıkı çözüm k/ω/mut maks|fark|/maks|seri| <= 1e-6", ok,
              fmt("k %.2e", t.bMax[0]) + fmt(" ω %.2e", t.bMax[1]) + fmt(" mut %.2e", t.bMax[2]));
    }
}

bool runThread(const CaseCtx& cc, const std::vector<int>& part, int P, bool doB, RankOut& t) {
    std::vector<RankOut> out(z(P));
    std::string err;
    try {
        ThreadWorld w(P, 300.0);
        w.run([&](Comm& c) { rankWork(c, cc, part, doB, out[z(c.rank())]); });
    } catch (const std::exception& e) { err = e.what(); }
    if (!err.empty()) { std::printf("  [HATA ] thread %s P=%d: %s\n", cc.name.c_str(), P, err.c_str()); ++gFail; return false; }
    t = combine(out);
    return true;
}

bool runTcp(const CaseCtx& cc, const std::vector<int>& part, int P, RankOut& t) {
    int port = 0;
    net::init();
    net::Socket l = net::listenOn("127.0.0.1", 0, port);
    net::closeSocket(l);
    std::vector<RankOut> out(z(P));
    std::vector<std::string> err(z(P));
    std::vector<std::thread> th;
    for (int r = 0; r < P; ++r)
        th.emplace_back([&, r] {
            try {
                TcpOptions o;
                o.rank = r;
                o.size = P;
                o.master = "127.0.0.1:" + std::to_string(port);
                o.token = "ip8b4-test-belirteci";
                o.connectTimeoutSec = 30;
                o.recvTimeoutSec = 300;
                std::unique_ptr<TcpComm> c = TcpComm::create(o);
                rankWork(*c, cc, part, false, out[z(r)]);
                c->finalize();
            } catch (const std::exception& e) { err[z(r)] = e.what(); }
        });
    for (auto& x : th) x.join();
    for (int r = 0; r < P; ++r)
        if (!err[z(r)].empty()) {
            std::printf("  [HATA ] tcp %s P=%d rank %d: %s\n", cc.name.c_str(), P, r, err[z(r)].c_str());
            ++gFail;
            return false;
        }
    t = combine(out);
    return true;
}

std::vector<int> makePart(const Mesh& g, int P, PartMethod pm) {
    PartOptions opt;
    return P == 1 ? std::vector<int>(z(g.nCells), 0) : partition(g, P, pm, opt);
}

std::string gWallMode;   // --wall exact|meshwave: vakaların turbulence.wall_distance'ı zorlanır (boş: vaka/varsayılan)

std::unique_ptr<CaseCtx> loadCase(const std::string& file, const std::string& nameOverride) {
    auto cc = std::make_unique<CaseCtx>();
    cc->cs = CaseSpec::load(file);
    if (!gWallMode.empty()) cc->cs.turb.wallDistance = gWallMode;
    cc->g = std::make_unique<Mesh>(cc->cs.loadMesh());
    std::vector<std::string> wrn;
    cc->cs.bind(*cc->g, wrn);
    cc->name = nameOverride.empty() ? std::filesystem::path(file).stem().string() : nameOverride;
    cc->name += "[" + cc->cs.turb.wallDistance + "]";
    return cc;
}

// çatal vakası (regresyon.py catal_vaka ile aynı tanım)
std::string writeCatalCase(const std::string& meshDir, const std::string& outDir) {
    const std::string f = outDir + "/catal_sst.json";
    std::ofstream o(f);
    o << R"({"schema":"oscar-private-case/1","mesh":{"type":"polyMesh","path":")"
      << std::filesystem::absolute(meshDir).string()
      << R"("},"physics":{"flow":true,"energy":false,"turbulence":"k-omega-sst"},)"
      << R"("turbulence":{"intensity":0.05,"length_scale":0.007},"fluid":{"rho":1.225,"mu":1.7894e-05},)"
      << R"("boundaries":{"inlet":{"type":"velocity-inlet","velocity_magnitude":5.0,"turbulent_intensity":0.05,"length_scale":0.007},)"
      << R"("outlet_ana":{"type":"pressure-outlet","pressure":0},"outlet_kat2":{"type":"pressure-outlet","pressure":0,"length_scale":0.0035},)"
      << R"("duvar":{"type":"wall"},"walls":{"type":"wall"}},)"
      << R"("numerics":{"convection":"linearUpwind","relax":{"U":0.7,"p":0.3,"turbulence":0.8}},)"
      << R"("control":{"iterations":10,"log_interval":100},"output":{"dir":"out_catal","vtu":false}})";
    return f;
}

}  // namespace

int main(int argc, char** argv) {
    std::string catal, outDir, jsonOut;
    std::vector<std::string> cases;
    std::vector<int> parts = {1, 2, 3, 4, 8}, tcpParts = {2, 4};
    std::vector<std::string> methods = {"rcb", "graph"};
    int pre = 5;
    bool mpi = false, bozma = true;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--out" && i + 1 < argc) outDir = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--tcp" && i + 1 < argc) tcpParts = parseList(argv[++i]);
        else if (a == "--no-tcp") tcpParts.clear();
        else if (a == "--methods" && i + 1 < argc) methods = parseNames(argv[++i]);
        else if (a == "--pre" && i + 1 < argc) pre = std::stoi(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else if (a == "--case" && i + 1 < argc) cases.push_back(argv[++i]);
        else if (a == "--no-bozma") bozma = false;
        else if (a == "--wall" && i + 1 < argc) gWallMode = argv[++i];
        else if (a == "--mpi") mpi = true;
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (outDir.empty()) { std::fprintf(stderr, "--out <dizin> gerekli\n"); return 2; }
    std::filesystem::create_directories(outDir);
    std::vector<std::pair<std::string, std::string>> list;   // (dosya, ad)
    for (const auto& c : cases) list.push_back({c, ""});
    if (!catal.empty()) list.push_back({writeCatalCase(catal, outDir), "catal"});
#ifdef OSCAR_WITH_MPI
    if (mpi) {
        MpiOptions mo;
        mo.recvTimeoutSec = 600;
        MpiComm c(&argc, &argv, mo);
        const int P = c.size();
        int rc = 0;
        try {
            if (c.rank() == 0) std::printf("OSCAR İP-8b4 türbülans MPI testi: %d rank | %s\n", P, MpiComm::libraryVersion().c_str());
            for (const auto& e : list) {
                // her süreç seri kahini kendisi hesaplar (aynı ikili, belirlenimli -> bit aynı)
                auto cc = loadCase(e.first, e.second);
                prepareCase(*cc, pre);
                for (const auto& mn : methods) {
                    const std::vector<int> part = makePart(*cc->g, P, partMethodFromString(mn));
                    RankOut r;
                    rankWork(c, *cc, part, true, r);
                    std::vector<long long> ll = {r.yBit, r.yN, r.initBad};
                    c.allreduce(ll, ReduceOp::Sum);
                    std::vector<double> yr = {r.yMaxRel};
                    c.allreduce(yr, ReduceOp::Max);
                    r.yBit = ll[0]; r.yN = ll[1]; r.initBad = ll[2]; r.yMaxRel = yr[0];
                    std::vector<double> ye = {r.yExactErr};
                    c.allreduce(ye, ReduceOp::Max);
                    r.yExactErr = ye[0];
                    if (c.rank() == 0)
                        reportRun(cc->name + " " + mn + " P=" + std::to_string(P) + " mpi", *cc, r, {}, true, false);
                }
            }
        } catch (const std::exception& e) {
            std::fprintf(stderr, "[rank %d] İSTİSNA: %s\n", c.rank(), e.what());
            c.abort(e.what());
        }
        if (c.rank() == 0) {
            std::printf("\nSONUÇ (MPI P=%d): %d geçti, %d başarısız\n", P, gPass, gFail);
            rc = gFail == 0 ? 0 : 1;
        }
        c.broadcast(&rc, sizeof rc, 0);
        c.finalize();
        return rc;
    }
#else
    if (mpi) { std::fprintf(stderr, "--mpi: bu ikili OSCAR_WITH_MPI olmadan derlendi\n"); return 2; }
#endif
    try {
        for (const auto& e : list) {
            const double t0 = now();
            auto cc = loadCase(e.first, e.second);
            prepareCase(*cc, pre);
            std::printf("\n== %s: %lld hücre, %lld iç yüz (seri hazırlık %d iterasyon, %.1f s; %zu PARCHECK noktası)\n",
                        cc->name.c_str(), (long long)cc->g->nCells, (long long)cc->g->nInternalFaces(), pre, now() - t0,
                        cc->refA.size());
            for (const auto& mn : methods) {
                const PartMethod pm = partMethodFromString(mn);
                HashList p1;
                for (int P : parts) {
                    if (label(P) > cc->g->nCells) continue;
                    const std::vector<int> part = makePart(*cc->g, P, pm);
                    const double t1 = now();
                    RankOut t;
                    if (!runThread(*cc, part, P, true, t)) continue;
                    if (P == 1) p1 = t.hashA;
                    reportRun(cc->name + " " + mn + " P=" + std::to_string(P) + " thread" + fmt(" (%.1fs)", now() - t1), *cc, t,
                              P == 1 ? HashList() : p1, true, false);
                    if (bozma && P == 2 && mn == methods[0]) {
                        Solver::testCorruptProcKernel = 1;
                        RankOut tb;
                        const bool ok = runThread(*cc, part, P, false, tb);
                        Solver::testCorruptProcKernel = 0;
                        if (ok) reportRun(cc->name + " " + mn + " P=2 thread BOZMA", *cc, tb, p1, false, true);
                    }
                }
                for (int P : tcpParts) {
                    if (label(P) > cc->g->nCells || P < 2) continue;
                    const std::vector<int> part = makePart(*cc->g, P, pm);
                    RankOut t;
                    if (runTcp(*cc, part, P, t)) reportRun(cc->name + " " + mn + " P=" + std::to_string(P) + " tcp", *cc, t, p1, false, false);
                }
            }
        }
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::printf("\nSONUÇ: %d geçti, %d başarısız\n", gPass, gFail);
    if (!jsonOut.empty()) {
        std::ofstream f(jsonOut);
        f << "{\"pass\":" << gPass << ",\"fail\":" << gFail << ",\"rows\":[" << gJson.str() << "\n]}\n";
    }
    return gFail == 0 ? 0 : 1;
}
