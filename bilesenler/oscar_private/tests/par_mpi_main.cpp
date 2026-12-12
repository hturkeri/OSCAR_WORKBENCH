// OSCAR Private — İP-8m: MPI arka ucu test sürücüsü (ayrı main; src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ). Yalnız MPI'lı test derlemesi.
//
// Eşdeğerlik senaryoları (traffic, allreduce, collective, big, halo-box, poisson[, halo-catal]) tests/par_tcp_main.cpp'deki
// AYNI kaynaktan gelir (o dosya burada #include edilir; main'i yeniden adlandırılır): her senaryo her rank'ta gözlenen her şeyin
// ham baytlarını (özet) döndürür. MPI özetleri rank 0'da ThreadWorld (bellek içi) ve TCP (ayrı süreçler, launchLocal) özetleriyle
// BAYT BAYT karşılaştırılır -> MPI = ThreadWorld = TCP (dağıtık PCG/PBiCGStab/GAMG Poisson çözümü, yineleme sayısı ve kalıntı dahil).
//
// Derleme / koşu: python3 tests/par_mpi_calistir.py   (mpicxx -DOSCAR_WITH_MPI ...; mpirun -np 1/2/4/8 --oversubscribe)
//   mpirun -np P par_mpi_test [--only equiv,stress,tags,native,timeout] [--no-tcp] [--small N] [--big2g] [--catal DIR] [--json F]
//   mpirun -np P par_mpi_test --scenario abort|finished|stdout       (süreç düzeyi davranış; koşucu çıkış kodu/süre/çıktı denetler)
//   par_mpi_test --worker ...                                          (TCP işçisi; rank 0'ın launchLocal'ı başlatır, MPI kullanılmaz)
#ifndef OSCAR_WITH_MPI
#error "par_mpi_main.cpp yalnız -DOSCAR_WITH_MPI ile derlenir (tests/par_mpi_calistir.py)"
#endif
#ifndef OMPI_SKIP_MPICXX
#define OMPI_SKIP_MPICXX 1
#endif
#ifndef MPICH_SKIP_MPICXX
#define MPICH_SKIP_MPICXX 1
#endif
#include <mpi.h>

// TCP test sürücüsünün senaryoları, ThreadWorld/TCP koşucuları ve işçi kipi (main yeniden adlandırılır, kullanılmaz)
#define main oscar_par_tcp_main_kullanilmaz
#include "par_tcp_main.cpp"
#undef main

#include <climits>
#include <functional>

#include "../src/parallel/communication/comm_mpi.hpp"

namespace {

MpiComm* gM = nullptr;

// her rank'ın yerel sonucu rank 0'da toplanır; rank 0 check() ile sayar ve satır basar
void report(const std::string& name, bool okLocal, const std::string& detailLocal, const std::string& info0 = "") {
    const std::string mine = okLocal ? std::string() : ("[rank " + std::to_string(gM->rank()) + "] " + detailLocal);
    std::vector<char> v(mine.begin(), mine.end());
    auto all = gM->gatherVec(v, 0);
    if (gM->rank() != 0) return;
    std::string errs;
    for (auto& e : all)
        if (!e.empty()) errs += std::string(e.begin(), e.end()) + "; ";
    check(errs.empty(), name + ": " + errs);
    std::printf("  %-44s %s %s\n", name.c_str(), errs.empty() ? "TAMAM" : "HATA", errs.empty() ? info0.c_str() : errs.c_str());
    std::fflush(stdout);
}

// rank 0 uzun yerel iş yaparken (ThreadWorld/TCP referansı) diğer rank'lar CPU yakmadan beklesin
void waitRoot() {
    if (gM->size() == 1) return;
    if (gM->rank() == 0) {
        for (int r = 1; r < gM->size(); ++r) gM->send(r, 9000, nullptr, 0);
    } else {
        gM->setPoliteWait(true);
        gM->recv(0, 9000);
        gM->setPoliteWait(false);
    }
}

std::uint64_t fnvRaw(const void* p, std::size_t n) {
    std::uint64_t h = 1469598103934665603ull;
    const unsigned char* b = static_cast<const unsigned char*>(p);
    for (std::size_t i = 0; i < n; ++i) { h ^= b[i]; h *= 1099511628211ull; }
    return h;
}

// ------------------------------------------------------------------------------------------ E: MPI = ThreadWorld = TCP
void testEquivMpi(bool withTcp) {
    const int P = gM->size(), me = gM->rank();
    if (me == 0) {
        std::printf("\n== E: MPI (P=%d) ile ThreadWorld%s bit düzeyinde eşdeğerlik (aynı senaryo kaynağı: par_tcp_main.cpp)\n", P,
                    withTcp ? " ve TCP" : "");
        std::printf("  %-12s %3s %8s %9s %8s  %s\n", "senaryo", "P", "mpi_s", "thread_s", "tcp_s", "sonuç");
    }
    std::vector<std::string> plan = {"traffic", "allreduce", "collective", "big", "halo-box", "poisson"};
    if (!gCatal.empty()) plan.push_back("halo-catal");
    for (const std::string& sc : plan) {
        if (sc == "big" && P > 4) continue;   // 24 MiB x (P-1) x P bellek; büyük ileti ayrıca S testinde
        std::shared_ptr<MeshCase> mc;
        if (sc == "halo-box") mc = makeCase("box", P);
        if (sc == "poisson") mc = makeCase("poisson", P);
        if (sc == "halo-catal") mc = makeCase("catal", P);
        gM->barrier();
        const double t0 = now();
        const std::string dg = runScenario(sc, *gM, "", mc);
        gM->barrier();
        const double tm = now() - t0;
        std::vector<char> dv(dg.begin(), dg.end());
        auto all = gM->gatherVec(dv, 0);
        if (me == 0) {
            double ts = 0, tt = -1;
            std::vector<std::string> ref = runThreads(sc, P, &ts);
            bool sameT = true, sameTcp = true;
            std::size_t bytes = 0;
            for (int k = 0; k < P; ++k) {
                const std::string got(all[size_t(k)].begin(), all[size_t(k)].end());
                bytes += got.size();
                sameT = sameT && got == ref[size_t(k)];
            }
            if (withTcp) {
                const std::string dir = mkdir("eq_" + sc + "_" + std::to_string(P));
                const LaunchResult r = launchLocal(baseSpec(P, sc, dir));
                tt = r.totalSec;
                sameTcp = r.ok;
                for (int k = 0; k < P && r.ok; ++k) {
                    const std::string t = readFile(dir + "/" + sc + "_" + std::to_string(k) + ".bin");
                    const std::string got(all[size_t(k)].begin(), all[size_t(k)].end());
                    sameTcp = sameTcp && t == got;
                }
            }
            const bool ok = sameT && sameTcp && (bytes > 0 || P == 1);   // P=1 big: eş yok, özet boş
            std::printf("  %-12s %3d %8.2f %9.2f %8.2f  %s (özet %zu bayt)\n", sc.c_str(), P, tm, ts, tt,
                        ok ? (withTcp ? "AYNI BİTLER (MPI=Thread=TCP)" : "AYNI BİTLER (MPI=Thread)")
                           : (!sameT ? "FARKLI (MPI!=Thread)" : "FARKLI (MPI!=TCP)"),
                        bytes);
            std::fflush(stdout);
            check(ok, "eşdeğerlik " + sc + " P=" + std::to_string(P));
            jsonRow("{\"test\":\"mpi_equiv\",\"scenario\":\"" + sc + "\",\"P\":" + std::to_string(P) + ",\"same_thread\":" +
                    (sameT ? "true" : "false") + ",\"same_tcp\":" + (withTcp ? (sameTcp ? "true" : "false") : "null") +
                    ",\"mpi_s\":" + std::to_string(tm) + ",\"thread_s\":" + std::to_string(ts) + ",\"tcp_s\":" + std::to_string(tt) +
                    ",\"digestBytes\":" + std::to_string(bytes) + "}");
        }
        waitRoot();
    }
}

// ------------------------------------------------------------------------------------------ S: stres
void fillPattern(std::vector<char>& v, std::uint64_t seed) {
    std::uint64_t x = seed * 0x9E3779B97F4A7C15ull + 1;
    std::size_t i = 0;
    for (; i + 8 <= v.size(); i += 8) {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        std::memcpy(&v[i], &x, 8);
    }
    for (; i < v.size(); ++i) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; v[i] = char(x & 0xff); }
}

// 64 MiB: her rank iki komşusuna (önce gönder, sonra al)
void ring64(MpiComm& c, const std::string& label) {
    const int P = c.size(), me = c.rank();
    const std::size_t n = std::size_t(64) << 20;
    bool ok = true;
    std::string why;
    const int nxt = (me + 1) % P, prv = (me + P - 1) % P;
    c.barrier();
    const double t0 = now();
    {
        std::vector<char> a(n), b(n);
        fillPattern(a, std::uint64_t(me) * 2 + 0);
        fillPattern(b, std::uint64_t(me) * 2 + 1);
        c.send(nxt, 7101, a.data(), a.size());
        c.send(prv, 7102, b.data(), b.size());
    }   // kullanıcı tamponları hemen bırakılır: send tamponlu (sahipli kopya)
    std::vector<char> ga = c.recv(prv, 7101), gb = c.recv(nxt, 7102);
    std::vector<char> wa(n), wb(n);
    fillPattern(wa, std::uint64_t(prv) * 2 + 0);
    fillPattern(wb, std::uint64_t(nxt) * 2 + 1);
    if (ga != wa) { ok = false; why = "ileri halka iletisi bozuk"; }
    if (gb != wb) { ok = false; why += " geri halka iletisi bozuk"; }
    c.barrier();
    const double dt = now() - t0;
    char info[160];
    std::snprintf(info, sizeof info, "(%d rank x 2 x 64 MiB, %.2f s, büyük-tür gönderim %llu, havuz tepe %zu istek / %.0f MiB)", P, dt,
                  (unsigned long long)c.stats().bigSends, c.stats().pendingPeak, double(c.stats().pendingBytesPeak) / 1048576.0);
    report("64 MiB halka " + label, ok, why, info);
}

void manySmall(MpiComm& c, int perRank) {
    const int P = c.size(), me = c.rank();
    // tüm rank'lar aynı listeyi üretir: (src, dst, etiket, boyut, tohum)
    struct M { int src, dst, tag; unsigned len; unsigned seed; };
    std::vector<M> all;
    std::mt19937 rng(4242u + unsigned(P));
    for (int s = 0; s < P; ++s)
        for (int i = 0; i < perRank; ++i) {
            M m;
            m.src = s;
            m.dst = int(rng() % unsigned(P));
            m.tag = 7001 + int(rng() % 213u);   // 7001..7213 (kullanıcı etiket aralığı)
            m.len = rng() % 5u == 0 ? 0u : rng() % 65u;
            m.seed = unsigned(rng());
            all.push_back(m);
        }
    auto payload = [](const M& m) {
        std::vector<char> v(m.len);
        std::mt19937 r(m.seed);
        for (auto& ch : v) ch = char(r() & 0xff);
        return v;
    };
    c.barrier();
    const double t0 = now();
    for (const M& m : all)
        if (m.src == me) {
            auto v = payload(m);
            c.send(m.dst, m.tag, v.data(), v.size());
        }
    // alım: (src, tag) başına FIFO, anahtarlar arası rastgele sıra
    std::map<std::pair<int, int>, std::vector<const M*>> byKey;
    for (const M& m : all)
        if (m.dst == me) byKey[{m.src, m.tag}].push_back(&m);
    std::vector<std::pair<int, int>> order;
    for (auto& kv : byKey)
        for (std::size_t i = 0; i < kv.second.size(); ++i) order.push_back(kv.first);
    std::mt19937 rr(77u + unsigned(me));
    std::shuffle(order.begin(), order.end(), rr);
    std::map<std::pair<int, int>, std::size_t> pos;
    long bad = 0;
    for (auto& k : order) {
        const M* m = byKey[k][pos[k]++];
        if (c.recv(m->src, m->tag) != payload(*m)) ++bad;
    }
    c.barrier();
    const double dt = now() - t0;
    char info[160];
    std::snprintf(info, sizeof info, "(%d rank x %d ileti, 0..64 bayt, etiket 7001-7213, %.2f s, havuz tepe %zu istek)", P, perRank, dt,
                  c.stats().pendingPeak);
    report("çok sayıda küçük ileti (önce gönder, sonra al)", bad == 0, std::to_string(bad) + " ileti bozuk/sırasız", info);
}

void big2g() {
    const int P = gM->size(), me = gM->rank();
    if (P < 2) return;
    const std::size_t n = (std::size_t(1) << 31) + 12345;   // > INT_MAX: türetilmiş tür yolu (tek MPI iletisi)
    bool ok = true;
    std::string why;
    const double t0 = now();
    if (me == 0) {
        {
            std::vector<char> v(n);
            for (std::size_t i = 0; i < n; ++i) v[i] = char((i * 131u + (i >> 20)) & 0xff);
            gM->send(1, 7300, v.data(), v.size());
        }   // kullanıcı tamponu bırakıldı; yalnız sahipli kopya bekliyor
        gM->barrier();
    } else {
        gM->barrier();
        if (me == 1) {
            std::vector<char> g = gM->recv(0, 7300);
            if (g.size() != n) { ok = false; why = "boyut " + std::to_string(g.size()); }
            for (std::size_t i = 0; ok && i < n; ++i)
                if (g[i] != char((i * 131u + (i >> 20)) & 0xff)) { ok = false; why = "içerik bozuk @" + std::to_string(i); }
        }
    }
    gM->barrier();
    char info[120];
    std::snprintf(info, sizeof info, "(%zu bayt = INT_MAX+%zu, %.1f s)", n, n - std::size_t(INT_MAX), now() - t0);
    report("> INT_MAX bayt ileti (türetilmiş tür)", ok, why, info);
}

void testStress(int small, bool doBig2g, int* argc, char*** argv) {
    if (gM->rank() == 0) std::printf("\n== S: stres (tamponlu send, büyük/çok ileti)\n");
    ring64(*gM, "(normal yol)");
    {   // ikinci iletişimci (MPI zaten başlatılmış; kendi dup'ı): türetilmiş tür yolunu 1 MiB üstü iletilerde zorla, tek blok 65539 B
        MpiOptions o;
        o.bigThresholdBytes = std::size_t(1) << 20;
        o.bigBlockBytes = 65539;
        o.silenceNonRootStdout = false;
        MpiComm c2(argc, argv, o);
        ring64(c2, "(türetilmiş tür yolu, blok 65539 B)");
        report("türetilmiş tür yolu kullanıldı", c2.stats().bigSends == 2 && c2.stats().bigRecvs == 2,
               "bigSends=" + std::to_string(c2.stats().bigSends) + " bigRecvs=" + std::to_string(c2.stats().bigRecvs));
        c2.finalize();
    }
    manySmall(*gM, small);
    if (doBig2g) big2g();
}

// ------------------------------------------------------------------------------------------ T: etiket/hata/iş parçacığı
void testTags() {
    if (gM->rank() == 0) std::printf("\n== T: etiket eşlemesi, hata dönüşümü, FUNNELED\n");
    MpiComm& c = *gM;
    const int P = c.size(), me = c.rank();
    bool ok = true;
    std::string why;
    auto expectErr = [&](const char* what, const std::function<void()>& f) {
        bool thrown = false;
        try { f(); } catch (const Error&) { thrown = true; }
        if (!thrown) { ok = false; why += std::string(what) + " Error atmadı; "; }
    };
    int x = 5;
    expectErr("etiket maxUserTag+1", [&] { c.send(0, c.maxUserTag() + 1, &x, sizeof x); });
    expectErr("etiket -5", [&] { c.send(0, -5, &x, sizeof x); });
    expectErr("hedef -1", [&] { c.send(-1, 1, &x, sizeof x); });
    expectErr("hedef size", [&] { c.send(P, 1, &x, sizeof x); });
    expectErr("kaynak size", [&] { c.recv(P, 1); });
    // ham MPI çağrısı geçersiz rank -> MPI_ERRORS_RETURN -> dönüş kodu -> MpiComm::check -> Error
    {
        MPI_Comm h = *static_cast<MPI_Comm*>(c.nativeHandle());
        const int rc = MPI_Send(&x, 1, MPI_INT, P + 5, 0, h);
        if (rc == MPI_SUCCESS) { ok = false; why += "ham MPI_Send geçersiz rank başarılı döndü; "; }
        bool thrown = false;
        std::string msg;
        try { MpiComm::check(rc, "Send(test)"); } catch (const Error& e) { thrown = true; msg = e.what(); }
        if (!thrown || msg.find("MPI Send(test)") == std::string::npos) { ok = false; why += "check Error üretmedi; "; }
    }
    // FUNNELED: başka iş parçacığından çağrı Error
    {
        bool thrown = false;
        std::thread t([&] { try { c.send(me, 1, &x, sizeof x); } catch (const Error&) { thrown = true; } });
        t.join();
        if (!thrown) { ok = false; why += "FUNNELED ihlali yakalanmadı; "; }
    }
    // geçerli etiketler: 7001, 7213, 7301, 7501 ve üst sınır; halka
    const int tags[] = {0, 7001, 7213, 7301, 7501, c.maxUserTag()};
    for (int t : tags) {
        const long long v = 1000003LL * me + t;
        c.send((me + 1) % P, t, &v, sizeof v);
    }
    for (int t : tags) {
        long long g = -1;
        c.recvInto((me + P - 1) % P, t, &g, sizeof g);
        if (g != 1000003LL * ((me + P - 1) % P) + t) { ok = false; why += "etiket " + std::to_string(t) + " içerik; "; }
    }
    // Portable politikada kancalar taşınabilir yola bırakır
    double d = 1;
    std::vector<std::vector<char>> o;
    if (c.reduceImpl(&d, 1, ReduceOp::Sum) || c.bcastImpl(&d, sizeof d, 0) || c.gatherImpl(&d, sizeof d, 0, o)) {
        ok = false;
        why += "Portable politikada kanca true döndü; ";
    }
    c.barrier();
    char info[96];
    std::snprintf(info, sizeof info, "(MPI_TAG_UB %d, en büyük kullanıcı etiketi %d)", c.tagUpperBound(), c.maxUserTag());
    report("etiket/hata/FUNNELED denetimleri", ok, why, info);
}

// ------------------------------------------------------------------------------------------ N: yerel MPI toplu işlemleri (bulgu)
void testNative() {
    MpiComm& c = *gM;
    const int P = c.size(), me = c.rank();
    if (me == 0) {
        std::printf("\n== N: MPI_Allreduce tekrar edilebilirliği (sabit P=%d) ve yerel toplu işlem kancaları\n", P);
        std::printf("  %9s %6s %12s %12s %16s %18s  %s\n", "N(double)", "tekrar", "tekrar_aynı", "rank_aynı", "ağaçtan_farklı",
                    "taşınabilir=ağaç", "özet(hash)");
    }
    auto val = [](int r, std::size_t i, std::uint64_t salt) {
        std::uint64_t x = (std::uint64_t(r) + 1) * 0x9E3779B97F4A7C15ull ^ (i + salt) * 0xBF58476D1CE4E5B9ull;
        x ^= x >> 31; x *= 0x94D049BB133111EBull; x ^= x >> 29;
        const double u = double(x >> 11) / 9007199254740992.0 - 0.5;
        return u * std::pow(10.0, double(int((x >> 3) % 30u)) - 15.0);
    };
    const std::size_t Ns[] = {1, 8, 1000, 65536, std::size_t(1) << 20};
    bool allOk = true;
    std::string why;
    for (std::size_t N : Ns) {
        const int reps = N >= (std::size_t(1) << 20) ? 5 : 20;
        std::vector<double> mine(N);
        std::vector<std::vector<double>> per(static_cast<std::size_t>(P), std::vector<double>(N));
        for (int r = 0; r < P; ++r)
            for (std::size_t i = 0; i < N; ++i) per[size_t(r)][i] = val(r, i, N);
        mine = per[size_t(me)];
        const std::vector<double> serial = Comm::referenceReduce(per, ReduceOp::Sum);   // İP-8k1: binomial ağaç referansı
        std::vector<double> port = mine;
        c.allreduceSum(port);   // taşınabilir (binomial ağaç) yol
        const bool portSerial = std::memcmp(port.data(), serial.data(), N * sizeof(double)) == 0;
        if (!portSerial) { allOk = false; why += "taşınabilir allreduce ağaç referansından farklı (N=" + std::to_string(N) + "); "; }
        std::vector<double> first;
        int sameReps = 0;
        for (int k = 0; k < reps; ++k) {
            std::vector<double> v = mine;
            c.nativeAllreduce(v.data(), N, ReduceOp::Sum);
            if (k == 0) first = v;
            sameReps += std::memcmp(v.data(), first.data(), N * sizeof(double)) == 0;
        }
        std::size_t diff = 0;
        for (std::size_t i = 0; i < N; ++i) diff += std::memcmp(&first[i], &serial[i], sizeof(double)) != 0;
        const unsigned long long h = fnvRaw(first.data(), N * sizeof(double));
        auto hs = c.gather(h, 0);
        auto rs = c.gather(sameReps, 0);
        if (me == 0) {
            bool rk = true, rp = true;
            for (int r = 0; r < P; ++r) { rk = rk && hs[size_t(r)] == hs[0]; rp = rp && rs[size_t(r)] == reps; }
            std::printf("  %9zu %6d %12s %12s %10zu/%-7zu %18s  %016llx\n", N, reps, rp ? "EVET" : "HAYIR", rk ? "EVET" : "HAYIR", diff, N,
                        portSerial ? "EVET" : "HAYIR", h);
            std::printf("NATIVE_HASH P=%d N=%zu %016llx\n", P, N, h);   // koşucu: ayrı mpirun koşuları arası karşılaştırma
            jsonRow("{\"test\":\"native_allreduce\",\"P\":" + std::to_string(P) + ",\"N\":" + std::to_string(N) + ",\"same_reps\":" +
                    (rp ? "true" : "false") + ",\"same_ranks\":" + (rk ? "true" : "false") + ",\"diff_vs_serial\":" + std::to_string(diff) +
                    ",\"hash\":\"" + [&] { char b[20]; std::snprintf(b, sizeof b, "%016llx", h); return std::string(b); }() + "\"}");
        }
    }
    // Native politika: kancalar doğrudan MPI ile doğru sonuç verir
    c.setCollectivePolicy(CollectivePolicy::Native);
    {
        double mx = double(me) * 1.5;
        if (!c.reduceImpl(&mx, 1, ReduceOp::Max) || mx != 1.5 * (P - 1)) { allOk = false; why += "reduceImpl(Max); "; }
        double mn = double(me) - 0.25;
        if (!c.reduceImpl(&mn, 1, ReduceOp::Min) || mn != -0.25) { allOk = false; why += "reduceImpl(Min); "; }
        std::vector<char> b(100000);
        if (me == P - 1) fillPattern(b, 99);
        if (!c.bcastImpl(b.data(), b.size(), P - 1)) { allOk = false; why += "bcastImpl false; "; }
        std::vector<char> w(100000);
        fillPattern(w, 99);
        if (b != w) { allOk = false; why += "bcastImpl içerik; "; }
        std::vector<char> mineV(std::size_t(me) * 1000 + 3);
        fillPattern(mineV, 500 + std::uint64_t(me));
        std::vector<std::vector<char>> out;
        if (!c.gatherImpl(mineV.data(), mineV.size(), 0, out)) { allOk = false; why += "gatherImpl false; "; }
        if (me == 0) {
            if (out.size() != size_t(P)) { allOk = false; why += "gatherImpl boyut; "; }
            for (int r = 0; r < P && out.size() == size_t(P); ++r) {
                std::vector<char> e(std::size_t(r) * 1000 + 3);
                fillPattern(e, 500 + std::uint64_t(r));
                if (out[size_t(r)] != e) { allOk = false; why += "gatherImpl içerik r" + std::to_string(r) + "; "; }
            }
        }
    }
    // Native politika üst düzey API üzerinden (Comm kancaları geçersiz kılınmış mı): karışık allreduce, long long, broadcastVec, gatherVec
    {
        if (c.collectivesDeterministic()) { allOk = false; why += "Native'de collectivesDeterministic true; "; }
        std::vector<double> m{double(me) * 1.5, double(me) - 0.25, 1.0, 2.0};
        c.allreduce(m, std::vector<ReduceOp>{ReduceOp::Max, ReduceOp::Min, ReduceOp::Sum, ReduceOp::Sum});
        if (m[0] != 1.5 * (P - 1) || m[1] != -0.25 || m[2] != double(P) || m[3] != 2.0 * P) { allOk = false; why += "Native karışık allreduce; "; }
        if (c.allreduceSum((long long)me * 1000003LL) != 1000003LL * ((long long)P * (P - 1) / 2)) { allOk = false; why += "Native LL; "; }
        std::vector<int> bv;
        if (me == P - 1) bv = {4, 5, 6};
        c.broadcastVec(bv, P - 1);
        if (bv != std::vector<int>{4, 5, 6}) { allOk = false; why += "Native broadcastVec; "; }
        std::vector<double> gm(size_t(me) + 1, double(me));
        auto gv = c.gatherVec(gm, 0);
        if (me == 0)
            for (int r = 0; r < P; ++r)
                if (gv.size() != size_t(P) || gv[size_t(r)] != std::vector<double>(size_t(r) + 1, double(r))) { allOk = false; why += "Native gatherVec; "; break; }
    }
    c.setCollectivePolicy(CollectivePolicy::Portable);
    if (!c.collectivesDeterministic()) { allOk = false; why += "Portable'da collectivesDeterministic false; "; }
    report("Native kancalar (Allreduce/Bcast/Gatherv) + üst düzey API doğru", allOk, why);
}

// ------------------------------------------------------------------------------------------ Z: recv zaman aşımı güvenlik ağı
void testTimeout(int* argc, char*** argv) {
    if (gM->rank() == 0) std::printf("\n== Z: recv zaman aşımı (biten/eksik rank güvenlik ağı)\n");
    MpiOptions o;
    o.recvTimeoutSec = 0.3;
    o.silenceNonRootStdout = false;
    MpiComm c3(argc, argv, o);
    bool ok = true;
    std::string why, msg;
    double dt = 0;
    if (c3.rank() == 0) {
        const double t0 = now();
        try { c3.recv(c3.size() - 1, 99); ok = false; why = "ileti olmadan döndü"; } catch (const Error& e) { msg = e.what(); }
        dt = now() - t0;
        if (msg.find("zaman aşımı") == std::string::npos || dt > 3.0) { ok = false; why += "beklenen zaman aşımı yok (" + msg + ")"; }
    }
    c3.barrier();
    char info[200];
    std::snprintf(info, sizeof info, "(%.2f s: '%s')", dt, msg.substr(0, 110).c_str());
    report("recv zaman aşımı -> Error", ok, why, info);
    c3.finalize();
}

// ------------------------------------------------------------------------------------------ süreç düzeyi senaryolar
int scenarioMain(const std::string& sc) {
    MpiComm& c = *gM;
    const int P = c.size(), me = c.rank();
    if (sc == "stdout") {
        std::printf("RANK %d STDOUT\n", me);
        std::fflush(stdout);
        std::fprintf(stderr, "RANK %d STDERR\n", me);
        c.barrier();
        c.finalize();
        return 0;
    }
    if (sc == "abort") {   // son rank hata atar; diğerleri asla gelmeyecek iletiyi bekler -> MPI_Abort tüm işi bitirmeli
        try {
            if (me == P - 1) {
                std::this_thread::sleep_for(std::chrono::milliseconds(300));
                throw std::runtime_error("son rank kasıtlı hata");
            }
            c.recv(P - 1, 5);
        } catch (const std::exception& e) {
            c.abort(e.what());
        }
        return 0;
    }
    if (sc == "finished") {   // rank 1 normal biter; rank 0 ondan hiç gelmeyecek iletiyi bekler (OSCAR_MPI_RECV_TIMEOUT ile Error)
        try {
            if (me == 0 && P > 1) c.recv(1, 5);
            c.finalize();
        } catch (const std::exception& e) {
            std::fprintf(stderr, "[rank %d] HATA: %s\n", me, e.what());
            c.abort(e.what());
        }
        return 0;
    }
    std::fprintf(stderr, "bilinmeyen senaryo: %s\n", sc.c_str());
    c.abort("bilinmeyen senaryo");
    return 2;
}

}  // namespace

int main(int argc, char** argv) {
    // TCP işçi kipi (rank 0'ın launchLocal'ı bu ikiliyi --worker ile başlatır): MPI BAŞLATILMAZ
    for (int i = 1; i < argc; ++i)
        if (std::string(argv[i]) == "--worker") {
            TcpCli cli;
            std::string err;
            if (!parseTcpCli(argc, argv, cli, err)) { std::fprintf(stderr, "%s\n", err.c_str()); return 2; }
            return workerMain(cli);
        }
    std::string only = "equiv,stress,tags,native,timeout", jsonOut, scenario;
    bool withTcp = true, doBig2g = false;
    int small = 20000;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto next = [&]() -> std::string { return i + 1 < argc ? std::string(argv[++i]) : std::string(); };
        if (a == "--only") only = next();
        else if (a == "--catal") gCatal = next();
        else if (a == "--json") jsonOut = next();
        else if (a == "--scenario") scenario = next();
        else if (a == "--no-tcp") withTcp = false;
        else if (a == "--big2g") doBig2g = true;
        else if (a == "--small") small = std::stoi(next());
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    std::unique_ptr<MpiComm> comm;
    try {
        comm.reset(new MpiComm(&argc, &argv));
    } catch (const std::exception& e) {
        std::fprintf(stderr, "MPI kurulamadı: %s\n", e.what());
        return 6;
    }
    gM = comm.get();
    if (!scenario.empty()) return scenarioMain(scenario);
    const int me = gM->rank();
    if (me == 0) {
        gWork = "/tmp/par_mpi_work_" + std::to_string(getpid());
        fs::create_directories(gWork);
        std::printf("OSCAR İP-8m MPI testleri: %d rank | %s | %s | MPI_TAG_UB %d\n", gM->size(), MpiComm::libraryVersion().c_str(),
                    gM->threadLevelName().c_str(), gM->tagUpperBound());
    }
    auto has = [&](const char* k) { return ("," + only + ",").find(std::string(",") + k + ",") != std::string::npos; };
    try {
        if (has("equiv")) testEquivMpi(withTcp);
        if (has("stress")) testStress(small, doBig2g, &argc, &argv);
        if (has("tags")) testTags();
        if (has("native")) testNative();
        if (has("timeout")) testTimeout(&argc, &argv);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "[rank %d] İSTİSNA: %s\n", me, e.what());
        gM->abort(e.what());
    }
    int rc = 0;
    if (me == 0) {
        std::error_code ec;
        fs::remove_all(gWork, ec);
        std::printf("\nSONUÇ (P=%d): %d geçti, %d başarısız\n", gM->size(), gPass, gFail);
        if (!jsonOut.empty()) {
            std::ofstream f(jsonOut);
            f << "{\"P\":" << gM->size() << ",\"pass\":" << gPass << ",\"fail\":" << gFail << ",\"rows\":[" << gJson.str() << "\n]}\n";
        }
        rc = gFail == 0 ? 0 : 1;
    }
    gM->broadcast(&rc, sizeof rc, 0);
    gM->finalize();
    return rc;
}
