// OSCAR Private — İP-8c: TCP taşıma arka ucu (Comm'un üçüncü uygulaması: ayrı süreçler / ayrı makineler).
//
// Yalnız C++17 std + işletim sistemi soketleri (POSIX; Windows'ta Winsock2/ws2_32). Başka kütüphane yok.
//
// PROTOKOL ÖZETİ (ayrıntı: docs/TCP_PROTOKOL.md yerine bu başlık + comm_tcp.cpp başındaki açıklama)
//  * Topoloji: TAM BAĞLANTILI ağ (her rank çifti için tek TCP bağlantısı). Gerekçe: halo değişimi komşu bazlıdır
//    ve toplu işlemler rank 0 merkezlidir; N <= ~32 için N(N-1)/2 bağlantı ucuzdur, aktarım (yıldız) sekmesi/
//    gecikmesi yoktur, bir rank'ın ölümü her komşusunda doğrudan (EOF) görülür.
//  * Kurulum (master kipi): rank 0 `master` adresinde dinler; r>0 oraya bağlanıp kimlik doğrular ve kendi dinleme
//    portunu bildirir; rank 0 tüm uç noktaları içeren tabloyu yayınlar; i<j çiftinde j -> i bağlanır.
//    (düğüm listesi kipi: tüm uç noktalar önceden bilinir, tablo alışverişi yoktur.)
//  * Kimlik: paylaşılan belirteç ile HMAC-SHA256 meydan okuma/yanıt (belirteç ağa DÜZ GİTMEZ; karşılıklı doğrulama).
//  * İleti çerçevesi: 20 bayt başlık (tür u8, 3 bayt dolgu, kaynak i32, etiket i32, uzunluk u64; little-endian) + yük.
//  * Gönderim: rank başına bağlantı için gönderici iş parçacığı + sınırsız kuyruk (send bloklamaz);
//    alıcı iş parçacığı -> (kaynak, etiket) bazlı posta kutusu (comm_thread.cpp ile aynı anlambilim).
//  * Tür: DATA, HEARTBEAT (boşta 0.5 sn; alım sessizliği deadAfterSec'i aşarsa bağlantı ölü), BYE (düzgün kapanış),
//    ABORT (hata yayılımı: neden metni taşır).
//  * Hata: bağlantı kopması / ölü eş / ABORT -> tüm rank'larda CommAborted (<= ~deadAfterSec). Süreç ölümünde
//    (EOF/RST) anında; dondurulmuş süreç/ağ kopmasında kalp atışı zaman aşımıyla.
//  * Düzgün kapanış: finalize() = BYE gönder + tüm eşlerin BYE'sini bekle (MPI_Finalize gibi senkronlayıcı).
//    Bitmiş (BYE göndermiş) bir rank'tan artık gelmeyecek bir iletiyi bekleyen recv Error fırlatır (sonsuz bekleme yok).
#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

#include "parallel/communication/comm.hpp"

namespace oscar {

// Kurulum hataları (Comm oluşturulamadı)
class TcpSetupError : public Error {
public:
    using Error::Error;
};
class TcpPortBusyError : public TcpSetupError {   // dinleme portu dolu / izin yok
public:
    using TcpSetupError::TcpSetupError;
};
class TcpAuthError : public TcpSetupError {       // belirteç reddedildi (ya da karşı taraf belirteci bilmiyor)
public:
    using TcpSetupError::TcpSetupError;
};

struct TcpOptions {
    int rank = 0;
    int size = 1;
    std::string master;                 // "host:port": rank 0 burada dinler, diğerleri buraya bağlanır
    std::vector<std::string> nodes;     // alternatif: rank başına "host:port" (size adet); boş değilse master yok sayılır
    std::string token;                  // paylaşılan gizli belirteç (boş olamaz, size > 1 iken)
    std::string bind = "127.0.0.1";     // dinlenen yerel adres (çok düğüm için 0.0.0.0 ya da arayüz adresi)
    std::string advertise;              // diğer rank'ların beni bulacağı adres (boş: rank 0'ın gördüğü eş adresi)
    double connectTimeoutSec = 30;      // tüm kurulum (bağlanma + kimlik + tablo) için üst sınır
    double heartbeatSec = 0.5;          // boşta kalp atışı aralığı
    double deadAfterSec = 5.0;          // bu kadar süre hiç bayt gelmezse eş ölü sayılır (<= 0: kapalı)
    double finalizeTimeoutSec = 30;     // finalize(): eşlerin BYE'sini bekleme sınırı
    double recvTimeoutSec = 0;          // > 0: recv için kilitlenme güvenlik ağı (0: sınırsız)
    // --- İP-8c2 sertleştirme ---
    double handshakeTimeoutSec = 3.0;   // kimlik doğrulama öncesi (yabancı/boşta) bağlantı için TOPLAM süre sınırı (yavaş-damla saldırısı dahil)
    int maxPreAuth = 8;                 // aynı anda kimlik doğrulaması süren (doğrulanmamış) en çok bağlantı; fazlası hemen kapatılır
    std::uint64_t maxMsgBytes = 1ull << 31;   // tek DATA iletisi yük üst sınırı (varsayılan 2 GiB); ABORT yükü 64 KiB ile sınırlı
};

class TcpComm final : public Comm {
public:
    // Kurulumu yapar (bloklar). Hata: TcpSetupError / TcpPortBusyError / TcpAuthError.
    static std::unique_ptr<TcpComm> create(const TcpOptions& opt);
    ~TcpComm() override;
    TcpComm(const TcpComm&) = delete;
    TcpComm& operator=(const TcpComm&) = delete;

    int rank() const override;
    int size() const override;
    void send(int dest, int tag, const void* data, std::size_t bytes) override;
    std::vector<char> recv(int src, int tag) override;
    void abort(const std::string& why) override;

    // Düzgün kapanış (tüm rank'lar çağırmalı). İptal edilmişse CommAborted fırlatır. Çağrıdan sonra Comm kullanılamaz.
    void finalize();
    bool aborted() const;
    std::string abortReason() const;
    struct Stats {
        unsigned long long bytesSent = 0, bytesRecv = 0, msgsSent = 0, msgsRecv = 0;
    };
    Stats stats() const;

private:
    TcpComm();
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

// 32 bayt rastgele -> 64 onaltılık karakter (işletim sistemi rastgelelik kaynağı)
std::string tcpRandomToken();

// ------------------------------------------------------------------------------------ düşük düzey ağ
// Test ve başlatıcı için açık: taşınabilir soket sarmalayıcıları. Socket = tutamaç (POSIX int / Windows SOCKET).
namespace net {
using Socket = long long;
constexpr Socket kInvalid = -1;
std::string hostName();                               // bu makinenin adı (gethostname)
void init();                                          // Winsock başlat (POSIX'te boş); çoklu çağrı güvenli
std::string lastError();                              // son soket hatası metni
bool parseHostPort(const std::string& s, std::string& host, int& port);
Socket listenOn(const std::string& host, int port, int& boundPort);   // TcpPortBusyError / TcpSetupError
Socket connectTo(const std::string& host, int port, double timeoutSec, std::string* err = nullptr);   // kInvalid: başarısız
Socket acceptOne(Socket listener, double timeoutSec, std::string* peerAddr = nullptr);   // kInvalid: zaman aşımı/hata
bool sendAll(Socket s, const void* data, std::size_t n);
bool recvAll(Socket s, void* data, std::size_t n);    // false: EOF / hata / zaman aşımı
// recvAll + MUTLAK süre sınırı (steadyNowSec() tabanlı 'deadlineSec'): bayt damlatan karşı taraf toplam süreyi uzatamaz
bool recvAllDeadline(Socket s, void* data, std::size_t n, double deadlineSec);
double steadyNowSec();
void setNoDelay(Socket s);
void setRecvTimeoutMs(Socket s, int ms);              // 0: sınırsız
void shutdownBoth(Socket s);
void closeSocket(Socket s);
}  // namespace net

// SHA-256 / HMAC-SHA256 (kimlik doğrulama; testler için açık)
std::string sha256(const void* data, std::size_t n);                       // 32 ham bayt
std::string hmacSha256(const std::string& key, const std::string& msg);    // 32 ham bayt
std::string toHex(const std::string& raw);

}  // namespace oscar
