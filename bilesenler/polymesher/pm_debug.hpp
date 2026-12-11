// pm_debug.hpp - full debug report of a polyMesher run (cfg 'debug on|full', command line --debug[=on|full],
// environment PM_DEBUG=on|full|1|2).
//
// What it does (report only: the mesh, the output files and the lines the GUI reads are unchanged):
//   1. turns on the report-only diagnostics of the program before the first stage:
//        on   : diagnostics full + PM_PROF (timer / CPU / memory per timer) + PM_MEM=1 (memory per stage)
//        full : on + PM_DIAG, PM_MEM=2, PM_BLPROF, PM_ORDER_DIAG, PM_BAD_DIAG, PM_YUZEY_TANI, PM_FFDIAG,
//               MIMESH_TET_ZAMAN (the detailed calculation reports of every stage; slower)
//      a switch the user already set in the environment is left as it is.
//   2. copies everything the program prints (stdout and stderr, Gmsh / MiMesh included) unchanged to the console AND
//      to <out>/polyMesher_debug.log, every line prefixed with the elapsed time, the stream and the running stage:
//        [+   12.345s out TET        ] line
//   3. keeps a structured summary <out>/polyMesher_debug.json (schema polyMesher.debug/1): version, command line,
//      cfg text, the switches, a stage timeline (begin / end / skip / fail with seconds and memory), errors,
//      warnings, the RESULT line, line counts per [TAG] and the last lines of every tag, the timer table and the
//      exit state.  It is rewritten at every stage boundary, so a crash leaves the state of the last stage.
// <out> is the directory of the run record (OpenFOAM case, else the Fluent file's directory, else the cfg run
// directory) or 'debugFile <path.log>' (the .json next to it).
// Programs that read the debug files: mcp_servers/polymesher (read_debug_report, diagnose_debug).
#ifndef PM_DEBUG_HPP
#define PM_DEBUG_HPP

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <sstream>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
extern "C" __declspec(dllimport) unsigned long __stdcall GetFileType(void*);
#else
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace pmdbg
{
#ifdef _WIN32
inline int dPipe(int fd[2]) { return _pipe(fd, 1 << 16, _O_BINARY | _O_NOINHERIT); }
inline int dDup(int f) { return _dup(f); }
inline int dDup2(int a, int b) { return _dup2(a, b); }
inline int dClose(int f) { return _close(f); }
inline long dRead(int f, char* b, unsigned n) { return _read(f, b, n); }
inline long dWrite(int f, const char* b, unsigned n) { return _write(f, b, n); }
inline void dSetEnv(const char* k, const char* v) { _putenv_s(k, v); }
// stdout and stderr go to the same place (QProcess MergedChannels, subprocess stderr=STDOUT pass one handle; a console)
inline bool sameSink()
{
    const intptr_t a = _get_osfhandle(1), b = _get_osfhandle(2);
    if (a == -1 || b == -1) return false;
    return a == b || (GetFileType((void*)a) == 2 && GetFileType((void*)b) == 2); // 2: FILE_TYPE_CHAR (console)
}
#else
inline int dPipe(int fd[2]) { return pipe(fd); }
inline int dDup(int f) { return dup(f); }
inline int dDup2(int a, int b) { return dup2(a, b); }
inline int dClose(int f) { return close(f); }
inline long dRead(int f, char* b, unsigned n) { return long(read(f, b, n)); }
inline long dWrite(int f, const char* b, unsigned n) { return long(write(f, b, n)); }
inline void dSetEnv(const char* k, const char* v) { setenv(k, v, 0); }
inline bool sameSink()
{
    struct stat a, b;
    if (fstat(1, &a) != 0 || fstat(2, &b) != 0) return false;
    return a.st_dev == b.st_dev && a.st_ino == b.st_ino;
}
#endif

// "on" / "full" / "off" / "1" / "2" / "0" / "true" ... -> 0 off, 1 on, 2 full; -1: not a level
inline int parseLevel(std::string v)
{
    for (char& c : v) c = char(std::tolower(static_cast<unsigned char>(c)));
    if (v == "full" || v == "tam" || v == "2") return 2;
    if (v == "on" || v == "1" || v == "true" || v == "yes" || v == "acik" || v == "evet") return 1;
    if (v == "off" || v == "0" || v == "false" || v == "no" || v == "kapali" || v == "hayir" || v.empty()) return 0;
    return -1;
}
inline const char* levelName(int l) { return l >= 2 ? "full" : l == 1 ? "on" : "off"; }

inline std::string jsonStr(const std::string& s)
{
    std::string o = "\"";
    for (unsigned char c : s)
    {
        if (c == '"') o += "\\\"";
        else if (c == '\\') o += "\\\\";
        else if (c == '\n') o += "\\n";
        else if (c == '\r') o += "\\r";
        else if (c == '\t') o += "\\t";
        else if (c < 0x20)
        {
            char b[8];
            std::snprintf(b, sizeof b, "\\u%04x", c);
            o += b;
        }
        else o += char(c);
    }
    return o + "\"";
}

// one analysed line (also used by the tests)
struct LineInfo
{
    std::string tag;          // "[TAG]" at the start (after spaces) without the brackets, else ""
    int kind = 0;             // 0 plain, 1 warning, 2 error
    std::string stageEvent;   // begin | end | skip | fail ("" for other lines)
    std::string stage, rest;  // stage name and the text after the event word
    bool result = false;      // "RESULT:" line
};
inline bool icontains(const std::string& s, const char* w)
{
    const size_t n = std::strlen(w);
    if (n == 0 || s.size() < n) return false;
    for (size_t i = 0; i + n <= s.size(); ++i)
    {
        size_t k = 0;
        while (k < n && std::tolower(static_cast<unsigned char>(s[i + k])) == std::tolower(static_cast<unsigned char>(w[k]))) ++k;
        if (k == n) return true;
    }
    return false;
}
inline LineInfo analyse(const std::string& line)
{
    LineInfo r;
    size_t i = 0;
    while (i < line.size() && (line[i] == ' ' || line[i] == '\t')) ++i;
    if (i < line.size() && line[i] == '[')
    {
        const size_t j = line.find(']', i + 1);
        if (j != std::string::npos && j - i - 1 > 0 && j - i - 1 <= 24)
        {
            bool ok = true;
            for (size_t k = i + 1; k < j; ++k)
            {
                const char c = line[k];
                if (!(std::isalnum(static_cast<unsigned char>(c)) || c == '_' || c == '-')) ok = false;
            }
            if (ok) r.tag = line.substr(i + 1, j - i - 1);
        }
    }
    if (r.tag == "STAGE")
    {
        // "[STAGE] NAME begin" | "[STAGE] NAME end 1.234s ..." | "[STAGE] NAME skip why" | "[STAGE] NAME fail why"
        const size_t a = line.find(']') + 1;
        size_t p = line.find_first_not_of(' ', a);
        size_t q = p == std::string::npos ? p : line.find(' ', p);
        if (p != std::string::npos)
        {
            r.stage = line.substr(p, q == std::string::npos ? std::string::npos : q - p);
            if (q != std::string::npos)
            {
                size_t e0 = line.find_first_not_of(' ', q);
                size_t e1 = e0 == std::string::npos ? e0 : line.find(' ', e0);
                if (e0 != std::string::npos)
                {
                    r.stageEvent = line.substr(e0, e1 == std::string::npos ? std::string::npos : e1 - e0);
                    if (e1 != std::string::npos) r.rest = line.substr(line.find_first_not_of(' ', e1) == std::string::npos ? line.size() : line.find_first_not_of(' ', e1));
                }
            }
        }
        if (r.stageEvent != "begin" && r.stageEvent != "end" && r.stageEvent != "skip" && r.stageEvent != "fail") r.stageEvent.clear();
    }
    r.result = line.compare(i, 7, "RESULT:") == 0;
    // errors: the program's "error:" lines, failed stages, an invalid mesh; warnings: Gmsh / MiMesh / own warnings
    if (line.compare(i, 6, "error:") == 0 || line.compare(i, 5, "Error") == 0 || r.stageEvent == "fail" || (r.result && icontains(line, "invalid")) ||
        icontains(line, "HATA:") || icontains(line, "basarisiz"))
        r.kind = 2;
    else if (icontains(line, "warning") || icontains(line, "uyari") || icontains(line, "UYARI") || (r.result && icontains(line, "exceed")))
        r.kind = 1;
    return r;
}

struct StageRec
{
    std::string name, status = "calisiyor", note;
    double t0 = 0, sec = -1, rssMb = -1, peakMb = -1;
};
struct Msg
{
    double t;
    std::string stage, text;
};

struct State
{
    int level = 0;
    bool started = false, finished = false;
    std::string logPath, jsonPath, cfgPath, cfgText, version, cmdline, cwd, state = "calisiyor", crash;
    std::vector<std::string> switches; // "NAME=value (debug|kullanici)"
    std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now();
    std::FILE* log = nullptr;
    std::mutex mu;
    // analysis
    std::string stage;                 // running stage
    std::vector<StageRec> stages;
    std::vector<Msg> errors, warnings; // first 400 of each
    long nErrors = 0, nWarnings = 0, nLines = 0;
    std::string result;
    std::map<std::string, long> tagCount;
    std::map<std::string, std::deque<std::string>> tagLast; // last 30 lines per tag
    std::deque<std::string> lastLines;                      // last 200 lines (crash context)
    std::vector<std::string> timers;                        // JSON objects of the timer table
    int exitCode = -1, pass = 1;
    // tee
    struct Tee
    {
        int target = -1, orig = -1, rd = -1, also = -1; // also: second target on the same pipe (stderr, merged)
        const char* name = "out";
        std::thread th;
    } tee[2];
};
inline State& st()
{
    static State s;
    return s;
}
inline int& requested() // level asked for on the command line / environment (-1: none)
{
    static int r = -1;
    return r;
}
inline bool on() { return st().started; }
inline double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now() - st().t0).count(); }

inline void writeJsonLocked()
{
    State& s = st();
    if (s.jsonPath.empty()) return;
    std::string o = "{\n \"sema\": \"polyMesher.debug/1\",\n";
    o += " \"surum\": " + jsonStr(s.version) + ",\n \"seviye\": " + jsonStr(levelName(s.level)) + ",\n";
    o += " \"durum\": " + jsonStr(s.state) + ",\n \"cikis_kodu\": " + std::to_string(s.exitCode) + ",\n";
    char b[64];
    std::snprintf(b, sizeof b, "%.3f", now());
    o += " \"gecen_s\": " + std::string(b) + ",\n \"gecis\": " + std::to_string(s.pass) + ",\n";
    o += " \"komut\": " + jsonStr(s.cmdline) + ",\n \"calisma_klasoru\": " + jsonStr(s.cwd) + ",\n";
    o += " \"log\": " + jsonStr(s.logPath) + ",\n \"cfg\": {\"yol\": " + jsonStr(s.cfgPath) + ", \"metin\": " + jsonStr(s.cfgText) + "},\n";
    o += " \"anahtarlar\": [";
    for (size_t i = 0; i < s.switches.size(); ++i) o += (i ? ", " : "") + jsonStr(s.switches[i]);
    o += "],\n \"calisan_asama\": " + jsonStr(s.stage) + ",\n \"asamalar\": [\n";
    for (size_t i = 0; i < s.stages.size(); ++i)
    {
        const StageRec& r = s.stages[i];
        char t[160];
        std::snprintf(t, sizeof t, "\"basla_s\": %.3f, \"sure_s\": %.3f, \"bellek_mb\": %.1f, \"tepe_mb\": %.1f", r.t0, r.sec, r.rssMb, r.peakMb);
        o += "  {\"ad\": " + jsonStr(r.name) + ", \"durum\": " + jsonStr(r.status) + ", " + t + ", \"not\": " + jsonStr(r.note) + "}" +
             (i + 1 < s.stages.size() ? ",\n" : "\n");
    }
    o += " ],\n \"sonuc\": " + jsonStr(s.result) + ",\n";
    auto msgs = [&](const char* key, const std::vector<Msg>& v, long n) {
        o += std::string(" \"") + key + "_sayisi\": " + std::to_string(n) + ",\n \"" + key + "\": [";
        for (size_t i = 0; i < v.size(); ++i)
        {
            char t[48];
            std::snprintf(t, sizeof t, "%.3f", v[i].t);
            o += std::string(i ? ",\n  " : "\n  ") + "{\"t\": " + t + ", \"asama\": " + jsonStr(v[i].stage) + ", \"metin\": " + jsonStr(v[i].text) + "}";
        }
        o += "],\n";
    };
    msgs("hatalar", s.errors, s.nErrors);
    msgs("uyarilar", s.warnings, s.nWarnings);
    o += " \"satir_sayisi\": " + std::to_string(s.nLines) + ",\n \"etiketler\": {";
    bool first = true;
    for (auto& [k, n] : s.tagCount) o += std::string(first ? "" : ", ") + jsonStr(k) + ": " + std::to_string(n), first = false;
    o += "},\n \"etiket_son_satirlar\": {";
    first = true;
    for (auto& [k, d] : s.tagLast)
    {
        o += std::string(first ? "\n  " : ",\n  ") + jsonStr(k) + ": [";
        for (size_t i = 0; i < d.size(); ++i) o += (i ? ", " : "") + jsonStr(d[i]);
        o += "]";
        first = false;
    }
    o += "},\n \"zamanlayicilar\": [";
    for (size_t i = 0; i < s.timers.size(); ++i) o += (i ? ",\n  " : "\n  ") + s.timers[i];
    o += "],\n \"son_satirlar\": [";
    if (s.state != "bitti" || s.exitCode != 0)
        for (size_t i = 0; i < s.lastLines.size(); ++i) o += (i ? ",\n  " : "\n  ") + jsonStr(s.lastLines[i]);
    o += "],\n \"cokme\": " + jsonStr(s.crash) + "\n}\n";
    const std::string tmp = s.jsonPath + ".tmp";
    if (std::FILE* f = std::fopen(tmp.c_str(), "wb"))
    {
        std::fwrite(o.data(), 1, o.size(), f);
        std::fclose(f);
        std::error_code ec;
        std::filesystem::rename(tmp, s.jsonPath, ec);
        if (ec) // Windows: the target may be open in a reader for a moment
        {
            std::filesystem::remove(s.jsonPath, ec);
            std::filesystem::rename(tmp, s.jsonPath, ec);
        }
    }
}

// one finished line of a stream (tee thread or a direct note); s.mu held
inline void lineLocked(const char* stream, const std::string& line)
{
    State& s = st();
    const double t = now();
    ++s.nLines;
    const LineInfo L = analyse(line);
    bool snapshot = false;
    if (!L.stageEvent.empty())
    {
        StageRec* r = nullptr;
        for (auto it = s.stages.rbegin(); it != s.stages.rend(); ++it)
            if (it->name == L.stage) { r = &*it; break; }
        if (L.stageEvent == "begin" || !r)
        {
            s.stages.push_back(StageRec{});
            r = &s.stages.back();
            r->name = L.stage, r->t0 = t;
        }
        if (L.stageEvent == "begin") s.stage = L.stage;
        else
        {
            r->status = L.stageEvent == "end" ? "tamam" : L.stageEvent == "skip" ? "atlandi" : "basarisiz";
            r->sec = L.stageEvent == "skip" ? 0 : t - r->t0;
            r->note = L.rest;
            if (L.stageEvent == "end")
            {
                const double sec = std::atof(L.rest.c_str()); // "1.234s ..." (the program's own measure)
                if (sec > 0) r->sec = sec;
            }
            if (s.stage == L.stage) s.stage.clear();
            snapshot = true;
        }
    }
    if (L.tag == "MEM" && line.find("stage=") != std::string::npos) // "[MEM] stage=TET rss=812.3 tepe=901.2"
    {
        const size_t a = line.find("stage=") + 6, e = line.find(' ', a);
        const std::string nm = line.substr(a, e == std::string::npos ? std::string::npos : e - a);
        for (auto it = s.stages.rbegin(); it != s.stages.rend(); ++it)
            if (it->name == nm)
            {
                const size_t pr = line.find("rss="), pt = line.find("tepe=");
                if (pr != std::string::npos) it->rssMb = std::atof(line.c_str() + pr + 4);
                if (pt != std::string::npos) it->peakMb = std::atof(line.c_str() + pt + 5);
                break;
            }
    }
    if (L.result) s.result = line.substr(line.find("RESULT:")), snapshot = true;
    if (L.kind == 2)
    {
        if (s.errors.size() < 400) s.errors.push_back({t, s.stage, line});
        ++s.nErrors;
    }
    else if (L.kind == 1)
    {
        if (s.warnings.size() < 400) s.warnings.push_back({t, s.stage, line});
        ++s.nWarnings;
    }
    if (!L.tag.empty())
    {
        ++s.tagCount[L.tag];
        auto& d = s.tagLast[L.tag];
        d.push_back(line.size() > 600 ? line.substr(0, 600) + " ..." : line);
        if (d.size() > 30) d.pop_front();
    }
    s.lastLines.push_back(line.size() > 600 ? line.substr(0, 600) + " ..." : line);
    if (s.lastLines.size() > 200) s.lastLines.pop_front();
    if (s.log)
    {
        std::fprintf(s.log, "[+%10.3fs %s %-11s] %s\n", t, stream, s.stage.empty() ? "-" : s.stage.c_str(), line.c_str());
        std::fflush(s.log);
    }
    if (snapshot) writeJsonLocked();
}

// a note of the debug layer itself (goes to the debug log only, not to the console)
inline void note(const std::string& text)
{
    State& s = st();
    if (!s.started) return;
    std::lock_guard<std::mutex> g(s.mu);
    lineLocked("dbg", "[DEBUG] " + text);
}

inline void teeLoop(State::Tee* t)
{
    State& s = st();
    std::string part;
    char buf[1 << 15];
    for (;;)
    {
        const long n = dRead(t->rd, buf, sizeof buf);
        if (n <= 0) break;
        // the console first, unchanged (the GUI and the job runners parse it)
        for (long off = 0; off < n;)
        {
            const long w = dWrite(t->orig, buf + off, unsigned(n - off));
            if (w <= 0) break;
            off += w;
        }
        std::lock_guard<std::mutex> g(s.mu);
        for (long i = 0; i < n; ++i)
        {
            const char c = buf[i];
            if (c == '\n')
            {
                if (!part.empty() && part.back() == '\r') part.pop_back();
                lineLocked(t->name, part);
                part.clear();
            }
            else part += c;
        }
    }
    if (!part.empty())
    {
        std::lock_guard<std::mutex> g(s.mu);
        lineLocked(t->name, part);
    }
}

inline void setSwitch(const char* k, const char* v)
{
    State& s = st();
    if (const char* e = std::getenv(k); e && *e)
    {
        s.switches.push_back(std::string(k) + "=" + e + " (kullanici)");
        return;
    }
    dSetEnv(k, v);
    s.switches.push_back(std::string(k) + "=" + v + " (debug)");
}

// Start the report (once per process; a later layerJunctionThinning pass only counts the pass).  Returns false if
// the files cannot be opened (the run goes on without the report).  Must run before the first stage: the program
// reads the diagnostic switches once.
inline bool start(int level, const std::string& logPath, const std::string& cfgPath, const std::string& version, int argc, char** argv)
{
    State& s = st();
    if (s.started)
    {
        std::lock_guard<std::mutex> g(s.mu);
        ++s.pass;
        lineLocked("dbg", "[DEBUG] yeni gecis " + std::to_string(s.pass) + " (layerJunctionThinning)");
        return true;
    }
    if (level <= 0) return false;
    namespace fs = std::filesystem;
    std::error_code ec;
    const fs::path lp(logPath);
    if (lp.has_parent_path()) fs::create_directories(lp.parent_path(), ec);
    s.log = std::fopen(logPath.c_str(), "wb");
    if (!s.log)
    {
        std::printf("[DEBUG] uyari: debug raporu acilamadi: %s (kosu raporsuz devam ediyor)\n", logPath.c_str());
        return false;
    }
    s.level = level, s.logPath = fs::absolute(lp, ec).string();
    s.jsonPath = (fs::path(s.logPath).parent_path() / (fs::path(s.logPath).stem().string() + ".json")).string();
    s.cfgPath = cfgPath, s.version = version, s.cwd = fs::current_path(ec).string();
    for (int i = 0; i < argc; ++i) s.cmdline += (i ? " " : "") + std::string(argv[i]);
    if (std::FILE* f = std::fopen(cfgPath.c_str(), "rb"))
    {
        char b[4096];
        size_t n;
        while ((n = std::fread(b, 1, sizeof b, f)) > 0 && s.cfgText.size() < (1u << 20)) s.cfgText.append(b, n);
        std::fclose(f);
    }
    // report-only diagnostics (the program reads them once, at their first use: after this point)
    setSwitch("PM_PROF", "1");
    setSwitch("PM_MEM", level >= 2 ? "2" : "1");
    if (level >= 2)
        for (const char* k : {"PM_DIAG", "PM_BLPROF", "PM_ORDER_DIAG", "PM_BAD_DIAG", "PM_YUZEY_TANI", "PM_FFDIAG", "MIMESH_TET_ZAMAN"}) setSwitch(k, "1");
    s.started = true;
    std::fprintf(s.log, "# polyMesher v%s debug raporu (seviye %s)\n# komut: %s\n# klasor: %s\n# cfg: %s\n# anahtarlar:", version.c_str(), levelName(level),
                 s.cmdline.c_str(), s.cwd.c_str(), cfgPath.c_str());
    for (auto& w : s.switches) std::fprintf(s.log, " %s", w.c_str());
    std::fprintf(s.log, "\n# satir bicimi: [+gecen_sure akim asama] metin  (akim: out = stdout, err = stderr, dbg = debug katmani)\n");
    {
        std::istringstream cs(s.cfgText);
        std::string l;
        int n = 0;
        while (std::getline(cs, l)) std::fprintf(s.log, "# cfg %4d | %s\n", ++n, l.c_str());
    }
    std::fflush(s.log);
    // console line (also in the log once the tee runs): the GUI / MCP find the report here
    std::fflush(stdout), std::fflush(stderr);
    // tee stdout / stderr
    // stdout and stderr to the same place (the GUI, the job runners, a console): ONE pipe for both, so their lines
    // keep the order in which they were written; otherwise one pipe per stream
    const bool merged = sameSink();
    s.tee[0].target = 1, s.tee[0].name = merged ? "o+e" : "out";
    s.tee[1].target = merged ? -1 : 2, s.tee[1].name = "err";
    for (auto& t : s.tee)
    {
        if (t.target < 0) continue;
        int fd[2];
        if (dPipe(fd) != 0) continue;
        t.orig = dDup(t.target);
        if (t.orig < 0 || dDup2(fd[1], t.target) < 0)
        {
            dClose(fd[0]), dClose(fd[1]);
            if (t.orig >= 0) dClose(t.orig), t.orig = -1;
            continue;
        }
        if (merged && &t == &s.tee[0])
        {
            t.also = dDup(2);
            if (t.also >= 0 && dDup2(fd[1], 2) < 0) dClose(t.also), t.also = -1;
        }
        dClose(fd[1]); // the only write ends are now the target descriptors
        t.rd = fd[0];
        t.th = std::thread(teeLoop, &t);
    }
    std::printf("[DEBUG] tam debug raporu acik (seviye %s): log=%s json=%s\n", levelName(level), s.logPath.c_str(), s.jsonPath.c_str());
    std::fflush(stdout);
    {
        std::lock_guard<std::mutex> g(s.mu);
        writeJsonLocked();
    }
    return true;
}

inline void addTimer(const char* name, double sec, double self, long calls)
{
    State& s = st();
    if (!s.started) return;
    char b[96];
    std::snprintf(b, sizeof b, ", \"sure_s\": %.3f, \"oz_s\": %.3f, \"cagri\": %ld}", sec, self, calls);
    std::lock_guard<std::mutex> g(s.mu);
    s.timers.push_back("{\"ad\": " + jsonStr(name) + b);
}

// End the report: restores stdout / stderr, waits for the tee threads, writes the final summary.  Idempotent.
inline void finish(int rc, const char* how = "bitti")
{
    State& s = st();
    if (!s.started || s.finished) return;
    s.finished = true;
    std::fflush(stdout), std::fflush(stderr);
    for (auto& t : s.tee)
        if (t.orig >= 0)
        {
            dDup2(t.orig, t.target); // closes the pipe's write ends: the thread reads to the end and stops
            dClose(t.orig);
            t.orig = -1;
            if (t.also >= 0) dDup2(t.also, 2), dClose(t.also), t.also = -1;
        }
    for (auto& t : s.tee)
        if (t.th.joinable()) t.th.join();
    for (auto& t : s.tee)
        if (t.rd >= 0) dClose(t.rd), t.rd = -1;
    std::lock_guard<std::mutex> g(s.mu);
    s.exitCode = rc;
    s.state = how;
    if (!s.stage.empty())
        for (auto& r : s.stages)
            if (r.name == s.stage && r.status == "calisiyor") r.status = std::string(how) == "coktu" ? "coktu" : "yarim", r.sec = now() - r.t0;
    if (s.log)
    {
        std::fprintf(s.log, "# son: durum=%s cikis_kodu=%d sure=%.3fs hata=%ld uyari=%ld satir=%ld\n", how, rc, now(), s.nErrors, s.nWarnings, s.nLines);
        std::fclose(s.log);
        s.log = nullptr;
    }
    writeJsonLocked();
}

// Crash path (terminate handler, Windows exception filter): the reason, then finish.  The tee threads still run, so
// the lines printed just before are in the log.
inline void crash(const std::string& why)
{
    State& s = st();
    if (!s.started || s.finished) return;
    {
        std::lock_guard<std::mutex> g(s.mu);
        s.crash = why;
    }
    finish(-1, "coktu");
}

} // namespace pmdbg

#endif
