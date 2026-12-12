// OSCAR Private — İP-8c: TCP kipi başlatıcı ve işçi kipi (komut satırı arayüzü + süreç yönetimi).
//
// Kullanım (uygulama main'inden; ayrıntı İP-8b notu raporda):
//   TcpCli cli; std::string err;
//   if (!parseTcpCli(argc, argv, cli, err)) { fprintf(stderr, "%s\n%s", err.c_str(), tcpUsage().c_str()); return 2; }
//   if (cli.worker)  return runAsWorker(cli, [&](Comm& c) { ...paralel çözüm (cli.rest = uygulama argümanları)... });
//   if (cli.launch)  return launchSelf(cli, argv[0]);   // N işçiyi (kendi yürütülebiliri) başlatır, bekler, çıkış kodu döner
//   ...                                                 // yoksa seri / ThreadWorld yolu
// Güvenlik: yalnız --tcp / --worker verilirse soket açılır; varsayılan bağlama adresi 127.0.0.1.
#pragma once

#include <functional>
#include <string>
#include <utility>
#include <vector>

#include "parallel/communication/comm_tcp.hpp"

namespace oscar {

// işçi/başlatıcı çıkış kodları
enum : int {
    kExitOk = 0,
    kExitError = 1,       // rank'ın kendi hatası (kök neden)
    kExitUsage = 2,
    kExitPortBusy = 3,    // dinleme portu dolu
    kExitAuth = 4,        // belirteç reddedildi
    kExitAborted = 5,     // başka rank'ın hatası/ölümü nedeniyle CommAborted (ikincil)
    kExitSetup = 6        // kurulum zaman aşımı / bağlantı kurulamadı
};

struct TcpCli {
    bool launch = false;        // --tcp : yerel N işçi başlat
    bool worker = false;        // --worker : tek rank olarak çalış
    int ranks = 0;              // --ranks N (başlatıcı)
    int port = 0;               // --port P (başlatıcı: master portu; 0 = boş port seç)
    double graceSec = 10;       // --launch-grace S : ilk hatadan sonra işçilere tanınan süre, sonra SIGKILL
    // --- İP-8c2: küme kipi (--comm tcp; ayrıntı cluster.hpp) ---
    bool cluster = false;       // --comm tcp : rank/size/master zamanlayıcı ortamından (Slurm/PBS) ya da OSCAR_* değişkenlerinden
    std::string scheduler = "auto";   // --scheduler auto|slurm|pbs|env
    std::string secretFile;     // --secret-file F (ya da OSCAR_SECRET_FILE): paylaşılan sır dosyası -> HMAC anahtarı
    bool commCheck = false;     // --comm-check : iletişim öz denetimi (barrier/allreduce/halo/gecikme) çalıştır
    bool rankGiven = false, sizeGiven = false;
    TcpOptions opt;             // işçi: rank/size/master/nodes/token/bind/advertise/zaman aşımları
    std::vector<std::string> rest;   // tanınmayan argümanlar (uygulamanın kendi argümanları, sırayla)
};

// Tanınan bayraklar: --tcp --ranks N --port P --launch-grace S
//   --worker --rank R --size N --master host:port | --nodes h:p,h:p,... --token T (ya da ortam OSCAR_TOKEN)
//   --bind ADDR --advertise HOST --connect-timeout S --dead-after S
// Argüman yoksa cli.launch=cli.worker=false (soket açılmaz). Hata: false + err.
bool parseTcpCli(int argc, char** argv, TcpCli& cli, std::string& err);
std::string tcpUsage();

// İşçi kipi: Comm kurar, body'yi çalıştırır, hata yayılımı + düzgün kapanış. Dönüş: çıkış kodu (kExit*).
int runAsWorker(const TcpCli& cli, const std::function<void(Comm&)>& body);

// ---------------------------------------------------------------------------------- süreç yönetimi
struct ProcHandle {
    long long id = -1;       // pid
    void* h = nullptr;       // Windows süreç tutamacı
};
std::string selfExePath(const char* argv0 = nullptr);
bool spawnProcess(const std::string& exe, const std::vector<std::string>& args,
                  const std::vector<std::pair<std::string, std::string>>& env, ProcHandle& out, std::string& err);
bool pollProcess(ProcHandle& p, int& exitCode);      // true: bitti (zombi temizlendi); sinyalle ölüm: 128+sinyal
void killProcess(ProcHandle& p, bool hard);          // hard: SIGKILL/TerminateProcess; değilse SIGTERM
bool suspendProcess(ProcHandle& p);                  // test: SIGSTOP (Windows'ta desteklenmez: false)
bool processAlive(const ProcHandle& p);
double monotonicSec();

struct LaunchSpec {
    std::string exe;                       // boş: selfExePath()
    int ranks = 2;
    std::vector<std::string> workerArgs;   // her işçiye aynen eklenen uygulama argümanları
    std::string bind = "127.0.0.1";
    int port = 0;                          // 0: boş port seç (rank 0 portu kapmışsa en çok 3 deneme)
    std::string token;                     // boş: rastgele üret
    double connectTimeoutSec = 30;
    double deadAfterSec = 5.0;
    double graceSec = 10;                  // ilk başarısız çıkıştan sonra kalanlara süre; sonra zorla öldür
    double maxSec = 0;                     // > 0: toplam süre sınırı (aşılırsa hepsi öldürülür)
    bool quiet = false;
    // test kancaları
    int faultRank = -1;                    // bu rank'a faultAfterSec sonra ...
    double faultAfterSec = 0;
    bool faultStop = false;                // true: SIGSTOP (dondur), false: SIGKILL
    int tokenOverrideRank = -1;            // bu rank'a yanlış belirteç ver
    std::string tokenOverride = "yanlis-belirtec";
};

struct LaunchResult {
    bool ok = false;                       // tüm çıkış kodları 0
    std::vector<int> exitCodes;
    std::vector<double> exitSec;           // başlangıçtan çıkışa saniye
    std::vector<bool> forcedKill;          // başlatıcı zorla öldürdü mü
    double totalSec = 0;
    double faultSec = -1;                  // hata kancasının uygulandığı an
    int port = 0;
    int rootCode = 0;                      // ilk (ikincil olmayan) başarısız çıkış kodu; 0: başarı
    int attempts = 1;
};
LaunchResult launchLocal(const LaunchSpec& spec);

// cli'ye göre kendi yürütülebilirini N işçi olarak başlatır; çıkış kodu döner (0 tamam)
int launchSelf(const TcpCli& cli, const char* argv0);

}  // namespace oscar
