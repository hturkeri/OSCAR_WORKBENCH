// OSCAR Private — İP-8m: MPI arka ucu. Ayrıntı ve sözleşme: comm_mpi.hpp
// Varsayılan derlemede (OSCAR_WITH_MPI tanımsız) bu çeviri birimi BOŞTUR.
#ifdef OSCAR_WITH_MPI

// C++ bağlamalarını (OpenMPI mpicxx.h / MPICH mpicxx.h; MPI-3'te kaldırıldı) yükleme: yalnız C API kullanılır.
#ifndef OMPI_SKIP_MPICXX
#define OMPI_SKIP_MPICXX 1
#endif
#ifndef MPICH_SKIP_MPICXX
#define MPICH_SKIP_MPICXX 1
#endif
#include <mpi.h>

#include "parallel/communication/comm_mpi.hpp"

#include <algorithm>
#include <chrono>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace oscar {

namespace {

char gZero = 0;   // 0 baytlık iletiler için geçerli tampon adresi

std::string mpiErrorString(int rc) {
    char buf[MPI_MAX_ERROR_STRING];
    int len = 0;
    if (MPI_Error_string(rc, buf, &len) != MPI_SUCCESS) return "MPI hata kodu " + std::to_string(rc);
    return std::string(buf, static_cast<std::size_t>(len));
}

double nowSec() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

MPI_Op toMpiOp(ReduceOp op) {
    return op == ReduceOp::Sum ? MPI_SUM : (op == ReduceOp::Max ? MPI_MAX : MPI_MIN);
}

}  // namespace

struct MpiComm::Impl {
    struct Buf {
        std::unique_ptr<char[]> data;
        std::size_t bytes = 0;
        MPI_Datatype type = MPI_DATATYPE_NULL;   // türetilmiş (büyük ileti) tür; gönderim bitince serbest
    };
    MPI_Comm comm = MPI_COMM_NULL;
    std::vector<MPI_Request> reqs;   // reqs[i] <-> bufs[i]
    std::vector<Buf> bufs;
    std::vector<int> idx;            // MPI_Testsome çıktı dizini (yeniden kullanılır)
    unsigned long long pendingBytes = 0;
};

void MpiComm::check(int rc, const char* what) {
    if (rc != MPI_SUCCESS) throw Error(std::string("MPI ") + what + ": " + mpiErrorString(rc));
}

std::string MpiComm::libraryVersion() {
    char buf[MPI_MAX_LIBRARY_VERSION_STRING];
    int len = 0;
    if (MPI_Get_library_version(buf, &len) != MPI_SUCCESS) return "?";
    std::string s(buf, static_cast<std::size_t>(len));
    const std::size_t nl = s.find_first_of("\r\n");
    if (nl != std::string::npos) s.resize(nl);
    while (!s.empty() && (s.back() == ' ' || s.back() == ',' || s.back() == '\0')) s.pop_back();
    return s;
}

// ------------------------------------------------------------------------------------------------ büyük ileti türü
// bytes = q*block + r  ->  struct{ q x contiguous(block), r x MPI_BYTE }; tür imzası 'bytes' adet MPI_BYTE (alıcı/gönderen eşleşir)
static MPI_Datatype makeBigType(std::size_t bytes, std::size_t block) {
    const std::size_t q = bytes / block, r = bytes % block;
    if (q > static_cast<std::size_t>(INT_MAX)) throw Error("MPI: ileti türetilmiş tür için çok büyük");
    MPI_Datatype blk = MPI_DATATYPE_NULL, vec = MPI_DATATYPE_NULL, st = MPI_DATATYPE_NULL;
    MpiComm::check(MPI_Type_contiguous(static_cast<int>(block), MPI_BYTE, &blk), "Type_contiguous(blok)");
    MpiComm::check(MPI_Type_contiguous(static_cast<int>(q), blk, &vec), "Type_contiguous(q)");
    int lens[2] = {1, static_cast<int>(r)};
    MPI_Aint disp[2] = {0, static_cast<MPI_Aint>(q * block)};
    MPI_Datatype types[2] = {vec, MPI_BYTE};
    MpiComm::check(MPI_Type_create_struct(r ? 2 : 1, lens, disp, types, &st), "Type_create_struct");
    MpiComm::check(MPI_Type_commit(&st), "Type_commit");
    MPI_Type_free(&vec);
    MPI_Type_free(&blk);
    return st;
}

// ------------------------------------------------------------------------------------------------ kurulum / kapanış
MpiComm::MpiComm(int* argc, char*** argv, const MpiOptions& opt) : impl_(new Impl), opt_(opt) {
    owner_ = std::this_thread::get_id();
    setCollectivePolicy(opt_.collectives);
    int inited = 0;
    check(MPI_Initialized(&inited), "Initialized");
    if (!inited) {
        const int rc = MPI_Init_thread(argc, argv, MPI_THREAD_FUNNELED, &provided_);
        if (rc != MPI_SUCCESS) throw Error("MPI_Init_thread başarısız: " + mpiErrorString(rc));
        ownsInit_ = true;
    } else {
        check(MPI_Query_thread(&provided_), "Query_thread");
    }
    // tüm MPI hataları dönüş kodu olarak gelsin -> Error (varsayılan MPI_ERRORS_ARE_FATAL süreci sessizce öldürür)
    check(MPI_Comm_set_errhandler(MPI_COMM_WORLD, MPI_ERRORS_RETURN), "Comm_set_errhandler(WORLD)");
    check(MPI_Comm_set_errhandler(MPI_COMM_SELF, MPI_ERRORS_RETURN), "Comm_set_errhandler(SELF)");
    if (provided_ < MPI_THREAD_FUNNELED)
        throw Error("MPI kitaplığı MPI_THREAD_FUNNELED düzeyini sağlamıyor (sağlanan " + std::to_string(provided_) + ")");
    check(MPI_Comm_dup(MPI_COMM_WORLD, &impl_->comm), "Comm_dup");
    check(MPI_Comm_set_errhandler(impl_->comm, MPI_ERRORS_RETURN), "Comm_set_errhandler(dup)");
    check(MPI_Comm_rank(impl_->comm, &rank_), "Comm_rank");
    check(MPI_Comm_size(impl_->comm, &size_), "Comm_size");
    {
        void* v = nullptr;
        int flag = 0;
        check(MPI_Comm_get_attr(MPI_COMM_WORLD, MPI_TAG_UB, &v, &flag), "Comm_get_attr(TAG_UB)");
        tagUb_ = (flag && v) ? *static_cast<int*>(v) : 32767;
    }
    if (maxUserTag() < 7501)
        throw Error("MPI_TAG_UB (" + std::to_string(tagUb_) + ") OSCAR etiketleri için yetersiz (en az 7505 gerekli)");
    bigThreshold_ = opt_.bigThresholdBytes ? opt_.bigThresholdBytes : static_cast<std::size_t>(INT_MAX);
    bigBlock_ = opt_.bigBlockBytes ? opt_.bigBlockBytes : (std::size_t(1) << 30);
    if (bigThreshold_ > static_cast<std::size_t>(INT_MAX)) bigThreshold_ = static_cast<std::size_t>(INT_MAX);
    if (bigBlock_ > static_cast<std::size_t>(INT_MAX)) bigBlock_ = std::size_t(1) << 30;
    if (opt_.recvTimeoutSec <= 0) {
        if (const char* e = std::getenv("OSCAR_MPI_RECV_TIMEOUT")) opt_.recvTimeoutSec = std::atof(e);
    }
    const char* all = std::getenv("OSCAR_MPI_ALL_STDOUT");
    if (rank_ != 0 && opt_.silenceNonRootStdout && !(all && all[0] == '1')) {
        std::fflush(stdout);
#ifdef _WIN32
        if (!std::freopen("NUL", "w", stdout)) std::fprintf(stderr, "[rank %d] UYARI: stdout susturulamadı\n", rank_);
#else
        if (!std::freopen("/dev/null", "w", stdout)) std::fprintf(stderr, "[rank %d] UYARI: stdout susturulamadı\n", rank_);
#endif
    }
}

MpiComm::~MpiComm() {
    try {
        finalize();
    } catch (const std::exception& e) {
        std::fprintf(stderr, "[rank %d] MPI kapanış hatası: %s\n", rank_, e.what());
    }
}

void MpiComm::finalize() {
    if (finalized_) return;
    finalized_ = true;
    int fin = 0;
    MPI_Finalized(&fin);
    if (fin) return;
    // bekleyen tamponlu gönderimleri tamamla (alıcı almadıysa sonsuz beklememek için süre sınırı)
    const double t0 = nowSec();
    while (!impl_->reqs.empty()) {
        progress(true);
        if (impl_->reqs.empty()) break;
        if (opt_.finalizeTimeoutSec > 0 && nowSec() - t0 > opt_.finalizeTimeoutSec) {
            abort(std::to_string(impl_->reqs.size()) + " gönderim " + std::to_string(opt_.finalizeTimeoutSec) +
                  " s içinde tamamlanmadı (alıcı almadı?)");
        }
        std::this_thread::sleep_for(std::chrono::microseconds(200));
    }
    if (impl_->comm != MPI_COMM_NULL) {
        MPI_Comm_free(&impl_->comm);
        impl_->comm = MPI_COMM_NULL;
    }
    if (ownsInit_) MPI_Finalize();
}

void MpiComm::abort(const std::string& why) {
    std::fflush(stdout);
    std::fprintf(stderr, "[rank %d] MPI İPTAL (tüm iş sonlandırılıyor): %s\n", rank_, why.c_str());
    std::fflush(stderr);
    int inited = 0, fin = 0;
    MPI_Initialized(&inited);
    if (inited) MPI_Finalized(&fin);
    if (inited && !fin) MPI_Abort(MPI_COMM_WORLD, 1);
    std::_Exit(1);   // MPI_Abort dönmez; dönerse ya da MPI yoksa
}

// ------------------------------------------------------------------------------------------------ yardımcılar
void MpiComm::checkThread() const {
    if (std::this_thread::get_id() != owner_)
        throw Error("MPI_THREAD_FUNNELED ihlali: MpiComm yalnız onu kuran iş parçacığından kullanılabilir");
}

void MpiComm::checkPeer(int r, const char* what) const {
    if (finalized_) throw Error(std::string("MPI ") + what + ": iletişim kapatıldı (finalize sonrası)");
    if (r < 0 || r >= size_)
        throw Error(std::string("MPI ") + what + ": geçersiz rank " + std::to_string(r) + " (size " + std::to_string(size_) + ")");
}

int MpiComm::mapTag(int tag) const {
    if (tag < -kTagShift) throw Error("MPI: geçersiz etiket " + std::to_string(tag) + " (kullanıcı etiketleri >= 0; -4..-1 ayrılmış)");
    if (tag > maxUserTag())
        throw Error("MPI: etiket " + std::to_string(tag) + " MPI_TAG_UB sınırını aşıyor (en çok " + std::to_string(maxUserTag()) + ")");
    return tag + kTagShift;
}

std::string MpiComm::threadLevelName() const {
    if (provided_ >= MPI_THREAD_MULTIPLE) return "MULTIPLE";
    if (provided_ >= MPI_THREAD_SERIALIZED) return "SERIALIZED";
    if (provided_ >= MPI_THREAD_FUNNELED) return "FUNNELED";
    return "SINGLE";
}

std::size_t MpiComm::pendingSends() const { return impl_->reqs.size(); }

void* MpiComm::nativeHandle() { return &impl_->comm; }

void MpiComm::progress(bool force) {
    Impl& I = *impl_;
    const std::size_t n = I.reqs.size();
    if (n == 0) return;
    if (!force && n > 64 && n < nextProgressAt_) return;   // büyük havuzda amortize (O(n log n) toplam)
    I.idx.resize(n);
    int outc = 0;
    check(MPI_Testsome(static_cast<int>(n), I.reqs.data(), &outc, I.idx.data(), MPI_STATUSES_IGNORE), "Testsome");
    if (outc != MPI_UNDEFINED && outc > 0) {
        std::size_t w = 0;
        for (std::size_t i = 0; i < n; ++i) {
            if (I.reqs[i] == MPI_REQUEST_NULL) {   // tamamlandı: tamponu ve türü bırak
                I.pendingBytes -= I.bufs[i].bytes;
                if (I.bufs[i].type != MPI_DATATYPE_NULL) MPI_Type_free(&I.bufs[i].type);
                I.bufs[i].data.reset();
                continue;
            }
            if (w != i) {
                I.reqs[w] = I.reqs[i];
                I.bufs[w] = std::move(I.bufs[i]);
            }
            ++w;
        }
        I.reqs.resize(w);
        I.bufs.resize(w);
    }
    nextProgressAt_ = std::max<std::size_t>(64, 2 * I.reqs.size());
}

// ------------------------------------------------------------------------------------------------ noktadan noktaya
void MpiComm::send(int dest, int tag, const void* data, std::size_t bytes) {
    checkThread();
    checkPeer(dest, "send");
    const int mtag = mapTag(tag);
    progress(false);
    Impl& I = *impl_;
    Impl::Buf b;
    b.bytes = bytes;
    if (bytes) {
        b.data.reset(new char[bytes]);   // sahipli kopya: çağıran tamponunu hemen yeniden kullanabilir
        std::memcpy(b.data.get(), data, bytes);
    }
    char* p = bytes ? b.data.get() : &gZero;
    MPI_Request req = MPI_REQUEST_NULL;
    if (bytes <= bigThreshold_) {
        check(MPI_Isend(p, static_cast<int>(bytes), MPI_BYTE, dest, mtag, I.comm, &req), "Isend");
    } else {
        b.type = makeBigType(bytes, bigBlock_);
        const int rc = MPI_Isend(p, 1, b.type, dest, mtag, I.comm, &req);
        if (rc != MPI_SUCCESS) MPI_Type_free(&b.type);
        check(rc, "Isend(büyük)");
        ++stats_.bigSends;
    }
    I.reqs.push_back(req);
    I.bufs.push_back(std::move(b));
    I.pendingBytes += bytes;
    ++stats_.sends;
    stats_.bytesSent += bytes;
    stats_.pendingPeak = std::max(stats_.pendingPeak, I.reqs.size());
    stats_.pendingBytesPeak = std::max(stats_.pendingBytesPeak, I.pendingBytes);
}

std::vector<char> MpiComm::recv(int src, int tag) {
    checkThread();
    checkPeer(src, "recv");
    const int mtag = mapTag(tag);
    progress(false);
    Impl& I = *impl_;
    MPI_Message msg = MPI_MESSAGE_NULL;
    MPI_Status st;
    if (politeWait_ || opt_.recvTimeoutSec > 0) {
        const double t0 = nowSec();
        int flag = 0;
        long sleepUs = 0;
        for (;;) {
            check(MPI_Improbe(src, mtag, I.comm, &flag, &msg, &st), "Improbe");
            if (flag) break;
            progress(false);
            const double el = nowSec() - t0;
            if (opt_.recvTimeoutSec > 0 && el > opt_.recvTimeoutSec)
                throw Error("MPI recv zaman aşımı: rank " + std::to_string(rank_) + " <- " + std::to_string(src) + " etiket " +
                            std::to_string(tag) + ", " + std::to_string(opt_.recvTimeoutSec) + " s (kilitlenme ya da biten rank?)");
            if (politeWait_) {   // artan uyku: 50 us -> 20 ms
                sleepUs = sleepUs ? std::min<long>(sleepUs * 2, 20000) : 50;
                std::this_thread::sleep_for(std::chrono::microseconds(sleepUs));
            } else if (el > 1e-3) {
                std::this_thread::sleep_for(std::chrono::microseconds(100));
            }
        }
    } else {
        check(MPI_Mprobe(src, mtag, I.comm, &msg, &st), "Mprobe");
    }
    MPI_Count cnt = 0;
    check(MPI_Get_elements_x(&st, MPI_BYTE, &cnt), "Get_elements_x");
    if (cnt == MPI_UNDEFINED || cnt < 0) throw Error("MPI recv: ileti boyutu belirlenemedi");
    const std::size_t n = static_cast<std::size_t>(cnt);
    std::vector<char> out(n);
    char* p = n ? out.data() : &gZero;
    if (n <= bigThreshold_) {
        check(MPI_Mrecv(p, static_cast<int>(n), MPI_BYTE, &msg, MPI_STATUS_IGNORE), "Mrecv");
    } else {
        MPI_Datatype t = makeBigType(n, bigBlock_);
        const int rc = MPI_Mrecv(p, 1, t, &msg, MPI_STATUS_IGNORE);
        MPI_Type_free(&t);
        check(rc, "Mrecv(büyük)");
        ++stats_.bigRecvs;
    }
    ++stats_.recvs;
    stats_.bytesRecv += n;
    return out;
}

void MpiComm::barrier() {
    checkThread();
    if (finalized_) throw Error("MPI barrier: iletişim kapatıldı");
    progress(false);
    check(MPI_Barrier(impl_->comm), "Barrier");
}

// ------------------------------------------------------------------------------------------------ yerel toplu işlemler
void MpiComm::nativeAllreduce(double* v, std::size_t n, ReduceOp op) {
    checkThread();
    progress(false);
    for (std::size_t off = 0; off < n;) {
        const std::size_t c = std::min<std::size_t>(n - off, static_cast<std::size_t>(INT_MAX));
        check(MPI_Allreduce(MPI_IN_PLACE, v + off, static_cast<int>(c), MPI_DOUBLE, toMpiOp(op), impl_->comm), "Allreduce");
        off += c;
    }
}

void MpiComm::nativeAllreduceLL(long long* v, std::size_t n, ReduceOp op) {
    checkThread();
    progress(false);
    for (std::size_t off = 0; off < n;) {
        const std::size_t c = std::min<std::size_t>(n - off, static_cast<std::size_t>(INT_MAX));
        check(MPI_Allreduce(MPI_IN_PLACE, v + off, static_cast<int>(c), MPI_LONG_LONG, toMpiOp(op), impl_->comm), "Allreduce(LL)");
        off += c;
    }
}

void MpiComm::nativeBcast(void* data, std::size_t bytes, int root) {
    checkThread();
    checkPeer(root, "Bcast");
    progress(false);
    char* p = static_cast<char*>(data);
    for (std::size_t off = 0; off < bytes;) {
        const std::size_t c = std::min<std::size_t>(bytes - off, static_cast<std::size_t>(INT_MAX));
        check(MPI_Bcast(p + off, static_cast<int>(c), MPI_BYTE, root, impl_->comm), "Bcast");
        off += c;
    }
}

std::vector<std::vector<char>> MpiComm::nativeGatherv(const void* data, std::size_t bytes, int root) {
    checkThread();
    checkPeer(root, "Gatherv");
    progress(false);
    const long long mine = static_cast<long long>(bytes);
    std::vector<long long> counts(rank_ == root ? static_cast<std::size_t>(size_) : 0);
    check(MPI_Gather(&mine, 1, MPI_LONG_LONG, counts.data(), 1, MPI_LONG_LONG, root, impl_->comm), "Gather(boyut)");
    int fits = 1;   // toplam ve her pay int'e sığıyor mu (root karar verir, herkese yayar)
    if (rank_ == root) {
        long long tot = 0;
        for (long long c : counts) tot += c;
        fits = tot <= INT_MAX ? 1 : 0;
    }
    check(MPI_Bcast(&fits, 1, MPI_INT, root, impl_->comm), "Bcast(gatherv)");
    std::vector<std::vector<char>> out;
    const char* src = bytes ? static_cast<const char*>(data) : &gZero;
    if (fits) {
        std::vector<int> cnt, disp;
        std::vector<char> all;
        if (rank_ == root) {
            cnt.resize(static_cast<std::size_t>(size_));
            disp.resize(static_cast<std::size_t>(size_));
            int d = 0;
            for (int r = 0; r < size_; ++r) {
                cnt[static_cast<std::size_t>(r)] = static_cast<int>(counts[static_cast<std::size_t>(r)]);
                disp[static_cast<std::size_t>(r)] = d;
                d += cnt[static_cast<std::size_t>(r)];
            }
            all.resize(static_cast<std::size_t>(d) + 1);
        }
        check(MPI_Gatherv(src, static_cast<int>(bytes), MPI_BYTE, rank_ == root ? all.data() : nullptr, cnt.data(), disp.data(),
                          MPI_BYTE, root, impl_->comm),
              "Gatherv");
        if (rank_ == root) {
            out.resize(static_cast<std::size_t>(size_));
            for (int r = 0; r < size_; ++r) {
                const std::size_t a = static_cast<std::size_t>(disp[static_cast<std::size_t>(r)]);
                out[static_cast<std::size_t>(r)].assign(all.begin() + static_cast<std::ptrdiff_t>(a),
                                                        all.begin() + static_cast<std::ptrdiff_t>(a + static_cast<std::size_t>(cnt[static_cast<std::size_t>(r)])));
            }
        }
    } else {   // > INT_MAX toplam: noktadan noktaya (büyük ileti türü ile)
        if (rank_ == root) {
            out.resize(static_cast<std::size_t>(size_));
            for (int r = 0; r < size_; ++r)
                out[static_cast<std::size_t>(r)] = r == root ? std::vector<char>(src, src + bytes) : recv(r, kTagGather);
        } else {
            send(root, kTagGather, src, bytes);
        }
    }
    return out;
}

bool MpiComm::reduceImpl(double* v, std::size_t n, ReduceOp op) {
    if (collectivePolicy() != CollectivePolicy::Native) return false;
    nativeAllreduce(v, n, op);
    return true;
}

bool MpiComm::reduceImplLL(long long* v, std::size_t n, ReduceOp op) {
    if (collectivePolicy() != CollectivePolicy::Native) return false;
    nativeAllreduceLL(v, n, op);
    return true;
}

bool MpiComm::bcastImpl(void* data, std::size_t bytes, int root) {
    if (collectivePolicy() != CollectivePolicy::Native) return false;
    nativeBcast(data, bytes, root);
    return true;
}

bool MpiComm::gatherImpl(const void* data, std::size_t bytes, int root, std::vector<std::vector<char>>& out) {
    if (collectivePolicy() != CollectivePolicy::Native) return false;
    out = nativeGatherv(data, bytes, root);
    return true;
}

}  // namespace oscar

#endif  // OSCAR_WITH_MPI
