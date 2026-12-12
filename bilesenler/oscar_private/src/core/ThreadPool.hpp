// OSCAR Private — iş parçacığı havuzu (İP-8t).
//
// Kalıcı işçi iş parçacıkları: havuz bir kez kurulur, her paralel bölgede yeniden kullanılır (iş parçacığı açma/kapama
// maliyeti yok). Çağıran iş parçacığı da çalışır (tid 0); n iş parçacıklı havuzda n-1 işçi vardır.
//
//   ThreadPool pool(4);
//   pool.run([&](int tid) { ... });             // fn(tid), tid = 0..size()-1; hepsi bitince döner
//   pool.barrier();                              // run() içinde: tüm iş parçacıkları buraya gelene kadar bekle
//   ThreadPool::block(n, pool.size(), tid, b, e) // [0, n) aralığının tid'e düşen sabit dilimi
//
// BİT AYNILIĞI: havuz yalnız "kim hangi indisi hesaplar" sorusunu değiştirir. forRange sözleşmesine uyan (fn(i) yalnız
// i'ye yazar, indirgeme yok) bir döngünün sonucu iş parçacığı sayısından bağımsızdır. İndirgemeler (toplam, en büyük)
// havuza verilmez; çağıran seri yapar.
//
// Bekleme: işçiler önce kısa süre döner (spin; ardışık küçük bölgelerde gecikme düşük kalsın), sonra koşul değişkeninde
// uyur (çözücü G/Ç yaparken çekirdek yakmasın).
#pragma once

#include <atomic>
#include <condition_variable>
#include <mutex>
#include <thread>
#include <type_traits>
#include <vector>

#include "core/core.hpp"

namespace oscar {

class ThreadPool {
public:
    explicit ThreadPool(int nThreads);   // nThreads >= 1 (1: işçi yok, run() doğrudan çağırır)
    ~ThreadPool();
    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    int size() const { return n_; }

    // fn(tid), tid = 0..size()-1. Çağıran tid 0'ı çalıştırır. İç içe run() yapılmaz.
    template <class Fn>
    void run(Fn&& fn) {
        if (n_ == 1) {
            fn(0);
            return;
        }
        using F = typename std::remove_reference<Fn>::type;
        task_ = [](void* p, int tid) { (*static_cast<F*>(p))(tid); };
        arg_ = const_cast<void*>(static_cast<const void*>(&fn));
        launch();
    }

    // run() içinde çağrılır: tüm iş parçacıkları gelene kadar bekler (yön değiştiren sayaçlı engel).
    void barrier();

    // [0, n) aralığını nt eşit (±1) parçaya böler; parça t = [b, e). Bölme yalnız n ve nt'ye bağlıdır.
    static void block(label n, int nt, int t, label& b, label& e) {
        const label q = n / nt, r = n % nt;
        b = t * q + (t < r ? t : r);
        e = b + q + (t < r ? 1 : 0);
    }

    // Komut satırı / donanım: n <= 0 -> donanım iş parçacığı sayısı
    static int resolve(int n);

private:
    void launch();
    void worker(int tid);

    int n_ = 1;
    std::vector<std::thread> threads_;
    void (*task_)(void*, int) = nullptr;
    void* arg_ = nullptr;

    std::atomic<unsigned> generation_{0};   // her run() bir artırır; işçiler bunu izler
    std::atomic<int> pending_{0};           // bitmemiş işçi sayısı
    std::atomic<bool> stop_{false};
    std::atomic<int> sleepers_{0};
    std::mutex mtx_;
    std::condition_variable cv_;

    // engel
    std::atomic<int> barCount_{0};
    std::atomic<unsigned> barGen_{0};
};

}  // namespace oscar
