// OSCAR Private — İP-8p: taşıma bağımsız iletişim arayüzü (alan ayrıştırma rank'ları arası).
//
// Model: her rank bir Comm nesnesi görür. Bir arka uç yalnız beş sanal işlevi uygular:
//   rank(), size(), send(), recv(), abort()   (+ isteğe bağlı barrier())
// Toplu işlemler (allreduce, broadcast, gather, barrier) bu sınıfta send/recv üzerine yazılmıştır; böylece
// bellek içi (std::thread, comm_thread.cpp) ve TCP (İP-8c) arka uçları BİT DÜZEYİNDE aynı sonucu verir.
//
// Sözleşme:
//  * send TAMPONLUDUR: veri kopyalandıktan sonra döner, alıcıyı beklemez. Bu yüzden "önce tüm gönderimler,
//    sonra tüm alımlar" deseni kilitlenmez.
//  * Aynı (kaynak, etiket) çifti için iletiler FIFO sırayla teslim edilir. Farklı etiketler arası sıra yoktur.
//  * Kullanıcı etiketleri >= 0 olmalıdır; negatif etiketler toplu işlemlere ayrılmıştır.
//  * Toplu işlemler tüm rank'larca AYNI sırada çağrılmalıdır (MPI kuralı).
//  * allreduceSum deterministiktir: değerler rank 0'da rank sırasıyla (0,1,2,...) toplanır ve yayınlanır;
//    sonuç her rank'ta ve her tekrarda bit düzeyinde aynıdır (thread zamanlamasından bağımsız).
//  * Bir rank işini normal bitirince (fn döner) artık ileti göndermeyecektir: onu bekleyen (kuyruğu boş) recv sonsuza dek
//    beklemez; Error fırlatır ve tüm rank'lar iptal edilir (İP-8c; TCP arka ucunda BYE ile aynı anlambilim).
//  * Bir rank'ta istisna oluşursa arka uç abort() ile tüm rank'ları uyandırır; bekleyen/gelecek iletişim
//    çağrıları CommAborted fırlatır. Böylece hiçbir rank sonsuza dek beklemez.
#pragma once

#include <cstddef>
#include <cstring>
#include <functional>
#include <memory>
#include <string>
#include <type_traits>
#include <vector>

#include "core.hpp"

namespace oscar {

// Başka bir rank'ın hatası nedeniyle iletişimin iptal edildiğini bildirir (ikincil hata).
class CommAborted : public Error {
public:
    using Error::Error;
};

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
    // varsayılan: ileti tabanlı (rank 0'da topla, sonra sal)
    virtual void barrier() {
        if (size() == 1) return;
        if (rank() == 0) {
            for (int r = 1; r < size(); ++r) recv(r, kTagBarrier);
            for (int r = 1; r < size(); ++r) send(r, kTagBarrier, nullptr, 0);
        } else {
            send(0, kTagBarrier, nullptr, 0);
            recv(0, kTagBarrier);
        }
    }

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

    // ---- toplu işlemler (taşıma bağımsız, deterministik) ---------------------------------------
    // eleman bazında toplam; rank sırasıyla toplanır -> her rank'ta aynı bitler
    void allreduceSum(std::vector<double>& v) { reduceBcast(v, Op::Sum); }
    void allreduceMax(std::vector<double>& v) { reduceBcast(v, Op::Max); }
    void allreduceMin(std::vector<double>& v) { reduceBcast(v, Op::Min); }
    double allreduceSum(double x) { std::vector<double> v{x}; reduceBcast(v, Op::Sum); return v[0]; }
    double allreduceMax(double x) { std::vector<double> v{x}; reduceBcast(v, Op::Max); return v[0]; }
    double allreduceMin(double x) { std::vector<double> v{x}; reduceBcast(v, Op::Min); return v[0]; }
    long long allreduceSum(long long x) {
        std::vector<long long> all = gather(x, 0);
        long long s = 0;
        for (long long a : all) s += a;
        broadcast(&s, sizeof(s), 0);
        return s;
    }
    // root'taki 'bytes' baytı tüm rank'lara kopyalar
    void broadcast(void* data, std::size_t bytes, int root) {
        if (size() == 1) return;
        if (rank() == root) {
            for (int r = 0; r < size(); ++r)
                if (r != root) send(r, kTagBcast, data, bytes);
        } else {
            recvInto(root, kTagBcast, data, bytes);
        }
    }
    template <class T>
    void broadcastVec(std::vector<T>& v, int root) {
        static_assert(std::is_trivially_copyable<T>::value, "broadcastVec: T bitwise kopyalanabilir olmalı");
        if (size() == 1) return;
        if (rank() == root) {
            for (int r = 0; r < size(); ++r)
                if (r != root) sendVec(r, kTagBcast, v);
        } else {
            v = recvVec<T>(root, kTagBcast);
        }
    }
    // root'ta rank sırasıyla size() elemanlı vektör, diğerlerinde boş vektör
    template <class T>
    std::vector<T> gather(const T& x, int root) {
        static_assert(std::is_trivially_copyable<T>::value, "gather: T bitwise kopyalanabilir olmalı");
        std::vector<T> out;
        if (rank() == root) {
            out.resize(static_cast<std::size_t>(size()));
            for (int r = 0; r < size(); ++r) {
                if (r == root) out[static_cast<std::size_t>(r)] = x;
                else recvInto(r, kTagGather, &out[static_cast<std::size_t>(r)], sizeof(T));
            }
        } else {
            send(root, kTagGather, &x, sizeof(T));
        }
        return out;
    }
    // değişken boyutlu gather: root'ta rank başına bir vektör
    template <class T>
    std::vector<std::vector<T>> gatherVec(const std::vector<T>& x, int root) {
        std::vector<std::vector<T>> out;
        if (rank() == root) {
            out.resize(static_cast<std::size_t>(size()));
            for (int r = 0; r < size(); ++r)
                out[static_cast<std::size_t>(r)] = (r == root) ? x : recvVec<T>(r, kTagGather);
        } else {
            sendVec(root, kTagGather, x);
        }
        return out;
    }

    // ayrılmış (negatif) etiketler
    static constexpr int kTagReduce = -1, kTagBcast = -2, kTagGather = -3, kTagBarrier = -4;

private:
    enum class Op { Sum, Max, Min };
    void reduceBcast(std::vector<double>& v, Op op) {
        if (size() == 1) return;
        const std::size_t n = v.size();
        if (rank() == 0) {
            std::vector<double> acc = v;   // rank 0 değeriyle başla, 1..P-1 sırayla ekle
            std::vector<double> tmp(n);
            for (int r = 1; r < size(); ++r) {
                recvInto(r, kTagReduce, tmp.data(), n * sizeof(double));
                for (std::size_t i = 0; i < n; ++i) {
                    if (op == Op::Sum) acc[i] += tmp[i];
                    else if (op == Op::Max) acc[i] = acc[i] < tmp[i] ? tmp[i] : acc[i];
                    else acc[i] = tmp[i] < acc[i] ? tmp[i] : acc[i];
                }
            }
            v = acc;
            for (int r = 1; r < size(); ++r) send(r, kTagReduce, v.data(), n * sizeof(double));
        } else {
            send(0, kTagReduce, v.data(), n * sizeof(double));
            recvInto(0, kTagReduce, v.data(), n * sizeof(double));
        }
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
