// OSCAR Private — hız sınır koşulu "openingVelocity": basınç sınırı (pressure-outlet, pressure-inlet, opening).
//   Yüz hızı hücre hızıdır (sıfır gradyan). Matris: dışarı akışta (φ >= 0) a_P += φ; içeri akışta (geri akış) hücre
//   hızı açık olarak taşınır: b_P += -φ U_P. Kütle akısı φ = ρ U_P·S.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class OpeningVelocity : public BoundaryCondition<Vec3> {
public:
    using BoundaryCondition<Vec3>::BoundaryCondition;
    const char* typeName() const override { return "openingVelocity"; }

    void initValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, scalar) const override {
        forFaces(ctx, [&](label f, size_t bf) { Ub[bf] = ctx.cellValue(f); });
    }

    void updateValues(const TransportBcContext<Vec3>& ctx, std::vector<Vec3>& Ub, std::vector<scalar>&) const override {
        forFaces(ctx, [&](label f, size_t bf) { Ub[bf] = ctx.cellValue(f); });
    }

    // kütle akısı sınır hücresinin hızından: φ = ρ U_P·S (basınç denkleminde U_P yerine H/A)
    void boundaryMassFlux(const TransportBcContext<Vec3>& ctx, const std::vector<Vec3>& cellVelocity,
                          std::vector<scalar>& phi) const override {
        forFaces(ctx, [&](label f, size_t) {
            phi[size_t(f)] = ctx.rho * dot(cellVelocity[ctx.mesh.owner[f]], ctx.mesh.Sf[f]);
        });
    }

    void matrixCoeffs(const TransportBcContext<Vec3>& ctx, std::vector<BcMatrixCoeffs<Vec3>>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar F = ctx.massFlux[f];
            if (F >= 0) {
                a[bf].hasDiag = true;
                a[bf].diag = F;
            } else {
                a[bf].hasSource = true;
                a[bf].source = -(F * ctx.cellValue(f));
            }
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<Vec3>, OpeningVelocity, "openingVelocity")

}  // namespace oscar
