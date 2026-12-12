// OSCAR Private — İP-8b5 test sürücüsü: dağıtık enerji denklemi, kontrol akışı (run) ve yama raporları (reports).
// (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ). Betik: tests/par_energy_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_energy_main.cpp $(ls src/*.cpp | grep -v main.cpp)
//          -o par_energy_test      (OSCAR_PAR_CHECK süreç içinde 1'e ayarlanır)
// Kullanım: par_energy_test --case vaka.json [--case ...] [--parts 2,3,4] [--tcp-parts 2] [--no-tcp]
//
// Her vaka için (seri Solver = referans, Thread P ∈ parts, TCP P ∈ tcp-parts; ayrıca P=1 ParContext):
//   A) enerji matrisi: deterministik (global numaradan) U/p/T/φ/μt/kWall alanları kurulur; energyEquation() ilk iterasyonda koşulur;
//      solver'ın yazdığı PARCHECK energy_{diag,rhs,offabs,offsigned} özetleri serinin özetleriyle BİT AYNI olmalıdır
//      (RCB bölümleme ve ağı y yönünde dilimleyen bölümleme).
//   B) bozma: tek hücreye 1e-9 ekleme / tek işlemci yüzünde tek taraflı φ bozulması / (türbülans) halo μt bozulması özetleri DEĞİŞTİRMELİ.
//   C) reports(): yama değerleri seriyle bağıl <= 1e-12 (alan başına ölçekli), tüm rank'larda BİT AYNI; P=1 ParContext = seri bit aynı.
//   D) MassFlowInlet: giriş yaması birden çok rank'a bölünmüş; Ub/φ/inflowMass_ seri ile bit aynı (global yama alanı).
//   E) run() (yalnız saf iletim vakası): iterasyon sayısı/durum/yakınsama tüm rank'larda AYNI ve seri ile aynı; "Iter" satırları yalnız
//      rank 0'dan (satır sayısı seri ile aynı); history tüm rank'larda aynı; çözüm seri ile uyumlu.
//   F) .stop benzeri durdurma: stopRequested yalnız rank 0'da çağrılır; tüm rank'lar AYNI iterasyonda durur (durum 2).
//   G) NaN: tek rank'ta p'ye NaN -> tüm rank'lar AYNI iterasyonda "ıraksadı" Error'ı fırlatır.
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <sstream>
#include <thread>
#include <unistd.h>
#include <fcntl.h>

#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/communication/comm_tcp.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/parallel/context/parctx.hpp"
#include "../src/parallel/decomposition/partition.hpp"
#include "../src/solvers/simple/solver.hpp"

namespace oscar {
// Solver'ın friend'i: özel durumu kurar / enerji denklemini tek başına koşar
struct EnergyTestAccess {
    static void prepare(Solver& S, const ParContext* X, bool perturbMut) {
        const Mesh& m = S.m_;
        const label nI = m.nInternalFaces();
        auto G = [&](label c) { return X ? X->cellMap()[size_t(c)] : c; };
        auto GF = [&](label f) { return X ? m.globalFace(f) : f; };
        auto fS = [](double i) { return std::sin(0.37 * i) + 1e-3 * i; };
        for (label c = 0; c < m.nCells; ++c) {
            const double g = double(G(c));
            S.T[size_t(c)] = S.cs_.T0 + 5.0 * fS(g);
            if (S.cs_.flow) {
                S.U[size_t(c)] = Vec3(1.0 + 0.1 * fS(g + 5), 0.05 * fS(g + 7), S.skipDir_ == 2 ? 0.0 : 0.02 * fS(g + 9));
                if (S.skipDir_ >= 0) S.U[size_t(c)][S.skipDir_] = 0;
                S.p[size_t(c)] = 10.0 * fS(g + 3);
            }
            if (S.turbulent()) S.mut[size_t(c)] = 1e-3 * (1.5 + fS(g + 11));
        }
        if (S.turbulent())
            for (label f = nI; f < S.nPhys_; ++f) {
                const size_t bf = size_t(f - nI);
                const double gf = double(GF(f));
                S.mutb[bf] = 1e-3 * (1.5 + fS(gf + 13));
                S.kWall_[bf] = S.cs_.fluid.k * (1.4 + 0.2 * fS(gf + 17));
                S.yPlusb[bf] = 30.0 + 10.0 * fS(gf + 19);
            }
        if (S.cs_.flow) {
            for (label f = 0; f < nI; ++f) S.phi[size_t(f)] = 0.01 * (1.5 + fS(double(GF(f)) + 23)) * 1e-2;
            if (X)
                for (label f = S.nPhys_; f < m.nFaces(); ++f)
                    S.phi[size_t(f)] = double(m.globalFlip(f)) * 0.01 * (1.5 + fS(double(GF(f)) + 23)) * 1e-2;
            S.computeInletFluxes();
        }
        S.updateBoundaryValues();
        if (X && S.turbulent()) X->haloCells(S.mut, S.haloMut_, partag::kTurbulence);
        (void)perturbMut;
    }
    static void energy(Solver& S) { S.iter_ = 1; S.energyEquation(); }
    static void setP(Solver& S, label c, double v) { S.p[size_t(c)] = v; }
    static void bumpT(Solver& S, label c, double dv) { S.T[size_t(c)] += dv; }
    static void bumpPhiProc(Solver& S, label pf, double fac) { S.phi[size_t(S.nPhys_ + pf)] *= fac; }
    static void bumpHaloMut(Solver& S, label pf, double fac) { S.haloMut_[size_t(pf)] *= fac; }
    static double inflowMass(const Solver& S) { return S.inflowMass_; }
    static void scaleK(Solver& S, double fac) { S.cs_.fluid.k *= fac; }
};
}  // namespace oscar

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

int gFail = 0, gPass = 0;
void check(bool ok, const std::string& what) {
    if (ok) ++gPass;
    else { ++gFail; std::printf("  [HATA] %s\n", what.c_str()); }
}

// ---- stdout yakalama (süreç genelinde; thread/TCP arka uçları aynı süreçte)
struct Capture {
    int saved = -1;
    std::string path;
    explicit Capture(const std::string& tag) {
        std::fflush(stdout);
        path = "/tmp/par_energy_cap_" + std::to_string(::getpid()) + "_" + tag + ".txt";
        saved = ::dup(1);
        int fd = ::open(path.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0600);
        ::dup2(fd, 1);
        ::close(fd);
    }
    std::string finish() {
        std::fflush(stdout);
        ::dup2(saved, 1);
        ::close(saved);
        std::ifstream f(path);
        std::stringstream ss;
        ss << f.rdbuf();
        std::remove(path.c_str());
        return ss.str();
    }
};

std::map<std::string, std::string> parseParcheck(const std::string& txt) {
    std::map<std::string, std::string> m;
    std::stringstream ss(txt);
    std::string line;
    while (std::getline(ss, line)) {
        if (line.rfind("PARCHECK energy_", 0) != 0) continue;
        std::stringstream ls(line);
        std::string a, nm, h;
        ls >> a >> nm >> h;
        if (!m.count(nm)) m[nm] = h;   // ilk iterasyon
    }
    return m;
}
int countLines(const std::string& txt, const std::string& prefix) {
    int n = 0;
    std::stringstream ss(txt);
    std::string line;
    while (std::getline(ss, line))
        if (line.rfind(prefix, 0) == 0) ++n;
    return n;
}

// ---- arka uç: Thread veya TCP (aynı süreçte P iş parçacığı); hata -> metin
std::string runBackend(bool tcp, int P, const std::function<void(Comm&)>& fn) {
    if (!tcp) {
        try {
            ThreadWorld w(P, 120.0);
            w.run(fn);
        } catch (const std::exception& e) { return e.what(); }
        return "";
    }
    int port = 0;
    net::init();
    net::Socket l = net::listenOn("127.0.0.1", 0, port);
    net::closeSocket(l);
    std::vector<std::string> err(z(P));
    std::vector<std::thread> th;
    for (int r = 0; r < P; ++r)
        th.emplace_back([&, r] {
            try {
                TcpOptions o;
                o.rank = r;
                o.size = P;
                o.master = "127.0.0.1:" + std::to_string(port);
                o.token = "ip8b5-test-belirteci";
                o.connectTimeoutSec = 30;
                o.recvTimeoutSec = 120;
                std::unique_ptr<TcpComm> c = TcpComm::create(o);
                fn(*c);
                c->finalize();
            } catch (const std::exception& e) { err[z(r)] = e.what(); }
        });
    for (auto& t : th) t.join();
    for (auto& e : err)
        if (!e.empty()) return e;
    return "";
}

// ağı y yönünde P dilime böler (giriş yaması birden çok rank'a bölünür)
std::vector<int> ySlices(const Mesh& g, int P) {
    scalar lo = 1e300, hi = -1e300;
    for (label c = 0; c < g.nCells; ++c) { lo = std::min(lo, g.C[z(c)].y); hi = std::max(hi, g.C[z(c)].y); }
    std::vector<int> part(z(g.nCells));
    for (label c = 0; c < g.nCells; ++c)
        part[z(c)] = std::min(P - 1, int(P * (g.C[z(c)].y - lo) / std::max(hi - lo, 1e-300) * (1 - 1e-12)));
    return part;
}

struct World {
    std::string name;
    int P = 1;
    bool tcp = false;
    std::vector<int> part;
};

std::string tag(const World& w) { return w.name + " P=" + std::to_string(w.P) + (w.tcp ? " tcp" : " thread"); }

// ------------------------------------------------------------------ A, B: enerji matrisi özetleri
std::map<std::string, std::string> serialHashes(const Mesh& g, const CaseSpec& csB) {
    CaseSpec cs = csB;
    Capture cap("ser");
    {
        Solver S(g, cs);
        EnergyTestAccess::prepare(S, nullptr, false);
        EnergyTestAccess::energy(S);
    }
    return parseParcheck(cap.finish());
}

enum class Bozma { Yok, Sicaklik, PhiBirTaraf, HaloMut, KBirRank };

std::map<std::string, std::string> parHashes(const Mesh& g, const CaseSpec& csB, const World& w, Bozma bz, std::string& err) {
    Capture cap("par");
    err = runBackend(w.tcp, w.P, [&](Comm& c) {
        std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, w.part);
        CaseSpec cs = csB;
        Solver S(X->mesh(), cs, X.get());
        EnergyTestAccess::prepare(S, X.get(), false);
        if (bz == Bozma::Sicaklik && c.rank() == 0) EnergyTestAccess::bumpT(S, 0, 1e-9);
        if (bz == Bozma::PhiBirTaraf && c.rank() == 1 % c.size() && X->nProcFaces() > 0) EnergyTestAccess::bumpPhiProc(S, 0, 1.0000001);
        if (bz == Bozma::HaloMut && c.rank() == 0 && X->nProcFaces() > 0 && S.turbulent()) EnergyTestAccess::bumpHaloMut(S, 0, 1.001);
        if (bz == Bozma::KBirRank && c.rank() == c.size() - 1) EnergyTestAccess::scaleK(S, 1.0000001);
        EnergyTestAccess::energy(S);
    });
    return parseParcheck(cap.finish());
}

bool sameMaps(const std::map<std::string, std::string>& a, const std::map<std::string, std::string>& b, std::string& diff) {
    diff.clear();
    for (auto& e : a) {
        auto it = b.find(e.first);
        if (it == b.end() || it->second != e.second) diff += (diff.empty() ? "" : ",") + e.first;
    }
    for (auto& e : b)
        if (!a.count(e.first)) diff += (diff.empty() ? "" : ",") + e.first;
    return diff.empty();
}

// ------------------------------------------------------------------ C: reports
bool reportsClose(const std::vector<PatchReport>& a, const std::vector<PatchReport>& b, double rtol, std::string& msg) {
    if (a.size() != b.size()) { msg = "yama sayısı"; return false; }
    // alan başına ölçek: yamalar arası en büyük |değer|
    auto fields = [](const PatchReport& r) {
        return std::vector<double>{double(r.nFaces), r.area, r.massFlow, r.pAvg, r.TAvgArea, r.TAvgMass, r.heatRate, r.force.x, r.force.y,
                                   r.force.z, r.Uavg.x, r.Uavg.y, r.Uavg.z, r.forcePressure.x, r.forcePressure.y, r.forcePressure.z,
                                   r.forceViscous.x, r.forceViscous.y, r.forceViscous.z, r.yPlusAvg, r.yPlusMax};
    };
    const char* nm[] = {"nFaces", "area", "massFlow", "pAvg", "TAvgArea", "TAvgMass", "heatRate", "Fx", "Fy", "Fz", "Ux", "Uy", "Uz",
                        "fPx", "fPy", "fPz", "fVx", "fVy", "fVz", "yPlusAvg", "yPlusMax"};
    const size_t K = fields(a[0]).size();
    std::vector<double> sc(K, 0.0);
    for (auto& r : a) {
        auto f = fields(r);
        for (size_t k = 0; k < K; ++k) sc[k] = std::max(sc[k], std::fabs(f[k]));
    }
    bool ok = true;
    for (size_t i = 0; i < a.size(); ++i) {
        if (a[i].name != b[i].name || a[i].type != b[i].type) { msg = "ad/tür"; return false; }
        auto fa = fields(a[i]), fb = fields(b[i]);
        for (size_t k = 0; k < K; ++k) {
            const double tol = rtol * std::max(std::fabs(fa[k]), std::fabs(fb[k])) + rtol * 1e-3 * sc[k];
            if (!(std::fabs(fa[k] - fb[k]) <= tol)) {
                char buf[200];
                std::snprintf(buf, sizeof buf, "%s/%s: %.17g vs %.17g", a[i].name.c_str(), nm[k], fa[k], fb[k]);
                msg += (msg.empty() ? "" : "; ") + std::string(buf);
                ok = false;
            }
        }
    }
    return ok;
}
bool reportsBitEqual(const std::vector<PatchReport>& a, const std::vector<PatchReport>& b) {
    std::string m;
    if (a.size() != b.size()) return false;
    for (size_t i = 0; i < a.size(); ++i) {
        if (a[i].nFaces != b[i].nFaces) return false;
        const double x[] = {a[i].area, a[i].massFlow, a[i].pAvg, a[i].TAvgArea, a[i].TAvgMass, a[i].heatRate, a[i].force.x, a[i].force.y,
                            a[i].force.z, a[i].Uavg.x, a[i].Uavg.y, a[i].Uavg.z, a[i].forcePressure.x, a[i].forcePressure.y,
                            a[i].forcePressure.z, a[i].forceViscous.x, a[i].forceViscous.y, a[i].forceViscous.z, a[i].yPlusAvg, a[i].yPlusMax};
        const double y[] = {b[i].area, b[i].massFlow, b[i].pAvg, b[i].TAvgArea, b[i].TAvgMass, b[i].heatRate, b[i].force.x, b[i].force.y,
                            b[i].force.z, b[i].Uavg.x, b[i].Uavg.y, b[i].Uavg.z, b[i].forcePressure.x, b[i].forcePressure.y,
                            b[i].forcePressure.z, b[i].forceViscous.x, b[i].forceViscous.y, b[i].forceViscous.z, b[i].yPlusAvg, b[i].yPlusMax};
        for (size_t k = 0; k < sizeof x / sizeof x[0]; ++k)
            if (!sameD(x[k], y[k])) return false;
    }
    return true;
}

std::vector<PatchReport> serialReports(const Mesh& g, const CaseSpec& csB) {
    CaseSpec cs = csB;
    Solver S(g, cs);
    EnergyTestAccess::prepare(S, nullptr, false);
    return S.reports();
}

void testReports(const Mesh& g, const CaseSpec& csB, const World& w, const std::vector<PatchReport>& ref) {
    std::vector<std::vector<PatchReport>> got(z(w.P)), loc(z(w.P));
    std::string err = runBackend(w.tcp, w.P, [&](Comm& c) {
        std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, w.part);
        CaseSpec cs = csB;
        Solver S(X->mesh(), cs, X.get());
        EnergyTestAccess::prepare(S, X.get(), false);
        loc[z(c.rank())] = S.reports();          // yerel-kısmi (iletişimsiz)
        got[z(c.rank())] = S.globalReports();    // toplu, global
    });
    if (!err.empty()) { check(false, "reports " + tag(w) + ": " + err); return; }
    std::string msg;
    const bool k1 = reportsClose(ref, got[0], 1e-12, msg);
    check(k1, "reports " + tag(w) + " K1 (<=1e-12): " + msg);
    bool same = true;
    for (int r = 1; r < w.P; ++r) same = same && reportsBitEqual(got[0], got[z(r)]);
    check(same, "reports " + tag(w) + ": rank'lar arası bit aynı");
    {   // reports() yerel-kısmi: rank toplamları (alan, debi, ısı, kuvvetler) global ile uyuşur (foam_reports sözleşmesi)
        std::vector<PatchReport> sum = loc[0];
        for (size_t i = 0; i < sum.size(); ++i)
            for (int r = 1; r < w.P; ++r) {
                const PatchReport& q = loc[z(r)][i];
                sum[i].nFaces += q.nFaces; sum[i].area += q.area; sum[i].massFlow += q.massFlow; sum[i].heatRate += q.heatRate;
                sum[i].force += q.force; sum[i].forcePressure += q.forcePressure; sum[i].forceViscous += q.forceViscous;
            }
        std::vector<PatchReport> a = ref, b = got[0];   // yalnız toplam alanları karşılaştır
        for (size_t i = 0; i < a.size(); ++i) {
            for (PatchReport* q : {&a[i], &b[i], &sum[i]}) { q->pAvg = q->TAvgArea = q->TAvgMass = q->yPlusAvg = q->yPlusMax = 0; q->Uavg = Vec3(); }
            sum[i].name = a[i].name; sum[i].type = a[i].type;
        }
        std::string m2;
        const bool ok2 = reportsClose(a, sum, 1e-12, m2);
        check(ok2, "reports() yerel-kısmi toplamları (rank toplamı) = seri toplamlar " + tag(w) + ": " + m2);
    }
    if (w.P == 1) check(reportsBitEqual(ref, got[0]), "reports " + tag(w) + ": P=1 ParContext = seri (bit)");
    std::printf("  %-34s reports K1: %s, rank'lar aynı: %s\n", tag(w).c_str(), k1 ? "GEÇTİ" : "BAŞARISIZ", same ? "evet" : "HAYIR");
}

// ------------------------------------------------------------------ D: MassFlowInlet global alan
void testMassFlow(const Mesh& g, const CaseSpec& csB, const World& w) {
    CaseSpec csM = csB;
    const int pi = g.patchIndex("inlet");
    if (pi < 0) return;
    csM.boundaries[size_t(pi)].flow = FlowBc::MassFlowInlet;
    csM.boundaries[size_t(pi)].massFlow = 0.37;
    CaseSpec cs0 = csM;
    Solver S0(g, cs0);
    const label nI = g.nInternalFaces();
    std::atomic<long long> bad{0}, nIn{0};
    std::atomic<int> multi{0};
    std::vector<int> ranksWithInlet(z(w.P), 0);
    std::vector<double> inflow(z(w.P), 0.0);
    std::string err = runBackend(w.tcp, w.P, [&](Comm& c) {
        std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, w.part);
        CaseSpec cs = csM;
        Solver S(X->mesh(), cs, X.get());
        const Mesh& m = X->mesh();
        const Patch& pt = m.patches[size_t(pi)];
        if (pt.size > 0) ranksWithInlet[z(c.rank())] = 1;
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            const label gf = m.globalFace(f);
            const size_t bf = z(f - m.nInternalFaces()), gbf = z(gf - nI);
            const double flip = 1.0;
            auto cl = [](double a, double b) { return std::fabs(a - b) <= 1e-13 * std::fabs(b); };   // yama alanı gSum ağaç sırası
            bad += !(cl(S.Ub[bf].x, S0.Ub[gbf].x) && cl(S.Ub[bf].y, S0.Ub[gbf].y) && cl(S.Ub[bf].z, S0.Ub[gbf].z));
            bad += !cl(S.phi[z(f)], flip * S0.phi[z(gf)]);
            ++nIn;
        }
        // global giriş kütlesi seride: S0.inflowMass_; paralelde tüm rank'larda bit aynı
        {   // gSum ağaç sırası seri sıradan farklı: bağıl 1e-13 (tüm rank'larda aynı değer ayrıca denetlenir)
            const double a = EnergyTestAccess::inflowMass(S), b = EnergyTestAccess::inflowMass(S0);
            bad += !(std::fabs(a - b) <= 1e-13 * std::fabs(b));
            inflow[z(c.rank())] = a;
        }
        (void)multi;
    });
    if (!err.empty()) { check(false, "MassFlowInlet " + tag(w) + ": " + err); return; }
    int nr = 0;
    for (int v : ranksWithInlet) nr += v;
    check(bad.load() == 0, "MassFlowInlet " + tag(w) + ": Ub/phi/inflowMass_ seri ile bağıl <= 1e-13 (global yama alanı gSum) (uyumsuz " + std::to_string(bad.load()) + ")");
    bool sameInflow = true;
    for (int r = 1; r < w.P; ++r) sameInflow = sameInflow && sameD(inflow[z(r)], inflow[0]);
    check(sameInflow, "MassFlowInlet " + tag(w) + ": inflowMass_ tüm rank'larda bit aynı");
    if (w.name.find("/y") != std::string::npos) check(nr >= std::min(2, w.P), "MassFlowInlet " + tag(w) + ": giriş yaması birden çok rank'a bölünmüş (rank sayısı " + std::to_string(nr) + ")");
    std::printf("  %-34s MassFlowInlet: giriş yaması %d rank'ta, %lld yüz, uyumsuz %lld\n", tag(w).c_str(), nr, (long long)nIn.load(),
                (long long)bad.load());
}

// ------------------------------------------------------------------ E, F, G: run()
struct RunInfo {
    int status = -9, iters = 0;
    bool conv = false;
    double resT = 0;
    std::vector<std::string> hist;
    long long stopCalls = 0;
    std::string exc;
};

void testRun(const Mesh& g, const CaseSpec& csB, const World& w) {
    // referans: seri
    RunInfo ref;
    std::string serOut;
    {
        CaseSpec cs = csB;
        Capture cap("rs");
        Solver S(g, cs);
        ref.status = S.run(nullptr);
        ref.iters = S.iterationsDone();
        ref.conv = S.converged();
        ref.resT = S.lastResiduals().T;
        ref.hist = S.history();
        serOut = cap.finish();
    }
    const int serIterLines = countLines(serOut, "Iter ");
    std::vector<RunInfo> ri(z(w.P));
    std::vector<double> Tg(z(g.nCells), 0.0);
    Capture cap("rp");
    std::string err = runBackend(w.tcp, w.P, [&](Comm& c) {
        std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, w.part);
        CaseSpec cs = csB;
        Solver S(X->mesh(), cs, X.get());
        RunInfo& r = ri[z(c.rank())];
        r.status = S.run(nullptr);
        r.iters = S.iterationsDone();
        r.conv = S.converged();
        r.resT = S.lastResiduals().T;
        r.hist = S.history();
        for (label cl = 0; cl < X->nCells(); ++cl) Tg[z(X->cellMap()[z(cl)])] = S.T[z(cl)];
    });
    const std::string out = cap.finish();
    if (!err.empty()) { check(false, "run " + tag(w) + ": " + err); return; }
    bool same = true;
    for (int r = 1; r < w.P; ++r)
        same = same && ri[z(r)].status == ri[0].status && ri[z(r)].iters == ri[0].iters && ri[z(r)].conv == ri[0].conv &&
               sameD(ri[z(r)].resT, ri[0].resT) && ri[z(r)].hist == ri[0].hist;
    check(same, "run " + tag(w) + ": durum/iterasyon/kalıntı/history tüm rank'larda bit aynı");
    check(ri[0].status == ref.status && ri[0].iters == ref.iters && ri[0].conv == ref.conv,
          "run " + tag(w) + ": durum/iterasyon seri ile aynı (" + std::to_string(ri[0].status) + "/" + std::to_string(ri[0].iters) + " vs " +
              std::to_string(ref.status) + "/" + std::to_string(ref.iters) + ")");
    check(countLines(out, "Iter ") == serIterLines, "run " + tag(w) + ": 'Iter' satırı yalnız rank 0'dan (" + std::to_string(countLines(out, "Iter ")) +
                                                      " vs seri " + std::to_string(serIterLines) + ")");
    check(countLines(out, "YAKINSADI") == countLines(serOut, "YAKINSADI"), "run " + tag(w) + ": YAKINSADI yalnız bir kez");
    // çözüm: seri ile uyumlu
    double mx = 0, sc = 0;
    {
        CaseSpec cs = csB;
        Capture cap2("r2");
        Solver S(g, cs);
        S.run(nullptr);
        (void)cap2.finish();
        for (label c = 0; c < g.nCells; ++c) {
            mx = std::max(mx, std::fabs(S.T[z(c)] - Tg[z(c)]));
            sc = std::max(sc, std::fabs(S.T[z(c)] - csB.T0));
        }
    }
    check(mx <= 1e-8 * std::max(sc, 1.0), "run " + tag(w) + ": T seri ile uyumlu (maks fark " + std::to_string(mx) + ", ölçek " + std::to_string(sc) + ")");
    std::printf("  %-34s run: durum %d, %d iterasyon, kalıntı rank'larda aynı: %s, T farkı %.2e\n", tag(w).c_str(), ri[0].status, ri[0].iters,
                same ? "evet" : "HAYIR", mx);
}

void testStop(const Mesh& g, const CaseSpec& csB, const World& w) {
    CaseSpec csN = csB;
    csN.ctl.tolT = 0.0;   // hiç yakınsamaz: yalnız durdurma sonlandırır
    csN.ctl.iterations = 40;
    const int stopAt = 7;
    // seri referans
    int serStatus = -1, serIter = -1;
    {
        CaseSpec cs = csN;
        Capture cap("st0");
        Solver S(g, cs);
        int calls = 0;
        serStatus = S.run([&] { return ++calls == stopAt; });
        serIter = S.iterationsDone();
        (void)cap.finish();
    }
    std::vector<std::atomic<int>> calls(z(w.P));
    for (auto& a : calls) a = 0;
    std::vector<int> st(z(w.P), -1), it(z(w.P), -1);
    Capture cap("st1");
    std::string err = runBackend(w.tcp, w.P, [&](Comm& c) {
        std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, w.part);
        CaseSpec cs = csN;
        Solver S(X->mesh(), cs, X.get());
        const int r = c.rank();
        st[z(r)] = S.run([&] { return ++calls[z(r)] == stopAt; });
        it[z(r)] = S.iterationsDone();
    });
    const std::string out = cap.finish();
    if (!err.empty()) { check(false, "durdurma " + tag(w) + ": " + err); return; }
    bool all = true, onlyMaster = true;
    for (int r = 0; r < w.P; ++r) {
        all = all && st[z(r)] == 2 && it[z(r)] == stopAt;
        if (r > 0) onlyMaster = onlyMaster && calls[z(r)].load() == 0;
    }
    check(all && serStatus == 2 && serIter == stopAt, "durdurma " + tag(w) + ": tüm rank'lar " + std::to_string(stopAt) + ". iterasyonda durum 2 ile durdu");
    check(onlyMaster && calls[0].load() == stopAt, "durdurma " + tag(w) + ": stopRequested yalnız rank 0'da çağrıldı (" + std::to_string(calls[0].load()) + " kez)");
    check(countLines(out, "DURDURULDU") == 1, "durdurma " + tag(w) + ": DURDURULDU tek satır (rank 0)");
    std::printf("  %-34s durdurma: tüm rank'lar %d. iterasyonda durdu: %s, stopRequested yalnız rank 0: %s\n", tag(w).c_str(), stopAt, all ? "evet" : "HAYIR",
                onlyMaster ? "evet" : "HAYIR");
}

void testNaN(const Mesh& g, const CaseSpec& csB, const World& w) {
    CaseSpec csN = csB;
    csN.ctl.tolT = 0.0;
    csN.ctl.iterations = 10;
    std::vector<int> thrown(z(w.P), 0), iter(z(w.P), -1);
    Capture cap("nan");
    std::string err = runBackend(w.tcp, w.P, [&](Comm& c) {
        std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, w.part);
        CaseSpec cs = csN;
        Solver S(X->mesh(), cs, X.get());
        if (c.rank() == c.size() - 1) EnergyTestAccess::setP(S, 0, std::nan(""));
        try {
            S.run(nullptr);
        } catch (const Error& e) {
            thrown[z(c.rank())] = std::string(e.what()).find("ıraksadı") != std::string::npos ? 1 : 2;
            iter[z(c.rank())] = S.iterationsDone();
        }
    });
    (void)cap.finish();
    if (!err.empty()) { check(false, "NaN " + tag(w) + ": " + err); return; }
    bool all = true;
    for (int r = 0; r < w.P; ++r) all = all && thrown[z(r)] == 1 && iter[z(r)] == iter[0];
    check(all, "NaN " + tag(w) + ": tek rank'taki NaN tüm rank'larda aynı iterasyonda 'ıraksadı' Error'ı");
    std::printf("  %-34s NaN: tüm rank'lar aynı iterasyonda (%d) hata fırlattı: %s\n", tag(w).c_str(), iter[0], all ? "evet" : "HAYIR");
}

}  // namespace

int main(int argc, char** argv) {
    ::setenv("OSCAR_PAR_CHECK", "1", 1);
    std::vector<std::string> cases;
    std::vector<int> parts = {2, 3, 4}, tcpParts = {2};
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--case" && i + 1 < argc) cases.push_back(argv[++i]);
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--tcp-parts" && i + 1 < argc) tcpParts = parseList(argv[++i]);
        else if (a == "--no-tcp") tcpParts.clear();
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (cases.empty()) { std::fprintf(stderr, "--case gerekli\n"); return 2; }
    try {
        for (const std::string& cf : cases) {
            CaseSpec cs = CaseSpec::load(cf);
            Mesh g = cs.loadMesh();
            std::vector<std::string> wrn;
            cs.bind(g, wrn);
            const std::string nm = cf.substr(cf.find_last_of('/') + 1);
            std::printf("\n== %s: %lld hücre, flow=%d turb=%d\n", nm.c_str(), (long long)g.nCells, int(cs.flow), int(cs.turb.on()));
            const double t0 = now();
            const auto ref = serialHashes(g, cs);
            check(ref.size() == 4, nm + ": seri PARCHECK energy_* satırları (4)");
            std::string h;
            for (auto& e : ref) h += e.first.substr(7) + "=" + e.second.substr(0, 8) + " ";
            std::printf("  seri özetleri: %s\n", h.c_str());
            const auto repRef = serialReports(g, cs);
            std::vector<World> ws;
            auto mk = [&](int P, bool tcp, const std::string& pn) {
                World w;
                w.P = P;
                w.tcp = tcp;
                w.name = nm + "/" + pn;
                PartOptions opt;
                w.part = P == 1 ? std::vector<int>(z(g.nCells), 0)
                                : (pn == "y" ? ySlices(g, P) : partition(g, P, PartMethod::RCB, opt));
                return w;
            };
            ws.push_back(mk(1, false, "rcb"));
            for (int P : parts) { ws.push_back(mk(P, false, "rcb")); ws.push_back(mk(P, false, "y")); }
            for (int P : tcpParts) ws.push_back(mk(P, true, "rcb"));
            for (const World& w : ws) {
                std::string err, diff;
                const auto got = parHashes(g, cs, w, Bozma::Yok, err);
                if (!err.empty()) { check(false, "matris " + tag(w) + ": " + err); continue; }
                const bool ok = sameMaps(ref, got, diff);
                check(ok, "matris " + tag(w) + ": PARCHECK özetleri seri ile bit aynı; farklı: " + diff);
                std::printf("  %-34s matris özetleri seri ile bit aynı (%zu): %s\n", tag(w).c_str(), got.size(), ok ? "GEÇTİ" : ("BAŞARISIZ [" + diff + "]").c_str());
                testReports(g, cs, w, repRef);
            }
            // B) bozma (P=2, y dilimi)
            {
                World w = mk(2, false, "y");
                for (Bozma bz : {Bozma::Sicaklik, Bozma::PhiBirTaraf, Bozma::HaloMut, Bozma::KBirRank}) {
                    if (bz == Bozma::HaloMut && !cs.turb.on()) continue;
                    if ((bz == Bozma::Sicaklik || bz == Bozma::PhiBirTaraf) && !cs.flow) continue;   // saf iletimde T/phi matrise girmez
                    std::string err, diff;
                    const auto got = parHashes(g, cs, w, bz, err);
                    const bool same = err.empty() && sameMaps(ref, got, diff);
                    const char* nmz = bz == Bozma::Sicaklik ? "T[0]+=1e-9" : bz == Bozma::PhiBirTaraf ? "tek taraflı proc-yüz phi" : bz == Bozma::HaloMut ? "halo mut" : "k yalnız son rank'ta";
                    check(!same, std::string("bozma (") + nmz + "): özetler DEĞİŞMELİ");
                    std::printf("  bozma %-26s özetler değişti: %s [%s]\n", nmz, same ? "HAYIR (test kör!)" : "evet", diff.c_str());
                }
            }
            // D) MassFlowInlet (yalnız akış vakaları)
            if (cs.flow) {
                testMassFlow(g, cs, mk(2, false, "y"));
                testMassFlow(g, cs, mk(4, false, "y"));
                testMassFlow(g, cs, mk(3, false, "rcb"));
            }
            // E-G) run (yalnız saf iletim: akış çözücüleri bu pakette yok)
            if (!cs.flow) {
                for (const World& w : ws) testRun(g, cs, w);
                testStop(g, cs, mk(2, false, "y"));
                testStop(g, cs, mk(4, false, "rcb"));
                testNaN(g, cs, mk(3, false, "rcb"));
                if (!tcpParts.empty()) testStop(g, cs, mk(2, true, "rcb"));
            }
            std::printf("  (%s: %.1f s)\n", nm.c_str(), now() - t0);
        }
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::printf("\nSONUÇ: %d geçti, %d başarısız\n", gPass, gFail);
    return gFail == 0 ? 0 : 1;
}
