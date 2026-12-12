// OSCAR Private — OP-B1: bölgeli ön ayrıştırma. Ayrıntı ve numaralama sözleşmesi: decomp_regions.hpp
#include "parallel/decomposition/decomp_regions.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <exception>
#include <filesystem>
#include <fstream>
#include <limits>
#include <map>
#include <mutex>
#include <new>
#include <numeric>
#include <sstream>
#include <thread>
#include <unordered_map>
#include <utility>

#include "parallel/decomposition/decomp.hpp"
#include "core/json.hpp"
#include "io/mesh/polymesh_io.hpp"

namespace oscar {

namespace {

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;
using i32 = std::int32_t;
using i64 = std::int64_t;

template <class T>
inline size_t z(T i) {
    return static_cast<size_t>(i);
}

double secondsSince(Clock::time_point t0) { return std::chrono::duration<double>(Clock::now() - t0).count(); }

int resolveThreads(int t) {
    if (t <= 0) {
        const unsigned h = std::thread::hardware_concurrency();
        t = h ? static_cast<int>(h) : 1;
    }
    return std::max(1, std::min(t, 256));
}

bool hostLittleEndian() {
    const std::uint16_t v = 1;
    unsigned char b[2];
    std::memcpy(b, &v, 2);
    return b[0] == 1;
}

constexpr i64 kMax32 = 0x7fffffffLL;

// ---------------------------------------------------------------------------------------------------------------------
// Küçük ikili FoamFile okuyucu (yalnız LSB ikili listeler; ascii girdi readPolyMesh'e düşer)
// ---------------------------------------------------------------------------------------------------------------------
class BinIn {
public:
    explicit BinIn(const std::string& path) : path_(path) {
        f_ = std::fopen(path.c_str(), "rb");
        if (!f_) {
            std::error_code ec;
            if (fs::exists(path + ".gz", ec))
                throw Error(path + ".gz: gzip ile sıkıştırılmış polyMesh desteklenmiyor (önce gunzip ile açın)");
            throw Error("dosya açılamadı: " + path);
        }
        std::error_code ec;
        const std::uintmax_t sz = fs::file_size(path, ec);
        size_ = ec ? std::numeric_limits<std::uint64_t>::max() : static_cast<std::uint64_t>(sz);
        buf_.resize(size_t(1) << 20);
        header();
    }
    ~BinIn() {
        if (f_) std::fclose(f_);
    }
    BinIn(const BinIn&) = delete;
    BinIn& operator=(const BinIn&) = delete;

    bool binary() const { return format_ == "binary"; }
    const std::string& cls() const { return cls_; }
    const std::string& note() const { return note_; }

    [[noreturn]] void fail(const std::string& w) const { throw Error(path_ + ": " + w); }

    std::uint64_t count() {
        const long long n = readInt();
        if (n < 0) fail("negatif liste uzunluğu");
        return static_cast<std::uint64_t>(n);
    }

    // ikili label listesi -> T (32 ya da 64 bit); daraltmada aralık denetimi
    template <class T>
    void labels(std::vector<T>& out, const char* what) {
        const std::uint64_t n = count();
        out.clear();
        if (n == 0) {
            if (peekIs('(')) {
                expect('(');
                expect(')');
            }
            return;
        }
        if (peekIs('{')) {
            expect('{');
            const long long v = readInt();
            expect('}');
            if (v > static_cast<long long>(std::numeric_limits<T>::max()) ||
                v < static_cast<long long>(std::numeric_limits<T>::min()))
                fail(std::string(what) + ": değer çalışma dizisi aralığı dışında");
            out.assign(z(n), static_cast<T>(v));
            return;
        }
        checkFits(n, z(labelBytes_));
        out.resize(z(n));
        expect('(');
        if (z(labelBytes_) == sizeof(T)) {
            if (!read(out.data(), z(n) * sizeof(T))) fail("ikili liste kısa (dosya kesik)");
        } else if (labelBytes_ == 4) {
            std::vector<i32> tmp(std::min<size_t>(z(n), size_t(1) << 18));
            for (size_t i = 0; i < z(n);) {
                const size_t m = std::min(tmp.size(), z(n) - i);
                if (!read(tmp.data(), m * 4)) fail("ikili liste kısa (dosya kesik)");
                for (size_t j = 0; j < m; ++j) out[i + j] = static_cast<T>(tmp[j]);
                i += m;
            }
        } else {
            std::vector<i64> tmp(std::min<size_t>(z(n), size_t(1) << 17));
            for (size_t i = 0; i < z(n);) {
                const size_t m = std::min(tmp.size(), z(n) - i);
                if (!read(tmp.data(), m * 8)) fail("ikili liste kısa (dosya kesik)");
                for (size_t j = 0; j < m; ++j) {
                    if (tmp[j] > static_cast<i64>(std::numeric_limits<T>::max()) ||
                        tmp[j] < static_cast<i64>(std::numeric_limits<T>::min()))
                        fail(std::string(what) + ": değer (" + std::to_string(tmp[j]) +
                             ") 32 bit çalışma dizisi aralığı dışında (bölge 2^31 sınırını aşıyor)");
                    out[i + j] = static_cast<T>(tmp[j]);
                }
                i += m;
            }
        }
        expect(')');
    }

    void vectors(std::vector<Vec3>& out) {
        const std::uint64_t n = count();
        out.clear();
        if (n == 0) {
            if (peekIs('(')) {
                expect('(');
                expect(')');
            }
            return;
        }
        checkFits(n, z(3 * scalarBytes_));
        out.resize(z(n));
        expect('(');
        if (scalarBytes_ == 8) {
            if (!read(out.data(), z(n) * 24)) fail("ikili liste kısa (dosya kesik)");
        } else {
            std::vector<float> tmp(3 * std::min<size_t>(z(n), size_t(1) << 17));
            for (size_t i = 0; i < z(n);) {
                const size_t m = std::min(tmp.size() / 3, z(n) - i);
                if (!read(tmp.data(), m * 12)) fail("ikili liste kısa (dosya kesik)");
                for (size_t j = 0; j < m; ++j) out[i + j] = Vec3(tmp[3 * j], tmp[3 * j + 1], tmp[3 * j + 2]);
                i += m;
            }
        }
        expect(')');
    }

private:
    std::string path_;
    std::FILE* f_ = nullptr;
    std::vector<char> buf_;
    size_t b_ = 0, e_ = 0;
    std::uint64_t consumed_ = 0, size_ = 0;
    std::string format_ = "ascii", cls_, note_;
    int labelBytes_ = 4, scalarBytes_ = 8;

    std::uint64_t offset() const { return consumed_ - static_cast<std::uint64_t>(e_ - b_); }
    bool fill() {
        if (b_ < e_) return true;
        b_ = 0;
        e_ = std::fread(buf_.data(), 1, buf_.size(), f_);
        consumed_ += e_;
        if (e_ == 0 && std::ferror(f_)) fail("okuma hatası");
        return e_ > 0;
    }
    int peek() {
        if (!fill()) return -1;
        return static_cast<unsigned char>(buf_[b_]);
    }
    int get() {
        const int c = peek();
        if (c >= 0) ++b_;
        return c;
    }
    bool read(void* dst, size_t n) {
        char* d = static_cast<char*>(dst);
        const size_t have = std::min(e_ - b_, n);
        if (have) std::memcpy(d, buf_.data() + b_, have);
        b_ += have;
        d += have;
        n -= have;
        while (n > 0) {
            const size_t chunk = std::min<size_t>(n, size_t(1) << 28);
            const size_t got = std::fread(d, 1, chunk, f_);
            consumed_ += got;
            if (got < chunk) return false;
            d += got;
            n -= got;
        }
        return true;
    }
    void skipWs() {
        for (;;) {
            const int c = peek();
            if (c < 0) return;
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v') {
                ++b_;
                continue;
            }
            if (c == '/') {
                ++b_;
                const int d = peek();
                if (d == '/') {
                    for (int x = get(); x >= 0 && x != '\n'; x = get()) {
                    }
                    continue;
                }
                if (d == '*') {
                    ++b_;
                    int prev = 0;
                    for (int x = get(); x >= 0; x = get()) {
                        if (prev == '*' && x == '/') break;
                        prev = x;
                    }
                    continue;
                }
                fail("beklenmeyen '/'");
            }
            return;
        }
    }
    bool peekIs(char c) {
        skipWs();
        return peek() == static_cast<unsigned char>(c);
    }
    void expect(char c) {
        skipWs();
        if (peek() != static_cast<unsigned char>(c))
            fail(std::string("'") + c + "' bekleniyordu (bayt " + std::to_string(offset()) + "; dosya bozuk ya da kesik)");
        ++b_;
    }
    long long readInt() {
        skipWs();
        bool neg = false;
        int c = peek();
        if (c == '-' || c == '+') {
            neg = c == '-';
            ++b_;
        }
        long long v = 0;
        int nd = 0;
        for (c = peek(); c >= '0' && c <= '9'; c = peek()) {
            v = v * 10 + (c - '0');
            ++b_;
            if (++nd > 18) fail("tamsayı çok büyük");
        }
        if (nd == 0) fail("tamsayı bekleniyordu (bayt " + std::to_string(offset()) + ")");
        return neg ? -v : v;
    }
    void checkFits(std::uint64_t n, size_t per) {
        if (size_ == std::numeric_limits<std::uint64_t>::max()) return;
        const std::uint64_t rem = size_ > offset() ? size_ - offset() : 0;
        if (n > rem / std::max<std::uint64_t>(per, 1))
            fail("liste uzunluğu (" + std::to_string(n) + ") dosya boyutuna sığmıyor (dosya kesik ya da başlık bozuk)");
    }
    void header() {
        skipWs();
        std::string w;
        for (int c = peek(); c >= 0 && std::isalpha(c); c = peek()) {
            w += static_cast<char>(c);
            ++b_;
        }
        if (w != "FoamFile") fail("FoamFile başlığı yok");
        skipWs();
        if (get() != '{') fail("FoamFile başlığı bozuk");
        std::string head;
        for (int c = get(); c != '}'; c = get()) {
            if (c < 0 || head.size() > 65536) fail("FoamFile başlığı bozuk");
            head += static_cast<char>(c);
        }
        auto key = [&](const std::string& k) -> std::string {
            size_t p = 0;
            while ((p = head.find(k, p)) != std::string::npos) {
                const bool startOk = p == 0 || std::isspace(static_cast<unsigned char>(head[p - 1]));
                const size_t after = p + k.size();
                if (startOk && after < head.size() && std::isspace(static_cast<unsigned char>(head[after]))) {
                    size_t sc;
                    const size_t vs = head.find_first_not_of(" \t\r\n", after);
                    if (vs != std::string::npos && head[vs] == '"') {
                        const size_t q2 = head.find('"', vs + 1);
                        sc = q2 == std::string::npos ? head.size() : head.find(';', q2);
                    } else {
                        sc = head.find(';', after);
                    }
                    if (sc == std::string::npos) sc = head.size();
                    std::string v = head.substr(after, sc - after);
                    v.erase(0, v.find_first_not_of(" \t\r\n\""));
                    const size_t last = v.find_last_not_of(" \t\r\n\"");
                    v.erase(last == std::string::npos ? 0 : last + 1);
                    return v;
                }
                p = after;
            }
            return "";
        };
        format_ = key("format");
        cls_ = key("class");
        note_ = key("note");
        const std::string arch = key("arch");
        if (arch.find("MSB") != std::string::npos) fail("MSB (big-endian) ikili biçim desteklenmiyor");
        if (arch.find("label=64") != std::string::npos) labelBytes_ = 8;
        if (arch.find("scalar=32") != std::string::npos) scalarBytes_ = 4;
        if (format_.empty()) format_ = "ascii";
        if (format_ != "ascii" && format_ != "binary") fail("format ascii ya da binary olmalı");
        if (binary() && !hostLittleEndian()) fail("ikili polyMesh little-endian bekler");
    }
};

// boundary (ascii): ad, type, nFaces, startFace
std::vector<Patch> readBoundary(const std::string& file) {
    std::ifstream f(file, std::ios::binary);
    if (!f) throw Error("dosya açılamadı: " + file);
    std::stringstream ss;
    ss << f.rdbuf();
    const std::string d = ss.str();
    const size_t h = d.find("FoamFile");
    const size_t hb = h == std::string::npos ? std::string::npos : d.find('}', h);
    std::string s;
    s.reserve(d.size());
    for (size_t i = hb == std::string::npos ? 0 : hb + 1; i < d.size(); ++i) {
        if (d[i] == '/' && i + 1 < d.size() && d[i + 1] == '/') {
            while (i < d.size() && d[i] != '\n') ++i;
            continue;
        }
        if (d[i] == '/' && i + 1 < d.size() && d[i + 1] == '*') {
            const size_t e = d.find("*/", i + 2);
            i = e == std::string::npos ? d.size() : e + 1;
            continue;
        }
        s += d[i];
    }
    const size_t lp = s.find('(');
    if (lp == std::string::npos) throw Error(file + ": yama listesi yok");
    std::vector<Patch> out;
    size_t i = lp + 1;
    auto ws = [&]() {
        while (i < s.size() && std::isspace(static_cast<unsigned char>(s[i]))) ++i;
    };
    for (;;) {
        ws();
        if (i >= s.size() || s[i] == ')') break;
        const size_t b = i;
        while (i < s.size() && !std::isspace(static_cast<unsigned char>(s[i])) && s[i] != '{') ++i;
        Patch pt;
        pt.name = s.substr(b, i - b);
        ws();
        if (i >= s.size() || s[i] != '{') throw Error(file + ": '" + pt.name + "' için '{' yok");
        int depth = 0;
        size_t e = i;
        for (; e < s.size(); ++e) {
            if (s[e] == '{') ++depth;
            else if (s[e] == '}' && --depth == 0) break;
        }
        std::istringstream bs(s.substr(i + 1, e - i - 1));
        std::string stmt;
        while (std::getline(bs, stmt, ';')) {
            std::istringstream ls(stmt);
            std::string k, v;
            ls >> k >> v;
            try {
                if (k == "type") pt.type = v;
                else if (k == "nFaces") pt.size = std::stoll(v);
                else if (k == "startFace") pt.start = std::stoll(v);
            } catch (const std::exception&) {
                throw Error(file + ": yama '" + pt.name + "' " + k + " değeri sayı değil");
            }
        }
        out.push_back(pt);
        i = e + 1;
    }
    return out;
}

std::string resolveMeshDir(const std::string& path) {
    std::error_code ec;
    for (const std::string& c : {path, path + "/polyMesh", path + "/constant/polyMesh"})
        if (fs::is_regular_file(c + "/faces", ec)) return c;
    throw Error(path + ": polyMesh bulunamadı (faces dosyası yok)");
}

// ---------------------------------------------------------------------------------------------------------------------
// Kompakt bölge ağı (indisler 32 bit; yüz ofsetleri 64 bit)
// ---------------------------------------------------------------------------------------------------------------------
struct RMesh {
    std::vector<Vec3> points;
    std::vector<i64> offs;
    std::vector<i32> conn, owner, nbr;
    std::vector<Patch> patches;
    i64 nCells = 0;
    size_t nF() const { return owner.size(); }
    size_t nI() const { return nbr.size(); }
    size_t faceSize(size_t f) const { return z(offs[f + 1] - offs[f]); }
};

void validate(RMesh& m, const std::string& dir) {
    const std::string tag = dir + ": ";
    const size_t nF = m.nF(), nI = m.nI();
    if (m.offs.size() != nF + 1) throw Error(tag + "yüz sayısı (faces) ile owner uzunluğu tutarsız");
    if (nI > nF) throw Error(tag + "komşu sayısı yüz sayısından büyük");
    if (m.offs.front() != 0 || m.offs.back() != static_cast<i64>(m.conn.size()))
        throw Error(tag + "faceCompactList ofsetleri tutarsız");
    if (m.points.size() > z(kMax32) || nF > z(kMax32)) throw Error(tag + "bölge 2^31 nokta/yüz sınırını aşıyor");
    i64 cmax = -1;
    for (size_t f = 0; f < nF; ++f) {
        if (m.owner[f] < 0) throw Error(tag + "geçersiz sahip hücre (negatif)");
        cmax = std::max<i64>(cmax, m.owner[f]);
    }
    for (size_t f = 0; f < nI; ++f) {
        if (m.nbr[f] <= m.owner[f]) throw Error(tag + "iç yüzde komşu <= sahip");
        cmax = std::max<i64>(cmax, m.nbr[f]);
        if (f > 0 && (m.owner[f] < m.owner[f - 1] || (m.owner[f] == m.owner[f - 1] && m.nbr[f] < m.nbr[f - 1])))
            throw Error(tag + "iç yüzler üst üçgen sırada değil (sahip artan, aynı sahipte komşu artan olmalı)");
    }
    m.nCells = cmax + 1;
    if (m.nCells <= 0) throw Error(tag + "hücre yok");
    const i64 nP = static_cast<i64>(m.points.size());
    for (size_t f = 0; f < nF; ++f)
        if (m.offs[f + 1] - m.offs[f] < 3) throw Error(tag + "3'ten az noktalı yüz (" + std::to_string(f) + ")");
    for (const i32 p : m.conn)
        if (p < 0 || p >= nP) throw Error(tag + "yüz geçersiz nokta indisine başvuruyor");
    i64 covered = static_cast<i64>(nI);
    for (const Patch& p : m.patches) {
        if (p.start != covered || p.size < 0) throw Error(tag + "yama '" + p.name + "' başlangıç/boyut sırası bozuk");
        covered += p.size;
    }
    if (covered != static_cast<i64>(nF)) throw Error(tag + "sınır yamaları tüm sınır yüzlerini kapsamıyor");
}

void narrow(const std::vector<label>& src, std::vector<i32>& dst, const std::string& what) {
    dst.resize(src.size());
    for (size_t i = 0; i < src.size(); ++i) {
        if (src[i] > kMax32 || src[i] < 0) throw Error(what + ": değer 32 bit çalışma dizisi aralığı dışında");
        dst[i] = static_cast<i32>(src[i]);
    }
}

bool streamable(const std::string& dir) {
    bool ok = true;
    for (const char* n : {"points", "faces", "owner", "neighbour"}) {
        BinIn f(dir + "/" + n);
        ok = ok && f.binary();
        if (std::string(n) == "faces") ok = ok && f.cls() == "faceCompactList";
    }
    return ok;
}

RMesh readRMesh(const std::string& dir, double scale, int nT) {
    RMesh m;
    if (streamable(dir)) {
        {
            BinIn f(dir + "/points");
            f.vectors(m.points);
        }
        {
            BinIn f(dir + "/faces");
            f.labels(m.offs, "faces (ofsetler)");
            f.labels(m.conn, "faces");
            if (m.offs.empty()) m.offs.push_back(0);
        }
        {
            BinIn f(dir + "/owner");
            f.labels(m.owner, "owner");
        }
        {
            BinIn f(dir + "/neighbour");
            f.labels(m.nbr, "neighbour");
        }
        m.patches = readBoundary(dir + "/boundary");
    } else {
        PolyMeshReadOptions ro;
        ro.threads = nT;
        Mesh g = readPolyMesh(dir, ro);
        m.points.swap(g.points);
        m.offs.assign(g.faceOffsets.begin(), g.faceOffsets.end());
        std::vector<label>().swap(g.faceOffsets);
        narrow(g.faceConn, m.conn, dir + "/faces");
        std::vector<label>().swap(g.faceConn);
        narrow(g.owner, m.owner, dir + "/owner");
        narrow(g.neighbour, m.nbr, dir + "/neighbour");
        m.patches = g.patches;
    }
    validate(m, dir);
    if (scale != 1.0)
        for (auto& p : m.points) p *= scale;
    return m;
}

// Sayım geçişi: yalnız sahip/komşu + başlık sayıları (ikili); ascii girdide tam okuma
struct ArtCounts {
    i64 nCells = 0, nFaces = 0, nI = 0, nPoints = 0;
    std::vector<Patch> patches;
    std::uint64_t bytes = 0;
};

ArtCounts countArtifact(const std::string& dir, int nT) {
    ArtCounts a;
    for (const char* n : {"points", "faces", "owner", "neighbour", "boundary"}) {
        std::error_code ec;
        const auto sz = fs::file_size(dir + "/" + n, ec);
        if (!ec) a.bytes += static_cast<std::uint64_t>(sz);
    }
    if (!streamable(dir)) {
        RMesh m = readRMesh(dir, 1.0, nT);
        a.nCells = m.nCells;
        a.nFaces = static_cast<i64>(m.nF());
        a.nI = static_cast<i64>(m.nI());
        a.nPoints = static_cast<i64>(m.points.size());
        a.patches = m.patches;
        return a;
    }
    {
        BinIn f(dir + "/points");
        a.nPoints = static_cast<i64>(f.count());
    }
    std::vector<i32> own, nbr;
    {
        BinIn f(dir + "/owner");
        f.labels(own, "owner");
    }
    {
        BinIn f(dir + "/neighbour");
        f.labels(nbr, "neighbour");
    }
    i64 cmax = -1;
    for (const i32 c : own) cmax = std::max<i64>(cmax, c);
    for (const i32 c : nbr) cmax = std::max<i64>(cmax, c);
    a.nCells = cmax + 1;
    a.nFaces = static_cast<i64>(own.size());
    a.nI = static_cast<i64>(nbr.size());
    a.patches = readBoundary(dir + "/boundary");
    if (a.nCells <= 0) throw Error(dir + ": hücre yok");
    return a;
}

// approxCellCentres / decomp_tool cellCentres ile BİT AYNI (yüz sırasıyla birikim)
std::vector<Vec3> cellCentres(const RMesh& m) {
    const size_t nC = z(m.nCells), nF = m.nF(), nI = m.nI();
    std::vector<Vec3> c(nC);
    std::vector<i32> cnt(nC, 0);
    for (size_t f = 0; f < nF; ++f) {
        Vec3 s;
        const i32* fp = m.conn.data() + m.offs[f];
        const size_t ns = m.faceSize(f);
        for (size_t k = 0; k < ns; ++k) s += m.points[z(fp[k])];
        s /= scalar(static_cast<label>(ns));
        const size_t o = z(m.owner[f]);
        c[o] += s;
        ++cnt[o];
        if (f < nI) {
            const size_t n = z(m.nbr[f]);
            c[n] += s;
            ++cnt[n];
        }
    }
    for (size_t i = 0; i < nC; ++i) c[i] /= scalar(std::max<label>(1, static_cast<label>(cnt[i])));
    return c;
}

// bağlı bileşen etiketleri (BFS); döner: bileşen sayısı
int componentLabels(const CompactCellGraph& g, std::vector<i32>& comp) {
    const size_t n = z(g.nCells());
    comp.assign(n, -1);
    std::vector<i32> q;
    int nc = 0;
    for (size_t s = 0; s < n; ++s) {
        if (comp[s] >= 0) continue;
        q.clear();
        q.push_back(static_cast<i32>(s));
        comp[s] = nc;
        for (size_t h = 0; h < q.size(); ++h) {
            const size_t c = z(q[h]);
            for (i64 k = g.xadj[c]; k < g.xadj[c + 1]; ++k) {
                const size_t d = z(g.adj[z(k)]);
                if (comp[d] < 0) {
                    comp[d] = nc;
                    q.push_back(static_cast<i32>(d));
                }
            }
        }
        ++nc;
    }
    return nc;
}

// ---------------------------------------------------------------------------------------------------------------------
// Arayüz tabloları
// ---------------------------------------------------------------------------------------------------------------------
struct Side {
    int inst = -1, patch = -1;
    std::vector<i64> offs;      // yüz başına nokta ofseti (yama içinde)
    std::vector<i32> pts;       // yerel noktalar
    std::vector<Vec3> X;        // dönüşmüş koordinatlar (pts ile paralel)
    std::vector<i32> cell;      // yerel hücre
    std::vector<i32> part;      // yerel parça
    std::vector<i64> cntLE;     // sahip <= hücre olan bölge iç yüzü sayısı
    std::vector<i32> comp;      // bağlı bileşen
};

struct Iface {
    RegionInterfaceSpec spec;
    Side s[2];
    std::vector<i32> shift;        // B[k] = A[(shift - k) mod n]
    std::vector<i64> cntSelf;      // öz-arayüz: (sahip, komşu) <= anahtar olan bölge iç yüzü sayısı
    std::vector<signed char> ownA; // global sahip A tarafında mı
    std::vector<label> gface;      // global yüz numarası
    long long notBitIdentical = 0;
    double maxRel = 0;
};

struct UF {
    std::vector<i32> parent;
    i32 find(i32 x) {
        while (parent[z(x)] != x) {
            parent[z(x)] = parent[z(parent[z(x)])];
            x = parent[z(x)];
        }
        return x;
    }
};

std::string isoTime(std::time_t t) {
    const std::tm* tmv = std::gmtime(&t);
    if (!tmv) return "";
    char b[32];
    std::strftime(b, sizeof b, "%Y-%m-%dT%H:%M:%SZ", tmv);
    return b;
}

std::string fileTimeUtc(const std::string& p) {
    std::error_code ec;
    const auto ft = fs::last_write_time(p, ec);
    if (ec) return "";
    const auto sys = std::chrono::system_clock::now() +
                     std::chrono::duration_cast<std::chrono::system_clock::duration>(ft - fs::file_time_type::clock::now());
    return isoTime(static_cast<std::time_t>(std::chrono::duration_cast<std::chrono::seconds>(sys.time_since_epoch()).count()));
}

void checkNoProcessorDirs(const std::string& root) {
    std::error_code ec;
    if (!fs::is_directory(root, ec)) return;
    std::vector<std::string> ex;
    for (const auto& e : fs::directory_iterator(root, ec)) {
        const std::string n = e.path().filename().string();
        if (n.size() > 9 && n.compare(0, 9, "processor") == 0 &&
            std::all_of(n.begin() + 9, n.end(), [](char c) { return c >= '0' && c <= '9'; }) && e.is_directory(ec))
            ex.push_back(n);
    }
    if (ex.empty()) return;
    std::sort(ex.begin(), ex.end());
    std::string list;
    for (size_t i = 0; i < ex.size() && i < 5; ++i) list += (i ? ", " : "") + ex[i];
    if (ex.size() > 5) list += ", ... (" + std::to_string(ex.size()) + " dizin)";
    throw Error("vaka kökünde önceki ayrıştırmaya ait processor dizinleri var (" + root + ": " + list +
                "). Araç üzerine yazmaz ve hiçbir şey silmez: eski processor* dizinlerini (ve decomp.json'u) silin ya da "
                "taşıyın, sonra yeniden çalıştırın.");
}

void writeTextAtomic(const std::string& file, const std::string& text) {
    const std::string tmp = file + ".tmp";
    {
        std::ofstream o(tmp, std::ios::binary | std::ios::trunc);
        if (!o) throw Error("yazılamadı: " + tmp);
        o.write(text.data(), static_cast<std::streamsize>(text.size()));
        o.close();
        if (!o) throw Error("yazma hatası: " + tmp);
    }
    std::error_code ec;
    fs::rename(tmp, file, ec);
    if (ec) throw Error("yeniden adlandırılamadı: " + tmp + " -> " + file + " (" + ec.message() + ")");
}

Json vecJson(const Vec3& v) {
    Json a = Json::array();
    a.push(v.x);
    a.push(v.y);
    a.push(v.z);
    return a;
}

Json transformJson(const RegionTransform& t) {
    Json j = Json::object();
    switch (t.kind) {
        case RegionTransform::Kind::Identity: j.set("type", "identity"); break;
        case RegionTransform::Kind::Translation:
            j.set("type", "translation");
            j.set("vector", vecJson(t.shift));
            break;
        case RegionTransform::Kind::Rotation:
            j.set("type", "rotation");
            j.set("axis", vecJson(t.axis));
            j.set("origin", vecJson(t.origin));
            j.set("angle_deg", t.angleDeg);
            break;
    }
    return j;
}

// parça sayısı dağıtımı: sabitler korunur; kalan parçalar en büyük (hücre/parça) yüküne tek tek verilir
std::vector<int> allocateParts(const std::vector<i64>& cells, const std::vector<int>& fixed, int P) {
    const size_t n = cells.size();
    std::vector<int> np(n, 0);
    long long used = 0;
    size_t nFree = 0;
    for (size_t i = 0; i < n; ++i) {
        if (fixed[i] > 0) {
            np[i] = fixed[i];
            used += fixed[i];
        } else {
            np[i] = 1;
            ++used;
            ++nFree;
        }
    }
    if (used > P)
        throw Error("--decompose " + std::to_string(P) + ": örnek sayısı / sabit parça sayıları (" + std::to_string(used) +
                    " parça gerekli) toplam parça sayısını aşıyor");
    if (nFree == 0 && used != P)
        throw Error("--decompose " + std::to_string(P) + ": tüm örneklerde 'parts' verilmiş ve toplamı (" +
                    std::to_string(used) + ") N'e eşit değil");
    for (long long k = used; k < P; ++k) {
        size_t best = n;
        for (size_t i = 0; i < n; ++i) {
            if (fixed[i] > 0 || np[i] >= cells[i]) continue;
            // cells[i]/np[i] > cells[best]/np[best]  (tamsayı çapraz çarpım; eşitlikte küçük indis)
            if (best == n || static_cast<double>(cells[i]) * np[best] > static_cast<double>(cells[best]) * np[i]) best = i;
        }
        if (best == n) throw Error("--decompose: parça sayısı toplam hücre sayısından büyük");
        ++np[best];
    }
    for (size_t i = 0; i < n; ++i)
        if (np[i] > cells[i]) throw Error("örnek " + std::to_string(i) + ": parça sayısı hücre sayısından büyük");
    return np;
}

}  // namespace

// ---------------------------------------------------------------------------------------------------------------------
// Dönüşüm
// ---------------------------------------------------------------------------------------------------------------------
void RegionTransform::finalize() {
    if (kind != Kind::Rotation) return;
    const double len = std::sqrt(axis.x * axis.x + axis.y * axis.y + axis.z * axis.z);
    if (!(len > 0) || !std::isfinite(len)) throw Error("dönme ekseni sıfır ya da geçersiz");
    if (!std::isfinite(angleDeg)) throw Error("dönme açısı geçersiz");
    const double nx = axis.x / len, ny = axis.y / len, nz = axis.z / len;
    const double th = angleDeg * (3.14159265358979323846 / 180.0);
    const double c = std::cos(th), s = std::sin(th), t = 1.0 - c;
    R[0][0] = c + t * nx * nx;
    R[0][1] = t * nx * ny - s * nz;
    R[0][2] = t * nx * nz + s * ny;
    R[1][0] = t * ny * nx + s * nz;
    R[1][1] = c + t * ny * ny;
    R[1][2] = t * ny * nz - s * nx;
    R[2][0] = t * nz * nx - s * ny;
    R[2][1] = t * nz * ny + s * nx;
    R[2][2] = c + t * nz * nz;
}

Vec3 RegionTransform::apply(const Vec3& p) const {
    switch (kind) {
        case Kind::Identity: return p;
        case Kind::Translation: return Vec3(p.x + shift.x, p.y + shift.y, p.z + shift.z);
        case Kind::Rotation: {
            const double dx = p.x - origin.x, dy = p.y - origin.y, dz = p.z - origin.z;
            return Vec3(origin.x + ((R[0][0] * dx + R[0][1] * dy) + R[0][2] * dz),
                        origin.y + ((R[1][0] * dx + R[1][1] * dy) + R[1][2] * dz),
                        origin.z + ((R[2][0] * dx + R[2][1] * dy) + R[2][2] * dz));
        }
    }
    return p;
}

std::string RegionTransform::describe() const {
    char b[256];
    switch (kind) {
        case Kind::Identity: return "özdeş";
        case Kind::Translation: std::snprintf(b, sizeof b, "öteleme (%g %g %g)", shift.x, shift.y, shift.z); return b;
        case Kind::Rotation:
            std::snprintf(b, sizeof b, "dönme %g° eksen (%g %g %g) merkez (%g %g %g)", angleDeg, axis.x, axis.y, axis.z,
                          origin.x, origin.y, origin.z);
            return b;
    }
    return "";
}

// ---------------------------------------------------------------------------------------------------------------------
// Manifest
// ---------------------------------------------------------------------------------------------------------------------
RegionsManifest readRegionsManifest(const std::string& file) {
    RegionsManifest man;
    man.file = file;
    {
        std::error_code ec;
        const fs::path ap = fs::absolute(file, ec);
        man.file = ec ? file : ap.lexically_normal().generic_string();
        man.dir = fs::path(man.file).parent_path().generic_string();
        if (man.dir.empty()) man.dir = ".";
    }
    std::error_code ec;
    if (!fs::is_regular_file(file, ec)) throw Error("bölge manifesti bulunamadı: " + file);
    const Json j = Json::parseFile(file);
    const std::string tag = "bölge manifesti (" + file + "): ";
    if (!j.isObject()) throw Error(tag + "üst düzey nesne bekleniyordu");
    auto unknown = [&](const Json& o, const std::vector<std::string>& known, const std::string& where) {
        for (const auto& kv : o.items())
            if (std::find(known.begin(), known.end(), kv.first) == known.end())
                man.warnings.push_back("bilinmeyen anahtar '" + where + kv.first + "' (yok sayıldı)");
    };
    // v1 (docs/SOZLESME.md (f), ortak sözleşme polymesher/docs/bolgeli_ag_sozlesmesi.md): "regions" (polyMesher bölge
    // kaynakları, parmak izi, kesim) ve "contract" OSCAR'ca okunmaz, uyarısız kabul edilir
    unknown(j, {"schema", "contract", "scale", "root", "match_tolerance", "instances", "interfaces", "note", "regions"}, "");
    if (j.has("schema")) {
        const std::string s = j["schema"].str();
        if (s.rfind("oscar-private-regions/", 0) != 0) throw Error(tag + "şema tanınmadı ('" + s + "')");
        if (s != "oscar-private-regions/1") throw Error(tag + "şema sürümü desteklenmiyor ('" + s + "'; bu ikili oscar-private-regions/1 okur)");
    }
    if (j.has("regions") && !j["regions"].isObject()) throw Error(tag + "'regions' nesne olmalı (bölge adı -> kaynak bilgisi)");
    auto absOf = [&](const std::string& p) {
        const bool abs = !p.empty() && (p[0] == '/' || p[0] == '\\' || (p.size() > 1 && p[1] == ':'));
        return abs ? p : man.dir + "/" + p;
    };
    man.scale = j.num("scale", 1.0);
    if (!(man.scale > 0) || !std::isfinite(man.scale)) throw Error(tag + "scale > 0 olmalı");
    man.matchTol = j.num("match_tolerance", 1e-6);
    if (!(man.matchTol > 0) || man.matchTol > 0.1) throw Error(tag + "match_tolerance (0, 0.1] aralığında olmalı");
    if (j.has("root")) man.root = absOf(j["root"].str());
    const Json& ins = j["instances"];
    if (!ins.isArray() || ins.size() == 0) throw Error(tag + "'instances' boş olmayan bir dizi olmalı");
    auto readVec = [&](const Json& o, const std::string& k, const std::string& where, bool required, Vec3 d) {
        if (!o.has(k)) {
            if (required) throw Error(tag + where + "." + k + " gerekli");
            return d;
        }
        const Json& a = o[k];
        if (!a.isArray() || a.size() != 3 || !a[0].isNumber() || !a[1].isNumber() || !a[2].isNumber())
            throw Error(tag + where + "." + k + " [x,y,z] olmalı");
        return Vec3(a[0].num(), a[1].num(), a[2].num());
    };
    for (size_t i = 0; i < ins.size(); ++i) {
        const Json& o = ins[i];
        const std::string where = "instances[" + std::to_string(i) + "]";
        if (!o.isObject()) throw Error(tag + where + " nesne olmalı");
        unknown(o, {"name", "path", "transform", "parts", "region", "note"}, where + ".");
        if (o.has("region") && j.has("regions") && !j["regions"].has(o["region"].str()))
            man.warnings.push_back(where + ".region '" + o["region"].str() + "' 'regions' içinde yok");
        RegionInstance r;
        r.name = o.str("name", "i" + std::to_string(i));
        if (r.name.empty()) throw Error(tag + where + ".name boş olamaz");
        for (const auto& q : man.instances)
            if (q.name == r.name) throw Error(tag + "örnek adı tekrarlanıyor: '" + r.name + "'");
        if (!o.has("path") || !o["path"].isString()) throw Error(tag + where + ".path (polyMesh dizini) gerekli");
        r.pathRaw = o["path"].str();
        r.meshDir = resolveMeshDir(absOf(r.pathRaw));
        {
            std::error_code ec2;
            const fs::path cp = fs::weakly_canonical(r.meshDir, ec2);
            r.meshDir = ec2 ? fs::path(r.meshDir).lexically_normal().generic_string() : cp.generic_string();
        }
        if (o.has("parts")) {
            const double p = o["parts"].num();
            if (!(p >= 1) || p != std::floor(p) || p > 65535) throw Error(tag + where + ".parts 1..65535 tamsayı olmalı");
            r.partsOverride = static_cast<int>(p);
        }
        if (o.has("transform")) {
            const Json& t = o["transform"];
            const std::string tw = where + ".transform";
            if (!t.isObject()) throw Error(tag + tw + " nesne olmalı");
            const std::string type = t.str("type", "identity");
            if (type == "identity") {
                unknown(t, {"type"}, tw + ".");
                r.tf.kind = RegionTransform::Kind::Identity;
            } else if (type == "rotation") {
                unknown(t, {"type", "axis", "origin", "angle_deg"}, tw + ".");
                r.tf.kind = RegionTransform::Kind::Rotation;
                r.tf.axis = readVec(t, "axis", tw, true, Vec3());
                r.tf.origin = readVec(t, "origin", tw, false, Vec3(0, 0, 0));
                if (!t.has("angle_deg") || !t["angle_deg"].isNumber()) throw Error(tag + tw + ".angle_deg gerekli");
                r.tf.angleDeg = t["angle_deg"].num();
                try {
                    r.tf.finalize();
                } catch (const Error& e) {
                    throw Error(tag + tw + ": " + e.what());
                }
            } else if (type == "translation") {
                unknown(t, {"type", "vector"}, tw + ".");
                r.tf.kind = RegionTransform::Kind::Translation;
                r.tf.shift = readVec(t, "vector", tw, true, Vec3());
            } else {
                throw Error(tag + tw + ".type: identity | rotation | translation");
            }
        }
        man.instances.push_back(r);
    }
    auto instRef = [&](const Json& v, const std::string& where) -> int {
        if (v.isNumber()) {
            const double d = v.num();
            if (d < 0 || d != std::floor(d) || d >= static_cast<double>(man.instances.size()))
                throw Error(tag + where + ": örnek indisi geçersiz");
            return static_cast<int>(d);
        }
        const std::string n = v.str();
        for (size_t i = 0; i < man.instances.size(); ++i)
            if (man.instances[i].name == n) return static_cast<int>(i);
        throw Error(tag + where + ": örnek bulunamadı ('" + n + "')");
    };
    const Json& ifs = j["interfaces"];
    if (j.has("interfaces") && !ifs.isArray()) throw Error(tag + "'interfaces' dizi olmalı");
    for (size_t i = 0; i < ifs.size(); ++i) {
        const Json& o = ifs[i];
        const std::string where = "interfaces[" + std::to_string(i) + "]";
        if (!o.isObject()) throw Error(tag + where + " nesne olmalı");
        unknown(o, {"id", "a", "b", "note", "kind", "pmif", "writer", "n_faces", "pmif_poly_sha256"}, where + ".");
        if (o.has("kind")) {
            const std::string k = o["kind"].str();
            if (k != "region" && k != "periodic") throw Error(tag + where + ".kind: region | periodic");
        }
        RegionInterfaceSpec s;
        if (o["id"].isNumber()) {
            std::ostringstream ss;
            ss << o["id"].num();
            s.id = ss.str();
        } else {
            s.id = o.str("id", std::to_string(i));
        }
        for (const auto& q : man.interfaces)
            if (q.id == s.id) throw Error(tag + "arayüz id tekrarlanıyor: '" + s.id + "'");
        for (int k = 0; k < 2; ++k) {
            const char* sk = k == 0 ? "a" : "b";
            const Json& e = o[sk];
            if (!e.isObject() || !e.has("instance") || !e.has("patch"))
                throw Error(tag + where + "." + sk + " {instance, patch} olmalı");
            unknown(e, {"instance", "patch"}, where + "." + sk + ".");
            (k == 0 ? s.a : s.b) = instRef(e["instance"], where + "." + sk + ".instance");
            (k == 0 ? s.patchA : s.patchB) = e["patch"].str();
        }
        if (s.a == s.b && s.patchA == s.patchB) throw Error(tag + where + ": a ve b aynı yama");
        man.interfaces.push_back(s);
    }
    return man;
}

// ---------------------------------------------------------------------------------------------------------------------
// Ana akış
// ---------------------------------------------------------------------------------------------------------------------
RegionsDecomposeReport decomposeRegions(const RegionsManifest& man, const std::string& outRoot,
                                        const RegionsDecomposeOptions& opt) {
    const int P = opt.nParts;
    if (P < 1) throw Error("--decompose: parça sayısı >= 1 olmalı");
    checkNoProcessorDirs(outRoot);
    const int nT = resolveThreads(opt.nThreads);
    const size_t nInst = man.instances.size();
    RegionsDecomposeReport rep;
    rep.root = outRoot;
    rep.nParts = P;
    auto t0 = Clock::now();

    // ---- A. artefaktlar ve sayımlar
    std::vector<std::string> artDir;
    std::vector<int> artOf(nInst);
    for (size_t i = 0; i < nInst; ++i) {
        const auto it = std::find(artDir.begin(), artDir.end(), man.instances[i].meshDir);
        artOf[i] = static_cast<int>(it - artDir.begin());
        if (it == artDir.end()) artDir.push_back(man.instances[i].meshDir);
    }
    std::vector<ArtCounts> art;
    for (const auto& d : artDir) art.push_back(countArtifact(d, nT));
    auto patchIdx = [&](int inst, const std::string& name) {
        const auto& ps = art[z(artOf[z(inst)])].patches;
        for (size_t p = 0; p < ps.size(); ++p)
            if (ps[p].name == name) return static_cast<int>(p);
        throw Error("arayüz: örnek '" + man.instances[z(inst)].name + "' (" + man.instances[z(inst)].meshDir +
                    ") içinde yama yok: '" + name + "'");
    };
    // örnek başına yerel yama -> arayüz tarafı (q*2+taraf) ya da -1
    std::vector<std::vector<int>> sideOf(nInst);
    for (size_t i = 0; i < nInst; ++i) sideOf[i].assign(art[z(artOf[i])].patches.size(), -1);
    const size_t nQ = man.interfaces.size();
    std::vector<Iface> IF(nQ);
    for (size_t q = 0; q < nQ; ++q) {
        IF[q].spec = man.interfaces[q];
        const RegionInterfaceSpec& s = IF[q].spec;
        const int pa = patchIdx(s.a, s.patchA), pb = patchIdx(s.b, s.patchB);
        for (int k = 0; k < 2; ++k) {
            const int inst = k == 0 ? s.a : s.b, p = k == 0 ? pa : pb;
            int& slot = sideOf[z(inst)][z(p)];
            if (slot >= 0)
                throw Error("arayüz '" + s.id + "': örnek '" + man.instances[z(inst)].name + "' yaması '" +
                            art[z(artOf[z(inst)])].patches[z(p)].name + "' birden çok arayüzde kullanılıyor");
            slot = static_cast<int>(2 * q) + k;
            IF[q].s[k].inst = inst;
            IF[q].s[k].patch = p;
        }
        const i64 na = art[z(artOf[z(s.a)])].patches[z(pa)].size, nb = art[z(artOf[z(s.b)])].patches[z(pb)].size;
        if (na != nb)
            throw Error("arayüz '" + s.id + "': yüz sayıları farklı (" + man.instances[z(s.a)].name + "/" + s.patchA + " " +
                        std::to_string(na) + ", " + man.instances[z(s.b)].name + "/" + s.patchB + " " +
                        std::to_string(nb) + ")");
    }
    std::vector<i64> instCells(nInst);
    std::vector<int> fixed(nInst);
    for (size_t i = 0; i < nInst; ++i) {
        instCells[i] = art[z(artOf[i])].nCells;
        fixed[i] = man.instances[i].partsOverride;
    }
    const std::vector<int> nPartsI = allocateParts(instCells, fixed, P);
    std::vector<i64> cellOff(nInst + 1, 0);
    std::vector<int> partOff(nInst + 1, 0);
    for (size_t i = 0; i < nInst; ++i) {
        cellOff[i + 1] = cellOff[i] + instCells[i];
        partOff[i + 1] = partOff[i] + nPartsI[i];
    }
    const i64 nCellsG = cellOff[nInst];
    for (size_t i = 0; i < nInst; ++i)
        if (nPartsI[i] > 65535) throw Error("örnek başına en çok 65535 parça");
    rep.tCount = secondsSince(t0);
    if (opt.verbose) {
        std::printf("Bölgeler: %llu örnek, %llu artefakt, %llu arayüz; toplam %lld hücre; okuma (sayım) %.2f s\n",
                    static_cast<unsigned long long>(nInst), static_cast<unsigned long long>(artDir.size()),
                    static_cast<unsigned long long>(nQ), static_cast<long long>(nCellsG), rep.tCount);
        for (size_t i = 0; i < nInst; ++i)
            std::printf("  örnek %-12s %10lld hücre -> %4d parça [%d..%d]  %s\n", man.instances[i].name.c_str(),
                        static_cast<long long>(instCells[i]), nPartsI[i], partOff[i], partOff[i + 1] - 1,
                        man.instances[i].tf.describe().c_str());
    }

    // ---- B. bölümleme (her (artefakt, N_r) bir kez) + arayüz tarafı verileri
    t0 = Clock::now();
    std::vector<std::pair<int, int>> groups;   // (artefakt, N_r)
    std::vector<int> groupOf(nInst);
    for (size_t i = 0; i < nInst; ++i) {
        const std::pair<int, int> key(artOf[i], nPartsI[i]);
        const auto it = std::find(groups.begin(), groups.end(), key);
        groupOf[i] = static_cast<int>(it - groups.begin());
        if (it == groups.end()) groups.push_back(key);
    }
    std::vector<std::vector<std::uint16_t>> partCache(groups.size());
    std::vector<std::vector<int>> grpComponents(groups.size());   // parça başına bileşen
    std::vector<int> grpGraphComps(groups.size());
    std::vector<int> compBase(nInst + 1, 0);
    for (size_t gi = 0; gi < groups.size(); ++gi) {
        const int a = groups[gi].first, nr = groups[gi].second;
        RMesh m = readRMesh(artDir[z(a)], man.scale, nT);
        std::vector<int> part;
        std::vector<i32> comp;
        {
            std::vector<Vec3> centres = cellCentres(m);
            CompactCellGraph graph = buildCompactCellGraph(label(m.nCells), label(m.nI()), m.owner.data(), m.nbr.data(), nT);
            PartOptions po = opt.part;
            po.nThreads = nT;
            part = partition(centres, graph, nr, opt.method, po);
            std::vector<Vec3>().swap(centres);
            const PartStats st = partitionStats(graph, po.cellWeights, part, nr, nT);
            grpComponents[gi] = st.nComponents;
            grpGraphComps[gi] = componentLabels(graph, comp);
        }
        auto& pc = partCache[gi];
        pc.resize(part.size());
        for (size_t c = 0; c < part.size(); ++c) pc[c] = static_cast<std::uint16_t>(part[c]);
        // bu gruptaki örneklerin arayüz tarafları
        for (size_t i = 0; i < nInst; ++i) {
            if (groupOf[i] != static_cast<int>(gi)) continue;
            const RegionTransform& tf = man.instances[i].tf;
            for (size_t p = 0; p < sideOf[i].size(); ++p) {
                const int sl = sideOf[i][p];
                if (sl < 0) continue;
                Side& S = IF[z(sl / 2)].s[sl % 2];
                const Patch& pt = m.patches[p];
                const size_t nf = z(pt.size);
                S.offs.assign(1, 0);
                S.offs.reserve(nf + 1);
                S.cell.resize(nf);
                S.part.resize(nf);
                S.cntLE.resize(nf);
                S.comp.resize(nf);
                for (size_t k = 0; k < nf; ++k) {
                    const size_t f = z(pt.start) + k;
                    const i32* fp = m.conn.data() + m.offs[f];
                    for (size_t q = 0; q < m.faceSize(f); ++q) {
                        S.pts.push_back(fp[q]);
                        S.X.push_back(tf.apply(m.points[z(fp[q])]));
                    }
                    S.offs.push_back(static_cast<i64>(S.pts.size()));
                    const i32 c = m.owner[f];
                    S.cell[k] = c;
                    S.part[k] = part[z(c)];
                    S.cntLE[k] = static_cast<i64>(std::upper_bound(m.owner.begin(), m.owner.begin() +
                                                                   static_cast<std::ptrdiff_t>(m.nI()), c) - m.owner.begin());
                    S.comp[k] = comp[z(c)];
                }
            }
            // öz-arayüz: (min, max) hücre çifti anahtarıyla sayım
            for (auto& F : IF) {
                if (F.spec.a != static_cast<int>(i) || F.spec.b != static_cast<int>(i)) continue;
                const size_t nf = F.s[0].cell.size();
                F.cntSelf.resize(nf);
                for (size_t k = 0; k < nf; ++k) {
                    const i32 co = std::min(F.s[0].cell[k], F.s[1].cell[k]), cn = std::max(F.s[0].cell[k], F.s[1].cell[k]);
                    if (co == cn) throw Error("arayüz '" + F.spec.id + "': yüz " + std::to_string(k) + " iki tarafta aynı hücre");
                    const auto b0 = m.owner.begin(), e0 = m.owner.begin() + static_cast<std::ptrdiff_t>(m.nI());
                    const auto lo = std::lower_bound(b0, e0, co), hi = std::upper_bound(lo, e0, co);
                    const auto nb = m.nbr.begin() + (lo - b0), ne = m.nbr.begin() + (hi - b0);
                    F.cntSelf[k] = static_cast<i64>(lo - b0) + static_cast<i64>(std::upper_bound(nb, ne, cn) - nb);
                }
            }
        }
        if (opt.verbose)
            std::printf("  bölümleme: %s -> %d parça (%s), %lld örnekte kullanılıyor\n", artDir[z(a)].c_str(), nr,
                        partMethodName(opt.method),
                        static_cast<long long>(std::count(groupOf.begin(), groupOf.end(), static_cast<int>(gi))));
    }
    for (size_t i = 0; i < nInst; ++i) compBase[i + 1] = compBase[i] + grpGraphComps[z(groupOf[i])];
    rep.tPartition = secondsSince(t0);

    // ---- eşleme (kaydırma s), birleşim-bul, numaralama
    t0 = Clock::now();
    std::vector<i64> nDropped(nInst, 0);
    std::vector<std::vector<std::pair<i32, i32>>> dropped(nInst);   // örnek: (yerel nokta, temsilci düğüm), noktaya göre
    UF uf;
    std::vector<int> nodeInst;
    std::vector<i32> nodePt;
    std::vector<Vec3> nodeX;
    {
        std::unordered_map<std::uint64_t, i32> nodeId;
        auto node = [&](int inst, i32 p, const Vec3& x) {
            const std::uint64_t key = (static_cast<std::uint64_t>(inst) << 32) | static_cast<std::uint32_t>(p);
            const auto it = nodeId.find(key);
            if (it != nodeId.end()) return it->second;
            const i32 id = static_cast<i32>(nodeInst.size());
            nodeId.emplace(key, id);
            nodeInst.push_back(inst);
            nodePt.push_back(p);
            nodeX.push_back(x);
            uf.parent.push_back(id);
            return id;
        };
        auto nodeLess = [&](i32 a, i32 b) {
            return nodeInst[z(a)] < nodeInst[z(b)] || (nodeInst[z(a)] == nodeInst[z(b)] && nodePt[z(a)] < nodePt[z(b)]);
        };
        for (auto& F : IF) {
            const Side &A = F.s[0], &B = F.s[1];
            const size_t nf = A.cell.size();
            F.shift.resize(nf);
            for (size_t k = 0; k < nf; ++k) {
                const size_t a0 = z(A.offs[k]), b0 = z(B.offs[k]);
                const size_t n = z(A.offs[k + 1] - A.offs[k]);
                if (z(B.offs[k + 1] - B.offs[k]) != n)
                    throw Error("arayüz '" + F.spec.id + "': yüz " + std::to_string(k) + " nokta sayıları farklı (" +
                                std::to_string(n) + " / " + std::to_string(B.offs[k + 1] - B.offs[k]) + ")");
                double L = 0;
                for (size_t m = 1; m < n; ++m) L = std::max(L, mag(A.X[a0 + m] - A.X[a0]));
                size_t s = 0;
                double best = GREAT;
                for (size_t j = 0; j < n; ++j) {
                    const double d = mag(B.X[b0] - A.X[a0 + j]);
                    if (d < best) {
                        best = d;
                        s = j;
                    }
                }
                double worst = 0;
                for (size_t m = 0; m < n; ++m) {
                    const size_t am = a0 + (s + n - m) % n;
                    const Vec3& xa = A.X[am];
                    const Vec3& xb = B.X[b0 + m];
                    worst = std::max(worst, mag(xb - xa));
                    if (std::memcmp(&xa, &xb, sizeof(Vec3)) != 0) ++F.notBitIdentical;
                }
                const double rel = worst / std::max(L, VSMALL);
                F.maxRel = std::max(F.maxRel, rel);
                if (rel > man.matchTol) {
                    // aynı yönlü (ters çevrilmemiş) eşleşme mi? anlaşılır ileti için yokla
                    double same = 0;
                    for (size_t m = 0; m < n; ++m) same = std::max(same, mag(B.X[b0 + m] - A.X[a0 + (s + m) % n]));
                    throw Error("arayüz '" + F.spec.id + "': yüz " + std::to_string(k) +
                                " noktaları eşleşmiyor (bağıl sapma " + std::to_string(rel) + " > " +
                                std::to_string(man.matchTol) + ")" +
                                (same / std::max(L, VSMALL) <= man.matchTol
                                     ? "; yüzler AYNI yönde — her taraf kendi hücresinden dışarı bakmalı (ters sıra)"
                                     : "; dönüşümü ve yama sırasını denetleyin"));
                }
                F.shift[k] = static_cast<i32>(s);
                for (size_t m = 0; m < n; ++m) {
                    const size_t am = a0 + (s + n - m) % n;
                    const i32 na = node(A.inst, A.pts[am], A.X[am]);
                    const i32 nb = node(B.inst, B.pts[b0 + m], B.X[b0 + m]);
                    i32 ra = uf.find(na), rb = uf.find(nb);
                    if (ra == rb) continue;
                    if (nodeLess(rb, ra)) std::swap(ra, rb);
                    uf.parent[z(rb)] = ra;   // temsilci = en küçük (örnek, nokta)
                }
            }
            // koordinat tabloları artık gereksiz
            for (int t = 0; t < 2; ++t) {
                std::vector<Vec3>().swap(F.s[t].X);
            }
        }
    }
    for (size_t nd = 0; nd < nodeInst.size(); ++nd) {
        const i32 r = uf.find(static_cast<i32>(nd));
        if (r != static_cast<i32>(nd)) dropped[z(nodeInst[nd])].push_back({nodePt[nd], r});
    }
    std::vector<i64> pointOff(nInst + 1, 0);
    for (size_t i = 0; i < nInst; ++i) {
        std::sort(dropped[i].begin(), dropped[i].end());
        nDropped[i] = static_cast<i64>(dropped[i].size());
        pointOff[i + 1] = pointOff[i] + art[z(artOf[i])].nPoints - nDropped[i];
    }
    const i64 nPointsG = pointOff[nInst];
    auto keptGid = [&](size_t inst, i32 p) -> label {   // temsilci (atılmamış) nokta
        const auto& d = dropped[inst];
        const auto it = std::lower_bound(d.begin(), d.end(), std::pair<i32, i32>(p, std::numeric_limits<i32>::min()));
        return pointOff[inst] + p - static_cast<i64>(it - d.begin());
    };
    std::vector<label> repGid(nodeInst.size(), -1);
    for (size_t nd = 0; nd < nodeInst.size(); ++nd)
        if (uf.find(static_cast<i32>(nd)) == static_cast<i32>(nd)) repGid[nd] = keptGid(z(nodeInst[nd]), nodePt[nd]);

    // arayüz sahipliği, örnek blokları, global yüz numaraları
    struct OKey {
        label go, gn;
        int q;
        i32 k;
    };
    std::vector<std::vector<OKey>> owned(nInst);
    for (size_t q = 0; q < nQ; ++q) {
        Iface& F = IF[q];
        const size_t nf = F.s[0].cell.size();
        F.ownA.resize(nf);
        for (size_t k = 0; k < nf; ++k) {
            const label ga = cellOff[z(F.s[0].inst)] + F.s[0].cell[k], gb = cellOff[z(F.s[1].inst)] + F.s[1].cell[k];
            if (ga == gb) throw Error("arayüz '" + F.spec.id + "': yüz " + std::to_string(k) + " iki tarafta aynı hücre");
            F.ownA[k] = ga < gb ? 1 : 0;
            const int oi = ga < gb ? F.s[0].inst : F.s[1].inst;
            owned[z(oi)].push_back({std::min(ga, gb), std::max(ga, gb), static_cast<int>(q), static_cast<i32>(k)});
        }
    }
    std::vector<label> FB(nInst + 1, 0);
    for (size_t i = 0; i < nInst; ++i) {
        auto& L = owned[i];
        std::sort(L.begin(), L.end(), [](const OKey& a, const OKey& b) {
            return std::tie(a.go, a.gn, a.q, a.k) < std::tie(b.go, b.gn, b.q, b.k);
        });
        FB[i + 1] = FB[i] + art[z(artOf[i])].nI + static_cast<i64>(L.size());
    }
    const label nIntG = FB[nInst];
    for (size_t i = 0; i < nInst; ++i) {
        const auto& L = owned[i];
        for (size_t r = 0; r < L.size(); ++r) {
            Iface& F = IF[z(L[r].q)];
            const size_t k = z(L[r].k);
            const bool self = F.s[0].inst == F.s[1].inst;
            i64 before;
            if (self) before = F.cntSelf[k];
            else before = F.s[F.ownA[k] ? 0 : 1].cntLE[k];
            if (F.gface.empty()) F.gface.assign(F.s[0].cell.size(), -1);
            F.gface[k] = FB[i] + before + static_cast<label>(r);
        }
    }
    // global yamalar
    std::vector<Patch> gPatches;
    std::vector<std::vector<int>> gpOf(nInst);   // örnek yerel yama -> global yama (-1 arayüz)
    for (size_t i = 0; i < nInst; ++i) {
        const auto& ps = art[z(artOf[i])].patches;
        gpOf[i].assign(ps.size(), -1);
        for (size_t p = 0; p < ps.size(); ++p) {
            if (sideOf[i][p] >= 0) continue;
            int g = -1;
            for (size_t h = 0; h < gPatches.size(); ++h)
                if (gPatches[h].name == ps[p].name) g = static_cast<int>(h);
            if (g < 0) {
                Patch np;
                np.name = ps[p].name;
                np.type = ps[p].type;
                gPatches.push_back(np);
                g = static_cast<int>(gPatches.size()) - 1;
            } else if (gPatches[z(g)].type != ps[p].type) {
                throw Error("yama '" + ps[p].name + "': örnekler arasında tip farklı ('" + gPatches[z(g)].type + "' / '" +
                            ps[p].type + "')");
            }
            gpOf[i][p] = g;
            gPatches[z(g)].size += ps[p].size;
        }
    }
    std::vector<std::vector<label>> gpBase(nInst);   // örnek yerel yama -> ilk yüzünün global numarası
    {
        label s = nIntG;
        for (auto& gp : gPatches) {
            gp.start = s;
            s += gp.size;
        }
        std::vector<label> fill(gPatches.size());
        for (size_t g = 0; g < gPatches.size(); ++g) fill[g] = gPatches[g].start;
        for (size_t i = 0; i < nInst; ++i) {
            const auto& ps = art[z(artOf[i])].patches;
            gpBase[i].assign(ps.size(), -1);
            for (size_t p = 0; p < ps.size(); ++p) {
                const int g = gpOf[i][p];
                if (g < 0) continue;
                gpBase[i][p] = fill[z(g)];
                fill[z(g)] += ps[p].size;
            }
        }
        rep.nFaces = s;
    }
    rep.nCells = nCellsG;
    rep.nInternalFaces = nIntG;
    rep.nPoints = nPointsG;
    rep.nPatches = static_cast<int>(gPatches.size());
    // global grafik bileşenleri (örnek bileşenleri + arayüz bağlantıları)
    int graphComponents = 0;
    {
        UF cu;
        cu.parent.resize(z(compBase[nInst]));
        std::iota(cu.parent.begin(), cu.parent.end(), 0);
        for (auto& F : IF)
            for (size_t k = 0; k < F.s[0].cell.size(); ++k) {
                const i32 a = cu.find(compBase[z(F.s[0].inst)] + F.s[0].comp[k]);
                const i32 b = cu.find(compBase[z(F.s[1].inst)] + F.s[1].comp[k]);
                if (a != b) cu.parent[z(std::max(a, b))] = std::min(a, b);
            }
        for (size_t c = 0; c < cu.parent.size(); ++c)
            if (cu.find(static_cast<i32>(c)) == static_cast<i32>(c)) ++graphComponents;
    }
    rep.tTables = secondsSince(t0);
    if (opt.verbose)
        std::printf("Global: %lld hücre, %lld yüz (%lld iç), %lld nokta, %d yama; arayüz tabloları %.2f s\n",
                    static_cast<long long>(nCellsG), static_cast<long long>(rep.nFaces), static_cast<long long>(nIntG),
                    static_cast<long long>(nPointsG), rep.nPatches, rep.tTables);
    if (opt.cellPartOut) opt.cellPartOut->assign(z(nCellsG), -1);

    // ---- C. parça yazımı (örnek örnek)
    t0 = Clock::now();
    std::vector<label> stCells(z(P), 0), stProc(z(P), 0), stInt(z(P), 0);
    std::vector<int> stNbr(z(P), 0), stComp(z(P), 1);
    for (size_t i = 0; i < nInst; ++i) {
        const int nr = nPartsI[i], po = partOff[i];
        const i64 coff = cellOff[i];
        RMesh m = readRMesh(artDir[z(artOf[i])], man.scale, nT);
        const RegionTransform& tf = man.instances[i].tf;
        if (tf.kind != RegionTransform::Kind::Identity)
            for (auto& p : m.points) p = tf.apply(p);
        const auto& part = partCache[z(groupOf[i])];
        if (part.size() != z(m.nCells)) throw Error("iç hata: parça önbelleği boyutu");
        for (int r = 0; r < nr; ++r) stComp[z(po + r)] = grpComponents[z(groupOf[i])][z(r)];
        // nokta numaraları; atılan noktaların koordinatı = temsilcininki
        std::vector<label> gp(m.points.size());
        {
            const auto& d = dropped[i];
            size_t di = 0;
            i64 kept = 0;
            for (size_t p = 0; p < gp.size(); ++p) {
                if (di < d.size() && z(d[di].first) == p) {
                    const i32 rn = d[di].second;
                    gp[p] = repGid[z(rn)];
                    m.points[p] = nodeX[z(rn)];
                    ++di;
                } else {
                    gp[p] = pointOff[i] + kept++;
                }
            }
        }
        if (opt.cellPartOut)
            for (size_t c = 0; c < part.size(); ++c) (*opt.cellPartOut)[z(coff) + c] = po + part[c];
        // parça kovaları
        const size_t nC = z(m.nCells), nF = m.nF(), nI = m.nI();
        std::vector<i32> loc(nC);
        std::vector<i64> cStart(z(nr) + 1, 0);
        for (size_t c = 0; c < nC; ++c) loc[c] = static_cast<i32>(cStart[z(part[c]) + 1]++);
        for (size_t r = 0; r < z(nr); ++r) cStart[r + 1] += cStart[r];
        std::vector<i32> cells(nC);
        {
            std::vector<i64> pos(cStart.begin(), cStart.end() - 1);
            for (size_t c = 0; c < nC; ++c) cells[z(pos[part[c]]++)] = static_cast<i32>(c);
        }
        // yüz kovaları: yerel yüz (iç: iki parça; arayüz yaması hariç sınır: sahip parçası)
        std::vector<i64> fStart(z(nr) + 1, 0);
        auto faceParts = [&](size_t f, auto&& emit) {
            const int pO = part[z(m.owner[f])];
            emit(pO);
            if (f < nI) {
                const int pN = part[z(m.nbr[f])];
                if (pN != pO) emit(pN);
            }
        };
        std::vector<char> skip(m.patches.size(), 0);
        for (size_t p = 0; p < m.patches.size(); ++p) skip[p] = sideOf[i][p] >= 0 ? 1 : 0;
        std::vector<char> faceSkip(nF - nI, 0);
        for (size_t p = 0; p < m.patches.size(); ++p)
            if (skip[p])
                for (i64 f = m.patches[p].start; f < m.patches[p].start + m.patches[p].size; ++f) faceSkip[z(f) - nI] = 1;
        for (size_t f = 0; f < nF; ++f) {
            if (f >= nI && faceSkip[f - nI]) continue;
            faceParts(f, [&](int r) { ++fStart[z(r) + 1]; });
        }
        for (size_t r = 0; r < z(nr); ++r) fStart[r + 1] += fStart[r];
        std::vector<i32> faces(z(fStart[z(nr)]));
        {
            std::vector<i64> pos(fStart.begin(), fStart.end() - 1);
            for (size_t f = 0; f < nF; ++f) {
                if (f >= nI && faceSkip[f - nI]) continue;
                faceParts(f, [&](int r) { faces[z(pos[z(r)]++)] = static_cast<i32>(f); });
            }
        }
        std::vector<char>().swap(faceSkip);
        // yerel sınır yüzü -> yerel yama (yalnız sınırda; yama sayısı küçük, ikili arama)
        std::vector<i64> patchStarts(m.patches.size());
        for (size_t p = 0; p < m.patches.size(); ++p) patchStarts[p] = m.patches[p].start;
        auto patchOf = [&](size_t f) {
            // son başlangıcı <= f olan boş olmayan yama
            size_t p = z(std::upper_bound(patchStarts.begin(), patchStarts.end(), static_cast<i64>(f)) - patchStarts.begin());
            while (p > 0 && !(static_cast<i64>(f) < m.patches[p - 1].start + m.patches[p - 1].size)) --p;
            return p - 1;
        };
        // arayüz başvuruları (q, taraf, k) parça başına
        struct IRef {
            int q, side;
            i32 k;
        };
        std::vector<std::vector<IRef>> irefs(z(nr));
        for (size_t q = 0; q < nQ; ++q) {
            const Iface& F = IF[q];
            for (int sd = 0; sd < 2; ++sd) {
                if (F.s[sd].inst != static_cast<int>(i)) continue;
                const bool self = F.s[0].inst == F.s[1].inst;
                for (size_t k = 0; k < F.s[sd].cell.size(); ++k) {
                    const int r = F.s[sd].part[k];
                    // öz-arayüzde iki taraf aynı parçadaysa yüz yalnız sahip tarafından eklenir (iç yüz olur)
                    if (self && F.s[0].part[k] == F.s[1].part[k] && (F.ownA[k] ? 0 : 1) != sd) continue;
                    irefs[z(r)].push_back({static_cast<int>(q), sd, static_cast<i32>(k)});
                }
            }
        }
        const auto& ownedI = owned[i];
        auto internalGid = [&](size_t f) -> label {
            const label go = coff + m.owner[f], gn = coff + m.nbr[f];
            const auto it = std::lower_bound(ownedI.begin(), ownedI.end(), std::pair<label, label>(go, gn),
                                             [](const OKey& a, const std::pair<label, label>& b) {
                                                 return a.go < b.first || (a.go == b.first && a.gn < b.second);
                                             });
            return FB[i] + static_cast<label>(f) + static_cast<label>(it - ownedI.begin());
        };

        std::atomic<int> next{0};
        std::atomic<bool> stop{false};
        std::mutex mu;
        int errRank = -1;
        std::string errMsg;
        bool errAlloc = false;
        auto buildAndWrite = [&](int r) {
            const int R = po + r;
            struct Ent {
                label gid;
                i32 idx;     // yerel yüz ya da irefs[r] indisi
                char iface;  // 1: arayüz başvurusu
            };
            std::vector<Ent> ents;
            const i32* fl = faces.data() + fStart[z(r)];
            const size_t nfl = z(fStart[z(r) + 1] - fStart[z(r)]);
            const auto& ir = irefs[z(r)];
            ents.reserve(nfl + ir.size());
            for (size_t k = 0; k < nfl; ++k) {
                const size_t f = z(fl[k]);
                label gid;
                if (f < nI) gid = internalGid(f);
                else {
                    const size_t p = patchOf(f);
                    gid = gpBase[i][p] + static_cast<label>(f) - m.patches[p].start;
                }
                ents.push_back({gid, static_cast<i32>(f), 0});
            }
            for (size_t k = 0; k < ir.size(); ++k)
                ents.push_back({IF[z(ir[k].q)].gface[z(ir[k].k)], static_cast<i32>(k), 1});
            std::sort(ents.begin(), ents.end(), [](const Ent& a, const Ent& b) { return a.gid < b.gid; });
            for (size_t k = 1; k < ents.size(); ++k)
                if (ents[k].gid == ents[k - 1].gid) throw Error("iç hata: yinelenen global yüz");

            SubMesh s;
            s.rank = R;
            s.nRanks = P;
            const i32* pc = cells.data() + cStart[z(r)];
            const size_t ncell = z(cStart[z(r) + 1] - cStart[z(r)]);
            if (ncell == 0) throw Error("ayrıştırma: rank " + std::to_string(R) + " hücresiz");
            s.cellMap.resize(ncell);
            for (size_t c = 0; c < ncell; ++c) s.cellMap[c] = coff + pc[c];

            struct IntFace {
                label o, n;
                size_t e;
            };
            struct ProcFace {
                size_t e;
                signed char flip;
                label cell;
            };
            std::vector<IntFace> internal;
            std::map<int, std::vector<ProcFace>> proc;
            size_t eb = 0;   // ilk sınır girdisi
            for (; eb < ents.size() && ents[eb].gid < nIntG; ++eb) {
                const Ent& e = ents[eb];
                if (!e.iface) {
                    const size_t f = z(e.idx);
                    const i32 o = m.owner[f], n = m.nbr[f];
                    const int ro = po + part[z(o)], rn = po + part[z(n)];
                    if (ro == R && rn == R) internal.push_back({loc[z(o)], loc[z(n)], eb});
                    else if (ro == R) proc[rn].push_back({eb, 1, loc[z(o)]});
                    else proc[ro].push_back({eb, -1, loc[z(n)]});
                } else {
                    const IRef& rf = ir[z(e.idx)];
                    const Iface& F = IF[z(rf.q)];
                    const size_t k = z(rf.k);
                    const int me = rf.side, ot = 1 - me;
                    const bool iOwn = (F.ownA[k] ? 0 : 1) == me;
                    const int otherPart = partOff[z(F.s[ot].inst)] + F.s[ot].part[k];
                    const i32 myCell = F.s[me].cell[k];
                    if (otherPart == R) {   // öz-arayüz, aynı parça: iç yüz
                        const i32 oc = F.s[ot].cell[k];
                        internal.push_back({loc[z(std::min(myCell, oc))], loc[z(std::max(myCell, oc))], eb});
                    } else {
                        proc[otherPart].push_back({eb, static_cast<signed char>(iOwn ? 1 : -1), loc[z(myCell)]});
                    }
                }
            }
            std::sort(internal.begin(), internal.end(),
                      [](const IntFace& a, const IntFace& b) { return std::tie(a.o, a.n) < std::tie(b.o, b.n); });

            Mesh& M = s.mesh;
            M.nCells = static_cast<label>(ncell);
            M.faceOffsets.push_back(0);
            std::vector<label> gPts;
            std::vector<i32> lPts;
            // global yöndeki nokta listesi (global numara + yerel nokta)
            auto globalFace = [&](const Ent& e, std::vector<label>& g, std::vector<i32>& l) {
                g.clear();
                l.clear();
                size_t f;
                bool reorder = false;
                size_t sh = 0;
                if (!e.iface) {
                    f = z(e.idx);
                } else {
                    const IRef& rf = ir[z(e.idx)];
                    const Iface& F = IF[z(rf.q)];
                    const size_t k = z(rf.k);
                    const Side& S = F.s[rf.side];
                    f = z(m.patches[z(S.patch)].start) + k;
                    const bool iOwn = (F.ownA[k] ? 0 : 1) == rf.side;
                    if (!iOwn) {
                        reorder = true;
                        sh = z(F.shift[k]);
                    }
                }
                const i32* fp = m.conn.data() + m.offs[f];
                const size_t n = m.faceSize(f);
                for (size_t q = 0; q < n; ++q) {
                    const size_t src = reorder ? (sh + n - q) % n : q;
                    g.push_back(gp[z(fp[src])]);
                    l.push_back(fp[src]);
                }
            };
            std::vector<label> gl;
            std::vector<i32> ll;
            auto addFace = [&](size_t eidx, signed char flip, label own) {
                globalFace(ents[eidx], gl, ll);
                const size_t n = gl.size();
                if (flip > 0) {
                    for (size_t k = 0; k < n; ++k) {
                        gPts.push_back(gl[k]);
                        lPts.push_back(ll[k]);
                    }
                } else {
                    gPts.push_back(gl[0]);
                    lPts.push_back(ll[0]);
                    for (size_t k = n - 1; k >= 1; --k) {
                        gPts.push_back(gl[k]);
                        lPts.push_back(ll[k]);
                    }
                }
                M.faceOffsets.push_back(static_cast<label>(gPts.size()));
                M.owner.push_back(own);
                s.faceMap.push_back(ents[eidx].gid);
                s.faceFlip.push_back(flip);
            };
            for (const IntFace& f : internal) {
                addFace(f.e, 1, f.o);
                M.neighbour.push_back(f.n);
            }
            label nIntLocal = static_cast<label>(internal.size());
            std::vector<IntFace>().swap(internal);
            // özgün (global) yamalar: tamamı, global sırada
            size_t e = eb;
            for (const Patch& gpch : gPatches) {
                Patch p;
                p.name = gpch.name;
                p.type = gpch.type;
                p.start = static_cast<label>(M.owner.size());
                for (; e < ents.size() && ents[e].gid < gpch.start + gpch.size; ++e) {
                    const size_t f = z(ents[e].idx);
                    addFace(e, 1, loc[z(m.owner[f])]);
                }
                p.size = static_cast<label>(M.owner.size()) - p.start;
                M.patches.push_back(p);
            }
            if (e != ents.size()) throw Error("iç hata: sınır yüzü sınıflaması");
            s.nOrigPatches = static_cast<int>(M.patches.size());
            label nProc = 0;
            for (auto& kv : proc) {
                Patch p;
                p.name = procPatchName(R, kv.first);
                p.type = "processor";
                p.start = static_cast<label>(M.owner.size());
                ProcPatch pp;
                pp.patch = static_cast<int>(M.patches.size());
                pp.nbrRank = kv.first;
                for (const ProcFace& pf : kv.second) {
                    addFace(pf.e, pf.flip, pf.cell);
                    pp.faceCells.push_back(pf.cell);
                    pp.globalFaces.push_back(ents[pf.e].gid);
                }
                p.size = static_cast<label>(M.owner.size()) - p.start;
                nProc += p.size;
                M.patches.push_back(p);
                s.procPatches.push_back(std::move(pp));
            }
            // noktalar: kullanılan global noktalar artan
            {
                std::vector<std::pair<label, i32>> pr(gPts.size());
                for (size_t k = 0; k < gPts.size(); ++k) pr[k] = {gPts[k], lPts[k]};
                std::sort(pr.begin(), pr.end());
                pr.erase(std::unique(pr.begin(), pr.end(),
                                     [](const std::pair<label, i32>& a, const std::pair<label, i32>& b) {
                                         return a.first == b.first;
                                     }),
                         pr.end());
                s.pointMap.resize(pr.size());
                M.points.resize(pr.size());
                for (size_t k = 0; k < pr.size(); ++k) {
                    s.pointMap[k] = pr[k].first;
                    M.points[k] = m.points[z(pr[k].second)];
                }
            }
            std::vector<i32>().swap(lPts);
            M.faceConn.resize(gPts.size());
            for (size_t k = 0; k < gPts.size(); ++k)
                M.faceConn[k] = static_cast<label>(std::lower_bound(s.pointMap.begin(), s.pointMap.end(), gPts[k]) -
                                                   s.pointMap.begin());
            M.faceGlobalId = s.faceMap;
            M.faceGlobalFlip = s.faceFlip;
            writeProcessorMesh(s, processorDir(outRoot, R));
            std::lock_guard<std::mutex> lk(mu);
            stCells[z(R)] = static_cast<label>(ncell);
            stProc[z(R)] = nProc;
            stInt[z(R)] = nIntLocal;
            stNbr[z(R)] = static_cast<int>(proc.size());
        };
        auto worker = [&]() {
            for (;;) {
                if (stop) return;
                const int r = next++;
                if (r >= nr) return;
                try {
                    buildAndWrite(r);
                } catch (const std::bad_alloc&) {
                    std::lock_guard<std::mutex> lk(mu);
                    if (errRank < 0 || po + r < errRank) {
                        errRank = po + r;
                        errMsg = "bellek yetersiz";
                        errAlloc = true;
                    }
                    stop = true;
                } catch (const std::exception& ex) {
                    std::lock_guard<std::mutex> lk(mu);
                    if (errRank < 0 || po + r < errRank) {
                        errRank = po + r;
                        errMsg = ex.what();
                        errAlloc = false;
                    }
                    stop = true;
                }
            }
        };
        const int nW = std::max(1, std::min(nT, nr));
        std::vector<std::thread> th;
        for (int k = 1; k < nW; ++k) th.emplace_back(worker);
        worker();
        for (auto& t : th) t.join();
        if (errRank >= 0) {
            if (errAlloc) throw std::bad_alloc();
            throw Error("processor" + std::to_string(errRank) + " yazılamadı: " + errMsg +
                        " (kısmen yazılmış processor dizinleri kaldı; decomp.json yazılmadı)");
        }
        RegionsInstanceReport ir;
        ir.name = man.instances[i].name;
        ir.nCells = m.nCells;
        ir.nFaces = static_cast<long long>(nF);
        ir.nInternalFaces = static_cast<long long>(nI);
        ir.nPoints = static_cast<long long>(m.points.size());
        ir.nPointsDropped = nDropped[i];
        ir.cellOffset = coff;
        ir.pointOffset = pointOff[i];
        ir.faceBlockStart = FB[i];
        ir.nParts = nr;
        ir.partOffset = po;
        rep.instances.push_back(ir);
        if (opt.verbose)
            std::printf("  örnek %-12s yazıldı: processor%d..%d\n", ir.name.c_str(), po, po + nr - 1);
    }
    rep.tWrite = secondsSince(t0);

    // ---- istatistikler ve decomp.json
    PartStats& st = rep.stats;
    st.nParts = P;
    st.nCells = stCells;
    st.procFaces = stProc;
    st.nNeighbours = stNbr;
    st.nComponents = stComp;
    st.weight.assign(z(P), 0);
    label sumProc = 0, sumInt = 0;
    double mx = 0, maxPpc = 0, maxPff = 0;
    for (int r = 0; r < P; ++r) {
        st.weight[z(r)] = static_cast<double>(stCells[z(r)]);
        mx = std::max(mx, st.weight[z(r)]);
        sumProc += stProc[z(r)];
        sumInt += stInt[z(r)];
        maxPpc = std::max(maxPpc, static_cast<double>(stProc[z(r)]) / static_cast<double>(std::max<label>(1, stCells[z(r)])));
        const label den = stInt[z(r)] + stProc[z(r)];
        maxPff = std::max(maxPff, den > 0 ? static_cast<double>(stProc[z(r)]) / static_cast<double>(den) : 0.0);
        st.maxNeighbours = std::max(st.maxNeighbours, stNbr[z(r)]);
        st.avgNeighbours += stNbr[z(r)];
        if (stComp[z(r)] != 1) st.allConnected = false;
    }
    const double avg = static_cast<double>(nCellsG) / P;
    st.imbalance = mx / avg - 1;
    st.nCutFaces = sumProc / 2;
    st.nInternalFaces = nIntG;
    st.cutRatio = nIntG > 0 ? static_cast<double>(st.nCutFaces) / static_cast<double>(nIntG) : 0.0;
    st.cellsPerPart = avg;
    st.procFacesPerCell = static_cast<double>(sumProc) / static_cast<double>(nCellsG);
    st.maxProcFacesPerCell = maxPpc;
    st.procFaceFraction = (sumInt + sumProc) > 0 ? static_cast<double>(sumProc) / static_cast<double>(sumInt + sumProc) : 0.0;
    st.maxProcFaceFraction = maxPff;
    st.avgNeighbours /= P;
    st.graphComponents = graphComponents;

    for (const auto& F : IF) {
        RegionsInterfaceReport r;
        r.id = F.spec.id;
        r.nFaces = static_cast<long long>(F.s[0].cell.size());
        r.nPointPairsNotBitIdentical = F.notBitIdentical;
        r.maxPointDistRel = F.maxRel;
        rep.interfaces.push_back(r);
    }

    Json j = Json::object();
    j.set("schema", "oscar-private-decomp/1");
    j.set("nParts", P);
    j.set("method", partMethodName(opt.method));
    j.set("tool", opt.toolVersion.empty() ? std::string("oscar_private --decompose --regions") : opt.toolVersion);
    Json gl = Json::object();
    gl.set("nCells", static_cast<long long>(nCellsG));
    gl.set("nFaces", static_cast<long long>(rep.nFaces));
    gl.set("nInternalFaces", static_cast<long long>(nIntG));
    gl.set("nPoints", static_cast<long long>(nPointsG));
    gl.set("nPatches", rep.nPatches);
    j.set("global", gl);
    Json so = Json::object();
    so.set("path", man.file);
    {
        std::uint64_t bytes = 0;
        std::error_code ec;
        const auto sz = fs::file_size(man.file, ec);
        if (!ec) bytes += static_cast<std::uint64_t>(sz);
        for (const auto& a : art) bytes += a.bytes;
        so.set("bytes", static_cast<long long>(bytes));
    }
    so.set("mtime_utc", fileTimeUtc(man.file));
    j.set("source", so);
    Json pj = Json::object();
    pj.set("refine", opt.part.refine);
    pj.set("repairConnectivity", opt.part.repairConnectivity);
    pj.set("imbalanceTol", opt.part.imbalanceTol);
    j.set("options", pj);
    Json sj = Json::object();
    sj.set("imbalance", st.imbalance);
    sj.set("nCutFaces", static_cast<long long>(st.nCutFaces));
    sj.set("cutRatio", st.cutRatio);
    sj.set("cellsPerPart", st.cellsPerPart);
    sj.set("procFacesPerCell", st.procFacesPerCell);
    sj.set("maxProcFacesPerCell", st.maxProcFacesPerCell);
    sj.set("procFaceFraction", st.procFaceFraction);
    sj.set("maxProcFaceFraction", st.maxProcFaceFraction);
    sj.set("avgNeighbours", st.avgNeighbours);
    sj.set("maxNeighbours", st.maxNeighbours);
    sj.set("allConnected", st.allConnected);
    sj.set("graphComponents", st.graphComponents);
    Json pc = Json::array(), pf = Json::array(), pn = Json::array(), pk = Json::array();
    for (int r = 0; r < P; ++r) {
        pc.push(static_cast<long long>(st.nCells[z(r)]));
        pf.push(static_cast<long long>(st.procFaces[z(r)]));
        pn.push(st.nNeighbours[z(r)]);
        pk.push(st.nComponents[z(r)]);
    }
    sj.set("nCells", pc);
    sj.set("procFaces", pf);
    sj.set("nNeighbours", pn);
    sj.set("nComponents", pk);
    j.set("partStats", sj);
    Json fm = Json::object();
    fm.set("format", "binary");
    fm.set("scalarBits", 64);
    fm.set("labelBits", "32 (tüm sayılar < 2^31) ya da 64, parça başına");
    fm.set("processorDir", "processor<K>/constant/polyMesh");
    j.set("output", fm);
    Json rg = Json::object();
    rg.set("schema", "oscar-private-regions/1");
    rg.set("manifest", man.file);
    rg.set("scale", man.scale);
    rg.set("numbering",
           "hücre: örnek ofseti + yerel; nokta: örnek sırasıyla kalan noktalar, arayüz noktaları düşük (örnek, nokta) "
           "temsilcisine; iç yüz: örnek bloğu = bölge iç yüzleri ∪ sahibi örnekte olan arayüz yüzleri, (sahip, komşu) "
           "üst üçgen birleşim; sınır: yamalar ada göre, örnek sırasıyla");
    Json ia = Json::array();
    for (size_t i = 0; i < rep.instances.size(); ++i) {
        const auto& r = rep.instances[i];
        Json o = Json::object();
        o.set("name", r.name);
        o.set("path", man.instances[i].pathRaw);
        o.set("meshDir", man.instances[i].meshDir);
        o.set("transform", transformJson(man.instances[i].tf));
        o.set("nCells", r.nCells);
        o.set("nFaces", r.nFaces);
        o.set("nInternalFaces", r.nInternalFaces);
        o.set("nPoints", r.nPoints);
        o.set("nPointsShared", r.nPointsDropped);
        o.set("cellOffset", r.cellOffset);
        o.set("pointOffset", r.pointOffset);
        o.set("faceBlockStart", r.faceBlockStart);
        o.set("nParts", r.nParts);
        o.set("partOffset", r.partOffset);
        ia.push(o);
    }
    rg.set("instances", ia);
    Json qa = Json::array();
    for (size_t q = 0; q < nQ; ++q) {
        const auto& F = IF[q];
        Json o = Json::object();
        o.set("id", F.spec.id);
        Json a = Json::object(), b = Json::object();
        a.set("instance", man.instances[z(F.spec.a)].name);
        a.set("patch", F.spec.patchA);
        b.set("instance", man.instances[z(F.spec.b)].name);
        b.set("patch", F.spec.patchB);
        o.set("a", a);
        o.set("b", b);
        o.set("nFaces", rep.interfaces[q].nFaces);
        o.set("nPointPairsNotBitIdentical", rep.interfaces[q].nPointPairsNotBitIdentical);
        o.set("maxPointDistRel", rep.interfaces[q].maxPointDistRel);
        qa.push(o);
    }
    rg.set("interfaces", qa);
    Json wa = Json::array();
    for (const auto& w : man.warnings) wa.push(w);
    rg.set("warnings", wa);
    j.set("regions", rg);
    writeTextAtomic(outRoot + "/decomp.json", j.dump(1) + "\n");
    if (opt.verbose)
        std::printf("Yazıldı: %s/processor0..%d + decomp.json; dengesizlik %.4f, kesik yüz %lld, yazım %.2f s\n",
                    outRoot.c_str(), P - 1, st.imbalance, static_cast<long long>(st.nCutFaces), rep.tWrite);
    return rep;
}

// ---------------------------------------------------------------------------------------------------------------------
// Komut satırı
// ---------------------------------------------------------------------------------------------------------------------
bool wantsRegions(int argc, char** argv) {
    for (int i = 1; i < argc; ++i)
        if (std::string(argv[i]) == "--regions") return true;
    return false;
}

const char* decomposeRegionsUsage() {
    return "          oscar_private [<vaka.json>] --decompose N --regions bolgeler.json [--root D] [--method rcb|graph]\n"
           "                        [--threads T]\n"
           "  --regions F    bölgeli ön ayrıştırma (OP-B1): manifestteki bölge polyMesh'lerinden (örnek + dönüşüm,\n"
           "                 arayüz yamaları) global ağ KURMADAN processor<K>/ yazar. Kök: --root > vaka dosyasının dizini >\n"
           "                 manifest 'root' > manifest dizini. Kökte processor<N> varsa HATA (üzerine yazmaz, silmez).\n";
}

int decomposeRegionsMain(int argc, char** argv, const std::string& version) {
    std::setvbuf(stdout, nullptr, _IOLBF, 1 << 14);
    auto usage = [&](const std::string& msg) {
        std::printf("HATA: %s\n", msg.c_str());
        std::printf("Kullanım:\n%s", decomposeRegionsUsage());
        std::fflush(stdout);
        return 2;
    };
    std::string caseFile, manifest, root;
    RegionsDecomposeOptions opt;
    bool haveN = false;
    auto parseInt = [](const std::string& s, long long& v) {
        if (s.empty() || s.size() > 9) return false;
        long long x = 0;
        for (const char c : s) {
            if (c < '0' || c > '9') return false;
            x = x * 10 + (c - '0');
        }
        v = x;
        return true;
    };
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto value = [&]() -> const char* {
            if (i + 1 >= argc || std::string(argv[i + 1]).rfind("--", 0) == 0) return nullptr;
            return argv[++i];
        };
        if (a == "--help" || a == "-h") {
            std::printf("Kullanım:\n%s", decomposeRegionsUsage());
            return 0;
        } else if (a == "--decompose") {
            const char* v = value();
            long long n = 0;
            if (!v) return usage("--decompose bir parça sayısı ister (örn. --decompose 64)");
            if (!parseInt(v, n) || n < 1 || n > 10000000) return usage(std::string("--decompose: geçersiz parça sayısı '") + v + "'");
            opt.nParts = static_cast<int>(n);
            haveN = true;
        } else if (a == "--regions") {
            const char* v = value();
            if (!v) return usage("--regions bir manifest dosyası ister (bolgeler.json)");
            manifest = v;
        } else if (a == "--root") {
            const char* v = value();
            if (!v) return usage("--root bir dizin ister");
            root = v;
        } else if (a == "--method") {
            const char* v = value();
            if (!v) return usage("--method bir yöntem ister (rcb | graph)");
            try {
                opt.method = partMethodFromString(v);
            } catch (const std::exception&) {
                return usage(std::string("--method: geçersiz yöntem '") + v + "' (rcb | graph)");
            }
        } else if (a == "--threads") {
            const char* v = value();
            long long n = 0;
            if (!v || !parseInt(v, n) || n < 1 || n > 1024) return usage("--threads: 1..1024");
            opt.nThreads = static_cast<int>(n);
        } else if (a.size() > 1 && a[0] == '-') {
            return usage("bilinmeyen bayrak '" + a + "' (--regions ile yalnız --decompose, --root, --method, --threads)");
        } else if (!caseFile.empty()) {
            return usage("birden fazla vaka dosyası verildi ('" + caseFile + "' ve '" + a + "')");
        } else {
            caseFile = a;
        }
    }
    if (!haveN) return usage("--decompose N gerekli");
    if (manifest.empty()) return usage("--regions bolgeler.json gerekli");
    opt.toolVersion = "OSCAR Private " + version + " --decompose --regions (OP-B1)";
    const auto t0 = Clock::now();
    try {
        const RegionsManifest man = readRegionsManifest(manifest);
        for (const auto& w : man.warnings) std::printf("UYARI: %s\n", w.c_str());
        if (root.empty() && !caseFile.empty()) {
            std::error_code ec;
            if (!fs::is_regular_file(caseFile, ec)) throw Error("vaka dosyası bulunamadı: " + caseFile);
            const fs::path ap = fs::absolute(caseFile, ec);
            root = (ec ? fs::path(caseFile) : ap).lexically_normal().parent_path().generic_string();
        }
        if (root.empty()) root = man.root;
        if (root.empty()) root = man.dir;
        {
            std::error_code ec;
            fs::create_directories(root, ec);
            if (!fs::is_directory(root, ec)) throw Error("kök dizini oluşturulamadı: " + root);
        }
        std::printf("OSCAR Private %s — bölgeli ön ayrıştırma: %s -> %d parça (%s, %d iş parçacığı), kök %s\n",
                    version.c_str(), manifest.c_str(), opt.nParts, partMethodName(opt.method),
                    resolveThreads(opt.nThreads), root.c_str());
        const RegionsDecomposeReport r = decomposeRegions(man, root, opt);
        std::printf("AYRIŞTIRMA TAMAM: %d parça, %lld hücre, %llu örnek, kök %s, toplam %.2f s (sayım %.2f, bölümleme %.2f, "
                    "tablolar %.2f, yazım %.2f)\n",
                    opt.nParts, r.nCells, static_cast<unsigned long long>(r.instances.size()), r.root.c_str(), secondsSince(t0), r.tCount, r.tPartition,
                    r.tTables, r.tWrite);
        std::fflush(stdout);
        return 0;
    } catch (const std::bad_alloc&) {
        std::printf("HATA: bellek yetersiz\n");
        std::fflush(stdout);
        return 1;
    } catch (const std::exception& e) {
        std::printf("HATA: %s\n", e.what());
        std::fflush(stdout);
        return 1;
    }
}

}  // namespace oscar
