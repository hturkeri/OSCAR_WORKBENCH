// OSCAR Private — k / ω sınır koşulu "backflowTurbulence": basınç sınırı. Dışarı akışta hücre değeri, geri akışta
// türbülans modelinin verdiği geri akış değeri (ctx.backflowValue). Matris: φ >= 0 -> a_P += φ; φ < 0 -> b_P += -φ x_geri.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class BackflowTurbulence : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "backflowTurbulence"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& xb,
                      std::vector<scalar>&) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            xb[bf] = ctx.massFlux[f] < 0 ? ctx.backflowValue(bf) : ctx.cellValue(f);
        });
    }

    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs<scalar>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar F = ctx.massFlux[f];
            if (F >= 0) {
                a[bf].hasDiag = true;
                a[bf].diag = F;
            } else {
                a[bf].hasSource = true;
                a[bf].source = -(F * ctx.backflowValue(bf));
            }
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, BackflowTurbulence, "backflowTurbulence")

}  // namespace oscar
