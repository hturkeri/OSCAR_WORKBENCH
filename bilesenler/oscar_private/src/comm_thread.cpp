// OSCAR Private — İP-8p: Comm'un bellek içi (std::thread) arka ucu. Ayrıntı: comm.hpp
#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <exception>
#include <map>
#include <mutex>
#include <system_error>
#include <thread>
#include <utility>

#include "comm.hpp"

namespace oscar {

namespace {

struct Mailbox {
    std::mutex m;
    std::condition_variable cv;
    std::map<std::pair<int, int>, std::deque<std::vector<char>>> q;   // (kaynak, etiket) -> FIFO
};

struct Shared {
    int n = 0;
    double timeout = 0;
    std::vector<std::unique_ptr<Mailbox>> box;
    std::unique_ptr<std::atomic<bool>[]> finished;   // rank fn()'yi normal bitirdi (artık ileti göndermeyecek)
    std::atomic<bool> aborted{false};
    std::mutex abortMutex;
    std::string abortWhy;
    int abortRank = -1;

    void abort(int byRank, const std::string& why) {
        {
            std::lock_guard<std::mutex> lk(abortMutex);
            if (abortRank < 0) {
                abortRank = byRank;
                abortWhy = why;
            }
        }
        aborted.store(true);
        // her posta kutusunun kilidini alıp bırakarak kaybolan uyanmayı önle
        for (auto& b : box) {
            { std::lock_guard<std::mutex> lk(b->m); }
            b->cv.notify_all();
        }
    }
    // rank normal bitti: onu bekleyen recv'ler (kuyruk boşsa) uyanıp hata verir; sonsuz bekleme olmaz
    void markFinished(int r) {
        finished[static_cast<std::size_t>(r)].store(true);
        for (auto& b : box) {
            { std::lock_guard<std::mutex> lk(b->m); }
            b->cv.notify_all();
        }
    }
    std::string abortMessage() {
        std::lock_guard<std::mutex> lk(abortMutex);
        return "iletişim iptal edildi (rank " + std::to_string(abortRank) + "): " + abortWhy;
    }
};

class ThreadComm final : public Comm {
public:
    ThreadComm(Shared* s, int r) : sh_(s), r_(r) {}
    int rank() const override { return r_; }
    int size() const override { return sh_->n; }

    void send(int dest, int tag, const void* data, std::size_t bytes) override {
        if (dest < 0 || dest >= sh_->n) throw Error("iletişim: geçersiz hedef rank " + std::to_string(dest));
        if (sh_->aborted.load()) throw CommAborted(sh_->abortMessage());
        std::vector<char> msg(bytes);
        if (bytes) std::memcpy(msg.data(), data, bytes);
        Mailbox& b = *sh_->box[static_cast<std::size_t>(dest)];
        {
            std::lock_guard<std::mutex> lk(b.m);
            b.q[{r_, tag}].push_back(std::move(msg));
        }
        b.cv.notify_all();
    }

    std::vector<char> recv(int src, int tag) override {
        if (src < 0 || src >= sh_->n) throw Error("iletişim: geçersiz kaynak rank " + std::to_string(src));
        Mailbox& b = *sh_->box[static_cast<std::size_t>(r_)];
        std::unique_lock<std::mutex> lk(b.m);
        const auto key = std::make_pair(src, tag);
        auto ready = [&] {
            if (sh_->aborted.load()) return true;
            auto it = b.q.find(key);
            if (it != b.q.end() && !it->second.empty()) return true;
            return src != r_ && sh_->finished[static_cast<std::size_t>(src)].load();   // kaynak bitti: ileti gelmeyecek
        };
        if (sh_->timeout > 0) {
            // Zaman aşımı steady_clock ile ölçülür; bekleme ise system_clock::wait_until ile kısa dilimlerle yapılır.
            // (libstdc++ 11'de steady_clock beklemesi pthread_cond_clockwait kullanır; GCC 11 TSan bunu yakalamaz ve
            //  sahte "double lock"/yarış raporlar. system_clock yolu pthread_cond_timedwait kullanır.)
            const auto deadline = std::chrono::steady_clock::now() + std::chrono::duration_cast<std::chrono::steady_clock::duration>(
                                                                         std::chrono::duration<double>(sh_->timeout));
            bool ok = true;
            while (!ready()) {
                const auto left = deadline - std::chrono::steady_clock::now();
                if (left <= std::chrono::steady_clock::duration::zero()) { ok = false; break; }
                const auto slice = std::min<std::chrono::steady_clock::duration>(left, std::chrono::milliseconds(50));
                b.cv.wait_until(lk, std::chrono::system_clock::now() +
                                        std::chrono::duration_cast<std::chrono::system_clock::duration>(slice));
            }
            if (!ok) {
                lk.unlock();
                std::string why = "rank " + std::to_string(r_) + " <- " + std::to_string(src) + " etiket " +
                                  std::to_string(tag) + " alımında zaman aşımı (olası kilitlenme)";
                sh_->abort(r_, why);
                throw Error("iletişim: " + why);
            }
        } else {
            b.cv.wait(lk, ready);
        }
        if (sh_->aborted.load()) throw CommAborted(sh_->abortMessage());
        auto it = b.q.find(key);
        if (it == b.q.end() || it->second.empty()) {
            // kaynak rank işini bitirdi ve bu (kaynak, etiket) için ileti kalmadı: kilitlenme -> hata + herkesi uyandır
            lk.unlock();
            std::string why = "rank " + std::to_string(r_) + " <- " + std::to_string(src) + " etiket " + std::to_string(tag) +
                              ": rank " + std::to_string(src) + " işini bitirdi, bu ileti artık gelmeyecek (kilitlenme)";
            sh_->abort(r_, why);
            throw Error("iletişim: " + why);
        }
        std::vector<char> msg = std::move(it->second.front());
        it->second.pop_front();
        if (it->second.empty()) b.q.erase(it);
        return msg;
    }

    void abort(const std::string& why) override { sh_->abort(r_, why); }

private:
    Shared* sh_;
    int r_;
};

}  // namespace

struct ThreadWorld::Impl {
    Shared sh;
    std::size_t unconsumed = 0;
};

ThreadWorld::ThreadWorld(int nRanks, double recvTimeoutSec) : impl_(new Impl) {
    if (nRanks < 1) throw Error("ThreadWorld: rank sayısı >= 1 olmalı");
    impl_->sh.n = nRanks;
    impl_->sh.timeout = recvTimeoutSec;
    for (int r = 0; r < nRanks; ++r) impl_->sh.box.emplace_back(new Mailbox);
    impl_->sh.finished.reset(new std::atomic<bool>[static_cast<std::size_t>(nRanks)]);
    for (int r = 0; r < nRanks; ++r) impl_->sh.finished[static_cast<std::size_t>(r)].store(false);
}

namespace {
std::atomic<int> gFailThreadAt{-1};
}
void ThreadWorld::testFailThreadCreationAt(int rank) { gFailThreadAt.store(rank); }

ThreadWorld::~ThreadWorld() = default;

int ThreadWorld::size() const { return impl_->sh.n; }

std::size_t ThreadWorld::unconsumedMessages() const { return impl_->unconsumed; }

void ThreadWorld::run(const std::function<void(Comm&)>& fn) {
    Shared& sh = impl_->sh;
    // yeniden kullanım için durumu sıfırla
    for (auto& b : sh.box) {
        std::lock_guard<std::mutex> lk(b->m);
        b->q.clear();
    }
    sh.aborted.store(false);
    for (int r = 0; r < sh.n; ++r) sh.finished[static_cast<std::size_t>(r)].store(false);
    {
        std::lock_guard<std::mutex> lk(sh.abortMutex);
        sh.abortRank = -1;
        sh.abortWhy.clear();
    }
    const std::size_t n = static_cast<std::size_t>(sh.n);
    std::vector<std::exception_ptr> primary(n), secondary(n);
    std::vector<std::thread> th;
    th.reserve(n);
    std::string startFailure;
    for (int r = 0; r < sh.n; ++r) {
        try {
            if (gFailThreadAt.load() == r) throw std::system_error(std::make_error_code(std::errc::resource_unavailable_try_again), "test: thread oluşturma hatası");
            th.emplace_back([&, r] {
                ThreadComm comm(&sh, r);
                try {
                    fn(comm);
                    sh.markFinished(r);
                } catch (const CommAborted&) {
                    secondary[static_cast<std::size_t>(r)] = std::current_exception();
                } catch (const std::exception& e) {
                    primary[static_cast<std::size_t>(r)] = std::current_exception();
                    sh.abort(r, e.what());
                } catch (...) {
                    primary[static_cast<std::size_t>(r)] = std::current_exception();
                    sh.abort(r, "bilinmeyen istisna");
                }
            });
        } catch (const std::exception& e) {
            // thread oluşturma ortasında hata (ör. std::system_error): terminate YOK; başlamış rank'ları iptal edip temiz dur
            startFailure = "rank " + std::to_string(r) + " thread'i oluşturulamadı: " + e.what();
            sh.abort(r, startFailure);
            break;
        }
    }
    for (auto& t : th) t.join();
    if (!startFailure.empty()) {
        impl_->unconsumed = 0;
        throw Error("ThreadWorld: " + startFailure);
    }
    impl_->unconsumed = 0;
    for (auto& b : sh.box) {
        std::lock_guard<std::mutex> lk(b->m);
        for (auto& kv : b->q) impl_->unconsumed += kv.second.size();
    }
    // kök hata: iptali tetikleyen rank; yoksa ilk birincil hata; yoksa ilk ikincil hata
    int ar;
    {
        std::lock_guard<std::mutex> lk(sh.abortMutex);
        ar = sh.abortRank;
    }
    if (ar >= 0 && primary[static_cast<std::size_t>(ar)]) std::rethrow_exception(primary[static_cast<std::size_t>(ar)]);
    for (auto& e : primary)
        if (e) std::rethrow_exception(e);
    for (auto& e : secondary)
        if (e) std::rethrow_exception(e);
}

}  // namespace oscar
