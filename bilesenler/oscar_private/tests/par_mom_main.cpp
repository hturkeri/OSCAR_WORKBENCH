// OSCAR Private — İP-8b2 test sürücüsü: dağıtık momentum tahmincisi + gradyanlar (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ).
// Betik: tests/par_mom_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_mom_main.cpp $(ls src/*.cpp | grep -v main.cpp)
//          -o par_mom_test      (MPI: mpicxx ... -DOSCAR_WITH_MPI; mpirun -np P par_mom_test --mpi ...)
// Kullanım: par_mom_test --case vaka.json [--case ...] [--parts 1,2,3,4,8] [--tcp-parts 2,4] [--methods rcb,graph]
//                        [--no-tcp] [--no-bozma] [--mpi]
// Her vaka için seri (ParContext'siz) Solver referansı ve her (P, ayrıştırma yöntemi, arka uç) için ParContext + Solver
// kurulur; iki alan kipi:
//   bas   kurucu alanları (ilk iterasyon durumu)
//   pert  belirlenimli bozulmuş alanlar: U(C), iç/işlemci yüzü phi = ρ U(Cf)·Sf (global yön; yerel = sign*global) — düzgün
//         başlangıç alanında ∇U ~ 0 olduğundan işleçleri gerçekten sınar.
// Türbülanslı vakalarda mut/mutb her iki kipte belirlenimli işlevle verilir (k/ω başlangıcının global ortalaması
// türbülans paketinde; momentum testi girdisini ondan bağımsız tutar).
// Denetimler (her rank, global hücre/yüz eşlemesiyle seri referansa karşı BİT düzeyinde):
//   M1 ∇U (gradU_[3]); M2 köşegen (gevşetme sonrası); M3 iç yüz üst/alt katsayıları; M4 arayüz katsayıları
//   (sahip rolü: seri üst, komşu rolü: seri alt); M5 HbyA ve M6 rAUV — çözüm atlanmış kipte (solU.tolerance = 1e300:
//   U değişmez, HbyA işleci H3 halo'su ile sınanır).
//   K2 (bilgi): gerçek BiCGStab çözümü sonrası max|U − U_seri| / max|U_seri| (vaka çözücü ayarı ve sıkı çözüm: tolerans
//   1e-14, relTol 0) ve başlangıç kalıntısı farkı.
// OSCAR_PAR_CHECK=1 iken momentumPredictor ilk iterasyonda "PARCHECK mom_*" satırları basar; sürücü her koşudan önce
// "KOSU <vaka>/<kip> <etiket>" satırı yazar; betik her (vaka/kip) için tüm özetlerin seri ile aynı olduğunu denetler.
// Bozma (--no-bozma yoksa): Solver::parTestSkipHalo_ = 1 (H1 U), 2 (H2 ∇U), 3 (H3 çözülmüş U) ile ilk işlemci yüzü
// halo değeri atlanır; ilgili denetim(ler) uyumsuzluk VERMELİDİR ("KOSU ... BOZMA<k>" satırı, betik özet farkı arar).
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <map>
#include <memory>
#include <sstream>
#include <thread>

#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/communication/comm_tcp.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/parallel/context/parctx.hpp"
#include "../src/parallel/decomposition/partition.hpp"
#include "../src/solvers/simple/solver.hpp"
#ifdef OSCAR_WITH_MPI
#include "../src/parallel/communication/comm_mpi.hpp"
#endif

namespace oscar {
// Solver iç durumuna test erişimi (solver.hpp: friend struct SolverTestAccess)
struct SolverTestAccess {
    static void momentum(Solver& s) { s.momentumPredictor(); }
    static void updateBoundary(Solver& s) { s.updateBoundaryValues(); }
    static std::vector<Vec3>& gradU(Solver& s, int i) { return s.gradU_[i]; }
    static LduMatrix& MU(Solver& s) { return *s.MU_; }
    static std::vector<Vec3>& HbyA(Solver& s) { return s.HbyA_; }
    static std::vector<scalar>& rAUV(Solver& s) { return s.rAUV_; }
    static int skipDir(const Solver& s) { return s.skipDir_; }
    static int& iter(Solver& s) { return s.iter_; }
    static int& skipHalo(Solver& s) { return s.parTestSkipHalo_; }
    static Residuals& res(Solver& s) { return s.res_; }
};
}  // namespace oscar

using namespace oscar;
using SA = SolverTestAccess;

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }
bool sameD(double a, double b) { return std::memcmp(&a, &b, sizeof(double)) == 0; }
bool sameV(const Vec3& a, const Vec3& b) { return std::memcmp(&a, &b, sizeof(Vec3)) == 0; }
double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
std::vector<std::string> split(const std::string& s) {
    std::vector<std::string> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(t);
    return v;
}

// ------------------------------------------------------------------ vaka fikstürü (global ağ yalnız test tarafında)
struct CaseFx {
    std::string name;
    CaseSpec cs;   // bind edilmiş
    Mesh g;
    Vec3 lo, len;   // sınır kutusu
    scalar Uref = 1.0;
};

// belirlenimli alanlar (konumdan; seri ve paralel bit aynı girdiler)
Vec3 fU(const CaseFx& fx, const Vec3& x) {
    const scalar a = (x.x - fx.lo.x) / fx.len.x, b = (x.y - fx.lo.y) / fx.len.y, c = (x.z - fx.lo.z) / fx.len.z;
    return fx.Uref * Vec3(1.0 + 0.3 * std::sin(6.1 * a + 2.3 * b) + 0.1 * std::cos(4.7 * c),
                          0.2 * std::cos(5.3 * b + 1.7 * a) + 0.05 * std::sin(3.1 * c),
                          0.15 * std::sin(4.1 * c + 2.9 * a + 1.3 * b));
}
scalar fMut(const CaseFx& fx, const Vec3& x) {
    const scalar a = (x.x - fx.lo.x) / fx.len.x, b = (x.y - fx.lo.y) / fx.len.y;
    return fx.cs.fluid.mu * (2.0 + 1.5 * std::sin(3.7 * a + 5.9 * b) + 0.7 * std::cos(2.2 * b));
}

// Kurucu durumu (U, phi): her koşudan önce geri yüklenir (momentum U'yu değiştirir)
struct Init {
    std::vector<Vec3> U;
    std::vector<scalar> phi;
};

// Alan kipini uygula (önce kurucu durumunu geri yükler). X == nullptr: seri.
void prepare(Solver& S, const Init& in, const Mesh& m, const ParContext* X, const CaseFx& fx, bool pert) {
    S.U = in.U;
    S.phi = in.phi;
    const int sd = SA::skipDir(S);
    const label nI = m.nInternalFaces();
    if (pert) {
        for (label c = 0; c < m.nCells; ++c) {
            Vec3 u = fU(fx, m.C[z(c)]);
            if (sd >= 0) u[sd] = 0;
            S.U[z(c)] = u;
        }
        auto phiOf = [&](const Vec3& cf, const Vec3& sfG) {
            Vec3 u = fU(fx, cf);
            if (sd >= 0) u[sd] = 0;
            return fx.cs.fluid.rho * dot(u, sfG);
        };
        for (label f = 0; f < nI; ++f) S.phi[z(f)] = phiOf(m.Cf[z(f)], m.Sf[z(f)]);
        if (X)
            for (label pf = 0; pf < X->nProcFaces(); ++pf) {
                const label f = X->nPhysFaces() + pf;
                const ProcFaceGeom& g = X->procGeom(pf);
                const scalar pg = phiOf(m.Cf[z(f)], g.Sf);
                S.phi[z(f)] = g.sign > 0 ? pg : -pg;
            }
    }
    SA::updateBoundary(S);
    if (S.turbulent()) {
        for (label c = 0; c < m.nCells; ++c) S.mut[z(c)] = fMut(fx, m.C[z(c)]);
        const label nPh = X ? X->nPhysFaces() : m.nFaces();
        for (label f = nI; f < nPh; ++f) S.mutb[z(f - nI)] = fMut(fx, m.Cf[z(f)]);
    }
}

// kip: 0 çözüm atlanır (solU.tolerance = 1e300), 1 vaka ayarları, 2 sıkı çözüm (tolerans 1e-14, relTol 0, 5000 iterasyon)
void runMom(Solver& S, CaseSpec& cs, int kip, bool check) {
    const SolverControls keep = cs.num.solU;
    if (kip == 0) cs.num.solU.tolerance = 1e300;   // ilk kalıntı < tolerans -> x değişmez
    if (kip == 2) {
        cs.num.solU.tolerance = 1e-14;
        cs.num.solU.relTol = 0;
        cs.num.solU.maxIter = 5000;
    }
    SA::iter(S) = check ? 0 : 7;                    // PARCHECK yalnız iter_ <= 1
    SA::momentum(S);
    cs.num.solU = keep;
}

struct Ref {
    std::vector<Vec3> gradU[3], HbyA, Usol, UsolT;
    std::vector<scalar> diag, upper, lower, rAUV;
    scalar resU[3] = {0, 0, 0};
};

void buildRef(const CaseFx& fx, bool pert, Ref& r) {
    CaseSpec cs = fx.cs;
    Solver S(fx.g, cs);
    const Init in{S.U, S.phi};
    prepare(S, in, fx.g, nullptr, fx, pert);
    runMom(S, cs, 0, true);
    for (int i = 0; i < 3; ++i) r.gradU[i] = SA::gradU(S, i);
    const LduMatrix& M = SA::MU(S);
    r.diag = M.diag;
    r.upper = M.upper;
    r.lower = M.lower;
    r.HbyA = SA::HbyA(S);
    r.rAUV = SA::rAUV(S);
    prepare(S, in, fx.g, nullptr, fx, pert);
    runMom(S, cs, 1, false);
    r.Usol = S.U;
    for (int i = 0; i < 3; ++i) r.resU[i] = SA::res(S).U[i];
    prepare(S, in, fx.g, nullptr, fx, pert);
    runMom(S, cs, 2, false);
    r.UsolT = S.U;
}

// ------------------------------------------------------------------ rank başına denetim
struct Acc {
    std::vector<std::pair<std::string, long long>> c;
    double dU = 0, Umax = 0, dRes = 0, dUT = 0;
    void add(const std::string& k, long long bad) {
        for (auto& e : c)
            if (e.first == k) { e.second += bad; return; }
        c.push_back({k, bad});
    }
};

void rankRun(Comm& comm, const CaseFx& fx, const std::vector<int>& part, bool pert, const Ref& ref, int bozma, Acc& acc) {
    std::unique_ptr<ParContext> X = ParContext::fromDecompose(comm, fx.g, part);
    CaseSpec cs = fx.cs;
    Solver S(X->mesh(), cs, X.get());
    const Mesh& m = X->mesh();
    const label nI = m.nInternalFaces(), nPh = X->nPhysFaces();
    SA::skipHalo(S) = bozma;
    const Init in{S.U, S.phi};
    prepare(S, in, m, X.get(), fx, pert);
    runMom(S, cs, 0, true);
    long long bG = 0, bD = 0, bH = 0, bR = 0, bUp = 0, bIf = 0;
    const LduMatrix& M = SA::MU(S);
    for (label c = 0; c < m.nCells; ++c) {
        const size_t G = z(X->cellMap()[z(c)]);
        for (int i = 0; i < 3; ++i) bG += !sameV(SA::gradU(S, i)[z(c)], ref.gradU[i][G]);
        bD += !sameD(M.diag[z(c)], ref.diag[G]);
        bH += !sameV(SA::HbyA(S)[z(c)], ref.HbyA[G]);
        bR += !sameD(SA::rAUV(S)[z(c)], ref.rAUV[G]);
    }
    for (label f = 0; f < nI; ++f) {
        const size_t gf = z(m.globalFace(f));
        bUp += !(sameD(M.upper[z(f)], ref.upper[gf]) && sameD(M.lower[z(f)], ref.lower[gf]));
    }
    {
        label pf = 0;
        for (const LduInterface& itf : M.interfaces)
            for (size_t q = 0; q < itf.coeffs.size(); ++q, ++pf) {
                const label f = nPh + pf;
                const size_t gf = z(m.globalFace(f));
                const double r = X->procGeom(pf).sign > 0 ? ref.upper[gf] : ref.lower[gf];
                bIf += !sameD(itf.coeffs[q], r);
            }
        bIf += pf != X->nProcFaces();
        bIf += M.comm() == nullptr && X->parallel();
    }
    acc.add("M1 gradU = seri", bG);
    acc.add("M2 köşegen = seri", bD);
    acc.add("M3 iç yüz üst/alt = seri", bUp);
    acc.add("M4 arayüz katsayıları = seri üst/alt (global rol)", bIf);
    acc.add("M5 HbyA (çözüm atlanmış) = seri", bH);
    acc.add("M6 rAUV = seri", bR);
    // gerçek çözüm (K2)
    prepare(S, in, m, X.get(), fx, pert);
    runMom(S, cs, 1, false);
    double dU = 0, um = 0;
    for (label c = 0; c < m.nCells; ++c) {
        const size_t G = z(X->cellMap()[z(c)]);
        dU = std::max(dU, mag(S.U[z(c)] - ref.Usol[G]));
        um = std::max(um, mag(ref.Usol[G]));
    }
    double dr = 0;
    for (int i = 0; i < 3; ++i)
        dr = std::max(dr, std::fabs(SA::res(S).U[i] - ref.resU[i]) / std::max(std::fabs(ref.resU[i]), 1e-300));
    acc.dU = dU;
    acc.Umax = um;
    acc.dRes = dr;
    // sıkı çözüm: arayüzlü dağıtık BiCGStab doğru sisteme yakınsıyor mu (fark yuvarlama düzeyine inmeli)
    prepare(S, in, m, X.get(), fx, pert);
    runMom(S, cs, 2, false);
    double dT = 0;
    for (label c = 0; c < m.nCells; ++c) dT = std::max(dT, mag(S.U[z(c)] - ref.UsolT[z(X->cellMap()[z(c)])]));
    acc.dUT = dT;
}

// ------------------------------------------------------------------ raporlama
int gFail = 0, gPass = 0;

// bozma > 0: en az bir denetim uyumsuzluk vermeli (beklenen); kaçırılırsa hata
void report(const std::string& tag, const std::vector<Acc>& perRank, double sec, int bozma) {
    Acc tot;
    for (const Acc& a : perRank) {
        for (auto& e : a.c) tot.add(e.first, e.second);
        tot.dU = std::max(tot.dU, a.dU);
        tot.Umax = std::max(tot.Umax, a.Umax);
        tot.dRes = std::max(tot.dRes, a.dRes);
        tot.dUT = std::max(tot.dUT, a.dUT);
    }
    int nBad = 0;
    std::string badList;
    for (auto& e : tot.c)
        if (e.second != 0) {
            ++nBad;
            badList += " [" + e.first + ": " + std::to_string(e.second) + "]";
        }
    const double k2 = tot.dU / std::max(tot.Umax, 1e-300);
    if (bozma == 0) {
        if (nBad) { ++gFail; std::printf("  [HATA] %s:%s\n", tag.c_str(), badList.c_str()); }
        else ++gPass;
        std::printf("  %-44s %zu denetim %s | K2 max|ΔU|/max|U|: vaka çözücüsü %.2e, sıkı çözüm %.2e; ilk kalıntı bağıl farkı %.1e (%.2f s)\n",
                    tag.c_str(), tot.c.size(), nBad ? "BAŞARISIZ" : "BİT AYNI", k2, tot.dUT / std::max(tot.Umax, 1e-300), tot.dRes, sec);
    } else {
        const bool ok = nBad > 0;
        ok ? ++gPass : ++gFail;
        std::printf("  %-44s bozma H%d -> %s:%s\n", tag.c_str(), bozma, ok ? "YAKALANDI (GEÇTİ)" : "YAKALANMADI (BAŞARISIZ)",
                    badList.c_str());
    }
    std::fflush(stdout);
}

std::vector<int> makePart(const Mesh& g, int P, const std::string& method) {
    if (P == 1) return std::vector<int>(z(g.nCells), 0);
    PartOptions opt;
    return partition(g, P, partMethodFromString(method), opt);
}

void header(const std::string& caseName, bool pert, const std::string& lab) {
    std::printf("KOSU %s/%s %s\n", caseName.c_str(), pert ? "pert" : "bas", lab.c_str());
    std::fflush(stdout);
}

void runThread(const CaseFx& fx, int P, const std::string& method, bool pert, const Ref& ref, int bozma) {
    const std::vector<int> part = makePart(fx.g, P, method);
    const std::string lab = "P=" + std::to_string(P) + " thread " + method + (bozma ? " BOZMA" + std::to_string(bozma) : "");
    header(fx.name, pert, lab);
    const double t0 = now();
    std::vector<Acc> acc(z(P));
    std::string err;
    try {
        ThreadWorld w(P, 300.0);
        w.run([&](Comm& c) { rankRun(c, fx, part, pert, ref, bozma, acc[z(c.rank())]); });
    } catch (const std::exception& e) { err = e.what(); }
    if (!err.empty()) { std::printf("  [HATA] %s %s: %s\n", fx.name.c_str(), lab.c_str(), err.c_str()); ++gFail; return; }
    report(fx.name + "/" + (pert ? "pert " : "bas ") + lab, acc, now() - t0, bozma);
}

void runTcp(const CaseFx& fx, int P, const std::string& method, bool pert, const Ref& ref) {
    const std::vector<int> part = makePart(fx.g, P, method);
    const std::string lab = "P=" + std::to_string(P) + " tcp " + method;
    header(fx.name, pert, lab);
    const double t0 = now();
    int port = 0;
    net::init();
    net::Socket l = net::listenOn("127.0.0.1", 0, port);
    net::closeSocket(l);
    std::vector<Acc> acc(z(P));
    std::vector<std::string> err(z(P));
    std::vector<std::thread> th;
    for (int r = 0; r < P; ++r)
        th.emplace_back([&, r] {
            try {
                TcpOptions o;
                o.rank = r;
                o.size = P;
                o.master = "127.0.0.1:" + std::to_string(port);
                o.token = "ip8b2-test-belirteci";
                o.connectTimeoutSec = 30;
                o.recvTimeoutSec = 300;
                o.deadAfterSec = 0;
                std::unique_ptr<TcpComm> c = TcpComm::create(o);
                rankRun(*c, fx, part, pert, ref, 0, acc[z(r)]);
                c->finalize();
            } catch (const std::exception& e) { err[z(r)] = e.what(); }
        });
    for (auto& t : th) t.join();
    for (int r = 0; r < P; ++r)
        if (!err[z(r)].empty()) {
            std::printf("  [HATA] tcp %s P=%d rank %d: %s\n", fx.name.c_str(), P, r, err[z(r)].c_str());
            ++gFail;
            return;
        }
    report(fx.name + "/" + (pert ? "pert " : "bas ") + lab, acc, now() - t0, 0);
}

std::unique_ptr<CaseFx> loadCase(const std::string& file) {
    auto fx = std::make_unique<CaseFx>();
    fx->name = std::filesystem::path(file).stem().string();
    fx->cs = CaseSpec::load(file);
    fx->g = fx->cs.loadMesh();
    std::vector<std::string> wrn;
    fx->cs.bind(fx->g, wrn);
    if (label(fx->g.C.size()) != fx->g.nCells) fx->g.computeGeometry();
    Vec3 lo(1e300, 1e300, 1e300), hi(-1e300, -1e300, -1e300);
    for (const Vec3& c : fx->g.C)
        for (int i = 0; i < 3; ++i) { lo[i] = std::min(lo[i], c[i]); hi[i] = std::max(hi[i], c[i]); }
    fx->lo = lo;
    fx->len = Vec3(std::max(hi.x - lo.x, 1e-12), std::max(hi.y - lo.y, 1e-12), std::max(hi.z - lo.z, 1e-12));
    fx->Uref = std::max(mag(fx->cs.U0), 0.1);
    for (const BoundarySpec& b : fx->cs.boundaries) fx->Uref = std::max(fx->Uref, std::fabs(b.velocityMagnitude));
    return fx;
}

std::vector<int> toInts(const std::string& s) {
    std::vector<int> v;
    for (auto& t : split(s)) v.push_back(std::stoi(t));
    return v;
}

}  // namespace

int main(int argc, char** argv) {
    std::vector<std::string> cases;
    std::vector<int> parts = {1, 2, 3, 4, 8}, tcpParts = {2, 4};
    std::vector<std::string> methods = {"rcb", "graph"};
    bool tcp = true, mpi = false, bozma = true;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--case" && i + 1 < argc) cases.push_back(argv[++i]);
        else if (a == "--parts" && i + 1 < argc) parts = toInts(argv[++i]);
        else if (a == "--tcp-parts" && i + 1 < argc) tcpParts = toInts(argv[++i]);
        else if (a == "--methods" && i + 1 < argc) methods = split(argv[++i]);
        else if (a == "--no-tcp") tcp = false;
        else if (a == "--no-bozma") bozma = false;
        else if (a == "--mpi") mpi = true;
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (cases.empty()) { std::fprintf(stderr, "en az bir --case vaka.json gerekli\n"); return 2; }
#ifdef OSCAR_WITH_MPI
    if (mpi) {
        MpiOptions mo;
        mo.recvTimeoutSec = 600;
        MpiComm c(&argc, &argv, mo);
        const int P = c.size();
        int rc = 0;
        try {
            if (c.rank() == 0) std::printf("OSCAR İP-8b2 momentum MPI testi: %d rank | %s\n", P, MpiComm::libraryVersion().c_str());
            for (const std::string& cf : cases) {
                std::unique_ptr<CaseFx> fx = loadCase(cf);
                for (int pm = 0; pm < 2; ++pm) {
                    const bool pert = pm == 1;
                    Ref ref;
                    if (c.rank() == 0) header(fx->name, pert, "seri");
                    buildRef(*fx, pert, ref);   // her süreç kendi seri referansını kurar (yalnız rank 0 basar)
                    for (const std::string& meth : methods) {
                        const std::vector<int> part = makePart(fx->g, P, meth);
                        if (c.rank() == 0) header(fx->name, pert, "P=" + std::to_string(P) + " mpi " + meth);
                        c.barrier();
                        const double t0 = now();
                        Acc acc;
                        rankRun(c, *fx, part, pert, ref, 0, acc);
                        std::vector<long long> bad;
                        for (auto& e : acc.c) bad.push_back(e.second);
                        c.allreduce(bad, ReduceOp::Sum);
                        std::vector<double> mx = {acc.dU, acc.Umax, acc.dRes, acc.dUT};
                        c.allreduce(mx, ReduceOp::Max);
                        if (c.rank() == 0) {
                            Acc tot;
                            for (size_t i = 0; i < bad.size(); ++i) tot.c.push_back({acc.c[i].first, bad[i]});
                            tot.dU = mx[0];
                            tot.Umax = mx[1];
                            tot.dRes = mx[2];
                            tot.dUT = mx[3];
                            report(fx->name + "/" + (pert ? "pert " : "bas ") + "P=" + std::to_string(P) + " mpi " + meth,
                                   {tot}, now() - t0, 0);
                        }
                    }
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
        bool bozmaDone = false;
        for (const std::string& cf : cases) {
            std::unique_ptr<CaseFx> fx = loadCase(cf);
            std::printf("\n== %s: %lld hücre, %lld iç yüz, türbülans %s, konveksiyon %s, sınırlayıcı %s\n", fx->name.c_str(),
                        (long long)fx->g.nCells, (long long)fx->g.nInternalFaces(), fx->cs.turb.on() ? "açık" : "kapalı",
                        fx->cs.num.convection.c_str(), fx->cs.num.limitGradients ? "açık" : "kapalı");
            std::fflush(stdout);
            for (int pm = 0; pm < 2; ++pm) {
                const bool pert = pm == 1;
                Ref ref;
                header(fx->name, pert, "seri");
                const double t0 = now();
                buildRef(*fx, pert, ref);
                std::printf("  %-44s referans (%.2f s)\n", (fx->name + "/" + (pert ? "pert" : "bas") + " seri").c_str(), now() - t0);
                for (const std::string& meth : methods)
                    for (int P : parts) {
                        if (label(P) > fx->g.nCells) continue;
                        if (P == 1 && meth != methods.front()) continue;
                        runThread(*fx, P, meth, pert, ref, 0);
                    }
                if (tcp)
                    for (const std::string& meth : methods)
                        for (int P : tcpParts)
                            if (P >= 2 && label(P) <= fx->g.nCells) runTcp(*fx, P, meth, pert, ref);
                if (bozma && pert && !bozmaDone) {
                    for (int k = 1; k <= 3; ++k) runThread(*fx, 2, methods.front(), pert, ref, k);
                    bozmaDone = true;
                }
            }
        }
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::printf("\nSONUÇ: %d geçti, %d başarısız\n", gPass, gFail);
    return gFail == 0 ? 0 : 1;
}
