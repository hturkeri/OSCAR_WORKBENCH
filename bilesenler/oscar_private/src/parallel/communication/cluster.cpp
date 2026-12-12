// OSCAR Private — İP-8c2: HPC küme başlatma yolu. Ayrıntı: cluster.hpp
#include "parallel/communication/cluster.hpp"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>

#ifndef _WIN32
#include <sys/stat.h>
#endif

#ifdef OSCAR_WITH_MPI
#include <cmath>
#include <cstdint>
#include <memory>

#include "parallel/communication/comm_mpi.hpp"
#endif

namespace oscar {

// ================================================================================================= düğüm listesi
namespace {

// üst düzey virgülle böl (köşeli parantez içindeki virgüller korunur)
std::vector<std::string> splitTop(const std::string& s) {
    std::vector<std::string> out;
    std::string cur;
    int depth = 0;
    for (char c : s) {
        if (c == '[') ++depth;
        if (c == ']') --depth;
        if (c == ',' && depth == 0) {
            if (!cur.empty()) out.push_back(cur);
            cur.clear();
        } else cur += c;
    }
    if (!cur.empty()) out.push_back(cur);
    return out;
}

// "n[01-03,7]x[1-2]" -> kartezyen açılım. Hata: boş döner (ok=false)
bool expandToken(const std::string& tok, std::vector<std::string>& out) {
    const std::size_t lb = tok.find('[');
    if (lb == std::string::npos) { out.push_back(tok); return true; }
    const std::size_t rb = tok.find(']', lb);
    if (rb == std::string::npos) return false;
    const std::string pre = tok.substr(0, lb), post = tok.substr(rb + 1);
    std::vector<std::string> tails;
    if (!expandToken(post, tails)) return false;
    std::stringstream ss(tok.substr(lb + 1, rb - lb - 1));
    std::string part;
    std::vector<std::string> mids;
    while (std::getline(ss, part, ',')) {
        if (part.empty()) return false;
        const std::size_t dash = part.find('-');
        const std::string a = dash == std::string::npos ? part : part.substr(0, dash);
        const std::string b = dash == std::string::npos ? part : part.substr(dash + 1);
        if (a.empty() || b.empty() || a.find_first_not_of("0123456789") != std::string::npos || b.find_first_not_of("0123456789") != std::string::npos) return false;
        const long lo = std::strtol(a.c_str(), nullptr, 10), hi = std::strtol(b.c_str(), nullptr, 10);
        if (hi < lo || hi - lo > 100000) return false;
        const std::size_t width = a.size();
        for (long v = lo; v <= hi; ++v) {
            std::string n = std::to_string(v);
            if (n.size() < width && a[0] == '0') n.insert(0, width - n.size(), '0');
            mids.push_back(n);
        }
    }
    for (auto& m : mids)
        for (auto& t : tails) out.push_back(pre + m + t);
    return true;
}

std::string trim(const std::string& s) {
    std::size_t a = 0, b = s.size();
    while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
    while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
    return s.substr(a, b - a);
}

}  // namespace

std::vector<std::string> expandSlurmNodeList(const std::string& list) {
    std::vector<std::string> out;
    for (const std::string& t : splitTop(trim(list))) {
        std::vector<std::string> e;
        if (!expandToken(t, e)) return {};
        out.insert(out.end(), e.begin(), e.end());
    }
    return out;
}

// ================================================================================================= sır dosyası
bool readSecretFile(const std::string& path, std::string& secret, std::string& warn, std::string& err) {
    warn.clear();
    std::ifstream f(path, std::ios::binary);
    if (!f) { err = "sır dosyası açılamadı: " + path; return false; }
    std::stringstream ss;
    ss << f.rdbuf();
    secret = trim(ss.str());
    if (secret.size() < 16) { err = "sır dosyası çok kısa (en az 16, önerilen 64 karakter): " + path + "  (üretmek için: oscar_private --make-secret " + path + ")"; return false; }
#ifndef _WIN32
    struct stat st;
    if (stat(path.c_str(), &st) == 0 && (st.st_mode & 077))
        warn = "sır dosyasının izinleri gevşek (grup/diğer okuyabilir): " + path + " -> chmod 600 önerilir";
#endif
    return true;
}

std::string deriveClusterToken(const std::string& secret, const std::string& jobId) {
    if (jobId.empty()) return secret;
    return toHex(hmacSha256(secret, "OSCAR-TCP-v1|" + jobId));
}

bool writeSecretFile(const std::string& path, std::string& err) {
    {
        std::ifstream ex(path);
        if (ex) { err = "dosya zaten var, dokunulmadı: " + path; return false; }
    }
#ifndef _WIN32
    const mode_t old = umask(077);   // 0600
#endif
    std::ofstream f(path, std::ios::binary);
#ifndef _WIN32
    umask(old);
#endif
    if (!f) { err = "dosya yazılamadı: " + path; return false; }
    f << tcpRandomToken() << "\n";
    f.close();
    if (!f) { err = "dosya yazılamadı: " + path; return false; }
    return true;
}

// ================================================================================================= ortam -> TcpOptions
namespace {

const char* getEnvDefault(const char* k) { return std::getenv(k); }

bool toInt(const char* s, int& v) {
    if (!s || !*s) return false;
    char* e = nullptr;
    const long x = std::strtol(s, &e, 10);
    if (*e != '\0') return false;
    v = static_cast<int>(x);
    return true;
}

}  // namespace

bool configureCluster(TcpCli& cli, std::string& err, ClusterInfo* infoOut, const std::function<const char*(const char*)>& envFn) {
    auto E = [&](const char* k) -> const char* { return envFn ? envFn(k) : getEnvDefault(k); };
    auto S = [&](const char* k) -> std::string { const char* v = E(k); return v ? v : ""; };
    ClusterInfo info;
    std::string sch = cli.scheduler;
    if (sch == "auto") sch = E("SLURM_PROCID") ? "slurm" : (E("PBS_NODEFILE") ? "pbs" : "env");
    if (sch != "slurm" && sch != "pbs" && sch != "env") { err = "--scheduler değeri slurm|pbs|env|auto olmalı (verilen: " + cli.scheduler + ")"; return false; }
    info.scheduler = sch;
    int rank = -1, size = -1;
    std::string masterHost;
    if (sch == "slurm") {
        if (!toInt(E("SLURM_PROCID"), rank)) { err = "Slurm ortamı yok: SLURM_PROCID okunamadı (srun ile başlatın: srun oscar_private ... --comm tcp)"; return false; }
        if (!toInt(E("SLURM_NTASKS"), size) && !toInt(E("SLURM_NPROCS"), size)) { err = "SLURM_NTASKS okunamadı (sbatch --ntasks=N / srun -n N verin)"; return false; }
        std::string nl = S("SLURM_STEP_NODELIST");
        if (nl.empty()) nl = S("SLURM_JOB_NODELIST");
        if (nl.empty()) nl = S("SLURM_NODELIST");
        info.hosts = expandSlurmNodeList(nl);
        if (info.hosts.empty()) { err = "Slurm düğüm listesi okunamadı/çözülemedi: '" + nl + "'"; return false; }
        info.jobId = S("SLURM_JOB_ID");
        masterHost = info.hosts[0];
    } else if (sch == "pbs") {
        const std::string nf = S("PBS_NODEFILE");
        if (nf.empty()) { err = "PBS ortamı yok: PBS_NODEFILE tanımlı değil"; return false; }
        std::ifstream f(nf);
        if (!f) { err = "PBS_NODEFILE açılamadı: " + nf; return false; }
        std::string line;
        int lines = 0;
        while (std::getline(f, line)) {
            line = trim(line);
            if (line.empty()) continue;
            ++lines;
            if (std::find(info.hosts.begin(), info.hosts.end(), line) == info.hosts.end()) info.hosts.push_back(line);
        }
        if (lines == 0) { err = "PBS_NODEFILE boş: " + nf; return false; }
        size = lines;
        if (!toInt(E("PBS_VNODENUM"), rank) && !toInt(E("OSCAR_RANK"), rank)) {
            err = "rank belirlenemedi: PBS_VNODENUM (pbsdsh ile başlatın) ya da OSCAR_RANK gerekli";
            return false;
        }
        info.jobId = S("PBS_JOBID");
        masterHost = info.hosts[0];
    } else {
        if (!toInt(E("OSCAR_RANK"), rank) || !toInt(E("OSCAR_SIZE"), size)) { err = "env kipi: OSCAR_RANK ve OSCAR_SIZE gerekli (ya da --rank/--size)"; return false; }
        info.jobId = S("OSCAR_JOB_ID");
        info.hosts = {};
    }
    if (cli.rankGiven) rank = cli.opt.rank;
    if (cli.sizeGiven) size = cli.opt.size;
    if (size < 1 || rank < 0 || rank >= size) { err = "geçersiz rank/size: rank " + std::to_string(rank) + ", size " + std::to_string(size); return false; }
    cli.opt.rank = rank;
    cli.opt.size = size;
    info.multiNode = info.hosts.size() > 1;

    // master adresi
    if (cli.opt.master.empty() && cli.opt.nodes.empty()) {
        int port = cli.port;
        if (port <= 0 && !toInt(E("OSCAR_PORT"), port)) {
            int jid = 0;
            toInt(info.jobId.c_str(), jid);   // sayısal değilse 0
            port = 20000 + (jid > 0 ? jid % 20000 : 1000);   // iş kimliğinden türet: aynı düğümdeki işler çakışmasın
        }
        if (sch == "env") {
            const std::string m = S("OSCAR_MASTER");
            if (m.empty() && size > 1) { err = "env kipi: OSCAR_MASTER=host:port (ya da --master) gerekli"; return false; }
            cli.opt.master = m;
        } else {
            cli.opt.master = (info.multiNode ? masterHost : std::string("127.0.0.1")) + ":" + std::to_string(port);
        }
    }
    {   // master yerel döngü adresi değilse (çok düğüm) tüm arayüzlerde dinle
        const bool loop = cli.opt.master.rfind("127.0.0.1:", 0) == 0 || cli.opt.master.rfind("localhost:", 0) == 0;
        if (cli.opt.bind == "127.0.0.1" && !loop && cli.opt.nodes.empty()) cli.opt.bind = "0.0.0.0";
    }
    if (cli.opt.advertise.empty() && cli.opt.bind != "127.0.0.1") {
        const std::string nn = S("SLURMD_NODENAME");
        cli.opt.advertise = nn.empty() ? net::hostName() : nn;
    }
    // sır
    if (cli.opt.token.empty() && size > 1) {
        std::string sf = cli.secretFile;
        if (sf.empty()) sf = S("OSCAR_SECRET_FILE");
        if (sf.empty()) { err = "paylaşılan sır dosyası yok: --secret-file F ya da OSCAR_SECRET_FILE (üretmek için: oscar_private --make-secret F)"; return false; }
        std::string secret, warn;
        if (!readSecretFile(sf, secret, warn, err)) return false;
        if (!warn.empty()) std::fprintf(stderr, "[rank %d] UYARI: %s\n", rank, warn.c_str());
        cli.opt.token = deriveClusterToken(secret, info.jobId);
    }
    // çok düğümde ağ gecikmeleri için kurulum süresi cömert olsun (kullanıcı vermediyse)
    if (info.multiNode && cli.opt.connectTimeoutSec == 30) cli.opt.connectTimeoutSec = 120;
    if (infoOut) *infoOut = info;
    return true;
}

// ================================================================================================= öz denetim
void clusterCommCheck(Comm& c) {
    using clk = std::chrono::steady_clock;
    const int P = c.size(), me = c.rank();
    const bool det = c.collectivesDeterministic();
    const auto t0 = clk::now();
    c.barrier();
    // 1) allreduce: binomial ağaç referansıyla (Comm::referenceReduce) bit düzeyinde; karışık Sum/Max/Min tek çağrı; long long
    auto val = [](int r, std::size_t i) { return 0.1 * (r + 1) * (1.0 + static_cast<double>(i)) / 3.0; };
    const std::size_t nV = 64;
    std::vector<std::vector<double>> per(static_cast<std::size_t>(P), std::vector<double>(nV));
    for (int r = 0; r < P; ++r)
        for (std::size_t i = 0; i < nV; ++i) per[static_cast<std::size_t>(r)][i] = val(r, i);
    const std::vector<double> want = Comm::referenceReduce(per, ReduceOp::Sum);
    std::vector<double> v = per[static_cast<std::size_t>(me)];
    c.allreduceSum(v);
    std::vector<double> v2 = per[static_cast<std::size_t>(me)];
    c.allreduceSum(v2);
    std::size_t diffTree = 0;
    for (std::size_t i = 0; i < nV; ++i) diffTree += std::memcmp(&v[i], &want[i], sizeof(double)) != 0;
    const bool repSame = std::memcmp(v.data(), v2.data(), nV * sizeof(double)) == 0;
    if (det && diffTree) throw Error("comm-check: allreduceSum binomial ağaç referansından farklı (" + std::to_string(diffTree) + "/64 eleman)");
    if (det && !repSame) throw Error("comm-check: allreduceSum tekrarlar arası farklı");
    {
        std::vector<double> m{static_cast<double>(me) * 1.5, static_cast<double>(me) - 0.25, 1.0};
        c.allreduce(m, std::vector<ReduceOp>{ReduceOp::Max, ReduceOp::Min, ReduceOp::Sum});
        if (m[0] != 1.5 * (P - 1) || m[1] != -0.25 || m[2] != static_cast<double>(P)) throw Error("comm-check: karışık Sum/Max/Min allreduce hatalı");
        const long long ls = c.allreduceSum(static_cast<long long>(me) * 1000003LL);
        if (ls != 1000003LL * (static_cast<long long>(P) * (P - 1) / 2)) throw Error("comm-check: allreduceSum(long long) hatalı");
    }
    // 2) broadcast
    long long tok = me == P - 1 ? 0x5ca1ab1e12345LL : -1;
    c.broadcast(&tok, sizeof(tok), P - 1);
    if (tok != 0x5ca1ab1e12345LL) throw Error("comm-check: broadcast hatalı");
    // 3) halka: 1 MiB, komşuya gönder / öncekinden al (tamponlu send: kilitlenme yok)
    if (P > 1) {
        std::vector<char> out(1u << 20);
        for (std::size_t i = 0; i < out.size(); ++i) out[i] = static_cast<char>((i * 31 + me * 7) & 0xff);
        c.send((me + 1) % P, 11, out.data(), out.size());
        std::vector<char> in = c.recv((me + P - 1) % P, 11);
        const int from = (me + P - 1) % P;
        bool good = in.size() == out.size();
        for (std::size_t i = 0; good && i < in.size(); ++i) good = in[i] == static_cast<char>((i * 31 + from * 7) & 0xff);
        if (!good) throw Error("comm-check: halka iletisi bozuk");
    }
    // 4) ana bilgisayar adları + gecikme (rank 0 <-> 1 ping-pong)
    char hn[64] = {0};
    std::snprintf(hn, sizeof(hn), "%s", net::hostName().c_str());
    std::vector<char> mine(hn, hn + sizeof(hn));
    auto hosts = c.gatherVec(mine, 0);
    double rtt = 0;
    if (P > 1) {
        const int N = 200;
        c.barrier();
        if (me == 0) {
            const auto a = clk::now();
            char b = 1;
            for (int i = 0; i < N; ++i) { c.send(1, 12, &b, 1); c.recv(1, 13); }
            rtt = std::chrono::duration<double>(clk::now() - a).count() / N;
        } else if (me == 1) {
            char b = 2;
            for (int i = 0; i < N; ++i) { c.recv(0, 12); c.send(0, 13, &b, 1); }
        }
    }
    c.barrier();
    if (me == 0) {
        std::string hs;
        for (int r = 0; r < P; ++r) hs += (r ? "," : "") + std::string(hosts[static_cast<std::size_t>(r)].data());
        if (det)
            std::printf("COMM-CHECK TAMAM: %d rank, allreduce bit düzeyinde binomial ağaç referansıyla aynı (derinlik %d), broadcast+halka(1 MiB) "
                        "doğru, rank0<->1 RTT %.1f us, %.2f s | düğümler: %s\n",
                        P, Comm::treeDepth(P), rtt * 1e6, std::chrono::duration<double>(clk::now() - t0).count(), hs.c_str());
        else
            std::printf("COMM-CHECK TAMAM: %d rank, toplu işlemler YEREL (Native, --reduce mpi): broadcast+halka(1 MiB) doğru, rank0<->1 RTT "
                        "%.1f us, %.2f s | düğümler: %s\n",
                        P, rtt * 1e6, std::chrono::duration<double>(clk::now() - t0).count(), hs.c_str());
        if (!det)
            std::printf("BİLGİ: Native politika: allreduce tekrarlanabilir (%s, aynı P ve kitaplık ayarında) ama binomial ağaçla aynı "
                        "olmayabilir (ağaç referansından farklı eleman %zu/64). Bit-aynılık (D1/D2) yalnız varsayılan --reduce tree'de "
                        "garanti edilir (docs/SOZLESME.md D4).\n",
                        repSame ? "bu koşuda EVET" : "bu koşuda HAYIR", diffTree);
        std::fflush(stdout);
    }
}

// ================================================================================================= giriş noktası
int runOnRankZero(Comm& c, const std::function<int()>& fn) {
    int code = 0;
#ifdef OSCAR_WITH_MPI
    MpiComm* mc = dynamic_cast<MpiComm*>(&c);
#endif
    if (c.rank() == 0) {
        code = fn();
    } else {
#ifdef OSCAR_WITH_MPI
        if (mc) mc->setPoliteWait(true);   // uzun seri bölümde boşta rank'lar CPU yakmasın
#endif
    }
#ifdef OSCAR_WITH_MPI
    CollectivePolicy pol = CollectivePolicy::Portable;
    if (mc) {
        pol = mc->collectivePolicy();
        mc->setCollectivePolicy(CollectivePolicy::Portable);   // bitiş kodu: ağaç yolu (polite recv; MPI_Bcast meşgul bekler)
    }
#endif
    c.broadcast(&code, sizeof(code), 0);   // rank 0 bitinceye dek bekle; rank 0 çökerse iptal yayılır (CommAborted)
#ifdef OSCAR_WITH_MPI
    if (mc) {
        mc->setCollectivePolicy(pol);
        mc->setPoliteWait(false);
    }
#endif
    return code;
}

int runClusterMain(TcpCli& cli, const char* argv0, const ClusterBody& body) {
    std::string err;
    ClusterInfo info;
    if (!configureCluster(cli, err, &info)) {
        std::fprintf(stderr, "HATA: %s\n", err.c_str());
        return kExitUsage;
    }
    if (cli.opt.rank == 0) {
        std::printf("OSCAR küme kipi: %s, %d rank, master %s%s, bind %s\n", info.scheduler.c_str(), cli.opt.size,
                    cli.opt.master.empty() ? "-" : cli.opt.master.c_str(), info.multiNode ? " (çok düğüm)" : "", cli.opt.bind.c_str());
        std::fflush(stdout);
    }
    int solverCode = 0;
    const int rc = runAsWorker(cli, [&](Comm& c) {
        if (cli.commCheck) clusterCommCheck(c);
        const bool haveCase = !cli.rest.empty();
        if (cli.commCheck && !haveCase) return;
        std::vector<std::string> args;
        args.push_back(argv0 ? argv0 : "oscar_private");
        for (auto& a : cli.rest) args.push_back(a);
        int code = body(c, args);
        c.broadcast(&code, sizeof(code), 0);   // tüm rank'larda rank 0'ın kodu
        solverCode = code;
    });
    return rc != 0 ? rc : solverCode;
}

// ================================================================================================= İP-8m: MPI kipi
#ifdef OSCAR_WITH_MPI
namespace {

std::uint64_t fnvBytes(const void* p, std::size_t n) {
    std::uint64_t h = 1469598103934665603ULL;
    const unsigned char* b = static_cast<const unsigned char*>(p);
    for (std::size_t i = 0; i < n; ++i) { h ^= b[i]; h *= 1099511628211ULL; }
    return h;
}

// Tanı (yalnız --comm-check): MPI_Allreduce'un sabit P'de tekrar edilebilirliği ve binomial ağaç referansıyla ilişkisi.
// Varsayılan (--reduce tree) toplu işlemler bu yolu KULLANMAZ (ağaç, bit-aynı); --reduce mpi ile Native politika seçilir.
void mpiNativeAllreduceReport(MpiComm& c) {
    const int P = c.size(), me = c.rank();
    const std::size_t N = 4096;
    auto val = [](int r, std::size_t i) {   // geniş dinamik aralık: toplama sırası bitleri değiştirir
        const double s = ((i * 2654435761u + static_cast<std::size_t>(r) * 40503u) % 1000) / 999.0 - 0.5;
        return s * std::pow(10.0, static_cast<double>((i + static_cast<std::size_t>(r) * 7) % 25) - 12.0);
    };
    std::vector<double> mine(N);
    std::vector<std::vector<double>> per(static_cast<std::size_t>(P), std::vector<double>(N));
    for (int r = 0; r < P; ++r)
        for (std::size_t i = 0; i < N; ++i) per[static_cast<std::size_t>(r)][i] = val(r, i);
    mine = per[static_cast<std::size_t>(me)];
    const std::vector<double> tree = Comm::referenceReduce(per, ReduceOp::Sum);
    const int reps = 20;
    std::vector<double> first;
    int sameReps = 0;
    for (int k = 0; k < reps; ++k) {
        std::vector<double> v = mine;
        c.nativeAllreduce(v.data(), N, ReduceOp::Sum);
        if (k == 0) first = v;
        sameReps += std::memcmp(v.data(), first.data(), N * sizeof(double)) == 0;
    }
    std::size_t diffTree = 0;
    for (std::size_t i = 0; i < N; ++i) diffTree += std::memcmp(&first[i], &tree[i], sizeof(double)) != 0;
    const unsigned long long h = fnvBytes(first.data(), N * sizeof(double));
    auto hs = c.gather(h, 0);
    auto rs = c.gather(sameReps, 0);
    if (me == 0) {
        bool ranksSame = true, repsAll = true;
        for (int r = 0; r < P; ++r) {
            ranksSame = ranksSame && hs[static_cast<std::size_t>(r)] == hs[0];
            repsAll = repsAll && rs[static_cast<std::size_t>(r)] == reps;
        }
        std::printf("MPI-ALLREDUCE BULGUSU (P=%d, %zu double, %d tekrar): tekrarlar arası aynı bit %s, rank'lar arası aynı bit %s, "
                    "binomial ağaç referansından farklı eleman %zu/%zu. Toplu işlem politikası: %s.\n",
                    P, N, reps, repsAll ? "EVET" : "HAYIR", ranksSame ? "EVET" : "HAYIR", diffTree, N,
                    c.collectivesDeterministic() ? "ağaç (--reduce tree, bit-aynı)" : "YEREL MPI (--reduce mpi, garanti yok)");
        std::fflush(stdout);
    }
}

}  // namespace
#endif

int runMpiClusterMain(int argc, char** argv, const ClusterBody& body) {
    static const char* const tcpOnly[] = {"--tcp", "--worker", "--ranks", "--port", "--launch-grace", "--scheduler",
                                          "--secret-file", "--rank", "--size", "--master", "--nodes", "--token", "--bind",
                                          "--advertise", "--connect-timeout", "--dead-after", "--handshake-timeout",
                                          "--max-preauth", "--max-msg-mb"};
    bool commCheck = false, nativeReduce = false;
    std::vector<std::string> rest;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--comm") {
            if (i + 1 >= argc) { std::fprintf(stderr, "HATA: --comm için değer gerekli (tcp|mpi)\n"); return kExitUsage; }
            const std::string v = argv[++i];
            if (v != "mpi") { std::fprintf(stderr, "HATA: --comm mpi ile --comm %s birlikte verilemez\n", v.c_str()); return kExitUsage; }
            continue;
        }
        if (a == "--comm-check") { commCheck = true; continue; }
        if (a == "--reduce") {   // İP-8k1: tree (varsayılan, binomial ağaç, bit-aynı) | mpi (yerel MPI toplu işlemleri, D4)
            if (i + 1 >= argc) { std::fprintf(stderr, "HATA: --reduce için değer gerekli (tree|mpi)\n"); return kExitUsage; }
            const std::string v = argv[++i];
            if (v == "mpi") nativeReduce = true;
            else if (v == "tree") nativeReduce = false;
            else { std::fprintf(stderr, "HATA: --reduce değeri '%s' geçersiz (tree|mpi)\n", v.c_str()); return kExitUsage; }
            continue;
        }
        for (const char* t : tcpOnly)
            if (a == t) {
                std::fprintf(stderr, "HATA: %s yalnız --comm tcp kipinde geçerli (MPI kipinde rank/size/taşıma MPI'dan gelir)\n", a.c_str());
                return kExitUsage;
            }
        rest.push_back(a);
    }
#ifndef OSCAR_WITH_MPI
    (void)body;
    (void)commCheck;
    (void)nativeReduce;
    std::fprintf(stderr, "HATA: bu ikili MPI desteği olmadan derlendi; --comm mpi kullanılamaz. Kümede 'bash derle_mpi.sh' ile derleyin "
                         "(kümenin kendi MPI'ı, mpicxx) ya da --comm tcp kullanın (hpc/OKUBENI.md).\n");
    return kExitUsage;
#else
    std::unique_ptr<MpiComm> comm;
    try {
        comm.reset(new MpiComm(&argc, &argv));
    } catch (const std::exception& e) {
        std::fprintf(stderr, "HATA: MPI kurulamadı: %s\n", e.what());
        return kExitSetup;
    }
    const int me = comm->rank(), P = comm->size();
    if (nativeReduce) comm->setCollectivePolicy(CollectivePolicy::Native);
    if (me == 0) {
        std::printf("OSCAR küme kipi: mpi, %d rank | %s | iş parçacığı düzeyi %s | MPI_TAG_UB %d | toplu işlemler: %s\n", P,
                    MpiComm::libraryVersion().c_str(), comm->threadLevelName().c_str(), comm->tagUpperBound(),
                    nativeReduce ? "YEREL MPI (--reduce mpi; tekrarlanabilir olabilir, ağaçla bit-aynı garanti YOK)"
                                 : "binomial ağaç (bit-aynı)");
        std::fflush(stdout);
    }
    int solverCode = 0;
    try {
        if (commCheck) {
            clusterCommCheck(*comm);
            mpiNativeAllreduceReport(*comm);
        }
        if (!(commCheck && rest.empty())) {
            std::vector<std::string> args;
            args.push_back(argv[0] ? argv[0] : "oscar_private");
            for (auto& a : rest) args.push_back(a);
            int code = body(*comm, args);
            const CollectivePolicy pol = comm->collectivePolicy();
            comm->setCollectivePolicy(CollectivePolicy::Portable);   // bitiş kodu: ağaç yolu
            comm->broadcast(&code, sizeof(code), 0);
            comm->setCollectivePolicy(pol);
            solverCode = code;
        }
        comm->finalize();
    } catch (const std::exception& e) {
        std::fprintf(stderr, "[rank %d] HATA: %s\n", me, e.what());
        comm->abort(e.what());   // MPI_Abort: tüm iş sonlanır (dönmez)
    }
    return solverCode;
#endif
}

}  // namespace oscar
