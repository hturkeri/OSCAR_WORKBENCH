// OSCAR Private — sıcaklık sınır koşulu "inflowTemperature": giriş sıcaklığı sabit (velocity-inlet, mass-flow-inlet).
//   Yüz değeri = spec.temperature. Matris: yayınım D = Γ|S|/(n·d) ile Dirichlet, taşınım birinci mertebe (upwind):
//   a_P += D + max(φ,0),  b_P += (D - min(φ,0)) T_giriş.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class InflowTemperature : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "inflowTemperature"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& Tb,
                      std::vector<scalar>& q) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar d = ctx.mesh.wallDist[f];
            Tb[bf] = spec_.temperature;
            q[bf] = ctx.conductivity * (Tb[bf] - ctx.cellValues[ctx.mesh.owner[f]]) / d;
        });
    }

    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs<scalar>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar F = ctx.massFlux[f];
            const scalar D = ctx.gammaFluid(bf) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D + std::max(F, 0.0);
            a[bf].source = (D - std::min(F, 0.0)) * spec_.temperature;
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, InflowTemperature, "inflowTemperature")

}  // namespace oscar
