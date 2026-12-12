// OSCAR Private — İP-8b7a test sürücüsü: dağıtık postProcessing rapor yazıcı (ReportWriter, ParContext ile). Ayrı main;
// src/apps/oscarPrivate/main.cpp ile BAĞLANMAZ. Koşucu: tests/par_rapor_testi.sh
// Derleme: g++ -std=c++17 -O2 -Wall -Wextra -pthread -Isrc tests/par_rapor_main.cpp $(ls src/*.cpp | grep -v main.cpp)
//          -o par_rapor_test      (MPI: mpicxx ... -DOSCAR_WITH_MPI; mpirun -np P par_rapor_test --mpi ...)
// Kullanım: par_rapor_test --out <dizin> [--catal <polyMesh>] [--parts 2,3,4,8] [--tcp-parts 2,4] [--mpi]
//
// Yöntem: seri bir Solver'ın alanları SABİT, belirlenimli bir duruma (global hücre / sınır yüzü / yüz numarasının
// fonksiyonu) kurulur; aynı durum her rank'ın yerel Solver'ına (ParContext alt ağı) global numara eşlemesiyle DAĞITILIR.
// Seri ReportWriter referans .dat dosyalarını, dağıtık ReportWriter (ThreadWorld / TCP / MPI) ikincilleri yazar; sonra:
//   * dosya kümesi aynı (rank 0 dışında hiçbir rank dosya/dizin oluşturmaz: fazladan dosya yok),
//   * satır sayısı ve biçim (başlık satırları dahil; sayı maskesi, sütun adları) aynı,
//   * min / max sütunları BİT aynı (satır dizgesi birebir), Faces / Cells başlıkları birebir,
//   * diğer sayılar (Area/Volume başlığı dahil) seriyle <= 1e-12 bağıl (satırdaki en büyük |sayı| ölçeğine göre; yalnız
//     toplama sırası farkı: ağaç toplama),
//   * ParContext var ama P=1: tüm dosyalar seri dosyalarla BİT AYNI (indirgeme kimlik).
// Rapor türleri: surface (tüm işlemler x alanlar x yamalar), volume (tüm işlemler x alanlar), force (yama kümeleri).
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <thread>

#include "../src/io/case/case.hpp"
#include "../src/parallel/communication/comm.hpp"
#include "../src/parallel/communication/comm_tcp.hpp"
#include "../src/parallel/decomposition/decomp.hpp"
#include "../src/io/output/foam_reports.hpp"
#include "../src/parallel/context/parctx.hpp"
#include "../src/parallel/decomposition/partition.hpp"
#include "../src/solvers/simple/solver.hpp"
#ifdef OSCAR_WITH_MPI
#include "../src/parallel/communication/comm_mpi.hpp"
#endif

using namespace oscar;
namespace fs = std::filesystem;

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }
double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
std::vector<int> parseList(const std::string& s) {
    std::vector<int> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t, ',')) v.push_back(std::stoi(t));
    return v;
}

// ------------------------------------------------------------------ vaka kurulumu
struct Setup {
    std::string name;
    CaseSpec cs;
    Mesh g;
    std::unique_ptr<Solver> S0;
    std::vector<std::string> surfPatches, wallPatches;   // yüzey raporu yamaları / kuvvet yamaları
    std::string inlet, outlet;
};

std::vector<ReportSpec> makeReports(const Setup& st) {
    std::vector<ReportSpec> v;
    auto add = [&](const std::string& kind, const std::string& op, const std::string& field, const std::vector<std::string>& patches,
                   const std::string& tag) {
        ReportSpec r;
        r.name = tag + "_" + op + (field.empty() ? "" : "_" + field);
        r.kind = kind;
        r.operation = op;
        r.field = field;
        r.patches = patches;
        v.push_back(r);
    };
    for (const std::string& p : st.surfPatches) {
        add("surface", "area", "", {p}, p);
        for (const char* f : {"p", "U", "T", "k", "omega", "nut"}) add("surface", "area-weighted-average", f, {p}, p);
        for (const char* f : {"p", "U", "T", "k"}) add("surface", "mass-weighted-average", f, {p}, p);
        add("surface", "mass-flow-rate", "phi", {p}, p);
        add("surface", "volume-flow-rate", "phi", {p}, p);
        for (const char* f : {"p", "U", "T"}) add("surface", "integral", f, {p}, p);
        for (const char* f : {"phi", "p", "U"}) add("surface", "sum", f, {p}, p);
        for (const char* f : {"p", "U", "T", "omega"}) add("surface", "min", f, {p}, p);
        for (const char* f : {"p", "U", "T", "omega"}) add("surface", "max", f, {p}, p);
        for (const char* f : {"p", "U"}) add("surface", "facet-average", f, {p}, p);
        for (const char* f : {"U", "p", "T"}) add("surface", "uniformity-index", f, {p}, p);
    }
    for (const char* op : {"volume-average", "volume-integral", "mass-weighted-average", "min", "max"})
        for (const char* f : {"p", "U", "T", "k", "omega", "nut"}) add("volume", op, f, {}, "vol");
    add("force", "force", "", st.wallPatches, "force_walls");
    add("force", "force", "", {st.wallPatches[0]}, "force_wall0");
    std::vector<std::string> mix = st.wallPatches;
    mix.push_back(st.inlet);   // duvar olmayan yama: katkı 0
    add("force", "force", "", mix, "force_mix");
    return v;
}

// durum alanları: global numaranın belirlenimli, pozitif ağırlıklı fonksiyonları (iptal/kaybolma yok)
double fv(double id, double a, double b, double c) { return a + b * std::sin(0.31 * id + c); }

void fillGlobal(Solver& S, const Mesh& g) {
    const label nC = g.nCells, nI = g.nInternalFaces(), nF = g.nFaces(), nB = nF - nI;
    S.U.assign(z(nC), Vec3());
    S.p.assign(z(nC), 0.0); S.T.assign(z(nC), 0.0); S.k.assign(z(nC), 0.0); S.omega.assign(z(nC), 0.0); S.mut.assign(z(nC), 0.0);
    for (label c = 0; c < nC; ++c) {
        const double id = double(c);
        S.U[z(c)] = Vec3(fv(id, 2.0, 0.9, 1.0), fv(id, 1.0, 0.5, 2.0), fv(id, 0.7, 0.3, 3.0));
        S.p[z(c)] = fv(id, 50.0, 20.0, 0.5);
        S.T[z(c)] = fv(id, 340.0, 40.0, 1.5);
        S.k[z(c)] = fv(id, 0.5, 0.2, 2.5);
        S.omega[z(c)] = fv(id, 120.0, 50.0, 3.5);
        S.mut[z(c)] = 1e-3 * fv(id, 2.0, 0.8, 4.5);
    }
    S.Ub.assign(z(nB), Vec3());
    S.pb.assign(z(nB), 0.0); S.Tb.assign(z(nB), 0.0); S.qWall.assign(z(nB), 0.0);
    S.kb.assign(z(nB), 0.0); S.omegab.assign(z(nB), 0.0); S.mutb.assign(z(nB), 0.0); S.yPlusb.assign(z(nB), 0.0);
    for (label b = 0; b < nB; ++b) {
        const double id = double(b) + 0.5;
        S.Ub[z(b)] = Vec3(fv(id, 1.8, 0.8, 0.3), fv(id, 0.9, 0.4, 1.3), fv(id, 0.6, 0.2, 2.3));
        S.pb[z(b)] = fv(id, 45.0, 15.0, 0.9);
        S.Tb[z(b)] = fv(id, 330.0, 30.0, 1.9);
        S.qWall[z(b)] = 1e3 * fv(id, 2.0, 0.7, 2.9);
        S.kb[z(b)] = fv(id, 0.4, 0.15, 3.9);
        S.omegab[z(b)] = fv(id, 110.0, 40.0, 4.9);
        S.mutb[z(b)] = 1e-3 * fv(id, 2.0, 0.6, 5.9);
        S.yPlusb[z(b)] = fv(id, 30.0, 10.0, 6.9);
    }
    S.phi.assign(z(nF), 0.0);
    std::vector<char> inlet(z(nF), 0);
    for (const Patch& pt : g.patches)
        if (pt.name.rfind("inlet", 0) == 0)
            for (label f = pt.start; f < pt.start + pt.size; ++f) inlet[z(f)] = 1;
    for (label f = 0; f < nF; ++f) {
        const double mag = fv(double(f), 1.0, 0.3, 0.7) * 1e-2;
        S.phi[z(f)] = inlet[z(f)] ? -mag : mag;
    }
}

// global duruma sahip seri Solver'dan yerel Solver'a dağıtım (yalnız hücre ve fiziksel sınır alanları + phi)
void scatterFields(Solver& sp, const ParContext& X, const Mesh& g, const Solver& S0) {
    const Mesh& m = X.mesh();
    const label nI = m.nInternalFaces(), nPh = X.nPhysFaces(), nIg = g.nInternalFaces();
    const label nB = m.nFaces() - nI;
    sp.U.assign(z(m.nCells), Vec3()); sp.p.assign(z(m.nCells), 0.0); sp.T.assign(z(m.nCells), 0.0);
    sp.k.assign(z(m.nCells), 0.0); sp.omega.assign(z(m.nCells), 0.0); sp.mut.assign(z(m.nCells), 0.0);
    for (label c = 0; c < m.nCells; ++c) {
        const size_t G = z(X.cellMap()[z(c)]);
        sp.U[z(c)] = S0.U[G]; sp.p[z(c)] = S0.p[G]; sp.T[z(c)] = S0.T[G];
        sp.k[z(c)] = S0.k[G]; sp.omega[z(c)] = S0.omega[G]; sp.mut[z(c)] = S0.mut[G];
    }
    sp.Ub.assign(z(nB), Vec3());
    sp.pb.assign(z(nB), 0.0); sp.Tb.assign(z(nB), 0.0); sp.qWall.assign(z(nB), 0.0);
    sp.kb.assign(z(nB), 0.0); sp.omegab.assign(z(nB), 0.0); sp.mutb.assign(z(nB), 0.0); sp.yPlusb.assign(z(nB), 0.0);
    for (label f = nI; f < nPh; ++f) {
        const size_t b = z(f - nI), gb = z(m.globalFace(f) - nIg);
        sp.Ub[b] = S0.Ub[gb]; sp.pb[b] = S0.pb[gb]; sp.Tb[b] = S0.Tb[gb]; sp.qWall[b] = S0.qWall[gb];
        sp.kb[b] = S0.kb[gb]; sp.omegab[b] = S0.omegab[gb]; sp.mutb[b] = S0.mutb[gb]; sp.yPlusb[b] = S0.yPlusb[gb];
    }
    sp.phi.assign(z(m.nFaces()), 0.0);
    for (label f = 0; f < m.nFaces(); ++f) sp.phi[z(f)] = double(m.globalFlip(f)) * S0.phi[z(m.globalFace(f))];
}

std::unique_ptr<Setup> makeSetup(const std::string& name, const std::string& caseJsonPath, std::vector<std::string> surf,
                                 std::vector<std::string> walls, const std::string& inlet, const std::string& outlet) {
    auto st = std::make_unique<Setup>();
    st->name = name;
    st->cs = CaseSpec::load(caseJsonPath);
    st->g = st->cs.loadMesh();
    std::vector<std::string> wrn;
    st->cs.bind(st->g, wrn);
    st->surfPatches = std::move(surf);
    st->wallPatches = std::move(walls);
    st->inlet = inlet;
    st->outlet = outlet;
    st->cs.reports = makeReports(*st);
    std::vector<std::string> w2;
    bindReports(st->cs, st->g, w2);
    for (const std::string& w : w2) std::printf("  uyarı (bindReports): %s\n", w.c_str());
    st->S0 = std::make_unique<Solver>(st->g, st->cs);
    fillGlobal(*st->S0, st->g);
    return st;
}

// ------------------------------------------------------------------ karşılaştırma
std::string readAll(const std::string& f) {
    std::ifstream in(f, std::ios::binary);
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}
std::vector<std::string> splitLines(const std::string& s) {
    std::vector<std::string> v;
    std::stringstream ss(s);
    std::string t;
    while (std::getline(ss, t)) v.push_back(t);
    return v;
}
std::vector<std::string> tokens(const std::string& l) {
    std::string t = l;
    for (char& c : t)
        if (c == '(' || c == ')' || c == '\t') c = ' ';
    std::vector<std::string> v;
    std::stringstream ss(t);
    std::string w;
    while (ss >> w) v.push_back(w);
    return v;
}
bool toNum(const std::string& s, double& d) {
    char* e = nullptr;
    d = std::strtod(s.c_str(), &e);
    return e && *e == 0 && !s.empty();
}
// satır yapısı: sayısal belirteçler 'N' ile değiştirilir (ayraçlar ( ) sekme boşluk korunur); sayı BİÇİMİ ayrıca denetlenir
std::string mask(const std::string& l) {
    std::string out, w;
    auto flush = [&] {
        if (w.empty()) return;
        double d;
        out += toNum(w, d) ? "N" : w;
        w.clear();
    };
    for (char c : l) {
        if (c == '(' || c == ')' || c == '\t' || c == ' ') { flush(); out += c; }
        else w += c;
    }
    flush();
    return out;
}
// "%.14e" biçimi: [-]d.dddddddddddddde[+-]dd (başlık/sütun adlarındaki tamsayılar -> yalnız Time hücresi ve Faces/Cells)
bool isSci14(const std::string& w) {
    size_t i = 0;
    if (i < w.size() && w[i] == '-') ++i;
    if (w.size() - i != 20) return false;
    if (!(w[i] >= '0' && w[i] <= '9') || w[i + 1] != '.') return false;
    for (size_t k = i + 2; k < i + 16; ++k)
        if (!(w[k] >= '0' && w[k] <= '9')) return false;
    return w[i + 16] == 'e' && (w[i + 17] == '+' || w[i + 17] == '-') && w[i + 18] >= '0' && w[i + 18] <= '9' && w[i + 19] >= '0' && w[i + 19] <= '9';
}

struct Cmp {
    int files = 0, lines = 0, extra = 0, missing = 0, minmaxFiles = 0;
    long long fmtBad = 0, exactBad = 0, tolBad = 0, countBad = 0;
    double maxRel = 0;
    std::string first;
    void note(const std::string& s) { if (first.empty()) first = s; }
};

std::map<std::string, std::string> listFiles(const std::string& root) {
    std::map<std::string, std::string> m;
    if (!fs::exists(root)) return m;
    for (auto& e : fs::recursive_directory_iterator(root))
        if (e.is_regular_file()) m[fs::relative(e.path(), root).generic_string()] = e.path().string();
    return m;
}

// strict = true: tüm dosyalar bit aynı (P=1 ParContext); aksi halde min/max bit aynı, Faces/Cells birebir, diğerleri <= tol
Cmp compareDirs(const std::string& ref, const std::string& got, bool strict, double tol) {
    Cmp c;
    const auto A = listFiles(ref), B = listFiles(got);
    // dizin düzeyinde de fazladan öğe olmasın (yalnız rank 0 dizin açar): dosya kümesi eşit olmalı
    for (auto& kv : A) {
        auto it = B.find(kv.first);
        if (it == B.end()) { ++c.missing; c.note("eksik dosya: " + kv.first); continue; }
        ++c.files;
        const std::string ta = readAll(kv.second), tb = readAll(it->second);
        if (strict) {
            if (ta != tb) { ++c.exactBad; c.note("P=1 bit farkı: " + kv.first); }
            c.lines += int(splitLines(ta).size());
            continue;
        }
        const std::vector<std::string> la = splitLines(ta), lb = splitLines(tb);
        if (la.size() != lb.size()) { ++c.countBad; c.note("satır sayısı: " + kv.first); continue; }
        bool minmax = false;
        for (const std::string& l : la)
            if (l.rfind("# Time", 0) == 0 && (l.find("min(") != std::string::npos || l.find("max(") != std::string::npos)) minmax = true;
        c.minmaxFiles += minmax;
        for (size_t i = 0; i < la.size(); ++i) {
            ++c.lines;
            const std::string &a = la[i], &b = lb[i];
            if (a == b) continue;
            const bool header = !a.empty() && a[0] == '#';
            if (mask(a) != mask(b)) { ++c.fmtBad; c.note("biçim: " + kv.first + " satır " + std::to_string(i + 1) + ": '" + a + "' / '" + b + "'"); continue; }
            if (minmax && !header) { ++c.exactBad; c.note("min/max bit farkı: " + kv.first); continue; }
            if (header && (a.rfind("# Faces", 0) == 0 || a.rfind("# Cells", 0) == 0)) { ++c.exactBad; c.note("global sayı başlığı: " + kv.first); continue; }
            const auto ta2 = tokens(a), tb2 = tokens(b);
            if (ta2.size() != tb2.size()) { ++c.fmtBad; c.note("belirteç sayısı: " + kv.first); continue; }
            double scale = 0;
            for (size_t j = 0; j < ta2.size(); ++j) {
                double x, y;
                if (toNum(ta2[j], x) && toNum(tb2[j], y)) scale = std::max(scale, std::max(std::fabs(x), std::fabs(y)));
            }
            for (size_t j = 0; j < ta2.size(); ++j) {
                if (ta2[j] == tb2[j]) continue;
                double x, y;
                if (!(toNum(ta2[j], x) && toNum(tb2[j], y))) { ++c.fmtBad; c.note("metin farkı: " + kv.first + ": " + ta2[j] + " / " + tb2[j]); continue; }
                if (ta2[j].find('e') != std::string::npos && !(isSci14(ta2[j]) && isSci14(tb2[j]))) { ++c.fmtBad; c.note("sayı biçimi: " + kv.first + ": " + ta2[j] + " / " + tb2[j]); continue; }
                const double rel = std::fabs(x - y) / std::max(scale, 1e-300);
                c.maxRel = std::max(c.maxRel, rel);
                if (!(rel <= tol)) { ++c.tolBad; c.note("tolerans: " + kv.first + " satır " + std::to_string(i + 1) + ": " + ta2[j] + " / " + tb2[j]); }
            }
        }
    }
    for (auto& kv : B)
        if (!A.count(kv.first)) { ++c.extra; c.note("fazladan dosya: " + kv.first); }
    return c;
}

// ------------------------------------------------------------------ koşu
int gFail = 0, gPass = 0;
std::ostringstream gJson;
bool gFirstJson = true;

struct RankInfo {
    long long cells = 0;
    std::map<std::string, long long> patchFaces;
};

void rankRun(Comm& c, const Setup& st, const std::vector<int>& part, const std::string& dir, bool absP, RankInfo* info) {
    std::unique_ptr<ParContext> X = ParContext::fromDecompose(c, st.g, part);
    CaseSpec cs = st.cs;
    cs.foam.caseDir = dir;
    cs.foam.absolutePressure = absP;
    Solver sp(X->mesh(), cs, X.get());
    scatterFields(sp, *X, st.g, *st.S0);
    if (info) {
        info->cells = X->mesh().nCells;
        for (int pi = 0; pi < X->nOrigPatches(); ++pi) info->patchFaces[X->mesh().patches[z(pi)].name] = X->mesh().patches[z(pi)].size;
    }
    ReportWriter rw(sp, cs);
    rw.write(7);
    rw.write(8);
}

std::string serialDirOf(const std::string& out, const Setup& st, bool absP) {
    return out + "/ref_" + st.name + (absP ? "_abs" : "_kin");
}

void ensureSerial(const std::string& out, Setup& st, bool absP) {
    const std::string d = serialDirOf(out, st, absP);
    if (fs::exists(d + "/postProcessing")) return;
    st.cs.foam.caseDir = d;
    st.cs.foam.absolutePressure = absP;
    ReportWriter rw(*st.S0, st.cs);
    rw.write(7);
    rw.write(8);
}

void report(const std::string& tag, const Cmp& c, bool strict, const std::string& split, double sec) {
    const long long bad = c.fmtBad + c.exactBad + c.tolBad + c.countBad + c.extra + c.missing;
    if (bad == 0 && c.files > 0) ++gPass;
    else ++gFail;
    std::printf("  %-46s %3d dosya %5d satır | minmax-dosya %2d | max bağıl %.2e | %s | %s (%.1f s)\n", tag.c_str(), c.files,
                c.lines, c.minmaxFiles, c.maxRel, split.c_str(), bad == 0 && c.files > 0 ? (strict ? "BİT AYNI" : "GEÇTİ") : "BAŞARISIZ", sec);
    if (bad) std::printf("      biçim=%lld exact=%lld tol=%lld satır=%lld fazla=%d eksik=%d : %s\n", c.fmtBad, c.exactBad, c.tolBad, c.countBad,
                         c.extra, c.missing, c.first.c_str());
    std::ostringstream js;
    js << "{\"tag\":\"" << tag << "\",\"files\":" << c.files << ",\"lines\":" << c.lines << ",\"maxRel\":" << c.maxRel << ",\"bad\":" << bad
       << ",\"s\":" << sec << "}";
    gJson << (gFirstJson ? "\n  " : ",\n  ") << js.str();
    gFirstJson = false;
}

std::string splitDesc(const Setup& st, const std::vector<RankInfo>& ri) {
    std::string s;
    for (const std::string* p : {&st.inlet, &st.outlet}) {
        int n = 0;
        for (const RankInfo& r : ri) {
            auto it = r.patchFaces.find(*p);
            if (it != r.patchFaces.end() && it->second > 0) ++n;
        }
        s += (s.empty() ? "" : " ") + *p + ":" + std::to_string(n) + "rank";
    }
    return s;
}

enum class Backend { Thread, Tcp };

void runBackend(const std::string& out, Setup& st, int P, const std::vector<int>& part, Backend be, bool absP, const std::string& partTag) {
    const double t0 = now();
    ensureSerial(out, st, absP);
    const std::string tag = st.name + " P=" + std::to_string(P) + (be == Backend::Thread ? " thread" : " tcp") + (absP ? " abs" : " kin") + partTag;
    const std::string dir = out + "/par_" + st.name + "_P" + std::to_string(P) + (be == Backend::Thread ? "_th" : "_tcp") + (absP ? "_abs" : "_kin") + partTag;
    fs::remove_all(dir);
    std::vector<RankInfo> ri(z(P));
    std::vector<std::string> err(z(P));
    if (be == Backend::Thread) {
        try {
            ThreadWorld w(P, 120.0);
            w.run([&](Comm& c) { rankRun(c, st, part, dir, absP, &ri[z(c.rank())]); });
        } catch (const std::exception& e) { err[0] = e.what(); }
    } else {
        int port = 0;
        net::init();
        net::Socket l = net::listenOn("127.0.0.1", 0, port);
        net::closeSocket(l);
        std::vector<std::thread> th;
        for (int r = 0; r < P; ++r)
            th.emplace_back([&, r] {
                try {
                    TcpOptions o;
                    o.rank = r;
                    o.size = P;
                    o.master = "127.0.0.1:" + std::to_string(port);
                    o.token = "ip8b7a-test-belirteci";
                    o.connectTimeoutSec = 30;
                    o.recvTimeoutSec = 120;
                    std::unique_ptr<TcpComm> c = TcpComm::create(o);
                    rankRun(*c, st, part, dir, absP, &ri[z(r)]);
                    c->finalize();
                } catch (const std::exception& e) { err[z(r)] = e.what(); }
            });
        for (auto& t : th) t.join();
    }
    for (int r = 0; r < P; ++r)
        if (!err[z(r)].empty()) {
            std::printf("  [HATA] %s rank %d: %s\n", tag.c_str(), r, err[z(r)].c_str());
            ++gFail;
            return;
        }
    const Cmp c = compareDirs(serialDirOf(out, st, absP) + "/postProcessing", dir + "/postProcessing", P == 1, 1e-12);
    report(tag, c, P == 1, splitDesc(st, ri), now() - t0);
}

#ifdef OSCAR_WITH_MPI
void runMpi(Comm& c, const std::string& out, Setup& st, bool absP) {
    const int P = c.size();
    const double t0 = now();
    if (c.rank() == 0) ensureSerial(out, st, absP);
    PartOptions opt;
    const std::vector<int> part = P == 1 ? std::vector<int>(z(st.g.nCells), 0) : partition(st.g, P, PartMethod::RCB, opt);
    const std::string dir = out + "/par_" + st.name + "_P" + std::to_string(P) + "_mpi" + (absP ? "_abs" : "_kin");
    if (c.rank() == 0) fs::remove_all(dir);
    c.barrier();
    RankInfo ri;
    rankRun(c, st, part, dir, absP, &ri);
    c.barrier();
    if (c.rank() == 0) {
        const Cmp cm = compareDirs(serialDirOf(out, st, absP) + "/postProcessing", dir + "/postProcessing", P == 1, 1e-12);
        report(st.name + " P=" + std::to_string(P) + " mpi" + (absP ? " abs" : " kin"), cm, P == 1, "", now() - t0);
    }
}
#endif

std::string gCaseRankTag;   // MPI: her rank kendi vaka dosyasını yazar (yarış yok)
std::string writeCase(const std::string& dir, const std::string& name, const std::string& json) {
    fs::create_directories(dir);
    const std::string f = dir + "/" + name + gCaseRankTag + ".json";
    std::ofstream(f) << json;
    return f;
}

}  // namespace

int main(int argc, char** argv) {
    std::string catal, outDir, jsonOut;
    std::vector<int> parts = {2, 3, 4, 8}, tcpParts = {2, 4};
    bool mpi = false;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--catal" && i + 1 < argc) catal = argv[++i];
        else if (a == "--out" && i + 1 < argc) outDir = argv[++i];
        else if (a == "--parts" && i + 1 < argc) parts = parseList(argv[++i]);
        else if (a == "--tcp-parts" && i + 1 < argc) tcpParts = parseList(argv[++i]);
        else if (a == "--json" && i + 1 < argc) jsonOut = argv[++i];
        else if (a == "--mpi") mpi = true;
        else { std::fprintf(stderr, "bilinmeyen argüman: %s\n", a.c_str()); return 2; }
    }
    if (outDir.empty()) { std::fprintf(stderr, "--out <dizin> gerekli\n"); return 2; }
#ifndef OSCAR_WITH_MPI
    if (mpi) { std::fprintf(stderr, "--mpi: bu ikili OSCAR_WITH_MPI olmadan derlendi\n"); return 2; }
#endif
    int rc = 0;
#ifdef OSCAR_WITH_MPI
    std::unique_ptr<MpiComm> mc;
    if (mpi) {
        MpiOptions mo;
        mo.recvTimeoutSec = 300;
        mc = std::make_unique<MpiComm>(&argc, &argv, mo);
    }
#endif
    try {
        fs::create_directories(outDir);
        const std::string cdir = outDir + "/vakalar";
        // 3B kutu A: x kısa -> RCB giriş/çıkışı birden çok rank'a böler; kutu B: x uzun -> her yama tek rank'ta (boş rank'lar)
        auto boxJson = [](const char* n, const char* mx) {
            return std::string(R"({"schema":"oscar-private-case/1","mesh":{"type":"box","n":[)") + n + R"(],"min":[0,0,0],"max":[)" + mx +
                   R"(],"faces":{"xmin":"inlet","xmax":"outlet","ymin":"wallLow","ymax":"wallHigh","zmin":"side","zmax":"side"},)"
                   R"("types":{"wallLow":"wall","wallHigh":"wall","side":"wall"}},)"
                   R"("physics":{"flow":true,"energy":true,"turbulence":"k-omega-sst"},)"
                   R"("turbulence":{"intensity":0.05,"length_scale":0.01},"fluid":{"rho":1.2,"mu":1.8e-5,"cp":1000,"k":0.03},)"
                   R"("boundaries":{"inlet":{"type":"velocity-inlet","velocity_magnitude":1.0,"temperature":300},)"
                   R"("outlet":{"type":"pressure-outlet","pressure":0,"temperature":300},"wallLow":{"type":"wall"},)"
                   R"("wallHigh":{"type":"wall"},"side":{"type":"wall"}},"initial":{"velocity":[1,0,0],"temperature":300},)"
                   R"("control":{"iterations":5},"output":{"dir":"out_x"}})";
        };
#ifdef OSCAR_WITH_MPI
        if (mc) gCaseRankTag = "_r" + std::to_string(mc->rank());
#endif
        std::vector<std::unique_ptr<Setup>> setups;
        setups.push_back(makeSetup("kutuA", writeCase(cdir, "kutuA", boxJson("12,18,16", "0.6,2,2")), {"inlet", "outlet", "wallLow", "side"},
                                   {"wallLow", "wallHigh", "side"}, "inlet", "outlet"));
        setups.push_back(makeSetup("kutuB", writeCase(cdir, "kutuB", boxJson("30,10,8", "3,1,1")), {"inlet", "outlet", "wallHigh"},
                                   {"wallLow", "wallHigh", "side"}, "inlet", "outlet"));
        if (!catal.empty()) {
            const std::string cj = std::string(R"({"schema":"oscar-private-case/1","mesh":{"type":"polyMesh","path":")") + catal +
                R"("},"physics":{"flow":true,"energy":true},"fluid":{"rho":1.225,"mu":1.8e-5,"cp":1000,"k":0.03},)"
                R"("boundaries":{"inlet":{"type":"velocity-inlet","velocity_magnitude":10.0,"temperature":300},)"
                R"("outlet_ana":{"type":"pressure-outlet","pressure":0,"temperature":300},)"
                R"("outlet_kat2":{"type":"pressure-outlet","pressure":0,"temperature":300},)"
                R"("duvar":{"type":"wall"},"walls":{"type":"wall"}},"initial":{"velocity":[10,0,0],"temperature":300},)"
                R"("control":{"iterations":5},"output":{"dir":"out_catal"}})";
            setups.push_back(makeSetup("catal", writeCase(cdir, "catal", cj), {"inlet", "outlet_ana", "outlet_kat2", "duvar"},
                                       {"duvar", "walls"}, "inlet", "outlet_ana"));
        }
#ifdef OSCAR_WITH_MPI
        if (mpi) {
            MpiComm& c = *mc;
            try {
                for (auto& st : setups) {
                    runMpi(c, outDir + "/mpi", *st, false);
                    runMpi(c, outDir + "/mpi", *st, true);
                }
            } catch (const std::exception& e) {
                std::fprintf(stderr, "[rank %d] İSTİSNA: %s\n", c.rank(), e.what());
                c.abort(e.what());
            }
            rc = gFail == 0 ? 0 : 1;
            if (c.rank() == 0) std::printf("\nSONUÇ (MPI P=%d): %d geçti, %d başarısız\n", c.size(), gPass, gFail);
            c.broadcast(&rc, sizeof rc, 0);
            c.finalize();
            return rc;
        }
#endif
        for (auto& stp : setups) {
            Setup& st = *stp;
            std::printf("\n== %s: %lld hücre, rapor dosyası %zu (surface+volume+force)\n", st.name.c_str(), (long long)st.g.nCells, st.cs.reports.size());
            PartOptions opt;
            // P=1: ParContext var ama paralel değil -> BİT AYNI
            runBackend(outDir, st, 1, std::vector<int>(z(st.g.nCells), 0), Backend::Thread, false, "");
            for (int P : parts) {
                if (label(P) > st.g.nCells) continue;
                const std::vector<int> part = partition(st.g, P, PartMethod::RCB, opt);
                runBackend(outDir, st, P, part, Backend::Thread, false, "");
            }
            for (int P : tcpParts) {
                if (label(P) > st.g.nCells) continue;
                const std::vector<int> part = partition(st.g, P, PartMethod::RCB, opt);
                runBackend(outDir, st, P, part, Backend::Tcp, false, "");
            }
            // mutlak basınç kipi (p + operating_pressure, phi kütlesel)
            for (int P : {3, 4}) {
                if (label(P) > st.g.nCells) continue;
                runBackend(outDir, st, P, partition(st.g, P, PartMethod::RCB, opt), Backend::Thread, true, "");
            }
            // dağınık (saçılmış) bölümleme: her rank her yamada yüze sahip, çok sayıda işlemci yüzü
            for (int P : {3, 5}) {
                std::vector<int> part(z(st.g.nCells));
                for (label c = 0; c < st.g.nCells; ++c) part[z(c)] = int((7 * c + c / 5) % P);
                runBackend(outDir, st, P, part, Backend::Thread, false, "_dagin");
            }
        }
        // negatif: yalnız rank 0 dışındaki rank'lar dosya oluşturmaz (fazladan dosya sayısı compareDirs'te sayıldı); ek olarak
        // rank 0 yazamıyorsa (yol bir dosya) TÜM rank'lar Error alır, kilitlenme yok
        {
            Setup& st = *setups[0];
            const std::string bad = outDir + "/yazilamaz";
            fs::remove_all(bad);
            { std::ofstream(bad) << "x"; }   // 'bad' bir DOSYA: bad/postProcessing oluşturulamaz
            std::atomic<int> thrown{0};
            try {
                PartOptions opt;
                const std::vector<int> part = partition(st.g, 3, PartMethod::RCB, opt);
                ThreadWorld w(3, 30.0);
                w.run([&](Comm& c) {
                    try { rankRun(c, st, part, bad, false, nullptr); } catch (const CommAborted&) { throw; } catch (const Error&) { ++thrown; throw; }
                });
            } catch (const std::exception&) {}
            const bool ok = thrown.load() >= 1;
            std::printf("\n  negatif: rank 0 dosya açamaz -> Error (%d rank), kilitlenme yok: %s\n", thrown.load(), ok ? "GEÇTİ" : "BAŞARISIZ");
            ok ? ++gPass : ++gFail;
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
    return gFail == 0 && rc == 0 ? 0 : 1;
}
