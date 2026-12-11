// OSCAR Private — sıcaklık sınır koşulu "fixedWallTemperature": duvar sıcaklığı sabit (wall, thermal=temperature).
//   Yüz değeri = spec.temperature (vakada wall_temperature). Isı akısı q = k_duvar (T_duvar - T_P) / y; k_duvar
//   laminerde akışkan k'sı, türbülanslıda ısıl duvar fonksiyonunun efektif iletkenliğidir.
//   Matris: D = (k_duvar/cp) |S|/(n·d);  a_P += D,  b_P += D T_duvar.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class FixedWallTemperature : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "fixedWallTemperature"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& Tb,
                      std::vector<scalar>& q) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar d = ctx.mesh.wallDist[f];
            Tb[bf] = spec_.temperature;
            q[bf] = ctx.wallConductivity[bf] * (Tb[bf] - ctx.cellValues[ctx.mesh.owner[f]]) / d;
        });
    }

    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar D = ctx.gammaWall(bf) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D;
            a[bf].source = D * spec_.temperature;
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, FixedWallTemperature, "fixedWallTemperature")

}  // namespace oscar
