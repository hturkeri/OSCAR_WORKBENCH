// OSCAR Private — İP-8p test sürücüsü (ayrı main; src/main.cpp ile BAĞLANMAZ).
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_test_main.cpp src/partition.cpp src/decomp.cpp
//          src/comm_thread.cpp src/mesh.cpp src/polymesh_io.cpp src/json.cpp -o par_test
// Kullanım: par_test [--catal <polyMesh dizini>] [--only comm,box,catal] [--parts 2,3,4,8] [--json <çıktı.json>]
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <random>
#include <sstream>
#include <thread>

#include "../src/comm.hpp"
#include "../src/decomp.hpp"
#include "../src/partition.hpp"

using namespace oscar;

namespace {

int gFail = 0, gPass = 0;
std::ostringstream gJson;   // sonuç satırları (JSON nesneleri)
bool gFirstJson = true;

void check(bool ok, const std::string& what) {
    if (ok) ++gPass;
    else { ++gFail; std::printf("  [HATA] %s\n", what.c_str()); }
}

void jsonRow(const std::string& obj) {
    gJson << (gFirstJson ? "\n  " : ",\n  ") << obj;
    gFirstJson = false;
}

double now() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::vector<int> parseList(const std::string& s) {
    std::vector<int> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoi(t));
    return v;
}

// ------------------------------------------------------------------------------- ağ testleri
void meshSuite(const std::string& name, Mesh& g, const std::vector<int>& partsList, bool doHalo, bool strict) {
    g.computeGeometry();
    g.check();
    const CellGraph graph = buildCellGraph(g);
    const std::vector<double> w(static_cast<size_t>(g.nCells), 1.0);
    std::printf("\n== %s: %lld hücre, %lld iç yüz, %lld yüz, %zu yama\n", name.c_str(), (long long)g.nCells,
                (long long)g.nInternalFaces(), (long long)g.nFaces(), g.patches.size());
    std::printf("%-6s %-12s %5s %10s %10s %8s %9s %8s %8s %10s %10s\n", "ağ", "yöntem", "parça", "dengesiz",
                "arayüz%", "bağlı", "komşu_maks", "süre_s", "ayrşt_s", "hacim_bağ", "hamCfHata");
    for (int pass = 0; pass < 3; ++pass) {
        const char* label_ = pass == 0 ? "rcb-ham" : (pass == 1 ? "rcb" : "graph");
        for (int np : partsList) {
            if (label(np) > g.nCells) continue;
            PartOptions opt;
            PartMethod meth = pass == 2 ? PartMethod::GraphGrow : PartMethod::RCB;
            if (pass == 0) { opt.refine = false; opt.repairConnectivity = false; }
            double t0 = now();
            std::vector<int> part = partition(g, np, meth, opt);
            double tPart = now() - t0;
            PartStats st = partitionStats(graph, w, part, np);
            int maxNb = 0;
            for (int k : st.nNeighbours) maxNb = std::max(maxNb, k);
            // determinizm: ikinci çağrı aynı sonucu vermeli
            if (np == partsList.back()) check(partition(g, np, meth, opt) == part, name + " " + label_ + " deterministik");
            double t1 = now();
            std::vector<SubMesh> subs = decompose(g, part, np);
            for (auto& s : subs) s.mesh.computeGeometry();
            double tDec = now() - t1;
            // ham (eşitleme öncesi) arayüz eşleşmesi -> yalnız ölçülür
            DecompCheck raw = checkDecomposition(g, subs);
            if (pass == 0) {
                syncProcFaceGeometry(subs);
            } else {
                ThreadWorld sw(np, 60.0);
                sw.run([&](Comm& c) { syncProcFaceGeometry(subs[static_cast<size_t>(c.rank())], c); });
            }
            DecompCheck dc = checkDecomposition(g, subs);
            check(dc.maxProcCfErr == 0.0 && dc.maxProcSfErr == 0.0, name + " eşitleme sonrası arayüz Cf/Sf bit düzeyinde eşit");
            for (auto& e : dc.errors) std::printf("  [ayrıştırma] %s\n", e.c_str());
            check(dc.ok, name + " " + label_ + " np=" + std::to_string(np) + " ayrıştırma denetimi");
            check(dc.nInterfaceFaces == st.nCutFaces, name + " arayüz yüz sayısı = kesik yüz sayısı");
            double maxPatchErr = 0;
            for (double e : dc.patchAreaRelErr) maxPatchErr = std::max(maxPatchErr, e);
            if (pass > 0) check(st.allConnected || st.graphComponents > 1, name + " " + label_ + " np=" + std::to_string(np) + " parçalar bağlı");
            if (strict && pass > 0) {
                check(st.imbalance <= 0.03, name + " " + label_ + " np=" + std::to_string(np) + " dengesizlik <= %3");
                if (np == 4) check(st.cutRatio <= 0.06, name + " " + label_ + " np=4 arayüz oranı <= %6");
            }
            int nDisc = 0;
            for (int k : st.nComponents) nDisc += (k != 1);
            std::printf("%-6s %-12s %5d %9.3f%% %9.3f%% %8s %9d %8.3f %8.3f %10.2e %10.2e\n", name.c_str(), label_, np,
                        100 * st.imbalance, 100 * st.cutRatio, st.allConnected ? "evet" : ("hayır(" + std::to_string(nDisc) + ")").c_str(),
                        maxNb, tPart, tDec, dc.volumeRelErr, raw.maxProcCfErr);
            std::ostringstream js;
            js << "{\"mesh\":\"" << name << "\",\"method\":\"" << label_ << "\",\"parts\":" << np
               << ",\"imbalance\":" << st.imbalance << ",\"cutFaces\":" << st.nCutFaces
               << ",\"internalFaces\":" << st.nInternalFaces << ",\"cutRatio\":" << st.cutRatio
               << ",\"connected\":" << (st.allConnected ? "true" : "false") << ",\"disconnectedParts\":" << nDisc
               << ",\"maxNeighbours\":" << maxNb << ",\"partition_s\":" << tPart << ",\"decompose_s\":" << tDec
               << ",\"volumeRelErr\":" << dc.volumeRelErr << ",\"maxCellVolRelErr\":" << dc.maxCellVolRelErr
               << ",\"maxPatchAreaRelErr\":" << maxPatchErr << ",\"maxProcSfErr\":" << dc.maxProcSfErr
               << ",\"maxProcCfErr\":" << dc.maxProcCfErr << ",\"rawProcCfErr\":" << raw.maxProcCfErr
               << ",\"rawProcSfErr\":" << raw.maxProcSfErr << ",\"decompOk\":" << (dc.ok ? "true" : "false") << "}";
            jsonRow(js.str());
            if (pass == 0) std::printf("       (ham: yama alanı maks bağıl hata %.2e, hücre hacmi maks %.2e)\n", maxPatchErr, dc.maxCellVolRelErr);
            if (pass == 0 && maxPatchErr > 1e-12) check(false, "yama alanı 1e-12");
            if (pass > 0) check(maxPatchErr <= 1e-12 && dc.volumeRelErr <= 1e-12, name + " geometri toplamları 1e-12");

            // halo + dağıtık toplam (thread arka ucu)
            if (doHalo && pass > 0) {
                ThreadWorld world(np, 60.0);
                std::atomic<long long> bad{0};
                std::vector<double> volSums(static_cast<size_t>(np), 0.0);
                double vg = 0;
                for (double v : g.V) vg += v;
                world.run([&](Comm& c) {
                    const SubMesh& s = subs[static_cast<size_t>(c.rank())];
                    Halo halo(s);
                    std::vector<long long> ids(s.cellMap.begin(), s.cellMap.end());
                    std::vector<Vec3> vv(ids.size());
                    for (size_t i = 0; i < ids.size(); ++i) vv[i] = Vec3(double(ids[i]), 2.0 * double(ids[i]) + 0.5, -double(ids[i]));
                    std::vector<std::vector<long long>> nIds;
                    std::vector<std::vector<Vec3>> nVv;
                    halo.exchange(c, ids, nIds);
                    halo.exchange(c, vv, nVv, 7002);
                    for (size_t i = 0; i < s.procPatches.size(); ++i) {
                        const ProcPatch& pp = s.procPatches[i];
                        for (size_t k = 0; k < pp.globalFaces.size(); ++k) {
                            const label gf = pp.globalFaces[k];
                            const label mine = s.cellMap[static_cast<size_t>(pp.faceCells[k])];
                            const label other = g.owner[static_cast<size_t>(gf)] == mine ? g.neighbour[static_cast<size_t>(gf)]
                                                                                        : g.owner[static_cast<size_t>(gf)];
                            const double o = double(other);
                            if (nIds[i][k] != other) ++bad;
                            if (!(nVv[i][k].x == o && nVv[i][k].y == 2.0 * o + 0.5 && nVv[i][k].z == -o)) ++bad;
                        }
                    }
                    double lv = 0;
                    for (double v : s.mesh.V) lv += v;
                    double tot = c.allreduceSum(lv);
                    volSums[static_cast<size_t>(c.rank())] = tot;
                    long long nc = c.allreduceSum((long long)s.mesh.nCells);
                    if (nc != (long long)g.nCells) ++bad;
                });
                check(bad.load() == 0, name + " " + label_ + " np=" + std::to_string(np) + " halo değişimi (global hücre no + Vec3)");
                bool same = true;
                for (double v : volSums) same = same && std::memcmp(&v, &volSums[0], sizeof(double)) == 0;
                check(same, name + " allreduce tüm rank'larda aynı bit");
                check(std::fabs(volSums[0] - vg) <= 1e-12 * vg, name + " dağıtık hacim toplamı");
                check(world.unconsumedMessages() == 0, name + " alınmamış ileti yok");
            }
        }
    }
}

// --------------------------------------------------------------------------- iletişim testleri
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

void commSuite() {
    std::printf("\n== iletişim (ThreadWorld) testleri\n");
    // 1) rastgele trafik: FIFO + içerik
    {
        int ok = 0;
        for (int rep = 0; rep < 20; ++rep) {
            const int P = 2 + rep % 7;
            auto traffic = makeTraffic(1234u + unsigned(rep), P, 3000);
            ThreadWorld world(P, 30.0);
            std::atomic<int> bad{0};
            world.run([&](Comm& c) {
                std::mt19937 rng(99u + unsigned(c.rank()) + unsigned(rep));
                for (auto& m : traffic)
                    if (m.src == c.rank()) {
                        c.send(m.dst, m.tag, m.data.data(), m.data.size());
                        if (rng() % 64u == 0) std::this_thread::yield();
                    }
                // beklenen iletiler: (src,tag) başına FIFO; alım sırası rastgele karıştırılır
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
                    if (got != m->data) ++bad;
                }
                c.barrier();
            });
            if (bad.load() == 0 && world.unconsumedMessages() == 0) ++ok;
        }
        check(ok == 20, "rastgele ileti trafiği (20 tekrar, 2..8 rank, 3000 ileti): " + std::to_string(ok) + "/20");
        std::printf("  rastgele trafik: %d/20 tekrar doğru\n", ok);
        jsonRow("{\"test\":\"random_traffic\",\"ok\":" + std::to_string(ok) + ",\"of\":20}");
    }
    // 2) deterministik allreduce: 20 tekrar, aynı bitler; seri rank sıralı toplamla aynı
    {
        const int P = 8;
        const int N = 1000;
        std::vector<std::vector<double>> vals(P, std::vector<double>(N));
        std::mt19937_64 rng(7);
        std::uniform_real_distribution<double> u(-1, 1);
        for (int r = 0; r < P; ++r)
            for (int i = 0; i < N; ++i) vals[size_t(r)][size_t(i)] = u(rng) * std::pow(10.0, double(int(rng() % 30u)) - 15.0);
        std::vector<double> serial(N, 0.0);
        for (int i = 0; i < N; ++i) {
            double s = vals[0][size_t(i)];
            for (int r = 1; r < P; ++r) s += vals[size_t(r)][size_t(i)];
            serial[size_t(i)] = s;
        }
        std::vector<std::vector<double>> first;
        int sameAll = 0, sameRanks = 0, sameSerial = 0, scalarSame = 0;
        double scalarRef = 0;
        for (int rep = 0; rep < 20; ++rep) {
            ThreadWorld world(P, 30.0);
            std::vector<std::vector<double>> res(P);
            std::vector<double> sc(P), mx(P);
            world.run([&](Comm& c) {
                std::mt19937 jr(unsigned(rep * 31 + c.rank()));
                std::this_thread::sleep_for(std::chrono::microseconds(jr() % 2000u));   // zamanlamayı boz
                std::vector<double> v = vals[size_t(c.rank())];
                c.allreduceSum(v);
                res[size_t(c.rank())] = v;
                sc[size_t(c.rank())] = c.allreduceSum(vals[size_t(c.rank())][0] * 1e-3 + 0.1 * c.rank());
                mx[size_t(c.rank())] = c.allreduceMax(double(c.rank()) * 1.5);
            });
            bool rk = true;
            for (int r = 1; r < P; ++r)
                rk = rk && std::memcmp(res[size_t(r)].data(), res[0].data(), N * sizeof(double)) == 0 &&
                     std::memcmp(&sc[size_t(r)], &sc[0], sizeof(double)) == 0 && mx[size_t(r)] == 1.5 * (P - 1);
            sameRanks += rk;
            if (rep == 0) { first = res; scalarRef = sc[0]; }
            sameAll += std::memcmp(res[0].data(), first[0].data(), N * sizeof(double)) == 0;
            scalarSame += std::memcmp(&sc[0], &scalarRef, sizeof(double)) == 0;
            sameSerial += std::memcmp(res[0].data(), serial.data(), N * sizeof(double)) == 0;
        }
        check(sameRanks == 20 && sameAll == 20 && sameSerial == 20 && scalarSame == 20, "deterministik allreduce");
        std::printf("  allreduce: rank'lar arası aynı bit %d/20, tekrarlar arası aynı bit %d/20 (skaler %d/20), seri rank-sıralı toplama eşit %d/20\n",
                    sameRanks, sameAll, scalarSame, sameSerial);
        jsonRow("{\"test\":\"allreduce_determinism\",\"sameRanks\":" + std::to_string(sameRanks) + ",\"sameReps\":" +
                std::to_string(sameAll) + ",\"sameSerial\":" + std::to_string(sameSerial) + ",\"of\":20}");
    }
    // 3) istisna yayılımı: rank 2 hata atar; diğerleri recv/barrier'da bekliyor -> herkes çözülmeli
    {
        int ok = 0;
        for (int rep = 0; rep < 10; ++rep) {
            ThreadWorld world(6);   // zaman aşımı YOK: yayılım çalışmazsa test kilitlenir
            std::atomic<int> aborted{0};
            std::string msg;
            double t0 = now();
            try {
                world.run([&](Comm& c) {
                    try {
                        if (c.rank() == 2) {
                            c.send(0, 5, "x", 1);
                            std::this_thread::sleep_for(std::chrono::milliseconds(rep));
                            throw std::runtime_error("rank 2 kasıtlı hata");
                        }
                        if (c.rank() == 0) c.recv(2, 5);
                        if (c.rank() % 2) c.recv(2, 9);   // asla gelmeyecek
                        c.barrier();
                        c.allreduceSum(1.0);
                    } catch (const CommAborted&) {
                        ++aborted;
                        throw;
                    }
                });
            } catch (const CommAborted& e) {
                msg = std::string("CommAborted: ") + e.what();
            } catch (const std::exception& e) {
                msg = e.what();
            }
            double dt = now() - t0;
            if (msg == "rank 2 kasıtlı hata" && aborted.load() == 5 && dt < 5.0) ++ok;
            else std::printf("  istisna rep %d: msg='%s' iptal=%d süre=%.3f\n", rep, msg.c_str(), aborted.load(), dt);
        }
        check(ok == 10, "istisna yayılımı (10 tekrar)");
        std::printf("  istisna yayılımı: %d/10 (kök hata yeniden fırlatıldı, 5 rank CommAborted ile çözüldü)\n", ok);
        // kilitlenme güvenlik ağı: herkes birbirini bekler -> zaman aşımı
        ThreadWorld w2(3, 0.3);
        std::string m2;
        try {
            w2.run([&](Comm& c) { c.recv((c.rank() + 1) % 3, 1); });
        } catch (const std::exception& e) {
            m2 = e.what();
        }
        check(m2.find("zaman aşımı") != std::string::npos, "kilitlenme zaman aşımı ile algılandı");
        std::printf("  kilitlenme algılama: '%s'\n", m2.c_str());
        // dünya yeniden kullanılabilir
        bool reuse = false;
        w2.run([&](Comm& c) { if (c.allreduceSum(1.0) == 3.0 && c.rank() == 0) reuse = true; });
        check(reuse, "ThreadWorld iptal sonrası yeniden kullanılabilir");
        jsonRow("{\"test\":\"exception_propagation\",\"ok\":" + std::to_string(ok) + ",\"of\":10}");
    }
    // 4) broadcast / gather / gatherVec / recvInto boyut denetimi
    {
        ThreadWorld world(5, 30.0);
        std::atomic<int> bad{0};
        world.run([&](Comm& c) {
            double x = c.rank() == 3 ? 3.25 : -1;
            c.broadcast(&x, sizeof(x), 3);
            if (x != 3.25) ++bad;
            std::vector<int> v;
            if (c.rank() == 1) v = {1, 2, 3, 4, 5, 6, 7};
            c.broadcastVec(v, 1);
            if (v.size() != 7 || v[6] != 7) ++bad;
            auto gth = c.gather(c.rank() * 10, 0);
            if (c.rank() == 0) {
                for (int r = 0; r < c.size(); ++r)
                    if (gth[size_t(r)] != r * 10) ++bad;
            } else if (!gth.empty()) ++bad;
            std::vector<double> mine(size_t(c.rank()), double(c.rank()));
            auto gv = c.gatherVec(mine, 4);
            if (c.rank() == 4)
                for (int r = 0; r < c.size(); ++r)
                    if (gv[size_t(r)].size() != size_t(r)) ++bad;
            if (c.allreduceMin(double(c.rank())) != 0.0) ++bad;
            // boyut uyuşmazlığı Error
            if (c.rank() == 0) c.send(1, 3, &x, sizeof(x));
            if (c.rank() == 1) {
                bool thrown = false;
                try { int y; c.recvInto(0, 3, &y, sizeof(y)); } catch (const Error&) { thrown = true; }
                if (!thrown) ++bad;
            }
            c.barrier();
        });
        check(bad.load() == 0, "broadcast/gather/gatherVec/allreduceMin/recvInto");
        std::printf("  broadcast/gather/boyut denetimi: %s\n", bad.load() == 0 ? "tamam" : "HATA");
    }
}

}  // namespace

int main(int argc, char** argv) {
    std::string catal, only = "comm,box,catal", jsonOut;
    std::vector<int> parts = {2, 3, 4, 8};
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--only" && i + 1 < argc) only = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    auto has = [&](const char* k) { return ("," + only + ",").find(std::string(",") + k + ",") != std::string::npos; };
    try {
        if (has("comm")) commSuite();
        if (has("box")) {
            Mesh box = makeBoxMesh(Json::parse(
                R"({"n":[40,30,20],"min":[0,0,0],"max":[2,1.5,1],"grading":[3,1,0.5],)"
                R"("faces":{"xmin":"inlet","xmax":"outlet"},"types":{"ymin":"wall","ymax":"wall"}})"));
            meshSuite("kutu", box, parts, true, true);
        }
        if (has("catal")) {
            if (catal.empty()) throw Error("--catal yolu verilmedi");
            double t0 = now();
            Mesh m = readPolyMesh(catal);
            std::printf("\nçatal okundu: %.2f s\n", now() - t0);
            meshSuite("catal", m, parts, true, true);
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
