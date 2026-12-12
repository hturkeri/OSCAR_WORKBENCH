// OSCAR Private — k-ε ailesinin ortak gövdesi (bkz. KEpsilonBase.hpp).
// Paralel (S.par_ != nullptr) halo noktaları, k-ω SST ile aynı sırada ve etikette (partag::kTurbulence):
//   H10 U (∇U)   H11 k, ε (non-ortogonal düzeltme gradyanı için; haloK_, haloEps_)   H13/H14 solveTurbScalar içinde.
#include "models/turbulence/kEpsilon/KEpsilonBase.hpp"

#include <algorithm>
#include <cmath>

#include "discretisation/boundaryConditions/turbulence/turbulenceBcSelect.hpp"
#include "parallel/context/parctx.hpp"
#include "solvers/simple/solver.hpp"
#include "solvers/simple/solver_internal.hpp"

namespace oscar {

using turbulenceConstants::Cmu;
using turbulenceConstants::Cmu25;

KEpsilonBase::KEpsilonBase(Solver& solver) : TurbulenceModel(solver) {
    wall_ = ModelRegistry<WallTreatment>::create(cs.turb.wallTreatment, S);
    eps_.setBoundaryConditions(makeEpsilonBcs(mesh, cs.boundaries, S.nOrigPatches_));
}

// ε = C_μ k ω (hücre, giriş, geri akış); mut = ρ C_μ k² / ε (= ρ k / ω), ardından duvar işleminin harmanı
void KEpsilonBase::initialise() {
    const size_t nC = size_t(mesh.nCells), nB = size_t(mesh.nFaces() - mesh.nInternalFaces());
    const scalar rho = cs.fluid.rho;
    std::vector<scalar>& eps = eps_.internal();
    eps.resize(nC);
    for (size_t c = 0; c < nC; ++c) eps[c] = std::max(Cmu * S.k[c] * S.omega[c], kEpsMin);
    eps_.boundary().assign(nB, 0.0);
    epsIn_.resize(nB);
    epsBack_.resize(nB);
    for (size_t bf = 0; bf < nB; ++bf) {
        epsIn_[bf] = Cmu * S.kIn_[bf] * S.omegaIn_[bf];
        epsBack_[bf] = Cmu * S.kBack_[bf] * S.omegaBack_[bf];
    }
    for (size_t c = 0; c < nC; ++c) S.mut[c] = rho * Cmu * S.k[c] * S.k[c] / eps[c];
    wall_->blendViscosity(S.k, S.mut);
}

// Duvar yüzleri: k ve ε sıfır gradyan (yüz = hücre), duvar ν_t'si duvar yasasından, y*; ardından ε'nin duvar dışı yüzleri
void KEpsilonBase::updateWallValues() {
    const label nI = mesh.nInternalFaces();
    const scalar rho = cs.fluid.rho, nu = cs.fluid.mu / rho;
    std::vector<scalar>& epsb = eps_.boundary();
    for (label f = nI; f < S.nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        if (cs.boundaries[size_t(S.faceBc_[bf])].flow != FlowBc::Wall) continue;
        const size_t c = size_t(mesh.owner[f]);
        const scalar yp = Cmu25 * mesh.wallDist[f] * std::sqrt(std::max(S.k[c], 0.0)) / nu;
        S.yPlusb[bf] = yp;
        S.kb[bf] = S.k[c];
        S.omegab[bf] = S.omega[c];
        epsb[bf] = eps_.internal()[c];
        const scalar up = wall_->uPlus(yp);
        S.mutb[bf] = up > 0 ? rho * nu * std::max(yp / up - 1.0, 0.0) : 0.0;
    }
    eps_.updateBoundaryValues(S.turbulenceBcContext(eps_, nullptr, epsIn_, epsBack_));
}

void KEpsilonBase::correctWallStrain(std::vector<Vec3> (&gU)[3]) const {
    const label nI = mesh.nInternalFaces();
    const scalar nu = cs.fluid.mu / cs.fluid.rho;
    std::vector<scalar> nW(static_cast<size_t>(mesh.nCells), 0.0);
    for (label f = nI; f < S.nPhys_; ++f)
        if (cs.boundaries[size_t(S.faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) nW[size_t(mesh.owner[f])] += 1;
    for (label f = nI; f < S.nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        if (cs.boundaries[size_t(S.faceBc_[bf])].flow != FlowBc::Wall) continue;
        const size_t c = size_t(mesh.owner[f]);
        const scalar y = mesh.wallDist[f], kk = std::max(S.k[c], 0.0);
        if (Cmu25 * y * std::sqrt(kk) / nu <= S.yPlusLam_) continue;
        const Vec3 nIn = -mesh.Sf[f] / std::max(mesh.magSf[f], VSMALL);
        Vec3 du = S.U[c] - S.Ub[bf];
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

scalar KEpsilonBase::wallHeatConductivity(scalar yStar, scalar Pr) const { return wall_->heatConductivity(yStar, Pr); }

void KEpsilonBase::correct() {
    const label nC = mesh.nCells, nI = mesh.nInternalFaces(), nF = mesh.nFaces();
    const label nPF = S.par_ ? S.par_->nProcFaces() : 0;
    const scalar rho = cs.fluid.rho, mu = cs.fluid.mu, nu = mu / rho;
    std::vector<scalar>& k = S.k;
    std::vector<scalar>& eps = eps_.internal();
    std::vector<scalar>& mut = S.mut;

    // 1. hız gradyanı ∇U_i (Green–Gauss)
    std::vector<Vec3> UH;
    if (S.par_) S.par_->haloCells(S.U, UH, partag::kTurbulence);   // H10 (TOPLU)
    std::vector<scalar> uc(static_cast<size_t>(nC)), ubc(S.Ub.size()), uh(static_cast<size_t>(nPF));
    std::vector<Vec3> gU[3];
    for (int i = 0; i < 3; ++i) {
        for (label c = 0; c < nC; ++c) uc[size_t(c)] = S.U[size_t(c)][i];
        for (size_t bf = 0; bf < S.Ub.size(); ++bf) ubc[bf] = S.Ub[bf][i];
        if (!S.par_) S.gradGauss(uc, ubc, gU[i]);
        else {
            for (label pf = 0; pf < nPF; ++pf) uh[size_t(pf)] = UH[size_t(pf)][i];
            S.gradGauss(uc, ubc, uh, gU[i]);
        }
    }

    // Duvar hücresi düzeltmesi (turbulence.wall_strain_correction, k-ω SST ile aynı gerekçe): duvar yasası bölgesindeki
    // (y* > y+_lam) duvar hücresinde ayrık duvar-normal gradyan (U_P - U_w)/Δy log profilinin merkezdeki türevinin birkaç
    // katıdır; teğetsel türev log-yasası değeriyle değiştirilir: ∂U_t/∂n = C_μ^¼ √k / (κ y). (Realizable C_μ ve η'yı
    // etkiler; üretim duvar hücresinde zaten duvar yasasından.)
    if (cs.turb.wallStrainCorrection) correctWallStrain(gU);

    // 2. şekil değiştirme hızı ve üretim: S2 = 2 S_ij S_ij, G = ν_t (S2 - ⅔ (∇·U)²) (≥ 0)
    std::vector<scalar> S2(static_cast<size_t>(nC)), G(static_cast<size_t>(nC));
    for (label c = 0; c < nC; ++c) {
        const size_t i0 = size_t(c);
        scalar s2 = 0, tr = 0;
        for (int i = 0; i < 3; ++i) {
            tr += gU[i][i0][i];
            for (int j = 0; j < 3; ++j) {
                const scalar sij = 0.5 * (gU[i][i0][j] + gU[j][i0][i]);
                s2 += sij * sij;
            }
        }
        S2[i0] = 2.0 * s2;
        G[i0] = (mut[i0] / rho) * std::max(2.0 * s2 - (2.0 / 3.0) * tr * tr, 0.0);
    }
    wall_->wallCellProduction(k, G);   // duvar hücreleri: duvar yasasından
    if (cs.turb.productionLimiter)     // G <= C_lim ε, C_lim = 10 (turbulence.production_limiter)
        for (label c = 0; c < nC; ++c) G[size_t(c)] = std::min(G[size_t(c)], kProdLimit * std::max(eps[size_t(c)], kEpsMin));

    // 3. k, ε haloları (non-ortogonal düzeltme gradyanı için)
    if (S.par_) HaloPack(*S.par_, partag::kTurbulence).add(k, S.haloK_).add(eps, haloEps_).exchange();   // H11 (TOPLU)

    // yüz yayınım katsayısı Γ = μ + μ_t,f / σ
    std::vector<scalar> gam(static_cast<size_t>(nF));
    auto faceGamma = [&](scalar sigma) {
        for (label f = 0; f < nI; ++f) gam[size_t(f)] = mu + S.mutFace(f) / sigma;
        for (label f = nI; f < S.nPhys_; ++f) gam[size_t(f)] = mu + S.mutb[size_t(f - nI)] / sigma;
        for (label pf = 0; pf < nPF; ++pf) {
            const label f = S.nPhys_ + pf;
            const scalar mf = pfInterp(S.par_->procGeom(pf), mut[size_t(mesh.owner[f])], S.haloMut_[size_t(pf)]);
            gam[size_t(f)] = mu + mf / sigma;
        }
    };
    std::vector<scalar> su(static_cast<size_t>(nC)), sp(static_cast<size_t>(nC));

    // 4. ε denklemi (duvar işleminin verdiği hücrelerde ε cebirsel)
    faceGamma(sigmaEps_);
    for (label c = 0; c < nC; ++c) {
        const size_t i = size_t(c);
        const scalar V = mesh.V[i], kk = std::max(k[i], kKMin), e = std::max(eps[i], kEpsMin);
        scalar a, b;
        epsilonSource(G[i], S2[i], kk, e, nu, a, b);
        su[i] = rho * a * V;
        sp[i] = rho * b * V;
    }
    {   // duvara yakın ε kaynağı (duvar işlemi): köşegen katsayısı tahmini a_P = Σ (D + max(F_dışa, 0)) + batak
        std::vector<scalar> aP(sp);
        for (label f = 0; f < nI; ++f) {
            const scalar F = S.phi[size_t(f)], D = gam[size_t(f)] * mesh.magSf[f] * mesh.deltaCoeff[f];
            aP[size_t(mesh.owner[f])] += D + std::max(F, 0.0);
            aP[size_t(mesh.neighbour[f])] += D - std::min(F, 0.0);
        }
        for (label pf = 0; pf < nPF; ++pf) {
            const label f = S.nPhys_ + pf;
            const ProcFaceGeom& Gp = S.par_->procGeom(pf);
            aP[size_t(mesh.owner[f])] += gam[size_t(f)] * Gp.magSf * Gp.deltaCoeff + std::max(S.phi[size_t(f)], 0.0);
        }
        wall_->epsilonNearWallSource(k, aP, su, sp);
    }
    std::vector<char> fixed(static_cast<size_t>(nC), 0);
    std::vector<scalar> fixedVal(static_cast<size_t>(nC), 0.0);
    wall_->constrainEpsilon(k, fixed, fixedVal);
    S.solveTurbScalar(eps_, gam, su, sp, fixed, fixedVal, epsIn_, epsBack_, S.res_.omega, haloEps_);
    for (auto& e : eps) e = std::max(e, kEpsMin);

    // 5. k denklemi: kaynak G, batak ε/k (örtük)
    faceGamma(sigmaK_);
    for (label c = 0; c < nC; ++c) {
        const size_t i = size_t(c);
        const scalar V = mesh.V[i], kk = std::max(k[i], kKMin);
        su[i] = rho * G[i] * V;
        sp[i] = rho * eps[i] / kk * V;
    }
    std::vector<char> none;
    S.solveTurbScalar(S.KField, gam, su, sp, none, fixedVal, S.kIn_, S.kBack_, S.res_.k, S.haloK_);
    for (auto& kv : k) kv = std::max(kv, kKMin);

    // 6. μ_t = ρ C_μ k² / ε, duvar işleminin harmanı; çıktı için ω = ε / (C_μ k)
    for (label c = 0; c < nC; ++c) {
        const size_t i = size_t(c);
        mut[i] = rho * cmu(gU, i, k[i], eps[i]) * k[i] * k[i] / eps[i];
        S.omega[i] = eps[i] / (Cmu * k[i]);
    }
    wall_->blendViscosity(k, mut);
}

}  // namespace oscar
