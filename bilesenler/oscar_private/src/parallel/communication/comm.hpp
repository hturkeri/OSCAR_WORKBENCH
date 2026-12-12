// OSCAR Private — İP-8p/İP-8k1: taşıma bağımsız iletişim arayüzü (alan ayrıştırma rank'ları arası).
//
// Model: her rank bir Comm nesnesi görür. Bir arka uç yalnız beş sanal işlevi uygular:
//   rank(), size(), send(), recv(), abort()   (+ isteğe bağlı barrier() ve yerel toplu işlem kancaları)
// Toplu işlemler (allreduce, broadcast, gather, barrier) bu sınıfta send/recv üzerine SABİT BİR BİNOMİAL AĞAÇ ile
// yazılmıştır (İP-8k1); böylece bellek içi (std::thread, comm_thread.cpp), TCP (İP-8c) ve MPI (İP-8m, Portable politika)
// arka uçları aynı P'de BİT DÜZEYİNDE aynı sonucu verir.
//
// Sözleşme:
//  * send TAMPONLUDUR: veri kopyalandıktan sonra döner, alıcıyı beklemez. Bu yüzden "önce tüm gönderimler,
//    sonra tüm alımlar" deseni kilitlenmez.
//  * Aynı (kaynak, etiket) çifti için iletiler FIFO sırayla teslim edilir. Farklı etiketler arası sıra yoktur.
//  * Kullanıcı etiketleri 0..kMaxPortableUserTag (32767-4 = 32763) aralığında olmalıdır; negatif etiketler -4..-1
//    toplu işlemlere ayrılmıştır (MPI arka ucu etiketleri +4 kaydırır; MPI standardı yalnız MPI_TAG_UB >= 32767 garanti eder).
//  * Toplu işlemler tüm rank'larca AYNI sırada ve AYNI argüman boyutlarıyla çağrılmalıdır (MPI kuralı).
//  * BİNOMİAL AĞAÇ (göreli rank q = (rank - kök + P) mod P; kök q = 0):
//      ebeveyn(q) = q'nun en düşük 1 biti silinmiş hali (q > 0)
//      çocuklar(q) = q + 2^k  (2^k < enDüşükBit(q); q = 0 için 2^k < P), q + 2^k < P, ARTAN sırada
//    Derinlik ceil(log2 P). İndirgeme kök 0'a doğru yapılır, sonuç aynı ağaçtan aşağı yayınlanır.
//    BİRLEŞTİRME SIRASI SABİT: acc = kendi değer; sonra her çocuğun alt ağaç sonucu artan rank sırasıyla:
//      acc = op(acc, alt(q+1)); acc = op(acc, alt(q+2)); acc = op(acc, alt(q+4)); ...
//    Örn. P=4: (v0+v1)+(v2+v3); P=8: ((v0+v1)+(v2+v3))+((v4+v5)+(v6+v7)).  P<=3'te eski rank 0 yıldızıyla (sıralı
//    toplam) bit düzeyinde aynıdır; P>=4'te toplama sırası değişir. referenceReduce() bu sırayı seri olarak taklit eder.
//  * Sonuç her rank'ta ve her tekrarda bit düzeyinde aynıdır (thread/ağ zamanlamasından bağımsız).
//  * Politika: CollectivePolicy::Portable (varsayılan) = ağaç yolu, deterministik. Native = arka ucun yerel toplu
//    işlemleri (reduceImpl/bcastImpl/gatherImpl kancaları; örn. MPI_Allreduce) — YALNIZ açıkça istenince
//    (setCollectivePolicy(Native), oscar_private --reduce mpi); tekrar edilebilir olabilir ama ağaçla bit-aynı garanti
//    edilmez (docs/SOZLESME.md D4). Kancası olmayan arka uçta Native de ağaç yoludur.
//  * Bir rank işini normal bitirince (fn döner) artık ileti göndermeyecektir: onu bekleyen (kuyruğu boş) recv sonsuza dek
//    beklemez; Error fırlatır ve tüm rank'lar iptal edilir (İP-8c; TCP arka ucunda BYE ile aynı anlambilim).
//  * Bir rank'ta istisna oluşursa arka uç abort() ile tüm rank'ları uyandırır; bekleyen/gelecek iletişim
//    çağrıları CommAborted fırlatır. Böylece hiçbir rank sonsuza dek beklemez.
#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <functional>
#include <memory>
#include <string>
#include <type_traits>
#include <vector>

#include "core/core.hpp"

namespace oscar {

// Başka bir rank'ın hatası nedeniyle iletişimin iptal edildiğini bildirir (ikincil hata).
class CommAborted : public Error {
public:
    using Error::Error;
};

// İndirgeme işlemi (allreduce). Max/Min: acc = acc < x ? x : acc / acc = x < acc ? x : acc (NaN davranışı bu ifadeyle sabit).
enum class ReduceOp { Sum, Max, Min };
// Toplu işlem politikası: Portable = binomial ağaç (deterministik, tüm arka uçlarda aynı bitler; varsayılan),
// Native = arka ucun yerel toplu işlemleri (kancalar; garanti yok, bkz. D4).
enum class CollectivePolicy { Portable, Native };

class Comm {
public:
    virtual ~Comm() = default;

    // ---- arka ucun uygulayacağı çekirdek -------------------------------------------------------
    virtual int rank() const = 0;
    virtual int size() const = 0;
    // tamponlu gönderim (bloklamaz)
    virtual void send(int dest, int tag, const void* data, std::size_t bytes) = 0;
    // bloklayan alım: (src, tag) kuyruğundaki ilk ileti (boyut serbest)
    virtual std::vector<char> recv(int src, int tag) = 0;
    // tüm rank'ları iptal et (bekleyenler CommAborted alır). Tekrar çağrılması zararsızdır.
    virtual void abort(const std::string& why) = 0;
    // varsayılan: ileti tabanlı binomial ağaç (yukarı boş ileti topla, aşağı sal); veri üretmez
    virtual void barrier() {
        const int P = size();
        if (P == 1) return;
        const int q = rank();
        for (int c : treeChildren(q, P)) recv(c, kTagBarrier);
        if (q != 0) {
            send(treeParent(q), kTagBarrier, nullptr, 0);
            recv(treeParent(q), kTagBarrier);
        }
        const std::vector<int> ch = treeChildren(q, P);
        for (std::size_t k = ch.size(); k-- > 0;) send(ch[k], kTagBarrier, nullptr, 0);
    }

    // ---- isteğe bağlı yerel toplu işlem kancaları (varsayılan false -> ağaç yolu) ------------------
    // Yalnız policy == Native iken çağrılır. true: işlem yerel olarak YAPILDI (sonuç v/data/out'ta); false: ağaç yolunu kullan.
    // Bir kanca, aynı politika altında tüm rank'larda aynı yanıtı vermelidir (karar yerel duruma bağlı olmamalı).
    virtual bool reduceImpl(double* /*v*/, std::size_t /*n*/, ReduceOp /*op*/) { return false; }
    virtual bool reduceImplLL(long long* /*v*/, std::size_t /*n*/, ReduceOp /*op*/) { return false; }
    virtual bool bcastImpl(void* /*data*/, std::size_t /*bytes*/, int /*root*/) { return false; }
    // root'ta out = rank başına bir bayt vektörü (P eleman), diğerlerinde boş
    virtual bool gatherImpl(const void* /*data*/, std::size_t /*bytes*/, int /*root*/, std::vector<std::vector<char>>& /*out*/) {
        return false;
    }
    // arka ucun Native politikada gerçekten farklı (yerel) bir yolu var mı
    virtual bool hasNativeCollectives() const { return false; }

    void setCollectivePolicy(CollectivePolicy p) { policy_ = p; }
    CollectivePolicy collectivePolicy() const { return policy_; }
    // true: toplu işlemler binomial ağaç yolundan geçer (D1/D2 garantileri geçerli)
    bool collectivesDeterministic() const { return policy_ == CollectivePolicy::Portable || !hasNativeCollectives(); }

    // ---- yardımcılar --------------------------------------------------------------------------
    // tam boyutlu alım: gelen ileti boyutu 'bytes' değilse Error
    void recvInto(int src, int tag, void* data, std::size_t bytes) {
        std::vector<char> b = recv(src, tag);
        if (b.size() != bytes)
            throw Error("iletişim: rank " + std::to_string(rank()) + " <- " + std::to_string(src) + " etiket " +
                        std::to_string(tag) + ": beklenen " + std::to_string(bytes) + " bayt, gelen " +
                        std::to_string(b.size()));
        if (bytes) std::memcpy(data, b.data(), bytes);
    }
    template <class T>
    void sendVec(int dest, int tag, const std::vector<T>& v) {
        static_assert(std::is_trivially_copyable<T>::value, "sendVec: T bitwise kopyalanabilir olmalı");
        send(dest, tag, v.data(), v.size() * sizeof(T));
    }
    template <class T>
    std::vector<T> recvVec(int src, int tag) {
        static_assert(std::is_trivially_copyable<T>::value, "recvVec: T bitwise kopyalanabilir olmalı");
        std::vector<char> b = recv(src, tag);
        if (b.size() % sizeof(T)) throw Error("iletişim: recvVec boyutu tür boyutunun katı değil");
        std::vector<T> v(b.size() / sizeof(T));
        if (!b.empty()) std::memcpy(v.data(), b.data(), b.size());
        return v;
    }

    // ---- binomial ağaç (göreli rank q üzerinde; kök q = 0) ----------------------------------------
    static int treeLowBit(int q) { return q & -q; }
    static int treeParent(int q) { return q - treeLowBit(q); }   // q > 0
    // artan sırada çocuklar
    static std::vector<int> treeChildren(int q, int P) {
        std::vector<int> ch;
        const long long lim = q == 0 ? static_cast<long long>(P) : static_cast<long long>(treeLowBit(q));
        for (long long m = 1; m < lim && q + m < P; m <<= 1) ch.push_back(q + static_cast<int>(m));
        return ch;
    }
    static int treeDepth(int P) {
        int d = 0;
        while ((1LL << d) < static_cast<long long>(P)) ++d;
        return d;
    }

    // ---- toplu işlemler (taşıma bağımsız, deterministik) ---------------------------------------
    // eleman bazında indirgeme + yayın; ağaç sırası -> her rank'ta ve her tekrarda aynı bitler
    void allreduce(std::vector<double>& v, ReduceOp op) { allreduceCore(v.data(), v.size(), nullptr, op); }
    // karışık işlemler TEK çağrıda: ops[i], v[i]'nin işlemidir (ops.size() == v.size() olmalı)
    void allreduce(std::vector<double>& v, const std::vector<ReduceOp>& ops) {
        if (ops.size() != v.size()) throw Error("allreduce: ops boyutu (" + std::to_string(ops.size()) + ") v boyutundan (" +
                                                std::to_string(v.size()) + ") farklı");
        allreduceCore(v.data(), v.size(), ops.data(), ReduceOp::Sum);
    }
    void allreduceSum(std::vector<double>& v) { allreduce(v, ReduceOp::Sum); }
    void allreduceMax(std::vector<double>& v) { allreduce(v, ReduceOp::Max); }
    void allreduceMin(std::vector<double>& v) { allreduce(v, ReduceOp::Min); }
    double allreduceSum(double x) { allreduceCore(&x, 1, nullptr, ReduceOp::Sum); return x; }
    double allreduceMax(double x) { allreduceCore(&x, 1, nullptr, ReduceOp::Max); return x; }
    double allreduceMin(double x) { allreduceCore(&x, 1, nullptr, ReduceOp::Min); return x; }
    // tamsayı indirgemeler (toplam taşma dışında sıradan bağımsız; yine de aynı ağaç)
    void allreduce(std::vector<long long>& v, ReduceOp op) { allreduceCoreLL(v.data(), v.size(), op); }
    long long allreduceSum(long long x) { allreduceCoreLL(&x, 1, ReduceOp::Sum); return x; }
    long long allreduceMax(long long x) { allreduceCoreLL(&x, 1, ReduceOp::Max); return x; }
    long long allreduceMin(long long x) { allreduceCoreLL(&x, 1, ReduceOp::Min); return x; }

    // Referans (seri): perRank[r] = rank r'nin vektörü; ağacın birleştirme sırasını aynen taklit eder.
    // Aynı P'de allreduce(..., op) sonucu bununla BİT DÜZEYİNDE aynıdır (Portable politika). Testler bununla karşılaştırır.
    static std::vector<double> referenceReduce(const std::vector<std::vector<double>>& perRank, ReduceOp op) {
        const int P = static_cast<int>(perRank.size());
        if (P == 0) return {};
        const std::size_t n = perRank[0].size();
        for (const auto& x : perRank)
            if (x.size() != n) throw Error("referenceReduce: rank vektör boyutları farklı");
        return refSub(perRank, 0, P, n, op);
    }
    static double referenceReduce(const std::vector<double>& perRankScalar, ReduceOp op) {
        std::vector<std::vector<double>> v;
        v.reserve(perRankScalar.size());
        for (double x : perRankScalar) v.push_back({x});
        const std::vector<double> r = referenceReduce(v, op);
        return r.empty() ? 0.0 : r[0];
    }

    // root'taki 'bytes' baytı tüm rank'lara kopyalar (ağaç: kökten aşağı)
    void broadcast(void* data, std::size_t bytes, int root) {
        const int P = size();
        if (P == 1) return;
        checkRoot(root, "broadcast");
        if (useNative() && bcastImpl(data, bytes, root)) return;
        const int q = relRank(rank(), root);
        if (q != 0) recvInto(absRank(treeParent(q), root), kTagBcast, data, bytes);
        const std::vector<int> ch = treeChildren(q, P);
        for (std::size_t k = ch.size(); k-- > 0;) send(absRank(ch[k], root), kTagBcast, data, bytes);   // en büyük alt ağaç önce
    }
    template <class T>
    void broadcastVec(std::vector<T>& v, int root) {
        static_assert(std::is_trivially_copyable<T>::value, "broadcastVec: T bitwise kopyalanabilir olmalı");
        const int P = size();
        if (P == 1) return;
        checkRoot(root, "broadcastVec");
        if (useNative()) {
            unsigned long long n = rank() == root ? static_cast<unsigned long long>(v.size()) : 0ull;
            if (bcastImpl(&n, sizeof(n), root)) {
                if (rank() != root) v.resize(static_cast<std::size_t>(n));
                if (n && !bcastImpl(v.data(), v.size() * sizeof(T), root))
                    throw Error("broadcastVec: yerel kanca tutarsız (boyut yayınlandı, veri yayınlanamadı)");
                return;
            }
        }
        const int q = relRank(rank(), root);
        if (q != 0) v = recvVec<T>(absRank(treeParent(q), root), kTagBcast);
        const std::vector<int> ch = treeChildren(q, P);
        for (std::size_t k = ch.size(); k-- > 0;) sendVec(absRank(ch[k], root), kTagBcast, v);
    }
    // root'ta rank sırasıyla size() elemanlı vektör, diğerlerinde boş vektör
    template <class T>
    std::vector<T> gather(const T& x, int root) {
        static_assert(std::is_trivially_copyable<T>::value, "gather: T bitwise kopyalanabilir olmalı");
        std::vector<std::vector<T>> v = gatherCore<T>(&x, sizeof(T), root);
        std::vector<T> out;
        if (rank() == root) {
            out.resize(v.size());
            for (std::size_t r = 0; r < v.size(); ++r) {
                if (v[r].size() != 1) throw Error("gather: rank " + std::to_string(r) + " beklenmeyen boyut");
                out[r] = v[r][0];
            }
        }
        return out;
    }
    // değişken boyutlu gather: root'ta rank başına bir vektör
    template <class T>
    std::vector<std::vector<T>> gatherVec(const std::vector<T>& x, int root) {
        static_assert(std::is_trivially_copyable<T>::value, "gatherVec: T bitwise kopyalanabilir olmalı");
        return gatherCore<T>(x.data(), x.size() * sizeof(T), root);
    }
    // bayt düzeyinde gather: root'ta rank başına bir bayt vektörü
    std::vector<std::vector<char>> gatherBytes(const void* data, std::size_t bytes, int root) { return gatherCore<char>(data, bytes, root); }

    // ayrılmış (negatif) etiketler
    static constexpr int kTagReduce = -1, kTagBcast = -2, kTagGather = -3, kTagBarrier = -4;
    // taşınabilir kullanıcı etiketi üst sınırı (MPI_TAG_UB >= 32767 standart garantisi - MPI etiket kayması 4)
    static constexpr int kMaxPortableUserTag = 32767 - 4;

private:
    CollectivePolicy policy_ = CollectivePolicy::Portable;

    bool useNative() const { return policy_ == CollectivePolicy::Native; }
    int relRank(int r, int root) const { return (r - root + size()) % size(); }
    int absRank(int q, int root) const { return (q + root) % size(); }
    void checkRoot(int root, const char* what) const {
        if (root < 0 || root >= size())
            throw Error(std::string("iletişim: ") + what + ": geçersiz kök " + std::to_string(root));
    }
    static void appendRecord(std::vector<char>& pack, const char* p, std::size_t n) {
        const std::uint64_t len = n;
        const char* l = reinterpret_cast<const char*>(&len);
        pack.insert(pack.end(), l, l + sizeof(len));
        if (n) pack.insert(pack.end(), p, p + n);
    }
    template <class T>
    static void combine(T& acc, T x, ReduceOp op) {
        if (op == ReduceOp::Sum) acc += x;
        else if (op == ReduceOp::Max) acc = acc < x ? x : acc;
        else acc = x < acc ? x : acc;
    }
    static std::vector<double> refSub(const std::vector<std::vector<double>>& pr, int q, int P, std::size_t n, ReduceOp op) {
        std::vector<double> acc = pr[static_cast<std::size_t>(q)];
        for (int c : treeChildren(q, P)) {
            const std::vector<double> s = refSub(pr, c, P, n, op);
            for (std::size_t i = 0; i < n; ++i) combine(acc[i], s[i], op);
        }
        return acc;
    }
    // ağaç gather: her düğüm alt ağacını [u64 uzunluk][veri]... biçiminde göreli rank sırasıyla paketler; kök doğrudan T'ye açar
    template <class T>
    std::vector<std::vector<T>> gatherCore(const void* data, std::size_t bytes, int root) {
        const int P = size();
        checkRoot(root, "gather");
        std::vector<std::vector<T>> out;
        const char* src = static_cast<const char*>(data);
        auto put = [](std::vector<T>& dst, const char* p, std::size_t n) {
            if (n % sizeof(T)) throw Error("gather: boyut tür boyutunun katı değil");
            dst.resize(n / sizeof(T));
            if (n) std::memcpy(dst.data(), p, n);
        };
        if (P == 1) {
            out.resize(1);
            put(out[0], src, bytes);
            return out;
        }
        if (useNative()) {
            std::vector<std::vector<char>> nb;
            if (gatherImpl(data, bytes, root, nb)) {
                if (rank() == root) {
                    out.resize(nb.size());
                    for (std::size_t r = 0; r < nb.size(); ++r) put(out[r], nb[r].data(), nb[r].size());
                }
                return out;
            }
        }
        const int q = relRank(rank(), root);
        std::vector<char> pack;
        if (q != 0) appendRecord(pack, src, bytes);
        else out.resize(static_cast<std::size_t>(P));
        if (q == 0) put(out[static_cast<std::size_t>(root)], src, bytes);
        for (int c : treeChildren(q, P)) {
            std::vector<char> sub = recv(absRank(c, root), kTagGather);
            if (q != 0) {
                pack.insert(pack.end(), sub.begin(), sub.end());
                continue;
            }
            // kök: çocuğun alt ağacı göreli c .. c+alt_boyut-1 (alt_boyut = min(c'nin en düşük biti, P-c))
            const int span = std::min(treeLowBit(c), P - c);
            std::size_t pos = 0;
            for (int k = c; k < c + span; ++k) {
                std::uint64_t len = 0;
                if (pos + sizeof(len) > sub.size()) throw Error("gather: paket bozuk (başlık)");
                std::memcpy(&len, sub.data() + pos, sizeof(len));
                pos += sizeof(len);
                if (len > sub.size() - pos) throw Error("gather: paket bozuk (uzunluk)");
                put(out[static_cast<std::size_t>(absRank(k, root))], sub.data() + pos, static_cast<std::size_t>(len));
                pos += static_cast<std::size_t>(len);
            }
            if (pos != sub.size()) throw Error("gather: paket bozuk (fazla bayt)");
        }
        if (q != 0) send(absRank(treeParent(q), root), kTagGather, pack.data(), pack.size());
        return out;
    }
    // ağaç indirgeme (kök 0) + aynı ağaçtan yayın
    template <class T>
    void treeAllreduce(T* v, std::size_t n, const ReduceOp* ops, ReduceOp op) {
        const int P = size(), q = rank();
        const std::size_t bytes = n * sizeof(T);
        const std::vector<int> ch = treeChildren(q, P);
        if (!ch.empty()) {
            std::vector<T> tmp(n);
            for (int c : ch) {   // kendi değer + çocuklar artan rank sırasıyla
                recvInto(c, kTagReduce, tmp.data(), bytes);
                for (std::size_t i = 0; i < n; ++i) combine(v[i], tmp[i], ops ? ops[i] : op);
            }
        }
        if (q != 0) {
            send(treeParent(q), kTagReduce, v, bytes);
            recvInto(treeParent(q), kTagReduce, v, bytes);
        }
        for (std::size_t k = ch.size(); k-- > 0;) send(ch[k], kTagReduce, v, bytes);
    }
    void allreduceCore(double* v, std::size_t n, const ReduceOp* ops, ReduceOp op) {
        if (size() == 1) return;
        if (useNative()) {
            if (!ops) {
                if (reduceImpl(v, n, op)) return;
            } else {   // karışık: işlem başına grupla (tüm rank'larda aynı gruplama), her grup bir yerel çağrı
                std::vector<double> g[3];
                for (std::size_t i = 0; i < n; ++i) g[static_cast<int>(ops[i])].push_back(v[i]);
                int nDone = 0, nGroups = 0;
                for (int k = 0; k < 3; ++k) {
                    if (g[k].empty()) continue;
                    ++nGroups;
                    if (reduceImpl(g[k].data(), g[k].size(), static_cast<ReduceOp>(k))) ++nDone;
                    else if (nDone) throw Error("allreduce: yerel kanca tutarsız (bir işlem grubu yapıldı, diğeri yapılamadı)");
                    else break;
                }
                if (nGroups && nDone == nGroups) {
                    std::size_t pos[3] = {0, 0, 0};
                    for (std::size_t i = 0; i < n; ++i) {
                        const int k = static_cast<int>(ops[i]);
                        v[i] = g[k][pos[k]++];
                    }
                    return;
                }
                // ilk grupta false -> hiçbir şey yapılmadı, ağaç yolu (kanca yanıtı tüm rank'larda aynı)
                if (!nGroups) return;
            }
        }
        treeAllreduce(v, n, ops, op);
    }
    void allreduceCoreLL(long long* v, std::size_t n, ReduceOp op) {
        if (size() == 1) return;
        if (useNative() && reduceImplLL(v, n, op)) return;
        treeAllreduce(v, n, nullptr, op);
    }
};

// ------------------------------------------------------------------ bellek içi arka uç (std::thread)
// Kullanım:
//   ThreadWorld world(4);
//   world.run([&](Comm& c) { ... her rank ayrı thread'de ... });
// run() tüm thread'ler bitince döner. Bir rank istisna fırlatırsa: diğer rank'lar CommAborted ile çözülür,
// run() ilk (kök) istisnayı yeniden fırlatır. recvTimeoutSec > 0 ise bu süreyi aşan bekleme kilitlenme
// sayılır: tüm rank'lar iptal edilir ve Error fırlatılır (testlerde güvenlik ağı).
class ThreadWorld {
public:
    explicit ThreadWorld(int nRanks, double recvTimeoutSec = 0.0);
    ~ThreadWorld();
    ThreadWorld(const ThreadWorld&) = delete;
    ThreadWorld& operator=(const ThreadWorld&) = delete;

    int size() const;
    void run(const std::function<void(Comm&)>& fn);
    // son run() sonunda alınmadan kalan ileti sayısı (0 beklenir; tanılama için)
    std::size_t unconsumedMessages() const;
    // test kancası (İP-8c): run() sırasında verilen rank'ın thread'i oluşturulurken std::system_error benzetir (-1: kapalı)
    static void testFailThreadCreationAt(int rank);

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

}  // namespace oscar
