#include "amg.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <utility>

#include "comm.hpp"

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
}  // namespace

void Gamg::Csr::mul(const std::vector<scalar>& x, std::vector<scalar>& y) const {
    y.resize(static_cast<size_t>(n));
    for (label i = 0; i < n; ++i) {
        scalar s = diag[i] * x[i];
        for (label k = start[i]; k < start[i + 1]; ++k) s += val[k] * x[col[k]];
        y[i] = s;
    }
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
        L.A.mul(x, y);
        return;
    }
    haloSend(l, x);
    L.A.mul(x, y);
    haloRecv(l, nb_);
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
        for (label k = C.A.start[i]; k < C.A.start[i + 1]; ++k) pack.insert(pack.end(), {i, me, C.A.col[k]});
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

// son dağıtık seviyede "kaba çözüm": rank 0'da seri alt V-döngüsü
void Gamg::gatherSolve(const std::vector<scalar>& b, std::vector<scalar>& x) {
    std::vector<std::vector<scalar>> all = comm_->gatherVec(b, 0);
    const int P = comm_->size();
    if (comm_->rank() == 0) {
        std::vector<scalar> g, xg(size_t(gatherOffsets_.back()), 0.0);
        g.reserve(size_t(gatherOffsets_.back()));
        for (const auto& v : all) g.insert(g.end(), v.begin(), v.end());
        tail_->vcycle(0, g, xg);
        for (int r = 1; r < P; ++r) {
            std::vector<scalar> sl(xg.begin() + gatherOffsets_[size_t(r)], xg.begin() + gatherOffsets_[size_t(r) + 1]);
            comm_->sendVec(r, kTagCoarse, sl);
        }
        x.assign(xg.begin(), xg.begin() + gatherOffsets_[1]);
    } else {
        x = comm_->recvVec<scalar>(0, kTagCoarse);
        if (x.size() != b.size()) throw Error("GAMG: toplanan seviye dilim boyutu uyuşmuyor");
    }
}

// ----------------------------------------------------------------------------------------- kurulum
void Gamg::build(const LduMatrix& A) {
    levels_.clear();
    const auto& lo = *A.addr().lo;
    const auto& up = *A.addr().up;
    const label n = A.n();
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
        posUpper_[f] = fill[lo[f]]; c0.col[size_t(fill[lo[f]]++)] = up[f];
        posLower_[f] = fill[up[f]]; c0.col[size_t(fill[up[f]]++)] = lo[f];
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
    if (distributed()) {
        stopAt = kGatherMaxDefault;
        if (const char* e = std::getenv("OSCAR_AMG_GATHER")) stopAt = std::max<label>(kCoarsestMax, std::atol(e));
    }
    while (levels_.size() < kMaxLevels && globalCount(levels_.back().A.n) > stopAt) {
        Level& F = levels_.back();
        const Csr& a = F.A;
        // ikili eşleme: en güçlü (en negatif) bağlantılı eşlenmemiş komşu (yalnız rank içi)
        std::vector<label> agg(static_cast<size_t>(a.n), -1);
        label nc = 0;
        for (label i = 0; i < a.n; ++i) {
            if (agg[i] >= 0) continue;
            label best = -1;
            scalar bestS = 0;
            for (label k = a.start[i]; k < a.start[i + 1]; ++k) {
                label j = a.col[k];
                scalar s = -a.val[k];
                if (agg[j] < 0 && j != i && s > bestS) { bestS = s; best = j; }
            }
            if (best >= 0) {
                agg[i] = agg[best] = nc++;
            } else {
                // eşleşecek komşu yok: en güçlü komşunun kümesine katıl (yoksa tekil kal)
                label bj = -1;
                bestS = 0;
                for (label k = a.start[i]; k < a.start[i + 1]; ++k) {
                    scalar s = -a.val[k];
                    if (s > bestS && agg[a.col[k]] >= 0) { bestS = s; bj = a.col[k]; }
                }
                agg[i] = bj >= 0 ? agg[bj] : nc++;
            }
        }
        const label gnc = globalCount(nc), gn = globalCount(a.n);
        if (scalar(gnc) > 0.85 * scalar(gn) || gnc < 1) break;   // kabalaşma durdu
        // kaba desen: her kaba satır için komşu kümeleri
        std::vector<std::vector<label>> members(static_cast<size_t>(nc));
        for (label i = 0; i < a.n; ++i) members[agg[i]].push_back(i);
        Level C;
        Csr& c = C.A;
        c.n = nc;
        c.start.assign(static_cast<size_t>(nc) + 1, 0);
        std::vector<label> marker(static_cast<size_t>(nc), -1);
        F.coarseIdx.assign(a.col.size(), -1);
        for (label I = 0; I < nc; ++I) {
            label rowStart = label(c.col.size());
            c.start[I] = rowStart;
            for (label i : members[I])
                for (label k = a.start[i]; k < a.start[i + 1]; ++k) {
                    label J = agg[a.col[k]];
                    if (J == I) { F.coarseIdx[k] = -1; continue; }
                    if (marker[J] < rowStart) {
                        marker[J] = label(c.col.size());
                        c.col.push_back(J);
                    }
                    F.coarseIdx[k] = marker[J];
                }
        }
        c.start[nc] = label(c.col.size());
        c.val.assign(c.col.size(), 0.0);
        c.diag.assign(static_cast<size_t>(nc), 0.0);
        F.agg = std::move(agg);
        levels_.push_back(std::move(C));
        if (comm_) buildCoarseIfaces(levels_.size() - 2);
        galerkin(levels_.size() - 2);
    }
    nBuilt_ = n;
    nFacesBuilt_ = lo.size();
    commBuilt_ = comm_;
    nCoarsestGlobal_ = globalCount(levels_.back().A.n);
    if (distributed()) setupGather();
    if (std::getenv("OSCAR_AMG_DEBUG") && (!comm_ || comm_->rank() == 0)) {
        std::fprintf(stderr, "GAMG seviyeleri (rank 0):");
        for (auto& L : levels_) std::fprintf(stderr, " %ld", long(L.A.n));
        std::fprintf(stderr, "  | son dağıtık seviye global: %ld\n", long(nCoarsestGlobal_));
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
    const Csr& A = L.A;
    for (int s = 0; s < sweeps; ++s) {
        // rank'lar arası Jacobi: komşu değerleri tarama başında (x = 0 ise arayüz katkısı sıfır, iletişim yok).
        // Etkin sağ taraf yalnız arayüz hücrelerinde b üzerinde yerinde kurulur (tam vektör kopyası yok);
        // özgün değerler yüz sırasıyla saklanır ve ters sırada geri yüklenir (bit düzeyinde aynı b).
        const bool useIf = !L.ifs.empty() && !(xIsZero && s == 0);
        if (useIf) {
            haloSend(l, x);
            haloRecv(l, nb_);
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
        if (forward) {
            for (label i = 0; i < A.n; ++i) {
                scalar v = b[i];
                for (label k = A.start[i]; k < A.start[i + 1]; ++k) v -= A.val[k] * x[A.col[k]];
                x[i] = v / A.diag[i];
            }
        } else {
            for (label i = A.n - 1; i >= 0; --i) {
                scalar v = b[i];
                for (label k = A.start[i]; k < A.start[i + 1]; ++k) v -= A.val[k] * x[A.col[k]];
                x[i] = v / A.diag[i];
            }
        }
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
        else solveCoarsest(b, x);
        return;
    }
    const Level& L = levels_[l];
    const Csr& A = L.A;
    std::fill(x.begin(), x.end(), 0.0);
    smooth(l, b, x, true, 1, true);
    auto& r = r_[l];
    mulFull(l, x, r);
    for (label i = 0; i < A.n; ++i) r[i] = b[i] - r[i];
    auto& bc = bc_[l + 1];
    std::fill(bc.begin(), bc.end(), 0.0);
    for (label i = 0; i < A.n; ++i) bc[L.agg[i]] += r[i];
    auto& xc = xc_[l + 1];
    vcycle(l + 1, bc, xc);
    auto& e = e_[l];
    for (label i = 0; i < A.n; ++i) e[i] = xc[L.agg[i]];
    // düzeltme ölçekleme (enerji normunda en iyi adım; paralelde global)
    auto& Ae = Ae_[l];
    mulFull(l, e, Ae);
    scalar eAe = dotp(e, Ae), er = dotp(e, r);
    if (comm_) {
        std::vector<scalar> v{eAe, er};
        comm_->allreduceSum(v);
        eAe = v[0];
        er = v[1];
    }
    scalar alpha = (eAe > 1e-300 && er > 0) ? er / eAe : 1.0;
    alpha = std::min(std::max(alpha, 0.3), 2.5);
    for (label i = 0; i < A.n; ++i) x[i] += alpha * e[i];
    smooth(l, b, x, false, 2, false);
}

SolveStats Gamg::solve(const LduMatrix& A, std::vector<scalar>& x, const std::vector<scalar>& b,
                       const SolverControls& c) {
    comm_ = A.comm();
    bool rebuild = nBuilt_ != A.n() || nFacesBuilt_ != A.addr().lo->size() || commBuilt_ != comm_;
    if (comm_) {
        if (ifSizesBuilt_.size() != A.interfaces.size()) rebuild = true;
        else
            for (size_t i = 0; i < A.interfaces.size(); ++i)
                if (ifSizesBuilt_[i] != A.interfaces[i].faceCells.size()) rebuild = true;
        rebuild = comm_->allreduceMax(rebuild ? 1.0 : 0.0) > 0.5;   // toplu karar: hepsi birlikte kurar
    }
    if (rebuild) build(A);
    updateValues(A);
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
        vcycle(0, r, w);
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
            for (size_t i = 0; i < n; ++i) p[i] = w[i] + beta * p[i];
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
        rOld = r;
        wOld = w;
        for (size_t i = 0; i < n; ++i) {
            x[i] += alpha * p[i];
            r[i] -= alpha * q[i];
        }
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
