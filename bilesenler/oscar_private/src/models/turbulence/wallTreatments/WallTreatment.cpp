// OSCAR Private — duvar işlemi taban sınıfı (bkz. WallTreatment.hpp).
#include "models/turbulence/wallTreatments/WallTreatment.hpp"

#include <algorithm>
#include <cmath>

#include "solvers/simple/solver.hpp"
#include "models/turbulence/TurbulenceModel.hpp"

namespace oscar {

WallTreatment::WallTreatment(Solver& solver) : S(solver), mesh(solver.mesh()), cs(solver.cs_) {
    const label nI = mesh.nInternalFaces();
    wallCount_.assign(static_cast<size_t>(mesh.nCells), 0.0);
    for (label f = nI; f < S.nPhys_; ++f)
        if (cs.boundaries[size_t(S.faceBc_[size_t(f - nI)])].flow == FlowBc::Wall) wallCount_[size_t(mesh.owner[f])] += 1;
}

scalar WallTreatment::heatConductivity(scalar yStar, scalar Pr) const {
    const scalar tp = S.jayatillekeTplus(yStar, Pr);
    return tp > 0 && yStar > S.yPlusTherm_ ? cs.fluid.k * Pr * yStar / tp : cs.fluid.k;
}

void WallTreatment::wallCellProduction(const std::vector<scalar>& k, std::vector<scalar>& G) const {
    const label nI = mesh.nInternalFaces();
    const scalar rho = cs.fluid.rho, nu = cs.fluid.mu / rho;
    std::vector<char> seen(static_cast<size_t>(mesh.nCells), 0);
    for (label f = nI; f < S.nPhys_; ++f) {
        const size_t bf = size_t(f - nI);
        if (cs.boundaries[size_t(S.faceBc_[bf])].flow != FlowBc::Wall) continue;
        const label c = mesh.owner[f];
        if (!seen[size_t(c)]) { G[size_t(c)] = 0; seen[size_t(c)] = 1; }
        const scalar y = mesh.wallDist[f], kk = std::max(k[size_t(c)], 0.0);
        const scalar uStar = turbulenceConstants::Cmu25 * std::sqrt(kk), yStar = uStar * y / nu;
        // duvara teğet hız farkı ve τ_w/ρ = (ν + ν_t,w) |ΔU_t| / y
        const Vec3 n = mesh.Sf[f] / std::max(mesh.magSf[f], VSMALL);
        Vec3 du = S.U[size_t(c)] - S.Ub[bf];
        du -= dot(du, n) * n;
        const scalar tauW = (S.mutb[bf] / rho + nu) * mag(du) / y;
        const scalar fy = yStar > VSMALL ? productionFactor(yStar) : 0.0;
        G[size_t(c)] += (tauW * uStar * uStar / nu * fy) / wallCount_[size_t(c)];
    }
}

}  // namespace oscar
