// OSCAR Private — İP-8m: isteğe bağlı MPI arka ucu (comm.hpp arayüzünün MPI uygulaması).
//
// DERLEME: yalnız -DOSCAR_WITH_MPI ile (derle_mpi.sh, mpicxx). Varsayılan derlemede (derle.sh, derle_windows.sh) bu başlık
// ve comm_mpi.cpp BOŞTUR: hiçbir MPI başlığı/kitaplığı gerekmez, varsayılan ikili bayt bayt eskisi gibidir.
// MPI, kümenin KENDİ kurulumundan gelir (OpenMPI/MPICH); kaynak ağacında MPI kodu yoktur.
//
// Sözleşme eşlemesi (comm.hpp):
//  * send TAMPONLUDUR: veri sahipli bir tampona kopyalanır, MPI_Isend ile gönderilir, istek havuzunda tutulur; her send/recv
//    çağrısında havuz MPI_Testsome ile ilerletilir ve biten tamponlar serbest bırakılır (havuz > 64 istekte ilerletme
//    amortize edilir: istek sayısı son denetimden bu yana iki katına çıkınca). Böylece "önce tüm gönderimler, sonra alımlar"
//    deseni MPI_Send'in büyük iletide (rendezvous) bloklanması nedeniyle KİLİTLENMEZ.
//  * recv(src, tag): boyutu bilinmeyen ileti MPI_Mprobe + MPI_Get_elements_x + MPI_Mrecv ile alınır (eşleşen ileti tam o
//    iletidir; probe/recv arası yarış yok).
//  * FIFO: aynı (kaynak, etiket) için MPI'nin "non-overtaking" kuralı sırayı korur (tek iletişimci, tek ileti/çağrı).
//  * Etiketler: MPI etiketi = OSCAR etiketi + kTagShift (4). Ayrılmış -4..-1 -> 0..3, kullanıcı t >= 0 -> t+4.
//    Üst sınır MPI_TAG_UB özniteliğinden okunur (standart en az 32767): kullanıcı etiketi <= maxUserTag() olmalı, aksi Error.
//  * Büyük ileti (> INT_MAX bayt): TÜRETİLMİŞ TÜR — q adet B baytlık contiguous blok + r baytlık kalan, tek struct tür,
//    tek MPI iletisi (count = 1). Alıcı boyutu MPI_Get_elements_x (MPI_Count, 64 bit) ile öğrenir, aynı türü kurup alır.
//  * MPI_Init_thread(MPI_THREAD_FUNNELED): MPI çağrıları yalnız MpiComm'u kuran iş parçacığından yapılır (aksi Error).
//    Kendi iletişimcisi: MPI_Comm_dup(MPI_COMM_WORLD); hata işleyicisi MPI_ERRORS_RETURN -> her MPI hatası Error istisnası.
//  * abort(): stderr'e neden + MPI_Abort(MPI_COMM_WORLD, 1). TÜM iş sonlanır (rank'lar CommAborted ile çözülmez; süreçler
//    öldürülür). "Normal biten rank'tan recv -> Error" anlambilimi MPI'de YOKTUR (TCP/ThreadWorld'den farkı): böyle bir recv
//    asılı kalır. Güvenlik ağları: (1) her program sonu toplu işlemle hizalanır, (2) Slurm srun --kill-on-bad-exit=1,
//    (3) isteğe bağlı recvTimeoutSec (OSCAR_MPI_RECV_TIMEOUT) aşılırsa Error -> abort.
//  * Yalnız rank 0 stdout'a yazar: diğer rank'ların stdout'u /dev/null'a yönlendirilir (OSCAR_MPI_ALL_STDOUT=1 ile kapatılır);
//    stderr açık kalır (hata satırları "[rank N]" önekli).
//  * Toplu işlemler (allreduce/broadcast/gather) varsayılan olarak (CollectivePolicy::Portable) comm.hpp'nin TAŞIMA BAĞIMSIZ
//    binomial ağaç send/recv yolundan geçer: aynı P'de ThreadWorld/TCP ile BİT DÜZEYİNDE aynı (İP-8k1, D2). Yerel MPI toplu
//    işlemleri Comm kancalarını geçersiz kılar (reduceImpl/reduceImplLL -> MPI_Allreduce, bcastImpl -> MPI_Bcast,
//    gatherImpl -> MPI_Gather+MPI_Gatherv); YALNIZ politika Native iken (setCollectivePolicy(CollectivePolicy::Native) ya da
//    oscar_private --comm mpi --reduce mpi) kullanılır, aksi halde false döndürüp ağaç yoluna bırakırlar. Native: hızlı, sabit
//    P ve sabit kitaplık ayarında tekrar edilebilir olabilir ama ağaçla bit-aynı GARANTİ EDİLMEZ (D4).
//    barrier() doğrudan MPI_Barrier'dır (veri üretmez, sonuçları etkilemez).
#pragma once

#ifdef OSCAR_WITH_MPI

#include <cstddef>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "parallel/communication/comm.hpp"

namespace oscar {

// İP-8k1: işlem türü ve politika artık comm.hpp'de herkese açık (oscar::ReduceOp, oscar::CollectivePolicy).

struct MpiOptions {
    bool silenceNonRootStdout = true;      // rank != 0: stdout -> /dev/null (OSCAR_MPI_ALL_STDOUT=1 ise yok sayılır)
    double recvTimeoutSec = 0.0;           // > 0: recv bu süreyi aşarsa Error (ortam OSCAR_MPI_RECV_TIMEOUT öncelikli değil; 0 ise okunur)
    double finalizeTimeoutSec = 120.0;     // finalize'da bekleyen gönderimlerin tamamlanması için süre; aşılırsa MPI_Abort
    CollectivePolicy collectives = CollectivePolicy::Portable;   // kurulumda Comm::setCollectivePolicy'ye aktarılır
    // test kancası: bu eşiğin ÜSTÜNDEKİ iletiler türetilmiş tür yolundan (blok = bigBlockBytes) gider. 0: INT_MAX
    std::size_t bigThresholdBytes = 0;
    std::size_t bigBlockBytes = 0;         // 0: 1 GiB
};

struct MpiStats {
    unsigned long long sends = 0, recvs = 0, bigSends = 0, bigRecvs = 0;
    unsigned long long bytesSent = 0, bytesRecv = 0;
    std::size_t pendingPeak = 0;           // havuzda aynı anda bekleyen en çok istek
    unsigned long long pendingBytesPeak = 0;
};

class MpiComm : public Comm {
public:
    // MPI'yi başlatır (başlatılmamışsa; o durumda finalize de bu nesnenin işidir). Hata: Error.
    MpiComm(int* argc, char*** argv, const MpiOptions& opt = MpiOptions());
    ~MpiComm() override;
    MpiComm(const MpiComm&) = delete;
    MpiComm& operator=(const MpiComm&) = delete;

    int rank() const override { return rank_; }
    int size() const override { return size_; }
    void send(int dest, int tag, const void* data, std::size_t bytes) override;
    std::vector<char> recv(int src, int tag) override;
    void abort(const std::string& why) override;
    void barrier() override;

    // bekleyen gönderimleri tamamlar, iletişimciyi serbest bırakır, (sahipse) MPI_Finalize. Tekrar çağrılması zararsız.
    void finalize();

    // ---- yerel MPI toplu işlemleri: Comm kancaları (yalnız politika Native iken true; aksi false -> ağaç yolu) ----
    bool reduceImpl(double* v, std::size_t n, ReduceOp op) override;
    bool reduceImplLL(long long* v, std::size_t n, ReduceOp op) override;
    bool bcastImpl(void* data, std::size_t bytes, int root) override;
    bool gatherImpl(const void* data, std::size_t bytes, int root, std::vector<std::vector<char>>& out) override;
    bool hasNativeCollectives() const override { return true; }
    // politika gözetmeksizin doğrudan MPI (testler ve comm-check bulgusu için)
    void nativeAllreduce(double* v, std::size_t n, ReduceOp op);
    void nativeAllreduceLL(long long* v, std::size_t n, ReduceOp op);
    void nativeBcast(void* data, std::size_t bytes, int root);
    std::vector<std::vector<char>> nativeGatherv(const void* data, std::size_t bytes, int root);

    // true: recv, ileti gelene dek MPI_Improbe + artan uyku ile bekler (CPU'yu boşa yakmaz; uzun seri bölümde boşta
    // bekleyen rank'lar için). false (varsayılan): MPI_Mprobe (en düşük gecikme).
    void setPoliteWait(bool on) { politeWait_ = on; }

    int maxUserTag() const { return tagUb_ - kTagShift; }
    int tagUpperBound() const { return tagUb_; }
    int threadLevel() const { return provided_; }
    std::string threadLevelName() const;   // SINGLE | FUNNELED | SERIALIZED | MULTIPLE
    std::size_t pendingSends() const;      // havuzda bekleyen (tamamlanmamış) gönderim sayısı
    const MpiStats& stats() const { return stats_; }
    static std::string libraryVersion();   // MPI_Get_library_version ilk satırı
    void* nativeHandle();                  // MPI_Comm* (void* olarak; başlık mpi.h'ye bağımlı olmasın)
    // MPI dönüş kodunu denetle: MPI_SUCCESS değilse Error("MPI <what>: <MPI_Error_string>")
    static void check(int rc, const char* what);

    static constexpr int kTagShift = 4;    // -4..-1 ayrılmış etiketler -> MPI 0..3

private:
    struct Impl;                           // MPI_Comm + istek havuzu (mpi.h türleri yalnız .cpp'de)
    void progress(bool force);
    int mapTag(int tag) const;
    void checkThread() const;
    void checkPeer(int r, const char* what) const;

    std::unique_ptr<Impl> impl_;
    MpiOptions opt_;
    MpiStats stats_;
    int rank_ = 0, size_ = 1, tagUb_ = 32767, provided_ = 0;
    bool ownsInit_ = false, finalized_ = false, politeWait_ = false;
    std::size_t nextProgressAt_ = 64;
    std::size_t bigThreshold_ = 0, bigBlock_ = 0;
    std::thread::id owner_;
};

}  // namespace oscar

#endif  // OSCAR_WITH_MPI
