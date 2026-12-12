// OSCAR Private — İP-8c: TCP arka ucu test sürücüsü (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ).
// Derleme: tests/par_tcp_calistir.py (g++ -std=c++17 -O2 -Wall -Wextra -pthread ... par_tcp_main.cpp comm_tcp.cpp launcher.cpp
//          comm_thread.cpp partition.cpp decomp.cpp mesh.cpp polymesh_io.cpp json.cpp)
//
// Kullanım:
//   par_tcp_test [--only equiv,exc,kill,auth,port,fin,thread,bench]  (thread = yalnız bellek içi parçalar; TSan için) [--catal <polyMesh>] [--work <dizin>] [--json <dosya>]
//   par_tcp_test --tcp --ranks N --scenario <ad> --out <dizin> [--catal ..]    (tek senaryoyu N süreçte koş)
//   par_tcp_test --worker --rank r ...                                         (işçi; başlatıcı çağırır)
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <random>
#include <sstream>
#include <thread>
#include <map>
#include <sys/stat.h>
#include <unistd.h>

#include "../src/linearAlgebra/amg.hpp"
#include "../src/parallel/communication/cluster.hpp"
#include "../src/parallel/communication/comm_tcp.hpp"
#include "../src/linearAlgebra/linsolve.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/parallel/communication/launcher.hpp"
#include "../src/parallel/decomposition/partition.hpp"

using namespace oscar;
namespace fs = std::filesystem;

namespace {

int gFail = 0, gPass = 0;
std::ostringstream gJson;
bool gFirstJson = true;
std::string gCatal, gWork;

void check(bool ok, const std::string& what) {
    if (ok) ++gPass;
    else { ++gFail; std::printf("  [HATA] %s\n", what.c_str()); }
    std::fflush(stdout);
}
void jsonRow(const std::string& obj) {
    gJson << (gFirstJson ? "\n  " : ",\n  ") << obj;
    gFirstJson = false;
}
double now() { return monotonicSec(); }

// --------------------------------------------------------------------------------------- özet (digest) yardımcıları
struct Dig {
    std::string s;
    void raw(const void* p, std::size_t n) { s.append(static_cast<const char*>(p), n); }
    template <class T>
    void vec(const std::vector<T>& v) {
        const std::uint64_t n = v.size();
        raw(&n, 8);
        if (n) raw(v.data(), n * sizeof(T));
    }
    void d(double x) { raw(&x, sizeof(x)); }
    void ll(long long x) { raw(&x, sizeof(x)); }
};

struct Msg { int src, dst, tag; std::vector<char> data; };

std::vector<Msg> makeTraffic(unsigned seed, int P, int nMsg) {
    std::mt19937 rng(seed);
    std::vector<Msg> v;
    for (int i = 0; i < nMsg; ++i) {
        Msg m;
        m.src = int(rng() % unsigned(P));
        m.dst = int(rng() % unsigned(P));   // kendine gönderim de serbest
        m.tag = int(rng() % 4u);
        size_t n = rng() % 3u == 0 ? 0 : rng() % 5000u;
        m.data.resize(n);
        for (auto& ch : m.data) ch = char(rng() & 0xff);
        v.push_back(std::move(m));
    }
    return v;
}

struct MeshCase {
    Mesh g;
    std::vector<int> part;
    int P = 0;
};
std::shared_ptr<MeshCase> makeCase(const std::string& kind, int P) {
    auto mc = std::make_shared<MeshCase>();
    mc->P = P;
    if (kind == "poisson")
        mc->g = makeBoxMesh(Json::parse(
            R"({"n":[20,20,20],"min":[0,0,0],"max":[1,1,1],"faces":{"xmin":"xmin","xmax":"xmax","ymin":"w","ymax":"w","zmin":"w","zmax":"w"},)"
            R"("types":{"w":"wall"}})"));
    else if (kind == "box")
        mc->g = makeBoxMesh(Json::parse(
            R"({"n":[40,30,20],"min":[0,0,0],"max":[2,1.5,1],"grading":[3,1,0.5],)"
            R"("faces":{"xmin":"inlet","xmax":"outlet"},"types":{"ymin":"wall","ymax":"wall"}})"));
    else
        mc->g = readPolyMesh(gCatal);
    mc->g.computeGeometry();
    PartOptions opt;
    mc->part = partition(mc->g, P, PartMethod::RCB, opt);
    return mc;
}

// ============================================================================================ senaryolar
// Her senaryo: Comm üzerinde deterministik iş; dönüş = bu rank'ın gözlemlediği her şeyin ham baytları.
std::string scTraffic(Comm& c) {
    const int P = c.size();
    Dig dg;
    for (int rep = 0; rep < 3; ++rep) {
        auto traffic = makeTraffic(1234u + unsigned(rep) + unsigned(P) * 100u, P, 3000);
        std::mt19937 rng(99u + unsigned(c.rank()) + unsigned(rep));
        for (auto& m : traffic)
            if (m.src == c.rank()) {
                c.send(m.dst, m.tag, m.data.data(), m.data.size());
                if (rng() % 64u == 0) std::this_thread::yield();
            }
        std::vector<const Msg*> mine;
        for (auto& m : traffic)
            if (m.dst == c.rank()) mine.push_back(&m);
        std::vector<std::vector<const Msg*>> byKey(static_cast<size_t>(P * 4));
        for (auto* m : mine) byKey[static_cast<size_t>(m->src * 4 + m->tag)].push_back(m);
        std::vector<size_t> pos(byKey.size(), 0);
        std::vector<int> order;
        for (size_t k = 0; k < byKey.size(); ++k)
            for (size_t i = 0; i < byKey[k].size(); ++i) order.push_back(int(k));
        std::shuffle(order.begin(), order.end(), rng);
        for (int k : order) {
            const Msg* m = byKey[static_cast<size_t>(k)][pos[static_cast<size_t>(k)]++];
            std::vector<char> got = c.recv(m->src, m->tag);
            if (got != m->data) throw Error("traffic: ileti içeriği/sırası bozuk (rep " + std::to_string(rep) + ")");
            dg.vec(got);
        }
        c.barrier();
    }
    return dg.s;
}

std::string scAllreduce(Comm& c) {
    const int P = c.size(), N = 1000;
    std::vector<std::vector<double>> vals(static_cast<size_t>(P), std::vector<double>(N));
    std::mt19937_64 rng(7);
    std::uniform_real_distribution<double> u(-1, 1);
    for (int r = 0; r < P; ++r)
        for (int i = 0; i < N; ++i) vals[size_t(r)][size_t(i)] = u(rng) * std::pow(10.0, double(int(rng() % 30u)) - 15.0);
    const std::vector<double> serial = Comm::referenceReduce(vals, ReduceOp::Sum);   // İP-8k1: binomial ağaç sırası
    Dig dg;
    for (int rep = 0; rep < 5; ++rep) {
        std::mt19937 jr(unsigned(rep * 31 + c.rank()));
        std::this_thread::sleep_for(std::chrono::microseconds(jr() % 2000u));
        std::vector<double> v = vals[size_t(c.rank())];
        c.allreduceSum(v);
        if (std::memcmp(v.data(), serial.data(), N * sizeof(double)) != 0) throw Error("allreduce: binomial ağaç referansından (Comm::referenceReduce) farklı");
        dg.vec(v);
        const double sc = c.allreduceSum(vals[size_t(c.rank())][0] * 1e-3 + 0.1 * c.rank());
        const double mx = c.allreduceMax(double(c.rank()) * 1.5), mn = c.allreduceMin(double(c.rank()) - 0.25);
        const long long ls = c.allreduceSum((long long)c.rank() * 1000003LL);
        dg.d(sc); dg.d(mx); dg.d(mn); dg.ll(ls);
        // tüm rank'larda aynı bit mi? (rank 0 karşılaştırır)
        std::vector<double> mineScalar{sc};
        auto all = c.gatherVec(mineScalar, 0);
        if (c.rank() == 0)
            for (int r = 1; r < P; ++r)
                if (std::memcmp(&all[size_t(r)][0], &all[0][0], sizeof(double)) != 0) throw Error("allreduce: rank'lar arası bit farkı");
    }
    return dg.s;
}

std::string scCollective(Comm& c) {
    const int P = c.size();
    Dig dg;
    const int root = P - 1;
    double x = c.rank() == root ? 3.25 : -1;
    c.broadcast(&x, sizeof(x), root);
    if (x != 3.25) throw Error("broadcast");
    dg.d(x);
    std::vector<int> v;
    if (c.rank() == 0) v = {1, 2, 3, 4, 5, 6, 7};
    c.broadcastVec(v, 0);
    if (v.size() != 7 || v[6] != 7) throw Error("broadcastVec");
    dg.vec(v);
    auto gth = c.gather(c.rank() * 10, 0);
    if (c.rank() == 0) {
        for (int r = 0; r < P; ++r)
            if (gth[size_t(r)] != r * 10) throw Error("gather");
        dg.vec(gth);
    } else if (!gth.empty()) throw Error("gather: root dışı boş olmalı");
    std::vector<double> mine(size_t(c.rank()), double(c.rank()));
    auto gv = c.gatherVec(mine, root);
    if (c.rank() == root)
        for (int r = 0; r < P; ++r) {
            if (gv[size_t(r)].size() != size_t(r)) throw Error("gatherVec");
            dg.vec(gv[size_t(r)]);
        }
    dg.d(c.allreduceMin(double(c.rank())));
    if (P >= 2) {
        if (c.rank() == 0) c.send(1, 3, &x, sizeof(x));
        if (c.rank() == 1) {
            bool thrown = false;
            try { int y; c.recvInto(0, 3, &y, sizeof(y)); } catch (const Error&) { thrown = true; }
            if (!thrown) throw Error("recvInto boyut denetimi");
        }
    }
    c.barrier();
    return dg.s;
}


// ---- dağıtık lineer cebir: Poisson (par_poisson_main.cpp ile aynı ayrıklaştırma) PCG + GAMG; TCP = ThreadWorld bit düzeyinde
double poissonCoeff(const Vec3& Sf, double magSf, const Vec3& d) { return magSf * magSf / std::max(1e-300, std::fabs(dot(Sf, d))); }

std::string scPoisson(Comm& c, const MeshCase& mc) {
    SubMesh s = decomposeRank(mc.g, mc.part, mc.P, c.rank());
    s.mesh.computeGeometry();
    syncProcFaceGeometry(s, c);
    const Mesh& m = s.mesh;
    const label nInt = m.nInternalFaces();
    std::vector<label> lo(m.owner.begin(), m.owner.begin() + nInt);
    LduAddr addr;
    addr.lo = &lo;
    addr.up = &m.neighbour;
    addr.nCells = m.nCells;
    LduMatrix A(addr);
    A.symmetric = true;
    std::vector<scalar> b(size_t(m.nCells), 0.0);
    for (label f = 0; f < nInt; ++f) {
        const label P = m.owner[f], N = m.neighbour[f];
        const double a = poissonCoeff(m.Sf[f], m.magSf[f], m.C[N] - m.C[P]);
        A.upper[f] = A.lower[f] = -a;
        A.diag[P] += a;
        A.diag[N] += a;
    }
    for (int p = 0; p < s.nOrigPatches; ++p) {
        const Patch& pt = m.patches[size_t(p)];
        double val;
        if (pt.name == "xmin") val = 0.0; else if (pt.name == "xmax") val = 1.0; else continue;
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            const label P = m.owner[f];
            const double a = poissonCoeff(m.Sf[f], m.magSf[f], m.Cf[f] - m.C[P]);
            A.diag[P] += a;
            b[P] += a * val;
        }
    }
    for (label cc = 0; cc < m.nCells; ++cc) b[cc] -= std::sin(0.01 * double(s.cellMap[size_t(cc)])) * m.V[cc];
    Halo halo(s);
    std::vector<std::vector<Vec3>> nbrC;
    halo.exchange(c, m.C, nbrC, 7301);
    A.interfaces = makeInterfaces(s.procPatches);
    for (size_t i = 0; i < s.procPatches.size(); ++i) {
        const ProcPatch& pp = s.procPatches[i];
        const Patch& pt = m.patches[size_t(pp.patch)];
        for (size_t k = 0; k < pp.faceCells.size(); ++k) {
            const label f = pt.start + label(k), P = pp.faceCells[k];
            const double a = poissonCoeff(m.Sf[f], m.magSf[f], nbrC[i][k] - m.C[P]);
            A.diag[P] += a;
            A.interfaces[i].coeffs[k] = -a;
        }
    }
    A.setComm(&c);
    Dig dg;
    for (const char* method : {"PCG", "PBiCGStab", "GAMG"}) {
        Gamg g;
        std::vector<scalar> x(size_t(m.nCells), 0.0);
        SolveStats st;
        if (std::string(method) == "GAMG") st = g.solve(A, x, b, SolverControls{"PCG", 1e-10, 0.0, 400});
        else st = A.solve(x, b, SolverControls{method, 1e-10, 0.0, 2000});
        dg.vec(x);
        dg.ll(st.iterations);
        dg.d(st.finalResidual);
        if (!(st.finalResidual < 1e-8)) throw Error(std::string("poisson: ") + method + " yakınsamadı");
    }
    return dg.s;
}

std::uint64_t fnv(const std::vector<char>& v) {
    std::uint64_t h = 1469598103934665603ull;
    for (char ch : v) { h ^= static_cast<unsigned char>(ch); h *= 1099511628211ull; }
    return h;
}

// büyük/küçük iletiler: sıfır bayt, 1 bayt, 1 MiB, 24 MiB; herkes herkese ÖNCE gönderir sonra alır (tamponlu gönderim)
std::string scBig(Comm& c) {
    const int P = c.size();
    Dig dg;
    const std::size_t sizes[] = {0, 1, 7, 65536, 1u << 20, 24u << 20};
    int tag = 0;
    for (std::size_t sz : sizes) {
        std::vector<char> data(sz);
        std::mt19937 rng(unsigned(c.rank() * 7 + 1) + unsigned(sz));
        for (auto& ch : data) ch = char(rng() & 0xff);
        for (int r = 0; r < P; ++r)
            if (r != c.rank()) c.send(r, tag, data.data(), data.size());
        for (int r = 0; r < P; ++r)
            if (r != c.rank()) {
                std::vector<char> got = c.recv(r, tag);
                std::vector<char> want(sz);
                std::mt19937 rr(unsigned(r * 7 + 1) + unsigned(sz));
                for (auto& ch : want) ch = char(rr() & 0xff);
                if (got != want) throw Error("büyük ileti bozuk (boyut " + std::to_string(sz) + ")");
                dg.ll((long long)got.size());
                const std::uint64_t h = fnv(got);
                dg.raw(&h, 8);
            }
        ++tag;
    }
    // çok sayıda küçük ileti (sıra korunumu)
    const int M = 20000;
    for (int i = 0; i < M; ++i) c.send((c.rank() + 1) % P, 50, &i, sizeof(i));
    for (int i = 0; i < M; ++i) {
        int j = -1;
        c.recvInto((c.rank() + P - 1) % P, 50, &j, sizeof(j));
        if (j != i) throw Error("küçük ileti sırası bozuk");
    }
    c.barrier();
    return dg.s;
}

std::string scHalo(Comm& c, const MeshCase& mc) {
    const Mesh& g = mc.g;
    SubMesh s = decomposeRank(g, mc.part, mc.P, c.rank());
    s.mesh.computeGeometry();
    syncProcFaceGeometry(s, c);
    Halo halo(s);
    std::vector<long long> ids(s.cellMap.begin(), s.cellMap.end());
    std::vector<Vec3> vv(ids.size());
    for (size_t i = 0; i < ids.size(); ++i) vv[i] = Vec3(double(ids[i]), 2.0 * double(ids[i]) + 0.5, -double(ids[i]));
    std::vector<std::vector<long long>> nIds;
    std::vector<std::vector<Vec3>> nVv;
    halo.exchange(c, ids, nIds);
    halo.exchange(c, vv, nVv, 7002);
    Dig dg;
    long long bad = 0;
    for (size_t i = 0; i < s.procPatches.size(); ++i) {
        const ProcPatch& pp = s.procPatches[i];
        for (size_t k = 0; k < pp.globalFaces.size(); ++k) {
            const label gf = pp.globalFaces[k];
            const label mine = s.cellMap[static_cast<size_t>(pp.faceCells[k])];
            const label other = g.owner[static_cast<size_t>(gf)] == mine ? g.neighbour[static_cast<size_t>(gf)] : g.owner[static_cast<size_t>(gf)];
            const double o = double(other);
            if (nIds[i][k] != other) ++bad;
            if (!(nVv[i][k].x == o && nVv[i][k].y == 2.0 * o + 0.5 && nVv[i][k].z == -o)) ++bad;
        }
        dg.vec(nIds[i]);
        for (auto& w : nVv[i]) { dg.d(w.x); dg.d(w.y); dg.d(w.z); }
        // eşitlenmiş işlemci yüzü geometrisi (bit düzeyinde karşılaştırılacak)
        const Patch& pt = s.mesh.patches[static_cast<size_t>(pp.patch)];
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            const Vec3 &a = s.mesh.Sf[static_cast<size_t>(f)], &b = s.mesh.Cf[static_cast<size_t>(f)];
            dg.d(a.x); dg.d(a.y); dg.d(a.z); dg.d(b.x); dg.d(b.y); dg.d(b.z);
            dg.d(s.mesh.magSf[static_cast<size_t>(f)]);
        }
    }
    double lv = 0;
    for (double v : s.mesh.V) lv += v;
    dg.d(c.allreduceSum(lv));
    dg.ll(c.allreduceSum((long long)s.mesh.nCells));
    if (bad) throw Error("halo: " + std::to_string(bad) + " hatalı değer");
    if (c.allreduceSum((long long)s.mesh.nCells) != (long long)g.nCells) throw Error("halo: hücre toplamı");
    return dg.s;
}

// ölçüm: rank 0 metin satırları döndürür
std::string scBench(Comm& c) {
    const int P = c.size();
    std::ostringstream out;
    char line[256];
    auto pingpong = [&](std::size_t bytes, int iters) {
        std::vector<char> buf(bytes, 1);
        c.barrier();
        const double t0 = now();
        for (int i = 0; i < iters; ++i) {
            if (c.rank() == 0) { c.send(1, 1, buf.data(), bytes); c.recv(1, 1); }
            else if (c.rank() == 1) { c.recv(0, 1); c.send(0, 1, buf.data(), bytes); }
        }
        const double dt = now() - t0;
        c.barrier();
        if (c.rank() == 0) {
            const double oneway = dt / iters / 2;
            std::snprintf(line, sizeof(line), "pingpong %10zu B : tek yön gecikme %10.1f us, bant %9.1f MB/s  (%d tekrar)\n", bytes, oneway * 1e6,
                          double(bytes) / oneway / 1e6, iters);
            out << line;
        }
    };
    pingpong(8, 4000);
    pingpong(1024, 3000);
    pingpong(65536, 800);
    pingpong(1u << 20, 80);
    pingpong(16u << 20, 8);
    pingpong(64u << 20, 3);
    {   // halka: hepsi eşzamanlı 4 MiB gönderir (halo benzeri); toplam bant
        const std::size_t bytes = 4u << 20;
        const int iters = 20;
        std::vector<char> buf(bytes, 2);
        c.barrier();
        const double t0 = now();
        for (int i = 0; i < iters; ++i) {
            c.send((c.rank() + 1) % P, 2, buf.data(), bytes);
            c.recv((c.rank() + P - 1) % P, 2);
        }
        c.barrier();
        const double dt = now() - t0;
        if (c.rank() == 0) {
            std::snprintf(line, sizeof(line), "halka    %10zu B x %d rank eşzamanlı: toplam %9.1f MB/s (rank başına %.1f MB/s)\n", bytes, P,
                          double(bytes) * iters * P / dt / 1e6, double(bytes) * iters / dt / 1e6);
            out << line;
        }
    }
    {
        c.barrier();
        double t0 = now();
        for (int i = 0; i < 2000; ++i) c.allreduceSum(1.0);
        double dt = (now() - t0) / 2000;
        if (c.rank() == 0) { std::snprintf(line, sizeof(line), "allreduce 1 double, %d rank: %9.1f us/çağrı\n", P, dt * 1e6); out << line; }
        std::vector<double> big(1000000, 1.0);
        c.barrier();
        t0 = now();
        for (int i = 0; i < 10; ++i) c.allreduceSum(big);
        dt = (now() - t0) / 10;
        if (c.rank() == 0) { std::snprintf(line, sizeof(line), "allreduce 1e6 double (8 MB), %d rank: %9.2f ms/çağrı\n", P, dt * 1e3); out << line; }
        c.barrier();
        t0 = now();
        for (int i = 0; i < 1000; ++i) c.barrier();
        dt = (now() - t0) / 1000;
        if (c.rank() == 0) { std::snprintf(line, sizeof(line), "barrier, %d rank: %9.1f us/çağrı\n", P, dt * 1e6); out << line; }
    }
    return c.rank() == 0 ? out.str() : std::string();
}

// ============================================================================ işçi tarafı senaryo çalıştırıcı
std::string argOf(const std::vector<std::string>& rest, const std::string& key, const std::string& def = "") {
    for (size_t i = 0; i + 1 < rest.size(); ++i)
        if (rest[i] == key) return rest[i + 1];
    return def;
}
void writeFile(const std::string& path, const std::string& s) {
    std::ofstream f(path, std::ios::binary);
    f << s;
}
std::string readFile(const std::string& path) {
    std::ifstream f(path, std::ios::binary);
    std::stringstream ss;
    ss << f.rdbuf();
    return ss.str();
}

std::string runScenario(const std::string& name, Comm& c, const std::string& out, std::shared_ptr<MeshCase> mc) {
    if (name == "traffic") return scTraffic(c);
    if (name == "allreduce") return scAllreduce(c);
    if (name == "collective") return scCollective(c);
    if (name == "big") return scBig(c);
    if (name == "bench") return scBench(c);
    if (name == "halo-box" || name == "halo-catal") return scHalo(c, *mc);
    if (name == "poisson") return scPoisson(c, *mc);
    if (name == "noop") { c.barrier(); return ""; }
    if (name == "exc") {   // rank 2 hata atar, diğerleri asla gelmeyecek iletiyi/barrier'ı bekler
        try {
            if (c.rank() == 2) {
                c.send(0, 5, "x", 1);
                std::this_thread::sleep_for(std::chrono::milliseconds(200));
                throw std::runtime_error("rank 2 kasıtlı hata");
            }
            if (c.rank() == 0) c.recv(2, 5);
            if (c.rank() % 2) c.recv(2, 9);
            c.barrier();
            c.allreduceSum(1.0);
        } catch (const CommAborted& e) {
            writeFile(out + "/exc_msg_" + std::to_string(c.rank()) + ".txt", e.what());
            throw;
        }
        return "";
    }
    if (name == "hang") {   // sonsuz allreduce döngüsü (dışarıdan öldürme/dondurma testleri)
        for (;;) {
            c.allreduceSum(1.0);
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
    }
    if (name == "vanish") {   // rank 1 sessizce kaybolur (BYE yok, çıkış kodu 0): bağlantı kopması benzetimi
        for (int i = 0;; ++i) {
            c.allreduceSum(1.0);
            if (c.rank() == 1 && i == 5) std::_Exit(0);
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
    }
    if (name == "finished") {   // rank 1 hemen biter; rank 0 ondan hiç gelmeyecek iletiyi bekler
        if (c.rank() == 0) c.recv(1, 5);
        return "";
    }
    throw Error("bilinmeyen senaryo: " + name);
}

int workerMain(const TcpCli& cli) {
    const std::string sc = argOf(cli.rest, "--scenario"), out = argOf(cli.rest, "--out");
    const std::string catal = argOf(cli.rest, "--catal");
    if (!catal.empty()) gCatal = catal;
    const std::string delay = argOf(cli.rest, "--delay");
    double dsec = delay.empty() ? 0.0 : std::stod(delay);
    if (!argOf(cli.rest, "--late-rank").empty() && std::stoi(argOf(cli.rest, "--late-rank")) == cli.opt.rank) dsec += std::stod(argOf(cli.rest, "--late", "0"));
    if (dsec > 0) std::this_thread::sleep_for(std::chrono::milliseconds(static_cast<int>(1000 * dsec)));   // kurulum yarışı testi
    return runAsWorker(cli, [&](Comm& c) {
        std::shared_ptr<MeshCase> mc;
        if (sc == "halo-box") mc = makeCase("box", c.size());
        if (sc == "poisson") mc = makeCase("poisson", c.size());
        if (sc == "halo-catal") mc = makeCase("catal", c.size());
        std::string dg = runScenario(sc, c, out, mc);
        if (!out.empty()) writeFile(out + "/" + sc + "_" + std::to_string(c.rank()) + ".bin", dg);
    });
}

// ============================================================================================ sürücü
std::vector<std::string> runThreads(const std::string& sc, int P, double* secs = nullptr) {
    std::vector<std::string> res(static_cast<size_t>(P));
    std::shared_ptr<MeshCase> mc;
    if (sc == "halo-box") mc = makeCase("box", P);
    if (sc == "poisson") mc = makeCase("poisson", P);
    if (sc == "halo-catal") mc = makeCase("catal", P);
    ThreadWorld w(P, 120.0);
    const double t0 = now();
    w.run([&](Comm& c) { res[static_cast<size_t>(c.rank())] = runScenario(sc, c, "", mc); });
    if (secs) *secs = now() - t0;
    return res;
}

LaunchSpec baseSpec(int P, const std::string& sc, const std::string& dir) {
    LaunchSpec sp;
    sp.exe = selfExePath();
    sp.ranks = P;
    sp.workerArgs = {"--scenario", sc, "--out", dir, "--tag", "oscar-tag-" + std::to_string(getpid()) + "-" + sc};
    if (!gCatal.empty()) { sp.workerArgs.push_back("--catal"); sp.workerArgs.push_back(gCatal); }
    sp.maxSec = 150;
    return sp;
}

std::string mkdir(const std::string& n) {
    const std::string d = gWork + "/" + n;
    fs::create_directories(d);
    return d;
}

int countProcs(const std::string& pat) {   // pgrep -f "[o]scar-tag-..." (kendi sh'ini yakalamasın diye köşeli parantez hilesi)
    const std::string p2 = "[" + pat.substr(0, 1) + "]" + pat.substr(1);
    FILE* f = popen(("pgrep -f '" + p2 + "' | wc -l").c_str(), "r");
    int n = -1;
    if (f) { if (std::fscanf(f, "%d", &n) != 1) n = -1; pclose(f); }
    return n;
}

void testEquiv(const std::vector<int>& Ps) {
    std::printf("\n== E: bellek içi (ThreadWorld) ile TCP (ayrı süreçler) bit düzeyinde eşdeğerlik\n");
    std::printf("%-12s %3s %10s %10s  %s\n", "senaryo", "P", "thread_s", "tcp_s", "sonuç");
    std::vector<std::pair<std::string, std::vector<int>>> plan = {
        {"traffic", Ps}, {"allreduce", Ps}, {"collective", Ps}, {"big", {2, 4}}, {"halo-box", {2, 3, 4, 8}}, {"poisson", {2, 4}}};
    if (!gCatal.empty()) plan.push_back({"halo-catal", {4, 8}});
    plan.push_back({"traffic", {1}});
    for (auto& pl : plan)
        for (int P : pl.second) {
            const std::string& sc = pl.first;
            double ts = 0;
            std::vector<std::string> ref;
            try { ref = runThreads(sc, P, &ts); } catch (const std::exception& e) { check(false, sc + " P=" + std::to_string(P) + " thread: " + e.what()); continue; }
            const std::string dir = mkdir("eq_" + sc + "_" + std::to_string(P));
            const LaunchResult r = launchLocal(baseSpec(P, sc, dir));
            bool same = r.ok;
            std::size_t bytes = 0;
            for (int k = 0; k < P && r.ok; ++k) {
                const std::string got = readFile(dir + "/" + sc + "_" + std::to_string(k) + ".bin");
                bytes += got.size();
                if (got != ref[static_cast<size_t>(k)] || (got.empty() && sc != "noop" && ref[static_cast<size_t>(k)].empty() && false)) same = false;
            }
            std::printf("%-12s %3d %10.2f %10.2f  %s (özet %zu bayt)\n", sc.c_str(), P, ts, r.totalSec, same ? "AYNI BİTLER" : "FARKLI/BAŞARISIZ", bytes);
            check(same, "eşdeğerlik " + sc + " P=" + std::to_string(P));
            jsonRow("{\"test\":\"equiv\",\"scenario\":\"" + sc + "\",\"P\":" + std::to_string(P) + ",\"same\":" + (same ? "true" : "false") +
                    ",\"thread_s\":" + std::to_string(ts) + ",\"tcp_s\":" + std::to_string(r.totalSec) + ",\"digestBytes\":" + std::to_string(bytes) + "}");
        }
}

void testExc() {
    std::printf("\n== X: istisna yayılımı (TCP, 6 süreç; zaman aşımı YOK)\n");
    int ok = 0;
    for (int rep = 0; rep < 3; ++rep) {
        const std::string dir = mkdir("exc" + std::to_string(rep));
        const LaunchResult r = launchLocal(baseSpec(6, "exc", dir));
        bool good = !r.ok && r.exitCodes[2] == kExitError && r.totalSec < 10.0 && r.rootCode == kExitError;
        int nAb = 0;
        for (int k = 0; k < 6; ++k)
            if (k != 2) {
                good = good && r.exitCodes[static_cast<size_t>(k)] == kExitAborted;
                const std::string m = readFile(dir + "/exc_msg_" + std::to_string(k) + ".txt");
                if (m.find("rank 2 kasıtlı hata") != std::string::npos) ++nAb;
            }
        good = good && nAb == 5;
        std::printf("  rep %d: kodlar", rep);
        for (int c : r.exitCodes) std::printf(" %d", c);
        std::printf("  süre %.2f s, kök neden mesajı 5 rank'a ulaştı: %d/5\n", r.totalSec, nAb);
        ok += good;
    }
    check(ok == 3, "istisna yayılımı: kök hata rank 2 (kod 1), diğerleri CommAborted (kod 5), kök neden mesajı iletilir (3 tekrar)");
    jsonRow("{\"test\":\"exception_propagation_tcp\",\"ok\":" + std::to_string(ok) + ",\"of\":3}");
}

void faultTest(const std::string& label, int P, int faultRank, bool stop, const std::string& scenario) {
    const std::string dir = mkdir("fault_" + label);
    LaunchSpec sp = baseSpec(P, scenario, dir);
    sp.faultRank = faultRank;
    sp.faultAfterSec = 1.5;
    sp.faultStop = stop;
    sp.graceSec = 15;
    const LaunchResult r = launchLocal(sp);
    double lastOther = 0;
    bool others5 = true, noForced = true;
    for (int k = 0; k < P; ++k) {
        if (k == faultRank) continue;
        lastOther = std::max(lastOther, r.exitSec[static_cast<size_t>(k)]);
        others5 = others5 && (r.exitCodes[static_cast<size_t>(k)] == kExitAborted);
        noForced = noForced && !r.forcedKill[static_cast<size_t>(k)];
    }
    const double detect = lastOther - r.faultSec;
    const bool alive = countProcs("oscar-tag-" + std::to_string(getpid()) + "-" + scenario) > 0;
    std::printf("  %-34s P=%d: hata t=%.2f s; diğer rank'lar kod5=%s, zorla öldürülen yok=%s; hatadan son çıkışa %.2f s; artık süreç=%s\n",
                label.c_str(), P, r.faultSec, others5 ? "evet" : "HAYIR", noForced ? "evet" : "HAYIR", detect, alive ? "VAR" : "yok");
    check(others5 && noForced && detect <= 10.0 && !alive && r.faultSec > 0,
          "hata kancası " + label + ": tüm rank'lar CommAborted ile <=10 s'de çıktı, artık süreç yok");
    if (stop) check(r.forcedKill[static_cast<size_t>(faultRank)], label + ": dondurulan süreç başlatıcıca temizlendi");
    jsonRow("{\"test\":\"fault\",\"label\":\"" + label + "\",\"P\":" + std::to_string(P) + ",\"detect_s\":" + std::to_string(detect) +
            ",\"others_aborted\":" + (others5 ? "true" : "false") + ",\"leftover\":" + (alive ? "true" : "false") + "}");
}

void testKill() {
    std::printf("\n== K: işçi ölümü / kopma / dondurma / başlatıcı ölümü (kabul: <= 10 s, artık süreç yok)\n");
    faultTest("SIGKILL rank 3 (orta)", 6, 3, false, "hang");
    faultTest("SIGKILL rank 0 (master)", 4, 0, false, "hang");
    faultTest("SIGKILL rank 3 (son)", 4, 3, false, "hang");
    faultTest("SIGSTOP rank 2 (donmuş süreç)", 4, 2, true, "hang");
    {   // rank 1 çıkış kodu 0 ile kayıp (BYE'siz kopma)
        const std::string dir = mkdir("vanish");
        const LaunchResult r = launchLocal(baseSpec(4, "vanish", dir));
        bool good = !r.ok && r.exitCodes[1] == 0 && r.totalSec < 10;
        for (int k : {0, 2, 3}) good = good && r.exitCodes[static_cast<size_t>(k)] == kExitAborted;
        std::printf("  BYE'siz kopma (rank 1 _Exit(0)): kodlar");
        for (int c : r.exitCodes) std::printf(" %d", c);
        std::printf(", %.2f s\n", r.totalSec);
        check(good, "BYE'siz bağlantı kopması tüm rank'larca CommAborted olarak algılandı");
    }
    {   // başlatıcıyı SIGKILL'le: işçiler de ölmeli
        const std::string tag = "oscar-tag-launcherkill-" + std::to_string(getpid());
        std::vector<std::string> a = {"--tcp", "--ranks", "4", "--scenario", "hang", "--out", mkdir("lk"), "--tag", tag};
        ProcHandle ph;
        std::string err;
        const bool sp = spawnProcess(selfExePath(), a, {}, ph, err);
        check(sp, "başlatıcı süreç başlatıldı");
        if (sp) {
            std::this_thread::sleep_for(std::chrono::milliseconds(2000));
            const int before = countProcs(tag);
            killProcess(ph, true);
            int code;
            while (!pollProcess(ph, code)) std::this_thread::sleep_for(std::chrono::milliseconds(10));
            const double t0 = now();
            int left = 99;
            while (now() - t0 < 5.0 && (left = countProcs(tag)) > 0) std::this_thread::sleep_for(std::chrono::milliseconds(50));
            std::printf("  başlatıcı SIGKILL: önce %d süreç vardı (başlatıcı + 4 işçi), sonra %d kaldı (%.2f s içinde)\n", before, left, now() - t0);
            check(before == 5 && left == 0, "başlatıcı ölünce işçiler de ölür (artık süreç yok)");
        }
    }
}

void testAuth() {
    std::printf("\n== A: kimlik doğrulama\n");
    // SHA-256 / HMAC test vektörleri
    check(toHex(sha256("abc", 3)) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", "SHA-256('abc')");
    check(toHex(sha256("", 0)) == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "SHA-256('')");
    check(toHex(hmacSha256(std::string(20, '\x0b'), "Hi There")) == "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7", "HMAC-SHA256 RFC4231 #1");
    check(toHex(hmacSha256("Jefe", "what do ya want for nothing?")) == "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843", "HMAC-SHA256 RFC4231 #2");
    check(tcpRandomToken().size() == 64 && tcpRandomToken() != tcpRandomToken(), "rastgele belirteç 64 hex, her seferinde farklı");
    // süreç içi: yanlış belirteç
    {
        int port = 0;
        net::Socket l = net::listenOn("127.0.0.1", 0, port);
        net::closeSocket(l);
        std::string e0, e1;
        std::string t0, t1;
        auto run = [&](int rank, const std::string& token, std::string& what, std::string& type) {
            TcpOptions o;
            o.rank = rank; o.size = 2; o.master = "127.0.0.1:" + std::to_string(port); o.token = token; o.connectTimeoutSec = 3;
            try { auto c = TcpComm::create(o); c->finalize(); what = "tamam"; }
            catch (const TcpAuthError& e) { what = e.what(); type = "auth"; }
            catch (const TcpPortBusyError& e) { what = e.what(); type = "busy"; }
            catch (const TcpSetupError& e) { what = e.what(); type = "setup"; }
            catch (const std::exception& e) { what = e.what(); type = "diğer"; }
        };
        const double t = now();
        std::thread a([&] { run(0, "dogru-belirtec", e0, t0); }), b([&] { run(1, "yanlis-belirtec", e1, t1); });
        a.join(); b.join();
        const double dt = now() - t;
        std::printf("  yanlış belirteç (süreç içi, 2 rank): rank1 -> %s: %s\n                                        rank0 -> %s: %s  (%.2f s)\n", t1.c_str(), e1.c_str(), t0.c_str(), e0.c_str(), dt);
        check(t1 == "auth" && t0 == "setup" && e0.find("zaman aşımı") != std::string::npos && dt < 6.0,
              "yanlış belirteçli rank reddedilir (TcpAuthError); doğru rank kurulumda zaman aşımı alır, kabul etmez");
    }
    // sahte master (belirteci bilmiyor): istemci reddeder
    {
        int port = 0;
        net::Socket l = net::listenOn("127.0.0.1", 0, port);
        std::thread srv([&] {
            net::Socket s = net::acceptOne(l, 5.0);
            if (s == net::kInvalid) return;
            char ch[20] = {'O', 'S', 'C', '1'};
            net::sendAll(s, ch, 20);
            char buf[50];
            net::recvAll(s, buf, 50);   // 18 başlık + 32 mac (adv boş)
            char rep[33] = {1};
            net::sendAll(s, rep, 33);
            std::this_thread::sleep_for(std::chrono::milliseconds(200));
            net::closeSocket(s);
        });
        TcpOptions o;
        o.rank = 1; o.size = 2; o.master = "127.0.0.1:" + std::to_string(port); o.token = "x"; o.connectTimeoutSec = 3;
        std::string what, type;
        try { auto c = TcpComm::create(o); what = "tamam"; } catch (const TcpAuthError& e) { what = e.what(); type = "auth"; } catch (const std::exception& e) { what = e.what(); type = "diğer"; }
        srv.join();
        net::closeSocket(l);
        std::printf("  sahte master: %s\n", what.c_str());
        check(type == "auth" && what.find("sunucu belirteci bilmiyor") != std::string::npos, "karşılıklı doğrulama: belirteci bilmeyen sunucu reddedilir");
    }
    // süreçler: yanlış belirteçli rank 1
    {
        LaunchSpec sp = baseSpec(3, "noop", mkdir("auth_bad"));
        sp.tokenOverrideRank = 1;
        sp.connectTimeoutSec = 4;
        sp.graceSec = 10;
        const LaunchResult r = launchLocal(sp);
        std::printf("  3 süreç, rank 1 yanlış belirteçli: kodlar");
        for (int c : r.exitCodes) std::printf(" %d", c);
        std::printf(" (%.2f s)\n", r.totalSec);
        check(!r.ok && r.exitCodes[1] == kExitAuth && r.exitCodes[0] != 0 && r.exitCodes[2] != 0 && r.totalSec < 10.0,
              "yanlış belirteçli süreç kod 4 ile reddedildi; iş yanlış rank'la ASLA tamamlanmadı");
    }
    // sahtekâr (yanlış belirteçli aynı rank numarası) + çöp bağlantılar varken doğru iş tamamlanır
    {
        int port = 0;
        net::Socket l = net::listenOn("127.0.0.1", 0, port);
        net::closeSocket(l);
        const std::string dir = mkdir("auth_impostor");
        ProcHandle imp;
        std::string err;
        const bool sp0 = spawnProcess(selfExePath(),
                                      {"--worker", "--rank", "1", "--size", "3", "--master", "127.0.0.1:" + std::to_string(port), "--connect-timeout", "10",
                                       "--scenario", "noop", "--out", dir},
                                      {{"OSCAR_TOKEN", "sahtekar"}}, imp, err);
        check(sp0, "sahtekâr süreç başlatıldı");
        // çöp + sessiz bağlantı: kurulum sırasında master portuna
        std::thread junk([&] {
            const double t0 = now();
            net::Socket quiet = net::kInvalid;
            while (now() - t0 < 6.0) {
                net::Socket s = net::connectTo("127.0.0.1", port, 0.3);
                if (s != net::kInvalid) {
                    if (quiet == net::kInvalid) { quiet = s; continue; }   // ilk bağlantı sessiz kalır
                    const char* g = "GET / HTTP/1.0\r\n\r\n";
                    net::sendAll(s, g, std::strlen(g));
                    net::closeSocket(s);
                    break;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(3500));
            net::closeSocket(quiet);
        });
        LaunchSpec sp = baseSpec(3, "noop", dir);
        // rank 0/1 0.5 s'de, rank 2 2.5 s'de başlar: sahtekâr ve çöp bağlantılar 2 s'lik kurulum penceresine düşer
        for (const char* a : {"--delay", "0.5", "--late-rank", "2", "--late", "2.0"}) sp.workerArgs.push_back(a);
        sp.port = port;
        sp.connectTimeoutSec = 20;
        const LaunchResult r = launchLocal(sp);
        junk.join();
        int icode = -1;
        const double t0 = now();
        while (!pollProcess(imp, icode) && now() - t0 < 10) std::this_thread::sleep_for(std::chrono::milliseconds(10));
        std::printf("  sahtekâr + çöp bağlantı varken: doğru iş ok=%s (%.2f s), sahtekâr çıkış kodu %d\n", r.ok ? "evet" : "HAYIR", r.totalSec, icode);
        check(r.ok && icode == kExitAuth, "reddedilen sahtekâr/çöp bağlantılar doğru işi bozmaz; sahtekâr kod 4 alır");
    }
}

void testPort() {
    std::printf("\n== P: dolu port\n");
    int port = 0;
    net::Socket l = net::listenOn("127.0.0.1", 0, port);   // portu biz tutuyoruz
    {
        TcpOptions o;
        o.rank = 0; o.size = 2; o.master = "127.0.0.1:" + std::to_string(port); o.token = "t"; o.connectTimeoutSec = 3;
        std::string what, type;
        try { auto c = TcpComm::create(o); what = "tamam"; } catch (const TcpPortBusyError& e) { what = e.what(); type = "busy"; } catch (const std::exception& e) { what = e.what(); type = "diğer"; }
        std::printf("  süreç içi: %s\n", what.c_str());
        check(type == "busy" && what.find("kullanımda") != std::string::npos && what.find(std::to_string(port)) != std::string::npos,
              "dolu port: anlaşılır hata (TcpPortBusyError, port numarası ve 'kullanımda' içerir)");
    }
    {
        LaunchSpec sp = baseSpec(3, "noop", mkdir("port"));
        sp.port = port;
        sp.graceSec = 3;
        sp.connectTimeoutSec = 20;
        const LaunchResult r = launchLocal(sp);
        std::printf("  3 süreç, port dolu: kodlar");
        for (int c : r.exitCodes) std::printf(" %d", c);
        std::printf(" (%.2f s, kök neden kodu %d)\n", r.totalSec, r.rootCode);
        check(!r.ok && r.exitCodes[0] == kExitPortBusy && r.rootCode == kExitPortBusy && r.totalSec < 8.0,
              "dolu port: rank 0 kod 3 ile hızlı çıktı, başlatıcı kök nedeni bildirdi, artık süreç yok");
        check(countProcs("oscar-tag-" + std::to_string(getpid()) + "-noop") == 0, "dolu port: artık süreç yok");
    }
    net::closeSocket(l);
}

void testFin(bool withTcp) {
    std::printf("\n== F: rank bitiş bildirimi / thread oluşturma hatası\n");
    {   // ThreadWorld: sonsuz bekleme yok
        ThreadWorld w(3);   // zaman aşımı 0!
        std::string m;
        const double t0 = now();
        try {
            w.run([&](Comm& c) {
                if (c.rank() == 0) c.recv(1, 5);   // rank 1 hemen biter
                if (c.rank() == 2) c.recv(0, 7);   // rank 0 hata ile çıkınca CommAborted
            });
        } catch (const std::exception& e) { m = e.what(); }
        const double dt = now() - t0;
        std::printf("  ThreadWorld (zaman aşımı 0): '%s' (%.3f s)\n", m.c_str(), dt);
        check(m.find("işini bitirdi") != std::string::npos && dt < 3.0, "ThreadWorld: normal biten rank'ı bekleyen recv sonsuza dek beklemez");
        bool again = false;
        w.run([&](Comm& c) { if (c.allreduceSum(1.0) == 3.0 && c.rank() == 0) again = true; });
        check(again, "ThreadWorld yeniden kullanılabilir");
        // gönderilmiş ileti bitişten SONRA alınabilir (kuyrukta durur)
        ThreadWorld w2(2);
        int got = 0;
        w2.run([&](Comm& c) {
            if (c.rank() == 0) { int v = 42; c.send(1, 1, &v, sizeof(v)); }
            else { std::this_thread::sleep_for(std::chrono::milliseconds(100)); c.recvInto(0, 1, &got, sizeof(got)); }
        });
        check(got == 42, "ThreadWorld: bitmiş rank'ın bıraktığı ileti yine de alınır");
    }
    if (withTcp) {   // TCP
        const std::string dir = mkdir("finished");
        const LaunchResult r = launchLocal(baseSpec(3, "finished", dir));
        std::printf("  TCP: kodlar");
        for (int c : r.exitCodes) std::printf(" %d", c);
        std::printf(" (%.2f s)\n", r.totalSec);
        check(!r.ok && r.exitCodes[0] == kExitError && r.totalSec < 5.0, "TCP: bitmiş rank'ı bekleyen recv hata verir (kod 1) ve herkes çıkar, sonsuz bekleme yok");
    }
    {   // thread oluşturma ortasında std::system_error
        int okc = 0;
        for (int rep = 0; rep < 12; ++rep) {
            const int bad = rep % 4;
            ThreadWorld w(4, 0.0);   // zaman aşımı yok: temiz durdurma çalışmazsa kilitlenir
            ThreadWorld::testFailThreadCreationAt(bad);
            std::string m;
            const double t0 = now();
            try { w.run([&](Comm& c) { c.barrier(); }); } catch (const std::exception& e) { m = e.what(); }
            ThreadWorld::testFailThreadCreationAt(-1);
            const bool good = m.find("oluşturulamadı") != std::string::npos && now() - t0 < 3.0;
            bool reuse = false;
            w.run([&](Comm& c) { if (c.allreduceSum(1.0) == 4.0 && c.rank() == 0) reuse = true; });
            okc += good && reuse;
        }
        check(okc == 12, "thread oluşturma hatası: terminate yok, temiz Error, dünya yeniden kullanılabilir (12 tekrar)");
        std::printf("  thread oluşturma hatası (rank 0..3 konumlarında, 12 tekrar): %d/12 temiz\n", okc);
    }
}

void testBench() {
    std::printf("\n== B: ölçüm (aynı makinede, loopback)\n");
    std::vector<std::string> ref;
    try { ref = runThreads("bench", 4); } catch (const std::exception& e) { std::printf("  thread ölçümü hatası: %s\n", e.what()); }
    const std::string dir = mkdir("bench");
    const LaunchResult r = launchLocal(baseSpec(4, "bench", dir));
    check(r.ok, "bench TCP koşusu");
    std::printf("-- TCP (4 süreç, 127.0.0.1) --\n%s", readFile(dir + "/bench_0.bin").c_str());
    if (!ref.empty()) std::printf("-- bellek içi (4 thread) karşılaştırma --\n%s", ref[0].c_str());
    jsonRow("{\"test\":\"bench\",\"tcp\":\"" + [&] { std::string s = readFile(dir + "/bench_0.bin"), o; for (char ch : s) o += ch == '\n' ? std::string("\\n") : std::string(1, ch); return o; }() + "\"}");
}


// ============================================================================================ S: saldırı / bozuk paket (İP-8c2)
long rssMB() {
    long pages = 0, rss = 0;
    std::FILE* f = std::fopen("/proc/self/statm", "r");
    if (f) { if (std::fscanf(f, "%ld %ld", &pages, &rss) != 2) rss = 0; std::fclose(f); }
    return rss * 4096L / (1024L * 1024L);
}

void le32(std::string& s, std::uint32_t v) { for (int i = 0; i < 4; ++i) s.push_back(char((v >> (8 * i)) & 0xff)); }
void le16(std::string& s, unsigned v) { s.push_back(char(v & 0xff)); s.push_back(char((v >> 8) & 0xff)); }
std::string frameHdr(unsigned char type, int src, int tag, std::uint64_t len) {
    std::string h(20, '\0');
    h[0] = char(type);
    for (int i = 0; i < 4; ++i) { h[4 + size_t(i)] = char((std::uint32_t(src) >> (8 * i)) & 0xff); h[8 + size_t(i)] = char((std::uint32_t(tag) >> (8 * i)) & 0xff); }
    for (int i = 0; i < 8; ++i) h[12 + size_t(i)] = char((len >> (8 * i)) & 0xff);
    return h;
}

// rank 'rank' gibi davranan ham istemci: master'a bağlan, (doğru ya da yanlış belirteçle) el sıkış, tabloyu oku.
// Dönüş: 0 tamam, 1 ret, 2 G/Ç hatası
int rawJoin(int port, const std::string& token, int rank, int size, net::Socket& out, int claimRank = -1, int claimSize = -1) {
    net::Socket s = net::kInvalid;
    for (double t0 = now(); s == net::kInvalid && now() - t0 < 5.0;) {   // rank 0 henüz dinlemiyor olabilir
        s = net::connectTo("127.0.0.1", port, 2.0);
        if (s == net::kInvalid) std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
    if (s == net::kInvalid) return 2;
    char ch[20];
    if (!net::recvAllDeadline(s, ch, 20, net::steadyNowSec() + 3)) { net::closeSocket(s); return 2; }
    std::string body;
    le32(body, std::uint32_t(claimRank >= 0 ? claimRank : rank));
    le32(body, std::uint32_t(claimSize >= 0 ? claimSize : size));
    le32(body, 0);
    std::string macMsg = "C";
    macMsg.append(ch + 4, 16);
    macMsg += body;
    std::string o = "OSC1" + body;
    le16(o, 0);
    o += hmacSha256(token, macMsg);
    net::sendAll(s, o.data(), o.size());
    char st;
    if (!net::recvAllDeadline(s, &st, 1, net::steadyNowSec() + 3)) { net::closeSocket(s); return 2; }
    if (st != 1) { net::closeSocket(s); return 1; }
    char ms[32];
    net::recvAllDeadline(s, ms, 32, net::steadyNowSec() + 3);
    // tablo (size girdi)
    char nb[4];
    if (!net::recvAllDeadline(s, nb, 4, net::steadyNowSec() + 5)) { net::closeSocket(s); return 2; }
    for (int i = 0; i < size; ++i) {
        char lb[2];
        net::recvAllDeadline(s, lb, 2, net::steadyNowSec() + 3);
        std::string host(size_t(unsigned(static_cast<unsigned char>(lb[0])) | (unsigned(static_cast<unsigned char>(lb[1])) << 8)), '\0');
        if (!host.empty()) net::recvAllDeadline(s, &host[0], host.size(), net::steadyNowSec() + 3);
        char pb[4];
        net::recvAllDeadline(s, pb, 4, net::steadyNowSec() + 3);
    }
    out = s;
    return 0;
}

int freePort() {
    int port = 0;
    net::Socket l = net::listenOn("127.0.0.1", 0, port);
    net::closeSocket(l);
    return port;
}

// rank 0'ı arka planda kurar
struct Rank0 {
    std::unique_ptr<TcpComm> comm;
    std::string err;
    std::thread th;
    void start(const TcpOptions& o) {
        th = std::thread([this, o] {
            try { comm = TcpComm::create(o); } catch (const std::exception& e) { err = e.what(); }
        });
    }
    void wait() { if (th.joinable()) th.join(); }
};

// rank 0 raw rank 1 ile kurulmuş; rogue çerçeve gönder; rank 0 iptal etmeli (recv CommAborted) ve bellek şişmemeli
// dönüş: {iptal oldu mu, RSS artışı MB, süre}
struct RogueRes { bool aborted = false; long dRss = 0; double sec = 0; std::string why; };
RogueRes rogueFrame(const std::string& hdr, const std::string& extra, std::uint64_t maxMsg, double holdSec = 0.0) {
    RogueRes rr;
    const int port = freePort();
    TcpOptions o;
    o.rank = 0; o.size = 2; o.master = "127.0.0.1:" + std::to_string(port); o.token = "gizli-belirtec"; o.connectTimeoutSec = 10;
    o.maxMsgBytes = maxMsg; o.deadAfterSec = 5.0;
    Rank0 r0;
    r0.start(o);
    net::Socket s = net::kInvalid;
    const int rc = rawJoin(port, o.token, 1, 2, s);
    r0.wait();
    if (rc != 0 || !r0.comm) { rr.why = "kurulum başarısız: " + r0.err; return rr; }
    const long before = rssMB();
    const double t0 = now();
    net::sendAll(s, hdr.data(), hdr.size());
    if (!extra.empty()) net::sendAll(s, extra.data(), extra.size());
    if (holdSec > 0) std::this_thread::sleep_for(std::chrono::milliseconds(int(holdSec * 1000)));
    long peak = rssMB();
    if (holdSec > 0) peak = std::max(peak, rssMB());
    bool abortedOk = false;
    std::thread th([&] {
        try { r0.comm->recv(1, 77); } catch (const CommAborted& e) { abortedOk = true; rr.why = e.what(); } catch (const std::exception& e) { rr.why = e.what(); }
    });
    // hold>0 ise rogue bağlantıyı kapat -> EOF ile iptal; değilse çerçeve geçersizliği kendiliğinden iptal ettirmeli
    if (holdSec > 0) { peak = std::max(peak, rssMB()); net::closeSocket(s); s = net::kInvalid; }
    th.join();
    rr.sec = now() - t0;
    rr.aborted = abortedOk;
    rr.dRss = peak - before;
    if (s != net::kInvalid) net::closeSocket(s);
    return rr;
}

void testAttack() {
    std::printf("\n== S: saldırı / bozuk paket sertleştirme (İP-8c2)\n");
    // ---- S1: boşta bağlantı seli: ön-kimlik sınırı + zaman aşımı; meşru rank yine de ~hemen katılır
    {
        const int port = freePort();
        TcpOptions o;
        o.rank = 0; o.size = 2; o.master = "127.0.0.1:" + std::to_string(port); o.token = "gizli-belirtec"; o.connectTimeoutSec = 20;
        o.handshakeTimeoutSec = 1.0; o.maxPreAuth = 4;
        Rank0 r0;
        r0.start(o);
        std::this_thread::sleep_for(std::chrono::milliseconds(150));
        const double t0 = now();
        std::vector<net::Socket> idle;
        for (int i = 0; i < 40; ++i) {
            net::Socket s = net::connectTo("127.0.0.1", port, 1.0);
            if (s != net::kInvalid) idle.push_back(s);
        }
        // meşru rank 1 sel sürerken katılır
        TcpOptions o1 = o;
        o1.rank = 1;
        std::string e1;
        std::unique_ptr<TcpComm> c1;
        std::thread t1([&] { try { c1 = TcpComm::create(o1); } catch (const std::exception& e) { e1 = e.what(); } });
        t1.join();
        r0.wait();
        const double tJoin = now() - t0;
        // sınır: aynı anda en çok 4 bağlantı meydan okuma (20 bayt) aldı; kalan >= 30 bağlantı hemen kapatıldı
        int challenged = 0, closedNow = 0;
        for (net::Socket s : idle) {
            char b[20];
            const double t = now();
            if (net::recvAllDeadline(s, b, 20, net::steadyNowSec() + 0.05)) ++challenged;
            else if (now() - t < 0.04) ++closedNow;
        }
        std::printf("  boşta sel: 40 bağlantı, meşru rank %.2f s'de katıldı; meydan okuma alan %d, hemen kapatılan %d\n", tJoin, challenged, closedNow);
        check(r0.comm && c1 && e1.empty() && tJoin < 5.0, "boşta bağlantı seli meşru kurulumu geciktirmez/bozmaz (<5 s)");
        check(challenged <= 4 + 4 && closedNow >= 28, "ön-kimlik bağlantı sınırı: fazla bağlantılar hemen kapatıldı");
        for (net::Socket s : idle) net::closeSocket(s);
        if (r0.comm && c1) {
            std::thread f1([&] { try { c1->finalize(); } catch (...) {} });
            try { r0.comm->finalize(); } catch (...) {}
            f1.join();
        }
    }
    // ---- S2: yavaş-damla (slowloris) + çöp paketler; sunucu hepsini toplam süre sınırıyla keser
    {
        const int port = freePort();
        TcpOptions o;
        o.rank = 0; o.size = 2; o.master = "127.0.0.1:" + std::to_string(port); o.token = "gizli-belirtec"; o.connectTimeoutSec = 12;
        o.handshakeTimeoutSec = 1.0; o.maxPreAuth = 8;
        Rank0 r0;
        r0.start(o);
        std::this_thread::sleep_for(std::chrono::milliseconds(150));
        double dripSec = -1;
        std::thread drip([&] {   // 1 bayt / 0.25 s damlat: eski (çağrı başına zaman aşımı) davranışta çok uzun yaşardı
            net::Socket s = net::connectTo("127.0.0.1", port, 1.0);
            if (s == net::kInvalid) return;
            const double t = now();
            char b[20];
            net::recvAllDeadline(s, b, 20, net::steadyNowSec() + 2);
            const char junk[1] = {'O'};
            for (int i = 0; i < 40; ++i) {
                if (!net::sendAll(s, junk, 1)) break;
                char c;
                if (net::recvAllDeadline(s, &c, 1, net::steadyNowSec() + 0.25) || now() - t > 6) break;   // sunucu kapattıysa EOF (çabuk false)
                if (now() - t > 0.3 && !net::sendAll(s, junk, 0)) break;
            }
            // kapanma: EOF görene dek bekle
            char c;
            const double w = now();
            while (now() - w < 5 && !(net::recvAllDeadline(s, &c, 1, net::steadyNowSec() + 0.1) == false && now() - w < 0.09)) {
                if (!net::sendAll(s, junk, 1)) break;
                std::this_thread::sleep_for(std::chrono::milliseconds(150));
            }
            dripSec = now() - t;
            net::closeSocket(s);
        });
        // çöp paketler (sırayla): yanlış sihir, advLen>255, kesik, rastgele, geçerli yapı + yanlış MAC, aşırı büyük advLen alanı
        auto garbage = [&](const std::string& payload, bool readChallenge) {
            net::Socket s = net::connectTo("127.0.0.1", port, 1.0);
            if (s == net::kInvalid) return;
            char b[20];
            if (readChallenge) net::recvAllDeadline(s, b, 20, net::steadyNowSec() + 1);
            net::sendAll(s, payload.data(), payload.size());
            char c;
            net::recvAllDeadline(s, &c, 1, net::steadyNowSec() + 0.3);   // sunucu kapatmalı / ret yanıtı
            net::closeSocket(s);
        };
        garbage("GET / HTTP/1.0\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n\r\n", true);
        { std::string p = "OSC1"; le32(p, 1); le32(p, 2); le32(p, 0); le16(p, 65535); p += std::string(80, 'A'); garbage(p, true); }   // advLen 65535
        { std::string p = "OSC1"; le32(p, 1); le32(p, 2); le32(p, 0); le16(p, 255); p += std::string(10, 'A'); garbage(p, true); }       // kesik adv
        { std::string p = "OSC1"; le32(p, 1); le32(p, 2); le32(p, 0); le16(p, 0); p += std::string(32, 'M'); garbage(p, true); }          // yanlış MAC
        { std::string p = "OSC1"; le32(p, 0xffffffffu); le32(p, 0xffffffffu); le32(p, 0xffffffffu); le16(p, 0); p += std::string(32, 'M'); garbage(p, true); }
        { std::string p(4096, '\xff'); garbage(p, true); }
        garbage(std::string(), false);                            // hiç meydan okuma okumadan kapat
        garbage(std::string(1, 'O'), false);                      // 1 bayt
        // geçerli belirteç ama geçersiz rank/size iddiaları: reddedilmeli (rank 0 iddiası, size uyuşmazlığı, aralık dışı)
        for (auto cl : std::vector<std::pair<int, int>>{{0, 2}, {1, 3}, {7, 2}}) {
            net::Socket s = net::kInvalid;
            const int rc = rawJoin(port, o.token, 1, 2, s, cl.first, cl.second);
            check(rc == 1, "geçerli belirteç + geçersiz rank/size iddiası (" + std::to_string(cl.first) + "/" + std::to_string(cl.second) + ") reddedilir");
            if (rc == 0) net::closeSocket(s);
        }
        drip.join();
        // sonunda meşru rank katılabilmeli
        TcpOptions o1 = o;
        o1.rank = 1;
        std::unique_ptr<TcpComm> c1;
        std::string e1;
        try { c1 = TcpComm::create(o1); } catch (const std::exception& e) { e1 = e.what(); }
        r0.wait();
        std::printf("  yavaş-damla bağlantı %.2f s sonra kesildi (sınır 1.0 s); çöp paketlerden sonra meşru kurulum: %s\n", dripSec, (r0.comm && c1) ? "tamam" : (e1 + r0.err).c_str());
        check(dripSec > 0 && dripSec < 3.0, "yavaş-damla (slowloris) bağlantı toplam süre sınırıyla kesilir");
        check(r0.comm && c1, "çöp/bozuk kimlik paketlerinden sonra meşru kurulum tamamlanır");
        if (r0.comm && c1) {
            std::thread f1([&] { try { c1->finalize(); } catch (...) {} });
            try { r0.comm->finalize(); } catch (...) {}
            f1.join();
        }
    }
    // ---- S3: kimlik doğrulanmış ama bozuk/kötü niyetli çerçeveler (16 GiB uzunluk, geçersiz tür, ...)
    {
        const long rss0 = rssMB();
        RogueRes a = rogueFrame(frameHdr(1, 1, 77, 16ull << 30), "", 2ull << 30);                 // 16 GiB > sınır: ayırma yok, iptal
        std::printf("  16 GiB uzunluk iddiası: iptal=%s, RSS artışı %ld MB, %.2f s [%s]\n", a.aborted ? "evet" : "HAYIR", a.dRss, a.sec, a.why.c_str());
        check(a.aborted && a.dRss < 64 && a.sec < 3.0, "16 GiB uzunluklu çerçeve: bellek ayrılmadan reddedilir, rank iptal olur");
        RogueRes b = rogueFrame(frameHdr(1, 1, 77, 1ull << 30), std::string(1024, 'x'), 2ull << 30, 0.8);   // sınır altı 1 GiB iddia + 1 KiB veri, sonra kopar
        std::printf("  1 GiB iddia, 1 KiB gerçek veri: iptal=%s, RSS artışı %ld MB, %.2f s\n", b.aborted ? "evet" : "HAYIR", b.dRss, b.sec);
        check(b.aborted && b.dRss < 64, "sınır altı uzunluk iddiası: bellek gerçekten gelen bayt kadar büyür (önceden ayırma yok)");
        RogueRes c = rogueFrame(frameHdr(1, 1, 77, 2u << 20), "", 1ull << 20);                    // 2 MiB > özel sınır 1 MiB
        check(c.aborted && c.sec < 3.0, "maxMsgBytes (özel, 1 MiB) aşan çerçeve reddedilir");
        RogueRes d = rogueFrame(frameHdr(9, 1, 77, 0), "", 1ull << 30);                            // geçersiz tür
        check(d.aborted && d.sec < 3.0, "geçersiz çerçeve türü reddedilir");
        RogueRes e = rogueFrame(frameHdr(1, 5, 77, 4), "abcd", 1ull << 30);                        // sahte kaynak rank
        check(e.aborted && e.sec < 3.0, "sahte kaynak rank'lı çerçeve reddedilir");
        RogueRes f = rogueFrame(frameHdr(4, 1, 1, 1ull << 20), "", 1ull << 30);                    // ABORT yükü 1 MiB > 64 KiB
        check(f.aborted && f.sec < 3.0 && f.dRss < 64, "aşırı büyük ABORT yükü reddedilir");
        RogueRes g = rogueFrame(frameHdr(2, 1, 0, 1000), "", 1ull << 30);                          // HEARTBEAT yüklü
        check(g.aborted && g.sec < 3.0, "yüklü HEARTBEAT reddedilir");
        RogueRes h = rogueFrame(frameHdr(1, 1, 77, 100), std::string(30, 'z'), 1ull << 30, 0.3);   // yarım çerçeve sonra kopma
        check(h.aborted, "yarım çerçeve + kopma: temiz iptal");
        std::printf("  RSS: %ld -> %ld MB (tüm saldırılar sonrası)\n", rss0, rssMB());
        check(rssMB() - rss0 < 200, "saldırı serisi sonunda bellek şişmesi yok");
    }
    // ---- S4: meşru gönderen için üst sınır: aşan ileti açık hata verir, bağlantı bozulmaz
    {
        const int port = freePort();
        TcpOptions o;
        o.rank = 0; o.size = 2; o.master = "127.0.0.1:" + std::to_string(port); o.token = "gizli-belirtec"; o.connectTimeoutSec = 10;
        o.maxMsgBytes = 1u << 20;
        Rank0 r0;
        r0.start(o);
        TcpOptions o1 = o;
        o1.rank = 1;
        std::unique_ptr<TcpComm> c1 = TcpComm::create(o1);
        r0.wait();
        bool thrown = false;
        try { std::vector<char> big((1u << 20) + 1); r0.comm->send(1, 1, big.data(), big.size()); } catch (const Error&) { thrown = true; }
        std::vector<char> ok(1u << 20, 'k');
        r0.comm->send(1, 2, ok.data(), ok.size());
        const std::vector<char> got = c1->recv(0, 2);
        check(thrown && got == ok && !r0.comm->aborted(), "send üst sınırı aşınca Error; sınırdaki ileti sorunsuz");
        std::thread f1([&] { try { c1->finalize(); } catch (...) {} });
        try { r0.comm->finalize(); } catch (...) {}
        f1.join();
    }
}


// ============================================================================================ H: küme başlatma (env -> TcpOptions)
void testHpc() {
    std::printf("\n== H: HPC başlatma yolu (Slurm/PBS ortamı, düğüm listesi, sır dosyası)\n");
    auto eq = [](std::vector<std::string> a, std::vector<std::string> b) { return a == b; };
    check(eq(expandSlurmNodeList("n[001-003,007],gpu5"), {"n001", "n002", "n003", "n007", "gpu5"}), "düğüm listesi: n[001-003,007],gpu5 (sıfır dolgusu korunur)");
    check(eq(expandSlurmNodeList("a1"), {"a1"}), "düğüm listesi: tek düğüm");
    check(eq(expandSlurmNodeList("r[1-2]c[01-02]"), {"r1c01", "r1c02", "r2c01", "r2c02"}), "düğüm listesi: çoklu köşeli parantez (kartezyen)");
    check(eq(expandSlurmNodeList("x[9-11]"), {"x9", "x10", "x11"}), "düğüm listesi: dolgusuz aralık 9-11");
    check(expandSlurmNodeList("n[3-1]").empty() && expandSlurmNodeList("n[1-").empty() && expandSlurmNodeList("n[a-b]").empty(), "düğüm listesi: bozuk girdiler boş döner");
    check(expandSlurmNodeList("n[1-999999999]").empty(), "düğüm listesi: aşırı büyük aralık reddedilir (bellek patlaması yok)");
    // sır dosyası
    const std::string sf = mkdir("hpc") + "/sir";
    std::string err, warn, sec;
    check(writeSecretFile(sf, err) && readSecretFile(sf, sec, warn, err) && sec.size() == 64 && warn.empty(), "sır dosyası üret/oku (64 karakter, izin 0600 uyarısız)");
    check(!writeSecretFile(sf, err), "var olan sır dosyası ezilmez");
    { std::ofstream f(mkdir("hpc") + "/kisa"); f << "abc\n"; }
    check(!readSecretFile(mkdir("hpc") + "/kisa", sec, warn, err), "kısa sır reddedilir");
    chmod(sf.c_str(), 0644);
    readSecretFile(sf, sec, warn, err);
    check(!warn.empty(), "gevşek izinli sır dosyası uyarı üretir");
    chmod(sf.c_str(), 0600);
    check(deriveClusterToken("s", "1") != deriveClusterToken("s", "2") && deriveClusterToken("s", "1") == deriveClusterToken("s", "1") && deriveClusterToken("s", "") == "s",
          "HMAC anahtarı iş kimliğine bağlı (aynı sır, farklı iş -> farklı anahtar)");
    // Slurm ortamı (çok düğüm)
    std::map<std::string, std::string> env = {{"SLURM_PROCID", "5"}, {"SLURM_NTASKS", "8"}, {"SLURM_JOB_NODELIST", "n[01-02]"}, {"SLURM_JOB_ID", "1234"}, {"SLURMD_NODENAME", "n02"}};
    auto envFn = [&](const char* k) -> const char* { auto it = env.find(k); return it == env.end() ? nullptr : it->second.c_str(); };
    TcpCli cli;
    cli.cluster = true;
    cli.secretFile = sf;
    ClusterInfo info;
    check(configureCluster(cli, err, &info, envFn), "Slurm çok düğüm: yapılandırıldı (" + err + ")");
    check(cli.opt.rank == 5 && cli.opt.size == 8 && cli.opt.master == "n01:" + std::to_string(20000 + 1234) && cli.opt.bind == "0.0.0.0" && cli.opt.advertise == "n02" &&
              info.multiNode && info.scheduler == "slurm" && cli.opt.token.size() == 64,
          "Slurm çok düğüm: rank 5/8, master n01:21234, bind 0.0.0.0, advertise n02, belirteç türetildi");
    // STEP nodelist önceliği, tek düğüm -> loopback
    env["SLURM_STEP_NODELIST"] = "n02";
    TcpCli c2; c2.cluster = true; c2.secretFile = sf; c2.port = 31000;
    check(configureCluster(c2, err, &info, envFn) && c2.opt.master == "127.0.0.1:31000" && c2.opt.bind == "127.0.0.1" && !info.multiNode, "Slurm tek düğüm: master 127.0.0.1, loopback bind; --port korunur");
    // eksik/bozuk
    env.erase("SLURM_NTASKS");
    TcpCli c3; c3.cluster = true; c3.secretFile = sf;
    check(!configureCluster(c3, err, nullptr, envFn) && err.find("SLURM_NTASKS") != std::string::npos, "SLURM_NTASKS yoksa anlaşılır hata");
    env["SLURM_NTASKS"] = "4";
    env["SLURM_PROCID"] = "1";
    TcpCli c4; c4.cluster = true;   // sır dosyası yok
    check(!configureCluster(c4, err, nullptr, envFn) && err.find("sır dosyası") != std::string::npos, "sır dosyası yoksa hata");
    env["SLURM_PROCID"] = "9";
    TcpCli c5; c5.cluster = true; c5.secretFile = sf;
    check(!configureCluster(c5, err, nullptr, envFn) && err.find("geçersiz rank/size") != std::string::npos, "rank >= size reddedilir");
    // PBS
    const std::string nfile = mkdir("hpc") + "/nodefile";
    { std::ofstream f(nfile); f << "h1\nh1\nh2\nh2\n"; }
    std::map<std::string, std::string> penv = {{"PBS_NODEFILE", nfile}, {"PBS_VNODENUM", "3"}, {"PBS_JOBID", "99.srv"}};
    auto penvFn = [&](const char* k) -> const char* { auto it = penv.find(k); return it == penv.end() ? nullptr : it->second.c_str(); };
    TcpCli c6; c6.cluster = true; c6.secretFile = sf;
    check(configureCluster(c6, err, &info, penvFn) && c6.opt.rank == 3 && c6.opt.size == 4 && info.hosts.size() == 2 && c6.opt.master.rfind("h1:", 0) == 0 && info.scheduler == "pbs",
          "PBS: PBS_NODEFILE 4 satır -> size 4, master h1, rank PBS_VNODENUM=3");
}

}  // namespace

int main(int argc, char** argv) {
    TcpCli cli;
    std::string err;
    if (!parseTcpCli(argc, argv, cli, err)) {
        std::fprintf(stderr, "%s\n%s", err.c_str(), tcpUsage().c_str());
        return 2;
    }
    if (cli.worker) return workerMain(cli);
    if (cli.launch) return launchSelf(cli, argv[0]);
    std::string only = "equiv,exc,kill,auth,attack,hpc,port,fin,bench", jsonOut;
    std::vector<int> Ps = {2, 3, 4, 8};
    for (size_t i = 0; i < cli.rest.size(); ++i) {
        const std::string& a = cli.rest[i];
        if (a == "--only" && i + 1 < cli.rest.size()) only = cli.rest[++i];
        else if (a == "--catal" && i + 1 < cli.rest.size()) gCatal = cli.rest[++i];
        else if (a == "--work" && i + 1 < cli.rest.size()) gWork = cli.rest[++i];
        else if (a == "--json" && i + 1 < cli.rest.size()) jsonOut = cli.rest[++i];
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (gWork.empty()) gWork = "/tmp/par_tcp_work_" + std::to_string(getpid());
    fs::create_directories(gWork);
    auto has = [&](const char* k) { return ("," + only + ",").find(std::string(",") + k + ",") != std::string::npos; };
    try {
        if (has("equiv")) testEquiv(Ps);
        if (has("exc")) testExc();
        if (has("kill")) testKill();
        if (has("auth")) testAuth();
        if (has("attack")) testAttack();
        if (has("hpc")) testHpc();
        if (has("port")) testPort();
        if (has("fin") || has("thread")) testFin(has("fin"));
        if (has("bench")) testBench();
    } catch (const std::exception& e) {
        std::printf("İSTİSNA: %s\n", e.what());
        ++gFail;
    }
    std::error_code ec;
    fs::remove_all(gWork, ec);
    std::printf("\nSONUÇ: %d geçti, %d başarısız\n", gPass, gFail);
    if (!jsonOut.empty()) {
        std::ofstream f(jsonOut);
        f << "{\"pass\":" << gPass << ",\"fail\":" << gFail << ",\"rows\":[" << gJson.str() << "\n]}\n";
    }
    return gFail == 0 ? 0 : 1;
}
