// OSCAR Private — İP-8c: Comm'un TCP arka ucu. Protokol özeti ve gerekçeler: comm_tcp.hpp başı.
//
// Kablo biçimi (hepsi little-endian):
//  Başlık (20 bayt): tür u8 | dolgu[3] | kaynak i32 | etiket i32 | uzunluk u64, ardından 'uzunluk' bayt yük.
//    tür: 1 DATA (kaynak, etiket, yük)   2 HEARTBEAT   3 BYE (düzgün kapanış)   4 ABORT (etiket = suçlu rank, yük = metin)
//  El sıkışma (bağlantı başına bir kez, bağlanan = istemci, kabul eden = sunucu):
//    S->C : "OSC1" | nonce[16]
//    C->S : "OSC1" | rank u32 | size u32 | dinlemePortu u32 | advLen u16 | adv | mac[32]
//           mac = HMAC-SHA256(belirteç, "C" | nonce | rank | size | dinlemePortu | adv)
//    S->C : durum u8 (1 tamam, 0 yanlış belirteç, 2 başka ret + u16 uzunluk + metin);  durum 1 ise mac_s[32]
//           mac_s = HMAC-SHA256(belirteç, "S" | nonce | mac)  (istemci sunucuyu da doğrular)
//  Master kipinde, kayıt bağlantısında el sıkışmadan sonra rank 0 tabloyu yollar: u32 n | n x (u16 uzunluk, host, u32 port).
#include "parallel/communication/comm_tcp.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <functional>
#include <list>
#include <map>
#include <mutex>
#include <random>
#include <thread>
#include <utility>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>
#endif

namespace oscar {

// =================================================================================================== SHA-256 / HMAC
namespace {
inline std::uint32_t rotr(std::uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }
}  // namespace

std::string sha256(const void* data, std::size_t n) {
    static const std::uint32_t K[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
    std::uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    std::string m(static_cast<const char*>(data), n);
    m.push_back(static_cast<char>(0x80));
    while (m.size() % 64 != 56) m.push_back('\0');
    const std::uint64_t bits = static_cast<std::uint64_t>(n) * 8u;
    for (int i = 7; i >= 0; --i) m.push_back(static_cast<char>((bits >> (8 * i)) & 0xff));
    for (std::size_t off = 0; off < m.size(); off += 64) {
        std::uint32_t w[64];
        for (int i = 0; i < 16; ++i) {
            const unsigned char* p = reinterpret_cast<const unsigned char*>(m.data()) + off + 4 * static_cast<std::size_t>(i);
            w[i] = (std::uint32_t(p[0]) << 24) | (std::uint32_t(p[1]) << 16) | (std::uint32_t(p[2]) << 8) | std::uint32_t(p[3]);
        }
        for (int i = 16; i < 64; ++i) {
            const std::uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
            const std::uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }
        std::uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
        for (int i = 0; i < 64; ++i) {
            const std::uint32_t S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
            const std::uint32_t ch = (e & f) ^ (~e & g);
            const std::uint32_t t1 = hh + S1 + ch + K[i] + w[i];
            const std::uint32_t S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
            const std::uint32_t mj = (a & b) ^ (a & c) ^ (b & c);
            const std::uint32_t t2 = S0 + mj;
            hh = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
        }
        h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
    }
    std::string out(32, '\0');
    for (int i = 0; i < 8; ++i)
        for (int j = 0; j < 4; ++j) out[static_cast<std::size_t>(4 * i + j)] = static_cast<char>((h[i] >> (24 - 8 * j)) & 0xff);
    return out;
}

std::string hmacSha256(const std::string& key, const std::string& msg) {
    std::string k = key;
    if (k.size() > 64) k = sha256(k.data(), k.size());
    k.resize(64, '\0');
    std::string ip(64, '\0'), op(64, '\0');
    for (std::size_t i = 0; i < 64; ++i) {
        ip[i] = static_cast<char>(k[i] ^ 0x36);
        op[i] = static_cast<char>(k[i] ^ 0x5c);
    }
    const std::string inner = sha256((ip + msg).data(), ip.size() + msg.size());
    return sha256((op + inner).data(), op.size() + inner.size());
}

std::string toHex(const std::string& raw) {
    static const char* d = "0123456789abcdef";
    std::string s;
    for (unsigned char c : raw) {
        s.push_back(d[c >> 4]);
        s.push_back(d[c & 15]);
    }
    return s;
}

namespace {
void randomBytes(void* p, std::size_t n) {
#ifndef _WIN32
    if (FILE* f = std::fopen("/dev/urandom", "rb")) {
        const std::size_t k = std::fread(p, 1, n, f);
        std::fclose(f);
        if (k == n) return;
    }
#endif
    std::random_device rd;
    std::mt19937_64 mix(static_cast<std::uint64_t>(std::chrono::high_resolution_clock::now().time_since_epoch().count()) ^
                        (static_cast<std::uint64_t>(rd()) << 32) ^ rd());
    unsigned char* b = static_cast<unsigned char*>(p);
    for (std::size_t i = 0; i < n; ++i) b[i] = static_cast<unsigned char>((mix() ^ rd()) & 0xff);
}

bool constTimeEq(const std::string& a, const std::string& b) {
    if (a.size() != b.size()) return false;
    unsigned char d = 0;
    for (std::size_t i = 0; i < a.size(); ++i) d |= static_cast<unsigned char>(a[i] ^ b[i]);
    return d == 0;
}

double nowSec() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
long long nowNs() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
void sleepMs(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

void putU16(std::string& s, unsigned v) {
    s.push_back(static_cast<char>(v & 0xff));
    s.push_back(static_cast<char>((v >> 8) & 0xff));
}
void putU32(std::string& s, std::uint32_t v) {
    for (int i = 0; i < 4; ++i) s.push_back(static_cast<char>((v >> (8 * i)) & 0xff));
}
std::uint32_t getU32(const char* p) {
    std::uint32_t v = 0;
    for (int i = 3; i >= 0; --i) v = (v << 8) | static_cast<unsigned char>(p[i]);
    return v;
}
unsigned getU16(const char* p) { return static_cast<unsigned char>(p[0]) | (static_cast<unsigned>(static_cast<unsigned char>(p[1])) << 8); }
std::uint64_t getU64(const char* p) {
    std::uint64_t v = 0;
    for (int i = 7; i >= 0; --i) v = (v << 8) | static_cast<unsigned char>(p[i]);
    return v;
}
void putU64(char* p, std::uint64_t v) {
    for (int i = 0; i < 8; ++i) p[i] = static_cast<char>((v >> (8 * i)) & 0xff);
}
void putI32(char* p, int v) {
    const std::uint32_t u = static_cast<std::uint32_t>(v);
    for (int i = 0; i < 4; ++i) p[i] = static_cast<char>((u >> (8 * i)) & 0xff);
}
}  // namespace

std::string tcpRandomToken() {
    unsigned char b[32];
    randomBytes(b, sizeof(b));
    return toHex(std::string(reinterpret_cast<char*>(b), sizeof(b)));
}

// =================================================================================================== soket katmanı
namespace net {

#ifdef _WIN32
using sock_t = SOCKET;
static inline sock_t S(Socket s) { return static_cast<sock_t>(s); }
static inline int lastErrCode() { return WSAGetLastError(); }
static const int kInProgress = WSAEWOULDBLOCK;
#else
using sock_t = int;
static inline sock_t S(Socket s) { return static_cast<sock_t>(s); }
static inline int lastErrCode() { return errno; }
static const int kInProgress = EINPROGRESS;
#endif

void init() {
#ifdef _WIN32
    static std::once_flag once;
    std::call_once(once, [] {
        WSADATA d;
        WSAStartup(MAKEWORD(2, 2), &d);
    });
#else
    static std::once_flag once;
    std::call_once(once, [] { signal(SIGPIPE, SIG_IGN); });   // yazma hatası EPIPE olarak dönsün
#endif
}

std::string hostName() {
    init();
    char buf[256] = {0};
    if (gethostname(buf, sizeof(buf) - 1) != 0) return "localhost";
    return buf;
}

std::string lastError() {
    const int e = lastErrCode();
#ifdef _WIN32
    return "WSA hata " + std::to_string(e);
#else
    return std::string(std::strerror(e)) + " (" + std::to_string(e) + ")";
#endif
}

bool parseHostPort(const std::string& s, std::string& host, int& port) {
    const std::size_t c = s.rfind(':');
    if (c == std::string::npos || c == 0 || c + 1 >= s.size()) return false;
    host = s.substr(0, c);
    char* end = nullptr;
    const long p = std::strtol(s.c_str() + c + 1, &end, 10);
    if (*end != '\0' || p < 0 || p > 65535) return false;
    port = static_cast<int>(p);
    return true;
}

static void setNonBlocking(sock_t s, bool nb) {
#ifdef _WIN32
    u_long m = nb ? 1 : 0;
    ioctlsocket(s, FIONBIO, &m);
#else
    const int fl = fcntl(s, F_GETFL, 0);
    fcntl(s, F_SETFL, nb ? (fl | O_NONBLOCK) : (fl & ~O_NONBLOCK));
#endif
}

// >0 hazır, 0 zaman aşımı, <0 hata
static int waitFd(sock_t s, bool forWrite, int ms) {
#ifdef _WIN32
    WSAPOLLFD p;
    p.fd = s;
    p.events = forWrite ? POLLWRNORM : POLLRDNORM;
    p.revents = 0;
    return WSAPoll(&p, 1, ms);
#else
    struct pollfd p;
    p.fd = s;
    p.events = forWrite ? POLLOUT : POLLIN;
    p.revents = 0;
    for (;;) {
        const int r = poll(&p, 1, ms);
        if (r < 0 && errno == EINTR) continue;
        return r;
    }
#endif
}

void setNoDelay(Socket s) {
    int one = 1;
    setsockopt(S(s), IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&one), sizeof(one));
}

void setRecvTimeoutMs(Socket s, int ms) {
#ifdef _WIN32
    DWORD t = static_cast<DWORD>(ms);
    setsockopt(S(s), SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char*>(&t), sizeof(t));
#else
    struct timeval tv;
    tv.tv_sec = ms / 1000;
    tv.tv_usec = (ms % 1000) * 1000;
    setsockopt(S(s), SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
#endif
}

void shutdownBoth(Socket s) {
    if (s == kInvalid) return;
#ifdef _WIN32
    shutdown(S(s), SD_BOTH);
#else
    shutdown(S(s), SHUT_RDWR);
#endif
}

void closeSocket(Socket s) {
    if (s == kInvalid) return;
#ifdef _WIN32
    closesocket(S(s));
#else
    close(S(s));
#endif
}

Socket listenOn(const std::string& host, int port, int& boundPort) {
    init();
    struct addrinfo hints;
    std::memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_flags = AI_PASSIVE;
    struct addrinfo* res = nullptr;
    const std::string ps = std::to_string(port);
    if (getaddrinfo(host.c_str(), ps.c_str(), &hints, &res) != 0 || !res)
        throw TcpSetupError("tcp: adres çözülemedi: " + host);
    sock_t s = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
    if (s == static_cast<sock_t>(-1)) {
        freeaddrinfo(res);
        throw TcpSetupError("tcp: soket oluşturulamadı: " + lastError());
    }
#ifdef _WIN32
    int one = 1;
    setsockopt(s, SOL_SOCKET, SO_EXCLUSIVEADDRUSE, reinterpret_cast<const char*>(&one), sizeof(one));
#else
    int one = 1;
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
#endif
    if (bind(s, res->ai_addr, static_cast<int>(res->ai_addrlen)) != 0) {
        const int e = lastErrCode();
        const std::string msg = lastError();
        freeaddrinfo(res);
        closeSocket(s);
#ifdef _WIN32
        const bool busy = (e == WSAEADDRINUSE || e == WSAEACCES);
#else
        const bool busy = (e == EADDRINUSE || e == EACCES);
#endif
        if (busy) throw TcpPortBusyError("tcp: port " + std::to_string(port) + " kullanımda ya da izin yok (" + host + ":" + ps + "): " + msg);
        throw TcpSetupError("tcp: bind başarısız (" + host + ":" + ps + "): " + msg);
    }
    freeaddrinfo(res);
    if (listen(s, 128) != 0) {
        const std::string msg = lastError();
        closeSocket(s);
        throw TcpSetupError("tcp: listen başarısız: " + msg);
    }
    struct sockaddr_in sa;
#ifdef _WIN32
    int sl = sizeof(sa);
#else
    socklen_t sl = sizeof(sa);
#endif
    boundPort = port;
    if (getsockname(s, reinterpret_cast<struct sockaddr*>(&sa), &sl) == 0) boundPort = ntohs(sa.sin_port);
    return static_cast<Socket>(s);
}

Socket connectTo(const std::string& host, int port, double timeoutSec, std::string* err) {
    init();
    struct addrinfo hints;
    std::memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    struct addrinfo* res = nullptr;
    const std::string ps = std::to_string(port);
    if (getaddrinfo(host.c_str(), ps.c_str(), &hints, &res) != 0 || !res) {
        if (err) *err = "adres çözülemedi: " + host;
        return kInvalid;
    }
    Socket out = kInvalid;
    std::string lastErr = "bağlanılamadı";
    for (struct addrinfo* ai = res; ai && out == kInvalid; ai = ai->ai_next) {
        sock_t s = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
        if (s == static_cast<sock_t>(-1)) continue;
        setNonBlocking(s, true);
        int rc = connect(s, ai->ai_addr, static_cast<int>(ai->ai_addrlen));
        bool ok = (rc == 0);
        if (!ok && lastErrCode() == kInProgress) {
            const int ms = static_cast<int>(std::max(1.0, timeoutSec * 1000.0));
            if (waitFd(s, true, ms) > 0) {
                int soerr = 0;
#ifdef _WIN32
                int l = sizeof(soerr);
#else
                socklen_t l = sizeof(soerr);
#endif
                getsockopt(s, SOL_SOCKET, SO_ERROR, reinterpret_cast<char*>(&soerr), &l);
                if (soerr == 0) ok = true;
                else {
#ifdef _WIN32
                    lastErr = "bağlantı hatası " + std::to_string(soerr);
#else
                    lastErr = std::string(std::strerror(soerr));
#endif
                }
            } else lastErr = "bağlantı zaman aşımı";
        } else if (!ok) lastErr = lastError();
        if (ok) {
            setNonBlocking(s, false);
            out = static_cast<Socket>(s);
            setNoDelay(out);
        } else closeSocket(static_cast<Socket>(s));
    }
    freeaddrinfo(res);
    if (out == kInvalid && err) *err = lastErr;
    return out;
}

Socket acceptOne(Socket listener, double timeoutSec, std::string* peerAddr) {
    const int ms = static_cast<int>(std::max(0.0, timeoutSec * 1000.0));
    if (waitFd(S(listener), false, ms) <= 0) return kInvalid;
    struct sockaddr_in sa;
#ifdef _WIN32
    int sl = sizeof(sa);
#else
    socklen_t sl = sizeof(sa);
#endif
    sock_t c = accept(S(listener), reinterpret_cast<struct sockaddr*>(&sa), &sl);
    if (c == static_cast<sock_t>(-1)) return kInvalid;
    if (peerAddr) {
        char buf[64] = {0};
        inet_ntop(AF_INET, &sa.sin_addr, buf, sizeof(buf));
        *peerAddr = buf;
    }
    setNoDelay(static_cast<Socket>(c));
    return static_cast<Socket>(c);
}

bool sendAll(Socket s, const void* data, std::size_t n) {
    const char* p = static_cast<const char*>(data);
#ifdef MSG_NOSIGNAL
    const int flags = MSG_NOSIGNAL;
#else
    const int flags = 0;
#endif
    while (n > 0) {
        const std::size_t chunk = std::min<std::size_t>(n, 1u << 26);
        const auto r = send(S(s), p, static_cast<
#ifdef _WIN32
                                         int
#else
                                         std::size_t
#endif
                                         >(chunk), flags);
        if (r < 0) {
#ifndef _WIN32
            if (errno == EINTR) continue;
#endif
            return false;
        }
        if (r == 0) return false;
        p += r;
        n -= static_cast<std::size_t>(r);
    }
    return true;
}

}  // namespace net

namespace {

// recv döngüsü; ilerleme (her başarılı recv'de) 'progress' atomiğine saat yazar
bool recvAllProgress(net::Socket s, void* data, std::size_t n, std::atomic<long long>* progress) {
    char* p = static_cast<char*>(data);
    while (n > 0) {
        const std::size_t chunk = std::min<std::size_t>(n, 1u << 26);
#ifdef _WIN32
        const int r = recv(static_cast<SOCKET>(s), p, static_cast<int>(chunk), 0);
#else
        const ssize_t r = recv(static_cast<int>(s), p, chunk, 0);
        if (r < 0 && errno == EINTR) continue;
#endif
        if (r <= 0) return false;
        p += r;
        n -= static_cast<std::size_t>(r);
        if (progress) progress->store(nowNs());
    }
    return true;
}

}  // namespace

namespace net {
bool recvAll(Socket s, void* data, std::size_t n) { return recvAllProgress(s, data, n, nullptr); }

double steadyNowSec() { return nowSec(); }

// poll + recv; her bekleme MUTLAK son tarihe göre: 1 bayt/sn damlatan (slowloris) bağlantı toplam süreyi uzatamaz
bool recvAllDeadline(Socket s, void* data, std::size_t n, double deadlineSec) {
    char* p = static_cast<char*>(data);
    while (n > 0) {
        const double left = deadlineSec - nowSec();
        if (left <= 0) return false;
        const int ms = static_cast<int>(std::min(left * 1000.0 + 1.0, 1000.0));
        const int w = waitFd(S(s), false, ms);
        if (w < 0) return false;
        if (w == 0) continue;
        const std::size_t chunk = std::min<std::size_t>(n, 1u << 20);
#ifdef _WIN32
        const int r = recv(S(s), p, static_cast<int>(chunk), 0);
#else
        const ssize_t r = recv(S(s), p, chunk, 0);
        if (r < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK)) continue;
#endif
        if (r <= 0) return false;
        p += r;
        n -= static_cast<std::size_t>(r);
    }
    return true;
}
}  // namespace net

// =================================================================================================== el sıkışma
namespace {

const char kMagic[4] = {'O', 'S', 'C', '1'};

enum class Hs { Ok, AuthRejected, Rejected, IoError };

struct AuthInfo {
    int rank = -1, size = 0, listenPort = 0;
    std::string adv;
};

// Sunucu tarafı. rankCheck: istenen rank kabul edilebilir mi (boş döndürürse tamam, değilse ret nedeni).
// deadline: nowSec() tabanlı MUTLAK son tarih (yavaş-damla saldırısına karşı toplam süre sınırı).
Hs serverHandshake(net::Socket s, const std::string& token, int expectSize, const std::function<std::string(int)>& rankCheck,
                   AuthInfo& out, std::string& err, double deadline) {
    auto rd = [&](void* d, std::size_t n) { return net::recvAllDeadline(s, d, n, deadline); };
    char nonce[16];
    randomBytes(nonce, sizeof(nonce));
    std::string ch(kMagic, 4);
    ch.append(nonce, sizeof(nonce));
    if (!net::sendAll(s, ch.data(), ch.size())) { err = "meydan okuma gönderilemedi"; return Hs::IoError; }
    char head[18];
    if (!rd(head, sizeof(head))) { err = "kimlik yanıtı gelmedi (zaman aşımı/EOF)"; return Hs::IoError; }
    if (std::memcmp(head, kMagic, 4) != 0) { err = "OSCAR protokolü değil"; return Hs::IoError; }
    AuthInfo a;
    a.rank = static_cast<int>(getU32(head + 4));
    a.size = static_cast<int>(getU32(head + 8));
    a.listenPort = static_cast<int>(getU32(head + 12));
    const unsigned advLen = getU16(head + 16);
    if (advLen > 255) { err = "geçersiz başlık"; return Hs::IoError; }
    std::string adv(advLen, '\0');
    if (advLen && !rd(&adv[0], advLen)) { err = "kimlik kesildi"; return Hs::IoError; }
    char mac[32];
    if (!rd(mac, sizeof(mac))) { err = "kimlik kesildi"; return Hs::IoError; }
    a.adv = adv;
    std::string msg = "C";
    msg.append(nonce, sizeof(nonce));
    putU32(msg, static_cast<std::uint32_t>(a.rank));
    putU32(msg, static_cast<std::uint32_t>(a.size));
    putU32(msg, static_cast<std::uint32_t>(a.listenPort));
    msg += adv;
    const std::string want = hmacSha256(token, msg);
    const std::string got(mac, sizeof(mac));
    auto reply = [&](unsigned char status, const std::string& text) {
        std::string r(1, static_cast<char>(status));
        if (status == 2) {
            putU16(r, static_cast<unsigned>(text.size()));
            r += text;
        }
        net::sendAll(s, r.data(), r.size());
    };
    if (!constTimeEq(want, got)) {
        reply(0, "");
        err = "yanlış belirteç (rank " + std::to_string(a.rank) + " iddiası)";
        return Hs::AuthRejected;
    }
    if (a.size != expectSize) {
        err = "rank sayısı uyuşmuyor (istemci " + std::to_string(a.size) + ", ben " + std::to_string(expectSize) + ")";
        reply(2, err);
        return Hs::Rejected;
    }
    const std::string why = rankCheck(a.rank);
    if (!why.empty()) {
        err = why;
        reply(2, why);
        return Hs::Rejected;
    }
    std::string ok(1, '\1');
    std::string ms = "S";
    ms.append(nonce, sizeof(nonce));
    ms += got;
    ok += hmacSha256(token, ms);
    if (!net::sendAll(s, ok.data(), ok.size())) { err = "yanıt gönderilemedi"; return Hs::IoError; }
    out = a;
    return Hs::Ok;
}

Hs clientHandshake(net::Socket s, const std::string& token, int myRank, int size, int listenPort, const std::string& adv,
                   std::string& err, double deadline) {
    auto rd = [&](void* d, std::size_t n) { return net::recvAllDeadline(s, d, n, deadline); };
    char ch[20];
    if (!rd(ch, sizeof(ch))) { err = "sunucu meydan okuması göndermedi (zaman aşımı/EOF)"; return Hs::IoError; }
    if (std::memcmp(ch, kMagic, 4) != 0) { err = "karşı taraf OSCAR protokolü konuşmuyor"; return Hs::IoError; }
    const char* nonce = ch + 4;
    std::string body;
    putU32(body, static_cast<std::uint32_t>(myRank));
    putU32(body, static_cast<std::uint32_t>(size));
    putU32(body, static_cast<std::uint32_t>(listenPort));
    std::string macMsg = "C";
    macMsg.append(nonce, 16);
    macMsg += body;
    macMsg += adv;
    const std::string mac = hmacSha256(token, macMsg);
    std::string out(kMagic, 4);
    out += body;
    putU16(out, static_cast<unsigned>(adv.size()));
    out += adv;
    out += mac;
    if (!net::sendAll(s, out.data(), out.size())) { err = "kimlik gönderilemedi"; return Hs::IoError; }
    char st;
    if (!rd(&st, 1)) { err = "sunucu yanıt vermedi (EOF/zaman aşımı)"; return Hs::IoError; }
    if (st == 0) { err = "kimlik doğrulama reddedildi: belirteç yanlış"; return Hs::AuthRejected; }
    if (st == 2) {
        char lb[2];
        std::string txt;
        if (rd(lb, 2)) {
            txt.resize(getU16(lb));
            if (!txt.empty()) rd(&txt[0], txt.size());
        }
        err = "bağlantı reddedildi: " + txt;
        return Hs::Rejected;
    }
    if (st != 1) { err = "geçersiz el sıkışma durumu"; return Hs::IoError; }
    char ms[32];
    if (!rd(ms, sizeof(ms))) { err = "sunucu kanıtı gelmedi"; return Hs::IoError; }
    std::string sm = "S";
    sm.append(nonce, 16);
    sm += mac;
    if (!constTimeEq(hmacSha256(token, sm), std::string(ms, sizeof(ms)))) {
        err = "sunucu belirteci bilmiyor (sahte master?)";
        return Hs::AuthRejected;
    }
    return Hs::Ok;
}

// ----------------------------------------------------------------------------------- çerçeve
constexpr std::size_t kHdr = 20;
constexpr std::uint64_t kMaxAbortBytes = 1ull << 16;   // ABORT neden metni üst sınırı (64 KiB)
enum : unsigned char { T_DATA = 1, T_HB = 2, T_BYE = 3, T_ABORT = 4 };

std::vector<char> makeFrame(unsigned char type, int src, int tag, const void* d, std::size_t n) {
    std::vector<char> f(kHdr + n);
    f[0] = static_cast<char>(type);
    putI32(&f[4], src);
    putI32(&f[8], tag);
    putU64(&f[12], n);
    if (n) std::memcpy(f.data() + kHdr, d, n);
    return f;
}

}  // namespace

// =================================================================================================== TcpComm
struct TcpComm::Impl {
    struct Link {
        int peer = -1;
        net::Socket sock = net::kInvalid;
        std::thread reader, writer;
        std::mutex qm;
        std::condition_variable qcv, idleCv;
        std::deque<std::vector<char>> out;
        bool closing = false, byeQueued = false, inflight = false, writerDone = false;
        std::atomic<long long> lastRecv{0};
        std::atomic<bool> peerBye{false};
    };

    TcpOptions o;
    int rank = 0, size = 1;
    std::vector<std::unique_ptr<Link>> links;
    net::Socket listener = net::kInvalid;

    std::mutex mm;
    std::condition_variable mcv;
    std::map<std::pair<int, int>, std::deque<std::vector<char>>> q;

    std::atomic<bool> aborted{false};
    std::mutex am;
    std::string abortWhy;
    int abortRank = -1;

    std::atomic<bool> stopping{false}, started{false}, finalizing{false}, finalized{false}, tornDown{false};
    std::atomic<bool> abortHandled{false};
    std::thread monitor;
    std::mutex monm;
    std::condition_variable moncv;
    std::atomic<unsigned long long> bytesSent{0}, bytesRecv{0}, msgsSent{0}, msgsRecv{0};

    explicit Impl(const TcpOptions& opt) : o(opt), rank(opt.rank), size(opt.size) {}
    ~Impl() { teardown(); }

    std::string abortMessage() {
        std::lock_guard<std::mutex> lk(am);
        return "iletişim iptal edildi (rank " + std::to_string(abortRank) + "): " + abortWhy;
    }

    void log(const std::string& s) { std::fprintf(stderr, "[oscar-tcp rank %d] %s\n", rank, s.c_str()); }

    // ------------------------------------------------------------------------------ iptal
    void abortLocal(int byRank, const std::string& why, bool propagate) {
        bool first = false;
        {
            std::lock_guard<std::mutex> lk(am);
            if (abortRank < 0) {
                abortRank = byRank;
                abortWhy = why;
                first = true;
            }
        }
        if (!first) return;   // ilk çağıran bayrağı kaldırır (aşağıda); sıra önemli: ABORT çerçeveleri ÖNCE kuyruğa girer,
                              // yoksa kullanıcı iş parçacığı bayrağı görüp kapanışa geçer ve çerçeve düşer (yarış)
        if (propagate && started.load()) {
            for (auto& L : links) {
                if (!L) continue;
                std::lock_guard<std::mutex> lk(L->qm);
                if (!L->closing && !L->byeQueued) {
                    L->out.push_back(makeFrame(T_ABORT, rank, byRank, why.data(), why.size()));
                    L->qcv.notify_all();
                }
            }
        }
        aborted.store(true);
        { std::lock_guard<std::mutex> lk(mm); }
        mcv.notify_all();
        { std::lock_guard<std::mutex> lk(monm); }
        moncv.notify_all();
    }

    void linkLost(Link& L, const std::string& what) {
        if (L.peerBye.load() || stopping.load() || aborted.load()) return;
        abortLocal(L.peer, "rank " + std::to_string(rank) + ": rank " + std::to_string(L.peer) + " ile bağlantı koptu (" + what + ")", true);
    }

    // ------------------------------------------------------------------------------ iş parçacıkları
    void readerLoop(Link& L) {
        for (;;) {
            char h[kHdr];
            if (!recvAllProgress(L.sock, h, kHdr, &L.lastRecv)) {
                linkLost(L, "okuma: EOF/hata");
                return;
            }
            const unsigned char type = static_cast<unsigned char>(h[0]);
            const int src = static_cast<int>(getU32(h + 4));
            const int tag = static_cast<int>(getU32(h + 8));
            const std::uint64_t len = getU64(h + 12);
            // Üst sınırlar tür bazında; uzunluk alanına GÜVENİP bellek ayrılmaz (aşağıda yük okundukça büyür)
            const std::uint64_t cap = type == T_DATA ? o.maxMsgBytes : (type == T_ABORT ? kMaxAbortBytes : 0);
            if (type < T_DATA || type > T_ABORT || src != L.peer || len > cap) {
                linkLost(L, "geçersiz çerçeve başlığı (tür " + std::to_string(type) + ", uzunluk " + std::to_string(len) + ")");
                return;
            }
            std::vector<char> payload;
            if (len) {
                try {
                    // artımlı okuma: tampon yalnız gerçekten gelen bayt kadar büyür (ilk adım 1 MiB, sonra ikiye katlama)
                    std::size_t have = 0;
                    const std::size_t total = static_cast<std::size_t>(len);
                    payload.resize(std::min<std::size_t>(total, 1u << 20));
                    while (have < total) {
                        if (have == payload.size()) payload.resize(std::min<std::size_t>(total, payload.size() * 2));
                        const std::size_t want = payload.size() - have;
                        if (!recvAllProgress(L.sock, payload.data() + have, want, &L.lastRecv)) {
                            linkLost(L, "yük okunamadı");
                            return;
                        }
                        have += want;
                    }
                } catch (const std::bad_alloc&) {
                    abortLocal(rank, "rank " + std::to_string(rank) + ": " + std::to_string(len) + " baytlık ileti için bellek yok", true);
                    return;
                }
            }
            L.lastRecv.store(nowNs());
            if (type == T_DATA) {
                bytesRecv.fetch_add(len);
                msgsRecv.fetch_add(1);
                {
                    std::lock_guard<std::mutex> lk(mm);
                    q[{src, tag}].push_back(std::move(payload));
                }
                mcv.notify_all();
            } else if (type == T_BYE) {
                L.peerBye.store(true);
                { std::lock_guard<std::mutex> lk(mm); }
                mcv.notify_all();
            } else if (type == T_ABORT) {
                abortLocal(tag, std::string(payload.begin(), payload.end()), true);   // dedikodu: kök neden her komşuya EOF'tan ÖNCE ulaşır
            }   // T_HB: yalnız lastRecv
        }
    }

    void writerLoop(Link& L) {
        for (;;) {
            std::vector<char> f;
            {
                std::unique_lock<std::mutex> lk(L.qm);
                L.qcv.wait(lk, [&] { return !L.out.empty() || L.closing; });
                if (L.out.empty()) break;
                f = std::move(L.out.front());
                L.out.pop_front();
                L.inflight = true;
            }
            const bool ok = net::sendAll(L.sock, f.data(), f.size());
            {
                std::lock_guard<std::mutex> lk(L.qm);
                L.inflight = false;
                if (!ok) L.writerDone = true;
            }
            L.idleCv.notify_all();
            if (!ok) {
                linkLost(L, "yazma hatası");
                return;
            }
        }
        {
            std::lock_guard<std::mutex> lk(L.qm);
            L.writerDone = true;
        }
        L.idleCv.notify_all();
    }

    // bağlantı kuyruğu boş ve gönderici boşta mı (ya da gönderici ölü)
    bool linkIdle(Link& L) { return L.writerDone || (L.out.empty() && !L.inflight); }

    bool waitAllIdle(double sec) {
        const double dl = nowSec() + sec;
        for (auto& L : links) {
            if (!L) continue;
            std::unique_lock<std::mutex> lk(L->qm);
            const double left = dl - nowSec();
            if (left <= 0 && !linkIdle(*L)) return false;
            if (!L->idleCv.wait_for(lk, std::chrono::duration<double>(std::max(0.0, left)), [&] { return linkIdle(*L); })) return false;
        }
        return true;
    }

    void shutdownAllSockets() {
        for (auto& L : links)
            if (L) net::shutdownBoth(L->sock);
    }

    void monitorLoop() {
        const double hb = std::max(0.02, o.heartbeatSec);
        while (!stopping.load()) {
            {
                std::unique_lock<std::mutex> lk(monm);
                moncv.wait_for(lk, std::chrono::duration<double>(hb),
                               [&] { return stopping.load() || (aborted.load() && !abortHandled.load()); });
            }
            if (stopping.load()) break;
            if (aborted.load()) {
                if (!abortHandled.exchange(true)) {
                    waitAllIdle(0.5);   // ABORT çerçevelerinin gitmesine kısa süre tanı
                    shutdownAllSockets();
                }
                continue;
            }
            const long long now = nowNs();
            for (auto& L : links) {
                if (!L) continue;
                if (L->peerBye.load()) continue;
                {
                    std::lock_guard<std::mutex> lk(L->qm);
                    if (!L->closing && !L->byeQueued && L->out.empty() && !L->inflight) {
                        L->out.push_back(makeFrame(T_HB, rank, 0, nullptr, 0));
                        L->qcv.notify_all();
                    }
                }
                if (o.deadAfterSec > 0) {
                    const double age = static_cast<double>(now - L->lastRecv.load()) * 1e-9;
                    if (age > o.deadAfterSec) {
                        char b[160];
                        std::snprintf(b, sizeof(b), "rank %d: rank %d'den %.1f s boyunca veri/kalp atışı gelmedi (ölü ya da dondurulmuş süreç, ağ kopması)",
                                      rank, L->peer, age);
                        abortLocal(L->peer, b, true);
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------------------ kapanış
    void teardown() {
        if (tornDown.exchange(true)) return;
        stopping.store(true);
        { std::lock_guard<std::mutex> lk(monm); }
        moncv.notify_all();
        for (auto& L : links) {
            if (!L) continue;
            std::lock_guard<std::mutex> lk(L->qm);
            L->closing = true;
            L->qcv.notify_all();
        }
        if (aborted.load()) waitAllIdle(0.5);   // ABORT çerçevelerini boşalt (ölü eşte bloklamasın diye sınırlı)
        shutdownAllSockets();
        for (auto& L : links) {
            if (!L) continue;
            if (L->reader.joinable()) L->reader.join();
            if (L->writer.joinable()) L->writer.join();
        }
        if (monitor.joinable()) monitor.join();
        for (auto& L : links)
            if (L) {
                net::closeSocket(L->sock);
                L->sock = net::kInvalid;
            }
        net::closeSocket(listener);
        listener = net::kInvalid;
    }

    void start() {
        const long long t = nowNs();
        try {
            for (auto& L : links) {
                if (!L) continue;
                L->lastRecv.store(t);
                L->reader = std::thread([this, p = L.get()] { readerLoop(*p); });
                L->writer = std::thread([this, p = L.get()] { writerLoop(*p); });
            }
            started.store(true);
            monitor = std::thread([this] { monitorLoop(); });
        } catch (const std::exception& e) {
            started.store(false);
            abortLocal(rank, std::string("iş parçacığı oluşturulamadı: ") + e.what(), false);
            teardown();
            throw TcpSetupError(std::string("tcp: iş parçacığı oluşturulamadı: ") + e.what());
        }
    }

    // ------------------------------------------------------------------------------ kurulum
    struct Endpoint {
        std::string host;
        int port = 0;
    };

    [[noreturn]] void failSetup(const std::string& m) { throw TcpSetupError("tcp: rank " + std::to_string(rank) + ": " + m); }

    net::Socket connectAuth(const Endpoint& ep, int myListenPort, double deadline, const char* what) {
        std::string lastErr = "bilinmiyor";
        for (;;) {
            const double remaining = deadline - nowSec();
            if (remaining <= 0)
                failSetup(std::string("kurulum zaman aşımı: ") + what + " " + ep.host + ":" + std::to_string(ep.port) +
                          " ile bağlantı/kimlik tamamlanamadı (son hata: " + lastErr + ")");
            std::string err;
            net::Socket s = net::connectTo(ep.host, ep.port, std::min(remaining, 3.0), &err);
            if (s == net::kInvalid) {
                lastErr = err;
                sleepMs(50);
                continue;
            }
            const double hsDeadline = nowSec() + std::max(0.5, std::min(remaining, 10.0));
            const Hs r = clientHandshake(s, o.token, rank, size, myListenPort, o.advertise, err, hsDeadline);
            if (r == Hs::Ok) return s;
            net::closeSocket(s);
            if (r == Hs::AuthRejected) throw TcpAuthError("tcp: rank " + std::to_string(rank) + ": " + what + " " + ep.host + ":" + std::to_string(ep.port) + ": " + err);
            if (r == Hs::Rejected) failSetup(std::string(what) + " " + ep.host + ":" + std::to_string(ep.port) + ": " + err);
            lastErr = err;
            sleepMs(100);
        }
    }

    // 'count' adet bağlantı kabul et; kayıt kipinde uç noktaları da kaydet.
    // SERTLEŞTİRME (İP-8c2): her kabul edilen bağlantının el sıkışması AYRI iş parçacığında, MUTLAK süre sınırıyla
    // (handshakeTimeoutSec) yürür -> boşta/yavaş-damla bağlantılar kabul döngüsünü ve meşru rank'ları oyalayamaz.
    // Aynı anda en çok maxPreAuth doğrulanmamış bağlantı; fazlası hemen kapatılır (fd/iş parçacığı tükenmesi yok).
    struct Pending {
        net::Socket s = net::kInvalid;
        std::thread th;
        std::atomic<bool> done{false};
        bool ok = false;
    };
    void acceptLinks(int count, int minRank, double deadline, std::vector<Endpoint>* registry) {
        std::mutex hm;                                   // links[] / registry / reserved / got
        std::vector<char> reserved(static_cast<std::size_t>(size), 0);
        int got = 0;
        std::atomic<int> active{0};
        std::list<std::unique_ptr<Pending>> pend;
        double lastOverLog = 0;
        long long overCount = 0;
        const double hsTime = std::max(0.2, o.handshakeTimeoutSec);
        const int maxPre = std::max(1, o.maxPreAuth);

        auto reap = [&](bool all) {
            for (auto it = pend.begin(); it != pend.end();) {
                Pending& p = **it;
                if (all || p.done.load()) {
                    if (all && !p.done.load()) net::shutdownBoth(p.s);   // takılı el sıkışmayı uyandır (soket henüz kapalı değil)
                    if (p.th.joinable()) p.th.join();
                    if (!p.ok) net::closeSocket(p.s);
                    it = pend.erase(it);
                } else ++it;
            }
        };

        for (;;) {
            reap(false);
            {
                std::lock_guard<std::mutex> lk(hm);
                if (got >= count) break;
            }
            const double remaining = deadline - nowSec();
            if (remaining <= 0) {
                reap(true);
                std::string missing;
                int missingN;
                {
                    std::lock_guard<std::mutex> lk(hm);
                    missingN = count - got;
                    for (int r = 0; r < size; ++r)
                        if (r != rank && r >= minRank && !links[static_cast<std::size_t>(r)]) missing += (missing.empty() ? "" : ",") + std::to_string(r);
                }
                failSetup("kurulum zaman aşımı: " + std::to_string(missingN) + " rank bağlanmadı (eksik: " + missing + ")");
            }
            std::string peerAddr;
            net::Socket s = net::acceptOne(listener, std::min(remaining, 0.1), &peerAddr);
            if (s == net::kInvalid) continue;
            if (active.load() >= maxPre) {   // ön-kimlik bağlantı sınırı: hemen kapat
                net::closeSocket(s);
                ++overCount;
                if (nowSec() - lastOverLog > 1.0) {
                    lastOverLog = nowSec();
                    log("ön-kimlik bağlantı sınırı (" + std::to_string(maxPre) + ") aşıldı: bağlantı kapatıldı (" + peerAddr + ", toplam " + std::to_string(overCount) + ")");
                }
                continue;
            }
            std::unique_ptr<Pending> P(new Pending);
            P->s = s;
            Pending* pp = P.get();
            ++active;
            try {
                P->th = std::thread([&, pp, peerAddr, s] {
                    AuthInfo a;
                    std::string err;
                    int reservedRank = -1;
                    const double hsDeadline = nowSec() + hsTime;
                    const Hs r = serverHandshake(
                        s, o.token, size,
                        [&](int cr) -> std::string {
                            if (cr < minRank || cr >= size || cr == rank) return "rank " + std::to_string(cr) + " bu bağlantı için geçersiz";
                            std::lock_guard<std::mutex> lk(hm);
                            if (links[static_cast<std::size_t>(cr)] || reserved[static_cast<std::size_t>(cr)]) return "rank " + std::to_string(cr) + " zaten bağlı";
                            reserved[static_cast<std::size_t>(cr)] = 1;
                            reservedRank = cr;
                            return "";
                        },
                        a, err, hsDeadline);
                    if (r == Hs::Ok) {
                        auto L = std::unique_ptr<Link>(new Link);
                        L->peer = a.rank;
                        L->sock = s;
                        std::lock_guard<std::mutex> lk(hm);
                        links[static_cast<std::size_t>(a.rank)] = std::move(L);
                        if (registry) (*registry)[static_cast<std::size_t>(a.rank)] = Endpoint{a.adv.empty() ? peerAddr : a.adv, a.listenPort};
                        ++got;
                        pp->ok = true;
                    } else {
                        if (reservedRank >= 0) {
                            std::lock_guard<std::mutex> lk(hm);
                            reserved[static_cast<std::size_t>(reservedRank)] = 0;
                        }
                        log("bağlantı reddedildi (" + peerAddr + "): " + err);
                    }
                    --active;
                    pp->done.store(true);
                });
            } catch (const std::exception&) {
                --active;
                net::closeSocket(s);
                continue;
            }
            pend.push_back(std::move(P));
        }
        reap(true);
    }

    void addLink(int peer, net::Socket s) {
        auto L = std::unique_ptr<Link>(new Link);
        L->peer = peer;
        L->sock = s;
        links[static_cast<std::size_t>(peer)] = std::move(L);
    }

    void setup() {
        net::init();
        links.resize(static_cast<std::size_t>(size));
        if (size == 1) return;
        const double deadline = nowSec() + o.connectTimeoutSec;
        std::vector<Endpoint> eps(static_cast<std::size_t>(size));
        const bool nodeMode = !o.nodes.empty();
        int myPort = 0;
        Endpoint masterEp;
        if (nodeMode) {
            if (static_cast<int>(o.nodes.size()) != size) failSetup("düğüm listesi " + std::to_string(o.nodes.size()) + " girdi, rank sayısı " + std::to_string(size));
            for (int r = 0; r < size; ++r)
                if (!net::parseHostPort(o.nodes[static_cast<std::size_t>(r)], eps[static_cast<std::size_t>(r)].host, eps[static_cast<std::size_t>(r)].port))
                    failSetup("geçersiz düğüm adresi: " + o.nodes[static_cast<std::size_t>(r)]);
            listener = net::listenOn(o.bind, eps[static_cast<std::size_t>(rank)].port, myPort);
        } else {
            if (!net::parseHostPort(o.master, masterEp.host, masterEp.port)) failSetup("geçersiz master adresi: '" + o.master + "'");
            listener = net::listenOn(o.bind, rank == 0 ? masterEp.port : 0, myPort);
        }
        int firstLower = 0;   // bağlanılacak en küçük rank
        if (!nodeMode) {
            if (rank == 0) {
                eps[0] = masterEp;
                acceptLinks(size - 1, 1, deadline, &eps);
                // tabloyu yayınla
                std::string tab;
                putU32(tab, static_cast<std::uint32_t>(size));
                for (int r = 0; r < size; ++r) {
                    putU16(tab, static_cast<unsigned>(eps[static_cast<std::size_t>(r)].host.size()));
                    tab += eps[static_cast<std::size_t>(r)].host;
                    putU32(tab, static_cast<std::uint32_t>(eps[static_cast<std::size_t>(r)].port));
                }
                for (int r = 1; r < size; ++r)
                    if (!net::sendAll(links[static_cast<std::size_t>(r)]->sock, tab.data(), tab.size()))
                        failSetup("rank " + std::to_string(r) + " için tablo gönderilemedi");
                return;
            }
            // rank r>0: master'a kayıt
            net::Socket ms = connectAuth(masterEp, myPort, deadline, "master");
            net::setRecvTimeoutMs(ms, static_cast<int>(std::max(500.0, (deadline - nowSec()) * 1000.0)));
            char nb[4];
            bool ok = net::recvAll(ms, nb, 4);
            std::uint32_t n = ok ? getU32(nb) : 0;
            if (!ok || n != static_cast<std::uint32_t>(size)) { net::closeSocket(ms); failSetup("master'dan uç nokta tablosu alınamadı (tüm rank'lar bağlanmadı mı?)"); }
            for (std::uint32_t i = 0; i < n && ok; ++i) {
                char lb[2];
                ok = net::recvAll(ms, lb, 2);
                if (!ok) break;
                std::string host(getU16(lb), '\0');
                if (!host.empty()) ok = net::recvAll(ms, &host[0], host.size());
                char pb[4];
                if (ok) ok = net::recvAll(ms, pb, 4);
                if (ok) eps[i] = Endpoint{host, static_cast<int>(getU32(pb))};
            }
            if (!ok) { net::closeSocket(ms); failSetup("uç nokta tablosu okunamadı"); }
            net::setRecvTimeoutMs(ms, 0);
            addLink(0, ms);
            firstLower = 1;
        }
        // i < rank: bağlan; j > rank: kabul et
        for (int i = firstLower; i < rank; ++i) {
            net::Socket s = connectAuth(eps[static_cast<std::size_t>(i)], 0, deadline, ("rank " + std::to_string(i)).c_str());
            addLink(i, s);
        }
        acceptLinks(size - 1 - rank, rank + 1, deadline, nullptr);
    }
};

// ------------------------------------------------------------------------------------------ genel arayüz
TcpComm::TcpComm() = default;

std::unique_ptr<TcpComm> TcpComm::create(const TcpOptions& o) {
    if (o.size < 1 || o.rank < 0 || o.rank >= o.size) throw TcpSetupError("tcp: geçersiz rank/size");
    if (o.size > 1) {
        if (o.token.empty()) throw TcpSetupError("tcp: belirteç (token) verilmedi");
        if (o.nodes.empty() && o.master.empty()) throw TcpSetupError("tcp: --master ya da --nodes verilmedi");
    }
    std::unique_ptr<TcpComm> c(new TcpComm);
    c->impl_.reset(new Impl(o));
    c->impl_->setup();     // hata: Impl yıkıcısı soketleri kapatır
    net::closeSocket(c->impl_->listener);   // kurulum bitti: dinleme soketi açık kalmaz (saldırı yüzeyi)
    c->impl_->listener = net::kInvalid;
    c->impl_->start();
    return c;
}

TcpComm::~TcpComm() {
    if (!impl_) return;
    try {
        if (!impl_->finalized.load() && !impl_->aborted.load() && impl_->started.load())
            impl_->abortLocal(impl_->rank, "rank " + std::to_string(impl_->rank) + ": finalize() çağrılmadan yok edildi", true);
        impl_->teardown();
    } catch (...) {
    }
}

int TcpComm::rank() const { return impl_->rank; }
int TcpComm::size() const { return impl_->size; }
bool TcpComm::aborted() const { return impl_->aborted.load(); }
std::string TcpComm::abortReason() const {
    std::lock_guard<std::mutex> lk(impl_->am);
    return impl_->abortWhy;
}
TcpComm::Stats TcpComm::stats() const {
    Stats s;
    s.bytesSent = impl_->bytesSent.load();
    s.bytesRecv = impl_->bytesRecv.load();
    s.msgsSent = impl_->msgsSent.load();
    s.msgsRecv = impl_->msgsRecv.load();
    return s;
}

void TcpComm::abort(const std::string& why) { impl_->abortLocal(impl_->rank, why, true); }

void TcpComm::send(int dest, int tag, const void* data, std::size_t bytes) {
    Impl& I = *impl_;
    if (dest < 0 || dest >= I.size) throw Error("iletişim: geçersiz hedef rank " + std::to_string(dest));
    if (I.aborted.load()) throw CommAborted(I.abortMessage());
    if (I.finalizing.load() || I.finalized.load()) throw Error("iletişim: finalize() sonrası send");
    if (dest == I.rank) {
        std::vector<char> msg(bytes);
        if (bytes) std::memcpy(msg.data(), data, bytes);
        {
            std::lock_guard<std::mutex> lk(I.mm);
            I.q[{I.rank, tag}].push_back(std::move(msg));
        }
        I.mcv.notify_all();
        return;
    }
    if (static_cast<std::uint64_t>(bytes) > I.o.maxMsgBytes)
        throw Error("iletişim: ileti " + std::to_string(bytes) + " bayt, üst sınır " + std::to_string(I.o.maxMsgBytes) + " (TcpOptions::maxMsgBytes)");
    Impl::Link& L = *I.links[static_cast<std::size_t>(dest)];
    if (L.peerBye.load()) return;   // karşı rank bitti: ileti alınmayacak (sessizce at)
    std::vector<char> f = makeFrame(T_DATA, I.rank, tag, data, bytes);
    {
        std::lock_guard<std::mutex> lk(L.qm);
        if (L.closing) throw CommAborted(I.abortMessage());
        L.out.push_back(std::move(f));
    }
    L.qcv.notify_all();
    I.bytesSent.fetch_add(bytes);
    I.msgsSent.fetch_add(1);
}

std::vector<char> TcpComm::recv(int src, int tag) {
    Impl& I = *impl_;
    if (src < 0 || src >= I.size) throw Error("iletişim: geçersiz kaynak rank " + std::to_string(src));
    const auto key = std::make_pair(src, tag);
    std::unique_lock<std::mutex> lk(I.mm);
    auto ready = [&] {
        if (I.aborted.load()) return true;
        auto it = I.q.find(key);
        if (it != I.q.end() && !it->second.empty()) return true;
        if (src != I.rank && I.links[static_cast<std::size_t>(src)]->peerBye.load()) return true;
        return false;
    };
    if (I.o.recvTimeoutSec > 0) {
        if (!I.mcv.wait_for(lk, std::chrono::duration<double>(I.o.recvTimeoutSec), ready)) {
            lk.unlock();
            const std::string why = "rank " + std::to_string(I.rank) + " <- " + std::to_string(src) + " etiket " + std::to_string(tag) +
                                    " alımında zaman aşımı (olası kilitlenme)";
            I.abortLocal(I.rank, why, true);
            throw Error("iletişim: " + why);
        }
    } else {
        I.mcv.wait(lk, ready);
    }
    if (I.aborted.load()) throw CommAborted(I.abortMessage());
    auto it = I.q.find(key);
    if (it == I.q.end() || it->second.empty()) {
        lk.unlock();
        const std::string why = "rank " + std::to_string(I.rank) + " <- " + std::to_string(src) + " etiket " + std::to_string(tag) +
                                ": rank " + std::to_string(src) + " işini bitirdi, bu ileti artık gelmeyecek (kilitlenme)";
        I.abortLocal(I.rank, why, true);
        throw Error("iletişim: " + why);
    }
    std::vector<char> msg = std::move(it->second.front());
    it->second.pop_front();
    if (it->second.empty()) I.q.erase(it);
    return msg;
}

void TcpComm::finalize() {
    Impl& I = *impl_;
    if (I.finalized.load()) return;
    if (I.size == 1) { I.finalized.store(true); return; }
    if (I.aborted.load()) {
        const std::string m = I.abortMessage();
        I.teardown();
        I.finalized.store(true);
        throw CommAborted(m);
    }
    I.finalizing.store(true);
    for (auto& L : I.links) {
        if (!L) continue;
        std::lock_guard<std::mutex> lk(L->qm);
        if (!L->byeQueued) {
            L->byeQueued = true;
            L->out.push_back(makeFrame(T_BYE, I.rank, 0, nullptr, 0));
            L->qcv.notify_all();
        }
    }
    // tüm eşlerin BYE'sini bekle
    {
        std::unique_lock<std::mutex> lk(I.mm);
        auto all = [&] {
            if (I.aborted.load()) return true;
            for (auto& L : I.links)
                if (L && !L->peerBye.load()) return false;
            return true;
        };
        I.mcv.wait_for(lk, std::chrono::duration<double>(I.o.finalizeTimeoutSec), all);
    }
    if (I.aborted.load()) {
        const std::string m = I.abortMessage();
        I.teardown();
        I.finalized.store(true);
        throw CommAborted(m);
    }
    I.waitAllIdle(5.0);
    I.teardown();
    I.finalized.store(true);
}

}  // namespace oscar
