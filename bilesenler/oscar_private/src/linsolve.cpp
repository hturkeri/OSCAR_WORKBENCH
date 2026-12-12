#include "linsolve.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>

#include "comm.hpp"
#include "core/forRange.hpp"
#include "decomp.hpp"

namespace oscar {

LduMatrix::LduMatrix(const LduAddr& a) : a_(a) {
    diag.assign(static_cast<size_t>(a.nCells), 0.0);
    upper.assign(a.lo->size(), 0.0);
    lower.assign(a.lo->size(), 0.0);
}

std::vector<LduInterface> makeInterfaces(const std::vector<ProcPatch>& procPatches) {
    std::vector<LduInterface> out;
    out.reserve(procPatches.size());
    for (const ProcPatch& pp : procPatches) {
        LduInterface li;
        li.nbrRank = pp.nbrRank;
        li.faceCells = pp.faceCells;
        li.coeffs.assign(pp.faceCells.size(), 0.0);
        out.push_back(std::move(li));
    }
    return out;
}

void LduMatrix::zero() {
    std::fill(diag.begin(), diag.end(), 0.0);
    std::fill(upper.begin(), upper.end(), 0.0);
    std::fill(lower.begin(), lower.end(), 0.0);
    for (auto& i : interfaces) std::fill(i.coeffs.begin(), i.coeffs.end(), 0.0);
}

// ----------------------------------------------------------------------------------------- arayüz / indirgeme
// Gönderimler tamponludur: önce tüm komşulara gönder, yerel işi yap, sonra al (iletişim/hesap örtüşmesi).
void LduMatrix::sendInterfaces(const std::vector<scalar>& x) const {
    if (!comm_) return;
    std::vector<scalar>& buf = sendBuf_;   // tampon yeniden kullanılır (send veriyi kopyalar)
    for (const auto& itf : interfaces) {
        buf.resize(itf.faceCells.size());
        for (size_t k = 0; k < buf.size(); ++k) buf[k] = x[size_t(itf.faceCells[k])];
        comm_->sendVec(itf.nbrRank, haloTag_, buf);
    }
}

void LduMatrix::recvAddInterfaces(std::vector<scalar>& y) const {
    if (!comm_) return;
    for (const auto& itf : interfaces) {
        // recv() tek ayırma yapar; veri yeniden kullanılan recvBuf_'a kopyalanır (her çağrıda ikinci vector ayrılmaz)
        const std::vector<char> raw = comm_->recv(itf.nbrRank, haloTag_);
        const size_t m = itf.faceCells.size();
        if (raw.size() != m * sizeof(scalar))
            throw Error("LduMatrix: arayüz boyutu uyuşmuyor (rank " + std::to_string(comm_->rank()) + " <- " +
                        std::to_string(itf.nbrRank) + ")");
        recvBuf_.resize(m);
        if (m) std::memcpy(recvBuf_.data(), raw.data(), raw.size());
        for (size_t k = 0; k < m; ++k) y[size_t(itf.faceCells[k])] += itf.coeffs[k] * recvBuf_[k];
    }
}

void LduMatrix::exchangeInterfaces(const std::vector<scalar>& x, std::vector<std::vector<scalar>>& nbr) const {
    nbr.resize(interfaces.size());
    if (!comm_) {
        for (auto& v : nbr) v.clear();
        return;
    }
    sendInterfaces(x);
    for (size_t i = 0; i < interfaces.size(); ++i) {
        const std::vector<char> raw = comm_->recv(interfaces[i].nbrRank, haloTag_);
        const size_t m = interfaces[i].faceCells.size();
        if (raw.size() != m * sizeof(scalar))
            throw Error("LduMatrix: arayüz boyutu uyuşmuyor (rank " + std::to_string(comm_->rank()) + " <- " +
                        std::to_string(interfaces[i].nbrRank) + ")");
        nbr[i].resize(m);   // çağıranın tamponu: kapasite korunur (GS taramaları arasında yeniden ayırma yok)
        if (m) std::memcpy(nbr[i].data(), raw.data(), raw.size());
    }
}

void LduMatrix::interfaceMul(const std::vector<scalar>& x, std::vector<scalar>& y) const {
    if (!comm_) return;
    sendInterfaces(x);
    recvAddInterfaces(y);
}

scalar LduMatrix::gSum(scalar v) const { return comm_ ? comm_->allreduceSum(v) : v; }

void LduMatrix::gSum(std::vector<scalar>& v) const {
    if (comm_) comm_->allreduceSum(v);
}

const std::vector<label>& LduMatrix::gatherAddr() const {
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    if (gFor_ == a_.lo && gForN_ == l.size() && !gStart_.empty()) return gFace_;
    const label n = a_.nCells, nf = label(l.size());
    gStart_.assign(size_t(n) + 1, 0);
    for (label f = 0; f < nf; ++f) {
        ++gStart_[size_t(l[f]) + 1];
        ++gStart_[size_t(u[f]) + 1];
    }
    for (label c = 0; c < n; ++c) gStart_[size_t(c) + 1] += gStart_[size_t(c)];
    gFace_.assign(size_t(gStart_.back()), 0);
    std::vector<label> pos(gStart_.begin(), gStart_.end() - 1);
    for (label f = 0; f < nf; ++f) {   // f artan -> her hücrenin listesi f artan
        gFace_[size_t(pos[size_t(l[f])]++)] = f << 1;         // sahip: upper[f] * x[komşu]
        gFace_[size_t(pos[size_t(u[f])]++)] = (f << 1) | 1;   // komşu: lower[f] * x[sahip]
    }
    gFor_ = a_.lo;
    gForN_ = l.size();
    return gFace_;
}

void LduMatrix::Amul(const std::vector<scalar>& x, std::vector<scalar>& y) const {
    sendInterfaces(x);
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    const label n = a_.nCells, nf = label(l.size());
    y.resize(static_cast<size_t>(n));
    if (pool_ && pool_->size() > 1 && n >= kForRangeMinParallel) {
        // hücre-topla: hücre c'nin satırı köşegenle başlar, yüzleri artan sırada eklenir -> seri döngüyle bit aynı
        const std::vector<label>& gf = gatherAddr();
        forRange(n, [&](label c) {
            scalar s = diag[c] * x[c];
            for (label q = gStart_[size_t(c)]; q < gStart_[size_t(c) + 1]; ++q) {
                const label e = gf[size_t(q)], f = e >> 1;
                s += (e & 1) ? lower[f] * x[l[f]] : upper[f] * x[u[f]];
            }
            y[c] = s;
        }, pool_);
    } else {
        for (label c = 0; c < n; ++c) y[c] = diag[c] * x[c];
        for (label f = 0; f < nf; ++f) {
            y[l[f]] += upper[f] * x[u[f]];
            y[u[f]] += lower[f] * x[l[f]];
        }
    }
    recvAddInterfaces(y);
}

void LduMatrix::offDiagMul(const std::vector<scalar>& x, std::vector<scalar>& out) const {
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    const label nf = label(l.size());
    out.assign(static_cast<size_t>(a_.nCells), 0.0);
    for (label f = 0; f < nf; ++f) {
        out[l[f]] += upper[f] * x[u[f]];
        out[u[f]] += lower[f] * x[l[f]];
    }
}

void LduMatrix::residual(const std::vector<scalar>& x, const std::vector<scalar>& b, std::vector<scalar>& r) const {
    Amul(x, r);
    forRange(label(r.size()), [&](label c) { r[c] = b[c] - r[c]; }, pool_);
}

scalar LduMatrix::normFactor(const std::vector<scalar>& x, const std::vector<scalar>& b) const {
    const label n = a_.nCells;
    scalar xRef = 0;
    for (label c = 0; c < n; ++c) xRef += x[c];
    scalar nTot = scalar(std::max<label>(1, n));
    if (comm_) {   // global ortalama
        std::vector<scalar> v{xRef, scalar(n)};
        comm_->allreduceSum(v);
        xRef = v[0];
        nTot = std::max<scalar>(1.0, v[1]);
    }
    xRef /= nTot;
    std::vector<scalar> Ax, ArefV(static_cast<size_t>(n), xRef), Aref;
    Amul(x, Ax);
    Amul(ArefV, Aref);
    scalar s = 0;
    for (label c = 0; c < n; ++c) s += std::fabs(Ax[c] - Aref[c]) + std::fabs(b[c] - Aref[c]);
    return gSum(s) + 1e-20;
}

// normFactor(x,b) + residual(x,b,r) + ilk kalıntı normu BİRLEŞİK: normFactor'ın sonundaki Amul(x) sonucu r'ye
// yeniden kullanılır (ikinci Amul/halo yok) ve ||r||_1 ile normFactor toplamı AYNI allreduce'ta indirgenir.
// Her skaler için yerel toplama sırası ve ağaç sırası normFactor()/residual()/gSum() ile aynıdır -> bitler aynı.
// Toplu işlemdir (tüm rank'lar aynı sırada çağırmalı). res0 = ||r||_1 / norm.
scalar LduMatrix::startResidual(const std::vector<scalar>& x, const std::vector<scalar>& b, std::vector<scalar>& r,
                                scalar& res0) const {
    const label n = a_.nCells;
    scalar xRef = 0;
    for (label c = 0; c < n; ++c) xRef += x[c];
    scalar nTot = scalar(std::max<label>(1, n));
    if (comm_) {   // global ortalama
        redBuf_.resize(2);
        redBuf_[0] = xRef;
        redBuf_[1] = scalar(n);
        comm_->allreduceSum(redBuf_);
        xRef = redBuf_[0];
        nTot = std::max<scalar>(1.0, redBuf_[1]);
    }
    xRef /= nTot;
    std::vector<scalar> ArefV(static_cast<size_t>(n), xRef), Aref;
    Amul(x, r);   // r = A x (geçici)
    Amul(ArefV, Aref);
    scalar s = 0;
    for (label c = 0; c < n; ++c) s += std::fabs(r[c] - Aref[c]) + std::fabs(b[c] - Aref[c]);
    for (size_t c = 0; c < r.size(); ++c) r[c] = b[c] - r[c];
    scalar rs = 0;
    for (scalar v : r) rs += std::fabs(v);
    if (comm_) {
        redBuf_.resize(2);
        redBuf_[0] = s;
        redBuf_[1] = rs;
        comm_->allreduceSum(redBuf_);
        s = redBuf_[0];
        rs = redBuf_[1];
    }
    const scalar norm = s + 1e-20;
    res0 = rs / norm;
    return norm;
}

static scalar sumMag(const std::vector<scalar>& v) {
    scalar s = 0;
    for (scalar x : v) s += std::fabs(x);
    return s;
}

static scalar dotp(const std::vector<scalar>& a, const std::vector<scalar>& b) {
    scalar s = 0;
    for (size_t i = 0; i < a.size(); ++i) s += a[i] * b[i];
    return s;
}

SolveStats LduMatrix::solve(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const {
    std::string m = c.method;
    if (m == "auto") m = symmetric ? "PCG" : "PBiCGStab";
    if (m == "PCG") return pcg(x, b, c);
    if (m == "GaussSeidel" || m == "smoothSolver") return gaussSeidel(x, b, c);
    return bicgstab(x, b, c);
}

// ----------------------------------------------------------------------------------------- önkoşullayıcılar
// DIC: simetrik matris için eksik Cholesky (köşegen tabanlı)
void LduMatrix::dicFactor(std::vector<scalar>& rD) const {
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    rD = diag;
    for (size_t f = 0; f < l.size(); ++f) rD[u[f]] -= upper[f] * upper[f] / rD[l[f]];
    for (auto& v : rD) v = 1.0 / (std::fabs(v) > VSMALL ? v : VSMALL);
}

void LduMatrix::dicPrecond(const std::vector<scalar>& rD, const std::vector<scalar>& r, std::vector<scalar>& w) const {
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    const label nf = label(l.size());
    for (size_t c = 0; c < r.size(); ++c) w[c] = rD[c] * r[c];
    for (label f = 0; f < nf; ++f) w[u[f]] -= rD[u[f]] * upper[f] * w[l[f]];
    for (label f = nf - 1; f >= 0; --f) w[l[f]] -= rD[l[f]] * upper[f] * w[u[f]];
}

// DILU: asimetrik matris için eksik LU (köşegen tabanlı)
void LduMatrix::diluFactor(std::vector<scalar>& rD) const {
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    rD = diag;
    for (size_t f = 0; f < l.size(); ++f) rD[u[f]] -= upper[f] * lower[f] / rD[l[f]];
    for (auto& v : rD) v = 1.0 / (std::fabs(v) > VSMALL ? v : VSMALL);
}

void LduMatrix::diluPrecond(const std::vector<scalar>& rD, const std::vector<scalar>& r, std::vector<scalar>& w) const {
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    const label nf = label(l.size());
    for (size_t c = 0; c < r.size(); ++c) w[c] = rD[c] * r[c];
    for (label f = 0; f < nf; ++f) w[u[f]] -= rD[u[f]] * lower[f] * w[l[f]];
    for (label f = nf - 1; f >= 0; --f) w[l[f]] -= rD[l[f]] * upper[f] * w[u[f]];
}

// ----------------------------------------------------------------------------------------- PCG (DIC)
// Paralel kipte (comm_ != nullptr) indirgemeler birleştirilir: bir güncellemenin kalıntı normu bir sonraki
// yinelemenin ilk nokta çarpımıyla aynı allreduce'ta toplanır ("bekleyen denetim"). Yerel aritmetik ve
// yakınsama kararları seri yolla aynıdır; yalnız senkronizasyon sayısı azalır (PCG: 3 -> 2, PBiCGStab: 5 -> 3).
SolveStats LduMatrix::pcg(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const {
    SolveStats st;
    const size_t n = size_t(a_.nCells);
    std::vector<scalar> r(n), w(n), p(n, 0.0), q(n), rD;
    scalar res0 = 0;
    const scalar norm = startResidual(x, b, r, res0);
    st.initialResidual = st.finalResidual = res0;
    if (st.initialResidual < c.tolerance) return st;
    dicFactor(rD);
    const bool fused = comm_ != nullptr;
    bool pending = false;   // son güncellemenin kalıntı denetimi henüz yapılmadı (yalnız paralel)
    auto converged = [&]() {
        return st.finalResidual < c.tolerance || st.finalResidual < c.relTol * st.initialResidual;
    };
    scalar wArAold = 0;
    for (int it = 0; it < c.maxIter; ++it) {
        dicPrecond(rD, r, w);
        scalar wArA = dotp(w, r);
        if (fused) {
            redBuf_.resize(2);
            redBuf_[0] = wArA;
            redBuf_[1] = pending ? sumMag(r) : 0.0;
            comm_->allreduceSum(redBuf_);
            wArA = redBuf_[0];
            if (pending) {
                pending = false;
                st.finalResidual = redBuf_[1] / norm;
                if (converged()) break;
            }
        }
        if (it == 0) p = w;
        else {
            scalar beta = wArA / (wArAold + VSMALL);
            for (size_t i = 0; i < n; ++i) p[i] = w[i] + beta * p[i];
        }
        wArAold = wArA;
        Amul(p, q);
        scalar pq = gSum(dotp(p, q));
        if (std::fabs(pq) < VSMALL) break;
        scalar alpha = wArA / pq;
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
    if (pending) st.finalResidual = gSum(sumMag(r)) / norm;
    return st;
}

// ----------------------------------------------------------------------------------------- PBiCGStab (DILU)
SolveStats LduMatrix::bicgstab(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const {
    SolveStats st;
    const size_t n = size_t(a_.nCells);
    std::vector<scalar> r(n), r0(n), p(n, 0.0), v(n, 0.0), y(n), s(n), z(n), t(n), rD;
    scalar res0 = 0;
    const scalar norm = startResidual(x, b, r, res0);
    st.initialResidual = st.finalResidual = res0;
    if (st.initialResidual < c.tolerance) return st;
    diluFactor(rD);
    r0 = r;
    const bool fused = comm_ != nullptr;
    bool pending = false;
    auto converged = [&](scalar res) { return res < c.tolerance || res < c.relTol * st.initialResidual; };
    scalar rho = 1, alpha = 1, omega = 1;
    for (int it = 0; it < c.maxIter; ++it) {
        scalar rhoNew = dotp(r0, r);
        if (fused) {
            redBuf_.resize(2);
            redBuf_[0] = rhoNew;
            redBuf_[1] = pending ? sumMag(r) : 0.0;
            comm_->allreduceSum(redBuf_);
            rhoNew = redBuf_[0];
            if (pending) {
                pending = false;
                st.finalResidual = redBuf_[1] / norm;
                if (converged(st.finalResidual)) break;
                if (omega == 0.0) break;
            }
        }
        if (std::fabs(rhoNew) < 1e-300) break;
        if (it == 0) p = r;
        else {
            scalar beta = (rhoNew / rho) * (alpha / omega);
            for (size_t i = 0; i < n; ++i) p[i] = r[i] + beta * (p[i] - omega * v[i]);
        }
        rho = rhoNew;
        diluPrecond(rD, p, y);
        Amul(y, v);
        scalar r0v = gSum(dotp(r0, v));
        if (std::fabs(r0v) < 1e-300) break;
        alpha = rho / r0v;
        for (size_t i = 0; i < n; ++i) s[i] = r[i] - alpha * v[i];
        st.iterations = it + 1;
        scalar sres;
        if (fused) {
            // s-kalıntı denetimi t = A M⁻¹ s ile aynı indirgemede (son yinelemede bir önkoşul+Amul boşa gider)
            diluPrecond(rD, s, z);
            Amul(z, t);
            redBuf_.resize(3);
            redBuf_[0] = sumMag(s);
            redBuf_[1] = dotp(t, t);
            redBuf_[2] = dotp(t, s);
            comm_->allreduceSum(redBuf_);
            sres = redBuf_[0] / norm;
            if (converged(sres)) {
                for (size_t i = 0; i < n; ++i) x[i] += alpha * y[i];
                st.finalResidual = sres;
                break;
            }
            omega = redBuf_[1] > 1e-300 ? redBuf_[2] / redBuf_[1] : 0.0;
        } else {
            sres = sumMag(s) / norm;
            if (converged(sres)) {
                for (size_t i = 0; i < n; ++i) x[i] += alpha * y[i];
                st.finalResidual = sres;
                break;
            }
            diluPrecond(rD, s, z);
            Amul(z, t);
            scalar tt = dotp(t, t);
            omega = tt > 1e-300 ? dotp(t, s) / tt : 0.0;
        }
        for (size_t i = 0; i < n; ++i) {
            x[i] += alpha * y[i] + omega * z[i];
            r[i] = s[i] - omega * t[i];
        }
        if (fused) {
            pending = true;
            continue;
        }
        st.finalResidual = sumMag(r) / norm;
        if (converged(st.finalResidual)) break;
        if (omega == 0.0) break;
    }
    if (pending) st.finalResidual = gSum(sumMag(r)) / norm;
    return st;
}

// ----------------------------------------------------------------------------------------- simetrik Gauss-Seidel
SolveStats LduMatrix::gaussSeidel(std::vector<scalar>& x, const std::vector<scalar>& b, const SolverControls& c) const {
    SolveStats st;
    const label n = a_.nCells;
    const auto& l = *a_.lo;
    const auto& u = *a_.up;
    // hücre -> (komşu, katsayı) listesi (CSR)
    std::vector<label> start(static_cast<size_t>(n) + 1, 0);
    for (size_t f = 0; f < l.size(); ++f) { ++start[size_t(l[f]) + 1]; ++start[size_t(u[f]) + 1]; }
    for (label i = 0; i < n; ++i) start[size_t(i) + 1] += start[size_t(i)];
    std::vector<label> nb(static_cast<size_t>(start[size_t(n)])), fill(start.begin(), start.end() - 1);
    std::vector<scalar> cf(nb.size());
    for (size_t f = 0; f < l.size(); ++f) {
        nb[size_t(fill[l[f]])] = u[f]; cf[size_t(fill[l[f]]++)] = upper[f];
        nb[size_t(fill[u[f]])] = l[f]; cf[size_t(fill[u[f]]++)] = lower[f];
    }
    std::vector<scalar> r(static_cast<size_t>(n));
    scalar res0 = 0;
    const scalar norm = startResidual(x, b, r, res0);
    st.initialResidual = st.finalResidual = res0;
    if (st.initialResidual < c.tolerance) return st;
    // paralel: arayüz komşu değerleri tarama başında alınır (rank'lar arası Jacobi), etkin sağ taraf bEff
    const std::vector<scalar>* rhs = &b;
    std::vector<scalar> bEff;
    std::vector<std::vector<scalar>> nbr;
    auto updateRhs = [&]() {
        if (!comm_) return;
        exchangeInterfaces(x, nbr);
        bEff = b;
        for (size_t i = 0; i < interfaces.size(); ++i)
            for (size_t k = 0; k < nbr[i].size(); ++k)
                bEff[size_t(interfaces[i].faceCells[k])] -= interfaces[i].coeffs[k] * nbr[i][k];
        rhs = &bEff;
    };
    auto sweep = [&](label cc) {
        scalar s = (*rhs)[cc];
        for (label k = start[cc]; k < start[cc + 1]; ++k) s -= cf[k] * x[nb[k]];
        x[cc] = s / diag[cc];
    };
    for (int it = 0; it < c.maxIter; ++it) {
        updateRhs();
        for (label cc = 0; cc < n; ++cc) sweep(cc);
        updateRhs();
        for (label cc = n - 1; cc >= 0; --cc) sweep(cc);
        st.iterations = it + 1;
        if ((it + 1) % 2 == 0 || it + 1 == c.maxIter) {
            residual(x, b, r);
            st.finalResidual = gSum(sumMag(r)) / norm;
            if (st.finalResidual < c.tolerance || st.finalResidual < c.relTol * st.initialResidual) break;
        }
    }
    return st;
}

}  // namespace oscar
