// OSCAR Private — k / ω sınır koşulu "inflowTurbulence": giriş (velocity-inlet, mass-flow-inlet). Yüz değeri,
// türbülans modelinin giriş şiddeti / uzunluk ölçeği / viskozite oranından hesapladığı değerdir (ctx.inletValue).
// Matris: a_P += D + max(φ,0),  b_P += (D - min(φ,0)) x_giriş,  D = Γ_f |S|/(n·d).
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class InflowTurbulence : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "inflowTurbulence"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& xb,
                      std::vector<scalar>&) const override {
        forFaces(ctx, [&](label, size_t bf) { xb[bf] = ctx.inletValue(bf); });
    }

    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs<scalar>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar F = ctx.massFlux[f], D = ctx.gammaFace(f) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D + std::max(F, 0.0);
            a[bf].source = (D - std::min(F, 0.0)) * ctx.inletValue(bf);
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, InflowTurbulence, "inflowTurbulence")

}  // namespace oscar
