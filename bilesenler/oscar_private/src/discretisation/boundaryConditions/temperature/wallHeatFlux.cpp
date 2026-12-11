// OSCAR Private — sıcaklık sınır koşulu "wallHeatFlux": duvardan akışkana sabit ısı akısı q [W/m²]
//   (wall, thermal=heat-flux; akışkana doğru +). Yüz değeri T_P + q y / k_duvar. Matris: b_P += q |S| / cp.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class WallHeatFlux : public BoundaryCondition<scalar> {
public:
    using BoundaryCondition<scalar>::BoundaryCondition;
    const char* typeName() const override { return "wallHeatFlux"; }

    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& Tb,
                      std::vector<scalar>& q) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar d = ctx.mesh.wallDist[f];
            q[bf] = spec_.heatFlux;
            Tb[bf] = ctx.cellValues[ctx.mesh.owner[f]] + spec_.heatFlux * d / ctx.wallConductivity[bf];
        });
    }

    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            a[bf].hasSource = true;
            a[bf].source = spec_.heatFlux * ctx.mesh.magSf[f] / ctx.cp;
        });
    }
};

OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, WallHeatFlux, "wallHeatFlux")

}  // namespace oscar
