#include "amg.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <utility>

#include "comm.hpp"
#include "core/forRange.hpp"

namespace oscar {

namespace {
constexpr label kCoarsestMax = 120;
constexpr size_t kMaxLevels = 60;

scalar dotp(const std::vector<scalar>& a, const std::vector<scalar>& b) {
    scalar s = 0;
    for (size_t i = 0; i < a.size(); ++i) s += a[i] * b[i];
    return s;
}
scalar sumMag(const std::vector<scalar>& v) {
    scalar s = 0;
    for (scalar x : v) s += std::fabs(x);
    return s;
}

// İP-8a2: süreç varsayılanları (CaseSpec::load ayarlar; ThreadWorld rank'ları aynı süreçte -> atomik)
std::atomic<bool> gDefQuad{false};
std::atomic<bool> gDefCoarseScaling{true};
std::atomic<bool> gDefMulticolor{false};

double nowSec() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

label envLabel(const char* name, label fallback) {
    const char* e = std::getenv(name);
    if (!e || !*e) return fallback;
    return label(std::atol(e));
}

// ikili eşleme: en güçlü (en negatif) bağlantılı eşlenmemiş komşu (yalnız rank içi). Döner: küme sayısı.
template <class C>
label pairMatch(const C& a, std::vector<label>& agg) {
    agg.assign(static_cast<size_t>(a.n), -1);
    label nc = 0;
    for (label i = 0; i < a.n; ++i) {
        if (agg[size_t(i)] >= 0) continue;
        label best = -1;
        scalar bestS = 0;
        for (label k = a.start[size_t(i)]; k < a.start[size_t(i) + 1]; ++k) {
            label j = a.col[size_t(k)];
            scalar s = -a.val[size_t(k)];
            if (agg[size_t(j)] < 0 && j != i && s > bestS) { bestS = s; best = j; }
        }
        if (best >= 0) {
            agg[size_t(i)] = agg[size_t(best)] = nc++;
        } else {
            // eşleşecek komşu yok: en güçlü komşunun kümesine katıl (yoksa tekil kal)
            label bj = -1;
            bestS = 0;
            for (label k = a.start[size_t(i)]; k < a.start[size_t(i) + 1]; ++k) {
                scalar s = -a.val[size_t(k)];
                if (s > bestS && agg[size_t(a.col[size_t(k)])] >= 0) { bestS = s; bj = a.col[size_t(k)]; }
            }
            agg[size_t(i)] = bj >= 0 ? agg[size_t(bj)] : nc++;
        }
    }
    return nc;
}

// kaba desen: her kaba satır için komşu kümeleri; coarseIdx: ince CSR girdisi -> kaba CSR girdisi (-1: köşegen)
template <class C>
void coarsePattern(const C& a, const std::vector<label>& agg, label nc, C& c, std::vector<label>& coarseIdx) {
    std::vector<std::vector<label>> members(static_cast<size_t>(nc));
    for (label i = 0; i < a.n; ++i) members[size_t(agg[size_t(i)])].push_back(i);
    c.n = nc;
    c.start.assign(static_cast<size_t>(nc) + 1, 0);
    c.col.clear();
    std::vector<label> marker(static_cast<size_t>(nc), -1);
    coarseIdx.assign(a.col.size(), -1);
    for (label I = 0; I < nc; ++I) {
        label rowStart = label(c.col.size());
        c.start[size_t(I)] = rowStart;
        for (label i : members[size_t(I)])
            for (label k = a.start[size_t(i)]; k < a.start[size_t(i) + 1]; ++k) {
                label J = agg[size_t(a.col[size_t(k)])];
                if (J == I) { coarseIdx[size_t(k)] = -1; continue; }
                if (marker[size_t(J)] < rowStart) {
                    marker[size_t(J)] = label(c.col.size());
                    c.col.push_back(std::int32_t(J));
                }
                coarseIdx[size_t(k)] = marker[size_t(J)];
            }
    }
    c.start[size_t(nc)] = label(c.col.size());
    c.val.assign(c.col.size(), 0.0);
    c.diag.assign(static_cast<size_t>(nc), 0.0);
}
}  // namespace

// ----------------------------------------------------------------------------------------- İP-8a2 profil
struct Gamg::Profile {
    std::vector<double> tLev, tComm;      // seviye başına dışlayıcı süre ve iletişim (halo + indirgeme) süresi
    std::vector<long long> nVisit;
    std::vector<label> gN;
    double tGather = 0, tTail = 0, tScatter = 0, tSolve = 0, tVcycle = 0;
    long long nSolve = 0, nIter = 0, nV = 0;
    int P = 1, tailLevels = 0, unscaled = 0;
    label tailN = 0;
    bool quad = false;
    double opc = 1;
    std::size_t bytes = 0;
    void resize(size_t L) {
        if (tLev.size() != L) { tLev.assign(L, 0); tComm.assign(L, 0); nVisit.assign(L, 0); }
    }
    void print() const {
        if (nSolve == 0) return;
        std::fprintf(stderr, "GAMG profili (rank 0, P=%d, kümeleme %s): %lld çözüm, %lld FCG yinelemesi, %lld V-döngüsü, "
                     "çözüm %.4f s, V-döngüsü %.4f s; op. karmaşıklığı (yerel) %.3f, bellek (rank 0) %.2f MB, "
                     "ölçeklemesiz seviye %d\n", P, quad ? "quad" : "pair", nSolve, nIter, nV, tSolve, tVcycle, opc,
                     double(bytes) / 1048576.0, unscaled);
        std::fprintf(stderr, "  seviye  global_hücre   süre_s    iletişim_s  iletişim%%\n");
        double tc = 0, tl = 0;
        for (size_t l = 0; l < tLev.size(); ++l) {
            tc += tComm[l];
            tl += tLev[l];
            std::fprintf(stderr, "  %5zu  %12lld  %9.4f  %10.4f  %8.1f\n", l, (long long)(l < gN.size() ? gN[l] : 0),
                         tLev[l], tComm[l], tLev[l] > 0 ? 100.0 * tComm[l] / tLev[l] : 0.0);
        }
        const double tq = tGather + tTail + tScatter;
        std::fprintf(stderr, "  toplama %.4f s, rank 0 kuyruğu %.4f s (%d seviye, %lld hücre), saçma %.4f s\n", tGather,
                     tTail, tailLevels, (long long)tailN, tScatter);
        const double tv = tl + tq;
        std::fprintf(stderr, "  V-döngüsü içi halo/indirgeme payı: %.1f%% (dağıtık seviyeler), toplama+kuyruk+saçma payı: %.1f%%\n",
                     tv > 0 ? 100.0 * tc / tv : 0.0, tv > 0 ? 100.0 * tq / tv : 0.0);
    }
};

void Gamg::ProfileDeleter::operator()(Profile* p) const {
    if (p) p->print();
    delete p;
}

// ----------------------------------------------------------------------------------------- İP-8a2 seçenekler
void Gamg::setOptions(const GamgOptions& o) {
    opts_ = o;
    optsExplicit_ = true;
}

void Gamg::setProcessDefaults(const GamgOptions& o) {
    gDefQuad.store(o.quadAggregation);
    gDefCoarseScaling.store(o.coarseScaling);
    gDefMulticolor.store(o.multicolor);
}

GamgOptions Gamg::processDefaults() {
    GamgOptions o;
    o.quadAggregation = gDefQuad.load();
    o.coarseScaling = gDefCoarseScaling.load();
    o.multicolor = gDefMulticolor.load();
    return o;
}

label Gamg::gatherThreshold(int nRanks) {
    if (const char* e = std::getenv("OSCAR_AMG_GATHER"))
        if (*e) return std::max<label>(kCoarsestMax, std::atol(e));
    return std::max<label>(kGatherMaxDefault, kGatherPerRank * label(nRanks));
}

double Gamg::operatorComplexity() const {
    if (levels_.empty()) return 0;
    double s = 0;
    for (const Level& L : levels_) s += double(L.A.n) + double(L.A.col.size());
    const double s0 = double(levels_[0].A.n) + double(levels_[0].A.col.size());
    return s0 > 0 ? s / s0 : 0;
}

std::size_t Gamg::memoryBytes() const {
    const std::size_t sl = sizeof(label), ss = sizeof(scalar);
    std::size_t b = (posUpper_.size() + posLower_.size()) * sl;
    for (size_t l = 0; l < levels_.size(); ++l) {
        const Level& L = levels_[l];
        b += (L.A.start.size() + L.A.col.size() + L.agg.size() + L.coarseIdx.size()) * sl;
        b += (L.A.val.size() + L.A.diag.size()) * ss;
        for (const Iface& f : L.ifs)
            b += (f.faceCells.size() + f.nbrCells.size() + f.coarseFace.size()) * sl + f.coeffs.size() * ss;
        b += 5 * size_t(L.A.n) * ss;   // r_, e_, bc_, xc_, Ae_
    }
    b += lu_.size() * ss + piv_.size() * sl;
    b += (gatherOffsets_.size() + packKind_.size() + packIdx_.size() + tailLo_.size() + tailUp_.size()) * sl;
    if (tailA_) b += (tailA_->diag.size() + tailA_->upper.size() + tailA_->lower.size()) * ss;
    if (tail_) b += tail_->memoryBytes();
    return b;
}

int Gamg::nUnscaledLevels() const {
    int k = 0;
    for (size_t l = 0; l + 1 < levels_.size(); ++l)
        if (!scaleLevel(l)) ++k;
    return k;
}

bool Gamg::scaleLevel(size_t l) const {
    return scaleCut_ <= 0 || l == 0 || l >= gN_.size() || gN_[l] >= scaleCut_;
}

void Gamg::Csr::mul(const std::vector<scalar>& x, std::vector<scalar>& y, ThreadPool* pool) const {
    y.resize(static_cast<size_t>(n));
    forRange(n, [&](label i) {
        scalar s = diag[i] * x[i];
        for (label k = start[i]; k < start[i + 1]; ++k) s += val[k] * x[col[k]];
        y[i] = s;
    }, pool);
}

// ----------------------------------------------------------------------------------------- İP-8t: dalga cephesi
void Gamg::buildWaves(const Csr& A, bool forward, Waves& w) const {
    const label n = A.n;
    std::vector<label> lev(size_t(n), 0);
    label nW = 0;
    auto visit = [&](label i) {
        label v = 0;
        for (label k = A.start[i]; k < A.start[i + 1]; ++k) {
            const label j = A.col[k];
            if (forward ? j < i : j > i) v = std::max(v, lev[size_t(j)] + 1);
        }
        lev[size_t(i)] = v;
        nW = std::max(nW, v + 1);
    };
    if (forward) for (label i = 0; i < n; ++i) visit(i);
    else for (label i = n - 1; i >= 0; --i) visit(i);
    w.start.assign(size_t(nW) + 1, 0);
    for (label i = 0; i < n; ++i) ++w.start[size_t(lev[size_t(i)]) + 1];
    for (label q = 0; q < nW; ++q) w.start[size_t(q) + 1] += w.start[size_t(q)];
    w.order.assign(size_t(n), 0);
    std::vector<label> pos(w.start.begin(), w.start.end() - 1);
    for (label i = 0; i < n; ++i) w.order[size_t(pos[size_t(lev[size_t(i)])]++)] = i;
    // ortalama dalga genişliği eşitleme (engel) maliyetini karşılamıyorsa seri tarama (sonuç aynı)
    constexpr label kMinAvgWidth = 256;
    w.parallel = n >= kForRangeMinParallel && nW > 0 && n / nW >= kMinAvgWidth;
    w.built = true;
}

// Açgözlü boyama (doğal sırada; her satır komşularında kullanılmayan en küçük rengi alır). Yalnız matris desenine bağlı.
void Gamg::buildColors(const Csr& A, Waves& w) const {
    const label n = A.n;
    std::vector<label> color(size_t(n), -1), mark;
    label nC = 0;
    for (label i = 0; i < n; ++i) {
        for (label k = A.start[i]; k < A.start[i + 1]; ++k) {
            const label c = color[size_t(A.col[k])];
            if (c >= 0) mark[size_t(c)] = i;
        }
        label c = 0;
        while (c < nC && mark[size_t(c)] == i) ++c;
        if (c == nC) {
            ++nC;
            mark.push_back(-1);
        }
        color[size_t(i)] = c;
    }
    w.start.assign(size_t(nC) + 1, 0);
    for (label i = 0; i < n; ++i) ++w.start[size_t(color[size_t(i)]) + 1];
    for (label q = 0; q < nC; ++q) w.start[size_t(q) + 1] += w.start[size_t(q)];
    w.order.assign(size_t(n), 0);
    std::vector<label> pos(w.start.begin(), w.start.end() - 1);
    for (label i = 0; i < n; ++i) w.order[size_t(pos[size_t(color[size_t(i)])]++)] = i;
    w.parallel = n >= kForRangeMinParallel;
    w.built = true;
}

void Gamg::buildChildren(Level& L, label nCoarse) const {
    const label n = label(L.agg.size());
    L.childStart.assign(size_t(nCoarse) + 1, 0);
    for (label i = 0; i < n; ++i) ++L.childStart[size_t(L.agg[size_t(i)]) + 1];
    for (label c = 0; c < nCoarse; ++c) L.childStart[size_t(c) + 1] += L.childStart[size_t(c)];
    L.child.assign(size_t(n), 0);
    std::vector<label> pos(L.childStart.begin(), L.childStart.end() - 1);
    for (label i = 0; i < n; ++i) L.child[size_t(pos[size_t(L.agg[size_t(i)])]++)] = i;   // i artan
}

// Tek Gauss-Seidel taraması (arayüz katkısı b'ye çağıran tarafından eklenmiştir).
void Gamg::sweep(const Level& L, const std::vector<scalar>& b, std::vector<scalar>& x, bool forward) {
    const Csr& A = L.A;
    auto row = [&](label i) {
        scalar v = b[i];
        for (label k = A.start[i]; k < A.start[i + 1]; ++k) v -= A.val[k] * x[A.col[k]];
        x[i] = v / A.diag[i];
    };
    if (opts_.multicolor) {
        // çok renkli: ileri tarama renk 0..C-1, geri tarama C-1..0 (V-döngüsü simetrik kalsın)
        Waves& w = const_cast<Level&>(L).colors;
        if (!w.built) buildColors(A, w);
        const label nCol = label(w.start.size()) - 1;
        const bool par = pool_ && pool_->size() > 1 && w.parallel;
        const int nt = par ? pool_->size() : 1;
        auto run = [&](int tid) {
            for (label q0 = 0; q0 < nCol; ++q0) {
                const label q = forward ? q0 : nCol - 1 - q0;
                const label w0 = w.start[size_t(q)], m = w.start[size_t(q) + 1] - w0;
                label bb, ee;
                ThreadPool::block(m, nt, tid, bb, ee);
                for (label r = w0 + bb; r < w0 + ee; ++r) row(w.order[size_t(r)]);
                if (par) pool_->barrier();
            }
        };
        if (par) pool_->run(run);
        else run(0);
        return;
    }
    if (pool_ && pool_->size() > 1 && A.n >= kForRangeMinParallel) {
        Waves& w = const_cast<Level&>(L).waves[forward ? 0 : 1];
        if (!w.built) buildWaves(A, forward, w);
        if (w.parallel) {
            const label nW = label(w.start.size()) - 1;
            const int nt = pool_->size();
            pool_->run([&](int tid) {
                for (label q = 0; q < nW; ++q) {
                    const label w0 = w.start[size_t(q)], m = w.start[size_t(q) + 1] - w0;
                    label bb, ee;
                    ThreadPool::block(m, nt, tid, bb, ee);
                    for (label r = w0 + bb; r < w0 + ee; ++r) row(w.order[size_t(r)]);
                    pool_->barrier();
                }
            });
            return;
        }
    }
    if (forward) for (label i = 0; i < A.n; ++i) row(i);
    else for (label i = A.n - 1; i >= 0; --i) row(i);
}

// ----------------------------------------------------------------------------------------- paralel yardımcılar
bool Gamg::distributed() const { return comm_ && comm_->size() > 1; }

label Gamg::globalCount(label n) const {
    if (!comm_) return n;
    return label(comm_->allreduceSum((long long)n));
}

void Gamg::haloSend(size_t l, const std::vector<scalar>& x) const {
    std::vector<scalar> buf;
    for (const Iface& f : levels_[l].ifs) {
        buf.resize(f.faceCells.size());
        for (size_t k = 0; k < buf.size(); ++k) buf[k] = x[size_t(f.faceCells[k])];
        comm_->sendVec(f.nbr, kTagHalo, buf);
    }
}

void Gamg::haloRecv(size_t l, std::vector<std::vector<scalar>>& nb) const {
    const auto& ifs = levels_[l].ifs;
    nb.resize(ifs.size());
    for (size_t i = 0; i < ifs.size(); ++i) {
        nb[i] = comm_->recvVec<scalar>(ifs[i].nbr, kTagHalo);
        if (nb[i].size() != ifs[i].faceCells.size()) throw Error("GAMG: arayüz halo boyutu uyuşmuyor");
    }
}

void Gamg::mulFull(size_t l, const std::vector<scalar>& x, std::vector<scalar>& y) const {
    const Level& L = levels_[l];
    if (L.ifs.empty()) {
        L.A.mul(x, y, pool_);
        return;
    }
    double t0 = prof_ ? nowSec() : 0.0;
    haloSend(l, x);
    if (prof_) {
        const double t1 = nowSec();
        prof_->tComm[l] += t1 - t0;
    }
    L.A.mul(x, y, pool_);
    if (prof_) t0 = nowSec();
    haloRecv(l, nb_);
    if (prof_) prof_->tComm[l] += nowSec() - t0;
    for (size_t i = 0; i < L.ifs.size(); ++i) {
        const Iface& f = L.ifs[i];
        for (size_t k = 0; k < f.faceCells.size(); ++k) y[size_t(f.faceCells[k])] += f.coeffs[k] * nb_[i][k];
    }
}

// ince seviye l'nin arayüzlerinden (agg bilinir) seviye l+1 arayüzlerini kur
void Gamg::buildCoarseIfaces(size_t l) {
    Level& F = levels_[l];
    std::vector<Iface> cifs(F.ifs.size());
    // komşunun küme numaralarını al
    for (const Iface& f : F.ifs) {
        std::vector<label> buf(f.faceCells.size());
        for (size_t k = 0; k < buf.size(); ++k) buf[k] = F.agg[size_t(f.faceCells[k])];
        comm_->sendVec(f.nbr, kTagSetup, buf);
    }
    const int me = comm_->rank();
    for (size_t i = 0; i < F.ifs.size(); ++i) {
        Iface& f = F.ifs[i];
        std::vector<label> nbrAgg = comm_->recvVec<label>(f.nbr, kTagSetup);
        if (nbrAgg.size() != f.faceCells.size()) throw Error("GAMG: arayüz kurulum boyutu uyuşmuyor");
        const bool lowSide = me < f.nbr;
        // kanonik anahtar: (düşük rank'ın kümesi, yüksek rank'ın kümesi)
        std::vector<std::pair<std::pair<label, label>, size_t>> keys(nbrAgg.size());
        for (size_t k = 0; k < nbrAgg.size(); ++k) {
            label mine = F.agg[size_t(f.faceCells[k])], theirs = nbrAgg[k];
            keys[k] = {lowSide ? std::make_pair(mine, theirs) : std::make_pair(theirs, mine), k};
        }
        std::sort(keys.begin(), keys.end());
        Iface& c = cifs[i];
        c.nbr = f.nbr;
        f.coarseFace.assign(nbrAgg.size(), -1);
        for (size_t j = 0; j < keys.size(); ++j) {
            if (j == 0 || keys[j].first != keys[j - 1].first) {
                const auto& kk = keys[j].first;
                c.faceCells.push_back(lowSide ? kk.first : kk.second);
                c.nbrCells.push_back(lowSide ? kk.second : kk.first);
            }
            f.coarseFace[keys[j].second] = label(c.faceCells.size()) - 1;
        }
        c.coeffs.assign(c.faceCells.size(), 0.0);
    }
    levels_[l + 1].ifs = std::move(cifs);
}

// işlemci kümelemesi: son dağıtık seviyenin desenini rank 0'a topla, global LDU adreslemesini kur.
// Her rank (satır, sütun rank'ı, sütun) üçlüleri gönderir: köşegen, rank içi CSR girdileri, arayüz girdileri.
void Gamg::setupGather() {
    const Level& C = levels_.back();
    const int P = comm_->size();
    const label me = comm_->rank();
    std::vector<label> pack;
    pack.push_back(C.A.n);
    for (label i = 0; i < C.A.n; ++i) {
        pack.insert(pack.end(), {i, me, i});
        for (label k = C.A.start[i]; k < C.A.start[i + 1]; ++k) pack.insert(pack.end(), {i, me, label(C.A.col[k])});
    }
    for (const Iface& f : C.ifs)
        for (size_t k = 0; k < f.faceCells.size(); ++k) pack.insert(pack.end(), {f.faceCells[k], label(f.nbr), f.nbrCells[k]});
    std::vector<std::vector<label>> all = comm_->gatherVec(pack, 0);
    gatherOffsets_.assign(size_t(P) + 1, 0);
    packKind_.clear();
    packIdx_.clear();
    tail_.reset();
    tailA_.reset();
    if (me == 0) {
        for (int r = 0; r < P; ++r) gatherOffsets_[size_t(r) + 1] = gatherOffsets_[size_t(r)] + all[size_t(r)][0];
        const label N = gatherOffsets_[size_t(P)];
        std::vector<std::pair<label, label>> ent;   // global (satır, sütun), paket sırasıyla
        for (int r = 0; r < P; ++r) {
            const auto& pk = all[size_t(r)];
            for (size_t q = 1; q + 2 < pk.size(); q += 3)
                ent.push_back({gatherOffsets_[size_t(r)] + pk[q], gatherOffsets_[size_t(pk[q + 1])] + pk[q + 2]});
        }
        // yüzler: köşegen dışı girdilerin sırasız çiftleri, (küçük, büyük) artan -> üst üçgen sıra
        std::vector<std::pair<label, label>> faces;
        for (const auto& e : ent)
            if (e.first < e.second) faces.push_back(e);
        std::sort(faces.begin(), faces.end());
        faces.erase(std::unique(faces.begin(), faces.end()), faces.end());
        tailLo_.resize(faces.size());
        tailUp_.resize(faces.size());
        for (size_t f = 0; f < faces.size(); ++f) { tailLo_[f] = faces[f].first; tailUp_[f] = faces[f].second; }
        packKind_.resize(ent.size());
        packIdx_.resize(ent.size());
        for (size_t q = 0; q < ent.size(); ++q) {
            const auto& e = ent[q];
            if (e.first == e.second) { packKind_[q] = 0; packIdx_[q] = e.first; continue; }
            std::pair<label, label> key = e.first < e.second ? e : std::make_pair(e.second, e.first);
            auto it = std::lower_bound(faces.begin(), faces.end(), key);
            if (it == faces.end() || *it != key) throw Error("GAMG: toplanan desen simetrik değil");
            packKind_[q] = e.first < e.second ? 1 : 2;
            packIdx_[q] = label(it - faces.begin());
        }
        tailAddr_.lo = &tailLo_;
        tailAddr_.up = &tailUp_;
        tailAddr_.nCells = N;
        tailA_ = std::make_unique<LduMatrix>(tailAddr_);
        tail_ = std::make_unique<Gamg>();
        tailNeedsBuild_ = true;
    }
    comm_->broadcastVec(gatherOffsets_, 0);
}

// son dağıtık seviyenin katsayılarını rank 0'daki LDU matrise topla ve alt hiyerarşiyi güncelle
void Gamg::gatherValues() {
    const Level& C = levels_.back();
    std::vector<scalar> vals;
    for (label i = 0; i < C.A.n; ++i) {
        vals.push_back(C.A.diag[i]);
        for (label k = C.A.start[i]; k < C.A.start[i + 1]; ++k) vals.push_back(C.A.val[k]);
    }
    for (const Iface& f : C.ifs) vals.insert(vals.end(), f.coeffs.begin(), f.coeffs.end());
    std::vector<std::vector<scalar>> all = comm_->gatherVec(vals, 0);
    if (comm_->rank() != 0) return;
    LduMatrix& T = *tailA_;
    size_t q = 0;
    for (const auto& v : all)
        for (scalar x : v) {
            if (q >= packKind_.size()) throw Error("GAMG: toplanan değer sayısı uyuşmuyor");
            const label k = packKind_[q], i = packIdx_[q];
            if (k == 0) T.diag[size_t(i)] = x;
            else if (k == 1) T.upper[size_t(i)] = x;
            else T.lower[size_t(i)] = x;
            ++q;
        }
    if (q != packKind_.size()) throw Error("GAMG: toplanan değer sayısı uyuşmuyor");
    if (tailNeedsBuild_) {
        tail_->build(T);
        tailNeedsBuild_ = false;
    }
    tail_->updateValues(T);
}

// son dağıtık seviyede "kaba çözüm": rank 0'da seri alt V-döngüsü.
// Toplama: Comm::gatherVec (binomial ağaç). Dağıtma (İP-8a2): aynı binomial ağaçla dilimli saçma — göreli rank q
// (kök 0, q = rank) alt ağacı [q, q + min(enDüşükBit(q), P - q)) rank'larının dilimlerini ebeveyninden alır, her
// çocuğuna (artan sırada) çocuğun alt ağacının bitişik dilimini gönderir ve kendi dilimini tutar. Değerler yalnız
// kopyalanır: sonuç eski yıldız dağıtımıyla bit düzeyinde aynıdır; rank 0'ın gönderim sayısı P-1 -> ceil(log2 P).
void Gamg::gatherSolve(const std::vector<scalar>& b, std::vector<scalar>& x) {
    double t0 = prof_ ? nowSec() : 0.0;
    std::vector<std::vector<scalar>> all = comm_->gatherVec(b, 0);
    const int P = comm_->size();
    const int q = comm_->rank();
    const auto span = [P](int r) { return r == 0 ? P : std::min(Comm::treeLowBit(r), P - r); };
    const auto off = [this](int r) { return gatherOffsets_[size_t(r)]; };
    std::vector<scalar> blk;   // alt ağacın dilimleri: global [off(q), off(q + span(q)))
    if (q == 0) {
        std::vector<scalar> g;
        blk.assign(size_t(gatherOffsets_.back()), 0.0);
        g.reserve(size_t(gatherOffsets_.back()));
        for (const auto& v : all) g.insert(g.end(), v.begin(), v.end());
        if (prof_) {
            const double t1 = nowSec();
            prof_->tGather += t1 - t0;
            t0 = t1;
        }
        tail_->vcycle(0, g, blk);
        if (prof_) {
            const double t1 = nowSec();
            prof_->tTail += t1 - t0;
            t0 = t1;
        }
    } else {
        blk = comm_->recvVec<scalar>(Comm::treeParent(q), kTagCoarse);
        if (blk.size() != size_t(off(q + span(q)) - off(q))) throw Error("GAMG: toplanan seviye dilim boyutu uyuşmuyor");
    }
    const label base = off(q);
    for (int c : Comm::treeChildren(q, P)) {
        std::vector<scalar> sl(blk.begin() + (off(c) - base), blk.begin() + (off(c + span(c)) - base));
        comm_->sendVec(c, kTagCoarse, sl);
    }
    x.assign(blk.begin(), blk.begin() + (off(q + 1) - base));
    if (x.size() != b.size()) throw Error("GAMG: toplanan seviye dilim boyutu uyuşmuyor");
    if (prof_) prof_->tScatter += nowSec() - t0;
}

// ----------------------------------------------------------------------------------------- kurulum
void Gamg::build(const LduMatrix& A) {
    levels_.clear();
    const auto& lo = *A.addr().lo;
    const auto& up = *A.addr().up;
    const label n = A.n();
    if (n >= label(INT32_MAX)) throw Error("GAMG: yerel hücre sayısı 2^31'i aşıyor (32 bit CSR sütun indisi)");
    // seviye 0 CSR deseni
    Level L0;
    Csr& c0 = L0.A;
    c0.n = n;
    c0.start.assign(static_cast<size_t>(n) + 1, 0);
    for (size_t f = 0; f < lo.size(); ++f) { ++c0.start[size_t(lo[f]) + 1]; ++c0.start[size_t(up[f]) + 1]; }
    for (label i = 0; i < n; ++i) c0.start[i + 1] += c0.start[i];
    c0.col.resize(static_cast<size_t>(c0.start[n]));
    c0.val.assign(c0.col.size(), 0.0);
    std::vector<label> fill(c0.start.begin(), c0.start.end() - 1);
    posUpper_.resize(lo.size());
    posLower_.resize(lo.size());
    for (size_t f = 0; f < lo.size(); ++f) {
        posUpper_[f] = fill[lo[f]]; c0.col[size_t(fill[lo[f]]++)] = std::int32_t(up[f]);
        posLower_[f] = fill[up[f]]; c0.col[size_t(fill[up[f]]++)] = std::int32_t(lo[f]);
    }
    c0.diag.assign(static_cast<size_t>(n), 0.0);
    for (size_t f = 0; f < lo.size(); ++f) { c0.val[posUpper_[f]] = A.upper[f]; c0.val[posLower_[f]] = A.lower[f]; }
    c0.diag = A.diag;
    // seviye 0 arayüzleri: komşu hücre indisleri halo ile
    ifSizesBuilt_.clear();
    if (comm_) {
        for (const auto& itf : A.interfaces) {
            Iface f;
            f.nbr = itf.nbrRank;
            f.faceCells = itf.faceCells;
            f.coeffs = itf.coeffs;
            comm_->sendVec(f.nbr, kTagSetup, f.faceCells);
            L0.ifs.push_back(std::move(f));
            ifSizesBuilt_.push_back(itf.faceCells.size());
        }
        for (Iface& f : L0.ifs) {
            f.nbrCells = comm_->recvVec<label>(f.nbr, kTagSetup);
            if (f.nbrCells.size() != f.faceCells.size()) throw Error("GAMG: seviye 0 arayüz boyutu uyuşmuyor");
        }
    }
    levels_.push_back(std::move(L0));

    // kaba seviyeler (durma ölçütü global: tüm rank'larda aynı seviye sayısı). Paralelde dağıtık kabalaşma
    // global boyut gatherMax'a inince durur; gerisi rank 0'da seri alt hiyerarşide.
    label stopAt = kCoarsestMax;
    if (distributed()) stopAt = gatherThreshold(comm_->size());   // İP-8a2: max(4000, 16·P) | OSCAR_AMG_GATHER
    const bool quad = opts_.quadAggregation;
    while (levels_.size() < kMaxLevels && globalCount(levels_.back().A.n) > stopAt) {
        Level& F = levels_.back();
        const Csr& a = F.A;
        std::vector<label> agg;
        label nc = pairMatch(a, agg);
        if (quad && nc > 0) {
            // İP-8a2 dörtlü kümeleme: ilk eşlemenin Galerkin kaba matrisinde (yerel) ikinci ikili eşleme
            Csr t;
            std::vector<label> tIdx;
            coarsePattern(a, agg, nc, t, tIdx);
            for (label i = 0; i < a.n; ++i) {
                const label I = agg[size_t(i)];
                t.diag[size_t(I)] += a.diag[size_t(i)];
                for (label k = a.start[size_t(i)]; k < a.start[size_t(i) + 1]; ++k) {
                    const label ci = tIdx[size_t(k)];
                    if (ci < 0) t.diag[size_t(I)] += a.val[size_t(k)];
                    else t.val[size_t(ci)] += a.val[size_t(k)];
                }
            }
            std::vector<label> agg2;
            const label nc2 = pairMatch(t, agg2);
            for (label& g : agg) g = agg2[size_t(g)];
            nc = nc2;
        }
        const label gnc = globalCount(nc), gn = globalCount(a.n);
        if (scalar(gnc) > 0.85 * scalar(gn) || gnc < 1) break;   // kabalaşma durdu
        Level C;
        coarsePattern(a, agg, nc, C.A, F.coarseIdx);
        F.agg = std::move(agg);
        levels_.push_back(std::move(C));
        if (comm_) buildCoarseIfaces(levels_.size() - 2);
        galerkin(levels_.size() - 2);
    }
    nBuilt_ = n;
    nFacesBuilt_ = lo.size();
    commBuilt_ = comm_;
    nCoarsestGlobal_ = globalCount(levels_.back().A.n);
    quadBuilt_ = quad;
    gN_.resize(levels_.size());
    for (size_t l = 0; l < levels_.size(); ++l) gN_[l] = levels_[l].A.n;
    scaleCut_ = 0;
    if (distributed()) {
        std::vector<long long> g(gN_.begin(), gN_.end());
        comm_->allreduce(g, ReduceOp::Sum);
        for (size_t l = 0; l < g.size(); ++l) gN_[l] = label(g[l]);
        if (!opts_.coarseScaling)
            scaleCut_ = std::max<label>(1, envLabel("OSCAR_AMG_SCALE_CUT", kScaleCutPerRank)) * label(comm_->size());
        setupGather();
        if (tail_) tail_->setOptions(opts_);
    }
    if (std::getenv("OSCAR_AMG_DEBUG") && (!comm_ || comm_->rank() == 0)) {
        std::fprintf(stderr, "GAMG seviyeleri (rank 0):");
        for (auto& L : levels_) std::fprintf(stderr, " %ld", long(L.A.n));
        std::fprintf(stderr, "  | son dağıtık seviye global: %ld\n", long(nCoarsestGlobal_));
        std::fprintf(stderr, "GAMG İP-8a2: kümeleme %s, toplama eşiği %ld, op. karmaşıklığı (rank 0, yerel) %.3f, "
                     "ölçeklemesiz seviye %d\n", quad ? "quad" : "pair", long(stopAt), operatorComplexity(),
                     nUnscaledLevels());
    }
    size_t L = levels_.size();
    r_.assign(L, {}); e_.assign(L, {}); bc_.assign(L, {}); xc_.assign(L, {}); Ae_.assign(L, {});
    for (size_t l = 0; l < L; ++l) {
        size_t m = size_t(levels_[l].A.n);
        r_[l].assign(m, 0); e_[l].assign(m, 0); bc_[l].assign(m, 0); xc_[l].assign(m, 0); Ae_[l].assign(m, 0);
    }
}

void Gamg::galerkin(size_t l) {
    const Level& F = levels_[l];
    Level& CL = levels_[l + 1];
    Csr& c = CL.A;
    std::fill(c.val.begin(), c.val.end(), 0.0);
    std::fill(c.diag.begin(), c.diag.end(), 0.0);
    for (label i = 0; i < F.A.n; ++i) {
        label I = F.agg[i];
        c.diag[I] += F.A.diag[i];
        for (label k = F.A.start[i]; k < F.A.start[i + 1]; ++k) {
            label ci = F.coarseIdx[k];
            if (ci < 0) c.diag[I] += F.A.val[k];
            else c.val[ci] += F.A.val[k];
        }
    }
    // arayüz katsayıları (Galerkin: ince yüz katsayılarının toplamı)
    for (size_t i = 0; i < F.ifs.size(); ++i) {
        const Iface& f = F.ifs[i];
        Iface& ci = CL.ifs[i];
        std::fill(ci.coeffs.begin(), ci.coeffs.end(), 0.0);
        for (size_t k = 0; k < f.coeffs.size(); ++k) ci.coeffs[size_t(f.coarseFace[k])] += f.coeffs[k];
    }
}

void Gamg::updateValues(const LduMatrix& A) {
    Csr& c0 = levels_[0].A;
    for (size_t f = 0; f < posUpper_.size(); ++f) { c0.val[posUpper_[f]] = A.upper[f]; c0.val[posLower_[f]] = A.lower[f]; }
    c0.diag = A.diag;
    for (size_t i = 0; i < levels_[0].ifs.size(); ++i) levels_[0].ifs[i].coeffs = A.interfaces[i].coeffs;
    for (size_t l = 0; l + 1 < levels_.size(); ++l) galerkin(l);
    if (distributed()) gatherValues();
    else factorCoarsest();
}

void Gamg::factorCoarsest() {
    const Csr& c = levels_.back().A;
    const label n = c.n;
    lu_.assign(static_cast<size_t>(n * n), 0.0);
    piv_.resize(static_cast<size_t>(n));
    for (label i = 0; i < n; ++i) {
        lu_[size_t(i * n + i)] = c.diag[i];
        for (label k = c.start[i]; k < c.start[i + 1]; ++k) lu_[size_t(i * n + c.col[k])] += c.val[k];
    }
    for (label k = 0; k < n; ++k) {
        label p = k;
        scalar mx = std::fabs(lu_[size_t(k * n + k)]);
        for (label i = k + 1; i < n; ++i)
            if (std::fabs(lu_[size_t(i * n + k)]) > mx) { mx = std::fabs(lu_[size_t(i * n + k)]); p = i; }
        piv_[k] = p;
        if (p != k)
            for (label j = 0; j < n; ++j) std::swap(lu_[size_t(k * n + j)], lu_[size_t(p * n + j)]);
        scalar d = lu_[size_t(k * n + k)];
        if (std::fabs(d) < 1e-300) { lu_[size_t(k * n + k)] = d = 1e-300; }
        for (label i = k + 1; i < n; ++i) {
            scalar f = lu_[size_t(i * n + k)] / d;
            lu_[size_t(i * n + k)] = f;
            if (f != 0.0)
                for (label j = k + 1; j < n; ++j) lu_[size_t(i * n + j)] -= f * lu_[size_t(k * n + j)];
        }
    }
}

void Gamg::solveCoarsest(const std::vector<scalar>& b, std::vector<scalar>& x) {
    const label n = levels_.back().A.n;
    x = b;
    for (label k = 0; k < n; ++k)
        if (piv_[k] != k) std::swap(x[k], x[piv_[k]]);
    for (label i = 0; i < n; ++i)
        for (label j = 0; j < i; ++j) x[i] -= lu_[size_t(i * n + j)] * x[j];
    for (label i = n - 1; i >= 0; --i) {
        for (label j = i + 1; j < n; ++j) x[i] -= lu_[size_t(i * n + j)] * x[j];
        x[i] /= lu_[size_t(i * n + i)];
    }
}

// ----------------------------------------------------------------------------------------- düzleştirici / döngü
void Gamg::smooth(size_t l, std::vector<scalar>& b, std::vector<scalar>& x, bool forward, int sweeps,
                  bool xIsZero) {
    const Level& L = levels_[l];
    for (int s = 0; s < sweeps; ++s) {
        // rank'lar arası Jacobi: komşu değerleri tarama başında (x = 0 ise arayüz katkısı sıfır, iletişim yok).
        // Etkin sağ taraf yalnız arayüz hücrelerinde b üzerinde yerinde kurulur (tam vektör kopyası yok);
        // özgün değerler yüz sırasıyla saklanır ve ters sırada geri yüklenir (bit düzeyinde aynı b).
        const bool useIf = !L.ifs.empty() && !(xIsZero && s == 0);
        if (useIf) {
            const double t0 = prof_ ? nowSec() : 0.0;
            haloSend(l, x);
            haloRecv(l, nb_);
            if (prof_) prof_->tComm[l] += nowSec() - t0;
            saved_.clear();
            for (size_t i = 0; i < L.ifs.size(); ++i) {
                const Iface& f = L.ifs[i];
                for (size_t k = 0; k < f.faceCells.size(); ++k) {
                    scalar& bv = b[size_t(f.faceCells[k])];
                    saved_.push_back(bv);
                    bv -= f.coeffs[k] * nb_[i][k];
                }
            }
        }
        sweep(L, b, x, forward);
        if (useIf) {
            size_t q = saved_.size();
            for (size_t i = L.ifs.size(); i-- > 0;) {
                const Iface& f = L.ifs[i];
                for (size_t k = f.faceCells.size(); k-- > 0;) b[size_t(f.faceCells[k])] = saved_[--q];
            }
        }
    }
}

void Gamg::vcycle(size_t l, std::vector<scalar>& b, std::vector<scalar>& x) {
    if (l + 1 == levels_.size()) {
        if (distributed()) gatherSolve(b, x);
        else {
            const double t0 = prof_ ? nowSec() : 0.0;
            solveCoarsest(b, x);
            if (prof_) {
                prof_->tLev[l] += nowSec() - t0;
                ++prof_->nVisit[l];
            }
        }
        return;
    }
    double tIn = prof_ ? nowSec() : 0.0;
    if (prof_) ++prof_->nVisit[l];
    const Level& L = levels_[l];
    const Csr& A = L.A;
    forRange(label(x.size()), [&](label i) { x[i] = 0.0; }, pool_);
    smooth(l, b, x, true, 1, true);
    auto& r = r_[l];
    mulFull(l, x, r);
    forRange(A.n, [&](label i) { r[i] = b[i] - r[i]; }, pool_);
    auto& bc = bc_[l + 1];
    const label nCoarse = label(bc.size());
    if (pool_ && pool_->size() > 1 && A.n >= kForRangeMinParallel) {
        // kısıtlama hücre-topla: kaba hücre c = Σ r[i] (i artan) -> seri "bc[agg[i]] += r[i]" ile bit aynı
        Level& Lm = levels_[l];
        if (label(Lm.childStart.size()) != nCoarse + 1) buildChildren(Lm, nCoarse);
        forRange(nCoarse, [&](label c) {
            scalar s = 0.0;
            for (label q = Lm.childStart[size_t(c)]; q < Lm.childStart[size_t(c) + 1]; ++q) s += r[Lm.child[size_t(q)]];
            bc[c] = s;
        }, pool_);
    } else {
        std::fill(bc.begin(), bc.end(), 0.0);
        for (label i = 0; i < A.n; ++i) bc[L.agg[i]] += r[i];
    }
    auto& xc = xc_[l + 1];
    if (prof_) prof_->tLev[l] += nowSec() - tIn;
    vcycle(l + 1, bc, xc);
    if (prof_) tIn = nowSec();
    auto& e = e_[l];
    forRange(A.n, [&](label i) { e[i] = xc[L.agg[i]]; }, pool_);
    if (!scaleLevel(l)) {
        // İP-8a2: kaba dağıtık seviyede ölçekleme kapalı (α = 1; A·e halosu ve indirgeme yok)
        forRange(A.n, [&](label i) { x[i] += e[i]; }, pool_);
    } else {
        // düzeltme ölçekleme (enerji normunda en iyi adım; paralelde global)
        auto& Ae = Ae_[l];
        mulFull(l, e, Ae);
        scalar eAe = dotp(e, Ae), er = dotp(e, r);
        if (comm_) {
            std::vector<scalar> v{eAe, er};
            const double t0 = prof_ ? nowSec() : 0.0;
            comm_->allreduceSum(v);
            if (prof_) prof_->tComm[l] += nowSec() - t0;
            eAe = v[0];
            er = v[1];
        }
        scalar alpha = (eAe > 1e-300 && er > 0) ? er / eAe : 1.0;
        alpha = std::min(std::max(alpha, 0.3), 2.5);
        forRange(A.n, [&](label i) { x[i] += alpha * e[i]; }, pool_);
    }
    smooth(l, b, x, false, 2, false);
    if (prof_) prof_->tLev[l] += nowSec() - tIn;
}

SolveStats Gamg::solve(const LduMatrix& A, std::vector<scalar>& x, const std::vector<scalar>& b,
                       const SolverControls& c) {
    comm_ = A.comm();
    pool_ = A.pool();
    if (!optsExplicit_) opts_ = processDefaults();
    bool rebuild = nBuilt_ != A.n() || nFacesBuilt_ != A.addr().lo->size() || commBuilt_ != comm_ ||
                   quadBuilt_ != opts_.quadAggregation;
    if (comm_) {
        if (ifSizesBuilt_.size() != A.interfaces.size()) rebuild = true;
        else
            for (size_t i = 0; i < A.interfaces.size(); ++i)
                if (ifSizesBuilt_[i] != A.interfaces[i].faceCells.size()) rebuild = true;
        rebuild = comm_->allreduceMax(rebuild ? 1.0 : 0.0) > 0.5;   // toplu karar: hepsi birlikte kurar
    }
    const char* profEnv = std::getenv("OSCAR_AMG_PROFILE");
    const int profLevel = profEnv ? std::atoi(profEnv) : 0;
    if (profLevel > 0 && (!comm_ || comm_->rank() == 0) && !prof_) prof_.reset(new Profile);
    const double tSolve0 = prof_ ? nowSec() : 0.0;
    if (rebuild) build(A);
    updateValues(A);
    if (prof_) {
        prof_->resize(levels_.size());
        prof_->gN = gN_;
        prof_->P = comm_ ? comm_->size() : 1;
        prof_->quad = quadBuilt_;
        prof_->tailLevels = nTailLevels();
        prof_->tailN = distributed() ? nCoarsestGlobal_ : 0;
        prof_->unscaled = nUnscaledLevels();
        prof_->opc = operatorComplexity();
        prof_->bytes = memoryBytes();
    }
    SolveStats st = solveCycles(A, x, b, c);
    if (prof_) {
        prof_->tSolve += nowSec() - tSolve0;
        ++prof_->nSolve;
        prof_->nIter += st.iterations;
        if (profLevel >= 2) prof_->print();
    }
    return st;
}

SolveStats Gamg::solveCycles(const LduMatrix& A, std::vector<scalar>& x, const std::vector<scalar>& b,
                             const SolverControls& c) {
    SolveStats st;
    const size_t n = size_t(A.n());
    std::vector<scalar> r(n), w(n), p(n, 0.0), q(n), rOld(n), wOld(n);
    scalar norm = A.normFactor(x, b);
    A.residual(x, b, r);
    st.initialResidual = st.finalResidual = A.gSum(sumMag(r)) / norm;
    if (st.initialResidual < c.tolerance) return st;
    // paralel: son güncellemenin kalıntı normu bir sonraki yinelemenin (num, den) indirgemesine katılır
    const bool fused = comm_ != nullptr;
    bool pending = false;
    auto converged = [&]() {
        return st.finalResidual < c.tolerance || st.finalResidual < c.relTol * st.initialResidual;
    };
    for (int it = 0; it < c.maxIter; ++it) {
        const double tv0 = prof_ ? nowSec() : 0.0;
        vcycle(0, r, w);
        if (prof_) {
            prof_->tVcycle += nowSec() - tv0;
            ++prof_->nV;
        }
        if (it == 0) {
            p = w;
        } else {   // esnek CG (Polak–Ribière)
            scalar num = 0;
            for (size_t i = 0; i < n; ++i) num += w[i] * (r[i] - rOld[i]);
            scalar den = dotp(wOld, rOld);
            if (fused) {
                std::vector<scalar> red{num, den, pending ? sumMag(r) : 0.0};
                comm_->allreduceSum(red);
                num = red[0];
                den = red[1];
                if (pending) {
                    pending = false;
                    st.finalResidual = red[2] / norm;
                    if (converged()) break;
                }
            }
            scalar beta = num / (den + 1e-300);
            if (beta < 0) beta = 0;
            forRange(label(n), [&](label i) { p[i] = w[i] + beta * p[i]; }, pool_);
        }
        A.Amul(p, q);
        scalar pq = dotp(p, q), pr = dotp(p, r);
        if (fused) {
            std::vector<scalar> red{pq, pr};
            comm_->allreduceSum(red);
            pq = red[0];
            pr = red[1];
        }
        if (std::fabs(pq) < 1e-300) break;
        scalar alpha = pr / pq;
        // rOld <- r, wOld <- w kopyasız (takas): w bir sonraki V-döngüsünde baştan yazılır; r eski değerinden yeniden
        // hesaplanır (r_yeni = r_eski - α q, aynı işlem -> bit aynı)
        rOld.swap(r);
        wOld.swap(w);
        forRange(label(n), [&](label i) {
            x[i] += alpha * p[i];
            r[i] = rOld[i] - alpha * q[i];
        }, pool_);
        st.iterations = it + 1;
        if (fused) {
            pending = true;
            continue;
        }
        st.finalResidual = sumMag(r) / norm;
        if (converged()) break;
    }
    if (pending) st.finalResidual = A.gSum(sumMag(r)) / norm;
    return st;
}

}  // namespace oscar
