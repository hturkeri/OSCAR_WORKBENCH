// OSCAR Private — İP-8p/İP-8p1: ağ bölümleyici. Ayrıntı: partition.hpp
//
// Belirlenim (iş parçacığı sayısından bağımsızlık) kuralları:
//  * Paralel işler sabit görev bölümlerine (hücre blokları, parçalar, özyineleme dalları) ayrılır; her görev
//    yalnız kendine ait çıktıya yazar ve görev çıktıları görev sırasıyla birleştirilir. Hangi iş parçacığının
//    hangi görevi aldığı sonucu etkilemez.
//  * Kayan noktalı toplamlar sabit blok sırasıyla yapılır; karşılaştırmalar (anahtar, hücre no) ile tam sıralıdır.
//  * Sınır iyileştirme Jacobi tipidir: aday taşımalar alt tur başındaki anlık görüntüden hesaplanır, kabul
//    hedef parça başına (kazanç azalan, hücre no artan) sırayla yapılır, uygulama seri ve sabit sıradadır.
#include "parallel/decomposition/partition.hpp"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <exception>
#include <iterator>
#include <limits>
#include <memory>
#include <mutex>
#include <numeric>
#include <system_error>
#include <thread>
#include <type_traits>

namespace oscar {

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }

constexpr size_t kBlock = size_t(1) << 15;   // hücre bloğu (paralel görev birimi; sonuç bundan bağımsız)

int resolveThreads(int n) {
    if (n <= 0) {
        const unsigned h = std::thread::hardware_concurrency();
        n = h > 0 ? int(h) : 1;
    }
    return std::max(1, std::min(n, 256));
}

size_t nBlocks(size_t n) { return (n + kBlock - 1) / kBlock; }

// Görevler [0,nTasks) iş parçacıklarına dinamik dağıtılır: f(görev, işçi). İşçi no yalnız geçici çalışma alanı
// seçmek içindir; görev çıktısı işçiden bağımsız olmalıdır. İlk istisna ana iş parçacığında yeniden fırlatılır.
template <class F>
void parallelTasks(int nT, size_t nTasks, const F& f) {
    if (nT <= 1 || nTasks <= 1) {
        for (size_t t = 0; t < nTasks; ++t) f(t, 0);
        return;
    }
    std::atomic<size_t> next{0};
    std::exception_ptr err;
    std::mutex mu;
    auto worker = [&](int wi) {
        try {
            for (;;) {
                const size_t t = next.fetch_add(1);
                if (t >= nTasks) break;
                f(t, wi);
            }
        } catch (...) {
            std::lock_guard<std::mutex> lk(mu);
            if (!err) err = std::current_exception();
            next.store(nTasks);
        }
    };
    const int nw = int(std::min<size_t>(size_t(nT), nTasks));
    std::vector<std::thread> th;
    th.reserve(size_t(nw));
    for (int i = 1; i < nw; ++i) {
        try {
            th.emplace_back(worker, i);
        } catch (const std::system_error&) {
            break;   // iş parçacığı açılamadı: kalanlar mevcut işçilerle yapılır (sonuç aynı)
        }
    }
    worker(0);
    for (auto& t : th) t.join();
    if (err) std::rethrow_exception(err);
}

int workerSlots(int nT, size_t nTasks) { return int(std::max<size_t>(1, std::min<size_t>(size_t(nT), nTasks))); }

// birim ya da dizi ağırlık erişimi
struct Wt {
    const double* p = nullptr;
    double operator()(size_t i) const { return p ? p[i] : 1.0; }
};

Wt makeWt(const std::vector<double>& w, label n) {
    if (w.empty()) return Wt{};
    if (label(w.size()) != n) throw Error("bölümleyici: hücre ağırlığı sayısı hücre sayısından farklı");
    return Wt{w.data()};
}

// sabit blok sıralı toplam (iş parçacığı sayısından bağımsız)
double totalWeight(Wt w, label n, int nT) {
    if (!w.p) return double(n);
    const size_t nb = nBlocks(z(n));
    std::vector<double> part(nb, 0.0);
    parallelTasks(nT, nb, [&](size_t b, int) {
        const size_t e = std::min(z(n), (b + 1) * kBlock);
        double s = 0;
        for (size_t i = b * kBlock; i < e; ++i) s += w.p[i];
        part[b] = s;
    });
    double s = 0;
    for (double v : part) s += v;
    return s;
}

template <class G>
using IdxOf = typename std::decay_t<decltype(std::declval<G>().adj)>::value_type;

template <class G>
inline size_t rowB(const G& g, size_t c) { return static_cast<size_t>(g.xadj[c]); }
template <class G>
inline size_t rowE(const G& g, size_t c) { return static_cast<size_t>(g.xadj[c + 1]); }
template <class G>
inline size_t nbr(const G& g, size_t k) { return static_cast<size_t>(g.adj[k]); }

void checkPart(const std::vector<int>& part, label n, int nParts) {
    if (label(part.size()) != n) throw Error("bölümleyici: parça dizisi boyu hücre sayısından farklı");
    for (int p : part)
        if (p < 0 || p >= nParts) throw Error("bölümleyici: parça numarası aralık dışında");
}

// ------------------------------------------------------------------------------------- kompakt grafik
template <class T>
CompactCellGraph buildCompactImpl(label n, label nI, const T* own, const T* nei, int nThreads) {
    if (n < 0 || n >= (label(1) << 31)) throw Error("bölümleyici: kompakt grafik için hücre sayısı 2^31'den küçük olmalı");
    if (nI < 0) throw Error("bölümleyici: iç yüz sayısı negatif");
    const int nT = resolveThreads(nThreads);
    CompactCellGraph g;
    g.xadj.assign(z(n) + 1, 0);
    std::unique_ptr<std::atomic<std::int32_t>[]> cnt(new std::atomic<std::int32_t>[z(n) + 1]);
    const size_t nbC = nBlocks(z(n)), nbF = nBlocks(z(nI));
    parallelTasks(nT, nbC, [&](size_t b, int) {
        const size_t e = std::min(z(n), (b + 1) * kBlock);
        for (size_t i = b * kBlock; i < e; ++i) cnt[i].store(0, std::memory_order_relaxed);
    });
    std::atomic<bool> bad{false};
    parallelTasks(nT, nbF, [&](size_t b, int) {
        const size_t e = std::min(z(nI), (b + 1) * kBlock);
        for (size_t f = b * kBlock; f < e; ++f) {
            const label o = label(own[f]), q = label(nei[f]);
            if (o < 0 || o >= n || q < 0 || q >= n || o == q) {
                bad.store(true, std::memory_order_relaxed);
                continue;
            }
            cnt[z(o)].fetch_add(1, std::memory_order_relaxed);
            cnt[z(q)].fetch_add(1, std::memory_order_relaxed);
        }
    });
    if (bad.load()) throw Error("bölümleyici: geçersiz iç yüz sahip/komşu indisi");
    for (size_t i = 0; i < z(n); ++i) g.xadj[i + 1] = g.xadj[i] + cnt[i].load(std::memory_order_relaxed);
    g.adj.resize(static_cast<size_t>(g.xadj.back()));
    parallelTasks(nT, nbC, [&](size_t b, int) {
        const size_t e = std::min(z(n), (b + 1) * kBlock);
        for (size_t i = b * kBlock; i < e; ++i) cnt[i].store(0, std::memory_order_relaxed);
    });
    parallelTasks(nT, nbF, [&](size_t b, int) {
        const size_t e = std::min(z(nI), (b + 1) * kBlock);
        for (size_t f = b * kBlock; f < e; ++f) {
            const size_t o = static_cast<size_t>(own[f]), q = static_cast<size_t>(nei[f]);
            const auto ko = cnt[o].fetch_add(1, std::memory_order_relaxed);
            const auto kq = cnt[q].fetch_add(1, std::memory_order_relaxed);
            g.adj[static_cast<size_t>(g.xadj[o]) + static_cast<size_t>(ko)] = static_cast<std::int32_t>(q);
            g.adj[static_cast<size_t>(g.xadj[q]) + static_cast<size_t>(kq)] = static_cast<std::int32_t>(o);
        }
    });
    // satır içi sıralama: doldurma sırası iş parçacıklarına bağlı; sıralı satır kanoniktir
    parallelTasks(nT, nbC, [&](size_t b, int) {
        const size_t e = std::min(z(n), (b + 1) * kBlock);
        for (size_t i = b * kBlock; i < e; ++i)
            std::sort(g.adj.begin() + std::ptrdiff_t(g.xadj[i]), g.adj.begin() + std::ptrdiff_t(g.xadj[i + 1]));
    });
    return g;
}

// -------------------------------------------------------------------------------------------- RCB
// Her düğüm: sınır kutusu -> en uzun eksen -> ağırlıklı seçim (nth_element) ile orantılı ayrım (k1 = n/2,
// hedef = W k1 / n). Tam sıra (koordinat, hücre no) olduğundan iki yanın KÜMESİ tektir; dallar bağımsız
// alt dizilerde çalışır, iş parçacığına verilmeleri sonucu değiştirmez.
template <class Idx>
struct Rcb {
    struct Item {
        double k;
        Idx id;
    };
    const std::vector<Vec3>& c;
    Wt w;
    std::vector<int>& part;
    std::vector<Item> it;
    int spawnDepth = 0;

    Rcb(const std::vector<Vec3>& c_, Wt w_, std::vector<int>& p_) : c(c_), w(w_), part(p_) {}

    static bool less(const Item& a, const Item& b) { return a.k < b.k || (a.k == b.k && a.id < b.id); }

    void select(size_t b, size_t s, size_t e) {
        if (s > b && s < e)
            std::nth_element(it.begin() + std::ptrdiff_t(b), it.begin() + std::ptrdiff_t(s), it.begin() + std::ptrdiff_t(e), less);
    }

    void node(size_t b, size_t e, int nP, int first, int depth) {
        if (nP == 1) {
            for (size_t i = b; i < e; ++i) part[static_cast<size_t>(it[i].id)] = first;
            return;
        }
        Vec3 lo(GREAT, GREAT, GREAT), hi(-GREAT, -GREAT, -GREAT);
        double W = 0;
        for (size_t i = b; i < e; ++i) {
            const size_t id = static_cast<size_t>(it[i].id);
            const Vec3& p = c[id];
            lo.x = std::min(lo.x, p.x); hi.x = std::max(hi.x, p.x);
            lo.y = std::min(lo.y, p.y); hi.y = std::max(hi.y, p.y);
            lo.z = std::min(lo.z, p.z); hi.z = std::max(hi.z, p.z);
            if (w.p) W += w.p[id];
        }
        if (!w.p) W = double(e - b);
        int axis = 0;
        for (int d = 1; d < 3; ++d)
            if (hi[d] - lo[d] > hi[axis] - lo[axis]) axis = d;
        for (size_t i = b; i < e; ++i) it[i].k = c[static_cast<size_t>(it[i].id)][axis];
        const int k1 = nP / 2, k2 = nP - k1;
        const double target = W * double(k1) / double(nP);
        const size_t sMin = b + size_t(k1), sMax = e - size_t(k2);
        size_t s;
        if (!w.p) {
            // birim ağırlık: |önek - hedef| en küçük, eşitlikte küçük önek (eski sıralamalı taramayla aynı küme)
            const double a = std::floor(target);
            const double ea = std::fabs(a - target), eb = std::fabs(a + 1.0 - target);
            s = b + static_cast<size_t>(a) + (ea <= eb ? 0 : 1);
            s = std::min(std::max(s, sMin), sMax);
            select(b, s, e);
        } else {
            // ağırlıklı seçim: değişmez acc(lo) < hedef <= acc(hi); aralık her adımda yarıya iner (beklenen O(n))
            size_t lo2 = b, hi2 = e;
            double acc = 0;
            while (hi2 - lo2 > 32) {
                const size_t mid = lo2 + (hi2 - lo2) / 2;
                select(lo2, mid, hi2);
                double wl = 0;
                for (size_t i = lo2; i < mid; ++i) wl += w.p[static_cast<size_t>(it[i].id)];
                if (acc + wl >= target) hi2 = mid;
                else { acc += wl; lo2 = mid; }
            }
            std::sort(it.begin() + std::ptrdiff_t(lo2), it.begin() + std::ptrdiff_t(hi2), less);
            s = lo2;
            double bestErr = std::fabs(acc - target);
            for (size_t i = lo2; i < hi2; ++i) {
                acc += w.p[static_cast<size_t>(it[i].id)];
                const double err = std::fabs(acc - target);
                if (err < bestErr) { bestErr = err; s = i + 1; }
            }
            if (s < sMin || s > sMax) {
                s = std::min(std::max(s, sMin), sMax);
                select(b, s, e);
            }
        }
        if (depth < spawnDepth && e - b > 20000) {
            std::exception_ptr err;
            std::thread th;
            bool spawned = false;
            try {
                th = std::thread([&, b, s, k1, first, depth]() {
                    try { node(b, s, k1, first, depth + 1); } catch (...) { err = std::current_exception(); }
                });
                spawned = true;
            } catch (const std::system_error&) {
                spawned = false;
            }
            if (!spawned) node(b, s, k1, first, depth + 1);
            try {
                node(s, e, k2, first + k1, depth + 1);
            } catch (...) {
                if (th.joinable()) th.join();
                throw;
            }
            if (th.joinable()) th.join();
            if (err) std::rethrow_exception(err);
        } else {
            node(b, s, k1, first, depth + 1);
            node(s, e, k2, first + k1, depth + 1);
        }
    }
};

template <class Idx>
std::vector<int> rcbImpl(const std::vector<Vec3>& centres, Wt w, int nParts, int nT) {
    const size_t n = centres.size();
    std::vector<int> part(n, 0);
    Rcb<Idx> r(centres, w, part);
    r.it.resize(n);
    parallelTasks(nT, nBlocks(n), [&](size_t b, int) {
        const size_t e = std::min(n, (b + 1) * kBlock);
        for (size_t i = b * kBlock; i < e; ++i) r.it[i] = {0.0, static_cast<Idx>(i)};
    });
    int d = 0;
    while ((1 << d) < nT) ++d;
    r.spawnDepth = nT > 1 ? d + 1 : 0;
    r.node(0, n, nParts, 0, 0);
    return part;
}

std::vector<int> rcbDispatch(const std::vector<Vec3>& centres, Wt w, int nParts, int nT) {
    if (nParts < 1) throw Error("bölümleyici: parça sayısı >= 1 olmalı");
    if (label(nParts) > label(centres.size())) throw Error("bölümleyici: parça sayısı hücre sayısından büyük");
    if (centres.size() < (size_t(1) << 31)) return rcbImpl<std::int32_t>(centres, w, nParts, nT);
    return rcbImpl<label>(centres, w, nParts, nT);
}

// -------------------------------------------------------------- parça kovaları (parça -> hücreler, artan no)
template <class Idx>
struct Buckets {
    std::vector<label> start;   // nParts+1
    std::vector<Idx> cells;
    void build(const std::vector<int>& part, int nParts) {
        start.assign(z(nParts) + 1, 0);
        for (int p : part) ++start[static_cast<size_t>(p) + 1];
        for (size_t p = 0; p < z(nParts); ++p) start[p + 1] += start[p];
        cells.resize(part.size());
        std::vector<label> pos(start.begin(), start.end() - 1);
        for (size_t c = 0; c < part.size(); ++c) cells[z(pos[static_cast<size_t>(part[c])]++)] = static_cast<Idx>(c);
    }
};

// Parça p içindeki bağlı bileşenleri etiketler (comp: yerel bileşen no; çağrıdan önce -1). Tohumlar artan
// hücre sırasında. Dönüş: bileşen sayısı; cw: bileşen ağırlıkları. Yalnız part[c]==p hücrelerine yazar.
template <class G, class Idx>
int labelPart(const G& g, Wt w, const std::vector<int>& part, int p, const Idx* cells, size_t nc,
              std::vector<std::int32_t>& comp, std::vector<Idx>& queue, std::vector<double>& cw) {
    int k = 0;
    cw.clear();
    for (size_t i = 0; i < nc; ++i) {
        const size_t s = static_cast<size_t>(cells[i]);
        if (comp[s] >= 0) continue;
        queue.clear();
        queue.push_back(static_cast<Idx>(s));
        comp[s] = k;
        double acc = 0;
        for (size_t h = 0; h < queue.size(); ++h) {
            const size_t c = static_cast<size_t>(queue[h]);
            acc += w(c);
            for (size_t e = rowB(g, c); e < rowE(g, c); ++e) {
                const size_t nb = nbr(g, e);
                if (part[nb] != p || comp[nb] >= 0) continue;
                comp[nb] = k;
                queue.push_back(static_cast<Idx>(nb));
            }
        }
        cw.push_back(acc);
        ++k;
    }
    return k;
}

// ------------------------------------------------------------------------------- bağlantı onarımı
// Her turda: parça başına (paralel) BFS bileşenleri; en ağır bileşen (eşitlikte ilk tohum) kalır, diğerleri
// komşu parçalardan birine taşınır: bileşeni aldığında sınırı (ortalama (1+tol)) aşmayanlar arasında en çok yüz
// paylaşılan (eşitlikte küçük no); hiçbiri sığmıyorsa tur başı ağırlığı en küçük olan (eşitlikte çok yüz, küçük
// no). Taşımalar tur sonunda uygulanır (Jacobi). converged: son turda taşınacak bileşen kalmadı (kalan fazla
// bileşenler, ağın kendi ayrık bileşenleridir).
template <class G>
label repairImpl(const G& g, Wt w, std::vector<int>& part, int nParts, int nT, double tol, bool& converged) {
    using Idx = IdxOf<G>;
    const label n = g.nCells();
    label moved = 0;
    converged = false;
    Buckets<Idx> bk;
    std::vector<std::int32_t> comp;
    const int nw = workerSlots(nT, z(nParts));
    std::vector<std::vector<Idx>> queues(z(nw));
    std::vector<std::vector<double>> cws(z(nw));
    const double maxW = totalWeight(w, n, nT) / double(nParts) * (1.0 + tol);
    std::vector<double> Wp(z(nParts), 0.0);
    for (int iter = 0; iter < 50; ++iter) {
        bk.build(part, nParts);
        comp.assign(z(n), -1);
        std::fill(Wp.begin(), Wp.end(), 0.0);
        for (size_t c = 0; c < z(n); ++c) Wp[static_cast<size_t>(part[c])] += w(c);
        std::vector<std::vector<std::pair<Idx, int>>> moves(z(nParts));
        std::vector<label> changed(z(nParts), 0);
        parallelTasks(nT, z(nParts), [&](size_t pt, int wi) {
            const int p = int(pt);
            const size_t b = z(bk.start[pt]), nc = z(bk.start[pt + 1]) - b;
            std::vector<double>& cw = cws[z(wi)];
            const int k = labelPart(g, w, part, p, bk.cells.data() + b, nc, comp, queues[z(wi)], cw);
            if (k <= 1) return;
            int largest = 0;
            for (int i = 1; i < k; ++i)
                if (cw[z(i)] > cw[z(largest)]) largest = i;
            std::vector<std::vector<std::pair<int, label>>> cnt(z(k));
            for (size_t i = 0; i < nc; ++i) {
                const size_t c = static_cast<size_t>(bk.cells[b + i]);
                const int kc = comp[c];
                if (kc == largest) continue;
                auto& v = cnt[z(kc)];
                for (size_t e = rowB(g, c); e < rowE(g, c); ++e) {
                    const int q = part[nbr(g, e)];
                    if (q == p) continue;
                    auto itq = std::find_if(v.begin(), v.end(), [&](const std::pair<int, label>& a) { return a.first == q; });
                    if (itq == v.end()) v.push_back({q, 1});
                    else ++itq->second;
                }
            }
            std::vector<int> dest(z(k), -1);
            for (int kc = 0; kc < k; ++kc) {
                if (kc == largest || cnt[z(kc)].empty()) continue;
                int bestQ = -1, lightQ = -1;
                label bestN = -1, lightN = -1;
                for (auto& pr : cnt[z(kc)]) {
                    const double wq = Wp[static_cast<size_t>(pr.first)];
                    if (wq + cw[z(kc)] <= maxW &&
                        (pr.second > bestN || (pr.second == bestN && pr.first < bestQ))) { bestN = pr.second; bestQ = pr.first; }
                    if (lightQ < 0 || wq < Wp[static_cast<size_t>(lightQ)] ||
                        (wq == Wp[static_cast<size_t>(lightQ)] && (pr.second > lightN || (pr.second == lightN && pr.first < lightQ)))) {
                        lightQ = pr.first;
                        lightN = pr.second;
                    }
                }
                dest[z(kc)] = bestQ >= 0 ? bestQ : lightQ;
                ++changed[pt];
            }
            for (size_t i = 0; i < nc; ++i) {
                const Idx c = bk.cells[b + i];
                const int d = dest[z(comp[static_cast<size_t>(c)])];
                if (d >= 0) moves[pt].push_back({c, d});
            }
        });
        label nChanged = 0;
        for (size_t p = 0; p < z(nParts); ++p) {
            nChanged += changed[p];
            for (auto& mv : moves[p]) part[static_cast<size_t>(mv.first)] = mv.second;
        }
        if (nChanged == 0) {
            converged = true;
            break;
        }
        moved += nChanged;
    }
    return moved;
}

// ------------------------------------------------------------------------- k-yollu sınır iyileştirme
// Paralel, deterministik. Her turda iki yönlü alt tur (yalnız q>p, sonra yalnız q<p taşımaları: komşu iki
// hücrenin karşılıklı yer değiştirmesi önlenir). Etkin küme = sınır hücreleri; yalnız taşınan hücrelerin
// komşuları yeniden değerlendirilir. Tur sonunda aşırı yüklü parça varsa seri denge adımı.
template <class G>
label refineImpl(const G& g, Wt w, std::vector<int>& part, int nParts, double tol, int passes, int nT) {
    using Idx = IdxOf<G>;
    const size_t n = z(g.nCells());
    std::vector<double> Wp(z(nParts), 0.0);
    std::vector<label> cnt(z(nParts), 0);
    for (size_t c = 0; c < n; ++c) {
        Wp[static_cast<size_t>(part[c])] += w(c);
        ++cnt[static_cast<size_t>(part[c])];
    }
    const double W = totalWeight(w, label(n), nT);
    const double maxW = W / double(nParts) * (1.0 + tol);

    auto isBoundary = [&](size_t c) {
        const int p = part[c];
        for (size_t e = rowB(g, c); e < rowE(g, c); ++e)
            if (part[nbr(g, e)] != p) return true;
        return false;
    };
    // sınır hücrelerini artan sırada topla (pred: ek süzgeç); O(N) paralel tarama, yalnız başlangıçta ve denge
    // adımında kullanılır
    auto gatherAll = [&](const auto& pred) {
        const size_t nb = nBlocks(n);
        std::vector<std::vector<Idx>> out(nb);
        parallelTasks(nT, nb, [&](size_t b, int) {
            const size_t e = std::min(n, (b + 1) * kBlock);
            for (size_t c = b * kBlock; c < e; ++c)
                if (pred(c) && isBoundary(c)) out[b].push_back(static_cast<Idx>(c));
        });
        size_t tot = 0;
        for (auto& v : out) tot += v.size();
        std::vector<Idx> r;
        r.reserve(tot);
        for (auto& v : out) r.insert(r.end(), v.begin(), v.end());
        return r;
    };
    // küçük küme: sırala, tekille, sınırda olmayanları at
    auto normalize = [&](std::vector<Idx>& v) {
        std::sort(v.begin(), v.end());
        v.erase(std::unique(v.begin(), v.end()), v.end());
        v.erase(std::remove_if(v.begin(), v.end(), [&](Idx c) { return !isBoundary(static_cast<size_t>(c)); }), v.end());
    };
    std::vector<Idx> active = gatherAll([](size_t) { return true; });

    struct Cand {
        Idx c;
        int q;
        std::int32_t gain;
    };
    const int nw = workerSlots(nT, std::max<size_t>(1, z(nParts)));
    const int nwAll = std::max(nw, resolveThreads(nT));
    std::vector<std::vector<std::int32_t>> conns(z(nwAll), std::vector<std::int32_t>(z(nParts), 0));
    std::vector<std::vector<int>> touch(z(nwAll));
    // c'nin komşu parça bağlantıları (yüz sayısı) -> conn/touched
    auto load = [&](size_t c, std::vector<std::int32_t>& conn, std::vector<int>& touched) {
        touched.clear();
        for (size_t e = rowB(g, c); e < rowE(g, c); ++e) {
            const int q = part[nbr(g, e)];
            if (conn[static_cast<size_t>(q)] == 0) touched.push_back(q);
            ++conn[static_cast<size_t>(q)];
        }
    };
    auto unload = [](std::vector<std::int32_t>& conn, std::vector<int>& touched) {
        for (int q : touched) conn[static_cast<size_t>(q)] = 0;
        touched.clear();
    };
    // Yerel bağlantı koruması: c taşınınca p'deki komşuları (S) birbirine, c hariç, en çok 2 adımlık halka
    // (S ∪ N(S), yalnız p hücreleri) içinden bağlı kalıyor mu? Yeterli koşuldur (parça bölünmesini önler).
    struct SafeScratch {
        std::vector<Idx> S, ring, q;
        std::vector<std::uint8_t> vis;
    };
    std::vector<SafeScratch> safeS(z(nwAll));
    auto safeToMove = [&](size_t c, int p, SafeScratch& sc) {
        sc.S.clear();
        for (size_t e = rowB(g, c); e < rowE(g, c); ++e) {
            const size_t nb = nbr(g, e);
            if (part[nb] == p) sc.S.push_back(static_cast<Idx>(nb));
        }
        std::sort(sc.S.begin(), sc.S.end());
        sc.S.erase(std::unique(sc.S.begin(), sc.S.end()), sc.S.end());
        if (sc.S.size() <= 1) return true;
        sc.ring = sc.S;
        for (Idx si : sc.S) {
            const size_t sx = static_cast<size_t>(si);
            for (size_t e = rowB(g, sx); e < rowE(g, sx); ++e) {
                const size_t nb = nbr(g, e);
                if (nb != c && part[nb] == p) sc.ring.push_back(static_cast<Idx>(nb));
            }
        }
        std::sort(sc.ring.begin(), sc.ring.end());
        sc.ring.erase(std::unique(sc.ring.begin(), sc.ring.end()), sc.ring.end());
        sc.vis.assign(sc.ring.size(), 0);
        auto idxOf = [&](size_t x) -> size_t {
            auto it2 = std::lower_bound(sc.ring.begin(), sc.ring.end(), static_cast<Idx>(x));
            return (it2 != sc.ring.end() && static_cast<size_t>(*it2) == x) ? size_t(it2 - sc.ring.begin()) : sc.ring.size();
        };
        sc.q.clear();
        sc.q.push_back(sc.S[0]);
        sc.vis[idxOf(static_cast<size_t>(sc.S[0]))] = 1;
        size_t reachedS = 1;
        for (size_t h = 0; h < sc.q.size() && reachedS < sc.S.size(); ++h) {
            const size_t x = static_cast<size_t>(sc.q[h]);
            for (size_t e = rowB(g, x); e < rowE(g, x); ++e) {
                const size_t nb = nbr(g, e);
                if (nb == c) continue;
                const size_t k = idxOf(nb);
                if (k == sc.ring.size() || sc.vis[k]) continue;
                sc.vis[k] = 1;
                sc.q.push_back(static_cast<Idx>(nb));
                if (std::binary_search(sc.S.begin(), sc.S.end(), static_cast<Idx>(nb))) ++reachedS;
            }
        }
        return reachedS == sc.S.size();
    };
    // taşınan hücreler ve komşuları -> dst
    auto addMoved = [&](const std::vector<Idx>& moved, std::vector<Idx>& dst) {
        for (Idx mc : moved) {
            const size_t c = static_cast<size_t>(mc);
            dst.push_back(mc);
            for (size_t e = rowB(g, c); e < rowE(g, c); ++e) dst.push_back(static_cast<Idx>(nbr(g, e)));
        }
    };

    // Değerlendirme kümesi: bir turda değerlendirilip kazançlı taşıması olmayan hücre, komşuluğu değişmedikçe
    // (komşusu taşınmadıkça) yeniden değerlendirilmez; kapasite yüzünden kabul edilmeyenler bir sonraki tura kalır.
    label total = 0;
    const size_t kChunk = 4096;
    std::vector<Idx> next, evalList, moved;
    for (int pass = 0; pass < passes && !active.empty(); ++pass) {
        label movedPass = 0;
        next.clear();
        evalList = active;
        for (int dir = 0; dir < 2; ++dir) {
            const size_t nch = (evalList.size() + kChunk - 1) / kChunk;
            std::vector<std::vector<Cand>> cands(nch);
            std::vector<std::vector<Idx>> keep(nch);
            parallelTasks(nT, nch, [&](size_t ch, int wi) {
                auto& conn = conns[z(wi)];
                auto& touched = touch[z(wi)];
                const size_t e = std::min(evalList.size(), (ch + 1) * kChunk);
                for (size_t i = ch * kChunk; i < e; ++i) {
                    const size_t c = static_cast<size_t>(evalList[i]);
                    const int p = part[c];
                    load(c, conn, touched);
                    const std::int32_t internal = conn[static_cast<size_t>(p)];
                    const double wc = w(c);
                    int best = -1, zbest = -1;
                    bool blocked = false;
                    std::int32_t bestGain = 0;
                    for (int q : touched) {
                        if (q == p || (dir == 0 ? q < p : q > p)) continue;
                        const std::int32_t gain = conn[static_cast<size_t>(q)] - internal;
                        const double wq = Wp[static_cast<size_t>(q)];
                        if (gain < 0) continue;
                        if (gain == 0) {
                            // sıfır kazanç: yalnız ağır p'den hafif q'ya (denge) ; en hafif q, eşitlikte küçük no
                            if (Wp[static_cast<size_t>(p)] - wq > wc && wq + wc <= maxW &&
                                (zbest < 0 || wq < Wp[static_cast<size_t>(zbest)] || (wq == Wp[static_cast<size_t>(zbest)] && q < zbest)))
                                zbest = q;
                            continue;
                        }
                        if (wq + wc > maxW) { blocked = true; continue; }
                        if (best < 0 || gain > bestGain ||
                            (gain == bestGain && (wq < Wp[static_cast<size_t>(best)] ||
                                                  (wq == Wp[static_cast<size_t>(best)] && q < best)))) {
                            bestGain = gain;
                            best = q;
                        }
                    }
                    unload(conn, touched);
                    if (best < 0 && zbest >= 0) { best = zbest; bestGain = 0; }
                    if (best >= 0 && safeToMove(c, p, safeS[z(wi)])) cands[ch].push_back({evalList[i], best, bestGain});
                    else if (blocked) keep[ch].push_back(evalList[i]);
                }
            });
            for (auto& v : keep) next.insert(next.end(), v.begin(), v.end());
            // kabul: tüm adaylar (kazanç azalan, hücre no artan) sırasıyla, GÜNCEL parça ağırlıklarıyla seri denetlenir
            // (kazançlar alt tur başındaki anlık görüntüden; sıfır kazançlılar yalnız dengeyi iyileştiriyorsa)
            std::vector<Cand> all;
            {
                size_t nc = 0;
                for (auto& v : cands) nc += v.size();
                all.reserve(nc);
                for (auto& v : cands) all.insert(all.end(), v.begin(), v.end());
                cands.clear();
            }
            std::sort(all.begin(), all.end(), [](const Cand& x, const Cand& y) {
                return x.gain > y.gain || (x.gain == y.gain && x.c < y.c);
            });
            moved.clear();
            for (const Cand& cd : all) {
                const size_t c = static_cast<size_t>(cd.c);
                const size_t p = static_cast<size_t>(part[c]), q = static_cast<size_t>(cd.q);
                const double wc = w(c);
                const bool ok = cnt[p] > 1 && Wp[q] + wc <= maxW && (cd.gain > 0 || Wp[p] - Wp[q] > wc);
                if (!ok) {
                    if (cd.gain > 0) next.push_back(cd.c);
                    continue;
                }
                part[c] = cd.q;
                Wp[p] -= wc;
                Wp[q] += wc;
                --cnt[p];
                ++cnt[q];
                moved.push_back(cd.c);
                ++movedPass;
            }
            if (!moved.empty()) {
                std::sort(moved.begin(), moved.end());
                addMoved(moved, next);
                if (dir == 0) {
                    // ikinci yön: aynı küme + ilk yönde değişen komşuluklar
                    std::vector<Idx> extra;
                    addMoved(moved, extra);
                    normalize(extra);
                    std::vector<Idx> merged;
                    merged.reserve(evalList.size() + extra.size());
                    std::set_union(evalList.begin(), evalList.end(), extra.begin(), extra.end(), std::back_inserter(merged));
                    // ilk yönde taşınanlar artık sınırda olmayabilir
                    merged.erase(std::remove_if(merged.begin(), merged.end(),
                                                [&](Idx c) { return !isBoundary(static_cast<size_t>(c)); }), merged.end());
                    evalList.swap(merged);
                }
            }
        }
        // denge (seri, FM benzeri): aşırı yüklü parçaların sınır hücreleri öncelik kuyruğunda (kazanç azalan, hücre no
        // artan). Taşınan hücrenin p'deki komşuları güncel kazançla kuyruğa girer (sınır düzgün ilerler); eski
        // kazançlı girişler tembel olarak yeniden değerlendirilir.
        bool anyOver = false;
        for (size_t p = 0; p < z(nParts); ++p)
            if (cnt[p] > 0 && Wp[p] > maxW) anyOver = true;
        if (anyOver) {
            auto& conn = conns[0];
            auto& touched = touch[0];
            // c için hedef: önce sınırın altında kalanlar (kazanç azalan); yoksa yayılım: taşıma sonrası p'nin eski
            // ağırlığından hafif kalan komşu (ikili en büyük ağırlık azalır; yük komşular üzerinden yayılır)
            auto pick = [&](size_t c, std::int32_t& gainOut) {
                const int p = part[c];
                load(c, conn, touched);
                int best = -1;
                bool bestRoom = false;
                std::int32_t bestGain = std::numeric_limits<std::int32_t>::min();
                const double wc = w(c);
                for (int q : touched) {
                    if (q == p) continue;
                    const double wq = Wp[static_cast<size_t>(q)];
                    const bool room = wq + wc <= maxW;
                    if (!room && !(wq + wc < Wp[static_cast<size_t>(p)])) continue;
                    const std::int32_t gain = conn[static_cast<size_t>(q)] - conn[static_cast<size_t>(p)];
                    if (best < 0 || (room && !bestRoom) ||
                        (room == bestRoom &&
                         (gain > bestGain || (gain == bestGain && (wq < Wp[static_cast<size_t>(best)] ||
                                                                   (wq == Wp[static_cast<size_t>(best)] && q < best)))))) {
                        bestGain = gain;
                        best = q;
                        bestRoom = room;
                    }
                }
                unload(conn, touched);
                gainOut = bestGain;
                return best;
            };
            struct HE {
                std::int32_t gain;
                Idx c;
            };
            auto heapLess = [](const HE& x, const HE& y) { return x.gain < y.gain || (x.gain == y.gain && x.c > y.c); };
            std::vector<HE> heap;
            const std::vector<Idx> over = gatherAll([&](size_t c) { return Wp[static_cast<size_t>(part[c])] > maxW; });
            for (Idx a2 : over) {
                std::int32_t gn = 0;
                if (pick(static_cast<size_t>(a2), gn) >= 0) heap.push_back({gn, a2});
            }
            std::make_heap(heap.begin(), heap.end(), heapLess);
            moved.clear();
            while (!heap.empty()) {
                std::pop_heap(heap.begin(), heap.end(), heapLess);
                const HE he = heap.back();
                heap.pop_back();
                const size_t c = static_cast<size_t>(he.c);
                const int p = part[c];
                if (Wp[static_cast<size_t>(p)] <= maxW || cnt[static_cast<size_t>(p)] <= 1) continue;
                std::int32_t gn = 0;
                const int best = pick(c, gn);
                if (best < 0) continue;
                if (gn != he.gain) {   // kazanç değişmiş: güncel değerle yeniden sıraya
                    heap.push_back({gn, he.c});
                    std::push_heap(heap.begin(), heap.end(), heapLess);
                    continue;
                }
                if (!safeToMove(c, p, safeS[0])) continue;
                const double wc = w(c);
                part[c] = best;
                Wp[static_cast<size_t>(p)] -= wc;
                Wp[static_cast<size_t>(best)] += wc;
                --cnt[static_cast<size_t>(p)];
                ++cnt[static_cast<size_t>(best)];
                moved.push_back(he.c);
                ++movedPass;
                if (Wp[static_cast<size_t>(p)] <= maxW) continue;
                for (size_t e = rowB(g, c); e < rowE(g, c); ++e) {
                    const size_t nb = nbr(g, e);
                    if (part[nb] != p) continue;
                    std::int32_t g2 = 0;
                    if (pick(nb, g2) >= 0) {
                        heap.push_back({g2, static_cast<Idx>(nb)});
                        std::push_heap(heap.begin(), heap.end(), heapLess);
                    }
                }
            }
            std::sort(moved.begin(), moved.end());
            addMoved(moved, next);
        }
        normalize(next);
        active.swap(next);
        total += movedPass;
        if (movedPass == 0) break;
    }
    // Cila: seri Gauss-Seidel süpürmesi (anlık ağırlık/kazanç güncellemesi) yalnız sınır hücrelerinde, artan hücre
    // sırasıyla. Jacobi turlarının kapasite yüzünden takıldığı az parçalı durumlarda kesiti düşürür. Süpürme,
    // taşınan hücre sayısı sınır hücrelerinin binde birinin altına inince durur (süre ~ sınır hücresi sayısı).
    {
        auto& conn = conns[0];
        auto& touched = touch[0];
        std::vector<Idx> bl = gatherAll([](size_t) { return true; });
        for (int sw = 0; sw < passes; ++sw) {
            label mv = 0;
            moved.clear();
            for (Idx a : bl) {
                const size_t c = static_cast<size_t>(a);
                const int p = part[c];
                load(c, conn, touched);
                const std::int32_t internal = conn[static_cast<size_t>(p)];
                const double wc = w(c);
                int best = -1;
                std::int32_t bestGain = std::numeric_limits<std::int32_t>::min();
                for (int q : touched) {
                    if (q == p) continue;
                    const double wq = Wp[static_cast<size_t>(q)];
                    if (wq + wc > maxW) continue;
                    const std::int32_t gain = conn[static_cast<size_t>(q)] - internal;
                    if (best < 0 || gain > bestGain ||
                        (gain == bestGain && (wq < Wp[static_cast<size_t>(best)] ||
                                              (wq == Wp[static_cast<size_t>(best)] && q < best)))) {
                        bestGain = gain;
                        best = q;
                    }
                }
                unload(conn, touched);
                if (best < 0 || cnt[static_cast<size_t>(p)] <= 1) continue;
                const bool ok = bestGain > 0 || (bestGain == 0 && Wp[static_cast<size_t>(p)] - Wp[static_cast<size_t>(best)] > wc);
                if (!ok || !safeToMove(c, p, safeS[0])) continue;
                part[c] = best;
                Wp[static_cast<size_t>(p)] -= wc;
                Wp[static_cast<size_t>(best)] += wc;
                --cnt[static_cast<size_t>(p)];
                ++cnt[static_cast<size_t>(best)];
                ++mv;
                moved.push_back(a);
            }
            total += mv;
            if (mv == 0 || size_t(mv) * 1000 < bl.size()) break;
            addMoved(moved, bl);
            normalize(bl);
        }
    }
    return total;
}

// --------------------------------------------- grafik büyütme (özyinelemeli; seri, küçük/orta ağlar için)
// Küme içi 2-yollu iyileştirme çekirdeği (seri). mark[c]==mv olan hücreler etkin küme.
template <class G>
struct Refiner {
    const G& g;
    const std::vector<double>& w;
    std::vector<int>& part;
    int nParts;
    std::vector<double> conn;
    std::vector<int> touched;

    Refiner(const G& g_, const std::vector<double>& w_, std::vector<int>& p_, int n)
        : g(g_), w(w_), part(p_), nParts(n), conn(z(n), 0.0) {}

    bool load(size_t c, const std::vector<int>& mark, int mv) {
        touched.clear();
        bool boundary = false;
        const int p = part[c];
        for (size_t k = rowB(g, c); k < rowE(g, c); ++k) {
            const size_t nb = nbr(g, k);
            if (mark[nb] != mv) continue;
            const int q = part[nb];
            if (conn[static_cast<size_t>(q)] == 0) touched.push_back(q);
            conn[static_cast<size_t>(q)] += 1;
            if (q != p) boundary = true;
        }
        return boundary;
    }
    void unload() {
        for (int q : touched) conn[static_cast<size_t>(q)] = 0;
        touched.clear();
    }

    template <class Idx>
    label run(const std::vector<Idx>& cells, const std::vector<int>& mark, int mv, const std::vector<double>& target,
              double tol, int passes) {
        std::vector<double> Wp(z(nParts), 0.0), maxW(z(nParts), 0.0);
        std::vector<label> cnt(z(nParts), 0);
        for (Idx ci : cells) {
            const size_t c = static_cast<size_t>(ci);
            Wp[static_cast<size_t>(part[c])] += w[c];
            ++cnt[static_cast<size_t>(part[c])];
        }
        for (size_t p = 0; p < z(nParts); ++p) maxW[p] = target[p] * (1.0 + tol);
        label total = 0;
        auto doMove = [&](size_t c, size_t p, size_t q) {
            part[c] = int(q);
            Wp[p] -= w[c];
            Wp[q] += w[c];
            --cnt[p];
            ++cnt[q];
            ++total;
        };
        for (int pass = 0; pass < passes; ++pass) {
            label moved = 0;
            for (Idx ci : cells) {
                const size_t c = static_cast<size_t>(ci);
                const size_t p = static_cast<size_t>(part[c]);
                if (!load(c, mark, mv)) { unload(); continue; }
                const double internal = conn[p];
                int best = -1;
                double bestGain = -std::numeric_limits<double>::max();
                for (int qi : touched) {
                    const size_t q = static_cast<size_t>(qi);
                    if (q == p) continue;
                    if (Wp[q] + w[c] > maxW[q]) continue;
                    const double gain = conn[q] - internal;
                    if (gain > bestGain || (gain == bestGain && Wp[q] < Wp[static_cast<size_t>(best)])) { bestGain = gain; best = qi; }
                }
                unload();
                if (best < 0 || cnt[p] <= 1) continue;
                const bool ok = bestGain > 0 || (bestGain == 0 && Wp[p] - Wp[static_cast<size_t>(best)] > w[c]);
                if (ok) { doMove(c, p, static_cast<size_t>(best)); ++moved; }
            }
            bool anyOver = false;
            for (size_t p = 0; p < z(nParts); ++p)
                if (cnt[p] > 0 && Wp[p] > maxW[p]) anyOver = true;
            if (anyOver) {
                struct Cand { double gain; size_t c; };
                std::vector<Cand> cand;
                for (Idx ci : cells) {
                    const size_t c = static_cast<size_t>(ci);
                    const size_t p = static_cast<size_t>(part[c]);
                    if (Wp[p] <= maxW[p]) continue;
                    if (!load(c, mark, mv)) { unload(); continue; }
                    double best = -std::numeric_limits<double>::max();
                    for (int q : touched)
                        if (size_t(q) != p) best = std::max(best, conn[static_cast<size_t>(q)] - conn[p]);
                    unload();
                    cand.push_back({best, c});
                }
                std::stable_sort(cand.begin(), cand.end(), [](const Cand& a, const Cand& b) { return a.gain > b.gain; });
                for (const Cand& cd : cand) {
                    const size_t c = cd.c;
                    const size_t p = static_cast<size_t>(part[c]);
                    if (Wp[p] <= maxW[p] || cnt[p] <= 1) continue;
                    if (!load(c, mark, mv)) { unload(); continue; }
                    int best = -1;
                    double bestGain = -std::numeric_limits<double>::max();
                    for (int qi : touched) {
                        const size_t q = static_cast<size_t>(qi);
                        if (q == p || Wp[q] + w[c] > maxW[q]) continue;
                        const double gain = conn[q] - conn[p];
                        if (gain > bestGain || (gain == bestGain && Wp[q] < Wp[static_cast<size_t>(best)])) { bestGain = gain; best = qi; }
                    }
                    unload();
                    if (best >= 0) { doMove(c, p, static_cast<size_t>(best)); ++moved; }
                }
            }
            if (moved == 0) break;
        }
        return total;
    }
};

template <class G>
struct Grower {
    using Idx = IdxOf<G>;
    const G& g;
    const std::vector<double>& w;
    std::vector<int>& part;
    int nPartsTotal;
    std::vector<int> mark;
    int stamp = 0;
    std::vector<int> seen;
    int seenStamp = 0;
    std::vector<Idx> queue;

    Grower(const G& g_, const std::vector<double>& w_, std::vector<int>& p_, int n)
        : g(g_), w(w_), part(p_), nPartsTotal(n), mark(z(g_.nCells()), 0), seen(z(g_.nCells()), 0) {}

    Idx bfsLast(Idx s) {
        ++seenStamp;
        queue.clear();
        queue.push_back(s);
        seen[static_cast<size_t>(s)] = seenStamp;
        for (size_t h = 0; h < queue.size(); ++h) {
            const size_t c = static_cast<size_t>(queue[h]);
            for (size_t k = rowB(g, c); k < rowE(g, c); ++k) {
                const size_t nb = nbr(g, k);
                if (mark[nb] != stamp || seen[nb] == seenStamp) continue;
                seen[nb] = seenStamp;
                queue.push_back(static_cast<Idx>(nb));
            }
        }
        return queue.back();
    }

    void rec(std::vector<Idx> cells, int nP, int first) {
        if (nP == 1) {
            for (Idx c : cells) part[static_cast<size_t>(c)] = first;
            return;
        }
        const int k1 = nP / 2, k2 = nP - k1;
        const int idA = first, idB = first + k1;
        ++stamp;
        double W = 0;
        for (Idx ci : cells) {
            const size_t c = static_cast<size_t>(ci);
            mark[c] = stamp;
            W += w[c];
            part[c] = idB;
        }
        const double target = W * double(k1) / double(nP);
        const Idx seed = bfsLast(bfsLast(cells.front()));
        ++seenStamp;
        double acc = 0;
        label nA = 0;
        size_t nextSeed = 0;
        queue.clear();
        size_t head = 0;
        queue.push_back(seed);
        seen[static_cast<size_t>(seed)] = seenStamp;
        const label maxA = label(cells.size()) - label(k2);
        while (acc < target && nA < maxA) {
            if (head == queue.size()) {
                while (nextSeed < cells.size() && seen[static_cast<size_t>(cells[nextSeed])] == seenStamp) ++nextSeed;
                if (nextSeed == cells.size()) break;
                const Idx s = cells[nextSeed];
                seen[static_cast<size_t>(s)] = seenStamp;
                queue.push_back(s);
            }
            const size_t c = static_cast<size_t>(queue[head++]);
            if (acc + 0.5 * w[c] > target && nA >= k1) break;
            part[c] = idA;
            acc += w[c];
            ++nA;
            for (size_t k = rowB(g, c); k < rowE(g, c); ++k) {
                const size_t nb = nbr(g, k);
                if (mark[nb] != stamp || seen[nb] == seenStamp) continue;
                seen[nb] = seenStamp;
                queue.push_back(static_cast<Idx>(nb));
            }
        }
        std::vector<double> tgt(z(nPartsTotal), 0.0);
        tgt[z(idA)] = target;
        tgt[z(idB)] = W - target;
        Refiner<G> r(g, w, part, nPartsTotal);
        r.run(cells, mark, stamp, tgt, 0.005, 8);
        std::vector<Idx> A, B;
        for (Idx c : cells) (part[static_cast<size_t>(c)] == idA ? A : B).push_back(c);
        cells.clear();
        cells.shrink_to_fit();
        rec(std::move(A), k1, idA);
        rec(std::move(B), k2, idB);
    }
};

template <class G>
std::vector<int> growImpl(const G& g, const std::vector<double>& wIn, int nParts) {
    using Idx = IdxOf<G>;
    const label n = g.nCells();
    if (nParts < 1) throw Error("bölümleyici: parça sayısı >= 1 olmalı");
    if (label(nParts) > n) throw Error("bölümleyici: parça sayısı hücre sayısından büyük");
    std::vector<double> unit;
    if (wIn.empty()) unit.assign(z(n), 1.0);
    else makeWt(wIn, n);
    const std::vector<double>& w = wIn.empty() ? unit : wIn;
    std::vector<int> part(z(n), 0);
    Grower<G> gr(g, w, part, nParts);
    std::vector<Idx> cells(z(n));
    for (size_t i = 0; i < z(n); ++i) cells[i] = static_cast<Idx>(i);
    gr.rec(std::move(cells), nParts, 0);
    return part;
}

// ------------------------------------------------------------------------------------ istatistik
template <class G>
PartStats statsImpl(const G& g, Wt w, const std::vector<int>& part, int nParts, int nT) {
    using Idx = IdxOf<G>;
    const label n = g.nCells();
    if (nParts < 1) throw Error("bölümleyici: parça sayısı >= 1 olmalı");
    checkPart(part, n, nParts);
    PartStats s;
    s.nParts = nParts;
    s.weight.assign(z(nParts), 0.0);
    s.nCells.assign(z(nParts), 0);
    s.nComponents.assign(z(nParts), 0);
    s.nNeighbours.assign(z(nParts), 0);
    s.procFaces.assign(z(nParts), 0);
    Buckets<Idx> bk;
    bk.build(part, nParts);
    std::vector<std::int32_t> comp(z(n), -1);
    const int nw = workerSlots(nT, z(nParts));
    std::vector<std::vector<Idx>> queues(z(nw));
    std::vector<std::vector<double>> cws(z(nw));
    std::vector<std::vector<int>> marks(z(nw), std::vector<int>(z(nParts), -1));
    std::vector<double> fracs(z(nParts), 0.0);
    parallelTasks(nT, z(nParts), [&](size_t pt, int wi) {
        const int p = int(pt);
        const size_t b = z(bk.start[pt]), nc = z(bk.start[pt + 1]) - b;
        s.nCells[pt] = label(nc);
        double W = 0;
        for (size_t i = 0; i < nc; ++i) W += w(static_cast<size_t>(bk.cells[b + i]));
        s.weight[pt] = W;
        s.nComponents[pt] = labelPart(g, w, part, p, bk.cells.data() + b, nc, comp, queues[z(wi)], cws[z(wi)]);
        auto& mk = marks[z(wi)];
        label pf = 0, deg = 0;
        int nn = 0;
        for (size_t i = 0; i < nc; ++i) {
            const size_t c = static_cast<size_t>(bk.cells[b + i]);
            deg += label(rowE(g, c) - rowB(g, c));
            for (size_t e = rowB(g, c); e < rowE(g, c); ++e) {
                const int q = part[nbr(g, e)];
                if (q == p) continue;
                ++pf;
                if (mk[static_cast<size_t>(q)] != p) { mk[static_cast<size_t>(q)] = p; ++nn; }
            }
        }
        s.procFaces[pt] = pf;
        s.nNeighbours[pt] = nn;
        const label faces = (deg - pf) / 2 + pf;
        fracs[pt] = faces > 0 ? double(pf) / double(faces) : 0.0;
    });
    double W = 0, mx = 0;
    label pfSum = 0;
    for (size_t p = 0; p < z(nParts); ++p) {
        W += s.weight[p];
        mx = std::max(mx, s.weight[p]);
        pfSum += s.procFaces[p];
        s.maxNeighbours = std::max(s.maxNeighbours, s.nNeighbours[p]);
        s.avgNeighbours += double(s.nNeighbours[p]);
        s.maxProcFaceFraction = std::max(s.maxProcFaceFraction, fracs[p]);
        if (s.nCells[p] > 0) s.maxProcFacesPerCell = std::max(s.maxProcFacesPerCell, double(s.procFaces[p]) / double(s.nCells[p]));
    }
    s.avgNeighbours /= double(nParts);
    s.imbalance = W > 0 ? mx / (W / double(nParts)) - 1.0 : 0.0;
    s.nCutFaces = pfSum / 2;
    s.nInternalFaces = label(g.xadj[z(n)]) / 2;
    s.cutRatio = s.nInternalFaces > 0 ? double(s.nCutFaces) / double(s.nInternalFaces) : 0.0;
    s.cellsPerPart = double(n) / double(nParts);
    s.procFacesPerCell = n > 0 ? double(pfSum) / double(n) : 0.0;
    s.procFaceFraction = s.nInternalFaces + s.nCutFaces > 0 ? double(pfSum) / double(s.nInternalFaces + s.nCutFaces) : 0.0;
    s.allConnected = true;
    for (int k : s.nComponents)
        if (k != 1) s.allConnected = false;
    // ağın bileşen sayısı: (parça, bileşen) düğümlerinden oluşan bölüm grafiğinde birleşim-bul
    std::vector<label> off(z(nParts) + 1, 0);
    for (size_t p = 0; p < z(nParts); ++p) off[p + 1] = off[p] + s.nComponents[p];
    const label nComp = off[z(nParts)];
    std::vector<std::vector<std::pair<label, label>>> pairs(z(nParts));
    parallelTasks(nT, z(nParts), [&](size_t pt, int) {
        const int p = int(pt);
        const size_t b = z(bk.start[pt]), nc = z(bk.start[pt + 1]) - b;
        auto& v = pairs[pt];
        for (size_t i = 0; i < nc; ++i) {
            const size_t c = static_cast<size_t>(bk.cells[b + i]);
            const label gc = off[pt] + comp[c];
            for (size_t e = rowB(g, c); e < rowE(g, c); ++e) {
                const size_t nb = nbr(g, e);
                const int q = part[nb];
                if (q == p) continue;
                const label gn = off[static_cast<size_t>(q)] + comp[nb];
                if (gc < gn) v.push_back({gc, gn});
            }
        }
        std::sort(v.begin(), v.end());
        v.erase(std::unique(v.begin(), v.end()), v.end());
    });
    std::vector<label> uf(z(nComp));
    std::iota(uf.begin(), uf.end(), label(0));
    auto find = [&](label a) {
        while (uf[z(a)] != a) {
            uf[z(a)] = uf[z(uf[z(a)])];
            a = uf[z(a)];
        }
        return a;
    };
    label roots = nComp;
    for (auto& v : pairs)
        for (auto& pr : v) {
            const label a = find(pr.first), b = find(pr.second);
            if (a != b) { uf[z(std::max(a, b))] = std::min(a, b); --roots; }
        }
    // boş parçalar bileşen saymaz; boş ağda 0
    s.graphComponents = int(roots);
    return s;
}

template <class G>
std::vector<int> compsImpl(const G& g, const std::vector<int>& part, int nParts, int nT) {
    using Idx = IdxOf<G>;
    const label n = g.nCells();
    checkPart(part, n, nParts);
    Buckets<Idx> bk;
    bk.build(part, nParts);
    std::vector<std::int32_t> comp(z(n), -1);
    const int nw = workerSlots(nT, z(nParts));
    std::vector<std::vector<Idx>> queues(z(nw));
    std::vector<std::vector<double>> cws(z(nw));
    std::vector<int> r(z(nParts), 0);
    parallelTasks(nT, z(nParts), [&](size_t pt, int wi) {
        const size_t b = z(bk.start[pt]), nc = z(bk.start[pt + 1]) - b;
        r[pt] = labelPart(g, Wt{}, part, int(pt), bk.cells.data() + b, nc, comp, queues[z(wi)], cws[z(wi)]);
    });
    return r;
}

// ------------------------------------------------------------------------------------- ana sürücü
template <class G>
std::vector<int> driver(const std::vector<Vec3>* centres, const G& g, int nParts, PartMethod method,
                        const PartOptions& opt) {
    const label n = g.nCells();
    if (nParts < 1) throw Error("bölümleyici: parça sayısı >= 1 olmalı");
    if (label(nParts) > n) throw Error("bölümleyici: parça sayısı hücre sayısından büyük");
    const Wt w = makeWt(opt.cellWeights, n);
    for (double v : opt.cellWeights)
        if (!(v > 0) || !std::isfinite(v)) throw Error("bölümleyici: hücre ağırlıkları pozitif ve sonlu olmalı");
    if (nParts == 1) return std::vector<int>(z(n), 0);
    const int nT = resolveThreads(opt.nThreads);
    std::vector<int> part;
    if (method == PartMethod::RCB) {
        if (!centres || label(centres->size()) != n) throw Error("bölümleyici: hücre merkezi sayısı hücre sayısından farklı");
        part = rcbDispatch(*centres, w, nParts, nT);
    } else {
        part = growImpl(g, opt.cellWeights, nParts);
    }
    if (!opt.refine && !opt.repairConnectivity) return part;
    // iyileştirme payı: onarım dengeyi bozabileceği için iç tolerans sıkı tutulur
    const double innerTol = 0.5 * opt.imbalanceTol;
    for (int round = 0; round < opt.maxRounds; ++round) {
        bool conn = true;
        if (opt.repairConnectivity) repairImpl(g, w, part, nParts, nT, innerTol, conn);
        if (opt.refine) refineImpl(g, w, part, nParts, innerTol, opt.refinePasses, nT);
        if (opt.repairConnectivity) repairImpl(g, w, part, nParts, nT, innerTol, conn);
        std::vector<double> Wp(z(nParts), 0.0);
        for (size_t c = 0; c < z(n); ++c) Wp[static_cast<size_t>(part[c])] += w(c);
        double W = 0, mx = 0;
        for (double v : Wp) { W += v; mx = std::max(mx, v); }
        const double imb = mx / (W / double(nParts)) - 1.0;
        if (conn && imb <= opt.imbalanceTol) break;
        if (!opt.refine) break;
    }
    return part;
}

}  // namespace

// ------------------------------------------------------------------------------------------ genel API
PartMethod partMethodFromString(const std::string& s) {
    if (s == "rcb" || s == "RCB") return PartMethod::RCB;
    if (s == "graph" || s == "graphgrow" || s == "grow") return PartMethod::GraphGrow;
    throw Error("bölümleyici: bilinmeyen yöntem '" + s + "' (rcb | graph)");
}

const char* partMethodName(PartMethod m) { return m == PartMethod::RCB ? "rcb" : "graph"; }

CellGraph buildCellGraph(const Mesh& m) {
    CellGraph g;
    const label nI = m.nInternalFaces();
    g.xadj.assign(z(m.nCells) + 1, 0);
    for (label f = 0; f < nI; ++f) {
        ++g.xadj[z(m.owner[z(f)]) + 1];
        ++g.xadj[z(m.neighbour[z(f)]) + 1];
    }
    for (label c = 0; c < m.nCells; ++c) g.xadj[z(c) + 1] += g.xadj[z(c)];
    g.adj.assign(z(g.xadj.back()), 0);
    std::vector<label> pos(g.xadj.begin(), g.xadj.end() - 1);
    for (label f = 0; f < nI; ++f) {
        const label o = m.owner[z(f)], nb = m.neighbour[z(f)];
        g.adj[z(pos[z(o)]++)] = nb;
        g.adj[z(pos[z(nb)]++)] = o;
    }
    return g;
}

CompactCellGraph buildCompactCellGraph(label nCells, label nInternalFaces, const label* owner, const label* neighbour,
                                       int nThreads) {
    return buildCompactImpl(nCells, nInternalFaces, owner, neighbour, nThreads);
}

CompactCellGraph buildCompactCellGraph(label nCells, label nInternalFaces, const std::int32_t* owner,
                                       const std::int32_t* neighbour, int nThreads) {
    return buildCompactImpl(nCells, nInternalFaces, owner, neighbour, nThreads);
}

CompactCellGraph buildCompactCellGraph(const Mesh& m, int nThreads) {
    return buildCompactImpl(m.nCells, m.nInternalFaces(), m.owner.data(), m.neighbour.data(), nThreads);
}

std::vector<Vec3> approxCellCentres(const Mesh& m) {
    if (label(m.C.size()) == m.nCells) return m.C;
    std::vector<Vec3> c(z(m.nCells));
    std::vector<label> n(z(m.nCells), 0);
    const label nI = m.nInternalFaces();
    for (label f = 0; f < m.nFaces(); ++f) {
        Vec3 pa;
        const label* fp = m.facePoints(f);
        const label ns = m.faceSize(f);
        for (label k = 0; k < ns; ++k) pa += m.points[z(fp[k])];
        pa /= scalar(ns);
        c[z(m.owner[z(f)])] += pa;
        ++n[z(m.owner[z(f)])];
        if (f < nI) {
            c[z(m.neighbour[z(f)])] += pa;
            ++n[z(m.neighbour[z(f)])];
        }
    }
    for (label i = 0; i < m.nCells; ++i) c[z(i)] /= scalar(std::max<label>(1, n[z(i)]));
    return c;
}

std::vector<int> partitionRCB(const std::vector<Vec3>& centres, const std::vector<double>& w, int nParts, int nThreads) {
    return rcbDispatch(centres, makeWt(w, label(centres.size())), nParts, resolveThreads(nThreads));
}

std::vector<int> partitionGraphGrow(const CellGraph& g, const std::vector<double>& w, int nParts) {
    return growImpl(g, w, nParts);
}
std::vector<int> partitionGraphGrow(const CompactCellGraph& g, const std::vector<double>& w, int nParts) {
    return growImpl(g, w, nParts);
}

label refinePartition(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts, double tol,
                      int passes, int nThreads) {
    checkPart(part, g.nCells(), nParts);
    return refineImpl(g, makeWt(w, g.nCells()), part, nParts, tol, passes, resolveThreads(nThreads));
}
label refinePartition(const CompactCellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                      double tol, int passes, int nThreads) {
    checkPart(part, g.nCells(), nParts);
    return refineImpl(g, makeWt(w, g.nCells()), part, nParts, tol, passes, resolveThreads(nThreads));
}

label repairConnectivity(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                         int nThreads) {
    checkPart(part, g.nCells(), nParts);
    bool conv = false;
    return repairImpl(g, makeWt(w, g.nCells()), part, nParts, resolveThreads(nThreads), 0.015, conv);
}
label repairConnectivity(const CompactCellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                         int nThreads) {
    checkPart(part, g.nCells(), nParts);
    bool conv = false;
    return repairImpl(g, makeWt(w, g.nCells()), part, nParts, resolveThreads(nThreads), 0.015, conv);
}

std::vector<int> componentsPerPart(const CellGraph& g, const std::vector<int>& part, int nParts, int nThreads) {
    return compsImpl(g, part, nParts, resolveThreads(nThreads));
}
std::vector<int> componentsPerPart(const CompactCellGraph& g, const std::vector<int>& part, int nParts, int nThreads) {
    return compsImpl(g, part, nParts, resolveThreads(nThreads));
}

PartStats partitionStats(const CellGraph& g, const std::vector<double>& w, const std::vector<int>& part, int nParts,
                         int nThreads) {
    return statsImpl(g, makeWt(w, g.nCells()), part, nParts, resolveThreads(nThreads));
}
PartStats partitionStats(const CompactCellGraph& g, const std::vector<double>& w, const std::vector<int>& part,
                         int nParts, int nThreads) {
    return statsImpl(g, makeWt(w, g.nCells()), part, nParts, resolveThreads(nThreads));
}

std::vector<int> partition(const std::vector<Vec3>& centres, const CompactCellGraph& g, int nParts, PartMethod method,
                           const PartOptions& opt) {
    return driver(&centres, g, nParts, method, opt);
}

std::vector<int> partition(const std::vector<Vec3>& centres, const CellGraph& g, int nParts, PartMethod method,
                           const PartOptions& opt) {
    return driver(&centres, g, nParts, method, opt);
}

std::vector<int> partition(const Mesh& m, int nParts, PartMethod method, const PartOptions& opt) {
    if (nParts < 1) throw Error("bölümleyici: parça sayısı >= 1 olmalı");
    if (label(nParts) > m.nCells) throw Error("bölümleyici: parça sayısı hücre sayısından büyük");
    if (nParts == 1) {
        makeWt(opt.cellWeights, m.nCells);
        for (double v : opt.cellWeights)
            if (!(v > 0) || !std::isfinite(v)) throw Error("bölümleyici: hücre ağırlıkları pozitif ve sonlu olmalı");
        return std::vector<int>(z(m.nCells), 0);
    }
    // grafik büyütme: özgün (yüz sıralı) CellGraph ile önceki sürümle aynı tohum/BFS sırası
    if (method == PartMethod::GraphGrow || m.nCells >= (label(1) << 31)) {
        const CellGraph g = buildCellGraph(m);
        if (method == PartMethod::GraphGrow) return driver<CellGraph>(nullptr, g, nParts, method, opt);
        const std::vector<Vec3> c = approxCellCentres(m);
        return driver(&c, g, nParts, method, opt);
    }
    const CompactCellGraph g = buildCompactCellGraph(m, opt.nThreads);
    const std::vector<Vec3> c = approxCellCentres(m);
    return driver(&c, g, nParts, method, opt);
}

}  // namespace oscar
