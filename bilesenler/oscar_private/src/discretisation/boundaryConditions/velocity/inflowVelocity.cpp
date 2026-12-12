// OSCAR Private — hız sınır koşulları "inflowVelocity" (velocity-inlet) ve "massFlowInflowVelocity" (mass-flow-inlet).
//   inflowVelocity        : velocity_magnitude verilirse |U| yüze dik içeri, velocity verilirse o vektör.
//   massFlowInflowVelocity: yüze dik içeri, |U| = ṁ / (ρ A_yama)  (A_yama paralelde tüm rank'lar üzerinden).
// İkisinde de matris: yayınım D ile Dirichlet, taşınım birinci mertebe (upwind):
//   a_P += D + max(φ,0),  b_P += (D - min(φ,0)) U_giriş.  Kütle akısı φ = ρ U_giriş·S.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class InflowVelocity : public BoundaryCondition<Vec3> {
public:
    using BoundaryCondition<Vec3>::BoundaryCondition;
    const char* typeName() const override { return "inflowVelocity"; }

    void initValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, scalar) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            Ub[bf] = spec_.normalVelocity ? -spec_.velocityMagnitude * ctx.normal(f) : spec_.velocity;
        });
    }

    // giriş hızı sabittir
    void updateValues(const TransportBcContext<Vec3>&, std::vector<Vec3>&, std::vector<scalar>&) const override {}

    // kütle akısı giriş hızından: φ = ρ U_giriş·S (cellVelocity kullanılmaz)
    void boundaryMassFlux(const TransportBcContext<Vec3>& ctx, const std::vector<Vec3>&,
                          std::vector<scalar>& phi) const override {
        forFaces(ctx, [&](label f, size_t bf) { phi[size_t(f)] = ctx.rho * dot(ctx.faceValue(bf), ctx.mesh.Sf[f]); });
    }

    void matrixCoeffs(const TransportBcContext<Vec3>& ctx, std::vector<BcMatrixCoeffs<Vec3>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar F = ctx.massFlux[f];
            const scalar D = ctx.gammaFluid(bf) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D + std::max(F, 0.0);
            a[bf].source = (D - std::min(F, 0.0)) * ctx.faceValue(bf);
        });
    }
};

class MassFlowInflowVelocity : public InflowVelocity {
public:
    using InflowVelocity::InflowVelocity;
    const char* typeName() const override { return "massFlowInflowVelocity"; }

    void initValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, scalar patchArea) const override {
        const scalar un = spec_.massFlow / (ctx.rho * std::max(patchArea, VSMALL));
        forFaces(ctx, [&](label f, size_t bf) { Ub[bf] = -un * ctx.normal(f); });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<Vec3>, InflowVelocity, "inflowVelocity")
OSCAR_REGISTER_MODEL(BoundaryCondition<Vec3>, MassFlowInflowVelocity, "massFlowInflowVelocity")

}  // namespace oscar
