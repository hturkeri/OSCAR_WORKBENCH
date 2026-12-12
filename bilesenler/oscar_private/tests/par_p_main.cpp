// OSCAR Private — İP-8b3 test sürücüsü: dağıtık SIMPLE basınç adımı (basınç düzeltmesi + çarpıklık düzeltmesi).
// (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ). Betik: tests/par_p_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_p_main.cpp $(ls src/*.cpp | grep -v main.cpp) -o par_p_test
//          (MPI: mpicxx ... -DOSCAR_WITH_MPI; mpirun -np P par_p_test --mpi ...)
// Kullanım: par_p_test --out <dizin> [--case vaka.json]... [--catal <polyMesh>] [--poly <polyMesh>] [--parts 1,2,3,4,8]
//                      [--methods rcb,graph] [--iters 3] [--no-tcp] [--tcp-parts 2,4] [--no-tight] [--mpi] [--json f]
//
// Yöntem (paralel sürücü main.cpp --np/--comm henüz yok; momentum İP-8b2'de): her vaka için SERİ Solver (ParContext yok)
// run() ile aynı adımları iterasyon iterasyon koşar ve her basınç düzelticisinin GİRDİ durumunu (U, Ub, p, pb, HbyA,
// rAU, ∇U, ∇p) ve ÇIKTILARINI (PARCHECK özetleri, phi, p, U, ∇p, divPhiCell, süreklilik, res_.p) saklar. Her rank'ta
// Solver(alt ağ, cs, ParContext*) kurulur; her iterasyonda seri girdi durumu global hücre/yüz eşlemesiyle enjekte edilir
// ve PARALEL pressureCorrector koşulur. Denetimler (iterasyon başına):
//   C.2  PARCHECK p_phiHbyA / p_offdiag (iç + arayüz katsayıları) / p_diag / p_b0 = seri (BİT AYNI)
//   AS   işlemci yüzlerinde phi antisimetrisi BİT TAM (checkProcAntisymmetry 0; p_phi_antisim satırı 0)
//   SK   skewCorrection: iç + işlemci yüzü δ = seri iç yüz δ (BİT; zigzag: neighbours sınırı, H5)
//   GG   gradGauss(4 argümanlı, işlemci yüzü halolu)(seri p_son, pb_son) = seri ∇p (BİT)
//   DV   divPhiCell(seri phi) = seri (BİT); continuityError bağıl fark <= 1e-12
//   RP   res_.p tüm rank'larda aynı
//   K2   çözüm sonrası p, phi, U farkı (bağıl; rapor) — doğrusal çözücü farkı. "sıkı" kipte (p çözücüsü relTol 0,
//        tol 1e-13) aynı farklar <= 1e-8 olmalı (doğrulama: fark yalnız çözücüden).
//   PR   pRefCell: sabit basınç sınırı yoksa referansı TAM BİR rank uygular ve o rank global hücre 0'ın sahibidir;
//        "ters" bölümleme (global hücre 0 son rank'ta) ile C.2 yine bit aynı.
//   BZ   bozma: HbyA / rAU'da tek arayüz hücresinde x(1+1e-12) ya da eski pRef hatası (her rank yerel hücre 0) -> ilgili özetler BOZULUR.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <mutex>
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

namespace oscar {
// Solver özel üyelerine test erişimi (solver.hpp: friend struct SolverTestAccess)
struct SolverTestAccess {
    static void startRun(Solver& s) {
        s.updateBoundaryValues();
        if (s.cs_.flow) s.gradGauss(s.p, s.pb, s.gradP_);
    }
    static void momentum(Solver& s) {
        s.momentumPredictor();
        s.updateBoundaryValues();
    }
    static void pressure(Solver& s) { s.pressureCorrector(); }
    static void finishIter(Solver& s) {
        s.updateBoundaryValues();
        s.res_.cont = s.continuityError();
        if (s.turbulent()) s.turbulenceCorrect();
        if (s.cs_.energy) {
            s.energyEquation();
            s.updateBoundaryValues();
        }
    }
    static void setupPar(Solver& s) { s.setupPressurePar(); }
    static std::vector<Vec3> skew(const Solver& s) { return s.skewCorrection(); }
    static void gradGaussProc(const Solver& s, const std::vector<scalar>& c, const std::vector<scalar>& b,
                              const std::vector<scalar>& h, std::vector<Vec3>& g) {
        s.gradGauss(c, b, h, g);
    }
    static scalar contErr(const Solver& s) { return s.continuityError(); }
    static std::vector<Vec3>& HbyA(Solver& s) { return s.HbyA_; }
    static std::vector<scalar>& rAU(Solver& s) { return s.rAUV_; }
    static std::vector<Vec3>& gradP(Solver& s) { return s.gradP_; }
    static std::vector<Vec3>& gradU(Solver& s, int i) { return s.gradU_[i]; }
    static std::vector<Vec3>& haloU(Solver& s) { return s.haloU_; }
    static std::vector<Vec3>& haloGradU(Solver& s, int i) { return s.haloGradU_[i]; }
    static std::vector<std::pair<std::string, std::uint64_t>>& log(Solver& s) { return s.pCheckLog_; }
    static Residuals& res(Solver& s) { return s.res_; }
    static label& pRefLocal(Solver& s) { return s.pRefLocal_; }
    static bool hasPressureBc(const Solver& s) { return s.hasPressureBc_; }
    static int& iter(Solver& s) { return s.iter_; }
    static label nSkewClipped(const Solver& s) { return s.nSkewClipped_; }
    static size_t nSkewFaces(const Solver& s) { return s.skewFaces_.size(); }
    static size_t nSkewProcFaces(const Solver& s) { return s.skewProcFaces_.size(); }
    static SolverControls& solP(Solver& s) { return s.cs_.num.solP; }
};
}  // namespace oscar

using namespace oscar;
using TA = SolverTestAccess;

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }
bool sameD(double a, double b) { return std::memcmp(&a, &b, sizeof(double)) == 0; }
bool sameV(const Vec3& a, const Vec3& b) { return std::memcmp(&a, &b, sizeof(Vec3)) == 0; }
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

// ------------------------------------------------------------------ seri başvuru
using HashLog = std::vector<std::pair<std::string, std::uint64_t>>;
struct Snap {
    // girdi (pressureCorrector öncesi)
    std::vector<Vec3> U, Ub, HbyA, gradP, gradU[3], skew;
    std::vector<scalar> p, pb, rAU;
    // çıktı
    HashLog log;
    std::vector<scalar> phi, pOut, pbOut, div;
    std::vector<Vec3> UOut, gradPOut;
    scalar cont = 0, resP = 0;
};
struct Reference {
    std::string name;
    CaseSpec cs;
    std::unique_ptr<Mesh> g;
    bool tight = false;
    std::vector<Snap> it;   // it[k]: iterasyon k+1
    bool hasPressureBc = false;
};

void applyTight(SolverControls& c) {
    c.relTol = 0;
    c.tolerance = 1e-13;
    c.maxIter = 20000;
}

void buildReference(Reference& R, int nIter) {
    CaseSpec cs = R.cs;
    if (R.tight) applyTight(cs.num.solP);
    Solver S(*R.g, cs);
    if (R.tight) applyTight(TA::solP(S));
    R.hasPressureBc = TA::hasPressureBc(S);
    TA::startRun(S);
    for (int k = 1; k <= nIter; ++k) {
        TA::iter(S) = k;
        TA::momentum(S);
        Snap s;
        s.U = S.U;
        s.Ub = S.Ub;
        s.p = S.p;
        s.pb = S.pb;
        s.HbyA = TA::HbyA(S);
        s.rAU = TA::rAU(S);
        s.gradP = TA::gradP(S);
        for (int i = 0; i < 3; ++i) s.gradU[i] = TA::gradU(S, i);
        s.skew = TA::skew(S);
        TA::log(S).clear();
        TA::pressure(S);
        s.log = TA::log(S);
        s.phi = S.phi;
        s.pOut = S.p;
        s.pbOut = S.pb;
        s.UOut = S.U;
        s.gradPOut = TA::gradP(S);
        s.div = S.divPhiCell();
        s.cont = TA::contErr(S);
        s.resP = TA::res(S).p;
        R.it.push_back(std::move(s));
        TA::finishIter(S);
    }
}

// ------------------------------------------------------------------ rank başına denetim
using Counts = std::vector<std::pair<std::string, long long>>;
struct Acc {
    Counts c;
    void add(const std::string& k, long long bad) {
        for (auto& e : c)
            if (e.first == k) { e.second += bad; return; }
        c.push_back({k, bad});
    }
};
struct Metrics {   // rank 0 doldurur (global değerler)
    std::vector<double> dp, dphi, dU, dres;   // iterasyon başına bağıl farklar
    long long nProcFaces = 0, nSkewProc = 0, skewClipped = 0;
    int pRefRank = -1, pRefRanks = 0;
    int pIters = 0;
};

enum class Corrupt { None, HbyA, RAU, PRefAll };

void rankRun(Comm& c, const Reference& R, const std::vector<int>& part, Acc& acc, Metrics* met, Corrupt corrupt,
             std::vector<long long>* corruptDiff) {
    const Mesh& g = *R.g;
    std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, part);
    CaseSpec cs = R.cs;
    if (R.tight) applyTight(cs.num.solP);
    Solver sp(X->mesh(), cs, X.get());
    if (R.tight) applyTight(TA::solP(sp));
    const Mesh& m = X->mesh();
    const label nC = m.nCells, nI = m.nInternalFaces(), nPh = X->nPhysFaces(), nF = m.nFaces(), nP = X->nProcFaces();
    const label nIg = g.nInternalFaces();
    const auto& cm = X->cellMap();
    TA::setupPar(sp);   // TOPLU (ilk pressureCorrector de çağırır)
    // PR: pRefCell sahibi
    {
        const bool mine = TA::pRefLocal(sp) >= 0;
        const long long n = X->gSum(static_cast<long long>(mine ? 1 : 0));
        long long bad = n != 1;
        if (mine) bad += cm[z(TA::pRefLocal(sp))] != 0;
        acc.add("PR pRefCell (global hücre 0) tam bir rank'ta, sahibi doğru", bad);
        const long long who = X->gMax(static_cast<long long>(mine ? c.rank() : -1));
        const long long nPT = X->gSum(static_cast<long long>(nP));
        if (met && c.rank() == 0) {
            met->pRefRank = int(who);
            met->pRefRanks = int(n);
            met->nProcFaces = nPT;
        }
        acc.add("PR hasPressureBc global = seri", TA::hasPressureBc(sp) != R.hasPressureBc);
    }
    {
        const long long nsp = X->gSum(static_cast<long long>(TA::nSkewProcFaces(sp)));
        if (met && c.rank() == 0) {
            met->nSkewProc = nsp;
            met->skewClipped = TA::nSkewClipped(sp);
        }
    }
    // iterasyonlar
    for (size_t k = 0; k < R.it.size(); ++k) {
        const Snap& s = R.it[k];
        TA::iter(sp) = int(k) + 1;
        for (label cl = 0; cl < nC; ++cl) {
            const size_t G = z(cm[z(cl)]), l = z(cl);
            sp.U[l] = s.U[G];
            sp.p[l] = s.p[G];
            TA::HbyA(sp)[l] = s.HbyA[G];
            TA::rAU(sp)[l] = s.rAU[G];
            TA::gradP(sp)[l] = s.gradP[G];
            for (int i = 0; i < 3; ++i) TA::gradU(sp, i)[l] = s.gradU[i][G];
        }
        for (label f = nI; f < nPh; ++f) {
            const size_t bf = z(f - nI), gb = z(m.globalFace(f) - nIg);
            sp.Ub[bf] = s.Ub[gb];
            sp.pb[bf] = s.pb[gb];
        }
        // İP-8b2 H2 benzetimi: tek iterasyonlarda haloGradU_ dolu (sağlanan yol), çiftlerde boş (yedek değiş tokuş yolu)
        for (int i = 0; i < 3; ++i) {
            if (k % 2 == 0) X->haloCells(TA::gradU(sp, i), TA::haloGradU(sp, i), partag::kMomentum);
            else TA::haloGradU(sp, i).clear();
        }
        // SK: çarpıklık düzeltmesi (H4'teki U halo'su burada sürücüce hazırlanır)
        {
            X->haloCells(sp.U, TA::haloU(sp), partag::kPressure);
            const std::vector<Vec3> d = TA::skew(sp);
            long long bad = d.empty() != s.skew.empty();
            if (!d.empty() && !s.skew.empty()) {
                bad += label(d.size()) != nF;
                for (label f = 0; f < nF && !bad; ++f) {
                    if (f >= nI && f < nPh) { bad += !sameV(d[z(f)], Vec3()); continue; }
                    bad += !sameV(d[z(f)], s.skew[z(m.globalFace(f))]);
                }
            }
            acc.add("SK skewCorrection iç + işlemci yüzü δ = seri (bit)", bad);
        }
        // bozma
        if (corrupt != Corrupt::None && k == 0 && c.rank() == c.size() - 1 && nP > 0) {
            const size_t cl = z(X->procFaceCell()[0]);
            if (corrupt == Corrupt::HbyA) TA::HbyA(sp)[cl].x = TA::HbyA(sp)[cl].x * (1 + 1e-12) + 1e-300;
            if (corrupt == Corrupt::RAU) TA::rAU(sp)[cl] *= 1 + 1e-12;
        }
        if (corrupt == Corrupt::PRefAll && k == 0) TA::pRefLocal(sp) = 0;   // eski hata: her rank yerel hücre 0
        TA::log(sp).clear();
        TA::pressure(sp);
        const HashLog& L = TA::log(sp);
        // C.2 + AS
        {
            long long bad = L.size() != s.log.size();
            std::vector<long long> per;
            for (size_t i = 0; i < std::min(L.size(), s.log.size()); ++i) {
                const bool d = L[i].first != s.log[i].first || L[i].second != s.log[i].second;
                per.push_back(d);
                if (L[i].first == "p_phi_antisim") continue;
                bad += d;
            }
            if (corrupt == Corrupt::None) {
                acc.add("C.2 PARCHECK p_phiHbyA/p_offdiag/p_diag/p_b0 = seri (bit)", bad);
            } else if (k == 0 && corruptDiff) {
                *corruptDiff = per;
            }
            long long as = 0, found = 0;
            for (const auto& e : L)
                if (e.first == "p_phi_antisim") { ++found; as += e.second != 0; }
            if (corrupt == Corrupt::None) acc.add("AS işlemci yüzü phi antisimetrisi bit tam (p_phi_antisim = 0)", as + (found != 1));
            const ProcAntisymReport r = X->checkProcAntisymmetry(sp.phi, partag::kPressure);
            if (corrupt == Corrupt::None) acc.add("AS checkProcAntisymmetry 0 uyumsuzluk", r.nBitMismatch);
        }
        if (corrupt != Corrupt::None) break;
        // K2 farkları
        {
            double ep = 0, sp0 = 0, ef = 0, sf0 = 0, eu = 0, su0 = 0;
            for (label cl = 0; cl < nC; ++cl) {
                const size_t G = z(cm[z(cl)]), l = z(cl);
                ep = std::max(ep, std::fabs(sp.p[l] - s.pOut[G]));
                sp0 = std::max(sp0, std::fabs(s.pOut[G]));   // K2 ölçeği: başvuru alanının maks |.|
                eu = std::max(eu, mag(sp.U[l] - s.UOut[G]));
                su0 = std::max(su0, mag(s.UOut[G]));
            }
            for (label f = 0; f < nF; ++f) {
                if (f >= nI && f < nPh) continue;
                const scalar ref = m.globalFlip(f) * s.phi[z(m.globalFace(f))];
                ef = std::max(ef, std::fabs(sp.phi[z(f)] - ref));
                sf0 = std::max(sf0, std::fabs(ref));
            }
            std::vector<scalar> v = {ep, sp0, ef, sf0, eu, su0};
            X->gMax(v);
            const scalar rp = TA::res(sp).p;
            const scalar rpMax = X->gMax(rp), rpMin = X->gMin(rp);
            acc.add("RP res_.p tüm rank'larda aynı (global)", !(sameD(rpMax, rpMin)));
            if (met && c.rank() == 0) {
                met->dp.push_back(v[0] / std::max(v[1], 1e-300));
                met->dphi.push_back(v[2] / std::max(v[3], 1e-300));
                met->dU.push_back(v[4] / std::max(v[5], 1e-300));
                met->dres.push_back(std::fabs(rp - s.resP) / std::max(std::fabs(s.resP), 1e-300));
                met->pIters += TA::res(sp).pIters;
            }
        }
        // GG: ∇p (Green–Gauss, seri son p/pb ile) bit aynı
        {
            std::vector<scalar> pc(z(nC)), pbb(z(nPh - nI)), ph;
            for (label cl = 0; cl < nC; ++cl) pc[z(cl)] = s.pOut[z(cm[z(cl)])];
            for (label f = nI; f < nPh; ++f) pbb[z(f - nI)] = s.pbOut[z(m.globalFace(f) - nIg)];
            X->haloCells(pc, ph, partag::kPressure);
            std::vector<Vec3> gg;
            TA::gradGaussProc(sp, pc, pbb, ph, gg);
            long long bad = 0;
            for (label cl = 0; cl < nC; ++cl) bad += !sameV(gg[z(cl)], s.gradPOut[z(cm[z(cl)])]);
            acc.add("GG gradGauss(seri p) = seri ∇p (bit)", bad);
        }
        // DV: divPhiCell / continuityError (seri phi enjekte)
        {
            const std::vector<scalar> keep = sp.phi;
            for (label f = 0; f < nF; ++f) sp.phi[z(f)] = m.globalFlip(f) * s.phi[z(m.globalFace(f))];
            const std::vector<scalar> d = sp.divPhiCell();
            long long bad = 0;
            for (label cl = 0; cl < nC; ++cl) bad += !sameD(d[z(cl)], s.div[z(cm[z(cl)])]);
            acc.add("DV divPhiCell(seri phi) = seri (bit)", bad);
            const scalar ce = TA::contErr(sp);
            acc.add("DV continuityError bağıl fark <= 1e-12", std::fabs(ce - s.cont) > 1e-12 * std::max(std::fabs(s.cont), 1e-300));
            sp.phi = keep;
        }
    }
}

// ------------------------------------------------------------------ raporlama
int gFail = 0, gPass = 0;
std::ostringstream gJson;
bool gFirstJson = true;
std::vector<std::string> gTable;

void report(const std::string& tag, const std::vector<Acc>& perRank, const Metrics& mt, double sec) {
    Acc tot;
    for (const Acc& a : perRank)
        for (auto& e : a.c) tot.add(e.first, e.second);
    int nBad = 0;
    for (auto& e : tot.c) {
        if (e.second == 0) ++gPass;
        else { ++gFail; ++nBad; std::printf("  [HATA] %s: %s -> %lld uyumsuzluk\n", tag.c_str(), e.first.c_str(), e.second); }
    }
    double mp = 0, mf = 0, mu = 0, mr = 0;
    for (double x : mt.dp) mp = std::max(mp, x);
    for (double x : mt.dphi) mf = std::max(mf, x);
    for (double x : mt.dU) mu = std::max(mu, x);
    for (double x : mt.dres) mr = std::max(mr, x);
    char line[512];
    std::snprintf(line, sizeof line, "  %-44s %2zu den. %-9s işl.yüz %6lld çarpık %6lld pRef r%d(%d) | dp %.2e dphi %.2e dU %.2e dres %.2e pIt %d (%.1f s)",
                  tag.c_str(), tot.c.size(), nBad ? "BAŞARISIZ" : "GEÇTİ", mt.nProcFaces, mt.nSkewProc, mt.pRefRank,
                  mt.pRefRanks, mp, mf, mu, mr, mt.pIters, sec);
    std::printf("%s\n", line);
    std::fflush(stdout);
    gTable.push_back(line);
    std::ostringstream js;
    js << "{\"tag\":\"" << tag << "\",\"checks\":" << tot.c.size() << ",\"failed\":" << nBad << ",\"procFaces\":" << mt.nProcFaces
       << ",\"skewProcFaces\":" << mt.nSkewProc << ",\"pRefRank\":" << mt.pRefRank << ",\"dp\":" << mp << ",\"dphi\":" << mf
       << ",\"dU\":" << mu << ",\"dres\":" << mr << ",\"pIt\":" << mt.pIters << ",\"s\":" << sec << "}";
    gJson << (gFirstJson ? "\n  " : ",\n  ") << js.str();
    gFirstJson = false;
}

void runThread(const Reference& R, const std::vector<int>& part, int P, const std::string& tag) {
    const double t0 = now();
    std::vector<Acc> acc(z(P));
    Metrics mt;
    std::string err;
    try {
        ThreadWorld w(P, 600.0);
        w.run([&](Comm& c) { rankRun(c, R, part, acc[z(c.rank())], c.rank() == 0 ? &mt : nullptr, Corrupt::None, nullptr); });
    } catch (const std::exception& e) { err = e.what(); }
    if (!err.empty()) { std::printf("  [HATA] %s: %s\n", tag.c_str(), err.c_str()); ++gFail; return; }
    report(tag, acc, mt, now() - t0);
}

void runTcp(const Reference& R, const std::vector<int>& part, int P, const std::string& tag) {
    const double t0 = now();
    int port = 0;
    net::init();
    net::Socket l = net::listenOn("127.0.0.1", 0, port);
    net::closeSocket(l);
    std::vector<Acc> acc(z(P));
    Metrics mt;
    std::vector<std::string> err(z(P));
    std::vector<std::thread> th;
    for (int r = 0; r < P; ++r)
        th.emplace_back([&, r] {
            try {
                TcpOptions o;
                o.rank = r;
                o.size = P;
                o.master = "127.0.0.1:" + std::to_string(port);
                o.token = "ip8b3-test-belirteci";
                o.connectTimeoutSec = 30;
                o.recvTimeoutSec = 600;
                std::unique_ptr<TcpComm> c = TcpComm::create(o);
                rankRun(*c, R, part, acc[z(r)], r == 0 ? &mt : nullptr, Corrupt::None, nullptr);
                c->finalize();
            } catch (const std::exception& e) { err[z(r)] = e.what(); }
        });
    for (auto& t : th) t.join();
    for (int r = 0; r < P; ++r)
        if (!err[z(r)].empty()) {
            std::printf("  [HATA] %s rank %d: %s\n", tag.c_str(), r, err[z(r)].c_str());
            ++gFail;
            return;
        }
    report(tag, acc, mt, now() - t0);
}

// BZ: bozma -> beklenen özetler FARKLI olmalı
void runCorrupt(const Reference& R, const std::vector<int>& part, int P, Corrupt kind, const std::string& what,
                const std::vector<std::string>& mustDiffer) {
    std::vector<Acc> acc(z(P));
    std::vector<long long> diff;
    std::string err;
    try {
        ThreadWorld w(P, 600.0);
        w.run([&](Comm& c) {
            rankRun(c, R, part, acc[z(c.rank())], nullptr, kind, c.rank() == 0 ? &diff : nullptr);
        });
    } catch (const std::exception& e) { err = e.what(); }
    const HashLog& L = R.it[0].log;
    std::string got;
    bool ok = err.empty() && diff.size() == L.size();
    for (size_t i = 0; i < std::min(diff.size(), L.size()); ++i) {
        const bool should = std::find(mustDiffer.begin(), mustDiffer.end(), L[i].first) != mustDiffer.end();
        if (diff[i]) got += (got.empty() ? "" : ",") + L[i].first;
        if (should && !diff[i]) ok = false;
    }
    std::printf("  BZ %-20s P=%d %-34s bozulan özetler: %-34s %s\n", R.name.c_str(), P, what.c_str(), got.empty() ? "-" : got.c_str(),
                ok ? "GEÇTİ" : "BAŞARISIZ");
    if (!err.empty()) std::printf("    hata: %s\n", err.c_str());
    ok ? ++gPass : ++gFail;
    gTable.push_back("  BZ " + R.name + " P=" + std::to_string(P) + " " + what + ": " + (got.empty() ? "-" : got) + (ok ? " GEÇTİ" : " BAŞARISIZ"));
}

std::vector<int> makePart(const Mesh& g, int P, const std::string& method, bool reversed) {
    PartOptions opt;
    std::vector<int> part = P == 1 ? std::vector<int>(z(g.nCells), 0) : partition(g, P, partMethodFromString(method), opt);
    if (reversed)
        for (int& r : part) r = P - 1 - r;
    return part;
}

struct CaseIn {
    std::string name, file;
};

std::string writeCase(const std::string& dir, const std::string& name, const std::string& body) {
    std::filesystem::create_directories(dir);
    const std::string f = dir + "/" + name + ".json";
    std::ofstream o(f);
    o << body;
    return f;
}

std::string catalCase(const std::string& mesh) {
    return std::string(R"({"schema":"oscar-private-case/1","mesh":{"type":"polyMesh","path":")") + mesh +
           R"("},"physics":{"flow":true,"energy":false,"turbulence":"k-omega-sst"},)"
           R"("turbulence":{"intensity":0.05,"length_scale":0.007},"fluid":{"rho":1.225,"mu":1.7894e-05},)"
           R"("boundaries":{"inlet":{"type":"velocity-inlet","velocity_magnitude":5.0,"turbulent_intensity":0.05,"length_scale":0.007},)"
           R"("outlet_ana":{"type":"pressure-outlet","pressure":0},"outlet_kat2":{"type":"pressure-outlet","pressure":0,"length_scale":0.0035},)"
           R"("duvar":{"type":"wall"},"walls":{"type":"wall"}},)"
           R"("numerics":{"convection":"linearUpwind","relax":{"U":0.7,"p":0.3,"turbulence":0.8}},)"
           R"("control":{"iterations":3,"log_interval":100},"output":{"dir":"out_catal","vtu":false}})";
}

std::string poliCase(const std::string& mesh) {
    return std::string(R"({"schema":"oscar-private-case/1","mesh":{"type":"polyMesh","path":")") + mesh +
           R"("},"physics":{"flow":true,"energy":false},"fluid":{"rho":1.0,"mu":0.01},)"
           R"("boundaries":{"inlet":{"type":"velocity-inlet","velocity_magnitude":0.1},"outlet":{"type":"pressure-outlet","pressure":0},)"
           R"("walls":{"type":"wall"}},"initial":{"velocity":[0.1,0,0]},)"
           R"("numerics":{"convection":"linearUpwind","relax":{"U":0.7,"p":0.3}},)"
           R"("control":{"iterations":3,"log_interval":100},"output":{"dir":"out_poli"}})";
}

std::unique_ptr<Reference> loadRef(const CaseIn& ci, bool tight, int nIter) {
    auto R = std::make_unique<Reference>();
    R->name = ci.name + (tight ? "[sıkı]" : "");
    R->cs = CaseSpec::load(ci.file);
    R->g = std::make_unique<Mesh>(R->cs.loadMesh());
    std::vector<std::string> wrn;
    R->cs.bind(*R->g, wrn);
    R->tight = tight;
    buildReference(*R, nIter);
    return R;
}

}  // namespace

int main(int argc, char** argv) {
#ifdef _WIN32
    _putenv_s("OSCAR_PAR_CHECK", "1");
#else
    setenv("OSCAR_PAR_CHECK", "1", 1);
#endif   // pressureCorrector PARCHECK özetleri (pCheckLog_) — süreçte ilk okumadan önce
    std::string catal, poly, outDir, jsonOut;
    std::vector<std::string> cases, methods = {"rcb", "graph"};
    std::vector<int> parts = {1, 2, 3, 4, 8}, tcpParts = {2, 4};
    int nIter = 3;
    bool tcp = true, mpi = false, tight = true;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--poly" && i + 1 < argc) poly = argv[++i];
        else if (a == "--out" && i + 1 < argc) outDir = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--tcp-parts" && i + 1 < argc) tcpParts = parseList(argv[++i]);
        else if (a == "--methods" && i + 1 < argc) methods = parseNames(argv[++i]);
        else if (a == "--iters" && i + 1 < argc) nIter = std::stoi(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else if (a == "--case" && i + 1 < argc) cases.push_back(argv[++i]);
        else if (a == "--no-tcp") tcp = false;
        else if (a == "--no-tight") tight = false;
        else if (a == "--mpi") mpi = true;
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (outDir.empty()) { std::fprintf(stderr, "--out <dizin> gerekli\n"); return 2; }
    std::vector<CaseIn> ins;
    for (const std::string& f : cases) ins.push_back({std::filesystem::path(f).stem().string(), f});
    if (!catal.empty()) ins.push_back({"catal", writeCase(outDir + "/vakalar", "catal", catalCase(catal))});
    if (!poly.empty()) ins.push_back({"poli", writeCase(outDir + "/vakalar", "poli", poliCase(poly))});
#ifdef OSCAR_WITH_MPI
    if (mpi) {
        MpiOptions mo;
        mo.recvTimeoutSec = 600;
        MpiComm c(&argc, &argv, mo);
        const int P = c.size();
        int rc = 0;
        try {
            if (c.rank() == 0) std::printf("OSCAR İP-8b3 basınç adımı MPI testi: %d rank | %s\n", P, MpiComm::libraryVersion().c_str());
            for (const CaseIn& ci : ins) {
                std::unique_ptr<Reference> R = loadRef(ci, false, nIter);   // her süreç kendi seri başvurusunu kurar
                for (const std::string& meth : methods) {
                    const std::vector<int> part = makePart(*R->g, P, meth, false);
                    c.barrier();
                    const double t0 = now();
                    Acc acc;
                    Metrics mt;
                    rankRun(c, *R, part, acc, c.rank() == 0 ? &mt : nullptr, Corrupt::None, nullptr);
                    std::vector<long long> bad;
                    for (auto& x : acc.c) bad.push_back(x.second);
                    c.allreduce(bad, ReduceOp::Sum);
                    if (c.rank() == 0) {
                        Acc tot;
                        for (size_t i = 0; i < bad.size(); ++i) tot.c.push_back({acc.c[i].first, bad[i]});
                        report(R->name + " " + meth + " P=" + std::to_string(P) + " mpi", {tot}, mt, now() - t0);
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
        for (const CaseIn& ci : ins) {
            for (int tmode = 0; tmode < (tight ? 2 : 1); ++tmode) {
                const double t0 = now();
                std::unique_ptr<Reference> R = loadRef(ci, tmode == 1, nIter);
                const Mesh& g = *R->g;
                std::printf("\n== %s: %lld hücre, %lld iç yüz | seri başvuru %d iterasyon (%.1f s)\n", R->name.c_str(),
                            (long long)g.nCells, (long long)g.nInternalFaces(), nIter, now() - t0);
                for (const std::string& meth : methods)
                    for (int P : parts) {
                        if (label(P) > g.nCells || (P == 1 && meth != methods.front())) continue;
                        const std::vector<int> part = makePart(g, P, meth, false);
                        const std::string base = R->name + " " + (P == 1 ? std::string("-") : meth) + " P=" + std::to_string(P);
                        runThread(*R, part, P, base + " thread");
                        if (tcp && tmode == 0 && std::find(tcpParts.begin(), tcpParts.end(), P) != tcpParts.end())
                            runTcp(*R, part, P, base + " tcp");
                    }
                if (tmode == 1) continue;
                // PR: ters bölümleme (global hücre 0 son rank'ta)
                for (int P : {2, 4}) {
                    if (label(P) > g.nCells) continue;
                    const std::vector<int> part = makePart(g, P, methods.front(), true);
                    runThread(*R, part, P, R->name + " " + methods.front() + "-ters P=" + std::to_string(P) + " thread");
                }
                // BZ: bozma (ilk iterasyon)
                {
                    const int P = 4;
                    if (label(P) <= g.nCells) {
                        const std::vector<int> part = makePart(g, P, methods.front(), true);
                        runCorrupt(*R, part, P, Corrupt::HbyA, "HbyA x(1+1e-12) (arayüz hücresi)", {"p_phiHbyA", "p_b0"});
                        runCorrupt(*R, part, P, Corrupt::RAU, "rAU x(1+1e-12) (arayüz hücresi)", {"p_offdiag", "p_diag"});
                        if (!R->hasPressureBc)
                            runCorrupt(*R, part, P, Corrupt::PRefAll, "eski pRef (her rank yerel 0)", {"p_diag"});   // p0 = 0 ise b0 değişmez
                    }
                }
            }
        }
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::printf("\n== ÖZET TABLO\n");
    for (const auto& l : gTable) std::printf("%s\n", l.c_str());
    std::printf("\nSONUÇ: %d geçti, %d başarısız\n", gPass, gFail);
    if (!jsonOut.empty()) {
        std::ofstream f(jsonOut);
        f << "{\"pass\":" << gPass << ",\"fail\":" << gFail << ",\"rows\":[" << gJson.str() << "\n]}\n";
    }
    return gFail == 0 ? 0 : 1;
}
