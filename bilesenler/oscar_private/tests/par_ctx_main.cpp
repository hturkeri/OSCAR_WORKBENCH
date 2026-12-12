// OSCAR Private — İP-8b1 test sürücüsü: ParContext (paralel SIMPLE altyapısı) birim testleri. (ayrı main; src/apps/oscarPrivate/main.cpp ile
// BAĞLANMAZ). Betik: tests/par_ctx_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_ctx_main.cpp $(ls src/*.cpp | grep -v main.cpp)
//          -o par_ctx_test      (MPI: mpicxx ... -DOSCAR_WITH_MPI; mpirun -np P par_ctx_test --mpi ...)
// Kullanım: par_ctx_test --out <dizin> [--catal <polyMesh>] [--poly <polyMesh>] [--parts 1,2,3,4,8] [--no-tcp] [--mpi]
//   Her ağ (kutu, zigzag, çatal, poli) ve P için, Thread ve TCP (ve --mpi ile MPI) arka uçlarında her rank'ta:
//   E) processor dizininden ve bellek içi decompose'dan kurulan ParContext eşdeğer (alt ağ, geometri, nbrCells, ProcFaceGeom,
//      CSR, komşu C/V; bit düzeyinde)
//   G) ProcFaceGeom = global ağın iç yüz değeri (w/deltaCoeff/corrVec/skewVec/Sf/magSf; bit) ve iki tarafta bit aynı
//      (haloFaces ile karşı tarafın değeri), sign = faceFlip ve karşı tarafta -sign
//   C) kanonik CSR (global yüz, global rol işareti) = seri saçma sırası (P=1 dahil)
//   N) nbrCells: komşu rank'taki karşı hücrenin yerel indisi (global ağdan bağımsız hesaplanan beklenen değer)
//   H) HaloPack gidiş-dönüş: skaler + Vec3 + label alanları tek iletide; tekrarlı exchange; değerler bit aynı
//   R) gSum/gMax/gMin (vektör, skaler, long long) = Comm::referenceReduce (bit)
//   A) işlemci yüzü phi antisimetri denetimi: doğru alanda 0 uyumsuzluk, tek yüz bozulunca 2 (iki taraf)
//   K) globalHash (skaler, Vec3) = seri FNV-1a özeti; parCheck satırı (OSCAR_PAR_CHECK=1)
//   S) (--case vaka.json, tekrarlanabilir) Solver(alt ağ, cs, ParContext*) kurucusu: başlangıç hücre alanları, iç/işlemci/
//      fiziksel sınır yüzü akıları ve sınır değerleri seri Solver ile bit aynı (işlemci yüzü: faceFlip * seri), işlemci
//      yüzlerinde phi antisimetrik. (Thread arka ucu; fizik montajı ve k/ω başlangıcının global ortalaması sonraki paketlerde.)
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
#include <numeric>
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
bool sameV(const Vec3& a, const Vec3& b) { return std::memcmp(&a, &b, sizeof(Vec3)) == 0; }
template <class T>
bool sameVec(const std::vector<T>& a, const std::vector<T>& b) {
    return a.size() == b.size() && (a.empty() || std::memcmp(a.data(), b.data(), a.size() * sizeof(T)) == 0);
}
double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
std::vector<int> parseList(const std::string& s) {
    std::vector<int> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoi(t));
    return v;
}

// ------------------------------------------------------------------ test alanları (global numaradan belirlenimli)
double fS(label G) { return std::sin(0.37 * double(G)) + 1e-3 * double(G); }
double fPhi(label gf) { return std::cos(0.11 * double(gf)) * 1e-2 + 1e-9 * double(gf); }
std::vector<double> rankVec(int r) {
    std::vector<double> v(7);
    for (size_t i = 0; i < v.size(); ++i) v[i] = std::sin(1.3 * r + 0.7 * double(i)) * std::pow(10.0, double(i) - 3) + 0.1 * r;
    return v;
}

// ------------------------------------------------------------------ fikstür: global ağ + ayrıştırma (yalnız TEST tarafı)
struct Fixture {
    std::string name;
    const Mesh* g = nullptr;
    int P = 1;
    std::vector<int> part;
    std::string caseDir;
    std::vector<label> localIndex;                  // global hücre -> kendi rank'ındaki yerel indis
    std::vector<label> csrStart;                    // seri saçma sırası (global hücre başına)
    std::vector<std::pair<label, int>> csr;         // (global yüz, işaret)
};

void buildSerialScatter(const Mesh& g, std::vector<label>& start, std::vector<std::pair<label, int>>& csr) {
    const label nC = g.nCells, nI = g.nInternalFaces(), nF = g.nFaces();
    std::vector<std::vector<std::pair<label, int>>> per(z(nC));
    // seri saçma: for f<nI: a[o]+=, a[n]-=; for f>=nI: a[o]+=
    for (label f = 0; f < nI; ++f) {
        per[z(g.owner[z(f)])].push_back({f, 1});
        per[z(g.neighbour[z(f)])].push_back({f, -1});
    }
    for (label f = nI; f < nF; ++f) per[z(g.owner[z(f)])].push_back({f, 1});
    start.assign(z(nC) + 1, 0);
    csr.clear();
    for (label c = 0; c < nC; ++c) {
        for (auto& e : per[z(c)]) csr.push_back(e);
        start[z(c) + 1] = label(csr.size());
    }
}

// ------------------------------------------------------------------ rank başına denetimler
using Counts = std::vector<std::pair<std::string, long long>>;

struct Acc {
    Counts c;
    void add(const std::string& k, long long bad) {
        for (auto& e : c)
            if (e.first == k) { e.second += bad; return; }
        c.push_back({k, bad});
    }
};

long long diffCtx(const ParContext& a, const ParContext& b) {
    long long d = 0;
    const SubMesh &x = a.sub(), &y = b.sub();
    d += x.cellMap != y.cellMap;
    d += x.faceMap != y.faceMap;
    d += x.faceFlip != y.faceFlip;
    d += x.pointMap != y.pointMap;
    d += x.nOrigPatches != y.nOrigPatches;
    const Mesh &m = x.mesh, &n = y.mesh;
    d += m.owner != n.owner;
    d += m.neighbour != n.neighbour;
    d += m.faceOffsets != n.faceOffsets;
    d += m.faceConn != n.faceConn;
    d += !sameVec(m.points, n.points);
    d += m.patches.size() != n.patches.size();
    for (size_t i = 0; i < std::min(m.patches.size(), n.patches.size()); ++i)
        d += m.patches[i].name != n.patches[i].name || m.patches[i].start != n.patches[i].start ||
             m.patches[i].size != n.patches[i].size || m.patches[i].type != n.patches[i].type;
    d += x.procPatches.size() != y.procPatches.size();
    for (size_t i = 0; i < std::min(x.procPatches.size(), y.procPatches.size()); ++i) {
        const ProcPatch &p = x.procPatches[i], &q = y.procPatches[i];
        d += p.patch != q.patch || p.nbrRank != q.nbrRank || p.faceCells != q.faceCells || p.nbrCells != q.nbrCells ||
             p.globalFaces != q.globalFaces;
    }
    d += !sameVec(m.C, n.C) + !sameVec(m.V, n.V) + !sameVec(m.Cf, n.Cf) + !sameVec(m.Sf, n.Sf) + !sameVec(m.magSf, n.magSf);
    d += m.cellFaces != n.cellFaces;
    d += a.nPhysFaces() != b.nPhysFaces();
    d += a.nGlobalCells() != b.nGlobalCells();
    d += a.procGeom().size() != b.procGeom().size();
    for (size_t i = 0; i < std::min(a.procGeom().size(), b.procGeom().size()); ++i) {
        const ProcFaceGeom &p = a.procGeom()[i], &q = b.procGeom()[i];
        d += !(sameD(p.w, q.w) && sameD(p.deltaCoeff, q.deltaCoeff) && sameV(p.corrVec, q.corrVec) &&
               sameV(p.skewVec, q.skewVec) && sameV(p.Sf, q.Sf) && sameD(p.magSf, q.magSf) && p.sign == q.sign);
    }
    d += a.procFaceCell() != b.procFaceCell();
    d += a.procFaceNbrCell() != b.procFaceNbrCell();
    d += a.procFaceNbrRank() != b.procFaceNbrRank();
    d += !sameVec(a.nbrC(), b.nbrC()) + !sameVec(a.nbrV(), b.nbrV());
    d += a.cellFaceStart() != b.cellFaceStart();
    d += a.cellFaceIdx() != b.cellFaceIdx();
    d += a.cellFaceSign() != b.cellFaceSign();
    return d;
}

void rankChecks(Comm& c, const Fixture& fx, Acc& acc) {
    const Mesh& g = *fx.g;
    std::unique_ptr<ParContext> A = ParContext::fromProcessorDir(c, fx.caseDir);
    std::unique_ptr<ParContext> B = ParContext::fromDecompose(c, g, fx.part);
    // E) eşdeğerlik
    acc.add("E dizin = bellek içi (tüm diziler/geometri/ProcFaceGeom/CSR)", diffCtx(*A, *B));
    const ParContext& X = *A;
    const Mesh& m = X.mesh();
    const label nP = X.nProcFaces(), nPh = X.nPhysFaces(), nI = m.nInternalFaces();
    acc.add("E nPhys = ilk işlemci yamasının başı / seride nFaces", c.size() == 1 ? (nPh != m.nFaces()) : 0);
    {
        long long bad = 0;
        for (int ip = 0; ip < X.nOrigPatches(); ++ip) bad += m.patches[z(ip)].start + m.patches[z(ip)].size > nPh;
        bad += nP != X.sub().nProcFaces();
        acc.add("E fiziksel yamalar [nI,nPhys), işlemci yüzleri [nPhys,nF)", bad);
    }
    // G) ProcFaceGeom = global iç yüz değeri; iki taraf bit aynı
    {
        long long bad = 0, bad2 = 0;
        for (label pf = 0; pf < nP; ++pf) {
            const label f = nPh + pf, gf = m.globalFace(f);
            const ProcFaceGeom& p = X.procGeom(pf);
            bad += !(gf < g.nInternalFaces() && sameD(p.w, g.w[z(gf)]) && sameD(p.deltaCoeff, g.deltaCoeff[z(gf)]) &&
                     sameV(p.corrVec, g.corrVec[z(gf)]) && sameV(p.skewVec, g.skewVec[z(gf)]) && sameV(p.Sf, g.Sf[z(gf)]) &&
                     sameD(p.magSf, g.magSf[z(gf)]) && p.sign == m.globalFlip(f));
        }
        acc.add("G ProcFaceGeom = global ağ iç yüz değeri (bit)", bad);
        std::vector<double> w(z(nP)), dc(z(nP)), ms(z(nP)), sg(z(nP));
        std::vector<Vec3> cv(z(nP)), sk(z(nP)), sf(z(nP));
        for (label pf = 0; pf < nP; ++pf) {
            const ProcFaceGeom& p = X.procGeom(pf);
            w[z(pf)] = p.w; dc[z(pf)] = p.deltaCoeff; ms[z(pf)] = p.magSf; sg[z(pf)] = p.sign;
            cv[z(pf)] = p.corrVec; sk[z(pf)] = p.skewVec; sf[z(pf)] = p.Sf;
        }
        std::vector<double> w2, dc2, ms2, sg2;
        std::vector<Vec3> cv2, sk2, sf2;
        X.haloFaces(w, w2, partag::kInit);
        X.haloFaces(dc, dc2, partag::kInit);
        X.haloFaces(ms, ms2, partag::kInit);
        X.haloFaces(sg, sg2, partag::kInit);
        X.haloFaces(cv, cv2, partag::kInit);
        X.haloFaces(sk, sk2, partag::kInit);
        X.haloFaces(sf, sf2, partag::kInit);
        for (label pf = 0; pf < nP; ++pf) {
            const size_t i = z(pf);
            bad2 += !(sameD(w[i], w2[i]) && sameD(dc[i], dc2[i]) && sameD(ms[i], ms2[i]) && sg[i] == -sg2[i] &&
                      sameV(cv[i], cv2[i]) && sameV(sk[i], sk2[i]) && sameV(sf[i], sf2[i]));
        }
        acc.add("G ProcFaceGeom iki tarafta bit aynı (w/deltaCoeff/corrVec/skewVec/Sf, sign karşıt)", bad2);
    }
    // C) kanonik CSR = seri saçma sırası
    {
        long long bad = 0;
        for (label cl = 0; cl < m.nCells; ++cl) {
            const label G = X.cellMap()[z(cl)];
            const label s0 = X.cellFaceStart()[z(cl)], s1 = X.cellFaceStart()[z(cl) + 1];
            const label r0 = fx.csrStart[z(G)], r1 = fx.csrStart[z(G) + 1];
            if (s1 - s0 != r1 - r0) { ++bad; continue; }
            for (label k = 0; k < s1 - s0; ++k) {
                const label f = X.cellFaceIdx()[z(s0 + k)];
                const auto& ref = fx.csr[z(r0 + k)];
                if (m.globalFace(f) != ref.first || X.cellFaceSign()[z(s0 + k)] != ref.second) { ++bad; break; }
            }
        }
        acc.add("C kanonik CSR = seri saçma sırası (global yüz + global rol işareti)", bad);
        long long bad2 = 0;   // iç < sınır kuralı
        for (label cl = 0; cl < m.nCells; ++cl) {
            bool seenB = false;
            for (label k = X.cellFaceStart()[z(cl)]; k < X.cellFaceStart()[z(cl) + 1]; ++k) {
                const label f = X.cellFaceIdx()[z(k)];
                const bool phys = f >= nI && f < nPh;
                if (seenB && !phys) ++bad2;
                seenB = seenB || phys;
            }
        }
        acc.add("C iç < sınır kuralı", bad2);
    }
    // N) nbrCells
    {
        long long bad = 0;
        for (label pf = 0; pf < nP; ++pf) {
            const label f = nPh + pf, gf = m.globalFace(f);
            const label G = X.cellMap()[z(X.procFaceCell()[z(pf)])];
            const label other = g.owner[z(gf)] == G ? g.neighbour[z(gf)] : g.owner[z(gf)];
            bad += X.procFaceNbrCell()[z(pf)] != fx.localIndex[z(other)] || X.procFaceNbrRank()[z(pf)] != fx.part[z(other)];
        }
        acc.add("N nbrCells = komşu rank'taki karşı hücrenin yerel indisi", bad);
    }
    // H) HaloPack gidiş-dönüş
    {
        std::vector<double> s(z(m.nCells));
        std::vector<Vec3> v(z(m.nCells));
        std::vector<label> l(z(m.nCells));
        for (label cl = 0; cl < m.nCells; ++cl) {
            const label G = X.cellMap()[z(cl)];
            s[z(cl)] = fS(G);
            v[z(cl)] = m.C[z(cl)];
            l[z(cl)] = G;
        }
        std::vector<double> sH;
        std::vector<Vec3> vH;
        std::vector<label> lH;
        HaloPack pk(X, partag::kMomentum);
        pk.add(s, sH).add(v, vH).add(l, lH);
        long long bad = 0;
        for (int rep = 0; rep < 3; ++rep) {
            if (rep == 2)
                for (auto& x : s) x *= -2.0;   // girişler değişince güncel değerler gider
            pk.exchange();
            for (label pf = 0; pf < nP; ++pf) {
                const label gf = m.globalFace(nPh + pf);
                const label G = X.cellMap()[z(X.procFaceCell()[z(pf)])];
                const label other = g.owner[z(gf)] == G ? g.neighbour[z(gf)] : g.owner[z(gf)];
                const double es = rep == 2 ? fS(other) * -2.0 : fS(other);
                bad += !(sameD(sH[z(pf)], es) && sameV(vH[z(pf)], g.C[z(other)]) && lH[z(pf)] == other);
            }
        }
        bad += !(sH.size() == z(nP) && vH.size() == z(nP) && lH.size() == z(nP));
        acc.add("H HaloPack (skaler+Vec3+label tek ileti, 3 tekrar) gidiş-dönüş bit aynı", bad);
        long long bad2 = 0;
        std::vector<double> sH2;
        X.haloCells(s, sH2, partag::kPressure);
        bad2 += !sameVec(sH2, sH);
        acc.add("H haloCells (tek alan) = HaloPack", bad2);
    }
    // R) indirgemeler
    {
        std::vector<std::vector<double>> per;
        for (int r = 0; r < c.size(); ++r) per.push_back(rankVec(r));
        long long bad = 0;
        const ReduceOp ops[3] = {ReduceOp::Sum, ReduceOp::Max, ReduceOp::Min};
        for (ReduceOp op : ops) {
            std::vector<double> v = rankVec(c.rank());
            if (op == ReduceOp::Sum) X.gSum(v);
            else if (op == ReduceOp::Max) X.gMax(v);
            else X.gMin(v);
            bad += !sameVec(v, Comm::referenceReduce(per, op));
            std::vector<double> sc;
            for (auto& p : per) sc.push_back(p[3]);
            const double x = rankVec(c.rank())[3];
            const double y = op == ReduceOp::Sum ? X.gSum(x) : op == ReduceOp::Max ? X.gMax(x) : X.gMin(x);
            bad += !sameD(y, Comm::referenceReduce(sc, op));
        }
        long long ll = X.gSum(static_cast<long long>(c.rank() + 1));
        bad += ll != static_cast<long long>(c.size()) * (c.size() + 1) / 2;
        bad += X.nGlobalCells() != g.nCells;
        acc.add("R gSum/gMax/gMin (vektör+skaler+long long) = referenceReduce (bit)", bad);
    }
    // A) antisimetri
    {
        std::vector<double> phi(z(m.nFaces()));
        for (label f = 0; f < m.nFaces(); ++f) phi[z(f)] = m.globalFlip(f) * fPhi(m.globalFace(f));
        ProcAntisymReport r = X.checkProcAntisymmetry(phi, partag::kPressure);
        long long totalProc = X.gSum(static_cast<long long>(nP));
        long long bad = (r.nBitMismatch != 0) + (r.nFaces != totalProc) + (r.maxAbs != 0.0);
        if (c.size() > 1) {
            if (c.rank() == 0 && nP > 0) phi[z(nPh)] = std::nextafter(phi[z(nPh)], 1e300);
            ProcAntisymReport r2 = X.checkProcAntisymmetry(phi, partag::kPressure);
            bad += r2.nBitMismatch != 2 || !(r2.maxAbs > 0.0);
        }
        acc.add("A phi antisimetri denetimi (doğru alan 0, tek bit bozulma -> 2)", bad);
    }
    // K) global özet
    {
        std::vector<double> s(z(m.nCells));
        for (label cl = 0; cl < m.nCells; ++cl) s[z(cl)] = fS(X.cellMap()[z(cl)]);
        std::vector<double> sg(z(g.nCells));
        for (label G = 0; G < g.nCells; ++G) sg[z(G)] = fS(G);
        long long bad = X.globalHash(s) != serialFieldHash(sg);
        bad += X.globalHash(m.C) != serialFieldHash(g.C);
        acc.add("K globalHash (skaler, Vec3) = seri FNV-1a özeti", bad);
        X.parCheck("test_" + fx.name + "_P" + std::to_string(c.size()) + "_C", m.C);
    }
}

// ------------------------------------------------------------------ S) Solver kurucusu (ParContext ile)
void solverChecks(Comm& c, const Mesh& g, const std::vector<int>& part, const CaseSpec& csBound, const Solver& S0, Acc& acc) {
    std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, g, part);
    CaseSpec cs = csBound;
    Solver sp(X->mesh(), cs, X.get());
    const Mesh& m = X->mesh();
    const label nI = m.nInternalFaces(), nPh = X->nPhysFaces(), nIg = g.nInternalFaces();
    long long bad = 0;
    for (label cl = 0; cl < m.nCells; ++cl) {
        const size_t G = z(X->cellMap()[z(cl)]);
        bad += !(sameV(sp.U[z(cl)], S0.U[G]) && sameD(sp.p[z(cl)], S0.p[G]) && sameD(sp.T[z(cl)], S0.T[G]));
        // k/ω başlangıcı (initTurbulence: giriş alan ortalaması kRef/wRef) henüz rank-yerel: türbülans paketi (7303)
    }
    acc.add("S başlangıç hücre alanları (U,p,T) = seri", bad);
    long long bi = 0, bp = 0, bb = 0;
    for (label f = 0; f < m.nFaces(); ++f) {
        const label gf = m.globalFace(f);
        const double ref = m.globalFlip(f) * S0.phi[z(gf)];
        if (f < nI) bi += !sameD(sp.phi[z(f)], ref);
        else if (f >= nPh) bp += !sameD(sp.phi[z(f)], ref);
        else {
            const size_t bf = z(f - nI), gbf = z(gf - nIg);
            bb += !(sameD(sp.phi[z(f)], ref) && sameV(sp.Ub[bf], S0.Ub[gbf]) && sameD(sp.pb[bf], S0.pb[gbf]) &&
                    sameD(sp.Tb[bf], S0.Tb[gbf]));
        }
    }
    acc.add("S iç yüz phi = seri", bi);
    acc.add("S işlemci yüzü phi = faceFlip * seri (kanonik çekirdek)", bp);
    acc.add("S fiziksel sınır phi/Ub/pb/Tb = seri", bb);
    const ProcAntisymReport r = X->checkProcAntisymmetry(sp.phi, partag::kPressure);
    acc.add("S işlemci yüzü phi antisimetrik", r.nBitMismatch);
}

// ------------------------------------------------------------------ arka uçlar
int gFail = 0, gPass = 0;
std::ostringstream gJson;
bool gFirstJson = true;

void report(const std::string& tag, const std::vector<Acc>& perRank, double sec) {
    Acc tot;
    for (const Acc& a : perRank)
        for (auto& e : a.c) tot.add(e.first, e.second);
    int nBad = 0;
    for (auto& e : tot.c) {
        if (e.second == 0) ++gPass;
        else { ++gFail; ++nBad; std::printf("  [HATA] %s: %s -> %lld uyumsuzluk\n", tag.c_str(), e.first.c_str(), e.second); }
    }
    std::printf("  %-34s %2zu denetim, %s (%.2f s)\n", tag.c_str(), tot.c.size(), nBad ? "BAŞARISIZ" : "GEÇTİ", sec);
    std::ostringstream js;
    js << "{\"tag\":\"" << tag << "\",\"checks\":" << tot.c.size() << ",\"failed\":" << nBad << ",\"s\":" << sec << "}";
    gJson << (gFirstJson ? "\n  " : ",\n  ") << js.str();
    gFirstJson = false;
}

void runThread(const Fixture& fx) {
    const double t0 = now();
    std::vector<Acc> acc(z(fx.P));
    std::string err;
    try {
        ThreadWorld w(fx.P, 120.0);
        w.run([&](Comm& c) { rankChecks(c, fx, acc[z(c.rank())]); });
    } catch (const std::exception& e) { err = e.what(); }
    if (!err.empty()) { std::printf("  [HATA] thread %s P=%d: %s\n", fx.name.c_str(), fx.P, err.c_str()); ++gFail; return; }
    report(fx.name + " P=" + std::to_string(fx.P) + " thread", acc, now() - t0);
}

void runTcp(const Fixture& fx) {
    if (fx.P < 2) return;
    const double t0 = now();
    int port = 0;
    net::init();
    net::Socket l = net::listenOn("127.0.0.1", 0, port);
    net::closeSocket(l);
    std::vector<Acc> acc(z(fx.P));
    std::vector<std::string> err(z(fx.P));
    std::vector<std::thread> th;
    for (int r = 0; r < fx.P; ++r)
        th.emplace_back([&, r] {
            try {
                TcpOptions o;
                o.rank = r;
                o.size = fx.P;
                o.master = "127.0.0.1:" + std::to_string(port);
                o.token = "ip8b1-test-belirteci";
                o.connectTimeoutSec = 30;
                o.recvTimeoutSec = 120;
                std::unique_ptr<TcpComm> c = TcpComm::create(o);
                rankChecks(*c, fx, acc[z(r)]);
                c->finalize();
            } catch (const std::exception& e) { err[z(r)] = e.what(); }
        });
    for (auto& t : th) t.join();
    for (int r = 0; r < fx.P; ++r)
        if (!err[z(r)].empty()) {
            std::printf("  [HATA] tcp %s P=%d rank %d: %s\n", fx.name.c_str(), fx.P, r, err[z(r)].c_str());
            ++gFail;
            return;
        }
    report(fx.name + " P=" + std::to_string(fx.P) + " tcp", acc, now() - t0);
}

Fixture makeFixture(const std::string& name, const Mesh& g, int P, const std::string& outDir, bool writeDirs) {
    Fixture fx;
    fx.name = name;
    fx.g = &g;
    fx.P = P;
    PartOptions opt;
    fx.part = P == 1 ? std::vector<int>(z(g.nCells), 0) : partition(g, P, PartMethod::RCB, opt);
    fx.caseDir = outDir + "/" + name + "_P" + std::to_string(P);
    if (writeDirs) {
        std::vector<SubMesh> subs = decompose(g, fx.part, P);
        std::filesystem::remove_all(fx.caseDir);
        writeProcessorMeshes(subs, fx.caseDir);
    }
    fx.localIndex.assign(z(g.nCells), 0);
    std::vector<label> cnt(z(P), 0);
    for (label G = 0; G < g.nCells; ++G) fx.localIndex[z(G)] = cnt[z(fx.part[z(G)])]++;
    buildSerialScatter(g, fx.csrStart, fx.csr);
    return fx;
}

std::vector<std::pair<std::string, std::unique_ptr<Mesh>>> loadMeshes(const std::string& catal, const std::string& poly) {
    std::vector<std::pair<std::string, std::unique_ptr<Mesh>>> v;
    v.push_back({"kutu", std::make_unique<Mesh>(makeBoxMesh(Json::parse(
                             R"({"n":[24,18,12],"min":[0,0,0],"max":[2,1.5,1],"grading":[3,1,0.5],)"
                             R"("faces":{"xmin":"inlet","xmax":"outlet"},"types":{"ymin":"wall","ymax":"wall"}})")))});
    v.push_back({"zigzag", std::make_unique<Mesh>(makeBoxMesh(Json::parse(
                               R"({"n":[200,40,1],"min":[0,0,0],"max":[1.0,0.1,0.01],"zigzag":25,)"
                               R"("faces":{"xmin":"inlet","xmax":"outlet","ymin":"walls","ymax":"walls","zmin":"frontBack","zmax":"frontBack"},)"
                               R"("types":{"walls":"wall","frontBack":"empty"}})")))});
    if (!catal.empty()) v.push_back({"catal", std::make_unique<Mesh>(readPolyMesh(catal))});
    if (!poly.empty()) v.push_back({"poli", std::make_unique<Mesh>(readPolyMesh(poly))});
    for (auto& e : v) e.second->computeGeometry();
    return v;
}

}  // namespace

int main(int argc, char** argv) {
    std::string catal, poly, outDir, jsonOut;
    std::vector<std::string> cases;
    std::vector<int> parts = {1, 2, 3, 4, 8};
    bool tcp = true, mpi = false;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--poly" && i + 1 < argc) poly = argv[++i];
        else if (a == "--out" && i + 1 < argc) outDir = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else if (a == "--case" && i + 1 < argc) cases.push_back(argv[++i]);
        else if (a == "--no-tcp") tcp = false;
        else if (a == "--mpi") mpi = true;
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (outDir.empty()) { std::fprintf(stderr, "--out <dizin> gerekli\n"); return 2; }
#ifdef OSCAR_WITH_MPI
    if (mpi) {
        MpiOptions mo;
        mo.recvTimeoutSec = 300;
        MpiComm c(&argc, &argv, mo);
        const int P = c.size();
        int rc = 0;
        try {
            auto meshes = loadMeshes(catal, poly);
            if (c.rank() == 0) std::printf("OSCAR İP-8b1 ParContext MPI testi: %d rank | %s\n", P, MpiComm::libraryVersion().c_str());
            for (auto& e : meshes) {
                if (label(P) > e.second->nCells) continue;
                Fixture fx = makeFixture(e.first, *e.second, P, outDir + "/mpi", c.rank() == 0);
                c.barrier();
                const double t0 = now();
                Acc acc;
                rankChecks(c, fx, acc);
                std::vector<long long> bad;
                for (auto& x : acc.c) bad.push_back(x.second);
                c.allreduce(bad, ReduceOp::Sum);
                if (c.rank() == 0) {
                    Acc tot;
                    for (size_t i = 0; i < bad.size(); ++i) tot.c.push_back({acc.c[i].first, bad[i]});
                    report(fx.name + " P=" + std::to_string(P) + " mpi", {tot}, now() - t0);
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
        auto meshes = loadMeshes(catal, poly);
        std::filesystem::create_directories(outDir);
        for (auto& e : meshes) {
            const Mesh& g = *e.second;
            std::printf("\n== %s: %lld hücre, %lld iç yüz, %lld yüz\n", e.first.c_str(), (long long)g.nCells,
                        (long long)g.nInternalFaces(), (long long)g.nFaces());
            for (int P : parts) {
                if (label(P) > g.nCells) continue;
                Fixture fx = makeFixture(e.first, g, P, outDir, true);
                runThread(fx);
                if (tcp) runTcp(fx);
            }
        }
        // S) Solver kurucusu
        for (const std::string& cf : cases) {
            CaseSpec cs = CaseSpec::load(cf);
            Mesh g = cs.loadMesh();
            std::vector<std::string> wrn;
            cs.bind(g, wrn);
            CaseSpec cs0 = cs;
            Solver S0(g, cs0);
            const std::string nm = std::filesystem::path(cf).stem().string();
            std::printf("\n== Solver kurucusu: %s (%lld hücre)\n", nm.c_str(), (long long)g.nCells);
            for (int P : parts) {
                if (label(P) > g.nCells) continue;
                PartOptions opt;
                const std::vector<int> part = P == 1 ? std::vector<int>(z(g.nCells), 0) : partition(g, P, PartMethod::RCB, opt);
                const double t0 = now();
                std::vector<Acc> acc(z(P));
                std::string err;
                try {
                    ThreadWorld w(P, 120.0);
                    w.run([&](Comm& c) { solverChecks(c, g, part, cs, S0, acc[z(c.rank())]); });
                } catch (const std::exception& e) { err = e.what(); }
                if (!err.empty()) { std::printf("  [HATA] solver %s P=%d: %s\n", nm.c_str(), P, err.c_str()); ++gFail; continue; }
                report("solver " + nm + " P=" + std::to_string(P) + " thread", acc, now() - t0);
            }
        }
        // negatif: alan sayısı farklı HaloPack -> Error (iki tarafta da), kilitlenme yok
        {
            Fixture fx = makeFixture("kutu", *meshes[0].second, 2, outDir, false);
            std::atomic<int> thrown{0};
            try {
                ThreadWorld w(2, 30.0);
                w.run([&](Comm& c) {
                    auto X = ParContext::fromProcessorDir(c, fx.caseDir);
                    std::vector<double> a(z(X->nCells()), 1.0), b(z(X->nCells()), 2.0), ah, bh;
                    HaloPack pk(*X, partag::kEnergy);
                    pk.add(a, ah);
                    if (c.rank() == 0) pk.add(b, bh);
                    try { pk.exchange(); } catch (const Error&) { ++thrown; throw; }
                });
            } catch (const std::exception&) {}
            const bool ok = thrown.load() >= 1;
            std::printf("  negatif: uyumsuz HaloPack paketi -> Error (%d rank): %s\n", thrown.load(), ok ? "GEÇTİ" : "BAŞARISIZ");
            ok ? ++gPass : ++gFail;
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
