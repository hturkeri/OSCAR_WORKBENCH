// OSCAR Private — İP-8c: başlatıcı + işçi kipi. Ayrıntı: launcher.hpp
#include "parallel/communication/launcher.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sstream>
#include <thread>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <errno.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
#ifdef __linux__
#include <sys/prctl.h>
#endif
extern char** environ;
#endif

namespace oscar {

double monotonicSec() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

// ================================================================================================= komut satırı
std::string tcpUsage() {
    return "TCP kipi:\n"
           "  --tcp --ranks N [--port P] [--launch-grace S]   yerel N işçi süreci başlat (127.0.0.1)\n"
           "  --worker --rank R --size N --master host:port --token T    tek rank (çok düğümde elle/ssh ile)\n"
           "  --worker --rank R --size N --nodes h:p,h:p,...  --token T  düğüm listesi kipi (rank r nodes[r]'de dinler)\n"
           "  --bind ADDR (varsayılan 127.0.0.1; çok düğüm: 0.0.0.0)  --advertise HOST  --connect-timeout S  --dead-after S\n"
           "  sertleştirme: --handshake-timeout S (kimlik öncesi toplam süre, vars. 3)  --max-preauth N (vars. 8)  --max-msg-mb M (vars. 2048)\n"
           "  küme kipi: --comm tcp [--scheduler auto|slurm|pbs|env] [--secret-file F] [--port P] [--comm-check]   (Slurm: srun ile; ayrıntı hpc/OKUBENI.md)\n"
           "  belirteç: --token T ya da ortam değişkeni OSCAR_TOKEN (ps çıktısında görünmesin diye ortam önerilir)\n";
}

bool parseTcpCli(int argc, char** argv, TcpCli& cli, std::string& err) {
    cli = TcpCli();
    bool haveRank = false, haveSize = false;
    auto need = [&](int& i, const char* flag) -> const char* {
        if (i + 1 >= argc) {
            err = std::string(flag) + " için değer gerekli";
            return nullptr;
        }
        return argv[++i];
    };
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        const char* v = nullptr;
        try {
            if (a == "--tcp") cli.launch = true;
            else if (a == "--comm") {
                if (!(v = need(i, "--comm"))) return false;
                if (std::string(v) != "tcp") { err = "--comm yalnız 'tcp' değerini alır (verilen: " + std::string(v) + ")"; return false; }
                cli.cluster = true;
            }
            else if (a == "--scheduler") { if (!(v = need(i, "--scheduler"))) return false; cli.scheduler = v; }
            else if (a == "--secret-file") { if (!(v = need(i, "--secret-file"))) return false; cli.secretFile = v; }
            else if (a == "--comm-check") cli.commCheck = true;
            else if (a == "--worker") cli.worker = true;
            else if (a == "--ranks") { if (!(v = need(i, "--ranks"))) return false; cli.ranks = std::stoi(v); }
            else if (a == "--port") { if (!(v = need(i, "--port"))) return false; cli.port = std::stoi(v); }
            else if (a == "--launch-grace") { if (!(v = need(i, "--launch-grace"))) return false; cli.graceSec = std::stod(v); }
            else if (a == "--rank") { if (!(v = need(i, "--rank"))) return false; cli.opt.rank = std::stoi(v); haveRank = true; cli.rankGiven = true; }
            else if (a == "--size") { if (!(v = need(i, "--size"))) return false; cli.opt.size = std::stoi(v); haveSize = true; cli.sizeGiven = true; }
            else if (a == "--master") { if (!(v = need(i, "--master"))) return false; cli.opt.master = v; }
            else if (a == "--nodes") {
                if (!(v = need(i, "--nodes"))) return false;
                std::stringstream ss(v);
                std::string t;
                while (std::getline(ss, t, ',')) cli.opt.nodes.push_back(t);
            }
            else if (a == "--token") { if (!(v = need(i, "--token"))) return false; cli.opt.token = v; }
            else if (a == "--bind") { if (!(v = need(i, "--bind"))) return false; cli.opt.bind = v; }
            else if (a == "--advertise") { if (!(v = need(i, "--advertise"))) return false; cli.opt.advertise = v; }
            else if (a == "--connect-timeout") { if (!(v = need(i, "--connect-timeout"))) return false; cli.opt.connectTimeoutSec = std::stod(v); }
            else if (a == "--dead-after") { if (!(v = need(i, "--dead-after"))) return false; cli.opt.deadAfterSec = std::stod(v); }
            else if (a == "--handshake-timeout") { if (!(v = need(i, "--handshake-timeout"))) return false; cli.opt.handshakeTimeoutSec = std::stod(v); }
            else if (a == "--max-preauth") { if (!(v = need(i, "--max-preauth"))) return false; cli.opt.maxPreAuth = std::stoi(v); }
            else if (a == "--max-msg-mb") { if (!(v = need(i, "--max-msg-mb"))) return false; cli.opt.maxMsgBytes = static_cast<std::uint64_t>(std::stod(v) * 1048576.0); }
            else cli.rest.push_back(a);
        } catch (const std::exception&) {
            err = "geçersiz sayı: " + a + " " + (v ? v : "");
            return false;
        }
    }
    if (cli.cluster && (cli.launch || cli.worker)) { err = "--comm tcp, --tcp/--worker ile birlikte verilemez"; return false; }
    if (cli.launch && cli.worker) { err = "--tcp ve --worker birlikte verilemez"; return false; }
    if (cli.launch && cli.ranks < 1) { err = "--tcp için --ranks N (N >= 1) gerekli"; return false; }
    if (cli.worker) {
        if (!haveRank || !haveSize) { err = "--worker için --rank ve --size gerekli"; return false; }
        if (cli.opt.rank < 0 || cli.opt.rank >= cli.opt.size) { err = "--rank 0..size-1 aralığında olmalı"; return false; }
        if (cli.opt.size > 1) {
            if (cli.opt.token.empty()) {
                if (const char* e = std::getenv("OSCAR_TOKEN")) cli.opt.token = e;
            }
            if (cli.opt.token.empty()) { err = "belirteç yok: --token T ya da ortam OSCAR_TOKEN"; return false; }
            if (cli.opt.master.empty() && cli.opt.nodes.empty()) { err = "--master host:port ya da --nodes listesi gerekli"; return false; }
        }
    }
    return true;
}

// ================================================================================================= süreç yönetimi
#ifdef _WIN32
namespace {
HANDLE gJob = nullptr;
std::string quoteArg(const std::string& a) {
    if (!a.empty() && a.find_first_of(" \t\"") == std::string::npos) return a;
    std::string r = "\"";
    std::size_t bs = 0;
    for (char c : a) {
        if (c == '\\') { ++bs; continue; }
        if (c == '"') { r.append(bs * 2 + 1, '\\'); r += '"'; bs = 0; continue; }
        r.append(bs, '\\'); bs = 0; r += c;
    }
    r.append(bs * 2, '\\');
    return r + "\"";
}
}  // namespace

std::string selfExePath(const char*) {
    char buf[MAX_PATH * 4];
    const DWORD n = GetModuleFileNameA(nullptr, buf, sizeof(buf));
    return std::string(buf, n);
}

bool spawnProcess(const std::string& exe, const std::vector<std::string>& args,
                  const std::vector<std::pair<std::string, std::string>>& env, ProcHandle& out, std::string& err) {
    if (!gJob) {   // launcher ölürse işçiler de ölsün
        gJob = CreateJobObjectA(nullptr, nullptr);
        if (gJob) {
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION li;
            std::memset(&li, 0, sizeof(li));
            li.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(gJob, JobObjectExtendedLimitInformation, &li, sizeof(li));
        }
    }
    std::string cmd = quoteArg(exe);
    for (auto& a : args) cmd += " " + quoteArg(a);
    for (auto& kv : env) SetEnvironmentVariableA(kv.first.c_str(), kv.second.c_str());
    STARTUPINFOA si;
    std::memset(&si, 0, sizeof(si));
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi;
    std::memset(&pi, 0, sizeof(pi));
    std::vector<char> cl(cmd.begin(), cmd.end());
    cl.push_back('\0');
    const BOOL ok = CreateProcessA(exe.c_str(), cl.data(), nullptr, nullptr, TRUE, 0, nullptr, nullptr, &si, &pi);
    for (auto& kv : env) SetEnvironmentVariableA(kv.first.c_str(), nullptr);
    if (!ok) {
        err = "CreateProcess hatası " + std::to_string(GetLastError()) + ": " + exe;
        return false;
    }
    if (gJob) AssignProcessToJobObject(gJob, pi.hProcess);
    CloseHandle(pi.hThread);
    out.id = static_cast<long long>(pi.dwProcessId);
    out.h = pi.hProcess;
    return true;
}

bool pollProcess(ProcHandle& p, int& exitCode) {
    if (!p.h) return true;
    DWORD c = 0;
    if (!GetExitCodeProcess(static_cast<HANDLE>(p.h), &c)) { exitCode = -1; return true; }
    if (c == STILL_ACTIVE) return false;
    exitCode = static_cast<int>(c);
    CloseHandle(static_cast<HANDLE>(p.h));
    p.h = nullptr;
    return true;
}
void killProcess(ProcHandle& p, bool) { if (p.h) TerminateProcess(static_cast<HANDLE>(p.h), 137); }
bool suspendProcess(ProcHandle&) { return false; }
bool processAlive(const ProcHandle& p) {
    DWORD c = 0;
    return p.h && GetExitCodeProcess(static_cast<HANDLE>(p.h), &c) && c == STILL_ACTIVE;
}
#else
std::string selfExePath(const char* argv0) {
    char buf[4096];
    const ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
    if (n > 0) return std::string(buf, static_cast<std::size_t>(n));
    return argv0 ? argv0 : "";
}

bool spawnProcess(const std::string& exe, const std::vector<std::string>& args,
                  const std::vector<std::pair<std::string, std::string>>& env, ProcHandle& out, std::string& err) {
    std::vector<std::string> argvS;
    argvS.push_back(exe);
    for (auto& a : args) argvS.push_back(a);
    std::vector<char*> argvP;
    for (auto& s : argvS) argvP.push_back(const_cast<char*>(s.c_str()));
    argvP.push_back(nullptr);
    std::vector<std::string> envS;
    for (char** e = environ; e && *e; ++e) {
        bool over = false;
        for (auto& kv : env)
            if (std::strncmp(*e, (kv.first + "=").c_str(), kv.first.size() + 1) == 0) over = true;
        if (!over) envS.push_back(*e);
    }
    for (auto& kv : env) envS.push_back(kv.first + "=" + kv.second);
    std::vector<char*> envP;
    for (auto& s : envS) envP.push_back(const_cast<char*>(s.c_str()));
    envP.push_back(nullptr);
    pid_t pid = 0;
    const int rc = posix_spawn(&pid, exe.c_str(), nullptr, nullptr, argvP.data(), envP.data());
    if (rc != 0) {
        err = std::string("posix_spawn hatası: ") + std::strerror(rc) + ": " + exe;
        return false;
    }
    out.id = pid;
    out.h = nullptr;
    return true;
}

bool pollProcess(ProcHandle& p, int& exitCode) {
    if (p.id < 0) return true;
    int st = 0;
    const pid_t r = waitpid(static_cast<pid_t>(p.id), &st, WNOHANG);
    if (r == 0) return false;
    if (r < 0) { exitCode = -1; p.id = -1; return true; }
    exitCode = WIFEXITED(st) ? WEXITSTATUS(st) : (WIFSIGNALED(st) ? 128 + WTERMSIG(st) : -1);
    p.id = -1;
    return true;
}
void killProcess(ProcHandle& p, bool hard) {
    if (p.id > 0) ::kill(static_cast<pid_t>(p.id), hard ? SIGKILL : SIGTERM);
}
bool suspendProcess(ProcHandle& p) { return p.id > 0 && ::kill(static_cast<pid_t>(p.id), SIGSTOP) == 0; }
bool processAlive(const ProcHandle& p) { return p.id > 0 && ::kill(static_cast<pid_t>(p.id), 0) == 0; }
#endif

// ================================================================================================= başlatıcı
namespace {
int pickFreePort(const std::string& bind) {
    int port = 0;
    net::Socket s = net::listenOn(bind, 0, port);
    net::closeSocket(s);
    return port;
}
}  // namespace

LaunchResult launchLocal(const LaunchSpec& sp) {
    LaunchResult res;
    const std::size_t n = static_cast<std::size_t>(std::max(1, sp.ranks));
    const std::string exe = sp.exe.empty() ? selfExePath() : sp.exe;
    const std::string connectHost = (sp.bind == "0.0.0.0" || sp.bind.empty()) ? "127.0.0.1" : sp.bind;
    for (int attempt = 1; attempt <= 3; ++attempt) {
        res = LaunchResult();
        res.attempts = attempt;
        res.exitCodes.assign(n, -1);
        res.exitSec.assign(n, -1);
        res.forcedKill.assign(n, false);
        res.port = sp.port ? sp.port : pickFreePort(sp.bind);
        const std::string token = sp.token.empty() ? tcpRandomToken() : sp.token;
        std::vector<ProcHandle> pr(n);
        std::vector<bool> done(n, false), spawned(n, false);
        const double t0 = monotonicSec();
        bool spawnFail = false;
        for (std::size_t r = 0; r < n; ++r) {
            std::vector<std::string> a = {"--worker", "--rank", std::to_string(r), "--size", std::to_string(n), "--master",
                                          connectHost + ":" + std::to_string(res.port), "--bind", sp.bind,
                                          "--connect-timeout", std::to_string(sp.connectTimeoutSec), "--dead-after", std::to_string(sp.deadAfterSec)};
            for (auto& w : sp.workerArgs) a.push_back(w);
            const std::string tk = (static_cast<int>(r) == sp.tokenOverrideRank) ? sp.tokenOverride : token;
            std::string err;
            if (!spawnProcess(exe, a, {{"OSCAR_TOKEN", tk}, {"OSCAR_LAUNCHED", "1"}}, pr[r], err)) {
                if (!sp.quiet) std::fprintf(stderr, "[launcher] %s\n", err.c_str());
                spawnFail = true;
                break;
            }
            spawned[r] = true;
        }
        double firstFail = -1;
        bool faultDone = false, portBusy = false;
        if (spawnFail) firstFail = monotonicSec() - sp.graceSec - 1;
        for (;;) {
            const double now = monotonicSec();
            std::size_t nDone = 0;
            for (std::size_t r = 0; r < n; ++r) {
                if (!spawned[r] || done[r]) { if (!spawned[r] || done[r]) ++nDone; continue; }
                int code = 0;
                if (pollProcess(pr[r], code)) {
                    done[r] = true;
                    ++nDone;
                    res.exitCodes[r] = code;
                    res.exitSec[r] = now - t0;
                    if (code != 0 && firstFail < 0) firstFail = now;
                    if (code == kExitPortBusy && r == 0 && !sp.port) portBusy = true;
                }
            }
            if (nDone == n) break;
            if (sp.faultRank >= 0 && !faultDone && now - t0 >= sp.faultAfterSec && static_cast<std::size_t>(sp.faultRank) < n &&
                !done[static_cast<std::size_t>(sp.faultRank)]) {
                faultDone = true;
                res.faultSec = now - t0;
                if (sp.faultStop) suspendProcess(pr[static_cast<std::size_t>(sp.faultRank)]);
                else killProcess(pr[static_cast<std::size_t>(sp.faultRank)], true);
            }
            if (sp.maxSec > 0 && now - t0 > sp.maxSec && firstFail < 0) {
                if (!sp.quiet) std::fprintf(stderr, "[launcher] toplam süre sınırı aşıldı (%.0f s): hepsi öldürülüyor\n", sp.maxSec);
                firstFail = now - sp.graceSec - 1;
                res.rootCode = kExitSetup;
            }
            if (portBusy && attempt < 3) firstFail = now - sp.graceSec - 1;   // port kapılmış: beklemeden yeniden dene
            if (firstFail >= 0 && now - firstFail > sp.graceSec) {
                for (std::size_t r = 0; r < n; ++r)
                    if (spawned[r] && !done[r]) {
                        killProcess(pr[r], true);
                        res.forcedKill[r] = true;
                    }
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        res.totalSec = monotonicSec() - t0;
        res.ok = true;
        for (int c : res.exitCodes)
            if (c != 0) res.ok = false;
        if (!res.ok && res.rootCode == 0) {
            // kök neden: ikincil (kExitAborted) olmayan, en erken çıkan başarısız rank
            double best = 1e300;
            int code = 0;
            for (std::size_t r = 0; r < n; ++r)
                if (res.exitCodes[r] != 0 && res.exitCodes[r] != kExitAborted && res.exitSec[r] < best) {
                    best = res.exitSec[r];
                    code = res.exitCodes[r];
                }
            if (code == 0)
                for (std::size_t r = 0; r < n; ++r)
                    if (res.exitCodes[r] != 0) { code = res.exitCodes[r]; break; }
            res.rootCode = code;
        }
        if (portBusy && attempt < 3) {
            if (!sp.quiet) std::fprintf(stderr, "[launcher] seçilen port %d kapılmış; yeniden deneniyor (%d/3)\n", res.port, attempt);
            continue;
        }
        break;
    }
    return res;
}

int launchSelf(const TcpCli& cli, const char* argv0) {
    LaunchSpec sp;
    sp.exe = selfExePath(argv0);
    sp.ranks = cli.ranks;
    sp.workerArgs = cli.rest;
    sp.bind = cli.opt.bind;
    sp.port = cli.port;
    sp.token = cli.opt.token;
    sp.connectTimeoutSec = cli.opt.connectTimeoutSec;
    sp.deadAfterSec = cli.opt.deadAfterSec;
    sp.graceSec = cli.graceSec;
    const LaunchResult r = launchLocal(sp);
    if (!r.ok) {
        std::fprintf(stderr, "[launcher] BAŞARISIZ: çıkış kodları:");
        for (std::size_t i = 0; i < r.exitCodes.size(); ++i) std::fprintf(stderr, " r%zu=%d", i, r.exitCodes[i]);
        std::fprintf(stderr, " (kök neden kodu %d, %.2f s)\n", r.rootCode, r.totalSec);
        return r.rootCode ? r.rootCode : kExitError;
    }
    return 0;
}

// ================================================================================================= işçi kipi
int runAsWorker(const TcpCli& cli, const std::function<void(Comm&)>& body) {
#if defined(__linux__)
    if (std::getenv("OSCAR_LAUNCHED")) prctl(PR_SET_PDEATHSIG, SIGKILL);   // başlatıcı ölürse işçi de ölsün (artık süreç kalmaz)
#endif
    std::unique_ptr<TcpComm> comm;
    try {
        comm = TcpComm::create(cli.opt);
    } catch (const TcpPortBusyError& e) {
        std::fprintf(stderr, "[rank %d] HATA: %s\n", cli.opt.rank, e.what());
        return kExitPortBusy;
    } catch (const TcpAuthError& e) {
        std::fprintf(stderr, "[rank %d] HATA: %s\n", cli.opt.rank, e.what());
        return kExitAuth;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "[rank %d] HATA: %s\n", cli.opt.rank, e.what());
        return kExitSetup;
    }
    int code = kExitOk;
    try {
        body(*comm);
        comm->finalize();
    } catch (const CommAborted& e) {
        std::fprintf(stderr, "[rank %d] iptal: %s\n", cli.opt.rank, e.what());
        code = kExitAborted;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "[rank %d] HATA: %s\n", cli.opt.rank, e.what());
        comm->abort(e.what());
        code = kExitError;
    } catch (...) {
        comm->abort("bilinmeyen istisna");
        code = kExitError;
    }
    comm.reset();   // yıkıcı: iptal bildirimi gönderilip soketler kapanır, iş parçacıkları katılır
    return code;
}

}  // namespace oscar
