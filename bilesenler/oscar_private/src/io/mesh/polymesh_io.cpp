// OpenFOAM polyMesh dosya biçimi okuyucu/yazıcı — özgün uygulama (yalnız dosya biçimi uyumluluğu).
// Desteklenen: format ascii|binary, arch "LSB;label=32|64;scalar=32|64", faces: faceList | faceCompactList.
// Okuma akışlıdır: dosya bütünüyle belleğe alınmaz. İkili listeler doğrudan hedef diziye okunur; ascii listeler
// sınırlı bir pencere (PolyMeshReadOptions::blockBytes) üzerinden, isteğe bağlı çok iş parçacıklı ayrıştırılır.
// Yazma akışlı ve atomiktir: <ad>.tmp'ye yazılır, hepsi bitince yeniden adlandırılır.
#include <algorithm>
#include <cctype>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <thread>
#include <type_traits>

#include "mesh/mesh.hpp"
#include "io/mesh/polymesh_io.hpp"

namespace oscar {

namespace {

namespace fs = std::filesystem;

static_assert(sizeof(label) == 8, "label 64 bit varsayılır");
static_assert(sizeof(scalar) == 8, "scalar 64 bit varsayılır");
static_assert(sizeof(Vec3) == 3 * sizeof(double), "Vec3 üç ardışık double olmalı");

bool hostLittleEndian() {
    const std::uint16_t one = 1;
    unsigned char b = 0;
    std::memcpy(&b, &one, 1);
    return b == 1;
}

inline bool isWs(char c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v'; }

// ---------------------------------------------------------------------------------------------------------------------
// Tamponlu dosya girişi: pencere [b_, e_); sentinel NUL (strtod için) her zaman buf_[e_]
// ---------------------------------------------------------------------------------------------------------------------
class FileIn {
public:
    FileIn(const std::string& path, std::size_t cap) : path_(path) {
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
        size_ = ec ? ~std::uint64_t(0) : std::uint64_t(sz);
        cap_ = std::max<std::size_t>(cap, 4096);
        buf_.assign(cap_ + 1, 0);
    }
    ~FileIn() {
        if (f_) std::fclose(f_);
    }
    FileIn(const FileIn&) = delete;
    FileIn& operator=(const FileIn&) = delete;

    const std::string& path() const { return path_; }
    std::uint64_t fileSize() const { return size_; }
    std::uint64_t offset() const { return totalRead_ - (e_ - b_); }
    std::uint64_t remaining() const { return size_ == ~std::uint64_t(0) ? size_ : (size_ > offset() ? size_ - offset() : 0); }
    const char* cur() const { return buf_.data() + b_; }
    std::size_t avail() const { return e_ - b_; }
    void advance(std::size_t n) { b_ += n; }

    // en az 'want' bayt pencerede olsun (dosya sonuna kadar); sağlandıysa true
    bool fill(std::size_t want) {
        if (e_ - b_ >= want) return true;
        if (want > cap_) {
            std::vector<char> nb(want + 1, 0);
            std::memcpy(nb.data(), buf_.data() + b_, e_ - b_);
            buf_.swap(nb);
            e_ -= b_;
            b_ = 0;
            cap_ = want;
        } else if (b_ > 0) {
            std::memmove(buf_.data(), buf_.data() + b_, e_ - b_);
            e_ -= b_;
            b_ = 0;
        }
        while (e_ - b_ < want && !eof_) {
            const std::size_t room = cap_ - e_;
            const std::size_t got = std::fread(buf_.data() + e_, 1, room, f_);
            e_ += got;
            totalRead_ += got;
            if (got < room) {
                if (std::ferror(f_)) throw Error(path_ + ": okuma hatası");
                eof_ = true;
            }
        }
        buf_[e_] = 0;
        return e_ - b_ >= want;
    }
    int peekc() {
        if (b_ == e_ && !fill(1)) return -1;
        return (unsigned char)buf_[b_];
    }
    int getc() {
        const int c = peekc();
        if (c >= 0) ++b_;
        return c;
    }
    // tam n bayt: önce pencere, kalanı doğrudan hedefe (kopyasız)
    bool read(void* dst, std::size_t n) {
        char* d = static_cast<char*>(dst);
        const std::size_t have = std::min<std::size_t>(e_ - b_, n);
        if (have) std::memcpy(d, buf_.data() + b_, have);
        b_ += have;
        d += have;
        n -= have;
        while (n > 0) {
            const std::size_t chunk = std::min<std::size_t>(n, std::size_t(1) << 28);
            const std::size_t got = std::fread(d, 1, chunk, f_);
            totalRead_ += got;
            if (got < chunk) {
                if (std::ferror(f_)) throw Error(path_ + ": okuma hatası");
                return false;
            }
            d += got;
            n -= got;
        }
        return true;
    }

private:
    std::string path_;
    std::FILE* f_ = nullptr;
    std::vector<char> buf_;
    std::size_t cap_ = 0, b_ = 0, e_ = 0;
    std::uint64_t totalRead_ = 0, size_ = 0;
    bool eof_ = false;
};

// ascii ayrıştırma hatası (iş parçacıklarında da kullanılır); işaretçi pencere içindedir
struct ParseFail {
    const char* at;
    const char* msg;
};

// ---- ascii aralık ayrıştırıcıları: [p, e) içindeki öğeleri dst'ye yazar; öğe başında ')' liste sonudur ----
std::size_t parseLabelRange(const char* p, const char* e, label* dst, std::size_t cap, bool& term) {
    std::size_t cnt = 0;
    const char* s = p;
    for (;;) {
        while (s < e && isWs(*s)) ++s;
        if (s >= e) break;
        if (*s == ')') {
            term = true;
            break;
        }
        bool neg = false;
        if (*s == '-' || *s == '+') {
            neg = (*s == '-');
            ++s;
        }
        const char* d = s;
        std::uint64_t v = 0;
        while (s < e && static_cast<unsigned>(*s - '0') < 10u) {
            v = v * 10 + std::uint64_t(*s - '0');
            ++s;
            if (s - d > 18) throw ParseFail{s, "tamsayı çok büyük"};
        }
        if (s == d) throw ParseFail{s, "tamsayı bekleniyordu"};
        if (s < e && !isWs(*s) && *s != ')') throw ParseFail{s, "tamsayıdan sonra geçersiz karakter"};
        if (cnt >= cap) throw ParseFail{s, "liste başlıktaki sayıdan fazla öğe içeriyor"};
        dst[cnt++] = neg ? -label(v) : label(v);
    }
    return cnt;
}

std::size_t parseVecRange(const char* p, const char* e, Vec3* dst, std::size_t cap, bool& term) {
    std::size_t cnt = 0;
    const char* s = p;
    for (;;) {
        while (s < e && isWs(*s)) ++s;
        if (s >= e) break;
        if (*s == ')') {
            term = true;
            break;
        }
        if (*s != '(') throw ParseFail{s, "'(' bekleniyordu"};
        ++s;
        double v[3];
        for (int k = 0; k < 3; ++k) {
            while (s < e && isWs(*s)) ++s;
            char* endp = nullptr;
            v[k] = std::strtod(s, &endp);
            if (endp == s || endp > e) throw ParseFail{s, "sayı bekleniyordu"};
            s = endp;
        }
        while (s < e && isWs(*s)) ++s;
        if (s >= e || *s != ')') throw ParseFail{s, "')' bekleniyordu"};
        ++s;
        if (cnt >= cap) throw ParseFail{s, "liste başlıktaki sayıdan fazla öğe içeriyor"};
        dst[cnt++] = Vec3(v[0], v[1], v[2]);
    }
    return cnt;
}

// faceList öğeleri: k(a b c ...)  — offs[i] = ardışık yüzün SONRAKİ ofseti (conn'daki mutlak sayı, base ile başlar)
std::size_t parseFaceRange(const char* p, const char* e, label* offs, std::size_t cap, std::vector<label>& conn, label base,
                           bool& term) {
    std::size_t cnt = 0;
    const char* s = p;
    for (;;) {
        while (s < e && isWs(*s)) ++s;
        if (s >= e) break;
        if (*s == ')') {
            term = true;
            break;
        }
        std::uint64_t k = 0;
        const char* d = s;
        while (s < e && static_cast<unsigned>(*s - '0') < 10u) {
            k = k * 10 + std::uint64_t(*s - '0');
            ++s;
            if (s - d > 7) throw ParseFail{s, "yüz boyutu çok büyük"};
        }
        if (s == d) throw ParseFail{s, "yüz boyutu bekleniyordu"};
        while (s < e && isWs(*s)) ++s;
        if (s >= e || *s != '(') throw ParseFail{s, "'(' bekleniyordu"};
        ++s;
        for (std::uint64_t j = 0; j < k; ++j) {
            while (s < e && isWs(*s)) ++s;
            const char* q = s;
            std::uint64_t v = 0;
            while (s < e && static_cast<unsigned>(*s - '0') < 10u) {
                v = v * 10 + std::uint64_t(*s - '0');
                ++s;
                if (s - q > 18) throw ParseFail{s, "tamsayı çok büyük"};
            }
            if (s == q) throw ParseFail{s, "nokta indisi bekleniyordu"};
            conn.push_back(label(v));
        }
        while (s < e && isWs(*s)) ++s;
        if (s >= e || *s != ')') throw ParseFail{s, "')' bekleniyordu"};
        ++s;
        if (cnt >= cap) throw ParseFail{s, "liste başlıktaki sayıdan fazla öğe içeriyor"};
        offs[cnt++] = base + label(conn.size());
    }
    return cnt;
}

std::size_t countLabelTokens(const char* p, const char* e) {
    std::size_t c = 0;
    bool in = false;
    for (; p < e; ++p) {
        if (*p == ')') break;
        const bool ws = isWs(*p);
        if (!ws && !in) ++c;
        in = !ws;
    }
    return c;
}

std::size_t countChar(const char* p, const char* e, char ch) {
    std::size_t c = 0;
    while (p < e) {
        const void* q = std::memchr(p, ch, std::size_t(e - p));
        if (!q) break;
        ++c;
        p = static_cast<const char*>(q) + 1;
    }
    return c;
}

enum class Kind { Label, Vec3, Face };

struct Cut {
    std::size_t len;
    bool term;
};

// pencerede tam öğelerle biten en uzun önek; rem = kalan öğe sayısı (listenin kapanış ')' ötesine geçmez)
Cut findCut(Kind k, const char* p, std::size_t w, std::size_t rem, bool eof) {
    if (k == Kind::Label) {
        const void* q = std::memchr(p, ')', w);
        if (q) return {std::size_t(static_cast<const char*>(q) - p) + 1, true};
        if (eof) return {w, false};
        std::size_t i = w;
        while (i > 0 && !isWs(p[i - 1])) --i;
        return {i, false};
    }
    const std::size_t need = rem + 1;
    std::size_t cnt = 0, pos = 0, last = 0;
    while (pos < w) {
        const void* q = std::memchr(p + pos, ')', w - pos);
        if (!q) break;
        ++cnt;
        last = std::size_t(static_cast<const char*>(q) - p) + 1;
        pos = last;
        if (cnt == need) return {last, true};
    }
    return {last, false};
}

int resolveThreads(int t) {
    if (t == 0) {
        const unsigned h = std::thread::hardware_concurrency();
        t = h ? int(h) : 1;
    }
    return std::max(1, std::min(t, 64));
}

// ---------------------------------------------------------------------------------------------------------------------
// FoamFile: başlık + liste okuyucuları
// ---------------------------------------------------------------------------------------------------------------------
struct FoamFile {
    FileIn in;
    PolyMeshReadOptions opt;
    std::string format = "ascii", cls;
    int labelBytes = 4, scalarBytes = 8;

    FoamFile(const std::string& p, const PolyMeshReadOptions& o) : in(p, std::size_t(1) << 20), opt(o) {
        if (in.fill(2) && (unsigned char)in.cur()[0] == 0x1f && (unsigned char)in.cur()[1] == 0x8b)
            throw Error(p + ": gzip ile sıkıştırılmış polyMesh dosyası desteklenmiyor (önce gunzip ile açın ya da "
                            "writeCompression off ile yazın)");
        parseHeader();
        if (binary() && !hostLittleEndian()) fail("ikili polyMesh little-endian (LSB) bekler; bu makine big-endian");
        if (!binary() && opt.blockBytes > (std::size_t(1) << 20)) in.fill(opt.blockBytes);
    }
    [[noreturn]] void fail(const std::string& w) const {
        throw Error(in.path() + ": " + w + " (bayt " + std::to_string(in.offset()) + ")");
    }
    bool binary() const { return format == "binary"; }

    void skipWs() {
        for (;;) {
            const int c = in.peekc();
            if (c < 0) return;
            if (isWs(char(c))) {
                in.advance(1);
                continue;
            }
            if (c == '/') {
                in.fill(2);
                if (in.avail() < 2) return;
                const char n = in.cur()[1];
                if (n == '/') {
                    while (true) {
                        const int d = in.getc();
                        if (d < 0 || d == '\n') break;
                    }
                    continue;
                }
                if (n == '*') {
                    in.advance(2);
                    int prev = 0;
                    while (true) {
                        const int d = in.getc();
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
    void parseHeader() {
        skipWs();
        std::string w;
        for (;;) {
            const int c = in.peekc();
            if (c < 0 || !std::isalpha(c)) break;
            w += char(c);
            in.advance(1);
        }
        if (w != "FoamFile") fail("FoamFile başlığı yok");
        skipWs();
        if (in.getc() != '{') fail("FoamFile başlığı bozuk");
        std::string head;
        for (;;) {
            const int c = in.getc();
            if (c < 0) fail("FoamFile başlığı bozuk");
            if (c == '}') break;
            head += char(c);
            if (head.size() > 65536) fail("FoamFile başlığı bozuk (çok uzun)");
        }
        auto get = [&](const std::string& key) -> std::string {
            std::size_t k = 0;
            while ((k = head.find(key, k)) != std::string::npos) {
                const bool startOk = k == 0 || std::isspace((unsigned char)head[k - 1]);
                const std::size_t after = k + key.size();
                if (startOk && after < head.size() && std::isspace((unsigned char)head[after])) {
                    // tırnaklı değer (arch "LSB;label=64;scalar=64") içindeki ';' değeri bitirmez
                    std::size_t vs = head.find_first_not_of(" \t\r\n", after);
                    if (vs == std::string::npos) return "";
                    std::size_t sc;
                    if (head[vs] == '"') {
                        const std::size_t q2 = head.find('"', vs + 1);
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
                k = after;
            }
            return "";
        };
        format = get("format");
        cls = get("class");
        const std::string arch = get("arch");
        if (!arch.empty()) {
            if (arch.find("MSB") != std::string::npos) fail("MSB (big-endian) ikili biçim desteklenmiyor");
            const std::size_t lp = arch.find("label=");
            if (lp != std::string::npos) {
                const std::string v = arch.substr(lp + 6, 2);
                if (v == "64") labelBytes = 8;
                else if (v == "32") labelBytes = 4;
                else fail("arch içinde label genişliği tanınmıyor: " + arch);
            }
            const std::size_t sp = arch.find("scalar=");
            if (sp != std::string::npos) {
                const std::string v = arch.substr(sp + 7, 2);
                if (v == "64") scalarBytes = 8;
                else if (v == "32") scalarBytes = 4;
                else fail("arch içinde scalar genişliği tanınmıyor: " + arch);
            }
        }
        if (format.empty()) format = "ascii";
        if (format != "ascii" && format != "binary") fail("format ascii ya da binary olmalı (bulunan: '" + format + "')");
    }

    long long readInt() {
        skipWs();
        bool neg = false;
        int c = in.peekc();
        if (c == '-' || c == '+') {
            neg = (c == '-');
            in.advance(1);
        }
        std::uint64_t v = 0;
        int nd = 0;
        for (;;) {
            c = in.peekc();
            if (c < '0' || c > '9') break;
            v = v * 10 + std::uint64_t(c - '0');
            in.advance(1);
            if (++nd > 18) fail("tamsayı çok büyük");
        }
        if (nd == 0) fail("tamsayı bekleniyordu");
        return neg ? -(long long)v : (long long)v;
    }
    void expect(char c) {
        skipWs();
        if (in.peekc() != c) fail(std::string("'") + c + "' bekleniyordu");
        in.advance(1);
    }
    bool peekIs(char c) {
        skipWs();
        return in.peekc() == c;
    }
    [[noreturn]] void failAt(const ParseFail& pf, const char* base) const {
        throw Error(in.path() + ": " + pf.msg + " (bayt " + std::to_string(in.offset() + std::uint64_t(pf.at - base)) + ")");
    }

    // liste başlığı: sayı (negatif olamaz)
    long long listCount() {
        const long long n = readInt();
        if (n < 0) fail("negatif liste uzunluğu");
        return n;
    }
    // n öğe, öğe başına en az minBytes bayt dosyada kalmalı (bozuk başlık → dev ayırma yok)
    void checkFits(long long n, std::size_t minBytesPerItem) {
        if (n > 0 && in.remaining() != ~std::uint64_t(0) &&
            std::uint64_t(n) > in.remaining() / std::max<std::size_t>(minBytesPerItem, 1))
            fail("liste uzunluğu (" + std::to_string(n) + ") dosya boyutuna sığmıyor");
    }

    // ascii pencere döngüsü: parse(p, len, done, rem, term) -> bu penceredeki öğe sayısı
    template <class F>
    void windows(Kind k, std::size_t n, F&& parse) {
        std::size_t done = 0;
        std::size_t want = std::max<std::size_t>(opt.blockBytes, 4096);
        bool term = false;
        while (!term) {
            in.fill(want);
            const std::size_t w = in.avail();
            const bool eof = w < want;
            if (w == 0) fail("dosya beklenmedik biçimde bitti (liste kapanmadı)");
            const Cut c = findCut(k, in.cur(), w, n - done, eof);
            if (c.len == 0) {
                if (eof) fail("dosya beklenmedik biçimde bitti (liste kapanmadı)");
                want *= 2;   // tek öğe pencereden uzun
                continue;
            }
            bool t = false;
            const std::size_t cnt = parse(in.cur(), c.len, done, n - done, t);
            done += cnt;
            in.advance(c.len);
            term = t;
            if (term && done != n) fail("liste " + std::to_string(done) + " öğe içeriyor, başlık " + std::to_string(n) + " diyor");
        }
    }

    // ascii label/Vec3 listesi (çok iş parçacıklı olabilir); dst n öğelik ayrılmış dizi
    template <class T>
    void asciiItems(Kind k, T* dst, std::size_t n) {
        const int nt = resolveThreads(opt.threads);
        windows(k, n, [&](const char* p, std::size_t len, std::size_t done, std::size_t rem, bool& term) -> std::size_t {
            try {
                auto one = [&](const char* a, const char* b, T* d, std::size_t cap, bool& tm) -> std::size_t {
                    if constexpr (std::is_same<T, label>::value) return parseLabelRange(a, b, d, cap, tm);
                    else return parseVecRange(a, b, d, cap, tm);
                };
                if (nt <= 1 || len < (std::size_t(1) << 20)) return one(p, p + len, dst + done, rem, term);
                // parçalar: etiketlerde boşlukta, paranteli öğelerde ')' sonrasında bölünür
                std::vector<std::size_t> bnd(std::size_t(nt) + 1, 0);
                bnd[std::size_t(nt)] = len;
                for (int i = 1; i < nt; ++i) {
                    std::size_t pos = std::max(len / std::size_t(nt) * std::size_t(i), bnd[std::size_t(i) - 1]);
                    if (k == Kind::Label) {
                        while (pos < len && !isWs(p[pos])) ++pos;
                    } else {
                        const void* q = pos < len ? std::memchr(p + pos, ')', len - pos) : nullptr;
                        pos = q ? std::size_t(static_cast<const char*>(q) - p) + 1 : len;
                    }
                    bnd[std::size_t(i)] = pos;
                }
                std::vector<std::size_t> cntv(std::size_t(nt), 0);
                std::vector<std::size_t> pre(std::size_t(nt) + 1, 0);
                for (int i = 0; i < nt; ++i) {
                    const char* a = p + bnd[std::size_t(i)];
                    const char* b = p + bnd[std::size_t(i) + 1];
                    cntv[std::size_t(i)] = (k == Kind::Label) ? countLabelTokens(a, b) : countChar(a, b, '(');
                    pre[std::size_t(i) + 1] = pre[std::size_t(i)] + cntv[std::size_t(i)];
                }
                if (pre[std::size_t(nt)] > rem) throw ParseFail{p, "liste başlıktaki sayıdan fazla öğe içeriyor"};
                std::vector<ParseFail> errs(std::size_t(nt), ParseFail{nullptr, nullptr});
                std::vector<char> terms(std::size_t(nt), 0);
                std::vector<std::size_t> got(std::size_t(nt), 0);
                auto work = [&](int i) {
                    try {
                        bool tm = false;
                        got[std::size_t(i)] = one(p + bnd[std::size_t(i)], p + bnd[std::size_t(i) + 1],
                                                  dst + done + pre[std::size_t(i)], cntv[std::size_t(i)], tm);
                        terms[std::size_t(i)] = tm ? 1 : 0;
                    } catch (const ParseFail& pf) {
                        errs[std::size_t(i)] = pf;
                    }
                };
                std::vector<std::thread> th;
                for (int i = 1; i < nt; ++i) th.emplace_back(work, i);
                work(0);
                for (auto& t : th) t.join();
                for (int i = 0; i < nt; ++i)
                    if (errs[std::size_t(i)].at) throw errs[std::size_t(i)];
                for (int i = 0; i < nt; ++i) {
                    if (got[std::size_t(i)] != cntv[std::size_t(i)]) throw ParseFail{p, "öğe sayımı tutarsız (bozuk liste)"};
                    if (terms[std::size_t(i)]) term = true;
                }
                return pre[std::size_t(nt)];
            } catch (const ParseFail& pf) {
                failAt(pf, p);
            }
        });
    }

    void rawLabels(label* dst, std::size_t n) {
        if (labelBytes == 8) {
            if (!in.read(dst, n * 8)) fail("ikili liste kısa");
            return;
        }
        std::vector<std::int32_t> tmp(std::min<std::size_t>(n, std::size_t(1) << 18));
        for (std::size_t i = 0; i < n;) {
            const std::size_t m = std::min(tmp.size(), n - i);
            if (!in.read(tmp.data(), m * 4)) fail("ikili liste kısa");
            for (std::size_t j = 0; j < m; ++j) dst[i + j] = tmp[j];
            i += m;
        }
    }
    void rawVecs(Vec3* dst, std::size_t n) {
        if (scalarBytes == 8) {
            if (!in.read(dst, n * 24)) fail("ikili liste kısa");
            return;
        }
        std::vector<float> tmp(3 * std::min<std::size_t>(n, std::size_t(1) << 17));
        for (std::size_t i = 0; i < n;) {
            const std::size_t m = std::min(tmp.size() / 3, n - i);
            if (!in.read(tmp.data(), m * 12)) fail("ikili liste kısa");
            for (std::size_t j = 0; j < m; ++j) dst[i + j] = Vec3(tmp[3 * j], tmp[3 * j + 1], tmp[3 * j + 2]);
            i += m;
        }
    }

    std::vector<label> labelList() {
        const long long n = listCount();
        std::vector<label> out;
        if (n == 0) {
            if (peekIs('(')) {
                expect('(');
                expect(')');
            }
            return out;
        }
        if (peekIs('{')) {  // tek düze değer
            expect('{');
            const label v = label(readInt());
            expect('}');
            out.assign(std::size_t(n), v);
            return out;
        }
        checkFits(n, binary() ? std::size_t(labelBytes) : 2);
        out.resize(std::size_t(n));
        expect('(');
        if (binary()) {
            rawLabels(out.data(), out.size());
            expect(')');
        } else {
            asciiItems<label>(Kind::Label, out.data(), out.size());
        }
        return out;
    }
    std::vector<Vec3> vectorList() {
        const long long n = listCount();
        std::vector<Vec3> out;
        if (n == 0) {
            if (peekIs('(')) {
                expect('(');
                expect(')');
            }
            return out;
        }
        checkFits(n, binary() ? std::size_t(3 * scalarBytes) : 6);
        out.resize(std::size_t(n));
        expect('(');
        if (binary()) {
            rawVecs(out.data(), out.size());
            expect(')');
        } else {
            asciiItems<Vec3>(Kind::Vec3, out.data(), out.size());
        }
        return out;
    }
    void faces(std::vector<label>& offsets, std::vector<label>& conn) {
        if (cls == "faceCompactList") {
            offsets = labelList();
            conn = labelList();
            if (offsets.empty()) offsets.push_back(0);
            if (offsets.front() != 0 || offsets.back() != label(conn.size()))
                fail("faceCompactList ofsetleri değer listesiyle tutarsız");
            return;
        }
        // faceList: n ( k(a b c) ... )
        if (binary()) fail("ikili faceList desteklenmiyor (OpenFOAM ve polyMesher ikilide faceCompactList yazar)");
        const long long n = listCount();
        offsets.assign(1, 0);
        conn.clear();
        if (n == 0) {
            if (peekIs('(')) {
                expect('(');
                expect(')');
            }
            return;
        }
        checkFits(n, 4);
        offsets.resize(std::size_t(n) + 1, 0);
        expect('(');
        std::vector<std::vector<label>> chunks;
        std::size_t total = 0;
        windows(Kind::Face, std::size_t(n), [&](const char* p, std::size_t len, std::size_t done, std::size_t rem, bool& term) -> std::size_t {
            try {
                std::vector<label> chunk;
                chunk.reserve(len / 3);
                const std::size_t cnt = parseFaceRange(p, p + len, offsets.data() + 1 + done, rem, chunk, label(total), term);
                total += chunk.size();
                chunks.push_back(std::move(chunk));
                return cnt;
            } catch (const ParseFail& pf) {
                failAt(pf, p);
            }
        });
        conn.reserve(total);   // yalnız ayrılır (sayfalar yazıldıkça kullanılır); parçalar kopyalandıkça serbest bırakılır
        for (auto& c : chunks) {
            conn.insert(conn.end(), c.begin(), c.end());
            std::vector<label>().swap(c);
        }
    }
};

std::string resolveDir(const std::string& path) {
    auto exists = [](const std::string& p) {
        std::ifstream f(p);
        if (f) return true;
        std::ifstream g(p + ".gz");
        return bool(g);
    };
    for (const std::string& cand : {path, path + "/polyMesh", path + "/constant/polyMesh"})
        if (exists(cand + "/faces")) return cand;
    throw Error(path + ": polyMesh bulunamadı (constant/polyMesh/faces yok)");
}

std::vector<Patch> readBoundary(const std::string& file) {
    std::ifstream f(file, std::ios::binary);
    if (!f) {
        std::ifstream gz(file + ".gz", std::ios::binary);
        if (gz) throw Error(file + ".gz: gzip ile sıkıştırılmış polyMesh desteklenmiyor (önce gunzip ile açın)");
        throw Error("dosya açılamadı: " + file);
    }
    std::stringstream ss;
    ss << f.rdbuf();
    std::string d = ss.str();
    if (d.size() >= 2 && (unsigned char)d[0] == 0x1f && (unsigned char)d[1] == 0x8b)
        throw Error(file + ": gzip ile sıkıştırılmış dosya desteklenmiyor (önce gunzip ile açın)");
    size_t h = d.find("FoamFile");
    size_t p = h == std::string::npos ? 0 : d.find('}', h) + 1;
    // yorumları temizle
    std::string s;
    s.reserve(d.size());
    for (size_t i = p; i < d.size(); ++i) {
        if (d[i] == '/' && i + 1 < d.size() && d[i + 1] == '/') { while (i < d.size() && d[i] != '\n') ++i; continue; }
        if (d[i] == '/' && i + 1 < d.size() && d[i + 1] == '*') { size_t e = d.find("*/", i + 2); i = e == std::string::npos ? d.size() : e + 1; continue; }
        s += d[i];
    }
    size_t lp = s.find('(');
    if (lp == std::string::npos) throw Error(file + ": yama listesi yok");
    std::vector<Patch> out;
    size_t i = lp + 1;
    auto ws = [&]() { while (i < s.size() && std::isspace((unsigned char)s[i])) ++i; };
    while (true) {
        ws();
        if (i >= s.size() || s[i] == ')') break;
        size_t b = i;
        while (i < s.size() && !std::isspace((unsigned char)s[i]) && s[i] != '{') ++i;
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
        std::string body = s.substr(i + 1, e - i - 1);
        std::istringstream bs(body);
        std::string stmt;
        while (std::getline(bs, stmt, ';')) {
            std::istringstream ls(stmt);
            std::string key, val;
            ls >> key >> val;
            if (key == "type") pt.type = val;
            else if (key == "nFaces") pt.size = std::stoll(val);
            else if (key == "startFace") pt.start = std::stoll(val);
        }
        out.push_back(pt);
        i = e + 1;
    }
    return out;
}

// ---------------------------------------------------------------------------------------------------------------------
// Yazma: akışlı, atomik
// ---------------------------------------------------------------------------------------------------------------------
class OutFile {
public:
    explicit OutFile(const std::string& path) : final_(path), tmp_(path + ".tmp") {
        f_ = std::fopen(tmp_.c_str(), "wb");
        if (!f_) throw Error("yazılamadı: " + path + " (dizin var mı?)");
        std::setvbuf(f_, nullptr, _IOFBF, std::size_t(1) << 20);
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

    void write(const void* p, std::size_t n) {
        const char* c = static_cast<const char*>(p);
        while (n > 0) {
            const std::size_t k = std::min<std::size_t>(n, std::size_t(1) << 28);
            if (std::fwrite(c, 1, k, f_) != k) throw Error("yazma hatası: " + final_ + " (disk dolu mu?)");
            c += k;
            n -= k;
        }
    }
    void str(const std::string& s) { write(s.data(), s.size()); }
    void close() {
        if (!f_) return;
        std::FILE* f = f_;
        f_ = nullptr;
        if (std::fflush(f) != 0 || std::fclose(f) != 0) throw Error("yazma hatası: " + final_ + " (disk dolu mu?)");
    }
    void publish() {
        close();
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

struct Headers {
    bool binary;
    int labelBits;
    std::string location;
    bool noteAfterObject;
    std::string make(const char* cls, const std::string& obj, const std::string& note) const {
        std::string h = "FoamFile\n{\n    version     2.0;\n    format      ";
        if (binary) h += std::string("binary;\n    arch        \"LSB;label=") + std::to_string(labelBits) + ";scalar=64\";";
        else h += "ascii;";
        h += std::string("\n    class       ") + cls + ";\n";
        if (!note.empty() && !noteAfterObject) h += "    note        \"" + note + "\";\n";
        h += "    location    \"" + location + "\";\n    object      " + obj + ";\n";
        if (!note.empty() && noteAfterObject) h += "    note        \"" + note + "\";\n";
        h += "}\n\n";
        return h;
    }
};

// ascii satır tamponu
class AsciiBuf {
public:
    AsciiBuf(OutFile& f, int prec) : f_(f) {
        s_.reserve(kMax + 256);
        std::snprintf(fmt_, sizeof fmt_, "%%.%dg", prec);
    }
    void raw(const char* c, std::size_t n) { s_.append(c, n); }
    void ch(char c) { s_.push_back(c); }
    void str(const std::string& t) { s_ += t; }
    void integer(long long v) {
        char b[32];
        const int n = std::snprintf(b, sizeof b, "%lld", v);
        s_.append(b, std::size_t(n));
    }
    void real(double v) {
        char b[64];
        const int n = std::snprintf(b, sizeof b, fmt_, v);
        s_.append(b, std::size_t(n));
    }
    void maybeFlush() {
        if (s_.size() >= kMax) flush();
    }
    void flush() {
        f_.write(s_.data(), s_.size());
        s_.clear();
    }

private:
    static constexpr std::size_t kMax = std::size_t(1) << 20;
    OutFile& f_;
    std::string s_;
    char fmt_[16];
};

int resolveLabelBits(int req, const std::vector<std::uint64_t>& maxima, const char* what) {
    constexpr std::uint64_t lim = 0x7fffffffULL;
    bool fits = true;
    for (std::uint64_t v : maxima) fits = fits && v <= lim;
    if (req == 0) return fits ? 32 : 64;
    if (req == 64) return 64;
    if (req == 32) {
        if (!fits) throw Error(std::string(what) + ": değerler label=32 aralığını (2^31-1) aşıyor; labelBits 64 kullanın");
        return 32;
    }
    throw Error("labelBits 0, 32 ya da 64 olmalı");
}

// ikili label listesi: "<n>\n(" + ham bayt + ")\n"; boş liste "0\n"
void writeBinLabels(OutFile& o, const label* v, std::size_t n, int bits) {
    o.str(std::to_string(n) + "\n");
    if (n == 0) return;
    o.str("(");
    if (bits == 64) {
        o.write(v, n * 8);
    } else {
        std::vector<std::int32_t> tmp(std::min<std::size_t>(n, std::size_t(1) << 18));
        for (std::size_t i = 0; i < n;) {
            const std::size_t m = std::min(tmp.size(), n - i);
            for (std::size_t j = 0; j < m; ++j) {
                const label x = v[i + j];
                if (x > 0x7fffffffLL || x < -0x7fffffffLL - 1) throw Error("label=32 aralığı aşıldı (" + std::to_string(x) + ")");
                tmp[j] = std::int32_t(x);
            }
            o.write(tmp.data(), m * 4);
            i += m;
        }
    }
    o.str(")\n");
}

void writeAsciiLabels(OutFile& o, const label* v, std::size_t n, int prec) {
    AsciiBuf b(o, prec);
    b.integer((long long)n);
    b.str("\n(\n");
    for (std::size_t i = 0; i < n; ++i) {
        b.integer(v[i]);
        b.ch('\n');
        b.maybeFlush();
    }
    b.str(")\n");
    b.flush();
}

void writeAll(const Mesh& m, const std::string& dir, const PolyMeshWriteOptions& opt, bool legacyAscii) {
    if (opt.binary && !hostLittleEndian()) throw Error("ikili polyMesh yazımı little-endian makine ister");
    const std::size_t nF = std::size_t(m.nFaces());
    const std::string meta = "nPoints:" + std::to_string(m.points.size()) + " nCells:" + std::to_string(m.nCells) +
                             " nFaces:" + std::to_string(m.nFaces()) + " nInternalFaces:" + std::to_string(m.nInternalFaces());
    int bits = 64;
    if (opt.binary) {
        bits = resolveLabelBits(opt.labelBits,
                                {std::uint64_t(m.points.size()), std::uint64_t(m.nCells), std::uint64_t(nF),
                                 std::uint64_t(m.faceConn.size()), std::uint64_t(m.faceOffsets.size())},
                                "polyMesh");
    }
    Headers hd{opt.binary, bits, opt.location, legacyAscii};
    const bool compact = opt.binary || opt.asciiCompactFaces;
    // 1) bütün dosyalar .tmp olarak yazılır
    std::vector<std::unique_ptr<OutFile>> files;
    auto open = [&](const char* name) -> OutFile& {
        files.emplace_back(new OutFile(dir + "/" + name));
        return *files.back();
    };
    {
        OutFile& o = open("points");
        o.str(hd.make("vectorField", "points", ""));
        if (opt.binary) {
            o.str(std::to_string(m.points.size()) + "\n");
            if (!m.points.empty()) {
                o.str("(");
                o.write(m.points.data(), m.points.size() * 24);
                o.str(")\n");
            }
        } else {
            AsciiBuf b(o, opt.asciiPrecision);
            b.integer((long long)m.points.size());
            b.str("\n(\n");
            for (const Vec3& p : m.points) {
                b.ch('(');
                b.real(p.x);
                b.ch(' ');
                b.real(p.y);
                b.ch(' ');
                b.real(p.z);
                b.str(")\n");
                b.maybeFlush();
            }
            b.str(")\n");
            b.flush();
        }
    }
    {
        OutFile& o = open("faces");
        o.str(hd.make(compact ? "faceCompactList" : "faceList", "faces", ""));
        if (opt.binary) {
            writeBinLabels(o, m.faceOffsets.data(), m.faceOffsets.size(), bits);
            o.str("\n");
            writeBinLabels(o, m.faceConn.data(), m.faceConn.size(), bits);
        } else if (compact) {
            writeAsciiLabels(o, m.faceOffsets.data(), m.faceOffsets.size(), opt.asciiPrecision);
            o.str("\n");
            writeAsciiLabels(o, m.faceConn.data(), m.faceConn.size(), opt.asciiPrecision);
        } else {
            AsciiBuf b(o, opt.asciiPrecision);
            b.integer((long long)nF);
            b.str("\n(\n");
            for (label f = 0; f < m.nFaces(); ++f) {
                b.integer(m.faceSize(f));
                b.ch('(');
                for (label k = 0; k < m.faceSize(f); ++k) {
                    if (k) b.ch(' ');
                    b.integer(m.facePoints(f)[k]);
                }
                b.str(")\n");
                b.maybeFlush();
            }
            b.str(")\n");
            b.flush();
        }
    }
    auto lst = [&](const char* name, const std::vector<label>& v) {
        OutFile& o = open(name);
        o.str(hd.make("labelList", name, meta));
        if (opt.binary) writeBinLabels(o, v.data(), v.size(), bits);
        else writeAsciiLabels(o, v.data(), v.size(), opt.asciiPrecision);
    };
    lst("owner", m.owner);
    lst("neighbour", m.neighbour);
    {
        OutFile& o = open("boundary");
        o.str(hd.make("polyBoundaryMesh", "boundary", ""));
        std::string t = std::to_string(m.patches.size()) + "\n(\n";
        for (auto& p : m.patches)
            t += "    " + p.name + "\n    {\n        type            " + p.type + ";\n        nFaces          " +
                 std::to_string(p.size) + ";\n        startFace       " + std::to_string(p.start) + ";\n    }\n";
        t += ")\n";
        o.str(t);
    }
    // 2) hepsi sorunsuz bittiyse yeniden adlandır (hata olursa hiçbiri yayımlanmaz, .tmp'ler silinir)
    for (auto& f : files) f->close();
    for (auto& f : files) f->publish();
}

}  // namespace

// ---------------------------------------------------------------------------------------------------------------------
// genel işlevler
// ---------------------------------------------------------------------------------------------------------------------
Mesh readPolyMesh(const std::string& path, const PolyMeshReadOptions& opt) {
    const std::string dir = resolveDir(path);
    Mesh m;
    {
        FoamFile f(dir + "/points", opt);
        m.points = f.vectorList();
    }
    {
        FoamFile f(dir + "/faces", opt);
        f.faces(m.faceOffsets, m.faceConn);
    }
    {
        FoamFile f(dir + "/owner", opt);
        m.owner = f.labelList();
    }
    {
        FoamFile f(dir + "/neighbour", opt);
        m.neighbour = f.labelList();
    }
    m.patches = readBoundary(dir + "/boundary");
    label mx = -1;
    for (label o : m.owner) mx = std::max(mx, o);
    for (label n : m.neighbour) mx = std::max(mx, n);
    m.nCells = mx + 1;
    // sıfır boyutlu yamalar kalır (adlarıyla sınır koşulu verilebilir)
    m.check();
    return m;
}

Mesh readPolyMesh(const std::string& path) { return readPolyMesh(path, PolyMeshReadOptions()); }

void writePolyMesh(const Mesh& m, const std::string& dir) {
    PolyMeshWriteOptions o;
    o.binary = false;
    o.asciiPrecision = 15;   // önceki ascii yazıcıyla bayt bayt aynı
    writeAll(m, dir, o, true);
}

void writePolyMesh(const Mesh& m, const std::string& dir, const PolyMeshWriteOptions& opt) { writeAll(m, dir, opt, false); }

void writeLabelList(const std::string& file, const std::vector<label>& v, const LabelListOptions& opt) {
    if (opt.binary && !hostLittleEndian()) throw Error("ikili yazım little-endian makine ister");
    int bits = 64;
    if (opt.binary) {
        std::uint64_t mx = 0;
        for (label x : v) mx = std::max<std::uint64_t>(mx, x < 0 ? std::uint64_t(-(x + 1)) + 1 : std::uint64_t(x));
        bits = resolveLabelBits(opt.labelBits, {mx}, "labelList");
    }
    std::string obj = opt.object;
    if (obj.empty()) {
        const std::size_t sl = file.find_last_of("/\\");
        obj = sl == std::string::npos ? file : file.substr(sl + 1);
    }
    Headers hd{opt.binary, bits, opt.location, false};
    OutFile o(file);
    o.str(hd.make(opt.cls.c_str(), obj, opt.note));
    if (opt.binary) writeBinLabels(o, v.data(), v.size(), bits);
    else writeAsciiLabels(o, v.data(), v.size(), 15);
    o.publish();
}

std::vector<label> readLabelList(const std::string& file, const PolyMeshReadOptions& opt) {
    FoamFile f(file, opt);
    return f.labelList();
}

}  // namespace oscar
