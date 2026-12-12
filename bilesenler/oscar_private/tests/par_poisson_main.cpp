// OSCAR Private — İP-8a Poisson test sürücüsü (dağıtık lineer cebir; ayrı main, src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ).
// Derleme (bkz. par_poisson.sh):
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_poisson_main.cpp src/linearAlgebra/linsolve.cpp src/linearAlgebra/amg.cpp
//       src/parallel/decomposition/partition.cpp src/parallel/decomposition/decomp.cpp src/parallel/communication/comm_thread.cpp src/mesh/mesh.cpp src/io/mesh/polymesh_io.cpp src/core/json.cpp
// Problem: -∇²φ = -f  ->  Σ_f a_f (φ_N - φ_P) = f_P V_P, a_f = |Sf|² / |Sf·d| (iki noktalı akı, ortogonal kısım).
//   Dirichlet yamaları (ad=değer), diğer yamalar sıfır akı (Neumann), f = A sin(π x̂) cos(π ŷ) (x̂,ŷ: kutu kutusu
//   içinde normalleştirilmiş koordinat).
// Kullanım:
//   par_poisson (--box N | --polymesh DIZIN) [--dirichlet ad=değer,...] [--ranks 1,2,4] [--methods PCG,GAMG]
//               [--tol 1e-12] [--maxiter 20000] [--repeat 3] [--part rcb|graph|slabx] [--source 1]
//               [--save ÖNEK] [--ref ÖNEK] [--det K] [--serial-check] [--json DOSYA] [--tag ETİKET]
//               [--acc-limit 1e-8]
//   --save ÖNEK   : her (yöntem, rank) çözümünü ÖNEK_<yöntem>_<rank>.bin olarak yaz (global hücre sırası)
//   --ref ÖNEK    : 1-rank referansını ÖNEK_<yöntem>_1.bin'den oku (aynı süreçte 1-rank koşulmadıysa)
//   --det K       : her yapılandırmayı K kez baştan (ThreadWorld + kurulum + çözüm) koşup bit düzeyinde karşılaştır
//   --serial-check: 1 rank'ta paralel yol ile seri yolun (comm=nullptr) bit düzeyinde aynılığını denetle
//   --acc-limit E : n-rank çözümünün 1-rank'a bağıl farkı (max|Δφ|/max|φ1|) için kabul sınırı (varsayılan 1e-8)
//   --verify-reduce: (İP-8k1) çözücünün HER double allreduce'u ağaç sonucu ile Comm::referenceReduce (tüm rank girdileri
//                   rank 0'da toplanıp seri ağaç sırasıyla) bit düzeyinde karşılaştırılır; fark = hata. Sonuç bitleri değişmez.
//   Yöntemler: PCG | PBiCGStab | GaussSeidel | GAMG ; "<yöntem>-yerel" = iletişimsiz donanım tavanı ölçümü
//   (her rank kendi bloğunu comm=nullptr ile --maxiter sabit yinelemeyle çözer).
// Çıkış kodu: 0 = tüm denetimler geçti, 1 = en az biri kaldı, 2 = kullanım hatası.
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "../src/linearAlgebra/amg.hpp"
#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/linearAlgebra/linsolve.hpp"
#include "../src/parallel/decomposition/partition.hpp"

using namespace oscar;

namespace {

int gFail = 0;

double now() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::vector<std::string> splitList(const std::string& s) {
    std::vector<std::string> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) if (!t.empty()) v.push_back(t);
    return v;
}

std::uint64_t fnv1a(const std::vector<scalar>& v) {
    std::uint64_t h = 1469598103934665603ULL;
    const unsigned char* p = reinterpret_cast<const unsigned char*>(v.data());
    for (size_t i = 0; i < v.size() * sizeof(scalar); ++i) { h ^= p[i]; h *= 1099511628211ULL; }
    return h;
}

long peakRssMB() {
    std::ifstream f("/proc/self/status");
    std::string line;
    while (std::getline(f, line))
        if (line.rfind("VmHWM:", 0) == 0) return std::stol(line.substr(6)) / 1024;
    return -1;
}

// İP-8k1: doğrulayıcı sarmalayıcı. İç Comm'u (Portable: binomial ağaç) aynen kullanır; Native politikada her double indirgeme
// kancası (reduceImpl) önce girdileri gatherVec ile toplar, rank 0'da referenceReduce hesaplar ve yayar, sonra iç ağaç allreduce'u
// yapar ve iki sonucu bit düzeyinde karşılaştırır. Dönen sonuç ağaç sonucudur (çözüm bitleri sarmalayıcısız koşuyla aynı).
std::atomic<long long> gVerifyCalls{0}, gVerifyMismatch{0};
class VerifyComm : public Comm {
public:
    explicit VerifyComm(Comm& in) : in_(in) { setCollectivePolicy(CollectivePolicy::Native); }
    int rank() const override { return in_.rank(); }
    int size() const override { return in_.size(); }
    void send(int d, int t, const void* p, std::size_t b) override { in_.send(d, t, p, b); }
    std::vector<char> recv(int s2, int t) override { return in_.recv(s2, t); }
    void abort(const std::string& w) override { in_.abort(w); }
    void barrier() override { in_.barrier(); }
    bool hasNativeCollectives() const override { return true; }
    bool reduceImpl(double* v, std::size_t n, ReduceOp op) override {
        std::vector<double> mine(v, v + n);
        auto all = in_.gatherVec(mine, 0);
        std::vector<double> ref;
        if (in_.rank() == 0) ref = Comm::referenceReduce(all, op);
        in_.broadcastVec(ref, 0);
        in_.allreduce(mine, op);
        if (ref.size() != n || (n && std::memcmp(ref.data(), mine.data(), n * sizeof(double)) != 0)) ++gVerifyMismatch;
        if (in_.rank() == 0) ++gVerifyCalls;
        if (n) std::memcpy(v, mine.data(), n * sizeof(double));
        return true;
    }

private:
    Comm& in_;
};
bool gVerify = false;

struct Problem {
    std::map<std::string, double> dirichlet;   // yama adı -> değer
    double amp = 1.0;
    Vec3 bbMin, bbMax;
    double f(const Vec3& c) const {
        const double pi = 3.14159265358979323846;
        double xh = (c.x - bbMin.x) / std::max(1e-300, bbMax.x - bbMin.x);
        double yh = (c.y - bbMin.y) / std::max(1e-300, bbMax.y - bbMin.y);
        return amp * std::sin(pi * xh) * std::cos(pi * yh);
    }
};

double coeffOf(const Vec3& Sf, double magSf, const Vec3& d) { return magSf * magSf / std::max(1e-300, std::fabs(dot(Sf, d))); }

// Rank'ın matrisini kurar (paralel: arayüz katsayıları dahil). lo: iç yüz sahipleri (çağıran saklar).
void assemble(const SubMesh& s, Comm* comm, const Problem& pb, std::vector<label>& lo, LduAddr& addr,
              std::unique_ptr<LduMatrix>& A, std::vector<scalar>& b) {
    const Mesh& m = s.mesh;
    const label nInt = m.nInternalFaces();
    lo.assign(m.owner.begin(), m.owner.begin() + nInt);
    addr.lo = &lo;
    addr.up = &m.neighbour;
    addr.nCells = m.nCells;
    A = std::make_unique<LduMatrix>(addr);
    A->symmetric = true;
    b.assign(size_t(m.nCells), 0.0);
    for (label f = 0; f < nInt; ++f) {
        label P = m.owner[f], N = m.neighbour[f];
        double a = coeffOf(m.Sf[f], m.magSf[f], m.C[N] - m.C[P]);
        A->upper[f] = A->lower[f] = -a;
        A->diag[P] += a;
        A->diag[N] += a;
    }
    for (int p = 0; p < s.nOrigPatches; ++p) {
        const Patch& pt = m.patches[size_t(p)];
        auto it = pb.dirichlet.find(pt.name);
        if (it == pb.dirichlet.end() || pt.isEmpty()) continue;   // Neumann (sıfır akı)
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            label P = m.owner[f];
            double a = coeffOf(m.Sf[f], m.magSf[f], m.Cf[f] - m.C[P]);
            A->diag[P] += a;
            b[P] += a * it->second;
        }
    }
    for (label c = 0; c < m.nCells; ++c) b[c] -= pb.f(m.C[c]) * m.V[c];
    if (comm) {
        // komşu hücre merkezleri (halo) -> arayüz katsayıları; iki tarafta bit düzeyinde aynı (simetrik)
        Halo halo(s);
        std::vector<std::vector<Vec3>> nbrC;
        halo.exchange(comm[0], m.C, nbrC, 7301);
        A->interfaces = makeInterfaces(s.procPatches);
        for (size_t i = 0; i < s.procPatches.size(); ++i) {
            const ProcPatch& pp = s.procPatches[i];
            const Patch& pt = m.patches[size_t(pp.patch)];
            for (size_t k = 0; k < pp.faceCells.size(); ++k) {
                label f = pt.start + label(k), P = pp.faceCells[k];
                double a = coeffOf(m.Sf[f], m.magSf[f], nbrC[i][k] - m.C[P]);
                A->diag[P] += a;
                A->interfaces[i].coeffs[k] = -a;   // matris girdisi A(P, karşı hücre)
            }
        }
        A->setComm(comm);
    }
}

struct RunResult {
    std::vector<scalar> phi;     // global sıra (rank 0'da)
    SolveStats st;
    std::vector<double> times;   // zamanlanan çözümler
    double setupTime = 0;        // ilk (GAMG kurulumlu) çözüm
    double asmTime = 0;
    int levels = 0;
    long coarsest = 0;
    bool serialSame = true;
    bool serialChecked = false;
};

// "<yöntem>-yerel": donanım tavanı ölçümü — her rank kendi bloğunu İLETİŞİMSİZ (comm=nullptr, arayüzler yok
// sayılır) sabit yineleme sayısıyla çözer. Paralel algoritmanın iletişim/yakınsama maliyeti olmadan aynı yerel
// iş yükünün kaç kat hızlandığını (bellek bant genişliği / önbellek / SMT sınırı) gösterir.
bool isLocal(const std::string& m) { return m.size() > 6 && m.compare(m.size() - 6, 6, "-yerel") == 0; }
std::string baseMethod(const std::string& m) { return isLocal(m) ? m.substr(0, m.size() - 6) : m; }

SolveStats solveWith(const std::string& method, const LduMatrix& A, Gamg& g, std::vector<scalar>& x,
                     const std::vector<scalar>& b, double tol, int maxIter) {
    const std::string bm = baseMethod(method);
    if (bm == "GAMG") return g.solve(A, x, b, SolverControls{"PCG", tol, 0.0, maxIter});
    return A.solve(x, b, SolverControls{bm, tol, 0.0, maxIter});
}

// Not: alt ağların geometrisi her koşuda yeniden hesaplanır (computeGeometry + sync; aynı girdiden aynı bitler).
RunResult runConfig(std::vector<SubMesh>& subs, const Mesh& global, const Problem& pb, const std::string& method,
                    int nRanks, double tol, int maxIter, int repeat, bool serialCheck) {
    RunResult res;
    res.phi.assign(size_t(global.nCells), 0.0);
    ThreadWorld world(nRanks, 600.0);
    world.run([&](Comm& comm0) {
        std::unique_ptr<VerifyComm> vc;
        if (gVerify) vc.reset(new VerifyComm(comm0));
        Comm& comm = vc ? static_cast<Comm&>(*vc) : comm0;
        SubMesh& s = subs[size_t(comm.rank())];
        comm.barrier();
        double ta = now();
        s.mesh.computeGeometry();
        syncProcFaceGeometry(s, comm);
        std::vector<label> lo;
        LduAddr addr;
        std::unique_ptr<LduMatrix> A;
        std::vector<scalar> b;
        assemble(s, &comm, pb, lo, addr, A, b);
        double myTol = tol;
        if (isLocal(method)) {   // iletişimsiz sabit yineleme (bariyerler en yavaş rank'ı ölçer)
            A->setComm(nullptr);
            myTol = 0.0;
        }
        comm.barrier();
        if (comm.rank() == 0) res.asmTime = now() - ta;
        Gamg g;
        std::vector<scalar> x;
        SolveStats st;
        const int nWarm = baseMethod(method) == "GAMG" ? 1 : 0;   // GAMG: ilk çözüm deseni kurar (ayrı raporlanır)
        for (int rep = 0; rep < nWarm + repeat; ++rep) {
            x.assign(size_t(s.mesh.nCells), 0.0);
            comm.barrier();
            double t0 = now();
            st = solveWith(method, *A, g, x, b, myTol, maxIter);
            comm.barrier();
            double t1 = now();
            if (comm.rank() == 0) {
                if (rep < nWarm) res.setupTime = t1 - t0;
                else res.times.push_back(t1 - t0);
            }
        }
        if (comm.rank() == 0) {
            res.st = st;
            res.levels = g.nLevels();
            res.coarsest = long(g.coarsestSize());
        }
        if (isLocal(method)) return;   // tavan ölçümünde çözüm anlamlı değil
        // çözümü rank 0'da global sıraya topla
        auto all = comm.gatherVec(x, 0);
        if (comm.rank() == 0)
            for (int r = 0; r < comm.size(); ++r)
                for (size_t c = 0; c < all[size_t(r)].size(); ++c)
                    res.phi[size_t(subs[size_t(r)].cellMap[c])] = all[size_t(r)][c];
        // seri yol ile karşılaştırma (yalnız 1 rank): comm = nullptr ile aynı matris
        if (serialCheck && comm.size() == 1) {
            A->setComm(nullptr);
            Gamg gs;
            std::vector<scalar> xs(size_t(s.mesh.nCells), 0.0);
            SolveStats ss = solveWith(method, *A, gs, xs, b, tol, maxIter);
            res.serialChecked = true;
            res.serialSame = (xs == x) && ss.iterations == st.iterations && ss.finalResidual == st.finalResidual;
        }
    });
    return res;
}

double median(std::vector<double> v) {
    if (v.empty()) return 0;
    std::sort(v.begin(), v.end());
    return v.size() % 2 ? v[v.size() / 2] : 0.5 * (v[v.size() / 2 - 1] + v[v.size() / 2]);
}

bool readBin(const std::string& path, std::vector<scalar>& v, size_t n) {
    std::ifstream f(path, std::ios::binary);
    if (!f) return false;
    v.resize(n);
    f.read(reinterpret_cast<char*>(v.data()), std::streamsize(n * sizeof(scalar)));
    return bool(f);
}

}  // namespace

int main(int argc, char** argv) {
    std::string polyDir, dirichletArg, saveP, refP, jsonOut, tagName, partName = "rcb";
    int boxN = 0, maxIter = 20000, repeat = 3, det = 0;
    double tol = 1e-12, amp = 1.0, accLimit = 1e-8;
    bool serialCheck = false;
    std::vector<int> ranks = {1, 2, 4};
    std::vector<std::string> methods = {"PCG", "GAMG"};
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) { std::fprintf(stderr, "%s değer bekliyor\n", a.c_str()); std::exit(2); }
            return argv[++i];
        };
        if (a == "--box") boxN = std::stoi(next());
        else if (a == "--polymesh") polyDir = next();
        else if (a == "--dirichlet") dirichletArg = next();
        else if (a == "--ranks") { ranks.clear(); for (auto& t : splitList(next())) ranks.push_back(std::stoi(t)); }
        else if (a == "--methods") methods = splitList(next());
        else if (a == "--tol") tol = std::stod(next());
        else if (a == "--maxiter") maxIter = std::stoi(next());
        else if (a == "--repeat") repeat = std::stoi(next());
        else if (a == "--part") partName = next();
        else if (a == "--source") amp = std::stod(next());
        else if (a == "--save") saveP = next();
        else if (a == "--ref") refP = next();
        else if (a == "--det") det = std::stoi(next());
        else if (a == "--serial-check") serialCheck = true;
        else if (a == "--json") jsonOut = next();
        else if (a == "--tag") tagName = next();
        else if (a == "--acc-limit") accLimit = std::stod(next());
        else if (a == "--verify-reduce") gVerify = true;
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if ((boxN > 0) == !polyDir.empty()) { std::fprintf(stderr, "--box N veya --polymesh DIZIN (yalnız biri)\n"); return 2; }
    try {
        double t0 = now();
        Mesh g;
        Problem pb;
        pb.amp = amp;
        if (boxN > 0) {
            std::ostringstream js;
            js << "{\"n\":[" << boxN << "," << boxN << "," << boxN << "],\"min\":[0,0,0],\"max\":[1,1,1],"
               << "\"faces\":{\"xmin\":\"sol\",\"xmax\":\"sag\",\"ymin\":\"duvar\",\"ymax\":\"duvar\",\"zmin\":\"duvar\","
               << "\"zmax\":\"duvar\"},\"types\":{\"duvar\":\"wall\"}}";
            g = makeBoxMesh(Json::parse(js.str()));
            if (dirichletArg.empty()) dirichletArg = "sol=0,sag=1";
            if (tagName.empty()) tagName = "kutu" + std::to_string(boxN) + "^3";
        } else {
            g = readPolyMesh(polyDir);
            if (dirichletArg.empty()) dirichletArg = "inlet=1,outlet_ana=0,outlet_kat2=0";
            if (tagName.empty()) tagName = "polymesh";
        }
        for (auto& kv : splitList(dirichletArg)) {
            auto p = kv.find('=');
            if (p == std::string::npos) throw Error("--dirichlet ad=değer bekler");
            pb.dirichlet[kv.substr(0, p)] = std::stod(kv.substr(p + 1));
        }
        g.computeGeometry();
        MeshQuality q = g.quality();
        pb.bbMin = q.bbMin;
        pb.bbMax = q.bbMax;
        std::printf("== %s: %lld hücre, %lld iç yüz (ağ+geometri %.2f s); tol=%g, bölümleyici=%s\n", tagName.c_str(),
                    (long long)g.nCells, (long long)g.nInternalFaces(), now() - t0, tol, partName.c_str());
        // geometri alt ağlarda yeniden hesaplanır; global geometriyi bırak (bellek)
        std::vector<Vec3>().swap(g.corrVec);
        std::vector<std::vector<label>>().swap(g.cellFaces);
        std::printf("%-12s %-9s %4s %6s %10s %10s %8s %10s %12s %8s %s\n", "ağ", "yöntem", "rank", "iter", "süre_s",
                    "kurulum_s", "hızlanma", "1rank_fark", "son_kalıntı", "seviye", "özet");
        std::FILE* jf = jsonOut.empty() ? nullptr : std::fopen(jsonOut.c_str(), "a");
        std::map<std::string, std::pair<double, int>> base;   // yöntem -> (1-rank süre, iter)
        std::map<std::string, std::vector<scalar>> ref1;
        for (const std::string& meth : methods) {
            for (int nr : ranks) {
                double tp = now();
                std::vector<int> part;
                if (nr == 1) part.assign(size_t(g.nCells), 0);
                else if (partName == "slabx") {   // deney: x yönünde eşit hücre sayılı dilimler (hücre merkezine göre)
                    std::vector<std::pair<double, label>> xs(size_t(g.nCells));
                    for (label c = 0; c < g.nCells; ++c) xs[size_t(c)] = {g.C[size_t(c)].x, c};
                    std::sort(xs.begin(), xs.end());
                    part.assign(size_t(g.nCells), 0);
                    for (size_t k = 0; k < xs.size(); ++k) part[size_t(xs[k].second)] = int(k * size_t(nr) / xs.size());
                } else part = partition(g, nr, partMethodFromString(partName));
                std::vector<SubMesh> subs = decompose(g, part, nr);
                double tPart = now() - tp;
                RunResult rr = runConfig(subs, g, pb, meth, nr, tol, maxIter, repeat, serialCheck);
                std::uint64_t h = fnv1a(rr.phi);
                // determinizm
                int detSame = -1;
                if (det > 0) {
                    detSame = 0;
                    for (int k = 0; k < det; ++k) {
                        RunResult r2 = runConfig(subs, g, pb, meth, nr, tol, maxIter, 1, false);
                        if (fnv1a(r2.phi) == h && r2.phi == rr.phi) ++detSame;
                    }
                    if (detSame != det) ++gFail;
                }
                // 1-rank farkı
                if (nr == 1) ref1[meth] = rr.phi;
                else if (!ref1.count(meth) && !refP.empty()) {
                    std::vector<scalar> v;
                    if (readBin(refP + "_" + meth + "_1.bin", v, size_t(g.nCells))) ref1[meth] = v;
                }
                double diff = -1;
                if (ref1.count(meth) && !isLocal(meth)) {
                    double mx = 0, dm = 0;
                    for (size_t c = 0; c < rr.phi.size(); ++c) {
                        mx = std::max(mx, std::fabs(ref1[meth][c]));
                        dm = std::max(dm, std::fabs(rr.phi[c] - ref1[meth][c]));
                    }
                    diff = dm / std::max(mx, 1e-300);
                }
                double tm = median(rr.times);
                if (nr == 1) base[meth] = {tm, rr.st.iterations};
                if (!base.count(meth) && !refP.empty()) {
                    std::ifstream bf(refP + "_" + meth + "_1.txt");
                    double bt; int bi;
                    if (bf >> bt >> bi) base[meth] = {bt, bi};
                }
                double sp = base.count(meth) && tm > 0 ? base[meth].first / tm : 0;
                double itInc = base.count(meth) && base[meth].second > 0
                                   ? double(rr.st.iterations) / base[meth].second - 1.0 : 0;
                if (!saveP.empty()) {
                    std::ofstream f(saveP + "_" + meth + "_" + std::to_string(nr) + ".bin", std::ios::binary);
                    f.write(reinterpret_cast<const char*>(rr.phi.data()), std::streamsize(rr.phi.size() * sizeof(scalar)));
                    if (nr == 1) std::ofstream(saveP + "_" + meth + "_1.txt") << tm << " " << rr.st.iterations << "\n";
                }
                std::string notes;
                char buf[256];
                std::snprintf(buf, sizeof buf, "zaman[%s] ", [&] {
                    std::string t;
                    for (double v : rr.times) { char b2[32]; std::snprintf(b2, sizeof b2, "%s%.3f", t.empty() ? "" : ",", v); t += b2; }
                    return t; }().c_str());
                notes += buf;
                std::snprintf(buf, sizeof buf, "hash=%016llx ", (unsigned long long)h);
                notes += buf;
                if (det > 0) { std::snprintf(buf, sizeof buf, "det=%d/%d ", detSame, det); notes += buf; }
                if (rr.serialChecked) { notes += rr.serialSame ? "seri=AYNI " : "seri=FARKLI "; if (!rr.serialSame) ++gFail; }
                if (meth == "GAMG") { std::snprintf(buf, sizeof buf, "kaba=%ld ", rr.coarsest); notes += buf; }
                std::snprintf(buf, sizeof buf, "böl+ayr=%.1fs asm=%.2fs itArtış=%+.1f%% RSS=%ldMB", tPart, rr.asmTime,
                              100 * itInc, peakRssMB());
                notes += buf;
                std::printf("%-12s %-9s %4d %6d %10.3f %10.3f %8.2f %10.2e %12.3e %8d %s\n", tagName.c_str(), meth.c_str(),
                            nr, rr.st.iterations, tm, rr.setupTime, sp, diff, rr.st.finalResidual, rr.levels, notes.c_str());
                std::fflush(stdout);
                if (nr > 1 && diff >= 0 && diff > accLimit) ++gFail;
                if (jf) {
                    std::fprintf(jf,
                                 "{\"mesh\":\"%s\",\"cells\":%lld,\"method\":\"%s\",\"ranks\":%d,\"iter\":%d,\"time_med\":%.6f,"
                                 "\"times\":[%s],\"setup\":%.6f,\"speedup\":%.4f,\"diff1\":%.3e,\"final_res\":%.3e,"
                                 "\"init_res\":%.3e,\"levels\":%d,\"hash\":\"%016llx\",\"det\":%d,\"serial_same\":%d,"
                                 "\"rss_mb\":%ld}\n",
                                 tagName.c_str(), (long long)g.nCells, meth.c_str(), nr, rr.st.iterations, tm,
                                 [&] { std::string t; for (double v : rr.times) { char b2[32]; std::snprintf(b2, sizeof b2, "%s%.6f", t.empty() ? "" : ",", v); t += b2; } return t; }().c_str(),
                                 rr.setupTime, sp, diff, rr.st.finalResidual, rr.st.initialResidual, rr.levels,
                                 (unsigned long long)h, detSame, rr.serialChecked ? int(rr.serialSame) : -1, peakRssMB());
                    std::fflush(jf);
                }
            }
        }
        if (jf) std::fclose(jf);
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        return 1;
    }
    if (gVerify) {
        std::printf("İP-8k1 indirgeme doğrulaması: %lld allreduce çağrısı, referenceReduce'tan farklı %lld\n", gVerifyCalls.load(),
                    gVerifyMismatch.load());
        if (gVerifyMismatch.load() != 0 || gVerifyCalls.load() == 0) ++gFail;
    }
    std::printf("SONUÇ: %s (%d hata)\n", gFail ? "KALDI" : "GEÇTİ", gFail);
    return gFail ? 1 : 0;
}
