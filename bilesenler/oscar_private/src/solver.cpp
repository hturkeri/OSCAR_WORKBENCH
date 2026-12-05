#include "solver.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace oscar {

namespace {
inline scalar comp(const Vec3& v, int i) { return v[i]; }
}  // namespace

Solver::Solver(const Mesh& mesh, CaseSpec& cs) : m_(mesh), cs_(cs) {
    const label nI = m_.nInternalFaces(), nF = m_.nFaces(), nB = nF - nI;
    lduLo_.assign(m_.owner.begin(), m_.owner.begin() + nI);
    addr_.lo = &lduLo_;
    addr_.up = &m_.neighbour;
    addr_.nCells = m_.nCells;
    MU_ = std::make_unique<LduMatrix>(addr_);
    MP_ = std::make_unique<LduMatrix>(addr_);
    MT_ = std::make_unique<LduMatrix>(addr_);
    MP_->symmetric = true;

    faceBc_.assign(static_cast<size_t>(nB), -1);
    for (size_t ip = 0; ip < m_.patches.size(); ++ip)
        for (label f = m_.patches[ip].start; f < m_.patches[ip].start + m_.patches[ip].size; ++f)
            faceBc_[size_t(f - nI)] = int(ip);
    hasPressureBc_ = false;
    for (size_t ip = 0; ip < m_.patches.size(); ++ip)
        if (cs_.boundaries[ip].flow == FlowBc::Pressure && m_.patches[ip].size > 0) hasPressureBc_ = true;

    // 2B: empty yüzlerin normal yönü çözülmez
    Vec3 en;
    label nEmpty = 0;
    for (label f = nI; f < nF; ++f)
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Empty) {
            Vec3 n = m_.Sf[f] / std::max(m_.magSf[f], VSMALL);
            en += Vec3(std::fabs(n.x), std::fabs(n.y), std::fabs(n.z));
            ++nEmpty;
        }
    if (nEmpty) {
        skipDir_ = 0;
        for (int i = 1; i < 3; ++i)
            if (en[i] > en[skipDir_]) skipDir_ = i;
    }
    // İP-3z2: çarpıklık düzeltme vektörleri. k = Cf − (C_O + (1−w)d) (Mesh::skewVec); |k|/|d| büyüdükçe Cf, P–N
    // segmentinin dışına düşer ve k·(∇U)_f doğrusal dışkestirimi güvenilmezleşir: k, yönü korunarak limit·|d|'ye kırpılır.
    skewK_.assign(static_cast<size_t>(nI), Vec3());
    skewFaces_.clear();
    nSkewClipped_ = 0;
    if (cs_.num.skewCorrection)
        for (label f = 0; f < nI; ++f) {
            const Vec3& kf = m_.skewVec[f];
            if (kf.x == 0.0 && kf.y == 0.0 && kf.z == 0.0) continue;
            const scalar dk = mag(kf), dd = mag(m_.C[m_.neighbour[f]] - m_.C[m_.owner[f]]);
            const scalar kmax = cs_.num.skewLimit * dd;
            if (dk > kmax) {
                skewK_[f] = (kmax / dk) * kf;
                ++nSkewClipped_;
            } else {
                skewK_[f] = kf;
            }
            skewFaces_.push_back(f);
        }
    if (!skewFaces_.empty())
        std::printf("Çarpıklık düzeltmesi: %zu iç yüz, %ld yüzde |k| %g|d|'ye kırpıldı, sınır: %s\n", skewFaces_.size(),
                    static_cast<long>(nSkewClipped_), cs_.num.skewLimit, cs_.num.skewBound.c_str());
    buildLsq();
    initFields();
    initTurbulence();
}

// ------------------------------------------------------------------------------------------- başlangıç alanları
void Solver::initFields() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces(), nB = nF - nI;
    U.assign(static_cast<size_t>(nC), cs_.flow ? cs_.U0 : Vec3());
    if (skipDir_ >= 0)
        for (auto& u : U) u[skipDir_] = 0;
    p.assign(static_cast<size_t>(nC), cs_.p0);
    T.assign(static_cast<size_t>(nC), cs_.T0);
    Ub.assign(static_cast<size_t>(nB), Vec3());
    pb.assign(static_cast<size_t>(nB), cs_.p0);
    Tb.assign(static_cast<size_t>(nB), cs_.T0);
    qWall.assign(static_cast<size_t>(nB), 0.0);
    phi.assign(static_cast<size_t>(nF), 0.0);
    rAUV_.assign(static_cast<size_t>(nC), 0.0);
    HbyA_.assign(static_cast<size_t>(nC), Vec3());
    gradP_.assign(static_cast<size_t>(nC), Vec3());
    for (int i = 0; i < 3; ++i) gradU_[i].assign(static_cast<size_t>(nC), Vec3());
    // giriş yüzü hızları
    for (size_t pi = 0; pi < m_.patches.size(); ++pi) {
        const Patch& pt = m_.patches[pi];
        const BoundarySpec& b = cs_.boundaries[pi];
        scalar area = 0;
        for (label f = pt.start; f < pt.start + pt.size; ++f) area += m_.magSf[f];
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            size_t bf = size_t(f - nI);
            Vec3 n = m_.Sf[f] / std::max(m_.magSf[f], VSMALL);
            if (!cs_.flow) { Ub[bf] = Vec3(); }
            else if (b.flow == FlowBc::VelocityInlet) Ub[bf] = b.normalVelocity ? -b.velocityMagnitude * n : b.velocity;
            else if (b.flow == FlowBc::MassFlowInlet) Ub[bf] = -(b.massFlow / (cs_.fluid.rho * std::max(area, VSMALL))) * n;
            else if (b.flow == FlowBc::Wall) Ub[bf] = b.wallVelocity - dot(b.wallVelocity, n) * n;
            else Ub[bf] = U[size_t(m_.owner[f])];
            if (b.flow == FlowBc::Pressure) pb[bf] = b.pressure;
            if (b.thermal == ThermalBc::FixedTemperature) Tb[bf] = b.temperature;
        }
    }
    // başlangıç akıları
    for (label f = 0; f < nI; ++f) {
        Vec3 uf = m_.w[f] * U[m_.owner[f]] + (1 - m_.w[f]) * U[m_.neighbour[f]];
        phi[f] = cs_.flow ? cs_.fluid.rho * dot(uf, m_.Sf[f]) : 0.0;
    }
    computeInletFluxes();
    inflowMass_ = 0;
    for (label f = nI; f < nF; ++f)
        if (phi[f] < 0) inflowMass_ -= phi[f];
    // basınç referans hücresi: ilk hücre (yalnız sabit basınç sınırı yoksa)
    pRefCell_ = 0;
}

void Solver::computeInletFluxes() {
    const label nI = m_.nInternalFaces(), nF = m_.nFaces();
    for (label f = nI; f < nF; ++f) {
        const BoundarySpec& b = cs_.boundaries[size_t(faceBc_[size_t(f - nI)])];
        if (!cs_.flow) { phi[f] = 0; continue; }
        switch (b.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet: phi[f] = cs_.fluid.rho * dot(Ub[size_t(f - nI)], m_.Sf[f]); break;
            case FlowBc::Pressure: phi[f] = cs_.fluid.rho * dot(U[m_.owner[f]], m_.Sf[f]); break;
            default: phi[f] = 0;
        }
    }
}

void Solver::updateBoundaryValues() {
    const label nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar kf = cs_.fluid.k;
    for (label f = nI; f < nF; ++f) {
        size_t bf = size_t(f - nI);
        const scalar kw = kWall_[bf];   // duvar efektif iletkenliği (laminer: kf; türbülanslı: Jayatilleke)
        const BoundarySpec& b = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        const Vec3 n = m_.Sf[f] / std::max(m_.magSf[f], VSMALL);
        switch (b.flow) {
            case FlowBc::Pressure: Ub[bf] = U[c]; break;
            case FlowBc::Symmetry: Ub[bf] = U[c] - dot(U[c], n) * n; pb[bf] = p[c]; break;
            case FlowBc::Empty: Ub[bf] = U[c]; pb[bf] = p[c]; break;
            default: pb[bf] = p[c]; break;
        }
        // sıcaklık
        scalar d = m_.wallDist[f];
        switch (b.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet: Tb[bf] = b.temperature; qWall[bf] = kf * (Tb[bf] - T[c]) / d; break;
            case FlowBc::Pressure: Tb[bf] = phi[f] < 0 ? b.temperature : T[c]; qWall[bf] = 0; break;
            case FlowBc::Wall:
                switch (b.thermal) {
                    case ThermalBc::Adiabatic: Tb[bf] = T[c]; qWall[bf] = 0; break;
                    case ThermalBc::FixedTemperature: Tb[bf] = b.temperature; qWall[bf] = kw * (Tb[bf] - T[c]) / d; break;
                    case ThermalBc::HeatFlux: qWall[bf] = b.heatFlux; Tb[bf] = T[c] + b.heatFlux * d / kw; break;
                    case ThermalBc::Convection: {
                        scalar ue = 1.0 / (1.0 / std::max(b.htc, VSMALL) + d / kw);
                        qWall[bf] = ue * (b.tInf - T[c]);
                        Tb[bf] = T[c] + qWall[bf] * d / kw;
                        break;
                    }
                }
                break;
            default: Tb[bf] = T[c]; qWall[bf] = 0; break;
        }
    }
}

// ------------------------------------------------------------------------------------------- gradyanlar
void Solver::buildLsq() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    std::vector<Sym3> G(static_cast<size_t>(nC));
    for (label f = 0; f < nI; ++f) {
        Vec3 d = m_.C[m_.neighbour[f]] - m_.C[m_.owner[f]];
        scalar w = 1.0 / std::max(magSqr(d), VSMALL);
        G[m_.owner[f]].addOuter(d, w);
        G[m_.neighbour[f]].addOuter(d, w);
    }
    for (label f = nI; f < nF; ++f) {
        Vec3 d = m_.Cf[f] - m_.C[m_.owner[f]];
        scalar w = 1.0 / std::max(magSqr(d), VSMALL);
        G[m_.owner[f]].addOuter(d, w);
    }
    lsInv_.assign(static_cast<size_t>(nC), Sym3());
    lsOk_.assign(static_cast<size_t>(nC), 1);
    for (label c = 0; c < nC; ++c)
        if (!G[c].inverse(lsInv_[c])) lsOk_[c] = 0;
}

void Solver::gradScalar(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    std::vector<Vec3> rhs(static_cast<size_t>(nC));
    for (label f = 0; f < nI; ++f) {
        label o = m_.owner[f], n = m_.neighbour[f];
        Vec3 d = m_.C[n] - m_.C[o];
        Vec3 t = d * ((phiC[n] - phiC[o]) / std::max(magSqr(d), VSMALL));
        rhs[o] += t;
        rhs[n] += t;   // d(N->O) = -d, fark da ters işaretli
    }
    for (label f = nI; f < nF; ++f) {
        label o = m_.owner[f];
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Empty) continue;
        Vec3 d = m_.Cf[f] - m_.C[o];
        rhs[o] += d * ((phiB[size_t(f - nI)] - phiC[o]) / std::max(magSqr(d), VSMALL));
    }
    g.resize(static_cast<size_t>(nC));
    for (label c = 0; c < nC; ++c) {
        if (lsOk_[c]) {
            g[c] = lsInv_[c] * rhs[c];
        } else {  // Green–Gauss yedeği
            Vec3 s;
            for (label f : m_.cellFaces[c]) {
                scalar v;
                if (f < nI) v = m_.w[f] * phiC[m_.owner[f]] + (1 - m_.w[f]) * phiC[m_.neighbour[f]];
                else v = phiB[size_t(f - nI)];
                s += (m_.owner[f] == c ? 1.0 : -1.0) * v * m_.Sf[f];
            }
            g[c] = s / std::max(m_.V[c], VSMALL);
        }
        if (skipDir_ >= 0) g[c][skipDir_] = 0;
    }
}

// Green–Gauss (doğrusal enterpolasyon): türbülans modelinde S ve üretim için (duvar hücrelerinde LSQ'dan daha az
// aşırı-tahmin eder; duvar fonksiyonlarıyla tutarlı)
void Solver::gradGauss(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    g.assign(size_t(nC), Vec3());
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        Vec3 t = (m_.w[f] * phiC[o] + (1 - m_.w[f]) * phiC[n]) * m_.Sf[f];
        g[o] += t;
        g[n] -= t;
    }
    for (label f = nI; f < nF; ++f) {
        if (cs_.boundaries[size_t(faceBc_[size_t(f - nI)])].flow == FlowBc::Empty) {
            g[m_.owner[f]] += phiC[m_.owner[f]] * m_.Sf[f];
            continue;
        }
        g[m_.owner[f]] += phiB[size_t(f - nI)] * m_.Sf[f];
    }
    for (label c = 0; c < nC; ++c) {
        g[c] /= std::max(m_.V[c], VSMALL);
        if (skipDir_ >= 0) g[c][skipDir_] = 0;
    }
}

void Solver::limit(const std::vector<scalar>& phiC, const std::vector<scalar>& phiB, std::vector<Vec3>& g) const {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    std::vector<scalar> mn(phiC), mx(phiC);
    for (label f = 0; f < nI; ++f) {
        label o = m_.owner[f], n = m_.neighbour[f];
        mn[o] = std::min(mn[o], phiC[n]); mx[o] = std::max(mx[o], phiC[n]);
        mn[n] = std::min(mn[n], phiC[o]); mx[n] = std::max(mx[n], phiC[o]);
    }
    for (label f = nI; f < nF; ++f) {
        label o = m_.owner[f];
        scalar v = phiB[size_t(f - nI)];
        mn[o] = std::min(mn[o], v); mx[o] = std::max(mx[o], v);
    }
    std::vector<scalar> lim(static_cast<size_t>(nC), 1.0);
    auto apply = [&](label c, const Vec3& r) {
        scalar d = dot(g[c], r);
        if (d > 1e-300) lim[c] = std::min(lim[c], (mx[c] - phiC[c]) / d);
        else if (d < -1e-300) lim[c] = std::min(lim[c], (mn[c] - phiC[c]) / d);
    };
    for (label f = 0; f < nF; ++f) {
        apply(m_.owner[f], m_.Cf[f] - m_.C[m_.owner[f]]);
        if (f < nI) apply(m_.neighbour[f], m_.Cf[f] - m_.C[m_.neighbour[f]]);
    }
    for (label c = 0; c < nC; ++c) g[c] *= std::max(0.0, lim[c]);
}

// ------------------------------------------------------------------------------------------- momentum
void Solver::momentumPredictor() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar mu = cs_.fluid.mu;
    const bool lud = cs_.num.convection == "linearUpwind";
    const bool turb = turbulent();
    LduMatrix& M = *MU_;
    M.zero();
    std::vector<scalar> b[3];
    std::vector<scalar> Uc[3], Ubc[3];
    std::vector<Vec3> gLim[3];
    for (int i = 0; i < 3; ++i) {
        b[i].assign(static_cast<size_t>(nC), 0.0);
        Uc[i].resize(static_cast<size_t>(nC));
        Ubc[i].resize(Ub.size());
        for (label c = 0; c < nC; ++c) Uc[i][c] = U[c][i];
        for (size_t f = 0; f < Ub.size(); ++f) Ubc[i][f] = Ub[f][i];
        gradScalar(Uc[i], Ubc[i], gradU_[i]);
        if (lud) {
            gLim[i] = gradU_[i];
            if (cs_.num.limitGradients) limit(Uc[i], Ubc[i], gLim[i]);
        }
    }
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar muEff = mu + mutFace(f);
        const scalar F = phi[f], D = muEff * m_.magSf[f] * m_.deltaCoeff[f];
        M.upper[f] = -D + std::min(F, 0.0);
        M.lower[f] = -D - std::max(F, 0.0);
        M.diag[o] += D + std::max(F, 0.0);
        M.diag[n] += D - std::min(F, 0.0);
        const scalar w = m_.w[f];
        const label upw = F >= 0 ? o : n;
        const Vec3 dr = m_.Cf[f] - m_.C[upw];
        Vec3 gfT[3];   // (∇U)_f satırları: gfT[j] = ∇U_j
        for (int j = 0; j < 3; ++j) gfT[j] = w * gradU_[j][o] + (1 - w) * gradU_[j][n];
        for (int i = 0; i < 3; ++i) {
            const Vec3& gf = gfT[i];
            scalar corr = muEff * m_.magSf[f] * dot(m_.corrVec[f], gf);
            if (turb) {   // ∇·(μ_eff (∇U)^T): μ_t değişken olduğunda sıfır değil
                corr += muEff * (gfT[0][i] * m_.Sf[f].x + gfT[1][i] * m_.Sf[f].y + gfT[2][i] * m_.Sf[f].z);
            }
            b[i][o] += corr;
            b[i][n] -= corr;
            if (lud) {
                scalar dc = F * dot(gLim[i][upw], dr);
                b[i][o] -= dc;
                b[i][n] += dc;
            }
        }
    }
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        const scalar F = phi[f];
        const scalar D = (mu + (turb ? mutb[bf] : 0.0)) * m_.magSf[f] * m_.deltaCoeff[f];
        switch (bs.flow) {
            case FlowBc::Wall:
                M.diag[c] += D;
                for (int i = 0; i < 3; ++i) b[i][c] += D * Ub[bf][i];
                break;
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet:
                M.diag[c] += D + std::max(F, 0.0);
                for (int i = 0; i < 3; ++i) b[i][c] += (D - std::min(F, 0.0)) * Ub[bf][i];
                break;
            case FlowBc::Pressure:
                if (F >= 0) M.diag[c] += F;
                else
                    for (int i = 0; i < 3; ++i) b[i][c] -= F * U[c][i];   // geri akış: açık
                break;
            case FlowBc::Symmetry: {
                const Vec3 n = m_.Sf[f] / std::max(m_.magSf[f], VSMALL);
                Vec3 ub = U[c] - dot(U[c], n) * n;
                M.diag[c] += D;
                for (int i = 0; i < 3; ++i) b[i][c] += D * ub[i];
                break;
            }
            case FlowBc::Empty: break;
        }
    }
    // gevşetme (köşegen baskınlığı korunarak)
    std::vector<scalar> sumOff(static_cast<size_t>(nC), 0.0);
    for (label f = 0; f < nI; ++f) {
        sumOff[m_.owner[f]] += std::fabs(M.upper[f]);
        sumOff[m_.neighbour[f]] += std::fabs(M.lower[f]);
    }
    const scalar a = cs_.num.relaxU;
    for (label c = 0; c < nC; ++c) {
        scalar d0 = M.diag[c];
        scalar d1 = std::max(std::fabs(d0), sumOff[c]) / a;
        for (int i = 0; i < 3; ++i) b[i][c] += (d1 - d0) * U[c][i];
        M.diag[c] = d1;
    }
    // çöz (basınç gradyanı kaynağıyla)
    std::vector<scalar> bb(static_cast<size_t>(nC)), x;
    for (int i = 0; i < 3; ++i) {
        if (i == skipDir_) { res_.U[i] = 0; continue; }
        for (label c = 0; c < nC; ++c) bb[c] = b[i][c] - gradP_[c][i] * m_.V[c];
        x = Uc[i];
        SolveStats st = M.solve(x, bb, cs_.num.solU);
        res_.U[i] = st.initialResidual;
        for (label c = 0; c < nC; ++c) U[c][i] = x[c];
    }
    // HbyA = (b - Σ a_N U_N) / a_P,  rAUV = V / a_P
    std::vector<scalar> off;
    for (int i = 0; i < 3; ++i) {
        if (i == skipDir_) {
            for (label c = 0; c < nC; ++c) HbyA_[c][i] = 0;
            continue;
        }
        for (label c = 0; c < nC; ++c) Uc[i][c] = U[c][i];
        M.offDiagMul(Uc[i], off);
        for (label c = 0; c < nC; ++c) HbyA_[c][i] = (b[i][c] - off[c]) / M.diag[c];
    }
    for (label c = 0; c < nC; ++c) rAUV_[c] = m_.V[c] / M.diag[c];
}

// ------------------------------------------------------------------------------------------- çarpıklık düzeltmesi
// İP-3z2: iç yüz başına (HbyA)_f düzeltmesi δ = k_lim·(∇U)_f (k_lim: kurucuda kırpılmış k). bound != none ise δ bileşen
// bazında, düzeltilmiş yüz hızı U_lin + δ belirlenen aralıkta kalacak şekilde kesilir:
//   cell       [min(U_P, U_N), max(U_P, U_N)]
//   neighbours P ve N hücreleri ile tüm yüz komşuları (sınır yüz değerleri dahil) üzerindeki [min, max]
// (∇U momentum adımındaki sınırlandırılmamış LSQ gradyanı; U güncel momentum tahmini.) Düzeltilecek yüz yoksa boş döner.
std::vector<Vec3> Solver::skewCorrection() const {
    std::vector<Vec3> d;
    if (skewFaces_.empty()) return d;
    const label nI = m_.nInternalFaces(), nF = m_.nFaces();
    d.assign(static_cast<size_t>(nI), Vec3());
    const std::string& bound = cs_.num.skewBound;
    std::vector<Vec3> lo, hi;
    if (bound == "neighbours") {
        lo = U;
        hi = U;
        auto upd = [](Vec3& l, Vec3& h, const Vec3& v) {
            for (int i = 0; i < 3; ++i) {
                l[i] = std::min(l[i], v[i]);
                h[i] = std::max(h[i], v[i]);
            }
        };
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            upd(lo[o], hi[o], U[n]);
            upd(lo[n], hi[n], U[o]);
        }
        for (label f = nI; f < nF; ++f) {
            const label c = m_.owner[f];
            upd(lo[c], hi[c], Ub[size_t(f - nI)]);
        }
    }
    for (label f : skewFaces_) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar w = m_.w[f];
        const Vec3& kv = skewK_[f];
        Vec3 del;
        for (int i = 0; i < 3; ++i) del[i] = dot(w * gradU_[i][o] + (1 - w) * gradU_[i][n], kv);
        if (bound != "none") {
            for (int i = 0; i < 3; ++i) {
                const scalar ul = w * U[o][i] + (1 - w) * U[n][i];
                scalar a, b;
                if (bound == "cell") {
                    a = std::min(U[o][i], U[n][i]);
                    b = std::max(U[o][i], U[n][i]);
                } else {
                    a = std::min(lo[o][i], lo[n][i]);
                    b = std::max(hi[o][i], hi[n][i]);
                }
                del[i] = std::min(std::max(ul + del[i], a), b) - ul;
            }
        }
        d[size_t(f)] = del;
    }
    return d;
}

// ------------------------------------------------------------------------------------------- basınç düzeltme
void Solver::pressureCorrector() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar rho = cs_.fluid.rho;
    LduMatrix& M = *MP_;
    M.zero();
    std::vector<scalar> phiHbyA(static_cast<size_t>(nF), 0.0), aF(static_cast<size_t>(nF), 0.0), rAUf(static_cast<size_t>(nI));
    std::vector<scalar> b0(static_cast<size_t>(nC), 0.0);
    const std::vector<Vec3> skewCorr = skewCorrection();
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar w = m_.w[f];
        // Çarpıklık düzeltmesi: HbyA yüz MERKEZİNE taşınır, (HbyA)_f = enterpolasyon + k·(∇U)_f. Düzeltmesiz doğrusal
        // enterpolasyon değeri P-N doğrusu üzerindeki x_i noktasında verir; çarpık yüzde (Cf ≠ x_i) akı k·∇u kadar
        // hatalıdır ve bu, ağ incelince KÜÇÜLMEYEN (hacme oranla O(1)) bir süreklilik hatası doğurur. Basınç denklemi bunu
        // hücre-ölçekli salınımlı bir basınç kipiyle (zikzak ağda sütun-sütun ±, y'de doğrusal) giderir; bu kip Green–Gauss
        // ∇p'ye düzgün bir sahte x bileşeni ekler ve dp/dx'i bozar (Poiseuille zikzak 25°: 100x20 %55 -> 400x80 %82,
        // ağ inceldikçe artan).
        // ∇U: momentumPredictor'daki LSQ gradyanı (yakınsamada güncel alanınki). rAU∇p kısmına düzeltme gerekmez:
        // Rhie–Chow terimi doğrusal p için zaten sıfırdır. Dik/düzgün ağlarda skewVec = 0 (davranış değişmez).
        // Sınırlayıcı (İP-3z2): bkz. skewCorrection().
        Vec3 hf = w * HbyA_[o] + (1 - w) * HbyA_[n];
        if (!skewCorr.empty()) hf += skewCorr[size_t(f)];
        phiHbyA[f] = rho * dot(hf, m_.Sf[f]);
        rAUf[f] = w * rAUV_[o] + (1 - w) * rAUV_[n];
        const scalar a = rho * rAUf[f] * m_.magSf[f] * m_.deltaCoeff[f];
        aF[f] = a;
        M.upper[f] = M.lower[f] = -a;
        M.diag[o] += a;
        M.diag[n] += a;
        b0[o] -= phiHbyA[f];
        b0[n] += phiHbyA[f];
    }
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        switch (bs.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet: phiHbyA[f] = rho * dot(Ub[bf], m_.Sf[f]); break;
            case FlowBc::Pressure: {
                phiHbyA[f] = rho * dot(HbyA_[c], m_.Sf[f]);
                const scalar a = rho * rAUV_[c] * m_.magSf[f] * m_.deltaCoeff[f];
                aF[f] = a;
                M.diag[c] += a;
                b0[c] += a * bs.pressure;
                break;
            }
            default: phiHbyA[f] = 0; break;
        }
        b0[c] -= phiHbyA[f];
    }
    if (!hasPressureBc_) {
        b0[pRefCell_] += M.diag[pRefCell_] * cs_.p0;
        M.diag[pRefCell_] += M.diag[pRefCell_];
    }
    std::vector<scalar> pNew(p), bb(static_cast<size_t>(nC)), nonOrth(static_cast<size_t>(nI), 0.0), pbNew(pb);
    std::vector<Vec3> gp = gradP_;
    const int nCorr = std::max(0, cs_.num.nonOrthCorrectors);
    for (int ic = 0; ic <= nCorr; ++ic) {
        bb = b0;
        for (label f = 0; f < nI; ++f) {
            const label o = m_.owner[f], n = m_.neighbour[f];
            const scalar w = m_.w[f];
            Vec3 gf = w * gp[o] + (1 - w) * gp[n];
            nonOrth[f] = rho * rAUf[f] * m_.magSf[f] * dot(m_.corrVec[f], gf);
            bb[o] += nonOrth[f];
            bb[n] -= nonOrth[f];
        }
        SolveStats st = cs_.num.pressureSolver == "GAMG" ? gamg_.solve(M, pNew, bb, cs_.num.solP)
                                                         : M.solve(pNew, bb, cs_.num.solP);
        if (ic == 0) { res_.p = st.initialResidual; res_.pIters = st.iterations; }
        else res_.pIters += st.iterations;
        if (ic < nCorr) {
            for (label f = nI; f < nF; ++f) {
                const size_t bf = size_t(f - nI);
                if (cs_.boundaries[size_t(faceBc_[bf])].flow != FlowBc::Pressure) pbNew[bf] = pNew[m_.owner[f]];
            }
            gradGauss(pNew, pbNew, gp);   // ∇p ile tutarlı (Green–Gauss)
        }
    }
    // akı düzeltmesi (gevşetilmemiş basınçla: süreklilik korunur)
    for (label f = 0; f < nI; ++f)
        phi[f] = phiHbyA[f] - (aF[f] * (pNew[m_.neighbour[f]] - pNew[m_.owner[f]]) + nonOrth[f]);
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        if (bs.flow == FlowBc::Pressure) phi[f] = phiHbyA[f] - aF[f] * (bs.pressure - pNew[m_.owner[f]]);
        else phi[f] = phiHbyA[f];
    }
    // basınç gevşetme ve hız düzeltmesi
    const scalar ap = cs_.num.relaxP;
    for (label c = 0; c < nC; ++c) p[c] += ap * (pNew[c] - p[c]);
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        pb[bf] = bs.flow == FlowBc::Pressure ? bs.pressure : p[m_.owner[f]];
    }
    // ∇p Green–Gauss ile: Σ_hücre V ∇p = Σ_sınır p_f S_f (ayrık momentum korunumu; basınç kuvveti yüzey
    // integraline birebir eşit). LSQ gradyanı bu özdeşliği sağlamaz; keskin kenar/orifis gibi yerlerde net
    // basınç kuvvetini bozup kayıpları ~%10 eksik veriyordu (çatal vakası).
    gradGauss(p, pb, gradP_);
    for (label c = 0; c < nC; ++c) {
        U[c] = HbyA_[c] - rAUV_[c] * gradP_[c];
        if (skipDir_ >= 0) U[c][skipDir_] = 0;
    }
}

std::vector<scalar> Solver::divPhiCell() const {
    const label nI = m_.nInternalFaces(), nF = m_.nFaces();
    std::vector<scalar> d(static_cast<size_t>(m_.nCells), 0.0);
    for (label f = 0; f < nI; ++f) {
        d[m_.owner[f]] += phi[f];
        d[m_.neighbour[f]] -= phi[f];
    }
    for (label f = nI; f < nF; ++f) d[m_.owner[f]] += phi[f];
    return d;
}

scalar Solver::continuityError() const {
    auto d = divPhiCell();
    scalar s = 0;
    for (scalar v : d) s += std::fabs(v);
    scalar ref = inflowMass_;
    if (ref <= VSMALL) {
        for (size_t f = 0; f < phi.size(); ++f) ref += std::fabs(phi[f]);
        ref = std::max(ref, VSMALL);
    }
    return s / ref;
}

// ------------------------------------------------------------------------------------------- enerji
void Solver::energyEquation() {
    const label nC = m_.nCells, nI = m_.nInternalFaces(), nF = m_.nFaces();
    const scalar G = cs_.fluid.k / cs_.fluid.cp;
    const scalar prtInv = turbulent() ? 1.0 / cs_.turb.prt : 0.0;
    const bool lud = cs_.num.convection == "linearUpwind" && cs_.flow;
    LduMatrix& M = *MT_;
    M.zero();
    std::vector<scalar> b(static_cast<size_t>(nC), 0.0);
    std::vector<Vec3> gT, gL;
    gradScalar(T, Tb, gT);
    if (lud) {
        gL = gT;
        if (cs_.num.limitGradients) limit(T, Tb, gL);
    }
    for (label f = 0; f < nI; ++f) {
        const label o = m_.owner[f], n = m_.neighbour[f];
        const scalar Gf = G + mutFace(f) * prtInv;
        const scalar F = phi[f], D = Gf * m_.magSf[f] * m_.deltaCoeff[f];
        M.upper[f] = -D + std::min(F, 0.0);
        M.lower[f] = -D - std::max(F, 0.0);
        M.diag[o] += D + std::max(F, 0.0);
        M.diag[n] += D - std::min(F, 0.0);
        const scalar w = m_.w[f];
        scalar corr = Gf * m_.magSf[f] * dot(m_.corrVec[f], w * gT[o] + (1 - w) * gT[n]);
        b[o] += corr;
        b[n] -= corr;
        if (lud) {
            const label upw = F >= 0 ? o : n;
            scalar dc = F * dot(gL[upw], m_.Cf[f] - m_.C[upw]);
            b[o] -= dc;
            b[n] += dc;
        }
    }
    const scalar cp = cs_.fluid.cp;
    for (label f = nI; f < nF; ++f) {
        const size_t bf = size_t(f - nI);
        const BoundarySpec& bs = cs_.boundaries[size_t(faceBc_[bf])];
        const label c = m_.owner[f];
        const scalar F = phi[f];
        // duvar: Jayatilleke efektif iletkenliği (laminerde kWall_ = k, yani G); diğer sınırlar: G + μ_t/Pr_t
        const scalar Gb = bs.flow == FlowBc::Wall ? kWall_[bf] / cp : G + (turbulent() ? mutb[bf] * prtInv : 0.0);
        const scalar D = Gb * m_.magSf[f] * m_.deltaCoeff[f];
        switch (bs.flow) {
            case FlowBc::VelocityInlet:
            case FlowBc::MassFlowInlet:
                M.diag[c] += D + std::max(F, 0.0);
                b[c] += (D - std::min(F, 0.0)) * bs.temperature;
                break;
            case FlowBc::Pressure:
                if (F >= 0) M.diag[c] += F;
                else b[c] -= F * bs.temperature;
                break;
            case FlowBc::Wall:
                switch (bs.thermal) {
                    case ThermalBc::Adiabatic: break;
                    case ThermalBc::FixedTemperature:
                        M.diag[c] += D;
                        b[c] += D * bs.temperature;
                        break;
                    case ThermalBc::HeatFlux: b[c] += bs.heatFlux * m_.magSf[f] / cp; break;
                    case ThermalBc::Convection: {
                        scalar ue = 1.0 / (1.0 / std::max(bs.htc, VSMALL) + m_.wallDist[f] / kWall_[bf]);
                        M.diag[c] += ue * m_.magSf[f] / cp;
                        b[c] += ue * m_.magSf[f] / cp * bs.tInf;
                        break;
                    }
                }
                break;
            default: break;
        }
    }
    if (cs_.heatSource != 0)
        for (label c = 0; c < nC; ++c) b[c] += cs_.heatSource * m_.V[c] / cp;
    std::vector<scalar> sumOff(static_cast<size_t>(nC), 0.0);
    for (label f = 0; f < nI; ++f) {
        sumOff[m_.owner[f]] += std::fabs(M.upper[f]);
        sumOff[m_.neighbour[f]] += std::fabs(M.lower[f]);
    }
    const scalar a = cs_.flow ? cs_.num.relaxT : 1.0;
    for (label c = 0; c < nC; ++c) {
        scalar d0 = M.diag[c];
        scalar d1 = std::max(std::fabs(d0), sumOff[c]) / a;
        b[c] += (d1 - d0) * T[c];
        M.diag[c] = d1;
    }
    bool sym = !cs_.flow;
    SolveStats st;
    if (sym) {
        M.symmetric = true;
        // saf iletim: simetrik -> GAMG
        st = gamgT_.solve(M, T, b, SolverControls{"PCG", 1e-14, 0.0, 500});
    } else {
        M.symmetric = false;
        st = M.solve(T, b, cs_.num.solT);
    }
    res_.T = st.initialResidual;
}

// ------------------------------------------------------------------------------------------- ana döngü
int Solver::run(const std::function<bool()>& stopRequested) {
    auto t0 = std::chrono::steady_clock::now();
    updateBoundaryValues();
    if (cs_.flow) {
        gradGauss(p, pb, gradP_);
    }
    const int nIt = cs_.ctl.iterations;
    int status = 1;
    for (iter_ = 1; iter_ <= nIt; ++iter_) {
        if (cs_.flow) {
            momentumPredictor();
            updateBoundaryValues();
            pressureCorrector();
            updateBoundaryValues();
            res_.cont = continuityError();
            if (turbulent()) turbulenceCorrect();
        }
        if (cs_.energy) {
            energyEquation();
            updateBoundaryValues();
        }
        bool ok = true;
        if (cs_.flow) {
            for (int i = 0; i < 3; ++i) ok = ok && (i == skipDir_ || res_.U[i] < cs_.ctl.tolU);
            ok = ok && res_.p < cs_.ctl.tolP;
            ok = ok && res_.cont < cs_.ctl.tolCont;   // control.tolerance.continuity (bağıl kütle dengesizliği)
            if (turbulent()) ok = ok && res_.k < cs_.ctl.tolTurb && res_.omega < cs_.ctl.tolTurb;
        }
        if (cs_.energy) ok = ok && res_.T < cs_.ctl.tolT;
        char line[320];
        int n = std::snprintf(line, sizeof line, "Iter %6d", iter_);
        if (cs_.flow) {
            const char* nm[3] = {"Ux", "Uy", "Uz"};
            for (int i = 0; i < 3; ++i)
                if (i != skipDir_) n += std::snprintf(line + n, sizeof line - size_t(n), "  %s %.4e", nm[i], res_.U[i]);
            n += std::snprintf(line + n, sizeof line - size_t(n), "  p %.4e  cont %.3e  pIt %d", res_.p, res_.cont,
                               res_.pIters);
            if (turbulent())
                n += std::snprintf(line + n, sizeof line - size_t(n), "  k %.4e  omega %.4e", res_.k, res_.omega);
        }
        if (cs_.energy) n += std::snprintf(line + n, sizeof line - size_t(n), "  T %.4e", res_.T);
        history_.push_back(line);
        if (iter_ % cs_.ctl.logInterval == 0 || iter_ == 1 || ok) {
            double el = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
            std::printf("%s  t %.1fs\n", line, el);
            std::fflush(stdout);
        }
        // sayısal patlama denetimi
        bool bad = false;
        for (int i = 0; i < 3 && cs_.flow; ++i) bad = bad || !std::isfinite(res_.U[i]);
        bad = bad || !std::isfinite(res_.p) || !std::isfinite(res_.T) || !std::isfinite(res_.k) ||
              !std::isfinite(res_.omega);
        if (bad) throw Error("çözüm ıraksadı (NaN/Inf). Gevşetme katsayılarını düşürün ya da ağı denetleyin.");
        if (onIteration) onIteration(iter_);
        if (ok && iter_ > 1) {
            converged_ = true;
            status = 0;
            std::printf("YAKINSADI: %d iterasyonda tüm kalıntılar ölçütün altında\n", iter_);
            break;
        }
        if (!cs_.flow && !cs_.energy) break;
        if (!cs_.flow && res_.T < cs_.ctl.tolT) { converged_ = true; status = 0; break; }
        if (stopRequested && stopRequested()) {
            std::printf("DURDURULDU: kullanıcı isteğiyle %d. iterasyonda\n", iter_);
            status = 2;
            break;
        }
    }
    if (iter_ > nIt) iter_ = nIt;
    std::fflush(stdout);
    return status;
}

// ------------------------------------------------------------------------------------------- raporlar
std::vector<PatchReport> Solver::reports() const {
    const label nI = m_.nInternalFaces();
    const scalar cp = cs_.fluid.cp, mu = cs_.fluid.mu;
    std::vector<PatchReport> out;
    for (size_t pi = 0; pi < m_.patches.size(); ++pi) {
        const Patch& pt = m_.patches[pi];
        const BoundarySpec& bs = cs_.boundaries[pi];
        PatchReport r;
        r.name = pt.name;
        r.type = bs.flow == FlowBc::Wall ? std::string("wall/") + thermalBcName(bs.thermal) : flowBcName(bs.flow);
        r.nFaces = pt.size;
        if (bs.flow == FlowBc::Empty) { out.push_back(r); continue; }
        scalar sumPhiT = 0;
        for (label f = pt.start; f < pt.start + pt.size; ++f) {
            const size_t bf = size_t(f - nI);
            const label c = m_.owner[f];
            const scalar A = m_.magSf[f];
            r.area += A;
            r.massFlow += phi[f];
            r.pAvg += pb[bf] * A;
            r.TAvgArea += Tb[bf] * A;
            r.Uavg += Ub[bf] * A;
            sumPhiT += phi[f] * Tb[bf];
            if (bs.flow == FlowBc::Wall) {
                r.heatRate += qWall[bf] * A;
                const Vec3 n = m_.Sf[f] / std::max(A, VSMALL);
                Vec3 du = U[c] - Ub[bf];
                du -= dot(du, n) * n;
                scalar muW = mu + (turbulent() ? mutb[bf] : 0.0);
                const Vec3 fP = pb[bf] * m_.Sf[f], fV = muW * A / m_.wallDist[f] * du;
                r.force += fP + fV;
                r.forcePressure += fP;
                r.forceViscous += fV;
                if (turbulent()) {
                    r.yPlusAvg += yPlusb[bf] * A;
                    r.yPlusMax = std::max(r.yPlusMax, yPlusb[bf]);
                }
            } else if (bs.flow != FlowBc::Symmetry) {
                r.heatRate += -cp * phi[f] * Tb[bf] + qWall[bf] * A;   // akışkana giren entalpi + iletim (+ içeri)
            }
        }
        if (r.area > 0) {
            r.pAvg /= r.area;
            r.TAvgArea /= r.area;
            r.Uavg /= r.area;
            r.yPlusAvg /= r.area;
        }
        r.TAvgMass = std::fabs(r.massFlow) > 1e-300 ? sumPhiT / r.massFlow : r.TAvgArea;
        out.push_back(r);
    }
    return out;
}

}  // namespace oscar
