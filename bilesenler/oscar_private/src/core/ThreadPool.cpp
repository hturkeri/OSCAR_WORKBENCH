// OSCAR Private — iş parçacığı havuzu (İP-8t). Arayüz ve sözleşme: ThreadPool.hpp.
#include "core/ThreadPool.hpp"

namespace oscar {

namespace {
// kısa bekleme döngüsünde işlemciye "bekliyorum" ipucu (taşınabilir: yield'e düşer)
inline void cpuRelax() {
#if defined(__x86_64__) || defined(__i386__)
    __builtin_ia32_pause();
#else
    std::this_thread::yield();
#endif
}
constexpr int kSpinRounds = 1 << 14;   // uyumadan önce dönme turu (~ onlarca mikrosaniye)
}  // namespace

int ThreadPool::resolve(int n) {
    if (n > 0) return n;
    const unsigned h = std::thread::hardware_concurrency();
    return h ? int(h) : 1;
}

ThreadPool::ThreadPool(int nThreads) : n_(nThreads < 1 ? 1 : nThreads) {
    threads_.reserve(size_t(n_ - 1));
    for (int t = 1; t < n_; ++t) threads_.emplace_back([this, t] { worker(t); });
}

ThreadPool::~ThreadPool() {
    {
        std::lock_guard<std::mutex> lk(mtx_);
        stop_.store(true, std::memory_order_release);
        generation_.fetch_add(1, std::memory_order_acq_rel);
    }
    cv_.notify_all();
    for (auto& th : threads_) th.join();
}

void ThreadPool::launch() {
    pending_.store(n_ - 1, std::memory_order_relaxed);
    {
        // kilit: uyumak üzere olan bir işçi yeni nesli kaçırmasın
        std::lock_guard<std::mutex> lk(mtx_);
        generation_.fetch_add(1, std::memory_order_acq_rel);
    }
    if (sleepers_.load(std::memory_order_acquire) > 0) cv_.notify_all();
    task_(arg_, 0);
    while (pending_.load(std::memory_order_acquire) != 0) cpuRelax();
}

void ThreadPool::worker(int tid) {
    unsigned seen = 0;
    for (;;) {
        unsigned g = generation_.load(std::memory_order_acquire);
        for (int s = 0; g == seen && s < kSpinRounds; ++s) {
            cpuRelax();
            g = generation_.load(std::memory_order_acquire);
        }
        if (g == seen) {
            std::unique_lock<std::mutex> lk(mtx_);
            sleepers_.fetch_add(1, std::memory_order_acq_rel);
            cv_.wait(lk, [&] { return generation_.load(std::memory_order_acquire) != seen; });
            sleepers_.fetch_sub(1, std::memory_order_acq_rel);
            g = generation_.load(std::memory_order_acquire);
        }
        seen = g;
        if (stop_.load(std::memory_order_acquire)) return;
        task_(arg_, tid);
        pending_.fetch_sub(1, std::memory_order_acq_rel);
    }
}

void ThreadPool::barrier() {
    if (n_ == 1) return;
    const unsigned g = barGen_.load(std::memory_order_acquire);
    if (barCount_.fetch_add(1, std::memory_order_acq_rel) == n_ - 1) {
        barCount_.store(0, std::memory_order_relaxed);
        barGen_.fetch_add(1, std::memory_order_acq_rel);
    } else {
        while (barGen_.load(std::memory_order_acquire) == g) cpuRelax();
    }
}

}  // namespace oscar
