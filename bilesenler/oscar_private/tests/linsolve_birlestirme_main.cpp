// OSCAR Private — İP-8b6a: Krylov döngülerinde birleşik indirgeme testi / ölçümü (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ).
// Derleme (bkz. linsolve_birlestirme.sh):
//   g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/linsolve_birlestirme_main.cpp src/linearAlgebra/linsolve.cpp src/parallel/communication/comm_thread.cpp
// Problem: dilim (slab) ayrıştırmalı 3B kutu (nx*ny*nz), 7 noktalı Laplace benzeri LDU matris; z uçlarında Dirichlet,
//   diğer yüzlerde sıfır akı. --asym 1: upper=-1.1, lower=-0.9 (PBiCGStab için asimetrik, konveksiyon benzeri).
// Kullanım:
//   linsolve_birlestirme --bit   [--ranks 0,1,2,4,7,16] [--nx 20 --ny 20 --nz 64]   BİT özeti satırları ("BIT ...")
//   linsolve_birlestirme --say   [--ranks 2,4,16,64]                                  iterasyon başına allreduce/ayırma ("SAYAC ...")
//   linsolve_birlestirme --zaman [--ranks 4,16,64] [--iters 50] [--reps 3]            ThreadWorld süresi ("ZAMAN ...")
//   P=0 : seri (comm=nullptr, tek alt ağ). Bit özetleri eski/yeni linsolve.cpp ile derlenmiş ikililer arasında diff'lenir.
// SAYAC: Comm sarmalayıcısı rank 1'in kök yönündeki (etiket -1) gönderimlerini sayar = çözücünün allreduce sayısı
//   (her allreduce'ta ağaçtaki yaprak olmayan her rank kökten gelen/giden tam bir gönderim yapar; rank 1 yapraktır).
//   İterasyon başına değer (c(2M)-c(M))/M ile, kurulum/son sayısı c(M) - M*iter_basina ile bulunur (tol=1e-300, relTol=0).
// Çıkış kodu: 0 = tüm iç denetimler geçti (P'ler arası yakınsama, hash üretimi), 1 = kaldı, 2 = kullanım hatası.
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <string>
#include <vector>

#include "../src/parallel/communication/comm.hpp"
#include "../src/linearAlgebra/linsolve.hpp"

using namespace oscar;

// ---- ayırma sayacı (tüm thread'ler; yalnız test) -----------------------------------------------------------
static std::atomic<unsigned long long> gAllocs{0};
void* operator new(std::size_t n) {
    gAllocs.fetch_add(1, std::memory_order_relaxed);
    if (void* p = std::malloc(n ? n : 1)) return p;
    throw std::bad_alloc();
}
void operator delete(void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }

namespace {

double now() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::vector<int> parseList(const std::string& s) {
    std::vector<int> v;
    size_t i = 0;
    while (i < s.size()) {
        size_t j = s.find(',', i);
        if (j == std::string::npos) j = s.size();
        if (j > i) v.push_back(std::atoi(s.substr(i, j - i).c_str()));
        i = j + 1;
    }
    return v;
}

// Etiket -1 gönderimlerini sayan sarmalayıcı (yalnız test; Comm'a dokunmaz)
class CountComm : public Comm {
public:
    explicit CountComm(Comm& in) : in_(in) {}
    int rank() const override { return in_.rank(); }
    int size() const override { return in_.size(); }
    void send(int dest, int tag, const void* data, std::size_t bytes) override {
        if (tag == kTagReduce) {
            ++reduceSends;
            reduceDoubles += bytes / sizeof(double);
        } else {
            ++otherSends;
        }
        in_.send(dest, tag, data, bytes);
    }
    std::vector<char> recv(int src, int tag) override { return in_.recv(src, tag); }
    void abort(const std::string& why) override { in_.abort(why); }
    unsigned long long reduceSends = 0, reduceDoubles = 0, otherSends = 0;

private:
    Comm& in_;
};

struct Slab {
    std::vector<label> lo, up;
    LduAddr addr;
    std::vector<scalar> b, x0;   // sağ taraf, başlangıç tahmini (sıfırdan farklı: normFactor'ın xRef/Aref yolu çalışsın)
    label n = 0;
};

// rank'ın dilimi için LDU matrisi ve sağ taraf
void buildSlab(int rank, int P, int nx, int ny, int nz, bool asym, Slab& s, std::unique_ptr<LduMatrix>& A) {
    const int base = nz / P, rem = nz % P;
    const int nzl = base + (rank < rem ? 1 : 0);
    const int k0 = rank * base + std::min(rank, rem);
    s.n = label(nx) * ny * nzl;
    std::vector<int> cnt(size_t(s.n), 0);
    for (int k = 0; k < nzl; ++k)
        for (int j = 0; j < ny; ++j)
            for (int i = 0; i < nx; ++i) {
                const label c = (label(k) * ny + j) * nx + i;
                if (i + 1 < nx) { s.lo.push_back(c); s.up.push_back(c + 1); }
                if (j + 1 < ny) { s.lo.push_back(c); s.up.push_back(c + nx); }
                if (k + 1 < nzl) { s.lo.push_back(c); s.up.push_back(c + label(nx) * ny); }
            }
    s.addr.lo = &s.lo;
    s.addr.up = &s.up;
    s.addr.nCells = s.n;
    A.reset(new LduMatrix(s.addr));
    const scalar cu = asym ? -1.1 : -1.0, cl = asym ? -0.9 : -1.0;
    for (size_t f = 0; f < s.lo.size(); ++f) {
        A->upper[f] = cu;
        A->lower[f] = cl;
        ++cnt[size_t(s.lo[f])];
        ++cnt[size_t(s.up[f])];
    }
    const label layer = label(nx) * ny;
    if (rank > 0) {
        LduInterface li;
        li.nbrRank = rank - 1;
        for (label q = 0; q < layer; ++q) { li.faceCells.push_back(q); li.coeffs.push_back(cl); ++cnt[size_t(q)]; }
        A->interfaces.push_back(li);
    }
    if (rank < P - 1) {
        LduInterface li;
        li.nbrRank = rank + 1;
        for (label q = 0; q < layer; ++q) {
            const label c = label(nzl - 1) * layer + q;
            li.faceCells.push_back(c);
            li.coeffs.push_back(cu);
            ++cnt[size_t(c)];
        }
        A->interfaces.push_back(li);
    }
    for (label c = 0; c < s.n; ++c) A->diag[size_t(c)] = double(cnt[size_t(c)]);   // asimetride satır toplamı ~ köşegen (zayıf baskın): daha çok iterasyon
    if (rank == 0)
        for (label q = 0; q < layer; ++q) A->diag[size_t(q)] += 1.0;   // z=0 Dirichlet
    if (rank == P - 1)
        for (label q = 0; q < layer; ++q) A->diag[size_t(label(nzl - 1) * layer + q)] += 1.0;   // z=nz Dirichlet
    A->symmetric = !asym;
    s.b.resize(size_t(s.n));
    s.x0.resize(size_t(s.n));
    for (int k = 0; k < nzl; ++k)
        for (int j = 0; j < ny; ++j)
            for (int i = 0; i < nx; ++i) {
                const long long g = ((long long)(k0 + k) * ny + j) * nx + i;
                const label c = (label(k) * ny + j) * nx + i;
                s.b[size_t(c)] = std::fmod(double(g) * 0.6180339887498949, 1.0) - 0.5;
                s.x0[size_t(c)] = 0.25 * std::fmod(double(g) * 0.7548776662466927, 1.0) + 0.1;
            }
}

std::uint64_t fnv(const std::vector<scalar>& v) {
    std::uint64_t h = 1469598103934665603ull;
    for (scalar d : v) {
        std::uint64_t u;
        std::memcpy(&u, &d, 8);
        for (int k = 0; k < 8; ++k) { h ^= (u >> (8 * k)) & 0xffu; h *= 1099511628211ull; }
    }
    return h;
}

std::uint64_t bits(double d) {
    std::uint64_t u;
    std::memcpy(&u, &d, 8);
    return u;
}

struct Cfg {
    int nx = 20, ny = 20, nz = 64;
    int iters = 50, reps = 3;
};

struct RunOut {
    SolveStats st;
    std::uint64_t hash = 0;
    unsigned long long reduceSends = 0, reduceDoubles = 0, otherSends = 0, allocs = 0;
    double sec = 0;
};

// Bir (P, yöntem) yapılandırmasını koşar; rank 0'ın (ve rank 1'in sayaçlarının) sonucunu döndürür
RunOut runOne(int P, const std::string& method, bool asym, const Cfg& cfg, int maxIter, scalar tol, scalar relTol) {
    RunOut out;
    std::vector<std::uint64_t> hashes(size_t(std::max(P, 1)), 0);
    std::vector<RunOut> per(size_t(std::max(P, 1)));
    auto body = [&](Comm& c0, int rank, int PP, bool serial) {
        Slab s;
        std::unique_ptr<LduMatrix> A;
        buildSlab(rank, PP, cfg.nx, cfg.ny, cfg.nz, asym, s, A);
        CountComm cc(c0);
        if (!serial) A->setComm(&cc);
        std::vector<scalar> x = s.x0;
        SolverControls ctl;
        ctl.method = method;
        ctl.tolerance = tol;
        ctl.relTol = relTol;
        ctl.maxIter = maxIter;
        if (!serial) c0.barrier();
        const unsigned long long a0 = gAllocs.load();
        const unsigned long long r0 = cc.reduceSends, d0 = cc.reduceDoubles, o0 = cc.otherSends;
        const double t0 = now();
        SolveStats st = A->solve(x, s.b, ctl);
        const double t1 = now();
        RunOut& o = per[size_t(rank)];
        o.st = st;
        o.hash = fnv(x);
        o.reduceSends = cc.reduceSends - r0;
        o.reduceDoubles = cc.reduceDoubles - d0;
        o.otherSends = cc.otherSends - o0;
        o.allocs = gAllocs.load() - a0;
        o.sec = t1 - t0;
        hashes[size_t(rank)] = o.hash;
    };
    if (P == 0) {
        // seri: tek alt ağ, comm = nullptr (Comm yalnız sarmalayıcı için gerekli; kullanılmaz)
        struct Dummy : Comm {
            int rank() const override { return 0; }
            int size() const override { return 1; }
            void send(int, int, const void*, std::size_t) override {}
            std::vector<char> recv(int, int) override { return {}; }
            void abort(const std::string&) override {}
        } d;
        body(d, 0, 1, true);
    } else {
        ThreadWorld w(P);
        w.run([&](Comm& c) { body(c, c.rank(), P, false); });
    }
    out = per[0];
    std::uint64_t h = 1469598103934665603ull;
    for (std::uint64_t u : hashes) { h ^= u; h *= 1099511628211ull; }
    out.hash = h;
    if (P >= 2) {
        out.reduceSends = per[1].reduceSends;
        out.reduceDoubles = per[1].reduceDoubles;
        out.otherSends = per[1].otherSends;
    }
    out.allocs = per[0].allocs;   // rank 0 penceresinde TÜM thread'lerin ayırmaları
    double sm = 0;
    for (int r = 0; r < std::max(P, 1); ++r) sm = std::max(sm, per[size_t(r)].sec);
    out.sec = sm;
    return out;
}

}  // namespace

int main(int argc, char** argv) {
    std::string mode;
    std::vector<int> ranks;
    Cfg cfg;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]() -> std::string { return i + 1 < argc ? argv[++i] : std::string(); };
        if (a == "--bit" || a == "--say" || a == "--zaman") mode = a;
        else if (a == "--ranks") ranks = parseList(next());
        else if (a == "--nx") cfg.nx = std::atoi(next().c_str());
        else if (a == "--ny") cfg.ny = std::atoi(next().c_str());
        else if (a == "--nz") cfg.nz = std::atoi(next().c_str());
        else if (a == "--iters") cfg.iters = std::atoi(next().c_str());
        else if (a == "--reps") cfg.reps = std::atoi(next().c_str());
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (mode.empty()) { std::fprintf(stderr, "kullanım: --bit | --say | --zaman [--ranks ...]\n"); return 2; }
    int fail = 0;
    const char* methods[3] = {"PCG", "PBiCGStab", "GaussSeidel"};
    if (mode == "--bit") {
        if (ranks.empty()) ranks = {0, 1, 2, 4, 7, 16};
        for (int P : ranks) {
            if (P > cfg.nz) continue;
            for (const char* m : methods) {
                const bool asym = std::string(m) == "PBiCGStab";
                RunOut o = runOne(P, m, asym, cfg, 400, 1e-10, 0.0);
                std::printf("BIT P=%d %s it=%d res0=%016llx resF=%016llx hash=%016llx\n", P, m, o.st.iterations,
                            (unsigned long long)bits(o.st.initialResidual), (unsigned long long)bits(o.st.finalResidual),
                            (unsigned long long)o.hash);
                if (o.st.iterations <= 0 || !(o.st.finalResidual < o.st.initialResidual)) { ++fail; std::printf("  [HATA] yakınsama yok\n"); }
            }
            // gevşek relTol (erken çıkış yolu) ve tol altı başlangıç (hemen dönüş) da bit özetine girer
            RunOut o = runOne(P, "PCG", false, cfg, 400, 1e-30, 1e-3);
            std::printf("BIT P=%d PCG-relTol it=%d resF=%016llx hash=%016llx\n", P, o.st.iterations,
                        (unsigned long long)bits(o.st.finalResidual), (unsigned long long)o.hash);
            o = runOne(P, "PBiCGStab", true, cfg, 400, 1e-30, 1e-3);
            std::printf("BIT P=%d PBiCGStab-relTol it=%d resF=%016llx hash=%016llx\n", P, o.st.iterations,
                        (unsigned long long)bits(o.st.finalResidual), (unsigned long long)o.hash);
            o = runOne(P, "PCG", false, cfg, 7, 1e-30, 0.0);   // maxIter bitişi ("bekleyen" kalıntı yolu)
            std::printf("BIT P=%d PCG-maxIter7 it=%d resF=%016llx hash=%016llx\n", P, o.st.iterations,
                        (unsigned long long)bits(o.st.finalResidual), (unsigned long long)o.hash);
            o = runOne(P, "PBiCGStab", true, cfg, 7, 1e-30, 0.0);
            std::printf("BIT P=%d PBiCGStab-maxIter7 it=%d resF=%016llx hash=%016llx\n", P, o.st.iterations,
                        (unsigned long long)bits(o.st.finalResidual), (unsigned long long)o.hash);
            o = runOne(P, "PCG", false, cfg, 400, 1e30, 0.0);   // tol üstü: ilk kalıntıda hemen dönüş
            std::printf("BIT P=%d PCG-hemen it=%d res0=%016llx hash=%016llx\n", P, o.st.iterations,
                        (unsigned long long)bits(o.st.initialResidual), (unsigned long long)o.hash);
        }
    } else if (mode == "--say") {
        if (ranks.empty()) ranks = {2, 4, 16, 64};
        const int M = 20;
        for (int P : ranks) {
            if (P < 2 || P > cfg.nz) continue;
            for (int mi = 0; mi < 3; ++mi) {
                const char* m = methods[mi];
                const bool asym = std::string(m) == "PBiCGStab";
                RunOut a = runOne(P, m, asym, cfg, M, 1e-300, 0.0);
                RunOut b = runOne(P, m, asym, cfg, 2 * M, 1e-300, 0.0);
                const double perIt = double(b.reduceSends - a.reduceSends) / M;
                const double setup = double(a.reduceSends) - M * perIt;
                const double dblPerIt = double(b.reduceDoubles - a.reduceDoubles) / M;
                const double halo = double(b.otherSends - a.otherSends) / M;
                // ayırma: iterasyon başına, rank başına (tüm thread'lerin ayırmaları / P); GS iterasyonu 2 tarama
                const double alloc = double(b.allocs - a.allocs) / M / P;
                std::printf("SAYAC P=%d %s allreduce/iter=%.2f doubles/iter=%.2f setup_allreduce=%.0f halo_gonderim/iter(rank1)=%.2f "
                            "ayirma/iter/rank=%.1f it=%d/%d\n",
                            P, m, perIt, dblPerIt, setup, halo, alloc, a.st.iterations, b.st.iterations);
            }
        }
    } else {
        if (ranks.empty()) ranks = {4, 16, 64};
        for (int P : ranks) {
            if (P > cfg.nz) continue;
            for (const char* m : methods) {
                const bool asym = std::string(m) == "PBiCGStab";
                double best = 1e30;
                for (int r = 0; r < cfg.reps; ++r) {
                    RunOut o = runOne(P, m, asym, cfg, cfg.iters, 1e-300, 0.0);
                    best = std::min(best, o.sec);
                }
                std::printf("ZAMAN P=%d %s hucre=%d iter=%d en_iyi_s=%.4f ms/iter=%.3f\n", P, m, cfg.nx * cfg.ny * cfg.nz, cfg.iters,
                            best, 1e3 * best / cfg.iters);
            }
        }
    }
    std::printf(fail ? "GENEL: BAŞARISIZ\n" : "GENEL: BAŞARILI\n");
    return fail ? 1 : 0;
}
