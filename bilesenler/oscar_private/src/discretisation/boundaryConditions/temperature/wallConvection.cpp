// OSCAR Private — sıcaklık sınır koşulu "wallConvection": dış ortama taşınımla ısı geçişi (wall, thermal=convection).
//   Dış taşınım h ile duvar-hücre ısıl direnci y/k_duvar seri bağlıdır: U = 1 / (1/h + y/k_duvar).
//   q = U (T∞ - T_P),  yüz değeri T_P + q y / k_duvar.  Matris: a_P += U|S|/cp,  b_P += U|S|/cp T∞.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class WallConvection : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "wallConvection"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& Tb,
                      std::vector<scalar>& q) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar d = ctx.mesh.wallDist[f];
            const scalar kw = ctx.wallConductivity[bf];
            const scalar Tc = ctx.cellValues[ctx.mesh.owner[f]];
            const scalar ue = 1.0 / (1.0 / std::max(spec_.htc, VSMALL) + d / kw);
            q[bf] = ue * (spec_.tInf - Tc);
            Tb[bf] = Tc + q[bf] * d / kw;
        });
    }

    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar ue =
                1.0 / (1.0 / std::max(spec_.htc, VSMALL) + ctx.mesh.wallDist[f] / ctx.wallConductivity[bf]);
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = ue * ctx.mesh.magSf[f] / ctx.cp;
            a[bf].source = ue * ctx.mesh.magSf[f] / ctx.cp * spec_.tInf;
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, WallConvection, "wallConvection")

}  // namespace oscar
