// PersistCAD model — External feature support (generator process, cache, STEP import). See pc/External.h.
// No Qt here: the process is started with the OS API (POSIX fork/exec, Windows CreateProcessW).
#include "pc/External.h"
#include "pc/Expression.h"

#include <BRepBuilderAPI_Copy.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_Failure.hxx>

#include <nlohmann/json.hpp>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <locale>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <thread>

#ifdef _WIN32
#include <windows.h>
#else
#include <cerrno>
#include <csignal>
#include <cstring>
#include <fcntl.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#endif

namespace fs = std::filesystem;
using nlohmann::json;

namespace pc::model::external {

namespace {

std::mutex gMutex;
std::function<void(const Progress&)> gProgress;
int gRuns = 0;

struct StepEntry {
  std::uintmax_t size = 0;
  long long mtime = 0;
  TopoDS_Shape shape;
};
std::map<std::string, StepEntry> gStepCache;

fs::path u8(const std::string& s) { return fs::u8path(s); }
std::string str(const fs::path& p) { return p.u8string(); }

std::string trim(const std::string& s) {
  size_t a = s.find_first_not_of(" \t\r\n");
  if (a == std::string::npos) return {};
  size_t b = s.find_last_not_of(" \t\r\n");
  return s.substr(a, b - a + 1);
}

std::vector<std::string> splitList(const std::string& s) {
  std::vector<std::string> out;
  std::string cur;
  std::istringstream is(s);
  while (std::getline(is, cur, ',')) {
    cur = trim(cur);
    if (!cur.empty()) out.push_back(cur);
  }
  return out;
}

long long mtimeOf(const fs::path& p) {
  std::error_code ec;
  auto t = fs::last_write_time(p, ec);
  return ec ? 0 : (long long)t.time_since_epoch().count();
}

std::string tailOf(const std::string& path, size_t n = 700) {
  std::ifstream in(u8(path), std::ios::binary);
  if (!in) return {};
  std::string s((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  if (s.size() > n) s = "…" + s.substr(s.size() - n);
  return trim(s);
}

void removeQuiet(const std::string& p) {
  std::error_code ec;
  fs::remove(u8(p), ec);
}

void notify(const Progress& p) {
  std::function<void(const Progress&)> cb;
  {
    std::lock_guard<std::mutex> lk(gMutex);
    cb = gProgress;
  }
  if (cb) {
    try { cb(p); } catch (...) {}
  }
}

std::vector<std::string> stringList(const json& j, const char* key) {
  std::vector<std::string> out;
  auto it = j.find(key);
  if (it == j.end() || !it->is_array()) return out;
  for (const auto& e : *it) out.push_back(e.is_string() ? e.get<std::string>() : e.dump());
  return out;
}

void readSide(Generated& g) {
  std::ifstream in(u8(g.jsonPath), std::ios::binary);
  if (!in) throw std::runtime_error("üretici yan dosyası okunamadı: " + g.jsonPath);
  json j;
  try {
    in >> j;
  } catch (const std::exception& e) {
    throw std::runtime_error("üretici yan dosyası geçersiz JSON (" + g.jsonPath + "): " + e.what());
  }
  if (!j.is_object()) throw std::runtime_error("üretici yan dosyası bir JSON nesnesi değil: " + g.jsonPath);
  auto ok = j.find("ok");
  g.ok = ok != j.end() && ok->is_boolean() && ok->get<bool>();
  g.errors = stringList(j, "errors");
  g.warnings = stringList(j, "warnings");
  g.faces = stringList(j, "faces");
}

#ifdef _WIN32
// UTF-8 <-> UTF-16. winnls.h'e (MultiByteToWideChar) dayanmaz: OCCT başlıkları windows.h'i NONLS ile
// önceden içerebiliyor ve o durumda bu işlevler bildirilmemiş kalıyor. std::filesystem dönüşümü aynı işi yapar.
std::wstring widen(const std::string& s) {
  if (s.empty()) return {};
  return std::filesystem::u8path(s).wstring();
}
std::string narrow(const std::wstring& w) {
  if (w.empty()) return {};
  return std::filesystem::path(w).u8string();
}
// MSVCRT / CommandLineToArgvW quoting rules.
void appendQuoted(std::wstring& cmd, const std::wstring& arg) {
  if (!arg.empty() && arg.find_first_of(L" \t\n\v\"") == std::wstring::npos) {
    cmd += arg;
    return;
  }
  cmd += L'"';
  for (auto it = arg.begin();; ++it) {
    size_t bs = 0;
    while (it != arg.end() && *it == L'\\') { ++it; ++bs; }
    if (it == arg.end()) { cmd.append(bs * 2, L'\\'); break; }
    if (*it == L'"') { cmd.append(bs * 2 + 1, L'\\'); cmd += L'"'; }
    else { cmd.append(bs, L'\\'); cmd += *it; }
  }
  cmd += L'"';
}
std::string lastErrorText() {
  DWORD e = GetLastError();
  wchar_t* buf = nullptr;
  FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, nullptr, e,
                 0, (LPWSTR)&buf, 0, nullptr);
  std::string s = buf ? trim(narrow(buf)) : std::string();
  if (buf) LocalFree(buf);
  return "hata " + std::to_string((unsigned long)e) + (s.empty() ? "" : ": " + s);
}
#endif

} // namespace

// ------------------------------------------------------------------------------------------------ process
ProcessResult runProcess(const std::vector<std::string>& argv, const std::string& cwd, double timeoutSec,
                         const std::string& logPath) {
  ProcessResult r;
  if (argv.empty()) {
    r.error = "boş komut";
    return r;
  }
  {
    std::lock_guard<std::mutex> lk(gMutex);
    ++gRuns;
  }
  if (!(timeoutSec > 0)) timeoutSec = 1e9;
#ifdef _WIN32
  std::wstring cmd;
  for (size_t i = 0; i < argv.size(); ++i) {
    if (i) cmd += L' ';
    appendQuoted(cmd, widen(argv[i]));
  }
  SECURITY_ATTRIBUTES sa{sizeof(sa), nullptr, TRUE};
  HANDLE hLog = INVALID_HANDLE_VALUE;
  if (!logPath.empty())
    hLog = CreateFileW(widen(logPath).c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, OPEN_ALWAYS,
                       FILE_ATTRIBUTE_NORMAL, nullptr);
  HANDLE hNul = CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, OPEN_EXISTING,
                            FILE_ATTRIBUTE_NORMAL, nullptr);
  STARTUPINFOW si{};
  si.cb = sizeof(si);
  si.dwFlags = STARTF_USESTDHANDLES;
  si.hStdInput = hNul;
  si.hStdOutput = hLog != INVALID_HANDLE_VALUE ? hLog : hNul;
  si.hStdError = si.hStdOutput;
  PROCESS_INFORMATION pi{};
  const std::wstring wcwd = widen(cwd);
  // the job object kills the generator's own children (python -> subprocesses) on a timeout
  HANDLE job = CreateJobObjectW(nullptr, nullptr);
  if (job) {
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION li{};
    li.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    SetInformationJobObject(job, JobObjectExtendedLimitInformation, &li, sizeof(li));
  }
  BOOL ok = CreateProcessW(nullptr, cmd.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW | CREATE_SUSPENDED, nullptr,
                           wcwd.empty() ? nullptr : wcwd.c_str(), &si, &pi);
  if (!ok) {
    r.error = "'" + argv[0] + "' başlatılamadı (" + lastErrorText() + ")";
  } else {
    r.started = true;
    if (job) AssignProcessToJobObject(job, pi.hProcess);
    ResumeThread(pi.hThread);
    const double ms = std::min(timeoutSec * 1000.0, 4.0e9);
    DWORD w = WaitForSingleObject(pi.hProcess, (DWORD)ms);
    if (w == WAIT_TIMEOUT) {
      r.timedOut = true;
      if (job) TerminateJobObject(job, 1);
      TerminateProcess(pi.hProcess, 1);
      WaitForSingleObject(pi.hProcess, 5000);
    }
    DWORD code = 1;
    GetExitCodeProcess(pi.hProcess, &code);
    r.exitCode = (int)code;
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
  }
  if (job) CloseHandle(job);
  if (hLog != INVALID_HANDLE_VALUE) CloseHandle(hLog);
  if (hNul != INVALID_HANDLE_VALUE) CloseHandle(hNul);
  return r;
#else
  std::vector<std::string> args = argv;
  std::vector<char*> cargs;
  for (auto& s : args) cargs.push_back(s.data());
  cargs.push_back(nullptr);
  int logfd = -1;
  if (!logPath.empty()) logfd = ::open(logPath.c_str(), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
  int nullfd = ::open("/dev/null", O_RDWR | O_CLOEXEC);
  int pfd[2] = {-1, -1};   // exec-error pipe (closed by a successful exec)
  if (::pipe(pfd) != 0) {
    r.error = std::string("pipe: ") + std::strerror(errno);
    if (logfd >= 0) ::close(logfd);
    if (nullfd >= 0) ::close(nullfd);
    return r;
  }
  ::fcntl(pfd[0], F_SETFD, FD_CLOEXEC);
  ::fcntl(pfd[1], F_SETFD, FD_CLOEXEC);
  const char* wd = cwd.empty() ? nullptr : cwd.c_str();
  pid_t pid = ::fork();
  if (pid == 0) {   // child: async-signal-safe calls only
    ::setpgid(0, 0);
    int err = 0;
    if (wd && ::chdir(wd) != 0) err = errno;
    if (!err) {
      if (nullfd >= 0) ::dup2(nullfd, 0);
      const int out = logfd >= 0 ? logfd : nullfd;
      if (out >= 0) { ::dup2(out, 1); ::dup2(out, 2); }
      ::execvp(cargs[0], cargs.data());
      err = errno;
    }
    const int tag[2] = {wd && err && ::access(wd, F_OK) != 0 ? 1 : 0, err};
    ssize_t n = ::write(pfd[1], tag, sizeof(tag));
    (void)n;
    ::_exit(127);
  }
  ::close(pfd[1]);
  if (logfd >= 0) ::close(logfd);
  if (nullfd >= 0) ::close(nullfd);
  if (pid < 0) {
    r.error = std::string("fork: ") + std::strerror(errno);
    ::close(pfd[0]);
    return r;
  }
  int tag[2] = {0, 0};
  ssize_t n;
  do { n = ::read(pfd[0], tag, sizeof(tag)); } while (n < 0 && errno == EINTR);
  ::close(pfd[0]);
  int status = 0;
  if (n == (ssize_t)sizeof(tag)) {   // chdir / exec failed
    ::waitpid(pid, &status, 0);
    r.error = tag[0] ? "çalışma klasörü yok: " + cwd
                     : "'" + argv[0] + "' çalıştırılamadı (" + std::strerror(tag[1]) + ")";
    return r;
  }
  r.started = true;
  const auto t0 = std::chrono::steady_clock::now();
  for (;;) {
    pid_t w = ::waitpid(pid, &status, WNOHANG);
    if (w == pid) break;
    if (w < 0 && errno != EINTR) {   // e.g. reaped by someone else's SIGCHLD handler
      status = 0;
      break;
    }
    const double el = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    if (el > timeoutSec) {
      r.timedOut = true;
      ::kill(-pid, SIGKILL);
      ::kill(pid, SIGKILL);
      ::waitpid(pid, &status, 0);
      break;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(el < 1.0 ? 5 : 20));
  }
  if (WIFEXITED(status)) r.exitCode = WEXITSTATUS(status);
  else if (WIFSIGNALED(status)) r.exitCode = 128 + WTERMSIG(status);
  return r;
#endif
}

// ------------------------------------------------------------------------------------------------ spec / key
Spec parseSpec(const Feature& f, const ParamValues& values) {
  Spec s;
  const std::string gen = trim(f.prop("generator"));
  if (gen.empty()) throw std::runtime_error("'generator' (üretici komutu) belirtilmemiş");
  json j;
  try {
    j = json::parse(gen);
  } catch (const std::exception&) {
    throw std::runtime_error("'generator' bir JSON dizi metni olmalı, ör. [\"python\", \"-m\", \"designloop\", \"cad-build\"]");
  }
  if (!j.is_array() || j.empty()) throw std::runtime_error("'generator' boş olmayan bir JSON dizisi olmalı");
  for (const auto& e : j) {
    if (!e.is_string()) throw std::runtime_error("'generator' dizisinin tüm ögeleri metin olmalı");
    s.argv.push_back(e.get<std::string>());
  }
  s.cwd = trim(f.prop("cwd"));
  s.params = splitList(f.prop("params"));
  s.bodyName = trim(f.prop("bodyName"));
  if (s.bodyName.empty()) s.bodyName = f.id;
  const std::string to = trim(f.prop("timeout"));
  if (!to.empty()) {
    try {
      s.timeout = evalWith(to, values);
    } catch (const std::exception& e) {
      throw std::runtime_error("'timeout' ifadesi değerlendirilemedi (" + to + "): " + e.what());
    }
  }
  fs::path cd = u8(trim(f.prop("cacheDir")));
  if (cd.empty()) cd = fs::temp_directory_path() / "persistcad_external" / fs::u8path(f.id);
  if (cd.is_relative()) cd = (s.cwd.empty() ? fs::current_path() : u8(s.cwd)) / cd;
  s.cacheDir = str(cd.lexically_normal());
  return s;
}

std::map<std::string, double> inputValues(const Spec& s, const ParamValues& values) {
  std::map<std::string, double> out;
  std::vector<std::string> missing;
  for (const auto& n : s.params) {
    auto it = values.find(n);
    if (it == values.end()) missing.push_back(n);
    else out[n] = it->second;
  }
  if (!missing.empty()) {
    std::string m;
    for (const auto& n : missing) m += (m.empty() ? "" : ", ") + n;
    throw std::runtime_error("parametre tablosunda olmayan parametre(ler): " + m);
  }
  return out;
}

std::string cacheKey(const std::map<std::string, double>& values) {
  std::ostringstream os;
  os.imbue(std::locale::classic());
  os.precision(12);
  for (const auto& [n, v] : values) os << n << '=' << v << '\n';   // std::map: sorted by name
  const std::string t = os.str();
  std::uint64_t h = 1469598103934665603ull;   // FNV-1a 64
  for (unsigned char ch : t) {
    h ^= ch;
    h *= 1099511628211ull;
  }
  char buf[17];
  std::snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)h);
  return buf;
}

// ------------------------------------------------------------------------------------------------ generate
Generated generate(const std::string& featureId, const Spec& s, const ParamValues& values, bool force) {
  Generated g;
  const auto in = inputValues(s, values);
  g.key = cacheKey(in);
  const fs::path dir = u8(s.cacheDir);
  std::error_code ec;
  fs::create_directories(dir, ec);
  if (!fs::is_directory(dir)) throw std::runtime_error("önbellek klasörü oluşturulamadı: " + s.cacheDir);
  g.inPath = str(dir / (g.key + ".in.json"));
  g.stepPath = str(dir / (g.key + ".step"));
  g.jsonPath = str(dir / (g.key + ".json"));
  g.logPath = str(dir / (g.key + ".log"));
  if (!force && fs::exists(u8(g.stepPath)) && fs::exists(u8(g.jsonPath))) {
    g.cached = true;
    readSide(g);
    return g;
  }
  removeQuiet(g.stepPath);
  removeQuiet(g.jsonPath);
  removeQuiet(g.logPath);
  {
    json j;
    j["values"] = json::object();
    for (const auto& [n, v] : in) j["values"][n] = v;
    const std::string tmp = g.inPath + ".tmp";
    {
      std::ofstream o(u8(tmp), std::ios::binary | std::ios::trunc);
      if (!o) throw std::runtime_error("girdi dosyası yazılamadı: " + g.inPath);
      o << j.dump(1) << "\n";
    }
    fs::rename(u8(tmp), u8(g.inPath), ec);
    if (ec) throw std::runtime_error("girdi dosyası yazılamadı: " + g.inPath + " (" + ec.message() + ")");
  }
  std::vector<std::string> argv = s.argv;
  argv.insert(argv.end(), {"--in", g.inPath, "--out", g.stepPath});
  Progress p;
  p.featureId = featureId;
  p.started = true;
  notify(p);
  const auto t0 = std::chrono::steady_clock::now();
  ProcessResult pr = runProcess(argv, s.cwd, s.timeout, g.logPath);
  g.seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  p.started = false;
  p.ok = pr.started && !pr.timedOut && pr.exitCode == 0;
  p.seconds = g.seconds;
  notify(p);
  if (!pr.started) throw std::runtime_error("üretici başlatılamadı: " + pr.error);
  if (pr.timedOut) {
    removeQuiet(g.stepPath);
    removeQuiet(g.jsonPath);
    char b[64];
    std::snprintf(b, sizeof(b), "%g", s.timeout);
    throw std::runtime_error(std::string("üretici zaman aşımına uğradı (") + b + " s); günlük: " + g.logPath);
  }
  if (!fs::exists(u8(g.jsonPath))) {
    const std::string tail = tailOf(g.logPath);
    removeQuiet(g.stepPath);
    throw std::runtime_error("üretici yan dosyayı (" + g.key + ".json) yazmadı, çıkış kodu " + std::to_string(pr.exitCode) +
                             (tail.empty() ? std::string() : "; çıktı: " + tail));
  }
  try {
    readSide(g);
  } catch (...) {
    removeQuiet(g.jsonPath);   // never keep an unreadable side file as a cache entry
    throw;
  }
  if (pr.exitCode != 0 && g.ok) g.warnings.push_back("üretici çıkış kodu " + std::to_string(pr.exitCode));
  return g;
}

// ------------------------------------------------------------------------------------------------ STEP
TopoDS_Shape readStep(const std::string& path) {
  const fs::path p = u8(path);
  std::error_code ec;
  const auto size = fs::file_size(p, ec);
  if (ec) throw std::runtime_error("STEP dosyası yok: " + path);
  const long long mt = mtimeOf(p);
  TopoDS_Shape shape;
  {
    std::lock_guard<std::mutex> lk(gMutex);
    auto it = gStepCache.find(path);
    if (it != gStepCache.end() && it->second.size == size && it->second.mtime == mt) shape = it->second.shape;
  }
  if (shape.IsNull()) {
    try {
      STEPControl_Reader rd;
      if (rd.ReadFile(path.c_str()) != IFSelect_RetDone) throw std::runtime_error("STEP dosyası okunamadı: " + path);
      if (rd.TransferRoots() <= 0) throw std::runtime_error("STEP dosyasında aktarılabilir şekil yok: " + path);
      shape = rd.OneShape();
    } catch (const Standard_Failure& e) {
      throw std::runtime_error("STEP okuma hatası (" + path + "): " + (e.GetMessageString() ? e.GetMessageString() : "OCCT"));
    }
    if (shape.IsNull()) throw std::runtime_error("STEP dosyası boş şekil verdi: " + path);
    std::lock_guard<std::mutex> lk(gMutex);
    if (gStepCache.size() >= 12) gStepCache.clear();
    gStepCache[path] = StepEntry{size, mt, shape};
  }
  // a private copy per regeneration: later operations (ShapeFix, booleans) never touch the cached shape
  BRepBuilderAPI_Copy cp(shape);
  return cp.Shape();
}

bool invalidate(const Feature& f, const ParamValues& values) {
  const Spec s = parseSpec(f, values);
  const std::string key = cacheKey(inputValues(s, values));
  const fs::path dir = u8(s.cacheDir);
  bool any = false;
  for (const char* ext : {".step", ".json"}) {
    std::error_code ec;
    if (fs::remove(dir / (key + ext), ec)) any = true;
  }
  std::lock_guard<std::mutex> lk(gMutex);
  any |= gStepCache.erase(str(dir / (key + ".step"))) > 0;
  return any;
}

void setProgressCallback(std::function<void(const Progress&)> cb) {
  std::lock_guard<std::mutex> lk(gMutex);
  gProgress = std::move(cb);
}

int generatorRuns() {
  std::lock_guard<std::mutex> lk(gMutex);
  return gRuns;
}

} // namespace pc::model::external
