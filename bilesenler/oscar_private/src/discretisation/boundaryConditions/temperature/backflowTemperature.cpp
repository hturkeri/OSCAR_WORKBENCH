// OSCAR Private — sıcaklık sınır koşulu "backflowTemperature": basınç sınırı (çıkış / açıklık).
//   Dışarı akışta (φ >= 0) yüz değeri hücre değeridir (yayınım yok, taşınım çıkışı); içeri akışta (geri akış)
//   spec.temperature taşınımla içeri girer. Matris: φ >= 0 -> a_P += φ;  φ < 0 -> b_P += -φ T_geri.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class BackflowTemperature : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "backflowTemperature"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& Tb,
                      std::vector<scalar>& q) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            Tb[bf] = ctx.massFlux[f] < 0 ? spec_.temperature : ctx.cellValues[ctx.mesh.owner[f]];
            q[bf] = 0;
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
                a[bf].source = -(F * spec_.temperature);
            }
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, BackflowTemperature, "backflowTemperature")

}  // namespace oscar
