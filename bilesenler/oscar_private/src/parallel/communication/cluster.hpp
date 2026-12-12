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
// İP-8b7: çözüm DAĞITIKTIR: her rank <vaka kökü>/processor<rank>'ı okur (önce --decompose), body tüm rank'larda koşar.
//
// İP-8m: MPI kipi `oscar_private vaka.json --comm mpi [--comm-check]` (yalnız -DOSCAR_WITH_MPI derlemesi: derle_mpi.sh).
// Rank/size MPI'dan (srun --mpi=pmix | mpirun) gelir; sır dosyası/port gerekmez (MPI kendi taşımasını kurar: UCX/InfiniBand).
// Varsayılan (MPI'sız) ikilide `--comm mpi` açıklayıcı HATA + çıkış 2 verir; diğer tüm davranış değişmez.
#pragma once

#include <functional>
#include <string>
#include <vector>

#include "parallel/communication/launcher.hpp"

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

// İletişim öz denetimi: barrier, allreduce (binomial ağaç referansıyla bit düzeyinde; karışık Sum/Max/Min; long long), broadcast,
// halka (1 MiB) + gecikme; rank 0 rapor basar. Hata: Error. Native politikada (--reduce mpi) ağaçla farklılık hata değil, BİLGİ satırıdır.
void clusterCommCheck(Comm& c);

// İP-8b7: küme kipi gövdesi. TÜM rank'larda (toplu) çağrılır: args = argv[0] + tanınmayan argümanlar (vaka dosyası, ...).
// Dönüş: çıkış kodu; rank 0'ınki tüm rank'lara yayınlanır. İstisna: TCP'de iptal yayılımı (kExitError/kExitAborted), MPI'da MPI_Abort.
using ClusterBody = std::function<int(Comm&, const std::vector<std::string>& args)>;

// Yalnız rank 0'da fn'i çalıştırır, diğer rank'lar bitişi bekler (MPI'da CPU yakmadan); fn'in kodu tüm rank'lara yayınlanır. TOPLU.
// (--check / --check-mesh / --write-mesh gibi seri işlemler için.)
int runOnRankZero(Comm& c, const std::function<int()>& fn);

// Küme kipi giriş noktası: configureCluster + Comm kur + (--comm-check) + body (tüm rank'larda; dağıtık çözüm).
int runClusterMain(TcpCli& cli, const char* argv0, const ClusterBody& body);

// İP-8m: MPI küme kipi giriş noktası (argv içinde `--comm mpi` bulunduğunda main çağırır). Tanınan: --comm mpi, --comm-check,
// --reduce tree|mpi (İP-8k1; mpi = yerel MPI toplu işlemleri, Native politika, bit-aynılık garantisi yok);
// TCP'ye özgü bayraklar (--secret-file, --port, --scheduler, --rank, ...) kullanım hatasıdır. Diğer argümanlar body'ye gider.
// Dönüş: çıkış kodu (kExit* ya da body kodu; tüm rank'larda aynı). OSCAR_WITH_MPI yoksa: HATA + kExitUsage.
int runMpiClusterMain(int argc, char** argv, const ClusterBody& body);

}  // namespace oscar
