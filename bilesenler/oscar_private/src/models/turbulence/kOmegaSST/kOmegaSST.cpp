// OSCAR Private — k-ω SST türbülans modeli (Menter, Kuntz & Langtry 2003 sürümü), kayıt adı "k-omega-sst".
//
// Denklemler (ρ sabit; ν_t = a1 k / max(a1 ω, F2 S)):
//   ∂(ρk)/∂t + ∇·(ρUk) = ∇·[(μ + σ_k μ_t)∇k] + min(G, c1 β* ρ k ω) - β* ρ k ω
//   ∂(ρω)/∂t + ∇·(ρUω) = ∇·[(μ + σ_ω μ_t)∇ω] + γ ρ min(G/ν, ...) - β ρ ω² + 2 (1 - F1) ρ σ_ω2 ∇k·∇ω / ω
// σ_k, σ_ω, β, γ: iç (1) ve dış (2) takımlarının F1 ile harmanı. Duvar işlemi: ω için viskoz/log harmanı
// √(ω_vis² + ω_log²), duvar ν_t'si duvar fonksiyonundan (Spalding ya da iki katmanlı), isteğe bağlı duvara kadar
// çözümlü Menter ω duvar koşulu (turbulence.omega_wall = menter). Uygulama özgündür (yayımlanmış denklemlerden).
//
// Paralel (par_ != nullptr) halo noktaları H10-H14 için bkz. turbulence.cpp başlığı.
#include <algorithm>
#include <cmath>
#include <vector>

#include "parallel/context/parctx.hpp"
#include "solvers/simple/solver.hpp"
#include "solvers/simple/solver_internal.hpp"
#include "models/turbulence/TurbulenceModel.hpp"

namespace oscar {

class KOmegaSST : public TurbulenceModel {
public:
    using TurbulenceModel::TurbulenceModel;
    const char* typeName() const override { return "k-omega-sst"; }
    void initialise() override;
    void correct() override;
    void updateWallValues() override;
    bool thermalWallFunction() const override { return !S.omegaMenter_; }

private:
    // model sabitleri (Menter 2003)
    static constexpr scalar kAlphaK1 = 0.85, kAlphaK2 = 1.0, kAlphaW1 = 0.5, kAlphaW2 = 0.856;
    static constexpr scalar kBeta1 = 0.075, kBeta2 = 0.0828, kBetaStar = 0.09, kGamma1 = 5.0 / 9.0, kGamma2 = 0.44;
    static constexpr scalar kA1 = 0.31, kB1 = 1.0, kC1 = 10.0;
    static constexpr scalar kKMin = 1e-15, kOmegaMin = 1e-15;
    // iç / dış katsayı harmanı: F1 a + (1 - F1) b
    static scalar blend(scalar F1, scalar a, scalar b) { return F1 * (a - b) + b; }
};

OSCAR_REGISTER_MODEL(TurbulenceModel, KOmegaSST, "k-omega-sst")

using turbulenceConstants::Cmu25;

// mut = ρ k / ω (başlangıç alanından)
void KOmegaSST::initialise() {
    const scalar rho = cs.fluid.rho;
    const std::vector<scalar>& k = S.k;
    const std::vector<scalar>& omega = S.omega;
    std::vector<scalar>& mut = S.mut;
    for (label c = 0; c < mesh.nCells; ++c) mut[c] = rho * k[c] / std::max(omega[c], kOmegaMin);
}

// Duvar yüzleri: k sıfır gradyan; ω duvar hücresi değeri (duvar fonksiyonu) ya da Menter Dirichlet değeri; duvar ν_t'si
void KOmegaSST::updateWallValues() {
    const label nI = mesh.nInternalFaces();
    const scalar rho = cs.fluid.rho, nu = cs.fluid.mu / rho;
    const std::vector<scalar>& k = S.k;
    const std::vector<scalar>& omega = S.omega;
    for (label f = nI; f < S.nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        if (cs.boundaries[size_t(S.faceBc_[bf])].flow != FlowBc::Wall) continue;
        const label c = mesh.owner[f];
        const scalar y = mesh.wallDist[f];
        const scalar yp = Cmu25 * y * std::sqrt(std::max(k[c], 0.0)) / nu;
        S.yPlusb[bf] = yp;
        S.kb[bf] = k[c];
        if (S.omegaMenter_) {
            // duvara kadar çözümlü (y1+ < ~1): Menter (1994) ω_w = 10 · 6ν/(β1 y1²) yüz değeri (Dirichlet),
            // duvar ν_t = 0 (τ_w = μ U_P / y)
            S.omegab[bf] = 60.0 * nu / (kBeta1 * y * y);
            S.mutb[bf] = 0.0;
        } else {
            S.omegab[bf] = omega[c];
            // τ_w = ρ u* U_P / u+(y*)  <=>  ν_t,w = ν (y*/u+ - 1)
            if (S.wfSpalding_) {
                const scalar up = S.wallFunctionUplus(yp);
                S.mutb[bf] = up > 0 ? rho * nu * std::max(yp / up - 1.0, 0.0) : 0.0;
            } else {
                S.mutb[bf] = yp > S.yPlusLam_ ? rho * nu * (yp * S.wfKappa_ / std::log(S.wfE_ * yp) - 1.0) : 0.0;
            }
        }
    }
}

// Bir iterasyon: ∇U, F1/F2, ω ve k denklemleri, ν_t
void KOmegaSST::correct() {
    // çözücü alanları (ad kısaltmaları)
    const std::vector<Vec3>& U = S.U;
    const std::vector<Vec3>& Ub = S.Ub;
    std::vector<scalar>& k = S.k;
    std::vector<scalar>& omega = S.omega;
    const std::vector<scalar>& kb = S.kb;
    const std::vector<scalar>& omegab = S.omegab;
    std::vector<scalar>& mut = S.mut;
    const std::vector<scalar>& mutb = S.mutb;
    const std::vector<scalar>& yWall = S.yWall;

    const label nC = mesh.nCells, nI = mesh.nInternalFaces(), nF = mesh.nFaces();
    const scalar rho = cs.fluid.rho, nu = cs.fluid.mu / rho;
    const label nPF = S.par_ ? S.par_->nProcFaces() : 0;
    // güncel hız gradyanı
    std::vector<Vec3> UH;
    if (S.par_) S.par_->haloCells(U, UH, partag::kTurbulence);   // H10 (TOPLU)
    std::vector<scalar> uc(static_cast<size_t>(nC)), ubc(Ub.size()), uh(static_cast<size_t>(nPF));
    std::vector<Vec3> gU[3];
    for (int i = 0; i < 3; ++i) {
        for (label c = 0; c < nC; ++c) uc[c] = U[c][i];
        for (size_t f = 0; f < Ub.size(); ++f) ubc[f] = Ub[f][i];
        if (!S.par_) S.gradGauss(uc, ubc, gU[i]);
        else {
            for (label pf = 0; pf < nPF; ++pf) uh[size_t(pf)] = UH[size_t(pf)][i];
            S.gradGauss(uc, ubc, uh, gU[i]);   // İP-8b2 ortak gradyan (uh: H10'da alınan taze U halosu)
        }
    }
    // Duvar fonksiyonu hücreleri (y* > y+_lam): hücre içinde hız profili doğrusal değil, log-yasasıdır. Ayrık gradyan
    // (U_üst_yüz - U_duvar)/Δy, merkezdeki log-yasası türevinin (u_τ/(κ y)) ~3 katıdır ve S üzerinden ν_t'yi
    // (a1 k / max(a1 ω, F2 S)) yapay biçimde ~3 kat düşürür. Duvar hücresinde G zaten log-yasası türeviyle
    // hesaplandığından (omegaWallFunction), S'e giren duvar-normal teğetsel türev de aynı log-yasası değeriyle
    // değiştirilir: ∂U_t/∂n_iç = C_μ^¼ √k / (κ y). Bu durumda ν_t = k/ω_log = κ u_τ y (log-yasası) elde edilir.
    if (cs.turb.wallStrainCorrection && !S.omegaMenter_) {
        std::vector<scalar> nW(static_cast<size_t>(nC), 0.0);
        for (label f = nI; f < S.nPhys_; ++f)
            if (cs.boundaries[size_t(S.faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) nW[mesh.owner[f]] += 1;
        for (label f = nI; f < S.nPhys_; ++f) {
            const size_t bf = size_t(f - nI);
            if (cs.boundaries[size_t(S.faceBc_[bf])].flow != FlowBc::Wall) continue;
            const label c = mesh.owner[f];
            const scalar y = mesh.wallDist[f], kk = std::max(k[c], 0.0);
            if (Cmu25 * y * std::sqrt(kk) / nu <= S.yPlusLam_) continue;
            const Vec3 nIn = -mesh.Sf[f] / std::max(mesh.magSf[f], VSMALL);
            Vec3 du = U[c] - Ub[bf];
            du -= dot(du, nIn) * nIn;
            const scalar mdu = mag(du);
            if (mdu <= VSMALL) continue;
            const Vec3 t = du / mdu;
            scalar dUtdn = 0;   // t · (∇U) · n_iç
            for (int i = 0; i < 3; ++i) dUtdn += t[i] * dot(gU[i][c], nIn);
            const scalar corr = (Cmu25 * std::sqrt(kk) / (S.wfKappa_ * y) - dUtdn) / nW[c];
            for (int i = 0; i < 3; ++i) gU[i][c] += (corr * t[i]) * nIn;
        }
    }
    std::vector<scalar> S2(static_cast<size_t>(nC)), GbyNu(static_cast<size_t>(nC));
    for (label c = 0; c < nC; ++c) {
        scalar s2 = 0, gg = 0, tr = 0;
        for (int i = 0; i < 3; ++i) {
            tr += gU[i][c][i];
            for (int j = 0; j < 3; ++j) {
                scalar sij = 0.5 * (gU[i][c][j] + gU[j][c][i]);
                s2 += sij * sij;
                gg += 2.0 * sij * gU[i][c][j];
            }
        }
        S2[c] = 2.0 * s2;
        GbyNu[c] = std::max(gg - (2.0 / 3.0) * tr * tr, 0.0);
    }
    std::vector<Vec3> gk, gw;
    if (!S.par_) {
        S.gradScalar(k, kb, gk);
        S.gradScalar(omega, omegab, gw);
    } else {
        HaloPack(*S.par_, partag::kTurbulence).add(k, S.haloK_).add(omega, S.haloOmega_).exchange();   // H11 (TOPLU)
        S.gradScalar(k, kb, S.haloK_, gk);
        S.gradScalar(omega, omegab, S.haloOmega_, gw);
    }
    std::vector<scalar> F1(static_cast<size_t>(nC)), F2(static_cast<size_t>(nC)), CD(static_cast<size_t>(nC)), G(static_cast<size_t>(nC));
    for (label c = 0; c < nC; ++c) {
        const scalar kk = std::max(k[c], kKMin), w = std::max(omega[c], kOmegaMin), y = yWall[c];
        CD[c] = 2.0 * kAlphaW2 * dot(gk[c], gw[c]) / w;
        scalar cdp = std::max(CD[c], 1e-10);
        scalar a1 = std::min(std::min(std::max(std::sqrt(kk) / (kBetaStar * w * y), 500.0 * nu / (y * y * w)),
                                      4.0 * kAlphaW2 * kk / (cdp * y * y)),
                             10.0);
        F1[c] = std::tanh(a1 * a1 * a1 * a1);
        scalar a2 = std::min(std::max(2.0 * std::sqrt(kk) / (kBetaStar * w * y), 500.0 * nu / (y * y * w)), 100.0);
        F2[c] = std::tanh(a2 * a2);
        G[c] = (mut[c] / rho) * GbyNu[c];
    }
    // duvar fonksiyonu: duvara bitişik hücrelerde ω ve üretim
    std::vector<char> wallCell(static_cast<size_t>(nC), 0);
    std::vector<scalar> wCnt(static_cast<size_t>(nC), 0.0), wVal(static_cast<size_t>(nC), 0.0), gVal(static_cast<size_t>(nC), 0.0);
    for (label f = nI; f < S.nPhys_; ++f)
        if (cs.boundaries[size_t(S.faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) wCnt[mesh.owner[f]] += 1;
    for (label f = nI; f < S.nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        if (cs.boundaries[size_t(S.faceBc_[bf])].flow != FlowBc::Wall) continue;
        const label c = mesh.owner[f];
        const scalar wt = 1.0 / wCnt[c], y = mesh.wallDist[f], kk = std::max(k[c], 0.0);
        if (S.omegaMenter_) continue;   // Menter: ω duvar yüzünde Dirichlet; duvar hücresi ve üretimi serbest
        const scalar wVis = 6.0 * nu / (kBeta1 * y * y), wLog = std::sqrt(kk) / (Cmu25 * S.wfKappa_ * y);
        wallCell[c] = 1;
        wVal[c] += wt * std::sqrt(wVis * wVis + wLog * wLog);
        // ω için ikinci dereceden (binomial) harman kullanıldığında üretim de tüm y+ değerlerinde duvar fonksiyonu
        // biçimindedir (OpenFOAM v2012+ omegaWallFunction varsayılanı 'binomial2' ile aynı davranış): y+ < y+_lam
        // iken ν_t,w = 0 olduğundan G = ν |∂U/∂n| C_μ^¼ √k / (κ y). Önceki sürüm burada ayrık ν_t S² kullanıyordu.
        {
            const Vec3 n = mesh.Sf[f] / std::max(mesh.magSf[f], VSMALL);
            Vec3 du = U[c] - Ub[bf];
            du -= dot(du, n) * n;
            scalar magGradUw = mag(du) / y;
            gVal[c] += wt * (mutb[bf] / rho + nu) * magGradUw * Cmu25 * std::sqrt(kk) / (S.wfKappa_ * y);
        }
    }
    for (label c = 0; c < nC; ++c)
        if (wallCell[c]) G[c] = gVal[c];
    if (S.par_) S.par_->haloCells(F1, S.haloF1_, partag::kTurbulence);   // H12 (TOPLU; mut halosu S.haloMut_ önbelleğinde)
    // işlemci yüzü Γ (GLOBAL yön, kanonik çekirdek): mu + blend(F1_f) * mut_f
    auto procGamma = [&](std::vector<scalar>& gm, scalar aIn, scalar aOut) {
        for (label pf = 0; pf < nPF; ++pf) {
            const label f = S.nPhys_ + pf, l = mesh.owner[f];
            const ProcFaceGeom& Gp = S.par_->procGeom(pf);
            const scalar f1 = pfInterp(Gp, F1[l], S.haloF1_[size_t(pf)]);
            const scalar mf = pfInterp(Gp, mut[l], S.haloMut_[size_t(pf)]);
            gm[size_t(f)] = cs.fluid.mu + blend(f1, aIn, aOut) * mf;
        }
    };

    // ω denklemi
    std::vector<scalar> gam(static_cast<size_t>(nF)), su(static_cast<size_t>(nC)), sp(static_cast<size_t>(nC));
    for (label f = 0; f < nI; ++f) {
        const label o = mesh.owner[f], n = mesh.neighbour[f];
        scalar f1 = mesh.w[f] * F1[o] + (1 - mesh.w[f]) * F1[n];
        gam[f] = cs.fluid.mu + blend(f1, kAlphaW1, kAlphaW2) * S.mutFace(f);
    }
    for (label f = nI; f < S.nPhys_; ++f) gam[f] = cs.fluid.mu + blend(F1[mesh.owner[f]], kAlphaW1, kAlphaW2) * mutb[size_t(f - nI)];
    procGamma(gam, kAlphaW1, kAlphaW2);
    for (label c = 0; c < nC; ++c) {
        const scalar w = std::max(omega[c], kOmegaMin), V = mesh.V[c];
        const scalar gamma = blend(F1[c], kGamma1, kGamma2), beta = blend(F1[c], kBeta1, kBeta2);
        scalar prod = gamma * std::min(GbyNu[c], (kC1 / kA1) * kBetaStar * w * std::max(kA1 * w, kB1 * F2[c] * std::sqrt(S2[c])));
        su[c] = rho * prod * V;
        sp[c] = rho * beta * w * V;
        scalar cdc = (F1[c] - 1.0) * CD[c] / w;   // -SuSp(cdc, ω)
        if (cdc > 0) sp[c] += rho * cdc * V;
        else su[c] += -rho * cdc * w * V;
    }
    S.solveTurbScalar(S.OmegaField, gam, su, sp, wallCell, wVal, S.omegaIn_, S.omegaBack_, S.res_.omega,
                      S.haloOmega_);
    for (auto& w : omega) w = std::max(w, kOmegaMin);

    // k denklemi
    for (label f = 0; f < nI; ++f) {
        const label o = mesh.owner[f], n = mesh.neighbour[f];
        scalar f1 = mesh.w[f] * F1[o] + (1 - mesh.w[f]) * F1[n];
        gam[f] = cs.fluid.mu + blend(f1, kAlphaK1, kAlphaK2) * S.mutFace(f);
    }
    for (label f = nI; f < S.nPhys_; ++f) gam[f] = cs.fluid.mu + blend(F1[mesh.owner[f]], kAlphaK1, kAlphaK2) * mutb[size_t(f - nI)];
    procGamma(gam, kAlphaK1, kAlphaK2);
    for (label c = 0; c < nC; ++c) {
        const scalar V = mesh.V[c];
        su[c] = rho * std::min(G[c], kC1 * kBetaStar * k[c] * omega[c]) * V;
        sp[c] = rho * kBetaStar * omega[c] * V;
    }
    std::vector<char> none;
    S.solveTurbScalar(S.KField, gam, su, sp, none, wVal, S.kIn_, S.kBack_, S.res_.k, S.haloK_);
    // sınırlama (bounding): negatif k -> komşu ortalaması
    for (label c = 0; c < nC; ++c)
        if (k[c] < kKMin) k[c] = kKMin;

    // ν_t
    for (label c = 0; c < nC; ++c) {
        scalar nut = kA1 * k[c] / std::max(kA1 * omega[c], kB1 * F2[c] * std::sqrt(S2[c]));
        mut[c] = rho * std::max(nut, 0.0);
    }
}

}  // namespace oscar
