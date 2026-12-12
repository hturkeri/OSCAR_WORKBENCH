// OSCAR Private — İP-8p test sürücüsü (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ).
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_test_main.cpp src/parallel/decomposition/partition.cpp src/parallel/decomposition/decomp.cpp
//          src/parallel/communication/comm_thread.cpp src/mesh/mesh.cpp src/io/mesh/polymesh_io.cpp src/core/json.cpp -o par_test
// Kullanım: par_test [--catal <polyMesh dizini>] [--only comm,tree,box,catal] [--parts 2,3,4,8] [--json <çıktı.json>]
//                    [--tree-max P]   (tree: binomial ağaç toplu işlemleri P=1..P_maks, vars. 512; TSan için küçültün)
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <limits>
#include <numeric>
#include <random>
#include <sstream>
#include <thread>

#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/parallel/decomposition/partition.hpp"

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
            // İP-8g1: yön-duyarlı geometri -> eşitleme/doğrulama öncesinde de arayüz ve hücre hacmi global ile bit aynı
            check(raw.maxProcCfErr == 0.0 && raw.maxProcSfErr == 0.0 && raw.maxCellVolRelErr == 0.0,
                  name + " " + label_ + " np=" + std::to_string(np) + " İP-8g1 ham arayüz Cf/Sf ve hücre hacmi bit aynı");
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

// ----------------------------------------------------- İP-8p1: ölçek yolu, belirlenim, nth_element denkliği
// Eski (std::sort tabanlı) RCB'nin başvuru kopyası: yeni ağırlıklı nth_element seçimi aynı KÜMELERİ vermeli.
void refRcb(const std::vector<Vec3>& c, const std::vector<double>& w, std::vector<label>& idx, size_t b, size_t e, int nP,
            int first, std::vector<int>& part) {
    if (nP == 1) {
        for (size_t i = b; i < e; ++i) part[size_t(idx[i])] = first;
        return;
    }
    Vec3 lo(GREAT, GREAT, GREAT), hi(-GREAT, -GREAT, -GREAT);
    double W = 0;
    for (size_t i = b; i < e; ++i) {
        const Vec3& p = c[size_t(idx[i])];
        for (int d = 0; d < 3; ++d) { lo[d] = std::min(lo[d], p[d]); hi[d] = std::max(hi[d], p[d]); }
        W += w[size_t(idx[i])];
    }
    int axis = 0;
    for (int d = 1; d < 3; ++d)
        if (hi[d] - lo[d] > hi[axis] - lo[axis]) axis = d;
    std::sort(idx.begin() + std::ptrdiff_t(b), idx.begin() + std::ptrdiff_t(e), [&](label a, label bb) {
        const scalar ca = c[size_t(a)][axis], cb = c[size_t(bb)][axis];
        return ca < cb || (ca == cb && a < bb);
    });
    const int k1 = nP / 2, k2 = nP - k1;
    const double target = W * double(k1) / double(nP);
    const size_t sMin = b + size_t(k1), sMax = e - size_t(k2);
    double acc = 0, bestErr = std::numeric_limits<double>::max();
    size_t s = sMin;
    for (size_t i = b; i <= sMax; ++i) {
        if (i >= sMin) {
            const double err = std::fabs(acc - target);
            if (err < bestErr) { bestErr = err; s = i; }
            else if (acc > target) break;
        }
        if (i < e) acc += w[size_t(idx[i])];
    }
    refRcb(c, w, idx, b, s, k1, first, part);
    refRcb(c, w, idx, s, e, k2, first + k1, part);
}

void olcekSuite(const std::string& name, Mesh& g, const std::vector<int>& partsList) {
    std::printf("\n== İP-8p1 ölçek yolu: %s (%lld hücre)\n", name.c_str(), (long long)g.nCells);
    if (g.C.empty()) g.computeGeometry();
    const CellGraph cg = buildCellGraph(g);
    // kompakt grafik: satırlar sıralı CellGraph satırlarıyla aynı çoklu küme; T'den bağımsız
    const CompactCellGraph g1 = buildCompactCellGraph(g, 1);
    bool same = g1.xadj.size() == cg.xadj.size();
    for (size_t c = 0; same && c + 1 < cg.xadj.size(); ++c) {
        std::vector<label> a(cg.adj.begin() + std::ptrdiff_t(cg.xadj[c]), cg.adj.begin() + std::ptrdiff_t(cg.xadj[c + 1]));
        std::sort(a.begin(), a.end());
        same = same && g1.xadj[c + 1] == cg.xadj[c + 1];
        for (size_t k = 0; same && k < a.size(); ++k) same = a[k] == label(g1.adj[size_t(g1.xadj[c]) + k]);
    }
    check(same, name + " kompakt grafik = CellGraph (sıralı satırlar)");
    bool gdet = true;
    for (int T : {2, 4, 8}) {
        const CompactCellGraph gT = buildCompactCellGraph(g, T);
        gdet = gdet && gT.xadj == g1.xadj && gT.adj == g1.adj;
    }
    check(gdet, name + " kompakt grafik T=1,2,4,8 birebir");
    // int32 sahip/komşu dizisinden (Mesh'siz) kurulum
    {
        std::vector<std::int32_t> o(g.neighbour.size()), nb(g.neighbour.size());
        for (size_t f = 0; f < g.neighbour.size(); ++f) { o[f] = std::int32_t(g.owner[f]); nb[f] = std::int32_t(g.neighbour[f]); }
        const CompactCellGraph g32 = buildCompactCellGraph(g.nCells, label(o.size()), o.data(), nb.data(), 4);
        check(g32.xadj == g1.xadj && g32.adj == g1.adj, name + " int32 sahip/komşu girişi = Mesh girişi");
        std::vector<std::int32_t> bad = o;
        bad[0] = std::int32_t(g.nCells);
        bool thrown = false;
        try { buildCompactCellGraph(g.nCells, label(o.size()), bad.data(), nb.data(), 2); } catch (const Error&) { thrown = true; }
        check(thrown, name + " geçersiz sahip indisi Error fırlatır");
    }
    const std::vector<Vec3> cc = approxCellCentres(g);
    // nth_element RCB = sort tabanlı başvuru (birim ve tamsayı ağırlık: toplamlar kesin)
    std::vector<double> unit(size_t(g.nCells), 1.0), iw(size_t(g.nCells));
    for (size_t i = 0; i < iw.size(); ++i) iw[i] = double(1 + (i * 2654435761u >> 7) % 5);
    int eqU = 0, eqW = 0, nCmp = 0;
    for (int np : {3, 7, 64, 500}) {
        if (label(np) > g.nCells) continue;
        ++nCmp;
        std::vector<label> idx(size_t(g.nCells));
        std::iota(idx.begin(), idx.end(), label(0));
        std::vector<int> ru(size_t(g.nCells), 0), rw(size_t(g.nCells), 0);
        refRcb(cc, unit, idx, 0, idx.size(), np, 0, ru);
        std::iota(idx.begin(), idx.end(), label(0));
        refRcb(cc, iw, idx, 0, idx.size(), np, 0, rw);
        eqU += partitionRCB(cc, std::vector<double>(), np, 1) == ru && partitionRCB(cc, unit, np, 4) == ru;
        eqW += partitionRCB(cc, iw, np, 3) == rw;
    }
    check(eqU == nCmp && eqW == nCmp, name + " nth_element RCB = sıralamalı başvuru (birim " + std::to_string(eqU) + "/" +
                                          std::to_string(nCmp) + ", ağırlıklı " + std::to_string(eqW) + "/" + std::to_string(nCmp) + ")");
    std::printf("  kompakt grafik = CellGraph: %s; T-bağımsız: %s; nth_element RCB = başvuru: birim %d/%d, ağırlıklı %d/%d\n",
                same ? "evet" : "HAYIR", gdet ? "evet" : "HAYIR", eqU, nCmp, eqW, nCmp);
    std::printf("  %-6s %6s %9s %9s %8s %8s %7s %6s %7s %8s\n", "yöntem", "parça", "dengesiz", "kesik/iç", "işlY%ort", "işlY%mak",
                "ortKmş", "maxK", "bağlı", "T1248");
    std::vector<int> plist = partsList;
    for (int np : {64, 500}) plist.push_back(np);
    for (int pass = 0; pass < 3; ++pass) {
        const PartMethod meth = pass == 1 ? PartMethod::GraphGrow : PartMethod::RCB;
        for (int np : plist) {
            if (label(np) > g.nCells) continue;
            if (meth == PartMethod::GraphGrow && np > 64) continue;   // grafik büyütme küçük parça sayıları için
            PartOptions opt;
            if (pass == 2) opt.cellWeights = iw;   // ağırlıklı RCB
            opt.nThreads = 1;
            const std::vector<int> p1 = partition(g, np, meth, opt);
            bool det = true;
            for (int T : {2, 4, 8}) {
                opt.nThreads = T;
                det = det && partition(g, np, meth, opt) == p1;
            }
            // Mesh'siz API (merkez + kompakt grafik) = Mesh API
            opt.nThreads = 3;
            const bool api = partition(cc, g1, np, meth, opt) == p1;
            const std::vector<double>& wv = pass == 2 ? iw : unit;
            const PartStats s = partitionStats(g1, wv, p1, np, 4);
            const PartStats s2 = partitionStats(cg, wv, p1, np, 1);
            const bool stEq = s.nCutFaces == s2.nCutFaces && s.nNeighbours == s2.nNeighbours && s.nComponents == s2.nComponents &&
                              s.procFaces == s2.procFaces && s.graphComponents == s2.graphComponents && s.weight == s2.weight;
            const std::string tag = name + " " + (pass == 1 ? "graph" : (pass == 2 ? "rcb-ağırlıklı" : "rcb")) + " np=" + std::to_string(np);
            check(det, tag + " T=1,2,4,8 birebir");
            check(api, tag + " Mesh'siz API = Mesh API");
            check(stEq, tag + " istatistik CellGraph = CompactCellGraph");
            check(s.imbalance <= 0.03, tag + " dengesizlik <= %3");
            check(s.allConnected || s.graphComponents > 1, tag + " parçalar bağlı");
            check(s.maxNeighbours <= 30 && s.avgNeighbours <= 14.0, tag + " komşu sayısı (ort <= 14, maks <= 30)");
            check(s.nCutFaces * 2 == [&] { label t = 0; for (label v : s.procFaces) t += v; return t; }(), tag + " Σ işlemci yüzü = 2 kesik yüz");
            std::printf("  %-6s %6d %8.3f%% %8.3f%% %8.2f %8.2f %7.2f %6d %7s %8s\n",
                        pass == 1 ? "graph" : (pass == 2 ? "rcb-w" : "rcb"), np, 100 * s.imbalance, 100 * s.cutRatio,
                        100 * s.procFaceFraction, 100 * s.maxProcFaceFraction, s.avgNeighbours, s.maxNeighbours,
                        s.allConnected ? "evet" : "hayır", det && api ? "aynı" : "FARKLI");
            jsonRow("{\"suite\":\"olcek\",\"mesh\":\"" + name + "\",\"method\":\"" + (pass == 1 ? "graph" : (pass == 2 ? "rcb-w" : "rcb")) +
                    "\",\"parts\":" + std::to_string(np) + ",\"imbalance\":" + std::to_string(s.imbalance) +
                    ",\"cutRatio\":" + std::to_string(s.cutRatio) + ",\"procFaceFraction\":" + std::to_string(s.procFaceFraction) +
                    ",\"avgNeighbours\":" + std::to_string(s.avgNeighbours) + ",\"maxNeighbours\":" + std::to_string(s.maxNeighbours) +
                    ",\"connected\":" + (s.allConnected ? "true" : "false") + ",\"deterministic\":" + (det && api ? "true" : "false") + "}");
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
    // 2) deterministik allreduce: 20 tekrar, aynı bitler; binomial ağaç referansıyla (Comm::referenceReduce) aynı
    {
        const int P = 8;
        const int N = 1000;
        std::vector<std::vector<double>> vals(P, std::vector<double>(N));
        std::mt19937_64 rng(7);
        std::uniform_real_distribution<double> u(-1, 1);
        for (int r = 0; r < P; ++r)
            for (int i = 0; i < N; ++i) vals[size_t(r)][size_t(i)] = u(rng) * std::pow(10.0, double(int(rng() % 30u)) - 15.0);
        const std::vector<double> serial = Comm::referenceReduce(vals, ReduceOp::Sum);   // ağaç sırası (İP-8k1)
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
        std::printf("  allreduce: rank'lar arası aynı bit %d/20, tekrarlar arası aynı bit %d/20 (skaler %d/20), ağaç referansına eşit %d/20\n",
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


// ----------------------------------------------------- İP-8k1: binomial ağaç toplu işlemleri
// Eski rank 0 yıldızı (İP-8p..İP-8m) — yalnız karşılaştırma ve gecikme ölçümü için (kullanıcı etiketleri)
void starAllreduce(Comm& c, std::vector<double>& v, ReduceOp op) {
    const int P = c.size();
    if (P == 1) return;
    const std::size_t n = v.size();
    if (c.rank() == 0) {
        std::vector<double> tmp(n);
        for (int r = 1; r < P; ++r) {
            c.recvInto(r, 7901, tmp.data(), n * sizeof(double));
            for (std::size_t i = 0; i < n; ++i) {
                if (op == ReduceOp::Sum) v[i] += tmp[i];
                else if (op == ReduceOp::Max) v[i] = v[i] < tmp[i] ? tmp[i] : v[i];
                else v[i] = tmp[i] < v[i] ? tmp[i] : v[i];
            }
        }
        for (int r = 1; r < P; ++r) c.send(r, 7902, v.data(), n * sizeof(double));
    } else {
        c.send(0, 7901, v.data(), n * sizeof(double));
        c.recvInto(0, 7902, v.data(), n * sizeof(double));
    }
}

double treeVal(int r, std::size_t i, unsigned salt) {   // geniş dinamik aralık: toplama sırası bitleri değiştirir
    std::uint64_t x = (std::uint64_t(r) + 1) * 0x9E3779B97F4A7C15ull ^ (std::uint64_t(i) + salt) * 0xBF58476D1CE4E5B9ull;
    x ^= x >> 31; x *= 0x94D049BB133111EBull; x ^= x >> 29;
    const double u = double(x >> 11) / 9007199254740992.0 - 0.5;
    return u * std::pow(10.0, double(int((x >> 3) % 30u)) - 15.0);
}

void treeSuite(int maxP) {
    std::printf("\n== İP-8k1: binomial ağaç toplu işlemleri (ThreadWorld), referenceReduce ile bit düzeyinde\n");
    // 0) ağaç yapısı: her q>0'ın tek ebeveyni, çocuk listeleri tutarlı, derinlik ceil(log2 P)
    {
        bool ok = true;
        for (int P = 1; P <= 1024 && ok; ++P) {
            std::vector<int> par(static_cast<size_t>(P), -1);
            int depth = 0;
            for (int q = 0; q < P; ++q)
                for (int c : Comm::treeChildren(q, P)) {
                    ok = ok && c > q && c < P && par[size_t(c)] == -1 && Comm::treeParent(c) == q;
                    par[size_t(c)] = q;
                }
            for (int q = 1; q < P; ++q) {
                ok = ok && par[size_t(q)] >= 0;
                int d = 0;
                for (int x = q; x; x = Comm::treeParent(x)) ++d;
                depth = std::max(depth, d);
            }
            // atlama derinliği <= ceil(log2 P); kökün çocuk sayısı (ardışık adım sayısı) = ceil(log2 P)
            ok = ok && depth <= Comm::treeDepth(P) && int(Comm::treeChildren(0, P).size()) == Comm::treeDepth(P);
        }
        check(ok, "ağaç yapısı P=1..1024 (ebeveyn/çocuk tutarlı, derinlik ve adım sayısı ceil(log2 P))");
        std::printf("  ağaç yapısı P=1..1024: %s (derinlik P=64: %d, P=512: %d)\n", ok ? "tamam" : "HATA", Comm::treeDepth(64), Comm::treeDepth(512));
    }
    // 1) P listesi: tüm toplu işlemler referansla bit düzeyinde; P<=3 eski yıldızla aynı
    std::vector<int> Ps;
    for (int P = 1; P <= 33; ++P) Ps.push_back(P);
    for (int P : {48, 63, 64, 65, 100, 127, 128, 129, 200, 255, 256, 257, 384, 511, 512})
        if (P <= maxP) Ps.push_back(P);
    std::vector<int> keep;
    for (int P : Ps) if (P <= maxP) keep.push_back(P);
    Ps = keep;
    int okP = 0, starSameSmall = 0, nSmall = 0;
    std::string starInfo;
    for (int P : Ps) {
        const std::size_t N = 37;
        const unsigned salt = unsigned(P) * 7u;
        std::vector<std::vector<double>> per(static_cast<size_t>(P), std::vector<double>(N));
        for (int r = 0; r < P; ++r)
            for (std::size_t i = 0; i < N; ++i) per[size_t(r)][i] = treeVal(r, i, salt);
        const std::vector<double> rSum = Comm::referenceReduce(per, ReduceOp::Sum);
        const std::vector<double> rMax = Comm::referenceReduce(per, ReduceOp::Max);
        const std::vector<double> rMin = Comm::referenceReduce(per, ReduceOp::Min);
        std::vector<ReduceOp> ops(N);
        for (std::size_t i = 0; i < N; ++i) ops[i] = static_cast<ReduceOp>(i % 3);
        std::vector<double> rMix(N);
        for (std::size_t i = 0; i < N; ++i) rMix[i] = ops[i] == ReduceOp::Sum ? rSum[i] : (ops[i] == ReduceOp::Max ? rMax[i] : rMin[i]);
        std::vector<double> sc(static_cast<size_t>(P));
        for (int r = 0; r < P; ++r) sc[size_t(r)] = per[size_t(r)][0] * 1e-3 + 0.1 * r;
        const double rSc = Comm::referenceReduce(sc, ReduceOp::Sum);
        std::atomic<int> bad{0}, starDiff{0};
        std::vector<std::string> why(static_cast<size_t>(P));
        ThreadWorld world(P, 120.0);
        world.run([&](Comm& c) {
            const int me = c.rank();
            auto fail = [&](const std::string& w) { ++bad; if (why[size_t(me)].empty()) why[size_t(me)] = w; };
            std::vector<double> v = per[size_t(me)];
            c.allreduceSum(v);
            if (std::memcmp(v.data(), rSum.data(), N * sizeof(double))) fail("Sum");
            std::vector<double> st = per[size_t(me)];
            starAllreduce(c, st, ReduceOp::Sum);
            for (std::size_t i = 0; i < N; ++i) starDiff += me == 0 && std::memcmp(&st[i], &rSum[i], sizeof(double)) != 0;
            v = per[size_t(me)]; c.allreduceMax(v);
            if (std::memcmp(v.data(), rMax.data(), N * sizeof(double))) fail("Max");
            v = per[size_t(me)]; c.allreduceMin(v);
            if (std::memcmp(v.data(), rMin.data(), N * sizeof(double))) fail("Min");
            v = per[size_t(me)]; c.allreduce(v, ops);
            if (std::memcmp(v.data(), rMix.data(), N * sizeof(double))) fail("karışık");
            const double s1 = c.allreduceSum(sc[size_t(me)]);
            if (std::memcmp(&s1, &rSc, sizeof(double))) fail("skaler");
            const long long ll = c.allreduceSum((long long)me * 1000003LL - 7);
            if (ll != 1000003LL * ((long long)P * (P - 1) / 2) - 7LL * P) fail("long long");
            std::vector<long long> lv{(long long)me, -(long long)me, 5};
            c.allreduce(lv, ReduceOp::Max);
            if (lv[0] != P - 1 || lv[1] != 0 || lv[2] != 5) fail("long long Max");
            std::vector<double> e;   // boş vektör
            c.allreduceSum(e);
            // broadcast / broadcastVec / gather / gatherVec: birkaç kök
            for (int root : {0, P - 1, P / 2, (P * 2) / 3}) {
                long long tok = me == root ? 0x5ca1ab1e00LL + root : -1;
                c.broadcast(&tok, sizeof tok, root);
                if (tok != 0x5ca1ab1e00LL + root) fail("broadcast kök " + std::to_string(root));
                std::vector<int> bv;
                if (me == root) bv.assign(size_t(root % 5 + 1), root);
                c.broadcastVec(bv, root);
                if (bv.size() != size_t(root % 5 + 1) || bv.back() != root) fail("broadcastVec kök " + std::to_string(root));
                auto g = c.gather(me * 3 + 1, root);
                if (me == root) {
                    if (g.size() != size_t(P)) fail("gather boyut");
                    else for (int r = 0; r < P; ++r) if (g[size_t(r)] != r * 3 + 1) fail("gather içerik");
                } else if (!g.empty()) fail("gather kök dışı boş değil");
                std::vector<double> mine(size_t((me * 7 + root) % 6), double(me) + 0.5);
                auto gv = c.gatherVec(mine, root);
                if (me == root) {
                    for (int r = 0; r < P && gv.size() == size_t(P); ++r) {
                        const auto& x = gv[size_t(r)];
                        if (x.size() != size_t((r * 7 + root) % 6)) fail("gatherVec boyut r" + std::to_string(r));
                        for (double d : x) if (d != double(r) + 0.5) fail("gatherVec içerik");
                    }
                    if (gv.size() != size_t(P)) fail("gatherVec P");
                }
            }
            c.barrier();
        });
        const bool good = bad.load() == 0 && world.unconsumedMessages() == 0;
        okP += good;
        if (!good) {
            std::string w;
            for (auto& x : why) if (!x.empty()) { w = x; break; }
            std::printf("  P=%d HATA: %d (%s), alınmamış ileti %zu\n", P, bad.load(), w.c_str(), world.unconsumedMessages());
        }
        if (P <= 3) { ++nSmall; starSameSmall += starDiff.load() == 0; }
        if (P == 4 || P == 8 || P == 64 || P == 512) starInfo += " P=" + std::to_string(P) + ":" + std::to_string(starDiff.load()) + "/37";
    }
    check(okP == int(Ps.size()), "ağaç toplu işlemleri referenceReduce ile bit düzeyinde (" + std::to_string(okP) + "/" + std::to_string(Ps.size()) + " P)");
    check(starSameSmall == nSmall, "P<=3: ağaç = eski rank 0 yıldızı (bit düzeyinde)");
    std::printf("  P=%d..%d (%zu değer): Sum/Max/Min/karışık/skaler/long long/boş + broadcast/broadcastVec/gather/gatherVec (4 kök) "
                "referansla aynı: %d/%zu; P<=3 yıldızla aynı: %d/%d; yıldızdan farklı eleman (bilgi):%s\n",
                Ps.front(), Ps.back(), Ps.size(), okP, Ps.size(), starSameSmall, nSmall, starInfo.c_str());
    jsonRow("{\"test\":\"tree_collectives\",\"ok\":" + std::to_string(okP) + ",\"of\":" + std::to_string(Ps.size()) + ",\"maxP\":" +
            std::to_string(Ps.back()) + "}");
    // 2) tekrar + zamanlama bozma: P=13/64, 10 tekrar, rastgele uyku; her tekrarda aynı bitler (rank'lar arası + tekrarlar arası)
    for (int P : {13, 64}) {
        if (P > maxP) continue;
        const std::size_t N = 200;
        std::vector<std::vector<double>> per(static_cast<size_t>(P), std::vector<double>(N));
        for (int r = 0; r < P; ++r)
            for (std::size_t i = 0; i < N; ++i) per[size_t(r)][i] = treeVal(r, i, 99u);
        const std::vector<double> ref = Comm::referenceReduce(per, ReduceOp::Sum);
        int ok = 0;
        for (int rep = 0; rep < 10; ++rep) {
            std::atomic<int> bad{0};
            ThreadWorld world(P, 120.0);
            world.run([&](Comm& c) {
                std::mt19937 jr(unsigned(rep * 131 + c.rank()));
                for (int k = 0; k < 5; ++k) {
                    std::this_thread::sleep_for(std::chrono::microseconds(jr() % 500u));
                    std::vector<double> v = per[size_t(c.rank())];
                    c.allreduceSum(v);
                    if (std::memcmp(v.data(), ref.data(), N * sizeof(double))) ++bad;
                    c.barrier();
                }
            });
            ok += bad.load() == 0;
        }
        check(ok == 10, "ağaç allreduce zamanlama bozmaya dayanıklı P=" + std::to_string(P));
        std::printf("  P=%d, 10 tekrar x 5 allreduce (rastgele gecikme): %d/10 tekrar referansla aynı bit\n", P, ok);
    }
    // 3) gecikme (bilgi): eski yıldız vs ağaç, 1 double allreduce
    for (int P : {64, 512}) {
        if (P > maxP) continue;
        const int reps = P <= 64 ? 2000 : 200;
        double tStar = 0, tTree = 0;
        ThreadWorld world(P, 600.0);
        world.run([&](Comm& c) {
            std::vector<double> v{double(c.rank())};
            c.barrier();
            double t0 = now();
            for (int i = 0; i < reps; ++i) starAllreduce(c, v, ReduceOp::Sum);
            c.barrier();
            double t1 = now();
            for (int i = 0; i < reps; ++i) c.allreduceSum(v);
            c.barrier();
            double t2 = now();
            if (c.rank() == 0) { tStar = (t1 - t0) / reps; tTree = (t2 - t1) / reps; }
        });
        std::printf("  gecikme (bilgi) P=%d, 1 double, %d çağrı: yıldız %.1f us, ağaç %.1f us (oran %.2f; %u donanım iş parçacığı)\n", P, reps,
                    tStar * 1e6, tTree * 1e6, tTree > 0 ? tStar / tTree : 0.0, std::thread::hardware_concurrency());
        jsonRow("{\"test\":\"tree_latency\",\"P\":" + std::to_string(P) + ",\"star_us\":" + std::to_string(tStar * 1e6) + ",\"tree_us\":" +
                std::to_string(tTree * 1e6) + "}");
    }
}

}  // namespace

int main(int argc, char** argv) {
    std::string catal, only = "comm,tree,box,catal", jsonOut;
    int treeMax = 512;
    std::vector<int> parts = {2, 3, 4, 8};
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--only" && i + 1 < argc) only = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else if (a == "--tree-max" && i + 1 < argc) treeMax = std::stoi(argv[++i]);
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    auto has = [&](const char* k) { return ("," + only + ",").find(std::string(",") + k + ",") != std::string::npos; };
    try {
        if (has("comm")) commSuite();
        if (has("tree")) treeSuite(treeMax);
        if (has("box")) {
            Mesh box = makeBoxMesh(Json::parse(
                R"({"n":[40,30,20],"min":[0,0,0],"max":[2,1.5,1],"grading":[3,1,0.5],)"
                R"("faces":{"xmin":"inlet","xmax":"outlet"},"types":{"ymin":"wall","ymax":"wall"}})"));
            meshSuite("kutu", box, parts, true, true);
            olcekSuite("kutu", box, parts);
        }
        if (has("catal")) {
            if (catal.empty()) throw Error("--catal yolu verilmedi");
            double t0 = now();
            Mesh m = readPolyMesh(catal);
            std::printf("\nçatal okundu: %.2f s\n", now() - t0);
            meshSuite("catal", m, parts, true, true);
            olcekSuite("catal", m, parts);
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
