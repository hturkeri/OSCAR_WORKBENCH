// OSCAR Private — Solver: gradyanlar (LSQ, Green–Gauss, sınırlayıcı).
// İP-8b0: solver.cpp'den mekanik taşıma. İP-8b2: dağıtık biçim ("yüz-hesapla, hücre-topla").
//
// Toplama (gather) sözleşmesi: yüz katkıları yüz dizilerine yazılır (yarışsız), hücreler katkıları KANONİK CSR sırasıyla
// (gatherCsr(): paralelde ParContext::cellFaceIdx — global yüz artan, iç < sınır; seride buildLsq'te kurulan eşdeğeri —
// yerel yüz f artan) aynı ifadelerle toplar. Bu sıra, eski "for f<nI: a[o]+=, a[n]-=; for f>=nI: a[o]+=" saçma
// döngüsünün hücre başına toplama sırasıdır -> seride eskisiyle, paralelde P=1 ile BİT AYNI.
// İşlemci yüzleri (f >= nPhys_, pf = f - nPhys_) seri iç yüz ifadesinin aynısıyla KANONİK ÇEKİRDEKLE hesaplanır:
// (sahip, komşu) = sign > 0 ? (yerel, halo) : (halo, yerel); geometri ProcFaceGeom (global yön), komşu merkezi nbrC.
// Green–Gauss yedeği (LSQ tekil hücre) hücre yüzlerini m_.cellFaces kanonik sırasıyla dolaşır (alt ağda global rol/global
// yüz sırası; seride eski sıra).
#include "solver_internal.hpp"

#include "parctx.hpp"

namespace oscar {

namespace {
inline size_t z(label i) { return static_cast<size_t>(i); }
}  // namespace

// ------------------------------------------------------------------------------------------- toplama CSR'ı
Solver::GatherCsr Solver::gatherCsr() const {
    GatherCsr g;
    if (par_) {
        g.start = par_->cellFaceStart().data();
        g.idx = par_->cellFaceIdx().data();
        g.sign = par_->cellFaceSign().data();
    } else {
        g.start = serCfStart_.data();
        g.idx = serCfIdx_.data();
        g.sign = serCfSign_.data();
    }
    return g;
}

// Seri toplama CSR'ı: hücre başına yerel yüz f artan (iç yüzler f < nI önce, sonra sınır), işaret = sahip ? +1 : -1.
void Solver::buildSerialGatherCsr() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    serCfStart_.assign(z(nC) + 1, 0);
    for (label f = 0; f < nF; ++f) ++serCfStart_[z(m_.owner[z(f)]) + 1];
    for (label f = 0; f < nI; ++f) ++serCfStart_[z(m_.neighbour[z(f)]) + 1];
    for (label c = 0; c < nC; ++c) serCfStart_[z(c) + 1] += serCfStart_[z(c)];
    serCfIdx_.assign(z(serCfStart_.back()), 0);
    serCfSign_.assign(z(serCfStart_.back()), 1);
    std::vector<label> pos(serCfStart_.begin(), serCfStart_.end() - 1);
    for (label f = 0; f < nF; ++f) {   // f artan -> her hücrenin listesi f artan
        const label o = m_.owner[z(f)];
        serCfIdx_[z(pos[z(o)])] = f;
        serCfSign_[z(pos[z(o)]++)] = 1;
        if (f < nI) {
            const label n = m_.neighbour[z(f)];
            serCfIdx_[z(pos[z(n)])] = f;
            serCfSign_[z(pos[z(n)]++)] = -1;
        }
    }
}

// ------------------------------------------------------------------------------------------- gradyanlar
void Solver::buildLsq() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    if (!par_) buildSerialGatherCsr();
    const label nPF = nF - nPhys_;
    // yüz: d = C_N - C_O (global yön), w = 1/|d|²  (iç + işlemci yüzleri; dizin f)
    std::vector<Vec3> dF(z(nF));
    std::vector<scalar> wF(z(nF), 0.0);
    forRange(nI + nPF, [&](label j) {
        const label f = j < nI ? j : nPhys_ + (j - nI);
        Vec3 d;
        if (f < nI) {
            d = m_.C[m_.neighbour[f]] - m_.C[m_.owner[f]];
        } else {
            const label pf = f - nPhys_;
            const ProcFaceGeom& g = par_->procGeom(pf);
            const Vec3& Cl = m_.C[m_.owner[f]];
            const Vec3& Ch = par_->nbrC()[z(pf)];
            d = g.sign > 0 ? Ch - Cl : Cl - Ch;
        }
        dF[z(f)] = d;
        wF[z(f)] = 1.0 / std::max(magSqr(d), VSMALL);
    }, pool_);
    const GatherCsr cs = gatherCsr();
    lsInv_.assign(z(nC), Sym3());
    lsOk_.assign(z(nC), 1);
    forRange(nC, [&](label c) {
        Sym3 G;
        for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
            const label f = cs.idx[q];
            if (f < nI || f >= nPhys_) {
                G.addOuter(dF[z(f)], wF[z(f)]);
            } else {
                Vec3 d = m_.Cf[f] - m_.C[c];
                scalar w = 1.0 / std::max(magSqr(d), VSMALL);
                G.addOuter(d, w);
            }
        }
        if (!G.inverse(lsInv_[z(c)])) lsOk_[z(c)] = 0;
    }, pool_);
}

// Paralelde (par_ != nullptr) phiC'yi kendisi halo'lar (TOPLU; etiket partag::kHalo). Seride/P=1'de iletişim yok.
void Solver::gradScalar(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const {
    std::vector<scalar> h;
    if (par_) par_->haloCells(phiC, h, partag::kHalo);
    gradScalar(phiC, phiB, h, g);
}

void Solver::gradGauss(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const {
    std::vector<scalar> h;
    if (par_) par_->haloCells(phiC, h, partag::kHalo);
    gradGauss(phiC, phiB, h, g);
}

void Solver::limit(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const {
    std::vector<scalar> h;
    if (par_) par_->haloCells(phiC, h, partag::kHalo);
    limit(phiC, phiB, h, g);
}

void Solver::gradScalar(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, const std::vector<scalar>& phiH,
                        std::vector<Vec3>& g) const {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const label nPF = nF - nPhys_;
    if (label(phiH.size()) < nPF) throw Error("gradScalar: halo boyutu işlemci yüzü sayısından küçük");
    // yüz: t = d (φ_N - φ_O) / |d|² (global yön; iki hücreye de +t)
    std::vector<Vec3> tF(z(nF));
    forRange(nI + nPF, [&](label j) {
        const label f = j < nI ? j : nPhys_ + (j - nI);
        if (f < nI) {
            label o = m_.owner[f], n = m_.neighbour[f];
            Vec3 d = m_.C[n] - m_.C[o];
            tF[z(f)] = d * ((phiC[n] - phiC[o]) / std::max(magSqr(d), VSMALL));
        } else {
            const label pf = f - nPhys_;
            const ProcFaceGeom& gg = par_->procGeom(pf);
            const label cl = m_.owner[f];
            const Vec3& Cl = m_.C[cl];
            const Vec3& Ch = par_->nbrC()[z(pf)];
            const scalar pl = phiC[cl], ph = phiH[z(pf)];
            Vec3 d = gg.sign > 0 ? Ch - Cl : Cl - Ch;
            tF[z(f)] = d * ((gg.sign > 0 ? ph - pl : pl - ph) / std::max(magSqr(d), VSMALL));
        }
    }, pool_);
    const GatherCsr cs = gatherCsr();
    g.resize(z(nC));
    forRange(nC, [&](label c) {
        Vec3 rhs;
        for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
            const label f = cs.idx[q];
            if (f < nI || f >= nPhys_) {
                rhs += tF[z(f)];   // d(N->O) = -d, fark da ters işaretli
            } else {
                if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Empty) continue;
                Vec3 d = m_.Cf[f] - m_.C[c];
                rhs += d * ((phiB[size_t(f - nI)] - phiC[c]) / std::max(magSqr(d), VSMALL));
            }
        }
        if (lsOk_[z(c)]) {
            g[z(c)] = lsInv_[z(c)] * rhs;
        } else {  // Green–Gauss yedeği (kanonik hücre yüz sırası)
            Vec3 s;
            for (label f : m_.cellFaces[z(c)]) {
                if (f < nI) {
                    scalar v = m_.w[f] * phiC[m_.owner[f]] + (1 - m_.w[f]) * phiC[m_.neighbour[f]];
                    s += (m_.owner[f] == c ? 1.0 : -1.0) * v * m_.Sf[f];
                } else if (f < nPhys_) {
                    scalar v = phiB[size_t(f - nI)];
                    s += (m_.owner[f] == c ? 1.0 : -1.0) * v * m_.Sf[f];
                } else {
                    const label pf = f - nPhys_;
                    const ProcFaceGeom& gg = par_->procGeom(pf);
                    const scalar pl = phiC[c], ph = phiH[z(pf)];
                    scalar v = gg.sign > 0 ? gg.w * pl + (1 - gg.w) * ph : gg.w * ph + (1 - gg.w) * pl;
                    s += (gg.sign > 0 ? 1.0 : -1.0) * v * gg.Sf;
                }
            }
            g[z(c)] = s / std::max(m_.V[c], VSMALL);
        }
        if (skipDir_ >= 0) g[z(c)][skipDir_] = 0;
    }, pool_);
}

// Green–Gauss (doğrusal enterpolasyon): türbülans modelinde S ve üretim için (duvar hücrelerinde LSQ'dan daha az
// aşırı-tahmin eder; duvar fonksiyonlarıyla tutarlı)
void Solver::gradGauss(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, const std::vector<scalar>& phiH,
                       std::vector<Vec3>& g) const {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const label nPF = nF - nPhys_;
    if (label(phiH.size()) < nPF) throw Error("gradGauss: halo boyutu işlemci yüzü sayısından küçük");
    std::vector<Vec3> tF(z(nF));   // φ_f S_f (global yön): sahip +=, komşu -=
    forRange(nI + nPF, [&](label j) {
        const label f = j < nI ? j : nPhys_ + (j - nI);
        if (f < nI) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            tF[z(f)] = (m_.w[f] * phiC[o] + (1 - m_.w[f]) * phiC[n]) * m_.Sf[f];
        } else {
            const label pf = f - nPhys_;
            const ProcFaceGeom& gg = par_->procGeom(pf);
            const scalar pl = phiC[m_.owner[f]], ph = phiH[z(pf)];
            tF[z(f)] = (gg.sign > 0 ? gg.w * pl + (1 - gg.w) * ph : gg.w * ph + (1 - gg.w) * pl) * gg.Sf;
        }
    }, pool_);
    const GatherCsr cs = gatherCsr();
    g.assign(z(nC), Vec3());
    forRange(nC, [&](label c) {
        Vec3 a;
        for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
            const label f = cs.idx[q];
            if (f < nI || f >= nPhys_) {
                if (cs.sign[q] > 0) a += tF[z(f)];
                else a -= tF[z(f)];
            } else if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Empty) {
                a += phiC[c] * m_.Sf[f];
            } else {
                a += phiB[size_t(f - nI)] * m_.Sf[f];
            }
        }
        a /= std::max(m_.V[c], VSMALL);
        if (skipDir_ >= 0) a[skipDir_] = 0;
        g[z(c)] = a;
    }, pool_);
}

void Solver::limit(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, const std::vector<scalar>& phiH,
                   std::vector<Vec3>& g) const {
    const label nC = m_.nCells, nI = m_.nInternalFaces();
    if (label(phiH.size()) < m_.nFaces() - nPhys_) throw Error("limit: halo boyutu işlemci yüzü sayısından küçük");
    const GatherCsr cs = gatherCsr();
    // hücre-yerel: önce komşu min/max (CSR sırası = seri yüz döngüsü sırası), sonra yüz başına sınırlayıcı
    forRange(nC, [&](label c) {
        const scalar pc = phiC[c];
        scalar mn = pc, mx = pc;
        for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
            const label f = cs.idx[q];
            scalar v;
            if (f < nI) v = m_.owner[f] == c ? phiC[m_.neighbour[f]] : phiC[m_.owner[f]];
            else if (f < nPhys_) v = phiB[size_t(f - nI)];
            else v = phiH[z(f - nPhys_)];
            mn = std::min(mn, v);
            mx = std::max(mx, v);
        }
        scalar lim = 1.0;
        const Vec3 gc = g[z(c)];
        for (label q = cs.start[c]; q < cs.start[c + 1]; ++q) {
            const label f = cs.idx[q];
            const Vec3 r = m_.Cf[f] - m_.C[c];
            scalar d = dot(gc, r);
            if (d > 1e-300) lim = std::min(lim, (mx - pc) / d);
            else if (d < -1e-300) lim = std::min(lim, (mn - pc) / d);
        }
        g[z(c)] *= std::max(0.0, lim);
    }, pool_);
}

}  // namespace oscar
