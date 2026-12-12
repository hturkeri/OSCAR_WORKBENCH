// OSCAR Private — İP-8d2: ön ayrıştırma aracı. Ayrıntı: decomp_tool.hpp
#include "apps/utilities/decompose/decomp_tool.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <exception>
#include <filesystem>
#include <fstream>
#include <limits>
#include <mutex>
#include <new>
#include <sstream>
#include <thread>
#include <type_traits>

#include "io/case/case.hpp"
#include "parallel/decomposition/decomp.hpp"
#include "core/json.hpp"
#include "io/mesh/polymesh_io.hpp"

namespace oscar {

namespace {

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

static_assert(sizeof(Vec3) == 3 * sizeof(double), "Vec3 üç ardışık double olmalı");

template <class T>
inline size_t z(T i) {
    return static_cast<size_t>(i);
}

double secondsSince(Clock::time_point t0) { return std::chrono::duration<double>(Clock::now() - t0).count(); }

bool hostLittleEndian() {
    const std::uint16_t v = 1;
    unsigned char b[2];
    std::memcpy(b, &v, 2);
    return b[0] == 1;
}

int resolveThreads(int t) {
    if (t <= 0) {
        const unsigned h = std::thread::hardware_concurrency();
        t = h ? int(h) : 1;
    }
    return std::max(1, std::min(t, 256));
}

// [0, n) aralığını nT eşit bloğa böler; f(b, e) her blokta (blok sınırları yalnız n ve nT'ye bağlı)
template <class F>
void parallelRanges(int nT, size_t n, F&& f) {
    if (nT <= 1 || n < 8192) {
        f(size_t(0), n);
        return;
    }
    const size_t nb = z(nT);
    const size_t chunk = (n + nb - 1) / nb;
    std::vector<std::exception_ptr> err(nb);
    std::vector<std::thread> th;
    auto run = [&](size_t i) {
        try {
            const size_t b = std::min(n, i * chunk), e = std::min(n, (i + 1) * chunk);
            if (b < e) f(b, e);
        } catch (...) {
            err[i] = std::current_exception();
        }
    };
    for (size_t i = 1; i < nb; ++i) th.emplace_back(run, i);
    run(0);
    for (auto& t : th) t.join();
    for (auto& e : err)
        if (e) std::rethrow_exception(e);
}

// ---------------------------------------------------------------------------------------------------------------------
// Akışlı FoamFile okuyucu (yalnız ikili listeler doğrudan hedef dizilere; ascii girdi readPolyMesh'e düşer)
// ---------------------------------------------------------------------------------------------------------------------
class FoamIn {
public:
    explicit FoamIn(const std::string& path) : path_(path) {
        f_ = std::fopen(path.c_str(), "rb");
        if (!f_) {
            std::ifstream gz(path + ".gz", std::ios::binary);
            if (gz)
                throw Error(path + ".gz: gzip ile sıkıştırılmış polyMesh desteklenmiyor (önce gunzip ile açın ya da "
                                   "writeCompression off ile yazın)");
            throw Error("dosya açılamadı: " + path);
        }
        std::error_code ec;
        const std::uintmax_t sz = fs::file_size(path, ec);
        size_ = ec ? std::numeric_limits<std::uint64_t>::max() : std::uint64_t(sz);
        buf_.resize(std::size_t(1) << 20);
        if (ensure(2) && static_cast<unsigned char>(buf_[b_]) == 0x1f &&
            static_cast<unsigned char>(buf_[b_ + 1]) == 0x8b) {
                throw Error(path + ": gzip ile sıkıştırılmış polyMesh dosyası desteklenmiyor (önce gunzip ile açın)");
        }
        parseHeader();
    }
    ~FoamIn() {
        if (f_) std::fclose(f_);
    }
    FoamIn(const FoamIn&) = delete;
    FoamIn& operator=(const FoamIn&) = delete;

    const std::string& path() const { return path_; }
    std::uint64_t fileSize() const { return size_; }
    bool binary() const { return format_ == "binary"; }
    const std::string& cls() const { return cls_; }
    int labelBytes() const { return labelBytes_; }
    int scalarBytes() const { return scalarBytes_; }

    [[noreturn]] void fail(const std::string& w) const {
        throw Error(path_ + ": " + w + " (bayt " + std::to_string(offset()) + ")");
    }

    // liste başlığı (öğe sayısı)
    std::uint64_t count() {
        const long long n = readInt();
        if (n < 0) fail("negatif liste uzunluğu");
        return std::uint64_t(n);
    }

    // ikili label listesi -> T dizisi (genişlik dönüştürülür; daraltmada aralık denetlenir)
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
        if (peekIs('{')) {   // tek düze değer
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
        raw(out.data(), z(n), what);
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
    std::string format_ = "ascii", cls_;
    int labelBytes_ = 4, scalarBytes_ = 8;

    std::uint64_t offset() const { return consumed_ - std::uint64_t(e_ - b_); }
    std::uint64_t remaining() const {
        if (size_ == std::numeric_limits<std::uint64_t>::max()) return size_;
        return size_ > offset() ? size_ - offset() : 0;
    }
    bool fill() {
        if (b_ < e_) return true;
        b_ = 0;
        e_ = std::fread(buf_.data(), 1, buf_.size(), f_);
        consumed_ += e_;
        if (e_ == 0 && std::ferror(f_)) throw Error(path_ + ": okuma hatası");
        return e_ > 0;
    }
    // pencerede en az k bayt (dosya sonuna kadar); sağlandıysa true
    bool ensure(size_t k) {
        if (e_ - b_ >= k) return true;
        std::memmove(buf_.data(), buf_.data() + b_, e_ - b_);
        e_ -= b_;
        b_ = 0;
        while (e_ < k) {
            const size_t got = std::fread(buf_.data() + e_, 1, buf_.size() - e_, f_);
            consumed_ += got;
            e_ += got;
            if (got == 0) {
                if (std::ferror(f_)) throw Error(path_ + ": okuma hatası");
                break;
            }
        }
        return e_ - b_ >= k;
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
            if (got < chunk) {
                if (std::ferror(f_)) throw Error(path_ + ": okuma hatası");
                return false;
            }
            d += got;
            n -= got;
        }
        return true;
    }
    static bool isWs(int c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v'; }
    void skipWs() {
        for (;;) {
            const int c = peek();
            if (c < 0) return;
            if (isWs(c)) {
                ++b_;
                continue;
            }
            if (c == '/') {
                if (!ensure(2)) return;
                const char n = buf_[b_ + 1];
                if (n == '/') {
                    while (true) {
                        const int d = get();
                        if (d < 0 || d == '\n') break;
                    }
                    continue;
                }
                if (n == '*') {
                    b_ += 2;
                    int prev = 0;
                    while (true) {
                        const int d = get();
                        if (d < 0) break;
                        if (prev == '*' && d == '/') break;
                        prev = d;
                    }
                    continue;
                }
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
        if (peek() != static_cast<unsigned char>(c)) fail(std::string("'") + c + "' bekleniyordu (dosya bozuk ya da kesik)");
        ++b_;
    }
    long long readInt() {
        skipWs();
        bool neg = false;
        int c = peek();
        if (c == '-' || c == '+') {
            neg = (c == '-');
            ++b_;
        }
        std::uint64_t v = 0;
        int nd = 0;
        for (;;) {
            c = peek();
            if (c < '0' || c > '9') break;
            v = v * 10 + std::uint64_t(c - '0');
            ++b_;
            if (++nd > 18) fail("tamsayı çok büyük");
        }
        if (nd == 0) fail("tamsayı bekleniyordu (dosya bozuk ya da kesik)");
        return neg ? -static_cast<long long>(v) : static_cast<long long>(v);
    }
    void checkFits(std::uint64_t n, size_t minBytesPerItem) {
        if (remaining() != std::numeric_limits<std::uint64_t>::max() &&
            n > remaining() / std::max<std::uint64_t>(minBytesPerItem, 1))
            fail("liste uzunluğu (" + std::to_string(n) + ") dosya boyutuna sığmıyor (dosya kesik ya da başlık bozuk)");
    }
    template <class T>
    void raw(T* dst, size_t n, const char* what) {
        if (z(labelBytes_) == sizeof(T)) {
            if (!read(dst, n * sizeof(T))) fail("ikili liste kısa (dosya kesik)");
            return;
        }
        if (labelBytes_ == 4) {
            std::vector<std::int32_t> tmp(std::min<size_t>(n, size_t(1) << 18));
            for (size_t i = 0; i < n;) {
                const size_t m = std::min(tmp.size(), n - i);
                if (!read(tmp.data(), m * 4)) fail("ikili liste kısa (dosya kesik)");
                for (size_t j = 0; j < m; ++j) dst[i + j] = static_cast<T>(tmp[j]);
                i += m;
            }
            return;
        }
        std::vector<std::int64_t> tmp(std::min<size_t>(n, size_t(1) << 17));
        for (size_t i = 0; i < n;) {
            const size_t m = std::min(tmp.size(), n - i);
            if (!read(tmp.data(), m * 8)) fail("ikili liste kısa (dosya kesik)");
            for (size_t j = 0; j < m; ++j) {
                const std::int64_t x = tmp[j];
                if (x > static_cast<std::int64_t>(std::numeric_limits<T>::max()) ||
                    x < static_cast<std::int64_t>(std::numeric_limits<T>::min()))
                    fail(std::string(what) + ": değer (" + std::to_string(x) + ") 32 bit çalışma dizisi aralığı dışında");
                dst[i + j] = static_cast<T>(x);
            }
            i += m;
        }
    }
    void parseHeader() {
        skipWs();
        std::string w;
        for (;;) {
            const int c = peek();
            if (c < 0 || !std::isalpha(c)) break;
            w += char(c);
            ++b_;
        }
        if (w != "FoamFile") fail("FoamFile başlığı yok");
        skipWs();
        if (get() != '{') fail("FoamFile başlığı bozuk");
        std::string head;
        for (;;) {
            const int c = get();
            if (c < 0) fail("FoamFile başlığı bozuk");
            if (c == '}') break;
            head += char(c);
            if (head.size() > 65536) fail("FoamFile başlığı bozuk (çok uzun)");
        }
        auto key = [&](const std::string& k) -> std::string {
            size_t p = 0;
            while ((p = head.find(k, p)) != std::string::npos) {
                const bool startOk = p == 0 || std::isspace(static_cast<unsigned char>(head[p - 1]));
                const size_t after = p + k.size();
                if (startOk && after < head.size() && std::isspace(static_cast<unsigned char>(head[after]))) {
                    const size_t vs = head.find_first_not_of(" \t\r\n", after);
                    if (vs == std::string::npos) return "";
                    size_t sc;
                    if (head[vs] == '"') {
                        const size_t q2 = head.find('"', vs + 1);
                        sc = q2 == std::string::npos ? head.size() : head.find(';', q2);
                    } else {
                        sc = head.find(';', vs);
                    }
                    if (sc == std::string::npos) sc = head.size();
                    std::string v = head.substr(after, sc - after);
                    v.erase(0, v.find_first_not_of(" \t\r\n\""));
                    v.erase(v.find_last_not_of(" \t\r\n\"") + 1);
                    return v;
                }
                p = after;
            }
            return "";
        };
        format_ = key("format");
        cls_ = key("class");
        const std::string arch = key("arch");
        if (!arch.empty()) {
            if (arch.find("MSB") != std::string::npos) fail("MSB (big-endian) ikili biçim desteklenmiyor");
            const size_t lp = arch.find("label=");
            if (lp != std::string::npos) {
                const std::string v = arch.substr(lp + 6, 2);
                if (v == "64") labelBytes_ = 8;
                else if (v == "32") labelBytes_ = 4;
                else fail("arch içinde label genişliği tanınmıyor: " + arch);
            }
            const size_t sp = arch.find("scalar=");
            if (sp != std::string::npos) {
                const std::string v = arch.substr(sp + 7, 2);
                if (v == "64") scalarBytes_ = 8;
                else if (v == "32") scalarBytes_ = 4;
                else fail("arch içinde scalar genişliği tanınmıyor: " + arch);
            }
        }
        if (format_.empty()) format_ = "ascii";
        if (format_ != "ascii" && format_ != "binary") fail("format ascii ya da binary olmalı (bulunan: '" + format_ + "')");
        if (binary() && !hostLittleEndian()) fail("ikili polyMesh little-endian (LSB) bekler; bu makine big-endian");
    }
};

// boundary (ascii; polymesh_io readBoundary ile aynı anlam: ad, type, nFaces, startFace)
std::vector<Patch> readBoundaryFile(const std::string& file) {
    std::ifstream f(file, std::ios::binary);
    if (!f) {
        std::ifstream gz(file + ".gz", std::ios::binary);
        if (gz) throw Error(file + ".gz: gzip ile sıkıştırılmış polyMesh desteklenmiyor (önce gunzip ile açın)");
        throw Error("dosya açılamadı: " + file);
    }
    std::stringstream ss;
    ss << f.rdbuf();
    const std::string d = ss.str();
    if (d.size() >= 2 && static_cast<unsigned char>(d[0]) == 0x1f && static_cast<unsigned char>(d[1]) == 0x8b)
        throw Error(file + ": gzip ile sıkıştırılmış dosya desteklenmiyor (önce gunzip ile açın)");
    const size_t h = d.find("FoamFile");
    const size_t p0 = h == std::string::npos ? 0 : d.find('}', h) + 1;
    std::string s;
    s.reserve(d.size());
    for (size_t i = p0; i < d.size(); ++i) {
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
    while (true) {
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
        const std::string body = s.substr(i + 1, e - i - 1);
        std::istringstream bs(body);
        std::string stmt;
        while (std::getline(bs, stmt, ';')) {
            std::istringstream ls(stmt);
            std::string k, val;
            ls >> k >> val;
            try {
                if (k == "type") pt.type = val;
                else if (k == "nFaces") pt.size = std::stoll(val);
                else if (k == "startFace") pt.start = std::stoll(val);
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
    auto exists = [](const std::string& p) {
        std::error_code ec;
        return fs::is_regular_file(p, ec) || fs::is_regular_file(p + ".gz", ec);
    };
    for (const std::string& cand : {path, path + "/polyMesh", path + "/constant/polyMesh"})
        if (exists(cand + "/faces")) return cand;
    throw Error(path + ": polyMesh bulunamadı (constant/polyMesh/faces yok)");
}

// ---------------------------------------------------------------------------------------------------------------------
// Kompakt global topoloji (I: 32 ya da 64 bit indis; yüz ofsetleri her zaman 64 bit)
// ---------------------------------------------------------------------------------------------------------------------
template <class I>
struct GMesh {
    std::vector<Vec3> points;
    std::vector<std::int64_t> offs;   // nFaces+1
    std::vector<I> conn, owner, nbr;
    std::vector<Patch> patches;
    label nCells = 0;
    size_t nF() const { return owner.size(); }
    size_t nI() const { return nbr.size(); }
    size_t faceSize(size_t f) const { return z(offs[f + 1] - offs[f]); }
};

// Mesh::check ile aynı kurallar (aynı iletiler) + nCells = max(sahip, komşu) + 1 (readPolyMesh gibi)
template <class I>
void validateAndCount(GMesh<I>& g, int nT) {
    const size_t nF = g.nF(), nI = g.nI();
    if (g.offs.size() != nF + 1) throw Error("ağ: yüz ofsetleri sayısı tutarsız (faces " + std::to_string(g.offs.size()) +
                                             " ofset, owner " + std::to_string(nF) + " yüz)");
    if (nI > nF) throw Error("ağ: komşu sayısı yüz sayısından büyük");
    if (g.offs.front() != 0 || g.offs.back() != static_cast<std::int64_t>(g.conn.size()))
        throw Error("ağ: faceCompactList ofsetleri değer listesiyle tutarsız");
    // hücre sayısı
    const size_t nb = z(std::max(1, nT));
    std::vector<std::int64_t> mx(nb, -1), mn(nb, 0);
    {
        std::atomic<size_t> slot{0};
        parallelRanges(nT, nF, [&](size_t b, size_t e) {
            const size_t k = slot++;
            std::int64_t a = -1, lo = 0;
            for (size_t f = b; f < e; ++f) {
                a = std::max<std::int64_t>(a, g.owner[f]);
                lo = std::min<std::int64_t>(lo, g.owner[f]);
                if (f < nI) {
                    a = std::max<std::int64_t>(a, g.nbr[f]);
                    lo = std::min<std::int64_t>(lo, g.nbr[f]);
                }
            }
            mx[k % nb] = std::max(mx[k % nb], a);
            mn[k % nb] = std::min(mn[k % nb], lo);
        });
    }
    std::int64_t cmax = -1, cmin = 0;
    for (size_t k = 0; k < nb; ++k) {
        cmax = std::max(cmax, mx[k]);
        cmin = std::min(cmin, mn[k]);
    }
    g.nCells = cmax + 1;
    if (g.nCells <= 0) throw Error("ağ: hücre yok");
    if (cmin < 0) throw Error("ağ: geçersiz sahip hücre (negatif indis)");
    const std::int64_t nP = static_cast<std::int64_t>(g.points.size());
    // hata türleri (öncelik sırasıyla raporlanır)
    std::atomic<int> badPoint{0}, badSize{0}, badOwner{0}, badNbr{0}, badOrder{0};
    std::atomic<std::int64_t> badFace{-1};
    parallelRanges(nT, g.conn.size(), [&](size_t b, size_t e) {
        for (size_t i = b; i < e; ++i)
            if (g.conn[i] < 0 || static_cast<std::int64_t>(g.conn[i]) >= nP) {
                badPoint = 1;
                return;
            }
    });
    if (badPoint) throw Error("ağ: yüz geçersiz nokta indisine başvuruyor");
    parallelRanges(nT, nF, [&](size_t b, size_t e) {
        for (size_t f = b; f < e; ++f) {
            if (g.offs[f + 1] - g.offs[f] < 3) {
                badSize = 1;
                std::int64_t cur = badFace.load();
                while ((cur < 0 || static_cast<std::int64_t>(f) < cur) &&
                       !badFace.compare_exchange_weak(cur, static_cast<std::int64_t>(f))) {
                }
                return;
            }
            if (g.owner[f] < 0 || static_cast<std::int64_t>(g.owner[f]) >= g.nCells) badOwner = 1;
            if (f < nI) {
                if (g.nbr[f] < 0 || static_cast<std::int64_t>(g.nbr[f]) >= g.nCells) badNbr = 1;
                else if (g.nbr[f] <= g.owner[f]) badOrder = 1;
            }
        }
    });
    if (badSize) throw Error("ağ: 3'ten az noktalı yüz (" + std::to_string(badFace.load()) + ")");
    if (badOwner) throw Error("ağ: geçersiz sahip hücre");
    if (badNbr) throw Error("ağ: geçersiz komşu hücre");
    if (badOrder) throw Error("ağ: iç yüzde komşu <= sahip (üst üçgen sıra bozuk)");
    std::int64_t covered = static_cast<std::int64_t>(nI);
    for (auto& p : g.patches) {
        if (p.start != covered) throw Error("ağ: yama '" + p.name + "' başlangıç yüzü sıralı değil");
        if (p.size < 0) throw Error("ağ: yama '" + p.name + "' yüz sayısı negatif");
        covered += p.size;
    }
    if (covered != static_cast<std::int64_t>(nF)) throw Error("ağ: sınır yamaları tüm sınır yüzlerini kapsamıyor");
}

template <class I>
void fromMesh(Mesh&& m, GMesh<I>& g) {
    g.points.swap(m.points);
    std::vector<Vec3>().swap(m.points);
    g.offs.assign(m.faceOffsets.begin(), m.faceOffsets.end());
    std::vector<label>().swap(m.faceOffsets);
    auto cp = [](std::vector<label>& src, std::vector<I>& dst) {
        dst.resize(src.size());
        for (size_t i = 0; i < src.size(); ++i) dst[i] = static_cast<I>(src[i]);
        std::vector<label>().swap(src);
    };
    cp(m.faceConn, g.conn);
    cp(m.owner, g.owner);
    cp(m.neighbour, g.nbr);
    g.patches = m.patches;
}

// İkili girdi: dosyalardan doğrudan kompakt dizilere
template <class I>
void readBinary(const std::string& dir, GMesh<I>& g) {
    {
        FoamIn f(dir + "/points");
        f.vectors(g.points);
    }
    {
        FoamIn f(dir + "/faces");
        f.labels(g.offs, "faces (ofsetler)");
        f.labels(g.conn, "faces");
        if (g.offs.empty()) g.offs.push_back(0);
    }
    {
        FoamIn f(dir + "/owner");
        f.labels(g.owner, "owner");
    }
    {
        FoamIn f(dir + "/neighbour");
        f.labels(g.nbr, "neighbour");
    }
    g.patches = readBoundaryFile(dir + "/boundary");
}

// yaklaşık hücre merkezleri — approxCellCentres(Mesh) ile bit aynı (aynı işlem ve birikim sırası)
template <class I>
std::vector<Vec3> cellCentres(const GMesh<I>& g, int nT) {
    const size_t nC = z(g.nCells), nF = g.nF(), nI = g.nI();
    std::vector<Vec3> c(nC);
    std::vector<I> cnt(nC, 0);
    const size_t B = size_t(1) << 16;
    std::vector<Vec3> pa(std::min(B, std::max<size_t>(nF, 1)));
    for (size_t f0 = 0; f0 < nF; f0 += B) {
        const size_t f1 = std::min(nF, f0 + B);
        parallelRanges(nT, f1 - f0, [&](size_t b, size_t e) {
            for (size_t i = b; i < e; ++i) {
                const size_t f = f0 + i;
                Vec3 s;
                const I* fp = g.conn.data() + g.offs[f];
                const size_t ns = g.faceSize(f);
                for (size_t k = 0; k < ns; ++k) s += g.points[z(fp[k])];
                s /= scalar(static_cast<label>(ns));
                pa[i] = s;
            }
        });
        for (size_t f = f0; f < f1; ++f) {
            const size_t o = z(g.owner[f]);
            c[o] += pa[f - f0];
            ++cnt[o];
            if (f < nI) {
                const size_t n = z(g.nbr[f]);
                c[n] += pa[f - f0];
                ++cnt[n];
            }
        }
    }
    parallelRanges(nT, nC, [&](size_t b, size_t e) {
        for (size_t i = b; i < e; ++i) c[i] /= scalar(std::max<label>(1, static_cast<label>(cnt[i])));
    });
    return c;
}

// ---------------------------------------------------------------------------------------------------------------------
// Yazım: decomp.cpp writeProcessorMesh + polymesh_io writePolyMesh (ikili) ile bayt aynı biçim
// ---------------------------------------------------------------------------------------------------------------------
class OutFile {
public:
    explicit OutFile(const std::string& path) : final_(path), tmp_(path + ".tmp") {
        f_ = std::fopen(tmp_.c_str(), "wb");
        if (!f_) throw Error("yazılamadı: " + path + " (dizin var mı, yazma izni var mı?)");
        std::setvbuf(f_, nullptr, _IOFBF, size_t(1) << 20);
    }
    ~OutFile() {
        if (f_) std::fclose(f_);
        if (!published_) {
            std::error_code ec;
            fs::remove(tmp_, ec);
        }
    }
    OutFile(const OutFile&) = delete;
    OutFile& operator=(const OutFile&) = delete;
    void write(const void* p, size_t n) {
        const char* c = static_cast<const char*>(p);
        while (n > 0) {
            const size_t k = std::min<size_t>(n, size_t(1) << 28);
            if (std::fwrite(c, 1, k, f_) != k) throw Error("yazma hatası: " + final_ + " (disk dolu mu?)");
            c += k;
            n -= k;
        }
    }
    void str(const std::string& s) { write(s.data(), s.size()); }
    void publish() {
        std::FILE* f = f_;
        f_ = nullptr;
        if (std::fflush(f) != 0 || std::fclose(f) != 0) throw Error("yazma hatası: " + final_ + " (disk dolu mu?)");
        std::error_code ec;
        fs::rename(tmp_, final_, ec);
        if (ec) throw Error("yeniden adlandırılamadı: " + tmp_ + " -> " + final_ + " (" + ec.message() + ")");
        published_ = true;
    }

private:
    std::string final_, tmp_;
    std::FILE* f_ = nullptr;
    bool published_ = false;
};

// polymesh_io Headers::make (ikili, noteAfterObject=false) ile aynı metin
std::string foamHeader(int bits, const char* cls, const std::string& obj) {
    std::string h = "FoamFile\n{\n    version     2.0;\n    format      ";
    h += std::string("binary;\n    arch        \"LSB;label=") + std::to_string(bits) + ";scalar=64\";";
    h += std::string("\n    class       ") + cls + ";\n";
    h += "    location    \"constant/polyMesh\";\n    object      " + obj + ";\n";
    h += "}\n\n";
    return h;
}

// ikili label listesi: "<n>\n(" + ham bayt + ")\n"; boş liste "0\n". gen(i) i. değeri verir (sırayla çağrılır).
template <class Gen>
void writeBinList(OutFile& o, size_t n, int bits, Gen&& gen) {
    o.str(std::to_string(n) + "\n");
    if (n == 0) return;
    o.str("(");
    const size_t B = size_t(1) << 16;
    if (bits == 64) {
        std::vector<std::int64_t> buf(std::min(B, n));
        for (size_t i = 0; i < n;) {
            const size_t m = std::min(B, n - i);
            for (size_t j = 0; j < m; ++j) buf[j] = static_cast<std::int64_t>(gen(i + j));
            o.write(buf.data(), m * 8);
            i += m;
        }
    } else {
        std::vector<std::int32_t> buf(std::min(B, n));
        for (size_t i = 0; i < n;) {
            const size_t m = std::min(B, n - i);
            for (size_t j = 0; j < m; ++j) {
                const std::int64_t x = static_cast<std::int64_t>(gen(i + j));
                if (x > 0x7fffffffLL || x < -0x7fffffffLL - 1) throw Error("label=32 aralığı aşıldı (" + std::to_string(x) + ")");
                buf[j] = static_cast<std::int32_t>(x);
            }
            o.write(buf.data(), m * 4);
            i += m;
        }
    }
    o.str(")\n");
}

// decomp.cpp boundaryText ile aynı metin
std::string procBoundaryText(const std::vector<Patch>& patches, int nOrig, int rank, const std::vector<int>& nbrRanks) {
    std::string t =
        "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       polyBoundaryMesh;\n"
        "    location    \"constant/polyMesh\";\n    object      boundary;\n}\n\n";
    t += std::to_string(patches.size()) + "\n(\n";
    size_t pi = 0;
    for (size_t p = 0; p < patches.size(); ++p) {
        const Patch& pt = patches[p];
        t += "    " + pt.name + "\n    {\n        type            " + pt.type + ";\n";
        if (int(p) >= nOrig) t += "        inGroups        List<word> 1(processor);\n";
        t += "        nFaces          " + std::to_string(pt.size) + ";\n        startFace       " + std::to_string(pt.start) + ";\n";
        if (int(p) >= nOrig) {
            t += "        matchTolerance  0.0001;\n        transform       unknown;\n        myProcNo        " +
                 std::to_string(rank) + ";\n        neighbProcNo    " + std::to_string(nbrRanks[pi++]) + ";\n";
        }
        t += "    }\n";
    }
    t += ")\n";
    return t;
}

void writeTextAtomic(const std::string& file, const std::string& text) {
    OutFile o(file);
    o.str(text);
    o.publish();
}

// Parça -> hücre / parça -> yüz kovaları ve hücre yerel indisleri
template <class I>
struct PartIndex {
    std::vector<I> loc;                  // hücre -> kendi parçasındaki yerel indis (global sıra)
    std::vector<std::int64_t> cellStart; // P+1
    std::vector<I> cells;                // parça kovaları, global hücre artan
    std::vector<std::int64_t> faceStart; // P+1
    std::vector<I> faces;                // parça kovaları (sahip parçası + kesik iç yüzlerde komşu parçası), global yüz artan
};

// sayma sıralaması (paralel, deterministik): key(i, emit) her öğe için 1-2 kova bildirir
template <class I, class Keys>
void bucketSort(int nT, size_t n, int P, std::vector<std::int64_t>& start, std::vector<I>& out, Keys&& keys) {
    const size_t nb = z(std::max(1, nT));
    const size_t chunk = (n + nb - 1) / nb;
    std::vector<std::vector<std::int64_t>> cnt(nb, std::vector<std::int64_t>(z(P), 0));
    auto range = [&](size_t k, size_t& b, size_t& e) {
        b = std::min(n, k * chunk);
        e = std::min(n, (k + 1) * chunk);
    };
    auto pass = [&](bool scatter, std::vector<std::vector<std::int64_t>>& pos) {
        std::vector<std::thread> th;
        auto work = [&](size_t k) {
            size_t b, e;
            range(k, b, e);
            if (!scatter) {
                std::vector<std::int64_t>& c = cnt[k];
                for (size_t i = b; i < e; ++i) keys(i, [&](int p) { ++c[z(p)]; });
            } else {
                std::vector<std::int64_t>& q = pos[k];
                for (size_t i = b; i < e; ++i) keys(i, [&](int p) { out[z(q[z(p)]++)] = static_cast<I>(i); });
            }
        };
        if (nb == 1 || n < 8192) {
            for (size_t k = 0; k < nb; ++k) work(k);
            return;
        }
        for (size_t k = 1; k < nb; ++k) th.emplace_back(work, k);
        work(0);
        for (auto& t : th) t.join();
    };
    std::vector<std::vector<std::int64_t>> pos;
    pass(false, pos);
    start.assign(z(P) + 1, 0);
    for (size_t p = 0; p < z(P); ++p) {
        std::int64_t s = 0;
        for (size_t k = 0; k < nb; ++k) s += cnt[k][p];
        start[p + 1] = start[p] + s;
    }
    pos.assign(nb, std::vector<std::int64_t>(z(P), 0));
    for (size_t p = 0; p < z(P); ++p) {
        std::int64_t s = start[p];
        for (size_t k = 0; k < nb; ++k) {
            pos[k][p] = s;
            s += cnt[k][p];
        }
    }
    std::vector<std::vector<std::int64_t>>().swap(cnt);
    out.assign(z(start[z(P)]), 0);
    pass(true, pos);
}

// sıralı nokta listesinde global -> yerel arama (kova tablosu; ortalama O(1))
template <class I>
class PointLookup {
public:
    explicit PointLookup(const std::vector<I>& pm) : pm_(pm) {
        if (pm.empty()) return;
        lo_ = static_cast<std::int64_t>(pm.front());
        const std::uint64_t span = std::uint64_t(static_cast<std::int64_t>(pm.back()) - lo_) + 1;
        while ((span >> shift_) > 2 * std::uint64_t(pm.size()) + 1) ++shift_;
        const size_t nbk = z(span >> shift_) + 1;
        start_.assign(nbk + 1, 0);
        for (I v : pm) ++start_[bucket(v) + 1];
        for (size_t b = 0; b < nbk; ++b) start_[b + 1] += start_[b];
    }
    I operator()(I g) const {
        const size_t b = bucket(g);
        auto first = pm_.begin() + static_cast<std::ptrdiff_t>(start_[b]);
        auto last = pm_.begin() + static_cast<std::ptrdiff_t>(start_[b + 1]);
        auto it = std::lower_bound(first, last, g);
        return static_cast<I>(it - pm_.begin());
    }

private:
    size_t bucket(I v) const { return z(std::uint64_t(static_cast<std::int64_t>(v) - lo_) >> shift_); }
    const std::vector<I>& pm_;
    std::int64_t lo_ = 0;
    unsigned shift_ = 0;
    std::vector<std::int64_t> start_;
};

// Tek parçanın processor dizinini yazar (buildRank + writeProcessorMesh ile bayt aynı)
template <class I>
void writePart(const GMesh<I>& g, const std::vector<int>& part, const PartIndex<I>& ix, int P, int r,
               const std::string& procDir) {
    const size_t nI = g.nI();
    const I* cells = ix.cells.data() + ix.cellStart[z(r)];
    const size_t nc = z(ix.cellStart[z(r) + 1] - ix.cellStart[z(r)]);
    if (nc == 0) throw Error("ayrıştırma: rank " + std::to_string(r) + " hücresiz");
    const I* fl = ix.faces.data() + ix.faceStart[z(r)];
    const size_t nfl = z(ix.faceStart[z(r) + 1] - ix.faceStart[z(r)]);
    const size_t bBegin = z(std::lower_bound(fl, fl + nfl, static_cast<I>(nI)) - fl);

    struct IntF { I o, n, f; };
    struct ProcF { int nbr; I f; I cell; signed char flip; };
    std::vector<IntF> intl;
    std::vector<ProcF> prc;
    for (size_t i = 0; i < bBegin; ++i) {
        const I f = fl[i];
        const I o = g.owner[z(f)], n = g.nbr[z(f)];
        const int ro = part[z(o)], rn = part[z(n)];
        if (ro == r && rn == r) intl.push_back({ix.loc[z(o)], ix.loc[z(n)], f});
        else if (ro == r) prc.push_back({rn, f, ix.loc[z(o)], 1});
        else prc.push_back({ro, f, ix.loc[z(n)], -1});
    }
    // buildRank ile aynı sıralama (aynı giriş sırası + aynı karşılaştırma -> aynı permütasyon)
    std::sort(intl.begin(), intl.end(), [](const IntF& a, const IntF& b) { return a.o < b.o || (a.o == b.o && a.n < b.n); });
    std::stable_sort(prc.begin(), prc.end(), [](const ProcF& a, const ProcF& b) { return a.nbr < b.nbr; });

    // yerel yüz listesi: iç (üst üçgen), özgün yamalar (özgün sıra), işlemci yamaları (komşu artan, global yüz artan)
    const size_t nIntL = intl.size();
    std::vector<I> gface;
    std::vector<signed char> flip;
    std::vector<I> own, nbrL(nIntL);
    const size_t nFL = nfl;   // her yüz tam bir kez yer alır
    gface.reserve(nFL);
    flip.reserve(nFL);
    own.reserve(nFL);
    for (size_t i = 0; i < nIntL; ++i) {
        gface.push_back(intl[i].f);
        flip.push_back(1);
        own.push_back(intl[i].o);
        nbrL[i] = intl[i].n;
    }
    std::vector<IntF>().swap(intl);
    std::vector<Patch> patches;
    patches.reserve(g.patches.size() + 8);
    for (const Patch& gp : g.patches) {
        Patch p;
        p.name = gp.name;
        p.type = gp.type;
        p.start = label(gface.size());
        const I a = static_cast<I>(gp.start), b = static_cast<I>(gp.start + gp.size);
        const I* lo = std::lower_bound(fl + bBegin, fl + nfl, a);
        const I* hi = std::lower_bound(lo, fl + nfl, b);
        for (const I* q = lo; q < hi; ++q) {
            gface.push_back(*q);
            flip.push_back(1);
            own.push_back(ix.loc[z(g.owner[z(*q)])]);
        }
        p.size = label(gface.size()) - p.start;
        patches.push_back(p);
    }
    const int nOrig = int(patches.size());
    std::vector<int> nbrRanks;
    for (size_t i = 0; i < prc.size();) {
        size_t j = i;
        while (j < prc.size() && prc[j].nbr == prc[i].nbr) ++j;
        Patch p;
        p.name = procPatchName(r, prc[i].nbr);
        p.type = "processor";
        p.start = label(gface.size());
        for (size_t k = i; k < j; ++k) {
            gface.push_back(prc[k].f);
            flip.push_back(prc[k].flip);
            own.push_back(prc[k].cell);
        }
        p.size = label(gface.size()) - p.start;
        patches.push_back(p);
        nbrRanks.push_back(prc[i].nbr);
        i = j;
    }
    std::vector<ProcF>().swap(prc);
    const size_t nFp = gface.size();
    if (nFp != nfl) throw Error("ayrıştırma: rank " + std::to_string(r) + " yüz sınıflaması tutarsız (iç hata)");

    // noktalar: kullanılan global noktalar artan
    size_t nConn = 0;
    for (size_t k = 0; k < nFp; ++k) nConn += g.faceSize(z(gface[k]));
    std::vector<I> pointMap;
    {
        std::vector<I> ids;
        ids.reserve(nConn);
        for (size_t k = 0; k < nFp; ++k) {
            const size_t f = z(gface[k]);
            const I* fp = g.conn.data() + g.offs[f];
            ids.insert(ids.end(), fp, fp + g.faceSize(f));
        }
        std::sort(ids.begin(), ids.end());
        ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
        pointMap.assign(ids.begin(), ids.end());
    }
    const PointLookup<I> lookup(pointMap);

    // label genişliği: writeProcessorMesh(labelBits=0) ile aynı kural
    std::int64_t mx = std::max<std::int64_t>({static_cast<std::int64_t>(pointMap.size()), static_cast<std::int64_t>(nc),
                                              static_cast<std::int64_t>(nFp), static_cast<std::int64_t>(nConn),
                                              static_cast<std::int64_t>(nFp + 1), static_cast<std::int64_t>(patches.size())});
    mx = std::max<std::int64_t>(mx, static_cast<std::int64_t>(cells[nc - 1]));
    if (!pointMap.empty()) mx = std::max<std::int64_t>(mx, static_cast<std::int64_t>(pointMap.back()));
    for (size_t k = 0; k < nFp; ++k) mx = std::max<std::int64_t>(mx, static_cast<std::int64_t>(gface[k]) + 1);
    const int bits = mx <= 0x7fffffffLL ? 32 : 64;

    const std::string pm = procDir + "/constant/polyMesh";
    std::error_code ec;
    fs::create_directories(pm, ec);
    if (ec) throw Error("dizin oluşturulamadı: " + pm + " (" + ec.message() + ")");

    {   // points
        OutFile o(pm + "/points");
        o.str(foamHeader(bits, "vectorField", "points"));
        o.str(std::to_string(pointMap.size()) + "\n");
        if (!pointMap.empty()) {
            o.str("(");
            const size_t B = size_t(1) << 15;
            std::vector<Vec3> buf(std::min(B, pointMap.size()));
            for (size_t i = 0; i < pointMap.size();) {
                const size_t m = std::min(B, pointMap.size() - i);
                for (size_t j = 0; j < m; ++j) buf[j] = g.points[z(pointMap[i + j])];
                o.write(buf.data(), m * 24);
                i += m;
            }
            o.str(")\n");
        }
        o.publish();
    }
    {   // faces (faceCompactList): ofsetler + yerel nokta indisleri (ters yüz: [p0, p(n-1) ... p1])
        OutFile o(pm + "/faces");
        o.str(foamHeader(bits, "faceCompactList", "faces"));
        std::int64_t acc = 0;
        writeBinList(o, nFp + 1, bits, [&](size_t i) -> std::int64_t {
            if (i > 0) acc += static_cast<std::int64_t>(g.faceSize(z(gface[i - 1])));
            return acc;
        });
        o.str("\n");
        size_t fk = 0, kk = 0;   // sırayla üretim: yüz fk'nın kk. noktası
        writeBinList(o, nConn, bits, [&](size_t) -> std::int64_t {
            size_t f = z(gface[fk]);
            size_t ns = g.faceSize(f);
            while (kk >= ns) {
                ++fk;
                kk = 0;
                f = z(gface[fk]);
                ns = g.faceSize(f);
            }
            const I* fp = g.conn.data() + g.offs[f];
            const size_t k = (flip[fk] > 0 || kk == 0) ? kk : ns - kk;
            ++kk;
            return static_cast<std::int64_t>(lookup(fp[k]));
        });
        o.publish();
    }
    LabelListOptions lo;
    lo.binary = true;
    lo.labelBits = bits;
    lo.location = "constant/polyMesh";
    {
        const std::string meta = "nPoints:" + std::to_string(pointMap.size()) + " nCells:" + std::to_string(nc) +
                                 " nFaces:" + std::to_string(nFp) + " nInternalFaces:" + std::to_string(nIntL);
        LabelListOptions lm = lo;
        lm.note = meta;
        std::vector<label> v(own.begin(), own.end());
        std::vector<I>().swap(own);
        writeLabelList(pm + "/owner", v, lm);
        v.assign(nbrL.begin(), nbrL.end());
        std::vector<I>().swap(nbrL);
        writeLabelList(pm + "/neighbour", v, lm);
    }
    writeTextAtomic(pm + "/boundary", procBoundaryText(patches, nOrig, r, nbrRanks));
    {
        std::vector<label> v(cells, cells + nc);
        writeLabelList(pm + "/cellProcAddressing", v, lo);
        v.assign(pointMap.begin(), pointMap.end());
        std::vector<I>().swap(pointMap);
        writeLabelList(pm + "/pointProcAddressing", v, lo);
        v.resize(nFp);
        for (size_t f = 0; f < nFp; ++f) v[f] = encodeFaceProc(static_cast<label>(gface[f]), flip[f] < 0);
        writeLabelList(pm + "/faceProcAddressing", v, lo);
        v.assign(patches.size(), -1);
        for (int p = 0; p < nOrig; ++p) v[z(p)] = p;
        writeLabelList(pm + "/boundaryProcAddressing", v, lo);
    }
    (void)P;
}

std::string isoTime(std::time_t t) {
    const std::tm* tmv = std::gmtime(&t);   // yalnız ana iş parçacığından çağrılır
    if (!tmv) return "";
    char b[32];
    std::strftime(b, sizeof b, "%Y-%m-%dT%H:%M:%SZ", tmv);
    return b;
}

// dosyanın değiştirilme zamanı (UTC, saniye) — taşınabilir: file_clock ile system_clock farkı üzerinden
std::string fileTimeUtc(const std::string& p) {
    std::error_code ec;
    const auto ft = fs::last_write_time(p, ec);
    if (ec) return "";
    const auto sys = std::chrono::system_clock::now() +
                     std::chrono::duration_cast<std::chrono::system_clock::duration>(ft - fs::file_time_type::clock::now());
    const auto secs = std::chrono::duration_cast<std::chrono::seconds>(sys.time_since_epoch()).count();
    return isoTime(static_cast<std::time_t>(secs));
}

std::vector<std::string> existingProcessorDirs(const std::string& root) {
    std::vector<std::string> out;
    std::error_code ec;
    if (!fs::is_directory(root, ec)) return out;
    for (const auto& e : fs::directory_iterator(root, ec)) {
        const std::string n = e.path().filename().string();
        if (n.size() > 9 && n.compare(0, 9, "processor") == 0 &&
            std::all_of(n.begin() + 9, n.end(), [](char c) { return c >= '0' && c <= '9'; }) && e.is_directory(ec))
            out.push_back(n);
    }
    std::sort(out.begin(), out.end());
    return out;
}

void checkNoProcessorDirs(const std::string& root) {
    const auto ex = existingProcessorDirs(root);
    if (ex.empty()) return;
    std::string list;
    for (size_t i = 0; i < ex.size() && i < 5; ++i) list += (i ? ", " : "") + ex[i];
    if (ex.size() > 5) list += ", ... (" + std::to_string(ex.size()) + " dizin)";
    throw Error("vaka kökünde önceki ayrıştırmaya ait processor dizinleri var (" + root + ": " + list +
                "). Araç üzerine yazmaz ve hiçbir şey silmez: eski processor* dizinlerini (ve decomp.json'u) silin ya da "
                "taşıyın, sonra yeniden çalıştırın.");
}

struct SourceInfo {
    std::string path;
    std::uint64_t bytes = 0;
    std::string mtime;
};

template <class I>
DecomposeToolReport runPipeline(GMesh<I>& g, const SourceInfo& src, const std::string& outRoot,
                                const DecomposeToolOptions& opt, double tRead, bool streamed) {
    const int nT = resolveThreads(opt.nThreads);
    const int P = opt.nParts;
    DecomposeToolReport rep;
    rep.root = outRoot;
    rep.source = src.path;
    rep.streamed = streamed;
    rep.indexBits = int(sizeof(I) * 8);
    rep.tRead = tRead;
    auto t0 = Clock::now();
    validateAndCount(g, nT);
    rep.nCells = g.nCells;
    rep.nFaces = label(g.nF());
    rep.nInternalFaces = label(g.nI());
    rep.nPoints = label(g.points.size());
    if (P < 1) throw Error("--decompose: parça sayısı >= 1 olmalı");
    if (label(P) > g.nCells)
        throw Error("--decompose: parça sayısı (" + std::to_string(P) + ") hücre sayısından (" + std::to_string(g.nCells) +
                    ") büyük");
    if (opt.verbose)
        std::printf("Ağ: %lld hücre, %lld yüz (%lld iç), %lld nokta; %d yama; indis %d bit; okuma %.2f s (%s)\n",
                    (long long)rep.nCells, (long long)rep.nFaces, (long long)rep.nInternalFaces, (long long)rep.nPoints,
                    int(g.patches.size()), rep.indexBits, tRead, streamed ? "akışlı ikili" : "readPolyMesh");
    std::vector<int> part;
    {
        std::vector<Vec3> centres = cellCentres(g, nT);
        rep.tCentres = secondsSince(t0);
        t0 = Clock::now();
        CompactCellGraph graph = buildCompactCellGraph(label(g.nCells), label(g.nI()), g.owner.data(), g.nbr.data(), nT);
        PartOptions po = opt.part;
        po.nThreads = nT;
        part = partition(centres, graph, P, opt.method, po);
        std::vector<Vec3>().swap(centres);
        rep.stats = partitionStats(graph, po.cellWeights, part, P, nT);
        rep.tPartition = secondsSince(t0);
    }
    if (opt.verbose)
        std::printf("Bölümleme (%s, %d parça): dengesizlik %.4f, kesik yüz %lld (%.4f), en çok komşu %d, bağlı %s; %.2f s\n",
                    partMethodName(opt.method), P, rep.stats.imbalance, (long long)rep.stats.nCutFaces,
                    rep.stats.cutRatio, rep.stats.maxNeighbours, rep.stats.allConnected ? "evet" : "HAYIR",
                    rep.tCentres + rep.tPartition);
    if (opt.cellRankOut) *opt.cellRankOut = part;

    t0 = Clock::now();
    PartIndex<I> ix;
    {
        const size_t nC = z(g.nCells);
        ix.loc.resize(nC);
        std::vector<std::int64_t> c(z(P), 0);
        for (size_t i = 0; i < nC; ++i) ix.loc[i] = static_cast<I>(c[z(part[i])]++);
        bucketSort<I>(nT, nC, P, ix.cellStart, ix.cells, [&](size_t i, auto emit) { emit(part[i]); });
        const size_t nI = g.nI();
        bucketSort<I>(nT, g.nF(), P, ix.faceStart, ix.faces, [&](size_t f, auto emit) {
            const int po = part[z(g.owner[f])];
            emit(po);
            if (f < nI) {
                const int pn = part[z(g.nbr[f])];
                if (pn != po) emit(pn);
            }
        });
    }
    // parçalar iş parçacıklarına (atomik sayaç); hata: en küçük parça numarasınınki raporlanır
    {
        const int nW = std::max(1, std::min(nT, P));
        std::atomic<int> next{0};
        std::atomic<bool> stop{false};
        std::mutex mu;
        int errRank = -1;
        std::string errMsg;
        bool errAlloc = false;
        auto worker = [&]() {
            for (;;) {
                if (stop) return;
                const int r = next++;
                if (r >= P) return;
                try {
                    writePart(g, part, ix, P, r, processorDir(outRoot, r));
                } catch (const std::bad_alloc&) {
                    std::lock_guard<std::mutex> lk(mu);
                    if (errRank < 0 || r < errRank) {
                        errRank = r;
                        errMsg = "bellek yetersiz";
                        errAlloc = true;
                    }
                    stop = true;
                } catch (const std::exception& e) {
                    std::lock_guard<std::mutex> lk(mu);
                    if (errRank < 0 || r < errRank) {
                        errRank = r;
                        errMsg = e.what();
                        errAlloc = false;
                    }
                    stop = true;
                }
            }
        };
        std::vector<std::thread> th;
        for (int i = 1; i < nW; ++i) th.emplace_back(worker);
        worker();
        for (auto& t : th) t.join();
        if (errRank >= 0) {
            if (errAlloc) throw std::bad_alloc();
            throw Error("processor" + std::to_string(errRank) + " yazılamadı: " + errMsg +
                        " (kısmen yazılmış processor dizinleri kaldı; decomp.json yazılmadı)");
        }
    }
    rep.tWrite = secondsSince(t0);

    // decomp.json (en son; deterministik: süre/iş parçacığı sayısı içermez)
    Json j = Json::object();
    j.set("schema", "oscar-private-decomp/1");
    j.set("nParts", P);
    j.set("method", partMethodName(opt.method));
    j.set("tool", opt.toolVersion.empty() ? std::string("oscar_private --decompose") : opt.toolVersion);
    Json gl = Json::object();
    gl.set("nCells", (long long)rep.nCells);
    gl.set("nFaces", (long long)rep.nFaces);
    gl.set("nInternalFaces", (long long)rep.nInternalFaces);
    gl.set("nPoints", (long long)rep.nPoints);
    gl.set("nPatches", int(g.patches.size()));
    j.set("global", gl);
    Json so = Json::object();
    so.set("path", src.path);
    so.set("bytes", (long long)src.bytes);
    so.set("mtime_utc", src.mtime);
    j.set("source", so);
    Json po = Json::object();
    po.set("refine", opt.part.refine);
    po.set("repairConnectivity", opt.part.repairConnectivity);
    po.set("imbalanceTol", opt.part.imbalanceTol);
    j.set("options", po);
    const PartStats& s = rep.stats;
    Json st = Json::object();
    st.set("imbalance", s.imbalance);
    st.set("nCutFaces", (long long)s.nCutFaces);
    st.set("cutRatio", s.cutRatio);
    st.set("cellsPerPart", s.cellsPerPart);
    st.set("procFacesPerCell", s.procFacesPerCell);
    st.set("maxProcFacesPerCell", s.maxProcFacesPerCell);
    st.set("procFaceFraction", s.procFaceFraction);
    st.set("maxProcFaceFraction", s.maxProcFaceFraction);
    st.set("avgNeighbours", s.avgNeighbours);
    st.set("maxNeighbours", s.maxNeighbours);
    st.set("allConnected", s.allConnected);
    st.set("graphComponents", s.graphComponents);
    Json pc = Json::array(), pf = Json::array(), pn = Json::array(), pk = Json::array();
    for (int p = 0; p < P; ++p) {
        pc.push((long long)s.nCells[z(p)]);
        pf.push((long long)s.procFaces[z(p)]);
        pn.push(s.nNeighbours[z(p)]);
        pk.push(s.nComponents[z(p)]);
    }
    st.set("nCells", pc);
    st.set("procFaces", pf);
    st.set("nNeighbours", pn);
    st.set("nComponents", pk);
    j.set("partStats", st);
    Json fm = Json::object();
    fm.set("format", "binary");
    fm.set("scalarBits", 64);
    fm.set("labelBits", "32 (tüm sayılar < 2^31) ya da 64, parça başına");
    fm.set("processorDir", "processor<K>/constant/polyMesh");
    j.set("output", fm);
    writeTextAtomic(outRoot + "/decomp.json", j.dump(1) + "\n");
    if (opt.verbose)
        std::printf("Yazıldı: %s/processor0..%d + decomp.json; yazım %.2f s\n", outRoot.c_str(), P - 1, rep.tWrite);
    return rep;
}

bool fits32(std::uint64_t v) { return v < 0x7fffffffULL; }

}  // namespace

// ---------------------------------------------------------------------------------------------------------------------
DecomposeToolReport decomposePolyMesh(const std::string& meshPath, const std::string& outRoot,
                                      const DecomposeToolOptions& opt, double scale) {
    if (opt.nParts < 1) throw Error("--decompose: parça sayısı >= 1 olmalı");
    checkNoProcessorDirs(outRoot);
    const auto t0 = Clock::now();
    const std::string dir = resolveMeshDir(meshPath);
    SourceInfo src;
    {
        std::error_code ec;
        const fs::path ap = fs::absolute(dir, ec);
        src.path = ec ? dir : ap.lexically_normal().generic_string();
    }
    for (const char* n : {"points", "faces", "owner", "neighbour", "boundary"}) {
        std::error_code ec;
        const auto sz = fs::file_size(dir + "/" + n, ec);
        if (!ec) src.bytes += std::uint64_t(sz);
    }
    src.mtime = fileTimeUtc(dir + "/faces");
    // biçim yoklaması: başlıklar + ilk sayılar
    bool streamed = true;
    std::uint64_t nPts = 0, nOffs = 0;
    {
        FoamIn f(dir + "/points");
        streamed = streamed && f.binary();
        nPts = f.count();
    }
    {
        FoamIn f(dir + "/faces");
        streamed = streamed && f.binary() && f.cls() == "faceCompactList";
        nOffs = f.count();
    }
    for (const char* n : {"owner", "neighbour"}) {
        FoamIn f(dir + "/" + n);
        streamed = streamed && f.binary();
    }
    const bool use32 = fits32(nPts) && fits32(nOffs) && !opt.forceIndex64;
    auto finish = [&](auto& g, double tRead) {
        if (scale != 1.0)
            for (auto& p : g.points) p *= scale;
        return runPipeline(g, src, outRoot, opt, tRead, streamed);
    };
    if (streamed) {
        if (use32) {
            GMesh<std::int32_t> g;
            readBinary(dir, g);
            return finish(g, secondsSince(t0));
        }
        GMesh<std::int64_t> g;
        readBinary(dir, g);
        return finish(g, secondsSince(t0));
    }
    PolyMeshReadOptions ro;
    ro.threads = resolveThreads(opt.nThreads);
    Mesh m = readPolyMesh(dir, ro);
    if (fits32(std::uint64_t(m.points.size())) && fits32(std::uint64_t(m.nFaces()) + 1) && !opt.forceIndex64) {
        GMesh<std::int32_t> g;
        fromMesh(std::move(m), g);
        return finish(g, secondsSince(t0));
    }
    GMesh<std::int64_t> g;
    fromMesh(std::move(m), g);
    return finish(g, secondsSince(t0));
}

DecomposeToolReport decomposeCase(const std::string& caseFile, const DecomposeToolOptions& opt) {
    CaseSpec cs = CaseSpec::load(caseFile);
    const Json& mj = cs.raw["mesh"];
    const std::string type = mj.str("type", "polyMesh");
    const double scale = mj.num("scale", 1.0);
    if (type == "polyMesh") {
        std::string p = mj.str("path", "constant/polyMesh");
        const bool abs = !p.empty() && (p[0] == '/' || p[0] == '\\' || (p.size() > 1 && p[1] == ':'));
        if (!abs) p = cs.caseDir + "/" + p;
        const std::string dir = resolveMeshDir(p);
        const fs::path pd = fs::path(dir).lexically_normal();
        fs::path pmd = pd;
        if (pmd.filename().empty()) pmd = pmd.parent_path();
        std::string root;
        if (pmd.filename() == "polyMesh" && pmd.parent_path().filename() == "constant")
            root = pmd.parent_path().parent_path().string();
        if (root.empty()) root = cs.caseDir;
        return decomposePolyMesh(dir, root, opt, scale);
    }
    if (type != "box") throw Error("mesh.type: polyMesh | box");
    // kutu ağı: bellek içi kurulur (loadMesh: doğrulama + ölçek), kompakt dizilere aktarılır
    checkNoProcessorDirs(cs.caseDir);
    const auto t0 = Clock::now();
    Mesh m = cs.loadMesh();
    SourceInfo src;
    {
        std::error_code ec2;
        const fs::path ap = fs::absolute(caseFile, ec2);
        src.path = ec2 ? caseFile : ap.lexically_normal().generic_string();
    }
    std::error_code ec;
    const auto sz = fs::file_size(caseFile, ec);
    src.bytes = ec ? 0 : std::uint64_t(sz);
    src.mtime = fileTimeUtc(caseFile);
    // geometri alanları gereksiz
    m.Sf.clear(); m.magSf.clear(); m.Cf.clear(); m.C.clear(); m.V.clear(); m.w.clear(); m.deltaCoeff.clear();
    m.corrVec.clear(); m.skewVec.clear(); m.wallDist.clear(); m.cellFaces.clear();
    if (fits32(std::uint64_t(m.points.size())) && fits32(std::uint64_t(m.nFaces()) + 1) && !opt.forceIndex64) {
        GMesh<std::int32_t> g;
        fromMesh(std::move(m), g);
        return runPipeline(g, src, cs.caseDir, opt, secondsSince(t0), false);
    }
    GMesh<std::int64_t> g;
    fromMesh(std::move(m), g);
    return runPipeline(g, src, cs.caseDir, opt, secondsSince(t0), false);
}

bool wantsDecompose(int argc, char** argv) {
    for (int i = 1; i < argc; ++i)
        if (std::string(argv[i]) == "--decompose") return true;
    return false;
}

const char* decomposeUsage() {
    return "          oscar_private <vaka.json> --decompose N [--method rcb|graph] [--threads T]\n"
           "  --decompose N  ön ayrıştırma: ağı N parçaya böler; <vaka kökü>/processor<K>/constant/polyMesh (ikili) +\n"
           "                 *ProcAddressing + kökte decomp.json yazar (vaka kökü: polyMesh'in iki üstü; kutu ağında vaka\n"
           "                 dosyasının dizini). Kökte processor<N> dizini varsa HATA verir (üzerine yazmaz, silmez).\n"
           "  --method M     bölümleme yöntemi: rcb (varsayılan) | graph\n"
           "  --threads T    iş parçacığı sayısı (varsayılan: donanım); sonuç T'den bağımsızdır (bayt aynı)\n";
}

int decomposeMain(int argc, char** argv, const std::string& version) {
    std::setvbuf(stdout, nullptr, _IOLBF, 1 << 14);
    auto usage = [&](const std::string& msg) {
        std::printf("HATA: %s\n", msg.c_str());
        std::printf("Kullanım:\n%s", decomposeUsage());
        std::fflush(stdout);
        return 2;
    };
    std::string caseFile;
    DecomposeToolOptions opt;
    bool haveN = false;
    auto parseInt = [](const std::string& s, long long& v) {
        if (s.empty()) return false;
        size_t i = 0;
        long long x = 0;
        for (; i < s.size(); ++i) {
            if (s[i] < '0' || s[i] > '9') return false;
            x = x * 10 + (s[i] - '0');
            if (x > 100000000LL) return false;
        }
        v = x;
        return true;
    };
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto value = [&](const char* what) -> const char* {
            if (i + 1 >= argc || std::string(argv[i + 1]).rfind("--", 0) == 0) return nullptr;
            (void)what;
            return argv[++i];
        };
        if (a == "--help" || a == "-h") {
            std::printf("Kullanım:\n%s", decomposeUsage());
            return 0;
        } else if (a == "--decompose") {
            const char* v = value("--decompose");
            long long n = 0;
            if (!v) return usage("--decompose bir parça sayısı ister (örn. --decompose 64)");
            if (!parseInt(v, n) || n < 1) return usage(std::string("--decompose: geçersiz parça sayısı '") + v + "' (>= 1 tamsayı)");
            opt.nParts = int(n);
            haveN = true;
        } else if (a == "--method") {
            const char* v = value("--method");
            if (!v) return usage("--method bir yöntem ister (rcb | graph)");
            try {
                opt.method = partMethodFromString(v);
            } catch (const std::exception&) {
                return usage(std::string("--method: geçersiz yöntem '") + v + "' (rcb | graph)");
            }
        } else if (a == "--threads") {
            const char* v = value("--threads");
            long long n = 0;
            if (!v) return usage("--threads bir sayı ister");
            if (!parseInt(v, n) || n < 1 || n > 1024) return usage(std::string("--threads: geçersiz değer '") + v + "' (1..1024)");
            opt.nThreads = int(n);
        } else if (a.size() > 1 && a[0] == '-') {
            return usage("bilinmeyen bayrak '" + a + "' (--decompose ile yalnız --method, --threads geçerli)");
        } else if (!caseFile.empty()) {
            return usage("birden fazla vaka dosyası verildi ('" + caseFile + "' ve '" + a + "')");
        } else {
            caseFile = a;
        }
    }
    if (!haveN) return usage("--decompose N gerekli");
    if (caseFile.empty()) return usage("vaka dosyası (.json) verilmedi");
    opt.toolVersion = "OSCAR Private " + version + " --decompose (İP-8d2)";
    const auto t0 = Clock::now();
    try {
        std::printf("OSCAR Private %s — ön ayrıştırma: %s -> %d parça (%s, %d iş parçacığı)\n", version.c_str(),
                    caseFile.c_str(), opt.nParts, partMethodName(opt.method), resolveThreads(opt.nThreads));
        const DecomposeToolReport r = decomposeCase(caseFile, opt);
        std::printf("AYRIŞTIRMA TAMAM: %d parça, %lld hücre, kök %s, toplam %.2f s (okuma %.2f, merkez %.2f, bölümleme "
                    "%.2f, yazım %.2f)\n",
                    opt.nParts, (long long)r.nCells, r.root.c_str(), secondsSince(t0), r.tRead, r.tCentres, r.tPartition,
                    r.tWrite);
        std::fflush(stdout);
        return 0;
    } catch (const std::bad_alloc&) {
        std::printf("HATA: bellek yetersiz (ağ bu makine için çok büyük)\n");
        std::fflush(stdout);
        return 1;
    } catch (const std::exception& e) {
        std::printf("HATA: %s\n", e.what());
        std::fflush(stdout);
        return 1;
    }
}

}  // namespace oscar
