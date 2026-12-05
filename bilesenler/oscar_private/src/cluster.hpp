// OSCAR Private — İP-8c2: HPC küme başlatma yolu (Slurm / PBS / ortam değişkenleri) -> TCP iletişimi.
//
// Kullanım (main.cpp): `oscar_private vaka.json --comm tcp [--secret-file F] [--port P] [--scheduler auto|slurm|pbs|env]`
// Her rank (srun / pbsdsh ile başlatılan süreç) kendi rank'ını zamanlayıcı ortamından okur, rank 0'ın bulunduğu ilk düğümde
// master olarak buluşur (master kipi: tüm rank'lar master'a kayıt olur, uç nokta tablosu yayınlanır, tam bağlantılı ağ kurulur).
//   Slurm : SLURM_PROCID (rank), SLURM_NTASKS (size), SLURM_STEP_NODELIST|SLURM_JOB_NODELIST (rank 0 = ilk düğüm), SLURM_JOB_ID
//   PBS   : PBS_NODEFILE (satır sayısı = size; ilk satır = master), rank = PBS_VNODENUM (pbsdsh) ya da OSCAR_RANK, PBS_JOBID
//   env   : OSCAR_RANK, OSCAR_SIZE, OSCAR_MASTER (host:port)
// Güvenlik: paylaşılan sır DOSYASI (komut satırında/ortamda düz sır yok). HMAC anahtarı = HMAC-SHA256(sır, "OSCAR-TCP-v1|"+iş kimliği);
// böylece aynı sır dosyası farklı işlerde farklı anahtar üretir (iş kimliği yoksa sır olduğu gibi kullanılır).
// Çözücü hâlâ seridir: rank 0 vakayı çözer, diğer rank'lar bitiş koduna kadar bekler (iletişim + hata yayılımı tam çalışır).
#pragma once

#include <functional>
#include <string>
#include <vector>

#include "launcher.hpp"

namespace oscar {

// Slurm düğüm listesi ("n[001-003,007],gpu5,r[1-2]c[01-02]") -> tek tek ana bilgisayar adları (sıra korunur, sıfır dolgusu korunur)
std::vector<std::string> expandSlurmNodeList(const std::string& list);

// sır dosyasını oku (başındaki/sonundaki boşluk atılır). warn: izin uyarısı (POSIX'te grup/diğer okunabiliyorsa). false: err
bool readSecretFile(const std::string& path, std::string& secret, std::string& warn, std::string& err);
std::string deriveClusterToken(const std::string& secret, const std::string& jobId);
// yeni sır dosyası üret (64 onaltılık karakter, POSIX'te izin 0600; dosya zaten varsa dokunmaz)
bool writeSecretFile(const std::string& path, std::string& err);

struct ClusterInfo {
    std::string scheduler;             // slurm | pbs | env
    std::string jobId;
    std::vector<std::string> hosts;    // tekil düğümler (sıralı)
    bool multiNode = false;
};

// cli.opt'u (rank, size, master, bind, advertise, token) doldurur; açıkça verilen --rank/--size/--master/--token/--bind korunur.
// getenv yerine 'env' sağlanırsa (test) oradan okunur. false: err (Türkçe, kullanıcıya gösterilir).
bool configureCluster(TcpCli& cli, std::string& err, ClusterInfo* info = nullptr,
                      const std::function<const char*(const char*)>& env = nullptr);

// İletişim öz denetimi: barrier, rank sıralı allreduce (bit düzeyinde), broadcast, halka (1 MiB) + gecikme; rank 0 rapor basar. Hata: Error.
void clusterCommCheck(Comm& c);

// Küme kipi giriş noktası: configureCluster + Comm kur + (--comm-check) + seri çözücü rank 0'da, diğerleri bekler.
// serial(args): rank 0'da çalışan seri çözücü (argv[0] + cli.rest). Dönüş: çıkış kodu (kExit* ya da serial kodu).
int runClusterMain(TcpCli& cli, const char* argv0, const std::function<int(int, char**)>& serial);

}  // namespace oscar
